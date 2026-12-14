import re
from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_UP

from app.schemas.analysis import CompensationAnalysis, ConfidenceAssessment, SalaryGroup, SalaryObservation, percent
from app.schemas.job_posting import JobPosting

_CURRENCY = r"INR|USD|CAD|AUD|NZD|SGD|EUR|GBP|AED|JPY|US\$|\$|₹|€|£|Rs\.?"
_NUMBER = r"(?:[0-9]{1,3}(?:,[0-9]{2})+,[0-9]{3}|[0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,12})(?:\.[0-9]{1,4})?"
_UNIT = r"lakhs?|lacs?|crores?|thousands?|millions?|lpa|l|cr|k|m"
_PERIOD = (
    r"p\s*\.\s*a\s*\.?|annually|annual|yearly|monthly|weekly|daily|hourly|"
    r"(?:per\s+|a\s+|/\s*)(?:annum|year|month|week|day|hour|hr)"
)


def _amount(position: str) -> str:
    return (rf"(?P<{position}_prefix>{_CURRENCY})?\s*(?P<{position}_number>{_NUMBER})\s*"
            rf"(?P<{position}_unit>{_UNIT})?\s*(?P<{position}_suffix>{_CURRENCY})?")


_PAY = re.compile(
    rf"\s*(?:(?P<kind>advertised|estimated)\s*:?\s+)?"
    rf"(?:base\s+(?:salary|pay)\s*:\s*)?{_amount('first')}"
    rf"(?:\s*(?:[-–—−]|\bto\b)\s*{_amount('second')})?"
    rf"\s*(?P<period>{_PERIOD})?\s*",
    re.IGNORECASE,
)
_HOURS = r"([0-9]{1,2}(?:\.[0-9]{1,2})?)\s*(?:hours?|hrs?)\s*(?:per\s+week|/\s*week)"
_SALARY_HOURS = re.compile(rf"\s*\(\s*{_HOURS}\s*\)\s*$", re.IGNORECASE)
_WORK_HOURS = re.compile(rf"\b(?:work(?:ing)?|scheduled (?:for|to work))\s+{_HOURS}\b", re.IGNORECASE)
_MULTIPLIERS = {
    "lakh": 100_000, "lac": 100_000, "lpa": 100_000, "l": 100_000,
    "crore": 10_000_000, "cr": 10_000_000, "thousand": 1_000, "k": 1_000,
    "million": 1_000_000, "m": 1_000_000,
}


def _currency(marker: str, country: str | None) -> tuple[str | None, str | None]:
    token = marker.upper().rstrip(".")
    if token == "RS":
        return ("INR", "Rs interpreted as INR for an India listing.") if country == "IN" else (None, None)
    if token == "$":
        return ("USD", "Bare dollar symbol interpreted as USD for a US listing.") if country == "US" else (None, None)
    if token == "£":
        return None, None
    return {"₹": "INR", "€": "EUR", "US$": "USD"}.get(token, token), None


def _period(source: str) -> str:
    token = re.sub(r"[.\s]", "", source.casefold())
    if token in {"pa", "annual", "annually", "yearly"} or token.endswith(("annum", "year")):
        return "year"
    return next(period for period in ("month", "week", "day", "hour") if period in token or (
        period == "hour" and token.endswith("hr")
    ) or (period == "day" and token == "daily"))


