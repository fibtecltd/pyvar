"""
api/middleware/rate_limit.py — tier-aware request-frequency throttling (#146)

Reasoning:
- slowapi has been referenced in docstrings/README/the AMI bake since P6 but
  never actually wired in (issue #146) — this is that wiring.
- Backend: Redis-backed (limits.storage.RedisStorage, which slowapi's Limiter
  wraps), pointed at the SAME ElastiCache cluster Celery/api/routes/caching.py
  already use (storage/redis_client.py::redis_url()). slowapi's default
  in-memory storage is a non-starter here: pyvar-cdk/config.py sets
  api_min_tasks=2 in every real environment, so each Fargate task would track
  limits independently and a client could get ~api_max_tasks x the intended
  quota just from load-balancer luck.
- Scope: main.py wires 9 route groups under /api/v1 (var_router + 8
  auto-generated domain routers — 386 individual endpoints total, one per
  engine function, per scripts/gen_p3.py's header comment). Decorating each of
  those 386 hand-generated functions with @limiter.limit(...) is impractical,
  and slowapi's own default_limits mechanism doesn't help either: reading
  slowapi/extension.py, a default_limits entry gets scope=None, and
  __evaluate_limits falls back to `limit_scope = lim.scope or endpoint` — so a
  naive default_limits=["10/day"] would give EACH of the 386 endpoints its own
  separate bucket (a free user could hit ~3,860 requests/day total), not the
  single account-wide quota the design calls for.
- So: this module builds a plain FastAPI dependency instead of using slowapi's
  decorator sugar, calling Limiter's public `.limiter` property (the
  underlying `limits` RateLimiter strategy) directly with a FIXED scope
  string ("compute") shared across every endpoint. That fixed scope is what
  turns 386 separate routes into one combined per-account daily bucket.
  main.py applies it via `include_router(..., dependencies=[Depends(...)])` —
  zero changes to any of the 8 generated domain files.
- enforce_compute_rate_limit declares its own `Depends(get_current_user)`.
  Every one of the 386 endpoints already takes that same dependency itself;
  FastAPI caches dependency results per request by default, so this does NOT
  cause a second JWT decode on top of the one each endpoint already pays for.
- enforce_public_rate_limit (for api/routes/public_data.py's two S3-backed
  files, status.json and demo-result.json; applied per route there, never to
  /public/config, which the home page calls on every load) is IP-keyed. The app sits behind ALB + CloudFront, and
  pyvar-cdk/stacks/api_stack.py's ALB listener enforces X-Origin-Verify (a
  shared secret only CloudFront knows) — any request that reaches the ALB
  directly, bypassing CloudFront, is rejected with 403. That guarantee means
  the X-Forwarded-For chain reaching this app always has CloudFront's hop
  appended, then the ALB's own hop appended after that — so the trustworthy
  client IP is the SECOND-TO-LAST entry (the last is CloudFront's own edge
  IP; anything before is client-suppliable and spoofable). Plain
  slowapi.util.get_remote_address (raw socket peer = the ALB itself) and
  get_ipaddr (trusts the whole raw header) are both wrong here —
  get_trusted_client_ip() below implements the correct 2-hop trust boundary.
- Fail-open on a Redis/storage error (log + allow): rate limiting here is an
  anti-abuse/cost-control measure, not the auth boundary — an ElastiCache
  blip must not turn into "no user can compute anything." Same philosophy
  already used for tasks/var_task.py's _emit_job_metric and
  api/routes/caching.py's cache reads/writes.
- storage_options below carries the same health_check_interval/retry tuning
  api/routes/caching.py's async client needed (Sentry issue a5ebcb89, dev,
  2026-09-03: ElastiCache Serverless's proxy layer silently drops client
  connections that sit idle, and the next command hits a bare
  ConnectionResetError). This module's Limiter is a single long-lived
  module-level instance for the same reason caching.py's client is a
  singleton, so it's exposed to the identical staleness window. RedisStorage
  forwards **options straight to redis.Redis.from_url() (limits/storage/
  redis.py), so the same kwargs apply verbatim even though this is the sync
  `redis` client, not `redis.asyncio`.
- Tiers: "enterprise" and "internal" are unconditionally exempt. "internal" is
  the service JWT pyvar-cdk/lambda/public_data_publisher/handler.py mints
  every 15 minutes to refresh the homepage demo — kept distinct from
  "enterprise" (rather than reusing it) so that scheduled job's calls don't
  pollute real customer-tier usage analytics in api_usage/var_jobs.
- enforce_assistant_rate_limit (POST /api/v1/assistant/ask, api/assistant/routes.py) is the one limiter here
  that applies to every tier, enterprise included: each question can spend real money on a paid model API, so
  nobody is exempt, and the quotas differ by tier instead. An anonymous visitor is counted per IP per hour
  (the portal's box works without signing in); a signed-in user, by session or API key, per user per day by
  tier. The count is taken before any model call, so a refused question costs nothing. Like the others it
  fails open on a Redis error; the gateway's separate spend cap (api/assistant/store.py) fails closed.
- Monthly usage limits: Pro accounts additionally face a monthly request-count cap
  (config.py's rate_limit_pro_monthly_requests), checked here as a second `limits` item with its own
  "compute-monthly" scope. Breaching it is a 429 that names the cap and carries Retry-After; the account's
  tier is NEVER changed (docs/plan-pro-tier-stripe.md; until 2026-11-21 a breach moved the account to Free,
  which the owner replaced with refusal). The window is 30 days from the account's first request in it, not
  the calendar month or the Stripe billing period, and the text says so. Free/enterprise/internal have no
  monthly cap.
- Education accounts (docs/plan-education-tier.md) differ in two ways, all read from the tier's row in
  api/tiers.py: a per-minute burst cap (checked first, so a refused burst does not use up the day's quota); and
  once the month's pool of education VaR jobs is spent (api/routes/var.py takes from it), every education
  request is held to the FREE tier's limits until the pool's window rolls over. The pool is read here without
  taking from it (education_pool_has_room) and taken from only by a VaR submission (take_education_pool_job).
  Both fail open on a Redis error, like every quota in this module.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

import limits
from fastapi import Depends, HTTPException, Request, status
from redis.backoff import ExponentialBackoff
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import RedisError
from redis.retry import Retry
from slowapi import Limiter
from slowapi.util import get_remote_address

from api.assistant.metrics import REFUSED
from api.middleware.auth import TokenPayload, get_current_user, get_optional_user
from api.tiers import policy_for
from config import get_settings
from storage.redis_client import redis_url

cfg = get_settings()
logger = logging.getLogger(__name__)


class GuardedStrategy:
    """A limits strategy that stops asking a cache that is not answering.

    Run st-20261210a, drill D4: with a cache that hung instead of refusing, each limiter call (they are sync, inside
    async handlers) blocked the worker's event loop until the kernel gave up, 45 s: /health took 45.2 s and cheap
    calls timed out. The sockets now time out (`rate_limit_redis_timeout_seconds`); this wrapper adds the second half:
    after one failure the next calls, for `open_seconds`, raise at once without touching the network, then one call
    asks again. Callers already treat any exception as "fail open", so a dead cache costs a worker one timeout per
    period instead of one per call, and a request that needs no cache is never queued behind one that does.
    """

    def __init__(
        self,
        strategy: Any,
        open_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._strategy = strategy
        self._open_seconds = open_seconds
        self._clock = clock
        self._open_until = 0.0

    def _call(self, name: str, *args: Any, **kwargs: Any) -> Any:
        if self._clock() < self._open_until:
            raise RedisConnectionError(
                "the rate-limit cache was not answering: not asked again yet"
            )
        try:
            result = getattr(self._strategy, name)(*args, **kwargs)
        except (RedisError, OSError) as exc:
            if self._open_until == 0.0 or self._clock() >= self._open_until:
                logger.warning(
                    "rate_limit_store_circuit_open",
                    extra={"error": type(exc).__name__, "seconds": self._open_seconds},
                )
            self._open_until = self._clock() + self._open_seconds
            raise
        self._open_until = 0.0
        return result

    def hit(self, *args: Any, **kwargs: Any) -> Any:
        return self._call("hit", *args, **kwargs)

    def test(self, *args: Any, **kwargs: Any) -> Any:
        return self._call("test", *args, **kwargs)

    def get_window_stats(self, *args: Any, **kwargs: Any) -> Any:
        return self._call("get_window_stats", *args, **kwargs)

    def clear(self, *args: Any, **kwargs: Any) -> Any:
        return self._call("clear", *args, **kwargs)


def build_limiter(storage_uri: str, timeout_seconds: float, breaker_open_seconds: float) -> Limiter:
    """The module's Limiter: sockets that time out, retries only for a dropped connection, and the breaker above."""
    built = Limiter(
        key_func=get_remote_address,
        storage_uri=storage_uri,
        key_prefix="pyvar-ratelimit",
        storage_options={
            "socket_keepalive": True,
            "socket_timeout": timeout_seconds,
            "socket_connect_timeout": timeout_seconds,
            "health_check_interval": 30,
            # a retry helps a connection the proxy dropped; a timeout means the cache is not answering: no retry
            # (redis-py retries timeouts too unless told which errors to retry: without this a hung cache cost
            # 3 attempts of 3 commands each, 9.5 s for the first call)
            "retry": Retry(
                ExponentialBackoff(cap=0.2, base=0.02),
                retries=2,
                supported_errors=(RedisConnectionError,),
            ),
            "retry_on_error": [RedisConnectionError],
        },
    )
    built._limiter = GuardedStrategy(
        built._limiter, breaker_open_seconds
    )  # slowapi's `limiter` returns it
    return built


