import re
from collections.abc import Callable, Mapping
from datetime import date
from typing import Protocol

from langgraph.types import interrupt
from pydantic import ValidationError

from app.agents.state import ScoutState
from app.core.config import Settings
from app.core.exceptions import ModelError
from app.schemas.hiring_request import ClarificationTurn, ClarityAssessment
from app.schemas.search_plan import SearchPlan

VAGUE_ANSWERS = {
    "", "anything", "anything is fine", "any", "not sure", "i am not sure", "i don't know",
    "whatever", "whatever is best", "any location", "anywhere", "no preference", "doesn't matter",
}
GENERIC_ROLES = {
    "analyst", "consultant", "designer", "developer", "engineer", "manager", "specialist",
    "technician",
}


class Planner(Protocol):
    def assess(self, context: Mapping[str, object]) -> ClarityAssessment: ...
    def plan(self, context: Mapping[str, object]) -> SearchPlan: ...


def intake_request(state: ScoutState) -> dict:
    if not state.get("hiring_request", "").strip():
        return {"execution_status": "failed", "errors": ["Enter a hiring request to start."]}
    return {
        "execution_status": "assessing",
        "clarification_attempt_count": 0,
        "planning_llm_calls": 0,
        "clarification_questions": [],
        "clarification_answers": [],
        "search_retry_count": 0,
        "search_plan": None,
        "retrieved_postings": [],
        "analysis_results": None,
        "final_market_brief": None,
        "assumptions": [],
    }


def actionable(answer: str) -> bool:
    return re.sub(r"\s+", " ", answer.casefold().strip(" .,!?:;\t\n")) not in VAGUE_ANSWERS


def human_clarification(state: ScoutState) -> dict:
    questions = state["clarification_questions"]
    payload = {
        "questions": questions,
        "attempt": state["clarification_attempt_count"] + 1,
    }
    assessment = state.get("assessment")
    if assessment and assessment.question_choices:
        payload["choices"] = assessment.question_choices
    raw = interrupt(payload)
    if isinstance(raw, str):
        answers = [raw.strip()]
    elif isinstance(raw, list) and len(raw) == len(questions) and all(
        isinstance(answer, str) for answer in raw
    ):
        answers = [answer.strip() for answer in raw]
    else:
        answers = []
    return {
        "clarification_answers": answers,
        "clarification_history": [ClarificationTurn(questions=questions, answers=answers)],
        "clarification_attempt_count": state["clarification_attempt_count"] + 1,
        "execution_status": "assessing",
    }


