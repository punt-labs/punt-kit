"""Phase 10 stops a plugin release that has no claude-plugins checkout."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from punt_kit.detect import detect
from punt_kit.phases.phase10_propagate import MarketplacePropagator
from punt_kit.phases.shared.errors import ReleaseError
from punt_kit.phases.shared.skips import SkipRecorder
from tests.helpers import fault_ops, project_with_origin

if TYPE_CHECKING:
    from pathlib import Path


def _never_merge(*_args: object, **_kwargs: object) -> bool:
    raise AssertionError("a release without the checkout opens no PR")


def test_a_missing_claude_plugins_checkout_fails_the_release(tmp_path: Path) -> None:
    root = project_with_origin(tmp_path).root
    manifest = root / ".claude-plugin" / "plugin.json"
    manifest.parent.mkdir(exist_ok=True)
    manifest.write_text('{"name": "proj", "version": "0.2.0"}\n')
    info = detect(root)
    assert info.is_plugin or info.is_hybrid

    ops = fault_ops()
    propagator = MarketplacePropagator(info, ops=ops, skips=SkipRecorder(ops=ops))

    with pytest.raises(ReleaseError, match="claude-plugins not found"):
        propagator.run("0.2.0", dry_run=False, merge_sibling=_never_merge)
