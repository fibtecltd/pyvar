"""tests/test_assistant_anonymous_share.py — anonymous use has its own part of the day's spend cap.

Reasoning:
- The owner's decision of 2026-12-30: anonymous visitors may ask typed questions, 3 an hour per address, but heavy
  anonymous use must never close the assistant for signed-in accounts. So their spend is counted twice, in the day's
  total and in a counter of its own, and an anonymous question is refused once the second reaches
  `assistant_anon_budget_share` of the cap. The total still stops everybody at the cap.
- The audit of an anonymous answer costs about ten times the answer (docs/assistant-phase0-results.md), so it must be
  charged to the anonymous counter too: without that the share would bound a tenth of what anonymous use costs.
- The gateway, its scripted model and its in-memory Redis are tests/test_assistant_gateway.py's; the Redis stand-in
  refuses a transaction over keys in different hash slots, as the real cache does.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from typing import Any

import pytest
from pydantic import ValidationError

from api.assistant import deps, routes
from api.assistant.store import MICRO, AssistantStore, anon_spend_key, spend_key
from api.middleware.auth import create_access_token
from config import Settings
from tests.test_assistant_gateway import FakeRedis, Gateway, cfg, counter, ok_reply

CAP = 5.0
SHARE = 0.3


def now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def spent(gw: Gateway) -> tuple[int, int]:
    """Today's total and its anonymous part, in millionths of a dollar."""
    return tuple(int(gw.redis.data.get(key(now()), 0)) for key in (spend_key, anon_spend_key))  # type: ignore[return-value]


def put(gw: Gateway, *, total: float, anonymous: float) -> None:
    gw.redis.data[spend_key(now())] = str(round(total * MICRO))
    gw.redis.data[anon_spend_key(now())] = str(round(anonymous * MICRO))


@pytest.fixture
def prod(monkeypatch: pytest.MonkeyPatch) -> Iterator[Gateway]:
    """The gateway with prod's numbers (pyvar-cdk/config.py; the cap and the share are the app's defaults)."""
    for name, value in {
        "assistant_enabled": True,
        "assistant_typed_enabled": True,
        "assistant_quota_anon_per_hour": 3,
        "assistant_quota_enterprise_daily": 0,
        "assistant_daily_budget_usd": CAP,
        "assistant_anon_budget_share": SHARE,
    }.items():
        monkeypatch.setattr(cfg, name, value)
    monkeypatch.setattr(deps, "_inflight", 0)
    yield Gateway()


def test_the_default_share_is_30_percent_and_must_be_a_fraction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ASSISTANT_ANON_BUDGET_SHARE", raising=False)
    assert Settings().assistant_anon_budget_share == SHARE
    assert Settings().assistant_daily_budget_usd == CAP
    monkeypatch.setenv("ASSISTANT_ANON_BUDGET_SHARE", "0.5")
    assert Settings().assistant_anon_budget_share == 0.5
    monkeypatch.setenv("ASSISTANT_ANON_BUDGET_SHARE", "30")  # percent by mistake: no share at all
    with pytest.raises(ValidationError):
        Settings()


