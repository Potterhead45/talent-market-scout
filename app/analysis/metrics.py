from collections import Counter, defaultdict

from app.agents.evidence import contains, seniority_signals
from app.analysis.compensation import confidence
from app.analysis.evidence import qualify_finding
from app.providers.normalization import label, location_label, words
from app.schemas.analysis import (
    DemandAnalysis, RecencyAnalysis, SkillEvidence, SkillFrequency, SkillsAnalysis, percent,
)
from app.schemas.job_posting import JobPosting
from app.schemas.search_plan import SearchPlan


def observed_seniority(posting: JobPosting) -> str | None:
    signals = seniority_signals(words(posting.title))
    if "fresher" in words(posting.title).split():
        signals.add("entry")
    return next(iter(signals)) if len(signals) == 1 else None


def _frequencies(values) -> dict[str, int]:
    return dict(sorted(Counter(values).items(), key=lambda pair: (-pair[1], pair[0])))


def _display_names(items) -> dict[str, str]:
    names = {}
    for key, value in items:
        names.setdefault(key, value)
    return names


def _arrangement(posting: JobPosting) -> str:
    value = words(f"{posting.title} {posting.location or ''}").replace("on site", "onsite")
    matches = {kind for kind in ("onsite", "hybrid", "remote") if contains(value, kind)}
    if any(contains(value, phrase) for phrase in ("not remote", "no remote", "non remote")):
        matches.discard("remote")
    return next(iter(matches)) if len(matches) == 1 else "unknown"


def demand_metrics(
    relevant: dict[str, JobPosting], eligible_ids: list[str], analyzed_ids: list[str],
    plan: SearchPlan, explicit: bool, source_limits: list[str],
) -> DemandAnalysis:
    def windows(attr, scope_limit):
        present = {key: getattr(post, attr).date() for key, post in relevant.items() if getattr(post, attr) is not None}
        inside = sum(plan.start_date <= value <= plan.end_date for value in present.values())
        count = len(present)
        coverage = percent(count, total)
        level = "Low"
        if not source_limits and count >= 100 and coverage >= 85:
            level = "High"
        elif not source_limits and count >= 30 and coverage >= 50:
            level = "Medium"
        return inside, count - inside, total - count, coverage, confidence(
            list(present), total, level, [*source_limits, scope_limit],
        )

    total = len(relevant)
    eligible = [relevant[key] for key in eligible_ids]
    pub_in, pub_out, pub_unknown, pub_coverage, pub_confidence = windows(
        "posted_at", "Publication dates cover only postings with an original publication timestamp."
    )
    update_in, update_out, update_unknown, update_coverage, update_confidence = windows(
        "updated_at", "Update timestamps describe listing changes and cannot establish original publication recency."
    )
    employer_rows = [(label(row.employer), row.employer) for row in eligible if row.employer]
    title_rows = [(row.normalized_title or words(row.title) or label(row.title), row.title) for row in eligible]
    employers = _frequencies(key for key, _ in employer_rows)
    employer_coverage = percent(sum(employers.values()), len(eligible)) or 0
    attainment = min(100, percent(total, plan.target_postings))
    level = "Low"
    if len(eligible) >= 100 and (pub_coverage or 0) >= 80 and employer_coverage >= 80 and attainment == 100 and not source_limits:
        level = "High"
    elif len(eligible) >= 30 and (pub_coverage or 0) >= 40 and employer_coverage >= 60 and attainment >= 50 and not source_limits:
        level = "Medium"
    limits = [
        *source_limits, "This is an observed discovery sample. Provider totals do not verify market-wide vacancies or growth.",
    ]
    if pub_unknown:
        limits.append("Missing publication dates limit publication recency. Update dates are reported separately.")
    if not explicit and pub_unknown:
        limits.append("The default-window sample can include otherwise relevant postings with unknown publication dates.")
    if len(eligible) != total:
        limits.append("Date eligibility excluded some otherwise relevant evidence from analysis.")
    if attainment < 100:
        limits.append("Discovery ended below its relevant-posting target.")
    if len(eligible) < 30:
        limits.append("The eligible sample is small.")
    return DemandAnalysis(
        relevant_unique_count=total, analysis_eligible_count=len(eligible),
        successfully_analyzed_count=len(analyzed_ids), distinct_employers=len(employers), employer_frequency=employers,
        employer_display_names=_display_names(employer_rows), title_display_names=_display_names(title_rows),
        employers_missing=len(eligible) - sum(employers.values()),
        title_frequency=_frequencies(key for key, _ in title_rows),
        geographic_frequency=_frequencies(location_label(row.location or "") or "unknown" for row in eligible),
        seniority_frequency=_frequencies(observed_seniority(row) or "unknown" for row in eligible),
        employment_type_frequency=_frequencies(words(row.employment_type or "") or "unknown" for row in eligible),
        work_arrangement_frequency=_frequencies(_arrangement(row) for row in eligible),
        target=plan.target_postings, target_attainment=attainment,
        target_attainment_actual=percent(total, plan.target_postings),
        recency=RecencyAnalysis(
            start_date=plan.start_date, end_date=plan.end_date, explicit_window=explicit,
            publication_in_window=pub_in, publication_outside_window=pub_out, publication_unknown=pub_unknown,
            update_in_window=update_in, update_outside_window=update_out, update_unknown=update_unknown,
            publication_coverage=pub_coverage, update_coverage=update_coverage,
            publication_confidence=pub_confidence, update_confidence=update_confidence,
        ), limitations=limits, confidence=confidence(eligible_ids, total, level, limits),
    )


