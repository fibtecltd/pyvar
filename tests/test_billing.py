"""
tests/test_billing.py — Integration tests for the Stripe Checkout + webhook
flow (item 5, Phase A — api/routes/billing.py).

Reasoning:
- Same FakeAsyncSession/patch_sessionmaker pattern as tests/test_auth.py —
  the DB session is mocked at api.routes.billing.get_sessionmaker, never a
  real Postgres.
- The real `stripe` module is imported and used for its exception types
  (stripe.error.SignatureVerificationError) — only the specific SDK calls
  each test cares about are patched (stripe.Webhook.construct_event,
  stripe.Customer.create, stripe.checkout.Session.create/retrieve), never
  the whole module replaced with a MagicMock, since api/routes/billing.py's
  own `except stripe.error.SignatureVerificationError` needs a real
  exception class to catch, not a mock attribute. api/routes/billing.py's
  `_stripe_client()` is patched to return this same real module — no
  network call to api.stripe.com ever happens because every method that
  would make one is itself patched.
- FakeAsyncSession.execute() (item 5 §8 follow-on) now has to answer TWO
  distinct queries per webhook call — the BillingEvent idempotency lookup,
  then the User lookup — so it dispatches on the statement's mapped entity
  (select(User) vs select(BillingEvent)) rather than returning one fixed
  result regardless of query, the way it could when there was only ever one
  query per call.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import stripe as stripe_sdk
from httpx import ASGITransport, AsyncClient
from jose import jwt

from api.middleware.auth import create_access_token
from api.middleware.billing_lifecycle import EVENT_UPGRADED
from api.routes import billing as billing_module
from config import get_settings
from main import create_app
from storage.models import BillingEvent, User

cfg = get_settings()


# ── Fakes ──────────────────────────────────────────────────────────────────────


class FakeResult:
    def __init__(self, value):
        self._value = value

    def scalar_one_or_none(self):
        return self._value


class FakeAsyncSession:
    """Same shape as tests/test_auth.py's FakeAsyncSession.

    duplicate_result answers the webhook's BillingEvent idempotency lookup
    (None = "not a duplicate", the common case for every existing test here);
    lookup_result answers the User lookup — see module docstring for why
    these can no longer share one fixed result the way a single-query
    handler could.
    """

    def __init__(self, lookup_result=None, duplicate_result=None):
        self._lookup_result = lookup_result
        self._duplicate_result = duplicate_result
        self.added: list = []
        self.committed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def execute(self, stmt):
        entity = stmt.column_descriptions[0]["entity"]
        if entity is BillingEvent:
            return FakeResult(self._duplicate_result)
        return FakeResult(self._lookup_result)

    def add(self, obj):
        self.added.append(obj)

    async def commit(self):
        self.committed = True


def patch_sessionmaker(fake_session: FakeAsyncSession):
    return patch("api.routes.billing.get_sessionmaker", return_value=lambda: fake_session)


def patch_stripe_client():
    """Route _stripe_client() to the real stripe module (imported above),
    so real exception types stay catchable — see module docstring."""
    return patch("api.routes.billing._stripe_client", return_value=stripe_sdk)


def configure_billing(monkeypatch, *, price_id: str = "price_pro_123") -> None:
    monkeypatch.setattr(billing_module.cfg, "stripe_secret_key", "sk_test_123")
    monkeypatch.setattr(billing_module.cfg, "stripe_price_id_pro", price_id)


@pytest.fixture
def app():
    return create_app()


def auth_header(user_id: str = "ext-1", tier: str = "free") -> dict:
    token = create_access_token(user_id=user_id, tier=tier)
    return {"Authorization": f"Bearer {token}"}


# ── POST /billing/checkout ───────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_checkout_requires_auth(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/api/v1/billing/checkout")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_checkout_returns_503_when_not_configured(app, monkeypatch):
    monkeypatch.setattr(billing_module.cfg, "stripe_secret_key", None)
    monkeypatch.setattr(billing_module.cfg, "stripe_price_id_pro", None)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/api/v1/billing/checkout", headers=auth_header())
    assert resp.status_code == 503


@pytest.mark.asyncio
async def test_checkout_creates_stripe_customer_when_none_exists(app, monkeypatch):
    configure_billing(monkeypatch)
    user_row = User(external_id="ext-1", email="new-pro@example.com", tier="free")
    session = FakeAsyncSession(lookup_result=user_row)

    fake_stripe = MagicMock()
    fake_stripe.Customer.create.return_value = MagicMock(id="cus_new123")
    fake_stripe.checkout.Session.create.return_value = MagicMock(
        url="https://checkout.stripe.com/session/xyz"
    )

    with (
        patch_sessionmaker(session),
        patch("api.routes.billing._stripe_client", return_value=fake_stripe),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post("/api/v1/billing/checkout", headers=auth_header())

    assert resp.status_code == 200
    assert resp.json() == {"checkout_url": "https://checkout.stripe.com/session/xyz"}
    fake_stripe.Customer.create.assert_called_once()
    assert user_row.stripe_customer_id == "cus_new123"
    assert session.committed is True
    create_kwargs = fake_stripe.checkout.Session.create.call_args.kwargs
    assert create_kwargs["customer"] == "cus_new123"
    assert create_kwargs["mode"] == "subscription"
    assert create_kwargs["line_items"] == [{"price": "price_pro_123", "quantity": 1}]
    # The Stripe account is shared with other Fibtec services: our customer is marked as pyvar's.
    assert fake_stripe.Customer.create.call_args.kwargs["metadata"] == {
        "external_id": "ext-1",
        "service": "pyvar",
    }


@pytest.mark.asyncio
async def test_checkout_reuses_existing_stripe_customer(app, monkeypatch):
    configure_billing(monkeypatch)
    user_row = User(
        external_id="ext-2",
        email="returning@example.com",
        tier="free",
        stripe_customer_id="cus_existing",
    )
    session = FakeAsyncSession(lookup_result=user_row)

    fake_stripe = MagicMock()
    fake_stripe.checkout.Session.create.return_value = MagicMock(
        url="https://checkout.stripe.com/session/abc"
    )

    with (
        patch_sessionmaker(session),
        patch("api.routes.billing._stripe_client", return_value=fake_stripe),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/billing/checkout", headers=auth_header(user_id="ext-2")
            )

    assert resp.status_code == 200
    fake_stripe.Customer.create.assert_not_called()  # not recreated
    assert session.committed is False  # nothing needed writing
    create_kwargs = fake_stripe.checkout.Session.create.call_args.kwargs
    assert create_kwargs["customer"] == "cus_existing"


@pytest.mark.asyncio
async def test_checkout_session_is_marked_as_pyvar_and_leaves_adaptive_pricing_on(app, monkeypatch):
    """The Checkout session carries the service marker and never sends `adaptive_pricing`.

    The marker is on the session, on the subscription it creates, and on the customer, so the other
    services' webhooks can tell pyvar's events from their own. Adaptive Pricing is on in the shared Stripe
    account by the owner's decision (2026-11-23, payments are collected worldwide): the session must not
    switch it off.
    """
    configure_billing(monkeypatch)
    user_row = User(
        external_id="ext-3", email="gbp@example.com", tier="free", stripe_customer_id="cus_gbp"
    )
    session = FakeAsyncSession(lookup_result=user_row)

    fake_stripe = MagicMock()
    fake_stripe.checkout.Session.create.return_value = MagicMock(
        url="https://checkout.stripe.com/session/gbp"
    )

    with (
        patch_sessionmaker(session),
        patch("api.routes.billing._stripe_client", return_value=fake_stripe),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/billing/checkout", headers=auth_header(user_id="ext-3")
            )

    assert resp.status_code == 200
    create_kwargs = fake_stripe.checkout.Session.create.call_args.kwargs
    assert "adaptive_pricing" not in create_kwargs
    assert create_kwargs["metadata"] == {"service": "pyvar"}
    assert create_kwargs["subscription_data"] == {"metadata": {"service": "pyvar"}}
    assert billing_module.STRIPE_SERVICE == "pyvar"


async def _checkout_create_kwargs(app, monkeypatch) -> dict:
    """POST /billing/checkout for an existing Stripe customer and return what Session.create was given."""
    configure_billing(monkeypatch)
    user_row = User(
        external_id="ext-4", email="tax@example.com", tier="free", stripe_customer_id="cus_tax"
    )
    session = FakeAsyncSession(lookup_result=user_row)
    fake_stripe = MagicMock()
    fake_stripe.checkout.Session.create.return_value = MagicMock(
        url="https://checkout.stripe.com/session/tax"
    )
    with (
        patch_sessionmaker(session),
        patch("api.routes.billing._stripe_client", return_value=fake_stripe),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/billing/checkout", headers=auth_header(user_id="ext-4")
            )
    assert resp.status_code == 200
    return dict(fake_stripe.checkout.Session.create.call_args.kwargs)


_TAX_KEYS = ("automatic_tax", "tax_id_collection", "customer_update", "invoice_creation")


@pytest.mark.asyncio
async def test_checkout_sends_no_tax_parameters_while_the_flag_is_off(app, monkeypatch):
    """Stripe Tax needs the head-office address first, so the default session is what it was before."""
    monkeypatch.setattr(billing_module.cfg, "stripe_automatic_tax_enabled", False)
    create_kwargs = await _checkout_create_kwargs(app, monkeypatch)
    for key in _TAX_KEYS:
        assert key not in create_kwargs


@pytest.mark.asyncio
async def test_checkout_sends_stripe_tax_and_tax_ids_when_the_flag_is_on(app, monkeypatch):
    """The three parameters, for an existing customer: tax, VAT IDs, the saved name and address.

    `customer_update` carries both name and address because tax_id_collection with an existing customer
    needs the name, and a renewal's tax is worked out from the address saved on the customer.
    """
    monkeypatch.setattr(billing_module.cfg, "stripe_automatic_tax_enabled", True)
    create_kwargs = await _checkout_create_kwargs(app, monkeypatch)
    assert create_kwargs["automatic_tax"] == {"enabled": True}
    assert create_kwargs["tax_id_collection"] == {"enabled": True}
    assert create_kwargs["customer_update"] == {"name": "auto", "address": "auto"}
    # Stripe refuses invoice_creation in subscription mode (the invoice is created automatically): never sent
    assert "invoice_creation" not in create_kwargs
    # unchanged by the flag: the customer, the marker, and Adaptive Pricing left on
    assert create_kwargs["customer"] == "cus_tax"
    assert create_kwargs["metadata"] == {"service": "pyvar"}
    assert "adaptive_pricing" not in create_kwargs


class _AllowSet:
    """Just the one Redis command the checkout gate uses (api/billing_gate.py)."""

    def __init__(self, *members: str) -> None:
        self.members = set(members)

    async def sismember(self, key: str, member: str) -> bool:
        assert key == "pyvar:billing:checkout:allow"
        return member in self.members


async def _checkout_while_restricted(app, monkeypatch, redis_client, *, user_id: str):
    """POST /billing/checkout with the restriction on; return the response and the Stripe fake."""
    configure_billing(monkeypatch)
    monkeypatch.setattr(billing_module.cfg, "stripe_checkout_restricted", True)
    monkeypatch.setattr("api.billing_gate._redis", lambda: redis_client)
    user_row = User(
        external_id=user_id, email="gate@example.com", tier="free", stripe_customer_id="cus_gate"
    )
    session = FakeAsyncSession(lookup_result=user_row)
    fake_stripe = MagicMock()
    fake_stripe.checkout.Session.create.return_value = MagicMock(
        url="https://checkout.stripe.com/session/gate"
    )
    with (
        patch_sessionmaker(session),
        patch("api.routes.billing._stripe_client", return_value=fake_stripe),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/billing/checkout", headers=auth_header(user_id=user_id)
            )
    return resp, fake_stripe


@pytest.mark.asyncio
async def test_a_restricted_checkout_is_refused_for_an_account_not_in_the_allow_set(
    app, monkeypatch
):
    """The same returned 503 as "billing is not configured"; Stripe is never called, no customer is made."""
    resp, fake_stripe = await _checkout_while_restricted(
        app, monkeypatch, _AllowSet("someone-else"), user_id="ext-gate-1"
    )
    assert resp.status_code == 503
    assert resp.json() == {"detail": billing_module.NOT_CONFIGURED_DETAIL}
    fake_stripe.checkout.Session.create.assert_not_called()
    fake_stripe.Customer.create.assert_not_called()


@pytest.mark.asyncio
async def test_a_restricted_checkout_is_refused_when_redis_is_unavailable(app, monkeypatch):
    resp, fake_stripe = await _checkout_while_restricted(
        app, monkeypatch, None, user_id="ext-gate-2"
    )
    assert resp.status_code == 503
    fake_stripe.checkout.Session.create.assert_not_called()


@pytest.mark.asyncio
async def test_a_restricted_checkout_goes_ahead_for_an_account_in_the_allow_set(app, monkeypatch):
    resp, fake_stripe = await _checkout_while_restricted(
        app, monkeypatch, _AllowSet("ext-gate-3"), user_id="ext-gate-3"
    )
    assert resp.status_code == 200
    assert resp.json()["checkout_url"] == "https://checkout.stripe.com/session/gate"
    fake_stripe.checkout.Session.create.assert_called_once()


@pytest.mark.asyncio
async def test_checkout_returns_404_when_user_row_missing(app, monkeypatch):
    configure_billing(monkeypatch)
    session = FakeAsyncSession(lookup_result=None)

    with (
        patch_sessionmaker(session),
        patch("api.routes.billing._stripe_client", return_value=MagicMock()),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post("/api/v1/billing/checkout", headers=auth_header())

    assert resp.status_code == 404


# ── GET /billing/checkout/complete ───────────────────────────────────────────────


@pytest.mark.asyncio
async def test_checkout_complete_issues_fresh_jwt_with_current_tier(app, monkeypatch):
    configure_billing(monkeypatch)
    # Simulates the webhook having already landed and flipped tier to "pro"
    # before the browser redirect reaches this route.
    user_row = User(
        external_id="ext-3", email="upgraded@example.com", tier="pro", stripe_customer_id="cus_1"
    )
    session = FakeAsyncSession(lookup_result=user_row)

    fake_stripe = MagicMock()
    fake_stripe.checkout.Session.retrieve.return_value = MagicMock(
        payment_status="paid", customer="cus_1"
    )

    with (
        patch_sessionmaker(session),
        patch("api.routes.billing._stripe_client", return_value=fake_stripe),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get(
                "/api/v1/billing/checkout/complete", params={"session_id": "cs_test_1"}
            )

    assert resp.status_code == 200
    body = resp.json()
    assert body["tier"] == "pro"
    decoded = jwt.decode(body["access_token"], cfg.jwt_secret, algorithms=[cfg.jwt_algorithm])
    assert decoded["sub"] == "ext-3"
    assert decoded["tier"] == "pro"


@pytest.mark.asyncio
async def test_checkout_complete_rejects_unpaid_session(app, monkeypatch):
    configure_billing(monkeypatch)
    fake_stripe = MagicMock()
    fake_stripe.checkout.Session.retrieve.return_value = MagicMock(
        payment_status="unpaid", customer="cus_1"
    )

    with (
        patch_sessionmaker(FakeAsyncSession()),
        patch("api.routes.billing._stripe_client", return_value=fake_stripe),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get(
                "/api/v1/billing/checkout/complete", params={"session_id": "cs_test_2"}
            )

    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_checkout_complete_returns_404_for_unknown_customer(app, monkeypatch):
    configure_billing(monkeypatch)
    fake_stripe = MagicMock()
    fake_stripe.checkout.Session.retrieve.return_value = MagicMock(
        payment_status="paid", customer="cus_unknown"
    )

    with (
        patch_sessionmaker(FakeAsyncSession(lookup_result=None)),
        patch("api.routes.billing._stripe_client", return_value=fake_stripe),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get(
                "/api/v1/billing/checkout/complete", params={"session_id": "cs_test_3"}
            )

    assert resp.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_id",
    ["cs_", "cs_...", "cs_test_", "xyz", "cs_prod_abc", "cs_test_a b", "cs_test_" + "a" * 251],
)
async def test_checkout_complete_refuses_a_malformed_session_id_without_asking_stripe(
    app, monkeypatch, bad_id
):
    """Sentry PYVAR-18: a crawler followed the REST guide's `session_id=cs_...` example, Stripe said "No such
    checkout.session: cs_" and the uncaught error was a 500. A malformed id is now a 400 and Stripe is not called.
    """
    configure_billing(monkeypatch)
    fake_stripe = MagicMock()

    with (
        patch_sessionmaker(FakeAsyncSession()),
        patch("api.routes.billing._stripe_client", return_value=fake_stripe),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get(
                "/api/v1/billing/checkout/complete", params={"session_id": bad_id}
            )

    assert resp.status_code == 400
    fake_stripe.checkout.Session.retrieve.assert_not_called()


@pytest.mark.asyncio
async def test_checkout_complete_malformed_id_is_a_400_even_when_billing_is_not_configured(
    app, monkeypatch
):
    """A 400 is never a 5xx: it must not depend on Stripe being configured (prod ran without keys for weeks)."""
    monkeypatch.setattr(billing_module.cfg, "stripe_secret_key", "")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/api/v1/billing/checkout/complete", params={"session_id": "cs_"})
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_checkout_complete_returns_404_when_stripe_does_not_know_the_session(
    app, monkeypatch, caplog
):
    configure_billing(monkeypatch)
    unknown = "cs_test_" + "a" * 40

    with (
        patch_sessionmaker(FakeAsyncSession()),
        patch_stripe_client(),
        patch.object(
            stripe_sdk.checkout.Session,
            "retrieve",
            side_effect=stripe_sdk.error.InvalidRequestError(
                f"No such checkout.session: {unknown}", "id"
            ),
        ),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get(
                "/api/v1/billing/checkout/complete", params={"session_id": unknown}
            )

    assert resp.status_code == 404
    assert resp.json() == {"detail": "Checkout session not found."}
    # the id is a credential: the response does not echo it and the app does not log it (the test client's own
    # httpx logger prints the URL, so only the app's records are read)
    app_logs = " ".join(r.getMessage() for r in caplog.records if r.name == "api.routes.billing")
    assert "stripe_checkout_session_not_found" in app_logs
    assert unknown not in resp.text and unknown not in app_logs


@pytest.mark.asyncio
async def test_checkout_complete_other_stripe_failures_stay_server_errors(app, monkeypatch):
    """Only "Stripe does not know this id" is the caller's mistake: a bad key or an outage is ours and must still be
    reported, so it is not turned into a 4xx."""
    configure_billing(monkeypatch)

    with (
        patch_sessionmaker(FakeAsyncSession()),
        patch_stripe_client(),
        patch.object(
            stripe_sdk.checkout.Session,
            "retrieve",
            side_effect=stripe_sdk.error.AuthenticationError("Invalid API Key provided"),
        ),
    ):
        async with AsyncClient(
            transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
        ) as client:
            resp = await client.get(
                "/api/v1/billing/checkout/complete", params={"session_id": "cs_test_" + "a" * 40}
            )

    assert resp.status_code == 500


# ── POST /billing/webhook ─────────────────────────────────────────────────────────


class _FakeStripeObject:
    """Minimal stand-in for a real stripe.StripeObject's attribute-proxy
    behaviour: supports `.customer`-style attribute access to its data, like
    the real SDK, but deliberately has no `.get()` — that mismatch is
    exactly what caused a real production bug (Sentry
    afa9f2520c744907afa5d069149bfcbb): `event_object.get("customer")` in
    api/routes/billing.py worked fine against this fixture when it used to
    be a plain dict, but raised AttributeError against every real
    `stripe.Webhook.construct_event()` response, since a real StripeObject
    isn't dict-like. Using this class instead of a dict here means these
    tests would have caught that.
    """

    def __init__(self, data: dict):
        self._data = data

    def __getattr__(self, name: str):
        try:
            return self._data[name]
        except KeyError:
            raise AttributeError(name) from None


def _event(event_type: str, customer: str = "cus_1", event_id: str = "evt_test_1") -> dict:
    return {
        "id": event_id,
        "type": event_type,
        "data": {"object": _FakeStripeObject({"customer": customer})},
    }


@pytest.mark.asyncio
async def test_webhook_rejects_invalid_signature(app, monkeypatch):
    configure_billing(monkeypatch)
    monkeypatch.setattr(billing_module.cfg, "stripe_webhook_secret", "whsec_test")

    with (
        patch_stripe_client(),
        patch.object(
            stripe_sdk.Webhook,
            "construct_event",
            side_effect=stripe_sdk.error.SignatureVerificationError("bad signature", "sig_header"),
        ),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/billing/webhook",
                content=b"{}",
                headers={"stripe-signature": "bad"},
            )

    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_webhook_checkout_completed_flips_tier_to_pro(app, monkeypatch):
    configure_billing(monkeypatch)
    monkeypatch.setattr(billing_module.cfg, "stripe_webhook_secret", "whsec_test")
    user_row = User(
        external_id="ext-4", email="webhook@example.com", tier="free", stripe_customer_id="cus_1"
    )
    session = FakeAsyncSession(lookup_result=user_row)

    with (
        patch_sessionmaker(session),
        patch_stripe_client(),
        patch.object(
            stripe_sdk.Webhook,
            "construct_event",
            return_value=_event("checkout.session.completed"),
        ),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/billing/webhook",
                content=b"{}",
                headers={"stripe-signature": "valid"},
            )

    assert resp.status_code == 200
    assert user_row.tier == "pro"
    assert session.committed is True


async def _post_event(app, session, event, **extra_patches):
    """Deliver one Stripe event to the webhook with the DB faked; returns the response."""
    with (
        patch_sessionmaker(session),
        patch_stripe_client(),
        patch.object(stripe_sdk.Webhook, "construct_event", return_value=event),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            return await client.post(
                "/api/v1/billing/webhook", content=b"{}", headers={"stripe-signature": "valid"}
            )


@pytest.mark.asyncio
async def test_webhook_subscription_deleted_flips_pro_to_free(app, monkeypatch):
    """The end of the Stripe subscription (a cancellation reaching the end of its period, or Stripe giving up
    after its payment retries) is the only thing that moves a Pro account to Free."""
    configure_billing(monkeypatch)
    monkeypatch.setattr(billing_module.cfg, "stripe_webhook_secret", "whsec_test")
    user_row = User(
        external_id="ext-5", email="lapsed@example.com", tier="pro", stripe_customer_id="cus_1"
    )
    session = FakeAsyncSession(lookup_result=user_row)

    resp = await _post_event(
        app, session, _event("customer.subscription.deleted", event_id="evt_end")
    )

    assert resp.status_code == 200
    assert user_row.tier == "free"
    assert user_row.tier_downgrade_reason == "subscription_cancelled"
    (event,) = session.added
    assert (event.event_type, event.old_tier, event.new_tier) == (
        "downgraded_subscription_cancelled",
        "pro",
        "free",
    )
    assert event.stripe_event_id == "evt_end" and session.committed is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "event_type",
    ["invoice.payment_failed", "invoice.paid", "invoice.payment_succeeded", "customer.updated"],
)
async def test_webhook_other_events_never_change_a_pro_account(app, monkeypatch, event_type):
    """A failed payment is not the end of a subscription: Stripe sends invoice.payment_failed on every failed
    attempt and retries on its own schedule, so Pro stays until customer.subscription.deleted. A paid invoice
    restores nothing because nothing was taken away."""
    configure_billing(monkeypatch)
    monkeypatch.setattr(billing_module.cfg, "stripe_webhook_secret", "whsec_test")
    user_row = User(
        external_id="ext-5b", email="late@example.com", tier="pro", stripe_customer_id="cus_1"
    )
    session = FakeAsyncSession(lookup_result=user_row)

    resp = await _post_event(app, session, _event(event_type))

    assert resp.status_code == 200
    assert user_row.tier == "pro" and user_row.tier_downgrade_reason is None
    assert session.added == [] and session.committed is False


@pytest.mark.asyncio
@pytest.mark.parametrize("tier", ["free", "education", "enterprise", "internal"])
async def test_webhook_subscription_deleted_for_a_non_pro_account_changes_nothing(
    app, monkeypatch, tier
):
    configure_billing(monkeypatch)
    monkeypatch.setattr(billing_module.cfg, "stripe_webhook_secret", "whsec_test")
    user_row = User(
        external_id="ext-5c", email="stray@example.com", tier=tier, stripe_customer_id="cus_1"
    )
    session = FakeAsyncSession(lookup_result=user_row)

    resp = await _post_event(app, session, _event("customer.subscription.deleted"))

    assert resp.status_code == 200
    assert user_row.tier == tier
    assert session.added == [] and session.committed is False


@pytest.mark.asyncio
@pytest.mark.parametrize("tier", ["pro", "enterprise", "internal"])
async def test_webhook_checkout_completed_changes_only_a_free_or_education_account(
    app, monkeypatch, tier
):
    """A paid checkout never turns a custom plan into Pro, and a second checkout on an account that is already
    Pro changes nothing (an operator refunds the second charge)."""
    configure_billing(monkeypatch)
    monkeypatch.setattr(billing_module.cfg, "stripe_webhook_secret", "whsec_test")
    user_row = User(
        external_id="ext-5d", email="paid@example.com", tier=tier, stripe_customer_id="cus_1"
    )
    session = FakeAsyncSession(lookup_result=user_row)

    resp = await _post_event(app, session, _event("checkout.session.completed"))

    assert resp.status_code == 200
    assert user_row.tier == tier
    assert session.added == [] and session.committed is False


@pytest.mark.asyncio
async def test_webhook_checkout_completed_on_an_education_account_replaces_the_grant(
    app, monkeypatch
):
    from datetime import datetime, timedelta, timezone

    configure_billing(monkeypatch)
    monkeypatch.setattr(billing_module.cfg, "stripe_webhook_secret", "whsec_test")
    user_row = User(
        external_id="ext-5e",
        email="student@example.com",
        tier="education",
        tier_expires_at=datetime.now(timezone.utc) + timedelta(days=30),
        stripe_customer_id="cus_1",
    )
    session = FakeAsyncSession(lookup_result=user_row)

    resp = await _post_event(app, session, _event("checkout.session.completed"))

    assert resp.status_code == 200
    assert user_row.tier == "pro" and user_row.tier_expires_at is None
    (event,) = session.added
    assert (event.old_tier, event.new_tier) == ("education", "pro")


@pytest.mark.asyncio
async def test_webhook_ignores_unhandled_event_type(app, monkeypatch):
    """An event type this app does not act on is acknowledged and nothing touches the DB."""
    configure_billing(monkeypatch)
    monkeypatch.setattr(billing_module.cfg, "stripe_webhook_secret", "whsec_test")
    session = FakeAsyncSession(lookup_result=User(external_id="ext-6", tier="free"))

    with (
        patch_sessionmaker(session),
        patch_stripe_client(),
        patch.object(
            stripe_sdk.Webhook, "construct_event", return_value=_event("customer.updated")
        ),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/billing/webhook",
                content=b"{}",
                headers={"stripe-signature": "valid"},
            )

    assert resp.status_code == 200
    assert session.committed is False  # never touched the DB


@pytest.mark.asyncio
async def test_webhook_unknown_customer_does_not_raise(app, monkeypatch):
    configure_billing(monkeypatch)
    monkeypatch.setattr(billing_module.cfg, "stripe_webhook_secret", "whsec_test")
    session = FakeAsyncSession(lookup_result=None)  # no matching user row

    with (
        patch_sessionmaker(session),
        patch_stripe_client(),
        patch.object(
            stripe_sdk.Webhook,
            "construct_event",
            return_value=_event("checkout.session.completed", customer="cus_ghost"),
        ),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/billing/webhook",
                content=b"{}",
                headers={"stripe-signature": "valid"},
            )

    assert resp.status_code == 200  # Stripe still gets a 2xx
    assert session.committed is False


# ── Item 5 §8 follow-on: audit trail, idempotency, notifications ────


@pytest.mark.asyncio
async def test_webhook_duplicate_event_is_ignored(app, monkeypatch):
    """Stripe's at-least-once redelivery guarantee must not double-process a
    tier change — a redelivered event is 200'd but never re-applied."""
    configure_billing(monkeypatch)
    monkeypatch.setattr(billing_module.cfg, "stripe_webhook_secret", "whsec_test")
    user_row = User(
        external_id="ext-7", email="dup@example.com", tier="free", stripe_customer_id="cus_1"
    )
    session = FakeAsyncSession(
        lookup_result=user_row,
        duplicate_result=BillingEvent(
            user_id="ext-7", event_type=EVENT_UPGRADED, old_tier="free", new_tier="pro"
        ),
    )

    with (
        patch_sessionmaker(session),
        patch_stripe_client(),
        patch.object(
            stripe_sdk.Webhook,
            "construct_event",
            return_value=_event("checkout.session.completed", event_id="evt_dup_1"),
        ),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/billing/webhook",
                content=b"{}",
                headers={"stripe-signature": "valid"},
            )

    assert resp.status_code == 200
    assert user_row.tier == "free"  # never touched
    assert session.committed is False


