# API reference

The repository defines an HTTP API with FastAPI. This page lists the routers, the routes that were read, their
request and response models, the credentials they accept and the status codes the code raises. Routes are described
from the route modules and Pydantic schemas named in each section; where a route module was only searched, not
read in full, the section says so.

For the machine-readable contract, the app serves interactive docs at `/docs` and `/redoc`
(`main.py:159-167`). Not every route is in that document: the trial lane, the `/internal/admin/*` routes and the
`/public/*` routes are created with `include_in_schema=False` (`api/routes/trial.py:79`,
`api/routes/internal.py:180`, `api/routes/public_data.py:72`). The project's README names `portal/functions.json` as
the canonical function list (`README.md:19`).

## Conventions

| Topic | Behaviour | Evidence |
|---|---|---|
| Base path | Every router except the public one is mounted under `/api/v1` (setting `api_v1_prefix`) | `config.py:29`, `main.py:204-254` |
| Authentication | `Authorization: Bearer <credential>`; a session JWT or an API key starting with `pyvar_` | `api/middleware/auth.py:203-226`, `api/middleware/api_keys.py:46` |
| Bad or expired credential | 401 with `WWW-Authenticate: Bearer` | `api/middleware/auth.py:217-222`, `api/middleware/auth.py:261-268` |
| Key store unavailable | 503, never a 401 | `api/middleware/auth.py:249-253` |
| Many invalid keys from one IP | 429 with `Retry-After: 60` | `api/middleware/auth.py:255-260` |
| Input rejected by the engine | 422 with `detail` | `api/routes/market_risk.py:258-286` |
| Count above a limit | 422 naming the count, its value and the limit | `schemas/limits.py:11-12` |
| Response encoding | `OrjsonResponse` is the default response class | `main.py:165` |
| Health check | `GET /health` (no prefix, no auth, not in the OpenAPI document) returns `{"status", "app", "env"}` | `main.py:262-264` |

The app reports usage by the `X-Pyvar-Client` request header, which is matched against the labels `pyvar-client`,
`pyvar-mcp`, `pyvar-jupyter` and `pyvar-cli`; any other value is recorded as `other` (`api/middleware/usage.py:79`,
`storage/models.py:73-76`).

## Tiers and limits

The limits of each tier live in one table (`api/tiers.py:75-142`).

| Tier | Max `n_simulations` per request | Daily compute requests | Notes |
|---|---|---|---|
| `free` | 10,000 | `rate_limit_free_daily` setting | `api/tiers.py:79-87` |
| `pro` | 100,000 | `rate_limit_pro_daily` setting | also monthly request and simulation caps, `api/tiers.py:88-96` |
| `enterprise` | 500,000 | none (exempt) | `api/tiers.py:97-105` |
| `internal` | 500,000 | none (exempt) | service token of the demo-refresh Lambda, `api/tiers.py:106-116` |
| `education` | 100,000 | `rate_limit_education_daily` setting | finite grant with an expiry and a per-minute burst cap, `api/tiers.py:117-128` |
| `trial` | 10,000 | 5 | only the trial lane carries it, `api/tiers.py:129-141` |

The values of the `rate_limit_*` settings were not read, so the daily numbers for `free`, `pro` and `education` are
not determined here. The README states "20 calls a day on the free tier" for the hosted API (`README.md:27`), which is
the project's claim. A monthly cap is always a 429 that names the cap and carries `Retry-After`; it never changes a
tier (`api/tiers.py:21-23`, `api/middleware/rate_limit.py:74-80`).

## Router index

| Router | Prefix under `/api/v1` | Defined in | Credential |
|---|---|---|---|
| Auth | `/auth` | `api/routes/auth.py:80` | none, or session JWT |
| Billing | `/billing` | `api/routes/billing.py:99` | JWT or API key, or none (see below) |
| Internal | `/internal` | `api/routes/internal.py:76` | internal-tier JWT, or admin token |
| VaR | `/var` | `api/routes/var.py:109` | JWT or API key |
| Market risk | `/market-risk` | `api/routes/market_risk.py:254` | JWT or API key |
| Credit risk | `/credit-risk` | `api/routes/credit_risk.py:218` | JWT or API key |
| Liquidity | `/liquidity` | `api/routes/liquidity.py:185` | JWT or API key |
| Operational | `/operational` | `api/routes/operational.py:171` | JWT or API key |
| Portfolio | `/portfolio` | `api/routes/portfolio.py:195` | JWT or API key |
| Regulatory | `/regulatory` | `api/routes/regulatory.py:131` | JWT or API key |
| Derivatives | `/derivatives` | `api/routes/derivatives.py:225` | JWT or API key |
| ALM | `/alm` | `api/routes/alm.py:128` | JWT or API key |
| Trial | `/trial` | `api/routes/trial.py:79` | none, or trial ticket |
| Assistant | `/assistant` | `api/assistant/routes.py:71` | optional |
| Public | no prefix (`/public/...`) | `api/routes/public_data.py:46` | none |

