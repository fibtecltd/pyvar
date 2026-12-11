"""tests/test_rate_limit_breaker.py: a rate-limit cache that hangs must not stall the event loop.

Run st-20261210a, drill D4 (a cache that hangs instead of refusing): the limiter's sync Redis calls had no socket
timeout, so one request blocked its worker's whole event loop for 45 s: /health took 45.2 s, cheap calls timed out at
60 s, and the load balancer would have killed the task. The sockets now time out and `GuardedStrategy` stops asking a
cache that is not answering. The tests use a real socket server that accepts and never replies (what the drill's
blackholed endpoint looks like to the client), never a real cache.
"""

from __future__ import annotations

import ast
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import limits
import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError

from api.middleware import rate_limit as rl
from config import get_settings

ROOT = Path(__file__).resolve().parents[1]


class FakeStrategy:
    """Answers `hit` like the real one until told to fail."""

    def __init__(self) -> None:
        self.calls = 0
        self.fail_with: Exception | None = None

    def hit(self, *args: Any, **kwargs: Any) -> bool:
        self.calls += 1
        if self.fail_with is not None:
            raise self.fail_with
        return True

    test = get_window_stats = clear = hit


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def guarded(open_seconds: float = 10.0) -> tuple[rl.GuardedStrategy, FakeStrategy, Clock]:
    strategy, clock = FakeStrategy(), Clock()
    return rl.GuardedStrategy(strategy, open_seconds, clock), strategy, clock


def test_a_working_cache_is_asked_every_time() -> None:
    wrapper, strategy, _ = guarded()
    assert [wrapper.hit("a") for _ in range(3)] == [True, True, True]
    assert strategy.calls == 3


def test_after_a_failure_the_cache_is_not_asked_again_until_the_window_has_passed() -> None:
    wrapper, strategy, clock = guarded(open_seconds=10.0)
    strategy.fail_with = RedisTimeoutError("no answer")
    with pytest.raises(RedisTimeoutError):
        wrapper.hit("a")  # the one call that pays for the timeout
    assert strategy.calls == 1
    for _ in range(5):
        with pytest.raises(RedisConnectionError):
            wrapper.hit("a")  # raised at once: callers fail open on any exception
    assert strategy.calls == 1  # the cache was never touched
    clock.now += 10.5
    strategy.fail_with = None
    assert wrapper.hit("a") is True  # one call asks again, and the cache is back
    assert wrapper.hit("a") is True and strategy.calls == 3


def test_a_cache_that_is_still_down_when_asked_again_closes_the_window_again() -> None:
    wrapper, strategy, clock = guarded(open_seconds=10.0)
    strategy.fail_with = RedisConnectionError("refused")
    with pytest.raises(RedisConnectionError):
        wrapper.hit("a")
    clock.now += 11
    with pytest.raises(RedisConnectionError):
        wrapper.hit("a")  # the probe
    assert strategy.calls == 2
    with pytest.raises(RedisConnectionError):
        wrapper.hit("a")  # skipped again
    assert strategy.calls == 2


def test_an_error_that_is_not_the_cache_does_not_open_the_window() -> None:
    wrapper, strategy, _ = guarded()
    strategy.fail_with = ValueError("a bug in the caller")
    with pytest.raises(ValueError):
        wrapper.hit("a")
    strategy.fail_with = None
    assert wrapper.hit("a") is True and strategy.calls == 2


def test_every_method_the_call_sites_use_goes_through_the_guard() -> None:
    wrapper, strategy, _ = guarded()
    strategy.fail_with = RedisTimeoutError("x")
    with pytest.raises(RedisTimeoutError):
        wrapper.test("a")
    for method in ("hit", "test", "get_window_stats", "clear"):
        with pytest.raises(RedisConnectionError):
            getattr(wrapper, method)("a")
    assert strategy.calls == 1