@pytest.mark.asyncio
async def test_webhook_checkout_completed_writes_audit_event_and_notifies(app, monkeypatch):
    configure_billing(monkeypatch)
    monkeypatch.setattr(billing_module.cfg, "stripe_webhook_secret", "whsec_test")
    user_row = User(
        external_id="ext-8", email="upgraded@example.com", tier="free", stripe_customer_id="cus_1"
    )
    session = FakeAsyncSession(lookup_result=user_row)

    with (
        patch_sessionmaker(session),
        patch_stripe_client(),
        patch.object(
            stripe_sdk.Webhook,
            "construct_event",
            return_value=_event("checkout.session.completed", event_id="evt_upgrade_1"),
        ),
        patch("api.routes.billing.send_tier_change_email") as mock_send,
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/billing/webhook",
                content=b"{}",
                headers={"stripe-signature": "valid"},
            )

    assert resp.status_code == 200
    assert len(session.added) == 1
    event = session.added[0]
    assert event.event_type == EVENT_UPGRADED
    assert event.old_tier == "free"
    assert event.new_tier == "pro"
    assert event.stripe_event_id == "evt_upgrade_1"
    mock_send.assert_called_once_with("upgraded@example.com", EVENT_UPGRADED, account_id="ext-8")


# ── _resolve_stripe_secrets ──────────────────────────────────────────────────
# infra/341: Stripe secrets no longer arrive via ECS's native `secrets={}`
# injection (that mechanism has no "optional" mode and made the ENTIRE
# container's task launch -- not just billing -- hostage to how long IAM
# takes to propagate a new Stripe secret grant; see api_stack.py's comment
# above stripe_secret_key's construction). Instead the app fetches them
# itself, but ONLY when actually running in a real ECS task -- same boundary
# tests/test_observability.py's _resolve_sentry_dsn coverage checks.


