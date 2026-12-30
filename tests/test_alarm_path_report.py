"""tests/test_alarm_path_report.py — what the daily report mail says about the weekly alarm-path test.

Reasoning:
- The history items copy the shape CloudWatch returned in stress session 8 (docs/stress/results/st-20261212.md): an action is
  "Successfully executed action <arn>" or "Failed to execute action <arn>...".
- A silent pass is the failure this exists to prevent, so every way of not knowing (no test, no subscriber, no permission)
  must read as a problem, and must be in the subject. None of them may stop the mail.
- No AWS: boto3.client is replaced. The Lambda's other half is tests/test_key_report.py, whose helpers are used here.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import MagicMock

import pytest
from botocore.exceptions import ClientError, ReadTimeoutError

from tests.test_key_report import KEYS, TOKENS, answers, body_of, handler, sent_mail  # noqa: F401

ALERTS = "arn:aws:sns:eu-west-1:123456789012:pyvar-test-alerts"
EDGE = "arn:aws:sns:us-east-1:123456789012:pyvar-test-edge-alerts"
MONDAY = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(days=2)


def item(kind: str, summary: str, when: datetime = MONDAY) -> dict[str, Any]:
    return {"HistoryItemType": kind, "HistorySummary": summary, "Timestamp": when}


CREATED = item("ConfigurationUpdate", 'Alarm "pyvar-test-alerts-path-test" created')
STATE = item("StateUpdate", "Alarm updated from OK to ALARM")
DELIVERED = item("Action", f"Successfully executed action {ALERTS}")
REFUSED = item("Action", f"Failed to execute action {ALERTS}. Received error: not authorized")
DENIED = ClientError({"Error": {"Code": "AccessDenied", "Message": ALERTS}}, "DescribeAlarmHistory")


def aws(monkeypatch: pytest.MonkeyPatch, module: Any, history: Any, subscribers: str = "1") -> Any:
    client = MagicMock()
    client.get_topic_attributes.return_value = {
        "Attributes": {"SubscriptionsConfirmed": subscribers}
    }
    if isinstance(history, Exception):
        client.describe_alarm_history.side_effect = history
    else:
        client.describe_alarm_history.return_value = {"AlarmHistoryItems": history}
    factory = MagicMock(return_value=client)
    monkeypatch.setattr(module.boto3, "client", factory)
    return factory


@pytest.mark.parametrize(
    ("history", "subscribers", "says", "well"),
    [
        ([STATE, DELIVERED, CREATED], "2", "OK, last test", True),
        ([CREATED], "1", "waiting for its first test", True),
        ([REFUSED, STATE], "1", "TEST FAILED", False),
        ([DELIVERED, item("Action", "Failed to execute action", MONDAY)], "1", "OK, last", True),
        ([REFUSED, DELIVERED], "1", "TEST FAILED", False),  # newest first
        ([], "1", "NO TEST in the last 8 days", False),
        ([STATE], "1", "NO TEST in the last 8 days", False),  # state changed, no action ran
        ([DELIVERED], "0", "NOBODY SUBSCRIBED", False),
        (DENIED, "1", "NOT CHECKED (AccessDenied)", False),
        (ReadTimeoutError(endpoint_url="u"), "1", "NOT CHECKED (ReadTimeoutError)", False),
        ([DELIVERED], "many", "NOT CHECKED (ValueError)", False),
    ],
)
def test_each_outcome(
    handler: Any,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    history: Any,
    subscribers: str,
    says: str,
    well: bool,
) -> None:
    aws(monkeypatch, handler, history, subscribers)
    line, ok = handler._alarm_path_status(ALERTS)
    assert line.startswith(f"pyvar-test-alerts: {says}") and ok is well
    assert "123456789012" not in line + caplog.text  # AWS's messages quote the account


def test_it_asks_the_topics_own_region_about_the_topics_own_alarm(
    handler: Any, monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:
    factory = aws(monkeypatch, handler, [DELIVERED])
    handler._alarm_path_status(EDGE)
    assert {call.kwargs["region_name"] for call in factory.call_args_list} == {"us-east-1"}
    asked = factory.return_value.describe_alarm_history.call_args.kwargs
    assert asked["AlarmName"] == "pyvar-test-edge-alerts-path-test"
    assert asked["ScanBy"] == "TimestampDescending"
    age = datetime.now(timezone.utc) - asked["StartDate"]
    assert timedelta(days=8) <= age < timedelta(days=8, minutes=1)


@pytest.mark.parametrize(("history", "well"), [([DELIVERED], True), ([REFUSED], False)])
def test_the_mail_is_always_sent_and_a_problem_is_in_the_subject(
    handler: Any, monkeypatch: pytest.MonkeyPatch, history: Any, well: bool  # noqa: F811
) -> None:
    monkeypatch.setattr(handler, "urlopen", answers(token_report=TOKENS, key_report=KEYS))
    monkeypatch.setattr(handler, "ALERT_TOPIC_ARNS", [ALERTS, EDGE])
    aws(monkeypatch, handler, history)

    result = handler.handler({}, None)

    message = sent_mail(handler)
    warning = "" if well else "CHECK THE ALARMS — "
    assert message["Subject"] == f"[test] {warning}pyvar daily token report — 2026-12-23"
    body = body_of(message)
    assert "Tokens issued that day: 2" in body and "Total keys: 11" in body
    assert "pyvar-test-alerts: " in body and "pyvar-test-edge-alerts: " in body
    assert ("docs/runbook-alarm-path.md" in body) is not well
    assert result["alarm_path_ok"] is well
