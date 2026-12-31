"""tests/test_rebuild_answer_bank_script.py: scripts/rebuild-answer-bank.sh.

Reasoning:
- The script spends money and pushes to a branch, so what it does when something goes wrong matters most. These tests
  run the REAL script under bash against a small throwaway repository, with a stub `docker` that runs the container's
  commands here, a stub `aws` and a stub `python3.11`: no Docker, AWS, model call, key or network.
- What is pinned: a failed build, a half-finished build, a missing key, a stray file and a refused push all push
  nothing; a good run pushes the bank files only; the cap reaches the build; the key is never shown.
- macOS runs bash 3.2, where a failing ( ... ) does not end a `set -e` script (found on 2026-12-31: a failed build went on
  to the push step). CI has a newer bash, so the explicit stop is also checked in the text.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "rebuild-answer-bank.sh"
BRANCH = "fix/catalogue-text"
KEY = "SENTINEL-KEY"

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("git") is None, reason="bash or git is missing"
)

STUB_DOCKER = """#!/usr/bin/env bash
while [ $# -gt 0 ]; do
  case "$1" in
    -e) export "$2"; shift ;;
    -w) where="$2"; shift ;;
    -c) commands="$2"; shift ;;
  esac
  shift
done
cd "$WORKTREES_DIR/${where#/workspace/pyvar-worktrees/}" && exec bash -c "$commands"
"""

STUB_AWS = f"""#!/usr/bin/env bash
if [ "$CASE" = no-key ]; then echo "AccessDenied" >&2; exit 254; fi
echo {KEY}
"""

STUB_PYTHON = f"""#!/usr/bin/env bash
bank=portal/assistant/bank
case "$*" in
  *"pip install"*) echo "$*" > "$LOG.pip" ;;
  *"assistant.bank build"*)
    echo "$*" > "$LOG.build"
    [ "$ANTHROPIC_API_KEY" = {KEY} ] || exit 9
    mkdir -p $bank/new
    echo '{{}}' > $bank/new/a.json
    [ "$CASE" = half-built ] && exit 1
    echo '{{"new": 1}}' > $bank/manifest.json
    [ "$CASE" = stray-file ] && echo x > stray.txt
    exit 0 ;;
  *"assistant.bank check"*)
    [ "$CASE" = up-to-date ] && exit 0
    grep -q new $bank/manifest.json ;;