def test_resolve_stripe_secrets_noop_when_already_configured(monkeypatch):
    """Local dev / anything injecting these via .env must never touch boto3.

    Outside ECS the gate is closed whatever is configured. The gate is pinned here rather than
    inherited: CodeBuild exports ECS_CONTAINER_METADATA_URI_V4, and with the gate open one
    configured key leaves the other two missing, so boto3 is (rightly) called. The in-ECS case
    where all three are configured has its own test, below.
    """
    monkeypatch.setattr(billing_module.cfg, "ecs_container_metadata_uri_v4", None)
    monkeypatch.setattr(billing_module.cfg, "stripe_secret_key", "sk_test_from_env")
    with patch("boto3.client") as mock_boto_client:
        billing_module._resolve_stripe_secrets()

    assert billing_module.cfg.stripe_secret_key == "sk_test_from_env"
    mock_boto_client.assert_not_called()


def test_resolve_stripe_secrets_no_fetch_outside_ecs(monkeypatch):
    """Rule 3 (CLAUDE.md/tests): never touch real AWS services in tests --
    the gate is real ECS presence (ecs_container_metadata_uri_v4), not an
    app_env string match."""
    monkeypatch.setattr(billing_module.cfg, "stripe_secret_key", None)
    monkeypatch.setattr(billing_module.cfg, "ecs_container_metadata_uri_v4", None)
    with patch("boto3.client") as mock_boto_client:
        billing_module._resolve_stripe_secrets()

    assert billing_module.cfg.stripe_secret_key is None
    mock_boto_client.assert_not_called()


