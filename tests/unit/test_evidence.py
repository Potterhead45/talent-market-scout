from datetime import UTC, datetime

import pytest

from app.agents.evidence import EvidenceIndex, canonical_url, classify, coverage
from app.providers.normalization import normalize_posting
from app.schemas.job_posting import JobPosting
from app.schemas.search_plan import SearchPlan

NOW = datetime(2026, 12, 14, tzinfo=UTC)


def job(identifier="one", **updates):
    return JobPosting.model_validate({
        "provider": "fixture", "source_id": identifier, "title": "Data Analyst",
        "employer": "Synthetic Company", "location": "Bengaluru",
        "url": f"https://fixture.example/jobs/{identifier}", **updates,
    })


def plan(**updates):
    return SearchPlan.model_validate({
        "canonical_title": "Data Analyst", "title_variants": [], "country": "IN", "location": "Bangalore",
        "start_date": "2026-11-29", "end_date": "2026-12-14", "target_postings": 20, "assumptions": [],
        **updates,
    })


def provenance(posting, *, attempt=1, page=1):
    return {
        "provider": posting.provider, "source_id": posting.source_id, "source_url": str(posting.url),
        "keywords": '"Data Analyst"', "location": "Bangalore", "country": "IN", "page": page,
        "attempt": attempt, "retrieved_at": NOW.isoformat(),
    }


def test_identifier_then_tracking_cleaned_url_merge_while_preserving_requisition_parameters():
    index = EvidenceIndex({})
    url = "https://fixture.example/job?req=15&utm_source=fixture"
    a = job(url=url, employer=None)
    same_id = job(url="https://fixture.example/changed", snippet="Additional synthetic evidence")
    same_url = job("two", url="https://fixture.example/job?fbclid=x&req=15#share")
    distinct = job("three", url="https://fixture.example/job?req=16")
    assert canonical_url(url) == "https://fixture.example/job?req=15"
    assert index.add(a, provenance(a))
    evidence_id = next(iter(index.records))
    index = EvidenceIndex(index.records)
    assert not index.add(same_id, provenance(same_id, page=2))
    assert not index.add(same_url, provenance(same_url, attempt=2))
    assert index.add(distinct, provenance(distinct))
    assert index.records[evidence_id]["posting"].employer == "Synthetic Company"
    assert [p["source_id"] for p in index.records[evidence_id]["provenance"]] == ["one", "one", "two"]
    assert len(index.records) == 2


def test_conservative_fingerprint_requires_requisition_and_employer():
    index = EvidenceIndex({})
    a = normalize_posting(job(snippet="Our requisition ID: REQ-8150"), "IN", NOW)
    b = normalize_posting(job(
        "two", title=" DATA    ANALYST ", employer=" synthetic company ", location=" BENGALURU ",
        snippet="Apply using requisition number req-8150",
    ), "IN", NOW)
    distinct = normalize_posting(job("three", snippet="Our requisition ID: REQ-8151"), "IN", NOW)
    absent_employer = normalize_posting(job("four", employer=None, snippet=a.snippet), "IN", NOW)
    similar_without_ref = normalize_posting(job("five", snippet="Same role and location."), "IN", NOW)
    assert index.add(a, provenance(a))
    assert not index.add(b, provenance(b))
    for posting in (distinct, absent_employer, similar_without_ref):
        assert index.add(posting, provenance(posting))
    assert len(index.records) == 4


