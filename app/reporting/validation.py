from decimal import Decimal

from app.analysis.compensation import _quantile
from app.schemas.analysis import MarketAnalysisResult
from app.schemas.report import MarketBrief


def validate_salary_arithmetic(analysis: MarketAnalysisResult) -> None:
    by_id = {row.evidence_id: row for row in analysis.compensation.observations}
    for row in by_id.values():
        if row.annual_midpoint is not None and abs(
            row.annual_midpoint - (row.annual_minimum + row.annual_maximum) / 2
        ) > .011:
            raise ValueError("An annual salary midpoint disagrees with its observed range.")
    for group in analysis.compensation.groups + analysis.compensation.seniority_groups:
        rows = [by_id.get(key) for key in group.confidence.evidence_ids]
        if not rows or any(row is None or row.annual_midpoint is None or (
            row.currency != group.currency or row.kind != group.kind
            or (group.seniority is not None and group.seniority != row.seniority)
        ) for row in rows):
            raise ValueError("Salary group references do not match comparable observations.")
        values = sorted(row.annual_midpoint for row in rows)
        if (group.minimum, group.maximum) != (values[0], values[-1]):
            raise ValueError("Salary group bounds disagree with normalized observations.")
        if len(values) > 1 and (group.p25, group.median, group.p75) != tuple(
            _quantile(values, Decimal(point)) for point in (".25", ".50", ".75")
        ):
            raise ValueError("Salary percentiles disagree with normalized observations.")


def validate_brief(brief: MarketBrief, expected: MarketBrief) -> None:
    """Validate against an independent deterministic reconstruction."""
    validated = MarketBrief.model_validate(brief.model_dump(mode="python"))
    if validated != expected:
        raise ValueError("Report claims disagree with the authoritative analysis or approved presentation.")
    criteria = validated.clarified_criteria
    plan = validated.search_plan
    if criteria is not None and any(
        requested is not None and requested != approved
        for requested, approved in (
            (criteria.role, plan.canonical_title), (criteria.country, plan.country), (criteria.location, plan.location),
            (criteria.seniority, plan.seniority), (criteria.employment_type, plan.employment_type),
            (criteria.work_arrangement, plan.work_arrangement), (criteria.preferred_currency, plan.preferred_currency),
            (criteria.start_date, plan.start_date), (criteria.end_date, plan.end_date),
        )
    ):
        raise ValueError("Clarified criteria contradict the approved search plan.")
    counts = validated.run_notes.source.discovery_counts
    if counts is not None and counts.relevant_records != validated.demand.metrics.relevant_unique_count:
        raise ValueError("Discovery totals disagree with the accepted sample.")
