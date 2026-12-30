# Stress test: closure summary and risks

Written 2026-12-12. Sources: `docs/stress/results/` (twelve runs, `st-20261208` to `st-20261212`), `docs/stress/before-after.md`, the agents' reports for the live alerts-topic repairs (prod and dev; the agents pushed nothing). Numbers are copied from those; nothing here was measured again. Verdicts are mine and are marked as such.

## Can it be closed?

**Yes, as "complete with documented exceptions"** (my judgement). Every approved session ran to its end or is closed on evidence; every defect the programme found is fixed or recorded; what is left is a list of things the test could not see, below. Closing it does not mean the service is proven at every level: it means the programme has said what it measured and what it did not.

Conditions to close, none of them a test:
1. Merge the open docs pull request (the dev alerts topic, the mail-read confirmation and this file).
2. Leave the Prod approval of #508's pipeline run pending or reject it: it does not deploy the alerts stack.
3. Accept the risks below, or decide which to act on before launch.
4. Two questions from the runs are still the owner's: the free account that signed up on 2026-12-10, and the one target 5xx at 02:08 UTC on 2026-12-11 (Sentry).

## What ran

| Session | Result |
| --- | --- |
| 0 inventory, 0b script smoke | DONE |
| 1 baseline, 2 ramp, 3 spike, 4 accuracy, 5 quotas | DONE (gate 5 restated: median and largest of 7 submits) |
| 6 assistant | live route DONE twice (41st question the first 429, 0 leaks); offline harness NOT RUN (owner's choice) |
| 7a service drills | DONE: D1 155.6 s, D2 253 s (was 740 s), D3 about 33 s, D4 `/health` 2.4 s (was 45 s) |
| 7b worker drills | closed on evidence: hard kill 3 valid trials, graceful 1; backlog drill NOT RUN |
| 8 alarm path | DONE after a repair (see risk 1): ops, edge and alerts topics each delivered; mail-read times confirmed by the owner |
| 9 soak | DONE: 4 h, 15,572 requests, 0 errors, no 429, memory growth about 1% (max 78.0%) |
| 10 re-run | NOT RUN, replaced by `before-after.md` |
| 11 clean-up | DONE |

Cost: the last four runs cost US$0.04, 0.77, 0.46 and about 0.00 (task time; US$0.31 of the 0.77 was the assistant's live questions). The earlier runs were not totalled.

## Risks, in the order I would look at them

### 1. HIGH, mitigated, residual open: alarms on the alerts topic paged nobody
- Session 8 read "CloudWatch Alarms is not authorized to perform: SNS:Publish" on `pyvar-prod-alerts`. 20 of the 23 eu-west-1 alarms publish there (API 5xx and latency, queue age, worker errors, Aurora CPU, assistant, trial, certificate expiry). `trial-asn-cap` failed the same way on 2026-12-10, so the README's earlier "paged people" was wrong and is corrected.
- Cause: an explicit topic policy (added for AWS Budgets) replaced SNS's default; it named the account but not `cloudwatch.amazonaws.com`. Fixed by hand in prod and dev, and in `alerts_stack.py` (#508).
- **Residual:** only `api-5xx` was exercised through the repaired prod topic (19 other alarms were not); the dev fix is verified by policy read-back only; **when it started is unknown** (the statement dates from a 2026-10-16 commit; CloudWatch keeps about two weeks of alarm history, and only two actions on the topic were attempted in that window, both failures: ours); **nothing checks the alert path on a schedule**, and the SNS "failed" counter does not show this failure (the publish is refused before SNS counts it).
- **Since the pull request of 2026-12-30 (once merged and deployed):** every alert topic is tested weekly and the daily mail reports it
  (`docs/runbook-alarm-path.md`).
- Suggested: repeat session 8 on a calendar (it takes about 25 minutes and US$1) and treat a failed alarm action as an incident.

### 2. MEDIUM: the alerts stack is deployed by hand and now differs from CloudFormation
The live prod and dev policies were edited by hand; the code carries the same statement, but the stack is outside `PyvarDeployStage` and a hand deploy from a standalone synth is documented as hazardous (`docs/plan-trial-lane-throttle.md`). Drift detection will show the difference until the stack is deployed or the topic policy moves into a pipeline stack.

**Since the pull request of 2026-12-30 (once merged and deployed):** the pipeline deploys this stack, which removes the difference.

### 3. MEDIUM: capacity above what the edge budget lets a test send is not measured
The real service was loaded to about 1.3 requests a second through the edge; one process on a shadow met every target at 9 requests a second (a floor: it shares 0.5 vCPU with the generator). Scale-out was never seen (CPU stayed under 12%) and the API's autoscaling limits were not authorised to be read. The failure behaviour of losing one of two tasks is known (155.6 s to recover, 0 failed requests at test load), not at surge load.

### 4. MEDIUM: a VaR submit during an Aurora failover was never seen
The failover took about 30 to 33 s with 0 failed requests, twice, but the submitter finished 250 s before it both times. A submit in flight may get a 503 ("Unable to record the audit log entry"); that path is the regulatory audit write.

### 5. MEDIUM: the queue is at-least-once, with one worker
After a hard kill, jobs are redelivered after the 60 s visibility timeout: last results at 129 s and 174.5 s (limit 240 s), none lost in four valid trials. The killed worker's own log lines are missing, so a duplicate execution on it is NOT SEEN. One worker is always on; replacements took 54 to 135 s. The graceful arm has one valid trial; the second was not obtainable with jobs that run 0.3 to 0.5 s.

### 6. MEDIUM, regulatory: two accuracy areas were not covered through the API
The API-level accuracy pass (397 cases x 3 repeats, 0 mismatches, also under concurrency) did not cover the P&L-attribution zone edges and the six IRRBB shocks (`not_covered`). The validation suite (716 tests) covers the engine, not the API path. Since #529 `tests/test_regulatory_accuracy_api.py` covers both through the API in CI (not against the live service): the zone limits from both sides, and the shocks against the standard's own worked examples.

### 7. LOW to MEDIUM: shared addresses
The edge rate rule blocked the test address after about 123 to 134 requests and served it again after about 256 s. Visitors behind one address (a campus, an office) share that block.

### 8. LOW: things inferred or deployed but not read back
- The keep-alive setting on a live task was never probed (the security group admits only the load balancer); the evidence is 0 ALB 502s in more than 28,000 requests across the two soaks.
- The Aurora writer-CPU alarm now reads the cluster's writer role; its data was not read after the deploy.
- The assistant's offline harness was not re-run since the guard changes (last measured 3.4% flagged against a 4% limit); the kill switch, the spend cap and the busy path were never exercised in prod by this test (the 2026-11-28 run is the evidence).
- One CI test (`test_mcp_trial_contract`, a 1 s inline deadline) failed once on a slow runner and passed on re-run: a timing-sensitive test. Fixed in #529: the test no longer depends on the 1 s deadline.

### 9. Left in prod by the test
About 215 `stress-` rows in the VaR audit table (kept six years by the retention rule), `api_usage` rows (about 15,000 from the last soak alone; prunable), per-subject counters that expire by 2027-01-10; the simulator accounts were erased and confirmed. Nothing is running and no alarm needs clearing.

### 10. Process risk
The programme ran an agent with write access to prod (kill a worker, fail over the database, set alarm states). The controls held: every attempt needed a line the owner typed, the agent refused pasted authority, a gate failure stopped the run, results went to a docs pull request it never merged. Most stops were faults in our prompts, not in the service (see the article draft); a prompt is code and needs tests. That remains the risk of the method.

## Out of scope on purpose
Billing and Stripe (excluded by the owner), dev and staging load (prod only), the education and enterprise tiers, any secret read.
