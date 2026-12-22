"""What reaches someone watching a run: the rounds as they happen, and the decision."""

from types import SimpleNamespace

import pytest

from openexec.agents.interface import AgentReport
from openexec.events import EventType
from openexec.orchestrator_deliberation import DeliberationOrchestrator

# Shape of a real qwen3.5-4b round-5 reply: a complete decision, without the
# "board_decision" key the prompt asks for.
UNWRAPPED = {
    "consensus_points": ["Validate first."],
    "dissent_points": ["Speed vs. rigor."],
    "final_priority_actions": ["Model churn | Owner: CFO | Timeframe: Now"],
    "dissenting_opinions": ["CFO wants the full model"],
    "contingencies": ["If late, run a pilot."],
    "summary": "Not yet.",
    "round_number": 5,
}


class TestBoardDecisionParsing:
    def test_unwrapped_decision_is_kept(self):
        report = AgentReport.from_llm_response("ceo", UNWRAPPED)
        assert report.board_decision == {k: v for k, v in UNWRAPPED.items() if k != "round_number"}

    def test_wrapped_decision_is_used_as_is(self):
        report = AgentReport.from_llm_response("ceo", {"board_decision": {"summary": "Go"}, "summary": "x"})
        assert report.board_decision == {"summary": "Go"}

    def test_plain_text_decision_becomes_its_summary(self):
        assert AgentReport.from_llm_response("ceo", {"board_decision": "Go"}).board_decision == {"summary": "Go"}

    @pytest.mark.parametrize("response", [
        {"summary": "Framing", "contingencies": ["If x"], "conflicts": ["a vs b"]},
        {"summary": "Framing", "board_decision": {}},
        {"summary": "Framing", "board_decision": None},
    ])
    def test_an_ordinary_report_has_no_decision(self, response):
        assert AgentReport.from_llm_response("ceo", response).board_decision is None


@pytest.fixture
def board(monkeypatch):
    state = SimpleNamespace(
        simulation_id="run-1", active_agents=["ceo", "cfo"], agent_outputs={},
        deliberation_outputs={}, deliberation_round=0, challenges={}, board_summary=None,
        cancel_event=None,
    )
    log = []
    board = DeliberationOrchestrator(state, None, emit=log.append)
    monkeypatch.setattr(board, "_init_ai_clients", lambda: None)
    monkeypatch.setattr(board, "_update_board_summary", lambda round_num: None)

    def call_agent(name, round_num):
        log.append(f"call {name} {round_num}")
        response = UNWRAPPED if round_num == 5 else {"summary": "s", "conflicts": ["CFO disagrees"]}
        report = AgentReport.from_llm_response(name, response)
        report.round_number = round_num
        return report

    monkeypatch.setattr(board, "_call_agent", call_agent)
    return SimpleNamespace(run=board.run_deliberation, log=log, orchestrator=board)


def describe(entry):
    if isinstance(entry, str):
        return entry
    return (entry.event_type, getattr(entry, "round_number", None) or getattr(entry, "agent_name", None))


def expected_round(number, agent):
    return [
        (EventType.DELIBERATION_ROUND_STARTED, number),
        (EventType.AGENT_SPEAKING, agent),
        f"call {agent} {number}",
        (EventType.AGENT_REPORT_GENERATED, agent),
        (EventType.DELIBERATION_ROUND_COMPLETED, number),
    ]


def test_each_round_is_announced_before_its_model_call_and_reported_after(board):
    board.run()
    # Round 3 is the CMO's alone, so a CEO + CFO board skips it silently.
    assert [describe(e) for e in board.log] == [
        *expected_round(1, "ceo"), *expected_round(2, "cfo"),
        *expected_round(4, "cfo"), *expected_round(5, "ceo"),
    ]


def test_round_reports_carry_their_round_and_the_decision(board):
    board.run()
    reports = [e.report_data for e in board.log
               if not isinstance(e, str) and e.event_type == EventType.AGENT_REPORT_GENERATED]
    assert [r["round_number"] for r in reports] == [1, 2, 4, 5]
    assert reports[-1]["board_decision"]["summary"] == "Not yet."


def test_a_failed_agent_still_closes_its_round(board, monkeypatch):
    def fail(name, round_num):
        raise RuntimeError("model down")

    monkeypatch.setattr(board.orchestrator, "_call_agent", fail)
    board.run()
    kinds = [e.event_type for e in board.log]
    assert kinds.count(EventType.DELIBERATION_ROUND_STARTED) == 4
    assert kinds.count(EventType.DELIBERATION_ROUND_COMPLETED) == 4
