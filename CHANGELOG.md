# Changelog

All notable changes to this project will be documented in this file.

## [Unreleased]

### Added

- A user interface standard. Every product ships a punt-panel section and at
  least one Lux applet, with the same state and words in both. Toggles can be
  pressed and show their command. Products never ask twice. One Wake switch per
  product covers everything that can start an idle agent.

### Changed

- A tool's `enable` and `disable` run without a permission prompt, from the CLI,
  MCP and slash commands (PERM-14), and so do the verbs for its own service and
  cache (PL-2105). A form that deletes unrecoverable data still asks. Both verbs
  remove the `ask` rules that earlier versions wrote (TED-25).
- punt-kit pins `punt-oo-ratchet==0.19.0`. Its advisory allowances for coupling
  (32 to 7) and advisory design findings (75 to 72) now match what it measures.
- The Python cohesion, coupling and module-design rules name the command that
  exists, `oo-ratchet coupling`, not the retired `tools/oo_coupling.py` script
  (PL-2658).
- The Python rules state the targets `punt-oo-ratchet` 0.16.1 gates.
  `complexity_excess <= 5` replaces `avg_complexity <= 5.0` and is counted for
  each 100 code lines; `max_params <= 5` (the longest signature) replaces
  `avg_params <= 4.0`; the module size limit is 400 code lines, not 300. The
  coupling rule gives `__main__.py` and entry-ring modules 20 imports, and a
  package `__init__.py` that only lists names 100 imports and 100 public names. The four ceiling metrics are named:
  a value at or under its target is neither a regression nor an improvement
  (PL-2658).
- The workflow standard says how ethos mission records reach git. The leader
  runs `ethos mission publish` as the last commit before every push, and a
  missing or out-of-date record is a finding that holds the merge. `git.md` §7 has the
  commands: publish, squash with the provenance body, verify the merge, and
  bring the main checkout up to date when `git pull` refuses (PL-2595).

### Fixed

- `punt install` works when the `punt-labs` marketplace was registered by its
  HTTPS or SSH address, as other Punt Labs installers do. It stopped with "not
  registered from punt-labs/claude-plugins" before. A new registration uses the
  HTTPS address, which needs no SSH key; an existing one keeps its address.
  Git set to use SSH for GitHub no longer stops it, and a mirror Git is set to
  use is used (PL-2799).
- `punt release` leaves the published tool installed after its PyPI check. It
  linked the tool to the release folder even when no checkout had been linked,
  so removing that folder broke the tool. A tool that was linked is relinked to
  its own checkout, not to the folder the release ran from (PL-2596).

## [0.22.1] - 2026-12-25

### Changed

- The Python rules ask a class to earn its place. PY-OO-7 no longer demands zero
  free functions beside a class: state with behavior is a class, code without
  state is a function, and each has a short list of conditions. PY-OO-2 drops the
  limit of three classes per module; a class with one user belongs in its user's
  module. `method_ratio`, `class_to_func_ratio` and `classes_per_module` have no
  target, as in oo-ratchet. The refactoring catalog gains Inline Class, Move
  Class to Its User and Move Function. PY-CC-1 says how to write an exception
  that carries fields.
- New rule PY-OO-8: a design finding is evidence, not an order. It maps each
  oo-ratchet finding to the code smell it points at, with when to act and when
  to leave it.
- Removed Codex from biff's caller identity guidance and marked the native
  harness plan's Codex deferral as historical. Generic CLI use is unchanged.

### Fixed

- The deployed Python rules no longer give instructions that fail outside
  punt-kit. `make check-standards` is marked as punt-kit only, PL-OA-2 tells a
  repository to keep its own oo-ratchet pin instead of naming 0.11.1, and the
  example workflow is linked by its full address.
- `punt release run` pulls the `.github` checkout before it reads
  `install-all.sh`. Before, a pin that another release merged in the meantime
  was put back to its old value (PL-2542).

## [0.22.0] - 2026-12-25

### Added

- The tool enable/disable standard requires every tool's MCP server to send
  instructions in its initialize response, with one off text per deciding
  state, and every deposited guide to teach the MCP tools before the command
  line (TED-41, TED-42; GO-TED-6, PY-TED-6). Three named tests verify the
  text per state, the state-change notice in the enablement result and that
  every registered tool is named; the guide's order is checked in review.
  Ethos shipped neither, and agents used its MCP server 28 times in six weeks
  against 111 command-line mission calls (PL-2511).

- The workflow standard's PR loop starts a unit's missions by instantiating
  its pipeline, or for an architectural unit by dispatching through the
  design stage. A stage runs once each stage it depends on, or that stage's
  successor, has passed and is committed. A successor is the mission that
  replaces a failed or abandoned stage. Any unit whose design review sent
  issues to the operator waits for the ruling, and stages the ruling changes
  are abandoned and replaced. The predicates the doorway schemas use are
  defined in §2 (PL-2511).

- Document the cross-host plugin contract and required Python and TypeScript
  checks for package boundaries, owner isolation and wake (PL-2428).

- `tools/check_installer.py --rediscover` checks that a plain installation
  detects all eligible hosts after an earlier subset or core-only install.

- Installer acceptance cases and a comparison command for the Biff pilot
  cover all 16 host selections, discovery, exclusions, proxy compatibility
  and recovery after a failed install (PL-2015). The checker requires native
  inventory, detects unexpected mutations and rejects duplicate JSON keys.
  Cases exercise saved choices across processes, combined proxy minima and
  evidence that an injected fault occurred before rollback.

### Fixed

- The tool enable/disable standard makes `enable` and `disable` turn the
  tool's Claude Code plugin on and off in their own scope (TED-38, TED-39,
  PL-2317): `--scope local` writes `.claude/settings.local.json`, `--scope
  project` writes `.claude/settings.json`, through `claude plugin`. Before, a
  conforming `enable` reported success while the plugin was off, leaving the
  repo with no slash commands or MCP tools. `doctor` reports the plugin state
  (TED-40).

- Keep Typer below 0.29.5. Its changed `TypeDescriptor` constructor prevents
  the installed `punt` executable from starting.

- `punt release run` releases a uv workspace whose root pins its members at
  the release version, such as lux. Phase 3 builds every member
  (`uv build --all-packages`) and the root wheel's `__version__` probe
  resolves the members from that build (`--find-links dist`), so it no
  longer fails looking for unpublished members on PyPI. Only the root's
  wheel is probed. A single-package project builds and probes as before.

- `punt release run` phase 8 installs the published package with the extras
  the project's installer uses, and restores the editable install with them.
  A project declares them in `pyproject.toml` as
  `[tool.punt-kit.release] install-extras = ["call"]`. vox's install.sh
  installs `punt-vox[call]`; the release verified, and left installed, plain
  `punt-vox`, so `vox doctor` failed its microphone check and the developer's
  own `vox` lost its microphone dependency. A declaration that is not a list
  of extras the package defines (names compared per PEP 685) fails the
  phase: uv only warns about a missing extra. No declaration installs no
  extras, as before.

### Changed

- `standards/pr-review.md`: agents call Qodo only through its MCP server,
  `qodo-managed-tools`, never the `qodo` CLI, whose login token keeps
  expiring. The local review is `start-pre-pr-review`; a local or PR finding
  is closed with `pr-review-mark-implemented` or `pr-review-dismiss`;
  `qodo_in(N)` reads `get-pr-review-findings`. Rules, rounds and limits are
  unchanged.

### Removed

- Removed the unused internal `Phase` protocol. The release pipeline continues to run the callables carried by `PhaseStep`.

## [0.21.0] - 2026-12-11

### Added

- The Makefile standard has a `model-check` target and rule 7: fuzz and ProB
  run only under `make model-check`, never through another target or a
  script it calls, and CI runs them only from a workflow started by hand.
  A model check runs too long for the default gate. HOOK-24 in the hooks
  standard now points at `make model-check`. Tests dry-run every Makefile
  target, scan every tracked script, hook and tool, and fail when a workflow
  that a push, pull request or schedule starts names the checker.
- The Python refactoring protocol (PY-RF-1) and the workflow standard define
  a ratchet session, one the oo-ratchet improve guide drives, and require the
  agent running it to write every change itself; the guide's keep-or-revert
  rules and `make check` stand in for an evaluator, and the session never
  blesses a baseline or decides a ratchet regression itself. A test keeps each
  deployed `.claude/rules/` file identical to its `lang-rules/` source.

- `make check` runs `check-layers` and `check-goal` alongside the OO,
  coupling, suppression and design gates. `check-layers` fails on any import
  between rings that the committed layers baseline does not list.
  `check-goal` runs `oo-ratchet goal show`. The layers goal in
  `pyproject.toml` is now `mode = "enforce"` at `allow = 86`, today's count,
  so a new crossing fails `make check`. A test holds that allowance equal to
  the measured count, because `goal show` only warns when an allowance rises.
  `make update-layers` drops retired crossings from the baseline. The Ratchet
  workflow runs layers and goal against the merge base on pull requests. On
  pushes to `main` it runs layers (`--tripwire`), design and goal against the
  pre-push tip, and warns when it has to fall back to `HEAD~1`. Each ratchet
  step runs every gate before failing, so one failure no longer hides the
  others' verdicts.

- `punt repo audit` accepts an `install.sh` that hands the plugin steps to the
  CLI's own `install` command. A line running `"$BINARY" install` (or
  `${BINARY}`, after an optional directory, or the CLI by name) satisfies
  "refreshes marketplace" and "SSH fallback", reported as "delegated to the
  CLI's install command". `echo install`, a comment, a printf,
  `install-hooks`, `uv tool install`, another tool's install (`$SUDO install`,
  `"$PIPX" install`) and a line with `--help`, `-h`, `--dry-run` or
  `--no-plugin` anywhere on it do not count.
  `standards/distribution.md` says the delegated command carries all five
  plugin steps: SSH fallback, marketplace refresh, uninstall before install,
  detect uninstall failure and stdin protection.
- `make model-check` type-checks every `standards/*.tex` Z model with fuzz
  and runs each probcli check its header declares
  (`% model-check: timeout=N expect=pass|goal|invariant ARGS...`).
  `expect=pass` needs every state visited and no error in probcli's error
  summary, so a goal probcli could not parse fails instead of passing.
  `expect=goal` and `expect=invariant` (the `*_buggy.tex` fidelity controls)
  need exactly one error: `goal_found` or `invariant_violation`. Any failure,
  timeout, missing model or missing binary fails the target. Tests require
  every main-model goal and invariant set to have a control that reaches it.
  New controls cover SessionEnd's resource release in the MCP caller-identity
  lifecycle model and the "every finding answered" merge guard in the PR
  review model. `make model-check` is not part of `make check`: no `make
  check` recipe names probcli, fuzz or the runner, and the test suite puts
  failing stand-ins for probcli and fuzz first on `PATH`.

### Security

- `punt enable`, `punt disable` and `punt repo init` no longer write through a
  `CLAUDE.md` or `CLAUDE.local.md` that is a symlink to a file outside its own
  directory. A checkout could link `CLAUDE.md` to, say, `~/.bashrc` and have
  punt rewrite it. Such a link is now refused before any file is written, with
  an error naming its target; control characters in the target are escaped so
  they cannot alter the terminal. A link that stays inside the
  repository, such as `CLAUDE.md -> AGENTS.md`, is still written through and
  kept.
- `punt repo audit` no longer runs the audited repository's Markdown lint by
  default. That lint loads the repository's own markdownlint config and custom
  rules, which can be JavaScript, so auditing an untrusted checkout ran its
  code. The default audit now prints an informational line instead; pass
  `--lint-markdown` to run the lint. When it runs, it uses
  `markdownlint-cli2@0.24.2` rather than whatever version npx fetches that day,
  lints each tracked file by a pattern that matches only that file while the
  repository's markdownlint ignores still apply, and fails the audit naming
  the cause when the lint cannot run (npx missing, a linter crash, a timeout,
  a git error, or a file name the linter cannot be given). Its error count now
  comes from the linter's error lines, so a failing lint no longer reports 0
  errors.
- `punt repo audit` no longer runs a command named in the audited checkout's
  `.git/config`: its git calls turn off `core.fsmonitor`, which a copied
  checkout could set to any program.

### Fixed

- The plugin's `init`, `audit`, `pii` and `reconcile` commands, and their
  `-dev` copies, pass a project path as one single-quoted shell word, with
  the escape for a quote inside it, after `--`, and add a flag only when the
  user passed it. Before, they pasted the raw arguments into the command
  line, so a path with a space reached the CLI as several arguments, and a
  directory named `--fix` turned on the audit's repairs.
- `/punt:init` detects the language with the read-only, local
  `punt status --json` and asks before writing anything. Before, its detection step ran
  `punt repo init --language ""`, which created `docs.yml`, `CLAUDE.md`,
  `.claude/settings.json` and `.gitignore` entries before the language
  question. It now offers Go along with Python, Node and Swift.
- `/punt-dev:reconcile-dev` reads standards and templates from the working
  tree, and `/punt-dev:auto-dev` runs a playbook's `punt` steps from the
  working tree, so both exercise local changes before they are published.
  auto-dev's rule covers judgment steps and failure recovery, not only
  script steps.
- punt-kit's own plugin is back in its development state on main (PL-2006).
  The v0.20.0 release swapped it to the production name `punt` and dropped
  the `-dev` commands, and its post-release step never ran, so a
  `claude --plugin-dir plugin` session saw `punt:*` commands that clash with
  the marketplace install. `plugin.json` names `punt-dev` again, and the
  `audit`, `auto`, `init`, `issue-review`, `pii` and `reconcile` commands
  have their `-dev` variants, carrying the changes their production commands
  gained since. The files were restored by hand, not with
  `scripts/restore-dev-plugin.sh`: that script checks `commands/` out of the
  last pre-release commit and would have reverted four later changes to
  `plugin/`. `punt release run` now refuses to release a plugin that main
  does not hold in its dev state: preflight requires one manifest, a `-dev`
  name and, in a plugin that has `-dev` commands, a twin for every command
  (nested ones included); a plugin with none, such as lux or vox, swaps its
  name only. A resumed phase 4 fetches `origin/main` and refuses an
  already-swapped branch unless main holds that dev state or already is this
  release. Before, phase 4 read the production name as "already swapped" and
  released without a restore to follow. A test keeps the checked-in plugin in
  one whole state, dev or production.
- `punt release run` no longer fails a pull request whose required check
  only starts after other jobs finish (PL-1910). It used to give a required
  check 5 minutes from the start of the wait to appear, so a repo that
  requires a `check` job gated on 4–5-minute test jobs failed every release
  with "none became required within 5 minutes". While any registered check is
  still running, the release now waits and names the running checks. The
  5-minute limit starts at the first poll that sees no check running, so it
  runs a full 5 minutes after the last check finishes. A commit with no
  checks at all (`[skip ci]`) fails after 5 minutes.

  That wait has a 45-minute limit, counted from the first poll that saw
  checks with none required. A check that never finishes (a dead runner, an
  environment awaiting approval, a status stuck pending) fails the release at
  45 minutes, naming the checks still running, instead of after the 2-hour CI
  watch. That message says the checks are still running and to let them
  finish or re-run a stuck one before resuming; it does not blame the
  required-checks configuration. A required check that never runs fails 5 minutes after every other
  check finishes, and at 45 minutes at the latest; the message names the
  limit that ended the wait. A listed required check restarts both limits,
  so a required check that disappears gets a fresh 5 and 45 minutes. A
  required job gated on a test matrix that runs longer than 45 minutes now
  fails the release; split the matrix or require a check that runs sooner.

  The 45-minute limit also bounds a listed required check that stays pending.
  It counts from the first poll that saw the check run pending, and the
  failure names the checks still pending and the limit. Each check run has
  its own limit, keyed by its run id (a status context, which has none, by
  its name): a required check that completes and is re-run (the same name
  back to queued or in progress), or that a new run of the same name
  replaces, starts its 45 minutes again.

- `punt release run` waits for a required check that branch protection or a
  ruleset names but that the pull request does not list yet (PL-1910). GitHub
  lists a required check on a pull request only once it has run, so a release
  whose only listed required check had passed used to proceed while GitHub
  still refused the merge. The release reads the required names from branch
  protection (`required_status_checks.contexts` and `checks[].context`) and
  from each `required_status_checks` rule of the branch's rulesets. When every
  listed required check has passed and a named one is missing, the release
  logs "Waiting for required checks to appear" with the names, and fails after
  45 minutes with a message naming them. A named check counts as present only
  when GitHub marks a listed check of that name required; a same-name check
  from another app than the one the rule pins does not satisfy it. The 45 minutes count from the first
  poll that found a check missing with no listed required check running; a
  required check that runs restarts them.

