"""Remove obsolete managed sections from user-owned CLAUDE.md files."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Protocol, Self, final

from rich.console import Console
from rich.markup import escape

from punt_kit.claude_md import ClaudeMdImport, write_atomically
from punt_kit.errors import ReleaseError

if TYPE_CHECKING:
    from pathlib import Path

console = Console()
_PUNT_IMPORT = "@.punt-labs/punt/CLAUDE.md"


class ClaudeDocument(Protocol):
    """BOM-aware text access supplied by the initialization boundary."""

    @property
    def path(self) -> Path:
        """Return the CLAUDE.md path."""
        ...

    def read(self) -> str:
        """Read UTF-8 text without its leading BOM or newline translation."""
        ...


@final
class ClaudeMarkers:
    """Migrate legacy CLAUDE.md sections and maintain standards references."""

    __slots__ = ("_file",)

    _file: ClaudeDocument

    def __new__(cls, document: ClaudeDocument) -> Self:
        """Bind the user-owned CLAUDE.md file to update."""
        self = super().__new__(cls)
        self._file = document
        return self

    def validate(self) -> None:
        """Raise if :meth:`update` would refuse the file, before anything is written.

        Raises:
            ReleaseError: The file cannot be read as UTF-8, or it is a link to a
                file outside its directory.
        """
        self._target()
        if self._file.path.exists():
            self._file.read()

    def _target(self) -> Path:
        try:
            return ClaudeMdImport.write_target(self._file.path)
        except ValueError as exc:
            raise ReleaseError(str(exc)) from exc

    def update(self, references: str) -> list[str]:
        """Remove legacy sections and add references unless already present.

        Malformed markers skip stripping with a warning, but still add references.

        Raises:
            ReleaseError: The existing file cannot be read as UTF-8, or it is a
                link to a file outside its directory.
            OSError: The updated file cannot be written.
        """
        with ClaudeMdImport(self._file.path, _PUNT_IMPORT).locked():
            return self._update_locked(references, self._target())

    def _update_locked(self, references: str, target: Path) -> list[str]:
        if not self._file.path.exists():
            self._write(target, references + "\n")
            console.print("  [green]+[/green] Created CLAUDE.md")
            return ["CLAUDE.md"]

        existing = self._file.read()
        try:
            migrated = self.strip(existing)
        except ValueError as exc:
            console.print(
                "  [yellow]Warning:[/yellow] Skipping CLAUDE.md marker migration: "
                f"{escape(str(exc))}"
            )
            migrated = existing
        if not self._has_references(migrated):
            migrated = self._append_references(existing, migrated, references)
        if migrated == existing:
            return []
        self._write(target, migrated)
        console.print(
            "  [yellow]↻[/yellow] Updated CLAUDE.md references and legacy sections"
        )
        return ["CLAUDE.md"]

    @staticmethod
    def _write(target: Path, text: str) -> None:
        raw = target.read_bytes() if target.exists() else b""
        bom = "\ufeff" if raw.startswith(b"\xef\xbb\xbf") else ""
        write_atomically(target, bom + text)

    @staticmethod
    def _append_references(original: str, migrated: str, references: str) -> str:
        eol = "\r\n" if "\r\n" in original else "\n"
        tail = eol if original.endswith("\n") else ""
        block = references.replace("\n", eol)
        return migrated.rstrip() + eol + eol + block + tail

    @staticmethod
    def _has_references(text: str) -> bool:
        lines = text.splitlines()
        flags = ClaudeMdImport.top_level_flags(lines)
        return any(
            top
            and re.fullmatch(
                r" {0,3}##[ \t]+Standards References(?:[ \t]+#+)?[ \t]*", line
            )
            is not None
            for line, top in zip(lines, flags, strict=True)
        )

    @staticmethod
    def strip(content: str) -> str:
        """Return text outside complete, non-nested marker sections.

        Raises:
            ValueError: Markers are unmatched or nested.
        """
        kept: list[str] = []
        section: str | None = None
        lines = content.splitlines(keepends=True)
        flags = ClaudeMdImport.top_level_flags(lines)
        for line, top in zip(lines, flags, strict=True):
            marker = (
                re.fullmatch(r"<!-- punt:(begin|end) (\S+) -->", line.rstrip("\r\n"))
                if top
                else None
            )
            if marker is None:
                if section is None:
                    kept.append(line)
            elif marker[1] == "begin" and section is None:
                section = marker[2]
            elif marker[1] == "end" and section == marker[2]:
                section = None
            else:
                raise ValueError("nested or unmatched marker")
        if section is not None:
            raise ValueError("unterminated marker")
        return "".join(kept)
