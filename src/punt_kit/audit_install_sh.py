"""Check a hybrid project's ``install.sh`` for `punt repo audit` (distribution.md).

The installer must run in strict mode, set the plugin up (marketplace refresh
and the SSH fallback) and verify the install with the CLI's doctor. The plugin
steps may be delegated to the CLI's own ``install`` command.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Self, final

from punt_kit.audit_verdict import FAIL, PASS
from punt_kit.phases.shared.text_file import TextFile

if TYPE_CHECKING:
    from punt_kit.detected_project import ProjectInfo

    Finding = tuple[str, str, str]

DELEGATED = "delegated to the CLI's install command"
OR_DELEGATE = ', or a line running "$BINARY" install that does it'


@final
class InstallScriptAudit:
    """Checks the ``install.sh`` of the project described by ``info``."""

    __slots__ = ("_info",)

    _info: ProjectInfo

    def __new__(cls, info: ProjectInfo) -> Self:
        """Create the audit for the project described by ``info``."""
        self = super().__new__(cls)
        self._info = info
        return self

    def findings(self) -> list[Finding]:
        """Return one finding per install.sh rule; none for a non-hybrid project."""
        if not self._info.is_hybrid:
            return []
        if not (install_sh := self._info.root / "install.sh").exists():
            return [(FAIL, "install.sh exists", "Hybrid project requires install.sh")]
        content = TextFile(install_sh).read()
        return [(PASS, "install.sh exists", "")] + [
            (PASS, label, ok_detail) if satisfied else (FAIL, label, missing)
            for label, (satisfied, ok_detail, missing) in self._rules(content).items()
        ]

    def _rules(self, content: str) -> dict[str, tuple[bool, str, str]]:
        """Map each rule's label to (satisfied, detail when met, detail when not)."""
        delegates = self._delegates(content)
        refreshes = "marketplace update" in content or "marketplace_update" in content
        fallback = "insteadOf" in content
        binaries = ", ".join(self._info.cli_commands)
        return {
            "install.sh has strict mode": (
                "set -eu" in content,
                "set -eu",
                "Missing set -eu",
            ),
            "install.sh refreshes marketplace": (
                refreshes or delegates,
                DELEGATED if delegates and not refreshes else "",
                f"Missing marketplace update step (DES-003){OR_DELEGATE}",
            ),
            "install.sh has SSH fallback": (
                fallback or delegates,
                DELEGATED if delegates and not fallback else "",
                f"Missing HTTPS fallback for SSH{OR_DELEGATE}",
            ),
            "install.sh runs doctor": (
                self._runs("doctor", content),
                "",
                'Missing doctor verification step: expected a line running "$BINARY"'
                f" doctor or one of: {binaries}",
            ),
        }

    def _delegates(self, content: str) -> bool:
        """Return whether a line runs the CLI's own ``install`` command.

        Only ``"$BINARY"`` (or ``${BINARY}``, after an optional directory such
        as ``"$INSTALL_DIR/"``) or one of the project's CLI names counts as the
        CLI: ``install`` is also a subcommand of coreutils, pipx and npm, so
        ``$SUDO install`` or ``"$PIPX" install`` does not count. A run with
        ``--help``, ``-h``, ``--dry-run`` or ``--no-plugin`` anywhere on the
        line does no plugin step, so it does not count either.
        """
        names = "|".join(map(re.escape, self._info.cli_commands)) or "(?!)"
        cli = rf'"?(?:[\w./${{}}-]*/)?(?:\$BINARY|\$\{{BINARY\}}|{names})"?'
        pattern = (
            rf"^[ \t]*(?:if[ \t]+)?(?:![ \t]+)?{cli}[ \t]+install(?=[ \t;|&)]|$)"
            r"(?![^\n]*[ \t](?:--help|-h|--dry-run|--no-plugin)(?=[ \t;|&)=]|$))"
        )
        return re.search(pattern, content, re.MULTILINE) is not None

    def _runs(self, subcommand: str, content: str) -> bool:
        """Return whether a line of ``content`` runs the CLI's ``subcommand``.

        The first token (quoted or not, optionally after ``if``) must contain a
        ``$`` (``"$BINARY"``, ``"$INSTALL_DIR/$BINARY"``) or end with one of the
        project's CLI names; ``echo doctor``, ``# run doctor``, and a printf do
        not match. ``subcommand`` must be the whole argument: followed by
        whitespace, a shell operator, or the end of the line, so
        ``doctor-check`` is a different subcommand, not a run of ``doctor``.
        """
        names = "|".join(map(re.escape, self._info.cli_commands)) or "(?!)"
        binary = rf'"?(?:[\w./{{}}-]*\$[\w$./{{}}-]*|(?:[\w./-]*/)?(?:{names}))"?'
        pattern = (
            rf"^[ \t]*(?:if[ \t]+)?{binary}[ \t]+{re.escape(subcommand)}(?=[ \t;|&)]|$)"
        )
        return re.search(pattern, content, re.MULTILINE) is not None
