"""CloudWatch alarms must be able to publish to the topics they are wired to (run st-20261212, session 8).

An explicit SNS topic policy replaces the implicit default. The alerts stack restated the default for the account's
IAM principals, but CloudWatch alarm actions publish as the service principal cloudwatch.amazonaws.com, so
"CloudWatch Alarms is not authorized to perform: SNS:Publish" and every alarm on pyvar-<env>-alerts paged nobody
(the two topics with no explicit policy, ops-alerts and edge-alerts, delivered). These tests READ the stack
sources (CLAUDE.md, testing rule 5: no test imports aws-cdk-lib); CI's CDK synth does the synthesis.
"""

import re
from pathlib import Path

import pytest

_STACKS = Path(__file__).resolve().parent.parent / "pyvar-cdk" / "stacks"


def _source(name: str) -> str:
    path = _STACKS / name
    if not path.exists():
        pytest.skip(f"source file not found (cannot audit): {path}")
    return path.read_text(encoding="utf-8")


def _names_service_principal(text: str, service: str) -> bool:
    """True when `text` holds iam.ServicePrincipal("<service>.amazonaws.com") (a regex, not a substring test of a host)."""
    pattern = r'ServicePrincipal\(\s*"' + re.escape(service) + r'\.amazonaws\.com"\s*\)'
    return re.search(pattern, text) is not None


def _policy_block(source: str) -> str:
    start = source.index("sns.TopicPolicy(")
    return source[start : source.index("# ── AWS Budgets", start)]


def test_the_alerts_topic_policy_lets_cloudwatch_alarms_publish() -> None:
    block = _policy_block(_source("alerts_stack.py"))
    assert 'sid="AllowCloudWatchAlarmsPublish"' in block
    statement = block[block.index('sid="AllowCloudWatchAlarmsPublish"') :]
    statement = statement[: statement.index('sid="AllowBudgetsPublish"')]
    assert _names_service_principal(statement, "cloudwatch")
    assert 'actions=["sns:Publish"]' in statement
    assert '"aws:SourceAccount": self.account' in statement  # not any account's alarm
    assert "arn:aws:cloudwatch:{self.region}:{self.account}:alarm:*" in statement


def test_the_alerts_topic_policy_still_serves_budgets_and_the_account() -> None:
    block = _policy_block(_source("alerts_stack.py"))
    assert 'sid="AllowBudgetsPublish"' in block and _names_service_principal(block, "budgets")
    assert 'sid="AllowAccountOwnerPublish"' in block


def test_every_stack_that_defines_a_topic_policy_names_cloudwatch() -> None:
    """A new explicit policy on a topic that alarms publish to repeats the mistake unless it says so."""
    for path in sorted(_STACKS.glob("*.py")):
        source = path.read_text(encoding="utf-8")
        for match in re.finditer(r"(?:sns\.TopicPolicy|CfnTopicPolicy)\(", source):
            window = source[match.start() : match.start() + 2500]
            assert _names_service_principal(
                window, "cloudwatch"
            ), f"{path.name}: a topic policy without CloudWatch"
