# Onboarding guide

A path for a new contributor: what to install, how to run the stack, where to read first, how to change things and
what the project's own contributing rules say. Each step cites the file it comes from. The project's
`CONTRIBUTING.md` tells contributors to read `CLAUDE.md` in full first (`CONTRIBUTING.md:8-11`); `CLAUDE.md` was
not read for this guide, so rules that only it states are not covered here.

## 1. Know the shape of the system

Read [architecture-overview.md](architecture-overview.md) first, then [api-reference.md](api-reference.md). In short:

- `main.py` builds a FastAPI app; routers live in `api/routes/` (`main.py:158-288`).
- Domain endpoints call functions in `engine/` directly inside the request handler
  (`api/routes/market_risk.py:269-289`). Only VaR is queued: `api/routes/var.py` submits a Celery task defined in
  `tasks/var_task.py` (`api/routes/var.py:370-374`, `tasks/var_task.py:358-364`).
- Accounts, API keys, VaR job audit rows, billing events and usage rows are in PostgreSQL (`storage/models.py`).
  Redis holds the Celery result backend, the result cache and rate-limit counters.

## 2. Prerequisites

The README's quick start uses Python packages from `requirements.txt`, Docker for Redis and PostgreSQL and `pytest`
(`README.md:107-165`). CI runs on Python 3.11 and 3.12 (`.github/workflows/ci.yml:83-88`) and the `Dockerfile` base
image is Python 3.11 (`Dockerfile:44`). Heavy numerical packages (Numba, Ray, SciPy, QuantLib) are in
`requirements-heavy.txt` and are installed in their own layer in the image (`Dockerfile:72-77`); the README's own
instruction is a single `pip install -r requirements.txt` (`README.md:109-113`).

## 3. Run it locally

There are two routes in the repository.

### Route A: the README's step-by-step quick start (`README.md:107-177`)

1. Install dependencies: `pip install -r requirements.txt`.
2. Start Redis (`redis:7-alpine`) and PostgreSQL (`postgres:16-alpine`) containers (`README.md:118-124`).
3. Apply migrations: `python scripts/db.py upgrade` (`README.md:126-133`).
4. Generate fixture data with `ingestion.fixtures.generate_fixture_parquet` (`README.md:135-140`).
5. Start the API: `uvicorn main:app --reload --port 8000`; the interactive reference is served at `/docs`
   (`README.md:142-147`).
6. In a second terminal start the worker: `python worker.py` (`README.md:149-153`, `worker.py:33-43`).
7. Optionally start the Streamlit UI: `streamlit run ui/app.py` (`README.md:155-159`). `ui/app.py` was not read.

### Route B: Docker Compose (`docker-compose.yml:1-29`)

