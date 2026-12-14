import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import httpx
from langgraph.types import Command
from langsmith import tracing_context
from pydantic import ValidationError

from app.agents.analysis import AnalysisNodes
from app.agents.discovery import DiscoveryNodes
from app.agents.graph import build_analysis_graph, build_graph, build_report_graph, new_thread
from app.agents.report import ReportNodes
from app.agents.run_notes import capture_source_run
from app.analysis.batches import GroqBatchExtractor
from app.analysis.dataset import load_dataset
from app.core.config import Settings, load_settings
from app.core.exceptions import ConfigurationError
from app.core.llm import GroqPlanner, GroqToolSelector, build_chat_model
from app.providers.jooble import route_jooble
from app.reporting.io import load_analysis
from app.reporting.render import export_private_report
from app.reporting.synthesis import GroqReportSynthesizer
from app.schemas.analysis import MarketAnalysisResult


def _progress(event: dict) -> None:
    if "queries" in event:
        print(
            f"Attempt {event['attempt']}. {event['reason']} "
            f"{len(event['queries'])} query options, {event['remaining_budget']} requests remaining.",
            file=sys.stderr, flush=True,
        )
    else:
        print(
            f"Page {event['page']} [{event['outcome']}]. {event['raw_count']} raw records, "
            f"{event['relevant_total']} relevant unique records so far.",
            file=sys.stderr, flush=True,
        )


def _overrides(settings: Settings, args: argparse.Namespace) -> Settings:
    fields = (
        "target_postings", "max_provider_calls_per_run", "max_tool_rounds_per_attempt", "max_search_retries",
        "analysis_batch_size", "max_analysis_llm_calls", "max_report_llm_calls",
    )
    return Settings.model_validate({
        **dict(settings), **{name: getattr(args, name) for name in fields if getattr(args, name) is not None},
    })


def _save_dataset(state: dict, thread_id: str) -> Path:
    destination = Path("local-output") / f"{thread_id}.json"
    destination.parent.mkdir(exist_ok=True)
    relevant = set(state["relevant_postings"])
    criteria = state["assessment"].criteria
    data = {
        "search_plan": state["search_plan"].model_dump(mode="json"),
        "coverage": state["data_coverage"],
        "explicit_window": bool(criteria.start_date or criteria.end_date),
        "discovery_completion_reason": state["discovery_completion_reason"],
        "provider_error_count": len(state["provider_errors"]),
        "source_run_notes": capture_source_run(state).model_dump(mode="json"),
        "evidence": {
            key: {"posting": record["posting"].model_dump(mode="json"), "provenance": record["provenance"],
                  "eligibility": "relevant" if key in relevant else "uncertain",
                  "uncertainty_reasons": state["uncertain_postings"].get(key, [])}
            for key, record in state["unique_postings"].items()
            if key in relevant or key in state["uncertain_postings"]
        },
    }
    with destination.open("x", encoding="utf-8") as output:
        json.dump(data, output, indent=2)
    return destination


def _publish_analysis(result: MarketAnalysisResult, thread_id: str) -> int:
    destination = Path("local-output") / f"{thread_id}-analysis.json"
    try:
        destination.parent.mkdir(exist_ok=True)
        with destination.open("x", encoding="utf-8") as output:
            output.write(result.model_dump_json(indent=2))
    except OSError:
        print("Unable to save the private analysis JSON.", file=sys.stderr)
        return 1
    demand, pay, skills = result.demand, result.compensation, result.skills
    summary = {
        "status": result.status, "local_analysis": str(destination),
        "search_plan": result.search_plan.model_dump(mode="json"),
        "coverage": result.coverage.model_dump(mode="json"),
        "demand": {
            "relevant_postings": demand.relevant_unique_count, "distinct_employers": demand.distinct_employers,
            "top_titles": dict(list(demand.title_frequency.items())[:10]),
            "target_attainment": demand.target_attainment, "confidence": demand.confidence.level,
            "recency": demand.recency.model_dump(mode="json", exclude={
                "publication_confidence": {"evidence_ids"}, "update_confidence": {"evidence_ids"},
            }),
        },
        "compensation": {
            "salary_text_count": pay.salary_text_count, "normalized_count": pay.normalized_count,
            "usable_annual_count": pay.usable_annual_count, "usable_coverage": pay.usable_coverage,
            "confidence": pay.confidence.level,
            "groups": [group.model_dump(mode="json", exclude={"confidence"}) for group in pay.groups],
            "individual_observations": [{
                "currency": row.currency, "period": row.period, "minimum": row.minimum, "maximum": row.maximum,
                "annual_midpoint": row.annual_midpoint, "kind": row.kind,
            } for row in pay.observations[:10]],
        },
        "skills": {"confidence": skills.confidence.level, "top": [
            {"skill": row.name, "postings": row.count, "share": row.share, "confidence": row.confidence.level}
            for row in skills.frequencies[:10]
        ]},
        "warnings": result.warnings,
        "limitations": list(dict.fromkeys(
            result.limitations + demand.limitations + pay.limitations + skills.confidence.limitations
        )),
    }
    print(json.dumps(summary, indent=2, ensure_ascii=True))
    return 0


