"""Fallback integrity: a failed model call must produce is_fallback=True and
those stub reports must be excluded from synthesized outputs downstream."""

import json
from unittest.mock import Mock, patch

from openexec.orchestrator import SimulationState
from openexec.agents.templates_base import AgentTemplate


class _Dummy(AgentTemplate):
    name = "ceo"
    role = "Chief Executive Officer"
    fallback_title = "Dummy Report"
    fallback_alignment = 0.5
    fallback_focus_areas = ["Vision"]
    fallback_recommendations = ["placeholder rec"]
    fallback_risks = ["placeholder risk"]

    def _fallback_summary(self, state):
        return "dummy summary"

    def _fallback_findings(self, state):
        return ["dummy finding"]


def _state():
    s = SimulationState(core_prompt="test", assumptions={})
    s.data_corpus = {}
    return s


def _agent_with_stub_client():
    """A _Dummy that always has an AI client to patch.

    AgentTemplate.__init__ swallows a missing settings.json and leaves
    `ai_client` unset, so these tests would otherwise only pass on a machine
    that happens to have a local LLM configured — and never in CI, where
    settings.json is gitignored. Stubbing the client keeps the test about
    fallback behavior rather than about config discovery.
    """
    agent = _Dummy()
    agent.ai_client = Mock()
    agent.system_prompt = "test system prompt"
    agent.use_ai = True
    return agent


class TestFallbackReporting:
    def test_failed_analysis_produces_fallback(self):
        agent = _agent_with_stub_client()
        with patch.object(agent.ai_client, "complete_json_with_retry",
                          side_effect=RuntimeError("LLM down")):
            report = agent.analyze(_state())
        assert report.is_fallback is True
        assert report.alignment_score == 0.5

    def test_successful_analysis_not_fallback(self):
        agent = _agent_with_stub_client()
        with patch.object(agent.ai_client, "complete_json_with_retry",
                          return_value={"title": "T", "summary": "S"}):
            report = agent.analyze(_state())
        assert report.is_fallback is False

    def test_fallback_excluded_from_synthesized_recommendations(self):
        from openexec.orchestrator import Orchestrator
        from openexec.agents.interface import AgentReport

        class _FailAgent(AgentTemplate):
            name = "ceo"
            role = "c"
            fallback_title = "t"
            def _fallback_summary(self, s): return "s"
            def _fallback_findings(self, s): return []

        orch = Orchestrator(Mock())
        state = _state()
        state.agent_outputs = {
            "ceo": _FailAgent()._build_fallback_report(state),
            "cfo": AgentReport(
                title="real", summary="s", key_findings=[],
                recommendations=["REAL ACTION"], risks=["r"], alignment_score=0.8,
            ),
        }
        orch.state = state
        recs = orch._synthesize_recommendations()
        assert not any("placeholder" in r for r in recs)
        assert any("REAL ACTION" in r for r in recs)

    def test_fallback_excluded_from_synthesized_risks(self):
        from openexec.orchestrator import Orchestrator
        from openexec.agents.interface import AgentReport

        class _FailAgent(AgentTemplate):
            name = "ceo"
            role = "c"
            fallback_title = "t"
            def _fallback_summary(self, s): return "s"
            def _fallback_findings(self, s): return []

        orch = Orchestrator(Mock())
        state = _state()
        state.agent_outputs = {
            "ceo": _FailAgent()._build_fallback_report(state),
            "cfo": AgentReport(
                title="real", summary="s", key_findings=[],
                recommendations=["r"], risks=["REAL RISK"], alignment_score=0.8,
            ),
        }
        orch.state = state
        risks = orch._synthesize_risks()
        assert not any("placeholder" in r for r in risks)
        assert any("REAL RISK" in r for r in risks)


def _record(reports):
    return {"timestamp": "20260101_000000", "prompt": "P", "action_items": [], "results": {"agent_reports": reports}}


class TestPlaceholderScores:
    """A score that no executive gave must never look like a real score."""

    CEO = {"title": "T", "summary": "S", "alignment_score": 0.75, "is_fallback": True}
    CFO = {"title": "T", "summary": "S", "alignment_score": 0.9, "is_fallback": False}
    OLD = {"title": "T", "summary": "S", "alignment_score": 0.4}  # Saved before is_fallback existed.

    def test_history_line(self):
        from openexec.compare import describe_decision

        text = describe_decision(_record({"ceo": self.CEO, "cfo": self.CFO, "cto": self.OLD, "cmo": {}}))
        assert "Alignment: CEO:no answer | CFO:0.90 | CMO:n/a | CTO:0.40" in text

    def test_compare_has_no_change_against_a_placeholder(self):
        from openexec.compare import diff_decisions

        old = _record({"ceo": self.CEO, "cfo": self.CFO})
        new = _record({"ceo": self.CFO, "cfo": self.OLD, "cto": self.CEO})
        assert diff_decisions(old, new)["agent_scores"] == [
            {"agent": "ceo", "old": None, "new": 0.9, "delta": None, "old_no_answer": True, "new_no_answer": False},
            {"agent": "cfo", "old": 0.9, "new": 0.4, "delta": -0.5, "old_no_answer": False, "new_no_answer": False},
            {"agent": "cto", "old": None, "new": None, "delta": None, "old_no_answer": False, "new_no_answer": True},
        ]

    def test_decision_log_and_register(self, tmp_path):
        from openexec.decision_tracker import DecisionTracker
        from openexec.register import build_register

        tracker = DecisionTracker(log_dir=str(tmp_path))
        tracker.log_decision("P", _record({"ceo": self.CEO, "cfo": self.CFO, "cmo": {}})["results"], [])
        tracker.log_decision("P", _record({"cfo": self.OLD})["results"], [])

        [entry, _] = json.loads(tracker.decision_log_file.read_text())
        summaries = entry["results_summary"]["agent_summaries"]
        assert {name: s["alignment_score"] for name, s in summaries.items()} == {"ceo": None, "cfo": 0.9, "cmo": None}
        assert build_register(str(tmp_path))["agent_alignment"] == {"cfo": {"mean": 0.65, "samples": 2}}

    def test_written_reports(self, tmp_path):
        from openexec.main import write_report
        from openexec.report_html import render_html_report
        from openexec.summary import generate_executive_summary

        results = {"agent_reports": {"ceo": self.CEO, "cfo": self.CFO}}
        write_report(results, str(tmp_path / "report.md"))
        report, page, summary = (tmp_path / "report.md").read_text(), render_html_report(results), \
            generate_executive_summary(results)
        assert "**Alignment Score:** no answer" in report and "0.90" in report
        assert "Alignment Score: no answer" in page and "0.90" in page
        assert "**CEO:** no answer" in summary and "**CFO:** 90%" in summary
        for text in (report, page, summary):
            assert "0.75" not in text and "75%" not in text and "Moderate confidence" not in text
