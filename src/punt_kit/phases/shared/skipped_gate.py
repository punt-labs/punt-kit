"""Decide which checks explain a required ``needs:`` gate that was skipped."""

from __future__ import annotations

from typing import Self, final

# Conclusions of a job that failed on its own. A job declared ``needs:`` on
# one of these is skipped. An optional job awaiting approval or an erroring
# optional status does not explain a skipped gate.
_BROKEN = frozenset({"failure", "timed_out", "startup_failure"})

# GitHub also skips a job whose ``needs:`` job was cancelled.
_CANCELLED = "cancelled"


@final
class SkippedGate:
    """The checks on a commit, judged for what explains a skipped gate.

    A check is broken when it concluded failure, timed_out or
    startup_failure, or when it was cancelled and not superseded. A
    cancelled check is superseded only by a check of the same workflow and
    name that concluded success and started after it: the later run of a
    cancel-in-progress duplicate. A same-name check from another workflow,
    a skipped or neutral run, or a run that started earlier does not
    supersede it.
    """

    __slots__ = ("_checks",)

    _checks: list[dict[str, object]]

    def __new__(cls, checks: list[dict[str, object]]) -> Self:
        """Judge ``checks``, each normalized with a workflow and a start time."""
        self = super().__new__(cls)
        self._checks = checks
        return self

    def broken(self) -> str:
        """Join the names of the checks that explain a skipped gate."""
        return ", ".join(
            self._name(c)
            for c in self._checks
            if self._conclusion(c) in _BROKEN
            or (self._conclusion(c) == _CANCELLED and not self._superseded(c))
        )

    def _superseded(self, cancelled: dict[str, object]) -> bool:
        """Whether a later success of the same workflow and name replaced it."""
        started = str(cancelled.get("startedAt") or "")
        return bool(started) and any(
            self._key(c) == self._key(cancelled)
            and self._conclusion(c) == "success"
            and str(c.get("startedAt") or "") > started
            for c in self._checks
        )

    @staticmethod
    def _key(check: dict[str, object]) -> tuple[str, str]:
        """The workflow and name that identify re-runs of one job."""
        return (str(check.get("workflow") or ""), str(check.get("name", "?")))

    @staticmethod
    def _name(check: dict[str, object]) -> str:
        return str(check.get("name", "?"))

    @staticmethod
    def _conclusion(check: dict[str, object]) -> str:
        return str(check.get("conclusion", "")).lower()
