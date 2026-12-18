import argparse
import json
import sys
from pathlib import Path

from city_extractor.config import Limits, ModelConfig
from city_extractor.errors import ExtractionError
from city_extractor.extract import extract, validate_text
from city_extractor.model import ModelSession
from city_extractor.registry import Registry, import_snapshot


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Local registry-backed city extraction.")
    commands = parser.add_subparsers(dest="command", required=True)
    importer = commands.add_parser("import", help="Import unpacked official GUS XML files.")
    importer.add_argument("--simc", type=Path, required=True)
    importer.add_argument("--terc", type=Path, required=True)
    importer.add_argument("--wmrodz", type=Path, required=True)
    importer.add_argument("--date", required=True, help="Effective registry date, YYYY-MM-DD.")
    importer.add_argument("--output", type=Path, required=True, help="New immutable SQLite path.")
    extractor = commands.add_parser(
        "extract", help="Extract cities locally using real, billable model inference; never deploys."
    )
    extractor.add_argument("--database", type=Path, required=True)
    extractor.add_argument("--input", type=Path, help="UTF-8 text file; default: standard input.")
    args = parser.parse_args(argv)
    try:
        if args.command == "import":
            metadata = import_snapshot(args.simc, args.terc, args.wmrodz, args.date, args.output)
            print(json.dumps(metadata, ensure_ascii=False))
        else:
            limits = Limits()
            if args.input is not None:
                with args.input.open(encoding="utf-8") as source:
                    text = source.read(limits.input_characters + 1)
            else:
                text = sys.stdin.read(limits.input_characters + 1)
            validate_text(text, limits)
            config = ModelConfig.from_env()
            with Registry(args.database) as registry:
                with ModelSession(config, limits) as model:
                    result = extract(text, registry, model, limits)
            print(result.model_dump_json())
        return 0
    except ExtractionError as error:
        print(str(error), file=sys.stderr)
        return 1
    except (OSError, UnicodeError) as error:
        print(f"Local file I/O failed ({type(error).__name__}).", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
