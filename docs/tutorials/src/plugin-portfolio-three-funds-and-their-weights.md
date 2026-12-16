---
title: Ask Claude Code for portfolio weights: a mean-variance optimisation with the portfolio-analytics plugin
domain: portfolio
kind: plugin
plugin: pyvar-portfolio-analytics
level: beginner
minutes: 10
calls: 3
short: Ask Claude for portfolio weights
summary: Install the portfolio-analytics plugin, ask Claude Code for the mean-variance weights of three funds, see how a more cautious investor's weights differ, and check the tool calls.
---

# Ask Claude Code for portfolio weights: a mean-variance optimisation with the portfolio-analytics plugin

Given what you expect three funds to return and how they move together, what mix should you hold? That is the mean-variance question, and with the portfolio-analytics plugin installed you can put it to Claude Code in plain English and have pyvar solve it. The interesting part is not the weights but what they depend on, and that is what this page shows.

**You will** install two plugins, ask for the weights of a three-fund portfolio, ask again for a more cautious investor, and read what changed.

**You need** [Claude Code](https://code.claude.com/docs/en/overview) and [uv](https://docs.astral.sh/uv/) on your PATH (the pyvar-mcp plugin starts its server with `uvx`). You do not need a pyvar API key: the function on this page is among the 30 that work with no sign-up.

## 1. Install the plugins

```text
/plugin marketplace add fibtecltd/pyvar
/plugin install pyvar-mcp@pyvar-marketplace
/plugin install pyvar-portfolio-analytics@pyvar-marketplace
```

pyvar-mcp gives Claude the tools, and pyvar-portfolio-analytics tells it which of the 50 portfolio functions fits a question. [The first page of this series](plugin-market-risk-var-and-drivers.md) says more about both, about the API-key prompt and about the 30 functions that need no key. If the tools do not show up, run `/reload-plugins` and check that `/mcp` lists `pyvar` as connected.

## 2. The three funds

An equity fund, a bond fund and a cash fund have expected annual returns of 9%, 6% and 3%, and annual volatilities of 20%, 15% and 10%. The covariance matrix of their annual returns, which is what the optimiser takes, is:

```text
equity  [0.0400, 0.0060, 0.0020]
bonds   [0.0060, 0.0225, 0.0030]
cash    [0.0020, 0.0030, 0.0100]
```

The inputs are annual figures, which matters below: pyvar's optimiser reports its return, volatility and Sharpe ratio after annualising per-period inputs, with 252 periods a year unless told otherwise.

## 3. Ask, and name pyvar

Type this to Claude Code:

> Three funds have expected annual returns of 9%, 6% and 3%, and an annual covariance matrix of [[0.0400, 0.0060, 0.0020], [0.0060, 0.0225, 0.0030], [0.0020, 0.0030, 0.0100]]. The risk-free rate is 2% and my risk aversion is 3. Use pyvar to find the mean-variance optimal long-only weights. The inputs are annual figures.

Name pyvar in the request, as on the first page, and look for the tool call in the transcript. Without it, Claude may solve the optimisation itself, and then the weights are Claude's, not pyvar's.

## 4. What Claude does

Here is the reply in Claude Code:

![Claude Code's reply to the mean-variance request: expected return 7.33%, volatility 13.18% and Sharpe ratio 0.404, with a note that it set periods_per_year to 1 because the inputs are annual.](img/plugin-portfolio-three-funds-and-their-weights-1-answer.png)

*The screenshots on these pages are real Claude Code sessions in a terminal with the pyvar plugins installed; the tools answered from a local copy of the pyvar API running the same code. Your reply will differ in wording, and the numbers should not.*

Claude Code folds the tool calls into one line, "Called plugin:pyvar-mcp:pyvar". Press `ctrl+o` to open the detailed transcript, which shows each call with its arguments and result, and `ctrl+o` again to close it:

![The detailed transcript for the mean-variance request, showing the mean_variance_optimisation call with periods_per_year set to 1 and its result.](img/plugin-portfolio-three-funds-and-their-weights-1-tools.png)

Claude passes the returns and the matrix to `mean_variance_optimisation`. The last sentence of the request matters: it is what lets Claude set `periods_per_year` to 1, because the inputs are already annual. Here is the call, made for these figures by the real pyvar-mcp server, once through the generic tool and once through the function's own tool, and checked against the Python client:

```python check
from pyvar_client import Client

client = Client()  # reads PYVAR_API_KEY

cov = [[0.0400, 0.0060, 0.0020], [0.0060, 0.0225, 0.0030], [0.0020, 0.0030, 0.0100]]
mv_params = {
    "mean_returns": [0.09, 0.06, 0.03],
    "cov_matrix": cov,
    "risk_aversion": 3.0,
    "risk_free": 0.02,
    "periods_per_year": 1,
}
mv = client.portfolio.mean_variance_optimisation(**mv_params)
assert mv["success"] and abs(sum(mv["weights"]) - 1) < 1e-6 and min(mv["weights"]) >= 0
assert mv["weights"][0] > mv["weights"][1] > mv["weights"][2]

# the same annual figures left at the default 252 periods a year: same weights, wrong reported figures
defaulted = client.portfolio.mean_variance_optimisation(
    **{k: v for k, v in mv_params.items() if k != "periods_per_year"}
)
assert defaulted["weights"] == mv["weights"] and defaulted["return"] > 50 * mv["return"]
```

```claude
{"domain": "portfolio", "function": "mean_variance_optimisation", "params": "mv_params", "result": "mv"}
```

The weights are **{{ mv["weights"][0] | .1%}} in the equity fund, {{ mv["weights"][1] | .1%}} in bonds and {{ mv["weights"][2] | .1%}} in cash**. The portfolio's expected return is {{ mv["return"] | .2%}}, its volatility {{ mv["volatility"] | .2%}} and its Sharpe ratio {{ mv["sharpe"] | .2f }}. With a risk aversion of 3 the optimiser takes a good deal of equity risk for the extra return and keeps a small holding in cash.

## 5. A more cautious investor

> Now redo it for a more cautious investor with a risk aversion of 8.

![Claude Code's reply for a risk aversion of 8: expected return 5.47%, volatility 9.43% and Sharpe ratio 0.369, with most of the portfolio moved into the lowest-risk fund.](img/plugin-portfolio-three-funds-and-their-weights-2-answer.png)

```python check
cautious_params = {**mv_params, "risk_aversion": 8.0}
cautious = client.portfolio.mean_variance_optimisation(**cautious_params)
assert cautious["weights"][0] < mv["weights"][0] and cautious["weights"][2] > mv["weights"][2]
assert cautious["volatility"] < mv["volatility"] and cautious["return"] < mv["return"]
```

```claude
{"domain": "portfolio", "function": "mean_variance_optimisation", "params": "cautious_params", "result": "cautious"}
```

The weights move to {{ cautious["weights"][0] | .1%}}, {{ cautious["weights"][1] | .1%}} and {{ cautious["weights"][2] | .1%}}: less equity, more cash. The expected return falls to {{ cautious["return"] | .2%}} and the volatility to {{ cautious["volatility"] | .2%}}. The Sharpe ratio is lower too ({{ cautious["sharpe"] | .2f }} against {{ mv["sharpe"] | .2f }}), because a risk-averse investor is not trying to maximise it: risk aversion is the one number in this request that is a preference rather than a measurement, and moving it from 3 to 8 takes {{ mv["weights"][0] - cautious["weights"][0] | .0%}} of the portfolio out of the equity fund.

## What to check before you rely on it

- **The inputs are yours, and they are estimates.** Expected returns are the weakest input to any optimiser, and mean-variance weights react strongly to small changes in them. [Build a portfolio](portfolio-build-a-portfolio.md) shows how much.
- **Check `periods_per_year` in the tool call.** The optimiser's default is 252, for daily inputs. If your figures are annual and the tool call leaves it at 252, the weights are the same but the reported return, volatility and Sharpe ratio are scaled wrongly: for this request the return would read {{ defaulted["return"] | .0%}}. Saying "the inputs are annual figures" in the request, as above, is what prevents it.
- **Look for the tool call.** If the transcript shows no call to a pyvar tool, the answer did not come from pyvar. Ask Claude to show you the arguments it sent.
- **Everything else in the reply is Claude's.** Commentary that the tool results do not contain comes from Claude's memory: check it before you act on it.
- **Free allowance.** With no key, the plugin works through an anonymous ticket ({{ TRIAL_DAILY }} calls a day, {{ TRIAL_TOTAL }} in all). This page needs two calls, and more if Claude has to retry.

The data in this tutorial is synthetic and the page is not investment advice.

## Where next

- [Build a portfolio: four ways to turn the same data into weights](portfolio-build-a-portfolio.md) compares mean-variance with three other methods.
- [Judge the result](portfolio-judge-the-result.md) measures a portfolio once you have one.
- The [plugins guide](https://www.pyvar.com/guide-claude-plugins.html) explains how the 14 plugins fit together.