esac
"""


@dataclass
class Outcome:
    code: int
    output: str
    pushed: list[str]  # files changed on the branch in the remote; empty when it did not move
    build: str | None  # the build's arguments; None when it was never called
    pip: str | None


def _git(where: Path, *args: str) -> str:
    done = subprocess.run(  # noqa: S603 - fixed argument list, no shell
        ["git", "-C", str(where), *args], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


@pytest.fixture
def run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "test")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "test@example.invalid")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    remote, copy, stubs = tmp_path / "remote.git", tmp_path / "pyvar", tmp_path / "bin"
    docker_dir, worktrees = tmp_path / "claude-docker", tmp_path / "worktrees"
    for folder in (remote, copy / "scripts/assistant_eval", copy / "portal/assistant/bank"):
        folder.mkdir(parents=True)
    for folder in (stubs, docker_dir):
        folder.mkdir()
    (docker_dir / "docker-compose.yml").write_text("services: {}\n")
    for name, body in (("docker", STUB_DOCKER), ("aws", STUB_AWS), ("python3.11", STUB_PYTHON)):
        (stubs / name).write_text(body)
        (stubs / name).chmod(0o755)
    shutil.copy(SCRIPT, copy / "scripts" / SCRIPT.name)
    (copy / "scripts/assistant_eval/requirements.txt").write_text("# a comment\nanthropic==9.9.9\n")
    (copy / "portal/assistant/bank/manifest.json").write_text("{}\n")
    _git(remote, "init", "-q", "--bare")
    _git(copy, "init", "-q", "-b", BRANCH)
    _git(copy, "add", ".")
    _git(copy, "commit", "-q", "-m", "start")
    _git(copy, "remote", "add", "origin", str(remote))
    _git(copy, "push", "-q", "origin", BRANCH)

    def _run(case: str, *args: str) -> Outcome:
        if case == "push-refused":
            hook = remote / "hooks" / "pre-receive"
            hook.parent.mkdir(exist_ok=True)
            hook.write_text("#!/bin/sh\nexit 1\n")
            hook.chmod(0o755)
        before, log = _git(remote, "rev-parse", BRANCH), tmp_path / "log"
        done = subprocess.run(  # noqa: S603 - fixed argument list, no shell
            ["bash", str(copy / "scripts" / SCRIPT.name), *(args or ("--branch", BRANCH))],
            env={
                **os.environ,
                "PATH": f"{stubs}:{os.environ['PATH']}",
                "DOCKER_DIR": str(docker_dir),
                "WORKTREES_DIR": str(worktrees),
                "CASE": case,
                "LOG": str(log),
            },
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        after = _git(remote, "rev-parse", BRANCH)
        assert _git(copy, "status", "--porcelain") == "", "the person's own copy was touched"
        build, pip = Path(f"{log}.build"), Path(f"{log}.pip")
        return Outcome(
            code=done.returncode,
            output=done.stdout + done.stderr,
            pushed=_git(remote, "diff", "--name-only", before, after).splitlines(),
            build=build.read_text().strip() if build.exists() else None,
            pip=pip.read_text() if pip.exists() else None,
        )

    return _run


def test_a_good_run_pushes_the_bank_files_only_and_tidies_up(run, tmp_path: Path) -> None:
    outcome = run("good")
    assert outcome.code == 0, outcome.output
    assert outcome.pushed == [
        "portal/assistant/bank/manifest.json",
        "portal/assistant/bank/new/a.json",
    ]
    assert f"to {BRANCH}" in outcome.output and "PUSHED" in outcome.output
    assert outcome.build == "-m assistant.bank build --max-usd 1"
    assert outcome.pip is not None and "anthropic==9.9.9" in outcome.pip
    assert list((tmp_path / "worktrees").iterdir()) == []


@pytest.mark.parametrize("case", ["no-key", "half-built", "stray-file", "push-refused"])
def test_a_problem_pushes_nothing_and_says_so(run, case: str) -> None:
    outcome = run(case)
    assert outcome.code != 0
    assert outcome.pushed == []
    assert "STOPPED" in outcome.output and "Nothing was pushed" in outcome.output
    assert KEY not in outcome.output


def test_answers_that_are_up_to_date_cost_nothing(run) -> None:
    outcome = run("up-to-date")
    assert (outcome.code, outcome.build, outcome.pushed) == (0, None, [])
    assert "Nothing to push" in outcome.output


def test_the_cap_reaches_the_build(run) -> None:
    outcome = run("good", "--branch", BRANCH, "--max-usd", "2.5")
    assert outcome.build == "-m assistant.bank build --max-usd 2.5"


@pytest.mark.parametrize(
    "args",
    [
        ("--max-usd", "1"),
        ("--branch",),
        ("--branch", BRANCH, "--max-usd", "1; true"),
        ("--branch", BRANCH, "--force"),
        ("--branch", "master"),
        ("--branch", "plugins-release"),
        ("--branch", "no-such-branch"),
    ],
)
def test_a_bad_command_runs_no_build(run, args: tuple[str, ...]) -> None:
    outcome = run("good", *args)
    assert outcome.code != 0
    assert (outcome.build, outcome.pushed) == (None, [])


def test_the_container_step_stops_the_script_by_itself() -> None:
    """Needed for bash 3.2; see the module docstring."""
    assert '</dev/null) || stop "the build or its check failed.' in SCRIPT.read_text()
