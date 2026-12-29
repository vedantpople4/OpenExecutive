"""CLI commands through the real Typer app, with no LLM.

Separate from test_cli.py because CI ignores that file. Every test runs in a
temp directory with its own config, memory, feedback, knowledge base and
decision log, so nothing touches the repo or ~/.openexec.
"""

import json
import re
from datetime import datetime
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from openexec import cli
from openexec.ai.client import AIClient
from openexec.ai.errors import OutputLimitReached
from openexec.decision_tracker import DecisionTracker
from openexec.feedback import FeedbackSystem
from openexec.knowledge_base import KnowledgeBase
from openexec.memory import MemorySystem

PROMPT = "Should we expand to Berlin?"


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENEXEC_SETTINGS_PATH", raising=False)
    # Computed from Path.home() at import, so changing $HOME would not help.
    monkeypatch.setattr(cli, "CONFIG_DIR", tmp_path / "home")
    monkeypatch.setattr(cli, "CONFIG_FILE", tmp_path / "home" / "config.json")
    monkeypatch.setattr(cli, "memory_system", MemorySystem(str(tmp_path / "memory")))
    monkeypatch.setattr(cli, "feedback_system", FeedbackSystem(str(tmp_path / "feedback")))
    monkeypatch.setattr(cli, "knowledge_base", KnowledgeBase(str(tmp_path / "kb")))
    monkeypatch.setattr(cli, "decision_tracker", DecisionTracker(str(tmp_path / "decisions")))
    monkeypatch.setattr(AIClient, "runtime_overrides", {})
    monkeypatch.setattr(cli.time, "sleep", lambda seconds: None)
    return tmp_path


def invoke(*args, input=None, code=0):
    """Run a command and return its output with Rich's line wrapping undone."""
    result = CliRunner().invoke(cli.app, list(args), input=input)
    assert result.exit_code == code, result.output
    return " ".join(result.output.split())


def results(summary="Expand carefully.", score=0.8, risks=("Hiring risk",), consensus=("Go",),
            dissent=("Too soon",)):
    return {
        "executive_summary": summary,
        "decision_point": "Expand or not",
        "overall_risk_assessment": list(risks),
        "synthesized_recommendations": ["[CFO] Start small"],
        "board_decision": {"summary": summary, "consensus_points": list(consensus),
                           "dissent_points": list(dissent)},
        "agent_reports": {"cfo": {
            "title": "CFO View", "summary": "Affordable", "alignment_score": score,
            "key_findings": ["Runway is 18 months"], "recommendations": ["Cap spend"],
            "risks": list(risks),
        }},
    }


def store_decision(root, timestamp, prompt=PROMPT, task="Open office", **kwargs):
    """Write a record directly, so that the test selects the timestamp."""
    path = root / "decisions" / f"decision_{timestamp}.json"
    path.write_text(json.dumps({
        "timestamp": timestamp, "prompt": prompt, "results": results(**kwargs),
        "action_items": [{"task": task, "priority": "HIGH", "owner": "CFO"}]}))
    log_path = root / "decisions" / "decision_log.json"
    log = json.loads(log_path.read_text()) if log_path.exists() else []
    log.append({"timestamp": timestamp, "prompt": prompt, "file_path": str(path)})
    log_path.write_text(json.dumps(log))


class TestConfig:
    def test_show_prints_defaults_when_no_file_exists(self):
        assert json.loads(invoke("config")) == cli.get_default_config()

    def test_init_writes_defaults(self):
        invoke("config", "init")
        assert json.loads(cli.CONFIG_FILE.read_text()) == cli.get_default_config()

    @pytest.mark.parametrize("answer, kept", [("n\n", True), ("y\n", False)])
    def test_init_asks_before_overwriting(self, answer, kept):
        cli.CONFIG_DIR.mkdir()
        cli.CONFIG_FILE.write_text('{"mine": 1}')
        invoke("config", "init", input=answer)
        assert (json.loads(cli.CONFIG_FILE.read_text()) == {"mine": 1}) is kept

    @pytest.mark.parametrize("raw, stored", [
        ("true", True), ("0.5", 0.5), ("report.md", "report.md")])
    def test_set_coerces_types_and_get_reads_back(self, raw, stored):
        invoke("config", "set", "new.nested.key", raw)
        assert json.loads(cli.CONFIG_FILE.read_text())["new"]["nested"]["key"] == stored
        assert f"new.nested.key = {stored}" in invoke("config", "get", "new.nested.key")

    def test_get_unknown_key(self):
        assert "Key 'no.such' not found" in invoke("config", "get", "no.such")

    @pytest.mark.parametrize("args, message", [
        (["set"], "Key required"), (["set", "k"], "Value required"),
        (["get"], "Key required"), (["bogus"], "Unknown action: bogus")])
    def test_bad_usage(self, args, message):
        assert message in invoke("config", *args, code=1)


