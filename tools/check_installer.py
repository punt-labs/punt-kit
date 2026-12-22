"""Compare a consumer's isolated installer observations with the shared cases."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

VECTORS = Path(__file__).resolve().parents[1] / "tests/fixtures/installer.jsonl"


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate JSON key")
    return fields


def check(command: list[str], case: dict[str, Any]) -> str | None:
    """Return only trusted diagnostic labels, never adapter output."""
    try:
        result = subprocess.run(
            command,
            input=json.dumps(case["input"]),
            text=True,
            capture_output=True,
            timeout=120,
            check=True,
        )
        observed: object = json.loads(result.stdout, object_pairs_hook=unique_object)
    except (OSError, subprocess.SubprocessError, ValueError, RecursionError) as error:
        return f"adapter failed ({type(error).__name__})"

    expected: dict[str, object] = {
        **case["expect"],
        "protected_changes": [],
        "unexpected_mutations": [],
    }
    # Compare JSON types too: Python treats False and exit status 0 as equal.
    if not isinstance(observed, dict):
        return "expected a JSON object"
    actual = cast("dict[str, object]", observed)
    differences = [
        key
        for key, value in expected.items()
        if key not in actual
        or json.dumps(actual[key], sort_keys=True) != json.dumps(value, sort_keys=True)
    ]
    if actual.keys() - expected.keys():
        differences.append("unexpected fields")
    return f"mismatch: {', '.join(differences)}" if differences else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    cases = [
        json.loads(line, object_pairs_hook=unique_object)
        for line in VECTORS.read_text().splitlines()
    ]
    parser.add_argument("--case", choices=[case["id"] for case in cases])
    parser.add_argument("--json", action="store_true", help="Report each case as JSON")
    parser.add_argument(
        "--rediscover",
        action="store_true",
        help="Require each plain install to detect every eligible host again",
    )
    parser.add_argument("adapter", nargs="+")
    args = parser.parse_args()
    if args.rediscover:
        by_id = {case["id"]: case for case in cases}
        fresh = by_id["fresh"]["expect"]
        by_id["saved-exclusion"]["expect"] = fresh
        for name in ("persist-none", "persist-devin,pi"):
            by_id[name]["expect"]["next"] = fresh
    selected = [c for c in cases if args.case is None or args.case == c["id"]]
    if not selected:
        parser.error("no installer cases selected")
    results: list[dict[str, object]] = []
    passed = 0
    for case in selected:
        error = check(args.adapter, case)
        passed += int(error is None)
        if args.json:
            results.append({"id": case["id"], "passed": error is None, "error": error})
        elif error:
            sys.stderr.write(f"{case['id']}: {error}\n")
    if args.json:
        report = {"total": len(selected), "passed": passed, "cases": results}
        sys.stdout.write(json.dumps(report) + "\n")
    else:
        sys.stdout.write(f"{passed}/{len(selected)} installer cases passed\n")
    return int(passed != len(selected))


if __name__ == "__main__":
    sys.exit(main())
