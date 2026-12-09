"""Tests for audit command."""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest

from punt_kit import audit
from punt_kit.audit import run_audit
from punt_kit.audit_guide import GuideAudit
from punt_kit.audit_install_sh import InstallScriptAudit
from punt_kit.audit_markdown_lint import MarkdownLintAudit
from punt_kit.audit_readme_pins import ReadmePinAudit
from punt_kit.audit_report import AuditOptions
from punt_kit.audit_verdict import FAIL, INFO, PASS
from punt_kit.detect import detect
from punt_kit.errors import CommandFailure
from punt_kit.init import build_standard_deny_rules, build_standard_permissions
from tests.helpers import (
    deposit_punt_guide as _deposit_punt_guide,
)
from tests.helpers import (
    make_compliant_hybrid as _make_compliant_hybrid,
)
from tests.helpers import (
    make_compliant_python as _make_compliant_python,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_kit.detected_project import ProjectInfo

_REPO_ROOT = Path(__file__).resolve().parent.parent


def test_audit_docs_project(tmp_path: Path) -> None:
    """Audit exits non-zero for docs project missing docs.yml."""
    (tmp_path / "README.md").write_text("# Test")

    with pytest.raises(SystemExit, match="1"):
        run_audit(str(tmp_path))


def test_audit_python_project_reports_failures(tmp_path: Path) -> None:
    """Audit exits non-zero for Python project missing configs."""
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "test"\n')

    with pytest.raises(SystemExit, match="1"):
        run_audit(str(tmp_path))


def test_audit_compliant_project_passes(tmp_path: Path) -> None:
    """Audit exits cleanly for a fully compliant project."""
    _make_compliant_python(tmp_path)

    run_audit(str(tmp_path))


_GUIDE_LABEL = "Linear workflow guide imported"


def test_audit_passes_the_linear_guide_check_when_deposited_and_imported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _make_compliant_python(tmp_path)

    run_audit(str(tmp_path))

    assert f"✓ {_GUIDE_LABEL}" in capsys.readouterr().out


def test_audit_fails_the_linear_guide_check_when_the_guide_is_missing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _make_compliant_python(tmp_path)
    (tmp_path / ".punt-labs" / "punt" / "CLAUDE.md").unlink()

    with pytest.raises(SystemExit):
        run_audit(str(tmp_path))

    out = capsys.readouterr().out
    assert f"✗ {_GUIDE_LABEL}" in out
    assert "Missing .punt-labs/punt/CLAUDE.md" in out


def test_audit_does_not_flag_a_dormant_punt(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _make_compliant_python(tmp_path)
    (tmp_path / ".punt-labs" / "punt" / "enabled").unlink(missing_ok=True)
    (tmp_path / "CLAUDE.md").write_text("# Agent Instructions\n")

    run_audit(str(tmp_path))

    assert f"✗ {_GUIDE_LABEL}" not in capsys.readouterr().out


def test_audit_does_not_treat_a_directory_as_the_enabled_marker(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _make_compliant_python(tmp_path)
    marker = tmp_path / ".punt-labs" / "punt" / "enabled"
    marker.unlink()
    marker.mkdir()
    (tmp_path / "CLAUDE.md").write_text("# Agent Instructions\n")

    run_audit(str(tmp_path))

    assert f"✗ {_GUIDE_LABEL}" not in capsys.readouterr().out


def test_audit_fails_an_import_left_behind_when_punt_is_not_enabled(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _make_compliant_python(tmp_path)
    (tmp_path / ".punt-labs" / "punt" / "enabled").unlink(missing_ok=True)

    with pytest.raises(SystemExit):
        run_audit(str(tmp_path))

    out = capsys.readouterr().out
    assert f"✗ {_GUIDE_LABEL}" in out
    assert "punt is not enabled" in out


def test_audit_fails_the_linear_guide_check_when_claude_md_omits_the_import(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _make_compliant_python(tmp_path)
    (tmp_path / "CLAUDE.md").write_text("# Agent Instructions\n")

    with pytest.raises(SystemExit):
        run_audit(str(tmp_path))

    out = capsys.readouterr().out
    assert f"✗ {_GUIDE_LABEL}" in out
    assert "does not import @.punt-labs/punt/CLAUDE.md" in out


def test_guide_audit_checks_both_scopes_and_non_punt_tools(tmp_path: Path) -> None:
    shared = tmp_path / ".punt-labs/fake-tool"
    personal = tmp_path / ".punt-labs/local/fake-tool"
    personal.mkdir(parents=True)
    shared.mkdir()
    (shared / "opt-out").touch()
    (shared / "enabled").touch()
    (personal / "enabled").touch()
    (personal / "CLAUDE.md").touch()
    line = "@.punt-labs/fake-tool/CLAUDE.md"
    (tmp_path / "CLAUDE.md").write_text(f"{line}\n{line}\n")
    failures = [
        detail
        for verdict, _, detail in GuideAudit(detect(tmp_path)).findings()
        if verdict == FAIL
    ]
    assert any("Duplicate" in detail for detail in failures)
    assert any("Missing .punt-labs/fake-tool/" in detail for detail in failures)
    assert any("opt-out conflicts" in detail for detail in failures)
    assert any("not installed on PATH" in detail for detail in failures)
    assert any("CLAUDE.local.md does not import" in detail for detail in failures)


def test_guide_audit_recognizes_beadle_email_installation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    guide = tmp_path / ".punt-labs/beadle"
    guide.mkdir(parents=True)
    (guide / "enabled").touch()
    (guide / "CLAUDE.md").touch()
    (tmp_path / "CLAUDE.md").write_text("@.punt-labs/beadle/CLAUDE.md\n")
    binary = tmp_path / "beadle-email"
    binary.touch(mode=0o755)
    monkeypatch.setenv("PATH", str(tmp_path))

    assert (PASS, "beadle project guide", ".punt-labs/beadle/CLAUDE.md") in GuideAudit(
        detect(tmp_path)
    ).findings()


def test_guide_audit_rejects_native_beadle_grant_under_opt_out(tmp_path: Path) -> None:
    beadle = tmp_path / ".punt-labs/beadle"
    beadle.mkdir(parents=True)
    (beadle / "opt-out").touch()
    settings = tmp_path / ".claude/settings.json"
    settings.parent.mkdir()
    settings.write_text(
        json.dumps({"permissions": {"allow": ["mcp__beadle-email__*"]}})
    )

    assert any(
        verdict == FAIL and "opt-out conflicts" in detail
        for verdict, _, detail in GuideAudit(detect(tmp_path)).findings()
    )


def test_audit_fix_creates_markdownlint(tmp_path: Path) -> None:
    """--fix creates missing markdownlint config files."""
    _make_compliant_python(tmp_path)
    # Remove markdownlint files to test fix
    (tmp_path / ".markdownlint.jsonc").unlink()
    (tmp_path / ".markdownlint-cli2.jsonc").unlink()

    run_audit(str(tmp_path), options=AuditOptions(fix=True))

    assert (tmp_path / ".markdownlint.jsonc").exists()
    content = (tmp_path / ".markdownlint.jsonc").read_text()
    assert "MD013" in content

    assert (tmp_path / ".markdownlint-cli2.jsonc").exists()
    cli2_content = (tmp_path / ".markdownlint-cli2.jsonc").read_text()
    assert ".beads/" not in cli2_content


def test_audit_fix_creates_py_typed(tmp_path: Path) -> None:
    """--fix creates missing py.typed marker."""
    _make_compliant_python(tmp_path)
    py_typed = tmp_path / "src" / "test_pkg" / "py.typed"
    py_typed.unlink()

    run_audit(str(tmp_path), options=AuditOptions(fix=True))

    assert py_typed.exists()


def test_audit_fix_creates_changelog(tmp_path: Path) -> None:
    """--fix creates missing CHANGELOG.md with skeleton content."""
    _make_compliant_python(tmp_path)
    (tmp_path / "CHANGELOG.md").unlink()

    run_audit(str(tmp_path), options=AuditOptions(fix=True))

    changelog = tmp_path / "CHANGELOG.md"
    assert changelog.exists()
    content = changelog.read_text()
    assert "Changelog" in content
    assert "Keep a Changelog" in content


def test_audit_without_fix_fails_on_missing_files(tmp_path: Path) -> None:
    """Audit without --fix reports failures for missing files."""
    _make_compliant_python(tmp_path)
    (tmp_path / ".markdownlint.jsonc").unlink()

    with pytest.raises(SystemExit, match="1"):
        run_audit(str(tmp_path))


def test_audit_fix_idempotent(tmp_path: Path) -> None:
    """Running audit --fix twice produces the same result."""
    _make_compliant_python(tmp_path)
    (tmp_path / ".markdownlint.jsonc").unlink()
    (tmp_path / ".markdownlint-cli2.jsonc").unlink()

    run_audit(str(tmp_path), options=AuditOptions(fix=True))
    first_ml = (tmp_path / ".markdownlint.jsonc").read_text()

    run_audit(str(tmp_path))  # Second run without fix — should pass
    second_ml = (tmp_path / ".markdownlint.jsonc").read_text()

    assert first_ml == second_ml


def test_audit_fix_does_not_overwrite_existing(tmp_path: Path) -> None:
    """--fix does not overwrite existing config files."""
    _make_compliant_python(tmp_path)
    custom = '{"MD013": true}\n'
    (tmp_path / ".markdownlint.jsonc").write_text(custom)

    run_audit(str(tmp_path), options=AuditOptions(fix=True))

    assert (tmp_path / ".markdownlint.jsonc").read_text() == custom


def test_audit_non_python_skips_python_checks(tmp_path: Path) -> None:
    """Audit for non-Python project skips Python-specific checks."""
    (tmp_path / "package.json").write_text('{"name": "test"}')
    _deposit_punt_guide(tmp_path)
    (tmp_path / "CHANGELOG.md").write_text("# Changelog\n")
    (tmp_path / "Makefile").write_text(
        ".PHONY: help test lint check format\n\n"
        "help: ## Show targets\n"
        "\t@echo help\n\n"
        "test: ## Run tests\n"
        "\tnpx jest\n\n"
        "lint: ## Lint\n"
        "\tnpx eslint .\n\n"
        "check: lint test ## All gates\n\n"
        "format: ## Format\n"
        "\tnpx prettier --write .\n"
    )
    (tmp_path / ".markdownlint.jsonc").write_text("{}\n")
    (tmp_path / ".markdownlint-cli2.jsonc").write_text("{}\n")
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "lint.yml").write_text("name: Lint\n")
    (workflows / "docs.yml").write_text("name: Docs\n")
    claude_dir = tmp_path / ".claude"
    claude_dir.mkdir()
    info = detect(tmp_path)
    (claude_dir / "settings.json").write_text(
        json.dumps(
            {
                "permissions": {
                    "allow": build_standard_permissions(info),
                    "deny": build_standard_deny_rules(),
                }
            },
            indent=2,
        )
        + "\n"
    )

    # Should pass — no Python-specific checks apply
    run_audit(str(tmp_path))


# --- Permission check tests ---


def test_audit_fails_without_settings_json(tmp_path: Path) -> None:
    """Audit fails when .claude/settings.json is missing."""
    _make_compliant_python(tmp_path)
    (tmp_path / ".claude" / "settings.json").unlink()

    with pytest.raises(SystemExit, match="1"):
        run_audit(str(tmp_path))


def test_audit_fails_with_missing_permissions(tmp_path: Path) -> None:
    """Audit fails when settings.json is missing standard permissions."""
    _make_compliant_python(tmp_path)
    # Overwrite with incomplete permissions
    (tmp_path / ".claude" / "settings.json").write_text(
        json.dumps({"permissions": {"allow": ["Bash(git:*)"]}}, indent=2) + "\n"
    )

    with pytest.raises(SystemExit, match="1"):
        run_audit(str(tmp_path))


def test_audit_passes_with_extra_permissions(tmp_path: Path) -> None:
    """Audit passes when settings.json has extra permissions beyond standard."""
    _make_compliant_python(tmp_path)
    data = json.loads((tmp_path / ".claude" / "settings.json").read_text())
    data["permissions"]["allow"].append("Bash(custom:*)")
    (tmp_path / ".claude" / "settings.json").write_text(
        json.dumps(data, indent=2) + "\n"
    )

    # Should still pass — extra permissions are fine
    run_audit(str(tmp_path))


# --- Plugin dev-command tests ---


def _make_compliant_plugin(tmp_path: Path, *, subdir: bool = False) -> Path:
    """Create a compliant plugin fixture and return its plugin root.

    If subdir is set, put the plugin surface under plugin/.
    """
    plugin_root = tmp_path / "plugin" if subdir else tmp_path
    (tmp_path / "README.md").write_text("# Test Plugin\n")
    _deposit_punt_guide(tmp_path)
    (tmp_path / "CHANGELOG.md").write_text("# Changelog\n")
    (tmp_path / ".markdownlint.jsonc").write_text("{}\n")
    (tmp_path / ".markdownlint-cli2.jsonc").write_text("{}\n")
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "docs.yml").write_text("name: Docs\n")
    plugin_dir = plugin_root / ".claude-plugin"
    plugin_dir.mkdir(parents=True)
    (plugin_dir / "plugin.json").write_text(
        json.dumps(
            {
                "name": "test-dev",
                "description": "Test plugin",
                "version": "1.0.0",
                "author": {"name": "Punt Labs", "email": "hello@punt-labs.com"},
            },
            indent=2,
        )
        + "\n"
    )
    claude_dir = tmp_path / ".claude"
    claude_dir.mkdir()
    info = detect(tmp_path)
    (claude_dir / "settings.json").write_text(
        json.dumps(
            {
                "permissions": {
                    "allow": build_standard_permissions(info),
                    "deny": build_standard_deny_rules(),
                }
            },
            indent=2,
        )
        + "\n"
    )
    commands_dir = plugin_root / "commands"
    commands_dir.mkdir(parents=True)
    (commands_dir / "audit.md").write_text("---\ndescription: Audit\n---\n")
    (commands_dir / "audit-dev.md").write_text("---\ndescription: Audit dev\n---\n")
    (commands_dir / "init.md").write_text("---\ndescription: Init\n---\n")
    (commands_dir / "init-dev.md").write_text("---\ndescription: Init dev\n---\n")
    scripts_dir = tmp_path / "scripts"
    scripts_dir.mkdir()
    (scripts_dir / "release-plugin.sh").write_text("#!/usr/bin/env bash\n")
    (scripts_dir / "restore-dev-plugin.sh").write_text("#!/usr/bin/env bash\n")
    return plugin_root


@pytest.mark.parametrize("subdir", [False, True])
def test_audit_plugin_dev_isolation_passes(tmp_path: Path, *, subdir: bool) -> None:
    """Audit passes when plugin follows full dev/prod isolation standard."""
    _make_compliant_plugin(tmp_path, subdir=subdir)
    run_audit(str(tmp_path))


@pytest.mark.parametrize("subdir", [False, True])
def test_audit_plugin_fails_missing_dev_command(
    tmp_path: Path, *, subdir: bool
) -> None:
    """Audit fails when a prod command is missing its -dev variant.

    Under the plugin/ layout this only fails if the check globs the plugin
    root. Anchored on the repo root it finds no commands at all and reports
    nothing — a green audit for a broken plugin.
    """
    plugin_root = _make_compliant_plugin(tmp_path, subdir=subdir)
    (plugin_root / "commands" / "init-dev.md").unlink()

    with pytest.raises(SystemExit, match="1"):
        run_audit(str(tmp_path))


@pytest.mark.parametrize("subdir", [False, True])
def test_audit_plugin_fails_missing_dev_suffix(tmp_path: Path, *, subdir: bool) -> None:
    """Audit fails when plugin name lacks -dev suffix."""
    plugin_root = _make_compliant_plugin(tmp_path, subdir=subdir)
    plugin_json = plugin_root / ".claude-plugin" / "plugin.json"
    data = json.loads(plugin_json.read_text())
    data["name"] = "test"  # no -dev suffix
    plugin_json.write_text(json.dumps(data, indent=2) + "\n")

    with pytest.raises(SystemExit, match="1"):
        run_audit(str(tmp_path))


def test_audit_plugin_fails_on_two_manifests(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A manifest left at the repo root after the plugin/ move is a failure.

    Every reader takes the plugin/ copy, so the stale one drifts silently
    until a release swaps a file nobody is looking at.
    """
    _make_compliant_plugin(tmp_path, subdir=True)
    stale = tmp_path / ".claude-plugin"
    stale.mkdir()
    (stale / "plugin.json").write_text('{"name": "test-dev", "version": "1.0.0"}\n')

    with pytest.raises(SystemExit, match="1"):
        run_audit(str(tmp_path))

    out = capsys.readouterr().out
    assert "Exactly one plugin manifest" in out
    assert "plugin/.claude-plugin/plugin.json" in out
    assert ".claude-plugin/plugin.json," in out, "both paths must be named"


def test_audit_hybrid_fails_missing_release_scripts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A hybrid project without the release scripts fails.

    The scripts drive the name swap that the release tag lands on, and a
    hybrid project releases through `punt release run`, which runs them.
    """
    _make_compliant_hybrid(tmp_path)
    (tmp_path / "scripts" / "release-plugin.sh").unlink()
    (tmp_path / "scripts" / "restore-dev-plugin.sh").unlink()

    with pytest.raises(SystemExit, match="1"):
        run_audit(str(tmp_path))

    out = capsys.readouterr().out
    assert "scripts/release-plugin.sh" in out, "must fail on the scripts, not elsewhere"
    assert "scripts/restore-dev-plugin.sh" in out


def test_audit_pure_plugin_without_release_scripts_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A pure plugin without release scripts is compliant and reports the
    manual swap, tag, and restore sequence.
    """
    _make_compliant_plugin(tmp_path)
    (tmp_path / "scripts" / "release-plugin.sh").unlink()
    (tmp_path / "scripts" / "restore-dev-plugin.sh").unlink()
    (tmp_path / "scripts").rmdir()

    run_audit(str(tmp_path))

    out = capsys.readouterr().out
    assert "Release/restore scripts exist" in out
    assert "Pure plugin" in out


def test_audit_plugin_non_plugin_skips_check(tmp_path: Path) -> None:
    """Audit skips dev isolation check for non-plugin projects."""
    _make_compliant_python(tmp_path)
    # No .claude-plugin/ — should not fail on missing dev commands
    run_audit(str(tmp_path))


# --- Hybrid install.sh tests ---


def test_audit_hybrid_install_sh_passes(tmp_path: Path) -> None:
    """Audit passes for compliant hybrid project with install.sh."""
    _make_compliant_hybrid(tmp_path)
    run_audit(str(tmp_path))


def test_audit_hybrid_install_sh_fails_missing(tmp_path: Path) -> None:
    """Audit fails when hybrid project is missing install.sh."""
    _make_compliant_hybrid(tmp_path)
    (tmp_path / "install.sh").unlink()

    with pytest.raises(SystemExit, match="1"):
        run_audit(str(tmp_path))


def test_audit_hybrid_install_sh_fails_no_marketplace_refresh(tmp_path: Path) -> None:
    """Audit fails when install.sh is missing marketplace update step."""
    _make_compliant_hybrid(tmp_path)
    (tmp_path / "install.sh").write_text(
        "#!/bin/sh\nset -eu\n"
        "# SSH fallback\n"
        'git config --global url."https://github.com/".insteadOf "git@github.com:"\n'
        '"$BINARY" doctor\n'
    )

    with pytest.raises(SystemExit, match="1"):
        run_audit(str(tmp_path))


def test_audit_hybrid_install_sh_fails_no_strict_mode(tmp_path: Path) -> None:
    """Audit fails when install.sh is missing set -eu."""
    _make_compliant_hybrid(tmp_path)
    (tmp_path / "install.sh").write_text(
        "#!/bin/sh\n"
        'claude plugin marketplace update "$MARKETPLACE_NAME" 2>/dev/null || true\n'
        'git config --global url."https://github.com/".insteadOf "git@github.com:"\n'
        '"$BINARY" doctor\n'
    )

    with pytest.raises(SystemExit, match="1"):
        run_audit(str(tmp_path))


def test_audit_hybrid_install_sh_fails_no_ssh_fallback(tmp_path: Path) -> None:
    """Audit fails when install.sh is missing SSH/HTTPS fallback."""
    _make_compliant_hybrid(tmp_path)
    (tmp_path / "install.sh").write_text(
        "#!/bin/sh\nset -eu\n"
        'claude plugin marketplace update "$MARKETPLACE_NAME" 2>/dev/null || true\n'
        '"$BINARY" doctor\n'
    )

    with pytest.raises(SystemExit, match="1"):
        run_audit(str(tmp_path))


def test_audit_hybrid_install_sh_fails_no_doctor(tmp_path: Path) -> None:
    """Audit fails when install.sh is missing doctor verification."""
    _make_compliant_hybrid(tmp_path)
    (tmp_path / "install.sh").write_text(
        "#!/bin/sh\nset -eu\n"
        'claude plugin marketplace update "$MARKETPLACE_NAME" 2>/dev/null || true\n'
        'git config --global url."https://github.com/".insteadOf "git@github.com:"\n'
    )

    with pytest.raises(SystemExit, match="1"):
        run_audit(str(tmp_path))


def _install_sh_findings(root: Path) -> list[tuple[str, str, str]]:
    """What the install.sh check reports for the project at ``root``."""
    return InstallScriptAudit(detect(root)).findings()


def test_audit_install_sh_fails_when_doctor_is_only_mentioned(tmp_path: Path) -> None:
    """A comment or a printf naming doctor is not a doctor run.

    The check must find doctor on a command line of its own, invoked on the
    binary, or an installer that merely talks about doctor passes.
    """
    _make_compliant_hybrid(tmp_path)
    (tmp_path / "install.sh").write_text(
        "#!/bin/sh\nset -eu\n"
        'claude plugin marketplace update "$MARKETPLACE_NAME" 2>/dev/null || true\n'
        'git config --global url."https://github.com/".insteadOf "git@github.com:"\n'
        "# verify the install with doctor\n"
        "printf '  test-cli doctor   # re-check installation health\\n'\n"
    )

    findings = _install_sh_findings(tmp_path)

    assert (
        FAIL,
        "install.sh runs doctor",
        'Missing doctor verification step: expected a line running "$BINARY" doctor'
        " or one of: test-cli",
    ) in findings


def _doctor_check_status(tmp_path: Path, line: str) -> str:
    """The doctor finding's status for an installer whose only doctor line is ``line``.

    The fixture project's CLI entry point is ``test-cli``, so that is the bare
    binary name the check may accept.
    """
    _make_compliant_hybrid(tmp_path)
    (tmp_path / "install.sh").write_text(
        "#!/bin/sh\nset -eu\n"
        'claude plugin marketplace update "$MARKETPLACE_NAME" 2>/dev/null || true\n'
        'git config --global url."https://github.com/".insteadOf "git@github.com:"\n'
        f"{line}\n"
    )
    findings = _install_sh_findings(tmp_path)
    return next(
        status for status, label, _ in findings if label == "install.sh runs doctor"
    )


@pytest.mark.parametrize(
    "line",
    [
        '"$BINARY" doctor || true',
        "  test-cli doctor",
        '"$INSTALL_DIR/$BINARY" doctor',
        'if "$BINARY" doctor; then',
    ],
)
def test_audit_accepts_a_doctor_run_on_the_binary(tmp_path: Path, line: str) -> None:
    """A line that invokes the binary's doctor satisfies the check."""
    assert _doctor_check_status(tmp_path, line) == PASS


@pytest.mark.parametrize(
    "line",
    [
        "  echo doctor",
        "  printf doctor",
        "  run doctor",
        "# run doctor",
        "printf 'run test-cli doctor\\n'",
        "  doctor_rc=0",
        '"$BINARY" doctors',
        '"$BINARY" doctor-check',
        "  test-cli doctor-check || true",
    ],
)
def test_audit_rejects_a_line_that_is_not_the_binarys_doctor(
    tmp_path: Path, line: str
) -> None:
    """Only the binary, named or held in a variable, may be the command.

    Any other first word followed by ``doctor`` is a mention, not a run.
    """
    assert _doctor_check_status(tmp_path, line) == FAIL


def test_audit_passes_the_repositorys_own_install_sh_doctor_check() -> None:
    """punt-kit's real install.sh satisfies the doctor check it imposes."""
    findings = _install_sh_findings(_REPO_ROOT)

    assert (PASS, "install.sh runs doctor", "") in findings


_PLUGIN_RULES = ("install.sh refreshes marketplace", "install.sh has SSH fallback")


def _plugin_rule_statuses(tmp_path: Path, line: str) -> dict[str, str]:
    """Plugin-step findings for an installer whose plugin setup is only ``line``.

    The installer has strict mode and runs doctor, but carries no
    ``marketplace update`` and no ``insteadOf`` text of its own.
    """
    _make_compliant_hybrid(tmp_path)
    (tmp_path / "install.sh").write_text(
        f'#!/bin/sh\nset -eu\n{line}\n"$BINARY" doctor\n'
    )
    return {
        label: status
        for status, label, _ in _install_sh_findings(tmp_path)
        if label in _PLUGIN_RULES
    }


@pytest.mark.parametrize(
    "line",
    [
        '"$BINARY" install',
        '"$BINARY" install || plugin_rc=$?',
        '  if "$BINARY" install; then',
        '  if ! "$BINARY" install; then',
        "  test-cli install",
        '"$INSTALL_DIR/$BINARY" install',
        '"${BINARY}" install --scope user',
    ],
)
def test_audit_accepts_plugin_setup_delegated_to_the_cli(
    tmp_path: Path, line: str
) -> None:
    """An installer that runs the CLI's own ``install`` delegates the plugin steps.

    The CLI command does the marketplace refresh and the SSH fallback, so the
    shell script need not repeat them.
    """
    assert _plugin_rule_statuses(tmp_path, line) == dict.fromkeys(_PLUGIN_RULES, PASS)


@pytest.mark.parametrize(
    "line",
    [
        "  echo install",
        "# run test-cli install",
        "printf 'run test-cli install\\n'",
        '"$BINARY" install-hooks',
        '"$BINARY" installer',
        "  uv tool install test-cli",
        '$SUDO install -m 0755 "$tmp" "$INSTALL_DIR/$BINARY"',
        "${SUDO} install -m 755 a b",
        '"$PIPX" install punt-x',
        "$NPM install -g x",
        '"$BINARY" install --help',
        "test-cli install -h",
        '"$BINARY" install --dry-run',
        '"$INSTALL_DIR/$BINARY" install --no-plugin',
        '"$BINARY" install --no-plugin --help',
        '"$BINARY" install --scope user --dry-run',
        '"$BINARY" install --dry-run=1',
        '"$BINARY" install --no-plugin=true',
    ],
)
def test_audit_rejects_a_line_that_is_not_the_clis_install(
    tmp_path: Path, line: str
) -> None:
    """A mention of install, or another command's install, delegates nothing."""
    assert _plugin_rule_statuses(tmp_path, line) == dict.fromkeys(_PLUGIN_RULES, FAIL)


# --- install.sh behavior ---

_FAKE_UV = """#!/bin/sh
case "$1 $2" in
  "tool install") exit 0 ;;
  "python install") exit 0 ;;
  "tool dir")
    if [ "$FAKE_UV_DIR_FAILS" = "1" ]; then
      echo "error: cannot resolve the tool bin directory" >&2
      exit 2
    fi
    if [ "$FAKE_UV_DIR_EMPTY" = "1" ]; then
      printf '\\n'
      exit 0
    fi
    printf '%s\\n' "$FAKE_UV_TOOL_BIN" ;;
  *) echo "fake uv: unexpected $*" >&2; exit 3 ;;
esac
"""

_FAKE_PUNT = """#!/bin/sh
[ "$1" = "doctor" ] || exit 3
echo "doctor from $0"
exit "$FAKE_DOCTOR_RC"
"""

# macOS ships a python3 stub that exits non-zero until the Command Line
# Tools are installed; the installer must treat it as "no Python".
_BROKEN_PYTHON3 = """#!/bin/sh
echo "xcode-select: note: No developer tools were found" >&2
exit 1
"""


def _write_executable(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body)
    path.chmod(0o755)


def _run_install_sh(
    tmp_path: Path,
    *,
    tool_bin: Path,
    doctor_rc: int = 0,
    uv_dir_fails: bool = False,
    uv_dir_empty: bool = False,
    python3_broken: bool = False,
) -> subprocess.CompletedProcess[str]:
    """Run the real install.sh against a fake uv and a fake punt.

    ``tool_bin`` is where the fake uv claims to install tools and where the
    fake punt lives; it is on PATH only if install.sh puts it there. PATH is
    the fake bin directory alone: the installer needs only shell builtins and
    the fakes, and a host ``claude`` or ``python3`` must not leak into the run
    (a real ``claude`` would install the operator's plugin). The scratch HOME
    keeps the operator's real tools out as well.
    """
    fake_bin = tmp_path / "fake-bin"
    _write_executable(fake_bin / "uv", _FAKE_UV)
    _write_executable(tool_bin / "punt", _FAKE_PUNT)
    if python3_broken:
        _write_executable(fake_bin / "python3", _BROKEN_PYTHON3)
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    env = {
        "PATH": str(fake_bin),
        "HOME": str(home),
        "FAKE_UV_TOOL_BIN": str(tool_bin),
        "FAKE_UV_DIR_FAILS": "1" if uv_dir_fails else "0",
        "FAKE_UV_DIR_EMPTY": "1" if uv_dir_empty else "0",
        "FAKE_DOCTOR_RC": str(doctor_rc),
    }
    return subprocess.run(
        ["/bin/sh", str(_REPO_ROOT / "install.sh")],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_install_sh_reports_ready_when_doctor_passes(tmp_path: Path) -> None:
    """A passing doctor ends the install with the ready line."""
    tool_bin = tmp_path / "home" / ".local" / "bin"

    result = _run_install_sh(tmp_path, tool_bin=tool_bin)

    assert result.returncode == 0, result.stdout + result.stderr
    assert f"doctor from {tool_bin / 'punt'}" in result.stdout
    assert "Claude Code not found" in result.stdout, "plugin step must be skipped"
    assert "punt-kit is ready!" in result.stdout
    assert "\n\n\n" not in result.stdout, "one blank line between doctor and ready"


def test_install_sh_installs_python_when_python3_is_a_broken_stub(
    tmp_path: Path,
) -> None:
    """A python3 that exits non-zero means no Python, not a dead installer."""
    tool_bin = tmp_path / "home" / ".local" / "bin"

    result = _run_install_sh(tmp_path, tool_bin=tool_bin, python3_broken=True)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Installing Python 3.13 via uv" in result.stdout
    assert "punt-kit is ready!" in result.stdout


def test_install_sh_warns_instead_of_ready_when_doctor_fails(tmp_path: Path) -> None:
    """A failing doctor is reported, not painted over with the ready line."""
    tool_bin = tmp_path / "home" / ".local" / "bin"

    result = _run_install_sh(tmp_path, tool_bin=tool_bin, doctor_rc=1)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "is ready!" not in result.stdout
    assert "punt installed but doctor" in result.stdout
    assert "punt doctor" in result.stdout, "the rerun command must be named"


def test_install_sh_fails_when_uv_tool_dir_cannot_be_resolved(tmp_path: Path) -> None:
    """The bin directory comes from uv; when uv cannot say, the install fails."""
    tool_bin = tmp_path / "home" / ".local" / "bin"

    result = _run_install_sh(tmp_path, tool_bin=tool_bin, uv_dir_fails=True)

    assert result.returncode == 1, result.stdout + result.stderr
    assert "is ready!" not in result.stdout
    assert "uv tool dir --bin" in result.stdout
    assert "uv self update" in result.stdout, "an old uv lacks --bin; say so"


def test_install_sh_fails_when_uv_tool_dir_prints_nothing(tmp_path: Path) -> None:
    """An empty bin directory would put the current directory first on PATH.

    ``PATH=":$PATH"`` resolves ``punt`` from the cwd, so an empty answer from
    uv is a failure, not a directory.
    """
    tool_bin = tmp_path / "home" / ".local" / "bin"

    result = _run_install_sh(tmp_path, tool_bin=tool_bin, uv_dir_empty=True)

    assert result.returncode == 1, result.stdout + result.stderr
    assert "is ready!" not in result.stdout
    assert "printed nothing" in result.stdout


def test_install_sh_verifies_the_binary_uv_installed_not_a_stale_one(
    tmp_path: Path,
) -> None:
    """uv's tool bin directory goes first on PATH before the binary lookup.

    A stale punt earlier on PATH must not be the one reported or checked, and
    uv's directory is whatever uv reports, not a hard-coded $HOME/.local/bin.
    """
    tool_bin = tmp_path / "uv-tools"
    _write_executable(tmp_path / "fake-bin" / "punt", _FAKE_PUNT)

    result = _run_install_sh(tmp_path, tool_bin=tool_bin)

    assert result.returncode == 0, result.stdout + result.stderr
    assert f"punt {tool_bin / 'punt'}" in result.stdout
    assert f"doctor from {tool_bin / 'punt'}" in result.stdout
    assert str(tmp_path / "fake-bin" / "punt") not in result.stdout


# --- README SHA pin tests ---


def _readme_pin_findings(
    tmp_path: Path,
    readme: str,
    *,
    origin: str | None = "git@github.com:punt-labs/test.git",
) -> list[tuple[str, str, str]]:
    """What the README pin check reports for ``readme`` in a repo with ``origin``."""
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    if origin is not None:
        subprocess.run(
            ["git", "remote", "add", "origin", origin], cwd=tmp_path, check=True
        )
    (tmp_path / "README.md").write_text(readme)
    return ReadmePinAudit(detect(tmp_path)).findings()


def _statuses(findings: list[tuple[str, str, str]]) -> list[str]:
    return [status for status, _label, _detail in findings]


_OWN = "https://raw.githubusercontent.com/punt-labs/test"


def test_audit_readme_sha_pins_pass(tmp_path: Path) -> None:
    """A SHA-pinned install URL for this repository passes."""
    findings = _readme_pin_findings(tmp_path, f"curl -fsSL {_OWN}/abc1234/install.sh\n")

    assert _statuses(findings) == [PASS]


def test_audit_readme_sha_pins_fail_branch(tmp_path: Path) -> None:
    """A branch name instead of a SHA in this repository's install URL fails."""
    findings = _readme_pin_findings(tmp_path, f"curl -fsSL {_OWN}/main/install.sh\n")

    assert _statuses(findings) == [FAIL]
    assert "main" in findings[0][2]


def test_audit_readme_sha_pins_fail_release_tag(tmp_path: Path) -> None:
    findings = _readme_pin_findings(tmp_path, f"curl -fsSL {_OWN}/v1.2.3/install.sh\n")

    assert _statuses(findings) == [FAIL]


def test_audit_readme_sha_pins_ignore_other_repositories(tmp_path: Path) -> None:
    """Another tool's install one-liner is that tool's pin, not this project's."""
    other = "https://raw.githubusercontent.com/punt-labs/vox/main/install.sh"

    assert _readme_pin_findings(tmp_path, f"curl -fsSL {other}\n") == []


def test_audit_readme_sha_pins_fail_an_untrusted_host(tmp_path: Path) -> None:
    findings = _readme_pin_findings(
        tmp_path, "curl -fsSL https://evil.example/punt-labs/test/abc1234/install.sh\n"
    )

    assert _statuses(findings) == [FAIL]


def test_audit_readme_sha_pins_use_the_projects_own_slug(tmp_path: Path) -> None:
    """The URL names ``someone/test``: it is only this project's under that slug."""
    url = "https://raw.githubusercontent.com/someone/test/main/install.sh"

    findings = _readme_pin_findings(
        tmp_path, f"curl -fsSL {url}\n", origin="git@github.com:someone/test.git"
    )

    assert _statuses(findings) == [FAIL]


def test_audit_readme_sha_pins_say_when_there_is_no_slug_to_check_against(
    tmp_path: Path,
) -> None:
    findings = _readme_pin_findings(
        tmp_path, f"curl -fsSL {_OWN}/main/install.sh\n", origin=None
    )

    assert _statuses(findings) == [INFO]
    assert "no remote" in findings[0][2]


# --- Plugin version sync tests ---


def test_audit_plugin_version_sync_passes(tmp_path: Path) -> None:
    """Audit passes when plugin.json and pyproject.toml versions match."""
    _make_compliant_hybrid(tmp_path)
    run_audit(str(tmp_path))


def test_audit_plugin_version_sync_fails(tmp_path: Path) -> None:
    """Audit fails when plugin.json and pyproject.toml versions differ."""
    _make_compliant_hybrid(tmp_path)
    # Mismatch: plugin.json=1.0.0, pyproject.toml=2.0.0
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "test"\nversion = "2.0.0"\n\n'
        "[project.scripts]\ntest-cli = 'test_pkg:main'\n\n"
        "[tool.ruff]\nline-length = 88\n\n"
        "[tool.ruff.lint]\nselect = ['E']\n\n"
        "[tool.mypy]\nstrict = true\n\n"
        '[tool.pyright]\ntypeCheckingMode = "strict"\n\n'
        "[tool.pytest.ini_options]\ntestpaths = ['tests']\n"
    )

    with pytest.raises(SystemExit, match="1"):
        run_audit(str(tmp_path))


def test_audit_fails_missing_makefile(tmp_path: Path) -> None:
    """Audit fails when Makefile is missing."""
    _make_compliant_python(tmp_path)
    (tmp_path / "Makefile").unlink()

    with pytest.raises(SystemExit, match="1"):
        run_audit(str(tmp_path))


def test_audit_fails_missing_makefile_target(tmp_path: Path) -> None:
    """Audit fails when a required Makefile target is missing."""
    _make_compliant_python(tmp_path)
    # Makefile without 'format' target
    (tmp_path / "Makefile").write_text(
        ".PHONY: help test lint type check\n\n"
        "help: ## Show targets\n"
        "\t@echo help\n\n"
        "test: ## Run tests\n"
        "\tuv run pytest\n\n"
        "lint: ## Lint\n"
        "\tuv run ruff check .\n\n"
        "type: ## Type check\n"
        "\tuv run mypy src/\n\n"
        "check: lint type test ## All gates\n"
    )

    with pytest.raises(SystemExit, match="1"):
        run_audit(str(tmp_path))


def test_audit_fails_missing_help_comment(tmp_path: Path) -> None:
    """Audit fails when a required target lacks a ## help comment."""
    _make_compliant_python(tmp_path)
    # 'format' target exists but has no ## comment
    (tmp_path / "Makefile").write_text(
        ".PHONY: help test lint type check format\n\n"
        "help: ## Show targets\n"
        "\t@echo help\n\n"
        "test: ## Run tests\n"
        "\tuv run pytest\n\n"
        "lint: ## Lint\n"
        "\tuv run ruff check .\n\n"
        "type: ## Type check\n"
        "\tuv run mypy src/\n\n"
        "check: lint type test ## All gates\n\n"
        "format:\n"
        "\tuv run ruff format .\n"
    )

    with pytest.raises(SystemExit, match="1"):
        run_audit(str(tmp_path))


# --- Tool-owned permission audit tests ---


def test_audit_passes_without_skill_entries(tmp_path: Path) -> None:
    """Skill() rules are a plugin's enable set; the audit never requires one."""
    _make_compliant_python(tmp_path)
    settings_path = tmp_path / ".claude" / "settings.json"
    data = json.loads(settings_path.read_text())
    assert not any(p.startswith("Skill(") for p in data["permissions"]["allow"])

    # Should not raise SystemExit
    run_audit(str(tmp_path))


def test_audit_passes_with_a_tools_enable_set_present(tmp_path: Path) -> None:
    """A repo where vox is enabled carries its wildcard and skills; still clean."""
    _make_compliant_python(tmp_path)
    _append_rule(tmp_path, "allow", "mcp__plugin_vox_mic__*")
    _append_rule(tmp_path, "allow", "Skill(vox:recap)")

    # Should not raise SystemExit
    run_audit(str(tmp_path))


def test_audit_passes_with_a_native_tool_wildcard(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """quarry's enable writes mcp__quarry__*, the prefix its native server
    registers under; the audit accepts it like any tool-owned entry."""
    _make_compliant_python(tmp_path)
    _append_rule(tmp_path, "allow", "mcp__quarry__*")

    # Should not raise SystemExit
    run_audit(str(tmp_path))

    out = capsys.readouterr().out
    assert "direct-server" not in out
    assert "settings.local.json" not in out


# --- Unmatched path rule tests ---


def _append_rule(tmp_path: Path, tier: str, rule: str) -> None:
    """Add one raw rule to a permission tier in the project's settings.json."""
    settings = tmp_path / ".claude" / "settings.json"
    data = json.loads(settings.read_text())
    perms = data["permissions"]
    perms[tier].append(rule)
    settings.write_text(json.dumps(data, indent=2) + "\n")


def test_audit_flags_dead_deny_rule(tmp_path: Path) -> None:
    """A Write(path) deny rule fails the audit — Claude Code never matches it."""
    _make_compliant_python(tmp_path)
    _append_rule(tmp_path, "deny", "Write(.env)")

    with pytest.raises(SystemExit, match="1"):
        run_audit(str(tmp_path))


def test_audit_flags_dead_allow_rule(tmp_path: Path) -> None:
    """The check covers the allow tier, not just deny."""
    _make_compliant_python(tmp_path)
    _append_rule(tmp_path, "allow", "Glob(src/**)")

    with pytest.raises(SystemExit, match="1"):
        run_audit(str(tmp_path))


def test_audit_passes_on_seeded_permissions(tmp_path: Path) -> None:
    """A settings.json built from the standard rules has nothing unmatched."""
    _make_compliant_python(tmp_path)

    # Should not raise SystemExit
    run_audit(str(tmp_path))


def test_audit_reports_the_dead_rule(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The failure names the offending rule so it can be found and removed."""
    _make_compliant_python(tmp_path)
    _append_rule(tmp_path, "deny", "Write(.env)")

    with pytest.raises(SystemExit):
        run_audit(str(tmp_path))

    assert "unmatched path rules" in capsys.readouterr().out


def test_audit_flags_dead_rule_in_settings_local(tmp_path: Path) -> None:
    """The audit reads the gitignored local file — Claude Code warns on it too."""
    _make_compliant_python(tmp_path)
    (tmp_path / ".claude" / "settings.local.json").write_text(
        json.dumps({"permissions": {"allow": ["Write(/abs/**)"]}})
    )

    with pytest.raises(SystemExit, match="1"):
        run_audit(str(tmp_path))


def test_audit_passes_with_clean_settings_local(tmp_path: Path) -> None:
    """A local file using the live forms does not fail the audit."""
    _make_compliant_python(tmp_path)
    (tmp_path / ".claude" / "settings.local.json").write_text(
        json.dumps({"permissions": {"allow": ["Read(/abs/**)", "Edit(/abs/**)"]}})
    )

    # Should not raise SystemExit
    run_audit(str(tmp_path))


def test_audit_tolerates_malformed_settings_local(tmp_path: Path) -> None:
    """Unparseable local settings do not crash or fail the audit."""
    _make_compliant_python(tmp_path)
    (tmp_path / ".claude" / "settings.local.json").write_text("{not json")

    # Should not raise SystemExit
    run_audit(str(tmp_path))


def test_audit_hint_points_at_init_for_fixable_rules(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A dead rule in a well-formed tier is one punt repo init can remove."""
    _make_compliant_python(tmp_path)
    _append_rule(tmp_path, "deny", "Write(.env)")

    with pytest.raises(SystemExit):
        run_audit(str(tmp_path))

    out = capsys.readouterr().out
    assert "run punt repo init" in out
    assert "hand" not in out


def test_audit_hint_says_hand_edit_for_malformed_tier(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """init skips a tier holding a non-string entry, so don't send the user there."""
    _make_compliant_python(tmp_path)
    settings = tmp_path / ".claude" / "settings.json"
    data = json.loads(settings.read_text())
    data["permissions"]["deny"].extend(["Write(.env)", {"unexpected": "object"}])
    settings.write_text(json.dumps(data, indent=2) + "\n")

    with pytest.raises(SystemExit):
        run_audit(str(tmp_path))

    out = capsys.readouterr().out
    assert "hand" in out


def test_audit_hint_covers_both_kinds(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """With one of each, the hint names init and the hand-edit remainder."""
    _make_compliant_python(tmp_path)
    settings = tmp_path / ".claude" / "settings.json"
    data = json.loads(settings.read_text())
    data["permissions"]["allow"].append("Glob(src/**)")
    data["permissions"]["deny"].extend(["Write(.env)", {"unexpected": "object"}])
    settings.write_text(json.dumps(data, indent=2) + "\n")

    with pytest.raises(SystemExit):
        run_audit(str(tmp_path))

    out = capsys.readouterr().out
    assert "run punt repo init" in out
    assert "hand" in out


def _bom_project(tmp_path: Path, pyproject: str) -> ProjectInfo:
    (tmp_path / "pyproject.toml").write_bytes(("\ufeff" + pyproject).encode())
    return detect(tmp_path)


def test_audit_tool_config_reads_a_pyproject_that_starts_with_a_bom(
    tmp_path: Path,
) -> None:
    info = _bom_project(
        tmp_path,
        '[project]\r\nname = "t"\r\n\r\n[tool.ruff]\r\nline-length = 88\r\n',
    )
    check = cast(
        "Callable[[ProjectInfo], list[tuple[str, str, str]]]",
        vars(audit)["_check_tool_config"],
    )

    findings = check(info)

    assert findings
    assert any(status == PASS for status, _label, _detail in findings)


def test_audit_plugin_version_sync_reads_a_pyproject_that_starts_with_a_bom(
    tmp_path: Path,
) -> None:
    plugin = tmp_path / ".claude-plugin" / "plugin.json"
    plugin.parent.mkdir()
    plugin.write_text('{"name": "t", "version": "0.1.0"}\n')
    info = _bom_project(tmp_path, '[project]\r\nname = "t"\r\nversion = "0.1.0"\r\n')
    check = cast(
        "Callable[[ProjectInfo], list[tuple[str, str, str]]]",
        vars(audit)["_check_plugin_version_sync"],
    )

    assert check(info) == [(PASS, "Plugin version matches pyproject.toml", "v0.1.0")]


def test_audit_reads_a_settings_json_that_starts_with_a_bom(tmp_path: Path) -> None:
    _make_compliant_python(tmp_path)
    settings = tmp_path / ".claude" / "settings.json"
    settings.write_bytes(b"\xef\xbb\xbf" + settings.read_bytes())

    run_audit(str(tmp_path))  # a BOM is not a parse error


def test_audit_fails_naming_the_unparseable_settings_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _make_compliant_python(tmp_path)
    (tmp_path / ".claude" / "settings.json").write_text("{broken")

    with pytest.raises(SystemExit, match="1"):
        run_audit(str(tmp_path))

    out = capsys.readouterr().out
    assert "settings.json is not valid JSON" in out


def test_audit_fails_naming_an_unparseable_plugin_manifest(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    manifest = tmp_path / ".claude-plugin" / "plugin.json"
    manifest.parent.mkdir()
    manifest.write_text("{broken")

    with pytest.raises(SystemExit, match="1"):
        run_audit(str(tmp_path))

    out = capsys.readouterr().out
    assert "plugin.json is not valid JSON" in out


def test_audit_fails_on_an_unreadable_second_manifest(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first = tmp_path / "plugin" / ".claude-plugin" / "plugin.json"
    first.parent.mkdir(parents=True)
    first.write_text('{"version": "1.0.0"}')
    second = tmp_path / ".claude-plugin" / "plugin.json"
    second.parent.mkdir()
    second.write_text("{broken")

    with pytest.raises(SystemExit, match="1"):
        run_audit(str(tmp_path))

    out = capsys.readouterr().out
    assert "Plugin manifest is readable" in out
    assert ".claude-plugin/plugin.json is not valid JSON" in out


def test_audit_says_when_it_cannot_check_settings_local(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _make_compliant_python(tmp_path)
    (tmp_path / ".claude" / "settings.local.json").write_text("{not json")

    run_audit(str(tmp_path))

    assert "settings.local.json could not be checked" in capsys.readouterr().out


def test_audit_fails_naming_a_malformed_pyproject(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "pyproject.toml").write_text("[project\nname=")

    with pytest.raises(SystemExit, match="1"):
        run_audit(str(tmp_path))

    out = " ".join(capsys.readouterr().out.split())
    assert "pyproject.toml is not valid TOML" in out


def test_an_unreadable_manifest_in_a_path_with_markup_is_reported_in_full(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project = tmp_path / "[x][/dim]"
    first = project / "plugin" / ".claude-plugin" / "plugin.json"
    first.parent.mkdir(parents=True)
    first.write_text('{"version": "1.0.0"}')
    second = project / ".claude-plugin" / "plugin.json"
    second.parent.mkdir()
    second.write_text("{broken")

    with pytest.raises(SystemExit, match="1"):
        run_audit(str(project))

    out = " ".join(capsys.readouterr().out.split())
    assert "[x][/dim]/.claude-plugin/plugin.json is not valid JSON" in out


def test_audit_readme_sha_pins_flag_an_uppercase_host_and_file_on_a_branch(
    tmp_path: Path,
) -> None:
    url = "HTTPS://RAW.GITHUBUSERCONTENT.COM/punt-labs/test/main/INSTALL.SH"

    findings = _readme_pin_findings(tmp_path, f"curl -fsSL {url}\n")

    assert _statuses(findings) == [FAIL]


def _markdown_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Build a git repo whose tracked Markdown the lint would check.

    A fake ``npx`` first on ``PATH`` appends its arguments to the returned
    marker file, standing in for markdownlint-cli2 loading the repo's own
    ``.markdownlint-cli2.cjs``: if the marker exists, the audit ran repo code.
    """
    repo = tmp_path / "repo"
    repo.mkdir()
    _make_compliant_python(repo)
    (repo / "notes.md").write_text("# Notes\n")
    (repo / ".markdownlint-cli2.cjs").write_text("module.exports = {};\n")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    marker = tmp_path / "npx-ran"
    _write_executable(tmp_path / "bin" / "npx", f'#!/bin/sh\necho "$@" >> "{marker}"\n')
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:{os.environ['PATH']}")
    return marker


def test_audit_does_not_run_repo_markdown_lint_code_by_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    marker = _markdown_repo(tmp_path, monkeypatch)

    with contextlib.suppress(CommandFailure):
        run_audit(str(tmp_path / "repo"))

    assert not marker.exists()
    assert "--lint-markdown" in capsys.readouterr().out


def test_audit_runs_a_pinned_markdown_lint_when_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    marker = _markdown_repo(tmp_path, monkeypatch)

    with contextlib.suppress(CommandFailure):
        run_audit(str(tmp_path / "repo"), options=AuditOptions(lint_markdown=True))

    args = marker.read_text().split()
    assert "markdownlint-cli2@0.24.2" in args
    assert "notes.md" in args


def _requested_lint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, npx_body: str
) -> list[tuple[str, str, str]]:
    """Run the requested lint on a tracked repo with a fake ``npx`` script."""
    _markdown_repo(tmp_path, monkeypatch)
    _write_executable(tmp_path / "bin" / "npx", npx_body)
    return MarkdownLintAudit(detect(tmp_path / "repo"), run=True).findings()


def test_lint_counts_the_errors_markdownlint_writes_to_stderr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = (
        "#!/bin/sh\n"
        "echo 'Summary: 3 issues in 1 file'\n"
        "echo 'notes.md:1 error MD041/first-line-heading' >&2\n"
        "echo 'notes.md:2 error MD012/no-multiple-blanks' >&2\n"
        "echo 'notes.md:3 error MD047/single-trailing-newline' >&2\n"
        "exit 1\n"
    )

    findings = _requested_lint(tmp_path, monkeypatch, script)

    assert findings[0][0] == FAIL
    assert findings[0][2].startswith("3 error(s)")


def test_lint_reports_a_linter_crash_not_lint_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = (
        "#!/bin/sh\n"
        "echo 'Error: Unable to use configuration file .markdownlint-cli2.jsonc' >&2\n"
        "exit 2\n"
    )

    findings = _requested_lint(tmp_path, monkeypatch, script)

    assert findings == [
        (
            FAIL,
            "Markdown lint ran",
            "markdownlint-cli2 exited 2: "
            "Error: Unable to use configuration file .markdownlint-cli2.jsonc",
        )
    ]


def test_requested_lint_fails_when_npx_cannot_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _markdown_repo(tmp_path, monkeypatch)
    npx = tmp_path / "bin" / "npx"
    npx.chmod(0o644)

    def which(_name: str) -> str:
        return str(npx)

    monkeypatch.setattr("punt_kit.audit_markdown_lint.shutil.which", which)

    findings = MarkdownLintAudit(detect(tmp_path / "repo"), run=True).findings()

    assert findings[0][:2] == (FAIL, "Markdown lint ran")
    assert "Permission denied" in findings[0][2]


def test_requested_lint_fails_when_npx_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _markdown_repo(tmp_path, monkeypatch)

    def which(_name: str) -> None:
        return None

    monkeypatch.setattr("punt_kit.audit_markdown_lint.shutil.which", which)

    findings = MarkdownLintAudit(detect(tmp_path / "repo"), run=True).findings()

    assert findings == [(FAIL, "Markdown lint ran", "npx not found; install Node.js")]


def test_requested_lint_fails_when_the_linter_times_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _markdown_repo(tmp_path, monkeypatch)

    # object: subprocess.run's keyword arguments, which this stand-in ignores.
    def run(args: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if "npx" in Path(args[0]).name:
            raise subprocess.TimeoutExpired(args, 60)
        return subprocess.CompletedProcess(args, 0, stdout="notes.md\0", stderr="")

    def which(_name: str) -> str:
        return "/usr/bin/npx"

    monkeypatch.setattr("punt_kit.audit_markdown_lint.subprocess.run", run)
    monkeypatch.setattr("punt_kit.audit_markdown_lint.shutil.which", which)

    findings = MarkdownLintAudit(detect(tmp_path / "repo"), run=True).findings()

    assert findings == [
        (FAIL, "Markdown lint ran", "markdownlint-cli2 did not finish in 60s")
    ]


def test_requested_lint_fails_when_git_cannot_list_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    (tmp_path / "notes.md").write_text("# Notes\n")

    def which(_name: str) -> str:
        return "/usr/bin/npx"

    monkeypatch.setattr("punt_kit.audit_markdown_lint.shutil.which", which)

    findings = MarkdownLintAudit(detect(tmp_path), run=True).findings()

    assert findings[0][:2] == (FAIL, "Markdown lint ran")
    assert findings[0][2].startswith("git ls-files failed")


@pytest.mark.parametrize(
    ("name", "argument"),
    [
        pytest.param("[draft].md", "\\[draft\\].md", id="kept-escape"),
        pytest.param("C++ (v2).md", "C\\+\\+ \\(v2\\).md", id="plus-and-parens"),
        pytest.param("wow!@#.md", "wow!@#.md", id="mid-name-bang-at-hash"),
        pytest.param("!bang.md", "./!bang.md", id="leading-bang"),
        pytest.param("#hash.md", "./#hash.md", id="leading-hash"),
        pytest.param(":colon.md", "\\:colon.md", id="leading-colon"),
        pytest.param("a{b}.md", ":a{b}.md", id="brace-literal"),
        pytest.param("a\\b.md", ":a\\b.md", id="backslash-literal"),
    ],
)
def test_lint_passes_each_tracked_name_in_the_form_that_lints_only_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, argument: str
) -> None:
    """Each form was checked against the real markdownlint-cli2@0.24.2.

    It keeps a backslash only before ``$ ( ) * + ? [ ] ^`` and turns any
    other into "/", so ``!``, ``@`` and ``#`` mid-name stay bare.
    """
    _markdown_repo(tmp_path, monkeypatch)
    repo = tmp_path / "repo"
    args_file = tmp_path / "npx-args"
    _write_executable(
        tmp_path / "bin" / "npx", f'#!/bin/sh\nprintf \'%s\\n\' "$@" > "{args_file}"\n'
    )
    (repo / name).write_text("# Doc\n")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)

    MarkdownLintAudit(detect(repo), run=True).findings()

    args = args_file.read_text().splitlines()
    assert argument in args
    assert "notes.md" in args


def test_lint_refuses_a_name_whose_braces_the_linter_expands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    marker = _markdown_repo(tmp_path, monkeypatch)
    repo = tmp_path / "repo"
    (repo / "{x,y}.md").write_text("# Doc\n")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)

    findings = MarkdownLintAudit(detect(repo), run=True).findings()

    assert findings[0][:2] == (FAIL, "Markdown lint ran")
    assert "expands a comma inside braces" in findings[0][2]
    assert not marker.exists()


def test_audit_does_not_run_a_command_named_in_the_repo_git_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    marker = _markdown_repo(tmp_path, monkeypatch)
    repo = tmp_path / "repo"
    ran = tmp_path / "fsmonitor-ran"
    _write_executable(tmp_path / "fsmonitor", f'#!/bin/sh\ntouch "{ran}"\nexit 1\n')
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "config",
            "core.fsmonitor",
            str(tmp_path / "fsmonitor"),
        ],
        check=True,
    )

    with contextlib.suppress(CommandFailure):
        run_audit(str(repo), options=AuditOptions(lint_markdown=True))

    assert marker.exists()
    assert not ran.exists()


def test_lint_passes_non_ascii_tracked_paths_unquoted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    marker = _markdown_repo(tmp_path, monkeypatch)
    repo = tmp_path / "repo"
    (repo / "café.md").write_text("# Café\n")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)

    MarkdownLintAudit(detect(repo), run=True).findings()

    assert "café.md" in marker.read_text().split()


def test_lint_reports_an_npx_failure_that_names_no_lint_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = "#!/bin/sh\necho 'npm ERR! 404 Not Found: markdownlint-cli2' >&2\nexit 1\n"

    findings = _requested_lint(tmp_path, monkeypatch, script)

    assert findings == [
        (
            FAIL,
            "Markdown lint ran",
            "markdownlint-cli2 exited 1: npm ERR! 404 Not Found: markdownlint-cli2",
        )
    ]


def test_lint_refuses_a_non_utf8_tracked_name_node_cannot_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    marker = _markdown_repo(tmp_path, monkeypatch)
    repo = tmp_path / "repo"
    blob = subprocess.run(
        ["git", "-C", str(repo), "hash-object", "-w", "--stdin"],
        input=b"# Cafe\n",
        capture_output=True,
        check=True,
    ).stdout.strip()
    subprocess.run(
        ["git", "-C", str(repo), "update-index", "--index-info"],
        input=b"100644 " + blob + b"\tcaf\xe9.md\n",
        check=True,
    )

    findings = MarkdownLintAudit(detect(repo), run=True).findings()

    assert findings[0][:2] == (FAIL, "Markdown lint ran")
    assert "caf\\udce9.md" in findings[0][2]
    assert not marker.exists()


def test_audit_prints_config_table_names_without_escapes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _make_compliant_python(tmp_path)

    with contextlib.suppress(CommandFailure):
        run_audit(str(tmp_path))

    out = capsys.readouterr().out
    assert "✓ Linting configured ([tool.ruff])" in out
    assert "\\[" not in out


def test_lint_reports_an_npm_error_code_line_as_the_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = (
        "#!/bin/sh\n"
        "echo 'npm error code E404' >&2\n"
        "echo 'npm error 404 Not Found - GET https://registry.npmjs.org/x' >&2\n"
        "exit 1\n"
    )

    findings = _requested_lint(tmp_path, monkeypatch, script)

    assert findings == [
        (
            FAIL,
            "Markdown lint ran",
            "markdownlint-cli2 exited 1: npm error code E404",
        )
    ]


def test_lint_skips_a_tracked_file_deleted_from_disk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    marker = _markdown_repo(tmp_path, monkeypatch)
    repo = tmp_path / "repo"
    (repo / "gone.md").write_text("# Gone\n")
    subprocess.run(["git", "-C", str(repo), "add", "gone.md"], check=True)
    (repo / "gone.md").unlink()

    MarkdownLintAudit(detect(repo), run=True).findings()

    args = marker.read_text().split()
    assert "notes.md" in args
    assert "gone.md" not in args


def test_lint_names_a_crash_reported_only_on_stdout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = "#!/bin/sh\necho 'Error: config could not be loaded'\nexit 2\n"

    findings = _requested_lint(tmp_path, monkeypatch, script)

    assert findings == [
        (
            FAIL,
            "Markdown lint ran",
            "markdownlint-cli2 exited 2: Error: config could not be loaded",
        )
    ]
