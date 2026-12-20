import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from azure.core.exceptions import ClientAuthenticationError
from openai import APITimeoutError, BadRequestError

from city_extractor.config import Limits, ModelConfig
from city_extractor.contracts import Mentions
from city_extractor.errors import BoundError, ModelError, ModelRefusalError
from city_extractor.model import ModelSession, RequestPacer

CONFIG = ModelConfig("https://example.openai.azure.com/openai/v1/", "test-model")


class ModelTests(unittest.TestCase):
    def session(self, limits=Limits()):
        model = ModelSession(CONFIG, limits)
        model.client = Mock()
        return model

    def test_strict_request_is_bounded_and_success_is_parsed(self):
        model = self.session(Limits(model_calls=1))
        model.client.responses.parse.return_value = SimpleNamespace(
            status="completed", model="test-model-version", usage=None,
            output_parsed=Mentions(mentions=[]),
        )
        self.assertEqual(model.generate(Mentions, "mentions", {"document": "Text"}).mentions, [])
        args = model.client.responses.parse.call_args.kwargs
        self.assertEqual(args["text_format"], Mentions)
        self.assertFalse(args["store"])
        self.assertEqual(args["max_output_tokens"], 8000)
        self.assertNotIn("agent_reference", args)
        with self.assertRaises(BoundError):
            model.generate(Mentions, "mentions", {})
        self.assertEqual(model.client.responses.parse.call_count, 1)

    def test_refused_incomplete_and_timeout_are_explicit_failures(self):
        for status, parsed in (("completed", None), ("incomplete", Mentions(mentions=[]))):
            model = self.session()
            model.client.responses.parse.return_value = SimpleNamespace(
                status=status, model="test", usage=None, output_parsed=parsed
            )
            with self.subTest(status=status), self.assertRaises(ModelError):
                model.generate(Mentions, "mentions", {})
        model = self.session()
        model.client.responses.parse.side_effect = APITimeoutError(
            request=Mock(headers={})
        )
        with self.assertRaises(ModelError):
            model.generate(Mentions, "mentions", {})
        self.assertEqual(model.client.responses.parse.call_count, 1)

    def test_auth_failure_does_not_invoke_model_and_errors_do_not_echo_secrets(self):
        with (
            patch("city_extractor.model.AzureCliCredential") as credential,
            patch("city_extractor.model.get_bearer_token_provider") as provider,
            patch("city_extractor.model.OpenAI") as client,
        ):
            provider.return_value.side_effect = ClientAuthenticationError("secret document or token")
            with self.assertRaises(ModelError) as caught:
                with ModelSession(CONFIG):
                    self.fail("Authentication should fail.")
            self.assertNotIn("secret", str(caught.exception))
            credential.return_value.close.assert_called_once()
            client.assert_not_called()

    def test_only_explicit_provider_signals_are_typed_as_refusals(self):
        for body, expected in (
            ({"code": "content_filter", "message": "secret document"}, ModelRefusalError),
            ({"code": "invalid_request_error"}, ModelError),
            ({"message": "content_filter"}, ModelError),
        ):
            model = self.session()
            request = Mock(headers={})
            model.client.responses.parse.side_effect = BadRequestError(
                "secret document",
                response=Mock(request=request, status_code=400, headers={}, history=[], next_request=None),
                body=body,
            )
            with self.subTest(body=body), self.assertRaises(ModelError) as caught:
                model.generate(Mentions, "mentions", {})
            self.assertIs(type(caught.exception), expected)
            self.assertNotIn("secret", str(caught.exception))
            self.assertEqual(model.client.responses.parse.call_count, 1)

        model = self.session()
        model.client.responses.parse.return_value = SimpleNamespace(
            status="completed", model="test", usage=None, output_parsed=None,
            output=[SimpleNamespace(type="message", content=[
                SimpleNamespace(type="refusal", refusal="secret document")])],
        )
        with self.assertRaises(ModelRefusalError):
            model.generate(Mentions, "mentions", {})
        self.assertEqual(model.calls[0]["status"], "refused")

    def test_connection_disables_sdk_retries_and_sets_timeout(self):
        with (
            patch("city_extractor.model.AzureCliCredential"),
            patch("city_extractor.model.get_bearer_token_provider"),
            patch("city_extractor.model.OpenAI") as client,
        ):
            with ModelSession(CONFIG):
                pass
            self.assertEqual(client.call_args.kwargs["max_retries"], 0)
            self.assertEqual(client.call_args.kwargs["timeout"], 60)

    def test_default_credential_is_azure_cli_with_request_timeout(self):
        with (
            patch("city_extractor.model.AzureCliCredential") as credential,
            patch("city_extractor.model.get_bearer_token_provider") as provider,
            patch("city_extractor.model.OpenAI"),
        ):
            with ModelSession(CONFIG, Limits(timeout_seconds=45)):
                pass
            credential.assert_called_once_with(process_timeout=45)
            self.assertIs(provider.call_args.args[0], credential.return_value)
            credential.return_value.close.assert_called_once()

    def test_injected_credential_factory_is_used_and_closed(self):
        injected = Mock()
        factory = Mock(return_value=injected)
        limits = Limits(timeout_seconds=30)
        with (
            patch("city_extractor.model.AzureCliCredential") as cli_credential,
            patch("city_extractor.model.get_bearer_token_provider") as provider,
            patch("city_extractor.model.OpenAI"),
        ):
            with ModelSession(CONFIG, limits, credential_factory=factory):
                injected.close.assert_not_called()
            factory.assert_called_once_with(limits)
            self.assertIs(provider.call_args.args[0], injected)
            cli_credential.assert_not_called()
            injected.close.assert_called_once()

    def test_injected_credential_is_closed_when_authentication_fails(self):
        injected = Mock()
        with (
            patch("city_extractor.model.get_bearer_token_provider") as provider,
            patch("city_extractor.model.OpenAI") as client,
        ):
            provider.return_value.side_effect = ClientAuthenticationError("token")
            with self.assertRaises(ModelError):
                with ModelSession(CONFIG, credential_factory=lambda limits: injected):
                    self.fail("Authentication should fail.")
            injected.close.assert_called_once()
            client.assert_not_called()

    def test_pacing_spaces_requests_without_retrying_them(self):
        pacer = RequestPacer(5)
        with (
            patch("city_extractor.model.time.monotonic", side_effect=[100, 102, 105]),
            patch("city_extractor.model.time.sleep") as sleep,
        ):
            pacer.wait()
            pacer.wait()
        sleep.assert_called_once_with(3)
