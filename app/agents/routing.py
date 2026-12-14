from typing import Literal

from app.agents.state import ScoutState


def after_intake(state: ScoutState) -> Literal["assess", "end"]:
    return "end" if state["execution_status"] == "failed" else "assess"


def after_assessment(state: ScoutState) -> Literal["clarify", "plan", "end"]:
    status = state["execution_status"]
    if status == "awaiting_clarification":
        return "clarify"
    if status == "ready_to_plan":
        return "plan"
    return "end"
