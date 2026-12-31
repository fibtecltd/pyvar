"""
tests/test_key_report.py — API keys issued per account in the daily report mail: the CSV and its query
(api/key_report.py), GET /internal/key-report and the token it takes, and the Lambda that mails it.

SQLite stands in for Postgres; urlopen and SES are faked. The CSV must be exactly what
scripts/api_key_report.py writes, so both are run on the same rows.
"""

from __future__ import annotations

import base64
import email
import importlib.util
import json
import sys
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from email import policy
from email.message import EmailMessage
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from jose import JWTError, jwt
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from api import key_report
from api.middleware import auth
from config import get_settings
from main import create_app
from schemas.internal import KeyReportResponse
from storage.models import ApiKey, Base, User

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import api_key_report as script  # noqa: E402
import api_key_report_task as script_task  # noqa: E402

cfg = get_settings()
ROUTE = "/api/v1/internal/key-report"
HANDLER_PATH = ROOT / "pyvar-cdk" / "lambda" / "token_report_publisher" / "handler.py"

# Ties on the count, an address a spreadsheet would run, one that needs CSV quoting, two erased accounts.
ROWS: list[tuple[str | None, int, str]] = [
    ("zed@x.com", 1, "free"),
    ("amy@x.com", 1, "education"),
    ("bob@x.com", 3, "pro"),
    ("=cmd@x.com", 2, "free"),
    ('a,b"c@x.com', 1, "free"),
    (None, 2, "free"),
    (None, 1, "free"),
]


# ── the CSV and the query ───────────────────────────────────────────────────────────────────────


def test_the_csv_and_counts_are_exactly_the_scripts(tmp_path: Path) -> None:
    csv_bytes, summary = script_task.build_report(
        [(address, count) for address, count, _ in ROWS], legacy_users=4
    )
    script.write_report(csv_bytes, tmp_path / "keys.csv")

    report = key_report.build_key_report(ROWS, 4)

    assert report.keys_csv.encode() == (tmp_path / "keys.csv").read_bytes()
    counts = asdict(report)
    del counts["keys_csv"], counts["by_tier"]  # the script has no breakdown
    assert counts == summary
    assert key_report.FORMULA_START == script.FORMULA_START
    assert "'=cmd@x.com,2" in report.keys_csv


def test_no_keys_at_all_is_a_header_only() -> None:
    report = key_report.build_key_report([], 0)
    assert report.keys_csv == "email,keys_issued\n"
    assert report.total_keys == 0 and report.erased_accounts == 0
    assert [(row.tier, row.accounts, row.keys) for row in report.by_tier] == [
        ("free", 0, 0),
        ("education", 0, 0),
        ("pro", 0, 0),
        ("enterprise", 0, 0),
    ]


def test_the_types_and_the_erased_accounts_add_up_to_the_totals() -> None:
    report = key_report.build_key_report([*ROWS, ("ops@x.com", 4, "internal")], 0)

    assert [(row.tier, row.accounts, row.keys) for row in report.by_tier] == [
        ("free", 3, 4),
        ("education", 1, 1),
        ("pro", 1, 3),
        ("enterprise", 0, 0),
        ("internal", 1, 4),  # shown only when it holds a key
    ]
    assert sum(row.accounts for row in report.by_tier) == report.named_accounts
    assert sum(row.keys for row in report.by_tier) + report.erased_keys == report.total_keys
    assert [[(row.email, row.keys_issued) for row in tier.rows] for tier in report.by_tier] == [
        [("=cmd@x.com", 2), ('a,b"c@x.com', 1), ("zed@x.com", 1)],  # the CSV's order, as stored
        [("amy@x.com", 1)],
        [("bob@x.com", 3)],
        [],
        [("ops@x.com", 4)],
    ]
    assert "internal" not in report.keys_csv  # the CSV stays what the script writes


