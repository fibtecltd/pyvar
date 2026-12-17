---
title: Ask Claude Code for a VaR and what drives it: the market-risk plugin
domain: market-risk
kind: plugin
plugin: pyvar-market-risk
level: beginner
minutes: 10
calls: 5
short: Ask Claude for a VaR
summary: Install the market-risk plugin and pyvar-mcp, ask Claude Code for the VaR of a three-position book and what drives it, read the tool calls it makes, and check the answer.
---

# Ask Claude Code for a VaR and what drives it: the market-risk plugin

The quickest way to get a pyvar number is to ask for it. With two plugins installed, Claude Code can call pyvar for you: you describe the book in plain English, it picks the function, sends the numbers and reads the answer back. This tutorial does that for the question a risk team asks first, *how much could this book lose in a bad day, and which position is responsible?*, and shows how to tell that the answer came from pyvar and not from Claude's own arithmetic.

**You will** install two plugins, ask for a one-day VaR and its drivers, read the tool calls Claude makes, and follow up with a what-if.

**You need** [Claude Code](https://code.claude.com/docs/en/overview), [uv](https://docs.astral.sh/uv/) on your PATH (the pyvar-mcp plugin starts its server with `uvx`), and, only for the small snippet in step 2 that prints the matrix, Python 3.11 or later with numpy. You do not need a pyvar API key for this page: the two functions it uses are among the 30 that work with no sign-up.

## 1. Install the two plugins

Two plugins work together. **pyvar-mcp** gives Claude the tools: it starts a server that exposes every pyvar function, 385 of them, plus two generic tools, `list_pyvar_functions` and `call_pyvar_function`. **pyvar-market-risk** is a skill: it tells Claude which market-risk function fits a question, what to send and how to read the answer. In Claude Code:

```text
/plugin marketplace add fibtecltd/pyvar
/plugin install pyvar-mcp@pyvar-marketplace
/plugin install pyvar-market-risk@pyvar-marketplace
```

Installing pyvar-mcp does not stop to ask for a pyvar API key in Claude Code 2.1.351 (other versions may ask): the key is an optional plugin setting. Leave it empty to use the 30 no-sign-up functions, a few calls a day; for every function and the higher limits, create a free key at [pyvar.com](https://www.pyvar.com#get-api-key) and set it in the plugin's settings. Do not paste a key into the chat.

![Claude Code after '/plugin install pyvar-market-risk@pyvar-marketplace': 'Installed pyvar-market-risk. Plugin is now active.'](img/plugin-market-risk-var-and-drivers-install-1-market-risk.png)
 If the new tools do not show up, run `/reload-plugins`, and check that `/mcp` lists `pyvar` as connected.

## 2. The book

The book is worth 10,000,000 and holds three positions. A risk system would give you the daily volatilities and correlations; the covariance matrix that pyvar's VaR functions take is built from them. This snippet builds it and prints the rows in the form you will paste into the request:

```python run
import numpy as np

names = ["equities", "bonds", "FX"]
weights = np.array([0.50, 0.30, 0.20])
daily_vol = np.array([0.012, 0.004, 0.006])
corr = np.array([
    [ 1.0, -0.3, 0.1],
    [-0.3,  1.0, 0.0],
    [ 0.1,  0.0, 1.0],
])
cov = np.outer(daily_vol, daily_vol) * corr
book_value = 10_000_000

for name, w, row in zip(names, weights, cov):
    print(f"{name:9} weight {w:.0%}   covariance row: [" + ", ".join(f"{x:.7f}" for x in row) + "]")
```

The covariance is per day. Equities are the volatile position and bonds are slightly negatively correlated with them, which matters for the answer.

## 3. Ask, and name pyvar

Type this to Claude Code:

> My book is worth 10,000,000: 50% equities, 30% bonds and 20% FX. The daily covariance matrix of their returns is [[0.0001440, -0.0000144, 0.0000072], [-0.0000144, 0.0000160, 0.0000000], [0.0000072, 0.0000000, 0.0000360]]. Use pyvar to give me the 99% one-day parametric VaR and tell me which position contributes most to it.

Say "use pyvar" or name the function. When we asked a question Claude could answer from the data in front of it, without those words, it did the arithmetic itself and never called pyvar, and its answer included a capital multiplier recalled from memory. That is a reasonable thing for a general assistant to do and the wrong thing for a number you may have to defend. After every request, look for the tool call in the transcript, as in the next step. An answer with no tool call is Claude's arithmetic, not pyvar's.

## 4. What Claude does

Here is the reply in Claude Code:

![Claude Code in a terminal: the request about a 10,000,000 book of 50% equities, 30% bonds and 20% FX, the line 'Called plugin:pyvar-mcp:pyvar 2 times', and the reply: a 99% one-day VaR of about 139,581 with component VaR of 133,998 for equities, -2,792 for bonds and 8,375 for FX.](img/plugin-market-risk-var-and-drivers-1-answer.png)

*The install screenshot in section 1 and the two screenshots of this request are one real Claude Code session in a terminal (the terminal app, version 2.1.351), after a fresh install of both plugins from the marketplace with no key set; both calls were answered by pyvar.com. The screenshot of the follow-up in section 5 was taken earlier, with the plugins loaded from a local directory and a local copy of the pyvar API running the same code. Your reply will differ in wording, and the numbers should not.*

Claude Code folds the tool calls into one line, "Called plugin:pyvar-mcp:pyvar". Press `ctrl+o` to open the detailed transcript, which shows each call with its arguments and result, and `ctrl+o` again to close it:

![The same session after pressing ctrl+o: the detailed transcript shows the parametric_delta_normal_var and component_var calls with their arguments, the JSON results and Claude's reply.](img/plugin-market-risk-var-and-drivers-1-tools.png)

With the plugins installed, Claude finds the right tool by itself: it may load the pyvar-market-risk skill first, and it calls either the generic `call_pyvar_function` tool or the function's own tool. Two functions answer the request, `parametric_delta_normal_var` for the total and `component_var` for the split by position. Here are the calls, made for this page's book by the real pyvar-mcp server, once through the generic tool and once through each function's own tool, and checked against the Python client. First the total:

```python check
from pyvar_client import Client, PyvarError

client = Client()  # reads PYVAR_API_KEY

# the figures the request quotes, to the digits it quotes them
assert [f"{x:.7f}" for x in cov[0]] == ["0.0001440", "-0.0000144", "0.0000072"]
assert [f"{x:.7f}" for x in cov[1]] == ["-0.0000144", "0.0000160", "0.0000000"]
assert [f"{x:.7f}" for x in cov[2]] == ["0.0000072", "0.0000000", "0.0000360"]

var_params = {
    "weights": weights.tolist(),
    "cov_matrix": [[round(float(x), 10) for x in row] for row in cov],
    "portfolio_value": book_value,
    "confidence_level": 0.99,
}
var = client.market_risk.parametric_delta_normal_var(**var_params)
split = client.market_risk.component_var(**var_params)

shares = [c / split["var_abs"] for c in split["component_abs"]]
assert abs(sum(split["component_abs"]) - split["var_abs"]) < 0.05
assert split["var_abs"] == var["var_abs"]
assert max(range(3), key=lambda i: split["component_abs"][i]) == 0
assert split["component_abs"][1] < 0  # the bonds hedge the book
assert abs(var["sigma_p"] - 0.006) < 1e-9
```

```claude
{"domain": "market-risk", "function": "parametric_delta_normal_var", "params": "var_params", "result": "var"}
```

and the split by position:

```claude
{"domain": "market-risk", "function": "component_var", "params": "var_params", "result": "split", "show": ["component_abs", "var_abs"]}
```

The one-day 99% VaR is **{{ var["var_abs"] | ,.0f }}**, which is {{ var["var_pct"] | .2%}} of the book. The split is in the order of the weights, equities, bonds and FX: equities contribute {{ split["component_abs"][0] | ,.0f }}, or {{ shares[0] | .0%}} of the total, FX contributes {{ split["component_abs"][2] | ,.0f }}, and bonds contribute {{ split["component_abs"][1] | ,.0f }}. A negative contribution means the position reduces the risk of the rest: the bonds are a hedge here, and the three numbers add up to the total.

Claude's reply around these results will vary from run to run. The numbers in it should be the ones above; if one is not, the tool call is where to look.

## 5. A what-if

Ask a follow-up and Claude reuses the matrix:

> Move 10 points from equities into bonds and run it again.

![Claude Code's reply to 'Move 10 points from equities into bonds and run it again': the VaR falls to about 112,975 and the bonds' contribution turns positive, at 1,226.](img/plugin-market-risk-var-and-drivers-2-answer.png)

```python check
whatif_params = {**var_params, "weights": [0.40, 0.40, 0.20]}
whatif = client.market_risk.parametric_delta_normal_var(**whatif_params)
whatif_split = client.market_risk.component_var(**whatif_params)
assert whatif["var_abs"] < var["var_abs"]
fall = 1 - whatif["var_abs"] / var["var_abs"]
assert whatif_split["component_abs"][1] > 0  # at 40% the bonds no longer hedge the book
```

```claude
{"domain": "market-risk", "function": "parametric_delta_normal_var", "params": "whatif_params", "result": "whatif"}
```

With 40% in equities and 40% in bonds the VaR is {{ whatif["var_abs"] | ,.0f }}, {{ fall | .0%}} lower. Moving a fifth of the equity position buys that much, because equities are most of the risk and the bonds partly offset them.

Claude will usually re-run the split as well, so that it can say what changed, and in the run we recorded it did:

```claude
{"domain": "market-risk", "function": "component_var", "params": "whatif_params", "result": "whatif_split", "show": ["component_abs", "var_abs"]}
```

The bonds' contribution has changed sign, from {{ split["component_abs"][1] | ,.0f }} to {{ whatif_split["component_abs"][1] | ,.0f }}: with 30% in bonds they offset some of the equity risk, and with 40% their own risk outweighs the offset. A what-if answers more than the one number you asked for.

## 6. When a call fails

Claude has to type every number it sends, in the shape the tool asks for. If something does not fit, pyvar refuses the call and says why, and Claude can read the message and correct itself. Here is what pyvar says if the weights arrive as a labelled dictionary instead of a list:

```python check
try:
    client.market_risk.parametric_delta_normal_var(
        **{**var_params, "weights": {"equities": 0.5, "bonds": 0.3, "fx": 0.2}}
    )
except PyvarError as exc:
    refusal = exc.response_body["detail"][0]
    refusal_status = exc.response_status
else:
    raise AssertionError("weights as a dictionary should be refused")
assert refusal_status == 422 and refusal["loc"][:2] == ["body", "weights"]

weights_schema = mcp_input_schema("parametric_delta_normal_var")["properties"]["weights"]
assert [alt["type"] for alt in weights_schema["anyOf"]] == ["array", "array"]
```

The API answers with status {{ refusal_status }} and, for `weights`, "{{ refusal["msg"] }}". pyvar-mcp 0.3.1 describes `weights` and the other list parameters to Claude as lists, so it sends lists. Version 0.3.0 described them as `object`: in the session we recorded with it, the first two calls for the request above carried dictionaries, were refused with this message, and the next two, with lists, worked. If you see it, check that the plugin is on 0.3.1 or later.

Long series are the practical limit of this way in. We asked Claude for a Basel backtest on a file of 250 days of returns and VaR, three times. Once it did the counting itself without calling pyvar. In the other two its first call to pyvar carried lists of different lengths, because it had retyped the series and dropped a few values, and the API refused it with a 422; one run recovered on the second attempt and in the other neither of two attempts succeeded. Keep what you ask Claude to send to a few dozen values. For a series like that, use the Python client or a notebook, as in [your daily VaR report](market-risk-daily-var-report.md).

## What to check before you rely on it

- **The inputs are yours.** pyvar computes the VaR of the weights and covariance you give it. A parametric VaR assumes normal returns; the [daily VaR report](market-risk-daily-var-report.md) shows how far other methods can differ for a fat-tailed book.
- **Look for the tool call.** If the transcript shows no call to a pyvar tool, the answer did not come from pyvar. Ask Claude to show you the arguments it sent.
- **Everything else in the reply is Claude's.** Commentary, thresholds and capital figures that the tool results do not contain come from Claude's memory: check them against your rulebook.
- **Free allowance.** With no key, the plugin works through an anonymous ticket ({{ TRIAL_DAILY }} calls a day, {{ TRIAL_TOTAL }} in all). This page needs four calls, and more if Claude has to retry.

The data in this tutorial is synthetic and the page is not investment or regulatory advice.

## Where next

- [Your daily VaR report](market-risk-daily-var-report.md) builds four VaRs for a book from its return history.
- [Stress testing a book](market-risk-stress-testing.md) asks what a scenario would do to the same kind of book.
- The [plugins guide](https://www.pyvar.com/guide-claude-plugins.html) explains how the 14 plugins fit together.
