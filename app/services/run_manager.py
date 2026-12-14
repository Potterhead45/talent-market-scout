import hashlib
import logging
from collections import deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from threading import Event, RLock
from time import monotonic
from uuid import UUID, uuid4

from langgraph.types import Command
from langsmith import tracing_context

from app.agents.graph import new_thread
from app.api.schemas import (
    APIProblem, Clarification, Counts, NewRun, ProgressEvent, ResumeRun, RunSnapshot, RunStatus, SearchProgress,
)
from app.core.config import Settings
from app.reporting.render import RenderedReport, render_brief
from app.reporting.security import configured_secrets, redact, safe_source_url
from app.schemas.hiring_request import HiringCriteria
from app.schemas.report import MarketBrief
from app.schemas.search_plan import SearchPlan
from app.services.demo import EXAMPLES, example_for
from app.services.runtime import RunCancelled, Runtime, make_runtime

log = logging.getLogger(__name__)
ACTIVE = {"running", "discovering", "analyzing", "generating_report", "cancelling"}
STAGES = {
    "intake_request": ("intake", "Understanding the hiring request", "running"),
    "assess_request_clarity": ("clarity", "Checking role and location", "running"),
    "generate_search_plan": ("plan", "Preparing the search plan", "running"),
    "prepare_discovery": ("search", "Preparing the listing search", "discovering"),
    "execute_search_tools": ("search", "Searching job listings", "discovering"),
    "assess_search_sufficiency": ("sufficiency", "Checking evidence sufficiency", "discovering"),
    "broaden_search": ("broaden", "Broadening within approved constraints", "discovering"),
    "prepare_analysis": ("analysis", "Preparing evidence for analysis", "analyzing"),
    "analyze_evidence_batch": ("analysis", "Extracting skills from a batch", "analyzing"),
    "calculate_compensation_metrics": ("compensation", "Analyzing comparable compensation", "analyzing"),
    "prepare_report_context": ("report", "Preparing the market brief", "generating_report"),
    "validate_market_brief": ("validation", "Validating report evidence", "generating_report"),
    "render_market_brief": ("rendering", "Rendering the report and downloads", "generating_report"),
}


