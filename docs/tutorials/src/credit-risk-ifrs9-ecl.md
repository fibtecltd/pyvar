---
title: IFRS 9 expected credit loss for a loan book: stage it, measure it, weight the scenarios
domain: credit-risk
level: intermediate
minutes: 20
calls: 11
short: IFRS 9 expected credit loss
summary: Classify three loans into IFRS 9 stages, compute the 12-month or lifetime ECL each stage requires, and weight a base and a downside scenario into one provision.
---

# IFRS 9 expected credit loss for a loan book: stage it, measure it, weight the scenarios

Under IFRS 9 a bank provisions for credit losses it *expects*, not only those it has taken, and how much it provisions depends on how the loan has deteriorated since it was made:

- **Stage 1**: no significant increase in credit risk. Provision the loss expected from defaults in the next 12 months.
- **Stage 2**: credit risk has increased significantly. Provision the loss expected over the whole remaining life.
- **Stage 3**: the loan is credit-impaired (in default). Lifetime loss again, on a defaulted exposure.

Then the figure is weighted across forward-looking economic scenarios. This tutorial does all four steps for three loans, one in each stage, and ends with the provision table a finance team would book.

**You will build** the provision for a three-loan book with four pyvar functions. The Python code makes [[CALLS]] API calls; a free key allows {{ FREE_DAILY }} a day.

