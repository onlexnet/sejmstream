import hashlib
import io
import json
import os
import re
import sqlite3
import tempfile
import unicodedata
import xml.etree.ElementTree as ET
from contextlib import closing
from datetime import date
from pathlib import Path

from pydantic import ValidationError

from city_extractor.contracts import Administration, CodeName, Locality
from city_extractor.errors import RegistryError

SCHEMA_VERSION = 1
SOURCE_URL = (
    "https://eteryt.stat.gov.pl/eTeryt/rejestr_teryt/udostepnianie_danych/"
    "baza_teryt/uzytkownicy_indywidualni/pobieranie/pliki_pelne.aspx"
)
MAX_SOURCE_BYTES = 64 * 1024 * 1024


def normalize(name: str) -> str:
    return " ".join(unicodedata.normalize("NFC", name).casefold().split())


def fingerprint(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=True).encode("utf-8")
    ).hexdigest()


def snapshot_identity(registry_date: str, hashes: dict[str, str]) -> str:
    return fingerprint({"schema_version": SCHEMA_VERSION, "registry_as_of": registry_date,
                        "source_hashes": hashes})


def _iso_date(value: str) -> str:
    if date.fromisoformat(value).isoformat() != value:
        raise ValueError("Expected an ISO registry date.")
    return value


def _source(path: Path, name: str, registry_date: str) -> tuple[list[dict[str, str]], dict]:
    with path.open("rb") as stream:
        data = stream.read(MAX_SOURCE_BYTES + 1)
    if len(data) > MAX_SOURCE_BYTES:
        raise RegistryError(f"{name} source exceeds the 64 MiB limit.")
    text = data.decode("utf-8-sig")
    if re.search(r"<!\s*(DOCTYPE|ENTITY)\b", text, re.IGNORECASE):
        raise RegistryError("XML DTDs and entity declarations are not supported.")
    rows = []
    catalog_date = None
    catalog = None
    for event, element in ET.iterparse(io.BytesIO(data), events=("start", "end")):
        if event == "start" and element.tag == "catalog":
            if catalog is not None:
                raise RegistryError(f"{name} must contain exactly one catalog.")
            catalog = element
            catalog_date = _iso_date(element.attrib["date"])
        if event == "end" and element.tag == "row":
            row = {child.tag: (child.text or "").strip() for child in element}
            if len(row) != len(element):
                raise RegistryError(f"{name} contains duplicate XML fields.")
            row_date = _iso_date(row["STAN_NA"])
            if row_date != catalog_date:
                raise RegistryError(f"{name} row date conflicts with catalog date.")
            rows.append(row)
            if catalog is not None:
                catalog.clear()
    if not rows or catalog_date is None:
        raise RegistryError(f"{name} source has no supported catalog records.")
    if catalog_date > registry_date or (name != "WMRODZ" and catalog_date != registry_date):
        raise RegistryError(f"{name} date conflicts with the selected snapshot date.")
    return rows, {
        "filename": path.name, "url": SOURCE_URL,
        "sha256": hashlib.sha256(data).hexdigest(),
        "effective_date": catalog_date, "records": len(rows),
    }


def _code(value: str, digits: int) -> str:
    if not re.fullmatch(rf"[0-9]{{{digits}}}", value):
        raise RegistryError("Invalid registry identifier format.")
    return value


def _required(row: dict[str, str], field: str) -> str:
    value = row[field]
    if not value:
        raise RegistryError(f"Missing required registry value: {field}.")
    return value


