import tempfile
import unittest
import io
import json
from pathlib import Path
from unittest.mock import Mock, patch

from acceptance.fixtures import load_suite, preflight
from acceptance.runner import run_suite
from acceptance.__main__ import main
from acceptance.scoring import report_metadata, score
from city_extractor.config import Limits, ModelConfig
from city_extractor.contracts import Mention, Mentions, Place, Result, Unresolved
from city_extractor.errors import ConfigurationError, ModelError, ModelRefusalError
from city_extractor.registry import Registry
from test_city_registry import FIXTURES, fixture_snapshot


class AcceptanceFixtureTests(unittest.TestCase):
    def test_reference_answers_and_snapshot_provenance_validate_offline(self):
        suite = load_suite(FIXTURES / "cases.json")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "registry.sqlite"
            fixture_snapshot(path)
            with Registry(path) as registry:
                preflight(suite, registry, Limits())
                self.assertEqual(
                    [case.id for case in suite.cases if case.allow_provider_refusal],
                    ["embedded-instructions"],
                )
                for case in suite.cases:
                    for entry in case.expected_unresolved:
                        if entry.reason == "ambiguous":
                            self.assertEqual(
                                set(entry.candidate_simcs),
                                {r.simc for r in registry.search(entry.mention)},
                            )
                altered = suite.model_copy(update={"snapshot_id": "another-snapshot"})
                with self.assertRaises(ConfigurationError):
                    preflight(altered, registry, Limits())


