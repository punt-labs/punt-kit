"""Manage punt activation in a repository.

Enablement writes the permission rules, guide, marker, and import line.
Disabling removes everything except the guide.
"""

from __future__ import annotations

import importlib.resources
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Self, final

from punt_kit.claude_md import UNCLOSED_FENCE, ClaudeMdImport, write_atomically
from punt_kit.claude_permissions import ProjectPermissions
from punt_kit.enablement_paths import (
    DISABLED,
    OPT_OUT,
    ActivationState,
    PersonalPaths,
    Scope,
)

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["EnablementReport", "PuntEnablement"]

logger = logging.getLogger(__name__)

_GUIDE: Final = importlib.resources.files("punt_kit") / "templates" / "punt-guide.md"
_INVENTORY: Final = ".vendored-manifest"
_GUIDE_NAME: Final = "CLAUDE.md"
IMPORT_LINE: Final = Scope.PROJECT.import_line


@dataclass(frozen=True, slots=True)
class EnablementReport:
    """What ``enable`` or ``disable`` changed, or why it refused."""

    changes: tuple[str, ...] = ()
    error: str = ""


@final
class PuntEnablement:
    """Enable or disable punt in the repo rooted at ``root``."""

    __slots__ = ("_guide", "_marker", "_root", "_scope")

    _guide: Path
    _marker: Path
    _root: Path
    _scope: Scope

    def __new__(cls, root: Path, scope: Scope = Scope.LOCAL) -> Self:
        """Bind enablement operations to the repository at ``root``."""
        self = super().__new__(cls)
        self._root = root.resolve()
        self._scope = scope
        self._guide = self._subtree / _GUIDE_NAME
        self._marker = self._subtree / "enabled"
        return self

    @classmethod
    def for_directory(cls, directory: Path, scope: Scope, path: str) -> Self:
        """Resolve invocation inside a checkout without retargeting a project path."""
        return cls(ActivationState.resolve_root(directory, path, scope), scope)

    @property
    def _subtree(self) -> Path:
        return self._root / self._scope.subtree

    @property
    def _import(self) -> ClaudeMdImport:
        return ClaudeMdImport(self._root / self._scope.host, self._scope.import_line)

    def _refusal(self, *files: Path) -> str:
        """Name a path that would make the toggle misfire or write elsewhere.

        A symlinked subtree path would redirect writes. An existing marker
        or deposit must be a regular file before permissions can change.
        """
        ancestors = tuple(
            path
            for path in self._subtree.parents
            if path != self._root and path.is_relative_to(self._root)
        )
        for path in (*ancestors, self._subtree, *files):
            if path.is_symlink():
                name = path.relative_to(self._root)
                return f"{name} is a symlink; refusing to write through it"
        for path in files:
            if path.exists() and not path.is_file():
                return f"{self._relative(path)} is not a regular file; remove it first"
        return ""

    def enable(
        self, *, refresh: bool = False, clear_opt_out: bool = False
    ) -> EnablementReport:
        """Enable punt and record the configuration outcome."""
        return self._toggle(on=True, refresh=refresh, opt_out=clear_opt_out)

    def disable(self, *, opt_out: bool = False) -> EnablementReport:
        """Disable punt and record the configuration outcome."""
        return self._toggle(on=False, opt_out=opt_out)

    def _toggle(
        self, *, on: bool, opt_out: bool, refresh: bool = False
    ) -> EnablementReport:
        verb = "enable" if on else "disable"
        try:
            if opt_out and self._scope is Scope.LOCAL:
                flag = "--clear-opt-out" if on else "--opt-out"
                return self._report(verb, error=f"{flag} requires --scope project")
            return (
                self._enable(refresh=refresh, clear_opt_out=opt_out)
                if on
                else self._disable(opt_out=opt_out)
            )
        except ValueError as exc:
            return self._report(verb, error=str(exc), reason=type(exc).__name__)
        except OSError as exc:
            logger.info(
                "Punt %s failed during configuration inspection: %s",
                verb,
                type(exc).__name__,
            )
            raise

    def _report(
        self,
        verb: str,
        changes: tuple[str, ...] = (),
        *,
        error: str = "",
        reason: str = "none",
    ) -> EnablementReport:
        outcome = "failed" if error else "changed" if changes else "no-op"
        logger.info(
            "Punt %s outcome=%s; skill permissions changed=%d, guide updated=%s, "
            "activation marker changed=%s, guide import changed=%s; reason=%s",
            verb,
            outcome,
            sum(line.startswith("Permission ") for line in changes),
            any(line.startswith("Deposited ") for line in changes),
            any(line.startswith(("Wrote ", "Deleted ")) for line in changes),
            any(line.startswith(("Added ", "Removed ")) for line in changes),
            reason,
        )
        return EnablementReport(changes=changes, error=error)

    def _enable(self, *, refresh: bool, clear_opt_out: bool) -> EnablementReport:
        """Grant punt's rules, then deposit the guide, marker and import line.

        The rules go first, so a refused settings file changes nothing.
        """
        opt_out = self._root / OPT_OUT
        if (opt_out.exists() or opt_out.is_symlink()) and not clear_opt_out:
            return self._report("enable", error=f"punt opted out via {OPT_OUT}")
        if self._scope is Scope.LOCAL and self._shared_enabled():
            return self._unmask(refresh=refresh)
        if refusal := self._enable_refusal(refresh):
            return refusal
        return self._apply_enable(refresh, clear_opt_out)

    def _unmask(self, *, refresh: bool) -> EnablementReport:
        disabled = self._root / DISABLED
        changes: list[str] = []
        if refresh and (self._guide.exists() or self._guide.is_symlink()):
            if refusal := self._refresh_personal_guide(disabled, changes):
                return self._report("enable", error=refusal)
        elif disabled.exists() or disabled.is_symlink():
            if refusal := self._refusal(disabled):
                return self._report("enable", error=refusal)
            PersonalPaths(self._root, write_atomically).guard(disabled)
        self._delete(disabled, changes)
        return self._report("enable", tuple(changes))

    def _refresh_personal_guide(self, disabled: Path, changes: list[str]) -> str:
        inventory = self._subtree / _INVENTORY
        if refusal := self._refusal(self._guide, inventory, disabled):
            return refusal
        if refusal := self._inventory_refusal(inventory):
            return refusal
        PersonalPaths(self._root, write_atomically).guard(
            self._guide, inventory, disabled
        )
        self._deposit_guide(changes, refresh=True)
        return ""

    def _enable_refusal(self, refresh: bool) -> EnablementReport | None:
        opt_out = self._root / OPT_OUT
        disabled = self._root / DISABLED
        inventory = self._subtree / _INVENTORY
        files = (self._guide, self._marker, inventory, opt_out)
        if refusal := self._refusal(
            *files, *((disabled,) if self._scope is Scope.LOCAL else ())
        ) or ClaudeMdImport.link_refusal(self._root / self._scope.host):
            return self._report(
                "enable", error=refusal, reason="unsafe activation target"
            )
        if self._import.append_would_be_fenced():
            return self._report(
                "enable", error=UNCLOSED_FENCE, reason="unclosed guide fence"
            )
        if refresh and (refusal := self._inventory_refusal(inventory)):
            return self._report("enable", error=refusal)
        self._guard(self._guide, inventory, disabled)
        return None

    def _inventory_refusal(self, inventory: Path) -> str:
        if (
            inventory.exists()
            and self._guide.exists()
            and _GUIDE_NAME not in inventory.read_text(encoding="utf-8").splitlines()
        ):
            return (
                f"{self._relative(inventory)} does not list the shipped guide; "
                "refusing refresh"
            )
        return ""

    def _apply_enable(self, refresh: bool, clear_opt_out: bool) -> EnablementReport:
        granted = self._permissions().grant()
        if granted.error:
            return self._report(
                "enable",
                error=granted.error,
                reason="permission settings rejected or inaccessible",
            )
        changes = granted.lines("added to", self._scope.settings)
        try:
            self._deposit(changes, refresh)
            if self._scope is Scope.LOCAL:
                self._delete(self._root / DISABLED, changes)
            if clear_opt_out:
                self._delete(self._root / OPT_OUT, changes)
        except (OSError, ValueError) as exc:
            return self._report(
                "enable", tuple(changes), error=str(exc), reason=type(exc).__name__
            )
        return self._report("enable", tuple(changes))

    def _deposit(self, changes: list[str], refresh: bool) -> None:
        """Write the guide, marker and import, recording each as it lands."""
        if refresh or not self._guide.exists():
            self._deposit_guide(changes, refresh)
        if not self._marker.exists():
            write_atomically(self._marker, "")
            changes.append(f"Wrote {self._relative(self._marker)}")
        if self._import.register():
            changes.append(f"Added {self._scope.import_line} to {self._scope.host}")

    def _deposit_guide(self, changes: list[str], refresh: bool) -> None:
        inventory = self._subtree / _INVENTORY
        text = _GUIDE.read_text(encoding="utf-8")
        if not self._guide.exists() or self._guide.read_bytes() != text.encode():
            if self._guide.exists() and not inventory.exists():
                changes.append(
                    f"Refreshing pre-inventory guide {self._relative(self._guide)}"
                )
            write_atomically(self._guide, text)
            changes.append(f"Deposited {self._relative(self._guide)}")
        manifest = f"{_GUIDE_NAME}\n"
        if not inventory.exists() or (
            refresh and inventory.read_text(encoding="utf-8") != manifest
        ):
            write_atomically(inventory, manifest)
            changes.append(f"Deposited {self._relative(inventory)}")

    def _disable(self, *, opt_out: bool) -> EnablementReport:
        """Revoke punt's rules, then remove the import line and marker.

        A refused settings file changes nothing. The guide stays in place.
        """
        disabled = self._root / DISABLED
        extra = disabled if self._scope is Scope.LOCAL else self._root / OPT_OUT
        if refusal := self._refusal(self._marker, extra) or ClaudeMdImport.link_refusal(
            self._root / self._scope.host
        ):
            return self._report(
                "disable", error=refusal, reason="unsafe activation target"
            )
        mask_project = self._scope is Scope.LOCAL and self._shared_enabled()
        if mask_project or self._has_activation_files():
            self._guard(disabled)
        revoked = self._permissions().revoke()
        if revoked.error:
            return self._report(
                "disable",
                error=revoked.error,
                reason="permission settings rejected or inaccessible",
            )
        changes = revoked.lines("removed from", self._scope.settings)
        try:
            self._withdraw(changes, mask_project=mask_project, opt_out=opt_out)
        except (OSError, ValueError) as exc:
            return self._report(
                "disable", tuple(changes), error=str(exc), reason=type(exc).__name__
            )
        return self._report("disable", tuple(changes))

    def _has_activation_files(self) -> bool:
        return any(
            path.exists() or path.is_symlink()
            for path in (
                self._marker,
                self._root / self._scope.host,
                self._root / ".claude" / self._scope.settings,
            )
        )

    def _withdraw(
        self, changes: list[str], *, mask_project: bool, opt_out: bool
    ) -> None:
        if self._import.prune():
            changes.append(f"Removed {self._scope.import_line} from {self._scope.host}")
        self._delete(self._marker, changes)
        for marker, requested in ((DISABLED, mask_project), (OPT_OUT, opt_out)):
            path = self._root / marker
            if requested and not path.exists():
                write_atomically(path, "")
                changes.append(f"Wrote {marker}")

    def _shared_enabled(self) -> bool:
        return (self._root / Scope.PROJECT.subtree / "enabled").is_file()

    def _permissions(self) -> ProjectPermissions:
        return ProjectPermissions(self._root, local=self._scope is Scope.LOCAL)

    def _relative(self, path: Path) -> str:
        return str(path.relative_to(self._root))

    def _delete(self, path: Path, changes: list[str]) -> None:
        if path.exists():
            path.unlink()
            changes.append(f"Deleted {self._relative(path)}")

    def _guard(self, *extra: Path) -> None:
        if self._scope is Scope.LOCAL:
            host = self._root / self._scope.host
            settings = self._root / ".claude" / self._scope.settings
            PersonalPaths(self._root, write_atomically).guard(
                self._marker,
                host,
                settings,
                *extra,
                host.with_name(f".{host.name}.punt-import.lock"),
                settings.with_name(f".{settings.name}.punt-import.lock"),
            )
