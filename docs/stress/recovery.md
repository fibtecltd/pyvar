# If a stress run does not finish

Session 11 of the run (`prompts/prompt-11-cleanup-and-cost.txt`) is the agent's own clean-up, and it needs the agent to be alive. If the agent dies, is stopped, or runs out of time, use `scripts/stress/recover.py`. It looks first and changes nothing unless you say `--apply`.

```
python scripts/stress/recover.py                    # look: one line per check, nothing is changed
python scripts/stress/recover.py --apply            # stop the stress- tasks and resume Launch (the only two writes)
python scripts/stress/recover.py --run-id st-20261208   # only that run's tasks, and the simulator accounts to erase
```

Needs Python 3.9 or later (standard library only) and the AWS CLI v2 signed in to the **prod** account, from a checkout of master (until #480 is merged, of its branch). It reads and touches only `pyvar-prod*` names, because the account is shared. Exit codes: 0 every check is OK or FIXED; 1 something is wrong and was not fixed, or a check could not be read (NOT SEEN); 2 bad arguments or no AWS CLI. The MANUAL lines never change the exit code. Run it again after `--apply`: it should end with `result: 0 to look at`.

## What a failed run can leave

| Left behind | How it shows | `recover.py` | By hand |
| --- | --- | --- | --- |
| Generator or shadow tasks still sending load | `tasks` FOUND; the edge's per-address block; alarms | `--apply` stops every running task whose startedBy begins `stress-` (protocol section 7), and no other | nothing; the edge block clears within 300 s |
| Workers' **Launch process suspended** (the backlog step of session 7b; the trigger does not approve it, but a hand-started run may) | `launch` FOUND; the queue grows; `queue-age` alarm | `--apply` resumes Launch, and only Launch; another suspended process is named and left | if no worker starts within 5 minutes of the resume, say so in the results; never change min, max or desired by hand (CDK owns them, `tests/test_cdk_worker_floor.py`) |
| A worker killed by a drill | `capacity` FOUND (in service below desired) | nothing: the group replaces it in about 3 minutes | look again after 3 minutes |
| Jobs still in the queue, or a message in the dead-letter queue | `queue`, `dlq` FOUND | nothing: it **never purges** | the workers drain the queue; read a DLQ message's worker log before touching it |
| An API rolling deployment or an Aurora failover half done (7a) | `api`, `database` FOUND | nothing | both settle in minutes; if one does not, `aws ecs describe-services` events say why |
| Alarms in ALARM | `alarms` FOUND, with names and since when | nothing: it never sets an alarm's state | they clear when the metric recovers; one that does not is a finding |
| Simulator sign-ups (session 5: five rows) and the key-path account (session 1) | MANUAL lines with the exact commands | prints them, erases nothing | `scripts/ops/account-erase.sh --env prod --email <address>`: the dry run first, which must name exactly one account, then `--apply`; none found means nothing to erase |
| An assistant function pinned, a changed counter, a paused trial lane | a MANUAL line | nothing: it cannot reach the cache | read both with a one-off (`docs/assistant-runbook.md` section 4: `assistant_ctl.py status --json`, `trial_ctl.py status --json`) and compare with `prestate-prod.json` in the run's work folder; unpin by `docs/assistant-runbook.md` section 6 |
| `var_jobs` audit rows (at most 100 per RUN_ID) | a MANUAL line | nothing: no code erases them | kept six years by design; session 11 check 7 counts them |
| The results pull request | open on GitHub | nothing | leave it open: its file says where the run stopped; merging it is docs-only and starts no pipeline run |

## What it never does

Purge a queue; change a desired count, a minimum or a maximum, a rule, a security group or a setting; set an alarm's state; fail over or restart anything; terminate an instance; start a task; read a secret; erase an account; print an ARN, an account id or an AWS error message (an error shows as its code). `tests/test_stress_recover.py` pins this: the script's source holds exactly two write operations, `stop-task` and `resume-processes`, and the fake AWS in the tests refuses any other call.

## Not covered

It cannot see the cache, so the assistant and trial lane state is for you to read (the MANUAL line). It has no copy of the run's snapshot (`env.json`, written by the agent in its own work folder), so it checks the group against its own invariants (in service at least desired, desired at least the minimum, Launch running) and not against the numbers of the morning. It has not been run against AWS: it was tested against a fake only.
