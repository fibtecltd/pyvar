"""tests/test_basel_corrections_article.py — the Basel corrections article says what the engine does.

Reasoning:
- docs/publications/pyvar-basel-corrections-medium-article.md prints zones, metrics and changes in economic value, and a
  code block a reader is told to run. Here the block is run and its output compared with the printed one. Both tables are
  pictures, so their alt texts are compared with the engine: a later change to either calculation fails until the article
  and its pictures are updated.
- The drafting rules the article follows are held too: no internal reference, no markdown table, pictures numbered in
  reading order with a caption as text, one blank line between blocks and a divider before each section.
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


PICTURE = re.compile(r'^!\[(?P<alt>[^\]]+)\]\(\./(?P<file>\S+) "(?P<caption>[^"]+)"\)$', re.M)


def alt_of(name: str) -> str:
    """The alt text of the picture whose file name ends with `name`."""
    return next(m["alt"] for m in PICTURE.finditer(TEXT) if m["file"].endswith(name))


def test_the_code_block_prints_what_the_article_shows(figure) -> None:
    code = re.search(r"```python\n(.*?)```\s+It prints:\s+```text\n(.*?)```", TEXT, re.S)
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
    rows = figure.zone_rows()
    assert len(rows) == 4
    alt = alt_of("four-desks.png")
    assert all(f"{row[0]}: {', '.join(row[1:])}." in alt for row in rows)
    assert rows[1][1] == "\N{MINUS SIGN}0.967" and "\N{MINUS SIGN}0.97" in alt_of("hero.png")


def test_the_table_of_shocks_is_the_tutorials_bank(figure) -> None:
    page = (ROOT / "docs" / "tutorials" / "alm-irrbb-six-shocks.md").read_text(encoding="utf-8")
    rows, worst = figure.shock_rows()
    alt = alt_of("long-shock.png")
    for name, before, now in rows:
        assert f"{name}: {before}, {now}." in alt
        assert now.lstrip("+\N{MINUS SIGN}") in page
    assert f"the parallel rise, at {worst}, under either size" in TEXT
    bank = (np.array([-190.0, 20, 110, 90, 80, 50, 40]) * 1_000_000, [0.5, 1, 2, 3, 5, 7, 10])
    rates = np.array([0.030, 0.031, 0.032, 0.033, 0.034, 0.035, 0.036])
    for size in (150, 225):
        shocks = eve_sensitivity_analysis(bank[0], np.array(bank[1]), rates, long_bps=size)
        assert min(shocks["delta_eve"], key=lambda k: shocks["delta_eve"][k]) == "parallel_up"


def test_the_pictures_are_numbered_captioned_and_listed_in_the_brief() -> None:
    brief = (PUB / "pyvar-basel-corrections-image-briefs.md").read_text(encoding="utf-8")
    pictures = list(PICTURE.finditer(TEXT))
    assert len(pictures) == TEXT.count("![") == 6
    for number, picture in enumerate(pictures, start=1):
        path = PUB / picture["file"]
        assert path.name.startswith(f"basel-{number:02d}-") and path.suffix == ".png"
        assert path.is_file() and f"`{path.name}`" in brief
    page = (PUB / "medium-ready" / "pyvar-basel-corrections-medium-article.html").read_text("utf-8")
    assert page.count("<figcaption>") == 6


def test_the_article_keeps_to_the_drafting_rules() -> None:
    prose = re.sub(r"```.*?```", "CODE", TEXT, flags=re.S)
    assert "|---" not in prose
    for internal in ("/pull/", "/blob/", "tests/", "docs/", "scripts/", "not yet"):
        assert internal not in prose, internal
    lines = prose.splitlines()
    for before, after in zip(lines, lines[1:], strict=False):
        if before.strip() and after.strip():
            assert before.startswith("- ") and after.startswith("- "), after
    blocks = [line for line in lines if line.strip()]
    for before, after in zip(blocks, blocks[1:], strict=False):
        assert not after.startswith("## ") or before == "---", after
