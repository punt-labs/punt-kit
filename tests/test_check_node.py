"""Tests for folding rollup nodes into the required-checks waiter's checks."""

from __future__ import annotations

from punt_kit.phases.shared.check_node import CheckNode


def test_fold_keys_an_actions_run_by_workflow_file_and_execution() -> None:
    node: dict[str, object] = {
        "name": "test",
        "isRequired": True,
        "conclusion": "SUCCESS",
        "status": "COMPLETED",
        "databaseId": 11,
        "checkSuite": {
            "app": {"databaseId": 15368},
            "workflowRun": {"databaseId": 7001, "workflow": {"databaseId": 42}},
        },
    }
    assert CheckNode.fold([node]) == [
        {
            "name": "test",
            "isRequired": True,
            "conclusion": "SUCCESS",
            "status": "COMPLETED",
            "runId": 11,
            "workflow": "42",
            "execution": "7001",
        }
    ]


def test_fold_keys_an_app_run_without_a_workflow_by_its_app() -> None:
    node: dict[str, object] = {
        "name": "CodeQL",
        "status": "COMPLETED",
        "databaseId": 12,
        "checkSuite": {"app": {"databaseId": 57789}, "workflowRun": None},
    }
    (check,) = CheckNode.fold([node])
    assert (check["workflow"], check["execution"]) == ("app:57789", "")


def test_fold_gives_a_run_with_no_suite_an_empty_producer() -> None:
    (check,) = CheckNode.fold([{"name": "bare", "status": "QUEUED"}])
    assert (check["workflow"], check["execution"]) == ("", "")


def test_fold_ignores_a_non_integer_id() -> None:
    node: dict[str, object] = {
        "name": "odd",
        "checkSuite": {"workflowRun": {"databaseId": "7001", "workflow": {}}},
    }
    (check,) = CheckNode.fold([node])
    assert (check["workflow"], check["execution"]) == ("", "")


def test_fold_maps_a_status_context_state_to_status_and_conclusion() -> None:
    nodes: list[dict[str, object]] = [
        {"context": "ci/a", "isRequired": True, "state": "PENDING"},
        {"context": "ci/b", "isRequired": False, "state": "EXPECTED"},
        {"context": "ci/c", "isRequired": True, "state": "FAILURE"},
    ]
    assert CheckNode.fold(nodes) == [
        {
            "name": "ci/a",
            "isRequired": True,
            "conclusion": "pending",
            "status": "PENDING",
        },
        {
            "name": "ci/b",
            "isRequired": False,
            "conclusion": "expected",
            "status": "PENDING",
        },
        {
            "name": "ci/c",
            "isRequired": True,
            "conclusion": "failure",
            "status": "COMPLETED",
        },
    ]


def test_fold_skips_a_node_of_neither_kind() -> None:
    assert CheckNode.fold([{}, {"other": 1}]) == []
