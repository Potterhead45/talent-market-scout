import html
import re
import tempfile
from pathlib import Path
from typing import TypedDict

from app.reporting.security import safe_source_url
from app.schemas.report import Insight, MarketBrief, Recommendation


class RenderedReport(TypedDict):
    json_text: str
    markdown: str


def _text(value: object) -> str:
    if value is None:
        return "Unavailable"
    flat = " ".join(str(value).split())
    return re.sub(r"([\\\x60*_[\]{}()#+!|~])", r"\\\1", html.escape(flat, quote=False))


def _money(value: float | None) -> str:
    return "Unavailable" if value is None else f"{value:,.2f}".removesuffix(".00")


def _percent(value: float | None) -> str:
    return "Unavailable" if value is None else f"{value:g}%"


def render_brief(brief: MarketBrief) -> RenderedReport:
    labels = {row.evidence_id: row.label for row in brief.evidence_references}
    plan, notes = brief.search_plan, brief.run_notes
    d, c, s = brief.demand.metrics, brief.compensation.metrics, brief.skills
    source = notes.source
    lines = [
        "# Talent Market Brief", "",
        f"**{_text(plan.canonical_title)} · {_text(plan.location)} ({_text(plan.country)})**", "",
        f"Search period {plan.start_date} to {plan.end_date} · Generated {brief.generated_at.isoformat()}",
        f"Report status: {_text(brief.status.replace('_', ' '))} · Schema {brief.schema_version} · ID {brief.report_id}",
    ]
    if brief.data_origin == "synthetic":
        lines.extend(["", "**Synthetic example. All inputs are fictional.**"])

    def section(title: str) -> None:
        lines.extend(["", f"## {title}", ""])

    def table(headers: tuple, rows) -> None:
        lines.extend(["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"])
        for row in rows:
            lines.append("| " + " | ".join(_text(value) for value in row) + " |")
        lines.append("")

    def refs(ids: list[str]) -> str:
        return ", ".join(labels[key] for key in ids) if ids else "None"

    def certainty(insight: Insight) -> str:
        return _text(f"{insight.level} confidence · {insight.evidence_count}/{insight.denominator} evidence · {refs(insight.evidence_ids)}")

    def insight(row: Insight) -> None:
        lines.extend([_text(row.text), "", certainty(row), ""])

    def recommendation(item: Recommendation) -> None:
        lines.append(f"- **{_text(item.action)}** {_text(item.rationale.text)} {certainty(item.rationale)}.")

    section("Executive Summary")
    lines.extend([" ".join(_text(item.text) for item in brief.executive_summary), ""])
    for item in brief.executive_summary:
        lines.append(f"- {certainty(item)}")

    section("Hiring Demand")
    insight(brief.demand.insight)
    table(("Sample measure", "Count"), [
        ("Relevant unique postings", d.relevant_unique_count), ("Analysis eligible", d.analysis_eligible_count),
        ("Successfully analyzed", d.successfully_analyzed_count), ("Distinct employers", d.distinct_employers),
        ("Eligible postings without employer", d.employers_missing),
        ("Search target", d.target), (
            "Actual target attainment" if d.target_attainment_actual is not None else "Target attainment (capped at 100%)",
            _percent(d.target_attainment_actual if d.target_attainment_actual is not None else d.target_attainment),
        ),
    ])
    if d.employer_frequency and max(d.employer_frequency.values()) == 1:
        lines.extend(["Every observed employer appeared once. No employer volume ranking is available.", ""])
    for heading, rows in (
        ("Observed employers", d.employer_frequency), ("Job titles", d.title_frequency),
        ("Locations", d.geographic_frequency), ("Observed seniority", d.seniority_frequency),
        ("Employment type", d.employment_type_frequency), ("Work arrangement", d.work_arrangement_frequency),
    ):
        if rows:
            display = (d.employer_display_names if heading == "Observed employers" else
                       d.title_display_names if heading == "Job titles" else {})
            table((heading, "Eligible postings"), ((display.get(key, key), value) for key, value in rows.items()))
    r = d.recency
    table(("Timestamp", "In window", "Outside window", "Unknown", "Coverage", "Confidence", "Evidence"), [
        ("Original publication", r.publication_in_window, r.publication_outside_window, r.publication_unknown,
         _percent(r.publication_coverage), r.publication_confidence.level, refs(r.publication_confidence.evidence_ids)),
        ("Last update", r.update_in_window, r.update_outside_window, r.update_unknown, _percent(r.update_coverage),
         r.update_confidence.level, refs(r.update_confidence.evidence_ids)),
    ])

    section("Compensation")
    insight(brief.compensation.insight)
    lines.extend([_text(brief.compensation.annualization_method), ""])
    table(("Coverage measure", "Postings", "Share of eligible"), [
        ("Salary text disclosed", c.salary_text_count, _percent(c.disclosure_coverage)),
        ("Usable annual amount", c.usable_annual_count, _percent(c.usable_coverage)),
    ])
    if c.observations:
        table(("Evidence", "Currency", "Salary kind", "Source range and period", "Annual range", "Observation midpoint"), (
            (labels[row.evidence_id], row.currency, row.kind, f"{_money(row.minimum)}–{_money(row.maximum)} per {row.period}",
             f"{_money(row.annual_minimum)}–{_money(row.annual_maximum)}" if row.annual_midpoint is not None else None,
             _money(row.annual_midpoint)) for row in c.observations
        ))
    if c.groups or c.seniority_groups:
        table(("Currency", "Salary kind", "Seniority", "Observations", "Median annual", "P25", "P75",
               "Middle 50% band", "Confidence", "Evidence"), (
            (g.currency, g.kind, g.seniority or "All", g.count, _money(g.median), _money(g.p25), _money(g.p75),
             "–".join(map(_money, g.middle_50_band)) if g.middle_50_band else None,
             g.confidence.level, refs(g.confidence.evidence_ids)) for g in c.groups + c.seniority_groups
        ))
    if c.usable_annual_count == 1:
        lines.extend(["A market salary band is unavailable with one usable observation.", ""])

    section("Skills and Competencies")
    insight(s.insight)
    for group, categories in (
        ("Technical skills and tools", {"technical", "tool"}), ("Soft skills", {"soft"}), ("Domain expertise", {"domain"}),
    ):
        rows = [item for item in s.ranked if item.frequency.category in categories]
        if rows:
            lines.extend([f"### {group}", ""])
            table(("Overall rank", "Observed skill", "Category", "Unique postings", "Analyzed share", "Required",
                   "Preferred", "Confidence", "Evidence"), (
                (f"{item.rank} (tie)" if item.tied else item.rank, item.frequency.name, item.frequency.category,
                 item.frequency.count, _percent(item.frequency.share), item.required_postings, item.preferred_postings,
                 item.frequency.confidence.level, refs(item.frequency.confidence.evidence_ids)) for item in rows
            ))
    if not s.ranked:
        lines.extend(["Ranked skill evidence is unavailable.", ""])
    if s.contextual_evidence:
        lines.extend(["### Responsibilities and business context", ""])
        table(("Source phrase", "Category", "Evidence"), (
            (row.phrase, row.category.replace("_", " "), labels[row.evidence_id]) for row in s.contextual_evidence
        ))

    section("Hiring Recommendations")
    lines.extend(["Each skill recommendation group shows up to four items. Equal counts use alphabetical order.", ""])
    rec = brief.recommendations
    recommendation(rec.title)
    recommendation(rec.salary)
    band = rec.salary_band
    value = f"{band.currency} {_money(band.annual_lower)}–{_money(band.annual_upper)}" if band else "Unavailable"
    lines.extend(["", "**Recommended annual salary band:** " + _text(value), ""])
    for name, items in (
        ("Potential core requirements", rec.potential_core), ("Optional or preferred competencies", rec.optional),
        ("Hiring-manager confirmation", rec.confirm_with_hiring_manager), ("Hiring strategy", rec.strategy),
    ):
        lines.extend([f"### {name}", ""])
        for item in items:
            recommendation(item)
        if not items:
            lines.append("No supported items.")
        lines.append("")

    section("Market Outlook")
    lines.extend([f"**{_text(brief.market_outlook.classification.value.replace('_', ' ').capitalize())}**", ""])
    insight(brief.market_outlook.rationale)
    lines.extend([f"- Considered: {_text(', '.join(brief.market_outlook.indicators_considered))}",
                  f"- Missing: {_text(', '.join(brief.market_outlook.missing_indicators) or 'None for this heuristic')}"])
    if brief.market_outlook.supplemental_indicators is not None:
        lines.append("")
        supplemental = brief.market_outlook.supplemental_indicators
        table(("Supplemental hiring-funnel measure", "Value"), [
            ("Source", supplemental.source),
            ("Observed requisitions", supplemental.observed_requisitions),
            ("Benchmark requisitions", supplemental.benchmark_requisitions),
            ("Qualified applicants per opening", supplemental.qualified_applicants_per_opening),
            ("Observed median days to fill", supplemental.median_days_to_fill),
            ("Benchmark median days to fill", supplemental.benchmark_days_to_fill),
        ])
    section("Evidence and Confidence")
    table(("Section", "Confidence", "Evidence count", "Denominator"), [
        ("Demand", d.confidence.level, d.confidence.evidence_count, d.confidence.denominator),
        ("Compensation", c.confidence.level, c.confidence.evidence_count, c.confidence.denominator),
        ("Skills", s.insight.level, s.insight.evidence_count, s.insight.denominator),
    ])
    lines.extend(["### Evidence appendix", ""])
    if not brief.evidence_references:
        lines.append("No accepted source references were available.")
    for item in brief.evidence_references:
        url = safe_source_url(item.source_url)
        link = f"[Listing](<{url}>)" if url else "Link unavailable"
        stamp = item.retrieved_at.isoformat() if item.retrieved_at else None
        lines.append(
            f"- **{item.label}** · {_text(item.provider)} · {_text(item.source_id)} · {link} · "
            f"{_text(item.evidence_id)} · Retrieved {_text(stamp)}"
            + ("" if item.analysis_eligible else " · Excluded from analysis")
        )

    section("Run Notes")
    lines.extend([f"**Original request:** {_text(source.original_request)}", "",
                  f"**Clarification attempts:** {_text(source.clarification_attempts)}", ""])
    for index, turn in enumerate(source.clarification_history or [], 1):
        lines.extend([f"### Clarification {index}", ""])
        table(("Question", "Answer"), (
            (question, turn.answers[i] if i < len(turn.answers) else None) for i, question in enumerate(turn.questions)
        ))
    if brief.clarified_criteria:
        table(("Clarified criterion", "Value"), (
            (name.replace("_", " "), value) for name, value in brief.clarified_criteria.model_dump(mode="json").items()
        ))
    else:
        lines.extend(["Historical clarified criteria are unavailable. The approved plan is shown below.", ""])
    table(("Approved search setting", "Value"), (
        (key.replace("_", " "), ", ".join(value) if isinstance(value, list) else value)
        for key, value in plan.model_dump(mode="json", exclude={"assumptions"}).items()
    ))
    table(("Run measure", "Value"), [
        ("Provider requests", source.provider_requests), ("Tool rounds", source.tool_rounds),
        ("Planning LLM calls", source.planning_llm_calls), ("Skills LLM calls", notes.analysis.llm_calls),
        ("Report LLM calls", notes.report_llm_calls), ("Report repair attempts", notes.report_repair_attempts),
        ("Narrative method", notes.narrative), ("Successful analysis batches", notes.analysis.successful_batches),
        ("Failed analysis batches", notes.analysis.failed_batches), ("Skipped analysis batches", notes.analysis.skipped_batches),
        ("Provider error count", source.provider_error_count), ("Discovery completion reason", source.completion_reason),
        ("Analysis completion", notes.analysis_status),
        ("Analysis-eligible postings", notes.analysis.eligible_count), ("Successfully analyzed", notes.analysis.analyzed_count),
        ("Salary disclosure coverage", _percent(notes.salary_disclosure_coverage)),
        ("Usable annual salary coverage", _percent(notes.usable_salary_coverage)),
        ("Original publication-date coverage", _percent(notes.publication_date_coverage)),
    ])
    counts = source.discovery_counts
    table(("Discovery measure", "Count"), [(key.replace("_", " "), getattr(counts, key) if counts else (
        d.relevant_unique_count if key == "relevant_records" else None
    )) for key in ("raw_records", "normalized_records", "duplicates", "unique_records", "relevant_records",
                   "rejected_records", "uncertain_records")])
    if source.rejection_reasons or source.uncertainty_reasons:
        lines.extend(["A posting can have more than one reason within its eligibility outcome.", ""])
        table(("Eligibility outcome", "Reason", "Postings"), (
            (outcome, reason.replace("_", " "), count)
            for outcome, reasons in (("Rejected", source.rejection_reasons), ("Uncertain", source.uncertainty_reasons))
            for reason, count in (reasons or {}).items()
        ))
    if source.search_attempts is None:
        lines.extend(["Historical search attempts and broadening decisions are unavailable.", ""])
    elif source.search_attempts:
        table(("Attempt", "Reason or broadening decision", "Queries", "Pages", "Remaining budget"), (
            (row["attempt"], row["reason"], ", ".join(row["queries"]), len(row["pages"]), row["remaining_budget"])
            for row in source.search_attempts
        ))
        if any(row["pages"] for row in source.search_attempts):
            table(("Attempt", "Executed query", "Page", "Provider-reported total", "Raw", "Normalized", "Outcome"), (
                (attempt["attempt"], page["keywords"], page["page"], page["provider_total"], page["raw_count"],
                 page["normalized_count"], page["outcome"])
                for attempt in source.search_attempts for page in attempt["pages"]
            ))
    if source.provider_errors:
        table(("Provider error", "Message", "Attempt", "Page"), (
            (issue["code"], issue["message"], issue["attempt"], issue["page"]) for issue in source.provider_errors
        ))
    if notes.assumptions:
        lines.extend(["### Search assumptions", ""] + [f"- {_text(value)}" for value in notes.assumptions])
    if brief.warnings:
        lines.extend(["", "### Warnings", ""] + [f"- {_text(value)}" for value in brief.warnings])
    section("Limitations")
    lines.extend(f"- {_text(value)}" for value in brief.limitations)
    return {"json_text": brief.model_dump_json(indent=2) + "\n", "markdown": "\n".join(lines).rstrip() + "\n"}


def export_private_report(brief: MarketBrief, rendered: RenderedReport) -> tuple[Path, Path]:
    root = Path("local-output")
    root.mkdir(exist_ok=True)
    target = root / f"{brief.report_id}-brief"
    with tempfile.TemporaryDirectory(prefix=".brief-", dir=root) as folder:
        staging = Path(folder) / "report"
        staging.mkdir()
        (staging / "market-brief.json").write_text(rendered["json_text"], encoding="utf-8", newline="\n")
        (staging / "market-brief.md").write_text(rendered["markdown"], encoding="utf-8", newline="\n")
        staging.rename(target)
    return target / "market-brief.json", target / "market-brief.md"
