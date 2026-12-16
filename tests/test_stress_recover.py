"""tests/test_stress_recover.py: scripts/stress/recover.py, the recovery script for a stress run that did not finish.

No AWS call is made: a fake stands in for the AWS CLI and refuses any operation that is not one of the reads the script
uses or one of its two writes (stop a stress- task, resume Launch). What is pinned: nothing is written without --apply; with
it only stress- tasks are stopped and only Launch is resumed; a fix is reported only when a second read confirms it; no ARN
or account id is ever printed; an AWS error is shown by its code only.
"""

from __future__ import annotations

import io
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "stress"))

import recover  # noqa: E402

ACCOUNT = "111111111111"
READS = {
    ("ecs", "list-tasks"),
    ("ecs", "describe-tasks"),
    ("ecs", "describe-services"),
    ("autoscaling", "describe-auto-scaling-groups"),
    ("sqs", "get-queue-url"),
    ("sqs", "get-queue-attributes"),
    ("cloudwatch", "describe-alarms"),
    ("rds", "describe-db-clusters"),
}
WRITES = {("ecs", "stop-task"), ("autoscaling", "resume-processes")}


def task_arn(task_id: str) -> str:
    return f"arn:aws:ecs:eu-west-1:{ACCOUNT}:task/pyvar-prod/{task_id}"


class FakeAws:
    """Just enough of ECS, Auto Scaling, SQS, CloudWatch and RDS for the checks; mutates on the two writes."""

    def __init__(
        self,
        tasks: list[tuple[str, str]] | None = None,
        suspended: list[str] | None = None,
        in_service: int = 1,
        desired: int = 1,
        queues: dict[str, int] | None = None,
        service: tuple[int, int, int] = (2, 2, 1),
        alarms: dict[str, list[str]] | None = None,
        clusters: list[tuple[str, str]] | None = None,
        sticky_tasks: bool = False,
        sticky_launch: bool = False,
        errors: dict[tuple[str, str], str] | None = None,
    ) -> None:
        self.tasks = [{"id": i, "startedBy": by, "desired": "RUNNING"} for i, by in (tasks or [])]
        self.suspended = list(suspended or [])
        self.in_service, self.desired = in_service, desired
        self.queues = {recover.VAR_QUEUE: 0, recover.DLQ: 0, **(queues or {})}
        self.service = service
        self.alarms = alarms or {}
        self.clusters = (
            clusters if clusters is not None else [("pyvar-prod-data-aurora1", "available")]
        )
        self.sticky_tasks, self.sticky_launch = sticky_tasks, sticky_launch
        self.errors = errors or {}
        self.calls: list[tuple[str, tuple[str, ...]]] = []
        self.describe_sizes: list[int] = []

    @property
    def writes(self) -> list[tuple[str, ...]]:
        return [args for _, args in self.calls if tuple(args[:2]) in WRITES]

    def call(self, region: str, *args: str) -> Any:
        key = (args[0], args[1])
        self.calls.append((region, args))
        assert key in READS | WRITES, f"unexpected AWS operation {key}"
        if key in self.errors:
            raise recover.AwsError(" ".join(key), self.errors[key])
        handler = getattr(self, "op_" + args[0] + "_" + args[1].replace("-", "_"))
        return handler(region, list(args))

    def op_ecs_list_tasks(self, region: str, args: list[str]) -> Any:
        assert args[args.index("--desired-status") + 1] == "RUNNING"
        return {"taskArns": [task_arn(t["id"]) for t in self.tasks if t["desired"] == "RUNNING"]}

    def op_ecs_describe_tasks(self, region: str, args: list[str]) -> Any:
        arns = args[args.index("--tasks") + 1 :]
        self.describe_sizes.append(len(arns))
        assert len(arns) <= 100
        return {
            "tasks": [
                {"taskArn": task_arn(t["id"]), "startedBy": t["startedBy"]}
                for t in self.tasks
                if task_arn(t["id"]) in arns
            ]
        }

    def op_ecs_stop_task(self, region: str, args: list[str]) -> Any:
        arn = args[args.index("--task") + 1]
        for task in self.tasks:
            if task_arn(task["id"]) == arn and not self.sticky_tasks:
                task["desired"] = "STOPPED"
        return {}

    def op_ecs_describe_services(self, region: str, args: list[str]) -> Any:
        want, have, deployments = self.service
        return {
            "services": [
                {"desiredCount": want, "runningCount": have, "deployments": [{}] * deployments}
            ]
        }

    def op_autoscaling_describe_auto_scaling_groups(self, region: str, args: list[str]) -> Any:
        return {
            "AutoScalingGroups": [
                {
                    "MinSize": 1,
                    "MaxSize": 4,
                    "DesiredCapacity": self.desired,
                    "SuspendedProcesses": [{"ProcessName": p} for p in self.suspended],
                    "Instances": [{"LifecycleState": "InService"}] * self.in_service,
                }
            ]
        }

    def op_autoscaling_resume_processes(self, region: str, args: list[str]) -> Any:
        assert args[args.index("--scaling-processes") + 1 :] == ["Launch"]
        if not self.sticky_launch:
            self.suspended = [p for p in self.suspended if p != "Launch"]
        return {}

    def op_sqs_get_queue_url(self, region: str, args: list[str]) -> Any:
        name = args[args.index("--queue-name") + 1]
        return {"QueueUrl": f"https://sqs.eu-west-1.amazonaws.com/{ACCOUNT}/{name}"}

    def op_sqs_get_queue_attributes(self, region: str, args: list[str]) -> Any:
        name = args[args.index("--queue-url") + 1].rsplit("/", 1)[-1]
        return {"Attributes": {"ApproximateNumberOfMessages": str(self.queues[name])}}

    def op_cloudwatch_describe_alarms(self, region: str, args: list[str]) -> Any:
        assert args[args.index("--alarm-name-prefix") + 1] == "pyvar-prod-"
        assert args[args.index("--state-value") + 1] == "ALARM"
        return {
            "MetricAlarms": [
                {"AlarmName": n, "StateUpdatedTimestamp": "2026-12-08T10:12:33.000Z"}
                for n in self.alarms.get(region, [])
            ]
        }

    def op_rds_describe_db_clusters(self, region: str, args: list[str]) -> Any:
        return {"DBClusters": [{"DBClusterIdentifier": i, "Status": s} for i, s in self.clusters]}


