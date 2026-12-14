from typing import Literal, TypedDict

from app.providers.base import ProviderErrorCode
from app.schemas.job_posting import JobPosting

CompletionReason = Literal[
    "target_reached", "provider_budget", "tool_round_budget", "queries_exhausted",
    "model_stopped", "model_failure", "provider_failure", "missing_credential", "unsupported_market",
]


class Provenance(TypedDict):
    provider: str
    source_id: str
    source_url: str
    keywords: str
    location: str
    country: str
    page: int
    attempt: int
    retrieved_at: str


class EvidenceRecord(TypedDict):
    posting: JobPosting
    provenance: list[Provenance]


class ProviderIssue(TypedDict):
    code: ProviderErrorCode
    message: str
    attempt: int
    request_number: int
    page: int | None
    retry_after_seconds: float | None
    raw_count: int


class PageRecord(TypedDict):
    keywords: str
    page: int
    page_size: int
    provider_total: int | None
    raw_count: int
    normalized_count: int
    new_source_ids: int
    relevant_total: int
    next_page: int | None
    outcome: str


class SearchAttempt(TypedDict):
    attempt: int
    reason: str
    previous_queries: list[str]
    queries: list[str]
    constraints: dict[str, str | None]
    pages: list[PageRecord]
    remaining_budget: int


class Coverage(TypedDict):
    raw_records: int
    normalized_records: int
    duplicates: int
    unique_records: int
    relevant_records: int
    rejected_records: int
    uncertain_records: int
    distinct_employers: int
    geographic_distribution: dict[str, int]
    field_counts: dict[str, int]
    field_percentages: dict[str, float | None]


class Sufficiency(TypedDict):
    route: Literal["continue", "broaden", "finish"]
    relevant_count: int
    target: int
    remaining_calls: int
    eligible_pages: int
    provider_available: bool
    reason: CompletionReason | None
