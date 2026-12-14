"""Run tightly bounded live discovery and write only diagnostics under local-output/."""

import argparse
import json
from pathlib import Path
from uuid import uuid4

import httpx
from langchain_core.messages import ToolMessage
from langgraph.types import Command
from langsmith import tracing_context

from app.agents.discovery import DiscoveryNodes
from app.agents.graph import build_graph, new_thread
from app.agents.run_notes import capture_source_run
from app.core.config import load_settings
from app.core.exceptions import ConfigurationError
from app.core.llm import GroqPlanner, GroqToolSelector, build_chat_model
from app.providers.jooble import route_jooble


def verify(country: str, client: httpx.Client) -> dict:
    budget = 3 if country == "IN" else 1
    settings = load_settings().model_copy(update={
        "target_postings": 4, "max_provider_calls_per_run": budget,
        "max_tool_rounds_per_attempt": 2,
        "max_search_retries": 1 if country == "IN" else 0,
    })
    model = build_chat_model(settings)
    nodes = DiscoveryNodes(settings, GroqToolSelector(model), lambda code: route_jooble(settings, client, code))
    graph = build_graph(settings, GroqPlanner(model), discovery=nodes)
    config = new_thread()
    original = "Data Analyst, Bangalore" if country == "IN" else "Engineer, Texas"
    result = graph.invoke({"hiring_request": original}, config, version="v2")
    interrupted = bool(result.interrupts)
    preserved_thread = False
    if country == "US" and interrupted:
        before = graph.get_state(config).config["configurable"]["thread_id"]
        result = graph.invoke(Command(resume=["Mechanical Engineer, mid-level, full-time"]), config, version="v2")
        after = graph.get_state(config).config["configurable"]["thread_id"]
        preserved_thread = before == after and result.value["hiring_request"] == original
    state = result.value
    notes = capture_source_run(state)
    plan = state.get("search_plan")
    selected_calls = [
        message for message in state.get("tool_messages", []) if isinstance(message, ToolMessage)
    ]
    pages = [row for attempt in state.get("search_attempt_history", []) for row in attempt["pages"]]
    report = {
        "country": country, "http_budget": budget, "interrupted": interrupted,
        "resumed_original_thread": preserved_thread, "plan": plan.model_dump(mode="json") if plan else None,
        "still_waiting_for_clarification": bool(result.interrupts),
        "status": state["execution_status"], "reason": state.get("discovery_completion_reason"),
        "execution_errors": state["errors"],
        "warnings": state["warnings"],
        "provider_calls": state.get("provider_call_count", 0), "tool_rounds": state.get("tool_round_count", 0),
        "observed_model_tool_replies_in_last_attempt": len(selected_calls),
        "pages": [{field: row[field] for field in ("keywords", "page", "provider_total", "raw_count", "normalized_count",
                                                   "outcome", "next_page")}
                  for row in pages],
        "rejection_reasons": notes.rejection_reasons,
        "uncertainty_reasons": notes.uncertainty_reasons,
        "coverage": state.get("data_coverage"), "provider_error_codes": [
            issue["code"] for issue in state.get("provider_errors", [])
        ],
    }
    correct_market = plan is not None and plan.country == country
    if country == "IN" and correct_market and not interrupted and report["coverage"] and (
        report["coverage"]["relevant_records"] > 0 and report["provider_calls"] > 0 and pages
    ):
        report["outcome"] = "passed"
    elif country == "US" and correct_market and preserved_thread and not result.interrupts and (
        "mechanical engineer" in plan.canonical_title.casefold() and plan.employment_type == "full-time"
        and plan.seniority and "texas" in plan.location.casefold()
    ):
        if report["reason"] == "missing_credential":
            report["outcome"] = "retrieval_blocked_missing_credential"
        elif report["provider_calls"] > 0 and pages and pages[0]["outcome"] in {"retrieved", "empty_page"}:
            report["outcome"] = "passed"
        elif report["provider_error_codes"]:
            report["outcome"] = "retrieval_failed"
        else:
            report["outcome"] = "failed"
    else:
        report["outcome"] = "failed"
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--country", choices=["IN", "US"], help="Run a single discovery scenario.")
    args = parser.parse_args()
    countries = [args.country] if args.country else ["IN", "US"]
    try:
        with httpx.Client(transport=httpx.HTTPTransport(retries=0)) as client, tracing_context(enabled=False):
            reports = [verify(country, client) for country in countries]
        output_dir = Path("local-output")
        output_dir.mkdir(exist_ok=True)
        path = output_dir / f"discovery-smoke-{uuid4()}.json"
        with path.open("x", encoding="utf-8") as file:
            json.dump(reports, file, indent=2)
    except (ConfigurationError, OSError) as error:
        print(f"Live discovery blocked ({type(error).__name__}).")
        return 2
    for report in reports:
        print(f"{report['country']} {report['outcome']}. Provider requests: {report['provider_calls']}.")
    print(f"Private diagnostic file: {path}")
    return int(any(report["outcome"] not in {"passed", "retrieval_blocked_missing_credential"} for report in reports))


if __name__ == "__main__":
    raise SystemExit(main())
