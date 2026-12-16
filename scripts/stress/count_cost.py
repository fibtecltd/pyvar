"""scripts/stress/count_cost.py: what one engine call costs, in seconds and memory, as one count grows (the D9 evidence).

Reasoning (docs/stress/d9-uncapped-counts.md):
- The request models of about 30 functions have a count (`n_paths`, `n_years`, `n_steps`, `horizon`, ...) with no upper
  bound, and the routes compare only `n_simulations` with the tier's cap. This script measures, for the engine function
  behind each, the wall time and the peak memory of one call as that count goes up by factors of ten, so that a cap is
  chosen from numbers and can be checked again after it is added.
- It calls the ENGINE directly, in this process's own children, and sends nothing anywhere: no network, no API, no
  database. Every point runs in its own process with an address-space limit and a time limit, after a small warm-up call
  (so the Numba compile is not in the figure); a point that fails or times out ends that case's ladder.
- The figures are those of the machine that runs it. The API task is 0.5 vCPU and 1024 MiB (pyvar-cdk/config.py): a
  parallel kernel is slower there, and a call above 1024 MiB is killed by the kernel instead of raising MemoryError.

Usage (repo root, the application's environment variables as CI sets them):
    python scripts/stress/count_cost.py [--only asian,pfe] [--out d9.json] [--seconds 60] [--gb 10]
"""

from __future__ import annotations

import argparse
import json
import os
import resource
import subprocess  # nosec B404
import sys
from pathlib import Path

CASES = {
    # name: (module, function, fixed kwargs expression, count field, ladder)
    "pfe n_paths": (
        "engine.credit_ccr",
        "potential_future_exposure_pfe",
        "dict(initial_value=0.0, volatility=0.2, time_steps=np.array([0.25,0.5,1.0,2.0]))",
        "n_paths",
        [10**5, 10**6, 10**7, 10**8],
    ),
    "lda n_years": (
        "engine.oprisk_lda",
        "loss_distribution_approach_lda",
        "dict(annual_event_counts=np.random.default_rng(0).poisson(10,20), loss_amounts=np.random.default_rng(1).lognormal(8,1,200))",
        "n_years",
        [10**6, 10**7, 10**8],
    ),
    "compound n_years": (
        "engine.oprisk_lda",
        "compound_loss_distribution",
        "dict(frequency_lambda=10.0, severity_mu=8.0, severity_sigma=1.0)",
        "n_years",
        [10**6, 10**7, 10**8],
    ),
    "macro n_scenarios": (
        "engine.stress",
        "macro_scenario_generator",
        "dict(factor_cov=np.array([[1.0,0.3,0.1],[0.3,1.0,0.2],[0.1,0.2,1.0]]))",
        "n_scenarios",
        [10**6, 10**7, 10**8],
    ),
    "resampled n_obs": (
        "engine.portfolio_optimisation",
        "resampled_efficient_frontier",
        "dict(mean_returns=np.array([0.05,0.07,0.06,0.04]), cov_matrix=np.diag([0.04,0.05,0.03,0.02]), n_resamples=50)",
        "n_obs",
        [10**4, 10**5, 10**6],
    ),
    "resampled n_resamples": (
        "engine.portfolio_optimisation",
        "resampled_efficient_frontier",
        "dict(mean_returns=np.array([0.05,0.07,0.06,0.04]), cov_matrix=np.diag([0.04,0.05,0.03,0.02]), n_obs=250)",
        "n_resamples",
        [10**3, 10**4, 10**5],
    ),
    "asian n_steps @10k sims": (
        "engine.deriv_options_exotic",
        "asian_option_pricer",
        "dict(spot=100.0, strike=100.0, rate=0.02, sigma=0.2, tau=1.0, n_simulations=10000)",
        "n_steps",
        [10**3, 10**4, 10**5, 10**6],
    ),
    "lsm n_steps @10k sims": (
        "engine.deriv_options_exotic",
        "american_option_lsm",
        "dict(spot=100.0, strike=100.0, rate=0.02, sigma=0.2, tau=1.0, n_simulations=10000)",
        "n_steps",
        [10**3, 10**4, 10**5],
    ),
    "binomial n_steps": (
        "engine.deriv_options_vanilla",
        "binomial_tree_option_pricer",
        "dict(spot=100.0, strike=100.0, rate=0.02, sigma=0.2, tau=1.0)",
        "n_steps",
        [10**3, 10**4, 10**5, 10**6],
    ),
    "hull_white n_steps @10k sims": (
        "engine.deriv_short_rate",
        "hull_white_short_rate_model",
        "dict(r0=0.03, kappa=0.1, sigma=0.01, maturity=2.0, n_simulations=10000)",
        "n_steps",
        [10**3, 10**4, 10**5],
    ),
    "rbergomi n_steps @10k sims": (
        "engine.deriv_stoch_vol",
        "rough_volatility_rbergomi_model",
        "dict(spot=100.0, strike=100.0, rate=0.02, tau=1.0, n_simulations=10000)",
        "n_steps",
        [10**2, 10**3, 10**4],
    ),
    "mc_portfolio horizon @10k sims": (
        "engine.portfolio_risk",
        "monte_carlo_portfolio_simulation",
        "dict(weights=np.array([0.25]*4), mean_returns=np.full(4,0.0005), cov_matrix=np.diag([1e-4]*4), n_simulations=10000)",
        "horizon",
        [10**3, 10**4, 10**5],
    ),
}