# One shared Limiter for both authenticated and unauthenticated checks — its
# key_func is only used if slowapi's own decorator API is ever reached for,
# which this module deliberately doesn't do (see module docstring); every
# call site below passes its own identifiers straight to `.limiter.hit(...)`.
# Construction is safe at import time: redis.from_url() (which RedisStorage
# calls internally) builds a lazy connection pool — no socket I/O happens
# until the first .hit()/.get_window_stats() call, same as
# storage/session.py's lazy async engine.
_limiter = build_limiter(
    redis_url(), cfg.rate_limit_redis_timeout_seconds, cfg.rate_limit_breaker_open_seconds
)


def get_trusted_client_ip(request: Request) -> str:
    """The real client IP, trusting exactly the CloudFront+ALB double hop.

    See module docstring for why index -2 (not -1, not the raw header as a
    whole) is the correct trust boundary for this specific topology. Falls
    back to the direct connection peer when there are fewer than 2 hops —
    correct for local dev, tests, or any request that didn't come through
    the expected proxy chain.
    """
    forwarded_for = request.headers.get("x-forwarded-for", "")
    hops = [hop.strip() for hop in forwarded_for.split(",") if hop.strip()]
    if len(hops) >= 2:
        return hops[-2]
    return get_remote_address(request)


def monthly_cap_detail(plan: str, amount: int, what: str) -> str:
    """The 429 text for a monthly cap: names the plan and the cap and says what happens next."""
    return (
        f"Monthly limit reached: the {plan.capitalize()} plan allows {amount:,} {what} in each 30-day window. "
        "Requests are refused until the window resets; the Retry-After header gives the wait in seconds."
    )


