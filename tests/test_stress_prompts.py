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
        # cut at a whole word: a flag sliced by the 240-character window (--waf-seconds as --wa) is not a flag
        window = body[match.start() : match.start() + 240].rsplit(" ", 1)[0]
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


# ── the first live run (st-20261208a) stopped at session 0b: the shadow's wait and the smoke run's classes ───────────


def test_the_shadow_waits_for_health_instead_of_sleeping_a_fixed_time() -> None:
    """Run st-20261208a: the shadow's two uvicorn workers had not started when a fixed `sleep 25` ended (0.5 vCPU, a cold
    Numba cache and the trial lane's warm-up: 20 to 50 s measured), so the generator saw /health fail three times and
    aborted. The wait is shell only, because protocol.txt takes effect from master while a script needs a new image.
    """
    body = text(STRESS / "protocol.txt")
    shadow = body[body.index("SHADOW(args)") :]
    assert "sleep 25" not in body
    assert "until curl -sf -m 2 http://127.0.0.1:8000/health >/dev/null || [ $i -ge 30 ]" in shadow
    assert "do i=$((i+1)); sleep 3; done;" in shadow
    # the generator starts after the wait, and the task's exit code is still the generator's
    assert shadow.index("done; python scripts/stress/stress_load.py") > shadow.index("until curl")
    assert "R=$?; kill $P; exit $R" in shadow
    # the wait uses a tool the image has: its own health check is curl
    assert "curl -f http://localhost:8000/health" in (ROOT / "Dockerfile").read_text()


def test_the_smoke_run_draws_the_classes_its_check_names(monkeypatch: pytest.MonkeyPatch) -> None:
    """Check 1 of session 0b wants request lines of static, auth and cheap from step (1). The classes are drawn from a
    fixed seed, and the default seed draws no auth request before the 13th, so the 11 requests of that run had none and
    the check could not be met as written (st-20261208a). The run is replayed here at a fast rate with the same count.
    """
    import asyncio
    import random

    from tests.test_stress_scripts import BASE, Site, lines_of, make

    prompt = text(STRESS / "prompts" / "prompt-00b-script-smoke.txt")
    match = re.search(
        r"\(1\) GEN\(--profile idle --rate ([\d.]+) --duration (\d+) --mix mixed-A --tier pro --seed (\d+) --max-jobs 2\)",
        prompt,
    )
    assert match, "step (1) of session 0b must carry its --seed"
    rate, duration, seed = float(match[1]), float(match[2]), match[3]
    count = len(
        list(
            stress_load.arrival_offsets(
                stress_load.segments_for("idle", rate, duration), False, random.Random(0)
            )
        )
    )
    fast = 50.0
    assert (
        len(
            list(
                stress_load.arrival_offsets(
                    stress_load.segments_for("idle", fast, count / fast), False, random.Random(0)
                )
            )
        )
        == count
    )
    monkeypatch.setattr(stress_load, "POLL_SECONDS", 0.01)
    runner, out = make(
        [
            *BASE,
            "--profile", "idle", "--rate", str(fast), "--duration", str(count / fast),
            "--mix", "mixed-A", "--tier", "pro", "--seed", seed, "--max-jobs", "2",
        ],
        Site(),
    )  # fmt: skip
    assert asyncio.run(runner.run()) == 0
    classes = {line["cls"] for line in lines_of(out)}
    assert {"static", "auth", "cheap"} <= classes, classes
    assert "heavy" not in classes and "queued" not in classes


def test_one_isolated_5xx_is_a_finding_and_not_a_stop() -> None:
    """Run st-20261208b stopped in session 1 on one ELB-generated 502 in 303 requests: the stop rule said "any 5xx" and
    check 10 was a [GATE] at 0.1%, which one error in a few hundred requests can never meet. Sessions 1 and 2 now record
    an isolated 5xx as a finding with its time, class and origin, and stop on a cluster of them; the common stop (ALB 5xx
    over 1% for 2 minutes) and the generator's own aborts are unchanged."""
    first = text(STRESS / "prompts" / "prompt-01-baseline.txt")
    assert "any 5xx on a request in this session" not in first
    assert "3 or more 5xx in this session, or 2 within 60 s" in first
    check10 = next(line for line in first.splitlines() if line.startswith("10 "))
    assert "[GATE]" not in check10 and "a finding, not a gate" in check10
    second = text(STRESS / "prompts" / "prompt-02-ramp-steady.txt")
    check1 = next(line for line in second.splitlines() if line.startswith("1 [GATE] L1"))
    assert "errors over 0.1% are a finding to list, not a gate" in check1
    assert "/health never failed" in check1
    assert "ALB 5xx over 1% for 2 minutes" in text(STRESS / "protocol.txt")


