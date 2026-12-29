"""How to put a model error in a log. A server log outlives a deleted decision, and
the message of a model error can quote the question, the answer or the provider."""

from collections.abc import Iterator

import requests
from urllib3.exceptions import ReadTimeoutError


class UnreadableAnswer(ValueError):
    """The model answered, but not with JSON. The message must not quote the answer,
    because error_label prints it."""


class OutputLimitReached(UnreadableAnswer):
    """The model used all its output tokens before it completed the answer."""

    def __init__(self) -> None:
        super().__init__(
            "The model reached its output limit before it completed the answer. "
            'Increase "max_tokens" in the settings file.'
        )


def is_timeout(error: BaseException) -> bool:
    """True if the server did not answer in time. If the server stops after it sent
    the headers, requests raises a ConnectionError that holds the timeout."""
    return isinstance(error, requests.Timeout) or (
        isinstance(error, requests.ConnectionError)
        and any(isinstance(arg, ReadTimeoutError) for arg in error.args)
    )


def exception_chain(exc: BaseException) -> Iterator[BaseException]:
    """The exception, then each exception that caused it."""
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        yield current
        current = current.__cause__ or (
            None if current.__suppress_context__ else current.__context__
        )


def error_label(exc: BaseException) -> str:
    """The error types and the HTTP status, for example
    "RuntimeError <- HTTPError 401". Not the message."""
    if isinstance(exc, UnreadableAnswer):
        return str(exc)
    names = []
    for error in exception_chain(exc):
        status = getattr(getattr(error, "response", None), "status_code", None)
        names.append(type(error).__name__ + (f" {status}" if status else ""))
    return " <- ".join(names)