The eight domain routers and `POST /var/compute` share one account-wide daily compute quota through
`enforce_compute_rate_limit` (`main.py:221-242`, `api/routes/var.py:274`). Auth, billing, internal, trial, assistant
and public routes are not behind it (`main.py:206-219`, `main.py:244-259`).

## VaR jobs (`/api/v1/var`)

Read in full: `api/routes/var.py` (route handlers) and `schemas/var.py` (models).

### `POST /api/v1/var/compute`

Submits a Monte Carlo VaR job (`api/routes/var.py:260-275`).

- Auth: `get_current_user` (`api/routes/var.py:280`). Rate limit: `enforce_compute_rate_limit`
  (`api/routes/var.py:274`).
- Request body `VaRRequest` (`schemas/var.py:38-66`):

| Field | Type | Constraint | Default |
|---|---|---|---|
| `portfolio_value` | float | `> 0` | required |
| `returns` | list of float | 30 to 10,000 items, all finite | required |
| `confidence_level` | float | between 0.90 and 0.9999 (validator) | 0.99 |
| `horizon_days` | int | 1 to 250 | 1 |
| `n_simulations` | int | 1,000 to `max_n_simulations` | `default_n_simulations` |
| `seed` | int or null | none | 42 |

  `max_n_simulations` is 500,000 and `default_n_simulations` is 10,000 in `config.py:150-153`.
- Responses:
  - `202` with `JobResponse` (`task_id`, `status` defaulting to `pending`, `message`) (`schemas/var.py:129-134`,
    `api/routes/var.py:409-412`).
  - `200` with a `JobResultResponse` whose `task_id` is `"cached"` when an identical request has a cached result
    (`api/routes/caching.py:158-165`, `api/routes/var.py:276`).
  - `403` when `n_simulations` exceeds the tier's cap, with a detail that names the tier, the cap and the request
    (`api/routes/var.py:297-305`).
  - `429` when a monthly simulation cap is exhausted (`api/routes/var.py:328-337`).
  - `503` when the audit row cannot be written or the job cannot be queued (`api/routes/var.py:358-367`,
    `api/routes/var.py:398-401`).
  - `401`, `422` and `429` from the dependencies and validators described under Conventions.
- Education accounts draw from a shared monthly pool of jobs and fall back to free-tier limits once it is spent
  (`api/routes/var.py:283-294`).

### `GET /api/v1/var/result/{task_id}`

Polls a job (`api/routes/var.py:511-533`). Auth: `get_current_user`; no daily quota applies. Returns
`JobResultResponse` (`schemas/var.py:137-143`): `task_id`, `status`, `result` and `error`. `status` is one of
`pending`, `started`, `success`, `failure` (`schemas/var.py:28-32`); Celery `RETRY` and unknown states map to
`pending` (`api/routes/var.py:475-482`). The response header is `Cache-Control: public, max-age=3600` for a success and
`no-store` otherwise (`api/routes/var.py:528`). There is no ownership check: any authenticated caller who knows a task
id can read it (`api/routes/var.py:819-822`).

`VaRResult` fields (`schemas/var.py:93-126`): `var_pct`, `var_abs`, `cvar_pct`, `cvar_abs`, `loss_dist`, `mu`,
`sigma`, `n_simulations`, `confidence_level`, `horizon_days`, and optional `s3_key`, `presigned_url` and
`duration_ms`. Above `s3_result_offload_threshold` simulations the worker writes the full result to S3, `loss_dist`
is empty and a fresh `presigned_url` is added on each poll (`schemas/var.py:93-100`,
`tasks/var_task.py:420-429`).

### `POST /api/v1/var/stream-token/{task_id}`

Exchanges the caller's header credential for a stream token valid for one task (`api/routes/var.py:794-829`).
`task_id` must match `^[A-Za-z0-9_-]+$` and be 1 to 64 characters (`api/routes/var.py:807`). The response is
`StreamTokenResponse` (`task_id`, `token`, `expires_in`) with `Cache-Control: no-store`
(`schemas/var.py:146-151`, `api/routes/var.py:824`). The token lasts `var_stream_token_ttl_seconds`, 60 seconds
according to the route's description (`api/routes/var.py:798-803`).

