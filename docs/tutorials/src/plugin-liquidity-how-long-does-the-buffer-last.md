---
title: Ask Claude Code how long the liquidity buffer lasts: survival horizon and buffer size with the liquidity-risk plugin
domain: liquidity
kind: plugin
plugin: pyvar-liquidity-risk
level: beginner
minutes: 10
calls: 4
short: Ask Claude how long the buffer lasts
summary: Install the liquidity-risk plugin, ask Claude Code how many days a bank's buffer survives a run and how big it would need to be, read the tool calls, and check the answers.
---

# Ask Claude Code how long the liquidity buffer lasts: survival horizon and buffer size with the liquidity-risk plugin

A treasurer's stress question is short: *if the money starts leaving, on which day do we run out, and how much more would we need to last the full period?* With the liquidity-risk plugin installed you can ask Claude Code exactly that, give it the projected outflows, and have pyvar do the walk through the days.

**You will** install two plugins, ask for the survival horizon of a buffer against a 14-day outflow path, ask for the buffer that would last the whole path, and re-run it with worse outflows.

**You need** [Claude Code](https://code.claude.com/docs/en/overview) and [uv](https://docs.astral.sh/uv/) on your PATH (the pyvar-mcp plugin starts its server with `uvx`). You do not need a pyvar API key: both functions on this page are among the 30 that work with no sign-up.

## 1. Install the plugins

```text
/plugin marketplace add fibtecltd/pyvar
/plugin install pyvar-mcp@pyvar-marketplace
/plugin install pyvar-liquidity-risk@pyvar-marketplace
```

pyvar-mcp gives Claude the tools, and pyvar-liquidity-risk tells it which of the 40 liquidity functions fits a question. [The first page of this series](plugin-market-risk-var-and-drivers.md) says more about both, about the API-key prompt and about the 30 functions that need no key. If the tools do not show up, run `/reload-plugins` and check that `/mcp` lists `pyvar` as connected.

## 2. The outflow path

A bank holds 500 million of high-quality liquid assets. Its treasury projects these net cash outflows, in millions, for the next 14 days: 40, 55, 70, 65, 60, 50, 45, 45, 40, 35, 30, 30, 25, 25. A positive number is a drain. Fourteen numbers is about as long a list as is worth typing into a request; for a 30-day path, use the Python client, as in [How long do we survive a run?](liquidity-survival-horizon.md).

## 3. Ask, and name pyvar

Type this to Claude Code:

> Our liquidity buffer (HQLA) is 500 million. The projected daily net outflows over the next 14 days, in millions, are 40, 55, 70, 65, 60, 50, 45, 45, 40, 35, 30, 30, 25, 25. Use pyvar to tell me how many days we survive, and how big a buffer we would need to last all 14 days with a 10% management margin.

Name pyvar in the request, as on the first page, and look for the tool call in the transcript. Without it, Claude may add up the outflows itself, and then the answer is Claude's arithmetic, not pyvar's.

## 4. What Claude does

Here is the reply in Claude Code:

![Claude Code loading the pyvar-liquidity-risk skill and replying: nine full days survived, the buffer exhausted on day 10, and a buffer of 676.5 million needed to last 14 days with a 10% margin.](img/plugin-liquidity-how-long-does-the-buffer-last-1-answer.png)

*The screenshots on these pages are real Claude Code sessions in a terminal with the pyvar plugins installed; the tools answered from a local copy of the pyvar API running the same code. Your reply will differ in wording, and the numbers should not.*

Claude Code folds the tool calls into one line, "Called plugin:pyvar-mcp:pyvar". Press `ctrl+o` to open the detailed transcript, which shows each call with its arguments and result, and `ctrl+o` again to close it:

![The detailed transcript for the liquidity request, showing the survival_horizon_calculator and liquidity_buffer_sizing calls with their arguments and results.](img/plugin-liquidity-how-long-does-the-buffer-last-1-tools.png)

Two functions answer the request: `survival_horizon_calculator` for the days survived and `liquidity_buffer_sizing` for the buffer. Here are the calls, made for this page's outflows by the real pyvar-mcp server, once through the generic tool and once through each function's own tool, and checked against the Python client. First the survival horizon:

```python check
from pyvar_client import Client

client = Client()  # reads PYVAR_API_KEY

outflows = [40, 55, 70, 65, 60, 50, 45, 45, 40, 35, 30, 30, 25, 25]
survival_params = {"hqla": 500, "daily_net_outflows": outflows}
survival = client.liquidity_risk.survival_horizon_calculator(**survival_params)
assert survival["survival_days"] == 9 and survival["terminal_buffer"] == -5.0

cumulative = [sum(outflows[: i + 1]) for i in range(len(outflows))]
first_negative = next(i for i, c in enumerate(cumulative) if 500 - c < 0)
assert first_negative == survival["survival_days"] and cumulative[-1] == 615
```

```claude
{"domain": "liquidity", "function": "survival_horizon_calculator", "params": "survival_params", "result": "survival"}
```

The buffer survives **{{ survival["survival_days"] }} full days**. On the next day, the tenth, cumulative outflows reach {{ cumulative[first_negative] }} against a buffer of 500, and the balance is {{ survival["terminal_buffer"] | .0f }}: the buffer runs out by 5 million, on the day the outflow of 35 takes it under. And the buffer for the whole path:

```python check
buffer_params = {"stressed_net_outflows": outflows, "confidence_buffer": 0.10}
sizing = client.liquidity_risk.liquidity_buffer_sizing(**buffer_params)
assert sizing["peak_cumulative_outflow"] == 615 and sizing["required_buffer"] == 676.5
assert sizing["peak_period"] == len(outflows) - 1
```

```claude
{"domain": "liquidity", "function": "liquidity_buffer_sizing", "params": "buffer_params", "result": "sizing"}
```

To last all 14 days the buffer must cover the deepest point of the cumulative outflow, {{ sizing["peak_cumulative_outflow"] | .0f }}, which is reached on the last day, and with the 10% margin the function returns **{{ sizing["required_buffer"] | .1f }}**. Against the 500 held, the shortfall is {{ sizing["required_buffer"] - 500 | .1f }}.

Claude's reply around these results will vary from run to run. The numbers in it should be the ones above; if one is not, the tool call is where to look.

## 5. Worse outflows

> What if every outflow is 20% worse?

![Claude Code's reply to 'What if every outflow is 20% worse?': a table showing 7 days survived instead of 9 and a buffer needed of 811.8 instead of 676.5.](img/plugin-liquidity-how-long-does-the-buffer-last-2-answer.png)

```python check
worse = [round(x * 1.2, 6) for x in outflows]
worse_params = {"hqla": 500, "daily_net_outflows": worse}
worse_survival = client.liquidity_risk.survival_horizon_calculator(**worse_params)
assert worse_survival["survival_days"] < survival["survival_days"]
worse_buffer = client.liquidity_risk.liquidity_buffer_sizing(
    stressed_net_outflows=worse, confidence_buffer=0.10
)
assert worse_buffer["required_buffer"] > sizing["required_buffer"]
```

```claude
{"domain": "liquidity", "function": "survival_horizon_calculator", "params": "worse_params", "result": "worse_survival"}
```

With every outflow 20% larger the buffer survives {{ worse_survival["survival_days"] }} days instead of {{ survival["survival_days"] }}. A stress of that size costs the bank {{ survival["survival_days"] - worse_survival["survival_days"] }} days, which is the kind of sensitivity a treasurer wants before choosing how big the margin should be.

Claude will usually re-run the buffer size on the worse path as well, so that it can answer the second half of your first question too, and in the run we recorded it did. It is the same function with the larger outflows: the buffer needed to last all 14 days with the 10% margin rises from {{ sizing["required_buffer"] | .1f }} to {{ worse_buffer["required_buffer"] | .1f }}.

## What to check before you rely on it

- **The outflows are yours.** pyvar walks the path you give it. Where the outflows come from, how they are phased, and whether any inflows offset them are modelling choices; the [liquidity tutorials](liquidity-lcr-nsfr-monitor.md) show how a regulatory scenario is built.
- **Survival days count full days.** A result of 9 means nine full days survived and a breach on the tenth, as the function's description says.
- **Look for the tool call.** If the transcript shows no call to a pyvar tool, the answer did not come from pyvar. Ask Claude to show you the arguments it sent.
- **Everything else in the reply is Claude's.** Commentary that the tool results do not contain comes from Claude's memory: check it against your policy.
- **Free allowance.** With no key, the plugin works through an anonymous ticket ({{ TRIAL_DAILY }} calls a day, {{ TRIAL_TOTAL }} in all). This page needs four calls, and more if Claude has to retry.

The data in this tutorial is synthetic and the page is not investment or regulatory advice.

## Where next

- [How long do we survive a run?](liquidity-survival-horizon.md) builds the same answer for a bank with a 30-day path and three scenarios.
- [An LCR and NSFR monitor](liquidity-lcr-nsfr-monitor.md) measures the regulatory ratios.
- The [plugins guide](https://www.pyvar.com/guide-claude-plugins.html) explains how the 14 plugins fit together.
