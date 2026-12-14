from datetime import date, datetime
from typing import Annotated, Literal, TypedDict

from pydantic import Field, model_validator

from app.schemas.hiring_request import CurrencyCode, InputModel, Text
from app.schemas.search_plan import SearchPlan
from app.schemas.run_notes import SourceRunNotes

Count = Annotated[int, Field(ge=0)]
Percentage = Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)]
Money = Annotated[float, Field(gt=0, allow_inf_nan=False)]
SalaryPeriod = Literal["hour", "day", "week", "month", "year"]
SalaryKind = Literal["advertised", "estimated", "unknown"]
Category = Literal["technical", "tool", "domain", "soft", "responsibility", "business_context", "seniority", "salary_context"]
AnalysisStatus = Literal["complete", "partial", "insufficient_evidence"]


class BatchDefinition(TypedDict):
    batch_id: str
    evidence_ids: list[str]
    input_chars: int


class BatchExecution(TypedDict):
    status: Literal["success", "failed", "skipped"]
    calls: int
    error: str | None
    rejected_findings: int


def percent(numerator: int, denominator: int) -> float | None:
    return round(100 * numerator / denominator, 2) if denominator else None


class ConfidenceAssessment(InputModel):
    level: Literal["High", "Medium", "Low"]
    evidence_count: Count
    denominator: Count
    evidence_ids: list[Text]
    limitations: list[Text]

    @model_validator(mode="after")
    def counts_match(self) -> "ConfidenceAssessment":
        if self.evidence_count != len(set(self.evidence_ids)) or len(self.evidence_ids) != self.evidence_count:
            raise ValueError("Confidence evidence must be unique and counted once.")
        if self.evidence_count > self.denominator:
            raise ValueError("Evidence count exceeds its denominator.")
        return self


class EvidencePreparation(InputModel):
    relevant_count: Count
    eligible_count: Count
    snippet_count: Count
    excluded_by_date: dict[str, Literal["unknown_publication_date", "outside_publication_window"]]
    explicit_window: bool

    @model_validator(mode="after")
    def counts_match(self) -> "EvidencePreparation":
        if self.relevant_count != self.eligible_count + len(self.excluded_by_date) or self.snippet_count > self.eligible_count:
            raise ValueError("Evidence preparation counts disagree.")
        return self


class RecencyAnalysis(InputModel):
    start_date: date
    end_date: date
    explicit_window: bool
    publication_in_window: Count
    publication_outside_window: Count
    publication_unknown: Count
    update_in_window: Count
    update_outside_window: Count
    update_unknown: Count
    publication_coverage: Percentage | None
    update_coverage: Percentage | None
    publication_confidence: ConfidenceAssessment
    update_confidence: ConfidenceAssessment


class DemandAnalysis(InputModel):
    relevant_unique_count: Count
    analysis_eligible_count: Count
    successfully_analyzed_count: Count
    distinct_employers: Count
    employer_frequency: dict[str, Count]
    employer_display_names: dict[str, Text] = Field(default_factory=dict)
    employers_missing: Count
    title_frequency: dict[str, Count]
    title_display_names: dict[str, Text] = Field(default_factory=dict)
    geographic_frequency: dict[str, Count]
    seniority_frequency: dict[str, Count]
    employment_type_frequency: dict[str, Count]
    work_arrangement_frequency: dict[str, Count]
    target: Annotated[int, Field(gt=0)]
    target_attainment: Percentage
    target_attainment_actual: Annotated[float, Field(ge=0, allow_inf_nan=False)] | None = None
    recency: RecencyAnalysis
    limitations: list[Text]
    confidence: ConfidenceAssessment

    @model_validator(mode="after")
    def verify_denominators(self) -> "DemandAnalysis":
        if self.target_attainment_actual is not None and self.target_attainment_actual != percent(
            self.relevant_unique_count, self.target
        ):
            raise ValueError("Actual target attainment must match the observed count and target.")
        if not self.employer_display_names.keys() <= self.employer_frequency.keys() or not (
            self.title_display_names.keys() <= self.title_frequency.keys()
        ):
            raise ValueError("Display names must refer to an observed employer or job title.")
        if not self.successfully_analyzed_count <= self.analysis_eligible_count <= self.relevant_unique_count:
            raise ValueError("Demand sample counts are inconsistent.")
        for counts in (self.title_frequency, self.geographic_frequency, self.seniority_frequency,
                       self.employment_type_frequency, self.work_arrangement_frequency):
            if sum(counts.values()) != self.analysis_eligible_count:
                raise ValueError("A demand distribution has the wrong denominator.")
        if (
            sum(self.employer_frequency.values()) + self.employers_missing != self.analysis_eligible_count
            or self.distinct_employers != len(self.employer_frequency)
            or self.target_attainment != min(100, percent(self.relevant_unique_count, self.target))
        ):
            raise ValueError("Employer or target metrics are inconsistent.")
        r = self.recency
        for inside, outside, unknown, coverage, certainty in (
            (r.publication_in_window, r.publication_outside_window, r.publication_unknown, r.publication_coverage,
             r.publication_confidence),
            (r.update_in_window, r.update_outside_window, r.update_unknown, r.update_coverage, r.update_confidence),
        ):
            if inside + outside + unknown != self.relevant_unique_count or coverage != percent(
                inside + outside, self.relevant_unique_count
            ) or certainty.evidence_count != inside + outside or certainty.denominator != self.relevant_unique_count:
                raise ValueError("Date metrics have the wrong denominator.")
        return self


