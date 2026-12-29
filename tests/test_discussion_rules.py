"""When the board stops its discussion. The real engine runs. Only the model is a fake."""

import json
from unittest.mock import Mock

import pytest

from openexec.agents import register_default_agents, registry
from openexec.agents.interface import AgentReport
from openexec.ai.ollama_provider import OllamaProvider
from openexec.estimate import estimate_llm_calls
from openexec.orchestrator import Orchestrator, SimulationState
from openexec.orchestrator_deliberation import DeliberationOrchestrator

TITLES = {
    "ceo": "Chief Executive Officer", "cfo": "Chief Financial Officer",
    "cto": "Chief Technology Officer", "cmo": "Chief Marketing Officer",
}
BOARD = list(TITLES)
SILENT = "silent"  # In the discussion only.
ABSENT = "absent"  # In each phase.
NO_SCORE = "no score"


@pytest.fixture
def run(monkeypatch, tmp_path):
    """Run a board. `answers` maps an executive to a score or to a word from above.
    The key None is for the specialists. Each agent that is not in `answers` gives 0.9."""
    (tmp_path / "settings.json").write_text("{}")
    monkeypatch.setenv("OPENEXEC_SETTINGS_PATH", str(tmp_path / "settings.json"))
    register_default_agents()
    # The registry keeps each agent, and its client, for the whole test session.
    monkeypatch.setattr(registry, "_agents", {})

    def start(answers=None, agents=BOARD, teams=False):
        calls, events = [], []

        def complete(self, prompt, system_prompt="", **kwargs):
            calls.append(prompt)
            in_discussion = "BOARD MEETING MODE" in system_prompt
            name = next((n for n, title in TITLES.items() if title in system_prompt[:300]), None)
            score = (answers or {}).get(name, 0.9)
            if score == ABSENT or (score == SILENT and in_discussion):
                raise RuntimeError
            if not in_discussion:
                score = 0.9
            return json.dumps({"title": "T", "summary": "S"} | ({} if score == NO_SCORE else {"alignment_score": score}))

        monkeypatch.setattr(OllamaProvider, "complete", complete)
        board = Orchestrator(registry)
        board.teams_enabled = teams
        board.set_event_store(Mock(append=events.append))
        board.initialize(SimulationState(core_prompt="Q", active_agents=list(agents)))
        rounds = board.run()["deliberation_rounds"]
        return rounds, len(calls), events

    return start


@pytest.mark.parametrize("answers, last_round, calls", [
    ({}, 3, 11),
    # From round 3, the engine asks a silent executive two times.
    ({"ceo": SILENT}, 3, 12),
    ({"cfo": SILENT}, 3, 11),
    ({"cto": SILENT}, 3, 11),
    # Only the CMO speaks in round 3, so without the CMO that round proves nothing.
    ({"cmo": SILENT}, 4, 17),
    ({"cmo": NO_SCORE}, 4, 15),
    ({"cmo": 0.3}, 4, 15),
    ({name: NO_SCORE for name in BOARD}, 4, 15),
])
def test_the_length_of_the_discussion(run, answers, last_round, calls):
    rounds, made, _ = run(answers)
    assert (max(r for r in rounds if r != 5), made) == (last_round, calls)


@pytest.mark.parametrize("value", [85, 1.5, True, float("inf")])
def test_a_value_that_is_not_a_score_does_not_stop_the_discussion(run, value):
    rounds, _, _ = run({"cmo": value})
    assert rounds[3]["cmo"]["alignment_score"] is None
    assert 4 in rounds


def _report(score=None, **fields):
    return AgentReport(title="T", alignment_score=score, **fields)


@pytest.mark.parametrize("reports, converged", [
    ([_report(0.9), _report(0.8)], True),
    ([_report(0.9), _report(0.7)], False),
    ([_report(0.9), _report(is_fallback=True)], True),
    ([_report(0.9), _report()], True),
    ([_report(is_fallback=True), _report()], False),
    # A conflict counts, also from an executive who gives no score.
    ([_report(0.9), _report(conflicts=["CFO vs CTO: cost"])], False),
])
def test_only_real_scores_and_conflicts_decide(reports, converged):
    state = SimulationState(active_agents=BOARD, deliberation_outputs={3: dict(zip(BOARD, reports))})
    assert DeliberationOrchestrator(state, Mock())._check_convergence(3) is converged


def _scores(value):
    """Each alignment score at any depth."""
    if isinstance(value, dict):
        found = [value["alignment_score"]] if "alignment_score" in value else []
        return found + [score for item in value.values() for score in _scores(item)]
    return []


def test_no_event_has_a_score_that_no_agent_gave(run):
    events = run({"ceo": ABSENT, None: ABSENT}, teams=True)[2]
    assert set(_scores({number: vars(event) for number, event in enumerate(events)})) == {0.9, None}


@pytest.mark.parametrize("teams", [False, True])
@pytest.mark.parametrize("agents", [
    BOARD, ["ceo"], ["cmo"], ["ceo", "cfo"], ["ceo", "cmo"], ["cfo", "cto"], ["cfo", "cmo"], ["ceo", "cfo", "cto"],
])
def test_the_estimate_is_the_real_number_of_calls(run, agents, teams):
    agree = run(agents=agents, teams=teams)[1]
    disagree = run({name: 0.1 for name in BOARD}, agents=agents, teams=teams)[1]
    assert estimate_llm_calls(agents, teams) == (agree, disagree)
