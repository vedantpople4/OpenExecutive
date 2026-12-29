from openexec.agents.interface import AgentReport
from openexec.cancellation import RunTimeLimitReached, is_cancelled, time_is_over, user_stopped
from openexec.event_store import EventStore
from openexec.grounding import check_report_grounding
from openexec.events import (
    Event, SimulationInitialized, InceptionStarted,
    InceptionCompleted, AnalysisStarted, AgentReportGenerated,
    AnalysisCompleted, DeliberationStarted, DeliberationCompleted, SynthesisStarted,
    SynthesisCompleted, ErrorOccurred, TeamAnalysisStarted, TeamAnalysisCompleted,
    SpecialistReportGenerated, AgentSpeaking
)
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable
import uuid


@dataclass
class SimulationState:
    """Current state of a simulation run."""

    simulation_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    core_prompt: str = ""
    data_corpus: Dict[str, str] = field(default_factory=dict)
    decision_point: str | None = None
    status: str = "idle"
    phase: str = ""
    agent_outputs: Dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    deliberation_round: int = 0
    challenges: Dict[str, list[str]] = field(default_factory=dict)
    deliberation_outputs: Dict[int, Dict[str, Any]] = field(default_factory=dict)
    board_summary: str = ""
    assumptions: Dict[str, str] = field(default_factory=dict)
    agent_weights: Dict[str, float] = field(default_factory=dict)  # agent_name -> weight (0.0-1.0)
    active_agents: list[str] = field(default_factory=list)  # Subset of agents to include in simulation
    past_decisions_context: str = ""  # Memory context from prior simulations (injected into prompts, never grounded)
    research_cfg: Dict[str, Any] = field(default_factory=lambda: {
        "enabled": False,
        "web_search_weight": 0.5,
        "knowledge_base_weight": 0.5,
        "max_context_chars": 3000,
    })  # Research mix: live web search vs. knowledge base, see openexec.research
    # Optional threading.Event attached by a caller that wants to stop the run
    # (see openexec.cancellation). Never set or read by openexec itself.
    cancel_event: Any = None


class ModelDidNotAnswer(Exception):
    """Every report is a placeholder. The user sees this message. `causes` is for the operator."""

    def __init__(self, reports: Iterable[AgentReport]) -> None:
        failures = [report.reasoning for report in reports]
        self.causes = list(dict.fromkeys(
            failure["failure_cause"] for failure in failures if failure.get("failure_cause")))
        # One cause that can go away is sufficient: the board needs only one real report.
        can_help = any(failure.get("retry_can_help", True) for failure in failures)
        super().__init__(
            "The AI model did not give a usable answer, so the board made no decision. "
            + ("Try again in a few minutes." if can_help else
               "A new try will not help until the site operator corrects the problem. "
               "Your question stays in your list of decisions.")
        )


UNEXPECTED_ERROR_MESSAGE = (
    "The server had an error, so the board made no decision. Try again in a few minutes."
)

# The text of any other error can quote the question or the provider.
ERRORS_FOR_THE_USER = (ModelDidNotAnswer, RunTimeLimitReached)


def message_for_the_user(error: Exception) -> str:
    return str(error) if isinstance(error, ERRORS_FOR_THE_USER) else UNEXPECTED_ERROR_MESSAGE


