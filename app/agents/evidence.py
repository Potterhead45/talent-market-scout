import re
from collections import Counter
from uuid import NAMESPACE_URL, uuid5
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app.providers.normalization import label, location_label, words
from app.schemas.discovery import Coverage, EvidenceRecord, Provenance
from app.schemas.job_posting import JobPosting
from app.schemas.search_plan import SearchPlan

_TRACKING = {"gclid", "fbclid", "msclkid", "mc_cid", "mc_eid"}
_COUNTRIES = {
    "IN": {"india"}, "US": {"united states", "united states of america", "usa", "us"},
    "CA": {"canada"}, "GB": {"united kingdom", "uk"}, "AU": {"australia"},
    "DE": {"germany"}, "SG": {"singapore"}, "AE": {"united arab emirates", "uae"},
}
_STATES = {
    "alabama": "al", "alaska": "ak", "arizona": "az", "arkansas": "ar", "california": "ca",
    "colorado": "co", "connecticut": "ct", "delaware": "de", "florida": "fl", "georgia": "ga",
    "hawaii": "hi", "idaho": "id", "illinois": "il", "indiana": "in", "iowa": "ia",
    "kansas": "ks", "kentucky": "ky", "louisiana": "la", "maine": "me", "maryland": "md",
    "massachusetts": "ma", "michigan": "mi", "minnesota": "mn", "mississippi": "ms",
    "missouri": "mo", "montana": "mt", "nebraska": "ne", "nevada": "nv", "new hampshire": "nh",
    "new jersey": "nj", "new mexico": "nm", "new york": "ny", "north carolina": "nc",
    "north dakota": "nd", "ohio": "oh", "oklahoma": "ok", "oregon": "or", "pennsylvania": "pa",
    "rhode island": "ri", "south carolina": "sc", "south dakota": "sd", "tennessee": "tn",
    "texas": "tx", "utah": "ut", "vermont": "vt", "virginia": "va", "washington": "wa",
    "west virginia": "wv", "wisconsin": "wi", "wyoming": "wy", "district of columbia": "dc",
}
_ALIASES = (
    {"bangalore", "bengaluru"}, {"mumbai", "bombay"}, {"chennai", "madras"},
    {"kolkata", "calcutta"},
)
_JOB_REF = re.compile(
    r"\b(?:requisition|req|vacancy)\s*(?:id|no\.?|number|#)\s*[:#-]?\s*"
    r"([a-z0-9][a-z0-9_-]{3,30})\b", re.IGNORECASE
)
_ROLE_EQUIVALENTS = {
    "data analyst": {"data analysis analyst", "data analytics analyst", "analyst data analytics"},
    "mechanical engineer": {"mechanical engineering specialist"},
}
_SENIORITY = {
    "entry": {"entry", "entry level", "junior", "jr", "graduate"},
    "mid": {"mid", "mid level", "intermediate"},
    "senior": {"senior", "sr"},
    "staff": {"staff"}, "principal": {"principal"}, "lead": {"lead"},
    "executive": {"director", "vp", "head of", "chief", "executive"},
    "intern": {"intern", "internship"},
}


def contains(value: str, part: str) -> bool:
    return bool(part) and f" {part} " in f" {value} "


def eligible_titles(plan: SearchPlan) -> list[str]:
    canonical = words(plan.canonical_title)
    canonical_tokens = set(canonical.split())
    alternatives = _ROLE_EQUIVALENTS.get(canonical, set())
    return [plan.canonical_title, *(
        title for title in plan.title_variants
        if words(title) in alternatives or set(words(title).split()) == canonical_tokens
    )]


def canonical_url(url: str) -> str:
    split = urlsplit(url)
    query = sorted(
        (key, value) for key, value in parse_qsl(split.query, keep_blank_values=True)
        if not key.casefold().startswith("utm_") and key.casefold() not in _TRACKING
    )
    return urlunsplit((split.scheme, split.netloc.casefold(), split.path.rstrip("/") or "/", urlencode(query), ""))


