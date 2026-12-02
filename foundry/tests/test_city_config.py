import unittest
from unittest.mock import patch

from city_extractor.config import Limits, ModelConfig
from city_extractor.errors import ConfigurationError


class ConfigurationTests(unittest.TestCase):
    def test_requires_explicit_inference_configuration(self):
        with patch.dict("os.environ", {}, clear=True), self.assertRaises(ConfigurationError):
            ModelConfig.from_env()

    def test_rejects_non_inference_or_credential_bearing_urls(self):
        for endpoint in (
            "https://example.com/openai/v1/",
            "https://example.openai.azure.com/api/projects/test",
            "https://user:secret@example.openai.azure.com/openai/v1/",
            "http://example.openai.azure.com/openai/v1/",
            "https://example.openai.azure.com/openai/v1/?key=secret",
        ):
            with self.subTest(endpoint=endpoint), self.assertRaises(ConfigurationError):
                ModelConfig(endpoint, "test-model")

    def test_limits_and_deployment_are_validated(self):
        with self.assertRaises(ConfigurationError):
            Limits(model_calls=0)
        with self.assertRaises(ConfigurationError):
            ModelConfig("https://example.openai.azure.com/openai/v1/", "")
