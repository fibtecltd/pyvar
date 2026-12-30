# Plan: pin the AWS CDK (decided 2026-12-21, applied in this repo 2026-12-30)

The owner decided on **one shared set of CDK versions for every Fibtec repo that uses CDK** (and the
claude-docker image), bumped together, each repo changed in its own dedicated PR. Here the owner folded it into #528 with two other changes
(2026-12-30). This is the record for this repo.

## The pinned set

| Part | Version | Where |
|---|---|---|
| `aws-cdk-lib` | 2.280.0 | `requirements.txt` and `pyvar-cdk/requirements.txt` |
| `aws-cdk.cloud-assembly-schema` | 56.3.0 | the same two files |
| CDK CLI (`aws-cdk` on npm) | 2.1152.0 | `_CDK_CLI_VERSION` in `pyvar-cdk/stacks/pipeline_stack.py` (Synth step and self-mutation step), `.github/workflows/ci.yml`, `README.md` |

`tests/test_cdk_version_pins.py` fails if one of these stops being exact or differs from the others.

- **Why not the candidate pair of 2026-12-21 (2.279.0 and 2.1151.0).** 2.280.0 came out on 2026-12-28, and the pipeline
  run of #527 (merged 2026-12-29, live in prod) installed the newest library. That it was 2.280.0 is inferred from the
  dates, not read from the build log. Pinning 2.279.0 would then have been a downgrade: between the two, CDK's own helper
  Lambdas move from Node.js 24 to 26.
- **Why the schema is pinned too.** `aws-cdk-lib` accepts a range of it, and a newer schema raises the oldest CLI that may
  read the output: 56.3.0 asks for 2.1152.0, and 56.4.0 (2026-12-29) for 2.1153.0. With the CLI fixed and the schema free,
  the pin could break by itself.
- **Not pinned:** `cdk-assets` in the pipeline's asset steps (CDK Pipelines installs the latest, which is meant to read
  older output), and `constructs` (`>=10.0.0`; the library itself holds it below 11).

**To bump:** change the three versions together, in one PR, with the CLI at least the `minimumCliVersion` that `cdk synth`
writes in `cdk.out/manifest.json`. The self-mutation step takes a new CLI one run late.

## What CI's synth check was hiding

The job piped `cdk synth` into `tail`, so its exit code was lost. It passed on all three PRs whose log was read (#526,
#527, #528) although the synth had failed: for want of AWS credentials for the lookups, and on 2026-12-29 (#527, #528) also because the CLI it
installed was too old for the library. Now nothing is piped, and `.github/cdk-ci-context.json` answers the three lookups
(availability zones, the two worker AMIs) for the dummy account 123456789012. With both in place the synth passes on
master, and on those three PRs too: their `pyvar-cdk/` is the same, so nothing else was hidden. A new lookup needs a new line in that file;
without it the check fails, which is intended.

## Why

- A CDK that has moved since the last deploy also updates CDK's own helper resources (custom-resource Lambdas, the
  AWS CLI layer, `CDKMetadata`), so a diff can carry changes that are not the change (seen in another Fibtec repo on
  2026-12-20, when the container's CLI went from 2.1145.0 to 2.1151.0 with `aws-cdk-lib` 2.279.0).
- CI's `cdk-synth` job and the pipeline's Synth step can run different versions, so green CI does not say what the
  pipeline will deploy.
- A CLI older than the library it runs refuses with a compatibility error; the CLI must be at least as new as every
  library it synthesizes.
- `>=2.130.0` has a floor but no ceiling, so a future major version would be installed on the next run.

## The other places

The claude-docker image and the other repos are not changed by this PR; their CLI must never be older than a repo's
library asks for, so the image goes first when they are pinned.

## What merging a pin costs

- **The pinning PR is not pipeline-safe.** It changes `requirements.txt`, `pyvar-cdk/` and a test outside the
  excluded directories, so merging it starts a real run (Test, Build, dev deploy) that installs the pinned set.
  `requirements.txt` is also part of the API image, so the image is rebuilt and the API and the workers roll.
  Before merging: read the PR's `cdk-synth` output, say plainly that the merge runs the pipeline, and treat the dev
  deploy as the first proof; approve prod only after the dev run shows no change beyond CDK's helper resources.
