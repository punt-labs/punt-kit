"""The plugin state main must hold for a release to start or resume."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from punt_kit.phases.shared.command_pairs import CommandPairs
    from punt_kit.phases.shared.ops import ReleaseOps


@final
class MainManifest:
    """Judge whether an already-swapped release branch came from this release.

    A resumed phase 4 finds HEAD already carrying the production name. That
    is this release's swap only while main holds the whole dev state (the
    dev name and every ``-dev`` command), or once main is this release (its
    PR merged). Anything else is the last release's state, or part of it,
    left because its post-release restore never landed.
    """

    __slots__ = ("_commands", "_data", "_source")

    # Wire boundary: the parsed manifest object, narrowed field by field below.
    _data: dict[str, object]
    _commands: CommandPairs
    _source: str

    def __new__(
        cls, data: dict[str, object], commands: CommandPairs, *, source: str
    ) -> Self:
        """Hold the manifest and command files read from ``source``."""
        self = super().__new__(cls)
        self._data = data
        self._commands = commands
        self._source = source
        return self

    def require_swap_from(self, version: str, *, ops: ReleaseOps) -> None:
        """Fail unless main allows HEAD's production name for ``version``.

        Raises:
            ReleaseError: Main is not in the dev state and is not this release.
        """
        if self._data.get("version") == version or self._is_dev_state():
            return
        ops.fail(self._refusal())

    def _is_dev_state(self) -> bool:
        name = self._data.get("name")
        return (
            isinstance(name, str)
            and name.endswith("-dev")
            and not self._commands.missing()
        )

    def _refusal(self) -> str:
        missing = self._commands.missing()
        lacking = f", lacking {', '.join(missing)}" if missing else ""
        return (
            f"{self._source} is named {self._data.get('name')!r} at "
            f"{self._data.get('version')!r}{lacking}: the last release's "
            "post-release restore never landed. Restore the dev plugin on main "
            "by PR, then run the release again"
        )
