"""tests/test_api_key_report.py: scripts/api_key_report.py and scripts/api_api_key_report_task.py (docs/api-key-report-runbook.md).

No AWS, no database: the task-side code runs on in-memory SQLite behind a psycopg2-shaped fake, and a fake `aws`
plays ECS and CloudWatch Logs. What is pinned: read-only SQL only; no address in anything printed, logged or put in
the ledger; the output file is new, 0600 and checked against the task's own counts; the private key is always gone."""

from __future__ import annotations

import csv
import io
import json
import os
import re
import sqlite3
import stat
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import api_key_report as local
import api_key_report_task as task

AWKWARD = 'o"quote@x.com'
EMAILS = {
    "a@x.com": 3,
    "b@x.com": 3,
    "c@x.com": 1,
    "z@x.com": 7,
}


def rows_from(
    mapping: dict[str, int], erased: list[int] | None = None
) -> list[tuple[Any, int]]:
    rows: list[tuple[Any, int]] = list(mapping.items())
    for keys in erased or []:
        rows.append((None, keys))
    return rows


def parse_csv(data: bytes) -> list[list[str]]:
    return list(csv.reader(io.StringIO(data.decode("utf-8"))))


# ── Task 1: pure task-side parts ────────────────────────────────────────────────────────────────


def test_check_sql_accepts_the_two_selects() -> None:
    task.check_sql([task.SQL_PER_EMAIL, task.SQL_LEGACY])


@pytest.mark.parametrize(
    "bad",
    [
        "UPDATE users SET tier = 'pro'",
        "SELECT 1; DELETE FROM users",
        "WITH x AS (DELETE FROM users RETURNING id) SELECT count(*) FROM x",
        "SELECT * INTO newtable FROM users",
        "SELECT email FROM users FOR UPDATE",
        "SET statement_timeout = 0",
        "  select 1 ; ",
    ],
)
def test_check_sql_rejects_update_semicolon_cte_and_set(bad: str) -> None:
    with pytest.raises(ValueError):
        task.check_sql([task.SQL_PER_EMAIL, bad])


def test_check_sql_needs_exactly_two() -> None:
    with pytest.raises(ValueError):
        task.check_sql([task.SQL_PER_EMAIL])
    with pytest.raises(ValueError):
        task.check_sql([task.SQL_PER_EMAIL, task.SQL_LEGACY, task.SQL_LEGACY])


def test_build_report_sorts_and_sums_erased() -> None:
    data, summary = task.build_report(rows_from(EMAILS, erased=[2, 5]), legacy_users=4)
    table = parse_csv(data)
    assert table[0] == ["email", "keys_issued"]
    assert table[1:] == [
        ["z@x.com", "7"],
        ["a@x.com", "3"],
        ["b@x.com", "3"],
        ["c@x.com", "1"],
        ["(erased accounts: 2)", "7"],
    ]
    assert summary == {
        "named_accounts": 4,
        "erased_accounts": 2,
        "erased_keys": 7,
        "total_keys": 21,
        "legacy_digest_users": 4,
    }


def test_empty_and_only_erased() -> None:
    data, summary = task.build_report([], legacy_users=0)
    assert parse_csv(data) == [["email", "keys_issued"]]
    assert summary["total_keys"] == 0 and summary["named_accounts"] == 0
    data, summary = task.build_report([(None, 2)], legacy_users=1)
    assert parse_csv(data) == [["email", "keys_issued"], ["(erased accounts: 1)", "2"]]
    assert summary["erased_accounts"] == 1 and summary["total_keys"] == 2


