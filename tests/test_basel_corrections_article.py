"""tests/test_basel_corrections_article.py — the Basel corrections article says what the engine does.

Reasoning:
- docs/publications/pyvar-basel-corrections-medium-article.md prints zones, metrics and changes in economic value, and a
  code block a reader is told to run. Here the block is run and its output compared with the printed one, and every row
  of both tables is compared with the engine, so a later change to either calculation fails until the article is updated.
- The zones "before" come from old_zone() in scripts/generate_basel_article_figure.py, the rule the engine used until
  2 January 2027. The chart uses the same function and the same simulated desks.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import re
from pathlib import Path
from types import ModuleType

import numpy as np
import pytest

from engine.alm_nii_eve import eve_sensitivity_analysis
from engine.reg_frtb import frtb_pl_attribution_test

ROOT = Path(__file__).resolve().parents[1]
PUB = ROOT / "docs" / "publications"
TEXT = (PUB / "pyvar-basel-corrections-medium-article.md").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def figure() -> ModuleType:
    """The figure's script, for its simulated desks and the old rule (it imports no plotting library)."""
    path = ROOT / "scripts" / "generate_basel_article_figure.py"
    spec = importlib.util.spec_from_file_location("generate_basel_article_figure", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def signed(number: float, form: str) -> str:
    """A number with its sign, written as the article writes it (a real minus sign)."""
    return format(number, form).replace("-", "\N{MINUS SIGN}")


def test_the_code_block_prints_what_the_article_shows(figure) -> None:
    code = re.search(r"```python\n(.*?)```\s+```text\n(.*?)```", TEXT, re.S)
    assert code is not None
    out = io.StringIO()
    names: dict[str, object] = {}
    with contextlib.redirect_stdout(out):
        exec(code.group(1), names)  # noqa: S102  # nosec B102 - the article's own block
    assert out.getvalue() == code.group(2)

    desk, models = figure.desks()
    for name, model in models.items():
        zone, corr, ks = names["pla_zone"](model, desk)  # type: ignore[operator]
        ours = frtb_pl_attribution_test(model, desk)
        assert (zone, round(corr, 6), round(ks, 6)) == (
            ours["zone"],
            ours["spearman_corr"],
            ours["ks_statistic"],
        ), name


def test_the_article_code_agrees_with_the_engine_on_the_limits() -> None:
    names: dict[str, object] = {}
    block = re.search(r"```python\n(.*?)```", TEXT, re.S)
    assert block is not None
    with contextlib.redirect_stdout(io.StringIO()):
        exec(block.group(1), names)  # noqa: S102  # nosec B102 - the article's own block
    rng = np.random.default_rng(5)
    zones = set()
    for _ in range(300):
        desk = rng.normal(0, 1, 260)
        model = rng.uniform(0.7, 1.4) * desk + rng.normal(rng.uniform(0, 0.3), 0.6, 260)
        zone = names["pla_zone"](model, desk)[0]  # type: ignore[operator]
        assert zone == frtb_pl_attribution_test(model, desk)["zone"]
        zones.add(zone)
    assert zones == {"green", "amber", "red"}


def test_the_table_of_desks(figure) -> None:
    desk, models = figure.desks()
    labels = {
        "follows": "The model follows the desk",
        "opposite": "The model moves against the desk",
        "always too high": "The model is 300,000 too high every day",
        "moves too large": "The model's moves are 22% too large",
    }
    for name, model in models.items():
        now = frtb_pl_attribution_test(model, desk)
        corr = signed(now["spearman_corr"], "+.3f")
        before = figure.old_zone(model, desk)
        row = f"| {labels[name]} | {corr} | {now['ks_statistic']:.3f} | {before} | {now['zone']} |"
        assert row in TEXT


def test_the_table_of_shocks_is_the_tutorials_bank() -> None:
    page = (ROOT / "docs" / "tutorials" / "alm-irrbb-six-shocks.md").read_text(encoding="utf-8")
    times = np.array([0.5, 1, 2, 3, 5, 7, 10])
    rates = np.array([0.030, 0.031, 0.032, 0.033, 0.034, 0.035, 0.036])
    net = np.array([-190.0, 20, 110, 90, 80, 50, 40]) * 1_000_000
    before = eve_sensitivity_analysis(net, times, rates, long_bps=150)["delta_eve"]
    now = eve_sensitivity_analysis(net, times, rates)["delta_eve"]
    for name in ("steepener", "flattener"):
        row = f"| {name.title()} | {signed(before[name], '+,.0f')} | {signed(now[name], '+,.0f')} |"
        assert row in TEXT
        assert f"{now[name]:,.0f}" in page
    assert min(now, key=lambda k: now[k]) == min(before, key=lambda k: before[k]) == "parallel_up"
    assert signed(now["parallel_up"], ",.0f") in TEXT


def test_the_images_and_the_repository_links_exist() -> None:
    images = re.findall(r"!\[[^\]]+\]\(\./([^)]+)\)", TEXT)
    assert images[0] == "assets/basel-corrections/hero-1400x788.jpg"
    assert all((PUB / image).is_file() for image in images)
    links = re.findall(r"github\.com/fibtecltd/pyvar/blob/master/([^)#]+)\)", TEXT)
    assert links and all((ROOT / link).exists() for link in links)
