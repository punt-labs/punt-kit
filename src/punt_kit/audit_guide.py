"""Audit tool guidance and enablement in both checkout scopes."""

from __future__ import annotations

import json
import re
import shutil
from collections import Counter
from typing import TYPE_CHECKING, Self, cast, final

from punt_kit.audit_verdict import FAIL, INFO, PASS
from punt_kit.claude_md import TOOL_IMPORT, ClaudeMdImport
from punt_kit.enablement_paths import Scope, checkout_root, git
from punt_kit.errors import ReleaseError

if TYPE_CHECKING:
    from pathlib import Path

    from punt_kit.detected_project import ProjectInfo

    Finding = tuple[str, str, str]

LABEL = "Linear workflow guide imported"
WARN = "[yellow]![/yellow]"
_LEGACY = re.compile(r"<!-- punt:(?:(?:begin|end)\s|mandatory-reading\b)")
_CLI_NAMES = {"beadle": "beadle-email"}
_PROBES = (
    ".punt-labs/punt/enablement-audit.local.md",
    ".punt-labs/local/punt/enabled",
    "CLAUDE.local.md",
    ".claude/settings.local.json",
    ".CLAUDE.md.punt-import.lock",
    ".CLAUDE.local.md.punt-import.lock",
    ".claude/.settings.json.punt-import.lock",
    ".claude/.settings.local.json.punt-import.lock",
)
_PERSONAL_PATHS = (
    ".punt-labs/local/**",
    ".punt-labs/**/*.local.*",
    "CLAUDE.local.md",
    ".claude/settings.local.json",
    ".*.punt-import.lock",
    "**/.*.punt-import.lock",
)


