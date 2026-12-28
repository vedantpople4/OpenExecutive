"""Lets a caller watch a model's reply while it is being written.

A context variable rather than a constructor argument because agents are cached
singletons, each holding its own AIClient; the caller that wants to watch is
several layers above them. With no listener set (the CLI), providers make plain
non-streaming requests.
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar

# Called with (stage, text so far). Stage is "thinking" or "writing".
OutputListener = Callable[[str, str], None]

_listener: ContextVar[OutputListener | None] = ContextVar("openexec_output_listener", default=None)


def current_listener() -> OutputListener | None:
    return _listener.get()


@contextmanager
def watch_output(listener: OutputListener) -> Iterator[None]:
    token = _listener.set(listener)
    try:
        yield
    finally:
        _listener.reset(token)
