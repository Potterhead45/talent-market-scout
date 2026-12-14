from typing import Literal, Protocol

import groq
from langchain_core.exceptions import OutputParserException
from langchain_groq import ChatGroq
from langsmith import tracing_context
from pydantic import ValidationError

from app.analysis.evidence import ModelEvidence, payload
from app.prompts.analysis import EXTRACT_EVIDENCE
from app.schemas.analysis import AnalysisBatchResult


class BatchModelError(Exception):
    def __init__(self, reason: Literal["malformed", "rate_limit", "unavailable", "request_failed"], *, attempted=True):
        super().__init__(reason)
        self.reason = reason
        self.attempted = attempted


class BatchExtractor(Protocol):
    def extract(self, records: list[ModelEvidence], *, retry: bool) -> AnalysisBatchResult: ...


class GroqBatchExtractor:
    def __init__(self, model: ChatGroq | None):
        bounded = model.model_copy(update={"max_tokens": 8192}) if model is not None else None
        self._schema = bounded.with_structured_output(AnalysisBatchResult, method="json_schema") if bounded else None
        self._json = bounded.with_structured_output(AnalysisBatchResult, method="json_mode") if bounded else None

    def extract(self, records: list[ModelEvidence], *, retry: bool) -> AnalysisBatchResult:
        if self._schema is None:
            raise BatchModelError("unavailable", attempted=False)
        try:
            prompt = EXTRACT_EVIDENCE
            if retry:
                prompt += "\nReturn a plain JSON object. Check each literal substring and every identifier before returning."
            with tracing_context(enabled=False):
                result = (self._schema if retry else self._json).invoke(
                    [("system", prompt), ("human", payload(records))]
                )
            return AnalysisBatchResult.model_validate(result)
        except (ValidationError, OutputParserException, groq.BadRequestError):
            raise BatchModelError("malformed") from None
        except groq.RateLimitError:
            raise BatchModelError("rate_limit") from None
        except (groq.AuthenticationError, groq.PermissionDeniedError):
            raise BatchModelError("unavailable") from None
        except groq.APIError:
            raise BatchModelError("request_failed") from None
