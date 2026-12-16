---
title: Ask Claude Code about a borrower: an Altman Z-score and an IFRS 9 provision with the credit-risk plugin
domain: credit-risk
kind: plugin
plugin: pyvar-credit-risk
level: beginner
minutes: 10
calls: 3
short: Ask Claude about a borrower
summary: Install the credit-risk plugin, ask Claude Code how safe a borrower looks and what provision a loan to it would carry, read the tool calls, and check the answers.
---

# Ask Claude Code about a borrower: an Altman Z-score and an IFRS 9 provision with the credit-risk plugin

A credit analyst's first two questions about a new loan are *how safe is this borrower?* and *what will the loan cost us in expected losses?* With the credit-risk plugin installed you can put both to Claude Code in plain English and have pyvar compute the answers, instead of working the formulas by hand.

**You will** install two plugins, ask for an Altman Z-score from a company's balance-sheet figures, ask for the IFRS 9 stage 1 provision on a loan, and change one assumption.

**You need** [Claude Code](https://code.claude.com/docs/en/overview) and [uv](https://docs.astral.sh/uv/) on your PATH (the pyvar-mcp plugin starts its server with `uvx`). You do not need a pyvar API key: both functions on this page are among the 30 that work with no sign-up.

## 1. Install the plugins

```text
/plugin marketplace add fibtecltd/pyvar
/plugin install pyvar-mcp@pyvar-marketplace
/plugin install pyvar-credit-risk@pyvar-marketplace
```

pyvar-mcp gives Claude the tools, and pyvar-credit-risk tells it which of the 55 credit-risk functions fits a question. [The first page of this series](plugin-market-risk-var-and-drivers.md) says more about both, about the API-key prompt and about the 30 functions that need no key. If the tools do not show up, run `/reload-plugins` and check that `/mcp` lists `pyvar` as connected.

## 2. The borrower

A manufacturer has applied for a loan. Its latest accounts, in millions, show working capital of 18, retained earnings of 42, EBIT of 21, sales of 160, total assets of 150 and total liabilities of 80. Its shares are worth 96 in the market.

## 3. Ask for the score, and name pyvar

Type this to Claude Code:

> A manufacturer applying for a loan reports, in millions: working capital 18, retained earnings 42, EBIT 21, market value of equity 96, sales 160, total assets 150 and total liabilities 80. Use pyvar to compute its Altman Z-score and tell me which zone it falls in.

Name pyvar in the request, as on the first page, and look for the tool call in the transcript. Without it, Claude may work the score out itself, and then the number is Claude's arithmetic, not pyvar's.

## 4. What Claude does

Here is the reply in Claude Code:

![Claude Code's reply to the Altman Z-score request: a Z-score of 2.78 in the grey zone, a table of the five ratios, and a closing paragraph that wrongly says the market value of equity contributes most to the score.](img/plugin-credit-risk-borrower-and-provision-1-answer.png)

*The screenshots on these pages are real Claude Code sessions in a terminal with the pyvar plugins installed; the tools answered from a local copy of the pyvar API running the same code. Your reply will differ in wording, and the numbers should not.*

Claude Code folds the tool calls into one line, "Called plugin:pyvar-mcp:pyvar". Press `ctrl+o` to open the detailed transcript, which shows each call with its arguments and result, and `ctrl+o` again to close it:

![The detailed transcript for the Altman Z-score request, showing the altman_z_score_credit_scoring call with its seven arguments and its result.](img/plugin-credit-risk-borrower-and-provision-1-tools.png)

Read the last paragraph of that reply with care. Claude says the market value of equity contributes most to the score; it does not. By the function's own weights the largest contribution is sales over total assets, as the result below shows. The tool result has the numbers; the commentary around them is Claude's, which is why the last point of "What to check before you rely on it" is there.

Claude passes the seven figures to `altman_z_score_credit_scoring`. Here is the call, made for these figures by the real pyvar-mcp server, once through the generic tool and once through the function's own tool, and checked against the Python client:

```python check
from pyvar_client import Client

client = Client()  # reads PYVAR_API_KEY

altman_params = {
    "working_capital": 18.0,
    "retained_earnings": 42.0,
    "ebit": 21.0,
    "market_value_equity": 96.0,
    "sales": 160.0,
    "total_assets": 150.0,
    "total_liabilities": 80.0,
}
altman = client.credit_risk.altman_z_score_credit_scoring(**altman_params)
assert altman["zone"] == "grey" and 1.81 <= altman["z_score"] <= 2.99
terms = {
    "X1": 1.2 * altman["x1"], "X2": 1.4 * altman["x2"], "X3": 3.3 * altman["x3"],
    "X4": 0.6 * altman["x4"], "X5": 1.0 * altman["x5"],
}
assert abs(sum(terms.values()) - altman["z_score"]) < 1e-5
biggest = max(terms, key=lambda k: terms[k])
smallest = min(terms, key=lambda k: terms[k])
assert biggest == "X5" and smallest == "X1"  # sales over total assets; working capital over total assets
```

```claude
{"domain": "credit-risk", "function": "altman_z_score_credit_scoring", "params": "altman_params", "result": "altman"}
```

The Z-score is **{{ altman["z_score"] | .2f }}**, in the **{{ altman["zone"] }}** zone: the function's own bands are above 2.99 safe, 1.81 to 2.99 grey and below 1.81 distress, so this borrower is neither clearly safe nor clearly in trouble. Of the five ratios, the largest contribution to the score comes from sales over total assets ({{ altman["x5"] | .2f }}, worth {{ terms["X5"] | .2f }} points); the smallest comes from working capital over total assets ({{ altman["x1"] | .2f }}, worth {{ terms["X1"] | .2f }} points).

## 5. The provision

The loan is 5,000,000. Ask:

> Assume a 12-month probability of default of 1.5%, a loss given default of 45% and an exposure of 5,000,000. What is the IFRS 9 stage 1 provision?

![Claude Code's reply to the IFRS 9 stage 1 provision request: 33,750, which is 0.675% of the exposure, calculated with a discount factor of 1.](img/plugin-credit-risk-borrower-and-provision-2-answer.png)

```python check
ecl_params = {"pd_12m": 0.015, "lgd": 0.45, "ead": 5_000_000}
ecl = client.credit_risk.ifrs_9_12_month_ecl_stage_1(**ecl_params)
assert ecl["ecl"] == round(0.015 * 0.45 * 5_000_000, 2) and ecl["stage"] == 1
```

```claude
{"domain": "credit-risk", "function": "ifrs_9_12_month_ecl_stage_1", "params": "ecl_params", "result": "ecl"}
```

The stage 1 provision is **{{ ecl["ecl"] | ,.0f }}**, which is {{ ecl["ecl_rate"] | .3%}} of the exposure: probability of default times loss given default times exposure, with no discounting because the page gave no discount factor. Claude may add a discount factor of its own; look at the tool call to see whether it did.

The probability of default and loss given default here are assumptions you supplied. pyvar does not estimate them, and it does not decide the stage: stage 1 means you have judged the loan not to have deteriorated significantly since it was made. [The IFRS 9 tutorial](credit-risk-ifrs9-ecl.md) shows how a loan moves between stages and what that does to the provision.

## 6. A what-if

> What if the loan is secured and the loss given default falls to 30%?

![Claude Code's reply to the secured-loan what-if: with a loss given default of 30% the provision is 22,500, a one-third reduction.](img/plugin-credit-risk-borrower-and-provision-3-answer.png)

```python check
secured_params = {**ecl_params, "lgd": 0.30}
secured = client.credit_risk.ifrs_9_12_month_ecl_stage_1(**secured_params)
assert secured["ecl"] < ecl["ecl"]
saving = 1 - secured["ecl"] / ecl["ecl"]
```

```claude
{"domain": "credit-risk", "function": "ifrs_9_12_month_ecl_stage_1", "params": "secured_params", "result": "secured"}
```

The provision falls to {{ secured["ecl"] | ,.0f }}, {{ saving | .0%}} lower, in proportion to the loss given default. Security changes the provision through that one input, which is why the collateral valuation behind it deserves as much scrutiny as the model.

## What to check before you rely on it

- **The inputs are yours.** The Z-score is only as good as the accounts, and the function uses one set of coefficients and bands, set out in its description. Check that they suit the borrower's industry and that all seven figures are in the same units.
- **Look for the tool call.** If the transcript shows no call to a pyvar tool, the answer did not come from pyvar. Ask Claude to show you the arguments it sent.
- **Everything else in the reply is Claude's.** Commentary, thresholds and accounting views that the tool results do not contain come from Claude's memory: check them against your policy and your auditors.
- **Free allowance.** With no key, the plugin works through an anonymous ticket ({{ TRIAL_DAILY }} calls a day, {{ TRIAL_TOTAL }} in all). This page needs three calls, and more if Claude has to retry.

The data in this tutorial is synthetic and the page is not investment, accounting or regulatory advice.

## Where next

- [IFRS 9 expected credit loss for a loan book](credit-risk-ifrs9-ecl.md) stages a book of loans and builds the provision.
- [Standardised or IRB? Credit risk capital for a corporate loan book](credit-risk-sa-vs-irb-capital.md) asks what the same book costs in capital.
- The [plugins guide](https://www.pyvar.com/guide-claude-plugins.html) explains how the 14 plugins fit together.