def _publish_report(state: dict, thread_id: str) -> int:
    brief = state.get("final_market_brief")
    if brief is None or "report_artifacts" not in state:
        print(state.get("report_error") or "The market brief could not be completed.", file=sys.stderr)
        if state.get("analysis_results") is not None:
            _publish_analysis(state["analysis_results"], thread_id)
        return 1
    try:
        json_path, md_path = export_private_report(brief, state["report_artifacts"])
    except OSError:
        print("The validated market brief could not be written.", file=sys.stderr)
        return 1
    print(json.dumps({
        "status": brief.status, "report_id": str(brief.report_id), "json_report": str(json_path),
        "markdown_report": str(md_path), "executive_summary": " ".join(row.text for row in brief.executive_summary),
        "outlook": brief.market_outlook.classification, "warnings": brief.warnings,
        "salary_band": brief.recommendations.salary_band.model_dump() if brief.recommendations.salary_band else None,
        "report_llm_calls": brief.run_notes.report_llm_calls,
    }, ensure_ascii=True, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Plan a talent market search, discover postings, analyze evidence, or generate a brief.")
    parser.add_argument("request", nargs="?", help="Natural-language hiring request")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--discover", action="store_true", help="Run model-directed jobs discovery.")
    mode.add_argument("--plan-only", action="store_true", help="Stop after search planning (default).")
    mode.add_argument("--analyze", action="store_true", help="Run discovery and analyze the resulting evidence.")
    mode.add_argument("--analyze-dataset", type=Path, metavar="PATH", help="Analyze a saved dataset without discovery.")
    mode.add_argument("--report", action="store_true", help="Run discovery and analysis through the final market brief.")
    mode.add_argument("--report-from-dataset", type=Path, metavar="PATH", help="Generate a brief from saved discovery evidence.")
    mode.add_argument("--report-from-analysis", type=Path, metavar="PATH", help="Generate a brief without discovery or skills extraction.")
    parser.add_argument("--target-postings", type=int)
    parser.add_argument("--max-provider-calls", dest="max_provider_calls_per_run", type=int)
    parser.add_argument("--max-tool-rounds", dest="max_tool_rounds_per_attempt", type=int)
    parser.add_argument("--max-search-retries", type=int)
    parser.add_argument("--analysis-batch-size", type=int)
    parser.add_argument("--max-analysis-llm-calls", type=int)
    parser.add_argument("--max-report-llm-calls", type=int)
    parser.add_argument("--save-dataset", action="store_true", help="Save evidence privately under local-output/.")
    args = parser.parse_args(argv)
    if args.save_dataset and not (args.discover or args.analyze or args.report):
        parser.error("--save-dataset requires a mode that runs discovery")
    dataset_path = args.analyze_dataset or args.report_from_dataset
    if (dataset_path or args.report_from_analysis) and args.request is not None:
        parser.error("Saved-input modes use the saved search plan and take no hiring request")
    try:
        settings = _overrides(load_settings(), args)
        if dataset_path or args.report_from_analysis:
            if dataset_path is not None:
                data = load_dataset(dataset_path).graph_input()
            else:
                data = {"analysis_results": load_analysis(args.report_from_analysis)}
            wants_report = bool(args.report_from_dataset or args.report_from_analysis)
            model_needed = (dataset_path and settings.max_analysis_llm_calls) or (
                wants_report and settings.max_report_llm_calls
            )
            model = build_chat_model(settings) if settings.groq_api_key and model_needed else None
            report = ReportNodes(settings, GroqReportSynthesizer(model) if model and wants_report else None) if wants_report else None
            if dataset_path is not None:
                graph = build_analysis_graph(settings, AnalysisNodes(settings, GroqBatchExtractor(model)), report=report)
            else:
                graph = build_report_graph(report)
            config = new_thread()
            with tracing_context(enabled=False):
                result = graph.invoke(data, config, version="v2")
            if wants_report:
                return _publish_report(result.value, config["configurable"]["thread_id"])
            return _publish_analysis(result.value["analysis_results"], config["configurable"]["thread_id"])
        model = build_chat_model(settings)
        with httpx.Client(transport=httpx.HTTPTransport(retries=0)) as client, tracing_context(enabled=False):
            discovery = DiscoveryNodes(
                settings, GroqToolSelector(model), lambda country: route_jooble(settings, client, country),
                progress=_progress,
            ) if args.discover or args.analyze or args.report else None
            analysis = AnalysisNodes(settings, GroqBatchExtractor(model)) if args.analyze or args.report else None
            report = ReportNodes(settings, GroqReportSynthesizer(model) if settings.max_report_llm_calls else None) if args.report else None
            graph = build_graph(settings, GroqPlanner(model), discovery=discovery, analysis=analysis, report=report)
            request = args.request if args.request is not None else input("Hiring request: ")
            config = new_thread()
            thread_id = config["configurable"]["thread_id"]
            print(f"Thread ID: {thread_id}", flush=True)
            result = graph.invoke({"hiring_request": request}, config, version="v2")
            while result.interrupts:
                questions = result.interrupts[0].value["questions"]
                answers = [input(f"{question}\n> ") for question in questions]
                result = graph.invoke(Command(resume=answers), config, version="v2")
    except ConfigurationError as error:
        print(error, file=sys.stderr)
        return 2
    except ValidationError:
        print("Search limits are invalid. Check .env.example and CLI arguments.", file=sys.stderr)
        return 2
    except (EOFError, KeyboardInterrupt):
        print("\nInput cancelled. This session's in-memory checkpoint ends with the process.", file=sys.stderr)
        return 130

    state = result.value
    for message in [*state["warnings"], *state["errors"]]:
        print(message, file=sys.stderr)
    if args.report and state.get("analysis_results") is not None:
        if args.save_dataset:
            try:
                print(f"Private discovery dataset saved to {_save_dataset(state, thread_id)}", file=sys.stderr)
            except OSError:
                print("Unable to save the local discovery dataset.", file=sys.stderr)
                return 1
        return _publish_report(state, thread_id)
    if args.analyze and state.get("analysis_results") is not None:
        if args.save_dataset:
            try:
                print(f"Private discovery dataset saved to {_save_dataset(state, thread_id)}", file=sys.stderr)
            except OSError:
                print("Unable to save the local discovery dataset.", file=sys.stderr)
                return 1
        return _publish_analysis(state["analysis_results"], thread_id)
    if state["execution_status"] == "insufficient_input":
        for question in state["clarification_questions"]:
            print(question, file=sys.stderr)
        return 2
    if state["execution_status"] not in {
        "plan_ready", "discovery_complete", "discovery_partial", "discovery_unavailable",
    }:
        return 1
    plan = state["search_plan"]
    summary = {
        **plan.model_dump(mode="json"),
        "jooble_filter_support": plan.jooble_filter_support(),
    }
    if args.discover:
        summary.update(
            status=state["execution_status"], completion_reason=state["discovery_completion_reason"],
            provider_calls=state["provider_call_count"], tool_rounds=state["tool_round_count"],
            partial_result=state["partial_result"], coverage=state["data_coverage"],
            provider_errors=state["provider_errors"], attempts=state["search_attempt_history"],
            rejection_reasons=dict(Counter(
                reason for reasons in state["rejected_postings"].values() for reason in reasons
            )),
            uncertainty_reasons=dict(Counter(
                reason for reasons in state["uncertain_postings"].values() for reason in reasons
            )),
        )
        if state["execution_status"] != "discovery_complete":
            print("Discovery ended below the requested target.", file=sys.stderr)
        if args.save_dataset:
            try:
                summary["local_dataset"] = str(_save_dataset(state, thread_id))
            except OSError:
                print("Unable to save the local discovery dataset.", file=sys.stderr)
                return 1
    print(json.dumps(summary, indent=2, ensure_ascii=True))
    if state["execution_status"] == "discovery_unavailable":
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
