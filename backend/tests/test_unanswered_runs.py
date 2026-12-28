"""A run that the model never answered is a failed run, not a completed decision.
These tests run the real engine and replace only the model."""

import json

from openexec.ai.ollama_provider import OllamaProvider


def _run(client, agents):
    run_id = client.post(
        "/decisions", json={"prompt": "Should we expand?", "agents": agents, "teamModeEnabled": True}
    ).json()["runId"]
    stream = client.get(f"/decisions/{run_id}/events").text
    events = [json.loads(line[len("data: "):]) for line in stream.splitlines() if line]
    return client.get(f"/decisions/{run_id}").json(), events


def test_a_run_with_only_placeholders_fails(client, monkeypatch, fresh_agents):
    def refuse(self, prompt, **kwargs):
        raise RuntimeError("provider text")

    monkeypatch.setattr(OllamaProvider, "complete", refuse)

    detail, events = _run(client, ["ceo", "cfo"])

    assert detail["status"] == "error"
    message = detail["error_message"]
    assert message
    assert "provider text" not in message
    assert "expand" not in message
    # A client stops at the first of these two events, so there must be only one.
    ends = [e for e in events if e["type"] in {"synthesis_completed", "error_occurred"}]
    assert [(e["type"], e.get("error_message")) for e in ends] == [("error_occurred", message)]
    [item] = client.get("/decisions").json()["items"]
    assert item["status"] == "error"
    assert client.get("/dashboard").json()["agent_alignment"] == {}


def test_a_run_with_one_real_round_report_completes(client, monkeypatch, fresh_agents):
    """All the analysis reports are placeholders, and the model answers only later."""

    def answer_the_last_round(self, prompt, **kwargs):
        if "ROUND 5" not in prompt:
            raise RuntimeError("provider text")
        return json.dumps({"title": "Go", "board_decision": {"summary": "Expand."}})

    monkeypatch.setattr(OllamaProvider, "complete", answer_the_last_round)

    detail, events = _run(client, ["ceo", "cfo"])

    assert detail["status"] == "completed"
    assert detail["board_decision"]["summary"] == "Expand."
    assert all(report["is_fallback"] for report in detail["agent_reports"].values())
    assert events[-1]["type"] == "synthesis_completed"
