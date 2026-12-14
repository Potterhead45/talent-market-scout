import json
import re
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

from langchain_core.messages import AIMessage, BaseMessage

from app.api.schemas import Example
from app.analysis.evidence import ModelEvidence
from app.providers.base import JobSearchPage, JobSearchRequest
from app.schemas.analysis import AnalysisBatchResult, SkillEvidence
from app.schemas.hiring_request import ClarityAssessment, HiringCriteria
from app.schemas.job_posting import JobPosting
from app.schemas.report import ClaimChoice
from app.schemas.search_plan import SearchPlan

EXAMPLES = {
    item.id: item for item in (
        Example(id="bangalore", title="Bangalore analyst market", request="Data Analyst, Bangalore",
                description="Explore a complete brief with compensation, ranked skills, and source evidence.",
                workflow="complete"),
        Example(id="texas", title="Texas engineering intake", request="Engineer, Texas",
                description="Resolve an ambiguous role and resume the same research thread.", workflow="clarification"),
        Example(id="zero-evidence", title="Limited evidence", request="Data Analyst, Bangalore",
                description="See how the brief handles a search with no eligible listings.", workflow="empty"),
        Example(id="hyderabad", title="Hyderabad backend search", request="Senior Backend Developer in Hyderabad",
                description="Explore a senior backend search with fictional listings.", workflow="complete"),
        Example(id="houston", title="Houston mechanical search", request="Mechanical Engineer in Houston",
                description="Explore an engineering brief with fictional US compensation.", workflow="complete"),
        Example(id="bengaluru-product", title="Bengaluru product search", request="Product Manager in Bengaluru",
                description="Explore product management skills and demand in a fictional sample.", workflow="complete"),
    )
}

SCOPES = {
    "bangalore": ("Data Analyst", "Bangalore", "IN"),
    "zero-evidence": ("Data Analyst", "Bangalore", "IN"),
    "texas": ("Engineer", "Texas", "US"),
    "hyderabad": ("Backend Developer", "Hyderabad", "IN"),
    "houston": ("Mechanical Engineer", "Houston", "US"),
    "bengaluru-product": ("Product Manager", "Bengaluru", "IN"),
}
SPECIALTIES = ("Mechanical Engineer", "Software Engineer", "Civil Engineer", "Electrical Engineer")


def example_for(request: str):
    normalized = " ".join(re.findall(r"[a-z0-9]+", request.lower()))
    for market, terms in (
        ("hyderabad", ("backend", "hyderabad")),
        ("houston", ("mechanical", "houston")),
        ("texas", ("engineer", "texas")),
        ("bengaluru-product", ("product manager", "bengaluru")),
        ("bangalore", ("data analyst", "bangalore")),
        ("bangalore", ("data analyst", "bengaluru")),
    ):
        if all(term in normalized for term in terms):
            return market
    return None


class DemoPlanner:
    def __init__(self, scenario: str, today: date):
        self.scenario, self.today = scenario, today
        self.role, self.location, self.country = SCOPES[scenario]

    def assess(self, context: dict) -> ClarityAssessment:
        combined = " ".join([context["request"], *[
            answer for turn in context["clarifications"] for answer in turn["answers"]
        ]]).casefold()
        role = self.role
        if self.scenario == "texas":
            tokens = set(re.findall("[a-z]+", combined))
            role = next((title for title in SPECIALTIES if title.split()[0].casefold() in tokens), None)
        return ClarityAssessment(
            clarification_required=role is None,
            criteria=HiringCriteria(role=role, location=self.location, country=self.country,
                                    seniority="Senior" if self.scenario == "hyderabad" else None,
                                    preferred_currency="INR" if self.country == "IN" else "USD"),
            missing_essentials=["role"] if role is None else [],
            questions=["Which engineering specialty should the research focus on?"] if role is None else [],
            question_choices={0: list(SPECIALTIES)} if role is None else None,
            assumptions=["Synthetic demonstration with fictional listings."],
            reason="The synthetic request is scoped." if role else "A specific engineering specialty is needed.",
        )

    def plan(self, scope: dict) -> SearchPlan:
        self.role = scope["canonical_title"]
        return SearchPlan(**scope, title_variants=[], assumptions=[])


