---
title: KRIs, early warning and SMA capital: the operational risk dashboard
domain: operational
level: beginner
minutes: 15
calls: 8
short: KRIs and SMA capital
summary: Classify four key risk indicators against their thresholds, spot the one that is drifting before it breaches, compute Basel's standardised measurement approach capital and allocate it to business lines.
---

# KRIs, early warning and SMA capital: the operational risk dashboard

Operational risk has two clocks. **Key risk indicators (KRIs)** run on the short one: measurable signals, such as failed trades or system downtime, with thresholds that say when to act, before a loss happens. **Capital** runs on the long one: Basel's standardised measurement approach (SMA) turns the size of the business and its loss history into a regulatory capital figure.

**You will build** the monthly operational risk page that shows both, with four pyvar functions: a red/amber/green classification of four KRIs, the trend of one, the SMA capital with and without the loss history, and the allocation of that capital to business lines. The Python code makes [[CALLS]] API calls; a free key allows {{ FREE_DAILY }} a day.

**You need** a free pyvar API key ([how to get one](https://www.pyvar.com/guide-rest-api.html)), Python 3.11 or later, and:

```bash
pip install pyvar-client numpy
export PYVAR_API_KEY=pyvar_...
```

The figures are invented. The outputs on this page were produced by running exactly these blocks (numpy {{ NUMPY }}).

## 1. Four KRIs against their thresholds

Each KRI has a current value, an amber threshold and a red threshold, and a direction: for most, a higher value is worse; for availability, a lower one is.

```python run
import numpy as np
from pyvar_client import Client

client = Client()  # reads PYVAR_API_KEY
op = client.operational_risk

kris = [
    # name, current value, amber, red, direction
    ("Failed trades per 1,000",     7.0,  5.0, 10.0, "higher_breach"),
    ("System availability %",      99.2, 99.5, 99.0, "lower_breach"),
    ("Overdue audit actions",       42,   20,   40,  "higher_breach"),
    ("Phishing click rate %",        2.1,  5.0, 10.0, "higher_breach"),
]

status = {}
for name, value, amber, red, direction in kris:
    result = op.kri_threshold_breach_detection(
        value=value, amber_threshold=amber, red_threshold=red, direction=direction
    )
    status[name] = result["status"]
    print(f"{name:<26}{value:>7}   amber {amber:>5}  red {red:>5}   {result['status'].upper()}")
```

```python check
assert list(status.values()) == ["amber", "amber", "red", "green"], status
```

One indicator is red ({{ [n for n, s in status.items() if s == "red"][0] }}), two are amber and one is green. For a lower-is-worse indicator, the thresholds are ordered the other way: availability is amber below 99.5% and would be red below 99.0%, so 99.2% is amber.

## 2. The indicator that is drifting

A status is a snapshot. A trend tells you which green or amber indicator will be red next month. `kri_trend_analysis` fits a line through the history.

```python run
failed_trades = [3.1, 3.4, 3.8, 4.5, 5.2, 5.9, 6.4, 7.0]    # eight months, oldest first
trend = op.kri_trend_analysis(observations=failed_trades, higher_is_worse=True)
months_to_red = (10.0 - failed_trades[-1]) / trend["slope"]
print(f"Trend: {trend['trend']}, slope {trend['slope']:+.3f} per month, latest {trend['latest']}")
print(f"At that slope the red threshold (10.0) is about {months_to_red:.1f} months away")
```

```python check
assert trend["trend"] == "deteriorating"
assert abs(trend["slope"] - np.polyfit(range(len(failed_trades)), failed_trades, 1)[0]) < 1e-4
assert 2 < months_to_red < 6
```

Failed trades have risen every month: the slope is {{ trend["slope"] | +.2f }} per month, and the function calls the trend {{ trend["trend"] }}. It is amber today ({{ failed_trades[-1] }} against an amber line of 5.0), and at the same pace it reaches red in about {{ months_to_red | .0f }} months. The slope is the ordinary least-squares line, which you can check with `numpy.polyfit`; the extrapolation is an arithmetic illustration, not a forecast.

## 3. Standardised measurement approach capital

The SMA has three inputs: a **Business Indicator** (BI), a size measure from the financial statements; a **loss component**, 15 times the bank's average annual operational losses; and the **internal loss multiplier** (ILM), which scales the capital up or down depending on how the bank's own losses compare with its size. Below a BI of 1 billion the ILM is fixed at 1.

```python run
business_indicator = 2_500_000_000
average_annual_loss = 18_000_000
loss_component = 15 * average_annual_loss

with_losses = op.basel_standardised_measurement_sma(
    business_indicator=business_indicator, loss_component=loss_component, use_ilm=True
)
size_only = op.basel_standardised_measurement_sma(
    business_indicator=business_indicator, loss_component=loss_component, use_ilm=False
)
print(f"Business Indicator Component:  {with_losses['bic']:>14,.0f}")
print(f"Internal loss multiplier:      {with_losses['ilm']:>14.3f}")
print(f"SMA capital with losses:       {with_losses['sma_capital']:>14,.0f}")
print(f"SMA capital from size alone:   {size_only['sma_capital']:>14,.0f}")
```

```python check
assert abs(with_losses["bic"] - (0.12 * 1e9 + 0.15 * (business_indicator - 1e9))) < 1.0
assert with_losses["ilm"] < 1 and with_losses["sma_capital"] < size_only["sma_capital"]
assert abs(with_losses["sma_capital"] / (with_losses["bic"] * with_losses["ilm"]) - 1) < 1e-5   # the API rounds ILM to 6 places
assert size_only["ilm"] == 1.0
```

A Business Indicator of {{ business_indicator | ,.0f }} falls in the second bucket, where the marginal coefficient is 15% above 1 billion and 12% below, giving a component of {{ with_losses["bic"] | ,.0f }}. The bank's losses (a loss component of {{ loss_component | ,.0f }}) are small relative to that, so the multiplier is {{ with_losses["ilm"] | .3f }}, below 1, and capital falls to {{ with_losses["sma_capital"] | ,.0f }}, {{ (1 - with_losses["sma_capital"] / size_only["sma_capital"]) * 100 | .1f }}% less than the {{ size_only["sma_capital"] | ,.0f }} that size alone would require. A bank with a bad loss history would see the multiplier above 1 instead. That is the link between the two clocks: a weaker control environment shows up first in the KRIs and, if it produces losses, later in the multiplier.

## 4. Allocate it to business lines

```python run
lines = ["Retail", "Corporate", "Markets", "Payments"]
standalone_risk = [40_000_000, 25_000_000, 20_000_000, 15_000_000]
allocation = op.oprisk_capital_allocation(
    total_capital=with_losses["sma_capital"], business_line_risks=standalone_risk
)
for name, share, amount in zip(lines, allocation["shares"], allocation["allocations"]):
    print(f"{name:<12}{share:>7.0%}{amount:>16,.0f}")
print(f"{'Total':<12}{'':>7}{sum(allocation['allocations']):>16,.0f}")
```

```python check
assert abs(sum(allocation["allocations"]) - with_losses["sma_capital"]) < 1.0
assert allocation["shares"][0] == max(allocation["shares"])
```

The allocation is pro rata by each line's standalone risk, so the shares ({{ allocation["shares"][0] * 100 | .0f }}%, {{ allocation["shares"][1] * 100 | .0f }}%, {{ allocation["shares"][2] * 100 | .0f }}% and {{ allocation["shares"][3] * 100 | .0f }}%) are the standalone shares, and the allocations add back to the total of {{ sum(allocation["allocations"]) | ,.0f }}.

## The same call from REST, a notebook and Claude Code

Here is the SMA calculation from section 3 through the three other surfaces.

```python run
sma_params = {
    "business_indicator": business_indicator, "loss_component": loss_component, "use_ilm": True,
}
```

```surfaces
{
  "domain": "operational",
  "function": "basel_standardised_measurement_sma",
  "params": "sma_params",
  "result": "with_losses",
  "prompt": "Using pyvar, what is the Basel SMA operational risk capital for a Business Indicator of 2.5 billion and a loss component of 270 million?"
}
```

## What to check before you rely on it

- **Thresholds are policy.** The amber and red lines come from your risk appetite and are reviewed with the business. pyvar classifies against them; it does not set them.
- **Business Indicator.** The BI is built from the interest, services and financial components of the accounts, with its own definitions and adjustments. Here it is an input; take it from your finance function's regulatory return.
- **Loss component.** The SMA's loss component uses ten years of internal losses above a data-quality threshold. The average used here is a single invented figure.
- **Where the ILM applies.** Whether a bank must use its own loss history is a matter of national implementation; the function lets you switch it off, as section 3 does.
- **Not advice.** The numbers are invented.

## Where to go next

- The internal-model view of the same risk: [From loss data to operational VaR](operational-loss-data-to-opvar.md).
- The 44 operational-risk functions are on the [operational risk page](https://www.pyvar.com/domain-operational-risk.html).
- Run the same functions from your own tools: the [REST guide](https://www.pyvar.com/guide-rest-api.html), the [client guide](https://www.pyvar.com/guide-pyvar-client.html), the [Jupyter guide](https://www.pyvar.com/guide-pyvar-jupyter.html) and the [Claude plugins guide](https://www.pyvar.com/guide-claude-plugins.html).
