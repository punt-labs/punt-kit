"""Tests for ``punt enable`` / ``punt disable`` (tool-enable-disable.md §2.10)."""

from __future__ import annotations

import json
import os
import subprocess
from typing import TYPE_CHECKING

import pytest
from typer.testing import CliRunner

from punt_kit.__main__ import app
from punt_kit.audit_verdict import FAIL
from punt_kit.claude_md import ClaudeMdImport
from punt_kit.claude_permissions import PUNT_RULES
from punt_kit.enablement import IMPORT_LINE, PuntEnablement
from punt_kit.enablement_paths import Scope

if TYPE_CHECKING:
    from pathlib import Path

runner = CliRunner()


def _settings(root: Path) -> dict[str, dict[str, list[str]]]:
    data: dict[str, dict[str, list[str]]] = json.loads(
        (root / ".claude" / "settings.json").read_text()
    )
    return data


def _failures(root: Path) -> list[str]:
    result = runner.invoke(app, ["repo", "audit", str(root)])
    return [line for line in result.output.splitlines() if FAIL in line]


@pytest.mark.parametrize("verb", ["enable", "disable"])
@pytest.mark.parametrize("outcome", ["changed", "no-op", "failed"])
def test_toggle_logs_outcome(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, verb: str, outcome: str
) -> None:
    punt = PuntEnablement(tmp_path, Scope.PROJECT)
    if (verb == "disable" and outcome != "no-op") or (
        verb == "enable" and outcome == "no-op"
    ):
        punt.enable()
    if outcome == "failed":
        settings = tmp_path / ".claude" / "settings.json"
        settings.parent.mkdir(exist_ok=True)
        settings.write_text("{private-user-content\n")
    caplog.clear()
    with caplog.at_level("INFO", logger="punt_kit.enablement"):
        report = getattr(punt, verb)()
    records = [r for r in caplog.records if r.name == "punt_kit.enablement"]
    assert len(records) == 1
    message = records[0].getMessage()
    assert f"Punt {verb} outcome={outcome}" in message
    assert bool(report.error) == (outcome == "failed")
    assert f"skill permissions changed={4 if outcome == 'changed' else 0}" in message
    assert f"activation marker changed={outcome == 'changed'}" in message
    assert f"guide import changed={outcome == 'changed'}" in message
    if outcome == "failed":
        assert "reason=permission settings rejected or inaccessible" in message
    assert str(tmp_path) not in message
    assert "private-user-content" not in message
    assert "/" not in message
    assert records[0].exc_info is None


@pytest.mark.parametrize("verb", ["enable", "disable"])
def test_toggle_logs_partial_failure_without_exception_content(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    verb: str,
) -> None:
    punt = PuntEnablement(tmp_path, Scope.PROJECT)
    if verb == "disable":
        punt.enable()

    def fail(*args: object) -> None:
        raise PermissionError(f"private-user-content {tmp_path}")

    if verb == "enable":
        monkeypatch.setattr(PuntEnablement, "_deposit", fail)
    else:
        monkeypatch.setattr(ClaudeMdImport, "prune", fail)
    caplog.clear()
    with caplog.at_level("INFO", logger="punt_kit.enablement"):
        report = getattr(punt, verb)()
    assert report.error
    assert report.changes
    assert f"Punt {verb} outcome=failed; skill permissions changed=4" in caplog.text
    assert "reason=PermissionError" in caplog.text
    assert "private-user-content" not in caplog.text
    assert str(tmp_path) not in caplog.text


@pytest.mark.parametrize("verb", ["enable", "disable"])
def test_toggle_logs_inspection_failure(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    verb: str,
) -> None:
    def fail(*args: object) -> str:
        raise OSError(f"private-user-content {tmp_path}")

    monkeypatch.setattr(PuntEnablement, "_refusal", fail)
    with caplog.at_level("INFO", logger="punt_kit.enablement"), pytest.raises(OSError):
        getattr(PuntEnablement(tmp_path, Scope.PROJECT), verb)()
    assert f"Punt {verb} failed during configuration inspection: OSError" in caplog.text
    assert "private-user-content" not in caplog.text
    assert str(tmp_path) not in caplog.text


