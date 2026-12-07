"""Resolve a GitHub origin and probe its branch governance."""

from __future__ import annotations

import json
import subprocess
from typing import TYPE_CHECKING, Self, cast, final
from urllib.parse import quote

from punt_kit.phases.shared.branch_governance import BranchGovernance
from punt_kit.phases.shared.errors import RemoteLookupError
from punt_kit.phases.shared.repo_slug import RepoSlug

if TYPE_CHECKING:
    from pathlib import Path

    from punt_kit.phases.shared.ops import ReleaseOps

# ``git remote get-url`` exits 2 for a remote that is not configured (git's
# usage-error code), and 128 for every fatal error, in any locale.
_NO_SUCH_REMOTE = 2


@final
class GithubRepo:
    """Inspect the GitHub repository named by a checkout's origin."""

    __slots__ = ("_ops", "_root")

    _root: Path
    _ops: ReleaseOps

    def __new__(cls, root: Path, *, ops: ReleaseOps) -> Self:
        """Bind GitHub queries to a local checkout."""
        self = super().__new__(cls)
        self._root = root
        self._ops = ops
        return self

    def slug_text(self) -> str | None:
        """Return the GitHub origin as ``owner/repo``, or ``None`` if absent.

        Raises:
            ValueError: The GitHub origin URL or its repository path is malformed.
            RemoteLookupError: Git could not query the origin.
        """
        slug = self.slug()
        return None if slug is None else str(slug)

    def slug(self) -> RepoSlug | None:
        """Resolve the GitHub slug of the ``origin`` remote.

        Return ``None`` for an absent or non-GitHub origin, or for a GitHub
        URL that names no repository path.

        Raises:
            ValueError: The GitHub origin URL or its repository path is malformed.
            RemoteLookupError: Git failed to query the origin.
        """
        argv = ["git", "remote", "get-url", "origin"]
        try:
            result = self._ops.run(argv, cwd=str(self._root), check=False)
        except subprocess.TimeoutExpired as exc:
            msg = f"{' '.join(argv)} timed out after {exc.timeout}s in {self._root}"
            raise RemoteLookupError(msg) from exc
        except OSError as exc:
            msg = f"{' '.join(argv)} could not be run: {exc}"
            raise RemoteLookupError(msg) from exc
        if result.returncode == _NO_SUCH_REMOTE:
            return None
        if result.returncode != 0:
            msg = f"{' '.join(argv)} failed in {self._root}: {result.stderr.strip()}"
            raise RemoteLookupError(msg)
        return RepoSlug.from_remote_url(result.stdout)

    def branch_protection(
        self, gh: str, owner: str, repo_name: str, branch: str
    ) -> BranchGovernance:
        """Read ``branch``'s protection rule and the checks it requires.

        ``gh api .../branches/{branch}/protection`` returns HTTP 404 with the
        message body ``"Branch not protected"`` when no protection rule is
        configured. The SAME endpoint also 404s when the token lacks
        ``admin:repo`` permissions on a repo that DOES have protection —
        with a different error message (typically ``"Not Found"`` or an
        HTTP-401 that gh surfaces as 404). Distinguishing the two requires
        the explicit ``"branch not protected"`` marker: any 404 without
        that marker is ambiguous and falls through as governed, with no
        required check names, along with every other failure mode (network,
        rate limit, timeout, wrong scope). Fail-safe direction: the
        isRequired-only wait behavior is preserved for anything we cannot
        confirm is genuinely unprotected.
        """
        # The classic endpoint takes the branch as one path segment, so its
        # slashes must be encoded too (``release/1.x`` -> ``release%2F1.x``).
        segment = quote(branch, safe="")
        path = f"repos/{owner}/{repo_name}/branches/{segment}/protection"
        try:
            result = self._ops.run(
                [gh, "api", path],
                cwd=str(self._root),
                check=False,
            )
        except subprocess.TimeoutExpired:
            return BranchGovernance(governed=True)
        if result.returncode == 0:
            return BranchGovernance.from_protection(self._decoded(result.stdout))
        combined = (result.stderr + result.stdout).lower()
        return BranchGovernance(governed="branch not protected" not in combined)

    def ruleset(
        self, gh: str, owner: str, repo_name: str, branch: str
    ) -> BranchGovernance:
        """Read the active ruleset rules for ``branch`` and the checks they require.

        ``gh api repos/{owner}/{repo}/rules/branches/{branch}`` returns the list
        of *active* rules for the branch — a JSON array, empty when no
        ruleset targets it. This is a distinct mechanism from classic branch
        protection: a repo can be fully governed (required status checks,
        required conversation resolution) by a ruleset while
        ``branch_protection`` reports "branch not protected", because the
        legacy endpoint only ever sees the legacy feature.

        Fail-safe direction matches ``branch_protection``: any failure to
        positively confirm a ruleset (timeout, non-zero exit, unparsable
        body) reports ungoverned rather than risk suppressing the "no branch
        protection" warning on a repo that turns out to be genuinely
        unprotected.
        """
        path = f"repos/{owner}/{repo_name}/rules/branches/{self._ref(branch)}"
        try:
            result = self._ops.run(
                [gh, "api", path],
                cwd=str(self._root),
                check=False,
            )
        except subprocess.TimeoutExpired:
            return BranchGovernance(governed=False)
        if result.returncode != 0:
            return BranchGovernance(governed=False)
        rules = self._decoded(result.stdout)
        if not isinstance(rules, list):
            return BranchGovernance(governed=False)
        return BranchGovernance.from_rules(cast("list[object]", rules))

    @staticmethod
    def _ref(branch: str) -> str:
        """Percent-encode ``branch`` for a REST path, keeping its slashes.

        An unencoded ``#``, ``?`` or ``%`` would end the path or change it, so
        GitHub would answer for another branch.
        """
        return quote(branch, safe="/")

    @staticmethod
    def _decoded(body: str) -> object:
        """Decode a JSON response body; a body that is not JSON decodes to ``{}``."""
        try:
            return cast("object", json.loads(body))
        except json.JSONDecodeError:
            return {}
