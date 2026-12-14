import json
import re
import unicodedata
from collections.abc import Mapping
from html import unescape
from html.parser import HTMLParser
from typing import TypedDict

from app.providers.normalization import label, words
from app.schemas.analysis import AnalysisBatchResult, SkillEvidence
from app.schemas.job_posting import JobPosting

_BLOCKED = {"script", "style", "template", "noscript"}
_INSTRUCTION = re.compile(
    r"\b(?:ignore|disregard|override|forget)\b.{0,55}\b(?:instructions?|prompt|system|previous|above)\b|"
    r"\b(?:system prompt|tool call|developer message|api keys?|credentials?|as an ai|output json)\b|"
    r"\b(?:return|report|extract|list|output|pretend|mark)\b.{0,50}\b(?:as a skill|evidence ids?|in your response|as required)\b",
    re.IGNORECASE,
)
_SEPARATOR = re.compile(r"(?<=[.!?;])\s+|[\r\n]+")
_ALIASES = {
    "js": "JavaScript", "javascript": "JavaScript",
    "react.js": "React", "reactjs": "React", "react": "React",
    "postgresql": "PostgreSQL", "postgres": "PostgreSQL",
    "microsoft excel": "Microsoft Excel", "ms excel": "Microsoft Excel", "excel": "Microsoft Excel",
    "amazon web services": "AWS", "aws": "AWS",
    "structured query language": "SQL", "sql": "SQL",
    "python": "Python", "power bi": "Power BI", "pytorch": "PyTorch",
    "tableau": "Tableau", "looker": "Looker", "snowflake": "Snowflake", "dbt": "dbt",
    "apache spark": "Apache Spark", "git": "Git",
}
_REQUIRED = re.compile(r"\b(?:required|must|mandatory|essential|minimum)\b", re.IGNORECASE)
_PREFERRED = re.compile(r"\b(?:preferred|desirable|nice to have|a plus|advantageous)\b", re.IGNORECASE)
_NEGATIVE = re.compile(
    r"\b(?:not required|no experience|no need|without experience|not needed|not mandatory|never use|do not use)\b",
    re.IGNORECASE,
)
_GENERIC_LABELS = {"data", "information", "experience", "knowledge", "role", "position", "skills", "work", "job"}
_SKILL_CATEGORIES = {"technical", "tool", "domain", "soft"}
_DOMAIN_CONTEXT = {
    "digital touchpoints", "mobile apps websites and in vehicle infotainment", "customer growth",
    "new business creation", "mobile apps", "industry trends", "business growth",
}
_VAGUE = {"cutting edge tools", "modern tools", "various tools", "latest tools", "best practices", "technology"}
_COMPETENCIES = {
    "automation": ("Automation", "technical"),
    "data engineering": ("Data engineering", "technical"),
    "business storytelling": ("Business storytelling", "soft"),
    "data visualization": ("Data visualization", "technical"),
    "data cleaning": ("Data cleaning", "technical"),
    "data extraction": ("Data extraction", "technical"),
    "working with numbers": ("Numerical aptitude", "soft"),
    "numerical aptitude": ("Numerical aptitude", "soft"),
    "e discovery": ("E-discovery", "domain"),
    "product strategy": ("Product strategy", "domain"),
    "data analysis": ("Data analysis", "technical"),
    "statistical analysis": ("Statistical analysis", "technical"),
    "communication": ("Communication", "soft"),
    "communication skills": ("Communication", "soft"),
    "project management": ("Project management", "soft"),
    "problem solving": ("Problem solving", "soft"),
    "stakeholder management": ("Stakeholder management", "soft"),
    "teamwork": ("Teamwork", "soft"),
}
_COMPETENCE_CUE = re.compile(
    r"\b(?:experience (?:with|in)|skilled in|knowledge of|proficien(?:t|cy) (?:in|with)|"
    r"ability to|expertise in|familiar(?:ity| with)|competency in|skills? in|"
    r"required|preferred|mandatory|must (?:know|have))\b", re.IGNORECASE,
)
_DATA_OBJECT = re.compile(
    r"\b(?:data|datasets?|records|spreadsheets?)[, ]+(?:(?:and|then)\s+)?clean it\b", re.IGNORECASE,
)


