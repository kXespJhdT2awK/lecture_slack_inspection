"""違反検出モジュール: 全条文 → LLM 判定

旧仕様の RAG (関連条文 top_k=3 抽出) と NG ワード即確定経路は廃止済。
context が十分広いモデルを用いる前提かつ、条文数も少数 (24+α) なので、
articles.json + extra_articles (WS ローカルルール) を全部 LLM に渡す方式に統一。
"""
from functools import lru_cache
import json
import logging
import os
import random
import re
import time
import unicodedata
from dataclasses import dataclass
from typing import Callable, Optional

import boto3
import requests
from botocore.config import Config
from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)

DECISIONS_API_URL = "https://api.openai.com/v1/decisions"
DECISIONS_MODEL = "gpt-6-luna"
DECISIONS_TIMEOUT_SECONDS = 10
DECISION_WARN_THRESHOLD = 0.5

DEFAULT_BEDROCK_MODEL_ID = "us.amazon.nova-lite-v1:0"
DEFAULT_BEDROCK_REGION = "us-east-1"
BEDROCK_METHODS = {
    "bedrock": "Bedrock",
    "bedrock_multilingual": "Bedrock Multilingual",
    "bedrock_translate_or": "Bedrock Translate OR",
    "bedrock_translate_or_v2": "Bedrock Translate OR v2",
    "bedrock_translate_or_v3": "Bedrock Translate OR v3",
}
BEDROCK_MODES = tuple(BEDROCK_METHODS)
BEDROCK_RETRYABLE_ERRORS = {"ThrottlingException", "ServiceUnavailable", "ServiceUnavailableException"}
REVIEW_RESERVE_SECONDS = 10
MIN_REQUEST_SECONDS = 1

TOP_K = 3

_DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
_COMMON_DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "common", "data")

_PROMPTS_DIR = os.path.join(_DATA_DIR, "prompts")
_RESPONSE_FORMAT_PATH = os.path.join(_PROMPTS_DIR, "judge_violation.response_format.json")

_DECISION_TEXT_PLACEHOLDER = "(input の投稿)"
_AUTHOR_VERIFICATION_PROMPT = "verify_author_conduct.txt"
_AUTHOR_SAFE_CONTEXTS = (
    "rule_question", "third_party_report", "approved_announcement",
    "permitted_exchange", "self_introduction", "quotation_for_discussion",
)

_RESPONSE_FORMAT_CACHE: Optional[dict] = None

_DEFAULT_JUDGE_PROMPT = """あなたはSlack投稿のガイドライン違反を判定するアシスタントです。

## 関連する規約条文
{{articles_text}}

## 投稿内容
{{text}}

## タスク
この投稿が上記の規約条文に違反しているか判定してください。

## 出力形式（JSON）
{"violation_score": 0から100までの整数, "confidence": 0.0-1.0, "article_id": "該当条文のID", "category": "違反カテゴリ", "reason": "判定理由"}

JSONのみを出力してください。
"""


def _load_json_list(path: str, key: str) -> list:
    if not path or not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return json.load(f).get(key, [])


