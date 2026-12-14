import json
import re
from collections.abc import Callable
from datetime import UTC, datetime
from time import sleep
from typing import Protocol

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langsmith import tracing_context
from pydantic import ValidationError

from app.agents.evidence import EvidenceIndex, classify, coverage, eligible_titles
from app.agents.state import ScoutState
from app.core.config import Settings
from app.core.exceptions import ModelError
from app.prompts.discovery import SELECT_JOB_SEARCH
from app.providers.base import JobSearchPage, JobSearchRequest, JobsProvider, ProviderError
from app.providers.normalization import label, normalize_posting, words
from app.schemas.discovery import CompletionReason, PageRecord, ProviderIssue, Provenance, SearchAttempt
from app.schemas.search_plan import SearchPlan
from app.tools.jobs import build_job_search_tool

MAX_PAGE = 20
MAX_PAGE_SIZE = 20
MAX_TOOL_BATCH = 8
MAX_RETRY_DELAY = 2
TRANSIENT = {"rate_limit", "upstream", "network", "timeout"}
MARKET_UNAVAILABLE = {"authentication", "rate_limit", "endpoint", "missing_credential", "unsupported_market"}


class ToolSelector(Protocol):
    def invoke(self, messages: list[BaseMessage]) -> AIMessage: ...


class _BudgetedProvider:
    """One tool round's HTTP accounting, including at most one retry per selected page."""

    def __init__(self, provider: JobsProvider, state: ScoutState, limit: int, wait: Callable[[float], None]):
        self.provider = provider
        self.count = state["provider_call_count"]
        self.attempt = state["current_search_attempt"]
        self.issues: list[ProviderIssue] = []
        self.limit = limit
        self.wait = wait

    def search(self, request: JobSearchRequest) -> JobSearchPage:
        self.count += 1
        try:
            return self.provider.search(request)
        except ProviderError as error:
            self._record(request, error)
            delay = error.retry_after if error.retry_after is not None else 0.5
            if error.code not in TRANSIENT or self.count >= self.limit or not 0 <= delay <= MAX_RETRY_DELAY:
                raise
        self.wait(delay)
        self.count += 1
        try:
            return self.provider.search(request)
        except ProviderError as error:
            self._record(request, error)
            raise

    def _record(self, request: JobSearchRequest, error: ProviderError) -> None:
        self.issues.append(_provider_issue(error, self.attempt, self.count, request.page))


def _provider_issue(error: ProviderError, attempt: int, count: int, page: int | None) -> ProviderIssue:
    return {
        "code": error.code, "message": str(error), "attempt": attempt,
        "request_number": count, "page": page, "retry_after_seconds": error.retry_after, "raw_count": error.raw_count,
    }


def _queries(plan: SearchPlan, attempt: int) -> list[str]:
    def query(title: str) -> str:
        if attempt == 1:
            return '"' + title.replace('"', "") + '"'
        if attempt == 2:
            return title.replace('"', "")
        tokens = words(title).split()
        return " ".join(tokens[-1:] + tokens[:-1])

    unique: dict[str, str] = {}
    for title in eligible_titles(plan):
        value = query(title)
        if words(value):
            unique.setdefault(label(value), value)
    return list(unique.values())


def _fingerprint(plan: SearchPlan, keyword: str, page: int) -> str:
    return json.dumps([plan.country, label(plan.location), label(keyword), page], separators=(",", ":"))


def _eligible_queries(state: ScoutState, attempt: int) -> list[str]:
    plan = state["search_plan"]
    seen = set(state["executed_query_fingerprints"])
    return [query for query in _queries(plan, attempt) if _fingerprint(plan, query, 1) not in seen]


def _page_size(plan: SearchPlan) -> int:
    return min(MAX_PAGE_SIZE, plan.target_postings)


def _classify(records, state: ScoutState) -> tuple[list[str], dict[str, list[str]], dict[str, list[str]]]:
    relevant: list[str] = []
    rejected: dict[str, list[str]] = {}
    uncertain: dict[str, list[str]] = {}
    criteria = state["assessment"].criteria
    for evidence_id, record in records.items():
        rejection, uncertainty = classify(
            record["posting"], state["search_plan"], explicit_dates=bool(criteria.start_date or criteria.end_date)
        )
        if rejection:
            rejected[evidence_id] = rejection
        elif uncertainty:
            uncertain[evidence_id] = uncertainty
        else:
            relevant.append(evidence_id)
    return relevant, rejected, uncertain


