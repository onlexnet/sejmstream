import time
from collections.abc import Callable
from datetime import datetime, timezone

from acceptance.fixtures import Suite, preflight
from acceptance.scoring import report_metadata, score
from city_extractor.config import Limits, ModelConfig
from city_extractor.errors import ConfigurationError, ExtractionError
from city_extractor.extract import extract
from city_extractor.model import ModelSession, RequestPacer
from city_extractor.registry import Registry


def run_suite(
    suite: Suite, registry: Registry, config: ModelConfig,
    limits: Limits = Limits(), case_ids: list[str] | None = None,
    session_factory: Callable | None = None,
    on_progress: Callable[[dict], None] | None = None,
    request_interval_seconds: float = 0,
) -> dict:
    preflight(suite, registry, limits)
    pacer = RequestPacer(request_interval_seconds)
    if case_ids is not None and (
        not case_ids or set(case_ids) - {case.id for case in suite.cases}
    ):
        raise ConfigurationError("Select at least one known acceptance case.")
    cases = [case for case in suite.cases if case_ids is None or case.id in case_ids]
    factory = ModelSession if session_factory is None else session_factory
    report = report_metadata(suite, config, limits) | {
        "live": True, "cases": [], "passed": False,
        "selected_case_ids": [case.id for case in cases],
        "maximum_model_requests": len(cases) * limits.model_calls,
    }
    report["generation_settings"]["request_interval_seconds"] = request_interval_seconds
    if on_progress:
        on_progress(report)
    for case in cases:
        started = time.monotonic()
        session = factory(config, limits)
        session.before_request = pacer.wait
        try:
            with session as model:
                result = extract(case.text, registry, model, limits)
            outcome = score(case, result, registry)
        except ExtractionError as error:
            outcome = score(case, None, registry, error)
        outcome["calls"] = session.calls
        outcome["latency_seconds"] = round(time.monotonic() - started, 3)
        report["cases"].append(outcome)
        if on_progress:
            on_progress(report)
    report["passed"] = all(case["passed"] for case in report["cases"])
    report["completed_at"] = datetime.now(timezone.utc).isoformat()
    if on_progress:
        on_progress(report)
    return report
