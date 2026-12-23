#!/usr/bin/env bash
set -euo pipefail

dry_run=false
if [[ "${1:-}" == "--dry-run" ]]; then
    dry_run=true
    shift
fi

if [[ $# -eq 0 || "${1:-}" == "--help" ]]; then
    echo "Usage: bash run_nova_comparison.sh [--dry-run] <posts.jsonl|--provided> [repeat] [provider label ...]"
    exit 0
fi

dataset=$1
repeats=${2:-1}
if (( $# >= 2 )); then
    shift 2
else
    shift
fi
if [[ ! "$repeats" =~ ^[1-9][0-9]*$ ]]; then
    echo "The repeat count must be a positive integer." >&2
    exit 2
fi

if [[ "$dataset" != "--provided" && "$dataset" != /* ]]; then
    dataset="$PWD/$dataset"
fi
here="$(dirname "${BASH_SOURCE[0]}")"
cd "$here"

export PROMPTFOO_PYTHON="${PROMPTFOO_PYTHON:-$PWD/../.venv/bin/python}"
export PROMPTFOO_DISABLE_TELEMETRY=1
export BEDROCK_REGION="${BEDROCK_REGION:-us-east-1}"
export AWS_PAGER=""

if (( $# == 0 )); then
    set -- nova-lite nova-lite-translate-or nova-lite-translate-or-v2 nova-lite-translate-or-v3
fi
for label in "$@"; do
    case "$label" in
        nova-lite|nova-lite-translate-or|nova-lite-translate-or-v2|nova-lite-translate-or-v3) ;;
        *) echo "Unknown provider label: $label" >&2; exit 2 ;;
    esac
done

if [[ "$dry_run" == false ]]; then
    if [[ -z "${AWS_ACCESS_KEY_ID:-}" ]]; then
        export AWS_PROFILE="${AWS_PROFILE:-lecture-practical-ai-engineering}"
    fi
    aws sts get-caller-identity --region "$BEDROCK_REGION" >/dev/null
fi

if [[ -n "${NOVA_COMPARISON_OUTPUT_DIR:-}" ]]; then
    run_dir="$NOVA_COMPARISON_OUTPUT_DIR"
    mkdir "$run_dir"
else
    mkdir -p output
    run_dir="$(mktemp -d "$PWD/output/nova-comparison.XXXXXX")"
fi
echo "$run_dir"
export PROMPTFOO_CONFIG_DIR="$run_dir/.promptfoo"

if [[ "$dataset" == "--provided" ]]; then
    cp datasets/testcases.yaml "$run_dir/testcases.yaml"
else
    "$PROMPTFOO_PYTHON" load_dataset.py "$dataset" --held-out --output "$run_dir/testcases.yaml"
fi

"$PROMPTFOO_PYTHON" - "$run_dir" "$@" <<'PY'
import sys
from pathlib import Path

import yaml

run_dir = Path(sys.argv[1])
labels = sys.argv[2:]
config = yaml.safe_load(Path("promptfooconfig.yml").read_text(encoding="utf-8"))
config["providers"] = [p for p in config["providers"] if p["label"] in labels]
selected = [p["label"] for p in config["providers"]]
if len(selected) != len(labels) or set(selected) != set(labels):
    sys.exit("指定のプロバイダーが設定に一意に定義されていません")
for provider in config["providers"]:
    provider["id"] = f"file://{Path('provider.py').resolve()}"
config["tests"] = ["file://testcases.yaml"]
(run_dir / "config.yml").write_text(
    yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8",
)
PY

if [[ "$dry_run" == true ]]; then
    exit 0
fi

if [[ -n "${PROMPTFOO_BIN:-}" ]]; then
    promptfoo=("$PROMPTFOO_BIN")
else
    promptfoo=(npx -y -p node@24 -p promptfoo@0.120.19 promptfoo)
fi

for label in "$@"; do
    log="$run_dir/$label.log"
    result="$run_dir/$label.json"
    exit_status=0
    "${promptfoo[@]}" eval \
        -c "$run_dir/config.yml" --filter-providers "^$label$" --repeat "$repeats" \
        --max-concurrency 2 --no-cache --no-share --no-table \
        -o "$result" > "$log" 2>&1 || exit_status=$?
    auth_pattern='BEDROCK_AWS_CREDENTIALS_UNAVAILABLE|AccessDeniedException|ExpiredToken|UnauthorizedSSO|InvalidClientTokenId|UnrecognizedClientException'
    if grep -Eqi "$auth_pattern" "$log"; then
        echo "Bedrock の認証・認可に失敗しました。ログ $log" >&2
        exit 1
    fi
    if [[ ! -s "$result" ]]; then
        echo "promptfoo の結果ファイルがありません（終了コード $exit_status）。ログ $log" >&2
        exit 1
    fi
    "$PROMPTFOO_PYTHON" - "$run_dir" "$label" "$repeats" "$auth_pattern" <<'PYTHON'
import json
import re
import sys
from collections import Counter
from pathlib import Path

import yaml

run_dir = Path(sys.argv[1])
label, repeats, auth_pattern = sys.argv[2:]
result = json.loads((run_dir / f"{label}.json").read_text(encoding="utf-8"))
items = result["results"]["results"]
for item in items:
    response = item.get("response") or {}
    output = response.get("output")
    errors = [item.get("error"), response.get("error")]
    if isinstance(output, dict):
        errors.append(output.get("error"))
    if any(re.search(auth_pattern, str(error), re.IGNORECASE) for error in errors if error):
        sys.exit(f"Bedrock の認証・認可に失敗しました。ログ {run_dir / f'{label}.log'}")

cases = yaml.safe_load((run_dir / "testcases.yaml").read_text(encoding="utf-8"))
expected = Counter({case["vars"]["id"]: int(repeats) for case in cases})
actual = Counter(item["vars"]["id"] for item in items)
if not expected or actual != expected:
    sys.exit(f"投稿ごとの評価回数が指定と一致しません。ログ {run_dir / f'{label}.log'}")
PYTHON
    "$PROMPTFOO_PYTHON" summarize.py "$result" --by-language \
        --csv "$run_dir/$label.csv" > "$run_dir/$label.md"
    echo "$run_dir/$label.md"
done