class SalaryObservation(InputModel):
    evidence_id: Text
    salary_text: str | None
    currency: CurrencyCode
    period: SalaryPeriod
    minimum: Money
    maximum: Money
    annual_minimum: Money | None
    annual_maximum: Money | None
    annual_midpoint: Money | None
    kind: SalaryKind
    method: Literal["explicit_text", "provider_structured"]
    assumptions: list[Text]
    seniority: str | None

    @model_validator(mode="after")
    def check_range(self) -> "SalaryObservation":
        if self.minimum > self.maximum:
            raise ValueError("Salary bounds are reversed.")
        annual = (self.annual_minimum, self.annual_midpoint, self.annual_maximum)
        if any(value is not None for value in annual) and (
            any(value is None for value in annual) or not annual[0] <= annual[1] <= annual[2]
        ):
            raise ValueError("Annual salary bounds are inconsistent.")
        return self


class SalaryGroup(InputModel):
    currency: CurrencyCode
    kind: SalaryKind
    seniority: str | None = None
    count: Count
    minimum: Money
    maximum: Money
    median: Money | None
    p25: Money | None
    p75: Money | None
    middle_50_band: tuple[Money, Money] | None
    confidence: ConfidenceAssessment

    @model_validator(mode="after")
    def verify_statistics(self) -> "SalaryGroup":
        if self.count < 1 or self.count != self.confidence.evidence_count or self.minimum > self.maximum:
            raise ValueError("Salary group is inconsistent.")
        if self.count == 1:
            if any(value is not None for value in (self.median, self.p25, self.p75, self.middle_50_band)):
                raise ValueError("One observation cannot supply distribution statistics.")
        elif (
            any(value is None for value in (self.median, self.p25, self.p75))
            or not self.minimum <= self.p25 <= self.median <= self.p75 <= self.maximum
            or self.middle_50_band != (self.p25, self.p75)
        ):
            raise ValueError("Salary percentiles are inconsistent.")
        return self


class CompensationAnalysis(InputModel):
    relevant_count: Count
    eligible_count: Count
    salary_text_count: Count
    normalized_count: Count
    usable_annual_count: Count
    disclosure_coverage: Percentage | None
    usable_coverage: Percentage | None
    observations: list[SalaryObservation]
    unparsed_evidence_ids: list[Text]
    groups: list[SalaryGroup]
    seniority_groups: list[SalaryGroup]
    kind_distribution: dict[SalaryKind, Count]
    confidence: ConfidenceAssessment
    limitations: list[Text]

    @model_validator(mode="after")
    def verify_counts(self) -> "CompensationAnalysis":
        ids = [row.evidence_id for row in self.observations]
        annual_ids = {row.evidence_id for row in self.observations if row.annual_midpoint is not None}
        grouped = [key for group in self.groups for key in group.confidence.evidence_ids]
        if (
            len(ids) != len(set(ids)) or self.normalized_count != len(ids)
            or not self.usable_annual_count == len(annual_ids) == len(grouped) or set(grouped) != annual_ids
            or not self.normalized_count <= self.eligible_count <= self.relevant_count
            or self.salary_text_count > self.eligible_count
            or self.disclosure_coverage != percent(self.salary_text_count, self.eligible_count)
            or self.usable_coverage != percent(self.usable_annual_count, self.eligible_count)
            or sum(self.kind_distribution.values()) != self.normalized_count
        ):
            raise ValueError("Compensation observations and coverage disagree.")
        return self


class SkillEvidence(InputModel):
    evidence_id: Text
    phrase: Annotated[Text, Field(max_length=90)]
    category: Category
    support: Annotated[Text, Field(max_length=240)]
    requirement: Literal["required", "preferred", "mentioned"]


class AnalysisBatchResult(InputModel):
    findings: Annotated[list[SkillEvidence], Field(max_length=160)]
    analyzed_evidence_ids: Annotated[list[Text], Field(max_length=20)]

    @model_validator(mode="after")
    def verify_references(self) -> "AnalysisBatchResult":
        ids = set(self.analyzed_evidence_ids)
        if len(ids) != len(self.analyzed_evidence_ids) or any(row.evidence_id not in ids for row in self.findings):
            raise ValueError("Batch findings contain unsupported or repeated evidence IDs.")
        return self