- `punt release run` fails a required gate that was skipped because a job it
  needs failed (PL-1910). GitHub reports a job declared `needs: [tests]` as
  completed with conclusion `skipped` when the tests fail. On each poll, the
  release fails when a required check concluded `skipped` and a check that
  can explain it concluded `failure`, `timed_out` or `startup_failure`; the
  message names both. A `needs:` job and the job it needs run in one
  execution of one workflow file, so a skipped required check run is
  explained only by check runs of its own workflow run; a failure in another
  workflow, or in another run of the same file (its `push` run beside its
  `pull_request` run), does not fail it. A
  skipped required status context carries no workflow, so any check on the
  commit explains it. GitHub also skips a job whose needed job was cancelled, so a
  `cancelled` check fails a skipped required gate too, unless the same job of
  the same workflow file, a later run, concluded `success` (a
  cancel-in-progress duplicate that a later run superseded). A same-name
  check from another workflow file, even one with the same `name:`, a
  same-name check from another GitHub App (for runs outside Actions, such as
  CodeQL's), a `skipped` or `neutral` run, or an earlier run does not
  supersede it; the later run may belong to another execution of the file.
  The waiter reads each check run's workflow file id, its workflow run id,
  its app id and its own run id for this; a larger run id is a later run, so
  a run cancelled before it started is ordered too. While a run of the same job as a cancelled check has not
  completed (a re-run), the release keeps
  waiting instead of failing, then judges the gate by that run; the re-run
  counts as a pending check, so it fails after 45 minutes. A required check
  skipped beside only other conclusions (`success`, `action_required`,
  `error`, `neutral`, a superseded `cancelled`, or still running) passes as
  skipped by design. On a repository with no branch
  protection or ruleset every check is waited on, so any failed check fails
  the release before this rule applies.

- `punt release run` reads the branch protection and rulesets of the
  branch the release pull request targets (PL-1910). It used to read
  `main`'s whatever the pull request's base, so a resumed release whose pull
  request targets another branch waited for checks only `main` requires.
  The checks query now reads the pull request's `baseRefName`, and the
  first poll that returns it probes that branch's governance.

- `punt release run` reads at most 100 checks per pull request (PL-1910). A
  pull request with more than 100 checks attached now fails, saying the wait
  reads only the first 100, instead of passing on a first page that may not
  hold the required check. A response whose `pageInfo` is not an object with a
  boolean `hasNextPage` (`null`, a list, a missing or non-boolean
  `hasNextPage`) counts as a malformed response: five in a row fail the release instead of polling to
  the 2-hour CI watch.

- `make lint` passes with shellcheck 0.12. `scripts/release-plugin.sh` and
  `scripts/restore-dev-plugin.sh` tested `grep -q` at the end of a pipe under
  `pipefail` (SC2337), which can report a match as a failure. They now feed
  `grep` a here-string or test the command's output directly. Both scripts
  also stop with an error when `git ls-tree` fails (an unborn `HEAD`, a bad
  commit), where they used to read the failure as "no `commands/`":
  `release-plugin.sh` skipped its missing-`commands/` guard, and
  `restore-dev-plugin.sh` restored only `plugin.json`.

- `scripts/release-plugin.sh` writes the prod name into `plugin.json` only
  after every refusal check has passed (PL-1910). A refused run (an unborn
  `HEAD`, a tracked `commands/` deleted from the working tree, a `commands/`
  with no `-dev` commands) used to exit with `plugin.json` already renamed in
  the working tree; it now leaves the file unchanged.

### Changed

- The tool-enable standard requires `--scope project|local` on every tool's
  `enable` and `disable`, with a bare call meaning `local`, so tool
  permissions land in `.claude/settings.local.json`. TED-32 no longer lets a
  tool without `--scope` keep a shared bare `enable`, or take two releases to
  switch, and `punt repo audit` (TED-30) fails a tool without `--scope`.
- The release engine and the permissions audit no longer import the
  adapters they read through. Phases get release metadata and JSON
  documents through the `ReleaseOps` port they already receive
  (`ops.project(info)`, `ops.json(path)`, `ops.json_text(...)`), and the
  release CLI names the implementations (`ReleaseProject`, `JsonFile`).
  `ProjectInfo` moves from `punt_kit.detect` to the domain module
  `punt_kit.detected_project`, and `punt status` passes the detector in.
  Layer violations drop from 86 to 48; the CLI's behavior is unchanged.
- **Breaking:** two Python entry points change. `run_status(detector, path)`
  takes the detector first (pass `punt_kit.detect.detect`). A Python caller
  of `run_release` names the adapters before the call
  (`metadata_reader.use(ReleaseProject)`, `json_format.use(JsonFile)`);
  without them the release stops in preflight, before any phase runs.
- punt-kit pins `punt-oo-ratchet==0.11.1`, whose CLI is noun-verb
  (`oo-ratchet oo check`, not `oo-ratchet oo <src> --check`). The Makefile's
  ratchet targets call the new verbs, and PL-OA-2 names 0.11.1 as the reviewed
  release with the Makefile wiring, seed commands (`rebaseline` now needs
  `--reason`) and scoring commands written for it. The other Python
  lang-rules show the same commands.
- `make design-shadow` is renamed `make check-design`, the name python-oo-ratchet
  uses; its `DESIGN_BASE` ref and verdicts are unchanged. The Ratchet workflow's
  step is now "Design ratchet".
- Upgrade the quality-gate dev dependency from `punt-oo-ratchet==0.9.1` to
  `0.10.0`. A file's count of internal imports may now rise up to its limit
  without failing `make check-coupling`. Every gate refuses a source or
  baseline row outside the repository, or a source path typed in different
  letter case from the disk, instead of passing it unjudged. A malformed
  audit log line stops the gate and names the line. Baseline formats are
  unchanged; the OO baseline records `gh.py`'s improved scores.

- Qodo is the only remote PR reviewer: Bugbot is removed from the PR and
  Review standard (`merge_gate` and its formal model), the workflow and GitHub
  standards, the docs, and the `punt repo init` manual steps.

- Upgrade the quality-gate dev dependency to `punt-oo-ratchet==0.9.1`, which requires openai 3.62 or newer. The
  ratchet state files move from the repository root into
  `.punt-labs/oo-ratchet/` (`oo-baseline.json`, `oo-audit.jsonl`,
  `coupling-baseline.json`, `coupling-audit.jsonl`,
  `suppression-baseline.json`, `suppression-audit.jsonl`), unchanged in
  content. A gate that cannot read all of its input (an unparseable or
  unreadable module, an unlistable directory) now exits 2. A scoped
  `--rebaseline` that would drop rows is refused, `--rebaseline` requires
  `--reason` once a baseline exists, and a baseline is written atomically with
  its audit line.

- `make design-shadow` now runs `oo-ratchet design --base-ref BASE --enforce`
  and takes its exit status as the verdict: 1 for an added gate-capable design
  finding, 2 for a tool or input error. The `tools/design_gate.py` wrapper and
  its JSON verdict mapping are removed; 0.9.0 dropped `--shadow-check`.

- Define test layout by kind (TST-11): align unit and component tests with
  source packages, group other kinds by entry point or user path, and keep
  shared test support out of product code. Map test directories to kinds
  in the project test guide (TST-10).

- Define PR, Nightly and release CI budgets and platform coverage. Permit a
  fail-closed PR aggregate, require matching CI and local secret scans, and
  gate publication on the tested artifact rather than mandatory staging.
  CI policy clauses now trace to Actions implementation rules.

- `punt enable` and `punt disable` now default to personal scope, matching
  ethos, lux and vox rather than staging the default across two releases.
  Use `--scope project` for team changes; existing shared activation stays in
  place. Add explicit guide refresh, project opt-out, effective status,
  CLI-backed slash commands and a fleet-wide enablement audit (DES-047).

- The tool enable/disable standard now has two scopes. `enable --scope project`
  writes the committed marker, guide, `CLAUDE.md` import and
  `.claude/settings.json` grants; the default `--scope local` writes only
  ignored files (`.punt-labs/local/<tool>/`, `CLAUDE.local.md`,
  `.claude/settings.local.json`). Tool-owned imports and permission entries
  go in sorted position, unchanged bytes are never rewritten, guides change
  only on `enable --refresh`, a committed `.punt-labs/<tool>/opt-out` keeps a
  tool off, and "off" is defined for MCP tools, hooks and daemons. The
  standard also adds a gitignore baseline and fleet-wide audit checks; the
  hooks, integration and permissions standards follow (DES-046).
- The tool enable/disable, hooks, integration and permissions standards now
  carry stable clause IDs (`TED`, `HOOK`, `INT`, `PERM`) traced by new rules in
  `lang-rules/python/python-enablement.md`, `lang-rules/python/python-hooks.md`
  and `lang-rules/go/go-enablement.md`; section numbers and their anchors are
  unchanged. Python hook code (non-blocking stdin, the hook dispatcher, the
  import-tax fix) moved from `hooks.md` into the Python rules, per-project
  status tables left the standards, and the integration matrix moved to
  `docs/integration-matrix.md`. Plugin permission writes now insert new rules
  in sorted position (PERM-19), matching TED-25.
- HOOK-6 now has mutation handlers fail closed, as HOOK-16 already required,
  and PERM-27 lets `enable` and `disable` reach MCP as the TED-35 enablement
  tool instead of banning them from MCP outright.
- The `/punt:bead-review` slash command and skill are renamed `/punt:issue-review`
  and now audit a repo's open Linear issues (label `repo:<name>`), proposing
  changes and asking before any write. The `autopilot` playbook now picks,
  claims and closes Linear issues instead of beads.

### Removed

- The makefile, permissions and standards rollout playbooks, the standards
  scoreboard (its totals recounted to 129 checks) and punt-kit's copy of the
  org profile README no longer name the archived repos (dungeon and the five
  langlearn repos).
- Beads support is removed from `punt repo init`, `punt repo audit`,
  `punt status` and the release preflight: init no longer runs `bd init` or
  creates `.beads/`, audit no longer checks for beads and now checks the Linear
  workflow guide import, status shows no bead counts, and `Bash(bd:*)` is no
  longer a baseline permission. Work is tracked in Linear; see
  `.punt-labs/punt/CLAUDE.md`.
- The vendored ethos registry under `.punt-labs/ethos/` (identities, roles,
  talents, teams, and the recorded missions), `.punt-labs/ethos.yaml`, and the
  `mcp__plugin_ethos*` permissions are removed from this repository for now,
  along with the `CLAUDE.md` import of the ethos guide. The six `gstack-*`
  agent files under `.claude/agents/` stay: `docs/WORKFLOW.md` names
  `gstack-qa` as the verification step of the merge gate.

## [0.20.0] - 2026-11-25

### Fixed

- `punt release run` bumps uv workspace members that share the root version
  and updates their matching exact dependency pins before refreshing `uv.lock`.
- Release verification failures, including timeouts, name the resume phase
  in JSON; failed checks are named even in quiet mode.
- Claude Code setup keeps inherited Git command settings such as proxy and
  CA options while replacing command-scoped URL rewrites, including rewrites
  from configuration files included by command settings. Keep conditional
  includes in Git config rather than passing them as command settings.

- Derive the telemetry configuration path from Punt's shared home resolver
  without moving the existing `~/.punt-labs/punt/config.toml` (PL-1450).

- `punt repo scan-pii` no longer reads a JSON escape's letter as the start of an address
  (`\n@pytest.fixture` is not an email; `\u003cnoreply@github.com` stays
  allowlisted), reports each of two glued addresses (`a@x.io-b@y.io`) whole,
  and reports `.local` hostnames with `%`, `+` or multi-label hosts that it
  previously missed. Scanning a long line with no address is now linear, not
  quadratic (PL-906).

- Reconcile release-owned local main commits after a squash merge without
  discarding unrelated commits or dirty worktrees; diagnose unsafe divergence
  with recovery instructions, and preserve pre-reset main in
  `refs/punt-release/main-before-sync` for recovery (PL-885).

- `punt repo init` removes legacy `punt:begin` / `punt:end` sections from
  `CLAUDE.md`, preserving surrounding prose and bare imports. Malformed or
  unterminated markers skip stripping with a warning while still adding missing
  standards references. Prose mentions are ordinary content; Makefile marker
  sections are untouched.

### Added

- Add `punt install` for Claude Code setup, `-h` at every command path,
  and a single JSON result on stdout for each finite command.

- Python release templates and punt-kit's own release workflow now install the
  exact published version from PyPI and smoke-test the installed CLI after
  publication.

- Cross-repo [Testing standard](standards/testing.md) with seven trigger-based
  tiers and traced implementation rules for Python, Go, Pharo, Swift, C and Rust.

- Repository-local ethos check policy: advisory file checks on edit, blocking
  staged checks and ratchets at commit, and the full gate at handoff. Requires
  ethos v5.2.0, containing DES-085 and the Linux stdin-forwarding fix;
  regenerated hooks capture payloads in Bash. See `docs/advisory-checks.md`.

- Pharo logging and telemetry implementation rules: Beacon signals with one
  shared durable logger per image session, private multi-image-safe rotation,
  and privacy-safe OpenTelemetry capture through `opentelemetry-pharo` behind a
  shared facade. The traceability checker requires Pharo coverage of `LOG-*`
  and `TEL-*`.

### Changed

- Separate status rendering and command telemetry from the CLI adapter
  without changing existing commands, output, or telemetry (PL-1519).

- Move checkout actions to `punt repo init`, `punt repo audit`,
  `punt repo scan-pii`, and `punt repo seed`, and releases to
  `punt release run`. The old flat spellings are not supported.

- Staged PII scans read default rules from regular files in the Git index,
  and seeding a Makefile for an unsupported project type fails explicitly.

- The [CLI standard](standards/cli.md) defines approved command maps,
  finite JSON results, remote target selection, and per-command success.
  Stable clauses trace to the Python and Go CLI rules. This does not
  migrate any product's command tree.

- A Nightly workflow runs `make test-nightly` (quarantines, coverage, the
  installed-wheel smoke) on Ubuntu and macOS against `main` and walls the Biff
  team on failure. `biff-notify` is re-rendered from biff's current template,
  so it now passes the relay URL and token and reads its config from the
  default branch.

- Testing tiers follow the testing standard: `TESTING.md` maps each tier and
  test kind and lists deviations (PL-1480). New `make hooks`,
  `test-changed`, `test-push`, `coverage`, `coverage-ci`, `test-quarantine`
  and `test-quarantine-run`; PR CI reports branch coverage. Tests own their
  Git config, so a global `url.insteadOf` rewrite no longer fails them, and
  quarantines need a Linear issue, owner, reason and a deadline within 14 days.

- The release workflow installs the exact candidate wheel in a clean venv and
  runs real `punt repo init`, `punt repo audit` and `punt status` operations before PyPI
  publishes it; after publishing, the same operations run against the PyPI
  package, whose wheel must be byte-identical to the candidate.
  `make smoke-candidate` and a PR job run the candidate check on every change.

- Give the home filesystem standard stable `FS-*` clauses and traced
  Python/Go rules. Default tool-downloaded artifacts to the product cache,
  honor explicit overrides, and declare `beadle` as the namespace for
  `beadle-email` without moving any files. Repository layout, activation
  and telemetry details now link to their governing standards.
- Move the home cutover history out of filesystem policy: the legacy
  `~/.biff/`, `~/.quarry/` and `~/.punt-vox/` paths were replaced by
  `~/.punt-labs/biff/`, `~/.punt-labs/quarry/` and `~/.punt-labs/vox/`,
  respectively.
- Require the design shadow gate in `make check` and PR CI. Reject `would-fail`
  verdicts, tool errors and invalid JSON while preserving the complete report in
  the CI job summary on failure. Accepted `good-deed: trade` verdicts still pass;
  existing ratchets remain unchanged.

## [0.19.0] - 2026-11-22

### Added

- Report-only architecture layers and design diagnostics using
  `punt-oo-ratchet==0.4.0`. `make design-shadow` compares against `origin/main`
  (override `DESIGN_BASE`), `make report` includes a non-failing full design scan,
  and PR CI appends the advisory verdict to its job summary even after a gate
  fails. Neither design report gates `make check` or CI; existing gate policies
  and baselines are unchanged.

- Go logging and telemetry implementation rules with gates for private
  multi-process-safe diagnostics and privacy-safe OpenTelemetry capture.
  The traceability checker requires both Go and Python coverage.

- Switched to `punt-observe==0.1.0` from PyPI; release preflight rejects
  direct-reference dependencies before tagging as a general PyPI-compatibility check.

- Private diagnostics and closed-schema local CLI telemetry through the
  version-pinned shared `punt-observe` package; `PUNT_TELEMETRY=off` disables capture.
  Includes concurrent SQLite safety, strict 5 MiB rotation caps, idle telemetry
  pruning, fork hooks and exit flushing.

- Standards and Rules standard (`standards/standards.md`): standards hold
  language-neutral policy and no status, `lang-rules/<lang>/` holds each
  language's implementation, every clause has a stable ID, and every rule
  cites the clauses it implements and names its gate. `make check-standards`,
  run by `make lint`, fails on duplicate, undefined, retired or uncited IDs.
  It replaces `make check-policy-traceability`. The Markdown rules in
  `lang-rules/markdown/` implement it.

- Language-neutral logging and OpenTelemetry telemetry policies with stable clause
  IDs, private multi-process-safe diagnostics and privacy-safe local SQLite capture;
  separate Python implementation rules and policy-to-rule traceability.

- Python docstring and API reference standards: Google-style public contracts,
  focused comment cleanup, Ruff and pydoclint checks, and mkdocstrings builds.

- SHA-pinned `oo-ratchet` dev dependency, OO/coupling/suppression baselines
  and audit logs, real Makefile gates and per-file `make report`, and CI
  merge-base checks with post-merge tripwires. Python adoption documentation
  now points to the external package instead of embedded tooling.
  The tooling/build/refactoring/design rules and their deployed
  `.claude/rules/` copies use the package CLI too.

- Punt-kit checks public docstrings and Python comments in lint and CI, and
  builds a generated Python API reference from the source.

- `punt enable` / `punt disable` (PL-1037, `tool-enable-disable.md` § 2.10).
  `enable` deposits punt's user guide at `.punt-labs/punt/CLAUDE.md` from the
  packaged template, writes the `enabled` marker, adds
  `@.punt-labs/punt/CLAUDE.md` to the repo `CLAUDE.md`, and adds
  `Skill(punt:*)` to `permissions.allow` with `Skill(punt:auto)` and
  `Skill(punt:reconcile)` in `permissions.ask` in the repo's
  `.claude/settings.json`. `disable` removes those exact rules, the import
  line and the marker, and leaves the guide in place. `Bash(punt:*)` stays the
  `punt init` baseline. Nothing is written to `~/.claude/settings.json`, and
  no `punt-dev` rule is granted. The import and settings writers are ported
  from biff's reference implementation.

- `punt init` adds `*.punt-import.lock` to `.gitignore`, so the sibling lock
  every tool's `enable`/`disable` leaves beside `CLAUDE.md` no longer dirties
  the tree and blocks `punt release`. Re-running `punt init` adds it to an
  already-initialized repo.

- `docs/designs/seed-makefile-go.md` — the design for `punt seed makefile` on
  Go repos (PL-1043). Today the subcommand skips every non-Python repo, so
  the five Go repos carry hand-rolled Makefiles with no managed block. The
  design makes the section registry per-language, adds a `go.mk.j2` block
  (pinned golangci-lint from the checksum-verified release binary per
  `standards/go.md` and PL-964, `go test -race -count=1`, govulncheck in
  `check`, one `go build` per `cmd/` binary), turns the silent skip into an
  explicit error, refuses to write over a target the repo already defines
  with a recipe, and states that a prerequisite-only line such as `check:`
  merges with the block instead. It surveys all five Go Makefiles plus ethos
  and agent-image, reconciles the makefile standard's `go install` template
  with the Go standard's prebuilt-binary rule, gives a per-repo rollout
  procedure, a failure contract, the test list, twelve operator decisions,
  the DES-041 draft, and a three-wave plan.
- `docs/designs/audit-findings-and-examiner.md` — the design for a `Finding`
  type that replaces `punt audit`'s status/label/message tuples (severity,
  rule identity, location, message, remedy, examiner; a versioned JSON form;
  the terminal renderer as one consumer with byte-identical output for
  existing checks) and for `punt audit --standard <name>`, which runs one
  read-only examiner session against one named standard and merges its
  judgment findings into the same report without touching the exit code.
  Covers the hand-off to a non-fixing remediator, the re-audit sign-off, an
  eleven-row failure contract, the test list, fifteen operator decisions
  with recommendations, the DES-040 draft, and a four-wave implementation
  plan with the findings type first.
- `punt audit` checks the `.punt-labs/` layout against
  `standards/punt-labs-dir.md` PLD-11 (`src/punt_kit/audit_layout.py`). Gitignore
  verdicts come from `git check-ignore` probes against the real index, one set
  per tool directory present plus one per PLD-2 compatibility live path, never from a text
  match; the canonical block's text only explains a failed probe. The other
  checks: no tracked local-convention path (boundary-aware, so
  `config.locales.yaml` is never flagged), no gitignored shared path under
  `.punt-labs/<tool>/`, no legacy root sentinel, no tracked § 9.4 live path, no
  stale interim exclude inside the canonical block, and no bare file under
  `.punt-labs/`; sentinels and bare files grade by the § 9 row that names them.
  `src/punt_kit/adoption_table.py` holds the § 9.1–9.4 tables as data, and a
  test parses the standard's Markdown at test time and asserts row-for-row
  equality. The seal-manifest check is not implemented yet.
- `docs/WORKFLOW.md` — punt-kit's instantiation of `standards/workflow.md`:
  the verification (`punt` from the installed wheel; `plugin/` through a
  headless `claude -p --plugin-dir plugin` session; `sh install.sh`;
  `gstack-qa` certifies the commit SHA before the PR opens; human-judged
  exception: none), `verify_exempt`, the
  worker/evaluator table's home, the standing worker contract, the
  architectural units, the two formal classes (the PR review state machine
  and the `punt release` phase sequence), and what each backlog rank means
  here. `CLAUDE.md` now points at it instead of describing the gate itself.
- `src/punt_kit/templates/punt-guide.md` — the tracker doctrine that
  `punt enable` will deposit into every repo as `.punt-labs/punt/CLAUDE.md`
  (the path `standards/tool-enable-disable.md` § 2.10 reserves). It tells an
  agent how to find out whether a repo is migrated to Linear
  (`bd config get linear.pull_label`), that in a migrated repo Linear is the
  tracker of record and beads a read-mostly mirror, and how to plan, write,
  block, defer, and sync without tripping the `bd linear sync` label and
  cursor hazards. Harness-neutral; ships in the wheel, not under `plugin/`.
  The "Plan from Linear" bullet names the installed `bd` build as a
  precondition of the first pull: a punt-labs fork build at or after
  punt-labs/beads#8 (commit `769f8a1`), checked with `bd version` and
  `git merge-base --is-ancestor` in the fork clone, because earlier builds
  write other repos' Linear issues into the shared database as this repo's
  beads.
- `standards/mcp-caller-identity.md` and DES-037 — how an engine learns which
  Claude Code session and agent is calling: each plugin's PreToolUse hook
  stamps `_caller {session_id, agent_id}` on its own tools, the server strips
  it before validation, and an engine holding per-session state owns its
  sessions and issues a handle every session client presents. Based on
  measurements against Claude Code 2.1.309. `architecture.md`, `hooks.md`,
  and `filesystem.md` cross-reference it; `filesystem.md` reserves
  `sessions/`.

### Changed

- Rewrote the repository layout policy as PLD-1 through PLD-12 with Python
  and Go rules, explicit review/audit gates, and stable cross-references.
  Moved punt's compatibility inventory out of policy into its tool reference.
  Corrected Lux's canonical bare file, tracked Ethos summary history, store
  roots, lock ownership, bundles, and the supported local-credential boundary.
- Layout audit accepts canonical lux.md and ethos.yaml without migration
  warnings, rejects ignored canonical files, and cites PLD clause IDs.

- Upgrade `punt-oo-ratchet` to 0.3.0 and audit the OO baseline adoption of
  code-only module sizes and responsibility-class counting (PL-1141).
  Raise the default efferent-coupling policy from 7 to 10 internal modules
  to match the package (PL-1188).

- Repin the OO quality gates to PyPI `punt-oo-ratchet` 0.1.0 and update
  live documentation for the renamed `python-oo-ratchet` source repository
  (PL-1155). The `oo-ratchet` CLI is unchanged.

- `standards/readme.md`: a GUI app with no command line documents itself in a
  required **Using the App** section instead of a Commands table, and the
  Working Backwards badge stage must be `hypothesis`, `validated`, or
  `growth`, matching the `\prfaqstage{}` in `prfaq.tex`.
