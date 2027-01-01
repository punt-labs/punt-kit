"""Check the portable installer examples and the consumer test protocol."""

from __future__ import annotations

import itertools
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
VECTORS = ROOT / "tests/fixtures/installer.jsonl"
HOSTS = ("claude", "devin", "opencode", "pi")
NATIVE = {
    "claude": ("biff@punt-labs", "user", "https-marketplace", ["plugin"]),
    "devin": ("biff", "local", "devin-plugin", ["plugin"]),
    "opencode": ("@fixture/biff-v2", "user", "npm", ["server", "tui"]),
    "pi": ("@fixture/biff-pi", "global", "pi-package", ["extension"]),
}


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
            expected = case["expect"]
            assert expected["exit"] == 0 and expected["core"] is True
            assert expected["plugins"] == list(hosts)
            assert expected["proxy"] is ("claude" in hosts)
            assert list(expected["inventory"]) == list(hosts)


def test_inventory_and_identity_proofs() -> None:
    cases = examples()
    assert cases["explicit-claude"]["expect"]["attributed"] is True
    assert (
        cases["inactive"]["expect"]["inventory"]
        == cases["explicit-devin"]["expect"]["inventory"]
    )
    assert cases["reordered"]["input"]["argv"] == ["--plugins", "pi,devin"]
    assert cases["reordered"]["expect"] == cases["explicit-devin,pi"]["expect"]
    for value in ("yes", "true", "0"):
        case = cases[f"legacy-ignored-{value}"]
        assert case["input"]["env"] == {"BIFF_NO_PLUGIN": value}
        assert case["expect"] == cases["fresh"]["expect"]


@pytest.mark.parametrize(
    "argv",
    [
        ["--plugins", "pi,pi"],
        ["--plugins", ",pi"],
        ["--plugins", "pi,,devin"],
        ["--plugins", "pi,"],
        ["--plugins", "pi", "--plugins", "devin"],
        ["--plugins"],
        ["--plguins", "none"],
    ],
)
def test_malformed_selection(argv: list[str]) -> None:
    matches = [c for c in examples().values() if c["input"] == {"argv": argv}]
    assert len(matches) == 1
    assert matches[0]["expect"] == {"exit": 2, "writes": []}


@pytest.mark.parametrize(("flag", "env"), [("none", "pi"), ("pi", "none")])
def test_flag_beats_environment(flag: str, env: str) -> None:
    cases = examples()
    case = cases[f"flag-wins-{flag}"]
    assert case["input"] == {"argv": ["--plugins", flag], "env": {"BIFF_PLUGINS": env}}
    assert case["expect"] == cases[f"explicit-{flag}"]["expect"]


def test_repeat_install_has_no_duplicate_writes(tmp_path: Path) -> None:
    cases = examples()
    case = cases["repeat-install"]
    full = cases["explicit-claude,devin,opencode,pi"]
    assert case["input"] == {**full["input"], "repeat": 2}
    expected = case["expect"]
    repeat: dict[str, object] = {**full["expect"], "writes": []}
    assert expected == {**full["expect"], "repeats": [repeat, repeat]}
    expected.update(protected_changes=[], unexpected_mutations=[])
    assert observe(tmp_path, case["id"], json.dumps(expected)).returncode == 0
    expected["repeats"][1]["writes"].append("pi install")
    result = observe(tmp_path, case["id"], json.dumps(expected))
    assert result.returncode == 1
    assert result.stderr == "repeat-install: mismatch: repeats\n"


def test_readme_has_one_installer_row() -> None:
    lines = (ROOT / "README.md").read_text().splitlines()
    rows = [line for line in lines if "(standards/install-cli-only.md)" in line]
    assert len(rows) == 1
    assert "--plugins none" in rows[0] and "docs/installer-fixtures.md" in rows[0]


