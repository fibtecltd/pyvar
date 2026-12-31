---
title: IRRBB in practice: the six standard shocks, EVE and NII
domain: alm
level: intermediate
minutes: 20
calls: 7
short: IRRBB: the six shocks
summary: Build the six Basel rate shocks, measure the change in the economic value of equity against Tier 1 capital, and set it beside the 12-month net interest income effect.
---

# IRRBB in practice: the six standard shocks, EVE and NII

Interest rate risk in the banking book (IRRBB) is measured two ways, and a supervisor expects both:

- **Economic value of equity (EVE):** the present value of the bank's assets less its liabilities, and how it changes when rates move. It looks at the whole life of the book.
- **Net interest income (NII):** what the bank earns over the next 12 months, and how that changes when rates move. It looks at the near term.

Basel prescribes six standard rate shocks for the EVE test and an **outlier test**: if the worst ΔEVE is more than 15% of Tier 1 capital, the supervisor looks harder at the bank.

**You will build** both measures for one balance sheet, with five pyvar functions: the shocks, the base EVE, the outlier test (at the standard and at a larger shock), and the NII effect in both directions. The Python code makes [[CALLS]] API calls; a free key allows {{ FREE_DAILY }} a day.

**You need** a free pyvar API key ([how to get one](https://www.pyvar.com/guide-rest-api.html)), Python 3.11 or later, and:

```bash
pip install pyvar-client
export PYVAR_API_KEY=pyvar_...
```

The balance sheet is invented. The outputs on this page were produced by running exactly these blocks.

## 1. The banking book as cashflows

For EVE you need the cashflows of assets and liabilities, by time bucket, and a discount rate for each bucket. Here are seven buckets out to 10 years, with a zero curve that rises gently.

```python run
from pyvar_client import Client

client = Client()  # reads PYVAR_API_KEY
alm = client.alm

times = [0.5, 1, 2, 3, 5, 7, 10]                              # years
rates = [0.030, 0.031, 0.032, 0.033, 0.034, 0.035, 0.036]    # zero rates, decimal
M = 1_000_000
asset_cashflows = [350 * M, 300 * M, 260 * M, 170 * M, 120 * M, 60 * M, 40 * M]
liability_cashflows = [540 * M, 280 * M, 150 * M, 80 * M, 40 * M, 10 * M, 0]
net_cashflows = [a - l for a, l in zip(asset_cashflows, liability_cashflows)]
tier1_capital = 180 * M

print(f"{'bucket (yrs)':<14}{'assets':>10}{'liabilities':>13}{'net':>10}")
for t, a, l, n in zip(times, asset_cashflows, liability_cashflows, net_cashflows):
    print(f"{t:<14}{a / M:>10,.0f}{l / M:>13,.0f}{n / M:>10,.0f}")
```

Liabilities fall due sooner than assets: the first bucket holds {{ liability_cashflows[0] / M | .0f }} million of liabilities against {{ asset_cashflows[0] / M | .0f }} million of assets, and from one year on the bank is net long. That is the shape that makes the result below interesting.

## 2. The six shocks

BCBS 368 defines six scenarios: a parallel move up and down, a steepener and a flattener (short and long rates moving in opposite directions), and a short-rate rise and fall. `irrbb_six_standard_rate_shocks` builds each as a shock per tenor. Its defaults are 200bp parallel, 300bp short and 225bp long: the US dollar sizes in force since 1 January 2026 (BCBS 578, which updated the 2016 sizes). The sizes are set by currency, so for another one pass its figures as `parallel_bps`, `short_bps` and `long_bps`.

```python run
shocks = alm.irrbb_six_standard_rate_shocks(tenors=times)

show_tenors = (0.5, 3, 10)
print(f"{'shock (bp) at':<14}" + "".join(f"{t:>8}y" for t in show_tenors))
for name, curve in shocks.items():
    print(f"{name:<14}" + "".join(f"{curve[times.index(t)] * 10_000:>9.0f}" for t in show_tenors))
```

The parallel shocks move every tenor by the same {{ shocks["parallel_up"][0] * 10000 | .0f }}bp. The others rotate the curve: the steepener lowers the 6-month rate by {{ -shocks["steepener"][0] * 10000 | .0f }}bp and raises the 10-year rate by {{ shocks["steepener"][-1] * 10000 | .0f }}bp. You do not need to apply them yourself: the EVE functions below take the base curve and the shock sizes and apply all six.

## 3. The base EVE

```python run
eve = alm.economic_value_of_equity_eve(
    asset_cashflows=asset_cashflows, asset_times=times,
    liability_cashflows=liability_cashflows, liability_times=times,
    asset_rates=rates, liability_rates=rates,
)
print(f"PV of assets:       {eve['pv_assets']:>14,.0f}")
print(f"PV of liabilities:  {eve['pv_liabilities']:>14,.0f}")
print(f"EVE:                {eve['eve']:>14,.0f}")
```

## 4. The outlier test

`alm_stress_test` applies the six shocks to the net cashflows, takes the worst change in EVE and compares it with Tier 1 capital. Run it first at the standard 200bp parallel shock, then at 300bp to see how much room is left.

```python run
standard = alm.alm_stress_test(
    net_cashflows=net_cashflows, times=times, base_rates=rates,
    tier1_capital=tier1_capital, parallel_bps=200,
)
larger = alm.alm_stress_test(
    net_cashflows=net_cashflows, times=times, base_rates=rates,
    tier1_capital=tier1_capital, parallel_bps=300,
)

print(f"{'scenario':<14}{'change in EVE':>16}")
for name, delta in standard["scenario_results"].items():
    print(f"{name:<14}{delta:>16,.0f}")
print()
for label, r in (("200bp parallel", standard), ("300bp parallel", larger)):
    print(f"{label}: worst change {r['worst_case_eve']:>12,.0f} = {r['eve_capital_ratio']:.1%} of Tier 1, outlier test breached: {r['breaches_15pct']}")
```

```python check
assert abs(standard["scenario_results"]["parallel_up"] - standard["worst_case_eve"]) < 1.0, "the worst scenario is no longer the parallel rise"
assert not standard["breaches_15pct"] and larger["breaches_15pct"], "the 200bp / 300bp contrast no longer straddles the 15% line"
assert eve["eve"] > 0
```

At the standard shock the worst case is the parallel rise, which takes {{ -standard["worst_case_eve"] | ,.0f }} off an EVE of {{ eve["eve"] | ,.0f }}: {{ standard["eve_capital_ratio"] * 100 | .1f }}% of Tier 1 capital, inside the 15% line. The book gains from a fall in rates by {{ standard["scenario_results"]["parallel_down"] | ,.0f }}, because its net cashflows from one year out are positive and their present value rises when rates fall. At a 300bp shock the same book loses {{ -larger["worst_case_eve"] | ,.0f }}, or {{ larger["eve_capital_ratio"] * 100 | .1f }}% of Tier 1, and the outlier test is breached. The headroom in the standard test is the question to ask your treasurer: a 100bp larger move is the difference between a pass and a conversation with the supervisor.

## 5. The near-term view: net interest income

EVE says the book loses value when rates rise. Net interest income can say the opposite, because over 12 months it depends only on what reprices within the year. Start with the repricing gap: assets and liabilities by the time they next reprice.

```python run
gap = alm.repricing_gap_analysis(
    bucket_assets=[500 * M, 350 * M, 250 * M],
    bucket_liabilities=[350 * M, 150 * M, 600 * M],
    bucket_labels=["up to 3m", "3-12m", "over 1y"],
)
for label, value in gap["gap"].items():
    print(f"{label:<10}{value:>14,.0f}")
print(f"{'total':<10}{gap['total_gap']:>14,.0f}")

within_year_assets = (500 + 350) * M
within_year_liabilities = (350 + 150) * M
up = alm.nii_sensitivity_rate_shock(
    rate_sensitive_assets=within_year_assets,
    rate_sensitive_liabilities=within_year_liabilities, rate_shock=0.02,
)
down = alm.nii_sensitivity_rate_shock(
    rate_sensitive_assets=within_year_assets,
    rate_sensitive_liabilities=within_year_liabilities, rate_shock=-0.02,
)
print()
print(f"Gap repricing within 12 months: {up['repricing_gap']:>14,.0f}")
print(f"NII change, rates +200bp:       {up['delta_nii']:>14,.0f}")
print(f"NII change, rates -200bp:       {down['delta_nii']:>14,.0f}")
```

```python check
assert up["delta_nii"] > 0 > down["delta_nii"]
assert standard["scenario_results"]["parallel_up"] < 0, "EVE and NII no longer point in opposite directions for a rate rise"
assert abs(up["repricing_gap"] - (gap["cumulative_gap"][1])) < 1.0
```

The 12-month gap is {{ up["repricing_gap"] | ,.0f }}: more assets than liabilities reprice within the year, so the bank is **asset-sensitive**. A 200bp rise adds {{ up["delta_nii"] | ,.0f }} to NII over the year and a 200bp fall costs {{ -down["delta_nii"] | ,.0f }}.

Set that beside section 4. For a 200bp rise, NII goes **up** by {{ up["delta_nii"] | ,.0f }} while EVE goes **down** by {{ -standard["scenario_results"]["parallel_up"] | ,.0f }}. Neither number is wrong: they look at different horizons. A bank that watched only NII would feel safe about rising rates and miss the long-dated exposure; a bank that watched only EVE would miss that the next 12 months of earnings are protected. Report both, and say which one your limits are written on.

## The same call from REST, a notebook and Claude Code

Here is the outlier test from section 4 through the three other surfaces.

```python run
stress_params = {
    "net_cashflows": net_cashflows, "times": times, "base_rates": rates,
    "tier1_capital": tier1_capital, "parallel_bps": 200,
}
```

```surfaces
{
  "domain": "alm",
  "function": "alm_stress_test",
  "params": "stress_params",
  "result": "standard",
  "show": ["worst_case_eve", "eve_capital_ratio", "breaches_15pct"],
  "prompt": "Using pyvar, run the IRRBB six-shock stress test on my net cashflows by bucket against 180 million of Tier 1 capital, and tell me whether the 15% outlier test is breached."
}
```

## What to check before you rely on it

- **The NII model is a gap model.** `nii_sensitivity_rate_shock` multiplies the 12-month repricing gap by the shock. It has no deposit pass-through, no basis risk and no customer behaviour, and a supervisor expects a richer NII simulation: see `nii_simulation_baseline` and `nii_simulation_stress`.
- **Non-maturity deposits and prepayments** change the cashflows that EVE depends on. They are the subject of [Deposits and transfer prices](alm-deposits-and-ftp.md); in the standardised framework they come from the supervisor's behavioural rules.
- **Shock sizes depend on the currency.** The tutorial uses the function's defaults, the US dollar sizes. `alm_stress_test` takes only the parallel size and keeps the US dollar short and long ones; for another currency use `eve_sensitivity_analysis`, which takes all three. Use the sizes your supervisor prescribes for the currency of each book.
- **The curve and the buckets are inputs.** Use your own zero curve and a cashflow ladder that reflects the real book, with the shocks floored where your rulebook requires.
- **Not advice.** The balance sheet is invented.

## Where to go next

- How deposits are modelled and priced: [Deposits and transfer prices](alm-deposits-and-ftp.md).
- The 33 ALM functions are on the [ALM page](https://www.pyvar.com/domain-alm.html).
- Run the same functions from your own tools: the [REST guide](https://www.pyvar.com/guide-rest-api.html), the [client guide](https://www.pyvar.com/guide-pyvar-client.html), the [Jupyter guide](https://www.pyvar.com/guide-pyvar-jupyter.html) and the [Claude plugins guide](https://www.pyvar.com/guide-claude-plugins.html).
