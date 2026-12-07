"""Bound how long the required-checks waiter has nothing required to wait on."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Self, final

from punt_kit.phases.shared.timeouts import REQUIRED_CHECK_APPEAR

if TYPE_CHECKING:
    from punt_kit.phases.shared.ops import ReleaseOps

# A commit that will never register a single check — [skip ci] on the head
# commit, or every workflow's `paths:` filter excluding every changed file —
# looks identical, from the poll loop's point of view, to a commit whose
# checks just haven't started yet. Left unbounded, the loop waits out the
# full CI_WATCH deadline (two hours) before failing, so a PR carrying
# [skip ci] would hang the release instead of failing fast. Five minutes is
# long enough for GitHub to attach the first
# CheckRun to a commit that has any workflows to run at all, and short
# enough that a genuine zero-checks misconfiguration surfaces as a fast,
# actionable failure instead of a silent multi-hour stall.
#
# When checks are registered but none is required, the window restarts on
# every poll that sees other checks still running: a required job that depends
# on other jobs (a `check` job gated on the test matrix) has no check run until
# those jobs finish. REQUIRED_CHECK_APPEAR bounds how far those restarts reach.
NO_CHECKS_GRACE = 300

_CONFIG_CAUSES = (
    "Likely causes: branch protection/ruleset names a required check that has "
    "not run on this PR, or the wrong workflow is configured as required. Fix "
    "the required-checks configuration, then resume."
)


@final
class RequiredCheckWindow:
    """Fail a PR that never presents a required check to wait on.

    Two budgets apply. The grace window (``NO_CHECKS_GRACE``) runs while
    nothing relevant is registered and restarts on every poll that sees other
    checks still running, because a required job that depends on other jobs
    does not exist until they finish. The appearance cap
    (``REQUIRED_CHECK_APPEAR``) counts from the first poll that saw checks
    with none required and is never restarted, so a non-required check that
    never finishes cannot keep the grace window open indefinitely.
    """

    __slots__ = ("_appear_deadline", "_grace_deadline", "_ops", "_pr_number")

    _ops: ReleaseOps
    _pr_number: int
    _grace_deadline: float
    # None until a poll first sees checks registered with none required; the
    # cap counts from that poll, not from the start of the wait.
    _appear_deadline: float | None

    def __new__(cls, ops: ReleaseOps, pr_number: int) -> Self:
        """Open the grace window for ``pr_number`` at the current time."""
        self = super().__new__(cls)
        self._ops = ops
        self._pr_number = pr_number
        self._grace_deadline = time.time() + NO_CHECKS_GRACE
        self._appear_deadline = None
        return self

    def others_running(self, running: str) -> None:
        """Keep waiting while the checks named in ``running`` are unfinished.

        Raises:
            ReleaseError: No check became required within
                ``REQUIRED_CHECK_APPEAR`` of the first poll that saw checks
                with none required.
        """
        now = time.time()
        cap = self._appear_cap(now)
        if now >= cap:
            minutes = -(-REQUIRED_CHECK_APPEAR // 60)
            self._ops.fail(
                f"CI checks are registered on PR #{self._pr_number}, but no "
                f"check became required within {minutes} minutes; still "
                f"running: {running}. A check that never finishes (a dead "
                "runner, an environment awaiting approval, a status stuck "
                f"pending) cannot gate the release. {_CONFIG_CAUSES}"
            )
        self._grace_deadline = min(now + NO_CHECKS_GRACE, cap)
        self._ops.info(f"No required check yet; waiting for: {running}")

    def expire(self, *, checks_present: bool) -> None:
        """Fail once the grace window has passed with nothing to wait on.

        ``checks_present`` False means nothing has registered on the commit
        (a null rollup); True means checks exist but none are required, which
        is only possible when the repository is governed. A PR is never
        merged on the strength of zero checks.

        Raises:
            ReleaseError: The grace window has expired.
        """
        now = time.time()
        if checks_present:
            self._appear_cap(now)
        if now <= self._grace_deadline:
            return
        # Ceiling division: a non-minute-multiple window (e.g. 90s) rounds up
        # to "2 minutes" instead of under-reporting how long the wait was.
        grace_minutes = -(-NO_CHECKS_GRACE // 60)
        if checks_present:
            self._ops.fail(
                f"CI checks are registered on PR #{self._pr_number}, but none "
                f"are required, and none became required within {grace_minutes} "
                f"minutes of every registered check finishing. {_CONFIG_CAUSES}"
            )
        self._ops.fail(
            f"No CI checks registered at all on PR #{self._pr_number} within "
            f"{grace_minutes} minutes. Likely causes: a `[skip ci]` marker "
            "on the head commit, or every workflow's `paths:` filter "
            "excluding the changed files. Fix the commit or workflow "
            "configuration, then resume."
        )

    def _appear_cap(self, now: float) -> float:
        """Return the appearance cap, starting it at ``now`` on first use."""
        if self._appear_deadline is None:
            self._appear_deadline = now + REQUIRED_CHECK_APPEAR
        return self._appear_deadline
