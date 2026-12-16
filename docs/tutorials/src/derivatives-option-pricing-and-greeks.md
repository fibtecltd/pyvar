---
title: Price an option and read its Greeks: Black-Scholes, Monte Carlo and early exercise
domain: derivatives
level: beginner
minutes: 20
calls: 10
short: Option prices and Greeks
summary: Price a European option in closed form, read its Greeks and check them by bumping the inputs, cross-check with Monte Carlo, and price an American put that can be exercised early.
---

# Price an option and read its Greeks: Black-Scholes, Monte Carlo and early exercise

An option has a price and a set of sensitivities: how much the price moves when the underlying, the volatility, time or the interest rate moves. The sensitivities (the **Greeks**) are what a trader hedges and a risk manager limits. This tutorial prices one option three ways and then shows what the Greeks mean by checking them against re-pricing.

**You will build** a small option desk calculation: the closed-form price, the Greeks and a delta hedge, a Monte Carlo check, and an American put. Five pyvar functions; the Python code makes [[CALLS]] API calls and a free key allows {{ FREE_DAILY }} a day.

**You need** a free pyvar API key ([how to get one](https://www.pyvar.com/guide-rest-api.html)), Python 3.11 or later, and:

```bash
pip install pyvar-client
export PYVAR_API_KEY=pyvar_...
```

The market data is invented. The outputs on this page were produced by running exactly these blocks.

## 1. The option

A one-year at-the-money option on a stock at 100, with a 4% continuously compounded rate and 25% volatility.

```python run
import math
from pyvar_client import Client

client = Client()  # reads PYVAR_API_KEY
dv = client.derivatives

contract = dict(spot=100, strike=100, rate=0.04, sigma=0.25, tau=1.0)

call = dv.black_scholes_european_option(**contract, option_type="call")
put = dv.black_scholes_european_option(**contract, option_type="put")
print(f"European call: {call['price']:.4f}")
print(f"European put:  {put['price']:.4f}")
```

```python check
parity = call["price"] - put["price"]
assert abs(parity - (contract["spot"] - contract["strike"] * math.exp(-contract["rate"] * contract["tau"]))) < 1e-4
assert call["price"] > put["price"]
```

The call is worth {{ call["price"] | .2f }} and the put {{ put["price"] | .2f }}. The call is dearer because the rate makes the forward price higher than the spot. Their difference, {{ call["price"] - put["price"] | .4f }}, is not a coincidence: put-call parity says it must equal `spot - strike x exp(-rate x time)`, which is {{ contract["spot"] - contract["strike"] * math.exp(-contract["rate"] * contract["tau"]) | .4f }}. If a price you are given breaks it, one of the inputs is wrong.

## 2. The Greeks

```python run
greeks = dv.black_scholes_greeks(**contract, option_type="call")
for name in ("delta", "gamma", "vega", "theta", "rho"):
    print(f"{name:<6}{greeks[name]:>10.4f}")
```

What each number means, and the unit it comes in:

- **Delta**, {{ greeks["delta"] | .3f }}: the call gains about 0.61 for each 1 the stock rises.
- **Gamma**, {{ greeks["gamma"] | .4f }}: how much delta itself changes for a 1 rise in the stock.
- **Vega**, {{ greeks["vega"] | .1f }}: the change in price for a change of **1.00** in volatility, so a one-percentage-point rise adds about {{ greeks["vega"] / 100 | .3f }}.
- **Theta**, {{ greeks["theta"] | .2f }}: the change in price per **year** that passes, so about {{ greeks["theta"] / 365 | .3f }} a day.
- **Rho**, {{ greeks["rho"] | .1f }}: the change in price for a change of **1.00** in the rate, so a one-point rise in rates adds about {{ greeks["rho"] / 100 | .3f }}.

Units are where Greeks go wrong in practice. The cheapest way to be sure what you have is to bump the input and re-price. Do that for each Greek: the stock (delta and gamma), volatility (vega), one day of time (theta) and the rate (rho).

```python run
spot_up = dv.black_scholes_european_option(**{**contract, "spot": 101}, option_type="call")
vol_up = dv.black_scholes_european_option(**{**contract, "sigma": 0.26}, option_type="call")
one_day = dv.black_scholes_european_option(**{**contract, "tau": 1 - 1 / 365}, option_type="call")
rate_up = dv.black_scholes_european_option(**{**contract, "rate": 0.05}, option_type="call")

actual_move = spot_up["price"] - call["price"]
print(f"Stock 100 -> 101:      price moves {actual_move:+.4f}; delta says {greeks['delta']:+.4f}; delta + gamma/2 says {greeks['delta'] + greeks['gamma'] / 2:+.4f}")
print(f"Volatility 25% -> 26%: price moves {vol_up['price'] - call['price']:+.4f}; vega / 100 says {greeks['vega'] / 100:+.4f}")
print(f"One day passes:        price moves {one_day['price'] - call['price']:+.4f}; theta / 365 says {greeks['theta'] / 365:+.4f}")
print(f"Rate 4% -> 5%:         price moves {rate_up['price'] - call['price']:+.4f}; rho / 100 says {greeks['rho'] / 100:+.4f}")
```

```python check
assert abs(actual_move - (greeks["delta"] + greeks["gamma"] / 2)) < 2e-3
assert abs((vol_up["price"] - call["price"]) - greeks["vega"] / 100) < 5e-3
assert abs((one_day["price"] - call["price"]) - greeks["theta"] / 365) < 1e-3
assert abs((rate_up["price"] - call["price"]) - greeks["rho"] / 100) < 1e-2
```

A 1 rise in the stock moves the price by {{ actual_move | .4f }}: more than delta alone ({{ greeks["delta"] | .4f }}), and almost exactly delta plus half of gamma ({{ greeks["delta"] + greeks["gamma"] / 2 | .4f }}). That is gamma at work: the delta grows as the stock rises. A one-point rise in volatility moves the price by {{ vol_up["price"] - call["price"] | .4f }}, which matches vega divided by 100. One day of time decay costs {{ -(one_day["price"] - call["price"]) | .4f }}, which matches theta divided by 365, and a one-point rise in the rate adds {{ rate_up["price"] - call["price"] | .4f }}, close to rho divided by 100 (the small difference is rho's own curvature). So these Greeks are per 1.00 of volatility and rate, and per year of time.

## 3. A delta hedge, and what it misses

Suppose the desk sold 10,000 of these calls. Delta says to buy {{ greeks["delta"] * 10000 | ,.0f }} shares against them. If the stock then moves up by 1:

```python run
contracts = 10_000
shares = greeks["delta"] * contracts
option_pnl = -contracts * actual_move       # short the calls
stock_pnl = shares * 1.0                    # long the shares, stock +1
print(f"Shares bought as the hedge: {shares:,.0f}")
print(f"Loss on the short calls:    {option_pnl:>10,.0f}")
print(f"Gain on the shares:         {stock_pnl:>10,.0f}")
print(f"Hedged result:              {option_pnl + stock_pnl:>10,.0f}")
```

```python check
assert option_pnl + stock_pnl < 0 and abs(option_pnl + stock_pnl) < 0.02 * abs(option_pnl)
```

The hedge covers all but {{ -(option_pnl + stock_pnl) | ,.0f }} of the {{ -option_pnl | ,.0f }} loss on the options. The remainder is the gamma: the desk is short gamma, so a move in either direction costs it something, and the bigger the move the more it costs. That is the risk a delta hedge does not remove, and why desks watch gamma and vega separately.

## 4. A second opinion by Monte Carlo

Monte Carlo prices the same option by simulating the stock and averaging the payoff, and tells you how uncertain the answer is.

```python run
mc = dv.monte_carlo_option_pricer(**contract, n_simulations=100_000, option_type="call", seed=7)
error = (mc["price"] - call["price"]) / mc["std_error"]
print(f"Monte Carlo: {mc['price']:.4f} +/- {mc['std_error']:.4f} ({mc['n_simulations']:,} paths)")
print(f"Black-Scholes: {call['price']:.4f}   difference {mc['price'] - call['price']:+.4f} = {error:+.1f} standard errors")
```

```python check
assert abs(error) < 3
```

The simulation lands within {{ abs(error) | .1f }} standard error of the closed form ({{ mc["price"] | .4f }} against {{ call["price"] | .4f }}), which is the agreement you expect from an unbiased estimate. Monte Carlo is slower and noisier for a plain option, but it does not need a formula, which is why it is the tool for the exotic payoffs where none exists.

## 5. An American put

An American option can be exercised at any time. For a put that matters: with a positive interest rate, receiving the strike early is worth something. There is no closed form; `american_option_lsm` uses the Longstaff-Schwartz Monte Carlo method, and a binomial tree gives an independent answer.

```python run
american = dv.american_option_lsm(
    **contract, option_type="put", n_simulations=50_000, n_steps=50, seed=7, greeks=True
)
tree = dv.binomial_tree_option_pricer(**contract, option_type="put", style="american", n_steps=500)
premium = american["price"] - put["price"]
print(f"European put (Black-Scholes):      {put['price']:.4f}")
print(f"American put (Longstaff-Schwartz): {american['price']:.4f}   delta {american['delta']:.3f}")
print(f"American put (binomial tree):      {tree['price']:.4f}")
print(f"Early-exercise premium:            {premium:.4f}")
```

```python check
assert abs(american["price"] - tree["price"]) < 0.05
assert premium > 0.2
```

The American put is worth {{ american["price"] | .2f }}, {{ premium | .2f }} more than the European put, and the two independent methods agree to within {{ abs(american["price"] - tree["price"]) | .3f }}. That {{ premium | .2f }} is the value of the right to exercise early. The put's delta is {{ american["delta"] | .3f }}: negative, as it should be for a put, and with `greeks=True` the function returns all five Greeks by bump-and-reprice.

## The same call from REST, a notebook and Claude Code

Here is the Greeks calculation from section 2 through the three other surfaces.

```python run
greeks_params = {**contract, "option_type": "call"}
```

```surfaces
{
  "domain": "derivatives",
  "function": "black_scholes_greeks",
  "params": "greeks_params",
  "result": "greeks",
  "prompt": "Using pyvar, what are the Black-Scholes Greeks of a one-year at-the-money call with a 100 spot and strike, 4% rate and 25% volatility?"
}
```

## What to check before you rely on it

- **Black-Scholes assumptions.** One constant volatility, continuous trading, no jumps. Real options trade at different implied volatilities by strike and maturity (the smile); see `volatility_surface_implied_vol`, `sabr_volatility_model` and the other model functions for that.
- **Greek units.** Vega and rho are per 1.00, theta is per year here. Divide before you compare with a trading system that quotes per point or per day.
- **Monte Carlo is noisy.** Report the standard error, fix the seed, and use enough paths. The American function's error depends on the number of paths and exercise dates too.
- **Dividends.** Both pricing functions take a continuous `div_yield`; discrete dividends need a different treatment.
- **Not advice.** The market data is invented.

## Where to go next

- Price the rates side: [A curve, a bond and a swap](derivatives-curve-bond-and-swap.md).
- The 62 derivatives functions are on the [derivatives page](https://www.pyvar.com/domain-derivatives.html).
- Run the same functions from your own tools: the [REST guide](https://www.pyvar.com/guide-rest-api.html), the [client guide](https://www.pyvar.com/guide-pyvar-client.html), the [Jupyter guide](https://www.pyvar.com/guide-pyvar-jupyter.html) and the [Claude plugins guide](https://www.pyvar.com/guide-claude-plugins.html).
