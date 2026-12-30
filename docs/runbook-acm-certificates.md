# Runbook: the pyvar.com ACM certificates and their expiry alarms

What exists, why it renews by itself, what the alarm means and what to do when it fires. Written 2026-11-30 after AWS's
"Your certificate is renewed" notice for the dev ALB certificate and a read-only check of both regions.

## The four certificates (checked 2026-11-30)

Certificates are named by the first 8 characters of the ARN's UUID, as elsewhere in the docs.

| Certificate | Region | Serves | Expires | Renewal |
| --- | --- | --- | --- | --- |
| dev ALB `0de8a53d…` | eu-west-1 | `pyvar-dev-alb` | 2027-06-16 | renewed 2026-11-30 (valid 198 days) |
| prod ALB `ef671a5f…` | eu-west-1 | `pyvar-prod-alb` | 2027-02-22 | not started yet |
| prod CloudFront `a18950da…` (ARN in `pyvar-cdk/config.py`) | us-east-1 | the prod CloudFront distribution | 2027-02-28 | not started yet (197 days) |
| dev CloudFront `e6929439…` (created by the dev edge stack) | us-east-1 | the dev CloudFront distribution | about 2027-03-01 (91 days left) | not started yet |

The ALB certificates and the prod CloudFront certificate cover `pyvar.com` and `www.pyvar.com`, are DNS-validated, and use the **same pair of
validation CNAMEs** (one for the apex, one for www) in the pyvar.com zone at Aruba (name server `dns.technorail.com`). The dev CloudFront
certificate is also DNS-validated (the edge stack creates it that way); its records were not compared and are presumably the same pair. All ten certificates of the two
regions were `ISSUED` on 2026-11-30, and the two CNAMEs matched ACM's values on 1.1.1.1, 8.8.8.8 and the zone's own server.

## Why nothing needs doing, until it breaks

- ACM renews a DNS-validated certificate by itself, and a renewal with the records in place takes minutes. A renewed
  certificate keeps its ARN, so the ALB listener and the CloudFront distribution pick it up with no deploy. When it starts:
  AWS documents about 60 days before expiry, but the one renewal observed so far (the dev ALB certificate, 2026-11-30)
  completed with about **44 days** left (`DaysToExpiry` 45, 45, 44, then 197 after the reissue). If the same lead time
  holds, the prod certificates renew around **9 January 2027** (prod ALB, expires 2027-02-22) and **15 to 16 January**
  (the CloudFront certificates, expiring 2027-02-28 and about 2027-03-01), not in December.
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
**30** days, missing data not breaching. ACM renewed the dev certificate at about 44 days (it documents 60), so an alarm at 30 means a renewal
has been failing for about two weeks (about a month if it starts at 60): time to fix a record, not yet an outage. The alarm clears by itself after a renewal.

**Check once after the first deploy that `pyvar-<env>-edge-alerts` has a subscriber** (`aws sns list-subscriptions-by-topic
--region us-east-1 --topic-arn arn:aws:sns:us-east-1:<account>:pyvar-<env>-edge-alerts`). The trial lane's WAF alarm uses the
same topic and the stack's own comment says to add one after deploy; an alarm with no subscriber alerts nobody. The daily report
mail now says so when a topic has none (`docs/runbook-alarm-path.md`).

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
--namespace AWS/CertificateManager` (`DaysToExpiry` exists for every certificate). Expected: the four alarms above (dev and prod) and
`DaysToExpiry` above 44 days until a renewal is due, about 197 after one. After the prod renewals are due (expected around
9 to 16 January 2027), repeat the check around **20 January 2027** to see the three that are due renewed.

`DaysToExpiry` lags a reissue: the dev ALB certificate was reissued at 00:52 UTC on 2026-11-30 and the metric still read 44
until 12:42 UTC. The alarm uses the minimum over a day, so for up to a day after a renewal it can still see the old low
value: an old value just after a renewal is not a failed renewal, read `RenewalSummary` in `describe-certificate`.
