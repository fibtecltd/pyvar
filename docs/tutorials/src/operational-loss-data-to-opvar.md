---
title: From loss data to operational VaR: frequency, severity and the 99.9% tail
domain: operational
level: intermediate
minutes: 20
calls: 5
short: Loss data to operational VaR
summary: Fit a frequency and a severity distribution to ten years of operational loss events, simulate the annual loss distribution and read off the 99.9% operational VaR, and see how noisy that tail is.
---

# From loss data to operational VaR: frequency, severity and the 99.9% tail

Operational losses (fraud, system failures, process errors, legal costs) are rare and uneven: a bank has many small events and a few very large ones. The **loss distribution approach (LDA)** models them in two parts, because the two parts behave differently:

- **Frequency:** how many loss events happen in a year.
- **Severity:** how big each one is.

Simulating many years from the two gives an annual loss distribution, and the capital is built on its 99.9% quantile, the operational VaR: the loss a bank should expect to exceed once in a thousand years.

**You will build** that calculation from raw loss data, with five pyvar functions, and then look at how reliable the 99.9% number is. The Python code makes [[CALLS]] API calls; a free key allows {{ FREE_DAILY }} a day.

**You need** a free pyvar API key ([how to get one](https://www.pyvar.com/guide-rest-api.html)), Python 3.11 or later, and:

```bash
pip install pyvar-client numpy
export PYVAR_API_KEY=pyvar_...
```

The loss data is synthetic. The outputs on this page were produced by running exactly these blocks (numpy {{ NUMPY }}).

## 1. The loss data

Ten years of history: the number of loss events in each year, and the amount of each individual loss.

```python run
import numpy as np
from pyvar_client import Client

rng = np.random.default_rng(3)
annual_counts = rng.poisson(24, 10).tolist()
n_events = sum(annual_counts)
loss_amounts = np.exp(rng.normal(10.5, 1.4, n_events)).round(0).tolist()

print("Events per year:", annual_counts)
print(f"{n_events} events, total {sum(loss_amounts):,.0f}")
print(f"Median loss {np.median(loss_amounts):,.0f}, mean {np.mean(loss_amounts):,.0f}, largest {max(loss_amounts):,.0f}")
print(f"The largest loss is {max(loss_amounts) / sum(loss_amounts):.1%} of all losses in ten years")
```

The mean loss is well above the median, and one event is a visible share of the whole decade: that is what a heavy-tailed severity looks like, and why the average year tells you little about the bad one.

## 2. Frequency

Event counts are usually modelled as Poisson, where the mean equals the variance. `frequency_distribution_fitting` fits the rate and reports the dispersion, the variance divided by the mean (the variance of the ten counts, not the sample estimate of it), so you can see whether Poisson is plausible.

```python run
client = Client()  # reads PYVAR_API_KEY
op = client.operational_risk

frequency = op.frequency_distribution_fitting(annual_event_counts=annual_counts)
print(f"Fitted rate: {frequency['lambda']:.1f} events a year")
print(f"Dispersion (variance / mean): {frequency['dispersion']:.2f}")
```

```python check
assert abs(frequency["lambda"] - np.mean(annual_counts)) < 1e-6
assert abs(frequency["dispersion"] - np.var(annual_counts) / np.mean(annual_counts)) < 0.01   # population variance
assert 0.5 < frequency["dispersion"] < 1.5
```

The rate is {{ frequency["lambda"] | .1f }} events a year, the mean of the ten counts. The dispersion is {{ frequency["dispersion"] | .2f }}: close to 1, so a Poisson model is reasonable. A dispersion well above 1 would mean the years are more variable than Poisson allows, and a negative-binomial frequency would fit better.

## 3. Severity

`severity_distribution_fitting` fits a distribution to the individual amounts; lognormal is the usual starting point, and `gamma`, `weibull` and `gpd` (a generalised Pareto, for the tail) are the alternatives.

```python run
severity = op.severity_distribution_fitting(loss_amounts=loss_amounts, distribution="lognormal")
print(f"Lognormal: mu {severity['mu']:.3f}, sigma {severity['sigma']:.3f}, mean severity {severity['mean_severity']:,.0f}")
print(f"Data:      mean of log losses {np.mean(np.log(loss_amounts)):.3f}, std {np.std(np.log(loss_amounts), ddof=0):.3f}")
```

```python check
assert abs(severity["mu"] - np.mean(np.log(loss_amounts))) < 1e-3
assert abs(severity["sigma"] - np.std(np.log(loss_amounts), ddof=0)) < 1e-3
```

The fitted log-mean {{ severity["mu"] | .3f }} and log-standard-deviation {{ severity["sigma"] | .3f }} are the mean and standard deviation of the log of the loss amounts, as the second line shows. The mean severity of {{ severity["mean_severity"] | ,.0f }} is larger than the sample mean of {{ np.mean(loss_amounts) | ,.0f }} because a lognormal's mean is `exp(mu + sigma^2 / 2)`, which depends heavily on sigma.

## 4. The capital figure

`loss_distribution_approach_lda` does the whole chain: it fits both distributions, simulates years, and returns the expected loss, the 99.9% operational VaR and the capital.

```python run
lda = client.operational_risk.loss_distribution_approach_lda(
    annual_event_counts=annual_counts, loss_amounts=loss_amounts,
    confidence_level=0.999, n_years=100_000, seed=1,
)
print(f"Expected annual loss:      {lda['expected_loss']:>14,.0f}")
print(f"OpVaR at 99.9%:            {lda['opvar']:>14,.0f}")
print(f"Capital (OpVaR - expected): {lda['capital']:>13,.0f}")
```

```python check
assert abs(lda["capital"] - (lda["opvar"] - lda["expected_loss"])) < 1.0
assert lda["opvar"] > 3 * lda["expected_loss"]
```

The expected loss is {{ lda["expected_loss"] | ,.0f }} a year; the 99.9% OpVaR is {{ lda["opvar"] | ,.0f }}, {{ lda["opvar"] / lda["expected_loss"] | .1f }} times as large. Capital is the OpVaR less the expected loss, {{ lda["capital"] | ,.0f }}, on the usual convention that the expected loss is covered by pricing and provisions and capital is for the unexpected part.

## 5. How reliable is a 99.9% number?

The LDA simulated 100,000 years. You can do the same simulation yourself with `compound_loss_distribution` and then take the quantile with `operational_var_opvar`. Do it with only 5,000 years, a size that runs quickly.

```python run
compound = op.compound_loss_distribution(
    frequency_lambda=frequency["lambda"], severity_mu=severity["mu"], severity_sigma=severity["sigma"],
    n_years=5_000, seed=1,
)
small = op.operational_var_opvar(annual_losses=compound["annual_losses"], confidence_level=0.999)
print(f"5,000 simulated years:    OpVaR {small['opvar']:>14,.0f}")
print(f"100,000 simulated years:  OpVaR {lda['opvar']:>14,.0f}")
print(f"Years beyond the 99.9% quantile in a 5,000-year sample: {5000 * 0.001:.0f}")
```

A 99.9% quantile from 5,000 years rests on five years. How far it moves from sample to sample is worked out below without the API: the same fitted distributions, simulated in numpy, twenty independent times.

```python run
def quantile_999(seed, years):
    gen = np.random.default_rng(seed)
    counts = gen.poisson(frequency["lambda"], years)
    totals = np.array([np.exp(gen.normal(severity["mu"], severity["sigma"], c)).sum() for c in counts])
    return float(np.quantile(totals, 0.999))

small_runs = [quantile_999(s, 5_000) for s in range(20)]
large_runs = [quantile_999(100 + s, 100_000) for s in range(4)]
print(f"20 runs of 5,000 years:   {min(small_runs):>12,.0f} to {max(small_runs):>12,.0f}")
print(f"4 runs of 100,000 years:  {min(large_runs):>12,.0f} to {max(large_runs):>12,.0f}")
```

```python check
spread_small = (max(small_runs) - min(small_runs)) / np.mean(small_runs)
spread_large = (max(large_runs) - min(large_runs)) / np.mean(large_runs)
assert spread_small > 2 * spread_large, "the small simulations should be much noisier than the large ones"
assert abs(np.mean(large_runs) - lda["opvar"]) / lda["opvar"] < 0.15, "the local simulation should agree with the API's LDA"
```

Twenty 5,000-year runs of the same model give a 99.9% OpVaR anywhere from {{ min(small_runs) | ,.0f }} to {{ max(small_runs) | ,.0f }}, a spread of {{ spread_small * 100 | .0f }}% of the mean. The 100,000-year runs range over {{ spread_large * 100 | .0f }}%, and their average, {{ np.mean(large_runs) | ,.0f }}, agrees with the API's LDA figure of {{ lda["opvar"] | ,.0f }}. Number of simulated years is a modelling choice with a visible cost: use enough that the tail is stable, and fix the seed so the number can be reproduced.

## The same call from REST, a notebook and Claude Code

Here is the frequency fit from section 2 through the three other surfaces.

```python run
frequency_params = {"annual_event_counts": annual_counts}
```

```surfaces
{
  "domain": "operational",
  "function": "frequency_distribution_fitting",
  "params": "frequency_params",
  "result": "frequency",
  "prompt": "Using pyvar, fit a Poisson frequency distribution to these annual operational loss event counts and tell me whether Poisson is plausible."
}
```

## What to check before you rely on it

- **Ten years is thin.** A 99.9% quantile extrapolates far beyond the data. Basel's AMA expects external loss data and scenario analysis alongside internal data: see `external_loss_data_integration`, `scenario_analysis_oprisk` and `scenario_severity_estimation`.
- **One severity family for everything.** Real loss data has a body and a tail that behave differently. Fit the tail on its own (`severity_distribution_fitting` with `gpd` on the losses above a threshold) and compare.
- **Independence.** The LDA treats frequency and severity as independent and each event as independent of the others. Across business lines, correlation matters: `diversification_benefit_oprisk` shows how much a correlation assumption is worth.
- **Regulatory status.** Basel III replaced the advanced measurement approaches with the standardised measurement approach for regulatory capital. The LDA is still widely used for internal capital assessment and stress testing. See [KRIs and SMA capital](operational-kri-and-sma.md).
- **Not advice.** The loss data is synthetic.

## Where to go next

- Regulatory capital and early-warning indicators: [KRIs and SMA capital](operational-kri-and-sma.md).
- The 44 operational-risk functions are on the [operational risk page](https://www.pyvar.com/domain-operational-risk.html).
- Run the same functions from your own tools: the [REST guide](https://www.pyvar.com/guide-rest-api.html), the [client guide](https://www.pyvar.com/guide-pyvar-client.html), the [Jupyter guide](https://www.pyvar.com/guide-pyvar-jupyter.html) and the [Claude plugins guide](https://www.pyvar.com/guide-claude-plugins.html).
