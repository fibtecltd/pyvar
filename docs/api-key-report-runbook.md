# API-key report: how many keys each account has been issued

Tool: `scripts/api_key_report.py` (ops wrapper `scripts/ops/api-key-report.sh`), task side `scripts/api_key_report_task.py`,
tests `tests/test_api_key_report.py`. Owner-run, by hand. The same list also goes out in the daily report mail (section 5).

## 1. What it answers, and what it cannot

One CSV, `email,keys_issued`: the number of `api_keys` rows per account since the start. Rows are never deleted
(CLAUDE.md 3.3) and a revoked key only gets `revoked_at`, so revoked and expired keys are counted. Accounts with an erased
e-mail (NULL) are summed into one row `(erased accounts: N)`. Operator-minted keys (smoke tests, stress runs) count too.

It cannot count sign-in tokens: the 60-minute session JWTs (e-mail link, Google, the Stripe return), stream tokens, trial
tickets and internal tokens are not stored per account. The daily token report counts verified accounts, one per account.
Counting session tokens would need a code change that records each issue.

## 2. Running it

```
scripts/ops/api-key-report.sh run --env prod --out ~/reports/api-keys-$(date -u +%F).csv            # dry run
scripts/ops/api-key-report.sh run --env prod --out ~/reports/api-keys-$(date -u +%F).csv --apply    # asks you to type: prod
```

The dry run only reads (task definition and API service) and prints the plan. With `--apply` it makes a one-time RSA
key pair, starts ONE task, waits (default 300 s, `--timeout`), reads the task's log, decrypts, checks and writes the CSV
(new file, mode 0600, never overwritten), and deletes the private key. It prints counts only; open the file for the
addresses. One ledger line per run (counts, operator, environment, last 4 characters of the task id; never an address)
goes to `~/.pyvar/api-key-reports.jsonl` (`PYVAR_KEY_REPORT_LEDGER` or `--ledger`). Cost: about $0.0003 and 30 seconds.

Needs the AWS CLI signed in with `ecs:DescribeTaskDefinition`, `ecs:DescribeServices`, `ecs:RunTask`,
`ecs:DescribeTasks`, `iam:PassRole` for the migration roles, and `logs:GetLogEvents`. Exit codes: 0 done (or dry run), 2
refused by a guard, 5 the run or the check failed.

## 3. Why it is safe

- The query runs in a one-off of the `pyvar-<env>-migrate` task, which holds the database secret and nothing else; the script
  refuses a task definition that holds more. Two plain SELECTs in a READ ONLY session with a 30 s timeout; the task refuses
  any other SQL text before it connects. No API, CDK or database change.
- The task prints only ciphertext and a counts-only summary line, so no address reaches the log group (one-month
  retention). Once the private key is deleted at the end of the run, that ciphertext cannot be read by anyone.
- The file's row count and key total must equal the task's own summary, or nothing is written. A task that has not
  finished by the deadline is left alone (never stopped by this script); re-run when it has ended.
- An address starting `=`, `+`, `-` or `@` gets a leading `'` in the file so a spreadsheet cannot run it as a formula;
  the printed counts say how many.
- The file holds personal data (UK GDPR): keep it private, delete it when done, do not commit it.

## 4. Failure modes

| Symptom | Meaning |
|---|---|
| refused: acting on prod needs --yes-prod | use the wrapper, or pass `--yes-prod` |
| failed: ...holds more than the database secrets | someone added a secret to the migrate task; read the diff before using it |
| failed: task exited with code N | read the migrate log group for that task id; nothing was written |
| failed: still running after N s | the task was not stopped; check it in ECS, then run again |

## 5. In the daily report mail

Owner's decision of 2026-12-23 (it replaces "do not schedule it to e-mail the result"): the daily report to
info@pyvar.com (07:00 UTC, one mail per environment) carries the counts in its text and the CSV as an attachment.
The token count and the subject's date are for the last full UTC day; the key counts and the CSV (named by the day it
was sent) are as they stand at the time of sending.

- The text also gives the accounts and keys by account type (owner's request, 2026-12-31): free, educational, pro and
  enterprise, always all four, and any other type that holds a key. Only accounts with at least one key are counted,
  so the lines and the erased accounts add up to the totals. The type is the one that counts at the time of sending: an
  education grant that has ended is free. Under each type come its accounts as `email,keys_issued`, in the CSV's order, so
  the text of the mail holds addresses as the attachment does. The CSV has no type column.
- The script in this runbook is not what runs there. The API reads the same counts itself (`api/key_report.py`,
  `GET /api/v1/internal/key-report`) and the report Lambda (`pyvar-cdk/lambda/token_report_publisher`) mails them.
  `tests/test_key_report.py` holds the two CSVs byte for byte equal; change both or neither.
- The route lists addresses, so it takes a report token only (`aud` "pyvar-report", 10 minutes, no tier): a session,
  an API key, an "internal" token and an admin token are refused. The Lambda signs it with the environment's JWT secret.
- If the list cannot be read, the mail still goes, says `NOT AVAILABLE today` and the status; the Lambda logs the same.
- **Every mail is a full list of addresses in the company mailbox** (Aruba; privacy page section 9 says so). Keep them
  short-lived: set a mailbox rule that deletes these reports after a few days, or delete old ones by hand (each day's
  mail replaces the one before). Erasing an account means deleting the earlier report mails and emptying the bin
  (`scripts/account_erase.py` says so), and the privacy page promises an address is gone within one month.
- To stop it: revert the change that added it. The token counts mail is the same as before without it.
