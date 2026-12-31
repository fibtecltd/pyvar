"""schemas/limits.py: upper bounds on the counts a request may carry (D9).

Reasoning (docs/stress/d9-uncapped-counts.md, docs/stress/d9-caps-measurement.md):
- Only `n_simulations` was capped (by tier, in the route). Thirty-four other counts in 32 request models (`n_steps`,
  `n_years`, `n_paths`, `n_scenarios`, `horizon` and grid sizes) had no bound, and the routes run the engine inside the API
  process: one request held the task's event loop for as long as it computed and, above about 1 GiB, the kernel killed the
  task (measured at the task's real limits: `n_paths=10,000,000` took the worker to 1,018 MB of 1,024 MB and it was killed).
- The bounds are enforced by a model validator, NOT by `Field(le=...)`: a `le` would appear in the OpenAPI schema as `maximum`,
  which changes `portal/functions.json` and so the record hash of the portal assistant's answer bank (a paid rebuild,
  CLAUDE.md section 3.6). Putting the limits into the catalogue and the bank is a later, deliberate change.
- A request above a limit is a 422 that names the count, its value and the limit, before any engine code runs and before the
  tier check. Every default of every model is inside its limits (tests/test_count_limits.py).
- Two kinds of limit: a cap on one count (`count_limits`) and a cap on the product of two (`cell_limits`), because memory
  grows with simulations times steps (about 16 to 22 bytes a cell) and, in the portfolio Monte Carlo, with simulations times
  horizon (about 95 bytes a cell).
"""

from __future__ import annotations

from typing import Any, ClassVar, TypeGuard

from pydantic import BaseModel, model_validator

MAX_PATHS = 1_000_000  # potential future exposure paths
MAX_SIMULATED_YEARS = 1_000_000  # operational-risk simulated years (the result is a few numbers)
MAX_COMPOUND_YEARS = 100_000  # the compound loss distribution lists its years: about 18 bytes each
MAX_SCENARIOS = 100_000  # the macro scenario generator lists its scenarios: about 61 bytes each
MAX_RESAMPLES = 1_000
MAX_OBSERVATIONS = 100_000  # synthetic sample size per resample
MAX_STEPS = 10_000  # time steps of one path, and tree depth
MAX_PORTFOLIO_HORIZON = 252  # one year of trading days
MAX_FORECAST_HORIZON = 10_000  # GARCH forecast periods (linear in the count, no simulation)
MAX_EM_ITERATIONS = 1_000
MAX_PROJECTION_YEARS = 100  # balance-sheet projection
MAX_PROJECTION_PERIODS = 1_000  # dynamic gap analysis
MAX_GRID = 1_000  # buckets, clusters, components, states, expiry and strike grids
MAX_ASSETS = 10_000

MONTE_CARLO_CELLS_LIGHT = 10_000_000  # simulations x steps: Asian and lookback, the cheapest kernels (about 100 MB, 0.7 s)
MONTE_CARLO_CELLS = (
    5_000_000  # simulations x steps: the other Monte Carlo derivatives (about 100 MB, up to 1.2 s)
)
LMM_CELLS = (
    2_000_000  # simulations x steps: LIBOR market model, about 50 bytes a cell (about 100 MB)
)
ROUGH_VOL_CELLS = 2_500_000  # simulations x steps: rough volatility (about 2 s at 0.5 vCPU)
PORTFOLIO_CELLS = 1_000_000  # simulations x horizon, portfolio Monte Carlo (about 90 MB)
RESAMPLE_CELLS = 2_500_000  # n_resamples x n_obs, resampled frontier (about 3 s at 0.5 vCPU)


def _whole(value: Any) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool)


class CountLimits(BaseModel):
    """A request model that refuses counts above their limits. Subclasses fill `count_limits` and `cell_limits`."""

    count_limits: ClassVar[dict[str, int]] = {}
    cell_limits: ClassVar[tuple[tuple[str, str, int], ...]] = ()
    heavy: ClassVar[bool] = (
        False  # its engine call runs one at a time across the task's workers (api/heavy.py)
    )

    @model_validator(mode="after")
    def _counts_within_limits(self) -> CountLimits:
        for name, limit in self.count_limits.items():
            value = getattr(self, name, None)
            if _whole(value) and value > limit:
                raise ValueError(f"{name} is {value:,}; at most {limit:,} is accepted")
        for first, second, limit in self.cell_limits:
            a, b = getattr(self, first, None), getattr(self, second, None)
            if _whole(a) and _whole(b) and a > 0 and b > 0 and a * b > limit:
                raise ValueError(
                    f"{first} x {second} is {a * b:,} ({a:,} x {b:,}); at most {limit:,} is accepted"
                )
        return self
