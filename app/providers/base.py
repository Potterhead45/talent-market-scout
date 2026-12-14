from typing import Literal, Protocol

from pydantic import Field

from app.schemas.hiring_request import CountryCode, InputModel, Text
from app.schemas.job_posting import JobPosting


class JobSearchRequest(InputModel):
    keywords: Text
    location: Text
    country: CountryCode
    page: int = Field(default=1, ge=1, strict=True)
    page_size: int = Field(default=20, ge=1, strict=True)


class JobSearchPage(InputModel):
    postings: list[JobPosting]
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    total_count: int | None = Field(default=None, ge=0)
    next_page: int | None = Field(default=None, ge=2)
    raw_count: int | None = Field(default=None, ge=0, exclude_if=lambda value: value is None)


ProviderErrorCode = Literal[
    "authentication", "rate_limit", "timeout", "network", "malformed_response",
    "unsupported_market", "missing_credential", "endpoint", "upstream", "request_rejected",
]


class ProviderError(Exception):
    def __init__(
        self, code: ProviderErrorCode, message: str, retry_after: float | None = None, *, raw_count: int = 0
    ):
        self.code = code
        self.retry_after = retry_after
        self.raw_count = raw_count
        super().__init__(message)


class JobsProvider(Protocol):
    def search(self, request: JobSearchRequest) -> JobSearchPage: ...
