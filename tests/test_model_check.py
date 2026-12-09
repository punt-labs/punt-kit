"""Exercise the formal-model runner and its separation from make check."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tools.model_check import ProbRun, main, models, runs

_ROOT = Path(__file__).resolve().parents[1]

_HEADER = """\
% A model.
%
% model-check: timeout=60 expect=pass -model_check -card COMMIT 2
% model-check: timeout=30 expect=goal -model_check -nodead -goal "#h.(h:hs)"
\\documentclass{article}
"""

_CLEAN = "No counter example found. ALL states visited.\n"

# probcli 1.x output for a goal that names an unknown identifier: the clean
# line is printed, the goal is never checked, and the exit status is 0.
_BROKEN_GOAL = (
    "% Model checking finished, all open states visited\n"
    "\x1b[32mNo counter example found. ALL states visited.\x1b[0m\n\n"
    "! An error occurred (source: type_expression_error) !\n"
    "! Unknown identifier `y`, did you mean `x`?\n"
    "! An error occurred (source: scope) !\n"
    "! Setting GOAL predicate failed: y=2\n"
    "! *** error occurred ***\n"
    "! type_expression_error\n"
    "! *** error occurred ***\n"
    "! scope\n"
    "! Total Errors: 2, Warnings:0\n"
)

_GOAL_FOUND = (
    "Found GOAL in state id 955\n"
    "*** COUNTER EXAMPLE FOUND ***\n\ngoal_found\n"
    "! *** error occurred ***\n"
    "! goal_found\n"
    "! *** warning occurred ***\n"
    "! bmachine_construction\n"
    "! Total Errors: 1, Warnings:1\n"
)

_INVARIANT_BROKEN = (
    "*** COUNTER EXAMPLE FOUND ***\n\ninvariant_violation\n"
    'Found "invariant_violation" error in state id 81\n'
    "! *** error occurred ***\n"
    "! invariant_violation\n"
    "! Total Errors: 1, Warnings:0\n"
)

_MODEL_CHECK_LINE = re.compile(r"^%\s*model-check:", re.MULTILINE)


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


@pytest.mark.parametrize("budget", ["abc", "0", "-5"])
def test_runs_reject_a_timeout_that_is_not_a_positive_integer(
    tmp_path: Path, budget: str
) -> None:
    """A bad budget names its file and line instead of a bare int() error."""
    model = tmp_path / "m.tex"
    model.write_text(f"% model-check: timeout={budget} expect=pass -model_check\n")

    with pytest.raises(ValueError, match=r"m\.tex:1: timeout"):
        runs(model)


def test_pass_needs_every_state_visited_without_a_counterexample() -> None:
    """A pass run accepts only ProB's complete, clean verdict."""
    run = ProbRun(1, "pass", ())

    assert run.accepts(0, _CLEAN)
    assert not run.accepts(1, _CLEAN)
    assert not run.accepts(0, "*** COUNTER EXAMPLE FOUND ***\n")
    assert not run.accepts(0, "No counter example found. Not all states visited.\n")


def test_pass_rejects_a_goal_probcli_could_not_set() -> None:
    """An ill-typed goal prints the clean line and exits 0; it is not a pass."""
    assert not ProbRun(1, "pass", ()).accepts(0, _BROKEN_GOAL)


def test_pass_rejects_a_timeout() -> None:
    """A run cut off by its budget never passes, whatever it printed."""
    assert not ProbRun(1, "pass", ()).accepts(124, _CLEAN)


def test_goal_run_needs_exactly_the_goal_found() -> None:
    """A fidelity control passes only when ProB reaches its violation."""
    run = ProbRun(1, "goal", ())

    assert run.accepts(0, _GOAL_FOUND)
    assert not run.accepts(0, _CLEAN)
    assert not run.accepts(0, _BROKEN_GOAL)
    assert not run.accepts(0, "goal_found\n")
    assert not run.accepts(124, _GOAL_FOUND)


def test_invariant_run_needs_exactly_an_invariant_violation() -> None:
    """An invariant control passes only on ProB's invariant counterexample."""
    run = ProbRun(1, "invariant", ())

    assert run.accepts(0, _INVARIANT_BROKEN)
    assert not run.accepts(0, _GOAL_FOUND)
    assert not run.accepts(0, _CLEAN)
    assert not run.accepts(124, _INVARIANT_BROKEN)


