# D9: what the limits cost, measured under the API task's own limits

**Measured on 2026-12-06.** The owner's instruction (the D9 answers of the same day): measure the peak memory of three concurrent requests at the caps under 0.5 vCPU and 1 GiB; if the total passes about 700 MB, either lower the caps or add a limit on concurrent heavy computations, whichever is the smaller change, and say which. This is that measurement. Nothing was sent to prod or dev: everything ran in a sandbox against the application's own code.

## Result in four lines

- Before any limit, one request (`n_paths=10,000,000`) took a worker to 1,018 MB of 1,024 MB and the kernel killed it.
- With the limits alone, two heavy calls running at the same moment in the task's two workers reached **756 MB** (3 AT ONCE mixed: asian 10M + lookback 10M + portfolio MC 1M), over the 700 MB line, although no call was killed.
- The limits could not simply be lowered: Asian and lookback options already sit at 10,000,000 cells because that is their own default size (100 steps by 100,000 simulations), and lowering it would refuse the default request or change the defaults, which changes `portal/functions.json` and the portal assistant's answer bank (a paid rebuild).
- So **the smaller change was a limit on concurrent heavy computations**: a `flock` that makes the task's two workers take turns on the 18 heavy engine calls (`api/heavy.py`, about 100 lines, half of them explanation). With it the worst case is **617 MB** (6 AT ONCE: 2 asian, 2 lookback, 2 lmm at their caps), every answer was 200, and no worker was killed.

## Method

- **What ran.** The real application (`scripts/stress/capped_app.py`: `main:app` with only the usage-row write replaced by a no-op, as `scripts/trial_weight_bench.py` does), started with the Dockerfile's flags (`uvicorn --workers 2 --loop uvloop --http httptools --no-access-log`, `MALLOC_ARENA_MAX=2`). The routes, the limits and the middleware are the production ones; there is no database and no AWS.
- **The limits.** A Linux cgroup (v1) with a memory limit of 1 GiB and no swap, and a CPU quota of 50 ms in every 100 ms: the API task's 1024 MiB and 0.5 vCPU (`pyvar-cdk/config.py`). Both workers run inside it.
- **Each scenario** starts a fresh server, warms every route it uses four times (so both workers have compiled the kernels), resets the peak counter, sends its requests at the same moment with a fresh account for each, and records the answers, the wall time, and the cgroup's peak anonymous memory (`total_rss`, sampled every 30 ms). **Idle** (the two warmed workers, nothing running) is 449 MB: about 225 MB a worker. "Over idle" below is the peak minus that.
- **Not Fargate.** The kernel, the CPU and the allocator differ in detail, a 0.5 vCPU quota is not a 0.5 vCPU core, and run-to-run variation is about 40 MB. The numbers are good for comparing a limit with a limit and for the margin to 1,024 MB; they are not a prediction to the megabyte.
- **Repeat it:** `python scripts/stress/cgroup_measure.py --set concurrent` (as root, on Linux with cgroup v1 and `redis-server`). The counts "at the cap" are computed from the limits, and `tests/test_cgroup_measure.py` fails when one of them is not exactly at a limit.

## 1. Before any limit

| Scenario | Wall s | Peak RSS MB | Over idle MB | Answers |
| --- | --- | --- | --- | --- |
| BEFORE caps: PFE n_paths=10,000,000, one request | 1.7 | 1018 | +569 | status 0 |
| BEFORE caps: 3 x PFE n_paths=1,000,000 at once | 2.6 | 332 | -117 | all 200 |

The first row is the finding: the worker was killed (the client sees a dropped connection) at 1,018 MB of the 1,024 MB the task has.

## 2. The first proposed values, three at once

The starting values in `docs/stress/d9-uncapped-counts.md` came from timing the engine functions alone. Three at once at those values:

