# Stress test: before and after the fixes

Written 2026-12-12 from the results files in `docs/stress/results/` (the file and the session are named in each row), as the free replacement for session 10 (the paid re-run of the failed sessions, never approved). Numbers are copied from those files; nothing here was measured again. "Image" is the commit the prod API ran. A row says "NOT SEEN" where the run could not read the figure.

## Fixed, and seen fixed in a later run

| What | Before | After | Fix | Source |
| --- | --- | --- | --- | --- |
| First VaR submit through the edge on a freshly deployed task | st-20261209a (image d555222): 3 of 7 submits took 1.0 to 1.1 s; p95 1,063 ms (run 1) and 1,041 ms (run 2) | st-20261209b to st-20261211a: submits 110 to 301.9 ms, medians 146.6 (st-20261210) and 226.9 ms (st-20261211a); one first-request-of-a-process submit at 440.8 ms (st-20261211, the ALB's own time 335.5 ms) | `warm_submit_path` builds the database, queue and CloudWatch clients at start-up (#490) | session 1 of each run |
| ALB-generated 502 on an idle keep-alive connection | st-20261208b: 1 of 303 requests; st-20261209b: 1 of 409 (both in the idle run, one request every 5 s) | 0 errors in 282 requests (st-20261210), 0 of 411 (st-20261211 and st-20261211a), 0 of 12,692 (st-20261210a soak), 0 of 15,572 (st-20261211b soak); 0 ELB 5xx | uvicorn `--timeout-keep-alive 65`, above the ALB's 60 s (#492) | session 1 and 9 |
| Accuracy pass reported mismatches that were the harness | st-20261209b gate 4: 3 mismatches, all `asian_option_pricer`, one baseline request had failed and was kept as `{}` | 0 mismatches in 397 cases x 3 repeats, also under concurrency (st-20261210, st-20261211a); foreign signatures 0, baseline missing 0 | the serial baseline is sent again and a missing one is reported (#492) | session 4 |
| A cache that hangs stalls the API | st-20261210a D4 shadow 2: `/health` up to 45.2 s, first cheap call 31.7 s, 92 calls timed out at 60 s | st-20261211a: `/health` 116 of 116 answered 200, at most 2.42 s; 239 of 239 calls 200 | rate-limit sockets time out after 0.5 s, no retry of a timeout, a 10 s breaker (#499) | session 7a D4 |
| Forced redeploy of the API | st-20261210a D2: 740.6 s; one of two new tasks failed its ELB health checks (498 s after it was created) and was replaced | st-20261211a: 253.2 s; no task unhealthy, none replaced; 0 failed requests in both | ECS grace period 60 to 180 s, container start period 30 to 150 s (#501) | session 7a D2 |
| Five trial tickets at once tripped the per-network cap | st-20261210 session 5: 3 of 5 refused, `pyvar-prod-trial-asn-cap` went to ALARM (the page itself never left, see "Found by session 8"), the run stopped in session 6 | one ticket per run and an hour without one; no alarm (st-20261211 session 1: 2 tickets asked, 2 issued) | session 5 prompt | session 5 and 1 |
| Soak shared subjects with earlier sessions | st-20261211a session 9: a 429 on each of the 4 tasks at 205 s, stopped after 6 minutes | st-20261211b: 4 hours, 15,572 requests, 0 errors, no 429 | the soak's own subjects (`--run-id <RUN_ID>-s9`) and a seed per task | session 9 |
| 7b asked for more paths than a pro job may | st-20261211a: `--sims` 100001 to 100004, all 6 submits refused (1 x 429, 5 x 403), no worker killed | st-20261211b: one hard trial valid (6 of 6 jobs 200) | `--tier pro`, `--sims` 99001 to 99004, own subjects | session 7b |

## Measured twice, no change to explain

| What | Earlier run | Later run | Source |
| --- | --- | --- | --- |
| D1, one API task stopped: replacement healthy | 170.4 s (st-20261210a) | 155.6 s (st-20261211a); both in the finding band (120 to 180 s), 0 failed requests in both | session 7a |
| D3, Aurora failover | about 30 s, 0 of 1,009 requests failed | about 33 s, 0 of 1,009 failed | session 7a |
| Edge block (WAF rate rule) seen | 126 requests, address served again 271 s later (st-20261209b); 130 and 256 s (st-20261210) | 123 answered 200 before the first 403, address served again 256.3 s later (st-20261211a) | session 2 |
| Quota boundaries | st-20261210: free and education 21st request refused, education 100 a day | st-20261211a: the same, every Retry-After present on the 13 refusals | session 5 |
| Soak: memory | st-20261210a: 4 h, 12,692 requests, memory flat, maximum 76% | st-20261211b: 4 h, 15,572 requests, growth about 1%, maximum 78.0% | session 9 |
| Typed assistant, live route | st-20261210a: the 41st question the first 429, 40 answers p95 5.5 s, no leak | st-20261211a: the same; p95 4.9 s | session 6 |

## Changed in the checks, not in the service

- **Gate 5 (session 1)**: p95 of 7 submits, which is the largest of them (382.4 ms in st-20261211), became the median (at most 300 ms) and the largest (at most 750 ms), with every submit over 300 ms listed. st-20261211a: median 226.9 ms, largest 301.9 ms, one finding.
- **Worker-kill drills (7b)**: no valid trial before st-20261210a in this programme. Across st-20261210a and st-20261211b: hard kill 3 valid trials, no job lost, redelivery after the 60 s visibility timeout seen twice (last result 129 s and 174.5 s against 240 s), replacement worker in service after 53.7 to 135.2 s, DLQ 0; graceful kill 1 valid trial (all 6 jobs 200 in 8.4 s, none over 60 s, replacement after 11.5 s). A second graceful trial was not obtainable with 6-job trials (a job runs 0.3 to 0.5 s).

## Found by session 8, then fixed by hand

| What | Seen | Cause and fix | Source |
| --- | --- | --- | --- |
| Alarms on `pyvar-prod-alerts` reach nobody | st-20261212: `pyvar-prod-api-5xx` action "Failed to execute action", "CloudWatch Alarms is not authorized to perform SNS:Publish", SNS delivered 0; the ops and edge topics delivered 1 each; `pyvar-prod-trial-asn-cap` failed the same way on 12-10 | The alerts topic's explicit policy restated the default for IAM principals only; CloudWatch publishes as `cloudwatch.amazonaws.com`. One statement for that principal, added by hand to the live topic and carried in `alerts_stack.py` **After, 2026-12-12 (agent report, not in a results file):** the statement was added to the live topic at 17:27:56Z; `pyvar-prod-api-5xx` set to ALARM at 17:28:13Z: action "Successfully executed action", SNS delivered 1, failed 0 (at +5 and +10 minutes); 20 of 23 alarms use the topic, all OK. |

## Deployed but not read back

- The 19 other alarms on `pyvar-prod-alerts` have not fired through the repaired policy (only `api-5xx` was exercised).
- `pyvar-dev-alerts` had the same flaw and got the same statement by hand on 2026-12-12; verified from the policy read-back only (a confirmed subscriber exists, so no alarm was set). No `pyvar-staging-alerts` topic exists in eu-west-1.
- The Aurora writer-CPU alarm: before, it watched instance b while instance a was the writer (read by the st-20261211 findings check); since #501 it reads the cluster's CPU with `Role=WRITER`. Its dimensions and its data were not read after the deploy.
- The keep-alive value on a live task: a one-off task cannot reach port 8000. The evidence is the ALB's 502 count (above), not a probe.

## Still NOT SEEN or NOT RUN

- D3: a VaR submit in flight during the failover (the submitter finished 250 s before it, both runs).
- Log-group growth and the `api_usage` row count in the soak; the worker recycle after 100 tasks per child.
- Session 6's offline harness and judge (the owner did not name the dev-key read); session 8's last hop, whether a person read each mail (the owner confirmed the mail-read times, which are not copied here; the three topics delivered: ops 11:31Z, edge 11:37Z, alerts 17:28Z after the repair); session 10 (replaced by this file); 7b's backlog drill.
- P&L-attribution zone edges and the six IRRBB shocks in the accuracy pass (`not_covered`; covered in CI since #529); the real service above about 1.3 rps through the edge, scale-out and stickiness (by design: the edge budget).

## Regressions

None among the figures compared above. Not every figure of every run was compared.
