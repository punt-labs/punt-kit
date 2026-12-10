"""Hold the plugin's command templates to what the punt CLI accepts."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from punt_kit.init import SUPPORTED_LANGUAGES

_COMMANDS = Path(__file__).resolve().parent.parent / "plugin" / "commands"
_FENCE = re.compile(r"^[ \t]*```bash\n(.*?)^[ \t]*```", re.MULTILINE | re.DOTALL)
_BARE_PATH = re.compile(r"(?<!')<project-path>")
_WORKING_TREE_PUNT = 'uv run --project "${CLAUDE_PLUGIN_ROOT}/.." punt'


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


@pytest.mark.parametrize("name", ["init.md", "init-dev.md"])
def test_init_detects_the_language_before_writing(name: str) -> None:
    """The detection step must be read-only: audit, never a first init run."""
    shell = _shell_lines(name)
    assert not any('--language ""' in line for line in shell)
    first = next(line for line in shell if line.strip())
    assert "punt repo audit" in first


@pytest.mark.parametrize("name", ["init.md", "init-dev.md"])
def test_init_offers_every_supported_language(name: str) -> None:
    assert f"({', '.join(SUPPORTED_LANGUAGES)})" in _text(name)


def test_reconcile_dev_reads_the_working_trees_standards() -> None:
    text = _text("reconcile-dev.md")
    assert "${CLAUDE_PLUGIN_ROOT}/../standards/" in text
    assert "${CLAUDE_PLUGIN_ROOT}/../src/punt_kit/templates/" in text


def test_auto_dev_runs_punt_steps_from_the_working_tree() -> None:
    text = _text("auto-dev.md")
    assert _WORKING_TREE_PUNT in text
    assert "uses the installed CLI" not in text


@pytest.mark.parametrize(
    "name",
    ["init.md", "init-dev.md", "audit.md", "audit-dev.md", "pii.md", "pii-dev.md"],
)
def test_commands_say_how_to_quote_a_path(name: str) -> None:
    """Double quotes still expand $ and backticks; single quotes need an escape."""
    assert "'\\''" in _text(name)


@pytest.mark.parametrize("name", ["audit.md", "audit-dev.md", "pii.md", "pii-dev.md"])
def test_flags_come_only_from_the_user(name: str) -> None:
    """--lint-markdown runs the checkout's own JavaScript; only the user opts in."""
    assert "only when the user passed it" in _text(name)
