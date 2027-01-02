#!/usr/bin/env python3
"""scripts/generate_basel_article_figure.py — the pictures of the Basel corrections article, except its hero.

Reasoning:
- Every number drawn is computed here: the simulated desks use the article's own seed, "Now" is what the engine returns,
  and the shock table is the ALM tutorial's bank run through the engine. A picture cannot say something the code does not.
- "Before" is the rule the engine used until 2 January 2027, kept here as the few lines it was. Nothing else may use it.
- tests/test_basel_corrections_article.py reads desks(), old_zone(), zone_rows() and shock_rows() too, and holds the alt
  texts and the article's code block to the same numbers.
- Medium drops markdown tables, so the two tables are pictures (build_medium_html.draw_table, as in the other articles).
  Files are numbered in reading order, and captions are text in the article, never drawn here. What each file shows is in
  docs/publications/pyvar-basel-corrections-image-briefs.md.
- matplotlib is a tooling dependency of this script only:  pip install matplotlib

Usage (repo root, app dependencies installed):
    python scripts/generate_basel_article_figure.py
"""

from __future__ import annotations

import argparse
import sys
import textwrap
from pathlib import Path
from typing import Any

import numpy as np
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine.alm_nii_eve import eve_sensitivity_analysis  # noqa: E402
from engine.reg_frtb import frtb_pl_attribution_test  # noqa: E402

OUT = ROOT / "docs" / "publications" / "assets" / "basel-corrections"
INK, MUTED, GRID, SLATE = "#1f1e1d", "#5f6b73", "#e4e8ea", "#4c6b7a"
PAPER, NAVY, ORANGE, BLUE = "#fbfbf9", "#0d2654", "#d2541b", "#2a6ea3"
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


def signed(number: float, form: str) -> str:
    """A number written as the article writes it, with a real minus sign."""
    return format(number, form).replace("-", "\N{MINUS SIGN}")


def zone_rows() -> list[list[str]]:
    """The table of the four desks: correlation, KS, zone before, zone now."""
    labels = {
        "follows": "The model follows the desk",
        "opposite": "The model moves against the desk",
        "always too high": "The model is 300,000 too high every day",
        "moves too large": "The model's moves are 22% too large",
    }
    desk, models = desks()
    rows = []
    for name, model in models.items():
        now = frtb_pl_attribution_test(model, desk)
        corr, ks = signed(now["spearman_corr"], "+.3f"), f"{now['ks_statistic']:.3f}"
        rows.append([labels[name], corr, ks, old_zone(model, desk), now["zone"]])
    return rows


def shock_rows() -> tuple[list[list[str]], str]:
    """The steepener and flattener of the ALM tutorial's bank at 150 and 225 bp, and its worst case."""
    times = np.array([0.5, 1, 2, 3, 5, 7, 10])
    rates = np.array([0.030, 0.031, 0.032, 0.033, 0.034, 0.035, 0.036])
    net = np.array([-190.0, 20, 110, 90, 80, 50, 40]) * 1_000_000
    before = eve_sensitivity_analysis(net, times, rates, long_bps=150)["delta_eve"]
    now = eve_sensitivity_analysis(net, times, rates)["delta_eve"]
    rows = [
        [name.title(), signed(before[name], "+,.0f"), signed(now[name], "+,.0f")]
        for name in ("steepener", "flattener")
    ]
    return rows, signed(min(now.values()), ",.0f")


