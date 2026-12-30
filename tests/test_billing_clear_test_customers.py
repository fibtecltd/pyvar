"""tests/test_billing_clear_test_customers.py — forgetting the sandbox's Stripe customers before Stripe goes live.

Reasoning:
- The change itself is one UPDATE. What needs proof is when it must NOT happen: unlinking an account whose customer is
  live leaves it on Pro after it cancels, because the webhook finds the account by that id. So each guard of
  api/billing_unlink.py is tried alone, with everything else in order, and the ids must all still be there.
- The key guard reads the secret again inside an ECS task: a running task keeps the key it fetched at start, so the
  test puts a test key in settings and a live one in the (fake) Secrets Manager.
- The script is run against the real application over an in-memory database (tests/script_world.py). Nothing here calls
  Stripe, AWS or Redis; importing stripe would fail these tests.
"""

from __future__ import annotations

import json
import sys
from types import SimpleNamespace
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy import select
from structlog.testing import capture_logs

from api import billing_gate, billing_unlink
from storage.models import User
from tests import test_education_admin as admin_tests
from tests.script_world import load_script, run_script, script_world
from tests.test_billing_checkout_allow import FakeSetRedis
from tests.test_education_admin import ADMIN, CLEAR_TEST_CUSTOMERS

db = admin_tests.db
client = admin_tests.client
mail = admin_tests.mail
redis = admin_tests.redis

pytestmark = pytest.mark.asyncio

script = load_script("billing_clear_test_customers")
cfg = billing_unlink.cfg


@pytest.fixture(autouse=True)
def ready(monkeypatch: pytest.MonkeyPatch) -> FakeSetRedis:
    """Prod as it should be at that step: a test key, the gate on, nobody on the allow list. And no Stripe module."""
    fake = FakeSetRedis()
    monkeypatch.setattr(billing_gate, "_redis", lambda: fake)
    monkeypatch.setattr(cfg, "app_env", "prod")
    monkeypatch.setattr(cfg, "stripe_secret_key", "rk_test_dummy")
    monkeypatch.setattr(cfg, "stripe_checkout_restricted", True)
    monkeypatch.setitem(sys.modules, "stripe", None)
    return fake


async def add(db: Any, name: str, tier: str = "free", customer: bool = True) -> None:
    async with db() as session:
        session.add(
            User(
                external_id=f"ext-{name}",
                email=f"{name}@uni.example",
                tier=tier,
                email_verified=True,
                stripe_customer_id=f"cus_{name}" if customer else None,
            )
        )
        await session.commit()


async def links(db: Any) -> dict[str, str | None]:
    async with db() as session:
        rows = (await session.execute(select(User.external_id, User.stripe_customer_id))).all()
    return {str(account): customer for account, customer in rows}


async def three(db: Any) -> None:
    await add(db, "ada")
    await add(db, "grace", tier="education")
    await add(db, "mary", customer=False)


async def post(client: Any, **body: Any) -> Any:
    return await client.post(CLEAR_TEST_CUSTOMERS, json=body, headers=ADMIN)


# ── the route ────────────────────────────────────────────────────────────────────────────────────────────────


async def test_it_only_counts_unless_told_to_apply(client, db) -> None:
    await three(db)
    response = await post(client)
    assert response.status_code == 200
    assert response.json() == {
        "linked": {"education": 1, "free": 1},
        "blocked_by": [],
        "reasons": [],
        "cleared": 0,
        "applied": False,
    }
    assert await links(db) == {"ext-ada": "cus_ada", "ext-grace": "cus_grace", "ext-mary": None}


