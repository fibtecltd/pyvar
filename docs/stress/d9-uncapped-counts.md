# D9: counts with no upper bound. The evidence (2026-12-06)

The owner asked for more evidence before deciding whether to cap them. **Nothing was sent to any service**: the code was read and the engine functions were timed in a sandbox (`scripts/stress/count_cost.py`).

## Decision of 2026-12-06

The owner chose **option B** (cap everything now, one reviewed pull request before 11 January) and **batch 1 of the invitations waits until the caps are deployed**. The caps are in `schemas/limits.py` and were measured under the production task's own limits (1 GiB, 0.5 vCPU, two workers) with three concurrent requests: `docs/stress/d9-caps-measurement.md`. That measurement **changed the starting values proposed at the end of this document**: the macro scenario generator and the compound loss distribution return their whole simulation in the response (61 and 18 bytes per item), the portfolio Monte Carlo costs about 90 bytes a cell, and a rough-volatility call at 10 million cells holds a worker for 8 seconds. The values in force are the ones in the measurement document, not the ones below.

## In one paragraph

`n_simulations` is capped by tier in 20 routes. **Thirty-four counts in 32 other request models have no upper bound** (11 derivatives `n_steps`, 6 `n_years`, `n_paths`, `n_scenarios`, `n_resamples` and `n_obs`, 2 `horizon`, and 11 grid sizes), and no route compares them with anything. The routes are `async def` and call the engine inline, so one such request from a free account holds the API task's event loop for as long as it computes, and above about 1 GiB the kernel kills the task (the API task is 0.5 vCPU, 1024 MiB). In the sandbox, a **single call** with `n_paths=10,000,000` needed 1.07 GB; `horizon=1,000` of the portfolio Monte Carlo at the free tier's 10,000 simulations needed 1.1 GB; `n_steps=10,000` of an Asian option at the free tier's 10,000 simulations needed 1.7 GB.

## What the code does today

| Count | Request models | Schema bound | Route check |
| --- | --- | --- | --- |
| `n_simulations` | 21 (20 through `user.max_simulations`; VaR through the queue, schema 1,000 to 500,000) | none (VaR: `le=500000`) | tier cap: free 10,000, pro 100,000, enterprise and internal 500,000 |
| `n_steps` | 11, all derivatives (Asian, lookback, Bermudan, American LSM, binomial, trinomial, CIR, Hull-White, LMM, rBergomi, Vasicek) | none | none |
| `n_years` | 6 (LDA, compound, AMA, Monte Carlo OpRisk capital, scenario analysis; ALM balance-sheet projection) | none | none |
| `n_paths` | 1 (potential future exposure) | none | none |
| `n_scenarios` | 1 (macro scenario generator) | none | none |
| `n_resamples`, `n_obs` | 1 (resampled efficient frontier) | none | none |
| `horizon` | 2 (portfolio Monte Carlo, GARCH forecast) | none | none |
| grid sizes `n_buckets`, `n_periods`, `n_states`, `n_clusters`, `n_components`, `n_assets`, `n_expiry`, `n_strike`, `n_iter` | 11 | none | none |

How it was found: `python scripts/stress/count_scan.py --unbounded-only` reads every request model's integer fields whose name looks like a work count (`ge`, `le`, `gt`, `lt` from the Pydantic metadata) and searches the routes for `body.<field> > user.max_simulations`. The fields counted above have neither (`periods_per_year` and similar scale factors are left out). `MemoryError` is not in the routes' `_INPUT_ERRORS`, so a Python `MemoryError` would be a 500; on Fargate the kernel kills the process first.

## What one call costs

Measured on a 4-core, 16 GB sandbox, engine only, after a warm-up; the free tier's 10,000 simulations where a simulation count applies. The API task has 0.5 vCPU and 1,024 MiB: **a parallel kernel is slower there and anything above 1,024 MiB is killed**. "-" = the next step failed (memory) or timed out at 60 s.