| Scenario | Wall s | Peak RSS MB | Over idle MB | Answers |
| --- | --- | --- | --- | --- |
| AFTER caps: 3 x Asian, 100,000 sims x 100 steps (pro, at the product cap) | 2.0 | 706 | +257 | all 200 |
| AFTER caps: 3 x Asian, 10,000 sims x 1,000 steps (free, at the product cap) | 1.9 | 728 | +279 | all 200 |
| AFTER caps: 3 x American LSM, 100,000 x 100 (pro, at the product cap) | 7.4 | 786 | +337 | all 200 |
| AFTER caps: 3 x portfolio Monte Carlo, 10,000 sims x horizon 250 (free) | 1.8 | 855 | +406 | all 200 |
| AFTER caps: 3 x PFE n_paths=1,000,000 (free) | 3.1 | 644 | +195 | all 200 |
| AFTER caps: 3 x LDA n_years=1,000,000 (free) | 2.2 | 560 | +111 | all 200 |
| AFTER caps: 3 x macro n_scenarios=1,000,000 (free) | 10.6 | 749 | +300 | status 0,200,0 |

Two corrections follow. **The macro scenario generator** returns every scenario in its response (about 61 bytes each), so 1,000,000 scenarios is a 61 MB response, and two of the three concurrent requests lost their worker; an engine-only measurement could not see that. **The portfolio Monte Carlo** needed 855 MB for three at 2,500,000 cells. The compound loss distribution has the macro generator's problem (about 18 bytes a year in its response).

## 3. One call at a time on a fresh server, at several sizes

Used to choose the limits. "Over idle" is the net memory of the call:

| Scenario | Wall s | Peak RSS MB | Over idle MB | Answers |
| --- | --- | --- | --- | --- |
| macro n_scenarios=100,000 | 0.8 | 485 | +36 | all 200 |
| macro n_scenarios=250,000 | 1.8 | 522 | +73 | all 200 |
| macro n_scenarios=500,000 | 2.4 | 584 | +135 | all 200 |
| mcport 10,000 sims x 100 horizon (1M cells) | 0.3 | 527 | +78 | all 200 |
| mcport 10,000 sims x 250 horizon (2.5M cells) | 0.5 | 676 | +227 | all 200 |
| mcport 100,000 sims x 10 horizon (1M cells) | 0.2 | 551 | +102 | all 200 |
| mcport 100,000 sims x 25 horizon (2.5M cells) | 0.6 | 666 | +217 | all 200 |
| asian 100,000 x 50 (5M cells) | 0.4 | 537 | +88 | all 200 |
| asian 100,000 x 100 (10M cells) | 0.7 | 549 | +100 | all 200 |
| lsm 100,000 x 50 (5M cells) | 1.2 | 547 | +98 | all 200 |
| lsm 100,000 x 100 (10M cells) | 2.1 | 624 | +175 | all 200 |
| hull_white 50,000 x 200 (10M cells) | 0.5 | 590 | +141 | all 200 |
| rbergomi 10,000 x 1,000 (10M cells) | 8.2 | 643 | +194 | all 200 |
| pfe n_paths=500,000 | 0.5 | 507 | +58 | all 200 |
| pfe n_paths=1,000,000 | 1.1 | 553 | +104 | all 200 |
| lda n_years=500,000 | 0.4 | 506 | +57 | all 200 |
| lda n_years=1,000,000 | 0.9 | 557 | +108 | all 200 |
| compound n_years=1,000,000 | 0.9 | 552 | +103 | all 200 |
| resampled 50 resamples x 100,000 obs | 6.4 | 474 | +25 | all 200 |
| binomial n_steps=10,000 | 0.2 | 460 | +11 | all 200 |

Time matters as well as memory: at 0.5 vCPU a call holds its worker for its whole run, and the container's health check allows three failures of 30 s. The rough-volatility call at 10,000,000 cells held its worker for 8.2 s, and 50 resamples of 100,000 observations for 6.4 s; both limits were lowered on that ground.

## 4. The limits in force (`schemas/limits.py`): one call at its limit, alone

