"""Check the punt-kit installation."""

from __future__ import annotations

import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Self, final

import typer

from punt_kit.enablement_paths import activation_state, checkout_root


@dataclass(frozen=True, slots=True)
class CheckResult:
    """Record the result of one health check."""

    name: str
    passed: bool
    message: str
    required: bool = True

    @property
    def status_suffix(self) -> str:
        """Return the required/optional suffix; omit it for a passing required check."""
        if self.passed and self.required:
            return ""
        return " (optional)" if not self.required else " (required)"


def _check_python() -> CheckResult:
    """Check Python version >= 3.13."""
    vi = sys.version_info
    version = f"{vi.major}.{vi.minor}.{vi.micro}"
    if (vi.major, vi.minor) >= (3, 13):
        return CheckResult("Python", True, version)
    return CheckResult("Python", False, f"{version} (requires >= 3.13)")


def _check_binary(name: str, *, required: bool = True) -> CheckResult:
    """Check whether a binary is on PATH."""
    path = shutil.which(name)
    if path:
        return CheckResult(name, True, path, required=required)
    return CheckResult(name, False, "not found", required=required)


@final
class _DoctorReport:
    """Render the health checks and derive their exit code."""

    _results: list[CheckResult]

    def __new__(cls, results: list[CheckResult]) -> Self:
        self = super().__new__(cls)
        self._results = results
        return self

    def emit(self) -> None:
        """Print each health check in the standard text format."""
        for result in self._results:
            mark = "\u2713" if result.passed else "\u2717"
            typer.echo(
                f"  {mark} {result.name}: {result.message}{result.status_suffix}",
                color=True,
            )

    def exit_code(self) -> int:
        """Return failure only when a required check failed."""
        return int(
            any(not result.passed and result.required for result in self._results)
        )


def run_doctor(*, print_results: bool = True) -> tuple[int, list[CheckResult]]:
    """Run all health checks, printing each result when ``print_results``.

    Returns:
        The exit code, 0 when every required check passes and 1 otherwise, and
        the results.
    """
    results = [
        _check_python(),
        _check_binary("uv"),
        _check_binary("ruff", required=False),
        _check_binary("mypy", required=False),
        _check_binary("pyright", required=False),
    ]
    if root := checkout_root(Path.cwd()):
        state = activation_state(root)
        results.append(CheckResult("Repo enablement", True, state.describe()))

    report = _DoctorReport(results)
    if print_results:
        report.emit()

    return report.exit_code(), results
