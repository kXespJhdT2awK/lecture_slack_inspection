# evals — 違反検知の評価（promptfoo）

本番の判定のコード（`lambda/app_inspect/services/violation_detector.py` の `ViolationDetector`）を、そのまま [promptfoo](https://promptfoo.dev) から呼んで評価します。
プロンプトだけを評価するのではなく、本番と同じ 2 段の判定（Decisions API → 条文の選択、失敗時の予備経路）を通すので、評価の結果がそのまま本番の判定の精度になります。

- 対象の方式: `decisions`（新方式・本番）、`luna`（予備経路だけ）、`llm_score`（旧方式）、`bedrock`・`bedrock_multilingual`・`bedrock_translate_or`（Nova Lite / Micro）、`bedrock_translate_or_v2`（Nova Lite）。すべての方式は `ViolationDetector` で同じ指標を計測できます（下の「新しい方式を評価する」）
- データ: 発注書 PJT04 の評価用データセット（架空の投稿 354 件。6 言語の対訳と言語混在）。**リポジトリには置きません**

---

## 何を計測するか

すべて言語別（ja・en・zh・ar・fr・sw・言語混在）と全体の両方で出します（`summarize.py`）。

| # | 指標 | 定義 |
|---|---|---|
| 1 | **取りこぼし**（最優先） | 警告すべき投稿を「違反なし」とした件数。再現率 = 正しく警告した件数 ÷ 警告すべき投稿の件数 |
| 2 | **誤検知** | 警告しない投稿を「違反」とした件数。適合率 = 正しく警告した件数 ÷ 通知の件数。通知の件数も出す |
| 3 | F1 | 再現率と適合率の調和平均 | 1 つの数で比べるときの参考 |
| 4 | **判定の失敗** | 判定の段が例外・スロットリング・時間切れで結論を出せなかった件数。**取りこぼしと混ぜずに別に数える**。「失敗を取りこぼしに数えた再現率」（最悪の値）も並べる。判定の方法（予備経路に切り替わった件数）と Decisions API の応答コードも出す |
| 5 | 条文の一致 | 正しく警告した投稿のうち、条文が正解と一致した割合 |
| 6 | **言語の間の一致** | 同じシナリオ（6 言語の対訳）で、判定が全言語でそろった割合と、分かれたシナリオ |
| 7 | 判定の安定性 | 同じデータを複数回（`--repeat 3`）判定し、毎回同じ判定になった割合と、回ごとの再現率・適合率 |
| 8 | 判定時間 | 1 投稿の判定時間の中央値・95 パーセンタイル・最大 |
| 9 | 費用 | 1 投稿あたりの平均（トークン数から計算）。警告した投稿と警告しない投稿に分け、**本番の違反の割合（1%・5%）に直した値**と月 3 万投稿の月額も出す |
| 10 | 区分ごとの内訳 | 投稿の種類（`category`）・難しさ（`degree`）・意図（`intent`）・表記（`noise`）・長さ（`length`）ごとの取りこぼし・誤検知・失敗 |

あわせて、間違えた投稿の id ごとに、警告の確率（P(warn)）と条文の候補の上位 3 つを出します。新方式は「違反なし」と判定すると条文を付けない（`article_id` が `null`）ので、取りこぼしの分析には Decisions API の条文の候補を使います。

件数が少ない（単一言語は各 58 件、言語混在は 6 件）ので、**率と件数を必ず並べて**報告してください。

単価（USD / 100 万トークン）と出典は `promptfoo/harness.py` の `PRICES` を参照してください。

---

## 構成

```
evals/
├── README.md               # この文書
├── PLAN_new_eval.md        # 作り直しの計画と引継ぎ
├── package.json            # promptfoo（版を固定）
└── promptfoo/
    ├── promptfooconfig.yml # 評価の設定（プロバイダー・アサーション）
    ├── provider.py         # promptfoo の Python のプロバイダー。ViolationDetector で 1 投稿を判定する
    ├── harness.py          # 判定を呼ぶ共通の部分（記録・再試行・失敗の印・費用）
    ├── load_dataset.py     # データセット（CSV / JSONL）→ promptfoo のテストケース（YAML）
    ├── summarize.py        # promptfoo の結果 → 言語別の指標
    ├── datasets/           # 変換したテストケース（.gitignore 済み。commit しない）
    └── output/             # 結果（投稿の本文を含む。commit しない）
```

---

## 準備

`lecture_slack_inspection/` で。

```bash
# 1. promptfoo（Node.js 20 以上）
cd evals && npm install && cd ..

# 2. Python（判定のコードの依存。uv の例。venv と pip でもよい）
uv venv --python 3.13 evals/.venv
uv pip install --python evals/.venv/bin/python -r lambda/requirements.txt pyyaml

# 3. OpenAI 経路を評価するときだけ API キーを設定。本番用のキーは使わない
export OPENAI_API_KEY=sk-...
```

API キーは環境変数 `OPENAI_API_KEY` から読みます（無ければ、リポジトリの `.env` の `LLM_API_KEY`）。キーをファイルに書いて commit しないでください。

### データセット

配布されたデータセット（`eval_posts.csv` または `eval_posts.jsonl`）を手元に置き、テストケースに変換します。条文の ID が `lambda/common/data/articles.json` に無いと止まります。

```bash
cd evals/promptfoo
../.venv/bin/python load_dataset.py <データセットのパス>/eval_posts.jsonl
# → datasets/testcases.yaml（354 件）
```

---

## 実行

```bash
cd evals/promptfoo
export PROMPTFOO_PYTHON=$PWD/../.venv/bin/python   # 判定のコードの依存が入った Python
export PROMPTFOO_DISABLE_TELEMETRY=1
export PROMPTFOO_CONFIG_DIR="$PWD/output/.promptfoo"
mkdir -p output

# 1 回だけ
npx promptfoo eval --filter-providers "^decisions$" --max-concurrency 4 --no-cache -o output/results.json

# 安定性も測る（同じデータを 3 回。費用は 3 倍）
npx promptfoo eval --filter-providers "^decisions$" --max-concurrency 4 --repeat 3 --no-cache -o output/results.json

# 試しに先頭の数件だけ
npx promptfoo eval --filter-providers "^decisions$" --max-concurrency 4 --filter-first-n 5 --no-cache -o output/smoke.json
```

- `--no-cache` を付ける（同じ投稿の 2 回目以降も実際に判定させるため）
- 同時に判定する数は `--max-concurrency` で指定する。共有枠では 2〜4 にし、スロットリング（429）が多いときは下げる
- 方式を替えるときは `promptfooconfig.yml` の `config.mode`（と `model`）を変える。複数の方式を並べて比べるなら、`providers` に `label` を変えて並べる
- `--share` は使わない（結果に投稿の本文が入るため、外部に送らない）

### Bedrock で評価する

Node.js 24 と講座が指定した AWS プロファイルで実行します。SSO の有効性を確認してから評価を開始します。Nova Lite は `us.amazon.nova-lite-v1:0`、Nova Micro は `us.amazon.nova-micro-v1:0` を使います。

```bash
export AWS_PROFILE=lecture-practical-ai-engineering
export BEDROCK_REGION=us-east-1
aws sts get-caller-identity --no-cli-pager
npx promptfoo eval --filter-providers "^nova-lite$" --max-concurrency 4 --repeat 3 --no-cache -o output/nova-lite.json
npx promptfoo eval --filter-providers "^nova-micro$" --max-concurrency 4 --no-cache -o output/nova-micro.json

npx promptfoo eval --filter-providers "^nova-lite-multilingual$" --max-concurrency 4 --repeat 3 --no-cache -o output/nova-lite-multilingual.json
npx promptfoo eval --filter-providers "^nova-micro-multilingual$" --max-concurrency 4 --no-cache -o output/nova-micro-multilingual.json
../.venv/bin/python summarize.py output/nova-lite-multilingual.json --csv output/nova-lite-multilingual-summary.csv > output/nova-lite-multilingual-summary.md
../.venv/bin/python summarize.py output/nova-micro-multilingual.json --csv output/nova-micro-multilingual-summary.csv > output/nova-micro-multilingual-summary.md
```

各モデルを個別に `summarize.py` に渡します。アプリ側は `DETECTION_MODE=bedrock` で切り替えられます。`BEDROCK_MODEL_ID` の既定は Nova Lite、`BEDROCK_REGION` の既定は `us-east-1` です。評価では provider の `model` と `region` が環境変数より優先されます。Converse の実行には、利用する推論プロファイルと転送先のモデルへの `bedrock:InvokeModel` 権限が必要です。

Bedrock は経路Bと同じプロンプトで警告の要否と条文候補を出し、警告する投稿だけ候補の中から条文を選びます。条文選択が失敗した場合は有効な候補の先頭を使います。Nova v1 では Decisions の P(warn) は得られません。`confidence` は経路 B と同じ固定値です。

`DETECTION_MODE=bedrock_multilingual` は、警告判定と同じ応答の先頭で、判定に関わる投稿内容を短く英語にまとめます。すべての言語と混在投稿を同じ手順で扱い、原文と英語の解釈を参照して、投稿者が実際にした行為、勧誘、規約への質問、第三者の違反報告を区別します。警告時は条文選択にも原文と利用可能な英語の解釈を渡します。1 投稿あたりの Converse の呼び出しは、警告なしで 1 回、警告ありで 2 回です（評価ハーネスの再試行を除く）。

### Nova Lite の3方式を同じ投稿で比較する

追加評価と同じ JSONL 形式のファイルを第1引数に渡します。リポジトリのルートで実行します。

```bash
bash evals/promptfoo/run_nova_comparison.sh /path/to/posts.jsonl
bash evals/promptfoo/run_nova_comparison.sh --provided 3 nova-lite-translate-or-v2
```

第2引数は繰り返し回数（既定は1）、第3引数以降は実行するプロバイダーのラベルです。ラベルを省略すると `nova-lite`、`nova-lite-translate-or`、`nova-lite-translate-or-v2` の順に実行し、各方式の JSON と言語別の Markdown・CSV を `evals/promptfoo/output/nova-comparison.*` に保存します。`--provided` は変換済みの配布データを使います。

`bedrock_translate_or_v2` は、投稿者の行為・対象・根拠を記述してから、条文に沿って判定します。英訳が原文と同じか、非ラテン文字が相当量残っている場合は、指示を補って1回再翻訳します。英訳では行為者、対象、発言の帰属、拒否、明示された意図を保ちます。

### 結果の見方

```bash
# 言語別の指標（Markdown）。--csv で言語別の表を CSV にも書く
../.venv/bin/python summarize.py output/results.json --csv output/summary.csv

# 1 件ずつの判定を画面で見る
npx promptfoo view
```

- promptfoo の合否（`Detection`）は「違反かどうかの一致」。判定の失敗は不合格になり、理由に「判定の失敗」と出る。**集計（`summarize.py`）では、失敗を取りこぼしと分けて数える**
- `Article` は参考の指標（合否に入れない）。正しく警告した投稿だけを見る


`DETECTION_MODE=bedrock_translate_or` は、原文を `bedrock` と同じプロンプトで判定します。原文で警告する場合はそのまま条文を選びます。警告しない場合は別の呼び出しで英訳し、文面が変わったときだけ、同じプロンプトで再判定します。英訳で警告する場合は、原文と英訳を使って条文を選びます。

英訳の変更有無を使うため、フランス語やスワヒリ語などラテン文字で書く言語も対象になり、英語の投稿にも翻訳の呼び出しが 1 回加わります。翻訳や英訳の判定で応答が不正な場合は判定エラーとして記録します。評価では `nova-lite-translate-or` と `nova-micro-translate-or` を指定し、英訳の呼び出しを含む時間と費用を計測します。

---

## GitHub Actions の回帰評価（O-5）

[Detection evaluation](../.github/workflows/evaluation.yml) は `lambda/app_inspect/services/`、`lambda/common/data/`、`evals/` などが変わった PR と `main` への push で動きます。手動でも実行できます。dry-run は公開済みの架空投稿 [extra_dataset](promptfoo/extra_dataset/) 140 件と [testset3](promptfoo/testset3/) 200 件を `load_dataset.py` で変換し、ラベルと条文、件数、Nova Lite 用の評価設定、閾値を検証します。配布データは GitHub Actions に置きません。

フォークからの PR、`main` 以外の手動実行、またはリポジトリの Actions secret `BEDROCK_EVAL_ROLE_ARN` が未設定の場合は、dry-run の結果と Bedrock 実行を省略した理由を実行サマリーに表示します。[pytest](../.github/workflows/test_lambda.yml) は変更パスや AWS の設定に関係なく全 push・PR で `pytest tests/ -q` を実行します。

同じリポジトリからの PR と `main` の実行では、secret に IAM ロールの ARN があると、GitHub OIDC で一時認証情報を取得します。`DETECTION_MODE=bedrock_translate_or_v2` に相当する設定で Nova Lite を各投稿に1回実行し、`summarize.py` が作る CSV の「全体」行を [閾値](promptfoo/ci_thresholds.yml) と比較します。実測値と基準を実行サマリーに表示し、基準を1つでも外れた場合や結果が欠けた場合は失敗します。

| データセット | 取りこぼし上限 | 再現率下限 | 誤検知上限 | 判定失敗上限 |
|---|---:|---:|---:|---:|
| extra_dataset | 1 | 0.984 | 10 | 0 |
| testset3 | 0 | 0.990 | 22 | 1 |

`extra_dataset` の基準は公開データでの既存の2実行（取りこぼし 1・1 件、誤検知 8・10 件、判定失敗 0 件）に基づきます。`testset3` の既存実行では取りこぼし 0 件、誤検知 22 件、判定失敗 1 件でした。再現率は失敗した違反投稿も分母に含め、CSV と同じ小数3桁で比較します。API の応答にばらつきがあるため、コードが同じでも基準を外れる場合があります。

### AWS の設定

AWS IAM に GitHub Actions の OIDC プロバイダー `token.actions.githubusercontent.com` を登録し、対象ロールの信頼ポリシーに `sts:AssumeRoleWithWebIdentity` を設定します。`aud` は `sts.amazonaws.com`、既定の `sub` 形式では `repo:<OWNER>/<REPO>:ref:refs/heads/main` と `repo:<OWNER>/<REPO>:pull_request` に限定します。リポジトリでカスタムまたは不変の `sub` を使う場合は、その形式に合わせます。ロールの ARN を対象リポジトリの Actions secret `BEDROCK_EVAL_ROLE_ARN` に設定します。フォーク PR に書き込みトークンや secrets を渡す設定は無効のままにします。[GitHub の AWS OIDC 設定](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws)

評価ロールには `bedrock:InvokeModel` を、以下の推論プロファイルと3つの転送先の基盤モデルに許可します。`<ACCOUNT_ID>` はロールを設定する AWS アカウントの ID です。[推論プロファイルの権限](https://docs.aws.amazon.com/bedrock/latest/userguide/inference-profiles-prereq.html)、[Nova Lite の転送先](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-nova-lite.html)

```text
arn:aws:bedrock:us-east-1:<ACCOUNT_ID>:inference-profile/us.amazon.nova-lite-v1:0
arn:aws:bedrock:us-east-1::foundation-model/amazon.nova-lite-v1:0
arn:aws:bedrock:us-east-2::foundation-model/amazon.nova-lite-v1:0
arn:aws:bedrock:us-west-2::foundation-model/amazon.nova-lite-v1:0
```

### ローカルでの dry-run

リポジトリのルートで、上の手順で作った Python 環境を指定します。

```bash
export PROMPTFOO_PYTHON="$PWD/evals/.venv/bin/python"
run_root="$(mktemp -d)"
for dataset in extra_dataset testset3; do
  NOVA_COMPARISON_OUTPUT_DIR="$run_root/$dataset" \
    bash evals/promptfoo/run_nova_comparison.sh --dry-run \
    "evals/promptfoo/$dataset/posts.jsonl" 1 nova-lite-translate-or-v2
done
"$PROMPTFOO_PYTHON" evals/promptfoo/check_ci.py --dry-run "$run_root"
```

---

## 判定の失敗と再試行の扱い

- 本番のコードは、判定の段が失敗すると黙って「違反なし」を返す（理由は「LLM判定エラー」で始まる）。評価ではこれを「判定の失敗」とし、`harness.py` が最大 2 回まで判定し直す。それでも失敗したものは `error` として記録する
- Decisions API が一時的なエラー（429・500・502・503・504）を返したときは、予備経路に切り替える前に、同じ経路で最大 3 回再試行する（`Retry-After` があればその秒数、無ければ 3 秒待つ）。評価の結果が API の混雑に左右されないようにするため。503 は OpenAI の資料で「Model temporarily overloaded」（https://developers.openai.com/api/docs/guides/error-codes ）
- Bedrock でも、評価時は同じ待ち時間と回数で Converse API の一時的なエラーを再試行する。AWS の認証失敗を検出すると、その評価プロセスでの Converse 呼び出しを停止する。

---

## 新しい方式を評価する（例: Amazon Bedrock）

1. `ViolationDetector` に方式を足す（`DETECTION_MODE` の値を増やす）。今の方式は消さない（既存のテストが OpenAI のクライアントを差し替えて動くため）
2. `promptfoo/harness.py` の `MODELS` に方式と既定のモデルを足す。OpenAI 以外のクライアントを使う場合は、`get_client()` と呼び出しの記録（トークン数・時間）、`PRICES` も足す
3. `promptfooconfig.yml` の `providers` に、その方式の行を足す（`label` で区別する）
4. 同じデータセット・同じ指標（`summarize.py`）で、今の方式と比べる

---

## 注意

- データセットと結果（`datasets/`・`output/`）は commit しない。結果には投稿の本文が入る
- 評価に使う API キーは開発用のものにする（本番用のキーを使わない）
- このデータセットに合わせて判定方針を調整しすぎると、未知の投稿での精度が下がる（過学習）。データを開発用と評価用に分ける、別の投稿を足して確かめる、などをする
- プロンプトは作業ツリーの版を読む（書き換えた改善がそのまま評価される）。commit 済みの版で評価したいときは、`promptfooconfig.yml` の `config` に `prompts_from_head: true` を書く（このリポジトリでは、作業ツリーの `judge_violation.txt` が壊れていることがある。ISS-22）
