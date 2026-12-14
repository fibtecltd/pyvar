"""tests/test_cdk_worker_pin.py — a worker runs the commit its stage deployed, not the default branch.

Reasoning:
- Workers clone the repository at boot (compute_stack.py). The clone named no ref, so a new instance ran
  whatever master held at that moment: a merge reached workers without a pipeline run or the Prod approval,
  and the API (pinned to the image tag) and the workers could run different code for as long as they lived.
  The dev-versus-prod read of 2026-12-13 found it. The fix checks out the deployed image tag, which is the
  short commit the pipeline built, right after the clone (stacks/worker_code.py).
- Outside the pipeline the tag is the default "latest" and nothing is checked out (a local synth, CI's synth
  check, a hand deploy keep the old behaviour); a value that is not a commit never reaches the boot script.
- A checkout that fails is not swallowed: the boot script runs under `set -euo pipefail`.
- Same approach as tests/test_cdk_worker_floor.py: the CDK code is read, not run, because no test imports
  aws-cdk-lib (CLAUDE.md, testing rule 5). stacks/worker_code.py imports nothing from it, so it is loaded
  directly.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path
from types import ModuleType

import pytest

_CDK = Path(__file__).resolve().parents[1] / "pyvar-cdk"
_STACKS = _CDK / "stacks"

_SHA = "1f3ac87"
_CLONE_LINE = (
    '"git clone https://x-access-token:${GH_TOKEN}@github.com/fibtecltd/pyvar.git /opt/pyvar",'
)
_CHECKOUT_SPLAT = "*worker_checkout_commands(cfg.api_image_tag),"


def _read(path: Path) -> str:
    if not path.exists():
        pytest.skip(f"source file not found (cannot audit): {path}")
    return path.read_text(encoding="utf-8")


def _load(name: str, path: Path) -> ModuleType:
    if not path.exists():
        pytest.skip(f"source file not found (cannot audit): {path}")
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(name, None)
    return module


def _worker_code() -> ModuleType:
    return _load("pyvar_cdk_worker_code_test", _STACKS / "worker_code.py")


def _cdk_config() -> ModuleType:
    return _load("pyvar_cdk_config_for_worker_pin_test", _CDK / "config.py")


# ── The helper ───────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "tag", [_SHA, "abcdef0", "0" * 40, "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678"]
)
def test_a_commit_tag_is_checked_out_detached(tag: str):
    lines = _worker_code().worker_checkout_commands(tag)
    assert lines[-1] == f"git -C /opt/pyvar checkout --quiet --detach {tag}"
    assert len(lines) == 2 and tag in lines[0], "the boot log must name the commit"


@pytest.mark.parametrize(
    "tag",
    [
        None,
        "",
        "latest",  # PyvarConfig's default, used by every run outside the pipeline
        "abc12",  # too short to be unambiguous
        "1f3ac87" + "0" * 34,  # longer than a full SHA
        "1F3AC87",  # the pipeline's tags are lowercase
        "v2.0.1",
        "1f3ac87; reboot",  # nothing but hex may reach a shell line
        "1f3ac87\nreboot",
        "$(id)",
    ],
)
def test_anything_else_leaves_the_clone_alone(tag):
    assert _worker_code().worker_checkout_commands(tag) == []


def test_the_checkout_lines_carry_no_secret():
    joined = " ".join(_worker_code().worker_checkout_commands(_SHA))
    assert "GH_TOKEN" not in joined and "x-access-token" not in joined


# ── The stack ────────────────────────────────────────────────────────────────────────────────


def test_every_clone_in_the_worker_boot_script_is_followed_by_the_checkout():
    """Both boot paths (baked AMI and stock AL2023) clone; both must pin."""
    lines = [ln.strip() for ln in _read(_STACKS / "compute_stack.py").splitlines()]
    clones = [i for i, ln in enumerate(lines) if ln == _CLONE_LINE]
    assert len(clones) == 2, "expected one clone in each of the two boot paths"
    for i in clones:
        assert lines[i + 1] == _CHECKOUT_SPLAT, "the line after a clone must be the pin"


def test_no_other_clone_exists_in_the_stack():
    source = _read(_STACKS / "compute_stack.py")
    # comments name the clone too; only a command string (opening quote) is a clone that runs
    assert len(re.findall(r'"git clone ', source)) == 2


def test_the_pin_comes_before_anything_reads_the_checkout():
    """fetch-config.sh and the pip installs read /opt/pyvar, so they must see the pinned tree."""
    lines = [ln.strip() for ln in _read(_STACKS / "compute_stack.py").splitlines()]
    for i, ln in enumerate(lines):
        if ln == _CLONE_LINE:
            assert lines[i + 1] == _CHECKOUT_SPLAT
            later = " ".join(lines[i + 2 : i + 12])
            assert "fetch-config.sh" in later, (
                "the boot path no longer reads the tree after the pin"
            )


def test_the_boot_script_still_fails_on_a_command_error():
    """A checkout that cannot find the commit must stop the boot, not be ignored."""
    source = _read(_STACKS / "compute_stack.py")
    assert source.count('"set -euo pipefail",') >= 2
    assert "checkout" not in source.replace("worker_checkout_commands", ""), (
        "the checkout must come from worker_code.py, with no `|| true` of its own here"
    )


def test_the_helper_is_imported_from_the_cdk_free_module():
    source = _read(_STACKS / "compute_stack.py")
    assert "from stacks.worker_code import worker_checkout_commands" in source


def test_worker_code_module_imports_no_cdk():
    source = _read(_STACKS / "worker_code.py")
    assert not re.search(r"^\s*(import|from)\s+(aws_cdk|constructs)", source, re.MULTILINE)


# ── Where the tag comes from ─────────────────────────────────────────────────────────────────


def test_the_pipeline_gives_both_stages_the_tag_it_built():
    source = _read(_STACKS / "pipeline_stack.py")
    for env in ("dev", "prod"):
        pattern = rf'PyvarConfig\.for_env\(\s*"{env}",\s*account=cfg\.account,\s*'
        pattern += r'api_image_tag=self\.node\.try_get_context\("api_image_tag"\),'
        assert re.search(pattern, source), f"{env}'s config no longer receives api_image_tag"
    assert "--context api_image_tag=$SHORT_SHA" in source


def test_the_tag_reaches_the_config_and_defaults_to_latest():
    config = _cdk_config().PyvarConfig
    assert config.for_env("prod", account="1", api_image_tag=_SHA).api_image_tag == _SHA
    assert config.for_env("dev", account="1", api_image_tag=_SHA).api_image_tag == _SHA
    assert config.for_env("prod", account="1").api_image_tag == "latest"
