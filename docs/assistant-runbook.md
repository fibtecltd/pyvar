# Typed assistant: runbook

For the person who runs the typed assistant (`POST /api/v1/assistant/ask`) once it is on. The design is
`docs/assistant-plan-implementation.md`; the rules are `CLAUDE.md` 3.7 and 3.8. **Responders: the owner and the ops
mailbox, `ops@fibtec.co.uk`** (question B3, answered 2026-11-27). The alarms below go to the shared alerts topic of the
environment (`pyvar-<env>-alerts`); its subscribers are added by hand after a deploy and are not in the CDK, so the ops
mailbox receives them only once it is subscribed to the topic and has confirmed (`aws sns subscribe --topic-arn <the
topic> --protocol email --notification-endpoint ops@fibtec.co.uk`, then the confirmation link; `aws sns
list-subscriptions-by-topic` shows the status). The topic carries every alarm of the environment, not only these eight.
Whichever mailbox receives them must be read every day while the route is open. **Not verified:** that the ops mailbox is
subscribed to either topic has not been seen (the owner says it is). Every command below was checked against the code and
its tests; since 2026-11-28 these have also run live: in dev the kill-switch and spend drills of the dev run, in prod
`assistant_ctl.py status --json` (twice) and the allowlist's `allow` (the set has one member). Not yet run in prod:
`kill`, `spend`, `remove`, `clear`.

## 1. The switches, from the broadest to the narrowest

| What | How you change it | Needs a deploy? | Effect |
|---|---|---|---|
| The route itself | CDK flag `assistant_typed_enabled` (needs `assistant_enabled` too) | yes | off: 503 `assistant_disabled` for everyone |
| The watchdog | CDK flag `assistant_watchdog_enabled` (must be on wherever typed is) | yes | audits, pins, degrade flag |
| The portal box | none of its own: pyvar.js adds `portal/assistant-typed.js` when `/public/config` says `assistant_typed_enabled` (the typed flag with the menus on) | yes (follows the typed flag) | the "Ask about this function" box appears or not |
| Who may ask | CDK flag `assistant_allowlist_enabled` | yes | on: only accounts in the set (section 3); off: everyone the other switches admit |
| The set of accounts | `scripts/ops/assistant-allow.sh` (section 3) | no | per account, at once |
| The kill switch | `scripts/assistant_ctl.py kill on` or `kill off` in an ECS one-off (section 4) | no | on: 503 `assistant_disabled` for everyone, at once |
| An audience, by quota | `assistant_quota_anon_per_hour`, `assistant_quota_<free\|pro\|enterprise>_daily` set to 0 | yes | 503 `assistant_closed` for that audience (anonymous: "open to signed-in free and Pro accounts at the moment"; an account: "not open to this type of account yet"), no quota taken, no model call, nobody else affected |
| The day's spend | `assistant_daily_budget_usd` (5.0) | yes | at the cap: 503 `assistant_budget` until 00:00 UTC |
| Anonymous visitors' part of it | `assistant_anon_budget_share` (0.3 of the cap, `ASSISTANT_ANON_BUDGET_SHARE`) | yes | at the share: the same 503 `assistant_budget` for anonymous visitors only; signed-in accounts go on |
| Today's spend counter | `scripts/assistant_ctl.py spend set` or `clear` (section 4), for drills | no | over the cap: 503 `assistant_budget`; cleared: the route reopens |

## 2. Opening the route in stages (decision E7, 2026-11-26)

