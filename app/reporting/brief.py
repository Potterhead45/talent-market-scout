import math
from datetime import datetime
from uuid import UUID

from app.analysis.metrics import skill_metrics
from app.agents.evidence import seniority_signals
from app.providers.normalization import words
from app.reporting.outlook import assess_outlook
from app.reporting.security import redact, safe_source_url
from app.schemas.analysis import ConfidenceAssessment, MarketAnalysisResult
from app.schemas.report import (
    BriefEvidence, ClaimChoice, CompensationSection, DemandSection, Insight, MarketBrief, OutlookIndicators,
    RankedSkill, Recommendation, Recommendations, ReportRunNotes, SalaryRecommendation, SkillsSection,
)
from app.schemas.run_notes import SourceRunNotes

ANNUAL_METHOD = (
    "Annual amounts use source units, with monthly pay multiplied by 12, weekly pay by 52, "
    "and hourly pay annualized only when weekly hours are stated. Group statistics use annual posting "
    "midpoints and linear percentiles within each currency and salary kind."
)


def _insight(text: str, confidence: ConfidenceAssessment) -> Insight:
    return Insight(text=text, **confidence.model_dump())


def _evidence(text: str, ids: list[str], denominator: int, level: str, limits: list[str]) -> Insight:
    unique = sorted(set(ids))
    return Insight(text=text, evidence_ids=unique, evidence_count=len(unique), denominator=denominator,
                   level=level, limitations=limits)


def project_analysis(analysis: MarketAnalysisResult, secrets: tuple[str, ...]) -> MarketAnalysisResult:
    cleaned = MarketAnalysisResult.model_validate(redact(analysis.model_dump(mode="json"), secrets))
    findings = [row for item in cleaned.skills.frequencies for row in item.evidence]
    findings.extend(cleaned.skills.contextual_evidence)
    skills = skill_metrics(findings, cleaned.analyzed_evidence_ids, cleaned.coverage.eligible_count, cleaned.limitations)
    # Importing Phase 3 evidence may refine labels. Preserve any more conservative inherited confidence.
    grades = {"Low": 0, "Medium": 1, "High": 2}
    originals = dict.fromkeys(cleaned.analyzed_evidence_ids, cleaned.skills.confidence.level)
    for item in cleaned.skills.frequencies:
        for key in item.confidence.evidence_ids:
            originals[key] = min(originals[key], item.confidence.level, key=grades.get)
    if grades[skills.confidence.level] > grades[cleaned.skills.confidence.level]:
        skills.confidence.level = cleaned.skills.confidence.level
    for item in skills.frequencies:
        ceiling = min((originals[key] for key in item.confidence.evidence_ids), key=grades.get)
        if grades[item.confidence.level] > grades[ceiling]:
            item.confidence.level = ceiling
    return cleaned.model_copy(update={"skills": skills})


def valid_highlights(analysis: MarketAnalysisResult) -> list[str]:
    pay = analysis.compensation
    options = ["none"]
    if pay.usable_annual_count == 1:
        options.append("salary_observation")
    elif pay.usable_annual_count > 1:
        options.append("salary_sample")
    if analysis.skills.frequencies:
        options.append("skills")
    return options


def default_choice(analysis: MarketAnalysisResult) -> ClaimChoice:
    options = valid_highlights(analysis)
    highlight = next((value for value in ("salary_observation", "salary_sample", "skills") if value in options), "none")
    return ClaimChoice(highlight=highlight, focus="compensation" if highlight.startswith("salary") else (
        "skills" if highlight == "skills" else "scope"
    ))


def _salary_band(analysis: MarketAnalysisResult):
    preferred = analysis.search_plan.preferred_currency
    seniority = analysis.search_plan.seniority
    if seniority:
        levels = seniority_signals(words(seniority))
        if len(levels) != 1:
            return None
        groups = [item for item in analysis.compensation.seniority_groups if item.seniority in levels]
    else:
        groups = analysis.compensation.groups
    supported = [group for group in groups if group.kind == "advertised" and group.count >= 10
                 and group.confidence.level in {"Medium", "High"} and group.middle_50_band is not None
                 and all(analysis.evidence_references[key].provider is not None
                         and analysis.evidence_references[key].source_id is not None
                         for key in group.confidence.evidence_ids)
                 and (preferred is None or group.currency == preferred)]
    return supported[0] if len(supported) == 1 else None


