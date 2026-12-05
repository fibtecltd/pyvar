# The pre-invitation stress test: how to run it

**Status (2026-12-05).** The scripts (`scripts/stress/`) and the prompts are written and tested against a fake transport only (`tests/test_stress_scripts.py`, `tests/test_stress_prompts.py`). **Nothing has been run against any service.** The owner decided on 2026-12-05 to test **prod only**, with dev used for one script smoke. The plan is `PLAN.md` (read its box first); the rules every session follows are `docs/stress/protocol.txt`; the agent is started with `docs/stress/driver.txt`.

## Before the first run

1. **Merge the pull request that adds `scripts/stress/` and let the pipeline deploy it.** The scripts run inside the API image (`COPY . .`), which is rebuilt only when a pipeline path changes; that PR carries a `CHANGELOG.md` line for that reason. Approve Prod. Without it session 0 stops ("the generator is not deployed yet").
2. **Know the commit** that is deployed to prod and holds `scripts/stress/` (the driver's `MASTER_COMMIT`).
3. **Have ready:** the `external_id` of your own verified free prod account (the key path of session 1 and the clean-up of session 11; never printed), a budget for the run, and, for the drills and the alarm test, a word to the readers of the alarm mailbox.
4. Remember what a run leaves behind: `var_jobs` rows (kept six years), SES-simulator sign-up rows, trial and assistant counters. Session 11 erases what can be erased and counts the rest.

## How to start a run

Give the AWS agent `docs/stress/driver.txt` and one message, for example:

```
RUN_ID=st-20261207  SESSIONS=00b,00,01  APPROVED=none  BUDGET=10
MASTER_COMMIT=<short commit>  ACCOUNT_ID_PROD=<your free prod account's external_id>
```

The agent reads the prompts **from master only**, opens a results pull request first (`docs/stress/results/<RUN_ID>.md`, branch `docs/stress-results-<RUN_ID>`), runs the sessions in order, appends each report to that file and pushes, and stops at the first STOP or at any FAIL on a check marked `[GATE]`. Merging the results PR is yours; it is docs-only and starts no pipeline run. Add `ANNOUNCED=yes` for session 08 (the readers of the alarm mailbox were told).

## The sequence

| Session | Prompt | What it does | Needs | Approval codes | Cap | Writes in prod | `[GATE]` checks |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0b | `prompt-00b-script-smoke-dev.txt` | proves the scripts on **dev**: idle run, quota lines, a golden pass of 20 cases, a shadow API run, the read-only probe, the analysis | dev running an image of master with the scripts | none | US$1 | nothing in prod | 1 to 6 |
| 0 | `prompt-00-inventory.txt` | read-only inventory of prod: services, quotas, alarms and their subscribers, SES, WAF rules, the validation suite on the image, the state to restore | `smoke.ok` | none | US$1 | nothing | 1 to 5, 7, 8 |
| 1 | `prompt-01-baseline.txt` | idle baseline: static, auth, cheap, heavy, VaR submit and end to end, cold and warm jobs, the trial lane, the key path | `env.json`, `preflight.ok` | none (the warm run under `ORIGIN-LOAD`) | US$2 | up to 13 jobs, trial counters, one key (revoked) | 1, 10 |
| 2 | `prompt-02-ramp-steady.txt` | about 1.3 rps through the edge from up to 6 tasks; the edge's per-address block; shadow ramp, steady and knee; the uncapped-count probe | `env.json`, `baseline-prod.json` | `ORIGIN-LOAD` for the shadow steps | US$4 | up to 8 jobs | 1 |
| 3 | `prompt-03-spike-cold-start.txt` | a spike, a fresh task's first calls, the first job after idle | `env.json`, `capacity.json` | `ORIGIN-LOAD` for the shadow spike | US$3 | up to 5 jobs | 1 |
| 4 | `prompt-04-accuracy-golden.txt` | are the numbers right and the same under concurrency; audit rows exact | `env.json`, `capacity.json` | `ORIGIN-LOAD` for the full passes | US$3 | up to 12 jobs | 2, 4, 6, 7, 8 |
| 5 | `prompt-05-quotas-counters.txt` | the 21st request a minute, the 101st a day, the sign-up and trial limits | `env.json`, `prestate-prod.json` | none | US$2 | five simulator sign-up rows | 1, 3 |
| 6 | `prompt-06-assistant.txt` | the typed assistant: the offline harness and judge on the agent's machine; live questions only with the code | `env.json`, `prestate-prod.json` | `ASSIST-PROD` for 45 live questions | US$3 | assistant counters; a pin is possible | 2, 5 |
| 7a | `prompt-07a-drills-service.txt` | an API task stopped, a rolling restart, an Aurora failover, a shadow with a dead cache | `env.json`, `capacity.json` | `DRILL-API`, `DRILL-DB`, `DRILL-CACHE` (with `ORIGIN-LOAD`) | US$4 | up to 6 jobs | 1 |
| 7b | `prompt-07b-drills-queue.txt` | a worker killed hard and gracefully with jobs in flight; a backlog | `env.json`, `prestate-prod.json` | `DRILL-WORKER` (the backlog also `ALARM-TEST`) | US$3 | up to 28 jobs | 1, 2, 4 |
| 8 | `prompt-08-alarms-prod-window.txt` | does a real alarm reach a person: three alarms set by hand, one per topic | `env.json`, `preflight.ok` | `ALARM-TEST` and `ANNOUNCED=yes` | US$1 | alarm states (restored) | 1, 2 |
| 9 | `prompt-09-soak.txt` | 4 hours at about 0.9 rps: memory, connections, worker recycling | `env.json`, `capacity.json` | `SOAK` | US$5 | up to 20 jobs | 1, 2 |
| 10 | `prompt-10-rerun-after-fixes.txt` | re-runs what failed after your fixes and compares before and after (a new `RUN_ID`, the old one as `OLD_RUN_ID`) | the old run's results | as the sessions it repeats | US$8 | as those sessions | none |
| 11 | `prompt-11-cleanup-and-cost.txt` | erases the simulator sign-ups, proves the state is back, totals the cost | the result files, `env.json`, `prestate-prod.json` | none | US$1 | erasures (admin route) | none |

All caps added up are US$41; the plan's hard cap was US$65 and its expectation about US$32. A run is bounded by your `BUDGET`, not by this sum. **Queued jobs in all: at most 100 per `RUN_ID`** (each leaves an audit row kept six years); the prompts' per-session limits add up to 92.

## What each approval code permits

| Code | Permits | What can go wrong |
| --- | --- | --- |
| `ORIGIN-LOAD` | a **shadow API process** inside the generator task (`SHADOW(args)` in `protocol.txt`), loaded at 1 to 10 rps without the edge | it uses the real database, queue and cache of prod; jobs it submits are real |
| `DRILL-API` | stopping one API task; `ecs update-service --force-new-deployment` of the same task definition (a rolling restart, no code change) | a few seconds of 5xx at the edge of the replacement |
| `DRILL-DB` | one Aurora failover, announced | about a minute of write errors; the first time the reader is used |
| `DRILL-CACHE` | a shadow task whose cache endpoint is wrong (the real cache is never touched), needs `ORIGIN-LOAD` too | the shadow carries prod database, queue and signing variables |
| `DRILL-WORKER` | a hard kill and a graceful stop of a Spot worker, ASG Launch suspended and resumed in a `finally` | a lost job (that is what is measured); a real queue-age alarm |
| `ALARM-TEST` | `set-alarm-state` on three named alarms, and the 7b backlog | real notifications to real people; needs `ANNOUNCED=yes` |
| `ASSIST-PROD` | at most 45 typed questions from one subject on one function | a flagged answer **pins a function for 7 days and the agent has no unpin command**: by hand, `docs/assistant-runbook.md` section 6 |
| `SOAK` | 4 hours of load at about 0.9 rps from 4 tasks | cost; an alarm during the night |

The assistant kill switch and the spend drills are **never** run in prod (only `status`); no WAF, IAM, security group, CDK, config or quota change is ever authorised.

## What the test cannot see, by design

- **The real service at more than about 1.3 rps.** The edge allows 100 requests per 300 s per address and 6,000 in all, the WAF is never changed, and a shadow does not exercise the ALB, the autoscaling or the real tasks. So service-level L2 and above, L3 (45 rps) and L4 (90 rps), stickiness, and scale-out beyond what 6 public tasks provoke are **NOT SEEN**. A shadow's rate per task is a floor (it shares 0.5 vCPU with the generator).
- **Accuracy gaps:** the P&L-attribution zone edges and the six IRRBB shocks of the boundary pass are not covered (the Basel traffic light at 4, 5, 9 and 10 breaches and LCR at exactly 100% are).
- **Under a dead cache:** the assistant, the trial lane and VaR; the real cache is never broken.
- **The `kill` and `spend` switches** in prod, the trial lane's 30-ticket capacity, the assistant's Retry-After and body shapes.

## What prod-only changed from the plan

The plan preferred dev for everything over about 1.8 rps and for every drill, because dev is smaller, has no permanent rows and has no real visitors. Running in prod trades that for a system that matches production, and it is safe enough **today** only because nobody but you uses the site yet. What the decision costs, in code and in the prompts: every step that is destructive or hard to undo needs a code; the generator enforces prod limits itself (0.3 rps and 12 jobs per task by default, hard limits 1.8 and 30; a shadow in a prod task 10 rps and 30; the education and enterprise tiers refused on its load profiles; any host that is not `pyvar.com` refused); the permanent footprint (`var_jobs`, simulator users) is counted in every report. **Do not run this once real users exist without changing the plan.**

## Defects found while writing it, and fixed

The health probe and the job polls count against the edge's per-address limit (a generator at 0.3 rps would have been blocked within about 100 seconds); the ALB answers 403 without `X-Origin-Verify`, which the task cannot read, so load straight to the ALB was impossible (replaced by the shadow); `kill %1` does not work in dash (the shadow command keeps the generator's exit code with `$!`); the wafprobe's own health probe would have aborted a run that succeeds by being blocked. Each has a test.

## Open before the first run

- **D9, the uncapped counts.** The routes cap `n_simulations` against the tier, but a count under another name (for example the credit-risk `n_paths`) showed no cap in a quick search. Session 2's probe (shadow only) settles it; if it confirms, a cap is a separate reviewed change.
- **D6, a worker always on in January** (about US$65 to 75 a month) against telling the first users that a job after idle waits about 3 minutes (measured p50 171 s): yours to decide after session 3.
- **Whether the prompts' `[GATE]` checks are the right gates** after the dev smoke.

## Results

`docs/stress/results/<RUN_ID>.md`, one section per session, numbers only, in a pull request the agent opens at the start of the run. `results/TEMPLATE.md` is the header.