def test_resolve_stripe_secrets_fetches_from_secrets_manager_in_ecs(monkeypatch):
    """In a real ECS task with none of the three configured, fetches all
    three from pyvar/{app_env}/stripe-*."""
    monkeypatch.setattr(billing_module.cfg, "stripe_secret_key", None)
    monkeypatch.setattr(billing_module.cfg, "stripe_webhook_secret", None)
    monkeypatch.setattr(billing_module.cfg, "stripe_price_id_pro", None)
    monkeypatch.setattr(
        billing_module.cfg, "ecs_container_metadata_uri_v4", "http://169.254.170.2/v4/abc"
    )
    monkeypatch.setattr(billing_module.cfg, "app_env", "prod")

    mock_client = MagicMock()
    mock_client.get_secret_value.side_effect = [
        {"SecretString": "sk_live_abc"},
        {"SecretString": "whsec_abc"},
        {"SecretString": "price_abc"},
    ]
    with patch("boto3.client", return_value=mock_client) as mock_boto_client:
        billing_module._resolve_stripe_secrets()

    mock_boto_client.assert_called_once_with("secretsmanager")
    assert billing_module.cfg.stripe_secret_key == "sk_live_abc"
    assert billing_module.cfg.stripe_webhook_secret == "whsec_abc"
    assert billing_module.cfg.stripe_price_id_pro == "price_abc"
    mock_client.get_secret_value.assert_any_call(SecretId="pyvar/prod/stripe-secret-key")
    mock_client.get_secret_value.assert_any_call(SecretId="pyvar/prod/stripe-webhook-secret")
    mock_client.get_secret_value.assert_any_call(SecretId="pyvar/prod/stripe-price-id-pro")


