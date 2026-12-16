---
title: Build a portfolio: four ways to turn the same data into weights
domain: portfolio
level: intermediate
minutes: 20
calls: 7
short: Build a portfolio
summary: Compare equal-weight, minimum-variance, maximum-Sharpe and risk-parity portfolios on one five-asset universe, see how fragile the optimiser is, and add a view with Black-Litterman.
---

# Build a portfolio: four ways to turn the same data into weights

Portfolio construction asks one question, *how much of each asset?*, and there are several defensible answers. Which one you pick depends on what you trust: your return forecasts, your risk estimates, or neither.

**You will build** four portfolios from one universe of five asset classes, compare them, test how much one of them depends on a single forecast, and then show how a view can be blended in without starting from scratch. Six pyvar functions; the Python code makes [[CALLS]] API calls and a free key allows {{ FREE_DAILY }} a day.

**You need** a free pyvar API key ([how to get one](https://www.pyvar.com/guide-rest-api.html)), Python 3.11 or later, and:

```bash
pip install pyvar-client numpy
export PYVAR_API_KEY=pyvar_...
```

The expected returns and risks are invented. The outputs on this page were produced by running exactly these blocks (numpy {{ NUMPY }}).

## 1. The universe

Five asset classes, each with an expected annual return and a volatility, and a correlation matrix. The portfolio functions take **per-period** returns and covariances (here, daily) and annualise them for you, so divide the annual figures by 252.

```python run
import numpy as np
from pyvar_client import Client

assets = ["Equities", "Bonds", "Credit", "Property", "Commodities"]
expected_return = np.array([0.075, 0.032, 0.048, 0.060, 0.045])   # annual
volatility = np.array([0.17, 0.06, 0.08, 0.14, 0.20])             # annual
corr = np.array([
    [1.00,  0.15, 0.55, 0.50,  0.35],
    [0.15,  1.00, 0.45, 0.10, -0.05],
    [0.55,  0.45, 1.00, 0.45,  0.25],
    [0.50,  0.10, 0.45, 1.00,  0.20],
    [0.35, -0.05, 0.25, 0.20,  1.00],
])
cov_annual = np.outer(volatility, volatility) * corr
DAYS = 252
mu = (expected_return / DAYS).tolist()      # per day
cov = (cov_annual / DAYS).tolist()
risk_free = 0.02

print(f"{'':<13}{'return':>8}{'vol':>8}{'return / vol':>14}")
for name, r, v in zip(assets, expected_return, volatility):
    print(f"{name:<13}{r:>8.1%}{v:>8.1%}{r / v:>14.2f}")
```

## 2. Four portfolios

```python run
client = Client()  # reads PYVAR_API_KEY
pf = client.portfolio

portfolios = {
    "Equal weight":     pf.equal_weight_portfolio(n_assets=5, mean_returns=mu, cov_matrix=cov, risk_free=risk_free),
    "Minimum variance": pf.minimum_variance_portfolio(cov_matrix=cov, mean_returns=mu, risk_free=risk_free),
    "Maximum Sharpe":   pf.maximum_sharpe_ratio_portfolio(mean_returns=mu, cov_matrix=cov, risk_free=risk_free),
    "Risk parity":      pf.risk_parity_portfolio(cov_matrix=cov, mean_returns=mu, risk_free=risk_free),
}

print(f"{'':<18}" + "".join(f"{a:>12}" for a in assets) + f"{'return':>9}{'vol':>8}{'Sharpe':>8}")
for name, p in portfolios.items():
    print(f"{name:<18}" + "".join(f"{w:>12.1%}" for w in p["weights"]) + f"{p['return']:>9.2%}{p['volatility']:>8.2%}{p['sharpe']:>8.2f}")
```

```python check
vols = {n: p["volatility"] for n, p in portfolios.items()}
sharpes = {n: p["sharpe"] for n, p in portfolios.items()}
assert min(vols, key=vols.get) == "Minimum variance"
assert max(sharpes, key=sharpes.get) == "Maximum Sharpe"
assert portfolios["Minimum variance"]["weights"][0] < 0.01 and portfolios["Minimum variance"]["weights"][1] > 0.5
rc = portfolios["Risk parity"]["risk_contributions"]
assert max(rc) / min(rc) < 1.001
```

Each portfolio wins on its own objective. Minimum variance has the lowest risk, {{ portfolios["Minimum variance"]["volatility"] * 100 | .2f }}%, by putting {{ portfolios["Minimum variance"]["weights"][1] * 100 | .0f }}% in bonds and nothing in equities. Maximum Sharpe has the best ratio of excess return to risk, {{ portfolios["Maximum Sharpe"]["sharpe"] | .2f }}, with a spread across bonds, credit and property. Equal weight is the naive baseline, with a Sharpe of {{ portfolios["Equal weight"]["sharpe"] | .2f }}. Risk parity is not defined by return or by variance but by *equal risk contributions*: the function returns the contribution of each asset, which are all {{ portfolios["Risk parity"]["risk_contributions"][0] | .2e }}, so each asset carries a fifth of the risk.

## 3. Is equal weight equal risk?

Equal weights are not equal risks. `marginal_contribution_to_risk` splits a portfolio's volatility into the share each asset is responsible for.

```python run
contribution = pf.marginal_contribution_to_risk(
    weights=portfolios["Equal weight"]["weights"], cov_matrix=cov
)
print(f"{'':<13}{'weight':>8}{'share of risk':>15}")
for name, w, share in zip(assets, portfolios["Equal weight"]["weights"], contribution["percent_contribution"]):
    print(f"{name:<13}{w:>8.0%}{share:>15.1%}")
```

```python check
shares = contribution["percent_contribution"]
assert abs(sum(shares) - 1) < 1e-6
assert shares[0] > 0.25 and shares[4] > 0.25 and shares[1] < 0.05, "the risk shares no longer have this shape"
```

Equities are a fifth of the equal-weight portfolio and {{ contribution["percent_contribution"][0] * 100 | .0f }}% of its risk, and commodities, also a fifth, are {{ contribution["percent_contribution"][4] * 100 | .0f }}%. Bonds are the same fifth and contribute {{ contribution["percent_contribution"][1] * 100 | .0f }}%. The risk parity portfolio fixes exactly that: it holds {{ portfolios["Risk parity"]["weights"][0] * 100 | .0f }}% equities, {{ portfolios["Risk parity"]["weights"][4] * 100 | .0f }}% commodities and {{ portfolios["Risk parity"]["weights"][1] * 100 | .0f }}% bonds so that every asset contributes the same.

## 4. How much does the optimiser trust the forecast?

Maximum Sharpe uses the expected returns; minimum variance and risk parity do not. Change one forecast, the equity return from 7.5% to 6.5%, and run it again.

```python run
mu_lower_equity = mu.copy()
mu_lower_equity[0] = 0.065 / DAYS
changed = pf.maximum_sharpe_ratio_portfolio(mean_returns=mu_lower_equity, cov_matrix=cov, risk_free=risk_free)

base = portfolios["Maximum Sharpe"]
print(f"{'':<13}{'7.5% equity return':>20}{'6.5% equity return':>20}")
for name, w0, w1 in zip(assets, base["weights"], changed["weights"]):
    print(f"{name:<13}{w0:>20.1%}{w1:>20.1%}")
```

```python check
assert base["weights"][0] - changed["weights"][0] > 0.05
```

A one-percentage-point change in one forecast cuts the equity weight from {{ base["weights"][0] * 100 | .1f }}% to {{ changed["weights"][0] * 100 | .1f }}%, and moves {{ sum(abs(a - b) for a, b in zip(base["weights"], changed["weights"])) / 2 * 100 | .0f }}% of the portfolio to other assets. Expected returns are the least reliable input in the problem, and a mean-variance optimiser amplifies their errors. That is why minimum variance and risk parity, which do not use them, are popular, and why practitioners constrain or blend the maximum-Sharpe portfolio instead of trusting it.

## 5. Add a view without starting from scratch

Black-Litterman starts from the weights the market already holds, infers the returns that would make those weights optimal, and then moves them towards your views, as far as your confidence allows. Take the market weights as 45% equities, 30% bonds, 10% credit, 10% property and 5% commodities, and one view: equities will beat commodities by 3% a year. This function takes annual figures.

```python run
market_weights = [0.45, 0.30, 0.10, 0.10, 0.05]
bl = pf.black_litterman_model(
    market_weights=market_weights,
    cov_matrix=cov_annual.tolist(),
    p_matrix=[[1, 0, 0, 0, -1]],      # the view: equities minus commodities
    q_views=[0.03],
    risk_aversion=2.5, tau=0.05,
)
print(f"{'':<13}{'market weight':>14}{'implied return':>16}{'posterior return':>18}{'new weight':>12}")
for i, name in enumerate(assets):
    print(f"{name:<13}{market_weights[i]:>14.0%}{bl['implied_returns'][i]:>16.2%}{bl['posterior_returns'][i]:>18.2%}{bl['weights'][i]:>12.1%}")
```

```python check
assert bl["posterior_returns"][0] > bl["implied_returns"][0] and bl["posterior_returns"][4] < bl["implied_returns"][4]
assert bl["weights"][0] > market_weights[0] and bl["weights"][4] < market_weights[4]
assert abs(bl["weights"][1] - market_weights[1]) < 1e-6, "assets outside the view should keep their market weight"
```

The implied returns come from the market weights and the risk-aversion parameter, not from the forecasts in section 1, which is why they are lower. The view moves the two assets it names the most: equities rise from an implied {{ bl["implied_returns"][0] * 100 | .2f }}% to {{ bl["posterior_returns"][0] * 100 | .2f }}% and commodities fall from {{ bl["implied_returns"][4] * 100 | .2f }}% to {{ bl["posterior_returns"][4] * 100 | .2f }}%, and it nudges the correlated assets only slightly. The weights follow: equities go from {{ market_weights[0] * 100 | .0f }}% to {{ bl["weights"][0] * 100 | .1f }}% and commodities from {{ market_weights[4] * 100 | .0f }}% to {{ bl["weights"][4] * 100 | .1f }}%, while bonds, credit and property keep their market weights. Compare that with section 4: the maximum-Sharpe portfolio swung by {{ sum(abs(a - b) for a, b in zip(base["weights"], changed["weights"])) / 2 * 100 | .0f }}% on a single forecast, and this one moves by {{ sum(abs(a - b) for a, b in zip(bl["weights"], market_weights)) / 2 * 100 | .1f }}% on a view. That damping is the point of the method.

## The same call from REST, a notebook and Claude Code

Here is the minimum-variance portfolio from section 2 through the three other surfaces.

```python run
minvar_params = {"cov_matrix": cov, "mean_returns": mu, "risk_free": risk_free}
minvar = portfolios["Minimum variance"]
```

```surfaces
{
  "domain": "portfolio",
  "function": "minimum_variance_portfolio",
  "params": "minvar_params",
  "result": "minvar",
  "prompt": "Using pyvar, find the minimum-variance long-only portfolio for these five assets, given their daily covariance matrix and expected daily returns, with a 2% risk-free rate."
}
```

## What to check before you rely on it

- **Estimation error.** Every number here is an input you would have to estimate. Use the `resampled_efficient_frontier` and `robust_portfolio_optimisation` functions to see how much the answer depends on them, and constrain weights to what you can hold.
- **Long-only.** The functions default to no short selling (`allow_short=False`). A constraint changes the answer, as the zero equity weight in minimum variance shows.
- **Costs and turnover.** Optimal weights ignore the cost of trading to them; see `transaction_cost_analysis`, `portfolio_turnover` and `rebalancing_optimiser`.
- **Not advice.** The assets and numbers are invented.

## Where to go next

- Measure how a portfolio like these performed: [Judge the result](portfolio-judge-the-result.md).
- The 50 portfolio functions are on the [portfolio analytics page](https://www.pyvar.com/domain-portfolio-analytics.html).
- Run the same functions from your own tools: the [REST guide](https://www.pyvar.com/guide-rest-api.html), the [client guide](https://www.pyvar.com/guide-pyvar-client.html), the [Jupyter guide](https://www.pyvar.com/guide-pyvar-jupyter.html) and the [Claude plugins guide](https://www.pyvar.com/guide-claude-plugins.html).
