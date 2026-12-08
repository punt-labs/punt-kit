"""Check that a project's README pins its own install URLs to commit SHAs."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_kit.audit_verdict import FAIL, INFO, PASS
from punt_kit.git_checkout import GitCheckout
from punt_kit.phases.shared.install_urls import InstallUrlRecognizer
from punt_kit.phases.shared.text_file import TextFile

if TYPE_CHECKING:
    from punt_kit.detect import ProjectInfo
    from punt_kit.phases.shared.install_urls import InstallUrl

    Finding = tuple[str, str, str]

LABEL = "README raw GitHub URLs use SHA pins"


@final
class ReadmePinAudit:
    """Check the README install URLs of the project described by ``info``.

    Pins are recognized by ``InstallUrlRecognizer`` under the project's own
    ``owner/repo`` (from its origin remote), the same definition the release
    writes and verifies with: another tool's install one-liner is not this
    project's pin, and a URL naming this repository on a different host is
    reported rather than ignored.
    """

    __slots__ = ("_info",)

    _info: ProjectInfo

    def __new__(cls, info: ProjectInfo) -> Self:
        """Create the audit for the project described by ``info``."""
        self = super().__new__(cls)
        self._info = info
        return self

    def findings(self) -> list[Finding]:
        """Return one finding for the README's own install URLs, or none."""
        content = self._readme_text()
        if not content:
            return []
        try:
            slug = GitCheckout(self._info.root).github_slug()
        except ValueError as exc:
            return [(INFO, "README install URL pins (not checked)", str(exc))]
        refs = InstallUrlRecognizer.for_slug(slug).scan(content)
        if not refs:
            return []
        if problems := self._problems(refs, slug):
            return [(FAIL, LABEL, "; ".join(problems))]
        return [(PASS, LABEL, f"{len(refs)} URL(s) checked")]

    def _readme_text(self) -> str:
        """Return the README text, or "" when it has no README or no install URL."""
        readme = self._info.root / "README.md"
        if not readme.exists():
            return ""
        content = TextFile(readme).read()
        # The recognizer ignores case, so the cheap pre-filter must too.
        lowered = content.lower()
        if "install.sh" in lowered or "raw.githubusercontent.com" in lowered:
            return content
        return ""

    @staticmethod
    def _branch_refs(refs: list[InstallUrl]) -> list[str]:
        """Return the refs on this repository that name a branch or tag."""
        return sorted({r.segment for r in refs if r.is_trusted and not r.is_sha_pin})

    @staticmethod
    def _untrusted_urls(refs: list[InstallUrl]) -> list[str]:
        """Return the URLs naming this repository on another host."""
        return sorted({r.url for r in refs if not r.is_trusted})

    @classmethod
    def _problems(cls, refs: list[InstallUrl], slug: str) -> list[str]:
        """Describe what is wrong with ``refs``, one phrase per kind of problem."""
        problems: list[str] = []
        if branches := cls._branch_refs(refs):
            problems.append(f"Branch or tag refs found: {', '.join(branches)}")
        if untrusted := cls._untrusted_urls(refs):
            problems.append(
                f"Not on raw.githubusercontent.com/{slug}: {', '.join(untrusted)}"
            )
        return problems