def _raise_rate_limited(
    item: limits.RateLimitItem, *identifiers: str, detail: str | None = None
) -> None:
    retry_after = 60
    try:
        reset_at, _remaining = _limiter.limiter.get_window_stats(item, *identifiers)
        retry_after = max(1, int(reset_at - time.time()))
    except Exception:  # noqa: BLE001 — best-effort Retry-After, 429 still fires either way
        logger.warning("Failed to compute Retry-After for rate limit response")

    raise HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=detail or "Rate limit exceeded. Please retry later.",
        headers={"Retry-After": str(retry_after)},
    )


def _education_pool_item() -> limits.RateLimitItem:
    return limits.parse(f"{cfg.education_var_pool_monthly}/month")


def education_pool_has_room() -> bool:
    """True while the month's pool of education VaR jobs is not spent. Reads; takes nothing. Fails open."""
    try:
        return bool(_limiter.limiter.test(_education_pool_item(), "education-pool", "var"))
    except Exception:  # noqa: BLE001 — fail open on a Redis outage, see module docstring
        logger.warning("Rate limit storage unavailable for the education pool", exc_info=True)
        return True


def take_education_pool_job() -> bool:
    """Take one job from the pool; False when it is spent (the caller then applies the free limits). Fails open."""
    try:
        return bool(_limiter.limiter.hit(_education_pool_item(), "education-pool", "var"))
    except Exception:  # noqa: BLE001 — fail open on a Redis outage, see module docstring
        logger.warning("Rate limit storage unavailable for the education pool", exc_info=True)
        return True


def limits_tier_for(tier: str) -> str:
    """The tier whose limits apply to a request now: education falls back to free while the pool is spent."""
    if tier == "education" and not education_pool_has_room():
        return "free"
    return tier


