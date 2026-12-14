from operator import add
from datetime import datetime
from typing import Annotated, Literal, NotRequired, TypedDict
from uuid import UUID

from langchain_core.messages import AIMessage, ToolMessage

from app.schemas.analysis import (
    AnalysisBatchResult, AnalysisStatus, BatchDefinition, BatchExecution, CompensationAnalysis, DemandAnalysis,
    EvidencePreparation, MarketAnalysisResult, SkillEvidence, SkillsAnalysis,
)
from app.schemas.discovery import (
    CompletionReason, Coverage, EvidenceRecord, ProviderIssue, SearchAttempt, Sufficiency,
)
from app.schemas.hiring_request import ClarityAssessment, ClarificationTurn, EmploymentType, WorkArrangement
from app.schemas.job_posting import JobPosting
from app.schemas.search_plan import SearchPlan
from app.schemas.run_notes import SourceRunNotes
from app.schemas.report import ClaimChoice, MarketBrief, OutlookIndicators
from app.reporting.render import RenderedReport

ExecutionStatus = Literal[
    "intake", "assessing", "awaiting_clarification", "ready_to_plan",
    "plan_ready", "insufficient_input", "failed", "discovering", "discovery_complete",
    "discovery_partial", "discovery_unavailable",
]


class ScoutInput(TypedDict):
    hiring_request: str


class AnalysisInput(TypedDict):
    search_plan: SearchPlan
    unique_postings: dict[str, EvidenceRecord]
    relevant_postings: list[str]
    analysis_explicit_window: bool
    analysis_source_limits: list[str]
    source_run_notes: NotRequired[SourceRunNotes]


class ReportInput(TypedDict):
    analysis_results: MarketAnalysisResult
    report_indicators: NotRequired[OutlookIndicators]


class ScoutState(ScoutInput, total=False):
    canonical_role: str | None
    location: str | None
    country: str | None
    seniority: str | None
    work_arrangement: WorkArrangement | None
    employment_type: EmploymentType | None
    preferred_currency: str | None
    assessment: ClarityAssessment
    clarification_questions: list[str]
    clarification_answers: list[str]
    clarification_history: Annotated[list[ClarificationTurn], add]
    clarification_attempt_count: int
    search_plan: SearchPlan | None
    retrieved_postings: list[JobPosting]
    search_retry_count: int
    current_search_attempt: int
    active_search_queries: dict[str, int | None]
    tool_messages: list[AIMessage | ToolMessage]
    pending_tool_message: AIMessage | None
    invalid_tool_arguments: dict[str, str]
    provider_call_count: int
    tool_round_count: int
    attempt_tool_rounds: int
    executed_query_fingerprints: list[str]
    seen_page_source_ids: dict[str, list[str]]
    raw_posting_count: int
    normalized_posting_count: int
    unique_postings: dict[str, EvidenceRecord]
    relevant_postings: list[str]
    rejected_postings: dict[str, list[str]]
    uncertain_postings: dict[str, list[str]]
    duplicate_count: int
    search_attempt_history: list[SearchAttempt]
    data_coverage: Coverage
    search_sufficiency: Sufficiency
    discovery_completion_reason: CompletionReason | None
    provider_errors: Annotated[list[ProviderIssue], add]
    provider_unavailable: bool
    model_stopped: bool
    model_failed: bool
    partial_result: bool
    analysis_explicit_window: bool
    analysis_source_limits: list[str]
    analysis_eligible_ids: list[str]
    analysis_preparation: EvidencePreparation
    analysis_batches: list[BatchDefinition]
    analysis_batch_status: dict[str, BatchExecution]
    analysis_batch_results: dict[str, AnalysisBatchResult]
    analysis_failed_batch_ids: list[str]
    analysis_batch_index: int
    analysis_llm_calls: int
    analysis_snippet_limit: int
    analysis_analyzed_ids: list[str]
    analysis_findings: list[SkillEvidence]
    analysis_demand: DemandAnalysis
    analysis_compensation: CompensationAnalysis
    analysis_skills: SkillsAnalysis
    analysis_warnings: list[str]
    analysis_status: AnalysisStatus
    analysis_results: MarketAnalysisResult | None
    source_run_notes: SourceRunNotes
    planning_llm_calls: int
    final_market_brief: MarketBrief | None
    report_source: MarketAnalysisResult
    report_id: UUID
    report_generated_at: datetime
    report_choice: ClaimChoice | None
    report_llm_calls: int
    report_repair_attempts: int
    report_narrative: Literal["groq_selected", "deterministic", "fallback"]
    report_retryable: bool
    report_validation: Literal["valid", "retry", "fallback", "failed"]
    report_error: str | None
    report_artifacts: RenderedReport
    report_indicators: OutlookIndicators
    assumptions: list[str]
    warnings: Annotated[list[str], add]
    errors: Annotated[list[str], add]
    execution_status: ExecutionStatus
