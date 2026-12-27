"""Phase 8 installs and restores the extras the project's installer uses.

A project whose standard install carries an extra (vox's install.sh installs
``punt-vox[call]``) declares it in ``[tool.punt-kit.release] install-extras``.
Phase 8 then verifies the published package with those extras and restores
the editable install with them, so the release neither tests nor leaves
behind an install the project's users never get.
"""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import pytest

from punt_kit.detect import detect
from punt_kit.phases.phase08_verify_pypi import Phase8VerifyPypi
from punt_kit.phases.shared.errors import ReleaseError
from punt_kit.phases.shared.skips import SkipRecorder
from tests.harness.fault_ops import CompletedProcessSpec, FaultRule
from tests.helpers import fault_ops, make_release_project, uv_receipt

if TYPE_CHECKING:
    from pathlib import Path


def _project(tmp_path: Path, release_table: str) -> Path:
    root = make_release_project(tmp_path)
    pyproject = root / "pyproject.toml"
    pyproject.write_text(
        pyproject.read_text()
        + '\n[project.optional-dependencies]\ncall = ["sounddevice"]\n'
        + f"\n[tool.punt-kit.release]\n{release_table}\n"
    )
    subprocess.run(["git", "tag", "v0.1.0"], cwd=root, check=True)
    return root


def test_declared_extras_are_installed_and_restored(tmp_path: Path) -> None:
    root = _project(tmp_path, 'install-extras = ["call"]')
    install = FaultRule(
        match=[
            "uv",
            "tool",
            "install",
            "--force",
            "--refresh",
            "test-pkg[call]==0.1.0",
        ],
        response=CompletedProcessSpec(),
    )
    restore = FaultRule(
        match=["uv", "tool", "install", "--force", "--editable", ".[call]"],
        response=CompletedProcessSpec(),
    )
    linked = FaultRule(
        match=["uv", "tool", "dir"],
        response=CompletedProcessSpec(
            stdout=str(uv_receipt(tmp_path / "uv-tools", f'editable = "{root}"'))
        ),
    )
    ops = fault_ops(rules=[linked, install, restore])

    Phase8VerifyPypi(
        detect(root), "0.1.0", dry_run=False, ops=ops, skips=SkipRecorder(ops=ops)
    ).run()

    assert install.consumed == 1
    assert restore.consumed == 1


def test_an_extra_spelled_another_pep_685_way_is_accepted(tmp_path: Path) -> None:
    """``Call`` names the ``call`` extra: PEP 685 compares normalized names."""
    root = _project(tmp_path, 'install-extras = ["Call"]')
    install = FaultRule(
        match=[
            "uv",
            "tool",
            "install",
            "--force",
            "--refresh",
            "test-pkg[Call]==0.1.0",
        ],
        response=CompletedProcessSpec(),
    )
    restore = FaultRule(
        match=["uv", "tool", "install", "--force", "--editable", ".[Call]"],
        response=CompletedProcessSpec(),
    )
    linked = FaultRule(
        match=["uv", "tool", "dir"],
        response=CompletedProcessSpec(
            stdout=str(uv_receipt(tmp_path / "uv-tools", f'editable = "{root}"'))
        ),
    )
    ops = fault_ops(rules=[linked, install, restore])

    Phase8VerifyPypi(
        detect(root), "0.1.0", dry_run=False, ops=ops, skips=SkipRecorder(ops=ops)
    ).run()

    assert install.consumed == 1


def test_an_extra_the_package_does_not_define_fails(tmp_path: Path) -> None:
    """uv only warns about a missing extra, so a typo would verify nothing."""
    root = _project(tmp_path, 'install-extras = ["cal"]')
    ops = fault_ops()

    with pytest.raises(ReleaseError, match="cal"):
        Phase8VerifyPypi(
            detect(root), "0.1.0", dry_run=False, ops=ops, skips=SkipRecorder(ops=ops)
        ).run()


def test_an_extras_declaration_that_is_not_a_list_of_names_fails(
    tmp_path: Path,
) -> None:
    root = _project(tmp_path, 'install-extras = "call"')
    ops = fault_ops()

    with pytest.raises(ReleaseError, match="install-extras"):
        Phase8VerifyPypi(
            detect(root), "0.1.0", dry_run=False, ops=ops, skips=SkipRecorder(ops=ops)
        ).run()
