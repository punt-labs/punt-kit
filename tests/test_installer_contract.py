"""Check the portable installer examples and the consumer test protocol."""

import itertools
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
VECTORS = ROOT / "tests/fixtures/installer.jsonl"
HOSTS = ("claude", "devin", "opencode", "pi")


def examples() -> dict[str, Any]:
    rows = [json.loads(line) for line in VECTORS.read_text().splitlines()]
    cases = {row["id"]: row for row in rows}
    assert len(cases) == len(rows)
    return cases


def test_all_explicit_subsets() -> None:
    cases = examples()
    for count in range(5):
        for hosts in itertools.combinations(HOSTS, count):
            selection = ",".join(hosts) or "none"
            case = cases[f"explicit-{selection}"]
            assert case["input"] == {"argv": ["--plugins", selection]}
            assert case["expect"] == {
                "exit": 0,
                "core": True,
                "plugins": list(hosts),
                "proxy": "claude" in hosts,
            }


def test_preflight_and_rollback_vectors() -> None:
    cases = examples()
    for reason in (
        "missing",
        "unsupported",
        "blocked",
        "logged-out",
        "wrong-pi",
        "invalid-override",
        "proxy-too-old",
        "incompatible-schema",
        "missing-capability",
        "no-bridge",
    ):
        assert cases[reason]["expect"] == {"exit": 1, "reason": reason, "writes": []}
    for name in ("unknown", "mixed-none", "legacy-conflict", "empty"):
        assert cases[name]["expect"] == {"exit": 2, "writes": []}
    for name in ("interrupt", "verification-failed", "lost-attribution"):
        assert cases[name]["expect"]["restored"] is True
        assert cases[name]["expect"]["exit"] == 1
    assert cases["rollback-conflict"]["expect"]["recovery"] is True
    assert cases["saved-exclusion"]["expect"]["plugins"] == ["claude", "pi"]
    assert cases["override"]["expect"]["plugins"] == ["pi"]
    assert cases["stale-config"]["expect"]["plugins"] == []
    for case in cases.values():
        assert set(case) == {"id", "input", "expect"}
        assert isinstance(case["input"]["argv"], list)
        assert case["expect"]["exit"] in {0, 1, 2}


def test_adapter_protocol(tmp_path: Path) -> None:
    adapter = tmp_path / "observe.py"
    command = [
        sys.executable,
        str(ROOT / "tools/check_installer.py"),
        "--case",
        "explicit-none",
        sys.executable,
        str(adapter),
    ]
    for changes, expected in (([], 0), (["project-trust"], 1)):
        observation = {
            "exit": 0,
            "core": True,
            "plugins": [],
            "proxy": False,
            "protected_changes": changes,
        }
        adapter.write_text(
            "import json, sys\n"
            'assert json.load(sys.stdin) == {"argv": ["--plugins", "none"]}\n'
            f"json.dump({observation!r}, sys.stdout)\n"
        )
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        assert result.returncode == expected, result.stderr
        if changes:
            assert result.stderr == "explicit-none: mismatch: protected_changes\n"
            assert "project-trust" not in result.stderr
