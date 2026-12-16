---
title: How long do we survive a run? Stress scenarios, survival horizon and buffer size
domain: liquidity
level: intermediate
minutes: 20
calls: 6
short: Survival horizon under stress
summary: Stress a bank's liquidity three ways, find the day the buffer runs out under a front-loaded run, and size the buffer that carries it through 30 days.
---

# How long do we survive a run? Stress scenarios, survival horizon and buffer size

The LCR is a ratio at a point in time. A treasurer also needs the *path*: if the money starts leaving, on which day does the buffer run out, and how big would it have to be to last the full 30 days? Supervisors ask for the same thing in an internal liquidity adequacy assessment (ILAAP), under several scenarios, not only the regulatory one.

**You will build** three stress scenarios for one bank, the day-by-day survival horizon of the worst one, and the buffer that closes the gap, with five pyvar functions. The Python code makes [[CALLS]] API calls; a free key allows {{ FREE_DAILY }} a day.

**You need** a free pyvar API key ([how to get one](https://www.pyvar.com/guide-rest-api.html)), Python 3.11 or later, and:

```bash
pip install pyvar-client
export PYVAR_API_KEY=pyvar_...
```

The bank is invented. The outputs on this page were produced by running exactly these blocks.

## 1. The bank

Deposits and funding on one side, the liquid-asset buffer by level on the other. The buffer values are after haircuts, for example the output of the classifiers in [Monitor your LCR and NSFR](liquidity-lcr-nsfr-monitor.md).

```python run
from pyvar_client import Client

client = Client()  # reads PYVAR_API_KEY
liq = client.liquidity_risk

retail_deposits = 400_000_000
wholesale_funding = 400_000_000
hqla_by_level = [170_000_000, 42_500_000, 9_000_000]    # Level 1, 2A, 2B after haircuts
hqla = sum(hqla_by_level)
print(f"Retail deposits {retail_deposits:,}   wholesale funding {wholesale_funding:,}   HQLA {hqla:,}")
```

## 2. Three scenarios

An **idiosyncratic** shock is specific to the bank: depositors and lenders lose confidence in it. A **market-wide** shock hits everyone: the price of the assets in the buffer falls, so the buffer shrinks even though nothing leaves. A **combined** scenario has both at once, which is the one that matters because a bank-specific scare during a market crisis is what real runs look like.

```python run
idiosyncratic = liq.idiosyncratic_stress_scenario(
    retail_deposits=retail_deposits, wholesale_funding=wholesale_funding, hqla=hqla,
    retail_runoff=0.10, wholesale_runoff=0.45,
)

market_haircuts = [0.0, 0.30, 0.50]      # extra price falls on Level 1, 2A, 2B
market_wide = liq.market_wide_stress_scenario(
    hqla_by_level=hqla_by_level, market_haircuts=market_haircuts,
    outflow=100_000_000,                 # outflow that happens in any market crisis
)

combined = liq.combined_stress_scenario(
    retail_deposits=retail_deposits, wholesale_funding=wholesale_funding,
    hqla_by_level=hqla_by_level, market_haircuts=market_haircuts,
    retail_runoff=0.10, wholesale_runoff=0.45,
)

print(f"{'Scenario':<16}{'surplus / deficit':>20}   survives")
for name, r in (("Idiosyncratic", idiosyncratic), ("Market-wide", market_wide), ("Combined", combined)):
    print(f"{name:<16}{r['surplus_deficit']:>20,.0f}   {r['survives']}")
```

```python check
assert idiosyncratic["survives"] and market_wide["survives"] and not combined["survives"]
assert 0 < idiosyncratic["surplus_deficit"] < 0.02 * hqla, "the idiosyncratic scenario should only just survive"
```

The bank survives each shock on its own and fails the two together. Alone, the idiosyncratic run leaves a surplus of only {{ idiosyncratic["surplus_deficit"] | ,.0f }}, and the market-wide shock leaves {{ market_wide["surplus_deficit"] | ,.0f }}: it shrinks the buffer but assumes only {{ 100000000 | ,.0f }} of outflow. Combined, the buffer shrinks from {{ hqla | ,.0f }} to {{ combined["stressed_hqla"] | ,.0f }} while {{ combined["net_outflow"] | ,.0f }} walks out, a deficit of {{ -combined["surplus_deficit"] | ,.0f }}. A stress test that runs the two shocks separately would have reported two passes.

## 3. When does it run out?

The combined scenario says the buffer is too small over the horizon; it does not say *when*. Runs are front-loaded: most of the money leaves in the first days. Spread the stressed outflow over 30 days with a decay of 10% a day, and walk the buffer down.

```python run
days = 30
weights = [0.9 ** d for d in range(days)]
total = sum(weights)
daily_outflows = [combined["net_outflow"] * w / total for w in weights]

survival = liq.survival_horizon_calculator(
    hqla=combined["stressed_hqla"], daily_net_outflows=daily_outflows
)
print(f"Outflow on day 1: {daily_outflows[0]:,.0f}   on day 10: {daily_outflows[9]:,.0f}   on day 30: {daily_outflows[-1]:,.0f}")
print(f"Buffer after stress: {survival['hqla']:,.0f}")
print(f"Survival: {survival['survival_days']} full days; the buffer first goes negative on day {survival['survival_days'] + 1}, by {-survival['terminal_buffer']:,.0f}")
```

```python check
assert 0 < survival["survival_days"] < days
assert survival["terminal_buffer"] < 0
assert abs(sum(daily_outflows) - combined["net_outflow"]) < 1.0
```

The bank survives {{ survival["survival_days"] }} full days of the {{ days }}-day horizon, and the buffer first goes negative on day {{ survival["survival_days"] + 1 }}. The first day alone takes {{ daily_outflows[0] | ,.0f }}; by day 10 the outflow is down to {{ daily_outflows[9] | ,.0f }} a day. The `terminal_buffer` the function returns is the balance on that first negative day; the whole {{ days }}-day deficit is the {{ -combined["surplus_deficit"] | ,.0f }} the combined scenario reported.

The decay of 10% a day is an assumption you should state with the result, because the answer depends on it. The total outflow is the same in every row below; only its timing changes. This table is worked out here in plain Python, without the API:

```python run
def breach_day(decay):
    """The first day the stressed buffer goes negative when outflows decay by `decay` each day."""
    shape = [decay ** d for d in range(days)]
    scale = combined["net_outflow"] / sum(shape)
    remaining = combined["stressed_hqla"]
    for day, weight in enumerate(shape, start=1):
        remaining -= weight * scale
        if remaining < 0:
            return day

print("Decay a day   buffer first negative on day")
breach = {}
for rate in (0.20, 0.10, 0.05, 0.00):
    breach[rate] = breach_day(1 - rate)
    print(f"{rate:>10.0%}   {breach[rate]:>10}")
```

```python check
assert breach[0.10] == survival["survival_days"] + 1, "the local table no longer matches the API's result for 10%"
assert breach[0.20] < breach[0.10] < breach[0.05] < breach[0.00] <= days
```

A faster-fading run, with more of the money leaving early, uses up the buffer sooner: at 20% a day the buffer is gone on day {{ breach[0.20] }}, at 10% on day {{ breach[0.10] }} (the API's answer, which the table reproduces) and with outflows spread evenly over the month on day {{ breach[0.00] }}. State the shape you assumed next to the number of days.

## 4. How big a buffer would carry it?

`liquidity_buffer_sizing` returns the buffer that covers the peak cumulative outflow, with an optional management uplift.

```python run
sizing = liq.liquidity_buffer_sizing(stressed_net_outflows=daily_outflows, confidence_buffer=0.10)
shortfall = sizing["required_buffer"] - combined["stressed_hqla"]
print(f"Peak cumulative outflow: {sizing['peak_cumulative_outflow']:>14,.0f}  (day {sizing['peak_period'] + 1})")
print(f"Required buffer (+10%):  {sizing['required_buffer']:>14,.0f}")
print(f"Buffer after stress:     {combined['stressed_hqla']:>14,.0f}")
print(f"Shortfall to close:      {shortfall:>14,.0f}")

fixed = liq.survival_horizon_calculator(
    hqla=combined["stressed_hqla"] + shortfall, daily_net_outflows=daily_outflows
)
print(f"With the shortfall closed: survival {fixed['survival_days']} days, terminal buffer {fixed['terminal_buffer']:,.0f}")
```

```python check
assert shortfall > 0
assert fixed["terminal_buffer"] >= 0, "the sized buffer should carry the whole horizon"
assert abs(sizing["peak_cumulative_outflow"] - combined["net_outflow"]) < 1.0
```

The peak cumulative outflow is the whole {{ sizing["peak_cumulative_outflow"] | ,.0f }}, reached on the last day; with a 10% uplift the buffer should be {{ sizing["required_buffer"] | ,.0f }}, which is {{ shortfall | ,.0f }} more than the stressed buffer holds. The last call is the check on the answer: add the shortfall to the stressed buffer, run the same path again, and the buffer ends the horizon with {{ fixed["terminal_buffer"] | ,.0f }} to spare.

## The same call from REST, a notebook and Claude Code

Here is the survival horizon from section 3 through the three other surfaces.

```python run
survival_params = {"hqla": combined["stressed_hqla"], "daily_net_outflows": daily_outflows}
```

```surfaces
{
  "domain": "liquidity",
  "function": "survival_horizon_calculator",
  "params": "survival_params",
  "result": "survival",
  "prompt": "Using pyvar, how many days does a buffer of 204.25 million survive if net outflows follow the 30-day path I give you?"
}
```

## What to check before you rely on it

- **The path is an assumption.** The decay of 10% a day is a modelling choice, not a regulatory rate; the table in section 3 shows how far the answer moves with it. Use your own deposit and funding behaviour data when you have it.
- **Scenarios are yours to define.** The run-off and haircut figures are illustrative. For an ILAAP, use the scenarios your policy and supervisor set, and keep them versioned.
- **Contractual flows and the counterbalancing capacity.** This tutorial treats the buffer as fully liquid at its stressed value from day 1. A real analysis also looks at the contractual cash-flow ladder (`cash_flow_ladder_30_day`) and how fast each asset can be turned into cash (`liquidity_var_liqvar`, `central_bank_facility_eligibility`).
- **Not advice.** The bank is invented.

## Where to go next

- The regulatory ratios for a similar balance sheet: [Monitor your LCR and NSFR](liquidity-lcr-nsfr-monitor.md).
- The 40 liquidity functions are on the [liquidity risk page](https://www.pyvar.com/domain-liquidity-risk.html).
- Run the same functions from your own tools: the [REST guide](https://www.pyvar.com/guide-rest-api.html), the [client guide](https://www.pyvar.com/guide-pyvar-client.html), the [Jupyter guide](https://www.pyvar.com/guide-pyvar-jupyter.html) and the [Claude plugins guide](https://www.pyvar.com/guide-claude-plugins.html).
