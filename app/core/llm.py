import json
from collections.abc import Mapping
from typing import TypeVar

import groq
from langchain_core.exceptions import OutputParserException
from langchain_core.messages import AIMessage, BaseMessage
from langchain_groq import ChatGroq
from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.core.exceptions import ModelError
from app.prompts.clarification import ASSESS_REQUEST
from app.prompts.search_planning import PLAN_SEARCH
from app.schemas.hiring_request import ClarityAssessment
from app.schemas.search_plan import SearchPlan, SearchVariants
from app.tools.jobs import build_job_search_tool

Output = TypeVar("Output", bound=BaseModel)


def build_chat_model(settings: Settings) -> ChatGroq:
    return ChatGroq(
        model=settings.groq_model,
        api_key=settings.require_groq_key(),
        temperature=0,
        timeout=20.0,
        max_retries=0,
    )


class GroqPlanner:
    def __init__(self, model: ChatGroq):
        self._assessment = model.with_structured_output(ClarityAssessment, method="json_schema")
        self._variants = model.with_structured_output(SearchVariants, method="json_mode")

    def assess(self, context: Mapping[str, object]) -> ClarityAssessment:
        return self._invoke(self._assessment, ClarityAssessment, ASSESS_REQUEST, context)

    def plan(self, context: Mapping[str, object]) -> SearchPlan:
        variants_available = True
        try:
            variants = self._invoke(self._variants, SearchVariants, PLAN_SEARCH, context)
            titles = variants.title_variants
        except ModelError:
            # Synonyms can improve recall, but the approved title is sufficient to start.
            variants_available = False
            titles = []
        try:
            return SearchPlan.model_validate({
                **context, "title_variants": titles, "variants_available": variants_available, "assumptions": [],
            })
        except ValidationError:
            raise ModelError("Groq returned invalid search variants or approved search scope.") from None

    @staticmethod
    def _invoke(runnable, schema: type[Output], prompt: str, context: Mapping[str, object]) -> Output:
        try:
            result = runnable.invoke([("system", prompt), ("human", json.dumps(dict(context)))])
            return schema.model_validate(result)
        except (ValidationError, OutputParserException):
            raise ModelError("Groq returned invalid structured output.") from None
        except (groq.AuthenticationError, groq.PermissionDeniedError):
            raise ModelError("Groq rejected the credentials or access to the configured model.") from None
        except groq.RateLimitError:
            raise ModelError("Groq's request limit was reached. Retry after the limit resets.") from None
        except groq.APIConnectionError:
            raise ModelError("Groq could not be reached within the request timeout.") from None
        except groq.BadRequestError:
            raise ModelError(f"Groq rejected the {schema.__name__} request (HTTP 400).") from None
        except (groq.APIError, ValueError):
            raise ModelError("Groq rejected the request. Check the model and its capabilities.") from None


class GroqToolSelector:
    def __init__(self, model: ChatGroq):
        self._bound = model.bind_tools([build_job_search_tool()])

    def invoke(self, messages: list[BaseMessage]) -> AIMessage:
        try:
            result = self._bound.invoke(messages)
        except (groq.APIError, ValueError, OutputParserException):
            raise ModelError("Groq could not select search tools.") from None
        if not isinstance(result, AIMessage):
            raise ModelError("Groq returned an invalid tool response.")
        return result
