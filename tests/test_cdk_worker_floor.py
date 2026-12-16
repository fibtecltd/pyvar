"""tests/test_cdk_worker_floor.py — prod keeps one worker running; dev and staging still scale to zero.

Reasoning:
- A job submitted after an idle spell waited for a Spot instance to start (p50 171 s, measured 2026-12-05).
  The owner decided on 2026-12-06 that prod keeps one worker always on, so that the first user after an idle
  spell is not that wait. pyvar-cdk/config.py sets `worker_min_capacity=1` in prod's overrides only; dev and
  staging keep the base class's 0, because they carry no users and the floor would be a cost with no reader.
- The ASG's desired capacity follows the floor (compute_stack.py), because CloudFormation refuses a
  desired capacity below the minimum, and the zero-to-one policy stays in place: it is the way back (remove
  the line and deploy) and the safety net if the one worker is ever lost.
- Same approach as tests/test_cdk_aurora_floor.py: the CDK code is read, not run, so aws-cdk-lib is not
  needed in the application test environment.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

_CDK = Path(__file__).resolve().parents[1] / "pyvar-cdk"


def _cdk_config() -> ModuleType:
    path = _CDK / "config.py"
    if not path.exists():
        pytest.skip(f"source file not found (cannot audit): {path}")
    name = "pyvar_cdk_config_for_worker_floor_test"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(name, None)
    return module


def _source(stack: str) -> str:
    path = _CDK / "stacks" / stack
    if not path.exists():
        pytest.skip(f"source file not found (cannot audit): {path}")
    return path.read_text(encoding="utf-8")


def test_prod_keeps_one_worker_and_the_other_environments_scale_to_zero() -> None:
    config = _cdk_config()
    floors = {
        env: config.PyvarConfig.for_env(env).worker_min_capacity
        for env in ("dev", "staging", "prod")
    }
    assert floors == {"dev": 0, "staging": 0, "prod": 1}


def test_the_floor_is_below_every_environments_ceiling_so_synth_accepts_it() -> None:
    config = _cdk_config()
    for env in ("dev", "staging", "prod"):
        cfg = config.PyvarConfig.for_env(env)
        assert cfg.worker_min_capacity <= cfg.worker_max_capacity, env
    assert config.PyvarConfig.for_env("prod").worker_max_capacity == 20


def test_the_asg_starts_at_its_own_floor_and_the_zero_to_one_policy_remains() -> None:
    source = _source("compute_stack.py")
    assert "desired_capacity=cfg.worker_min_capacity" in source
    assert "min_capacity=cfg.worker_min_capacity" in source
    assert '"ScaleFromZero"' in source
    assert "job-submitted-{cfg.env_name}" in source
