"""The shared and personal paths for punt activation."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Callable

_LOCAL_RULES = (
    "/.punt-labs/**/*.local.*",
    "/.punt-labs/local/",
    "/CLAUDE.local.md",
    "/.claude/settings.local.json",
    ".*.punt-import.lock",
)


class Scope(StrEnum):
    """Claude Code project and local settings scopes."""

    PROJECT = "project"
    LOCAL = "local"

    @property
    def _paths(self) -> tuple[str, str, str]:
        if self is Scope.LOCAL:
            return ".punt-labs/local/punt", "CLAUDE.local.md", "settings.local.json"
        return ".punt-labs/punt", "CLAUDE.md", "settings.json"

    @property
    def subtree(self) -> str:
        """Return the scope's repo-relative directory."""
        return self._paths[0]

    @property
    def host(self) -> str:
        """Return the scope's guidance host file."""
        return self._paths[1]

    @property
    def settings(self) -> str:
        """Return the scope's settings filename."""
        return self._paths[2]

    @property
    def import_line(self) -> str:
        """Return the canonical guidance import."""
        subtree, _, _ = self._paths
        return f"@{subtree}/CLAUDE.md"


OPT_OUT = f"{Scope.PROJECT.subtree}/opt-out"
DISABLED = f"{Scope.LOCAL.subtree}/disabled"


@dataclass(frozen=True, slots=True)
class ActivationState:
    """Effective activation, its deciding file, and whether shared guidance loads."""

    enabled: bool
    deciding_file: str | None
    shared_guide_loads: bool

    @staticmethod
    def resolve_root(directory: Path, path: str, scope: Scope | None = None) -> Path:
        """Resolve an activation target; status infers explicit targets from markers."""
        if path != "." and (
            scope is Scope.PROJECT
            or (scope is None and activation_state(directory).deciding_file is not None)
        ):
            return directory
        return checkout_root(directory) or directory

    def describe(self) -> str:
        """Return the effective state, its deciding file and shared guide caveat."""
        effective = "on" if self.enabled else "off"
        deciding_file = self.deciding_file or "no enabled marker"
        suffix = "; the shared guide still loads and shared permissions remain"
        caveat = suffix if self.shared_guide_loads and not self.enabled else ""
        return f"{effective} ({deciding_file}){caveat}"


def activation_state(root: Path) -> ActivationState:
    """Evaluate punt's markers in opt-out, disabled, project, local order."""
    project = f"{Scope.PROJECT.subtree}/enabled"
    local = f"{Scope.LOCAL.subtree}/enabled"
    shared = (root / project).is_file()
    for path, enabled in (
        (OPT_OUT, False),
        (DISABLED, False),
        (project, True),
        (local, True),
    ):
        if (root / path).is_file():
            return ActivationState(enabled, path, shared)
    return ActivationState(False, None, False)


def git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run Git scoped to the checkout."""
    return subprocess.run(
        ["git", "-C", str(root), "-c", "core.fsmonitor=false", *args],
        capture_output=True,
        text=True,
        check=False,
    )


def checkout_root(path: Path) -> Path | None:
    """Find the Git working-tree root, if any."""
    try:
        result = git(path, "rev-parse", "--show-toplevel")
    except FileNotFoundError:
        return None
    return Path(result.stdout.rstrip("\n")) if result.returncode == 0 else None


@final
class PersonalPaths:
    """Validate Git privacy for personal enablement paths in one checkout."""

    _root: Path
    _write: Callable[[Path, str], None]

    def __new__(cls, root: Path, write: Callable[[Path, str], None]) -> Self:
        """Bind the guard to a checkout root."""
        self = super().__new__(cls)
        self._root = root
        self._write = write
        return self

    def guard(self, *paths: Path) -> None:
        """Check both logical and resolved targets; add missing local Git excludes."""
        root = self._root
        names = sorted(self._names(paths))
        for name in names:
            if self._tracked(root, name):
                raise ValueError(
                    f"{name} is tracked; personal enablement cannot change it"
                )
        visible = [name for name in names if not self._ignored(root, name)]
        if visible:
            self._exclude()
        for name in visible:
            if not self._ignored(root, name):
                raise ValueError(
                    f"{name} is not ignored; personal enablement cannot change it"
                )

    def _names(self, paths: tuple[Path, ...]) -> set[str]:
        names: set[str] = set()
        for path in paths:
            target = path.resolve()
            relative = path.relative_to(self._root)
            if not target.is_relative_to(self._root):
                raise ValueError(f"{relative} resolves outside the checkout")
            names.update((str(relative), str(target.relative_to(self._root))))
        return names

    @staticmethod
    def _tracked(root: Path, name: str) -> bool:
        return PersonalPaths._matches(
            root, name, "--literal-pathspecs", "ls-files", "--error-unmatch"
        )

    @staticmethod
    def _ignored(root: Path, name: str) -> bool:
        return PersonalPaths._matches(
            root, f"./{name}", "check-ignore", "-q", "--no-index"
        )

    @staticmethod
    def _matches(root: Path, name: str, *args: str) -> bool:
        result = git(root, *args, "--", name)
        if result.returncode not in (0, 1):
            raise ValueError(f"Cannot verify Git tracking or ignore status of {name}")
        return result.returncode == 0

    def _exclude(self) -> None:
        result = git(self._root, "rev-parse", "--git-path", "info/exclude")
        if result.returncode:
            raise ValueError("Cannot locate the checkout's Git exclude file")
        path = self._root / result.stdout.rstrip("\n")
        if path.is_symlink():
            raise ValueError("Git info/exclude is a symlink")
        before = path.read_text(encoding="utf-8", newline="") if path.exists() else ""
        missing = [rule for rule in _LOCAL_RULES if rule not in before.splitlines()]
        if missing:
            separator = "\n" if before and not before.endswith("\n") else ""
            self._write(path, before + separator + "\n".join(missing) + "\n")
