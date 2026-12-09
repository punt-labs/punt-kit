"""Summarize a project's status for punt-kit."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from punt_kit import __version__
from punt_kit.enablement_paths import ActivationState, activation_state

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_kit.detected_project import ProjectInfo


@dataclass(frozen=True)
class StatusInfo:
    """Record a project's detected configuration."""

    punt_kit_version: str
    language: str | None
    project_type: str | None
    is_plugin: bool
    is_mcp_server: bool
    enablement: ActivationState


def run_status(detector: Callable[[Path], ProjectInfo], path: str = ".") -> StatusInfo:
    """Gather project status information.

    Args:
        detector: Scans a resolved directory; the CLI passes
            ``punt_kit.detect.detect``.
        path: The directory as the caller named it; enablement resolves its
            root from this spelling.

    Raises:
        ReleaseError: A project file detection reads is unreadable.
    """
    directory = Path(path).resolve()
    info = detector(directory)

    return StatusInfo(
        punt_kit_version=__version__,
        language=info.language,
        project_type=info.project_type,
        is_plugin=info.is_plugin,
        is_mcp_server=info.is_mcp_server,
        enablement=activation_state(ActivationState.resolve_root(directory, path)),
    )