def test_resolve_stripe_secrets_degrades_on_secrets_manager_failure(monkeypatch):
    """The whole point of moving this fetch out of ECS's native `secrets={}`:
    a Secrets Manager failure (propagation delay, deleted secret, IAM policy
    change) must degrade to "billing unconfigured", not raise and block API
    startup -- every billing route already 503s via
    _require_billing_configured() when these are unset."""
    monkeypatch.setattr(billing_module.cfg, "stripe_secret_key", None)
    monkeypatch.setattr(
        billing_module.cfg, "ecs_container_metadata_uri_v4", "http://169.254.170.2/v4/abc"
    )

    mock_client = MagicMock()
    mock_client.get_secret_value.side_effect = Exception("AccessDeniedException")
    with patch("boto3.client", return_value=mock_client):
        billing_module._resolve_stripe_secrets()  # must not raise

    assert billing_module.cfg.stripe_secret_key is None


def test_resolve_stripe_secrets_partial_failure_keeps_the_others(monkeypatch):
    """The incident this test guards against: a failure fetching ONE secret
    (here, stripe-price-id-pro, the third and last call) must not discard
    the other two that already succeeded. Each secret is fetched in its own
    try/except -- a transient failure on one is isolated, not fatal to the
    whole resolution."""
    monkeypatch.setattr(billing_module.cfg, "stripe_secret_key", None)
    monkeypatch.setattr(billing_module.cfg, "stripe_webhook_secret", None)
    monkeypatch.setattr(billing_module.cfg, "stripe_price_id_pro", None)
    monkeypatch.setattr(
        billing_module.cfg, "ecs_container_metadata_uri_v4", "http://169.254.170.2/v4/abc"
    )
    monkeypatch.setattr(billing_module.cfg, "app_env", "prod")

    mock_client = MagicMock()
    mock_client.get_secret_value.side_effect = [
        {"SecretString": "sk_live_abc"},
        {"SecretString": "whsec_abc"},
        Exception("ThrottlingException"),
    ]
    with patch("boto3.client", return_value=mock_client):
        billing_module._resolve_stripe_secrets()  # must not raise

    assert billing_module.cfg.stripe_secret_key == "sk_live_abc"
    assert billing_module.cfg.stripe_webhook_secret == "whsec_abc"
    assert billing_module.cfg.stripe_price_id_pro is None