def _stand_in(directory: Path, name: str, output: str) -> Path:
    """Write an executable that prints `output` and exits 0."""
    text = directory / f"{name}.out"
    text.write_text(output, encoding="utf-8")
    path = directory / name
    path.write_text(f'#!/bin/sh\nexec cat "{text}"\n', encoding="utf-8")
    path.chmod(0o755)
    return path


def test_stand_ins_run_from_a_directory_with_spaces(tmp_path: Path) -> None:
    """The stand-in names no interpreter, so a spaced path cannot split it."""
    spaced = tmp_path / "a dir with spaces"
    spaced.mkdir()
    stand_in = _stand_in(spaced, "probcli", _CLEAN)

    done = subprocess.run([stand_in], capture_output=True, text=True, check=True)

    assert done.stdout == _CLEAN


def _repo(tmp_path: Path, *headers: str) -> Path:
    standards = tmp_path / "repo" / "standards"
    standards.mkdir(parents=True)
    for number, header in enumerate(headers):
        (standards / f"m{number}.tex").write_text(header, encoding="utf-8")
    return standards.parent


def test_main_fails_a_model_whose_goal_probcli_could_not_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The runner turns probcli's exit-0 type error into a failed check."""
    root = _repo(tmp_path, "% model-check: timeout=30 expect=pass -goal y=2\n")
    fuzz = _stand_in(tmp_path, "fuzz", "")
    probcli = _stand_in(tmp_path, "probcli", _BROKEN_GOAL)
    argv = ["model_check", str(root), "--fuzz", str(fuzz), "--probcli", str(probcli)]
    monkeypatch.setattr(sys, "argv", argv)

    assert main() == 1


def test_main_fails_a_model_that_declares_no_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A model whose declaration was lost is never explored; that fails."""
    root = _repo(tmp_path, "% model-chek: timeout=30 expect=pass -model_check\n")
    fuzz = _stand_in(tmp_path, "fuzz", "")
    probcli = _stand_in(tmp_path, "probcli", _CLEAN)
    argv = ["model_check", str(root), "--fuzz", str(fuzz), "--probcli", str(probcli)]
    monkeypatch.setattr(sys, "argv", argv)

    assert main() == 1


def test_main_passes_when_every_run_meets_its_expectation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A clean probcli verdict on every declared run exits 0."""
    root = _repo(tmp_path, "% model-check: timeout=30 expect=pass -model_check\n")
    fuzz = _stand_in(tmp_path, "fuzz", "")
    probcli = _stand_in(tmp_path, "probcli", _CLEAN)
    argv = ["model_check", str(root), "--fuzz", str(fuzz), "--probcli", str(probcli)]
    monkeypatch.setattr(sys, "argv", argv)

    assert main() == 0


def test_main_fails_when_there_is_no_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A wrong root finds no model; that is a failure, not an empty pass."""
    root = _repo(tmp_path)
    fuzz = _stand_in(tmp_path, "fuzz", "")
    probcli = _stand_in(tmp_path, "probcli", _CLEAN)
    argv = ["model_check", str(root), "--fuzz", str(fuzz), "--probcli", str(probcli)]
    monkeypatch.setattr(sys, "argv", argv)

    assert main() == 1
    assert "no model" in capsys.readouterr().err


def test_main_names_a_missing_binary_before_running_anything(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A missing fuzz or probcli exits 2 naming it, with no traceback."""
    root = _repo(tmp_path, "% model-check: timeout=30 expect=pass -model_check\n")
    probcli = _stand_in(tmp_path, "probcli", _CLEAN)
    missing = tmp_path / "no-such-fuzz"
    argv = ["model_check", str(root), "--fuzz", str(missing), "--probcli", str(probcli)]
    monkeypatch.setattr(sys, "argv", argv)

    assert main() == 2
    assert str(missing) in capsys.readouterr().err


def _goals(model: Path, expect: str) -> set[str]:
    found: set[str] = set()
    for run in runs(model):
        if run.expect == expect and "-goal" in run.args:
            found.add(run.args[run.args.index("-goal") + 1])
    return found


def _main_model(control: Path) -> Path:
    return control.with_name(control.name.split("_", 1)[0] + ".tex")


def _controls() -> list[Path]:
    return [m for m in models(_ROOT) if m.stem.endswith("_buggy")]