def _ranked(analysis: MarketAnalysisResult) -> SkillsSection:
    items: list[RankedSkill] = []
    last_count, rank = None, 0
    for position, skill in enumerate(analysis.skills.frequencies, 1):
        if skill.count != last_count:
            rank = position
            last_count = skill.count
        items.append(RankedSkill(
            rank=rank, tied=sum(row.count == skill.count for row in analysis.skills.frequencies) > 1,
            frequency=skill,
            required_postings=len({row.evidence_id for row in skill.evidence if row.requirement == "required"}),
            preferred_postings=len({row.evidence_id for row in skill.evidence if row.requirement == "preferred"}),
        ))
    a = analysis.coverage.analyzed_count
    return SkillsSection(
        analyzed_count=a, ranked=items, contextual_evidence=analysis.skills.contextual_evidence,
        insight=_insight(
            f"Skill mentions were verified against {a} successfully analyzed snippets." if a else
            "Verified skill mentions are unavailable for the eligible sample.",
            analysis.skills.confidence,
        ),
    )


def _recommendations(a: MarketAnalysisResult, ranked: SkillsSection, choice: ClaimChoice) -> Recommendations:
    demand, pay, title = a.demand, a.compensation, a.search_plan.canonical_title
    seen = sum(count for name, count in demand.title_frequency.items() if words(name) == words(title))
    title_item = Recommendation(
        action=f"Use the approved title: {title}.",
        rationale=_insight(
            f"The approved title appears in {seen} eligible {'posting' if seen == 1 else 'postings'} and preserves the requested role." if seen else
            "The title preserves the approved role and specialty. An exact match was unavailable in the eligible titles.",
            demand.confidence,
        ),
    )
    group = _salary_band(a)
    band = None
    if group is not None:
        band = SalaryRecommendation(currency=group.currency, annual_lower=group.p25, annual_upper=group.p75)
        salary = Recommendation(
            action="Use the advertised interquartile range as a starting point for compensation review.",
            rationale=_insight("The range comes from one comparable advertised salary group for the approved scope.",
                               group.confidence),
        )
    else:
        salary = Recommendation(
            action="Gather additional comparable pay disclosures before setting a salary band.",
            rationale=_insight(
                "One usable salary observation supports an individual example only." if pay.usable_annual_count == 1 else
                "A comparable advertised group with adequate coverage and matching currency and seniority is unavailable.",
                pay.confidence,
            ),
        )
    groups: dict[str, list[Recommendation]] = {"core": [], "optional": [], "confirm": []}
    threshold = max(2, math.ceil(ranked.analyzed_count * .30))
    for item in ranked.ranked:
        row = item.frequency
        level, limits = row.confidence.level, row.confidence.limitations
        if item.required_postings >= threshold and level in {"Medium", "High"}:
            category, status, message = "core", "required", "Consider as a potential core requirement"
            rationale = "Independent postings explicitly required this competency."
        elif item.preferred_postings:
            category, status, message = "optional", "preferred", "Consider as an optional or preferred competency"
            rationale = "The supporting postings explicitly describe this competency as preferred."
        else:
            category, status, message = "confirm", None, "Confirm whether this competency is relevant"
            rationale = "The sample shows a mention. Confirm its importance and expected proficiency with the hiring manager."
        if len(groups[category]) >= 4:
            continue
        ids = [finding.evidence_id for finding in row.evidence if status is None or finding.requirement == status]
        groups[category].append(Recommendation(
            action=f"{message}: {row.name}.", rationale=_evidence(rationale, ids, ranked.analyzed_count, level, limits),
        ))
    strategies = {
        "compensation": Recommendation(action="Collect role- and seniority-matched pay disclosures in the source currency.",
                                      rationale=salary.rationale),
        "skills": Recommendation(
            action="Ask the hiring manager to separate essential skills from preferences before screening.",
            rationale=_insight("Snippet mentions describe the observed sample and may omit hiring requirements.",
                               a.skills.confidence),
        ),
        "scope": Recommendation(
            action="Build a larger sample within the approved role, location, and date constraints.",
            rationale=_insight("A broader evidence sample within scope would make vacancy positioning easier to assess.",
                               demand.confidence),
        ),
    }
    return Recommendations(
        title=title_item, salary=salary, salary_band=band, potential_core=groups["core"], optional=groups["optional"],
        confirm_with_hiring_manager=groups["confirm"],
        strategy=[strategies[key] for key in [choice.focus, *[key for key in strategies if key != choice.focus]]],
    )


