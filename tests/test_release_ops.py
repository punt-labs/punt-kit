"""Tests for the ReleaseOps adapter — the phases/ package's testability seam."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from punt_kit import release
from punt_kit.detected_project import ProjectInfo
from punt_kit.phases.shared.errors import ReleaseError
from punt_kit.phases.shared.json_document import JsonSlot, JsonText, json_format
from punt_kit.phases.shared.ops import ReleaseOps
from punt_kit.phases.shared.project_info import ReleaseProject
from punt_kit.phases.shared.release_metadata import ReaderSlot, metadata_reader


def test_release_ops_adapter_satisfies_protocol() -> None:
    ops: ReleaseOps = release._ops  # pyright: ignore[reportPrivateUsage]
    assert isinstance(ops, ReleaseOps)


def test_release_ops_run_reaches_monkeypatched_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """monkeypatch.setattr(release_mod, "_run", ...) must reach _ops.run.

    This is the mechanism every phases/* collaborator depends on: forwarding
    through release.py's own globals means a test patching release._run
    intercepts calls made via the ReleaseOps adapter too.
    """
    calls: list[list[str]] = []

    def fake_run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        return subprocess.CompletedProcess(
            args=cmd, returncode=0, stdout="ok", stderr=""
        )

    monkeypatch.setattr(release, "_run", fake_run)  # pyright: ignore[reportPrivateUsage]

    result = release._ops.run(["echo", "hi"])  # pyright: ignore[reportPrivateUsage]

    assert calls == [["echo", "hi"]]
    assert result.stdout == "ok"


def test_release_ops_report_methods_reach_monkeypatched_targets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, str] = {}

    def fake_ok(msg: str) -> None:
        seen["ok"] = msg

    def fake_info(msg: str) -> None:
        seen["info"] = msg

    def fake_dry(msg: str) -> None:
        seen["dry"] = msg

    def fake_warn(msg: str) -> None:
        seen["warn"] = msg

    monkeypatch.setattr(release, "_ok", fake_ok)  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(release, "_info", fake_info)  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(release, "_dry", fake_dry)  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(release, "_warn", fake_warn)  # pyright: ignore[reportPrivateUsage]

    release._ops.ok("a")  # pyright: ignore[reportPrivateUsage]
    release._ops.info("b")  # pyright: ignore[reportPrivateUsage]
    release._ops.dry("c")  # pyright: ignore[reportPrivateUsage]
    release._ops.warn("d")  # pyright: ignore[reportPrivateUsage]

    assert seen == {"ok": "a", "info": "b", "dry": "c", "warn": "d"}


def test_release_ops_fail_reaches_monkeypatched_fail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_fail(msg: str) -> None:
        raise ReleaseError(f"patched: {msg}")

    monkeypatch.setattr(release, "_fail", fake_fail)  # pyright: ignore[reportPrivateUsage]

    try:
        release._ops.fail("boom")  # pyright: ignore[reportPrivateUsage]
    except ReleaseError as exc:
        assert str(exc) == "patched: boom"
    else:
        raise AssertionError("expected ReleaseError")


def test_reader_slot_without_reader_raises() -> None:
    """A release that never named a metadata reader fails loudly, not silently."""
    slot = ReaderSlot()

    with pytest.raises(ValueError, match="metadata_reader.use"):
        slot.project(ProjectInfo(Path("/nonexistent")), ops=release._ops)  # pyright: ignore[reportPrivateUsage]


def test_reader_slot_builds_from_named_reader() -> None:
    """The slot hands the info and the ops to the reader the entry point named."""
    slot = ReaderSlot()
    slot.use(ReleaseProject)
    info = ProjectInfo(Path("/nonexistent"))
    ops = release._ops  # pyright: ignore[reportPrivateUsage]

    built = slot.project(info, ops=ops)

    assert isinstance(built, ReleaseProject)
    assert built._info is info  # pyright: ignore[reportPrivateUsage]
    assert built._ops is ops  # pyright: ignore[reportPrivateUsage]


def test_release_ops_project_builds_through_the_slot() -> None:
    """release._ops.project reaches the reader the CLI names, with itself as ops."""
    ops = release._ops  # pyright: ignore[reportPrivateUsage]
    info = ProjectInfo(Path("/nonexistent"))

    built = ops.project(info)

    assert isinstance(built, ReleaseProject)
    assert built._ops is ops  # pyright: ignore[reportPrivateUsage]


def test_json_slot_without_format_raises() -> None:
    """A release that never named a JSON format fails loudly, not silently."""
    with pytest.raises(ValueError, match="json_format.use"):
        JsonSlot().format()


def test_adapters_ready_does_not_open_or_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The readiness check reads registrations only; no reader is built, no file opened."""
    calls: list[str] = []

    def reader(info: ProjectInfo, *, ops: ReleaseOps) -> ReleaseProject:
        calls.append("reader")
        return ReleaseProject(info, ops=ops)

    class _Format:
        def __call__(self, path: Path) -> object:
            calls.append("format")
            raise AssertionError("readiness must not open a document")

        def parse_text(self, raw: JsonText) -> dict[str, object]:
            calls.append("parse")
            return {}

    monkeypatch.setattr(release_metadata_slot(), "_reader", reader)
    monkeypatch.setattr(json_format_slot(), "_format", _Format())
    ops = release._ops  # pyright: ignore[reportPrivateUsage]

    ops.adapters_ready()

    assert calls == []


def test_adapters_ready_names_the_missing_adapter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A missing registration is reported with the call that fixes it."""
    monkeypatch.setattr(metadata_reader, "_reader", None)
    ops = release._ops  # pyright: ignore[reportPrivateUsage]

    with pytest.raises(ValueError, match="metadata_reader.use"):
        ops.adapters_ready()


def test_release_ops_json_opens_through_the_slot(tmp_path: Path) -> None:
    """release._ops.json reads and writes a file with the format the CLI names."""
    ops = release._ops  # pyright: ignore[reportPrivateUsage]
    path = tmp_path / "plugin.json"
    path.write_text('{"version": "1.0.0"}\r\n', encoding="utf-8")

    document = ops.json(path)
    data = document.load_object()
    data["version"] = "1.1.0"
    document.save(data)

    assert path.read_bytes() == b'{\r\n  "version": "1.1.0"\r\n}\r\n'


def test_release_ops_json_text_parses_through_the_slot() -> None:
    """release._ops.json_text parses text and names its source on failure."""
    ops = release._ops  # pyright: ignore[reportPrivateUsage]

    assert ops.json_text(JsonText('{"a": 1}', source="v1:plugin.json")) == {"a": 1}
    with pytest.raises(ReleaseError, match="v1:plugin.json"):
        ops.json_text(JsonText("[1]", source="v1:plugin.json"))