- README: restructured to the README standard. It adds Quick Start (with what
  the installer does), top-level Commands, Setup, and Documentation sections;
  documents `punt audit --fix` and Go detection in `punt init`; lists
  `standards/ci.md` and the Homebrew formula pattern, drops the dead Sibling
  PPID pattern link, and corrects the GitHub (Qodo and Bugbot, Copilot on
  request) and Makefile (`depot` optional) rows. The Working Backwards stage is
  now `hypothesis` in the badge and `prfaq.tex`. Development setup and quality
  gates moved to the new `CONTRIBUTING.md`, and plugin development notes to
  `docs/development.md`.
- `standards/permissions.md` § 6 and `standards/tool-enable-disable.md`:
  `<tool> enable` allows each surface broadly (`Bash(<cli>:*)`, the MCP
  wildcard, `Skill(<plugin>:*)`) and puts exact `permissions.ask` carve-outs
  on unsafe operations, instead of listing safe subcommands and skills one by
  one. New safe functionality works without a fleet-wide rule update; `ask`
  wins over a broader allow, and carve-outs never use `deny`.

- **Linear is the tracker of record for punt-kit; beads is a scoped local
  mirror.** The 145 active beads are in Linear (team Punt Labs), each
  carrying the `repo:pkit` label and a type label; four open epics are
  Linear projects. `.beads/config.yaml` sets `issue-prefix: pkit` and
  `linear.pull_label: repo:pkit` with the prefix-precedence and by-id-pull
  notes, and `.beads/.gitignore` ignores the Linear sync lock and the pull
  clock. The deposited tracker guide (`.punt-labs/punt/CLAUDE.md`) already
  points at Linear.
- `punt release` now bumps a project's own deployed CI-workflow pins
  (`.github/workflows/*.yml|yaml`, e.g. biff's `biff-notify.yml`) in phase 9
  (post-release), after phase 8 confirms the version is on PyPI — not in phase
  2 alongside the bundled-template pins (`src/**/data`, `plugin/**`). A
  deployed failure notifier runs `uvx --from <pkg>==<pin>`, so a pre-publish
  bump would leave it naming an unpublished version if a release failed between
  the version-bump merge and the publish. Phase 11 verification now asserts
  every own-package pin in the deployed workflows equals the released version,
  so a missed post-publish bump fails at release time rather than going
  unnoticed until the next release. The own-package-only guard (foreign
  `punt-*` pins are never rewritten) is unchanged and now defined once.
- **Standards: `punt-labs-dir.md` and `tool-enable-disable.md` state
  migration rules keyed on what `punt audit` observes in a repo.** The compatibility inventory
  in `docs/repo-layout.md` carries each live-state path and the grading rule (a
  legacy root sentinel, bare file, or gitlink present, or a live path
  git-tracked, grades a warning and keeps its interim exclude; gone,
  nothing); the adoption-status table, dated rulings, and retirement
  history move to the tracker. `.punt-labs/ethos.yaml` is ethos's
  configuration file and a documented exception to the one-subtree rule, not
  a bare-file migration into the `ethos/` subtree. Sealed audit chunks are
  local in every ethos record mode; only a `record: full` publication copy
  lands in the tracked subtree, so a gitlink defers publication, never the
  seal, and the trace-tier migration row and its interim gitignore exclude
  are gone (this repo's `.gitignore` drops the matching line). A
  `punt:begin` / `punt:end` marker section in a repo `CLAUDE.md` is content
  to delete; no entry point is named for the strip.
- **Standards state rules, not conformance status.** A standard says what
  the rule or contract is; which tool conforms, what is planned, what is
  retired, and dated rulings belong to the tracker. `mcp-caller-identity.md`
  § 8 now states each engine's channel contract (the engine process, its
  layer, what carries `_caller`, what the handle keys) in one shape per
  engine, and § 9 keeps only scoping rules. `permissions.md`, `go.md`,
  `architecture.md`, `integration.md`, `git.md`, `distribution.md`,
  `release-requirements.md`, `shell.md`, `plugins.md`, `ci.md`, and
  `filesystem.md` state their rules in the present tense: a `Skill()` value
  is always plugin-scoped; golangci-lint runs the same prebuilt release
  artifact locally and in CI; the ethos commit-msg hook stamps mission
  trailers; a project without `install.ps1` documents the manual Windows
  path in its README; a legacy home dot-directory maps to its
  `~/.punt-labs/<tool>/` target with no status column. `integration.md`
  drops its DRAFT banner.
- `make type` (and so `make check`) type-checks `tools/` with mypy and
  pyright alongside `src/` and `tests/`; a script under `tools/` that fails
  either checker now fails the gate.
- **Standards: baseline permissions and `<tool> enable` sets partition; no shared values.** A permission value lives in exactly one place: the `permissions.md` §3 baseline keeps only rules no `enable` owns (`mcp__github__*`, the generic build tools, `Bash(bd:*)`, `Bash(punt:*)`); every Punt Labs plugin MCP wildcard and every `Skill(<plugin>:<cmd>)` rule moves to the owning tool's `enable` set, and `punt init` never seeds them. §6 principle 3 and `tool-enable-disable.md` §2.8 name that set: the CLI (`Bash(<cli>:*)` when every subcommand is safe unprompted, else the safe subcommands by name; `punt` excepted, whose CLI rule is baseline because `punt init` scaffolds the file), the MCP wildcard (`mcp__plugin_<plugin>_<server>__*` for a plugin-bundled server, or `mcp__<name>__*` for a server the tool registers natively), one `Skill()` per shipped command, and never a `-dev` rule. `disable` removes exactly that set by value-match, which the partition makes safe. The CLI-project table row drops `Bash(<cli-name>:*)` (a tool's own repo gets it through `enable`) and keeps `Bash(<cli-name>-server:*)`.

- `/punt:bead-review` and the `autopilot` playbook refuse to run in a
  Linear-migrated repo (one where `bd config get linear.pull_label` prints
  `repo:<repo>`) and redirect to Linear. Both write beads only; in a
  migrated repo a push sends no labels and a pull replaces each bead's
  label set and re-opens locally closed beads, so every edit they made
  was reverted by the next `bd linear sync` and none of it reached Linear.
  They proceed only on the exact not-set output; any other output (a `bd`
  error, an empty result, an unrecognised label) stops them with the
  output printed, and `bead-review` also stops before calling `bd` when
  its repo argument is empty or has no `.beads/`. The redirect links the
  repo's Linear label filter; `autopilot`'s halt is a shell postcondition
  on the step, so the executor aborts rather than relying on the step's
  prose.
- `standards/workflow.md` — the tracker is the single funnel, not beads.
  Every repo has one tracker of record: Linear where
  `bd config get linear.pull_label` prints a value starting with `repo:`,
  beads otherwise. Beads stays in every repo as the tracker where nothing else is
  and as a read-mostly mirror where Linear is; create, edit, claim, and close
  in the tracker of record, and status reaches beads only after Linear. The
  `bd` command tutorial and all sync mechanics move to the deposited guide
  `.punt-labs/punt/CLAUDE.md`. The Z type `BEAD` and every schema are
  unchanged; comments are reworded. The session-close block no longer lists
  `bd sync`, which does not exist in server mode.

### Fixed

- Bump punt-observe to 0.1.1: diagnostic logs now mask bare bearer
  credentials and home-directory prefixes, and URL query redaction keeps
  prose punctuation.

- `punt enable` and `punt disable` now log configuration changes, no-ops,
  refusals, and partial failures without paths or file contents.

- `make check-standards` no longer fails ordinary headings such as
  `### HTTP-2 transport` in documents without clause or rule IDs; malformed
  ID headings are reported only in documents that already use IDs.

- `CLAUDE.md` fence scanning: a fence line with an info string (```` ```python ````) no longer closes an open block; only a bare same-marker run at least as long as the opener does (CommonMark). Before, a correctly closed example block could make `punt enable` refuse with an unclosed-fence error (PL-1087).

- The root `.gitignore` no longer ignores ethos lock files, live logs,
  temporaries, or `.punt-labs/ethos/.biff` from its repo-specific section;
  `standards/punt-labs-dir.md` PLD-4 and PLD-4 allow only the canonical block and
  the § 9.4 interim excludes under `.punt-labs/`, and ethos writes its locks
  and live logs to the local zone the block already covers. A test asserts
  the repo-specific section carries no `.punt-labs/` pattern in any spelling
  (bare, negated, root-anchored, or `**/`-prefixed). The managed section above
  the marker is the workspace template's and is unchanged.
- `punt audit` printed a finding citing `.gitignore:100:` with an emoji in
  place of `:100:`; the console now disables emoji codes and layout details are
  markup-escaped.
- `install.sh` ends by running `punt doctor`, as `standards/distribution.md`
  requires of an installer and `punt audit` checks; the audit no longer fails
  punt-kit's own installer. A failing doctor is reported with the command to
  rerun instead of being painted over with "is ready!". The binary it verifies
  and runs is the one it just installed: uv's tool bin directory, read from
  `uv tool dir --bin`, goes first on `PATH` before the lookup, so an older
  `punt` earlier on `PATH` is not the one reported or checked.
- `punt audit`'s "install.sh runs doctor" check passes only when the installer
  runs doctor on a command line of its own; a comment or a printf that mentions
  doctor no longer satisfies it.
- `punt init` seeds only the permissions baseline. It no longer writes every
  Punt Labs plugin's MCP wildcard, the `Skill()` rules, or a CLI project's
  own `Bash(<cli>:*)` into `.claude/settings.json`; those belong to each
  tool's `enable` and are removed by its `disable`, which only works when
  init never seeds them. `Bash(<cli>-server:*)` is seeded only when the
  project declares a `<cli>-server` entry point; init never synthesizes the
  suffix, so a CLI without a server gets no rule for a binary that does not
  exist, and audit no longer fails such a repo for lacking one.
  `punt audit` no longer requires those tool-owned entries.
- `standards/plugins.md` gave the dev-plugin MCP tool prefix as `_dev`;
  Claude Code keeps the hyphen (`mcp__plugin_biff-dev_tty__…`), as every
  plugin's matcher already does.
- `standards/architecture.md` cited quarry as keeping each client's selected
  database in its daemon; the selection lives in quarry's MCP client. The
  example is now the lux Hub.

### Removed

- The unused `tomli` compatibility dependency for Python below 3.11. punt-kit
  requires Python 3.13 or later and uses the standard-library `tomllib`.

- `make skills-check` and `make skills-check-fix`, with `tools/skills_check.py`.
  They reconciled the `Skill()` table `punt init` used to seed; that table is
  gone, each plugin's `enable` owns its own `Skill()` rules.

## [0.18.0] - 2026-11-04

### Added

- `punt release` phase 3 now installs each built wheel in an isolated
  environment, imports the package, and fails the release unless its
  `__version__` equals the release version as written or in its canonical
  PEP 440 form (so `1.0.0-rc1` matches `1.0.0rc1`, but `v1.0.0` and `1.0` do
  not), before anything is published. This catches a stale version that a
  static read of `__init__.py` cannot see, such as a `globals()` rebind, a
  PEP 562 `__getattr__`, or a monkeypatched reader. The module must ship in
  the wheel and must not resolve to the standard library or to another
  installed package. A module with no
  `__version__`, or a run resumed past the build step, is listed under the
  end-of-run skips (DES-035). `packaging` is now a runtime dependency.
- `src/punt_kit/templates/pr_agent.toml` — the Qodo review config template
  every repo instantiates as `.pr_agent.toml`: one review at open, no push
  trigger, Highs inline, Mediums in the summary, Lows dropped.
- `.docs/native-harness-plan/` — the research and execution plan for native
  OpenCode (P1) and pi (P2) support across all nine Punt Labs products:
  strategy, shared architecture, roadmap, a 98-package backlog, acceptance
  matrix, and per-product and per-harness audits. Codex support is deferred.
  A plan, not shipped integrations.
- `standards/pr-review-model.tex` and `standards/pr-review-model-bugbot.tex`
  — a Z model of the PR review state in two machines checked separately: the
  review side (markers, Qodo sessions and the outage fallback, findings, fix
  and dismiss rulings, escalations, `merge_gate`) and the Bugbot side (runs,
  re-runs, the fallback window, stuck-run rulings). Both are type-checked
  with fuzz and model-checked with ProB. Removing any of the prose fixes it
  checks yields a ProB counterexample, an invariant violation unless noted.
  A blocked ruled fix that is not escalated again breaks I5. Three variants
  deadlock: the two delta-review guard defects, and the earlier
  blocked-fix prose (no re-escalation, and a fix-ruled finding answered only
  by its fix).
- `punt release` Phase 10e propagates the release to the `homebrew-tap`: when
  the project's Makefile has a `brew-formula` target and
  `../homebrew-tap/Formula/<name>.rb` exists, it runs
  `make brew-formula FORMULA_OUT=../homebrew-tap/Formula/<name>.rb`, files
  `<name>: bump to vX.Y.Z` under the tap's `[Unreleased]`, and merges the
  change through a sibling PR, after checking that the target wrote the
  release version. The tap joins the propagation recovery siblings, and
  preflight checks it only for a project that has the target. Phase 11 reads
  the formula committed on the tap's `origin/main` and fails when it is
  missing, or when its `version` or its archive url (prereleases included) is
  not the release. A tap with no `CHANGELOG.md` is a manual-action skip.
- `punt release` Phase 8 can restart a project's user service. A project
  declares it under `[tool.punt-kit.release.service]` in `pyproject.toml`
  (`systemd` unit and/or `launchd` label). After the PyPI install the phase
  restarts it and fails unless the main PID changed. A declaration the phase
  cannot use, or a manager it cannot query, fails; a declared service the host
  has not loaded is recorded as a manual-action skip. The editable install is
  restored even when the phase fails.

### Fixed

- `punt release` Phase 8 no longer verifies an environment no user gets. When
  the release tag contains `install-constraints.txt` it installs with
  `--constraints` on that file, so the project's locked dependency versions
  apply, and `install-overrides.txt` from the tag with `--overrides`; without
  `install-constraints.txt` it installs unpinned and logs that it did. An
  unresolvable tag or a failing git read fails instead of installing unpinned.
- `punt release` no longer fails the version bump on a computed
  `__version__` that does not name `importlib.metadata` in the same file,
  such as vox's `__version__ = installed_version()`. Phases 2 and 11 now
  classify `__version__` with `ast`, with three outcomes. A plain string
  literal, or a same-module name bound to one, is bumped and checked. A single
  call to a reader imported from another module (`importlib.metadata.version`,
  or a package helper like `installed_version()`), whose arguments are plain
  strings with no digit (a metadata reader may also take an imported name or
  `__name__`), is not bumped, and phase 11 reports it as a passing check.
  Everything else fails the release with the reason instead of shipping a
  stale version. A docstring that mentions `__version__` is no longer mistaken
  for the assignment.

- ethos config resolves layered again so the engineering team, seeded pipelines and the claude leader identity resolve alongside the vendored gstack team

### Security

- Deny the shell commands that print environment variable values: `env` and
  `printenv` in every form, bare `set`, and `export`, `declare`, and
  `typeset` bare or with any flag (`Bash(export -*)` and so on, with no space
  before `*` so attached flags such as `-p` and `-np` match). That is 11 rules, added to
  `standards/permissions.md` §4, to the deny list `punt init` scaffolds and
  `punt audit` enforces, and to punt-kit's own settings. To set a variable
  for one command, use `VAR=value command`. `export VAR=value` and
  `compgen -e` (names only) still work.

### Changed

- `punt release` now fails the bump and the version check, naming the line,
  on a `__version__` it cannot pin, where it used to skip it silently or
  report it as computed. That covers any value that is neither a plain string
  nor one call to an imported reader: a same-module helper function or class,
  `.format()`, `.join()`, `%`, `.decode()`, a subscript or method call on the
  result (`version("x").split("+")[0]`, versioneer's
  `get_versions()["version"]`), a method on an imported value
  (`_v.VERSION.strip()`), a dynamic import, and any argument that is not a
  plain string with no digit (a default like `"1" + ".0"`, `"2"` or `"v2"`).
  It also covers an imported `__version__`, any `from X import *` beside a
  computed value or after a literal's binding,
  a non-metadata call given an imported name ("pin the version there"), more
  than one binding of the name (a later import, a walrus, or the `"0.0.0"`
  fallback python.md forbids), an assignment only inside an `if`/`try` block,
  and a file that does not parse.
- `standards/punt-labs-dir.md` PLD-11: the vendored-subtree seal-manifest fail
  now applies only when the repo tracks any file under
  `.punt-labs/ethos/sessions/` (the ethos trace tier). A repo with nothing
  tracked there, the ethos DES-079 default, passes with a note.
  `.punt-labs/ethos/sessions/` is a new sanctioned interim exclude (§ 6, § 8,
  new § 10 row "ethos (trace tier)") that retires when ethos writes the trace
  tier to `.punt-labs/local/ethos/trace/`.
- `standards/pr-review.md` and `standards/workflow.md`: when a force-push or
  rebase reopens a finding, the leader unresolves its review thread; a finding
  with no review thread (a local or a Qodo summary finding) gets a
  `reopened: <finding> <fix sha>` ledger line.
  The `finding` term counts a reopened finding, so the finding loop and
  `merge_gate` see it.
- PR review adopts the vox-tested model (DES-032, supersedes DES-005's Copilot
  gate). `standards/pr-review.md`: local review (`qodo review` +
  silent-failure-hunter + code-reviewer) before the PR and every fix push;
  Qodo and Bugbot once at open; at most two remote rounds, the second only
  after a High fix; a merge_gate over Qodo and Bugbot rounds.
  `standards/github.md`: Copilot is on request only, with no
  `copilot_code_review` ruleset rule. `standards/workflow.md`: the PR loop
  follows the same gate.
- `standards/pr-review.md` and `standards/workflow.md`: fixes to the PR
  review loop.
  - Bugbot: a failed run gets one `rerun(N)` per round, even after the
    30-minute fallback elapsed. The fallback counts only after that re-run
    and a fresh window. Round 2's "bugbot run" trigger is not a `rerun`.
    A round-1 run that fails after round 2 opens still gets `rerun(1)`,
    and `merge_gate` waits until every round with a failed run has its
    re-run. Each `rerun(N)` posts a ledger line naming its round and the
    failed check run, so GitHub shows which rounds were re-run.
  - A stuck run is ruled "proceed" instead of "cancel" (only the owning app
    can cancel a check run); the ledger names its check-run id and
    `bugbot_open` ignores it. After a "wait" ruling the operator may rule
    "proceed" later without a new escalation.
  - Delta review: a new `delta_head` term stops it re-running on the same
    head while its findings are answered. It runs whenever the head is
    neither `reviewed_head` nor `delta_head`, so an unset `delta_head` or a
    rebase never blocks it. Its range excludes every commit a `delta_base`
    marker reaches, so it never re-covers a commit an earlier delta or Qodo
    review covered on the same history. It also excludes the base branch,
    so with no marker it is the PR's own diff (merge-base..head), never
    every ancestor of the head, and commits merged in from the base branch
    are never in a range. `reviewed_head` takes `delta_head`
    only after that review completed on the head.
  - `reviewed_head` is the commit a Qodo review or the fallback ran on, not
    the head when it completed, and it never moves backward.
  - A finding answered by a fix, escalated or not and whatever its source,
    is answered only once its fix commit is on the head and passed local
    review. A ruled fix whose local review is blocked is escalated again,
    and the latest ruling governs. A ruling's ledger entry closes the
    escalation, not the finding.
  - A blocked local review also escalates the block itself, naming the fix
    commit and its cause; the other findings wait for that ruling. The
    finding loop skips a finding in a diff whose block escalation is open.
    The operator rules "retry" (the fix is reworked and passes local review
    before any push) or "drop" (the fix commit is discarded unpushed and its
    findings return unanswered); either ruling's ledger entry closes the
    escalation. After "drop" the next local review starts fresh, not
    resumed, so the dropped fix's local Qodo closures carry no weight.
  - `mark-implemented` records the fix sha. After a force-push or rebase, a
    finding answered by a fix, from any source, reopens only if that fix's
    change left the branch, not because commit ids changed. A Qodo finding
    is answered again by a ledger line with its Qodo id and a new fix sha,
    any other by a new fix commit, under the same fix rule. A reopened
    finding does not keep its answer as a repeat.
  - The leader posts "demo confirmed" once the demo passes on the head, and
    waits for the operator only on user-facing behavior a human must judge.
- `standards/workflow.md`: consult the design decision log before **any**
  design proposal, including an informal naming, UX, or architecture
  suggestion to the operator. Look up ADRs by topic across every decision
  log (`DESIGN*.md`, any prefix such as `DES-` or `INS-`), read the matches
  in full, and cite them. A proposal on a topic the log covers that cites
  none is returned. `patterns/design-decision-log.md` carries the same
  lookup.
- `standards/workflow.md`: the no-mission exception for review fixes covers
  mechanical fixes only. A fix that changes a design (new classes, moved
  responsibilities, a ratchet regression) is a mission with an evaluator.
- `standards/workflow.md`: a standing worker contract that every
  implementation mission carries verbatim. It states the goal as design
  rather than metric targets, lists forbidden operations, requires stopping
  on any ratchet regression, and requires saved gate output as evidence. The
  standard carries the reference text. A repo with a `docs/WORKFLOW.md` keeps
  its contract there; a repo without one carries the standard's block. The
  standard's `Updated` date is 2026-10-26.

## [0.17.6] - 2026-10-26

### Fixed

- **`/punt:bead-review` really no longer appears twice.** The 0.17.5 attempt (`disable-model-invocation: true` on the skill) did not remove the duplicate — that flag governs whether Claude auto-invokes the skill, not slash-menu visibility. The actual cause is shipping both a `bead-review` command and a same-named `bead-review` skill; per the Claude Code skills docs, `user-invocable: false` on the skill hides it from the user slash menu, leaving the command as the single `/punt:bead-review`. The command reads the skill file directly, so behavior is unchanged.
- **`/punt:auto` no longer appears twice.** The `auto` skill had the same command+skill pairing and now carries `user-invocable: false` too; `/punt:auto` loads the skill by path, so behavior is unchanged. `auto` and `bead-review` are the only command+skill pairs.
- **`punt release` no longer ships an empty or wrong release.** `CHANGELOG.md` is now parsed as CommonMark (via `markdown-it-py`), and:
  - preflight rejects an `[Unreleased]` section with no entries — blank lines, headings, HTML comments, link definitions, and `---` separators are not entries (an empty section used to capture the next release's notes and pass);
  - preflight fails, naming the line, when a code fence or HTML block never closes (it would otherwise pull older releases into the new notes) — fence closure follows CommonMark (an indented or blockquoted ```` ``` ```` does not close a top-level fence), and an HTML comment ends at `--!>` as well as `-->`, as browsers render it;
  - a `## [x.y.z]` inside a code block or comment is not a release, and a non-version `##` heading ends the current `###` subsection;
  - re-running Phase 2 (e.g. `--resume-from bump`) no longer stamps the version twice; an undated duplicate `## [x.y.z]` or a missing `[Unreleased]` fails Phase 2;
  - Phase 7 fails instead of publishing a GitHub release with empty or placeholder notes;
  - Phase 2 fails instead of reporting success when a present version field (`pyproject.toml`, `__version__`, `install.sh` `VERSION`) is not rewritten — `VERSION` is recognized single-quoted, indented, or with `readonly`/`export`/`local`/`declare`/`typeset`, a `FOO_VERSION=` line is not mistaken for it, and a computed value (`"$(…)"`, `"${…}"`, a backtick, or a quoted string continued by `$SUFFIX` or a glued `#`) fails instead of being overwritten; every plain assignment — quoted or an unquoted literal like `VERSION=0.0.9`, which stays unquoted — is rewritten and Phase 11 checks every one (also for the `install.sh` that install-all.sh pins), an empty reset (`VERSION=""`) is left alone (an `install.sh` with only resets is skipped with a warning), lines inside a here-document body are never read or rewritten, and Phase 2 warns, labelling each line (rewritten, computed, empty reset, `local`), when `install.sh` assigns `VERSION` more than once or a later assignment computes it — and Phase 11 reports a version it cannot parse instead of skipping the check, and reads `pyproject.toml`'s `[project].version`, not the first `version =` line (a `[tool.*]` table no longer fools it).
