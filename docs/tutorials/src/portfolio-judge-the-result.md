---
title: Judge the result: Sharpe, drawdown, tracking error and where the outperformance came from
domain: portfolio
level: beginner
minutes: 15
calls: 9
short: Judge the result
summary: Evaluate a fund against its benchmark with risk-adjusted return, downside risk, drawdown, tracking error and the information ratio, then split its active return into allocation and selection.
---

# Judge the result: Sharpe, drawdown, tracking error and where the outperformance came from

A fund beat its benchmark. The questions an investment committee asks next are always the same: *was it worth the risk, how bad did it get, is the outperformance real, and where did it come from?* Each has its own measure, and each can tell a different story about the same returns.

**You will build** the standard performance review for one fund against its benchmark, over five years of monthly returns, using six pyvar functions. The Python code makes [[CALLS]] API calls; a free key allows {{ FREE_DAILY }} a day.

**You need** a free pyvar API key ([how to get one](https://www.pyvar.com/guide-rest-api.html)), Python 3.11 or later, and:

```bash
pip install pyvar-client numpy
export PYVAR_API_KEY=pyvar_...
```

The returns are synthetic. The outputs on this page were produced by running exactly these blocks (numpy {{ NUMPY }}).

## 1. The returns

Sixty monthly returns for a benchmark, and for a fund that tracks it closely with a little extra return and some noise of its own.

```python run
import numpy as np
from pyvar_client import Client

rng = np.random.default_rng(21)
benchmark = rng.normal(0.006, 0.035, 60)
fund = 0.95 * benchmark + 0.0012 + rng.normal(0, 0.010, 60)
monthly_risk_free = 0.02 / 12

def annualised(r):
    return float(np.prod(1 + r) ** (12 / len(r)) - 1)

print(f"Annualised return: fund {annualised(fund):.2%}, benchmark {annualised(benchmark):.2%}")
print(f"Outperformance:    {annualised(fund) - annualised(benchmark):+.2%} a year")
```

On raw return the fund wins by {{ (annualised(fund) - annualised(benchmark)) * 100 | .2f }} percentage points a year. The rest of the page asks whether that survives scrutiny.

## 2. Risk-adjusted return

The Sharpe ratio divides excess return over the risk-free rate by volatility. The Sortino ratio does the same with only *downside* volatility: returns below a target you choose, here the risk-free rate.

```python run
client = Client()  # reads PYVAR_API_KEY
pf = client.portfolio

sharpe_fund = pf.sharpe_ratio(returns=fund.tolist(), risk_free=monthly_risk_free, periods_per_year=12)
sharpe_bench = pf.sharpe_ratio(returns=benchmark.tolist(), risk_free=monthly_risk_free, periods_per_year=12)
sortino = pf.sortino_ratio(returns=fund.tolist(), risk_free=monthly_risk_free, target=monthly_risk_free, periods_per_year=12)

print(f"Sharpe  fund {sharpe_fund['sharpe']:.2f}   benchmark {sharpe_bench['sharpe']:.2f}")
print(f"Sortino fund {sortino['sortino']:.2f}   (downside deviation {sortino['downside_deviation']:.2%} a month)")
```

```python check
assert sharpe_fund["sharpe"] > sharpe_bench["sharpe"] > 0
assert sortino["sortino"] > sharpe_fund["sharpe"]
```

The fund's Sharpe ratio is {{ sharpe_fund["sharpe"] | .2f }}, against the benchmark's {{ sharpe_bench["sharpe"] | .2f }}: better, by a modest margin. The Sortino ratio, {{ sortino["sortino"] | .2f }}, is higher than the Sharpe ratio because the fund's upside volatility is not penalised.

## 3. How bad did it get?

Maximum drawdown is the largest fall from a peak to a later trough, and the number clients remember.

```python run
mdd_fund = pf.maximum_drawdown(returns=fund.tolist())
mdd_bench = pf.maximum_drawdown(returns=benchmark.tolist())
print(f"Maximum drawdown: fund {mdd_fund['max_drawdown']:.1%} (months {mdd_fund['peak_index']} to {mdd_fund['trough_index']}), "
      f"benchmark {mdd_bench['max_drawdown']:.1%} (months {mdd_bench['peak_index']} to {mdd_bench['trough_index']})")
```

```python check
assert mdd_fund["max_drawdown"] > mdd_bench["max_drawdown"]
```

The fund had a better Sharpe ratio and a *deeper* worst fall: {{ mdd_fund["max_drawdown"] * 100 | .1f }}% against {{ mdd_bench["max_drawdown"] * 100 | .1f }}%, in a different period. Sharpe averages over the whole history; drawdown looks at the single worst stretch. A committee looking at one would not see the other.

## 4. Is the outperformance real?

Tracking error is the volatility of the *difference* between fund and benchmark returns. The information ratio divides the average difference by it: how much active return you earned per unit of active risk.

```python run
te = pf.tracking_error(returns=fund.tolist(), benchmark_returns=benchmark.tolist(), periods_per_year=12)
ir = pf.information_ratio(returns=fund.tolist(), benchmark_returns=benchmark.tolist(), periods_per_year=12)
years = len(fund) / 12
t_stat = ir["information_ratio"] * np.sqrt(years)
print(f"Tracking error:     {te['tracking_error']:.2%} a year")
print(f"Information ratio:  {ir['information_ratio']:.2f}")
print(f"Rough t-statistic:  {t_stat:.2f} over {years:.0f} years (information ratio x square root of years)")
```

```python check
assert abs(t_stat) < 2
assert abs(ir["active_return"] / ir["tracking_error"] * np.sqrt(12) - ir["information_ratio"]) < 1e-3
```

The fund's returns differ from the benchmark's by {{ te["tracking_error"] * 100 | .2f }}% a year (one standard deviation), and it earned an information ratio of {{ ir["information_ratio"] | .2f }}. A rule of thumb for how much to believe an information ratio is to multiply it by the square root of the number of years: here {{ t_stat | .2f }}, well below the usual 2. Five years of this much outperformance is not distinguishable from luck, and the committee should say so rather than treat the fund as proven.

## 5. Where did it come from?

If you want to know why the fund differs from its benchmark, Brinson attribution splits the active return, for each segment, into **allocation** (did it hold more of the segments that did well?), **selection** (did it pick better within each segment?) and **interaction** (the two together). This uses one period's weights and segment returns.

```python run
segments = ["Equities", "Bonds", "Credit"]
attribution = pf.return_attribution_brinson(
    portfolio_weights=[0.50, 0.30, 0.20],
    benchmark_weights=[0.40, 0.40, 0.20],
    portfolio_returns=[0.085, 0.030, 0.050],
    benchmark_returns=[0.070, 0.032, 0.045],
    segment_names=segments,
)
print(f"{'':<10}{'allocation':>12}{'selection':>11}{'interaction':>13}")
for name in segments:
    print(f"{name:<10}{attribution['allocation'][name] + 0.0:>12.2%}{attribution['selection'][name] + 0.0:>11.2%}{attribution['interaction'][name] + 0.0:>13.2%}")
print(f"{'Total':<10}{attribution['total_allocation']:>12.2%}{attribution['total_selection']:>11.2%}{attribution['total_interaction']:>13.2%}")
print(f"Active return: {attribution['active_return']:.2%}")
```

```python check
parts = attribution["total_allocation"] + attribution["total_selection"] + attribution["total_interaction"]
assert abs(parts - attribution["active_return"]) < 1e-4
assert attribution["total_selection"] > attribution["total_allocation"] > 0
assert attribution["selection"]["Equities"] == max(attribution["selection"].values())
```

The active return of {{ attribution["active_return"] * 100 | .2f }}% is the sum of {{ attribution["total_allocation"] * 100 | .2f }}% from allocation, {{ attribution["total_selection"] * 100 | .2f }}% from selection and {{ attribution["total_interaction"] * 100 | .2f }}% from interaction. Most of it is selection, and most of the selection is in equities, where the fund returned 8.5% against the benchmark's 7.0% within the segment. The overweight to equities helped too, which is the allocation column. Attribution says what happened; it does not say whether it will repeat.

## The same call from REST, a notebook and Claude Code

Here is the information ratio from section 4 through the three other surfaces.

```python run
ir_params = {"returns": fund.round(6).tolist(), "benchmark_returns": benchmark.round(6).tolist(), "periods_per_year": 12}
ir_rounded = pf.information_ratio(**ir_params)
```

```surfaces
{
  "domain": "portfolio",
  "function": "information_ratio",
  "params": "ir_params",
  "result": "ir_rounded",
  "show": ["information_ratio", "active_return", "tracking_error"],
  "prompt": "Using pyvar, what is the information ratio of this fund against its benchmark, from these 60 monthly returns each?"
}
```

## What to check before you rely on it

- **Sample size.** Sixty months is a short record for any of these measures. Report them with the period they cover.
- **Choice of benchmark and target.** Every relative measure depends on the benchmark, and Sortino on the target return. State both.
- **Attribution is one period.** Brinson here uses a single period's weights and returns; multi-period attribution needs linking, which these functions do not do for you.
- **Other measures.** `calmar_ratio`, `omega_ratio`, `conditional_drawdown_at_risk` and `jensens_alpha` each look at the same returns differently.
- **Not advice.** The fund is synthetic.

## Where to go next

- Construct the portfolios you would evaluate: [Build a portfolio](portfolio-build-a-portfolio.md).
- The 50 portfolio functions are on the [portfolio analytics page](https://www.pyvar.com/domain-portfolio-analytics.html).
- Run the same functions from your own tools: the [REST guide](https://www.pyvar.com/guide-rest-api.html), the [client guide](https://www.pyvar.com/guide-pyvar-client.html), the [Jupyter guide](https://www.pyvar.com/guide-pyvar-jupyter.html) and the [Claude plugins guide](https://www.pyvar.com/guide-claude-plugins.html).
