"""A project's ``[tool.punt-kit.release]`` table in ``pyproject.toml``."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, cast, final

if TYPE_CHECKING:
    from punt_kit.detected_project import ProjectInfo


@final
class ReleaseSettings:
    """The release settings a project declares, read once from its pyproject.

    Each setting's reader (the user service, the install extras) asks for its
    own entry and validates it. A table missing at any level, or a parent key
    that is not a table, reads as no settings: a mistyped parent key is
    indistinguishable from no declaration.
    """

    __slots__ = ("_table",)

    _table: dict[str, object]

    def __new__(cls, info: ProjectInfo) -> Self:
        """Read the release table from the project's pyproject."""
        self = super().__new__(cls)
        table: dict[str, object] = info.pyproject or {}
        for key in ("tool", "punt-kit", "release"):
            child = table.get(key)
            if not isinstance(child, dict):
                table = {}
                break
            table = cast("dict[str, object]", child)
        self._table = table
        return self

    def has(self, key: str) -> bool:
        """Check whether the project declares ``key``."""
        return key in self._table

    def entry(self, key: str, default: object) -> object:
        """Return the declared value of ``key``, or ``default`` if undeclared."""
        return self._table.get(key, default)