def _money(value: Decimal) -> float:
    return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _read_text(source: str, job: JobPosting) -> tuple | None:
    match = _PAY.fullmatch(source)
    if not match:
        return None
    units = [(match[f"{side}_unit"] or "").lower().rstrip("s") for side in ("first", "second")]
    markers = [match[f"{side}_{position}"] for side in ("first", "second")
               for position in ("prefix", "suffix") if match[f"{side}_{position}"]]
    explicit = {_currency(marker, job.country)[0] for marker in markers}
    assumptions = [note for marker in markers if (note := _currency(marker, job.country)[1])]
    if None in explicit or len(explicit) > 1 or (job.currency and explicit and job.currency not in explicit):
        return None
    currency = next(iter(explicit), None) or job.currency
    if not currency and ("lpa" in units and job.country == "IN"):
        currency = "INR"
        assumptions.append("LPA interpreted as INR lakhs per annum for an India listing.")
    indian_units = {"lakh", "lac", "lpa", "l", "crore", "cr"}
    if currency != "INR" and any(unit in indian_units for unit in units):
        return None
    stated_period = _period(match["period"]) if match["period"] else None
    if "lpa" in units:
        if stated_period not in {None, "year"}:
            return None
        stated_period = "year"
    if not currency or not (stated_period or job.salary_period):
        return None
    if stated_period and job.salary_period and stated_period != job.salary_period:
        return None
    first, second = units
    second_number = match["second_number"]
    # A suffix at the end of a range applies to both endpoints when the first has no suffix.
    low_multiplier = _MULTIPLIERS.get(first or (second if second_number else ""), 1)
    high_multiplier = _MULTIPLIERS.get(second or first, 1)
    low = Decimal(match["first_number"].replace(",", "")) * low_multiplier
    high = Decimal(second_number.replace(",", "")) * high_multiplier if second_number else low
    kind = (match["kind"] or "").casefold() or job.salary_kind or "unknown"
    return low, high, currency, stated_period or job.salary_period, kind, assumptions


def parse_salary(evidence_id: str, job: JobPosting, snippet: str = "", seniority: str | None = None) -> SalaryObservation | None:
    source = job.salary_text
    supplied_hours = _SALARY_HOURS.search(source or "")
    if source and len(source) <= 300:
        parsed = _read_text(source[:supplied_hours.start()] if supplied_hours else source, job)
        if parsed is None:
            return None
        low, high, currency, period, kind, assumptions = parsed
        method = "explicit_text"
    elif not source and job.currency and job.salary_period and (job.salary_min or job.salary_max):
        low = Decimal(str(job.salary_min or job.salary_max))
        high = Decimal(str(job.salary_max or job.salary_min))
        currency, period, kind = job.currency, job.salary_period, job.salary_kind or "unknown"
        method, assumptions = "provider_structured", []
        if job.salary_min is None or job.salary_max is None:
            assumptions.append("The provider supplied a single compensation amount.")
    else:
        return None
    if not Decimal("0.01") <= low <= high <= Decimal("100000000000000000000"):
        return None
    factor = {"year": 1, "month": 12, "week": 52}.get(period)
    if period == "hour":
        values = {Decimal(value) for value in _WORK_HOURS.findall(snippet)}
        if supplied_hours:
            values.add(Decimal(supplied_hours[1]))
        if len(values) == 1 and 0 < (weekly_hours := next(iter(values))) <= 80:
            factor = weekly_hours * 52
            assumptions.append(f"Annualized using the stated {weekly_hours} hours per week for 52 weeks.")
    elif period in {"month", "week"}:
        assumptions.append(f"Annualized using {factor} {period}s per year.")
    if factor is None:
        assumptions.append("Comparable annual pay is unavailable without a stated work schedule.")
    return SalaryObservation(
        evidence_id=evidence_id, salary_text=source, currency=currency, period=period,
        minimum=_money(low), maximum=_money(high), annual_minimum=_money(low * factor) if factor else None,
        annual_maximum=_money(high * factor) if factor else None,
        annual_midpoint=_money((low + high) * factor / 2) if factor else None,
        kind=kind, method=method, assumptions=list(dict.fromkeys(assumptions)), seniority=seniority,
    )


def confidence(ids: list[str], denominator: int, level: str, limitations: list[str]) -> ConfidenceAssessment:
    return ConfidenceAssessment(
        level=level, evidence_count=len(ids), denominator=denominator, evidence_ids=ids,
        limitations=limitations,
    )


