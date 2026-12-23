#!/usr/bin/env python3
"""公開データの評価設定と summarize.py の CSV を検査する。"""
from __future__ import annotations

import argparse
import csv
import os
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
DATASETS = ("extra_dataset", "testset3")
PROVIDER = "nova-lite-translate-or-v2"
MODE = "bedrock_translate_or_v2"
MODEL = "us.amazon.nova-lite-v1:0"
REGION = "us-east-1"
METRICS = (
    ("取りこぼし", "max_misses", int),
    ("再現率（失敗を取りこぼしに数えた場合）", "min_recall", float),
    ("誤検知", "max_false_positives", int),
    ("判定の失敗", "max_errors", int),
)


def read_yaml(path: Path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_thresholds(path: Path) -> dict:
    config = read_yaml(path)
    if not isinstance(config, dict) or set(config) != set(DATASETS):
        raise ValueError(f"閾値には {', '.join(DATASETS)} が必要です")

    for dataset, limits in config.items():
        if not isinstance(limits, dict) or set(limits) != {"posts", "positives", *(key for _, key, _ in METRICS)}:
            raise ValueError(f"{dataset}: 閾値の項目が不正です")
        posts, positives = limits["posts"], limits["positives"]
        if type(posts) is not int or type(positives) is not int or not 0 < positives < posts:
            raise ValueError(f"{dataset}: 投稿数または違反投稿数が不正です")
        for key, upper in (("max_misses", positives), ("max_false_positives", posts - positives), ("max_errors", posts)):
            if type(limits[key]) is not int or not 0 <= limits[key] <= upper:
                raise ValueError(f"{dataset}: {key} は 0 以上 {upper} 以下の整数が必要です")
        recall = limits["min_recall"]
        if type(recall) not in (int, float) or not 0 < recall <= 1:
            raise ValueError(f"{dataset}: min_recall は 0 より大きく 1 以下の数が必要です")
    return config


def validate_run_config(run_dir: Path, limits: dict) -> None:
    config = read_yaml(run_dir / "config.yml")
    if not isinstance(config, dict):
        raise ValueError("Promptfoo 設定にはマッピングが必要です")
    providers = config.get("providers")
    if not isinstance(providers, list) or len(providers) != 1 or not isinstance(providers[0], dict):
        raise ValueError("Promptfoo 設定にはプロバイダーが1件必要です")
    provider = providers[0]
    options = provider.get("config") or {}
    if (
        provider.get("label") != PROVIDER
        or provider.get("id") != f"file://{HERE / 'provider.py'}"
        or not isinstance(options, dict)
        or options.get("mode") != MODE
        or options.get("model") != MODEL
        or options.get("region", REGION) != REGION
    ):
        raise ValueError(f"プロバイダーは {PROVIDER} / {MODE} / {MODEL} / {REGION} が必要です")
    default_test = config.get("defaultTest") or {}
    if (
        config.get("prompts") != ["{{text}}"]
        or config.get("tests") != ["file://testcases.yaml"]
        or not isinstance(default_test, dict)
        or not any(
            isinstance(assertion, dict) and assertion.get("metric") == "Detection"
            and assertion.get("type") == "javascript" and assertion.get("value")
            for assertion in (default_test.get("assert") or [])
        )
    ):
        raise ValueError("本文のプロンプト、テストケース参照、Detection のアサーションが必要です")

    cases = read_yaml(run_dir / "testcases.yaml")
    if not isinstance(cases, list) or len(cases) != limits["posts"]:
        raise ValueError(f"テストケースは {limits['posts']} 件必要です")
    positives = 0
    for case in cases:
        variables = case["vars"]
        if not isinstance(variables["text"], str) or not variables["text"].strip():
            raise ValueError(f"{variables['id']}: 本文が空です")
        if type(variables["expected_is_violation"]) is not bool:
            raise ValueError(f"{variables['id']}: 正解ラベルは真偽値が必要です")
        positives += variables["expected_is_violation"]
    if positives != limits["positives"]:
        raise ValueError(f"違反投稿数 {positives} が設定値 {limits['positives']} と一致しません")


def check_csv(path: Path, limits: dict) -> tuple[str, list[str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        rows = [row for row in csv.DictReader(stream) if row.get("言語") == "全体"]
    if len(rows) != 1:
        raise ValueError(f"CSV に「全体」行が1行必要です（{len(rows)} 行）")

    row = rows[0]
    posts = int(row["件数"])
    failures = []
    if posts != limits["posts"]:
        failures.append(f"件数 {posts} ≠ 期待値 {limits['posts']}")
    cells = [f"{posts}/{limits['posts']}"]
    for column, key, parse in METRICS:
        value = parse(row[column])
        limit = limits[key]
        if not 0 <= value <= (1 if parse is float else posts):
            raise ValueError(f"{column} の値が範囲外です: {value}")
        is_minimum = key.startswith("min_")
        operator = "≥" if is_minimum else "≤"
        cells.append(f"{value:.3f} ({operator} {limit:.3f})" if is_minimum else f"{value} ({operator} {limit})")
        if (is_minimum and value < limit) or (not is_minimum and value > limit):
            failures.append(f"{column} {value} が基準（{operator} {limit}）を満たしません")
    return " | ".join(cells), failures


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("run_root", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    try:
        limits = load_thresholds(HERE / "ci_thresholds.yml")
    except (OSError, ValueError, yaml.YAMLError) as error:
        print(f"閾値の読み込みに失敗しました: {error}", file=sys.stderr)
        return 1

    if args.dry_run:
        table = ["| データセット | 件数 | 違反投稿 | 設定検証 |", "|---|---:|---:|---|"]
    else:
        table = [
            "| データセット | 件数 | 取りこぼし | 再現率（失敗を含む） | 誤検知 | 判定の失敗 | 結果 |",
            "|---|---:|---:|---:|---:|---:|---|",
        ]

    failed = False
    for dataset, threshold in limits.items():
        run_dir = args.run_root / dataset
        try:
            if args.dry_run:
                validate_run_config(run_dir, threshold)
                cells = f"{threshold['posts']} | {threshold['positives']}"
                failures = []
            else:
                cells, failures = check_csv(run_dir / f"{PROVIDER}.csv", threshold)
        except (OSError, ValueError, TypeError, KeyError, yaml.YAMLError, csv.Error) as error:
            cells = " | ".join(["—"] * (2 if args.dry_run else 5))
            failures = [f"検証に必要なデータを読み取れません: {error}"]
        table.append(f"| {dataset} | {cells} | {'失敗' if failures else '合格'} |")
        for failure in failures:
            print(f"{dataset}: {failure}", file=sys.stderr)
        failed |= bool(failures)

    summary = "\n".join([f"### Nova Lite 評価{'（dry-run）' if args.dry_run else ''}", "", *table, ""])
    print(summary)
    if (summary_path := os.environ.get("GITHUB_STEP_SUMMARY")):
        with open(summary_path, "a", encoding="utf-8") as stream:
            stream.write(summary + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
