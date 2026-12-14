import json
import re
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import unquote
from typing import Annotated

import httpx
from pydantic import BaseModel, StrictInt, TypeAdapter, ValidationError, field_validator

from app.core.config import JOOBLE_URLS, Settings
from app.core.exceptions import ConfigurationError
from app.providers.base import JobSearchPage, JobSearchRequest, ProviderError
from app.schemas.hiring_request import Text
from app.schemas.job_posting import JobPosting

_TIMESTAMP = TypeAdapter(datetime)


class _PrivateJoobleURL(httpx.URL):
    def __str__(self) -> str:
        # HTTPX logs the URL using str(). Its transport reads raw_path for the actual request.
        return f"https://{self.host}/api/[redacted]"

    def __repr__(self) -> str:
        return str(self)


class _JoobleJob(BaseModel):
    id: StrictInt | Text
    title: Text
    link: Text
    source: Text | None = None
    company: Text | None = None
    location: Text | None = None
    salary: Text | None = None
    snippet: Text | None = None
    type: Text | None = None
    updated: datetime | None = None

    @field_validator("source", "company", "location", "salary", "snippet", "type", mode="before")
    @classmethod
    def normalize_empty(cls, value: object) -> object:
        return value if isinstance(value, str) and value.strip() else None

    @field_validator("updated", mode="before")
    @classmethod
    def parse_update(cls, value: object) -> datetime | None:
        if not isinstance(value, str) or not re.match(r"^\d{4}-\d{2}-\d{2}T", value):
            return None
        try:
            return _TIMESTAMP.validate_python(value)
        except ValidationError:
            return None

    def normalize(self) -> JobPosting:
        return JobPosting(
            provider="jooble", source_id=str(self.id), title=self.title, url=self.link,
            source=self.source, employer=self.company, location=self.location,
            salary_text=self.salary, snippet=self.snippet, employment_type=self.type,
            updated_at=self.updated,
        )


class _JoobleResponse(BaseModel):
    jobs: list[object]
    totalCount: object = None


def _retry_after(header: str | None) -> float | None:
    if not header:
        return None
    if header.isascii() and header.isdecimal() and len(header) <= 9:
        return float(header)
    try:
        until = parsedate_to_datetime(header)
        return max(0.0, (until.astimezone(UTC) - datetime.now(UTC)).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return None


class JoobleProvider:
    def __init__(
        self, settings: Settings, client: httpx.Client, timeout: float = 10.0, *, country: str | None = None
    ):
        self._country = country or settings.jooble_country
        if country is None:
            self._base_url = settings.jooble_api_url
            self._key = settings.require_jooble_key()
        else:
            self._base_url, self._key = settings.jooble_region(country)
            if self._key is None:
                raise ConfigurationError(f"Set JOOBLE_{country}_API_KEY for the {country} market.")
        if self._base_url != JOOBLE_URLS.get(self._country):
            raise ConfigurationError("The Jooble endpoint does not match the selected market.")
        if not re.fullmatch(r"[A-Za-z0-9_-]+", self._key.get_secret_value()):
            raise ConfigurationError("The regional Jooble key has an invalid format.")
        self._client = client
        self._timeout = timeout

    def search(self, request: JobSearchRequest) -> JobSearchPage:
        if request.country != self._country:
            raise ProviderError(
                "unsupported_market",
                f"The configured Jooble endpoint serves {self._country}. Configure a key and "
                f"endpoint for {request.country} to search that market.",
            )
        payload = {
            "keywords": request.keywords,
            "location": request.location,
            "radius": "0",
            "page": request.page,
            "ResultOnPage": request.page_size,
        }
        key = self._key.get_secret_value()
        try:
            outgoing = self._client.build_request(
                "POST", self._base_url, json=payload, timeout=self._timeout
            )
            outgoing.url = _PrivateJoobleURL(self._base_url + key)
            response = self._client.send(outgoing, follow_redirects=False)
        except httpx.TimeoutException:
            raise ProviderError("timeout", "Jooble did not respond within the timeout.") from None
        except (httpx.HTTPError, httpx.InvalidURL):
            raise ProviderError("network", "Unable to connect to Jooble.") from None

        status = response.status_code
        if status in {401, 403}:
            raise ProviderError("authentication", "Jooble rejected the regional API credentials.")
        if status == 429:
            raise ProviderError(
                "rate_limit", "Jooble's request limit was reached.", _retry_after(response.headers.get("Retry-After"))
            )
        if status == 404 or 300 <= status < 400:
            raise ProviderError("endpoint", "The Jooble endpoint was not available.")
        if status >= 500:
            raise ProviderError(
                "upstream", "Jooble is temporarily unavailable.", _retry_after(response.headers.get("Retry-After"))
            )
        if status != 200:
            raise ProviderError("request_rejected", "Jooble rejected the search request.")

        try:
            data = _JoobleResponse.model_validate(response.json())
            if type(data.totalCount) is int and data.totalCount < 0:
                raise ValueError("Negative result count.")
            if key in unquote(json.dumps(data.jobs, ensure_ascii=False)):
                raise ValueError("Credential echoed in API response.")
        except (ValidationError, ValueError):
            raise ProviderError("malformed_response", "Jooble returned invalid job data.") from None
        postings = []
        for raw in data.jobs:
            try:
                postings.append(_JoobleJob.model_validate(raw).normalize())
            except ValidationError:
                continue
        if data.jobs and not postings:
            raise ProviderError(
                "malformed_response", "Jooble returned no valid job records.", raw_count=len(data.jobs)
            )

        raw_count = len(data.jobs)
        total = data.totalCount if type(data.totalCount) is int and data.totalCount >= 0 else None
        next_page = None
        if raw_count and (
            raw_count >= request.page_size or (total is not None and request.page * request.page_size < total)
        ):
            next_page = request.page + 1
        return JobSearchPage(
            postings=postings, page=request.page, page_size=request.page_size,
            total_count=total, next_page=next_page,
            raw_count=raw_count if raw_count != len(postings) else None,
        )


def route_jooble(settings: Settings, client: httpx.Client, country: str) -> JoobleProvider:
    if country not in JOOBLE_URLS:
        raise ProviderError("unsupported_market", "Jooble discovery supports India and the United States.")
    try:
        return JoobleProvider(settings, client, country=country)
    except ConfigurationError as error:
        raise ProviderError("missing_credential", str(error)) from None