@pytest_asyncio.fixture
async def db() -> AsyncIterator[Any]:
    engine = create_async_engine(
        "sqlite+aiosqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    async with engine.begin() as conn:
        await conn.run_sync(
            lambda c: Base.metadata.create_all(c, tables=[User.__table__, ApiKey.__table__])
        )
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as session:
        for address, keys, legacy in (
            ("a@x.com", 2, None),
            ("no-key@x.com", 0, "h" * 64),
            (None, 3, "h" * 64),
            ("c@x.com", 1, None),
        ):
            user = User(external_id=str(uuid.uuid4()), email=address, api_key_hash=legacy)
            session.add(user)
            await session.flush()
            for number in range(keys):
                session.add(
                    ApiKey(
                        user_id=user.id,
                        name="k",
                        prefix="pyvar_test",
                        key_hash=uuid.uuid4().hex,
                        revoked_at=user.created_at if number == 0 else None,
                    )
                )
        await session.commit()
    with patch("api.routes.internal.get_sessionmaker", return_value=maker):
        yield maker
    await engine.dispose()


@pytest.mark.asyncio
async def test_the_query_counts_what_the_scripts_two_selects_count(db: Any) -> None:
    async with db() as session:
        rows = [tuple(row) for row in await session.execute(text(script_task.SQL_PER_EMAIL))]
        legacy = (await session.execute(text(script_task.SQL_LEGACY))).scalar_one()
        report = await key_report.read_key_report(session)

    assert report == key_report.build_key_report([(*row, "free") for row in rows], legacy)
    assert report.keys_csv == "email,keys_issued\na@x.com,2\nc@x.com,1\n(erased accounts: 1),3\n"
    assert report.legacy_digest_users == 2  # revoked keys count; no-key@x.com is not listed


@pytest.mark.asyncio
async def test_the_type_is_the_one_that_counts_today(
    db: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cfg, "education_tier_enabled", True)
    now = datetime.now(timezone.utc)
    async with db() as session:
        for address, tier, expires in (
            ("student@x.edu", "education", now + timedelta(days=30)),
            ("lapsed@x.edu", "education", now - timedelta(days=1)),
            ("undated@x.edu", "education", None),
            ("pro@x.com", "pro", None),
            ("big@x.com", "enterprise", None),
        ):
            user = User(
                external_id=str(uuid.uuid4()), email=address, tier=tier, tier_expires_at=expires
            )
            session.add(user)
            await session.flush()
            session.add(
                ApiKey(user_id=user.id, name="k", prefix="pyvar_test", key_hash=uuid.uuid4().hex)
            )
        await session.commit()
        report = await key_report.read_key_report(session)

    # Free: a@ and c@ from the fixture (3 keys), and the two education accounts with no running grant.
    assert [(row.tier, row.accounts, row.keys) for row in report.by_tier] == [
        ("free", 4, 5),
        ("education", 1, 1),
        ("pro", 1, 1),
        ("enterprise", 1, 1),
    ]
    assert [(row.email, row.keys_issued) for row in report.by_tier[0].rows] == [
        ("a@x.com", 2),
        ("c@x.com", 1),
        ("lapsed@x.edu", 1),
        ("undated@x.edu", 1),
    ]
    assert [row.email for row in report.by_tier[1].rows] == ["student@x.edu"]


# ── the route and its token ─────────────────────────────────────────────────────────────────────


def signed(**overrides: Any) -> str:
    """A report token; an override of None drops the claim."""
    now = int(time.time())
    claims: dict[str, Any] = {
        "sub": "publisher",
        "aud": auth.REPORT_TOKEN_AUDIENCE,
        "iat": now,
        "exp": now + 600,
    }
    secret = overrides.pop("secret", cfg.jwt_secret)
    claims.update(overrides)
    claims = {name: value for name, value in claims.items() if value is not None}
    return str(jwt.encode(claims, secret, algorithm=cfg.jwt_algorithm))


async def call(path: str, token: str | None) -> Any:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    async with AsyncClient(
        transport=ASGITransport(app=create_app()), base_url="http://test"
    ) as client:
        return await client.get(path, headers=headers)


@pytest.mark.asyncio
async def test_a_report_token_gets_the_list_and_it_is_not_cached(db: Any) -> None:
    response = await call(ROUTE, signed())

    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["total_keys"] == 6 and body["named_accounts"] == 2
    assert "a@x.com,2" in body["keys_csv"]
    assert body["by_tier"][0] == {
        "tier": "free",
        "accounts": 2,
        "keys": 3,
        "rows": [
            {"email": "a@x.com", "keys_issued": 2},
            {"email": "c@x.com", "keys_issued": 1},
        ],
    }


REFUSED = {
    "a session": lambda: auth.create_access_token(user_id="u1", tier="free"),
    "an internal service token": lambda: auth.create_access_token(user_id="s", tier="internal"),
    "an admin token": lambda: signed(aud=auth.ADMIN_TOKEN_AUDIENCE),
    "a stream token": lambda: auth.create_stream_token("u1", "task-1"),
    "an API key": lambda: "pyvar_" + "A" * 43,
    "no audience": lambda: signed(aud=None),
    "two audiences": lambda: signed(aud=[auth.REPORT_TOKEN_AUDIENCE, "other"]),
    "a tier claim": lambda: signed(tier="internal"),
    "expired": lambda: signed(iat=int(time.time()) - 700, exp=int(time.time()) - 100),
    "too long a life": lambda: signed(exp=int(time.time()) + 3600),
    "no expiry": lambda: signed(exp=None),
    "no issue time": lambda: signed(iat=None),
    "no subject": lambda: signed(sub=None),
    "another secret": lambda: signed(secret="not-the-secret-not-the-secret-000000"),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", sorted(REFUSED))
async def test_every_other_credential_is_refused(db: Any, kind: str) -> None:
    response = await call(ROUTE, REFUSED[kind]())
    assert response.status_code == 401, (kind, response.text)
    assert "@" not in response.text


@pytest.mark.asyncio
async def test_no_credential_is_refused() -> None:
    assert (await call(ROUTE, None)).status_code in (401, 403)


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/api/v1/internal/token-report", "/api/v1/auth/me"])
async def test_the_report_token_opens_nothing_else(path: str) -> None:
    assert (await call(path, signed())).status_code == 401


def test_the_route_is_not_in_the_public_openapi_document() -> None:
    assert ROUTE not in create_app().openapi()["paths"]


# ── the Lambda ──────────────────────────────────────────────────────────────────────────────────


@pytest.fixture
def handler(monkeypatch: pytest.MonkeyPatch) -> Any:
    for name, value in {
        "ENV_NAME": "test",
        "JWT_SECRET_ARN": "secret-arn",
        "API_BASE_URL": "https://test.pyvar.example",
        "SES_DOMAIN": "pyvar.example",
        "NOTIFICATION_RECIPIENT": "info@pyvar.com",
        "ALERT_TOPIC_ARNS": "",  # the alarm part of the mail: tests/test_alarm_path_report.py
        "AWS_DEFAULT_REGION": "eu-west-1",
    }.items():
        monkeypatch.setenv(name, value)
    spec = importlib.util.spec_from_file_location("token_report_publisher_handler", HANDLER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "_get_secret", lambda _arn: cfg.jwt_secret)
    monkeypatch.setattr(module, "ses", MagicMock())
    return module


class FakeResponse:
    def __init__(self, body: Any) -> None:
        self.body = body

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *_exc: object) -> None:
        return None

    def read(self) -> bytes:
        return json.dumps(self.body).encode()


def answers(**by_path: Any) -> Any:
    """A urlopen whose answer depends on the last part of the path; an exception is raised."""

    def urlopen(request: Any, timeout: int) -> FakeResponse:
        answer = by_path[request.full_url.rsplit("/", 1)[-1].replace("-", "_")]
        if isinstance(answer, Exception):
            raise answer
        return FakeResponse(answer)

    return urlopen


TOKENS = {"env": "test", "date": "2026-12-23", "issued_on_date": 2, "issued_cumulative": 9}
KEYS = KeyReportResponse(**asdict(key_report.build_key_report(ROWS, 4))).model_dump()


class SentNextMorning(datetime):
    """The handler's clock: the morning after the day TOKENS counts."""

    @classmethod
    def now(cls, tz: Any = None) -> datetime:
        return datetime(2026, 12, 24, 7, 0, tzinfo=timezone.utc)


def sent_mail(handler: Any) -> EmailMessage:
    handler.ses.send_raw_email.assert_called_once()
    arguments = handler.ses.send_raw_email.call_args.kwargs
    assert arguments["Destinations"] == ["info@pyvar.com"]
    message = email.message_from_bytes(arguments["RawMessage"]["Data"], policy=policy.default)
    assert isinstance(message, EmailMessage)
    return message


def body_of(message: EmailMessage) -> str:
    part = message.get_body(preferencelist=("plain",))
    assert part is not None
    return str(part.get_content())


def test_the_api_accepts_the_token_the_lambda_signs(handler: Any) -> None:
    token = handler._sign_report_jwt(cfg.jwt_secret)
    assert auth.decode_report_payload(token) == "internal-token-report-publisher"
    claims = json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))
    assert "tier" not in claims and claims["exp"] - claims["iat"] <= 600
    with pytest.raises(JWTError):
        auth.decode_token_payload(token)