- **Every release failure is shown, with how to finish.** `punt release` prints `Error: <message>` for every failure, including an unreadable or malformed file found during detection or a version check (these used to print nothing). An operational failure — a missing tool, a permission error, a failed command, a timeout — is one line with its exception type, in any phase, and a failed command's line carries the end of its stderr (or output), with credentials in URLs (`user:token@`, scp-style `token@host:`) stripped from the whole line, argv included — and from the command shown when one times out, and from every status and error message the release prints; bracketed text such as git's `[remote rejected]` is shown as written instead of being swallowed as markup; a bug prints its traceback once, and inside a Phase 9/10 worker it keeps its exception type in the recap. The recap lists recorded skips and failures, each failure once, names the phase where the failure actually happened, and gives the `--resume-from` hint, then exits 1. A failure before any phase ran says so instead of "phase 0 (unknown)". An error in flight when you interrupt the release (Ctrl-C), including failures that a concurrent Phase 9/10 step had already hit when the interrupt arrived, is shown once before the interrupt report instead of being lost.
- **Version suggestion follows what the changelog actually says.** An `[Unreleased]` with no entries suggests no bump, and a bare `### Added` heading with no entries no longer forces a minor bump; a non-`MAJOR.MINOR.PATCH` current version fails clearly. A breaking change is an entry under `### Changed` that *starts* with a bold `**Breaking**` / `**BREAKING**` marker or the word, or a `### Changed (BREAKING)` heading — the convention the Punt Labs repos already use — so `- Non-breaking tweak` or a mid-sentence `**breaking**` no longer forces a major release.
- **Rewritten files keep their encoding.** Every file `punt release` rewrites (CHANGELOG, `pyproject.toml`, `__init__.py`, `install.sh`, `plugin.json`, template pins, README, install-all, profile, marketplace, website data) keeps its line endings, BOM, final newline, and non-ASCII text. A BOM'd `plugin.json`, `package.json`, `settings.json`, or `pyproject.toml` is read correctly by `punt release`, `punt audit`, `punt init`, `punt pii`, and project detection; an unreadable or malformed one is reported by file name and reason instead of a traceback or a silently skipped check.
- **`punt init` never damages existing files.** It reads and validates every input before writing anything — `settings.json`, every plugin manifest it uses, `CLAUDE.md`, `.gitignore`, and the existing workflows it may merge (an unrelated workflow file no longer blocks it) — so an unreadable `settings.json` fails cleanly instead of being overwritten with only the permissions block. A failed `bd init` is reported as soon as it happens, as one redacted line with the end of its error output, and makes `punt init` exit 1 after its other steps complete (it used to exit 0); a hung `bd init` times out after 120s instead of hanging `punt init`; a failure that left a partial `.beads/` says to remove it before retrying. Paths, names, and file text containing brackets no longer crash `punt init` or vanish from its output. A BOM'd workflow identical to the template is no longer reported as different. It appends missing `[tool.*]` tables to `pyproject.toml` as text — keeping comments, line endings, and BOM — and prints the tables to add when it cannot do so safely; `CLAUDE.md` and `.gitignore` edits keep their line endings.
- **Install-SHA pins can no longer go stale silently.** The release's writers and Phase 11's verifier share one rule per pin kind. README and website `install.sh` URLs: case-insensitive owner/repo, SHA or release-tag pins, no userinfo or port; after rewriting, the README is re-checked and every pin that could not be updated is warned about by URL, and Phase 11 fails a leftover tag pin. install-all.sh and profile pins: one shared SHA pattern for writer and verifier, and Phase 11 checks every pin line, not just the first. Every writer decides whether a pin is current the same way Phase 11 does — by resolving it to a commit — so a prefix collision is rewritten and a full-length current pin is left alone. `install.sh.bak`-style URLs are not install pins. A marketplace or website entry is claimed by its name/id, or by a source URL that parses to the project's own owner/repo; a URL for a same-named repo under another owner does not claim it. A project with no `install.sh` (a marketplace-only plugin) still gets its website version updated instead of failing on the missing installer.
- **`punt release --dry-run` shows the real README pin change.** It computes the actual install SHA and prints the rewrite and commit/merge preview only when the README would change; otherwise it says the README already pins the current SHA, or warns about each pin it cannot rewrite.
- **GitHub remote problems are reported, never silently skipped.** Trailing-slash, `.git/`, and scp-style remotes (any user, any host case) resolve to a clean `owner/repo`. A malformed remote or a failed lookup fails with the reason; a project with no GitHub remote records a skip for each propagation and verification it cannot do, and a missing install-all or website entry, a missing profile README, or a profile with no install-all SHA reference is recorded as a manual action instead of an info line or nothing. Phase 11 reports one `GitHub remote` check instead of misleading README and website failures. The README pin no longer guesses `punt-labs/<directory>`.
- **Merge and CI-wait robustness.** Review-thread resolution paginates past 50 threads, tolerates `null` fields, and warns — with the PR number and `gh`'s error — when it cannot fetch or resolve threads, instead of continuing silently or printing a green partial result; the CI check wait gives up after five consecutive malformed responses instead of retrying for two hours.
- **A sibling repo's modified `.beads/` file no longer blocks propagation**, and a sibling on a detached HEAD says so.
- **Git hook-firing commands get the 600s hook budget.** `gh pr merge --delete-branch` ran local git (and the bd hooks) on the 60s default. The release's single process-spawn point now classifies each command — git verbs that can run a hook, gh commands that run local git, `env`/`sh -c`/`.sh` wrappers — and applies the hook timeout as a floor. This also raises `git fetch`/`push`/`pull` from 300s to 600s. Read-only git run directly (`log`, `rev-parse`, `branch --show-current`, `tag -l` without a pattern, `remote get-url`, …) keeps the 60s budget; any wrapped git command is conservatively given the hook budget; longer timeouts are kept. A hung `doctor` check of the freshly published CLI (Phase 8) warns instead of aborting.
- **`punt audit` reports accurately and never prints credentials.** An unreadable file becomes one FAIL finding naming it, and every other finding still prints (it used to crash and print none); `punt seed` names an unreadable Makefile and exits 1. A remote that is not a GitHub owner/repo, a missing `git`, git refusing the directory, and a failed `git remote get-url` each get their own message; credentials in the origin URL (userinfo, scp-style user, query string) are stripped before it is shown. The Dependabot and ruleset checks report a permissions or network error as `could not check: <reason>` rather than as a compliance failure, and only an active ruleset counts as branch protection (a disabled or evaluate-only ruleset fails, naming its state). README install-URL checks are case-insensitive, so an uppercase host or `INSTALL.SH` is no longer skipped.

### Changed

- **Permission standards are repo-level only.** `permissions.md`, `plugins.md`, `hooks.md`, and `distribution.md` no longer tell installers or SessionStart hooks to write `~/.claude/settings.json`. Every rule, MCP tool wildcards included, goes in the repo's `.claude/settings.json` via `<tool> enable` and comes out via `<tool> disable`. The legacy global-cleanup section and the backup requirement are removed, and the reference permissions script refuses a malformed settings file instead of replacing it.
- **`punt-kit` now depends on `markdown-it-py`** (CommonMark parsing of `CHANGELOG.md`).

## [0.17.5] - 2026-09-20

### Fixed

- **`/punt:bead-review` no longer appears twice.** The `bead-review` skill lacked `disable-model-invocation: true`, so it surfaced as a slash entry alongside the command that invokes it — two `/punt:bead-review` with different help strings. Added the flag (mirroring the `auto` skill) so the command is the single entry point. `auto` was the only other command+skill pair and already had the flag.

### Removed

- **`/punt:claude2cursor` and `/punt-dev:claude2cursor-dev`.** The Cursor-conversion command is removed again, reaffirming DES-021 — it had drifted back in via #327 without an ADR superseding that ruling. Only the two command prompts and their README dev-table entry referenced it (no Python code, tests, or `punt init` Skill permission). The `.cursor/` gitignore entry stays: it guards local Cursor *editor* state, which DES-021 deliberately kept.

## [0.17.4] - 2026-09-19

### Fixed

- **Development commands preserve the target repository.** CLI wrappers use quoted `uv run --project` paths, audit/init follow-ups point to the dev reconciliation command, and `bead-review-dev` completes the command pairs. The README now documents every development command.
- **Post-release restoration keeps the latest development commands.** The restore script now includes command-only commits when selecting the pre-release snapshot, preventing new commands and fixes from reverting to the last manifest edit.

## [0.17.3] - 2026-09-19

### Added

- **Repository agent definitions are refreshed, with three dedicated review agents.** Adds code-quality, silent-failure, and invariant-completeness reviewers; fixes generated YAML descriptions so all profiles parse correctly.