def test_the_log_line_carries_the_error_class_and_nothing_else(
    caplog: pytest.LogCaptureFixture,
) -> None:
    wrapper, strategy, _ = guarded()
    strategy.fail_with = RedisTimeoutError("10.255.255.1:6379 did not answer")
    with caplog.at_level("WARNING", logger="api.middleware.rate_limit"):
        with pytest.raises(RedisTimeoutError):
            wrapper.hit("a")
        with pytest.raises(RedisConnectionError):
            wrapper.hit("a")
    lines = [r for r in caplog.records if r.getMessage() == "rate_limit_store_circuit_open"]
    assert len(lines) == 1 and lines[0].error == "TimeoutError"  # type: ignore[attr-defined]
    assert "10.255.255.1" not in caplog.text


@pytest.fixture
def hung_cache() -> Iterator[int]:
    """A server that accepts connections and never answers."""
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(64)
    held: list[socket.socket] = []

    def accept() -> None:
        while True:
            try:
                connection, _ = server.accept()
            except OSError:
                return
            held.append(connection)

    threading.Thread(target=accept, daemon=True).start()
    yield server.getsockname()[1]
    server.close()
    for connection in held:
        connection.close()


def test_a_hung_cache_costs_one_timeout_and_then_nothing(hung_cache: int) -> None:
    """The drill's case: the first call fails after the socket timeout, not after the kernel's 45 s, and the next
    calls return at once."""
    built = rl.build_limiter(f"redis://127.0.0.1:{hung_cache}/0", 0.3, 10.0)
    item = limits.parse("20/day")
    started = time.monotonic()
    with pytest.raises(RedisTimeoutError):
        built.limiter.hit(item, "who", "scope")
    assert time.monotonic() - started < 2.0  # not retried: 0.3 s of timeout, a little setup
    started = time.monotonic()
    for _ in range(20):
        with pytest.raises(RedisConnectionError):
            built.limiter.hit(item, "who", "scope")
    assert time.monotonic() - started < 0.5  # 20 calls, none of them waits


def test_a_refused_cache_also_costs_one_failure(hung_cache: int) -> None:
    free_port = socket.socket()
    free_port.bind(("127.0.0.1", 0))
    port = free_port.getsockname()[1]
    free_port.close()  # nothing listens now: connection refused
    built = rl.build_limiter(f"redis://127.0.0.1:{port}/0", 0.3, 10.0)
    item = limits.parse("20/day")
    with pytest.raises(RedisConnectionError):
        built.limiter.hit(item, "who", "scope")
    started = time.monotonic()
    with pytest.raises(RedisConnectionError):
        built.limiter.hit(item, "who", "scope")
    assert time.monotonic() - started < 0.1


def test_the_modules_limiter_is_built_by_build_limiter_from_the_settings() -> None:
    """conftest replaces `_limiter` in tests, so the source is read: the module-level limiter is the guarded one."""
    tree = ast.parse((ROOT / "api" / "middleware" / "rate_limit.py").read_text(encoding="utf-8"))
    assigned = [
        node
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(getattr(t, "id", "") == "_limiter" for t in node.targets)
    ]
    assert len(assigned) == 1
    call = assigned[0].value
    assert isinstance(call, ast.Call) and getattr(call.func, "id", "") == "build_limiter"
    source = ast.unparse(call)
    assert (
        "rate_limit_redis_timeout_seconds" in source and "rate_limit_breaker_open_seconds" in source
    )
    built = rl.build_limiter("memory://", 0.5, 10.0)
    assert isinstance(built.limiter, rl.GuardedStrategy)  # slowapi's `limiter` returns the guard


def test_the_settings_are_a_short_timeout_and_a_window_of_seconds() -> None:
    cfg = get_settings()
    assert 0.0 < cfg.rate_limit_redis_timeout_seconds <= 1.0
    assert 1.0 <= cfg.rate_limit_breaker_open_seconds <= 60.0
