#!/usr/bin/env python3
"""OpenExec CLI using Typer for clean, streamlined command structure."""

import sys
import json
import copy
import os
import time
from pathlib import Path
from typing import Optional, List, Dict, Any
import typer
from rich.console import Console

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

# Import OpenExec modules
from openexec.agents import register_default_agents, registry, DEFAULT_AGENTS
from openexec.ai.client import resolve_settings_path
from openexec.orchestrator import ModelDidNotAnswer, Orchestrator, SimulationState
from openexec.utils import extract_action_items, sanitize_prompt
from openexec.main import write_report
from openexec.decision_tracker import decision_tracker
from openexec.summary import write_executive_summary
from openexec.risk_analyzer import quantify_risks
from openexec.export import (
    export_action_items_json,
    export_action_items_csv,
    export_action_items_markdown
)
from openexec.memory import memory_system
from openexec.feedback import feedback_system
from openexec.knowledge_base import knowledge_base
from openexec.compare import load_decision, diff_decisions, list_decisions, describe_decision
from openexec.report_html import write_html_report
from openexec.register import build_register
from openexec.demo_fixture import demo_results

app = typer.Typer(
    name="openexec",
    help="OpenExec - Executive Board Simulation System",
    add_completion=True,
    no_args_is_help=True
)

# Plain text only: no color, no automatic highlighting, no markdown/markup
# interpretation. Structure is conveyed with ASCII separators (-> => ----)
# instead of styling, and text content is shown in full, never truncated.
console = Console(markup=False, highlight=False)

SEPARATOR = "-" * 60


def print_section(title: str, body: str = "") -> None:
    """Print a plain-text section: a title framed by separator lines."""
    console.print(SEPARATOR)
    console.print(title)
    console.print(SEPARATOR)
    if body:
        console.print(body)


# ==============================
# Config Management
# ==============================

CONFIG_DIR = Path.home() / ".openexec"
CONFIG_FILE = CONFIG_DIR / "config.json"


def ensure_config_dir():
    """Ensure config directory exists."""
    CONFIG_DIR.mkdir(exist_ok=True)


def load_config() -> Dict[str, Any]:
    """Load configuration from file."""
    ensure_config_dir()
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE, 'r') as f:
            return json.load(f)
    return get_default_config()


def get_default_config() -> Dict[str, Any]:
    """Get default configuration values."""
    return {
        "default_output": "board_report.md",
        "auto_summary": False,
        "export_format": None,
        "data_dir": "data",
        "memory": {
            "enabled": True,
            "context_injection": True
        },
        "feedback": {
            "store_automatically": True
        },
        "research": {
            "enabled": False,
            "web_search_weight": 0.5,
            "knowledge_base_weight": 0.5,
            "max_context_chars": 3000
        },
        "estimate": {
            "price_per_call": None,
            "seconds_per_call": 20
        }
    }


def save_config(config: Dict[str, Any]):
    """Save configuration to file."""
    ensure_config_dir()
    with open(CONFIG_FILE, 'w') as f:
        json.dump(config, f, indent=2)
    console.print(f"-> Configuration saved to {CONFIG_FILE}")


def set_nested_config(cfg: Dict[str, Any], dotted_key: str, raw_value: str) -> Any:
    """Set a (possibly dotted, e.g. 'ai.temperature') key in cfg, creating
    intermediate dicts as needed. Returns the coerced value that was stored.

    Values are parsed as JSON first (so 'true'/'false'/numbers round-trip as
    real types, matching get_default_config()'s nested bool/int/float values)
    and fall back to the raw string if that fails.
    """
    try:
        value: Any = json.loads(raw_value)
    except json.JSONDecodeError:
        value = raw_value

    parts = dotted_key.split(".")
    target = cfg
    for part in parts[:-1]:
        if not isinstance(target.get(part), dict):
            target[part] = {}
        target = target[part]
    target[parts[-1]] = value
    return value


def get_nested_config(cfg: Dict[str, Any], dotted_key: str) -> Any:
    """Get a (possibly dotted) key from cfg. Raises KeyError if any segment is missing."""
    target: Any = cfg
    for part in dotted_key.split("."):
        if not isinstance(target, dict) or part not in target:
            raise KeyError(dotted_key)
        target = target[part]
    return target


def detect_export_format(output_path: str) -> Optional[str]:
    """Auto-detect export format from output file extension."""
    ext = Path(output_path).suffix.lower()
    if ext == '.json':
        return 'json'
    elif ext == '.csv':
        return 'csv'
    elif ext in ['.md', '.markdown']:
        return 'checklist'
    return None


def require_output_dir(path: str) -> None:
    """Exit with a clear message if the folder of an output file does not exist."""
    output_dir = Path(path).parent
    if not output_dir.exists():
        console.print(f"ERROR: Output directory does not exist: {output_dir}")
        console.print(f"Create it with: mkdir -p {output_dir}")
        raise typer.Exit(1)


def refuse_html_report_name(path: str) -> None:
    """Exit if the HTML report would replace the Markdown report."""
    # lower(): x.HTML and x.html are the same file on macOS and Windows.
    if Path(path).suffix.lower() == ".html":
        console.print(f"ERROR: The Markdown report and the HTML report cannot both use the name {path}")
        console.print(f"Use -o {Path(path).with_suffix('.md')}. "
                      f"The HTML report then goes to {Path(path).with_suffix('.html')}.")
        raise typer.Exit(1)


def require_settings() -> None:
    """Exit with a clear message if the settings file that the engine reads does not exist."""
    settings_path = resolve_settings_path()
    if settings_path.exists():
        return
    console.print(f"ERROR: {settings_path} not found")
    if os.environ.get("OPENEXEC_SETTINGS_PATH"):
        # 'openexec setup' writes ./settings.json, which the engine does not read in this case.
        console.print("OPENEXEC_SETTINGS_PATH sets this path. Correct the variable or create the file.")
    else:
        console.print("\nNext step: Run 'openexec setup' to create configuration.")
        console.print("Or copy the template and edit it:")
        console.print("  cp settings.example.json settings.json")
        console.print(SEPARATOR)
        console.print('''{
  "ai": {
    "base_url": "http://localhost:11434/v1",
    "model": "llama3",
    "temperature": 0.7,
    "max_tokens": 4096,
    "provider": "openai_compatible"
  }
}''')
        console.print(SEPARATOR)
    raise typer.Exit(1)


def find_decision(ref: str) -> Dict[str, Any]:
    """Return the decision for a memory ID, or for a reference that 'review' accepts."""
    conv = memory_system.get_conversation(ref)
    if conv:
        return conv
    try:
        rec = load_decision(ref)
    except OSError:
        console.print(f"ERROR: Decision not found: {ref}")
        console.print("Use an index or timestamp from the decision log, or an ID from 'openexec search <text> --memory'.")
        raise typer.Exit(1)
    # Memory keeps only the last run of each prompt, so use the record itself.
    results, stamp = rec["results"], rec["timestamp"]
    return {
        "id": stamp,
        "timestamp": f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}",
        "prompt": rec["prompt"],
        "executive_summary": results.get("executive_summary", ""),
        "overall_risk_assessment": results.get("overall_risk_assessment", []),
        # As in memory: no placeholder text.
        "agent_summaries": {name: report for name, report in results.get("agent_reports", {}).items()
                            if not report.get("is_fallback")},
    }