def test_resolve_stripe_secrets_retry_fetches_only_what_is_still_missing(monkeypatch):
    """The state the previous test leaves behind (key and webhook secret set, price id missing)
    must be recoverable. The resolver used to return as soon as stripe_secret_key was set, so a
    task that lost only the last of its three fetches kept answering "Billing is not configured"
    for the rest of its life, and the lazy retry in _require_billing_configured() was a no-op.
    It now fetches exactly the secrets that are still missing."""
    monkeypatch.setattr(billing_module.cfg, "stripe_secret_key", "sk_live_abc")
    monkeypatch.setattr(billing_module.cfg, "stripe_webhook_secret", "whsec_abc")
    monkeypatch.setattr(billing_module.cfg, "stripe_price_id_pro", None)
    monkeypatch.setattr(
        billing_module.cfg, "ecs_container_metadata_uri_v4", "http://169.254.170.2/v4/abc"
    )
    monkeypatch.setattr(billing_module.cfg, "app_env", "prod")

    mock_client = MagicMock()
    mock_client.get_secret_value.return_value = {"SecretString": "price_abc"}
    with patch("boto3.client", return_value=mock_client):
        billing_module._resolve_stripe_secrets()

    assert billing_module.cfg.stripe_price_id_pro == "price_abc"
    assert billing_module.cfg.stripe_secret_key == "sk_live_abc"
    assert billing_module.cfg.stripe_webhook_secret == "whsec_abc"
    mock_client.get_secret_value.assert_called_once_with(SecretId="pyvar/prod/stripe-price-id-pro")