**You need** a free pyvar API key ([how to get one](https://www.pyvar.com/guide-rest-api.html)), Python 3.11 or later, and:

```bash
pip install pyvar-client
export PYVAR_API_KEY=pyvar_...
```

The loans are invented. The outputs on this page were produced by running exactly these blocks.

## 1. The loans

Each loan carries what a provisioning model needs: the lifetime PD at origination and today, the days past due, whether it is on a forbearance or watchlist, and the amortising schedule of the remaining life.

```python run
from pyvar_client import Client

loans = [
    {   # A: paying as agreed, PD about where it was
        "name": "A: manufacturer", "lgd": 0.35,
        "pd_origination": 0.012, "pd_current": 0.014, "days_past_due": 0,
        "forbearance": False, "watchlist": False,
        "pd_12m": 0.010, "marginal_pd": [0.010, 0.009, 0.008],
        "ead": [2_000_000, 1_400_000, 700_000], "discount": [0.97, 0.94, 0.91],
    },
    {   # B: lifetime PD has tripled and it is 15 days late
        "name": "B: retailer", "lgd": 0.45,
        "pd_origination": 0.020, "pd_current": 0.065, "days_past_due": 15,
        "forbearance": False, "watchlist": True,
        "pd_12m": 0.040, "marginal_pd": [0.040, 0.035, 0.030],
        "ead": [1_500_000, 1_000_000, 500_000], "discount": [0.97, 0.94, 0.91],
    },
    {   # C: 120 days past due, in default
        "name": "C: property developer", "lgd": 0.60,
        "pd_origination": 0.030, "pd_current": 1.000, "days_past_due": 120,
        "forbearance": True, "watchlist": True,
        "pd_12m": 1.000, "marginal_pd": [1.0],
        "ead": [900_000], "discount": [1.0],
    },
]
for loan in loans:
    print(f"{loan['name']:<24} exposure {loan['ead'][0]:>9,}   LGD {loan['lgd']:.0%}   "
          f"PD at origination {loan['pd_origination']:.1%} -> now {loan['pd_current']:.1%}   "
          f"{loan['days_past_due']} days past due")
```

## 2. Which stage is each loan in?

`ifrs_9_staging_criteria_assessment` combines the quantitative test (has the lifetime PD risen by a multiple or an absolute amount since origination?) with qualitative backstops: forbearance and the internal watchlist force at least stage 2, and 90 or more days past due forces stage 3. The final stage is the most severe of all the triggers.

```python run
client = Client()  # reads PYVAR_API_KEY

for loan in loans:
    result = client.credit_risk.ifrs_9_staging_criteria_assessment(
        pd_current=loan["pd_current"],
        pd_origination=loan["pd_origination"],
        days_past_due=loan["days_past_due"],
        forbearance=loan["forbearance"],
        watchlist=loan["watchlist"],
    )
    loan["stage"] = result["stage"]
    loan["triggers"] = result["triggers"]
    print(f"{loan['name']:<24} stage {result['stage']}   triggers: {', '.join(result['triggers']) or 'none'}")
```

```python check
assert [l["stage"] for l in loans] == [1, 2, 3], [l["stage"] for l in loans]
assert "relative_pd" in loans[1]["triggers"] and loans[1]["days_past_due"] < 30, "loan B is no longer a pure PD/watchlist stage 2"
```

Loan A stays in stage {{ loans[0]["stage"] }}. Loan B moves to stage {{ loans[1]["stage"] }}, triggered by {{ " and ".join(loans[1]["triggers"]) }}: its lifetime PD has risen from {{ loans[1]["pd_origination"] * 100 | .1f }}% to {{ loans[1]["pd_current"] * 100 | .1f }}%, more than the default 2x relative threshold, and it is on the watchlist, which forces at least stage 2. Its {{ loans[1]["days_past_due"] }} days past due are not what moved it: in this function days past due force stage 3 only from 90 days. Loan C is stage {{ loans[2]["stage"] }}, because it is {{ loans[2]["days_past_due"] }} days past due.

## 3. Measure the loss each stage needs

Stage 1 gets the 12-month ECL: the 12-month PD times the LGD times the exposure, discounted. Stages 2 and 3 get the lifetime ECL, which adds up that product over every remaining period, using the marginal (period-by-period) default probabilities. The helper below picks the right function for a loan and takes a PD multiplier, which step 4 uses.

```python run
def loan_ecl(loan, pd_multiplier=1.0):
    """The IFRS 9 ECL of one loan; pd_multiplier scales its default probabilities for a scenario."""
    scale = lambda p: min(p * pd_multiplier, 1.0)
    if loan["stage"] == 1:
        r = client.credit_risk.ifrs_9_12_month_ecl_stage_1(
            pd_12m=scale(loan["pd_12m"]), lgd=loan["lgd"],
            ead=loan["ead"][0], discount_factor=loan["discount"][0],
        )
    else:
        r = client.credit_risk.ifrs_9_lifetime_ecl_stage_2_3(
            marginal_pd=[scale(p) for p in loan["marginal_pd"]],
            lgd=[loan["lgd"]] * len(loan["marginal_pd"]),
            ead=loan["ead"], discount_factors=loan["discount"], stage=loan["stage"],
        )
    return r["ecl"]

base = [loan_ecl(loan) for loan in loans]
for loan, ecl in zip(loans, base):
    print(f"{loan['name']:<24} stage {loan['stage']}   ECL {ecl:>9,.0f}   "
          f"coverage {ecl / loan['ead'][0]:>6.2%} of exposure")
print(f"{'Base scenario total':<24} {'':>9}   ECL {sum(base):>9,.0f}")
```

```python check
cover = [e / l["ead"][0] for e, l in zip(base, loans)]
assert cover[0] < cover[1] < cover[2], cover
assert abs(base[0] - loans[0]["pd_12m"] * loans[0]["lgd"] * loans[0]["ead"][0] * loans[0]["discount"][0]) < 1e-6
```

Coverage rises with each stage: {{ base[0] / loans[0]["ead"][0] * 100 | .2f }}% for loan A, {{ base[1] / loans[1]["ead"][0] * 100 | .2f }}% for loan B and {{ base[2] / loans[2]["ead"][0] * 100 | .0f }}% for the defaulted loan C, which is its LGD, because its default probability is 1. Loan A's figure is easy to check by hand: 1.0% x 35% x 2,000,000 x 0.97 = {{ loans[0]["pd_12m"] * loans[0]["lgd"] * loans[0]["ead"][0] * loans[0]["discount"][0] | ,.0f }}.

## 4. Weight the economic scenarios

IFRS 9 asks for an unbiased, probability-weighted figure, not the base case alone. Run the same loans under a downside in which default probabilities are 1.6 times higher, then weight the two totals 70% and 30%.

```python run
downside = [loan_ecl(loan, pd_multiplier=1.6) for loan in loans]

weighted = client.credit_risk.ifrs_9_scenario_weighted_ecl(
    scenario_ecls=[sum(base), sum(downside)],
    scenario_weights=[0.70, 0.30],
)
print(f"{'':<24}{'Base (70%)':>12}{'Downside (30%)':>16}")
for loan, b, d in zip(loans, base, downside):
    print(f"{loan['name']:<24}{b:>12,.0f}{d:>16,.0f}")
print(f"{'Total':<24}{sum(base):>12,.0f}{sum(downside):>16,.0f}")
print(f"Probability-weighted ECL: {weighted['ecl']:,.0f}")
```

```python check
assert sum(downside) > sum(base)
assert abs(weighted["ecl"] - (0.7 * sum(base) + 0.3 * sum(downside))) < 1e-6
assert downside[2] == base[2], "the defaulted loan's PD is already 1, so a PD multiplier cannot change it"
assert downside[1] - base[1] > downside[0] - base[0], "loan B no longer contributes most of the increase"
```

The provision is {{ weighted["ecl"] | ,.0f }}: {{ weighted["ecl"] - sum(base) | ,.0f }} above the base case, which is the cost of taking the downside seriously. Most of that comes from loan B, whose ECL rises from {{ base[1] | ,.0f }} to {{ downside[1] | ,.0f }}; loan C does not move at all, because a PD already at 1 cannot be multiplied up. The scenario weights are a management judgement. The function does the arithmetic and returns each scenario's contribution; it does not choose the weights.

## The same call from REST, a notebook and Claude Code

Here is the stage 1 calculation for loan A through the three other surfaces.

```python run
stage1_params = {
    "pd_12m": 0.010, "lgd": 0.35, "ead": 2_000_000, "discount_factor": 0.97,
}
stage1 = client.credit_risk.ifrs_9_12_month_ecl_stage_1(**stage1_params)
print(stage1)
```

```surfaces
{
  "domain": "credit-risk",
  "function": "ifrs_9_12_month_ecl_stage_1",
  "params": "stage1_params",
  "result": "stage1",
  "prompt": "Using pyvar, what is the IFRS 9 stage 1 expected credit loss for a 2,000,000 loan with a 1.0% 12-month PD, a 35% LGD and a discount factor of 0.97?"
}
```

## What to check before you rely on it

- **The inputs are the hard part.** The functions turn PDs, LGDs and exposures into ECL; getting calibrated, forward-looking PDs (and the staging thresholds your policy sets) is the modelling work. pyvar has functions for that too: see `point_in_time_pd_estimation`, `through_the_cycle_pd_adjustment` and `macroeconomic_overlays_ecl`.
- **Check the staging rules against your policy.** The function applies the backstops above; IFRS 9 leaves each bank to define significant increase in credit risk (many banks add a 30-days-past-due rule), so confirm the thresholds, and pass your own `sicr_relative_threshold` where it differs.
- **Staging is held fixed across scenarios here.** In a full model a downside also moves loans between stages. Re-run `ifrs_9_staging_criteria_assessment` with each scenario's PDs if your policy requires it.
- **Scale.** A loan costs one staging call plus one ECL call per scenario; a real book is a loop (or a batch job) on a paid tier.
- **Not advice.** The loans are invented and the thresholds are the defaults. Your accounting policy decides the rest.

## Where to go next

- Capital for the same kind of loans: [Standardised or IRB?](credit-risk-sa-vs-irb-capital.md).
- The 55 credit-risk functions are on the [credit risk page](https://www.pyvar.com/domain-credit-risk.html).
- Run the same functions from your own tools: the [REST guide](https://www.pyvar.com/guide-rest-api.html), the [client guide](https://www.pyvar.com/guide-pyvar-client.html), the [Jupyter guide](https://www.pyvar.com/guide-pyvar-jupyter.html) and the [Claude plugins guide](https://www.pyvar.com/guide-claude-plugins.html).
