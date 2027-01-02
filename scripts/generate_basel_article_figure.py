#!/usr/bin/env python3
"""scripts/generate_basel_article_figure.py — the header figure of the Basel corrections article.

Reasoning:
- The figure shows the first two simulated desks of docs/publications/pyvar-basel-corrections-medium-article.md: a model
  that follows its desk, and the same model with its sign reversed. The data is built here with the article's own seed,
  and "Now" is what the engine returns, so the picture cannot say something the function does not.
- "Before" is the rule the engine used until 2 January 2027, kept here as the few lines it was. Nothing else may use it.
- tests/test_basel_corrections_article.py reads desks() and old_zone() too, so the article's table, its code block and
  this figure are held to the same numbers.
- matplotlib is a tooling dependency of this script only:  pip install matplotlib

Usage (repo root, app dependencies installed):
    python scripts/generate_basel_article_figure.py
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine.reg_frtb import frtb_pl_attribution_test  # noqa: E402

OUT = ROOT / "docs" / "publications" / "assets" / "basel-corrections"
INK, MUTED, GRID, SLATE = "#1f1e1d", "#5f6b73", "#e4e8ea", "#4c6b7a"
ZONE_FILL = {"green": "#2e7d4f", "amber": "#b7791f", "red": "#b3372b"}


def desks() -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """The article's simulated desk P&L and the model P&L of its four cases."""
    rng = np.random.default_rng(2026)
    desk = rng.normal(0, 1_000_000, 250)
    model = desk + rng.normal(0, 250_000, 250)
    return desk, {
        "follows": model,
        "opposite": -model,
        "always too high": model + 300_000,
        "moves too large": model * 1.22,
    }


def old_zone(rtpl: np.ndarray, hpl: np.ndarray) -> str:
    """The zone pyvar returned before 2 January 2027: not the published test."""
    corr = abs(float(stats.spearmanr(rtpl, hpl).statistic))
    ratio = float(np.std(rtpl) / np.std(hpl))
    if corr >= 0.80 and 0.8 <= ratio <= 1.2:
        return "green"
    if corr >= 0.70 and 0.6 <= ratio <= 1.5:
        return "amber"
    return "red"


def draw(out: Path) -> Path:
    """Draw the two desks side by side, each with its zone before and now."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams["font.family"] = ["Liberation Sans", "DejaVu Sans"]
    desk, models = desks()
    fig, axes = plt.subplots(1, 2, figsize=(14, 7.88), sharey=True)
    fig.subplots_adjust(left=0.07, right=0.975, top=0.70, bottom=0.12, wspace=0.08)
    fig.text(
        0.07, 0.925, "Our test gave both desks a green light", size=29, weight="bold", color=INK
    )
    fig.text(
        0.07,
        0.875,
        "FRTB P&L attribution test. Each dot is one of 250 simulated days, in millions.",
        size=16,
        color=MUTED,
    )
    panels = (("follows", "The model follows the desk"), ("opposite", "The model moves against it"))
    for ax, (key, title) in zip(axes, panels, strict=True):
        model = models[key]
        now = frtb_pl_attribution_test(model, desk)
        ax.axhline(0, color=GRID, lw=1.5, zorder=0)
        ax.axvline(0, color=GRID, lw=1.5, zorder=0)
        ax.scatter(
            desk / 1e6, model / 1e6, s=52, color=SLATE, alpha=0.75, edgecolor="white", linewidth=0.8
        )
        ax.set(xlim=(-4.4, 4.4), ylim=(-4.4, 4.4), xticks=range(-4, 5, 2), yticks=range(-4, 5, 2))
        ax.tick_params(length=0, labelsize=13, colors=MUTED)
        ax.spines[:].set_visible(False)
        ax.set_xlabel("P&L from full revaluation", size=15, color=MUTED, labelpad=8)
        ax.text(0, 1.115, title, transform=ax.transAxes, size=19, weight="bold", color=INK)
        corr = f"Correlation {now['spearman_corr']:+.2f}".replace("-", "\N{MINUS SIGN}")
        ax.text(0, 1.045, corr, transform=ax.transAxes, size=16, color=MUTED)
        for x, label, zone in ((0.44, "Before", old_zone(model, desk)), (0.74, "Now", now["zone"])):
            ax.text(x, 1.045, label, transform=ax.transAxes, size=16, color=MUTED)
            ax.text(
                x + (0.135 if label == "Before" else 0.095),
                1.047,
                zone,
                transform=ax.transAxes,
                size=15,
                weight="bold",
                color="white",
                bbox={"boxstyle": "round,pad=0.3", "fc": ZONE_FILL[zone], "ec": "none"},
            )
    axes[0].set_ylabel("P&L the risk model predicts", size=15, color=MUTED, labelpad=8)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "opposite-desk.png"
    fig.savefig(path, dpi=100, facecolor="white")
    return path


def main() -> None:
    """Write the figure."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--out", default=str(OUT), help="folder for the PNG")
    print("wrote", draw(Path(parser.parse_args().out)))


if __name__ == "__main__":
    main()
