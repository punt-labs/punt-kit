"""Resolve release metadata and rewrite self-referential package pins."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Self, cast, final

from punt_kit.phases.shared.json_file import JsonFile
from punt_kit.phases.shared.text_file import TextFile

if TYPE_CHECKING:
    from pathlib import Path

    from punt_kit.detected_project import ProjectInfo
    from punt_kit.phases.shared.ops import ReleaseOps
    from punt_kit.phases.shared.release_metadata import PinTarget

# Bundled workflows pin their own CLI so deployment never runs an unpinned
# release in a customer's CI.
_TEMPLATE_PIN_GLOBS: tuple[str, ...] = (
    "src/**/data/*.yml",
    "src/**/data/*.yaml",
    "plugin/**/*.yml",
    "plugin/**/*.yaml",
)

# Deployed workflows may run during the release, so their pins can only
# advance after the target version is available on PyPI.
_DEPLOYED_WORKFLOW_GLOBS: tuple[str, ...] = (
    ".github/workflows/*.yml",
    ".github/workflows/*.yaml",
)

# A self-referential ``uvx --from <punt-pkg>==X.Y.Z`` pin. The own-package
# guard (``normalize_package_name(pkg) == own_key``) is applied by each caller,
# so a foreign ``punt-*`` pin matches here but is never rewritten or verified
# as this project's own.
_OWN_PIN_RE = re.compile(
    r"uvx --from (?P<pkg>[Pp]unt[-_.][A-Za-z0-9._-]+)"
    r"==(?P<ver>[0-9]+\.[0-9]+\.[0-9]+)"
)


def normalize_package_name(name: str) -> str:
    """PEP 503 normalization key: case- and separator-insensitive.

    PyPI treats ``-``, ``_``, and ``.`` as equivalent separators and names as
    case-insensitive, so ``punt_biff`` and ``Punt-Biff`` both name the same
    package as ``punt-biff``. Comparing raw strings would leave a pin stale
    whenever a template spells the name with a different separator or case
    than ``pyproject.toml``.

    Pure string transform — legitimate PY-OO-7 exception: useful independent
    of any project, shares no vocabulary with ``ReleaseProject``'s fields.
    """
    return re.sub(r"[-_.]+", "-", name).lower()


@final
class ReleaseProject:
    """Read release metadata for a detected project."""

    __slots__ = ("_info", "_ops")

    _info: ProjectInfo
    _ops: ReleaseOps

    def __new__(cls, info: ProjectInfo, *, ops: ReleaseOps) -> Self:
        """Wrap detected project metadata with release-specific operations."""
        self = super().__new__(cls)
        self._info = info
        self._ops = ops
        return self

    def version(self) -> str:
        """Extract the current version from project metadata or a Go tag.

        Raises:
            ReleaseError: Version metadata is missing or cannot be read.
            subprocess.CalledProcessError: Git could not list Go tags.
            subprocess.TimeoutExpired: Git exceeded its timeout.
            OSError: Git could not start.
        """
        info = self._info
        if info.language == "go":
            return self.latest_tag_version()
        if info.pyproject is None:
            if info.is_plugin:
                data = cast("dict[str, object]", JsonFile(info.plugin_manifest).load())
                version = data.get("version")
                if not isinstance(version, str):
                    self._ops.fail(f"No version in {info.plugin_manifest}")
                return version
            self._ops.fail("No pyproject.toml found")
        project = info.pyproject.get("project")
        if not isinstance(project, dict):
            self._ops.fail("No [project] section in pyproject.toml")
        version = cast("dict[str, object]", project).get("version")
        if not isinstance(version, str):
            self._ops.fail("No version in pyproject.toml [project]")
        return version

    def latest_tag_version(self) -> str:
        """Return the highest version-sorted ``v*`` tag without its prefix.

        Return ``0.0.0`` if no such tag exists.

        Raises:
            subprocess.CalledProcessError: Git could not list tags.
            subprocess.TimeoutExpired: Git exceeded its timeout.
            OSError: Git could not start.
        """
        result = self._ops.run(
            ["git", "tag", "--list", "v*", "--sort=-v:refname"],
            cwd=str(self._info.root),
        )
        tags = result.stdout.strip().splitlines()
        if not tags:
            return "0.0.0"
        return tags[0].removeprefix("v")

    def package_name(self) -> str:
        """Extract the package name from pyproject.toml.

        Raises:
            ReleaseError: The project name metadata is absent or invalid.
        """
        info = self._info
        if info.pyproject is None:
            self._ops.fail("No pyproject.toml found")
        project = info.pyproject.get("project")
        if not isinstance(project, dict):
            self._ops.fail("No [project] section in pyproject.toml")
        name = cast("dict[str, object]", project).get("name")
        if not isinstance(name, str):
            self._ops.fail("No name in pyproject.toml [project]")
        return name

    def marketplace_name(self) -> str | None:
        """Return the plugin's marketplace-visible name for lookup.

        Marketplace entries in ``claude-plugins/.claude-plugin/marketplace.json``
        use the plugin's short name (``punt``, ``vox``, ``lux``), not the PyPI
        distribution name (``punt-kit``). The name lives in the project's own
        plugin.json; because phase 2 runs before the phase 4 plugin swap that
        strips the ``-dev`` suffix, the on-disk manifest reads ``punt-dev`` /
        ``vox-dev`` etc., and the ``-dev`` must be dropped before comparison.
        ``None`` for non-plugin projects — they have no marketplace entry to
        match against.

        Raises:
            ReleaseError: The plugin manifest cannot be read as UTF-8 JSON.
        """
        info = self._info
        if not info.is_plugin:
            return None
        data = cast("dict[str, object]", JsonFile(info.plugin_manifest).load())
        name = data.get("name")
        if not isinstance(name, str):
            return None
        return name.removesuffix("-dev")

    def self_package_name(self) -> str | None:
        """Return the project's own PyPI package name for self-referential pins.

        Prefers ``pyproject.toml [project] name``. Falls back to the ``name``
        field in the plugin manifest for plugin-only projects that have no
        ``pyproject.toml`` at all — stripped of a trailing ``-dev``, since
        phase 2 runs before the phase 4 plugin swap and the manifest on disk
        still names the dev shell (e.g. ``punt-dev``), not the production
        package a bundled template pins against. ``None`` for non-Python,
        non-plugin projects (e.g. Go CLIs) — there is no self-referential
        package name to match template pins against, and that absence is
        expected, not an error.

        Raises:
            ReleaseError: The project name metadata is absent or invalid, or
                the plugin manifest cannot be read as UTF-8 JSON.
        """
        info = self._info
        if info.pyproject is not None:
            return self.package_name()
        if info.is_plugin:
            data = cast("dict[str, object]", JsonFile(info.plugin_manifest).load())
            name = data.get("name")
            if isinstance(name, str):
                return name.removesuffix("-dev")
        return None

    def package_dir(self) -> Path | None:
        """Find the Python package directory (src layout)."""
        src_dir = self._info.root / "src"
        if not src_dir.is_dir():
            return None
        for child in sorted(src_dir.iterdir()):
            if child.is_dir() and (child / "__init__.py").exists():
                return child
        return None

    def install_sh_sha(self) -> str:
        """Get the short SHA of the commit that last modified install.sh.

        This is the correct SHA for install URL pinning. Using the tag SHA
        is wrong for hybrid projects because the tag sits on the
        "prepare plugin for release" commit, which comes *after* the
        version-bump commit that actually changes install.sh.

        Raises:
            ReleaseError: No commit touched install.sh.
            subprocess.CalledProcessError: Git could not read install.sh history.
            subprocess.TimeoutExpired: Git exceeded its timeout.
            OSError: Git could not start.
        """
        result = self._ops.run(
            ["git", "log", "-1", "--format=%h", "--", "install.sh"],
            cwd=str(self._info.root),
        )
        sha = result.stdout.strip()
        if not sha:
            self._ops.fail("No commit found that touches install.sh")
        return sha

    def rewrite_template_pins(self, target: PinTarget) -> list[Path]:
        """Rewrite own-package pins in bundled templates.

        Returns:
            Paths changed, or paths that would change in a dry run.

        Raises:
            ReleaseError: Package metadata or a template cannot be read.
            OSError: A template cannot be written.
        """
        return self._rewrite_own_pins(_TEMPLATE_PIN_GLOBS, target)

    def rewrite_deployed_workflow_pins(self, target: PinTarget) -> list[Path]:
        """Rewrite own-package pins in deployed ``.github/workflows``.

        Call only once ``target.version`` is published to PyPI.

        Returns:
            Paths changed, or paths that would change in a dry run.

        Raises:
            ReleaseError: Package metadata or a workflow cannot be read.
            OSError: A workflow cannot be written.
        """
        return self._rewrite_own_pins(_DEPLOYED_WORKFLOW_GLOBS, target)

    def deployed_workflow_own_pins(self) -> dict[Path, list[str]]:
        """List own-package pin versions by deployed workflow.

        Read-only counterpart to :meth:`rewrite_deployed_workflow_pins`, for
        Phase 11 to verify the post-publish bump actually landed. Keyed by the
        repo-relative path; files with no own-package pin are omitted. Foreign
        ``punt-*`` pins are excluded, matching the rewrite's own-package guard.

        Raises:
            ReleaseError: Package metadata or a workflow cannot be read.
        """
        own_pkg = self.self_package_name()
        if own_pkg is None:
            return {}
        own_key = normalize_package_name(own_pkg)
        found: dict[Path, list[str]] = {}
        seen: set[Path] = set()
        for pattern in _DEPLOYED_WORKFLOW_GLOBS:
            for path in sorted(self._info.root.glob(pattern)):
                if path in seen or not path.is_file():
                    continue
                seen.add(path)
                versions = [
                    m.group("ver")
                    for m in _OWN_PIN_RE.finditer(TextFile(path).read())
                    if normalize_package_name(m.group("pkg")) == own_key
                ]
                if versions:
                    found[path.relative_to(self._info.root)] = versions
        return found

    def _rewrite_own_pins(
        self, globs: tuple[str, ...], target: PinTarget
    ) -> list[Path]:
        """Rewrite self-referential ``uvx --from <own-pkg>==X.Y.Z`` pins.

        Scans ``globs`` under the project root. Only pins matching the
        project's own package name are rewritten — pins for other ``punt-*``
        packages are a deliberate supply-chain guarantee, not a stylistic
        preference, and are left untouched. This is the single definition of
        that guard for every caller.
        """
        info = self._info
        version = target.version
        own_pkg = self.self_package_name()
        if own_pkg is None:
            return []
        own_key = normalize_package_name(own_pkg)

        def _replace(match: re.Match[str]) -> str:
            if normalize_package_name(match.group("pkg")) != own_key:
                return match.group(0)
            return f"uvx --from {own_pkg}=={version}"

        changed: list[Path] = []
        seen: set[Path] = set()
        for pattern in globs:
            for path in sorted(info.root.glob(pattern)):
                if path in seen or not path.is_file():
                    continue
                seen.add(path)
                content = TextFile(path).read()
                new_content = _OWN_PIN_RE.sub(_replace, content)
                if new_content == content:
                    continue
                rel = path.relative_to(info.root)
                if target.dry_run:
                    self._ops.dry(f"{rel}: uvx --from {own_pkg}=={version}")
                else:
                    TextFile(path).write(new_content)
                    self._ops.ok(f"{rel}: uvx --from {own_pkg}=={version}")
                changed.append(path)
        return changed
