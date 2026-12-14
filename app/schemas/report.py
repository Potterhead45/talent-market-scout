import re
from datetime import date
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from app.schemas.analysis import (
    AnalysisCoverage, CompensationAnalysis, ConfidenceAssessment, Count, DemandAnalysis, Money, Percentage,
    SkillEvidence, SkillFrequency,
)
from app.schemas.hiring_request import CurrencyCode, HiringCriteria, InputModel, Text
from app.schemas.run_notes import SourceRunNotes
from app.schemas.search_plan import SearchPlan


class Insight(ConfidenceAssessment):
    text: Text


class Recommendation(InputModel):
    action: Text
    rationale: Insight


class SalaryRecommendation(InputModel):
    currency: CurrencyCode
    annual_lower: Money
    annual_upper: Money
    basis: Literal["advertised_posting_midpoint_interquartile_range"] = "advertised_posting_midpoint_interquartile_range"

    @model_validator(mode="after")
    def check_range(self) -> "SalaryRecommendation":
        if self.annual_lower > self.annual_upper:
            raise ValueError("Salary recommendation has reversed bounds.")
        return self


class Recommendations(InputModel):
    title: Recommendation
    salary: Recommendation
    salary_band: SalaryRecommendation | None
    potential_core: list[Recommendation]
    optional: list[Recommendation]
    confirm_with_hiring_manager: list[Recommendation]
    strategy: list[Recommendation]


class OutlookClassification(StrEnum):
    FAVOURABLE = "favourable"
    COMPETITIVE = "competitive"
    HARD_TO_FILL = "hard_to_fill"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"


class OutlookIndicators(InputModel):
    """Optional identified employer-side funnel data. Posting counts never populate these fields."""

    role: Text
    location: Text
    country: str
    window_start: date
    window_end: date
    source: Text
    observed_requisitions: Count
    benchmark_requisitions: Count
    qualified_applicants_per_opening: Annotated[float, Field(ge=0, allow_inf_nan=False)]
    median_days_to_fill: Money
    benchmark_days_to_fill: Money


class Outlook(InputModel):
    classification: OutlookClassification
    rationale: Insight
    indicators_considered: list[Text]
    missing_indicators: list[Text]
    supplemental_indicators: OutlookIndicators | None = None


class ClaimChoice(InputModel):
    highlight: Literal["salary_observation", "salary_sample", "skills", "none"]
    focus: Literal["compensation", "skills", "scope"]


class RankedSkill(InputModel):
    rank: Annotated[int, Field(ge=1)]
    tied: bool
    required_postings: Count
    preferred_postings: Count
    frequency: SkillFrequency

    @model_validator(mode="after")
    def check_counts(self) -> "RankedSkill":
        for status, count in (("required", self.required_postings), ("preferred", self.preferred_postings)):
            actual = len({row.evidence_id for row in self.frequency.evidence if row.requirement == status})
            if count != actual:
                raise ValueError("Skill requirement counts must match unique supporting postings.")
        return self


class SkillsSection(InputModel):
    analyzed_count: Count
    ranked: list[RankedSkill]
    contextual_evidence: list[SkillEvidence]
    insight: Insight


class DemandSection(InputModel):
    metrics: DemandAnalysis
    insight: Insight


class CompensationSection(InputModel):
    metrics: CompensationAnalysis
    insight: Insight
    annualization_method: Text


class BriefEvidence(InputModel):
    label: Annotated[str, Field(pattern=r"^E[0-9]{3,}$")]
    evidence_id: Text
    provider: Text | None
    source_id: Text | None
    source_url: str | None
    retrieved_at: AwareDatetime | None
    analysis_eligible: bool


class ReportRunNotes(InputModel):
    source: SourceRunNotes
    assumptions: list[Text]
    analysis: AnalysisCoverage
    analysis_status: Literal["complete", "partial", "insufficient_evidence"]
    salary_disclosure_coverage: Percentage | None
    usable_salary_coverage: Percentage | None
    publication_date_coverage: Percentage | None
    report_llm_calls: Count
    report_repair_attempts: Count
    narrative: Literal["groq_selected", "deterministic", "fallback"]
    warnings: list[Text]
    limitations: list[Text]


class MarketBrief(InputModel):
    schema_version: Literal["1.0"] = "1.0"
    report_id: UUID
    generated_at: AwareDatetime
    original_hiring_request: str | None
    clarified_criteria: HiringCriteria | None
    search_plan: SearchPlan
    executive_summary: Annotated[list[Insight], Field(min_length=2, max_length=3)]
    demand: DemandSection
    compensation: CompensationSection
    skills: SkillsSection
    recommendations: Recommendations
    market_outlook: Outlook
    evidence_references: list[BriefEvidence]
    run_notes: ReportRunNotes
    warnings: list[Text]
    limitations: list[Text]
    status: Literal["complete", "limited_evidence", "insufficient_evidence"]
    data_origin: Literal["private", "synthetic"] = "private"

    @model_validator(mode="after")
    def check_brief_links(self) -> "MarketBrief":
        ids = {row.evidence_id for row in self.evidence_references}
        labels = {row.label for row in self.evidence_references}
        eligible = {row.evidence_id for row in self.evidence_references if row.analysis_eligible}
        if len(ids) != len(self.evidence_references) or len(labels) != len(ids):
            raise ValueError("Evidence IDs and labels must be unique.")
        if len(ids) != self.demand.metrics.relevant_unique_count or len(eligible) != self.demand.metrics.analysis_eligible_count:
            raise ValueError("The evidence appendix does not match the report's eligible and observed counts.")
        recommendations = [
            self.recommendations.title, self.recommendations.salary, *self.recommendations.potential_core,
            *self.recommendations.optional, *self.recommendations.confirm_with_hiring_manager,
            *self.recommendations.strategy,
        ]
        insights = [*self.executive_summary, self.demand.insight, self.compensation.insight, self.skills.insight,
                    self.market_outlook.rationale, *(item.rationale for item in recommendations)]
        if any(not set(insight.evidence_ids) <= ids for insight in insights):
            raise ValueError("An insight cites an unknown evidence ID.")
        if any(not set(item.rationale.evidence_ids) <= eligible for item in recommendations):
            raise ValueError("Recommendations must cite analysis-eligible evidence.")
        if any(not set(item.frequency.confidence.evidence_ids) <= eligible for item in self.skills.ranked):
            raise ValueError("A skill cites ineligible evidence.")
        if any(len(item.text.split()) > 35 or not item.text.endswith(".") or re.search(
            r"[.!?]\s", item.text[:-1]
        ) for item in self.executive_summary):
            raise ValueError("Executive summary entries must each be one concise sentence.")
        if any(not set(confidence.evidence_ids) <= ids for confidence in (
            self.demand.metrics.confidence, self.demand.metrics.recency.publication_confidence,
            self.demand.metrics.recency.update_confidence, self.compensation.metrics.confidence,
            *(group.confidence for group in self.compensation.metrics.groups + self.compensation.metrics.seniority_groups),
        )) or any(row.evidence_id not in eligible for row in self.compensation.metrics.observations):
            raise ValueError("A report metric cites unavailable evidence.")
        band = self.recommendations.salary_band
        if band is not None and not any(
            group.currency == band.currency and group.kind == "advertised" and group.count >= 10
            and group.confidence.level in {"Medium", "High"}
            and group.middle_50_band == (band.annual_lower, band.annual_upper)
            for group in self.compensation.metrics.groups + self.compensation.metrics.seniority_groups
        ):
            raise ValueError("The recommended salary band lacks comparable advertised evidence.")
        return self
