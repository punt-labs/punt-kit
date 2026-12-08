"""Run the audited project's Markdown lint for `punt repo audit`, when asked.

markdownlint-cli2 loads the project's own config, and that config may be
JavaScript (``.markdownlint-cli2.cjs``, custom rules), so linting runs the
audited repository's code. The lint is therefore off unless the caller opts
in, and the pinned version keeps npx from fetching whatever the registry
serves that day.
"""

from __future__ import annotations

import shutil
import subprocess
from typing import TYPE_CHECKING, Self, final

from punt_kit.audit_verdict import FAIL, INFO, PASS

if TYPE_CHECKING:
    from punt_kit.detect import ProjectInfo

    Finding = tuple[str, str, str]

MARKDOWNLINT_CLI2 = "markdownlint-cli2@0.24.2"
SKIPPED = (
    INFO,
    "Markdown lint (skipped)",
    "pass --lint-markdown to run it; it executes the repo's own "
    "markdownlint config and custom rules",
)


@final
class MarkdownLintAudit:
    """Lint the tracked Markdown of the project described by ``info``."""

    __slots__ = ("_info", "_run")

    _info: ProjectInfo
    _run: bool

    def __new__(cls, info: ProjectInfo, *, run: bool) -> Self:
        """Create the audit; it runs the lint only when ``run`` is true."""
        self = super().__new__(cls)
        self._info = info
        self._run = run
        return self

    def findings(self) -> list[Finding]:
        """Return the lint result, or one INFO line saying why it did not run."""
        if not self._run:
            return [SKIPPED]
        npx = shutil.which("npx")
        if npx is None:
            return [
                (INFO, "Markdown lint (npx not available)", "Install Node.js to run")
            ]
        tracked = self._tracked_markdown()
        if not tracked:
            return [(INFO, "Markdown lint (no tracked .md files)", "")]
        return self._lint(npx, tracked)

    def _lint(self, npx: str, tracked: list[str]) -> list[Finding]:
        """Run the pinned linter over ``tracked`` and report its verdict."""
        try:
            result = subprocess.run(
                [npx, "--yes", MARKDOWNLINT_CLI2, *tracked],
                cwd=str(self._info.root),
                capture_output=True,
                text=True,
                timeout=60,
            )
        except subprocess.TimeoutExpired:
            return [(INFO, "Markdown lint (timed out)", "")]
        except OSError:
            return [(INFO, "Markdown lint (could not run)", "")]
        return self._verdict(result, len(tracked))

    @staticmethod
    def _verdict(
        result: subprocess.CompletedProcess[str], checked: int
    ) -> list[Finding]:
        """Turn the linter's exit status and output into one finding."""
        if result.returncode == 0:
            return [(PASS, "Markdown lint passes", f"{checked} file(s) checked")]
        errors = [
            line
            for line in result.stdout.splitlines()
            if " error " in line or "MD0" in line
        ]
        return [
            (
                FAIL,
                "Markdown lint passes",
                f"{len(errors)} error(s) — run: npx {MARKDOWNLINT_CLI2} '**/*.md'",
            )
        ]

    def _tracked_markdown(self) -> list[str]:
        """Return the git-tracked Markdown files, so scratch files are not linted."""
        try:
            result = subprocess.run(
                ["git", "ls-files", "--cached", "*.md", "**/*.md"],
                cwd=str(self._info.root),
                capture_output=True,
                text=True,
                timeout=5,
            )
        except (subprocess.TimeoutExpired, OSError):
            return []
        if result.returncode != 0:
            return []
        return [f for f in result.stdout.strip().splitlines() if f.endswith(".md")]