def _quantile(values: list[float], fraction: Decimal) -> float:
    index = (len(values) - 1) * fraction
    lower = int(index)
    upper = min(lower + 1, len(values) - 1)
    left, right = Decimal(str(values[lower])), Decimal(str(values[upper]))
    return _money(left + (right - left) * (index - lower))


def _salary_level(count: int, denominator: int, kind: str | None, limited_source: bool, uncertain_dates: bool) -> str:
    share = percent(count, denominator) or 0
    if count >= 30 and share >= 40 and kind == "advertised" and not limited_source and not uncertain_dates:
        return "High"
    return "Medium" if count >= 10 and share >= 20 and not limited_source else "Low"


def summarize_compensation(
    observations: list[SalaryObservation], text_ids: set[str], relevant: int, eligible: int,
    preferred_currency: str | None, source_limits: list[str], *, uncertain_dates: bool = False,
) -> CompensationAnalysis:
    unique = list({row.evidence_id: row for row in reversed(observations)}.values())
    unique.sort(key=lambda row: row.evidence_id)
    annual = [row for row in unique if row.annual_midpoint is not None]
    groups = defaultdict(list)
    segments = defaultdict(list)
    for row in annual:
        groups[row.currency, row.kind].append(row)
        if row.seniority:
            segments[row.currency, row.kind, row.seniority].append(row)
    limits = [*source_limits, "Annual statistics use posting midpoints within each currency and salary kind."]
    if not annual:
        limits.append("No comparable annual salary observations are available.")
    elif len(annual) == 1:
        limits.append("One observation provides individual evidence only. A market band is unavailable.")
    if any(len(rows) < 10 for rows in groups.values()):
        limits.append("Small salary groups have substantial sampling limitations.")
    if preferred_currency and any(row.currency != preferred_currency for row in unique):
        limits.append("Currency conversion is unavailable. Source currency groups are reported separately.")
    if len(annual) < len(unique):
        limits.append("Some normalized salaries lack the working schedule needed for annualization.")
    if uncertain_dates:
        limits.append("Missing original publication dates limit confidence in salary recency.")

    def summarize(rows: list[SalaryObservation], seniority: str | None = None) -> SalaryGroup:
        values = sorted(row.annual_midpoint for row in rows)
        count, kind = len(rows), rows[0].kind
        p25 = _quantile(values, Decimal(".25")) if count > 1 else None
        p75 = _quantile(values, Decimal(".75")) if count > 1 else None
        return SalaryGroup(
            currency=rows[0].currency, kind=kind, seniority=seniority, count=count,
            minimum=values[0], maximum=values[-1], median=_quantile(values, Decimal(".5")) if count > 1 else None,
            p25=p25, p75=p75, middle_50_band=(p25, p75) if count > 1 else None,
            confidence=confidence([row.evidence_id for row in rows], eligible,
                                  _salary_level(count, eligible, kind, bool(source_limits), uncertain_dates), limits),
        )

    largest = max(groups.values(), key=len, default=[])
    return CompensationAnalysis(
        relevant_count=relevant, eligible_count=eligible, salary_text_count=len(text_ids),
        normalized_count=len(unique), usable_annual_count=len(annual),
        disclosure_coverage=percent(len(text_ids), eligible), usable_coverage=percent(len(annual), eligible),
        observations=unique, unparsed_evidence_ids=sorted(text_ids - {row.evidence_id for row in unique}),
        groups=[summarize(groups[key]) for key in sorted(groups)],
        seniority_groups=[summarize(segments[key], key[2]) for key in sorted(segments) if len(segments[key]) >= 2],
        kind_distribution=dict(Counter(row.kind for row in unique)),
        confidence=confidence([row.evidence_id for row in annual], eligible, _salary_level(
            len(largest), eligible, largest[0].kind if largest else None, bool(source_limits), uncertain_dates,
        ), limits), limitations=limits,
    )