def parse_active_agents(agents: Optional[str]) -> List[str]:
    """Parse and validate the --agents flag, returning the agent name list.

    Valid names are the 4 CXOs plus every --teams specialist. Raises
    typer.Exit with a clear message on unknown names (mirrors --weight's
    validation) so a typo'd --agents can't silently drop an agent the user
    believed would participate.
    """
    if not agents:
        return list(DEFAULT_AGENTS)
    return check_agent_names(agents.split(","))


def check_agent_names(names: List[str]) -> List[str]:
    """Return the names in the form that the registry uses, or exit if one is unknown."""
    from openexec.agents import TEAM_STRUCTURE
    requested = [a.strip().lower() for a in names]
    valid_agents = set(DEFAULT_AGENTS) | {m for members in TEAM_STRUCTURE.values() for m in members}
    invalid = [a for a in requested if a not in valid_agents]
    if invalid:
        console.print(f"ERROR: Invalid agent name(s): {', '.join(invalid)}")
        console.print(f"Valid agents: {', '.join(sorted(valid_agents))}")
        raise typer.Exit(1)
    return requested


MODEL_HELP = ("Next step: Make sure that the model server is running. Then check base_url, "
              "model and api_key in the AI settings.")


def print_model_failure(state: SimulationState) -> None:
    """Tell the user why the model wrote no report, and what to do."""
    causes = [report.reasoning.get("failure_cause") for report in state.agent_outputs.values()]
    console.print("\nERROR: The model did not write any report, so there is no decision.")
    console.print(f"Cause: {next(filter(None, causes), 'Unknown. Read the messages above.')}")
    console.print(MODEL_HELP)
    console.print("OpenExec did not save a report, a decision or a memory for this run.")


# ==============================
# Main Simulation Command
# ==============================

@app.command()
def run(
    prompt: Optional[str] = typer.Argument(
        None,
        help="Decision prompt (use '-' to read from stdin)"
    ),
    output: Optional[str] = typer.Option(
        None,
        "-o", "--output",
        help="Output report file (default: from config)"
    ),
    summary: Optional[str] = typer.Option(
        None,
        "-s", "--summary",
        help="Generate executive summary to this file"
    ),
    export: Optional[str] = typer.Option(
        None,
        "-e", "--export",
        help="Export action items: json, csv, checklist"
    ),
    html: bool = typer.Option(
        False,
        "--html",
        help="Also write a standalone board-ready HTML report"
    ),
    data_dir: Optional[Path] = typer.Option(
        None,
        "-d", "--data-dir",
        exists=True, file_okay=False,
        help="Data directory path (default: from config)"
    ),
    assume: Optional[List[str]] = typer.Option(
        None,
        "-a", "--assume",
        help="Counterfactual assumptions (format: key=value). Can be used multiple times."
    ),
    weight: Optional[List[str]] = typer.Option(
        None,
        "-w", "--weight",
        help="Agent weight for multi-objective optimization (format: agent=weight, e.g., cfo=0.5). Can be used multiple times."
    ),
    no_memory: bool = typer.Option(
        False,
        "--no-memory",
        help="Do not use past decisions, and do not store this run in memory"
    ),
    no_feedback: bool = typer.Option(
        False,
        "--no-feedback",
        help="Do not store this run in memory (past decisions are still used)"
    ),
    agents: Optional[str] = typer.Option(
        None,
        "--agents",
        help="Comma-separated list of agents to include (e.g., 'ceo,cmo'). defaults to all."
    ),
    teams: bool = typer.Option(
        False,
        "--teams",
        help="Enable hierarchical team deliberation (sub-agents report to CXOs)"
    ),
    research: bool = typer.Option(
        False,
        "--research",
        help="Ground every agent's analysis with live web search + knowledge base retrieval"
    ),
    research_mix: Optional[str] = typer.Option(
        None,
        "--research-mix",
        help="Weight ratio between web search and knowledge base (format: web=0.7,kb=0.3)"
    ),
    seed: Optional[int] = typer.Option(
        None,
        "--seed",
        help="Random seed for reproducible runs (requires provider support, e.g. LM Studio)"
    ),
    temperature: Optional[float] = typer.Option(
        None,
        "--temperature",
        min=0,
        help="Override sampling temperature for every agent call (e.g. 0.0 for max determinism)"
    ),
    verbose: bool = typer.Option(
        False,
        "-v", "--verbose",
        help="Stream full agent responses, scribe synthesis, and prompt sizes to stdout"
    ),
    config_override: Optional[Path] = typer.Option(
        None,
        "-c", "--config",
        help="Use specific config file"
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Print an estimated LLM call count and exit without running anything"
    )
):
    """
    Run an executive board simulation.

    Examples:

        openexec run "Should we invest in GPU infrastructure?"

        echo "Expand to Europe?" | openexec run -

        openexec run "Hire more engineers?" -o report.md -s summary.md -e csv

        openexec run "..." --data-dir ./company_data
    """
    _run_simulation(
        prompt=prompt,
        output=output,
        summary=summary,
        export=export,
        html=html,
        data_dir=data_dir,
        assume=assume,
        weight=weight,
        no_memory=no_memory,
        no_feedback=no_feedback,
        agents=agents,
        teams=teams,
        research=research,
        research_mix=research_mix,
        seed=seed,
        temperature=temperature,
        verbose=verbose,
        config_override=config_override,
        dry_run=dry_run,
    )


