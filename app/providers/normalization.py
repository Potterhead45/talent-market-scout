import re
import unicodedata
from datetime import datetime
from math import isfinite

from app.schemas.job_posting import JobPosting


def label(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def words(value: str) -> str:
    return " ".join(re.findall(
        r"(?<!\w)(?:c\+\+|c#|f#|\.net|node\.js)(?!\w)|[^\W_]+", label(value)
    ))


def location_label(value: str) -> str:
    names = {"bangalore": "bengaluru", "bombay": "mumbai", "madras": "chennai", "calcutta": "kolkata"}
    return " ".join(names.get(word, word) for word in words(value).split())


_AMOUNT = r"(?:\d{1,3}(?:,\d{2,3})+,\d{3}|\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?"
_CURRENCY = r"USD|INR|EUR|GBP|CAD|AUD|NZD|SGD|AED|JPY|US\$|₹|\$|£|€"
_SALARY = re.compile(
    rf"\s*(?:(?P<kind>estimated|advertised)\s*:?\s+)?(?P<first>{_CURRENCY})?\s*(?P<low>{_AMOUNT})"
    rf"(?:\s*(?:-|–|—|to)\s*(?P<middle>{_CURRENCY})?\s*(?P<high>{_AMOUNT}))?"
    rf"\s*(?P<last>{_CURRENCY})?\s*(?:(?:/|per\s+|a\s+)"
    r"(?P<period>hour|day|week|month|year))?\s*",
    re.IGNORECASE,
)


def _salary_fields(posting: JobPosting) -> dict:
    match = _SALARY.fullmatch(posting.salary_text or "")
    if not match:
        return {}
    aliases = {"₹": "INR", "US$": "USD", "€": "EUR"}
    units = {aliases.get(unit.upper(), unit.upper())
             for unit in (match["first"], match["middle"], match["last"]) if unit and unit not in {"$", "£"}}
    if len(units) > 1 or (units and posting.currency is not None and posting.currency not in units):
        return {}
    low = float(match["low"].replace(",", ""))
    high = float((match["high"] or match["low"]).replace(",", ""))
    if not (0 < low <= high and isfinite(high)):
        return {}
    return {
        "salary_min": low,
        "salary_max": high,
        "currency": posting.currency or next(iter(units), None),
        "salary_period": posting.salary_period or (match["period"].lower() if match["period"] else None),
        "salary_kind": posting.salary_kind or (match["kind"].lower() if match["kind"] else None),
    }


def normalize_posting(posting: JobPosting, country: str, retrieved_at: datetime) -> JobPosting:
    values = {
        "normalized_title": words(posting.title) or label(posting.title),
        "normalized_location": location_label(posting.location) if posting.location else None,
        "country": posting.country or country,
        "retrieved_at": retrieved_at,
    }
    if posting.salary_min is None and posting.salary_max is None:
        values.update(_salary_fields(posting))
    return JobPosting.model_validate({**posting.model_dump(), **values})
