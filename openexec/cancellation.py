"""Cooperative cancellation for a running simulation.

A caller that wants to be able to stop a run attaches a `threading.Event` to
the SimulationState as `cancel_event`. A caller that wants to limit the time of
a run starts it in `time_limit`. The phase loops check both between units of
work. The CLI uses neither, so every check is a no-op there.

A user stop is NOT immediate. The AI providers use blocking `requests` calls
with no interrupt handle, so a check only lands between LLM calls -- expect
one call's latency (typically 10-60s).

The time limit also reaches into a call: no request starts after the limit, and
a stream stops at its next line. A server that goes silent immediately before
the limit holds the run for one more provider timeout at most. This is for a
chunked stream, the usual type. Without chunks, requests gives lines only after
512 bytes, so a server that sends only keep-alive lines can hold the run longer.
"""

import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

# A context variable for the same reason as in openexec.ai.live_output: the
# provider is several layers below the caller, in cached agents.
_ends_at: ContextVar[float | None] = ContextVar("openexec_run_ends_at", default=None)


class RunTimeLimitReached(Exception):
    """The run used all its time. The user sees this message."""

    def __init__(self) -> None:
        super().__init__(
            "The deliberation reached its time limit, so the board made no decision. "
            "Try again, or select fewer executives."
        )


@contextmanager
def time_limit(seconds: float) -> Iterator[None]:
    token = _ends_at.set(time.monotonic() + seconds)
    try:
        yield
    finally:
        _ends_at.reset(token)


def time_is_over() -> bool:
    ends_at = _ends_at.get()
    return ends_at is not None and time.monotonic() >= ends_at


def limit_timeout(timeout: float) -> float:
    """The timeout for a request that starts now. Raises if the run has no time left."""
    ends_at = _ends_at.get()
    if ends_at is None:
        return timeout
    left = ends_at - time.monotonic()
    if left <= 0:
        raise RunTimeLimitReached()
    return min(timeout, left)


def user_stopped(state: Any) -> bool:
    """True only when a real, set Event is attached.

    The `is True` comparison is load-bearing rather than pedantic: tests
    construct orchestrators with `Mock()` states, and `Mock().is_set()`
    returns a truthy Mock, which would otherwise cancel every mocked run.
    """
    event = getattr(state, "cancel_event", None)
    is_set = getattr(event, "is_set", None)
    return callable(is_set) and is_set() is True


def is_cancelled(state: Any) -> bool:
    """True when the run must start no more work."""
    return user_stopped(state) or time_is_over()
