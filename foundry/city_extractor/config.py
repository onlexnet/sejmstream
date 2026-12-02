import os
from dataclasses import dataclass
from urllib.parse import urlsplit

from city_extractor.errors import ConfigurationError


@dataclass(frozen=True)
class ModelConfig:
    endpoint: str
    deployment: str

    def __post_init__(self) -> None:
        url = urlsplit(self.endpoint)
        if (
            url.scheme != "https"
            or not url.hostname
            or not url.hostname.endswith((".openai.azure.com", ".services.ai.azure.com"))
            or url.username
            or url.password
            or url.port not in (None, 443)
            or url.query
            or url.fragment
            or url.path != "/openai/v1/"
        ):
            raise ConfigurationError(
                "Set CITY_MODEL_ENDPOINT to an Azure HTTPS /openai/v1/ inference endpoint."
            )
        if not self.deployment.strip() or self.deployment != self.deployment.strip():
            raise ConfigurationError("Set CITY_MODEL_DEPLOYMENT to an existing deployment name.")

    @classmethod
    def from_env(cls) -> "ModelConfig":
        return cls(
            endpoint=os.environ.get("CITY_MODEL_ENDPOINT", ""),
            deployment=os.environ.get("CITY_MODEL_DEPLOYMENT", ""),
        )


@dataclass(frozen=True)
class Limits:
    input_characters: int = 100_000
    candidate_characters: int = 100_000
    model_calls: int = 2
    timeout_seconds: int = 60
    output_tokens: int = 8_000

    def __post_init__(self) -> None:
        if any(type(value) is not int or value <= 0 for value in vars(self).values()):
            raise ConfigurationError("Every execution limit must be a positive integer.")
