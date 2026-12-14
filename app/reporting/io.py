import json
from pathlib import Path

from app.analysis.dataset import MAX_DATASET_BYTES
from app.core.exceptions import ConfigurationError
from app.reporting.validation import validate_salary_arithmetic
from app.schemas.analysis import MarketAnalysisResult


def load_analysis(path: Path) -> MarketAnalysisResult:
    def unique_keys(pairs: list[tuple[str, object]]) -> dict:
        values = dict(pairs)
        if len(values) != len(pairs):
            raise ValueError("Duplicate JSON keys.")
        return values

    try:
        with path.open("rb") as stream:
            data = stream.read(MAX_DATASET_BYTES + 1)
        if len(data) > MAX_DATASET_BYTES:
            raise ConfigurationError("The analysis export exceeds the local report size limit.")
        parsed = json.loads(data, object_pairs_hook=unique_keys)
        if isinstance(parsed, dict):
            references = parsed.setdefault("evidence_references", {})
            ids = parsed.get("relevant_evidence_ids")
            if isinstance(references, dict) and isinstance(ids, list) and all(isinstance(key, str) for key in ids):
                for key in ids:
                    references.setdefault(key, {
                        "provider": None, "source_id": None, "source_url": None, "retrieved_at": None, "text_source": "missing",
                    })
        result = MarketAnalysisResult.model_validate(parsed)
        validate_salary_arithmetic(result)
        return result
    except OSError:
        raise ConfigurationError("Unable to read the selected analysis export.") from None
    except (ValueError, RecursionError):
        raise ConfigurationError("The analysis export has invalid metrics, evidence, or salary observations.") from None