def _run_simulation(
    prompt: Optional[str],
    output: Optional[str] = None,
    summary: Optional[str] = None,
    export: Optional[str] = None,
    html: bool = False,
    data_dir: Optional[Path] = None,
    assume: Optional[List[str]] = None,
    weight: Optional[List[str]] = None,
    no_memory: bool = False,
    no_feedback: bool = False,
    agents: Optional[str] = None,
    teams: bool = False,
    research: bool = False,
    research_mix: Optional[str] = None,
    seed: Optional[int] = None,
    temperature: Optional[float] = None,
    verbose: bool = False,
    config_override: Optional[Path] = None,
    dry_run: bool = False,
):
    """
    Core simulation logic behind the `run` command.

    Plain Python defaults (not typer.Option) so it can be called directly —
    e.g. from `quick`/`batch` — without going through Typer's CLI parsing.
    Calling `run()` itself directly would bind every unspecified parameter to
    its raw typer.Option/ArgumentInfo object instead of a real default.
    """
    # Handle stdin
    if prompt == "-":
        console.print("Reading prompt from stdin...")
        prompt = sys.stdin.read().strip()
        if not prompt:
            console.print("ERROR: No input from stdin")
            raise typer.Exit(1)

    if not prompt:
        console.print("ERROR: Prompt is required")
        console.print("\nExamples:")
        console.print("  openexec run \"Should we buy GPUs?\"")
        console.print("  cat prompt.txt | openexec run -")
        raise typer.Exit(1)

    # Sanitize prompt to prevent prompt injection attacks
    prompt = sanitize_prompt(prompt)
    if not prompt:
        console.print("ERROR: Prompt was empty after sanitization")
        raise typer.Exit(1)

    for option, example, items in (
            ("--assume", "growth=5%", assume), ("--weight", "cfo=0.5", weight),
            ("--research-mix", "web=0.7,kb=0.3", None if research_mix is None else research_mix.split(","))):
        for item in items or []:
            key, equals, _ = item.partition("=")
            if not equals or not key.strip():
                console.print(f"ERROR: Invalid {option} value: {item!r}. Use key=value, for example {option} {example}")
                raise typer.Exit(1)

    if dry_run:
        # No settings.json, output dir, or state/orchestrator setup needed --
        # this is pure arithmetic over which agents/modes were requested.
        resolved_agents = parse_active_agents(agents)
        from openexec.estimate import estimate_llm_calls, estimate_cost, estimate_eta

        min_calls, max_calls = estimate_llm_calls(resolved_agents, teams)
        print_section("Dry Run -- No Simulation Executed", f"Decision: {prompt}")
        console.print(f"Active agents: {', '.join(resolved_agents)}")
        console.print(f"Teams: {teams}  |  Research: {research}")
        console.print(f"\nEstimated LLM calls: {min_calls}-{max_calls}")
        console.print(
            f"({max_calls} is the maximum only if each call gives a reply that "
            "OpenExec can use. Retries after a failed call or a bad reply add more "
            f"calls. {min_calls} is typical when the board agrees early, and a run "
            "can use fewer.)"
        )

        # Cost + ETA come from config (estimate block), not hardcoded
        cfg = {**get_default_config(), **load_config()}
        if config_override and config_override.exists():
            with open(config_override) as f:
                cfg.update(json.load(f))
        est = cfg.get("estimate", {})
        price = est.get("price_per_call")
        secs = est.get("seconds_per_call")
        lo, hi = estimate_cost(min_calls, price), estimate_cost(max_calls, price)
        if lo is not None:
            console.print(f"Estimated cost: ${lo:.4f}-${hi:.4f} "
                          f"(price_per_call=${price})")
        lo, hi = estimate_eta(min_calls, secs), estimate_eta(max_calls, secs)
        if lo is not None:
            console.print(f"Estimated time: {lo}-{hi}")
        if price is None:
            console.print(
                "Note: set 'estimate.price_per_call' in config to see cost. "
                "seconds_per_call defaults to 20s."
            )
        if research:
            console.print(
                "Note: --research adds no extra LLM calls (fetched once per "
                "simulation, cached), but does add one-time web-fetch latency."
            )
        raise typer.Exit(0)

    console.print("Starting Simulation...")

    # Load configuration
    if config_override:
        cfg = load_config() if config_override else get_default_config()
        if config_override.exists():
            with open(config_override) as f:
                cfg.update(json.load(f))
        else:
            console.print(f"WARNING: Config file {config_override} not found, using defaults")
    else:
        cfg = load_config()

    # Apply defaults from config
    output = output or cfg.get("default_output", "board_report.md")
    data_dir = data_dir or cfg.get("data_dir", "data")

    # Auto-detect export format if not specified but output has extension
    if not export:
        export = cfg.get("export_format") or detect_export_format(output)
    if export and export not in ("json", "csv", "checklist"):
        console.print(f"ERROR: Unknown export format: {export}")
        raise typer.Exit(1)

    # Auto-summary if enabled in config
    if cfg.get("auto_summary") and not summary:
        summary = str(Path(output).with_name(f"{Path(output).stem}_summary.md"))

    # Reproducibility overrides — applied at the provider level so they win
    # over the temperature hardcoded at each agent call site
    if seed is not None or temperature is not None:
        from openexec.ai.client import AIClient
        overrides: Dict[str, Any] = {}
        if seed is not None:
            overrides["seed"] = seed
        if temperature is not None:
            overrides["temperature_override"] = temperature
        AIClient.runtime_overrides = overrides
        parts = [f"seed={seed}" if seed is not None else "",
                 f"temperature={temperature}" if temperature is not None else ""]
        console.print(f"Reproducibility: {' '.join(p for p in parts if p)}")

    # Show banner
    print_section("OpenExec Simulation", f"Decision: {prompt}")

    # Validate settings
    require_settings()

    require_output_dir(output)
    if html:
        refuse_html_report_name(output)
    if summary:
        require_output_dir(summary)

    # Setup
    register_default_agents()
    state = SimulationState(
        core_prompt=prompt,
        decision_point=f"Decision required for: {prompt}",
        status="initialized"
    )

    # Set active agents if provided
    if agents:
        state.active_agents = parse_active_agents(agents)
        console.print(f"=> Targeted simulation: {', '.join(state.active_agents)}")
    else:
        # Default to the 4 CXOs. Team specialists (registered in the same
        # registry) are only analyzed via --teams's own Phase 2.5 loop, which
        # iterates TEAM_STRUCTURE directly -- they must not also be in
        # active_agents, or Phase 2 would analyze them a second, wasted time.
        state.active_agents = list(DEFAULT_AGENTS)

    # Parse assumptions
    if assume:
        for item in assume:
            key, value = item.split("=", 1)
            state.assumptions[key.strip()] = value.strip()
            console.print(f"=> Assumption: {key.strip()} = {value.strip()}")
        console.print("=> Counterfactual mode enabled")

    # Parse agent weights for multi-objective optimization
    VALID_AGENTS = {"ceo", "cfo", "cto", "cmo"}
    if weight:
        for item in weight:
            key, value = item.split("=", 1)
            agent = key.strip().lower()
            if agent not in VALID_AGENTS:
                console.print(f"ERROR: Invalid agent name '{agent}'. Valid agents: {', '.join(sorted(VALID_AGENTS))}")
                sys.exit(1)
            try:
                weight_val = float(value.strip())
                if 0.0 <= weight_val <= 1.0:
                    state.agent_weights[agent] = weight_val
                    console.print(f"=> Weight: {agent} = {weight_val}")
                else:
                    console.print(f"ERROR: Weight must be between 0.0 and 1.0: {item}")
                    sys.exit(1)
            except ValueError:
                console.print(f"ERROR: Invalid weight value: {item}")
                sys.exit(1)
        console.print("=> Multi-objective optimization enabled")

    # Close the feedback loop: when the user gave no explicit weights, derive
    # them from accumulated agent ratings (needs >= 3 ratings to count)
    if not weight:
        performance = feedback_system.get_all_agent_performance()
        derived_notices = []
        for agent_name, scores in performance.items():
            agent_key = agent_name.lower()
            if agent_key in VALID_AGENTS and scores.get("total_ratings", 0) >= 3:
                avg = scores["average_rating"]
                state.agent_weights[agent_key] = round(avg / 5.0, 2)
                derived_notices.append(f"{agent_key}={state.agent_weights[agent_key]} (avg {avg:.1f}/5)")
        if derived_notices:
            console.print(f"=> Feedback-derived weights: {', '.join(derived_notices)}")

    # Configure research mix (live web search vs. knowledge base)
    research_cfg = dict(cfg.get("research", {}))
    if research:
        research_cfg["enabled"] = True
    if research_mix:
        for item in research_mix.split(","):
            key, value = item.split("=", 1)
            key = key.strip().lower()
            try:
                weight_val = float(value.strip())
                if not 0 <= weight_val < float("inf"):  # Also false for "nan".
                    raise ValueError
            except ValueError:
                console.print(f"ERROR: Invalid research-mix value: {item}. Use a number that is 0 or more.")
                sys.exit(1)
            if key == "web":
                research_cfg["web_search_weight"] = weight_val
            elif key == "kb":
                research_cfg["knowledge_base_weight"] = weight_val
            else:
                console.print(f"ERROR: Invalid research-mix key '{key}'. Use 'web' or 'kb'.")
                sys.exit(1)
        if not any(research_cfg.get(k, 0.5) for k in ("web_search_weight", "knowledge_base_weight")):
            console.print("ERROR: Invalid research-mix: the web weight or the kb weight must be more than 0.")
            sys.exit(1)
        research_cfg["enabled"] = True
    state.research_cfg = research_cfg
    if research_cfg.get("enabled"):
        console.print(
            f"=> Research grounding enabled -- web:{research_cfg.get('web_search_weight', 0.5)} "
            f"/ kb:{research_cfg.get('knowledge_base_weight', 0.5)}"
        )

    # Load data corpus
    try:
        data_path = Path(data_dir)
        if data_path.exists() and data_path.is_dir():
            for file_path in data_path.glob("*"):
                if file_path.is_file() and not file_path.name.startswith('.'):
                    try:
                        content = file_path.read_text()
                        state.data_corpus[file_path.name] = content
                    except Exception as e:
                        console.print(f"WARNING: Could not read {file_path.name}: {e}")
    except Exception as e:
        console.print(f"WARNING: Could not access data directory: {e}")

    # Priority 3: Inject memory context
    memory_enabled = cfg.get("memory", {}).get("enabled", True) and not no_memory
    if memory_enabled and cfg.get("memory", {}).get("context_injection", True):
        memory_context = memory_system.get_memory_context(prompt)
        if memory_context:
            console.print("=> Loaded context from past decisions")
            state.past_decisions_context = memory_context

    # Run simulation
    from openexec.event_store import EventStore
    orchestrator = Orchestrator(registry, verbose=verbose)
    orchestrator.teams_enabled = teams
    # Priority 3: Store conversation. The event files are in the memory folder and hold the question too.
    store_in_memory = (memory_enabled and not no_feedback
                       and cfg.get("feedback", {}).get("store_automatically", True))
    events = EventStore(storage_path="memory/events/")
    if store_in_memory:
        orchestrator.set_event_store(events)

    try:
        try:
            orchestrator.initialize(state)
            final_results = orchestrator.run()
        except BaseException:  # Ctrl+C too: a run without a result must not leave the question.
            events.discard()
            raise

        if store_in_memory:
            memory_system.store_conversation(prompt, final_results)
            console.print("-> Stored in memory")

        # Quantify risks (Priority 2)
        final_results = quantify_risks(final_results)

        # Write report
        write_report(final_results, output)
        console.print(f"-> Report: {output}")

        # Write standalone HTML report
        if html:
            html_output = str(Path(output).with_suffix(".html"))
            write_html_report(final_results, html_output)
            console.print(f"-> HTML: {html_output}")

        # Extract action items
        action_items = extract_action_items(final_results)

        # Generate executive summary
        if summary:
            write_executive_summary(final_results, summary)
            console.print(f"-> Summary: {summary}")

        # Export action items
        if export:
            export_path = str(Path(output).with_name(f"{Path(output).stem}_actions.{export}"))
            if export == "json":
                export_action_items_json(action_items, export_path)
            elif export == "csv":
                export_action_items_csv(action_items, export_path)
            else:
                export_action_items_markdown(action_items, export_path)
            console.print(f"-> Exported: {export_path}")

        # Log decision
        decision_file = decision_tracker.log_decision(prompt, final_results, action_items)
        console.print(f"-> Logged: {Path(decision_file).name}")

        if not teams and not research:
            console.print("Tip: add --research (web+KB grounding) or --teams "
                          "(sub-agent deliberation) for deeper analysis.")

    except typer.Exit:
        raise
    except ModelDidNotAnswer:
        print_model_failure(state)
        raise typer.Exit(1)
    except Exception as e:
        console.print(f"\nERROR: Simulation failed: {e}")
        import traceback
        traceback.print_exc()
        raise typer.Exit(1)


