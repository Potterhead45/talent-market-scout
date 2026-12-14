from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import parse_qsl

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StringConstraints, field_serializer, field_validator, model_validator

from app.schemas.hiring_request import CountryCode, Text


class JobPosting(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    provider: Text
    source_id: Text
    title: Text
    normalized_title: Text | None = None
    url: HttpUrl
    source: Text | None = None
    employer: Text | None = None
    location: Text | None = None
    normalized_location: Text | None = None
    country: CountryCode | None = None
    salary_text: Text | None = None
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")] | None = None
    salary_min: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    salary_max: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    salary_period: Literal["hour", "day", "week", "month", "year"] | None = None
    salary_kind: Literal["advertised", "estimated", "unknown"] | None = None
    snippet: Text | None = None
    employment_type: Text | None = None
    posted_at: datetime | None = None
    updated_at: datetime | None = None
    retrieved_at: datetime | None = None

    @model_validator(mode="after")
    def ordered_salary(self) -> "JobPosting":
        if self.salary_min is not None and self.salary_max is not None and self.salary_min > self.salary_max:
            raise ValueError("Salary minimum must be at or below the maximum.")
        return self

    @field_validator("url")
    @classmethod
    def safe_url(cls, value: HttpUrl) -> HttpUrl:
        if value.username is not None or value.password is not None:
            raise ValueError("A listing URL cannot contain credentials.")
        if any(name.casefold().replace("-", "_") in {
            "api_key", "apikey", "access_token", "auth_token", "authorization", "password",
        } for name, _ in parse_qsl(value.query or "")):
            raise ValueError("A listing URL cannot contain credential parameters.")
        return value

    @field_serializer("url")
    def serialize_url(self, value: HttpUrl) -> str:
        return str(value)
