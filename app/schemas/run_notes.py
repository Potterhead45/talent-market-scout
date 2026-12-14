from typing import Annotated

from pydantic import Field, model_validator

from app.schemas.discovery import ProviderIssue, SearchAttempt
from app.schemas.hiring_request import ClarificationTurn, HiringCriteria, InputModel, Text

_Count = Annotated[int, Field(ge=0)]
_ReasonCounts = dict[Text, Annotated[int, Field(gt=0)]]


class DiscoveryCounts(InputModel):
    raw_records: _Count
    normalized_records: _Count
    duplicates: _Count
    unique_records: _Count
    relevant_records: _Count
    rejected_records: _Count
    uncertain_records: _Count

    @model_validator(mode="after")
    def counts_match(self) -> "DiscoveryCounts":
        if (self.raw_records < self.normalized_records or self.normalized_records != self.unique_records + self.duplicates
                or self.unique_records != self.relevant_records + self.uncertain_records + self.rejected_records):
            raise ValueError("Discovery counts are inconsistent.")
        return self


class SourceRunNotes(InputModel):
    original_request: Text | None = None
    clarification_history: list[ClarificationTurn] | None = None
    clarification_attempts: _Count | None = None
    interpreted_criteria: HiringCriteria | None = None
    discovery_counts: DiscoveryCounts | None = None
    rejection_reasons: _ReasonCounts | None = Field(default=None, exclude_if=lambda value: value is None)
    uncertainty_reasons: _ReasonCounts | None = Field(default=None, exclude_if=lambda value: value is None)
    search_attempts: list[SearchAttempt] | None = None
    provider_requests: _Count | None = None
    tool_rounds: _Count | None = None
    planning_llm_calls: _Count | None = None
    provider_errors: list[ProviderIssue] | None = None
    provider_error_count: _Count | None = None
    completion_reason: Text | None = None
    warnings: list[Text] | None = None

    @model_validator(mode="after")
    def history_counts(self) -> "SourceRunNotes":
        if self.clarification_history is not None and self.clarification_attempts != len(self.clarification_history):
            raise ValueError("Clarification history and attempt count disagree.")
        if self.provider_errors is not None and self.provider_error_count != len(self.provider_errors):
            raise ValueError("Provider error history and count disagree.")
        if self.discovery_counts is not None:
            for reasons, count in (
                (self.rejection_reasons, self.discovery_counts.rejected_records),
                (self.uncertainty_reasons, self.discovery_counts.uncertain_records),
            ):
                if reasons is not None and (sum(reasons.values()) < count or any(value > count for value in reasons.values())):
                    raise ValueError("Eligibility reason counts disagree with the discovery counts.")
        return self