def run(fake: FakeAws, *argv: str) -> tuple[int, str]:
    out = io.StringIO()
    code = recover.main(list(argv), aws=fake, out=out)  # type: ignore[arg-type]
    return code, out.getvalue()


def lines(text: str, status: str) -> list[str]:
    return [line for line in text.splitlines() if line.startswith(status)]


# ── read only by default ──────────────────────────────────────────────────────────────────────────────────────────────


def test_a_clean_prod_is_all_ok_and_nothing_is_written() -> None:
    fake = FakeAws(tasks=[("svc1", "ecs-svc/1234567890")])
    code, text = run(fake)
    assert code == 0, text
    assert not lines(text, "FOUND") and not lines(text, "NOT SEEN")
    assert fake.writes == []
    assert "result: 0 to look at, 0 fixed" in text


def test_the_dry_run_finds_the_load_and_the_suspended_launch_and_writes_nothing() -> None:
    fake = FakeAws(
        tasks=[
            ("gen1", "stress-st-20261208"),
            ("shadow1", "stress-st-20261208"),
            ("svc1", "ecs-svc/1234567890"),
        ],
        suspended=["Launch", "AZRebalance"],
    )
    code, text = run(fake)
    assert code == 1
    assert any(
        "2 running (stress-st-20261208; gen1, shadow1)" in line for line in lines(text, "FOUND")
    )
    assert any("Launch is suspended" in line for line in lines(text, "FOUND"))
    assert "--apply stops them" in text and "--apply resumes it" in text
    assert fake.writes == []


# ── --apply: exactly two writes ───────────────────────────────────────────────────────────────────────────────────────


