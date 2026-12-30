"""
api/assistant/deps.py — what POST /api/v1/assistant/ask checks before it spends anything

Reasoning:
- Everything here is a FastAPI dependency, so a test replaces the model client, the store or the catalogue with
  `app.dependency_overrides` and the production path is otherwise the one that runs.
- Order matters and is fixed in routes.py: `require_available` (the switches, then the spend cap),
  `require_allowed` (the allowlist, while it is on), `require_anonymous_share` (anonymous visitors' part of the
  cap), `get_model_client` (a missing key) and `limit_concurrency` run BEFORE the per-caller quota, so a question refused because the service is off, over budget, closed to this
  caller, not set up or busy does not use up the visitor's quota and calls no model.
- Refusals are 503 with a JSON `detail` of {code, message, hint}. The hint is static text that is true whether or
  not the model is reachable: the menu buttons need no model, and the catalogue is on the home page. Codes:
  `assistant_disabled` (flags or kill switch), `assistant_budget` (the day's spend cap, or for an anonymous
  visitor their share of it; Retry-After is the time to 00:00 UTC), `assistant_unavailable` (the spend store or the model key cannot be reached), `assistant_busy`
  (this API task is already answering `assistant_max_concurrent` questions), `assistant_closed` (the allowlist is
  on and this caller is anonymous or not in it).
- The allowlist (`assistant_allowlist_enabled`, off by default) is for the first weeks in prod: only signed-in
  accounts in the Redis set `pyvar:assistant:allow` may ask. Reading the set FAILS CLOSED like the spend and the
  kill switch (503 `assistant_unavailable`, logged as `assistant_store_unavailable`, which the CDK alarm counts).
  It is managed with scripts/assistant_allow.py (api/assistant/allowlist.py). Because `require_allowed` resolves
  the caller, a bad bearer credential is a 401 here, before the key and the slot, instead of at the quota.
- The model client is built on first use and kept: the SDK client is thread-safe, and building it needs the
  key, which a deployment without one must not fail at start-up. The key comes from api/assistant/key.py (settings,
  else Secrets Manager with a one-minute cache), and the client is rebuilt when that value changes, so a rotation
  needs no deploy. A missing key or SDK is `assistant_unavailable`.
- Above BUDGET_HIGH_RATIO of the day's spend cap every request that reaches the spend check writes one
  `assistant_budget_high` line (ratio only, no visitor text); the CDK alarm on it (pyvar-<env>-assistant-budget-high)
  is the early word before the cap refuses.
- The catalogue is read once per process (portal/functions.json does not change while the app runs).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import AsyncIterator
from typing import Any, NoReturn

import structlog
from fastapi import Depends, HTTPException, status

from api.assistant import metrics
from api.assistant.key import resolve_key
from api.assistant.store import (
    AssistantStore,
    Gate,
    StoreUnavailable,
    get_store,
    seconds_until_utc_midnight,
)
from api.assistant.watchdog import AuditRunner, Watchdog, WatchdogConfig
from api.assistant_bank import BANK_DIR
from api.middleware.auth import TokenPayload, get_optional_user
from api.middleware.rate_limit import assistant_tier
from api.tiers import policy_for
from assistant import bank, tools
from assistant.client import AnthropicClient, ModelCallError, ModelClient
from assistant.watchdog import Rules
from config import get_settings

cfg = get_settings()
logger = structlog.get_logger()

HINT = "The buttons on each function page still work, and every function is listed on the home page (/)."
CLOSED = "Typed questions are open to a small group of accounts at the moment."
# The same refusal for an audience the owner keeps out with a quota of 0 while the allowlist is off (docs/assistant-runbook.md
# section 2): a visitor must not be told to "try again in an hour" for a door that is not open yet. The first is for
# anonymous visitors, the second for an account whose tier is closed (enterprise), and is true whoever else may ask.
CLOSED_ACCOUNT = "Typed questions are not open to this type of account yet."
SPENT = "The assistant has reached its limit for today and will be back after midnight UTC."
CLOSED_AUDIENCE = "Typed questions are open to signed-in free and Pro accounts at the moment."
MODEL_TIERS = ("haiku", "sonnet", "opus", "fable")

# The share of the day's spend cap above which `assistant_budget_high` is logged (the CDK alarm counts it).
BUDGET_HIGH_RATIO = 0.8

_client: ModelClient | None = None
# The key `_client` was built with: a changed key rebuilds the client.
_client_key: str | None = None
_catalogue: list[dict[str, Any]] | None = None
_inflight = 0
_runner: AuditRunner | None = None


def refuse(
    code: str, message: str, *, retry_after: int | None = None, tier: str = "n/a"
) -> NoReturn:
    """Raise the 503 for `code` with the static hint, and count it (`tier` is "n/a" before the caller is known)."""
    metrics.REFUSED.labels(reason=code.removeprefix("assistant_"), tier=tier).inc()
    headers = {"Retry-After": str(retry_after)} if retry_after else None
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail={"code": code, "message": message, "hint": HINT},
        headers=headers,
    )


def model_for(tier: str) -> str:
    """The configured model id for a caller tier ("anon" uses the free tier's)."""
    return {
        "enterprise": cfg.assistant_model_enterprise,
        "pro": cfg.assistant_model_pro,
    }.get(tier, cfg.assistant_model_free)


def tier_label(served: str) -> str:
    """The model family of a served model id, never the id itself: haiku, sonnet, opus, fable, other, or
    none (no model was called)."""
    if not served:
        return "none"
    lower = served.lower()
    return next((family for family in MODEL_TIERS if family in lower), "other")


def get_catalogue() -> list[dict[str, Any]]:
    """The catalogue entries (portal/functions.json), read once. Callers must not modify them."""
    global _catalogue
    if _catalogue is None:
        _catalogue = tools.load_catalogue()
    return _catalogue


def get_model_client() -> ModelClient:
    """The Anthropic client, built on first use and rebuilt when the key changes.

    Raises:
        HTTPException: 503 `assistant_unavailable` if the key or the SDK is missing.
    """
    global _client, _client_key
    key = resolve_key()
    if key is None:
        _client, _client_key = None, None
        logger.error("assistant_client_unavailable", error="MissingApiKey")
        refuse("assistant_unavailable", "The assistant is not set up on this server.")
    if _client is None or key != _client_key:
        try:
            _client = AnthropicClient(api_key=key)
        except (ModelCallError, RuntimeError) as exc:
            logger.error("assistant_client_unavailable", error=type(exc).__name__)
            refuse("assistant_unavailable", "The assistant is not set up on this server.")
        _client_key = key
    return _client


async def require_available(store: AssistantStore = Depends(get_store)) -> Gate:
    """503 unless both switches are on, the kill switch is clear and today's spend is under the cap.

    Returns:
        What the store said, for `require_anonymous_share` (read once per question).
    """
    if not (cfg.assistant_enabled and cfg.assistant_typed_enabled):
        refuse("assistant_disabled", "Typed questions are not switched on.")
    now = dt.datetime.now(dt.timezone.utc)
    try:
        gate = await store.gate(now)
    except StoreUnavailable as exc:
        logger.warning("assistant_store_unavailable", error=str(exc))
        refuse("assistant_unavailable", "The assistant cannot check its spending limit right now.")
    if gate.killed:
        refuse("assistant_disabled", "The assistant has been switched off.")
    budget = cfg.assistant_daily_budget_usd
    ratio = gate.spent_usd / budget if budget > 0 else 1.0
    metrics.BUDGET_USED_RATIO.set(ratio)
    if ratio >= BUDGET_HIGH_RATIO:
        logger.warning("assistant_budget_high", ratio=round(ratio, 2))
    if gate.spent_usd >= budget:
        refuse("assistant_budget", SPENT, retry_after=seconds_until_utc_midnight(now))
    return gate


def quota_of(user: TokenPayload | None) -> int:
    """The caller's configured quota: anonymous visitors an hourly count per address, an account a daily count by tier."""
    if user is None:
        return cfg.assistant_quota_anon_per_hour
    return policy_for(user.tier).assistant_daily


async def require_allowed(
    user: TokenPayload | None = Depends(get_optional_user),
    store: AssistantStore = Depends(get_store),
) -> None:
    """Who may ask. While `assistant_allowlist_enabled` is on: 503 `assistant_closed` unless the caller is a signed-in
    account in the operator's set, and 503 `assistant_unavailable` if the set cannot be read. Then, always: 503
    `assistant_closed` for a caller whose quota is 0, the way the owner keeps an audience out while the allowlist is off
    (enterprise at stage 4); it asks nothing of Redis and costs no quota or model call. A quota
    of 1 or more is `enforce_assistant_rate_limit`'s business, later in the chain.
    """
    tier = assistant_tier(user)
    if cfg.assistant_allowlist_enabled:
        if user is None:
            refuse("assistant_closed", CLOSED, tier=tier)
        try:
            allowed = await store.is_allowed(user.user_id)
        except StoreUnavailable as exc:
            logger.warning("assistant_store_unavailable", error=str(exc))
            refuse(
                "assistant_unavailable",
                "The assistant cannot check who may ask right now.",
                tier=tier,
            )
        if not allowed:
            refuse("assistant_closed", CLOSED, tier=tier)
    if quota_of(user) <= 0:
        refuse("assistant_closed", CLOSED_AUDIENCE if user is None else CLOSED_ACCOUNT, tier=tier)


async def require_anonymous_share(
    user: TokenPayload | None = Depends(get_optional_user),
    gate: Gate = Depends(require_available),
) -> None:
    """503 `assistant_budget`, in the cap's own words, for an anonymous visitor once anonymous use has spent its share.

    The share is `assistant_anon_budget_share` of the day's cap and counts the audits of anonymous answers too. A
    signed-in caller always passes: the rest of the cap is theirs, and only the cap itself (`require_available`) stops
    them. Like the cap it is checked before a question, so those in flight may overshoot it a little.
    """
    share = cfg.assistant_anon_budget_share * cfg.assistant_daily_budget_usd
    if user is None and gate.anon_spent_usd >= share:
        now = dt.datetime.now(dt.timezone.utc)
        refuse(
            "assistant_budget",
            SPENT,
            retry_after=seconds_until_utc_midnight(now),
            tier=assistant_tier(user),
        )


async def limit_concurrency() -> AsyncIterator[None]:
    """Hold one of `assistant_max_concurrent` slots for the life of the request, or 503 `assistant_busy`."""
    global _inflight
    if _inflight >= cfg.assistant_max_concurrent:
        refuse("assistant_busy", "The assistant is busy answering other questions.", retry_after=5)
    _inflight += 1
    metrics.INFLIGHT.set(_inflight)
    try:
        yield
    finally:
        _inflight -= 1
        metrics.INFLIGHT.set(_inflight)


def bank_namespace() -> str:
    """The committed bank's version, which namespaces every function's watchdog state ("none" without one).

    A catalogue release builds a new bank with a new version, so every function's window and pin start afresh
    instead of the long tail being pinned together (plan section 13).
    """
    manifest = bank.read_manifest(BANK_DIR) or {}
    version = str(manifest.get("bank_version", ""))
    return version if version and set(version) <= bank.SAFE_VERSION_CHARS else "none"


def watchdog_config() -> WatchdogConfig:
    """The watchdog's numbers from the settings."""
    return WatchdogConfig(
        budget_usd=cfg.assistant_audit_budget_usd_day,
        coverage_share=cfg.assistant_audit_coverage_share,
        verdict_usd=cfg.assistant_audit_verdict_usd,
        probe_share=cfg.assistant_degrade_probe_share,
        rules=Rules(
            allowance=cfg.assistant_cusum_allowance,
            threshold=cfg.assistant_cusum_threshold,
            pin_days=cfg.assistant_pin_days,
            pin_days_max=cfg.assistant_pin_days * 4,
        ),
    )


def get_watchdog(store: AssistantStore = Depends(get_store)) -> Watchdog | None:
    """The watchdog for this request, or None while `assistant_watchdog_enabled` is off.

    Built per request because it holds nothing but the Redis handle and the numbers; a test overrides it.
    """
    if not cfg.assistant_watchdog_enabled:
        return None
    return Watchdog(store.client, watchdog_config(), bank_namespace())


def get_audit_runner() -> AuditRunner:
    """The process-wide audit runner (it counts the audits running on this API task)."""
    global _runner
    if _runner is None:
        _runner = AuditRunner(cfg.assistant_audit_max_concurrent)
    return _runner
