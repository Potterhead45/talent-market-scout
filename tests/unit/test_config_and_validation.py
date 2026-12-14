from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from langchain_core.exceptions import OutputParserException
from pydantic import ValidationError

from app.cli import main
from app.core.config import Settings, load_settings
from app.core.exceptions import ConfigurationError, ModelError
from app.core.llm import GroqPlanner
from app.schemas.hiring_request import HiringCriteria
from app.schemas.search_plan import SearchPlan


def test_settings_precedence_and_secret_serialization(tmp_path):
    dotenv = tmp_path / ".env"
    dotenv.write_text("DEFAULT_COUNTRY=in\nTARGET_POSTINGS=80\nGROQ_API_KEY=fixture-only\n", encoding="utf-8")
    settings = load_settings(dotenv, {"TARGET_POSTINGS": "125"})
    assert settings.target_postings == 125
    assert settings.default_country == "IN"
    assert settings.require_groq_key().get_secret_value() == "fixture-only"
    assert "fixture-only" not in str(settings)
    assert "groq_api_key" not in settings.model_dump()


def test_missing_credentials_are_lazy_and_clear(tmp_path):
    settings = load_settings(tmp_path / ".env", {})
    with pytest.raises(ConfigurationError, match="Set GROQ_API_KEY"):
        settings.require_groq_key()
    with pytest.raises(ConfigurationError, match="Set JOOBLE_API_KEY"):
        settings.require_jooble_key()


@pytest.mark.parametrize("value", [
    "https://jooble.org/api/fixture-secret",
    "https://jooble.org@other.example/api/",
    "https://jooble.org/api/?key=fixture-secret",
    "http://in.jooble.org/api/",
])
def test_invalid_endpoint_is_sanitized(tmp_path, value):
    with pytest.raises(ConfigurationError, match="JOOBLE_API_URL") as failure:
        load_settings(tmp_path / ".env", {"JOOBLE_API_URL": value})
    assert value not in str(failure.value)


def test_cli_reports_missing_key_without_starting_live_services(monkeypatch, capsys):
    monkeypatch.setattr("app.cli.load_settings", Settings)
    assert main(["Data Analyst, Bangalore"]) == 2
    assert "Set GROQ_API_KEY" in capsys.readouterr().err


def test_model_adapter_sanitizes_invalid_llm_output():
    def bad_output(_messages):
        raise OutputParserException("raw provider body")

    provider = Mock()
    provider.with_structured_output.return_value = SimpleNamespace(invoke=bad_output)
    with pytest.raises(ModelError, match="invalid structured output") as failure:
        GroqPlanner(provider).assess({"request": "Engineer, Texas"})
    assert "raw provider body" not in str(failure.value)


@pytest.fixture
def plan_fields():
    return {
        "canonical_title": "Data Analyst", "title_variants": ["Analytics Analyst"],
        "country": "IN", "location": "Bangalore", "start_date": "2026-11-01",
        "end_date": "2026-11-30", "target_postings": 100, "seniority": "Mid-level",
        "work_arrangement": "remote", "preferred_currency": "INR", "assumptions": [],
    }


@pytest.mark.parametrize("changes", [
    {"start_date": "2026-12-01"}, {"target_postings": 0}, {"country": "India"},
    {"preferred_currency": "$"}, {"work_arrangement": "Full-time"}, {"location": "  "},
])
def test_invalid_search_plans_are_rejected(plan_fields, changes):
    with pytest.raises(ValidationError):
        SearchPlan.model_validate({**plan_fields, **changes})


def test_plan_separates_requested_filters_from_api_support(plan_fields):
    plan_fields["title_variants"] += [
        "data analyst", "analytics analyst", "Data Analyst (UK)", "Analyst",
    ]
    plan = SearchPlan.model_validate(plan_fields)
    assert plan.title_variants == ["Analytics Analyst"]
    assert plan.jooble_filter_support() == {
        "api_query": ["keywords", "location"],
        "configured_endpoint": ["country"],
        "downstream": ["date_range", "seniority", "work_arrangement", "preferred_currency"],
    }


def test_optional_criteria_are_unspecified_by_default():
    assert HiringCriteria(country="US").preferred_currency is None


def test_groq_title_suggestion_cannot_rewrite_approved_plan_fields(plan_fields):
    provider = Mock()
    provider.with_structured_output.return_value = SimpleNamespace(invoke=lambda _: {
        "title_variants": ["Data Analytics Analyst"],
    })
    scope = {key: value for key, value in plan_fields.items() if key not in {"title_variants", "assumptions"}}
    scope["employment_type"] = "full-time"
    result = GroqPlanner(provider).plan(scope)
    assert result.employment_type == "full-time"
    assert result.seniority == "Mid-level"
    assert result.location == "Bangalore"
    assert result.title_variants == ["Data Analytics Analyst"]


def test_invalid_optional_variants_fall_back_to_validated_canonical_scope(plan_fields):
    provider = Mock()
    provider.with_structured_output.return_value = SimpleNamespace(invoke=lambda _: {
        "title_variants": "invalid list",
    })
    scope = {key: value for key, value in plan_fields.items() if key not in {"title_variants", "assumptions"}}
    result = GroqPlanner(provider).plan(scope)
    assert result.canonical_title == "Data Analyst"
    assert result.title_variants == []
    assert not result.variants_available
