"""Check guide refresh when personal and shared deposits coexist."""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

from punt_kit.enablement import PuntEnablement
from punt_kit.enablement_paths import Scope

if TYPE_CHECKING:
    from pathlib import Path


def test_personal_refresh_when_project_is_also_enabled(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    personal = PuntEnablement(tmp_path)
    assert not personal.enable().error
    assert not PuntEnablement(tmp_path, Scope.PROJECT).enable().error
    local = tmp_path / ".punt-labs/local/punt/CLAUDE.md"
    project = tmp_path / ".punt-labs/punt/CLAUDE.md"
    shipped = local.read_bytes()
    local.write_text("old personal guide")
    project.write_text("pinned project guide")

    assert not personal.enable(refresh=True).error
    assert local.read_bytes() == shipped
    assert project.read_text() == "pinned project guide"
