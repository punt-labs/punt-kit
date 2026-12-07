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
    startup_failure, or when it was cancelled, not superseded and not being
    re-run. A cancelled check is superseded only by a check of the same
    workflow and name that concluded success and started after it: the
    later run of a cancel-in-progress duplicate. A same-name check from
    another workflow, a skipped or neutral run, or a run that started
    earlier does not supersede it. A cancelled check is being re-run while
    a check of the same workflow and name has not completed; the verdict on
    it waits for that run. Each skipped gate is judged against only the
    checks that can explain it.
    """

    __slots__ = ("_checks",)

    _checks: list[dict[str, object]]

    def __new__(cls, checks: list[dict[str, object]]) -> Self:
        """Judge ``checks``, each normalized with a workflow and a start time."""
        self = super().__new__(cls)
        self._checks = checks
        return self

    def blamed(self, gates: list[dict[str, object]]) -> list[str]:
        """List the names of the skipped ``gates`` that a broken check explains."""
        return [self._name(g) for g in gates if self._scope(self._checks, g).broken()]

    def broken_for(self, gates: list[dict[str, object]]) -> list[str]:
        """List, once each, the broken checks that explain any of ``gates``."""
        scopes = [self._scope(self._checks, g) for g in gates]
        return list(dict.fromkeys(n for s in scopes for n in s.broken()))

    def reruns_for(self, gates: list[dict[str, object]]) -> list[str]:
        """List, once each, the re-runs whose result decides any of ``gates``."""
        scopes = [self._scope(self._checks, g) for g in gates]
        return list(dict.fromkeys(n for s in scopes for n in s.reruns()))

    @staticmethod
    def _scope(checks: list[dict[str, object]], gate: dict[str, object]) -> SkippedGate:
        """Judge only the ``checks`` that can explain why ``gate`` was skipped.

        A ``needs:`` job and the job it needs run in one workflow, so a
        skipped CheckRun (a check that carries a ``workflow``) is explained
        only by CheckRuns of its workflow. A status context carries no
        workflow, so every check can explain it.
        """
        if "workflow" not in gate:
            return SkippedGate(checks)
        return SkippedGate(
            [c for c in checks if "workflow" in c and c["workflow"] == gate["workflow"]]
        )

    def broken(self) -> list[str]:
        """List the names of the checks that explain a skipped gate."""
        cancels = self._open_cancels()
        return [
            self._name(c)
            for c in self._checks
            if self._conclusion(c) in _BROKEN
            or (c in cancels and not self._rerunning(c))
        ]

    def reruns(self) -> list[str]:
        """List the unfinished re-runs of cancelled checks not yet superseded."""
        keys = {self._key(c) for c in self._open_cancels()}
        return [
            self._name(c)
            for c in self._checks
            if not self._completed(c) and self._key(c) in keys
        ]

    def _open_cancels(self) -> list[dict[str, object]]:
        """List the cancelled checks that no later success replaced."""
        return [
            c
            for c in self._checks
            if self._conclusion(c) == _CANCELLED and not self._superseded(c)
        ]

    def _rerunning(self, cancelled: dict[str, object]) -> bool:
        """Whether a run of the same workflow and name has not completed."""
        return any(
            self._key(c) == self._key(cancelled) and not self._completed(c)
            for c in self._checks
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
        """Return the workflow file id and check name that identify one job."""
        return (str(check.get("workflow") or ""), str(check.get("name", "?")))

    @staticmethod
    def _name(check: dict[str, object]) -> str:
        return str(check.get("name", "?"))

    @staticmethod
    def _completed(check: dict[str, object]) -> bool:
        return str(check.get("status", "")).upper() == "COMPLETED"

    @staticmethod
    def _conclusion(check: dict[str, object]) -> str:
        return str(check.get("conclusion", "")).lower()
