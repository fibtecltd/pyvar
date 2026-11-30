"""tests/test_cdk_certificate_alarms.py — the ACM certificate expiry alarms (docs/runbook-acm-certificates.md).

Reasoning:
- ACM renews the three pyvar.com certificates by itself only while the two DNS validation CNAMEs stay in Aruba's zone, and
  nothing watched for a renewal that had failed. An alarm that is built wrongly, sends to the wrong region's topic or is
  silently dropped by a refactor looks exactly like a working one until the day a certificate expires, so the contracts are
  pinned here as tests/test_cdk_assistant_infra.py and tests/test_cdk_trial_lane.py pin theirs: the CDK source is READ
  (with `ast` and regular expressions), so aws-cdk-lib is not needed for these. One more test builds the alarm with
  aws-cdk-lib when it is installed and checks the CloudFormation properties.
- The synthesized templates of dev and prod were compared before and after by hand when this was written (the PR
  description): four added alarms (the ALB and CloudFront alarm of each environment) and nothing else.
"""

from __future__ import annotations

import ast
import importlib.util
import re
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]
STACKS = ROOT / "pyvar-cdk" / "stacks"
HELPER = STACKS / "certificate_alarm.py"
RUNBOOK = ROOT / "docs" / "runbook-acm-certificates.md"


def text(path: Path) -> str:
    if not path.exists():
        pytest.skip(f"source file not found (cannot audit): {path}")
    return path.read_text(encoding="utf-8")


HELPER_SOURCE = text(HELPER)
API = text(STACKS / "api_stack.py")
EDGE = text(STACKS / "edge_stack.py")
DOC = text(RUNBOOK)


def literal(source: str, name: str) -> object:
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name) and target.id == name:
                return ast.literal_eval(node.value)
    raise AssertionError(f"{name} not found")


def call_text(source: str, function: str) -> str:
    """The text of the first call `function(...)` in a source file, from its name to the matching bracket."""
    start = source.index(function + "(")
    depth = 0
    for index in range(start + len(function), len(source)):
        depth += {"(": 1, ")": -1}.get(source[index], 0)
        if depth == 0:
            return source[start : index + 1]
    raise AssertionError("unbalanced call")


# ------------------------------------------------------------------------------------------------------- the helper


def test_the_alarm_threshold_is_30_days() -> None:
    assert literal(HELPER_SOURCE, "CERTIFICATE_EXPIRY_ALARM_DAYS") == 30


def test_the_helper_alarms_on_days_to_expiry_below_the_threshold_and_stays_quiet_without_data() -> (
    None
):
    assert "certificate.metric_days_to_expiry()" in HELPER_SOURCE
    assert "threshold=CERTIFICATE_EXPIRY_ALARM_DAYS" in HELPER_SOURCE
    assert "ComparisonOperator.LESS_THAN_THRESHOLD" in HELPER_SOURCE
    # a deleted certificate stops publishing: it must not page anyone
    assert "TreatMissingData.NOT_BREACHING" in HELPER_SOURCE
    assert "SnsAction(topic)" in HELPER_SOURCE


def test_the_description_says_what_to_do_and_where_to_read() -> None:
    assert "Aruba" in HELPER_SOURCE and "docs/runbook-acm-certificates.md" in HELPER_SOURCE


# --------------------------------------------------------------------------------------------------- where it is used


def test_the_alb_certificate_alarm_is_in_the_api_stack_and_sends_to_the_alerts_topic() -> None:
    call = call_text(API, "add_certificate_expiry_alarm")
    assert "certificate=alb_certificate" in call
    assert "topic=alerts_topic" in call
    assert 'alarm_name=f"pyvar-{cfg.env_name}-alb-certificate-expiry"' in call
    # the certificate and the topic exist before the call
    assert API.index("alb_certificate = acm.Certificate(") < API.index(call)
    assert API.index("alerts_topic = sns.Topic.from_topic_arn(") < API.index(call)
    assert "from stacks.certificate_alarm import add_certificate_expiry_alarm" in API


