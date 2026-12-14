import json
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from app.core.exceptions import ConfigurationError
from app.schemas.analysis import Count
from app.schemas.discovery import Provenance
from app.schemas.hiring_request import InputModel, Text
from app.schemas.job_posting import JobPosting
from app.schemas.search_plan import SearchPlan
from app.schemas.run_notes import DiscoveryCounts, SourceRunNotes

DEFAULT_WINDOW_ASSUMPTIONS = frozenset({
    "The search window defaults to 30 calendar days inclusive.",
    "The default search end date is today.",
})
MAX_DATASET_BYTES = 20_000_000


class SavedCoverage(InputModel):
    model_config = {"extra": "ignore", "hide_input_in_errors": True}

    raw_records: Count
    normalized_records: Count
    unique_records: Count
    relevant_records: Count
    rejected_records: Count
    uncertain_records: Count
    duplicates: Count

    @model_validator(mode="after")
    def counts_match(self) -> "SavedCoverage":
        if (self.raw_records < self.normalized_records or self.normalized_records != self.unique_records + self.duplicates
                or self.unique_records != self.relevant_records + self.uncertain_records + self.rejected_records):
            raise ValueError("The saved discovery counts are inconsistent.")
        return self


class SavedEvidence(InputModel):
    posting: JobPosting
    provenance: list[Provenance] = Field(min_length=1)
    eligibility: Literal["relevant", "uncertain"]
    uncertainty_reasons: list[Text]


class SavedDataset(InputModel):
    search_plan: SearchPlan
    coverage: SavedCoverage
    evidence: dict[Text, SavedEvidence]
    explicit_window: bool | None = None
    discovery_completion_reason: Text | None = None
    provider_error_count: Count | None = None
    source_run_notes: SourceRunNotes | None = None

    @model_validator(mode="after")
    def check_evidence(self) -> "SavedDataset":
        relevant = sum(record.eligibility == "relevant" for record in self.evidence.values())
        if relevant != self.coverage.relevant_records or len(self.evidence) - relevant != self.coverage.uncertain_records:
            raise ValueError("Saved eligibility counts do not match the discovery dataset.")
        identity = set()
        for record in self.evidence.values():
            post = record.posting
            key = (post.provider, post.source_id)
            if key in identity or post.country not in {None, self.search_plan.country}:
                raise ValueError("Duplicate or out-of-market evidence.")
            identity.add(key)
            if not any(
                origin["provider"] == post.provider and origin["source_id"] == post.source_id
                and origin["source_url"] == str(post.url) for origin in record.provenance
            ) or any(origin["country"] != self.search_plan.country for origin in record.provenance):
                raise ValueError("Saved evidence does not match its provenance.")
        return self

    def graph_input(self) -> dict:
        limits = []
        if self.discovery_completion_reason is None or self.provider_error_count is None:
            limits.append("The legacy dataset omits discovery completion or provider error metadata.")
        elif self.provider_error_count:
            limits.append("Discovery recorded provider errors.")
        explicit = self.explicit_window if self.explicit_window is not None else not DEFAULT_WINDOW_ASSUMPTIONS.issubset(
            self.search_plan.assumptions
        )
        totals = DiscoveryCounts.model_validate(self.coverage.model_dump())
        notes = self.source_run_notes or SourceRunNotes(
            completion_reason=self.discovery_completion_reason, provider_error_count=self.provider_error_count,
        )
        notes = notes.model_copy(update={"discovery_counts": totals})
        return {
            "search_plan": self.search_plan,
            "unique_postings": {
                key: {"posting": row.posting, "provenance": row.provenance} for key, row in self.evidence.items()
            },
            "relevant_postings": [key for key, row in self.evidence.items() if row.eligibility == "relevant"],
            "analysis_explicit_window": explicit,
            "analysis_source_limits": limits,
            "source_run_notes": notes,
        }


def load_dataset(path: Path) -> SavedDataset:
    def only_unique_keys(pairs: list[tuple[str, object]]) -> dict:
        values = dict(pairs)
        if len(values) != len(pairs):
            raise ValueError("The dataset contains duplicate keys.")
        return values

    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_DATASET_BYTES + 1)
        if len(raw) > MAX_DATASET_BYTES:
            raise ConfigurationError("The discovery dataset exceeds the local analysis size limit.")
        return SavedDataset.model_validate(json.loads(raw, object_pairs_hook=only_unique_keys))
    except OSError:
        raise ConfigurationError("Unable to read the selected discovery dataset.") from None
    except ValueError:
        raise ConfigurationError("The discovery dataset has invalid evidence, counts, or provenance.") from None