class TestSetup:
    def test_default_mode(self, sandbox):
        invoke("setup", "--default")
        settings = json.loads((sandbox / "settings.json").read_text())
        assert settings["ai"]["model"] == "llama3"

    def test_interactive_answers_are_saved(self, sandbox):
        # No question about agents: no code reads that setting. Use run --agents.
        assert "Agents" not in invoke("setup", input="http://x/v1\nqwen\n0.1\n99\n")
        settings = json.loads((sandbox / "settings.json").read_text())
        assert settings == {"ai": {"base_url": "http://x/v1", "model": "qwen",
                                   "temperature": 0.1, "max_tokens": 99, "timeout": 120}}

    def test_blank_answers_keep_the_ai_defaults(self, sandbox):
        invoke("setup", input="\n" * 4)
        ai = json.loads((sandbox / "settings.json").read_text())["ai"]
        assert (ai["model"], ai["temperature"], ai["max_tokens"]) == ("llama3", 0.7, 4096)


class TestDecisionLog:
    @pytest.mark.parametrize("command, message", [
        (["history"], "No decisions stored yet"), (["register"], "No decisions stored yet"),
        (["review"], "No decisions stored yet"), (["search", "x"], "No results found")])
    def test_empty_log(self, command, message):
        assert message in invoke(*command)

    def test_history_is_newest_first_and_limited(self, sandbox):
        store_decision(sandbox, "20260101_000000", prompt="Oldest")
        store_decision(sandbox, "20260102_000000", prompt="Middle")
        store_decision(sandbox, "20260103_000000", prompt="Newest")
        out = invoke("history", "-n", "2")
        assert out.index("Newest") < out.index("Middle")
        assert "Oldest" not in out

    @pytest.mark.parametrize("command", [["history"], ["search", "x"], ["kb-search", "x"]])
    def test_limit_must_be_1_or_more(self, command):
        invoke(*command, "-n", "0", code=2)

    def test_a_placeholder_score_is_not_shown_as_a_score(self, sandbox):
        store_decision(sandbox, "20260101_000000", score=0.65)
        store_decision(sandbox, "20260102_000000", score=0.9)
        path = sandbox / "decisions" / "decision_20260101_000000.json"
        record = json.loads(path.read_text())
        record["results"]["agent_reports"]["cfo"]["is_fallback"] = True
        path.write_text(json.dumps(record))

        assert "CFO: no answer -> 0.90 (n/a)" in invoke("compare", "2", "1")
        assert "CFO: 0.90 (n=1)" in invoke("register")
        assert "CFO:no answer" in invoke("history")

    def test_no_scores_at_all(self, sandbox):
        store_decision(sandbox, "20260101_000000")
        path = sandbox / "decisions" / "decision_20260101_000000.json"
        record = json.loads(path.read_text())
        record["results"]["agent_reports"]["cfo"]["is_fallback"] = True
        path.write_text(json.dumps(record))

        assert "Agent alignment: no scores yet." in invoke("register")
        assert "CFO: no answer -> no answer (n/a)" in invoke("compare", "1", "1")
        record["results"]["agent_reports"] = {}
        path.write_text(json.dumps(record))
        assert "No scores to compare." in invoke("compare", "1", "1")

    def test_search_matches_prompt_or_verdict(self, sandbox):
        store_decision(sandbox, "20260101_000000", prompt="Berlin office")
        store_decision(sandbox, "20260102_000000", prompt="Hiring", summary="Look at BERLIN first")
        store_decision(sandbox, "20260103_000000", prompt="Pricing")
        out = invoke("search", "berlin")
        assert "(2 results)" in out
        assert "Pricing" not in out

    def test_search_memory_reads_memory_and_shows_the_id(self, sandbox):
        store_decision(sandbox, "20260101_000000", prompt="Berlin in the log")
        older = cli.memory_system.store_conversation("Berlin in memory", results())
        newer = cli.memory_system.store_conversation("Berlin again", results())
        out = invoke("search", "berlin", "--memory")
        assert "(2 results)" in out and "in the log" not in out
        assert out.index(newer) < out.index(older)
        assert older not in invoke("search", "berlin", "-m", "-n", "1")
        assert "in memory" not in invoke("search", "berlin")
        assert "No results found" in invoke("search", "tokyo", "-m")

    def test_search_rejects_memory_with_kb(self):
        assert "Use --memory or --kb, not both" in invoke("search", "x", "-m", "-k", code=1)

    def test_review_defaults_to_latest_and_accepts_a_reference(self, sandbox):
        store_decision(sandbox, "20260101_000000", summary="Old verdict")
        store_decision(sandbox, "20260102_000000", summary="New verdict")
        assert "Verdict: New verdict" in invoke("review")
        assert "Verdict: Old verdict" in invoke("review", "20260101_000000")

    @pytest.mark.parametrize("command", [["review", "nope"], ["compare", "1", "2"]])
    def test_unknown_reference_exits_1(self, command):
        assert "ERROR: No decision" in invoke(*command, code=1)

    def test_review_refuses_a_file_that_is_not_a_decision(self, sandbox):
        (sandbox / "board_report.md").write_text("# Report")
        assert "ERROR: No decision" in invoke("review", "board_report.md", code=1)

    def test_register_aggregates(self, sandbox):
        store_decision(sandbox, "20260101_000000", score=0.6)
        store_decision(sandbox, "20260201_000000", score=0.8)
        out = invoke("register")
        assert "Total decisions: 2" in out
        assert "Distinct prompts: 1" in out
        assert "2 HIGH priority" in out
        assert "x2 hiring risk" in out
        assert "CFO: 0.70 (n=2)" in out
        assert "202601: 1 decision(s)" in out

    def test_compare_reports_every_kind_of_change(self, sandbox):
        store_decision(sandbox, "20260101_000000", score=0.5, risks=["Old risk"],
                       consensus=["Old point"], dissent=["Old doubt"], task="Old task")
        store_decision(sandbox, "20260102_000000", score=0.75, risks=["New risk"],
                       consensus=["New point"], dissent=["New doubt"], task="New task")
        out = invoke("compare", "2", "1")
        assert "same prompt re-run" in out
        for word in ("point", "doubt", "risk"):
            assert f"+ New {word}" in out and f"- Old {word}" in out
        assert "New task" in out and "Old task" in out
        assert "CFO: 0.50 -> 0.75 (+0.25)" in out

    def test_compare_identical_results_lists_no_changes(self, sandbox):
        store_decision(sandbox, "20260101_000000", prompt="A")
        store_decision(sandbox, "20260102_000000", prompt="B")
        out = invoke("compare", "2", "1")
        assert "different prompts compared" in out
        assert "changes:" not in out


