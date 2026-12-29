"""Watching a model's reply while it is written (openexec/ai/live_output.py)."""

import json
from unittest.mock import MagicMock, Mock

import pytest
import requests

from openexec.ai.errors import OutputLimitReached
from openexec.ai.live_output import watch_output
from openexec.ai.ollama_provider import OllamaProvider
from openexec.agents.interface import AgentReport
from openexec.events import EventType
from openexec.orchestrator import Orchestrator, SimulationState

THINKING = {"choices": [{"delta": {"reasoning_content": "Hmm — "}}]}
FIRST = {"choices": [{"delta": {"content": "It’s "}}]}
SECOND = {"choices": [{"delta": {"content": "fine"}}]}
FAILURE = {"error": {"message": "Compute error"}}


def stream(*chunks, done=True):
    lines = [b"data: " + json.dumps(c, ensure_ascii=False).encode() for c in chunks]
    response = MagicMock()
    response.__enter__.return_value = response
    response.iter_lines.return_value = [b"", *lines, *([b"data: [DONE]"] if done else [])]
    return response


@pytest.fixture
def ask(monkeypatch):
    """Ask with a listener attached: returns (answer, what the listener saw, post mock)."""
    monkeypatch.setattr("time.sleep", lambda seconds: None)

    def run(*responses, listener=None):
        post = Mock(side_effect=responses)
        monkeypatch.setattr(requests, "post", post)
        seen = []
        with watch_output(listener or (lambda *update: seen.append(update))):
            answer = OllamaProvider({"base_url": "http://llm.test", "max_retries": 1}).complete("q")
        return answer, seen, post

    return run


def test_reports_the_thinking_then_the_answer_and_returns_only_the_answer(ask):
    answer, seen, post = ask(stream(THINKING, {"choices": []}, FIRST, SECOND))
    assert answer == "It’s fine"
    assert seen == [("thinking", "Hmm — "), ("writing", "It’s "), ("writing", "It’s fine")]
    assert post.call_args.kwargs["json"]["stream"] is True


@pytest.mark.parametrize("broken", [stream(FIRST, FAILURE), stream(FIRST, done=False)])
def test_a_reply_that_breaks_off_is_asked_for_again_from_scratch(ask, broken):
    answer, seen, post = ask(broken, stream(SECOND))
    assert answer == "fine"
    assert post.call_count == 2


def test_a_stream_error_gives_the_code_and_not_the_text(ask):
    failure = {"error": {"message": "Bad prompt: buy Acme?", "code": "context_length"}}
    with pytest.raises(RuntimeError, match="LLM stream error: context_length") as error:
        ask(*[stream(failure)] * 10)
    assert "Acme" not in str(error.value)


def test_thinking_without_an_answer_is_an_error(ask):
    with pytest.raises(RuntimeError, match="no 'content'"):
        ask(stream(THINKING))


@pytest.mark.parametrize("before", [FIRST, THINKING])
def test_a_streamed_reply_that_is_cut_is_an_error(ask, before):
    end = {"choices": [{"delta": {}, "finish_reason": "length"}]}
    usage = {"choices": [], "usage": {"completion_tokens": 8192}}
    with pytest.raises(OutputLimitReached):
        ask(stream(before, end, usage))


def test_a_broken_listener_does_not_spoil_the_reply(ask):
    answer, _, _ = ask(stream(FIRST, SECOND), listener=Mock(side_effect=ValueError))
    assert answer == "It’s fine"


def test_nobody_watching_means_a_plain_request(monkeypatch):
    post = Mock()
    post.return_value.json.return_value = {"choices": [{"message": {"content": "ok"}}]}
    monkeypatch.setattr(requests, "post", post)
    assert OllamaProvider({}).complete("q") == "ok"
    assert "stream" not in post.call_args.kwargs["json"]


def test_the_ceo_speaks_and_reports_during_inception():
    """The opening takes minutes on a local model; without these the page is blank."""
    registry = Mock()
    registry.list_names.return_value = ["ceo"]
    registry.get.return_value.analyze.return_value = AgentReport(title="t", round_number=3)
    orchestrator = Orchestrator(registry)
    orchestrator.initialize(SimulationState(core_prompt="q", active_agents=["ceo"]))
    store = Mock()
    orchestrator.set_event_store(store)

    orchestrator.run_inception()

    events = [call.args[0] for call in store.append.call_args_list]
    assert [e.event_type for e in events][-4:] == [
        EventType.INCEPTION_STARTED, EventType.AGENT_SPEAKING,
        EventType.AGENT_REPORT_GENERATED, EventType.INCEPTION_COMPLETED,
    ]
    assert events[-2].report_data["round_number"] == 0