class ScoutNodes:
    def __init__(self, planner: Planner, settings: Settings, today: Callable[[], date]):
        self._planner = planner
        self._settings = settings
        self._today = today

    def assess_request_clarity(self, state: ScoutState) -> dict:
        history = state.get("clarification_history", [])
        calls = state.get("planning_llm_calls", 0)
        try:
            if history and not any(actionable(answer) for answer in history[-1].answers):
                assessment = state["assessment"]
            else:
                calls += 1
                turns = [
                    {"questions": turn.questions,
                     "answers": [answer if actionable(answer) else "" for answer in turn.answers]}
                    for turn in history
                ]
                assessment = ClarityAssessment.model_validate(self._planner.assess({
                    "request": state["hiring_request"],
                    "clarifications": turns,
                    "reference_date": self._today().isoformat(),
                }))
                assessment = self._require_specific_role(assessment)
        except ValidationError:
            return {"execution_status": "failed", "planning_llm_calls": calls, "errors": ["Invalid clarity assessment."]}
        except ModelError as error:
            return {"execution_status": "failed", "planning_llm_calls": calls, "errors": [str(error)]}

        criteria = assessment.criteria
        updates = {
            "planning_llm_calls": calls,
            "assessment": assessment,
            "canonical_role": criteria.role,
            "location": criteria.location,
            "country": criteria.country,
            "seniority": criteria.seniority,
            "work_arrangement": criteria.work_arrangement,
            "employment_type": criteria.employment_type,
            "preferred_currency": criteria.preferred_currency,
            "clarification_questions": assessment.questions,
            "assumptions": assessment.assumptions,
            "execution_status": "ready_to_plan",
        }
        if assessment.clarification_required:
            updates["execution_status"] = "awaiting_clarification"
            if state["clarification_attempt_count"] >= self._settings.max_clarification_attempts:
                updates["execution_status"] = "insufficient_input"
                unresolved = ", ".join(assessment.missing_essentials)
                updates["warnings"] = [f"Start a new request with a specific {unresolved}."]
        return updates

    @staticmethod
    def _require_specific_role(assessment: ClarityAssessment) -> ClarityAssessment:
        role = assessment.criteria.role
        if role is None or role.casefold() not in GENERIC_ROLES or "role" in assessment.missing_essentials:
            return assessment
        details = assessment.model_dump()
        details["criteria"]["role"] = None
        details["clarification_required"] = True
        details["missing_essentials"].append("role")
        question = f"What specialty or function should the {role} search focus on?"
        details["questions"] = [question, *assessment.questions[:2]]
        if assessment.question_choices:
            details["question_choices"] = {
                index + 1: choices for index, choices in assessment.question_choices.items() if index < 2
            }
        details["reason"] = "The role needs a specialty or function to support a relevant search."
        return ClarityAssessment.model_validate(details)

    def generate_search_plan(self, state: ScoutState) -> dict:
        criteria = state["assessment"].criteria
        end_date = criteria.end_date or self._today()
        start_date = criteria.start_date or date.fromordinal(max(1, end_date.toordinal() - 29))
        if start_date > end_date:
            return {"execution_status": "failed", "errors": ["The requested search dates are invalid."]}
        scope = {
            "canonical_title": criteria.role,
            "location": criteria.location,
            "country": criteria.country,
            "seniority": criteria.seniority,
            "work_arrangement": criteria.work_arrangement,
            "preferred_currency": criteria.preferred_currency,
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "target_postings": self._settings.target_postings,
        }
        if criteria.employment_type is not None:
            scope["employment_type"] = criteria.employment_type
        try:
            draft = SearchPlan.model_validate(self._planner.plan(scope))
        except ValidationError:
            return {"execution_status": "failed", "errors": ["Invalid search plan."]}
        except ModelError as error:
            return {"execution_status": "failed", "errors": [str(error)]}
        normalized = draft.model_dump(mode="json")
        if draft.employment_type != criteria.employment_type or any(
            normalized[name] != value for name, value in scope.items()
        ):
            return {
                "execution_status": "failed",
                "errors": ["The generated search plan changed the approved search scope."],
            }
        assumptions = list(state["assumptions"])
        if criteria.start_date is None:
            assumptions.append("The search window defaults to 30 calendar days inclusive.")
        if criteria.end_date is None:
            assumptions.append("The default search end date is today.")
        assumptions = list(dict.fromkeys(assumptions))
        updates = {
            "planning_llm_calls": state.get("planning_llm_calls", 0) + 1,
            "search_plan": draft.model_copy(update={"assumptions": assumptions}),
            "assumptions": assumptions,
            "execution_status": "plan_ready",
        }
        warnings = []
        if not draft.variants_available:
            warnings.append("Groq title variants were unavailable. Search can use the approved canonical title.")
        if draft.country not in {"IN", "US"}:
            warnings.append("Jooble discovery is configured for India and the United States.")
        elif draft.country != self._settings.jooble_country and (
            self._settings.jooble_region(draft.country)[1] is None
        ):
            warnings.append(
                f"The configured Jooble market is {self._settings.jooble_country}. "
                f"Retrieval in {draft.country} requires its own endpoint and key."
            )
        if warnings:
            updates["warnings"] = warnings
        return updates
