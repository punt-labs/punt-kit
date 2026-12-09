"""JSON documents as the release phases and the audit see them."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, Self, final

if TYPE_CHECKING:
    from pathlib import Path


@dataclass(frozen=True, slots=True)
class JsonText:
    """JSON text that did not come from a file on disk.

    ``source`` labels it in diagnostics, for example ``v1.2.0:plugin.json``
    for a manifest read with ``git show``.
    """

    text: str
    source: str


class JsonDocument(Protocol):
    """One JSON file: read it, and write it back in its own conventions."""

    def load(self) -> object:
        """Parse the file.

        Raises:
            ReleaseError: The file is unreadable or not valid UTF-8 JSON.
        """
        ...

    def load_object(self) -> dict[str, object]:
        """Parse a file that must hold a JSON object.

        Raises:
            ReleaseError: The file is unreadable, not JSON, or not an object.
        """
        ...

    def save(self, data: object) -> None:
        """Write ``data`` back with the newline conventions of the last load.

        Raises:
            OSError: The file cannot be written.
        """
        ...


class JsonFormat(Protocol):
    """Open JSON files and parse JSON text; ``JsonFile`` is one."""

    def __call__(self, path: Path) -> JsonDocument:
        """Return the document at ``path``."""
        ...

    def parse_text(self, raw: JsonText) -> dict[str, object]:
        """Parse ``raw``, which must hold a JSON object.

        Raises:
            ReleaseError: The text is not valid JSON or is not an object.
        """
        ...


@final
class JsonSlot:
    """Hold the ``JsonFormat`` an entry point names.

    Application code may not import the adapter that reads files, so the
    entry point puts it here and ``ReleaseOps`` reads JSON through it. It
    covers the JSON the release phases read; adapters such as
    ``ReleaseProject``, ``PluginSwap`` and ``detect`` read through
    ``JsonFile`` directly.
    """

    __slots__ = ("_format",)

    # None until an entry point names a format; every use refuses until then.
    _format: JsonFormat | None

    def __new__(cls) -> Self:
        """Start empty."""
        self = super().__new__(cls)
        self._format = None
        return self

    def use(self, json_format: JsonFormat) -> None:
        """Read and write JSON with ``json_format`` from now on."""
        self._format = json_format

    def ready(self) -> None:
        """Return only when an entry point has named a format.

        Registration only: no file is opened and no format is called.

        Raises:
            ValueError: No entry point has named one.
        """
        if self._format is None:
            raise ValueError("no JSON format: call json_format.use")

    def format(self) -> JsonFormat:
        """Return the named format.

        Raises:
            ValueError: No entry point has named one.
        """
        if self._format is None:
            raise ValueError("no JSON format: call json_format.use")
        return self._format


# The one slot the release CLI fills before a release runs.
json_format = JsonSlot()
