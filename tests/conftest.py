from datetime import date

import pytest

from app.schemas.hiring_request import ClarityAssessment


@pytest.fixture
def today():
    return date(2026, 12, 14)


@pytest.fixture
def clear_assessment():
    return ClarityAssessment.model_validate({
        "clarification_required": False,
        "criteria": {"role": "Data Analyst", "location": "Bangalore", "country": "IN"},
        "missing_essentials": [], "questions": [], "assumptions": ["Bangalore indicates India."],
        "reason": "The request identifies a title and city.",
    })


@pytest.fixture
def engineer_assessment():
    return ClarityAssessment.model_validate({
        "clarification_required": True,
        "criteria": {"location": "Texas", "country": "US"},
        "missing_essentials": ["role"], "questions": ["Which engineering specialty?"],
        "assumptions": ["Texas indicates the United States."],
        "reason": "Engineer spans several job families.",
    })
