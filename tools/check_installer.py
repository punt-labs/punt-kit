"""Compare a consumer's isolated installer observations with the shared cases."""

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


def check(command: list[str], case: dict[str, Any]) -> bool:
    name = case["id"]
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
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        sys.stderr.write(f"{name}: adapter failed ({type(error).__name__})\n")
        return False

    expected: dict[str, object] = {
        **case["expect"],
        "protected_changes": [],
        "unexpected_mutations": [],
    }
    # Compare JSON types too: Python treats False and exit status 0 as equal.
    if not isinstance(observed, dict):
        sys.stderr.write(f"{name}: expected a JSON object\n")
        return False
    actual = cast("dict[str, object]", observed)
    differences = [
        key
        for key, value in expected.items()
        if key not in actual
        or json.dumps(actual[key], sort_keys=True) != json.dumps(value, sort_keys=True)
    ]
    if actual.keys() - expected.keys():
        differences.append("unexpected fields")
    if differences:
        sys.stderr.write(f"{name}: mismatch: {', '.join(differences)}\n")
        return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    cases = [
        json.loads(line, object_pairs_hook=unique_object)
        for line in VECTORS.read_text().splitlines()
    ]
    parser.add_argument("--case", choices=[case["id"] for case in cases])
    parser.add_argument("adapter", nargs="+")
    args = parser.parse_args()
    selected = [c for c in cases if args.case is None or args.case == c["id"]]
    if not selected:
        parser.error("no installer cases selected")
    passed = sum(check(args.adapter, case) for case in selected)
    sys.stdout.write(f"{passed}/{len(selected)} installer cases passed\n")
    return int(passed != len(selected))


if __name__ == "__main__":
    sys.exit(main())