### `WS /api/v1/var/stream/{task_id}`

Pushes the job result when it finishes (`api/routes/var.py:832-876`). The `?token=` query parameter is either a
stream token for this task or a session JWT; an API key is not accepted (`api/routes/var.py:879-889`). A missing or
invalid token closes the socket with code 1008, a full per-process or per-user slot budget closes it with 1013, and the
wait is bounded by `var_stream_max_wait_seconds` (`api/routes/var.py:881-904`, `api/routes/var.py:918`). The frame is the
`JobResultResponse` as JSON text (`api/routes/var.py:894`).

## Domain routers (385 routes)

The eight domain routers have one `POST` route per engine function, at `/api/v1/<prefix>/<function_name>` with the
function name in snake case (`api/routes/market_risk.py:269-272`). The counts of `@router.post` decorators found are:

| Prefix | POST routes | Module |
|---|---|---|
| `/market-risk` | 71 | `api/routes/market_risk.py` |
| `/credit-risk` | 55 | `api/routes/credit_risk.py` |
| `/liquidity` | 40 | `api/routes/liquidity.py` |
| `/operational` | 44 | `api/routes/operational.py` |
| `/portfolio` | 50 | `api/routes/portfolio.py` |
| `/regulatory` | 30 | `api/routes/regulatory.py` |
| `/derivatives` | 62 | `api/routes/derivatives.py` |
| `/alm` | 33 | `api/routes/alm.py` |

All of them follow the template in `api/routes/market_risk.py:269-289`: a request model named
`<Function>Request` and a response model named `<Function>Response` from the domain's schema module
(`api/routes/market_risk.py:108-251`); `get_current_user` as the credential; the engine called in the handler; input
errors turned into 422; non-dict results returned as `{"result": value}`. Response models are loose: the schema
header says `extra='allow'` covers keys that static analysis cannot enumerate (`schemas/market_risk.py:4-6`), so the
exact keys of a result are the engine function's return dict, not a fixed contract.

Examples read from `api/routes/market_risk.py`: `/historical_simulation_var` (request fields `returns`,
`portfolio_value`, `confidence_level`; `schemas/market_risk.py:18-29`), `/filtered_historical_simulation_var`,
`/parametric_delta_normal_var` (`weights`, `cov_matrix`, `portfolio_value`, `confidence_level`, `horizon_days`;
`schemas/market_risk.py:87-101`), `/cornish_fisher_var`, `/marginal_var`, `/component_var` and `/incremental_var`
(`api/routes/market_risk.py:269-420`). Request models that carry counts inherit `CountLimits`, which rejects counts
above their bounds with a 422 before the engine runs (`schemas/limits.py:55-60`). The full list of function names and
parameters per domain is not reproduced here: it is the `portal/functions.json` catalogue (`README.md:19`), a file of
about 990 KB that was not read for this page.

## Auth (`/api/v1/auth`)

Read: `api/routes/auth.py` and `schemas/auth.py`.

| Method and path | Purpose | Credential | Response | Evidence |
|---|---|---|---|---|
| `POST /auth/register` | Register an email or request a sign-in link; the same response for every outcome | none; per-IP rate limit | `202` `RegisterResponse` | `api/routes/auth.py:182-257`, `schemas/auth.py:35-38` |
| `GET /auth/verify?token=...` | Confirm a link token and issue a 60-minute session JWT | none | `VerifyResponse` (`access_token`, `token_type`, `tier`) | `api/routes/auth.py:260-302`, `schemas/auth.py:41-49` |
| `POST /auth/google` | Sign in or register with a Google ID token | none; per-IP rate limit | `VerifyResponse`; 503 if Google sign-in is not configured | `api/routes/auth.py:468-494` |
| `GET /auth/me` | The session's email and effective tier | session JWT only | `AccountInfo` with `Cache-Control: no-store` | `api/routes/auth.py:308-327`, `schemas/auth.py:52-61` |
| `POST /auth/api-keys` | Create a durable key; the secret is in this response only | session JWT only | `201` `ApiKeyCreated`; `409` at the active or total key limit | `api/routes/auth.py:365-399`, `schemas/auth.py:96-99` |
| `GET /auth/api-keys` | List up to 50 keys, newest first, without secrets | session JWT only | `ApiKeyList` | `api/routes/auth.py:402-418` |
| `DELETE /auth/api-keys/{key_id}` | Revoke a key (idempotent; the row is kept) | session JWT only | `204`; `404` for an unknown key | `api/routes/auth.py:421-441` |

