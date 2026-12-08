"""Type-check and model-check every Z model under standards/.

Each ``standards/*.tex`` model is type-checked with ``fuzz -t``, then explored
by every probcli run its header declares, one per line::

    % model-check: timeout=SECONDS expect=pass|goal|invariant PROBCLI-ARGS...

``expect=pass`` needs ProB to visit every state and report no error at all.
``expect=goal`` and ``expect=invariant`` belong to fidelity controls
(``*_buggy.tex``): ProB must report exactly one error, ``goal_found`` or
``invariant_violation``. probcli exits 0 even when a goal fails to parse, so
the verdict is read from its error summary, never from the exit status alone.
A run that times out never meets its expectation, and a model that declares
no run fails rather than passing on fuzz alone. The ``.fuzz`` file probcli
writes beside a model is removed after its runs. Any failure fails the check.
"""

from __future__ import annotations

import argparse
import re
import shlex
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Self, final

import typer

from punt_kit.logging_config import EntryPointLogging

_DECLARATION = re.compile(r"^%\s*model-check:\s*(.*)$")
_ERROR_CODE = re.compile(r"^! \*\*\* error occurred \*\*\*\n! (\S+)$", re.MULTILINE)
_COUNTEREXAMPLES = {"goal": "goal_found", "invariant": "invariant_violation"}
_EXPECTATIONS = ("pass", *_COUNTEREXAMPLES)
_CLEAN = "No counter example found. ALL states visited."
_TIMED_OUT = 124


@dataclass(frozen=True, slots=True)
class ProbRun:
    """One probcli run a model's header declares."""

    timeout: int
    expect: str
    args: tuple[str, ...]

    def accepts(self, returncode: int, output: str) -> bool:
        """Return whether probcli's exit status and output meet the expectation."""
        if returncode == _TIMED_OUT:
            return False
        errors = _ERROR_CODE.findall(output)
        if self.expect == "pass":
            return returncode == 0 and _CLEAN in output and not errors
        return errors == [_COUNTEREXAMPLES[self.expect]]


def _parse(rest: str, where: str) -> ProbRun:
    """Parse the text after ``model-check:`` into a run."""
    words = shlex.split(rest)
    if len(words) < 3 or not words[0].startswith("timeout="):
        raise ValueError(f"{where}: want 'timeout=N expect=X ARGS...', got {rest!r}")
    budget = words[0].removeprefix("timeout=")
    if not budget.isdigit() or int(budget) == 0:
        raise ValueError(f"{where}: timeout must be a positive integer, got {budget!r}")
    if not words[1].startswith("expect="):
        raise ValueError(f"{where}: missing expect=, got {rest!r}")
    expect = words[1].removeprefix("expect=")
    if expect not in _EXPECTATIONS:
        allowed = ", ".join(_EXPECTATIONS)
        raise ValueError(f"{where}: expect must be one of {allowed}, got {expect!r}")
    return ProbRun(int(budget), expect, tuple(words[2:]))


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


def _text(raw: bytes | str | None) -> str:
    """Return a partial stream a timeout captured as text."""
    if isinstance(raw, bytes):
        return raw.decode(errors="replace")
    return raw or ""


def _execute(argv: list[str], timeout: int) -> tuple[int, str]:
    """Run a command and return its exit status and combined output."""
    try:
        done = subprocess.run(
            argv, capture_output=True, text=True, timeout=timeout, check=False
        )
    except subprocess.TimeoutExpired as expired:
        partial = _text(expired.stdout) + _text(expired.stderr)
        return _TIMED_OUT, f"{partial}\nTIMEOUT after {timeout} s\n"
    return done.returncode, done.stdout + done.stderr


@final
class _Checker:
    """Run fuzz and probcli over each model and collect failures."""

    __slots__ = ("_failures", "_fuzz", "_probcli")

    _failures: list[str]
    _fuzz: str
    _probcli: str

    def __new__(cls, fuzz: str, probcli: str) -> Self:
        self = super().__new__(cls)
        self._fuzz = fuzz
        self._probcli = probcli
        self._failures = []
        return self

    @property
    def failures(self) -> tuple[str, ...]:
        """Return each failed run's label and command line."""
        return tuple(self._failures)

    def _report(self, label: str, argv: list[str], ok: bool, seconds: float) -> None:
        verdict = "ok" if ok else "FAIL"
        typer.echo(f"[{verdict}] {label} ({seconds:.0f} s): {shlex.join(argv)}")
        if not ok:
            self._failures.append(f"{label}: {shlex.join(argv)}")

    def check(self, model: Path) -> None:
        """Type-check one model, then run each declared probcli run."""
        declared = runs(model)
        argv = [self._fuzz, "-t", str(model)]
        start = time.monotonic()
        code, output = _execute(argv, 300)
        if code != 0:
            typer.echo(output)
        self._report(f"{model.name} fuzz", argv, code == 0, time.monotonic() - start)
        if not declared:
            self._report(f"{model.name} declares no model-check run", [], False, 0)
        try:
            for run in declared:
                argv = [self._probcli, str(model), *run.args]
                start = time.monotonic()
                code, output = _execute(argv, run.timeout)
                ok = run.accepts(code, output)
                typer.echo(output.rstrip())
                label = f"{model.name} expect={run.expect}"
                self._report(label, argv, ok, time.monotonic() - start)
        finally:
            model.with_suffix(".fuzz").unlink(missing_ok=True)


def main() -> int:
    """Check every model; exit 1 on any failed run, 2 on a missing binary."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", type=Path, default=Path())
    parser.add_argument("--fuzz", default="fuzz")
    parser.add_argument("--probcli", default="probcli")
    args = parser.parse_args()
    for binary in (args.fuzz, args.probcli):
        if shutil.which(binary) is None:
            typer.echo(f"model-check: {binary} is not on PATH", err=True)
            return 2
    found = models(args.root)
    if not found:
        typer.echo(f"model-check: no model under {args.root / 'standards'}", err=True)
        return 1
    checker = _Checker(args.fuzz, args.probcli)
    start = time.monotonic()
    for model in found:
        checker.check(model)
    typer.echo(f"model-check finished in {time.monotonic() - start:.0f} s")
    for failure in checker.failures:
        typer.echo(f"FAILED {failure}", err=True)
    return int(bool(checker.failures))


if __name__ == "__main__":
    EntryPointLogging("cli").configure()
    raise SystemExit(main())
