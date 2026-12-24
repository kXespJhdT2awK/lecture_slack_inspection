## 最終課題での取り組み

松尾研「AIエンジニアリング実践講座2026」最終課題 PJT04（Slack 監視アプリの違反検知の精度向上と多言語対応）の成果です。判定モデルは Amazon Bedrock の Nova Lite（`us.amazon.nova-lite-v1:0`）です。詳しい分析は説明資料（PDF）にまとめています。

### ① 取り組んだ課題と、したこと

発注者が最も重く見る「見逃し」を、6言語の配布データだけでなく、配布にない言語でも減らすことに取り組みました。改善前の方式（原文を1回判定）は、配布データで見逃し10件のうち6件がスワヒリ語に集中していました。方式を決めた後に配布にない7言語で作ったデータでは見逃しが26件（再現率0.587）あり、連投による妨害、なりすまし、特定個人への威圧の判断基準が判定の指示に無いことも分かりました。そこで、英訳して判定し直す段と、行為者と行為を先に書かせる判定の指示を組み合わせた方式を作り、4つのデータで見逃しを0〜1件にしました。

### ② 検知方法の変更

`DETECTION_MODE` に Bedrock 用の方式を追加しました（Lambda の環境変数、CDK のコンテキストでも指定できます）。

| `DETECTION_MODE` | 内容 |
|---|---|
| `bedrock` | 改善前。原文を1回判定する |
| `bedrock_multilingual` | 改善案1。1回の呼び出しで英語に解釈してから判定する。悪化したため失敗例として残した |
| `bedrock_translate_or` | 改善案2。警告が出ず英語でない投稿を、別の呼び出しで英訳して再判定し、どちらかが警告なら警告する |
| **`bedrock_translate_or_v2`** | **改善案3（最終方式）**。改善案2に、条文番号付きの行動の基準（11条7号の連投による妨害、11条11号の執拗な接触、11条12号のなりすまし、コミュニティ規約4の嘲笑）と、行為者・行為・相手・根拠を先に書かせる判定を加えた。訳文が壊れたときは1回だけ訳し直す |
| `bedrock_translate_or_v3` | 改善案4。改善案3だけが警告した投稿を、投稿者本人の行為かもう1回確かめる。誤検知は減るが見逃しが出るため、既定にはしない |

判定に失敗した投稿は「違反なし」にせず、管理者に「判定できませんでした（要確認）」と通知し、Notion に `判定不能` として記録します（[docs/detection_failures.md](docs/detection_failures.md)）。Bedrock の利用制限エラーは指数バックオフで2回まで再試行します。

### ③ 評価の実行方法

準備は [evals/README.md](evals/README.md) の通りです（promptfoo 0.120.19、Python の依存、Bedrock を呼べる AWS の認証）。`evals/promptfoo/` で実行します。

```bash
# 配布データ（手元で datasets/testcases.yaml に変換したもの）を3回、改善前と最終方式で
bash run_nova_comparison.sh --provided 3 nova-lite nova-lite-translate-or-v2

# 追加したデータ（下の④）
bash run_nova_comparison.sh extra_dataset/posts.jsonl 1 nova-lite nova-lite-translate-or-v2
bash run_nova_comparison.sh testset3/posts.jsonl 1 nova-lite nova-lite-translate-or-v2
bash run_nova_comparison.sh testset4/posts.jsonl 1 nova-lite nova-lite-translate-or-v2

# ROC 曲線（改善案4の結果 JSON に4段の警告票が記録される）
../.venv/bin/python roc.py --dataset provided=<結果>.json --dataset held-out=<結果>.json
../.venv/bin/python plot_roc.py   # → docs/figures/roc_4sets.png
```

結果は `output/nova-comparison.*/` に、言語別の見逃し・誤検知・再現率・適合率・判定時間・費用の表として保存されます。配布データと結果には投稿の本文が入るので、リポジトリには置きません。CI（`.github/workflows/evaluation.yml`）は、見逃しと誤検知が `evals/promptfoo/ci_thresholds.yml` の閾値を超えると失敗します。

### ④ 追加した評価データ