| Function (count) | Value | Seconds | Peak memory |
| --- | --- | --- | --- |
| PFE (`n_paths`; default 20,000) | 100,000 / 1,000,000 / 10,000,000 / 100,000,000 | 0.04 / 0.35 / 4.3 / 48 | 160 / 245 / **1,069** / 9,309 MB |
| LDA (`n_years`; default 100,000) | 1,000,000 / 10,000,000 / 100,000,000 | 0.31 / 2.9 / - | 299 / **1,233** MB / failed |
| compound loss (`n_years`) | 1,000,000 / 10,000,000 | 0.29 / 3.0 | 295 / **1,188** MB |
| macro scenarios (`n_scenarios`; default 10,000) | 1,000,000 / 10,000,000 | 0.69 / 7.6 | 270 / **2,405** MB |
| resampled frontier (`n_obs`, 50 resamples) | 10,000 / 100,000 / 1,000,000 | 0.17 / 0.5 / 5.0 | 134 / 147 / 257 MB |
| resampled frontier (`n_resamples`, 250 obs) | 1,000 / 10,000 / 100,000 | 1.8 / 19.7 / over 60 | 133 / 134 MB |
| Asian (`n_steps`, 10k sims) | 1,000 / 10,000 / 100,000 | 0.2 / 1.9 / - | 349 / **1,722** MB / failed (7.45 GiB) |
| American LSM (`n_steps`, 10k sims) | 1,000 / 10,000 | 0.75 / 9.4 | 350 / **1,724** MB |
| Hull-White (`n_steps`, 10k sims) | 1,000 / 10,000 | 0.17 / 1.7 | 349 / **1,722** MB |
| rBergomi (`n_steps`, 10k sims) | 100 / 1,000 / 10,000 | 0.04 / 1.0 / over 60 | 221 / 427 MB |
| binomial tree (`n_steps`) | 10,000 / 100,000 / 1,000,000 | 0.12 / 26 / over 60 | about 196 MB |
| portfolio Monte Carlo (`horizon`, 10k sims) | 1,000 / 10,000 / 100,000 | 0.87 / 8.7 / - | **1,112** / 9,351 MB / failed (29.8 GiB) |

Bold = above the API task's 1,024 MiB. Memory in the derivatives grows with simulations times steps (about 16 to 22 bytes a cell), in the portfolio Monte Carlo with simulations times horizon (about 95 bytes a cell, four assets).

## Why it matters

- **Who can send it.** Any verified free account (a free API key or a session): the free tier's rate limit is 20 requests a minute and the edge's per-address block is 100 requests per 300 s, which does not look at what a request asks for. The no-sign-up trial lane runs only its 30 whitelisted functions with a one-second deadline and cannot reach these.
- **What it does.** One request ties up one task's event loop (the `/health` checks of that task wait too; the container check allows three failures of 30 s) and, above about 1 GiB, kills the task: every request in flight on it fails. The service has 2 to 10 tasks. A script with a free key and a loop is an outage, by accident (a mistyped `n_paths`) or on purpose. This is my reading of the code and of the measurements; **it was not tried on the service**.
- **Today.** Nobody but you has an account, so the exposure is zero until the invitations (11 to 13 January) put the keys in other hands.

## Not known

The same figures on 0.5 vCPU; how the 30 s origin timeout of CloudFront or the ALB's 60 s idle timeout answer a call that is still computing (the user sees a 504, the task keeps computing); array-length and matrix-size inputs (`n_states`, `n_clusters`, a returns series of a million points), which were read but **not measured**; the other three operational-risk functions (they use the same simulation as LDA and compound).

## Options

| | What | Cost | Risk left |
| --- | --- | --- | --- |
| A | Nothing before the invitations | none | one verified account can take a task down |
| **B (recommended)** | One reviewed change before the first batch: a schema `le` on each count, a product rule where memory is the product, and a test that fails on any new count-like integer without one | one small PR, measured values below, a pipeline run | a legitimate caller above a cap gets a 422 that names the cap |
| C | B for the measured offenders only (`n_paths`, `n_years`, `n_scenarios`, `n_steps` with simulations, `horizon`) | smaller PR | the grid sizes and array lengths stay open |

**Starting values from the table** (about 0.5 s and under 400 MB here; to be confirmed at the Fargate size by running `scripts/stress/count_cost.py` in a one-off task after the change): `n_paths` and `n_years` 1,000,000; `n_scenarios` 1,000,000; `n_resamples` 1,000, `n_obs` 100,000; binomial and trinomial `n_steps` 10,000; **simulations times steps at most 10,000,000** for the Monte Carlo derivatives (every default fits: Asian 100 x 100,000 is exactly 10,000,000); portfolio Monte Carlo **simulations times horizon at most 2,500,000** and `horizon` at most 252.

## What the stress test does about it

Session 2's probe (d) runs the PFE route with `n_paths` of 100,000, 1,000,000, 5,000,000 and 10,000,000, one at a time, on a shadow API process inside a generator task of its own, each only if the one before answered in under 10 s and `/health` stayed green. If the task dies at 10,000,000 that is the finding (it is the shadow that dies, not the service). The result goes into the results file as `heavy_cap_confirmed_missing`. Re-measure after any cap with `python scripts/stress/count_cost.py`.
