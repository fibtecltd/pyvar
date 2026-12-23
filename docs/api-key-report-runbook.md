# API-key report: how many keys each account has been issued

Tool: `scripts/api_key_report.py` (ops wrapper `scripts/ops/api-key-report.sh`), task side `scripts/api_key_report_task.py`,
tests `tests/test_api_key_report.py`. Owner-run, by hand; there is no schedule (see section 5).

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

## 5. Making it regular

Run it by hand when needed. Do not schedule it to e-mail the result: that would put every address in a mailbox. If a
recurring job is wanted, write the CSV to a private bucket (the API task role can only read the results bucket today,
so that needs an infrastructure change) and keep the encrypted-output rule.
