import hashlib
import json
import time
import math
from collections.abc import Callable
from pathlib import Path

from azure.core.credentials import TokenCredential
from azure.core.exceptions import AzureError
from azure.identity import AzureCliCredential, get_bearer_token_provider
from openai import BadRequestError, OpenAI, OpenAIError
from pydantic import ValidationError

from city_extractor.config import Limits, ModelConfig
from city_extractor.contracts import Contract
from city_extractor.errors import BoundError, ConfigurationError, ModelError, ModelRefusalError

DEFINITIONS = Path(__file__).parent


class RequestPacer:
    def __init__(self, interval_seconds: float):
        if not math.isfinite(interval_seconds) or not 0 <= interval_seconds <= 3600:
            raise ConfigurationError("Request interval must be finite and between 0 and 3600 seconds.")
        self.interval_seconds = interval_seconds
        self.last_started = None

    def wait(self) -> None:
        now = time.monotonic()
        if self.last_started is not None:
            remaining = self.interval_seconds - (now - self.last_started)
            if remaining > 0:
                time.sleep(remaining)
                now = time.monotonic()
        self.last_started = now


def definition_hashes() -> dict[str, str]:
    return {
        name: hashlib.sha256((DEFINITIONS / name).read_bytes()).hexdigest()
        for name in ("mentions.txt", "resolve.txt", "contracts.py", "config.py",
                     "extract.py", "registry.py", "model.py")
    }


CredentialFactory = Callable[[Limits], TokenCredential]


def azure_cli_credential(limits: Limits) -> TokenCredential:
    """Default identity for local CLI and acceptance runs: the signed-in Azure CLI user."""
    return AzureCliCredential(process_timeout=limits.timeout_seconds)


class ModelSession:
    def __init__(
        self,
        config: ModelConfig,
        limits: Limits = Limits(),
        credential_factory: CredentialFactory = azure_cli_credential,
    ):
        self.config = config
        self.limits = limits
        self.credential_factory = credential_factory
        self.calls: list[dict] = []
        self.client = None
        self.credential = None
        self.before_request: Callable[[], None] | None = None

    def __enter__(self) -> "ModelSession":
        self.credential = self.credential_factory(self.limits)
        try:
            provider = get_bearer_token_provider(
                self.credential, "https://cognitiveservices.azure.com/.default"
            )
            provider()
            self.client = OpenAI(
                base_url=self.config.endpoint, api_key=provider,
                timeout=self.limits.timeout_seconds, max_retries=0,
            )
        except (AzureError, OpenAIError) as error:
            self.credential.close()
            raise ModelError(f"Model authentication/setup failed ({type(error).__name__}).") from error
        return self

    def __exit__(self, *args) -> None:
        if self.client is not None:
            self.client.close()
        if self.credential is not None:
            self.credential.close()

    def generate[T: Contract](self, schema: type[T], stage: str, payload: dict) -> T:
        if len(self.calls) >= self.limits.model_calls:
            raise BoundError("Model-call budget exhausted.")
        if self.client is None:
            raise ModelError("Model session has not been opened.")
        if stage not in ("mentions", "resolve"):
            raise ModelError("Unknown inference stage.")
        if self.before_request is not None:
            self.before_request()
        instructions = (DEFINITIONS / f"{stage}.txt").read_text(encoding="utf-8")
        trace = {"stage": stage, "status": "started"}
        self.calls.append(trace)
        started = time.monotonic()
        try:
            response = self.client.responses.parse(
                model=self.config.deployment, instructions=instructions,
                input=json.dumps(payload, ensure_ascii=False),
                text_format=schema, max_output_tokens=self.limits.output_tokens,
                store=False,
            )
            trace.update({
                "status": response.status, "model": response.model,
                "usage": response.usage.model_dump() if response.usage is not None else None,
            })
            if any(
                content.type == "refusal"
                for item in getattr(response, "output", [])
                if item.type == "message"
                for content in item.content
            ):
                trace["status"] = "refused"
                raise ModelRefusalError("Model explicitly refused the response.")
            if response.status != "completed" or response.output_parsed is None:
                raise ModelError("Model response was refused, incomplete, or lacked structured output.")
            return schema.model_validate(response.output_parsed.model_dump())
        except (OpenAIError, AzureError, ValidationError) as error:
            trace["status"] = "error"
            trace["error"] = type(error).__name__
            if (isinstance(error, BadRequestError) and isinstance(error.body, dict)
                    and error.body.get("code") == "content_filter"):
                trace["status"] = "refused"
                raise ModelRefusalError("Provider content filter refused the request.") from error
            raise ModelError(f"Inference failed ({type(error).__name__}).") from error
        finally:
            trace["latency_seconds"] = round(time.monotonic() - started, 3)
