from collections.abc import Callable
from datetime import date
from uuid import uuid4

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph

from app.agents.analysis import AnalysisNodes, add_analysis_nodes
from app.agents.discovery import DiscoveryNodes
from app.agents.report import ReportNodes, add_report_nodes
from app.agents.nodes import Planner, ScoutNodes, human_clarification, intake_request
from app.agents.routing import after_assessment, after_intake
from app.agents.state import AnalysisInput, ReportInput, ScoutInput, ScoutState
from app.core.config import Settings
from app.schemas.hiring_request import ClarificationTurn, ClarityAssessment
from app.schemas.job_posting import JobPosting
from app.schemas.search_plan import SearchPlan
from app.schemas.run_notes import SourceRunNotes
from app.schemas.report import ClaimChoice, MarketBrief, OutlookClassification, OutlookIndicators
from app.schemas.analysis import (
    AnalysisBatchResult, CompensationAnalysis, DemandAnalysis, EvidencePreparation,
    MarketAnalysisResult, SkillEvidence, SkillsAnalysis,
)


def new_thread() -> RunnableConfig:
    return {"configurable": {"thread_id": str(uuid4())}}


def _saver() -> InMemorySaver:
    models = (
        ClarificationTurn, ClarityAssessment, JobPosting, SearchPlan, EvidencePreparation, AnalysisBatchResult,
        SkillEvidence, DemandAnalysis, CompensationAnalysis, SkillsAnalysis, MarketAnalysisResult,
        SourceRunNotes, ClaimChoice, MarketBrief, OutlookClassification, OutlookIndicators,
    )
    serializer = JsonPlusSerializer(
        allowed_msgpack_modules=[(model.__module__, model.__name__) for model in models]
    )
    return InMemorySaver(serde=serializer)


def build_report_graph(report: ReportNodes, *, checkpointer: BaseCheckpointSaver | None = None):
    workflow = StateGraph(ScoutState, input_schema=ReportInput)
    add_report_nodes(workflow, report, START)
    return workflow.compile(checkpointer=checkpointer if checkpointer is not None else _saver())


def build_analysis_graph(settings: Settings, analysis: AnalysisNodes, *, checkpointer: BaseCheckpointSaver | None = None,
                         report: ReportNodes | None = None):
    workflow = StateGraph(ScoutState, input_schema=AnalysisInput)
    add_analysis_nodes(workflow, analysis, START, finish_at_end=report is None)
    if report is not None:
        add_report_nodes(workflow, report, "validate_market_analysis")
    return workflow.compile(checkpointer=checkpointer if checkpointer is not None else _saver()).with_config({
        "recursion_limit": settings.max_analysis_llm_calls + (28 if report is not None else 16),
    })


def build_graph(
    settings: Settings,
    planner: Planner,
    *,
    checkpointer: BaseCheckpointSaver | None = None,
    today: Callable[[], date] = date.today,
    discovery: DiscoveryNodes | None = None,
    analysis: AnalysisNodes | None = None,
    report: ReportNodes | None = None,
):
    if report is not None and analysis is None:
        raise ValueError("Use the saved-analysis entry point when analysis is disabled.")
    if analysis is not None and discovery is None:
        raise ValueError("Use the saved-evidence entry point when discovery is disabled.")
    nodes = ScoutNodes(planner, settings, today)
    workflow = StateGraph(ScoutState, input_schema=ScoutInput)
    workflow.add_node("intake_request", intake_request)
    workflow.add_node("assess_request_clarity", nodes.assess_request_clarity)
    workflow.add_node("human_clarification", human_clarification)
    workflow.add_node("generate_search_plan", nodes.generate_search_plan)
    workflow.add_edge(START, "intake_request")
    workflow.add_conditional_edges(
        "intake_request", after_intake, {"assess": "assess_request_clarity", "end": END}
    )
    workflow.add_conditional_edges(
        "assess_request_clarity", after_assessment,
        {"clarify": "human_clarification", "plan": "generate_search_plan", "end": END},
    )
    workflow.add_edge("human_clarification", "assess_request_clarity")
    if discovery is None:
        workflow.add_edge("generate_search_plan", END)
    else:
        workflow.add_node("prepare_discovery", discovery.prepare)
        workflow.add_node("select_search_tools", discovery.select_tools)
        workflow.add_node("execute_search_tools", discovery.execute_tools)
        workflow.add_node("assess_search_sufficiency", discovery.assess_sufficiency)
        workflow.add_node("broaden_search", discovery.broaden)
        workflow.add_node("finish_discovery", discovery.finish)
        workflow.add_conditional_edges(
            "generate_search_plan",
            lambda state: "discover" if state["execution_status"] == "plan_ready" else "end",
            {"discover": "prepare_discovery", "end": END},
        )
        workflow.add_edge("prepare_discovery", "assess_search_sufficiency")
        workflow.add_conditional_edges(
            "assess_search_sufficiency", lambda state: state["search_sufficiency"]["route"],
            {"continue": "select_search_tools", "broaden": "broaden_search", "finish": "finish_discovery"},
        )
        workflow.add_conditional_edges(
            "select_search_tools",
            lambda state: "execute" if state["pending_tool_message"] is not None else "assess",
            {"execute": "execute_search_tools", "assess": "assess_search_sufficiency"},
        )
        workflow.add_edge("execute_search_tools", "assess_search_sufficiency")
        workflow.add_edge("broaden_search", "assess_search_sufficiency")
        if analysis is None:
            workflow.add_edge("finish_discovery", END)
        else:
            add_analysis_nodes(workflow, analysis, "finish_discovery", finish_at_end=report is None)
            if report is not None:
                add_report_nodes(workflow, report, "validate_market_analysis")
    if checkpointer is None:
        checkpointer = _saver()
    graph = workflow.compile(checkpointer=checkpointer)
    if discovery is not None:
        # Each model round can take selection, execution and assessment supersteps.
        limit = 16 + 3 * (1 + settings.max_search_retries) * (1 + settings.max_tool_rounds_per_attempt)
        graph = graph.with_config({
            "recursion_limit": limit + (settings.max_analysis_llm_calls + 16 if analysis is not None else 0)
            + (12 if report is not None else 0),
        })
    return graph