async def enforce_compute_rate_limit(
    request: Request,
    user: TokenPayload = Depends(get_current_user),
) -> None:
    """Account-wide daily quota across every /api/v1 compute endpoint, plus
    (Pro and education) a monthly request-count quota. A breach is a 429 that names the cap; the account's
    tier never changes — see the module docstring's "Monthly usage limits" note.

    Applied via `include_router(..., dependencies=[Depends(enforce_compute_rate_limit)])`
    in main.py for var_router and each of the 8 domain routers — see module
    docstring for why a fixed "compute" scope (not per-endpoint) is what
    makes this one shared bucket per user rather than 386 separate ones.
    """
    policy = policy_for(limits_tier_for(user.tier))
    if policy.daily_requests is None:  # exempt from the quota (enterprise, internal)
        return

    # A burst cap, where the tier has one, comes first: a refused burst must not use up the day's quota.
    if policy.burst_per_minute is not None:
        burst_item = limits.parse(f"{policy.burst_per_minute}/minute")
        try:
            burst_allowed = _limiter.limiter.hit(burst_item, user.user_id, "compute-burst")
        except Exception:  # noqa: BLE001 — fail open on a Redis outage, see module docstring
            logger.warning("Rate limit storage unavailable — allowing request", exc_info=True)
            burst_allowed = True
        if not burst_allowed:
            _raise_rate_limited(burst_item, user.user_id, "compute-burst")

    item = limits.parse(f"{policy.daily_requests}/day")

    try:
        allowed = _limiter.limiter.hit(item, user.user_id, "compute")
    except Exception:  # noqa: BLE001 — fail open on a Redis outage, see module docstring
        logger.warning("Rate limit storage unavailable — allowing request", exc_info=True)
        return

    if not allowed:
        _raise_rate_limited(item, user.user_id, "compute")

    if policy.monthly_requests is None:
        return

    # Monthly request-count cap, Pro only (config.py's own comment explains
    # why this is scoped to Pro and enforced generically here, unlike the
    # simulation-count cap which only VaR can measure). A distinct "compute-
    # monthly" scope, not "compute" above, keeps this a separate bucket from
    # the daily one even though both key off the same user_id.
    monthly_item = limits.parse(f"{policy.monthly_requests}/month")
    try:
        monthly_allowed = _limiter.limiter.hit(monthly_item, user.user_id, "compute-monthly")
    except Exception:  # noqa: BLE001 — fail open on a Redis outage, see module docstring
        logger.warning(
            "Rate limit storage unavailable for monthly check — allowing request", exc_info=True
        )
        return

    if not monthly_allowed:
        _raise_rate_limited(
            monthly_item,
            user.user_id,
            "compute-monthly",
            detail=monthly_cap_detail(policy.name, policy.monthly_requests, "requests"),
        )


async def enforce_public_rate_limit(request: Request) -> None:
    """Per-IP hourly quota for the two S3-backed /public/ files (not /public/config)."""
    client_ip = get_trusted_client_ip(request)
    item = limits.parse(f"{cfg.rate_limit_unauth_per_hour}/hour")

    try:
        allowed = _limiter.limiter.hit(item, client_ip, "public")
    except Exception:  # noqa: BLE001 — fail open on a Redis outage, see module docstring
        logger.warning("Rate limit storage unavailable — allowing request", exc_info=True)
        return

    if not allowed:
        _raise_rate_limited(item, client_ip, "public")


async def enforce_register_rate_limit(request: Request) -> None:
    """Per-IP hourly quota for POST /auth/register.

    Registration is unauthenticated (there's no JWT yet to key off), so this
    is IP-keyed like enforce_public_rate_limit rather than user-keyed like
    enforce_compute_rate_limit — and uses its own "register" scope so it
    can't share or exhaust the /public/* bucket a client behind the same IP
    might also be using. Closes the gap noted when this endpoint's own
    anti-abuse gap was reviewed: registration previously had no throttling
    at all, so an attacker could spam SES sends (cost + reputation risk) or
    probe the disposable-email blocklist (api/middleware/disposable_email.py)
    without limit.
    """
    client_ip = get_trusted_client_ip(request)
    item = limits.parse(f"{cfg.rate_limit_register_per_hour}/hour")

    try:
        allowed = _limiter.limiter.hit(item, client_ip, "register")
    except Exception:  # noqa: BLE001 — fail open on a Redis outage, see module docstring
        logger.warning("Rate limit storage unavailable — allowing request", exc_info=True)
        return

    if not allowed:
        _raise_rate_limited(item, client_ip, "register")


def assistant_tier(user: TokenPayload | None) -> str:
    """The assistant's view of a caller: "anon", "free", "pro" or "enterprise".

    The service tier "internal" counts as enterprise; an unknown tier counts as free (api/tiers.py).
    """
    if user is None:
        return "anon"
    return policy_for(user.tier).assistant_group


async def enforce_assistant_rate_limit(
    request: Request,
    user: TokenPayload | None = Depends(get_optional_user),
) -> None:
    """Per-IP hourly quota for anonymous callers, per-user daily quota by tier for signed-in ones."""
    tier = assistant_tier(user)
    if user is None:
        client_ip = get_trusted_client_ip(request)
        item = limits.parse(f"{cfg.assistant_quota_anon_per_hour}/hour")
        identifiers = (client_ip, "assistant-anon")
    else:
        item = limits.parse(f"{policy_for(user.tier).assistant_daily}/day")
        identifiers = (user.user_id, "assistant")

    try:
        allowed = _limiter.limiter.hit(item, *identifiers)
    except Exception:  # noqa: BLE001 — fail open on a Redis outage, see module docstring
        logger.warning("Rate limit storage unavailable — allowing request", exc_info=True)
        return

    if not allowed:
        REFUSED.labels(reason="quota", tier=tier).inc()
        _raise_rate_limited(item, *identifiers)