def test_the_daily_mail_carries_the_counts_and_the_csv(
    handler: Any, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(handler, "urlopen", answers(token_report=TOKENS, key_report=KEYS))
    monkeypatch.setattr(handler, "datetime", SentNextMorning)

    result = handler.handler({}, None)

    message = sent_mail(handler)
    assert message["Subject"] == "[test] pyvar daily token report — 2026-12-23"
    assert message["To"] == "info@pyvar.com"
    body = body_of(message)
    assert "Day counted: 2026-12-23 (the last full UTC day)" in body
    assert "Tokens issued that day: 2" in body
    assert "Accounts with at least one key: 5" in body
    assert "Erased accounts with keys: 2 (3 keys)" in body
    assert "Total keys: 11" in body
    assert (
        "  free: 3 accounts, 4 keys\n"
        "    email,keys_issued\n"
        "    =cmd@x.com,2\n"
        '    a,b"c@x.com,1\n'
        "    zed@x.com,1\n"
        "  educational: 1 account, 1 key\n"
        "    email,keys_issued\n"
        "    amy@x.com,1\n"
        "  pro: 1 account, 3 keys\n"
        "    email,keys_issued\n"
        "    bob@x.com,3\n"
        "  enterprise: 0 accounts, 0 keys\n"
    ) in body.replace("\r\n", "\n")
    (attachment,) = list(message.iter_attachments())
    assert attachment.get_filename() == "api-keys-test-2026-12-24.csv"  # the day it was sent
    assert attachment.get_content_type() == "text/csv"
    assert attachment.get_content().replace("\r\n", "\n") == KEYS["keys_csv"]
    assert result == {
        "env": "test",
        "date": "2026-12-23",
        "issued_on_date": 2,
        "total_keys": 11,
        "alarm_path_ok": True,
    }
    assert "@" not in caplog.text + json.dumps(result)


def test_the_raw_message_is_seven_bit_whatever_an_address_holds(
    handler: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    keys = KeyReportResponse(
        **asdict(key_report.build_key_report([("zo\u00eb@b\u00fccher.example", 1, "free")], 0))
    ).model_dump()
    monkeypatch.setattr(handler, "urlopen", answers(token_report=TOKENS, key_report=keys))

    handler.handler({}, None)

    assert handler.ses.send_raw_email.call_args.kwargs["RawMessage"]["Data"].isascii()
    (attachment,) = list(sent_mail(handler).iter_attachments())
    assert "zo\u00eb@b\u00fccher.example,1" in attachment.get_content()
    assert "    zo\u00eb@b\u00fccher.example,1" in body_of(sent_mail(handler))


@pytest.mark.parametrize(
    ("failure", "reason"),
    [
        (HTTPError("u", 503, "a@x.com", None, None), "HTTP 503"),  # type: ignore[arg-type]
        (TimeoutError("a@x.com"), "TimeoutError"),
    ],
)
def test_without_the_key_report_the_token_counts_are_still_sent(
    handler: Any,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    failure: Exception,
    reason: str,
) -> None:
    monkeypatch.setattr(handler, "urlopen", answers(token_report=TOKENS, key_report=failure))

    result = handler.handler({}, None)

    message = sent_mail(handler)
    assert "Tokens issued that day: 2" in body_of(message)
    assert f"API keys issued: NOT AVAILABLE today ({reason})." in body_of(message)
    assert list(message.iter_attachments()) == []
    assert result["total_keys"] is None
    assert reason in caplog.text and "@" not in caplog.text


def test_without_the_token_report_nothing_is_sent_and_the_lambda_fails(
    handler: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    broken = HTTPError("u", 500, "x", None, None)  # type: ignore[arg-type]
    monkeypatch.setattr(handler, "urlopen", answers(token_report=broken, key_report=KEYS))

    with pytest.raises(HTTPError):
        handler.handler({}, None)
    handler.ses.send_raw_email.assert_not_called()