@final
class GuideAudit:
    """Checks marker, guide and import consistency across the fleet."""

    __slots__ = ("_root",)

    _root: Path

    def __new__(cls, info: ProjectInfo) -> Self:
        """Create an audit of the repository at ``info.root``."""
        self = super().__new__(cls)
        self._root = info.root
        return self

    def findings(self) -> list[Finding]:
        """Return guide, grant and Git findings across both scopes."""
        findings = self._scope_findings(Scope.PROJECT)
        findings.extend(self._scope_findings(Scope.LOCAL))
        if (self._root / ".punt-labs").is_dir() and checkout_root(
            self._root
        ) == self._root:
            findings.extend(self._ignore_findings())
        return findings

    def _scope_findings(self, scope: Scope) -> list[Finding]:
        host = scope.host
        imports, findings = self._imports(host)
        directory = (self._root / scope.subtree).parent
        found = Counter(imports)
        if imports != sorted(imports):
            findings.append((FAIL, host, "Tool imports are not in sorted order"))
        tools = self._tools(scope, directory, imports, findings)
        rules, settings_notes = self._settings_rules(scope)
        findings.extend(settings_notes)
        for tool in sorted(tools):
            guide = directory / tool / "CLAUDE.md"
            line = f"@{guide.relative_to(self._root)}"
            findings.extend(self._tool_findings(scope, tool, guide, found[line], rules))
        return findings

    def _tools(
        self, scope: Scope, directory: Path, imports: list[str], findings: list[Finding]
    ) -> set[str]:
        tools = {entry.name for entry in directory.glob("*/") if entry.is_dir()}
        if scope is Scope.PROJECT:
            tools.discard("local")
            tools.add("punt")
        prefix = f"@{directory.relative_to(self._root)}/"
        for line in set(imports):
            tool = line.removeprefix(prefix).removesuffix("/CLAUDE.md")
            if "/" not in tool:
                tools.add(tool)
            else:
                findings.append((FAIL, scope.host, f"Wrong scope for {line}"))
        return tools

    def _imports(self, host: str) -> tuple[list[str], list[Finding]]:
        path = self._root / host
        try:
            lines = (
                path.read_text(encoding="utf-8", errors="surrogateescape").splitlines()
                if path.is_file()
                else []
            )
        except OSError as exc:
            raise ReleaseError(f"Cannot read {host}: {exc.strerror}") from exc
        findings: list[Finding] = []
        imports: list[str] = []
        for line, top in zip(lines, ClaudeMdImport.top_level_flags(lines), strict=True):
            if not top:
                continue
            if _LEGACY.match(line.lstrip()):
                findings.append((FAIL, host, "Legacy punt managed section marker"))
            if TOOL_IMPORT.fullmatch(line):
                imports.append(line)
            elif re.match(r"@(?:\./)?\.punt-labs/.*?/CLAUDE\.md", line.strip()):
                findings.append((FAIL, host, "Noncanonical Punt Labs guide import"))
        return imports, findings

    def _tool_findings(
        self, scope: Scope, tool: str, guide: Path, count: int, rules: list[str]
    ) -> list[Finding]:
        shared = scope is Scope.PROJECT
        label = self._label(scope, tool)
        rel = guide.relative_to(self._root)
        enabled = guide.with_name("enabled").is_file()
        findings = [
            (FAIL, label, detail)
            for detail in self._guide_issues(scope.host, rel, tool, guide, count)
        ]
        if shared and self._opt_out_conflicts(guide, count, rules):
            findings.append(
                (
                    FAIL,
                    label,
                    f"{rel.parent}/opt-out conflicts with shared activation or grants",
                )
            )
        findings.extend(self._installation_findings(tool, label, enabled))
        return findings or self._activation_finding(label, rel, enabled)

    @staticmethod
    def _label(scope: Scope, tool: str) -> str:
        if (scope, tool) == (Scope.PROJECT, "punt"):
            return LABEL
        return f"{tool} {scope.value} guide"

    @staticmethod
    def _activation_finding(label: str, rel: Path, enabled: bool) -> list[Finding]:
        if enabled:
            return [(PASS, label, str(rel))]
        return [(INFO, label, "punt is not enabled")] if label == LABEL else []

    @staticmethod
    def _installation_findings(tool: str, label: str, enabled: bool) -> list[Finding]:
        binary = _CLI_NAMES.get(tool, tool)
        if enabled and tool != "punt" and shutil.which(binary) is None:
            return [(FAIL, label, f"{tool} is enabled but is not installed on PATH")]
        return []

    def _opt_out_conflicts(self, guide: Path, count: int, rules: list[str]) -> bool:
        return guide.with_name("opt-out").is_file() and (
            bool(count)
            or guide.with_name("enabled").is_file()
            or self._has_grant(guide.parent.name, rules)
        )

    @staticmethod
    def _guide_issues(
        host: str, rel: Path, tool: str, guide: Path, count: int
    ) -> list[str]:
        enabled = guide.with_name("enabled").is_file()
        issues: list[str] = []
        if count > 1:
            issues.append(f"Duplicate @{rel} imports in {host}")
        if (count or enabled) and not guide.is_file():
            issues.append(f"Missing {rel}")
        if enabled and not count:
            issues.append(f"{host} does not import @{rel}")
        if count and not enabled:
            issues.append(f"{host} imports @{rel} but {tool} is not enabled")
        return issues

    @staticmethod
    def _has_grant(tool: str, rules: list[str]) -> bool:
        binary = _CLI_NAMES.get(tool, tool)
        server = "mic" if tool == "vox" else binary
        variant = re.escape(tool)
        return any(
            (tool != "punt" and rule.startswith((f"Bash({binary}:", f"Bash({binary} ")))
            or rule.startswith((f"Skill({tool}:", f"mcp__{server}__"))
            or re.match(rf"mcp__plugin_{variant}_.+?__", rule) is not None
            for rule in rules
        )

    def _settings_rules(self, scope: Scope) -> tuple[list[str], list[Finding]]:
        path = self._root / ".claude" / scope.settings
        owned: list[str] = []
        findings: list[Finding] = []
        for tier, rules in self._permission_arrays(path).items():
            if rules != sorted(rules):
                findings.append(
                    (WARN, scope.settings, f"permissions.{tier} is not sorted")
                )
            if tier in {"allow", "ask"}:
                owned.extend(rules)
        return owned, findings

    @staticmethod
    def _permission_arrays(path: Path) -> dict[str, list[str]]:
        if not path.is_file():
            return {}
        try:
            data: object = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            return {}
        permissions = (
            cast("dict[str, object]", data).get("permissions")
            if isinstance(data, dict)
            else None
        )
        if not isinstance(permissions, dict):
            return {}
        return {
            tier: [
                rule for rule in cast("list[object]", array) if isinstance(rule, str)
            ]
            for tier, array in cast("dict[str, object]", permissions).items()
            if isinstance(array, list)
        }

    def _ignore_findings(self) -> list[Finding]:
        missing = [
            path
            for path in _PROBES
            if git(
                self._root, "check-ignore", "-q", "--no-index", "--", path
            ).returncode
            != 0
        ]
        tracked = git(self._root, "ls-files", "-z", "--", *_PERSONAL_PATHS)
        findings = [
            (FAIL, "Personal enablement files", f"{path} is not ignored")
            for path in missing
        ]
        if tracked.returncode:
            findings.append(
                (FAIL, "Personal enablement files", "Cannot inspect Git index")
            )
        else:
            findings.extend(
                (FAIL, "Personal enablement files", f"{path} is tracked")
                for path in tracked.stdout.split("\0")
                if path
            )
        return findings
