from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from pydantic.json_schema import SkipJsonSchema

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
CountryCode = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]
CurrencyCode = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
WorkArrangement = Literal["onsite", "hybrid", "remote"]
EmploymentType = Literal["full-time", "part-time", "contract", "temporary", "internship"]
EssentialField = Literal["role", "location", "country"]


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class HiringCriteria(InputModel):
    role: Text | None = None
    location: Text | None = None
    country: CountryCode | None = None
    seniority: Text | None = None
    work_arrangement: WorkArrangement | None = None
    employment_type: EmploymentType | None = None
    preferred_currency: CurrencyCode | None = None
    start_date: date | None = None
    end_date: date | None = None

    @model_validator(mode="after")
    def valid_dates(self) -> "HiringCriteria":
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValueError("Requested dates are reversed.")
        return self


class ClarityAssessment(InputModel):
    clarification_required: bool
    criteria: HiringCriteria
    missing_essentials: list[EssentialField] = Field(max_length=3)
    questions: list[Text] = Field(max_length=3)
    assumptions: list[Text]
    reason: Text
    # Local planners can supply UI choices without changing Groq's structured-output contract.
    question_choices: SkipJsonSchema[dict[int, list[Text]] | None] = Field(
        default=None, exclude_if=lambda value: value is None,
    )

    @model_validator(mode="after")
    def consistent_routing(self) -> "ClarityAssessment":
        if self.question_choices and any(
            not 0 <= index < len(self.questions) or not 1 <= len(choices) <= 6
            for index, choices in self.question_choices.items()
        ):
            raise ValueError("Choices must belong to a question and contain up to six options.")
        missing = set(self.missing_essentials)
        essentials = {"role", "location", "country"}
        if any(getattr(self.criteria, field) is None for field in essentials - missing):
            raise ValueError("Unresolved essential criteria must be listed.")
        if self.clarification_required != bool(missing) or bool(self.questions) != bool(missing):
            raise ValueError("Provide one to three questions when essential criteria are unresolved.")
        if len(missing) != len(self.missing_essentials):
            raise ValueError("Missing essentials must be unique.")
        return self


class ClarificationTurn(InputModel):
    questions: list[Text] = Field(min_length=1, max_length=3)
    answers: list[str]
