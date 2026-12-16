#!/usr/bin/env python3
"""scripts/stress/cgroup_measure.py: the API task's heavy calls under the task's own limits (D9).

Reasoning (docs/stress/d9-caps-measurement.md):
- The API task is 0.5 vCPU and 1 GiB with two uvicorn workers (pyvar-cdk/config.py, Dockerfile). To say what the limits of
  schemas/limits.py cost, this runs the real application (scripts/stress/capped_app.py: no database) with the Dockerfile's
  uvicorn flags and MALLOC_ARENA_MAX inside a cgroup of exactly those limits (memory 1 GiB with no swap, CPU quota 50 ms in
  every 100 ms), warms every route it will use on both workers, then sends the requests of a scenario at the same moment and
  records the answers, the wall time and the cgroup's peak anonymous memory (`total_rss`, sampled every 30 ms).
- Every scenario starts a fresh server, so one scenario's leftover memory cannot count against the next. The counts "at the cap"
  are computed from the models' own limits (count_limits and cell_limits), so the script cannot drift from them.
- It needs root, Linux cgroup v1 (memory and cpu controllers) and redis-server on localhost:6379. It talks only to the server it
  starts, on 127.0.0.1. Where it cannot run it says so and exits 2.

Usage (repo root, as root):
    python scripts/stress/cgroup_measure.py --set concurrent      # three at once at the caps, mixed sets, six at once
    python scripts/stress/cgroup_measure.py --set single          # one request per fresh server, net of the idle baseline
    python scripts/stress/cgroup_measure.py --set concurrent --only asian,lsm --out measured.json
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import os
import shutil
import subprocess  # nosec B404
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

MEM = Path("/sys/fs/cgroup/memory/pyvartest")
CPU = Path("/sys/fs/cgroup/cpu/pyvartest")
PORT = 8130
BASE = f"http://127.0.0.1:{PORT}"
LIMIT_BYTES = 1 << 30  # api_memory_mb = 1024
CPU_QUOTA_US, CPU_PERIOD_US = 50_000, 100_000  # api_cpu = 512 (0.5 vCPU)
PRO_SIMULATIONS = 100_000  # the pro tier's cap (api/tiers.py)

COV3 = [[1.0, 0.3, 0.1], [0.3, 1.0, 0.2], [0.1, 0.2, 1.0]]
DIAG4 = [[1e-4 if i == j else 0.0 for j in range(4)] for i in range(4)]
COUNTS = [8, 11, 9, 12, 10, 7, 13, 9, 10, 11, 8, 12, 9, 10, 11, 8, 9, 10, 12, 11]
LOSSES = [round(2000 + 37.3 * ((i * 7919) % 211), 2) for i in range(200)]
OPTION = {"spot": 100.0, "strike": 100.0, "rate": 0.02, "sigma": 0.2, "tau": 1.0}
RATE = {"r0": 0.03, "kappa": 0.5, "theta": 0.04, "sigma": 0.1, "maturity": 2.0}
FREQ = {"frequency_lambda": 10.0, "severity_mu": 8.0, "severity_sigma": 1.0}


def pair(sims: int, steps: int, **extra: Any) -> dict[str, Any]:
    return {"n_simulations": sims, "n_steps": steps, **extra}


# name -> (module, model, route, body(counts)); counts is an int, or (simulations, steps or horizon)
FUNCS: dict[str, tuple[str, str, str, Callable[[Any], dict[str, Any]]]] = {
    "asian": (
        "derivatives",
        "AsianOptionPricer",
        "/api/v1/derivatives/asian_option_pricer",
        lambda c: {**OPTION, **pair(*c)},
    ),
    "lookback": (
        "derivatives",
        "LookbackOptionPricer",
        "/api/v1/derivatives/lookback_option_pricer",
        lambda c: {**OPTION, **pair(*c)},
    ),
    "lsm": (
        "derivatives",
        "AmericanOptionLsm",
        "/api/v1/derivatives/american_option_lsm",
        lambda c: {**OPTION, **pair(*c)},
    ),
    "bermudan": (
        "derivatives",
        "BermudanOptionPricer",
        "/api/v1/derivatives/bermudan_option_pricer",
        lambda c: {**OPTION, **pair(*c)},
    ),
    "hw": (
        "derivatives",
        "HullWhiteShortRateModel",
        "/api/v1/derivatives/hull_white_short_rate_model",
        lambda c: {**RATE, **pair(*c)},
    ),
    "cir": (
        "derivatives",
        "CoxIngersollRossModel",
        "/api/v1/derivatives/cox_ingersoll_ross_model",
        lambda c: {**RATE, **pair(*c)},
    ),
    "vasicek": (
        "derivatives",
        "VasicekInterestRateModel",
        "/api/v1/derivatives/vasicek_interest_rate_model",
        lambda c: {**RATE, **pair(*c)},
    ),
    "lmm": (
        "derivatives",
        "LmmBgmRateModel",
        "/api/v1/derivatives/lmm_bgm_rate_model",
        lambda c: {
            "forward_rates": [0.03, 0.032, 0.034, 0.036],
            "vols": [0.2] * 4,
            "tenor": 0.5,
            "horizon": 2.0,
            **pair(*c),
        },
    ),
    "rbergomi": (
        "derivatives",
        "RoughVolatilityRbergomiModel",
        "/api/v1/derivatives/rough_volatility_rbergomi_model",
        lambda c: {"spot": 100.0, "strike": 100.0, "rate": 0.02, "tau": 1.0, **pair(*c)},
    ),
    "mcport": (
        "portfolio",
        "MonteCarloPortfolioSimulation",
        "/api/v1/portfolio/monte_carlo_portfolio_simulation",
        lambda c: {
            "weights": [0.25] * 4,
            "mean_returns": [0.0005] * 4,
            "cov_matrix": DIAG4,
            "n_simulations": c[0],
            "horizon": c[1],
        },
    ),
    "resampled": (
        "portfolio",
        "ResampledEfficientFrontier",
        "/api/v1/portfolio/resampled_efficient_frontier",
        lambda c: {
            "mean_returns": [0.05, 0.07, 0.06, 0.04],
            "cov_matrix": DIAG4,
            "n_resamples": c[0],
            "n_obs": c[1],
        },
    ),
    "pfe": (
        "credit_risk",
        "PotentialFutureExposurePfe",
        "/api/v1/credit-risk/potential_future_exposure_pfe",
        lambda n: {
            "initial_value": 0.0,
            "volatility": 0.2,
            "time_steps": [0.25, 0.5, 1.0, 2.0],
            "n_paths": n,
        },
    ),
    "lda": (
        "operational",
        "LossDistributionApproachLda",
        "/api/v1/operational/loss_distribution_approach_lda",
        lambda n: {"annual_event_counts": COUNTS, "loss_amounts": LOSSES, "n_years": n},
    ),
    "ama": (
        "operational",
        "AdvancedMeasurementApproachAma",
        "/api/v1/operational/advanced_measurement_approach_ama",
        lambda n: {"annual_event_counts": COUNTS, "loss_amounts": LOSSES, "n_years": n},
    ),
    "mcopr": (
        "operational",
        "MonteCarloOpriskCapital",
        "/api/v1/operational/monte_carlo_oprisk_capital",
        lambda n: {**FREQ, "n_years": n},
    ),
    "scenario": (
        "operational",
        "ScenarioAnalysisOprisk",
        "/api/v1/operational/scenario_analysis_oprisk",
        lambda n: {**FREQ, "n_years": n},
    ),
    "compound": (
        "operational",
        "CompoundLossDistribution",
        "/api/v1/operational/compound_loss_distribution",
        lambda n: {**FREQ, "n_years": n},
    ),
    "macro": (
        "market_risk",
        "MacroScenarioGenerator",
        "/api/v1/market-risk/macro_scenario_generator",
        lambda n: {"factor_cov": COV3, "n_scenarios": n},
    ),
}
SMALL: dict[str, Any] = {name: (100, 5) for name in FUNCS}
SMALL.update(
    {
        "resampled": (3, 100),
        "pfe": 1000,
        "lda": 1000,
        "ama": 1000,
        "mcopr": 1000,
        "scenario": 1000,
        "compound": 1000,
        "macro": 1000,
    }
)


def model_of(func: str) -> Any:
    module, name, _route, _body = FUNCS[func]
    return getattr(importlib.import_module(f"schemas.{module}"), f"{name}Request")


def at_cap(func: str) -> tuple[Any, str]:
    """The counts exactly at the model's limits, and the tier that may send them."""
    cls = model_of(func)
    if cls.cell_limits:
        first, second, cells = cls.cell_limits[0]
        if first == "n_simulations":
            return (
                PRO_SIMULATIONS,
                min(cells // PRO_SIMULATIONS, *(cls.count_limits.get(second, cells),)),
            ), "pro"
        return (50, cells // 50), "free"  # n_resamples x n_obs
    return next(iter(cls.count_limits.values())), "free"


def scenarios(which: str) -> list[dict[str, Any]]:
    def item(label: str, func: str) -> list[Any]:
        counts, tier = at_cap(func)
        return [label, func, counts, tier]

    def several(name: str, funcs: list[str]) -> dict[str, Any]:
        return {"name": name, "items": [item(chr(97 + i), f) for i, f in enumerate(funcs)]}

    idle: dict[str, Any] = {"name": "idle (two warmed workers)", "items": []}
    if which == "single":
        return [idle] + [several(f"one {f} at its cap", [f]) for f in FUNCS]
    return (
        [idle]
        + [several(f"3 at once: {f} at its cap", [f] * 3) for f in FUNCS]
        + [
            several("3 at once: asian + lookback + portfolio MC", ["asian", "lookback", "mcport"]),
            several("3 at once: asian + lsm + portfolio MC", ["asian", "lsm", "mcport"]),
            several("3 at once: rbergomi + resampled + macro", ["rbergomi", "resampled", "macro"]),
            several(
                "6 at once: 2 asian, 2 lookback, 2 lmm",
                ["asian", "asian", "lookback", "lookback", "lmm", "lmm"],
            ),
            several(
                "6 at once: 2 asian, 2 lsm, 2 portfolio MC",
                ["asian", "asian", "lsm", "lsm", "mcport", "mcport"],
            ),
        ]
    )


# ── the cgroup and the server ──────────────────────────────────────────────────────────────────────────────────────


def need_cgroup_v1() -> str | None:
    if os.geteuid() != 0:
        return "needs root"
    if not (Path("/sys/fs/cgroup/memory").is_dir() and Path("/sys/fs/cgroup/cpu").is_dir()):
        return "needs cgroup v1 with the memory and cpu controllers"
    if shutil.which("redis-server") is None and not _redis_up():
        return "needs a redis-server on localhost:6379"
    return None


def _redis_up() -> bool:
    import socket

    try:
        with socket.create_connection(("127.0.0.1", 6379), timeout=1):
            return True
    except OSError:
        return False


def set_limits() -> None:
    for directory in (MEM, CPU):
        directory.mkdir(exist_ok=True)
    (MEM / "memory.limit_in_bytes").write_text(str(LIMIT_BYTES))
    try:
        (MEM / "memory.memsw.limit_in_bytes").write_text(str(LIMIT_BYTES))  # no swap, as on Fargate
    except OSError:
        pass
    (CPU / "cpu.cfs_period_us").write_text(str(CPU_PERIOD_US))
    (CPU / "cpu.cfs_quota_us").write_text(str(CPU_QUOTA_US))


def server_env() -> dict[str, str]:
    return {
        **os.environ,
        "APP_ENV": "test",
        "JWT_SECRET": "measure",
        "CELERY_BROKER_URL": "redis://localhost:6379/0",
        "REDIS_URL": "redis://localhost:6379/0",
        "MALLOC_ARENA_MAX": "2",  # the Dockerfile sets it
        "PYTHONPATH": f"{ROOT}:{ROOT / 'scripts' / 'stress'}",
    }


class Server:
    def start(self) -> None:
        import httpx

        set_limits()
        command = (
            f"echo $$ > {MEM}/cgroup.procs; echo $$ > {CPU}/cgroup.procs; exec {sys.executable} -m uvicorn capped_app:app "
            f"--host 127.0.0.1 --port {PORT} --workers 2 --loop uvloop --http httptools --no-access-log"
        )
        self.proc = subprocess.Popen(  # nosec B603 B607
            ["bash", "-c", command],
            env=server_env(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(240):
            try:
                if httpx.get(f"{BASE}/health", timeout=5).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(1)
        raise RuntimeError("the server did not start")

    def stop(self) -> None:
        subprocess.run(["pkill", "-f", "uvicorn capped_app"], check=False)  # nosec B603 B607
        time.sleep(1.5)
        self.proc.poll()


class Sampler(threading.Thread):
    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.peak_rss = 0
        self.alive = True

    def run(self) -> None:
        while self.alive:
            for line in (MEM / "memory.stat").read_text().splitlines():
                if line.startswith("total_rss "):
                    self.peak_rss = max(self.peak_rss, int(line.split()[1]))
            time.sleep(0.03)


def token(user: str, tier: str) -> str:
    os.environ.update({"APP_ENV": "test", "JWT_SECRET": "measure"})
    from api.middleware.auth import create_access_token

    return create_access_token(user_id=user, tier=tier)


async def fire(items: list[list[Any]], small: bool = False) -> list[dict[str, Any]]:
    import httpx

    async def one(client: Any, index: int, item: list[Any]) -> dict[str, Any]:
        label, func, counts, tier = item
        route, build = FUNCS[func][2], FUNCS[func][3]
        started = time.monotonic()
        try:
            user = f"m{index}-{label}-{uuid.uuid4().hex[:8]}"  # a fresh user each time: no tier rate limit is hit
            response = await client.post(
                route,
                json=build(
                    SMALL[func] if small else tuple(counts) if isinstance(counts, list) else counts
                ),
                headers={"Authorization": f"Bearer {token(user, 'enterprise' if small else tier)}"},
            )
            return {
                "label": label,
                "status": response.status_code,
                "s": round(time.monotonic() - started, 1),
            }
        except httpx.HTTPError as exc:
            return {
                "label": label,
                "status": 0,
                "s": round(time.monotonic() - started, 1),
                "error": type(exc).__name__,
            }

    async with httpx.AsyncClient(base_url=BASE, timeout=240.0) as client:
        return list(await asyncio.gather(*(one(client, i, it) for i, it in enumerate(items))))


def run_scenario(scenario: dict[str, Any], server: Server) -> dict[str, Any]:
    server.stop()
    server.start()
    for func in sorted({item[1] for item in scenario["items"]}):
        for _ in range(4):  # one at a time, so that both workers compile every kernel
            asyncio.run(fire([["warm", func, SMALL[func], "enterprise"]], small=True))
    (MEM / "memory.max_usage_in_bytes").write_text("0")
    sampler = Sampler()
    sampler.start()
    started = time.monotonic()
    results = asyncio.run(fire(scenario["items"])) if scenario["items"] else []
    wall = round(time.monotonic() - started, 1)
    time.sleep(0.4)
    sampler.alive = False
    sampler.join()
    return {
        "scenario": scenario["name"],
        "wall_s": wall,
        "peak_rss_mb": round(sampler.peak_rss / 1048576),
        "peak_usage_mb": round(int((MEM / "memory.max_usage_in_bytes").read_text()) / 1048576),
        "answers": sorted({r["status"] for r in results}),
        "results": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--set", choices=("concurrent", "single"), default="concurrent")
    parser.add_argument(
        "--only", default="", help="comma list: run the scenarios whose name contains one of these"
    )
    parser.add_argument("--out", help="write the rows here (JSON)")
    args = parser.parse_args(argv)
    problem = need_cgroup_v1()
    if problem:
        print(f"cannot run here: {problem}", file=sys.stderr)
        return 2
    if not _redis_up():
        subprocess.run(
            ["redis-server", "--daemonize", "yes", "--save", "", "--appendonly", "no"], check=True
        )  # nosec B603 B607
        time.sleep(1)
    wanted = [w for w in args.only.split(",") if w]
    server, rows = Server(), []
    try:
        for scenario in scenarios(args.set):
            if wanted and not any(w in scenario["name"] for w in wanted) and scenario["items"]:
                continue
            row = run_scenario(scenario, server)
            rows.append(row)
            print(
                f"{row['scenario']:<58} wall {row['wall_s']:>5}s  peak {row['peak_rss_mb']:>4} MB  answers {row['answers']}",
                flush=True,
            )
    finally:
        server.stop()
    if args.out:
        Path(args.out).write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
