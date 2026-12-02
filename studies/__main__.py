"""Validate architecture studies and calculate scenario capacity."""

import argparse
import json
from pathlib import Path
import sys

from .documents import CASES, ROOT, validate
from .sizing import calculate, load


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("validate", help="check the models, documentation and decision links")
    sizing = commands.add_parser("calculate", help="evaluate an exact workload fixture")
    study = sizing.add_mutually_exclusive_group(required=True)
    study.add_argument("case", nargs="?", choices=tuple(CASES))
    study.add_argument("--file", type=Path,
                       help="review a locally edited proposal")
    sizing.add_argument("--json", action="store_true", help="write a machine-readable trace")
    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            totals = validate()
            print(f"Validated {totals['cases']} scenarios, {totals['calculations']} exact calculations, "
                  f"{totals['diagrams']} diagram blocks and {totals['local_links']} local links.")
        else:
            path = ROOT / "scenarios" / f"{args.case}.json" if args.case else args.file
            model = load(path)
            calculated = calculate(model)
            rows = [
                {"id": row["id"], "formula": row["formula"], "unit": row["unit"],
                 "value": str(calculated[row["id"]])}
                for row in model["calculations"]
            ]
            if args.json:
                print(json.dumps({"id": model["id"], "title": model["title"], "results": rows},
                                 indent=2, ensure_ascii=True))
            else:
                print(model["title"])
                for row in rows:
                    print(f"{row['id']} = {row['value']} {row['unit']} ({row['formula']})")
    except (OSError, ValueError) as error:
        print(f"studies: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