class Orchestrator:
    """Manages the multi-agent simulation workflow with Event Sourcing."""

    def __init__(self, registry, verbose: bool = False):
        self.registry = registry
        self.state: SimulationState | None = None
        self.event_store: EventStore | None = None
        self.verbose = verbose

    def set_event_store(self, event_store: EventStore) -> None:
        """Set the event store for this orchestrator.

        Args:
            event_store: The EventStore instance to use for event emission
        """
        self.event_store = event_store

    def _emit_event(self, event: Event) -> None:
        """Emit an event to the event store if one is configured.

        Args:
            event: The event to emit
        """
        if self.event_store and self.state:
            event.aggregate_id = self.state.simulation_id
            self.event_store.append(event)

    def initialize(self, state: SimulationState) -> None:
        """Initialize the simulation with briefing data."""
        self.state = state

        agent_names = list(self.registry.list_names())

        self._emit_event(SimulationInitialized(
            event_id=str(uuid.uuid4()),
            aggregate_id=state.simulation_id,
            core_prompt=state.core_prompt,
            decision_point=state.decision_point,
            agent_names=agent_names
        ))

        # Not on the server: its log would keep the question after a user deletes it.
        if self.verbose:
            print("Orchestrator Initialized.")
            print(f"Simulation Goal: {state.core_prompt}")
            print(f"Decision Point: {state.decision_point}")
            print("-" * 40)

    def run_inception(self) -> None:
        """Phase 1: Inception - Receive prompt and delegate tasks."""
        if not self.state:
            raise ValueError("Simulation not initialized.")

        self._emit_event(InceptionStarted(
            event_id=str(uuid.uuid4()),
            aggregate_id=self.state.simulation_id
        ))

        print("\n--- Phase 1: INCEPTION ---")

        ceo_report_dict = None
        if "ceo" in (self.state.active_agents or []):
            self._emit_event(AgentSpeaking(
                event_id=str(uuid.uuid4()),
                aggregate_id=self.state.simulation_id,
                agent_name="ceo"
            ))
            self._delegate_task(
                "ceo",
                state=self.state,
                phase="inception"
            )

            if "ceo" in self.state.agent_outputs:
                report = self.state.agent_outputs["ceo"]
                if hasattr(report, 'title'):
                    ceo_report_dict = {
                        "title": report.title,
                        "summary": report.summary,
                        "key_findings": report.key_findings,
                        "recommendations": report.recommendations,
                        "risks": report.risks,
                        "alignment_score": report.alignment_score,
                    }
                    self._emit_event(AgentReportGenerated(
                        event_id=str(uuid.uuid4()),
                        aggregate_id=self.state.simulation_id,
                        agent_name="ceo",
                        report_data={
                            **ceo_report_dict,
                            "is_fallback": getattr(report, "is_fallback", False),
                            "round_number": 0,
                        }
                    ))

        self._emit_event(InceptionCompleted(
            event_id=str(uuid.uuid4()),
            aggregate_id=self.state.simulation_id,
            ceo_report=ceo_report_dict
        ))

    def run_analysis(self) -> None:
        """Phase 2: Individual Research - Collect expert reports."""
        if not self.state:
            raise ValueError("Simulation not initialized.")

        self._emit_event(AnalysisStarted(
            event_id=str(uuid.uuid4()),
            aggregate_id=self.state.simulation_id
        ))

        print("\n--- Phase 2: ANALYSIS ---")
        # Filter agents by active_agents list
        agent_names = self.registry.list_names()
        if self.state.active_agents:
            agent_names = [n for n in agent_names if n in self.state.active_agents]

        reports: Dict[str, Any] = {}

        for name in agent_names:
            # break, not return, so the partial reports below still get stored
            # and AnalysisCompleted still fires.
            if is_cancelled(self.state):
                break
            if name == "ceo":
                continue
            print(f"Delegating analysis to {name}...")
            agent = self.registry.get(name)
            if agent:
                # No round_number: this fires during the analysis phase, so the
                # frontend attaches it to the phase card. The report below then
                # clears the indicator for this agent.
                self._emit_event(AgentSpeaking(
                    event_id=str(uuid.uuid4()),
                    aggregate_id=self.state.simulation_id,
                    agent_name=name
                ))
                report = agent.analyze(self.state)
                reports[name] = report

                self._emit_event(AgentReportGenerated(
                    event_id=str(uuid.uuid4()),
                    aggregate_id=self.state.simulation_id,
                    agent_name=name,
                    report_data={
                        "title": report.title,
                        "summary": report.summary,
                        "key_findings": report.key_findings,
                        "recommendations": report.recommendations,
                        "risks": report.risks,
                        "alignment_score": report.alignment_score,
                        "is_fallback": getattr(report, "is_fallback", False),
                    }
                ))

        self.state.agent_outputs.update(reports)
        self._emit_event(AnalysisCompleted(
            event_id=str(uuid.uuid4()),
            aggregate_id=self.state.simulation_id,
            reports_generated=list(reports.keys())
        ))

        print("\n--- Analysis Complete. Reports Collected ---")

    def run_deliberation(self) -> None:
        """Phase 3: Multi-round deliberation — board meeting workflow."""
        if not self.state or not self.registry.list_names():
            raise ValueError("Simulation not initialized or no agents registered.")

        from .orchestrator_deliberation import DeliberationOrchestrator

        self._emit_event(DeliberationStarted(
            event_id=str(uuid.uuid4()),
            aggregate_id=self.state.simulation_id
        ))

        print("\n--- Phase 3: DELIBERATION ---")
        delib = DeliberationOrchestrator(
            self.state, self.registry, verbose=self.verbose, emit=self._emit_event
        )

        delib.run_deliberation()

        # The rounds emitted their own events as they ran. Round 0 is the
        # Phase-2 blind-report seed, not a real round.
        actual_rounds = sorted(
            r for r in self.state.deliberation_outputs if r != 0
        )

        self._emit_event(DeliberationCompleted(
            event_id=str(uuid.uuid4()),
            aggregate_id=self.state.simulation_id,
            total_rounds=actual_rounds[-1] if actual_rounds else 0
        ))

        print("\n--- Deliberation Rounds Complete ---")

    def run_synthesis(self) -> Dict[str, Any]:
        """Phase 4: Synthesis - Draft the final document."""
        if not self.state or not self.state.agent_outputs:
            raise ValueError("Simulation is incomplete. Cannot synthesize without agent reports.")

        self._emit_event(SynthesisStarted(
            event_id=str(uuid.uuid4()),
            aggregate_id=self.state.simulation_id
        ))

        print("\n--- Phase 4: SYNTHESIS ---")

        # Build executive summary from CEO synthesis if available
        ceo_r5 = self.state.deliberation_outputs.get(5, {}).get("ceo")
        board_summary = None
        if ceo_r5 and hasattr(ceo_r5, "board_decision") and ceo_r5.board_decision:
            board_summary = ceo_r5.board_decision.get("summary", "")
        elif ceo_r5 and isinstance(ceo_r5, dict):
            bd = ceo_r5.get("board_decision", {})
            if isinstance(bd, dict):
                board_summary = bd.get("summary", "")
        executive_summary = board_summary or self.state.core_prompt

        final_report: Dict[str, Any] = {
            "simulation_id": self.state.simulation_id,
            "executive_summary": executive_summary,
            "decision_point": self.state.decision_point,
            "agent_reports": {},
            "fallback_warnings": [],
            "data_sources": {
                "sources_accessed": [],
                "sources_failed": [],
                "all_available_sources": [],
                "access_success_rate": 0.0,
                "timestamp": ""
            }
        }

        all_sources_accessed = set()
        all_sources_failed = set()
        all_available_sources = set()
        data_timestamps = []

        for name, report in self.state.agent_outputs.items():
            print(f"Synthesizing {name}'s view...")
            report_dict: Dict[str, Any] = {
                "title": report.title,
                "summary": report.summary,
                "key_findings": report.key_findings,
                "recommendations": report.recommendations,
                "risks": report.risks,
                "alignment_score": report.alignment_score,
                "is_fallback": getattr(report, 'is_fallback', False),
            }
            role_specific = report.get_role_specific_fields()
            if role_specific:
                report_dict.update(role_specific)

            grounding = check_report_grounding(report_dict, self.state.data_corpus)
            if grounding:
                report_dict["grounding"] = grounding

            # NOTE: Keep individual agent reports as Phase-2 (analysis) outputs.
            # Deliberation outputs live in `deliberation_rounds` for transcript.
            final_report["agent_reports"][name] = report_dict

            if getattr(report, 'is_fallback', False):
                final_report["fallback_warnings"].append(f"{name.upper()} (Phase 2 Analysis)")

            if (hasattr(report, 'reasoning')
                    and isinstance(report.reasoning, dict)
                    and report.reasoning
                    and report.reasoning.get('real_time_data_used')):
                if 'sources_accessed' in report.reasoning:
                    all_sources_accessed.update(report.reasoning['sources_accessed'])
                if 'sources_failed' in report.reasoning:
                    all_sources_failed.update(report.reasoning['sources_failed'])
                if 'all_available_sources' in report.reasoning:
                    all_available_sources.update(report.reasoning['all_available_sources'])
                if 'data_timestamp' in report.reasoning:
                    data_timestamps.append(report.reasoning['data_timestamp'])

        # Track data corpus sources (loaded from data/ directory in main.py)
        if self.state.data_corpus:
            for filename in self.state.data_corpus.keys():
                all_available_sources.add(filename)
                all_sources_accessed.add(filename)

        # Research sources actually fetched by --research (real URLs/KB docs,
        # not the LLM self-reported sources_accessed above). build_research_context
        # is memoized per (query, weights), so this is a cache hit, not a new fetch.
        research_sources_consulted: list[str] = []
        if self.state.research_cfg.get("enabled"):
            from openexec.research import build_research_context
            _, research_metadata = build_research_context(self.state.core_prompt, self.state.research_cfg)
            research_sources_consulted = research_metadata.get("research_sources", [])

        ceo_r5 = self.state.deliberation_outputs.get(5, {}).get("ceo")
        if ceo_r5 and hasattr(ceo_r5, "board_decision") and ceo_r5.board_decision:
            final_report["board_decision"] = ceo_r5.board_decision

        if self.state.deliberation_outputs:
            final_report["deliberation_rounds"] = {}
            for rnd, outputs in self.state.deliberation_outputs.items():
                if rnd == 0:
                    continue
                final_report["deliberation_rounds"][rnd] = {
                    name: self._report_to_dict(report)
                    for name, report in outputs.items()
                    if isinstance(report, AgentReport)
                }
                for name, report in outputs.items():
                    if isinstance(report, AgentReport) and getattr(report, 'is_fallback', False):
                        final_report["fallback_warnings"].append(f"{name.upper()} (Round {rnd})")

        final_report["synthesized_recommendations"] = self._synthesize_recommendations()
        final_report["overall_risk_assessment"] = self._synthesize_risks()

        final_report["data_sources"] = {
            "sources_accessed": list(all_sources_accessed),
            "sources_failed": list(all_sources_failed),
            "all_available_sources": list(all_available_sources),
            "access_success_rate": self._calculate_success_rate(all_sources_accessed, all_sources_failed),
            "timestamp": data_timestamps[0] if data_timestamps else "Unknown",
            "research_sources_consulted": research_sources_consulted,
        }

        self._emit_event(SynthesisCompleted(
            event_id=str(uuid.uuid4()),
            aggregate_id=self.state.simulation_id,
            final_report=final_report
        ))

        return final_report

    def _report_to_dict(self, report: AgentReport) -> Dict[str, Any]:
        """Convert an AgentReport to a JSON-serialisable dict."""
        return report.to_dict()

    def _calculate_success_rate(self, accessed: set, failed: set) -> float:
        """Calculate data access success rate."""
        total = len(accessed) + len(failed)
        if total == 0:
            return 0.0
        return len(accessed) / total

    def _synthesize_recommendations(self) -> list[str]:
        """Synthesize recommendations from all agents.

        Fallback stub reports are excluded — their recommendations are generic
        placeholders, not real analysis, and must not be presented as actionable.

        When agent_weights are set, recommendations from higher-weighted agents
        are tagged with priority indicators.
        """
        recommendations = []
        weights = self.state.agent_weights if hasattr(self.state, 'agent_weights') else {}

        for name, report in self.state.agent_outputs.items():
            if getattr(report, 'is_fallback', False):
                continue
            if hasattr(report, 'recommendations'):
                weight = weights.get(name.lower(), 1.0)  # Default weight is 1.0 if not specified
                for rec in report.recommendations:
                    if weight < 1.0:
                        # Add weight indicator for non-default weights
                        recommendations.append(f"[{name.upper()}][W:{weight:.1f}] {rec}")
                    else:
                        recommendations.append(f"[{name.upper()}] {rec}")
        return recommendations

    def _synthesize_risks(self) -> list[str]:
        """Synthesize risks from all agents.

        Fallback stub reports are excluded — their risks are generic
        placeholders, not real analysis, and must not be presented as actionable.

        When agent_weights are set, risks from higher-weighted agents
        are tagged with priority indicators.
        """
        risks = []
        weights = self.state.agent_weights if hasattr(self.state, 'agent_weights') else {}

        for name, report in self.state.agent_outputs.items():
            if getattr(report, 'is_fallback', False):
                continue
            if hasattr(report, 'risks'):
                weight = weights.get(name.lower(), 1.0)
                for risk in report.risks:
                    if weight < 1.0:
                        risks.append(f"[{name.upper()}][W:{weight:.1f}] {risk}")
                    else:
                        risks.append(f"[{name.upper()}] {risk}")
        return risks

    def run_team_deliberation(self) -> None:
        """Phase 2.5: Hierarchical Team Analysis.
        Sub-agents analyze prompt, then CXOs synthesize team-informed positions.
        """
        if not self.state:
            raise ValueError("Simulation not initialized.")

        from openexec.agents import TEAM_STRUCTURE

        print("\n--- Phase 2.5: TEAM DELIBERATION ---")

        # One event per run, not per CXO: the frontend dedupes by phase kind,
        # so per-CXO events would collapse into the same single card anyway.
        self._emit_event(TeamAnalysisStarted(
            event_id=str(uuid.uuid4()),
            aggregate_id=self.state.simulation_id
        ))

        for cxo_name, team_members in TEAM_STRUCTURE.items():
            if is_cancelled(self.state):
                break
            # Skip if CXO is not active
            if self.state.active_agents and cxo_name not in self.state.active_agents:
                continue

            print(f"Processing {cxo_name.upper()} team...")
            team_reports = {}

            # 1. Sub-agent Analysis
            for member_name in team_members:
                if is_cancelled(self.state):
                    break
                print(f"  -> {member_name} analyzing...")
                member = self.registry.get(member_name)
                if member:
                    self._emit_event(AgentSpeaking(
                        event_id=str(uuid.uuid4()),
                        aggregate_id=self.state.simulation_id,
                        agent_name=member_name
                    ))
                    report = member.analyze(self.state)
                    team_reports[member_name] = report
                    # Store as team_member output for audit/reporting
                    self.state.agent_outputs[f"team_{member_name}"] = report

                    self._emit_event(SpecialistReportGenerated(
                        event_id=str(uuid.uuid4()),
                        aggregate_id=self.state.simulation_id,
                        agent_name=member_name,
                        parent_cxo=cxo_name,
                        # Plain scalars/lists only -- an AgentReport object would
                        # not survive the backend's DynamoDB coercion. round_number
                        # 0 files this under the team phase, not a round.
                        report_data={
                            "title": report.title,
                            "summary": report.summary,
                            "key_findings": report.key_findings,
                            "recommendations": report.recommendations,
                            "risks": report.risks,
                            "alignment_score": report.alignment_score,
                            "is_fallback": report.is_fallback,
                            "round_number": 0,
                        }
                    ))

            # 2. CXO Synthesis -- checked separately so a cancel during the
            # member loop above doesn't still buy one more synthesis call.
            if is_cancelled(self.state):
                break
            cxo_agent = self.registry.get(cxo_name)
            if cxo_agent:
                print(f"  -> {cxo_name.upper()} synthesizing team position...")
                self._emit_event(AgentSpeaking(
                    event_id=str(uuid.uuid4()),
                    aggregate_id=self.state.simulation_id,
                    agent_name=cxo_name
                ))
                if hasattr(cxo_agent, "synthesize_team_position"):
                    synthesized_report = cxo_agent.synthesize_team_position(team_reports, self.state)
                else:
                    synthesized_report = cxo_agent.analyze(self.state)

                # A placeholder must not replace the real report of the analysis phase.
                earlier_report = self.state.agent_outputs.get(cxo_name)
                if synthesized_report.is_fallback and earlier_report and not earlier_report.is_fallback:
                    synthesized_report = earlier_report

                self.state.agent_outputs[cxo_name] = synthesized_report
                self._emit_event(AgentReportGenerated(
                    event_id=str(uuid.uuid4()),
                    aggregate_id=self.state.simulation_id,
                    agent_name=cxo_name,
                    report_data={
                        "title": synthesized_report.title,
                        "summary": synthesized_report.summary,
                        "key_findings": synthesized_report.key_findings,
                        "recommendations": synthesized_report.recommendations,
                        "risks": synthesized_report.risks,
                        "alignment_score": synthesized_report.alignment_score,
                        "is_fallback": synthesized_report.is_fallback,
                        "round_number": 0,
                    }
                ))

        # After the loop, so this still fires when cancellation breaks out early.
        self._emit_event(TeamAnalysisCompleted(
            event_id=str(uuid.uuid4()),
            aggregate_id=self.state.simulation_id
        ))

        print("\n--- Team Deliberation Complete. CXO positions updated. ---")

    def _delegate_task(self, agent_name: str, state, phase: str) -> None:
        """Helper to delegate a task."""
        agent = self.registry.get(agent_name)
        if not agent:
            raise ValueError(f"Agent '{agent_name}' not found in registry.")

        if phase == "inception":
            report = agent.analyze(state)
            self.state.agent_outputs[agent_name] = report
        elif phase == "analysis":
            report = agent.analyze(state)
            self.state.agent_outputs[agent_name] = report
        elif phase == "review":
            agent.review_others(self.state.agent_outputs)

    def run(self) -> Dict[str, Any]:
        """Executes the full simulation workflow."""
        if not self.state:
            raise ValueError("Orchestrator must be initialized before running.")

        print("\n===========================================")
        print("STARTING BOARD SIMULATION")
        print("===========================================")

        try:
            self.run_inception()
            self.run_analysis()
            reports = self.state.agent_outputs.values()
            if reports and not is_cancelled(self.state) and all(r.is_fallback for r in reports):
                # Each later phase waits for the same retries.
                raise ModelDidNotAnswer(reports)
            if getattr(self, 'teams_enabled', False) and not is_cancelled(self.state):
                self.run_team_deliberation()
            if not is_cancelled(self.state):
                self.run_deliberation()
            if time_is_over() and not user_stopped(self.state):
                raise RunTimeLimitReached()
            if is_cancelled(self.state) and not self.state.agent_outputs:
                # Cancelled before any agent reported: run_synthesis would raise
                # on empty agent_outputs, which would surface as a bogus failure.
                return {}
            final_results = self.run_synthesis()

            print("\n===========================================")
            print("SIMULATION COMPLETE")
            print("===========================================")

            return final_results
        except Exception as e:
            self._emit_event(ErrorOccurred(
                event_id=str(uuid.uuid4()),
                aggregate_id=self.state.simulation_id if self.state else "",
                error_message=message_for_the_user(e),
                phase=self.state.phase if self.state else "unknown"
            ))
            raise