def test_the_two_steps_that_were_oom_killed_ask_for_more_memory_at_the_same_cpu() -> None:
    """Run st-20261209: the engine pass (a shadow that also runs the app in process) and the fresh-task bench (385
    processes, 3 at a time) were killed in a 1 GB task. The run-task override keeps 0.5 vCPU (the cost being measured
    depends on CPU, not memory) and raises the memory to 4 GB, a size Fargate allows at 0.5 vCPU (1 to 4 GB).
    """
    override = 'cpu:"512",memory:"4096"'
    accuracy = text(STRESS / "prompts" / "prompt-04-accuracy-golden.txt")
    cold = text(STRESS / "prompts" / "prompt-03-spike-cold-start.txt")
    assert override in accuracy and "OOM-killed" in accuracy
    assert override in cold and "OOM-killed" in cold and "0.5 vCPU as prod, 4 GB" in cold
    # the override is named once, at the head of the (B) steps, and covers the five accuracy shadows: run st-20261209b
    # saw a status 0 in a serial pass of two 1 GB shadows, and a worker killed for memory is one way to get it
    assert accuracy.count(override) == 1
    head = next(line for line in accuracy.splitlines() if line.startswith("(B) ORIGIN-LOAD"))
    assert override in head and "killed worker is a status 0" in head
    # the load shadows of the other prompts stay at the real size (their numbers depend on it)
    for name in ("prompt-02-ramp-steady.txt", "prompt-01-baseline.txt"):
        assert override not in text(STRESS / "prompts" / name)


def test_the_edge_probe_step_and_check_describe_what_the_probe_now_does() -> None:
    """Run st-20261209: 105 requests in 61 s, only the last five over the limit, no 403 and no recovery time ("NOT SEEN").
    The probe keeps sending after the burst, rests and samples; the prompt reads the new result line.
    """
    prompt = text(STRESS / "prompts" / "prompt-02-ramp-steady.txt")
    assert "--profile wafprobe --waf-seconds 60 --edge-budget 0" in prompt
    assert (
        "then 1 a second until the first 403" in prompt and "samples until served again" in prompt
    )
    check8 = next(line for line in prompt.splitlines() if line.startswith("8 Edge block"))
    assert "wafprobe-result" in check8 and "recovered_after" in check8 and "NOT SEEN" not in check8
    # every flag of the step exists in the generator, and the new ones default to the waits the step describes
    args = stress_load.build_parser().parse_args(
        ["--target", "https://www.pyvar.com", "--run-id", "x", "--profile", "wafprobe"]
    )
    assert (args.waf_seconds, args.waf_wait, args.waf_step) == (60.0, 150.0, 1.0)
    assert (args.waf_rest, args.waf_recover, args.waf_sample) == (120.0, 240.0, 15.0)
    # about 9 minutes at most: 60 + 150 + 120 + 240
    assert args.waf_seconds + args.waf_wait + args.waf_rest + args.waf_recover == 570.0


def test_the_accuracy_prompt_reads_the_baseline_missing_count_and_the_transport_errors() -> None:
    """Run st-20261209b: a status 0 in the serial baseline became an empty baseline answer and gate 4 failed on it."""
    prompt = text(STRESS / "prompts" / "prompt-04-accuracy-golden.txt")
    check4 = next(line for line in prompt.splitlines() if line.startswith("4 [GATE]"))
    assert "baseline_missing 0" in check4 and "finding, not a mismatch" in check4
    assert "transport-error" in prompt
    assert "awslogs" in prompt  # the db_probe output is still read from the task's log


