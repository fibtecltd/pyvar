# Architecture overview

This page describes how the repository is put together: the processes, the data stores, the request paths and the
cross-cutting rules (authentication, tiers, rate limits, caching). It was written from the files listed under
Sources. Each statement about code carries a `path:line` citation where it can be tied to specific lines; a
statement without one rests on how several files fit together, and says so.

## What the repository is

The project's README describes it as an "Open-source financial and risk management computation platform"
(`README.md:3`) that exposes "385 risk functions across 8 domains" as a REST API served through an async Celery job
pipeline (`README.md:12-15`). That is the project's own description. What the code shows:

- A FastAPI application built by a factory, `create_app()` (`main.py:158`), with a module-level `app` (`main.py:291`).
- Eight domain routers that each wrap engine functions one-to-one, plus a VaR router that dispatches Monte Carlo
  jobs to Celery (`main.py:230-242`).
- A NumPy/Numba compute core in `engine/` (`engine/montecarlo.py:17-18` imports `numba`).
- PostgreSQL tables for accounts, API keys, VaR job audit rows, billing events and usage telemetry
  (`storage/models.py:44-314`), and Redis for the Celery result backend, caching and rate limits
  (`api/routes/caching.py:1-41`, `api/middleware/rate_limit.py:120-130`).
- AWS CDK stacks for deployment (`pyvar-cdk/app.py:17-35`).

The number of domain endpoints can be counted from the routers: the eight domain routers hold 71 (market risk),
55 (credit risk), 40 (liquidity), 44 (operational), 50 (portfolio), 30 (regulatory), 62 (derivatives) and 33 (ALM)
`@router.post` decorators, 385 in total. That count came from searching for the decorator in each file
(`api/routes/market_risk.py`, `api/routes/credit_risk.py`, `api/routes/liquidity.py`, `api/routes/operational.py`,
`api/routes/portfolio.py`, `api/routes/regulatory.py`, `api/routes/derivatives.py`, `api/routes/alm.py`).

## Repository layout

| Path | Role | Evidence |
|---|---|---|
| `main.py` | App factory, lifespan start-up, router wiring, static portal mount | `main.py:102-288` |
| `worker.py` | Celery worker entry point | `worker.py:27-43` |
| `config.py` | pydantic-settings `Settings`, `get_settings()` | `config.py:22`, `config.py:583` |
| `api/routes/` | One module per router (domain routers, `var.py`, `auth.py`, `billing.py`, `internal.py`, `trial.py`, `public_data.py`) | `api/routes/var.py:109`, `api/routes/auth.py:80` |
| `api/middleware/` | Bearer auth, API keys, rate limits, usage telemetry, trial lane limits | `api/middleware/auth.py:203`, `api/middleware/rate_limit.py:203` |
| `api/assistant/` | Gateway for the portal assistant's typed questions | `api/assistant/routes.py:71-87` |
| `api/tiers.py` | The single table of per-tier limits | `api/tiers.py:75-142` |
| `schemas/` | Pydantic request and response models, one module per domain | `schemas/var.py:38`, `schemas/limits.py:55` |
| `engine/` | Compute kernels and wrappers, one module per topic (for example `engine/var_models.py`, `engine/frtb.py`) | `engine/montecarlo.py:75` |
| `tasks/var_task.py` | The only Celery application and task found in `tasks/` | `tasks/var_task.py:267`, `tasks/var_task.py:358` |
| `storage/` | ORM models, sessions, S3 writer, Redis URL helper, job reconciler | `storage/models.py:40`, `storage/session.py:57`, `storage/reconcile.py:82` |
| `assistant/` | Prompts, graders and model client of the portal assistant (the module table is in its README) | `assistant/README.md:7-21` |
| `observability/` | Prometheus, Sentry, structlog set-up and redaction | `observability/setup.py:37-70` |
| `migrations/` | Alembic migrations `0001` to `0010` | `migrations/versions/0001_initial.py` |
| `pyvar-cdk/` | CDK app and stacks | `pyvar-cdk/app.py:37-238` |
| `portal/` | Static site served by the API process, including `portal/functions.json` | `main.py:284-286` |
| `pyvar-client/`, `plugins/mcp/` | Python client and MCP server wrapping the hosted API | `pyvar-client/pyvar_client/_client.py:41`, `plugins/mcp/README.md:1-9` |
| `tests/` | pytest suite; `testpaths = tests` | `pytest.ini:8` |

The README also lists `ui/app.py` as a Streamlit dashboard and `ingestion/` as a Polars/PyArrow loader
(`README.md:62`, `README.md:67`). `ingestion/loader.py` was read (`ingestion/loader.py:1-13`); `ui/app.py` was not,
so what the dashboard does is not determined from the source read for this page.

