"""Exercise the ratchet gates in make check and the Ratchet workflow."""

from __future__ import annotations

import json
import os
import subprocess
import textwrap
import tomllib
from fnmatch import fnmatchcase
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/ratchet.yml"
STEP = "Design ratchet"
PR_STEP = "Ratchets (PR, merge-base compare)"
PUSH_STEP = "Ratchets (main, post-merge tripwire)"


def test_full_report_includes_non_gating_design_scan() -> None:
    report = (
        (ROOT / "Makefile")
        .read_text()
        .split("\nreport:", 1)[1]
        .split("\nformat:", 1)[0]
    )
    assert '\t-uv run oo-ratchet design list "$(SRC)"\n' in report
    assert "\t-uv run oo-ratchet oo show --per-file $(SRC)\n" in report


@pytest.mark.parametrize(
    ("module", "expected"),
    [
        ("punt_kit", "domain"),
        ("punt_kit.__main__", "entry"),
        ("punt_kit.audit", "entry"),
        ("punt_kit.audit_github", "adapters"),
        ("punt_kit.audit_permissions", "application"),
        ("punt_kit.detect", "adapters"),
        ("punt_kit.permission_rules", "domain"),
        ("punt_kit.release", "application"),
        ("punt_kit.phases.phase11_checks", "application"),
        ("punt_kit.phases.shared.ops", "domain"),
        ("punt_kit.phases.shared.command_runner", "adapters"),
        ("punt_kit.phases.shared.hook_firing", "domain"),
        ("punt_kit.phases.shared.git_listing", "domain"),
        ("punt_kit.phases.shared.module_version", "domain"),
        ("punt_kit.phases.shared.wheel_contents", "adapters"),
        ("punt_kit.phases.shared.wheel_probe", "adapters"),
        ("punt_kit.phases.shared.changelog_parser", "domain"),
        ("punt_kit.phases.shared.text_file", "adapters"),
        ("punt_kit.phases.shared.pipeline", "application"),
        ("punt_kit.undeclared", None),
    ],
)
def test_design_layer_boundaries(
    module: str,
    expected: str | None,  # None means the module matches no layer.
) -> None:
    layers = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["oo-ratchet"][
        "layers"
    ]
    actual = next(
        (
            layer
            for layer, patterns in layers.items()
            if any(fnmatchcase(module, pattern) for pattern in patterns)
        ),
        None,
    )
    assert actual == expected


def workflow_step(name: str) -> str:
    """Extract one step, excluding YAML comments and later steps."""
    source = "\n".join(
        line
        for line in WORKFLOW.read_text().splitlines()
        if not line.lstrip().startswith("#")
    )
    return source.split(f"      - name: {name}\n", 1)[1].split("\n      - ", 1)[0]


def shadow_step() -> str:
    """Extract the design reporting step."""
    return workflow_step(STEP)


def ratchet_targets() -> tuple[str, ...]:
    """Return every Makefile check-* target whose recipe runs oo-ratchet."""
    lines = (ROOT / "Makefile").read_text().splitlines()
    return tuple(
        line.split(":", 1)[0]
        for line, recipe in zip(lines, [*lines[1:], ""], strict=True)
        if line.startswith("check-") and "oo-ratchet" in recipe
    )


GATES = (
    "check-oo",
    "check-coupling",
    "check-suppressions",
    "check-layers",
    "check-design",
    "check-goal",
)


def test_check_depends_on_every_ratchet_target() -> None:
    assert set(ratchet_targets()) == set(GATES)
    check = next(
        line
        for line in (ROOT / "Makefile").read_text().splitlines()
        if line.startswith("check:")
    )
    prerequisites = check.split(":", 1)[1].split("##", 1)[0].split()
    assert set(GATES) <= set(prerequisites)


