"""Explicit, bounded live smoke tests. Only diagnostics and field presence are printed."""

import argparse
from datetime import date, timedelta

import groq
import httpx
from pydantic import ValidationError

from app.core.config import Settings, load_settings
from app.core.exceptions import ConfigurationError, ModelError
from app.core.llm import GroqPlanner, build_chat_model
from app.providers.base import JobSearchRequest, ProviderError
from app.providers.jooble import route_jooble
from app.tools.jobs import build_job_search_tool


def check_structured_output(model):
    planner = GroqPlanner(model)
    today = date.today()
    assessment = planner.assess({
        "request": "Data Analyst, Bangalore", "clarifications": [],
        "reference_date": today.isoformat(),
    })
    if assessment.clarification_required or assessment.criteria.country != "IN":
        raise ModelError("The clarity smoke request did not resolve to India.")
    scope = {
        "canonical_title": assessment.criteria.role,
        "country": "IN", "location": assessment.criteria.location, "seniority": None,
        "work_arrangement": None, "preferred_currency": None, "target_postings": 100,
        "start_date": (today - timedelta(days=29)).isoformat(), "end_date": today.isoformat(),
    }
    plan = planner.plan(scope).model_dump(mode="json")
    if any(plan[name] != value for name, value in scope.items()):
        raise ModelError("The structured search plan changed the approved smoke-test scope.")


def verify_groq(settings: Settings) -> bool:
    step = "configuration"
    try:
        model = build_chat_model(settings)
        step = "authentication, configured model and basic text"
        text = model.invoke("Reply with the single word READY.").text
        if text.strip().strip(".").casefold() != "ready":
            raise ModelError("The model returned unexpected text.")
        print(f"Groq {step}: passed.")

        step = "model-controlled LangChain tool calling"
        tool = build_job_search_tool()
        reply = model.bind_tools([tool]).invoke(
            "Use the search_jobs tool for Data Analyst postings in Bangalore, India (IN). "
            "Use page 1 and page_size 2. Select the tool instead of writing a text reply."
        )
        if len(reply.tool_calls) != 1 or reply.tool_calls[0]["name"] != tool.name:
            raise ModelError("The model did not issue the expected tool call.")
        request = JobSearchRequest.model_validate(reply.tool_calls[0]["args"])
        if request.country != "IN" or request.page != 1 or request.page_size != 2:
            raise ModelError("The model selected the wrong market or pagination.")
        print(f"Groq {step}: passed.")

        step = "Pydantic structured clarity assessment and search plan"
        check_structured_output(model)
        print(f"Groq {step}: passed.")
        return True
    except ConfigurationError as error:
        print(f"Groq {step}: blocked. {error}")
    except (groq.APIConnectionError, groq.APITimeoutError):
        print(f"Groq {step}: blocked by a connection failure or timeout.")
    except groq.APIStatusError as error:
        print(f"Groq {step}: failed with HTTP {error.status_code}.")
    except (ModelError, ValidationError, groq.APIError, ValueError):
        print(f"Groq {step}: failed validation or could not complete the request.")
    return False


def verify_market(settings: Settings, client: httpx.Client, country: str) -> bool:
    location = {"US": "Austin, TX", "IN": "Bangalore"}[country]
    try:
        provider = route_jooble(settings, client, country)
        request = JobSearchRequest(keywords="Data Analyst", location=location, country=country, page_size=2)
        first_page = provider.search(request)
        fields = ("source_id", "title", "employer", "location", "salary_text", "currency",
                  "snippet", "posted_at", "updated_at", "source", "url")
        present = [name for name in fields if any(getattr(job, name) for job in first_page.postings)]
        print(f"Jooble {country} authentication and response schema: passed. "
              f"Postings returned: {bool(first_page.postings)}. Total count available: "
              f"{first_page.total_count is not None}.")
        print(f"Jooble {country} populated fields: {', '.join(present) or 'none'}.")
        if not first_page.postings:
            print(f"Jooble {country} geographic and listing field validation: inconclusive (empty page).")
            return False
        geographic_match = any(
            any(city in (job.location or "").casefold() for city in (
                ("austin",) if country == "US" else ("bangalore", "bengaluru")
            ))
            for job in first_page.postings
        )
        print(f"Jooble {country} query city represented: {geographic_match}.")
        if first_page.next_page is not None:
            second_page = provider.search(request.model_copy(update={"page": first_page.next_page}))
            first_ids = {job.source_id for job in first_page.postings}
            second_ids = {job.source_id for job in second_page.postings}
            paging = bool(second_ids - first_ids)
            print(f"Jooble {country} page 2 returned new source IDs: {paging}.")
            return paging and geographic_match
        print(f"Jooble {country} pagination: inconclusive (no next page advertised).")
        return False
    except ConfigurationError as error:
        print(f"Jooble {country}: blocked. {error}")
    except ProviderError as error:
        outcome = "blocked" if error.code in {"network", "timeout", "missing_credential"} else "failed"
        print(f"Jooble {country}: {outcome} [{error.code}]. {error}")
    return False


def verify_jooble(settings: Settings, country: str | None) -> bool:
    with httpx.Client(transport=httpx.HTTPTransport(retries=0)) as client:
        return verify_market(settings, client, country or settings.jooble_country)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", choices=["groq", "jooble"], help="Check one provider.")
    parser.add_argument("--country", choices=["IN", "US"], help="Jooble market to verify.")
    args = parser.parse_args(argv)
    try:
        settings = load_settings()
    except ConfigurationError as error:
        print(f"Live verification blocked. {error}")
        return 2
    results = []
    if args.only != "jooble":
        print("Groq budget: at most four chat requests, with no automatic retries.")
        results.append(verify_groq(settings))
    if args.only != "groq":
        print("Jooble budget: at most two POSTs using the selected market's credentials.")
        results.append(verify_jooble(settings, args.country))
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
