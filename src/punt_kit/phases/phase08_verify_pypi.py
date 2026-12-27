"""Verify the PyPI install and restore a linked checkout."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import time
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING, Self, cast, final

from rich.console import Console

from punt_kit.phases.shared.install_extras import InstallExtras
from punt_kit.phases.shared.release_tag_file import (
    CONSTRAINTS_FILENAME,
    OVERRIDES_FILENAME,
    ReleaseTagFile,
)
from punt_kit.phases.shared.timeouts import CLI_DOCTOR, UV
from punt_kit.phases.shared.user_service import ServiceSpec, UserService

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_kit.detected_project import ProjectInfo
    from punt_kit.phases.shared.ops import ReleaseOps
    from punt_kit.phases.shared.skips import SkipRecorder

_console = Console()

_PIN_FLAGS = {
    CONSTRAINTS_FILENAME: "--constraints",
    OVERRIDES_FILENAME: "--overrides",
}


@final
class Phase8VerifyPypi:
    """Verify the PyPI install and restore the checkout the tool was linked to."""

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
        """Verify the PyPI install and restore a tool linked to a checkout.

        Skip non-Python projects. Attempt restoration after any install failure
        without masking the primary error. A tool that was not linked keeps the
        published release.

        Raises:
            ReleaseError: Release metadata, installation, or service restart
                fails, or restoration fails after successful verification.
            subprocess.TimeoutExpired: An external command exceeds its timeout.
            OSError: Creating, writing, or cleaning temporary pin files fails.
        """
        info = self._info
        ops = self._ops
        if info.language != "python":
            return

        _console.print("\n[bold]Phase 8: Verify PyPI install[/bold]")

        package_name = ops.project(info).package_name()
        extras = InstallExtras.for_project(info, ops=ops).suffix()

        if self._dry_run:
            self._dry_run_plan(package_name, extras)
            return

        pins = self._read_pins()
        # Restore the operator's linked checkout even if verification fails.
        linked = self._linked_checkout()
        primary: BaseException | None = None
        try:
            self._verify_published(f"{package_name}{extras}", pins)
        except BaseException as exc:
            primary = exc
            raise
        finally:
            self._restore_editable(linked, extras, primary)

    def _read_pins(self) -> dict[str, str]:
        """Read the pin files the release tag ships, by file name."""
        info, ops, version = self._info, self._ops, self._version
        pins: dict[str, str] = {}
        for filename in _PIN_FLAGS:
            text = ReleaseTagFile(info.root, f"v{version}", filename, ops=ops).text()
            if text is not None:
                pins[filename] = text
                ops.info(f"Installing with {filename} from v{version}")
        if CONSTRAINTS_FILENAME not in pins:
            ops.info(
                f"No {CONSTRAINTS_FILENAME} at v{version} — installing unpinned "
                "(the project's lock is not applied)"
            )
        return pins

    def _dry_run_plan(self, package_name: str, extras: str) -> None:
        info = self._info
        ops = self._ops
        tag = f"v{self._version}"
        flags = ""
        for filename, flag in _PIN_FLAGS.items():
            if (info.root / filename).exists():
                flags += f"{flag} <{filename} from {tag}> "
            else:
                ops.dry(f"would read {filename} from {tag}; used if present")
        pinned = flags
        ops.dry(
            f"uv tool install --force --refresh {pinned}"
            f"{package_name}{extras}=={self._version}"
        )
        ops.dry("restart the project's declared user service, confirm the PID changed")
        if info.cli_commands:
            ops.dry(f"{info.cli_commands[0]} doctor (if available)")
        ops.dry(f"uv tool install --force --editable .{extras} (if linked before)")

    def _verify_published(self, package_name: str, pins: dict[str, str]) -> None:
        ops = self._ops
        ops.info(f"Installing {package_name}=={self._version} from PyPI...")

        with tempfile.TemporaryDirectory(prefix="punt-pins-") as scratch:
            flags: list[str] = []
            for filename, text in pins.items():
                path = Path(scratch) / filename
                path.write_text(text, encoding="utf-8")
                flags += [_PIN_FLAGS[filename], str(path)]
            self._install_with_retries(package_name, flags)

        ops.ok(f"Installed {package_name}=={self._version} from PyPI")

        spec = ServiceSpec.for_project(self._info, ops=ops)
        UserService(spec, ops=ops, skips=self._skips).restart()

        self._run_doctor()

    def _linked_checkout(self) -> Path | None:
        """Return the folder the installed tool is linked to, if it still exists.

        uv's receipt names a linked folder ``editable``; ``uv tool list`` shows a
        copy installed from a folder the same way as a link.
        """
        package_name = self._ops.project(self._info).package_name()
        name = re.sub(r"[-_.]+", "-", package_name).lower()
        links = [
            Path(requirement["editable"])
            for requirement in self._installed_requirements(name)
            if requirement["name"] == name and "editable" in requirement
        ]
        return next((folder for folder in links if folder.is_dir()), None)

    def _installed_requirements(self, name: str) -> list[dict[str, str]]:
        """Read what uv recorded installing for the tool; nothing if absent.

        An unreadable record stops the release: installing over a link without
        knowing its folder leaves no way back.
        """
        unknown = "Cannot tell if the installed tool is linked to a checkout"
        tools = self._ops.run(["uv", "tool", "dir"], check=False, timeout=UV)
        if tools.returncode != 0:
            self._ops.fail(f"{unknown}: uv tool dir failed")
        receipt = Path(tools.stdout.strip()) / name / "uv-receipt.toml"
        if not receipt.is_file():
            return []
        try:
            record = tomllib.loads(receipt.read_text(encoding="utf-8"))
            return cast("list[dict[str, str]]", record["tool"]["requirements"])
        except (OSError, ValueError, KeyError) as exc:
            self._ops.fail(f"{unknown}: {receipt}: {exc!r}")

    def _restore_editable(
        self, checkout: Path | None, extras: str, primary: BaseException | None
    ) -> None:
        """Relink *checkout*; never mask the error already in flight.

        The restore carries the same extras as the verified install. Report
        restoration failure as secondary when another error is in flight.
        """
        ops = self._ops
        if checkout is None:
            ops.info("Keeping the published release: no checkout to relink")
            return
        ops.info(f"Restoring editable install of {checkout}...")
        failure = f"uv tool install --editable .{extras} failed — see output above"
        try:
            result = ops.run(
                ["uv", "tool", "install", "--force", "--editable", f".{extras}"],
                cwd=str(checkout),
                capture=False,
                check=False,
                timeout=UV,
            )
        except subprocess.TimeoutExpired:
            if primary is None:
                raise
            ops.error(f"{failure} (timed out) after {primary!r}")
            return
        if result.returncode != 0:
            if primary is not None:
                ops.error(f"{failure} (secondary to: {primary})")
                return
            ops.fail(failure)
        ops.ok("Editable install restored")

    def _install_with_retries(self, package_name: str, flags: Sequence[str]) -> None:
        """Install ``package_name==version`` from PyPI, riding out propagation lag."""
        ops = self._ops
        for attempt in range(10):
            result = ops.run(
                [
                    "uv",
                    "tool",
                    "install",
                    "--force",
                    "--refresh",
                    *flags,
                    f"{package_name}=={self._version}",
                ],
                cwd=str(self._info.root),
                check=False,
                capture=False,
                timeout=UV,
            )
            if result.returncode == 0:
                return
            if attempt < 9:
                ops.info(
                    f"Attempt {attempt + 1}/10 — waiting 30s for PyPI propagation..."
                )
                time.sleep(30)
        ops.fail(
            f"Failed to install {package_name}=={self._version} from PyPI after "
            "10 attempts"
        )

    def _run_doctor(self) -> None:
        """Run the freshly installed CLI's ``doctor``, if it has one.

        Informational only, and the release has already published: a hung
        doctor is a warning, not an abort.
        """
        info = self._info
        if not info.cli_commands:
            return
        cli_name = info.cli_commands[0]
        cli_path = shutil.which(cli_name)
        if not cli_path:
            return
        try:
            result = self._ops.run(
                [cli_path, "doctor"],
                check=False,
                capture=False,
                timeout=CLI_DOCTOR,
            )
        except subprocess.TimeoutExpired:
            self._ops.warn(f"{cli_name} doctor did not finish in {CLI_DOCTOR}s")
            return
        if result.returncode == 0:
            self._ops.ok(f"{cli_name} doctor passed")
        else:
            self._ops.warn(
                f"{cli_name} doctor exited {result.returncode} — see output above"
            )
