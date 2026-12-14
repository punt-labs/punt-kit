"""Validate build artifacts before publishing."""

from __future__ import annotations

import shutil
from typing import TYPE_CHECKING, Self, final

from rich.console import Console

from punt_kit.phases.shared.timeouts import UV
from punt_kit.phases.shared.wheel_version import WheelVersionCheck

if TYPE_CHECKING:
    from pathlib import Path

    from punt_kit.detected_project import ProjectInfo
    from punt_kit.phases.shared.ops import ReleaseOps
    from punt_kit.phases.shared.skips import SkipRecorder

_console = Console()


@final
class Phase3Build:
    """Validate build artifacts before publishing."""

    __slots__ = ("_dry_run", "_info", "_ops", "_skips", "_version")

    _info: ProjectInfo
    _version: str
    _dry_run: bool
    _ops: ReleaseOps
    _skips: SkipRecorder

    def __new__(
        cls,
        info: ProjectInfo,
        version: str,
        *,
        dry_run: bool,
        ops: ReleaseOps,
        skips: SkipRecorder,
    ) -> Self:
        """Create the phase with its release inputs and operations."""
        self = super().__new__(cls)
        self._info = info
        self._version = version
        self._dry_run = dry_run
        self._ops = ops
        self._skips = skips
        return self

    def run(self) -> None:
        """Validate build artifacts before publishing.

        Skip non-Python projects. Check the wheel version before phase 4 merges.
        A uv workspace builds every member, so the root wheel's pins on them
        resolve from ``dist`` before release CI publishes any of them.

        Raises:
            ReleaseError: Building, artifact validation, or wheel-version verification
                fails.
            subprocess.TimeoutExpired: An external command exceeds its timeout.
            OSError: Cleaning dist or reading build artifacts fails.
        """
        info = self._info
        if info.language != "python":
            return

        _console.print("\n[bold]Phase 3: Build validation[/bold]")
        wheel_version = WheelVersionCheck(
            info, self._version, ops=self._ops, skips=self._skips
        )
        build = self._build_command()

        if self._dry_run:
            self._ops.dry(
                f"rm -rf dist/ && {' '.join(build)} && uvx twine check dist/*"
            )
            wheel_version.dry_run()
            return

        dist = self._build(build)
        self._twine_check(dist)
        wheel_version.verify(dist)

    def _build_command(self) -> list[str]:
        """Return ``uv build``, with ``--all-packages`` in a uv workspace."""
        build = ["uv", "build"]
        if self._info.is_uv_workspace:
            build.append("--all-packages")
        return build

    def _build(self, build: list[str]) -> Path:
        """Run ``build`` into a fresh ``dist/`` and return that directory."""
        dist = self._info.root / "dist"
        if dist.exists():
            shutil.rmtree(dist)
        result = self._ops.run(
            build,
            cwd=str(self._info.root),
            capture=False,
            check=False,
            timeout=UV,
        )
        if result.returncode != 0:
            self._ops.fail("uv build failed — see output above")
        return dist

    def _twine_check(self, dist: Path) -> None:
        """Fail unless every wheel and sdist in ``dist`` passes ``twine check``."""
        artifacts = sorted(p for p in dist.iterdir() if p.suffix in {".whl", ".gz"})
        if not artifacts:
            self._ops.fail("No build artifacts found in dist/ for twine check")
        result = self._ops.run(
            ["uvx", "twine", "check", *[str(p) for p in artifacts]],
            cwd=str(self._info.root),
            timeout=60,
            check=False,
        )
        if result.returncode != 0:
            self._ops.fail(f"twine check failed:\n{result.stdout}\n{result.stderr}")
        self._ops.ok("Build artifacts pass twine check")
