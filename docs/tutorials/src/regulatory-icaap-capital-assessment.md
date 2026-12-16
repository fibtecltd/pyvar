---
title: An ICAAP capital assessment: from Pillar 1 to the capital you should hold
domain: regulatory
level: intermediate
minutes: 20
calls: 5
short: An ICAAP capital assessment
summary: Stack Pillar 1, Pillar 2A, the combined buffer and a Pillar 2B stress buffer for one bank, and see at which layer its available capital runs out.
---

# An ICAAP capital assessment: from Pillar 1 to the capital you should hold

The minimum capital rule is only the bottom layer. In the internal capital adequacy assessment process (ICAAP), a bank assesses the capital it needs for the risks the minimum does not capture, and the supervisor reviews that assessment (the SREP) and may add to it. The result is a stack of layers, each with a different consequence if the bank falls into it.

**You will build** the capital stack for one bank and find where its available capital runs out, with five pyvar functions. The Python code makes [[CALLS]] API calls; a free key allows {{ FREE_DAILY }} a day.

**You need** a free pyvar API key ([how to get one](https://www.pyvar.com/guide-rest-api.html)), Python 3.11 or later, and:

```bash
pip install pyvar-client
export PYVAR_API_KEY=pyvar_...
```

The bank is invented. The outputs on this page were produced by running exactly these blocks.

## 1. The inputs

All amounts are in millions. Pillar 1 is the 8% minimum on RWA. The bank's own assessment adds capital for three risks the minimum does not cover, a supervisory stress test projects a peak loss of capital, and the buffers come from the combined requirement.

```python run
from pyvar_client import Client

M = 1_000_000
rwa = 50_000 * M
pillar1 = 0.08 * rwa
pillar2_risks = {"Credit concentration": 600 * M, "Interest rate risk in the banking book": 450 * M, "Pension obligations": 300 * M}
stress_depletion = 1_800 * M          # peak fall in CET1 in the supervisory stress scenario
available_capital = 9_000 * M

print(f"RWA {rwa / M:,.0f}   Pillar 1 (8%) {pillar1 / M:,.0f}   available capital {available_capital / M:,.0f}")
for name, amount in pillar2_risks.items():
    print(f"  add-on: {name:<42}{amount / M:>6,.0f}")
print(f"Stress-test peak depletion: {stress_depletion / M:,.0f}")
```

## 2. Pillar 2A and the supervisory requirement

Pillar 2A adds capital for risks that Pillar 1 under- or un-covers. The SREP turns it into a total requirement.

```python run
client = Client()  # reads PYVAR_API_KEY
reg = client.regulatory

p2a = reg.pillar_2a_capital(risk_addons=list(pillar2_risks.values()), risk_weighted_assets=rwa)
srep = reg.srep_capital_add_on(
    pillar1_requirement=pillar1, pillar2a_addon_ratio=p2a["pillar2a_ratio"], risk_weighted_assets=rwa
)
print(f"Pillar 2A:                 {p2a['pillar2a_capital'] / M:>8,.0f}   {p2a['pillar2a_ratio']:.2%} of RWA   ({p2a['n_components']} components)")
print(f"Total SREP requirement:    {srep['total_srep_requirement'] / M:>8,.0f}   {srep['tscr_ratio']:.2%} of RWA")
```

```python check
assert abs(p2a["pillar2a_capital"] - sum(pillar2_risks.values())) < 1.0
assert abs(srep["total_srep_requirement"] - (pillar1 + p2a["pillar2a_capital"])) < 1.0
```

The three add-ons total {{ p2a["pillar2a_capital"] / M | ,.0f }}, which is {{ p2a["pillar2a_ratio"] * 100 | .1f }}% of RWA. Added to Pillar 1's {{ pillar1 / M | ,.0f }}, the total SREP requirement is {{ srep["total_srep_requirement"] / M | ,.0f }}, or {{ srep["tscr_ratio"] * 100 | .1f }}% of RWA.

## 3. The buffers and the stress buffer

```python run
# the same buffer inputs as in the capital ratios tutorial: 2.5% conservation, 1.44% countercyclical, 1% systemic
cbr = reg.combined_buffer_requirement(
    capital_conservation_buffer_ratio=0.025, countercyclical_buffer_ratio=0.0144,
    systemic_buffer_ratio=0.01, risk_weighted_assets=rwa,
)
p2b = reg.pillar_2b_stress_buffer(stressed_capital_depletion=stress_depletion, risk_weighted_assets=rwa)
print(f"Combined buffer:           {cbr['combined_buffer_capital'] / M:>8,.0f}   {cbr['combined_buffer_ratio']:.2%} of RWA")
print(f"Pillar 2B stress buffer:   {p2b['pillar2b_buffer'] / M:>8,.0f}   {p2b['buffer_ratio']:.2%} of RWA")
```

The combined buffer is {{ cbr["combined_buffer_capital"] / M | ,.0f }} ({{ cbr["combined_buffer_ratio"] * 100 | .2f }}%): conservation, countercyclical and systemic. The Pillar 2B buffer is sized to the stress test: the bank should hold enough above its requirements to absorb the {{ stress_depletion / M | ,.0f }} of depletion the scenario projects, which is {{ p2b["buffer_ratio"] * 100 | .1f }}% of RWA.

## 4. The ICAAP view and the stack

`icaap_capital_assessment` aggregates Pillar 1 with the internally assessed risk components and compares the result with the available capital.

```python run
icaap = reg.icaap_capital_assessment(
    pillar1_capital=pillar1,
    risk_capital_components=list(pillar2_risks.values()),
    available_capital=available_capital,
)
print(f"ICAAP capital requirement: {icaap['total_capital_requirement'] / M:>8,.0f}   (Pillar 1 {pillar1 / M:,.0f} + Pillar 2 {icaap['pillar2_capital'] / M:,.0f})")
print(f"Available capital:         {icaap['available_capital'] / M:>8,.0f}   surplus {icaap['capital_surplus'] / M:,.0f}   adequate: {icaap['adequate']}")

layers = [
    ("Pillar 1 + Pillar 2A", srep["total_srep_requirement"]),
    ("+ combined buffer", cbr["combined_buffer_capital"]),
    ("+ Pillar 2B stress buffer", p2b["pillar2b_buffer"]),
]
running = 0.0
print()
print(f"{'layer':<28}{'amount':>9}{'cumulative':>12}{'headroom':>10}")
for name, amount in layers:
    running += amount
    print(f"{name:<28}{amount / M:>9,.0f}{running / M:>12,.0f}{(available_capital - running) / M:>10,.0f}")
```

```python check
cumulative = []
running = 0.0
for _, amount in layers:
    running += amount
    cumulative.append(available_capital - running)
assert icaap["adequate"] and abs(icaap["total_capital_requirement"] - srep["total_srep_requirement"]) < 1.0
assert cumulative[0] > 0 and cumulative[1] > 0 and cumulative[2] < 0, "the bank should run out of capital in the last layer"
```

Against the ICAAP requirement of {{ icaap["total_capital_requirement"] / M | ,.0f }} the bank has a surplus of {{ icaap["capital_surplus"] / M | ,.0f }}, and the function says capital is adequate. The ICAAP figure equals the SREP requirement from section 2, because both are Pillar 1 plus the same three add-ons.

The stack tells you more. The bank clears the buffers, with {{ cumulative[1] / M | ,.0f }} of headroom after them, and runs out in the last layer: with the Pillar 2B stress buffer it is {{ -cumulative[2] / M | ,.0f }} short. The two shortfalls mean different things. Falling into the combined buffer restricts distributions by rule; falling short of a stress buffer is a conversation with the supervisor about where capital would be after the stress. How each layer is treated depends on your regime: in some jurisdictions the stress layer is guidance, not a hard requirement.

## The same call from REST, a notebook and Claude Code

Here is the Pillar 2A calculation from section 2 through the three other surfaces.

```python run
p2a_params = {"risk_addons": [600 * M, 450 * M, 300 * M], "risk_weighted_assets": rwa}
```

```surfaces
{
  "domain": "regulatory",
  "function": "pillar_2a_capital",
  "params": "p2a_params",
  "result": "p2a",
  "prompt": "Using pyvar, what is the Pillar 2A capital for three risk add-ons of 600, 450 and 300 million on 50 billion of RWA?"
}
```

## What to check before you rely on it

- **The layers are regime-specific.** This tutorial follows the usual European and UK shape (Pillar 1, Pillar 2A, combined buffer, Pillar 2B or guidance). Which layers are requirements, which are guidance, and how they are ordered depends on your supervisor.
- **Own funds composition.** Each layer has rules on how much must be CET1. This tutorial compares total available capital with total layers; the composition test is separate.
- **The add-ons are the point.** The quality of an ICAAP is in how each Pillar 2 amount is derived: the risk-specific functions (`irrbb_internal_model`, `credit_concentration_risk_hhi`, `oprisk_economic_capital`) are where that work lives.
- **The stress depletion is an input.** pyvar sizes the buffer from the depletion you give it; the stress test that produces it is your own or your supervisor's.
- **Not advice.** The bank is invented.

## Where to go next

- The ratios and buffers that sit under this stack: [Capital ratios, buffers and the output floor](regulatory-capital-ratios-and-buffers.md).
- The 30 regulatory functions are on the [regulatory page](https://www.pyvar.com/domain-regulatory.html).
- Run the same functions from your own tools: the [REST guide](https://www.pyvar.com/guide-rest-api.html), the [client guide](https://www.pyvar.com/guide-pyvar-client.html), the [Jupyter guide](https://www.pyvar.com/guide-pyvar-jupyter.html) and the [Claude plugins guide](https://www.pyvar.com/guide-claude-plugins.html).