def _signature(job: JobPosting) -> tuple[str, str, str, str, str] | None:
    if not job.employer or not job.location or not job.country:
        return None
    match = _JOB_REF.search(job.snippet or "")
    if match and any(char.isdigit() for char in match[1]):
        return words(job.title), label(job.employer), location_label(job.location), job.country, label(match[1])
    return None


class EvidenceIndex:
    def __init__(self, existing: dict[str, EvidenceRecord]):
        self.records = dict(existing)
        self._source: dict[tuple[str, str], str] = {}
        self._url: dict[str, str] = {}
        self._fingerprint: dict[tuple[str, str, str, str, str], str] = {}
        for evidence_id, entry in existing.items():
            for origin in entry["provenance"]:
                self._index_origin(evidence_id, origin)
            signature = _signature(entry["posting"])
            if signature:
                self._fingerprint.setdefault(signature, evidence_id)

    def _index_origin(self, evidence_id: str, origin: Provenance) -> None:
        self._source.setdefault((origin["provider"], origin["source_id"]), evidence_id)
        self._url.setdefault(canonical_url(origin["source_url"]), evidence_id)

    def add(self, posting: JobPosting, origin: Provenance) -> bool:
        key = (posting.provider, posting.source_id)
        signature = _signature(posting)
        match = (self._source.get(key) or self._url.get(canonical_url(origin["source_url"]))
                 or (self._fingerprint.get(signature) if signature else None))
        evidence_id = match or str(uuid5(NAMESPACE_URL, f"jobs:{posting.provider}:{posting.source_id}"))
        if match:
            previous = self.records[match]
            existing = previous["posting"]
            fields = ("source", "employer", "location", "normalized_location", "snippet",
                      "employment_type", "posted_at", "updated_at")
            fill = {field: getattr(posting, field) for field in fields
                    if getattr(existing, field) is None and getattr(posting, field) is not None}
            if existing.salary_text is None and existing.salary_min is None and existing.salary_max is None:
                fill.update({field: getattr(posting, field) for field in (
                    "salary_text", "salary_min", "salary_max", "salary_kind", "currency", "salary_period"
                ) if getattr(existing, field) is None and getattr(posting, field) is not None})
            posting = existing.model_copy(update=fill)
            origins = list(previous["provenance"])
            if origin not in origins:
                origins.append(origin)
        else:
            origins = [origin]
        self.records[evidence_id] = {"posting": posting, "provenance": origins}
        self._index_origin(evidence_id, origin)
        if signature:
            self._fingerprint.setdefault(signature, evidence_id)
        return match is None


def _state(value: str) -> str | None:
    text = words(value)
    if text in _STATES:
        return _STATES[text]
    match = re.fullmatch(r"([a-z]{2})(?: \d{5}(?: \d{4})?)?", text)
    if match and match[1] in _STATES.values():
        return match[1]
    return None


def _geography(job: JobPosting, plan: SearchPlan) -> str | None:
    if job.country != plan.country:
        return "country_mismatch"
    if not job.location or not words(job.location):
        return "location_unknown"
    request = [part for item in plan.location.split(",") if (part := words(item))]
    if not request:
        return "location_unknown"
    actual = [words(part) for part in job.location.split(",") if words(part)]
    for country, names in _COUNTRIES.items():
        if country != plan.country and any(part in names for part in actual):
            return "country_mismatch"
    country_aliases = _COUNTRIES.get(plan.country, set())
    request = [part for part in request if part not in country_aliases]
    if not request:
        return None
    actual = [part for part in actual if part not in country_aliases]
    if not actual:
        return "location_unconfirmed"
    if plan.country == "US":
        requested_state = _state(request[-1])
        actual_state = next((_state(part) for part in reversed(actual) if _state(part)), None)
        if requested_state and actual_state and actual_state != requested_state:
            return "location_mismatch"
        if requested_state and len(request) == 1:
            if actual_state == requested_state or contains(words(job.location), request[0]):
                return None
            return "location_unconfirmed" if actual_state is None else "location_mismatch"
        if requested_state and actual_state is None and not contains(words(job.location), request[-1]):
            return "location_unconfirmed"
    aliases = next((group for group in _ALIASES if plan.country == "IN" and request[0] in group), {request[0]})
    if not any(contains(words(job.location), place) for place in aliases):
        return "location_unconfirmed" if any(part in {"remote", "hybrid", "onsite"} for part in actual) else "location_mismatch"
    required = request[1:]
    if plan.country == "US" and required and _state(required[-1]):
        required.pop()
    if any(not contains(words(job.location), part) for part in required):
        return "location_unconfirmed"
    return None


