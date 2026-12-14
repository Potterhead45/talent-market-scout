from collections import Counter

from langgraph.graph import END, StateGraph
from pydantic import ValidationError

from app.agents.state import ScoutState
from app.agents.run_notes import capture_source_run
from app.analysis.batches import BatchExtractor, BatchModelError
from app.analysis.compensation import parse_salary, summarize_compensation
from app.analysis.evidence import ModelEvidence, model_record, payload, verify_findings
from app.analysis.metrics import demand_metrics, observed_seniority, skill_metrics
from app.core.config import Settings
from app.providers.normalization import words
from app.schemas.analysis import (
    AnalysisBatchResult, AnalysisCoverage, AnalysisEvidenceReference, BatchDefinition, BatchExecution,
    EvidencePreparation, MarketAnalysisResult, percent,
)


class AnalysisNodes:
    def __init__(self, settings: Settings, extractor: BatchExtractor):
        self.settings = settings
        self.extractor = extractor

    def prepare(self, state: ScoutState) -> dict:
        plan = state["search_plan"]
        explicit = state.get("analysis_explicit_window")
        if explicit is None:
            criteria = state["assessment"].criteria
            explicit = bool(criteria.start_date or criteria.end_date)
        relevant = sorted(set(state["relevant_postings"]))
        eligible, excluded = [], {}
        snippets = 0
        batches: list[BatchDefinition] = []
        group: list[ModelEvidence] = []
        limits = list(state.get("analysis_source_limits", []))
        if state.get("provider_errors"):
            limits.append("Discovery recorded regional provider errors.")
        if state.get("discovery_completion_reason") not in {None, "target_reached"}:
            limits.append("Discovery ended below the requested target.")
        limit = self.settings.analysis_max_input_chars
        snippet_limit = min(1000, max(20, (limit - 150) // 12))
        skipped_oversize = 0

        def append_batch() -> None:
            batches.append({
                "batch_id": f"batch-{len(batches) + 1:03d}",
                "evidence_ids": [record["evidence_id"] for record in group],
                "input_chars": len(payload(group)),
            })

        for identifier in relevant:
            job = state["unique_postings"][identifier]["posting"]
            if job.posted_at is None and explicit:
                excluded[identifier] = "unknown_publication_date"
                continue
            if job.posted_at is not None and not plan.start_date <= job.posted_at.date() <= plan.end_date:
                excluded[identifier] = "outside_publication_window"
                continue
            eligible.append(identifier)
            record = model_record(identifier, job, snippet_limit)
            if not record["snippet"]:
                continue
            snippets += 1
            if len(payload([record])) > limit:
                skipped_oversize += 1
                continue
            if group and (len(group) >= self.settings.analysis_batch_size or len(payload([*group, record])) > limit):
                append_batch()
                group = []
            group.append(record)
        if group:
            append_batch()
        warnings = []
        if skipped_oversize:
            warnings.append(f"{skipped_oversize} snippet records exceeded the configured character budget.")
        if excluded:
            warnings.append(f"{len(excluded)} otherwise relevant records were excluded by publication eligibility.")
        return {
            "analysis_explicit_window": explicit, "analysis_source_limits": list(dict.fromkeys(limits)),
            "analysis_eligible_ids": eligible, "analysis_batches": batches, "analysis_batch_status": {},
            "analysis_batch_results": {}, "analysis_batch_index": 0, "analysis_llm_calls": 0,
            "analysis_snippet_limit": snippet_limit, "analysis_warnings": warnings,
            "analysis_preparation": EvidencePreparation(
                relevant_count=len(relevant), eligible_count=len(eligible), snippet_count=snippets,
                excluded_by_date=excluded, explicit_window=explicit,
            ),
        }

    def analyze_batch(self, state: ScoutState) -> dict:
        batches = state["analysis_batches"]
        index = state["analysis_batch_index"]
        states = dict(state["analysis_batch_status"])
        results = dict(state["analysis_batch_results"])
        calls_at_start = state["analysis_llm_calls"]
        calls = calls_at_start
        warnings = list(state["analysis_warnings"])
        budget = self.settings.max_analysis_llm_calls
        batch = batches[index]
        batch_id = batch["batch_id"]
        records = [
            model_record(key, state["unique_postings"][key]["posting"], state["analysis_snippet_limit"])
            for key in batch["evidence_ids"]
        ]
        approved_role = words(state["search_plan"].canonical_title)
        role_labels = {
            key: {approved_role, words(state["unique_postings"][key]["posting"].title)}
            for key in batch["evidence_ids"]
        }
        stop = None
        if calls >= budget:
            stop = "request_budget"
        else:
            reason = "malformed"
            for attempt in range(1 + self.settings.max_structured_output_retries):
                if calls >= budget:
                    break
                calls += 1
                try:
                    extraction = AnalysisBatchResult.model_validate(self.extractor.extract(records, retry=bool(attempt)))
                    validated, rejected = verify_findings(extraction, records, role_labels=role_labels)
                    results[batch_id] = validated
                    states[batch_id] = {
                        "status": "success", "calls": calls - calls_at_start, "error": None,
                        "rejected_findings": rejected,
                    }
                    if rejected:
                        warnings.append(f"{batch_id} discarded {rejected} findings without sufficient support.")
                    break
                except BatchModelError as error:
                    calls -= int(not error.attempted)
                    reason = error.reason
                    if reason in {"rate_limit", "unavailable"}:
                        stop = reason
                        break
                    if reason != "malformed":
                        break
                except (ValidationError, ValueError):
                    reason = "malformed"
            if batch_id not in states:
                states[batch_id] = {
                    "status": "failed", "calls": calls - calls_at_start, "error": reason, "rejected_findings": 0,
                }
                warnings.append(f"{batch_id} failed skill extraction ({reason}).")
            index += 1
        if stop is None and calls >= budget:
            stop = "request_budget"
        if stop and index < len(batches):
            skipped: BatchExecution = {"status": "skipped", "calls": 0, "error": stop, "rejected_findings": 0}
            states.update({remaining["batch_id"]: skipped for remaining in batches[index:]})
            warnings.append(f"{len(batches) - index} batches were skipped ({stop}).")
            index = len(batches)
        return {
            "analysis_batch_status": states, "analysis_batch_results": results,
            "analysis_batch_index": index, "analysis_llm_calls": calls, "analysis_warnings": warnings,
        }

    @staticmethod
    def merge(state: ScoutState) -> dict:
        allowed = set(state["analysis_eligible_ids"])
        analyzed, findings = set(), []
        for batch in state["analysis_batches"]:
            result = state["analysis_batch_results"].get(batch["batch_id"])
            if result is None:
                continue
            permitted = allowed.intersection(batch["evidence_ids"])
            analyzed.update(permitted.intersection(result.analyzed_evidence_ids))
            findings.extend(row for row in result.findings if row.evidence_id in permitted)
        return {
            "analysis_analyzed_ids": sorted(analyzed), "analysis_findings": findings,
            "analysis_failed_batch_ids": [
                key for key, status in state["analysis_batch_status"].items() if status["status"] == "failed"
            ],
        }

    @staticmethod
    def demand(state: ScoutState) -> dict:
        relevant = {key: state["unique_postings"][key]["posting"] for key in sorted(set(state["relevant_postings"]))}
        return {"analysis_demand": demand_metrics(
            relevant, state["analysis_eligible_ids"], state["analysis_analyzed_ids"], state["search_plan"],
            state["analysis_explicit_window"], state["analysis_source_limits"],
        )}

    @staticmethod
    def compensation(state: ScoutState) -> dict:
        ids = state["analysis_eligible_ids"]
        observations, salary_text_ids = [], set()
        for key in ids:
            posting = state["unique_postings"][key]["posting"]
            if posting.salary_text:
                salary_text_ids.add(key)
            salary = parse_salary(key, posting, model_record(key, posting)["snippet"], observed_seniority(posting))
            if salary is not None:
                observations.append(salary)
        return {"analysis_compensation": summarize_compensation(
            observations, salary_text_ids, state["analysis_preparation"].relevant_count, len(ids),
            state["search_plan"].preferred_currency, state["analysis_source_limits"],
            uncertain_dates=any(
                state["unique_postings"][row.evidence_id]["posting"].posted_at is None for row in observations
            ),
        )}

    @staticmethod
    def skills(state: ScoutState) -> dict:
        return {"analysis_skills": skill_metrics(
            state["analysis_findings"], state["analysis_analyzed_ids"],
            len(state["analysis_eligible_ids"]), state["analysis_source_limits"],
        )}

    @staticmethod
    def validate(state: ScoutState) -> dict:
        eligible, analyzed = state["analysis_eligible_ids"], state["analysis_analyzed_ids"]
        preparation = state["analysis_preparation"]
        counts = Counter(row["status"] for row in state["analysis_batch_status"].values())
        warnings = list(state["analysis_warnings"])
        if not eligible:
            status = "insufficient_evidence"
            warnings.append("No relevant records satisfied the analysis eligibility criteria.")
        elif len(analyzed) < len(eligible):
            status = "partial"
            warnings.append("Skill coverage is incomplete. Demand and compensation use the eligible sample independently.")
        else:
            status = "complete"
        refs = {}
        relevant = sorted(set(state["relevant_postings"]))
        for key in relevant:
            job = state["unique_postings"][key]["posting"]
            refs[key] = AnalysisEvidenceReference(
                provider=job.provider, source_id=job.source_id, source_url=str(job.url), retrieved_at=job.retrieved_at,
                text_source="snippet" if job.snippet is not None else "missing",
            )
        analysis = MarketAnalysisResult(
            status=status, search_plan=state["search_plan"], source_run_notes=capture_source_run(state),
            preparation=preparation, eligible_evidence_ids=eligible,
            analyzed_evidence_ids=analyzed,
            relevant_evidence_ids=relevant,
            coverage=AnalysisCoverage(
                eligible_count=len(eligible), snippet_count=preparation.snippet_count,
                analyzed_count=len(analyzed), analyzed_coverage=percent(len(analyzed), len(eligible)),
                successful_batches=counts["success"], failed_batches=counts["failed"],
                skipped_batches=counts["skipped"], llm_calls=state["analysis_llm_calls"],
            ),
            demand=state["analysis_demand"], compensation=state["analysis_compensation"], skills=state["analysis_skills"],
            evidence_references=refs, warnings=warnings, limitations=state["analysis_source_limits"],
        )
        return {"analysis_results": analysis, "analysis_status": analysis.status, "analysis_warnings": warnings}


def add_analysis_nodes(workflow: StateGraph, nodes: AnalysisNodes, entry: str, *, finish_at_end: bool = True) -> None:
    workflow.add_node("prepare_analysis", nodes.prepare)
    workflow.add_node("analyze_evidence_batch", nodes.analyze_batch)
    workflow.add_node("merge_analysis_batches", nodes.merge)
    workflow.add_node("calculate_demand_metrics", nodes.demand)
    workflow.add_node("calculate_compensation_metrics", nodes.compensation)
    workflow.add_node("aggregate_skill_evidence", nodes.skills)
    workflow.add_node("validate_market_analysis", nodes.validate)
    workflow.add_edge(entry, "prepare_analysis")
    routes = {"batch": "analyze_evidence_batch", "merge": "merge_analysis_batches"}

    def route_batch(state: ScoutState):
        return "batch" if state["analysis_batch_index"] < len(state["analysis_batches"]) else "merge"

    for source in ("prepare_analysis", "analyze_evidence_batch"):
        workflow.add_conditional_edges(source, route_batch, routes)
    workflow.add_edge("merge_analysis_batches", "calculate_demand_metrics")
    workflow.add_edge("calculate_demand_metrics", "calculate_compensation_metrics")
    workflow.add_edge("calculate_compensation_metrics", "aggregate_skill_evidence")
    workflow.add_edge("aggregate_skill_evidence", "validate_market_analysis")
    if finish_at_end:
        workflow.add_edge("validate_market_analysis", END)