class SkillFrequency(InputModel):
    name: Text
    category: Literal["technical", "tool", "domain", "soft"]
    count: Count
    share: Percentage | None
    evidence: list[SkillEvidence]
    confidence: ConfidenceAssessment

    @model_validator(mode="after")
    def verify_counts(self) -> "SkillFrequency":
        ids = {row.evidence_id for row in self.evidence}
        if self.count != self.confidence.evidence_count or ids != set(self.confidence.evidence_ids) or (
            self.share != percent(self.count, self.confidence.denominator)
        ):
            raise ValueError("Skill frequency does not match unique posting evidence.")
        return self


class SkillsAnalysis(InputModel):
    analyzed_count: Count
    frequencies: list[SkillFrequency]
    contextual_evidence: list[SkillEvidence]
    confidence: ConfidenceAssessment


class AnalysisCoverage(InputModel):
    eligible_count: Count
    snippet_count: Count
    analyzed_count: Count
    analyzed_coverage: Percentage | None
    successful_batches: Count
    failed_batches: Count
    skipped_batches: Count
    llm_calls: Count

    @model_validator(mode="after")
    def check_coverage(self) -> "AnalysisCoverage":
        if not self.analyzed_count <= self.snippet_count <= self.eligible_count or self.analyzed_coverage != percent(
            self.analyzed_count, self.eligible_count
        ):
            raise ValueError("Analysis coverage is inconsistent.")
        return self


class AnalysisEvidenceReference(InputModel):
    provider: Text | None
    source_id: Text | None
    source_url: Text | None
    retrieved_at: datetime | None
    text_source: Literal["snippet", "missing"]


class MarketAnalysisResult(InputModel):
    status: AnalysisStatus
    search_plan: SearchPlan
    source_run_notes: SourceRunNotes | None = None
    preparation: EvidencePreparation
    coverage: AnalysisCoverage
    demand: DemandAnalysis
    compensation: CompensationAnalysis
    skills: SkillsAnalysis
    relevant_evidence_ids: list[Text]
    eligible_evidence_ids: list[Text]
    analyzed_evidence_ids: list[Text]
    evidence_references: dict[str, AnalysisEvidenceReference]
    warnings: list[Text]
    limitations: list[Text]

    @model_validator(mode="after")
    def verify_evidence_links(self) -> "MarketAnalysisResult":
        relevant, eligible, analyzed = (
            set(self.relevant_evidence_ids), set(self.eligible_evidence_ids), set(self.analyzed_evidence_ids)
        )
        if (len(relevant) != len(self.relevant_evidence_ids) or relevant != self.evidence_references.keys()
                or len(relevant) != self.preparation.relevant_count or len(relevant) != self.demand.relevant_unique_count
                or len(eligible) != len(self.eligible_evidence_ids) or not eligible <= relevant
                or set(self.preparation.excluded_by_date) != relevant - eligible
                or len(analyzed) != len(self.analyzed_evidence_ids) or not analyzed <= eligible
                or len(eligible) != self.coverage.eligible_count or self.preparation.eligible_count != len(eligible)
                or len(analyzed) != self.coverage.analyzed_count or self.skills.analyzed_count != len(analyzed)
                or self.demand.successfully_analyzed_count != len(analyzed)
                or self.demand.relevant_unique_count != self.compensation.relevant_count
                or self.demand.analysis_eligible_count != self.compensation.eligible_count
                or self.demand.analysis_eligible_count != len(eligible)):
            raise ValueError("The assembled result has inconsistent evidence counts.")
        expected_status = "insufficient_evidence" if not eligible else "complete" if analyzed == eligible else "partial"
        if self.status != expected_status:
            raise ValueError("Analysis status does not match the verified evidence coverage.")
        if any(row.evidence_id not in eligible for row in self.compensation.observations):
            raise ValueError("A compensation observation points outside eligible evidence.")
        if self.demand.target != self.search_plan.target_postings or (
            self.demand.recency.start_date, self.demand.recency.end_date
        ) != (self.search_plan.start_date, self.search_plan.end_date):
            raise ValueError("Demand metrics do not match the approved search plan.")
        if set(self.skills.confidence.evidence_ids) != analyzed or self.skills.confidence.denominator != len(eligible):
            raise ValueError("Skills confidence does not match successful analysis coverage.")
        skill_ids = {row.evidence_id for row in self.skills.contextual_evidence}
        skill_ids.update(row.evidence_id for skill in self.skills.frequencies for row in skill.evidence)
        if not skill_ids <= analyzed:
            raise ValueError("Skills reference evidence outside successful batches.")
        confidences = (self.demand.confidence, self.compensation.confidence, self.skills.confidence,
                       *(row.confidence for row in self.compensation.groups + self.compensation.seniority_groups))
        if any(not set(value.evidence_ids) <= eligible for value in confidences):
            raise ValueError("Confidence references are outside eligible evidence.")
        if any(not set(value.evidence_ids) <= relevant for value in (
            self.demand.recency.publication_confidence, self.demand.recency.update_confidence,
        )):
            raise ValueError("Recency references are outside the relevant sample.")
        if any(group.share != percent(group.count, len(analyzed)) or group.confidence.denominator != len(analyzed)
               for group in self.skills.frequencies):
            raise ValueError("Skill shares must use the global successful denominator.")
        return self