The compose file defines `pyvar-api` (port 8000, health check on `/health`), `pyvar-api-dev` (hot reload, profile
`dev`), `worker`, `redis`, `postgres` and `flower` (profile `monitoring`) (`docker-compose.yml:34-192`). It expects an
external Docker network named `pyvar_net` created beforehand, and the file's own header gives the commands to start the
stack and to run migrations (`docker-compose.yml:17-28`, `docker-compose.yml:198-202`). The services read a `.env` file
(`docker-compose.yml:41`); copy it from `.env.example`, which lists these variable names: `APP_ENV`, `JWT_SECRET`,
`POSTGRES_DSN`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`,
`AWS_DEFAULT_REGION`, `S3_BUCKET`, `S3_ENDPOINT_URL`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `SENTRY_DSN`,
`STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET` and `STRIPE_PRICE_ID_PRO` (`.env.example:5-32`). Set your own value for
`JWT_SECRET`: the lifespan hook refuses to start a hosted environment on the public default secret
(`main.py:106-107`, `config.py:555`).

Which settings exist and their defaults are in the `Settings` class (`config.py:22`); the file is long and was read
only for the fields cited in these pages.

### Local behaviour to expect

- Several start-up tasks run only when `app_env` is one of `dev`, `staging`, `prod` or `production`
  (`config.py:19`, `main.py:123-145`), so a local run skips the trial-lane warm-up, the submit-path warm-up and the
  `var_jobs` reconciler.
- The Numba kernel is compiled on start-up with a tiny run (`main.py:112-117`), and the Docker image precompiles
  its cache at build time (`Dockerfile:83-103`).
- Local broker and result backend are Redis; on AWS the README says SQS FIFO is the broker (`README.md:215`).
  `worker.py` reads the queue name from `SQS_QUEUE_NAME` and falls back to `celery` (`worker.py:40`).
- AWS calls (CloudWatch metrics, S3) are guarded: the kickstart metric is only sent when running in ECS
  (`api/routes/var.py:164-165`), job metrics swallow errors (`tasks/var_task.py:49-81`), and S3 can point to a
  local MinIO through `S3_ENDPOINT_URL` (`storage/s3.py:34-47`).

### Try a call

The quickest authenticated path described in the code is the email link flow, which needs SES in a hosted
environment and falls back to a log-only stub when the SES call fails (`api/routes/auth.py:13-22`). Two repository
scripts exist for minting credentials, `scripts/mint_api_key.py` and `scripts/mint_internal_token.py`; they were
listed but not read, so how they are used is not determined from the source.

## 4. Database migrations

`scripts/db.py` wraps Alembic with these commands: `upgrade`, `downgrade -1`, `revision "msg"`, `current`,
`history`, `check` and `sql` (`scripts/db.py:4-11`, `README.md:181-191`). Migrations are in `migrations/versions/`,
`0001_initial.py` to `0010_user_tier_expires_at.py`, and `alembic.ini` is at the repository root. The runtime uses
`asyncpg` for the API and `psycopg2` for the worker and for migrations (`storage/session.py:20-28`,
`storage/session.py:84-90`). `var_jobs`, `billing_events` and `api_keys` rows are never deleted by application code:
the models describe them as audit records (`storage/models.py:173-174`, `storage/models.py:205-209`).

## 5. Run the checks

The project's CI jobs (`.github/workflows/ci.yml`) are a reference for what a pull request must pass:

| Job | What it runs | Evidence |
|---|---|---|
| Lint & type check | `black --check --line-length 100 .`, `isort --check-only .`, `ruff check .` | `.github/workflows/ci.yml:33-61` |
| Security scan | `bandit -r . -ll -x tests/` | `.github/workflows/ci.yml:64-80` |
| Tests | `pytest -v --cov=. --cov-fail-under=80` on Python 3.11 and 3.12, with Redis and PostgreSQL services | `.github/workflows/ci.yml:83-139` |
| CDK synth | `cdk synth --context env=dev` with a dummy account | `.github/workflows/ci.yml:148-179` |
| Docker build | builds the `Dockerfile` without pushing | `.github/workflows/ci.yml:182-199` |

`pyproject.toml` sets the isort profile, a line length of 100 for black and the Bandit and mypy options
(`pyproject.toml:1-27`). `pytest.ini` sets `asyncio_mode = auto` and `testpaths = tests` (`pytest.ini:2-8`). The
repository also has a `.pre-commit-config.yaml`, which was not read.

The `tests/` directory has one `test_*.py` module per area, for example `tests/test_api.py`,
`tests/test_api_keys.py`, `tests/test_alm_irrbb.py` and many `tests/test_assistant_*.py` modules, plus
`tests/validation/` and `tests/security/` subdirectories (directory listing). The contributor rules for tests are in
`CONTRIBUTING.md`: engine tests do not mock engine functions; API tests use `httpx.AsyncClient` against
`create_app()` and mock Celery's `apply_async` and `AsyncResult`; no real AWS services are used; 80% coverage is the
minimum (`CONTRIBUTING.md:119-132`). Route modules for the eight domains are omitted from coverage because they are
auto-generated wrappers (`pyproject.toml:29-39`). A comment in `api/routes/var.py` notes that `tests/conftest.py` has an
autouse fixture that patches `api.middleware.rate_limit._limiter` (`api/routes/var.py:311-313`); that fixture file was
not read.

## 6. Where to read first

A suggested order, based on how a VaR request travels:

1. `main.py`: wiring and start-up.
2. `api/middleware/auth.py`, then `api/tiers.py`: who is calling and what they may do.
3. `api/middleware/rate_limit.py` (the module docstring explains the single account-wide quota).
4. `api/routes/var.py`, `tasks/var_task.py`, `engine/montecarlo.py`: the one asynchronous path.
5. `api/routes/market_risk.py` and `schemas/market_risk.py`: the template every domain route follows.
6. `storage/models.py`, `storage/session.py`, `storage/reconcile.py`: persistence.
7. `api/routes/trial.py` and `api/middleware/trial.py`, then `api/assistant/routes.py`: the two newer, guarded
   surfaces. `api/middleware/trial.py` was not read.

Most modules start with a "Reasoning" docstring that explains why the code is shaped as it is; those docstrings are
a good first read for each file.

## 7. Making a change

### Adding a risk function (the project's eight steps)

`CONTRIBUTING.md` lists eight steps (`CONTRIBUTING.md:27-38`):

1. Add the `@njit` kernel to `engine/`.
2. Add a public wrapper with type hints and a Google-style docstring.
3. Add Pydantic v2 request and response schemas in `schemas/`.
4. Add a Celery task in `tasks/`.
5. Add a FastAPI route in `api/routes/`.
6. Add engine tests.
7. Add API tests covering auth, validation and tier enforcement.
8. Update `CLAUDE.md` section 2 (repository layout).

Then regenerate the catalogue with `python3 scripts/generate_function_catalog.py` so `portal/functions.json` stays
accurate (`CONTRIBUTING.md:40-45`).

What the code shows differs from step 4: `tasks/` holds only `tasks/var_task.py`, and the eight domain routers call
engine functions inline without a Celery task (`api/routes/market_risk.py:269-289`). The domain route modules say
they were generated by `scripts/gen_p3.py` (`api/routes/market_risk.py:1-7`); that script was not read, so whether a
new function is added by editing it or by hand is not determined from the source. The trial lane's `registry()`
raises `RuntimeError` when a whitelisted name is not exactly one POST route (`api/routes/trial.py:117-138`), which
matters when a function is renamed.

If your request model has counts such as paths, steps or scenarios, subclass `CountLimits` so oversized requests get a
422 before the engine runs (`schemas/limits.py:55-60`). If the function is memory-heavy, flag the model `heavy` so its
engine call is serialised per API task (`api/heavy.py:16-17`, `api/heavy.py:84-101`).

### Numba rules (`CONTRIBUTING.md:49-74`)

Kernels are stateless, take float64 arrays, use `@njit(parallel=True, cache=True)` with `prange` for parallel loops,
receive pre-drawn random numbers and return only NumPy arrays; conversion to Python types happens in the wrapper.
`engine/montecarlo.py` is the worked example: `_draw_random_shocks` runs outside the JIT region and
`_simulate_paths` is the `@njit` kernel (`engine/montecarlo.py:21-72`).

### Regulatory changes

Code marked `[REGULATORY]` implements cited Basel, FRTB, MiFID II or EMIR requirements. The project asks for a `reg/*`
branch, a cited source, updated tests, a `CHANGELOG.md` entry and a second reviewer (`CONTRIBUTING.md:78-97`).

### Commit and PR conventions

Commit messages follow `type(scope): summary`; the PR checklist asks for black, isort, ruff, mypy and bandit to be
clean (`CONTRIBUTING.md:136-154`).

## 8. Things that surprise newcomers

- **One quota for every compute endpoint.** The daily limit is a single bucket keyed by account, not per route;
  the code comments count 386 endpoints, and the eight domain routers hold 385 `POST` routes besides
  `/var/compute` (`api/middleware/rate_limit.py:24-31`).
- **Redis outages do not stop requests.** Rate limits, the result cache and metrics fail open; the VaR audit insert and
  the API-key store fail closed (`api/middleware/rate_limit.py:48-52`, `api/routes/var.py:39-49`,
  `api/middleware/api_keys.py:19-22`).
- **Tiers come from one table.** Add a tier by adding a row in `api/tiers.py` and an entry in `KNOWN_TIERS`
  (`api/tiers.py:44-46`); the module docstring says a test fails until the two agree (`api/tiers.py:11-14`).
- **A tier must reach a token only via `effective_tier()`** (`api/tiers.py:161-169`).
- **Results are cached by request body.** Identical VaR requests may return 200 with `task_id` `"cached"`
  (`api/routes/caching.py:94-98`, `api/routes/caching.py:158-165`).
- **Wrong-method calls fall through to the portal** unless the path prefix is in `_RESERVED_PATH_PREFIXES`; add a new
  prefix there when you add a top-level router (`main.py:63-75`).
- **Do not hand-edit the assistant bank.** `assistant/README.md` says the bank is rebuilt by
  `python -m assistant.bank` and must never be edited by hand (`assistant/README.md:60`).
- **Secrets stay out of logs.** The API-key creation route logs only the key prefix (`api/routes/auth.py:397-398`).

## 9. Deployment pointers

The CDK app is in `pyvar-cdk/`; the README's commands are `cdk bootstrap` for two regions then
`cdk deploy pyvar-pipeline --context account=ACCOUNT` (`README.md:195-204`, `pyvar-cdk/app.py:1-15`). After that the
pipeline stack handles deploys on a push to the main branch (`pyvar-cdk/app.py:8-11`). Stack contents were not read.
Other published packages in the repository have their own CI workflows (`.github/workflows/pyvar-client-ci.yml`,
`.github/workflows/pyvar-jupyter-ci.yml`, `.github/workflows/pyvar-local-ci.yml`, `.github/workflows/plugins-ci.yml`);
those workflows were listed, not read.

## Not determined from the source

- The contents of `CLAUDE.md`, `.pre-commit-config.yaml`, `tests/conftest.py`, `scripts/gen_p3.py` and
  `api/middleware/trial.py`.
- Whether the README's quick-start commands run unchanged on a clean machine; no command was run.
- Required versions of Python packages: `requirements.txt` was not read.

## Sources

README.md
CONTRIBUTING.md
main.py
worker.py
config.py
pytest.ini
pyproject.toml
Dockerfile
docker-compose.yml
.env.example
.github/workflows/ci.yml
scripts/db.py
api/heavy.py
api/tiers.py
api/middleware/auth.py
api/middleware/api_keys.py
api/middleware/rate_limit.py
api/routes/var.py
api/routes/caching.py
api/routes/auth.py
api/routes/market_risk.py
api/routes/trial.py
api/assistant/routes.py
assistant/README.md
engine/montecarlo.py
schemas/limits.py
storage/models.py
storage/session.py
storage/s3.py
tasks/var_task.py
pyvar-cdk/app.py