`require_session` refuses an API key on the key-management routes with a 403, so a leaked key cannot mint more keys
(`api/middleware/auth.py:274-284`). `POST /auth/register` skips disposable-email domains and suppressed addresses
without telling the caller (`api/routes/auth.py:190-222`). A new key expires after `api_key_default_expiry_days`
(`api/routes/auth.py:387-394`); the README says keys last a year (`README.md:29-30`), which is the project's claim
about the default.

## Billing (`/api/v1/billing`)

Read: the module docstring and `POST /billing/checkout` in `api/routes/billing.py`; the other handlers were located but
not read in full.

| Method and path | Purpose | Credential | Response | Evidence |
|---|---|---|---|---|
| `POST /billing/checkout` | Create or reuse a Stripe customer and return a hosted Checkout URL | JWT or API key | `CheckoutResponse` (`checkout_url`); `409` if already Pro or on a custom plan; `503` "not configured" | `api/routes/billing.py:250-314`, `schemas/billing.py:22-25` |
| `POST /billing/portal` | Open Stripe's hosted billing portal for the caller's Stripe customer | not determined from the source read (only the decorator and the docstring were read) | `PortalResponse` (`portal_url`) | `api/routes/billing.py:326`, `api/routes/billing.py:63-64`, `schemas/billing.py:43-46` |
| `GET /billing/checkout/complete` | Browser redirect target after Checkout; issues a fresh token for the current tier | none; trust comes from a server-side Stripe session lookup | `CheckoutCompleteResponse` | `api/routes/billing.py:358`, `api/routes/billing.py:26-32`, `schemas/billing.py:28-40` |
| `POST /billing/webhook` | Stripe event receiver | none; the signature is verified against `stripe_webhook_secret` | `200` `{string: bool}` | `api/routes/billing.py:402`, `api/routes/billing.py:21-25` |

Only two Stripe events change a tier: `checkout.session.completed` moves a free or education account to `pro` and
`customer.subscription.deleted` moves a `pro` account to `free`; each change writes a `billing_events` row
(`api/routes/billing.py:51-62`). Webhook handling is idempotent on the Stripe event id (`api/routes/billing.py:68-71`).

## Trial lane (`/api/v1/trial`)

Not in the OpenAPI document. Read: `api/routes/trial.py` lines 1 to 150 and 268 to 450.

| Method and path | Purpose | Evidence |
|---|---|---|
| `POST /trial/challenge` | Returns `challenge`, `bits`, `algorithm` (`sha256-leading-zero-bits`) and `expires_in`; refused while the lane is off or paused | `api/routes/trial.py:272-294` |
| `POST /trial/ticket` | Body `{"challenge", "nonce"}`; returns `ticket`, `expires_at`, `calls_per_day`, `calls_total` after a chain of checks | `api/routes/trial.py:297-375` |
| `POST /trial/run/{function}` | Runs one whitelisted function; the body is that function's own request; `Authorization: Bearer <ticket>` | `api/routes/trial.py:378-447` |

Refusals share one 429 body, `trial_exhausted`; a malformed request keeps its own status and code, for example
`trial_ticket_invalid` (401), `trial_function_unavailable` (404) and `trial_input_too_large` (413)
(`api/routes/trial.py:9-14`, `api/routes/trial.py:383-422`). A trial ticket is refused by every other route and a
session JWT or API key is refused here (`main.py:244-248`).

## Assistant (`/api/v1/assistant`)

`POST /assistant/ask` (`api/assistant/routes.py:74-87`). The switch is off by default and the route answers 503
`assistant_disabled` until it is on (`api/assistant/routes.py:7-9`). Request `AskRequest`: `question` (1 to 500
characters), optional `function` (at most 100 characters), `history` (at most 3 earlier turns of `q` and `a`); unknown
fields are rejected (`schemas/assistant.py:22-43`). Response `AskResponse`: `answer`, `source` (`live` or `static`),
`model_tier`, `functions`, `suggested_parameters`, `request_id` (`schemas/assistant.py:46-56`). A bad body is a 422
(`schemas/assistant.py:9-10`). Credentials are optional; a bad bearer credential is a 401, not a silent downgrade
(`api/middleware/auth.py:229-241`).