class TestEnable:
    def test_deposits_guide_marker_import_and_rules(self, tmp_path: Path) -> None:
        (tmp_path / "CLAUDE.md").write_text("# Repo\n")
        report = PuntEnablement(tmp_path, Scope.PROJECT).enable()
        assert not report.error
        assert (tmp_path / ".punt-labs/punt/CLAUDE.md").read_text().startswith("# ")
        assert (tmp_path / ".punt-labs/punt/enabled").is_file()
        assert (tmp_path / "CLAUDE.md").read_text() == f"# Repo\n{IMPORT_LINE}\n"
        perms = _settings(tmp_path)["permissions"]
        assert perms["allow"] == list(PUNT_RULES["allow"])
        assert perms["ask"] == list(PUNT_RULES["ask"])

    def test_is_idempotent(self, tmp_path: Path) -> None:
        PuntEnablement(tmp_path, Scope.PROJECT).enable()
        assert PuntEnablement(tmp_path, Scope.PROJECT).enable().changes == ()

    def test_guide_stays_pinned_until_refresh(self, tmp_path: Path) -> None:
        PuntEnablement(tmp_path, Scope.PROJECT).enable()
        guide = tmp_path / ".punt-labs/punt/CLAUDE.md"
        original = guide.read_text()
        guide.write_text("stale")
        PuntEnablement(tmp_path, Scope.PROJECT).enable()
        assert guide.read_text() == "stale"
        PuntEnablement(tmp_path, Scope.PROJECT).enable(refresh=True)
        assert guide.read_text() == original

    def test_refused_settings_changes_nothing(self, tmp_path: Path) -> None:
        (tmp_path / ".claude").mkdir()
        (tmp_path / ".claude" / "settings.json").write_text("{not json")
        report = PuntEnablement(tmp_path, Scope.PROJECT).enable()
        assert "not valid JSON" in report.error
        assert not (tmp_path / ".punt-labs").exists()
        assert not (tmp_path / "CLAUDE.md").exists()


class TestDisable:
    def test_reverses_enable_and_leaves_guide(self, tmp_path: Path) -> None:
        (tmp_path / "CLAUDE.md").write_text("# Repo\n")
        PuntEnablement(tmp_path, Scope.PROJECT).enable()
        report = PuntEnablement(tmp_path, Scope.PROJECT).disable()
        assert not report.error
        assert (tmp_path / "CLAUDE.md").read_text() == "# Repo\n"
        assert not (tmp_path / ".punt-labs/punt/enabled").exists()
        assert (tmp_path / ".punt-labs/punt/CLAUDE.md").is_file()
        assert _settings(tmp_path)["permissions"] == {"allow": [], "ask": []}

    def test_on_a_repo_never_enabled_changes_nothing(self, tmp_path: Path) -> None:
        assert PuntEnablement(tmp_path, Scope.PROJECT).disable().changes == ()
        assert list(tmp_path.iterdir()) == []


class TestCli:
    def test_round_trip_adds_no_audit_failure(self, tmp_path: Path) -> None:
        (tmp_path / "CLAUDE.md").write_text("# Repo\n")
        before = _failures(tmp_path)
        enabled = runner.invoke(app, ["enable", str(tmp_path), "--scope", "project"])
        assert enabled.exit_code == 0, enabled.output
        assert "Skill(punt:*)" in enabled.output
        assert _failures(tmp_path) == before
        disabled = runner.invoke(app, ["disable", str(tmp_path), "--scope", "project"])
        assert disabled.exit_code == 0, disabled.output
        assert _failures(tmp_path) == before

    def test_json_lists_changes(self, tmp_path: Path) -> None:
        result = runner.invoke(
            app, ["--json", "enable", str(tmp_path), "--scope", "project"]
        )
        assert result.exit_code == 0
        assert (
            f"Added {IMPORT_LINE} to CLAUDE.md" in json.loads(result.output)["changes"]
        )

    def test_refusal_exits_nonzero(self, tmp_path: Path) -> None:
        (tmp_path / ".claude").mkdir()
        (tmp_path / ".claude" / "settings.json").write_text("[]")
        result = runner.invoke(app, ["disable", str(tmp_path), "--scope", "project"])
        assert result.exit_code == 1
        assert "not a JSON object" in result.output


