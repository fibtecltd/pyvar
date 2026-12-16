"""The API service's health checks must not judge a task before it can answer (run st-20261210a, drill D2).

A forced redeploy took 740 s because one of the two new tasks failed its health checks and was replaced; the new
tasks logged "startup complete" 116 to 135 s after the scheduler started them, against a 60 s load balancer grace
period and a 30 s container start period. These tests READ the stack source (CLAUDE.md, testing rule 5: no test
imports aws-cdk-lib); CI's CDK synth does the synthesis.
"""

import re
from pathlib import Path

import pytest

_STACK = Path(__file__).resolve().parent.parent / "pyvar-cdk" / "stacks" / "api_stack.py"
MEASURED_STARTUP_SECONDS = 135


@pytest.fixture(scope="module")
def source() -> str:
    if not _STACK.exists():
        pytest.skip(f"source file not found (cannot audit): {_STACK}")
    return _STACK.read_text(encoding="utf-8")


def _seconds(source: str, name: str) -> int:
    match = re.search(rf"{name}=Duration\.seconds\((\d+)\)", source)
    assert match, f"{name} not found in api_stack.py"
    return int(match.group(1))


def test_the_load_balancer_grace_period_covers_the_measured_startup(source: str) -> None:
    assert _seconds(source, "health_check_grace_period") >= MEASURED_STARTUP_SECONDS + 30


def test_the_container_start_period_covers_the_measured_startup(source: str) -> None:
    # ECS allows at most 300 s
    start_period = _seconds(source, "start_period")
    assert MEASURED_STARTUP_SECONDS + 10 <= start_period <= 300


def test_the_deployment_circuit_breaker_still_rolls_back(source: str) -> None:
    assert re.search(r"DeploymentCircuitBreaker\(\s*rollback=True", source)
