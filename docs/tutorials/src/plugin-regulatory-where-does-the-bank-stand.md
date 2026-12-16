---
title: Ask Claude Code where a bank stands: capital ratios and the output floor with the regulatory plugin
domain: regulatory
kind: plugin
plugin: pyvar-regulatory
level: beginner
minutes: 10
calls: 4
short: Ask Claude where the bank stands
summary: Install the regulatory plugin, ask Claude Code for a bank's CET1 and leverage ratios and what the Basel output floor does to them, read the tool calls, and check the answers.
---

# Ask Claude Code where a bank stands: capital ratios and the output floor with the regulatory plugin

Three numbers answer most first questions about a bank's capital: the CET1 ratio, the leverage ratio and what the output floor does to its risk-weighted assets. With the regulatory plugin installed you can ask Claude Code for all three in plain English and have pyvar compute them against the minimums.

**You will** install two plugins, ask for a bank's CET1 and leverage ratios, then ask what the output floor does to its CET1 ratio.

**You need** [Claude Code](https://code.claude.com/docs/en/overview) and [uv](https://docs.astral.sh/uv/) on your PATH (the pyvar-mcp plugin starts its server with `uvx`). You do not need a pyvar API key: the three functions on this page are among the 30 that work with no sign-up.

## 1. Install the plugins

```text
/plugin marketplace add fibtecltd/pyvar
/plugin install pyvar-mcp@pyvar-marketplace
/plugin install pyvar-regulatory@pyvar-marketplace
```

pyvar-mcp gives Claude the tools, and pyvar-regulatory tells it which of the 30 regulatory functions fits a question. [The first page of this series](plugin-market-risk-var-and-drivers.md) says more about both, about the API-key prompt and about the 30 functions that need no key. If the tools do not show up, run `/reload-plugins` and check that `/mcp` lists `pyvar` as connected.

## 2. The bank

A bank reports Common Equity Tier 1 capital of 9.6 billion, Tier 1 capital of 11.5 billion, risk-weighted assets (RWA) of 80 billion from its internal models, and a leverage exposure of 280 billion. Its RWA under the standardised approach would be 125 billion.

## 3. Ask, and name pyvar

Type this to Claude Code:

> A bank has CET1 capital of 9.6 billion, Tier 1 capital of 11.5 billion, risk-weighted assets of 80 billion and a leverage exposure of 280 billion. Use pyvar to compute its CET1 ratio and its leverage ratio, and say whether it meets the minimums.

Name pyvar in the request, as on the first page, and look for the tool call in the transcript. Without it, Claude may divide the numbers itself, and then the answer is Claude's arithmetic, not pyvar's.

## 4. What Claude does

Here is the reply in Claude Code:

![Claude Code's reply to the capital ratios request: a CET1 ratio of 12.00% against a 4.5% minimum and a leverage ratio of 4.11% against 3.0%, with a note that these are bare minimums that leave out buffers.](img/plugin-regulatory-where-does-the-bank-stand-1-answer.png)

*The screenshots on these pages are real Claude Code sessions in a terminal with the pyvar plugins installed; the tools answered from a local copy of the pyvar API running the same code. Your reply will differ in wording, and the numbers should not.*

Claude Code folds the tool calls into one line, "Called plugin:pyvar-mcp:pyvar". Press `ctrl+o` to open the detailed transcript, which shows each call with its arguments and result, and `ctrl+o` again to close it:

![The detailed transcript for the capital ratios request, showing the basel_iii_cet1_ratio and basel_iii_leverage_ratio calls with their arguments and results.](img/plugin-regulatory-where-does-the-bank-stand-1-tools.png)

Two functions answer the request: `basel_iii_cet1_ratio` and `basel_iii_leverage_ratio`. Here are the calls, made for these figures by the real pyvar-mcp server, once through the generic tool and once through each function's own tool, and checked against the Python client. First the CET1 ratio:

```python check
from pyvar_client import Client

client = Client()  # reads PYVAR_API_KEY

cet1_params = {"cet1_capital": 9.6e9, "risk_weighted_assets": 80e9}
cet1 = client.regulatory.basel_iii_cet1_ratio(**cet1_params)
assert cet1["cet1_ratio"] == 0.12 and cet1["compliant"] is True
```

```claude
{"domain": "regulatory", "function": "basel_iii_cet1_ratio", "params": "cet1_params", "result": "cet1"}
```

The CET1 ratio is **{{ cet1["cet1_ratio"] | .2%}}** against a minimum of {{ cet1["minimum"] | .1%}}, a surplus of {{ cet1["surplus"] | .1%}}. Claude may send the figures in billions (9.6 and 80) rather than in full: a ratio is the same in any unit as long as both figures use the same one. And the leverage ratio:

```python check
leverage_params = {"tier1_capital": 11.5e9, "total_exposure": 280e9}
leverage = client.regulatory.basel_iii_leverage_ratio(**leverage_params)
assert leverage["compliant"] is True and leverage["leverage_ratio"] > leverage["minimum"]
assert leverage["surplus"] < cet1["surplus"]
```

```claude
{"domain": "regulatory", "function": "basel_iii_leverage_ratio", "params": "leverage_params", "result": "leverage"}
```

The leverage ratio is **{{ leverage["leverage_ratio"] | .2%}}** against a minimum of {{ leverage["minimum"] | .1%}}. The bank meets both minimums, comfortably on the risk-weighted measure and less so on the leverage one.

## 5. What the output floor does

> The bank's standardised RWA is 125 billion. What does the output floor do to its RWA, and what is its CET1 ratio after that?

![Claude Code's reply on the output floor: floored RWA of 90.625 billion and a CET1 ratio that falls from 12.00% to 10.59%.](img/plugin-regulatory-where-does-the-bank-stand-2-answer.png)

Claude needs two calls for this: the floor, then the CET1 ratio on the floored RWA.

```python check
floor_params = {"internal_model_rwa": 80e9, "standardised_rwa": 125e9}
floor = client.regulatory.basel_iv_output_floor(**floor_params)
assert floor["binding"] is True and floor["floored_rwa"] == 0.725 * 125e9

floored_params = {"cet1_capital": 9.6e9, "risk_weighted_assets": floor["floored_rwa"]}
floored = client.regulatory.basel_iii_cet1_ratio(**floored_params)
assert floored["cet1_ratio"] < cet1["cet1_ratio"]
```

```claude
{"domain": "regulatory", "function": "basel_iv_output_floor", "params": "floor_params", "result": "floor"}
```

The floor is binding: 72.5% of the standardised RWA is {{ floor["floor_rwa"] | ,.0f }}, which is above the internal models' 80 billion, so RWA rises by {{ floor["rwa_uplift"] | ,.0f }}. Then the CET1 ratio on the floored RWA:

```claude
{"domain": "regulatory", "function": "basel_iii_cet1_ratio", "params": "floored_params", "result": "floored"}
```

The CET1 ratio falls from {{ cet1["cet1_ratio"] | .2%}} to **{{ floored["cet1_ratio"] | .2%}}**, a surplus of {{ floored["surplus"] | .2%}} over the minimum instead of {{ cet1["surplus"] | .1%}}. The capital did not change; the denominator did. [Capital ratios, buffers and the output floor](regulatory-capital-ratios-and-buffers.md) takes this bank's story on to the buffers that sit above the minimum.

## What to check before you rely on it

- **The inputs are yours.** pyvar divides what you give it. What counts as CET1 capital, which RWA figure is the right one and how the exposure measure is built are the bank's reporting questions, not the function's.
- **The minimum is the bare minimum.** The function compares with the Basel minimum. A bank's actual requirement adds buffers and any supervisory add-on, so "compliant" here is not "no capital problem".
- **Look for the tool call.** If the transcript shows no call to a pyvar tool, the answer did not come from pyvar. Ask Claude to show you the arguments it sent.
- **Everything else in the reply is Claude's.** Commentary and regulatory references that the tool results do not contain come from Claude's memory: check them against the rulebook.
- **Free allowance.** With no key, the plugin works through an anonymous ticket ({{ TRIAL_DAILY }} calls a day, {{ TRIAL_TOTAL }} in all). This page needs four calls, and more if Claude has to retry.

The data in this tutorial is synthetic and the page is not regulatory advice.

## Where next

- [Capital ratios, buffers and the output floor](regulatory-capital-ratios-and-buffers.md) adds the buffers to the same kind of bank.
- [An ICAAP capital assessment](regulatory-icaap-capital-assessment.md) goes from Pillar 1 to the capital you should hold.
- The [plugins guide](https://www.pyvar.com/guide-claude-plugins.html) explains how the 14 plugins fit together.