## Runtime components

![API process components](diagrams/components.svg)

![VaR job path components](diagrams/components-job.svg)

The edges come from imports and calls in the files named in each box. The first picture is the API process
(`main.py`); the second is the VaR job path, which crosses into the worker process (`worker.py`).

### The API process

`main.py` builds the app in `create_app()`:

1. Exception handler for request validation errors (`main.py:170`), observability set-up (`main.py:173`), Stripe
   secret resolution (`main.py:179`), usage middleware (`main.py:183`) and CORS (`main.py:196-201`).
2. Routers under the prefix `cfg.api_v1_prefix`, whose default is `/api/v1` (`config.py:29`): auth, billing and
   internal (`main.py:204-219`); `var_router` (`main.py:230`); the eight domain routers with
   `enforce_compute_rate_limit` as a router-level dependency (`main.py:231-242`); the trial router (`main.py:248`);
   the assistant router (`main.py:254`).
3. The public data router without a prefix (`main.py:259`), `/health` (`main.py:262-264`), the assistant answer
   bank at `/assistant/bank` (`main.py:271-275`), and finally the static portal mounted at `/`
   (`main.py:284-286`).

The portal mount is a subclass, `_PortalStaticMount`, that refuses to match reserved prefixes so a wrong-method call
to a real API route gets that route's own 405 or 404 rather than a static-file 404 (`main.py:78-99`).

The lifespan hook (`main.py:102-155`) refuses to run on the public default signing secret
(`main.py:107`, `config.py:555`), warms the Numba kernel with a tiny run (`main.py:112-117`), and, only when
`cfg.app_env` is in `HOSTED_ENVS` (`config.py:19`), warms the trial whitelist (`main.py:123-125`) and the submit path
(`main.py:130-132`) and starts the `var_jobs` reconciler as a background task (`main.py:137-145`).

### The worker process

`worker.py` imports the Celery app from `tasks/var_task.py` and starts a worker with concurrency taken from
`CELERY_CONCURRENCY` or the CPU count, a queue from `SQS_QUEUE_NAME` and a pool from `CELERY_WORKER_POOL`
(`worker.py:34-42`). The Celery app reads its broker and result backend from `CELERY_BROKER_URL` and
`CELERY_RESULT_BACKEND`, falling back to `cfg.redis_url` (`tasks/var_task.py:267-271`). Its settings include
one-task-at-a-time prefetch, late acknowledgement, requeue on a lost worker and child recycling after 100 tasks
(`tasks/var_task.py:281-291`). The README says SQS FIFO is the broker on AWS and Redis locally (`README.md:215`).

## Request paths

### Synchronous domain endpoints

Every domain endpoint follows one template: validate the request model, convert list fields to NumPy arrays, call the
engine function in the request handler, map input errors to HTTP 422 and wrap non-dict results as
`{"result": ...}` (`api/routes/market_risk.py:269-289`, error tuple at `api/routes/market_risk.py:258-266`). The
module header says it was generated by `scripts/gen_p3.py` and holds no business logic
(`api/routes/market_risk.py:1-7`). The call runs inside the async handler, so a long computation holds that worker's
event loop; `api/heavy.py` serialises the calls flagged `heavy` with a file lock so two workers of one API task
do not run two heavy calls at once (`api/heavy.py:1-18`, `api/heavy.py:43-63`, `api/heavy.py:93-101`). Per-request
size bounds are enforced by `CountLimits` model validators before any engine code runs (`schemas/limits.py:1-16`,
`schemas/limits.py:55`).

### Asynchronous VaR jobs

![VaR job sequence](diagrams/var-job-sequence.svg)

1. `POST /api/v1/var/compute` is wrapped by `cache_check(domain="var")` and depends on
   `enforce_compute_rate_limit` and `get_current_user` (`api/routes/var.py:260-281`). A cache hit answers 200 with the
   stored result and never reaches Celery (`api/routes/caching.py:135-165`).
2. The handler applies the tier's simulation cap and, where the tier has one, a monthly simulation quota
   (`api/routes/var.py:287-337`).
3. It inserts a `pending` `var_jobs` row before dispatch and answers 503 without dispatching if the insert fails
   (`api/routes/var.py:341-367`). If dispatch fails afterwards it marks the row `failure` and answers 503
   (`api/routes/var.py:370-401`).
4. It returns 202 with the task id (`api/routes/var.py:409-412`) after publishing a CloudWatch "kickstart" metric when
   running in ECS (`api/routes/var.py:149-178`).
