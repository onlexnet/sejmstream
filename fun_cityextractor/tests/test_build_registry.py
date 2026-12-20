import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr
from pathlib import Path

from city_extractor.errors import RegistryError
from city_extractor.registry import Registry
from scripts.build_registry import build, main

FIXTURES = Path(__file__).resolve().parents[1] / "acceptance" / "fixtures"
FIXTURE_SNAPSHOT_ID = json.loads((FIXTURES / "cases.json").read_text(encoding="utf-8"))["snapshot_id"]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_registry(directory: Path, snapshot_id: str) -> Path:
    """Package the fixture XML as GUS-style archives with a manifest, like registry/."""
    sources = directory / "sources" / "2026-01-01"
    sources.mkdir(parents=True)
    entries = {}
    for name in ("SIMC", "TERC", "WMRODZ"):
        archive = sources / f"{name}.zip"
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.write(FIXTURES / f"{name}.xml", f"{name}_Urzedowy_2026-11-09.xml")
            bundle.writestr(f"{name}_Urzedowy_2026-11-09.csv", "ignored;csv\n")
        entries[name] = {"archive": f"sources/2026-01-01/{name}.zip", "sha256": _sha256(archive)}
    manifest = directory / "manifest.json"
    manifest.write_text(json.dumps({"registry_as_of": "2026-01-01", "snapshot_id": snapshot_id,
                                    "sources": entries}), encoding="utf-8")
    return manifest


class BuildRegistryTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.output = self.root / "out" / "teryt.sqlite"

    def tearDown(self):
        self.directory.cleanup()

    def test_matching_sources_publish_a_readable_snapshot(self):
        manifest = _write_registry(self.root, FIXTURE_SNAPSHOT_ID)
        metadata = build(manifest, self.output)
        self.assertEqual(metadata["snapshot_id"], FIXTURE_SNAPSHOT_ID)
        with Registry(self.output) as registry:
            self.assertEqual(registry.metadata["snapshot_id"], FIXTURE_SNAPSHOT_ID)
            self.assertTrue(registry.get("0965016").is_city)
        self.assertEqual(sorted(p.name for p in self.output.parent.iterdir()), ["teryt.sqlite"])

    def test_tampered_archive_is_rejected_before_import(self):
        manifest = _write_registry(self.root, FIXTURE_SNAPSHOT_ID)
        with (self.root / "sources" / "2026-01-01" / "TERC.zip").open("ab") as archive:
            archive.write(b"tampered")
        with self.assertRaisesRegex(RegistryError, "TERC archive does not match"):
            build(manifest, self.output)
        self.assertFalse(self.output.exists())

    def test_snapshot_mismatch_publishes_nothing(self):
        manifest = _write_registry(self.root, "0" * 64)
        with self.assertRaisesRegex(RegistryError, "does not match the manifest snapshot"):
            build(manifest, self.output)
        self.assertFalse(self.output.exists())
        self.assertFalse(self.output.parent.exists())

    def test_existing_output_is_never_overwritten(self):
        manifest = _write_registry(self.root, FIXTURE_SNAPSHOT_ID)
        self.output.parent.mkdir()
        self.output.write_bytes(b"previous")
        with self.assertRaisesRegex(RegistryError, "already exists"):
            build(manifest, self.output)
        self.assertEqual(self.output.read_bytes(), b"previous")

    def test_archive_outside_registry_directory_is_rejected(self):
        manifest = _write_registry(self.root, FIXTURE_SNAPSHOT_ID)
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["sources"]["SIMC"]["archive"] = "../SIMC.zip"
        manifest.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(RegistryError, "leaves the registry directory"):
            build(manifest, self.output)

    def test_cli_reports_failure_without_traceback(self):
        manifest = _write_registry(self.root, "0" * 64)
        errors = io.StringIO()
        with redirect_stderr(errors):
            status = main(["--manifest", str(manifest), "--output", str(self.output)])
        self.assertEqual(status, 1)
        self.assertIn("does not match the manifest snapshot", errors.getvalue())
        self.assertNotIn("Traceback", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
