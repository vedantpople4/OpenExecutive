"""What the real engine does when the model does not answer. Only the model is a fake."""

import json
import threading
from unittest.mock import Mock

import pytest

from openexec.agents import register_default_agents, registry
from openexec.ai.errors import OutputLimitReached
from openexec.ai.ollama_provider import OllamaProvider
from openexec.events import EventType
from openexec.orchestrator import ModelDidNotAnswer, Orchestrator, SimulationState

BOARD = ["ceo", "cfo", "cto", "cmo"]


@pytest.fixture
def run(monkeypatch, tmp_path):
    """Run the board with teams. `answers(n)` tells if the model answers call number n."""
    (tmp_path / "settings.json").write_text("{}")
    monkeypatch.setenv("OPENEXEC_SETTINGS_PATH", str(tmp_path / "settings.json"))
    register_default_agents()
    # The registry keeps each agent, and its client, for the whole test session.
    monkeypatch.setattr(registry, "_agents", {})

    def start(answers, cancel_event=None):
        calls, events = [], []

        def complete(self, prompt, **kwargs):
            calls.append(prompt)
            if not answers(len(calls)):
                raise RuntimeError("SECRET")
            return json.dumps({"title": f"Answer {len(calls)}"})

        monkeypatch.setattr(OllamaProvider, "complete", complete)
        board = Orchestrator(registry)
        board.teams_enabled = True
        board.set_event_store(Mock(append=events.append))
        board.initialize(SimulationState(
            core_prompt="QUESTION", active_agents=BOARD, cancel_event=cancel_event))
        error = results = None
        try:
            results = board.run()
        except ModelDidNotAnswer as e:
            error = e
        return calls, events, results, error

    return start


def test_a_silent_model_stops_the_run_after_the_analysis(run):
    calls, events, _, error = run(lambda n: False)

    assert len(calls) == len(BOARD)
    assert "SECRET" not in str(error) and "QUESTION" not in str(error)
    assert [e.event_type for e in events][-2:] == [EventType.ANALYSIS_COMPLETED, EventType.ERROR_OCCURRED]
    assert events[-1].error_message == str(error)


def fail_with(*errors):
    """Each executive gets the next error, and the last error repeats."""
    def answers(n):
        raise errors[min(n, len(errors)) - 1]
    return answers


def test_a_cause_that_stays_tells_the_user_that_a_new_try_does_not_help(run):
    _, events, _, error = run(fail_with(OutputLimitReached()))

    assert "A new try will not help until the site operator corrects the problem." in str(error)
    assert "Try again" not in str(error) and "max_tokens" not in str(error)
    assert events[-1].error_message == str(error)
    assert error.causes == [str(OutputLimitReached())]


@pytest.mark.parametrize("errors", [
    (RuntimeError("SECRET"), OutputLimitReached()), (OutputLimitReached(), RuntimeError("SECRET"))])
def test_one_cause_that_can_go_away_is_sufficient_to_try_again(run, errors):
    _, _, _, error = run(fail_with(*errors))

    assert "Try again in a few minutes." in str(error) and "will not help" not in str(error)
    assert len(error.causes) == 2 and "SECRET" not in " ".join(error.causes)


def test_a_client_that_did_not_start_needs_the_operator(run, monkeypatch):
    # The registry keeps the agent, so only a restart reads the settings again.
    monkeypatch.setenv("OPENEXEC_SETTINGS_PATH", "missing.json")
    calls, _, _, error = run(lambda n: True)

    assert calls == []
    assert "A new try will not help" in str(error)
    assert error.causes == ["The AI client did not start (FileNotFoundError)."]


def test_an_unexpected_error_does_not_show_its_text(run, monkeypatch):
    events = []

    def fail(self):
        self.event_store.append = events.append
        raise ValueError("SECRET")

    monkeypatch.setattr(Orchestrator, "run_analysis", fail)
    with pytest.raises(ValueError):
        run(lambda n: True)

    assert events[-1].error_message == (
        "The server had an error, so the board made no decision. Try again in a few minutes.")


@pytest.mark.parametrize("number", range(1, len(BOARD) + 1))
def test_one_real_report_is_sufficient_to_continue(run, number):
    calls, events, results, error = run(lambda n: n == number)

    assert error is None and len(calls) > len(BOARD)
    assert [name for name, r in results["agent_reports"].items() if not r["is_fallback"]] == [BOARD[number - 1]]
    assert events[-1].event_type == EventType.SYNTHESIS_COMPLETED


def test_a_failed_team_step_keeps_the_first_reports(run):
    _, events, results, error = run(lambda n: n <= len(BOARD))

    assert error is None
    assert [results["agent_reports"][name]["title"] for name in BOARD] == [f"Answer {n}" for n in range(1, 5)]
    # The app shows the last report event of each executive.
    shown = {e.agent_name: e.report_data["title"] for e in events
             if e.event_type == EventType.AGENT_REPORT_GENERATED and not e.report_data.get("round_number")}
    assert shown == {name: f"Answer {n}" for n, name in enumerate(BOARD, 1)}


def test_a_specialist_event_tells_if_the_model_answered(run):
    first = len(BOARD) + 1  # The model answers the board, then only the first specialist.
    _, events, _, _ = run(lambda n: n <= first)

    flags = [e.report_data["is_fallback"] for e in events if e.event_type == EventType.SPECIALIST_REPORT_GENERATED]
    assert flags[0] is False and len(flags) > 1 and all(flags[1:])


def test_a_cancelled_run_is_not_a_model_failure(run):
    cancel = threading.Event()

    def cancel_in_the_first_call(n):
        cancel.set()
        return False

    calls, events, _, error = run(cancel_in_the_first_call, cancel)

    assert error is None and len(calls) == 1
    assert EventType.ERROR_OCCURRED not in [e.event_type for e in events]
