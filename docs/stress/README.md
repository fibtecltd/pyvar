# The pre-invitation stress test: how to run it

**Status (2026-12-08).** The scripts (`scripts/stress/`) and the prompts are written and tested against a fake transport only (`tests/test_stress_scripts.py`, `tests/test_stress_prompts.py`). **The first run, `st-20261208`, stopped at session 0** on a `[GATE]`: `pyvar-prod-ops-alerts` had no subscription at all (its only alarm, `pyvar-prod-dlq-depth`, reached nobody) and check 3 read the two scale-from-zero alarms as INSUFFICIENT_DATA; nothing was loaded and nothing in prod changed (results pull request #481). Nothing else has been run against any service. The owner subscribed the topic's ops mailbox on 2026-12-08 (one e-mail subscription, added by the AWS agent; the alarm's action was read and points at that topic) and confirmed it. The rerun `st-20261208a` passed session 0 and stopped at 0b (results pull request #483; nothing loaded, nothing changed): the SHADOW command waited a fixed 25 s for its API process, which needs 20 to 50 s to answer `/health` in a 0.5 vCPU task (a cold Numba cache and the trial lane's warm-up; measured in a 0.5 vCPU cgroup, and with a slower start the old command fails the way the run did), and step 1 of 0b could not meet its own check because the default seed draws no auth request before the 13th. `protocol.txt` now waits for `/health` (shell only: a protocol change takes effect from master, a script change needs a new image) and step 1 uses `--seed 3`. A rerun needs a fresh message of authority; `trigger.txt` on master is unchanged and a spent message is not reused. The owner decided on 2026-12-05 to test **prod only** and on 2026-12-06 to use **dev not at all** (the script smoke now runs in prod, session 0b, after the read-only inventory) and to keep **one worker always on in prod** (`worker_min_capacity=1`). The plan is `PLAN.md` (read its box first); the rules every session follows are `docs/stress/protocol.txt`; the agent is started with `docs/stress/driver.txt`.

## Before the first run

1. **Merge the pull request that adds `scripts/stress/` and let the pipeline deploy it.** The scripts run inside the API image (`COPY . .`), which is rebuilt only when a pipeline path changes; that PR carries a `CHANGELOG.md` line for that reason, and the same pipeline run sets prod's worker floor. Approve Prod. Without it session 0 stops ("the generator is not deployed yet").
2. **Nothing else is needed from you.** `docs/stress/trigger.txt` is the whole message for the agent: it names the sessions, the approval codes and the budget, and takes the commit from prod's image tag. The test makes its own account and key (session 1, profile `keypath`: a simulator address, confirmed from its own row, a key used and revoked inside one process); no account id, key or token is ever handed over or shown.
3. **Optional:** for session 08 (alarm test) tell the readers of the alarm mailbox and set `ANNOUNCED=yes`; the trigger has it off, so 08 and the 7b backlog are NOT RUN.
4. Remember what a run leaves behind: `var_jobs` rows (kept six years), SES-simulator sign-up rows, trial and assistant counters. Session 11 erases what can be erased and counts the rest.

## How to start a run

Give the AWS agent the contents of `docs/stress/trigger.txt` (autonomous: the whole test, no one to answer), or `docs/stress/driver.txt` and a message of your own, for example:

```
RUN_ID=st-20261207  SESSIONS=00,00b,01  APPROVED=none  BUDGET=10
MASTER_COMMIT=<short commit, or leave it out: the image tag of prod is used>
```

The agent reads the prompts **from master only**, opens a results pull request first (`docs/stress/results/<RUN_ID>.md`, branch `docs/stress-results-<RUN_ID>`), runs the sessions in order, appends each report to that file and pushes, and stops at the first STOP or at any FAIL on a check marked `[GATE]`. Merging the results PR is yours; it is docs-only and starts no pipeline run. Add `ANNOUNCED=yes` for session 08 (the readers of the alarm mailbox were told).

## If a run does not finish

Session 11 is the agent's own clean-up and needs the agent to be alive. If it dies or is stopped, run `python scripts/stress/recover.py` (it only looks) and then `--apply` (it stops the `stress-` tasks and resumes the workers' Launch process, the only two writes). What a run can leave and what to do by hand: `docs/stress/recovery.md`.

## The sequence

