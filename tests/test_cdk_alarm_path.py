"""tests/test_cdk_alarm_path.py — the pipeline deploys the alerts, and every alert topic is tested weekly.

Reasoning:
- Two mistakes of the past are pinned. A stack built in app.py but missing from PyvarDeployStage merges, passes CI and never
  reaches dev or prod (token_report once, alerts_stack until 2026-12-30). And a topic can refuse every alarm in silence
  (docs/stress/results/st-20261212.md), so each topic that alarms publish to has a test alarm (stacks/alarm_path_test.py).
- The stack sources are READ, not run: no test imports aws-cdk-lib (CLAUDE.md, testing rule 5). The synthesized templates
  were compared with master's when this was written; the PR has the list.
- What the daily mail makes of the result is tests/test_alarm_path_report.py.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

CDK = Path(__file__).resolve().parents[1] / "pyvar-cdk"
STACKS = CDK / "stacks"

# Built by app.py and deliberately not in the pipeline's stage.
DEPLOYED_BY_HAND = {
    "pipeline_stack": "the pipeline itself (it updates itself)",
    "ami_stack": "the Image Builder pipeline (CLAUDE.md section 11)",
    "local_package_stack": "a build that is started by hand",
    "alb_waf_stack": "a fallback for running without CloudFront, not deployed with it",
}


def source(path: Path) -> str:
    if not path.exists():
        pytest.skip(f"source file not found (cannot audit): {path}")
    return path.read_text(encoding="utf-8")


def stage() -> str:
    text = source(STACKS / "pipeline_stack.py")
    return text[text.index("class PyvarDeployStage") :]


def imported_stacks(text: str) -> set[str]:
    return set(re.findall(r"from stacks\.(\w+_stack) import", text))


def test_every_application_stack_is_deployed_by_the_pipeline() -> None:
    in_app = imported_stacks(source(CDK / "app.py"))
    assert "alerts_stack" in in_app and set(DEPLOYED_BY_HAND) <= in_app
    assert in_app - imported_stacks(stage()) == set(DEPLOYED_BY_HAND)


def test_the_stage_updates_the_live_dashboard_stack() -> None:
    call = stage()[stage().index("observability = ObservabilityStack(") :]
    assert 'stack_name=f"{prefix}-observability"' in call[: call.index("\n        )")]
    assert "observability.add_dependency(api)" in stage()


def test_the_stage_updates_the_live_alerts_stack_and_does_not_make_a_second_one() -> None:
    call = stage()[stage().index("alerts = AlertsStack(") :]
    call = call[: call.index("\n        )")]
    assert 'stack_name=f"{prefix}-alerts"' in call
    for upstream in ("api", "compute", "ses_events"):
        assert f"alerts.add_dependency({upstream})" in stage()


def test_every_topic_that_alarms_publish_to_has_a_weekly_test() -> None:
    topics, tested = set(), set()
    for path in STACKS.glob("*_stack.py"):
        text = source(path)
        if "cw_actions.SnsAction(" in text:
            topics |= set(re.findall(r'topic_name=f"pyvar-\{cfg\.env_name\}-([a-z-]+)"', text))
        tested |= set(
            re.findall(
                r'add_alarm_path_test\(self, [\w.]+, f"pyvar-\{cfg\.env_name\}-([a-z-]+)"\)', text
            )
        )
    helper = source(STACKS / "alarm_path_test.py")
    reported = set(re.findall(r'\((?:cfg\.region|"us-east-1"), "([a-z-]+)"\)', helper))
    assert topics == tested == reported == {"alerts", "ops-alerts", "edge-alerts"}


def test_the_test_may_only_set_off_its_own_alarm() -> None:
    helper = source(STACKS / "alarm_path_test.py")
    assert 'actions=["cloudwatch:SetAlarmState"], resources=[alarm.alarm_arn]' in helper
    assert '"StringEquals": {"aws:SourceAccount": stack.account}' in helper
    assert "aws-sdk:cloudwatch:setAlarmState" in helper
    # back to OK by itself, or the next week's SetAlarmState would change nothing and send nothing
    assert "treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING" in helper


def test_the_report_reads_the_result_after_the_test_has_run() -> None:
    helper, report = source(STACKS / "alarm_path_test.py"), source(STACKS / "token_report_stack.py")
    minute, hour = re.search(r'"cron\((\d+) (\d+) \? \* MON \*\)"', helper).groups()  # type: ignore[union-attr]
    last_try = int(hour) * 60 + int(minute) + 900 // 60
    assert "maximum_event_age_in_seconds=900" in helper
    sent = re.search(r'cron\(minute="(\d+)", hour="(\d+)"\)', report)
    assert sent is not None and last_try < int(sent[2]) * 60 + int(sent[1])


def test_the_report_and_the_stacks_name_the_test_alarms_alike() -> None:
    handler = source(CDK / "lambda" / "token_report_publisher" / "handler.py")
    pattern = r'^ALARM_PATH_TEST_SUFFIX = "([a-z-]+)"'
    ours = re.findall(pattern, source(STACKS / "alarm_path_test.py"), flags=re.M)
    assert ours == re.findall(pattern, handler, flags=re.M) == ["-path-test"]
