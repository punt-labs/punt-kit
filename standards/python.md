# Python Standards

**Updated:** 2026-12-01

Standards for all Punt Labs Python projects. This document is the canonical reference — individual project CLAUDE.md files should reference it, not duplicate it.

Current Python projects: punt-kit, Biff, Quarry, LangLearn TTS, LangLearn, LangLearn Types, LangLearn Anki, LangLearn Imagegen.

---

## Package Architecture

A Punt Labs Python package realizes the four-surface engine-and-clients model:
one engine fronted by thin library, CLI, MCP, and REST clients. That model is
defined once, for every language, in
[architecture.md](architecture.md#the-projection-model-canonical); this section
covers the Python mechanics of realizing it.

The `core`, `commands`, and `types` modules are the **engine's internals**. The
CLI (Typer), the MCP server (FastMCP), and the REST API (FastAPI) are the client
surfaces, and the library import surface — `from <package> import ...` — is a
client too, each reaching the engine over its transport.

Every non-leaf project — one shipping two or more client surfaces — adds a
**commands layer** inside the engine, between the client surfaces and core, as
the default (see Rule 5 below). Direct delegation, where each client routes
straight to core with no commands layer between, is the exception: it is
reserved for single-surface projects with no orchestration to share.

```text
Direct delegation (quarry):              Commands layer (biff):

┌─────────┐ ┌─────────┐ ┌─────────┐      ┌─────────┐ ┌─────────┐ ┌─────────┐
│   CLI   │ │   MCP   │ │  REST   │      │   CLI   │ │   MCP   │ │  REST   │
└────┬────┘ └────┬────┘ └────┬────┘      └────┬────┘ └────┬────┘ └────┬────┘
     │           │           │                │           │           │
     ▼           ▼           ▼                ▼           │           │
┌──────────────────────────────────┐    ┌────────────┐   │           │
│           Engine core            │    │  Commands  │   │           │
│      (core, types, protos)       │    │ (pure fns) │   │           │
└──────────────────────────────────┘    └─────┬──────┘   │           │
                                               │          │           │
                                               ▼          ▼           ▼
                                         ┌──────────────────────────────────┐
                                         │           Engine core            │
                                         │      (core, types, protos)       │
                                         └──────────────────────────────────┘
```

### Rules

1. **`__init__.py` is the public API.** The library is a thin client of the engine — the same as the CLI, MCP, and REST surfaces — never the core (see the [Projection Model](architecture.md#the-projection-model-canonical): "The library is a client too; it is not the core."). Export the library surface via an explicit `__all__`. When a daemon exists (biffd, voxd, quarryd, luxd), the daemon is the engine and the library's exported functions are a thin client that reaches it over the daemon's REST or socket API. The in-process form — where the exported functions call the engine directly in the caller's process — is the pre-daemon transitional case, not the model; it holds only while the engine has no daemon, and it carries no logic the other surfaces lack. Consumers should be able to `from <package> import ...` and get useful work done without touching CLI or MCP.

2. **Core logic lives in dedicated modules** (`core.py`, `database.py`, `pipeline.py`, etc.) that never import from `cli.py` or `server.py`. The dependency arrow always points inward from every client surface: CLI → core, MCP → core, REST → core, never the reverse.

3. **Types and protocols in their own modules.** `types.py` or a `types/` package for dataclasses, `Protocol` classes, and type aliases. These are importable without pulling in heavy dependencies.

4. **CLI, MCP, and REST are thin clients.** `cli.py` parses arguments, calls engine functions, formats output. `server.py` registers MCP tools, calls engine functions, returns results. A FastAPI app maps routes to the same engine functions. None of the three adapters contains business logic — they translate; the engine decides.

5. **Every non-leaf project uses the commands layer.** Any project shipping two or more client surfaces (CLI + MCP, CLI + REST, etc.) puts every engine operation in `src/<package>/commands/` as a `@final` callable class exported as a module-level singleton the four adapters share. The class returns `CommandResult`; expected user-facing failures set `error=True` (`CommandResult(error=True, ...)`), while programmer errors and violated invariants still raise per the Error Handling section. Direct delegation (no commands layer) is the exception, reserved for single-surface projects with no orchestration — otherwise the same operation is written once per adapter and the adapters drift. Vox's `src/punt_vox/commands/voice.py` is the reference shape (`@final` callable class, `__new__` constructor per PY-CC-1, `async def __call__(self, ctx: Ctx, ...)` signature, module-level singleton `voice: VoiceCommand = VoiceCommand()`). See [Humble Object Commands](../patterns/humble-object-commands.md).

### When to add a commands layer

The commands layer is the **default** for every non-leaf project. The
table below is the decision:

| Signal | Architecture |
|--------|-------------|
| One client surface, each command maps to one core function | **Direct delegation** — no commands layer (single-surface exception) |
| Two or more client surfaces (CLI + MCP, CLI + REST, all four) | **Commands layer** — one `@final` callable class per operation, shared by every adapter |
| Growing project expected to add a second surface | **Commands layer from the start** — retrofitting after the second surface arrives means rewriting both |

Retrofitting the layer after a second surface exists is a
per-operation rewrite. Starting with it is one-time scaffolding. The
default is the layer.

### Reference: direct delegation

Quarry's engine uses **direct delegation**: each client entry point routes
straight to `core`, with no `commands` layer between. Its public library API
surface:

```python
# quarry/__init__.py — the public library API
from quarry.collections import derive_collection
from quarry.config import Settings, load_settings
from quarry.database import get_db, search
from quarry.pipeline import ingest_content, ingest_document, ingest_url

__all__ = [
    "Settings",
    "derive_collection",
    "get_db",
    "ingest_content",
    "ingest_document",
    "ingest_url",
    "load_settings",
    "search",
]
```

Direct delegation is an engine-internal choice — how the engine routes a call, not where the caller runs or over which transport. `search` and `get_db` go straight to `core`, with no `commands` orchestration between. A downstream caller reaches them through quarry's library client, which reaches the `quarry serve` daemon like the CLI and MCP clients do; quarry is aligning this surface onto the daemon (see the [Projection Model](architecture.md#the-projection-model-canonical)). The `__all__` list is the public API; the engine wiring behind it is what "direct delegation" names.

### Reference: commands layer

Vox is the reference for the commands pattern — `@final` callable
classes, one per operation, exported as module-level singletons
(`src/punt_vox/commands/voice.py`):

```python
# src/<package>/commands/__init__.py — command singletons as library API
from <package>.commands._result import CommandResult, Ctx
from <package>.commands.model import model
from <package>.commands.provider import provider
from <package>.commands.voice import voice

__all__ = ["CommandResult", "Ctx", "model", "provider", "voice"]
```

```python
# src/<package>/commands/voice.py
from typing import Self, final


@final
class VoiceCommand:
    """One-line docstring naming the operation."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    async def __call__(self, ctx: Ctx, name: str | None = None) -> CommandResult: ...


voice: VoiceCommand = VoiceCommand()
```

A downstream Python app can `from <package>.commands import voice, Ctx`
and `await voice(ctx, name="matilda")` without CLI plumbing. The MCP
adapter, the REST adapter, and the CLI adapter each hold the same
`voice` instance and translate its `CommandResult` into their transport
envelope.

Biff's earlier module-level-function shape (`async def who(ctx)`) is
the historical form; the `@final` callable class is the current
standard. Existing biff commands are welcome to converge on the class
shape as they are touched — nothing forces a rewrite for its own
sake.

### Dependency layering

When a package contains a heavy rendering/compute layer (GPU libraries, image processing, numerical computing) alongside a lightweight client/protocol layer, split dependencies using optional extras:

```toml
# Base deps — what library consumers pay for
dependencies = [
    "typer>=0.15.0,<1",
    "fastmcp>=3.0.0,<4",
]

# Heavy deps — only needed by the rendering/display/compute layer
[project.optional-dependencies]
display = [
    "imgui-bundle>=1.6.0",
    "numpy>=2.0.0",
    "Pillow>=11.0.0",
]
```

**Rules:**

1. **`__init__.py` must be importable without heavy extras.** Only export symbols from modules that resolve with base deps. If a module imports a heavy dep at the top level (e.g., `import numpy`), do not import that module from `__init__.py`.

2. **Guard CLI commands that need heavy deps.** The normal install always includes every extra ([Install everything](distribution.md#install-everything)), so a missing heavy module means a broken install. Catch `ModuleNotFoundError`, check `exc.name` against known heavy modules, and tell the user to re-run the installer — never to install an extra by hand. Re-raise for unrelated modules so real bugs aren't masked:

   ```python
   try:
       from my_package.display import Server
   except ModuleNotFoundError as exc:
       heavy_modules = {"imgui_bundle", "numpy", "PIL"}
       if exc.name and exc.name.split(".")[0] in heavy_modules:
           typer.echo(
               f"{exc.name} is missing: the install is incomplete; re-run install.sh",
               err=True,
           )
           raise typer.Exit(code=1) from None
       raise
   ```

3. **CI workflows must install all extras.** `uv sync --frozen --extra dev --extra display`. The full test suite exercises heavy modules even though library consumers don't need them.

4. **`doctor` reports a missing extra as a failure.** The normal install includes every extra, so a missing one is an installer defect. Report it as a failure that names the missing module and says to re-run the installer.

The pattern works because the original code already uses lazy imports — CLI commands import heavy modules inside function bodies, not at module top level. If your code doesn't do this yet, refactor imports to be lazy before splitting deps.

Reference implementation: `punt-lux` (PR #54) — 66 MB display stack moved behind `[display]` extra, base install is ~2 MB.

### Exceptions

- **Pure contract libraries** (e.g., `langlearn-types`) expose only the library surface — no CLI, MCP, or REST client — because they export protocols and dataclasses, not logic. They are the stateless-leaf carve-out from the [Projection Model](architecture.md#the-projection-model-canonical): no engine, so no clients. The four-surface model applies to packages that contain logic.
- **Internal tooling** (e.g., `punt-kit`) is not a shipping library. The library API standard applies to products, not build tools.

## Object-Oriented Python

LLM-generated Python is not object-oriented by default. It arrives as procedural
code wearing an object's clothes: dataclasses that hold fields while module-level
functions reach in and read those fields, `if`-ladders that branch on a kind tag,
`str` parameters whose comments list the values a `Literal` should encode. This
bias is markedly stronger in Python than in the other languages we write, so
Python carries enforcement the others do not.

The object-oriented principles themselves — behavior living with its data,
telling an object rather than asking it for its parts, dispatching on the object
instead of a conditional, composing objects rather than inheriting through a deep
hierarchy, defining a family by protocol rather than a base class, and keeping
objects small enough that their illegal states cannot be represented — are stated
once, for every language, in [oo.md](oo.md). The specific Python rules that
realize them live under `.claude/rules/python-*.md`. This section restates
neither philosophy nor rules; it owns how the quality those documents describe is
measured and enforced.

### The OO ratchet

Object-oriented quality is measured, not asserted. `make check-oo` scores the
files a change touches and compares them against a committed baseline,
`.punt-labs/oo-ratchet/oo-baseline.json`. It passes only when no metric
regressed on any touched file and at least one metric improved, so every change
pays the debt down and none adds to it. The ratchet is part of `make check`,
running on every change alongside lint, type checking, and tests.

The baseline and its audit log travel with the change that moves them. After the
code passes, `make update-oo` rewrites `.punt-labs/oo-ratchet/oo-baseline.json`
and appends to `.punt-labs/oo-ratchet/oo-audit.jsonl`, and both files are
staged in the same commit as the source they measure. The baseline is never edited by hand and the ratchet is never
suppressed; when it fails, the code improves until it passes.

### Adoption

Every Punt Labs Python project adopts the OO ratchet tooling. The ratchet is the
mechanism that holds Python to the object-oriented stance, and no Python project
is exempt from it.

Depend on the dev package
[`punt-oo-ratchet`](https://pypi.org/project/punt-oo-ratchet/), pinned to an
exact reviewed release (`==X.Y.Z`) in `pyproject.toml` and locked in `uv.lock`. Do not embed copies of
the tooling under `tools/`. The package provides `oo-ratchet oo`,
`oo-ratchet coupling`, and `oo-ratchet suppressions`; all three checks belong
in `make check`. Coupling/cohesion and suppression counts are regression-only
gates, alongside the OO must-improve gate.

The [adoption rule](../lang-rules/python/python-oo-adoption.md) specifies
dependency installation, Makefile targets, initial baseline seeding, and CI
wiring. PRs compare against the merge base with `--require-base`; main pushes
use the post-merge tripwire. Only release and post-release branches waive
the OO improvement requirement, never regression checks. Baselines and audit
logs remain repo-owned; implementation lives in the external package.

## Toolchain

| Tool | Purpose | Command |
|------|---------|---------|
| **uv** | Package manager, virtualenv, task runner | `uv sync`, `uv run`, `uv build`, `uv publish` |
| **ruff** | Linting and formatting | `uv run ruff check .`, `uv run ruff format .` |
| **pydoclint** | Check documented parameter names against signatures | Via `make lint` |
| **MkDocs + mkdocstrings** | Generate the public Python API reference | `uv run mkdocs build --strict` |
| **mypy** | Type checking (strict) | `uv run mypy src/ tests/` |
| **pyright** | Type checking (strict, second opinion) | `uv run pyright src/ tests/` |
| **pytest** | Testing | `uv run pytest` |
| **typer** + **rich** | CLI framework | — |
| **FastMCP** | MCP server framework | — |

## Python Version

Target **3.13+**. Use modern PEP conventions:

- `from __future__ import annotations` in every file
- `X | Y` unions (not `Union[X, Y]`)
- `Annotated` for metadata
- `type` statements where appropriate

## Version Reporting

`pyproject.toml` is the single source of truth for the version: `version`
under `[project]` is the only place a version string is written by hand.
Everything else — `--version` output, a `doctor` line, a User-Agent string,
and a package's own `__version__` — reads it back from the installed package
metadata (PEP 566) at runtime:

```python
from importlib.metadata import version


def cli_version() -> str:
    return version("punt-<name>")
```

When a package exposes `__version__`, compute it the same way — never assign a
literal:

```python
# src/<package>/__init__.py
from importlib.metadata import version

__version__ = version("punt-<name>")  # dynamic — reads pyproject's version
```

- **No literal `__version__ = "X.Y.Z"` anywhere.** One version authority
  eliminates the drift between `pyproject.toml` and `__init__.py` that two
  hand-maintained strings invite; a duplicated string also needs a
  release-time bump-and-verify of its own, and three fallback patterns with
  regex workarounds grew in the release tool before this rule. A dynamic
  `__version__ = version("punt-<name>")` is not a literal and is fine —
  `__init__.py` simply carries no hardcoded version string (see Project
  Layout).
- The argument to `version()` is the **distribution name** (`punt-<name>`, the
  PyPI name — see Naming below), not the import package name.
- **No `"0.0.0"` fallback.** An uninstalled package raising
  `PackageNotFoundError` is a broken environment; fail fast (see Error
  Handling), do not report a version that does not exist. The fallback is
  unnecessary, not required.

## Quality Gates

Run before every commit. All must pass with zero violations.

```bash
make check
```

This runs lint, type checking, and tests via the project [Makefile](makefile.md). The individual targets:

| Target | Command | What it checks |
|--------|---------|----------------|
| `make lint` | `uv run ruff check .` + `uv run ruff format --check .` | Lint rules, formatting |
| `make type` | `uv run mypy src/ tests/` + `uv run pyright src/ tests/` | Static types (strict) |
| `make test` | `uv run pytest` | All tests pass |
| `make check` | All of the above | Full quality gate |

Build validation (before release):

```bash
uv build
uvx twine check dist/*
```

## Style

- **Double quotes.** Line length 88. Enforced by ruff.
- All imports at top of file, grouped per PEP 8 (stdlib, third-party, local).
- No inline imports.

## Docstrings and API Reference

Follow the [Python comments and docstrings rule](../lang-rules/python/python-comments.md).
Public modules, packages, classes, functions, and methods in `src/` need
Google-style docstrings with imperative summaries. Private names and tests
do not. Describe the caller-visible contract, not the implementation or its
history. Keep types in annotations, explain only non-obvious parameters and
results, and list all caller-facing exceptions. The supported surface includes
public re-exports, even from private modules, and every registered MCP tool.
MCP tools need a fuller runtime docstring even when their names are private.

### Linting

When adopting this standard, run these checks in `make lint` and CI.
Keep pydoclint in the locked uv development dependencies. The
[enforcement matrix](../lang-rules/python/python-tooling-enforcement.md)
separates lint checks from review.

- Run Ruff's `D` rules in a separate `src/` invocation, not in the usual
  whole-repo Ruff check. Set `convention = "google"` under
  `[tool.ruff.lint.pydocstyle]`. Select `D401` explicitly: the Google convention
  alone does not enforce imperative mood. Ignore `D417`, which requires
  documenting all parameters whenever an `Args:` section exists. Ignore
  `D105` and `D107` so lint does not require a docstring on every special
  method or initializer; review the ones that are part of the public API.
  Ruff's visibility rules are an approximation; separately check supported
  symbols Ruff cannot see, such as re-exports from private modules. Use
  scoped missing-docstring exclusions for modules that are explicitly
  internal despite their names.
- Run `uv run ruff check --select ERA001 .` to flag commented-out Python code.
  Inspect findings and remove confirmed dead code; do not auto-delete comments.
  Rephrase false positives where possible without losing meaning.
- Provide a `make check-docstrings` target for the pydoclint argument gate
  below. The plain pydoclint exit status is not the gate: the standard
  permits both partial `Args:` and omitted return descriptions.

```toml
[tool.pydoclint]
style = "google"
arg-type-hints-in-docstring = false
skip-checking-short-docstrings = false
allow-init-docstring = true
check-style-mismatch = true
```

Use pydoclint's reported findings (from its CLI or AST visitor). Fail on tool
errors, `DOC001`/`DOC002` parse errors, `DOC003` style mismatches,
`DOC102` (surplus entries), `DOC111`
(repeated argument types), and `DOC103` when it reports arguments in the
docstring that are not in the function signature. Do not fail on `DOC101`
or a `DOC103` that only reports undocumented parameters. Do not ignore
`DOC103` wholesale: a renamed parameter can leave a stale docstring entry
without changing the entry count. Put constructor argument documentation on
the class unless `__init__` has its own docstring; when both docstrings exist,
put constructor arguments in `__init__` and fail on `DOC304`. For classes
that implement construction in `__new__` instead, document its arguments
on `__new__` and include that member in the generated class reference.

Test the gate with partial and omitted sections, stale argument names
(including in constructors), non-Google sections, parse errors, and tool
failures. If filtering CLI output, fail on unrecognized output or an
unexpected exit status rather than treating it as an empty result.

Review still checks whether a comment is redundant or stale and whether a
docstring captures the API contract, including exceptions that static
analysis cannot infer. Add a `make check-comments` target that fails on
unambiguous tracker references in comments and docstrings using the
repository's known tracker URL and issue key patterns. Do not scan arbitrary
string literals or treat every issue-like token as a reference.

### Generated API reference

Projects that expose a public Python API build its reference with MkDocs
and `mkdocstrings[python]`. Lock the build dependencies in a uv dependency
group, point the Python handler at `src/`, and set the parser to Google style:

```yaml
plugins:
  - mkdocstrings:
      handlers:
        python:
          paths: [src]
          options:
            docstring_style: google
            show_signature_annotations: true
```

In reference pages, use `::: package.symbol` directives for supported modules
and objects. Select public members explicitly where needed; do not publish
internal names or copy signatures and API descriptions into Markdown.
Keep narrative guides separate. Require `uv run mkdocs build --strict` in
CI, with the docs dependencies installed. Check that the expected public
symbols appear in the built reference: a strict build can succeed with a
missing directive.

## Types

- Full type annotations on every function signature and return type.
- mypy strict mode and pyright strict mode. Zero errors.
- Never `Any` unless interfacing with untyped third-party libraries. Document why with inline type-ignore comments.
- `@dataclass(frozen=True)` for immutable value types. Pydantic models with immutability for validated data.
- Use `Protocol` classes for abstractions and third-party libraries without stubs.
- `cast()` in string form for ruff TC006: `cast("list[str]", x)`.
- `py.typed` marker in every package.

## Prohibited Patterns

- **No `hasattr()`** — use protocols and structural typing.
- **No `Any` without documented reason** and inline type-ignore comment.
- **No backwards-compatibility shims.** When code changes, callers change. No `_old_name = new_name` aliases, no `# removed` tombstones, no re-exports of dead symbols.
- **No runtime introspection** for type decisions. Use explicit protocol inheritance.
- **No mock objects in production code.**
- **No defensive coding or fallback logic** unless at a system boundary (user input, external API).

## Error Handling

- Fail fast. Raise exceptions on invalid input. No defensive fallbacks.
- No warning filters to hide problems. Fix root causes.
- `ValueError` for domain violations. Framework-specific exceptions (e.g., `click.ClickException`, `typer.Exit`) for CLI user errors.
- Never catch broad `Exception` unless re-raising or at a boundary (CLI entry point, MCP tool handler).

## Logging

- `logger = logging.getLogger(__name__)` per module.
- Follow [Python logging rules](../lang-rules/python/python-logging.md):
  entry points call `configure_logging` for
  `dictConfig` setup and a durable, private file sink; never `basicConfig`.
- Reserve stdout for stdio transport in MCP servers. stderr is optional,
  never the only diagnostic sink. Hooks and detached processes configure too.
- Usage capture follows [Telemetry](telemetry.md), separate from logging.

## Project Layout

```text
<project>/
  pyproject.toml            # Package metadata, dependencies, tool config
  uv.lock                   # Locked dependencies
  src/<package>/
    __init__.py             # Public API (__all__, re-exports; __version__ is dynamic — see Version Reporting)
    __main__.py             # CLI entry point
    py.typed                # PEP 561 marker
    cli.py                  # Typer app (thin — delegates to core)
    server.py               # FastMCP server (thin — delegates to core)
    core.py                 # Core logic (or split across domain modules)
    types.py                # Protocols, dataclasses, type aliases
    commands/               # (optional) Command functions — see Rule 5
      __init__.py           #   Re-exports command functions
      _result.py            #   CommandResult dataclass
      <command>.py           #   One module per command
    ...
  tests/
    unit/<package>/         # Unit and component tests
      test_core.py
      commands/             # (if commands/ exists) One test file per command
  CLAUDE.md                 # Project-specific instructions (references this doc)
  CHANGELOG.md              # Keep a Changelog format
  README.md                 # User-facing documentation
```

## pyproject.toml

Required sections:

```toml
[project]
name = "punt-<name>"               # PyPI uses punt- prefix (see Naming below)
version = "X.Y.Z"
description = "..."
requires-python = ">=3.13"
authors = [{ name = "...", email = "..." }]
license = { text = "MIT" }

[project.urls]
Homepage = "https://github.com/punt-labs/<repo>"
Repository = "https://github.com/punt-labs/<repo>"
"Bug Tracker" = "https://github.com/punt-labs/<repo>/issues"

[project.scripts]
<name> = "<package>.cli:app"       # CLI entry point uses short name (no prefix)
<name>-server = "<package>.server:run_server"  # MCP server entry point (if applicable)

[build-system]
requires = ["uv_build>=0.9.14,<0.13.0"]
build-backend = "uv_build"

[tool.uv.build-backend]
module-name = "<package>"          # underscored import name
```

### Build backend

**`uv_build`, not `hatchling`.** The reason is the default, not a
preference between tools.

`uv_build` ships the declared module plus metadata. Hatchling's default
sdist ships everything in the tree that is not VCS-ignored, so any
untracked file — editor config, scratch notes, local agent state — becomes
part of a published artifact. For a package on a public index, where a
mistake is permanent and cannot be unlisted, that difference is the whole
decision.

This is not hypothetical: punt-kit shipped an sdist containing local agent
session logs before it was caught. See [DES-026](../DESIGN.md) for the
incident and the rejected alternatives.

A hatchling project can be made safe with an explicit
`[tool.hatch.build.targets.sdist]` allowlist, and that is the right
immediate fix for one — but it fails closed by *configuration*, which
someone has to maintain and every new top-level directory can silently
fall out of. `uv_build` fails closed by *construction*.

Verify rather than assume when changing a backend: build both, diff the
wheel and sdist member lists, and confirm entry points and package data
survive. Package data inside the module ships normally — `uv_build` wheels
carry `py.typed`, asset directories, and templates.

### Naming

PyPI has no namespace mechanism (unlike npm's `@org/pkg`), so all packages use the **`punt-`** prefix to avoid collisions and signal org affiliation. CLI entry points use the **short name** — users type `quarry`, not `punt-quarry`.

| Repo | PyPI package | CLI command | Python import |
|------|-------------|-------------|---------------|
| `punt-labs/quarry` | `punt-quarry` | `quarry` | `quarry` |
| `punt-labs/biff` | `punt-biff` | `biff` | `biff` |
| `punt-labs/langlearn` | `punt-langlearn` | `langlearn` | `langlearn` |
| `punt-labs/langlearn-tts` | `punt-langlearn-tts` | `langlearn-tts` | `langlearn_tts` |
| `punt-labs/langlearn-anki` | `punt-langlearn-anki` | `langlearn-anki` | `langlearn_anki` |
| `punt-labs/langlearn-imagegen` | `punt-langlearn-imagegen` | `langlearn-imagegen` | `langlearn_imagegen` |
| `punt-labs/langlearn-types` | `punt-langlearn-types` | — | `langlearn_types` |
| `punt-labs/punt-kit` | `punt-kit` | `punt` | `punt_kit` |

The full naming convention is in [Naming](naming.md).

## Testing

- Every module ships with tests. Untested code is unfinished code.
- See [TST-11](testing.md#tst-11-organize-tests-by-kind) and its
  [Python rule](../lang-rules/python/python-testing.md#pl-tt-8-lay-out-tests-by-kind)
  for test layout.
- Fix failures; handle flaky cases under [Testing](testing.md#tst-9-make-quarantines-temporary-and-visible).
- Integration tests requiring external services are marked with pytest markers (e.g., `@pytest.mark.integration`).

### Testing Pyramid

For current trigger names, CI placement and release test evidence, see
[Testing](testing.md). The older pyramid below describes test scope.

| Test scope | What It Tests | Speed |
|------------|---------------|-------|
| **Unit** | Tool logic, data models, pure functions | Fast (~1s) |
| **Integration** | MCP protocol, cross-component state | Medium (~2-5s) |
| **Subprocess/E2E** | Wire protocol, CLI args, process lifecycle | Slow (~5-10s) |
| **SDK** | End-to-end with Claude (optional, costs money) | Very slow (~30s) |

Select and document the credential-free default suite and required boundary
checks under [Testing](testing.md) and the
[Python testing rules](../lang-rules/python/python-testing.md).

### Humble Object Testing

When a project uses the [commands layer](#rules), command functions are testable without mocks, subprocesses, or network:

1. **Construct context** with an in-memory protocol implementation (e.g., `LocalRelay(tmp_path)` instead of `NatsRelay`).
2. **Call the command function** directly: `result = await who(ctx)`.
3. **Assert on result fields**: `result.text`, `result.json_data`, `result.error`.

This runs in milliseconds and covers the full command logic. Reserve subprocess and E2E tests for wire protocol and process lifecycle concerns.

See [Humble Object Commands](../patterns/humble-object-commands.md) for the full pattern.

### Surface Parity Testing

[Architecture](architecture.md#the-projection-model-canonical) defines the
projection model. A parity test drives equivalent capabilities on two or
more surfaces against one shared fixture and
asserts their answers agree field for field, not just that both happen to
return `200`/exit `0`.

**Reference implementation**: vox's
[`tests/test_switches_surface_parity.py`](https://github.com/punt-labs/vox/blob/main/tests/test_switches_surface_parity.py)
and
[`tests/test_music_surface_parity.py`](https://github.com/punt-labs/vox/blob/main/tests/test_music_surface_parity.py).
The pattern:

1. **One shared fixture state, both surfaces.** Construct the fixture state
   once — one catalog tuple, one `tmp_path` config dir — and drive both
   surfaces against it: the MCP tool directly (call its `dispatch()` /
   command method) and the CLI through its real entry point
   (`CliRunner().invoke(app, [...])`). Per-surface fake *objects* are fine
   (each surface may need its own gateway instance), but they must be built
   from the same underlying state, never configured independently — two
   separately-authored fakes can drift apart and hide exactly the
   divergence this test exists to catch.
2. **Assert the projected capability sets match first.** This example
   assumes a flat command tree whose product verbs already match MCP tool
   names. Derive CLI verbs the way Typer does: `c.name` is `None` for
   plain `@app.command()`, so fall back to the callback name. From the
   product's command map, exclude CLI-only installation and process
   supervision per [CLI-9](cli.md#cli-9-project-product-capabilities-without-exposing-administration),
   [CLI-1](cli.md#cli-1-expose-one-canonical-version-command)'s `version`,
   and any other documented non-product paths or considered omissions:

   ```python
   async def test_verb_sets_match() -> None:
       # CLI-only paths for this example's command map.
       cli_only = {"install", "uninstall", "start", "stop", "restart", "version"}
       cli_verbs = {
           c.name or c.callback.__name__.replace("_", "-") for c in app.registered_commands
       }
       mcp_verbs = {tool.name for tool in await mcp.list_tools()}
       assert cli_only.isdisjoint(mcp_verbs)
       assert cli_verbs - cli_only == mcp_verbs
   ```

   `FastMCP.list_tools()` is the framework's public tool-listing API — do
   not reach into private internals like `mcp._tool_manager`. It is a
   coroutine: `await` it from an async test (pytest-asyncio/anyio); in a
   sync test with no running event loop, `asyncio.run(mcp.list_tools())`
   works instead — never inside an async test, where `asyncio.run()`
   raises `RuntimeError`. For grouped commands or an MCP tool that
   multiplexes subcommands, map paths and declared subcommands to the same
   capability names before comparing. Catch unexplained differences before
   comparing any payload.
3. **Compare the parsed JSON payload, field for field**, not the surface's
   prose. A CLI's plain output and an MCP tool's stylized response (vox's
   `♪` DJ voice) are a deliberate difference in *voice*, not in *state* —
   parse both to structured data and compare that.
4. **Document renamed fields explicitly, don't silently tolerate them.**
   When a surface uses a domain-appropriate key the other doesn't (vox's
   CLI reports a list as `names`; the MCP tool reports the same list as
   `available`), name the rename in a constant (`_CLI_LIST_KEY` /
   `_MCP_LIST_KEY`) and remap before comparing — an undocumented, silently
   tolerated rename is exactly the kind of drift this test exists to catch.
5. **Assert on-disk state too, not just the returned payload**, when the
   operation writes: both surfaces should leave the same field written to
   the same config file.

**Why this earns its keep**: vox's own parity suite exists because "the
CLI's `list` once dropped the `format` field the tool reported, and nothing
failed" — every other test passed because each surface was tested against
its own mocks, never against the other surface's answer. A parity test is
the one test class that fails specifically when two surfaces silently
diverge.

## Distribution

### PyPI

1. Published to **PyPI** via automated `release.yml` workflow (see Release Workflow below)
2. Installable via `pip install punt-<name>` or `uv tool install punt-<name>`
3. Version in `pyproject.toml` is the single source of truth (except when plugin.json or manifest.json must match)
4. `[project.urls]` must include Homepage, Repository, and Bug Tracker pointing to the `punt-labs` GitHub org

### .mcpb bundles

MCP server projects also distribute as `.mcpb` bundles for Claude Desktop. The bundle is built during the release workflow and attached to the GitHub release as a download artifact. The `manifest.json` at the repo root defines the bundle metadata, including the PyPI package name and MCP server configuration.

### CLI tools

CLI-only tools (like `punt-kit`) install via `pip install` or `uv tool install` and register a console script entry point. No `.mcpb` bundle needed.

## Release Workflow

Follow [CI-4](ci.md#ci-4-gate-publication-on-the-exact-release-candidate)
for the release gate and the [Python testing rules](../lang-rules/python/python-testing.md#pl-tt-7-test-the-live-and-distributed-entry-points)
for candidate and published evidence. Python releases still gate production
publication on TestPyPI per
[PL-DI-1](../lang-rules/python/python-distribution.md#pl-di-1-pypi-publishing)
and use both registries per
[PL-DI-2](../lang-rules/python/python-distribution.md#pl-di-2-trusted-publishing).
Build and validate the distributions with `uv build` and `uvx twine check dist/*`.
Use the publication environments in [GitHub](github.md#release-workflow-releaseyml).

### Developer steps

1. Bump version in `pyproject.toml` (and any mirrors: `plugin.json`, `manifest.json`, `install.sh` VERSION pin — never `__init__.py`, see Version Reporting)
2. Move `[Unreleased]` entries in `CHANGELOG.md` to new version section with date
3. Run all quality gates
4. Commit: `chore: release vX.Y.Z`
5. Tag and push: `git tag vX.Y.Z && git push origin main vX.Y.Z`
6. CI builds and tests the candidate, publishes it to PyPI only after the candidate tests pass, and runs the published smoke
7. Create GitHub release: `gh release create vX.Y.Z --title "vX.Y.Z" --notes-file -`

### Trusted publishing setup (one-time per package)

Authentication uses [trusted publishing](https://docs.pypi.org/trusted-publishers/) (OIDC) — no tokens or secrets needed. Configure each package on both pypi.org and test.pypi.org:

- Owner: `punt-labs`
- Repository: `<repo-name>`
- Workflow: `release.yml`
- Environment: `release` (PyPI) or `testpypi` (TestPyPI)

This is a manual step in the PyPI/TestPyPI web UI. See [GitHub standards](github.md) for workflow details.

## Secrets

- API keys and credentials from environment variables only.
- No profiles, no `.env` files committed, no hardcoded keys.
- `doctor` verifies required secrets are available without printing them.
