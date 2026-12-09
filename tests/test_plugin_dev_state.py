"""punt-kit's own plugin is in one whole state: dev on main, prod on a release.

A release swaps the plugin to its production name and drops the ``-dev``
commands on the release branch; the post-release step restores both on main.
Either state is whole. A mix (a dev name without every ``-dev`` command, a
production name with ``-dev`` commands left) is what a half-run swap or
restore leaves. Main being in the dev state is the release preflight's
check, which runs before any release and not on the release branch itself.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]


def _state(plugin: Path) -> str:
    """Return ``dev`` or ``prod``; fail on a plugin that is neither whole state."""
    manifest = plugin / ".claude-plugin" / "plugin.json"
    name = json.loads(manifest.read_text(encoding="utf-8"))["name"]
    commands = sorted((plugin / "commands").glob("*.md"))
    dev = [c for c in commands if c.stem.endswith("-dev")]
    prod = [c for c in commands if not c.stem.endswith("-dev")]
    assert prod, "the plugin has no commands"
    if name.endswith("-dev"):
        missing = [c.stem for c in prod if c.with_name(f"{c.stem}-dev.md") not in dev]
        assert not missing, f"dev-named plugin lacks -dev variants of {missing}"
        for variant in dev:
            front = variant.read_text(encoding="utf-8").split("---", 2)[1]
            assert 'description: "[DEV] ' in front, f"{variant.name} not marked [DEV]"
        return "dev"
    assert not dev, f"prod-named plugin still has {[c.name for c in dev]}"
    return "prod"


def test_the_checked_in_plugin_is_in_one_whole_state() -> None:
    assert _state(_ROOT / "plugin") in {"dev", "prod"}


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_the_release_swap_leaves_the_plugin_in_one_whole_state(tmp_path: Path) -> None:
    """Swap a seeded dev fixture, so the test passes on a release branch too.

    The checked-in plugin is already prod on a release PR, and the script
    refuses to swap prod again, so the input is a fixed dev fixture instead.
    """
    repo = tmp_path / "repo"
    plugin = repo / "plugin"
    (plugin / ".claude-plugin").mkdir(parents=True)
    (plugin / ".claude-plugin" / "plugin.json").write_text(
        json.dumps({"name": "demo-dev", "version": "1.0.0"}) + "\n", encoding="utf-8"
    )
    (plugin / "commands").mkdir()
    (plugin / "commands" / "demo.md").write_text(
        '---\ndescription: "Demo"\n---\n', encoding="utf-8"
    )
    (plugin / "commands" / "demo-dev.md").write_text(
        '---\ndescription: "[DEV] Demo"\n---\n', encoding="utf-8"
    )
    (repo / "scripts").mkdir()
    shutil.copy2(_ROOT / "scripts" / "release-plugin.sh", repo / "scripts")
    env_args = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    for argv in (["init", "-q"], ["add", "."], [*env_args, "commit", "-qm", "s"]):
        subprocess.run(["git", *argv], cwd=repo, check=True)
    before = _state(plugin)

    subprocess.run(
        ["bash", "scripts/release-plugin.sh"],
        cwd=repo,
        check=True,
        capture_output=True,
        env={
            **os.environ,
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.com",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.com",
        },
    )

    assert before == "dev"
    assert _state(repo / "plugin") == "prod"
