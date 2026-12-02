"""stacks/certificate_alarm.py — the ACM certificate expiry alarm (docs/runbook-acm-certificates.md).

Reasoning:
- pyvar.com's DNS is at Aruba and is changed by hand (docs/domain-cutover-stage-b-c-plan.md: Route 53 was declined), so
  ACM can renew a certificate only while the two DNS validation CNAMEs (the apex and www) stay in Aruba's zone. All
  four certificates (the dev and prod ALB certificates in eu-west-1, the dev and prod CloudFront certificates in us-east-1) use
  that pair (the check of 2026-11-30 compared three of the four). If someone removes or changes either record, nothing fails until a renewal is due: the first signal
  would be a browser warning on the day a certificate expires. On 2026-11-30 the check of docs/runbook-acm-certificates.md
  found no alarm or rule on certificate expiry in either region although the `DaysToExpiry` metric is published for
  every certificate.
- The alarm: `DaysToExpiry` (the minimum over a day, CDK's default for the metric) below `CERTIFICATE_EXPIRY_ALARM_DAYS`.
  AWS documents that ACM starts renewing about 60 days before expiry; the one renewal observed (the dev ALB certificate,
  2026-11-30) completed with about 44 days left. Either way a renewal with valid records takes minutes, so a certificate
  still under 30 days is one whose renewal has been failing for two to four weeks: time enough to fix a record, not yet
  an outage. A renewed certificate keeps its ARN and its metric jumps up, so the alarm clears itself.
  Certificates now last about 198 days (the renewed dev certificate, 2026-11-30: 198; the CloudFront certificate: 197).
  If they shorten again (the industry limit is expected to fall to 100 days in March 2027, not checked here), revisit
  the number: a short certificate renews later in its life and 30 days could leave too little margin.
- The metric is published in the certificate's own region, so the alarm lives in the stack of that region and sends to
  that region's topic: the API stack (eu-west-1, the alerts topic owned by alerts_stack) for the ALB certificate and the
  edge stack (us-east-1, its own topic) for the CloudFront certificate. Missing data is "not breaching": a certificate
  that is deleted stops publishing and must not page anyone.
- Not here, on purpose: a check that the validation records exist. The alarm reports a renewal that has failed; the
  runbook's `dig` comparison says why.
"""

from __future__ import annotations

from aws_cdk import aws_certificatemanager as acm
from aws_cdk import aws_cloudwatch as cloudwatch
from aws_cdk import aws_cloudwatch_actions as cw_actions
from aws_cdk import aws_sns as sns
from constructs import Construct

CERTIFICATE_EXPIRY_ALARM_DAYS = 30


def add_certificate_expiry_alarm(
    scope: Construct,
    alarm_id: str,
    *,
    certificate: acm.ICertificate,
    alarm_name: str,
    topic: sns.ITopic,
    which: str,
) -> cloudwatch.Alarm:
    """Alarm when `certificate` has fewer than `CERTIFICATE_EXPIRY_ALARM_DAYS` days left, sending to `topic`.

    Args:
        scope: the stack (the alarm is created in the certificate's own region).
        alarm_id: the construct id.
        certificate: the certificate, created here or imported by ARN.
        alarm_name: the alarm's name (`pyvar-<env>-...`; the environment makes it unique in the account).
        topic: the SNS topic of the same region.
        which: what the certificate serves, for the description ("the ALB", "CloudFront").
    """
    alarm = cloudwatch.Alarm(
        scope,
        alarm_id,
        alarm_name=alarm_name,
        alarm_description=(
            f"The ACM certificate of {which} has fewer than {CERTIFICATE_EXPIRY_ALARM_DAYS} days left, so its "
            "automatic renewal has not worked. Usual cause: a DNS validation CNAME for pyvar.com or www.pyvar.com "
            "was removed or changed at Aruba (DNS is managed by hand). Compare the records in "
            "`aws acm describe-certificate` (DomainValidationOptions) with `dig CNAME` and restore them. "
            "See docs/runbook-acm-certificates.md."
        ),
        metric=certificate.metric_days_to_expiry(),
        threshold=CERTIFICATE_EXPIRY_ALARM_DAYS,
        comparison_operator=cloudwatch.ComparisonOperator.LESS_THAN_THRESHOLD,
        evaluation_periods=1,
        treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
    )
    alarm.add_alarm_action(cw_actions.SnsAction(topic))
    return alarm
