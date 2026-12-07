"""Poll required GitHub checks for a pull request."""

from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path
from typing import TYPE_CHECKING, Self, cast, final

from punt_kit.phases.shared.check_window import RequiredCheckWindow
from punt_kit.phases.shared.errors import RemoteLookupError
from punt_kit.phases.shared.repo_slug import RepoSlug
from punt_kit.phases.shared.skipped_gate import SkippedGate
from punt_kit.phases.shared.timeouts import CI_WATCH

if TYPE_CHECKING:
    import threading
    from collections.abc import Callable

    from punt_kit.phases.shared.branch_governance import BranchGovernance
    from punt_kit.phases.shared.github_repo import GithubRepo
    from punt_kit.phases.shared.ops import ReleaseOps

# A check has failed if it completed with a failure conclusion.
_FAILURE_CONCLUSIONS = frozenset(
    {
        "failure",
        "cancelled",
        "timed_out",
        "action_required",
        "startup_failure",
        "error",
    }
)

# A completed check that did not run; a failure only beside a broken check.
_SKIPPED = frozenset({"skipped"})

# Consecutive failures of one kind before the wait gives up.
_MAX_STRIKES = 5


@final
class RequiredChecksWaiter:
    """Poll required CI checks until all pass or any fail."""

    __slots__ = ("_ops", "_repo")

    _repo: GithubRepo
    _ops: ReleaseOps

    def __new__(cls, repo: GithubRepo, *, ops: ReleaseOps) -> Self:
        """Bind a GitHub repository and release operations for check polling."""
        self = super().__new__(cls)
        self._repo = repo
        self._ops = ops
        return self

    def wait(
        self,
        gh: str,
        cwd: str,
        pr_number: int,
        *,
        resolve_repo: Callable[[Path], str | None],
        interrupted: threading.Event,
    ) -> None:
        """Poll required CI checks until all pass or any fail.

        Uses a direct GraphQL query to get ``isRequired(pullRequestNumber:
        N)`` which the ``gh pr view --json statusCheckRollup`` path cannot
        populate (the ``isRequired`` field is always null without the PR
        number argument). Ignore non-required checks when a branch protection
        rule or ruleset governs the repository. A repo governed by neither has no
        ``isRequired`` checks at all, so this falls back to waiting for
        every check instead of failing after the no-checks grace window.

        Two runs of consecutive failures are kept, and five in a row in either
        ends the wait. Query failures (a non-zero exit, a timeout, unparseable
        JSON, GraphQL ``errors``) share one run. Structural failures (a
        response that parses but lacks the expected fields) have the other. A
        query failure never resets the structural run; only a response that
        parses into the expected shape does, and that includes a null
        ``statusCheckRollup``, the normal state of a PR whose checks have not
        attached yet.

        Args:
            resolve_repo: Resolve a checkout path to a GitHub slug, or ``None``.
            interrupted: Event set by the interrupt handler; workers do not
                receive SIGINT directly.

        Raises:
            ReleaseError: The origin cannot be resolved, required checks fail
                or are skipped beside a failed check, no check becomes
                required in time, more than 100 checks are attached, polling
                fails repeatedly, the wait is interrupted, or it ends without
                a verdict.
            OSError: A GitHub command could not start.
        """
        slug = self._slug_of(cwd, resolve_repo)
        self._ops.info(f"Waiting for CI checks on PR #{pr_number}...")
        # None until the first well-formed poll names the pull request's base
        # branch, whose protection and rulesets decide which checks gate it.
        governance: BranchGovernance | None = None
        governed_base: str | None = None
        deadline = time.time() + CI_WATCH
        window = RequiredCheckWindow(self._ops, pr_number)
        consecutive_errors = 0
        structure_errors = 0

        query = self._checks_query(slug, pr_number)

        while time.time() < deadline:
            if interrupted.is_set():
                self._ops.fail(
                    f"Interrupted while waiting for CI checks on PR #{pr_number} — "
                    "resume once checks are healthy."
                )
            try:
                result = self._ops.run(
                    [gh, "api", "graphql", "-f", f"query={query}"],
                    cwd=cwd,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                # A query that does not return is a query that failed. Route
                # the timeout through the same five-strikes path a non-zero
                # exit takes, so an isolated slow response costs one strike
                # instead of aborting a release whose polling window has
                # barely opened. Five consecutive failures still stop the
                # release — a GitHub that never answers is not something to
                # wait out.
                result = subprocess.CompletedProcess(
                    args=[],
                    returncode=1,
                    stdout="",
                    stderr="gh api graphql timed out",
                )
            if result.returncode != 0:
                consecutive_errors = self._strike(
                    consecutive_errors,
                    "GraphQL query failed",
                    (result.stderr or result.stdout).strip(),
                    f"GraphQL query failed {_MAX_STRIKES} consecutive times on PR "
                    f"#{pr_number} — check GitHub token and network connectivity",
                )
                time.sleep(15)
                continue

            try:
                raw = cast("dict[str, object]", json.loads(result.stdout))
            except json.JSONDecodeError as exc:
                consecutive_errors = self._strike(
                    consecutive_errors,
                    "Could not parse GraphQL response",
                    f"{exc} — output: {result.stdout[:100]!r}",
                    f"GraphQL query failed {_MAX_STRIKES} consecutive times on PR "
                    f"#{pr_number} — unparseable responses",
                )
                time.sleep(15)
                continue

            # Check for GraphQL-level errors
            if "errors" in raw:
                consecutive_errors = self._strike(
                    consecutive_errors,
                    "GraphQL returned errors",
                    str(raw["errors"]),
                    f"GraphQL query failed {_MAX_STRIKES} consecutive times on PR "
                    f"#{pr_number} — errors: {raw['errors']}",
                )
                time.sleep(15)
                continue

            # Reset only after we have a valid, error-free GraphQL response
            consecutive_errors = 0

            # Navigate the nested GraphQL response to extract check nodes
            try:
                data = cast("dict[str, object]", raw["data"])
                repository = cast("dict[str, object]", data["repository"])
                pull_request = cast("dict[str, object]", repository["pullRequest"])
                base = pull_request["baseRefName"]
                if not isinstance(base, str) or not base:
                    msg = f"baseRefName is not a non-empty string: {base!r}"
                    raise TypeError(msg)
                commits = cast("dict[str, object]", pull_request["commits"])
                nodes = cast("list[dict[str, object]]", commits["nodes"])
                commit = cast("dict[str, object]", nodes[0]["commit"])
                rollup = commit["statusCheckRollup"]
                # GitHub returns a null rollup until the first check run is
                # attached to the commit, which on a freshly-opened PR is
                # every poll for the first few seconds. That is the normal
                # state, not a malformed response: say what is happening and
                # keep waiting, so a warning stays a signal.
                if rollup is None:
                    # A well-formed response; a run of structural failures
                    # ends here.
                    structure_errors = 0
                    window.expire(checks_present=False)
                    self._ops.info(
                        "No checks registered on the commit yet — waiting..."
                    )
                    time.sleep(15)
                    continue
                check_nodes = self._context_nodes(
                    cast("dict[str, object]", rollup), pr_number
                )
            except (KeyError, IndexError, TypeError) as exc:
                structure_errors = self._strike(
                    structure_errors,
                    "Unexpected GraphQL response structure",
                    repr(exc),
                    f"Unexpected GraphQL response structure {_MAX_STRIKES} "
                    f"consecutive times on PR #{pr_number} — {exc!r}; "
                    f"response shape: {self._shape_of(raw)}",
                )
                time.sleep(15)
                continue
            structure_errors = 0
            if governance is None or base != governed_base:
                # A retargeted pull request answers to its new base's rules.
                # Timing state belonged to the old rules, so it starts fresh;
                # the outer CI_WATCH deadline is unaffected.
                if governed_base is not None:
                    window = RequiredCheckWindow(self._ops, pr_number)
                governance = self._governance(gh, slug, base)
                governed_base = base
            governed = governance.governed

            # Normalize CheckRun and StatusContext into a uniform format.
            # CheckRun has: name, isRequired, conclusion, status
            # StatusContext has: context (not name), isRequired, state (not status)
            checks = self._normalize(check_nodes)

            relevant = (
                [c for c in checks if c.get("isRequired")] if governed else checks
            )
            # "Required" only means something when the repo is governed —
            # otherwise every check is being waited on.
            prefix = "Required " if governed else ""

            if not relevant:
                RequiredChecksWaiter._await_required(window, checks)
                continue

            reruns = self._fail_on_failures(
                checks, relevant, pr_number, governed=governed
            )

            pending = self._pending_by_id(relevant) | self._pending_by_id(
                [c for c in checks if c.get("name") in reruns]
            )
            if pending:
                window.required_running(pending)
            else:
                # Every listed required check passed; branch protection or a
                # ruleset may require one that is not listed yet. A check of
                # the same name that GitHub does not mark required (one from
                # another app than the rule pins) does not satisfy the rule.
                missing = governance.missing_from(str(c.get("name")) for c in relevant)
                if not missing:
                    names = ", ".join(str(c.get("name", "?")) for c in relevant)
                    self._ops.ok(f"{prefix}CI checks passed: {names}")
                    return
                window.required_missing(missing)
            time.sleep(15)

        label = (
            "all" if governance is not None and not governance.governed else "required"
        )
        self._ops.fail(f"Timed out waiting for {label} CI checks on PR #{pr_number}")

    def _governance(self, gh: str, slug: RepoSlug, base: str) -> BranchGovernance:
        """Read the protection and rulesets of the pull request's base branch."""
        owner, repo_name = slug.owner, slug.name
        governance = self._repo.branch_protection(gh, owner, repo_name, base).merged(
            self._repo.ruleset(gh, owner, repo_name, base)
        )
        if not governance.governed:
            self._ops.warn(
                f"No branch protection or ruleset configured on {owner}/{repo_name}'s "
                f"{base} branch — waiting for ALL checks to pass instead of only "
                "required ones"
            )
        self._ops.info(
            f"Waiting for {'required' if governance.governed else 'all'} CI checks "
            f"targeting {base}..."
        )
        return governance

    @staticmethod
    def _await_required(
        window: RequiredCheckWindow, checks: list[dict[str, object]]
    ) -> None:
        """Wait out a poll with no relevant check, then sleep until the next.

        ``checks`` (before the isRequired filter) distinguishes two zero-check
        states: nothing has attached to the commit yet (checks empty), and
        checks have attached but none is required (checks non-empty, which is
        only possible when governed).

        Raises:
            ReleaseError: A budget of ``window`` has run out.
        """
        running = RequiredChecksWaiter._pending_names(checks)
        if running:
            window.others_running(", ".join(running))
            time.sleep(15)
            return
        window.expire(checks_present=bool(checks))
        time.sleep(5)

    def _slug_of(
        self, cwd: str, resolve_repo: Callable[[Path], str | None]
    ) -> RepoSlug:
        """Resolve the GitHub slug of the origin or fail with a diagnosis."""
        try:
            remote = resolve_repo(Path(cwd))
            if remote is None:
                self._ops.fail(
                    f"Cannot determine GitHub owner/repo in {cwd}: no github.com "
                    "origin remote"
                )
            return RepoSlug.parse(remote)
        except (ValueError, RemoteLookupError) as exc:
            self._ops.fail(f"Cannot determine GitHub owner/repo in {cwd}: {exc}")

    def _strike(self, strikes: int, label: str, detail: str, fatal: str) -> int:
        """Count a consecutive failure of one kind; fail with ``fatal`` at the limit."""
        strikes += 1
        self._ops.info(f"{label} ({strikes}/{_MAX_STRIKES}): {detail}")
        if strikes >= _MAX_STRIKES:
            self._ops.fail(fatal)
        return strikes

    @staticmethod
    def _shape_of(raw: object, depth: int = 4) -> str:
        """Summarize the JSON keys for a response shape diagnostic."""
        if depth <= 0:
            return type(raw).__name__
        if isinstance(raw, dict):
            fields = cast("dict[str, object]", raw)
            inner = ", ".join(
                f"{key}: {RequiredChecksWaiter._shape_of(value, depth - 1)}"
                for key, value in fields.items()
            )
            return "{" + inner + "}"
        if isinstance(raw, list):
            return f"list[{len(cast('list[object]', raw))}]"
        return type(raw).__name__

    @staticmethod
    def _checks_query(slug: RepoSlug, pr_number: int) -> str:
        """Build the GraphQL query for the last commit's check contexts."""
        owner, repo_name = slug.owner, slug.name
        return (
            "{"
            f'  repository(owner: "{owner}", name: "{repo_name}") {{'
            f"    pullRequest(number: {pr_number}) {{"
            "      baseRefName"
            "      commits(last: 1) {"
            "        nodes {"
            "          commit {"
            "            statusCheckRollup {"
            "              contexts(first: 100) {"
            "                pageInfo { hasNextPage }"
            "                nodes {"
            "                  ... on CheckRun {"
            "                    name"
            f"                    isRequired(pullRequestNumber: {pr_number})"
            "                    conclusion"
            "                    status"
            "                    databaseId"
            "                    checkSuite { app { databaseId } workflowRun {"
            " databaseId workflow { databaseId name } } }"
            "                  }"
            "                  ... on StatusContext {"
            "                    context"
            f"                    isRequired(pullRequestNumber: {pr_number})"
            "                    state"
            "                  }"
            "                }"
            "              }"
            "            }"
            "          }"
            "        }"
            "      }"
            "    }"
            "  }"
            "}"
        )

    def _fail_on_failures(
        self,
        checks: list[dict[str, object]],
        relevant: list[dict[str, object]],
        pr_number: int,
        *,
        governed: bool,
    ) -> list[str]:
        """Fail when a relevant check failed or a required gate was skipped by one.

        A required job declared ``needs: [tests]`` is skipped, not run, when
        the tests fail, and GitHub reports it COMPLETED with conclusion
        SKIPPED. A skipped required check therefore fails only when a check
        that can explain it is broken: for a CheckRun, one of its own
        workflow; for a status context, any (see ``SkippedGate``). Beside any
        other conclusion the gate was skipped by design and passes. An
        ungoverned wait never reaches that rule: every check is relevant, so
        a broken one has already failed the wait.

        Returns:
            The re-runs of cancelled checks that a skipped gate's verdict
            waits for; empty when no relevant check was skipped.
        """
        prefix = "Required " if governed else ""
        failed = self._names_with(relevant, _FAILURE_CONCLUSIONS)
        if failed:
            self._ops.fail(f"{prefix}CI checks failed on PR #{pr_number}: {failed}")
        gates = [c for c in relevant if self._names_with([c], _SKIPPED)]
        judged = SkippedGate(checks)
        if blamed := judged.blamed(gates):
            self._ops.fail(
                f"{prefix}CI checks were skipped on PR #{pr_number}: "
                f"{', '.join(blamed)}; other checks failed: "
                f"{', '.join(judged.broken_for(gates))}. A required job that "
                "needs a failed job is skipped, which is not a pass."
            )
        return judged.reruns_for(gates)

    @staticmethod
    def _names_with(
        checks: list[dict[str, object]], conclusions: frozenset[str]
    ) -> str:
        """Join the names of checks whose conclusion is in ``conclusions``."""
        return ", ".join(
            str(c.get("name", "?"))
            for c in checks
            if str(c.get("conclusion", "")).lower() in conclusions
        )

    def _context_nodes(
        self, rollup: dict[str, object], pr_number: int
    ) -> list[dict[str, object]]:
        """Return the rollup's check nodes, failing when a second page exists.

        The query reads the first 100 contexts. A required check on a later
        page would be invisible, so a commit with more contexts fails rather
        than being judged on part of its checks. A response without
        ``pageInfo`` carries no evidence of a second page. A ``pageInfo``
        that is present must be an object whose ``hasNextPage`` is a boolean.

        Raises:
            KeyError: The rollup lacks ``contexts`` or its ``nodes``.
            TypeError: ``contexts`` is not an object, or ``pageInfo`` is not
                an object with a boolean ``hasNextPage``.
            ReleaseError: The contexts have a next page.
        """
        contexts = cast("dict[str, object]", rollup["contexts"])
        nodes = cast("list[dict[str, object]]", contexts["nodes"])
        # ``contexts["nodes"]`` succeeded, so ``contexts`` is an object. A
        # malformed ``pageInfo`` raises TypeError, which the caller counts as
        # a structural strike.
        page = contexts.get("pageInfo", {"hasNextPage": False})
        has_next = (
            cast("dict[str, object]", page).get("hasNextPage")
            if isinstance(page, dict)
            else None
        )
        if not isinstance(has_next, bool):
            msg = f"pageInfo is not an object with a boolean hasNextPage: {page!r}"
            raise TypeError(msg)
        if has_next:
            self._ops.fail(
                f"More than 100 CI checks are attached to PR #{pr_number}; the "
                "required-checks waiter reads only the first 100 and cannot "
                "tell whether a required check is among the rest. Reduce the "
                "checks on the commit, then resume."
            )
        return nodes

    @staticmethod
    def _pending_by_id(checks: list[dict[str, object]]) -> dict[str, str]:
        """Map each check not yet COMPLETED, by identity, to its name.

        A check run is identified by its databaseId, so a new run of the same
        name is a new check; a status context has no id and is identified by
        its name.
        """
        pending: dict[str, str] = {}
        for c in checks:
            if str(c.get("status", "")).upper() == "COMPLETED":
                continue
            name = str(c.get("name", "?"))
            run = c.get("runId")
            known = isinstance(run, int) and not isinstance(run, bool)
            ident = f"run:{run}" if known else f"name:{name}"
            pending[ident] = name
        return pending

    @staticmethod
    def _pending_names(checks: list[dict[str, object]]) -> list[str]:
        """List the names of checks not yet COMPLETED; empty when all are done."""
        return [
            str(c.get("name", "?"))
            for c in checks
            if str(c.get("status", "")).upper() != "COMPLETED"
        ]

    @staticmethod
    def _producer_of(node: dict[str, object]) -> str:
        """Identify what produced a CheckRun: its workflow file, else its app.

        A run of an Actions workflow is keyed by the workflow file's id. A
        GitHub App's run (CodeQL, for one) has no workflow and is keyed by
        the app's id, so two apps' same-name checks are not one job. A run
        with neither gets "".
        """
        workflow = RequiredChecksWaiter._suite_id(
            node, "workflowRun", "workflow", "databaseId"
        )
        if workflow:
            return workflow
        app = RequiredChecksWaiter._suite_id(node, "app", "databaseId")
        return f"app:{app}" if app else ""

    @staticmethod
    def _suite_id(node: dict[str, object], *path: str) -> str:
        """Read the integer id at ``path`` under a CheckRun's checkSuite, or "".

        ``workflowRun.workflow.databaseId`` identifies the workflow file (two
        files may share a ``name:``); ``workflowRun.databaseId`` identifies
        one execution of it. A CheckRun of a GitHub App (CodeQL, for one) has
        no workflowRun and gets "" for both.
        """
        value: object = node.get("checkSuite")
        for key in path:
            value = (
                cast("dict[str, object]", value).get(key)
                if isinstance(value, dict)
                else None
            )
        return str(value) if isinstance(value, int) else ""

    @staticmethod
    def _normalize(check_nodes: list[dict[str, object]]) -> list[dict[str, object]]:
        """Fold CheckRun and StatusContext nodes into one uniform check shape."""
        checks: list[dict[str, object]] = []
        for node in check_nodes:
            if "name" in node:
                # CheckRun — conclusion is the terminal result, status is
                # the lifecycle state (QUEUED, IN_PROGRESS, COMPLETED)
                checks.append(
                    {
                        "name": node["name"],
                        "isRequired": node.get("isRequired"),
                        "conclusion": node.get("conclusion"),
                        "status": node.get("status"),
                        "runId": node.get("databaseId"),
                        "workflow": RequiredChecksWaiter._producer_of(node),
                        "execution": RequiredChecksWaiter._suite_id(
                            node, "workflowRun", "databaseId"
                        ),
                    }
                )
            elif "context" in node:
                # StatusContext — state is SUCCESS/FAILURE/PENDING/ERROR/EXPECTED
                # PENDING and EXPECTED mean the check hasn't completed
                state = str(node.get("state", "")).upper()
                checks.append(
                    {
                        "name": node["context"],
                        "isRequired": node.get("isRequired"),
                        "conclusion": state.lower() if state else None,
                        "status": (
                            "PENDING"
                            if state in ("PENDING", "EXPECTED")
                            else "COMPLETED"
                        ),
                    }
                )
        return checks
