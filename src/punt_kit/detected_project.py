"""The characteristics ``punt_kit.detect`` finds in a project directory."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Self, cast

if TYPE_CHECKING:
    from pathlib import Path


@dataclass(frozen=True)
class ProjectInfo:
    """Detected project characteristics."""

    root: Path
    language: str | None = None  # "python", "node", "go", "swift", or None
    project_type: str | None = None  # "package", "plugin", "mcp-server", "docs", etc.
    has_ci: bool = False
    has_claude_md: bool = False
    is_mcp_server: bool = False
    is_plugin: bool = False
    pyproject: dict[str, object] | None = None
    package_json: dict[str, object] | None = None
    workflow_files: list[str] = field(default_factory=list[str])
    standards_refs: list[str] = field(default_factory=list[str])
    cli_commands: list[str] = field(default_factory=list[str])
    plugin_mcp_servers: list[str] = field(default_factory=list[str])
    # Every manifest found, in precedence order. Empty for a non-plugin
    # project — absence is the contract there, not a failed lookup.
    plugin_manifests: list[Path] = field(default_factory=list["Path"])

    @property
    def is_hybrid(self) -> bool:
        """True when the project has both a CLI binary and a plugin shell."""
        return self.is_plugin and len(self.cli_commands) > 0

    @property
    def is_uv_workspace(self) -> bool:
        """True when ``pyproject.toml`` declares ``[tool.uv.workspace] members``."""
        table: dict[str, object] = self.pyproject or {}
        for key in ("tool", "uv", "workspace"):
            child = table.get(key)
            if not isinstance(child, dict):
                return False
            table = cast("dict[str, object]", child)
        return "members" in table

    @property
    def plugin_manifest(self) -> Path:
        """The manifest that governs the plugin.

        Guard with ``is_plugin``: a caller that reaches for the manifest of a
        non-plugin project has a bug, and a ``None`` here would push that bug
        downstream into a path join.

        Raises:
            ValueError: The project has no plugin manifest.
        """
        if not self.plugin_manifests:
            raise ValueError(f"no plugin manifest under {self.root}")
        return self.plugin_manifests[0]

    @property
    def plugin_root(self) -> Path:
        """The directory Claude Code treats as ``CLAUDE_PLUGIN_ROOT``.

        This is the manifest's grandparent under a ``.claude-plugin/`` layout
        and its parent under the bare ``plugin.json`` shape; it is not the repo
        root under the ``plugin/`` layout.

        Raises:
            ValueError: The project has no plugin manifest.
        """
        manifest = self.plugin_manifest
        if manifest.parent.name == ".claude-plugin":
            return manifest.parent.parent
        return manifest.parent

    def with_language(self, language: str) -> Self:
        """Return this project with language set, as ``punt repo init`` chose it.

        A project type still unknown follows from the language, and the
        language's standards (plus cli for Python and Go) join the
        standards references.
        """
        project_type = self.project_type
        if project_type is None:
            if language in ("python", "node", "go"):
                project_type = "package"
            elif language == "swift":
                project_type = "app"

        standards_refs = list(self.standards_refs)
        if language not in standards_refs:
            standards_refs.append(language)
        if language in {"python", "go"} and "cli" not in standards_refs:
            standards_refs.append("cli")

        # replace(), not a field-by-field rebuild: this overrides three fields
        # and must carry every other field through untouched, including any
        # field ProjectInfo gains.
        return replace(
            self,
            language=language,
            project_type=project_type,
            standards_refs=standards_refs,
        )
