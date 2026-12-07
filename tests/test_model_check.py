"""Exercise the formal-model runner and its separation from make check."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from tools.model_check import ProbRun, models, runs

_ROOT = Path(__file__).resolve().parents[1]

_HEADER = """\
% A model.
%
% model-check: timeout=60 expect=pass -model_check -card COMMIT 2
% model-check: timeout=30 expect=goal -model_check -nodead -goal "#h.(h:hs)"
\\documentclass{article}
"""


def test_runs_parse_each_header_line(tmp_path: Path) -> None:
    """Each `% model-check:` line is one probcli run with its own budget."""
    model = tmp_path / "m.tex"
    model.write_text(_HEADER, encoding="utf-8")

    assert runs(model) == [
        ProbRun(60, "pass", ("-model_check", "-card", "COMMIT", "2")),
        ProbRun(30, "goal", ("-model_check", "-nodead", "-goal", "#h.(h:hs)")),
    ]


def test_runs_reject_an_unknown_expectation(tmp_path: Path) -> None:
    """A typo in the expectation fails loudly instead of passing silently."""
    model = tmp_path / "m.tex"
    model.write_text("% model-check: timeout=5 expect=clean -model_check\n")

    with pytest.raises(ValueError, match="expect"):
        runs(model)


def test_pass_needs_every_state_visited_without_a_counterexample() -> None:
    """A pass run accepts only ProB's complete, clean verdict."""
    run = ProbRun(1, "pass", ())
    clean = "No counter example found. ALL states visited.\n"

    assert run.accepts(0, clean)
    assert not run.accepts(1, clean)
    assert not run.accepts(0, "*** COUNTER EXAMPLE FOUND ***\n")
    assert not run.accepts(0, "No counter example found. Not all states visited.\n")


def test_goal_run_needs_the_goal_found() -> None:
    """A fidelity control passes only when ProB reaches its violation."""
    run = ProbRun(1, "goal", ())

    assert run.accepts(0, "Found GOAL in state id 3\ngoal_found\n")
    assert not run.accepts(0, "No counter example found. ALL states visited.\n")


def test_every_standards_model_declares_its_probcli_runs() -> None:
    """A model added without runs would be type-checked and never explored."""
    found = models(_ROOT)

    assert found
    for model in found:
        assert runs(model), f"{model.name} has no `% model-check:` line"


@pytest.mark.skipif(shutil.which("make") is None, reason="make is not installed")
def test_make_check_never_runs_the_model_checker() -> None:
    """ProB runs only under make model-check, never inside make check."""
    dry = subprocess.run(
        ["make", "-n", "check"],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout

    for tool in ("probcli", "fuzz ", "model_check"):
        assert tool not in dry