def _read_text(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


@lru_cache
def _load_prompt(filename: str, default: str = "") -> str:
    path = os.path.join(_PROMPTS_DIR, filename)
    if os.path.exists(path):
        return _read_text(path)
    return default


def _get_response_format() -> dict:
    """response_format を初回だけロード (無ければ json_object)"""
    global _RESPONSE_FORMAT_CACHE
    if _RESPONSE_FORMAT_CACHE is not None:
        return _RESPONSE_FORMAT_CACHE

    if os.path.exists(_RESPONSE_FORMAT_PATH):
        with open(_RESPONSE_FORMAT_PATH, encoding="utf-8") as f:
            _RESPONSE_FORMAT_CACHE = json.load(f)
    else:
        _RESPONSE_FORMAT_CACHE = {"type": "json_object"}
    return _RESPONSE_FORMAT_CACHE


def _articles_text(articles: list) -> str:
    return "\n".join(
        [f"- {a['id']} {a.get('article', '')}: {a.get('content', '')}" for a in articles]
    )


def _render_template(template: str, **vars: str) -> str:
    """{{ var }} を最小実装で置換 (依存追加なし)"""
    out = template
    for k, v in vars.items():
        out = re.sub(r"{{\s*" + re.escape(k) + r"\s*}}", lambda _m: str(v), out)
    return out


def _has_substantial_non_latin_text(text: str) -> bool:
    # Slack references and URLs may contain names in any script. Slack link
    # labels are visible to readers and may themselves contain untranslated prose.
    text = re.sub(r"<[^<>|]+\|([^<>]+)>", r" \1 ", text)
    text = re.sub(r"<[^<>]+>|https?://\S+", " ", text)
    letters = [char for char in text if char.isalpha()]
    non_latin = sum(not unicodedata.name(char, "").startswith("LATIN ") for char in letters)
    return non_latin >= 3 and (non_latin >= 12 or 4 * non_latin >= len(letters))


def bedrock_enabled() -> bool:
    return os.getenv("DETECTION_MODE", "").strip().lower() in BEDROCK_MODES


def bedrock_model_id() -> str:
    return os.getenv("BEDROCK_MODEL_ID") or DEFAULT_BEDROCK_MODEL_ID


def bedrock_region() -> str:
    return os.getenv("BEDROCK_REGION") or DEFAULT_BEDROCK_REGION


def _retry_setting(name: str, default: int, maximum: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
        if 0 <= value <= maximum:
            return value
    except ValueError:
        pass
    logger.warning("Invalid %s; using %s", name, default)
    return default


@lru_cache(maxsize=36)
def create_bedrock_client(region: str, timeout: int = 35):
    connect_timeout = min(5, timeout / 4)
    return boto3.client(
        "bedrock-runtime",
        region_name=region,
        config=Config(
            connect_timeout=connect_timeout,
            read_timeout=min(30, timeout - connect_timeout),
            retries={"total_max_attempts": 1},
        ),
    )


@dataclass
class DetectionResult:
    is_violation: bool
    confidence: float
    method: str
    article_id: Optional[str]
    category: Optional[str]
    reason: str
    verification_failed: bool = False
    undetermined: bool = False


class ViolationDetector:
    def __init__(
        self,
        openai_client,
        judge_model: str,
        articles_path: Optional[str] = None,
        detection_mode: Optional[str] = None,
        *,
        bedrock_client=None,
        bedrock_model: Optional[str] = None,
        bedrock_region_name: Optional[str] = None,
        remaining_time_ms: Callable[[], int] | None = None,
    ):
        self.client = openai_client
        self.judge_model = judge_model
        self.bedrock_client = bedrock_client
        self.bedrock_model = bedrock_model or bedrock_model_id()
        self.bedrock_region = bedrock_region_name or bedrock_region()
        self.remaining_time_ms = remaining_time_ms

        mode_raw = detection_mode if detection_mode is not None else os.environ.get("DETECTION_MODE")
        mode = mode_raw.strip().lower() if mode_raw else ""
        if not mode:
            mode = "auto"
        elif mode not in ("auto", "llm_score", "decisions", "luna", *BEDROCK_MODES):
            logger.warning("Unknown detection mode '%s', falling back to 'auto'", mode_raw)
            mode = "auto"

        if mode == "auto":
            judge_model_norm = (self.judge_model or "").strip().lower()
            if judge_model_norm.startswith("gpt-4o-mini"):
                resolved_mode = "llm_score"
            else:
                resolved_mode = "decisions"
            logger.info(
                "detection_mode=%s (auto, judge_model=%s)",
                resolved_mode,
                self.judge_model,
            )
            self.detection_mode = resolved_mode
        else:
            self.detection_mode = mode

        self.articles = _load_json_list(
            articles_path or os.path.join(_COMMON_DATA_DIR, "articles.json"),
            "articles",
        )
        self._article_title_by_id = {a["id"]: a.get("article", a["id"]) for a in self.articles}
        self._article_id_by_title = {
            a.get("article"): a["id"] for a in self.articles if a.get("article")
        }

    def detect(self, text: str, extra_articles: Optional[list] = None) -> DetectionResult:
        """articles.json + extra_articles を全部 LLM に渡して判定。

        extra_articles は WS ローカルルール条文。
        各要素は {id, article, content, [category, regulation]} を持つ想定。
        """
        articles = list(self.articles)
        if extra_articles:
            articles.extend(extra_articles)
            # 追加条文の id ↔ article マッピングを動的に拡張 (表示用解決のため)
            for a in extra_articles:
                aid = a.get("id")
                article = a.get("article", aid)
                if aid:
                    self._article_title_by_id[aid] = article
                if article:
                    self._article_id_by_title[article] = aid

        if self.detection_mode == "decisions":
            try:
                result = self._judge_by_decisions(text, articles)
                method = "Decisions"
            except Exception as e:
                logger.warning("Decisions API failed, falling back to chat completions: %s", e)
                result = self._judge_by_chat_pipeline(text, articles)
                method = "LLM-fallback"
        elif self.detection_mode == "luna":
            result = self._judge_by_chat_pipeline(text, articles)
            method = "Luna"
        elif self.detection_mode in BEDROCK_MODES:
            result = self._judge_by_chat_pipeline(text, articles, backend="bedrock")
            method = BEDROCK_METHODS[self.detection_mode]
        else:
            result = self._judge_by_llm(text, articles)
            method = "LLM"

        aid = self._normalize_article_id(result.get("article_id"))
        title = self._article_title_by_id.get(aid) if aid else None
        reason = result.get("reason", "")
        if aid and title:
            reason = f"[{aid} {title}] {reason}"

        category = result.get("category")
        if aid:
            for a in articles:
                if a.get("id") == aid:
                    category = a.get("category")
                    break

        return DetectionResult(
            is_violation=bool(result.get("is_violation", False)),
            confidence=float(result.get("confidence", 0.0)),
            method=method,
            article_id=aid,
            category=category,
            reason=reason,
            verification_failed=result.get("verification_failed", False),
            undetermined=result.get("undetermined", False),
        )

    def _normalize_article_id(self, article_id: Optional[str]) -> Optional[str]:
        if not article_id:
            return None
        s = str(article_id).strip()
        if not s:
            return None

        # 条文一覧にある ID であればそのまま返す (切り詰めない)
        if s in self._article_title_by_id:
            return s

        # よくある「A-001 ...」形式から ID 部分だけ抜く (枝番付き・ローマ数字も対応)
        m = re.match(r"^([A-Za-z0-9]+(?:-[A-Za-z0-9]+)+)", s)
        if m:
            candidate = m.group(1)
            if candidate in self._article_title_by_id:
                s = candidate

        # title を返してきた場合は ID に戻す
        if s not in self._article_title_by_id and s in self._article_id_by_title:
            s = self._article_id_by_title[s]

        return s

    def _judge_by_llm(self, text: str, articles: list) -> dict:
        articles_text = _articles_text(articles)

        template = _load_prompt("judge_violation.txt", _DEFAULT_JUDGE_PROMPT)
        prompt = _render_template(template, text=text, articles_text=articles_text)

        messages = [{"role": "user", "content": prompt}]
        response_format = _get_response_format()

        try:
            resp = self._chat_client().chat.completions.create(
                model=self.judge_model,
                messages=messages,
                response_format=response_format,
            )

            content = (resp.choices[0].message.content or "").strip()
            r = json.loads(content)
            if not isinstance(r, dict) or "violation_score" not in r:
                raise ValueError("OpenAI response is missing violation_score")
            score = r["violation_score"]
            if type(score) is not int or not 0 <= score <= 100:
                raise ValueError("OpenAI returned an invalid violation score")
            confidence = float(r.get("confidence", 0.5))
            if not 0 <= confidence <= 1:
                raise ValueError("OpenAI returned invalid confidence")

            return {
                "is_violation": score >= 51,
                "confidence": confidence,
                "article_id": r.get("article_id"),
                "category": r.get("category"),
                "reason": r.get("reason", ""),
            }
        except Exception as e:
            return {
                "is_violation": False,
                "confidence": 0.0,
                "article_id": None,
                "category": None,
                "reason": f"LLM判定エラー: {e}",
                "undetermined": True,
            }

    def _choose_article(self, text: str, candidates: list[dict], backend: str = "luna") -> dict:
        if not candidates:
            raise ValueError("candidates cannot be empty")
        candidates_text = "\n".join(
            [
                f"- {c.get('id', '')} {c.get('article') or ''} [{c.get('category') or ''}]: {c.get('content') or ''}"
                for c in candidates
            ]
        )
        guide = _load_prompt("article_guide.txt")
        template = _load_prompt("judge_article.txt")
        prompt_template = _render_template(
            template, article_guide=guide, candidates_text=candidates_text
        )
        prompt = _render_template(prompt_template, text=text)

        candidate_ids = [c["id"] for c in candidates if "id" in c]
        response_format = {
            "type": "json_schema",
            "json_schema": {
                "name": "article_choice",
                "strict": True,
                "schema": {
                    "type": "object",
                    "properties": {
                        "article_id": {"type": "string", "enum": candidate_ids},
                        "reason": {"type": "string"},
                    },
                    "required": ["article_id", "reason"],
                    "additionalProperties": False,
                },
            },
        }

        r = self._request_json(prompt, response_format, backend)
        if backend == "bedrock" and (
            r.get("article_id") not in candidate_ids or not isinstance(r.get("reason"), str)
        ):
            raise ValueError("Bedrock returned an invalid article choice")
        return {
            "article_id": r.get("article_id"),
            "reason": r.get("reason", ""),
        }

    def _pick_article(
        self,
        text: str,
        candidate_ids: list[str],
        articles: list,
        fallback_reason: str,
        backend: str = "luna",
    ) -> tuple[Optional[str], str]:
        article_by_id = {a["id"]: a for a in articles}
        candidate_dicts = [article_by_id[cid] for cid in candidate_ids if cid in article_by_id]
        try:
            chosen = self._choose_article(text, candidate_dicts, backend)
            return chosen.get("article_id"), chosen.get("reason", "")
        except Exception as e:
            logger.warning("Article choice failed: %s", type(e).__name__ if backend == "bedrock" else e)
            fallback_id = candidate_dicts[0]["id"] if candidate_dicts else None
            return fallback_id, fallback_reason

    def _judge_by_decisions(self, text: str, articles: list) -> dict:
        articles_text = _articles_text(articles)

        template = _load_prompt("judge_decision.txt")
        rendered_template = _render_template(template, articles_text=articles_text)

        guide = _load_prompt("article_guide.txt")
        article_instructions = (
            "この投稿が警告の対象だとしたら、最も当てはまる条文を 1 つ選ぶ。\n\n"
            + guide
            + "\n## 条文\n"
            + articles_text
        )

        payload = {
            "model": DECISIONS_MODEL,
            "input": f"## 投稿内容\n```\n{text}\n```",
            "questions": [
                {
                    "type": "choice",
                    "name": "verdict",
                    "instructions": f"{rendered_template}\n運営がこの投稿者に警告を送るべきなら warn、そうでなければ safe を選ぶ。",
                    "choices": [{"value": "warn"}, {"value": "safe"}],
                },
                {
                    "type": "choice",
                    "name": "article",
                    "instructions": article_instructions,
                    "choices": [{"value": a["id"]} for a in articles],
                },
            ],
        }

        resp = requests.post(
            DECISIONS_API_URL,
            headers={
                "Authorization": f"Bearer {self.client.api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=self._request_timeout(DECISIONS_TIMEOUT_SECONDS),
        )
        resp.raise_for_status()

        data = resp.json()
        answers = data.get("answers", [])

        verdict_ans = next((ans for ans in answers if ans.get("name") == "verdict"), None)
        if not verdict_ans:
            raise ValueError("verdict answer is missing in Decisions API response")
        if verdict_ans.get("type") != "choice":
            raise ValueError(f"verdict answer type is not 'choice': {verdict_ans.get('type')}")

        p_warn = None
        for p in verdict_ans.get("probabilities", []):
            if p.get("value") == "warn":
                p_warn = p.get("probability")
                break

        if p_warn is None:
            raise ValueError("warn probability is missing in verdict answer")

        p_warn = float(p_warn)
        if not 0 <= p_warn <= 1:
            raise ValueError("Invalid warn probability in Decisions API response")

        article_ans = next((ans for ans in answers if ans.get("name") == "article"), None)
        if not article_ans:
            raise ValueError("article answer is missing in Decisions API response")
        if article_ans.get("type") != "choice":
            raise ValueError(f"article answer type is not 'choice': {article_ans.get('type')}")

        article_probs = article_ans.get("probabilities", [])
        sorted_probs = sorted(
            article_probs,
            key=lambda x: x.get("probability", 0.0),
            reverse=True,
        )
        candidate_ids = [p["value"] for p in sorted_probs if "value" in p][:TOP_K]

        article_by_id = {a["id"]: a for a in articles}
        candidate_ids = [cid for cid in candidate_ids if cid in article_by_id]

        is_warn = (p_warn >= DECISION_WARN_THRESHOLD)
        fallback_reason = f"Decisions API: P(warn)={p_warn:.2f}"

        if is_warn:
            article_id, reason = self._pick_article(
                text, candidate_ids, articles, fallback_reason
            )
        else:
            article_id = None
            reason = fallback_reason

        return {
            "is_violation": is_warn,
            "confidence": p_warn,
            "article_id": article_id,
            "reason": reason,
            "candidates": candidate_ids,
        }

    def _request_timeout(self, maximum: int, *, after_delay: float = 0) -> int:
        if self.remaining_time_ms is None:
            return maximum
        seconds = self.remaining_time_ms() / 1000 - REVIEW_RESERVE_SECONDS - after_delay
        if seconds < MIN_REQUEST_SECONDS:
            raise TimeoutError("Lambda inference time budget exhausted")
        return min(maximum, int(seconds))

    def _chat_client(self):
        if self.remaining_time_ms is None:
            return self.client
        return self.client.with_options(timeout=self._request_timeout(30), max_retries=0)

    def _converse_with_retry(self, request: dict) -> dict:
        max_retries = _retry_setting("BEDROCK_MAX_RETRIES", default=2, maximum=10)
        base_delay = _retry_setting("BEDROCK_RETRY_BASE_MS", default=200, maximum=10000)
        max_delay = _retry_setting("BEDROCK_RETRY_MAX_MS", default=1000, maximum=10000)

        for attempt in range(max_retries + 1):
            timeout = self._request_timeout(35)
            client = self.bedrock_client
            if client is None:
                client = create_bedrock_client(self.bedrock_region, timeout)
            try:
                return client.converse(**request)
            except ClientError as error:
                code = error.response.get("Error", {}).get("Code")
                if code not in BEDROCK_RETRYABLE_ERRORS or attempt >= max_retries:
                    raise
                delay = random.uniform(0, min(max_delay, base_delay * 2 ** attempt)) / 1000
                self._request_timeout(35, after_delay=delay)
                time.sleep(delay)

    def _request_bedrock_json(
        self, prompt: str, *, max_tokens: int = 512, system: Optional[str] = None,
    ) -> dict:
        # Nova v1 は Structured Outputs 非対応。出力形式を指示し、呼び出し元で検証する。
        request = {
            "modelId": self.bedrock_model,
            "messages": [{"role": "user", "content": [{"text": prompt}]}],
            "inferenceConfig": {"maxTokens": max_tokens, "temperature": 0},
        }
        if system is not None:
            request["system"] = [{"text": system}]
        resp = self._converse_with_retry(request)
        if resp.get("stopReason") != "end_turn":
            raise ValueError(f"Bedrock did not finish the response ({resp.get('stopReason')})")
        content = "".join(block.get("text", "") for block in resp["output"]["message"]["content"]).strip()
        fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", content, re.IGNORECASE | re.DOTALL)
        data = json.loads(fenced.group(1) if fenced else content)
        if not isinstance(data, dict):
            raise ValueError("Bedrock did not return a JSON object")
        return data

    def _request_json(self, prompt: str, response_format: dict, backend: str) -> dict:
        if backend == "bedrock":
            return self._request_bedrock_json(prompt)

        resp = self._chat_client().chat.completions.create(
            model=self.judge_model,
            messages=[{"role": "user", "content": prompt}],
            response_format=response_format,
        )
        content = (resp.choices[0].message.content or "").strip()
        data = json.loads(content)
        if not isinstance(data, dict):
            raise ValueError("OpenAI did not return a JSON object")
        return data

    def _translate_post_to_english(
        self, text: str, *, system: Optional[str] = None,
    ) -> str:
        response = self._request_bedrock_json(
            json.dumps({"post": text}, ensure_ascii=False),
            system=system if system is not None else _load_prompt("translate_post_to_english.txt"),
            max_tokens=4096,
        )
        translation = response.get("translation")
        if response.keys() != {"translation"} or not isinstance(translation, str):
            raise ValueError("Bedrock returned an invalid translation")
        if text.strip() and not translation.strip():
            raise ValueError("Bedrock returned an empty translation")
        return translation

    def _translate_post_to_english_v2(self, text: str) -> str:
        system = _load_prompt("translate_post_to_english_v2.txt")
        translation = self._translate_post_to_english(text, system=system)
        if translation.strip() == text.strip() or _has_substantial_non_latin_text(translation):
            translation = self._translate_post_to_english(
                text,
                system=system + (
                    "\nStrict retry: check every clause, including quotations, for untranslated"
                    " wording. Translate all non-English prose into English. Preserve who did or"
                    " said what to whom, stated refusals, and expressed intent. If the source is"
                    " already English or has no translatable prose, copy it verbatim."
                ),
            )
        # An unchanged reply needs no second judgment. A partly translated reply
        # can still supply evidence, but the original is retained for article selection.
        return translation

    def _verify_author_conduct(self, post: dict, articles: list, suspected_conduct: str) -> dict:
        context = {
            "rules": _articles_text(articles),
            "moderation_guide": _load_prompt("article_guide.txt"),
            "suspected_conduct": suspected_conduct,
            **post,
        }
        decision = self._request_bedrock_json(
            json.dumps(context, ensure_ascii=False),
            max_tokens=256,
            system=_load_prompt(_AUTHOR_VERIFICATION_PROMPT),
        )
        quote = decision.get("quote")
        if (
            decision.get("decision") not in ("warn", "safe")
            or not isinstance(quote, str)
            or (quote and quote not in post["original"])
            or (decision["decision"] == "safe" and (
                decision.get("safe_context") not in _AUTHOR_SAFE_CONTEXTS or not quote.strip()
            ))
        ):
            raise ValueError("Bedrock returned an invalid author verification")
        return decision

    def _judge_chat_decision(
        self, text: str, articles: list, response_format: dict, backend: str, mode: str,
    ) -> dict:
        articles_text = _articles_text(articles)

        if mode == "bedrock_multilingual":
            prompt = _render_template(
                _load_prompt("judge_decision_multilingual.txt"),
                articles_text=articles_text,
                post_json=json.dumps({"original": text}, ensure_ascii=False),
            )
        elif mode == "bedrock_translate_or_v2":
            prompt = _render_template(
                _load_prompt("judge_decision_translate_or_v2.txt"),
                articles_text=articles_text,
                post_json=json.dumps({"post": text}, ensure_ascii=False),
            )
        else:
            template = _load_prompt("judge_decision.txt")
            prompt = _render_template(template, articles_text=articles_text).replace(
                _DECISION_TEXT_PLACEHOLDER, text
            )
            prompt += _load_prompt("article_guide.txt") + _load_prompt("judge_decision_chat_output.txt")

        r = self._request_json(prompt, response_format, backend)
        if (
            r.get("decision") not in ("warn", "safe")
            or not isinstance(r.get("reason"), str)
            or not isinstance(r.get("candidates"), list)
            or any(not isinstance(cid, str) for cid in r["candidates"])
        ):
            raise ValueError("Model returned an invalid warning decision")
        return r

    def _judge_by_chat_pipeline(self, text: str, articles: list, backend: str = "luna") -> dict:
        article_ids = [a["id"] for a in articles]
        response_format = {
            "type": "json_schema",
            "json_schema": {
                "name": "warn_decision_cands",
                "strict": True,
                "schema": {
                    "type": "object",
                    "properties": {
                        "decision": {"type": "string", "enum": ["warn", "safe"]},
                        "candidates": {
                            "type": "array",
                            "items": {"type": "string", "enum": article_ids},
                        },
                        "reason": {"type": "string"},
                    },
                    "required": ["decision", "candidates", "reason"],
                    "additionalProperties": False,
                },
            },
        }

        try:
            mode = self.detection_mode
            verify_disagreement = mode == "bedrock_translate_or_v3"
            initial_mode = "bedrock" if verify_disagreement else mode
            r = self._judge_chat_decision(text, articles, response_format, backend, initial_mode)
            article_text = text
            verification_failed = False

            if verify_disagreement and r["decision"] == "safe":
                mode = "bedrock_translate_or_v2"
                r = self._judge_chat_decision(text, articles, response_format, backend, mode)

            post = {"original": text}
            if mode in ("bedrock_translate_or", "bedrock_translate_or_v2") and r["decision"] == "safe":
                if mode == "bedrock_translate_or_v2":
                    translation = self._translate_post_to_english_v2(text)
                else:
                    translation = self._translate_post_to_english(text)
                if translation.strip() != text.strip():
                    translated = self._judge_chat_decision(translation, articles, response_format, backend, mode)
                    if translated["decision"] == "warn":
                        r = translated
                        post["english_translation"] = translation
                        article_text = json.dumps(post, ensure_ascii=False)

            if verify_disagreement and mode == "bedrock_translate_or_v2" and r["decision"] == "warn":
                # Keep the v2 warning if verification cannot support clearing it.
                try:
                    verification = self._verify_author_conduct(post, articles, r["reason"])
                except Exception as e:
                    logger.warning("Bedrock author verification failed: %s", type(e).__name__)
                    verification_failed = True
                else:
                    if verification["decision"] == "safe":
                        r = {"decision": "safe", "candidates": [], "reason": verification["quote"]}

            is_warn = (r.get("decision") == "warn")
            step1_reason = r.get("reason", "")

            valid_ids = {a["id"] for a in articles}
            raw_candidates = r.get("candidates", [])
            if not isinstance(raw_candidates, list):
                raw_candidates = []

            candidate_ids = []
            for cid in raw_candidates:
                if cid in valid_ids and cid not in candidate_ids:
                    candidate_ids.append(cid)
                    if len(candidate_ids) == TOP_K:
                        break

            if not candidate_ids:
                if "11-xvi" in valid_ids:
                    candidate_ids = ["11-xvi"]
                elif articles:
                    candidate_ids = [articles[0]["id"]]
                else:
                    candidate_ids = []

            if is_warn:
                meaning = r.get("meaning")
                if (self.detection_mode == "bedrock_multilingual"
                        and isinstance(meaning, str) and meaning.strip()):
                    article_text = json.dumps(
                        {"original": text, "stage1_english_interpretation": meaning},
                        ensure_ascii=False,
                    )
                article_id, step2_reason = self._pick_article(
                    article_text, candidate_ids, articles, step1_reason, backend
                )
                final_reason = f"[{backend}] {step2_reason}"
            else:
                article_id = None
                final_reason = f"[{backend}] {step1_reason}"

            return {
                "is_violation": is_warn,
                "confidence": 0.8 if is_warn else 0.2,
                "article_id": article_id,
                "reason": final_reason,
                "candidates": candidate_ids,
                "verification_failed": verification_failed,
            }
        except Exception as e:
            error = e
            if backend == "bedrock":
                # AWS のエラーメッセージには ARN やアカウント ID が入ることがある。
                error = e.response.get("Error", {}).get("Code") if isinstance(e, ClientError) else type(e).__name__
            return {
                "is_violation": False,
                "confidence": 0.0,
                "article_id": None,
                "category": None,
                "reason": f"LLM判定エラー: {error}",
                "undetermined": True,
            }
