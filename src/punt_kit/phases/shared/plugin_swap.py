"""Find plugin swap paths and read or restore their committed state."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_kit.phases.shared.json_file import JsonFile
from punt_kit.phases.shared.released_main import MainManifest
from punt_kit.phases.shared.timeouts import GIT_HOOK

if TYPE_CHECKING:
    from punt_kit.detected_project import ProjectInfo
    from punt_kit.phases.shared.ops import ReleaseOps


@final
class PluginSwap:
    """Inspect and restore files shared by the release swap and dev restore."""

    __slots__ = ("_info", "_ops")

    _info: ProjectInfo
    _ops: ReleaseOps

    def __new__(cls, info: ProjectInfo, *, ops: ReleaseOps) -> Self:
        """Bind operations for the project's dev and prod plugin files."""
        self = super().__new__(cls)
        self._info = info
        self._ops = ops
        return self

    def manifest_path_rel(self) -> str:
        """Return the repository-relative plugin manifest path for Git.

        Use the detected manifest location so Git reads the same file as the
        release swap, regardless of the repository's plugin layout.
        """
        return self._info.plugin_manifest.relative_to(self._info.root).as_posix()

    def swap_paths(self) -> tuple[str, ...]:
        """List the paths written by both the release swap and the dev restore."""
        commands = (
            (self._info.plugin_root / "commands")
            .relative_to(self._info.root)
            .as_posix()
        )
        return (self.manifest_path_rel(), f"{commands}/")

    def head_state(self) -> dict[str, object]:
        """Read plugin.json as committed at HEAD, not from the working tree.

        A working-tree change can survive a rejected commit, so only HEAD
        establishes that a swap is complete.

        Raises:
            ReleaseError: The committed manifest is not a JSON object.
            subprocess.CalledProcessError: Git could not read the manifest.
            subprocess.TimeoutExpired: Git exceeded its timeout.
            OSError: Git could not start.
        """
        result = self._ops.run(
            ["git", "show", f"HEAD:{self.manifest_path_rel()}"],
            cwd=str(self._info.root),
        )
        return JsonFile.parse_object(
            result.stdout, source=f"HEAD:{self.manifest_path_rel()}"
        )

    def main_state(self) -> MainManifest:
        """Fetch main, then read its plugin.json and commands from that commit.

        A resumed release may run without a prior refresh, so the local
        ``origin/main`` ref can be stale. Read the commit this fetch returned.

        Raises:
            ReleaseError: The fetch fails, or the manifest on main is not a
                JSON object.
            subprocess.CalledProcessError: Git could not read the manifest.
            subprocess.TimeoutExpired: Git exceeded its timeout.
            OSError: Git could not start.
        """
        root = str(self._info.root)
        fetched = self._ops.run(
            ["git", "fetch", "origin", "main"],
            cwd=root,
            check=False,
            timeout=GIT_HOOK,
        )
        if fetched.returncode != 0:
            self._ops.fail(f"git fetch origin main failed:\n{fetched.stderr.strip()}")
        manifest_rel = self.manifest_path_rel()
        source = f"origin/main:{manifest_rel}"
        result = self._ops.run(
            ["git", "show", f"FETCH_HEAD:{manifest_rel}"], cwd=root
        )
        commands_dir = self.swap_paths()[1]
        listing = self._ops.run(
            ["git", "ls-tree", "-r", "--name-only", "FETCH_HEAD", "--", commands_dir],
            cwd=root,
        )
        commands = [
            line.removeprefix(commands_dir)
            for line in listing.stdout.splitlines()
            if line.startswith(commands_dir)
        ]
        return MainManifest(
            JsonFile.parse_object(result.stdout, source=source),
            source=source,
            commands=commands,
        )

    def reset_to_head(self) -> None:
        """Restore the plugin swap paths in the index and working tree.

        Clear incomplete swap edits before retrying, leaving other paths
        alone. A nonzero checkout exit is not raised.

        Raises:
            subprocess.TimeoutExpired: Git exceeded its timeout.
            OSError: Git could not start.
        """
        self._ops.run(
            ["git", "checkout", "HEAD", "--", *self.swap_paths()],
            cwd=str(self._info.root),
            check=False,
            timeout=GIT_HOOK,
        )
