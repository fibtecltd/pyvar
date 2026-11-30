# Runbook: the pyvar.com ACM certificates and their expiry alarms

What exists, why it renews by itself, what the alarm means and what to do when it fires. Written 2026-11-30 after AWS's
"Your certificate is renewed" notice for the dev ALB certificate and a read-only check of both regions.

## The three certificates (checked 2026-11-30)

| Certificate | Region | Serves | Expires | Renewal |
| --- | --- | --- | --- | --- |
| dev ALB `…8fe419ca` | eu-west-1 | `pyvar-dev-alb` | 2027-06-16 | renewed 2026-11-30 (valid 198 days) |
| prod ALB `…319b14ca` | eu-west-1 | `pyvar-prod-alb` | 2027-02-22 | not started yet |
| CloudFront `…8e512f3e` (ARN in `pyvar-cdk/config.py`) | us-east-1 | the prod CloudFront distribution | 2027-02-28 | not started yet (197 days) |

All three cover `pyvar.com` and `www.pyvar.com`, are DNS-validated, and use the **same pair of validation CNAMEs** (one for
the apex, one for www) in the pyvar.com zone at Aruba (name server `dns.technorail.com`). All ten certificates of the two
regions were `ISSUED` on 2026-11-30, and the two CNAMEs matched ACM's values on 1.1.1.1, 8.8.8.8 and the zone's own server.

## Why nothing needs doing, until it breaks

- ACM renews a DNS-validated certificate by itself, normally starting about 60 days before expiry (so the prod
  certificates should start around 24 and 30 December 2026), and a renewal with the records in place takes minutes. A
  renewed certificate keeps its ARN, so the ALB listener and the CloudFront distribution pick it up with no deploy.
- The one dependency is the pair of CNAMEs. **DNS is managed by hand at Aruba** (`docs/domain-cutover-stage-b-c-plan.md`:
  Route 53 was declined; no automation touches it). If either record is removed or changed, nothing fails until a renewal
  is due, and the first sign without the alarm would be a browser warning on the day of expiry.
- Certificates are getting shorter: 197 and 198 days now. The industry limit is expected to fall to 100 days in March 2027
  (not checked), which means a renewal about twice a year now and more often later.

## The alarms

| Alarm | Region and stack | Topic |
| --- | --- | --- |
| `pyvar-<env>-alb-certificate-expiry` | eu-west-1, `pyvar-<env>-api` (`api_stack.py`) | `pyvar-<env>-alerts` (owned by `alerts_stack.py`) |
| `pyvar-<env>-cloudfront-certificate-expiry` | us-east-1, `pyvar-<env>-edge` (`edge_stack.py`) | `pyvar-<env>-edge-alerts` (created by the edge stack **without subscribers**) |

Both are built by `pyvar-cdk/stacks/certificate_alarm.py`: `AWS/CertificateManager` `DaysToExpiry`, minimum over a day, below
**30** days, missing data not breaching. ACM starts renewing at about 60 days, so an alarm at 30 means the renewal has been
failing for about a month: time to fix a record, not yet an outage. The alarm clears by itself after a renewal.

**Check once after the first deploy that `pyvar-<env>-edge-alerts` has a subscriber** (`aws sns list-subscriptions-by-topic
--region us-east-1 --topic-arn arn:aws:sns:us-east-1:<account>:pyvar-<env>-edge-alerts`). The trial lane's WAF alarm uses the
same topic and the stack's own comment says to add one after deploy; an alarm with no subscriber alerts nobody.

## When an alarm fires

1. Which certificate: `aws acm describe-certificate --region <region> --certificate-arn <arn>`. Read `Status`,
   `NotAfter`, `RenewalSummary` (`RenewalStatus`, `RenewalStatusReason`) and, for each name in `DomainValidationOptions`,
   `ValidationStatus` and `ResourceRecord` (Name, Type, Value).
2. The records: `dig +short CNAME <ResourceRecord.Name> @1.1.1.1`, the same against the zone's own server
   (`dig +short NS pyvar.com`). A missing or different value is the usual cause.
3. Restore the record at Aruba in its web UI (manual). ACM retries by itself; per AWS's documentation `aws acm renew-certificate`
   is for exported private certificates only, so there is nothing to run. Check again with step 1 after a few minutes.
4. If the records match and the renewal still fails, read `RenewalStatusReason` and open an AWS support case: that is not
   a DNS problem.

If DNS ever moves (Route 53, another registrar), move the two validation CNAMEs with it before the old zone is retired.

## Checking by hand (read-only)

For each region (`eu-west-1`, `us-east-1`): `aws acm list-certificates` (Status, NotAfter, InUse), `describe-certificate` as
above, `aws cloudwatch describe-alarms` filtered to namespace `AWS/CertificateManager`, and `aws cloudwatch list-metrics
--namespace AWS/CertificateManager` (`DaysToExpiry` exists for every certificate). Expected: the three alarms above in the
environments that have been deployed, and `DaysToExpiry` over 75 days (before 24 December) or back above 30 after a renewal.
After the prod renewals are due, repeat the check around 2 January 2027 to see both prod certificates renewed.
