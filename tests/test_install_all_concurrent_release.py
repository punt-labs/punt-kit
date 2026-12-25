"""Phase 10 keeps a pin another release merged while this one was running."""

from __future__ import annotations

from typing import TYPE_CHECKING

from punt_kit.detect import detect
from punt_kit.phases.phase10_propagate import InstallAllPropagator
from punt_kit.phases.shared.skips import SkipRecorder
from tests.helpers import fault_ops, git, git_out, make_sibling, project_with_origin

if TYPE_CHECKING:
    from pathlib import Path

_OLD = "aabb001"
_NEW = "aabb002"


def _install_all(*, proj: str, other: str) -> str:
    return (
        '#!/bin/sh\nGH="https://raw.githubusercontent.com/punt-labs"\n'
        f'curl -fsSL "$GH/proj/{proj}/install.sh" | sh\n'
        f'curl -fsSL "$GH/other/{other}/install.sh" | sh\n'
    )


def _merge_other_release(tmp_path: Path, sibling: Path) -> None:
    """Land the other tool's new pin on origin/main, unseen by ``sibling``."""
    origin, other = str(tmp_path / "origin.git"), tmp_path / "other-release"
    git(["clone", "--bare", str(sibling), origin], cwd=str(tmp_path))
    git(["remote", "set-url", "origin", origin], cwd=str(sibling))
    git(["clone", origin, str(other)], cwd=str(tmp_path))
    git(["config", "user.email", "test@test.com"], cwd=str(other))
    git(["config", "user.name", "Test"], cwd=str(other))
    (other / "install-all.sh").write_text(_install_all(proj=_OLD, other=_NEW))
    git(["commit", "-am", "other: new pin"], cwd=str(other))
    git(["push", "origin", "main"], cwd=str(other))


def test_a_pin_merged_during_this_release_survives(tmp_path: Path) -> None:
    info = project_with_origin(tmp_path)
    install_sha = git_out(
        ["log", "-1", "--format=%h", "--", "install.sh"], cwd=str(info.root)
    )
    sibling = make_sibling(
        tmp_path, ".github", {"install-all.sh": _install_all(proj=_OLD, other=_OLD)}
    )
    _merge_other_release(tmp_path, sibling)

    proposed: list[str] = []

    def merge(path: Path, *_args: object, **_kwargs: object) -> bool:
        proposed.append((path / "install-all.sh").read_text())
        return True

    ops = fault_ops()
    InstallAllPropagator(
        detect(tmp_path / "proj"), ops=ops, skips=SkipRecorder(ops=ops)
    ).run("0.2.0", dry_run=False, merge_sibling=merge)

    assert proposed == [_install_all(proj=install_sha, other=_NEW)]