## Internal routes (`/api/v1/internal`)

Read: the module docstring and the decorators of `api/routes/internal.py`; handler bodies were not read.

| Method and path | Credential | Evidence |
|---|---|---|
| `POST /internal/suppress-email` | `internal`-tier service JWT (per the module docstring) | `api/routes/internal.py:81`, `api/routes/internal.py:10-18` |
| `GET /internal/token-report` | `get_current_user` | `api/routes/internal.py:125-127` |
| `POST /internal/admin/education/grant`, `/extend`, `/revoke`, `/suspend-all`, `/tidy`; `GET /internal/admin/education/list` | admin token | `api/routes/internal.py:179-273` |
| `POST /internal/admin/accounts/erase`, `/internal/admin/accounts/export` | admin token | `api/routes/internal.py:289-322` |
| `POST /internal/admin/audit/cleanup` | admin token | `api/routes/internal.py:360` |
| `POST /internal/admin/billing/checkout-allow`, `/internal/admin/assistant/allow` | admin token (per the module docstring) | `api/routes/internal.py:381`, `api/routes/internal.py:461`, `api/routes/internal.py:21-32` |

The admin token has audience `pyvar-admin`, a ten-minute limit in the module docstring, a label as subject and no
tier; session JWTs, internal JWTs, API keys and stream tokens are refused (`api/middleware/auth.py:48`,
`api/middleware/auth.py:152-200`). The `/internal/admin/` routes are excluded from the public OpenAPI document and
`tidy`, `erase` and the audit clean-up count only unless the body says `apply` (`api/routes/internal.py:28-32`).

## Public and static routes

| Path | Behaviour | Evidence |
|---|---|---|
| `GET /public/status.json`, `GET /public/demo-result.json` | Read a file from a private bucket and return it with `Cache-Control: public, max-age=60`; per-IP hourly limit; 404 "Not published yet." | `api/routes/public_data.py:53-79` |
| `GET /public/config` | Non-secret runtime config for the portal (Google sign-in, assistant flags); no rate limit | `api/routes/public_data.py:82-100` |
| `GET /assistant/bank/...` | Static answer-bank files with a one-hour cache header | `main.py:271-275`, `assistant/README.md:64-66` |
| `GET /` and other paths | The static portal (`portal/`) | `main.py:284-286` |

## Client libraries

`pyvar_client.Client` wraps the API: it reads `PYVAR_API_KEY` or takes `api_key`, defaults to
`https://www.pyvar.com` and exposes one namespace per domain plus `var` (`pyvar-client/pyvar_client/_client.py:26-37`,
`pyvar-client/pyvar_client/_client.py:41-60`). `client.var.compute(...)` is documented as blocking: it submits, polls
and returns the finished result (`pyvar-client/pyvar_client/_client.py:50-52`). The per-domain namespaces are generated
from the live OpenAPI schema by `pyvar-client/codegen/generate.py` (`pyvar-client/pyvar_client/_client.py:3-9`); that
generator was not read. The MCP server `plugins/mcp` is described by its README as a thin wrapper over the live API
(`plugins/mcp/README.md:6-9`).

## Not determined from the source

- Exact result keys of the 385 domain responses, and the per-function parameter lists: they are in
  `schemas/*.py` and `portal/functions.json`, which were sampled rather than read in full.
- The numeric values of the `rate_limit_*` settings, `var_stream_*` settings and `s3_result_offload_threshold`.
- Handler bodies of `POST /billing/portal`, `GET /billing/checkout/complete`, `POST /billing/webhook` and the
  `/internal` routes.

## Sources

main.py
config.py
README.md
api/tiers.py
api/middleware/auth.py
api/middleware/api_keys.py
api/middleware/rate_limit.py
api/middleware/usage.py
api/routes/var.py
api/routes/caching.py
api/routes/auth.py
api/routes/billing.py
api/routes/internal.py
api/routes/public_data.py
api/routes/trial.py
api/routes/market_risk.py
api/routes/credit_risk.py
api/routes/liquidity.py
api/routes/operational.py
api/routes/portfolio.py
api/routes/regulatory.py
api/routes/derivatives.py
api/routes/alm.py
api/assistant/routes.py
assistant/README.md
schemas/var.py
schemas/auth.py
schemas/billing.py
schemas/assistant.py
schemas/limits.py
schemas/market_risk.py
storage/models.py
tasks/var_task.py
pyvar-client/pyvar_client/_client.py
plugins/mcp/README.md
