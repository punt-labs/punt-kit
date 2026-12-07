"""Type-check and model-check every Z model under standards/.

Each ``standards/*.tex`` model is type-checked with ``fuzz -t``, then explored
by every probcli run its header declares, one per line::

    % model-check: timeout=SECONDS expect=pass|goal PROBCLI-ARGS...

``expect=pass`` needs ProB to visit every state with no counterexample;
``expect=goal`` (a fidelity control, ``*_buggy.tex``) needs ProB to reach the
violation goal the run names. The ``.fuzz`` file probcli writes beside a model
is removed after its runs. Any failure or timeout fails the whole check.
"""

from __future__ import annotations

import argparse
import re
import shlex
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

import typer

from punt_kit.logging_config import EntryPointLogging

_DECLARATION = re.compile(r"^%\s*model-check:\s*(.*)$")
_EXPECTATIONS = ("pass", "goal")
_CLEAN = "No counter example found. ALL states visited."
_GOAL = "goal_found"


@dataclass(frozen=True)
class ProbRun:
    """One probcli run a model's header declares."""

    timeout: int
    expect: str
    args: tuple[str, ...]

    def accepts(self, returncode: int, output: str) -> bool:
        """Return whether probcli's exit status and output meet the expectation."""
        if self.expect == "goal":
            return _GOAL in output
        return returncode == 0 and _CLEAN in output


def _parse(rest: str, where: str) -> ProbRun:
    """Parse the text after ``model-check:`` into a run."""
    words = shlex.split(rest)
    if len(words) < 3 or not words[0].startswith("timeout="):
        raise ValueError(f"{where}: want 'timeout=N expect=X ARGS...', got {rest!r}")
    if not words[1].startswith("expect="):
        raise ValueError(f"{where}: missing expect=, got {rest!r}")
    expect = words[1].removeprefix("expect=")
    if expect not in _EXPECTATIONS:
        raise ValueError(f"{where}: expect must be pass or goal, got {expect!r}")
    return ProbRun(int(words[0].removeprefix("timeout=")), expect, tuple(words[2:]))


def runs(model: Path) -> list[ProbRun]:
    """Return the probcli runs declared in a model's header comments."""
    declared: list[ProbRun] = []
    text = model.read_text(encoding="utf-8")
    for number, line in enumerate(text.splitlines(), 1):
        match = _DECLARATION.match(line)
        if match:
            declared.append(_parse(match.group(1), f"{model.name}:{number}"))
    return declared


def models(root: Path) -> list[Path]:
    """Return every Z model under the standards directory, sorted."""
    return sorted((root / "standards").glob("*.tex"))


def _execute(argv: list[str], timeout: int) -> tuple[int, str]:
    """Run a command and return its exit status and combined output."""
    try:
        done = subprocess.run(
            argv, capture_output=True, text=True, timeout=timeout, check=False
        )
    except subprocess.TimeoutExpired as expired:
        raw: bytes | str | None = expired.stdout
        partial = raw.decode(errors="replace") if isinstance(raw, bytes) else raw
        return 124, f"{partial or ''}\nTIMEOUT after {timeout} s\n"
    return done.returncode, done.stdout + done.stderr


class _Checker:
    """Run fuzz and probcli over each model and collect failures."""

    def __init__(self, fuzz: str, probcli: str) -> None:
        self.fuzz = fuzz
        self.probcli = probcli
        self.failures: list[str] = []

    def _report(self, label: str, argv: list[str], ok: bool, seconds: float) -> None:
        verdict = "ok" if ok else "FAIL"
        typer.echo(f"[{verdict}] {label} ({seconds:.0f} s): {shlex.join(argv)}")
        if not ok:
            self.failures.append(f"{label}: {shlex.join(argv)}")

    def check(self, model: Path) -> None:
        """Type-check one model, then run each declared probcli run."""
        declared = runs(model)
        argv = [self.fuzz, "-t", str(model)]
        start = time.monotonic()
        code, output = _execute(argv, 300)
        if code != 0:
            typer.echo(output)
        self._report(f"{model.name} fuzz", argv, code == 0, time.monotonic() - start)
        if not declared:
            typer.echo(f"{model.name}: no model-check line; fuzz only")
        try:
            for run in declared:
                argv = [self.probcli, str(model), *run.args]
                start = time.monotonic()
                code, output = _execute(argv, run.timeout)
                ok = run.accepts(code, output)
                typer.echo(output.rstrip())
                label = f"{model.name} expect={run.expect}"
                self._report(label, argv, ok, time.monotonic() - start)
        finally:
            model.with_suffix(".fuzz").unlink(missing_ok=True)


def main() -> int:
    """Check every model and fail on any failed or timed-out run."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", type=Path, default=Path())
    parser.add_argument("--fuzz", default="fuzz")
    parser.add_argument("--probcli", default="probcli")
    args = parser.parse_args()
    checker = _Checker(args.fuzz, args.probcli)
    start = time.monotonic()
    for model in models(args.root):
        checker.check(model)
    typer.echo(f"model-check finished in {time.monotonic() - start:.0f} s")
    for failure in checker.failures:
        typer.echo(f"FAILED {failure}", err=True)
    return int(bool(checker.failures))


if __name__ == "__main__":
    EntryPointLogging("cli").configure()
    raise SystemExit(main())