def build_brief(
    analysis: MarketAnalysisResult, choice: ClaimChoice, *, report_id: UUID, generated_at: datetime,
    calls: int, repairs: int, narrative: str, indicators: OutlookIndicators | None = None,
    synthetic: bool = False,
) -> MarketBrief:
    if choice.highlight not in valid_highlights(analysis):
        raise ValueError("Narrative selection refers to an unavailable claim.")
    a = analysis
    demand, pay = a.demand, a.compensation
    sample_insight = _insight(
        f"The search observed {demand.relevant_unique_count} relevant "
        f"{'posting' if demand.relevant_unique_count == 1 else 'postings'}, and the eligible sample covered "
        f"{demand.distinct_employers} distinct {'employer' if demand.distinct_employers == 1 else 'employers'}.", demand.confidence,
    )
    salary_insight = _insight(
        f"Usable annual compensation was available for {pay.usable_annual_count} of {pay.eligible_count} eligible "
        f"{'posting' if pay.eligible_count == 1 else 'postings'}.",
        pay.confidence,
    )
    ranked = _ranked(a)
    summaries = [sample_insight]
    if choice.highlight in {"salary_observation", "salary_sample"}:
        summaries.append(salary_insight)
    elif choice.highlight == "skills":
        summaries.append(ranked.insight)
    if not a.eligible_evidence_ids:
        limitation = _insight("The eligible evidence is insufficient for reliable hiring-market conclusions.", demand.confidence)
    elif pay.usable_annual_count < 2:
        limitation = _insight(
            "The available compensation evidence is insufficient for a representative salary band.", pay.confidence
        )
    elif demand.recency.publication_unknown:
        limitation = _insight("Missing original publication dates limit how confidently the sample can be dated.",
                              demand.recency.publication_confidence)
    else:
        limitation = _insight("This posting sample gives a limited view of the hiring market.", demand.confidence)
    summaries.append(limitation)
    eligible = set(a.eligible_evidence_ids)
    references = [
        BriefEvidence(
            label=f"E{index:03d}", evidence_id=key, provider=ref.provider, source_id=ref.source_id,
            source_url=safe_source_url(ref.source_url), retrieved_at=ref.retrieved_at,
            analysis_eligible=key in eligible,
        )
        for index, (key, ref) in enumerate(sorted(a.evidence_references.items()), 1)
    ]
    notes = a.source_run_notes or SourceRunNotes()
    warnings = [*a.warnings, *(notes.warnings or [])]
    if narrative == "fallback":
        warnings.append("Structured report synthesis was unavailable or invalid. The brief uses validated fallback wording.")
    if any(ref.source_url is None for ref in references):
        warnings.append("One or more source URLs were omitted because they could not be safely rendered.")
    limitations = list(dict.fromkeys([
        *a.limitations, *demand.limitations, *pay.limitations, *a.skills.confidence.limitations,
        *([] if a.source_run_notes else ["This analysis export lacks historical intake or discovery run notes."]),
    ]))
    status = "insufficient_evidence" if not eligible else (
        "limited_evidence" if a.status != "complete" or len(eligible) < 10 or not pay.groups
        or not a.skills.frequencies or all(group.count < 10 for group in pay.groups)
        or any(ref.provider is None or ref.source_id is None for ref in references)
        or demand.recency.publication_coverage in {None, 0} else "complete"
    )
    return MarketBrief(
        report_id=report_id, generated_at=generated_at, original_hiring_request=notes.original_request,
        clarified_criteria=notes.interpreted_criteria, search_plan=a.search_plan, executive_summary=summaries,
        demand=DemandSection(metrics=demand, insight=sample_insight),
        compensation=CompensationSection(metrics=pay, insight=salary_insight, annualization_method=ANNUAL_METHOD),
        skills=ranked, recommendations=_recommendations(a, ranked, choice),
        market_outlook=assess_outlook(a.search_plan, sorted(eligible), indicators),
        evidence_references=references, run_notes=ReportRunNotes(
            source=notes, assumptions=a.search_plan.assumptions, analysis=a.coverage, analysis_status=a.status,
            salary_disclosure_coverage=pay.disclosure_coverage, usable_salary_coverage=pay.usable_coverage,
            publication_date_coverage=demand.recency.publication_coverage,
            report_llm_calls=calls, report_repair_attempts=repairs, narrative=narrative,
            warnings=list(dict.fromkeys(warnings)), limitations=limitations,
        ),
        warnings=list(dict.fromkeys(warnings)), limitations=limitations, status=status,
        data_origin="synthetic" if synthetic else "private",
    )
