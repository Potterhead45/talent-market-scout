from collections import Counter

from app.agents.state import ScoutState
from app.schemas.run_notes import DiscoveryCounts, SourceRunNotes


def capture_source_run(state: ScoutState) -> SourceRunNotes:
    existing = state.get("source_run_notes")
    if existing is not None:
        return existing
    assessment = state.get("assessment")
    coverage = state.get("data_coverage")
    errors = state.get("provider_errors") if "provider_call_count" in state else None
    clarification_attempts = state.get("clarification_attempt_count")
    return SourceRunNotes(
        original_request=state.get("hiring_request"),
        clarification_history=state.get("clarification_history") if clarification_attempts is not None else None,
        clarification_attempts=clarification_attempts,
        interpreted_criteria=assessment.criteria if assessment is not None else None,
        discovery_counts=DiscoveryCounts.model_validate({
            name: coverage[name] for name in DiscoveryCounts.model_fields
        }) if coverage is not None else None,
        rejection_reasons=_reason_counts(state.get("rejected_postings")),
        uncertainty_reasons=_reason_counts(state.get("uncertain_postings")),
        search_attempts=state.get("search_attempt_history"),
        provider_requests=state.get("provider_call_count"),
        tool_rounds=state.get("tool_round_count"),
        planning_llm_calls=state.get("planning_llm_calls"),
        provider_errors=errors, provider_error_count=len(errors) if errors is not None else None,
        completion_reason=state.get("discovery_completion_reason"),
        warnings=state.get("warnings"),
    )


def _reason_counts(postings: dict[str, list[str]] | None) -> dict[str, int] | None:
    if postings is None:
        return None
    counts = Counter(reason for reasons in postings.values() for reason in set(reasons))
    return dict(sorted(counts.items()))
