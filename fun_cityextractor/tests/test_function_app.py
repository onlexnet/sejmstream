import json
import logging
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import azure.functions as func
from azure.identity import ManagedIdentityCredential

import function_app
from city_extractor.config import Limits
from city_extractor.contracts import Mention, Mentions, Selection, Selections
from city_extractor.errors import ConfigurationError, ModelError, ModelRefusalError
from test_city_registry import fixture_snapshot

SECRET = "Tajny dokument z Opole"
ENV = {
    "CITY_MODEL_ENDPOINT": "https://example.openai.azure.com/openai/v1/",
    "CITY_MODEL_DEPLOYMENT": "test-model",
}


def mention(value):
    return Mention(text=value, base_name=value, context="", administrative_only=False)


def opole_script():
    return [Mentions(mentions=[mention("Opole")]),
            Selections(selections=[Selection(mention_index=0, outcome="selected", simc="0965016")])]


class FakeSession:
    """Stands in for ModelSession: replays scripted results or errors, never calls Azure."""

    instances: list["FakeSession"] = []

    def __init__(self, script, *args, **kwargs):
        self.script = list(script)
        self.calls = []
        self.kwargs = kwargs
        FakeSession.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def generate(self, schema, stage, payload):
        self.calls.append({"stage": stage, "status": "completed",
                           "usage": {"input_tokens": 100, "output_tokens": 20, "total_tokens": 120}})
        outcome = self.script.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def post(body) -> func.HttpRequest:
    data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
    return func.HttpRequest(method="POST", url="/api/extract", body=data, headers={})


def get_health() -> func.HttpRequest:
    return func.HttpRequest(method="GET", url="/api/health", body=b"", headers={})


class FunctionAppTestCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.registry_file = Path(directory.name) / "registry.sqlite"
        self.metadata = fixture_snapshot(self.registry_file)
        environment = patch.dict(os.environ, {**ENV, "CITY_REGISTRY_PATH": str(self.registry_file)})
        environment.start()
        self.addCleanup(environment.stop)
        self.addCleanup(self.forget_thread_registry)
        FakeSession.instances = []

    @staticmethod
    def forget_thread_registry():
        cached = getattr(function_app._local, "registry", None)
        if cached is not None:
            cached[1].close()
            del function_app._local.registry

    def call(self, body, script=()):
        with patch.object(function_app, "ModelSession",
                          side_effect=lambda *a, **k: FakeSession(script, *a, **k)):
            response = function_app.handle_extract(post(body))
        return response.status_code, json.loads(response.get_body())

    def assert_error(self, status, code, outcome):
        self.assertEqual(outcome[0], status)
        self.assertEqual(outcome[1]["error"], code)
        self.assertEqual(set(outcome[1]), {"error", "message"})