@pytest.mark.parametrize("target", GATES)
@pytest.mark.parametrize("status", [0, 1, 2])
def test_gate_target_returns_the_scanner_verdict(
    tmp_path: Path, target: str, status: int
) -> None:
    """A failing scanner fails the target; nothing swallows its status."""
    env = mock_design_scanner(tmp_path, status, "verdict\n")
    result = subprocess.run(
        ["make", target],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert (result.returncode == 0) == (status == 0), result.stdout + result.stderr
    gate = target.removeprefix("check-")
    assert (tmp_path / "argv.txt").read_text().split()[0] == gate


def test_layers_goal_is_enforced_at_the_measured_count() -> None:
    """The layers allowance equals today's count, so it fails any new crossing.

    oo-ratchet only warns when an allowance rises, so this test is what keeps
    one from rising, and what makes a commit that retires a crossing lower it.
    """
    result = subprocess.run(
        ["uv", "run", "oo-ratchet", "goal", "show", "src/punt_kit/", "--json"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    targets = json.loads(result.stdout)["targets"]
    layers = next(target for target in targets if target["check"] == "layers")
    assert layers["mode"] == "enforce"
    assert layers["allow"] == layers["count"]


BEFORE = "fedcba9876543210fedcba9876543210fedcba98"


def fake_tools(tmp_path: Path, failing: str) -> dict[str, str]:
    """Put a recording make and a stub git first on PATH."""
    make = tmp_path / "make"
    make.write_text(
        '#!/bin/sh\nprintf "%s\\n" "$*" >> "$MAKE_LOG"\n'
        '[ "$1" = "$FAILING_TARGET" ] && exit 1\nexit 0\n'
    )
    make.chmod(0o755)
    git = tmp_path / "git"
    git.write_text(
        '#!/bin/sh\n[ "$1" = merge-base ] && echo 0123abcd\n'
        '[ "$1" = cat-file ] && exit "$CAT_FILE_STATUS"\nexit 0\n'
    )
    git.chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
        "MAKE_LOG": str(tmp_path / "make.txt"),
        "FAILING_TARGET": failing,
        "HEAD_REF": "feature",
        "BASE_REF": "main",
        "BEFORE": BEFORE,
        "CAT_FILE_STATUS": "1",
    }
    env.pop("MAKEFLAGS", None)
    return env


@pytest.mark.parametrize(
    ("step", "condition", "base", "expected"),
    [
        (
            PR_STEP,
            "if: github.event_name == 'pull_request'",
            "0123abcd",
            {
                "check-oo": "OO_BASE=--base-ref {b} --require-base",
                "check-coupling": "COUPLING_BASE=--base-ref {b} --require-base",
                "check-suppressions": (
                    "SUPPRESSION_BASE=--base-ref {b} --require-base"
                ),
                "check-layers": "LAYERS_BASE=--base-ref {b} --require-base",
                "check-goal": "GOAL_BASE=--base-ref {b}",
            },
        ),
        (
            PUSH_STEP,
            "if: github.event_name == 'push'",
            "HEAD~1",
            {
                "check-oo": (
                    "OO_BASE=--base-ref {b} --require-base"
                    " --allow-no-improvement --tripwire"
                ),
                "check-coupling": (
                    "COUPLING_BASE=--base-ref {b} --require-base --tripwire"
                ),
                "check-suppressions": (
                    "SUPPRESSION_BASE=--base-ref {b} --require-base --tripwire"
                ),
                "check-layers": "LAYERS_BASE=--base-ref {b} --require-base --tripwire",
                "check-design": "DESIGN_BASE={b}",
                "check-goal": "GOAL_BASE=--base-ref {b}",
            },
        ),
    ],
)
@pytest.mark.parametrize("failing", ["none", "check-oo", "check-goal"])
def test_ratchet_step_runs_every_gate_and_fails_on_any(
    tmp_path: Path,
    step: str,
    condition: str,
    base: str,
    expected: dict[str, str],
    failing: str,
) -> None:
    """Every gate runs even after one fails, and any failure fails the step."""
    body = workflow_step(step)
    assert f"        {condition}\n" in body
    assert "continue-on-error" not in body
    script = tmp_path / "step.sh"
    script.write_text(textwrap.dedent(body.split("run: |\n", 1)[1]))
    result = subprocess.run(
        ["/bin/bash", "--noprofile", "--norc", "-e", str(script)],
        cwd=tmp_path,
        env=fake_tools(tmp_path, failing),
        capture_output=True,
        text=True,
        check=False,
    )
    assert (result.returncode == 0) == (failing == "none"), (
        result.stdout + result.stderr
    )
    calls = (tmp_path / "make.txt").read_text().splitlines()
    assert calls == [
        f"{target} {argument.format(b=base)}" for target, argument in expected.items()
    ]


@pytest.mark.parametrize("reachable", [True, False])
def test_push_step_compares_the_pre_push_tip_or_warns(
    tmp_path: Path, reachable: bool
) -> None:
    script = tmp_path / "step.sh"
    script.write_text(textwrap.dedent(workflow_step(PUSH_STEP).split("run: |\n", 1)[1]))
    env = {
        **fake_tools(tmp_path, "none"),
        "CAT_FILE_STATUS": "0" if reachable else "1",
    }
    result = subprocess.run(
        ["/bin/bash", "--noprofile", "--norc", "-e", str(script)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    calls = (tmp_path / "make.txt").read_text()
    if reachable:
        assert "::warning::" not in result.stdout
        assert f"--base-ref {BEFORE} " in calls
        assert "HEAD~1" not in calls
    else:
        assert "::warning::" in result.stdout
        assert "HEAD~1" in result.stdout
        assert BEFORE not in calls


def test_shadow_is_a_pr_gate() -> None:
    source = WORKFLOW.read_text()
    assert source.index("- name: Ratchets (PR") < source.index(f"- name: {STEP}")
    step = shadow_step()
    assert "if: ${{ !cancelled() && github.event_name == 'pull_request' }}" in step
    assert "continue-on-error" not in step
    assert "        shell: bash\n" in step
    assert "DESIGN_BASE: origin/${{ github.base_ref }}" in step
    assert "${{" not in step.split("run: |\n", 1)[1]
    assert "DESIGN_BASE ?= origin/main" in (ROOT / "Makefile").read_text()


def mock_design_scanner(tmp_path: Path, status: int, output: str) -> dict[str, str]:
    """Run the actual make target with a controlled scanner response."""
    uv = tmp_path / "uv"
    uv.write_text('#!/bin/sh\nshift\nexec "$@"\n')
    uv.chmod(0o755)
    scanner = tmp_path / "oo-ratchet"
    scanner.write_text(
        '#!/bin/sh\nprintf "%s\\n" "$*" > "$ARGV_LOG"\n'
        'printf "%s" "$SHADOW_OUTPUT"\nprintf "scanner diagnostic\\n" >&2\n'
        'exit "$SHADOW_STATUS"\n'
    )
    scanner.chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
        "ARGV_LOG": str(tmp_path / "argv.txt"),
        "SHADOW_OUTPUT": output,
        "SHADOW_STATUS": str(status),
    }
    env.pop("MAKEFLAGS", None)
    return env


@pytest.mark.parametrize(
    ("status", "output", "passes"),
    [
        (0, "neutral (base-ref; advisory)\n", True),
        (1, "would-fail: tier1 (base-ref; enforced)\n", False),
        (2, "FAIL: invalid reference\n", False),
    ],
)
def test_check_gates_design_verdicts(
    tmp_path: Path, status: int, output: str, passes: bool
) -> None:
    env = mock_design_scanner(tmp_path, status, output)
    env.pop("DESIGN_BASE", None)
    # Isolate design so this test can invoke check without running pytest again.
    unrelated = (
        "lint",
        "type",
        "test",
        "check-oo",
        "check-coupling",
        "check-suppressions",
        "check-layers",
        "check-goal",
    )
    result = subprocess.run(
        ["make", *(f"--old-file={target}" for target in unrelated), "check"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert (result.returncode == 0) == passes, result.stdout + result.stderr
    assert (tmp_path / "argv.txt").read_text().strip() == (
        "design check src/punt_kit/ --base-ref origin/main"
    )


@pytest.mark.parametrize(
    ("status", "output", "passes"),
    [
        (0, "neutral (base-ref; advisory)\n", True),
        (0, "good-deed (base-ref; advisory)\n", True),
        (1, "would-fail: tier0 (base-ref; enforced)\n", False),
        (1, "would-fail: tier1 (base-ref; enforced)\n", False),
        (2, "FAIL: invalid reference\n", False),
        (2, "neutral (base-ref; advisory)\n", False),
    ],
)
@pytest.mark.parametrize(
    "base",
    [
        "origin/other-base",
        "origin/`printf${IFS}injected`",
        "origin/$(printf${IFS}injected)",
    ],
)
@pytest.mark.parametrize("pipefail", [True, False])
def test_shadow_publishes_reports_and_gates_verdicts(
    tmp_path: Path, status: int, output: str, passes: bool, base: str, pipefail: bool
) -> None:
    summary = tmp_path / "summary.md"
    summary.write_text("Earlier step\n")
    env = {
        **mock_design_scanner(tmp_path, status, output),
        "GITHUB_STEP_SUMMARY": str(summary),
        "DESIGN_BASE": base,
    }
    script = textwrap.dedent(shadow_step().split("run: |\n", 1)[1])
    script_file = tmp_path / "step.sh"
    script_file.write_text(script)
    result = subprocess.run(
        [
            "/bin/bash",
            "--noprofile",
            "--norc",
            "-e",
            *(["-o", "pipefail"] if pipefail else []),
            str(script_file),
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert (result.returncode == 0) == (passes or not pipefail), (
        result.stdout + result.stderr
    )
    assert (tmp_path / "argv.txt").read_text().strip() == (
        f"design check src/punt_kit/ --base-ref {base}"
    )
    report = summary.read_text()
    assert report.startswith(f"Earlier step\n### {STEP}")
    assert report == "Earlier step\n" + result.stdout
    assert report.endswith("```\n")
    assert output in report
    assert "scanner diagnostic\n" in report


def test_check_design_runs_the_pinned_scanner() -> None:
    """The target's arguments are ones the pinned oo-ratchet accepts."""
    env = {**os.environ, "DESIGN_BASE": "HEAD"}
    env.pop("MAKEFLAGS", None)
    result = subprocess.run(
        ["make", "check-design"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    output = result.stdout + result.stderr
    assert "unrecognized arguments" not in output
    assert result.returncode == 0, output


def test_bare_make_still_lists_targets() -> None:
    result = subprocess.run(
        ["make", "-n"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "oo-ratchet design" not in result.stdout
    assert "grep -E" in result.stdout
