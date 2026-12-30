"""
config.py — Central settings for pyvar.com
All environment variables are read here. Every module imports from this file.
Rationale: single source of truth; pydantic-settings validates types at startup.
"""

from functools import lru_cache
from urllib.parse import quote

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# The signing secret config.py falls back to when JWT_SECRET is not set. Public, so it must never
# sign anything in a hosted environment (see require_real_signing_secret).
PUBLIC_DEFAULT_JWT_SECRET = "change-me-in-production"
MIN_SIGNING_SECRET_LENGTH = 32
# APP_ENV values of the deployed environments: CDK injects cfg.env_name ("dev", "staging", "prod"),
# not the long forms the app_env default implies. Local runs use "development", CI uses "test".
HOSTED_ENVS = frozenset({"dev", "staging", "prod", "production"})


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # ── Application ────────────────────────────────────────────────────────────
    app_name: str = "pyvar"
    app_env: str = "development"  # development | staging | production
    debug: bool = True
    api_v1_prefix: str = "/api/v1"

    # ── Security ───────────────────────────────────────────────────────────────
    jwt_secret: str = PUBLIC_DEFAULT_JWT_SECRET
    jwt_algorithm: str = "HS256"
    jwt_expiry_minutes: int = 60
    # Email verification link (api/routes/auth.py) expires after this long —
    # separate from jwt_expiry_minutes, which governs the *issued* token once
    # verification succeeds, not the one-time link itself.
    verification_token_expiry_minutes: int = 1440  # 24h

    # ── Durable API keys (migration 0009, docs/plan-durable-api-keys.md) ──────────
    # A key is what a person pastes into a plugin once, so unlike the 60-minute
    # session JWT above it lasts a year by default and is revocable.
    api_key_default_expiry_days: int = 365
    api_key_max_active_per_user: int = 5
    # The heavy engine calls of one API task run one at a time across its uvicorn workers (api/heavy.py): the file that
    # holds the lock. A path that cannot be opened is not an error: the call then runs without the lock.
    heavy_lock_path: str = (
        "/tmp/pyvar-heavy.lock"  # nosec B108 - a lock file, no data, in the container's own /tmp
    )
    api_key_max_total_per_user: int = 50  # incl. revoked/expired; bounds create/revoke churn
    # How long a resolved key (-> user, tier) is cached in Redis. Also the upper bound
    # on how long a revocation or tier change takes to reach a cached key.
    api_key_cache_ttl_seconds: int = 60
    # Unknown/invalid keys per client IP per minute before 429, so random-key spraying
    # cannot turn into unbounded database lookups.
    api_key_failed_attempts_per_minute: int = 30
    # A returning (already-verified) user asks for a sign-in link through the same form
    # as registration: the link is short-lived, and at most one is sent per interval.
    signin_link_expiry_minutes: int = 30
    signin_link_min_interval_seconds: int = 300

    # Base URL this API is reachable at — used to build the verification
    # link sent by api/routes/auth.py's send_verification_email (#149).
    # Populated by _default_public_base_url() below when left empty; set
    # directly (e.g. via a PUBLIC_BASE_URL env var) only to override.
    #
    # task #43: previously a single hardcoded literal --
    # https://d1mqqddh8gu2qi.cloudfront.net, dev's raw pre-cutover CloudFront
    # domain, predating even Stage B/C -- unconditionally, in every
    # environment. Same root cause as #41/#42: nothing anywhere (every CDK
    # stack, the Dockerfile, .env.example) ever sets PUBLIC_BASE_URL, so
    # every deployment fell back to that one literal. Every verification
    # email, from a prod registration or a dev one, linked to a raw
    # .cloudfront.net URL instead of the environment's real domain.
    public_base_url: str = ""

    # CORS allowlist — explicit per-environment origins, never "*" for any
    # deployed environment. Populated by _default_cors_origins() below when
    # left empty; set directly (e.g. via a CORS_ALLOWED_ORIGINS env var) only
    # to override for local testing.
    #
    # task #42: previously this field didn't exist — main.py picked between
    # ["*"] and ["https://pyvar.com"] based on cfg.debug, which nothing ever
    # sets False in any real deployment (every CDK stack, the Dockerfile,
    # and .env.example were checked — no DEBUG env var anywhere). Confirmed
    # live: both dev and prod reflected an attacker-controlled Origin header
    # back with access-control-allow-credentials: true. The real
    # per-environment signal is app_env, but its live values are the SHORT
    # forms CDK injects ("dev"/"staging"/"prod" — api_stack.py sets
    # APP_ENV=cfg.env_name), not the long forms this field's own default
    # below implies ("development") — comparing against the long forms
    # would silently reproduce the same bug (see tasks #45/#46: the
    # identical mismatch, already live, in observability/setup.py).
    cors_allowed_origins: list[str] = []

    # ── Email (SES transport, #149) ─────────────────────────────────────────
    # Sender identity for verification emails — must match the SES domain
    # identity CDK verifies (pyvar-cdk/stacks/ses_stack.py verifies the
    # pyvar.com domain itself via DKIM, not a subdomain). Safe to leave as
    # the default in local dev / tests: send_verification_email() falls back
    # to logging (its original stub behaviour) if the SES call itself fails,
    # so no real AWS credentials or SES setup are required for that workflow.
    ses_sender_email: str = "noreply@pyvar.com"
    ses_region: str = "eu-west-1"

    # ── Redis (Celery broker + result backend + cache) ─────────────────────────
    redis_url: str = "redis://localhost:6379/0"
    celery_result_ttl: int = 3600  # seconds — results cached for 1 hour

    # ── PostgreSQL (audit log, job metadata) ───────────────────────────────────
    postgres_dsn: str = "postgresql+asyncpg://postgres:pyvar@localhost:5432/pyvar"

    # DB connection components, injected individually from Secrets Manager on AWS
    # (DB_HOST/DB_PORT/DB_NAME/DB_USER/DB_PASSWORD). ECS cannot compose a
    # multi-field DSN from a single secret key, so the app assembles it: when all
    # five are present, postgres_dsn is built from them (see _assemble_postgres_dsn).
    # Left unset for local dev, where postgres_dsn (above / .env) is used directly.
    db_host: str | None = None
    db_port: int | None = None
    db_name: str | None = None
    db_user: str | None = None
    db_password: str | None = None

    # ── S3 / MinIO (large Parquet result storage) ─────────────────────────────
    # Leave all three unset for real AWS: boto3's default credential chain then
    # applies (ECS task role in every deployed environment, AWS_ACCESS_KEY_ID/
    # AWS_SECRET_ACCESS_KEY env vars for local dev — see .env.example). Set all
    # three only to point at a local MinIO container instead, which has no IAM
    # role to assume and needs explicit (dummy) credentials.
    s3_endpoint_url: str | None = None
    s3_access_key: str | None = None
    s3_secret_key: str | None = None
    s3_bucket: str = "pyvar-results"
    s3_region: str = "eu-west-1"

    # Separate small bucket for status.json / demo-result.json (P8 Task 1/2),
    # written by pyvar-cdk/stacks/public_data_stack.py's scheduled Lambda and
    # served by api/routes/public_data.py — deliberately not the same bucket
    # as s3_bucket above (different lifecycle: regenerable, no retention).
    public_data_bucket: str = "pyvar-public"

    # ── Monte Carlo defaults ───────────────────────────────────────────────────
    # default_n_simulations must never exceed the lowest tier cap
    # (api/middleware/auth.py's "free": 10_000) — it's the value used when a
    # request omits n_simulations entirely, for every tier, so a free-tier
    # user who doesn't specify it must never get an automatic 403.
    # max_n_simulations mirrors the highest tier cap ("enterprise"/"internal":
    # 500_000) — schemas/var.py's VaRRequest.n_simulations reads both of these
    # directly rather than hardcoding its own copies.
    default_n_simulations: int = 10_000
    default_confidence_level: float = 0.99
    default_horizon_days: int = 1
    max_n_simulations: int = 500_000

    # ── S3 large-result offload (#130) ──────────────────────────────────────
    # Above this many simulations, tasks/var_task.py writes the full result to
    # S3 (storage/s3.py::write_result_to_s3) as Parquet and strips loss_dist
    # from the inline/Celery-cached result, returning a presigned URL instead
    # (api/routes/var.py, api/routes/caching.py). At/below this threshold,
    # behavior is unchanged from before #130 — loss_dist inline, no S3 write.
    # Set equal to the free-tier simulation cap: every free-tier request stays
    # inline; only pro/enterprise jobs can ever be large enough to offload.
    s3_result_offload_threshold: int = 10_000

    # ── var_jobs reconciler (storage/reconcile.py) ──────────────────────────────
    # A background loop in each API task, hosted environments only (dev, staging, prod, production): a var_jobs
    # row still "pending" after this many seconds is marked "failure". An hour is far beyond a job's queue wait,
    # one retry (two deliveries of 60 s) and its run. Turn off with VAR_JOBS_RECONCILE_ENABLED=false.
    var_jobs_reconcile_enabled: bool = True
    var_jobs_pending_timeout_seconds: int = 3_600
    var_jobs_reconcile_interval_seconds: int = 900

    # ── Rate limiting (#146) ────────────────────────────────────────────────────
    # Account-wide daily quota across ALL /api/v1 compute endpoints (var + the 8
    # domains), enforced by api/middleware/rate_limit.py. No verified traffic
    # data or drafted spec exists for these numbers (see PR description) — kept
    # as config so they can be retuned from real api_usage data post-launch
    # without a code change. enterprise and internal (service/cron JWTs) tiers
    # are unconditionally exempt — no setting needed for them.
    # per-IP, /public/status.json + demo-result.json only. A home-page load makes three of
    # these calls, so 60 is about 20 loads an hour; the limit caps S3 reads, not visitors.
    rate_limit_unauth_per_hour: int = 60
    # Free tier: 20 a day (was 10; doubled on 2026-11-16, the owner's decision A6). Per-user, all /api/v1
    # compute endpoints. Read through api/tiers.py, not directly.
    rate_limit_free_daily: int = 20
    # The limiter's cache sockets. Run st-20261210a (drill D4, a cache that hangs instead of refusing): the limiter's
    # sync Redis calls had NO socket timeout, so one request blocked the whole event loop of its worker until the
    # kernel gave up (45 s): /health took 45.2 s, cheap calls timed out at 60 s, and the load balancer would have killed
    # the task. A connect or read that takes longer than this fails (and the limiter fails open); after a failure the
    # limiter does not ask the cache again for `rate_limit_breaker_open_seconds`, so a dead cache costs a worker one
    # timeout in that period instead of one per call (api/middleware/rate_limit.py::GuardedStrategy).
    rate_limit_redis_timeout_seconds: float = 0.5
    rate_limit_breaker_open_seconds: float = 10.0
    rate_limit_pro_daily: int = 500  # per-user, all /api/v1 compute endpoints
    rate_limit_register_per_hour: int = 5  # per-IP, POST /auth/register only

    # ── Monthly usage limits, Pro tier only (item 5 §8 follow-on) ────────────────
    # Distinct from the daily quota above: a Pro account that hits either of
    # these is hard-downgraded to Free for the rest of the current billing
    # period (api/middleware/billing_lifecycle.py), not charged overage — see
    # docs/plan-monetization-implementation.md §8's decisions log. Same
    # "no verified traffic data yet" caveat as rate_limit_pro_daily above:
    # these are placeholders sized to be tighter than 30x the daily cap
    # (15,000) so they can actually bind before month-end, retunable via
    # config with no code change.
    #
    # rate_limit_pro_monthly_requests is enforced generically across every
    # /api/v1 compute endpoint (api/middleware/rate_limit.py), the same way
    # the daily cap is. rate_limit_pro_monthly_simulations is enforced ONLY
    # against the VaR Monte Carlo pipeline (api/routes/var.py) — VaRJob is
    # the only endpoint family with a per-user simulation-count record today;
    # extending simulation-count tracking to the other 385 endpoints is
    # separate, larger, out-of-scope work.
    rate_limit_pro_monthly_requests: int = 5_000
    rate_limit_pro_monthly_simulations: int = 2_000_000

    # ── Education tier (docs/plan-education-tier.md, A2) ─────────────────────────
    # A finite grant to a verified teacher or student, given by hand (scripts/education_grant.py): the account's
    # users.tier is "education" while users.tier_expires_at is in the future, "free" otherwise. OFF until the
    # flag is set: with it off, api/tiers.py::effective_tier gives every account its free limits and the admin
    # grant route answers 503. The numbers are starting values (demand is unmeasured), read through api/tiers.py.
    education_tier_enabled: bool = False
    rate_limit_education_daily: int = 100  # all /api/v1 compute endpoints
    rate_limit_education_monthly_requests: int = 2_000  # a breach is a 429, never a downgrade
    rate_limit_education_burst_per_minute: int = 20
    rate_limit_education_monthly_simulations: int = (
        1_000_000  # VaR only; a breach is a 429, never a downgrade
    )
    # Grants: active education accounts in all, per e-mail domain, and the expiry a grant may be given.
    education_cohort_cap: int = 25
    education_domain_cap: int = 10
    education_default_months: int = 6
    education_max_months: int = 12
    # The pool: education VaR jobs a month (the limiter's 30-day window) for everyone together; once spent, every
    # education account gets the free tier's limits on all compute routes, and a VaR submission the free
    # simulation cap, until the window rolls over (api/middleware/rate_limit.py: limits_tier_for, take_education_pool_job).
    education_var_pool_monthly: int = 5_000
    # Lifetime of the admin token scripts/education_grant.py signs (api/middleware/auth.py::decode_admin_payload).
    admin_token_ttl_seconds: int = 600

    # ── Registration anti-abuse ─────────────────────────────────────────────────
    # api/middleware/disposable_email.py vendors a static list of well-known
    # disposable/throwaway email domains, checked at POST /auth/register (before
    # any DB write or SES send — see api/routes/auth.py). This setting is for
    # operator-added domains on top of that vendored list (e.g. one seen abusing
    # signups post-launch) without needing a code change/redeploy of the vendored
    # set itself. Empty by default — the vendored list alone is the default
    # behavior.
    blocked_email_domains: list[str] = []

    # ── Google sign-in (api/routes/auth.py::google_sign_in) ──────────────────
    # The OAuth Client ID is the expected `aud` claim on every Google ID
    # token this endpoint verifies — not a secret (it's also embedded
    # client-side in portal/index.html to initialize Google Identity
    # Services), unlike a traditional OAuth client secret. Left unset by
    # default: the route 503s cleanly rather than accepting tokens with no
    # audience to check them against, same "don't hard-fail on a missing
    # optional integration" posture as stripe_secret_key/sentry_dsn above.
    google_oauth_client_id: str | None = None

    # ── Portal assistant (assistant/, docs/assistant-plan-implementation.md) ────
    # assistant_enabled turns the menu widget on, and only together with a complete answer bank:
    # /public/config reports it true only when portal/assistant/bank/manifest.json exists and says
    # complete (api/routes/public_data.py). The API never calls a model in this release; the key and
    # the three model ids below are read by `python -m assistant.bank build` only. The key is a
    # SecretStr so that it never shows in a repr or a log line.
    assistant_enabled: bool = False
    assistant_writer_model: str = "claude-sonnet-5-5"
    assistant_gate_model: str = "claude-opus-5-5"
    assistant_escalation_model: str = "claude-opus-5-5"
    anthropic_api_key: SecretStr | None = None

    # ── Portal assistant: typed questions (api/assistant/, plan section 4) ────────────────────────────
    # POST /api/v1/assistant/ask answers only when BOTH assistant_enabled and assistant_typed_enabled are
    # true; the second is off by default and nothing else turns it on. Until the privacy and terms pages
    # name the model provider (plan 4.6) it must stay off outside a test. The key is the one above, read
    # lazily by assistant/client.py, so a missing key never blocks the API from starting.
    # Models by tier are config, not code. All three default to Haiku: the first typed run found no gain
    # from Sonnet at 16 times the cost (results 9.18, rule T4); change a tier here once a ladder is decided.
    assistant_typed_enabled: bool = False
    # While true, only signed-in accounts in the Redis set `pyvar:assistant:allow` may ask a typed question; every
    # other caller, and every anonymous visitor, is refused (503 assistant_closed) before any quota or model call.
    # Where it is false (the default) the set is ignored and everyone the other switches admit may ask. The set is
    # managed with scripts/assistant_allow.py; reading it fails closed (api/assistant/deps.py::require_allowed).
    assistant_allowlist_enabled: bool = False
    assistant_model_free: str = "claude-haiku-5-5"
    assistant_model_pro: str = "claude-haiku-5-5"
    assistant_model_enterprise: str = "claude-haiku-5-5"
    # Questions per visitor (placeholders from plan 4.5, not measured traffic): anonymous per IP per hour,
    # signed-in per user per day. Counted before the model is called, so a refused question costs nothing.
    assistant_quota_anon_per_hour: int = 10
    assistant_quota_free_daily: int = 40
    assistant_quota_pro_daily: int = 200
    assistant_quota_enterprise_daily: int = 500
    # Circuit breaker: when the day's recorded model spend (all tiers, UTC day) reaches this, the route
    # answers 503 until midnight. Spend is added after each answer, so questions already in flight can
    # overshoot it by at most assistant_max_concurrent x assistant_max_usd_per_question per API task.
    # The spend is read from Redis before every question and, unlike the rate limiter, fails closed
    # (api/assistant/store.py). Kill switch without a deploy: SET pyvar:assistant:kill 1 (DEL to undo).
    assistant_daily_budget_usd: float = 5.0
    # The part of that cap that anonymous visitors may use, their answers' audits included; past it they get the cap's own
    # refusal and signed-in accounts go on, up to the whole cap (api/assistant/deps.py::require_anonymous_share).
    # 0.3 of $5 is $1.50 a day (reasoning: docs/assistant-runbook.md section 2, stage 4).
    assistant_anon_budget_share: float = Field(default=0.3, ge=0.0, le=1.0)
    assistant_max_usd_per_question: float = 0.15
    assistant_max_seconds_per_question: float = 30.0
    assistant_max_concurrent: int = 8  # answers in flight per API task; more get 503 busy

    # ── Portal assistant: the watchdog (assistant/watchdog.py, api/assistant/watchdog.py, plan section 8) ──
    # Off by default, like the typed route. It must be ON wherever assistant_typed_enabled is on outside a
    # test: it is the only thing that notices a function whose live answers keep going wrong, and a writer
    # that got worse. Off, nothing is audited, pinned or degraded and no extra Redis key is touched.
    # The audit budget is a hard daily bound on judge dollars (UTC day), split into a coverage pool (every
    # function gets a few audits a day) and an exposure pool (a random sample for the writer windows).
    # Audit dollars are also added to the day's assistant spend above, so the circuit breaker sees them.
    # The CUSUM numbers are the measured ones (docs/assistant-phase0-results.md 9.34): allowance 0.10 and
    # threshold 3.0 falsely pin a healthy function (3.5% flags) about 0.04 times a month at 7 audits a day.
    assistant_watchdog_enabled: bool = False
    assistant_audit_budget_usd_day: float = 2.0
    assistant_audit_coverage_share: float = 0.6
    assistant_audit_verdict_usd: float = (
        0.0077  # planning price of one typed verdict (runs D to F: 0.0083)
    )
    assistant_audit_max_concurrent: int = (
        2  # audits in flight per API task; more are skipped, not queued
    )
    assistant_cusum_allowance: float = 0.10
    assistant_cusum_threshold: float = 3.0
    assistant_pin_days: int = 7  # first pin; doubles on a repeat up to four times as long
    assistant_degrade_probe_share: float = 0.10  # live probe traffic of a degraded writer

    # ── No-sign-up trial lane (api/middleware/trial.py, api/routes/trial.py; docs/plan-trial-lane-throttle.md) ──
    # The lane is OFF until the Redis key `pyvar:trial:on` is set (scripts/trial_ctl.py on); there is no deploy
    # flag, because an absent or unreadable key must mean "off" (it fails closed, the opposite of the key cache).
    # A ticket lives 72 hours and allows `trial_ticket_total_calls` calls over its life, and the "trial" row in
    # api/tiers.py sets how many a day (10). All the volume limits below were doubled on 2026-12-16 (the owner's
    # decision, to ease a first use): a visitor gets 10 calls a day and 30 in all, a network 4 tickets a day, and
    # the global budgets grew in step. The abuse bounds (proof of work, network share, the 1 s deadline, the input
    # caps, the breaker) and the edge rules were NOT touched. Every function call is charged by measured wall time:
    # ceil(ms / trial_unit_ms) units, a hard `trial_deadline_seconds` deadline, and a call starts only while
    # the compute budget has at least `trial_min_units_to_start` units (one second) left.
    trial_ticket_ttl_hours: int = 72
    trial_ticket_total_calls: int = 30
    trial_deadline_seconds: float = 1.0
    trial_unit_ms: int = 50
    trial_min_units_to_start: int = 20
    # L3, the global compute budget: a token bucket (capacity, refill per hour) and a hard daily cap, in units.
    trial_compute_capacity_units: int = 200
    trial_compute_refill_per_hour: int = 200
    trial_compute_daily_units: int = 5_000
    # L4, the global issuance budget: tickets.
    trial_issue_capacity: int = 40
    trial_issue_refill_per_hour: int = 20
    trial_issue_daily: int = 520
    # L7, proof of work at issuance: leading zero bits of SHA-256, and how long a challenge stays valid.
    trial_pow_bits: int = 20
    trial_pow_bits_attack: int = 24
    trial_pow_ttl_seconds: int = 120
    # L5, per-network share of an hour's issuance and compute (the ASN comes from CloudFront-Viewer-ASN).
    trial_asn_share: float = 0.25
    trial_asn_share_attack: float = 0.10
    # L6, per-IP issuance counters. An IP prefix is personal data under UK GDPR even as a keyed hash, so this
    # stays False until the privacy note exists (register, section E2).
    trial_ip_counter_enabled: bool = False
    trial_ip_daily_limit: int = 4  # tickets a day per IPv4 address or IPv6 /64
    trial_ip_v6_48_daily_limit: int = 8  # and per IPv6 /48
    # L9, the automatic breaker: consecutive empty hourly checks before attack mode, and before a pause.
    trial_breaker_attack_after: int = 3
    trial_breaker_pause_after: int = 6
    # Input caps on a trial call, on top of each function's own validation.
    trial_max_body_bytes: int = 65_536
    trial_max_array_elements: int = 2_000
    # Run every whitelisted function once at start-up (hosted environments), so a fresh API task answers its
    # first trial call inside the deadline. Measured on a 4 vCPU machine, all 30 first calls take 0.02 s once the
    # app is imported: cheap insurance against a lazy import, not the fix for a stall that was seen.
    trial_warm_on_start: bool = True
    # Open the database connection, the SQS channel and the CloudWatch client of the VaR submit once at start-up
    # (hosted environments), so a fresh API process's first submit does not build them in its own request: that
    # first submit took 1.0 to 1.1 s in run st-20261209a (api/routes/var.py::warm_submit_path).
    submit_warm_on_start: bool = True

    # ── Billing (Phase A, item 5) ────────────────────────────────────────────
    # Stripe Checkout + webhook flow (api/routes/billing.py) that flips
    # User.tier to "pro" — see docs/plan-monetization-implementation.md.
    # All three unset by default: billing.py's routes return 503 rather than
    # raising an unhandled error when they are (same "don't hard-fail on a
    # missing optional integration" posture as sentry_dsn below).
    stripe_secret_key: str | None = None
    stripe_webhook_secret: str | None = None
    # Stripe Price ID for the (monthly-only, no trial — see the plan doc's
    # decisions log) Pro subscription. Not a secret itself, but kept
    # alongside the other two rather than hardcoded so switching Stripe
    # accounts (test -> live) needs only new env values, no code change.
    stripe_price_id_pro: str | None = None
    # Stripe Tax on the Pro Checkout (docs/plan-pro-tier-stripe.md section 10): when true the session also
    # sends automatic_tax, tax_id_collection and customer_update (billing.py,
    # _tax_checkout_params). Off by default: Stripe needs the full head-office address in Stripe Tax first,
    # in test mode and again in live mode, so it is switched on per environment, after that.
    stripe_automatic_tax_enabled: bool = False
    # Who may start a Pro checkout (api/billing_gate.py). When true only the accounts an operator put in the Redis
    # set pyvar:billing:checkout:allow may; everyone else gets the "billing is not configured" 503. True on prod
    # while Stripe is in test mode there, because the webhook has no live/test check and the test card is public.
    # Off by default, so dev and a new environment are open.
    stripe_checkout_restricted: bool = False

    # ── Market data adapter (item 6, MD-2) ──────────────────────────────────────
    # Config-driven provider selection (ingestion/market_data/registry.py) —
    # "fake" (the deterministic in-memory MD-1 provider) is the only real
    # option until MD-3 lands providers/refinitiv.py. Not yet wired into
    # tasks/var_task.py — MD-4 stays hard-gated behind MD-1-3 being merged
    # and reviewed, per docs/plan-market-data-adapter.md.
    market_data_provider: str = "fake"

    # TTL-configurable cache (ingestion/market_data/cache.py) wrapping the
    # selected provider. PLACEHOLDER VALUES — the plan doc's own §3 is
    # explicit these need "a legal/contract check against the actual
    # Refinitiv sandbox and eventual production terms, not just an
    # engineering guess," which this session cannot obtain. Kept short
    # (minutes, not hours) so a wrong guess fails safe — cheap to go stale
    # and refresh — rather than risking serving vendor data past whatever
    # the real terms eventually allow. Instrument resolution (ISIN currency
    # lookup) changes far less often than price/curve/vol data, hence its
    # own longer default — still a placeholder, still subject to the same
    # pending legal check before MD-3 goes live with a real vendor.
    market_data_cache_ttl_instrument_seconds: int = 3600  # 1h — placeholder
    market_data_cache_ttl_price_series_seconds: int = 300  # 5m — placeholder
    market_data_cache_ttl_yield_curve_seconds: int = 300  # 5m — placeholder
    market_data_cache_ttl_vol_surface_seconds: int = 300  # 5m — placeholder

    # ── Streaming job-completion push (docs/plan-streaming-realtime-pricing.md §3.1) ──
    # WebSocket alternative to polling GET /var/result/{task_id}: the client holds
    # one connection open and the server pushes the result the moment the Celery
    # task completes, via Redis Pub/Sub. Pub/Sub has no persistence or replay, so
    # api/routes/var.py's stream_var_result also polls the result backend as a safety net
    # rather than trusting Pub/Sub delivery alone: on this interval while the shared
    # subscriber is down (var_stream_safety_poll_seconds while it is up) — see that
    # route's own docstring for the full reliability design.
    var_stream_poll_interval_seconds: float = 2.0
    # The worker publishes the completion marker from inside the task body and Celery
    # stores the result only after the task returns, so the first read after a push can
    # still see the job as pending (measured on dev: 2.036 s, a whole poll interval).
    # After a push, the route re-checks this many times, this far apart (about 1 s in
    # all), before it goes back to waiting.
    var_stream_wake_recheck_count: int = 10
    var_stream_wake_recheck_seconds: float = 0.1
    # While the shared Pub/Sub subscriber is up, a waiting socket re-reads the job state this
    # often as a safety net (a lost message costs at most this long); while it is down the
    # shorter var_stream_poll_interval_seconds applies.
    var_stream_safety_poll_seconds: float = 10.0
    # Generous vs. CLAUDE.md's "seconds-to-minutes" Monte Carlo runtime — bounds
    # how long a single WebSocket connection can be held open so a job that never
    # reaches a terminal state cannot pin a worker slot indefinitely.
    var_stream_max_wait_seconds: int = 900  # 15 minutes
    # Open WS /var/stream sockets one uvicorn worker process holds in total and per user. The
    # image runs two workers per task (Dockerfile), so a task holds up to twice these, and
    # with N tasks a user can hold 2 x N times the per-user figure. Phase 0d on dev: an idle
    # 1 GiB task sat at 787 MiB and 135 sockets, each with its own Redis client, reached 93%
    # with the memory not coming back. 25 and 5 give the intended 50 and 10 per task. Over a
    # cap the route closes with 1013 (try again later); a job that is already finished is
    # never refused.
    var_stream_max_connections: int = 25
    var_stream_max_connections_per_user: int = 5
    # Lifetime of the token POST /var/stream-token/{task_id} mints for WS /var/stream/{task_id}.
    # The token travels in the URL (a browser cannot set a header on a WebSocket handshake) and
    # URLs are logged, so it is short, scoped to one task and unusable anywhere else. It only has
    # to outlive the handshake that follows the call; an open socket keeps working after it ends.
    var_stream_token_ttl_seconds: int = 60

    # ── Observability ─────────────────────────────────────────────────────────
    sentry_dsn: str | None = None
    log_level: str = "INFO"

    # AWS injects this into every real ECS Fargate/EC2 task automatically --
    # used by observability/setup.py's _resolve_sentry_dsn() to detect "am I
    # actually running in a deployed ECS task" before attempting a Secrets
    # Manager fetch, rather than gating on an app_env string (CI's test job
    # runs with APP_ENV=test, not "development" -- a name-based check would
    # have let a real AWS call slip into test runs, violating CLAUDE.md's
    # "never use real AWS services in tests" rule). Never set locally/in CI.
    ecs_container_metadata_uri_v4: str | None = None

    @model_validator(mode="after")
    def _assemble_postgres_dsn(self) -> "Settings":
        """Build postgres_dsn from individually-injected DB_* components.

        On AWS the ECS task receives DB_HOST/DB_PORT/DB_NAME/DB_USER/DB_PASSWORD
        as separate Secrets Manager fields. When all five are present they take
        precedence and postgres_dsn is composed from them (user/password are
        URL-encoded). When any is missing, postgres_dsn keeps its default/.env
        value, preserving the local-dev workflow.

        Returns:
            Settings: this instance, with postgres_dsn populated when applicable.
        """
        components = (
            self.db_host,
            self.db_port,
            self.db_name,
            self.db_user,
            self.db_password,
        )
        if all(component is not None for component in components):
            user = quote(str(self.db_user), safe="")
            password = quote(str(self.db_password), safe="")
            self.postgres_dsn = (
                f"postgresql+asyncpg://{user}:{password}"
                f"@{self.db_host}:{self.db_port}/{self.db_name}"
            )
        return self

    @model_validator(mode="after")
    def _default_cors_origins(self) -> "Settings":
        """Fill cors_allowed_origins from app_env when not explicitly set.

        Keyed on the SHORT-form app_env values real deployments actually use
        ("dev"/"staging"/"prod" — see cors_allowed_origins's own comment).
        Anything else (local dev's "development" default, CI's "test") keeps
        the permissive wildcard local dev has always had — no deployed,
        credential-bearing environment is affected by that branch.

        Returns:
            Settings: this instance, with cors_allowed_origins populated when
            not already set.
        """
        if self.cors_allowed_origins:
            return self
        origins_by_env: dict[str, list[str]] = {
            "prod": ["https://pyvar.com", "https://www.pyvar.com"],
            "dev": ["https://dev.pyvar.com"],
            # staging is never actually deployed (same "don't fix what
            # isn't in active use" scoping as api_base_url's prod-only
            # override in pyvar-cdk/config.py) — kept explicit rather than
            # falling through to "*" so it isn't wide open the moment it
            # ever is deployed.
            "staging": ["https://dev.pyvar.com"],
        }
        self.cors_allowed_origins = origins_by_env.get(self.app_env, ["*"])
        return self

    @model_validator(mode="after")
    def _default_public_base_url(self) -> "Settings":
        """Fill public_base_url from app_env when not explicitly set.

        Keyed on the SHORT-form app_env values real deployments actually use
        ("dev"/"staging"/"prod" — see cors_allowed_origins's own comment for
        why). Anything else (local dev's "development" default, CI's "test")
        falls back to the local uvicorn address (CLAUDE.md section 9) —
        main.py mounts portal/ (including dashboard.html) at "/" in every
        environment, including local, so this is an address a developer can
        actually click through to on their own machine, unlike the AWS
        CloudFront literal this replaced.

        Returns:
            Settings: this instance, with public_base_url populated when not
            already set.
        """
        if self.public_base_url:
            return self
        base_url_by_env = {
            "prod": "https://www.pyvar.com",
            "dev": "https://dev.pyvar.com",
            # staging is never actually deployed — see cors_allowed_origins's
            # own comment for the same scoping call.
            "staging": "https://dev.pyvar.com",
        }
        self.public_base_url = base_url_by_env.get(self.app_env, "http://localhost:8000")
        return self


