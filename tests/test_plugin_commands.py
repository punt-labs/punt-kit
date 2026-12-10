"""Hold the plugin's command templates to what the punt CLI accepts."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from punt_kit.init import SUPPORTED_LANGUAGES

_PLUGIN = Path(__file__).resolve().parent.parent / "plugin"
_COMMANDS = _PLUGIN / "commands"
_FENCE = re.compile(r"^[ \t]*```bash\n(.*?)^[ \t]*```", re.MULTILINE | re.DOTALL)
_WORKING_TREE_PUNT = 'uv run --project "${CLAUDE_PLUGIN_ROOT}/.." punt'
_PATH = "<project-path>"
_SEPARATED_PATH = "-- '<project-path>'"
_ESCAPE = "'\\''"


def _is_dev_plugin() -> bool:
    """Read the manifest: a release branch swaps the plugin to production."""
    manifest = _PLUGIN / ".claude-plugin" / "plugin.json"
    name = json.loads(manifest.read_text(encoding="utf-8"))["name"]
    return isinstance(name, str) and name.endswith("-dev")


def _named(*names: str) -> list[str]:
    """Keep the ``-dev`` commands only while the plugin is in its dev state.

    The release swap deletes every ``-dev`` command, and the release PR runs
    this suite; in the dev state a missing ``-dev`` file still fails.
    """
    dev = _is_dev_plugin()
    return [n for n in names if dev or not n.endswith("-dev.md")]


def _text(name: str) -> str:
    return (_COMMANDS / name).read_text(encoding="utf-8")


def _shell_lines(name: str) -> list[str]:
    return [
        line for block in _FENCE.findall(_text(name)) for line in block.splitlines()
    ]


@pytest.mark.parametrize("name", sorted(p.name for p in _COMMANDS.glob("*.md")))
def test_the_path_is_one_word_after_the_options(name: str) -> None:
    """A path that starts with a dash must not be read as a flag.

    Single quotes stop the shell expanding it; ``--`` stops the CLI parsing
    it as an option, so a directory named ``--fix`` cannot turn on repairs.
    """
    shell = _shell_lines(name)
    assert [line for line in shell if "$ARGUMENTS" in line] == []
    assert [
        line for line in shell if _PATH in line and _SEPARATED_PATH not in line
    ] == []


@pytest.mark.parametrize("name", sorted(p.name for p in _COMMANDS.glob("*.md")))
def test_production_commands_stay_inside_the_plugin(name: str) -> None:
    """Only a ``-dev`` command, which a release strips, may reach the checkout."""
    if name.endswith("-dev.md"):
        pytest.skip("a -dev command runs only against a punt-kit checkout")
    assert "${CLAUDE_PLUGIN_ROOT}/.." not in _text(name)


@pytest.mark.parametrize("name", _named("init.md", "init-dev.md"))
def test_init_detects_the_language_without_an_audit(name: str) -> None:
    """Detection is read-only and local: no init run, no GitHub calls."""
    shell = _shell_lines(name)
    assert not any('--language ""' in line for line in shell)
    first = next(line for line in shell if line.strip())
    assert f"punt status --json {_SEPARATED_PATH}" in first


@pytest.mark.parametrize("name", _named("init.md", "init-dev.md"))
def test_init_offers_every_supported_language(name: str) -> None:
    assert f"({', '.join(SUPPORTED_LANGUAGES)})" in _text(name)


@pytest.mark.parametrize(
    "name",
    _named(
        "init.md",
        "init-dev.md",
        "audit.md",
        "audit-dev.md",
        "pii.md",
        "pii-dev.md",
        "reconcile.md",
        "reconcile-dev.md",
    ),
)
def test_commands_say_how_to_quote_a_path(name: str) -> None:
    """Double quotes still expand $ and backticks; single quotes need an escape."""
    assert _ESCAPE in _text(name)


@pytest.mark.parametrize("name", _named("pii.md", "pii-dev.md"))
def test_pii_quotes_its_config_file_too(name: str) -> None:
    assert "the `--config` file" in _text(name)


@pytest.mark.parametrize(
    "name", _named("audit.md", "audit-dev.md", "pii.md", "pii-dev.md")
)
def test_flags_come_only_from_the_user(name: str) -> None:
    """--lint-markdown runs the checkout's own JavaScript; only the user opts in."""
    assert "only when the user passed it" in _text(name)


@pytest.mark.skipif(not _is_dev_plugin(), reason="reconcile-dev ships only in dev")
def test_reconcile_dev_reads_the_working_trees_standards() -> None:
    text = _text("reconcile-dev.md")
    assert "${CLAUDE_PLUGIN_ROOT}/../standards/" in text
    assert "${CLAUDE_PLUGIN_ROOT}/../src/punt_kit/templates/" in text


@pytest.mark.skipif(not _is_dev_plugin(), reason="auto-dev ships only in dev")
def test_auto_dev_runs_every_punt_call_from_the_working_tree() -> None:
    """Script steps, judgment steps and failure recovery all use the checkout."""
    text = _text("auto-dev.md")
    assert _WORKING_TREE_PUNT in text
    assert "uses the installed CLI" not in text
    assert "judgment" in text
    assert "recovery" in text