- **`tests/test_release_resume_sweep.py` ships Wave 5 — the final wave — of the release-engine failure-path harness (pkit-f85t): the exhaustive `--resume-from` sweep (matrix row 53, defect #7).** One parametrized test, eleven cases, one per resume point: each case drives `run_release` FRESH against a fully scripted release — real git repos for every git question, `FaultRule` responses for every `gh`/`uv`/PyPI boundary, and a small stateful `_GithubSim` (installed behind `FaultInjectingOps`'s explicit passthrough allowlist, deny-by-default intact) for the few commands whose outcome depends on run-time state: `gh pr create/view/list` (PR numbers and OPEN→MERGED lifecycle), `gh pr merge --squash` (emulated as a real local squash commit, so the tag's commit, pyproject on main, and every Phase 11 check are genuine git state), `gh run list` (the run's `headSha` must equal the commit the tag actually points at, unknowable before the run starts), and `uv build` (Phase 3 requires real artifacts in `dist/`). The stop is injected on one of the stopped phase's own commands, per the design's corrected two-path interrupt model: main-thread phases get a `KeyboardInterrupt` subclass whose construction also sets `release._interrupted` — the signal handler's exact atomic set-and-raise — while the two concurrent-pair phases (9/10) get a raised `ReleaseError`, because a real signal's `KeyboardInterrupt` is never delivered to a pool worker. Each case asserts the incomplete-release report names the stopped phase and the exact `--resume-from` string (for a mid-pair stop that is `post-release`, the engine's deliberate pair-entry credit; the `propagate` case then proves the operator's narrower `--resume-from propagate` also completes), that the tag — the run's first irreversible artifact — exists iff the stop came after Phase 5, and that the resume run completes cleanly to the same end state a never-stopped release produces (tag at main HEAD, versions stamped and merged, website sibling propagated, both repos back on clean `main`). Post-stop states are never hand-built: every one is the genuine artifact of the fresh run. All eleven cases run in under 4s combined; zero network.
- **`tests/test_release.py` ships Wave 4 of the release-engine failure-path harness (pkit-f85t): the eleven thin-phase matrix-row tests §5's delivery plan names.** Phases 3, 5, 7, and 8 previously had zero isolated failure-path tests at all; this wave closes that gap directly against the merged `FaultInjectingOps`/`FaultRule` harness, with zero real waits — a `TimeoutExpired` fault stands in for every hang, never a real `time.sleep`. Row 3: a non-zero `git fetch origin` during preflight. Row 6: a genuine hang (not just a failure) at the quality-gate call site, diagnosed end-to-end through `run_release` rather than left to traceback. Row 12: `uv build` failing. Row 13: a rejected plugin-swap commit — via a *real* pre-commit hook and the real `release-plugin.sh`, not fault injection at the `ops.run` boundary, so the test genuinely reaches the staged-but-uncommitted partial state and proves a clean retry lands a production-shaped commit (name swapped, dev command removed) before reaching merge. Row 20: the tag-push failure moment itself, isolated from Wave 2's resume-focused coverage of the same underlying state. Row 29: `gh release create` failing. Row 31: a non-zero first attempt followed by a genuine `TimeoutExpired` on the second in Phase 8's 10-attempt PyPI install retry loop (with the loop's own `time.sleep` patched to a no-op so the second attempt runs for real without the genuine 30s wait) — proving the gap holds past attempt 1, distinct from Phase 11's differently-shaped resolve check. Row 32: a rejected restore commit, retried cleanly. Row 52: a CLI-only project (install.sh present, no plugin.json at all) driven through every applicable Phase 11 check, proving the plugin.json/marketplace checks correctly don't run for that shape rather than merely implying it. Row 54: a `TimeoutExpired` at a call site that passes no explicit `timeout=` at all, pinning the diagnosis to the genuine `DEFAULT_RUN=60` fallback rather than a named budget. Row 55: a Go quality-gate failure parallel to the existing Python one.
- **`tests/test_release.py` ships pkit-f85t.7's per-site harness scenarios for the twenty-four individual `ops.run` call sites the diagnosed-`check=False` sweep converts across three passes (see Fixed, below).** Total added wall-clock across all thirty-one new tests in this wave (the eleven matrix-row tests plus twenty pkit-f85t.7 sweep-scenario tests): under 2s.
- **`tests/test_release.py` ships Wave 3 of the release-engine failure-path harness (pkit-f85t): the SIGINT/concurrency scenarios.** Two failure modes the design's matrix flagged as untested-live now have direct reproductions. (1) The DES-029 join mechanism itself: a Phase 10 website-propagator worker held genuinely mid-iteration in `RequiredChecksWaiter.wait`'s poll loop against a pending-forever required-checks fake — three unarmed pending polls prove the loop is really iterating, then a `times=None` pending rule armed with `interrupt_after(release._interrupted)` fires the interrupt from inside the loop, exactly where a real Ctrl-C's event lands for a worker thread that never receives the signal. Join promptness is asserted with a bounded `future.result(timeout=10)` around `_phase10_propagate` (the task can only finish after Phase 10's own `ThreadPoolExecutor.__exit__` joins the interrupted worker), the fake is never released early (exact rule-consumption counts asserted), and `gh.CI_WATCH` is shrunk to seconds so a regressed interrupt check fails the test in ~30s instead of hanging it — mutation-verified by disabling the `interrupted.is_set()` check. A second test drives the identical live-worker scenario through `run_release --resume-from propagate` on the main thread (the incident's real topology) and asserts the incomplete-release report: stopped in phase 10 (propagate), the not-confirmed-landed list, the exact `--resume-from` hint, and an end-to-end elapsed bound. (2) SIGINT mid-propagation with sibling mid-write residue: the propagator's own `projects.json` write creates the exact v0.14.0 owned-file residue *after* Phase 10's entry auto-recovery has already run, the dirty-check rule arms the interrupt event, and the branch-creation checkout dies with `TimeoutExpired`; a delegating spy proves the interrupt path specifically — `_reset_propagation_siblings(fail_on_error=False)` from `run_release`'s cleanup, with the residue on disk at call time — restores the file byte-identical to HEAD and leaves the sibling clean, distinct from the already-covered next-run recovery. Only merged harness primitives (`FaultRule`, `FaultInjectingOps`, `interrupt_after`, `from_fixture`) and Wave 1 fixtures are used; zero `src/` changes; 0.31s total added wall-clock.
- **`tests/fixtures/gh/` and `tools/record_gh_fixtures.py` ship Wave 1 of the release-engine failure-path harness (pkit-f85t).** `tools/record_gh_fixtures.py` is a manual, never-in-CI recorder: `ReadOnlyGhRunner` refuses any command outside a fixed argv-prefix allowlist before `subprocess.run` is ever reached, and additionally refuses a mutating `--method`/`-X` flag or a GraphQL `mutation` operation on `gh api` calls — whose endpoint is one combined argv token a prefix alone cannot police. `GhTargetDiscovery` finds a live OPEN/MERGED/CLOSED PR and the latest `release.yml` run via read-only listing calls; `GhRecordingPlan` builds the full read/write-collaborator command inventory from those targets with zero execution (so the whole inventory is assertable against the allowlist offline); `GhFixtureRecorder` runs it live and writes each response as an explicit envelope (`returncode`/`stdout`/`stderr` plus a `_meta` stamp) through `GhSanitizer` (GitHub-token and email redaction, plus a recursive JSON identity-field scrub for any future addition to the recording table). 15 of the resulting 29 fixtures in `tests/fixtures/gh/` are recorded live against `punt-labs/punt-kit`, including `gh run watch --exit-status` (Phase 6's post-selection watch call, part of the design's full recording inventory even though no contract test parses its non-JSON, `capture=False` output); the remaining 14 — PR/release-create and PR-merge mutation outcomes, required-check states no live poll happened to catch (pending, failed, null rollup), and a genuine SUCCESS/NEUTRAL conclusion mix (an earlier live source for this shape was an actively-updated PR whose churning CI state invalidated the fixture's own name across two different recording passes) — are hand-authored and marked `hand_authored: true` in `_meta`, per the design's read-only recording invariant (§2b). `ReadOnlyGhRunner`'s read-only check is structural, not spelling-based: any short-flag argv token containing `X`/`f`/`F` anywhere is refused outright, because `gh`'s pflag parser bundles short flags POSIX-style — `-ifx=1` sends the same mutating request as `-i -f x=1`, live-verified against a real GitHub endpoint, and no per-spelling enumeration (three rounds of it: split, equals-form, attached-form, repeated/dual-spelled, `key=@file`) can see a sensitive flag bundled behind an unrelated one. The tool's own recording table uses only the long-form flags (`--method`/`--field`/`--raw-field`), which never bundle; `--method`/`--field`/`--raw-field`/`--input` are each still checked for their own equals-form, repeated-occurrence-last-wins, and `key=@file` bypasses. `tests/test_gh_fixture_contracts.py` drives the real production collaborators (`GithubRepo`, `RequiredChecksWaiter`, `TagRunSelector`, `PrMerger`, `PrThreadResolver`, `CiRunWatch`) against each fixture via `FaultInjectingOps` and asserts on what that code actually extracts — not a hand-maintained mirror of `gh`'s shapes — plus a CI-safe, offline version-stamp gate asserting every fixture carries a `gh_version`/`recorded_at` stamp and every non-hand-authored one carries a replayable `_meta.command`. `tools/record_gh_fixtures.py --check` is the separate, non-CI live-drift detector (§2b step 4): it re-runs each recorded fixture's stored command and diffs the live response's structural JSON shape against what is committed. `FaultRule.from_fixture` (Wave 0) is now exercised against the real committed library, not only an inline test fixture. Zero `src/` changes. `tests/test_record_gh_fixtures.py` covers the recorder itself — every documented shape accepted, every mutating shape refused (including the `-X`/`--method` and GraphQL-mutation escape hatches `gh api` alone would otherwise leave open), a real dispatch proven unreachable for a refused command, the sanitizer's token/email/identity redaction, and the drift checker's shape-match, shape-drift, and success/failure-disagreement paths.
- **`standards/python.md` gains a Surface Parity Testing section.** Documents the test pattern that keeps multi-surface tools honest — one shared fixture driving both the MCP tool and the CLI, verb-set equality asserted first, parsed payloads compared field for field, renamed fields named in constants rather than silently tolerated, and on-disk state asserted alongside payloads. Reference implementation: vox's `tests/test_switches_surface_parity.py` and `tests/test_music_surface_parity.py`.
- **Vox and beadle are enabled for this repo.** Commits the `.punt-labs/vox/` and `.punt-labs/beadle/` enablement markers and deposited agent guides, the corresponding `CLAUDE.md` `@`-imports (vox and beadle — no ethos import, since `.punt-labs/ethos/` is deliberately not committed here), and a `Bash(vox:*)` permission in `.claude/settings.json`. (`.punt-labs/vox/vox.md` was initially untracked here; that was reversed by operator ruling — see the Fixed entry below.)
- **`tests/harness/` ships Wave 0 of the release-engine failure-path harness (pkit-f85t).** `FaultRule` (argv-prefix match against `Path(argv[0]).name`, `skip`/`times`-bounded or unlimited consumption, a scripted `CompletedProcess` response or raised exception, `interrupt_after(event)` to fire a rule-anchored interrupt on match completion, and `from_fixture(name)` to load a recorded `gh` envelope as a response) and `FaultInjectingOps` (a `ReleaseOps` double delegating unmatched `git` calls to a real `_run`, deny-by-default — `AssertionError` — for any other unmatched or non-passthrough-covered command, with an internal lock making the routing table's match-and-consume safe under a real `ThreadPoolExecutor`) per `docs/design-release-failure-harness.md` §2a/§2c. Ships with 28 unit tests covering the primitives themselves — including a deterministic lock-acquisition test added after round-1 review showed the original `ThreadPoolExecutor` stress test alone couldn't distinguish "the lock works" from "the critical section is too short for the GIL to ever preempt inside it," a fix so `interrupt_after` never fires when its anchored rule raises rather than returns, and constructor rejection of an empty `match`/`passthrough` prefix or empty executable name — zero migration of `tests/test_release.py`, zero `src/` changes. Wave 0 is deliberately scoped to the primitives alone so they get scrutinized before anything depends on them.
- **`docs/design-release-failure-harness.md` designs the release-engine failure-path test harness.** ACCEPTED design for `pkit-f85t`'s remaining shared deliverable: a `FaultInjectingOps` fault-injection double layered on the existing `ReleaseOps` seam, a read-only recorded-`gh`-fixture contract-test library to catch CLI drift, and two rule-anchored interrupt primitives (a raised-`KeyboardInterrupt` rule for every synchronous phase, an event-polling `interrupt_after` for the one worker-thread poll loop DES-029 actually hit) — plus a 62-row fault-injection coverage matrix and an 8-item known-defect inventory (including a newly-identified P0 in Phase 5's tag-then-push resume ordering) sequenced into six incremental delivery waves. No source changes in this PR — the design lands first per the org's design-then-implement workflow.
- **`standards/punt-labs-dir.md`, `standards/tool-enable-disable.md`, `standards/filesystem.md`, and `standards/distribution.md` codify two operator rulings on per-repo config location, 2026-09-10.** Ruling 1: every per-repo path for a Punt Labs tool lives under `.punt-labs/` — shared, committed state in the tool root (`.punt-labs/<tool>/`), machine-local live state in the local zone (`.punt-labs/local/<tool>/`) — and no repo-root sentinel survives outside `.punt-labs/` in any form (`.beads/` is an explicit, named exception — an org-external tool with its own independent root convention, not a Punt Labs tool subject to this rule). A fleet survey (30+ repos) found three attested legacy shapes, not the one form the standard previously named: a settings dotfile (`.biff`, `.quarry.toml`), a config-bearing root directory (`.vox/config.md`, `.lux/config.md` — both carry live settings, not "pure presence" as an earlier draft assumed, though only vox's is daemon-rewritten; lux's `display` is enable/disable-managed), and a root-level runtime-state directory (the bare `.ethos/` directory holding `missions.jsonl`, tracked in every surveyed ethos-adopting repo — distinct from the pre-existing `.punt-labs/ethos/missions.jsonl` sealed-chunk destination, unaffected by this change). `punt-labs-dir.md` PLD-1, PLD-10 and PLD-11 name and grade all three; `tool-enable-disable.md`/`filesystem.md`/`distribution.md` now cross-reference that table instead of restating (or, for `distribution.md`'s prior "use a dotfile at the git root" line, contradicting) the legacy shape. Ruling 2, on the standing question of what git status a file rewritten after deposit should have inside `.punt-labs/<tool>/`: "*local* is the flag that something should not be in git. If it is not in *local*, that means I designed it to be in git." Git status inside the tool root is naming-determined and naming-determined only (`punt-labs-dir.md` PLD-4) — a file like `vox.md`, rewritten continuously by a daemon, or `lux`'s `config.md`, rewritten by `enable`/`disable` themselves, is ordinary tracked Config-zone content either way, not a separate gitignored zone. A continuously-rewritten file legitimately shows `modified` in an active checkout by design, and the release engine's accommodation for that (stash around the clean-tree check) is tracked separately as `pkit-f85t.9`. `punt-labs-dir.md` PLD-11 gains the audit check this implies — a **gitignored** non-local-convention path under `.punt-labs/<tool>/` is the violation, not a tracked one — with implementation tracked as `pkit-6h9l`.

### Removed

- **Dropped the deprecated `Skill(biff:poll)` entry from `STANDARD_SKILL_PERMISSIONS`.** biff folded `/biff:poll` into `/biff:read` (biff #414) and removed the standalone command (biff #420 / biff-ue2); `Skill(biff:read)` already covers polling, so the permission list carried a rule for a skill the biff plugin no longer ships. With the updated biff plugin installed, the stale entry would have shown up as an unusable permission in `punt init`/`punt audit`/`make skills-check`. This change coordinates with the biff-side removal — it should land before or alongside biff's next plugin release so the released biff plugin and punt-kit's standard permission set stay in agreement.

### Fixed

- **Phase 1's clean-tree preflight now names the exact `git stash` command when the only dirty paths are daemon-mutable settings files (e.g. `.punt-labs/vox/vox.md`), instead of the generic dirty-tree dump.** Per standards/punt-labs-dir.md PLD-7, a running vox daemon continuously rewrites `.punt-labs/vox/vox.md` (a tracked Config-zone file, by design), so a repo with an active vox session routinely shows it `modified` at release time. The gate still fails the release — no auto-stash yet, tracked as a possible follow-up — but when `_DAEMON_MUTABLE_PATHS` (currently just `vox.md`; a small, explicit allowlist rather than a path-shape heuristic, since `lux`'s otherwise-identical-looking `.punt-labs/lux/config.md` is *not* daemon-rewritten) accounts for every dirty path, the message names `git stash push -- <paths>` and the post-release `git stash pop --index` step directly, also noting that a deliberate settings change should be committed instead of stashed and that a still-running vox session can rewrite the file again before the next check. Mixed dirt (a daemon file plus anything else) keeps the original "Working tree is not clean" shape but still lists which paths are daemon-mutable, and an untracked file present alongside daemon-only dirt is folded into the same failure rather than surfacing as a second, previously invisible failure on the next run. `git stash pop --index` (not a bare `pop`) preserves whether the settings file was staged before the stash. Fixing this also surfaced a latent off-by-one: whole-block `.strip()` on `git status --porcelain`'s stdout ate the leading space of the first line whenever it was an unstaged-only modification (`" M path"`), corrupting the parsed path for the alphabetically-first dirty entry by one character — switched to `splitlines()` on the raw stdout, which needs no such strip (pkit-f85t.9).
- **An interrupt during Phase 1 preflight (or version detection) now gets the same cleanup, incomplete-release report, and exit-1 as every other stop — instead of escaping as a raw `KeyboardInterrupt` with no diagnosis.** Found by Wave 5's resume-point sweep on its very first case: `run_release`'s interrupt handling — the `finally` block that checks `_interrupted`, resets propagation siblings, prints where the release stopped and the exact `--resume-from` command, and converts to exit code 1 — only wrapped phases 2–11. Phase 1 and version detection executed *before* that `try`, so a real Ctrl-C during preflight (the signal handler sets the event and raises) propagated straight out of `run_release` uncaught: no report, no resume hint, no cleanup — contradicting `_print_incomplete_release`'s own "called from every stop-early path" contract and the v0.17.2 changelog's every-non-success-exit claim. A `ReleaseError` in Phase 1 was unaffected (the outer handler catches it); only the interrupt path had the hole. The phase-1 and version-detection blocks now run inside the same `try`, with no behavior change for any other exit path; the sweep's `preflight` case is the regression test. Review (qodo, Copilot) then caught the resumed half of the same window: a resume without `--version` runs `_get_project_version` while the phase tracker is still 0, so a Ctrl-C there produced a contained-but-useless report — "a phase could not be identified", every phase listed unlanded, no `--resume-from` hint. The pre-pipeline window of a resumed run is now credited to the phase the operator asked to resume from, so the report hands back the exact command they already ran; regression-tested with an interrupt injected into the resumed version lookup (pkit-f85t.11).
- **Twenty-four `ops.run` call sites across thirteen methods that defaulted to `check=True` now diagnose failures instead of leaking a raw `CalledProcessError` (pkit-f85t.7, three passes).** Design doc defect #3 named `InstallAllPropagator._sync_profile_readme`'s `git log` call as one example of a broader pattern: most call sites already pass `check=False` plus a specific `ops.fail(...)` message, but a few still defaulted to `check=True` with no surrounding diagnosis. For a call inside a synchronous, non-threaded phase (1's sibling validation, 2, 3, 4, 5, 9, or Phase 4's own PR-merge flow), the gap was worse than a lower-quality message — a raw `CalledProcessError` has no handler in `run_release` (which only catches `ReleaseError` and `subprocess.TimeoutExpired`) and would have escaped as a bare traceback instead of the usual "Release incomplete — resume with ..." diagnosis. Pass 1 converted eight call sites: `Phase3Build`'s `uv build`; `Phase4ReleasePr`'s plugin-swap script invocation; `GitWorkspace.push` (Phase 5's tag push, its only caller); `Phase9PostRelease`'s restore-script invocation and its own explicit restore commit; `SiblingRepo.validate`'s `git branch --show-current` and `git status --porcelain` (inconsistent with the `git pull --ff-only` two lines later in the same method, which was already diagnosed); and `InstallAllPropagator._sync_profile_readme`'s `git log` (defect #3's named example) — distinguished from the already-handled, genuinely-empty "no commit has ever touched install-all.sh" case. An independent review (rmh, confirmed by Copilot) found pass 1's sweep incomplete against its own stated criteria: pass 2 converted eleven more call sites meeting the same network-op/hook-firing-mutation criteria that were missed, not knowingly kept — `GitWorkspace.ensure_on_main`'s checkout and pull (called unconditionally by Phases 2, 5, and 9), `GitWorkspace.checkout_or_create`'s two checkout forms (Phases 2, 9, and `merge_in_sibling`), `GitWorkspace.commit_if_staged`'s commit (backing Phase 2's own release-version-bump commit, among others), `Phase5Tag`'s own tag creation, `Phase9PostRelease`'s cleanup checkout and branch-delete, `Phase2VersionBump`'s `uv lock` (Copilot's independent finding), and `PrMerger.merge`'s checkout+pull — the latter extracted from three near-identical inline blocks into one `_sync_local_main` helper (a genuine duplication reduction, not just a relocation), with its `rev-parse` kept `check=True` and justified inline (reads the state the two lines above it just fast-forwarded to). A self-audit re-check before closing the bead caught five more of the same shape: `ReadmeShaPin.land`'s own no-changes-needed cleanup (the same checkout+branch-delete pattern Phase 9 already had fixed, in a second copy of it), `PrMerger.merge_in_sibling`'s sibling-repo status read, `Phase8VerifyPypi`'s editable-install-restore call, and `Phase5Tag`'s `git ls-remote --tags origin` in the resume path. `ReleaseOps.run`'s docstring now states the sweep's boundary explicitly — which call-site classes convert (network, external tool, hook-firing mutation, sibling read) and which stay `check=True` and why (local read-only metadata or `git add` against an already-validated repo) — so a future audit has one place to check the criteria against. Every converted site carries its own harness scenario (see Added, above); two pass-1 tests (Phase 4's swap-script retry, Phase 8's retry-loop timeout) were also strengthened per qodo's review to use a real rejecting git hook and a genuine second-attempt failure respectively, rather than intercepting the whole subprocess call. Cursor and Copilot then caught one more gap in `Phase2VersionBump`'s `uv lock` conversion itself: the diagnosed message said "see output above," but the call still defaulted to `capture=True`, so the resolver's real error output was silently captured and never shown anywhere — fixed by adding `capture=False`, matching `uv build` (Phase 3) and the Phase 1 quality gates, with a new test driving a real subprocess (a fake `uv` script on `PATH`) and asserting via `capfd` that the terminal actually shows the resolver's output.
- **Phase 5's `--resume-from tag` now re-pushes a tag that was created locally but never reached the remote — refuses to proceed if the remote tag is a different commit, and correctly recognizes an annotated remote tag at the right commit as a no-op.** `Phase5Tag.run` creates the git tag locally before pushing it; a push failure (network blip, transient auth failure) left the tag at HEAD locally with nothing on the remote. Resuming re-entered the existing-tag branch, saw the tag already at HEAD, logged "already exists," and returned without ever retrying the push — silently sending Phase 6 to wait on CI for a tag that was never pushed. The existing-tag branch now checks `git ls-remote --tags origin` and pushes when the tag is missing from the remote, leaving the genuinely-already-pushed case a no-op. A remote ref of the same name is not proof it's the *right* commit either — an operator recovering from a botched release by recreating the local tag at a corrected commit, with a stale wrong-commit tag still on the remote, now gets a loud diagnosed failure instead of a silent "already exists." The SHA comparison itself needed a second pass: `git ls-remote --tags origin <exact-tag>` never emits the peeled `^{}` line at all (server-side ref filtering strips it), and for an *annotated* remote tag its one remaining line reports the tag object's own SHA, not the commit it points at — comparing that directly against a local lightweight tag's commit SHA (`Phase5Tag` only ever creates lightweight tags itself, but the remote's copy can be annotated by other tooling) falsely flagged every annotated remote tag as a mismatch, even one at the exact right commit. Now reads the *unfiltered* `git ls-remote --tags origin` listing and prefers the peeled line when present (pkit-f85t.10, P0).
- **`PrMerger.merge_in_sibling`'s secondary cleanup failures now reach the end-of-run recap, and a hung cleanup checkout no longer masks the primary failure.** If a sibling PR merge fails and the `finally` block's own "return sibling to main" cleanup also fails, the secondary failure used to degrade to an info log invisible among Phase 10's concurrent output. `PrMerger` now accepts an optional `skips: SkipRecorder` (threaded through `_sibling_pr_merge`, not `_pr_merge`'s own release-PR merge) and routes both of the cleanup's failure paths — a non-zero `git branch --show-current` (unable to read the current branch at all) and a non-zero `git checkout main` — through it, so an operator sees both the primary and secondary failure in "Manual action required." Also fixes a masking hazard: the cleanup calls' `check=False` suppresses a non-zero exit but not a `TimeoutExpired` (a hung git hook) — an uncaught timeout there previously replaced whatever primary exception was already propagating. A timeout during cleanup is now folded into the same secondary-failure reporting when a primary exception exists, or propagates exactly as it always did when the cleanup timeout is the only failure (pkit-f85t.6).
- **`RequiredChecksWaiter.wait`'s CI-check deadline now imports `timeouts.CI_WATCH` instead of hardcoding 7200.** The two values already agreed, but nothing enforced it — a future change to `CI_WATCH` would have silently left this deadline stale (pkit-f85t.8).
- **`PrMerger.merge`'s 6-attempt squash-merge retry loop is now exercised past attempt 1.** New harness-driven tests cover a mid-loop recovery (transient policy block on attempts 1-2, success at attempt 3), full exhaustion at attempt 6, and the best-effort thread-re-resolve exception swallow between retries — previously untested branches of exactly the kind that turn into live incidents (pkit-f85t.5).
- **`.punt-labs/vox/vox.md` is tracked again.** Operator ruling (2026-09-10): in `.punt-labs/`, the `local` naming convention (`*.local.md`, `local/`) is the not-in-git flag — non-local paths are designed to be tracked, apart from the interim live-path and legacy exceptions the layout standard documents (`quarry/captures/`, `vox/ephemeral/`, `.punt-labs/lux.md`), which keep their existing ignore entries pending their own migrations. #350 untracked `vox.md` and gitignored it as "daemon-mutable config"; that was the divergence — vox and lux already had this right. The `.gitignore` entry #350 added is removed and the file is committed; the `vox.local.md` and `ephemeral/` entries stay.
- **Phase 1 preflight now honors a Python project's own Makefile for the quality gate.** The Python branch of `Phase1Preflight` (`src/punt_kit/phases/phase01_preflight.py`) ran a hardcoded `uv run ruff/mypy/pyright/pytest` sequence and ignored `info.root / "Makefile"`, unlike the Go branch, which already preferred `make check` when a Makefile exists. This broke Python projects with optional heavy extras (e.g. lux's `[display]` extra, pyright-via-npx, an OO ratchet) because the base wheel env lacks the extra and bare `uv run mypy`/`pyright` reported false errors, blocking lux v0.32.0. The Python branch now mirrors the Go branch: prefer `make check` when a Makefile exists, falling back to the hardcoded gate list only when no Makefile is present (pkit-mjcb).
- **`punt doctor` no longer prints `(optional)` twice for a missing optional tool.** A not-found optional binary rendered as `✗ pyright: not found (optional) (optional)`: `_check_binary` baked the `(optional)`/`(required)` label into the message *and* the print loop appended another `(optional)` suffix. The `(required)`/`(optional)` annotation now has a single owner — a `CheckResult.status_suffix` property — so a missing optional tool reads `✗ pyright: not found (optional)` once, a missing required tool reads `not found (required)`, and a passing required check stays unannotated (pkit-8r6).
- **Phase 11 now verifies pinned install SHAs are reachable from the release, not just that they resolve.** Check #4 (`install-all.sh`) and check #6 (org profile README) in `Phase11Verify` confirmed a pinned SHA resolved as a git object and — for VERSION-stamped installers — carried the right `VERSION=` string, but never that the SHA was on the tag's history. A commit on an abandoned or superseded branch with byte-identical content could pass indefinitely while pointing at an untagged commit, so a stale pin installed the previous release silently. Both checks now add `git merge-base --is-ancestor` — the project's install-all.sh pin must be an ancestor of the release tag, and the profile README pin must be an ancestor of `.github`'s `main` (the state CI's checkout actually depends on) — and fail loud otherwise (pkit-9n6q).
- **Phase 5 now tags the actual release commit, not `main` HEAD at tag time.** Phase 4c lands a README-install-SHA-pin commit on `main` right after the squash-merge, so by the time Phase 5 ran, `main` HEAD was already one commit past the release — and `git tag` tagged that later commit, drifting the version tag onto the README bump instead of the release. Phase 4 now threads the release commit to Phase 5, which tags it explicitly. The SHA comes from GitHub's authoritative `mergeCommit.oid` (`gh pr view --json mergeCommit`), not `git rev-parse HEAD` after the post-merge pull — so a commit landing on `main` between the squash-merge and the pull (a concurrent release or hotfix) can't misdirect the tag either. On `--resume-from tag` with no captured SHA, Phase 5 resolves the release commit from `main`'s history by its `chore: release vX.Y.Z` subject — matched exactly or with GitHub's `(#<number>)` squash suffix, never an arbitrary `(...)` suffix — and fails loud rather than tagging HEAD (pkit-z9yq).
- **`punt release` now fails loud instead of silently using the previous version when a Go project resumes before the tag exists.** On `--resume-from <phase>` at or before the tag phase without an explicit `--version`, a Go project resolved its version from `git tag --list` — which still shows the *previous* release, since the new tag isn't created until Phase 5 — so the entire resumed release ran on the stale version. The resume path now detects this case (Go, no `--version`, resuming at or before the tag phase) and stops with an actionable message to re-run with `--version X.Y.Z`. Non-Go resumes (version from `pyproject.toml`) and post-tag Go resumes (the new tag now exists) are unchanged (pkit-wpe5).
- **Phase 11 now verifies the two remaining install-SHA pin consumers — the product's own README and the website's project list — and checks currency, not just reachability.** The earlier pass covered only the `.github/install-all.sh` entry and the org profile README; a product's own `README.md` `curl | sh` lines (often several) and `public-website`'s `projects.json` `installCommand` were pinned by the release but never verified, so a pin left one release behind installed the previous version silently. Two checks were added: every SHA-pinned install URL in the released repo's own README, and the website `installCommand`'s SHA, must equal the current `install.sh` commit (`ReleaseProject.install_sh_sha()`) — the same currency check Checks 4/6 already apply, not a mere ancestor test (a previous release's `install.sh` commit is itself an ancestor of every later tag, so ancestry alone is blind to exactly this rot). The README pin pattern is now a single shared source used by both `ReadmeShaPin.bump()` and the verifier so they can't drift; a non-SHA website `installCommand` (version-tag or branch URL) is skipped, matching `WebsitePropagator`'s own tolerance; and an absent `public-website` sibling remains a clean skip (pkit-fesz).

## [0.17.2] - 2026-09-08

### Fixed

- **An interrupted or partially-failed release now exits non-zero and says exactly what didn't land.** Reconstructed from the vox v5.0.4 release, where Phase 9's post-release PR landed while all three Phase 10 propagators produced nothing and Phase 11 never ran: an operator interrupt during a Phase 10 check-wait hang left `ThreadPoolExecutor.__exit__`'s `shutdown(wait=True)` blocked for up to the full two-hour deadline (see DES-029), which is long enough that the process gets killed outright instead of waited out — bypassing `run_release`'s cleanup entirely and leaving no record that anything failed. Three changes close this: (1) `run_release` now prints, on every non-success exit (interrupt or otherwise), the phase it stopped in, every phase from there to the end not confirmed landed, and the exact `--resume-from` command — previously only a `subprocess.TimeoutExpired` got a resume hint at all; (2) a Phase 9/10 failure is caught rather than raised immediately, so Phase 11 verify still runs against the actual post-propagation state and reports what's really out of sync, with the release still failing loudly afterward crediting `--resume-from post-release` (which re-enters both phases), not `--resume-from verify` (which would never retry propagation); (3) a Phase 10 leg failure is now recorded in the same `SkipRecorder` the end-of-run recap drains, so it appears in the "Manual action required" summary alongside recorded skips instead of only in the raised exception (pkit-d7mz).
- **`RequiredChecksWaiter` no longer hangs for two hours on a commit that will never register a check, and recognizes GitHub rulesets.** A post-release commit carrying `[skip ci]` (or a workflow whose `paths:` filter excludes every changed file) leaves `statusCheckRollup` permanently null; the poll loop retried every 15s with no bound short of the full `CI_WATCH` deadline, which hung the ethos #496 release. `RequiredChecksWaiter.wait` now applies one bounded no-checks grace window (`NO_CHECKS_GRACE`, 5 minutes) to both zero-check states (a null rollup and an empty-but-present contexts list) and fails loudly, naming `[skip ci]`/path filters as likely causes, rather than merging on the strength of zero checks. Separately, `has_ruleset` queries `gh api repos/{owner}/{repo}/rules/branches/main` alongside the legacy branch-protection endpoint — a repo governed entirely by a modern ruleset (ethos: 2 required status checks + conversation resolution) previously tripped the "No branch protection configured" warning because the legacy API only ever sees the legacy feature. The waiter also now checks release.py's own interrupt event on every poll iteration, so a worker thread blocked here (Phase 4's PR, or a Phase 10 sibling PR) observes a SIGINT within one poll instead of only after the full deadline — see the paired pkit-d7mz entry below for why this matters (pkit-plxh).
- **Preflight now detects a prior release tag cut outside the release flow.** For plugin/hybrid projects, Phase 1 inspects the highest existing `v*` tag's `plugin.json` (via `git show <tag>:<manifest>`) and warns loudly — without failing — when the name is still `-dev`-suffixed or the version does not equal the tag itself. Neither condition blocks the release under way (that release is exactly what corrects it; `ethos v4.16.0` is the precedent), but an operator who did not expect the prior tag to be out of shape needs to know before the new tag lands on top of it. Silent when there are no tags, or when the manifest did not exist at that path at the tag (pkit-dlv6).
- **Regression coverage for the marketplace short-name/URL matching fix.** pkit-d8ij was independently investigated and found already fixed on `main` by pkit-p328 (#328, merged before this work started) — `MarketplacePropagator` and Phase 11 already match marketplace entries via `source.url` plus the plugin's marketplace short name (`ReleaseProject.marketplace_name()`), not the dead `source.repo` key. That fix shipped with no test proving the short-name-diverges-from-repo case (`punt`/`punt-kit`) or the URL-with-vs-without-`.git` cases pkit-d8ij's acceptance criteria call for — added here, plus a not-found-entry regression test, with no source changes required (pkit-d8ij).

## [0.17.1] - 2026-08-30

## [0.17.0] - 2026-08-30

## [0.16.0] - 2026-08-30

### Fixed

- **Bundled template files with self-referential version pins now stay in sync with releases.** `_phase2_version_bump` (`release.py:1178`) scans `src/**/data/*.yml`, `src/**/data/*.yaml`, `plugin/**/*.yml`, and `plugin/**/*.yaml` for `uvx --from <pkg>==X.Y.Z` pins, in the same commit as the pyproject.toml/plugin.json bump. A pin is rewritten only when `<pkg>` matches the project's own PyPI package name (`pyproject.toml [project] name`, or the plugin manifest's `name` for plugin-only projects) — pins for any other `punt-*` package are a deliberate supply-chain guarantee and are never touched. Root cause: biff's `biff-notify.yml` template hardcodes `uvx --from punt-biff==X.Y.Z`; that pin sat outside `punt release`'s version-source-of-truth list, so a fix landing in PR #393 after v1.16.0 was already tagged (PR #386) stayed stale in every `biff enable` run until the next release manually re-pinned it (pkit-3zu8).
- **Five release-engine phase bugs surfaced during the prfaq v1.8.0 release.** `_get_project_version` (`release.py:239`) now resolves version from `plugin.json` for plugin-only projects with no `pyproject.toml` (pkit-f85t.1). Its adjacent fresh-release guard at `release.py:3092-3095` gains the same `is_plugin` branch so the plugin-only path behaves identically for `--resume-from` and fresh releases. Phase 6 (`_phase6_ci_wait`) skips cleanly for pure plugins missing `release.yml` and fails fast with an actionable message for hybrid/CLI projects (pkit-f85t.2). `_wait_for_required_checks` (`release.py:583`) probes branch protection once per invocation and falls back to waiting for ALL checks — logged loudly — when the branch has no protection rule, instead of exhausting the poll budget (pkit-f85t.4). Phase 11 profile-SHA verifies the marketplace-pin chain (profile SHA → `install-all.sh`'s `claude-plugins` pin → that commit's `marketplace.json` entry matches `version`/`ref`) for pure-plugin projects installed via the marketplace loop, which have no direct `$GH/<project>/<sha>/install.sh` line to match (pkit-f85t.3). Phase 4 (`_phase4_release_pr`) pins the README's install-SHA via `_land_readme_sha_pin` immediately after the squash-merge lands on `main`, so the pinned commit is reachable from `main`'s permanent history; the equivalent block dropped out of `_phase9_post_release`, whose docstring reduces to "Dev plugin restore via PR" (pkit-fwql, Option B). Design ratified 2026-08-30: `docs/designs/release-engine-phase-fixes.md`.

### Added

- **`bead-review` skill for full-backlog bead audits.** Enumerates every open bead in a repo, and for each one: verifies validity against the actual code (never closes on a guess), reassesses clarity/title/priority, rewrites or closes as warranted, and tags a `theme:<area>` label. Produces one end-of-run report with a per-theme batching plan — no per-bead confirmation questions. Invoke via `/punt:bead-review` (or `bead-review-dev` on the dev plugin). One skill file (`plugin/skills/bead-review/SKILL.md`) plus one referenced rubric (`references/per-bead-rubric.md`) — reviewed inline in the invoking session, no cross-skill invocation. Sequential by design (fork fan-out is unreliable — subagent contexts drift the rubric); if a backlog is too large for one sitting, split by running the skill separately per repo, not per bead. Earlier drafts of this design used a nested `bead-review-item` skill; that inner skill was dropped before shipping because `disable-model-invocation: true` blocked the outer skill's own model from calling it.

## [0.15.0] - 2026-08-20

### Changed

- **The shippable plugin surface moved to `plugin/`, so a marketplace install
  fetches the plugin instead of the repo.** `.claude-plugin/`, `commands/`,
  `skills/`, and `playbooks/` now live under `plugin/`, which lets the
  marketplace entry use Claude Code's `git-subdir` source (`"source":
  "git-subdir"`, `"path": "plugin"`) — a blobless partial clone plus
  `git sparse-checkout set --cone plugin`. Measured on this branch: a cone
  checkout materializes `plugin/` and the repo-root files and nothing else, so
  `src/`, `tests/`, `standards/`, `lang-rules/`, `patterns/`, `docs/`,
  `scripts/`, `tools/`, `research/`, `.github/`, `.beads/`, `.punt-labs/`, and
  `.claude/` all stop shipping. Cone mode does *not* exclude repo-root files —
  `.envrc`, `prfaq.pdf`, and `prfaq.tex` still travel with an install, exactly
  as they do today; DES-025's claim to the contrary is corrected in
  `standards/plugins.md` and DES-028. `playbooks/` moved with the rest even
  though DES-025 does not list it, because the `auto` skill reaches it through
  `${CLAUDE_PLUGIN_ROOT}/playbooks/` and no Python code reads playbooks at all:
  left at the repo root it would have been neither inside the plugin root nor
  shipped, and `/punt:auto release` would have found zero playbooks on a
  marketplace install while still working in a checkout. Two consequences for
  anyone working in this repo: the dev launch is `claude --plugin-dir plugin`
  (the argument must name the directory holding `.claude-plugin/plugin.json`),
  and every `-dev` command runs `uv run --directory ${CLAUDE_PLUGIN_ROOT}/..`
  because the plugin root carries no `pyproject.toml`. Existing installs are
  unaffected until the marketplace entry is repointed. See DES-028.

- **`punt`'s plugin detection resolves the manifest instead of assuming the
  repo root.** punt-kit's product is plugin tooling, so twelve places in `src/`
  hardcoded `.claude-plugin/plugin.json` or `commands/` as repo-root paths —
  the failure `standards/plugins.md` warns about, where moving the manifest
  breaks the tool on its own repo. `ProjectInfo` now exposes `plugin_manifest`
  and `plugin_root`, resolved from `plugin/.claude-plugin/plugin.json` first
  and the two pre-DES-025 shapes after, so `punt audit` and `punt release`
  keep working against the eight sibling plugin repos that have not migrated.
  The audit's `-dev` command check is the one that mattered most: anchored on
  the repo root it would have globbed a directory holding no commands and
  reported nothing, passing a plugin with no dev variants at all.

### Added

- **`punt audit` no longer fails a pure plugin for lacking the release
  scripts.** `standards/plugins.md` "Release flow for pure plugins" says a pure
  plugin may lack `scripts/release-plugin.sh` and do the swap-tag-restore by
  hand (DES-007), so the check was failing dungeon, prfaq, and z-spec for
  following the standard. It is now required of hybrid projects and reported as
  informational — naming the manual sequence — for pure plugins. A gate that
  cries wolf gets ignored wholesale.

- **`punt audit` fails when a repo has more than one plugin manifest.** A
  manifest left at the repo root after an incomplete move to `plugin/` is worse
  than a missing one — every reader takes the `plugin/` copy and the stale one
  drifts unnoticed until a release swaps a file nobody is watching. The finding
  names both paths.

- **`make lint` and CI run `shellcheck` on `install.sh` and `scripts/*.sh`.**
  `standards/shell.md` §202 requires a repo with `.sh` files to gate them in
  lint CI; punt-kit publishes that standard and had no such gate, in make or in
  CI, so nothing checked the two scripts that drive every release. Clean under
  shellcheck 0.9.0.

### Fixed

- **Phase 11's PyPI check no longer red-flags every release.** The check ran
  `uv run pip index versions <pkg>`, but uv-managed project venvs ship no `pip`
  binary, so the command failed to spawn (`Failed to spawn: pip`) and the check
  reported `✗ PyPI` on every release even when the package published fine (`uv
  pip index` is also not a valid subcommand, so the naive swap does not work).
  It now runs `uv pip install --dry-run --no-deps --no-cache --reinstall
  <pkg>==<version>` in the project dir, using uv's own resolver with no external
  `pip`: a resolvable published version exits 0, an absent version exits
  non-zero. The check must assert *index* presence, not local resolvability —
  by Phase 11 the wheel was built locally (Phase 3) and installed from PyPI
  (Phase 8), so the version is almost certainly in uv's cache and environment.
  `--no-cache` forbids satisfying the resolve from the download cache and
  `--reinstall` forbids satisfying it from the installed environment, forcing a
  fresh index query so a green result can only mean the version is actually
  published. `--no-deps` isolates the signal to the exact `package==version`,
  so a transiently unresolvable transitive dependency cannot mask a publish.

- **An absent `.github` sibling no longer fails an already-published release.**
  Phase 10a (`_propagate_install_all`) aborted the entire release with a
  `ReleaseError` when the `.github` sibling did not resolve as a git repo
  root. That check runs *after* phases 5-7 (tag, PyPI publish, GitHub release)
  have irreversibly landed, so the release published to PyPI and reported
  failure at propagation. It also contradicted Phase 1d preflight, which
  already skips propagation siblings that resolve to `None`. In the workspace
  meta-repo layout the `.github` path is the meta-repo's own folder and can
  never resolve as a sibling. The absent-sibling case now skips install-all.sh
  and profile-README propagation with a loud warning naming the repo, version,
  and the files to update by hand, then returns cleanly. A `.github` sibling
  that *is* present but is missing `install-all.sh` remains a hard failure —
  that is a genuine misconfiguration, not the meta-repo case.

- **Phase 11 verify no longer hard-fails an already-published release on an
  absent `.github` sibling.** The install-all.sh and profile-SHA checks recorded
  a failed check when `.github` did not resolve, so `punt release` still exited
  non-zero at verification — after phases 5-7 had published — defeating the
  Phase 10a skip above and making the exit code useless for distinguishing the
  expected meta-repo case from a real defect. Both checks now skip (not fail)
  when `.github` is absent, consistent with Phase 10a and Phase 1d. A `.github`
  sibling that *is* present but lacks `install-all.sh`, or whose profile README
  is missing or stale, still fails as before. Every propagation/verification
  step skipped mid-run is now recorded and recapped in the end-of-run summary
  under "Manual action required", so a skip surfaced from a concurrent Phase 10
  worker is never the only notice the operator gets. Phase 10a and both Phase 11
  checks share one skip message, so `.github` absent for a whole run yields a
  single deduplicated recap line describing the one manual action, not three
  near-identical warnings for the same root cause.

- **Neither release script aborts on a plugin that ships no `commands/`.**
  `release-plugin.sh` exited non-zero when `find` turned up no `*-dev.md`, and
  `restore-dev-plugin.sh` passed `commands/` to `git checkout` unconditionally,
  which aborts on a pathspec matching nothing — under `set -e` inside phase 9
  that kills the post-release run and leaves `main` advertising the prod plugin
  name. A skills-, agents-, or hooks-only plugin is valid and `punt audit`
  reports its missing `commands/` as informational, so both scripts now skip
  that step and say which path they took. Two cases stay hard errors, because
  neither is a plugin that legitimately has no commands: a `commands/` that
  exists with no `-dev` variants (either they were never written or a prior run
  already swapped), and a `commands/` tracked at `HEAD` but missing from the
  working tree. The second is the one a `[ -d ]` test cannot see — `find` inside
  a process substitution discards its exit status, so a directory that vanished
  would read exactly like a plugin that never had one, and the release would tag
  a "prod" commit still carrying every `-dev` command.

- **Both release scripts resolve the plugin root and refuse when they cannot.**
  `release-plugin.sh` and `restore-dev-plugin.sh` named
  `.claude-plugin/plugin.json` and `commands/` at the repo root. After the move
  the swap would abort on a missing manifest and the restore would stage
  nothing — leaving `main` advertising the prod plugin name, so every
  developer's `--plugin-dir` session would collide with the marketplace copy.
  Both now try `plugin/` then the repo root and exit non-zero when neither
  shape is present. They are copied verbatim into nine plugin repos that
  migrate one at a time, and a silent no-op in either one corrupts a release.

- **`/punt:auto` pointed at a skill file that has not existed since #243.**
  `commands/auto.md` and `auto-dev.md` told the executor to read
  `${CLAUDE_PLUGIN_ROOT}/.cursor/skills/auto/SKILL.md`. The `.cursor/` tree was
  deleted when claude2cursor was removed and the reference was left dangling,
  so the path resolved nowhere in any layout. It is now
  `${CLAUDE_PLUGIN_ROOT}/skills/auto/SKILL.md`.

- **A `punt init --language` override silently dropped fields it did not
  mention.** `_with_language` rebuilt `ProjectInfo` field by field, so any
  field added to the dataclass later was reset to its default — the language
  override would have erased the plugin manifests. It uses
  `dataclasses.replace` now, which cannot lose a field.

- **Three prompt surfaces reported nothing where they used to report
  something.** The `auto` skill now names every path it searched and stops when
  a playbook is not found, instead of improvising steps for a contract it could
  not read; its org-wide fallback points at `../punt-kit/plugin/playbooks/`.
  `claude2cursor`'s optional rules source reads the plugin root and then its
  parent, and reports the paths it checked when neither has a `CLAUDE.md` or
  `AGENTS.md`, rather than completing a conversion that quietly wrote no rule
  file. `punt audit` emits an informational row when a plugin has no
  `commands/` directory, so "nowhere to look" and "passed" stop reading alike.

## [0.14.3] - 2026-08-19

### Fixed

- Keyless plugin installs. Claude Code clones a plugin repo with
  `--recurse-submodules`, and this repo carried a `.punt-labs/ethos`
  submodule pointing at `git@github.com:punt-labs/team.git`. Any user
  without a GitHub SSH key hit `Failed to clone '.punt-labs/ethos' a second
  time, aborting` — `punt-labs/team` being public does not help, because SSH
  authentication fails before repo visibility is consulted. Switching the
  submodule to HTTPS would have fixed the auth failure but still pushed
  ~1 MB of internal identity data (246 files: identities, personalities,
  writing styles, talents, roles, teams) onto every consumer's disk, so the
  submodule and `.gitmodules` are removed outright and the mount path is
  gitignored. Agents working in this repo resolve identity from the global
  `~/.punt-labs/ethos/` instead. The two-line `.punt-labs/ethos.yaml`
  identity pointer that `CLAUDE.md` names stays tracked — it is project
  config, not the org roster.

- The release path's shell scripts are budgeted for the hooks they now
  fire. `release-plugin.sh` and `restore-dev-plugin.sh` are invoked via
  `_run(["bash", ...])`, which inherited the 60s metadata default while
  the `git commit` and `git checkout` inside them run the bd hooks that
  allow themselves 300s — a gap created by this same change, since those
  commits only started running hooks when `--no-verify` was removed. The
  existing audit could not see it: it inspects `_run(["git", ...])` calls
  and a script runs git one level down. A second audit now requires every
  `_run(["bash", ...])` to carry the hook budget, grounded in a scan of
  `scripts/` for hook-firing git verbs rather than a hardcoded list
- Release path no longer bypasses git hooks. Three `--no-verify` uses ran
  on every hybrid/plugin release — `scripts/release-plugin.sh` (Phase 4),
  `scripts/restore-dev-plugin.sh` (Phase 9), and a
  `git commit --amend --no-verify` in `punt_kit.release._phase9_post_release`
  — and the org bans the flag outright. The amend was a symptom, not the
  bug: `restore-dev-plugin.sh` committed the dev restore, then Phase 9
  noticed the historical dev commit had reverted `plugin.json`'s version
  along with the name and rewrote the commit with `--amend` to fix it up.
  `restore-dev-plugin.sh` now restores and stages but does not commit;
  Phase 9 re-stamps the version and lands the restore and re-stamp as a
  single commit with hooks running. `release-plugin.sh` still commits on
  its own (Phase 4 has no follow-up edit to bundle) with the flag dropped.
  The CI-skip marker in the restore commit is preserved; it spares a
  push-CI run on `main` once the post-release PR merges. It does not
  affect `release.yml`, which fires on tag push and whose tag is placed
  in phase 5, before this commit exists — the marker is load-bearing on
  phase 4's commit, which the tag does land on
- Plugin-swap and dev-restore idempotency now ask git what is *committed*
  at HEAD, not what happens to be on disk. Removing `--no-verify` from
  the release path (above) let a pre-commit hook abort
  `release-plugin.sh` after it had already mutated `plugin.json` and
  staged the change, and the on-disk read then reported the swap
  complete. `_pr_merge` would push a release branch whose HEAD still
  carried the `-dev` plugin name, and the tag placed in phase 5 could
  land on it — silent, and shipped. The mirror-image window opened in
  phase 9: a staged-but-uncommitted dev restore would be treated as
  done, then the following README-SHA `git commit` would sweep the
  staged `plugin.json` into itself under the wrong message and no
  properly-labelled restore commit would exist. Both predicates now
  consult `git show HEAD:.claude-plugin/plugin.json`, phase 9 requires
  the released version at HEAD (not just the `-dev` name), and each
  path resets the swap files to HEAD before re-running so the script's
  fresh-run precondition holds on retry. The flag was hiding a fragile
  idempotency check, not just skipping hooks; removing the flag exposed
  the check that had leaned on it

## [0.14.2] - 2026-08-15

### Fixed

- `punt release` no longer reports the normal pre-registration state as a
  malformed response. GitHub returns `statusCheckRollup: null` until the
  first check run is attached to a commit, so every freshly-opened PR hit
  a subscript on `None` and logged `Unexpected GraphQL response structure
  (will retry)`. It fired on every PR of every release — the release PR,
  the post-release PR, and all three propagation PRs — while recovering
  silently each time. A warning that appears on every run is not a
  warning; it trains an operator to skim past the ones that matter. The
  null rollup is now named for what it is (`No checks registered on the
  commit yet`), and genuinely malformed responses still report as such

## [0.14.1] - 2026-08-15

### Fixed

- `punt release`: git commands that fire bd hooks (checkout, commit, merge,
  push, pull) now use a dedicated 600s `_GIT_HOOK_TIMEOUT` budget instead of
  the 60s metadata default. Beads client hooks call `bd hooks run <event>`
  against a networked Dolt server with a 300s tolerance of their own; phases 9
  and 10 run concurrently and stack several hooks against Dolt at once, so the
  short budget aborted mid-release under load. The v0.14.0 release lost two
  phases exactly this way. Every hook-firing call site is pinned by an AST
  audit test so a future command-name reclassification cannot silently
  reintroduce the defect.
- `punt release --resume-from propagate` now reconciles a sibling left dirty
  on `main` — the more common residue of an interrupted phase 10, since the
  propagation writes a tracked file *before* `_sibling_pr_merge` checks out
  its branch, and any interruption between those two steps leaves exactly
  that. `_reset_propagation_siblings` previously only recovered siblings on
  a `propagate/v*` branch, so v0.14.0 needed a hand-typed `git stash` to
  unblock the retry. The reset is restricted to files in a new
  `_PROPAGATION_OWNED_PATHS` map (`install-all.sh`, `profile/README.md`,
  `.claude-plugin/marketplace.json`, `src/data/projects.json`); a sibling
  with any modification outside that map is left alone and the existing
  guard trips as before, so unrelated operator work in the sibling is
  never destroyed.

## [0.14.0] - 2026-08-15

### Added

- `standards/shell.md` gains an **Operational Safety** section covering four
  rules for operator-facing shell scripts: (1) header contract (purpose +
  `Usage:` block), (2) mandatory `--help` handler with zero-arg-prints-usage,
  (3) destructive scripts default to preview (require a positional target OR
  `--apply` with implicit `--dry-run`), (4) per-target outcome ledger for
  multi-target iterators (one line per target, plus `.tmp/<script>-status.json`
  for rollouts). Companion sentence added to `standards/cli.md § Help text`
  extending the "help is an agent interface" rule to `.bin/*.sh` scripts.
  Motivated by the 2026-08-15 `.bin/` audit in `punt-labs`, which surfaced 18
  silent-runner scripts (destructive on zero args, no `--help`).

### Fixed

- `punt release` no longer stalls for two hours on a hung command. `_run`
  defaulted its timeout to 7200s — correct for `gh run watch`, which waits
  on CI, and silently inherited by 88 of the 92 call sites. Any wedged
  subprocess therefore hung a release for two hours and then exited in a
  traceback. The default is now 60s, with four named budgets that
  long-running calls opt into explicitly (git network 300s, uv 600s,
  quality gates 1800s, CI watch 7200s); every call site was audited
  individually. A wrong short budget fails loudly and is cheap to correct,
  where a wrong long one costs two hours
- `punt release` diagnoses a timeout instead of exiting in a traceback.
  `subprocess.TimeoutExpired` escaped `run_release`, which caught only
  `ReleaseError`, so the operator got a stack trace with no statement of
  what hung or whether the release was safe to resume. It now names the
  phase, the command, the budget it exceeded, and the exact
  `--resume-from` string to continue with — previously a placeholder the
  operator had to work out, which matters because resuming from the wrong
  phase skips a gate. `PHASE_NAMES` is derived from a single canonical
  order so that name and number cannot drift apart
- `punt release` phase 6 now watches the CI run that the release tag
  actually triggered, instead of whichever `release.yml` run happened to be
  newest. The old code requested `headBranch` and `event` in its JSON and
  then read neither, took `runs[0]`, and fell back to any recent run of any
  workflow when `release.yml` returned nothing. Composed with a fixed
  five-second sleep, that produced a false green in one direction: when the
  previous release had succeeded and GitHub had not yet registered the new
  run, phase 6 attached to the old run, `gh run watch` returned immediately
  with exit 0, and the release proceeded to PyPI and cross-repo propagation
  without the tag's own CI ever being checked. A run is now matched on
  `headBranch`, `event`, and `headSha` together, and the fallback is gone —
  no matching run is a failure, not a cue to watch something else
- `punt release` phase 6 polls for the tag's run to appear rather than
  sleeping a fixed five seconds, so a slow registration extends the wait
  instead of selecting the wrong run. It waits up to two minutes and then
  fails, naming the tag and commit it looked for
- Action pin comments now state the version actually pinned. Dependabot
  bumped `actions/checkout` to v7.0.1's SHA in five workflows and left the
  `# v4` comment behind, so the label disagreed with the pin. The comment
  is the only part a human reads, so a wrong one hides a stale pin — the
  same rot that let `gh-action-pypi-publish` sit on a version whose twine
  rejected metadata 2.5 and broke the 0.12.0 release
- `markdownlint-cli2-action` was pinned to an unreleased commit on the
  action's default branch — ahead of every release tag including v24.2.0 —
  and labelled `# v22`. Repinned to the v24.2.0 release commit, so the pin
  is an immutable released artifact rather than a moving branch head

### Changed

- `standards/python.md` now mandates `uv_build` rather than `hatchling`
  as the build backend, with DES-026 recording why. The standard had
  said `hatchling` since punt-kit's first commit while ten of the twelve
  Python repos migrated to `uv_build`; punt-kit was one of the two that
  did not, and the one that leaked local agent session logs into a
  published sdist. Hatchling's default sdist ships everything not
  VCS-ignored — fails open — while `uv_build` ships the declared module
  and fails closed by construction
- punt-kit migrated to `uv_build`, and the
  `[tool.hatch.build.targets.sdist]` allowlist added in 0.12.0 is deleted
  — there is no longer a list to keep current. Verified by building both
  backends and diffing member lists: the wheel is unchanged in content
  (templates and `py.typed` still ship) and the sdist drops from 151
  members to 31, carrying `src/` and metadata only. The migration
  silently dropped `LICENSE` from the wheel until PEP 639
  `license-files` was added — a licensing regression the member diff
  caught and a test now guards
- DES-026's repo census corrected: refactory declares `hatchling` too, so
  the fleet had two hatchling repos, not one. The original count came from
  grepping a three-line window after `[build-system]`, which refactory's
  multi-line `requires` pushed `build-backend` out of; parsing the TOML
  gives the right answer. The incident and the decision are unchanged —
  the count is not, nor is the method that produced it. refactory migrates
  in punt-labs/refactory#34, where the same fails-open default was live:
  its sdist carried 303 members, 245 of them `.punt-labs/` submodule
  content plus `.envrc` and `.beads/`, against 12 members of actual `src/`

- Dependency upgrades, consolidating five Dependabot PRs that all edited
  `uv.lock` and therefore conflicted with each other: mypy 1.19.1 → 2.3.0,
  ruff 0.15.1 → 0.16.3, pyright 1.1.408 → 1.1.411, rich 14.3.2 → 15.0.0,
  typer 0.24.0 → 0.27.1, pytest 9.0.3 → 9.1.1
- ruff 0.16 formats Python code blocks inside Markdown, which reformatted
  12 documentation files. The change is meaning-preserving but it does
  flatten column-aligned comments in the teaching examples under
  `lang-rules/`. Accepted deliberately: those documents teach the style
  `ruff format` enforces, so samples that disagree with the formatter
  teach a style the formatter would immediately undo

## [0.13.0] - 2026-08-14

### Fixed

- `standards/permissions.md` claimed Claude Code does not enforce
  `Skill()` permission rules. It does. `SkillTool` has its own permission
  layer: deny rules win first, then explicit allow rules are honored, and
  anything outside the safe-property allowlist prompts the user. The
  seeded `Skill()` entries are therefore load-bearing, not the dead
  weight the standard described, and the audit checklist no longer tells
  projects to remove them
- The seeded `Skill()` list was 16 entries wrong: 3 named
  `commit-commands`, which is not a Punt Labs plugin and was never
  installed, and 13 real skills were missing including `biff:poll`,
  `vox:music` and `quarry:use`. It is now generated from the installed
  plugin set (86 entries across 10 plugins), with `make skills-check` to
  report drift. That target is deliberately not in `make check`: it can
  only see plugins installed on the machine running it, and CI has none,
  so a gate there would pass vacuously. The old test encoded the drift — it
  asserted the non-existent `Skill(commit-commands:commit)` was present,
  so it passed while the list was wrong

### Changed

- `punt init` no longer seeds `Bash(bash:*)` or `Bash(sed:*)`.
  `Bash(bash:*)` permits any command — `bash -c "<anything>"` matches it —
  which made every other Bash entry decorative and reached straight
  through the deny rules, since `bash -c "curl ..."` satisfies the allow
  list while `Bash(curl:*)` is denied. A scaffolded repo was getting an
  unrestricted shell in a committed file nobody re-reads. `Bash(sed:*)`
  edits any file in place, bypassing the `Edit(path)` rules. `git` and
  `gh` are unchanged — they are development tools and this scaffolds a
  development environment
- The seeded MCP wildcard list is now every Punt Labs plugin that ships an
  MCP server, rather than a subset. It previously named
  `mcp__plugin_github_github__*`, for which no plugin exists, so it had
  never matched anything; carried two spellings of quarry; and omitted
  beadle, dungeon, ethos, lux, vox and z-spec. Each entry is now derived
  from the plugin's own manifest, and a test asserts the list still
  matches
- `punt init` no longer appends `.claude` exception lines to a `.gitignore`
  stanza it did not write (pkit-zzx3). The guard was a substring test, so a
  `.claude/*` parent satisfied it and the negations were appended to the end
  of the file. Those lines are inert under the `.claude/` parent punt writes —
  git never descends into an excluded directory — but live under `.claude/*`,
  so seeding *activated* a re-include that had never taken effect in that
  repo's history. A foreign stanza is now reported and left untouched. This is
  the same never-activate discipline the permission seeder got in 0.12.0,
  applied to the gitignore seeder

## [0.12.0] - 2026-08-13

### Fixed

- The source distribution no longer ships every untracked file in the
  working tree (pkit-fkkv). Hatchling's default sdist includes everything
  not VCS-ignored, so editor config, scratch files, local agent state, and
  internal tracker content were all published — permanently and unlistably.
  `pyproject.toml` now declares an explicit
  `[tool.hatch.build.targets.sdist]` allowlist, so the sdist ships what it
  names rather than whatever happens to be present: 566 members before,
  148 after, nothing added. The wheel was never affected, which is why a
  wheel-only check reported clean

- `punt init` no longer seeds `Write(.env)` and `Write(.envrc)` deny
  rules (pkit-lv32) — Claude Code matches path-scoped rules under
  `Edit(path)` only, so both entries matched nothing and produced a
  startup warning; the `Edit(.env)` / `Edit(.envrc)` twins already cover
  the Write tool, so no guard was ever unenforced
- `standards/permissions.md` documented `Write(path)` as valid syntax in
  three sections and prescribed injecting non-MCP plugin rules into the
  user's global `~/.claude/settings.json` (pkit-lv32); §6 now scopes
  plugin rules to the project's own `.claude/settings.json`, granted by
  the plugin's permissions command rather than by its installer, with
  MCP tool wildcards as the sole global exception

- `punt release` propagation now pins the org profile README to the
  install-all.sh commit that exists AFTER the install-all.sh PR merges
  (pkit-vmo) — the pin was captured before the merge, leaving the profile
  one commit behind (serving the previous installer) on every release;
  the profile sync is a second sequential PR, also repairs stale pins on
  resume, and Phase 11 verify now fails on a resolvable-but-stale pin
- `punt release` preflight now fails on untracked files (pkit-v3k) —
  previously they passed preflight and were swept into release commits
  by `git add -A`; the version-bump and post-release commits also stage
  their edit set explicitly (pyproject.toml, CHANGELOG.md, install.sh,
  plugin.json, uv.lock, `__init__.py`; README.md) instead of `git add -A`
- `punt release` no longer aborts when the post-merge branch deletion
  404s (pkit-k5j, pkit-u8f): repos with "automatically delete head
  branches" remove the branch during the squash merge, so gh's own
  deletion fails after a successful merge; the merge helper now checks
  the PR's actual state and treats a MERGED PR as success regardless of
  the deletion exit code
- `punt release` no longer resumes on stale same-named release PRs
  (pkit-g0gv): a CLOSED PR (dead CI, infinite wait) and a MERGED PR whose
  head does not match the local release branch (skipped bump, wrong tag)
  are now ignored and a fresh PR is created; a MERGED PR counts only when
  its `headRefOid` matches the local branch head
- Incomplete URL substring sanitization in the marketplace check flagged by
  code scanning (alert 5): the GitHub host comparison now parses the URL
  instead of substring-matching it
- `punt init` no longer writes broken permission entries, and the generated
  `docs.yml` workflow globs match the files it lints

### Added

- `punt audit` reports permission rules Claude Code can never match
  (pkit-lv32) — `Write(path)`, `MultiEdit(path)`, `NotebookEdit(path)`,
  and `Glob(path)` are not valid rule forms; each one warns at every
  session start in every project that carries it. Both
  `.claude/settings.json` and `.claude/settings.local.json` are checked,
  since Claude Code warns for either
- `punt init` removes unmatched path rules from both settings files. It
  drops them and never rewrites them, in any tier, so effective
  permissions are identical before and after — every rule it removes was
  already inert. Rewriting an orphan would switch on a grant (`allow`) or
  a block (`deny`, `ask`) that has never been in effect, which is a policy
  change, not a cleanup. Each removal is printed with which case it was:
  redundant with an existing live twin, or a rule that never took effect
  and may need the live form added deliberately
- `standards/pr-review.md` and `standards/agent-engineering.md` — the PR/review
  sequence and the agent operating rules, split out of the old workflow doc
  into their own normative homes
- `standards/architecture.md` (engine-and-clients model), `standards/oo.md`
  (the cross-language OO stance), and per-language standards for Go, C, Swift,
  and Pharo
- `lang-rules/` — the per-language coding-rules corpus agents load
  automatically: canonical Go rules (4 files), canonical Swift rules (7 files,
  38 rules), and a generalization pass over the seeded Python and C rules,
  with a README status table
- `punt init` standard permissions now include 77 `Skill()` entries covering
  the org plugin surface

- `standards/agent-engineering.md` §16 — when a tool's behavior contradicts
  its source, suspect a stale installed binary before writing a fix
  (pkit-dgel): `git tag --contains <fix-commit>` plus a `<tool> --version`
  comparison distinguishes "not implemented" from "implemented but never
  released", where the remedy is a release rather than a patch. Cross-linked
  from §2 (root-cause tracing). Motivated by ethos-kptv, where a
  release-tooling defect was queued for implementation although both fixes
  were already correct on `main` and merely unshipped.
- `standards/git.md` — git mechanics standard (pkit-krc8): the local git
  operations between starting work and pushing it, owning what no punt-labs
  doc previously did. Covers the branch check before every commit, the
  no-rebase / no-force-push rule on open-PR branches with conflict resolution
  by merging `origin/main` (both SHA-preserving), the post-merge cleanup
  ordering (`branch -d` before `fetch --prune`, with the squash-merge
  reachability rationale), worktree lifecycle and the removal obligation,
  submodule mechanics (gitlink, detached HEAD normal, update-and-commit-the-ref,
  leading `-` means uninitialized), the `Mission:` / `Delegation:` commit-trailer
  convention for mission traceability, the stop-and-ask list harmonized with
  the org `CLAUDE.md` Destructive Operations enumeration, and the
  session-close push plus plain-English-over-`HEAD` rule for PR prose.
  Generalizes the most advanced deployed practice (`xboing-c/docs/GIT.md`) to
  punt-labs; mechanics only, cross-referencing workflow.md / pr-review.md /
  github.md and duplicating none of the PR loop, merge gate, or branch-prefix
  table. Wired into AGENTS.md, README.md, and the Related Standards lists of
  workflow.md and pr-review.md
- `standards/install-cli-only.md` — CLI-only install standard: every tool
  whose `install.sh` installs both a CLI and a Claude Code plugin MUST offer a
  `--no-plugin` flag and `<TOOL>_NO_PLUGIN=1` env var (strict `=1`) that skip
  **only** the marketplace-register and plugin-install steps, work over
  `curl … | sh` via `sh -s -- --no-plugin` and `<TOOL>_NO_PLUGIN=1 sh`,
  resolve through a single boolean OR (flag OR env OR capability-absence
  auto-skip) with no counter-flag, gate CLI-only success messaging on the skip
  boolean (no "restart Claude Code" line), and never auto-detect an enterprise
  policy block by probing the plugin command. Includes a 10-item conformance
  checklist. Reference implementation: ethos `install.sh` (v-next), ratified as
  ethos ADR DES-063
- `standards/punt-labs-dir.md` — repo-local state directory standard:
  `<repo>/.punt-labs/<tool>/` tool roots plus the machine-local
  `.punt-labs/local/` zone, committed except local-convention paths
  (`local/`, `*.local`, `*.local.*`), live state never tracked (the
  chunk-based seal pattern, per the ethos DES-058 design), the canonical
  gitignore block, and subtree zones (vendored/config/local/marker) scoping
  the tool-enable-disable §2.2 wholesale-overwrite contract to the vendored
  zone only

### Changed

- **Breaking:** `punt auto <target>` is now `punt seed <target>` (pkit-xych).
  The managed-section renderer shared a name with the `/punt:auto` slash
  command, which runs playbooks; the CLI side takes the new name and the
  slash command keeps its own. There is no alias and no deprecation shim —
  scripts and playbooks invoking `punt auto` must be updated.
- `prfaq.tex` rewritten to describe the product punt-kit is (pkit-batl):
  an internal kit manager for the Punt Labs org — standards, tools,
  workflows, compliance — whose customer is the operator and the org's
  agents, with `/punt:auto` as the self-prompting engine and the drafted
  prompt state-machine DSL as the centerpiece investment. Claims the
  earlier version made and the tool never shipped are removed as
  capability: standards parsed into checkable assertions and `punt
  preflight` are retired in Won't Do, and a dedicated `punt rollout`
  command is retired there for the real reason — the `standards-rollout`
  and `permissions-rollout` playbooks already do the job. The MCP server
  and the REST surface stay committed as Should Do roadmap items — the
  engine-and-clients model in `standards/architecture.md` remains the
  destination, with the press release and Must Do describing shipped
  capability only. The tools pillar is named as the kit-manager direction
  rather than a shipped command, since punt has no `install` or `enable`
  at 0.11.2; the planned surface is specified as dispatch (`punt install
  <tool>` runs that tool's `install.sh`, `punt enable <tool>` delegates to
  `<tool> enable`) because `tool-enable-disable.md` §2.2–2.3 give the
  vendored zone, the marker, and the verbs to each tool itself. Market
  sizing and external-adoption strategy are explicitly deferred rather
  than dropped; the fictional customer testimonial is replaced with an
  internal voice. Stage macro moves from `hypothesis` to
  `internal-adoption` (README badge follows) and the document version to
  2.0; `prfaq.bib` drops the twelve entries that only propped the
  external-market case
- `standards/workflow.md` merge_gate Copilot condition corrected (pkit-krc8):
  the pseudocode assumed Copilot re-reviews on every push, which holds in
  punt-kit but not fleet-wide (other repos review once on open). The gate now
  encodes the silence-after-fix rule — if Copilot reviewed an earlier commit
  but not the latest and CI has been green for more than ten minutes, treat
  the silence as no-new-findings; a first review is always required. The
  gate's shape is unchanged
- `standards/workflow.md` rewritten around the ethos mission harness
  (pkit-k4fg): tiers tied to pipeline templates, typed mission contracts
  replace prose delegation, required-vs-optional thresholds, normative
  human-in-the-loop gates (design→implementation ratification), and
  ownership boundaries with pr-review.md / agent-engineering.md /
  makefile.md — review internals and checklists now live solely in their
  owner docs. Cross-references in `standards/pr-review.md` and
  `CLAUDE.md` repointed accordingly.
- Standards round-up (pkit-e7m2): `tool-enable-disable.md` §2.4 gains four
  write-contract corrections from biff's reference implementation
  (balanced-pair fences, the mandated `.<host-file-name>.punt-import.lock`
  shared lock, non-indented delimiters only, same-marker close of length ≥
  opener) and names biff's `ClaudeMdImport` as the canonical reference;
  `punt-labs-dir.md` PLD-4 gains the redaction-at-write clause for committed
  content (DES-058) with a `punt pii` audit cross-ref in §8; `python.md`
  gains a Version Reporting section (`importlib.metadata.version`, no
  literal `__version__`); `patterns/claude-md-injection.md` renamed to
  `claude-md-import-includes.md` with all links updated
- `standards/punt-labs-dir.md` — local-zone amendment per the operator's
  DES-058 overturn: `.punt-labs/local/<tool>/` named as the org convention
  for per-checkout machine-local live state (the one non-tool entry under
  `.punt-labs/`, covered by the existing canonical-block line); §5 seal
  pattern updated to chunk-based add-only sealing citing the settled
  DES-058 invariants (immutable chunks, `(session, ts)` identity, frozen
  legacy lines undeduped); ethos §10 rows moved to local-zone live paths
  with the gitlink case as signaled deferral, bounded until vendored
- The `/punt auto` executor-protocol skill moved from
  `.cursor/skills/auto/SKILL.md` to `skills/auto/SKILL.md` at the plugin root,
  severing it from the removed `.cursor/` tree; `commands/auto.md` and
  `commands/auto-dev.md` repointed to the new path (no behavior change)
- Standards revisions across the corpus: `go.md` adopts golangci-lint as the
  Go lint gate (Go Report Card successor) and documents the staticcheck
  GOTOOLCHAIN workaround; `logging.md` revised from the vox logging audit;
  `distribution.md` gains the daemon v3 pattern and mandates
  uninstall-before-install with failure detection in `install.sh`;
  `permissions.md` requires bare `Read`/`Write`/`Edit` for sub-agents;
  `agent-engineering.md` §8 bans process narration in comments and
  docstrings; `readme.md` settles section naming, the Go badge set, and
  states its audience (users); the CLAUDE.md `@`-import include convention
  is documented global-first with vox as the reference implementation

### Removed

- `punt auto claude` target, the `CLAUDE_SECTIONS` registry, and the four
  CLAUDE.md section templates (quality-gates, beads, standards-references,
  available-tooling), superseded by the tool-enable-disable standard — one
  `@`-import line per enabled tool instead of rendered managed sections.
  Makefile managed sections (`punt auto makefile`) are unaffected
- `playbooks/claude.yaml` — its only job was running `punt auto claude`
  across child repos
- `/punt claude2cursor` and its `-dev` variant, plus the
  `Skill(punt:claude2cursor)` permission `punt init` wrote into
  `.claude/settings.json`. Operator ruling (pkit-k29q, product rethink): the
  Cursor-conversion command is cut from punt-kit entirely — no deprecation
  shim, no stub
- The generated `.cursor/` tree that was `claude2cursor`'s output —
  `.cursor/commands/`, `.cursor/rules/punt-kit-context.mdc`,
  `.cursor/punt-generated.json`, and the per-command skills under
  `.cursor/skills/` — orphaned once nothing regenerates it. The hand-authored
  `/punt auto` executor protocol, which lived at `.cursor/skills/auto/SKILL.md`
  because the generator wrote alongside it, is preserved (see Changed)

## [0.11.2] - 2026-03-29

### Changed

- Release CI: removed TestPyPI and test-install jobs from `release.yml`. The
  pipeline is now `build → pypi` (was `build → testpypi → test-install → pypi`),
  cutting CI wait from ~20 minutes to ~3 minutes
- Release phases 9 (post-release) and 10 (propagate) now run concurrently
- Phase 10 propagation PRs (.github, claude-plugins, public-website) now run
  concurrently via ThreadPoolExecutor, with error collection across all three
- Playbook executor: script steps support `background: true` for non-blocking
  execution; LLM steps delegate to background sub-agents. Main agent stays
  responsive during long-running playbook steps

### Fixed

- `restore-dev-plugin.sh`: find dev commit by content instead of `HEAD~1`
  position, which broke when multiple PRs merged between the release tag and
  Phase 9 post-release

## [0.11.1] - 2026-03-28

### Changed

- `install-all.sh` moved from punt-kit to the `.github` org repo. Child project
  releases now update SHAs directly in `.github/install-all.sh` and the org
  profile README in a single PR. Phase 10c (`_propagate_profile`) eliminated —
  punt-kit is no longer in the release critical path for child projects.
- Phase 11 verify profile SHA check now validates that the SHA in the README
  resolves to a real `install-all.sh` file, rather than comparing against the
  latest `git log` SHA (which changes after PR merge).

### Fixed

- `punt release` CI wait now polls only required checks via
  `gh pr view --json statusCheckRollup` instead of blocking on all checks
  with `gh pr checks --watch`. Non-required checks like "Claude Code Review"
  no longer hang the release process indefinitely.
- `punt release` preflight and sibling dirty-tree checks now exclude
  `.beads/` paths — both untracked (`??`) and tracked (`M .beads/issues.jsonl`)
  files. The beads daemon continuously writes `issues.jsonl`, which was
  blocking every release during active sessions.
- `punt release` removes manual PyPI approval gate (`environment: release`)
  from `release.yml`. TestPyPI + test-install verification is sufficient.
- Profile propagation during `punt release` no longer silently skips when
  `--resume-from propagate` detects install-all.sh is already current. The
  `_propagate_install_all` step's own `new_content == content` check now
  correctly handles the "already current" case.
- `punt release` Phase 10 auto-recovers sibling repos left on `propagate/v*`
  branches from prior interrupted runs. SIGINT/SIGTERM handlers return siblings
  to main on interrupt. Non-propagation branches (feature work by other agents)
  are never touched.
- `_resolve_pr_threads` now logs JSONDecodeError and reports accurate
  resolved/attempted thread counts instead of silently swallowing errors.
- `_sibling_pr_merge` finally block now logs checkout failures instead of
  silently discarding them.

## [0.11.0] - 2026-03-28

## [0.10.0] - 2026-03-28

### Added

- `reconcile-memory` playbook — consolidates auto-memories into CLAUDE.md
  layers, eliminating duplication and promoting general content upward.
  Run via `/punt:auto reconcile-memory`. Supports `scope` parameter:
  `memories` (consolidate only), `project` (project CLAUDE.md), `full`
  (all three levels including org CLAUDE.md install).

### Fixed

- `punt release` Phase 10c now uses the last commit that touched
  `install-all.sh` instead of HEAD for the org profile SHA.

## [0.9.0] - 2026-03-28

### Added

- `punt doctor` command — checks Python version, uv, ruff, mypy, pyright
  availability with pass/fail per dependency
- `punt status` command — shows detected project type, language, plugin/MCP
  status, and beads counts for the current project
- Global flags: `--json`, `--verbose`/`-v`, `--quiet`/`-q` on all commands.
  `--json` produces machine-readable output; `--verbose` and `--quiet` are
  mutually exclusive
- CLI integration tests via typer CliRunner (10 tests)

### Changed

- `punt version` now uses plain `print()` instead of Rich `console.print()`,
  matching cli.md standard. Supports `--json` output.
- Help text is now plain text (no Rich panels/box-drawing characters)
- App tagline follows cli.md format: `punt: <description>`

### Fixed

- `punt release` Phase 10c (org profile SHA update) now runs after every
  release that modifies `install-all.sh` via Phase 10a, not only during punt-kit
  releases. Previously, releasing biff/quarry/ethos/etc. updated `install-all.sh`
  in punt-kit but left the org profile pointing to the old punt-kit commit,
  causing users to install stale versions.
- `punt release` now runs `release-plugin.sh` and `restore-dev-plugin.sh` for
  pure plugin projects (not just hybrid). Previously, Go+plugin projects like
  ethos shipped with `-dev` names. (wy5)
- `punt release --verify` now recognizes pure-plugin entries in the
  `for plugin in ...` loop in `install-all.sh`, instead of reporting
  "entry not found". (pvb)
- Added `Lux.ini` to `.gitignore` to prevent the lux plugin config file from
  blocking release preflight's clean-tree check. (6wa)
- `punt release` propagation branches now include the source project name
  (e.g., `propagate/v0.14.1-z-spec-claude-plugins` instead of
  `propagate/v0.14.1-claude-plugins`), preventing collisions when two
  projects release the same version. (srn)

## [0.8.0] - 2026-03-21

### Added

- **CLI help text as agent interface** — cli.md now frames `--help` as an agent
  interface (not just human convenience), requires flags to show defaults/types,
  and requires `--json` to be mentioned in help text
- **Remote mode standard** — cli.md `--remote <url>` pattern for projects with
  `serve` commands, enabling CLIs to consume their own HTTP APIs as an
  alternative to local execution
- `punt auto <target>` command — marker-based section management for CLAUDE.md, Makefile, and settings.json. Renders Jinja2 templates and merges managed sections while preserving local content.
- Templates for CLAUDE.md (7 sections: no-preexisting, scratch-files, quality-gates, code-review, pre-pr-checklist, standards-references, available-tooling)
- Templates for Makefile (python targets, help target)
- Playbooks for cross-repo rollout (`claude.yaml`, `makefile.yaml`)

### Fixed

- `punt release`: preflight (phase 1) now validates sibling repos are on main with clean trees before starting — previously failed mid-propagation (phase 10)
- `punt release`: `_sibling_pr_merge` returns sibling to main branch even on failure — previously left siblings on stale propagation branches
- `punt release`: merge retry with backoff (up to 6 attempts) when branch protection blocks merge due to pending checks or unresolved conversations
- `install-all.sh`: update biff install SHA from 9149bdc to 6647733 (v1.3.6)

## [0.7.8] - 2026-03-13

## [0.7.7] - 2026-03-13

### Fixed

- `punt release`: `_pr_merge` CI wait retries up to 60s when checks haven't started yet (was failing immediately with "no checks reported")
- `punt release`: `_pr_merge` auto-resolves Copilot/Bugbot review threads before merging (was blocked by `required_review_thread_resolution`)
- `punt release`: Phase 9 re-stamps plugin.json version after dev restore (restore script reverts version along with name)

## [0.7.6] - 2026-03-13

### Changed

- `punt release`: route all main-branch changes through PRs instead of direct push (DES-016) — required by zero-bypass branch protection (DES-015)
- `punt release`: expand from 9 phases to 11 — split old Phase 4 (tag+push) into Phase 4 (release-pr) + Phase 5 (tag), add Phase 9 (post-release) for dev restore + README SHA bump
- `punt release`: sibling propagation (Phase 10) uses PRs via `_sibling_pr_merge` instead of `_sibling_commit_push`

## [0.7.5] - 2026-03-13

### Changed

- `restore-dev-plugin.sh`: add `[skip ci]` to commit message across all 5 hybrid repos (punt-kit, biff, quarry, vox, lux) — prevents unnecessary CI runs on post-release dev-state restore
- `/punt:auto` playbook executor: run preconditions as parallel Bash calls (not `&&` chains) so each matches its allowed-tool pattern and auto-approves
- `release` playbook: remove redundant preconditions — `punt release` Phase 1 already validates project type, branch, clean tree, origin sync, scripts, changelog, and quality gates

## [0.7.4] - 2026-03-13

### Fixed

- `punt release` Phase 4e/8a/8d: use `git log -1 -- install.sh` for SHA resolution instead of `git rev-parse <tag>` — the tag points to the "prepare plugin" commit, not the version-bump commit that actually modifies install.sh

## [0.7.3] - 2026-03-12

### Fixed

- `punt release` Phase 2: refresh `uv.lock` after version bump to prevent dirty working tree in Phase 8
- `punt release` Phase 8: exclude untracked files from sibling clean-tree check
- `punt release` Phase 8/9: handle `null` values in website `projects.json` (`githubUrl: null`)
- `punt release` Phase 9: use `uv run pip index versions` for PyPI verification (was `uv pip index`, which doesn't exist)

## [0.7.2] - 2026-03-12

### Changed

- `punt release` Phase 8: local cross-repo propagation replaces GitHub Actions workflows — direct push to sibling repos instead of workflow dispatch, PRs, and async polling
- `punt release` Phase 9: verification phase checks all release requirements (version consistency, changelog, install-all.sh, marketplace, profile, website, PyPI)
- `punt release --resume-from <phase>`: resume interrupted releases from any phase

### Removed

- GitHub Actions propagation workflows (`propagate.yml` in punt-kit, claude-plugins, .github; `propagate-profile.yml` in punt-kit)
- Release playbook (`playbooks/release.yaml`) — CLI handles everything

## [0.7.1] - 2026-03-11

### Fixed

- Release playbook: replace manual `merge-propagation-prs` step with `settle` — waits for auto-merge instead of merging manually
- Release playbook: remove `update-github-profile` step — handled automatically by propagation chain (`propagate-profile.yml`)
- Marketplace propagation workflow (`claude-plugins`): use `PROPAGATE_TOKEN` for auto-merge (was `GITHUB_TOKEN`, which can't bypass branch protection)

## [0.7.0] - 2026-03-11

### Added

- Plugin: `/punt:auto <playbook>` — general-purpose automation agent that executes YAML playbooks with deterministic scripts and LLM error recovery
- Playbook schema: YAML format for defining multi-step processes with `script` (deterministic) and `llm` (judgment) step types, postconditions, and failure strategies
- Playbooks: `autopilot` (bead-driven dev loop), `permissions-rollout` (cross-repo permission changes), `standards-rollout` (cross-repo standards changes), `release` (full release workflow with verification)

## [0.6.3] - 2026-03-11

### Fixed

- Release workflow: increase TestPyPI propagation retry from 5×30s (2.5min) to 30min exponential backoff (15s→120s cap)
- Release template: add missing `skip-existing: true` and `--index-strategy unsafe-best-match` (drift from live workflow)

## [0.6.2] - 2026-03-10

## [0.6.1] - 2026-03-10

### Fixed

- `install.sh` now pins `VERSION="X.Y.Z"` for deterministic installs (was missing, installed latest from PyPI)
- Standards: `distribution.md` updated with propagation chain, README SHA auto-update, `PROPAGATE_TOKEN` requirements, mandatory VERSION pin
- Standards: `DESIGN.md` DES-008 known gap list updated (punt-kit and biff fixed; quarry and langlearn-tts remain)
- Standards: `DESIGN.md` DES-012 updated with `PROPAGATE_TOKEN` fine-grained PAT requirements and org approval policy gotcha

## [0.6.0] - 2026-03-09

### Added

- GitHub Action: `propagate-profile.yml` auto-updates `.github` profile README SHA when `install-all.sh` changes on main (closes propagation gap between child releases and punt-kit releases)

### Fixed

- `punt release` now auto-updates project README install.sh SHA pins after tagging (previously required manual update)
- Public install URL served stale `install-all.sh` between punt-kit releases, causing child version downgrades (DES-012)

## [0.5.0] - 2026-03-09

## [0.4.0] - 2026-03-09

### Added

- Plugin: `/punt claude2cursor` command converts plugin commands to Cursor-compatible skills, slash commands, and rules
- Plugin: `/punt claude2cursor` dev variant for local working tree conversion
- Generated Cursor artifacts: 6 skills, 6 commands, context rule, and manifest for safe cleanup
- Standards: hooks.md — Claude Code hook state machine, blocking vs non-blocking handlers, ownership model
- Standards: logging.md — structured logging with dictConfig, rotating files, PII-free correlation
- Docs: DES-009/010/011 design decisions (hook ownership, vox/lux asymmetry, Z specs)

### Changed

- `/punt release` propagation merges now use GitHub API instead of `gh pr merge` (worktree-safe)
- `/punt release` checks all 3 propagation target repos (.github was missing)
- `/punt autopilot` Copilot review gate tightened: no merge without review or explicit override
- `install.sh` VERSION pinning codified in standards and DESIGN.md
- Markdownlint path exclusions expanded (`.tmp/`, `research/`, `session.md`, `standards/makefile.md`)
- Adopted Makefile standard (make check, make help)

### Fixed

- `/punt release` branch deletion URL-encodes slashes in branch names
- install-all.sh SHAs updated for biff v0.17.0, quarry v1.0.2, vox v1.2.4, lux v0.5.2
- Marketplace install SHA fixed for stale punt-labs/tts reference
- `punt release` subprocess timeouts increased to 2 hours
- CI propagation creates PR with auto-merge instead of direct push

## [0.3.0] - 2026-03-06

### Added

- CLI: `punt release` deterministic release workflow (phases 1-8: preflight, version bump, build, tag/push, CI wait, GitHub release, PyPI verify, cross-repo propagation)
- CLI: `--dry-run` flag shows exact commands without side effects
- CLI: auto-detects version from CHANGELOG.md when not specified
- GitHub Action: three `propagate.yml` workflows for cross-repo updates (install-all.sh SHAs in punt-kit, marketplace.json in claude-plugins, org profile README in .github)
- `punt init` scaffolds standard deny rules (21 rules from `permissions.md` §4) alongside allow rules
- `punt audit` validates deny rules are present and complete

### Changed

- `/punt release` simplified to thin wrapper: calls `punt release` CLI, falls back to guided mode on failure

### Fixed

- `/autopilot` step 8: separate CI wait from Copilot review wait (they are independent), add explicit polling loop with 15-minute minimum, prevent rationalization of missing reviews
- `punt audit` no longer fails on GitHub checks when run in subdirectories of another git repo (e.g. test tmp dirs)

## [0.2.2] - 2026-02-28

### Fixed

- Installer auto-installs Python 3.13 via `uv python install` when system Python is too old (Ubuntu 24.04 ships 3.12)
- Installer checks for git before marketplace operations, failing fast with a clear message instead of opaque errors
- Installer uses uninstall-before-install for idempotency (`claude plugin update` is unreliable)
- Installer adds read-after-write verification after plugin install

## [0.2.1] - 2026-02-27

### Added

- Plugin: `/punt release` guided 11-phase release workflow
- Standards: distribution.md installer and release standards codified
- Patterns: copy-not-symlink, dual-command-path, two-phase-install (rewritten)
- CLI: `punt audit` installer and release checks
- Docs: DES-003 marketplace HEAD-vs-tag root cause analysis

### Fixed

- install.sh: add marketplace refresh after plugin install
- install.sh: pin all curl URLs to commit SHAs

## [0.2.0] - 2026-02-26

### Added

- CLI: `punt pii` command for PII scanning
- install.sh and install-all.sh one-command installers
- Standards: readme.md standard
- Docs: punt-kit PR/FAQ (hypothesis stage) and product vision
- LICENSE (MIT)

### Changed

- Standards: distribution.md, plugins.md, shell.md, naming.md
- Rewrote distribution.md around projection model and one-command principle
- Updated plugins.md with marketplace patterns and MCP server key naming
- Rewrite README as standards + plugin-kit reference

### Fixed

- TestPyPI publish: add skip-existing and unsafe-best-match index strategy

## [0.1.0] - 2026-02-24

### Added

- CLI: `punt init` scaffolding, `punt audit` compliance checks
- Plugin: `/punt reconcile` command, `/punt audit`, `/punt init`
- Plugin: dev/prod namespace isolation via `--plugin-dir`
- Standards: python.md, github.md, workflow.md, cli.md
- Patterns: sibling-ppid, dynamic-description-notify
- CI: lint, test, docs workflows
- Markdownlint configuration and docs CI
