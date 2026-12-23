"""scripts/api_key_report.py: how many API keys each account has been issued, one row per e-mail address.

Reasoning (docs/api-key-report-runbook.md has the rest):
- The prod database is private, so the query runs in a one-off of the `pyvar-<env>-migrate` task (database secret
  only), started with `aws ecs run-task` and a command override: scripts/api_key_report_task.py, two SELECTs in a
  READ ONLY session. Nothing in the API or the infrastructure changes.
- The task prints only ciphertext (a one-time RSA key pair made here; Fernet key wrapped with RSA-OAEP) and a
  counts-only summary line, so no address is ever in a log group. This script decrypts it, checks the row count
  and key total against the summary, writes ONE new CSV (0600, never overwritten) and destroys the private key.
- Without --yes it is a dry run: read-only describes, a printed plan, nothing started. Counts API keys only: the
  60-minute sign-in tokens are not recorded per account, so they cannot be counted.
- Needs the AWS CLI signed in with ecs:DescribeTaskDefinition/DescribeServices/RunTask/DescribeTasks, iam:PassRole
  for the migration roles, and logs:GetLogEvents. No address, key or ARN is printed or put in the ledger.

Usage (repo root; ops wrapper: scripts/ops/api-key-report.sh):
    python scripts/api_key_report.py run --env prod --out ~/reports/keys-2026-12-23.csv            # dry run
    python scripts/api_key_report.py run --env prod --out ~/reports/keys-2026-12-23.csv --yes --yes-prod

Exit codes: 0 done (or dry run); 2 refused by a guard or bad arguments; 5 the run or the check failed.
"""

from __future__ import annotations

import argparse
import base64
import csv
import getpass
import io
import json
import os
import re
import shutil
import subprocess  # nosec B404
import sys
import tempfile
import time
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import api_key_report_task as task
from token_tools import (
    DEFAULT_REGION,
    ENVS,
    ToolError,
    append_ledger,
    iso,
    ledger_path,
    require_env,
)

MAX_OVERRIDES_CHARS = 8000
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
TASK_SCRIPT = Path(__file__).with_name("api_key_report_task.py")
_TAG = re.escape(task.LINE_TAG)
_DATA = re.compile(rf"{_TAG} DATA (\d+)/(\d+) ([A-Za-z0-9_=-]*)")
_SUMMARY = re.compile(rf"{_TAG} SUMMARY (\{{[^{{}}]*\}})")


class ReportError(ValueError):
    """The log text, the key or the counts do not add up. Nothing is written."""