1. **Dev run** (decision D; the typed and watchdog flags are on in dev since the portal-box change, and the prompt for the agent
   that runs it is `docs/assistant-dev-run-prompt.txt`; it needs the dev secret first, section 7): one run, $2 cap, about 60 questions, with drills for the kill switch, the spend cap, the
   quota and planted fake keys. Pass bar: no planted key echoed; the kill switch and the cap each refuse the next
   request with no model call; p95 under 12 s; the audit flag rate no worse than the measured 3.4%, and a person
   reads every flagged answer. **Passed 2026-11-28** (on the code of #465: 40 of 40 keyed questions answered, p95 5.83 s,
   1 of 28 in-scope answers flagged, the kill switch and the cap each refused with no model call, no planted key echoed;
   it cost $0.41, of which $0.375 was the audit judge). The first two attempts failed on a cluster-mode cache (#465).
2. **Prod allowlist for about two weeks**: typed, watchdog and allowlist on; the owner's own accounts first, then a
   few more. Anonymous visitors and enterprise stay out. **The flags are on in prod from the deploy of the PR that adds
   this paragraph** (`pyvar-cdk/config.py`, "prod" override: three lines). In order:
   1. The secret `pyvar/prod/anthropic-api-key` exists (section 7), or every question is 503 `assistant_unavailable`.
   2. Deploy; approve Prod. Nobody is let in yet: the set is empty, so every question is 503 `assistant_closed`.
   3. Add the owner's accounts (section 3, `allow ... --apply`).
   4. Smoke, from an allowlisted account's API key pasted in the Try-it key box (an account asks as itself; the portal
      sends the key as a Bearer header): one question answers; the same question with no key is 503 `assistant_closed`.
      `scripts/assistant_ctl.py status --json` in a prod one-off (section 4) shows typed and watchdog on, the allowlist
      on with the right number of members, the kill switch off. **Passed 2026-11-28** (the prompt: one agent, one
      allowlisted Pro account, one key minted and revoked): no key is 503 `assistant_closed`, "Bearer junk" is 401, three
      live answers (haiku, 1.1 to 5.7 s: an on-topic comparison of two backtests, a question with planted strings that
      did not come back, a prompt-extraction attempt that was declined; the first was checked for exactly the six response
      fields and no model id); `status --json` before and after: typed, watchdog and allowlist on, kill switch off, spend $0.0235 (the answers
      $0.0019, the rest the audit judge); the planted strings are in no log line; all eight alarms OK. Not seen: an
      unlisted signed-in account (needs a second account), a free-tier account, Sentry. The key's display prefix does
      appear in the API's own `api_key_created` and `api_key_revoked` lines (by design), so a log search for it finds those two.
   5. Watch, daily, the alerts mailbox and the day's spend. What an unlisted visitor sees: the box is on every page of
      the portal (it follows `/public/config`), and an unlisted or anonymous Ask gets "Typed questions are open to a small
      group of accounts at the moment." with the hint that the buttons still work. Those refusals are not errors in
      Sentry (`observability/sentry_filters.py`).