def plot() -> Any:
    """matplotlib's pyplot, set up for these pictures (imported here so that the test does not need it)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams["font.family"] = ["Liberation Sans", "DejaVu Sans"]
    return plt


NUMBERS = (
    (
        "\N{MINUS SIGN}0.97",
        "the correlation of a model that moves against its desk: now red",
        ORANGE,
    ),
    ("250", "trading days read by the P&L attribution test, the most recent ones", BLUE),
    ("225", "basis points: the US dollar long-rate shock in force since January 2026", SLATE),
)
CHECKS = (
    (
        "Basel's own examples",
        "The shocks reproduce the worked examples printed in the standard.",
        BLUE,
    ),
    (
        "Both sides of every limit",
        "The zones are tested at the last possible value on each side.",
        ORANGE,
    ),
    (
        "A separate calculation",
        "The expected values are worked out on their own, never by pyvar.",
        SLATE,
    ),
)


def draw_cards(
    path: Path, title: str, cards: tuple[tuple[str, str, str], ...], size: float
) -> Path:
    """A heading and three white cards, each with a coloured bar, a headline and a sentence."""
    from matplotlib.patches import FancyBboxPatch, Rectangle

    plt = plot()
    fig = plt.figure(figsize=(14, 5.2), facecolor=PAPER)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set(xlim=(0, 1400), ylim=(520, 0))
    ax.axis("off")
    ax.text(70, 88, title, size=27, weight="bold", color=NAVY, va="center")
    for k, (head, body, colour) in enumerate(cards):
        x = 70 + k * 430
        box = FancyBboxPatch(
            (x, 155), 400, 295, boxstyle="round,pad=0,rounding_size=14", fc="white", ec="#dfe3e8"
        )
        ax.add_patch(box)
        ax.add_patch(Rectangle((x + 30, 188), 64, 8, fc=colour, ec="none"))
        ax.text(x + 30, 258, head, size=size, weight="bold", color=NAVY, va="center")
        for n, line in enumerate(textwrap.wrap(body, 29)):
            ax.text(x + 30, 335 + 36 * n, line, size=17.5, color=MUTED, va="baseline")
    fig.savefig(path, dpi=200, facecolor=PAPER)
    plt.close(fig)
    return path


def draw_headline(path: Path, number: str, body: str, colour: str) -> Path:
    """One number in large type with its line, for a social post."""
    from matplotlib.patches import Rectangle

    plt = plot()
    fig = plt.figure(figsize=(12, 6.75), facecolor=PAPER)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set(xlim=(0, 1200), ylim=(675, 0))
    ax.axis("off")
    ax.add_patch(Rectangle((90, 100), 110, 12, fc=colour, ec="none"))
    ax.text(82, 275, number, size=130, weight="bold", color=NAVY, va="center")
    for n, line in enumerate(textwrap.wrap(body, 42)):
        ax.text(90, 450 + 56 * n, line, size=30, color=MUTED, va="baseline")
    ax.text(90, 610, "pyvar.com", size=20, weight="bold", color=colour, va="center")
    fig.savefig(path, dpi=200, facecolor=PAPER)
    plt.close(fig)
    return path


def draw_tables(out: Path) -> list[Path]:
    """The two tables, in the look of the other articles' tables."""
    from build_medium_html import Measurer, draw_table

    zones, shocks = out / "basel-04-four-desks.png", out / "basel-05-long-shock.png"
    header = ["Simulated desk", "Correlation", "KS", "Before", "Now"]
    shares = [0.45, 0.16, 0.11, 0.14, 0.14]
    draw_table(
        Measurer(), header, zone_rows(), "Four simulated desks, before and now", shares, zones
    )
    header = ["Shock", "Long rate 150 bp", "Long rate 225 bp"]
    title = "Change in economic value"
    draw_table(Measurer(), header, shock_rows()[0], title, [0.34, 0.33, 0.33], shocks)
    return [zones, shocks]


def draw_desks(out: Path) -> Path:
    """Draw the two desks side by side, each with its zone before and now."""
    plt = plot()
    desk, models = desks()
    fig, axes = plt.subplots(1, 2, figsize=(14, 7.88), sharey=True)
    fig.subplots_adjust(left=0.07, right=0.975, top=0.70, bottom=0.12, wspace=0.08)
    fig.text(0.07, 0.925, "The sign now decides the zone", size=29, weight="bold", color=INK)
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
    path = out / "basel-03-opposite-desk.png"
    fig.savefig(path, dpi=200, facecolor="white")
    plt.close(fig)
    return path


def main() -> None:
    """Write every picture."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--out", default=str(OUT), help="folder for the PNGs")
    out = Path(parser.parse_args().out)
    out.mkdir(parents=True, exist_ok=True)
    written = [
        draw_cards(
            out / "basel-02-three-numbers.png", "By the book, in three numbers", NUMBERS, 52
        ),
        draw_desks(out),
        *draw_tables(out),
        draw_cards(out / "basel-06-three-checks.png", "Checked against the source", CHECKS, 21),
    ]
    for name, (number, body, colour) in zip(
        ("minus-097", "250-days", "225-bp"), NUMBERS, strict=True
    ):
        written.append(draw_headline(out / f"basel-card-{name}.png", number, body, colour))
    for path in written:
        print("wrote", path)


if __name__ == "__main__":
    main()