def _write_new(path: Path, data: bytes) -> None:
    """Create `path` with mode 0600; refuse an existing one; remove a half-written file."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def make_keypair(directory: Path) -> tuple[Path, bytes]:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    private_path = directory / "report-private.pem"
    public_path = directory / "report-public.pem"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    for path in (private_path, public_path):
        if path.exists():
            raise FileExistsError(str(path))
    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    private_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    public_pem = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    _write_new(private_path, private_pem)
    _write_new(public_path, public_pem)
    return private_path, public_pem


def build_overrides(script_text: str, public_pem: bytes) -> dict[str, Any]:
    overrides: dict[str, Any] = {
        "containerOverrides": [
            {
                "name": "migrate",
                "command": ["python", "-c", script_text],
                "environment": [
                    {"name": "PYVAR_REPORT_PUBKEY", "value": public_pem.decode("ascii")}
                ],
            }
        ]
    }
    if len(json.dumps(overrides)) >= MAX_OVERRIDES_CHARS:
        raise ValueError(f"overrides JSON is {MAX_OVERRIDES_CHARS} characters or more")
    return overrides


def parse_log(text: str) -> tuple[bytes, dict[str, int]]:
    """Collect the DATA chunks and the one SUMMARY from log text, ignoring any other text."""
    summaries = set(_SUMMARY.findall(text))
    if len(summaries) != 1:
        raise ReportError(f"expected exactly one summary line, found {len(summaries)}")
    parts: dict[int, str] = {}
    totals: set[int] = set()
    for index, total, payload in _DATA.findall(text):
        if parts.get(int(index), payload) != payload:
            raise ReportError(f"chunk {index} appears twice with different content")
        parts[int(index)] = payload
        totals.add(int(total))
    if len(totals) != 1:
        raise ReportError("no data chunks, or chunk counts disagree")
    total = totals.pop()
    missing = [i for i in range(1, total + 1) if i not in parts]
    if missing or any(i > total or i < 1 for i in parts):
        raise ReportError(f"chunks missing or out of range: {missing}")
    try:
        blob = base64.urlsafe_b64decode("".join(parts[i] for i in range(1, total + 1)))
        summary: dict[str, int] = json.loads(summaries.pop())
    except ValueError as exc:
        raise ReportError("log text is damaged") from exc
    return blob, summary


def decrypt_report(blob: bytes, private_pem: bytes) -> bytes:
    from cryptography.fernet import Fernet, InvalidToken
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding

    try:
        size = int.from_bytes(blob[:2], "big")
        key = serialization.load_pem_private_key(private_pem, password=None)
        oaep = padding.OAEP(
            mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None
        )
        fernet_key = key.decrypt(blob[2 : 2 + size], oaep)  # type: ignore[union-attr]
        return zlib.decompress(Fernet(fernet_key).decrypt(blob[2 + size :]))
    except (ValueError, InvalidToken, zlib.error) as exc:
        raise ReportError("could not decrypt: wrong key or damaged data") from exc


def verify(csv_bytes: bytes, summary: dict[str, int]) -> None:
    """Row count and key total must equal the task's plaintext summary."""
    table = list(csv.reader(io.StringIO(csv_bytes.decode("utf-8"))))
    if not table or table[0] != ["email", "keys_issued"]:
        raise ReportError("unexpected header")
    body = table[1:]
    erased = summary["erased_accounts"] > 0
    expected_rows = summary["named_accounts"] + (1 if erased else 0)
    try:
        key_total = sum(int(row[1]) for row in body)
    except (IndexError, ValueError) as exc:
        raise ReportError("a row is not email,keys") from exc
    if len(body) != expected_rows or key_total != summary["total_keys"]:
        raise ReportError("row count or key total does not match the task's summary")
    if erased and (
        body[-1][0] != f"(erased accounts: {summary['erased_accounts']})"
        or int(body[-1][1]) != summary["erased_keys"]
    ):
        raise ReportError("erased-accounts row does not match the task's summary")


def write_report(csv_bytes: bytes, out: Path) -> int:
    """Write the CSV (new file, 0600). An email that a spreadsheet would run as a formula gets a leading '."""
    table = list(csv.reader(io.StringIO(csv_bytes.decode("utf-8"))))
    prefixed = 0
    for row in table[1:]:
        if row[0].startswith(FORMULA_START):
            row[0] = "'" + row[0]
            prefixed += 1
    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="\n").writerows(table)
    _write_new(out, buffer.getvalue().encode("utf-8"))
    return prefixed


def summary_line(summary: dict[str, int], prefixed: int, out: Path) -> str:
    return (
        f"named accounts: {summary['named_accounts']}, erased accounts: {summary['erased_accounts']} "
        f"({summary['erased_keys']} keys), total keys: {summary['total_keys']}, "
        f"legacy digest users: {summary['legacy_digest_users']}, "
        f"spreadsheet-guard prefixes: {prefixed}, file: {out}"
    )


def _cmd_decrypt(args: argparse.Namespace) -> int:
    out = Path(args.out)
    if out.exists():
        raise FileExistsError(str(out))
    blob, summary = parse_log(Path(args.log_file).read_text(encoding="utf-8", errors="replace"))
    csv_bytes = decrypt_report(blob, Path(args.key).read_bytes())
    verify(csv_bytes, summary)
    prefixed = write_report(csv_bytes, out)
    print(summary_line(summary, prefixed, out))
    return 0


Runner = Callable[[list[str]], str]
DB_SECRETS = ["DB_HOST", "DB_NAME", "DB_PASSWORD", "DB_PORT", "DB_USER"]
_MASK = re.compile(r"arn:aws[\w-]*:\S+|\b\d{12}\b")


def _mask(text: str) -> str:
    return _MASK.sub("masked", text)