def test_apply_stops_only_stress_tasks_and_resumes_only_launch() -> None:
    fake = FakeAws(
        tasks=[
            ("gen1", "stress-st-20261208"),
            ("old1", "stress-st-20261207"),
            ("svc1", "ecs-svc/1234567890"),
            ("pipe1", "pipeline-migrate"),
            ("look1", "not-stress-st-20261208"),
        ],
        suspended=["Launch", "AZRebalance"],
    )
    code, text = run(fake, "--apply")
    assert code == 0, text
    stopped = {a[a.index("--task") + 1] for a in fake.writes if a[1] == "stop-task"}
    assert stopped == {task_arn("gen1"), task_arn("old1")}
    resumes = [a for a in fake.writes if a[1] == "resume-processes"]
    assert len(resumes) == 1 and resumes[0][resumes[0].index("--scaling-processes") + 1 :] == (
        "Launch",
    )
    assert fake.suspended == ["AZRebalance"]  # another process is reported, never touched
    assert any(line.startswith("FIXED") and "tasks" in line for line in text.splitlines())
    assert "other suspended processes, not touched: AZRebalance" in text
    assert all(
        task["desired"] == "RUNNING"
        for task in fake.tasks
        if task["id"] in {"svc1", "pipe1", "look1"}
    )


def test_run_id_narrows_the_tasks_to_that_run() -> None:
    fake = FakeAws(
        tasks=[
            ("a", "stress-st-20261208"),
            ("b", "stress-st-20261208a"),
            ("c", "stress-st-20261207"),
        ]
    )
    code, text = run(fake, "--apply", "--run-id", "st-20261208")
    assert code == 0, text
    stopped = {a[a.index("--task") + 1] for a in fake.writes if a[1] == "stop-task"}
    assert stopped == {task_arn("a"), task_arn("b")}


def test_more_than_100_tasks_are_described_in_chunks() -> None:
    fake = FakeAws(
        tasks=[(f"s{i}", "ecs-svc/1234567890") for i in range(230)] + [("g", "stress-x")]
    )
    code, text = run(fake)
    assert code == 1
    assert sorted(fake.describe_sizes) == [31, 100, 100]
    assert "1 running (stress-x; g)" in text


def test_a_fix_is_reported_only_when_the_second_read_confirms_it() -> None:
    fake = FakeAws(
        tasks=[("gen1", "stress-st-1")], suspended=["Launch"], sticky_tasks=True, sticky_launch=True
    )
    code, text = run(fake, "--apply")
    assert code == 1
    assert not lines(text, "FIXED")
    assert "still running, look again" in text
    assert "Launch is still suspended" in text


# ── the other checks ──────────────────────────────────────────────────────────────────────────────────────────────────


def test_a_replacement_worker_that_has_not_started_is_found() -> None:
    code, text = run(FakeAws(desired=2, in_service=1))
    assert code == 1
    assert "min 1, max 4, desired 2, in service 1" in text and "about 3 minutes" in text


def test_jobs_in_the_queue_or_a_message_in_the_dlq_are_found_and_never_purged() -> None:
    fake = FakeAws(queues={recover.VAR_QUEUE: 3, recover.DLQ: 1})
    code, text = run(fake, "--apply")
    assert code == 1
    assert "queued 3" in text and "never purge" in text
    assert "1 message(s)" in text
    assert fake.writes == []


def test_a_rolling_deployment_or_a_missing_task_is_found() -> None:
    code, text = run(FakeAws(service=(2, 1, 2)))
    assert code == 1 and "desired 2, running 1, deployments 2" in text


def test_alarms_are_read_in_both_regions_and_only_listed() -> None:
    fake = FakeAws(
        alarms={
            "eu-west-1": [f"pyvar-prod-a{i}" for i in range(9)],
            "us-east-1": ["pyvar-prod-trial-edge"],
        }
    )
    code, text = run(fake, "--apply")
    assert code == 1
    assert {region for region, args in fake.calls if args[0] == "cloudwatch"} == {
        "eu-west-1",
        "us-east-1",
    }
    assert "10 in ALARM" in text and "and 2 more" in text and "since 2026-12-08T10:12" in text
    assert fake.writes == []


