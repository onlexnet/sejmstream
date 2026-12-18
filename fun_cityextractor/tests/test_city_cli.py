import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from city_extractor.__main__ import main
from city_extractor.contracts import Mentions
from city_extractor.errors import ModelError
from test_city_registry import fixture_snapshot


class CliTests(unittest.TestCase):
    def test_invalid_input_configuration_and_snapshot_precede_billable_calls(self):
        for text, env in (
            ("", {}),
            ("x" * 100001, {}),
            ("Document", {}),
            ("Document", {
                "CITY_MODEL_ENDPOINT": "https://example.openai.azure.com/openai/v1/",
                "CITY_MODEL_DEPLOYMENT": "test",
            }),
        ):
            with (
                self.subTest(length=len(text), env=bool(env)),
                patch.dict("os.environ", env, clear=True),
                patch("sys.stdin", io.StringIO(text)),
                patch("sys.stdout", new_callable=io.StringIO) as stdout,
                patch("sys.stderr", new_callable=io.StringIO) as stderr,
                patch("city_extractor.__main__.ModelSession") as session,
            ):
                self.assertEqual(main(["extract", "--database", "/nonexistent/snapshot.sqlite"]), 1)
                self.assertEqual(stdout.getvalue(), "")
                self.assertTrue(stderr.getvalue())
                session.assert_not_called()

    def test_success_is_json_but_inference_failure_never_is(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "registry.sqlite"
            fixture_snapshot(path)
            for failure in (False, True):
                with (
                    self.subTest(failure=failure),
                    patch("city_extractor.__main__.ModelConfig.from_env"),
                    patch("city_extractor.__main__.ModelSession") as session,
                    patch("sys.stdin", io.StringIO("Brak nazw.")),
                    patch("sys.stdout", new_callable=io.StringIO) as stdout,
                    patch("sys.stderr", new_callable=io.StringIO) as stderr,
                ):
                    model = Mock()
                    session.return_value.__enter__.return_value = model
                    if failure:
                        model.generate.side_effect = ModelError("Inference failed.")
                    else:
                        model.generate.return_value = Mentions(mentions=[])
                    code = main(["extract", "--database", str(path)])
                    if failure:
                        self.assertEqual(code, 1)
                        self.assertEqual(stdout.getvalue(), "")
                        self.assertIn("failed", stderr.getvalue())
                    else:
                        self.assertEqual(code, 0)
                        self.assertEqual(json.loads(stdout.getvalue())["places"], [])
                        self.assertEqual(stderr.getvalue(), "")
