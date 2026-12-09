"""Run the audited project's Markdown lint for `punt repo audit`, when asked.

markdownlint-cli2 loads the project's own config, and that config may be
JavaScript (``.markdownlint-cli2.cjs``, custom rules), so linting runs the
audited repository's code. The lint is therefore off unless the caller opts
in. The pinned version keeps npx from fetching whatever the registry serves
that day; it does not stop the repository's own npm config (``.npmrc``,
``node_modules``) from choosing the code npx runs, so the flag is for
trusted checkouts only.

Once the caller asks for the lint, a lint that could not run is a failure,
not a note: npx missing, a linter crash, a timeout and a git error each
fail the audit and name their cause.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from typing import TYPE_CHECKING, Self, final

from punt_kit.audit_verdict import FAIL, INFO, PASS

if TYPE_CHECKING:
    from punt_kit.detected_project import ProjectInfo

    Finding = tuple[str, str, str]

MARKDOWNLINT_CLI2 = "markdownlint-cli2@0.24.2"
LINT_TIMEOUT_SECONDS = 60
# markdownlint-cli2's default formatter: "file.md:3[:col] error MD013/line-length ...".
DIAGNOSTIC = re.compile(r"^\S.*?:\d+(?::\d+)? error MD\d+/")
# The glob characters whose backslash escape markdownlint-cli2 0.24.2 keeps;
# it turns every other backslash into "/", so escaping more breaks the path.
_GLOB_SPECIAL = re.compile(r"([$()*+?\[\]^])")
# Characters no glob form can carry through markdownlint-cli2: a name holding
# one is passed as a ":" literal path, which skips the repository's ignores.
_UNGLOBBABLE = frozenset("\\{}")
# A brace list ("{x,y}") that markdownlint-cli2 expands even in a literal path.
_BRACE_LIST = re.compile(r"\{[^}]*,[^}]*\}")
RAN = "Markdown lint ran"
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
        """Return the lint result, or one line saying why it did not run."""
        if not self._run:
            return [SKIPPED]
        npx = shutil.which("npx")
        if npx is None:
            return [(FAIL, RAN, "npx not found; install Node.js")]
        try:
            tracked = self._tracked_markdown()
        except ValueError as exc:
            return [(FAIL, RAN, str(exc))]
        if not tracked:
            return [(INFO, "Markdown lint (no tracked .md files)", "")]
        return self._lint(npx, tracked)

    def _lint(self, npx: str, tracked: list[str]) -> list[Finding]:
        """Run the pinned linter over ``tracked`` and report its verdict.

        Each path is passed as a glob with its glob characters escaped, so a
        name holding ``[``, ``*`` or a leading ``!`` matches only itself, and
        the repository's own ``ignores`` still apply. A literal ``:`` path
        would bypass those ignores and lint files the repository excludes.
        """
        try:
            result = subprocess.run(
                [npx, "--yes", MARKDOWNLINT_CLI2, *map(self._glob_escaped, tracked)],
                cwd=str(self._info.root),
                capture_output=True,
                text=True,
                timeout=LINT_TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired:
            return [
                (
                    FAIL,
                    RAN,
                    f"markdownlint-cli2 did not finish in {LINT_TIMEOUT_SECONDS}s",
                )
            ]
        except OSError as exc:
            return [(FAIL, RAN, f"could not start npx: {exc}")]
        return self._verdict(result, len(tracked))

    @staticmethod
    def _verdict(
        result: subprocess.CompletedProcess[str], checked: int
    ) -> list[Finding]:
        """Turn the linter's exit status and output into one finding.

        markdownlint-cli2 exits 1 for lint errors, which it writes to stderr
        one per line, and 2 when it cannot run at all (a broken config, a
        throwing custom rule). npx also exits 1 when it cannot fetch the
        package, with no error line, so exit 1 counts as lint errors only
        when stderr names some.
        """
        if result.returncode == 0:
            return [
                (
                    PASS,
                    "Markdown lint passes",
                    f"{checked} tracked file(s), less the repo's ignores",
                )
            ]
        errors = MarkdownLintAudit._diagnostics(result.stderr)
        if result.returncode == 1 and errors:
            return [
                (
                    FAIL,
                    "Markdown lint passes",
                    f"{errors} error(s) — run: npx {MARKDOWNLINT_CLI2} '**/*.md'",
                )
            ]
        first = MarkdownLintAudit._first_line(result)
        return [(FAIL, RAN, f"markdownlint-cli2 exited {result.returncode}: {first}")]

    @staticmethod
    def _glob_escaped(path: str) -> str:
        """Return the markdownlint-cli2 argument that lints *path* and only it.

        A glob keeps the repository's ignores in force. A leading ``!`` or
        ``#`` would negate or comment the pattern and a leading ``:`` would
        mark a literal path, so those get ``./`` or a backslash in front. A name
        no glob can carry is passed as a ``:`` literal path instead.
        """
        if not _UNGLOBBABLE.isdisjoint(path):
            return f":{path}"
        escaped = _GLOB_SPECIAL.sub(r"\\\1", path)
        if escaped.startswith(("!", "#")):
            return f"./{escaped}"
        if escaped.startswith(":"):
            return f"\\{escaped}"
        return escaped

    @staticmethod
    def _diagnostics(stderr: str) -> int:
        """Count the lint error lines markdownlint-cli2 wrote to *stderr*."""
        return sum(1 for line in stderr.splitlines() if DIAGNOSTIC.match(line))

    @staticmethod
    def _first_line(result: subprocess.CompletedProcess[str]) -> str:
        """Return the first line the failed run printed, stderr before stdout."""
        output = result.stderr.strip() or result.stdout.strip()
        return next(iter(output.splitlines()), "no output")

    def _tracked_markdown(self) -> list[str]:
        """Return the tracked Markdown files present on disk, so scratch is not linted.

        A sparse checkout or an unstaged deletion keeps a path in the index,
        and markdownlint-cli2 aborts on a missing literal path, so only files
        on disk are linted.

        Raises:
            ValueError: git could not list the files, with git's reason; or a
                tracked name is not valid UTF-8, which Node cannot receive.
        """
        names = self._listed()
        for name in names:
            if reason := self._unsendable(name):
                msg = f"cannot pass {ascii(name)} to markdownlint-cli2: {reason}"
                raise ValueError(msg)
        return [name for name in names if (self._info.root / name).is_file()]

    @staticmethod
    def _unsendable(name: str) -> str:
        """Return why markdownlint-cli2 cannot be given *name*, or "" when it can.

        Node decodes its arguments as UTF-8, and markdownlint-cli2 expands a
        comma inside braces even in a literal path, so neither reaches the
        linter as the file it names.
        """
        try:
            name.encode("utf-8")
        except UnicodeEncodeError:
            return "its name is not valid UTF-8"
        if _BRACE_LIST.search(name):
            return "the linter expands a comma inside braces into other names"
        return ""

    def _listed(self) -> list[str]:
        """Return the Markdown paths in git's index.

        ``core.fsmonitor`` is turned off so a copied checkout's ``.git/config``
        cannot name a command for git to run. ``-z`` lists names unquoted, so
        a non-ASCII name such as ``café.md`` is kept, and ``surrogateescape``
        decodes a name that is not UTF-8 instead of failing.

        Raises:
            ValueError: git could not list the files, with git's reason.
        """
        try:
            result = subprocess.run(
                [
                    "git",
                    "-c",
                    "core.fsmonitor=false",
                    "ls-files",
                    "-z",
                    "--cached",
                    "*.md",
                    "**/*.md",
                ],
                cwd=str(self._info.root),
                capture_output=True,
                text=True,
                errors="surrogateescape",
                timeout=5,
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError("git ls-files failed: timed out after 5s") from exc
        except OSError as exc:
            raise ValueError(f"git ls-files failed: {exc}") from exc
        if result.returncode != 0:
            raise ValueError(f"git ls-files failed: {result.stderr.strip()}")
        return [f for f in result.stdout.split("\0") if f.endswith(".md")]