5. The worker runs `run_monte_carlo_var`, optionally offloads a large result to S3, writes the terminal
   `var_jobs` update and publishes a Redis Pub/Sub marker (`tasks/var_task.py:392-450`). Failures retry up to
   `max_retries=2` and write the terminal failure row only once retries are exhausted (`tasks/var_task.py:358-363`,
   `tasks/var_task.py:461-475`).
6. `GET /api/v1/var/result/{task_id}` reads the Celery result backend in a thread pool and returns a
   `JobResultResponse` (`api/routes/var.py:463-533`). A WebSocket route, `WS /var/stream/{task_id}`, pushes the same
   result using a 60-second stream token minted by `POST /var/stream-token/{task_id}`
   (`api/routes/var.py:794-833`).

Each message gets its own SQS message group, the task id, so one waiting message does not block the queue
(`tasks/var_task.py:314-352`).

![VaR job states](diagrams/var-job-states.svg)

The states are the values written to
`var_jobs.status`. The reconciler marks rows that are still `pending` after `var_jobs_pending_timeout_seconds` as
`failure`, and a worker finishing later overwrites that mark (`storage/reconcile.py:47-79`,
`storage/reconcile.py:11-16`, `storage/reconcile.py:82-111`).

### The no-sign-up trial lane

`POST /trial/challenge`, `/trial/ticket` and `/trial/run/{function}` serve callers without an account
(`api/routes/trial.py:272`, `api/routes/trial.py:305`, `api/routes/trial.py:378`). A proof-of-work challenge yields a
72-hour ticket; `/run` runs one whitelisted function through the domain router's own endpoint coroutine, in one worker
thread per API task with a one-second deadline (`api/routes/trial.py:1-33`). The whitelist is the keys of
`api/trial_examples.json` (`api/trial_whitelist.py:29-34`); its docstring says 30 functions are on it
(`api/trial_whitelist.py:14-15`). The lane is excluded from the OpenAPI schema (`api/routes/trial.py:79`).

### The portal assistant

`POST /api/v1/assistant/ask` is open to anonymous callers and applies, in order, availability, an allowlist, the model
client, a concurrency slot and a per-caller quota (`api/assistant/routes.py:1-26`, `api/assistant/routes.py:74-87`).
The feature is off by default through `assistant_typed_enabled` (`api/assistant/routes.py:7-9`). The guarded answer
logic lives in `assistant/guardrails.py` (`assistant/README.md:19`).

## Cross-cutting rules

### Credentials and tiers

Three bearer credentials exist, all resolved by `get_current_user` (`api/middleware/auth.py:203-226`):

- A session JWT, 60 minutes by default (`config.py:33-34`, `api/middleware/auth.py:287-296`).
- A durable API key starting with `pyvar_`, stored only as a SHA-256 hash, with its resolved tier cached in Redis
  (`api/middleware/api_keys.py:46`, `api/middleware/api_keys.py:70-77`, `api/middleware/api_keys.py:1-27`).
- Short-lived special tokens distinguished by an `aud` claim: a stream token (`api/middleware/auth.py:46`,
  `api/middleware/auth.py:100-142`) and an admin token (`api/middleware/auth.py:48`, `api/middleware/auth.py:152-186`).

The tier table in `api/tiers.py` defines `free`, `pro`, `enterprise`, `internal`, `trial` and `education`
(`api/tiers.py:46`, `api/tiers.py:75-142`). Simulation caps are 10,000, 100,000 and 500,000 for free, pro and
enterprise (`api/tiers.py:81`, `api/tiers.py:90`, `api/tiers.py:99`). An unknown tier gets the free limits and a one-time
warning (`api/tiers.py:145-158`). The `education` tier only counts while `tier_expires_at` is in the future
(`api/tiers.py:161-187`).

### Rate limiting

`enforce_compute_rate_limit` is one account-wide bucket shared by every compute endpoint, built on the `limits`
library over Redis rather than per-endpoint decorators (`api/middleware/rate_limit.py:24-31`,
`api/middleware/rate_limit.py:203`). It fails open on a Redis error (`api/middleware/rate_limit.py:48-52`). Separate
dependencies cover public files, registration and the assistant (`api/middleware/rate_limit.py:268`,
`api/middleware/rate_limit.py:283`, `api/middleware/rate_limit.py:319`). The client IP used for per-IP limits is the
second-to-last `X-Forwarded-For` entry, which assumes the CloudFront-then-ALB path
(`api/middleware/rate_limit.py:35-47`, `api/middleware/rate_limit.py:133`).

### Usage telemetry and caching