def test_every_standards_model_declares_its_probcli_runs() -> None:
    """A model added without runs would be type-checked and never explored."""
    found = models(_ROOT)

    assert found
    for model in found:
        assert _MODEL_CHECK_LINE.search(model.read_text(encoding="utf-8")), model.name
        assert runs(model), f"{model.name} has no `% model-check:` line"


def test_main_models_pass_and_fidelity_controls_expect_a_counterexample() -> None:
    """A control switched to expect=pass would prove nothing and still be green."""
    for model in models(_ROOT):
        expectations = {run.expect for run in runs(model)}
        if model.stem.endswith("_buggy"):
            assert expectations <= {"goal", "invariant"}, model.name
        else:
            assert expectations == {"pass"}, model.name


def test_every_control_goal_is_a_goal_its_main_model_checks() -> None:
    """A control for a goal the main model no longer checks guards nothing."""
    assert _controls()
    for control in _controls():
        main_model = _main_model(control)
        assert main_model.exists(), control.name
        assert _goals(control, "goal") <= _goals(main_model, "pass"), control.name
        if any(run.expect == "invariant" for run in runs(control)):
            plain = [r for r in runs(main_model) if "-goal" not in r.args]
            assert plain, f"{main_model.name} checks no invariant"


def test_every_main_model_goal_and_invariant_has_a_fidelity_control() -> None:
    """A goal no control reaches could be unreachable by construction."""
    controls = _controls()
    for model in models(_ROOT):
        if model.stem.endswith("_buggy"):
            continue
        mine = [c for c in controls if _main_model(c) == model]
        reached: set[str] = {goal for c in mine for goal in _goals(c, "goal")}
        assert _goals(model, "pass") <= reached, model.name
        if "\\begin{schema}{Invariant}" in model.read_text(encoding="utf-8"):
            assert any(r.expect == "invariant" for c in mine for r in runs(c)), (
                f"{model.name} has no invariant control"
            )


def test_every_z_model_lives_where_the_runner_looks() -> None:
    """A model outside standards/ would never be checked by make model-check."""
    tracked = subprocess.run(
        ["git", "ls-files", "*.tex"],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    checked = {m.relative_to(_ROOT).as_posix() for m in models(_ROOT)}

    assert set(tracked) - checked == {"prfaq.tex"}


@pytest.mark.skipif(shutil.which("make") is None, reason="make is not installed")
def test_make_check_recipes_never_run_the_model_checker() -> None:
    """No recipe line make check expands to names probcli, fuzz or the runner."""
    dry = subprocess.run(
        ["make", "-n", "check"],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout

    assert not re.search(r"\b(probcli|fuzz|model_check)\b", dry), dry


_MODEL_CHECKER = re.compile(r"\b(probcli|fuzz|model_check|model-check)\b")


def test_a_workflow_step_that_model_checks_is_caught() -> None:
    """The CI scan below names a step that runs make model-check or probcli."""
    assert _MODEL_CHECKER.search("      - run: make model-check\n")
    assert _MODEL_CHECKER.search("      - run: probcli spec.tex -model_check\n")
    assert not _MODEL_CHECKER.search("      - run: make lint type\n")


def test_no_ci_workflow_runs_the_model_checker() -> None:
    """Model checking runs for hours, so no CI workflow may run it."""
    workflows = sorted((_ROOT / ".github" / "workflows").glob("*.y*ml"))
    assert workflows
    for path in workflows:
        found = _MODEL_CHECKER.search(path.read_text(encoding="utf-8"))
        assert found is None, f"{path.name} names {found.group(0) if found else ''}"


def test_only_the_runner_names_probcli_or_fuzz() -> None:
    """The scripts and package make check runs never invoke the checkers."""
    tool = re.compile(r"""["'](probcli|fuzz)["']""")
    allowed = {_ROOT / "tools" / "model_check.py"}
    for directory in ("src", "tools", "scripts"):
        for path in sorted((_ROOT / directory).rglob("*.py")):
            if path in allowed:
                continue
            assert not tool.search(path.read_text(encoding="utf-8")), path


def test_the_suite_cannot_reach_a_real_probcli_or_fuzz() -> None:
    """The session guard puts failing stand-ins first on PATH for every test."""
    for name in ("probcli", "fuzz"):
        found = shutil.which(name)
        assert found is not None
        done = subprocess.run([found], capture_output=True, text=True, check=False)
        assert done.returncode == 97, name
        assert "make model-check" in done.stderr
