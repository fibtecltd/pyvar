"""api/heavy.py: the heavy engine calls of one API task run one at a time (D9).

Reasoning (docs/stress/d9-caps-measurement.md):
- The routes call the engine inside the request handler, so a heavy call holds its worker's event loop until it ends. The
  API task runs two uvicorn workers (Dockerfile) in 1 GiB, so two heavy calls can overlap, one in each worker. Measured under
  the task's own limits (1 GiB, 0.5 vCPU), the two idle workers hold 449 MB and each heavy call at its cap adds 100 to 160 MB:
  two overlapping calls at their caps reached 710 to 756 MB, over the 700 MB the owner set as the line. No call was killed,
  but the line is crossed only because two overlap.
- The limits of schemas/limits.py already bound one call. This bounds the overlap: a `flock` on one file in the container's
  /tmp, held while a heavy engine function runs, so the second worker waits for the first. The two workers share the container's
  file system, so the file is the one thing they share; a lock held by a worker that dies is released by the kernel.
- The wait is a blocking `flock`, not an `await`: the engine call is synchronous and already holds the waiting worker's loop,
  so waiting does not take anything from it that the call would not. A call waits as long as the other heavy call runs: at
  the caps, 1 to 3 seconds at 0.5 vCPU.
- A lock file that cannot be opened (a read-only file system) is not an error: the call runs without the lock, as before.
- Which functions are heavy is the models' `heavy` flag (schemas/limits.py); tests/test_heavy_slot.py fails when a flagged
  model's engine call is not wrapped.
"""

from __future__ import annotations

import functools
import logging
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from types import ModuleType
from typing import Any

from config import get_settings

try:  # Linux and macOS; where there is no flock the calls simply run unserialised
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]

import os

logger = logging.getLogger(__name__)
_warned = False


@contextmanager
def heavy_slot(path: str | None = None) -> Iterator[None]:
    """Hold the task's heavy-call lock for the length of the block (blocks until it is free)."""
    global _warned
    fd = -1
    if fcntl is not None:
        try:
            fd = os.open(path or get_settings().heavy_lock_path, os.O_CREAT | os.O_RDWR, 0o600)
            fcntl.flock(fd, fcntl.LOCK_EX)
        except OSError as exc:
            if fd >= 0:
                os.close(fd)
            fd = -1
            if not _warned:
                _warned = True
                logger.warning("heavy_lock_unavailable", extra={"error": type(exc).__name__})
    try:
        yield
    finally:
        if fd >= 0:
            os.close(fd)  # closing the descriptor releases the lock


def serialised(func: Callable[..., Any]) -> Callable[..., Any]:
    """The same function, run inside `heavy_slot()`."""

    @functools.wraps(func)
    def run(*args: Any, **kwargs: Any) -> Any:
        with heavy_slot():
            return func(*args, **kwargs)

    return run


def snake(model_name: str) -> str:
    """AsianOptionPricerRequest -> asian_option_pricer; Dv01Pv01Bucketed -> dv01_pv01_bucketed."""
    name = model_name.removesuffix("Request")
    name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name)
    return re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", "_", name).lower()


def heavy_engine_names(schemas: ModuleType) -> list[str]:
    """The `_e_<function>` aliases of the models of one schema module that are flagged heavy."""
    return [
        f"_e_{snake(name)}"
        for name, cls in vars(schemas).items()
        if isinstance(cls, type) and name.endswith("Request") and getattr(cls, "heavy", False)
    ]


def wrap_heavy_engines(namespace: dict[str, Any], schemas: ModuleType) -> list[str]:
    """Replace each flagged model's `_e_<function>` in a route module's namespace by its serialised twin."""
    wrapped = []
    for alias in heavy_engine_names(schemas):
        function = namespace.get(alias)
        if function is not None and not hasattr(function, "__wrapped__"):
            namespace[alias] = serialised(function)
            wrapped.append(alias)
    return wrapped