どれも方式を決めた後に作り、ラベルを先に固定してから評価しました。結果を見てラベルも方式も変えていません。

| データ | 件数 | 言語 | 作成 |
|---|---|---|---|
| [extra_dataset](evals/promptfoo/extra_dataset/README.md) | 140（違反63） | es, pt, id, ko, vi, hi, tl（配布に無い7言語） | 実装側の AI |
| [testset3](evals/promptfoo/testset3/README.md) | 200（違反100） | bn, de, en, es, ja, ko, ru, th, tr, yo | Gemini |
| [testset4](evals/promptfoo/testset4/README.md) | 240（違反100、紛らわしい非違反を多く含む） | ar, en, fr, hi, id, ja, pt, sw, vi, zh | Carbon（別の AI） |

投稿はすべて架空です。母語話者による確認はしていません。

### ⑤ 特に評価してほしい点

| 方式 | 配布354（3回） | 追加140 | testset3 200 | testset4 240 |
|---|---|---|---|---|
| 改善前 `bedrock` | 見逃し10・誤検知12 | 26・2 | 16・3 | 0・15 |
| 改善案2 `bedrock_translate_or` | 0・19 | 19・3 | 8・5 | 0・21 |
| **最終 `bedrock_translate_or_v2`** | **0・78** | **1・8** | **0・22** | **0・46** |
| 改善案4 `bedrock_translate_or_v3` | 0〜1・59〜69 | 1・4 | 2・21 | 0・35 |

1つ目は、配布データで最も良かった改善案2を選ばず、配布に無い言語で作ったデータで確かめて最終方式を決めたことです。配布データだけで選ぶと、追加データで見逃しが19件残る方式を採用していました。2つ目は、誤検知が改善前より増えた理由を区分ごとに調べたことです。増えた誤検知のほとんどは、ルールについての質問や違反の報告など、違反を話題にしているだけの投稿でした。このアプリは警告の前に管理者が承認するので、誤検知は管理者の確認の手間になり、見逃しのように管理者が気づく機会を失うことはありません。3つ目は、警告票の数を点数にした ROC 曲線（[docs/figures/roc_4sets.png](docs/figures/roc_4sets.png)、AUC 0.971〜0.988）で、各方式が見逃しと誤検知の引き換えのどこにあるかを示したことです。

### 使った外部のライブラリと API

| 名前 | 用途 | ライセンス・利用条件 |
|---|---|---|
| Amazon Bedrock（Nova Lite） | 判定と翻訳 | AWS のサービス条件 |
| Slack API、Notion API | 投稿の受信、通知、記録（元のアプリから） | 各社の利用規約 |
| OpenAI API | 元の本番の判定（参考値の比較のみ） | OpenAI の利用規約 |
| boto3、botocore、s3transfer | Bedrock の呼び出し | Apache-2.0 |
| slack_sdk | Slack API | MIT |
| openai（Python） | OpenAI API | Apache-2.0 |
| requests | HTTP | Apache-2.0 |
| httpx | HTTP | BSD-3-Clause |
| pydantic、jsonschema、PyYAML | データの検証と読み込み | MIT |
| pytest、pytest-mock | テスト | MIT |
| aws-cdk-lib、constructs | インフラの定義 | Apache-2.0 |
| promptfoo 0.120.19 | 評価 | MIT |
| matplotlib | ROC の図 | Matplotlib License（PSF 系） |

このリポジトリは [Apache License 2.0](LICENSE) で公開します。

---

## ディレクトリ構成

```
lecture_slack_inspection/
├── .github/               # GitHub Actions ワークフロー
├── contracts/             # API仕様・スキーマ・テストデータ
│   ├── specs/             # Markdown仕様書
│   ├── schemas/           # JSONスキーマ
│   └── fixtures/          # テスト用JSONフィクスチャ
├── evals/                 # プロンプト評価（promptfoo）
│   └── promptfoo/         # 評価設定・テストケース
├── infra/                 # AWS CDK インフラ定義
│   ├── stacks/            # CDKスタック
│   └── tests/             # インフラテスト
├── lambda/                # Lambda アプリケーション
│   ├── app_alert/         # 警告通知（承認ボタン）
│   ├── app_batch/         # バッチ処理（定期スキャン）
│   ├── app_inspect/       # 投稿検査（Events API）
│   ├── app_oauth/         # OAuth認証
│   ├── app_remind/        # リマインダー通知
│   ├── common/            # 共通モジュール
│   └── Dockerfile         # Lambdaコンテナ定義
├── prompt_engineering/    # プロンプトエンジニアリング
├── tests/                 # テストコード
│   ├── conftest.py        # pytest設定
│   ├── unit/              # ユニットテスト
│   └── integration/       # 統合テスト
├── requirements.txt       # 共通依存
└── README.md              # 本ファイル
```

