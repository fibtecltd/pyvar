# Plan: pin the AWS CDK (decided 2026-12-21, not applied)

The owner decided on **one shared pair of CDK versions for every Fibtec repo that uses CDK** (pyvar, etlgen,
tengrade and the claude-docker image), bumped together, each repo changed in its own dedicated PR. **Nothing in
this repo is pinned yet.** This note records the decision and what the pinning PR will change; it is under `docs/`
on purpose (see "Why this is a note first").

## What is unpinned today

| Where | Today |
|---|---|
| `requirements.txt` (line 59) | `aws-cdk-lib>=2.130.0` |
| `pyvar-cdk/requirements.txt` (line 1) | `aws-cdk-lib>=2.130.0` (the same line, in a second file) |
| `.github/workflows/ci.yml`, job `cdk-synth`, step "Install CDK" | `npm install -g aws-cdk` (whatever is latest) |
| `pyvar-cdk/stacks/pipeline_stack.py`, the Synth step (`npm install -g aws-cdk@2`) | the major version only |
| the pipeline's own steps (self-mutation, asset publishing) | no `cli_version` is set on the pipeline, so CDK Pipelines' default applies |

The deploy path is CodePipeline: a push to `master` that is not docs-only runs Test, Build and the **dev deploy**,
and prod waits for a manual approval. So today a merge deploys dev with whichever CDK version is newest that day,
and no one reads a `cdk diff` first. That is the difference from etlgen and tengrade, whose deploys are run by hand
behind a diff gate.

## Why

- A CDK that has moved since the last deploy also updates CDK's own helper resources (custom-resource Lambdas, the
  AWS CLI layer, `CDKMetadata`), so a diff can carry changes that are not the change (seen in etlgen on
  2026-12-20, when the container's CLI went from 2.1145.0 to 2.1151.0 with `aws-cdk-lib` 2.279.0).
- CI's `cdk-synth` job and the pipeline's Synth step can run different versions, so green CI does not say what the
  pipeline will deploy.
- A CLI older than the library it runs refuses with a compatibility error; the CLI must be at least as new as every
  library it synthesizes.
- `>=2.130.0` has a floor but no ceiling, so a future major version would be installed on the next run.

## What the pinning PR will change

1. `requirements.txt` and `pyvar-cdk/requirements.txt`: the library line to `==<version>`, **both files together**.
2. `.github/workflows/ci.yml` (`cdk-synth`): `npm install -g aws-cdk@<version>`.
3. `pyvar-cdk/stacks/pipeline_stack.py`: the Synth step's `npm install -g aws-cdk@<version>` (not `@2`), and
   `cli_version` set on the pipeline, so its own steps use the same CLI.
4. A test that reads the requirements text (no test imports `aws-cdk-lib`: CLAUDE.md, testing rule 5) and fails if
   either library line stops being `==`, or if the two differ.
5. This note, updated to say the pair and the date it was applied.

**Candidate pair, not verified for this repo:** library 2.279.0, CLI 2.1151.0 (the shared container's on
2026-12-20). The PR's `cdk-synth` job is what shows whether `pyvar-cdk` synthesizes at it.

**Order:** the claude-docker image first, so its CLI is never older than a repo's library; then each repo. A later
bump changes the pair in all of them.

## Why this is a note first, and what the pinning PR costs

- This file is under `docs/`, one of the eight directories `_TRIGGER_EXCLUDED_PATHS` leaves out of the push trigger
  (CLAUDE.md, section 8.1), so merging it starts **no** CodePipeline run.
- **The pinning PR is not pipeline-safe.** It changes `requirements.txt`, `pyvar-cdk/` and a test outside the
  excluded directories, so merging it starts a real run (Test, Build, dev deploy) that installs the pinned pair.
  Before merging: read the PR's `cdk-synth` output, say plainly that the merge runs the pipeline, and treat the dev
  deploy as the first proof; approve prod only after the dev run shows no change beyond CDK's helper resources.