def test_log_lines_chunking() -> None:
    mapping = {f"user{i}@example.com": i + 1 for i in range(50)}
    mapping[AWKWARD] = 2
    data, summary = task.build_report(rows_from(mapping), legacy_users=0)
    blob = task.encrypt_report(data, PUBLIC_PEM)
    lines = task.to_log_lines(blob, summary)
    data_lines = [ln for ln in lines if " DATA " in ln]
    assert lines[-1].startswith(f"{task.LINE_TAG} SUMMARY ")
    assert len(data_lines) == 1
    # a blob bigger than one chunk is split, every line stays within the limit
    big = task.to_log_lines(b"x" * (task.CHUNK * 2), summary)
    big_data = [ln for ln in big if " DATA " in ln]
    assert len(big_data) >= 3
    assert all(len(ln) <= task.CHUNK + 40 for ln in big_data)
    assert re.match(rf"{task.LINE_TAG} DATA 1/{len(big_data)} ", big_data[0])
    joined = "\n".join(lines)
    assert "@" not in joined and "example.com" not in joined
    assert json.loads(lines[-1].split(" SUMMARY ", 1)[1]) == summary


def _make_keypair() -> tuple[Any, bytes]:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    pem = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return key, pem


PRIVATE_KEY, PUBLIC_PEM = _make_keypair()


def independent_decrypt(blob: bytes) -> bytes:
    """Test-only decryption, written separately from the local tool so the two cross-check each other."""
    import zlib

    from cryptography.fernet import Fernet
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding

    size = int.from_bytes(blob[:2], "big")
    oaep = padding.OAEP(
        mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None
    )
    fernet_key = PRIVATE_KEY.decrypt(blob[2 : 2 + size], oaep)
    return zlib.decompress(Fernet(fernet_key).decrypt(blob[2 + size :]))


def blob_from_lines(lines: list[str]) -> bytes:
    import base64

    parts: dict[int, str] = {}
    for line in lines:
        match = re.match(rf"{task.LINE_TAG} DATA (\d+)/(\d+) (\S*)$", line)
        if match:
            parts[int(match.group(1))] = match.group(3)
    return base64.urlsafe_b64decode("".join(parts[i] for i in sorted(parts)))


# ── Task 2: query runner ────────────────────────────────────────────────────────────────────────


class FakeCursor:
    def __init__(self, conn: FakeConnection) -> None:
        self.conn = conn
        self.result: Any = None

    def execute(self, sql: str) -> None:
        self.conn.executed.append(sql)
        self.result = self.conn.inner.execute(sql)

    def fetchall(self) -> list[tuple[Any, ...]]:
        return list(self.result.fetchall())

    def fetchone(self) -> tuple[Any, ...]:
        return tuple(self.result.fetchone())


class FakeConnection:
    """psycopg2-shaped wrapper around an in-memory SQLite database."""

    def __init__(self, inner: sqlite3.Connection) -> None:
        self.inner = inner
        self.executed: list[str] = []
        self.session: dict[str, Any] | None = None
        self.closed = False

    def set_session(self, **kwargs: Any) -> None:
        self.session = kwargs

    def cursor(self) -> FakeCursor:
        return FakeCursor(self)

    def close(self) -> None:
        self.closed = True


def sqlite_with_data() -> FakeConnection:
    db = sqlite3.connect(":memory:")
    db.execute(
        "CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT, api_key_hash TEXT)"
    )
    db.execute(
        "CREATE TABLE api_keys (id INTEGER PRIMARY KEY, user_id INTEGER, revoked_at TEXT)"
    )
    db.executemany(
        "INSERT INTO users VALUES (?, ?, ?)",
        [
            (1, "a@x.com", None),
            (2, "b@x.com", "h"),
            (3, None, "h"),
            (4, "c@x.com", None),
        ],
    )
    db.executemany(
        "INSERT INTO api_keys (user_id, revoked_at) VALUES (?, ?)",
        [
            (1, None),
            (1, "2026-01-01"),
            (3, None),
            (3, None),
            (3, "2026-02-02"),
            (4, None),
        ],
    )
    return FakeConnection(db)


def test_run_report_is_read_only_and_runs_only_the_two_selects() -> None:
    conn = sqlite_with_data()
    task.run_report(lambda: conn, PUBLIC_PEM)
    assert conn.session == {"readonly": True}
    assert conn.executed == [task.SQL_PER_EMAIL, task.SQL_LEGACY]
    assert conn.closed