| Scenario | Wall s | Peak RSS MB | Over idle MB | Answers |
| --- | --- | --- | --- | --- |
| NEW CAP asian 100,000 x 100 (10M cells, pro) | 0.8 | 554 | +105 | all 200 |
| NEW CAP lookback 100,000 x 100 (10M cells, pro) | 0.9 | 594 | +145 | all 200 |
| NEW CAP lsm 100,000 x 50 (5M cells, pro) | 1.3 | 547 | +98 | all 200 |
| NEW CAP bermudan 100,000 x 50 (5M cells, pro) | 0.7 | 546 | +97 | all 200 |
| NEW CAP hull_white 50,000 x 100 (5M cells, pro) | 0.5 | 524 | +75 | all 200 |
| NEW CAP cir 50,000 x 100 (5M cells, pro) | 0.5 | 462 | +13 | all 200 |
| NEW CAP vasicek 50,000 x 100 (5M cells, pro) | 0.7 | 534 | +85 | all 200 |
| NEW CAP lmm 20,000 x 250 (5M cells, pro) | 2.6 | 701 | +252 | all 200 |
| NEW CAP rbergomi 10,000 x 250 (2.5M cells, free) | 1.0 | 518 | +69 | all 200 |
| NEW CAP mcport 100,000 sims x horizon 10 (1M cells, pro) | 0.7 | 543 | +94 | all 200 |
| NEW CAP mcport 10,000 sims x horizon 100 (1M cells, free) | 0.6 | 537 | +88 | all 200 |
| NEW CAP macro n_scenarios=100,000 | 0.7 | 486 | +37 | all 200 |
| NEW CAP compound n_years=100,000 | 0.1 | 469 | +20 | all 200 |
| NEW CAP resampled 50 resamples x 50,000 obs (2.5M cells) | 2.6 | 467 | +18 | all 200 |
| NEW CAP trinomial n_steps=10,000 | 0.1 | 461 | +12 | all 200 |
| NEW CAP hmm n_iter=1,000 (2,000 returns) | 0.1 | 461 | +12 | all 200 |
| NEW CAP lmm 20,000 x 100 (2M cells, pro), one request | 1.5 | 579 | +130 | all 200 |
| NEW CAP lookback 100,000 x 100 (10M cells, pro), one request | 1.3 | 608 | +159 | all 200 |

## 5. Three and six at once at those limits, without a lock

| Scenario | Wall s | Peak RSS MB | Over idle MB | Answers |
| --- | --- | --- | --- | --- |
| 3 AT ONCE asian 10M cells (pro) | 2.3 | 689 | +240 | all 200 |
| 3 AT ONCE lsm 5M cells (pro) | 3.5 | 633 | +184 | all 200 |
| 3 AT ONCE rbergomi 2.5M cells (free) | 2.0 | 518 | +69 | all 200 |
| 3 AT ONCE portfolio MC 1M cells (pro) | 1.8 | 593 | +144 | all 200 |
| 3 AT ONCE PFE n_paths=1,000,000 | 3.2 | 644 | +195 | all 200 |
| 3 AT ONCE LDA n_years=1,000,000 | 2.8 | 549 | +100 | all 200 |
| 3 AT ONCE macro n_scenarios=100,000 | 2.2 | 501 | +52 | all 200 |
| 3 AT ONCE compound n_years=100,000 | 0.3 | 476 | +27 | all 200 |
| 3 AT ONCE mixed: asian 10M + lsm 5M + portfolio MC 1M | 2.3 | 692 | +243 | all 200 |
| 3 AT ONCE mixed: rbergomi 2.5M + resampled 2.5M + macro 100k | 4.4 | 545 | +96 | all 200 |
| 6 AT ONCE: 2 asian, 2 lsm, 2 portfolio MC at their caps | 4.4 | 681 | +232 | all 200 |
| 3 AT ONCE lookback 10M cells (pro) | 2.7 | 689 | +240 | all 200 |
| 3 AT ONCE lmm 2M cells (pro) | 3.1 | 684 | +235 | all 200 |
| 3 AT ONCE mixed: asian 10M + lookback 10M + lmm 2M | 2.4 | 679 | +230 | all 200 |
| 3 AT ONCE mixed: asian 10M + lookback 10M + portfolio MC 1M | 2.2 | 756 | +307 | all 200 |
| 6 AT ONCE: 2 asian, 2 lookback, 2 lmm at their caps | 4.7 | 710 | +261 | all 200 |

Worst case **756 MB**, with at most two calls overlapping because there are two workers. Every answer was 200 and nothing was killed, but the total passes 700 MB.

## 6. With the lock (`api/heavy.py`)

A `flock` on one file in the container's `/tmp`, held while a heavy engine function runs, so the second worker waits for the first. It covers the 18 models flagged `heavy` in `schemas/limits.py`: the nine Monte Carlo derivatives, the portfolio Monte Carlo, the resampled frontier, potential future exposure, the five operational-risk simulations and the macro generator. The wait is a blocking `flock`: the engine call is synchronous and already holds the worker's event loop, so waiting takes nothing from it that the call would not. The kernel releases the lock when a worker dies. A lock file that cannot be opened lets the call run without the lock, as before.

