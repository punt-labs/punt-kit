"""Verify the version in every file that pins the release version (phase 11)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, cast, final

from punt_kit.phases.phase11_checks import VerificationCheck
from punt_kit.phases.shared.json_file import JsonFile
from punt_kit.phases.shared.module_version import (
    ComputedVersion,
    LiteralVersion,
    ModuleVersion,
    UnpinnableVersionError,
)
from punt_kit.phases.shared.project_info import ReleaseProject
from punt_kit.phases.shared.text_file import TextFile
from punt_kit.phases.shared.version_assignment import VersionAssignment

if TYPE_CHECKING:
    from punt_kit.detected_project import ProjectInfo
    from punt_kit.phases.shared.ops import ReleaseOps


@final
class VersionPinChecks:
    """Produce one verdict per file that pins the release version.

    ``info.pyproject`` is stale after Phase 2 bumps the version, so every file
    is read again here.
    """

    __slots__ = ("_info", "_ops", "_version")

    _info: ProjectInfo
    _version: str
    _ops: ReleaseOps

    def __new__(cls, info: ProjectInfo, version: str, *, ops: ReleaseOps) -> Self:
        """Bind the checks to the project and the release ``version``."""
        self = super().__new__(cls)
        self._info = info
        self._version = version
        self._ops = ops
        return self

    def checks(self) -> list[VerificationCheck]:
        """Return verdicts for pyproject, __init__, plugin.json, install.sh, CI.

        Raises:
            ReleaseError: A pinning file cannot be read or parsed.
        """
        return [
            *self._pyproject(),
            *self._init_py(),
            *self._plugin_json(),
            *self._install_sh(),
            *self._deployed_workflows(),
        ]

    def _deployed_workflows(self) -> list[VerificationCheck]:
        """Own-package pins in deployed ``.github/workflows`` must name this release.

        Phase 9 advances these post-publish; this check runs in Phase 11, so a
        deployed notifier still pinned to the previous release — a phase-9 bump
        that silently did not happen — fails here, at release time, rather than
        passing unnoticed until the next release cuts. A project whose deployed
        workflows carry no own-package pin yields no check.
        """
        project = ReleaseProject(self._info, ops=self._ops)
        own_pkg = project.self_package_name()
        if own_pkg is None:
            return []
        checks: list[VerificationCheck] = []
        for rel, versions in project.deployed_workflow_own_pins().items():
            ok = all(v == self._version for v in versions)
            shown = ",".join(dict.fromkeys(versions))
            checks.append(VerificationCheck(rel.as_posix(), ok, f"{own_pkg}=={shown}"))
        return checks

    def _pyproject(self) -> list[VerificationCheck]:
        path = self._info.root / "pyproject.toml"
        if not path.exists():
            return []
        # [project].version, not the first ``version =`` in the file: a [tool.*]
        # table may come first and carry its own.
        data = TextFile(path).toml()
        project = data.get("project")
        current = (
            cast("dict[str, object]", project).get("version")
            if isinstance(project, dict)
            else None
        )
        shown = current if isinstance(current, str) and current else "not found"
        return [
            VerificationCheck(
                "pyproject.toml", shown == self._version, f"version={shown}"
            )
        ]

    def _init_py(self) -> list[VerificationCheck]:
        pkg_dir = ReleaseProject(self._info, ops=self._ops).package_dir()
        if pkg_dir is None or not (pkg_dir / "__init__.py").exists():
            return []
        content = TextFile(pkg_dir / "__init__.py").read()
        try:
            found = ModuleVersion(content).resolved()
        except UnpinnableVersionError as exc:
            detail = f"__version__ cannot be verified: {exc}"
            return [VerificationCheck("__init__.py", False, detail)]
        match found:
            case None:
                return []
            case ComputedVersion(source=source):
                detail = f"__version__ computed: {source}"
                return [VerificationCheck("__init__.py", True, detail)]
            case LiteralVersion(value=value):
                return [
                    VerificationCheck(
                        "__init__.py", value == self._version, f"__version__={value}"
                    )
                ]

    def _plugin_json(self) -> list[VerificationCheck]:
        if not self._info.is_plugin:
            return []
        pj_data = JsonFile(self._info.plugin_manifest).load_object()
        pj_ver = pj_data.get("version", "not found")
        return [
            VerificationCheck(
                "plugin.json", pj_ver == self._version, f"version={pj_ver}"
            )
        ]

    def _install_sh(self) -> list[VerificationCheck]:
        install_sh = self._info.root / "install.sh"
        if not install_sh.exists():
            return []
        content = TextFile(install_sh).read()
        assignment = VersionAssignment.in_shell("VERSION")
        # A file that only resets VERSION to empty pins nothing to check.
        if not assignment.assigns_a_value(content):
            return []
        if assignment.values(content)[0] is None:
            return [
                VerificationCheck(
                    "install.sh",
                    False,
                    "VERSION is assigned but unverifiable: not a plain quoted string",
                )
            ]
        pins = dict.fromkeys(v for v in assignment.values(content) if v is not None)
        return [
            VerificationCheck(
                "install.sh",
                assignment.is_pinned_to(content, self._version),
                f"VERSION={','.join(pins)}",
            )
        ]