def test_resolve_stripe_secrets_noop_in_ecs_when_all_three_are_configured(monkeypatch):
    """Inside a real ECS task with all three secrets already in cfg there is nothing to fetch,
    so Secrets Manager is not called (the no-op test above only covers the non-ECS case)."""
    monkeypatch.setattr(billing_module.cfg, "stripe_secret_key", "sk_live_abc")
    monkeypatch.setattr(billing_module.cfg, "stripe_webhook_secret", "whsec_abc")
    monkeypatch.setattr(billing_module.cfg, "stripe_price_id_pro", "price_abc")
    monkeypatch.setattr(
        billing_module.cfg, "ecs_container_metadata_uri_v4", "http://169.254.170.2/v4/abc"
    )
    with patch("boto3.client") as mock_boto_client:
        billing_module._resolve_stripe_secrets()

    mock_boto_client.assert_not_called()


def test_resolve_stripe_secrets_empty_secret_is_logged_and_not_stored(monkeypatch):
    """A secret created as SecretBinary comes back with no SecretString, which is not an
    exception: it used to be stored as None with no log line, leaving the secret "not
    configured" and nothing anywhere saying why. It is now left unset and a warning names it."""
    monkeypatch.setattr(billing_module.cfg, "stripe_secret_key", "sk_live_abc")
    monkeypatch.setattr(billing_module.cfg, "stripe_webhook_secret", "whsec_abc")
    monkeypatch.setattr(billing_module.cfg, "stripe_price_id_pro", None)
    monkeypatch.setattr(
        billing_module.cfg, "ecs_container_metadata_uri_v4", "http://169.254.170.2/v4/abc"
    )
    monkeypatch.setattr(billing_module.cfg, "app_env", "prod")

    mock_client = MagicMock()
    mock_client.get_secret_value.return_value = {"Name": "pyvar/prod/stripe-price-id-pro"}
    with (
        patch("boto3.client", return_value=mock_client),
        patch.object(billing_module, "logger") as mock_logger,
    ):
        billing_module._resolve_stripe_secrets()

    assert billing_module.cfg.stripe_price_id_pro is None
    mock_logger.warning.assert_called_once_with("stripe_secret_empty", secret="stripe-price-id-pro")


# ── _require_billing_configured lazy retry ───────────────────────────────────


