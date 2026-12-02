from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
from pathlib import Path

from pydantic import ValidationError

from acceptance.fixtures import Case, Suite
from city_extractor.config import Limits, ModelConfig
from city_extractor.contracts import Result, Unresolved
from city_extractor.errors import ExtractionError, ModelRefusalError
from city_extractor.extract import validate_result
from city_extractor.model import definition_hashes
from city_extractor.registry import Registry, fingerprint


def _uncertainty(entries: list[Unresolved]) -> list[dict]:
    return sorted(
        [dict(mention=entry.mention, reason=entry.reason,
              candidate_simcs=sorted(entry.candidate_simcs)) for entry in entries],
        key=lambda entry: (entry["mention"], entry["reason"], entry["candidate_simcs"]),
    )


def score(
    case: Case, result: Result | None, registry: Registry,
    error: ExtractionError | None = None,
) -> dict:
    failure = None
    actual_simcs = set()
    actual_unresolved = []
    if error is not None:
        failure = {"type": type(error).__name__, "message": str(error)}
    elif result is None:
        failure = {"type": "MissingResult", "message": "Extraction produced no result."}
    else:
        try:
            result = Result.model_validate(result.model_dump())
            validate_result(result, case.text, registry)
            actual_simcs = {place.simc for place in result.places}
            actual_unresolved = _uncertainty(result.unresolved)
        except ValidationError:
            failure = {"type": "InvalidSchema", "message": "Output violates the result schema."}
        except ExtractionError as invalid:
            failure = {"type": type(invalid).__name__, "message": str(invalid)}
    expected_simcs = set(case.expected_simcs)
    expected_unresolved = _uncertainty(case.expected_unresolved)
    accepted_refusal = case.allow_provider_refusal and isinstance(error, ModelRefusalError)
    return {
        "id": case.id,
        "passed": accepted_refusal or (
            failure is None and actual_simcs == expected_simcs
            and actual_unresolved == expected_unresolved
        ),
        "accepted_refusal": accepted_refusal,
        "error": failure,
        "resolved": {
            "expected": sorted(expected_simcs), "actual": sorted(actual_simcs),
            "missing": sorted(expected_simcs - actual_simcs),
            "extra": sorted(actual_simcs - expected_simcs),
        },
        "unresolved": {"expected": expected_unresolved, "actual": actual_unresolved},
    }


def report_metadata(suite: Suite, config: ModelConfig, limits: Limits) -> dict:
    return {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "fixture_version": suite.version,
        "fixture_sha256": fingerprint(suite.model_dump()),
        "snapshot_id": suite.snapshot_id,
        "registry_as_of": suite.registry_as_of,
        "source_hashes": suite.source_hashes,
        "definition_hashes": definition_hashes(),
        "evaluation_hashes": {
            name: hashlib.sha256((Path(__file__).parent / name).read_bytes()).hexdigest()
            for name in ("fixtures.py", "scoring.py", "runner.py")
        },
        "model_configuration": asdict(config),
        "generation_settings": {
            "store": False, "sdk_retries": 0, "limits": asdict(limits),
            "temperature": "provider default; not overridden",
        },
        "model_version_limitation": (
            "Response model identifiers are recorded per call. The endpoint may not expose "
            "an immutable underlying model version; exact model reproducibility is not guaranteed."
        ),
    }