class TestFeedback:
    def rate(self, *extra, code=0):
        decision = cli.memory_system.store_conversation(PROMPT, results())
        return invoke("feedback", decision, "-a", "CFO", *extra, code=code)

    def test_direct_rating_shows_up_in_performance(self):
        self.rate("-r", "4", "-o", "it worked")
        self.rate("-r", "2", "-o", "it failed")
        assert "CFO Avg Rating: 3.0/5.0 # Ratings: 2 Success Rate: 1/2" in invoke("performance")
        assert "Recent (last 2): 3.0/5.0" in invoke("performance", "cfo")
        assert "No data for CTO" in invoke("performance", "cto")

    def test_unknown_decision_is_not_recorded(self):
        assert "Decision not found: nope" in invoke(
            "feedback", "nope", "-a", "cfo", "-r", "5", "-o", "ok", code=1)
        assert cli.feedback_system.feedback_log == []

    @pytest.mark.parametrize("ref", ["2", "20260101_000000"])
    def test_index_and_timestamp_open_the_same_run_as_review(self, sandbox, ref):
        # Both runs have the same prompt, and memory keeps only the last one.
        store_decision(sandbox, "20260101_000000", summary="Old verdict")
        store_decision(sandbox, "20260102_000000", summary="New verdict")
        cli.memory_system.store_conversation(PROMPT, results(summary="New verdict"))
        (sandbox / "settings.json").write_text('{"ai": {"base_url": "http://127.0.0.1:1/v1"}}')
        out = invoke("discuss", ref, input="")
        assert "20260101_000000 (2026-01-01)" in out and "Old verdict" in out
        invoke("feedback", ref, "-a", "cfo", "-r", "5", "-o", "ok")
        invoke("feedback", ref, input="5\nok\n")
        assert [e["decision_id"] for e in cli.feedback_system.feedback_log] == ["20260101_000000"] * 2

    def test_two_decisions_of_one_second_get_their_own_feedback(self, monkeypatch):
        monkeypatch.setattr("openexec.decision_tracker.datetime",
                            SimpleNamespace(now=lambda: datetime(2026, 1, 1)))
        for task in ("First", "Second"):
            run = results()
            run["agent_reports"]["cfo"]["recommendations"] = [f"{task} advice"]
            run["agent_reports"]["cto"] = {"recommendations": ["Placeholder"], "is_fallback": True}
            cli.decision_tracker.log_decision(PROMPT, run, [])
        for ref in ("20260101_000000", "20260101_000000_2", "2", "1"):
            assert "Placeholder" not in invoke("feedback", ref, input="5\nok\n")
        first, second = ("20260101_000000", "First advice"), ("20260101_000000_2", "Second advice")
        assert [(e["decision_id"], e["recommendation"]) for e in cli.feedback_system.feedback_log] == [
            first, second, first, second]

    def test_performance_without_data(self):
        assert "No performance data yet" in invoke("performance")

    @pytest.mark.parametrize("extra, message", [
        (["-r", "4"], "Use --agent, --rating and --outcome together"),
        (["-r", "6", "-o", "x"], "between 1 and 5")])
    def test_invalid_rating_is_not_recorded(self, extra, message):
        assert message in self.rate(*extra, code=1)
        assert cli.feedback_system.feedback_log == []

    @pytest.mark.parametrize("name", ["cfoo", "cfo,cto", " "])
    def test_unknown_agent_is_not_recorded(self, name):
        decision = cli.memory_system.store_conversation(PROMPT, results())
        out = invoke("feedback", decision, "-a", name, "-r", "5", "-o", "ok", code=1)
        assert f"Invalid agent name(s): {name.strip()}" in out
        assert "Valid agents:" in out and "risk_analyst" in out
        assert cli.feedback_system.feedback_log == []

    @pytest.mark.parametrize("name", ["CFO", " cfo ", "risk_analyst"])
    def test_agent_names_are_the_same_as_in_run(self, name):
        decision = cli.memory_system.store_conversation(PROMPT, results())
        invoke("feedback", decision, "-a", name, "-r", "5", "-o", "ok")
        entry, = cli.feedback_system.feedback_log
        assert entry["agent"] == name.strip().lower()

    @pytest.mark.parametrize("args", [["-r", "5", "-o", "ok"], ["-a", "", "-r", "5", "-o", "ok"]])
    def test_a_rating_without_an_agent_is_refused(self, args):
        decision = cli.memory_system.store_conversation(PROMPT, results())
        assert "Use --agent, --rating and --outcome together" in invoke("feedback", decision, *args, code=1)

    def test_interactive_rating(self):
        decision = cli.memory_system.store_conversation(PROMPT, results())
        out = invoke("feedback", decision, input="5\nit worked\n")
        assert "Feedback complete: 1 agent(s) rated" in out
        entry, = cli.feedback_system.feedback_log
        assert (entry["agent"], entry["rating"], entry["recommendation"]) == ("cfo", 5, "Cap spend")

    @pytest.mark.parametrize("answers", ["\n", "9\n", "abc\n", "4\n\n"],
                             ids=["skipped", "out-of-range", "not-a-number", "no-outcome"])
    def test_interactive_unusable_answers_record_nothing(self, answers):
        decision = cli.memory_system.store_conversation(PROMPT, results())
        assert "No feedback recorded." in invoke("feedback", decision, input=answers)
        assert cli.feedback_system.feedback_log == []

    def test_interactive_needs_a_stored_decision_with_agents(self):
        assert "Decision not found" in invoke("feedback", "nope", code=1)
        empty = cli.memory_system.store_conversation(PROMPT, {"agent_reports": {}})
        assert "No agent recommendations" in invoke("feedback", empty, code=1)

    def test_performance_finds_agents_rated_interactively(self):
        decision = cli.memory_system.store_conversation(PROMPT, results())
        invoke("feedback", decision, input="5\nit worked\n")
        self.rate("-r", "3", "-o", "it failed")
        assert "Average Rating: 4.0/5.0 Total Ratings: 2" in invoke("performance", "cfo")


