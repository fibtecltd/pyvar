# By the book: two pyvar calculations, checked against the Basel text

*We read the published standard paragraph by paragraph, beside the code. The P&L attribution test and the interest rate shocks now follow it, and a few lines of Python let you try the test on your own numbers.*

![A presenter holding an open rulebook points at a traffic light showing red, beside a Pyvar scientific calculator whose display reads P&L attribution test, correlation −0.97, red. Two screens show the model rising while the desk falls. The banner reads: By the Book. Checked Against the Basel Text.](./assets/basel-corrections/basel-01-hero.png "The model goes up, the desk goes down, and the light is red.")

---

## Two calculations, one source

[pyvar.com](https://www.pyvar.com) is an [open-source](https://github.com/fibtecltd/pyvar) REST API with 385 risk functions. Over the holidays we took two of its regulatory calculations and read them beside the text Basel publishes: the P&L attribution test, and the six interest rate shocks.

Both changed as a result, and both changes are live. Here is what each one does now, how we checked it, and who should run their numbers again.

![Three numbers. Minus 0.97: the correlation of a model that moves against its desk, now red. 250: the trading days the attribution test reads. 225: the US dollar long-rate shock, in basis points, in force since January 2026.](./assets/basel-corrections/basel-02-three-numbers.png "The two calculations in three numbers.")

---

## A model has to move with its desk

Banks that use internal models for market risk show, desk by desk, that the model explains the desk's profit and loss. The P&L attribution test compares two daily series: the P&L the risk model predicts, and the P&L from fully revaluing the same positions. Green is a pass. Amber costs a capital surcharge. Red takes the desk off the internal model.

Basel's test ([MAR32](https://www.bis.org/basel_framework/chapter/MAR/32.htm), paragraphs 32.34 to 32.42) uses two measures on the most recent 250 trading days:

- the **Spearman correlation** between the two series: do they rank the days in the same order?
- the **Kolmogorov-Smirnov (KS) metric**: the largest gap between the two distributions.

Green needs a correlation above 0.80 and a KS below 0.09. A correlation below 0.70, or a KS above 0.12, is red. Everything between is amber. pyvar now applies exactly these measures and these limits.

The sign of the correlation carries the meaning. If the model gains on every day the desk loses, the correlation is close to −1: a strong link, in the wrong direction. Our earlier version read only the strength, and called that desk green. Now it is red.

![Two scatter plots of 250 simulated days of P&L. On the left the model follows the desk, correlation +0.97, green before and green now. On the right the model moves against the desk, correlation −0.97, green before and red now.](./assets/basel-corrections/basel-03-opposite-desk.png "The same 250 simulated days, twice. On the right, the sign of the model's P&L is reversed.")

The second measure earns its place too. Our earlier version compared how widely the two series spread. KS compares their whole distributions. Here are four simulated desks under both versions:

![Table, four simulated desks (correlation, KS, before, now). The model follows the desk: +0.967, 0.028, green, green. The model moves against the desk: −0.967, 0.072, green, red. The model is 300,000 too high every day: +0.967, 0.128, green, red. The model's moves are 22% too large: +0.967, 0.084, amber, green.](./assets/basel-corrections/basel-04-four-desks.png "Each measure catches something the other one passes.")

On the second desk the correlation raises the alarm. On the third it is KS, which notices a model that is too high every single day. The fourth desk moves up to green: its model ranks the days well, and its distribution is close enough for Basel.

---

## Interest rate shocks for 2026

The second calculation builds the six interest rate shocks used for interest rate risk in the banking book. Basel sets their sizes by currency, and [updated them in July 2024](https://www.bis.org/bcbs/publ/d578.htm), with effect from 1 January 2026. For the US dollar the parallel and short-rate shocks stay at 200 and 300 basis points. The long-rate shock goes **from 150 to 225**, and pyvar's default now goes with it.

The long-rate size feeds the two shocks that twist the curve. For the invented bank in [our tutorial](https://www.pyvar.com/tutorial-alm-irrbb-six-shocks.html), the change in economic value becomes:

![Table, change in economic value by size of the long-rate shock (150 basis points, 225 basis points). Steepener: −5,640,847, −11,518,822. Flattener: +272,677, +4,570,879.](./assets/basel-corrections/basel-05-long-shock.png "The same bank, with the earlier long-rate shock and with the current one.")

The steepener's loss doubles. This bank's worst case is the parallel rise, at −23,908,703, under either size, so its headline result holds. A bank whose worst case is the steepener or the flattener gets a new one.

---

## How we checked

A test shows that the code does what you wrote down. Reading the source shows that what you wrote down is the rule. We now do both: the tests start from the published text, and they run on every change to the code.

![Three cards. Basel's own examples: the shocks reproduce the worked examples printed in the standard. Both sides of every limit: the zones are tested at the last possible value on each side. A separate calculation: the expected values are worked out on their own, never by pyvar.](./assets/basel-corrections/basel-06-three-checks.png "Three checks that start from the published text.")

If you maintain a risk library, this is the habit we would pass on: put the paragraph number next to the code, and let the test quote the standard rather than your notes about it.

---

## Try it on your own code

If you have an attribution test of your own, give it these four desks. This is the published rule in a few lines of Python. All it needs is numpy and scipy:

```python
import numpy as np
from scipy.stats import ks_2samp, spearmanr


def pla_zone(model_pnl, desk_pnl):
    """The zone of BCBS d457, MAR32.42, on the most recent 250 days."""
    model, desk = np.asarray(model_pnl)[-250:], np.asarray(desk_pnl)[-250:]
    corr = round(float(spearmanr(model, desk).statistic), 12)  # keep the sign
    ks = round(float(ks_2samp(model, desk).statistic), 12)
    if corr < 0.70 or ks > 0.12:
        zone = "red"
    elif corr > 0.80 and ks < 0.09:
        zone = "green"
    else:
        zone = "amber"  # a value exactly on a limit lands here
    return zone, corr, ks


rng = np.random.default_rng(2026)
desk = rng.normal(0, 1_000_000, 250)
model = desk + rng.normal(0, 250_000, 250)

for name, pnl in {
    "follows": model,
    "opposite": -model,
    "always too high": model + 300_000,
    "moves too large": model * 1.22,
}.items():
    zone, corr, ks = pla_zone(pnl, desk)
    print(f"{name:<16}{zone:<7}{corr:+.3f}  {ks:.3f}")
```

It prints:

```text
follows         green  +0.967  0.028
opposite        red    -0.967  0.072
always too high red    +0.967  0.128
moves too large green  +0.967  0.084
```

If your version says green to the second desk, look for an `abs()`.

---

## Bring your numbers up to date

**P&L attribution** (`frtb_pl_attribution_test` and `pnl_attribution_test_frtb_pat`). Run again any zone you got from pyvar.com before 2 January 2027: it used the earlier rule. The API already has the new one, so there is nothing to install. Send the series oldest first, and the most recent 250 days are used.

**Interest rate shocks.** Run again any result for which you left `long_bps` to its default. The API has used 225 since 31 December 2026. The Python client and the Claude Code tools send the default themselves, so upgrade to `pyvar-client` 0.3.1, `pyvar-mcp` 0.3.3 and version 1.2.4 of the ALM plugin, or later. The defaults are the US dollar sizes; for another currency, send its own.

**Your own copy of pyvar.** Update it to the current code.

---

## Read the sources

- Basel Committee, [Minimum capital requirements for market risk](https://www.bis.org/bcbs/publ/d457.htm) (d457), and the current [MAR32](https://www.bis.org/basel_framework/chapter/MAR/32.htm).
- Basel Committee, [Recalibration of shocks in the interest rate risk in the banking book standard](https://www.bis.org/bcbs/publ/d578.htm) (d578), July 2024.

The best review comes from people who know one rule very well. If there is a paragraph you know by heart, run it through pyvar and [tell us what you find](https://github.com/fibtecltd/pyvar/issues).
