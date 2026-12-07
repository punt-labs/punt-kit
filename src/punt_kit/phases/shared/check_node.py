"""Fold one GraphQL check-rollup node into the waiter's uniform check shape."""

from __future__ import annotations

from typing import Self, cast, final


@final
class CheckNode:
    """One CheckRun or StatusContext node of a commit's status-check rollup.

    A folded check carries ``name``, ``isRequired``, ``conclusion`` and
    ``status``. A CheckRun also carries ``runId`` (its databaseId),
    ``workflow`` (its producer: the workflow file's id, else ``app:<id>``
    for a GitHub App's run, else "") and ``execution`` (the id of the
    workflow run it belongs to, else "").
    """

    __slots__ = ("_node",)

    # The raw GraphQL node, as decoded from JSON.
    _node: dict[str, object]

    def __new__(cls, node: dict[str, object]) -> Self:
        """Wrap one rollup node."""
        self = super().__new__(cls)
        self._node = node
        return self

    @classmethod
    def fold(cls, nodes: list[dict[str, object]]) -> list[dict[str, object]]:
        """Fold every CheckRun and StatusContext node; skip any other node."""
        return [check for node in nodes for check in cls(node)._checks()]

    def _checks(self) -> list[dict[str, object]]:
        """Return this node as one check, or none when it is neither kind."""
        node = self._node
        if "name" in node:
            # CheckRun: conclusion is the terminal result, status is the
            # lifecycle state (QUEUED, IN_PROGRESS, COMPLETED).
            return [
                {
                    "name": node["name"],
                    "isRequired": node.get("isRequired"),
                    "conclusion": node.get("conclusion"),
                    "status": node.get("status"),
                    "runId": node.get("databaseId"),
                    "workflow": self._producer(),
                    "execution": self._suite_id("workflowRun", "databaseId"),
                }
            ]
        if "context" in node:
            # StatusContext: state is SUCCESS, FAILURE, PENDING, ERROR or
            # EXPECTED; PENDING and EXPECTED have not completed.
            state = str(node.get("state", "")).upper()
            return [
                {
                    "name": node["context"],
                    "isRequired": node.get("isRequired"),
                    "conclusion": state.lower() if state else None,
                    "status": (
                        "PENDING" if state in ("PENDING", "EXPECTED") else "COMPLETED"
                    ),
                }
            ]
        return []

    def _producer(self) -> str:
        """Identify what produced a CheckRun: its workflow file, else its app.

        A run of an Actions workflow is keyed by the workflow file's id (two
        files may share a ``name:``). A GitHub App's run (CodeQL, for one) has
        no workflow and is keyed by the app's id, so two apps' same-name
        checks are not one job. A run with neither gets "".
        """
        if workflow := self._suite_id("workflowRun", "workflow", "databaseId"):
            return workflow
        app = self._suite_id("app", "databaseId")
        return f"app:{app}" if app else ""

    def _suite_id(self, *path: str) -> str:
        """Read the integer id at ``path`` under the node's checkSuite, or ""."""
        value: object = self._node.get("checkSuite")
        for key in path:
            value = (
                cast("dict[str, object]", value).get(key)
                if isinstance(value, dict)
                else None
            )
        return str(value) if isinstance(value, int) else ""
