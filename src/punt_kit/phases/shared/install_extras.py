"""The package extras a project's standard install carries."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, cast

from punt_kit.phases.shared.release_settings import ReleaseSettings

if TYPE_CHECKING:
    from punt_kit.detected_project import ProjectInfo
    from punt_kit.phases.shared.ops import ReleaseOps


@dataclass(frozen=True, slots=True)
class InstallExtras:
    """The extras the project's installer installs with the package.

    Declared in ``pyproject.toml``::

        [tool.punt-kit.release]
        install-extras = ["call"]

    vox's install.sh installs ``punt-vox[call]``; a release that verified
    plain ``punt-vox`` would test, and leave installed, a package without the
    microphone dependency every user gets. No declaration means no extras.
    """

    names: tuple[str, ...] = ()

    @classmethod
    def for_project(cls, info: ProjectInfo, *, ops: ReleaseOps) -> Self:
        """Read the declaration, or return no extras if it is absent.

        Raises:
            ReleaseError: ``install-extras`` is not a list of non-empty strings.
        """
        declared = ReleaseSettings(info).entry("install-extras", [])
        if not cls._is_names(declared):
            ops.fail(
                "[tool.punt-kit.release] install-extras in pyproject.toml must be "
                f"a list of extra names, got {declared!r}"
            )
        names = tuple(cast("list[str]", declared))
        # uv only warns about an extra the package lacks, and installs without
        # it, so a misspelled name would verify an install missing the extra.
        undefined = cls._undefined(names, info)
        if undefined:
            ops.fail(
                "[tool.punt-kit.release] install-extras names extras the package "
                f"does not define in [project.optional-dependencies]: {undefined}"
            )
        return cls(names=names)

    @classmethod
    def _undefined(cls, names: tuple[str, ...], info: ProjectInfo) -> list[str]:
        """Return the declared names the package does not define, sorted."""
        defined = {cls._normal(name) for name in cls._defined(info)}
        return sorted(name for name in names if cls._normal(name) not in defined)

    @staticmethod
    def _defined(info: ProjectInfo) -> set[str]:
        """Return the extras ``[project.optional-dependencies]`` defines."""
        project = (info.pyproject or {}).get("project")
        if not isinstance(project, dict):
            return set()
        extras = cast("dict[str, object]", project).get("optional-dependencies")
        if not isinstance(extras, dict):
            return set()
        return set(cast("dict[str, object]", extras))

    @staticmethod
    def _normal(name: str) -> str:
        """Return ``name`` normalized as PEP 685 compares extra names."""
        return re.sub(r"[-_.]+", "-", name).lower()

    @staticmethod
    def _is_names(declared: object) -> bool:
        """Check that ``declared`` is a list of non-empty strings."""
        return isinstance(declared, list) and all(
            isinstance(name, str) and name for name in cast("list[object]", declared)
        )

    def suffix(self) -> str:
        """Return the requirement suffix, ``[a,b]``, or ``""`` for none."""
        return f"[{','.join(self.names)}]" if self.names else ""