# ==============================
# Setup Command
# ==============================

@app.command()
def setup(
    default: bool = typer.Option(False, "--default", help="Skip prompts and use default settings (non-interactive mode)")
):
    """Create or update settings.json for AI provider configuration."""
    if not default:
        console.print("OpenExec Setup Wizard\n")
        console.print("This will create a settings.json file in the current directory.")
        console.print("Press Enter to accept defaults or type your own values.\n")
    else:
        console.print("OpenExec Setup (non-interactive mode)\n")

    # Default settings
    defaults = {
        "ai": {
            "base_url": "http://localhost:11434/v1",
            "model": "llama3",
            "temperature": 0.7,
            "max_tokens": 4096,
            "timeout": 120
        }
    }

    if default:
        settings = copy.deepcopy(defaults)  # Deep copy
        console.print("Using default settings.")
    else:
        settings = {}
        # Ask for AI settings
        console.print("=== AI Provider Settings ===")
        console.print(f"Base URL (default: {defaults['ai']['base_url']}):")
        settings["ai"] = defaults["ai"].copy()
        url = console.input()
        if url.strip():
            settings["ai"]["base_url"] = url.strip()

        console.print(f"Model (default: {defaults['ai']['model']}):")
        model = console.input()
        if model.strip():
            settings["ai"]["model"] = model.strip()

        console.print(f"Temperature (default: {defaults['ai']['temperature']}):")
        temp = console.input()
        if temp.strip():
            settings["ai"]["temperature"] = float(temp)

        console.print(f"Max Tokens (default: {defaults['ai']['max_tokens']}):")
        tokens = console.input()
        if tokens.strip():
            settings["ai"]["max_tokens"] = int(tokens)

    # Save settings.json
    settings_path = Path("settings.json")
    with open(settings_path, "w") as f:
        json.dump(settings, f, indent=2)

    console.print(f"\n-> Settings saved to {settings_path}")
    console.print("\nNext step: Run 'openexec run \"Your decision here\"'")


