from collections.abc import Callable
from datetime import UTC, datetime
from uuid import uuid4

from langgraph.graph import END, StateGraph
from pydantic import ValidationError

from app.agents.state import ScoutState
from app.core.config import Settings
from app.reporting.brief import build_brief, default_choice, project_analysis, valid_highlights
from app.reporting.render import render_brief
from app.reporting.security import configured_secrets, redact
from app.reporting.synthesis import ReportSynthesizer, SynthesisFailure
from app.reporting.validation import validate_brief, validate_salary_arithmetic
from app.schemas.report import ClaimChoice, OutlookIndicators


class ReportNodes:
    def __init__(self, settings: Settings, synthesizer: ReportSynthesizer | None = None, *,
                 now: Callable[[], datetime] = lambda: datetime.now(UTC), synthetic: bool = False):
        self.settings = settings
        self.synthesizer = synthesizer
        self.now = now
        self.synthetic = synthetic
        self.secrets = configured_secrets(settings)

    def prepare(self, state: ScoutState) -> dict:
        try:
            analysis = project_analysis(state["analysis_results"], self.secrets)
            validate_salary_arithmetic(analysis)
        except (ValueError, TypeError):
            return {"report_error": "The analysis could not be validated for report generation."}
        return {
            "report_source": analysis, "report_id": uuid4(), "report_generated_at": self.now(),
            "report_llm_calls": 0, "report_repair_attempts": 0, "report_error": None,
            "report_choice": None, "report_retryable": False, "report_narrative": "deterministic",
        }

    def after_prepare(self, state: ScoutState) -> str:
        if state["report_error"]:
            return "end"
        if self.synthesizer is not None and self.settings.max_report_llm_calls and state["report_source"].eligible_evidence_ids:
            return "synthesize"
        return "fallback"

    def synthesize(self, state: ScoutState) -> dict:
        a = state["report_source"]
        calls = state["report_llm_calls"] + 1
        context = {
            "available_highlights": valid_highlights(a),
            "relevant_postings": a.demand.relevant_unique_count,
            "eligible_postings": a.coverage.eligible_count,
            "distinct_employers": a.demand.distinct_employers,
            "usable_salary_observations": a.compensation.usable_annual_count,
            "analyzed_postings": a.coverage.analyzed_count,
            "original_publication_dates": a.demand.relevant_unique_count - a.demand.recency.publication_unknown,
        }
        updates = {"report_llm_calls": calls, "report_repair_attempts": calls - 1,
                   "report_narrative": "groq_selected"}
        try:
            choice = ClaimChoice.model_validate(self.synthesizer.choose(context, repair=calls > 1))
            if choice.highlight not in context["available_highlights"]:
                raise ValueError("The selected claim has no supporting metric.")
        except SynthesisFailure as error:
            return {**updates, "report_choice": None, "report_retryable": error.retryable}
        except ValueError:
            return {**updates, "report_choice": None, "report_retryable": True}
        return {**updates, "report_choice": choice, "report_retryable": False}

    def fallback(self, state: ScoutState) -> dict:
        return {
            "report_choice": default_choice(state["report_source"]),
            "report_narrative": "fallback" if state["report_llm_calls"] else "deterministic", "report_retryable": False,
        }

    def _assemble(self, state: ScoutState):
        indicators = state.get("report_indicators")
        if indicators is not None:
            indicators = OutlookIndicators.model_validate(redact(indicators.model_dump(mode="json"), self.secrets))
        return build_brief(
            state["report_source"], state["report_choice"], report_id=state["report_id"],
            generated_at=state["report_generated_at"], calls=state["report_llm_calls"],
            repairs=state["report_repair_attempts"], narrative=state["report_narrative"], indicators=indicators,
            synthetic=self.synthetic,
        )

    def validate(self, state: ScoutState) -> dict:
        if state["report_choice"] is None:
            repair = (
                state["report_retryable"] and state["report_llm_calls"] < self.settings.max_report_llm_calls
                and state["report_repair_attempts"] < self.settings.max_report_repair_attempts
            )
            return {"report_validation": "retry" if repair else "fallback"}
        try:
            brief = self._assemble(state)
            validate_brief(brief, self._assemble(state))
        except (ValidationError, ValueError):
            if state["report_narrative"] == "groq_selected":
                return {"report_validation": "fallback"}
            return {"report_validation": "failed", "report_error": "The report failed consistency validation."}
        return {"final_market_brief": brief, "report_validation": "valid"}

    @staticmethod
    def render(state: ScoutState) -> dict:
        return {"report_artifacts": render_brief(state["final_market_brief"])}


def add_report_nodes(workflow: StateGraph, report: ReportNodes, entry: str) -> None:
    workflow.add_node("prepare_report_context", report.prepare)
    workflow.add_node("synthesize_report", report.synthesize)
    workflow.add_node("generate_fallback_brief", report.fallback)
    workflow.add_node("validate_market_brief", report.validate)
    workflow.add_node("render_market_brief", report.render)
    workflow.add_edge(entry, "prepare_report_context")
    workflow.add_conditional_edges("prepare_report_context", report.after_prepare, {
        "synthesize": "synthesize_report", "fallback": "generate_fallback_brief", "end": END,
    })
    workflow.add_edge("synthesize_report", "validate_market_brief")
    workflow.add_edge("generate_fallback_brief", "validate_market_brief")
    workflow.add_conditional_edges("validate_market_brief", lambda state: state["report_validation"], {
        "valid": "render_market_brief", "retry": "synthesize_report", "fallback": "generate_fallback_brief",
        "failed": END,
    })
    workflow.add_edge("render_market_brief", END)