async def test_apply_clears_every_id_and_nothing_else(client, db) -> None:
    await three(db)
    with capture_logs() as logs:
        response = await post(client, apply=True, expected=2)
    assert response.json()["cleared"] == 2 and response.json()["applied"] is True
    async with db() as session:
        users = (await session.execute(select(User).order_by(User.external_id))).scalars().all()
    assert [(u.external_id, u.tier, u.email, u.stripe_customer_id) for u in users] == [
        ("ext-ada", "free", "ada@uni.example", None),
        ("ext-grace", "education", "grace@uni.example", None),
        ("ext-mary", "free", "mary@uni.example", None),
    ]
    told = response.text + repr(logs)
    assert "cus_" not in told and "ext-" not in told and "@" not in told
    assert {entry["event"] for entry in logs} >= {
        "billing_test_customers_cleared",
        "billing_admin_clear_test_customers",
    }


@pytest.mark.parametrize("key", [None, "", "sk_live_dummy", "rk_live_dummy", "something_else"])
async def test_without_a_test_key_nothing_is_changed(client, db, monkeypatch, key) -> None:
    await three(db)
    monkeypatch.setattr(cfg, "stripe_secret_key", key)
    assert (await post(client)).json()["blocked_by"] == [billing_unlink.KEY_NOT_TEST]
    response = await post(client, apply=True, expected=2)
    assert response.status_code == 409 and "not a test key" in response.json()["detail"]
    assert (await links(db))["ext-ada"] == "cus_ada"


@pytest.mark.parametrize(("stored", "blocked"), [("rk_live_dummy", True), ("rk_test_dummy", False)])
async def test_in_a_task_the_key_is_read_again_because_a_task_keeps_the_old_one(
    client, db, monkeypatch, stored, blocked
) -> None:
    await three(db)
    asked: list[str] = []

    def get_secret_value(SecretId: str) -> dict[str, str]:  # noqa: N803 — boto3's own argument name
        asked.append(SecretId)
        return {"SecretString": stored}

    secrets = SimpleNamespace(
        client=lambda name: SimpleNamespace(get_secret_value=get_secret_value)
    )
    monkeypatch.setitem(sys.modules, "boto3", secrets)
    monkeypatch.setattr(cfg, "ecs_container_metadata_uri_v4", "http://169.254.170.2/v4/x")
    assert bool((await post(client)).json()["blocked_by"]) is blocked
    assert asked == ["pyvar/prod/stripe-secret-key"]


async def test_a_secret_that_cannot_be_read_blocks(client, db, monkeypatch) -> None:
    await three(db)

    def refuse(name: str) -> Any:
        raise RuntimeError("no access to arn:aws:zz")

    monkeypatch.setitem(sys.modules, "boto3", SimpleNamespace(client=refuse))
    monkeypatch.setattr(cfg, "ecs_container_metadata_uri_v4", "http://169.254.170.2/v4/x")
    with capture_logs() as logs:
        assert (await post(client)).json()["blocked_by"] == [billing_unlink.KEY_NOT_TEST]
    assert "arn:" not in repr(logs) and "RuntimeError" in repr(logs)


async def test_while_a_checkout_can_be_started_nothing_is_changed(client, db, ready) -> None:
    await three(db)
    ready.sets[billing_gate.CHECKOUT_ALLOW_KEY] = {"ext-ada"}
    response = await post(client, apply=True, expected=2)
    assert response.status_code == 409 and "checkout is open" in response.json()["detail"]
    ready.sets.clear()
    ready.down = True  # and a list that cannot be read counts as open
    assert (await post(client)).json()["blocked_by"] == [billing_unlink.CHECKOUT_OPEN]
    assert (await links(db))["ext-ada"] == "cus_ada"


async def test_prod_refuses_once_the_gate_is_gone_whatever_the_key_says(
    client, db, monkeypatch
) -> None:
    await three(db)
    monkeypatch.setattr(cfg, "stripe_checkout_restricted", False)
    assert (await post(client, apply=True, expected=2)).status_code == 409
    monkeypatch.setattr(
        cfg, "app_env", "dev"
    )  # an environment that never had a gate is not asked for one
    assert (await post(client, apply=True, expected=2)).status_code == 200


async def test_a_linked_pro_account_stops_the_whole_change(client, db) -> None:
    await three(db)
    await add(db, "payer", tier="pro")
    response = await post(client, apply=True, expected=3)
    assert response.status_code == 409 and "Pro account" in response.json()["detail"]
    assert (await links(db))["ext-ada"] == "cus_ada"


