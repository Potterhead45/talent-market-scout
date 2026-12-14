import json
import logging

import httpx
import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.providers.base import JobSearchRequest, ProviderError
from app.providers.jooble import route_jooble


def request(country, *, page_size=2):
    return JobSearchRequest(keywords="Data Analyst", location={"IN": "Bangalore", "US": "Texas"}[country],
                            country=country, page_size=page_size)


def test_each_country_uses_only_its_key_and_fixed_endpoint(caplog):
    settings = Settings(
        jooble_in_api_key="synthetic-india", jooble_us_api_key="synthetic-usa", jooble_api_key="synthetic-legacy"
    )
    sent = []

    def handler(req):
        sent.append((req.url.host, req.url.raw_path, json.loads(req.content)["location"]))
        return httpx.Response(200, json={"jobs": []})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client, caplog.at_level(logging.INFO, logger="httpx"):
        for country in ("IN", "US"):
            route_jooble(settings, client, country).search(request(country))
    assert sent == [
        ("in.jooble.org", b"/api/synthetic-india", "Bangalore"),
        ("jooble.org", b"/api/synthetic-usa", "Texas"),
    ]
    assert "synthetic-" not in caplog.text
    assert caplog.text.count("[redacted]") == 2


def test_legacy_region_infers_scope_from_endpoint_and_missing_us_is_explicit():
    settings = Settings(jooble_api_key="synthetic-legacy", jooble_api_url="https://in.jooble.org/api/")
    calls = []

    def handler(req):
        calls.append(req.url.host)
        return httpx.Response(200, json={"jobs": []})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ProviderError, match="JOOBLE_US_API_KEY") as error:
            route_jooble(settings, client, "US")
        assert error.value.code == "missing_credential"
        with pytest.raises(ProviderError) as error:
            route_jooble(settings, client, "CA")
        assert error.value.code == "unsupported_market"
        route_jooble(settings, client, "IN").search(request("IN"))
    assert calls == ["in.jooble.org"]


@pytest.mark.parametrize("fields", [
    {"jooble_in_api_url": "https://jooble.org/api/"},
    {"jooble_us_api_url": "https://other.example/api/"},
    {"jooble_in_api_key": "synthetic-same", "jooble_us_api_key": "synthetic-same"},
    {"jooble_api_key": "synthetic-same", "jooble_us_api_key": "synthetic-same"},
])
def test_rejects_wrong_host_and_same_key_in_two_markets(fields):
    with pytest.raises(ValidationError) as error:
        Settings.model_validate(fields)
    assert "synthetic-same" not in str(error.value)


def test_provider_counts_bad_rows_and_probes_past_an_underreported_total():
    payload = {"totalCount": 1, "jobs": [
        {"id": 1, "title": "Data Analyst", "link": "https://fixture.example/1"},
        {"id": 2, "title": "Data Analyst", "link": "bad-url"},
    ]}
    settings = Settings(jooble_in_api_key="synthetic-india")
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=payload))) as client:
        result = route_jooble(settings, client, "IN").search(request("IN"))
    assert result.total_count == 1
    assert result.raw_count == 2 and len(result.postings) == 1
    assert result.next_page == 2


def test_retry_after_is_parsed_without_copying_response_or_key():
    response = httpx.Response(429, headers={"Retry-After": "90"}, text="synthetic-india")
    settings = Settings(jooble_in_api_key="synthetic-india")
    with httpx.Client(transport=httpx.MockTransport(lambda _: response)) as client:
        with pytest.raises(ProviderError) as error:
            route_jooble(settings, client, "IN").search(request("IN"))
    assert error.value.code == "rate_limit"
    assert error.value.retry_after == 90
    assert "synthetic-india" not in str(error.value)
