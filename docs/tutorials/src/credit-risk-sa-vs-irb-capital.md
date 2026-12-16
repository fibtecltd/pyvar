---
title: Standardised or IRB? Credit risk capital for a corporate loan book
domain: credit-risk
level: intermediate
minutes: 20
calls: 11
short: Standardised or IRB capital
summary: Compute risk-weighted assets for three borrowers under the Basel standardised, foundation IRB and advanced IRB approaches, and see where the capital saving, if any, comes from.
---

# Standardised or IRB? Credit risk capital for a corporate loan book

A bank holds capital against its loans, and the amount depends on how the bank is allowed to measure risk. Basel offers three routes for corporate loans:

- **Standardised approach (SA):** the regulator fixes a risk weight from the borrower's rating. Simple, and the same for everyone.
- **Foundation IRB (F-IRB):** the bank estimates the borrower's probability of default (PD); the regulator fixes the loss given default (LGD).
- **Advanced IRB (A-IRB):** the bank estimates PD, LGD and exposure itself.

The question a credit risk team asks before investing in an internal model is: *for our book, how much would it change the capital?* This tutorial answers it for three borrowers.

**You will build** a side-by-side capital comparison with five pyvar functions. The Python code makes [[CALLS]] API calls; a free key allows {{ FREE_DAILY }} a day.

