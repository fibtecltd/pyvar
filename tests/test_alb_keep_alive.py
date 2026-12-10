"""tests/test_alb_keep_alive.py: the API's keep-alive timeout stays longer than the load balancer's idle timeout.

Reasoning: an ALB reuses its connection to a target and closes it only after its idle timeout (60 s by default). If
the target closes an idle connection sooner, a request the ALB sends at that moment finds it closed and is answered
with an ELB-generated 502 that no task logged. The API ran uvicorn's default of 5 s behind the default 60 s, and the
stress runs st-20261208b and st-20261209b saw one such 502 each, in the idle session (one request every 5 s).
Nothing here runs anything: the Dockerfile and the CDK stack are read as text.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALB_DEFAULT_IDLE_SECONDS = 60


def uvicorn_keep_alive() -> int:
    """The value of --timeout-keep-alive in the Dockerfile's CMD."""
    text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    cmd = re.search(r"^CMD (\[.*?\])\s*$", text.replace("\\\n", " "), re.MULTILINE)
    assert cmd, "the Dockerfile has no exec-form CMD"
    args = json.loads(cmd.group(1))
    assert args[0] == "uvicorn", args
    assert (
        "--timeout-keep-alive" in args
    ), "uvicorn's default of 5 s would close idle connections first"
    return int(args[args.index("--timeout-keep-alive") + 1])


def alb_idle_seconds() -> int:
    """The ALB's idle timeout: what api_stack.py sets, else the ALB default."""
    source = (ROOT / "pyvar-cdk" / "stacks" / "api_stack.py").read_text(encoding="utf-8")
    block = source[source.index("elbv2.ApplicationLoadBalancer(") :]
    block = block[: block.index("\n        )\n")]
    match = re.search(r"idle_timeout\s*=\s*Duration\.seconds\((\d+)\)", block)
    return int(match.group(1)) if match else ALB_DEFAULT_IDLE_SECONDS


def test_the_api_keeps_an_idle_connection_longer_than_the_load_balancer_does() -> None:
    assert uvicorn_keep_alive() > alb_idle_seconds()


def test_the_margin_is_a_few_seconds_not_the_whole_idle_timeout() -> None:
    # a connection held far longer than needed only costs sockets: keep it close to the ALB's number
    assert uvicorn_keep_alive() - alb_idle_seconds() <= 30


def test_the_healthcheck_and_the_other_flags_are_unchanged() -> None:
    text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    for flag in (
        '"--workers", "2"',
        '"--loop", "uvloop"',
        '"--http", "httptools"',
        '"--no-access-log"',
    ):
        assert flag in text
    assert "curl -f http://localhost:8000/health" in text
