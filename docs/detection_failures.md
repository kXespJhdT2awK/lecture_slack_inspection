# 判定失敗時の運用（O-4）

投稿の違反の有無まで確定できなかった場合、`app_inspect` は HTTP 200 と本文 `undetermined` を返す。管理者チャンネルに「判定できませんでした（要確認）」と元投稿へのリンクを送り、Notion に `Undetermined` / `判定不能` の行を作る。元投稿への警告は送らず、編集時は既存の警告に触れない。`app_batch` も同じ処理を行い、結果の `undetermined` に件数を返す。dry run では件数とログだけを出す。

Bedrock の `ThrottlingException` と `ServiceUnavailable`（`ServiceUnavailableException` を含む）は、上限を設けた指数バックオフとジッターで再試行する。Lambda の残り時間から通知・記録用に10秒を確保し、待機と次のリクエストを収められる場合だけ再試行する。CDK から設定する場合は環境変数と同名のコンテキスト値を渡す。

| 環境変数 | 既定値 | 設定範囲 |
| --- | ---: | --- |
| `BEDROCK_MAX_RETRIES` | 2 | 0〜10回（初回は別） |
| `BEDROCK_RETRY_BASE_MS` | 200 | 0〜10,000 ms |
| `BEDROCK_RETRY_MAX_MS` | 1,000 | 0〜10,000 ms |

## その他の見逃し経路

| 経路 | 現在の動作と根拠 |
| --- | --- |
| Slack の再配信 | `x-slack-retry-num` が付くと成功応答で終了する。初回が判定まで到達しなかった場合も対象。[`lambda/app_inspect/handler.py:95`](../lambda/app_inspect/handler.py#L95) |
| 編集 | `message_changed` でも、編集後の本文が空か、前後の本文が同じ場合は検査しない。本文を変えずに添付だけを変更した場合も対象。[`lambda/app_inspect/components/slack_event_parser.py:77`](../lambda/app_inspect/components/slack_event_parser.py#L77) |
| Bot 投稿 | `bot_id` 付きの新規投稿・編集を除外する。一括スキャンも Bot やサブタイプ付き投稿を除外する。[`lambda/app_inspect/components/slack_event_parser.py:38`](../lambda/app_inspect/components/slack_event_parser.py#L38)、[`lambda/app_inspect/components/slack_event_parser.py:67`](../lambda/app_inspect/components/slack_event_parser.py#L67)、[`lambda/app_batch/services/scanner.py:36`](../lambda/app_batch/services/scanner.py#L36) |
| 本文なし・ファイルのみ | テキストが空の投稿と未対応のサブタイプ（`file_share` など）はパーサーで除外する。一括スキャンも本文が空の投稿を除外する。[`lambda/app_inspect/components/slack_event_parser.py:46`](../lambda/app_inspect/components/slack_event_parser.py#L46)、[`lambda/app_inspect/components/slack_event_parser.py:105`](../lambda/app_inspect/components/slack_event_parser.py#L105)、[`lambda/app_batch/services/scanner.py:38`](../lambda/app_batch/services/scanner.py#L38) |
| 投稿者照会・スタッフ除外 | Slack の `users_info` が失敗すると判定前に処理を終える。実名に「松尾研」が含まれる投稿者も除外する。[`lambda/app_inspect/handler.py:144`](../lambda/app_inspect/handler.py#L144)、[`lambda/app_inspect/handler.py:182`](../lambda/app_inspect/handler.py#L182) |
| ワークスペース固有の条文 | Notion の取得エラー時は全体の条文で判定を続けるため、固有条文でしか定義されていない違反は拾えない場合がある。一括スキャンは固有条文を渡さない。[`lambda/app_inspect/handler.py:50`](../lambda/app_inspect/handler.py#L50)、[`lambda/common/notion_client.py:80`](../lambda/common/notion_client.py#L80)、[`lambda/app_batch/handler.py:145`](../lambda/app_batch/handler.py#L145) |