**You need** a free pyvar API key ([how to get one](https://www.pyvar.com/guide-rest-api.html)), Python 3.11 or later, and:

```bash
pip install pyvar-client
export PYVAR_API_KEY=pyvar_...
```

The borrowers are invented. The outputs on this page were produced by running exactly these blocks.

## 1. The book

Three borrowers, from strong to weak. The `sa_risk_weight` is what the standardised approach would assign; the values here are illustrative, so take yours from your regulator's table for the borrower's rating. 

```python run
from pyvar_client import Client

book = [
    {"name": "A: investment grade", "ead": 10_000_000, "pd": 0.002, "maturity": 3.0, "sa_risk_weight": 0.50},
    {"name": "B: mid-market",       "ead":  5_000_000, "pd": 0.015, "maturity": 2.5, "sa_risk_weight": 1.00},
    {"name": "C: leveraged",        "ead":  2_000_000, "pd": 0.060, "maturity": 4.0, "sa_risk_weight": 1.50},
]
long_run_lgd = 0.30   # the bank's own long-run average LGD for this kind of lending

for b in book:
    print(f"{b['name']:<22} exposure {b['ead']:>11,}   PD {b['pd']:>5.1%}   maturity {b['maturity']} years")
```

## 2. Standardised approach

The standardised RWA is the exposure, less any eligible collateral, times the risk weight. The borrowers here have no collateral; the function takes it as `credit_risk_mitigation`.

```python run
client = Client()  # reads PYVAR_API_KEY

for b in book:
    b["sa"] = client.credit_risk.basel_standardised_approach_rwa(
        ead=b["ead"], risk_weight=b["sa_risk_weight"]
    )
    print(f"{b['name']:<22} RWA {b['sa']['rwa']:>12,.0f}   capital {b['sa']['capital_required']:>10,.0f}")
```

## 3. Foundation IRB

For F-IRB you supply the PD and the maturity; pyvar applies the supervisory LGD (45% for senior unsecured) and the Basel formula, which depends on the PD through an asset correlation and a maturity adjustment.

```python run
for b in book:
    b["firb"] = client.credit_risk.irb_foundation_approach_capital(
        pd=b["pd"], ead=b["ead"], maturity=b["maturity"]
    )
    print(f"{b['name']:<22} RWA {b['firb']['rwa']:>12,.0f}   risk weight {b['firb']['risk_weight']:>6.1%}   "
          f"correlation {b['firb']['correlation']:.3f}")
```

## 4. Advanced IRB, with a downturn LGD

A-IRB lets the bank use its own LGD, but the LGD must reflect a downturn, not the long-run average. `downturn_lgd_adjustment` applies a multiplier and a regulatory floor.

```python run
downturn = client.credit_risk.downturn_lgd_adjustment(
    lgd_long_run=long_run_lgd, downturn_multiplier=1.2, floor=0.05
)
print(f"Long-run LGD {downturn['lgd_long_run']:.0%} -> downturn LGD {downturn['lgd_downturn']:.0%}")

for b in book:
    b["airb"] = client.credit_risk.irb_advanced_approach_capital(
        pd=b["pd"], lgd=downturn["lgd_downturn"], ead=b["ead"], maturity=b["maturity"]
    )
    print(f"{b['name']:<22} RWA {b['airb']['rwa']:>12,.0f}   risk weight {b['airb']['risk_weight']:>6.1%}")
```

## 5. The comparison

```python run
print(f"{'':<22}{'SA':>12}{'F-IRB':>12}{'A-IRB':>12}")
for b in book:
    print(f"{b['name']:<22}{b['sa']['rwa']:>12,.0f}{b['firb']['rwa']:>12,.0f}{b['airb']['rwa']:>12,.0f}")
totals = {k: sum(b[k]["rwa"] for b in book) for k in ("sa", "firb", "airb")}
capital = {k: sum(b[k]["capital_required"] for b in book) for k in totals}
print(f"{'Total RWA':<22}{totals['sa']:>12,.0f}{totals['firb']:>12,.0f}{totals['airb']:>12,.0f}")
print(f"{'Capital':<22}{capital['sa']:>12,.0f}{capital['firb']:>12,.0f}{capital['airb']:>12,.0f}")
print(f"{'vs standardised':<22}{'':>12}{capital['firb'] / capital['sa'] - 1:>12.1%}{capital['airb'] / capital['sa'] - 1:>12.1%}")
```

```python check
a, b_, c = book
assert a["firb"]["rwa"] < a["sa"]["rwa"], "the strongest borrower no longer gets a lower RWA under F-IRB"
assert b_["firb"]["rwa"] > b_["sa"]["rwa"] and c["firb"]["rwa"] > c["sa"]["rwa"]
assert all(x["airb"]["rwa"] < x["sa"]["rwa"] for x in book), "A-IRB should sit below the standardised RWA for every borrower"
assert capital["airb"] < capital["sa"] < capital["firb"]
ratio = downturn["lgd_downturn"] / book[0]["firb"]["lgd_used"]
assert all(abs(x["airb"]["rwa"] / x["firb"]["rwa"] - ratio) < 1e-6 for x in book), "A-IRB is no longer F-IRB scaled by the LGD ratio"
```

Read the table by column and by row.

**By row.** Only the strongest borrower, A, is cheaper under foundation IRB than under the standardised approach ({{ book[0]["firb"]["rwa"] | ,.0f }} against {{ book[0]["sa"]["rwa"] | ,.0f }}); borrowers B and C are dearer ({{ book[1]["firb"]["rwa"] | ,.0f }} against {{ book[1]["sa"]["rwa"] | ,.0f }}, and {{ book[2]["firb"]["rwa"] | ,.0f }} against {{ book[2]["sa"]["rwa"] | ,.0f }}). On these numbers the PD-driven formula with a 45% supervisory LGD beats the standardised weight only for the borrower with the lowest PD.

**By column.** Foundation IRB on this book needs {{ (capital["firb"] / capital["sa"] - 1) * 100 | .1f }}% *more* capital than the standardised approach, not less. Advanced IRB needs {{ (1 - capital["airb"] / capital["sa"]) * 100 | .1f }}% *less*. The only difference between those two columns is the LGD: the bank's {{ downturn["lgd_downturn"] * 100 | .0f }}% downturn LGD against the supervisory {{ book[0]["firb"]["lgd_used"] * 100 | .0f }}%, so every A-IRB figure is the F-IRB figure times {{ ratio | .2f }}.

So on these inputs the saving does not come from having an internal PD model; it comes from having an LGD estimate lower than the supervisory one. One of the questions behind "should we go IRB" is therefore whether the bank can defend that LGD.

## The same call from REST, a notebook and Claude Code

Here is the foundation IRB calculation for borrower B through the three other surfaces.

```python run
firb_params = {"pd": 0.015, "ead": 5_000_000, "maturity": 2.5}
firb_b = client.credit_risk.irb_foundation_approach_capital(**firb_params)
print(f"RWA {firb_b['rwa']:,.0f}, capital {firb_b['capital_required']:,.0f}")
```

```surfaces
{
  "domain": "credit-risk",
  "function": "irb_foundation_approach_capital",
  "params": "firb_params",
  "result": "firb_b",
  "show": ["rwa", "capital_required", "risk_weight", "correlation", "maturity_adjustment", "lgd_used"],
  "prompt": "Using pyvar, what is the foundation IRB capital requirement for a 5,000,000 senior unsecured corporate exposure with a 1.5% PD and a 2.5 year effective maturity?"
}
```

## What to check before you rely on it

- **The risk weights are inputs.** pyvar applies the weight you give it; it does not look up a rating. Use your regulator's table for the borrower's rating and jurisdiction.
- **Collateral.** The standardised function deducts collateral through `credit_risk_mitigation`; the IRB functions have no such input, because in IRB collateral enters through the LGD you supply. Compare like with like.
- **Output floors and portfolio rules.** These functions compute the capital for one exposure. Basel's output floor, and national rules, apply at the level of the whole bank: see the regulatory domain for `output floor` functions.
- **Retail, SME and specialised lending** have their own formulas and correlation adjustments: `irb_advanced_approach_capital` takes a `correlation` override, and `sme_correlation_factor_basel` computes the SME factor.
- **Not advice.** The borrowers are invented, and capital decisions belong to your risk function and your supervisor.

## Where to go next

- Provisions for the same kind of loans: [IFRS 9 expected credit loss](credit-risk-ifrs9-ecl.md).
- The 55 credit-risk functions are on the [credit risk page](https://www.pyvar.com/domain-credit-risk.html), and the capital functions that sit above them on the [regulatory page](https://www.pyvar.com/domain-regulatory.html).
- Run the same functions from your own tools: the [REST guide](https://www.pyvar.com/guide-rest-api.html), the [client guide](https://www.pyvar.com/guide-pyvar-client.html), the [Jupyter guide](https://www.pyvar.com/guide-pyvar-jupyter.html) and the [Claude plugins guide](https://www.pyvar.com/guide-claude-plugins.html).