def import_snapshot(
    simc: Path, terc: Path, wmrodz: Path, registry_date: str, output: Path
) -> dict:
    temporary = None
    try:
        _iso_date(registry_date)
        if output.exists():
            raise RegistryError("Snapshot destination already exists; choose a new path.")
        sources = {}
        records = {}
        for name, path in (("SIMC", simc), ("TERC", terc), ("WMRODZ", wmrodz)):
            records[name], sources[name] = _source(path, name, registry_date)
        hashes = {name: source["sha256"] for name, source in sources.items()}
        metadata = {
            "schema_version": SCHEMA_VERSION, "registry_as_of": registry_date,
            "snapshot_id": snapshot_identity(registry_date, hashes), "sources": sources,
        }
        output.parent.mkdir(parents=True, exist_ok=True)
        fd, filename = tempfile.mkstemp(prefix=".snapshot-", suffix=".sqlite", dir=output.parent)
        os.close(fd)
        temporary = Path(filename)
        with closing(sqlite3.connect(temporary)) as connection, connection:
            connection.execute("PRAGMA foreign_keys=ON")
            connection.executescript("""
                CREATE TABLE metadata (value TEXT NOT NULL);
                CREATE TABLE types (code TEXT PRIMARY KEY, name TEXT NOT NULL);
                CREATE TABLE units (
                    code TEXT PRIMARY KEY, name TEXT NOT NULL, parent TEXT,
                    FOREIGN KEY(parent) REFERENCES units(code) DEFERRABLE INITIALLY DEFERRED
                );
                CREATE TABLE localities (
                    simc TEXT PRIMARY KEY, name TEXT NOT NULL, normalized TEXT NOT NULL,
                    type TEXT NOT NULL REFERENCES types(code),
                    woj TEXT NOT NULL REFERENCES units(code),
                    pow TEXT NOT NULL REFERENCES units(code),
                    gmina TEXT NOT NULL REFERENCES units(code), parent TEXT NOT NULL,
                    FOREIGN KEY(parent) REFERENCES localities(simc) DEFERRABLE INITIALLY DEFERRED
                );
                CREATE INDEX locality_names ON localities(normalized);
                CREATE INDEX locality_parents ON localities(parent);
                CREATE INDEX unit_parents ON units(parent);
            """)
            connection.execute("INSERT INTO metadata VALUES (?)", (json.dumps(metadata),))
            for row in records["WMRODZ"]:
                connection.execute("INSERT INTO types VALUES (?,?)", (
                    _code(row["RM"], 2), _required(row, "NAZWA_RM")))
            if connection.execute(
                "SELECT COUNT(*) FROM types WHERE code='96' AND name='miasto'"
            ).fetchone()[0] != 1:
                raise RegistryError("Official city type mapping is missing or incompatible.")
            for row in records["TERC"]:
                woj = _code(row["WOJ"], 2)
                powiat = _code(row["POW"], 2) if row["POW"] else ""
                gmina = _code(row["GMI"], 2) if row["GMI"] else ""
                kind = _code(row["RODZ"], 1) if row["RODZ"] else ""
                if bool(gmina) != bool(kind) or (gmina and not powiat):
                    raise RegistryError("Invalid administrative hierarchy.")
                code = woj + powiat + gmina + kind
                parent = woj + powiat if gmina else (woj if powiat else None)
                connection.execute("INSERT INTO units VALUES (?,?,?)", (
                    code, _required(row, "NAZWA"), parent))
            for row in records["SIMC"]:
                woj = _code(row["WOJ"], 2)
                powiat = woj + _code(row["POW"], 2)
                gmina = powiat + _code(row["GMI"], 2) + _code(row["RODZ_GMI"], 1)
                name = _required(row, "NAZWA")
                connection.execute("INSERT INTO localities VALUES (?,?,?,?,?,?,?,?)", (
                    _code(row["SYM"], 7), name, normalize(name), _code(row["RM"], 2),
                    woj, powiat, gmina, _code(row["SYMPOD"], 7)))
            if connection.execute("PRAGMA foreign_key_check").fetchall():
                raise RegistryError("Snapshot contains invalid registry relationships.")
            if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RegistryError("Snapshot integrity validation failed.")
        # A hard link publishes atomically without overwriting a concurrent destination.
        os.link(temporary, output)
        return metadata
    except (OSError, ValueError, KeyError, ET.ParseError, sqlite3.Error) as error:
        raise RegistryError(f"Registry import failed ({type(error).__name__}).") from error
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


class Registry:
    def __init__(self, path: Path):
        self.connection = None
        try:
            self.connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
            self.connection.row_factory = sqlite3.Row
            self.connection.execute("PRAGMA query_only=ON")
            if self.connection.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise RegistryError("Registry integrity check failed.")
            rows = self.connection.execute("SELECT value FROM metadata").fetchall()
            if len(rows) != 1:
                raise RegistryError("Invalid snapshot metadata.")
            self.metadata = json.loads(rows[0][0])
            if self.metadata["schema_version"] != SCHEMA_VERSION:
                raise RegistryError("Unsupported registry schema version.")
            _iso_date(self.metadata["registry_as_of"])
            hashes = {name: self.metadata["sources"][name]["sha256"]
                      for name in ("SIMC", "TERC", "WMRODZ")}
            if any(not re.fullmatch(r"[a-f0-9]{64}", value) for value in hashes.values()):
                raise RegistryError("Invalid source hashes.")
            if self.metadata["snapshot_id"] != snapshot_identity(
                self.metadata["registry_as_of"], hashes
            ):
                raise RegistryError("Invalid snapshot identity.")
            if self.connection.execute("PRAGMA foreign_key_check").fetchall():
                raise RegistryError("Registry relationships are invalid.")
            if not self.connection.execute("SELECT 1 FROM localities LIMIT 1").fetchone():
                raise RegistryError("Registry has no locality records.")
        except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, RegistryError) as error:
            self.close()
            raise RegistryError("Cannot open a valid, supported registry snapshot.") from error

    def close(self) -> None:
        if self.connection is not None:
            self.connection.close()

    def __enter__(self) -> "Registry":
        return self

    def __exit__(self, *args) -> None:
        self.close()

    def _query(self, where: str, value: str) -> list[Locality]:
        try:
            rows = self.connection.execute(f"""
                SELECT l.simc, l.name, l.type, t.name AS type_name,
                       l.woj, w.name AS woj_name, l.pow, p.name AS pow_name,
                       l.gmina, g.name AS gmina_name
                FROM localities l JOIN types t ON l.type=t.code
                JOIN units w ON l.woj=w.code JOIN units p ON l.pow=p.code
                JOIN units g ON l.gmina=g.code
                WHERE {where}=? ORDER BY l.simc
            """, (value,)).fetchall()
            return [Locality(
                simc=r["simc"], name=r["name"],
                locality_type=CodeName(code=r["type"], name=r["type_name"]),
                administration=Administration(
                    voivodeship=CodeName(code=r["woj"], name=r["woj_name"]),
                    powiat=CodeName(code=r["pow"], name=r["pow_name"]),
                    gmina=CodeName(code=r["gmina"], name=r["gmina_name"]),
                ),
            ) for r in rows]
        except (sqlite3.Error, ValidationError) as error:
            raise RegistryError("Registry lookup failed.") from error

    def search(self, name: str) -> list[Locality]:
        return self._query("l.normalized", normalize(name))

    def get(self, simc: str) -> Locality:
        matches = self._query("l.simc", simc)
        if len(matches) != 1:
            raise RegistryError("Selected SIMC does not exist in this snapshot.")
        return matches[0]