`usage_tracking_middleware` records one `api_usage` row per `/api/v1` request in a background task after the response,
skipping failed trial-lane calls (`api/middleware/usage.py:1-25`, `api/middleware/usage.py:49-61`). Result caching is
keyed by a SHA-256 of the canonical request JSON under `pyvar:{domain}:` and every Redis error counts as a miss
(`api/routes/caching.py:94-98`, `api/routes/caching.py:101-116`).

### Failure posture

The code mixes fail-open and fail-closed choices deliberately, and says so in comments: rate limits, caching and
metrics fail open (`api/middleware/rate_limit.py:48-52`, `api/routes/caching.py:17-21`); the `var_jobs` submission
insert and the key store fail closed (`api/routes/var.py:39-49`, `api/middleware/api_keys.py:19-22`); the worker's
completion write is best-effort (`tasks/var_task.py:84-110`).

## Data model

![Data model](diagrams/data-model.svg)

Only `api_keys.user_id` is a foreign key
(`storage/models.py:179-181`). `var_jobs.user_id` and `billing_events.user_id` are plain strings that hold
`users.external_id` (`storage/models.py:219`, `storage/models.py:270-283`), so those links in the picture are
logical, not enforced. `var_jobs` and `billing_events` are described as audit logs kept six years and deleted only
by `api/audit_retention.py` (`storage/models.py:205-209`, `storage/models.py:264-268`); `api_usage` is described as
prunable telemetry (`storage/models.py:44-58`). The async engine (pool of 5, overflow 5) serves the API and a
separate synchronous engine (pool of 2) serves the worker (`storage/session.py:57-69`, `storage/session.py:93-108`).

## Deployment

![AWS stacks](diagrams/deployment.svg)

The boxes use the descriptions given to each stack in
`pyvar-cdk/app.py`: network (`pyvar-cdk/app.py:78-84`), data (`pyvar-cdk/app.py:86-94`), queue
(`pyvar-cdk/app.py:96-102`), compute (`pyvar-cdk/app.py:104-115`), API (`pyvar-cdk/app.py:135-147`), edge in
`us-east-1` (`pyvar-cdk/app.py:149-157`), pipeline and AMI (`pyvar-cdk/app.py:50-65`). The same file also declares SES,
alerts, observability, public-data, token-report and regional-WAF stacks (`pyvar-cdk/app.py:117-209`). The internals
of the stacks were not read for this page, so resource sizes and settings are not determined from the source here.

Locally, `docker-compose.yml` defines `pyvar-api`, `pyvar-api-dev`, `worker`, `redis`, `postgres` and an optional
`flower` service (`docker-compose.yml:34-192`). The `Dockerfile` builds a `builder` stage that precompiles the Numba
cache and a `runtime` stage used for both the API and the workers (`Dockerfile:8-14`, `Dockerfile:46`,
`Dockerfile:94-103`, `Dockerfile:109`). CI runs lint, a Bandit scan and tests on Python 3.11 and 3.12
(`.github/workflows/ci.yml:33`, `.github/workflows/ci.yml:64-80`, `.github/workflows/ci.yml:83-88`).

## Use cases

![Use cases (inferred)](diagrams/use-cases.svg)

This diagram is inferred from the routes in
`api/routes/` and the README's description of the hosted service (`README.md:25-30`); the source does not define use
cases as such.

## Not determined from the source

- The contents of `ui/app.py`, `pyvar-jupyter/`, `pyvar-local/`, `pyvar-full/`, `plugins/*/SKILL.md` and the CDK
  stack bodies were not read.
- The `docs/` directory (plans, retrospectives, measurements) was not read except where a code comment cites it; the
  figures quoted from comments, such as the 1 GiB task size in `api/heavy.py:5-6`, are the comments' claims.
- The engine functions' numerical correctness is not assessed here; the README itself says the output is "Not
  independently validated for regulatory use" (`README.md:20-21`).

## Sources

README.md
main.py
worker.py
config.py
pytest.ini
Dockerfile
docker-compose.yml
.github/workflows/ci.yml
api/heavy.py
api/tiers.py
api/trial_whitelist.py
api/middleware/auth.py
api/middleware/api_keys.py
api/middleware/rate_limit.py
api/middleware/usage.py
api/routes/var.py
api/routes/caching.py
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
engine/montecarlo.py
ingestion/loader.py
observability/setup.py
schemas/limits.py
schemas/var.py
storage/models.py
storage/reconcile.py
storage/session.py
tasks/var_task.py
pyvar-cdk/app.py
pyvar-client/pyvar_client/_client.py
plugins/mcp/README.md
