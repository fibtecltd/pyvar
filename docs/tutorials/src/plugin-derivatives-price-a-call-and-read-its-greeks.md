---
title: Ask Claude Code to price an option and read its Greeks with the derivatives plugin
domain: derivatives
kind: plugin
plugin: pyvar-derivatives
level: beginner
minutes: 10
calls: 5
short: Ask Claude to price an option
summary: Install the derivatives plugin, ask Claude Code for the price of a European call and put and the call's Greeks, read the tool calls, and check that the answers hang together.
---

# Ask Claude Code to price an option and read its Greeks with the derivatives plugin

An option desk's everyday questions are *what is it worth, and how does that change when the market moves?* With the derivatives plugin installed you can put both to Claude Code in plain English and have pyvar price the option and compute its sensitivities, with the numbers you would otherwise get from a spreadsheet or a pricing library.

**You will** install two plugins, ask for the price of a call and a put, ask for the call's Greeks, and see what a rise in volatility does.

**You need** [Claude Code](https://code.claude.com/docs/en/overview) and [uv](https://docs.astral.sh/uv/) on your PATH (the pyvar-mcp plugin starts its server with `uvx`). You do not need a pyvar API key: both functions on this page are among the 30 that work with no sign-up.

## 1. Install the plugins

```text
/plugin marketplace add fibtecltd/pyvar
/plugin install pyvar-mcp@pyvar-marketplace
/plugin install pyvar-derivatives@pyvar-marketplace
```

pyvar-mcp gives Claude the tools, and pyvar-derivatives tells it which of the 62 derivatives functions fits a question. [The first page of this series](plugin-market-risk-var-and-drivers.md) says more about both, about the API-key prompt and about the 30 functions that need no key. If the tools do not show up, run `/reload-plugins` and check that `/mcp` lists `pyvar` as connected.

## 2. The option

A stock trades at 100. You want a six-month European option with a strike of 105, with a continuously compounded risk-free rate of 4% and an annual volatility of 25%, and no dividends.

## 3. Ask, and name pyvar

Type this to Claude Code:

> Price a six-month European call and put on a stock at 100 with strike 105, a risk-free rate of 4% and volatility of 25%. Use pyvar, and give me the call's Greeks too.

Name pyvar in the request, as on the first page, and look for the tool call in the transcript. Without it, Claude may price the option from memory of the formula, and then the number is Claude's, not pyvar's.

## 4. What Claude does

Here is the reply in Claude Code:

![Claude Code loading the pyvar-derivatives skill and replying with the call and put prices, 5.7799 and 8.7008, a put-call parity check, and the call's Greeks.](img/plugin-derivatives-price-a-call-and-read-its-greeks-1-answer.png)

*The screenshots on these pages are real Claude Code sessions in a terminal with the pyvar plugins installed; the tools answered from a local copy of the pyvar API running the same code. Your reply will differ in wording, and the numbers should not.*

Claude Code folds the tool calls into one line, "Called plugin:pyvar-mcp:pyvar". Press `ctrl+o` to open the detailed transcript, which shows each call with its arguments and result, and `ctrl+o` again to close it:

![The detailed transcript for the option request, showing the black_scholes_european_option calls for the call and the put and the black_scholes_greeks call, with their arguments and results.](img/plugin-derivatives-price-a-call-and-read-its-greeks-1-tools.png)

Two functions answer the request: `black_scholes_european_option` for the prices, called once for the call and once for the put, and `black_scholes_greeks` for the sensitivities. Here are the calls, made for this option by the real pyvar-mcp server, once through the generic tool and once through each function's own tool, and checked against the Python client. First the call:

```python check
import math

from pyvar_client import Client

client = Client()  # reads PYVAR_API_KEY

option = {"spot": 100, "strike": 105, "rate": 0.04, "sigma": 0.25, "tau": 0.5}
call = client.derivatives.black_scholes_european_option(**option)
put_params = {**option, "option_type": "put"}
put = client.derivatives.black_scholes_european_option(**put_params)

# put-call parity: C - P = S - K exp(-r tau), with no dividends
parity_gap = (call["price"] - put["price"]) - (100 - 105 * math.exp(-0.04 * 0.5))
assert abs(parity_gap) < 1e-6
```

```claude
{"domain": "derivatives", "function": "black_scholes_european_option", "params": "option", "result": "call"}
```

The call is worth **{{ call["price"] | .2f }}**. The put, by the same function with `option_type` set to `"put"`:

```claude
{"domain": "derivatives", "function": "black_scholes_european_option", "params": "put_params", "result": "put"}
```

is worth **{{ put["price"] | .2f }}**. The two prices are tied together by put-call parity: the call minus the put is {{ call["price"] - put["price"] | .3f }}, which is the spot minus the discounted strike, as it should be. If the prices in Claude's reply do not satisfy that, they did not come from the tool results.

## 5. The Greeks

```python check
greeks = client.derivatives.black_scholes_greeks(**option)
assert 0 < greeks["delta"] < 1 and greeks["gamma"] > 0 and greeks["vega"] > 0 and greeks["theta"] < 0

# vega is the change in price for a change of 1.00 in volatility: one volatility point is a hundredth
bumped = client.derivatives.black_scholes_european_option(**{**option, "sigma": 0.26})
bump_gap = bumped["price"] - call["price"]
assert abs(bump_gap - greeks["vega"] * 0.01) < 0.01 * greeks["vega"] * 0.02
```

```claude
{"domain": "derivatives", "function": "black_scholes_greeks", "params": "option", "result": "greeks"}
```

The call's delta is {{ greeks["delta"] | .3f }}: the price moves by about {{ greeks["delta"] | .2f }} for a move of 1 in the stock. Gamma is {{ greeks["gamma"] | .4f }}, the change in delta for the same move. Vega is {{ greeks["vega"] | .2f }}, which is the change in price for a change of 1.00 in volatility, so a volatility point is worth {{ greeks["vega"] / 100 | .2f }}: raising the volatility from 25% to 26% adds {{ bump_gap | .2f }} to the price. Theta is {{ greeks["theta"] | .2f }} per year, about {{ greeks["theta"] / 365 | .3f }} a day. Rho is {{ greeks["rho"] | .2f }}.

Greeks come in different units, so ask Claude to say which: the function documents theta as per year and gives vega per unit of volatility, not per point, and a reply that quotes them as "per day" or "per 1%" has converted them.

## 6. A rise in volatility

> What is the call worth if the volatility is 30%?

![Claude Code's reply when the volatility is 30%: the call is worth 7.1884 against 5.7799, in line with the vega estimate.](img/plugin-derivatives-price-a-call-and-read-its-greeks-2-answer.png)

```python check
vol_params = {**option, "sigma": 0.30}
vol_call = client.derivatives.black_scholes_european_option(**vol_params)
assert vol_call["price"] > call["price"]
five_vegas = greeks["vega"] * 0.05
five_points = vol_call["price"] - call["price"]
assert abs(five_points - five_vegas) < 0.05 * five_vegas  # a slope at one point is close, not exact
```

```claude
{"domain": "derivatives", "function": "black_scholes_european_option", "params": "vol_params", "result": "vol_call"}
```

At a volatility of 30% the call is worth {{ vol_call["price"] | .2f }}, up from {{ call["price"] | .2f }}. Five volatility points add {{ five_points | .3f }}, close to the {{ five_vegas | .3f }} that five times the vega suggests. A Greek is a slope at one point, not a forecast, so the two differ a little.

## What to check before you rely on it

- **The model is Black-Scholes.** It assumes constant volatility and a lognormal stock, and prices a European option, one that can only be exercised at expiry. For early exercise or a volatility smile you need other functions, as in [Price an option and read its Greeks](derivatives-option-pricing-and-greeks.md).
- **The inputs are yours.** Time to maturity is in years and the rate is continuously compounded: 0.5 for six months, 0.04 for 4%. A reply that sends 6 for six months has sent the wrong unit; the tool call is where to look.
- **Look for the tool call.** If the transcript shows no call to a pyvar tool, the answer did not come from pyvar. Ask Claude to show you the arguments it sent.
- **Everything else in the reply is Claude's.** Commentary that the tool results do not contain comes from Claude's memory: check it before you act on it.
- **Free allowance.** With no key, the plugin works through an anonymous ticket ({{ TRIAL_DAILY }} calls a day, {{ TRIAL_TOTAL }} in all). This page needs four calls, and more if Claude has to retry.

The data in this tutorial is synthetic and the page is not investment advice.

## Where next

- [Price an option and read its Greeks](derivatives-option-pricing-and-greeks.md) adds Monte Carlo and early exercise.
- [A curve, a bond and a swap](derivatives-curve-bond-and-swap.md) takes the fixed-income side.
- The [plugins guide](https://www.pyvar.com/guide-claude-plugins.html) explains how the 14 plugins fit together.