def test_the_database_must_be_one_of_ours_and_available() -> None:
    code, text = run(FakeAws(clusters=[("pyvar-prod-data-aurora1", "failing-over")]))
    assert code == 1 and "status failing-over" in text
    code, text = run(FakeAws(clusters=[("someone-elses-db", "available")]))
    assert code == 1 and "NOT SEEN" in text and "no database cluster named pyvar-prod*" in text


# ── what is printed ───────────────────────────────────────────────────────────────────────────────────────────────────


def test_an_aws_error_is_shown_by_its_code_and_the_other_checks_still_run() -> None:
    fake = FakeAws(errors={("ecs", "describe-services"): "AccessDenied"})
    code, text = run(fake)
    assert code == 1
    assert "NOT SEEN" in text and "ecs describe-services failed: AccessDenied" in text
    assert "result: 1 to look at" in text
    assert any(line.startswith("OK") and "queue" in line for line in text.splitlines())


def test_the_cli_wrapper_keeps_only_the_error_code_never_stderr() -> None:
    stderr = (
        "An error occurred (AccessDenied) when calling the DescribeServices operation: User: "
        f"arn:aws:iam::{ACCOUNT}:user/someone is not authorized to perform ecs:DescribeServices"
    )
    aws = recover.Aws(runner=lambda argv: (254, "", stderr))
    with pytest.raises(recover.AwsError) as caught:
        aws.call("eu-west-1", "ecs", "describe-services")
    assert caught.value.code == "AccessDenied"
    assert ACCOUNT not in str(caught.value) and "arn:" not in str(caught.value)
    with pytest.raises(recover.AwsError) as unknown:
        recover.Aws(runner=lambda argv: (1, "", "boom")).call("eu-west-1", "sqs", "get-queue-url")
    assert unknown.value.code == "exit1"


def test_the_cli_wrapper_builds_one_fixed_command_and_reads_json() -> None:
    seen: list[list[str]] = []

    def runner(argv: list[str]) -> tuple[int, str, str]:
        seen.append(argv)
        return 0, '{"taskArns": []}' if len(seen) == 1 else "", ""

    aws = recover.Aws(runner=runner)
    assert aws.call("eu-west-1", "ecs", "list-tasks", "--cluster", "pyvar-prod") == {"taskArns": []}
    assert seen[0] == [
        "aws",
        "ecs",
        "list-tasks",
        "--cluster",
        "pyvar-prod",
        "--region",
        "eu-west-1",
        "--output",
        "json",
        "--no-cli-pager",
    ]
    assert aws.call("eu-west-1", "ecs", "stop-task") == {}  # an empty answer is not an error


def test_a_timeout_becomes_an_error_code(monkeypatch: pytest.MonkeyPatch) -> None:
    def slow(*args: Any, **kwargs: Any) -> Any:
        raise subprocess.TimeoutExpired(cmd="aws", timeout=90)

    monkeypatch.setattr(recover.subprocess, "run", slow)
    assert recover.run_cli(["aws", "x"]) == (124, "", "Timeout")


def test_no_arn_and_no_account_id_is_ever_printed() -> None:
    fake = FakeAws(
        tasks=[("gen1", "stress-st-20261208")],
        suspended=["Launch"],
        queues={recover.VAR_QUEUE: 2},
        alarms={"eu-west-1": ["pyvar-prod-queue-age"]},
    )
    for argv in ((), ("--apply",), ("--run-id", "st-20261208")):
        _, text = run(fake, *argv)
        assert (
            ACCOUNT not in text
            and "arn:aws" not in text
            and "amazonaws.com/" not in text.replace("simulator.amazonaws", "")
        )


# ── the manual lines ──────────────────────────────────────────────────────────────────────────────────────────────────


