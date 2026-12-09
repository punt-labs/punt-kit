"""The release metadata a phase reads about the project it is releasing."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, Self, cast, final

from punt_kit.phases.shared.json_document import json_format

if TYPE_CHECKING:
    from pathlib import Path

    from punt_kit.detected_project import ProjectInfo
    from punt_kit.phases.shared.json_document import JsonDocument, JsonText
    from punt_kit.phases.shared.ops import ReleaseOps


@dataclass(frozen=True, slots=True)
class PinTarget:
    """The version the project's own package pins move to.

    ``dry_run`` reports each pin that would move and writes nothing.
    """

    version: str
    dry_run: bool


class ReleaseMetadata(Protocol):
    """Read release metadata and rewrite the project's own package pins.

    Phases receive one from ``ReleaseOps.project``; the release's entry point
    decides which implementation that is.
    """

    def version(self) -> str:
        """Return the current version from project metadata or a Go tag.

        Raises:
            ReleaseError: Version metadata is missing or cannot be read.
            subprocess.CalledProcessError: Git could not list Go tags.
            subprocess.TimeoutExpired: Git exceeded its timeout.
            OSError: Git could not start.
        """
        ...

    def latest_tag_version(self) -> str:
        """Return the highest ``v*`` tag without its prefix, or ``0.0.0``.

        Raises:
            subprocess.CalledProcessError: Git could not list tags.
            subprocess.TimeoutExpired: Git exceeded its timeout.
            OSError: Git could not start.
        """
        ...

    def package_name(self) -> str:
        """Return the ``pyproject.toml`` project name.

        Raises:
            ReleaseError: The project name metadata is absent or invalid.
        """
        ...

    def marketplace_name(self) -> str | None:
        """Return the plugin's marketplace name; ``None`` for a non-plugin project.

        Raises:
            ReleaseError: The plugin manifest cannot be read as UTF-8 JSON.
        """
        ...

    def self_package_name(self) -> str | None:
        """Return the package name own pins use; ``None`` when there is none.

        Raises:
            ReleaseError: Name metadata is invalid or unreadable.
        """
        ...

    def package_dir(self) -> Path | None:
        """Return the ``src/`` package directory; ``None`` without a src layout."""
        ...

    def install_sh_sha(self) -> str:
        """Return the short SHA of the commit that last changed ``install.sh``.

        Raises:
            ReleaseError: No commit touched install.sh.
            subprocess.CalledProcessError: Git could not read install.sh history.
            subprocess.TimeoutExpired: Git exceeded its timeout.
            OSError: Git could not start.
        """
        ...

    def rewrite_template_pins(self, target: PinTarget) -> list[Path]:
        """Rewrite own-package pins in bundled templates; return the paths.

        In a dry run the paths are the ones that would change.

        Raises:
            ReleaseError: Package metadata or a template cannot be read.
            OSError: A template cannot be written.
        """
        ...

    def rewrite_deployed_workflow_pins(self, target: PinTarget) -> list[Path]:
        """Rewrite own-package pins in deployed workflows; return the paths.

        Call only once ``target.version`` is published to PyPI: a deployed
        workflow pinned to an unpublished version fails on its next run.

        Raises:
            ReleaseError: Package metadata or a workflow cannot be read.
            OSError: A workflow cannot be written.
        """
        ...

    def deployed_workflow_own_pins(self) -> dict[Path, list[str]]:
        """List own-package pin versions by deployed workflow.

        Raises:
            ReleaseError: Package metadata or a workflow cannot be read.
        """
        ...


class MetadataReader(Protocol):
    """Build the ``ReleaseMetadata`` for one project; ``ReleaseProject`` is one."""

    def __call__(self, info: ProjectInfo, *, ops: ReleaseOps) -> ReleaseMetadata:
        """Return the metadata reader for ``info``, running commands through ``ops``."""
        ...


@final
class ReaderSlot:
    """Hold the ``MetadataReader`` the release's entry point names.

    The release engine may not import the adapter that reads metadata, so the
    entry point puts it here and ``ReleaseOps.project`` builds through it.
    """

    __slots__ = ("_reader",)

    # None until an entry point names a reader; ``project`` refuses until then.
    _reader: MetadataReader | None

    def __new__(cls) -> Self:
        """Start empty."""
        self = super().__new__(cls)
        self._reader = None
        return self

    def use(self, reader: MetadataReader) -> None:
        """Build release metadata with ``reader`` from now on."""
        self._reader = reader

    def ready(self) -> None:
        """Return only when an entry point has named a reader.

        Raises:
            ValueError: No entry point has named a reader.
        """
        if self._reader is None:
            raise ValueError("no release metadata reader: call metadata_reader.use")

    def project(self, info: ProjectInfo, *, ops: ReleaseOps) -> ReleaseMetadata:
        """Return the named reader's metadata for ``info``.

        Raises:
            ValueError: No entry point has named a reader.
        """
        if self._reader is None:
            raise ValueError("no release metadata reader: call metadata_reader.use")
        return self._reader(info, ops=ops)


# The one slot the release CLI fills before a release runs.
metadata_reader = ReaderSlot()


class PortsFromSlots:
    """Mixin implementing ``ReleaseOps.project``, ``json`` and ``json_text``.

    Each goes through the slot the entry point fills: ``metadata_reader`` and
    ``json_format``.
    """

    __slots__ = ()

    def adapters_ready(self) -> None:
        """Return only when the entry point named both release adapters.

        Registration only: builds no reader and opens no document.

        Raises:
            ValueError: An entry point named no metadata reader or JSON format.
        """
        metadata_reader.ready()
        json_format.ready()

    def project(self, info: ProjectInfo) -> ReleaseMetadata:
        """Return the named reader's metadata for ``info``, with this object as ops.

        Raises:
            ValueError: No entry point has named a reader.
        """
        return metadata_reader.project(info, ops=cast("ReleaseOps", self))

    def json(self, path: Path) -> JsonDocument:
        """Return the JSON document at ``path``.

        Raises:
            ValueError: No entry point has named a JSON format.
        """
        return json_format.format()(path)

    def json_text(self, raw: JsonText) -> dict[str, object]:
        """Parse ``raw`` as a JSON object.

        Raises:
            ValueError: No entry point has named a JSON format.
            ReleaseError: The text is not valid JSON or is not an object.
        """
        return json_format.format().parse_text(raw)