def owner_fingerprint(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class RunProblem(Exception):
    def __init__(self, http: int, code: str, message: str):
        self.http = http
        self.problem = APIProblem(code=code, message=message)


@dataclass
class _Run:
    id: UUID
    owner: str
    request: NewRun | None
    mode: str
    config: dict = field(default_factory=new_thread)
    status: RunStatus = "running"
    runtime: Runtime | None = None
    cancel: Event = field(default_factory=Event)
    updated: datetime = field(default_factory=lambda: datetime.now(UTC))
    touched: float = field(default_factory=monotonic)
    created: float = field(default_factory=monotonic)
    stage: str | None = None
    criteria: HiringCriteria | None = None
    plan: SearchPlan | None = None
    clarification: Clarification | None = None
    counts: Counts = field(default_factory=Counts)
    attempts: list[SearchProgress] = field(default_factory=list)
    events: deque[ProgressEvent] = field(default_factory=lambda: deque(maxlen=64))
    sequence: int = 0
    report: MarketBrief | None = None
    artifacts: RenderedReport | None = None
    warnings: list[str] = field(default_factory=list)
    error: APIProblem | None = None


class RunManager:
    def __init__(self, settings: Settings, factory: Callable[..., Runtime] = make_runtime, *, capacity: int = 32,
                 absolute_retention: bool = False):
        self.settings, self.factory = settings, factory
        self.capacity = capacity
        self.ttl = settings.web_session_ttl_minutes * 60
        self.absolute_retention = absolute_retention
        self.runs: dict[UUID, _Run] = {}
        self.lock = RLock()
        self.executor = ThreadPoolExecutor(max_workers=settings.web_max_active_runs, thread_name_prefix="scout")
        self.secrets = configured_secrets(settings)

    def close(self) -> None:
        with self.lock:
            for run in self.runs.values():
                run.cancel.set()
        self.executor.shutdown(wait=True, cancel_futures=True)
        with self.lock:
            for run in self.runs.values():
                self._release(run)

    def live_markets(self) -> list[str]:
        if not self.settings.web_live_enabled or self.settings.groq_api_key is None:
            return []
        return [country for country in ("IN", "US") if self.settings.jooble_region(country)[1] is not None]

    def start(self, owner: str, request: NewRun) -> RunSnapshot:
        if request.mode == "demo":
            selected = request.example_id or example_for(request.request)
            if selected is None or (selected != "zero-evidence" and example_for(request.request) != selected):
                raise RunProblem(422, "unsupported_demo", "Choose a supported synthetic request or enable local live research.")
            if selected == "zero-evidence" and request.request != EXAMPLES[selected].request:
                raise RunProblem(422, "unsupported_demo", "Use the predefined request for the zero-evidence example.")
            request = request.model_copy(update={"example_id": selected})
        elif not self.live_markets():
            raise RunProblem(403, "live_disabled", "Live research is unavailable. Use a synthetic example.")
        elif request.example_id is not None:
            raise RunProblem(422, "invalid_mode", "A synthetic example must use demo mode.")
        request = request.model_copy(update={"request": redact(request.request, self.secrets)})
        with self.lock:
            self._reserve(owner)
            run = _Run(uuid4(), owner, request, request.mode)
            self.runs[run.id] = run
            self.executor.submit(self._execute, run, {"hiring_request": request.request})
            return self._snapshot(run)

    def resume(self, owner: str, run_id: UUID, request: ResumeRun) -> RunSnapshot:
        with self.lock:
            run = self._owned(owner, run_id)
            pending = run.clarification
            if run.status != "awaiting_clarification" or pending is None or request.revision != pending.revision:
                raise RunProblem(409, "no_current_clarification", "This clarification is no longer current.")
            if len(request.answers) != len(pending.questions) or not any(request.answers):
                raise RunProblem(422, "invalid_answers", "Provide at least one answer and include a slot for each question.")
            self._check_worker(owner, run.id)
            run.status = "running"
            run.clarification = None
            self._event(run, "clarification", "Clarification submitted", "notice")
            answers = [redact(answer, self.secrets) for answer in request.answers]
            self.executor.submit(self._execute, run, Command(resume=answers))
            return self._snapshot(run)

    def get(self, owner: str, run_id: UUID) -> RunSnapshot:
        with self.lock:
            return self._snapshot(self._owned(owner, run_id))

    def cancel(self, owner: str, run_id: UUID) -> RunSnapshot:
        with self.lock:
            run = self._owned(owner, run_id)
            if run.status in ACTIVE:
                if run.status != "cancelling":
                    run.cancel.set()
                    run.status = "cancelling"
                    self._event(run, "cancel", "Cancellation requested. In-flight work may finish.", "notice")
            elif run.status == "awaiting_clarification":
                run.cancel.set()
                self._cancelled(run)
                self._release(run)
            elif run.status != "cancelled":
                raise RunProblem(409, "run_finished", "This run has already finished.")
            return self._snapshot(run)

    def import_report(self, owner: str, source: MarketBrief) -> RunSnapshot:
        data = redact(source.model_dump(mode="json"), self.secrets)
        for evidence in data["evidence_references"]:
            evidence["source_url"] = safe_source_url(evidence["source_url"])
        try:
            report = MarketBrief.model_validate(data)
            rendered = render_brief(report)
        except (ValueError, KeyError):
            raise RunProblem(422, "invalid_report", "The report could not be validated for safe display.") from None
        with self.lock:
            self._prune()
            if len(self.runs) >= self.capacity:
                raise RunProblem(429, "capacity", "The local run store is full. Try again after an older run expires.")
            run = _Run(uuid4(), owner, None, "imported", report=report, artifacts=rendered, plan=report.search_plan,
                       criteria=report.clarified_criteria, warnings=report.warnings, counts=Counts(provider_requests=0))
            self.runs[run.id] = run
            self._complete(run, imported=True)
            return self._snapshot(run)

    def output(self, owner: str, run_id: UUID) -> tuple[MarketBrief, RenderedReport]:
        with self.lock:
            run = self._owned(owner, run_id)
            if run.report is None or run.artifacts is None:
                raise RunProblem(409, "report_not_ready", "The report is not available for this run.")
            return run.report, run.artifacts

    def _execute(self, run: _Run, graph_input: dict | Command) -> None:
        def check():
            if run.cancel.is_set():
                raise RunCancelled

        try:
            check()
            if run.runtime is None:
                run.runtime = self.factory(self.settings, run.request, check)
            graph = run.runtime.graph
            with tracing_context(enabled=False):
                for chunk in graph.stream(graph_input, run.config, stream_mode=["tasks", "updates"],
                                          version="v2", durability="sync"):
                    with self.lock:
                        check()
                        self._consume(run, chunk)
                snapshot = graph.get_state(run.config)
            with self.lock:
                check()
                if snapshot.interrupts:
                    payload = snapshot.interrupts[0].value
                    run.clarification = Clarification(
                        revision=uuid4(), questions=redact(payload["questions"], self.secrets),
                        choices=redact(payload.get("choices", {}), self.secrets), attempt=payload["attempt"],
                    )
                    run.status = "awaiting_clarification"
                    self._event(run, "clarification", "Waiting for clarification", "waiting")
                elif snapshot.values.get("final_market_brief") and snapshot.values.get("report_artifacts"):
                    run.report = snapshot.values["final_market_brief"]
                    run.artifacts = snapshot.values["report_artifacts"]
                    self._complete(run)
                else:
                    error = "The request could not be clarified." if snapshot.values.get(
                        "execution_status"
                    ) == "insufficient_input" else "Research finished without a validated report."
                    self._failed(run, error)
        except RunCancelled:
            with self.lock:
                self._cancelled(run)
        except Exception as error:
            # Provider exception messages can include request headers and URLs.
            log.warning("Research run %s failed (%s)", run.id, type(error).__name__)
            with self.lock:
                if run.cancel.is_set():
                    self._cancelled(run)
                else:
                    self._failed(run, "Research could not finish. Try starting a new run.")
        finally:
            with self.lock:
                if run.status not in ACTIVE and run.status != "awaiting_clarification":
                    self._release(run)

    def _consume(self, run: _Run, chunk: dict) -> None:
        data = chunk["data"]
        if chunk["type"] == "tasks" and "input" in data:
            stage = STAGES.get(data["name"])
            if stage:
                self._event(run, stage[0], stage[1], "started")
                run.status = stage[2]
                if stage[0] == "analysis" and "analysis_batch_index" in data["input"]:
                    run.counts.current_batch = data["input"]["analysis_batch_index"] + 1
            return
        if chunk["type"] != "updates" or not isinstance(data, dict):
            return
        for node, updates in data.items():
            if not isinstance(updates, dict):
                continue
            if node in STAGES and node != "execute_search_tools":
                stage, label, _ = STAGES[node]
                self._event(run, stage, label, "finished")
            if (assessment := updates.get("assessment")) is not None:
                run.criteria = HiringCriteria.model_validate(redact(assessment.criteria.model_dump(), self.secrets))
            if (plan := updates.get("search_plan")) is not None:
                run.plan = SearchPlan.model_validate(redact(plan.model_dump(), self.secrets))
            for channel, name in (("provider_call_count", "provider_requests"), ("raw_posting_count", "raw_postings")):
                if channel in updates:
                    setattr(run.counts, name, updates[channel])
            for channel, name in (
                ("unique_postings", "unique_postings"), ("relevant_postings", "relevant_postings"),
                ("rejected_postings", "rejected_postings"), ("analysis_batches", "total_batches"),
                ("analysis_analyzed_ids", "analyzed_postings"),
            ):
                if channel in updates:
                    setattr(run.counts, name, len(updates[channel]))
            if "analysis_batch_results" in updates:
                run.counts.analyzed_postings = len({
                    key for output in updates["analysis_batch_results"].values() for key in output.analyzed_evidence_ids
                })
            if "search_attempt_history" in updates:
                run.attempts = [
                    SearchProgress(attempt=item["attempt"], pages=len(item["pages"]),
                                   reason=redact(item["reason"], self.secrets))
                    for item in updates["search_attempt_history"]
                ]
            for key in ("warnings", "analysis_warnings"):
                if key in updates:
                    run.warnings = list(dict.fromkeys([*run.warnings, *redact(updates[key], self.secrets)]))[-20:]
            if node == "execute_search_tools":
                self._event(run, "postings", "Validated and deduplicated retrieved postings", "finished")

    def _owned(self, owner: str, run_id: UUID) -> _Run:
        self._prune()
        run = self.runs.get(run_id)
        if run is None or run.owner != owner:
            raise RunProblem(404, "run_not_found", "This run is unavailable or has expired.")
        run.touched = monotonic()
        return run

    def _prune(self):
        now = monotonic()
        expired = [key for key, run in self.runs.items() if run.status not in ACTIVE
                   and now - (run.created if self.absolute_retention else run.touched) > self.ttl]
        for key in expired:
            self._release(self.runs.pop(key))

    def _reserve(self, owner: str):
        self._prune()
        if len(self.runs) >= self.capacity:
            raise RunProblem(429, "capacity", "The local run store is full. Try again after an older run expires.")
        self._check_worker(owner)

    def _check_worker(self, owner: str, run_id: UUID | None = None):
        active = [run for run in self.runs.values() if run.status in ACTIVE and run.id != run_id]
        if any(run.owner == owner for run in active):
            raise RunProblem(409, "session_busy", "This session already has research in progress.")
        if len(active) >= self.settings.web_max_active_runs:
            raise RunProblem(429, "workers_busy", "The local research workers are busy. Try again shortly.")

    @staticmethod
    def _release(run: _Run) -> None:
        if run.runtime is not None:
            run.runtime.close()
            run.runtime = None

    def _event(self, run: _Run, stage: str, label: str, status: str):
        run.sequence += 1
        run.stage = stage
        run.updated, run.touched = datetime.now(UTC), monotonic()
        run.events.append(ProgressEvent(sequence=run.sequence, stage=stage, label=label, state=status))

    def _complete(self, run: _Run, *, imported: bool = False):
        run.status = "completed" if run.report.status == "complete" else "completed_with_limitations"
        self._event(run, "complete", "Saved brief loaded" if imported else "Market brief ready", "finished")

    def _failed(self, run: _Run, message: str):
        run.status = "failed"
        run.error = APIProblem(code="research_failed", message=message)
        self._event(run, "failed", message, "notice")

    def _cancelled(self, run: _Run):
        run.status = "cancelled"
        run.clarification = None
        self._event(run, "cancel", "Research cancelled", "notice")

    @staticmethod
    def _snapshot(run: _Run) -> RunSnapshot:
        return RunSnapshot(
            id=run.id, mode=run.mode, request=run.request.request if run.request else None, status=run.status,
            updated_at=run.updated, stage=run.stage, criteria=run.criteria, plan=run.plan,
            clarification=run.clarification, counts=run.counts.model_copy(), attempts=list(run.attempts),
            events=list(run.events), report_available=run.report is not None, warnings=list(run.warnings),
            error=run.error,
        )