class TestHardening:
    def test_refuses_symlinked_guide(self, tmp_path: Path) -> None:
        victim = tmp_path / "victim.txt"
        victim.write_text("keep me")
        (tmp_path / ".punt-labs/punt").mkdir(parents=True)
        (tmp_path / ".punt-labs/punt/CLAUDE.md").symlink_to(victim)
        report = PuntEnablement(tmp_path, Scope.PROJECT).enable()
        assert "symlink" in report.error
        assert victim.read_text() == "keep me"
        assert not (tmp_path / ".claude").exists()

    def test_refuses_host_linked_outside_the_checkout(self, tmp_path: Path) -> None:
        victim = tmp_path / "victim.txt"
        victim.write_text("keep me\n")
        repo = tmp_path / "repo"
        repo.mkdir()
        (repo / "CLAUDE.md").symlink_to(victim)

        result = runner.invoke(
            app, ["--json", "enable", str(repo), "--scope", "project"]
        )

        assert result.exit_code == 1
        assert "outside" in json.loads(result.stdout)["error"]
        assert victim.read_text() == "keep me\n"
        assert not (repo / ".claude").exists()
        assert not (repo / ".punt-labs").exists()

    def test_outside_link_is_named_before_its_target_is_read(
        self, tmp_path: Path
    ) -> None:
        victim = tmp_path / "victim.md"
        victim.write_text("```\nopen fence\n")
        repo = tmp_path / "repo"
        repo.mkdir()
        (repo / "CLAUDE.local.md").symlink_to(victim)

        report = PuntEnablement(repo, Scope.LOCAL).enable()

        assert "links outside its directory" in report.error
        assert victim.read_text() == "```\nopen fence\n"
        assert not (repo / ".claude").exists()

    def test_disable_refuses_host_linked_outside_before_any_change(
        self, tmp_path: Path
    ) -> None:
        repo = tmp_path / "repo"
        repo.mkdir()
        assert not PuntEnablement(repo, Scope.PROJECT).enable().error
        outside = tmp_path / "outside.md"
        outside.write_bytes((repo / "CLAUDE.md").read_bytes())
        (repo / "CLAUDE.md").unlink()
        (repo / "CLAUDE.md").symlink_to(outside)
        settings = (repo / ".claude" / "settings.json").read_bytes()

        result = runner.invoke(
            app, ["--json", "disable", str(repo), "--scope", "project"]
        )

        assert result.exit_code == 1
        assert "outside" in json.loads(result.stdout)["error"]
        assert (repo / ".claude" / "settings.json").read_bytes() == settings
        assert (repo / ".punt-labs" / "punt" / "enabled").exists()
        assert IMPORT_LINE in outside.read_text()

    def test_local_disable_refuses_host_linked_outside_before_any_change(
        self, tmp_path: Path
    ) -> None:
        victim = tmp_path / "victim.md"
        victim.write_text("keep me\n")
        repo = tmp_path / "repo"
        repo.mkdir()
        (repo / "CLAUDE.local.md").symlink_to(victim)

        report = PuntEnablement(repo, Scope.LOCAL).disable()

        assert "links outside its directory" in report.error
        assert victim.read_text() == "keep me\n"
        assert sorted(p.name for p in repo.iterdir()) == ["CLAUDE.local.md"]

    def test_refuses_symlinked_subtree(self, tmp_path: Path) -> None:
        outside = tmp_path / "outside"
        outside.mkdir()
        repo = tmp_path / "repo"
        repo.mkdir()
        (repo / ".punt-labs").symlink_to(outside, target_is_directory=True)
        assert "symlink" in PuntEnablement(repo, Scope.PROJECT).enable().error
        assert "symlink" in PuntEnablement(repo, Scope.PROJECT).disable().error
        assert list(outside.iterdir()) == []

    def test_does_not_truncate_through_symlinked_import_lock(
        self, tmp_path: Path
    ) -> None:
        victim = tmp_path / "victim.txt"
        victim.write_text("keep me")
        repo = tmp_path / "repo"
        repo.mkdir()
        (repo / ".CLAUDE.md.punt-import.lock").symlink_to(victim)
        report = PuntEnablement(repo, Scope.PROJECT).enable()
        assert report.error
        assert victim.read_text() == "keep me"

    def test_replaces_a_non_utf8_guide(self, tmp_path: Path) -> None:
        guide = tmp_path / ".punt-labs/punt/CLAUDE.md"
        guide.parent.mkdir(parents=True)
        guide.write_bytes(b"\xff\xfe")
        assert not PuntEnablement(tmp_path, Scope.PROJECT).enable(refresh=True).error
        assert guide.read_text().startswith("# ")

    def test_filesystem_failure_is_a_json_error(self, tmp_path: Path) -> None:
        (tmp_path / ".punt-labs").write_text("a file, not a directory")
        result = runner.invoke(
            app, ["--json", "enable", str(tmp_path), "--scope", "project"]
        )
        assert result.exit_code == 1
        assert "Not a directory" in json.loads(result.stdout)["error"]

    def test_disable_runs_with_a_symlinked_guide(self, tmp_path: Path) -> None:
        PuntEnablement(tmp_path, Scope.PROJECT).enable()
        guide = tmp_path / ".punt-labs/punt/CLAUDE.md"
        guide.unlink()
        guide.symlink_to(tmp_path / "elsewhere.md")
        assert not PuntEnablement(tmp_path, Scope.PROJECT).disable().error
        assert not (tmp_path / ".punt-labs/punt/enabled").exists()

    def test_partial_enable_reports_files_written(self, tmp_path: Path) -> None:
        (tmp_path / "CLAUDE.md").mkdir()
        report = PuntEnablement(tmp_path, Scope.PROJECT).enable()
        assert report.error
        assert "Wrote .punt-labs/punt/enabled" in report.changes

    def test_guide_upgrade_replaces_the_file_atomically(self, tmp_path: Path) -> None:
        guide = tmp_path / ".punt-labs/punt/CLAUDE.md"
        guide.parent.mkdir(parents=True)
        guide.write_text("old guide\n")
        old_inode = tmp_path / "old-inode"
        os.link(guide, old_inode)
        assert not PuntEnablement(tmp_path, Scope.PROJECT).enable(refresh=True).error
        assert old_inode.read_text() == "old guide\n"
        assert guide.read_text() != "old guide\n"
        assert list(guide.parent.glob("*.tmp")) == []

    def test_refuses_a_directory_at_the_marker(self, tmp_path: Path) -> None:
        (tmp_path / ".punt-labs/punt/enabled").mkdir(parents=True)
        assert (
            "not a regular file"
            in PuntEnablement(tmp_path, Scope.PROJECT).enable().error
        )
        assert (
            "not a regular file"
            in PuntEnablement(tmp_path, Scope.PROJECT).disable().error
        )
        assert not (tmp_path / ".claude").exists()

    def test_refuses_a_claude_md_ending_in_an_open_fence(self, tmp_path: Path) -> None:
        host = tmp_path / "CLAUDE.md"
        host.write_text("# Repo\n\n```text\nnever closed\n")
        report = PuntEnablement(tmp_path, Scope.PROJECT).enable()
        assert "unclosed code fence" in report.error
        assert host.read_text() == "# Repo\n\n```text\nnever closed\n"
        assert not (tmp_path / ".claude").exists()
        assert not (tmp_path / ".punt-labs").exists()

    def test_reports_a_fence_opened_after_the_check(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "CLAUDE.md").write_text("```text\nopened mid-enable\n")

        def unchecked(_: ClaudeMdImport) -> bool:
            return False

        monkeypatch.setattr(ClaudeMdImport, "append_would_be_fenced", unchecked)
        report = PuntEnablement(tmp_path, Scope.PROJECT).enable()
        assert "unclosed code fence" in report.error
        assert "Wrote .punt-labs/punt/enabled" in report.changes

    def test_upgrades_with_an_import_before_an_open_fence(self, tmp_path: Path) -> None:
        host = tmp_path / "CLAUDE.md"
        host.write_text(f"{IMPORT_LINE}\n```text\nnever closed\n")
        assert not PuntEnablement(tmp_path, Scope.PROJECT).enable().error
        assert host.read_text() == f"{IMPORT_LINE}\n```text\nnever closed\n"


