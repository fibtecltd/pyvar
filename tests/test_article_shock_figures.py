"""tests/test_article_shock_figures.py -- the published pictures of the six IRRBB shocks match the engine.

Reasoning:
- Two Medium articles and docs/plugin-examples.md print the change in economic value under the six shocks. They showed
  the long-rate shock of 2016 until the default became the one in force (225 basis points for the US dollar), and no
  test noticed. Here the printed numbers are compared with the engine, on each article's own bank.
"""

from __future__ import annotations

import base64
import json
import re
from pathlib import Path

import numpy as np

from engine.alm_ftp import alm_stress_test
from engine.alm_nii_eve import eve_sensitivity_analysis

ROOT = Path(__file__).resolve().parent.parent
PUB = ROOT / "docs" / "publications"


def test_the_domain_examples_chart_matches_the_engine() -> None:
    result = eve_sensitivity_analysis(
        np.array([15e6, 25e6, -10e6, 40e6, -20e6, 30e6]),
        np.array([0.25, 1.0, 2.0, 5.0, 10.0, 20.0]),
        np.array([0.035, 0.037, 0.039, 0.042, 0.044, 0.045]),
    )
    chart = (PUB / "assets/diagrams/domain-examples-alm-eve-shocks.svg").read_text("utf-8")
    article = (PUB / "pyvar-domain-examples-medium-article.md").read_text("utf-8")
    page = (PUB / "medium-ready/pyvar-domain-examples-medium-article.html").read_text("utf-8")
    for name, change in result["delta_eve"].items():
        label = f"{'-' if change < 0 else '+'}${abs(change) / 1e6:.2f}m"
        assert re.search(rf"{name} at {re.escape(label)}", article), name
        assert re.search(rf"{name} at {re.escape(label)}", page), name
        assert label.replace("-", "\N{MINUS SIGN}") in chart, name


def test_the_plugin_examples_document_matches_the_engine() -> None:
    result = alm_stress_test(
        np.array([-400e6, -250e6, -100e6, 150e6, 350e6, 300e6, 250e6]),
        np.array([0.5, 1, 2, 3, 5, 7, 10]),
        np.array([0.035, 0.036, 0.037, 0.038, 0.040, 0.041, 0.042]),
        900e6,
        parallel_bps=200,
    )
    text = (ROOT / "docs" / "plugin-examples.md").read_text("utf-8")
    block = re.search(r'\{\s+"worst_case_eve".*?\n\}', text, re.S)
    assert block is not None
    printed = json.loads(block.group(0))["scenario_results"]
    assert printed.keys() == result["scenario_results"].keys()
    for name, change in result["scenario_results"].items():
        assert abs(printed[name] - change) < 0.01, name


def test_the_paste_ready_pages_hold_the_current_pictures() -> None:
    for page, picture in (
        ("pyvar-domain-examples", "diagrams/domain-examples-alm-eve-shocks.jpg"),
        ("pyvar-plugin-examples", "plugin-examples/plugin-examples-irrbb-shocks.png"),
    ):
        html = (PUB / "medium-ready" / f"{page}-medium-article.html").read_text("utf-8")
        assert base64.b64encode((PUB / "assets" / picture).read_bytes()).decode() in html, page
