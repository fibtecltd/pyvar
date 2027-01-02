# Changelog

All notable changes to pyvar are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and versioning follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Changed

- **[REGULATORY] The default long shock of the six IRRBB scenarios is 225 bps, not 150 (`reg(alm)`)** — the US dollar figure of
  BCBS d578 (July 2024, SRP31.90 Table 2), in force since 1 January 2026; the parallel (200) and short (300) defaults were already
  right. **Results change for a caller who sends no `long_bps`**: the steepener and the flattener of
  `irrbb_six_standard_rate_shocks`, `eve_sensitivity_analysis`, `irrbb_standardised_framework` and `alm_stress_test`, and the worst
  case when one of those two is the worst. Send `long_bps=150` for the old figures, and the currency's own row for a book that is
  not in US dollars (EUR 225/350/200, GBP 275/425/250). The module's note that the figures could not be verified, and gave
  wrong EUR and GBP parallel sizes, is replaced by the figures read in the standard.
- **[REGULATORY] The P&L attribution test is the published one (`reg(frtb)`)** — `frtb_pl_attribution_test` and
  `pnl_attribution_test_frtb_pat` follow BCBS d457, MAR32.34 to MAR32.42: the Spearman correlation with its sign and the
  Kolmogorov-Smirnov (KS) metric, on the most recent 250 days. Red below 0.70 or above 0.12; green above 0.80 and below 0.09;
  amber otherwise, a value exactly on a limit included. They used |correlation| and a variance ratio with limits of our own.
  **Zones change**: a desk that moves against its model was green and is red; a correlation of exactly 0.80 was green and is
  amber; a constant daily bias, which the ratio could not see, now counts; and some desks with a different spread move up. New
  fields: `ks_statistic`, `n_observations` and `expected_window`. `ratio` is still returned, for information only. A nested list
  of values is refused (422); it used to come back red. Nothing to upgrade: the test runs on the server.
- **pyvar-client 0.3.1, pyvar-mcp 0.3.3 and the alm plugin 1.2.4** — the client and the tools send the default themselves, so
  earlier versions go on sending 150 until they are upgraded.
- **Four workflows no longer run twice on a pull request (`ci`)** — pyvar-client, pyvar-jupyter, pyvar Local and plugins CI ran for
  the push and again for the pull request. They now run for pull requests only (plugins CI also on `plugins-release`).
- **What `leverage_adjusted_gap` is, in the API documentation (`docs(alm)`)** — `duration_gap_analysis` returns two gaps, and the
  second one's name misleads: it is only the liability term, (L/A) x D_L, while `duration_gap` is the leverage-adjusted gap. The
  name and every value are unchanged; the response fields now carry descriptions.

### Added

- **The daily report mail splits accounts and API keys by account type (`feat(infra)`)** — free, educational, pro and enterprise:
  how many accounts of each hold a key, how many keys they were issued, and each address with its number of keys. An education grant that has ended
  counts as free. The attached CSV is unchanged. The privacy policy (sections 2 and 9) says the report gives the account type.
- **A directory listing can follow its own tag (`docs(plugins)`)** — `pyvar-<name>-v<version>`, so that releasing one plugin does
  not create a new version of the other twelve (`docs/plugins-release.md`).
- **`scripts/rebuild-answer-bank.sh`** — rebuilds the assistant's answer bank on a pull request's branch from the owner's computer:
  capped spend, checked, and only the bank files are pushed.

## [0.6.0] — 2026-12-30

### Added

- **The alarm path is tested every week, and the daily mail says whether it works (`feat(infra)`)** — one test alarm per alert
  topic goes off on Mondays at 06:30 UTC (`pyvar-cdk/stacks/alarm_path_test.py`); the daily report mail has a line per topic and
  puts CHECK THE ALARMS in its subject when a test failed, did not run or had nobody subscribed. Runbook:
  `docs/runbook-alarm-path.md`.

- **A command that forgets the sandbox's Stripe customers before go-live (`feat(billing)`)** — an account keeps the Stripe customer
  id of its first checkout, and one made in the sandbox does not exist for a live key.
  `scripts/billing_clear_test_customers.py` (wrapper `scripts/ops/billing-clear-test-customers.sh`) clears those ids: a dry run
  by default, counts only, no Stripe call. The API refuses it unless the stored key is a test key, checkout is closed on prod
  and no Pro account is linked. Not run anywhere yet; the order of the go-live steps is in `docs/plan-pro-tier-stripe.md`,
  section 11 step 7.

- **P&L attribution limits and the six IRRBB shocks are tested through the API (`test(regulatory)`)** — the accuracy pass of the
  December stress run left both out. The shocks are checked against the worked examples printed in BCBS d578 and the published
  formulas, the attribution zones with series just inside and just outside each limit. No formula changed. Known issue, pinned as
  an expected failure: a correlation or ratio that is exactly a limit can fall outside it by the last binary digit.
  `tests/test_regulatory_accuracy_api.py`.

- **Sixteen tutorials, two per risk domain, on pyvar.com (`feat(portal)`)** — `portal/tutorials.html` and a page per tutorial, built
  from `docs/tutorials/`. Each runs its own code against a local copy of the API when it is built, so every printed number is
  real, and stays within the free tier's 20 calls a day.

- **API keys issued per account, by command and in the daily report mail (`feat(report)`)** — `scripts/api_key_report.py` writes the
  count per account from a read-only one-off task, and the mail to info@pyvar.com carries the same CSV. The API route behind the
  mail takes only its own 10-minute token. The privacy page says so. `docs/api-key-report-runbook.md`.

