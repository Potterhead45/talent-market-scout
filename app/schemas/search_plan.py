import re
from datetime import date

from pydantic import Field, model_validator

from app.schemas.hiring_request import CountryCode, CurrencyCode, EmploymentType, InputModel, Text, WorkArrangement


class SearchVariants(InputModel):
    title_variants: list[Text] = Field(max_length=5)


class SearchPlan(InputModel):
    canonical_title: Text
    title_variants: list[Text] = Field(max_length=5)
    variants_available: bool = Field(default=True, exclude_if=lambda value: value is True)
    country: CountryCode
    location: Text
    start_date: date
    end_date: date
    target_postings: int = Field(gt=0)
    seniority: Text | None = None
    work_arrangement: WorkArrangement | None = None
    employment_type: EmploymentType | None = Field(default=None, exclude_if=lambda value: value is None)
    preferred_currency: CurrencyCode | None = None
    assumptions: list[Text]

    @model_validator(mode="after")
    def valid_scope(self) -> "SearchPlan":
        if self.end_date < self.start_date:
            raise ValueError("Search end date must be on or after its start date.")
        canonical = " ".join(re.findall(r"\w+", self.canonical_title.casefold()))
        seen = {canonical}
        variants = []
        for title in self.title_variants:
            normalized = " ".join(re.findall(r"\w+", title.casefold()))
            if not normalized or normalized in seen:
                continue
            # Adding or dropping qualifiers from the original title can change its scope.
            if f" {canonical} " not in f" {normalized} " and f" {normalized} " not in f" {canonical} ":
                variants.append(title)
                seen.add(normalized)
        self.title_variants = variants
        return self

    def jooble_filter_support(self) -> dict[str, list[str]]:
        downstream = ["date_range"]
        for name in ("seniority", "work_arrangement", "employment_type", "preferred_currency"):
            if getattr(self, name) is not None:
                downstream.append(name)
        return {
            "api_query": ["keywords", "location"],
            "configured_endpoint": ["country"],
            "downstream": downstream,
        }