@pytest.mark.parametrize(("fields", "scope", "rejection", "uncertainty"), [
    ({"title": "Financial Analyst"}, {}, "role_mismatch", None),
    ({"title": "Software Engineer", "location": "Austin, TX", "country": "US"},
     {"canonical_title": "Mechanical Engineer", "country": "US", "location": "Texas"}, "role_mismatch", None),
    ({"location": "Mumbai"}, {}, "location_mismatch", None),
    ({"location": "Dallas, GA", "country": "US"}, {"country": "US", "location": "Texas"},
     "location_mismatch", None),
    ({"location": "Austin, TX", "country": "US"}, {"country": "US", "location": "Texas"}, None, None),
    ({"location": "Austin, TX", "country": "US"}, {"country": "US", "location": "Dallas, Texas"},
     "location_mismatch", None),
    ({"location": "Bengaluru, Canada"}, {}, "country_mismatch", None),
    ({"location": None}, {}, None, "location_unknown"),
    ({"title": "Senior Data Analyst"}, {"seniority": "junior"}, "seniority_mismatch", None),
    ({"title": "Data Analyst (onsite)"}, {"work_arrangement": "remote"}, "arrangement_mismatch", None),
    ({"title": "Data Analyst (not remote)"}, {"work_arrangement": "remote"}, "arrangement_mismatch", None),
    ({"employment_type": "Contract"}, {"employment_type": "full-time"}, "employment_type_mismatch", None),
    ({"employment_type": None, "employer": None}, {"employment_type": "full-time"},
     None, "employment_type_unconfirmed"),
    ({"employer": None, "salary_text": None, "snippet": None}, {}, None, None),
    ({"posted_at": "2026-10-15T00:00:00Z", "updated_at": "2026-12-14T00:00:00Z"}, {},
     "publication_date_outside_scope", None),
])
def test_conservative_eligibility(fields, scope, rejection, uncertainty):
    search_plan = plan(**scope)
    record = normalize_posting(job(**fields), search_plan.country, NOW)
    actual_rejections, actual_uncertainties = classify(record, search_plan, explicit_dates=False)
    assert actual_rejections == ([rejection] if rejection else [])
    assert actual_uncertainties == ([uncertainty] if uncertainty else [])


def test_missing_original_publication_date_is_not_filled_from_update():
    record = normalize_posting(job(updated_at=NOW), "IN", NOW)
    assert record.posted_at is None
    assert classify(record, plan(), explicit_dates=True) == ([], ["publication_date_unknown"])


@pytest.mark.parametrize(("location", "rejections", "uncertainties"), [
    ("Austin, TX 78701, USA", [], []),
    ("Dallas, Georgia, United States", ["location_mismatch"], []),
    ("Toronto, Canada", ["country_mismatch"], []),
    ("United States", [], ["location_unconfirmed"]),
])
def test_texas_scope_with_country_suffix_matches_only_confirmed_locations(location, rejections, uncertainties):
    scope = plan(country="US", location="Texas, United States")
    assert classify(job(location=location, country="US"), scope, explicit_dates=False) == (rejections, uncertainties)


def test_coverage_uses_relevant_unique_records_and_only_usable_explicit_salary_units():
    index = EvidenceIndex({})
    records = [
        job("one", salary_text="INR 1,00,000 – 1,25,000 per month", updated_at=NOW, snippet="synthetic"),
        job("two", salary_text="$80,000 per year", employer=None),
        job("three", salary_text="US$ 70,000 per year", salary_kind="estimated", posted_at=NOW),
        job("four", salary_text=None, location="Mumbai", title="Financial Analyst"),
    ]
    for posting in records:
        value = normalize_posting(posting, "IN", NOW)
        index.add(value, provenance(value))
    relevant = list(index.records)[:3]
    rejected = {list(index.records)[-1]: ["role_mismatch"]}
    data = coverage(index.records, relevant, rejected, {}, raw=6, normalized=5)
    assert data["raw_records"] == 6 and data["normalized_records"] == 5
    assert data["duplicates"] == 1 and data["unique_records"] == 4
    assert data["field_counts"] == {
        "employer": 2, "salary_text": 3, "usable_salary": 1, "currency": 2, "salary_period": 3,
        "publication_date": 1, "update_timestamp": 1, "snippet": 1,
    }
    assert data["field_percentages"]["usable_salary"] == 33.33
    assert data["distinct_employers"] == 1
    assert data["geographic_distribution"] == {"bengaluru": 3}
    assert index.records[relevant[0]]["posting"].salary_min == 100_000
    assert index.records[relevant[0]]["posting"].salary_max == 125_000
    assert index.records[relevant[1]]["posting"].currency is None
    assert index.records[relevant[1]]["posting"].salary_period == "year"
    assert coverage({}, [], {}, {}, 0, 0)["field_percentages"]["salary_text"] is None
