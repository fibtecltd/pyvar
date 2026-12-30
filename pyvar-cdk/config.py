"""
config.py — Per-environment configuration for the pyvar CDK project.

Reasoning:
- A single dataclass drives all stack parameters.
- Switching environments is a single --context env=prod flag.
- Keeping sizing/capacity outside the stack code means stacks
  are readable policies, not a mix of logic and constants.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class PyvarConfig:
    env_name: str
    account: str
    region: str = "eu-west-1"  # Dublin — closest to EU financial market data

    # ── Domain ────────────────────────────────────────────────────────────────
    domain_name: str = "pyvar.com"
    hosted_zone_id: str = ""  # fill in after creating the zone
    certificate_arn: str = ""  # ACM cert in us-east-1 for CloudFront

    # Google OAuth Client ID for api/routes/auth.py::google_sign_in — the
    # expected `aud` claim on every Google ID token the route verifies. Not
    # a secret (config.py's own comment on the matching app field explains
    # why: it's also embedded client-side in portal/index.html), so unlike
    # jwt_secret/stripe_*/sentry_dsn above it's a plain ECS environment
    # variable (api_stack.py), not a Secrets Manager entry. One Client ID
    # shared across every environment (no dev/prod override block below,
    # same as hosted_zone_id) — the Google Cloud OAuth app's Authorized
    # JavaScript origins list dev.pyvar.com, pyvar.com, and www.pyvar.com
    # all under this one client, so dev and prod both verify against it.
    google_oauth_client_id: str = (
        "239817412150-4vv9u7jds7vl2mb5iefqgro0jund6oij.apps.googleusercontent.com"
    )

    # Portal assistant menus (docs/assistant-plan-implementation.md, section 9): the
    # "What it does / When to use it / Compare with" buttons that serve answers from the
    # committed bank (portal/assistant/bank/). False everywhere except the "dev" and "prod"
    # overrides below. The app reads it as ASSISTANT_ENABLED (config.py assistant_enabled) and
    # shows the widget only when it is true AND the bank's manifest is complete; no model is
    # called when a visitor clicks. api_stack.py sets the environment variable only when
    # this is True, so staging's task definition is unchanged.
    assistant_enabled: bool = False

    # Typed-question gateway, POST /api/v1/assistant/ask (docs/assistant-plan-implementation.md; CLAUDE.md 3.7): a
    # visitor types a question and a model answers it. The app reads it as ASSISTANT_TYPED_ENABLED (config.py
    # assistant_typed_enabled) and answers only when assistant_enabled is ALSO true. On in dev (the live run, passed
    # 2026-11-28) and, since the owner's go of 2026-11-28, in prod to the allowlist only (below); off in staging.
    # /public/config reports it to the portal, which then adds the typed box
    # (portal/assistant-typed.js). Do not turn it on in another environment until the privacy and terms pages
    # name the model provider (tests/test_assistant_privacy_terms.py fails if a CDK environment sets this to True
    # without them), the secret pyvar/<env>/anthropic-api-key exists, the watchdog below is on, and the owner has
    # decided the launch settings. api_stack.py sets the environment variable only when this is True.
    assistant_typed_enabled: bool = False

    # The typed assistant's watchdog (CLAUDE.md 3.8): background audits, pins and the degrade flag. It must be ON
    # wherever assistant_typed_enabled is on outside a test (tests/test_cdk_assistant_infra.py pins that). The app
    # reads it as ASSISTANT_WATCHDOG_ENABLED (config.py assistant_watchdog_enabled). On in dev and prod with the typed
    # route, off in staging; api_stack.py sets the environment variable only when this is True.
    assistant_watchdog_enabled: bool = False

    # The typed assistant's allowlist (docs/assistant-runbook.md): while true, only signed-in accounts an operator has
    # put in the Redis set pyvar:assistant:allow (scripts/assistant_allow.py) may ask a typed question; everyone else,
    # anonymous visitors included, is refused before any quota or model call. The app reads it as
    # ASSISTANT_ALLOWLIST_ENABLED (config.py assistant_allowlist_enabled). On in prod together with the typed flag for
    # the first weeks (docs/assistant-runbook.md section 2, stage 2); the owner removes that line, in a PR of its own,
    # to open the route to every signed-in account (stage 3). Off in dev and staging. api_stack.py sets the
    # environment variable only when this is True.
    assistant_allowlist_enabled: bool = False

    # The typed assistant's quotas where the owner overrides the app's defaults (config.py assistant_quota_anon_per_hour,
    # assistant_quota_enterprise_daily: 10 an hour per IP and 500 a day). None leaves the app's default; a number, 0
    # included, is passed as ASSISTANT_QUOTA_ANON_PER_HOUR / ASSISTANT_QUOTA_ENTERPRISE_DAILY. A quota of 0 answers 429
    # and calls no model (tests/test_assistant_allowlist.py): it keeps an audience out while the allowlist is off
    # (docs/assistant-runbook.md section 2; at stage 3 signed-in free and Pro accounts only, anonymous visitors and
    # enterprise at stage 4). The enterprise quota also covers the service tier "internal" (api/tiers.py).
    assistant_quota_anon_per_hour: int | None = None
    assistant_quota_enterprise_daily: int | None = None

    # Education tier (docs/plan-education-tier.md, A2): a free, finite grant to a teacher or student, given by
    # hand with scripts/education_grant.py. The app reads it as EDUCATION_TIER_ENABLED (config.py
    # education_tier_enabled); while it is off every account has its free limits and the grant and extend
    # routes answer 503 (revoke, list and suspend-all always work). api_stack.py sets the environment variable
    # only when this is True. On in "dev" and, since 2026-11-25 (the owner's go), in "prod"; staging stays off.
    education_tier_enabled: bool = False

    # Stripe Tax on the Pro Checkout (docs/plan-pro-tier-stripe.md section 10). The app reads it as
    # STRIPE_AUTOMATIC_TAX_ENABLED (config.py stripe_automatic_tax_enabled); api_stack.py sets the variable only
    # when this is True. Off by default (so a new environment starts without it); on in "dev" since 2026-11-24
    # and in "prod" since 2026-12-17, both in Stripe's test mode (the sandbox: prod stays in it until Fibtec
    # goes live); staging stays off. Turning it on elsewhere is one line in that environment's override, and
    # tests/test_cdk_stripe_tax_flag.py is changed in the same commit.
    stripe_automatic_tax_enabled: bool = False

    # Who may start a Pro checkout (docs/plan-pro-tier-stripe.md section 11, api/billing_gate.py). The app reads it as
    # STRIPE_CHECKOUT_RESTRICTED (config.py stripe_checkout_restricted); api_stack.py sets the variable only when this
    # is True. True in "prod" while Stripe is in test mode there: the webhook has no live/test check, so without the
    # gate anyone could pay the public test card and become Pro. When Stripe goes live on prod, remove the prod line
    # and change tests/test_cdk_stripe_checkout_gate.py in the same commit.
    stripe_checkout_restricted: bool = False

    # SES EmailIdentity domain. Defaults to the bare domain (dev already
    # verified this one — see ses_stack.py). SES allows only one identity
    # per literal domain per account+region, so any other environment that
    # also runs SesStack needs a distinct value (prod override below) or its
    # deploy fails with "EmailIdentity ... already exists".
    ses_domain_name: str = "pyvar.com"

    # CloudFront alternate domain names (aliases) for EdgeStack's distribution.
    # Defaults to the bare domain + www — this is what dev's distribution
    # serves today (the live pyvar.com / www.pyvar.com traffic) and must not
    # change. CloudFront enforces alias uniqueness account-wide, not per
    # distribution, so no other environment's distribution can also claim
    # these same aliases until a deliberate domain cutover happens (tracked
    # separately — see prod override below, which claims none at all).
    edge_domain_names: list[str] = field(default_factory=lambda: ["pyvar.com", "www.pyvar.com"])

    # Public API base URL, used by lambda/public_data_publisher and
    # lambda/ses_suppression_handler to call the API the same way a browser
    # would (through CloudFront), not the ALB directly -- see either
    # handler's own module docstring for why. Was a hardcoded literal
    # (dev's domain, unconditionally) in both Lambdas until task #41: every
    # environment's own Lambda called DEV's API regardless of which
    # environment it was deployed in. Prod's calls failed outright (401) --
    # the JWT each Lambda signs is verified against whichever environment
    # actually receives the HTTP request, and dev's and prod's JWT secrets
    # are deliberately separate (confirmed via distinct Secrets Manager
    # ARNs: pyvar/dev/jwt-secret vs pyvar/prod/jwt-secret), so a prod-signed
    # token sent to dev's API is a guaranteed signature mismatch. Defaults
    # to dev's real Stage-B subdomain (not the raw *.cloudfront.net literal
    # this replaced) since that's more maintainable and confirmed live;
    # prod override below points at its own Stage-C domain instead.
    api_base_url: str = "https://dev.pyvar.com"

    # ── VPC ───────────────────────────────────────────────────────────────────
    vpc_max_azs: int = 2
    vpc_nat_gateways: int = 1  # 1 NAT GW saves ~£27/month vs 2 (no HA tradeoff for non-prod)

    # ── ECS Fargate (FastAPI) ─────────────────────────────────────────────────
    api_cpu: int = 512  # 0.5 vCPU — API is I/O-bound, not CPU-bound
    api_memory_mb: int = 1024
    api_min_tasks: int = 2  # 1 per AZ for HA
    api_max_tasks: int = 10
    api_image_tag: str = "latest"

    # ── EC2 Spot ASG (Celery workers) ─────────────────────────────────────────
    worker_instance_type: str = (
        "c5.xlarge"  # 4 vCPU, 8GB — compute-optimised, better Spot availability
    )
    worker_min_capacity: int = 0  # scale to zero when idle
    worker_max_capacity: int = 20
    worker_spot_max_price: str = "0.11"  # on-demand ~$0.17/hr — cap at ~65%, above c5.xlarge market
    worker_use_spot: bool = (
        True  # False = on-demand only (Option B: guaranteed capacity, higher cost)
    )
    worker_ami_id: str = "ami-053d838c9735b7a03"  # Hypothesis C — baked AMI (P6), version 1.0.251
    worker_use_baked_ami: bool = (
        False  # False = Hypothesis B (stock AL2023, runtime pip install).
        # True = Hypothesis C — dynamically looks up the latest pyvar-{env}-worker-*
        # AMI produced by the Image Builder pipeline. No AMI ID to maintain here.
    )
    ami_s3_logging: bool = False  # gate until pyvar-{env}-build-logs bucket exists (P7)

    # ── Aurora Serverless v2 ──────────────────────────────────────────────────
    aurora_min_acu: float = 0.5  # minimum — ~$45/month; 0 would need Aurora SV2 pause
    aurora_max_acu: float = 8.0  # scales to handle batch audit log writes
    # One serverless reader per cluster (the failover target, second AZ). A reader bills the
    # cluster's minimum capacity all month (about $0.14 per ACU-hour) whether or not anything
    # connects to it, and the application only uses the cluster (writer) endpoint. Default True:
    # a new environment keeps the reader, and only an environment that sets False loses it.
    aurora_reader_enabled: bool = True

    # ── ElastiCache Serverless ────────────────────────────────────────────────
    cache_max_ecpu_per_second: int = 5_000  # cap to prevent runaway costs
    # "redis" or "valkey". ElastiCache Serverless bills a minimum of data stored: 1 GB on Redis OSS, 100 MB
    # on Valkey. The caches here hold under 2 MB (docs/p9-aws-evidence-2026-11-13.md section 13), so the
    # minimum is the whole bill: about $102 a month on Redis against about $7 on Valkey. Default "redis":
    # an environment moves only when its override says so (dev first, prod after dev has run cleanly).
    cache_engine: str = "redis"
    # Major version sent with the engine; None leaves the property out. AWS supports rolling back ONLY
    # from Valkey 7.2 to Redis OSS 7.1, so the first move is to "7"; a later bump to 8 or 9 is a
    # separate change (and ends the rollback path).
    cache_major_engine_version: str | None = None

    # ── S3 ────────────────────────────────────────────────────────────────────
    result_retention_days: int = 90  # delete old Parquet results after 90 days

    # ── SQS ───────────────────────────────────────────────────────────────────
    queue_visibility_timeout_seconds: int = 60  # must exceed max simulation runtime
    # Deliveries before a message goes to the DLQ: the first plus ONE retry. With Celery's
    # task_reject_on_worker_lost (tasks/var_task.py) a job whose worker was lost is requeued on the same
    # SQS message, so this bounds the retries. Was 3 (two retries).
    queue_dlq_max_receive_count: int = 2

    # ── Scaling thresholds (SQS messages → desired workers) ──────────────────
    scale_steps: list = field(
        default_factory=lambda: [
            # (lower, upper, desired_workers)
            (0, 0, 0),
            (1, 5, 1),
            (6, 20, 3),
            (21, 50, 6),
            (51, None, 12),
        ]
    )

    # ── CI/CD Pipeline (pipeline_stack.py) ────────────────────────────────────
    # Gates the "ApproveProductionDeploy" ManualApprovalStep in the Prod stage
    # of the self-mutating pipeline. True (default) = every pipeline execution
    # pauses for a human to approve before it deploys/migrates prod, matching
    # the pipeline's behavior since it was first bootstrapped. Every prod
    # deploy so far this project has actually gone through direct, manually
    # verified `cdk deploy` instead -- the pipeline's own Prod stage has never
    # once completed, since every execution has either been rejected at this
    # gate or hit CodePipeline's 7-day manual-approval timeout and auto-failed
    # (see docs/ for the incident this surfaced). Left True here deliberately:
    # flipping to False removes the gate entirely, and because the pipeline is
    # self-mutating, that change takes effect on the SAME execution that
    # carries it -- CodePipeline restarts execution under the new (gate-less)
    # structure immediately, which would deploy every pyvar-prod-* stack
    # (including RunDbMigration-prod) unattended the moment this merges. Do
    # not flip this without deliberately watching that first gate-less run.
    require_prod_approval: bool = True

    # ARN of a CodeStar (Developer Tools) Connection to GitHub, region-scoped
    # to `region` above (eu-west-1). Empty by default: the pipeline's Source
    # action stays on the original OAuth-token `git_hub()` source (Secrets
    # Manager token, webhook-triggered) with zero behavior change. Filling
    # this in switches the Source action to `pipelines.CodePipelineSource.
    # connection(...)` AND enables a CfnPipeline-level Git push-filter
    # trigger (pipeline_stack.py) that skips starting a pipeline execution
    # at all for pushes touching only paths outside _IMAGE_RELEVANT_PATHS
    # (docs, scripts/claude/, tests/, etc.) -- distinct from and stronger
    # than the existing in-execution skip gates, which still start (and pay
    # for) a full execution even for a docs-only push. The trigger's
    # provider_type ("CodeStarSourceConnection") only applies to a
    # connection-based source, which is why both changes are gated on this
    # one field together.
    #
    # The connection itself can't be created via CDK/CLI -- it requires a
    # one-time manual authorization: AWS Console (Developer Tools /
    # CodePipeline Settings -> Connections, in THIS region) to create a
    # "Pending" connection, a hop to GitHub.com to install/authorize the
    # "AWS Connector for GitHub" GitHub App on the fibtecltd org, then back
    # in the Console the connection flips to "Available" and its ARN can be
    # pasted in here. Do this, then set this field, as a small dedicated
    # follow-up -- not required for this field/gate to merge safely.
    # 2026-08-27: the original connection above (0b05d0ea-...) had settled on
    # "Available" without ever actually having a live "AWS Connector for
    # GitHub" installation behind it on the fibtecltd org -- every pipeline
    # execution's Source action failed with "[GitHub] No Branch [master]
    # found for FullRepositoryName [fibtecltd/pyvar]", and the connection's
    # own trigger-retry relay kept starting (and failing) a fresh execution
    # roughly every 9 minutes. There is no update-in-place API for a
    # Connection's GitHub App binding (confirmed against the actual
    # codeconnections service model: Create/Delete/Get/List only, no
    # Update), so the fix was a brand-new connection, not a repair of the
    # old one. The App is now confirmed installed on the fibtecltd org
    # (repository_selection: "all") before this ARN was created.
    github_connection_arn: str = (
        "arn:aws:codeconnections:eu-west-1:347228921290:connection/6fe494f3-a953-4a9b-af81-0a5763cc4caa"
    )

    @classmethod
    def for_env(
        cls, env_name: str, account: str = "", api_image_tag: str | None = None
    ) -> "PyvarConfig":
        base = dict(env_name=env_name, account=account or "347228921290")
        if api_image_tag:
            # #119: pipeline_stack.py's Synth step resolves this to the
            # short git SHA it just built and pushed, so the ECS task
            # definition's image reference actually changes between
            # deploys instead of staying pinned to the base "latest"
            # default below (which never triggers a CloudFormation diff,
            # so ECS never redeploys — the bug this override exists to fix).
            base["api_image_tag"] = api_image_tag
        overrides = {
            "dev": dict(
                vpc_nat_gateways=1,
                api_min_tasks=1,
                api_max_tasks=3,
                worker_max_capacity=5,
                aurora_min_acu=0.5,
                aurora_max_acu=2.0,
                aurora_reader_enabled=False,  # dev has no failover need; saves about $52/month
                # Valkey 7.2 in place of Redis OSS 7.1 (about $95/month; owner decision 2026-11-17).
                # In place: same cache name, same endpoint; CloudFormation lists Engine as "No interruption".
                cache_engine="valkey",
                cache_major_engine_version="7",
                result_retention_days=14,
                worker_use_baked_ami=True,  # AMI pipeline live — use baked AMI (P6)
                # Portal assistant menus on in dev (see assistant_enabled above) and, since
                # 2026-11-13, in prod.
                assistant_enabled=True,
                # The typed assistant, in dev only (the owner's launch decision of 2026-11-26, docs/assistant-runbook.md
                # section 2): the live run in dev comes before anything in prod. It needs the secret
                # pyvar/dev/anthropic-api-key (without it every question is 503 `assistant_unavailable` and the
                # client-unavailable alarm fires) and the watchdog, which must be on wherever typed is. To turn
                # both off again, remove these two lines and deploy.
                assistant_typed_enabled=True,
                assistant_watchdog_enabled=True,
                # Education tier on in dev, to try a grant end to end (scripts/education_grant.py
                # grant --env dev). Prod is on too: see the "prod" override.
                education_tier_enabled=True,
                # Stripe Tax, tax IDs and the saved address on the Pro Checkout (docs/plan-pro-tier-stripe.md
                # section 10), in Stripe's test mode. Prod is on too (see the "prod" override); staging stays
                # off. To switch it off again, remove this line.
                stripe_automatic_tax_enabled=True,
                # Option B: set worker_use_spot=False for guaranteed on-demand capacity
                # Option C: override worker_instance_type e.g. "t3.xlarge" for different quota pool
                # Domain cutover Stage C: pyvar.com/www.pyvar.com move to prod
                # (see prod override below and docs/domain-cutover-stage-b-c-plan.md).
                # Stage B (above, historical) gave dev dev.pyvar.com as an
                # ADDITIONAL alias alongside the live pyvar.com/www.pyvar.com
                # specifically so dev could give those two up now without
                # losing its own stable domain. dev.pyvar.com is the only
                # alias dev keeps. This DOES replace the inline-created cert
                # (edge_domain_names[0] becomes the cert's primary domain_name,
                # "pyvar.com" -> "dev.pyvar.com" -- ACM certs are immutable
                # w.r.t. their domain list) -- but dev.pyvar.com's DNS
                # validation CNAME is already on file at Aruba from Stage B,
                # so this is expected to validate near-instantly with no new
                # manual DNS action, same as prod's out-of-band cert reusing
                # its own already-present validation records.
                edge_domain_names=["dev.pyvar.com"],
            ),
            "staging": dict(
                api_min_tasks=2,
                worker_max_capacity=10,
                # Same alias-collision reasoning as prod above: pyvar.com/
                # www.pyvar.com are already claimed account-wide by dev's live
                # CloudFront distribution, so no other environment can claim
                # them too. Without this override, deploying pyvar-staging-edge
                # would hit the exact same ACM cert / distribution collision
                # the prod override exists to avoid.
                edge_domain_names=[],
            ),
            "prod": dict(
                vpc_nat_gateways=2,  # 2 NAT GWs for full AZ independence
                # Stripe is in TEST mode on prod until Fibtec goes live: only accounts an operator allows may start
                # a checkout (api/billing_gate.py). Remove this line when Stripe goes live on prod.
                stripe_checkout_restricted=True,
                api_min_tasks=2,
                api_max_tasks=20,
                # Portal assistant menus (release 1: menus only). Decided by Filippo on
                # 2026-11-13 (docs/assistant-phase0-results.md 9.35). No model is called and
                # nothing is sent when a visitor clicks; the typed route stays off by its own
                # flag (assistant_typed_enabled, below). To turn it off again, set
                # this to False and deploy: the task definition then loses ASSISTANT_ENABLED.
                assistant_enabled=True,
                # The typed assistant in prod, to an allowlist of named accounts for about two weeks (the owner's launch
                # decisions of 2026-11-26, E1 and E7, and his go of 2026-11-28 after the dev run passed; docs/assistant-
                # runbook.md section 2, stage 2). The three flags go together: the route (it needs the secret
                # pyvar/prod/anthropic-api-key, else every question is 503 `assistant_unavailable` and the
                # client-unavailable alarm fires), the watchdog (it must be on wherever typed is) and the allowlist (so
                # that nobody is let in until an operator adds an account with scripts/ops/assistant-allow.sh; the allowlist is gone since
                # stage 3, see below). To
                # close the route at once without a deploy: scripts/assistant_ctl.py kill on, or the allowlist's
                # `clear`. To turn it off by deploy, remove these three lines.
                assistant_typed_enabled=True,
                assistant_watchdog_enabled=True,
                # Stage 4, first half (docs/assistant-runbook.md section 2; the owner's decision of 2026-12-30): every
                # signed-in free and Pro account may ask within its daily quota, and so may an anonymous visitor, 3
                # questions an hour per address and only while anonymous use is under its own share of the day's cap
                # (the app's assistant_anon_budget_share). Enterprise stays out with a quota of 0 (its answers are not
                # audited yet). To close the route at once without a deploy: scripts/assistant_ctl.py kill on. To go
                # back to stage 3, set the anonymous quota to 0.
                assistant_quota_anon_per_hour=3,
                assistant_quota_enterprise_daily=0,
                # Education tier on in prod (the owner's go, 2026-11-25): grants are made by hand with
                # scripts/education_grant.py (docs/plan-education-tier.md). To close it again, remove this
                # line and deploy (the task definition then loses EDUCATION_TIER_ENABLED), then run
                # `scripts/education_grant.py suspend-all --env prod --yes-prod --yes-all` to end the grants
                # already given.
                education_tier_enabled=True,
                # Stripe Tax, tax IDs and the saved address on the Pro Checkout, still in Stripe's test mode
                # (the owner's decision, 2026-12-17: it was on in dev, so prod follows while Stripe stays in
                # the sandbox; docs/plan-pro-tier-stripe.md section 10). The checkout gate below still lets
                # only allowed accounts start one. To switch it off again, remove this line and deploy.
                stripe_automatic_tax_enabled=True,
                # One worker always on (the owner's decision, 2026-12-06), so that a job
                # after an idle spell does not wait for a Spot instance to start. History:
                # PR #227/#228 set this to 1 as a launch-window mitigation for the Day -3
                # smoke test's 401.5s cold start, and it was reverted on 2026-08-15 once
                # compute_stack.py's ScaleFromZero policy (a custom pyvar/job-submitted-{env}
                # metric published by api/routes/var.py) brought a job from submission to
                # success in 145s with the ASG at 0. 145s is still what the first user after
                # an idle spell waits (measured p50 171s on 2026-12-05, docs/stress/README.md),
                # which is the reason for the floor now, not an SQS metrics gap. Cost: one
                # c5.xlarge (Spot, capped at worker_spot_max_price) all day, about US$65 to 75
                # a month. Rollback: remove this line and deploy; the ScaleFromZero policy is
                # still in place and takes over from 0 as before. Pinned by
                # tests/test_cdk_worker_floor.py.
                worker_min_capacity=1,
                worker_max_capacity=20,
                # 2026-11-16: 1.0 -> 0.5. Over 14 days both prod instances averaged 1.01 and 1.02 ACU, so the
                # floor is what is billed (about $51 a month per instance at 0.5). Dev has run at 0.5
                # throughout. Measured before and after: see
                # docs/plan-aurora-floor-measurement.md. Rollback: set this back to 1.0 and deploy.
                aurora_min_acu=0.5,
                aurora_max_acu=16.0,
                # Valkey 7.2 in place of Redis OSS 7.1 (about $95/month; owner go 2026-11-18). Same in-place
                # update that dev took on 2026-11-17: same cache name and endpoint, CloudFormation lists
                # Engine as "No interruption". The prod cache held 0.076 MB at the last measurement
                # (docs/p9-aws-evidence-2026-11-13.md section 13), far below Valkey's 100 MB minimum. AWS
                # supports rolling back ONLY from 7.2 to Redis OSS 7.1, so do not bump the major version
                # and do not switch back and forth.
                cache_engine="valkey",
                cache_major_engine_version="7",
                result_retention_days=365,  # compliance retention
                ses_domain_name="mail.pyvar.com",  # bare domain already owned by dev's SES identity
                # Domain cutover Stage C (live cutover): pyvar.com/www.pyvar.com
                # move here from dev now that dev has its own dev.pyvar.com
                # (Stage B, above). Bare-apex alias kept for parity with dev's
                # historical setup, per explicit confirmation — costs nothing
                # extra and the cert already covers it; Aruba's own forwarding
                # proxy handles the real apex redirect independently of
                # CloudFront either way (see docs/domain-cutover-stage-b-c-plan.md).
                edge_domain_names=["pyvar.com", "www.pyvar.com"],
                # task #41 -- see api_base_url's own comment above for the
                # full story. www.pyvar.com specifically (not bare
                # pyvar.com): that's the domain CloudFront/prod's
                # distribution actually serves directly; the bare apex
                # redirects through Aruba's own forwarding proxy first
                # (docs/domain-cutover-stage-b-c-plan.md), an unnecessary
                # extra hop for a server-to-server Lambda call.
                api_base_url="https://www.pyvar.com",
                # Pre-validated out-of-band cert (docs/domain-cutover-stage-b-c-plan.md,
                # "Cert strategy — resolved"), imported by ARN instead of created
                # inline (edge_stack.py's cfg.certificate_arn branch, PR #237) --
                # decouples DNS validation timing from this live cutover window
                # entirely, since it was already ISSUED well ahead of time.
                certificate_arn="arn:aws:acm:us-east-1:347228921290:certificate/a18950da-05cc-49fa-81d9-78828e512f3e",
                worker_use_baked_ami=True,  # CLAUDE.md §11: "in production, pre-bake AMI"
                # PRECONDITION — the bake-and-wait trigger itself IS automated now:
                # pipeline_stack.py's shared Synth ShellStep (_ami_bake_commands) hashes
                # ami_stack.py, and on a change triggers+waits on an Image Builder bake
                # before `cdk synth` runs (see CLAUDE.md §11 and
                # docs/p9-scenario-volume-cost-audit.md for the full design). The one
                # thing that automation cannot do is create its own target: the
                # pyvar-prod-worker-pipeline resource (AmiStack / `pyvar-prod-ami`) must
                # be bootstrapped once, out of band, before the trigger has anything to
                # call — otherwise ec2.MachineImage.lookup(...) still fails at synth
                # time. One-time bootstrap, not done on every deploy:
                #   cdk deploy pyvar-prod-ami --context env=prod --context account=ACCOUNT
                # See docs/p9-prod-ami-bootstrap-handoff.md for the full verification
                # checklist (requires real prod AWS credentials this repo's CI doesn't have).
            ),
        }
        return cls(**{**base, **overrides.get(env_name, {})})
