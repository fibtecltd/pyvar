"""api/billing_unlink.py — forget the sandbox's Stripe customers before Stripe goes live on a deployment.

Why: `users.stripe_customer_id` is written the first time an account starts a Pro checkout and reused ever after
(api/routes/billing.py). A customer made with a test key does not exist for a live key, so after go-live every account
that once tried the sandbox checkout would get an error from Stripe when it presses Upgrade or Manage billing. This
module sets those ids to NULL; the next checkout then makes a live customer. It is the step between "cancel the sandbox
subscriptions" and "load the live secrets" in docs/plan-pro-tier-stripe.md section 11, run once by the owner with
scripts/billing_clear_test_customers.py.

The danger is running it LATER: an account whose live customer is forgotten keeps Pro after it cancels, because the
webhook finds the account by that id. A customer id does not say which mode it belongs to (both look like cus_...), so
the guards are about the deployment and all of them must pass before anything is written:

- `key_not_test`: the Stripe key must be a test key (sk_test_ or rk_test_). Inside an ECS task it is read from Secrets
  Manager again and not taken from settings, because a running task keeps the key it fetched at start and would go on
  saying "test" after the live key was stored. A key that is missing or cannot be read counts as "not test".
- `checkout_open`: on prod the checkout gate must be on and its allow list empty (api/billing_gate.py), so no account can
  make a new customer meanwhile. The go-live release removes the gate, so from then on prod refuses for good, whatever
  the key says. An environment that never had the gate (dev) is not asked for it.
- `pro_linked`: no Pro account may still be linked. It would stay Pro for nothing: cancel its sandbox subscription first,
  and Stripe's own event takes it back to Free.
- the caller names how many accounts it expects to change; another number changes nothing.

It never calls Stripe, never deletes a row, changes no tier and leaves billing_events alone. Counts only are answered and
logged: no customer id, account id or address.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

import structlog
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from api import billing_gate
from config import get_settings
from observability.redact import aws_error_code
from storage.models import User

logger = structlog.get_logger()
cfg = get_settings()

TEST_KEY_PREFIXES = ("sk_test_", "rk_test_")
PROD_ENVS = ("prod", "production")

KEY_NOT_TEST = "key_not_test"
CHECKOUT_OPEN = "checkout_open"
PRO_LINKED = "pro_linked"

# What the operator reads for each code (the route's 409 and the script print these).
REASONS = {
    KEY_NOT_TEST: "the Stripe key of this deployment is not a test key, or could not be read",
    CHECKOUT_OPEN: "checkout is open: the gate must be on and its allow list empty (billing_checkout_allow.py clear)",
    PRO_LINKED: "a Pro account is still linked: cancel its sandbox subscription in Stripe first",
}


@dataclass(frozen=True)
class UnlinkResult:
    """Counts only. `linked` is by tier, as found when the call began."""

    linked: dict[str, int]
    blocked_by: list[str]
    cleared: int
    applied: bool


class UnlinkRefused(Exception):
    """Nothing was changed; the message says why, without an identifier."""


def _read_stripe_key() -> str | None:
    """The key this deployment would use now: from settings on a laptop or in a test, else read again (see above)."""
    if not cfg.ecs_container_metadata_uri_v4:
        return cfg.stripe_secret_key
    import boto3

    try:
        secret = boto3.client("secretsmanager").get_secret_value(
            SecretId=f"pyvar/{cfg.app_env}/stripe-secret-key"
        )
    except Exception as exc:  # noqa: BLE001 — "cannot tell" is a refusal, not a 500
        logger.warning(
            "billing_unlink_key_unreadable",
            error=type(exc).__name__,
            error_code=aws_error_code(exc),
        )
        return None
    value = secret.get("SecretString")
    return str(value) if value else None


async def _key_is_test() -> bool:
    key = await asyncio.to_thread(_read_stripe_key)
    return bool(key) and str(key).startswith(TEST_KEY_PREFIXES)


async def _checkout_is_closed() -> bool:
    """Nobody can start a checkout here: the gate is on and its list is empty. Off prod, no gate is fine."""
    if not cfg.stripe_checkout_restricted:
        return cfg.app_env not in PROD_ENVS
    try:
        return not await billing_gate.allow_list_members()
    except billing_gate.AllowListUnavailable:
        return False


async def _linked_by_tier(session: AsyncSession) -> dict[str, int]:
    rows = await session.execute(
        select(User.tier, func.count())
        .where(User.stripe_customer_id.is_not(None))
        .group_by(User.tier)
        .order_by(User.tier)
    )
    return {str(tier): int(count) for tier, count in rows.all()}


async def unlink_test_customers(
    session: AsyncSession, *, apply: bool = False, expected: int | None = None
) -> UnlinkResult:
    """Count the accounts with a Stripe customer id or, with `apply`, set those ids to NULL in one transaction.

    Args:
        session: An open database session; committed here when something is changed.
        apply: Do it. Otherwise only count, and say what would stop it.
        expected: With `apply`, how many accounts the operator was shown.

    Returns:
        The accounts linked by tier, what blocks the change (codes of `REASONS`) and how many were cleared.

    Raises:
        UnlinkRefused: With `apply`, a guard failed or the number is not `expected`. Nothing was changed.
    """
    blocked = []
    if not await _key_is_test():
        blocked.append(KEY_NOT_TEST)
    if not await _checkout_is_closed():
        blocked.append(CHECKOUT_OPEN)
    linked = await _linked_by_tier(session)
    if linked.get("pro"):
        blocked.append(PRO_LINKED)
    if not apply:
        return UnlinkResult(linked=linked, blocked_by=blocked, cleared=0, applied=False)
    if blocked:
        raise UnlinkRefused("; ".join(REASONS[code] for code in blocked))

    # `tier != "pro"` again in the statement itself: an account that became Pro since the count is not unlinked, and the
    # number then differs from `expected`, so the whole change is rolled back.
    changed = await session.execute(
        update(User)
        .where(User.stripe_customer_id.is_not(None), User.tier != "pro")
        .values(stripe_customer_id=None)
        .execution_options(synchronize_session=False)
    )
    cleared = int(changed.rowcount)  # type: ignore[attr-defined]
    if cleared != expected:
        await session.rollback()
        raise UnlinkRefused(
            f"{cleared} account(s) would change but {expected} were expected: run the dry run again"
        )
    await session.commit()
    logger.warning("billing_test_customers_cleared", cleared=cleared, linked=linked)
    return UnlinkResult(linked=linked, blocked_by=[], cleared=cleared, applied=True)