# ==============================
# Interactive Discussion
# ==============================

@app.command()
def discuss(
    decision_id: Optional[str] = typer.Argument(
        None,
        help="Memory ID, timestamp, or 1-based index of the decision (default: most recent)"
    )
):
    """
    Start interactive discussion mode.

    Load a previous decision and ask follow-up questions against its
    stored context (prompt, agent recommendations, risks).
    """
    if decision_id:
        conv = find_decision(decision_id)
    else:
        history = memory_system.get_conversation_history(limit=1)
        if not history:
            console.print("No previous decisions found. Run 'openexec run \"...\"' first.")
            raise typer.Exit(1)
        conv = memory_system.get_conversation(history[0]["id"])

    require_settings()

    print_section(
        f"Discussing decision {conv['id']} ({conv['timestamp'][:10]})",
        f"{conv['prompt']}\n\n{conv.get('executive_summary', '')}"
    )

    context_lines = [
        "Decision context",
        f"Question: {conv['prompt']}",
        f"Executive summary: {conv.get('executive_summary', '')}",
    ]
    for agent_name, summary in conv.get("agent_summaries", {}).items():
        context_lines.append(f"\n{agent_name.upper()} -- {summary.get('title', '')}")
        for finding in summary.get("key_findings", []):
            context_lines.append(f"Finding: {finding}")
        for rec in summary.get("recommendations", []):
            context_lines.append(f"Recommendation: {rec}")
    if conv.get("overall_risk_assessment"):
        context_lines.append("\nRisks")
        for risk in conv["overall_risk_assessment"]:
            context_lines.append(f"{risk}")

    system_prompt = (
        "You are a board discussion assistant. Answer follow-up questions about the "
        "decision below using only the context provided. If the answer isn't in the "
        "context, say so. Be concise. Respond in plain text, with no markdown "
        "formatting (no **, ##, backticks, or bullet dashes).\n\n" + "\n".join(context_lines)
    )

    from openexec.ai.client import AIClient
    client = AIClient()

    console.print("\nAsk a question about this decision, or type 'exit' to quit.\n")
    failed = answered = False
    while True:
        try:
            question = console.input("You: ")
        except (EOFError, KeyboardInterrupt):
            console.print()
            break
        question = question.strip()
        if not question or question.lower() in {"exit", "quit"}:
            break
        try:
            answer = client.complete(question, system_prompt=system_prompt)
        except Exception as e:
            console.print(f"ERROR: {e}")
            failed = True
            continue
        answered = True
        console.print(f"Assistant: {answer}\n")

    if failed and not answered:
        console.print("ERROR: The model did not answer any question.")
        console.print(MODEL_HELP)
        raise typer.Exit(1)


# ==============================
# Memory Commands
# ==============================

@app.command()
def history(
    limit: int = typer.Option(
        10,
        "-n", "--limit",
        min=1,
        help="Number of entries to show"
    )
):
    """View recent decision history with verdicts, actions, and risks."""
    decisions = list_decisions(limit=limit)

    console.print(f"\nRecent Decisions ({len(decisions)})\n")

    if not decisions:
        console.print("No decisions stored yet. Run a simulation first.")
        return

    for i, decision in enumerate(decisions, 1):
        console.print(SEPARATOR)
        console.print(describe_decision(decision["record"], index=i, total=len(decisions)))
    console.print(SEPARATOR)
    console.print("\nUse 'openexec compare 2 1' to diff two runs, "
                  "or 'openexec review <ref>' to open one decision.")


@app.command()
def search(
    query: str = typer.Argument(..., help="Search query"),
    memory: bool = typer.Option(
        False,
        "-m", "--memory",
        help="Search memory (shows the IDs that 'discuss' and 'feedback' use)"
    ),
    kb: bool = typer.Option(False, "-k", "--kb", help="Search knowledge base"),
    limit: int = typer.Option(10, "-n", "--limit", min=1, help="Max results")
):
    """
    Search past decisions or knowledge base.

    By default searches stored decisions (prompt + verdict). Use --memory to
    search the runs in memory (prompt + verdict + recommendations), or --kb to
    search the knowledge base instead.
    """
    if memory and kb:
        console.print("ERROR: Use --memory or --kb, not both")
        raise typer.Exit(1)

    if memory:
        conversations = sorted(memory_system.search_memory(query),
                               key=lambda c: c["timestamp"], reverse=True)[:limit]
        console.print(f"\nMemory: {query} ({len(conversations)} results)\n")

        if not conversations:
            console.print("No results found.")
            return

        for conv in conversations:
            console.print(SEPARATOR)
            console.print(f"ID: {conv['id']} ({conv['timestamp'][:10]})")
            console.print(f"Prompt: {conv['prompt']}")
            console.print(f"Verdict: {conv['executive_summary']}")
        console.print(SEPARATOR)
        return

    if kb:
        # Search knowledge base
        results = knowledge_base.retrieve_relevant(query, limit=limit)
        console.print(f"\nKnowledge Base: {query} ({len(results)} results)\n")

        if not results:
            console.print("No results found.")
            return

        for result in results:
            console.print(SEPARATOR)
            console.print(f"{result['doc_title']} (score: {result['score']})")
            console.print(result['chunk'])
        console.print(SEPARATOR)
    else:
        # Search stored decisions: match prompt and verdict text.
        query_lower = query.lower()
        matches = [
            d for d in list_decisions(limit=None)
            if query_lower in d["prompt"].lower()
            or query_lower in (d["record"].get("results", {}).get("executive_summary", "") or "").lower()
        ][:limit]
        console.print(f"\nDecisions: {query} ({len(matches)} results)\n")

        if not matches:
            console.print("No results found.")
            return

        for i, match in enumerate(matches, 1):
            console.print(SEPARATOR)
            console.print(describe_decision(match["record"], index=i, total=len(matches)))
        console.print(SEPARATOR)


