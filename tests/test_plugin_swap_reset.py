"""A rejected swap commit is retried from clean plugin files, skills included.

A project's release scripts change ``plugin/commands`` and, where the plugin
ships skills, ``plugin/skills`` (vox removes its ``*-dev`` skill copies for the
tag and restores them after). When a commit hook rejects the swap,
``PluginSwap.reset_to_head`` must undo every one of those edits, or the
retried script finds a dirty tree and aborts.
"""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

from punt_kit.detect import detect
from punt_kit.phases.shared.plugin_swap import PluginSwap
from tests.helpers import fault_ops, make_release_project

if TYPE_CHECKING:
    from pathlib import Path


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=True
    )
    return done.stdout


def test_reset_to_head_restores_staged_skill_edits(tmp_path: Path) -> None:
    root = make_release_project(tmp_path, subdir=True)
    command = root / "plugin" / "commands" / "say-dev.md"
    skill = root / "plugin" / "skills" / "make-dev" / "SKILL.md"
    for path in (command, skill):
        path.parent.mkdir(parents=True)
        path.write_text("dev\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "dev copies")
    # A half-applied swap: both dev copies removed and staged.
    _git(root, "rm", "-q", "-r", str(command), str(skill.parent))

    PluginSwap(detect(root), ops=fault_ops()).reset_to_head()

    assert command.read_text() == "dev\n"
    assert skill.read_text() == "dev\n"
    assert _git(root, "status", "--porcelain") == ""


def test_reset_to_head_works_without_a_skills_directory(tmp_path: Path) -> None:
    root = make_release_project(tmp_path, subdir=True)
    command = root / "plugin" / "commands" / "say-dev.md"
    command.parent.mkdir(parents=True)
    command.write_text("dev\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "dev command")
    _git(root, "rm", "-q", str(command))

    PluginSwap(detect(root), ops=fault_ops()).reset_to_head()

    assert command.read_text() == "dev\n"
    assert _git(root, "status", "--porcelain") == ""