def skill_set(role: str) -> tuple[tuple[str, str], ...]:
    if role == "Data Analyst":
        return (("SQL", "technical"), ("Microsoft Excel", "tool"), ("data visualization", "technical"),
                ("business storytelling", "soft"))
    if role in {"Software Engineer", "Backend Developer"}:
        return (("Python", "tool"), ("PostgreSQL", "tool"), ("automation", "technical"), ("teamwork", "soft"))
    if role == "Product Manager":
        return (("stakeholder management", "soft"), ("product strategy", "domain"), ("teamwork", "soft"))
    return (("project management", "soft"), ("problem solving", "soft"), ("communication", "soft"))


class DemoJobs:
    def __init__(self, planner: DemoPlanner, total: int):
        self.planner, self.total = planner, total

    def search(self, request: JobSearchRequest) -> JobSearchPage:
        start = (request.page - 1) * request.page_size
        end = min(start + request.page_size, self.total)
        planner = self.planner
        currency = "INR" if request.country == "IN" else "USD"
        base = 600000 if currency == "INR" else 85000
        employers = ("Fictional Orchard Analytics", "Fictional Lantern Labs", "Fictional Arbor Systems",
                     "Fictional Cedar Works", "Fictional Compass Studio")
        title = f"Senior {planner.role}" if planner.scenario == "hyderabad" else planner.role
        postings = []
        for index in range(start, end):
            skills = skill_set(planner.role)
            required = f"{skills[0][0]} required."
            preferred = " ".join(f"{name} preferred." for name, _ in skills[1:]
                                 if index % 4 or name == skills[1][0])
            offset = (index % 9) * (40000 if currency == "INR" else 3000)
            postings.append(JobPosting(
                provider="Synthetic listings", source_id=f"fictional-{planner.scenario}-{index + 1}",
                title=title, normalized_title=title.lower(),
                url=f"https://talent-scout.example/listings/{planner.scenario}-{index + 1}",
                employer=employers[(index // 3) % len(employers)] if index % 9 else employers[-1],
                location=planner.location, normalized_location=planner.location.lower(), country=request.country,
                employment_type="full-time", snippet=f"{required} {preferred} Fictional role for demonstration.",
                salary_text=f"{currency} {base + offset}–{base + offset + (120000 if currency == 'INR' else 18000)} per year",
                salary_kind="advertised",
                posted_at=datetime.combine(planner.today - timedelta(days=index % 12 + 1), datetime.min.time(), tzinfo=UTC),
                updated_at=datetime.combine(planner.today, datetime.min.time(), tzinfo=UTC),
            ))
        return JobSearchPage(
            postings=postings, page=request.page, page_size=request.page_size, total_count=self.total,
            next_page=request.page + 1 if end < self.total else None,
        )


class DemoSelector:
    def invoke(self, messages: list[BaseMessage]) -> AIMessage:
        context = json.loads(messages[-1].content)
        query = context["eligible_queries"][0]
        scope = context["approved_scope"]
        return AIMessage(content="", tool_calls=[{
            "id": uuid4().hex, "name": "search_jobs",
            "args": {**query, "location": scope["location"], "country": scope["country"],
                     "page_size": context["page_size"]},
        }])


class DemoExtractor:
    def __init__(self, planner: DemoPlanner):
        self.planner = planner

    def extract(self, records: list[ModelEvidence], *, retry: bool) -> AnalysisBatchResult:
        findings = []
        for row in records:
            for name, category in skill_set(self.planner.role):
                for state in ("required", "preferred"):
                    support = f"{name} {state}."
                    if support in row["snippet"]:
                        findings.append(SkillEvidence(
                            evidence_id=row["evidence_id"], phrase=name, category=category,
                            support=support, requirement=state,
                        ))
        return AnalysisBatchResult(analyzed_evidence_ids=[row["evidence_id"] for row in records], findings=findings)


class DemoNarrative:
    def choose(self, context: dict, *, repair: bool) -> ClaimChoice:
        highlight = next((value for value in ("salary_sample", "skills", "salary_observation")
                          if value in context["available_highlights"]), "none")
        return ClaimChoice(highlight=highlight, focus="skills")
