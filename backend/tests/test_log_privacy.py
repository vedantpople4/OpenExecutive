"""The server log outlives a deleted decision, so it must not hold its text."""

import json

import pytest
from openexec.agents import register_default_agents, registry
from openexec.ai.client import AIClient
from openexec.ai.ollama_provider import OllamaProvider

from app import db

SECRET = "zebra-merger"


@pytest.mark.parametrize(
    "answer",
    [json.dumps({"summary": SECRET, "position": SECRET, "board_summary": SECRET}), f"I cannot answer about the {SECRET}."],
    ids=["valid answer", "answer that is not JSON"],
)
def test_a_run_prints_neither_the_question_nor_the_answer(
    client, monkeypatch, tmp_path, capfd, answer
):
    settings = tmp_path / "settings.json"
    settings.write_text('{"ai": {"model": "stub"}}')
    monkeypatch.setenv("OPENEXEC_SETTINGS_PATH", str(settings))
    # The app registers these at startup, and keeps the instances. Fresh ones here
    # read the settings above and do not reach other tests.
    monkeypatch.setattr(registry, "_agents", {})
    monkeypatch.setattr(registry, "_classes", {})
    register_default_agents()
    calls = []

    def complete(self, prompt, **kwargs):
        calls.append(prompt)
        return answer

    monkeypatch.setattr(OllamaProvider, "complete", complete)
    monkeypatch.setattr(AIClient, "_self_correct", lambda self, *a, **k: answer)

    response = client.post(
        "/decisions",
        json={"prompt": f"Approve the {SECRET}?", "agents": [], "teamModeEnabled": True},
    )

    assert response.status_code == 202
    assert any(SECRET in prompt for prompt in calls)
    with db.connection() as conn:
        status = conn.execute("SELECT status FROM decisions").fetchone()["status"]
    assert status == "completed"
    out, err = capfd.readouterr()
    assert "BOARD SIMULATION" in out
    assert ("Failed to parse" in out) == (not answer.startswith("{"))
    assert SECRET not in out + err
