# Runbook: can the alarms reach you?

Until 2026-12-12 CloudWatch was not allowed to publish to `pyvar-prod-alerts`, so 20 alarms reached nobody and nothing said so
(`docs/stress/results/st-20261212.md`). Since then each alert topic is tested every week and the daily mail reports the result.

## 1. What happens every week

| Topic | Region and stack | What sends to it |
| --- | --- | --- |
| `pyvar-<env>-alerts` | eu-west-1, `alerts_stack.py` | most alarms: API, workers, queue age, database, assistant, trial lane, ALB certificate; the budget |
| `pyvar-<env>-ops-alerts` | eu-west-1, `queue_stack.py` | jobs that failed for good (the dead-letter queue) |
| `pyvar-<env>-edge-alerts` | us-east-1, `edge_stack.py` | WAF blocks on the trial lane, the CloudFront certificate |

1. **Monday, 06:30 UTC:** a schedule sets off one test alarm per topic, `<topic>-path-test`. You get one mail per topic; its text
   says TEST ONLY. Nothing is wrong, and nothing needs doing. The alarm goes back to OK by itself.
2. **Every day, 07:00 UTC:** the daily report mail has a part "Can the alarms reach you?" with one line per topic. If a line is not
   well, the subject says **CHECK THE ALARMS**. That mail goes through SES, not through these topics.

The mail can say that CloudWatch delivered to the topic and that somebody is subscribed. It cannot say that the mail reached your
inbox: the Monday mails are the proof of that, so look at them now and then (and in the spam folder if one is missing).

## 2. What each line means, and what to do

| Line | Meaning | What to do |
| --- | --- | --- |
| `OK, last test ...` | the last test went through | nothing |
| `waiting for its first test` | the test alarm was created or changed in the last 8 days and has not run | wait for Monday, or section 3 |
| `TEST FAILED` | CloudWatch could not publish to the topic | read the reason (section 3, second command). "Not authorized" means the topic's policy lost the statement `AllowCloudWatchAlarmsPublish` of `alerts_stack.py`: run the pipeline again, then test again. If the alerts stack is what fails in the pipeline, repair the policy by hand (section 6) |
| `NOBODY SUBSCRIBED` | no confirmed subscriber | subscribe an address (section 4) and confirm it from the mail AWS sends. Every alert mail has an unsubscribe link: one click on it causes this |
| `NO TEST in the last 8 days` | the schedule did not run, or the alarm was already in ALARM | look at the schedule `<topic>-path-test` in EventBridge Scheduler and at the alarm's history |
| `NOT CHECKED (...)` | the report could not read the result | the name in brackets is AWS's error code; `AccessDenied` is the report's role (`token_report_stack.py`) |

After a repair the line changes with the next test, not before: run one by hand.

## 3. Testing one topic now

`us-east-1` for `edge-alerts`, `eu-west-1` for the other two. This sends one test mail and changes nothing else.

```
aws cloudwatch set-alarm-state --region eu-west-1 --alarm-name pyvar-prod-alerts-path-test \
  --state-value ALARM --state-reason "Test by hand"
aws cloudwatch describe-alarm-history --region eu-west-1 --alarm-name pyvar-prod-alerts-path-test \
  --history-item-type Action --max-items 1
```

The action runs only when the state changes. If the alarm is still in ALARM from the last test, wait a few minutes.

## 4. Subscribing an address

Subscriptions are made by hand and are not in the code (no address in a public repository). A pipeline run does not touch them.

```
aws sns subscribe --region eu-west-1 --protocol email --notification-endpoint <address> \
  --topic-arn arn:aws:sns:eu-west-1:<account>:pyvar-prod-alerts
```

The subscription counts only once the link in AWS's mail has been clicked.

## 5. What this does not test

- **Whether an alarm would go off.** The test proves the way from an alarm to you, not that a threshold is right.
- **Each alarm one by one.** What refused them was the topic's policy, which treats every alarm of the account alike, so one alarm
  per topic stands for all of them. An alarm whose actions someone switched off in the console is not noticed.
- **The budget's own mails.** AWS Budgets publishes under its own statement of the topic's policy.

## 6. Repairing a topic's policy by hand

Only when the pipeline cannot do it, for example because an update of the alerts stack failed and CloudFormation went back to an
older policy. It replaces the whole policy, so start from the live one.

1. Save the live policy:
   `aws sns get-topic-attributes --region eu-west-1 --topic-arn <topic ARN> --query Attributes.Policy --output text > policy.json`
2. Keep every statement in it and add this one to `Statement` (`<region>`, `<account>` and `<topic ARN>` filled in):

   ```
   {"Sid": "AllowCloudWatchAlarmsPublish", "Effect": "Allow",
    "Principal": {"Service": "cloudwatch.amazonaws.com"}, "Action": "sns:Publish", "Resource": "<topic ARN>",
    "Condition": {"StringEquals": {"aws:SourceAccount": "<account>"},
                  "ArnLike": {"aws:SourceArn": "arn:aws:cloudwatch:<region>:<account>:alarm:*"}}}
   ```
3. Write it back:
   `aws sns set-topic-attributes --region eu-west-1 --topic-arn <topic ARN> --attribute-name Policy --attribute-value file://policy.json`
4. Test the topic (section 3).

Code: `pyvar-cdk/stacks/alarm_path_test.py` (alarm and schedule), `pyvar-cdk/lambda/token_report_publisher/handler.py` (the mail).
A new topic for alarms needs both: `tests/test_cdk_alarm_path.py` fails without them.