def _git(root: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(root), *args], text=True)


def test_bare_enable_uses_git_exclude_and_preserves_project_files(
    tmp_path: Path,
) -> None:
    _git(tmp_path, "init", "-q")
    host = tmp_path / "CLAUDE.md"
    host.write_text("# Project\n")
    _git(tmp_path, "add", "CLAUDE.md")
    _git(
        tmp_path,
        "-c",
        "user.name=Test User",
        "-c",
        "user.email=test@example.invalid",
        "commit",
        "-qm",
        "baseline",
    )
    subdir = tmp_path / "subdir"
    subdir.mkdir()
    enabled = runner.invoke(app, ["enable", str(subdir)])
    assert enabled.exit_code == 0, enabled.output
    assert host.read_text() == "# Project\n"
    assert (tmp_path / "CLAUDE.local.md").read_text() == f"{Scope.LOCAL.import_line}\n"
    local = json.loads((tmp_path / ".claude/settings.local.json").read_text())
    assert local["permissions"]["allow"] == ["Skill(punt:*)"]
    assert not (tmp_path / ".claude/settings.json").exists()
    assert _git(tmp_path, "status", "--porcelain") == ""
    repeated = runner.invoke(app, ["--json", "enable", str(tmp_path)])
    assert json.loads(repeated.stdout) == {"changes": []}
    disabled = runner.invoke(app, ["disable", str(tmp_path)])
    assert disabled.exit_code == 0, disabled.output
    assert not (tmp_path / ".punt-labs/local/punt/enabled").exists()
    assert _git(tmp_path, "status", "--porcelain") == ""