async def test_an_account_that_became_pro_after_the_count_is_kept(client, db, monkeypatch) -> None:
    await three(db)
    await add(db, "payer", tier="pro")

    async def counted_before(session: Any) -> dict[str, int]:
        return {"free": 3}

    monkeypatch.setattr(billing_unlink, "_linked_by_tier", counted_before)
    assert (await post(client, apply=True, expected=3)).status_code == 409
    assert await links(db) == {
        "ext-ada": "cus_ada",
        "ext-grace": "cus_grace",
        "ext-mary": None,
        "ext-payer": "cus_payer",
    }


async def test_another_number_than_the_operator_saw_changes_nothing(client, db) -> None:
    await three(db)
    response = await post(client, apply=True, expected=1)
    assert response.status_code == 409 and "were expected" in response.json()["detail"]
    assert (await links(db))["ext-ada"] == "cus_ada"
    assert (await post(client, apply=True)).status_code == 422  # and the number is required


# ── the script ───────────────────────────────────────────────────────────────────────────────────────────────


@pytest_asyncio.fixture
async def world(tmp_path, monkeypatch):
    async with script_world(script, tmp_path, monkeypatch, "clear-test-customers.jsonl") as w:
        yield w


PROD = ["--env", "prod", "--yes-prod"]


async def test_the_script_is_a_dry_run_unless_told_otherwise(world) -> None:
    await three(world["maker"])
    code, out, err = await run_script(script, world, *PROD)
    assert code == 0, err
    assert "accounts linked to a Stripe customer: 2 (education 1, free 1)" in out
    assert "nothing was changed. Add --yes to clear them." in out
    assert [call["body"] for call in world["seen"]] == [{"apply": False}]
    assert not world["ledger"].exists()


async def test_the_script_clears_confirms_and_records_counts_only(world) -> None:
    await three(world["maker"])
    code, out, err = await run_script(script, world, *PROD, "--yes", "--operator", "fibtec-ops")
    assert code == 0, err
    assert "cleared: 2 account(s); confirmed by the API" in out
    assert set((await links(world["maker"])).values()) == {None}
    ledger = world["ledger"].read_text()
    record = json.loads(ledger)
    assert record["cleared"] == 2 and record["by"] == "fibtec-ops" and record["env"] == "prod"
    assert oct(world["ledger"].stat().st_mode & 0o777) == "0o600"
    assert "cus_" not in out + ledger and "ext-" not in out + ledger and "@" not in out + ledger
    code, out, _ = await run_script(script, world, *PROD, "--yes")
    assert code == 0 and "nothing to clear" in out


async def test_the_script_says_what_is_in_the_way_and_does_not_ask_for_the_change(world) -> None:
    await three(world["maker"])
    await add(world["maker"], "payer", tier="pro")
    code, out, _ = await run_script(script, world, *PROD)
    assert code == 0 and "in the way: a Pro account is still linked" in out and "Not ready" in out
    code, out, err = await run_script(script, world, *PROD, "--yes")
    assert code == 2 and "nothing was changed" in err
    assert all(call["body"] == {"apply": False} for call in world["seen"])


async def test_the_script_does_not_say_cleared_when_the_api_still_shows_a_link(world) -> None:
    await three(world["maker"])

    def lies(body: dict[str, Any]) -> tuple[int, Any] | None:
        return (200, {"applied": True, "cleared": 2}) if body.get("apply") else None

    world["state"]["hook"] = lies
    code, out, err = await run_script(script, world, *PROD, "--yes")
    assert code == 5 and "still shows a linked account" in err
    assert "cleared:" not in out and not world["ledger"].exists()


async def test_prod_needs_its_flag_and_no_call_is_made(world) -> None:
    code, _, err = await run_script(script, world, "--env", "prod")
    assert code == 2 and "--yes-prod" in err and world["seen"] == []