def make_runner(region: str) -> Runner:
    """Run one AWS CLI call and return its JSON text; an error message never carries an ARN or account id."""

    def run(args: list[str]) -> str:
        result = subprocess.run(  # nosec B603 B607
            ["aws", *args, "--region", region, "--output", "json"],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise ToolError(f"aws {args[0]} {args[1]} failed: {_mask(result.stderr.strip())[:300]}")
        return result.stdout

    return run


@dataclass(frozen=True)
class Target:
    task_definition: str
    family: str
    revision: int
    image_tag: str
    log_group: str
    stream_prefix: str
    network: dict[str, Any]


def describe_target(runner: Runner, env: str) -> Target:
    """Read-only: the migrate task definition and the API service's network settings, with guards."""
    family, cluster = f"pyvar-{env}-migrate", f"pyvar-{env}"
    definition = json.loads(
        runner(["ecs", "describe-task-definition", "--task-definition", family])
    )
    definition = definition["taskDefinition"]
    services = json.loads(
        runner(
            [
                "ecs",
                "describe-services",
                "--cluster",
                cluster,
                "--services",
                f"{cluster}-api",
            ]
        )
    )
    if services.get("failures") or not services.get("services"):
        raise ToolError(f"service {cluster}-api not found")
    container = definition["containerDefinitions"][0]
    if (
        definition["family"] != family
        or definition["status"] != "ACTIVE"
        or container["name"] != "migrate"
    ):
        raise ToolError("the migrate task definition is not the expected one")
    if sorted(item["name"] for item in container.get("secrets", [])) != DB_SECRETS:
        raise ToolError(
            "the migrate task definition holds more than the database secrets: refusing"
        )
    options = container["logConfiguration"]["options"]
    network = services["services"][0]["networkConfiguration"]["awsvpcConfiguration"]
    return Target(
        definition["taskDefinitionArn"],
        family,
        int(definition["revision"]),
        container["image"].rsplit(":", 1)[-1],
        options["awslogs-group"],
        options["awslogs-stream-prefix"],
        {"awsvpcConfiguration": network},
    )


def start_task(runner: Runner, env: str, target: Target, directory: Path, public_pem: bytes) -> str:
    overrides, network = directory / "overrides.json", directory / "network.json"
    script_text = TASK_SCRIPT.read_text(encoding="utf-8")
    _write_new(overrides, json.dumps(build_overrides(script_text, public_pem)).encode("utf-8"))
    _write_new(network, json.dumps(target.network).encode("utf-8"))
    started = json.loads(
        runner(
            [
                "ecs",
                "run-task",
                "--cluster",
                f"pyvar-{env}",
                "--launch-type",
                "FARGATE",
                "--task-definition",
                target.task_definition,
                "--network-configuration",
                f"file://{network}",
                "--overrides",
                f"file://{overrides}",
                "--count",
                "1",
            ]
        )
    )
    if started.get("failures") or len(started.get("tasks", [])) != 1:
        raise ToolError("run-task did not start exactly one task")
    return str(started["tasks"][0]["taskArn"])


def wait_stopped(
    runner: Runner,
    env: str,
    task_arn: str,
    timeout_s: int,
    sleep: Callable[[float], None],
) -> int:
    """Poll until the task stops and return its exit code. A task still running at the deadline is left alone."""
    deadline = time.monotonic() + timeout_s
    while True:
        described = json.loads(
            runner(
                [
                    "ecs",
                    "describe-tasks",
                    "--cluster",
                    f"pyvar-{env}",
                    "--tasks",
                    task_arn,
                ]
            )
        )
        info = described["tasks"][0]
        if info["lastStatus"] == "STOPPED":
            code = info["containers"][0].get("exitCode")
            if code is None:
                raise ToolError("the task stopped without an exit code")
            return int(code)
        if time.monotonic() >= deadline:
            raise ToolError(
                f"the task was still running after {timeout_s} s; this script did NOT stop it"
            )
        sleep(5)


def read_log_text(
    runner: Runner,
    target: Target,
    task_arn: str,
    sleep: Callable[[float], None],
    attempts: int = 12,
) -> str:
    """The task's log, once its summary line is there (logs can lag the task by a few seconds)."""
    stream = f"{target.stream_prefix}/migrate/{task_arn.rsplit('/', 1)[-1]}"
    for _ in range(attempts):
        messages: list[str] = []
        token: str | None = None
        while True:
            args = [
                "logs",
                "get-log-events",
                "--log-group-name",
                target.log_group,
                "--log-stream-name",
                stream,
                "--start-from-head",
            ]
            if token:
                args += ["--next-token", token]
            body = json.loads(runner(args))
            messages += [event["message"] for event in body["events"]]
            following = body.get("nextForwardToken")
            if not following or following == token:
                break
            token = following
        text = "\n".join(messages)
        if f"{task.LINE_TAG} SUMMARY " in text:
            return text
        sleep(10)
    raise ToolError("the task's summary line never appeared in its log")


def execute(
    env: str,
    out: Path,
    yes: bool,
    runner: Runner,
    ledger: Path,
    timeout_s: int,
    sleep: Callable[[float], None],
) -> int:
    target = describe_target(runner, env)
    print(
        f"plan: {env}, {target.family} revision {target.revision} (image {target.image_tag}): two SELECTs in a "
        f"read-only session; result file {out}"
    )
    if not yes:
        print("dry run: nothing started. Add --yes to run it.")
        return 0
    directory = Path(tempfile.mkdtemp(prefix="api-key-report-"))
    task_tail = ""
    try:
        private_path, public_pem = make_keypair(directory / "keys")
        task_arn = start_task(runner, env, target, directory, public_pem)
        task_tail = task_arn.rsplit("/", 1)[-1][-4:]
        code = wait_stopped(runner, env, task_arn, timeout_s, sleep)
        if code != 0:
            raise ToolError(f"the task exited with code {code}")
        blob, summary = parse_log(read_log_text(runner, target, task_arn, sleep))
        csv_bytes = decrypt_report(blob, private_path.read_bytes())
        verify(csv_bytes, summary)
        prefixed = write_report(csv_bytes, out)
    finally:
        shutil.rmtree(directory, ignore_errors=True)  # the private key goes with it
    append_ledger(
        ledger,
        {
            "time": iso(int(time.time())),
            "operator": getpass.getuser(),
            "env": env,
            "task": task_tail,
            **{k: summary[k] for k in ("named_accounts", "erased_accounts", "total_keys")},
        },
    )
    print(summary_line(summary, prefixed, out))
    return 0


def _cmd_run(
    args: argparse.Namespace, runner: Runner | None, sleep: Callable[[float], None]
) -> int:
    try:
        env = require_env(args.env, args.yes_prod)
    except ToolError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    out = Path(args.out).expanduser().resolve()
    if out.exists():
        print("refused: --out already exists; it is never overwritten", file=sys.stderr)
        return 2
    chosen = runner if runner is not None else make_runner(args.region)
    ledger = ledger_path(args.ledger, "PYVAR_KEY_REPORT_LEDGER", "api-key-reports.jsonl")
    try:
        return execute(env, out, args.yes, chosen, ledger, args.timeout, sleep)
    except (
        ToolError,
        ReportError,
        OSError,
        KeyError,
        IndexError,
        json.JSONDecodeError,
    ) as exc:
        print(f"failed: {type(exc).__name__}: {_mask(str(exc))[:300]}", file=sys.stderr)
        return 5


def build_parser() -> argparse.ArgumentParser:
    """The command line (tests/test_ops_wrappers.py hands the wrapper's arguments to this)."""
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    keygen = sub.add_parser("keygen", help="make the one-time key pair")
    keygen.add_argument("--dir", required=True)
    overrides = sub.add_parser("overrides", help="write the run-task --overrides JSON file")
    overrides.add_argument("--pubkey", required=True)
    overrides.add_argument("--out", required=True)
    run = sub.add_parser(
        "run",
        help="start the one-off task and write the verified CSV (dry run without --yes)",
    )
    run.add_argument("--env", choices=ENVS, required=True)
    run.add_argument("--out", required=True)
    run.add_argument("--yes", action="store_true")
    run.add_argument("--yes-prod", action="store_true")
    run.add_argument("--ledger")
    run.add_argument("--region", default=DEFAULT_REGION)
    run.add_argument("--timeout", type=int, default=300, help="seconds to wait for the task")
    decrypt = sub.add_parser("decrypt", help="log text -> verified CSV")
    decrypt.add_argument("--log-file", required=True)
    decrypt.add_argument("--key", required=True)
    decrypt.add_argument("--out", required=True)
    return parser


def main(
    argv: list[str],
    runner: Runner | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "run":
        return _cmd_run(args, runner, sleep)
    try:
        if args.command == "keygen":
            private_path, _ = make_keypair(Path(args.dir))
            print(
                f"private key: {private_path}\npublic key: {private_path.with_name('report-public.pem')}"
            )
        elif args.command == "overrides":
            built = build_overrides(
                TASK_SCRIPT.read_text(encoding="utf-8"), Path(args.pubkey).read_bytes()
            )
            _write_new(Path(args.out), json.dumps(built).encode("utf-8"))
            print(f"overrides written: {args.out}")
        else:
            return _cmd_decrypt(args)
    except (ReportError, FileExistsError, ValueError, OSError) as exc:
        print(f"refused: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
