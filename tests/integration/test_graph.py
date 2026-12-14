from langgraph.types import Command, Interrupt

from app.agents.graph import build_graph, new_thread
from app.core.config import Settings
from app.schemas.hiring_request import ClarityAssessment


class StubPlanner:
    def __init__(self, *assessments, plan_updates=None):
        self.assessments = iter(assessments)
        self.plan_updates = plan_updates or {}

    def assess(self, context):
        return next(self.assessments)

    def plan(self, scope):
        return {**scope, "title_variants": [], "assumptions": [], **self.plan_updates}


def start(graph, request, config):
    return graph.invoke({"hiring_request": request}, config, version="v2")


def resume(graph, config, *answers):
    return graph.invoke(Command(resume=list(answers)), config, version="v2")


def test_clear_request_goes_directly_to_plan(today, clear_assessment):
    graph = build_graph(Settings(), StubPlanner(clear_assessment), today=lambda: today)
    result = start(graph, "Data Analyst, Bangalore", new_thread())
    state = result.value
    assert not result.interrupts
    assert state["execution_status"] == "plan_ready"
    assert state["clarification_attempt_count"] == 0
    assert state["search_plan"].model_dump(mode="json") == {
        "canonical_title": "Data Analyst", "title_variants": [], "country": "IN",
        "location": "Bangalore", "start_date": "2026-11-15", "end_date": "2026-12-14",
        "target_postings": 100, "seniority": None, "work_arrangement": None,
        "preferred_currency": None,
        "assumptions": ["Bangalore indicates India.",
                        "The search window defaults to 30 calendar days inclusive.",
                        "The default search end date is today."],
    }


def test_real_interrupt_resumes_same_thread_preserving_state(today, engineer_assessment):
    clarified = engineer_assessment.model_dump()
    clarified.update(clarification_required=False, missing_essentials=[], questions=[])
    clarified["criteria"]["role"] = "Mechanical Engineer"
    graph = build_graph(
        Settings(), StubPlanner(engineer_assessment, clarified),
        today=lambda: today,
    )
    config = new_thread()
    paused = start(graph, "Engineer, Texas", config)
    assert isinstance(paused.interrupts[0], Interrupt)
    assert paused.interrupts[0].value == {"questions": ["Which engineering specialty?"], "attempt": 1}
    checkpoint = graph.get_state(config)
    assert checkpoint.next == ("human_clarification",)
    assert checkpoint.values["hiring_request"] == "Engineer, Texas"
    assert checkpoint.values["country"] == "US"
    assert checkpoint.values["clarification_attempt_count"] == 0

    resolved = resume(graph, config, "Mechanical engineering")
    assert not resolved.interrupts
    state = resolved.value
    latest = graph.get_state(config)
    assert checkpoint.config["configurable"]["thread_id"] == latest.config["configurable"]["thread_id"]
    assert state["hiring_request"] == "Engineer, Texas"
    assert state["clarification_history"][0].answers == ["Mechanical engineering"]
    assert state["clarification_attempt_count"] == 1
    assert state["search_plan"].canonical_title == "Mechanical Engineer"
    assert state["search_plan"].location == "Texas"
    assert "requires its own endpoint and key" in state["warnings"][0]


def test_vague_answers_are_bounded_and_threads_are_isolated(today, engineer_assessment, clear_assessment):
    graph = build_graph(Settings(), StubPlanner(engineer_assessment, clear_assessment), today=lambda: today)
    first, second = new_thread(), new_thread()
    assert first["configurable"]["thread_id"] != second["configurable"]["thread_id"]
    paused = start(graph, "Engineer, Texas", first)
    independent = start(graph, "Data Analyst, Bangalore", second)
    assert independent.value["execution_status"] == "plan_ready"
    assert graph.get_state(first).interrupts == paused.interrupts
    repeated = resume(graph, first, "Anything.")
    assert repeated.interrupts[0].value["attempt"] == 2
    assert repeated.value["clarification_history"][0].answers == ["Anything."]
    exhausted = resume(graph, first, "Whatever is best")
    assert not exhausted.interrupts
    assert exhausted.value["execution_status"] == "insufficient_input"
    assert exhausted.value["clarification_attempt_count"] == 2
    assert exhausted.value["search_plan"] is None
    assert len(exhausted.value["clarification_history"]) == 2
    assert graph.get_state(second).values["clarification_history"] == []


