---
title: Ask Claude Code for operational risk capital and a KRI status with the operational-risk plugin
domain: operational
kind: plugin
plugin: pyvar-operational-risk
level: beginner
minutes: 10
calls: 3
short: Ask Claude for SMA capital and a KRI status
summary: Install the operational-risk plugin, ask Claude Code for a bank's standardised measurement approach capital and for the status of a key risk indicator, read the tool calls, and check the answers.
---

# Ask Claude Code for operational risk capital and a KRI status with the operational-risk plugin

Operational risk has a capital number and an early-warning system. The capital number, under Basel's standardised measurement approach (SMA), follows from the size of the business and its loss history. The early warning is the status of the key risk indicators (KRIs) the risk team watches. With the operational-risk plugin installed you can ask Claude Code for both in plain English and have pyvar compute them.

**You will** install two plugins, ask for SMA capital from a business indicator and a loss component, see what happens to it if losses double, and ask for the status of a KRI.

**You need** [Claude Code](https://code.claude.com/docs/en/overview) and [uv](https://docs.astral.sh/uv/) on your PATH (the pyvar-mcp plugin starts its server with `uvx`). You do not need a pyvar API key: both functions on this page are among the 30 that work with no sign-up.

## 1. Install the plugins

```text
/plugin marketplace add fibtecltd/pyvar
/plugin install pyvar-mcp@pyvar-marketplace
/plugin install pyvar-operational-risk@pyvar-marketplace
```

pyvar-mcp gives Claude the tools, and pyvar-operational-risk tells it which of the 44 operational-risk functions fits a question. [The first page of this series](plugin-market-risk-var-and-drivers.md) says more about both, about the API-key prompt and about the 30 functions that need no key. If the tools do not show up, run `/reload-plugins` and check that `/mcp` lists `pyvar` as connected.

## 2. The bank

The bank's business indicator is 2.5 billion and its loss component, which is 15 times its average annual operational losses, is 150 million. Its KRI for failed trades stands at 14 on the latest day, with an amber threshold of 10 and a red threshold of 20.

## 3. Ask, and name pyvar

Type this to Claude Code:

> A bank has a business indicator of 2,500,000,000 and a loss component of 150,000,000. Use pyvar to compute its standardised measurement approach (SMA) operational risk capital.

Name pyvar in the request, as on the first page, and look for the tool call in the transcript. Without it, Claude may apply a formula from memory, and then the answer is Claude's, not pyvar's.

## 4. What Claude does

Here is the reply in Claude Code:

![Claude Code's reply to the SMA request: operational risk capital of about 276.98 million, with a table showing a business indicator component of 345,000,000 and an internal loss multiplier of 0.8028.](img/plugin-operational-risk-sma-capital-and-a-kri-1-answer.png)

*The screenshots on these pages are real Claude Code sessions in a terminal with the pyvar plugins installed; the tools answered from a local copy of the pyvar API running the same code. Your reply will differ in wording, and the numbers should not.*

Claude Code folds the tool calls into one line, "Called plugin:pyvar-mcp:pyvar". Press `ctrl+o` to open the detailed transcript, which shows each call with its arguments and result, and `ctrl+o` again to close it:

![The detailed transcript for the SMA request, showing the basel_standardised_measurement_sma call with its two arguments and its result.](img/plugin-operational-risk-sma-capital-and-a-kri-1-tools.png)

Claude passes the two figures to `basel_standardised_measurement_sma`. Here is the call, made for these figures by the real pyvar-mcp server, once through the generic tool and once through the function's own tool, and checked against the Python client:

```python check
from pyvar_client import Client

client = Client()  # reads PYVAR_API_KEY

sma_params = {"business_indicator": 2_500_000_000, "loss_component": 150_000_000}
sma = client.operational_risk.basel_standardised_measurement_sma(**sma_params)
assert abs(sma["bic"] - (0.12 * 1_000_000_000 + 0.15 * 1_500_000_000)) < 1.0
assert abs(sma["sma_capital"] - sma["bic"] * sma["ilm"]) < 1e-5 * sma["sma_capital"]  # ilm is rounded
assert sma["ilm"] < 1 and sma_params["loss_component"] < sma["bic"]
```

```claude
{"domain": "operational", "function": "basel_standardised_measurement_sma", "params": "sma_params", "result": "sma"}
```

The result has three parts. The business indicator component is **{{ sma["bic"] | ,.0f }}**: the function's marginal coefficients applied to the business indicator, 12% on the first billion and 15% on the next 1.5 billion. The internal loss multiplier is **{{ sma["ilm"] | .3f }}**, below 1 because the loss component of 150 million is small next to the business indicator component of 345 million, so the bank's own loss history lowers the charge. Capital is the product, **{{ sma["sma_capital"] | ,.0f }}**.

## 5. If losses double

> What if the loss component doubled to 300 million?

![Claude Code's reply when the loss component doubles to 300 million: SMA capital rises to about 331.31 million, up 19.6%. In the table Claude typed the capital as 331,305649, a typing slip.](img/plugin-operational-risk-sma-capital-and-a-kri-2-answer.png)

Look at the table in that reply: Claude typed the second capital figure as 331,305649, a typing slip, and corrected it in its next reply (the KRI screenshot below). The tool result, shown below, has the right number.

```python check
doubled_params = {**sma_params, "loss_component": 300_000_000}
doubled = client.operational_risk.basel_standardised_measurement_sma(**doubled_params)
assert doubled["bic"] == sma["bic"] and doubled["sma_capital"] > sma["sma_capital"]
assert doubled["ilm"] / sma["ilm"] < 2  # the multiplier grows more slowly than the losses
rise = doubled["sma_capital"] / sma["sma_capital"] - 1
```

```claude
{"domain": "operational", "function": "basel_standardised_measurement_sma", "params": "doubled_params", "result": "doubled"}
```

The business indicator component does not move, but the multiplier rises to {{ doubled["ilm"] | .3f }} and capital to {{ doubled["sma_capital"] | ,.0f }}, {{ rise | .0%}} more. Doubling the losses does not double the capital: the multiplier grows more slowly than the losses do.

## 6. A KRI

> Use pyvar to check a KRI: failed trades were 14 yesterday, the amber threshold is 10 and the red threshold is 20. What status is it?

![Claude Code's reply to the KRI request: amber, breached, followed by a correction of its own typing slip in the earlier table.](img/plugin-operational-risk-sma-capital-and-a-kri-3-answer.png)

This is the case where naming pyvar matters most: when we asked the same question without it, Claude answered straight away, got the right status, and told us it had worked it out directly rather than with pyvar. The honest reply is useful, and it is the reply that tells you no tool was called. With pyvar named, the call is:

```python check
kri_params = {"value": 14, "amber_threshold": 10, "red_threshold": 20}
kri = client.operational_risk.kri_threshold_breach_detection(**kri_params)
assert kri == {"status": "amber", "breached": True}
```

```claude
{"domain": "operational", "function": "kri_threshold_breach_detection", "params": "kri_params", "result": "kri"}
```

The status is **{{ kri["status"] }}** and a threshold is breached: {{ kri_params["value"] }} failed trades is above the amber threshold and below the red one. A higher value is worse for this indicator, which is the function's default direction; for an indicator where lower is worse, such as staffing, tell Claude so and it will pass `lower_breach`.

## What to check before you rely on it

- **The inputs are yours.** pyvar computes capital from the business indicator and loss component you give it. How you compute those from your accounts and your loss data, and whether the multiplier applies to your bank at all, are supervisory questions. [KRIs, early warning and SMA capital](operational-kri-and-sma.md) goes through both.
- **Look for the tool call.** If the transcript shows no call to a pyvar tool, the answer did not come from pyvar. Ask Claude to show you the arguments it sent.
- **Everything else in the reply is Claude's.** Commentary that the tool results do not contain comes from Claude's memory: check it against your rulebook.
- **Free allowance.** With no key, the plugin works through an anonymous ticket ({{ TRIAL_DAILY }} calls a day, {{ TRIAL_TOTAL }} in all). This page needs three calls, and more if Claude has to retry.

The data in this tutorial is synthetic and the page is not regulatory advice.

## Where next

- [KRIs, early warning and SMA capital](operational-kri-and-sma.md) builds the dashboard and the SMA calculation from a bank's data.
- [From loss data to operational VaR](operational-loss-data-to-opvar.md) fits a loss distribution.
- The [plugins guide](https://www.pyvar.com/guide-claude-plugins.html) explains how the 14 plugins fit together.