| Scenario | Wall s | Peak RSS MB | Over idle MB | Answers |
| --- | --- | --- | --- | --- |
| idle (two warmed workers) | 0.0 | 449 | +0 | - |
| 3 AT ONCE asian 10M cells (pro) | 2.3 | 612 | +163 | all 200 |
| 3 AT ONCE lookback 10M cells (pro) | 2.3 | 613 | +164 | all 200 |
| 3 AT ONCE lsm 5M cells (pro) | 3.2 | 550 | +101 | all 200 |
| 3 AT ONCE lmm 2M cells (pro) | 3.0 | 582 | +133 | all 200 |
| 3 AT ONCE rbergomi 2.5M cells (free) | 3.5 | 518 | +69 | all 200 |
| 3 AT ONCE portfolio MC 1M cells (pro) | 1.1 | 551 | +102 | all 200 |
| 3 AT ONCE PFE n_paths=1,000,000 | 2.9 | 553 | +104 | all 200 |
| 3 AT ONCE LDA n_years=1,000,000 | 3.7 | 559 | +110 | all 200 |
| 3 AT ONCE macro n_scenarios=100,000 | 1.8 | 501 | +52 | all 200 |
| 3 AT ONCE mixed: asian 10M + lookback 10M + portfolio MC 1M | 1.8 | 597 | +148 | all 200 |
| 3 AT ONCE mixed: asian 10M + lsm 5M + portfolio MC 1M | 2.0 | 609 | +160 | all 200 |
| 3 AT ONCE mixed: rbergomi 2.5M + resampled 2.5M + macro 100k | 4.0 | 521 | +72 | all 200 |
| 6 AT ONCE: 2 asian, 2 lookback, 2 lmm at their caps | 4.6 | 617 | +168 | all 200 |
| 6 AT ONCE: 2 asian, 2 lsm, 2 portfolio MC at their caps | 4.0 | 601 | +152 | all 200 |

Worst case **617 MB**: 139 MB below the worst case without the lock and 407 MB under the task's limit. The cost is waiting: a heavy call at its limit waits for the other worker's heavy call, a few seconds at most at 0.5 vCPU (the three-at-once runs above take 1.1 to 4.6 s end to end).

## What a caller sees

| Change | Who | Detail |
| --- | --- | --- |
| A count above its limit is a 422 | anyone | The message names the count, its value and the limit; it comes before the tier check and before any engine code runs |
| Portfolio Monte Carlo: simulations times horizon at most 1,000,000 | pro and enterprise | Pro's 100,000 simulations need a horizon of 10 or less; enterprise's 500,000 need 2 or less. The free default (10,000 by 10) is far inside. The reason is memory per cell (about 90 bytes) |
| Asian and lookback: simulations times steps at most 10,000,000 | pro and enterprise | Exactly the default size (100 steps by 100,000 simulations); the free tier's 10,000 simulations allow 1,000 steps |
| Other Monte Carlo derivatives: at most 5,000,000 (LIBOR market model 2,000,000, rough volatility 2,500,000) | pro and enterprise | Every default fits |
| Macro generator at most 100,000 scenarios; compound loss distribution at most 100,000 years | anyone | Their responses list every item (61 and 18 bytes each). The other operational-risk simulations keep 1,000,000 years: their answers are a few numbers |
| Heavy calls take turns inside one API task | anyone | A heavy call may wait for another, a few seconds at most |

## Not measured

- The real service: Fargate's CPU (a 0.5 vCPU core, not a 50% quota), ECS's own accounting, and the load balancer and CloudFront in front of it (a call that outlives CloudFront's origin timeout answers 504 while the task keeps computing).
- The first call of each function on a fresh task, which compiles its kernels (seconds at 0.5 vCPU; not a memory question).
- Array lengths and matrix sizes (`n_states`, a returns series of a million points): the grid-size counts are limited to 1,000 and the routes have no request-size limit of their own; those were read, not measured.
- Steady-state retention: each scenario starts a fresh server, so how a worker's memory grows over days is not in these numbers (the Dockerfile's `MALLOC_ARENA_MAX=2` is for that).
