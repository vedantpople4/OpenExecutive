"""The cause of a failed model call, as `openexec run` shows it."""

import pytest
import requests
from urllib3.exceptions import ReadTimeoutError

from openexec.agents.templates_base import failure_cause
from openexec.ai.errors import OutputLimitReached


def wrapped(error):
    """The provider raises a RuntimeError while it handles the request error."""
    try:
        try:
            raise error
        except Exception as e:
            raise RuntimeError(f"LLM API call failed: {e}")
    except RuntimeError as e:
        return e


def http_error(status):
    response = requests.Response()
    response.status_code = status
    return requests.HTTPError("SECRET", response=response)


@pytest.mark.parametrize("error, expected", [
    (wrapped(requests.ReadTimeout("SECRET")), "before the timeout"),
    (wrapped(requests.ConnectTimeout("SECRET")), "before the timeout"),
    (wrapped(requests.ConnectionError(ReadTimeoutError(None, None, "SECRET"))), "before the timeout"),
    (wrapped(requests.ConnectionError("SECRET")), "could not connect"),
    (wrapped(http_error(401)), "HTTP status 401"),
    (OutputLimitReached(), "reached its output limit"),
    (OutputLimitReached(), "max_tokens"),
    (RuntimeError("SECRET"), "not get a reply that it can use (RuntimeError)"),
    (ValueError("SECRET"), "not get a reply that it can use (ValueError)"),
])
def test_gives_the_cause_without_the_text_of_the_error(error, expected):
    cause = failure_cause(error)
    assert expected in cause
    assert "SECRET" not in cause
