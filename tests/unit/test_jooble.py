import json
import logging

import httpx
import pytest

from app.core.config import Settings
from app.core.exceptions import ConfigurationError
from app.providers.base import JobSearchRequest, ProviderError
from app.providers.jooble import JoobleProvider
from app.tools.jobs import build_job_search_tool

KEY = "fixture-only-secret"


@pytest.fixture
def request_data():
    return JobSearchRequest(keywords="Data Analyst", location="Bangalore", country="IN", page_size=2)


def make_provider(handler, **client_options):
    client = httpx.Client(transport=httpx.MockTransport(handler), **client_options)
    return JoobleProvider(Settings(jooble_api_key=KEY), client), client


def test_parses_typed_postings_and_pagination(request_data, caplog):
    def respond(req):
        assert req.url.raw_path == b"/api/fixture-only-secret"
        assert req.url.host == "in.jooble.org"
        assert json.loads(req.content) == {
            "keywords": "Data Analyst", "location": "Bangalore", "radius": "0", "page": 1,
            "ResultOnPage": 2,
        }
        assert req.extensions["timeout"]["read"] == 10.0
        return httpx.Response(200, json={"totalCount": 5, "jobs": [{
            "id": 9274618836473902271, "title": "Test Analyst", "location": "Bangalore",
            "company": "Example Employer", "salary": "100,000 INR",
            "snippet": "Fixture description", "updated": "2026-11-15T10:30:00.1234567Z",
            "link": "https://in.jooble.org/jdp/123", "source": "Fixture Board", "type": "Full-time",
        }]})

    provider, client = make_provider(respond)
    with client, caplog.at_level(logging.INFO, logger="httpx"):
        page = provider.search(request_data)
    assert "[redacted]" in caplog.text
    assert KEY not in caplog.text
    assert (page.page, page.page_size, page.total_count, page.next_page) == (1, 2, 5, 2)
    posting = page.postings[0]
    assert posting.source_id == "9274618836473902271"
    assert posting.title == "Test Analyst"
    assert posting.employer == "Example Employer"
    assert posting.location == "Bangalore"
    assert posting.salary_text == "100,000 INR"
    assert posting.currency is None
    assert posting.updated_at.year == 2026
    assert posting.posted_at is None
    assert str(posting.url) == "https://in.jooble.org/jdp/123"


def test_missing_optional_fields_and_total_are_allowed(request_data):
    provider, client = make_provider(lambda _: httpx.Response(200, json={"jobs": [{
        "id": "a101", "title": "Test Analyst", "link": "https://in.jooble.org/jdp/123",
        "salary": " ", "updated": "",
    }]}))
    with client:
        page = provider.search(request_data.model_copy(update={"page_size": 1}))
    assert page.total_count is None
    assert page.next_page == 2
    assert page.postings[0].employer is None
    assert page.postings[0].location is None
    assert page.postings[0].salary_text is None
    assert page.postings[0].updated_at is None


@pytest.mark.parametrize(("status", "code"), [
    (401, "authentication"), (403, "authentication"), (404, "endpoint"),
    (429, "rate_limit"), (500, "upstream"), (400, "request_rejected"), (302, "endpoint"),
])
def test_status_failures_never_expose_request_or_body(request_data, status, code):
    provider, client = make_provider(
        lambda _: httpx.Response(status, text=KEY, headers={"location": "https://other.example"}),
        follow_redirects=True,
    )
    with client, pytest.raises(ProviderError) as failure:
        provider.search(request_data)
    assert failure.value.code == code
    assert KEY not in str(failure.value)


@pytest.mark.parametrize(("exception_type", "code"), [
    (httpx.ReadTimeout, "timeout"), (httpx.ConnectError, "network"),
])
def test_transport_error_is_sanitized(request_data, exception_type, code):
    def fail(req):
        raise exception_type(KEY, request=req)

    provider, client = make_provider(fail)
    with client, pytest.raises(ProviderError) as error:
        provider.search(request_data)
    assert error.value.code == code
    assert KEY not in str(error.value)
    assert error.value.__suppress_context__


@pytest.mark.parametrize("body", [
    b"<!doctype html>",
    b'{"totalCount": -1, "jobs": []}',
    b'{"totalCount": 3}',
    b'{"jobs": [{"id": 1, "title": "test", "link": "javascript:bad"}]}',
    b'{"jobs": [{"id": 1, "title": "fixture-only-secret", "link": "https://example.org/"}]}',
])
def test_malformed_responses_are_rejected(request_data, body):
    provider, client = make_provider(lambda _: httpx.Response(200, content=body))
    with client, pytest.raises(ProviderError) as error:
        provider.search(request_data)
    assert error.value.code == "malformed_response"
    assert KEY not in str(error.value)


def test_provider_refuses_country_mismatch_before_using_key(request_data):
    def unexpected(_req):
        pytest.fail("A country mismatch must not make an HTTP request.")

    provider, client = make_provider(unexpected)
    with client, pytest.raises(ProviderError) as error:
        provider.search(request_data.model_copy(update={"country": "US"}))
    assert error.value.code == "unsupported_market"


def test_provider_requires_jooble_key():
    with httpx.Client() as client, pytest.raises(ConfigurationError, match="Set JOOBLE_API_KEY"):
        JoobleProvider(Settings(), client)


def test_langchain_jobs_tool_runs_one_typed_request(request_data):
    provider, client = make_provider(lambda _: httpx.Response(200, json={"totalCount": 0, "jobs": []}))
    with client:
        result = build_job_search_tool(provider).invoke(request_data.model_dump(mode="json"))
    assert result == {
        "postings": [], "page": 1, "page_size": 2, "total_count": 0, "next_page": None,
    }
