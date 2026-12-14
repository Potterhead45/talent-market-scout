import json
from typing import Protocol

import groq
from langchain_core.exceptions import OutputParserException
from langchain_groq import ChatGroq
from langsmith import tracing_context
from pydantic import ValidationError

from app.schemas.report import ClaimChoice

_INSTRUCTIONS = """Select the most helpful supported narrative for an employer's recruiting brief.
Return a JSON object with two keys: highlight and focus. Use exactly one value from
available_highlights, and choose focus from compensation, skills, or scope.
Highlight a single usable salary as an individual observation, never as a market band.
Choose the strategy focus based on the most important evidence gap. Do not output prose,
numbers, new claims, or evidence identifiers. The application renders approved wording.
For example: {"highlight":"salary_observation","focus":"compensation"}."""


class SynthesisFailure(Exception):
    def __init__(self, *, retryable: bool):
        super().__init__("Report synthesis unavailable.")
        self.retryable = retryable


class ReportSynthesizer(Protocol):
    def choose(self, context: dict, *, repair: bool) -> ClaimChoice: ...


class GroqReportSynthesizer:
    def __init__(self, model: ChatGroq):
        bounded = model.model_copy(update={"max_tokens": 1024})
        self.normal = bounded.with_structured_output(ClaimChoice, method="json_mode")
        self.repair = bounded.with_structured_output(ClaimChoice, method="json_schema")

    def choose(self, context: dict, *, repair: bool) -> ClaimChoice:
        prompt = _INSTRUCTIONS + (
            "\nThe prior output failed validation. Return only allowed highlight and focus values." if repair else ""
        )
        try:
            with tracing_context(enabled=False):
                output = (self.repair if repair else self.normal).invoke(
                    [("system", prompt), ("human", json.dumps(context, ensure_ascii=True))]
                )
            return ClaimChoice.model_validate(output)
        except (ValidationError, OutputParserException, groq.BadRequestError):
            raise SynthesisFailure(retryable=True) from None
        except groq.APIError:
            raise SynthesisFailure(retryable=False) from None
