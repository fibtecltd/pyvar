---
title: Your daily VaR report: four methods, one book, and what drives the risk
domain: market-risk
level: beginner
minutes: 15
calls: 6
short: Your daily VaR report
summary: Measure the one-day 99% VaR of a five-asset book four ways, add Expected Shortfall, and find the position that drives the risk.
---

# Your daily VaR report: four methods, one book, and what drives the risk

Every morning a risk team answers the same three questions about the book: *how much could we lose in a bad day, how sure are we of that number, and what is it made of?* In this tutorial you will answer all three for a 10,000,000 multi-asset book with six pyvar functions and a few dozen lines of Python.

**You will build** a one-page report: the 99% one-day Value at Risk by four methods, the 97.5% Expected Shortfall that FRTB uses, and the contribution of each position to the total.

**You need** a free pyvar API key ([how to get one](https://www.pyvar.com/guide-rest-api.html)), Python 3.11 or later, and two packages:

```bash
pip install pyvar-client numpy
export PYVAR_API_KEY=pyvar_...
```

Everything below uses synthetic data generated in the code, so you can run it as it stands. The Python code makes [[CALLS]] API calls; a free key allows {{ FREE_DAILY }} a day, so you can run the whole page and still have calls left to experiment. The outputs on this page were produced by running exactly these blocks (numpy {{ NUMPY }}).

## 1. The book

The book holds five positions. The weights are shares of the 10,000,000 market value, the volatilities are daily, and the correlation matrix is the usual shape: equities and commodities move together, rates move against equities.

```python run
import numpy as np
from pyvar_client import Client

assets = ["Equities", "Credit", "Rates", "FX", "Commodities"]
weights = np.array([0.40, 0.20, 0.25, 0.10, 0.05])
daily_vol = np.array([0.012, 0.005, 0.004, 0.006, 0.015])
corr = np.array([
    [ 1.00, 0.45, -0.20, 0.10,  0.30],
    [ 0.45, 1.00,  0.25, 0.05,  0.15],
    [-0.20, 0.25,  1.00, -0.10, -0.05],
    [ 0.10, 0.05, -0.10, 1.00,  0.20],
    [ 0.30, 0.15, -0.05, 0.20,  1.00],
])
book_value = 10_000_000

# Three years of daily returns with fat tails (Student-t, 5 degrees of freedom).
rng = np.random.default_rng(2026)
n_days, dof = 750, 5
true_cov = np.outer(daily_vol, daily_vol) * corr
shocks = rng.standard_normal((n_days, 5)) @ np.linalg.cholesky(true_cov).T
shocks *= np.sqrt((dof - 2) / rng.chisquare(dof, n_days))[:, None]

asset_returns = shocks                      # one row per day, one column per asset
book_returns = asset_returns @ weights      # the book's daily return
sample_cov = np.cov(asset_returns, rowvar=False)

print(f"{n_days} days, worst day {book_returns.min():.2%}, best day {book_returns.max():.2%}")
```

A negative return is a loss. pyvar reports VaR as a positive number: the loss you should not exceed on 99 days out of 100.

## 2. VaR the historical way

Historical simulation is the simplest method: sort the book's past returns and read off the 1% worst day.

```python run
client = Client()  # reads PYVAR_API_KEY

hist = client.market_risk.historical_simulation_var(
    returns=book_returns.tolist(),
    portfolio_value=book_value,
    confidence_level=0.99,
)
tail_days = int((book_returns <= -hist["var_pct"]).sum())
print(f"Historical VaR 99%: {hist['var_abs']:,.0f} ({hist['var_pct']:.2%} of the book)")
print(f"Days at or beyond it: {tail_days} of {hist['n_obs']}")
```

The 99% VaR is {{ hist["var_abs"] | ,.0f }}, a loss of {{ hist["var_pct"] * 100 | .2f }}% of the book. It rests on the {{ tail_days }} worst days of {{ hist["n_obs"] }}: a 1% tail of a three-year sample is a handful of observations, which is why a single bad week moves it.

## 3. The same question, three other ways

pyvar has a function for each common method. They all answer "what is the 99% one-day loss", and they disagree for a reason you can see.

```python run
param = client.market_risk.parametric_delta_normal_var(
    weights=weights.tolist(),
    cov_matrix=sample_cov.tolist(),
    portfolio_value=book_value,
    confidence_level=0.99,
)
cornish = client.market_risk.cornish_fisher_var(
    returns=book_returns.tolist(), portfolio_value=book_value, confidence_level=0.99
)
fhs = client.market_risk.filtered_historical_simulation_var(
    returns=book_returns.tolist(), portfolio_value=book_value, confidence_level=0.99
)

report = {
    "Parametric (normal)": param,
    "Cornish-Fisher": cornish,
    "Filtered historical": fhs,
    "Historical": hist,
}
for name, r in report.items():
    print(f"{name:<22}{r['var_abs']:>12,.0f}   {r['var_pct']:.2%}")
```

```python check
assert param["var_abs"] == min(r["var_abs"] for r in report.values()), "parametric is no longer the lowest"
assert hist["var_abs"] == max(r["var_abs"] for r in report.values()), "historical is no longer the highest"
assert cornish["var_abs"] > param["var_abs"] and cornish["excess_kurtosis"] > 0
```

The parametric method assumes returns are normal and uses only the covariance matrix, so it gives the lowest figure, {{ param["var_abs"] | ,.0f }}. These returns are not normal: the sample has skewness {{ cornish["skewness"] | .2f }} and excess kurtosis {{ cornish["excess_kurtosis"] | .2f }}, so the tail is fatter than a bell curve. Cornish-Fisher corrects the normal quantile for exactly those two numbers and moves the VaR to {{ cornish["var_abs"] | ,.0f }}. Filtered historical simulation rescales past returns by current volatility and gives {{ fhs["var_abs"] | ,.0f }}, and plain historical simulation, which makes no distributional assumption at all, gives {{ hist["var_abs"] | ,.0f }}.

None of the four is the right answer; the spread between them ({{ (hist["var_abs"] - param["var_abs"]) / param["var_abs"] * 100 | .0f }}% from lowest to highest here) is the model risk in the number, and a report should show it rather than hide it.

## 4. Expected Shortfall, the FRTB measure

VaR says where the tail starts. Expected Shortfall says how bad it is once you are in it: the average loss on the days beyond the threshold. FRTB's internal-models approach uses it at 97.5%.

```python run
es = client.market_risk.historical_expected_shortfall(
    returns=book_returns.tolist(), portfolio_value=book_value, confidence_level=0.975
)
print(f"Expected Shortfall 97.5%: {es['es_abs']:,.0f} ({es['es_pct']:.2%})")
print(f"VaR 97.5% on the same days: {es['var_pct'] * book_value:,.0f}")
print(f"Tail days averaged: {es['n_tail']}")
```

On the {{ es["n_tail"] }} worst days the book lost {{ es["es_abs"] | ,.0f }} on average, {{ es["es_abs"] / (es["var_pct"] * book_value) | .2f }} times the 97.5% VaR of {{ es["var_pct"] * book_value | ,.0f }}. Expected Shortfall is a mean over the tail, not a quantile, which is why it responds to how severe the worst days are and VaR does not.

## 5. What is the risk made of?

A total is not enough for a limit or a hedge decision: you need to know which position to look at. Component VaR splits the parametric VaR by Euler allocation, so the parts add up to the whole.

```python run
cv_params = {
    "weights": weights.tolist(),
    "cov_matrix": sample_cov.round(10).tolist(),
    "portfolio_value": book_value,
    "confidence_level": 0.99,
}
cv = client.market_risk.component_var(**cv_params)

for name, w, part in zip(assets, weights, cv["component_abs"]):
    print(f"{name:<12} weight {w:>4.0%}   risk {part:>10,.0f}   share {part / cv['var_abs']:>5.1%}")
print(f"{'Total':<12} {'':>12}   risk {sum(cv['component_abs']):>10,.0f}   VaR {cv['var_abs']:,.0f}")
```

```python check
share = [c / cv["var_abs"] for c in cv["component_abs"]]
assert share[0] == max(share) and share[0] > weights[0], "equities no longer drive the risk"
assert share[2] < weights[2], "rates no longer contribute less than their weight"
assert abs(sum(cv["component_abs"]) - cv["var_abs"]) < 1.0
```

Equities are {{ weights[0] * 100 | .0f }}% of the book and {{ cv["component_abs"][0] / cv["var_abs"] * 100 | .0f }}% of the risk. Rates are {{ weights[2] * 100 | .0f }}% of the book and {{ cv["component_abs"][2] / cv["var_abs"] * 100 | .0f }}% of the risk, because they are low-volatility and negatively correlated with equities. The five components sum to {{ sum(cv["component_abs"]) | ,.0f }}, the parametric VaR, so nothing is double counted.

## 6. The report

Put the pieces together and compare each figure with a limit. Here the desk limit is 150,000.

```python run
limit = 150_000
print(f"{'Measure':<26}{'Amount':>12}   Limit {limit:,}")
for name, r in report.items():
    status = "within" if r["var_abs"] <= limit else "BREACH"
    print(f"VaR 99% {name:<18}{r['var_abs']:>12,.0f}   {status}")
print(f"{'ES 97.5%':<26}{es['es_abs']:>12,.0f}   (information, no limit)")
```

```python check
inside = sum(r["var_abs"] <= limit for r in report.values())
assert 0 < inside < len(report), "the limit no longer splits the methods"
```

{{ inside }} of the four methods say the book is inside its limit and {{ len(report) - inside }} say it is not. That is the useful result: a limit written against one method hides what the others show, so decide which method the limit is defined on and report the others beside it.

## The same call from REST, a notebook and Claude Code

Every call above is one POST to one endpoint. Here is the component VaR from section 5 through the three other surfaces: curl, a Jupyter notebook with `pyvar-jupyter`, and Claude Code with the pyvar MCP server.

```surfaces
{
  "domain": "market-risk",
  "function": "component_var",
  "params": "cv_params",
  "result": "cv",
  "show": ["component_abs", "var_abs", "var_pct"],
  "prompt": "Using pyvar, compute the 99% component VaR for a 10,000,000 book with these weights and this covariance matrix, and tell me which position drives the risk."
}
```

## What to check before you rely on it

- **The data here is synthetic.** The sizes of the numbers mean nothing for your book; the method does. Replace `book_returns` and `sample_cov` with your own history.
- **One day, one book.** These are one-day VaRs. For a longer horizon the parametric function takes `horizon_days` and scales by the square root of time; that scaling is an assumption you should be able to defend.
- **Backtest the number.** A VaR you have not backtested is an opinion. The Basel traffic-light, Kupiec and Christoffersen tests are in the same domain: see the backtesting example in the [plugin examples](../plugin-examples.md).
- **Digits depend on numpy.** The random draws come from numpy's generator; a different numpy version can change them, and with them the last digits on this page.
- **Not advice.** pyvar computes the figures; deciding limits and capital is yours.

## Where to go next

- Stress the same book: [Stress testing](market-risk-stress-testing.md).
- Run the same functions from your own tools: the [REST guide](https://www.pyvar.com/guide-rest-api.html), the [client guide](https://www.pyvar.com/guide-pyvar-client.html), the [Jupyter guide](https://www.pyvar.com/guide-pyvar-jupyter.html) and the [Claude plugins guide](https://www.pyvar.com/guide-claude-plugins.html).
- Browse the 71 market-risk functions on the [market risk page](https://www.pyvar.com/domain-market-risk.html).
