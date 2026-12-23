#!/usr/bin/env bash
set -euo pipefail

# evals/promptfoo/ から実行する。
export PROMPTFOO_PYTHON="$PWD/../.venv/bin/python"
export PROMPTFOO_DISABLE_TELEMETRY=1
export AWS_PROFILE=lecture-practical-ai-engineering
export BEDROCK_REGION=us-east-1
export AWS_PAGER=""

mkdir -p output
run_dir="$(mktemp -d "$PWD/output/held-out.XXXXXX")"
echo "$run_dir"
export PROMPTFOO_CONFIG_DIR="$run_dir/.promptfoo"

aws sts get-caller-identity --region "$BEDROCK_REGION" >/dev/null
"$PROMPTFOO_PYTHON" load_dataset.py extra_dataset/posts.jsonl --held-out --output "$run_dir/testcases.yaml"

# 共通のアサーションを使い、配布データへの参照を置き換える。
"$PROMPTFOO_PYTHON" - "$run_dir" <<'PY'
import sys
from pathlib import Path

import yaml

run_dir = Path(sys.argv[1])
config = yaml.safe_load(Path("promptfooconfig.yml").read_text())
labels = {"nova-lite", "nova-lite-translate-or"}
config["providers"] = [p for p in config["providers"] if p["label"] in labels]
for provider in config["providers"]:
    provider["id"] = f"file://{Path('provider.py').resolve()}"
config["tests"] = ["file://testcases.yaml"]
(run_dir / "config.yml").write_text(yaml.safe_dump(config, allow_unicode=True, sort_keys=False))
PY

for label in nova-lite nova-lite-translate-or; do
    exit_status=0
    npx -y -p node@24 -p promptfoo@0.120.19 promptfoo eval \
        -c "$run_dir/config.yml" --filter-providers "^$label$" --repeat "${1:-1}" \
        --max-concurrency 2 --no-cache --no-share --no-table \
        -o "$run_dir/$label.json" > "$run_dir/$label.log" 2>&1 || exit_status=$?
    if rg -qi 'BEDROCK_AWS_CREDENTIALS_UNAVAILABLE|AccessDeniedException|ExpiredToken|UnauthorizedSSO|InvalidClientTokenId' \
        "$run_dir/$label.log" "$run_dir/$label.json" 2>/dev/null; then
        echo "Bedrock の認証・認可に失敗しました。ログ: $run_dir/$label.log" >&2
        exit 1
    fi
    if [[ ! -s "$run_dir/$label.json" ]]; then
        echo "promptfoo の結果ファイルがありません（終了コード $exit_status）。ログ: $run_dir/$label.log" >&2
        exit 1
    fi
    "$PROMPTFOO_PYTHON" summarize.py "$run_dir/$label.json" --by-language \
        --csv "$run_dir/$label.csv" > "$run_dir/$label.md"
done