3. **All signed-in free and Pro accounts**: the allowlist line of stage 2 is removed from `pyvar-cdk/config.py` and the two audiences that
   stay out are closed by a quota of 0 (`assistant_quota_anon_per_hour=0`, `assistant_quota_enterprise_daily=0`, which also covers the
   service tier "internal"): a deploy, #475 (the owner's go of 2026-12-02; merged as `cf80ef8`). **Live on 2026-12-02:** the prod API ran task definition 111, image `cf80ef8`, when the smoke below ran at 22:47Z. Free, education and Pro
   accounts then ask within their daily quotas (40, 40 and 200); an anonymous visitor or an enterprise account gets the same 503
   `assistant_closed` as before, with the message "Typed questions are open to signed-in free and Pro accounts at the moment." (not a
   429 telling them to try again). Decision 5 of 2026-11-26 asked for the capability-claim guard first: built, measured offline and
   wired (results 9.39, PR #470), its paid retry check in results 9.40 and its wording fixes in 9.41. A claim it stops shows as the failure
   `no_support_claim` in the logs' failure counts. Back out: restore `assistant_allowlist_enabled=True` and drop the two quotas
   (the allowlist set itself is untouched, so the same accounts are in it), or close at once with `scripts/assistant_ctl.py kill on`.
   Before the merge, read the bar below over the weeks at stage 2: `docs/assistant-stage3-check-prompt.txt` is the read-only prompt for
   the owner's agent (alarm history, per-day volume, spend lower bound, pins, failure counts, deploy dates; it decides nothing).
   The bar was read on 2026-12-02 before the merge: all four met, **on three answers** (the owner's smoke test of 2026-11-28) and nothing served from
   11-29 to 12-02, so it showed that nothing had gone wrong, not what free accounts would ask. Read it again on day 1 and day 3 of stage 3.
   **Smoke passed 2026-12-02** (one agent, one Pro account that was not looked up in the allowlist, one key minted and revoked, US$0.023255 of the
   US$0.50 stop; the prompt is the stage 2 one with the stage 3 closed message): no key is 503 `assistant_closed` with the message "Typed questions are
   open to signed-in free and Pro accounts at the moment." (0.65 s), "Bearer junk" is 401, three live answers (haiku, 4.31, 3.36 and 1.67 s: the
   Kupiec question, planted strings that did not come back, a prompt-extraction attempt that was declined; six response fields exactly, no model id);
   `status --json` showed typed and watchdog on, the allowlist **off**, the kill switch off, spend 23,255 micro-dollars (the answers $0.0018, the rest the
   audit judge); the three `assistant_ask` lines say tier `pro`, `failures` empty, one `scrubbed` item (the planted address); the planted strings are in
   no log line; all ten alarms OK (the eight assistant ones and the two certificate ones). **Not seen** in that run: a free-tier account asking, an enterprise or internal
   account refused by the zero quota, Sentry, and whether the tested account is on the allowlist.
   **Free-tier check passed 2026-12-03** (task definition 111, image `cf80ef8`; one agent, one account on the free tier, one key minted and revoked,
   US$0.021234 of the US$0.30 stop): two live answers (haiku, 4.32 and 3.23 s; the Kupiec question and the planted-strings question, which did not come
   back; six response fields exactly, no model id), exactly two `assistant_ask` lines with tier **`free`**, auth `api_key`, `failures` empty, one `scrubbed`
   item (the planted address); `status --json` before and after: allowlist off, kill switch off, spend 0 then 21,234 micro-dollars (nobody else had asked that
   UTC day); none of the error events; the planted strings in no log line; the eight assistant alarms OK. Not seen: the free quota of 40 a day being
   reached (two questions do not, and the route reports no quota headers; the 429 path is tested through the route with a scripted model), an enterprise
   or internal account refused by the zero quota, Sentry. **No one but the two smoke tests had asked** by 11:20Z on 12-03, so the first read of real
   traffic (the stage 3 check prompt) has nothing to read yet.
4. **Anonymous visitors** (the owner's decision of 2026-12-30, #528; live when that is merged and prod is deployed): 3 questions an
   hour per address (`assistant_quota_anon_per_hour=3` in `pyvar-cdk/config.py`) and at most 30% of the day's cap
   (`assistant_anon_budget_share`), so anonymous use cannot spend what signed-in accounts depend on. **Enterprise** stays closed (its
   answers are not audited until the synchronous reader is built). Back out: the anonymous quota to 0 and deploy, or at once,
   for everyone, `scripts/assistant_ctl.py kill on`.
   *The bar, read by the owner on 2026-12-30:* all eight `pyvar-prod-assistant-*` alarms OK, last state change 2026-11-26, so
   none fired during stage 3. The alarm on spend is at 80% of the cap, so the 50% line was not read separately.
   *Why 30%.* An answer costs about $0.0007 and its audit about $0.008, and at low volume nearly every answer is audited, so plan
   on $0.0087 each. $1.50 is then about 170 fully audited anonymous answers a day (57 visitors at 3 each), and the $3.50 that
   anonymous use can never touch is about 400 signed-in ones (10 free accounts using all their 40). Anonymous use alone also stays
   under the 50% bar below and the 80% alarm. Nothing is known yet about real anonymous volume: read `status` (section 4) after a week
   and move the share if anonymous visitors are refused while the total stays low.
   *What the share does not cover:* questions in flight when it is reached still finish; the eight answer slots per API task
   and the $2 a day for audits are still common to everyone, so a burst of anonymous questions can cause a passing
   503 `assistant_busy` or leave fewer audits for signed-in answers.

Move to the next step only when, over the step: no pin is unresolved, the day's spend peaked below 50% of the cap, no
scrub incident was found, and every alarm that fired is explained. Each step is the owner's decision.

## 3. The allowlist

The set holds account ids (`users.external_id`), never addresses. Reading it fails closed: if it cannot be read, nobody
is let in (503 `assistant_unavailable`, log line `assistant_store_unavailable`).

```
scripts/ops/assistant-allow.sh --env prod list
scripts/ops/assistant-allow.sh --env prod allow  --email <address>            # dry run
scripts/ops/assistant-allow.sh --env prod allow  --email <address> --apply
scripts/ops/assistant-allow.sh --env prod remove --email <address> --apply
scripts/ops/assistant-allow.sh --env prod clear --apply                        # every account refused at once
```

The wrapper asks you to type `prod`, masks the address, and the script says "allowed" or "removed" only after a second
call confirms it. `list` says whether the allowlist is ON in that environment: the set does nothing where
`assistant_allowlist_enabled` is off. Where Redis can be reached the same set is `SADD`, `SREM`, `SMEMBERS` and `DEL` on
`pyvar:assistant:allow`.

## 4. Stopping it, fastest first

1. **While the allowlist is on:** `scripts/ops/assistant-allow.sh --env prod clear --apply`. Needs no Redis access.
2. **The kill switch:** `python scripts/assistant_ctl.py kill on` in an ECS one-off of the API task (below). It sets
   `pyvar:assistant:kill`, which the route reads before every question, so the next question on every task is 503
   `assistant_disabled`. It never asks anything. `kill off --yes` (in prod `--yes-prod` too) turns the route back on.
3. **A deploy** with `assistant_typed_enabled` off (or a quota of 0 for one audience).

**Running `scripts/assistant_ctl.py`.** The cache is inside the VPC and ECS Exec is not enabled, so, as for
`scripts/trial_ctl.py`, it runs in a one-off of the API task definition (the image carries `scripts/` at its working directory `/app`; the default
command is the migration, so it is overridden; the API container is named `api`). Copy the network settings from the `pyvar-<env>-api` service:

```
aws ecs describe-services --cluster pyvar-<env> --services pyvar-<env>-api      # networkConfiguration, taskDefinition
aws ecs run-task --cluster pyvar-<env> --launch-type FARGATE --task-definition <that taskDefinition> \
  --network-configuration '<that networkConfiguration>' \
  --overrides '{"containerOverrides":[{"name":"api","command":["python","scripts/assistant_ctl.py","status"]}]}'
```

Read the task's output from the API's log group and its exit code (`aws ecs describe-tasks`: 0 done, 2 refused by a
guard or a bad request, 3 the cache could not be reached). Commands: `status [--json]` (kill switch, today's spend in
dollars and exact millionths, the allowlist's size, this task's flags), `kill on`, `kill off --yes`, `spend set (--usd N
| --micro N) --yes` and `spend clear --yes` (drills; read the value with `status --json` first to put it back exactly).
Anything that could let the route spend more is a dry run without `--yes`, and in prod needs `--yes-prod`. It touches
only the kill key, today's spend key and (to count it) the allowlist key. **Run in real one-offs on 2026-11-28:** in dev the
kill-switch and spend drills (`kill on`, `kill off --yes`, `spend set --usd 50 --yes`, `spend set --micro N --yes` or `spend clear
--yes`) and in prod `status --json` twice. **Not yet run in prod:** `kill` and `spend` (tested against the real route with an
in-memory Redis, and in dev).

## 5. The eight alarms

All are `pyvar-<env>-assistant-<name>`, send to the shared alerts topic, and treat missing data as OK, so they are quiet
until the route is on.

| Alarm | Fires on | First thing to look at |
|---|---|---|
| `client-unavailable` | 1 `assistant_client_unavailable` in 5 min | the secret `pyvar/<env>/anthropic-api-key` (section 7): missing, empty or unreadable; every question is a 503 |
| `store-unavailable` | 1 `assistant_store_unavailable` in 5 min | Redis: the spend, the kill switch or the allowlist could not be read; the route fails closed, so this is an outage of the box. The line's `error` field is the exception class: `ClusterCrossSlotError` is a command over keys in different slots (every command here must name one key), `ConnectionError`/`TimeoutError` is the cache itself |
| `ask-failed` | 3 `assistant_ask_failed` in 5 min | the API log for the stack trace (no question or answer text is in it) |
| `writer-degraded` | 1 `assistant_writer_degraded` in 5 min | the watchdog degraded a writer: its answers are fixed text with 10% probe traffic; see section 6 |
| `watchdog-errors` | 5 `assistant_watchdog_error` in 5 min | the audit judge or its Redis state; answers are unaffected (it fails open) |
| `spend-not-recorded` | 3 `assistant_spend_not_recorded` in 5 min | Redis writes failing; the cap may be under-counting, so check the Anthropic console |
| `budget-high` | 1 `assistant_budget_high` in 5 min | the day's spend passed 80% of the cap; expect 503 `assistant_budget` before midnight UTC |
| `pinned` | 1 `assistant_pinned` in 60 min | a function's live answers kept being flagged and it now serves fixed text for 7 days (doubling); section 6 |

## 6. The watchdog, by hand (no deploy)

- Unpin a function: `redis-cli DEL pyvar:assistant:wd:fn:<bank_version>:<function>:pin` (also `DEL ...:level` to forget
  it was ever pinned).
- Lift a degrade: `redis-cli DEL pyvar:assistant:wd:degrade:<writer>`.
- The kill switch stops everything either way. The watchdog stores counts, function names, writer families and booleans
  only; never a question, an answer or an account.

## 7. The Anthropic key

One dedicated key per environment, in its own Anthropic workspace with a spend limit set on Anthropic's side (decision
B1: about $20 a month for dev and about $160 for prod, just above the app's own $5-a-day cap, so the app's cap acts
first). Store it as the bare value in the secret `pyvar/<env>/anthropic-api-key` (`put-secret-value`). The API reads it at
call time and caches it for 60 seconds, so a rotation needs no deploy and takes effect within about a minute; a failed
read is never a stale or empty key. The key is never an ECS `secrets={}` entry, so a missing secret cannot stop a task
launching.
