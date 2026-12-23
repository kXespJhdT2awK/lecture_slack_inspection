import json
from types import SimpleNamespace

import pytest
from botocore.exceptions import ClientError, ReadTimeoutError

from app_batch.handler import lambda_handler as batch_handler
from app_inspect.handler import lambda_handler as inspect_handler
from app_inspect.services.violation_detector import ViolationDetector, create_bedrock_client
from common.notion_client import NotionClient


def _bedrock_error(code="ThrottlingException"):
    return ClientError({"Error": {"Code": code}}, "Converse")


@pytest.fixture
def bedrock(mocker, monkeypatch):
    monkeypatch.setenv("DETECTION_MODE", "bedrock")
    monkeypatch.setenv("BEDROCK_MAX_RETRIES", "2")
    monkeypatch.setenv("BEDROCK_RETRY_BASE_MS", "200")
    monkeypatch.setenv("BEDROCK_RETRY_MAX_MS", "1000")
    module = "app_inspect.services.violation_detector"
    create_bedrock_client.cache_clear()
    factory = mocker.patch(f"{module}.boto3.client")
    sleep = mocker.patch(f"{module}.time.sleep")
    jitter = mocker.patch(f"{module}.random.uniform", side_effect=lambda low, high: high / 2)
    yield factory, sleep, jitter
    create_bedrock_client.cache_clear()


@pytest.fixture
def inspection(mocker, mock_config, mock_external_services):
    mock_external_services["signature"].is_valid_request.return_value = True
    mock_external_services["notion"].query_workspace_page_id.return_value = None
    mock_external_services["notion"].create_violation_log.return_value = "page-id"
    mocker.patch("app_inspect.handler.load_signing_secret")
    mocker.patch("app_inspect.handler.write_health")
    return mock_external_services


@pytest.fixture
def review_slack(mocker):
    slack = mocker.patch("app_inspect.services.undetermined.WebClient").return_value
    slack.chat_getPermalink.return_value = {"permalink": "https://example.slack.com/archives/C1/p101"}
    return slack


def _event(edited=False):
    message = {"type": "message", "user": "U1", "ts": "1.01", "text": "確認対象"}
    event = {"channel": "C1", **message}
    if edited:
        event = {
            "type": "message",
            "channel": "C1",
            "subtype": "message_changed",
            "message": message,
            "previous_message": dict(message, text="編集前"),
        }
    return {"body": json.dumps({"type": "event_callback", "team_id": "T1", "event": event})}


def _context(remaining_ms=lambda: 30000):
    return SimpleNamespace(get_remaining_time_in_millis=remaining_ms)


def test_bedrock_transient_errors_retry_until_success(bedrock):
    factory, sleep, jitter = bedrock
    converse = factory.return_value.converse
    converse.side_effect = [
        _bedrock_error(),
        _bedrock_error("ServiceUnavailable"),
        {
            "stopReason": "end_turn",
            "output": {"message": {"content": [
                {"text": '{"decision": "safe", "candidates": [], "reason": "通常の投稿"}'},
            ]}},
        },
    ]
    result = ViolationDetector(
        None, "", remaining_time_ms=lambda: 30000,
    ).detect("通常の投稿")

    assert not result.undetermined
    assert not result.is_violation
    assert converse.call_count == 3
    assert [call.args for call in jitter.call_args_list] == [(0, 200), (0, 400)]
    assert [call.args for call in sleep.call_args_list] == [(0.1,), (0.2,)]
    config = factory.call_args.kwargs["config"]
    assert config.connect_timeout + config.read_timeout == 20
    assert config.retries == {"total_max_attempts": 1}


def test_bedrock_retry_stops_to_reserve_review_time(bedrock):
    factory, sleep, _ = bedrock
    factory.return_value.converse.side_effect = _bedrock_error()
    clock = iter([30000, 11000])

    result = ViolationDetector(None, "", remaining_time_ms=lambda: next(clock)).detect("確認対象")

    assert result.undetermined
    assert "TimeoutError" in result.reason
    factory.return_value.converse.assert_called_once()
    sleep.assert_not_called()


@pytest.mark.parametrize("edited", [False, True])
def test_persistent_throttling_notifies_admin_and_records(edited, bedrock, inspection, review_slack):
    factory, sleep, _ = bedrock
    factory.return_value.converse.side_effect = _bedrock_error()
    notion = inspection["notion"]
    notion.find_violation_by_message_ts.return_value = {
        "id": "active-warning",
        "properties": {"対応ステータス": {"select": {"name": "警告済み"}}},
    }

    response = inspect_handler(_event(edited), _context())

    assert response == {"statusCode": 200, "body": "undetermined"}
    assert factory.return_value.converse.call_count == 3
    assert sleep.call_count == 2
    _assert_review(inspection, review_slack, "ThrottlingException")
    notion.find_violation_by_message_ts.assert_not_called()
    notion.mark_closed_by_edit.assert_not_called()