class TestKnowledgeBase:
    @pytest.fixture
    def doc(self, sandbox):
        path = sandbox / "runway.md"
        path.write_text("Our runway is eighteen months. Burn is flat.")
        return str(path)

    def test_ingest_then_list_search_and_stats(self, doc):
        invoke("kb-ingest", doc, "-c", "finance")
        listing = invoke("kb-list")
        assert "(1 documents)" in listing and "category: finance" in listing
        assert "(0 documents)" in invoke("kb-list", "-c", "legal")
        for command in (["kb-search", "runway"], ["search", "runway", "--kb"]):
            out = invoke(*command)
            assert "(1 results)" in out and "eighteen months" in out
        assert "finance: 1 documents" in invoke("kb-categories")
        stats = invoke("kb-stats")
        assert "Documents: 1" in stats and "Categories: finance" in stats

    @pytest.mark.parametrize("command, message", [
        (["kb-list"], "kb-ingest <file> -c <category>"), (["kb-search", "x"], "No matches found"),
        (["search", "x", "--kb"], "No results found"), (["kb-categories"], "No categories yet"),
        (["kb-stats"], "Last Updated: Never")])
    def test_empty(self, command, message):
        assert message in invoke(*command)

    def test_ingest_errors_exit_1(self, sandbox):
        assert "File not found" in invoke("kb-ingest", "missing.md", code=1)
        (sandbox / "binary.md").write_bytes(b"\xff\xfe\xff")
        assert "ERROR: Failed" in invoke("kb-ingest", "binary.md", code=1)

    def test_list_docs_alias(self, doc):
        invoke("kb-ingest", doc)
        assert "(1 documents)" in invoke("list-docs")
        assert "(0 documents)" in invoke("list-docs", "-c", "legal")

    def test_ingest_alias(self, doc):
        invoke("ingest", doc, "-c", "finance")
        assert "category: finance" in invoke("kb-list")

    def test_custom_title_is_shown(self, doc):
        invoke("kb-ingest", doc, "-t", "Runway Plan")
        for command in (["kb-list"], ["kb-search", "runway"]):
            assert "Runway Plan" in invoke(*command)


