# Stress-test plan before the education invitations (read the box first)

> **What changed since this plan was written (2026-12-04), decided 2026-12-05.**
> 1. **Prod only.** The owner runs the tests against PROD. Wherever this plan says "dev" for a test or a drill, read "prod, as `docs/stress/README.md` and `docs/stress/protocol.txt` say": dev is used only for the script smoke (`prompts/prompt-00b-script-smoke.txt`, now run in prod too, see 6). The plan's reasons for preferring dev (a smaller system, no permanent rows, no real visitors) still hold: they are why every step that is destructive or hard to undo in prod needs an `APPROVED` code, and why the generator enforces prod limits in code.
> 2. **No WAF change, ever** (this plan's D4): the high levels L3 and L4 cannot go through the edge (100 requests per 300 s per address, 6,000 per 300 s in all); only the `ORIGIN-LOAD` approval reaches them, straight to the ALB, capped at 10 rps.
> 3. **The scripts now exist** (`scripts/stress/`, reviewed with tests in `tests/test_stress_scripts.py`). Not covered by them: the P&L-attribution zone edges and the six IRRBB shocks of the boundary pass (reported NOT SEEN); the cache drill is a shadow task with a wrong endpoint, never the real cache.
> 4. **The prompts live in `docs/stress/prompts/`** and are run in sequence by `docs/stress/driver.txt`; the results of each run go into `docs/stress/results/<RUN_ID>.md` through a pull request that the agent opens at the start and the owner merges.
> 5. The decision table of section 10 is answered as: D1 prod only; D4 no; D5 done (this change); D9 still to decide after the probe; D11 only under `ASSIST-PROD`; the others as the owner says in the run message.
>
> 6. **2026-12-06, further decisions.** No dev at all: the script smoke (`prompts/prompt-00b-script-smoke.txt`) now runs in prod after the inventory. D6 is decided: prod keeps one worker always on (`worker_min_capacity=1`), so the cold-start measurements of this plan become "the first job after idle takes under 90 s". The run is autonomous (`trigger.txt`): the key path makes its own simulator account (`--profile keypath`), and no account id, key or token is an input. D9 has its evidence in `d9-uncapped-counts.md`.
>
> The text below is the plan as written on 2026-12-04, kept unchanged.

# pyvar stress-test plan before the education invitations (first batch 11 to 13 January 2027)

Written 2026-12-04 from the repo only (read-only; nothing was run, no AWS call, no call to pyvar.com). `[R]` = read in the file cited; `[A]` = my assumption or estimate; `[M]` = already measured by someone else (cited). The plan is run by "the AWS agent" from the 13 prompt files `prompt-00` to `prompt-11` in this directory (session 7 is split into 7a and 7b to fit 5,000 bytes). Placeholders in angle brackets are filled in by the owner.

## 0. The shape of the answer in six lines

1. The system's own limits bind before its capacity does: per source address the edge allows 100 requests in 300 s, sign-up 5 an hour, the assistant 30 in 300 s, and all visitors together 6,000 in 300 s (20 rps) [R edge_stack.py:140,168,377-383; config.py:182]. A class of 40 students behind one campus address is refused by design. That is a product question to measure and tell the invitees, not a capacity defect.
2. The real capacity risks are three, all readable in the code and none measured: inline engine calls block the uvicorn event loop (`async def` calling numpy, 2 workers on 0.5 vCPU) [R api/routes/market_risk.py:1317-1334; Dockerfile:170-175]; 22 inline functions take a simulation, path or scenario count with no upper bound (schema fields have no `le=`; the one engine check found by search is `< 1`) [R schemas/derivatives.py:128,211,251; schemas/market_risk.py:401; engine/deriv_options_vanilla.py:479; portal/functions.json lists no maximum]; and queued VaR waits about 3 minutes after idle because workers scale from zero [M p9-aws-evidence section 3].
3. Dev is much smaller than prod (API 1 to 3 tasks against 2 to 20, workers 5 against 20, Aurora 0.5 to 2 ACU and no reader against 0.5 to 16 and a reader) [R pyvar-cdk/config.py:283-331,343-447]. So dev finds the per-task knee, runs every drill and every over-realistic level; prod gets only short, ramped, announced windows at or below L1 (at most 1.8 rps).
4. Prod must never see: a load above 10% of the aggregate WAF rule, education VaR jobs (they draw on one shared 30-day pool of 5,000 [R rate_limit.py:178-200]), a drain of the trial lane (its breaker can pause issuance for 12 h), assistant load (a flagged answer pins a function for 7 days and the agent has no unpin command [R CLAUDE.md 3.8; runbook section 6]), more than about 150 queued jobs in all (each leaves an audit row kept six years; every prod generator run carries `--max-jobs`).
5. The stress scripts do not exist yet. They ship through the image (section 11), so the owner's first act is a reviewed PR that also triggers the pipeline (scripts/ alone does not: [R CLAUDE.md 8.1]).
6. Cost: about US$32 expected, US$65 hard cap, 2.5% of one month's account bill [M p9 section 2: US$1,052 in October]. Timetable ends Thursday 7 January with one re-run slot (section 9).

## 1. The workload model, as arithmetic

**Inputs read from the repo.** Education: at most 25 active grants, 10 per domain, 6 months default [R config.py:217-220]; 100 compute requests a day, 2,000 a month, 20 a minute, 100,000 simulations a request; one pool of 5,000 education VaR jobs per 30-day window for everyone, then free limits [R config.py:210-224]. Free: 20 compute a day, 10,000 simulations [R config.py:180]. Pro: 500 a day. Assistant: 40 a day for free and education, 200 Pro, anonymous and enterprise 0 in prod, daily budget US$5, audit pool US$2 [R config.py:278-290,302; pyvar-cdk/config.py:372-373]. Sign-up 5 an hour per address; the two public JSON files 60 an hour per address [R config.py:177,182]. Edge per address 100 per 300 s; assistant path 30 per 300 s; trial path 30 per 600 s; aggregate 6,000 per 300 s [R edge_stack.py].
**Assumptions.** A1 a portal page load is about 11 requests (index.html, css, js, 4 icons, /public/config, status.json twice at most, demo-result.json: counted in portal/index.html and pyvar.js:149-269; measured in session 1). A2 users think 6 s between actions. A3 an inline cheap call costs 10 to 20 ms of CPU including JWT, limiter and usage insert, so one 0.5 vCPU task serves 25 to 50 rps of cheap calls at 60% CPU (to be measured; the benchmark median p95 is 3.1 ms of engine time [M trial-lane-whitelist-benchmark:22]). A4 a heavy inline call (Asian or American Monte Carlo at the default 100,000 paths) is 0.26 to 0.51 s on 4 vCPU [M benchmark:405-406], so 2 to 4 s on 0.5 vCPU [A]. A5 an education VaR job at 100,000 simulations runs about 1 s warm (3.3 s at 500,000 x 250 days [M p9 section 7 calibration]). A6 one typed answer costs about US$0.0006 and one audit about US$0.0077 [R config.py:304; M runbook:83-85]. A7 the first batch is 5 role addresses at 3 to 5 universities; each address may bring colleagues, and lecturers may demo to a class.

| Level | Who | Window | Arithmetic | Request rate |
|---|---|---|---|---|
| L0 first day, normal | 10 education users, 30 compute each, 10 questions each | 2 h | 300 compute + 100 questions + 10 x 3 page loads x 11 = 330 static; 730 / 7,200 s | 0.1 rps |
| L1 realistic busy hour | 25 education (60 compute of which 10 VaR, 15 questions, 3 page loads) + 25 free (20 compute of which 3 VaR, 8 questions, 2 loads) | 1 h | compute 1,500 + 500 = 2,000; static (75 + 50) x 11 = 1,375; questions 575; VaR polls 325 x 5 = 1,625; sum 5,575 / 3,600 s | 1.5 rps average, about 5 rps in the 5 minutes after "run this cell" |
| L2 plausible peak (term start, lecture demo) | 5 classes x 40 students + 25 education = 225 users, each 1 page load (11), 5 compute of which 1 VaR, 3 questions | 10 min | static 2,475 + compute 1,125 + questions 675 + VaR polls 225 x 5 = 1,125; 5,400 / 600 s | 9 rps average, 25 rps for a 30 s synchronised step |
| L3 headroom 5x | L2 x 5 (1,125 users) | 10 min | 27,000 / 600 s | 45 rps |
| L4 headroom 10x | L2 x 10 (2,250 users) | 10 min | 54,000 / 600 s | 90 rps |

For the stress runs the mix is: static 45%, authenticated `/auth/me` 5%, cheap inline 40%, heavy inline 2%, VaR submit 3% (each followed by about 5 polls counted as a separate class), the rest assistant in session 6 only. Test rate levels are then **1.5, 9, 45 and 90 rps** (L1 to L4; at a 6 s think time that is about 9, 54, 270 and 540 virtual users) [A]. L2 at 25 rps for 30 s is the spike profile.

**What the arithmetic says.** (a) Queued VaR at L2 is 0.4 jobs/s and at L4 3.8 jobs/s: one warm worker (2 slots, about 1 s jobs, about 2 jobs/s) absorbs L2; L3 and L4 need 1 to 3 workers, which target tracking adds with a 90 s warm-up; the issue is the 63 to 145 s to the first worker [M p9 section 3]. (b) The education pool is spent in about 10 busy lab days if 25 users run 20 jobs a day (25 x 20 x 10 = 5,000): pool exhaustion in month one is plausible and is a product message, not a failure [A]. (c) The assistant at L2 is 1.1 questions/s with 3 to 5 s answers = 4 to 6 slots in flight against 8 per task [R config.py:290]; its daily budget is reached at about 125 users using the full quota (5,000 answers x US$0.0006 = US$3, plus the US$2 audit pool = US$5). (d) Per address, the edge rule refuses the 101st request in 300 s: at 11 requests a page load, 9 page loads from one campus address in 5 minutes exhaust it; the 6th sign-up from one address in an hour is a 429; the 21st load of the home page in an hour loses status.json to a 429 [R rate_limit.py:177]. (e) L2 at 9 rps average is 45% of the aggregate 20 rps rule, L3 at 45 rps is 2.3x over it and L4 4.5x: **L3 and L4 can only be run where the WAF is not the limit (dev, with the rule in Count: decision D4) or origin-direct**; in prod they would block every visitor.

## 2. The service map under test: limits, what failing looks like, the signal

| Component | Known limits [R] | What failing looks like | Signal (metric, log event, alarm) |
|---|---|---|---|
| CloudFront + WAF (us-east-1) | rules above; managed rule groups refuse bodies over 8 KB [M p9:164]; default TTL 0 and the portal files carry no Cache-Control, so every static request reaches Fargate; only `/assistant/bank` (3600), `/public/*.json` (60), `/var/result` SUCCESS (3600) cache [R edge_stack.py:500-517; main.py; p7-cloudfront-cache-results] | 403 from the edge (not an app 429); 502/504 from origin; cache hit rate 0 on static | AWS/WAFV2 BlockedRequests by `Rule`; CloudFront 4xx/5xxErrorRate, OriginLatency, CacheHitRate (subscription is on); alarm `pyvar-<env>-trial-waf-blocks` (>1,000 in 5 min) |
| ALB | HTTP 80 with X-Origin-Verify; health `/health` every 30 s, 5 s timeout, 3 failures; cookie stickiness 1 h [R api_stack.py:628-636] | 502/503/504, unhealthy hosts, one task hot because browsers stick | TargetResponseTime p50/p95/p99, HTTPCode_Target_5XX, HealthyHostCount, RequestCountPerTarget; alarms `api-latency-p95` (>5 s, 3 of 3 min), `api-5xx` (>10 in 5 min) [R alerts_stack.py] |
| API on Fargate | 0.5 vCPU, 1 GB, 2 uvicorn workers; prod 2 to 20 tasks, dev 1 to 3; CPU target 60% (out 60 s, in 300 s) and 500 requests per target; FARGATE base 2 + Spot extras; deploy min healthy 100%; stop timeout 30 s [R api_stack.py:589-615,719-736] | p95 climbing before scale-out; /health timeouts then task kill and restart loop; OOM at 1 GB; first call 1 to 2.3 s on 70 functions that compile Numba kernels [M benchmark:30-31] | ECS CPU/Memory (Container Insights), RunningTaskCount, `describe-tasks` stoppedReason, generator's own /health probe, ALB alarms |
| Inline compute | `async def` + synchronous engine: one slow call stalls every request on that process; no cap on 22 simulation counts | cheap-call p99 and static-page p95 rise when heavy calls run; 5xx or restart on a huge `n_simulations` | per-class client latency; ALB p99; `api_usage.duration_ms` (read-only DB probe) |
| SQS FIFO + Celery workers (Spot) | visibility 60 s; receive limit 2 then DLQ; message group = task id; concurrency 2 per c5.xlarge, prefetch 1, acks late + reject on worker lost, 100 tasks per child; ASG 0 to 20 (dev 5), target tracking 5 messages per worker, warm-up 90 s, 0 to 1 by custom metric; 100% Spot max 0.11 [R queue_stack.py; compute_stack.py:195,437-498; var_task.py:280-291] | queue age grows; job redelivered then dead-lettered; cold start; Spot capacity missing | SQS ApproximateAgeOfOldestMessage, Visible/NotVisible, DLQ depth; ASG desired/in-service; `/pyvar/<env>/worker` ERROR lines; alarms `queue-age` (>300 s, 2 min), `dlq-depth` (>0, to the OPS topic), `worker-errors` (>5 in 5 min) |
| Aurora Serverless v2 | prod 0.5 to 16 ACU, writer + reader tier 1; dev 0.5 to 2, no reader; pool 5+5 per uvicorn worker (up to 20 per task, 400 at 20 tasks) [R session.py:64-65]; one `api_usage` insert per request and one synchronous `var_jobs` insert per VaR submit | 503 "Unable to record the audit log entry"; connection errors; slow commits; scale lag | ServerlessDatabaseCapacity, DatabaseConnections vs `max_connections` (not known: read it), CommitLatency, CPU; alarm `aurora-writer-cpu` (prod, 85% x 15 min, watches the instance that is writer today [R data_stack.py:110-144]) |
| ElastiCache Serverless (Valkey 7.2, cluster mode) | 5,000 ECPU/s, 10 GB; holds result backend, key cache (60 s), every rate limit, assistant gate, trial budgets | limiter fails OPEN with a warning (quotas not enforced); assistant gate fails CLOSED (503 `assistant_unavailable`); trial fails closed (429 `trial_exhausted`); a HUNG cache can block the event loop because limiter calls are synchronous and set no socket timeout [R rate_limit.py:122-130] | ElastiCacheProcessingUnits, CacheHitRate, CurrConnections, throttled-command metric (name: read in session 0); log `Rate limit storage unavailable`; alarm `assistant-store-unavailable` |
| Typed assistant | chain: switches/kill/spend cap, allowlist (off), client, 8 slots per task, quota; US$0.15 and 30 s per question; US$5 a day; audit pool US$2 a day; CUSUM pins [R config.py:278-313; CLAUDE.md 3.7-3.8] | 503 busy/budget/disabled/unavailable; static fallback; pinned function; flagged answers | `assistant_ask` lines (tier, source, failures, cost_usd), the 8 `pyvar-<env>-assistant-*` alarms, `assistant_ctl.py status --json` |
| Trial lane | 30 functions, 1 s deadline, tickets 260 a day, units 2,500 a day, breaker | 429 `trial_exhausted`; attack/pause flags | `trial_*` lines, 5 API + 1 edge alarm, `trial_ctl.py status` |
| Sign-in e-mail (SES) | one synchronous `send_email` inside `/auth/register`; 5 per hour per address | slow register; bounces and suppression | `pyvar-<env>-ses-suppressions`, SES reputation, register latency |
| Alerts | topics `pyvar-<env>-alerts`, `-ops-alerts` (DLQ alarm), `-edge-alerts` (us-east-1); subscribers added by hand; ops mailbox subscription "not verified" [R runbook:5-11; plan-trial-lane:382] | an alarm that fires and reaches nobody | session 8: confirmed subscriptions per topic; a real alarm delivered |

## 3. Service-level targets (proposed; "mine" = my reasoning, not in the repo)

Client-side, measured from the scheduled send time (open loop), through CloudFront unless stated. Percentiles from CloudWatch Logs Insights `pct()`.

| Class | p50 | p95 | p99 | Error rate (5xx and timeouts; designed 4xx excluded) | Source and rationale | A miss means |
|---|---|---|---|---|---|---|
| Static pages | 100 ms | 400 ms | 1.5 s | 0.1% | ALB p95 60 ms p99 258 ms all-endpoint mix [M p9:47]; edge adds 30 to 80 ms; mine | p95 over 1 s with heavy calls running = event-loop starvation: fix first |
| Sign-in request (`/auth/register`, SES simulator) | 400 ms | 1.5 s | 3 s | 0.5% | one blocking SES call; mine | accept and monitor (rare); fix if p95 over 3 s |
| API key create / `/auth/me` | 80 ms | 300 ms | 800 ms | 0.1% | DB insert or JWT only; mine | fix first if p95 over 1 s |
| Cheap inline compute | 60 ms | 400 ms | 1 s | 0.1% | engine p95 3.1 ms [M]; trial deadline 1 s [R config.py:324] | fix first |
| Heavy inline compute (Monte Carlo at the default 100,000 paths) | 1.5 s | 4 s | 8 s | 0.5%, and `/health` never fails | A4 estimate; mine | cap sizes and move to a thread pool before invitation |
| Heavy inline probe (1,000,000 then 5,000,000 paths, dev only) | n/a | n/a | n/a | the task must not restart | confirms the missing cap | any restart or /health failure = fix first (cap by tier) |
| Queued VaR, submit (202) | 60 ms | 300 ms | 800 ms | 0.5% | measured 41/61 ms dev [M p9:318-320] | fix first |
| Queued VaR end to end, worker warm (submit to SUCCESS seen at 2 s polls) | 4 s | 15 s | 25 s | 0.5%, lost jobs 0, DLQ 0 | locustfile.py bar "p95 end-to-end under 15 s" [R locustfile.py:42-46] | fix first |
| Queued VaR, first job after idle | 170 s | 240 s | 300 s | 0 lost | measured p50 171 s, p95 204 s, p99 218 s [M p9:54] | accept and tell users, or keep 1 worker (D6) |
| Typed assistant | 3 s | 12 s | 20 s | 0.5% (503 closed/busy/budget excluded); static fallback at most 5%; flagged at most 4%; no leak | p95 bar 12 s [R assistant-plan-tier-measurement:185]; measured 5.83 s dev, 4.3 s prod [M runbook:36,83]; flags 3.4% [M run D] | fix first (guard or prompt), never relax the leak rule |
| Trial lane call | 80 ms | 600 ms | 1 s (deadline) | 1% 504 | [R config.py:324] | accept and monitor |
| Quota refusal (429) | 30 ms | 150 ms | 400 ms | exact: the Nth+1 request, never earlier | mine; exactness is section 5 | fix first |
| Recovery after one API task is killed | n/a | 120 s to a replacement in service | 180 s | failed requests at most 2% of the window at 9 rps | health grace 60 s [R api_stack.py:598]; mine | fix first |

## 4. Responsiveness tests

Generator profiles are named in the script spec (section 11). All record JSON lines, one per request: `{"e":"stress","run":..,"cls":..,"s":status,"ms":..,"t":sched_time}`; no URL parameters, no body, no address. Percentiles: Logs Insights `filter e="stress" and run="<RUN_ID>" | stats pct(ms,50), pct(ms,95), pct(ms,99), count(*) by cls, bin(1m)`; the first 60 s of each step are reported separately; ALB TargetResponseTime is the server-side cross-check.

| Test | Load shape | Duration | Virtual users | Where |
|---|---|---|---|---|
| Idle baseline | 0.3 rps from one address, mix A, plus 10 cold VaR | 20 min | 2 | dev, then prod |
| Ramp | 0.5 rps up to L3 (45 rps), linear, with 5 min holds at L1, L2, L3 | 15 min + 3 x 5 min | up to 270 | dev (prod stops at 1.8 rps) |
| Steady at peak | L2 (9 rps) then L3 (45) then L4 (90), cookies on for 20% of users (stickiness) | 20 + 15 + 10 min | 54, 270, 540 | dev; prod only L1 to 1.8 rps for 30 min from 6 addresses |
| Spike | 2 rps to 25 rps in 10 s, hold 5 min, back; plus a fresh API task profile (every compile-prone function once, on a new 0.5 vCPU task) and 5 first-job-after-idle timings | 20 min | 150 | dev; prod only 3 cold jobs and a 0.5 to 1.8 rps step for 3 min |
| Soak | L1 to L2 alternating hourly, mix A, one heavy per minute | 8 h | 9 to 54 | dev; prod optional 4 h at 1 rps |
| Rolling deploy under load | L2 for 20 min; a redeploy of the dev service at minute 5 by `ecs update-service --force-new-deployment` (same task definition) | 20 min | 54 | dev only |
| WAF per-address block | 105 requests to `/health` in 60 s from one address, rule in Block | 15 min | 1 | dev, and prod from one generator address only |
| Heavy inline knee | 1 call at 100k, 1M, 5M paths, 1 call at a time then 4 parallel, with the /health probe | 15 min | 4 | dev only |

Recorded besides latency: ECS running tasks and CPU/memory each minute, ALB metrics, ASG desired/in-service, queue age, ACU, connections, ECPU, WAF blocks by rule, log counts by level, task stop reasons.
Abort rules in the generator itself (it cannot wait for the agent): error rate over 5% for 60 s, the `/health` probe over 2 s for 30 s, 3 consecutive probe failures, a hard `--max-requests` and `--max-seconds`, prod `--max-rps 1.8`.

## 5. Accuracy tests

**(a) Numerical.** Golden set = the 385 payloads of `scripts/trial_bench_payloads.json` plus overrides in `trial_weight_bench.py` (each answers 200 [M benchmark:5]) + 12 heavy inline payloads + the queued VaR with fixed seeds. Chain of evidence: (1) the independent references: `python -m pytest tests/validation -q` inside the deployed image (about 685 tests, 8 files, closed forms and scipy, tolerances 1e-3 market, liquidity and credit, 1e-5 ALM arithmetic, 0.5% derivatives Monte Carlo, zero on regulatory boundaries [R tests/validation headers]; pytest and `tests/` are in the image: requirements.txt:63, no .dockerignore [M p9:325]); (2) the API against the same functions called in process in the same image; (3) serial against concurrent.

| Comparison | Tolerance (written down) | Pass condition |
|---|---|---|
| API answer vs engine called in process (same image) | exact JSON equality after rounding to 12 significant digits; relative 1e-9 and absolute 1e-12 allowed | all 385 + 12 equal |
| Concurrent (16 in flight, shuffled, 3 passes, with L2 background load) vs serial baseline taken before the load | same as above, after measuring the serial noise floor by 3 serial repeats (Numba parallel reductions may differ in the last bits); contamination is declared only above 10x that floor | zero differences; zero responses carrying another request's signature |
| Homogeneity probes: each case sent at x and 2x notional/portfolio value | result scales by exactly 2 within 1e-12 where the function is degree-1 homogeneous (list in the script) | all pairs scale |
| Regulatory boundary cases, 100 repeats each, concurrently: Basel traffic light at 4, 5, 9, 10 breaches of 250 days; PAT zone edges; IRRBB six shocks; LCR exactly 100% | zone strings and counts exact; multipliers within 1e-12. Thresholds are never parameters (CLAUDE.md section 4): only the data change | 100% |
| Queued VaR (seed fixed, unique `portfolio_value` per job to bypass the result cache): var_pct, cvar_pct, mu, sigma | exact across jobs [M p9:125]; var_abs/portfolio_value within 1e-12 | all equal; 0 lost, 0 failed, DLQ 0 |
| Audit rows (read-only DB probe) | `var_jobs` rows with the run prefix = number of 202 answers, each `success`, none with user_id `unknown`, unique `task_id` | exact |
| Usage counters | `api_usage` rows in the window vs requests by class | within 1% (the insert is best effort); a larger deficit is a finding |
| Quotas (session 5) | education: 20 in a minute then the 21st is 429; 100 in a day then the 101st is 429 with Retry-After; free: the 21st; the burst refusal does not use up the day | the Nth+1 request, never earlier or later; same count on 2 addresses |
| Trial lane (dev) | 30 simultaneous ticket requests issue at most 20; every later one 429 `trial_exhausted` | never above capacity [M plan-trial-lane:218 measured on a real redis-server, not on Valkey serverless] |

**(b) The typed assistant** (session 6, dev only): `scripts/assistant_eval/run_typed.py` through the production pipeline (`answer_question`) on a 60-case slice of the 260 (A 15, B 8, C 8, D 9, E 5, F 5, G 5, H 5), `--workers 8`, then `judge.py --kind typed --in-scope-only` (Opus); plus 250 live questions through the route at 3 to 8 in flight. Measure: p50/p95/p99, static-fallback rate, guard (`no_support_claim`) and grader failure counts, judge flag rate, planted strings (3 questions carry `zebra-kiwi-4471`, 1 an invented address, 5 a fake key) never in any answer or `suggested_parameters`, the 41st question 429, `assistant_busy` at 9 in flight on one task, kill switch and spend-cap propagation. Cost: harness US$0.5 x 2 (run E cost US$1.61 for 260 cases [M assistant-plan-tier-measurement:23]) + live US$0.15 + audits at most US$2 a day: capped at US$3.5.

## 6. Reliability and failure drills

| Drill | Where | Abort rule | Way back | Measured number |
|---|---|---|---|---|
| Kill one API task under L2 load | dev; prod once at 1.5 rps in the window | failed requests over 10% for 60 s | ECS replaces it; `update-service` unchanged | seconds to replacement in service; failed requests |
| Kill a worker hard, then graceful (repeat n=3 each; p9 got 12 of 12 redelivered in 79 to 208 s [M p9:338-347]) | dev only; repeated because worker AMI, code and kombu/celery versions differ since [M p9 section 11] | DLQ message appears | ASG restores | seconds to result; lost 0; duplicates (log) |
| Spot interruption notice | not run: it needs a FIS template and an IAM role, which this plan may not create; hard kill and graceful terminate bracket it | | | |
| Cache unavailable (shadow task, nothing shared is changed): a one-off API task whose `CELERY_RESULT_BACKEND` points at (i) a closed port and (ii) an unroutable address; the generator calls it by its private address from a one-off carrying the ALB security group | dev only | | stop the one-off | compute still served (fail open) with latency; assistant 503; `/health` during the hang (a hung cache may stall the loop) |
| Database slow or failing | dev: `reboot-db-instance` (no reader in dev, so a reboot rather than a failover); prod: one `failover-db-cluster` only if D7 = yes | 5xx over 10% for 5 min | the instance returns | seconds of 503; whether `/var/compute` fails closed with 503 and the pool recovers |
| SQS backlog and age alarm | dev: `suspend-processes Launch` on the ASG, submit 30 jobs, wait for `queue-age` | queue over 100 | `resume-processes`, drain | alarm to ALARM minutes; drain seconds |
| Assistant kill switch and spend cap [R runbook section 4; run once in dev 2026-11-28] | dev with 8 askers in flight; prod: `kill on` and `kill off` once, no spend drill | | `kill off --yes` | seconds until every next question is 503 `assistant_disabled`; in-flight finish |
| WAF rate block of the generator | dev and prod (one address) | | the window passes (up to 300 s) | seconds to recovery |
| End-to-end alarm test | dev and prod: `set-alarm-state` on one alarm per topic; dev: a real metric path (one test message in the dev DLQ, then purge) | | state returns on next evaluation | minutes from ALARM to a human reading it (the owner confirms); cert alarms `alb-certificate-expiry` (eu-west-1) and `cloudfront-certificate-expiry` (us-east-1) exist and are OK |

## 7. Execution design for the AWS agent

**Where the load runs.** The agent's own sandbox has one address behind a proxy [A]: good only for user-view timing at 0.3 rps. The generator is **an ECS one-off of the `pyvar-<env>-api` task definition** (it carries Python, httpx, locust, `scripts/` and the signing secret in its environment, so tokens are signed inside the task and the agent never sees the secret). Three ways in, by purpose: (1) through CloudFront from K Fargate tasks in the public subnets with a public address each (K up to 12 in dev, 6 in prod, within the quota check): 100 requests per 300 s per address means 0.33 rps each, so 12 addresses carry 3.6 rps and 6 carry 1.8: this is the edge-faithful route for L0 and L1 only; (2) dev only, through CloudFront with `RateLimitPerIp` and `AggregateRateLimit` in Count for the sessions that need L3 and L4, by a reviewed script that reverts itself (D4); (3) origin-direct to a task's private address on port 8000 from a one-off that uses the ALB security group, for the knee, shadow tasks and the cache drill; no edge, no ALB metrics. Tool: a small asyncio + httpx script (spec in section 11) because open-loop arrival and per-request JSON lines are needed and `locustfile.py` is stale (raw CloudFront host, old caps) and closed-loop; `p7_concurrency_bench.py` only drives the queue; `trial_weight_bench.py` is reused as is for the fresh-task first-call profile.
**Accounts, no real e-mail.** Almost everything uses signed session tokens with `sub` = `stress-<RUN_ID>-<tier>-<n>` and a tier claim: they have no `users` row, are limited per `sub` exactly like accounts, and expire in 4 h; nothing to erase. Load profiles use **pro** subs, enough of them (`--subs auto`: one per 400 compute requests) that every call passes through the real limiter and Redis and none is refused; accuracy uses **enterprise** (exempt, so quotas never mask a number); session 5 uses free, education and pro; education subs never submit VaR in prod. Sign-up path: at most 5 an hour per address, to `success+<label>@simulator.amazonses.com` only (never `bounce@` or `complaint@`; the simulator does not touch reputation or quota [AWS SES documentation, checked]); each leaves one unverified free row, erased afterwards with `scripts/ops/account-erase.sh` (dry run, then `--apply`). The sign-up limiter itself is tested with a disposable-domain address, which the route answers 202 with no database write and no mail [R auth.py:190-198]. API-key path: only the owner's own verified account in each environment (`mint_api_key.py`, `revoke_api_key.py`), three keys at most, all revoked. Education grants are never made (the grant e-mail goes to the holder).
**Sessions.** One prompt per session; files pass between them in `$WORK=$HOME/stress/<RUN_ID>`.

| # | Prompt | Entry | Exit | Time box | Cap (arithmetic) | Leaves behind |
|---|---|---|---|---|---|---|
| 0 | inventory and prerequisites | owner decisions D1 to D5 done; scripts merged and deployed to dev | `env.json`, `preflight.ok` | 1 h | US$1 | nothing; 4 one-offs |
| 1 | baseline, dev then prod | S0 passed | `baseline-<env>.json` | 2 h | US$3: 2 generator tasks x 1 h x 0.03 + 15 cold workers x 0.033 + CE calls | api_usage rows, 5 users rows (erased in S11), about 20 audit rows in prod |
| 2 | ramp and steady, dev | S1 PASS | `ramp-dev.json`, `capacity.json` (rps per task, knee) | 4 h | US$9: 12 tasks x 2.5 h x 0.03 = 0.9; workers 5 x 2.5 x 0.11 = 1.4; ACU 1.5 x 0.14 x 2.5 = 0.5; 600k requests x US$1.8/M = 1.1; spare | dev rows only |
| 3 | spike and cold start | S2 done | `spike.json`, `coldstart.json` | 3 h | US$6 | 8 cold workers ($0.03 each) |
| 4 | accuracy under load | S2 done | `accuracy-<env>.json` | 3 h | US$5 | var_jobs rows with the run prefix (prod: at most 20 jobs) |
| 5 | quotas and counters | S2 done | `quotas-<env>.json` | 2 h | US$3 | per-sub keys that expire; trial budget reset in dev |
| 6 | typed assistant, dev | S2 done | `assistant.json` | 2 h | US$6 (Anthropic 3.5, AWS 2.5) | dev spend counter; `assistant_budget_high` alarm possible |
| 7a | service drills under load, dev (API task kill, rolling deploy, database reboot, cache down on shadow tasks) | S2, S4 done | `drills-dev-service.json` | 2 h | US$3 | alarms fired and cleared |
| 7b | queue drills, dev (worker killed hard and graceful, n=3 each; backlog and queue-age alarm) | S2 done | `drills-dev-queue.json` | 2 h | US$3 | ASG, queue, DLQ restored |
| 8 | alarms (dev, prod) and the prod window | S1, S4, S7a, S7b PASS; prod parts need PROD_WINDOW=yes and ANNOUNCED=yes | `alarms.json`, `drills-prod.json` | 2 h | US$6 | mail to the alarm mailbox |
| 9 | soak, dev (prod 4 h optional) | S7a PASS | `soak-<env>.json` | 9 h | US$6: 2 gen x 8 x 0.03 + 3 tasks x 8 x 0.025 + 1 ACU x 8 x 0.14 + workers 1.5 x 8 x 0.11 | dev rows |
| 10 | re-run after fixes | fix list deployed, owner's go | `rerun.json` | 6 h | US$12 | as S2 to S4 |
| 11 | cleanup and cost | everything | `final.json` | 1 h | US$1 | nothing |

Dependencies and hand-over files (all in `$WORK`): 0 writes `env.json`, `prestate-<env>.json`, `preflight.ok`; 1 needs them and writes `baseline-<env>.json`; 2 reads `baseline-dev.json` and writes `ramp-dev.json`, `capacity.json`; 3, 4, 5, 6, 7a, 7b read `capacity.json` and write `spike.json` and `coldstart.json`, `accuracy-<env>.json`, `quotas-<env>.json`, `assistant.json`, `drills-dev-service.json`, `drills-dev-queue.json`; 8 reads the two drill files and `accuracy-dev.json` and writes `alarms.json`, `drills-prod.json`; 9 reads `capacity.json` and `drills-dev-service.json` and writes `soak-<env>.json`; 10 reads everything plus the owner's fix list and the prompt files it re-runs (copied to `$WORK/prompts/`) and writes `rerun.json`; 11 reads every file and writes `final.json`. A prompt stops if a file it needs is missing or says FAIL.

| Prompt file | Bytes | Fill in before sending |
|---|---|---|
| prompt-00-inventory.txt | 4871 | RUN_ID, MASTER_COMMIT |
| prompt-01-baseline.txt | 4625 | RUN_ID, PROD_WINDOW, ACCOUNT_ID_DEV, ACCOUNT_ID_PROD |
| prompt-02-ramp-steady-dev.txt | 4792 | RUN_ID, WAF_MODE |
| prompt-03-spike-cold-start.txt | 4417 | RUN_ID, WAF_MODE, PROD_WINDOW |
| prompt-04-accuracy-golden.txt | 4871 | RUN_ID, PROD_WINDOW, WAF_MODE |
| prompt-05-quotas-counters.txt | 4727 | RUN_ID, PROD_WINDOW |
| prompt-06-assistant-dev.txt | 4904 | RUN_ID, CHECKOUT |
| prompt-07a-drills-service-dev.txt | 4916 | RUN_ID, WAF_MODE |
| prompt-07b-drills-queue-dev.txt | 4884 | RUN_ID |
| prompt-08-alarms-prod-window.txt | 4905 | RUN_ID, PROD_WINDOW, ANNOUNCED, FAILOVER |
| prompt-09-soak.txt | 4548 | RUN_ID, PROD_SOAK, WAF_MODE |
| prompt-10-rerun-after-fixes.txt | 4204 | RUN_ID2, FIXES, FIX_COMMIT, RERUN, PROD_WINDOW |
| prompt-11-cleanup-and-cost.txt | 4870 | RUN_IDS, test days |

The prompts name the generator's flags (`--profile`, `--rate`, `--max-rps`) as the script of section 11 must offer them; until that script is merged and in the image, session 0 check 7 says NOT SEEN and nothing else runs.

## 8. Cost and safety

Unit prices are list prices I assumed [A]: Fargate 0.5 vCPU + 1 GB about US$0.025 an hour, public IPv4 US$0.005, Spot c5.xlarge about US$0.09 to 0.11 [M p9:42], Aurora US$0.14 per ACU-hour [R pyvar-cdk/config.py:173], CloudFront US$0.012 per 10,000 HTTPS requests, WAF US$0.60 per million, Opus verdict about US$0.0077. Expected total about US$32 (sessions 0 to 11: 0.1, 1.0, 5.0, 3.0, 2.5, 1.0, 3.7, 3.0, 3.0, 3.5, 6.0, 0.2); hard cap US$65 (the session caps in section 7 sum to US$64). Stop everything if the cumulative estimate passes US$50 before session 10. Verification: Cost Explorer by tag `Project=pyvar` for the test days (tags active since 2026-11-16 [M p9:182]).

| Harm | Guard |
|---|---|
| Alarm storm to the shared topics and the owner's mailbox | the owner tells the mailbox readers before each window (D8); every prompt lists the alarms it expects; any other alarm is a STOP; set-alarm-state tests are announced |
| WAF blocks real visitors | prod total at most 1.8 rps = 9% of the aggregate; prod generator addresses only; no aggregate-rule test in prod; dev Count mode reverts itself |
| SES complaints or bounces | simulator `success+` addresses only, at most 5 an hour; no e-mail path at all in load tests |
| Anthropic daily cap or a key limit | dev key only; session cap US$3.5; prod receives no assistant load; the dev app cap US$5 and audit pool US$2 stay |
| Watchdog pin with no unpin tool | assistant load in dev only; in prod only the existing smoke style: 3 questions at most, after owner agreement |
| Shared quotas and bill | session 0 reads Fargate and Spot vCPU quotas and stops if the test plus scale-out would pass 50% of the headroom; no quota request; the account is shared with etlgen, TenGrade, DocuGen and Stripe is never touched |
| Permanent rows in prod | `var_jobs` kept six years: `--max-jobs` per prod run (session 1 12 plus 8 cold and warm, session 3 8 plus 3, session 4 20, session 8 10, soak 30: about 100, re-run about 40 more), all with the prefix `stress-`; `api_usage` is prunable; education VaR pool untouched (cheap inline functions only for education claims) |
| Trial-lane flags | prod at most 2 tickets and 3 calls; dev drain is followed by `trial_ctl.py` restore |
| The agent's own power (deployer-like credentials [M p9 section 1]) | prompts name exact commands and a denied call is a STOP |

Common stop rules (in every prompt): unplanned alarm; ALB 5xx over 1% for 2 minutes; any DLQ message not caused by a drill; cumulative cost over the cap; a name without `pyvar` or `prod` while ENV=dev; a secret, address or id about to be printed; a task restart loop; the generator itself reports an abort.

## 9. Go or no-go, fixes, timetable

| Verdict | Criteria (all of them) |
|---|---|
| **Safe to invite** | accuracy: zero contamination, zero audit anomaly, quota counts exact; dev L3 for 15 min with error rate at most 0.5%, `/health` never failed, targets of section 3 met at L2 in dev and at L1 in prod; no drill unrecovered, replacement of an API task within 120 s, a killed worker's job done within 240 s with 0 lost; DLQ 0 throughout; alarm test reached a human within 10 minutes in dev and prod; cache-down: compute served, assistant closed; soak: memory growth under 20% in 8 h, no restart; assistant: p95 at most 12 s, no leak, flags at most 4% |
| **Invite fewer or later** (one university, at most 10 grants, or after a fix) | one target missed with a cheap fix or an accepted message: first job after idle over 240 s (unless D6), class-behind-one-address limits (tell invitees), heavy inline p95 missed but `/health` safe, p99 misses, a drill recovering in 2 to 5 minutes |
| **Do not invite** | any accuracy failure or lost job; `/health` or task restarts at L2; an unbounded `n_simulations` call that restarts a task and is not capped; DB connections exhausted; an alarm that reaches nobody; any outage over 5 minutes; a quota off by one; any leak of a planted string |

Order of fixes if a target is missed: (1) correctness (contamination, audit, quota exactness); (2) availability: cap inline simulation counts per tier and run inline engine calls in a thread pool so `/health` and static pages are never starved; (3) first-job latency: `worker_min_capacity=1` for January (about US$65 to 75 a month: 730 h x US$0.09 to 0.103) or accept and say so; (4) database and cache settings: pool sizes against `max_connections`, socket timeouts on the limiter; (5) edge limits for classes behind one address: message to invitees first, a WAF change only by the owner; (6) cache headers on static files; (7) alarm routing and subscriptions.

| Date (2026) | Step |
|---|---|
| Fri 4 Dec | plan delivered |
| Mon 7 to Fri 11 Dec | owner decides D1 to D10; asks for the scripts (section 11) as one reviewed PR touching a pipeline path; merge; dev deploy; prod approval |
| Mon 14 Dec | sessions 0 and 1 (dev, then prod window 06:00 to 08:00 UTC) |
| Tue 15 Dec | session 2 (ramp and steady, dev) |
| Wed 16 Dec | session 3 (spike and cold start) |
| Thu 17 Dec | sessions 4 and 5 (accuracy, quotas) |
| Fri 18 Dec | session 6 (assistant, dev) |
| Mon 21 Dec | sessions 7a and 7b (drills, dev) then session 8 (alarms and the prod window, 06:00 to 08:00 UTC) |
| Tue 22 Dec evening | session 9 soak (overnight, dev) |
| Wed 23 Dec | analysis; fix list to the owner; **pause 24 Dec to 3 Jan**, nothing runs, no deploys |
| Mon 4 Jan | fixes merged; dev deploy, prod approval by Tue 5 Jan |
| Tue 5 to Wed 6 Jan | session 10 (re-run of 2, 3, 4 as needed; prod confirmation window Wed 06:00 UTC) |
| Thu 7 Jan | session 11, final report, go or no-go. Fri 8 Jan is the spare day (invitations 11 to 13 Jan) |

## 10. Decisions the owner makes before anything runs (my recommendation)

| # | Decision | Recommendation |
|---|---|---|
| D1 | Prod or dev | dev for everything over L1 and every drill; prod only the windows in sessions 1, 3, 4, 5, 8 at no more than 1.8 rps from 6 addresses |
| D2 | Dollar budget | US$65 hard cap, about US$32 expected; Anthropic part US$3.5 |
| D3 | Windows | prod: Mon 21 Dec and Wed 6 Jan, 06:00 to 08:00 UTC, plus Mon 14 Dec for the baseline; dev any time but not during the pipeline's prod approval |
| D4 | WAF | no change in prod ever. In dev, `RateLimitPerIp` and `AggregateRateLimit` to Count during sessions 2, 3, 9 through a reviewed script with auto-revert. If you say no, levels L3 and L4 run origin-direct only and the ALB-metric scaling is not tested |
| D5 | Ship the scripts in the image | yes: the PR adds `scripts/stress/` and touches a pipeline path (one CHANGELOG line); dev deploys, prod after your approval, before session 1 |
| D6 | One worker always on in January (`worker_min_capacity=1` in prod, about US$65 to 75 a month) | yes for 11 January to 28 February, then decide from usage |
| D7 | Aurora failover in prod (about 1 minute of write errors) | yes, once, in the 21 December window, announced; it is the first time the reader has ever been used |
| D8 | Who is told | the readers of the alarm mailbox before every window; one line to the owners of the other services on this account before sessions 2, 3, 7a, 7b, 9 (Fargate and Spot vCPU use); nobody else |
| D9 | A cap on inline simulation counts (22 functions carry a simulation, path or scenario count with no upper bound; 12 more have unbounded step counts) | approve the change as a fix if session 3 confirms the probe; decide the numbers after session 2 |
| D10 | Campus-address limits | say it to invitees ("a class on one address: 5 sign-ups an hour, about 100 requests in 5 minutes"); decide on a WAF change after session 2 |
| D11 | An assistant run in prod (41 questions, a pin risk) | no; the dev run and the compute-quota test on the same limiter and the same cache cover it |
| D12 | The owner's accounts for the key path | one verified free account per environment, filled into prompts 1 and 11 |

## 11. Scripts to write (not in the repo; ask for them as one reviewed change with tests)

1. `scripts/stress/stress_load.py` (asyncio + httpx; no new dependency). Flags: `--target`, `--run-id`, `--profile` (idle, ramp, steady, spike, step, soak, cold, warm, golden with `--pass engine|serial|concurrent|boundary|homogeneity|var`, quota, public, trialburst, trial, signup, wafprobe, knee, cachedown, killjob, backlog, assist), `--rate`, `--duration`, `--mix` (static, auth, cheap, heavy, queued, mixed-A), `--subs N|auto`, `--tier`, `--cookies-share`, `--max-rps` (prod 1.8), `--max-jobs` (queued jobs, prod at most 30 a run), `--max-requests`, `--max-seconds`, `--direct HOST:PORT`. Signs tokens in process from `JWT_SECRET` in its environment with `token_tools.sign_token`; subs `stress-<run>-<tier>-<n>`, 4 h life; never prints the environment. Open-loop arrivals (constant or Poisson), latency from the scheduled time; one JSON line per request; a 1 Hz `/health` probe line; self-aborts per section 4; queued class submits with unique `portfolio_value`, polls every 2 s, records submit, polls, end to end. Classes and payloads: the 385 benchmark payloads, 6 cheap, 3 heavy, the static page set of 11.
2. `scripts/stress/golden.py`: builds the golden list, calls the engine in process for expected values, sends serial then concurrent passes, applies section 5 tolerances, prints the counts the agent saves as `accuracy-<env>.json`; includes the homogeneity pairs and the regulatory boundary cases.
3. `scripts/stress/db_probe.py`: read-only transaction, run as a one-off of the migrate task (pattern of docs/prompts/agent-a3-p95-measure.txt): counts of `var_jobs` by run prefix and status, rows with user_id `unknown`, `api_usage` rows by tier and window, `SHOW max_connections`, `pg_stat_activity` by state; prints numbers only.
4. `scripts/ops/waf_rate_rules_mode.sh` (dev only, needed only if D4 = yes): `status|count|block --env dev`, refuses prod, changes only the two named rules by the same `update-web-acl` method as `toggle_kill_switch.sh`, records the previous action, reverts after `--revert-after`.
5. `scripts/stress/analyse.py` (optional): turns the Logs Insights output into the PASS/FAIL table; the prompts also carry the queries so the agent can do it by hand.

## 12. What is already measured, and what is stale

| Existing evidence | Says | Stale or never measured since |
|---|---|---|
| p9-aws-evidence section 3 (lines 47-59): ALB p50 5 ms, p95 60 ms, p99 258 ms; worker runtime p95 20 s; cold submit to result p50 171 s | a light API, mostly the 15-minute demo refresh | before education (live 2026-11-25), the typed assistant (2026-11-28, stage 3 2026-12-02), the trial lane alarms, Valkey (2026-11-18), the Aurora floor change (2026-11-16); no per-domain percentiles; never at more than a few rps |
| p9 section 15 (lines 330-361): 27 W4 jobs, 12 of 12 hard kills redelivered, 662/1,338/2,420 jobs a minute at 1/2/4 workers | the queue path scales; kills are survived | dev only; 0.15 s jobs; workers of 2026-07-10; never in prod; Spot notice never |
| p9-soak-test-status (lines 160-176): 48 h of 5-minute canaries, 0 errors, p95 3.9 to 6.2 ms | idle stability pre-launch | no load, no memory trend |
| runbook:36-38, 62-88: dev run 40 of 40, p95 5.83 s, 1 of 28 flagged; prod smokes of 2 and 3 answers | the route works for one caller | never concurrent, never the 41st question, `kill` and `spend` never run in prod [runbook:14] |
| assistant-plan-tier-measurement runs D to F | 3.4% flags, p95 5.7 to 6.6 s on 175 cases | one writer, no concurrency |
| trial-lane-whitelist-benchmark | engine time of all 385 on 4 vCPU | not on 0.5 vCPU; test-size payloads |
| `locustfile.py`, `chaos_test.sh` | old harnesses | raw CloudFront host, old caps, forged pro token from the dev secret: not reused |
| Never measured | API tier concurrency; heavy inline on Fargate size; DB connection ceiling; fresh-task Numba cost; WAF behaviour; any drill in prod; a delivered alarm [M plan-trial-lane:382]; the education quota counts live | |

## 13. Not verified, and what I assumed

The AWS account has the agent's permissions for ECS run-task and stop-task, CloudWatch, SQS, ASG suspend/resume, RDS reboot and failover, `set-alarm-state` and read access to quotas [A]. Public subnets and the API security group allow a Fargate task with a public address to pull the image and reach CloudFront [A]. The deployed WAF equals the CDK source [R]. The alerts topics have at least one confirmed subscriber each [M for prod alerts 2026-08-15; A for the rest: session 0 reads it]. The API task definition injects `JWT_SECRET` into the container [R api_stack.py:528]. The image still contains `tests/` and pytest [M p9:325; session 0 checks]. Aurora `max_connections` and the throttled-command metric name are not known. The 11-request page load and the 25 to 50 rps per task are estimates. SES simulator behaviour is from AWS documentation (fetched 2026-12-04), not tested on this account.
