import pytest

from app.analysis.compensation import parse_salary, summarize_compensation
from app.schemas.job_posting import JobPosting


def posting(text, country, **updates):
    return JobPosting.model_validate({
        "provider": "synthetic", "source_id": "test", "title": "Data Analyst",
        "url": "https://fixture.example/job", "country": country, "salary_text": text, **updates,
    })


@pytest.mark.parametrize(("text", "country", "currency", "period", "low", "high", "annual"), [
    ("Rs 3 - 6 lakhs p.a.", "IN", "INR", "year", 300_000, 600_000, 450_000),
    ("₹6–8 LPA", "IN", "INR", "year", 600_000, 800_000, 700_000),
    ("6–8 LPA", "IN", "INR", "year", 600_000, 800_000, 700_000),
    ("INR 1.2 - 1.5 crore per annum", "IN", "INR", "year", 12_000_000, 15_000_000, 13_500_000),
    ("INR 600,000 per annum", "IN", "INR", "year", 600_000, 600_000, 600_000),
    ("50,000 INR per month", "IN", "INR", "month", 50_000, 50_000, 600_000),
    ("₹25,000/month", "IN", "INR", "month", 25_000, 25_000, 300_000),
    ("INR 12,34,567 annually", "IN", "INR", "year", 1_234_567, 1_234_567, 1_234_567),
    ("$80,000–$110,000 per year", "US", "USD", "year", 80_000, 110_000, 95_000),
    ("USD 90000 annually", "US", "USD", "year", 90_000, 90_000, 90_000),
    ("$45 per hour", "US", "USD", "hour", 45, 45, None),
    ("$2,000 per week", "US", "USD", "week", 2000, 2000, 104_000),
    ("USD 1.2 - 1.4 million annually", "US", "USD", "year", 1_200_000, 1_400_000, 1_300_000),
    ("EUR 70k annually", "US", "EUR", "year", 70_000, 70_000, 70_000),
])
def test_explicit_salary_formats(text, country, currency, period, low, high, annual):
    result = parse_salary("evidence", posting(text, country))
    assert result.salary_text == text
    assert result.evidence_id == "evidence"
    assert result.method == "explicit_text"
    assert (result.currency, result.period, result.minimum, result.maximum, result.annual_midpoint) == (
        currency, period, low, high, annual,
    )
    if text.startswith(("Rs", "$")) or " LPA" in text and not text.startswith("₹"):
        assert any("interpreted" in assumption for assumption in result.assumptions)


@pytest.mark.parametrize(("text", "country"), [
    ("Rs 6 - 3 lakhs p.a.", "IN"), ("₹-25,000/month", "IN"), ("₹0/month", "IN"),
    ("$80,000 per year", "IN"), ("Rs 80,000/year", "US"), ("INR 600000", "IN"),
    ("$45", "US"), ("USD 80k - INR 90k per year", "US"), ("3 - 6 years of experience", "IN"),
    ("USD 9000 annual bonus", "US"), ("Bonus: USD 90k per year", "US"),
    ("INR 6 LPA/month", "IN"), ("DOE", "US"), ("USD 600000000000000000000000 per year", "US"),
])
def test_invalid_or_uncomparable_salary_text_is_never_guessed(text, country):
    assert parse_salary("evidence", posting(text, country)) is None


def test_hourly_part_time_requires_an_explicit_nonconflicting_schedule():
    job = posting("$45 per hour", "US", employment_type="Part-time")
    assert parse_salary("a", job, "Part-time employment.").annual_midpoint is None
    assert parse_salary("a", job, "Work 20 hours per week.").annual_midpoint == 46_800
    assert parse_salary("a", job, "Work 15 hours per week or work 25 hours per week.").annual_midpoint is None
    assert parse_salary("a", posting("$45 per hour (20 hours per week)", "US")).annual_midpoint == 46_800


def test_explicit_structured_values_remain_available_without_a_snippet():
    source = posting(None, "IN", currency="INR", salary_period="month", salary_min=50_000, salary_kind="advertised")
    result = parse_salary("a", source)
    assert (result.method, result.kind, result.annual_midpoint) == ("provider_structured", "advertised", 600_000)


def test_global_linear_percentiles_deduplicate_and_separate_currency_and_kind():
    values = [parse_salary(str(i), posting(f"USD {number} annually", "US")) for i, number in enumerate(
        (40_000, 100_000, 20_000, 80_000)
    )]
    values.extend([
        values[0], parse_salary("in", posting("INR 600,000 per annum", "IN")),
        parse_salary("est", posting("Estimated USD 115000 annually", "US")),
        parse_salary("hour", posting("$45 per hour", "US")),
    ])
    text_ids = {row.evidence_id for row in values} | {"bad"}
    result = summarize_compensation(values, text_ids, relevant=10, eligible=8, preferred_currency="USD", source_limits=[])
    assert result.disclosure_coverage == 100 and result.usable_coverage == 75
    assert result.normalized_count == 7 and result.usable_annual_count == 6
    assert result.unparsed_evidence_ids == ["bad"]
    groups = {(group.currency, group.kind): group for group in result.groups}
    group = groups["USD", "unknown"]
    assert (group.minimum, group.maximum, group.median, group.p25, group.p75, group.middle_50_band) == (
        20_000, 100_000, 60_000, 35_000, 85_000, (35_000, 85_000),
    )
    assert groups["USD", "estimated"].median is None
    assert groups["INR", "unknown"].middle_50_band is None
    assert all(group.confidence.level == "Low" for group in result.groups)
    assert any("conversion is unavailable" in item for item in result.limitations)


def test_zero_salaries_return_unavailable_statistics_and_coverage_with_no_denominator():
    result = summarize_compensation([], set(), 0, 0, None, [])
    assert result.groups == result.observations == []
    assert result.usable_coverage is None and result.disclosure_coverage is None
    assert result.confidence.level == "Low"


def test_one_salary_reports_observation_but_no_market_band():
    result = summarize_compensation(
        [parse_salary("salary", posting("Rs 3 - 6 lakhs p.a.", "IN"))], {"salary"}, 6, 6, "INR", [],
    )
    assert result.usable_coverage == 16.67
    assert result.observations[0].annual_midpoint == 450_000
    assert result.groups[0].median is None and result.groups[0].middle_50_band is None
    assert result.confidence.level == "Low"


def test_seniority_and_percentile_confidence_use_distinct_comparable_evidence():
    values = [parse_salary(str(index), posting(f"Advertised USD {amount} per year", "US"),
                           seniority="mid" if index < 30 else "senior")
              for index, amount in enumerate([100_000] * 30 + [200_000, 2_000_000])]
    evidence_ids = {row.evidence_id for row in values}
    summary = summarize_compensation(values, evidence_ids, 40, 40, "USD", [])
    mid, senior = summary.seniority_groups
    assert (mid.seniority, mid.count, mid.confidence.level, mid.middle_50_band) == (
        "mid", 30, "High", (100_000, 100_000),
    )
    assert (senior.seniority, senior.count, senior.confidence.level, senior.middle_50_band) == (
        "senior", 2, "Low", (650_000, 1_550_000),
    )
    assert summary.groups[0].maximum == 2_000_000
    uncertain = summarize_compensation(values, evidence_ids, 40, 40, "USD", [], uncertain_dates=True)
    assert uncertain.seniority_groups[0].confidence.level == "Medium"