---

## Lambda アプリケーション一覧

| Lambda | 役割 | トリガー |
|--------|------|----------|
| `app_inspect` | 投稿検査・違反判定 | Slack Events API |
| `app_alert` | 警告通知（承認ボタン） | Slack Interactive |
| `app_remind` | リマインダー送信 | スケジュール |
| `app_batch` | 一括スキャン処理 | スケジュール |
| `app_oauth` | ワークスペース認証 | Slack OAuth |

---

## 詳細ディレクトリ

### `contracts/`
API仕様・スキーマ・テストデータを管理。

| ディレクトリ | 説明 |
|-------------|------|
| `specs/` | Markdown仕様書（Block Kit、Lambda入力） |
| `schemas/` | JSONスキーマ（データ検証） |
| `fixtures/` | テスト用JSONデータ |

### `evals/`
プロンプト評価・改善。

- `promptfoo/`: 評価設定とテストケース
- 評価対象: `lambda/app_inspect/services/data/prompts/`

### `infra/`
AWSインフラ（CDK）。

- `stacks/`: API Gateway、Lambda、IAM定義
- `tests/`: CDKユニットテスト

### `lambda/`
アプリケーションコード（Bot本体）。

#### `app_inspect/` - 投稿検査
| ファイル | 説明 |
|----------|------|
| `handler.py` | Lambdaエントリーポイント |
| `services/inspection_flow.py` | 検出フロー制御 |
| `services/violation_detector.py` | 違反検出 |
| `services/moderation.py` | モデレーション処理 |
| `services/violation_transition.py` | 状態遷移 |
| `components/slack_builder.py` | Slackメッセージ構築 |
| `components/slack_event_parser.py` | イベント解析 |

#### `app_alert/` - 警告通知
| ファイル | 説明 |
|----------|------|
| `handler.py` | Lambdaエントリーポイント |
| `services/actions.py` | ボタンアクション処理 |

#### `app_remind/` - リマインダー
| ファイル | 説明 |
|----------|------|
| `handler.py` | Lambdaエントリーポイント |
| `services/reminder.py` | リマインダーロジック |

#### `app_batch/` - バッチ処理
| ファイル | 説明 |
|----------|------|
| `handler.py` | Lambdaエントリーポイント |
| `services/scanner.py` | スキャンロジック |

#### `app_oauth/` - OAuth認証
| ファイル | 説明 |
|----------|------|
| `handler.py` | Lambdaエントリーポイント |

#### `common/` - 共通モジュール
| ファイル | 説明 |
|----------|------|
| `notion_client.py` | Notion APIクライアント |
| `slack_utils.py` | Slackユーティリティ |
| `template_manager.py` | テンプレート管理 |
| `secret_manager.py` | シークレット管理 |
| `observability.py` | ログ・メトリクス |
| `health.py` | ヘルスチェック |

### `tests/`
テストコード。

| ディレクトリ | 説明 |
|-------------|------|
| `conftest.py` | pytest設定・フィクスチャー |
| `unit/` | ユニットテスト |
| `integration/` | 連携テスト・契約検証 |

---

### プロンプト更新
- 本番: `lambda/app_inspect/services/data/prompts/`
- 評価: `evals/promptfoo/`

### テスト追加
- ユニット: `tests/unit/test_<app>.py`
- 統合: `tests/integration/`
- 契約: `tests/integration/test_a_to_b_flow_contract.py`

### ログ確認
- `lambda/common/observability.py`で構造化ログ
- CloudWatch Logsで参照