class TestDemo:
    def test_narrates_and_writes_both_reports(self, sandbox):
        out = invoke("demo")
        assert "[Step 1]" in out and "[Step 6]" in out
        assert "Executive Board Simulation Report" in (sandbox / "demo_board_report.md").read_text()
        assert "<html" in (sandbox / "demo_board_report.html").read_text().lower()

    def test_flags_turn_off_steps_and_html(self, sandbox):
        assert "[Step 1]" not in invoke("demo", "--no-steps", "--no-html", "-o", "d.md")
        assert (sandbox / "d.md").exists()
        assert not (sandbox / "d.html").exists()

    def test_html_does_not_replace_a_report_without_md(self, sandbox):
        invoke("demo", "--no-steps", "-o", "d.txt")
        assert "<html" not in (sandbox / "d.txt").read_text()
        assert "<html" in (sandbox / "d.html").read_text()


class TestDryRun:
    def test_estimates_without_settings(self, sandbox):
        out = invoke("run", PROMPT, "--dry-run", "--research", "--agents", "ceo,cfo")
        assert "Active agents: ceo, cfo" in out
        assert "Estimated LLM calls:" in out and "Estimated time:" in out
        assert "Estimated cost" not in out
        assert "--research adds no extra LLM calls" in out

    def test_failed_calls_can_exceed_the_maximum(self, sandbox, monkeypatch):
        calls = []

        # One real report, because a run with none stops after the analysis.
        def fail_after_the_first_call(self, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                return {"title": "Real"}
            raise RuntimeError("model down")

        (sandbox / "settings.json").write_text("{}")
        monkeypatch.setattr(cli.registry, "_agents", {})
        monkeypatch.setattr(AIClient, "complete_json_with_retry", fail_after_the_first_call)
        invoke("run", PROMPT)
        out = invoke("run", PROMPT, "--dry-run")
        assert len(calls) > int(re.search(r"calls: \d+-(\d+)", out)[1])
        assert "Retries after a failed call or a bad reply add more calls" in out

    def test_price_from_config(self, sandbox):
        (sandbox / "c.json").write_text('{"estimate": {"price_per_call": 0.5}}')
        out = invoke("run", PROMPT, "--dry-run", "-c", "c.json")
        assert "Estimated cost: $" in out and "Estimated time" not in out

    def test_price_from_saved_settings(self):
        invoke("config", "set", "estimate.price_per_call", "0.5")
        assert "Estimated cost: $" in invoke("run", PROMPT, "--dry-run")

    def test_saved_settings_without_estimates_keep_the_default_time(self):
        cli.CONFIG_DIR.mkdir()
        cli.CONFIG_FILE.write_text('{"default_output": "x.md"}')
        assert "Estimated time" in invoke("run", PROMPT, "--dry-run")

    def test_free_model(self, sandbox):
        (sandbox / "c.json").write_text('{"estimate": {"price_per_call": 0, "seconds_per_call": 0}}')
        out = invoke("run", PROMPT, "--dry-run", "-c", "c.json")
        assert "Estimated LLM calls:" in out
        assert "Estimated cost" not in out and "Estimated time" not in out


@pytest.fixture
def simulation(sandbox, monkeypatch):
    """Replace the orchestrator, keeping everything `run` does around it."""
    (sandbox / "settings.json").write_text("{}")
    seen = SimpleNamespace(states=[], teams=[], error=None)

    class FakeOrchestrator:
        teams_enabled = False

        def __init__(self, registry, verbose=False):
            pass

        def set_event_store(self, store):
            pass

        def initialize(self, state):
            seen.states.append(state)
            seen.teams.append(self.teams_enabled)

        def run(self):
            if seen.error:
                raise seen.error
            return results()

    monkeypatch.setattr(cli, "Orchestrator", FakeOrchestrator)
    return seen


class TestRun:
    def test_reads_the_prompt_from_stdin(self, simulation):
        invoke("run", "-", input=PROMPT)
        assert simulation.states[0].core_prompt == PROMPT

    @pytest.mark.parametrize("args, message", [
        (["-"], "No input from stdin"), ([], "Prompt is required")])
    def test_missing_prompt(self, args, message):
        assert message in invoke("run", *args, input="", code=1)

    def test_missing_settings(self):
        assert "settings.json not found" in invoke("run", PROMPT, code=1)

    @pytest.mark.parametrize("command", [
        ["run", PROMPT, "-o", "r.md"], ["quick", PROMPT], ["batch", "p.txt"]])
    def test_model_down_is_an_error_and_replaces_nothing(self, sandbox, monkeypatch, command):
        # The real orchestrator and client run. Nothing listens on port 1, and
        # without max_retries 0 the client waits 3 seconds for each failed call.
        (sandbox / "settings.json").write_text(
            '{"ai": {"base_url": "http://127.0.0.1:1/v1", "max_retries": 0}}')
        (sandbox / "p.txt").write_text(PROMPT)
        # The registry keeps each agent, and its client, for the whole test session.
        monkeypatch.setattr(cli.registry, "_agents", {})
        earlier = cli.memory_system.store_conversation(PROMPT, results(summary="Good verdict"))
        (sandbox / "r.md").write_text("Good report")
        # A different run, which can still be in progress, wrote this file.
        events = sandbox / "memory" / "events"
        events.mkdir()
        (events / "other.json").write_text(PROMPT)

        out = invoke(*command, code=1)

        assert "Cause: OpenExec could not connect to the model server." in out
        assert "Next step:" in out and "Traceback" not in out
        assert (sandbox / "r.md").read_text() == "Good report"
        assert cli.memory_system.get_conversation(earlier)["executive_summary"] == "Good verdict"
        assert not list((sandbox / "decisions").iterdir())
        assert not list(sandbox.glob("quick_*")) and not list(sandbox.glob("batch_*"))
        assert [path.name for path in events.iterdir()] == ["other.json"]

    def test_a_model_failure_shows_each_cause_one_time(self, sandbox, monkeypatch):
        (sandbox / "settings.json").write_text("{}")
        monkeypatch.setattr(cli.registry, "_agents", {})
        errors = iter([OutputLimitReached(), ValueError("SECRET")])

        def fail(self, **kwargs):
            raise next(errors, OutputLimitReached())

        monkeypatch.setattr(AIClient, "complete_json_with_retry", fail)

        out = " ".join(invoke("run", PROMPT, code=1).split())

        assert out.count("Cause: The model reached its output limit") == 1
        assert out.count("Cause:") == 2 and "that it can use (ValueError)" in out
        assert "Next step:" in out and "SECRET" not in out

    @pytest.mark.parametrize("error, code", [(KeyboardInterrupt(), 130), (ValueError("broken"), 1)])
    def test_a_run_that_stops_early_leaves_no_question(self, sandbox, monkeypatch, error, code):
        (sandbox / "settings.json").write_text("{}")
        monkeypatch.setattr(cli.registry, "_agents", {})

        def stop(self):
            assert any(PROMPT in path.read_text() for path in (sandbox / "memory" / "events").iterdir())
            raise error

        monkeypatch.setattr(cli.Orchestrator, "run_analysis", stop)
        monkeypatch.setattr(AIClient, "complete_json_with_retry", lambda self, **kwargs: {"title": "Real"})
        invoke("run", PROMPT, code=code)
        assert not list((sandbox / "memory" / "events").iterdir())

    def test_some_placeholders_give_a_marked_report(self, sandbox, monkeypatch):
        (sandbox / "settings.json").write_text("{}")
        monkeypatch.setattr(cli.registry, "_agents", {})
        replies = iter([{"title": "Real", "summary": "Real view", "recommendations": ["Real step"]}])

        def reply(self, **kwargs):
            try:
                return next(replies)
            except StopIteration:
                raise RuntimeError("model down") from None

        monkeypatch.setattr(AIClient, "complete_json_with_retry", reply)
        invoke("run", PROMPT, "-o", "r.md")
        report = (sandbox / "r.md").read_text()
        assert "Data Integrity Warning" in report and "Real view" in report
        # `discuss` reads this record, so it must hold only the text of the model.
        conv, = cli.memory_system.search_memory(PROMPT)
        assert list(conv["agent_summaries"]) == ["ceo"]

    @pytest.mark.parametrize("command", [
        ["run", PROMPT, "-o", "no/r.md"], ["run", PROMPT, "-s", "no/s.md"],
        ["render", "1", "-o", "no/r.html"], ["demo", "-o", "no/r.md"]])
    def test_missing_output_directory(self, simulation, sandbox, command):
        store_decision(sandbox, "20260101_000000")
        assert "Output directory does not exist" in invoke(*command, code=1)
        assert simulation.states == []

    def test_options_reach_the_simulation(self, simulation, sandbox):
        (sandbox / "data").mkdir()
        (sandbox / "data" / "facts.md").write_text("facts")
        (sandbox / "data" / ".hidden").write_text("no")
        (sandbox / "data" / "bad.bin").write_bytes(b"\xff\xfe\xff")
        out = invoke("run", PROMPT, "--agents", "ceo,cfo", "-a", "budget = 1M", "-w", "cfo=0.5",
                     "--research-mix", "web=7,kb=3", "--seed", "7",
                     "--temperature", "0", "--teams")
        state, = simulation.states
        assert state.active_agents == ["ceo", "cfo"]
        assert state.assumptions == {"budget": "1M"}
        assert state.agent_weights["cfo"] == 0.5
        assert state.data_corpus == {"facts.md": "facts"}
        assert "Could not read bad.bin" in out
        assert state.research_cfg["enabled"] is True
        assert (state.research_cfg["web_search_weight"],
                state.research_cfg["knowledge_base_weight"]) == (7, 3)
        assert AIClient.runtime_overrides == {"seed": 7, "temperature_override": 0.0}
        assert simulation.teams == [True]

    @pytest.mark.parametrize("args, message", [
        (["-w", "bad=0.5"], "Invalid agent name"), (["-w", "cfo=x"], "Invalid weight value"),
        (["-w", "cfo=2"], "between 0.0 and 1.0"), (["-w", "cfo=-0.5"], "between 0.0 and 1.0"),
        (["-a", "foo"], "Invalid --assume value: 'foo'"), (["-a", "=5"], "Invalid --assume value"),
        (["-w", "cfo"], "Invalid --weight value: 'cfo'"),
        (["-a", "foo", "--dry-run"], "Invalid --assume value"),
        (["--research-mix", "web=x"], "Invalid research-mix value"),
        (["--research-mix", "web=-1"], "Invalid research-mix value"),
        (["--research-mix", "web=nan"], "Invalid research-mix value"),
        (["--research-mix", "web=inf"], "Invalid research-mix value"),
        (["--research-mix", "web=0,kb=0"], "must be more than 0"),
        (["--research-mix", "web=0.7,junk"], "Invalid --research-mix value: 'junk'"),
        (["--research-mix", ""], "Invalid --research-mix value: ''"),
        (["--research-mix", "junk", "--dry-run"], "Invalid --research-mix value"),
        (["--research-mix", "tv=1"], "Invalid research-mix key")])
    def test_invalid_options_stop_before_the_simulation(self, simulation, args, message):
        assert message in invoke("run", PROMPT, *args, code=1)
        assert simulation.states == []

    @pytest.mark.parametrize("args", [["-d", "missing"], ["--temperature", "-1"]])
    def test_option_values_out_of_range_stop_before_the_simulation(self, simulation, args):
        assert "Invalid value for" in invoke("run", PROMPT, *args, code=2)
        assert simulation.states == []

    def test_weights_come_from_feedback_after_three_ratings(self, simulation):
        for _ in range(3):
            cli.feedback_system.record_feedback("d", "CFO", "r", 4, "ok")
        for _ in range(2):
            cli.feedback_system.record_feedback("d", "CTO", "r", 1, "ok")
        assert "Feedback-derived weights: cfo=0.8" in invoke("run", PROMPT)
        assert simulation.states[0].agent_weights["cfo"] == 0.8

    @pytest.mark.parametrize("fmt", ["json", "csv", "checklist"])
    def test_export_and_summary_files(self, simulation, sandbox, fmt):
        invoke("run", PROMPT, "-o", "r.md", "-s", "s.md", "-e", fmt)
        assert "Start small" in (sandbox / f"r_actions.{fmt}").read_text()
        assert (sandbox / "s.md").read_text()

    @pytest.mark.parametrize("ext", ["md", "txt", "json", "csv"])
    def test_extra_files_do_not_replace_the_report(self, simulation, sandbox, ext):
        (sandbox / "c.json").write_text('{"auto_summary": true}')
        invoke("run", PROMPT, "-o", f"r.{ext}", "-e", "csv", "--html", "-c", "c.json")
        report = (sandbox / f"r.{ext}").read_text()
        assert report.startswith("# Executive Board Simulation Report")
        for name in ("r.html", "r_summary.md", "r_actions.csv"):
            assert (sandbox / name).exists()

    @pytest.mark.parametrize("command", [["run", PROMPT, "--html"], ["demo"]])
    @pytest.mark.parametrize("name", ["r.html", "r.HTML"])
    def test_html_does_not_replace_a_report_with_the_same_name(self, simulation, sandbox, command, name):
        assert "Use -o r.md" in invoke(*command, "-o", name, code=1)
        assert not (sandbox / name).exists()
        assert simulation.states == []

    def test_unknown_export_format_stops_before_the_simulation(self, simulation):
        assert "Unknown export format: pdf" in invoke("run", PROMPT, "-e", "pdf", code=1)
        assert simulation.states == []

    def test_config_file_supplies_defaults(self, simulation, sandbox):
        (sandbox / "c.json").write_text('{"default_output": "mine.md", "auto_summary": true}')
        invoke("run", PROMPT, "-c", "c.json")
        assert (sandbox / "mine.md").exists()
        assert (sandbox / "mine_summary.md").exists()
        assert "not found, using defaults" in invoke("run", PROMPT, "-c", "missing.json")

    def test_data_dir_comes_from_the_config_unless_the_option_is_set(self, simulation, sandbox):
        for name in ("corp", "other"):
            (sandbox / name).mkdir()
            (sandbox / name / f"{name}.md").write_text(name)
        (sandbox / "c.json").write_text('{"data_dir": "corp"}')
        invoke("run", PROMPT, "-c", "c.json")
        invoke("run", PROMPT, "-c", "c.json", "-d", "other")
        assert [list(s.data_corpus) for s in simulation.states] == [["corp.md"], ["other.md"]]

    def test_second_run_gets_context_from_the_first(self, simulation):
        invoke("run", PROMPT)
        assert "Loaded context from past decisions" in invoke("run", PROMPT)
        assert simulation.states[1].past_decisions_context
        invoke("run", PROMPT, "--no-memory")
        assert not simulation.states[2].past_decisions_context

    def test_simulation_failure_exits_1_and_logs_nothing(self, simulation, sandbox):
        simulation.error = RuntimeError("model down")
        assert "Simulation failed: model down" in invoke("run", PROMPT, code=1)
        assert not (sandbox / "decisions" / "decision_log.json").exists()

    @pytest.mark.parametrize("preset, teams, research, remembered", [
        ("default", False, False, 1), ("fast", False, False, 0), ("deep", True, True, 1)])
    def test_quick_presets(self, simulation, sandbox, preset, teams, research, remembered):
        invoke("quick", "Hire?", "-p", preset)
        assert (sandbox / "quick_decision.md").exists()
        assert simulation.teams == [teams]
        assert simulation.states[0].research_cfg["enabled"] is research
        assert len(cli.memory_system.get_conversation_history()) == remembered

    def test_quick_unknown_preset(self, simulation):
        assert "Unknown preset 'x'" in invoke("quick", "Hire?", "-p", "x", code=1)

    def test_batch_runs_each_non_blank_line(self, simulation, sandbox):
        (sandbox / "p.txt").write_text("Hire?\n\nFire?\n")
        assert "Batch complete: 2 simulations" in invoke("batch", "p.txt")
        assert [s.core_prompt for s in simulation.states] == ["Hire?", "Fire?"]
        assert len(list(sandbox.glob("batch_*.md"))) == 2

    def test_batch_continues_after_a_failed_simulation(self, simulation, sandbox):
        (sandbox / "p.txt").write_text("Hire?\nFire?\n")
        simulation.error = RuntimeError("model down")
        assert "ERROR: 2 of 2 simulations failed: 1, 2" in invoke("batch", "p.txt", code=1)
        assert len(simulation.states) == 2

    def test_batch_empty_file(self, sandbox):
        (sandbox / "p.txt").write_text("\n\n")
        assert "No prompts in file" in invoke("batch", "p.txt", code=1)


class TestDiscuss:
    @pytest.fixture
    def llm(self, sandbox, monkeypatch):
        (sandbox / "settings.json").write_text("{}")
        calls = []

        class FakeClient:
            def complete(self, question, system_prompt=None):
                calls.append((question, system_prompt))
                if question == "boom":
                    raise RuntimeError("model down")
                return "Because of runway."

        monkeypatch.setattr("openexec.ai.client.AIClient", FakeClient)
        return calls

    def test_answers_from_the_latest_decision_and_survives_errors(self, llm):
        cli.memory_system.store_conversation(PROMPT, results())
        out = invoke("discuss", input="boom\nWhy?\nexit\n")
        assert "ERROR: model down" in out
        assert "Assistant: Because of runway." in out
        assert [question for question, _ in llm] == ["boom", "Why?"]
        for fact in (PROMPT, "Runway is 18 months", "Cap spend", "Hiring risk"):
            assert fact in llm[1][1]

    def test_no_answer_at_all_exits_1(self, llm):
        cli.memory_system.store_conversation(PROMPT, results())
        assert "The model did not answer any question" in invoke("discuss", input="boom\n", code=1)

    def test_end_of_input_ends_the_session(self, llm):
        decision = cli.memory_system.store_conversation(PROMPT, results())
        invoke("discuss", decision, input="")
        assert llm == []

    def test_needs_a_decision(self):
        assert "Decision not found" in invoke("discuss", "nope", code=1)
        assert "No previous decisions found" in invoke("discuss", code=1)

    def test_needs_settings(self):
        cli.memory_system.store_conversation(PROMPT, results())
        assert "settings.json not found" in invoke("discuss", code=1)


@pytest.mark.parametrize("command", [["run", PROMPT], ["discuss"]])
def test_settings_path_comes_from_the_environment(simulation, sandbox, monkeypatch, command):
    cli.memory_system.store_conversation(PROMPT, results())
    monkeypatch.setenv("OPENEXEC_SETTINGS_PATH", "other.json")
    out = invoke(*command, code=1)  # ./settings.json exists, but the engine does not read it.
    assert "other.json not found" in out and "OPENEXEC_SETTINGS_PATH" in out
    (sandbox / "settings.json").rename(sandbox / "other.json")
    invoke(*command, input="")


@pytest.mark.parametrize("path, expected", [
    ("a.json", "json"), ("a.CSV", "csv"), ("a.md", "checklist"), ("a.txt", None)])
def test_detect_export_format(path, expected):
    assert cli.detect_export_format(path) == expected
