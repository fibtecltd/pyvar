"""tests/test_cdk_version_pins.py — one exact set of CDK versions, the same everywhere it is installed.

Reasoning:
- With `>=` and an unpinned CLI, every merge deployed dev with whichever CDK was newest that day, and CI could synthesize
  with another version than the pipeline (docs/plan-cdk-pinning.md). So the library, its cloud-assembly schema and the CLI
  are exact, and the places that install them must agree.
- `aws-cdk.cloud-assembly-schema` is pinned as well because aws-cdk-lib accepts a range of it, and a newer schema raises the
  oldest CLI allowed to read the output: 56.3.0 needs 2.1152.0, 56.4.0 (a week later) needs 2.1153.0.
- CI's synth check once piped `cdk synth` into `tail`, so its exit code was lost and a failed synth passed (seen on
  2026-12-29). The check must not pipe it.
- Files are READ; no test imports aws-cdk-lib (tests/test_no_cdk_import_in_tests.py).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = ("requirements.txt", "pyvar-cdk/requirements.txt")
PINNED = ("aws-cdk-lib", "aws-cdk.cloud-assembly-schema")
EXACT = r"\d+\.\d+\.\d+"


def read(relative: str) -> str:
    """The text of a repository file; skips where the file is not shipped (the API image has no .github)."""
    path = ROOT / relative
    if not path.exists():
        pytest.skip(f"file not found (cannot audit): {path}")
    return path.read_text(encoding="utf-8")


def requirement(relative: str, package: str) -> str:
    """The version part of the one line of a requirements file that names `package`."""
    lines = re.findall(rf"^{re.escape(package)}(?![\w.-])(.*)$", read(relative), re.MULTILINE)
    assert len(lines) == 1, f"{relative}: expected one line for {package}, found {lines}"
    return str(lines[0]).strip()


def pipeline_cli_version() -> str:
    source = read("pyvar-cdk/stacks/pipeline_stack.py")
    found = re.findall(rf'^_CDK_CLI_VERSION = "({EXACT})"$', source, re.MULTILINE)
    assert len(found) == 1, "pipeline_stack.py must set _CDK_CLI_VERSION to one exact version"
    return str(found[0])


def synth_job() -> str:
    """The cdk-synth job of the CI workflow."""
    match = re.search(
        r"^  cdk-synth:\n(.*?)(?=^  \S)", read(".github/workflows/ci.yml"), re.M | re.S
    )
    assert match, "ci.yml has no cdk-synth job"
    return match.group(1)


@pytest.mark.parametrize("package", PINNED)
def test_both_requirements_files_pin_the_same_exact_version(package: str) -> None:
    versions = {relative: requirement(relative, package) for relative in REQUIREMENTS}
    for relative, version in versions.items():
        assert re.fullmatch(
            rf"=={EXACT}", version
        ), f"{relative}: {package} is not exact: {version}"
    assert len(set(versions.values())) == 1, f"{package} differs between the two files: {versions}"


def test_the_pipeline_uses_the_exact_cli_in_both_of_its_steps() -> None:
    pipeline_cli_version()
    source = read("pyvar-cdk/stacks/pipeline_stack.py")
    installs = re.findall(r'"npm install -g aws-cdk[^"]*"', source)
    assert installs == ['"npm install -g aws-cdk@{_CDK_CLI_VERSION}"']
    assert re.search(r"^\s+cli_version=_CDK_CLI_VERSION,$", source, re.MULTILINE)


@pytest.mark.parametrize("relative", [".github/workflows/ci.yml", "README.md"])
def test_ci_and_the_readme_install_the_pipelines_cli(relative: str) -> None:
    installs = re.findall(r"npm install -g aws-cdk(\S*)", read(relative))
    assert installs == [f"@{pipeline_cli_version()}"]


def test_a_failed_synth_fails_the_ci_check() -> None:
    commands = [line for line in synth_job().splitlines() if not line.strip().startswith("#")]
    text = "\n".join(commands)
    assert "cdk synth" in text
    assert (
        "|" not in text.split("cdk synth", 1)[1]
    ), "a pipe or `|| true` after cdk synth hides its exit code"
    assert "continue-on-error" not in text


def test_the_ci_lookup_answers_are_for_the_dummy_account_only() -> None:
    context = json.loads(read(".github/cdk-ci-context.json"))
    assert context
    assert all(":account=123456789012:" in key for key in context)