async def test_checkout_complete_retries_secret_resolution_and_succeeds(app, monkeypatch):
    """The self-healing path: a task whose startup fetch failed must not
    stay broken forever. If cfg is unconfigured when a billing route is hit,
    _require_billing_configured() retries the fetch once inline -- and if
    that retry succeeds (the earlier failure really was transient), the
    request proceeds instead of 503ing."""
    monkeypatch.setattr(billing_module.cfg, "stripe_secret_key", None)
    monkeypatch.setattr(billing_module.cfg, "stripe_webhook_secret", None)
    monkeypatch.setattr(billing_module.cfg, "stripe_price_id_pro", None)
    monkeypatch.setattr(
        billing_module.cfg, "ecs_container_metadata_uri_v4", "http://169.254.170.2/v4/abc"
    )
    monkeypatch.setattr(billing_module.cfg, "app_env", "prod")

    mock_secrets_client = MagicMock()
    mock_secrets_client.get_secret_value.side_effect = [
        {"SecretString": "sk_live_abc"},
        {"SecretString": "whsec_abc"},
        {"SecretString": "price_abc"},
    ]

    user_row = User(
        external_id="ext-20", email="retry@example.com", tier="pro", stripe_customer_id="cus_1"
    )
    session = FakeAsyncSession(lookup_result=user_row)

    fake_stripe = MagicMock()
    fake_stripe.checkout.Session.retrieve.return_value = MagicMock(
        payment_status="paid", customer="cus_1"
    )

    with (
        patch("boto3.client", return_value=mock_secrets_client),
        patch_sessionmaker(session),
        patch("api.routes.billing._stripe_client", return_value=fake_stripe),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/api/v1/billing/checkout/complete?session_id=cs_test_1")

    assert resp.status_code == 200
    assert billing_module.cfg.stripe_secret_key == "sk_live_abc"
    assert billing_module.cfg.stripe_price_id_pro == "price_abc"


async def test_checkout_complete_recovers_when_only_the_price_id_was_missing(app, monkeypatch):
    """GET /checkout/complete is the call the browser makes right after Stripe redirects back. A
    task that fetched the key and the webhook secret at startup but missed the price id used to
    503 it ("Billing is not configured on this deployment.") on every later request, because the
    inline retry returned early once the key was set. The retry now fetches the missing one."""
    monkeypatch.setattr(billing_module.cfg, "stripe_secret_key", "sk_live_abc")
    monkeypatch.setattr(billing_module.cfg, "stripe_webhook_secret", "whsec_abc")
    monkeypatch.setattr(billing_module.cfg, "stripe_price_id_pro", None)
    monkeypatch.setattr(
        billing_module.cfg, "ecs_container_metadata_uri_v4", "http://169.254.170.2/v4/abc"
    )
    monkeypatch.setattr(billing_module.cfg, "app_env", "prod")

    mock_secrets_client = MagicMock()
    mock_secrets_client.get_secret_value.side_effect = [{"SecretString": "price_abc"}]

    user_row = User(
        external_id="ext-21", email="partial@example.com", tier="pro", stripe_customer_id="cus_2"
    )
    session = FakeAsyncSession(lookup_result=user_row)

    fake_stripe = MagicMock()
    fake_stripe.checkout.Session.retrieve.return_value = MagicMock(
        payment_status="paid", customer="cus_2"
    )

    with (
        patch("boto3.client", return_value=mock_secrets_client),
        patch_sessionmaker(session),
        patch("api.routes.billing._stripe_client", return_value=fake_stripe),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/api/v1/billing/checkout/complete?session_id=cs_test_2")

    assert resp.status_code == 200
    assert billing_module.cfg.stripe_price_id_pro == "price_abc"


async def test_checkout_complete_returns_503_when_retry_also_fails(app, monkeypatch):
    """If the retry fails too (genuinely unconfigured, not just transient),
    the route still degrades to 503 rather than raising unhandled."""
    monkeypatch.setattr(billing_module.cfg, "stripe_secret_key", None)
    monkeypatch.setattr(billing_module.cfg, "stripe_webhook_secret", None)
    monkeypatch.setattr(billing_module.cfg, "stripe_price_id_pro", None)
    monkeypatch.setattr(billing_module.cfg, "ecs_container_metadata_uri_v4", None)

    async with AsyncClient(
        transport=ASGITransport(app=create_app()), base_url="http://test"
    ) as client:
        resp = await client.get("/api/v1/billing/checkout/complete?session_id=cs_test_1")

    assert resp.status_code == 503


# ── checkout guards (docs/plan-pro-tier-stripe.md) ────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("tier", ["pro", "enterprise", "internal"])
async def test_checkout_is_refused_for_an_account_that_cannot_be_upgraded(app, monkeypatch, tier):
    """A second subscription on a Pro account would be charged twice, and an enterprise or internal account is a
    custom plan: both get a 409 and no Stripe call is made."""
    configure_billing(monkeypatch)
    user_row = User(external_id="ext-g1", email="g@example.com", tier=tier)
    session = FakeAsyncSession(lookup_result=user_row)
    fake_stripe = MagicMock()

    with (
        patch_sessionmaker(session),
        patch("api.routes.billing._stripe_client", return_value=fake_stripe),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/billing/checkout", headers=auth_header(user_id="ext-g1", tier=tier)
            )

    assert resp.status_code == 409
    fake_stripe.Customer.create.assert_not_called()
    fake_stripe.checkout.Session.create.assert_not_called()
    assert ("Manage billing" in resp.json()["detail"]) == (tier == "pro")


@pytest.mark.asyncio
async def test_checkout_is_open_to_an_education_account(app, monkeypatch):
    configure_billing(monkeypatch)
    user_row = User(external_id="ext-g2", email="s@example.com", tier="education")
    session = FakeAsyncSession(lookup_result=user_row)
    fake_stripe = MagicMock()
    fake_stripe.Customer.create.return_value = MagicMock(id="cus_edu")
    fake_stripe.checkout.Session.create.return_value = MagicMock(url="https://checkout.example/x")

    with (
        patch_sessionmaker(session),
        patch("api.routes.billing._stripe_client", return_value=fake_stripe),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/billing/checkout", headers=auth_header(user_id="ext-g2", tier="education")
            )

    assert resp.status_code == 200


# ── POST /billing/portal ─────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_portal_requires_auth(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/api/v1/billing/portal")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_portal_opens_the_stripe_portal_for_the_callers_customer(app, monkeypatch):
    configure_billing(monkeypatch)
    user_row = User(
        external_id="ext-p1", email="p@example.com", tier="pro", stripe_customer_id="cus_p1"
    )
    session = FakeAsyncSession(lookup_result=user_row)
    fake_stripe = MagicMock()
    fake_stripe.billing_portal.Session.create.return_value = MagicMock(
        url="https://billing.stripe.com/p/session/abc"
    )

    with (
        patch_sessionmaker(session),
        patch("api.routes.billing._stripe_client", return_value=fake_stripe),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/billing/portal", headers=auth_header(user_id="ext-p1", tier="pro")
            )

    assert resp.status_code == 200
    assert resp.json() == {"portal_url": "https://billing.stripe.com/p/session/abc"}
    kwargs = fake_stripe.billing_portal.Session.create.call_args.kwargs
    assert kwargs["customer"] == "cus_p1"
    assert kwargs["return_url"].endswith("/dashboard.html")
    assert session.committed is False


@pytest.mark.asyncio
async def test_portal_is_a_409_for_an_account_that_never_subscribed(app, monkeypatch):
    configure_billing(monkeypatch)
    session = FakeAsyncSession(lookup_result=User(external_id="ext-p2", tier="free"))
    fake_stripe = MagicMock()

    with (
        patch_sessionmaker(session),
        patch("api.routes.billing._stripe_client", return_value=fake_stripe),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/billing/portal", headers=auth_header(user_id="ext-p2")
            )

    assert resp.status_code == 409
    fake_stripe.billing_portal.Session.create.assert_not_called()


@pytest.mark.asyncio
async def test_portal_is_a_404_when_the_user_row_is_missing(app, monkeypatch):
    configure_billing(monkeypatch)
    session = FakeAsyncSession(lookup_result=None)

    with (
        patch_sessionmaker(session),
        patch("api.routes.billing._stripe_client", return_value=MagicMock()),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/billing/portal", headers=auth_header(user_id="ext-p3")
            )

    assert resp.status_code == 404


# ── "Billing is not configured" is an answer, not an error ─────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "method,path",
    [
        ("POST", "/api/v1/billing/checkout"),
        ("POST", "/api/v1/billing/portal"),
        ("GET", "/api/v1/billing/checkout/complete?session_id=cs_test_1"),
        ("POST", "/api/v1/billing/webhook"),
    ],
)
async def test_every_billing_route_answers_503_when_billing_is_not_configured(
    app, monkeypatch, method, path
):
    monkeypatch.setattr(billing_module.cfg, "stripe_secret_key", None)
    monkeypatch.setattr(billing_module.cfg, "stripe_price_id_pro", None)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.request(method, path, headers=auth_header(), content=b"{}")

    assert resp.status_code == 503
    assert resp.json() == {"detail": billing_module.NOT_CONFIGURED_DETAIL}