CHILD = r"""
import sys, json, time, resource, importlib
import numpy as np
mod, fn, fixed, field, value = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], int(sys.argv[5])
f = getattr(importlib.import_module(mod), fn)
kw = eval(fixed)
small = {"n_paths":1000,"n_years":1000,"n_scenarios":1000,"n_obs":100,"n_resamples":3,"n_steps":20,"horizon":5}[field]
f(**kw, **{field: small})                       # warm-up (Numba compile)
t = time.perf_counter(); f(**kw, **{field: value}); dt = time.perf_counter() - t
print(json.dumps({"s": round(dt,2), "rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024)}))
"""

ROOT = Path(__file__).resolve().parents[2]


def run(case: str, value: int, limit_s: int, limit_gb: int) -> dict[str, object]:
    """One point: {"s", "rss_mb"}, or {"timeout_s"}, or {"error"} (the last line of the child's traceback)."""
    mod, fn, fixed, field, _ = CASES[case]

    def limit() -> None:
        resource.setrlimit(resource.RLIMIT_AS, (limit_gb << 30, limit_gb << 30))

    try:
        done = subprocess.run(  # nosec B603
            [sys.executable, "-c", CHILD, mod, fn, fixed, field, str(value)],
            capture_output=True,
            text=True,
            timeout=limit_s,
            preexec_fn=limit,  # noqa: PLW1509
            cwd=ROOT,
            env={**os.environ, "PYTHONPATH": str(ROOT)},
        )
    except subprocess.TimeoutExpired:
        return {"timeout_s": limit_s}
    if done.returncode != 0:
        return {"error": (done.stderr.strip().splitlines() or ["?"])[-1][:90]}
    return dict(json.loads(done.stdout.strip().splitlines()[-1]))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument(
        "--only", default="", help="comma list: run the cases whose name contains one"
    )
    parser.add_argument("--out", help="write the numbers here (JSON)")
    parser.add_argument("--seconds", type=int, default=60, help="time limit of one point")
    parser.add_argument("--gb", type=int, default=10, help="address-space limit of one point, GiB")
    args = parser.parse_args(argv)
    only = [o for o in args.only.split(",") if o]
    out: dict[str, dict[int, dict[str, object]]] = {}
    for case, (_, _, _, field, ladder) in CASES.items():
        if only and not any(o in case for o in only):
            continue
        out[case] = {}
        for value in ladder:
            result = run(case, value, args.seconds, args.gb)
            out[case][value] = result
            print(f"{case:<34}{field}={value:<11,}{result}", flush=True)
            if "timeout_s" in result or "error" in result:
                break
    if args.out:
        Path(args.out).write_text(json.dumps(out, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