class ExtractTests(FunctionAppTestCase):
    def test_document_naming_a_city_returns_the_cli_result(self):
        status, body = self.call({"text": "Interpelacja dotyczy miasta Opole."}, opole_script())
        self.assertEqual(status, 200)
        self.assertEqual(set(body), {"registry_as_of", "snapshot_id", "places", "unresolved"})
        self.assertEqual(body["snapshot_id"], self.metadata["snapshot_id"])
        self.assertEqual([p["simc"] for p in body["places"]], ["0965016"])
        self.assertEqual(body["places"][0]["mentions"], ["Opole"])
        self.assertIs(FakeSession.instances[0].kwargs["credential_factory"], function_app.model_credential)

    def test_document_naming_no_city_is_an_empty_success(self):
        status, body = self.call({"text": "Brak miejscowości."}, [Mentions(mentions=[])])
        self.assertEqual((status, body["places"], body["unresolved"]), (200, [], []))
        self.assertEqual(body["snapshot_id"], self.metadata["snapshot_id"])

    def test_ambiguous_name_stays_unresolved(self):
        status, body = self.call({"text": "Miejscowość Opole."}, [
            Mentions(mentions=[mention("Opole")]),
            Selections(selections=[Selection(mention_index=0, outcome="ambiguous", simc=None)])])
        self.assertEqual(status, 200)
        self.assertEqual(body["places"], [])
        self.assertEqual(body["unresolved"][0]["reason"], "ambiguous")
        self.assertIn("0965016", body["unresolved"][0]["candidate_simcs"])

    def test_malformed_bodies_are_invalid_requests_without_model_sessions(self):
        for body in (b"not json", b"\xff\xfe", [], {"document": "Opole"}, {"text": 7}, {"text": None}):
            with self.subTest(body=body):
                self.assert_error(400, "invalid_request", self.call(body))
        for text in ("", "   \n\t"):
            with self.subTest(text=text):
                self.assert_error(400, "invalid_request", self.call({"text": text}))
        self.assertEqual(FakeSession.instances, [])

    def test_oversized_document_is_rejected_before_any_model_session(self):
        outcome = self.call({"text": "a" * (Limits().input_characters + 1)})
        self.assert_error(413, "input_too_large", outcome)
        self.assertEqual(FakeSession.instances, [])

    def test_resolution_payload_over_its_limit_is_bound_exceeded(self):
        with patch.object(function_app, "Limits", return_value=Limits(candidate_characters=50)):
            outcome = self.call({"text": "Miasto Opole."}, opole_script())
        self.assert_error(422, "bound_exceeded", outcome)

    def test_provider_refusal_is_model_refused(self):
        self.assert_error(422, "model_refused",
                          self.call({"text": SECRET}, [ModelRefusalError("refused")]))

    def test_model_failure_and_invalid_output_are_model_errors(self):
        self.assert_error(502, "model_error",
                          self.call({"text": SECRET}, [ModelError("Inference failed (APITimeoutError).")]))
        # The model claims a mention that is not in the document.
        self.assert_error(502, "model_error",
                          self.call({"text": "Miasto Opole."}, [Mentions(mentions=[mention("Kraków")])]))

    def test_unexpected_failures_are_internal_errors_without_details(self):
        status, body = self.call({"text": SECRET}, [RuntimeError(SECRET)])
        self.assert_error(500, "internal_error", (status, body))
        self.assertNotIn("Opole", json.dumps(body))
        self.assertNotIn("Traceback", json.dumps(body))

    def test_missing_registry_and_configuration_are_internal_errors(self):
        with patch.dict(os.environ, {"CITY_REGISTRY_PATH": str(self.registry_file) + ".missing"}):
            self.assert_error(500, "internal_error", self.call({"text": SECRET}, opole_script()))
        with patch.dict(os.environ, {"CITY_MODEL_ENDPOINT": "http://not-azure"}):
            self.assert_error(500, "internal_error", self.call({"text": SECRET}, opole_script()))
        with patch.dict(os.environ, {"CITY_MODEL_CREDENTIAL": "key"}):
            with self.assertRaises(ConfigurationError):
                function_app.model_credential(Limits())

    def test_credential_defaults_to_managed_identity_and_allows_azure_cli_locally(self):
        os.environ.pop("CITY_MODEL_CREDENTIAL", None)
        credential = function_app.model_credential(Limits())
        self.addCleanup(credential.close)
        self.assertIsInstance(credential, ManagedIdentityCredential)
        with (patch.dict(os.environ, {"CITY_MODEL_CREDENTIAL": "azure_cli"}),
              patch.object(function_app, "azure_cli_credential") as cli):
            self.assertIs(function_app.model_credential(Limits()), cli.return_value)

    def test_concurrent_requests_use_one_registry_per_thread(self):
        seen = {}
        lock = threading.Lock()
        original = function_app.thread_registry

        def recording_registry():
            registry = original()
            with lock:
                seen.setdefault(threading.get_ident(), set()).add(id(registry))
            return registry

        start = threading.Barrier(4)

        def request(_):
            start.wait(timeout=10)
            try:
                return function_app.handle_extract(post({"text": "Miasto Opole."})).status_code
            finally:
                self.forget_thread_registry()

        with (patch.object(function_app, "thread_registry", side_effect=recording_registry),
              patch.object(function_app, "ModelSession",
                           side_effect=lambda *a, **k: FakeSession(opole_script(), *a, **k))):
            with ThreadPoolExecutor(max_workers=4) as pool:
                statuses = list(pool.map(request, range(4)))
        self.assertEqual(statuses, [200] * 4)
        self.assertEqual(len(seen), 4)
        self.assertEqual(len(set().union(*seen.values())), 4)

    def test_registry_is_reused_on_a_thread_and_failed_opens_are_retried(self):
        self.assertEqual(self.call({"text": "Miasto Opole."}, opole_script())[0], 200)
        first = function_app._local.registry[1]
        self.assertEqual(self.call({"text": "Miasto Opole."}, opole_script())[0], 200)
        self.assertIs(function_app._local.registry[1], first)

        self.forget_thread_registry()
        moved = self.registry_file.with_suffix(".hidden")
        self.registry_file.rename(moved)
        self.assert_error(500, "internal_error", self.call({"text": "Miasto Opole."}, opole_script()))
        self.assertFalse(hasattr(function_app._local, "registry"))
        moved.rename(self.registry_file)
        self.assertEqual(self.call({"text": "Miasto Opole."}, opole_script())[0], 200)


