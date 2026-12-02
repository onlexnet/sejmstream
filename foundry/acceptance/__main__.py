import argparse
import json
import sys
from pathlib import Path

from acceptance.fixtures import load_suite, preflight
from acceptance.runner import run_suite
from city_extractor.config import Limits, ModelConfig
from city_extractor.errors import ExtractionError
from city_extractor.registry import Registry


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Live, billable city-extractor acceptance tests.")
    parser.add_argument("--live", action="store_true", required=True,
                        help="Explicitly authorize real model calls; never deploys an agent.")
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--fixtures", type=Path,
                        default=Path(__file__).parent / "fixtures" / "cases.json")
    parser.add_argument("--case", action="append", dest="case_ids",
                        help="Run a known case ID; repeat to select multiple cases.")
    parser.add_argument("--report", type=Path, required=True,
                        help="New report file, never overwrites a previous run.")
    parser.add_argument("--request-interval-seconds", type=float, default=0,
                        help="Minimum spacing across all requests, 0-3600 seconds; no retries.")
    parser.add_argument("--output-tokens", type=int, default=Limits().output_tokens,
                        help="Positive per-request output-token budget; default: 8000.")
    args = parser.parse_args(argv)
    try:
        suite = load_suite(args.fixtures)
        config = ModelConfig.from_env()
        limits = Limits(output_tokens=args.output_tokens)
        with Registry(args.database) as registry:
            preflight(suite, registry, limits)
            args.report.parent.mkdir(parents=True, exist_ok=True)
            with args.report.open("x", encoding="utf-8") as output:
                last_count = 0

                def persist(report: dict) -> None:
                    nonlocal last_count
                    output.seek(0)
                    json.dump(report, output, ensure_ascii=False, indent=2)
                    output.truncate()
                    output.flush()
                    if len(report["cases"]) > last_count:
                        case = report["cases"][-1]
                        print(f"{case['id']}: {'PASS' if case['passed'] else 'FAIL'}",
                              file=sys.stderr)
                        last_count = len(report["cases"])

                print(f"Live inference endpoint: {config.endpoint}", file=sys.stderr)
                report = run_suite(suite, registry, config, limits,
                                   case_ids=args.case_ids, on_progress=persist,
                                   request_interval_seconds=args.request_interval_seconds)
        passed = sum(case["passed"] for case in report["cases"])
        print(json.dumps({"passed": passed, "total": len(report["cases"]),
                          "report": str(args.report)}))
        return 0 if report["passed"] else 1
    except ExtractionError as error:
        print(str(error), file=sys.stderr)
        return 1
    except OSError as error:
        print(f"Acceptance report/file I/O failed ({type(error).__name__}).", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
