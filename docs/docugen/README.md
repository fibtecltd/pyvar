# pyvar documentation set

> **Source snapshot** (written by the pipeline, not by the model)
>
> - source: uploaded zip, SHA-256 31bc9d95c8071dd8662330ece812a185a06e3180a85a579bee001ac074f0158c
> - time taken: 2026-12-10T18:25:45Z
> - documents generated: 2026-12-10T18:50:12Z
> - generator release: 1.6.9
>
> These documents describe that snapshot only; the source may have changed since, and nothing here checks that the text is accurate.

This set documents the pyvar repository: a FastAPI service with a Numba/NumPy compute core, a Celery worker for
Monte Carlo VaR jobs, PostgreSQL and Redis storage, and AWS CDK deployment code. The repository's own README
introduces it as an "Open-source financial and risk management computation platform" (`README.md:3`); that sentence
is the project's description, not a statement about these pages.

## Contents

| Page | What it covers |
|---|---|
| [architecture-overview.md](architecture-overview.md) | Processes, stores, request paths, authentication and tiers, rate limiting, data model, deployment, with component, sequence, state, ER, deployment and use case diagrams |
| [api-reference.md](api-reference.md) | Routers and routes, request and response models for the routes that were read, credentials, status codes, tier limits, client libraries |
| [onboarding-guide.md](onboarding-guide.md) | Local set-up, migrations, checks that CI runs, reading order, how the project asks for changes, common surprises |

## Diagrams

Each diagram has its source and a rendered file side by side in `diagrams/`.

| Diagram | Source | Rendered |
|---|---|---|
| API process components | [components.puml](diagrams/components.puml) | [components.svg](diagrams/components.svg) |
| VaR job path components | [components-job.puml](diagrams/components-job.puml) | [components-job.svg](diagrams/components-job.svg) |
| VaR job sequence | [var-job-sequence.mmd](diagrams/var-job-sequence.mmd) | [var-job-sequence.svg](diagrams/var-job-sequence.svg) |
| VaR job states | [var-job-states.mmd](diagrams/var-job-states.mmd) | [var-job-states.svg](diagrams/var-job-states.svg) |
| Data model | [data-model.mmd](diagrams/data-model.mmd) | [data-model.svg](diagrams/data-model.svg) |
| AWS stacks | [deployment.puml](diagrams/deployment.puml) | [deployment.svg](diagrams/deployment.svg) |
| Use cases (inferred) | [use-cases.puml](diagrams/use-cases.puml) | [use-cases.svg](diagrams/use-cases.svg) |

## What was read, and what was not

Read for these pages: `main.py`, `worker.py`, `config.py` (only the fields cited), the API middleware, the VaR, auth,
trial, public-data and assistant routes, the billing and internal route modules (docstrings and decorators, not all
handler bodies), one domain router (`api/routes/market_risk.py`) as the template for the eight, `tasks/var_task.py`,
`engine/montecarlo.py`, `storage/`, the schemas named in the pages, `pyvar-cdk/app.py`, `Dockerfile`,
`docker-compose.yml`, the CI workflow, `README.md`, `CONTRIBUTING.md` and `assistant/README.md`.

Not read, or read only as a directory listing: `CLAUDE.md`, the `docs/` directory of the repository, the bodies of the
other seven domain routers and of nearly all engine modules, `ui/`, `portal/`, `pyvar-cdk/stacks/`,
`pyvar-jupyter/`, `pyvar-local/`, `pyvar-full/`, `plugins/` (except `plugins/mcp/README.md`), `scripts/` (except
`scripts/db.py`), and most of `tests/`. Statements in these pages about those areas rest on directory listings, file
names or the READMEs, and are marked where they appear.

No command from the repository was run; the pages describe what the files say. Claims the project makes about itself
(function counts, costs, validation status) are reported as the project's claims where they appear. Several points are
marked "not determined from the source" in the pages where the files read did not settle them.

## Conventions used in these pages

Citations are repository paths followed by a line or a range, for example `api/tiers.py:75-142`. A statement without
a citation rests on how several files fit together and says what it rests on. The pages do not claim that every
statement is cited.

## Sources

README.md
CONTRIBUTING.md
main.py
worker.py
config.py
Dockerfile
docker-compose.yml
.github/workflows/ci.yml
api/tiers.py
api/routes/var.py
api/routes/market_risk.py
assistant/README.md
tasks/var_task.py
storage/models.py
pyvar-cdk/app.py
