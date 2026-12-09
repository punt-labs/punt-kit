"""The plugin manifest main holds while a release is under way."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from punt_kit.phases.shared.ops import ReleaseOps


@final
class MainManifest:
    """Judge whether an already-swapped release branch came from this release.

    A resumed phase 4 finds HEAD already carrying the production name. That
    is this release's swap only while main still carries the dev name, or
    once main is this release (its PR merged). A production-named main at
    another version is the last release's state, left because its
    post-release restore never landed.
    """

    __slots__ = ("_data", "_source")

    # Wire boundary: the parsed manifest object, narrowed field by field below.
    _data: dict[str, object]
    _source: str

    def __new__(cls, data: dict[str, object], *, source: str) -> Self:
        """Hold the manifest ``data`` read from ``source`` (a git revision path)."""
        self = super().__new__(cls)
        self._data = data
        self._source = source
        return self

    def require_swap_from(self, version: str, *, ops: ReleaseOps) -> None:
        """Fail unless main allows HEAD's production name for ``version``.

        Raises:
            ReleaseError: Main is in the last release's state.
        """
        name, main_version = self._data.get("name"), self._data.get("version")
        if isinstance(name, str) and name.endswith("-dev"):
            return
        if main_version == version:
            return
        ops.fail(
            f"{self._source} is named {name!r} at {main_version!r}: the last "
            "release's post-release restore never landed. Restore the dev plugin "
            "on main by PR, then run the release again"
        )
