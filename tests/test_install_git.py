"""Tests for install_git."""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest

from punt_kit.install_git import InstallError, MarketplaceGitEnvironment

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.skipif(shutil.which("git") is None, reason="requires Git")
def test_marketplace_preserves_nonrewrite_git_c_options(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "http.proxy")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "http://default.invalid:3128")
    monkeypatch.setenv(
        "GIT_CONFIG_PARAMETERS",
        "'http.proxy'='http://proxy.invalid:3128' "
        "'http.extraHeader'='X-Demo: let'\\''s '\\!'' "
        "'http.sslVerify'= 'url.example.invalid.insteadOf=git@'",
    )

    env = MarketplaceGitEnvironment().prepare()

    assert env["GIT_CONFIG_COUNT"] == "7"
    assert [env[f"GIT_CONFIG_KEY_{index}"] for index in range(4)] == [
        "http.proxy",
        "http.proxy",
        "http.extraheader",
        "http.sslverify",
    ]
    assert [env[f"GIT_CONFIG_VALUE_{index}"] for index in range(4)] == [
        "http://default.invalid:3128",
        "http://proxy.invalid:3128",
        "X-Demo: let's !",
        "true",
    ]
    assert "GIT_CONFIG_PARAMETERS" not in env


@pytest.mark.skipif(shutil.which("git") is None, reason="requires Git")
@pytest.mark.parametrize("indexed", [False, True])
def test_marketplace_flattens_includes_without_their_rewrites(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, indexed: bool
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    (tmp_path / "outer.gitconfig").write_text(
        "[include]\npath = inner.gitconfig\n", encoding="utf-8"
    )
    (tmp_path / "inner.gitconfig").write_text(
        '[url "git@example.invalid:"]\n'
        "insteadOf = git@github.com:punt-labs/claude-plugins\n"
        "[http]\nproxy = http://proxy.invalid:3128\n",
        encoding="utf-8",
    )
    if indexed:
        monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
        monkeypatch.setenv("GIT_CONFIG_KEY_0", "include.path")
        monkeypatch.setenv("GIT_CONFIG_VALUE_0", "~/outer.gitconfig")
    else:
        monkeypatch.setenv(
            "GIT_CONFIG_PARAMETERS", "'include.path'='~/outer.gitconfig'"
        )

    env = MarketplaceGitEnvironment().prepare()

    assert env["GIT_CONFIG_COUNT"] == "4"
    assert env["GIT_CONFIG_KEY_0"] == "http.proxy"
    assert env["GIT_CONFIG_VALUE_0"] == "http://proxy.invalid:3128"
    assert env["GIT_CONFIG_KEY_1"] == "url.https://github.com/punt-labs/.insteadOf"
    assert "GIT_CONFIG_PARAMETERS" not in env


@pytest.mark.skipif(shutil.which("git") is None, reason="requires Git")
def test_marketplace_diagnoses_conditional_git_command_includes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GIT_CONFIG_COUNT", "0")
    monkeypatch.setenv(
        "GIT_CONFIG_PARAMETERS",
        "'includeIf.gitdir:/**.path'='/unused/special.gitconfig'",
    )

    with pytest.raises(
        InstallError, match="Move conditional Git command includes to your Git config"
    ):
        MarketplaceGitEnvironment().prepare()


@pytest.mark.skipif(shutil.which("git") is None, reason="requires Git")
def test_marketplace_does_not_echo_invalid_git_c_options(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GIT_CONFIG_COUNT", "0")
    monkeypatch.setenv("GIT_CONFIG_PARAMETERS", "secret-invalid-setting")

    with pytest.raises(
        InstallError,
        match="^Could not read inherited Git command settings; "
        "check Git options and include paths$",
    ):
        MarketplaceGitEnvironment().prepare()


@pytest.mark.skipif(shutil.which("git") is None, reason="requires Git")
@pytest.mark.parametrize(
    "address",
    [
        "https://github.com/punt-labs/claude-plugins.git",
        "git@github.com:punt-labs/claude-plugins.git",
        "ssh://git@github.com/punt-labs/claude-plugins.git",
        "http://github.com/punt-labs/claude-plugins.git",
    ],
)
def test_marketplace_is_fetched_over_https_when_git_prefers_ssh(
    address: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = tmp_path / "gitconfig"
    config.write_text(
        '[url "git@github.com:"]\ninsteadOf = https://github.com/\n', encoding="utf-8"
    )
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))

    assert _fetched(address) == "https://github.com/punt-labs/claude-plugins.git"


@pytest.mark.skipif(shutil.which("git") is None, reason="requires Git")
@pytest.mark.parametrize(
    "mirror", ["https://mirror.invalid/github/", "git@mirror.invalid:github/"]
)
@pytest.mark.parametrize(
    "address", ["https://github.com/", "git@github.com:", "ssh://git@github.com/"]
)
def test_marketplace_is_fetched_from_the_mirror_git_is_set_to_use(
    address: str, mirror: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = tmp_path / "gitconfig"
    config.write_text(f'[url "{mirror}"]\ninsteadOf = {address}\n', encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))

    repository = "punt-labs/claude-plugins.git"

    assert _fetched(f"{address}{repository}") == f"{mirror}{repository}"


@pytest.mark.skipif(shutil.which("git") is None, reason="requires Git")
def test_marketplace_reports_an_unreadable_git_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = tmp_path / "gitconfig"
    config.write_text("[broken\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))

    with pytest.raises(InstallError, match="Could not read your Git address settings"):
        MarketplaceGitEnvironment().prepare()


def _fetched(address: str) -> str:
    """Return the address Git uses for one it is given."""
    return subprocess.run(
        ["git", "ls-remote", "--get-url", address],
        env=MarketplaceGitEnvironment().prepare(),
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