class HealthTests(FunctionAppTestCase):
    def test_healthy_registry_reports_snapshot_without_model_session(self):
        with patch.object(function_app, "ModelSession") as session:
            response = function_app.handle_health(get_health())
        body = json.loads(response.get_body())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["registry_as_of"], "2026-01-01")
        self.assertEqual(body["snapshot_id"], self.metadata["snapshot_id"])
        self.assertEqual(body["localities"], 10)
        session.assert_not_called()

    def test_missing_registry_is_unavailable(self):
        with (patch.dict(os.environ, {"CITY_REGISTRY_PATH": str(self.registry_file) + ".missing"}),
              patch.object(function_app, "ModelSession") as session):
            response = function_app.handle_health(get_health())
        self.assertEqual(response.status_code, 503)
        self.assertEqual(json.loads(response.get_body())["error"], "registry_unavailable")
        session.assert_not_called()


class LoggingTests(FunctionAppTestCase):
    def logged(self, body, script):
        with self.assertLogs("cityextractor", level="INFO") as captured:
            status, _ = self.call(body, script)
        self.assertEqual(len(captured.records), 1)
        record = captured.records[0]
        return status, record, json.loads(record.getMessage())

    def test_success_records_metadata_and_usage(self):
        status, record, fields = self.logged({"text": "Miasto Opole."}, opole_script())
        self.assertEqual(status, 200)
        self.assertEqual(record.levelno, logging.INFO)
        self.assertEqual(fields["status"], 200)
        self.assertEqual(fields["characters"], len("Miasto Opole."))
        self.assertEqual(fields["model_calls"], 2)
        self.assertEqual(fields["usage"], {"input_tokens": 200, "output_tokens": 40, "total_tokens": 240})
        self.assertIn("latency_ms", fields)

    def test_failed_requests_never_log_document_text(self):
        for script, code in (([ModelError("Inference failed (ValidationError).")], "model_error"),
                             ([RuntimeError(SECRET)], "internal_error"),
                             ([ModelRefusalError("refused")], "model_refused")):
            with self.subTest(code=code):
                cause = ValueError(f"input_value='{SECRET}'")
                script[0].__cause__ = cause
                status, record, fields = self.logged({"text": SECRET}, script)
                self.assertEqual(fields["error"], code)
                self.assertIsNone(record.exc_info)
                self.assertNotIn("Tajny", record.getMessage())
                self.assertNotIn("Opole", record.getMessage())


if __name__ == "__main__":
    unittest.main()