def test_native_observations() -> None:
    for name, case in examples().items():
        result = case["expect"]
        if "plugins" not in result:
            continue
        installed = HOSTS if name == "reselect" else result["plugins"]
        assert list(result["inventory"]) == list(installed)
        for host in installed:
            package, scope, channel, components = NATIVE[host]
            assert result["inventory"][host] == {
                "package": package,
                "scope": "cloud" if name == "devin-cloud" else scope,
                "version": "2.3.4",
                "channel": channel,
                "components": components,
            }
    assert examples()["devin-cloud"]["input"]["scope"] == {"devin": "cloud"}


def test_persistence_and_joint_minimum() -> None:
    cases = examples()
    for selection, hosts in (("none", []), ("devin,pi", ["devin", "pi"])):
        case = cases[f"persist-{selection}"]
        assert case["input"] == {"argv": ["--plugins", selection], "next_argv": []}
        first = case["expect"].copy()
        second = first.pop("next")
        assert second == first == cases[f"explicit-{selection}"]["expect"]
        assert second["plugins"] == hosts
    for name in ("combined-too-old", "combined-minimum"):
        case = cases[name]
        assert case["input"]["minimum"] == {"devin": "1.9.9", "opencode": "1.10.0"}
        assert case["input"]["direct"] == []
    assert cases["combined-too-old"]["expect"] == cases["proxy-too-old"]["expect"]
    assert cases["combined-reversed"]["expect"] == cases["proxy-too-old"]["expect"]
    assert cases["combined-reversed"]["input"]["minimum"] == {
        "devin": "1.10.0",
        "opencode": "1.9.9",
    }
    assert cases["combined-minimum"]["expect"]["proxyVersion"] == "1.10.0"
    assert cases["combined-minimum"]["expect"]["bridges"] == ["devin", "opencode"]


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
    for name in (
        "interrupt",
        "verification-failed",
        "lost-attribution",
        "edited-profile-kept",
    ):
        assert cases[name]["expect"]["exit"] == 1
        assert "restored" not in cases[name]["expect"]
        assert "recovery" not in cases[name]["expect"]
    assert cases["interrupt"]["expect"]["repaired"] is True
    assert cases["saved-exclusion"]["expect"]["plugins"] == ["claude", "pi"]
    assert cases["override"]["expect"]["plugins"] == ["pi"]
    assert cases["stale-config"]["expect"]["plugins"] == []
    for case in cases.values():
        if "fault" in case["input"]:
            assert case["expect"]["fault_reached"] == case["input"]["fault"]
            assert case["expect"]["prior_mutation"] == "profile-replaced"
        assert set(case) == {"id", "input", "expect"}
        assert isinstance(case["input"]["argv"], list)
        assert case["expect"]["exit"] in {0, 1, 2}


def test_stdin_and_help_cases() -> None:
    cases = examples()
    assert cases["stdin-none"]["input"] == {
        "argv": ["--plugins", "none"],
        "stdin": True,
    }
    assert cases["stdin-none"]["expect"] == cases["explicit-none"]["expect"]
    assert cases["help"]["input"] == {"argv": ["--help"]}
    assert cases["help"]["expect"] == {"exit": 0, "writes": []}


