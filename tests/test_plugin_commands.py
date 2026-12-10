"""Hold the plugin's command templates to what the punt CLI accepts."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from punt_kit.init import SUPPORTED_LANGUAGES

_ROOT = Path(__file__).resolve().parent.parent
_COMMANDS = _ROOT / "plugin" / "commands"
_FENCE = re.compile(r"^[ \t]*```bash\n(.*?)^[ \t]*```", re.MULTILINE | re.DOTALL)
_BARE_PATH = re.compile(r"(?<!')<project-path>")
_WORKING_TREE_PUNT = 'uv run --project "${CLAUDE_PLUGIN_ROOT}/.." punt'

# A release swaps the plugin to its production name and deletes the -dev commands
# on the release branch. The development cases exist only in the development state.
_MANIFEST = _ROOT / "plugin" / ".claude-plugin" / "plugin.json"
_NAME = json.loads(_MANIFEST.read_text(encoding="utf-8"))["name"]
_DEV_PLUGIN = _NAME.endswith("-dev")
_DEV_ONLY = pytest.mark.skipif(not _DEV_PLUGIN, reason="the plugin is in prod state")


def _cases(prod: list[str], dev: list[str]) -> list[str]:
    """Return the production cases, plus the development ones in the dev state."""
    return [*prod, *dev] if _DEV_PLUGIN else prod


def _text(name: str) -> str:
    return (_COMMANDS / name).read_text(encoding="utf-8")


def _shell_lines(name: str) -> list[str]:
    return [
        line for block in _FENCE.findall(_text(name)) for line in block.splitlines()
    ]


@pytest.mark.parametrize("name", sorted(p.name for p in _COMMANDS.glob("*.md")))
def test_no_shell_line_splices_the_raw_arguments(name: str) -> None:
    """The path reaches the CLI as one single-quoted word, never via $ARGUMENTS."""
    shell = _shell_lines(name)
    assert [line for line in shell if "$ARGUMENTS" in line] == []
    assert [line for line in shell if _BARE_PATH.search(line)] == []


@pytest.mark.parametrize("name", sorted(p.name for p in _COMMANDS.glob("*.md")))
def test_project_path_follows_the_option_terminator(name: str) -> None:
    """A dash-prefixed directory must stay positional, so `--` precedes the path."""
    paths = [line for line in _shell_lines(name) if "'<project-path>'" in line]
    assert all(" -- '<project-path>'" in line for line in paths)


@pytest.mark.parametrize("name", _cases(["init.md"], ["init-dev.md"]))
def test_init_detects_the_language_before_writing(name: str) -> None:
    """The detection step must be read-only: audit, never a first init run."""
    shell = _shell_lines(name)
    assert not any('--language ""' in line for line in shell)
    first = next(line for line in shell if line.strip())
    assert "punt repo audit" in first
    assert first.rstrip().endswith("-- '<project-path>'")
    assert "--fix" not in first
    assert "--lint-markdown" not in first


@pytest.mark.parametrize("name", _cases(["init.md"], ["init-dev.md"]))
def test_init_offers_every_supported_language(name: str) -> None:
    assert f"({', '.join(SUPPORTED_LANGUAGES)})" in _text(name)


@_DEV_ONLY
def test_reconcile_dev_reads_the_working_trees_standards() -> None:
    text = _text("reconcile-dev.md")
    assert "${CLAUDE_PLUGIN_ROOT}/../standards/" in text
    assert "${CLAUDE_PLUGIN_ROOT}/../src/punt_kit/templates/" in text


@_DEV_ONLY
def test_auto_dev_runs_punt_steps_from_the_working_tree() -> None:
    text = _text("auto-dev.md")
    assert _WORKING_TREE_PUNT in text
    assert "uses the installed CLI" not in text
    assert "Pass this launcher rule to every judgment agent" in text


@pytest.mark.parametrize(
    "name",
    _cases(
        ["init.md", "audit.md", "pii.md", "reconcile.md"],
        ["init-dev.md", "audit-dev.md", "pii-dev.md", "reconcile-dev.md"],
    ),
)
def test_commands_say_how_to_quote_a_path(name: str) -> None:
    """Double quotes still expand $ and backticks; single quotes need an escape."""
    assert "'\\''" in _text(name)


@pytest.mark.parametrize("name", _cases(["pii.md"], ["pii-dev.md"]))
def test_config_filename_gets_the_same_quoting(name: str) -> None:
    """An apostrophe in the --config filename must be escaped like the path."""
    assert "The same quoting rule applies to the `--config` filename" in _text(name)


@pytest.mark.parametrize(
    "name", _cases(["audit.md", "pii.md"], ["audit-dev.md", "pii-dev.md"])
)
def test_flags_come_only_from_the_user(name: str) -> None:
    """--lint-markdown runs the checkout's own JavaScript; only the user opts in."""
    assert "only when the user passed it" in _text(name)