def skill_metrics(
    findings: list[SkillEvidence], analyzed_ids: list[str], eligible_count: int, source_limits: list[str],
) -> SkillsAnalysis:
    groups: dict[str, list[SkillEvidence]] = defaultdict(list)
    names: dict[str, str] = {}
    contexts: list[SkillEvidence] = []
    evidence_keys = set()
    for finding in sorted(findings, key=lambda row: (
        row.evidence_id, row.category, label(row.phrase), row.requirement, label(row.support)
    )):
        signature = (
            finding.evidence_id, label(finding.phrase), finding.category, finding.requirement, label(finding.support)
        )
        if signature in evidence_keys:
            continue
        evidence_keys.add(signature)
        qualified = qualify_finding(finding)
        if qualified is None:
            continue
        name, finding = qualified
        if finding.category in {"responsibility", "business_context", "seniority", "salary_context"}:
            contexts.append(finding)
        else:
            key = label(name)
            names.setdefault(key, name)
            groups[key].append(finding)
    denominator = len(analyzed_ids)
    analyzed_coverage = percent(denominator, eligible_count) or 0
    limits = [
        *source_limits, "Skills are explicit mentions in available listing snippets. Snippets may omit requirements.",
    ]
    if denominator < eligible_count:
        limits.append("Some eligible postings lacked a verifiable skill analysis.")
    if denominator < 20:
        limits.append("The analyzed sample is small.")
    counts: list[SkillFrequency] = []
    for key, evidence in groups.items():
        ids = sorted({row.evidence_id for row in evidence})
        # Choose the most frequently assigned category and break ties by its stable name.
        chosen_category = min({row.category for row in evidence}, key=lambda value: (
            -len({row.evidence_id for row in evidence if row.category == value}), value
        ))
        counts.append(SkillFrequency(
            name=names[key], category=chosen_category, count=len(ids),
            share=percent(len(ids), denominator), evidence=evidence,
            confidence=confidence(ids, denominator, "Medium" if (
                denominator >= 20 and len(ids) >= 5 and analyzed_coverage >= 70 and not source_limits
            ) else "Low", limits),
        ))
    counts.sort(key=lambda row: (-row.count, label(row.name)))
    return SkillsAnalysis(
        analyzed_count=denominator, frequencies=counts, contextual_evidence=contexts,
        confidence=confidence(analyzed_ids, eligible_count, "Medium" if (
            counts and denominator >= 20 and analyzed_coverage >= 70 and not source_limits
        ) else "Low", limits),
    )