def test_the_cloudfront_certificate_alarm_is_in_the_edge_stack_with_the_edge_topic() -> None:
    call = call_text(EDGE, "add_certificate_expiry_alarm")
    assert "certificate=cloudfront_certificate" in call
    assert "topic=self.edge_alerts_topic" in call
    assert 'alarm_name=f"pyvar-{cfg.env_name}-cloudfront-certificate-expiry"' in call
    # no certificate (no domain names): no alarm, not an error
    guard = EDGE.rindex("if cloudfront_certificate is not None:", 0, EDGE.index(call))
    assert EDGE[guard : EDGE.index(call)].count("\n") <= 2
    assert EDGE.index("self.edge_alerts_topic = sns.Topic(") < EDGE.index(call)
    assert "from stacks.certificate_alarm import add_certificate_expiry_alarm" in EDGE


def test_the_alarm_names_are_distinct_and_carry_the_environment() -> None:
    names = re.findall(
        r'alarm_name=f"(pyvar-\{cfg\.env_name\}-[a-z-]*certificate-expiry)"', API + EDGE
    )
    assert sorted(names) == [
        "pyvar-{cfg.env_name}-alb-certificate-expiry",
        "pyvar-{cfg.env_name}-cloudfront-certificate-expiry",
    ]


def test_no_other_stack_builds_a_certificate_alarm() -> None:
    # alerts_stack.py is deployed by hand and is not in the pipeline's stage, so an alarm there never reaches an
    # environment by a merge (the reason api_stack.py's trial alarms give); the metric is also regional.
    users = [
        p.name
        for p in STACKS.glob("*.py")
        if p.name != HELPER.name and "add_certificate_expiry_alarm(" in p.read_text("utf-8")
    ]
    assert sorted(users) == ["api_stack.py", "edge_stack.py"]


# --------------------------------------------------------------------------------------------------------- the runbook


def test_the_runbook_names_the_alarms_the_threshold_and_the_manual_dns() -> None:
    for needle in (
        "pyvar-<env>-alb-certificate-expiry",
        "pyvar-<env>-cloudfront-certificate-expiry",
        "**30** days",
        "DNS is managed by hand at Aruba",
        "without subscribers",
    ):
        assert needle in DOC, needle


# ------------------------------------------------------------------------------------------------------- synthesized


def helper_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("certificate_alarm_under_test", HELPER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_synthesized_alarm_watches_the_certificate_and_sends_to_the_topic() -> None:
    pytest.importorskip("aws_cdk")
    import aws_cdk as cdk
    from aws_cdk import assertions
    from aws_cdk import aws_certificatemanager as acm
    from aws_cdk import aws_sns as sns

    module = helper_module()
    arn = "arn:aws:acm:us-east-1:111111111111:certificate/00000000-0000-0000-0000-000000000000"
    app = cdk.App()
    stack = cdk.Stack(app, "Probe", env=cdk.Environment(account="111111111111", region="us-east-1"))
    topic = sns.Topic(stack, "Topic")
    certificate = acm.Certificate.from_certificate_arn(stack, "Certificate", arn)
    module.add_certificate_expiry_alarm(
        stack,
        "Alarm",
        certificate=certificate,
        alarm_name="pyvar-test-certificate-expiry",
        topic=topic,
        which="a test",
    )
    template = assertions.Template.from_stack(stack)
    template.resource_count_is("AWS::CloudWatch::Alarm", 1)
    template.has_resource_properties(
        "AWS::CloudWatch::Alarm",
        {
            "AlarmName": "pyvar-test-certificate-expiry",
            "Namespace": "AWS/CertificateManager",
            "MetricName": "DaysToExpiry",
            "Dimensions": [{"Name": "CertificateArn", "Value": arn}],
            "Statistic": "Minimum",
            "Period": 86400,
            "Threshold": 30,
            "ComparisonOperator": "LessThanThreshold",
            "EvaluationPeriods": 1,
            "TreatMissingData": "notBreaching",
            "AlarmActions": [{"Ref": assertions.Match.string_like_regexp("^Topic")}],
        },
    )