@app.command()
def register():
    """Show a dashboard of all stored decisions: counts, risks, alignment trends."""
    reg = build_register()

    console.print(SEPARATOR)
    console.print("DECISION REGISTER")
    console.print(SEPARATOR)

    if reg["total_decisions"] == 0:
        console.print("No decisions stored yet. Run a simulation first.")
        return

    console.print(f"Total decisions: {reg['total_decisions']}")
    console.print(f"Distinct prompts: {reg['distinct_prompts']}")
    console.print(f"Total action items: {reg['total_action_items']} "
                  f"({reg['high_priority_actions']} HIGH priority)")
    console.print("")

    if reg["top_risks"]:
        console.print("Top recurring risks:")
        for risk in reg["top_risks"]:
            console.print(f"  x{risk['count']}  {risk['text'][:90]}")
        console.print("")

    if reg["agent_alignment"]:
        console.print("Agent alignment (mean):")
        for agent, stats in reg["agent_alignment"].items():
            console.print(f"  {agent.upper()}: {stats['mean']:.2f} "
                          f"(n={stats['samples']})")
    else:
        console.print("Agent alignment: no scores yet.")
    console.print("")

    if reg["per_month"]:
        console.print("Activity by month:")
        for month in reg["per_month"]:
            console.print(f"  {month['month']}: {month['count']} decision(s)")
        console.print("")

    console.print(f"Most recent: {reg['most_recent']}")
    console.print(SEPARATOR)


# ==============================
# Performance & Feedback
# ==============================

@app.command()
def performance(
    agent: Optional[str] = typer.Argument(
        None,
        help="Agent name (CEO, CFO, CTO, CMO)"
    )
):
    """View agent performance metrics."""
    scores = feedback_system.get_all_agent_performance()

    if not scores:
        console.print("No performance data yet. Provide feedback to build metrics.")
        return

    if agent:
        agent = agent.upper()
        if agent not in scores:
            console.print(f"No data for {agent}")
            return

        s = scores[agent]
        console.print(f"\n{agent} Performance\n")
        console.print(f"Average Rating: {s['average_rating']:.1f}/5.0")
        console.print(f"Total Ratings: {s['total_ratings']}")
        console.print(f"Success Rate: {s['successful_outcomes']}/{s['total_feedback']}")

        if s.get("recent_performance"):
            recent_avg = sum(r["rating"] for r in s["recent_performance"]) / len(s["recent_performance"])
            console.print(f"Recent (last {len(s['recent_performance'])}): {recent_avg:.1f}/5.0")
    else:
        console.print("\nAgent Performance\n")

        for agent_name, s in sorted(scores.items()):
            console.print(SEPARATOR)
            console.print(f"{agent_name.upper()}")
            console.print(f"Avg Rating: {s['average_rating']:.1f}/5.0")
            console.print(f"# Ratings: {s['total_ratings']}")
            console.print(f"Success Rate: {s['successful_outcomes']}/{s['total_feedback']}")
        console.print(SEPARATOR)
        console.print("\nUse 'openexec performance <AGENT>' for details")


@app.command()
def feedback(
    decision_id: str = typer.Argument(..., help="Memory ID, timestamp, or 1-based index of the decision"),
    agent: Optional[str] = typer.Option(None, "-a", "--agent", help="Agent to rate (a name that 'run --agents' accepts)"),
    rating: Optional[int] = typer.Option(None, "-r", "--rating", help="Rating 1-5"),
    outcome: Optional[str] = typer.Option(None, "-o", "--outcome", help="What happened?")
):
    """
    Provide feedback on a decision's outcome.

    Pass --agent, --rating and --outcome to record a single rating directly.
    Omit all three to walk through every agent's recommendations interactively.
    """
    conv = find_decision(decision_id)

    if any(option is not None for option in (agent, rating, outcome)):
        if not agent or rating is None or not outcome:
            console.print("ERROR: Use --agent, --rating and --outcome together")
            raise typer.Exit(1)
        agent, = check_agent_names([agent])
        if not 1 <= rating <= 5:
            console.print("ERROR: --rating must be between 1 and 5")
            raise typer.Exit(1)
        feedback_id = feedback_system.record_feedback(
            decision_id=conv["id"],
            agent=agent,
            recommendation="(not captured -- pass --agent without a stored decision context)",
            rating=rating,
            outcome=outcome
        )
        console.print(f"-> Feedback recorded: {feedback_id}")
        return

    # Interactive mode: walk through each agent's stored recommendations
    agent_summaries = conv.get("agent_summaries", {})
    if not agent_summaries:
        console.print("No agent recommendations stored for this decision.")
        raise typer.Exit(1)

    console.print(f"\nFeedback for: {conv['prompt']}")
    console.print("Press Enter to skip an agent.\n")

    recorded = 0
    for agent_name, summary in agent_summaries.items():
        recs = summary.get("recommendations") or []
        console.print(SEPARATOR)
        console.print(f"{agent_name.upper()} -- {summary.get('title', '')}")
        for rec in recs:
            console.print(f"  -> {rec}")

        raw_rating = console.input("  Rating (1-5, blank to skip): ").strip()
        if not raw_rating:
            console.print()
            continue
        try:
            rating_val = int(raw_rating)
            if not 1 <= rating_val <= 5:
                raise ValueError
        except ValueError:
            console.print("  Invalid rating, skipping this agent.\n")
            continue

        outcome_val = console.input("  Outcome (what happened?): ").strip()
        if not outcome_val:
            console.print("  Outcome required, skipping this agent.\n")
            continue

        feedback_id = feedback_system.record_feedback(
            decision_id=conv["id"],
            agent=agent_name,
            recommendation=" | ".join(recs) if recs else "(no recommendations recorded)",
            rating=rating_val,
            outcome=outcome_val
        )
        console.print(f"  -> Recorded ({feedback_id})\n")
        recorded += 1

    console.print(SEPARATOR)
    if recorded:
        console.print(f"-> Feedback complete: {recorded} agent(s) rated")
    else:
        console.print("No feedback recorded.")


# ==============================
# Knowledge Base Commands
# ==============================

@app.command("list-docs", help="Alias for kb-list.")
@app.command("kb-list")
def kb_list(
    category: Optional[str] = typer.Option(None, "-c", "--category", help="Filter by category")
):
    """List knowledge base documents."""
    docs = knowledge_base.list_documents(category=category)

    console.print(f"\nKnowledge Base ({len(docs)} documents)\n")

    if not docs:
        console.print("No documents ingested yet.")
        console.print("Use: openexec kb-ingest <file> -c <category>")
        return

    for doc in docs:
        title = doc.get('title') or doc.get('filename', 'Unknown')
        size = f"{doc.get('size', 0):,}"
        console.print(SEPARATOR)
        console.print(f"{title}  =>  category: {doc['category']}  =>  size: {size}")
    console.print(SEPARATOR)


@app.command("ingest", help="Alias for kb-ingest.")
@app.command("kb-ingest")
def kb_ingest(
    file_path: str = typer.Argument(..., help="File to ingest"),
    category: str = typer.Option("general", "-c", "--category", help="Document category"),
    title: Optional[str] = typer.Option(None, "-t", "--title", help="Document title (defaults to filename)")
):
    """Ingest document into knowledge base."""
    path = Path(file_path)
    if not path.exists():
        console.print(f"ERROR: File not found: {file_path}")
        raise typer.Exit(1)

    # Use title if provided
    metadata = {"title": title} if title else None

    try:
        doc_id = knowledge_base.ingest_document(file_path, category, metadata)
        console.print(f"-> Ingested into '{category}': {doc_id}")
    except Exception as e:
        console.print(f"ERROR: Failed: {e}")
        raise typer.Exit(1)


