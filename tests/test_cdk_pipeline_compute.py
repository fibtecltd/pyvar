"""tests/test_cdk_pipeline_compute.py — the pipeline's Synth project is MEDIUM, every other step stays SMALL.

Reasoning:
- The Synth step runs the whole test suite in one pytest process with `--cov=.`. Measured on 2026-11-30 it peaks at about
  2.3 GB; on a SMALL CodeBuild project (3 GB) a single test that loaded aws-cdk-lib added 450 MB and the build was killed
  with exit status 137 (the merge of #472). The lasting fix is MEDIUM (7 GB, 4 vCPU) for that one project, set in
  `synth_code_build_defaults` so the migration, smoke-test and other steps (which use a fraction of 3 GB) keep the cheaper
  SMALL of `code_build_defaults`. The two are merged by CDK Pipelines: the image and privileged mode (needed for the docker
  build) come from the shared defaults, which is what the synthesized template of 2026-12-01 showed (only ComputeType and the
  project's config hash changed).
- The CDK source is READ (`ast`, regular expressions); no test imports aws-cdk-lib (tests/test_no_cdk_import_in_tests.py).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[1] / "pyvar-cdk" / "stacks" / "pipeline_stack.py"


def pipeline_source() -> str:
    if not SOURCE.exists():
        pytest.skip(f"source file not found (cannot audit): {SOURCE}")
    return SOURCE.read_text(encoding="utf-8")


def call_text(source: str, start_marker: str) -> str:
    """The text of the call that begins at `start_marker` (a name followed by an opening bracket), to its matching bracket."""
    start = source.index(start_marker)
    opening = source.index("(", start)
    depth = 0
    for index in range(opening, len(source)):
        depth += {"(": 1, ")": -1}.get(source[index], 0)
        if depth == 0:
            return source[start : index + 1]
    raise AssertionError("unbalanced call")


def test_the_synth_project_is_medium() -> None:
    synth = call_text(pipeline_source(), "synth_code_build_defaults=pipelines.CodeBuildOptions(")
    assert "compute_type=cb.ComputeType.MEDIUM" in synth
    assert "ComputeType.SMALL" not in synth


def test_every_other_step_keeps_the_shared_small_default() -> None:
    shared = call_text(pipeline_source(), "code_build_defaults=pipelines.CodeBuildOptions(")
    assert "compute_type=cb.ComputeType.SMALL" in shared
    # the docker build needs privileged mode and the image: both stay in the shared defaults, which the Synth project inherits
    assert "privileged=True" in shared and "build_image=cb.LinuxBuildImage.STANDARD_7_0" in shared


def test_the_synth_defaults_do_not_restate_the_image_or_privileged_mode() -> None:
    # restating them would fork the Synth project's environment from the shared one without anyone noticing
    synth = call_text(pipeline_source(), "synth_code_build_defaults=pipelines.CodeBuildOptions(")
    assert not re.search(r"build_image=|privileged=", synth)


def test_the_synth_step_still_runs_the_whole_suite_with_the_coverage_gate() -> None:
    # the memory that MEDIUM is sized for: if this command changes, re-measure (the suite peaked at about 2.3 GB)
    assert "pytest -v --cov=. --cov-report=term-missing --cov-fail-under=80" in pipeline_source()