def require_real_signing_secret(settings: Settings) -> None:
    """Refuse to serve in a hosted environment with a public or short JWT signing secret.

    Whoever holds the signing secret can sign a token of any tier, including `internal`, so the
    API must not start with the public fallback or a weak value. This is called by the API's
    start-up only: workers do not verify tokens, are not given the secret and run on the fallback by
    design, so it must not be part of Settings validation. Local runs ("development") and CI
    ("test") are not hosted and are not checked.

    Args:
        settings: The settings to check.

    Raises:
        RuntimeError: if app_env names a hosted environment and the secret is the public default or
            shorter than MIN_SIGNING_SECRET_LENGTH. The message never contains the secret.
    """
    if settings.app_env not in HOSTED_ENVS:
        return
    secret = settings.jwt_secret.strip()
    if secret == PUBLIC_DEFAULT_JWT_SECRET or len(secret) < MIN_SIGNING_SECRET_LENGTH:
        raise RuntimeError(
            f"JWT_SECRET is the public default or shorter than {MIN_SIGNING_SECRET_LENGTH} "
            f"characters in APP_ENV={settings.app_env!r}: refusing to start. In AWS it is injected "
            "from Secrets Manager (pyvar/<env>/jwt-secret); check the task definition."
        )


@lru_cache
def get_settings() -> Settings:
    """
    Cached settings singleton.
    Use: from config import get_settings; cfg = get_settings()
    """
    return Settings()