class DiscoveryNodes:
    def __init__(
        self,
        settings: Settings,
        selector: ToolSelector,
        provider_for: Callable[[str], JobsProvider],
        *,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        wait: Callable[[float], None] = sleep,
        progress: Callable[[PageRecord | SearchAttempt], None] | None = None,
    ):
        self.settings = settings
        self.selector = selector
        self.provider_for = provider_for
        self.now = now
        self.wait = wait
        self.progress = progress

    def prepare(self, state: ScoutState) -> dict:
        initialized = {
            "execution_status": "discovering", "provider_call_count": 0, "tool_round_count": 0,
            "executed_query_fingerprints": [], "seen_page_source_ids": {}, "raw_posting_count": 0,
            "normalized_posting_count": 0, "unique_postings": {}, "relevant_postings": [],
            "rejected_postings": {}, "uncertain_postings": {}, "duplicate_count": 0,
            "search_attempt_history": [], "provider_unavailable": False,
            "discovery_completion_reason": None, "partial_result": False,
        }
        started = {**initialized, **self._start_attempt({**state, **initialized}, 1)}
        try:
            self.provider_for(state["search_plan"].country)
        except ProviderError as error:
            started.update(provider_unavailable=True, provider_errors=[_provider_issue(error, 1, 0, None)])
        return started

    def _start_attempt(self, state: ScoutState, attempt: int) -> dict:
        plan = state["search_plan"]
        history = state["search_attempt_history"]
        queries = _eligible_queries(state, attempt)
        record: SearchAttempt = {
            "attempt": attempt,
            "reason": {
                1: "Initial title phrases",
                2: "Insufficient evidence. Try the same eligible titles without quotation marks.",
                3: "Insufficient evidence. Try the same role tokens in a different order.",
            }[attempt],
            "previous_queries": history[-1]["queries"] if history else [],
            "queries": queries,
            "constraints": {
                "role": plan.canonical_title, "country": plan.country, "location": plan.location,
                "seniority": plan.seniority, "work_arrangement": plan.work_arrangement,
                "employment_type": plan.employment_type, "currency": plan.preferred_currency,
                "start_date": plan.start_date.isoformat(), "end_date": plan.end_date.isoformat(),
            },
            "pages": [],
            "remaining_budget": self.settings.max_provider_calls_per_run - state["provider_call_count"],
        }
        if self.progress:
            self.progress(record)
        return {
            "current_search_attempt": attempt, "search_retry_count": attempt - 1,
            "search_attempt_history": [*history, record],
            "active_search_queries": dict.fromkeys(queries, 1),
            "tool_messages": [], "pending_tool_message": None, "invalid_tool_arguments": {},
            "attempt_tool_rounds": 0, "model_stopped": False, "model_failed": False,
        }

    def broaden(self, state: ScoutState) -> dict:
        return self._start_attempt(state, state["current_search_attempt"] + 1)

    def select_tools(self, state: ScoutState) -> dict:
        plan = state["search_plan"]
        context = {
            "approved_scope": plan.model_dump(mode="json", exclude={"assumptions"}),
            "eligible_queries": [
                {"keywords": keyword, "page": page} for keyword, page in state["active_search_queries"].items()
                if page is not None
            ],
            "page_size": _page_size(plan),
            "relevant_postings": len(state["relevant_postings"]),
            "provider_calls_remaining": self.settings.max_provider_calls_per_run - state["provider_call_count"],
            "rounds_remaining": self.settings.max_tool_rounds_per_attempt - state["attempt_tool_rounds"],
        }
        updates = {
            "tool_round_count": state["tool_round_count"] + 1,
            "attempt_tool_rounds": state["attempt_tool_rounds"] + 1,
        }
        try:
            reply = self.selector.invoke([
                SystemMessage(content=SELECT_JOB_SEARCH), *state["tool_messages"],
                HumanMessage(content=json.dumps(context)),
            ])
        except ModelError as error:
            return {**updates, "model_failed": True, "pending_tool_message": None, "errors": [str(error)]}
        calls = reply.tool_calls
        call_ids = [call.get("id") for call in calls]
        if reply.invalid_tool_calls or len(calls) > MAX_TOOL_BATCH or len(set(call_ids)) != len(calls) or any(
            not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value) for value in call_ids
        ):
            return {
                **updates, "model_failed": True, "pending_tool_message": None,
                "errors": ["Groq returned malformed or excessive tool calls."],
            }
        if not calls:
            return {**updates, "model_stopped": True, "pending_tool_message": None}

        sanitized = []
        invalid = {}
        for call in calls:
            args, reason = self._validate_args(call, state)
            if reason:
                invalid[call["id"]] = reason
            sanitized.append({"name": "search_jobs", "id": call["id"], "args": args, "type": "tool_call"})
        return {
            **updates, "pending_tool_message": AIMessage(content="", tool_calls=sanitized),
            "invalid_tool_arguments": invalid,
        }

    @staticmethod
    def _validate_args(call: dict, state: ScoutState) -> tuple[dict, str | None]:
        if call["name"] != "search_jobs":
            return {}, "unknown_tool"
        try:
            request = JobSearchRequest.model_validate(call["args"])
        except ValidationError:
            return {}, "invalid_arguments"
        plan = state["search_plan"]
        if request.country != plan.country or request.location != plan.location:
            return {}, "out_of_scope_geography"
        if request.keywords not in state["active_search_queries"]:
            return {}, "unapproved_query"
        if request.page > MAX_PAGE or request.page_size != _page_size(plan):
            return {}, "invalid_page"
        if _fingerprint(plan, request.keywords, request.page) in state["executed_query_fingerprints"]:
            return {}, "repeated_query"
        if state["active_search_queries"][request.keywords] != request.page:
            return {}, "ineligible_page"
        return request.model_dump(), None

    def execute_tools(self, state: ScoutState) -> dict:
        plan = state["search_plan"]
        try:
            provider = self.provider_for(plan.country)
        except ProviderError as error:
            return {
                "provider_unavailable": True, "pending_tool_message": None,
                "provider_errors": [_provider_issue(
                    error, state["current_search_attempt"], state["provider_call_count"], None
                )],
            }
        budget = _BudgetedProvider(provider, state, self.settings.max_provider_calls_per_run, self.wait)
        tool = build_job_search_tool(budget)
        query_pages = dict(state["active_search_queries"])
        fingerprints = dict.fromkeys(state["executed_query_fingerprints"])
        page_ids = dict(state["seen_page_source_ids"])
        index = EvidenceIndex(state["unique_postings"])
        relevant, rejected, uncertain = (
            state["relevant_postings"], state["rejected_postings"], state["uncertain_postings"]
        )
        responses: list[ToolMessage] = []
        requested_pages: list[PageRecord] = []
        batch = []
        unavailable = False
        raw = state["raw_posting_count"]
        normalized = state["normalized_posting_count"]
        selected = state["pending_tool_message"]
        for call in selected.tool_calls:
            reason = state["invalid_tool_arguments"].get(call["id"])
            if reason is None:
                request = JobSearchRequest.model_validate(call["args"])
                fingerprint = _fingerprint(plan, request.keywords, request.page)
                if fingerprint in fingerprints:
                    reason = "repeated_query"
                elif query_pages[request.keywords] != request.page:
                    reason = "ineligible_page"
                elif unavailable or budget.count >= budget.limit or len(relevant) >= plan.target_postings:
                    reason = "retrieval_stopped"
            if reason:
                responses.append(self._reply(call["id"], {"status": reason}))
                continue

            fingerprints[fingerprint] = None
            with tracing_context(enabled=False):
                result = tool.invoke(request.model_dump())
            added = 0
            page_record: PageRecord = {
                "keywords": request.keywords, "page": request.page, "page_size": request.page_size,
                "provider_total": None, "raw_count": 0, "normalized_count": 0, "new_source_ids": 0,
                "relevant_total": len(relevant), "next_page": None, "outcome": "provider_error",
            }
            if "error" in result:
                code = result["error"]["code"]
                unavailable = code in MARKET_UNAVAILABLE
                failed_rows = budget.issues[-1]["raw_count"]
                raw += failed_rows
                page_record.update(outcome=code, raw_count=failed_rows)
            else:
                page = JobSearchPage.model_validate(result)
                stamp = self.now()
                postings = [normalize_posting(post, plan.country, stamp) for post in page.postings]
                batch.extend(postings)
                ids = {f"{post.provider}:{post.source_id}" for post in postings}
                prior = set(page_ids.get(request.keywords, []))
                new_ids = ids - prior
                page_ids[request.keywords] = sorted(prior | ids)
                raw_count = len(page.postings) if page.raw_count is None else page.raw_count
                raw += raw_count
                normalized += len(postings)
                for posting in postings:
                    origin: Provenance = {
                        "provider": posting.provider, "source_id": posting.source_id, "source_url": str(posting.url),
                        "keywords": request.keywords, "location": plan.location, "country": plan.country,
                        "page": request.page, "attempt": state["current_search_attempt"], "retrieved_at": stamp.isoformat(),
                    }
                    added += index.add(posting, origin)
                relevant, rejected, uncertain = _classify(index.records, state)
                next_page = (
                    page.next_page if new_ids and page.next_page == request.page + 1 and page.next_page <= MAX_PAGE
                    else None
                )
                page_record.update(
                    provider_total=page.total_count, raw_count=raw_count, normalized_count=len(postings),
                    new_source_ids=len(new_ids), relevant_total=len(relevant), next_page=next_page,
                    outcome="empty_page" if not ids else "repeated_page" if not new_ids else "retrieved",
                )
            query_pages[request.keywords] = page_record["next_page"]
            requested_pages.append(page_record)
            if self.progress:
                self.progress(page_record)
            responses.append(self._reply(call["id"], {
                "status": page_record["outcome"], "raw_count": page_record["raw_count"],
                "next_page": page_record["next_page"], "new_unique": added, "relevant_total": len(relevant),
                "provider_calls_remaining": budget.limit - budget.count,
            }))

        history = state["search_attempt_history"]
        current = {
            **history[-1], "pages": [*history[-1]["pages"], *requested_pages],
            "remaining_budget": budget.limit - budget.count,
        }
        return {
            "active_search_queries": query_pages, "pending_tool_message": None, "invalid_tool_arguments": {},
            "executed_query_fingerprints": list(fingerprints), "seen_page_source_ids": page_ids,
            "tool_messages": [*state["tool_messages"], selected, *responses],
            "provider_call_count": budget.count, "provider_errors": budget.issues, "provider_unavailable": unavailable,
            "raw_posting_count": raw, "normalized_posting_count": normalized, "retrieved_postings": batch,
            "unique_postings": index.records, "relevant_postings": relevant, "rejected_postings": rejected,
            "uncertain_postings": uncertain, "duplicate_count": normalized - len(index.records),
            "search_attempt_history": [*history[:-1], current],
        }

    @staticmethod
    def _reply(call_id: str, data: dict) -> ToolMessage:
        return ToolMessage(name="search_jobs", tool_call_id=call_id, content=json.dumps(data))

    def assess_sufficiency(self, state: ScoutState) -> dict:
        target = state["search_plan"].target_postings
        relevant = len(state["relevant_postings"])
        available = not state["provider_unavailable"]
        remaining = self.settings.max_provider_calls_per_run - state["provider_call_count"]
        eligible = sum(page is not None for page in state["active_search_queries"].values())
        rounds_left = state["attempt_tool_rounds"] < self.settings.max_tool_rounds_per_attempt
        reason: CompletionReason | None = None
        route = "finish"
        if relevant >= target:
            reason = "target_reached"
        elif not available:
            code = state["provider_errors"][-1]["code"]
            reason = code if code in {"missing_credential", "unsupported_market"} else "provider_failure"
        elif state["model_failed"]:
            reason = "model_failure"
        elif remaining <= 0:
            reason = "provider_budget"
        elif eligible and rounds_left and not state["model_stopped"]:
            route = "continue"
        elif (
            state["search_retry_count"] < min(self.settings.max_search_retries, 2)
            and _eligible_queries(state, state["current_search_attempt"] + 1)
        ):
            route = "broaden"
        elif state["model_stopped"]:
            reason = "model_stopped"
        elif eligible and not rounds_left:
            reason = "tool_round_budget"
        elif state["provider_errors"] and not relevant:
            reason = "provider_failure"
        else:
            reason = "queries_exhausted"
        return {
            "search_sufficiency": {
                "route": route, "reason": reason, "relevant_count": relevant, "target": target,
                "eligible_pages": eligible, "remaining_calls": remaining, "provider_available": available,
            }
        }

    def finish(self, state: ScoutState) -> dict:
        reason = state["search_sufficiency"]["reason"]
        relevant = state["relevant_postings"]
        has_evidence = bool(relevant or state["uncertain_postings"])
        complete = reason == "target_reached"
        failure = reason in {"missing_credential", "unsupported_market", "provider_failure", "model_failure"}
        status = "discovery_complete" if complete else "discovery_partial"
        if failure and not has_evidence:
            status = "discovery_unavailable"
        return {
            "execution_status": status, "discovery_completion_reason": reason,
            "partial_result": not complete and has_evidence,
            "data_coverage": coverage(
                state["unique_postings"], relevant, state["rejected_postings"], state["uncertain_postings"],
                state["raw_posting_count"], state["normalized_posting_count"],
            ),
        }
