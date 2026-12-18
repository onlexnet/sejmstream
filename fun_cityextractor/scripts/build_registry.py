"""Build the packaged registry snapshot from the committed GUS archives.

Run from fun_cityextractor/:  python -m scripts.build_registry
"""

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

from city_extractor.errors import ExtractionError, RegistryError
from city_extractor.registry import MAX_SOURCE_BYTES, Registry, import_snapshot

PROJECT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = PROJECT / "registry" / "manifest.json"
DEFAULT_OUTPUT = PROJECT / "registry" / "teryt.sqlite"
SOURCES = ("SIMC", "TERC", "WMRODZ")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _load_manifest(path: Path) -> dict:
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
        for key in ("registry_as_of", "snapshot_id", "sources"):
            if key not in manifest:
                raise RegistryError(f"Manifest lacks '{key}'.")
        for name in SOURCES:
            source = manifest["sources"][name]
            if not isinstance(source.get("archive"), str) or not isinstance(source.get("sha256"), str):
                raise RegistryError(f"Manifest entry {name} needs 'archive' and 'sha256'.")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise RegistryError(f"Cannot read registry manifest ({type(error).__name__}).") from error
    return manifest


def _extract_xml(archive: Path, name: str, directory: Path) -> Path:
    """Copy the single XML member of an archive into directory, refusing oversized members."""
    try:
        with zipfile.ZipFile(archive) as bundle:
            members = [info for info in bundle.infolist()
                       if not info.is_dir() and info.filename.lower().endswith(".xml")]
            if len(members) != 1:
                raise RegistryError(f"{name} archive must contain exactly one XML file.")
            member = members[0]
            target = directory / f"{name}.xml"
            written = 0
            with bundle.open(member) as source, target.open("wb") as output:
                for block in iter(lambda: source.read(1024 * 1024), b""):
                    written += len(block)
                    if written > MAX_SOURCE_BYTES:
                        raise RegistryError(f"{name} XML exceeds the 64 MiB limit.")
                    output.write(block)
            return target
    except (OSError, zipfile.BadZipFile) as error:
        raise RegistryError(f"Cannot read the {name} archive ({type(error).__name__}).") from error


def build(manifest_path: Path = DEFAULT_MANIFEST, output: Path = DEFAULT_OUTPUT) -> dict:
    """Verify the archives, import them and publish output only if the snapshot matches."""
    if output.exists():
        raise RegistryError("Registry output already exists; remove it or choose a new path.")
    manifest = _load_manifest(manifest_path)
    root = manifest_path.resolve().parent
    archives = {}
    for name in SOURCES:
        source = manifest["sources"][name]
        archive = (root / source["archive"]).resolve()
        if not archive.is_relative_to(root):
            raise RegistryError(f"{name} archive path leaves the registry directory.")
        if not archive.is_file():
            raise RegistryError(f"{name} archive is missing: {source['archive']}.")
        if _sha256(archive) != source["sha256"]:
            raise RegistryError(f"{name} archive does not match its manifest SHA-256.")
        archives[name] = archive
    with tempfile.TemporaryDirectory(prefix="registry-build-") as directory:
        work = Path(directory)
        xml = {name: _extract_xml(archives[name], name, work) for name in SOURCES}
        built = work / "teryt.sqlite"
        metadata = import_snapshot(xml["SIMC"], xml["TERC"], xml["WMRODZ"],
                                   manifest["registry_as_of"], built)
        if metadata["snapshot_id"] != manifest["snapshot_id"]:
            raise RegistryError(
                f"Built snapshot {metadata['snapshot_id']} does not match the manifest "
                f"snapshot {manifest['snapshot_id']}."
            )
        with Registry(built):
            pass
        output.parent.mkdir(parents=True, exist_ok=True)
        staged = output.with_name(f".{output.name}.partial")
        shutil.copyfile(built, staged)
        staged.replace(output)
    return metadata


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the registry snapshot from committed GUS archives.")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    try:
        metadata = build(args.manifest, args.output)
    except ExtractionError as error:
        print(str(error), file=sys.stderr)
        return 1
    print(json.dumps({"output": str(args.output), "registry_as_of": metadata["registry_as_of"],
                      "snapshot_id": metadata["snapshot_id"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
