"""scripts/stress/recover.py: after a stress run that did not finish, show what it left in prod and undo the two things that cannot wait.

Reasoning (docs/stress/recovery.md; docs/stress/protocol.txt sections 7 and 8; prompts 07b and 11): the run's own clean-up
is session 11, and it needs the agent to be alive. If the agent dies, is stopped or runs out of time, three things matter
at once. (1) Generator and shadow tasks go on sending load: the protocol starts every one of them with
`--started-by stress-<RUN_ID>`. (2) The queue drill suspends the Launch process of the workers' Auto Scaling group and
resumes it in a `finally` block that never runs if the agent is gone, so the queue stalls with no replacement worker.
(3) Simulator sign-ups and the key-path account stay in the database. This script reads everything that tells you which
of these happened and, with --apply, undoes the first two. The third, and the state it cannot reach, it prints as exact
commands for you to run.

What it does:
- Default: READ ONLY. It calls the AWS CLI's list, describe and get operations and prints one line per check.
- --apply: the only two writes, both already named in the protocol. `ecs stop-task` on a task whose startedBy begins
  "stress-" (never another task: the API service's own tasks start "ecs-svc/"), and `autoscaling resume-processes` for
  Launch only (never another process). After each it reads again and says FIXED only if the read confirms it.
- Never: purge a queue, change a desired count, a rule, a setting or an alarm's state, fail over a database, read a secret,
  erase an account, or print an ARN, an account id or an AWS error message (an error is shown by its code only).

Names are the ones the CDK gives prod (pyvar-prod, pyvar-prod-api, pyvar-prod-workers, the two FIFO queues): the account
is shared with other services, so nothing else is read or touched.

Usage:
    python scripts/stress/recover.py                       # look, change nothing
    python scripts/stress/recover.py --run-id st-20261208  # also lists the simulator accounts of that run
    python scripts/stress/recover.py --apply               # stop the stress- tasks, resume Launch

Exit codes: 0 every check is OK or FIXED; 1 something is wrong and was not fixed, or a check could not be read (NOT SEEN);
2 bad arguments or no AWS CLI. MANUAL lines never change the exit code. Needs the AWS CLI v2 signed in to the prod account.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess  # nosec B404 - runs the AWS CLI with a fixed argument list, never through a shell
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, TextIO

REGION = "eu-west-1"
EDGE_REGION = "us-east-1"  # CloudFront and WAF alarms live here
CLUSTER = "pyvar-prod"
SERVICE = "pyvar-prod-api"
ASG = "pyvar-prod-workers"
VAR_QUEUE = "pyvar-prod-var-jobs.fifo"
DLQ = "pyvar-prod-var-dlq.fifo"
NAME_PREFIX = "pyvar-prod"
ALARM_PREFIX = "pyvar-prod-"
STARTED_BY = "stress-"  # protocol section 7: every generator and shadow task is started with --started-by stress-<RUN_ID>
RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,39}$")
CHUNK = 100  # describe-tasks takes at most 100 tasks
MAX_NAMES = 8

# the one thing to change when the run's address pattern changes: scripts/stress/stress_load.py (a test pins them equal)
SIGNUP_ADDRESS = "success+{run}n{i}@simulator.amazonses.com"  # session 5 leaves n1 to n5 (the 6th request is a 429)
SIGNUP_ROWS = 5
KEYPATH_ADDRESS = "success+{run}k@simulator.amazonses.com"

Runner = Callable[[list[str]], tuple[int, str, str]]
_ERROR_CODE = re.compile(r"An error occurred \((\w+)\)")


class AwsError(Exception):
    """An AWS CLI call failed. Carries the operation and the error code only: stderr can hold ARNs and account ids."""

    def __init__(self, operation: str, code: str) -> None:
        super().__init__(f"{operation}: {code}")
        self.operation = operation
        self.code = code


def run_cli(argv: list[str]) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(  # nosec B603 - fixed argument list, no shell
            argv, capture_output=True, text=True, timeout=90, check=False
        )
    except subprocess.TimeoutExpired:
        return 124, "", "Timeout"
    return proc.returncode, proc.stdout, proc.stderr


class Aws:
    """The AWS CLI as a function: `call(region, "ecs", "list-tasks", ...)` returns the parsed JSON."""

    def __init__(self, runner: Runner = run_cli) -> None:
        self._runner = runner

    def call(self, region: str, *args: str) -> Any:
        argv = ["aws", *args, "--region", region, "--output", "json", "--no-cli-pager"]
        code, out, err = self._runner(argv)
        if code != 0:
            match = _ERROR_CODE.search(err)
            raise AwsError(" ".join(args[:2]), match.group(1) if match else f"exit{code}")
        out = out.strip()
        return json.loads(out) if out else {}


@dataclass
class Finding:
    status: str  # OK | FOUND | FIXED | NOT SEEN
    name: str
    detail: str


def short(arn: str) -> str:
    """The last part of an ARN, cut to 8 characters: an ARN carries the account id and is never printed."""
    return arn.rsplit("/", 1)[-1][:8]


def stress_tasks(aws: Aws, run_id: str | None) -> list[dict[str, Any]]:
    wanted = f"{STARTED_BY}{run_id}" if run_id else STARTED_BY
    listed = aws.call(
        REGION, "ecs", "list-tasks", "--cluster", CLUSTER, "--desired-status", "RUNNING"
    )
    arns: list[str] = listed.get("taskArns", [])
    found: list[dict[str, Any]] = []
    for start in range(0, len(arns), CHUNK):
        described = aws.call(
            REGION,
            "ecs",
            "describe-tasks",
            "--cluster",
            CLUSTER,
            "--tasks",
            *arns[start : start + CHUNK],
        )
        found += [
            t for t in described.get("tasks", []) if str(t.get("startedBy", "")).startswith(wanted)
        ]
    return found


def check_tasks(aws: Aws, apply: bool, run_id: str | None) -> Finding:
    tasks = stress_tasks(aws, run_id)
    what = f"started by {STARTED_BY}{run_id or '*'}"
    if not tasks:
        return Finding("OK", "tasks", f"no task {what} is running")
    labels = ", ".join(sorted({str(t["startedBy"]) for t in tasks}))
    ids = ", ".join(sorted(short(str(t["taskArn"])) for t in tasks))
    seen = f"{len(tasks)} running ({labels}; {ids})"
    if not apply:
        return Finding("FOUND", "tasks", f"{seen}: they are still sending load; --apply stops them")
    for task in tasks:
        aws.call(
            REGION,
            "ecs",
            "stop-task",
            "--cluster",
            CLUSTER,
            "--task",
            str(task["taskArn"]),
            "--reason",
            "stress-recovery",
        )
    left = stress_tasks(aws, run_id)
    if left:
        return Finding(
            "FOUND",
            "tasks",
            f"stop requested for {len(tasks)}; {len(left)} still running, look again",
        )
    return Finding("FIXED", "tasks", f"stopped {seen}")


def read_group(aws: Aws) -> dict[str, Any] | None:
    data = aws.call(
        REGION, "autoscaling", "describe-auto-scaling-groups", "--auto-scaling-group-names", ASG
    )
    groups = data.get("AutoScalingGroups", [])
    return groups[0] if groups else None


def suspended(group: dict[str, Any]) -> list[str]:
    return sorted(str(p["ProcessName"]) for p in group.get("SuspendedProcesses", []))


def check_workers(aws: Aws, apply: bool) -> list[Finding]:
    group = read_group(aws)
    if group is None:
        return [Finding("NOT SEEN", "workers", "the workers group was not found")]
    held = suspended(group)
    others = [p for p in held if p != "Launch"]
    note = f"; other suspended processes, not touched: {', '.join(others)}" if others else ""
    if "Launch" not in held:
        launch = Finding("OK", "launch", f"the Launch process is running{note}")
    elif not apply:
        launch = Finding(
            "FOUND",
            "launch",
            f"Launch is suspended: no replacement worker can start{note}; --apply resumes it",
        )
    else:
        aws.call(
            REGION,
            "autoscaling",
            "resume-processes",
            "--auto-scaling-group-name",
            ASG,
            "--scaling-processes",
            "Launch",
        )
        group = read_group(aws) or group
        if "Launch" in suspended(group):
            launch = Finding(
                "FOUND", "launch", f"resume was requested and Launch is still suspended{note}"
            )
        else:
            launch = Finding("FIXED", "launch", f"Launch was suspended and is running again{note}")
    low, high, want = (int(group.get(k, 0)) for k in ("MinSize", "MaxSize", "DesiredCapacity"))
    serving = sum(1 for i in group.get("Instances", []) if i.get("LifecycleState") == "InService")
    counts = f"min {low}, max {high}, desired {want}, in service {serving}"
    if serving >= want and want >= low:
        capacity = Finding("OK", "capacity", counts)
    else:
        capacity = Finding(
            "FOUND",
            "capacity",
            f"{counts}: a worker takes about 3 minutes to start; look again then",
        )
    return [launch, capacity]


def queue_depth(aws: Aws, name: str) -> tuple[int, int, int]:
    url = aws.call(REGION, "sqs", "get-queue-url", "--queue-name", name)["QueueUrl"]
    attrs = aws.call(
        REGION,
        "sqs",
        "get-queue-attributes",
        "--queue-url",
        url,
        "--attribute-names",
        "ApproximateNumberOfMessages",
        "ApproximateNumberOfMessagesNotVisible",
        "ApproximateNumberOfMessagesDelayed",
    )["Attributes"]
    return (
        int(attrs.get("ApproximateNumberOfMessages", 0)),
        int(attrs.get("ApproximateNumberOfMessagesNotVisible", 0)),
        int(attrs.get("ApproximateNumberOfMessagesDelayed", 0)),
    )


def check_queue(aws: Aws) -> Finding:
    visible, in_flight, delayed = queue_depth(aws, VAR_QUEUE)
    counts = f"queued {visible}, in flight {in_flight}, delayed {delayed}"
    if visible + in_flight + delayed == 0:
        return Finding("OK", "queue", counts)
    return Finding(
        "FOUND",
        "queue",
        f"{counts}: jobs are still waiting or running; the workers drain them; never purge",
    )


def check_dlq(aws: Aws) -> Finding:
    visible, in_flight, delayed = queue_depth(aws, DLQ)
    total = visible + in_flight + delayed
    if total == 0:
        return Finding("OK", "dlq", "empty")
    return Finding(
        "FOUND",
        "dlq",
        f"{total} message(s): a job failed on every try; read the worker log before touching it",
    )


def check_service(aws: Aws) -> Finding:
    data = aws.call(REGION, "ecs", "describe-services", "--cluster", CLUSTER, "--services", SERVICE)
    services = data.get("services", [])
    if not services:
        return Finding("NOT SEEN", "api", "the API service was not found")
    svc = services[0]
    want, have = int(svc.get("desiredCount", 0)), int(svc.get("runningCount", 0))
    deployments = svc.get("deployments", [])
    counts = f"desired {want}, running {have}, deployments {len(deployments)}"
    if have == want and len(deployments) == 1:
        return Finding("OK", "api", counts)
    return Finding(
        "FOUND",
        "api",
        f"{counts}: a rolling deployment or a replacement is still going; look again in 5 minutes",
    )


def check_alarms(aws: Aws) -> Finding:
    raised: list[str] = []
    for region in (REGION, EDGE_REGION):
        data = aws.call(
            region,
            "cloudwatch",
            "describe-alarms",
            "--alarm-name-prefix",
            ALARM_PREFIX,
            "--state-value",
            "ALARM",
        )
        for alarm in data.get("MetricAlarms", []):
            since = str(alarm.get("StateUpdatedTimestamp", ""))[:16]
            raised.append(f"{alarm['AlarmName']} (since {since})")
    if not raised:
        return Finding("OK", "alarms", "no pyvar-prod alarm is in ALARM")
    shown = ", ".join(raised[:MAX_NAMES]) + (
        f" and {len(raised) - MAX_NAMES} more" if len(raised) > MAX_NAMES else ""
    )
    return Finding(
        "FOUND",
        "alarms",
        f"{len(raised)} in ALARM: {shown}; they clear when the metric recovers, this script never changes one",
    )


def check_database(aws: Aws) -> Finding:
    data = aws.call(REGION, "rds", "describe-db-clusters")
    ours = [
        c
        for c in data.get("DBClusters", [])
        if str(c.get("DBClusterIdentifier", "")).startswith(NAME_PREFIX)
    ]
    if not ours:
        return Finding("NOT SEEN", "database", f"no database cluster named {NAME_PREFIX}*")
    states = sorted({str(c.get("Status")) for c in ours})
    if states == ["available"]:
        return Finding("OK", "database", f"{len(ours)} cluster(s) available")
    return Finding(
        "FOUND",
        "database",
        f"status {', '.join(states)}: a failover takes about a minute; look again",
    )


def guarded(name: str, fn: Callable[[], list[Finding] | Finding]) -> list[Finding]:
    try:
        result = fn()
    except AwsError as exc:
        return [Finding("NOT SEEN", name, f"{exc.operation} failed: {exc.code}")]
    return result if isinstance(result, list) else [result]


def manual_lines(run_id: str | None) -> list[str]:
    lines = []
    if run_id:
        run = run_id.lower()
        addresses = [SIGNUP_ADDRESS.format(run=run, i=i) for i in range(1, SIGNUP_ROWS + 1)]
        addresses.append(KEYPATH_ADDRESS.format(run=run))
        lines.append(
            f"simulator accounts of {run_id} (session 11 erases them): for each address, the dry run first, "
            "which must name exactly 1 account, then --apply; none found means nothing to erase"
        )
        for address in addresses:
            lines.append(f"    scripts/ops/account-erase.sh --env prod --email {address}")
    else:
        lines.append("simulator accounts: give --run-id to list the addresses to erase")
    lines.append(
        "assistant and trial lane: read both with a one-off (docs/assistant-runbook.md section 4): "
        "scripts/assistant_ctl.py status --json and scripts/trial_ctl.py status --json, and compare with "
        "prestate-prod.json in the run's work folder; a pinned function: that runbook's section 6"
    )
    lines.append(
        "audit rows: the var_jobs rows of the run are kept six years and nothing erases them; "
        "session 11 check 7 counts them"
    )
    return lines


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="After a stress run that did not finish: show what it left in prod, undo the two urgent things."
    )
    parser.add_argument(
        "--run-id", help="the run's RUN_ID: only its tasks, and the simulator accounts to erase"
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="stop the stress- tasks and resume Launch (the only two writes)",
    )
    return parser


def main(
    argv: Sequence[str] | None = None, aws: Aws | None = None, out: TextIO | None = None
) -> int:
    out = out or sys.stdout
    args = build_parser().parse_args(argv)
    if args.run_id is not None and not RUN_ID_RE.fullmatch(args.run_id):
        print("--run-id may hold only letters, digits and hyphens (at most 40)", file=out)
        return 2
    if aws is None:
        if shutil.which("aws") is None:
            print(
                "the AWS CLI (v2) is not on PATH: install it and sign in to the prod account",
                file=out,
            )
            return 2
        aws = Aws()
    mode = (
        "--apply: stops stress- tasks and resumes Launch, nothing else"
        if args.apply
        else "dry run: nothing is changed"
    )
    print(f"pyvar prod recovery check ({mode})", file=out)
    findings: list[Finding] = []
    findings += guarded("tasks", lambda: check_tasks(aws, args.apply, args.run_id))
    findings += guarded("workers", lambda: check_workers(aws, args.apply))
    findings += guarded("queue", lambda: check_queue(aws))
    findings += guarded("dlq", lambda: check_dlq(aws))
    findings += guarded("api", lambda: check_service(aws))
    findings += guarded("alarms", lambda: check_alarms(aws))
    findings += guarded("database", lambda: check_database(aws))
    for f in findings:
        print(f"{f.status:<9}{f.name:<10}{f.detail}", file=out)
    for line in manual_lines(args.run_id):
        print(line if line.startswith(" ") else f"{'MANUAL':<9}{line}", file=out)
    wrong = sum(1 for f in findings if f.status in ("FOUND", "NOT SEEN"))
    fixed = sum(1 for f in findings if f.status == "FIXED")
    print(f"result: {wrong} to look at, {fixed} fixed", file=out)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