def test_run_report_on_sqlite_matches_hand_count() -> None:
    conn = sqlite_with_data()
    lines = task.run_report(lambda: conn, PUBLIC_PEM)
    csv_bytes = independent_decrypt(blob_from_lines(lines))
    assert parse_csv(csv_bytes) == [
        ["email", "keys_issued"],
        ["a@x.com", "2"],
        ["c@x.com", "1"],
        ["(erased accounts: 1)", "3"],
    ]  # revoked keys count; b@x.com has no key and is not listed
    summary = json.loads(lines[-1].split(" SUMMARY ", 1)[1])
    assert summary == {
        "named_accounts": 2,
        "erased_accounts": 1,
        "erased_keys": 3,
        "total_keys": 6,
        "legacy_digest_users": 2,
    }


def test_run_report_refuses_changed_sql(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(task, "SQL_LEGACY", "UPDATE users SET tier = 'pro'")

    def never() -> Any:
        raise AssertionError("must not connect")

    with pytest.raises(ValueError):
        task.run_report(never, PUBLIC_PEM)


def test_main_connects_read_only_and_prints_only_report_lines(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import sys
    import types

    seen: dict[str, Any] = {}
    conn = sqlite_with_data()

    def fake_connect(**kwargs: Any) -> FakeConnection:
        seen.update(kwargs)
        return conn

    monkeypatch.setitem(
        sys.modules, "psycopg2", types.SimpleNamespace(connect=fake_connect)
    )
    monkeypatch.setenv("PYVAR_REPORT_PUBKEY", PUBLIC_PEM.decode())
    for name, value in {
        "DB_HOST": "h",
        "DB_PORT": "5432",
        "DB_NAME": "n",
        "DB_USER": "u",
        "DB_PASSWORD": "s3cret-pw",
    }.items():
        monkeypatch.setenv(name, value)
    task.main()
    out = capsys.readouterr().out
    assert "default_transaction_read_only=on" in seen["options"]
    assert "statement_timeout=30000" in seen["options"]
    assert out.strip() and all(ln.startswith(task.LINE_TAG) for ln in out.splitlines())
    assert "s3cret-pw" not in out and "@x.com" not in out


# ── Task 3: local side ──────────────────────────────────────────────────────────────────────────


def mode_of(path: Path) -> int:
    return stat.S_IMODE(os.stat(path).st_mode)


def make_log_text(
    rows: list[tuple[Any, int]],
    public_pem: bytes,
    monkeypatch: pytest.MonkeyPatch,
    chunk: int = 200,
) -> tuple[str, bytes, dict[str, int]]:
    monkeypatch.setattr(task, "CHUNK", chunk)
    csv_bytes, summary = task.build_report(rows, legacy_users=1)
    blob = task.encrypt_report(csv_bytes, public_pem)
    return "\n".join(task.to_log_lines(blob, summary)), blob, summary


def test_keygen_modes_and_no_overwrite(tmp_path: Path) -> None:
    directory = tmp_path / "work"
    private_path, public_pem = local.make_keypair(directory)
    assert mode_of(directory) == 0o700 and mode_of(private_path) == 0o600
    assert (directory / "report-public.pem").read_bytes() == public_pem
    from cryptography.hazmat.primitives import serialization

    key = serialization.load_pem_private_key(private_path.read_bytes(), password=None)
    assert key.key_size == 3072  # type: ignore[union-attr]
    with pytest.raises(FileExistsError):
        local.make_keypair(directory)


def test_overrides_under_limit_and_shape() -> None:
    script = (Path(local.__file__).with_name("api_key_report_task.py")).read_text()
    overrides = local.build_overrides(script, PUBLIC_PEM)
    container = overrides["containerOverrides"][0]
    assert container["name"] == "migrate"
    assert container["command"] == ["python", "-c", script]
    assert container["environment"] == [
        {"name": "PYVAR_REPORT_PUBKEY", "value": PUBLIC_PEM.decode()}
    ]
    assert len(json.dumps(overrides)) < 8000
    with pytest.raises(ValueError):
        local.build_overrides("x = 1\n" * 2000, PUBLIC_PEM)


def test_round_trip_task_to_local(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    private_path, public_pem = local.make_keypair(tmp_path / "k")
    mapping = {f"user{i}@example.com": (i % 5) + 1 for i in range(120)}
    text, _blob, _summary = make_log_text(
        rows_from(mapping, erased=[2]), public_pem, monkeypatch
    )
    assert text.count(" DATA ") > 1  # several chunks went through
    blob, summary = local.parse_log(text)
    csv_bytes = local.decrypt_report(blob, private_path.read_bytes())
    local.verify(csv_bytes, summary)
    out = tmp_path / "report.csv"
    assert local.write_report(csv_bytes, out) == 0
    assert mode_of(out) == 0o600
    table = parse_csv(out.read_bytes())
    assert len(table) == 1 + 120 + 1 and table[-1] == ["(erased accounts: 1)", "2"]


def test_csv_round_trip_awkward_emails(tmp_path: Path) -> None:
    emails = ["a,b@x.com", 'o"quote@x.com', "new\nline@x.com", "ünï@exämple.com"]
    csv_bytes, summary = task.build_report(
        [(e, i + 1) for i, e in enumerate(emails)], 0
    )
    local.verify(csv_bytes, summary)
    out = tmp_path / "r.csv"
    local.write_report(csv_bytes, out)
    got = {row[0]: row[1] for row in parse_csv(out.read_bytes())[1:]}
    assert got == {e: str(i + 1) for i, e in enumerate(emails)}


def test_formula_emails_get_a_quote_prefix_in_the_local_file(tmp_path: Path) -> None:
    risky = ["=SUM(1)@x.com", "+1@x.com", "-a@x.com", "@h@x.com", "\tt@x.com"]
    safe = ["fine@x.com", "a=b@x.com"]
    csv_bytes, _summary = task.build_report(
        [(e, 1) for e in risky + safe] + [(None, 1)], 0
    )
    out = tmp_path / "r.csv"
    assert local.write_report(csv_bytes, out) == len(risky)
    emails = [row[0] for row in parse_csv(out.read_bytes())[1:]]
    for original in risky:
        assert "'" + original in emails and original not in emails
    for original in safe:
        assert original in emails
    assert "(erased accounts: 1)" in emails


def test_empty_and_only_erased_through_the_local_side(tmp_path: Path) -> None:
    for rows in ([], [(None, 4)]):
        csv_bytes, summary = task.build_report(rows, 0)
        local.verify(csv_bytes, summary)
        out = tmp_path / f"r{len(rows)}.csv"
        local.write_report(csv_bytes, out)
        assert parse_csv(out.read_bytes())[0] == ["email", "keys_issued"]


def test_parse_log_noise_shuffle_duplicates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _private, public_pem = local.make_keypair(tmp_path / "k")
    text, blob, summary = make_log_text(
        rows_from(EMAILS), public_pem, monkeypatch, chunk=64
    )
    lines = text.splitlines()
    data = [ln for ln in lines if " DATA " in ln]
    assert len(data) >= 3
    noisy = (
        ["UserWarning: something", "2026-12-23 INFO started"] + data[::-1] + [data[0]]
    )
    noisy += ["noise " + lines[-1], "trailing noise"]
    for joiner in ("\n", "\t", "\r\n"):
        got_blob, got_summary = local.parse_log(joiner.join(noisy))
        assert got_blob == blob and got_summary == summary


def test_parse_missing_chunk_is_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _private, public_pem = local.make_keypair(tmp_path / "k")
    text, _blob, _summary = make_log_text(
        rows_from(EMAILS), public_pem, monkeypatch, chunk=64
    )
    lines = text.splitlines()
    gone = next(i for i, ln in enumerate(lines) if " DATA 2/" in ln)
    with pytest.raises(local.ReportError, match="missing"):
        local.parse_log("\n".join(lines[:gone] + lines[gone + 1 :]))


def test_parse_rejects_conflicts_and_wrong_shapes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _private, public_pem = local.make_keypair(tmp_path / "k")
    text, _blob, summary = make_log_text(
        rows_from(EMAILS), public_pem, monkeypatch, chunk=64
    )
    lines = text.splitlines()
    first = next(ln for ln in lines if " DATA 1/" in ln)
    conflicting = first[:-4] + "AAAA"
    with pytest.raises(local.ReportError):
        local.parse_log("\n".join(lines + [conflicting]))
    other_summary = f"{task.LINE_TAG} SUMMARY " + json.dumps(
        {**summary, "total_keys": 1}
    )
    with pytest.raises(local.ReportError):
        local.parse_log("\n".join(lines + [other_summary]))
    with pytest.raises(local.ReportError):
        local.parse_log("\n".join(ln for ln in lines if " SUMMARY " not in ln))
    with pytest.raises(local.ReportError):
        local.parse_log("nothing here")


def test_wrong_key_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _private_a, public_a = local.make_keypair(tmp_path / "a")
    private_b, _public_b = local.make_keypair(tmp_path / "b")
    text, _blob, _summary = make_log_text(rows_from(EMAILS), public_a, monkeypatch)
    log = tmp_path / "log.txt"
    log.write_text(text)
    out = tmp_path / "out.csv"
    code = local.main(
        ["decrypt", "--log-file", str(log), "--key", str(private_b), "--out", str(out)]
    )
    assert code != 0 and not out.exists()


def test_tampered_data_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    private, public_pem = local.make_keypair(tmp_path / "k")
    text, _blob, _summary = make_log_text(
        rows_from(EMAILS), public_pem, monkeypatch, chunk=64
    )
    lines = text.splitlines()
    idx = next(i for i, ln in enumerate(lines) if " DATA 2/" in ln)
    flipped = "B" if lines[idx][-6] != "B" else "C"
    lines[idx] = lines[idx][:-6] + flipped + lines[idx][-5:]
    log = tmp_path / "log.txt"
    log.write_text("\n".join(lines))
    out = tmp_path / "out.csv"
    assert (
        local.main(
            [
                "decrypt",
                "--log-file",
                str(log),
                "--key",
                str(private),
                "--out",
                str(out),
            ]
        )
        != 0
    )
    assert not out.exists()


def test_count_mismatch_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    private, public_pem = local.make_keypair(tmp_path / "k")
    text, _blob, summary = make_log_text(rows_from(EMAILS), public_pem, monkeypatch)
    wrong = json.dumps(
        {**summary, "total_keys": summary["total_keys"] + 1}, sort_keys=True
    )
    lines = text.splitlines()[:-1] + [f"{task.LINE_TAG} SUMMARY {wrong}"]
    log = tmp_path / "log.txt"
    log.write_text("\n".join(lines))
    out = tmp_path / "out.csv"
    assert (
        local.main(
            [
                "decrypt",
                "--log-file",
                str(log),
                "--key",
                str(private),
                "--out",
                str(out),
            ]
        )
        != 0
    )
    assert not out.exists()


def test_existing_output_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    private, public_pem = local.make_keypair(tmp_path / "k")
    text, _blob, _summary = make_log_text(rows_from(EMAILS), public_pem, monkeypatch)
    log = tmp_path / "log.txt"
    log.write_text(text)
    out = tmp_path / "out.csv"
    out.write_text("precious")
    assert (
        local.main(
            [
                "decrypt",
                "--log-file",
                str(log),
                "--key",
                str(private),
                "--out",
                str(out),
            ]
        )
        != 0
    )
    assert out.read_text() == "precious"
    with pytest.raises(FileExistsError):
        local.write_report(b"email,keys_issued\n", out)


def test_cli_end_to_end_prints_counts_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    work = tmp_path / "work"
    assert local.main(["keygen", "--dir", str(work)]) == 0
    pub = work / "report-public.pem"
    overrides_file = work / "overrides.json"
    assert (
        local.main(["overrides", "--pubkey", str(pub), "--out", str(overrides_file)])
        == 0
    )
    assert mode_of(overrides_file) == 0o600 and len(overrides_file.read_text()) < 8000
    text, _blob, _summary = make_log_text(
        rows_from(EMAILS, erased=[1]), pub.read_bytes(), monkeypatch
    )
    log = tmp_path / "log.txt"
    log.write_text(text)
    out = tmp_path / "report.csv"
    capsys.readouterr()
    code = local.main(
        [
            "decrypt",
            "--log-file",
            str(log),
            "--key",
            str(work / "report-private.pem"),
            "--out",
            str(out),
        ]
    )
    printed = capsys.readouterr().out
    assert code == 0 and mode_of(out) == 0o600
    assert "@" not in printed
    assert f"total keys: {sum(EMAILS.values()) + 1}" in printed
    assert f"named accounts: {len(EMAILS)}, erased accounts: 1 (1 keys)" in printed
    assert len(parse_csv(out.read_bytes())) == 1 + len(EMAILS) + 1


# ── the run command, against a fake aws ─────────────────────────────────────────────────────────

DEFINITION = {
    "taskDefinition": {
        "family": "pyvar-prod-migrate",
        "status": "ACTIVE",
        "revision": 185,
        "taskDefinitionArn": "td-arn",
        "containerDefinitions": [
            {
                "name": "migrate",
                "image": "repo/image:abc1234",
                "secrets": [{"name": name} for name in local.DB_SECRETS],
                "logConfiguration": {
                    "options": {
                        "awslogs-group": "pyvar-prod-api-LogGroup",
                        "awslogs-stream-prefix": "pyvar-migrate",
                    }
                },
            }
        ],
    }
}
SERVICES = {
    "failures": [],
    "services": [
        {
            "networkConfiguration": {
                "awsvpcConfiguration": {"subnets": ["s1"], "securityGroups": ["g1"]}
            }
        }
    ],
}


class FakeAws:
    """Plays the few ECS and Logs calls the script makes; the 'task' is the real task-side code on SQLite."""

    def __init__(
        self,
        exit_code: int = 0,
        never_stops: bool = False,
        drop_logs: bool = False,
        definition: dict[str, Any] | None = None,
    ) -> None:
        self.calls: list[list[str]] = []
        self.exit_code, self.never_stops, self.drop_logs = (
            exit_code,
            never_stops,
            drop_logs,
        )
        self.definition = definition if definition is not None else DEFINITION
        self.lines: list[str] = []
        self.work_dir: Path | None = None

    def ops(self) -> list[str]:
        return [" ".join(call[:2]) for call in self.calls]

    def __call__(self, args: list[str]) -> str:
        self.calls.append(args)
        op = tuple(args[:2])
        if op == ("ecs", "describe-task-definition"):
            return json.dumps(self.definition)
        if op == ("ecs", "describe-services"):
            return json.dumps(SERVICES)
        if op == ("ecs", "run-task"):
            overrides_file = Path(
                args[args.index("--overrides") + 1].removeprefix("file://")
            )
            self.work_dir = overrides_file.parent
            env = json.loads(overrides_file.read_text())["containerOverrides"][0][
                "environment"
            ][0]
            self.lines = task.run_report(sqlite_with_data, env["value"].encode())
            return json.dumps(
                {"failures": [], "tasks": [{"taskArn": "arn/pyvar-prod/abcd1234"}]}
            )
        if op == ("ecs", "describe-tasks"):
            status = "RUNNING" if self.never_stops else "STOPPED"
            return json.dumps(
                {
                    "tasks": [
                        {
                            "lastStatus": status,
                            "containers": [{"exitCode": self.exit_code}],
                        }
                    ]
                }
            )
        if op == ("logs", "get-log-events"):
            lines = [] if self.drop_logs else self.lines
            return json.dumps(
                {
                    "events": [{"message": line} for line in lines],
                    "nextForwardToken": "t1",
                }
            )
        raise AssertionError(f"unexpected aws call: {args}")


def run_cli(
    fake: FakeAws,
    tmp_path: Path,
    *extra: str,
    env: str = "prod",
    out: Path | None = None,
) -> int:
    target = out if out is not None else tmp_path / "keys.csv"
    argv = [
        "run",
        "--env",
        env,
        "--out",
        str(target),
        "--ledger",
        str(tmp_path / "ledger.jsonl"),
        *extra,
    ]
    return local.main(argv, runner=fake, sleep=lambda _seconds: None)


def test_run_dry_run_starts_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeAws()
    assert run_cli(fake, tmp_path, "--yes-prod") == 0
    assert fake.ops() == ["ecs describe-task-definition", "ecs describe-services"]
    assert "dry run" in capsys.readouterr().out and not (tmp_path / "keys.csv").exists()


def test_run_apply_end_to_end(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeAws()
    assert run_cli(fake, tmp_path, "--yes", "--yes-prod") == 0
    out = tmp_path / "keys.csv"
    assert mode_of(out) == 0o600
    assert parse_csv(out.read_bytes()) == [
        ["email", "keys_issued"],
        ["a@x.com", "2"],
        ["c@x.com", "1"],
        ["(erased accounts: 1)", "3"],
    ]
    assert fake.ops().count("ecs run-task") == 1 and "ecs stop-task" not in fake.ops()
    assert (
        fake.work_dir is not None and not fake.work_dir.exists()
    )  # the private key went with it
    ledger_text = (tmp_path / "ledger.jsonl").read_text()
    assert json.loads(ledger_text)["total_keys"] == 6
    printed = capsys.readouterr()
    for text in (ledger_text, printed.out, printed.err):
        assert "@" not in text


def test_run_prod_needs_yes_prod_and_calls_nothing(tmp_path: Path) -> None:
    fake = FakeAws()
    assert run_cli(fake, tmp_path) == 2 and fake.calls == []
    assert run_cli(fake, tmp_path, "--yes") == 2 and fake.calls == []


def test_run_refuses_existing_out(tmp_path: Path) -> None:
    fake = FakeAws()
    existing = tmp_path / "keys.csv"
    existing.write_text("precious")
    assert run_cli(fake, tmp_path, "--yes", "--yes-prod") == 2
    assert fake.calls == [] and existing.read_text() == "precious"


def test_run_refuses_a_task_definition_with_more_than_the_database_secrets(
    tmp_path: Path,
) -> None:
    extra = json.loads(json.dumps(DEFINITION))
    extra["taskDefinition"]["containerDefinitions"][0]["secrets"].append(
        {"name": "JWT_SECRET"}
    )
    fake = FakeAws(definition=extra)
    assert run_cli(fake, tmp_path, "--yes", "--yes-prod") == 5
    assert "ecs run-task" not in fake.ops()


@pytest.mark.parametrize("scenario", ["bad_exit", "timeout", "no_summary"])
def test_run_failures_write_nothing_and_remove_the_key(
    tmp_path: Path, scenario: str
) -> None:
    fake = FakeAws(
        exit_code=1 if scenario == "bad_exit" else 0,
        never_stops=scenario == "timeout",
        drop_logs=scenario == "no_summary",
    )
    extra = ("--timeout", "0") if scenario == "timeout" else ()
    assert run_cli(fake, tmp_path, "--yes", "--yes-prod", *extra) == 5
    assert not (tmp_path / "keys.csv").exists()
    assert fake.work_dir is not None and not fake.work_dir.exists()
    assert (
        "ecs stop-task" not in fake.ops()
    )  # a task this script did not finish is never stopped by it


def test_errors_never_show_an_arn_or_account_id() -> None:
    masked = local._mask(
        "denied arn:aws:iam::123456789012:user/x for 123456789012 in arn:aws:ecs:eu-west-1:1:task/t"
    )
    assert "arn:" not in masked and "123456789012" not in masked
