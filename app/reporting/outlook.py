from app.schemas.report import Insight, Outlook, OutlookClassification, OutlookIndicators
from app.schemas.search_plan import SearchPlan


def assess_outlook(plan: SearchPlan, evidence_ids: list[str], indicators: OutlookIndicators | None = None) -> Outlook:
    considered = ["Observed employer-side posting sample"]
    missing = ["Matched qualified applicants per opening", "Matched time-to-fill and comparison benchmark"]
    limitations = ["Listing counts do not measure candidate supply, application volume, or hiring outcomes."]
    classification = OutlookClassification.INSUFFICIENT_EVIDENCE
    explanation = "The available posting evidence is insufficient to assess how easy or difficult hiring will be."
    level = "Low"
    if indicators is not None and (
        indicators.role.casefold() == plan.canonical_title.casefold()
        and indicators.location.casefold() == plan.location.casefold() and indicators.country == plan.country
        and (indicators.window_start, indicators.window_end) == (plan.start_date, plan.end_date)
        and indicators.observed_requisitions >= 20 and indicators.benchmark_requisitions >= 20
    ):
        considered.extend(["Qualified applicants per opening", "Median time-to-fill relative to a comparable benchmark"])
        missing = []
        applicants = indicators.qualified_applicants_per_opening
        ratio = indicators.median_days_to_fill / indicators.benchmark_days_to_fill
        if applicants >= 10 and ratio <= .85:
            classification = OutlookClassification.FAVOURABLE
        elif applicants <= 3 and ratio >= 1.25:
            classification = OutlookClassification.HARD_TO_FILL
        elif 3 < applicants < 10 and .85 < ratio < 1.25:
            classification = OutlookClassification.COMPETITIVE
        if classification != OutlookClassification.INSUFFICIENT_EVIDENCE:
            level = "Medium"
            explanation = f"Matched hiring-funnel measures support a {classification.value.replace('_', ' ')} assessment under the documented heuristic."
        else:
            explanation = "The matched hiring-funnel measures do not agree strongly enough for a classification."
        limitations.append("Supplemental hiring-funnel values are caller supplied and apply to their reported sample.")
    return Outlook(
        classification=classification,
        rationale=Insight(text=explanation, level=level, evidence_ids=evidence_ids, evidence_count=len(evidence_ids),
                          denominator=len(evidence_ids), limitations=limitations),
        indicators_considered=considered, missing_indicators=missing,
        supplemental_indicators=indicators if not missing else None,
    )
