---
title: Ask Claude Code about interest rate risk in the banking book: duration gap and the six shocks with the ALM plugin
domain: alm
kind: plugin
plugin: pyvar-alm
level: beginner
minutes: 10
calls: 2
short: Ask Claude about rate risk in the banking book
summary: Install the ALM plugin, ask Claude Code what a rate rise does to a bank's economic value through its duration gap, and for the six standard IRRBB shocks, then read the tool calls and check the answers.
---

# Ask Claude Code about interest rate risk in the banking book: duration gap and the six shocks with the ALM plugin

A bank that lends long and funds short loses value when rates rise. How much, and against which shocks the supervisor will measure it, are the two opening questions of interest rate risk in the banking book (IRRBB). With the ALM plugin installed you can put both to Claude Code in plain English and have pyvar compute them.

**You will** install two plugins, ask what a 1% rate rise does to a bank's economic value through its duration gap, and ask for the six standard shocks at four tenors.

**You need** [Claude Code](https://code.claude.com/docs/en/overview) and [uv](https://docs.astral.sh/uv/) on your PATH (the pyvar-mcp plugin starts its server with `uvx`). You do not need a pyvar API key: both functions on this page are among the 30 that work with no sign-up.

## 1. Install the plugins

```text
/plugin marketplace add fibtecltd/pyvar
/plugin install pyvar-mcp@pyvar-marketplace
/plugin install pyvar-alm@pyvar-marketplace
```

pyvar-mcp gives Claude the tools, and pyvar-alm tells it which of the 33 ALM functions fits a question. [The first page of this series](plugin-market-risk-var-and-drivers.md) says more about both, about the API-key prompt and about the 30 functions that need no key. If the tools do not show up, run `/reload-plugins` and check that `/mcp` lists `pyvar` as connected.

## 2. The bank

A bank has total assets of 50 billion with a weighted duration of 3.0 years, and total liabilities of 46 billion with a weighted duration of 1.5 years. Its equity is the 4 billion difference.

## 3. Ask, and name pyvar

Type this to Claude Code:

> A bank has total assets of 50 billion with a duration of 3.0 years, and total liabilities of 46 billion with a duration of 1.5 years. Use pyvar to compute its duration gap and what a parallel rate rise of 1% does to the economic value of its equity.

Name pyvar in the request, as on the first page, and look for the tool call in the transcript. Without it, Claude may apply the duration formula itself, and then the numbers are Claude's arithmetic, not pyvar's.

## 4. What Claude does

Here is the reply in Claude Code:

![Claude Code's reply to the duration gap request: a gap of 1.62 years and a fall of about 0.81 billion, roughly 20% of equity, for a 1% rate rise, with a hand check of the arithmetic.](img/plugin-alm-duration-gap-and-the-six-shocks-1-answer.png)

*The screenshots on this page are real Claude Code sessions in a terminal. The two of this request were taken with the pyvar plugins loaded from a local directory and a local copy of the pyvar API running the same code. The one in section 5 was taken on 2 January 2027, after a fresh install of both plugins from the marketplace (pyvar-alm 1.2.4) with no key set, and pyvar.com answered it. Your reply will differ in wording, and the numbers should not.*

Claude Code folds the tool calls into one line, "Called plugin:pyvar-mcp:pyvar". Press `ctrl+o` to open the detailed transcript, which shows each call with its arguments and result, and `ctrl+o` again to close it:

![The detailed transcript for the duration gap request, showing the duration_gap_analysis call with a rate shock of 0.01 and its result.](img/plugin-alm-duration-gap-and-the-six-shocks-1-tools.png)

Claude passes the four figures and the shock to `duration_gap_analysis`. The shock is a decimal: 1% is 0.01, so look for that in the tool call. Here is the call, made for this bank by the real pyvar-mcp server, once through the generic tool and once through the function's own tool, and checked against the Python client:

```python check
from pyvar_client import Client

client = Client()  # reads PYVAR_API_KEY

gap_params = {
    "asset_duration": 3.0,
    "liability_duration": 1.5,
    "total_assets": 50e9,
    "total_liabilities": 46e9,
    "rate_shock": 0.01,
}
gap = client.alm.duration_gap_analysis(**gap_params)
assert abs(gap["duration_gap"] - (3.0 - (46 / 50) * 1.5)) < 1e-9
assert abs(gap["delta_eve"] - (-gap["duration_gap"] * 50e9 * 0.01)) < 1.0
assert abs(gap["leverage_adjusted_gap"] - (46 / 50) * 1.5) < 1e-9
assert gap["delta_eve"] < 0 and gap["equity"] == 4e9
lost = -gap["delta_eve"] / gap["equity"]
```

```claude
{"domain": "alm", "function": "duration_gap_analysis", "params": "gap_params", "result": "gap"}
```

The duration gap is **{{ gap["duration_gap"] | .2f }} years**: the assets' duration of 3.0 less the liabilities' 1.5 scaled by the funding ratio of 46 to 50. This is already the leverage-adjusted gap. The field named `leverage_adjusted_gap`, {{ gap["leverage_adjusted_gap"] | .2f }}, is only the liabilities' scaled part, so read `duration_gap`. A positive gap means assets are more rate-sensitive than liabilities, so rising rates cut the equity's value. A rise of 1% takes **{{ -gap["delta_eve"] | ,.0f }}** off the economic value of equity, which is {{ lost | .1%}} of the 4 billion of equity. That is the duration approximation the function documents, a first-order estimate that grows less accurate for large shocks.

## 5. The six standard shocks

> Show me the six standard IRRBB shocks for tenors of 1, 2, 5 and 10 years.

![Claude Code's reply listing the six standard IRRBB shocks in basis points for tenors of 1, 2, 5 and 10 years, from the US dollar sizes of 200, 300 and 225, with a note that the sizes differ by currency.](img/plugin-alm-duration-gap-and-the-six-shocks-2-answer.png)

```python check
shock_params = {"tenors": [1, 2, 5, 10]}
shocks = client.alm.irrbb_six_standard_rate_shocks(**shock_params)
assert set(shocks) == {
    "parallel_up", "parallel_down", "steepener", "flattener", "short_up", "short_down",
}
assert all(len(v) == 4 for v in shocks.values())
assert shocks["parallel_up"] == [0.02] * 4 and shocks["steepener"][0] < 0 < shocks["steepener"][3]
```

```claude
{"domain": "alm", "function": "irrbb_six_standard_rate_shocks", "params": "shock_params", "result": "shocks"}
```

Each list is one shock, with one rate change per tenor, as a decimal. The parallel shocks are the same at every tenor: {{ shocks["parallel_up"][0] | .0%}} up and {{ shocks["parallel_down"][0] | .0%}} down with the function's default size of 200 basis points. The steepener lowers short rates ({{ shocks["steepener"][0] | .2%}} at one year) and raises long ones ({{ shocks["steepener"][3] | .2%}} at ten years); the flattener does the reverse. The short-rate shocks are largest at the short end and fade with tenor: {{ shocks["short_up"][0] | .2%}} at one year, {{ shocks["short_up"][3] | .2%}} at ten.

The sizes are the function's defaults: 200, 300 and 225 basis points for the parallel, short and long shock, the US dollar figures the Basel Committee set in 2024, in force since 1 January 2026. If your book is in another currency, or your supervisor uses different sizes, tell Claude, and look for `parallel_bps`, `short_bps` and `long_bps` in the tool call.

## What to check before you rely on it

- **The inputs are yours.** pyvar applies the duration formula to the durations you give it. How you measure those durations, and whether a single duration describes a book with options and non-maturity deposits, are the modelling questions: [IRRBB in practice](alm-irrbb-six-shocks.md) and [Deposits and transfer prices](alm-deposits-and-ftp.md) go into both.
- **A shock is a decimal.** 1% is 0.01. A tool call that sends 1 has asked for a 100% rise.
- **Look for the tool call.** If the transcript shows no call to a pyvar tool, the answer did not come from pyvar. Ask Claude to show you the arguments it sent.
- **Everything else in the reply is Claude's.** Commentary and supervisory limits that the tool results do not contain come from Claude's memory: check them against your rulebook.
- **Free allowance.** With no key, the plugin works through an anonymous ticket ({{ TRIAL_DAILY }} calls a day, {{ TRIAL_TOTAL }} in all). This page needs two calls, and more if Claude has to retry.

The data in this tutorial is synthetic and the page is not regulatory advice.

## Where next

- [IRRBB in practice: the six standard shocks, EVE and NII](alm-irrbb-six-shocks.md) applies the shocks to a bank's cash flows.
- [Deposits and transfer prices](alm-deposits-and-ftp.md) models the funding side.
- The [plugins guide](https://www.pyvar.com/guide-claude-plugins.html) explains how the 14 plugins fit together.