def test_the_manual_lines_list_the_accounts_the_run_makes_and_match_the_generator() -> None:
    _, text = run(FakeAws(), "--run-id", "St-20261208")
    expected = [f"success+st-20261208n{i}@simulator.amazonses.com" for i in range(1, 6)]
    expected.append("success+st-20261208k@simulator.amazonses.com")
    for address in expected:
        assert f"scripts/ops/account-erase.sh --env prod --email {address}" in text
    assert "--apply" in text and "exactly 1 account" in text
    # the generator and the cleanup prompt are the sources of those patterns: a change there fails here
    generator = (ROOT / "scripts" / "stress" / "stress_load.py").read_text()
    assert 'f"success+{self.args.run_id.lower()}n{i}@simulator.amazonses.com"' in generator
    assert 'f"success+{self.args.run_id.lower()}k@simulator.amazonses.com"' in generator
    cleanup = (ROOT / "docs" / "stress" / "prompts" / "prompt-11-cleanup-and-cost.txt").read_text()
    assert "n1 to n5" in cleanup and recover.SIGNUP_ROWS == 5
    _, without = run(FakeAws())
    assert "give --run-id to list the addresses" in without


def test_the_manual_lines_never_change_the_exit_code() -> None:
    code, text = run(FakeAws(), "--run-id", "st-20261208")
    assert code == 0 and "MANUAL" in text


# ── arguments and guards ──────────────────────────────────────────────────────────────────────────────────────────────


def test_a_run_id_that_could_inject_into_a_printed_command_is_refused() -> None:
    for bad in ("st-1; rm -rf /", "$(x)", "a b", "-x", "", "x" * 41):
        out = io.StringIO()
        assert recover.main([f"--run-id={bad}"], aws=FakeAws(), out=out) == 2  # type: ignore[arg-type]


def test_without_the_cli_it_stops_with_2(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(recover.shutil, "which", lambda name: None)
    out = io.StringIO()
    assert recover.main([], out=out) == 2
    assert "AWS CLI" in out.getvalue()


def test_every_resource_name_is_a_pyvar_prod_name() -> None:
    names = [
        recover.CLUSTER,
        recover.SERVICE,
        recover.ASG,
        recover.VAR_QUEUE,
        recover.DLQ,
        recover.NAME_PREFIX,
    ]
    assert all(name.startswith("pyvar-prod") for name in names)
    assert recover.ALARM_PREFIX == "pyvar-prod-" and recover.STARTED_BY == "stress-"


def test_the_names_are_the_ones_the_infrastructure_gives_prod() -> None:
    queue = (ROOT / "pyvar-cdk" / "stacks" / "queue_stack.py").read_text()
    assert (
        'f"pyvar-{cfg.env_name}-var-jobs.fifo"' in queue
        and 'f"pyvar-{cfg.env_name}-var-dlq.fifo"' in queue
    )
    api = (ROOT / "pyvar-cdk" / "stacks" / "api_stack.py").read_text()
    assert (
        'cluster_name=f"pyvar-{cfg.env_name}"' in api
        and 'service_name=f"pyvar-{cfg.env_name}-api"' in api
    )
    assert (
        'asg_name = f"pyvar-{cfg.env_name}-workers"'
        in (ROOT / "pyvar-cdk" / "stacks" / "observability_stack.py").read_text()
    )


def test_the_script_has_exactly_two_write_operations_and_no_other() -> None:
    source = (ROOT / "scripts" / "stress" / "recover.py").read_text()
    used = set(
        re.findall(
            r'"((?:stop|resume|start|suspend|terminate|set|update|delete|put|purge|create|run|failover|modify|send)[a-z-]*)"',
            source,
        )
    )
    assert used == {"stop-task", "resume-processes"}, used
    for forbidden in (
        "get-secret-value",
        "set-alarm-state",
        "purge-queue",
        "set-desired-capacity",
        "failover-db-cluster",
    ):
        assert forbidden not in source.replace(recover.__doc__ or "", "")
    # the stop only ever takes a task whose startedBy begins with the prefix; the fake already refuses a resume of anything but Launch
    assert "startswith(wanted)" in source and '"Launch"' in source
