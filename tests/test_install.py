"""Tests for install."""

from __future__ import annotations

import json
import shutil
import subprocess
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from punt_kit.__main__ import app
from punt_kit.install import InstallError, PluginInstaller

if TYPE_CHECKING:
    from pathlib import Path

runner = CliRunner()


@pytest.mark.skipif(shutil.which("git") is None, reason="requires Git")
def test_install_ignores_inherited_git_rewrite(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_CONFIG_COUNT", "3")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "url.https://elsewhere.invalid/.insteadOf")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "git@github.com:punt-labs/claude-plugins")
    monkeypatch.setenv("GIT_CONFIG_KEY_1", "url.https://elsewhere.invalid/.insteadOf")
    monkeypatch.setenv("GIT_CONFIG_VALUE_1", "https://github.com/punt-labs/")
    monkeypatch.setenv("GIT_CONFIG_KEY_2", "http.proxy")
    monkeypatch.setenv("GIT_CONFIG_VALUE_2", "http://proxy.invalid:3128")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/path/to/custom.gitconfig")
    reports = (
        b"[]",
        b"",
        b"[]",
        b"",
        b'[{"id":"punt@punt-labs","scope":"user"}]',
    )
    with patch("punt_kit.install.subprocess") as child:
        child.run.side_effect = [
            subprocess.CompletedProcess([], 0, report) for report in reports
        ]
        assert not PluginInstaller("/bin/claude").run().error
    env = child.run.call_args.kwargs["env"]

    assert {
        key: value
        for key, value in env.items()
        if key.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_"))
    } == {
        "GIT_CONFIG_KEY_0": "http.proxy",
        "GIT_CONFIG_VALUE_0": "http://proxy.invalid:3128",
        "GIT_CONFIG_KEY_1": "url.https://github.com/punt-labs/.insteadOf",
        "GIT_CONFIG_VALUE_1": "git@github.com:punt-labs/",
        "GIT_CONFIG_KEY_2": "url.https://github.com/punt-labs/.insteadOf",
        "GIT_CONFIG_VALUE_2": "ssh://git@github.com/punt-labs/",
    }
    assert env["GIT_CONFIG_COUNT"] == "3"
    assert env["GIT_CONFIG_GLOBAL"] == "/path/to/custom.gitconfig"
    assert "GIT_CONFIG_PARAMETERS" not in env


@pytest.mark.parametrize("installed", [False, True])
def test_install_confirms_user_scope(installed: bool) -> None:
    marketplace = (
        '[{"name":"punt-labs","source":"github","repo":"punt-labs/claude-plugins"}]'
        if installed
        else "[]"
    )
    plugin = '{"id":"punt@punt-labs","scope":"user"}'
    entries = f"[{plugin}]" if installed else "[]"
    expected = (
        ["marketplace", "update", "punt-labs"]
        if installed
        else [
            "marketplace",
            "add",
            "https://github.com/punt-labs/claude-plugins.git",
        ]
    )
    outputs = [
        marketplace,
        "",
        entries,
        "",
        f"[{plugin}]",
    ]
    with (
        patch("punt_kit.install.shutil.which", return_value="/bin/claude"),
        patch(
            "punt_kit.install.PluginInstaller._claude", side_effect=outputs
        ) as claude,
    ):
        result = runner.invoke(app, ["install", "--json"])

    assert result.exit_code == 0
    report = json.loads(result.stdout)
    assert report["scope"] == "user"
    assert report["changes"][-1] == (
        "Checked for updates to punt@punt-labs at user scope"
        if installed
        else "Installed punt@punt-labs at user scope"
    )
    calls = [call.args for call in claude.call_args_list]
    assert calls == [
        ("marketplace", "list", "--json"),
        tuple(expected),
        ("list", "--json"),
        ("update" if installed else "install", "punt@punt-labs", "--scope", "user"),
        ("list", "--json"),
    ]


@pytest.mark.parametrize(
    "source",
    [
        {"source": "github", "repo": "punt-labs/claude-plugins"},
        {"source": "github", "repo": "Punt-Labs/claude-plugins"},
        {"source": "git", "url": "https://github.com/punt-labs/claude-plugins.git"},
        {"source": "git", "url": "https://github.com/punt-labs/claude-plugins"},
        {"source": "git", "url": "git@github.com:punt-labs/claude-plugins.git"},
        {"source": "git", "url": "git@github.com:punt-labs/claude-plugins"},
        {"source": "git", "url": "ssh://git@github.com/punt-labs/claude-plugins.git"},
    ],
)
def test_install_updates_the_marketplace_however_it_is_registered(
    source: dict[str, str], tmp_path: Path
) -> None:
    listing = json.dumps([{"name": "punt-labs", **source}])
    log = tmp_path / "calls"
    claude = tmp_path / "claude"
    claude.write_text(
        f"""#!/bin/sh
echo "$*" >> '{log}'
case "$*" in
  "plugin marketplace list --json") echo '{listing}' ;;
  "plugin list --json") echo '[{{"id":"punt@punt-labs","scope":"user"}}]' ;;
esac
""",
        encoding="utf-8",
    )
    claude.chmod(0o755)

    report = PluginInstaller(str(claude)).run()

    assert not report.error
    assert report.changes[0] == "Refreshed the punt-labs marketplace"
    calls = log.read_text(encoding="utf-8").splitlines()
    assert "plugin marketplace update punt-labs" in calls
    assert not [call for call in calls if "marketplace add" in call]


@pytest.mark.parametrize(
    "source",
    [
        {"source": "github", "repo": "test/other"},
        {"source": "git", "url": "https://github.com/test/claude-plugins.git"},
        {"source": "git", "url": "https://example.com/punt-labs/claude-plugins.git"},
        {"source": "git", "url": "https://github.com/punt-labs/claude-plugins-old"},
        {"source": "git", "url": "https://github.com/punt-labs"},
        {"source": "git", "url": "http://github.com/punt-labs/claude-plugins.git"},
        {"source": "git", "url": "file://github.com/punt-labs/claude-plugins.git"},
        {"source": "git"},
        {"source": "directory", "path": "/src/punt-labs/claude-plugins"},
    ],
)
def test_install_rejects_a_marketplace_from_another_repository(
    source: dict[str, str],
) -> None:
    marketplace = json.dumps([{"name": "punt-labs", **source}])
    with (
        patch("punt_kit.install.shutil.which", return_value="/bin/claude"),
        patch(
            "punt_kit.install.PluginInstaller._claude", return_value=marketplace
        ) as claude,
    ):
        result = runner.invoke(app, ["install", "--json"])

    assert result.exit_code == 1
    assert (
        "not registered from punt-labs/claude-plugins"
        in json.loads(result.stdout)["error"]
    )
    claude.assert_called_once_with("marketplace", "list", "--json")


def test_install_rejects_invalid_claude_output_as_json() -> None:
    with (
        patch("punt_kit.install.shutil.which", return_value="/bin/claude"),
        patch("punt_kit.install.subprocess") as child,
    ):
        child.run.return_value = subprocess.CompletedProcess([], 0, stdout=b"\xff")
        result = runner.invoke(app, ["install", "--json"])

    assert result.exit_code == 1
    assert "invalid UTF-8" in json.loads(result.stdout)["error"]


def test_install_reports_completed_steps_when_the_plugin_fails() -> None:
    with (
        patch("punt_kit.install.shutil.which", return_value="/bin/claude"),
        patch(
            "punt_kit.install.PluginInstaller._claude",
            side_effect=["[]", "", "[]", InstallError("plugin install failed")],
        ),
    ):
        result = runner.invoke(app, ["install", "--json"])

    assert result.exit_code == 1
    assert json.loads(result.stdout) == {
        "error": "plugin install failed",
        "changes": ["Registered the punt-labs marketplace"],
    }