def test_project_mask_opt_out_and_explicit_clear(tmp_path: Path) -> None:
    _git(tmp_path, "init", "-q")
    project = PuntEnablement(tmp_path, Scope.PROJECT)
    personal = PuntEnablement(tmp_path)
    assert not project.enable().error
    assert not personal.disable().error
    status = runner.invoke(app, ["status", str(tmp_path)])
    assert "off (.punt-labs/local/punt/disabled)" in status.stdout
    assert "shared guide still loads" in status.stdout
    assert not personal.enable().error
    assert not (tmp_path / "CLAUDE.local.md").exists()
    assert not project.disable(opt_out=True).error
    assert not (tmp_path / ".punt-labs/punt/enabled").exists()
    assert ".punt-labs/punt/opt-out" in personal.enable().error
    assert not project.enable(clear_opt_out=True).error
    assert not (tmp_path / ".punt-labs/punt/opt-out").exists()


def test_refresh_refuses_inventory_collision_before_writes(tmp_path: Path) -> None:
    project = PuntEnablement(tmp_path, Scope.PROJECT)
    subtree = tmp_path / ".punt-labs/punt"
    subtree.mkdir(parents=True)
    (subtree / ".vendored-manifest").write_text("")
    guide = subtree / "CLAUDE.md"
    guide.write_text("not owned")
    assert "refusing refresh" in project.enable(refresh=True).error
    assert guide.read_text() == "not owned"
    assert not (tmp_path / ".claude").exists()


