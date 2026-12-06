"""tests/test_stress_prompts.py: the stress prompts under docs/stress/ agree with the scripts and with the protocol.

Reasoning:
- An agent reads these prompts from the repo and runs them against PRODUCTION, so a prompt that names a profile or a
  flag the script does not have, or that quietly brings dev, a WAF change or a real mailbox back, is a defect that
  would only show up during the run. The agent's prompts are limited to 5,000 bytes (the owner's rule for delegated
  prompts); the shared rules live in docs/stress/protocol.txt and every prompt points to it.
- Nothing here runs anything: the files are read as text.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STRESS = ROOT / "docs" / "stress"
PROMPTS = sorted((STRESS / "prompts").glob("prompt-*.txt"))
sys.path.insert(0, str(ROOT / "scripts" / "stress"))

import stress_load  # noqa: E402

PASSES = {"engine", "serial", "concurrent", "boundary", "homogeneity", "var"}
# flags of other tools that the prompts may show beside the generator's (aws, scripts/*.py, git, pytest)
EXTERNAL_FLAGS = {
    "--cluster",
    "--launch-type",
    "--task-definition",
    "--network-configuration",
    "--started-by",
    "--overrides",
    "--env",
    "--yes-prod",
    "--account-id",
    "--name",
    "--prefix",
    "--run",
    "--json",
    "--final",
    "--since",
    "--until",
    "--region",
    "--force-new-deployment",
    "--queue-url",
    "--attribute-names",
    "--alarm-name",
    "--state-value",
    "--state-reason",
    "--service",
    "--services",
    "--tasks",
    "--task",
    "--reason",
    "--yes",
    "--no-cache-dir",
}
FORBIDDEN_EVERYWHERE = (
    "mailinator",
    "cachedown",
    "trialburst",
    "waf_rate_rules_mode",
    "WAF_MODE",
    "WAF Count",
)
CODES = {
    "DRILL-API",
    "DRILL-WORKER",
    "DRILL-CACHE",
    "DRILL-DB",
    "ORIGIN-LOAD",
    "ALARM-TEST",
    "ASSIST-PROD",
    "SOAK",
}
FINAL = re.compile(r'"(Stress session [^"]+: DONE|STOPPED: <reason>|INCOMPLETE: <reason>)"')


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def option_strings() -> set[str]:
    parser = stress_load.build_parser()
    return {opt for action in parser._actions for opt in action.option_strings}


def test_there_are_prompts_and_the_shared_files_exist() -> None:
    names = [p.name for p in PROMPTS]
    assert len(PROMPTS) >= 14, names
    assert names[0].startswith("prompt-00-") and any(n.startswith("prompt-00b-") for n in names)
    for shared in ("protocol.txt", "driver.txt", "README.md", "PLAN.md", "results/TEMPLATE.md"):
        assert (STRESS / shared).exists(), shared


@pytest.mark.parametrize("path", PROMPTS, ids=lambda p: p.name)
def test_a_prompt_is_under_five_thousand_bytes_ascii_and_points_to_the_protocol(path: Path) -> None:
    raw = path.read_bytes()
    assert len(raw) < 5000, f"{path.name} is {len(raw)} bytes"
    raw.decode("ascii")
    body = raw.decode("ascii")
    assert body.startswith("TASK:")
    assert "docs/stress/protocol.txt" in body
    assert FINAL.search(body), "the final line is missing"
    assert "docs/stress/results/" in body, "it must say that its report goes into the results file"


@pytest.mark.parametrize("name", ["protocol.txt", "driver.txt"])
def test_the_protocol_and_the_driver_are_under_five_thousand_bytes(name: str) -> None:
    assert len((STRESS / name).read_bytes()) < 5000


@pytest.mark.parametrize("path", PROMPTS, ids=lambda p: p.name)
def test_every_profile_pass_and_flag_a_prompt_uses_exists_in_the_script(path: Path) -> None:
    body = text(path)
    known = option_strings() | EXTERNAL_FLAGS
    for profile in re.findall(r"--profile\s+([a-z]+)", body):
        assert profile in stress_load.PROFILES, (path.name, profile)
    for name in re.findall(r"--pass\s+([a-z]+)", body):
        assert name in PASSES, (path.name, name)
    for match in re.finditer(r"--profile\s+[a-z]+", body):
        window = body[match.start() : match.start() + 240]
        window = re.split(r"\(\d+\)|;|\. [A-Z]", window)[0]
        for flag in re.findall(r"(?<![\w-])(--[a-z][a-z-]*)", window):
            assert flag in known, (path.name, flag, window[:120])
    for mix in re.findall(r"--mix\s+([A-Za-z-]+)", body):
        assert mix in stress_load.MIXES, (path.name, mix)


@pytest.mark.parametrize("path", PROMPTS, ids=lambda p: p.name)
def test_nothing_the_owner_ruled_out_has_come_back(path: Path) -> None:
    body = text(path)
    for word in FORBIDDEN_EVERYWHERE:
        assert word not in body, (path.name, word)
    cleaned = body.replace("pyvar/dev/anthropic-api-key", "").replace("/dev/stdout", "")
    assert not re.search(r"pyvar-dev|dev\.pyvar\.com|--env dev|\bdev\b", cleaned), path.name
    for word in ("ACCOUNT_ID", "mint_api_key", "revoke_api_key"):
        assert word not in body, (path.name, word)
    assert "success+" in body or "signup" not in body, "signup must use the SES simulator"
    used = set(re.findall(r"\b(DRILL-[A-Z]+|ORIGIN-LOAD|ALARM-TEST|ASSIST-PROD|SOAK)\b", body))
    assert used <= CODES, (path.name, used - CODES)


def test_the_protocol_lists_exactly_the_approval_codes_the_prompts_may_use() -> None:
    body = text(STRESS / "protocol.txt")
    assert (
        set(re.findall(r"\b(DRILL-[A-Z]+|ORIGIN-LOAD|ALARM-TEST|ASSIST-PROD|SOAK)\b", body))
        == CODES
    )
    assert "ENV is always prod" in body and "origin/master ONLY" in body
    assert "never merge" in body and "Docs only" in body


def test_the_prod_limits_in_the_protocol_are_the_ones_the_script_enforces() -> None:
    body = text(STRESS / "protocol.txt")
    assert f"at most {stress_load.PUBLIC_DEFAULT_RPS} rps" in body
    assert f"at most {stress_load.PUBLIC_MAX_JOBS} queued jobs per generator run" in body
    assert "6 tasks" in body and f"{stress_load.PUBLIC_MAX_RPS} rps" in body


def test_the_readme_table_lists_every_prompt_and_the_driver_points_to_it() -> None:
    readme = text(STRESS / "README.md")
    for path in PROMPTS:
        assert path.name in readme, path.name
    assert "docs/stress/driver.txt" in readme and "docs/stress/protocol.txt" in readme
    driver = text(STRESS / "driver.txt")
    assert "README.md" in driver and "protocol.txt" in driver and "never merged by you" in driver


def test_the_plan_says_what_superseded_it() -> None:
    plan = text(STRESS / "PLAN.md")
    assert plan.startswith(
        "# Stress-test plan before the education invitations (read the box first)"
    )
    assert "Prod only" in plan and "No WAF change, ever" in plan


def test_the_autonomous_trigger_agrees_with_the_prompts_the_codes_and_the_readme() -> None:
    trigger = text(STRESS / "trigger.txt")
    raw = (STRESS / "trigger.txt").read_bytes()
    assert len(raw) < 5000
    raw.decode("ascii")
    assert trigger.startswith("TASK:") and "docs/stress/driver.txt" in trigger
    sessions = re.search(r"SESSIONS=([0-9a-z,]+)", trigger)
    assert sessions is not None
    wanted = sessions.group(1).split(",")
    files = {p.name.split("-")[1]: p.name for p in PROMPTS}
    readme = text(STRESS / "README.md")
    for code in wanted:
        assert code in files, f"no prompt for session {code}"
        assert files[code] in readme
    assert wanted == [c for c in files if c in wanted], "the sessions are not in README order"
    approved = re.search(r"APPROVED=([A-Z,-]+)", trigger)
    assert approved is not None
    codes = set(approved.group(1).split(","))
    assert codes <= CODES
    # a session that needs a code the trigger does not give would be NOT RUN: say so in the trigger
    assert ("ALARM-TEST" in codes) == ("ANNOUNCED=yes" in trigger)
    assert "ALARM-TEST" not in codes and "08" not in wanted and "10" not in wanted
    for word in ("ACCOUNT_ID", "mint_api_key", "mailinator", "Stripe"):
        assert word not in trigger, word
    budget = int(re.search(r"BUDGET=(\d+)", trigger).group(1))  # type: ignore[union-attr]
    caps = {p.name.split("-")[1]: int(re.search(r"stop at US\$(\d+)", text(p)).group(1)) for p in PROMPTS}  # type: ignore[union-attr]
    assert sum(caps[c] for c in wanted) <= budget


def test_the_key_path_needs_no_account_and_session_one_names_its_profile() -> None:
    one = text(STRESS / "prompts" / "prompt-01-baseline.txt")
    assert "--profile keypath --calls 6" in one and "keypath-result" in one
    eleven = text(STRESS / "prompts" / "prompt-11-cleanup-and-cost.txt")
    assert "k@simulator.amazonses.com" in eleven and "n1 to n5" in eleven
    assert "keypath" in stress_load.PROFILES
    for name in ("driver.txt", "README.md", "protocol.txt"):
        assert "ACCOUNT_ID" not in text(STRESS / name), name
