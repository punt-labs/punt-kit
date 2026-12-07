"""Bound how long the required-checks waiter has nothing required to wait on."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, NoReturn, Self, final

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
# When checks are registered but none is required, the window is suspended
# while other checks run and starts again at the first poll that sees none
# running: a required job that depends on other jobs (a `check` job gated on
# the test matrix) has no check run until those jobs finish.
# REQUIRED_CHECK_APPEAR bounds how long that can go on.
NO_CHECKS_GRACE = 300

_CONFIG_CAUSES = (
    "Likely causes: branch protection/ruleset names a required check that has "
    "not run on this PR, or the wrong workflow is configured as required. Fix "
    "the required-checks configuration, then resume."
)

# Ceiling division: a non-minute-multiple limit (e.g. 90s) rounds up to
# "2 minutes" instead of under-reporting how long the wait was.
_GRACE_MINUTES = -(-NO_CHECKS_GRACE // 60)
_APPEAR_MINUTES = -(-REQUIRED_CHECK_APPEAR // 60)


@final
class RequiredCheckWindow:
    """Fail a PR that never presents a required check to wait on.

    Two budgets apply. The grace window (``NO_CHECKS_GRACE``) runs while
    nothing relevant is registered and nothing is running; it starts at the
    first poll in that state. The appearance cap (``REQUIRED_CHECK_APPEAR``)
    counts from the first poll that saw checks with none required, and only
    a listed required check restarts it, so a non-required check that never
    finishes cannot hold the release indefinitely. A required check that
    branch protection or a ruleset names, but that is not listed on the pull
    request, has a limit of the same length, counted from the first poll that
    found it missing with no listed required check running. A listed required
    check that stays pending has a limit of the same length too, counted from
    the first poll that saw it pending; one that completes and is re-run
    starts it again.
    """

    __slots__ = (
        "_appear_deadline",
        "_grace_start",
        "_missing_deadline",
        "_ops",
        "_pending_since",
        "_pr_number",
    )

    _ops: ReleaseOps
    _pr_number: int
    # None while something holds the window open (a running check, a listed
    # required check); the grace window counts from the poll that sets it.
    _grace_start: float | None
    # None until a poll first sees checks registered with none required, and
    # again after a poll lists a required check.
    _appear_deadline: float | None
    # None until a poll finds a required check that branch protection or a
    # ruleset names missing from the pull request, and again while a listed
    # required check runs.
    _missing_deadline: float | None
    # When each listed required check still pending was first seen pending in
    # the current unbroken run of polls; empty when none is pending.
    _pending_since: dict[str, float]

    def __new__(cls, ops: ReleaseOps, pr_number: int) -> Self:
        """Open the grace window for ``pr_number`` at the current time."""
        self = super().__new__(cls)
        self._ops = ops
        self._pr_number = pr_number
        self._grace_start = time.time()
        self._appear_deadline = None
        self._missing_deadline = None
        self._pending_since = {}
        return self

    def required_running(self, pending: dict[str, str]) -> None:
        """Keep waiting while the listed required checks in ``pending`` run.

        ``pending`` maps each pending check's identity (its check run id, or
        its name for a status context, which has none) to its name. The grace
        window, the appearance cap and the missing-check limit start over.
        Each identity has its own limit, counted from the first poll of an
        unbroken run of polls that saw it pending, so a check that completes
        and is re-run, or is replaced by a new run of the same name, starts
        its limit again.

        Raises:
            ReleaseError: A check in ``pending`` stayed pending for
                ``REQUIRED_CHECK_APPEAR``.
        """
        self._appear_deadline = None
        self._grace_start = None
        self._missing_deadline = None
        now = time.time()
        self._pending_since = {
            ident: self._pending_since.get(ident, now) for ident in pending
        }
        if now - min(self._pending_since.values(), default=now) >= (
            REQUIRED_CHECK_APPEAR
        ):
            stuck = self._stuck_names(self._pending_since, pending, now)
            self._ops.fail(
                f"Required checks on PR #{self._pr_number} stayed pending and "
                f"did not finish within {_APPEAR_MINUTES} minutes of the first "
                f"poll that saw them pending: {stuck}. A check "
                "that never finishes (a dead runner, an environment awaiting "
                "approval, a status stuck pending) cannot gate the release. "
                "Re-run or fix the checks, then resume."
            )
        self._ops.info(f"Waiting for: {', '.join(dict.fromkeys(pending.values()))}")

    @staticmethod
    def _stuck_names(
        pending_since: dict[str, float], names: dict[str, str], now: float
    ) -> str:
        """Join, sorted and once each, the checks pending for the whole limit."""
        return ", ".join(
            sorted(
                {
                    names[ident]
                    for ident, since in pending_since.items()
                    if now - since >= REQUIRED_CHECK_APPEAR
                }
            )
        )

    def others_running(self, running: str) -> None:
        """Keep waiting while the checks named in ``running`` are unfinished.

        The checks are slow or stuck, not misconfigured, so the failure names
        them and says how to resume rather than blaming the configuration.

        Raises:
            ReleaseError: No check became required within
                ``REQUIRED_CHECK_APPEAR`` of the first poll that saw checks
                with none required.
        """
        self._fail_past_cap(
            time.time(),
            f"CI checks are registered on PR #{self._pr_number}, but no check "
            f"became required within {_APPEAR_MINUTES} minutes; these are "
            f"still running after {_APPEAR_MINUTES} minutes: {running}. A "
            "required job that needs them has no check run until they finish. "
            "If they are slow but healthy (a long test matrix), let them "
            "finish, then resume; if one is stuck (a dead runner, an "
            "environment awaiting approval, a status stuck pending), re-run "
            "or cancel it, then resume.",
        )
        self._grace_start = None
        self._pending_since = {}
        self._ops.info(f"No required check yet; waiting for: {running}")

    def required_missing(self, missing: str) -> None:
        """Keep waiting for configured required checks not yet listed.

        Every listed required check has passed, so the grace window and the
        appearance cap start over; this limit runs instead.

        Raises:
            ReleaseError: The checks named in ``missing`` stayed unlisted for
                ``REQUIRED_CHECK_APPEAR`` from the first poll that missed them
                with no required check running.
        """
        self._appear_deadline = None
        self._grace_start = None
        self._pending_since = {}
        now = time.time()
        if self._missing_deadline is None:
            self._missing_deadline = now + REQUIRED_CHECK_APPEAR
        if now >= self._missing_deadline:
            self._ops.fail(
                f"Branch protection or a ruleset requires {missing}, but no "
                f"such check appeared on PR #{self._pr_number} within "
                f"{_APPEAR_MINUTES} minutes; every listed required check "
                f"passed, and GitHub refuses the merge without it. "
                f"{_CONFIG_CAUSES}"
            )
        self._ops.info(f"Waiting for required checks to appear: {missing}")

    def expire(self, *, checks_present: bool) -> None:
        """Fail once a budget has run out with nothing to wait on.

        ``checks_present`` False means nothing has registered on the commit
        (a null rollup); True means checks exist but none are required, which
        is only possible when the repository is governed. A PR is never
        merged on the strength of zero checks.

        Raises:
            ReleaseError: The grace window or the appearance cap has expired.
        """
        now = time.time()
        self._pending_since = {}
        if checks_present:
            self._fail_past_cap(
                now,
                f"CI checks are registered on PR #{self._pr_number}, but none "
                f"are required, and none became required within "
                f"{_APPEAR_MINUTES} minutes of the first poll that saw checks "
                f"with none required. {_CONFIG_CAUSES}",
            )
        if self._grace_start is None:
            self._grace_start = now
        if now - self._grace_start > NO_CHECKS_GRACE:
            self._fail_grace(checks_present=checks_present)

    def _fail_past_cap(self, now: float, message: str) -> None:
        """Start the appearance cap if unset; fail with ``message`` once past it."""
        if self._appear_deadline is None:
            self._appear_deadline = now + REQUIRED_CHECK_APPEAR
        if now >= self._appear_deadline:
            self._ops.fail(message)

    def _fail_grace(self, *, checks_present: bool) -> NoReturn:
        """Fail for an expired grace window, naming the state it expired in."""
        if checks_present:
            self._ops.fail(
                f"CI checks are registered on PR #{self._pr_number}, but none "
                f"are required, and none became required within {_GRACE_MINUTES} "
                f"minutes of every registered check finishing. {_CONFIG_CAUSES}"
            )
        self._ops.fail(
            f"No CI checks registered at all on PR #{self._pr_number} within "
            f"{_GRACE_MINUTES} minutes. Likely causes: a `[skip ci]` marker "
            "on the head commit, or every workflow's `paths:` filter "
            "excluding the changed files. Fix the commit or workflow "
            "configuration, then resume."
        )
