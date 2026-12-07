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
    re-run. A cancelled check is superseded only by a later run of the same
    job (the same check name from the same producer, a workflow file or,
    for a run outside Actions, a GitHub App, with a larger CheckRun
    databaseId) that concluded success: the later run of a
    cancel-in-progress duplicate, which may belong to another execution of
    the file. A same-name check from another producer, a skipped or neutral
    run, or an earlier run does not supersede it. A cancelled check
    is being re-run while a check of the same job has not completed; the
    verdict on it waits for that run. Each skipped gate is judged against
    only the checks that can explain it.
    """

    __slots__ = ("_checks", "_pool")

    # The checks judged broken or not.
    _checks: list[dict[str, object]]
    # The checks searched for a later run that supersedes or re-runs a cancel.
    _pool: list[dict[str, object]]

    def __new__(cls, checks: list[dict[str, object]]) -> Self:
        """Judge ``checks``, each with a workflow, an execution and a run id."""
        self = super().__new__(cls)
        self._checks = checks
        self._pool = checks
        return self

    @classmethod
    def _within(
        cls, judged: list[dict[str, object]], pool: list[dict[str, object]]
    ) -> Self:
        """Judge ``judged``, searching ``pool`` for later runs of a cancelled job."""
        self = cls(pool)
        self._checks = judged
        return self

    def blamed(self, gates: list[dict[str, object]]) -> list[str]:
        """List the names of the skipped ``gates`` that a broken check explains."""
        return [self._name(g) for g in gates if self._scope(self._pool, g).broken()]

    def broken_for(self, gates: list[dict[str, object]]) -> list[str]:
        """List, once each, the broken checks that explain any of ``gates``."""
        scopes = [self._scope(self._pool, g) for g in gates]
        return list(dict.fromkeys(n for s in scopes for n in s.broken()))

    def reruns_for(self, gates: list[dict[str, object]]) -> list[str]:
        """List, once each, the re-runs whose result decides any of ``gates``."""
        scopes = [self._scope(self._pool, g) for g in gates]
        return list(dict.fromkeys(n for s in scopes for n in s.reruns()))

    @staticmethod
    def _scope(checks: list[dict[str, object]], gate: dict[str, object]) -> SkippedGate:
        """Judge only the ``checks`` that can explain why ``gate`` was skipped.

        A ``needs:`` job and the job it needs run in one execution of one
        workflow file, so a skipped CheckRun (a check that carries a
        ``workflow``) is explained only by CheckRuns of its own execution. A
        later run that supersedes or re-runs a cancelled one may be in
        another execution of the same file, so those are searched across the
        file. A status context carries no workflow, so every check can
        explain it.
        """
        if "workflow" not in gate:
            return SkippedGate(checks)
        # A CheckRun with no workflowRun (a GitHub App's, such as CodeQL's)
        # has its app as its workflow key and an empty execution key: it is
        # judged only among that app's runs. A status context has no workflow
        # key, so it is never pooled.
        pool = [c for c in checks if c.get("workflow") == gate["workflow"]]
        own = [c for c in pool if c.get("execution") == gate.get("execution")]
        return SkippedGate._within(own, pool)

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
            for c in self._pool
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
            for c in self._pool
        )

    def _superseded(self, cancelled: dict[str, object]) -> bool:
        """Whether a later run of the same job concluded success.

        GitHub gives a later CheckRun a larger databaseId. A run cancelled
        while queued has no start time, so the id, not the start, orders runs.
        """
        run = self._run_id(cancelled)
        return run is not None and any(
            self._key(c) == self._key(cancelled)
            and self._conclusion(c) == "success"
            and (later := self._run_id(c)) is not None
            and later > run
            for c in self._pool
        )

    @staticmethod
    def _run_id(check: dict[str, object]) -> int | None:
        # None: a check GitHub gave no databaseId cannot be ordered.
        run = check.get("runId")
        return run if isinstance(run, int) and not isinstance(run, bool) else None

    @staticmethod
    def _key(check: dict[str, object]) -> tuple[str, str]:
        """Return the producer (workflow file or app) and name of one job."""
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