def test_the_first_call_benchmark_takes_a_sample_that_can_finish() -> None:
    """Run st-20261209b: all 385 first-call processes at 0.5 vCPU had not finished after 107 minutes."""
    prompt = text(STRESS / "prompts" / "prompt-03-spike-cold-start.txt")
    assert "--calls,5,--sample,40]" in prompt and "progress line" in prompt
    bench = (ROOT / "scripts" / "trial_weight_bench.py").read_text(encoding="utf-8")
    assert '"--sample"' in bench  # the flag belongs to the benchmark, not to the generator


def test_gate_5_of_the_baseline_names_the_submits_it_covers() -> None:
    prompt = text(STRESS / "prompts" / "prompt-01-baseline.txt")
    gate = next(line for line in prompt.splitlines() if "5 [GATE] vsub" in line)
    assert "runs (1) and (2) through the edge" in gate and "run (3)" in gate and "no gate" in gate


def test_gate_5_reads_the_median_and_the_largest_not_a_p95_of_seven() -> None:
    """Run st-20261211 stopped on a p95 of 7 submits (382.4 ms), which is the largest submit by another name: a first
    request of a fresh process at 440.8 ms. The gate is now the median (300 ms) and the largest (750 ms); st-20261209a's
    regression (3 of 7 submits at 1.0 to 1.1 s, median 569 ms) still fails, and a submit over 300 ms is a finding.
    """
    prompt = text(STRESS / "prompts" / "prompt-01-baseline.txt")
    gate = next(line for line in prompt.splitlines() if "5 [GATE] vsub" in line)
    assert "MEDIAN at most 300 ms" in gate and "LARGEST at most 750 ms" in gate
    assert "vsub p95 300" not in gate  # the line also holds the auth gate, "p95 300"
    assert "finding" in gate

    def median_ok(values: list[float]) -> bool:
        return sorted(values)[len(values) // 2] <= 300

    def largest_ok(values: list[float]) -> bool:
        return max(values) <= 750

    this_run = [127.1, 148.5, 164.1, 201.4, 233.4, 246.1, 440.8]
    old_regression = [91.5, 120.2, 1017.3, 1071.3, 143.1, 164.5, 1138.4]
    assert median_ok(this_run) and largest_ok(this_run)
    assert not (median_ok(old_regression) and largest_ok(old_regression))


# the generator profiles whose requests take their subjects from --tier (cold and warm send queued jobs, which are
# always pro; golden signs enterprise tokens itself, except for its background)
SUBJECT_PROFILES = ("idle", "steady", "quota", "ramp", "step", "spike", "soak")


def test_nothing_before_session_5_spends_the_free_or_education_counters() -> None:
    """Session 5 expects exactly 20 free successes and exactly 100 education ones on subject 0 of the tier. A quota
    counts by subject: session 0b's idle and quota runs and session 4's background used the default tiers (free and
    pro), so the 21st request's 429 would have come at the 15th, a gate FAIL on a counter that was never the test.
    """
    for name in (
        "prompt-00b-script-smoke.txt",
        "prompt-01-baseline.txt",
        "prompt-02-ramp-steady.txt",
        "prompt-03-spike-cold-start.txt",
        "prompt-04-accuracy-golden.txt",
    ):
        for command in re.findall(r"--profile (\w+)([^;\n)]*)", text(STRESS / "prompts" / name)):
            profile, rest = command
            if profile in SUBJECT_PROFILES or (profile == "golden" and "--background" in rest):
                assert re.search(r"--tier (pro|enterprise)\b", rest), (name, profile, rest)


def test_the_long_loads_spread_over_more_subjects_than_the_sessions_before_them() -> None:
    """The soak (about 6,500 compute requests) and the drill load share the pro subjects 0 to 23 with sessions 1 to 3
    (500 a day each): 48 subjects halve each one's share."""
    for name in ("prompt-09-soak.txt", "prompt-07a-drills-service.txt"):
        assert "--tier pro --subs 48 " in text(STRESS / "prompts" / name), name
    drills = text(STRESS / "prompts" / "prompt-07a-drills-service.txt")
    d1 = next(line for line in drills.splitlines() if line.startswith("1 [GATE] D1"))
    assert "PASS at most 120" in d1 and "FAIL over 180" in d1


def test_the_preflight_prompt_is_small_read_only_and_agrees_with_the_scripts() -> None:
    """docs/stress/preflight.txt is run by an agent before a rerun: under 5,000 bytes, no write, and the values it
    expects are the ones in the scripts and the prompts it names."""
    import golden

    raw = (STRESS / "preflight.txt").read_text(encoding="utf-8")
    assert len(raw.encode()) < 5000 and "Change NOTHING" in raw
    assert f"SERIAL_RETRIES = {golden.SERIAL_RETRIES}" in raw
    # a one-off task cannot reach port 8000 (the security group admits only the load balancer): step (v) reads the
    # load balancer's own 502 count instead, and a count above 0 is NOT SEEN, never a FAIL
    assert "HTTPCode_ELB_502_Count" in raw and "kept 200" not in raw and "never a FAIL" in raw
    # the pyvar-cdk change of run st-20261211 reaches prod through the pipeline: the image tag must hold it, and the
    # service must carry the new health check values (the stack's own source holds the same numbers)
    assert "scripts pyvar-cdk" in raw
    assert "healthCheckGracePeriodSeconds must be 180" in raw and "startPeriod 150" in raw
    stack = (ROOT / "pyvar-cdk" / "stacks" / "api_stack.py").read_text(encoding="utf-8")
    assert "health_check_grace_period=Duration.seconds(180)" in stack
    assert "start_period=Duration.seconds(150)" in stack
    assert f'prints "{golden.SERIAL_RETRIES}"' in raw
    for command in ("trial_ctl.py,status,--json", "assistant_ctl.py,status,--json"):
        assert command in raw
    for write in (
        "update-service",
        "stop-task --",
        "terminate-instances",
        "put-",
        "delete-",
        "suspend-processes",
    ):
        assert write not in raw
    # what it expects of the prompts is what the prompts say
    assert "--profile quota --count 5 --tier pro" in text(
        STRESS / "prompts" / "prompt-00b-script-smoke.txt"
    )
    assert "--background 1 --tier pro" in text(STRESS / "prompts" / "prompt-04-accuracy-golden.txt")
    help_text = stress_load.build_parser().format_help()
    assert "--waf-recover" in help_text and "--waf-sample" in help_text


def test_the_trial_steps_stay_inside_the_per_network_cap() -> None:
    """Run st-20261210 stopped at session 6: session 5 asked for 5 tickets at once, the lane lets one cloud network (all
    our tasks share it) take 2 an hour, three were refused and pyvar-prod-trial-asn-cap paged people. Session 1 takes its
    2; session 5 takes 1, in an hour with no ticket before it."""
    first = text(STRESS / "prompts" / "prompt-01-baseline.txt")
    assert re.search(r"--profile trial --tickets 2\b", first)
    quotas = text(STRESS / "prompts" / "prompt-05-quotas-counters.txt")
    assert "--profile trial --burst 1 --calls 1" in quotas
    assert "next hour" in quotas and "pyvar-prod-trial-asn-cap" in quotas
    check7 = next(line for line in quotas.splitlines() if line.startswith("7 Trial"))
    assert "1 ticket issued" in check7 and "5 tickets" not in check7
    assert not re.search(r"--burst [2-9]|--burst \d\d", quotas)


def test_the_assistant_harness_runs_only_when_the_owner_names_the_key_read() -> None:
    """The run message of the autonomous runs says no step may read a key; the harness reads the dev Anthropic key. The
    prompt now says that without the owner's naming it check 6 is NOT RUN and that is not a stop."""
    prompt = text(STRESS / "prompts" / "prompt-06-assistant.txt")
    assert "ONLY when the owner's message names this one read" in prompt
    assert "which is not a stop" in prompt and "pip install --target $WORK/site" in prompt


def test_the_service_drills_do_not_stop_on_what_they_are_meant_to_cause() -> None:
    drills = text(STRESS / "prompts" / "prompt-07a-drills-service.txt")
    rules = next(line for line in drills.splitlines() if line.startswith("STOP RULES"))
    assert (
        "common, except that in D1 to D3" in rules
        and "ALB 5xx share over 1% for 2 minutes" in rules
    )


def test_the_driver_can_carry_the_sessions_of_an_earlier_run() -> None:
    driver = text(STRESS / "driver.txt")
    assert (
        "CARRY=<RUN_ID of an earlier run>" in driver
        and "(in this run, or in the CARRY run)" in driver
    )


def test_each_queue_drill_trial_has_its_own_simulation_count_and_the_kill_waits_for_two() -> None:
    """Run st-20261210a: two tasks of one RUN_ID send identical job bodies (the unique part is the job's number inside
    its task) and the result cache keeps an answer for an hour, so a repeated trial queued nothing; and one kill landed
    on the site's own refresher job, which shows as 1 in flight."""
    prompt = text(STRESS / "prompts" / "prompt-07b-drills-queue.txt")
    assert "--sims <99000 + the trial's number 1 to 4" in prompt and "--sims 100000;" not in prompt
    assert "as soon as it shows 2 or more" in prompt and "refresher job" in prompt
    assert stress_load.var_payload("r", 0, 99_001) != stress_load.var_payload("r", 0, 99_002)
    assert stress_load.var_payload("r", 0, 99_001) == stress_load.var_payload("r", 0, 99_001)


def test_the_queue_drills_ask_only_what_a_pro_subject_may_queue() -> None:
    """Run st-20261211a: 7b's --sims of 100001 to 100004 are above the pro cap (the route answers 403), and the default
    tiers (free and pro) put a free subject, whose day counter session 5 had spent, among the six: all six submits were
    refused, nothing was queued and no worker was killed. Every --sims of the prompt must fit the pro cap (with room for
    the retries), every killjob and backlog call must say --tier pro, and the subjects must start the day at 0.
    """
    from api.tiers import policy_for

    prompt = text(STRESS / "prompts" / "prompt-07b-drills-queue.txt")
    cap = policy_for("pro").max_simulations
    base = int(re.search(r"--sims <(\d+) \+ the trial's number", prompt).group(1))
    assert base + 1 <= cap and base + 6 <= cap  # four trials, and a retry takes the next number
    for fallback in re.findall(r"--sims (\d+)\.", prompt):
        assert int(fallback) <= cap
    for command in ("--profile killjob", "--profile backlog"):
        for line in (ln for ln in prompt.splitlines() if command in ln):
            for call in line.split(command)[1:]:
                assert "--tier pro --run-id <RUN_ID>-q" in call.split(";")[0].split(".")[0], call[
                    :80
                ]
    assert len(prompt.encode()) < 5000


def test_the_soak_has_its_own_subjects_and_a_seed_for_each_task() -> None:
    """Run st-20261211a stopped the soak after 6 minutes: sessions 2, 3 and 7a had spent the pro subjects of RUN_ID
    (7,238 and about 1,650 compute requests against 500 a day each) and the four tasks, on one seed, sent the same
    request to the same subject in the same second. The soak takes its own subjects (a second --run-id wins over
    GEN's: the last one of an option is the one argparse keeps) and a seed per task."""
    prompt = text(STRESS / "prompts" / "prompt-09-soak.txt")
    assert "--seed <1 to 4, one per task> --run-id <RUN_ID>-s9" in prompt
    args = stress_load.build_parser().parse_args(
        ["--target", "https://www.pyvar.com", "--run-id", "st-20261211b", "--profile", "soak"]
        + ["--run-id", "st-20261211b-s9", "--seed", "3", "--tier", "pro", "--subs", "48"]
    )
    assert args.run_id == "st-20261211b-s9" and args.seed == 3
    assert len("st-20261211b-s9") <= 24  # the generator's own limit on a run label
    assert len(prompt.encode()) < 5000


def test_the_findings_check_is_small_and_reads_only() -> None:
    """docs/stress/verify-findings-st-20261210a.txt is run by an agent against prod: under 5,000 bytes and no write."""
    raw = (STRESS / "verify-findings-st-20261210a.txt").read_text(encoding="utf-8")
    assert len(raw.encode()) < 5000 and "Change NOTHING" in raw
    for write in (
        "update-service",
        "stop-task --",
        "terminate-instances",
        "put-",
        "delete-",
        "run-task ",
        "failover",
    ):
        assert write not in raw.replace("no run-task", "")
    assert "recommendation" in raw  # facts only
