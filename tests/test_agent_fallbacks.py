"""What each CXO says when the model is unavailable."""

from types import SimpleNamespace

import pytest

from openexec.agents.templates_ceo import CEOTemplate
from openexec.agents.templates_cfo import CFOTemplate
from openexec.agents.templates_cmo import CMOTemplate
from openexec.agents.templates_cto import CTOTemplate


@pytest.mark.parametrize("template", [CEOTemplate, CFOTemplate, CTOTemplate, CMOTemplate])
class TestFallbackText:
    def test_summary_names_the_decision(self, template):
        state = SimpleNamespace(core_prompt="Buy GPUs?", data_corpus={})
        assert "Buy GPUs?" in template()._fallback_summary(state)

    def test_findings_cite_every_file_without_dumping_it(self, template):
        state = SimpleNamespace(core_prompt="Buy GPUs?", data_corpus={
            "costs.md": "c" * 150, "team.md": "small team"})
        text = "\n".join(template()._fallback_findings(state))
        assert "costs.md" in text and "team.md" in text
        assert "c" * 101 not in text

    def test_findings_without_data_are_still_a_non_empty_list(self, template):
        state = SimpleNamespace(core_prompt="Buy GPUs?", data_corpus={})
        findings = template()._fallback_findings(state)
        assert findings and all(isinstance(f, str) and f for f in findings)
