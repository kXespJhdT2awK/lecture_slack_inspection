# Infra（AWS CDK / Python）

このディレクトリは、AWS CDK（Python）でインフラを定義します。  
チーム内で CDK CLI のバージョン差異によるトラブルを避けるため、コマンドは **`npx aws-cdk@2`** に統一します。

---

## 前提（共通）

- **Python**（推奨: 3.11 以上）
- **Node.js**（`npx` を使うため）
<!--
- **AWS 認証情報**（`deploy` や `diff` をする人のみ）
  - 例：AWS SSO / IAMユーザーのアクセスキー / Assume Role など
-->

---

## セットアップ（共通の流れ）

1. 仮想環境 `.venv` を作る
2. `.venv` を有効化（activate）
3. 依存関係をインストール
4. `synth`（テンプレ生成）で動作確認

---

## セットアップ（Windows / PowerShell）

```powershell
cd infra

python -m venv .venv
.venv\Scripts\activate

python -m pip install -U pip
python -m pip install -r requirements.txt

# Synth（テンプレ生成）
npx aws-cdk@2 synth
```

## セットアップ（macOS / Linux）

```bash
cd infra

python3 -m venv .venv
source .venv/bin/activate

python -m pip install -U pip
python -m pip install -r requirements.txt

# Synth（テンプレ生成）
npx aws-cdk@2 synth
```

## 検出モードの設定

`app_inspect` と `app_batch` の検出モードを CDK コンテキストの `DETECTION_MODE` で指定できます。Bedrock の選択肢は `bedrock`、`bedrock_translate_or`、`bedrock_translate_or_v2`、`bedrock_translate_or_v3`、`bedrock_multilingual` です。コンテキストを省略した場合は、従来通り CloudFormation パラメータ `DetectionMode`（既定値 `auto`）を使います。

```bash
npx aws-cdk@2 synth --no-lookups -c DETECTION_MODE=bedrock_translate_or \
  -c BEDROCK_MODEL_ID=us.amazon.nova-lite-v1:0 -c BEDROCK_REGION=us-east-1
```

Bedrock モードでは `BEDROCK_MODEL_ID` の既定値が `us.amazon.nova-lite-v1:0`、`BEDROCK_REGION` の既定値が `us-east-1` です。指定できるプロファイルは米国の Nova Lite と Nova Micro（`us.amazon.nova-micro-v1:0`）です。呼び出し元リージョンは両方とも `us-east-1`、`us-east-2`、`us-west-2` に対応し、Nova Lite は `us-west-1` にも対応します。[Nova Lite のルーティング表](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-nova-lite.html)、[Nova Micro のルーティング表](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-nova-micro.html)
