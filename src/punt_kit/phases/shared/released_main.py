"""The plugin manifest main holds while a release is under way."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Iterable

    from punt_kit.phases.shared.ops import ReleaseOps


def missing_dev_twins(command_paths: Iterable[str]) -> list[str]:
    """Name each ``-dev`` twin a production command lacks, in a paired layout.

    ``command_paths`` are POSIX paths relative to the commands directory, at
    any depth. A layout is paired only when it has at least one ``-dev.md``
    command; a name-only layout (shared commands, no twins) needs no twins.
    """
    paths = set(command_paths)
    if not any(p.endswith("-dev.md") for p in paths):
        return []
    return sorted(
        f"{p.removesuffix('.md')}-dev.md"
        for p in paths
        if p.endswith(".md")
        and not p.removesuffix(".md").endswith("-dev")
        and f"{p.removesuffix('.md')}-dev.md" not in paths
    )


@final
class MainManifest:
    """Judge whether an already-swapped release branch came from this release.

    A resumed phase 4 finds HEAD already carrying the production name. That
    is this release's swap only while main still carries the dev name, or
    once main is this release (its PR merged). A production-named main at
    another version is the last release's state, left because its
    post-release restore never landed.
    """

    __slots__ = ("_commands", "_data", "_source")

    # Wire boundary: the parsed manifest object, narrowed field by field below.
    _data: dict[str, object]
    _commands: tuple[str, ...]
    _source: str

    def __new__(
        cls,
        data: dict[str, object],
        *,
        source: str,
        commands: Iterable[str] = (),
    ) -> Self:
        """Hold the manifest ``data`` read from ``source`` (a git revision path).

        ``commands`` are the command paths on the same main commit, relative to
        the commands directory, so the dev-state check judges one snapshot.
        """
        self = super().__new__(cls)
        self._data = data
        self._commands = tuple(commands)
        self._source = source
        return self

    def require_swap_from(self, version: str, *, ops: ReleaseOps) -> None:
        """Fail unless main allows HEAD's production name for ``version``.

        Raises:
            ReleaseError: Main is in the last release's state.
        """
        name, main_version = self._data.get("name"), self._data.get("version")
        if (
            isinstance(name, str)
            and name.endswith("-dev")
            and not missing_dev_twins(self._commands)
        ):
            return
        if main_version == version:
            return
        ops.fail(
            f"{self._source} is named {name!r} at {main_version!r}: the last "
            "release's post-release restore never landed. Restore the dev plugin "
            "on main by PR, then run the release again"
        )
