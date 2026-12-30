"""stacks/alarm_path_test.py — the weekly test alarm of each alert topic (docs/runbook-alarm-path.md).

Reasoning:
- For an unknown time until 2026-12-12 CloudWatch was not allowed to publish to pyvar-<env>-alerts, so 20 alarms paged nobody
  and nothing said so: SNS's own counters do not show it, because the publish is refused before SNS counts anything
  (docs/stress/results/st-20261212.md). An alarm path is only known to work when something has just gone through it.
- So every topic that alarms publish to has one alarm that exists only to be tested. Every Monday EventBridge Scheduler
  calls CloudWatch's SetAlarmState on it (a "universal target": no Lambda to maintain), CloudWatch runs the alarm's action,
  and the topic's subscribers get a mail that says it is a test. The metric never has data and missing data is "not
  breaching", so CloudWatch puts the alarm back to OK by itself: SetAlarmState only runs an action when the state CHANGES.
- A person does not notice a mail that did not come. The daily report mail (lambda/token_report_publisher) therefore reads
  each test alarm's history and the topic's subscribers, and says so in its subject when a test failed, did not run, or had
  nobody to reach. That mail goes through SES, not through these topics, so a broken topic cannot hide itself.
- One test per topic stands for all of the topic's alarms: what refused them was the topic's policy, which applies to every
  alarm of the account alike. Which alarm sends to which topic is code, not something that breaks on its own.
- Each test lives in the stack that owns the topic, in the topic's own region: an alarm publishes only within its region.
"""

from __future__ import annotations

import json

import aws_cdk as cdk
from aws_cdk import Duration
from aws_cdk import aws_cloudwatch as cloudwatch
from aws_cdk import aws_cloudwatch_actions as cw_actions
from aws_cdk import aws_iam as iam
from aws_cdk import aws_scheduler as scheduler
from aws_cdk import aws_sns as sns

from config import PyvarConfig

# Mondays, half an hour before the daily report mail (token_report_stack.py, 07:00 UTC) reads the result.
ALARM_PATH_TEST_SCHEDULE = "cron(30 6 ? * MON *)"
# The report's Lambda builds the same name from the topic's (lambda/token_report_publisher/handler.py).
ALARM_PATH_TEST_SUFFIX = "-path-test"


def alert_topic_arns(cfg: PyvarConfig) -> list[str]:
    """The ARNs of the topics alarms publish to: each has a test alarm, and the daily report reads all of them.

    By name, not by object: the topics belong to three stacks, one of them in us-east-1.
    """
    return [
        f"arn:aws:sns:{region}:{cfg.account}:pyvar-{cfg.env_name}-{name}"
        for region, name in (
            (cfg.region, "alerts"),  # alerts_stack.py
            (cfg.region, "ops-alerts"),  # queue_stack.py
            ("us-east-1", "edge-alerts"),  # edge_stack.py
        )
    ]


def add_alarm_path_test(stack: cdk.Stack, topic: sns.Topic, topic_name: str) -> cloudwatch.Alarm:
    """Add the test alarm of `topic` and the weekly schedule that sets it off.

    Args:
        stack: the stack that owns the topic (the alarm and the schedule are created in its region).
        topic: the topic.
        topic_name: its physical name (`pyvar-<env>-...`); the alarm and the schedule are named after it.
    """
    name = f"{topic_name}{ALARM_PATH_TEST_SUFFIX}"
    alarm = cloudwatch.Alarm(
        stack,
        "AlarmPathTestAlarm",
        alarm_name=name,
        alarm_description=(
            "TEST ONLY, nothing is wrong. This alarm goes off every Monday at 06:30 UTC to prove that alarms on "
            f"{topic_name} reach you. If you are reading this in a mail, they do. See docs/runbook-alarm-path.md."
        ),
        metric=cloudwatch.Metric(
            namespace="pyvar",
            metric_name="alarm-path-test-never-published",
            statistic="Sum",
            period=Duration.minutes(1),
        ),
        threshold=1,
        comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
        evaluation_periods=1,
        treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
    )
    alarm.add_alarm_action(cw_actions.SnsAction(topic))

    role = iam.Role(
        stack,
        "AlarmPathTestRole",
        assumed_by=iam.ServicePrincipal(
            "scheduler.amazonaws.com",
            conditions={"StringEquals": {"aws:SourceAccount": stack.account}},
        ),
        description=f"EventBridge Scheduler: set off the test alarm {name}, nothing else",
    )
    role.add_to_policy(
        iam.PolicyStatement(actions=["cloudwatch:SetAlarmState"], resources=[alarm.alarm_arn])
    )
    schedule = scheduler.CfnSchedule(
        stack,
        "AlarmPathTestSchedule",
        name=name,
        description=f"Weekly test of the alarm path of {topic_name} (docs/runbook-alarm-path.md)",
        schedule_expression=ALARM_PATH_TEST_SCHEDULE,
        schedule_expression_timezone="UTC",
        flexible_time_window=scheduler.CfnSchedule.FlexibleTimeWindowProperty(mode="OFF"),
        target=scheduler.CfnSchedule.TargetProperty(
            arn="arn:aws:scheduler:::aws-sdk:cloudwatch:setAlarmState",
            role_arn=role.role_arn,
            input=json.dumps(
                {
                    "AlarmName": name,
                    "StateValue": "ALARM",
                    "StateReason": "Weekly test of the alarm path. Nothing is wrong.",
                }
            ),
            retry_policy=scheduler.CfnSchedule.RetryPolicyProperty(
                maximum_event_age_in_seconds=900,  # over before the 07:00 report reads the result
                maximum_retry_attempts=3,
            ),
        ),
    )
    # Scheduler checks at creation that it can assume the role: create it after the role AND its policy.
    schedule.node.add_dependency(role)
    return alarm