@app.command("kb-search")
def kb_search(
    query: str = typer.Argument(..., help="Search query"),
    limit: int = typer.Option(5, "-n", "--limit", min=1, help="Max results"),
    category: Optional[str] = typer.Option(None, "-c", "--category", help="Filter by category")
):
    """Search knowledge base for relevant content."""
    results = knowledge_base.retrieve_relevant(query, category=category, limit=limit)

    console.print(f"\nKB Search: {query} ({len(results)} results)\n")

    if not results:
        console.print("No matches found.")
        return

    for result in results:
        console.print(SEPARATOR)
        console.print(f"{result['doc_title']} (score: {result['score']})")
        console.print(result['chunk'])
    console.print(SEPARATOR)


@app.command("kb-categories")
def kb_categories():
    """List all knowledge base categories."""
    categories = knowledge_base.list_categories()

    console.print("\nKnowledge Base Categories\n")

    if not categories:
        console.print("No categories yet.")
        return

    for cat in sorted(categories):
        count = len(knowledge_base.list_documents(category=cat))
        console.print(f"  -> {cat}: {count} documents")


@app.command("kb-stats")
def kb_stats():
    """Show knowledge base statistics."""
    stats = knowledge_base.get_kb_stats()

    console.print("\nKnowledge Base Statistics\n")
    console.print(f"Documents: {stats['total_documents']}")
    console.print(f"Chunks: {stats['total_chunks']}")
    console.print(f"Categories: {', '.join(stats['categories'])}")
    console.print(f"Last Updated: {stats['last_updated'][:19] if stats['last_updated'] else 'Never'}")


# ==============================
# Config Management
# ==============================

@app.command("config")
def config_command(
    action: str = typer.Argument("show", help="Action: show, init, set, get"),
    key: Optional[str] = typer.Argument(None, help="Configuration key"),
    value: Optional[str] = typer.Argument(None, help="Configuration value")
):
    """
    Manage configuration.

    Actions:

        show   - Show current configuration

        init   - Create default config file

        set    <key> <value> - Set a configuration value

        get    <key>         - Get a configuration value
    """

    if action == "show":
        cfg = load_config()
        console.print(json.dumps(cfg, indent=2))

    elif action == "init":
        if CONFIG_FILE.exists():
            if not typer.confirm(f"Config exists at {CONFIG_FILE}. Overwrite?"):
                return
        cfg = get_default_config()
        save_config(cfg)
        console.print(f"-> Created default config at {CONFIG_FILE}")
        console.print("\nEdit this file to customize defaults.")

    elif action == "set":
        if not key:
            console.print("ERROR: Key required for set action")
            raise typer.Exit(1)
        if not value:
            console.print("ERROR: Value required for set action")
            raise typer.Exit(1)

        cfg = load_config()
        coerced = set_nested_config(cfg, key, value)
        save_config(cfg)
        console.print(f"-> Set {key} = {coerced!r}")

    elif action == "get":
        if not key:
            console.print("ERROR: Key required for get action")
            raise typer.Exit(1)
        cfg = load_config()
        try:
            console.print(f"{key} = {get_nested_config(cfg, key)}")
        except KeyError:
            console.print(f"Key '{key}' not found in config")

    else:
        console.print(f"ERROR: Unknown action: {action}")
        console.print("Valid actions: show, init, set, get")
        raise typer.Exit(1)


# ==============================
# Shortcuts & Quick Actions
# ==============================

QUICK_PRESETS: Dict[str, Dict[str, Any]] = {
    "default": {},
    "fast": {"no_memory": True, "no_feedback": True},
    "deep": {"teams": True, "research": True},
}


@app.command("quick")
def quick(
    prompt: str = typer.Argument(..., help="Quick decision prompt"),
    preset: str = typer.Option(
        "default",
        "-p", "--preset",
        help=f"Preset configuration: {', '.join(QUICK_PRESETS)}"
    )
):
    """
    Quick simulation with a named preset.

    Presets:

        default - standard run

        fast    - do not use past decisions or store the run in memory

        deep    - enable --research and --teams for deeper analysis
    """
    if preset not in QUICK_PRESETS:
        console.print(
            f"ERROR: Unknown preset '{preset}'. "
            f"Valid presets: {', '.join(QUICK_PRESETS)}"
        )
        raise typer.Exit(1)

    console.print(f"=> Quick mode: {preset}")
    _run_simulation(
        prompt=prompt,
        output=f"quick_{Path(prompt).stem[:20] if len(prompt) > 20 else 'decision'}.md",
        **QUICK_PRESETS[preset]
    )


@app.command()
def compare(
    first: str = typer.Argument(..., help="Decision reference (file path, timestamp, or 1-based index)"),
    second: str = typer.Argument(..., help="Decision reference (file path, timestamp, or 1-based index)")
):
    """
    Compare two stored decision runs: verdict, consensus/dissent, action items,
    risks, and per-agent alignment deltas.

    References accept a decision file path, a timestamp like 20260731_175932,
    or a 1-based index into the decision log (1 = most recent). Give the older
    run first: the output shows the change from FIRST to SECOND.

    Examples:

        openexec compare 2 1          # two most recent runs

        openexec compare 20260701_100000 1
    """
    try:
        old = load_decision(first)
        new = load_decision(second)
    except FileNotFoundError as e:
        console.print(f"ERROR: {e}")
        raise typer.Exit(1)

    diff = diff_decisions(old, new)

    console.print(SEPARATOR)
    console.print("COMPARISON")
    console.print(SEPARATOR)
    console.print(f"Prompt: {new.get('prompt', '')}")
    if diff["same_prompt"]:
        console.print("NOTE: same prompt re-run (position change vs new data/assumptions)\n")
    else:
        console.print("NOTE: different prompts compared\n")

    console.print(f"Old summary: {diff['old_summary'][:200]}")
    console.print(f"New summary: {diff['new_summary'][:200]}")
    console.print("")

    if diff["consensus_added"] or diff["consensus_removed"]:
        console.print("Consensus changes:")
        for c in diff["consensus_added"]:
            console.print(f"  + {c}")
        for c in diff["consensus_removed"]:
            console.print(f"  - {c}")
        console.print("")

    if diff["dissent_added"] or diff["dissent_removed"]:
        console.print("Dissent changes:")
        for c in diff["dissent_added"]:
            console.print(f"  + {c}")
        for c in diff["dissent_removed"]:
            console.print(f"  - {c}")
        console.print("")

    if diff["actions_added"] or diff["actions_removed"]:
        console.print("Action item changes:")
        for a in diff["actions_added"]:
            console.print(f"  + {a[:120]}")
        for a in diff["actions_removed"]:
            console.print(f"  - {a[:120]}")
        console.print("")

    if diff["risks_added"] or diff["risks_removed"]:
        console.print("Risk changes:")
        for r in diff["risks_added"]:
            console.print(f"  + {r[:120]}")
        for r in diff["risks_removed"]:
            console.print(f"  - {r[:120]}")
        console.print("")

    console.print("Agent alignment deltas (new - old):")
    if not diff["agent_scores"]:
        console.print("  No scores to compare.")
    for s in diff["agent_scores"]:
        old_v, new_v = (
            "no answer" if s[f"{side}_no_answer"] else "n/a" if s[side] is None else f"{s[side]:.2f}"
            for side in ("old", "new"))
        delta = f"{s['delta']:+.2f}" if s["delta"] is not None else "n/a"
        console.print(f"  {s['agent'].upper()}: {old_v} -> {new_v} ({delta})")
    console.print(SEPARATOR)


