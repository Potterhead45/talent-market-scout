"""Rebuild the public fictional examples through the complete research graph."""

from argparse import ArgumentParser
from datetime import UTC, datetime
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from langgraph.types import Command
from langsmith import tracing_context

from app.agents.analysis import AnalysisNodes
from app.agents.discovery import DiscoveryNodes
from app.agents.graph import build_graph, new_thread
from app.agents.report import ReportNodes
from app.core.config import Settings
from app.providers.base import JobSearchPage, JobSearchRequest
from app.schemas.report import MarketBrief
from app.services.demo import DemoExtractor, DemoJobs, DemoNarrative, DemoPlanner, DemoSelector

FIXTURE_TIME = datetime(2026, 12, 14, 12, tzinfo=UTC)


class BangaloreJobs(DemoJobs):
    def search(self, request: JobSearchRequest) -> JobSearchPage:
        page = super().search(request)
        if request.page == 2:
            first = super().search(request.model_copy(update={"page": 1}))
            # Replace one generated row with a repeated source to exercise deduplication.
            page.postings[0] = first.postings[-1]
        return page


class FixtureReport(ReportNodes):
    def __init__(self, settings: Settings, scenario: str):
        super().__init__(settings, DemoNarrative(), now=lambda: FIXTURE_TIME, synthetic=True)
        self.fixture_id = uuid5(NAMESPACE_URL, f"https://talent-scout.example/reports/{scenario}")

    def prepare(self, state):
        prepared = super().prepare(state)
        if "report_id" in prepared:
            prepared["report_id"] = self.fixture_id
        return prepared


def generate(scenario: str, destination: Path) -> None:
    bangalore = scenario == "bangalore"
    settings = Settings(target_postings=221 if bangalore else 30, max_provider_calls_per_run=12,
                        max_tool_rounds_per_attempt=12)
    planner = DemoPlanner(scenario, FIXTURE_TIME.date())
    provider = BangaloreJobs(planner, 222) if bangalore else DemoJobs(planner, 0)
    graph = build_graph(settings, planner, today=FIXTURE_TIME.date,
                       discovery=DiscoveryNodes(settings, DemoSelector(), lambda _: provider, now=lambda: FIXTURE_TIME),
                       analysis=AnalysisNodes(settings, DemoExtractor(planner)), report=FixtureReport(settings, scenario))
    thread = new_thread()
    request = "Data Analyst, Bangalore" if bangalore else "Engineer, Texas"
    with tracing_context(enabled=False):
        result = graph.invoke({"hiring_request": request}, thread, version="v2")
        if not bangalore:
            if not result.interrupts:
                raise ValueError("The Texas fixture must interrupt for clarification.")
            paused = graph.get_state(thread).config["configurable"]["thread_id"]
            result = graph.invoke(Command(resume=["Mechanical Engineer"]), thread, version="v2")
            if graph.get_state(thread).config["configurable"]["thread_id"] != paused:
                raise ValueError("The Texas fixture must resume the original thread.")

    report = result.value["final_market_brief"]
    artifacts = result.value["report_artifacts"]
    validated = MarketBrief.model_validate_json(artifacts["json_text"])
    if validated != report or validated.data_origin != "synthetic":
        raise ValueError("The exported fixture is not the validated synthetic graph output.")
    source = report.run_notes.source
    if bangalore:
        if (source.discovery_counts.relevant_records, source.discovery_counts.duplicates,
                report.run_notes.analysis.successful_batches) != (221, 1, 12):
            raise ValueError("The Bangalore fixture must demonstrate deduplication and 12 analysis batches.")
    elif (report.status != "insufficient_evidence" or report.search_plan.canonical_title != "Mechanical Engineer"
          or source.clarification_attempts != 1 or source.provider_requests != 3):
        raise ValueError("The Texas fixture must preserve clarification and bounded zero-evidence retrieval.")

    destination.mkdir(parents=True, exist_ok=True)
    stem = "bangalore-analyst" if bangalore else "texas-mechanical-engineer"
    (destination / f"{stem}.json").write_text(artifacts["json_text"], encoding="utf-8", newline="\n")
    (destination / f"{stem}.md").write_text(artifacts["markdown"], encoding="utf-8", newline="\n")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("docs/examples"))
    options = parser.parse_args()
    for example in ("bangalore", "texas"):
        generate(example, options.output)