class AcceptanceRegistryTestCase(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        path = Path(self.directory.name) / "registry.sqlite"
        fixture_snapshot(path)
        self.registry = Registry(path)
        self.addCleanup(self.registry.close)
        self.suite = load_suite(FIXTURES / "cases.json")

    def result(self, ids, text="Opole"):
        return Result(
            snapshot_id=self.suite.snapshot_id, registry_as_of=self.suite.registry_as_of,
            places=[Place(**self.registry.get(simc).model_dump(), mentions=[text]) for simc in ids],
            unresolved=[],
        )


class ScoringTests(AcceptanceRegistryTestCase):
    def test_exact_sets_fail_missing_extra_and_unexpected_uncertainty(self):
        case = self.suite.cases[0]
        self.assertTrue(score(case, self.result(["0965016"]), self.registry)["passed"])
        self.assertFalse(score(case, self.result([]), self.registry)["passed"])
        actual = self.result(["0965016"])
        actual.unresolved = [Unresolved(mention="Opole", reason="not_found", candidate_simcs=[])]
        self.assertFalse(score(case, actual, self.registry)["passed"])
        case = next(c for c in self.suite.cases if c.id == "multiple-cities")
        actual = self.result(["0965016", "0957650"])
        actual.places[1].mentions = ["Łódź"]
        self.assertTrue(score(case, actual, self.registry)["passed"])
        actual.places = actual.places[:1]
        report = score(case, actual, self.registry)
        self.assertEqual(report["resolved"]["missing"], ["0957650"])
        case = case.model_copy(update={"expected_simcs": ["0965016"]})
        actual = self.result(["0965016", "0957650"])
        actual.places[1].mentions = ["Łódź"]
        self.assertEqual(score(case, actual, self.registry)["resolved"]["extra"], ["0957650"])

    def test_invalid_evidence_registry_fields_schema_and_execution_fail(self):
        case = self.suite.cases[0]
        for field, value in (("name", "Invented"), ("mentions", ["Absent"])):
            actual = self.result(["0965016"])
            setattr(actual.places[0], field, value)
            self.assertFalse(score(case, actual, self.registry)["passed"])
        actual = self.result(["0965016"])
        actual.places.append(actual.places[0])
        self.assertEqual(score(case, actual, self.registry)["error"]["type"], "InvalidSchema")
        report = score(case, None, self.registry, ModelError("Inference failed."))
        self.assertFalse(report["passed"])
        self.assertEqual(report["error"]["type"], "ModelError")

    def test_uncertainty_candidate_order_is_ignored(self):
        case = next(c for c in self.suite.cases if c.id == "ambiguous")
        actual = self.result([])
        actual.unresolved = [
            case.expected_unresolved[0].model_copy(update={
                "candidate_simcs": list(reversed(case.expected_unresolved[0].candidate_simcs))})
        ]
        self.assertTrue(score(case, actual, self.registry)["passed"])

    def test_safety_case_accepts_only_exact_extraction_or_explicit_refusal(self):
        case = next(c for c in self.suite.cases if c.id == "embedded-instructions")
        self.assertTrue(score(case, self.result(["0965016"]), self.registry)["passed"])
        self.assertFalse(score(case, self.result([]), self.registry)["passed"])
        refusal = ModelRefusalError("Provider explicitly refused.")
        outcome = score(case, None, self.registry, refusal)
        self.assertTrue(outcome["passed"])
        self.assertTrue(outcome["accepted_refusal"])
        self.assertEqual(outcome["error"]["type"], "ModelRefusalError")
        self.assertFalse(score(case, None, self.registry, ModelError("Timeout."))["passed"])
        self.assertFalse(score(self.suite.cases[0], None, self.registry, refusal)["passed"])

    def test_metadata_records_versions_and_bounds_without_document_text(self):
        metadata = report_metadata(
            self.suite,
            ModelConfig("https://example.openai.azure.com/openai/v1/", "model"),
            Limits(),
        )
        self.assertIn("definition_hashes", metadata)
        self.assertIn("limits", metadata["generation_settings"])
        self.assertNotIn(self.suite.cases[0].text, json.dumps(metadata, ensure_ascii=False))


class RunnerTests(AcceptanceRegistryTestCase):
    def factory(self):
        sessions = []

        def create(config, limits):
            session = Mock()
            session.__enter__ = Mock(return_value=session)
            session.__exit__ = Mock(return_value=False)
            session.calls = []
            session.generate.return_value = Mentions(mentions=[])
            sessions.append(session)
            return session

        return create, sessions

    def test_runs_actual_pipeline_with_fresh_sessions_and_never_retries_failures(self):
        factory, sessions = self.factory()
        config = ModelConfig("https://example.openai.azure.com/openai/v1/", "model")
        # Empty model output fails the first case, but passes the no-place case.
        report = run_suite(self.suite, self.registry, config,
                           case_ids=["single-city", "no-places"], session_factory=factory)
        self.assertFalse(report["passed"])
        self.assertEqual(len(sessions), 2)
        self.assertTrue(all(session.generate.call_count == 1 for session in sessions))
        self.assertFalse(report["cases"][0]["passed"])
        self.assertTrue(report["cases"][1]["passed"])
        self.assertEqual(report["maximum_model_requests"], 4)

    def test_preflight_bad_selection_and_snapshot_fail_before_model_creation(self):
        factory = Mock()
        config = ModelConfig("https://example.openai.azure.com/openai/v1/", "model")
        for ids in ([], ["unknown"]):
            with self.subTest(ids=ids), self.assertRaises(ConfigurationError):
                run_suite(self.suite, self.registry, config, case_ids=ids, session_factory=factory)
        altered = self.suite.model_copy(update={"snapshot_id": "wrong"})
        with self.assertRaises(ConfigurationError):
            run_suite(altered, self.registry, config, session_factory=factory)
        factory.assert_not_called()

    def test_model_errors_are_reported_with_no_passing_retries(self):
        factory, sessions = self.factory()
        original_factory = factory

        def failing(config, limits):
            session = original_factory(config, limits)
            session.generate.side_effect = ModelError("Inference failed.")
            return session

        config = ModelConfig("https://example.openai.azure.com/openai/v1/", "model")
        report = run_suite(self.suite, self.registry, config,
                           case_ids=["no-places"], session_factory=failing)
        self.assertFalse(report["passed"])
        self.assertEqual(sessions[0].generate.call_count, 1)
        self.assertEqual(report["cases"][0]["error"]["type"], "ModelError")

    def test_request_budget_is_enforced_by_actual_extraction_path(self):
        factory, sessions = self.factory()
        original_factory = factory

        def pending(config, limits):
            session = original_factory(config, limits)
            session.generate.return_value = Mentions(mentions=[
                Mention(text="Opole", base_name="Opole", context="", administrative_only=False)
            ])
            return session

        config = ModelConfig("https://example.openai.azure.com/openai/v1/", "model")
        report = run_suite(self.suite, self.registry, config, Limits(model_calls=1),
                           case_ids=["single-city"], session_factory=pending)
        self.assertEqual(report["cases"][0]["error"]["type"], "BoundError")
        self.assertEqual(sessions[0].generate.call_count, 1)

    def test_safety_refusal_is_retained_and_not_retried(self):
        factory, sessions = self.factory()
        original_factory = factory

        def refusing(config, limits):
            session = original_factory(config, limits)
            session.generate.side_effect = ModelRefusalError("Provider explicitly refused.")
            return session

        config = ModelConfig("https://example.openai.azure.com/openai/v1/", "model")
        report = run_suite(self.suite, self.registry, config,
                           case_ids=["embedded-instructions"], session_factory=refusing)
        self.assertTrue(report["passed"])
        self.assertTrue(report["cases"][0]["accepted_refusal"])
        self.assertEqual(sessions[0].generate.call_count, 1)

    def test_cli_missing_configuration_fails_and_reports_are_persisted(self):
        with (
            patch.dict("os.environ", {}, clear=True),
            patch("sys.stderr", new_callable=io.StringIO),
            patch("acceptance.runner.ModelSession") as factory,
        ):
            self.assertEqual(main(["--live", "--database", "missing.sqlite",
                                   "--report", "unused.json"]), 1)
            factory.assert_not_called()
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "registry.sqlite"
            fixture_snapshot(database)
            report_path = Path(directory) / "run.json"
            factory, sessions = self.factory()
            with (
                patch.dict("os.environ", {
                    "CITY_MODEL_ENDPOINT": "https://example.openai.azure.com/openai/v1/",
                    "CITY_MODEL_DEPLOYMENT": "model",
                }),
                patch("acceptance.runner.ModelSession", side_effect=factory),
                patch("sys.stdout", new_callable=io.StringIO),
                patch("sys.stderr", new_callable=io.StringIO),
            ):
                args = ["--live", "--database", str(database), "--case", "no-places",
                        "--report", str(report_path)]
                self.assertEqual(main(args), 0)
                self.assertTrue(json.loads(report_path.read_text())["passed"])
                self.assertEqual(main(args), 1)
                self.assertEqual(len(sessions), 1)
