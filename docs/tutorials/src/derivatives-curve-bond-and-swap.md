---
title: A curve, a bond and a swap: from par rates to duration and a swap valuation
domain: derivatives
level: intermediate
minutes: 20
calls: 7
short: A curve, a bond and a swap
summary: Bootstrap a zero curve from par rates, price a bond and measure its duration and convexity, and value an interest rate swap off the same curve.
---

# A curve, a bond and a swap: from par rates to duration and a swap valuation

Almost everything on a rates desk starts from a curve. Quoted par rates are turned into discount factors, and discount factors price bonds and swaps. This tutorial goes the whole way, and checks the risk numbers (duration and convexity) against re-pricing, which is the test of whether you read them correctly.

**You will build** a zero curve, the price and risk of a 5-year bond, and the value of a 5-year swap, with six pyvar functions. The Python code makes [[CALLS]] API calls; a free key allows {{ FREE_DAILY }} a day.

**You need** a free pyvar API key ([how to get one](https://www.pyvar.com/guide-rest-api.html)), Python 3.11 or later, and:

```bash
pip install pyvar-client numpy
export PYVAR_API_KEY=pyvar_...
```

The rates are invented. The outputs on this page were produced by running exactly these blocks (numpy {{ NUMPY }}).

## 1. From par rates to a zero curve

Market quotes for bonds are **par rates**: the coupon at which a bond of that maturity prices at par. Pricing needs **zero rates** and **discount factors**: the rate and the present value of 1 paid at a single date. Bootstrapping converts one into the other, maturity by maturity.

```python run
import numpy as np
from pyvar_client import Client

client = Client()  # reads PYVAR_API_KEY
dv = client.derivatives

maturities = [1, 2, 3, 4, 5]
par_rates = [0.0300, 0.0325, 0.0350, 0.0365, 0.0380]

curve = dv.bootstrap_yield_curve(par_rates=par_rates, maturities=maturities, frequency=1)
print(f"{'years':>6}{'par rate':>10}{'zero rate':>11}{'discount factor':>17}")
for t, par, zero, df in zip(maturities, par_rates, curve["zero_rates"], curve["discount_factors"]):
    print(f"{t:>6}{par:>10.2%}{zero:>11.3%}{df:>17.6f}")
```

```python check
z = curve["zero_rates"]
assert all(abs(curve["discount_factors"][i] - np.exp(-z[i] * maturities[i])) < 1e-6 for i in range(5)), "zero rates are no longer continuously compounded"
assert abs(z[0] - np.log(1 + par_rates[0])) < 1e-6
# the defining property: a par bond at its par rate is worth its face value
assert abs(sum(par_rates[4] * d for d in curve["discount_factors"]) + curve["discount_factors"][4] - 1.0) < 1e-6
```

Two conventions to read off the table. The zero rates are **continuously compounded**: the discount factor is `exp(-zero rate x years)`, which the first check confirms. That is why the 1-year zero rate, {{ curve["zero_rates"][0] * 100 | .3f }}%, is lower than the 3.00% par rate it was bootstrapped from: it is `ln(1.03)`, the same discount factor in a different compounding convention. And the check you can do yourself on the curve: the 5-year par bond's coupons and principal, discounted at these factors, add up to exactly 1.

## 2. A bond

Price a 5-year bond with a 4% semi-annual coupon at a yield of 3.5%.

```python run
bond = dv.bond_pricer_fixed_coupon(face_value=100, coupon_rate=0.04, yield_rate=0.035, maturity=5, frequency=2)
cashflows = bond["cashflows"]
times = [0.5 * i for i in range(1, len(cashflows) + 1)]
print(f"Price: {bond['price']:.4f}   (coupon above yield, so a premium to 100)")
print(f"{len(cashflows)} cashflows: {cashflows[0]} every six months, {cashflows[-1]} at maturity")
```

## 3. Duration, convexity and DV01

Duration tells you how much the price moves when the yield moves; convexity corrects for the curvature; DV01 is the money change for one basis point.

```python run
risk = dict(cashflows=cashflows, times=times, yield_rate=0.035, frequency=2)
duration = dv.modified_duration(**risk)
convexity = dv.convexity(**risk)
dv01 = dv.dv01_pvbp(**risk)

print(f"Modified duration: {duration['modified_duration']:.3f} years   (Macaulay {duration['macaulay_duration']:.3f})")
print(f"Convexity:         {convexity['convexity']:.2f}")
print(f"DV01:              {dv01['dv01']:.4f} per 1bp, per 100 of face")
```

```python check
assert abs(dv01["dv01"] - duration["modified_duration"] * bond["price"] * 1e-4) < 1e-4
assert duration["modified_duration"] < duration["macaulay_duration"] < 5
```

Modified duration is {{ duration["modified_duration"] | .3f }}: the price falls by about {{ duration["modified_duration"] | .2f }}% for each 1% rise in yield. DV01 follows from it: {{ duration["modified_duration"] | .3f }} x {{ bond["price"] | .3f }} x 0.0001 = {{ duration["modified_duration"] * bond["price"] * 1e-4 | .4f }}, which is the {{ dv01["dv01"] | .4f }} the function returns.

## 4. Do the risk numbers predict the real move?

Re-price the bond at a yield 100bp higher and compare with what duration and convexity predicted.

```python run
shocked = dv.bond_pricer_fixed_coupon(face_value=100, coupon_rate=0.04, yield_rate=0.045, maturity=5, frequency=2)
actual = shocked["price"] - bond["price"]
shock = 0.01
by_duration = -duration["modified_duration"] * shock * bond["price"]
by_both = by_duration + 0.5 * convexity["convexity"] * shock**2 * bond["price"]

print(f"Actual price change for +100bp:     {actual:+.4f}")
print(f"Duration alone predicts:            {by_duration:+.4f}   (error {by_duration - actual:+.4f})")
print(f"Duration and convexity predict:     {by_both:+.4f}   (error {by_both - actual:+.4f})")
```

```python check
assert abs(by_both - actual) < abs(by_duration - actual) / 10
assert by_duration < actual, "duration alone overstates the fall"
```

The yield rise cuts the price by {{ -actual | .3f }}. Duration alone predicts {{ -by_duration | .3f }}, too large a fall, because it treats the price as a straight line in yield when it is convex. Adding the convexity term gives {{ -by_both | .3f }}, within {{ abs(by_both - actual) | .3f }} of the real move. The convexity term grows with the square of the shock, so for a 1% move it is small and for a 3% move it would be nine times as large.

## 5. A swap on the same curve

A vanilla interest rate swap exchanges a fixed rate for a floating rate. To value one you need the **forward rates** that the floating leg will pay and the **discount factors** to bring everything to today. Both come from the curve in section 1.

```python run
dfs = np.array(curve["discount_factors"])
previous = np.concatenate([[1.0], dfs[:-1]])
forwards = (previous / dfs - 1).tolist()        # the rate for each year, implied by the curve

swap = dv.interest_rate_swap_irs_pricer(
    notional=10_000_000, fixed_rate=0.036, forward_rates=forwards,
    discount_factors=curve["discount_factors"], accruals=[1.0] * 5, pay_fixed=True,
)
print("Forward rates by year:", ", ".join(f"{f:.3%}" for f in forwards))
print(f"Par swap rate:         {swap['par_rate']:.4%}")
print(f"Fixed rate paid:       {0.036:.4%}")
print(f"Value of the payer swap: {swap['value']:,.0f}")
```

```python check
assert swap["par_rate"] > 0.036 and swap["value"] > 0
assert abs(swap["value"] - (swap["float_pv"] - swap["fixed_pv"])) < 1.0
assert abs(swap["par_rate"] - (1 - dfs[-1]) / dfs.sum()) < 1e-6, "the par rate should be (1 - last discount factor) / annuity"
assert abs(swap["par_rate"] - par_rates[4]) < 1e-6, "the par swap rate should equal the 5-year par rate"
```

The par swap rate, the fixed rate at which the swap is worth nothing, is {{ swap["par_rate"] * 100 | .3f }}%, the same as the 5-year par rate we started from: a par swap and a par bond are the same promise seen two ways. The payer of the fixed leg pays 3.6%, below par, so a payer swap has positive value: {{ swap["value"] | ,.0f }}, the present value of the floating leg ({{ swap["float_pv"] | ,.0f }}) less the fixed leg ({{ swap["fixed_pv"] | ,.0f }}). The par rate is also computable by hand as `(1 - last discount factor) / annuity`, which the check above confirms.

## The same call from REST, a notebook and Claude Code

Here is the bond DV01 from section 3 through the three other surfaces.

```python run
dv01_params = {"cashflows": cashflows, "times": times, "yield_rate": 0.035, "frequency": 2}
```

```surfaces
{
  "domain": "derivatives",
  "function": "dv01_pvbp",
  "params": "dv01_params",
  "result": "dv01",
  "prompt": "Using pyvar, what is the DV01 of a 5-year bond with a 4% semi-annual coupon and 100 face, at a 3.5% yield?"
}
```

## What to check before you rely on it

- **Bootstrapping inputs.** The function assumes par instruments at evenly spaced maturities and a single curve. Real curves are built from deposits, futures and swaps, and in a modern market a separate overnight (OIS) curve discounts the cashflows: see `ois_curve_sonia_sofr` and `overnight_index_swap_ois`.
- **A flat-yield bond.** Section 2 prices at one yield. The sum of the cashflows discounted on the zero curve (the curve-consistent price) differs slightly: see `zero_coupon_bond_pricer` and `z_spread_calculator`.
- **Day counts and calendars.** The swap here has annual periods of exactly 1.0 years. A real swap has day-count fractions, payment dates and a fixing convention.
- **Not advice.** The curve and the swap are invented.

## Where to go next

- The equity side: [Price an option and read its Greeks](derivatives-option-pricing-and-greeks.md).
- The 62 derivatives functions are on the [derivatives page](https://www.pyvar.com/domain-derivatives.html).
- Run the same functions from your own tools: the [REST guide](https://www.pyvar.com/guide-rest-api.html), the [client guide](https://www.pyvar.com/guide-pyvar-client.html), the [Jupyter guide](https://www.pyvar.com/guide-pyvar-jupyter.html) and the [Claude plugins guide](https://www.pyvar.com/guide-claude-plugins.html).
