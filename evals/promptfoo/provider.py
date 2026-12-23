"""promptfoo の Python のプロバイダー。本番の判定のコード（ViolationDetector）で 1 投稿を判定する。

promptfooconfig.yml の providers の config:
  mode: decisions（新方式。既定）／luna（予備経路だけ）／llm_score（旧方式）／bedrock（Nova）／bedrock_multilingual（Nova の多言語判定）／bedrock_translate_or（Nova の英訳を再判定）／bedrock_translate_or_v2（行為の判定基準と英訳再試行を追加）／bedrock_translate_or_v3（v2 のみの警告で投稿者自身の行為を確認）
  model: 判定のモデル（省略時は mode ごとの既定。decisions・luna は gpt-6-luna、llm_score は gpt-4o-mini、Bedrock の方式は BEDROCK_MODEL_ID）
  region: Bedrock のリージョン（省略時は BEDROCK_REGION、既定は us-east-1）
  prompts_from_head: true なら、プロンプトを git の HEAD の版から読む（既定は false＝作業ツリーの版）
  collect_votes: true なら、ROC 評価用に各段の判定を取得する
  baseline_results: 同じ投稿・反復のベースライン判定を再利用する promptfoo JSON
  exact_translate_or: true なら、必要な場合に v1 の翻訳と翻訳後のベースライン判定も実行する

prompt には投稿の本文（{{text}}）が入る。output は JSON の dict（is_violation・article_id・error など。harness.detect）
"""
from __future__ import annotations

import json
import sys
from functools import lru_cache
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import harness  # noqa: E402


@lru_cache
def _baseline_votes(path):
    items = json.loads(Path(path).read_text(encoding="utf-8"))["results"]["results"]
    votes = {}
    for item in items:
        response = item["response"]
        result = response["output"]
        if not result["error"] and type(result["is_violation"]) is bool:
            repeat = response["metadata"]["repeat_index"]
            variables = item["vars"]
            votes[variables["id"], repeat] = (variables["text"], result["is_violation"])
    return votes


def call_api(prompt: str, options: dict, context: dict) -> dict:
    cfg = (options or {}).get("config", {}) or {}
    mode = cfg.get("mode", "decisions")
    model = cfg.get("model") or None
    context = context or {}
    repeat_index = context.get("repeatIndex")
    if cfg.get("collect_votes"):
        # A retry export can evaluate just the failed post/repeat pairs.
        repeat_index = context["vars"].get("roc_repeat", repeat_index)
        baseline = None
        if cfg.get("baseline_results"):
            key = (context["vars"]["id"], repeat_index)
            source_text, baseline = _baseline_votes(cfg["baseline_results"])[key]
            if source_text != context["vars"]["text"]:
                raise ValueError("Baseline result refers to a different post")
        result = harness.collect_votes(prompt, model, cfg.get("region"), baseline,
                                       exact_translate_or=bool(cfg.get("exact_translate_or")))
    else:
        result = harness.detect(prompt, mode=mode, model=model, region=cfg.get("region"),
                                prompts_from_head=bool(cfg.get("prompts_from_head", False)))
    tokens_in = sum(c.get("in", 0) for c in result["calls"])
    tokens_out = sum(c.get("out", 0) for c in result["calls"])
    cached = sum(c.get("cached", 0) or 0 for c in result["calls"])
    resp = {
        "output": result,
        "tokenUsage": {"prompt": tokens_in, "completion": tokens_out, "total": tokens_in + tokens_out, "cached": cached},
        "cost": result["cost_usd"],
    }
    if isinstance(repeat_index, int):
        resp["metadata"] = {"repeat_index": repeat_index}
    if result["latency_sec"] is not None:
        resp["latencyMs"] = int(result["latency_sec"] * 1000)
    return resp
