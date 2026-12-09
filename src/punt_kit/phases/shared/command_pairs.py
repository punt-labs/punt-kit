"""Which ``-dev`` command twins a plugin's command layout requires."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Iterable


@final
class CommandPairs:
    """Pair each production command with its ``-dev`` twin.

    A plugin with no ``-dev`` command swaps its name only (lux and vox ship
    this way). Once a plugin has any ``-dev`` command, every command needs
    its twin beside it: the swap removes the twins, and the post-release
    restore must bring every one back.
    """

    __slots__ = ("_paths",)

    _paths: frozenset[str]

    def __new__(cls, paths: Iterable[str]) -> Self:
        """Hold command file paths; a twin is matched in its own directory."""
        self = super().__new__(cls)
        self._paths = frozenset(p for p in paths if p.endswith(".md"))
        return self

    def missing(self) -> list[str]:
        """Return the ``-dev`` twins a paired layout lacks, sorted."""
        dev = {p for p in self._paths if p.endswith("-dev.md")}
        if not dev:
            return []
        return sorted(
            f"{p.removesuffix('.md')}-dev.md"
            for p in self._paths - dev
            if f"{p.removesuffix('.md')}-dev.md" not in dev
        )