def _demo_step(n: int, title: str, pause: bool) -> None:
    """One numbered step header in the fake, no-LLM demo trace."""
    console.print(f"\n[Step {n}] {title}")
    if pause:
        time.sleep(0.25)


def _demo_line(text: str, pause: bool) -> None:
    console.print(f"    -> {text}")
    if pause:
        time.sleep(0.15)


def _print_demo_steps(raw: Dict[str, Any], pause: bool) -> None:
    """Narrate the canned deliberation step by step -- same fixture data the
    report is built from, just walked in order instead of only rendered at
    the end. No LLM calls, no network calls; the only thing simulated here
    is the pacing (a few tenths of a second per line) so it reads like a
    live run instead of a wall of text dumped at once."""
    rounds = raw["deliberation_rounds"]

    _demo_step(1, "Board convenes -- CEO frames the decision", pause)
    r1 = rounds["1"]["ceo"]
    _demo_line(f"CEO speaking... \"{r1['summary']}\"", pause)

    _demo_step(2, "Round 2 -- CFO and CTO stake out positions", pause)
    for agent in ("cfo", "cto"):
        r2 = rounds["2"][agent]
        _demo_line(f"{agent.upper()} speaking... \"{r2['summary']}\"", pause)

    _demo_step(3, "Specialist analysis -- each executive's independent report", pause)
    for agent, report in raw["agent_reports"].items():
        _demo_line(f"{agent.upper()} analyzing... alignment {report['alignment_score']:.2f}", pause)

    _demo_step(4, "Round 5 -- CEO synthesizes the board decision", pause)
    r5 = rounds["5"]["ceo"]
    _demo_line(f"CEO synthesizing... \"{r5['summary']}\"", pause)

    _demo_step(5, "Board decision assembled", pause)
    bd = raw["board_decision"]
    _demo_line(
        f"{len(bd['consensus_points'])} consensus point(s), "
        f"{len(bd['dissent_points'])} dissent point(s), "
        f"{len(bd['final_priority_actions'])} action item(s)",
        pause,
    )

    _demo_step(6, "Writing reports", pause)


@app.command()
def demo(
    output: Optional[str] = typer.Option(None, "-o", "--output", help="Output report file"),
    html_out: bool = typer.Option(True, "--html/--no-html", help="Also write an HTML report"),
    steps: bool = typer.Option(True, "--steps/--no-steps",
                                help="Narrate the canned deliberation step by step (no LLM calls either way)"),
):
    """
    Run a canned demo simulation with no LLM required.

    Renders a realistic pre-recorded board decision through the exact same
    report + HTML pipeline as a real run, so investors and new users see the
    full artifact in seconds without installing or configuring a model.
    """
    from openexec.risk_analyzer import quantify_risks

    md_path = output or "demo_board_report.md"
    require_output_dir(md_path)
    if html_out:
        refuse_html_report_name(md_path)

    print_section("Demo Simulation (canned data, no LLM)",
                  "Decision: Should we build an internal platform or integrate with a partner?")

    raw = demo_results()
    if steps:
        _print_demo_steps(raw, pause=True)

    results = quantify_risks(raw)

    write_report(results, md_path)
    console.print(f"\n-> Report: {md_path}")

    if html_out:
        html_path = str(Path(md_path).with_suffix(".html"))
        write_html_report(results, html_path)
        console.print(f"-> HTML: {html_path}")

    console.print("\nDemo complete. Try 'openexec run \"Your question\" --html' "
                  "with your own model to get a real board decision.")


# ==============================
# Render Command
# ==============================
@app.command()
def render(
    decision_ref: str = typer.Argument("1", help="Decision reference (path, timestamp, or 1-based index)"),
    output: Optional[str] = typer.Option(None, "-o", "--output", help="Output HTML file (default: decision_<timestamp>.html)")
):
    """Render a stored decision as a standalone, board-ready HTML page."""
    try:
        rec = load_decision(decision_ref)
    except FileNotFoundError as e:
        console.print(f"ERROR: {e}")
        raise typer.Exit(1)

    out_path = output or f"decision_{rec.get('timestamp', decision_ref)}.html"
    require_output_dir(out_path)
    write_html_report(rec.get("results", {}), out_path)
    console.print(f"-> HTML report: {out_path}")


@app.command()
def review(
    decision_id: Optional[str] = typer.Argument(None, help="Decision ID to review")
):
    """Review a previous decision, showing its verdict, actions, and risks."""
    try:
        if decision_id:
            rec = load_decision(decision_id)
        else:
            decisions = list_decisions(limit=1)
            if not decisions:
                console.print("No decisions stored yet.")
                return
            rec = decisions[0]["record"]
    except FileNotFoundError as e:
        console.print(f"ERROR: {e}")
        raise typer.Exit(1)

    console.print(SEPARATOR)
    console.print(describe_decision(rec))
    console.print(SEPARATOR)


# ==============================
# Batch Operations (Basic)
# ==============================

@app.command()
def batch(
    file: typer.FileText = typer.Argument(..., help="File with prompts (one per line)")
):
    """Run multiple simulations from a file."""
    prompts = [line.strip() for line in file if line.strip()]

    if not prompts:
        console.print("ERROR: No prompts in file")
        raise typer.Exit(1)

    console.print(f"Running {len(prompts)} simulations")

    failed = []
    for i, prompt in enumerate(prompts, 1):
        console.print(f"\nSimulation {i}/{len(prompts)}")
        console.print(f"Prompt: {prompt}\n")
        try:
            _run_simulation(prompt=prompt, output=f"batch_{i}_{Path(prompt).stem[:20]}.md")
        except typer.Exit:
            failed.append(str(i))

    if failed:
        console.print(f"\nERROR: {len(failed)} of {len(prompts)} simulations failed: {', '.join(failed)}")
        raise typer.Exit(1)
    console.print(f"\n-> Batch complete: {len(prompts)} simulations")


# ==============================
# Main Entry Point
# ==============================

def main():
    """Main entry point."""
    # Ensure config directory exists
    ensure_config_dir()
    app()

if __name__ == "__main__":
    main()