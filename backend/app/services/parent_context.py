"""What the board reads about the decision that a run continues.

Only the direct parent. Its own decision already includes what the board took
from the run before it.
"""

from typing import Any

from openexec.utils import sanitize_prompt

# Small local models have a small context window, and every phase repeats this
# text. The limits permit at most 2,000 characters of the parent, approximately
# 500 tokens.
QUESTION_LIMIT = 400
DECISION_LIMIT = 520
MAX_POINTS = 3
POINT_LIMIT = 180

# The CEO is last because the decision already gives the view of the CEO.
_EXECUTIVES = ("cfo", "cto", "cmo", "ceo")


def _clean(value: Any, limit: int) -> str:
    """The same filter as for a new question. It also puts the text on one line."""
    text = sanitize_prompt(value) if isinstance(value, str) else ""
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _points(value: Any) -> list[str]:
    """A model sometimes writes one string where the schema asks for a list."""
    items = value if isinstance(value, list) else [value]
    return [text for item in items if (text := _clean(item, POINT_LIMIT))][:MAX_POINTS]


def _latest_reports(parent: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The last real report of each executive. A placeholder is not a position."""
    rounds = parent.get("deliberation_rounds") or {}
    latest: dict[str, dict[str, Any]] = {}
    for reports in [parent.get("agent_reports") or {}, *(rounds[n] for n in sorted(rounds, key=int))]:
        latest.update(
            {
                name: report
                for name, report in reports.items()
                if report.get("summary") and not report.get("is_fallback")
            }
        )
    return latest


def parent_context(parent: dict[str, Any] | None) -> str:
    """Text for SimulationState.past_decisions_context, empty without a parent.

    A parent that failed, was stopped or still runs gives its question, the
    reports that it has, and the fact that there is no decision.
    """
    if parent is None:
        return ""
    decision = parent.get("board_decision") or {}
    latest = _latest_reports(parent)
    reports = [(name.upper(), latest[name]) for name in _EXECUTIVES if name in latest]

    # Not executive_summary: without a decision, it is a copy of the question.
    outcome = _clean(decision.get("summary"), DECISION_LIMIT) or _clean(
        "; ".join(_points(decision.get("final_priority_actions"))), DECISION_LIMIT
    )
    reasons = _points(decision.get("consensus_points")) or _points(
        [f"{name}: {report['summary']}" for name, report in reports]
    )
    disagreements = _points(
        _points(decision.get("dissent_points")) + _points(decision.get("dissenting_opinions"))
    ) or _points(
        [f"{name}: {text}" for name, report in reports for text in _points(report.get("conflicts"))]
    )

    lines = [
        "The question under review is a follow-up to this earlier decision of the board.",
        f"Earlier question: {_clean(parent.get('prompt'), QUESTION_LIMIT)}",
        f"Earlier decision: {outcome or 'The board did not make a decision.'}",
    ]
    for title, points in (("Main reasons", reasons), ("Main disagreements", disagreements)):
        if points:
            lines += [f"{title}:", *(f"- {point}" for point in points)]
    return "\n".join(lines)
