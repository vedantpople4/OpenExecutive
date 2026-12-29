"""The time limit of a run, and a model server that does not answer. The clock is false."""

import json
import threading
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
import requests
from urllib3.exceptions import ReadTimeoutError

from openexec import cancellation
from openexec.agents import register_default_agents, registry
from openexec.ai.client import AIClient
from openexec.ai.live_output import watch_output
from openexec.ai.ollama_provider import OllamaProvider
from openexec.cancellation import RunTimeLimitReached, time_limit
from openexec.events import EventType
from openexec.orchestrator import Orchestrator, SimulationState

READ_TIMEOUT = requests.ReadTimeout("no answer")
# requests raises this one if the server stops after it sent the headers.
STALLED = requests.ConnectionError(ReadTimeoutError(None, None, "Read timed out."))


@pytest.fixture
def clock(monkeypatch):
    now = SimpleNamespace(seconds=0.0)
    monkeypatch.setattr(cancellation, "time", SimpleNamespace(monotonic=lambda: now.seconds))
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    return now


def answers(text):
    response = Mock()
    response.json.return_value = {"choices": [{"message": {"content": text}}]}
    return response


@pytest.mark.parametrize("error", [READ_TIMEOUT, requests.ConnectTimeout(), STALLED])
def test_a_server_that_does_not_answer_is_not_asked_again(monkeypatch, clock, error):
    post = Mock(side_effect=error)
    monkeypatch.setattr(requests, "post", post)
    with pytest.raises(RuntimeError, match="after 1 attempts"):
        OllamaProvider({}).complete("q")
    assert post.call_count == 1


def test_a_request_waits_no_longer_than_the_run_has_left(monkeypatch, clock):
    post = Mock(return_value=answers("ok"))
    monkeypatch.setattr(requests, "post", post)
    provider = OllamaProvider({"timeout": 120})
    with time_limit(150):
        provider.complete("q")
        clock.seconds = 100
        provider.complete("q")
        clock.seconds = 150
        with pytest.raises(RunTimeLimitReached):
            provider.complete("q")
    provider.complete("q")
    assert [call.kwargs["timeout"] for call in post.call_args_list] == [120, 50, 120]


def endless_stream(clock, line):
    def lines():
        while clock.seconds < 100_000:
            clock.seconds += 100
            yield line
    response = MagicMock()
    response.__enter__.return_value = response
    response.iter_lines.side_effect = lines
    return response


@pytest.mark.parametrize("line", [
    b": keep-alive", b"", b'data: {"choices": [{"delta": {"content": "a"}}]}'])
def test_a_stream_that_does_not_end_stops_at_the_limit(monkeypatch, clock, line):
    monkeypatch.setattr(requests, "post", lambda *a, **k: endless_stream(clock, line))
    with time_limit(1000), watch_output(lambda *a: None), pytest.raises(RunTimeLimitReached):
        OllamaProvider({}).complete("q")
    assert clock.seconds == 1000


def test_a_correction_that_does_not_end_stops_at_the_limit(monkeypatch, clock):
    not_json = MagicMock()
    not_json.__enter__.return_value = not_json
    not_json.iter_lines.return_value = [
        b'data: {"choices": [{"delta": {"content": "not json"}}]}', b"data: [DONE]"]
    monkeypatch.setattr(requests, "post", Mock(
        side_effect=[not_json, endless_stream(clock, b": keep-alive")]))
    with time_limit(1000), watch_output(lambda *a: None), pytest.raises(ValueError):
        AIClient(provider=OllamaProvider({})).complete_json("q")
    assert clock.seconds == 1000


@pytest.fixture
def run(monkeypatch, tmp_path, clock):
    """Run the board with a limit of 1000 seconds. `take(n)` gives the seconds of call n."""
    (tmp_path / "settings.json").write_text("{}")
    monkeypatch.setenv("OPENEXEC_SETTINGS_PATH", str(tmp_path / "settings.json"))
    register_default_agents()
    monkeypatch.setattr(registry, "_agents", {})

    def start(take, cancel_event=None):
        calls, events = [], []

        def post(*args, **kwargs):
            calls.append(kwargs["timeout"])
            seconds = take(len(calls))
            clock.seconds += min(seconds, kwargs["timeout"])
            if seconds > kwargs["timeout"]:
                raise READ_TIMEOUT
            return answers(json.dumps({"title": "t"}))

        monkeypatch.setattr(requests, "post", post)
        board = Orchestrator(registry)
        board.teams_enabled = True
        board.set_event_store(Mock(append=events.append))
        board.initialize(SimulationState(
            core_prompt="q", active_agents=["ceo", "cfo", "cto", "cmo"], cancel_event=cancel_event))
        error = None
        try:
            with time_limit(1000):
                board.run()
        except RunTimeLimitReached as e:
            error = e
        return calls, [e.event_type for e in events], error

    return start


@pytest.mark.parametrize("silent_from", [2, 5, 9])
def test_a_run_that_reaches_the_limit_fails_at_the_limit(run, clock, silent_from):
    # The first calls answer slowly. Then the server does not answer.
    _, events, error = run(lambda n: 110 if n < silent_from else 999)
    assert clock.seconds == 1000
    assert error and events[-1] == EventType.ERROR_OCCURRED
    assert events.count(EventType.ERROR_OCCURRED) == 1
    assert EventType.SYNTHESIS_COMPLETED not in events


def test_a_run_below_the_limit_completes(run, clock):
    calls, events, error = run(lambda n: 30)
    assert error is None and clock.seconds < 1000
    assert events[-1] == EventType.SYNTHESIS_COMPLETED


def test_a_user_stop_is_not_a_time_limit_failure(run, clock):
    cancel = threading.Event()

    def stop_in_the_third_call(n):
        if n == 3:
            cancel.set()
            clock.seconds = 1000
        return 10

    _, events, error = run(stop_in_the_third_call, cancel)
    assert error is None
    assert EventType.ERROR_OCCURRED not in events