class _PlainText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden: list[str] = []
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, _attributes: list) -> None:
        if tag in _BLOCKED:
            self.hidden.append(tag)
        elif not self.hidden and tag in {"br", "p", "li", "div", "section", "tr", "ul", "ol"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if self.hidden and self.hidden[-1] == tag:
            self.hidden.pop()
        elif not self.hidden and tag in {"p", "li", "div", "section", "tr", "ul", "ol"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.parts.append(data)


def clean_text(text: str, limit: int) -> str:
    parser = _PlainText()
    parser.feed(unescape(text[: max(4096, 5 * limit)]))
    parser.close()
    decoded = "".join(parser.parts)
    safe = " ".join(piece for piece in _SEPARATOR.split(decoded) if not _INSTRUCTION.search(piece))
    cleaned = " ".join("".join(
        char if char.isspace() or not unicodedata.category(char).startswith("C") else "" for char in safe
    ).split())
    return cleaned[:limit].strip()


class ModelEvidence(TypedDict):
    evidence_id: str
    snippet: str


def model_record(identifier: str, job: JobPosting, limit: int = 1000) -> ModelEvidence:
    snippet = re.sub(r"\bgsk_[A-Za-z0-9_-]{8,}\b", "[redacted]", clean_text(job.snippet or "", limit))
    return {"evidence_id": identifier, "snippet": snippet}


def payload(records: list[ModelEvidence]) -> str:
    return json.dumps({"evidence": records}, ensure_ascii=True, separators=(",", ":"))


def canonical_skill(phrase: str) -> str:
    return _ALIASES.get(label(phrase), " ".join(phrase.split()))


def qualify_finding(row: SkillEvidence) -> tuple[str, SkillEvidence] | None:
    """Use either the original words or a reviewed semantic equivalent with an evidence guard."""
    source = words(row.phrase)
    support = label(row.support)
    if source in _VAGUE | _GENERIC_LABELS or not _phrase_in_support(label(row.phrase), support):
        return None
    if row.category in {"seniority", "salary_context"}:
        return row.phrase, row
    if source in _DOMAIN_CONTEXT or ("," in row.phrase and " and " in source):
        return row.phrase, row.model_copy(update={"category": "business_context", "requirement": "mentioned"})
    if row.category == "business_context":
        return row.phrase, row.model_copy(update={"requirement": "mentioned"})
    if _NEGATIVE.search(row.support):
        return None
    if source == "build a decent chart":
        name, category = "Data visualization", "technical"
    elif source == "pull data":
        name, category = "Data extraction", "technical"
    elif source == "clean it":
        if not _DATA_OBJECT.search(row.support):
            return row.phrase, row.model_copy(update={"category": "responsibility", "requirement": "mentioned"})
        name, category = "Data cleaning", "technical"
    elif source in _COMPETENCIES:
        name, category = _COMPETENCIES[source]
        if category == "domain" and not _COMPETENCE_CUE.search(row.support):
            return row.phrase, row.model_copy(update={"category": "business_context", "requirement": "mentioned"})
    elif row.category == "responsibility":
        return row.phrase, row.model_copy(update={"requirement": "mentioned"})
    elif label(row.phrase) in _ALIASES:
        name = canonical_skill(row.phrase)
        category = "technical" if name in {"SQL", "JavaScript", "Python"} else "tool"
    elif _COMPETENCE_CUE.search(row.support):
        name, category = canonical_skill(row.phrase), row.category
    elif row.category == "domain":
        return row.phrase, row.model_copy(update={"category": "business_context", "requirement": "mentioned"})
    else:
        return None
    requirement = "mentioned"
    if row.requirement == "required" and _REQUIRED.search(row.support) and not _PREFERRED.search(row.support):
        requirement = "required"
    elif row.requirement == "preferred" and _PREFERRED.search(row.support) and not _REQUIRED.search(row.support):
        requirement = "preferred"
    return name, row.model_copy(update={"category": category, "requirement": requirement})


def _phrase_in_support(phrase: str, support: str) -> bool:
    # SQL should not match NoSQL, and React should not match a longer technology token.
    return re.search(r"(?<![\w+#.-])" + re.escape(phrase) + r"(?![\w+#-]|\.[\w])", support) is not None


def verify_findings(
    result: AnalysisBatchResult, records: list[ModelEvidence],
    *, role_labels: Mapping[str, set[str]] | None = None,
) -> tuple[AnalysisBatchResult, int]:
    snippets = {row["evidence_id"]: row["snippet"] for row in records}
    if set(result.analyzed_evidence_ids) != snippets.keys():
        raise ValueError("Groq must account for each evidence ID in this batch and no others.")
    verified: list[SkillEvidence] = []
    rejected = 0
    for row in result.findings:
        original = snippets[row.evidence_id]
        supporting, phrase = label(row.support), label(row.phrase)
        skill = row.category in _SKILL_CATEGORIES
        known_roles = role_labels.get(row.evidence_id, set()) if role_labels else set()
        if (
            supporting not in label(original) or not _phrase_in_support(phrase, supporting)
            or _INSTRUCTION.search(row.support)
            or (skill and (words(phrase) in _GENERIC_LABELS | known_roles or _NEGATIVE.search(row.support)))
            or (supporting == phrase and not skill)
        ):
            rejected += 1
            continue
        requirement = "mentioned"
        # Conflicting cues are conservatively left unclassified.
        if row.requirement == "required" and _REQUIRED.search(row.support) and not _PREFERRED.search(row.support):
            requirement = "required"
        elif row.requirement == "preferred" and _PREFERRED.search(row.support) and not _REQUIRED.search(row.support):
            requirement = "preferred"
        verified.append(row.model_copy(update={"requirement": requirement}))
    if result.findings and not verified:
        raise ValueError("The batch returned findings, but none could be verified against the supplied snippets.")
    return AnalysisBatchResult(findings=verified, analyzed_evidence_ids=list(snippets)), rejected
