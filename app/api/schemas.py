from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints

from app.schemas.hiring_request import HiringCriteria, InputModel
from app.schemas.search_plan import SearchPlan

RunStatus = Literal[
    "running", "discovering", "analyzing", "generating_report", "awaiting_clarification",
    "cancelling", "cancelled", "failed", "completed", "completed_with_limitations",
]
DemoID = Literal["bangalore", "texas", "zero-evidence", "hyderabad", "houston", "bengaluru-product"]
BrokerMode = Literal["demo", "live", "imported"]


class NewRun(InputModel):
    request: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=1600)]
    mode: Literal["demo", "live"] = "demo"
    example_id: DemoID | None = None
    target_postings: Annotated[int, Field(strict=True, ge=1, le=100)] | None = None
    max_provider_calls: Annotated[int, Field(strict=True, ge=1, le=12)] | None = None
    max_analysis_calls: Annotated[int, Field(strict=True, ge=0, le=20)] | None = None


class ResumeRun(InputModel):
    revision: UUID
    answers: Annotated[list[Annotated[str, StringConstraints(strip_whitespace=True, max_length=700)]],
                       Field(min_length=1, max_length=3)]


class Clarification(InputModel):
    revision: UUID
    questions: list[str]
    choices: dict[int, list[str]]
    attempt: int


class Counts(InputModel):
    provider_requests: int | None = None
    raw_postings: int | None = None
    unique_postings: int | None = None
    relevant_postings: int | None = None
    rejected_postings: int | None = None
    current_batch: int | None = None
    total_batches: int | None = None
    analyzed_postings: int | None = None


class SearchProgress(InputModel):
    attempt: int
    pages: int
    reason: str


class ProgressEvent(InputModel):
    sequence: int
    stage: str
    label: str
    state: Literal["started", "finished", "waiting", "notice"]


class APIProblem(InputModel):
    code: str
    message: str


class ErrorResponse(InputModel):
    error: APIProblem


class RunSnapshot(InputModel):
    id: UUID
    mode: BrokerMode
    request: str | None
    status: RunStatus
    updated_at: datetime
    stage: str | None
    criteria: HiringCriteria | None
    plan: SearchPlan | None
    clarification: Clarification | None
    counts: Counts
    attempts: list[SearchProgress]
    events: list[ProgressEvent]
    report_available: bool
    warnings: list[str]
    error: APIProblem | None


class Capabilities(InputModel):
    demo_enabled: Literal[True] = True
    live_enabled: bool
    live_markets: list[str]
    report_import_enabled: bool = True
    session_ttl_minutes: int
    limits: dict[str, int]


class Example(InputModel):
    id: DemoID
    title: str
    request: str
    description: str
    workflow: Literal["complete", "clarification", "empty"]
    synthetic: Literal[True] = True
