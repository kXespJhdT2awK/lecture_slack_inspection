from typing import Any

from slack_sdk import WebClient

from common.notion_client import NotionClient, UNDETERMINED_RESULT
from common.observability import log_error, log_info

from .models import InspectEvent, ModerationResult


def report_undetermined(
    context: Any,
    cfg: Any,
    notion: NotionClient,
    event: InspectEvent,
    result: ModerationResult,
) -> None:
    log_info(context, action="judge", result="undetermined", message_ts=event.message_ts)
    post_link = None
    try:
        if not cfg.alert_private_channel_id:
            raise RuntimeError("Missing Slack admin channel for undetermined detection")

        # 判定の後に残した時間内で Notion にも記録できるよう、各 Slack 呼び出しを制限する。
        slack = WebClient(token=cfg.slack_bot_token, timeout=2, retry_handlers=[])
        try:
            post_link = slack.chat_getPermalink(
                channel=event.channel_id, message_ts=event.message_ts,
            ).get("permalink")
        except Exception as error:
            log_error(context, action="undetermined_permalink", error=error)

        reference = f"<{post_link}|投稿を開く>" if post_link else f"<#{event.channel_id}>（{event.message_ts}）"
        slack.chat_postMessage(
            channel=cfg.alert_private_channel_id,
            text=f"判定できませんでした（要確認）\n{reference}",
            unfurl_links=False,
            unfurl_media=False,
        )
    except Exception as error:
        log_error(context, action="undetermined_alert", error=error)

    try:
        page_id = notion.create_violation_log(
            post_content=event.text,
            user_id=event.user_id,
            channel=event.channel_id,
            workspace=event.team_id,
            result=UNDETERMINED_RESULT,
            method=result.method or "LLM",
            reason=result.rationale,
            post_link=post_link,
            message_ts=event.message_ts,
            team_id=event.team_id,
        )
        if not page_id:
            raise RuntimeError("Notion did not create an undetermined detection record")
    except Exception as error:
        log_error(context, action="undetermined_notion", error=error)
