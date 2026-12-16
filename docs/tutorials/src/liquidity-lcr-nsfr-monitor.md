---
title: Monitor your LCR and NSFR: from the balance sheet to two ratios
domain: liquidity
level: beginner
minutes: 20
calls: 8
short: Monitor LCR and NSFR
summary: Value the liquid-asset buffer by level, compute 30-day stressed outflows, and calculate the Basel III Liquidity Coverage Ratio and Net Stable Funding Ratio for one balance sheet.
---

# Monitor your LCR and NSFR: from the balance sheet to two ratios

Basel III asks every bank two liquidity questions, and they are different questions:

- **Liquidity Coverage Ratio (LCR):** could you survive 30 days of severe stress? High-quality liquid assets (HQLA) divided by net cash outflows over those 30 days must be at least 100%.
- **Net Stable Funding Ratio (NSFR):** is your funding stable enough for what you hold? Available stable funding divided by required stable funding over a one-year horizon must be at least 100%.

**You will build** the monthly monitoring calculation for one balance sheet, from the raw balances to both ratios, with eight pyvar calls. The Python code makes [[CALLS]] API calls; a free key allows {{ FREE_DAILY }} a day.

**You need** a free pyvar API key ([how to get one](https://www.pyvar.com/guide-rest-api.html)), Python 3.11 or later, and:

```bash
pip install pyvar-client
export PYVAR_API_KEY=pyvar_...
```

The balance sheet is invented. The outputs on this page were produced by running exactly these blocks.

## 1. The liquid-asset buffer, by level

HQLA comes in three levels with increasing haircuts: Level 1 (cash, central bank reserves, top-rated sovereign bonds), Level 2A (for example covered bonds) and Level 2B (for example residential mortgage-backed securities). pyvar values each level after its haircut; the functions take the asset values as lists, so names live in your code.

```python run
from pyvar_client import Client

client = Client()  # reads PYVAR_API_KEY
liq = client.liquidity_risk

level1 = liq.hqla_level_1_asset_classifier(asset_values=[90_000_000, 80_000_000])   # reserves, government bonds
level2a = liq.hqla_level_2a_asset_classifier(asset_values=[30_000_000, 20_000_000], haircut=0.15)  # covered bonds, high-grade corporates
level2b = liq.hqla_level_2b_asset_classifier(asset_values=[12_000_000], haircut=0.25)  # RMBS

hqla = level1["post_haircut_value"] + level2a["post_haircut_value"] + level2b["post_haircut_value"]
for name, level in (("Level 1", level1), ("Level 2A", level2a), ("Level 2B", level2b)):
    print(f"{name:<9}{level['post_haircut_value']:>14,.0f}   {level['post_haircut_value'] / hqla:>6.1%} of HQLA")
print(f"{'HQLA':<9}{hqla:>14,.0f}")
```

```python check
l2_share = (level2a["post_haircut_value"] + level2b["post_haircut_value"]) / hqla
l2b_share = level2b["post_haircut_value"] / hqla
assert l2_share <= 0.40 and l2b_share <= 0.15, "the Level 2 composition caps would bind: apply them before the LCR"
```

The buffer is worth {{ hqla | ,.0f }} after haircuts. Basel also caps how much of it may be Level 2 (40% in total, and 15% for Level 2B); here Level 2 is {{ l2_share * 100 | .0f }}% and Level 2B {{ l2b_share * 100 | .0f }}% of the buffer, so the caps do not bind. If they bind for your book, apply them to the buffer before the next step: the LCR function takes the final stock of HQLA as an input.

## 2. Thirty days of stressed outflows

Outflows come from run-off assumptions on each kind of funding. The rates below are placeholders for this tutorial; take yours from your regulator's rulebook for each category. pyvar blends the retail categories and you add the rest.

```python run
retail = liq.retail_deposit_runoff_rate(
    deposit_balances=[250_000_000, 150_000_000],   # stable, less stable
    runoff_rates=[0.05, 0.10],
)
wholesale_unsecured = 400_000_000 * 0.40   # unsecured wholesale funding, 40% run-off
undrawn_facilities = 100_000_000 * 0.10    # committed lines to customers, 10% drawn

gross_outflows = retail["total_runoff"] + wholesale_unsecured + undrawn_facilities
gross_inflows = 80_000_000 * 0.50          # loans maturing in 30 days, 50% assumed received

print(f"Retail deposits (blended run-off {retail['blended_rate']:.1%}): {retail['total_runoff']:>13,.0f}")
print(f"Unsecured wholesale funding:                {wholesale_unsecured:>13,.0f}")
print(f"Undrawn committed facilities:               {undrawn_facilities:>13,.0f}")
print(f"Gross 30-day outflows:                      {gross_outflows:>13,.0f}")
print(f"Gross 30-day inflows:                       {gross_inflows:>13,.0f}")
```

## 3. The LCR

```python run
lcr = liq.liquidity_coverage_ratio_lcr(
    hqla=hqla, gross_outflows=gross_outflows, gross_inflows=gross_inflows
)
print(f"HQLA:                 {lcr['hqla']:>14,.0f}")
print(f"Net 30-day outflows:  {lcr['net_outflows']:>14,.0f}")
print(f"LCR:                  {lcr['lcr']:>14.1%}   compliant: {lcr['compliant']}")
```

```python check
assert lcr["compliant"] and 1.0 < lcr["lcr"] < 2.0
assert abs(lcr["net_outflows"] - (gross_outflows - min(gross_inflows, 0.75 * gross_outflows))) < 1.0
```

The LCR is {{ lcr["lcr"] * 100 | .1f }}%. Net outflows are gross outflows less recognised inflows: {{ gross_outflows | ,.0f }} less {{ lcr["capped_inflows"] | ,.0f }}. Basel caps recognised inflows at 75% of gross outflows (the function's `inflow_cap`), which stops a bank from netting its way to a low denominator; here the cap does not bind, because the inflows are only {{ gross_inflows / gross_outflows * 100 | .0f }}% of outflows.

## 4. Stable funding for a one-year horizon

Each funding source and each asset gets a factor: how much of it counts as stable funding available, and how much stable funding it requires. These factors are again yours to take from the rulebook; the ones below follow the usual pattern (long-term capital 100%, stable retail 95%, short wholesale 50%; liquid assets low, long loans high).

```python run
asf = liq.available_stable_funding_asf_calc(
    funding_amounts=[100_000_000, 250_000_000, 150_000_000, 400_000_000],
    asf_factors=[1.00, 0.95, 0.90, 0.50],    # capital, stable retail, less-stable retail, wholesale
)
rsf = liq.required_stable_funding_rsf_calc(
    asset_amounts=[170_000_000, 50_000_000, 12_000_000, 600_000_000, 68_000_000],
    rsf_factors=[0.05, 0.15, 0.50, 0.85, 1.00],  # Level 1, Level 2A, Level 2B, loans over a year, other
)
nsfr = liq.net_stable_funding_ratio_nsfr(
    available_stable_funding=asf["asf"], required_stable_funding=rsf["rsf"]
)
print(f"Available stable funding: {nsfr['asf']:>14,.0f}")
print(f"Required stable funding:  {nsfr['rsf']:>14,.0f}")
print(f"NSFR:                     {nsfr['nsfr']:>14.1%}   compliant: {nsfr['compliant']}")
```

```python check
assert nsfr["compliant"] and 1.0 < nsfr["nsfr"] < lcr["lcr"], "the NSFR should be the tighter ratio on this balance sheet"
assert abs(nsfr["asf"] - sum(asf["components"])) < 1.0
```

The NSFR is {{ nsfr["nsfr"] * 100 | .1f }}%, against an LCR of {{ lcr["lcr"] * 100 | .1f }}%. The same balance sheet is comfortable on one ratio and tighter on the other: the LCR is held up by a large liquid buffer, while the NSFR is dragged down by {{ rsf["components"][3] | ,.0f }} of required stable funding on the long loan book, funded partly with wholesale money that counts for only half.

## 5. The monitoring report

Put the two ratios side by side with their headroom, in money, which is what a treasurer acts on.

```python run
lcr_headroom = lcr["hqla"] - lcr["net_outflows"]          # HQLA above 100% of net outflows
nsfr_headroom = nsfr["asf"] - nsfr["rsf"]                  # stable funding above 100% of the requirement

print(f"{'':<8}{'ratio':>9}{'minimum':>9}{'headroom':>16}")
print(f"{'LCR':<8}{lcr['lcr']:>9.1%}{1.0:>9.0%}{lcr_headroom:>16,.0f}")
print(f"{'NSFR':<8}{nsfr['nsfr']:>9.1%}{1.0:>9.0%}{nsfr_headroom:>16,.0f}")
```

Headroom is the number to track month to month: the LCR could absorb {{ lcr_headroom | ,.0f }} more of net outflow before it hits 100%, and the NSFR {{ nsfr_headroom | ,.0f }} more of required stable funding.

## The same call from REST, a notebook and Claude Code

Here is the LCR from section 3 through the three other surfaces.

```python run
lcr_params = {"hqla": hqla, "gross_outflows": gross_outflows, "gross_inflows": gross_inflows}
```

```surfaces
{
  "domain": "liquidity",
  "function": "liquidity_coverage_ratio_lcr",
  "params": "lcr_params",
  "result": "lcr",
  "prompt": "Using pyvar, what is the Liquidity Coverage Ratio for 221.5 million of HQLA, 197.5 million of gross 30-day outflows and 40 million of gross inflows?"
}
```

## What to check before you rely on it

- **Run-off and funding factors are inputs.** pyvar applies the rates you give it. The numbers here are placeholders; use your supervisor's categories and rates, and keep them versioned.
- **HQLA eligibility and caps.** The classifiers value the assets you tell them are eligible, at the haircut you give. Whether an asset qualifies, and how the Level 2 caps interact with secured funding transactions, is for you to decide before calling them.
- **A month-end ratio is a snapshot.** The ratios are reported at a point in time; `cash_flow_ladder_30_day` and the survival-horizon functions show the path. See [How long do we survive a run?](liquidity-survival-horizon.md).
- **Not advice.** The balance sheet is invented.

## Where to go next

- The same bank under a run: [How long do we survive a run?](liquidity-survival-horizon.md).
- The 40 liquidity functions are on the [liquidity risk page](https://www.pyvar.com/domain-liquidity-risk.html).
- Run the same functions from your own tools: the [REST guide](https://www.pyvar.com/guide-rest-api.html), the [client guide](https://www.pyvar.com/guide-pyvar-client.html), the [Jupyter guide](https://www.pyvar.com/guide-pyvar-jupyter.html) and the [Claude plugins guide](https://www.pyvar.com/guide-claude-plugins.html).
