# Our tests passed. The Basel text said we were wrong.

*We checked two of pyvar's regulatory calculations against the published standard, paragraph by paragraph. Both had to change. What was wrong, who should run their numbers again, and a small test you can try on your own code.*

![A presenter holding an open rulebook points at a traffic light showing red, beside a Pyvar scientific calculator whose display reads P&L attribution test, correlation −0.97, red. Two screens show the model rising while the desk falls. The banner reads: Our Tests Passed. The Basel Text Said We Were Wrong.](./assets/basel-corrections/hero-1400x788.jpg)

---

[pyvar.com](https://www.pyvar.com) is an open-source REST API with 385 risk functions. In December we [stress-tested it](https://github.com/fibtecltd/pyvar/blob/master/docs/publications/pyvar-stress-test-results-medium-article.md) and ended the write-up with a list of what we had not measured. Two items on that list were regulatory: the zones of the P&L attribution test, and the six interest rate shocks. We wrote that our own validation suite covered them.

It did. It compared the code with **our own description of the rule**. When we compared that description with the Basel text, both calculations turned out to be wrong: one followed a rule of our own, the other a figure Basel had since replaced. Both are now corrected.

## A desk that moved against its model got a green light

Banks that use internal models for market risk have to show, desk by desk, that the model explains the desk's profit and loss. The P&L attribution test compares two daily series: the P&L the risk model predicts, and the P&L from fully revaluing the same positions. Green is a pass. Amber costs a capital surcharge. Red takes the desk off the internal model.

Basel's test ([MAR32](https://www.bis.org/basel_framework/chapter/MAR/32.htm), paragraphs 32.34 to 32.42) uses two measures on the most recent 250 trading days:

- the **Spearman correlation** between the two series: do they rank the days in the same order?
- the **Kolmogorov-Smirnov (KS) metric**: the largest gap between the two distributions.

Ours used the correlation **without its sign**, and the ratio of the two standard deviations instead of KS, with limits of our own.

Ignoring the sign is the serious one. If the model gains on every day the desk loses, the correlation is close to −1. Without the sign that reads as an almost perfect match, and our function said green.

![Two scatter plots of 250 simulated days of P&L. On the left the risk model follows the desk, and the test said green before and says green now. On the right the model moves against the desk, and the test said green before and says red now.](./assets/basel-corrections/opposite-desk.png)

*The same 250 simulated days, twice. On the right, the sign of the model's P&L is reversed.*

Here are four simulated desks under both rules:

| Simulated desk | Correlation | KS | Before | Now |
|---|---|---|---|---|
| The model follows the desk | +0.967 | 0.028 | green | green |
| The model moves against the desk | −0.967 | 0.072 | green | red |
| The model is 300,000 too high every day | +0.967 | 0.128 | green | red |
| The model's moves are 22% too large | +0.967 | 0.084 | amber | green |

The second desk passes KS, because reversing the sign hardly changes the shape of the distribution. Only the sign of the correlation gives it away.

The last row matters too. The published test is not simply stricter than ours was: some desks move up.

## A shock size from the previous standard

The second calculation builds the six interest rate shocks used for interest rate risk in the banking book. Basel sets their sizes by currency, and [updated them in July 2024](https://www.bis.org/bcbs/publ/d578.htm), with effect from 1 January 2026. For the US dollar the parallel and short-rate shocks stayed at 200 and 300 basis points. The long-rate shock went **from 150 to 225**.

Our default was still 150. We knew it might be out of date, and the documentation said so, but a warning in the documentation does not change the number a user gets.

Only the two shocks that twist the curve use the long-rate size. For the invented bank in [our tutorial](https://www.pyvar.com/tutorial-alm-irrbb-six-shocks.html), the change in economic value is:

| Shock | With 150 | With 225 |
|---|---|---|
| Steepener | −5,640,847 | −11,518,822 |
| Flattener | +272,677 | +4,570,879 |

The steepener's loss doubles. This bank's worst case is still the parallel rise, at −23,908,703, so its headline result did not move. A bank whose worst case is the steepener or the flattener would see a different one.

## Why the tests did not catch it

Every test was green, because every test asked whether the code does what we wrote down. None asked whether what we wrote down is what Basel published. More tests of the same kind would have passed too.

A few days before the correction, we even added tests that checked the zone limits through the API. They passed, at the wrong limits.

What caught both errors was reading the standard itself, paragraph by paragraph, beside the code. The tests now start from there. The shocks are checked against the worked examples printed in the Basel document. The attribution test is checked at the last possible value on each side of every limit, and both of its measures against an independent statistics library.

## Try it on your own code

If you have an attribution test of your own, give it these four desks. This is the published rule in a few lines of Python. It needs only numpy and scipy, no pyvar account:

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

```text
follows         green  +0.967  0.028
opposite        red    -0.967  0.072
always too high red    +0.967  0.128
moves too large green  +0.967  0.084
```

If your version says green to the second desk, look for an `abs()`.

## If you used either calculation

- **P&L attribution** (`frtb_pl_attribution_test` and `pnl_attribution_test_frtb_pat`): zones returned by pyvar.com before 2 January 2027 used the old rule, so run them again. There is nothing to upgrade. Send the series oldest first: if you send more than 250 days, the last 250 are used.
- **Interest rate shocks**: results are affected if you did not send `long_bps` yourself. The API's default has been 225 since 31 December 2026. The Python client and the Claude Code tools send the default themselves, so upgrade to `pyvar-client` 0.3.1, `pyvar-mcp` 0.3.3 and the ALM plugin 1.2.4, or later. The defaults are the US dollar sizes. For another currency, send its own.
- **Your own copy of pyvar**: update it to the current code.

## What this does not say

- **We have not checked all 385 functions this way.** These are two areas, chosen because we had said publicly that they were not fully tested.
- **The test gives one period's zone.** Basel also sets conditions for a desk that wants to return to green (32.43 and 32.44). They need the desk's history, so the function does not apply them.
- **National rules can differ.** We checked the Basel text, not the EU or UK versions.
- **pyvar is not approved or certified by any regulator.** Check a figure against your own rulebook before you report it.

If you find another place where we differ from the published text, please [open an issue](https://github.com/fibtecltd/pyvar/issues). That is the most useful report we can get.

## Sources

- Basel Committee, [Minimum capital requirements for market risk](https://www.bis.org/bcbs/publ/d457.htm) (d457), and the current [MAR32](https://www.bis.org/basel_framework/chapter/MAR/32.htm).
- Basel Committee, [Recalibration of shocks in the interest rate risk in the banking book standard](https://www.bis.org/bcbs/publ/d578.htm) (d578), July 2024.
- The two corrections, with their tests: [#530](https://github.com/fibtecltd/pyvar/pull/530) and [#533](https://github.com/fibtecltd/pyvar/pull/533).
- [`tests/test_regulatory_accuracy_api.py`](https://github.com/fibtecltd/pyvar/blob/master/tests/test_regulatory_accuracy_api.py): the checks that now run on every pull request.
