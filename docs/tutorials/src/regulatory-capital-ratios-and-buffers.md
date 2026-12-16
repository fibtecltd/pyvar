---
title: Capital ratios, buffers and the output floor: where does the bank really stand?
domain: regulatory
level: intermediate
minutes: 20
calls: 9
short: Capital ratios and buffers
summary: Compute the Basel III capital and leverage ratios, build the combined buffer requirement, and see how the Basel IV output floor can move a bank from comfortable to restricted.
---

# Capital ratios, buffers and the output floor: where does the bank really stand?

A bank's capital position is a set of ratios compared with a stack of requirements: minimum ratios, then buffers on top of them. A bank that is above the minimum but inside its buffers is not in breach, but it is restricted in what it may pay out. And the denominator, risk-weighted assets (RWA), is no longer only what the bank's own models say: the Basel IV **output floor** puts a lower bound under it.

**You will build** the full position for one bank: the four Basel III ratios, the buffer stack, and the effect of the output floor, with seven pyvar functions. The Python code makes [[CALLS]] API calls; a free key allows {{ FREE_DAILY }} a day.

**You need** a free pyvar API key ([how to get one](https://www.pyvar.com/guide-rest-api.html)), Python 3.11 or later, and:

```bash
pip install pyvar-client
export PYVAR_API_KEY=pyvar_...
```

The bank is invented. The outputs on this page were produced by running exactly these blocks.

## 1. The bank

All amounts are in millions. RWA is shown twice: as the bank's internal models compute it, and as the standardised approach would, because the floor compares them.

```python run
from pyvar_client import Client

M = 1_000_000
cet1_capital = 5_200 * M
tier1_capital = 6_000 * M          # CET1 plus additional Tier 1
total_capital = 7_500 * M          # Tier 1 plus Tier 2
leverage_exposure = 150_000 * M
internal_rwa = 50_000 * M
standardised_rwa = 78_000 * M

print(f"CET1 {cet1_capital / M:,.0f}   Tier 1 {tier1_capital / M:,.0f}   total capital {total_capital / M:,.0f}")
print(f"RWA, internal models {internal_rwa / M:,.0f}   RWA, standardised {standardised_rwa / M:,.0f}")
print(f"Leverage exposure measure {leverage_exposure / M:,.0f}")
```

## 2. The output floor

The floor says the bank's RWA cannot fall below 72.5% of what the standardised approach would give. If the internal models are more favourable than that, the floor binds and RWA is lifted.

```python run
client = Client()  # reads PYVAR_API_KEY
reg = client.regulatory

floor = reg.basel_iv_output_floor(internal_model_rwa=internal_rwa, standardised_rwa=standardised_rwa)
rwa = floor["floored_rwa"]
print(f"Internal-model RWA:      {internal_rwa / M:>10,.0f}")
print(f"Floor (72.5% of {standardised_rwa / M:,.0f}):  {floor['floor_rwa'] / M:>10,.0f}")
print(f"RWA after the floor:     {rwa / M:>10,.0f}   binding: {floor['binding']}, uplift {floor['rwa_uplift'] / M:,.0f}")
```

```python check
assert floor["binding"] and rwa > internal_rwa
assert abs(floor["floor_rwa"] - 0.725 * standardised_rwa) < 1.0
```

The floor is {{ floor["floor_rwa"] / M | ,.0f }}, higher than the {{ internal_rwa / M | ,.0f }} the bank's models give, so it binds and RWA rises by {{ floor["rwa_uplift"] / M | ,.0f }}, or {{ floor["rwa_uplift"] / internal_rwa * 100 | .0f }}%. Every capital ratio below uses the floored figure.

## 3. The four ratios

```python run
cet1_before = reg.basel_iii_cet1_ratio(cet1_capital=cet1_capital, risk_weighted_assets=internal_rwa)
cet1 = reg.basel_iii_cet1_ratio(cet1_capital=cet1_capital, risk_weighted_assets=rwa)
tier1 = reg.basel_iii_tier1_ratio(tier1_capital=tier1_capital, risk_weighted_assets=rwa)
total = reg.basel_iii_total_capital_ratio(total_capital=total_capital, risk_weighted_assets=rwa)
leverage = reg.basel_iii_leverage_ratio(tier1_capital=tier1_capital, total_exposure=leverage_exposure)

print(f"{'':<22}{'ratio':>8}{'minimum':>9}{'surplus':>9}")
print(f"{'CET1 before the floor':<22}{cet1_before['cet1_ratio']:>8.2%}{cet1_before['minimum']:>9.1%}{cet1_before['surplus']:>9.2%}")
for label, r, key in (("CET1", cet1, "cet1_ratio"), ("Tier 1", tier1, "tier1_ratio"),
                      ("Total capital", total, "total_capital_ratio"), ("Leverage", leverage, "leverage_ratio")):
    print(f"{label:<22}{r[key]:>8.2%}{r['minimum']:>9.1%}{r['surplus']:>9.2%}")
```

```python check
assert all(r["compliant"] for r in (cet1_before, cet1, tier1, total, leverage))
assert cet1["cet1_ratio"] < cet1_before["cet1_ratio"]
assert abs(leverage["leverage_ratio"] - tier1_capital / leverage_exposure) < 1e-6
```

Every ratio is above its minimum, even after the floor. The floor takes the CET1 ratio from {{ cet1_before["cet1_ratio"] * 100 | .2f }}% to {{ cet1["cet1_ratio"] * 100 | .2f }}%. The leverage ratio does not move, at {{ leverage["leverage_ratio"] * 100 | .2f }}%: it is Tier 1 over an exposure measure that has nothing to do with risk weights.

## 4. The buffer stack

On top of the 4.5% CET1 minimum a bank must hold a capital conservation buffer (2.5%), a countercyclical buffer (the bank's exposure-weighted average of the rates set by each country where it lends) and, if it is systemically important, a systemic buffer. Together they are the **combined buffer requirement**.

```python run
ccyb = reg.countercyclical_capital_buffer(
    exposure_amounts=[30_000 * M, 12_000 * M, 8_000 * M],    # home country and two others
    country_ccyb_rates=[0.02, 0.01, 0.0],
    risk_weighted_assets=rwa,
)
cbr = reg.combined_buffer_requirement(
    capital_conservation_buffer_ratio=0.025,
    countercyclical_buffer_ratio=ccyb["ccyb_rate"],
    systemic_buffer_ratio=0.01,
    risk_weighted_assets=rwa,
)
ccob = reg.capital_conservation_buffer(cet1_ratio=cet1["cet1_ratio"], risk_weighted_assets=rwa)

required_cet1 = cet1["minimum"] + cbr["combined_buffer_ratio"]
print(f"Countercyclical buffer:    {ccyb['ccyb_rate']:.2%}")
print(f"Combined buffer:           {cbr['combined_buffer_ratio']:.2%}  ({cbr['combined_buffer_capital'] / M:,.0f})")
print(f"CET1 required with buffers: {cet1['minimum']:.2%} + {cbr['combined_buffer_ratio']:.2%} = {required_cet1:.2%}")
print(f"CET1 held after the floor:  {cet1['cet1_ratio']:.2%}   shortfall to the requirement: {required_cet1 - cet1['cet1_ratio']:+.2%}")
print(f"Conservation buffer test alone: required {ccob['required_cet1_ratio']:.1%}, met {ccob['buffer_met']}, distributions restricted {ccob['mda_restricted']}")
```

```python check
assert cet1_before["cet1_ratio"] > required_cet1 > cet1["cet1_ratio"], "the floor should move CET1 from above the buffered requirement to below it"
assert ccob["buffer_met"] and not ccob["mda_restricted"]
```

The combined buffer comes to {{ cbr["combined_buffer_ratio"] * 100 | .2f }}%: {{ 2.5 }}% conservation, {{ ccyb["ccyb_rate"] * 100 | .2f }}% countercyclical (the exposure-weighted average of 2%, 1% and 0%) and {{ 1.0 }}% systemic. Added to the 4.5% minimum, the bank needs a CET1 ratio of {{ required_cet1 * 100 | .2f }}% to avoid restrictions.

Now compare. Before the floor the bank had {{ cet1_before["cet1_ratio"] * 100 | .2f }}%, comfortably above it. After the floor it has {{ cet1["cet1_ratio"] * 100 | .2f }}%, which is {{ (required_cet1 - cet1["cet1_ratio"]) * 100 | .2f }} percentage points inside the buffer. The conservation-buffer function on its own says all is well, because 2.5% above the 4.5% minimum is only 7.0%, and the bank holds more than that. It is the *combined* requirement that the floor pushes the bank below, and that is the one that triggers limits on dividends and bonuses. A check against the conservation buffer alone would have missed it.

## 5. What it would take to get back

```python run
extra_cet1 = required_cet1 * rwa - cet1_capital        # the CET1 that would lift the ratio to the requirement
print(f"Extra CET1 needed to meet the combined requirement: {extra_cet1 / M:,.0f}")
print(f"Or RWA reduction at constant capital:               {(rwa - cet1_capital / required_cet1) / M:,.0f}")
```

```python check
assert abs((cet1_capital + extra_cet1) / rwa - required_cet1) < 1e-12
assert extra_cet1 > 0
```

The bank is {{ extra_cet1 / M | ,.0f }} of CET1 short of the requirement, or it could shed {{ (rwa - cet1_capital / required_cet1) / M | ,.0f }} of RWA. This is arithmetic on the numbers above, not a recommendation: how a bank restores a buffer is a management and supervisory matter.

## The same call from REST, a notebook and Claude Code

Here is the combined buffer requirement from section 4 through the three other surfaces.

```python run
cbr_params = {
    "capital_conservation_buffer_ratio": 0.025, "countercyclical_buffer_ratio": ccyb["ccyb_rate"],
    "systemic_buffer_ratio": 0.01, "risk_weighted_assets": rwa,
}
```

```surfaces
{
  "domain": "regulatory",
  "function": "combined_buffer_requirement",
  "params": "cbr_params",
  "result": "cbr",
  "prompt": "Using pyvar, what is the combined buffer requirement for a 2.5% conservation buffer, a 1.44% countercyclical buffer and a 1% systemic buffer on 56.55 billion of RWA?"
}
```

## What to check before you rely on it

- **Requirements are jurisdiction-specific.** The minimums and buffers here are the Basel III framework. National rules add to them (a Pillar 2 requirement, institution-specific buffers) and set their own phase-in for the output floor. Take the numbers that apply to your bank.
- **Composition matters.** CET1, additional Tier 1 and Tier 2 must each be eligible and within limits; these functions take the amounts you supply. CET1 that has to fill a gap in additional Tier 1 or Tier 2 cannot also count towards the buffers. This bank holds {{ (tier1_capital - cet1_capital) / rwa * 100 | .2f }}% of RWA in additional Tier 1 against the 1.5% that the 6% Tier 1 minimum leaves for it, so its real CET1 requirement is a little higher than the {{ required_cet1 * 100 | .2f }}% shown.
- **The floor is simplified.** The function applies the floor factor to the standardised total. Transitional arrangements and the exact scope of the floor are for your rulebook.
- **Buffer usage and MDA.** Being inside the combined buffer restricts distributions by a formula, not all at once; the maximum distributable amount depends on where in the buffer the bank sits.
- **Not advice.** The bank is invented.

## Where to go next

- From the buffers to the full capital the bank should hold: [An ICAAP capital assessment](regulatory-icaap-capital-assessment.md).
- The 30 regulatory functions are on the [regulatory page](https://www.pyvar.com/domain-regulatory.html).
- Run the same functions from your own tools: the [REST guide](https://www.pyvar.com/guide-rest-api.html), the [client guide](https://www.pyvar.com/guide-pyvar-client.html), the [Jupyter guide](https://www.pyvar.com/guide-pyvar-jupyter.html) and the [Claude plugins guide](https://www.pyvar.com/guide-claude-plugins.html).
