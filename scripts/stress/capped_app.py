"""scripts/stress/capped_app.py: the real application without a database, for scripts/stress/cgroup_measure.py.

`uvicorn capped_app:app` serves `main:app` with the usage-row write replaced by a no-op (as scripts/trial_weight_bench.py
does), so the API task's own routes, limits and middleware run with no database and no AWS.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import api.middleware.usage as usage  # noqa: E402


async def _no_usage_row(*_args: object, **_kwargs: object) -> None:
    return None


usage._persist_usage = _no_usage_row  # type: ignore[attr-defined]

from main import app  # noqa: E402, F401