@pytest.mark.parametrize(
    ("name", "payload", "error"),
    [
        ("help", '{"exit":0,"writes":[]}', None),
        ("unknown", '{"exit":2,"writes":[]}', None),
        (
            "unknown",
            '{"exit":0,"writes":["PRIVATE"],"PRIVATE":1}',
            "mismatch: exit, writes, unexpected fields",
        ),
        ("unknown", "PRIVATE", "adapter failed (JSONDecodeError)"),
    ],
)
def test_json_report(
    tmp_path: Path, name: str, payload: str, error: str | None
) -> None:
    adapter = tmp_path / "observer.py"
    if payload.startswith("{"):
        payload = json.dumps(
            dict(json.loads(payload), protected_changes=[], unexpected_mutations=[])
        )
    adapter.write_text(
        f"import sys\nsys.stderr.write('PRIVATE')\nsys.stdout.write({payload!r})\n"
    )
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools/check_installer.py"),
            "--json",
            "--case",
            name,
            sys.executable,
            str(adapter),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == int(error is not None), result.stderr
    assert result.stderr == ""
    assert "PRIVATE" not in result.stdout
    assert json.loads(result.stdout) == {
        "total": 1,
        "passed": int(error is None),
        "cases": [{"id": name, "passed": error is None, "error": error}],
    }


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
        observation: dict[str, object] = {
            "exit": 0,
            "core": True,
            "plugins": [],
            "inventory": {},
            "unexpected_mutations": [],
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


def observe(
    tmp_path: Path, name: str, payload: str, *options: str
) -> subprocess.CompletedProcess[str]:
    adapter = tmp_path / "fixture.py"
    adapter.write_text(f"import sys\nsys.stdout.write({payload!r})\n")
    return subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools/check_installer.py"),
            *options,
            "--case",
            name,
            sys.executable,
            str(adapter),
        ],
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    "name", ["persist-none", "persist-devin,pi", "saved-exclusion"]
)
def test_rediscover_requires_all_hosts_on_next_default(
    tmp_path: Path, name: str
) -> None:
    cases = examples()
    old = dict(cases[name]["expect"], protected_changes=[], unexpected_mutations=[])
    fresh = cases["fresh"]["expect"]
    new = {**old, "next": fresh} if "next" in old else {**old, **fresh}
    for observed, default, rediscover in [(old, 0, 1), (new, 1, 0)]:
        payload = json.dumps(observed)
        assert observe(tmp_path, name, payload).returncode == default
        result = observe(tmp_path, name, payload, "--rediscover")
        assert result.returncode == rediscover, result.stderr


@pytest.mark.parametrize("nested", [False, True])
def test_duplicate_keys_fail(tmp_path: Path, nested: bool) -> None:
    name = "mixed"
    record: dict[str, object] = {
        **examples()[name]["expect"],
        "protected_changes": [],
        "unexpected_mutations": [],
    }
    payload = json.dumps(record)
    assert observe(tmp_path, name, payload).returncode == 0
    key = '"claude": "blocked"' if nested else '"exit": 0'
    assert key in payload
    duplicate = payload.replace(key, f"{key}, {key}", 1)
    assert observe(tmp_path, name, duplicate).returncode == 1


@pytest.mark.parametrize(
    ("name", "field", "invalid"),
    [
        ("explicit-none", "inventory", {"pi": {}}),
        ("explicit-none", "unexpected_mutations", ["claude"]),
        ("verification-failed", "fault_reached", None),
        ("interrupt", "prior_mutation", None),
        ("persist-none", "next", {"plugins": ["claude"]}),
    ],
)
def test_unexpected_effects_fail(
    tmp_path: Path, name: str, field: str, invalid: object
) -> None:
    record: dict[str, object] = {
        **examples()[name]["expect"],
        "protected_changes": [],
        "unexpected_mutations": [],
    }
    assert observe(tmp_path, name, json.dumps(record)).returncode == 0
    record[field] = invalid
    result = observe(tmp_path, name, json.dumps(record))
    assert result.returncode == 1
    assert result.stderr == f"{name}: mismatch: {field}\n"


@pytest.mark.parametrize(
    ("host", "field", "invalid"),
    [
        ("claude", "channel", "ssh"),
        ("devin", "scope", "cloud"),
        ("opencode", "components", ["server"]),
        ("pi", "package", "pi-tools"),
        ("pi", "version", "2.3.3"),
    ],
)
def test_native_mismatch_fails(
    tmp_path: Path, host: str, field: str, invalid: object
) -> None:
    name = f"explicit-{host}"
    record = examples()[name]["expect"]
    record.update(protected_changes=[], unexpected_mutations=[])
    record["inventory"][host][field] = invalid
    result = observe(tmp_path, name, json.dumps(record))
    assert result.returncode == 1
    assert result.stderr == f"{name}: mismatch: inventory\n"
