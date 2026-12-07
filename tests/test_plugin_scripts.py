"""Run the plugin swap scripts against throwaway git repositories.

``scripts/release-plugin.sh`` renames the plugin to its prod name and drops
the ``-dev`` commands; ``scripts/restore-dev-plugin.sh`` puts the dev state
back after a release. Each test copies the real script into a fresh repo
under ``tmp_path`` and runs it with ``bash``, with HOME and the git identity
set in the environment so no user or system git configuration is read.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
PLUGIN_JSON = Path("plugin/.claude-plugin/plugin.json")


def _env(home: Path) -> dict[str, str]:
    """An environment that isolates git from the user's configuration."""
    return {
        "PATH": os.environ["PATH"],
        "HOME": str(home),
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.com",
    }


def _repo(tmp_path: Path, script: str) -> tuple[Path, dict[str, str]]:
    """Create a git repo holding a copy of ``script``; return it and its env."""
    home = tmp_path / "home"
    home.mkdir()
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    shutil.copy2(SCRIPTS / script, repo / "scripts" / script)
    env = _env(home)
    _git(repo, env, "init", "-q", "-b", "main")
    return repo, env


def _git(repo: Path, env: dict[str, str], *args: str) -> str:
    """Run git in ``repo`` and return its stdout; fail the test if git fails."""
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        env=env,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def _write_plugin(repo: Path, name: str) -> None:
    """Write plugin.json under ``plugin/`` with ``name``."""
    path = repo / PLUGIN_JSON
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"name": name, "version": "1.0.0"}, indent=2) + "\n")


def _write_command(repo: Path, file_name: str) -> None:
    """Write one command file under ``plugin/commands/``."""
    path = repo / "plugin" / "commands" / file_name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"# {file_name}\n")


def _commit_all(repo: Path, env: dict[str, str], message: str) -> None:
    """Stage everything in ``repo`` and commit it."""
    _git(repo, env, "add", "-A")
    _git(repo, env, "commit", "-q", "-m", message)


def _run(
    repo: Path, env: dict[str, str], script: str
) -> subprocess.CompletedProcess[str]:
    """Run ``script`` from the repo's scripts/ directory."""
    return subprocess.run(
        ["bash", str(repo / "scripts" / script)],
        cwd=repo,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )


def test_release_plugin_refuses_an_unborn_head_and_leaves_plugin_json(
    tmp_path: Path,
) -> None:
    """With no commit yet, ``git ls-tree HEAD`` fails and nothing is written."""
    repo, env = _repo(tmp_path, "release-plugin.sh")
    _write_plugin(repo, "demo-dev")
    _write_command(repo, "demo-dev.md")
    before = (repo / PLUGIN_JSON).read_text()

    result = _run(repo, env, "release-plugin.sh")

    assert result.returncode == 1
    assert "git ls-tree HEAD -- plugin/commands failed" in result.stderr
    assert (repo / PLUGIN_JSON).read_text() == before


def test_release_plugin_refuses_tracked_commands_deleted_from_the_tree(
    tmp_path: Path,
) -> None:
    """commands/ tracked at HEAD but gone from disk stops before any write."""
    repo, env = _repo(tmp_path, "release-plugin.sh")
    _write_plugin(repo, "demo-dev")
    _write_command(repo, "demo-dev.md")
    _commit_all(repo, env, "dev state")
    shutil.rmtree(repo / "plugin" / "commands")
    before = (repo / PLUGIN_JSON).read_text()

    result = _run(repo, env, "release-plugin.sh")

    assert result.returncode == 1
    assert "tracked at HEAD but missing from the working tree" in result.stderr
    assert (repo / PLUGIN_JSON).read_text() == before


def test_release_plugin_refuses_commands_without_dev_variants(
    tmp_path: Path,
) -> None:
    """A commands/ with no ``*-dev.md`` needs a human; plugin.json is untouched."""
    repo, env = _repo(tmp_path, "release-plugin.sh")
    _write_plugin(repo, "demo-dev")
    _write_command(repo, "demo.md")
    _commit_all(repo, env, "dev state")
    before = (repo / PLUGIN_JSON).read_text()

    result = _run(repo, env, "release-plugin.sh")

    assert result.returncode == 1
    assert "No -dev commands found" in result.stderr
    assert (repo / PLUGIN_JSON).read_text() == before


def test_release_plugin_renames_and_commits(tmp_path: Path) -> None:
    """The happy path drops the -dev suffix and commands in one clean commit."""
    repo, env = _repo(tmp_path, "release-plugin.sh")
    _write_plugin(repo, "demo-dev")
    _write_command(repo, "demo.md")
    _write_command(repo, "demo-dev.md")
    _commit_all(repo, env, "dev state")

    result = _run(repo, env, "release-plugin.sh")

    assert result.returncode == 0, result.stderr
    assert json.loads((repo / PLUGIN_JSON).read_text())["name"] == "demo"
    assert not (repo / "plugin" / "commands" / "demo-dev.md").exists()
    assert (repo / "plugin" / "commands" / "demo.md").exists()
    log = _git(repo, env, "log", "--format=%s")
    assert log.splitlines()[0] == "chore: prepare plugin for release"
    assert _git(repo, env, "status", "--porcelain") == ""
    committed = json.loads(_git(repo, env, "show", f"HEAD:{PLUGIN_JSON}"))
    assert committed["name"] == "demo"


def test_restore_dev_plugin_stops_when_ls_tree_fails(tmp_path: Path) -> None:
    """A dev commit whose commands/ tree is unreadable stops the restore.

    Deleting the commands/ tree object of the dev commit leaves ``git log``
    and ``git show <dev>:plugin.json`` working, so the script finds the dev
    commit and reaches ``git ls-tree``, which then fails. Reading that failure
    as "no commands/" would restore the manifest alone and leave every -dev
    command missing on main.
    """
    repo, env = _repo(tmp_path, "restore-dev-plugin.sh")
    _write_plugin(repo, "demo-dev")
    _write_command(repo, "demo-dev.md")
    _commit_all(repo, env, "dev state")
    dev_commit = _git(repo, env, "rev-parse", "HEAD").strip()
    commands_tree = _git(repo, env, "rev-parse", "HEAD:plugin/commands").strip()
    _write_plugin(repo, "demo")
    shutil.rmtree(repo / "plugin" / "commands")
    _commit_all(repo, env, "chore: prepare plugin for release")
    loose = repo / ".git" / "objects" / commands_tree[:2] / commands_tree[2:]
    loose.unlink()

    result = _run(repo, env, "restore-dev-plugin.sh")

    assert result.returncode == 1
    assert f"git ls-tree {dev_commit} -- plugin/commands/ failed" in result.stderr, (
        result.stderr
    )
    assert json.loads((repo / PLUGIN_JSON).read_text())["name"] == "demo"
    # The script keeps git's stderr in an untracked .tmp/; tracked files and
    # the index are unchanged.
    assert _git(repo, env, "status", "--porcelain", "--untracked-files=no") == ""