async def test_an_address_gets_three_questions_an_hour(prod: Gateway) -> None:
    client = prod.use(*[ok_reply() for _ in range(5)])
    codes = [(await prod.post(ip="203.0.113.7")).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
    assert (await prod.post(ip="203.0.113.8")).status_code == 200  # another address has its own 3
    assert len(client.calls) == 4


async def test_when_the_share_is_used_up_visitors_are_refused_and_accounts_are_not(
    prod: Gateway,
) -> None:
    client = prod.use(ok_reply(), ok_reply(), ok_reply())
    put(prod, total=1.5, anonymous=1.5)
    before = counter("pyvar_assistant_refused_total", reason="budget", tier="anon")
    refused = await prod.post()
    assert refused.status_code == 503 and client.calls == []
    assert refused.json()["detail"]["code"] == "assistant_budget"
    assert 1 <= int(refused.headers["Retry-After"]) <= 86_400
    assert counter("pyvar_assistant_refused_total", reason="budget", tier="anon") == before + 1
    for tier in ("free", "education", "pro"):
        assert (await prod.post(token=create_access_token(f"u-{tier}", tier))).status_code == 200
    assert len(client.calls) == 3

    put(prod, total=CAP, anonymous=0)
    at_the_cap = await prod.post()
    assert refused.json() == at_the_cap.json()  # the same words as the cap's own refusal


async def test_heavy_anonymous_use_stops_at_the_share_and_leaves_the_rest_to_accounts(
    prod: Gateway,
) -> None:
    # every visitor from a new address, so only the share can stop them
    client = prod.use(*[ok_reply(cost=0.1) for _ in range(60)])
    codes = [(await prod.post(ip=f"198.51.100.{i}")).status_code for i in range(20)]
    assert codes == [200] * 15 + [503] * 5
    assert spent(prod) == (1_500_000, 1_500_000)
    token = create_access_token("user-a", "pro")
    codes = [(await prod.post(token=token)).status_code for _ in range(36)]
    assert codes == [200] * 35 + [503]  # the other $3.50, then the whole cap
    assert spent(prod) == (5_000_000, 1_500_000) and len(client.calls) == 50


async def test_the_whole_cap_still_closes_everyone(prod: Gateway) -> None:
    client = prod.use(ok_reply())
    put(prod, total=CAP, anonymous=0.2)  # under the share, but nothing is left
    for token in (None, create_access_token("user-a", "free"), create_access_token("b", "pro")):
        refused = await prod.post(token=token)
        assert refused.status_code == 503
        assert refused.json()["detail"]["code"] == "assistant_budget"
    assert client.calls == []


async def test_a_share_refusal_uses_none_of_the_visitors_quota(prod: Gateway) -> None:
    prod.use(*[ok_reply() for _ in range(3)])
    put(prod, total=1.5, anonymous=1.5)
    assert [(await prod.post(ip="192.0.2.50")).status_code for _ in range(4)] == [503] * 4
    put(prod, total=0, anonymous=0)
    assert [(await prod.post(ip="192.0.2.50")).status_code for _ in range(4)] == [200] * 3 + [429]


async def test_enterprise_is_still_refused_and_is_not_told_to_sign_in(prod: Gateway) -> None:
    client = prod.use(ok_reply())
    for tier in ("enterprise", "internal"):
        refused = await prod.post(token=create_access_token("user-e", tier))
        assert refused.status_code == 503 and client.calls == []
        detail = refused.json()["detail"]
        assert detail["code"] == "assistant_closed" and detail["message"] == deps.CLOSED_ACCOUNT


async def test_only_an_anonymous_answer_goes_on_the_anonymous_counter(prod: Gateway) -> None:
    prod.use(ok_reply(cost=0.002), ok_reply(cost=0.003))
    await prod.post(token=create_access_token("user-a", "free"))
    assert spent(prod) == (2000, 0)
    await prod.post()
    assert spent(prod) == (5000, 3000)


@pytest.mark.parametrize("signed_in, expected", [(False, (10_000, 10_000)), (True, (10_000, 0))])
async def test_the_audit_of_an_answer_is_charged_to_the_same_side(
    prod: Gateway, monkeypatch: pytest.MonkeyPatch, signed_in: bool, expected: tuple[int, int]
) -> None:
    class Quiet:
        """A watchdog with nothing pinned or degraded: only what the route asks before the audit."""

        async def standing(self, *_: Any) -> Any:
            return type("Standing", (), {"pinned": (), "degraded": False})()

        async def pinned_among(self, _: Any) -> tuple[str, ...]:
            return ()

    async def audit(*, add_spend: Any, **_: Any) -> None:
        await add_spend(0.008)  # what the runner does with the judge's bill

    monkeypatch.setattr(routes, "audit_after", audit)
    prod.app.dependency_overrides[deps.get_watchdog] = lambda: Quiet()
    prod.use(ok_reply(cost=0.002))
    token = create_access_token("user-a", "free") if signed_in else None
    assert (await prod.post(token=token)).status_code == 200
    assert spent(prod) == expected


async def test_the_store_keeps_the_total_first_and_both_counters_expire() -> None:
    redis = FakeRedis()
    store = AssistantStore(redis)
    at = dt.datetime(2026, 12, 30, 23, 59, tzinfo=dt.timezone.utc)
    await store.add_spend(0.25, at, anonymous=True)
    assert list(redis.data) == [
        "pyvar:assistant:spend:2026-12-30",
        "pyvar:assistant:spend-anon:2026-12-30",
    ]
    assert set(redis.ttls) == set(redis.data)
    gate = await store.gate(at)
    assert (gate.spent_usd, gate.anon_spent_usd) == (0.25, 0.25)
    tomorrow = await store.gate(at + dt.timedelta(minutes=2))
    assert (tomorrow.spent_usd, tomorrow.anon_spent_usd) == (0.0, 0.0)
