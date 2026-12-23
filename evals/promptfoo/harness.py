"""評価のために、本番の判定のコード（lambda/ の ViolationDetector）をそのまま呼ぶ共通の部分。

provider.py（promptfoo のプロバイダー）から使う。本番のコードは変えずに、次のことを足す:

- 1 投稿ごとの API の呼び出し（種類・モデル・トークン数・時間・応答コード）の記録
- Decisions API と Bedrock Converse API の一時的なエラー（429・5xx）の再試行。評価の再現性のため、予備経路に切り替える前に同じ経路で
  再試行する。503 は OpenAI の資料で「Model temporarily overloaded」。Retry-After があればその秒数、
  無ければ RETRY_WAIT_SEC 待つ（https://developers.openai.com/api/docs/guides/error-codes ）。
  本番のコードは再試行しない（docs/requirements/issues.md の ISS-33）
- Decisions API の応答の記録（警告の確率と、条文の候補の上位 3 つ）。「違反なし」と判定すると本番のコードは
  条文を None にするので、取りこぼしの分析のために残す
- 判定の失敗の印。今のコードは判定の失敗を「違反なし」にし、理由が「LLM判定エラー」で始まる結果を返す（ISS-01）。
  評価では、これを "error" として「違反なし」と混ぜない
- プロンプトは作業ツリーの版を使う（プロンプトを書き換えて改善を評価できるように）。prompts_from_head=True のときだけ
  HEAD の版を使う（このリポジトリの作業ツリーの judge_violation.txt が壊れていることがあるため。ISS-22）
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO / "lambda") not in sys.path:
    sys.path.insert(0, str(REPO / "lambda"))

import requests  # noqa: E402
from botocore.exceptions import (  # noqa: E402
    ClientError,
    ConnectTimeoutError,
    EndpointConnectionError,
    NoCredentialsError,
    ReadTimeoutError,
    SSOTokenLoadError,
    TokenRetrievalError,
    UnauthorizedSSOTokenError,
)
from openai import OpenAI  # noqa: E402

import app_inspect.services.violation_detector as vd  # noqa: E402

MODELS = {"decisions": "gpt-6-luna", "luna": "gpt-6-luna", "llm_score": "gpt-4o-mini"}
ERROR_PREFIX = "LLM判定エラー"
TRANSIENT_STATUS = {429, 500, 502, 503, 504}
RETRY_WAIT_SEC = 3.0
MAX_TRANSIENT_RETRIES = 3
BEDROCK_TRANSIENT_CODES = {"ThrottlingException", "ModelNotReadyException", "ModelTimeoutException",
                           "InternalServerException", "ServiceUnavailableException"}
BEDROCK_AUTH_CODES = {
    "AccessDeniedException", "ExpiredToken", "ExpiredTokenException", "InvalidClientTokenId",
    "UnrecognizedClientException",
}
BEDROCK_AUTH_FAILURE = "BEDROCK_AWS_CREDENTIALS_UNAVAILABLE"
_bedrock_auth_failed = threading.Event()

# USD / 100 万トークン（docs/research/20261013_detection_model_migration.md の 6.2）
PRICES = {
    ("decisions", "gpt-6-luna"): {"in": 0.10, "cached": 0.10, "out": 0.0},
    ("chat", "gpt-6-luna"): {"in": 0.10, "cached": 0.01, "out": 0.50},
    ("chat", "gpt-4o-mini"): {"in": 0.15, "cached": 0.075, "out": 0.60},
    # Nova v1 オンデマンド（USD / 100 万トークン）。この経路ではプロンプトキャッシュを使わない。
    # https://aws.amazon.com/cn/campaigns/nc202501/
    ("bedrock", "us.amazon.nova-micro-v1:0"): {"in": 0.035, "cached": 0.035, "out": 0.14},
    ("bedrock", "us.amazon.nova-lite-v1:0"): {"in": 0.06, "cached": 0.06, "out": 0.24},
}

_tl = threading.local()


def _calls() -> list:
    if not hasattr(_tl, "calls"):
        _tl.calls = []
    return _tl.calls


class _Completions:
    def __init__(self, real):
        self._real = real

    def create(self, **kw):
        t0 = time.time()
        resp = self._real.create(**kw)
        u = resp.usage
        cached = getattr(getattr(u, "prompt_tokens_details", None), "cached_tokens", 0) or 0
        _calls().append({"api": "chat", "model": kw.get("model"), "in": u.prompt_tokens, "cached": cached,
                         "out": u.completion_tokens, "sec": round(time.time() - t0, 3)})
        return resp


class _Chat:
    def __init__(self, real):
        self.completions = _Completions(real.completions)


class RecordingClient:
    """openai.OpenAI の代わり。ViolationDetector は api_key と chat.completions.create だけを使う"""

    def __init__(self, real: OpenAI):
        self._real = real
        self.api_key = real.api_key
        self.chat = _Chat(real.chat)


class RecordingBedrockClient:
    def __init__(self, real):
        self._real = real

    def converse(self, **kw):
        for attempt in range(MAX_TRANSIENT_RETRIES + 1):
            if _bedrock_auth_failed.is_set():
                raise RuntimeError(BEDROCK_AUTH_FAILURE)
            t0 = time.monotonic()
            rec = {"api": "bedrock", "model": kw["modelId"], "in": 0, "cached": 0, "out": 0}
            if kw.get("system"):
                verification = vd._load_prompt(vd._AUTHOR_VERIFICATION_PROMPT)
                rec["stage"] = "verification" if kw["system"][0]["text"] == verification else "translation"
            try:
                resp = self._real.converse(**kw)
            except (NoCredentialsError, SSOTokenLoadError, TokenRetrievalError, UnauthorizedSSOTokenError):
                _bedrock_auth_failed.set()
                raise
            except ClientError as e:
                meta = e.response.get("ResponseMetadata", {})
                status = meta.get("HTTPStatusCode")
                code = e.response.get("Error", {}).get("Code")
                rec.update(status=status, error_code=code, sec=round(time.monotonic() - t0, 3))
                _calls().append(rec)
                if code in BEDROCK_AUTH_CODES:
                    _bedrock_auth_failed.set()
                    raise
                if (status not in TRANSIENT_STATUS and code not in BEDROCK_TRANSIENT_CODES
                        or attempt == MAX_TRANSIENT_RETRIES):
                    raise
                wait = _retry_wait(meta.get("HTTPHeaders", {}), header="retry-after")
                rec["retry_wait_sec"] = wait
                time.sleep(wait)
            else:
                usage = resp.get("usage", {})
                rec.update(status=resp.get("ResponseMetadata", {}).get("HTTPStatusCode", 200),
                           sec=round(time.monotonic() - t0, 3),
                           **{"in": usage.get("inputTokens", 0), "out": usage.get("outputTokens", 0)})
                if resp.get("stopReason") != "end_turn":
                    rec["stop_reason"] = resp.get("stopReason")
                _calls().append(rec)
                return resp


_real_post = requests.post


def _retry_wait(headers, header: str = "Retry-After") -> float:
    try:
        return max(float(headers.get(header, "")), RETRY_WAIT_SEC)
    except (TypeError, ValueError):
        return RETRY_WAIT_SEC


def _decisions_summary(data: dict) -> dict:
    out = {}
    for ans in data.get("answers", []) or []:
        probs = sorted(ans.get("probabilities", []) or [], key=lambda p: p.get("probability", 0.0), reverse=True)
        if ans.get("name") == "verdict":
            out["p_warn"] = next((p.get("probability") for p in probs if p.get("value") == "warn"), None)
        elif ans.get("name") == "article":
            out["article_top3"] = [[p.get("value"), round(float(p.get("probability", 0.0)), 4)] for p in probs[:3]]
    return out


def _recording_post(url, *args, **kw):
    resp = None
    for attempt in range(MAX_TRANSIENT_RETRIES + 1):
        t0 = time.time()
        resp = _real_post(url, *args, **kw)
        rec = {"api": "decisions", "model": vd.DECISIONS_MODEL, "in": 0, "cached": 0, "out": 0,
               "sec": round(time.time() - t0, 3), "status": resp.status_code}
        try:
            data = resp.json()
            u = data.get("usage", {}) or {}
            rec["in"] = u.get("input_tokens", 0) or 0
            rec["cached"] = (u.get("input_tokens_details") or {}).get("cached_tokens", 0) or 0
            if resp.status_code == 200:
                rec.update(_decisions_summary(data))
        except Exception:
            pass
        _calls().append(rec)
        if resp.status_code not in TRANSIENT_STATUS or attempt == MAX_TRANSIENT_RETRIES:
            return resp
        wait = _retry_wait(resp.headers)
        rec["retry_wait_sec"] = wait
        time.sleep(wait)
    return resp


_orig_load_prompt = vd._load_prompt
_head_cache: dict[str, str] = {}


def _head_prompt(filename: str, default: str = "") -> str:
    if filename not in _head_cache:
        r = subprocess.run(
            ["git", "-C", str(REPO), "show", f"HEAD:lambda/app_inspect/services/data/prompts/{filename}"],
            capture_output=True, text=True)
        _head_cache[filename] = r.stdout if r.returncode == 0 else ""
    return _head_cache[filename] or _orig_load_prompt(filename, default)


def install_patches(prompts_from_head: bool = False) -> None:
    vd.requests.post = _recording_post
    vd._load_prompt = _head_prompt if prompts_from_head else _orig_load_prompt


def load_api_key() -> str:
    """OPENAI_API_KEY（環境変数）か、リポジトリの .env の LLM_API_KEY（開発用のキー）。値は表示しない"""
    if os.environ.get("OPENAI_API_KEY"):
        return os.environ["OPENAI_API_KEY"]
    env = REPO / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.startswith("LLM_API_KEY="):
                v = line.split("=", 1)[1].strip().strip('"').strip("'")
                if v:
                    return v
    raise RuntimeError("OPENAI_API_KEY（または .env の LLM_API_KEY）がありません")


_client = None
_client_lock = threading.Lock()


def get_client(prompts_from_head: bool = False) -> RecordingClient:
    global _client
    with _client_lock:
        if _client is None:
            install_patches(prompts_from_head)
            _client = RecordingClient(OpenAI(api_key=load_api_key(), max_retries=2, timeout=60))
    return _client


def cost_of(calls: list[dict]) -> float:
    total = 0.0
    for c in calls:
        p = PRICES.get((c.get("api"), c.get("model")))
        if not p:
            continue
        cached = c.get("cached", 0) or 0
        total += ((c.get("in", 0) - cached) * p["in"] + cached * p["cached"] + c.get("out", 0) * p["out"]) / 1e6
    return total


class VoteDetector(vd.ViolationDetector):
    """Run the production prompt calls without the early exits or article selection."""

    def _request_bedrock_json(self, prompt, *, max_tokens=512, system=None):
        result = super()._request_bedrock_json(prompt, max_tokens=max_tokens, system=system)
        if system == vd._load_prompt(vd._AUTHOR_VERIFICATION_PROMPT):
            self.verifier_decision = result.get("decision")
        return result

    def _vote_stage(self, stage, call):
        for attempt in range(3):
            first_call = len(_calls())
            try:
                return call()
            except (ConnectTimeoutError, EndpointConnectionError, ReadTimeoutError) as error:
                if attempt == 2:
                    raise ValueError(f"{stage}: {type(error).__name__}") from None
            except ValueError:
                attempt_calls = _calls()[first_call:]
                stop_reason = attempt_calls[-1].get("stop_reason") if attempt_calls else None
                if stop_reason in ("content_filtered", "guardrail_intervened"):
                    raise ValueError(f"{stage}: {stop_reason}") from None
                if attempt == 2:
                    raise ValueError(f"{stage}: invalid model response") from None

    def collect(self, text, baseline, exact_translate_or):
        def judge(value, mode):
            return self._judge_chat_decision(value, self.articles, {}, "bedrock", mode)

        if baseline is None:
            baseline = self._vote_stage("baseline", lambda: judge(text, "bedrock"))["decision"] == "warn"
        errors = []
        orig = None
        try:
            orig = self._vote_stage("v2 original", lambda: judge(text, "bedrock_translate_or_v2"))
        except ValueError as error:
            errors.append(str(error))
        changed = None
        trans = None
        try:
            translation = self._vote_stage("translation", lambda: self._translate_post_to_english_v2(text))
            changed = translation.strip() != text.strip()
            trans = self._vote_stage("v2 translated", lambda: judge(translation, "bedrock_translate_or_v2"))
        except ValueError as error:
            errors.append(str(error))
        trans_warn = changed and trans is not None and trans["decision"] == "warn"
        post = {"original": text}
        if trans_warn and (orig is None or orig["decision"] == "safe"):
            suspect = trans["reason"]
            post["english_translation"] = translation
        elif orig is not None:
            # With no v2 warning, use its original-text hypothesis for this forced call.
            suspect = orig["reason"]
        else:
            suspect = trans["reason"] if trans is not None else ""

        def verify():
            self.verifier_decision = None
            try:
                self._verify_author_conduct(post, self.articles, suspect)
            except ValueError:
                if self.verifier_decision not in ("warn", "safe"):
                    raise
                return False
            return True

        verification_valid = None
        try:
            verification_valid = self._vote_stage("verifier", verify)
        except ValueError as error:
            errors.append(str(error))
        votes = {
            "vote_baseline": int(baseline),
            "vote_v2_orig": int(orig["decision"] == "warn") if orig is not None else None,
            "vote_v2_trans": int(trans["decision"] == "warn") if trans is not None else None,
            "vote_verifier": (int(self.verifier_decision == "warn")
                              if verification_valid is not None else None),
            "translation_changed": changed,
            "verification_valid": verification_valid,
        }
        if exact_translate_or:
            # V1 uses its own translator and the baseline judge on the translation.
            translated_baseline = False
            try:
                if not baseline:
                    v1 = self._vote_stage("v1 translation", lambda: self._translate_post_to_english(text))
                    if v1.strip() != text.strip():
                        verdict = self._vote_stage("v1 translated", lambda: judge(v1, "bedrock"))
                        translated_baseline = verdict["decision"] == "warn"
            except ValueError as error:
                errors.append(str(error))
                votes["vote_baseline_trans"] = None
            else:
                votes["vote_baseline_trans"] = int(translated_baseline)
        if errors:
            votes["stage_errors"] = errors
        return votes


def collect_votes(text: str, model: str | None, region: str | None,
                  baseline: bool | None = None, exact_translate_or: bool = False) -> dict:
    if _bedrock_auth_failed.is_set():
        raise RuntimeError(BEDROCK_AUTH_FAILURE)
    model = model or vd.bedrock_model_id()
    det = VoteDetector(
        openai_client=None, judge_model=model, detection_mode="bedrock",
        bedrock_client=RecordingBedrockClient(vd.create_bedrock_client(region or vd.bedrock_region())),
        bedrock_model=model,
    )
    _tl.calls = []
    start = time.monotonic()
    try:
        votes = det.collect(text, baseline, exact_translate_or)
    except Exception as exc:
        if _bedrock_auth_failed.is_set():
            raise RuntimeError(BEDROCK_AUTH_FAILURE) from None
        votes = {}
        error = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
    else:
        error = None
    return {
        "votes": votes, "error": error, "method": "bedrock_roc",
        "latency_sec": round(time.monotonic() - start, 3),
        "calls": list(_tl.calls), "cost_usd": round(cost_of(_tl.calls), 7),
    }


def detect(text: str, mode: str = "decisions", model: str | None = None, retries: int = 2,
           prompts_from_head: bool = False, region: str | None = None) -> dict:
    """本番の ViolationDetector で 1 投稿を判定し、評価用の結果を返す（判定の失敗は error に入る）"""
    if mode in vd.BEDROCK_MODES:
        if _bedrock_auth_failed.is_set():
            raise RuntimeError(BEDROCK_AUTH_FAILURE)
        model = model or vd.bedrock_model_id()
        with _client_lock:
            install_patches(prompts_from_head)
            bedrock = RecordingBedrockClient(vd.create_bedrock_client(region or vd.bedrock_region()))
        client = None
    else:
        model = model or MODELS[mode]
        client = get_client(prompts_from_head)
        bedrock = None
    det = vd.ViolationDetector(openai_client=client, judge_model=model, detection_mode=mode,
                               bedrock_client=bedrock, bedrock_model=model if bedrock else None)
    last_err = ""
    _tl.calls = []
    t0 = time.monotonic()
    for attempt in range(retries + 1):
        first_call = len(_tl.calls)
        try:
            res = det.detect(text)
        except Exception as e:  # detect は通常は例外を外に出さないが、念のため
            last_err = f"exception: {type(e).__name__}" if bedrock else f"exception: {e}"
            continue
        if bedrock and _bedrock_auth_failed.is_set():
            raise RuntimeError(BEDROCK_AUTH_FAILURE)
        calls = list(_tl.calls)
        attempt_calls = calls[first_call:]
        if res.reason.startswith(ERROR_PREFIX):
            last_err = res.reason[:300]
            # API のエラーは Converse 呼び出し内で再試行済み。JSON の判定失敗は投稿単位で再試行する。
            if bedrock and attempt_calls and attempt_calls[-1].get("error_code"):
                break
            continue
        sec = round(time.monotonic() - t0, 3)
        dec = next((c for c in attempt_calls if c.get("api") == "decisions" and c.get("status") == 200), {})
        translation_called = any(c.get("stage") == "translation" for c in attempt_calls)
        return {"error": None, "is_violation": bool(res.is_violation), "article_id": res.article_id,
                "translation_called": translation_called, "verification_failed": res.verification_failed,
                "confidence": res.confidence, "method": res.method, "latency_sec": sec,
                "attempts": attempt + 1, "p_warn": dec.get("p_warn"), "article_top3": dec.get("article_top3"),
                "calls": calls, "cost_usd": round(cost_of(calls), 7)}
    calls = list(_tl.calls)
    return {"error": last_err, "is_violation": None, "article_id": None, "confidence": None, "method": None,
            "latency_sec": None, "attempts": attempt + 1, "p_warn": None, "article_top3": None,
            "calls": calls, "cost_usd": round(cost_of(calls), 7)}
