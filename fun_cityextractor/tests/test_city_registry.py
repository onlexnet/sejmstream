import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from city_extractor.errors import RegistryError
from city_extractor.registry import Registry, import_snapshot

FIXTURES = Path(__file__).resolve().parents[1] / "acceptance" / "fixtures"


def fixture_snapshot(output: Path) -> dict:
    return import_snapshot(
        FIXTURES / "SIMC.xml", FIXTURES / "TERC.xml", FIXTURES / "WMRODZ.xml",
        "2026-01-01", output,
    )


class RegistryTests(unittest.TestCase):
    def test_registry_is_confined_to_the_thread_that_opened_it(self):
        # Callers that serve requests on a thread pool must open one Registry per thread
        # (design D3); a shared instance fails explicitly instead of returning results.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "registry.sqlite"
            fixture_snapshot(path)
            with Registry(path) as registry:
                self.assertEqual(len(registry.search("Opole")), 4)
                with ThreadPoolExecutor(max_workers=1) as pool:
                    elsewhere = pool.submit(registry.search, "Opole")
                    with self.assertRaises(RegistryError):
                        elsewhere.result(timeout=10)
                self.assertEqual(len(registry.search("Opole")), 4)

    def test_import_preserves_official_names_identifiers_and_all_candidates(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "registry.sqlite"
            metadata = fixture_snapshot(path)
            with Registry(path) as registry:
                self.assertEqual(len(registry.search("  ŁÓDŹ ")), 4)
                self.assertEqual(len(registry.search("Opole")), 4)
                city = registry.get("0957650")
                self.assertTrue(city.is_city)
                self.assertEqual(city.name, "Łódź")
                self.assertEqual(registry.get("0017779").administration.gmina.name, "Podedwórze")
                self.assertFalse(registry.get("0017779").is_city)
                self.assertEqual(registry.search("Missing"), [])
                self.assertEqual(metadata["sources"]["WMRODZ"]["effective_date"], "2013-02-28")
                with self.assertRaises(sqlite3.OperationalError):
                    registry.connection.execute("DELETE FROM localities")
            with Registry(path) as reopened:
                self.assertEqual(reopened.metadata["snapshot_id"], metadata["snapshot_id"])

    def test_publication_is_immutable_and_bad_source_leaves_no_partial_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "registry.sqlite"
            fixture_snapshot(path)
            before = path.read_bytes()
            with self.assertRaises(RegistryError):
                fixture_snapshot(path)
            self.assertEqual(path.read_bytes(), before)
            for replacement in (
                ("<RM>96</RM>", "<RM>88</RM>"),
                ("<SYM>0957650</SYM>", "<SYM>bad</SYM>"),
                ("<POW>61</POW>", "<POW>99</POW>"),
                ("<SYM>0957650</SYM>", "<SYM>0855434</SYM>"),
                ("2026-01-01", "2025-01-01"),
            ):
                source = Path(directory) / "bad.xml"
                source.write_text(
                    (FIXTURES / "SIMC.xml").read_text().replace(*replacement), encoding="utf-8"
                )
                output = Path(directory) / "bad.sqlite"
                with self.subTest(replacement=replacement), self.assertRaises(RegistryError):
                    import_snapshot(source, FIXTURES / "TERC.xml", FIXTURES / "WMRODZ.xml",
                                    "2026-01-01", output)
                self.assertFalse(output.exists())
                self.assertEqual(list(Path(directory).glob(".snapshot-*")), [])

    def test_missing_corrupt_and_unsupported_snapshots_are_not_empty_successes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "missing.sqlite"
            with self.assertRaises(RegistryError):
                Registry(path)
            self.assertFalse(path.exists())
            path.write_text("not sqlite")
            with self.assertRaises(RegistryError):
                Registry(path)
            path.unlink()
            fixture_snapshot(path)
            with closing(sqlite3.connect(path)) as connection, connection:
                metadata = json.loads(connection.execute("SELECT value FROM metadata").fetchone()[0])
                metadata["schema_version"] = 999
                connection.execute("UPDATE metadata SET value=?", (json.dumps(metadata),))
            with self.assertRaises(RegistryError):
                Registry(path)

    def test_xml_entities_and_empty_catalogs_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            for data in (
                '<!DOCTYPE SIMC [<!ENTITY x "x">]><SIMC/>',
                '<SIMC><catalog date="2026-01-01"/></SIMC>',
                '<SIMC>',
            ):
                source = Path(directory) / "bad.xml"
                source.write_text(data)
                with self.subTest(data=data), self.assertRaises(RegistryError):
                    import_snapshot(source, FIXTURES / "TERC.xml", FIXTURES / "WMRODZ.xml",
                                    "2026-01-01", Path(directory) / "bad.sqlite")
