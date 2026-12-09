"""punt-kit's own deployed rules are copies of their lang-rules sources."""

from __future__ import annotations

from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
_DEPLOYED = sorted((_ROOT / ".claude" / "rules").glob("*.md"))
_SOURCES = {path.name: path for path in (_ROOT / "lang-rules").rglob("*.md")}


def test_there_are_deployed_rules() -> None:
    assert _DEPLOYED


@pytest.mark.parametrize("deployed", _DEPLOYED, ids=lambda path: path.name)
def test_each_deployed_rule_matches_its_source(deployed: Path) -> None:
    """An edit to one copy alone would load different rules depending on the file."""
    source = _SOURCES.get(deployed.name)
    assert source is not None, f"{deployed.name} has no lang-rules source"
    assert deployed.read_bytes() == source.read_bytes(), (
        f"{deployed.relative_to(_ROOT)} differs from {source.relative_to(_ROOT)}"
    )
