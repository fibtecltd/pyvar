"""tests/test_heavy_slot.py: the heavy engine calls of one API task run one at a time (api/heavy.py, D9).

Reasoning:
- Two overlapping heavy calls (one per uvicorn worker) took the task to 710 to 756 MB under its real limits; the lock makes
  them take turns. These tests pin what the lock must do: exclude across threads and across real processes, release when the
  function raises, and let the call run when the lock file cannot be opened. They also fail when a model flagged `heavy` has an
  engine call that is not wrapped, so a new heavy function cannot be added without the lock.
"""

from __future__ import annotations

import fcntl
import importlib
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from api import heavy

ROOT = Path(__file__).resolve().parents[1]
MODULES = ("derivatives", "credit_risk", "operational", "market_risk", "portfolio", "alm")
HEAVY_MODELS = {
    "derivatives": {
        "AmericanOptionLsm",
        "AsianOptionPricer",
        "BermudanOptionPricer",
        "CoxIngersollRossModel",
        "HullWhiteShortRateModel",
        "LmmBgmRateModel",
        "LookbackOptionPricer",
        "RoughVolatilityRbergomiModel",
        "VasicekInterestRateModel",
    },
    "credit_risk": {"PotentialFutureExposurePfe"},
    "operational": {
        "AdvancedMeasurementApproachAma",
        "CompoundLossDistribution",
        "LossDistributionApproachLda",
        "MonteCarloOpriskCapital",
        "ScenarioAnalysisOprisk",
    },
    "market_risk": {"MacroScenarioGenerator"},
    "portfolio": {"MonteCarloPortfolioSimulation", "ResampledEfficientFrontier"},
    "alm": set(),
}


@pytest.fixture
def lock_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    path = str(tmp_path / "heavy.lock")
    monkeypatch.setattr(heavy, "get_settings", lambda: SimpleNamespace(heavy_lock_path=path))
    return path


def lock_is_free(path: str) -> bool:
    fd = os.open(path, os.O_CREAT | os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False
    finally:
        os.close(fd)


def test_the_wrapper_passes_arguments_and_results_through_and_keeps_the_name(
    lock_file: str,
) -> None:
    def price(spot: float, *, rate: float) -> dict[str, float]:
        """doc"""
        return {"value": spot * rate}

    wrapped = heavy.serialised(price)
    assert wrapped(100.0, rate=0.5) == {"value": 50.0}
    assert wrapped.__name__ == "price" and wrapped.__doc__ == "doc" and wrapped.__wrapped__ is price


def test_the_lock_is_held_during_the_call_and_released_after_it_and_after_an_exception(
    lock_file: str,
) -> None:
    seen: list[bool] = []

    def inside() -> None:
        seen.append(lock_is_free(lock_file))

    heavy.serialised(inside)()
    assert seen == [False] and lock_is_free(lock_file)

    def boom() -> None:
        raise ValueError("engine input error")

    with pytest.raises(ValueError, match="engine input error"):
        heavy.serialised(boom)()
    assert lock_is_free(lock_file)


def test_two_threads_never_run_a_serialised_call_at_the_same_time(lock_file: str) -> None:
    spans: list[tuple[float, float]] = []

    def work() -> None:
        start = time.monotonic()
        time.sleep(0.15)
        spans.append((start, time.monotonic()))

    wrapped = heavy.serialised(work)
    threads = [threading.Thread(target=wrapped) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    spans.sort()
    assert len(spans) == 3
    for (_, first_end), (second_start, _) in zip(spans, spans[1:]):
        assert second_start >= first_end - 0.005


def test_two_processes_take_turns_on_the_same_lock_file(tmp_path: Path) -> None:
    path = str(tmp_path / "shared.lock")
    code = (
        "import sys, time\n"
        f"sys.path.insert(0, {str(ROOT)!r})\n"
        "from api import heavy\n"
        f"with heavy.heavy_slot({path!r}):\n"
        "    start = time.time(); time.sleep(0.4); print(start, time.time())\n"
    )
    env = {**os.environ, "APP_ENV": "test", "JWT_SECRET": "x"}
    procs = [
        subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, env=env)
        for _ in range(2)
    ]
    spans = sorted(tuple(float(x) for x in p.communicate(timeout=60)[0].split()) for p in procs)
    assert len(spans) == 2 and all(p.returncode == 0 for p in procs)
    assert spans[1][0] >= spans[0][1] - 0.02, spans


def test_a_lock_file_that_cannot_be_opened_does_not_stop_the_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad = str(tmp_path / "missing-directory" / "heavy.lock")
    monkeypatch.setattr(heavy, "get_settings", lambda: SimpleNamespace(heavy_lock_path=bad))
    monkeypatch.setattr(heavy, "_warned", False)
    assert heavy.serialised(lambda: "ran")() == "ran"
    assert heavy._warned is True


def test_the_names_and_the_flagged_models_are_the_published_ones() -> None:
    assert heavy.snake("AsianOptionPricerRequest") == "asian_option_pricer"
    assert heavy.snake("Dv01Pv01BucketedRequest") == "dv01_pv01_bucketed"
    assert heavy.snake("PotentialFutureExposurePfeRequest") == "potential_future_exposure_pfe"
    for module in MODULES:
        schema = importlib.import_module(f"schemas.{module}")
        flagged = {
            name.removesuffix("Request")
            for name, cls in vars(schema).items()
            if isinstance(cls, type) and name.endswith("Request") and getattr(cls, "heavy", False)
        }
        assert flagged == HEAVY_MODELS[module], module
        for name in flagged:
            assert getattr(
                schema, f"{name}Request"
            ).count_limits, name  # a heavy model is a limited one


@pytest.mark.parametrize("module", [m for m in MODULES if HEAVY_MODELS[m]])
def test_every_flagged_models_engine_call_is_wrapped_in_its_route_module(module: str) -> None:
    routes = importlib.import_module(f"api.routes.{module}")
    schema = importlib.import_module(f"schemas.{module}")
    aliases = heavy.heavy_engine_names(schema)
    assert len(aliases) == len(HEAVY_MODELS[module])
    for alias in aliases:
        function = getattr(routes, alias, None)
        assert function is not None, f"{module} has no {alias}"
        assert hasattr(function, "__wrapped__"), f"{module}.{alias} is not serialised"
