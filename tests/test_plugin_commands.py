"""Hold the plugin's command templates to what the punt CLI accepts."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from punt_kit.init import SUPPORTED_LANGUAGES

_PLUGIN = Path(__file__).resolve().parent.parent / "plugin"
_COMMANDS = _PLUGIN / "commands"
_FENCE = re.compile(r"^[ \t]*```[\w-]*\n(.*?)^[ \t]*```", re.MULTILINE | re.DOTALL)
_CHECKOUT = re.compile(r"\$\{?CLAUDE_PLUGIN_ROOT\}?\"?/\.\.")
_COMMAND_LINE = re.compile(r"^\s*(?:punt|uv run)\b")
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


def _shell_lines(path: Path) -> list[str]:
    """Return the command lines of a plugin file.

    In Markdown every fenced block counts, whatever its language tag. A
    playbook's commands sit in YAML strings, so there any line that starts
    with ``punt`` or ``uv run`` counts.
    """
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".md":
        return [line for block in _FENCE.findall(text) for line in block.splitlines()]
    return [line for line in text.splitlines() if _COMMAND_LINE.match(line)]


def _plugin_files() -> list[Path]:
    return sorted(
        p for p in _PLUGIN.rglob("*") if p.is_file() and p.suffix in {".md", ".yaml"}
    )


def _shipped(path: Path) -> bool:
    """Tell whether a release keeps this file; it strips only ``-dev`` commands."""
    return not (path.parent == _COMMANDS and path.stem.endswith("-dev"))


@pytest.mark.parametrize(
    "path", _plugin_files(), ids=lambda p: str(p.relative_to(_PLUGIN))
)
def test_the_path_is_one_word_after_the_options(path: Path) -> None:
    """A path that starts with a dash must not be read as a flag.

    Single quotes stop the shell expanding it; ``--`` stops the CLI parsing
    it as an option, so a directory named ``--fix`` cannot turn on repairs.
    Every occurrence on a line must be separated, not just one of them.
    """
    shell = _shell_lines(path)
    assert [line for line in shell if "$ARGUMENTS" in line] == []
    unseparated = [
        line for line in shell if line.count(_PATH) != line.count(_SEPARATED_PATH)
    ]
    assert unseparated == []


@pytest.mark.parametrize(
    "path",
    [p for p in _plugin_files() if _shipped(p)],
    ids=lambda p: str(p.relative_to(_PLUGIN)),
)
def test_shipped_files_stay_inside_the_plugin(path: Path) -> None:
    """Only a ``-dev`` command, which a release strips, may reach the checkout."""
    assert _CHECKOUT.findall(path.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("name", _named("init.md", "init-dev.md"))
def test_init_detects_the_language_without_an_audit(name: str) -> None:
    """Detection is read-only and local: no init run, no GitHub calls."""
    shell = _shell_lines(_COMMANDS / name)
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