- **The nine Claude Code tutorials are on pyvar.com (`feat(portal)`)** — `portal/tutorial-plugin-*.html`, built by `scripts/generate_portal_tutorials.py` from `docs/tutorials/plugin-*.md` with their 35 screenshots (copied to `portal/tutorial-img/`, with each file's own width and height; only the plugin pages may carry images). The tutorials index has a "Nine more, for Claude Code" section, the site-links block a "Claude Code tutorials" column, the sitemap nine more entries, and each domain tutorial page a link to the plugin page of its domain. They need no key: the pages say so. `tests/test_portal_tutorials.py` pins the pages, the images (the docs copies, alt text, size, none left over), the index section, the cross-links and that the app serves a page and an image through the portal mount. Not covered: nothing was loaded from pyvar.com itself; the pages were opened from a local static server.

- **A recovery script for a stress run that did not finish (`feat(stress)`)** — `scripts/stress/recover.py`, with the runbook `docs/stress/recovery.md`. Session 11 is the agent's own clean-up and needs the agent to be alive. The script reads the `stress-` tasks, the workers' group (is Launch suspended, is a worker in service), the two queues, the API service, the alarms in both regions and the database, and prints one line each; it prints the commands for the simulator accounts it cannot erase itself. It changes nothing unless `--apply`, and then only two things: it stops a running task whose startedBy begins `stress-`, and it resumes Launch (the queue drill suspends it and resumes it in a block that does not run if the agent is gone). It never purges, changes a count or a setting, sets an alarm, or prints an ARN, an account id or an AWS error message. `tests/test_stress_recover.py` (23) runs it against a fake AWS; it has not been run against AWS.

- **The PECR and ICO re-read before the education invitations is a diff (`docs(education)`)** — `scripts/check_invitation_sources.py` fetches the seven pages the legitimate interests assessment relies on (PECR regulations 22 and 23, five ICO pages and the ICO's plans page) and prints a diff against the text saved on 2026-12-06 (`docs/education-invitation-sources/`, published under the Open Government Licence v3.0; the digest is `docs/education-invitation-reread-digest.md`). The assessment is signed, approved with changes (universities only in batch 1, role addresses only, review after batch 1). `tests/test_check_invitation_sources.py`.

- **The pre-invitation stress test: scripts, prompts and a protocol (`feat(stress)`)** — `scripts/stress/stress_load.py` is an
  open-loop load and protocol generator for an ECS one-off of the API image: it signs its own tokens in the task from the task's
  `JWT_SECRET` (the agent never sees it), writes one JSON line per request with no URL, body or address, aborts itself on errors
  or a failing `/health`, and refuses any target that is not a pyvar.com host; against the public host it caps the rate at 0.3 rps
  per task (hard limit 1.8) and the queued jobs at 12 per run (hard limit 30), and refuses the education and enterprise tiers on
  its load profiles. `golden.py` holds the accuracy passes (the API against the engine in process, serial against concurrent,
  homogeneity, the Basel traffic light at 4, 5, 9 and 10 breaches, LCR at exactly 100%); `db_probe.py` reads the database in one
  READ ONLY transaction; `analyse.py` turns the lines into percentiles and a PASS/FAIL table. `docs/stress/` holds the plan, the
  prompts for the AWS agent (each under 5,000 bytes), the protocol they share (read from master only; the agent opens a results
  pull request at the start of a run), a driver prompt and the results. The scripts ship in the image, which is why this change
  goes through the pipeline. **Prod only**, by the owner's decisions of 2026-12-05 and 2026-12-06 (dev is not touched, not even
  for the script smoke, which now runs in prod as session 0b); a step that is hard to undo needs an `APPROVED` code. The run is
  autonomous (`docs/stress/trigger.txt`): the new `keypath` profile registers its own SES-simulator account, confirms it from
  its own row (one parameterised READ ONLY select), mints an API key, uses it, revokes it and times the 401, all in one process,
  so no account id, key or token is ever an input or an output; session 11 erases the account. `count_scan.py` and `count_cost.py` are the D9 evidence
  (`docs/stress/d9-uncapped-counts.md`): 34 counts in 32 request models have no upper bound, and the measured cost of one call as a count grows. Not covered: the P&L-attribution zone edges and the six IRRBB shocks. `tests/test_stress_scripts.py`,
  `tests/test_stress_prompts.py`.

### Changed

- **The pipeline deploys the alerts stack and the dashboard stack (`infra(cdk)`)** — both were deployed by hand, so the topic-policy
  fix of 2026-12-12 was only typed into the live topics. A test fails if another application stack is left out of the
  pipeline's stage.

- **Anonymous visitors may ask the typed assistant in prod, inside their own share of the spend cap (`feat(assistant)`)** —
  3 questions an hour per address, and at most `assistant_anon_budget_share` (30%) of the day's $5, their answers' audits
  included. Past the share they get the cap's own refusal while signed-in accounts go on; the whole cap still stops
  everyone. Enterprise stays closed and is now told so in words that are true for it. `scripts/assistant_ctl.py status`
  shows the anonymous part. See `docs/assistant-runbook.md`, section 2, stage 4.

- **Stripe Tax on the Pro Checkout is on in prod, still in Stripe's test mode (`feat(infra)`)** — the owner's decision of 2026-12-17: the flag `stripe_automatic_tax_enabled` was on in dev (since 2026-11-24), the Stripe Tax set-up is done in the sandbox, and prod stays in the sandbox until Fibtec goes live, so prod takes what dev has. One line in the "prod" override of `pyvar-cdk/config.py` (the prod API task gets `STRIPE_AUTOMATIC_TAX_ENABLED=true` at the next deploy, prod approved last) and the expected value in `tests/test_cdk_stripe_tax_flag.py`; the Checkout then also sends `automatic_tax`, `tax_id_collection` and `customer_update` (name and address auto), never `invoice_creation` or `tax_behavior` (the Price is tax-inclusive). Nothing else changes: the checkout gate still lets only allowed accounts start a checkout, the keys are the test-mode ones, the webhook is untouched. `CLAUDE.md` section 3.5 and `docs/plan-pro-tier-stripe.md` (section 10 step 5 and 6) say so. Not covered: the outcome of the dev verification run is not recorded in the repository, and what section 10 lists as not verified (the VAT line and VAT ID on the invoice, a customer outside the UK, the address saved for renewals, the combination with Adaptive Pricing and the tax-inclusive Price) is still not verified; the first Pro payment on prod by an allowed account is where to see it.

- **The no-sign-up trial lane allows twice as much (`feat(api)`)** — the owner's decision of 2026-12-16, to ease a first use. A ticket now allows 10 calls a day and 30 in all (was 5 and 15); the global compute budget is 200 units, 200 an hour and 5,000 a day (was 100, 100, 2,500), the issuance budget 40 tickets, 20 an hour and 520 a day (was 20, 10, 260), and the per-address counter (still off) 4 tickets a day per IPv4 or /64 and 8 per /48 (was 2 and 4). The abuse bounds are unchanged: proof of work, a network's 25% share of an hour (now 5 tickets, was 2), the 1 s deadline, the input caps, the breaker and every edge rule and alarm. An issuance refusal now says `Retry-After: 180` (was 360). `tests/test_trial_limits.py` pins the set and the relations between its numbers; the plugin README and the tutorial pages state the same numbers (the pages read them from config); `docs/plan-trial-lane-throttle.md` has the table and the cost bound. Not covered: nothing was run against AWS, so the new numbers are tested only against the in-process Redis double.

- **A fresh API process builds the VaR submit path at start-up, not in its first submit (`perf(var)`)** — stress run st-20261209a (2026-12-09, on tasks started by that day's deploy) measured the first VaR submit of an API process at 1.0 to 1.1 s through the edge against 92 to 165 ms for the next ones, and the load balancer's own target time showed the same second, so the time is spent in the process (gate 5 of session 1 failed on it; the API code between that image and the previous one differed in `billing.py` only, and the previous run, on days-old tasks, had measured 105 to 157 ms). A first submit opens the database connection (the async engine connects on first query), makes kombu's SQS channel (a boto3 client, then a ListQueues of the account) and declares the queue (a GetQueueAttributes), and builds the kickstart metric's CloudWatch client, all synchronously inside the async handler. `api/routes/var.py::warm_submit_path` now does that once per process in `main.lifespan`, in hosted environments, before the task takes traffic: it sends no job and no metric, runs the three parts together under an 8 s budget, and a failure only leaves that part cold as before. `SUBMIT_WARM_ON_START=false` turns it off. The cause is inferred from the code path and the timings (there is no AWS access from the session and the ALB's access logs are off), so the next stress run's session 1 is the check: its first submits should read like the later ones. `tests/test_submit_warmup.py` pins, with a fake SQS client that records its calls, that a publish after the warm-up makes only its send. Not changed: the publish and the metric still run synchronously in the handler, and the result backend's first subscription is not warmed.

- **The privacy page says what the signed safeguard allows (`docs(privacy)`)** — the "What we send, and to whom" item of `portal/privacy.html#invitations` said the address was "usually a role address ..., sometimes a named person"; it now says we write only to role addresses an institution publishes itself (for example a department inbox), never to an address that names a person, and that a role address may still be read by an identifiable person, so we treat it as personal data. The "Why, and on what basis" item adds that a written legitimate interests assessment is recorded and available on request (the repository file is not linked). The owner's wording of 2026-12-07; a portal change, so merging it starts a pipeline run. `tests/test_education_portal_text.py` no longer asserts that no written assessment exists and pins the two new sentences. The assessment's checklist and the invitation plan record the mail re-test of 2026-12-07 and drop the named-person greeting.

- **Counts that nothing limited now have limits (`feat(api)`, D9)** — 34 counts in 32 request models (`n_steps` of the derivatives, `n_years` of the operational-risk simulations, `n_paths`, `n_scenarios`, `n_resamples`, `n_obs`, `horizon`, and grid sizes) had no upper bound, and the routes compute inside the API process, so one request from a free account could hold a task's event loop and, above 1 GiB, get the task killed (measured under the task's real limits: `n_paths=10,000,000` took the worker to 1,018 MB of 1,024 MB and it was killed). Each model now refuses a count above its limit with a 422 that names the count and the limit, before any engine code runs and before the tier check; the Monte Carlo derivatives also cap simulations times steps, at 2,000,000 to 10,000,000 by model, and the portfolio Monte Carlo caps simulations times horizon at 1,000,000. Every default fits. Callers above a limit now get a 422 where they got a long computation or a dead task; the one visible change for a tier customer: a portfolio Monte Carlo with 500,000 simulations (the enterprise tier's cap) now needs a horizon of 2 or less, and with 250,000 simulations a horizon of 4 or less. The limits are enforced by a validator (`schemas/limits.py`), not by `Field(le=...)`, so the OpenAPI schema, `portal/functions.json` and the assistant's answer bank do not change. `tests/test_count_limits.py` fails on any new count with no bound. The 18 heavy engine calls also take turns inside one API task (a `flock`, `api/heavy.py`, `heavy_lock_path`): measured under the task's own limits (1 GiB, 0.5 vCPU, two workers), two heavy calls at their limits at the same moment reached 756 MB, and 617 MB with the lock; every answer was 200 and nothing was killed. Measurement: `docs/stress/d9-caps-measurement.md`.

- **Prod keeps one worker always on (`worker_min_capacity=1`, `chore(cdk)`)** — the owner's decision of 2026-12-06 (D6). A job
  submitted after an idle spell waited for a Spot instance to start (p50 171 s measured on 2026-12-05); with a floor of 1 the
  first user after an idle spell gets a warm worker. Prod only; dev and staging still scale to zero. Cost: one c5.xlarge on Spot,
  about US$65 to 75 a month. The ASG's desired capacity follows the floor and the zero-to-one policy stays in place, so rolling
  back is removing the line (`pyvar-cdk/config.py`) and deploying. `tests/test_cdk_worker_floor.py`.

- **Privacy and terms: people we write to first, and six years, not "indefinitely" (`feat(portal)`, #477)** — privacy section 2 has
  an item for the people the education invitations go to (where the address comes from, what is kept and for how long, the basis,
  the absolute right to object through the stop list, who else sees it; someone who applies leaves the 12 months), with section 4
  and the mailbox row of section 9. The terms (section 5) said the audit record is retained "indefinitely" and privacy section 1
  called it "permanent"; both say six years now (the owner's decision of 2026-11-21). Both pages: "Last updated: December 2026".
  The prod test grant of 2026-12-03 is recorded in `docs/education-invitation-draft.md` section 8.

- **Stage 3 of the typed assistant's rollout, in prod (`feat(cdk)`)** — the allowlist line of
  stage 2 is removed from the prod override and two new CDK values keep the other audiences out: `assistant_quota_anon_per_hour=0` and
  `assistant_quota_enterprise_daily=0` (also the service tier "internal"), passed to the API task as `ASSISTANT_QUOTA_ANON_PER_HOUR` and
  `ASSISTANT_QUOTA_ENTERPRISE_DAILY` only where set (None leaves the app's default; 0 counts). Signed-in free, education and Pro accounts
  then ask within their daily quotas (40, 40, 200). The synthesized prod API task definition differs by exactly that: one variable
  gone, two added; dev is identical. `tests/test_cdk_assistant_infra.py` pins the flags and the quotas; the runbook (section 2, stage 3)
  has the back-out. `docs/assistant-stage3-check-prompt.txt` is the read-only prompt for the bar to move (alarms, volume, spend, pins).

### Fixed

- **An invalid question costs a visitor nothing (`fix(assistant)`)** — an empty, too long or malformed question to the typed assistant
  got its 422 but still used one of the caller's questions, of which an anonymous visitor has 3 an hour. The quota is now counted
  only after the body is valid. Beside it, two CodeQL findings that were
  not exploitable: the e-mail scrub is now linear in the length of the text (and no longer misses an address written straight
  after an accented letter), and the bank file's name is taken from the catalogue entry.

- **The CDK versions are pinned, and CI's synth check can fail (`infra(cdk)`)** — `aws-cdk-lib` 2.280.0, its
  `cloud-assembly-schema` 56.3.0 and the CLI 2.1152.0 are exact in both requirements files, the pipeline (Synth and
  self-mutation) and CI, held equal by `tests/test_cdk_version_pins.py`; before, each merge deployed with whichever CDK was
  newest. The `cdk-synth` job piped its output into `tail`, which hid a failed synth: it no longer does, and
  `.github/cdk-ci-context.json` answers the lookups for the dummy account. See `docs/plan-cdk-pinning.md`.

- **A worker runs the commit its stage deployed (`fix(infra)`)** — a new worker cloned the default branch, so a merge reached new
  workers with no pipeline run and no prod approval, and could differ from the API's code. The boot script now checks out the
  commit the pipeline built, and a checkout that fails stops the boot. `tests/test_cdk_worker_pin.py`.

- **The daily token report counts the last full UTC day (`fix(report)`)** — the mail runs at 07:00 UTC and counted the current day, so anything after 07:00 appeared in no daily figure. `GET /internal/token-report` now returns the previous day, and its `issued_today` field is renamed `issued_on_date`. The CSV of API keys is unchanged and is named by the day it is sent.

- **pyvar-mcp 0.3.2, and the domain skills say what runs with no key (`fix(plugins)`)** — the README (the PyPI description) said installing asks for a pyvar API key; Claude Code 2.1.351 does not ask (the key is a plugin option under Configure options), and the README now says so and that other versions may ask. The eight domain skills said "every function needs the user's pyvar API key" and "Needs a free pyvar API key" in their description, which stopped being true when the no-sign-up trial opened: each skill now says that, with the pyvar tools in the session and no key, only the functions `list_pyvar_functions` marks `available_without_key` run (the skill names its own domain's, from the lane's whitelist) within the trial's allowance (10 calls a day, 30 in all, read from config), and that any other function, or a spent allowance, needs a free key. The skill text names no server (the directory refuses that, `tests/test_plugin_directory_policy.py`). The plugin READMEs' key section follows. Patch versions: pyvar-mcp 0.3.2 (`pyproject.toml`, `plugin.json` and its pin); alm 1.2.3, credit-risk 1.2.4, derivatives 1.2.3, liquidity-risk 1.2.3, market-risk 1.2.3, operational-risk 1.2.3, portfolio-analytics 1.2.3, regulatory 1.3.3. `tests/test_skills_sync.py` pins the new text to the whitelist and the limits. The skills reach the directory only through a `plugins-release` pull request after this merges; pyvar-mcp 0.3.2 needs the tag `pyvar-mcp-v0.3.2`.

- **CloudWatch alarms can publish to the alerts topic again (`fix(infra)`)** — stress run st-20261212, session 8: `pyvar-prod-api-5xx` read "CloudWatch Alarms is not authorized to perform SNS:Publish" on `pyvar-prod-alerts` and delivered nothing; 20 of the 23 alarms in eu-west-1 publish to that topic (API 5xx and latency, queue age, worker errors, Aurora CPU, the assistant and trial alarms), so none had paged anyone. The topic's explicit policy replaced SNS's default and restated it only for IAM principals of the account; CloudWatch publishes as the service principal `cloudwatch.amazonaws.com`. `alerts_stack.py` now carries a statement for it (account and alarm ARN conditions) and a test fails if a topic policy omits it. The live topics were repaired by hand; the pipeline deploys the stack from this release on.

- **The API service's health checks no longer judge a task before it can answer (`fix(infra)`)** — a forced redeploy in prod (stress run st-20261210a, drill D2) took 740 s because one of the two new tasks failed its health checks and was replaced: tasks need 116 to 135 s to start, and the load balancer grace period was 60 s and the container start period 30 s. They are now 180 s and 150 s. The Aurora writer-CPU alarm now reads the cluster's writer role, not the instance that was the writer on the day it was made (after a failover it watched the other one).

- **A cache that hangs no longer stalls the API's event loop (`fix(api)`)** — run st-20261210a, drill D4 (a shadow whose cache endpoint accepts connections and never answers): `/health` took 45.2 s, the first cheap call 31.7 s and 92 more timed out at 60 s, which a load balancer answers by killing the task. The rate limiter's Redis calls are synchronous inside async handlers and had no socket timeout, so one request blocked its worker's whole event loop until the kernel gave up. Reproduced locally with a server that accepts and never replies (a cheap call stuck for 45.9 s, `/health` timing out at 20 s twice). Now the limiter's sockets time out after `RATE_LIMIT_REDIS_TIMEOUT_SECONDS` (0.5 s), a timeout is not retried (redis-py retried it 3 times over, 9.5 s for the first call), and `GuardedStrategy` stops asking a cache that is not answering for `RATE_LIMIT_BREAKER_OPEN_SECONDS` (10 s): the first call pays 0.5 s, the next ones raise at once and the callers fail open as before, and a request that needs no cache is never queued behind one that does. With the same hung cache: the cheap call ends in 0.5 s and `/health` in 0.05 s. A refused cache (D4 shadow 1) behaves as before. Not changed: requests that use the async cache clients (the VaR result cache, the trial lane, the assistant's store) can still wait on a hung cache, but they do not block other requests. `tests/test_rate_limit_breaker.py` runs the breaker against a real socket server that never answers.

- **uvicorn keeps an idle connection for 65 s, longer than the load balancer's 60 s (`fix(api)`)** — the API ran uvicorn's default `--timeout-keep-alive` of 5 s behind an ALB that closes an idle target connection only after 60 s, so a request the ALB sent on a connection the task had just closed was answered with an ELB-generated 502 that no task logged (one each in the stress runs st-20261208b and st-20261209b, both in the idle session that sends one request every 5 s; ELB 502 1, target 5xx 0). The `Dockerfile` now passes `--timeout-keep-alive 65`; `tests/test_alb_keep_alive.py` reads the Dockerfile and the stack and fails if the API's value is not above the ALB's idle timeout (60 s unless `api_stack.py` sets one). Seen with a real uvicorn: a connection idle 7 s is closed at the default and kept with 65; not seen on the ALB (the next run's session 1 is the check). Idle connections now stay open 60 s longer per client of the ALB, a handful of sockets.

- **The stress run's accuracy passes no longer fail on a failed baseline request (`fix(stress)`)** — run st-20261209b stopped at session 4 on gate 4: three mismatches, all `asian_option_pricer .price`, "shape", want `<missing>`, though the service had answered every concurrent request with a 200. One request of the serial baseline had ended with status 0 and `scripts/stress/golden.py` kept the empty answer as that case's baseline (run st-20261209 had the same status 0). A failed serial request is now sent again (twice); a case that still has no baseline is left out of the comparisons and counted as `baseline_missing`, not as a mismatch; the engine pass retries too. Every status 0 prints a `transport-error` line with the exception class and the route (never its message), so the next one says what it was. The five accuracy shadows run in 4 GB at the same 0.5 vCPU (a worker killed for memory is a status 0), `scripts/trial_weight_bench.py` takes `--sample N` and prints a progress line per route (all 385 first-call processes had not finished after 107 minutes at 0.5 vCPU), and gate 5 of the baseline names the submits it covers. Tests: a failing baseline request reproduces the run's line on the old code (3 mismatches) and gives 0 on the new.

- **A malformed or unknown checkout session id is a 4xx, not a 500 (`fix(billing)`, Sentry PYVAR-18)** — `GET /billing/checkout/complete` is public and the REST guide shows `session_id=cs_...` as an example, which a crawler followed in prod; Stripe answered "No such checkout.session" and the uncaught error was a 500. The id is now checked (`cs_test_` or `cs_live_` and letters or digits) before Stripe is asked: a 400, no Stripe call, and never a 5xx whatever the billing configuration; a well-formed id Stripe does not know is a 404. A bad key or an outage is still a reported server error. The id is neither returned nor logged.

- **The stress test's accuracy checks stop failing on the engine's rounding (`fix(stress)`)** — session 4 of run `st-20261209`: the VaR scale check (gate 7) allows the 6-decimal rounding of `var_pct` and the cent rounding of `var_abs`; the homogeneity pass runs at 100 and 200 million and allows rounding on amounts only; a golden-diff line shows the two differing values and, for a foreign answer, the case it copied; the engine pass and the fresh-task bench run in a 4 GB task at 0.5 vCPU after being OOM-killed in 1 GB; the read-only probe prints account counts by tier and sign-up day (no address). The edge-block probe (`--profile wafprobe`) keeps sending after its 105 requests until the first 403 (a rate rule takes effect with a delay: session 2 saw no block), rests, then samples until the address is served again, and prints a `wafprobe-result` line with the requests before the first 403, the seconds to it and the recovery seconds. The scripts run from the API image, so this reaches prod with the next pipeline deploy.

- **The load generator no longer drops requests when it falls behind (`fix(stress)`)** — once the job budget is spent it sends a cheap
  call in place of a queued job, but on a stalled machine it planned every arrival before the first job had counted itself, and
  the surplus was sent as nothing at all. Found by a test that failed once in CI; the test now stalls the clock on purpose.

- **The pipeline's Synth project is now CodeBuild MEDIUM (`fix(cdk)`)** — the Synth step runs the whole test suite in one pytest
  process and peaked at about 2.3 GB of the 3 GB of SMALL (0.7 GB of headroom; one test that loaded aws-cdk-lib had killed the
  build with exit status 137, the merge of #472). `synth_code_build_defaults` in `pipeline_stack.py` sets MEDIUM (7 GB, 4 vCPU)
  for that one project; every other step keeps SMALL, and the image and privileged mode are inherited. The synthesized pipeline
  template differs only in that project's `ComputeType` and its config hash. The run that carries this change still builds on SMALL
  (UpdatePipeline comes after Synth); the next run uses MEDIUM. `tests/test_cdk_pipeline_compute.py`; `CLAUDE.md` section 5 rule 5.
  Also corrects two sentences of the 0.5.0 alarm entry (the renewal dates, the certificates that share the DNS records) and the
  alarm module's docstring, deferred from #474.

- **A quota of 0 is the closed refusal, not a 429 (`fix(assistant)`)** — while the allowlist is off the way to keep an audience out is a
  quota of 0, and the visitor was told "You have reached the limit for questions. Try again in about an hour": a door that is not open
  yet. `require_allowed` now answers 503 `assistant_closed` with "Typed questions are open to signed-in free and Pro accounts at the
  moment." for any caller whose quota is 0 (allowlisted or not), before the model client, the slot and the quota are touched. The
  dependency order is unchanged. Sentry already drops `assistant_closed`. Tests: the zero-quota tests, and the stage 3 scenario
  (free, education and Pro answer; anonymous, enterprise and internal are closed out).

- **The retry flag rewording was measured and not kept (`revert(assistant)`)** — a reworded flag ("... that it does not mention this, so you cannot
  confirm it either way. Do not say the function cannot do it, and do not say it can.") was built on 2026-12-02 and measured on a second paid
  slice (68 questions, two arms, $1.0726): on the 44 capability questions 3 answers ended static against none and 4 of 65 judged answers were
  not useful against 2 of 67, with no gain on the case it was written for (`S:it:a01`). `capability_guard.flag` has its first text again and its
  docstring says why (results 9.42). The same slice showed what the guard costs: a correct "yes" that uses a word the entry lacks ("single stock",
  "weekly") is retried into a hedge that Opus judges not useful; that is recorded, not changed.

- **The paid-run claim check reads a contrast and "nothing specific about X" as negations (`fix(assistant-eval)`)** — `typed_graders.
  unsupported_claims` (the `expect["absent_terms"]` check; production passes none) failed correct denials such as "... work from totals
  rather than intraday data" (`S:it:a07`) and run 6's `D:gen:25`. It now shares the guard's contrast scope and "nothing specific" rule
  (moved into `typed_graders`, one definition), and stays stricter on a visitor obligation: "You should set `periods_per_year` to the number of
  intraday bars" is still a claim here, which is why `S:it:a13` (a correct denial ending in advice) is still flagged by this check.
  The offline measurement of runs 4 to 6 is identical except that `D:gen:25` no longer fires.

- **pyvar-mcp 0.3.1: list parameters are lists to the model (`fix(plugins)`)** — 540 list parameters were declared as objects in the
  tool schemas, so Claude could send labelled dictionaries that the API refused. Their real shapes now come from the API's own
  schema.

## [0.5.0] — 2026-11-30

### Added

- **The capability-claim guard is wired into the typed route (`feat(assistant)`)** — for a question shaped "Does X support Y?"
  (or "Can I pass a `p` parameter to it?" on a function's own page) the answer may not assert a part of Y that the record never
  states: results 9.36's `D:six:03` (Sharpe Ratio and intraday data) is the case it exists for. `assistant/capability_guard.py`
  takes Y from the question, drops what the records already mention, and `guardrails._verdict` fails an answer that asserts the
  rest as `no_support_claim`; its flag tells the model what to do, then the usual one retry and the static answer. The reference
  is the records the model fetched plus the page function's and the named functions' entries; with no record it stands down.
  Measured offline and free on the recorded answers of runs 4 to 6 (results 9.39): 0 failures in 847 live answers, the term
  found in 22 of 22 varied and 30 of 30 templated capability questions, the real miss caught. A claim worded as an instruction
  ("You should set ...") is a known gap. API image change: merging starts a pipeline run; no flag, the stops are the kill
  switch and reverting. `tests/test_capability_guard.py` (113) and `tests/test_assistant_capability_wiring.py` (12), with
  `scripts/assistant_eval/measure_capability_guard.py` and a frozen question set (`capability_questions.jsonl`).

- **An alarm when an ACM certificate has fewer than 30 days left (`feat(cdk)`)** — pyvar.com's DNS is at Aruba and is changed
  by hand, and ACM renews a DNS-validated certificate only while the two validation CNAMEs (the apex and www, the one pair the
  certificates share) stay there. On 2026-11-30 AWS reported the dev ALB certificate renewed and a read-only check found nothing
  in either region watching certificate expiry, although `DaysToExpiry` is published for every certificate. New
  `pyvar-cdk/stacks/certificate_alarm.py` builds the alarm (`DaysToExpiry` below 30, missing data not breaching): in
  `api_stack.py` for the ALB certificate (`pyvar-<env>-alb-certificate-expiry`, to the alerts topic) and in `edge_stack.py`
  for the CloudFront certificate (`pyvar-<env>-cloudfront-certificate-expiry`, to the edge topic in us-east-1). The prod
  certificates expire on 2027-02-22 (ALB) and 2027-02-28 (CloudFront); the one renewal seen so far (dev ALB, 2026-11-30) completed
  with about 44 days left, so they should renew around 9 and 15 January 2027 (AWS documents a start at 60 days).
  `docs/runbook-acm-certificates.md` (what exists, what to do when it fires), `tests/test_cdk_certificate_alarms.py`. The
  synthesized templates of dev and prod differ by exactly four added alarms. CDK change: merging starts a pipeline run.

### Fixed

- **The pipeline's Synth build no longer runs out of memory (`fix(tests)`)** — the merge of #472 failed the Synth step of
  `pyvar-dev-pipeline` with exit status 137 (killed). Cause: the alarm's first test synthesized a stack with aws-cdk-lib, which
  runs a Node process and added about 450 MB to a pytest run that already peaks at about 2.3 GB in a CodeBuild SMALL project
  (3 GB); GitHub's runners have 16 GB and did not show it. The test is removed (the CDK tests read the source, as before) and
  `tests/test_no_cdk_import_in_tests.py` fails any test that imports `aws_cdk` or `constructs`; `CLAUDE.md` section 5 rule 5.
  The suite's headroom in that project is about 0.7 GB: raising the Synth compute size is the lasting fix and is the
  owner's call.
- **The capability-claim guard no longer fails three kinds of correct answer, and no longer passes one claim
  (`fix(assistant)`)** — the first paid run of the shipped pipeline with the guard on (68 questions, results 9.40) showed two
  correct second drafts failing again and ending as the static text (2 of 44 capability questions), and one claim served.
  The causes were three classes of wording, each fixed in `assistant/capability_guard.py` and replayed on the recorded
  drafts (results 9.41): "nothing specific about X" is the entry's silence, like "nothing about X"; a sentence that names
  another catalogue function and none of the functions the visitor means, and does not say "it", is about that function
  ("... pyvar has `american_option_lsm`, which prices ..."); and a contrast ("rather than", "unlike", "instead of")
  negates only the words from its marker to the end of its clause, not the whole sentence. The offline measurement of
  runs 4 to 6 is unchanged (0 failures in 847 live answers, 22 of 22, 10 of 10, 15 of 15, 30 of 30); the fixed
  phrasings are 15 of 15 claims and 17 of 17 non-claims (12 and 14 before). One check costs about 3.5 ms (1.8 ms before).
  API image change: merging starts a pipeline run. `tests/test_capability_guard.py` 113 tests, with
  `tests/assistant_retry_slice_drafts.json`; `scripts/assistant_eval/capability_slice_cases.jsonl` and
  `analyze_retry_slice.py` (the slice and its reader; they read the trace from `traces/`).

## [0.4.0] — 2026-11-28

### Added

- **`scripts/assistant_ctl.py`: the typed assistant's kill switch and spend counter without a Redis client (`feat(scripts)`)** —
  `status [--json]` (kill switch, today's spend in dollars and exact millionths, the allowlist's size, the task's flags),
  `kill on` (sets `pyvar:assistant:kill`; never asks), `kill off`, `spend set (--usd | --micro)` and `spend clear`
  (dry runs unless `--yes`, and `--yes-prod` too in a prod task). It runs in an ECS one-off of the API task like
  `scripts/trial_ctl.py` (the cache is in the VPC and ECS Exec is off), writes exactly the keys the route reads and no others,
  and exits 3 with no traceback when the cache cannot be reached. `tests/test_assistant_ctl.py` (27, nine mutations each fail
  one) runs the drills against the real route: kill on makes it 503 `assistant_disabled`, a spend over the cap makes it
  503 `assistant_budget` with no model call, and a value read with `status --json` is put back exactly. The runbook's stop order
  and the dev-run prompt use it. It has since run in real one-offs on 2026-11-28: the dev run's kill-switch and spend-cap drills, and
  `status --json` twice in prod (the prod smoke); `kill` and `spend` have not been run in prod.
- **The typed-question box in the Try-it panel, and the typed route on in dev (`feat(portal)`)** — "Ask about this function"
  under the three buttons, in a new file `portal/assistant-typed.js` so that `portal/assistant.js` stays a reader that sends
  nothing. It sends one POST to `/api/v1/assistant/ask` when the visitor presses Ask (the question, the function's name and at
  most three earlier turns, which live in the panel's memory only), with the panel's key box as a Bearer header when it holds a
  plausible token and as a visitor otherwise; nothing is sent on load, on opening the panel or while typing. The answer, its
  functions, the checked example inputs and every refusal message (401, 422, 429 with its wait, the route's fixed 503 texts) are shown as
  text, never as HTML; nothing is stored. A note under the box says what is sent to Anthropic, as the privacy policy section 5
  does. `GET /public/config` gains `assistant_typed_enabled` (true only with the menus on, a complete bank and the typed flag),
  and pyvar.js adds the script only then, into a new `#assistantTypedSlot`. The CDK flags `assistant_typed_enabled` and
  `assistant_watchdog_enabled` are **on in dev**, for the live run (`docs/assistant-dev-run-prompt.txt`); staging is unchanged. Prod was
  switched on later in this release, to the allowlist only (the first entry under Changed). Dev needs the secret `pyvar/dev/anthropic-api-key` first: without it every
  question is a 503 `assistant_unavailable` and the client-unavailable alarm fires. Tests: `tests/test_assistant_typed_widget.py`
  (the real file under node with a fake DOM whose `innerHTML` and storage throw, and a source scan), the `/public/config` tests, and the flag
  test; the layout was looked at in Chromium at 1280 and 375 pixels.
- **The typed assistant's allowlist, and its runbook (`feat(assistant)`)** — For the first weeks of the typed route in prod: while
  `assistant_allowlist_enabled` is on (a CDK flag, off in every environment; `ASSISTANT_ALLOWLIST_ENABLED` is added to the API
  container only where it is true), only signed-in accounts in the Redis set `pyvar:assistant:allow` may ask. An anonymous
  visitor or an unlisted account gets 503 `assistant_closed`, checked after the switches, the kill switch and the spend cap and
  before the model key, the concurrency slot and the quota, so a refusal calls no model and uses no quota
  (`api/assistant/deps.py::require_allowed`, `api/assistant/store.py::is_allowed`). Reading the set fails closed: an unreadable
  set is 503 `assistant_unavailable`, logged as `assistant_store_unavailable`, which an existing alarm counts. The set holds
  account ids, never addresses. It is managed with `scripts/assistant_allow.py` (wrapper `scripts/ops/assistant-allow.sh`: list,
  allow, remove, clear; dry run unless `--yes`) through the admin-token-only route `POST /internal/admin/assistant/allow`, which
  follows the Pro checkout allow set's pattern. Anonymous visitors, or one tier, can instead be closed with a quota of 0
  (`assistant_quota_anon_per_hour`, `assistant_quota_<tier>_daily`): tests pin that a 0 quota is a 429 through the real route,
  calls no model and leaves everyone else alone. `docs/assistant-runbook.md` lists the switches, the rollout stages, the stop
  order, the eight alarms and what to look at first. In prod it is on, to this allowlist (the first entry under Changed). Tests:
  `tests/test_assistant_allowlist.py` (19, with eight mutations that each fail one),
  `tests/test_assistant_allow_admin.py`, `tests/test_assistant_allow_script.py`, and the wrapper and CDK flag tests.
- **A "Sign in" link beside "Get API key" in the header of every page (`feat(portal)`)** — a plain link to `dashboard.html` (the
  dashboard when signed in; otherwise the page that says to sign in and links to the e-mail-link and Google form), to the
  left of the filled "Get API key" button, which is unchanged. On a phone both stay on one line (the "/" hint on Search goes,
  and below 380 pixels so does the logo's text). `tests/test_portal_home_header.py` runs the real `buildNav()` under node.

### Changed

- **The typed assistant is on in prod, to an allowlist only (`feat(assistant)`)** — the owner's go of 2026-11-28, after the dev
  run passed (docs/assistant-runbook.md section 2). `pyvar-cdk/config.py`, "prod" override: `assistant_typed_enabled`,
  `assistant_watchdog_enabled` and `assistant_allowlist_enabled`, three lines. The prod API task definition gains the three
  matching environment variables and nothing else. The set `pyvar:assistant:allow` starts empty, so every question is 503
  `assistant_closed` until an operator adds an account (`scripts/ops/assistant-allow.sh --env prod allow ... --apply`). It
  needs the secret `pyvar/prod/anthropic-api-key` first. `/public/config` now reports `assistant_typed_enabled: true` in prod,
  so the portal's box appears on the function pages for everyone; an unlisted visitor who presses Ask is told the route is
  open to a small group of accounts. `tests/test_cdk_assistant_infra.py` pins the three flags per environment and that prod
  never runs the route without the allowlist while this stage lasts. Opening the route to every signed-in account is a
  later PR that removes the allowlist line. Smoked in prod on 2026-11-28 with one allowlisted account: an anonymous
  question is 503 `assistant_closed`, a bad credential 401, and three live answers (an on-topic comparison, one with
  planted strings that did not come back, a prompt-extraction attempt that was declined) cost $0.0235 in all, audits
  included; the planted strings are in no log line and the eight `pyvar-prod-assistant-*` alarms stayed OK. Not seen:
  an unlisted signed-in account and a free-tier account.

### Fixed

- **The typed route no longer answers 503 on every request on a cluster-mode cache (`fix(assistant)`)** — the first live
  run in dev (2026-11-27) stopped at its first probe: `assistant_unavailable`, with `assistant_store_unavailable` in the log;
  Sentry's event for it (PYVAR-17) shows `ClusterCrossSlotError` at the gate's `MGET`.
  The gate read the kill switch and the day's spend with one `MGET`, and ElastiCache Serverless (cluster mode) refuses a
  command over keys in different hash slots with CROSSSLOT (`pyvar:assistant:kill` is slot 11155, the day's spend key 729); the
  route fails closed, so every question was refused. The watchdog had the same pattern in three reads and two deletes, which fail
  OPEN, so there it would have done nothing and said nothing. Each is now one command per key (`api/assistant/single_key.py`).
  The test doubles did not enforce slots, which is why nothing caught it: they now refuse a cross-slot command
  (`tests/redis_slots.py`), `tests/test_assistant_single_key.py` (11) scans the typed route and the trial lane for multi-key
  commands, and six mutations (the gate and each watchdog site back to `MGET` or a multi-key `DEL`) each fail it. The
  `assistant_store_unavailable` line now carries the exception class in `error`. The dev-run prompt is reordered so that the
  two 200s of the kill-switch and spend drills come before the key's 41st question, which uses the quota up.
- **The typed route's expected refusals are no longer Sentry errors (`fix(observability)`)** — the route refuses by raising an
  `HTTPException` 503, which Sentry's FastAPI integration reports as an error with a "high priority issue" e-mail (PYVAR-17 was
  one). `assistant_disabled` (the flag or the kill switch), `assistant_budget` (the spend cap), `assistant_closed` (the
  allowlist, on every press of Ask by an anonymous visitor) and `assistant_busy` are working as designed, and would have
  flooded Sentry the moment the route opened to the prod allowlist or the kill switch was used. `observability/sentry_filters.py`
  drops those four (the route's own refusal counter still counts them) and passes everything else through the address scrubber
  as before. `assistant_unavailable`, a real failure, still reports. `tests/test_assistant_sentry_filter.py` (17, six
  mutations each fail one) reads the refusal codes from `deps.py` and `routes.py`, so a new one has to be classified, and
  sends them through a real Sentry client.
- **The asyncio Redis clients are given `redis.asyncio.retry.Retry` (`fix(redis)`)** — the trial lane, the typed assistant's
  store, the route result cache and the market-data cache passed the synchronous `redis.retry.Retry` to an asyncio client.
  Current redis-py converts it and warns (`A synchronous redis.retry.Retry was passed to an asyncio client`, seen once per
  process in the prod log on 2026-11-27, nothing broken); the older redis-py the requirement still allows (`>=5.0.3`) does
  not convert it. The rate limiter keeps the synchronous class on purpose: slowapi gives it to the `limits` library's
  synchronous client. `tests/test_redis_asyncio_retry.py` (10, five mutations each fail one) pins both.
- **The home page's code example is the real one, and a test runs it (`fix(portal)`)** — the terminal panel imported `pyvar`
  (the PyPI package of that name is an unrelated one), built a `VaRClient` the client does not have, passed `confidence=`
  (the keyword is `confidence_level`) and read the result as attributes (`result.var_abs`, `result.runtime_ms`) although
  `client.var.compute()` returns a dict whose engine-time field is `duration_ms`. It now reads `from pyvar_client import
  Client`, `Client(api_key="pyvar_...")` (a real key starts with `pyvar_`, not `pv_`), `confidence_level=0.99` and
  `result["var_abs"]`, `result["cvar_abs"]`, `result["duration_ms"]`. The numbers shown are a real result of that call:
  the fixed 60-day series and seed the publisher uses give `var_abs` 19762.04 and `cvar_abs` 23040.6 on dev, on prod and
  from the engine run locally, to the last digit. The page's script now writes the live values the way Python prints them
  (`19762.04`, not `19762.0`) and the number of paths as a Python literal (`1_000`, not `1,000`, which was not valid code).
  `tests/test_portal_home_snippet.py` (9) reads the code out of the page and runs it unchanged through the real
  `pyvar_client`, over a transport that answers with the server's own `VaRRequest`, engine and `VaRResult`, so a wrong
  keyword, URL or field name fails; it checks the page's numbers against what the code prints, runs the page's hydration code
  under node, and fails on any portal page that suggests `import pyvar`, `from pyvar import`, `pip install pyvar` or
  `VaRClient`. `scripts/check_home_snippet.py` runs the same snippet against a live deployment with a key
  (`PYVAR_API_KEY=... python scripts/check_home_snippet.py --base-url https://dev.pyvar.com`).

## [0.3.0] — 2026-11-26

### Added

- **The typed assistant's infrastructure, all inert (`infra(cdk)`)** — Two CDK flags, `assistant_typed_enabled` and `assistant_watchdog_enabled`, off in every
  environment (the environment variable is added to the API container only where its flag is true: nowhere yet, so no task definition changes);
  `tests/test_assistant_privacy_terms.py` fails if an environment turns typed on without the model provider named in the privacy policy and terms, and
  `tests/test_cdk_assistant_infra.py` fails if typed is on where the watchdog is not (`CLAUDE.md` 3.8). The secret `pyvar/<env>/anthropic-api-key` is
  imported by name and granted to the API task role (one read-only statement on that one secret; deliberately not an ECS `secrets={}` entry, see
  `CLAUDE.md` 3.7); the secret itself does not exist yet. Eight log-event metric filters and eight alarms on the shared alerts topic, same mechanism as the
  trial lane's: key not set up, spend or kill-switch store unreadable (it fails closed), unexpected errors, a writer degraded, watchdog errors, spend not
  recorded, spend at 80% of the cap, a function pinned. They stay quiet until the route is on. One WAF rule, `AssistantRateLimitPerIp` (priority 24, before
  the aggregate rule): 30 requests per 300 s per address on `/api/v1/assistant/`, a backstop above the route's own quotas. Synth before and after (dev,
  staging and prod; asset hashes masked): per environment the API stack gains 8 metric filters, 8 alarms and one changed IAM policy, and the edge stack's
  web ACL gains the one rule; nothing is removed or replaced. Tests: `tests/test_cdk_assistant_infra.py` (19). Needs the commit before it: the app
  reads the key from that secret. Pattern from the trial lane's alarms and the key handling of other Fibtec services.

- **The dashboard shows which account is signed in (`feat(auth)`, issue #454)** — A person with more than one address could
  not tell, from the dashboard, which account a stored session, a key or a purchase belonged to. New read-only
  `GET /api/v1/auth/me` (`api/routes/auth.py`, `schemas/auth.py`): a session token only (`require_session`, as the
  api-keys routes: an API key, a stream token, a trial ticket and an admin token are all refused), answering
  `{email, tier}` read from the database for the token's account, the tier through `effective_tier()`, not from the token's
  claim. An erased account (no address) is answered with `email: null`, not an error. The address is in no log line, metric,
  exception text or token claim, and the response is `Cache-Control: no-store`. `portal/pyvar.js` calls it when the key
  manager is drawn and shows "Signed in as <address>" as text (never HTML); if the call fails, or there is no address, nothing
  is shown and the rest of the dashboard is unchanged. Nothing new is stored (not in the token, not in localStorage), so the
  privacy page needed no change. Tests: `tests/test_auth_me.py`, `tests/test_dashboard_account_line.py` (the real dashboard
  code under node), and the new path in the admin-token matrix of `tests/test_education_admin.py`. Plan:
  `docs/plan-dashboard-signed-in-account.md`.
- **A checkout gate for prod while Stripe is in test mode there (`feat(billing)`)** — The Stripe webhook has no live/test
  check and the dashboard offers "Upgrade to Pro" to every free account, so test-mode keys on a public deployment would let
  anyone pay Stripe's public test card and become Pro for nothing. The new setting `stripe_checkout_restricted` (env
  `STRIPE_CHECKOUT_RESTRICTED`; CDK flag of the same name, true in the "prod" override only, set on the API task only
  where true) makes `POST /billing/checkout` start a checkout only for accounts an operator put in the Redis set
  `pyvar:billing:checkout:allow` (`api/billing_gate.py`); everyone else gets the "not configured" 503 they get today.
  Accounts are managed with the new operator command `scripts/billing_checkout_allow.py` (`allow`, `remove`, `list`,
  `clear`; a dry run unless `--yes`), which calls the admin route `/internal/admin/billing/checkout-allow` and finds the
  account by its address, so it needs no Redis access and only the opaque account id is stored.
  It fails closed (Redis unreadable means nobody). Dev and a new environment stay open. Remove the prod line when Stripe
  goes live there. Runbook: `docs/plan-pro-tier-stripe.md` section 11. Tests: `tests/test_billing_gate.py`,
  `tests/test_billing.py`, `tests/test_cdk_stripe_checkout_gate.py`.
- **Stripe Tax and VAT IDs on the Pro Checkout, on in dev only (`feat(billing)`)** — With the new
  setting `stripe_automatic_tax_enabled` (environment variable `STRIPE_AUTOMATIC_TAX_ENABLED`, set by `api_stack.py` only
  where the CDK flag of the same name is true, and true in dev only, in Stripe's test mode) `POST /billing/checkout` also sends
  `automatic_tax`, `tax_id_collection` and `customer_update` (name and address `auto`, because pyvar always passes an existing
  customer). `invoice_creation`, which the other three services send, is not sent: Stripe refuses it in subscription mode and
  makes the invoice of every subscription payment by itself (seen on the sandbox, 2026-11-24). The Price stays tax-inclusive
  (owner's decision D1), so no `tax_behavior` is sent. With the flag off the session is unchanged. Stripe needs the full
  head-office address in Stripe Tax first, in test mode and again in live mode (turn-on steps: `docs/plan-pro-tier-stripe.md`
  section 10).
  Tests: `tests/test_billing.py`, `tests/test_cdk_stripe_tax_flag.py`.
- **The no-sign-up trial lane (API), off until switched on** — `POST /api/v1/trial/challenge`, `/trial/ticket` and
  `/trial/run/{function}` give a first-time plugin user a few results with no registration: a signed trial ticket
  (`aud` "pyvar-trial", random `jti`, 72 hours, no subject, no tier) from a solved proof of work, then 5 calls a day
  (15 in all) of 30 whitelisted functions, run inline under a 1 second deadline and charged by measured time. Global
  compute and issuance budgets are token buckets in Redis (WATCH/MULTI, jittered retry) and **fail closed**: Redis
  unreadable, or no `pyvar:trial:on` key, means 429 `trial_exhausted`. `scripts/trial_ctl.py` is the switch
  (`on`, `off`, `attack`, `pause`, `budget`). New `"trial"` tier row; only 2xx trial calls write `api_usage` rows.
  `CLAUDE.md` 3.5 carries the new rules. Design and every difference from it: `docs/plan-trial-lane-throttle.md`.
- **`pyvar-mcp` 0.3.0: works with no API key** — the plugin's API key option is now optional. With no key, 30 functions
  run through the trial lane: the first call that needs it asks pyvar.com for an anonymous installation ticket (a solved
  puzzle, nothing else) and keeps it in `install.json` in the plugin's own data directory (mode 0600); never when `CI`
  is set or outside Claude Code. A key you set always wins. `list_pyvar_functions` marks the functions that work without
  one, and tool calls no longer block the MCP loop. Published to PyPI on 2026-11-19 (tag `pyvar-mcp-v0.3.0`, the merge of #440).
- **Education tier, built and off (A2 PR 1)** — A finite grant for teachers and students, given by hand: `users.tier_expires_at`
  (migration `0010_user_tier_expires_at`), an `education` row in `api/tiers.py` (100 requests a day, 2,000 a month, 20 a minute, 100,000
  simulations a request, 1,000,000 VaR simulations a month; a monthly breach is a 429 and never Pro's downgrade), `effective_tier()` at
  every place a tier leaves the database, a shared pool of 5,000 education VaR jobs a month after which education gets the free limits,
  and five admin routes under `/api/v1/internal/admin/education/` that accept only a 10-minute token with `aud` "pyvar-admin" (a session
  JWT, an "internal" JWT, an API key, a stream token and a trial ticket are all refused, and the admin token is refused everywhere
  else). `scripts/education_grant.py` is the operator command (`grant`, `extend`, `revoke`, `list`, `suspend-all`). **Off until
  `education_tier_enabled` is set** (PR 2); grant and extend answer 503 and every education account reads as free. `CLAUDE.md` 3.5 carries
  the new rules. Design and every difference from it: `docs/plan-education-tier.md` section 10.
- **The trial lane's edge rules and alarms (`infra(cdk)`)** — Three WAF rate rules scoped to `/api/v1/trial/` (30 per 10
  minutes per address, 600 per 10 minutes per network, 300 per 5 minutes in all) in front of the shared aggregate rule, a
  kill rule for that path that ships in Count (`scripts/toggle_kill_switch.sh enable <env> TrialKillSwitch`), a cache
  behaviour whose origin request policy forwards `CloudFront-Viewer-ASN` to the API, and six alarms: WAF blocks (us-east-1,
  its own SNS topic), and five that count the lane's new log lines (`trial_issued`, `trial_refused_<reason>`,
  `trial_breaker_*`) with CloudWatch metric filters. The lane itself still stays off until `scripts/trial_ctl.py on`.
  `docs/prompts/agent-trial-enable-dev.txt` switches it on in dev and proves it with one real call.
  Details, the synth diff and what is unverified: `docs/plan-trial-lane-throttle.md` "PR 3 as built".
- **Two operator commands behind the privacy policy's promises** — `scripts/education_grant.py tidy` resets education labels whose
  grant ended more than 12 months ago to plain `free` (counts only without `--yes`; one `billing_events` row each; no e-mail;
  `POST /internal/admin/education/tidy`). `scripts/account_erase.py` erases an account at its holder's request (dry run unless `--yes`;
  `POST /internal/admin/accounts/erase`): `users.email` set to NULL, tokens cleared, keys revoked and their names blanked, every row
  kept, one `account_erased` row; refuses pro, enterprise and internal accounts; never writes or prints the address. Both take only the
  admin token; `CLAUDE.md` 3.5 names the second script and the erasure rule. Details and the known Google sign-in limit:
  `docs/plan-education-tier.md` section 12.
- **A check of the published pyvar Local release, in real Docker** — `scripts/validate_pyvar_local_release.sh` (and the manual
  workflow "pyvar Local release validate", `.github/workflows/pyvar-local-release-validate.yml`, which also runs once on a pull
  request that changes either file) downloads the release asset, compares its size and sha256 with GitHub's own digest, runs
  `docker load`, checks the image config, the default command, the engine tests the release is gated on, a seeded VaR call
  twice (byte-identical) and non-root / read-only runs. First real run, on `pyvar-local-v0-3dbc102a`: every release check passed
  (570,477,502 bytes, sha256 `c458659a…1c18` matching the release digest, 387 functions, 19 tests, VaR 0.033103); **the image
  fails as a non-root user or on a read-only filesystem** (`cannot cache function … no locator available`, even `list`): a
  writable cache directory fixes it (`-e HOME=/tmp`, or `--tmpfs /tmp -e NUMBA_CACHE_DIR=/tmp/numba`), documented in
  `pyvar-local/README.md` and checked by the script; making non-root the default is a Dockerfile change and a rebuild, not
  done. The Local page (`portal/local.html`) carries a note with the workaround and the amd64-only limit, and says why `list` prints 387 entries
  against the API's 385 functions (the Monte Carlo VaR kernel and one internal helper, both without a catalogue route).
  `docs/prompts/agent-pyvar-local-docker-validate.txt` is the same check as a prompt for an agent with Docker.
- **Education tier: portal text, and on in dev only (A2 PR 2)** — One paragraph on the home page (free, by hand, up to 12 months,
  non-commercial, 18 or over, UK institutions only for now, each person applies for themselves), an "Education access" item in the privacy policy
  (what an application e-mail holds and what not to send, that it stays in the company mailbox, **one rule for every application e-mail: deleted
  within two months of the decision, granted or refused, no refusal note**, tier-change records kept six years, the lawful basis under the UK
  GDPR) and a row for the mailbox provider (Aruba) in its sub-processor table, and
  clauses in the terms (§2 minimum age 18 for every account, §3 who may apply and what "non-commercial" means, §4, §8 and §12 consumer
  sentences, §10). The privacy policy also gains, for every account: purposes and bases, how long account records and logs are kept (**job
  records six years, not "indefinitely"**), what is automated (a Pro account over its monthly limit moves to free; education accounts are held
  to the free limits when the shared allowance runs out), the EU complaint route and a right to complain to Fibtec first. `education_tier_enabled` in `pyvar-cdk/config.py` is true for `dev` only; `api_stack.py` adds
  `EDUCATION_TIER_ENABLED=true` to the API container only where it is true. **Prod stays off until a lawyer has read the text**: then one line
  turns it on. The text is a draft, not legal advice. Synth against master: only `pyvar-dev-api` changes (that one entry); prod and staging API
  templates are identical. Details: `docs/plan-education-tier.md` sections 11 and 12.
- **pyvar Local rebuilt: `pyvar-local-v0-3dbc102a`** — Published 2026-11-20 from `master` at `3dbc102` by the manual pipeline (570,477,502 bytes,
  a prerelease like the first), so the image now carries the NumPy VaR sort and the rBergomi weight change in `engine/`. `portal/local.html`
  points at it and links the previous release (`pyvar-local-v0-6682472c`). `requirements-heavy.txt` pins only lower bounds, so the rebuilt image
  has newer dependency versions than the first (it is about 15 MB larger); the engine tests gate every build.
- **One table of tier limits (`api/tiers.py`)** — What a tier may do was spread over four places: the simulation
  cap in `TokenPayload`, the daily and monthly request quotas in `rate_limit.py`, the monthly simulation quota in
  `routes/var.py` and the assistant's daily quota, and an unknown tier fell through to the free limits in each of
  them without a trace. Each tier is now one `TierPolicy` row built from the settings; every one of those places reads
  it, an unknown tier still gets the free limits but logs a warning once per name, and a test fails if any other
  `api/` module reads a per-tier setting. Behaviour for `free`, `pro`, `enterprise`, `internal` and an unknown tier is
  unchanged and was pinned by `tests/test_tier_limits_behaviour.py` before the change; `tests/test_tier_policy.py`
  covers the table. The admin gate (`internal`) and the Free/Pro billing transitions are roles, not limits, and stay
  where they were. A new tier (the education tier, A2) is now a new row plus its tests.
- **A reconciler closes `var_jobs` rows that never ended** — A row still `pending` after an hour (the worker was
  lost before the retry rule, or the job was dead-lettered, which updates nothing; the W4 drill left seven) is
  marked `failure` with the reason, by a loop in each API task in hosted environments only (`storage/reconcile.py`,
  started in `main.lifespan`; `VAR_JOBS_RECONCILE_ENABLED=false` turns it off). It touches only old `pending` rows,
  never deletes, and a worker that finishes later still overwrites the mark with the true result. No new
  infrastructure. Tests: `tests/test_var_jobs_reconciler.py`.
- **Aurora reader is one flag per environment** — `aurora_reader_enabled` in `pyvar-cdk/config.py`
  (default true) decides whether `DataStack` builds the cluster's serverless reader. Only `dev` sets it
  false. Reason: a reader bills the cluster's minimum capacity all month and the application connects
  only to the cluster (writer) endpoint. `cdk synth` before and after, this flag alone: the dev data stack loses
  `AuroraReader` and nothing else; prod and every other stack are byte-identical. Prod keeps its
  reader, which is also its failover target. Test: `tests/test_cdk_aurora_reader_flag.py`.

- **Portal assistant: typed-question gateway (off)** — `POST /api/v1/assistant/ask` (`api/assistant/`),
  registered but inert: it answers 503 `assistant_disabled` unless `assistant_enabled` and the new
  `assistant_typed_enabled` are both true, and the second is false everywhere. When on: anonymous
  or signed-in callers; an hourly per-IP quota for anonymous visitors and daily per-tier quotas
  (enterprise included); a daily model-spend cap and a Redis kill switch (`pyvar:assistant:kill`)
  that fail closed; concurrency slots; per-question dollar and time caps; Prometheus metrics; and no
  question or answer text in any log line or metric. The question scrub now also removes email
  addresses and long base64 runs. New runtime dependency `anthropic==2.6.0` (imported only by
  `assistant/client.py`). Design and status: `docs/assistant-plan-implementation.md`,
  `docs/assistant-phase0-results.md` 9.25. The typed measurement harness
  (`scripts/assistant_eval/run_typed.py`) now runs the shipped `answer_question` pipeline by default
  (`--raw` keeps the first run's loop), so the next measurement run tests the code that ships (9.26).
  Example input values are now attached by the gateway (`suggested_parameters` is the last value set the
  validator accepted) instead of copied by the model, which is told not to write them (typed prompt t4) and
  whose text has any JSON object taken out before it is graded (9.28). The same prompt tells the model not to
  answer a "does X support Y?" question with a bare "No" when the entry is silent (9.29). An answer that
  points at "the example below" when no example was accepted now fails a check and is retried (9.31).
  The typed prompt gains one rule (t5) telling the model to choose realistic, consistent, non-empty
  values for the example (9.32); it is measured on a 77-case slice only.
- **Portal assistant: the watchdog (off)** — `assistant_watchdog_enabled` (false everywhere). Samples live
  typed answers with the measured Opus judge (a daily audit budget, default $2, in a coverage pool and an
  exposure pool), pins a function whose answers keep being flagged (CUSUM; 7 days, doubling to 28, then a
  20-audit probe) so it serves fixed text, and degrades a writer whose 200-audit window is above 8% (fixed
  text plus the closest functions, with 10% live probe traffic until 200 probes are at 5% or less). The route
  checks Redis before the model call and after the answer; audits run in a background task after the
  response; Redis failures fail open; only counts and booleans are stored. The plan's CUSUM threshold is
  corrected from 2.5 to 3.0 (results 9.34). Enterprise answers are not audited yet.
- **Every request parameter now has a description** — none of the 1,577 parameters of the 385
  endpoints had one in the OpenAPI schema, `portal/functions.json`, the Try-it panel or the skills'
  parameter tables, although the engine documents each argument in its `Args:` docstring section.
  `scripts/add_param_descriptions.py` put that text on the request models as
  `Field(description=...)` (a codemod that rewrites only the field lines, so the hand edits in
  `schemas/*.py` survive; `scripts/gen_p3.py` now does the same for newly generated models). The
  change is description-only: the live OpenAPI document was diffed before and after and differs
  only by the added `description` keys, so the API accepts exactly what it accepted before. The
  Try-it panel shows the description under each field (escaped, and tied to the input with
  `aria-describedby`), and `portal/functions.json` carries them. The engine docstring stays the
  single source of truth; `tests/test_parameter_descriptions.py` fails if a model, the catalogue
  or a new endpoint drifts from it. `engine/metrics.py` gained the four missing `Args:` sections
  (docstring only).
  **Kept out of the plugins for now.** The skills' parameter tables, the eight domain plugins and
  `pyvar-mcp`'s tool schemas are generated from the same catalogue, but
  `param_docs.PLUGIN_PARAM_DESCRIPTIONS` (False) keeps the descriptions out of them, so `plugins/`,
  `.claude/` and the plugin versions are byte-identical to before. The plugins are waiting for the
  directory's review and a changed plugin adds a version for the reviewer; two descriptions also
  carry Sphinx `:func:` references that the directory's scanner has misread before. A test pins
  the output to the flag. Releasing them is a separate, deliberate PR (the steps are in
  `scripts/param_docs.py`).
  Not changed: `LiquidityGapAnalysisRequest` still does not expose the engine's
  `opening_balance` argument (listed in the test as a known gap), and parameters still carry no
  numeric bounds.

- **Phase 0 eval harness for the portal assistant** — `scripts/assistant_eval/` and
  `tests/test_assistant_eval.py`. Dev tooling only, nothing the API or the portal runs and no new
  dependency in `requirements.txt` (the `anthropic` SDK is pinned in the harness's own
  `requirements.txt` and imported only for a live run). It builds the 1,924 menu selections of
  `docs/plan-portal-ai-assistant.md` from the catalogue, checks answers mechanically against the
  function record (invented names, unsupported numbers, advice language, request-schema shape),
  and has a model judge for a stratified sample, a hard spend cap and an offline `--oracle` and
  `--null` baseline (1,924 of 1,924 and 0 of 576 on the current catalogue). Three paid runs
  (Haiku 5.5 and Sonnet 5.5, Opus 5.5 as judge, $4.30 in all) are written up in
  `docs/assistant-phase0-results.md`: the model-quality gates are met on the point estimates for
  Haiku 5.5, and the assistant work is on hold (gain over static text is unmeasured, an Opus judge is
  ruled out). They found and fixed three defects in the harness: the judge had not been shown the
  sibling list the model was given, the identifier check could not read names written inside LaTeX
  formulas, and the advice check flagged the noun "guarantee". Prompt v2 (a character budget and
  three rules in each text task; the example-values requests are unchanged) is the one measured;
  `--only` limits a run or the judge to some actions and `regrade.py` grades saved answers again
  offline.
  Phase 0b: `side_by_side.py` (a blind page of static catalogue text against the model's answer),
  `compare_judges.py` (a cheaper judge against the Opus verdicts) and `judge.py --tag`. The blind read, one
  reader and 12 pairs, picked the model's answer in 11 and ticked no error; neither Haiku 5.5 nor Sonnet 5.5 as a cheaper judge reached
  the recall threshold against Opus (0.18 and 0.41 against 0.75).
  Prompt v3 stops the guide saying "the record" and "sibling" to a visitor (the reader found it in 8 of 12
  answers), and a grader check, `visitor_wording`, enforces it.
  Prompt v4 withdraws the claim that the documentation lacks something (Opus found it false in 6 of the 22
  answers it flagged on v3) and tightens how a `when` answer describes a related function; a grader check,
  `no_absence_claims`, enforces the first. Prepared, not yet measured.

- **Stream tokens: `POST /api/v1/var/stream-token/{task_id}`** — a client holding an API key
  can now open `WS /var/stream/{task_id}`. The WebSocket handshake cannot carry an
  `Authorization` header and URLs are logged (the API log, CloudFront), so until now the stream
  took only a 60-minute session token in `?token=`, which an API-key client does not have. The new
  route exchanges either credential, sent in a header, for a token that lasts
  `var_stream_token_ttl_seconds` (60 s), opens the stream of that one task and is refused by every
  other route (it carries an `aud` claim, so `decode_token_payload`, `get_current_user` and
  `require_session` reject it without a check of their own; it carries no tier). The stream still
  accepts a session JWT as before; an API key is still refused there. Like the poll endpoint, the
  route does no ownership check and is not metered against the compute quota. Tests in
  `tests/test_api.py`.

- **`pyvar Local` download page (item 2)** — `portal/local.html`, linked
  from the main nav and the footer's "Developers" column
  (`portal/pyvar.js`). Confirmed the `pyvar-local` build+publish pipeline
  had already run successfully (release `pyvar-local-v0-6682472c`,
  2026-09-12) but had no discoverable link anywhere on the site; this page
  describes what the image is and who it's for, links directly to the
  release asset, documents usage (`docker load` → `docker run ... list` →
  `docker run ... call ...`, plus running the shipped test suite
  yourself), and states explicitly what's in vs. not yet in this first
  release. Licensing mechanism (signed releases, a regulatory
  documentation bundle, an update SLA) stays deferred to item 5, unbuilt.

- **Pro-tier billing (Phase A)** — `POST /billing/checkout`,
  `POST /billing/webhook`, `GET /billing/checkout/complete`
  (`api/routes/billing.py`) wire up Stripe Checkout so a user can actually
  subscribe and have `users.tier` flip to `pro` automatically, closing the
  gap `docs/plan-monetization-implementation.md` identified: tier
  enforcement (`api/middleware/rate_limit.py`) was real, but nothing could
  ever set a user's tier to anything but `free`. Monthly-only, no trial,
  Stripe Checkout (hosted — pyvar's own infrastructure never touches card
  data), Enterprise remains a manual, sales-assisted path — all per
  confirmed decisions in that plan doc. `customer.subscription.deleted`
  and `invoice.payment_failed` both flip a user back to `free`, not just
  the happy path. New `users.stripe_customer_id` column
  (`0007_user_stripe_customer_id`), new `STRIPE_SECRET_KEY` /
  `STRIPE_WEBHOOK_SECRET` / `STRIPE_PRICE_ID_PRO` settings (all optional —
  billing routes return 503 rather than erroring when unset). Also closes
  a real gap the existing minimal auth system had no other way to close:
  `GET /billing/checkout/complete` issues a fresh JWT reflecting the
  user's current tier immediately after Checkout, since an already-issued
  JWT's embedded tier claim is never re-checked against the database (see
  that route's own docstring) — without it, a successful subscription
  would be real in the DB but invisible to actual rate-limit enforcement.
  AWS Secrets Manager wiring for the three Stripe values is deliberately
  NOT part of this change — see the plan doc's own follow-up section for
  why and the exact snippet to add once the secrets exist. **Since live-
  deployed**: wiring the three Stripe secrets took 4 follow-up PRs
  (#337–#341) to get the deploy right — see
  `docs/plan-monetization-implementation.md`'s update log for the full
  arc — landing on granting them to the ECS task role and fetching them
  in-app at startup (mirroring the existing `SENTRY_DSN` pattern) rather
  than via `execution_role` + `secrets={}`, so a new secret grant can
  never again gate whether the container is allowed to launch at all.

- **Monthly usage limits + billing-lifecycle audit trail (item 5 §8
  follow-on)** — Pro accounts now face two additional monthly caps beyond
  the existing daily quota: a request-count cap enforced generically
  across every `/api/v1` compute endpoint
  (`api/middleware/rate_limit.py`, `rate_limit_pro_monthly_requests`,
  default 5,000/month) and a VaR-specific simulation-count cap
  (`api/routes/var.py`, `rate_limit_pro_monthly_simulations`, default
  2,000,000/month — scoped to VaR since `VaRJob` is the only endpoint
  family with a per-user simulation-count record today). Breaching either
  hard-downgrades the account to Free for the rest of the current billing
  period (not overage billing) via the new
  `api/middleware/billing_lifecycle.py` module, shared by the Stripe
  webhook and both monthly-cap checks: every tier change now writes a
  durable, queryable audit row (new `billing_events` table,
  `0008_billing_events_downgrade`) and sends a best-effort SES
  notification — closing the "downgrade happens silently, only visible in
  CloudWatch" gap noted when Phase A first shipped. The Stripe webhook is
  now idempotent against redelivery (checked against
  `billing_events.stripe_event_id`) and additionally handles
  `invoice.paid`/`invoice.payment_succeeded` to automatically restore Pro
  access on the next successful payment — scoped narrowly to accounts
  downgraded by one of the two monthly caps, not a payment-failure or
  subscription-cancellation downgrade, which have their own explicit path
  back (a fresh Checkout). New `users.tier_downgrade_reason` column
  distinguishes "auto-downgraded for a monthly limit, should restore on
  next successful payment" from every other reason a tier is `free`.
  25 new tests (`tests/test_billing_lifecycle.py` + additions to
  `tests/test_rate_limit.py`, `tests/test_api.py`, `tests/test_billing.py`);
  full 1,738-test suite re-run clean.

- **Market data adapter infrastructure, MD-1 + MD-2 (item 6)** — first two
  phases of the vendor-agnostic market data adapter
  (`docs/plan-market-data-adapter.md`), no network calls anywhere yet.
  MD-1: `ingestion/market_data/base.py` (abstract `MarketDataProvider`
  interface — `resolve_instrument`/`get_price_series`/`get_yield_curve`/
  `get_vol_surface`, all async), `schemas.py` (canonical Pydantic v2
  `Instrument`/`PriceSeries`/`YieldCurve`/`VolSurface` models — the only
  shapes `engine/`/`api/`/`storage/` are ever meant to see once wired),
  `exceptions.py` (`ProviderError` family), and `providers/fake.py` (a
  deterministic in-memory provider for tests/local dev, seeded via
  `zlib.crc32` for cross-run reproducibility). MD-2: `registry.py`
  (config-driven provider selection via the new `market_data_provider`
  setting — `"fake"` is the only registered option until MD-3 adds
  `"refinitiv"`) and `cache.py` (`CachingMarketDataProvider`, a TTL Redis
  cache wrapping any provider per-method, reusing `api/routes/caching.py`'s
  fail-open philosophy and retry policy). New `market_data_cache_ttl_*`
  settings are explicit placeholder values pending a legal/contract check
  on Refinitiv's actual cache-TTL terms — not yet resolvable, per the plan
  doc's own §3. A static source-scan test enforces the compliance boundary:
  no file under `engine/`, `api/`, or `storage/` may import
  `market_data.providers`. 27 new tests across both phases; full suite
  re-run clean. MD-3 (the real Refinitiv adapter) and MD-4 (pipeline
  wiring) remain hard-gated behind decisions only Filippo can make.
- **The typed assistant reads its Anthropic key from Secrets Manager at call time, and logs when spend passes 80% (`feat(assistant)`)** — `api/assistant/key.py`:
  settings first, else (inside an ECS task only) the secret `pyvar/<env>/anthropic-api-key`, cached for 60 seconds, so a key can be rotated with
  `put-secret-value` and no deploy; `api/assistant/deps.py` rebuilds the client when the value changes and answers 503 `assistant_unavailable` with no key,
  as before. The key is deliberately not an ECS `secrets={}` entry (a missing secret would stop every task launching, compute routes included).
  A failed read is never a stale or empty key and is retried after 15 seconds; its log lines carry the secret's short name, the exception class and the
  AWS error code, never the value. `AnthropicClient` takes an optional `api_key`. `require_available` also writes one `assistant_budget_high` line (the
  ratio only) while the day's spend is at or above 80% of the cap, for the CDK alarm. Nothing is switched on: `assistant_typed_enabled` stays false
  everywhere, and the secret does not exist yet. Pattern: a call-time read with a short cache; the Stripe resolver's rules (a value in settings
  wins, nothing is read outside ECS). Tests: `tests/test_assistant_key.py` (15); the existing assistant tests still pass; `CLAUDE.md` 3.7.

### Changed

- **Education tier on in prod (`feat(cdk)`)** — `education_tier_enabled=True` in the "prod" override of `pyvar-cdk/config.py`, so the prod API container gets
  `EDUCATION_TIER_ENABLED=true` and `scripts/education_grant.py grant` and `extend` work in prod (they answered 503 while it was off);
  `effective_tier()` honours an education account's end date there. Grants are still made by hand, one person at a time; there is no sign-up form and
  no automatic grant, so no account changes until one is made. The home-page paragraph, the privacy policy's "Education access" item and the Terms
  text were already live in prod. Synth before and after: in prod exactly one template differs (`pyvar-prod-api`, one container environment entry); dev
  and staging are byte-identical. `tests/test_cdk_education_flag.py` now expects dev and prod on, staging off. After the deploy,
  `scripts/ops/education-grant.sh list --env prod` must print "ON in this environment". To close it again: remove the line, change the test in the
  same commit, deploy, then `suspend-all`. Plan: `docs/plan-education-tier.md` section 13.

- **Every Stripe object pyvar creates is marked (`fix(billing)`)** — The second Stripe verification run on dev (2026-11-23)
  found that the hosted Checkout page offers a local currency (EUR 62.14 with a 4% conversion fee) because the Stripe account's
  Adaptive Pricing is on. The owner's decision (2026-11-23) is that it stays on, for every Fibtec service, because payments are
  collected worldwide: `POST /billing/checkout` never sends `adaptive_pricing`. The session, the subscription it creates and the customer now carry `metadata[service]=pyvar`
  (`STRIPE_SERVICE`): the account is shared and Stripe sends every endpoint every event, so the other services can tell pyvar's
  events from their own (another service's webhook already ignores anything without its marker). pyvar's webhook does not read the
  marker: it matches users by Stripe customer id. Tests: `tests/test_billing.py`.
- **Tier e-mails no longer log the holder's address; the grant e-mail states the end date; the education ledger holds no address** —
  `send_tier_change_email` logs the address's domain (and the account id where the caller has it) instead of the address, and on a failed
  send the exception's class and AWS error code instead of its text and a traceback, because SES errors can echo the recipient and, through
  Sentry's default logging integration, a failed send had become an error event carrying the address. The education grant and extension
  e-mails say "ends on 20 May 2027". `scripts/education_grant.py` writes no address to `~/.pyvar/education.jsonl`. Tests:
  `tests/test_tier_email_privacy.py`.

- **Audit-log rule: six years, then a clean-up job (`CLAUDE.md` 3.3)** — `var_jobs` and `billing_events` were "never deleted, retained
  indefinitely"; the owner decided on 2026-11-21 that they are kept six years from their date and then deleted by a scheduled clean-up job.
  `CLAUDE.md` 3.3 and the comments in `storage/models.py` and `api/routes/var.py` say so. `api_keys` rows stay never-deleted.

- **Pro: a monthly cap refuses, only the end of the Stripe subscription ends Pro (`feat(billing)`)** — The owner's decisions of
  2026-11-21 (`docs/plan-pro-tier-stripe.md`). A Pro account that reaches a monthly cap now gets a 429 that names the plan and the cap and
  carries `Retry-After`; before, it was moved to Free (403, an audit row, an e-mail) and restored by a later paid invoice. A failed
  payment no longer moves an account to Free: `invoice.payment_failed` is sent on every attempt, so the first declined card ended Pro, and
  a later successful retry did not restore it. The webhook now acts on two events only, `checkout.session.completed` (free or education
  to Pro) and `customer.subscription.deleted` (Pro to Free, for a `pro` account only). Removed: `downgrade_for_monthly_limit`,
  `restore_after_payment_succeeded`, the event types and e-mails of the three old paths, and the `monthly_breach` field of the tier table.
  Added: `POST /billing/portal` (Stripe's Billing Portal: card, invoices, cancel at the end of the period); Upgrade and Manage billing
  buttons and the checkout return on the dashboard; a 409 for a checkout on an account that is already Pro or is enterprise or internal;
  "Billing is not configured" returned as a 503 instead of raised (it was a Sentry error event). Text: the pricing line on the home page,
  a Pro section in the Terms (`#pro`), the privacy page's payment paragraph (it said "the amount charged", which is not stored) and its
  automated-decisions sentence (the Pro clause is gone), the public REST guide and its lifecycle diagram (which also showed the old Free
  limit of 10 a day). `CLAUDE.md` 3.5: the rule for the two events. Tests: `tests/test_pro_offer.py` (9) and rewritten cap and webhook
  tests; the dashboard was exercised in headless Chromium. Not in this entry: automatic tax on Checkout (waits for the Stripe set-up).

- **Six-year clean-up command (`feat(api)`)** — `api/audit_retention.py`, `POST /internal/admin/audit/cleanup` (admin token only) and
  `scripts/audit_cleanup.py`. It deletes `var_jobs` and `billing_events` rows older than six years and nothing else. The period is a
  constant pinned to the privacy page: neither the route nor the script takes one. Dry run unless `--yes`; rounds of committed batches,
  oldest first; the script asks again afterwards and exits 5 unless nothing older remains. Run by the owner from late 2032, **not on a
  timer** (`CLAUDE.md` 3.3 says so). Tests: `tests/test_audit_cleanup.py` (23), `tests/test_audit_cleanup_script.py` (13).

- **Data-access export (`feat(api)`)** — `api/account_export.py`, `POST /internal/admin/accounts/export` (admin token only, one page of one
  section per call) and `scripts/account_export.py`, which writes one 0600 JSON file: the account row, its keys, its tier-change records and
  its job records, with a `not_included` list. Never in it: the sign-in token, the legacy key digest, any key digest (a test fails when a
  column is added without a decision). The address is in the file's `account` section only, never in a log line, the output or the ledger.
  Tests: `tests/test_account_export.py` (19), `tests/test_account_export_script.py` (15), shared harness `tests/script_world.py`.

- **CloudFront access logs expire after 90 days (`infra(cdk)`)** — The log bucket CDK creates for the distribution had no lifecycle
  rule, so access logs (client IP addresses, URLs) were kept forever. `edge_stack.py` adds an expiry rule to that bucket
  (`ACCESS_LOG_RETENTION_DAYS = 90`); a real synth of dev, staging and prod shows one changed resource each, the bucket's
  `LifecycleConfiguration`, and no replacement. Logs older than 90 days are removed once, when the rule goes live. The privacy
  policy (§4) states the period and that an IP address stays in the cache for up to about a day. `tests/test_cdk_access_log_retention.py`
  pins the two together.

- **No e-mail address in sign-in logs or in what Sentry receives** — The sign-in e-mail (`api/routes/auth.py`), the disposable and
  suppressed address skips and `POST /internal/suppress-email` log the domain and the account id, not the address; a failed sign-in send logs
  the exception's class and AWS error code, not its text or a traceback. Sentry is initialised from one function, `sentry_options()`
  (`observability/setup.py`): frame local variables and request bodies are off (by default the SDK sent the locals of every frame, which held
  the address and the request body of a crashing route), a `before_send` and a `before_breadcrumb` replace anything shaped like an e-mail
  address (`observability/redact.py`), and the logging integration is written out. `sentry-sdk[fastapi]` is pinned `>=2.75.0,<3`. Tests:
  `tests/test_sentry_privacy.py`, `tests/test_auth_log_privacy.py`. The worker AMI's own pip line in `ami_stack.py` is unchanged.

- **Free tier: 20 compute requests a day, not 10** — `rate_limit_free_daily` (the owner's decision A6, 2026-11-16).
  Simulations per request stay at 10,000 (the S3 offload threshold and the default are tied to it), registration,
  key and assistant limits are unchanged. Texts updated: the README, the tier table image on the portal, the
  architecture skill, the plugin examples (regenerated from a real run: 20 succeed, the 21st gets 429) and the
  example generator, which now reads the limit from the settings. The Medium article drafts under
  `docs/publications/` still say 10 and need the owner's pass. Pro stays at 500 a day.
- **The API image repositories keep their newest 30 images** — Nothing set a lifecycle policy on `pyvar-dev-api`
  or `pyvar-prod-api` (the prod repository held 157 images; the `api_stack.py` docstring described a policy that did
  not exist). The repositories are created outside CDK, so the pipeline's image step now runs
  `aws ecr put-lifecycle-policy` for both on every image build (keep the newest 30, tagged or not), and the Synth
  role gains `ecr:PutLifecyclePolicy` on both. A tag older than the newest 30 builds can no longer be pulled, so the
  prod approval must not fall more than 30 image builds behind. Test: `tests/test_cdk_ecr_lifecycle.py`. The
  pipeline updates itself first and restarts once (not verified for this change).
- **The home page no longer shows "99.97% uptime"** — it was fixed text with no source anywhere in the repository
  (the Terms disclaim availability). Test: `tests/test_portal_no_uptime_claim.py`.
- **Prod's Aurora minimum capacity is 0.5 ACU, not 1.0, and the prod writer's CPU is watched** — Over the 14 days to
  2026-11-16 the two prod instances averaged 1.01 and 1.02 ACU (about $208 a month against $204 pinned at 1.0), so the
  floor is what is billed (about $51 a month per instance at 0.5). `aurora_min_acu` for prod in `pyvar-cdk/config.py` goes from
  1.0 to 0.5, the value dev has always run; the maximum (16) is unchanged and prod keeps its reader as the
  failover target. `DataStack` adds an alarm in prod only (`pyvar-prod-aurora-writer-cpu`: writer CPU at or above
  85% for 15 minutes, a placeholder). Measured before and after with a read-only prompt, with rollback rules, in
  `docs/plan-aurora-floor-measurement.md`. `cdk synth` against master: the prod data stack changes `MinCapacity`
  1 to 0.5 and gains the alarm, nothing else. Merging starts a pipeline run; the prod change waits at the manual
  approval. Tests: `tests/test_cdk_aurora_floor.py`.
- **Portal assistant menus are on in prod** — `assistant_enabled` is now true in the "prod" override of `pyvar-cdk/config.py` as
  well as "dev", so the prod API container gets `ASSISTANT_ENABLED=true` and the portal shows the "What it does / When to use it /
  Compare with" buttons from the committed bank (1,154 answers, `v4-2026-11-09-0dbf72ce`). No model is called when a visitor clicks
  and nothing is sent; the typed route stays off (`assistant_typed_enabled`, false everywhere) and so does the watchdog. Staging is
  unchanged. Decided by Filippo on 2026-11-13 after checking the menus in dev; no random read of this exact bank has been made
  (`docs/assistant-phase0-results.md` 9.22, 9.35). Prod deploys behind the pipeline's manual approval. To undo it, set the flag back to
  `False` and deploy.

- **Engine performance: two functions no longer slower than plain NumPy** — found by the new `scripts/p7_vs_numpy.py` (`docs/p7-numba-vs-numpy-results.md`).
  `run_monte_carlo_var` sorts its losses with NumPy instead of a Numba helper that was 11 times slower (1-day call 13.3 to 5.7 ms on a 4-core machine; the loss
  distribution is bit for bit unchanged on 12 reference arrays), and the rough Bergomi pricer computes its lag weights once instead of once per path (the pricer 781 to
  210 ms; its kernel 15 to 20 times faster; per-path payoffs differ by at most 3.7e-15 relative). No VaR or ES definition and no regulatory threshold changed; new tests
  re-derive both from independent NumPy code. The changed kernels recompile on the first call after a deploy.
- **The privacy policy and terms name the model provider for the portal assistant (`feat(portal)`)** — `portal/privacy.html` §1 and §5 now say that a language
  model is involved in one place only, the portal's optional assistant, and that the typed box (where the assistant offers one) sends the question, up to
  three earlier turns and the function's name to Anthropic after the scrub removes e-mail addresses, keys, tokens and long random strings, never a
  computation input or result and nothing about the account; that a second Anthropic model may read a sample of answers and only a yes/no count is kept;
  that pyvar.com stores neither the question nor the answer; and that Anthropic's own terms and documentation govern what it keeps. The sub-processor table gains an
  Anthropic row; `portal/terms.html` §6 gains an assistant clause (informational, may be wrong, not advice, never runs a computation, may be withdrawn).
  Every statement is conditional on "where the assistant offers a box", so the text is true before the box exists. This is the privacy-and-terms gate
  of `CLAUDE.md` 3.7; the typed route stays off. `tests/test_assistant_privacy_terms.py` pins the checkable promises to the code (what the scrub removes,
  that no account argument reaches the model, the three-turn history limit) and fails if a CDK environment turns the typed route on while the Anthropic
  row or the terms clause is missing. Wording follows the three sibling products' pages; what Anthropic keeps is left to Anthropic's own documentation, named on the page in the owner's wording (its Commercial Terms of Service, API data-retention documentation, Trust Center and Data Processing Addendum), pinned verbatim by the test; its own privacy policy is not cited, because it excludes business-customer content. Plan: `docs/assistant-plan-implementation.md`.

### Fixed

- **The dashboard fits a phone (`fix(portal)`)** — On a screen narrower than about 550 px the dashboard card was wider than the
  screen: it sits in a centring flex row, a flex item will not shrink below its content's minimum width, and the seven-column keys
  table needs about 450 px, so the card grew past the screen and, being centred, spilled off the left edge, where a page cannot
  be scrolled to. Part of the card and its buttons (Upgrade to Pro, Revoke) could not be reached; measured in Chromium: too wide at 320 to
  520 px, fitting from 560 px. Now `.dash-wrap > .container` may shrink (`min-width: 0`), the keys table scrolls sideways inside its own box
  (`.key-table-wrap`, `portal/pyvar.js` and `portal/dashboard.html`), and the card's text breaks inside a long unbroken word
  (`overflow-wrap: anywhere` on `.dash-body`: a 64-character key name or an address with no hyphen no longer runs past the card
  at any width, desktop included). At 600 px and up, with ordinary content, the card is pixel-identical to before (compared at 600, 768, 1024 and 1280 px). Tests:
  `tests/test_dashboard_phone_width.py` (the rules, as source) and the keys-table assertion in
  `tests/test_dashboard_account_line.py` (the real dashboard code under node).
- **The trial lane's log-based alarms are deployed by the pipeline now (`infra(cdk)`)** — The five alarms and seven metric filters that count the
  lane's log lines were created in `alerts_stack.py`, which is deployed by hand and is not in the pipeline's stage, so the merge of #441 reached dev
  and prod without them (only the edge alarm arrived). They now live in `api_stack.py` and publish to the existing alerts topic by its ARN; a test
  fails if a stack that creates a trial alarm is not one the pipeline deploys. The enable prompt (`docs/prompts/agent-trial-enable-dev.txt`) also
  failed on its first dev run (exit 3: the migrate task has no cache address); it now adds `CELERY_RESULT_BACKEND` from the API task definition, and
  `scripts/trial_ctl.py` says so. Details: `docs/plan-trial-lane-throttle.md` "Two corrections, 2026-11-19".

- **The API and the workers use the same celery, kombu and their dependencies** — `requirements.txt` pinned
  `celery>=5.3.6` and nothing else on the message path, so the API image built on 2026-11-15 took kombu 5.7.0 and
  celery 5.7.0 while the worker AMIs (dev 2026-07-10, prod 2026-08-08) kept kombu 5.6.2 and celery 5.6.3
  (read from the build logs; `docs/p9-aws-evidence-2026-11-13.md`, section 11). celery 5.6.3, kombu 5.6.2,
  billiard 4.2.4, amqp 5.3.1 and vine 5.1.0 are now pinned to the workers' versions. The matching pins in
  `pyvar-cdk/stacks/ami_stack.py` wait for an intended AMI bake: changing that file starts a prod bake. Test:
  `tests/test_requirements_message_path_pins.py`. Merging rebuilds the API image, so it starts a pipeline run.
- **A job whose worker is lost is retried once, not failed** — With late acknowledgement alone, Celery
  acknowledges the task of a worker process that is lost mid-job (a SIGTERM during an instance's shutdown, an
  out-of-memory kill) and marks it failed. The dev drill of 2026-11-14 lost 5 of 5 jobs that way, though a
  gracefully drained worker finished all 5. `task_reject_on_worker_lost` is now on (`tasks/var_task.py`), so
  the task is requeued instead; kombu's SQS transport requeues the same message, so its receive count carries
  on, and the queue's receive limit (`queue_dlq_max_receive_count`, `pyvar-cdk/config.py`) goes from 3 to 2:
  the first delivery plus one retry, then the dead-letter queue, so a job that keeps killing its worker is
  tried twice and not looped. Tests pin both settings and kombu's requeue behaviour
  (`tests/test_cdk_queue_retry.py`, `tests/test_kombu_sqs_assumptions.py`); the W4 drill is to be re-run as
  the acceptance test. Merging changes the queue's redrive policy, so it starts a pipeline run.
- **Queued jobs run in parallel: each message is in a SQS message group of its own** — The queue is FIFO and
  kombu puts a message that names no group into the single group `default`; SQS FIFO delivers one in-flight
  message per group, so jobs ran one at a time at any worker count (dev, 2026-11-14: 352, 364 and 251 jobs a
  minute at 1, 2 and 4 workers). A real message sent from this repository to the dev queue carried
  `MessageGroupId = default`. A `before_task_publish` handler (`tasks/var_task.py`) now sets the group to the task
  id, in the API at submission and in a worker on retry; it applies only to an SQS broker, so the Redis broker of
  local development is untouched. One message waiting out its visibility timeout (a lost worker, a poison job)
  no longer holds the other jobs back. Tests follow Celery's real publish path into kombu's SQS `_put` on kombu
  5.6.2 (the dev workers' baked image) and 5.7.0 (an unpinned API build) (`tests/test_sqs_message_group.py`). To be
  measured by the second W4/W5 pass; merging starts a pipeline run.
- **The API refuses to start in a hosted environment on a public or short signing secret** — `config.py`
  falls back to the public string `change-me-in-production` when `JWT_SECRET` is missing, and whoever holds the
  signing secret can sign a token of any tier. AWS always injects the real secret, but nothing stopped the API
  starting without it. `require_real_signing_secret` (called first in the API's start-up, `main.lifespan`) now
  raises when `APP_ENV` is `dev`, `staging`, `prod` or `production` and the secret is the default or under 32
  characters; local runs (`development`) and CI (`test`) are not checked. It is deliberately not part of
  Settings validation: the Celery workers are not given the secret and run on the fallback by design.
- **Worker: the `var_jobs` completion write works when the job has no submission row** — When a task is
  put on the queue without going through the API (a load test, a replay), the worker finds no `pending`
  row to update and falls back to inserting one (`tasks/var_task.py`, `_write_terminal_audit`). That
  insert left out `portfolio_value`, `n_simulations`, `confidence_level` and `horizon_days`, which are
  `NOT NULL`, so the database refused it every time: the job itself succeeded, but its completion was
  never recorded and Sentry got a "var_jobs completion audit write failed" error for each such job (seen
  in dev during the throughput run of 2026-11-14). The fallback now fills those four columns
  from the task payload, with the defaults the engine call uses, and when the payload has no usable
  `portfolio_value` it logs that plainly instead of attempting an insert that cannot succeed. The path
  through the API is unchanged, since the API writes the row first. The old test used a fake session and
  could not see the constraint; the fallback is now also run against a real in-memory table.
- **Portal: function text shows as text, and the pages fit a phone** — (1) The Try-it panel, the
  function cards, the search results, the parameter hints and the formula notes put the engine
  docstring markup on the page raw: ``` ``code`` ``` with its double backticks (266 of the 385
  functions), `:func:` roles (14), `*emphasis*` stars (20), bullets run into one paragraph, a
  literal block as a line of prose, and the summary joined to the description by a dash after a full
  stop. `portal/pyvar.js` now turns that markup into the few elements it stands for (`_catalogueInline`,
  `_catalogueBlocksHtml`: code, emphasis, paragraphs, lists, a literal block, a `[REGULATORY]` tag),
  escaping first, so catalogue text can no longer be parsed as HTML (the summary, the display name and the
  domain label used to be placed in `innerHTML` unescaped). `tests/test_portal_catalogue_text.py` runs it
  under node against every summary, description, parameter hint and formula note in
  `portal/functions.json`. The catalogue file is unchanged, so the assistant bank's `catalogue_sha256`
  still matches. (2) At phone width (390 px) 12 of the 20 pages were wider than the screen: the bar
  held "by fibtec.co.uk" next to Search and Get API key, the domain pages kept their two-column hero and
  their three-column card rows, and a few long code names and one diagram had a fixed width. The bar
  drops the Fibtec link below 600 px, the hero and the inline card grids stack to one column, and the
  rest is allowed to shrink or wrap; all 20 pages now fit from 360 px up (two pages still
  overflow by 13 to 26 px at 320 px). Desktop is unchanged.
- **Portal: every page now links to every page in plain HTML, and the home link is `/`** — Search
  Console showed 15 of the 19 sitemap pages never crawled ("Discovered - currently not indexed") and
  one "alternate page" (`/index.html`). The nav and footer are written by `document.write` scripts,
  so the static HTML linked almost nowhere (each domain page had one inbound link, `local.html` none)
  and every page linked home as `index.html`, a duplicate of `/`. Home links are now `/`;
  `scripts/sync_portal_seo.py` generates a plain-HTML "all pages" strip above the footer of every
  page and adds `<lastmod>` to `portal/sitemap.xml`; `tests/test_portal_links.py` checks the pages,
  their canonicals, the block and the sitemap. Findings and what was not changed:
  `docs/seo-crawl-investigation.md`.

- **Anthropic's plugin directory refused all 13 pyvar skill plugins for frontmatter keys it does
  not accept, and the plugins no longer carry them** — after a re-check on 2026-11-06 the portal
  reported "Frontmatter keys outside the allowed list accepted only from Verified organizations"
  (`LOCAL_CODE_FRONTMATTER_KEY`), "Directory policy failed", on versions that had passed on
  2026-11-01 with the same bytes. Every `SKILL.md` carried `version`, `author` and `tags` next to
  `name` and `description`; Claude Code reads none of the three from a skill, and there is no way to
  ask to become a Verified organization. `scripts/generate_plugins.py` now writes each plugin's
  `SKILL.md` with `name` and `description` only (`name` and `description` are accepted: ETL
  Integrator's skill has exactly those two and drew no such finding). The skill sources under
  `.claude/skills/` keep their keys, because the plugin version is read from there, and the version
  still ships in `plugin.json`. All 13 plugins go up one patch version so the corrected skill
  reaches installed copies: domain skills 1.2.1 (credit-risk 1.2.2, regulatory 1.3.1), architecture
  skills 1.1.2 (api-gateway 1.1.4). `tests/test_plugin_directory_policy.py` fails if a plugin's
  skill gains a key beyond those two; `tests/test_skills_sync.py` covers the generator. The
  directory's own list is not published, so if a re-scan names `name` or `description`, or another
  file, this is not finished.

- **The dev pipeline failed its Synth step on the merge of #412, and the test suite no longer
  depends on whether it runs inside ECS** — `test_resolve_stripe_secrets_noop_when_already_configured`
  set one Stripe key and expected `boto3` never to be touched, which holds only while
  `ECS_CONTAINER_METADATA_URI_V4` is unset. CodeBuild sets it, so the gate was open there, the other
  two secrets counted as missing and `boto3.client` was (correctly) called: 1 failed, 2036 passed,
  while the same suite passes on a laptop and in GitHub CI, which is why it only showed on the
  first run of merged code. Dev kept the previous build. `tests/conftest.py::pytest_configure` now
  blanks that variable before collection, next to `SENTRY_DSN`, so every test starts outside ECS
  and no AWS lookup can run while `main` is imported either; the failing test also pins the gate
  itself, and `tests/test_observability.py` has a test that fails if the suite ever starts with it
  open. No application code changed: `_resolve_stripe_secrets` behaves as intended.

- **The F-IRB formula in the "Try it" panel had only 2 px to spare, and one browser cut it off by 3
  px** — an agent's arm64 Chromium measured `irb_foundation_approach_capital` at 591 px in a 588 px
  box, while this build's own check had passed it (the earlier fix had dropped a `·` and narrowed a
  space just to make it fit). The unbreakable `\max(0, [...]·MA)` group held the whole fraction
  inside `Φ( )`. The fraction is now named `z` on its own line, so the line is about 330 px and the
  `·` before MA is back; the maths is unchanged. `scripts/audit_formula_overflow.py` gains
  `--margin` (default 8): at desktop width it narrows the panel by that many px before measuring, so
  a formula passes only with that much headroom. At 24 px, 0 of 385 fail; at 8 px only this one
  failed before the change. Phone: 50 formulas still scroll, behind the shaded edge, as before.
  `pyvar-credit-risk` is 1.2.1 (its `references/functions.md` carries the formula), and the
  catalogue, skills and plugin copies are regenerated (the formula lines only).
  Also in this change: the `pyvar-mcp` plugin's launcher is pinned, `uvx pyvar-mcp==0.2.2` (was
  `uvx pyvar-mcp`). The directory's new portal reports an unpinned launcher as the one blocking
  error on a `pyvar-mcp` submission (`Unpinned uvx launcher`; its other findings are policy holds
  and notes). Run against PyPI, `uvx pyvar-mcp==0.2.2` starts the server and lists all 387 tools.
  From now on a release bumps `pyproject.toml`, `plugin.json` and the pin together; the publish
  workflow fails before building if the tag and those three disagree, and
  `tests/test_plugin_directory_policy.py` checks them in CI. Also: `black` 26.5.1 to 26.10.1 in `plugins/mcp`'s dev extras (Dependabot #411,
  folded in so one merge makes one pipeline run); `black --check` is clean with it on `plugins/mcp`
  and on the whole repo, and `generate_mcp_tools.py` reproduces the committed files byte for byte.

- **A task that had missed only the Stripe price id kept answering "Billing is not configured on
  this deployment." until it was replaced** — `_resolve_stripe_secrets()` returned as soon as
  `stripe_secret_key` was set. The three secrets are fetched one by one, so a startup fetch can get
  the key and the webhook secret and miss the price id; the lazy retry in
  `_require_billing_configured()` was then a no-op and `GET /billing/checkout/complete` (the call
  the browser makes after Stripe redirects back) and `POST /billing/checkout` returned 503 on that
  task. The resolver now fetches exactly the secrets still missing, and a secret that comes back
  without a `SecretString` (created as SecretBinary, which is not an exception) is logged as
  `stripe_secret_empty` instead of being stored as `None` with nothing saying why. Found from a
  Sentry event whose traceback was `checkout_complete` -> `_require_billing_configured`; that this
  defect is what caused that event is not verified (the task's `stripe_secret_resolution_failed`
  log lines would show it). 4 new tests, including the route-level case.

- **The test suite could report its own deliberate errors to the real Sentry project** — #170's
  autouse fixture patches `sentry_sdk.init` only while a test runs, but `main.py` builds the app at
  import and test modules import `main` at collection, so with `SENTRY_DSN` set in the shell the
  real SDK was initialised first. Every error the suite provokes on purpose (logged failures,
  deliberate 503s) then became a new issue and alert; four alerts on 2026-11-01 coincided with
  such a local run. `tests/conftest.py` now blanks `SENTRY_DSN` and patches `sentry_sdk.init` for
  the whole session in `pytest_configure`, and a test asserts no client is ever active. The full
  suite passes with a DSN set in the environment. CI has no DSN, so this only ever affected local
  runs; it also fixes `test_setup_sentry_noop_with_no_dsn`, which failed whenever one was set.

- **`pyvar-mcp` 0.2.2: the generated tool catalogue is one module per domain, not one 399 KiB
  file** — the plugin directory's safety scan reads a file in full only up to 256 KiB, so the tail
  of `pyvar_mcp/_generated/functions.py` was only heuristically scanned
  (`BINARIES_NOT_INSPECTED`), and Sphinx cross-references in docstrings there were misread as "a
  command assembled at run time", a second `MCP_FORWARDS_CREDENTIAL_ENV` hold
  (`docs/plan-pyvar-mcp-validation-holds.md`, items 4 and 5). `scripts/generate_mcp_tools.py` now
  writes `alm.py`, `credit_risk.py`, `derivatives.py`, `liquidity.py`, `market_risk.py`,
  `operational.py`, `portfolio.py` and `regulatory.py` (the largest is 78 KB) plus an
  `__init__.py` that concatenates them, deletes the old file, and refuses to write any file over
  200,000 bytes. The 385 entries are identical to before, in the same order (checked by comparing
  the old and new lists), so the MCP server's 387 tools do not change. Version 0.2.2 in
  `pyproject.toml` and `plugin.json`; the PyPI release is made by pushing the tag
  `pyvar-mcp-v0.2.2` once this is merged. Two new tests in `plugins/mcp/tests/test_catalogue.py`
  (file size limit, order of `functions.json`). Not changed: item 6 (`mcpServers.pyvar.command`
  is `uvx`, not an interpreter the scanner recognises); pointing it at a script under
  `${CLAUDE_PLUGIN_ROOT}` would drop the automatic dependency install that `uvx` gives.

- **The plugin directory held `pyvar-portfolio-analytics` v1.1.0 and re-ran the same review
  every day** — three findings and one rule ("Update adds credential forward"): no icon; a
  documentation link that was not https (the plugin has no README, so the check read the
  repository's root README, whose `# API docs: http://localhost:8000/docs` comment counted); and a
  skill that tells Claude to look for `PYVAR_API_KEY` in the environment. Now: all 13 skill plugins
  have `icon.png` (1024 px, from `docs/brand/`), a generated `README.md` with https links only, and
  the four directory listing links in `plugin.json` (`scripts/generate_plugins.py`); `pyvar-mcp`'s
  180 px icon is replaced and it gains the same two links; the root README comment is reworded.
  The eight domain skills no longer read, mention or build code around a key from the user's
  machine: calls go through the `pyvar-mcp` plugin, whose sensitive `userConfig` option is the one
  place the key is asked for, and the fallback shows the user a request to run themselves with a
  placeholder. A relative link in each domain skill is now a plain file name. Plugin versions: the
  eight domain skills one minor up (regulatory 1.3.0, the rest 1.2.0), the five architecture
  skills one patch up. `claude plugin validate --strict` passes on all 14 plugins and had
  reproduced the icon and README findings on the old commit; `tests/test_plugin_directory_policy.py`
  (new, 58 of its checks failed on the old tree) keeps these rules from regressing. Details in
  `docs/plan-plugin-marketplace-status-and-submission.md` section 5. The directory showed nine
  plugins held ("Update in review, Flagged"): the eight domain skills and `pyvar-arch-observability`,
  whose Sentry section showed a Secrets Manager call and the matching AWS CLI command (its two
  credential findings); it now describes the order of resolution in prose.

- **Formulas in the "Try it" panel ran off the right edge with nothing to say more followed** —
  the formula box of every function page scrolled sideways but showed no scrollbar on a touch
  screen or with overlay scrollbars, so a long formula looked complete when its second half was
  hidden (`asset_swap_spread` lost the definitions of PV_bond and Annuity). A check of all 385
  functions on the live site found 45 that overflowed at desktop width (the panel is 640 px) and
  253 on a phone; none failed to render. Now: KaTeX display formulas wrap at relations and
  operators (`portal/pyvar.css`); 47 formulas with several clauses are split into lines of
  whole clauses in `scripts/data/function_formulas.json` (only `\\` line breaks added, checked so
  the formula text is otherwise unchanged), and four were reworked by hand: the two `aligned`
  blocks that cannot wrap (`irrbb_six_standard_rate_shocks`, `prepayment_model_mortgages`), a
  `\text` run (`bermudan_option_pricer`), and `irb_foundation_approach_capital`, where a
  `\cdot` before MA was dropped so the bracket fits; only the formula line scrolls, never the
  legend or the note under it, and a shaded edge shows when there is more to scroll to; a long
  unbroken word in a description no longer widens the panel on a phone. Desktop: 0 of 385
  overflow; phone: 50 still scroll, behind the shaded edge. `portal/functions.json` regenerated
  (formula lines only). New check: `scripts/audit_formula_overflow.py` opens every panel in
  headless Chromium and exits 1 if a formula needs sideways scrolling at desktop width, fails to
  render or widens its panel.

- **The shared subscriber rebuilt its Redis client every time it idled out, which cost about 1 MiB
  per socket cycle on dev** — found by Phase 0j on dev (50 cycles of 10 or 30 sockets: 672 to 715
  MiB, about 1 MiB a cycle, following the number of cycles and not of sockets) and reproduced
  locally. `_JobDoneBus` lets its Pub/Sub connection go after `_BUS_IDLE_CLOSE_SECONDS` (60 s) with
  nobody waiting, and every 0j cycle's 60 s watch let it; the restart built a new
  `aioredis.Redis` client, so a new connection object and a new TLS context (0.8 MiB) that stayed
  until the cyclic collector ran. The bus now keeps its client for the life of the process and the
  idle close lets go of the Pub/Sub object only: the next subscription takes the same pooled
  connection object, with the TLS context it already holds. A failed or stopped reader still closes
  the client, and a client of another event loop is not reused. Locally, with the close forced every
  cycle (30 sockets, 60 cycles, two workers, TLS Redis): +60.8 MiB with the old code, +32.2 with
  the close off, +26.6 with this change; most cache connections 14, 10 and 8. Measured on AWS by
  Phase 0k after the deploy: 24 cycles of 10 sockets took the API task from 630 to 637 MiB, flat
  from cycle 16 and through 5 idle minutes (0j, before this change: 672 to 715 MiB over 50
  cycles). Tests in `tests/test_job_done_bus.py`; details in
  `docs/plan-streaming-quotes-in-results-out.md` sections 9.14 and 9.15.

- **Result reads built a Celery backend per pool thread, which showed as memory growing with
  socket churn** — found by profiling the 30-sockets-per-cycle soak locally (two uvicorn workers,
  a TLS Redis). Celery keeps one result backend per thread unless the backend class is
  thread-safe, and the Redis backend is not. `_read_celery_result` runs in Starlette's thread
  pool, whose threads are retired after 10 idle seconds, so each new pool thread built its own
  client, connection pool and TLS context (about 1 MiB), and a retired thread's backend stayed
  in a reference cycle until the next full garbage collection: up to 21 live `RedisBackend`
  objects per process against 2-3 threads, and a forced `gc.collect()` plus `malloc_trim` gave
  back 20 of the 46 MiB the processes had gained after 60 cycles. `_shared_result_backend()` now
  hands every read the same backend (its Redis client is thread-safe and the reads use nothing
  else of it). Applies to `GET /var/result/{task_id}` as well as the stream. Local, same soak
  (30 sockets a cycle, two workers): memory gained after 10 / 50 / 100 / 150 cycles went from
  21.8 / 40.2 / 53.1 / 77.2 MiB to 22.9 / 32.2 / 35.8 / 47.9 MiB, the most cache connections from
  44 to 10, and `RedisBackend` objects per process from up to 21 to 2. The soak still climbs about
  0.2 MiB a cycle, half of which a bare Starlette WebSocket app shows too. On dev (Phases 0i and 0j)
  the cache connections stopped stepping (9-18 against 22-28) and the memory step was about
  1 MiB a cycle, explained by the entry above. Tests in `tests/test_result_backend.py`; details in
  `docs/plan-streaming-quotes-in-results-out.md` section 9.11.

- **A closed `WS /api/v1/var/stream/{task_id}` client was noticed only when the safety timer ended** —
  found by Phase 0g on dev, the check of the fix below. With the subscriber up, the route waits up
  to `var_stream_safety_poll_seconds` (10 s) between state reads and looked at the disconnect
  reader only after that wait: 63 of 120 sockets in three 40-socket cycles were released more than
  4 s after the client closed, up to 10.04 s, where the 2 s timer of #398 had given 1.75 s at most.
  The slot and the registration of a closed client therefore lived until its next tick. The
  reader's completion now wakes the wait (a done-callback sets the wake event) and the route
  checks it right after the wait. Regression test with a 30 s timer: it fails when the callback is
  removed, and the earlier disconnect test fails when the check is. The same run found the push
  working on dev for the first time: 29, 125 and 156 ms after the worker stored the result, no
  failure lines in 70 live checks, and a flat 10-minute idle (memory slope 0.000 points a minute,
  CPU 1.1%, 37 cache connections) - while each socket cycle still left memory about 9 MiB higher
  (63.2 to 67.6% over four cycles) and about 7 more cache connections, which the entry does not
  explain.

- **The dev cache refuses `PSUBSCRIBE`, and the shared subscriber of #400 retried once a second for
  ever** — found by Phase 0f on dev. ElastiCache Serverless (Redis 7.1) answers `PSUBSCRIBE` with
  `ResponseError: unknown command 'psubscribe'`. Every socket then polled every 2 s (push lag
  1.69-1.87 s instead of 30-170 ms), the designed fallback. But the reader reset its back-off right
  after *sending* the command, and a server that refuses answers on the next read, so the reset
  happened every time: one retry a second per process, each with a new TLS connection. 3,022
  failures in 30 minutes, idle CPU 1.5% to about 8%, memory rising 0.3 to 0.8 points a minute with
  no sockets open (84.7% of 1 GiB at the end, still climbing). #400 had expected the fallback to
  cost nothing; the loop was what had not been tested, and its unit tests modelled a send that
  fails, not a refusal that arrives later. Reproduced locally against a Redis with the command
  renamed away (same error text): 234 failure lines in 120 s, +57 MiB, 6-10% of a core.
  The subscriber now sends `SUBSCRIBE` for each waiting job's own channel on one shared
  connection per process, the command the per-socket code used on dev (push measured at 30-172 ms
  in Phase 0e). It applies changes between 50 ms reads, so a new waiter wakes an idle reader at
  once, drops a channel when its last waiter leaves, gives its connection back after 60 s unused,
  and `healthy` turns on only when the server confirms a subscription. The back-off doubles from
  1 s to 30 s and resets only on that confirmation. `close()` no longer depends on a cancel
  arriving (`asyncio.wait_for` can swallow one before Python 3.12). Against the same refusing
  Redis: 8 failure lines in 120 s, +15 MiB and flat, about 0.7% CPU. Against a working Redis,
  two workers, five cycles of 50 sockets: memory held after the sockets close +19, +24, +26, +28,
  +29 MiB (the code of #398: +76 to +209), 9-10 Redis connections (73-87), 6 of 6 pushes 53-54 ms
  after the store, a result stored without a message delivered by the safety poll after 9.2 s,
  and new sockets pushed 52-55 ms after a Redis restart (one took 1.2 s, on a worker still
  reconnecting, polling at the short interval).
  A first version applied subscriptions only on a 500 ms tick: 50 sockets arrived at their second
  state read together, each on its own thread and Redis connection, and memory was worse (+42 to
  +64 MiB, 33-50 connections). Corrected before this entry.
  Fifteen guards were removed one at a time (the back-off reset after the send, `healthy` set
  after the send, stale channels kept, a reconnect that keeps the old subscription set, no wait
  for the subscription, a wait while the connection is down, no wake of an idle reader, a message
  that wakes every waiter, a reader that never gives its connection back, ignored confirmations,
  a wrong channel name, register after the second read, the disconnect check, the slot release,
  the interval choice) and each made a named test fail. Not measured on AWS: the new subscriber
  itself; Phase 0g should show the push lag and a flat memory.

- **`WS /api/v1/var/stream/{task_id}` built a Redis client and subscription for every socket; it now
  shares one subscription per worker process** — follow-up to the entry below, from Phase 0e on
  dev (50 sockets closed, about 84 MiB not returned, 37 Redis connections left against 6) and a
  local reproduction: the real app under uvicorn with the image's flags and two workers, a
  TLS-only Redis, 50 idle sockets per cycle, memory summed over both workers. Python-side object
  counts stayed flat after every cycle (no leaked tasks, clients or TLS contexts) and
  `malloc_trim` handed back most of the retained memory, so it was freed heap that the allocator
  keeps, not a leak. What made it large was the per-socket client: every Redis connection builds
  its own TLS context (0.83 MiB, measured on OpenSSL 3.0.13). With the code of #398 the first 50
  sockets cost 1.51 MiB each and the memory held after they closed grew with every cycle (+76,
  +118, +142, +174, +209 MiB over five cycles) with 73-87 Redis connections open. Now one
  `_JobDoneBus` per process holds a single pattern subscription on `pyvar:var-job-done:*` and
  wakes the sockets that wait: 0.62 MiB per socket, +31, +36, +37, +39, +41 MiB over the same
  five cycles, about 20 Redis connections. A socket registers with the subscriber before its
  first state read, so a completion in between is not lost. The state is still re-read after
  every wake-up, because Pub/Sub keeps nothing; the timer behind it is
  `var_stream_safety_poll_seconds` (10 s) while the subscriber is up and the old 2 s
  `var_stream_poll_interval_seconds` while it is down. The subscriber reconnects with a back-off
  from 1 s to 30 s and is closed at shutdown (`main.py` lifespan).
  Run end to end locally with the real code and two workers, playing the worker's part (publish,
  then store 50 ms later): 6 of 6 frames arrived 53-55 ms after the store; a result stored with
  no message was delivered 9.4 s later by the safety poll; with Redis restarted, the socket that
  was waiting was dropped (the result read raises, as before this change) and new sockets were
  pushed 52-54 ms after the store once the subscriber had reconnected.
  The caps are now per worker process with defaults of 25 and 5, which give the 50 and 10 per
  task #398 meant: the image runs two uvicorn workers (`Dockerfile`), and Phase 0e's 11th and
  51st sockets were not refused because each worker counted separately. #398's description and
  entry said "per task", which was wrong.
  `MALLOC_ARENA_MAX=2` is set in the image, as a separate change: without it the held memory kept
  creeping across cycles in the one-worker runs (+93 MiB after 15 cycles against +62 with it); in
  the two-worker five-cycle run the difference was small (+41 against +39).
  Not measured on AWS: `PSUBSCRIBE` on the ElastiCache Serverless cache (the route used
  `SUBSCRIBE` before). Phase 0f then showed that the dev cache refuses it, and that the retry
  loop made the refusal costly; see the entry above, which replaces the pattern subscription.
  Ten tests for the subscriber (`tests/test_job_done_bus.py`) and the stream-route tests in
  `tests/test_api.py`, rewritten around it. Twelve guards were removed one at a time (register
  before the read, unregister, the interval choice, the disconnect check, the slot release, the
  quick re-check, message type, routing, `healthy`, back-off growth, the pattern, client
  cleanup) and each made a named test fail.

- **`WS /api/v1/var/stream/{task_id}` kept abandoned sockets alive for 15 minutes and had no limit on
  how many it held** — found by the fourth Phase 0 run (0d) on dev, which opened sockets on one
  0.5 vCPU / 1 GiB task until its memory stop rule fired at 135 (92.8%). An idle task sits at
  787 MiB; the 135 sockets added about 1.2 MiB each on average (0.16 MiB over the first 50, 0.7 over
  the next 50, about 3 over the last 35). After the harness closed all 135, the handlers went on
  polling Redis (about 4,000 reads a minute) and holding 232 to 253 Redis connections until each
  one's own 900 s wait ended: the API logged 135 "Client disconnected" lines, 900 to 902 s after
  each socket opened. Memory reached 98.1% and stayed there with no sockets and 1% CPU. The route
  only ever sends, and Starlette reports a closed client only on a receive or a send, so it found
  out when the final timeout frame failed. Since the fix below made sockets for unfinished jobs stay
  open, prod runs the same route on the same task size; nothing there was measured. A reader task
  now ends the handler within one poll interval of the client leaving, which releases its Redis
  connection and subscription. Sockets that wait are capped per process
  (`var_stream_max_connections`, 50) and per user (`var_stream_max_connections_per_user`, 10);
  over a cap the route closes with 1013, and a job that is already finished is still answered
  first. The caps are counted per uvicorn worker process, not per task as first written here:
  the image runs two workers, so a task holds up to twice the figures (corrected in the entry
  above). 50 is the count at which dev read 77.7% memory; it is a stopgap, not a capacity figure.
  Not fixed here: the cost per socket. Every socket builds its own Redis client, and redis-py
  creates one TLS context per connection (0.83 MiB each, measured locally on OpenSSL 3.0.13, the
  same order as the 1.2 MiB seen), but the growth on dev was not linear, so that is a suspect, not
  a finding; nor is why memory stayed at 98.1% after the handlers ended. The next step is one
  shared Pub/Sub subscriber per process instead of a client per socket, then a re-run of the dev
  measurement to 150 sockets and beyond, stepped so CloudWatch's one to two minute lag cannot
  overshoot the stop rule. Five regression tests, each fails when its guard is removed.

- **Workers never offloaded large results to S3** — found by the third Phase 0 run on dev (jobs of
  500_000 simulations came back as 10.9 MB frames). `pyvar-cdk/stacks/compute_stack.py` wrote the
  worker's `celery.env` without `S3_BUCKET`, so `config.py`'s default `pyvar-results` was used, a
  bucket that does not exist: every job above `s3_result_offload_threshold` (10_000, so pro,
  enterprise and internal tiers only) logged `S3 result offload failed` (`NoSuchBucket` on
  `PutObject`) and fell back to an inline `loss_dist`, about 22 bytes per simulation, through the
  Redis result backend, every `GET /var/result` and every WebSocket frame. The fallback is a WARNING
  and the worker alarm counts ERROR and CRITICAL only, so nothing alerted. The worker role was already
  granted `PutObject` on the right bucket (`data.result_bucket.grant_put`); only the variable was
  missing. The env file now sets `S3_BUCKET` to the same bucket the API presigns from. The dev and
  prod compute templates differ from before only in the launch template's user data; the data stack's
  existing `ResultBucket` output is referenced, the one `api_stack.py` already uses. Takes effect when
  a worker next boots (the ASG scales to zero; its rolling-update policy replaces any running one).
  `tests/test_cdk_worker_env.py` parses the CDK source (no CDK import) and fails when the worker env
  file loses the line or the API and worker stop naming the same bucket expression. Whether prod
  workers logged the same failure was not checked; the code path is identical.

- **`WS /api/v1/var/stream/{task_id}` waited a whole poll interval after a push that arrived just
  before the result was stored** — follow-up to the fix below, found by the second Phase 0 run on
  dev. `tasks/var_task.py` publishes the completion marker from inside the task body (line 354) and
  returns on the next line; Celery stores the result only after the function returns (checked in the
  installed Celery 5.6.3: `mark_as_done` runs after the task function, and the `task_success` signal
  after the store). The marker therefore always reaches the route before the result exists. The route
  re-read the state, saw the job still pending, and waited a full `var_stream_poll_interval_seconds`
  (2.036 s on the one dev job that was pending when its socket opened; polling alone would have
  averaged about 1 s). After a push that still reads as pending, the route now re-checks
  `var_stream_wake_recheck_count` times (10), `var_stream_wake_recheck_seconds` apart (0.1 s), then
  goes back to waiting. The check sits on the API side so it does not depend on how fast workers pick
  up new code (they clone `master` at boot). Two regression tests; each fails when the re-check is
  removed, left unbounded or never triggered. How often the route lost the race before this change is
  not known: one pending sample. Measure with jobs that are still running when the socket opens.

- **`WS /api/v1/var/stream/{task_id}` crashed on any job that had not finished yet** — found by the
  Phase 0 measurements for the streaming exploration (`docs/plan-streaming-quotes-in-results-out.md`),
  which opened the socket on dev (HTTP 101 through CloudFront, WAF and the ALB) and watched the server
  close it 12 ms later. The route built its Redis client from `cfg.redis_url`, whose default is
  `localhost`; in AWS only `CELERY_RESULT_BACKEND` carries the ElastiCache address, so `subscribe`
  raised `ConnectionError` and, being outside the route's "fall back to polling" handling, took the
  socket down. Only jobs already finished at connect time (the fast path) worked, so the push the
  streaming document describes (`docs/plan-streaming-realtime-pricing.md` §7) was never seen working.
  The route now uses `storage.redis_client.redis_url()` like every other Redis caller; a Redis failure
  at subscribe time, or later, makes it poll every `var_stream_poll_interval_seconds` instead of
  failing, and it no longer spins against the result backend when a Pub/Sub read fails (the wait lived
  inside `get_message`, so a failing read skipped it). It also closes the Redis client it opens.
  The worker's publisher (`tasks/var_task.py`, `_publish_job_event`) had the same class of fault: it
  passed the raw `CELERY_RESULT_BACKEND` to `redis.Redis.from_url`, and its uppercase
  `ssl_cert_reqs=CERT_NONE` is rejected by redis-py (documented in `redis_url()`), which the
  publisher's catch-all swallowed. That was inferred from the code when this was fixed; the worker
  log group (`/pyvar/dev/worker`) has since confirmed it: 54 "Failed to publish job-completion
  event" warnings in the three days before the fix and none after. It now uses `redis_url()` too.
  Four regression tests; each fails when its fix is reverted.

- **The "Sign in with Google" button disappeared after a second page load** — the home page reads
  `GET /public/config` to learn whether Google sign-in is configured and hides the button on any
  non-200. `main.py` applied the per-IP limit (`rate_limit_unauth_per_hour`, 5 an hour) to the
  whole `/public` router, so `/public/config` shared one bucket with `status.json` and
  `demo-result.json`: a page load makes four of those calls, and from the second load in an hour
  `/public/config` answered 429 ("Rate limit exceeded. Please retry later."). The limit now sits
  on the two S3-backed files only (`api/routes/public_data.py`); `/public/config` reads settings,
  not S3, and is not limited. Tests pin both directions. The limit on those two files is now 60 an
  hour per IP (about 20 page loads): at 5, the status pill, the nav version and the terminal demo
  fell back to their static defaults from the second load.
- **The plugins page, the Claude-plugins guide and the `pyvar-mcp` README still told people to run
  `pip install -e plugins/mcp`** — the plugin has launched `uvx pyvar-mcp` from PyPI since 0.2.0.
  All three now say the server needs `uv` on the PATH (a missing `uv` is what a "command not
  found" error means now), and the README no longer says a PyPI release is still to come. The
  README is also the PyPI page, so `pyvar-mcp` 0.2.1 (next entry) carries the corrected text.
- **`pyvar-mcp` 0.2.1: the server now tells MCP clients which version it is** — the `initialize`
  reply carried an empty `serverInfo.version`. The version is read once from the package
  metadata (`pyvar_mcp.__version__`) and used for both that reply and the `X-Pyvar-Client`
  label, so they cannot differ; tests pin both. Ships as `pyvar-mcp` 0.2.1 (tag `pyvar-mcp-v0.2.1`;
  the plugin manifest moves to 0.2.1 too), which also republishes the PyPI page with the corrected
  install text. The plugin runs `uvx pyvar-mcp` without a version, so new installs get 0.2.1; a
  machine that already has 0.2.0 cached moves when uv refreshes its cache (`uvx --refresh
  pyvar-mcp` forces it).
- **`pyvar-client`: the 401 message named a token, and the `pyvar` command was counted as
  `pyvar-client`** — `PyvarAuthError` now reads "the API key is missing, invalid, revoked or
  expired" and says where to create a new one. `Client` takes an optional `client_name` for the
  `X-Pyvar-Client` label (validated as a short lowercase token), and the `pyvar` command passes
  `pyvar-cli`, the name the API's allowlist already had and nothing sent. Ships in `pyvar-client`
  0.3.0 (a new optional argument, so a minor version).
- **"Sign in with Google" rendered in the visitor's language ("Accedi con Google")** —
  #381 added `?hl=en` to the Google Identity Services script URL, but that parameter
  does not reach the button iframe (measured in headless Chromium with an it-IT locale:
  the iframe URL carried no `hl`, so the button followed the browser/Google-account
  language). The button's own `locale: 'en'` option in `portal/pyvar.js` does
  (the iframe URL then carries `hl=en`). `tests/test_portal_google_signin.py` fails
  on any `renderButton` call without it.
- **`pyvar-jupyter`: notebook traffic was recorded as `pyvar-client`** — the package
  wraps `pyvar_client.Client`, which stamps its own name on every request, so the
  `pyvar-jupyter` label in the API's client allowlist was never sent. The magics now
  relabel their requests (an httpx request hook, so `HTTP(S)_PROXY` still applies).
  Also: `pyvar-client>=0.2.0` as the dependency floor, and the example notebooks and the
  two portal guides show a `pyvar_...` key instead of a JWT-shaped or placeholder one.
- **API keys: a free "key" was a 60-minute JWT, and a verified account could not
  get another by email** — the credential every plugin user pasted once stopped
  working an hour later; its tier was a claim inside the token (a Stripe upgrade
  changed nothing until a new JWT was fetched); the emailed link was single use
  and `POST /auth/register` for a verified address sent nothing, so only Google
  sign-in could re-issue. New (`docs/plan-durable-api-keys.md`, migration
  `0009_api_keys`): durable, revocable API keys (`pyvar_...`, 1 year, SHA-256
  hashed, shown once, max 5 active) created from a signed-in session at
  `POST/GET/DELETE /auth/api-keys` and managed on the dashboard; the register
  form now doubles as sign-in for verified addresses (single-use 30-minute link,
  one per 5 minutes per address, identical 202 for every outcome); a key's tier
  is read from the database (Redis-cached 60 s) so upgrades apply, and a database
  outage is a 503, never a 401. Keys cannot create keys. `pyvar_client.Client()`
  reads `PYVAR_API_KEY` (client 0.2.0); `pyvar-mcp` 0.2.0 is launched with
  `uvx pyvar-mcp` and has a PyPI trusted-publishing workflow. `X-Pyvar-Client`
  is recorded (allowlisted) in the new `api_usage.client` column; no user
  identifier is stored there. Privacy and terms text updated. Existing JWTs keep
  working.

- **Claude plugins: the 8 domain skills could not actually be used** — Usage
  data for `pyvar-portfolio-analytics` (456 installs, 86 accounts ever active,
  103 skill uses, 2 of 83 new accounts back the next day) pointed at the skill
  itself. Each `SKILL.md` was a list of `pyvar.<domain>.<fn>(**params)` stubs:
  no parameter names, no API key or base URL, no example, and a `pyvar.*`
  Python namespace that does not exist (the real client is
  `pyvar_client.Client(...).<domain>.<fn>`). 26 of market-risk's 68 function
  names did not match a real endpoint, and 4 real ones were missing. The skills
  are now rendered by `scripts/sync_skills.py` from `portal/functions.json` and
  the live OpenAPI schema: a setup section (key, REST/client/MCP call shapes,
  errors, the 10-calls/day free quota), two worked examples per domain that
  `tests/test_skill_examples.py` re-runs against the real app, one-line
  signatures with defaults, and `references/functions.md` with every
  parameter's type and bounds. Hand-written domain caveats (regulatory
  constants, known limitations, citations) are carried over verbatim in
  `scripts/skill_specs/<skill>.tail.md`. `tests/test_skills_sync.py` fails when
  a skill drifts from the catalog. Plugin versions: 1.1.0 (regulatory 1.2.0).

- **Claude plugins: the 5 `arch-*` skills no longer present themselves as
  general-purpose** — their descriptions matched generic FastAPI/Redis/Numba
  questions, so Claude suggested them to people who were not working on pyvar.
  They are contributor guides; the descriptions and a "Who this is for" note now
  say so. Expect fewer installs of these five, not a regression.

- **Portal "Try it" panel: percentage-parameter labels** — 120 parameters
  across 107 functions that are entered as a decimal fraction representing
  a percentage (`confidence_level=0.99`, `recovery_rate=0.4`,
  `buffer_ratio=0.025`, ...) had no unit indicator on their form label at
  all. Verified against each parameter's own engine docstring (never
  guessed from the name alone — `beta`/`rho` are reused for a genuinely
  non-percentage quantity in one function each, and were excluded there).
  Labels now show a `(decimal, %)` hint; the input itself is unchanged —
  still takes `0.99`, never `99` — so no existing integration or saved
  request breaks. New `scripts/data/percentage_params.json` (hand-reviewed,
  same convention as `function_formulas.json`) feeds
  `scripts/generate_function_catalog.py`'s `is_percentage` field into
  `portal/functions.json`; `portal/pyvar.js` renders the hint.
- **Stale "382 functions" figure in the live plugin marketplace listing** —
  `.claude-plugin/marketplace.json`'s top-level bundle description (what
  `/plugin marketplace add fibtecltd/pyvar` shows) still said 382, the
  exact number `docs/p9-function-catalogue-reconciliation.md` already
  flagged as not-current back in August. Corrected to 385, matching every
  other external-facing count (portal, submission content doc). Deliberately
  left `pyvar-market-risk`'s own "68 functions" figure alone — verified
  it's a considered, already-documented count (67 mapped real routes + 1
  non-route pipeline entry, 4 legacy duplicate routes intentionally
  uncovered), not an error; see that doc's new follow-up section for the
  full per-function mapping that resolves its own previously-open question.

## [0.2.0] — 2026-09-07

### Added

- **`pyvar-client` CLI** — `pip install pyvar-client` now also installs a
  `pyvar` command (stdlib `argparse` only, no new dependency). Generic
  JSON-params dispatch (`pyvar <domain> <function> --params file.json`) over
  the existing generated SDK namespaces, so it covers all 385 methods with
  no separate codegen step; `var` gets its own `submit`/`poll`/`compute`
  sub-subcommands mirroring `client.var`. See `pyvar-client/README.md`'s
  `## CLI` section. Published as `pyvar-client` v0.1.1.
- **Chatbot approve-button groundwork** — `pyvar-pipeline-approval-raw` (a
  new, narrowly-scoped SNS topic + `NotificationRule` carrying only
  `codepipeline-pipeline-manual-approval-needed`) and
  `pyvar-{env}-approval-action-relay` (a new Lambda reformatting that native
  event into a Chatbot `custom`-schema notification, republished onto the
  existing `pyvar-pipeline-notifications` topic). Groundwork for an actual
  Approve/Reject button in Slack via AWS Chatbot Custom Actions — attaching
  the button itself is a console-side step, not yet done. See
  `docs/p9-pipeline-approval-gate-status.md`'s 2026-08-24 update.
- **Daily JWT-issuance email report** (#328) — `users.verified_at` (0006
  migration) makes token issuance countable per-day; a
  `GET /internal/token-report` endpoint exposes today's and cumulative
  counts; a per-environment scheduled Lambda + SES email
  (`pyvar-cdk/stacks/token_report_stack.py`, 07:00 UTC) reports them to
  `info@pyvar.com`. Dev and prod each send their own report rather than one
  combined email, since the two environments are fully isolated (separate
  VPCs/SES identities).

### Fixed

- **`TokenReportStack` (#328) was never actually deployed by the pipeline** —
  it was added to `pyvar-cdk/app.py`'s standalone stack list but not to
  `PyvarDeployStage` (the pipeline's real deploy graph), so the pipeline
  never learned the stack existed and silently never created it in either
  environment. Added there too, `stack_name=` pinned to match the standalone
  stack exactly so this updates the existing stack in place.
- **Migrations introduced in the same commit as the code needing them were
  silently never applied** — the migration step ran
  `ecs run-task --task-definition <family-name>`, which resolves to
  whatever task-definition revision was already ACTIVE (the *previous*
  deploy's image), because this step runs *before* the same stage's
  `ApiStack` deploy registers a new revision pointing at the image this
  pipeline run just built. `0006_user_verified_at` (#328) hit exactly this:
  the pipeline reported a clean success while the column was never created
  in dev or prod. Fixed by cloning the family's current task-def with only
  the image swapped to this run's freshly-built one, registering that as a
  one-off revision, and running that specific revision ARN instead of the
  bare family name.
- **`TokenReportStack`'s Lambda couldn't actually send email** — confirmed
  live in dev: `ses:SendEmail` 403'd against the configuration-set resource
  despite `ses_identity.grant_send_email()` already being in place. AWS
  additionally authorizes `SendEmail` against the configuration-set itself
  whenever the identity has one attached as its default — the same gap
  `api_stack.py`'s own ECS task role grant had already hit and documented.
  Added the matching second grant here.

- **`crr2_large_exposure_limit`** — `is_institution` was accepted (its own
  docstring said it "affects the absolute alternative limit") but never
  actually applied: the function only ever ran the 25%-of-Tier-1 ratio
  test. CRR2 Art. 395(1) requires, for an institution counterparty (or a
  connected-client group including one), the limit to be the HIGHER of
  25% of Tier 1 capital or EUR 150m — now implemented. Default
  (`is_institution=False`) is unchanged. Verified against Art. 395(1) via
  two independent secondary sources after this environment's network
  egress proxy blocked direct fetches of every primary EU-legislation
  host tried.
- **`asset_swap_spread`** — `bond_price` was accepted but never used; the
  spread was always computed against `face_value` (par), silently wrong for
  any bond not trading at par relative to the standard market convention
  (O'Kane, 2000, "Introduction to Asset Swaps"). Added an opt-in
  `use_market_price: bool = False` parameter — default behaviour
  (par-referenced) is unchanged for every existing caller; passing
  `use_market_price=True` uses the bond's actual dirty price instead.
- **`bond_pricer_floating_rate`** — `maturity` was validated only as `> 0`
  and never reconciled against the actual number of coupon periods priced
  (`len(reference_rates) / frequency`), so an internally inconsistent call
  (e.g. 8 quarterly reference rates with `maturity=3.0`) silently priced the
  wrong schedule instead of failing. Now raises `ValueError` on mismatch;
  every previously-consistent call is unaffected.
- **`combined_stress_scenario`** — could not express BCBS 238's regulator-set
  retail deposit stability categories (stable/less-stable buckets, each with
  its own rate); only a single blended scalar retail run-off rate was
  possible. Added opt-in `retail_deposits_by_category`/`retail_runoff_rates`
  arrays (supplied together, validated to sum to `retail_deposits`) computing
  a BCBS-238-shaped categorised outflow instead. Default behaviour
  (arguments omitted) is unchanged.
- **`transaction_cost_analysis`** — even with `decision_price` supplied, the
  result was a delay+execution partial implementation shortfall, missing
  Perold's (1988) unexecuted-share opportunity-cost leg entirely (no
  cancellation price/quantity was modelled). Added opt-in
  `unexecuted_quantity`/`cancellation_price` parameters (supplied together,
  requiring a scalar `decision_price`) adding `opportunity_cost[_bps]` and
  `total_implementation_shortfall[_bps]` covering the full original order
  (executed and unexecuted). Default behaviour is unchanged.
- **`compute_rolling_var`'s caveat catalogue entry** — claimed the docstring
  called this an "expanding window" while the code used a trailing window;
  the docstring was already corrected in PR #301 and has said "fixed-length
  trailing window" ever since. The catalogue entry was never updated to
  match, so it described a mismatch that no longer exists. Corrected to
  reflect current reality — no code change, since none was needed.
- **`creditmetrics_portfolio_model`** — was a pure pass-through to
  `credit_var_monte_carlo`, not a distinct multi-state CreditMetrics model.
  Added `transition_matrix`/`current_rating`/`state_loss_pct` as an opt-in
  group implementing Gupton, Finger & Bhatia (1997)'s actual asset-return
  discretisation: each obligor's simulated asset return migrates through its
  own transition-matrix row to a rating state, not just default/survive.
  Verified two ways: an economic sanity check, and a bit-for-bit cross-check
  where a single-rating-per-obligor transition matrix reduces the new
  multi-state kernel to byte-identical output against the old two-state
  path given the same seed. Default (all three omitted) is the unchanged
  pass-through.
- **`downturn_lgd_adjustment`** — multiplicative scaling was the only
  implementation, even though the docstring already documented the
  EBA/GL/2019/03 additive fallback formula (the CRR Art. 181 alternative)
  without ever wiring it in. Added `method="additive"` using that exact
  documented formula. Default (`method` omitted) is unchanged.
- **`business_continuity_risk_score`** — `rpo_hours` was accepted and
  range-validated but had zero effect on the score: RPO risk had nothing to
  be measured against without a target. Added `rpo_target_hours` (the
  maximum tolerable data-loss window, ISO 22301 / DRI International BCM
  practice); when supplied, the pre-BCP-maturity risk becomes the worse of
  the RTO and RPO breach severities. Default is unchanged.
- **Redis clients hardened against ElastiCache Serverless idle-connection
  resets** (#322) — the result-cache and rate-limit-storage clients are
  long-lived singletons whose pooled connections sit idle between requests;
  ElastiCache Serverless's proxy layer silently drops idle connections,
  producing a bare `ConnectionResetError` on the next write (Sentry issue
  a5ebcb89, dev). Added `health_check_interval` to ping stale connections
  before reuse and a short-capped retry on `ConnectionError`/`TimeoutError`,
  without violating either client's fail-open "never slow a request" design.
- **Celery result-backend socket timeouts, and reads moved off the event
  loop** (#323) — `get_var_result` read `AsyncResult` state/result/kwargs
  synchronously inside an async handler, with no socket timeout configured
  on the Celery Redis result backend. A stalled write to a connection
  ElastiCache Serverless had silently dropped (same root cause as #322,
  Sentry issue cdb4c0e5, dev) blocked the *entire worker event loop* until
  the kernel's own TCP retransmission timeout gave up — freezing every
  other in-flight request on that process, not just the one polling. Added
  the same socket-timeout tuning as #322 to the Celery result backend, and
  moved the blocking reads into a threadpool via Starlette's
  `run_in_threadpool` so a stall is now bounded to the requesting thread.
- **Sentry no longer paged for the handled cache fail-open path** (#327) —
  the ElastiCache idle-connection reset (same root cause as #322/#323,
  Sentry issue 5d53be95, prod) was already caught and swallowed
  (fail-open, request still succeeds), but `logger.exception()` still
  promoted it to a Sentry ERROR event whenever the #322 retry budget lost
  the race against the proxy's own reconnect time. Downgraded to
  `logger.warning()` for this known/handled condition, and added
  `CacheReadError`/`CacheWriteError` CloudWatch metrics so frequency stays
  trackable without alert noise. No retry/functional behaviour changed.
- **`pyvar-client-publish.yml`** — declaring `permissions: { id-token: write }`
  zeroed every other default `GITHUB_TOKEN` scope, so `actions/checkout`
  couldn't read this private repo (`Repository not found`) on the first real
  `pyvar-client-v0.1.0` tag push. Added `contents: read`.
- **`pyvar-client` README** — the License section linked `[LICENSE](LICENSE)`,
  a relative path that resolves fine on GitHub but renders as a dead link on
  PyPI's project page (PyPI doesn't rewrite relative markdown links against
  the repo). Points at the GitHub blob instead. Published as `pyvar-client`
  v0.1.2.

### Security

- **Registration abuse gaps** — `POST /auth/register` had no disposable-email
  domain check and no rate limiting at all, unlike every other endpoint (which
  goes through slowapi via `enforce_compute_rate_limit`/
  `enforce_public_rate_limit`). Added a vendored, config-extensible
  disposable-email blocklist checked before any DB write or SES send, and a
  dedicated `enforce_register_rate_limit` (IP-keyed, its own
  `rate_limit_register_per_hour` config knob). Both follow the existing
  never-reveal-why-it-failed pattern: same generic 202 response either way.

## [0.1.0] — 2026-08-22

Initial public release. 385 risk functions across 8 domains, exposed as a
REST API and served through an async Celery/SQS job pipeline on AWS. See
`portal/functions.json` for the live, canonical function list and
`docs/pyvar_release_plan.md` for the full P1–P9 build history.

### Added

- 385 risk functions across 8 domains: Market Risk, Derivatives & Pricing,
  Credit Risk, Portfolio Analytics, Operational Risk, Liquidity Risk,
  ALM & Balance Sheet, and Regulatory & Compliance.
- Numba JIT-accelerated Monte Carlo VaR/ES engine, with antithetic-variate
  sampling and randomized-QMC (Sobol) pricing for low-dimensional
  derivatives kernels, and a Heston-companion control variate for the
  rBergomi Monte Carlo pricer.
- Bump-and-reprice Greeks (delta/gamma/vega/theta/rho), opt-in via
  `greeks=True`, for exotic option pricers and stochastic-volatility
  Monte Carlo pricers.
- Celery/SQS async job pipeline on AWS (ECS Fargate + EC2 Spot), with a
  `var_jobs` audit log recording every submission and completion.
- Minimum-viable account flow: email → verification → JWT, with tier-aware
  rate limiting (slowapi) and S3 result offload for large payloads.
- AWS CDK infrastructure: VPC + endpoints, Aurora Serverless v2, SQS FIFO
  + DLQ, ECS Fargate/Fargate Spot API, CloudFront + WAF, and a
  self-mutating CodePipeline for CI/CD.
- Cost-allocation tagging (`CostComponent=spot-worker-compute`) isolating
  Spot worker compute cost in AWS Cost Explorer from other EC2 line items.
- Reproducible benchmark harness (`scripts/p7_bench.py`) for the hottest
  Monte Carlo kernels, with fixed seeds/inputs — see
  `docs/p7-numba-profiling-results.md`.
- `tests/validation/` — cross-validation suite against QuantLib and
  published worked examples, with documented scope and limitations.
- `pyvar-client` — a typed Python SDK covering all 385 endpoints across the
  8 domains, with retry/backoff, typed exceptions, and a blocking
  `client.var.compute(...)` convenience wrapper over the one async job
  flow. Source-available in this repo at launch, and published to PyPI on
  2026-08-24 (https://pypi.org/project/pyvar-client/) — see
  `docs/pyvar_release_plan.md` for the PyPI Trusted Publisher bootstrap
  history.

### Fixed

Pre-launch regulatory corrections, found and fixed before any external
release:

- **Solvency II SCR credit-risk formula (Art. 200–201)** — corrected an
  error that understated required capital by roughly 79%.
- **rBergomi kernel** — added the missing fractional-Brownian
  autocovariance structure the model requires.
- **EMIR clearing obligation scope** — financial counterparties are now
  correctly in scope for all asset classes, not evaluated per-class.
- **IRRBB standard shocks** — recalibrated to the BCBS d578 (2024) values.

Pre-launch infrastructure corrections, found during a post-domain-cutover
audit — every deployed environment (dev and prod alike) had been calling
or linking to a hardcoded dev-only domain regardless of which environment
was actually running:

- **Lambda-to-API calls** — the scheduled demo-publisher and SES-
  suppression Lambdas called dev's API from every environment, causing
  prod's calls to fail outright on a guaranteed JWT signature mismatch
  (dev and prod sign with separate secrets).
- **Verification email links** — pointed at a stale, pre-cutover dev
  CloudFront domain in every environment instead of the environment's own
  real domain.
- **Portal client** — `portal/pyvar.js` hardcoded the same dev domain for
  every API call; replaced with a relative path, so the browser client
  always talks to whichever environment actually served the page and
  can't drift out of sync with it again.
- **Sentry trace sampling and structured-log rendering** — both compared
  the deployment environment against long-form values ("production"/
  "development") that never match what's actually injected (the short
  forms "prod"/"dev"), so prod silently over-sampled traces at 100%
  instead of the intended 10%, and the JSON-vs-console log renderer
  choice for deployed environments only worked by coincidence.

### Security

- **CORS allowlist reflected arbitrary Origins with credentials enabled**
  — the allowed-origins list picked between a wildcard and a single
  hardcoded domain based on a debug flag that was never actually `False`
  in any real deployment, so every environment reflected any request's
  Origin header back with `access-control-allow-credentials: true`.
  Replaced with an explicit per-environment allowlist, and dropped
  `allow_credentials` entirely — this API authenticates via Bearer JWT
  only, never cookies, so it protected nothing.

### Changed

- Removed misleading or false regulatory citations across engine
  docstrings and `CLAUDE.md`; documented genuine no-published-source
  limitations directly in the affected module docstrings rather than
  citing sources that don't actually support the implementation.
- Restructured circular/tautological validation tests that were asserting
  against themselves rather than an independent reference.