def test_zero_attempt_limit_returns_recoverable_outcome(today, engineer_assessment):
    settings = Settings(max_clarification_attempts=0)
    graph = build_graph(settings, StubPlanner(engineer_assessment), today=lambda: today)
    result = start(graph, "Engineer, Texas", new_thread())
    assert not result.interrupts
    assert result.value["execution_status"] == "insufficient_input"


def test_generic_title_interrupts_even_if_model_marks_it_clear(today, engineer_assessment):
    broad = engineer_assessment.model_dump()
    broad.update(clarification_required=False, missing_essentials=[], questions=[])
    broad["criteria"]["role"] = "Engineer"
    graph = build_graph(Settings(), StubPlanner(broad), today=lambda: today)
    result = start(graph, "Engineer, Texas", new_thread())
    assert isinstance(result.interrupts[0], Interrupt)
    assert "specialty" in result.interrupts[0].value["questions"][0]
    assert result.value["assessment"].missing_essentials == ["role"]
    assert result.value["canonical_role"] is None


def test_generic_role_question_keeps_local_choices_on_their_existing_question(today):
    assessment = ClarityAssessment.model_validate({
        "clarification_required": True, "criteria": {"role": "Engineer", "country": "US"},
        "missing_essentials": ["location"], "questions": ["Which state?"],
        "question_choices": {0: ["Texas", "California"]}, "assumptions": [], "reason": "Location needed.",
    })
    graph = build_graph(Settings(), StubPlanner(assessment), today=lambda: today)
    result = start(graph, "Engineer in the US", new_thread())
    interrupt = result.interrupts[0].value
    assert "specialty" in interrupt["questions"][0] and interrupt["questions"][1] == "Which state?"
    assert interrupt["choices"] == {1: ["Texas", "California"]}
    assert "question_choices" not in ClarityAssessment.model_json_schema()["properties"]


def test_new_specific_answer_can_resolve_second_attempt(today, engineer_assessment):
    initial = engineer_assessment.model_dump()
    initial["criteria"].update(country=None, location=None)
    initial.update(missing_essentials=["role", "location", "country"],
                   questions=["Which engineering specialty?", "What city or market?"])
    clarified = engineer_assessment.model_dump()
    clarified.update(clarification_required=False, missing_essentials=[], questions=[])
    clarified["criteria"]["role"] = "Electrical Engineer"
    graph = build_graph(
        Settings(), StubPlanner(initial, engineer_assessment, clarified), today=lambda: today
    )
    thread = new_thread()
    assert len(start(graph, "Engineer", thread).interrupts[0].value["questions"]) == 2
    result = resume(graph, thread, "Not sure", "Texas")
    assert result.interrupts[0].value["questions"] == ["Which engineering specialty?"]
    result = resume(graph, thread, "Electrical engineer")
    assert result.value["search_plan"].canonical_title == "Electrical Engineer"
    assert result.value["clarification_attempt_count"] == 2


def test_invalid_assessment_returns_a_safe_failure(today):
    graph = build_graph(
        Settings(), StubPlanner({"clarification_required": False}), today=lambda: today
    )
    result = start(graph, "Engineer, Texas", new_thread())
    assert not result.interrupts
    assert result.value["execution_status"] == "failed"
    assert result.value["errors"] == ["Invalid clarity assessment."]


def test_valid_plan_that_broadens_geography_is_rejected(today, clear_assessment):
    graph = build_graph(
        Settings(), StubPlanner(clear_assessment, plan_updates={"location": "India"}),
        today=lambda: today,
    )
    result = start(graph, "Data Analyst, Bangalore", new_thread())
    assert result.value["execution_status"] == "failed"
    assert result.value["search_plan"] is None
    assert "changed the approved search scope" in result.value["errors"][0]


def test_blank_request_stops_before_calling_model(today):
    graph = build_graph(Settings(), StubPlanner(), today=lambda: today)
    result = start(graph, "   ", new_thread())
    assert result.value["execution_status"] == "failed"
    assert result.value["errors"] == ["Enter a hiring request to start."]
