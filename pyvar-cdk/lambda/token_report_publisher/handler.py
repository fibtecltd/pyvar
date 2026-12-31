"""
lambda/token_report_publisher/handler.py — daily JWT-issuance and API-key email report

Reasoning:
- Scheduled once per environment (stacks/token_report_stack.py, 07:00 UTC),
  same shape as public_data_publisher and ses_suppression_handler: no VPC
  attachment, no direct DB access. Calls the API's own
  GET /internal/token-report (api/routes/internal.py) over the public
  CloudFront domain, the exact same call a browser makes, and lets the
  ECS task's existing DB connection do the real work — see either of those
  Lambdas' own module docstrings for why this shape (hand-rolled HS256 JWT,
  API_BASE_URL env var) is used instead of a VPC-attached Lambda with its
  own DB credentials.
- The token count is for the last full UTC day (the API picks it), because a
  count of the current day at 07:00 would leave most of each day out of every
  mail. The API-key list is the list at the time of sending.
- Deliberately two separate per-environment emails, not one combined
  dev+prod email: dev and prod are fully isolated (separate VPCs, separate
  SES identities per ses_stack.py — pyvar.com for dev, mail.pyvar.com for
  prod, split apart after sharing one identity broke prod's first deploy).
  Combining into one email would mean building this codebase's first
  cross-environment shared stack; not worth it for a daily count.
- Source address is f"reports@{SES_DOMAIN}" (SES_DOMAIN = cfg.ses_domain_name,
  same value api_stack.py uses to build SES_SENDER_EMAIL) — a domain
  identity can send from any local part, so this doesn't need its own
  identity or DNS record, just the existing per-env one.
- No error swallowing here (unlike public_data_publisher's demo-refresh,
  which deliberately keeps the previous good result on failure): this
  Lambda does exactly one thing per invocation, so a real failure should
  raise and surface as a Lambda error / CloudWatch metric rather than
  silently skip a day's report.
- The one exception is the API-key part (owner's decision, 2026-12-23: the
  output of scripts/api_key_report.py goes in this mail): if it cannot be
  read, the token counts are still sent and the mail says the key report is
  missing. Raising there would send nothing, or, on Lambda's retries, the
  same mail three times.
- The key list holds e-mail addresses. It is read from GET /internal/key-report
  with its own token (`aud` "pyvar-report"), goes into the mail as a CSV
  attachment, and is never logged or returned.
- The text also splits those accounts and keys by account type, with each
  account's address and number of keys under its type (owner's request,
  2026-12-31). So the text holds addresses too: like the CSV, it is never
  logged or returned.
- The mail also says whether the alarms can reach anybody: the result of each alert
  topic's weekly test (stacks/alarm_path_test.py) and its number of confirmed
  subscribers. It is said here because this mail does not go through those topics.
  A problem is put in the subject. Like the key part, it never stops the mail.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from http.client import HTTPException
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

ENV_NAME = os.environ["ENV_NAME"]
JWT_SECRET_ARN = os.environ["JWT_SECRET_ARN"]
API_BASE_URL = os.environ["API_BASE_URL"]
SES_DOMAIN = os.environ["SES_DOMAIN"]
NOTIFICATION_RECIPIENT = os.environ["NOTIFICATION_RECIPIENT"]
ALERT_TOPIC_ARNS = [arn for arn in os.environ["ALERT_TOPIC_ARNS"].split(",") if arn]

SENDER_EMAIL = f"reports@{SES_DOMAIN}"
PUBLISHER = "internal-token-report-publisher"
REPORT_AUDIENCE = "pyvar-report"  # api/middleware/auth.py::REPORT_TOKEN_AUDIENCE

TIER_LABELS = {
    "education": "educational"
}  # the owner's word for it; the other types keep their name

ALARM_PATH_TEST_SUFFIX = "-path-test"  # stacks/alarm_path_test.py names the test alarms
ALARM_PATH_TEST_DAYS = 8  # the test is weekly; one day of slack
ALARM_PATH_CONFIG = Config(connect_timeout=3, read_timeout=5, retries={"total_max_attempts": 2})

logger = logging.getLogger(__name__)

secretsmanager = boto3.client("secretsmanager")
ses = boto3.client("ses")


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _sign(secret: str, claims: dict[str, Any]) -> str:
    """Hand-rolled HS256 JWT — see module docstring for why (copied from
    ses_suppression_handler/public_data_publisher's own helper)."""
    header = _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    payload = _b64url(json.dumps(claims).encode())
    signing_input = f"{header}.{payload}".encode()
    signature = hmac.new(secret.encode(), signing_input, hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64url(signature)}"


def _sign_service_jwt(secret: str) -> str:
    """The "internal" service token of GET /internal/token-report."""
    expire = datetime.now(timezone.utc) + timedelta(minutes=10)
    return _sign(secret, {"sub": PUBLISHER, "tier": "internal", "exp": int(expire.timestamp())})


def _sign_report_jwt(secret: str) -> str:
    """The token of GET /internal/key-report: an audience, no tier, ten minutes."""
    now = int(datetime.now(timezone.utc).timestamp())
    return _sign(secret, {"sub": PUBLISHER, "aud": REPORT_AUDIENCE, "iat": now, "exp": now + 600})


def _get_secret(secret_arn: str) -> str:
    return secretsmanager.get_secret_value(SecretId=secret_arn)["SecretString"]


def _get_json(path: str, token: str) -> dict[str, Any]:
    req = Request(f"{API_BASE_URL}/api/v1/internal/{path}", method="GET")
    req.add_header("Authorization", f"Bearer {token}")
    with urlopen(req, timeout=15) as resp:  # nosec B310  # fixed, hardcoded API domain
        return json.loads(resp.read())


def _tier_lines(by_tier: list[dict[str, Any]]) -> str:
    """Per account type, its counts and then its accounts, written as in the CSV: email,keys_issued.

    With the erased accounts, the counts add up to the totals above them.
    """
    return "".join(
        f"  {TIER_LABELS.get(row['tier'], row['tier'])}: "
        f"{row['accounts']} account{'' if row['accounts'] == 1 else 's'}, "
        f"{row['keys']} key{'' if row['keys'] == 1 else 's'}\n"
        + ("    email,keys_issued\n" if row["rows"] else "")
        + "".join(f"    {account['email']},{account['keys_issued']}\n" for account in row["rows"])
        for row in by_tier
    )


def _key_section(token: str) -> tuple[str, str | None, int | None]:
    """The mail's text about API keys, the CSV to attach and the total; no CSV if it cannot be read."""
    try:
        keys = _get_json("key-report", token)
        text = (
            "API keys issued since the start (revoked and expired keys included):\n"
            f"  Accounts with at least one key: {keys['named_accounts']}\n"
            f"  Erased accounts with keys: {keys['erased_accounts']} ({keys['erased_keys']} keys)\n"
            f"  Total keys: {keys['total_keys']}\n"
            f"  Accounts with a legacy digest: {keys['legacy_digest_users']}\n"
            "\n"
            "By account type, as it is today (erased accounts are not in these lines):\n"
            f"{_tier_lines(keys['by_tier'])}"
            "\n"
            "All accounts in one list: see the attached CSV.\n"
        )
        return text, str(keys["keys_csv"]), int(keys["total_keys"])
    except (OSError, ValueError, KeyError, HTTPException) as exc:
        # The class and status only: a message could quote the response, which holds addresses.
        reason = f"HTTP {exc.code}" if isinstance(exc, HTTPError) else type(exc).__name__
        logger.error("key report unavailable: %s", reason)
        return f"API keys issued: NOT AVAILABLE today ({reason}).\n", None, None


def _alarm_path_status(topic_arn: str) -> tuple[str, bool]:
    """One topic's line for the mail, and whether its alarms can be trusted to arrive."""
    region, topic_name = topic_arn.split(":")[3], topic_arn.split(":")[5]
    try:
        topic = boto3.client("sns", region_name=region, config=ALARM_PATH_CONFIG)
        attributes = topic.get_topic_attributes(TopicArn=topic_arn)["Attributes"]
        subscribers = int(attributes["SubscriptionsConfirmed"])
        cloudwatch = boto3.client("cloudwatch", region_name=region, config=ALARM_PATH_CONFIG)
        history = cloudwatch.describe_alarm_history(
            AlarmName=f"{topic_name}{ALARM_PATH_TEST_SUFFIX}",
            StartDate=datetime.now(timezone.utc) - timedelta(days=ALARM_PATH_TEST_DAYS),
            ScanBy="TimestampDescending",
        )["AlarmHistoryItems"]
    except (BotoCoreError, ClientError, KeyError, ValueError) as exc:
        # The code only: AWS's messages quote ARNs with the account number.
        code = exc.response["Error"]["Code"] if isinstance(exc, ClientError) else type(exc).__name__
        logger.error("alarm path not checked: %s: %s", topic_name, code)
        return f"{topic_name}: NOT CHECKED ({code})", False

    if subscribers == 0:
        return f"{topic_name}: NOBODY SUBSCRIBED, its alarms reach nobody", False
    to = f"{subscribers} confirmed subscriber{'s' if subscribers > 1 else ''}"
    tests = [item for item in history if item["HistoryItemType"] == "Action"]
    if tests:
        when = f"{tests[0]['Timestamp'].astimezone(timezone.utc):%Y-%m-%d %H:%M} UTC"
        if tests[0]["HistorySummary"].startswith("Successfully executed action"):
            return f"{topic_name}: OK, last test {when}, {to}", True
        return f"{topic_name}: TEST FAILED on {when}, its alarms reach nobody", False
    if any(item["HistoryItemType"] == "ConfigurationUpdate" for item in history):
        return f"{topic_name}: waiting for its first test (Mondays, 06:30 UTC), {to}", True
    return f"{topic_name}: NO TEST in the last {ALARM_PATH_TEST_DAYS} days", False


def _alarm_path_section() -> tuple[str, bool]:
    """The mail's text about the alarm path, and whether all of it is well."""
    results = [_alarm_path_status(arn) for arn in ALERT_TOPIC_ARNS]
    lines = "".join(f"  {line}\n" for line, _ in results)
    well = all(ok for _, ok in results)
    advice = "" if well else "What to do: docs/runbook-alarm-path.md in the repository.\n"
    return f"Can the alarms reach you?\n{lines}{advice}", well


def _send_report_email(
    report: dict[str, Any],
    key_text: str,
    keys_csv: str | None,
    alarm_text: str,
    alarms_well: bool,
) -> None:
    message = EmailMessage()
    warning = "" if alarms_well else "CHECK THE ALARMS — "
    message["Subject"] = f"[{ENV_NAME}] {warning}pyvar daily token report — {report['date']}"
    message["From"] = SENDER_EMAIL
    message["To"] = NOTIFICATION_RECIPIENT
    message.set_content(
        f"pyvar daily JWT-issuance report — {ENV_NAME}\n"
        f"Day counted: {report['date']} (the last full UTC day)\n\n"
        f"Tokens issued that day: {report['issued_on_date']}\n"
        f"Tokens issued cumulative (since inception, at the time of sending): "
        f"{report['issued_cumulative']}\n\n"
        f"{key_text}\n"
        f"{alarm_text}",
        cte="quoted-printable",  # both parts stay 7-bit, whatever an address holds
    )
    if keys_csv is not None:
        # Named by the day it was sent: the list is as it stands now, not on the day counted.
        sent_on = datetime.now(timezone.utc).date().isoformat()
        message.add_attachment(
            keys_csv,
            subtype="csv",
            cte="base64",
            filename=f"api-keys-{ENV_NAME}-{sent_on}.csv",
        )
    ses.send_raw_email(
        Source=SENDER_EMAIL,
        Destinations=[NOTIFICATION_RECIPIENT],
        RawMessage={"Data": message.as_bytes()},
    )


def handler(event, context):  # noqa: ANN001, ANN201 — Lambda entrypoint signature is fixed
    jwt_secret = _get_secret(JWT_SECRET_ARN)
    report = _get_json("token-report", _sign_service_jwt(jwt_secret))
    key_text, keys_csv, total_keys = _key_section(_sign_report_jwt(jwt_secret))
    alarm_text, alarms_well = _alarm_path_section()
    _send_report_email(report, key_text, keys_csv, alarm_text, alarms_well)
    return {
        "env": ENV_NAME,
        "date": report["date"],
        "issued_on_date": report["issued_on_date"],
        "total_keys": total_keys,
        "alarm_path_ok": alarms_well,
    }