@pytest.mark.parametrize("failure,cause", [
    ({"stopReason": "end_turn", "output": {"message": {"content": [{"text": "not JSON"}]}}}, "JSONDecodeError"),
    (ReadTimeoutError(endpoint_url="https://bedrock.example"), "ReadTimeoutError"),
])
def test_bedrock_parse_failure_and_timeout(bedrock, inspection, review_slack, failure, cause):
    factory, sleep, _ = bedrock
    converse = factory.return_value.converse
    if isinstance(failure, Exception):
        converse.side_effect = failure
    else:
        converse.return_value = failure

    assert inspect_handler(_event(), _context())["body"] == "undetermined"
    _assert_review(inspection, review_slack, cause)
    converse.assert_called_once()
    sleep.assert_not_called()


def test_openai_missing_verdict_is_undetermined(monkeypatch, inspection, review_slack):
    monkeypatch.setenv("DETECTION_MODE", "llm_score")
    openai = inspection["openai"]
    openai.with_options.return_value = openai
    openai.chat.completions.create.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="{}"))],
    )

    assert inspect_handler(_event(), _context())["body"] == "undetermined"
    openai.with_options.assert_called_once_with(timeout=20, max_retries=0)
    _assert_review(inspection, review_slack, "violation_score")


def _assert_review(inspection, review_slack, cause):
    review_slack.chat_postMessage.assert_called_once()
    notice = review_slack.chat_postMessage.call_args.kwargs
    assert notice["channel"] == "C_ADMIN"
    assert notice["text"].startswith("判定できませんでした（要確認）")
    assert "投稿を開く" in notice["text"]
    assert "blocks" not in notice and "thread_ts" not in notice
    inspection["slack"].chat_postMessage.assert_not_called()
    inspection["notion"].create_violation_log.assert_called_once()
    record = inspection["notion"].create_violation_log.call_args.kwargs
    assert record["result"] == "Undetermined"
    assert record["message_ts"] == "1.01"
    assert cause in record["reason"]


@pytest.mark.parametrize("dry_run", [False, True])
def test_batch_counts_undetermined_and_preserves_dry_run(
    dry_run, bedrock, mocker, mock_config, review_slack,
):
    factory, _, _ = bedrock
    factory.return_value.converse.side_effect = _bedrock_error("AccessDeniedException")
    mock_config.max_messages_per_invoke = 2
    mocker.patch("app_batch.handler.load_config", return_value=mock_config)
    slack = mocker.patch("app_batch.handler.WebClient").return_value
    notion = mocker.patch("app_batch.handler.NotionClient")
    mocker.patch("app_batch.handler.iter_channel_messages", return_value=iter([
        {"ts": "1.01", "user": "U1", "text": "確認対象"},
    ]))

    response = batch_handler({"team_id": "T1", "channel_id": "C1", "dry_run": dry_run}, _context())

    assert response["ok"]
    assert response["scanned"] == 1
    assert response["undetermined"] == 1
    assert response["violations"] == 0
    slack.chat_postMessage.assert_not_called()
    if dry_run:
        notion.assert_not_called()
        review_slack.chat_postMessage.assert_not_called()
    else:
        _assert_review({"slack": slack, "notion": notion.return_value}, review_slack, "AccessDeniedException")


def test_notion_review_status_does_not_block_later_violation(mocker):
    notion = NotionClient(api_key="key", db_id="db")
    request = mocker.patch("common.notion_client.requests.post")
    request.return_value.json.return_value = {"id": "review"}
    notion.create_violation_log("post", "U1", "C1", "Undetermined", "Bedrock", message_ts="1.01")

    props = request.call_args.kwargs["json"]["properties"]
    assert props["対応ステータス"] == {"select": {"name": "判定不能"}}
    review = {"id": "review", "properties": props}
    request.return_value.json.return_value = {"results": [review], "has_more": False}
    assert not notion.check_duplicate_violation("1.01")
    assert notion.find_violation_by_message_ts("1.01") is None

    violation = {"id": "violation", "properties": {}}
    request.return_value.json.return_value["results"].append(violation)
    assert notion.check_duplicate_violation("1.01")
    assert notion.find_violation_by_message_ts("1.01") == violation
