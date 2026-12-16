"""
stacks/worker_code.py — which commit a worker instance runs.

Reasoning:
- A worker gets its code at boot by cloning the repository into /opt/pyvar
  (compute_stack.py). The clone names no ref, so every instance ran whatever the
  default branch held at that moment: a merge reached new workers with no pipeline
  run and no Prod approval, the API (pinned to the image tag) and the workers could
  run different code for as long as the instances lived, and a baked AMI's
  dependencies could be older than the code it was handed.
- The deployed image tag is the short commit the pipeline built and pushed
  (pipeline_stack.py sets SHORT_SHA and passes it as --context api_image_tag, which
  PyvarConfig.for_env puts on both the Dev and the Prod config). Checking that same
  commit out after the clone makes a worker run exactly what the API in its own
  stage runs, and a release the owner has not approved for Prod cannot reach Prod
  workers.
- Outside the pipeline the tag keeps its default "latest" (a local synth, CI's synth
  check, a hand deploy). That is not a commit, so no checkout is emitted and the
  clone behaves as before. Anything else that is not 7 to 40 lowercase hex digits is
  treated the same way, so a context value can never put text into the boot script.
- When a checkout IS emitted it is not allowed to fail quietly: the boot script runs
  under `set -euo pipefail`, so a commit that cannot be found stops the boot before
  the Celery service starts, and a worker never runs code other than the one it was
  told to. The instance then has no running Celery process; the cloud-init output
  names the commit.
- This module imports nothing from aws-cdk-lib so a test can load it directly
  (CLAUDE.md, testing rule 5).
"""

from __future__ import annotations

import re

# git accepts any unambiguous prefix; the pipeline's tag is the first 7 characters.
_COMMIT_TAG = re.compile(r"[0-9a-f]{7,40}")

# Where the boot script puts the clone. compute_stack.py's systemd unit and
# fetch-config.sh paths read the same location.
WORKER_CHECKOUT_DIR = "/opt/pyvar"


def is_commit_tag(image_tag: str | None) -> bool:
    """True when the image tag names a git commit (7 to 40 lowercase hex digits)."""
    return bool(image_tag) and _COMMIT_TAG.fullmatch(image_tag or "") is not None


def worker_checkout_commands(image_tag: str | None) -> list[str]:
    """Boot-script lines that put the clone at the deployed commit.

    Returns an empty list when the tag is not a commit (the default "latest"), which
    leaves the clone on the default branch exactly as before.
    """
    if not is_commit_tag(image_tag):
        return []
    return [
        f'echo "pyvar worker: using commit {image_tag}"',
        f"git -C {WORKER_CHECKOUT_DIR} checkout --quiet --detach {image_tag}",
    ]
