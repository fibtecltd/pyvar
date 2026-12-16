"""tests/test_cgroup_measure.py: the cgroup measurement script asks for exactly the limits (D9).

Reasoning (scripts/stress/cgroup_measure.py, docs/stress/d9-caps-measurement.md):
- The script's "at the cap" requests are computed from the models' own limits. This test checks that each of them is accepted
  by its model and that one more unit is refused, so a changed limit moves the measurement with it, and that every model flagged
  `heavy` has an entry, so a new heavy function cannot escape the measurement. Nothing here starts a server or needs root.
- scripts/stress/capped_app.py is not imported: it replaces a function of the usage middleware for the whole process.
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "stress"))

import cgroup_measure as cm  # noqa: E402


def one_more(func: str, counts):
    """The same request with one unit more where the limit bites."""
    cls = cm.model_of(func)
    if cls.cell_limits:
        first, second, _ = cls.cell_limits[0]
        a, b = counts
        return (a, b + 1)
    return counts + 1


@pytest.mark.parametrize("func", sorted(cm.FUNCS))
def test_the_request_at_the_cap_is_accepted_and_one_more_is_refused(func: str) -> None:
    cls = cm.model_of(func)
    counts, tier = cm.at_cap(func)
    build = cm.FUNCS[func][3]
    cls.model_validate(build(counts))
    with pytest.raises(ValidationError, match="at most"):
        cls.model_validate(build(one_more(func, counts)))
    assert tier in ("free", "pro")
    if tier == "free" and isinstance(counts, tuple):
        assert counts[0] <= 10_000  # the free tier's simulations
    if tier == "pro" and isinstance(counts, tuple):
        assert counts[0] <= cm.PRO_SIMULATIONS


@pytest.mark.parametrize("func", sorted(cm.FUNCS))
def test_the_warm_up_request_is_valid(func: str) -> None:
    cm.model_of(func).model_validate(cm.FUNCS[func][3](cm.SMALL[func]))


def test_every_heavy_model_is_in_the_measurement_and_only_those() -> None:
    heavy = set()
    for module in ("derivatives", "credit_risk", "operational", "market_risk", "portfolio", "alm"):
        schema = importlib.import_module(f"schemas.{module}")
        for name, cls in vars(schema).items():
            if isinstance(cls, type) and name.endswith("Request") and getattr(cls, "heavy", False):
                heavy.add((module, name.removesuffix("Request")))
    assert heavy == {(module, name) for module, name, _route, _body in cm.FUNCS.values()}


def test_the_scenarios_cover_three_at_once_for_each_function_and_six_at_once() -> None:
    names = [s["name"] for s in cm.scenarios("concurrent")]
    for func in cm.FUNCS:
        assert any(n.startswith(f"3 at once: {func} ") for n in names), func
    assert sum(1 for n in names if n.startswith("6 at once")) == 2
    for scenario in cm.scenarios("concurrent") + cm.scenarios("single"):
        for _label, func, _counts, tier in scenario["items"]:
            assert func in cm.FUNCS and tier in ("free", "pro")
    assert cm.scenarios("concurrent")[0]["items"] == []  # the idle baseline comes first


def test_it_says_so_and_stops_when_it_cannot_run(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cm.os, "geteuid", lambda: 1000)
    assert cm.main(["--set", "single"]) == 2
    assert "cannot run here: needs root" in capsys.readouterr().err


def test_the_launcher_replaces_only_the_usage_row_write() -> None:
    text = (ROOT / "scripts" / "stress" / "capped_app.py").read_text("utf-8")
    assert "usage._persist_usage = _no_usage_row" in text and "from main import app" in text
