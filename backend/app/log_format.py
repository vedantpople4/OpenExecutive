"""The log format of the server. log_config.json gives it to uvicorn and to the app."""

import logging
import traceback

from openexec.ai.errors import exception_chain


class NoQueryFilter(logging.Filter):
    """Removes the query from uvicorn's access log. /decisions?q= holds the words of a
    search, and the log stays after a user deletes the decision."""

    def filter(self, record: logging.LogRecord) -> bool:
        client, method, target, *rest = record.args
        record.args = (client, method, target.partition("?")[0], *rest)
        return True


class NoMessageFormatter(logging.Formatter):
    """Prints a traceback without the message of the exception. Postgres and pydantic
    quote the data they refuse, so a message can hold a question or an email."""

    def formatException(self, ei) -> str:
        return "Traceback:\n" + "\ncaused by:\n".join(
            "".join(traceback.format_tb(exc.__traceback__))
            + f"{type(exc).__module__}.{type(exc).__qualname__}"
            for exc in exception_chain(ei[1])
        )
