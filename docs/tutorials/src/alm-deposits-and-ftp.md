---
title: Deposits and transfer prices: how long is a current account, and what is it worth?
domain: alm
level: intermediate
minutes: 20
calls: 7
short: Deposits and transfer prices
summary: Estimate how much of a deposit balance is stable, model its run-off, find its duration, and use that to price a loan and a deposit against a funds transfer pricing curve.
---

# Deposits and transfer prices: how long is a current account, and what is it worth?

A current account can be withdrawn on demand, so by contract it is overnight money. In practice most of the balance stays for years. How a bank treats that gap decides two things: the interest rate risk it reports (a long-lived deposit is long-term funding, not overnight) and the margin each business line is credited with (a deposit that funds long-term lending is worth more than the overnight rate).

**You will build** the chain from a balance history to a transfer price: how much of the balance is stable, how it runs off, how long it effectively lasts, and what a loan and a deposit earn against a transfer-pricing curve. The Python code makes [[CALLS]] API calls; a free key allows {{ FREE_DAILY }} a day.

**You need** a free pyvar API key ([how to get one](https://www.pyvar.com/guide-rest-api.html)), Python 3.11 or later, and:

```bash
pip install pyvar-client numpy
export PYVAR_API_KEY=pyvar_...
```

The balances are synthetic. The outputs on this page were produced by running exactly these blocks (numpy {{ NUMPY }}).

## 1. How much of the balance is stable?

Three years of month-end balances for a pool of current accounts, in millions. They drift upward with a seasonal wobble and two sharp dips.

```python run
import numpy as np
from pyvar_client import Client

client = Client()  # reads PYVAR_API_KEY
alm = client.alm

rng = np.random.default_rng(5)
months = np.arange(36)
balances = 1000 * (1 + 0.004 * months) + 25 * np.sin(2 * np.pi * months / 12) + rng.normal(0, 8, 36)
balances[[14, 27]] -= 90       # two months with large withdrawals
balances = balances.round(1)

core_fraction = 0.70   # the core share this tutorial will assume in section 2
stability = alm.non_maturity_deposit_stability(
    balance_history=balances.tolist(), confidence_level=0.99
)
print(f"Latest balance:  {balances[-1]:>10,.1f}m")
print(f"Lowest balance:  {balances.min():>10,.1f}m")
print(f"Stable floor:    {stability['stable_balance']:>10,.1f}m  ({stability['stable_fraction']:.1%})")
print(f"Volatile part:   {stability['volatile_balance']:>10,.1f}m")
```

The function looks at how the balance has behaved and returns a stable floor at 99% confidence: {{ stability["stable_balance"] | ,.1f }}m of {{ balances[-1] | ,.1f }}m, or {{ stability["stable_fraction"] * 100 | .0f }}%. That is the data-driven view. Many banks then split the book into **core** (stable, sticky) and **non-core** deposits with a judgemental split, usually more cautious than the history alone supports. That is the next step, with a core fraction of {{ core_fraction * 100 | .0f }}%.

## 2. Core and non-core run-off

`behavioural_modelling_nmds` takes your core fraction and the annual run-off of each part and projects the balance forward.

```python run
total = 1000_000_000
nmd = alm.behavioural_modelling_nmds(
    total_balance=total, core_fraction=core_fraction,
    core_runoff_rate=0.05, non_core_runoff_rate=0.50, horizon_years=5,
)
print(f"Core balance:      {nmd['core_balance']:>14,.0f}")
print(f"Non-core balance:  {nmd['non_core_balance']:>14,.0f}")
print(f"Surviving after 5 years: {nmd['surviving_balance']:>14,.0f}  ({nmd['surviving_balance'] / total:.1%})")
```

Of {{ total | ,.0f }}, {{ nmd["core_balance"] | ,.0f }} is treated as core. With 5% of the core and 50% of the non-core running off each year, {{ nmd["surviving_balance"] / total * 100 | .1f }}% is still on the books after five years: mostly core deposits. The split and the run-off rates are your behavioural assumptions, and a supervisor will ask for the evidence behind them; section 1 is one source of it.

## 3. How long is the core, effectively?

A core deposit that decays by 5% a year is a stream of funding that fades gradually. `core_deposit_duration` values that stream as a decaying annuity and returns its effective duration, the number to use when you need a maturity for the pool.

```python run
duration = alm.core_deposit_duration(
    core_balance=nmd["core_balance"], decay_rate=0.05, discount_rate=0.03
)
print(f"Effective duration of the core:        {duration['core_deposit_duration']:>6.2f} years")
print(f"Closed form, no truncation:            {duration['closed_form_duration']:>6.2f} years")
print(f"Present value of the core funding:     {duration['present_value']:>14,.0f}")
```

```python check
assert 5 < duration["core_deposit_duration"] < duration["closed_form_duration"]
```

The core behaves like funding of about {{ duration["core_deposit_duration"] | .1f }} years, not overnight. The function also returns the closed-form value of {{ duration["closed_form_duration"] | .1f }} years, which assumes the stream runs for ever; the first figure cuts the run-off off at 30 years by default (`max_years`), which is why it is lower. Use the truncated one unless you have a reason to be more generous.

## 4. The transfer pricing curve

Funds transfer pricing (FTP) gives each business a fair price for the money it uses or supplies. The curve is a base funding rate by tenor plus a term liquidity spread.

```python run
tenors = [1, 2, 3, 5, 7, 10]
ftp_curve = alm.ftp_curve_construction(
    tenors=tenors,
    base_curve=[0.030, 0.031, 0.032, 0.034, 0.035, 0.036],
    liquidity_spreads=[0.001, 0.0015, 0.002, 0.003, 0.0035, 0.004],
)
for tenor, rate in zip(ftp_curve["tenors"], ftp_curve["ftp_curve"]):
    print(f"{tenor:>4.0f} years   {rate:.2%}")

def ftp_at(years):
    """The curve's rate at a tenor between its points (linear interpolation)."""
    return float(np.interp(years, ftp_curve["tenors"], ftp_curve["ftp_curve"]))
```

## 5. Price a loan and a deposit

A 5-year loan is priced at the 5-year point of the curve. The deposit is priced at the point that matches how long it actually lasts: its effective duration from section 3, not overnight.

```python run
loan_ftp = ftp_at(5)
loan = alm.funds_transfer_pricing_ftp(
    notional=1_000_000, customer_rate=0.055, ftp_rate=loan_ftp, is_asset=True
)

deposit_ftp = ftp_at(duration["core_deposit_duration"])
deposit = alm.funds_transfer_pricing_ftp(
    notional=1_000_000, customer_rate=0.010, ftp_rate=deposit_ftp, is_asset=False
)
overnight = alm.funds_transfer_pricing_ftp(
    notional=1_000_000, customer_rate=0.010, ftp_rate=ftp_at(1), is_asset=False
)

print(f"{'':<34}{'customer':>9}{'transfer':>9}{'margin':>10}")
print(f"{'5-year loan, per 1,000,000':<34}{0.055:>9.2%}{loan_ftp:>9.2%}{loan['commercial_margin']:>10,.0f}")
print(f"{'Deposit, priced at its duration':<34}{0.010:>9.2%}{deposit_ftp:>9.2%}{deposit['commercial_margin']:>10,.0f}")
print(f"{'Deposit, priced at 1 year':<34}{0.010:>9.2%}{ftp_at(1):>9.2%}{overnight['commercial_margin']:>10,.0f}")
```

```python check
assert deposit["commercial_margin"] > overnight["commercial_margin"] > 0
assert loan["commercial_margin"] > 0
assert abs(loan["commercial_margin"] - 1_000_000 * (0.055 - loan_ftp)) < 1.0
```

The loan earns {{ loan["commercial_margin"] | ,.0f }} a year over its transfer price per million lent ({{ 5.5 }}% less {{ loan_ftp * 100 | .2f }}%). The deposit pays {{ 1.0 }}% against a transfer price of {{ deposit_ftp * 100 | .2f }}% at its duration, a margin of {{ deposit["commercial_margin"] | ,.0f }} per million, against {{ overnight["commercial_margin"] | ,.0f }} if it were priced at the short end of the curve. The difference, {{ deposit["commercial_margin"] - overnight["commercial_margin"] | ,.0f }} per million a year, is the value the behavioural model gives the deposit-gathering business, and it is entirely a consequence of the core fraction and the decay rate you chose.

## The same call from REST, a notebook and Claude Code

Here is the deposit's transfer pricing from section 5 through the three other surfaces.

```python run
deposit_params = {
    "notional": 1_000_000, "customer_rate": 0.010, "ftp_rate": deposit_ftp, "is_asset": False,
}
```

```python check
assert round(deposit_ftp * 100, 2) == 3.98, "the surfaces prompt below quotes a 3.98% transfer rate"
```

```surfaces
{
  "domain": "alm",
  "function": "funds_transfer_pricing_ftp",
  "params": "deposit_params",
  "result": "deposit",
  "prompt": "Using pyvar, what are the commercial margin and funding value of a 1,000,000 deposit that pays the customer 1.0% when the transfer rate is 3.98%?"
}
```

## What to check before you rely on it

- **Behaviour, not contract.** The core fraction, the run-off rates and the decay rate are assumptions. A supervisor will want back-testing evidence; for IRRBB, the standardised framework sets caps on how much of the balance may be treated as core and on its average maturity. Check yours against it.
- **Rate sensitivity.** A deposit that does not follow market rates one for one (a "beta" below one) changes the NII picture, which is covered in [IRRBB in practice](alm-irrbb-six-shocks.md).
- **One curve.** The FTP curve here mixes a base curve and a liquidity spread you supplied. Real FTP policies add further charges (liquidity buffer, contingent liquidity) and are agreed with the businesses.
- **Not advice.** The balances and rates are synthetic.

## Where to go next

- The interest rate risk that these deposits feed into: [IRRBB in practice](alm-irrbb-six-shocks.md).
- The 33 ALM functions are on the [ALM page](https://www.pyvar.com/domain-alm.html).
- Run the same functions from your own tools: the [REST guide](https://www.pyvar.com/guide-rest-api.html), the [client guide](https://www.pyvar.com/guide-pyvar-client.html), the [Jupyter guide](https://www.pyvar.com/guide-pyvar-jupyter.html) and the [Claude plugins guide](https://www.pyvar.com/guide-claude-plugins.html).
