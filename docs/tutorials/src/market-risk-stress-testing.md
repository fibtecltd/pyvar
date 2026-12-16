---
title: Stress testing a book: replay history, impose a scenario, ask what it would take to lose
domain: market-risk
level: beginner
minutes: 15
calls: 6
short: Stress testing a book
summary: Replay every historical day against today's book, apply a hypothetical crisis, and run a reverse stress test to find the most plausible scenario that costs a given amount.
---

# Stress testing a book: replay history, impose a scenario, ask what it would take to lose

VaR describes a normal bad day. Stress testing asks about the abnormal ones, and it asks in three directions that regulators and risk committees all expect to see:

1. **Historical replay.** What would each day in our history have cost *this* book?
2. **Hypothetical scenario.** What does a crisis I describe cost?
3. **Reverse stress test.** I am prepared to lose X: what is the most plausible scenario that gets there?

**You will build** all three for a book with four risk factors, with three pyvar functions. The Python code makes [[CALLS]] API calls; a free key allows {{ FREE_DAILY }} a day.

**You need** a free pyvar API key ([how to get one](https://www.pyvar.com/guide-rest-api.html)), Python 3.11 or later, and:

```bash
pip install pyvar-client numpy
export PYVAR_API_KEY=pyvar_...
```

The data is synthetic and generated in the code. The outputs on this page were produced by running exactly these blocks (numpy {{ NUMPY }}).

## 1. The book as exposures

Stress functions do not need positions, only **exposures**: the money you make or lose per unit move of each risk factor. If you hold a sensitivity report (delta, DV01, CS01) you already have them.

```python run
import numpy as np
from pyvar_client import Client

factors = ["Equity index", "10y yield", "Credit spread", "FX"]

# P&L for a move of 1.00 in the factor (equity: +100%; yield and spread: +100 percentage points).
exposures = np.array([
    6_000_000,      # long equities: +60,000 for every +1% in the index
    -54_000_000,    # long bonds, DV01 of 5,400: -5,400 for every +1bp rise in the yield
    -25_000_000,    # credit book, CS01 of 2,500: -2,500 for every +1bp of spread widening
    2_000_000,      # a foreign-currency asset: +20,000 for every +1% in the currency
])

# Three years of daily factor moves, with a 25-day crisis in the middle where everything is 3x as volatile.
rng = np.random.default_rng(11)
daily_vol = np.array([0.011, 0.0007, 0.0004, 0.006])
corr = np.array([
    [ 1.00,  0.35, -0.60, 0.10],
    [ 0.35,  1.00, -0.20, 0.05],
    [-0.60, -0.20,  1.00, -0.05],
    [ 0.10,  0.05, -0.05, 1.00],
])
moves = rng.standard_normal((750, 4)) @ np.linalg.cholesky(np.outer(daily_vol, daily_vol) * corr).T
moves[400:425] *= 3.0

print("Factor      daily vol   exposure to a 1% move")
for name, vol, exp in zip(factors, moves.std(axis=0), exposures):
    print(f"{name:<14}{vol:>8.2%}   {exp * 0.01:>12,.0f}")
```

The crisis window starts at day 400. Remember that: the next call does not know about it.

## 2. Replay history against today's book

Historical replay applies each past day's factor moves to today's exposures and returns the book's P&L for each of those days.

```python run
client = Client()  # reads PYVAR_API_KEY

replay = client.market_risk.historical_scenario_replay(
    exposures=exposures.tolist(),
    historical_factor_returns=moves.tolist(),
)
path = np.array(replay["pnl_path"])
print(f"Days replayed:  {len(path)}")
print(f"Worst day:      {replay['worst_loss']:>12,.0f}  (day {replay['worst_scenario_index']})")
print(f"Best day:       {replay['best_gain']:>12,.0f}")
print(f"Average day:    {replay['mean_pnl']:>12,.0f}")
worst_five = np.argsort(path)[:5]
print("Five worst days:", ", ".join(f"{d} ({path[d]:,.0f})" for d in worst_five))
```

```python check
worst_five_in_crisis = sum(400 <= d < 425 for d in worst_five)
assert 400 <= replay["worst_scenario_index"] < 425, "the worst replayed day is no longer in the crisis window"
assert worst_five_in_crisis == 5
```

The worst replayed day is day {{ replay["worst_scenario_index"] }}, a loss of {{ -replay["worst_loss"] | ,.0f }}, and all five of the worst days fall inside the crisis window that starts at day 400. The function found them without being told: replay lets the history you have choose the scenarios. Its limit is the same: it can only show you what already happened in the window you give it.

## 3. A crisis you describe

A hypothetical scenario is a vector of shocks, one per factor, in the same units as the moves above. Here is a flight-to-quality crash: equities fall 25%, yields fall 100bp as money runs to government bonds, credit spreads widen 250bp, and the currency falls 8%.

```python run
crash_shocks = [-0.25, -0.0100, 0.0250, -0.08]
scenario_params = {"exposures": exposures.tolist(), "shocks": crash_shocks}
crash = client.market_risk.hypothetical_multi_factor_scenario(**scenario_params)

print(f"Total P&L: {crash['pnl']:,.0f}")
for name, shock, pnl in zip(factors, crash_shocks, crash["factor_pnl"]):
    print(f"{name:<14}{shock:>8.2%}   {pnl:>12,.0f}")
```

```python check
assert crash["pnl"] < 0
assert max(range(4), key=lambda i: crash["factor_pnl"][i]) == 1, "the rate leg is no longer the one that gains"
assert min(range(4), key=lambda i: crash["factor_pnl"][i]) == 0, "equities are no longer the biggest loss"
```

The scenario costs {{ -crash["pnl"] | ,.0f }} in total. Equities lose {{ -crash["factor_pnl"][0] | ,.0f }} and the credit book {{ -crash["factor_pnl"][2] | ,.0f }}; the fall in yields makes {{ crash["factor_pnl"][1] | ,.0f }} on the bond holdings, which is the hedge doing its job. Now change one number. The version a committee will ask for is the one in which the hedge fails: yields rising while equities fall.

```python run
stagflation_shocks = [-0.25, 0.0100, 0.0250, -0.08]   # the same crash, but yields rise 100bp
stagflation = client.market_risk.hypothetical_multi_factor_scenario(
    exposures=exposures.tolist(), shocks=stagflation_shocks
)
print(f"Flight to quality:  {crash['pnl']:>12,.0f}")
print(f"Yields rise:        {stagflation['pnl']:>12,.0f}")
print(f"Difference:         {stagflation['pnl'] - crash['pnl']:>12,.0f}")
```

The only change is the sign of the yield move, and the loss goes from {{ -crash["pnl"] | ,.0f }} to {{ -stagflation["pnl"] | ,.0f }}. A stress test that assumes the hedge works is not a stress test.

## 4. Reverse: what would it take to lose 3,000,000?

A reverse stress test turns the question around. You state a loss, and pyvar returns the *most plausible* combination of factor moves that causes it, where "plausible" is measured with the factor covariance (here, for a 10-day horizon). It also returns how far from today that scenario is, in standard deviations, so you can ask the same question for several losses and see how remote each one is.

```python run
ten_day_cov = (np.cov(moves, rowvar=False) * 10).tolist()

reverse_by_target = {}
for target in (1_000_000, 2_000_000, 3_000_000):
    reverse_by_target[target] = client.market_risk.reverse_stress_testing(
        exposures=exposures.tolist(), factor_cov=ten_day_cov, target_loss=target
    )

print("Target loss   distance (standard deviations)")
for target, r in reverse_by_target.items():
    print(f"{target:>11,}   {r['magnitude']:>6.1f}")

reverse = reverse_by_target[3_000_000]
shock = np.array(reverse["shock"])
print()
print("The most plausible way to lose 3,000,000:")
for name, move in zip(factors, shock):
    print(f"  {name:<14}{move:>8.2%}")
print(f"Check, exposures x shock: {float(exposures @ shock):,.0f}")
```

```python check
assert abs(float(exposures @ shock) - reverse["achieved_loss"]) < 1.0
distance = float(np.sqrt(shock @ np.linalg.solve(np.array(ten_day_cov), shock)))
assert abs(distance - reverse["magnitude"]) < 1e-3 * reverse["magnitude"], "magnitude is no longer the Mahalanobis distance"
m = [r["magnitude"] for r in reverse_by_target.values()]
assert m[0] < m[1] < m[2] and abs(m[2] / m[0] - 3.0) < 1e-6, "for linear exposures the distance should scale with the loss"
```

A loss of 1,000,000 over 10 days is {{ reverse_by_target[1000000]["magnitude"] | .1f }} standard deviations from today under this covariance; 3,000,000 is {{ reverse["magnitude"] | .1f }}, three times as far, because the exposures are linear. The scenario that costs 3,000,000 is {{ shock[0] * 100 | .1f }}% on equities, {{ shock[1] * 10000 | .0f }}bp on the yield, {{ shock[2] * 10000 | .0f }}bp on credit spreads and {{ shock[3] * 100 | .1f }}% on the currency. The distance is the square root of shock' times the inverse covariance times shock; the last line of the output is the check you can do yourself, exposures times shock reproduces the target.

The table is the useful result. Decide how many standard deviations your committee treats as the edge of plausible, and read the loss off it. A loss that sits far beyond that edge is not a worry on this covariance; a loss inside it is one.

## The same call from REST, a notebook and Claude Code

Every call above is one POST. Here is the hypothetical scenario from section 3 through the three other surfaces.

```surfaces
{
  "domain": "market-risk",
  "function": "hypothetical_multi_factor_scenario",
  "params": "scenario_params",
  "result": "crash",
  "prompt": "Using pyvar, what is the P&L of my book under a 25% equity fall, a 100bp fall in yields, 250bp wider credit spreads and an 8% fall in the currency? My exposures per unit move are 6m, -54m, -25m and 2m."
}
```

## What to check before you rely on it

- **Exposures are linear.** These functions multiply exposures by moves. A book with options needs the exposures re-estimated at each scenario (or full revaluation): for that, price the scenario with the derivatives functions.
- **Sign and unit conventions.** Yields and spreads are in decimal (0.01 is 100bp) and the exposure is per 1.00 of that decimal. A wrong unit is the commonest stress-test error; check one factor by hand, as the first table does.
- **Replay is a sample, not a forecast.** It is only as severe as the worst period in your history.
- **Not advice.** The numbers come from synthetic data.

## Where to go next

- The VaR report for a book like this one: [Your daily VaR report](market-risk-daily-var-report.md).
- The 71 market-risk functions, including the FRTB stress functions, are on the [market risk page](https://www.pyvar.com/domain-market-risk.html).
- Run the same functions from your own tools: the [REST guide](https://www.pyvar.com/guide-rest-api.html), the [client guide](https://www.pyvar.com/guide-pyvar-client.html), the [Jupyter guide](https://www.pyvar.com/guide-pyvar-jupyter.html) and the [Claude plugins guide](https://www.pyvar.com/guide-claude-plugins.html).
