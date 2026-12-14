from dataclasses import dataclass
from datetime import date
from typing import Any, Callable

import httpx

from app.agents.analysis import AnalysisNodes
from app.agents.discovery import DiscoveryNodes
from app.agents.graph import build_graph
from app.agents.report import ReportNodes
from app.analysis.batches import GroqBatchExtractor
from app.api.schemas import NewRun
from app.core.config import Settings
from app.core.llm import GroqPlanner, GroqToolSelector, build_chat_model
from app.providers.jooble import route_jooble
from app.reporting.synthesis import GroqReportSynthesizer
from app.services.demo import DemoExtractor, DemoJobs, DemoNarrative, DemoPlanner, DemoSelector


class RunCancelled(RuntimeError):
    pass


@dataclass
class Runtime:
    graph: Any
    close: Callable[[], None]


class _Guarded:
    def __init__(self, dependency, check: Callable[[], None]):
        self.dependency, self.check = dependency, check

    def __getattr__(self, name: str):
        invoke = getattr(self.dependency, name)

        def guarded(*args, **kwargs):
            self.check()
            return invoke(*args, **kwargs)

        return guarded


def make_runtime(settings: Settings, request: NewRun, check: Callable[[], None]) -> Runtime:
    synthetic = request.mode == "demo"
    budget = settings.model_copy(update={
        "target_postings": request.target_postings or (24 if synthetic else min(settings.target_postings, 100)),
        "max_provider_calls_per_run": request.max_provider_calls or min(settings.max_provider_calls_per_run, 12),
        "max_analysis_llm_calls": (min(settings.max_analysis_llm_calls, 20) if request.max_analysis_calls is None
                                   else request.max_analysis_calls),
    })
    client = None
    try:
        if synthetic:
            reference = date(2026, 12, 14)
            planner = DemoPlanner(request.example_id, reference)
            provider = lambda _: DemoJobs(planner, 0 if request.example_id == "zero-evidence" else 32)
            selector, extractor, narrator = DemoSelector(), DemoExtractor(planner), DemoNarrative()
        else:
            reference = date.today()
            chat = build_chat_model(budget)
            client = httpx.Client(transport=httpx.HTTPTransport(retries=0))
            planner = GroqPlanner(chat)
            provider = lambda country: route_jooble(budget, client, country)
            selector, extractor = GroqToolSelector(chat), GroqBatchExtractor(chat)
            narrator = GroqReportSynthesizer(chat) if budget.max_report_llm_calls else None
        graph = build_graph(
            budget, _Guarded(planner, check), today=lambda: reference,
            discovery=DiscoveryNodes(budget, _Guarded(selector, check), lambda code: _Guarded(provider(code), check)),
            analysis=AnalysisNodes(budget, _Guarded(extractor, check)),
            report=ReportNodes(budget, _Guarded(narrator, check) if narrator else None, synthetic=synthetic),
        )
    except Exception:
        if client is not None:
            client.close()
        raise
    return Runtime(graph=graph, close=client.close if client is not None else lambda: None)