| Session | Prompt | What it does | Needs | Approval codes | Cap | Writes in prod | `[GATE]` checks |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | `prompt-00-inventory.txt` | read-only inventory of prod: services, quotas, alarms and their subscribers, SES, WAF rules, the validation suite on the image, the state to restore | nothing (the first session) | none | US$1 | nothing | 1 to 5, 7, 8 |
| 0b | `prompt-00b-script-smoke.txt` | proves the scripts in prod with the smallest runs: an idle run of 60 s, quota lines, a golden pass of 20 cases, a shadow run of 40 s, the read-only probe, the analysis | `env.json`, `preflight.ok` | `ORIGIN-LOAD` for the shadow step | US$1 | up to 2 jobs | 1 to 3, 5, 6 (4 when run) |
| 1 | `prompt-01-baseline.txt` | idle baseline: static, auth, cheap, heavy, VaR submit and end to end, the first job after idle and warm jobs (the worker is always on), the trial lane, the key path (its own account) | `env.json`, `preflight.ok`, `smoke.ok` | none (the warm run under `ORIGIN-LOAD`) | US$2 | up to 13 jobs, trial counters, one account and one key (revoked) | 1, 9, 10 |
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
| 11 | `prompt-11-cleanup-and-cost.txt` | erases the simulator sign-ups and the key-path account, proves the state is back, totals the cost | the result files, `env.json`, `prestate-prod.json` | none | US$1 | erasures (admin route) | none |

All caps added up are US$41 (US$32 for the sessions `trigger.txt` runs, which leaves out 08 and 10); the plan's hard cap was US$65 and its expectation about US$32. A run is bounded by your `BUDGET`, not by this sum. **Queued jobs in all: at most 100 per `RUN_ID`** (each leaves an audit row kept six years); the prompts' per-session limits add up to 92.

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

The plan preferred dev for everything over about 1.8 rps and for every drill (since 2026-12-06 dev is not used at all, not even for the script smoke), because dev is smaller, has no permanent rows and has no real visitors. Running in prod trades that for a system that matches production, and it is safe enough **today** only because nobody but you uses the site yet. What the decision costs, in code and in the prompts: every step that is destructive or hard to undo needs a code; the generator enforces prod limits itself (0.3 rps and 12 jobs per task by default, hard limits 1.8 and 30; a shadow in a prod task 10 rps and 30; the education and enterprise tiers refused on its load profiles; any host that is not `pyvar.com` refused); the permanent footprint (`var_jobs`, simulator users) is counted in every report. **Do not run this once real users exist without changing the plan.**

## Defects found while writing it, and fixed

The health probe and the job polls count against the edge's per-address limit (a generator at 0.3 rps would have been blocked within about 100 seconds); the ALB answers 403 without `X-Origin-Verify`, which the task cannot read, so load straight to the ALB was impossible (replaced by the shadow); `kill %1` does not work in dash (the shadow command keeps the generator's exit code with `$!`); the wafprobe's own health probe would have aborted a run that succeeds by being blocked; the key path needed the owner's account id (replaced on 2026-12-06 by the `keypath` profile, which makes and erases its own account). Each has a test.

## Open before the first run

- **D9, the uncapped counts: decided 2026-12-06, option B** (evidence `docs/stress/d9-uncapped-counts.md`, measurement under the task's own limits `docs/stress/d9-caps-measurement.md`). 34 counts in 32 request models now have limits (`schemas/limits.py`), in prod since 2026-12-08 (the owner reported the deploy), and batch 1 of the invitations waited for that. Session 2's probe (d) then expects a 422 naming `n_paths` above 1,000,000 (a PASS); if the caps are not deployed yet it measures the missing cap on a shadow task.
- **D6, decided 2026-12-06: one worker always on in prod** (`worker_min_capacity=1`, about US$65 to 75 a month, pinned by `tests/test_cdk_worker_floor.py`, in effect after the deploy of the pull request that adds these scripts). Sessions 1 and 3 now check that the first job after idle takes under 90 s (before: p50 171 s) and report the real number.
- **Whether the prompts' `[GATE]` checks are the right gates** after session 0b.

## Results

`docs/stress/results/<RUN_ID>.md`, one section per session, numbers only, in a pull request the agent opens at the start of the run. `results/TEMPLATE.md` is the header.
