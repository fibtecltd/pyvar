"""
stacks/token_report_stack.py — daily JWT-issuance and API-key email report (per-env)

Reasoning:
- Modeled directly on public_data_stack.py: a small scheduled Lambda with no
  VPC attachment, calling this environment's own API over CloudFront. Takes
  jwt_secret as a live construct reference (like public_data_stack.py, not
  ses_events_stack.py's by-name import) — there's no dependency cycle here,
  so the simpler form is used.
- Deliberately per-environment, not shared: see
  lambda/token_report_publisher/handler.py's own module docstring for why
  dev and prod each send their own separate email rather than combining
  into one (this codebase has no existing cross-environment shared stack,
  and building the first one wasn't judged worth it for a daily count).
- ses_identity.grant_send_email is the exact grant api_stack.py already uses
  for the ECS task role — same identity, same permission, just a second
  principal (this Lambda's role) added to it. That grant alone is NOT
  sufficient, though — see the configuration_set policy statement below for
  why (api_stack.py already hit and documented this exact gap once).
- The mail also carries the API keys issued per account, as a CSV attachment that
  holds e-mail addresses (GET /internal/key-report; docs/api-key-report-runbook.md
  section 5).
- It also says whether each alert topic's weekly test got through (stacks/alarm_path_test.py), because this mail does
  not depend on those topics. The Lambda may read the test alarms' history and the topics' attributes, nothing more.
- The timeout covers two API calls of up to 15 s each, the alarm checks (three topics, at most about 16 s each) and
  the send.
- No reserved_concurrent_executions — same account-wide Lambda concurrency
  ceiling (10, all must stay UNRESERVED) documented in
  public_data_stack.py's own docstring applies here too; a single
  once-a-day invocation has no realistic overlap risk regardless.
"""

from __future__ import annotations

import aws_cdk as cdk
from aws_cdk import Duration, Stack
from aws_cdk import aws_events as events
from aws_cdk import aws_events_targets as targets
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_logs as logs
from aws_cdk import aws_secretsmanager as secretsmanager
from aws_cdk import aws_ses as ses
from constructs import Construct
from stacks.alarm_path_test import ALARM_PATH_TEST_SUFFIX, alert_topic_arns

from config import PyvarConfig

NOTIFICATION_RECIPIENT = "info@pyvar.com"


class TokenReportStack(Stack):
    """Scheduled Lambda: emails a daily JWT-issuance and API-key report to info@pyvar.com."""

    def __init__(
        self,
        scope: Construct,
        id: str,
        *,
        cfg: PyvarConfig,
        jwt_secret: secretsmanager.Secret,
        ses_identity: ses.EmailIdentity,
        configuration_set: ses.IConfigurationSet,
        **kwargs,
    ):
        super().__init__(scope, id, **kwargs)

        # ── Lambda execution role ──────────────────────────────────────────────
        fn_role = iam.Role(
            self,
            "TokenReportRole",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name(
                    "service-role/AWSLambdaBasicExecutionRole"
                )
            ],
        )
        jwt_secret.grant_read(fn_role)
        ses_identity.grant_send_email(fn_role)
        # AWS additionally authorizes SendEmail against the CONFIGURATION SET
        # resource itself whenever the identity has one attached as its
        # default (ses_stack.py) — granting only the identity ARN above is
        # not sufficient once that's set. Identical gap and fix as
        # api_stack.py's own task_role grant (see that stack's own comment
        # for the "discovered live" story) — ConfigurationSet has no .arn
        # property, so this is built manually the same way there.
        fn_role.add_to_policy(
            iam.PolicyStatement(
                actions=["ses:SendEmail", "ses:SendRawEmail"],
                resources=[
                    f"arn:aws:ses:{self.region}:{self.account}:configuration-set/"
                    f"{configuration_set.configuration_set_name}"
                ],
            )
        )

        # ── The weekly alarm-path test: read its result, in both regions ──────
        topic_arns = alert_topic_arns(cfg)
        fn_role.add_to_policy(
            iam.PolicyStatement(actions=["sns:GetTopicAttributes"], resources=topic_arns)
        )
        fn_role.add_to_policy(
            iam.PolicyStatement(
                actions=["cloudwatch:DescribeAlarmHistory"],
                resources=[
                    arn.replace(":sns:", ":cloudwatch:").replace(":pyvar-", ":alarm:pyvar-")
                    + ALARM_PATH_TEST_SUFFIX
                    for arn in topic_arns
                ],
            )
        )

        # ── Lambda: fetches the report from the API and emails it ─────────────
        log_group = logs.LogGroup(
            self,
            "TokenReportLogGroup",
            log_group_name=f"/aws/lambda/pyvar-{cfg.env_name}-token-report-publisher",
            retention=logs.RetentionDays.TWO_WEEKS,
            removal_policy=cdk.RemovalPolicy.DESTROY,
        )
        self.function = lambda_.Function(
            self,
            "TokenReportFunction",
            function_name=f"pyvar-{cfg.env_name}-token-report-publisher",
            runtime=lambda_.Runtime.PYTHON_3_11,
            handler="handler.handler",
            code=lambda_.Code.from_asset("lambda/token_report_publisher"),
            role=fn_role,
            timeout=Duration.seconds(120),
            memory_size=128,
            log_group=log_group,
            environment={
                "ENV_NAME": cfg.env_name,
                "JWT_SECRET_ARN": jwt_secret.secret_arn,
                "API_BASE_URL": cfg.api_base_url,
                "SES_DOMAIN": cfg.ses_domain_name,
                "NOTIFICATION_RECIPIENT": NOTIFICATION_RECIPIENT,
                "ALERT_TOPIC_ARNS": ",".join(topic_arns),
            },
        )

        # ── Schedule: once daily at 07:00 UTC ──────────────────────────────────
        events.Rule(
            self,
            "TokenReportSchedule",
            schedule=events.Schedule.cron(minute="0", hour="7"),
            targets=[targets.LambdaFunction(self.function)],
        )
