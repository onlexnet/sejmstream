"""HTTP interface to registry-backed city extraction (design D3).

Handlers never log document text, model payloads or tracebacks: wrapped errors can carry
document fragments, so only error codes and exception type names are recorded.
"""

import json
import logging
import os
import threading
import time
from pathlib import Path

import azure.functions as func
from azure.identity import ManagedIdentityCredential

from city_extractor.config import Limits, ModelConfig
from city_extractor.errors import (
    BoundError, ConfigurationError, ModelError, ModelRefusalError, RegistryError,
)
from city_extractor.extract import extract, validate_text
from city_extractor.model import ModelSession, azure_cli_credential
from city_extractor.registry import Registry

ROOT = Path(__file__).resolve().parent
DEFAULT_REGISTRY = "registry/teryt.sqlite"
JSON = "application/json"

logger = logging.getLogger("cityextractor")
app = func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)

_local = threading.local()


class RequestError(Exception):
    """A client error detected before any extraction work starts."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code


def registry_path() -> Path:
    path = Path(os.environ.get("CITY_REGISTRY_PATH") or DEFAULT_REGISTRY)
    return path if path.is_absolute() else ROOT / path


def thread_registry() -> Registry:
    """Return this thread's Registry, opening it on first use.

    A Registry is confined to the thread that opened it (design D3), so each handler thread
    keeps its own. The cache is filled only after a successful open: a failure is retried on
    the thread's next request.
    """
    path = registry_path()
    cached = getattr(_local, "registry", None)
    if cached is not None and cached[0] == path:
        return cached[1]
    registry = Registry(path)
    if cached is not None:
        cached[1].close()
    _local.registry = (path, registry)
    return registry


def model_credential(limits: Limits):
    mode = os.environ.get("CITY_MODEL_CREDENTIAL", "managed_identity")
    if mode == "managed_identity":
        return ManagedIdentityCredential()
    if mode == "azure_cli":
        return azure_cli_credential(limits)
    raise ConfigurationError("Set CITY_MODEL_CREDENTIAL to managed_identity or azure_cli.")


def error_response(status: int, code: str, message: str) -> func.HttpResponse:
    return func.HttpResponse(json.dumps({"error": code, "message": message}),
                             status_code=status, mimetype=JSON)


def classify(error: Exception) -> tuple[int, str, str]:
    """Map an exception to (status, code, message) as in design D3."""
    if isinstance(error, RequestError):
        return error.status, error.code, str(error)
    if isinstance(error, ModelRefusalError):
        return 422, "model_refused", "The model provider refused the request."
    if isinstance(error, ModelError):
        return 502, "model_error", "Model inference failed or returned invalid output."
    if isinstance(error, BoundError):
        return 422, "bound_exceeded", str(error)
    return 500, "internal_error", "Internal error."


def parse_text(req: func.HttpRequest, limits: Limits) -> str:
    try:
        body = json.loads(req.get_body().decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise RequestError(400, "invalid_request", "Send a JSON object with a string 'text' field.")
    if not isinstance(body, dict) or not isinstance(body.get("text"), str):
        raise RequestError(400, "invalid_request", "Send a JSON object with a string 'text' field.")
    text = body["text"]
    try:
        validate_text(text, limits)
    except ConfigurationError:
        raise RequestError(400, "invalid_request", "Supply non-empty document text.")
    except BoundError:
        raise RequestError(413, "input_too_large",
                           f"Document exceeds {limits.input_characters} characters; it was not truncated.")
    return text


def usage_totals(calls: list[dict]) -> dict[str, int]:
    totals: dict[str, int] = {}
    for call in calls:
        for key, value in (call.get("usage") or {}).items():
            if isinstance(value, int):
                totals[key] = totals.get(key, 0) + value
    return totals


def handle_extract(req: func.HttpRequest) -> func.HttpResponse:
    started = time.monotonic()
    limits = Limits()
    record = {"event": "extract", "request_bytes": len(req.get_body() or b"")}
    session = None
    try:
        text = parse_text(req, limits)
        record["characters"] = len(text)
        config = ModelConfig.from_env()
        registry = thread_registry()
        session = ModelSession(config, limits, credential_factory=model_credential)
        with session as model:
            result = extract(text, registry, model, limits)
        response = func.HttpResponse(result.model_dump_json(), status_code=200, mimetype=JSON)
        record.update(status=200, places=len(result.places), unresolved=len(result.unresolved))
    except Exception as error:  # every failure becomes an explicit, non-200 JSON error
        status, code, message = classify(error)
        response = error_response(status, code, message)
        record.update(status=status, error=code, exception=type(error).__name__)
    if session is not None:
        record.update(model_calls=len(session.calls), usage=usage_totals(session.calls))
    record["latency_ms"] = round((time.monotonic() - started) * 1000)
    log = logger.warning if record["status"] >= 400 else logger.info
    log(json.dumps(record, sort_keys=True))
    return response


def handle_health(req: func.HttpRequest) -> func.HttpResponse:
    try:
        registry = thread_registry()
        localities = registry.connection.execute("SELECT COUNT(*) FROM localities").fetchone()[0]
    except Exception as error:
        logger.warning(json.dumps({"event": "health", "status": 503, "error": "registry_unavailable",
                                   "exception": type(error).__name__}, sort_keys=True))
        return error_response(503, "registry_unavailable", "The registry snapshot cannot be opened.")
    body = {"registry_as_of": registry.metadata["registry_as_of"],
            "snapshot_id": registry.metadata["snapshot_id"], "localities": localities}
    return func.HttpResponse(json.dumps(body), status_code=200, mimetype=JSON)


@app.route(route="extract", methods=["POST"])
def extract_cities(req: func.HttpRequest) -> func.HttpResponse:
    return handle_extract(req)


@app.route(route="health", methods=["GET"])
def health(req: func.HttpRequest) -> func.HttpResponse:
    return handle_health(req)