def test_personal_enable_refuses_a_tracked_host(tmp_path: Path) -> None:
    _git(tmp_path, "init", "-q")
    host = tmp_path / "CLAUDE.local.md"
    host.write_text("# Tracked\n")
    _git(tmp_path, "add", "CLAUDE.local.md")
    result = runner.invoke(app, ["enable", str(tmp_path)])
    assert result.exit_code != 0
    assert "CLAUDE.local.md is tracked" in result.output
    assert host.read_text() == "# Tracked\n"
    assert not (tmp_path / ".claude").exists()


def test_enable_refuses_nonfile_personal_mask_before_writes(tmp_path: Path) -> None:
    _git(tmp_path, "init", "-q")
    marker = tmp_path / ".punt-labs/local/punt/disabled"
    marker.mkdir(parents=True)
    report = PuntEnablement(tmp_path).enable()
    assert "disabled is not a regular file" in report.error
    assert not (tmp_path / ".claude").exists()
    assert not (tmp_path / "CLAUDE.local.md").exists()


def test_project_opt_out_commands_refuse_nonfile_marker(tmp_path: Path) -> None:
    project = PuntEnablement(tmp_path, Scope.PROJECT)
    marker = tmp_path / ".punt-labs/punt/opt-out"
    marker.mkdir(parents=True)
    assert "opt-out is not a regular file" in project.enable(clear_opt_out=True).error
    assert not (tmp_path / ".claude").exists()
    marker.rmdir()
    assert not project.enable().error
    marker.mkdir()
    assert "opt-out is not a regular file" in project.disable(opt_out=True).error
    assert (marker.parent / "enabled").is_file()
    assert PUNT_RULES["allow"][0] in _settings(tmp_path)["permissions"]["allow"]


def test_project_enable_and_disable_write_through_an_inside_link(
    tmp_path: Path,
) -> None:
    (tmp_path / "AGENTS.md").write_text("# Agents\n")
    (tmp_path / "CLAUDE.md").symlink_to("AGENTS.md")

    enabled = runner.invoke(app, ["enable", str(tmp_path), "--scope", "project"])

    assert enabled.exit_code == 0, enabled.output
    assert (tmp_path / "CLAUDE.md").is_symlink()
    assert IMPORT_LINE in (tmp_path / "AGENTS.md").read_text()

    disabled = runner.invoke(app, ["disable", str(tmp_path), "--scope", "project"])

    assert disabled.exit_code == 0, disabled.output
    assert (tmp_path / "CLAUDE.md").is_symlink()
    assert (tmp_path / "AGENTS.md").read_text() == "# Agents\n"


def test_local_enable_and_disable_write_through_an_inside_link(
    tmp_path: Path,
) -> None:
    _git(tmp_path, "init", "-q")
    (tmp_path / "CLAUDE.local.md").symlink_to("AGENTS.local.md")
    (tmp_path / ".git" / "info" / "exclude").write_text("AGENTS.local.md\n")
    local_line = Scope.LOCAL.import_line

    enabled = runner.invoke(app, ["enable", str(tmp_path)])

    assert enabled.exit_code == 0, enabled.output
    assert (tmp_path / "CLAUDE.local.md").is_symlink()
    assert (tmp_path / "AGENTS.local.md").read_text() == f"{local_line}\n"

    disabled = runner.invoke(app, ["disable", str(tmp_path)])

    assert disabled.exit_code == 0, disabled.output
    assert (tmp_path / "CLAUDE.local.md").is_symlink()
    assert local_line not in (tmp_path / "AGENTS.local.md").read_text()