def seniority_signals(text: str) -> set[str]:
    return {level for level, terms in _SENIORITY.items() if any(contains(text, term) for term in terms)}


def classify(job: JobPosting, plan: SearchPlan, *, explicit_dates: bool) -> tuple[list[str], list[str]]:
    rejected: list[str] = []
    uncertain: list[str] = []
    title = words(job.title)
    if not any(contains(title, words(candidate)) for candidate in eligible_titles(plan)) or re.match(
        r"^(?:assistant to|recruiter for)\b", title
    ):
        rejected.append("role_mismatch")
    location = _geography(job, plan)
    if location:
        (uncertain if location in {"location_unknown", "location_unconfirmed"} else rejected).append(location)
    if plan.seniority:
        requested = seniority_signals(words(plan.seniority))
        offered = seniority_signals(title)
        if requested and offered and requested.isdisjoint(offered):
            rejected.append("seniority_mismatch")
        elif not (requested & offered or contains(title, words(plan.seniority))):
            uncertain.append("seniority_unconfirmed")
    if plan.work_arrangement:
        official = words(f"{job.title} {job.location or ''}").replace("on site", "onsite")
        stated = {kind for kind in ("remote", "onsite", "hybrid") if contains(official, kind)}
        if re.search(r"\b(?:non|not|no) remote\b", official):
            stated.discard("remote")
            if plan.work_arrangement == "remote":
                rejected.append("arrangement_mismatch")
        if plan.work_arrangement not in stated and "arrangement_mismatch" not in rejected:
            (rejected if stated else uncertain).append(
                "arrangement_mismatch" if stated else "arrangement_unconfirmed"
            )
    if plan.employment_type:
        offered_type = words(job.employment_type or "")
        known = {"full time", "part time", "contract", "temporary", "internship"}
        if not contains(offered_type, words(plan.employment_type)):
            reason = "employment_type_mismatch" if any(contains(offered_type, item) for item in known) else None
            (rejected if reason else uncertain).append(reason or "employment_type_unconfirmed")
    if job.posted_at is not None:
        if not plan.start_date <= job.posted_at.date() <= plan.end_date:
            rejected.append("publication_date_outside_scope")
    elif explicit_dates:
        uncertain.append("publication_date_unknown")
    return rejected, uncertain


def coverage(
    records: dict[str, EvidenceRecord], relevant: list[str], rejected: dict[str, list[str]],
    uncertain: dict[str, list[str]], raw: int, normalized: int,
) -> Coverage:
    jobs = [records[key]["posting"] for key in relevant]
    counts = {
        "employer": sum(job.employer is not None for job in jobs),
        "salary_text": sum(job.salary_text is not None for job in jobs),
        "usable_salary": sum(
            (job.salary_min is not None or job.salary_max is not None)
            and job.currency is not None and job.salary_period is not None and job.salary_kind != "estimated"
            for job in jobs
        ),
        "currency": sum(job.currency is not None for job in jobs),
        "salary_period": sum(job.salary_period is not None for job in jobs),
        "publication_date": sum(job.posted_at is not None for job in jobs),
        "update_timestamp": sum(job.updated_at is not None for job in jobs),
        "snippet": sum(job.snippet is not None for job in jobs),
    }
    return {
        "raw_records": raw, "normalized_records": normalized, "duplicates": normalized - len(records),
        "unique_records": len(records), "relevant_records": len(relevant), "rejected_records": len(rejected),
        "uncertain_records": len(uncertain),
        "distinct_employers": len({label(job.employer) for job in jobs if job.employer}),
        "geographic_distribution": dict(Counter(job.normalized_location or "unknown" for job in jobs)),
        "field_counts": counts,
        "field_percentages": {field: round(100 * count / len(jobs), 2) if jobs else None
                              for field, count in counts.items()},
    }
