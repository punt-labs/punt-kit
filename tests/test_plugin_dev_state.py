"""punt-kit's own plugin stays in its development state on main.

A release swaps the plugin to its production name and drops the ``-dev``
commands for the tagged commit; the post-release step restores both. These
tests fail when main is left in the released state.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

_PLUGIN = Path(__file__).resolve().parents[1] / "plugin"
_COMMANDS = _PLUGIN / "commands"
_PROD_COMMANDS = sorted(
    path for path in _COMMANDS.glob("*.md") if not path.stem.endswith("-dev")
)


def test_the_plugin_name_is_the_dev_name() -> None:
    manifest = json.loads(
        (_PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")
    )
    assert manifest["name"] == "punt-dev"


def test_there_are_prod_commands() -> None:
    assert _PROD_COMMANDS


@pytest.mark.parametrize("command", _PROD_COMMANDS, ids=lambda path: path.stem)
def test_each_prod_command_has_a_dev_variant(command: Path) -> None:
    """A dev session runs each command against the working tree, not the install."""
    dev = command.with_name(f"{command.stem}-dev.md")
    assert dev.is_file(), f"missing {dev.name}"
    front = dev.read_text(encoding="utf-8").split("---", 2)[1]
    assert 'description: "[DEV] ' in front, f"{dev.name} is not marked [DEV]"
