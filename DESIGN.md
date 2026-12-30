# Design Decision Log

Decisions that shape punt-kit's architecture and standards. Consult before
proposing changes to settled decisions. See
[patterns/design-decision-log.md](patterns/design-decision-log.md) for the
format spec.

## DES-051: install.sh May Delegate Plugin Setup to the CLI's Install

**Date:** 2026-12-08
**Status:** SETTLED
**Topic:** When `punt repo audit` accepts an `install.sh` that leaves marketplace refresh and the SSH fallback to the CLI

### Design

A line in `install.sh` that runs the CLI's own `install` command satisfies the
marketplace-refresh and SSH-fallback rules (DES-003). The match is on the
invocation `"$BINARY" install` (or `${BINARY}`, after an optional directory such
as `"$INSTALL_DIR/"`, or one of the project's CLI names), optionally after `if`
or `if !`. A line that also carries `--help`, `-h`, `--dry-run` or `--no-plugin`
does no plugin step and does not count: anywhere on the line, so a `-h` in
the failure text of the same line also refuses it.

### Why

The CLI owns the plugin steps: it runs the marketplace update and the HTTPS
fallback itself. Repeating them in the shell script duplicates logic that drifts.
The audit can only see the text of `install.sh`, not what another command does
inside it, so it accepts the delegation by its invocation and leaves the CLI's
behaviour to the CLI's own tests. A CLI whose `install` is not plugin setup
(quarry's sets up its daemon) is trusted on `standards/distribution.md`'s rule
that a delegated command carries all five plugin steps; if such an installer
dropped its own refresh and fallback text, the audit would report it as
delegated.

### Alternatives Considered

| Alternative | Why Rejected |
|-------------|-------------|
| Parse shell grammar to resolve the command | Heavy for a line-oriented audit, and it still cannot see inside the CLI's `install`. |
| Read only the first argument for the no-op flags | Passes `"$BINARY" install --scope user --dry-run` and `--dry-run=1`; the flags are refused anywhere on the line instead. |
| Trust the CLI's `install` without auditing the call | Accepts any `install` verb, including `$SUDO install` and `"$PIPX" install`, which do no plugin setup. The match is restricted to the project's own binary. |

## DES-045: Punt CLI Command Map

**Date:** 2026-11-24

**Decision.** Group checkout operations under `repo` (`init`, `audit`,
`scan-pii`, `seed`) and release execution under `release run`. Retain
`enable` and `disable` at the root for fleet-wide repository integration,
along with `status`, `doctor` and `version`. The root `install` verb sets up
Claude Code integration for an already installed binary; `install.sh` is
the external bootstrap. Keep Typer's completion flags. No aliases or
remote selector: the tool operates on a local checkout. The
[command reference](README.md#commands) records operands, options and
the completed-work boundary for each verb.

**Alternatives.** A flat tree doesn't distinguish checkout operations
from machine setup. Moving `enable` and `disable` under `repo` would break
the tool-wide integration convention. A separate resume command would
duplicate the release workflow instead of selecting its starting phase.

## DES-044: Testing Tiers Name Triggers, Not Test Kinds

**Date:** 2026-11-22

**Decision.** Use [Testing](standards/testing.md) for the cross-repo
schedule. Derive it from vox, including the automated candidate and
published smoke restored in [vox #635](https://github.com/punt-labs/vox/pull/635).
Keep the language mechanics in traced rules. Keep the legacy Python pyramid
as a scope reference, not as a second schedule.

**Alternatives.** Numbering tiers by kind makes the same test change tiers
when it becomes cheaper, and one tier cannot describe both an offline
round trip and a live one. Copying the schedule into each language standard
would make the policy drift. A fleet-wide workflow rewrite in the standards
change would couple the policy decision to each project's rollout.

## DES-041: Design Shadow Gate

**Decision.** Use the published `punt-oo-ratchet==0.10.0` dev dependency and
declare responsibility layers for all current Python modules. Entry owns the
CLI and command presentation, application owns release phase orchestration and
audit coordination, adapters own concrete Git/GitHub, filesystem, wheel and
observability integrations, and domain owns values, contracts and pure policies.

Layer by responsibility, not package location. The `phases.shared` package mixes
pure argv classification (`hook_firing`), a process port (`ops`), process
execution (`command_runner`) and workflow orchestration (`pipeline`). These
belong to domain, domain, adapters and application respectively. `wheel_probe`
ships the concrete isolated-interpreter probe as well as parsing its response,
so it remains an adapter rather than being treated as only a value type.

**Alternatives.** A blanket layer for `phases.shared` would conceal those
boundaries. Gating all current findings would require clearing existing debt.
Instead, gate the merge-base verdict so existing debt remains visible without
blocking unchanged code.

**Outcome.** `make check-design` passes a literal environment-provided base ref
to the CLI, which computes its merge-base internally. PR CI captures successful,
empty and input-error output and appends it to the job summary even on failure.
The target runs `oo-ratchet design SRC --base-ref BASE --enforce` and takes the
scanner's exit status as the verdict: 1 when the change adds a finding of a
gate-capable rule (`layer-import`, `unlayered-module`, `thick-entry`,
`size-cap`, or `stateless-single-method` outside the adapters and entry
layers), 2 on a tool or input error, 0 otherwise. The existing OO, coupling and suppression gates remain independent constraints.
`make report` runs the full design scan non-fatally; its existing OO diagnostic
also continues on threshold findings so the design section is reached.
`make check` includes `check-design` but not `report`; bare `make` continues to
show help. Baselines remain unchanged. New unmatched modules produce tier-1
`unlayered-module` findings and fail the design gate. DES-050 adds the layers
and goal gates beside it.

## DES-001: Plugin Dev/Prod Namespace Isolation

**Date:** 2026-02-22
**Status:** SETTLED
**Topic:** How plugin authors test local changes alongside marketplace installs

### Design

The working tree's `plugin.json` uses `name: "<project>-dev"` (e.g.
`punt-dev`). The marketplace uses `name: "<project>"` (e.g. `punt`). Developers
launch with `claude --plugin-dir plugin` to load both plugins simultaneously.
The `-dev` suffix at the plugin name level isolates all extension points:
commands, MCP tools, skills, agents, hooks.

Each prod command has a `-dev` variant that runs via
`uv run --directory ${CLAUDE_PLUGIN_ROOT}/..` against the working tree code.
The `/..` is required since DES-025: `${CLAUDE_PLUGIN_ROOT}` is the `plugin/`
subdirectory, which carries no `pyproject.toml`.

At release time, `scripts/release-plugin.sh` swaps the plugin name to prod and
removes `-dev` commands. `scripts/restore-dev-plugin.sh` restores dev state
after tagging.

`punt audit` enforces: plugin name has `-dev` suffix, release/restore scripts
exist, every prod command has a `-dev` variant.

### Why

Plugin authors need to test local changes without waiting for marketplace
publish cycles. The marketplace-installed plugin and the local working tree
must coexist in the same session without name collisions.

`--plugin-dir <dir>` is the documented, supported mechanism for loading plugins
from a local directory. CWD auto-discovery is unreliable when marketplace
plugins exist. The directory named must be the one holding
`.claude-plugin/plugin.json` — since DES-025 that is `plugin/`, not the repo
root, so a dev session resolves `${CLAUDE_PLUGIN_ROOT}` exactly the way a
`git-subdir` install does.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| CWD auto-discovery | Does not reliably load local plugins when marketplace plugin exists. Tested extensively 2026-02-22. |
| Dual manifest (`plugin-dist.json`) | Overengineered. Extra JSON files in `.claude-plugin/` are ignored — only `plugin.json` is loaded. |
| Command-level isolation only (same plugin name) | Plugin name prefixes everything (commands, MCP tools, skills). Same name = same namespace = collision. |
| `claude plugin install` from local path | Requires a marketplace directory structure. No direct local install path exists. |
| `claude plugin marketplace add` for local dir | Expects `marketplace.json`, not `plugin.json`. Wrong abstraction level. |

## DES-002: Claude CLI Over Config File Editing

**Date:** 2026-02-22
**Status:** SETTLED
**Topic:** How to manage Claude Code configuration (plugins, MCP servers, settings)

### Design

Always use `claude plugin`, `claude mcp`, and other CLI subcommands to manage
Claude Code configuration. Never hand-edit `installed_plugins.json`,
`enabledPlugins`, MCP config, or other internal JSON files.

When commands need to be run but can't be executed inside a session (nested
`claude` is not supported), ask the user to run them in a separate terminal.

### Why

Internal JSON file formats are undocumented, change between versions, and have
subtle semantics (e.g. `enabledPlugins: {}` may disable rather than enable).
The CLI commands handle these details correctly and are the supported interface.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| Direct JSON editing | Fragile, format undocumented, caused multiple debugging sessions (2026-02-22). |
| Guessing at file paths and formats | Different Claude Code versions store config differently. Only the CLI knows current format. |

## DES-003: Marketplace Installs from HEAD, Not Tags

**Date:** 2026-02-27
**Status:** SETTLED
**Topic:** Why marketplace installs can silently ship dev artifacts and the systemic fix

### Root Cause

Claude Code marketplace installs clone HEAD of the default branch, not the version tag. When a marketplace entry has no `source.ref` field, `claude plugin install` resolves the `version` field for display only — the git clone targets HEAD.

This is invisible when HEAD and the tag are the same commit. It becomes a breaking defect when they diverge — which is exactly what dev/prod namespace isolation (DES-001) does. The release workflow pushes three commits in sequence:

```text
main:  ... → [release] → [prepare: name=<project>] → [restore: name=<project>-dev]
                              ↑ tag vX.Y.Z                  ↑ HEAD
```

The tag points to the prepare commit (prod name). HEAD points to the restore commit (dev name). The marketplace installs HEAD — so every user gets the dev plugin.

### Consequences of Installing the Dev Plugin

1. Plugin loads as `<project>-dev`, not `<project>`
2. Session-start hook detects dev mode, skips command deployment
3. No top-level slash commands (e.g. `/notify`, `/say`)
4. User sees only namespaced dev commands (e.g. `/tts-dev:notify`)
5. Tool permission auto-allow writes the dev pattern

The plugin technically works — MCP server starts, tools function — but the UX is wrong. The user has no idea they're running a dev build.

### Why This Wasn't Caught

1. The developer uses an editable install + `--plugin-dir .`, so the dev name is expected
2. The release script round-trip test verified the scripts work, not the installed artifact
3. No test installs from the marketplace after release — verification tests PyPI, not the plugin
4. Other projects with the same pattern hadn't cut a release since adopting it, so their HEAD happened to be correct

### Fix (Two Parts)

**Part 1: Pin `source.ref` in marketplace.json.**

Every marketplace entry must specify the release tag:

```json
{
  "name": "tts",
  "source": {
    "source": "github",
    "repo": "punt-labs/tts",
    "ref": "v0.4.0"
  },
  "version": "0.4.0"
}
```

This is required for any project where HEAD of main may diverge from the release tag — which is every project using dev/prod namespace isolation, and arguably every project where post-release commits exist.

**Part 2: Refresh the marketplace clone before plugin install.**

Pinning `source.ref` in the remote marketplace.json only helps when the local clone has the pin. Existing users whose marketplace clone predates the pin see the old marketplace.json without `source.ref` — and `claude plugin install` resolves HEAD again.

The installer must refresh the marketplace clone before running `claude plugin install`, using the supported CLI command:

```bash
claude plugin marketplace update "$MARKETPLACE_NAME" 2>/dev/null || true
```

This uses `claude plugin marketplace update` rather than operating on the clone directly, consistent with DES-002 (CLI over config file editing). New users get a fresh clone. Existing users get the latest `source.ref` pins.

### Rules

1. **Every marketplace entry MUST have `source.ref` pinned to the release tag.** The release workflow marketplace bump step must update both `version` and `ref`.
2. **Every installer MUST refresh the marketplace clone before `claude plugin install`.** Run `claude plugin marketplace update punt-labs` so existing users pick up ref pins.

### Alternatives Considered

| Alternative | Why Rejected |
|-------------|-------------|
| Don't push restore commit to main | Breaks the dev workflow — developer's working tree would have prod name, defeating namespace isolation |
| Tag HEAD instead of the prepare commit | Tag would include dev artifacts; marketplace clones the tag and gets dev name anyway |
| File a Claude Code bug to resolve `version` → tag | Correct long-term fix, but we can't control Claude Code's release timeline; `ref` is the available mechanism now |
| Keep main always prod-ready, dev on branches | Every feature branch would need manual plugin.json swap; error-prone, defeats the automation |
| Only pin `source.ref`, skip refresh | Existing users with stale clones never see the pin — install still resolves HEAD |

### Affected Projects

All projects with a marketplace entry and `install.sh` / CLI `install` subcommand: tts, biff, punt-kit. Pure plugins (dungeon, prfaq, z-spec) rely on `claude plugin install` directly — they need correct `source.ref` but have no installer to add a refresh step.

### Discovery Chain

1. User installed tts v0.4.0 from marketplace, saw `/tts-dev:notify` instead of `/notify`
2. Checked installed plugin cache: `name: "tts-dev"`, commit was the restore commit
3. Compared to v0.4.0 tag: correct prepare commit with `name: "tts"`
4. Confirmed: marketplace installed HEAD, not tag
5. Added `source.ref` to all marketplace entries, nuked cache, reinstalled — correct
6. Discovered stale clone problem: existing users whose clone predates the ref pin still get HEAD
7. Added `_refresh_marketplace()` to tts installer — pulls latest marketplace.json before install

## DES-004: Three-Tier Permission Scheme

**Date:** 2026-02-27
**Status:** SETTLED
**Topic:** How Claude Code agent permissions are structured across all Punt Labs projects

### Design

Agent permissions use a three-tier model: **allow** (auto-approved, no prompt),
**prompt** (user approves each time, the default), and **deny** (blocked
entirely, cannot be overridden even with explicit approval).

Permissions are split across two files based on portability:

- **`settings.json`** (checked into git) — portable permissions that apply to
  all collaborators: MCP plugin wildcards, build tool Bash commands, skill
  permissions, WebFetch domain allowlists, and deny rules.
- **`settings.local.json`** (gitignored) — machine-specific permissions tied to
  local paths: `Read`/`Edit`/`Write` with absolute or `~` paths, OS-specific
  commands (e.g. `Bash(say:*)` on macOS), temp directory access.

Deny rules cover four categories:

1. **Destructive operations** — `rm -rf /`, `rm -rf ~`, `dd`
2. **Privilege escalation** — `sudo`, `su`
3. **Network access** — `curl`, `wget`, `ssh`, `scp`, `ftp`, `tftp`, `nc`,
   `netcat`, `ncat`, `telnet`, `socat`
4. **Secrets and environment** — `Edit(.env)`, `Edit(.envrc)`,
   `Bash(direnv allow:*)`

Path-scoped rules use `Edit(path)` only — it covers Write, Edit, MultiEdit,
and NotebookEdit. `Write(path)` matches nothing and warns at every session
start, so the seeder never emits it and `punt init` rewrites any it finds.

The standard is codified in `standards/permissions.md` and enforced by
`punt audit`.

### Why

The goal is enabling safe autonomous development. An agent running `/punt:auto autopilot`
(DES-005) must be able to perform routine operations — git, tests, lint, PRs —
without permission prompts, while being structurally prevented from destructive
or exfiltration-capable operations.

**Allow tier** eliminates friction for safe, reversible operations. Every tool
call that isn't explicitly allowed or denied falls into the prompt tier, which
is the safety net — the narrowest set of operations get auto-approved, not the
broadest.

**Deny tier** provides a hard floor. These aren't "things the user probably
doesn't want" — they're operations that should never happen in an automated
development context. Network tools are denied because an agent with `curl` or
`nc` can exfiltrate repository contents, secrets, or environment variables.
Allowed interpreters (e.g. `python3`, `uv run`) can still make network calls
programmatically — the deny list prevents direct invocation, not all possible
access. This is a guardrail, not a sandbox.

**File split** ensures collaborators get consistent safety rules (deny rules
travel with the repo) while allowing machine-specific path permissions to vary.
A developer on macOS with files at `/Users/alice/` doesn't pollute the shared
config that a Linux developer with `/home/bob/` needs to work.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| Single `settings.json` with all permissions | Local absolute paths would differ per machine. Checking them in forces either conflicts or lowest-common-denominator paths. |
| Prompt tier for dangerous operations (no deny) | An agent can be socially engineered or hallucinate a reason to approve a destructive command. Deny removes the possibility entirely. |
| Broad deny list (deny `python3`, `uv`, etc.) | Over-restricting kills the autonomous workflow. The agent needs interpreters and build tools to function. Deny only what is categorically unsafe. |
| Per-command permission prompts during autopilot | Defeats the purpose. An autonomous loop that stops every 30 seconds for approval is not autonomous. |
| Allow `curl` for API testing | Opens exfiltration surface. Use `WebFetch` (domain-restricted, read-only) or MCP tools instead. |

### Rules

1. Every project MUST have both `settings.json` (checked in) and
   `settings.local.json` (gitignored).
2. `settings.local.json` MUST be in `.gitignore`.
3. No absolute or `~` paths in `settings.json`.
4. All deny rules from `standards/permissions.md` MUST be present in every
   project's `settings.json`.
5. All MCP plugin wildcards MUST be in `settings.json`.

## DES-005: Autopilot Command Structure

**Date:** 2026-02-27
**Status:** SETTLED
**Topic:** How the autonomous development loop is structured for safety and continuous flow

### Design

The `/punt:auto autopilot` playbook runs a continuous bead-driven development cycle. It
picks beads from `bd ready`, implements them, opens PRs, waits for CI and
Copilot review, merges via the MCP API, and immediately continues to the next
bead without pausing for user confirmation.

Key structural decisions:

1. **Worktree-first**: On first iteration, check `/who` for other active
   sessions. If any exist, enter a worktree to avoid interfering with their
   working tree. One worktree per session — branch freely inside it for each
   PR.

2. **Blocking CI and review**: After opening a PR, the agent backgrounds
   `gh pr checks <N> --watch` (which blocks until all checks resolve) and
   requests Copilot review via the MCP tool. The agent does not proceed to
   merge until both CI passes and Copilot feedback is addressed.

3. **MCP merge, never `gh pr merge`**: Merging uses
   `mcp__github__merge_pull_request` (API-only, no local git side effects).
   `gh pr merge` attempts to checkout main locally, which fails inside a
   worktree and leaves the working tree in an inconsistent state.

4. **Command-level `allowed-tools`**: The command's YAML frontmatter declares
   `allowed-tools` — the set of tools the agent may use without per-call
   prompts during that command's execution. This is a subset of the session's
   `settings.json` allow list. The session allow list is the outer boundary;
   the command frontmatter temporarily auto-approves tools within that boundary.
   Deny rules cannot be overridden by either mechanism.

5. **Project-agnostic quality gates**: The command references "the project's
   quality gates as defined in its CLAUDE.md" rather than hardcoding specific
   linters or test commands. This lets the same command work across Python,
   Node.js, Swift, and plugin projects.

6. **Continuous flow**: After merging a PR and closing a bead, the agent
   immediately picks the next bead. It does not ask "Ready for the next bead?"
   The user interrupts when they want to stop.

### Why

The purpose of autopilot is to let an agent complete a queue of well-defined
beads while the developer is away or working on something else. Every design
choice serves either **safety** (preventing irreversible mistakes) or
**continuity** (minimizing interruptions that break the flow).

**Worktree-first** prevents a common class of accidents: two sessions modifying
the same working tree simultaneously. Git worktrees give each session an
isolated copy of the repo. The agent branches freely inside its worktree, and
cleanup is deferred to `/exit` (never from inside the worktree, which would
invalidate the session's cwd).

**Blocking on CI and Copilot** is the most important safety gate. Without it,
an agent could merge broken code or code that Copilot flagged. The
`gh pr checks --watch` command is intentionally blocking — it's not a
suggestion to check later, it's a hard gate.

**MCP merge** avoids a known failure mode. `gh pr merge` has local side effects
(attempts to checkout and pull main) that fail in worktrees and can corrupt
git state. The MCP tool is a pure API call with no local consequences.

**Command-level `allowed-tools`** creates a two-layer permission model. The
session permissions define what's possible. The command permissions define
what's frictionless. An agent running `/punt:auto autopilot` can use `git`, `gh`, `bd`,
and build tools without prompts, but cannot use `curl` or `sudo` even if it
wanted to — those are denied at the session level.

**Continuous flow** is a deliberate UX choice. Asking for confirmation between
beads turns an autonomous loop into a supervised one. The beads themselves are
the user's pre-approved work items — picking them off a queue doesn't require
additional approval.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| Always use worktrees (no direct branch option) | Unnecessary overhead when the agent is the only active session. Worktrees add complexity (detached HEAD, can't checkout main branch). |
| Non-blocking CI check (proceed optimistically) | Merging before CI passes can break main. The whole point of the PR workflow is gating on checks. |
| `gh pr merge` with workaround scripts | Fragile. The underlying issue is that `gh` has local side effects. Using the API directly eliminates the problem class. |
| Hardcoded quality gates per language | Breaks when a project has custom gates. Referencing CLAUDE.md means the command adapts to any project. |
| Ask user between beads | Defeats autonomous flow. The user queued the work — the agent should execute it continuously. |
| Skip Copilot review for small changes | No exemptions. Small changes can have large consequences. The review cost is low (automated, takes minutes). |

### Interaction with DES-004

The permission scheme (DES-004) and the autopilot command are co-designed. The
deny rules establish a hard safety floor that autopilot cannot breach. The
allow rules eliminate permission prompts for the operations autopilot needs. The
command's `allowed-tools` frontmatter is the final layer — it declares exactly
which allowed tools the agent will use during the loop, making the scope of
autonomous action explicit and auditable.

## DES-006: Stdin Protection in `curl | sh` Installers

**Date:** 2026-02-28
**Status:** SETTLED
**Topic:** Why `curl | sh` installers silently stop executing after certain commands

### Root Cause

When a shell script runs via `curl -fsSL ... | sh`, the shell reads the script
from stdin (the pipe). Child processes inherit the shell's stdin by default. Any
child that reads from stdin — even one byte — consumes bytes from the pipe,
starving the shell of the remaining script.

The script silently stops executing at the point where a child consumed stdin.
There is no error, no signal, no indication that the script was truncated. The
exit code is 0 if the consuming command succeeded.

### Commands That Consume Stdin

| Command | Why it reads stdin | Evidence |
|---------|-------------------|----------|
| `claude` (any subcommand) | Claude CLI checks for interactive input, reads pipe data | Confirmed: `echo \| { claude plugin list; cat; }` hangs |
| `ssh` | Reads passphrase, host key confirmation, or pipe data | Standard behavior; `-n` flag exists for this reason |
| `read` | Explicitly reads from stdin | Shell builtin |
| `cat` (no args) | Reads from stdin when no file argument | Standard behavior |

### The Failure Pattern

A typical installer runs marketplace operations (which call `claude`) before
the plugin install step:

```bash
claude plugin marketplace update "$NAME"    # ← consumes remaining script bytes
claude plugin install "$PLUGIN@$NAME"       # ← never reached
<tool> doctor                               # ← never reached
```

The marketplace update succeeds and exits 0. The shell tries to read the next
line of the script from stdin, but the pipe is exhausted. The script ends.

### Fix

Redirect stdin to `/dev/null` on every command that may consume stdin:

```bash
claude plugin marketplace update "$NAME" < /dev/null
claude plugin install "$PLUGIN@$NAME" < /dev/null
claude plugin list < /dev/null | grep -q "$PLUGIN"
ssh -n -o BatchMode=yes -T git@github.com 2>&1 | grep -q "authenticated"
```

The `< /dev/null` redirect is per-command, not global. A global redirect
(`exec < /dev/null`) would break commands that legitimately need stdin (though
install scripts typically have none).

For `ssh` specifically, the `-n` flag is equivalent to `< /dev/null` and is the
idiomatic way to prevent stdin consumption.

### Rules

1. **Every `claude` command in an install script MUST have `< /dev/null`.**
   This includes `claude plugin list`, `claude plugin install`,
   `claude plugin uninstall`, `claude plugin marketplace add`,
   `claude plugin marketplace update`, and `claude plugin marketplace list`.
2. **Every `ssh` command in an install script MUST use `-n`.**
3. **Test install scripts via `curl | sh`**, not `sh install.sh`. Direct
   execution does not reproduce the stdin consumption failure because stdin is
   a terminal, not a pipe.

### Discovery Chain

1. User ran `curl | sh` installer for tts — installed the binary but plugin
   install step never executed
2. Compared working installer (punt-kit, where SSH check came before `claude`
   commands) to broken ones (tts/biff/quarry, where `claude marketplace update`
   came first)
3. Confirmed: running `sh install.sh` directly worked fine (stdin is terminal)
4. Confirmed: `echo | { claude plugin list; cat; }` produced no output from
   `cat` — `claude` consumed the pipe
5. Applied `< /dev/null` to all `claude` and `ssh` commands across 6 repos
6. Verified: full `curl | sh` install-all now completes all steps

### Affected Projects

All projects with `install.sh`: tts, biff, quarry, punt-kit, claude-plugins.
Also `install-all.sh` in punt-kit (calls `claude` directly for pure plugin
installs).

## DES-007: Pure Plugin Release Tags

**Date:** 2026-02-28
**Status:** SETTLED
**Topic:** Why marketplace installs fail for pure plugins that use dev/prod naming without release tags

### Root Cause

DES-001 established the dev/prod namespace pattern: working tree uses
`name: "<project>-dev"`, release tags use `name: "<project>"`. DES-003
established that marketplace entries must pin `source.ref` to the release tag.

For CLI + plugin hybrids (tts, biff, punt-kit), `scripts/release-plugin.sh`
handles the name swap and tagging as part of the release workflow. Pure plugins
(dungeon, prfaq, z-spec) have no PyPI artifact and no release scripts — the
version was bumped manually but the tag was never created.

When the marketplace entry pins `source.ref: "v0.1.3"` but the tag `v0.1.3`
does not exist in the repo, `claude plugin install` fails silently. The error
is suppressed by the `2>/dev/null` in install-all.sh's pure-plugin loop.

### Fix

Pure plugins that use dev/prod naming must follow the same swap-tag-restore
pattern as hybrid projects, even without release scripts:

```bash
# 1. Swap to prod name
# Edit plugin.json: "name": "<project>"
git add plugin/.claude-plugin/plugin.json
git commit -m "chore: swap plugin name <project>-dev → <project> for release"

# 2. Tag
git tag vX.Y.Z

# 3. Restore dev name
# Edit plugin.json: "name": "<project>-dev"
git add plugin/.claude-plugin/plugin.json
git commit -m "chore: restore dev plugin state"

# 4. Push both commits and the tag
git push origin main vX.Y.Z
```

The tag points to the swap commit (prod name). HEAD points to the restore
commit (dev name). The marketplace clones at the tag and gets the correct name.

### Rules

1. **Every marketplace `source.ref` MUST point to an existing tag.** If the
   tag does not exist, the marketplace install fails silently.
2. **Pure plugins using dev/prod naming MUST create tags with the prod name.**
   The tag commit must have `plugin.json` with `name: "<project>"`, not
   `name: "<project>-dev"`.
3. **The release workflow for pure plugins is: swap → tag → restore → push.**
   This is the same as hybrid projects, minus the PyPI steps.
4. **Consider adding `scripts/release-plugin.sh` to pure plugins** if the
   project will have multiple releases. The manual swap is error-prone.

### Discovery Chain

1. `install-all.sh` reported dungeon install failure
2. Added `uninstall` before `install` (idempotency) — still failed
3. Checked dungeon repo: zero tags existed
4. Marketplace entry referenced `v0.1.3` — tag did not exist
5. Created tag with prod name at HEAD, pushed — install succeeded

## DES-008: install.sh VERSION Pinning

**Date:** 2026-03-09
**Status:** SETTLED
**Topic:** Why `install.sh` must declare `VERSION="X.Y.Z"` and how the release CLI bumps it

### Root Cause

The `punt release` CLI (Phase 2: version bump) updated `pyproject.toml`, `__init__.py`,
`plugin.json`, and `CHANGELOG.md` — but never touched `install.sh`. After a release,
`install.sh` still contained the previous version's `VERSION="X.Y.Z"` pin.

This caused two problems:

1. **install-all.sh SHA pinning installs the wrong version.** `install-all.sh` pins each
   project's `curl` URL to a specific commit SHA. The SHA points to the tag commit, which
   includes the updated `pyproject.toml` but the stale `install.sh`. Users who run
   `install-all.sh` get the old version.

2. **The "prepare plugin for release" commit has stale install.sh.** The release workflow
   creates a "prepare" commit (swap plugin name to prod), tags it, then creates a "restore"
   commit. The prepare commit bumps `plugin.json` version but not `install.sh` VERSION —
   so the tagged install script installs the wrong version.

### Fix

Added `install.sh` VERSION bump to `_phase2_version_bump()` in `release.py`:

```python
# Bump install.sh VERSION pin
content = install_sh.read_text()
new_content = re.sub(
    r'^(VERSION=")[^"]*(")',
    rf"\g<1>{version}\2",
    content,
    count=1,
    flags=re.MULTILINE,
)
```

The regex matches `VERSION="..."` and replaces the version string. Scripts without a
VERSION pin are left unchanged (the regex does not match).

### Rules

1. **Every `install.sh` that uses `uv tool install "$PACKAGE==$VERSION"` must declare
   `VERSION="X.Y.Z"` near the top.** The release CLI bumps this automatically.
2. **Scripts without a VERSION pin are non-deterministic.** They install whatever is latest
   on PyPI, which may not match the SHA pinned in `install-all.sh`. As of v0.6.0, quarry
   is the only remaining project without a VERSION pin.
3. **The release workflow verification step (Step 5b in `release.md`) checks that the
   VERSION pin at the tagged SHA matches the release version.**

### Discovery Chain

1. `install-all.sh` output showed vox installing 1.2.3 instead of 1.2.4
2. Checked vox `install.sh` at the tagged SHA — `VERSION="1.2.3"` (stale)
3. Traced to `release.py` `_phase2_version_bump()` — no install.sh handling
4. Same issue confirmed in lux: `VERSION="0.5.1"` instead of `0.5.2`
5. Fixed `release.py`, added tests, manually fixed vox and lux install.sh files
6. Updated `release.md` verification to check VERSION pins at tagged SHAs

## DES-009: Building Block Hook Ownership

**Date:** 2026-03-09
**Status:** SETTLED
**Topic:** Which plugin owns the hook reaction to a shared Claude Code event

### Design

Each building block owns its own sensory reaction to generic Claude Code
lifecycle events. Consumers add domain-specific context, not duplicate
generic reactions.

| Building block | Owns | Does NOT own |
|---------------|------|-------------|
| **Vox** | Audio reactions: Stop summary, prompt ack, subagent announce, session farewell, permission chimes | Speaking biff messages, narrating z-spec results |
| **Lux** | Display mode toggle, scene lifecycle, interaction handling | Deciding what to display — consumers call `show()` |
| **Biff** | Messaging reactions: PR announce via /wall + /write, unread message check, plan enforcement | Speaking or displaying anything — uses vox/lux as renderers |
| **Quarry** | Knowledge capture: codebase index, WebFetch ingest, compaction transcript, knowledge hints | Rendering search results visually — uses lux as renderer |

**Rule 1: Each building block reacts independently to shared events.**
PR creation is a generic Claude Code event. Vox may speak "PR created."
Biff may suggest `/wall`. Lux waits for a consumer to call `show()`.
These reactions fire in parallel and are additive.

**Rule 2: Building blocks do not call each other for generic events.**
Biff does not call vox to speak on PR creation. Vox speaks on its own
if it's enabled. This prevents duplicate announcements.

**Rule 3: Consumers add domain-specific narration and display.**
Only z-spec can say "Model check passed: 10K states, all visited" —
that's domain knowledge vox doesn't have. Only quarry can compose search
result tables for lux. Domain context flows from consumer to building
block, not the other way.

### Why

During Z specification modeling of biff, vox, quarry, and lux, we
discovered that multiple plugins hook the same Claude Code events
(e.g., PostToolUse on `create_pull_request`). Without ownership rules:

- Biff's `pr-announce.sh` suggests `/wall` + `/write`
- Vox could speak "PR created"
- If biff ALSO tried to speak via vox, we'd get duplicate announcements

The ownership model eliminates this class of bug by giving each building
block a clear lane: vox owns audio, biff owns messaging, quarry owns
knowledge, lux owns display (when asked).

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| Single orchestrator for shared events | Over-couples plugins. Each plugin should work independently. |
| Consumers own all reactions (building blocks are passive) | Vox without consumers does nothing on `/vox y` — bad user experience. Building blocks need their own default behaviors. |
| Building blocks coordinate with each other | Violates integration.md: arrows are unidirectional, building blocks never know about consumers. |

### Impact

Three beads were moved from lux (building block) to their correct
consumer projects: beads board refresh → biff, PR dashboard → biff,
quarry search display → quarry. Lux retains only `lux-t1p` (display
mode toggle).

New standard bead `punt-kit-qcs` tracks updating hooks.md and
integration.md with this decision.

## DES-010: Vox vs Lux Activation Asymmetry

**Date:** 2026-03-09
**Status:** SETTLED
**Topic:** Why `/vox y` activates vox's own behavior but `/lux y` only signals consumers

### Design

Vox and lux have asymmetric activation semantics despite both being
building blocks.

**`/vox y`** means "vox, do your thing." Vox has default behaviors that
fire automatically: Stop summary speech, permission chimes, vibe signal
accumulation. A user who installs only vox and types `/vox y` gets a
working product.

**`/lux y`** means "consumers, render visually." Lux has no default
behavior — an empty display window isn't useful. Lux needs a consumer
(biff for beads board, quarry for search results, z-spec for state
diagrams) to call `show()`. The mode flag is an L3 state signal that
consumers check before rendering.

### Why

The asymmetry reflects a fundamental difference in the building blocks:

- **Audio has useful defaults.** Speaking a summary when Claude finishes
  is valuable regardless of what Claude was doing. The content is
  generic (Claude writes it), the rendering is vox's job.

- **Display has no useful defaults.** Showing an empty window, a blank
  dashboard, or a random table is not useful. The content must come from
  a domain owner who knows what data to show and how to structure it.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| Symmetric: both activate own behavior | Lux has no own behavior to activate. An empty window is not a product. |
| Symmetric: both only signal consumers | `/vox y` with no reaction is confusing. Users expect voice when they enable voice. |
| Lux auto-displays a session dashboard | Requires lux to know about beads, git, biff — violates building block boundary. |

## DES-011: Formal Z Specification for Hook State Machines

**Date:** 2026-03-09
**Status:** SETTLED
**Topic:** Using Z specifications to model and verify hook integration state machines

### Design

Each Punt Labs tool with non-trivial hook state maintains a Z
specification that models its state machine as a Layer 2 extension of
the base Claude Code state machine. Specifications are type-checked with
fuzz and model-checked with probcli.

The base model (`z-spec/examples/claude-code.tex`) captures Claude
Code's session lifecycle, tool execution pipeline, subagent
coordination, and hook events. Layer 2 models extend it per tool:

| Model | File | States | Transitions | Key Property |
|-------|------|--------|-------------|-------------|
| Base | `claude-code.tex` | 329K | 1.1M | All 8 invariants hold |
| Biff | `claude-code-biff.tex` | 161K | 789K | Plan + bead before editing |
| Vox | `claude-code-vox.tex` | 11K | 48K | No infinite Stop loop |
| Quarry | `claude-code-quarry.tex` | 5K | 23K | WebFetch dedup, compaction lifecycle |
| Lux | `claude-code-lux.tex` | 10K | 56K | Scene requires display |

Each spec includes an **Implementation Validation** section that
cross-references every Z operation against its hook/script/handler,
identifying gaps.

### Why

During the first round of modeling, we found:

- **3 dead handlers in quarry** — Python handlers implemented but never
  wired to hooks.json. All three were P1 bugs (SessionStart sync,
  WebFetch capture, PreCompact transcript capture).
- **1 invariant bug in vox** — `stopHookActive` constraint was too
  strict, preventing the decision-block speak phase. Found in seconds
  by the model checker.
- **2 ghost states in the base model** — `spStarting` and `spEnding`
  declared but unreachable. Caused spurious deadlocks in model checking.
- **1 context overflow deadlock** — context-appending operations could
  deadlock when the context window was full. Fixed with truncating
  append.

These bugs are invisible to testing (the hooks don't have tests) and
to manual review (the wiring gaps span multiple files). The Z spec
catches them structurally.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| Informal state diagrams | Cannot verify invariants. Box-and-arrow diagrams miss edge cases. |
| Property-based testing | Tests the implementation, not the design. We need to verify the design *before* building. |
| No formal model | The wiring bugs in quarry would have remained undiscovered. |
| Full composition (all tools in one spec) | State space explosion. Per-tool Layer 2 models keep model checking feasible (~5min per spec). |

## DES-012: Change-Driven Profile Propagation

**Date:** 2026-03-09
**Status:** SUPERSEDED by DES-013 (2026-03-12)
**Topic:** Why the public install URL went stale between punt-kit releases and the automated fix

### Root Cause

The propagation chain for the public install URL has three hops:

```text
Child release (biff, vox, lux, quarry)
  → punt-kit: /punt release bumps install-all.sh SHAs, merges PR to main
    → .github: propagate.yml updates profile README with new install-all.sh SHA
```

Hop 3 only fired when punt-kit itself released — the `.github` repo's
`propagate.yml` required a `tag` input pointing to a punt-kit release tag.
Between punt-kit releases, child project SHA bumps landed on main but the
profile README still pointed to the old punt-kit release SHA.

Result: users who followed the public install URL got stale `install-all.sh`
with old child SHAs, causing version downgrades (e.g. vox 1.2.4 → 1.2.0,
lux 0.5.2 → 0.4.0).

### Fix (Two Parts)

**Part 1: New workflow in punt-kit (`propagate-profile.yml`).**

Triggers on push to main when `install-all.sh` changes. Dispatches the
`.github` repo's `propagate.yml` with the commit SHA:

```yaml
on:
  push:
    branches: [main]
    paths: [install-all.sh]
```

This fires on every `install-all.sh` change — whether from `/punt release`
propagation PRs or manual edits. The trigger is change-driven, not
release-driven.

Both workflows use `secrets.PROPAGATE_TOKEN` (a fine-grained PAT) for
three reasons:

1. **Cross-repo dispatch**: `github.token` is scoped to the current repo
   and cannot dispatch workflows in other repos.
2. **CI triggering on PRs**: GitHub suppresses workflow triggers from events
   created by `GITHUB_TOKEN` (anti-recursion guard). If the propagation
   workflow pushes a branch and creates a PR using `GITHUB_TOKEN`, the CI
   workflows (lint, test, docs) never trigger on that PR. Auto-merge then
   blocks forever waiting for required status checks that will never arrive.
   Using a PAT for checkout (which sets git push credentials) and PR creation
   ensures CI fires normally.
3. **Cascade triggering**: The same suppression applies to merges. If a
   propagation PR auto-merges using `GITHUB_TOKEN`, the resulting push to
   main won't trigger downstream workflows like `propagate-profile.yml`.

The PAT must be configured as a repo secret (not org secret) on each repo
that runs propagation workflows. Required permissions:

| Permission | Access | Why |
|------------|--------|-----|
| Actions | Read and write | Dispatch workflows in other repos |
| Contents | Read and write | `enablePullRequestAutoMerge` GraphQL mutation requires it |
| Pull requests | Read and write | Create PRs, enable auto-merge |

**Critical:** `Contents: Write` is required for `enablePullRequestAutoMerge`
even though it appears to be a pull request operation. Without it, the mutation
returns "Resource not accessible by personal access token" with no indication
of which permission is missing.

**Part 2: Modified `.github` propagate.yml to accept SHA input.**

Added optional `sha` input alongside existing `tag` input. SHA takes
precedence when both are provided. Branch naming uses tag if available,
otherwise SHA prefix.

The tag path still works for punt-kit releases. The SHA path handles
inter-release propagation from child projects.

### Why Change-Driven, Not Release-Driven

The previous model assumed the profile only needed updating on punt-kit
releases. This was wrong — child project releases change `install-all.sh`
on main without a punt-kit release. The gap window between a child release
and the next punt-kit release could be days or weeks, during which the public
URL served stale content.

Change-driven propagation closes this gap by reacting to the actual file
change, regardless of what caused it.

### Propagation Chain (Complete)

```text
Child release (e.g. vox v1.3.0)
  → punt-kit: /punt release Phase 8 bumps install-all.sh SHA, creates PR
    → punt-kit CI: PR merges to main
      → punt-kit: propagate-profile.yml fires (install-all.sh changed)
        → .github: propagate.yml creates PR to update profile README SHA
          → .github CI: PR auto-merges
            → Public URL serves current install-all.sh
```

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| Bundle profile update into `/punt release` Phase 8 | Only fires on punt-kit releases, same gap. Child releases still orphaned. |
| Cron job to sync profile SHA | Unnecessary polling. The change event is available — react to it. |
| Single workflow that does both install-all.sh bump and profile update | Mixes concerns across repos. Each repo owns its own propagation step. |
| Manual profile updates | Error-prone, already proved unreliable (the bug we're fixing). |

### Discovery Chain

1. User ran `install-all.sh` from the profile README URL — got vox 1.2.0 and lux 0.4.0 instead of 1.3.0 and 0.6.0
2. Traced profile README: SHA pointed to punt-kit v0.5.0 tag commit
3. v0.5.0 `install-all.sh` had old child SHAs — correct at release time, stale now
4. PR #50 fixed SHAs on main, but `.github` profile never updated
5. Root cause: `.github` `propagate.yml` only triggered on punt-kit release tags
6. Fix: new `propagate-profile.yml` in punt-kit, modified `propagate.yml` in `.github`
7. Propagation PRs auto-merge failed: `enablePullRequestAutoMerge` returned "Resource not accessible by personal access token"
8. Red herring: suspected org approval policy for fine-grained PATs — changing it had no effect
9. Actual root cause (two bugs):
   a. PAT missing `Contents: Read and write` — required by `enablePullRequestAutoMerge` despite being a PR operation
   b. Workflow used `GITHUB_TOKEN` for branch push and PR creation — GitHub's anti-recursion guard suppressed CI triggers, so required checks never ran and auto-merge blocked forever
10. Fix: added `Contents: Write` to PAT, switched all workflow steps to use `PROPAGATE_TOKEN`
11. Verified: `.github` PRs #20 and #21 auto-merged end-to-end (PAT enabled auto-merge → CI triggered → merge fired in ~36 seconds)

## DES-013: Local Sibling Propagation

**Date:** 2026-03-12
**Status:** SETTLED (push mechanism superseded by DES-016)
**Topic:** Why cross-repo propagation uses local git operations instead of GitHub Actions workflows

### Problem

The GitHub Actions propagation architecture (DES-012, v0.3.0–v0.7.1) dispatched
workflows in three repos, each creating and auto-merging PRs via
`PROPAGATE_TOKEN`. This failed on every release attempt with six distinct
failure modes: secret misconfiguration, merge conflicts, stale PRs, race
conditions, silent failures, and CI trigger suppression.

### Key Insight

All propagation targets are sibling directories in the workspace. The developer
has push access to all of them. Every propagation is a deterministic text
substitution. There is no need for remote workflows, secrets, PRs, or async
coordination.

### Design

Phase 8 of `punt release` performs direct `git commit && git push` on sibling
repos. Four sub-steps in fixed order:

| Sub-step | Target | What changes |
|----------|--------|-------------|
| 8a. install-all.sh | `../punt-kit` | Project's curl SHA → tag commit SHA |
| 8b. Marketplace | `../claude-plugins` | `version` + `source.ref` in marketplace.json |
| 8c. Profile | `../.github` | install-all.sh URL SHA in profile/README.md |
| 8d. Website | `../public-website` | `version` + `installCommand` SHA in projects.json |

Before modifying any sibling: resolve path, confirm `.git` exists, confirm on
`main`, confirm clean working tree, `git pull --ff-only`. If any check fails,
the release halts.

Each sub-step is idempotent — checks for a diff before committing. Re-running
after interruption skips completed steps.

Phase 9 runs read-only verification across all repos (tag, version consistency,
changelog, sibling artifacts, PyPI).

### Workspace Assumption

All required sibling repos must be checked out as direct children of the same
parent directory. The release tool resolves siblings via `root.parent / name`.
Required siblings for a full punt-kit release: `punt-kit` (self), `claude-plugins`,
`.github`. Optional: `public-website` (skipped gracefully if absent).

### Why

The local approach eliminates every failure mode of the remote approach:

- **No secrets**: push access is the developer's existing SSH/HTTPS credential.
- **No PRs**: direct push to main means no merge conflicts, no stale PRs.
- **No async**: operations are synchronous. If it fails, it stops immediately.
- **No race conditions**: 8a completes and pushes before 8c reads the result.
- **Deterministic**: regex substitution on local files. Same input → same output.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| GitHub Actions workflows with `PROPAGATE_TOKEN` | Failed on every release. Six distinct failure modes (see DES-012 history). |
| GitHub Actions with `GITHUB_TOKEN` | Cannot dispatch cross-repo workflows. CI trigger suppression blocks auto-merge. |
| Local propagation via PRs (not direct push) | Adds unnecessary complexity. The developer has push access; the sibling is on main with a clean tree. A PR adds a review step to what is a deterministic text substitution. |
| Clone siblings on-demand (not require checkout) | Slower, requires network access, and the developer should already have siblings for development. |
| Walk up directory tree to find siblings | Over-engineered. All Punt Labs repos are direct children of the same parent. Single-level lookup is sufficient. |

### What Was Deleted

| File | Repo |
|------|------|
| `.github/workflows/propagate.yml` | punt-kit |
| `.github/workflows/propagate-profile.yml` | punt-kit |
| `.github/workflows/propagate.yml` | claude-plugins |
| `.github/workflows/propagate.yml` | .github |
| `playbooks/release.yaml` | punt-kit |
| `PROPAGATE_TOKEN` secret | all repos (manual cleanup) |

## DES-014: Resume-From Version Detection

**Date:** 2026-03-12
**Status:** SETTLED
**Topic:** How `punt release --resume-from` determines the target version without explicit input

### Design

Version auto-detection uses two strategies based on whether this is a fresh
release or a resumed one:

- **Fresh release (`start == 1`)**: Derive version from CHANGELOG.md's
  `[Unreleased]` section using `_suggest_version()`. This computes the next
  version based on the change types present (breaking → major, feature → minor,
  fix → patch).

- **Resumed release (`start > 1`)**: Read version from `pyproject.toml` on
  disk. When resuming, the on-disk state is the source of truth — it may have
  been bumped by a previous Phase 2 run.

In all cases, the user can pass the version explicitly to override auto-detection.

### Why

The two strategies have complementary failure modes when Phase 2 (version bump)
is in an ambiguous state:

| Strategy | Phase 2 already ran | Phase 2 hasn't run |
|----------|--------------------|--------------------|
| Changelog (`start <= 2`) | **Dangerous**: empty Unreleased → wrong version → propagates to siblings | Correct: suggests next version |
| Pyproject (`start == 1`) | Correct: reads bumped version | **Safe**: reads old version → Phase 2 is a no-op → user retries with explicit version |

The changelog strategy's failure (wrong version silently propagated) is
irreversible and affects multiple repos. The pyproject strategy's failure
(visible no-op) is self-correcting. The design doc examples always show
explicit versions with `--resume-from`, reinforcing that auto-detection is
a convenience for fresh releases only.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| `start <= 2` (always use changelog) | Silent wrong version when Phase 2 already ran. This was the original Bugbot finding. |
| Detect whether Phase 2 ran (compare changelog vs pyproject) | Over-engineered for an edge case. Users should pass the version explicitly when resuming. |
| Require explicit version when resuming | Too restrictive. `--resume-from propagate` (Phase 8+) is the common recovery case, and pyproject.toml reliably has the right version by then. |

## DES-015: No Admin Bypass — Absolute Branch Protection

**Date:** 2026-03-13
**Status:** SETTLED
**Topic:** Why rulesets have zero bypass actors and no emergency override

### Design

Every repository in the org has a branch protection ruleset with **zero bypass
actors**. No one — including repository admins — can push directly to main. All
changes require a pull request. `current_user_can_bypass` evaluates to `never`
for every user.

Additionally, `required_review_thread_resolution` is `true` on every ruleset —
unresolved review comments block the merge button.

### Impact on Release Tool

DES-013's local propagation design assumed direct `git push origin main` to
sibling repos. With zero bypass actors, these pushes are rejected. The release
tool (Phases 4c, 4d, 4e, and 8) must be redesigned to create PRs instead of
direct pushes. This is tracked as a separate design decision.

### Why

Admin bypass was the last backdoor. With it enabled, any admin could push
directly to main, bypassing CI, code review, and conversation resolution. The
audit trail becomes unreliable — you cannot trust that every commit on main was
reviewed. Removing bypass makes the protection unconditional and trustworthy.

Emergency fixes are not slower — they just go through a PR. A minimal one-line
fix PR with CI passing takes under 5 minutes. The cost of that gate is far
lower than the cost of a bad direct push.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| Keep admin bypass for emergencies | Creates a permanent backdoor. "Emergency" is subjective. Bypass becomes habit. |
| Allow bypass with documentation requirement | Unenforceable. Commit message noting bypass is voluntary. |
| Org-level ruleset instead of per-repo | GitHub org rulesets require Enterprise plan. Per-repo rulesets work on all plans. |

## DES-016: PR-Based Release Flow

**Date:** 2026-03-13
**Status:** SETTLED
**Topic:** How `punt release` routes main-branch changes through PRs instead of direct push

### Problem

DES-015 removed all bypass actors from branch protection. `punt release` pushed
directly to main in 6 places (Phase 4c/d/e and Phase 8's
`_sibling_commit_push`). These pushes are now rejected. Tag pushes
(`refs/tags/*`) still work because rulesets only target `refs/heads/main`.

### Design

All main-branch changes go through PRs. Required approvals = 0, so CI passing
is the only gate. A reusable `_pr_merge` helper encapsulates: push branch,
create PR (idempotent), wait for CI, squash-merge, update local main.

Phase structure expanded from 9 to 11:

| Phase | Name | Change |
|-------|------|--------|
| 1 | preflight | Unchanged |
| 2 | bump | Now creates `release/vX.Y.Z` branch |
| 3 | build | Unchanged (runs on branch) |
| 4 | release-pr | **New**: plugin swap + PR merge (replaces old tag+push) |
| 5 | tag | **Extracted**: tags main HEAD, pushes tag only |
| 6 | ci | Was Phase 5 |
| 7 | github-release | Was Phase 6 |
| 8 | pypi | Was Phase 7 |
| 9 | post-release | **New**: dev restore + README SHA bump via PR |
| 10 | propagate | Was Phase 8, now uses PRs via `_sibling_pr_merge` |
| 11 | verify | Was Phase 9 |

Hybrid plugin lifecycle preserved: tagged commit has prod plugin state (Phase 4
squash-merges prod state, Phase 5 tags it), dev state restored via Phase 9 PR.

### Supersedes

DES-013's "direct push" propagation design. The workspace assumption and
sibling validation are preserved; only the push mechanism changed (PR instead
of direct `git push origin main`).

### Why

Zero bypass actors (DES-015) means no user can push to main. PRs with 0
required approvals still enforce CI. The cost is ~2 minutes per PR (CI run +
merge), acceptable for a release that already takes 20+ minutes.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| Re-enable admin bypass for releases | Defeats DES-015. A bypass for "automation" is still a bypass. |
| GitHub Actions bot with bypass | Requires Enterprise plan for org-level bypass lists, and introduces the same trust gap. |
| Direct push with `--force` or ruleset exception | Branch protection exists to prevent this. Exceptions erode trust in the audit trail. |
| Tag-only workflow (no main push) | Breaks the development flow: dev state must be restored on main after release. |

## DES-017: Remove TestPyPI from Release Pipeline

**Status:** SETTLED
**Date:** 2026-03-29

### Decision

Remove the `testpypi` and `test-install` jobs from `release.yml`. The release
CI pipeline is now `build → pypi` (was `build → testpypi → test-install → pypi`).

### Why

TestPyPI propagation delays consistently exceeded retry windows (30-minute
timeout, exponential backoff). During the v0.11.1 release, TestPyPI caused
the CI wait to hang, requiring manual workflow dispatch. The step adds ~15-20
minutes of wall time to every release.

The value TestPyPI provides — verifying the package installs from an index —
is already covered by: (1) `twine check` in the build job validates package
metadata, (2) Phase 8 (`_phase8_verify_pypi`) installs the real package from
PyPI and runs `doctor`.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| Keep TestPyPI with shorter timeout | Still adds 5-10 min for zero additional signal. TestPyPI index propagation is inherently unpredictable. |
| Replace TestPyPI with local `pip install dist/*.whl` | Already done by `twine check`. Adding another local check is redundant. |

## DES-018: Concurrent Release Phases 9+10 and Phase 10 Parallelism

**Status:** SETTLED
**Date:** 2026-03-29

### Decision

Phases 9 (post-release: dev plugin restore + README SHA bump) and 10
(propagation: sibling PRs to .github, claude-plugins, public-website) run
concurrently via `ThreadPoolExecutor`. Within Phase 10, all three propagation
PRs also run concurrently. Errors are collected across all parallel tasks and
surfaced together.

### Why

P9 operates on the main repo. P10 operates on sibling repos. No shared state.
Running them sequentially added ~4 minutes of unnecessary wall time. Within
P10, each sibling PR is fully independent (different repo, different branch,
different CI). Running them sequentially added another ~6-8 minutes.

### Thread Safety

- `rich.Console` uses an internal lock — `_ok()`, `_info()`, `_fail()` are
  safe from threads.
- `_fail()` raises `ReleaseError` in worker threads; this does not kill the
  process. Each `ReleaseError` propagates via `future.result()`, allowing the
  executor to collect errors from all threads and then raise after all threads
  complete.
- Signal handler (`_cleanup_handler`) sets an interrupt flag and raises
  `KeyboardInterrupt` in the main thread. After `ThreadPoolExecutor.__exit__`
  joins worker threads, the main release flow observes the interrupt and calls
  `_reset_propagation_siblings` as part of its cleanup, keeping cleanup
  single-threaded and safe.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| `--only <phase>` flag for per-phase executor control | With P9+P10 parallelized inside Python, `--only` adds CLI complexity for ~0 additional time savings. The executor doesn't need per-phase control when the CLI handles parallelism internally. |
| `asyncio` instead of threads | `subprocess.run` is blocking. Would need `asyncio.create_subprocess_exec` throughout. Threads are simpler for CPU-unbound I/O work (git commands, HTTP calls). |
| `multiprocessing` | Overkill — no CPU-bound work. Threads share memory, which is needed for error collection and console output. |

## DES-019: Non-Blocking Playbook Executor

**Status:** SETTLED
**Date:** 2026-03-29

### Decision

The playbook executor supports `background: true` on script steps and delegates
LLM steps to background sub-agents. The main agent remains responsive to user
messages during long-running playbook execution.

### Why

`punt release` takes ~11 minutes even after TestPyPI removal and parallelism
improvements. Blocking the main agent for 11 minutes provides no value — the
user cannot interact, check status, or do other work. Background execution
lets the agent report milestones, answer questions, and handle other tasks
while the release runs.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| Break playbook into many small steps with `--only` | Adds CLI complexity, YAML schema complexity (depends_on), and executor protocol complexity for marginal gain over backgrounding the single CLI command. |
| Foreground with periodic user prompts | Still blocks the agent. "Press enter to continue" is worse than autonomous execution. |

## DES-020: CLAUDE.md @-Import Architecture Replaces Managed Sections

**Date:** 2026-07-19
**Status:** SETTLED
**Topic:** How tool guidance reaches a repo's CLAUDE.md — one @-import line per enabled tool, never rendered sections

### Design

A user's `CLAUDE.md` is user-owned. The only mutation a tool may make is one
bare `@.punt-labs/<tool>/CLAUDE.md` import line, added by `<tool> enable` and
removed by `<tool> disable`. Each tool wholly owns its
`<repo>/.punt-labs/<tool>/` subtree, which carries a **static tool user
guide** (the same doc for every repo — the vox precedent, the beads AGENTS.md
concept), an `enabled` marker, and any hooks/config the tool deposits. The
full contract — import-line write rules, zones, markers, migration — is
[standards/tool-enable-disable.md](standards/tool-enable-disable.md); the
design record with the operator rulings is
[docs/claude-md-include-standard-design.md](docs/claude-md-include-standard-design.md).

Consequence: `punt auto claude`, the `CLAUDE_SECTIONS` registry, and the four
rendered CLAUDE.md section templates were removed. CLAUDE.md templates are not
standards content. Makefile managed sections (`punt seed makefile`) are
unaffected.

### Why

Rendered managed sections put punt-owned content inside user-owned files:
every template change required a reconcile pass across repos, merge conflicts
landed in files users edit, and the sections drifted the moment a repo
customized them. One import line inverts the ownership — the tool updates its
own deposited guide on `enable` re-run, and the user's file carries a single
stable reference.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| Keep rendered managed sections (`punt auto claude`) | Tool-owned content in user-owned files; reconcile babysitting; conflicts. The operator ruled templates "completely irrelevant" to standards. |
| Per-repo rendered guides | The deposited doc is a tool user guide, not repo dev-process content; one static doc serves every repo and upgrades atomically with the tool. |
| Git submodule for shared guidance | The ethos submodule approach was retired as too frustrating; already abandoned in several repos when this was designed. |

## DES-021: claude2cursor Removed

**Date:** 2026-07-27
**Status:** SETTLED
**Topic:** Cutting the Cursor-conversion command and its generated artifacts from punt-kit

### Design

`/punt:claude2cursor` (and `-dev`), its `Skill()` permission in `punt init`,
and the generated `.cursor/` tree it maintained are removed entirely — no
deprecation shim, no stub. The one hand-authored file that lived in that tree,
the `/punt auto` executor protocol, moved to `skills/auto/SKILL.md`. Local
Cursor editor state stays gitignored.

### Why

Operator ruling on the product rethink (pkit-k29q): punt-kit is narrowing to
what is used — standards, tools, workflows, compliance. The Cursor conversion
had no consumers, and its generated output was orphaned repo content that only
existed to be regenerated by the command that produced it.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| Keep and maintain the converter | No users; every plugin command change carried a hidden second artifact to regenerate. |
| Deprecate with a shim release | Nothing depends on it; negative code is the deliverable. |
| Keep the generated `.cursor/` tree without the generator | Orphaned output drifts silently — its rules mirror referenced removed commands within one release cycle. |

### Update (2026-09-20)

The command was reintroduced in v0.16.0 (#327) without an ADR superseding this
decision, then removed again on 2026-09-20 — reaffirming this ruling. The
`.cursor/` **editor**-state gitignore entry is retained (as this ADR always
intended); only the generator command and its documentation are gone. Historical
CHANGELOG and ADR records of both removals stay as-is.

## DES-022: Release Resume and Merge-State Safety Rules

**Date:** 2026-07-27
**Status:** SETTLED
**Topic:** How `punt release` decides what existing state to trust when resuming or merging

### Design

Five rules hardened in one round (pkit-e7m2 umbrella), each validated against
a reproduced failure before fixing:

1. **Stale-PR resume policy.** A same-named release PR is reused only when it
   is OPEN, or MERGED with `headRefOid` matching the local release branch
   head. CLOSED PRs are never resumed (dead CI waits forever); MERGED PRs
   with a different head are ignored (skipped bump, wrong tag).
2. **Post-merge deletion 404 is success.** Repos with auto-delete-head-branches
   remove the branch during the squash merge; the helper checks the PR's
   actual MERGED state instead of trusting the deletion exit code.
3. **Untracked files fail preflight.** They were previously swept into release
   commits by `git add -A`; the bump and post-release commits now stage their
   explicit edit set.
4. **Profile pin captured post-merge.** The org-profile README pins the
   install-all.sh commit that exists after its PR merges, as a second
   sequential PR; Phase 11 fails on a resolvable-but-stale pin.
5. **Verification over trust.** Every resume path re-derives state from
   GitHub/git rather than assuming the previous run's records are current.

### Why

Each rule closes a failure that occurred in a real release: infinite CI waits
on dead PRs, wrong-version tags from skipped bumps, scratch files shipped in
release commits, and a profile serving the previous installer on every
release. The common cause was trusting name-matched or time-ordered state;
the fix is deciding from verified live state.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| Resume any same-named PR | The original behavior; produced the infinite-wait and wrong-tag failures. |
| `git add -A` in release commits | Swept untracked scratch into releases; explicit staging makes the commit content a contract. |
| Abort when branch deletion fails | False release failures on every auto-delete repo; the merge already succeeded. |

## DES-023: Standards Auditor Independence

**Date:** 2026-08-02
**Status:** SETTLED (design; implementation tracked as pkit-zmca)
**Topic:** How LLM-judgment enforcement of the standards corpus is structured — who audits, who fixes, who signs off

### Design

`punt audit` gains a second examiner: one **auditor agent** whose reference is
the named standard, invoked on **one standard at a time** at the user's
direction. Four rules, ruled by the operator:

1. **The auditor never remediates.** The agent generates findings on the
   first audit and re-audits after remediation to issue the clean sign-off.
   It never edits a file. The sign-off is a re-audit with zero findings,
   issued by a party that did none of the fixing.
2. **Remediation is different hands.** Findings dispatch to the ethos mission
   harness where ethos is enabled in the repo (bringing its own
   worker/evaluator separation), or to a distinct sub-agent where it is not.
   The fixer never certifies its own fix.
3. **One engagement, one report.** `punt audit` merges the deterministic
   rule checks and the agent's judgment findings into a single report, each
   finding tagged with its examiner type and its standard section. The exit
   code remains deterministic-only.
4. **One standard per run.** The audit unit is one standard × one repo ×
   one run — the bound that keeps the auditor's context sound. Corpus
   coverage comes from many small engagements over time, never one run over
   all 29 standards.

There is one shared enforcement harness; the standard document is the agent's
instructions. No per-standard agent files exist — a new standard is auditable
the day it is written.

### Why

Auditor independence is the first principle of real-world audit: findings go
to management, management remediates, the auditor re-examines and issues the
opinion. An agent that fixes what it audits and signs its own work produces a
worthless attestation. The same invariant already governs every mission in
the org (worker ≠ evaluator; the leader never evaluates) — this applies it to
conformance. The one-standard bound exists because the corpus does not fit an
agent's context; the harness-plus-reference design exists because prose is
the corpus's deliberate format and the standard's own text is the highest-
fidelity brief an enforcer can carry.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| A review-and-fix agent (audit, fix, and sign off in one actor) | Self-certification. No real audit regime permits the remediator to attest their own remediation; proposed and struck by operator ruling. |
| Fix mode with "structural guards" instead of separated actors | Guards bound the blast radius but not the conflict of interest; the attestation is still self-issued. |
| Hand-authored agent per standard | Recreates the managed-sections maintenance problem; drifts from the corpus the moment a standard is amended. |
| All-enabled-standards fan-out in one run | Context explosion; findings quality collapses with corpus-sized input. |
| A separate verb (`punt review`) for judgment findings | Two conformance reports to reconcile — a split opinion; one engagement produces one report. |

## DES-024: Kit Manager Is Dispatch, Not Ownership

**Date:** 2026-08-01
**Status:** SETTLED (design; implementation tracked as pkit-pjwn)
**Topic:** How `punt install <tool>` and `punt enable <tool>` relate to each tool's own install and enable

### Design

The kit-manager surface delegates:

- `punt install <tool>` runs that tool's own `install.sh`.
- `punt enable <tool>` / `punt disable <tool>` delegate to `<tool> enable` /
  `<tool> disable`.
- punt never writes another tool's vendored zone, `enabled` marker, or
  import line.
- The bare `punt enable` (no argument) remains punt enabling **itself** in a
  repo, per tool-enable-disable.md §2.10; the manager form always takes an
  argument.

### Why

tool-enable-disable.md §2.2 gives each tool sole ownership of its
`.punt-labs/<tool>/` subtree, and §2.3 puts the enable/disable verbs on each
tool's own CLI — biff, ethos, and vox already implement it that way. A
manager that wrote those files directly would be a second writer of
single-owner state and would drift the moment a tool changed what it
deposits. punt's job is to know what the kit is and call the right verb on
each member.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| punt writes other tools' subtrees directly | Second writer of state the standard assigns to one owner; drifts on any tool change; contradicts the standard punt-kit itself publishes. |
| Overload bare `punt enable` as the manager verb | §2.10 already defines it as punt self-enabling; overloading creates a second naming collision. |
| punt vendors per-tool install logic | A version-coupling point that turns punt into a lockfile manager; per-repo install.sh already self-versions. |

## DES-025: Marketplace Plugins Ship a Subdirectory, Not the Whole Repo

**Date:** 2026-08-14
**Status:** SETTLED (design; rollout tracked as `pkit-TBD`)
**Topic:** What a plugin published through the `claude-plugins` marketplace catalog physically ships to a user's plugin cache

### Design

Every Punt Labs plugin repo places its plugin content under a top-level
`plugin/` directory:

- `plugin/.claude-plugin/plugin.json`
- `plugin/commands/`, `plugin/hooks/`, `plugin/skills/`, `plugin/agents/`
  (whichever apply)
- `plugin/README.md`, `plugin/LICENSE`

Everything else — source, tests, docs, `.envrc`, `.beads/`, `.punt-labs/`,
`.oo-*`, `prfaq.tex`, `Makefile`, `pyproject.toml`, `go.mod` — stays at the
repo root and is **not** shipped to plugin users.

The `claude-plugins/marketplace.json` entry uses the `git-subdir` source type
instead of `github`:

```json
{
  "name": "vox",
  "source": {
    "source": "git-subdir",
    "url":    "https://github.com/punt-labs/vox.git",
    "path":   "plugin",
    "ref":    "v4.17.0"
  }
}
```

Hooks continue to resolve paths from `${CLAUDE_PLUGIN_ROOT}`, which Claude Code
sets to whatever it treated as the plugin root — repo root under `github`, the
`plugin/` subtree under `git-subdir`. No hook script changes.

MCP servers declared in `plugin.json` still invoke a binary on `$PATH` (`vox`,
`beadle-email`) that the user installed from PyPI or built from the repo's Go
sources. The plugin channel carries the Claude Code integration; the code
channel carries the runtime.

### Why

The `github` source type in a marketplace catalog clones the *entire tracked
tree at the tag* into every user's plugin cache. Measured on 2026-08-14 across
nine punt-labs plugin repos, that averages ~14 MB per plugin (~5 MB of it
`.git/` history) and includes every internal file the repo happens to
track — `.envrc`, mission logs, prfaq drafts, session captures, test
fixtures, source code duplicated from PyPI. beadle-efv is the recorded case:
v0.16.0 and v0.16.1 shipped a 6151-line quarry session transcript to every
installed user because the file was tracked in the repo the marketplace
pointed at. v0.16.2 dropped that specific file, and v0.16.3 (2026-08-14)
dropped four more (`research/`, `meetings/`, `prfaq.*`, `.envrc`) — but the
underlying mechanism (whole-tree clone) was still in place.

The `git-subdir` source type solves this at the mechanism, not per file.
Anthropic's own `claude-plugins-official` catalog uses it for third-party
plugins (Adobe, 42Crunch, Salesforce, Semgrep). It clones the repo but treats
only the named `path` as the plugin content — everything outside the path is
absent from the user's cache. The public-facing Claude Code documentation
covers `github`, `url`, and `git-subdir` as supported source types.

The client-version floor (Claude Code ≥ v2.1.69 for `git-subdir` support) is
accepted: punt-labs users track current Claude Code.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| Accept the whole-tree ship, sanitize per-repo `.gitignore` | Every repo is one accidental `git add` away from re-leaking. `.envrc`, mission logs, and session transcripts have all reached users this way. Structural fix beats vigilance. |
| Ask upstream Claude Code for `--depth 1 --no-tags` on marketplace clones | Would halve payload size by removing `.git/` history but does not filter which working-tree files ship; internal docs, tests, and source still reach users. Also depends on Anthropic's schedule. |
| Maintain an orphan `release` branch per plugin repo containing only plugin content | Solves the same problem, but the `git-subdir` mechanism already exists in Claude Code and needs no branch synchronization logic in the release playbook. |
| Split each hybrid repo into `<name>` (source, tests, PyPI) and `<name>-plugin` (marketplace) | Doubles the repo count and forces cross-repo release choreography for a problem the source-type field solves in place. |
| Use `.gitattributes export-ignore` | Applies to `git archive`, not `git clone` — the marketplace uses `clone`. |

### Consequences

- One-time restructure per plugin repo: mechanical move of
  `.claude-plugin/`, `commands/`, `hooks/`, `skills/`, `agents/` under a
  new `plugin/` subdirectory, plus Makefile/CI path updates. Measured
  scope across nine repos: vox (3 files), lux (1 file), zero elsewhere.
- `plugins.md` gains a `plugin/` layout rule and a template
  marketplace-entry using `git-subdir`.
- The release playbook (`release-process.md`) already touches the
  marketplace ref in phase 10b; the same phase now confirms the
  `source: git-subdir` shape rather than migrating anything at release
  time.
- Users install the plugin the same way as before
  (`claude plugin install biff@punt-labs`); the payload shrinks from
  ~10-20 MB to ~50 KB but the interface does not change.

---

## DES-026: `uv_build` Is the Python Build Backend

**Date:** 2026-08-14
**Status:** SETTLED
**Topic:** Which build backend Punt Labs Python projects use, and why the default matters more than the configuration

### Design

Punt Labs Python projects use `uv_build`:

```toml
[build-system]
requires = ["uv_build>=0.9.14,<0.13.0"]
build-backend = "uv_build"

[tool.uv.build-backend]
module-name = "<package>"
```

`standards/python.md` previously mandated `hatchling`. It is amended to
match.

### Context

The standard said `hatchling`. The fleet did not:

| Backend | Repos |
|---------|-------|
| `uv_build` | biff, quarry, vox, lux, z-spec, langlearn, langlearn-{anki,imagegen,tts,types} — **10** |
| `hatchling` | punt-kit, refactory — **2** |

Two repos still followed the standard. punt-kit is the one that leaked; the
other, refactory, is a spike that had not been published yet and so had not
had the chance to.

The 0.12.0 release shipped an sdist containing `.punt-labs/local/` — local
agent session audit logs, with `tool_input` fields up to 29,739 characters
including biff message bodies — plus `.idea/`, `resume.md`, and `.envrc`.
Nothing had gone wrong in the repo. Hatchling's default sdist ships
everything not VCS-ignored, so any untracked file in the working tree
becomes a published artifact.

The other ten repos were never exposed, and not because anyone configured
them carefully. `uv_build` ships the declared module plus metadata and
nothing else. They were safe by construction.

### Decision

Standardise on `uv_build`, and record the reason as a property rather than a
preference:

**A build backend that ships everything by default fails open. One that
ships a declared module fails closed.** For a package published to a public
index, where a mistake is permanent and unlistable, the default is the whole
decision. Configuration is what you do when the default is wrong, and it
only protects the repos where someone remembered.

punt-kit was fixed in 0.12.0 with an explicit
`[tool.hatch.build.targets.sdist]` allowlist — 566 members before, 148
after. That works, and it is still the wrong shape: an allowlist is a list
someone must maintain, and a new top-level directory silently does not ship
until someone notices.

### Alternatives Rejected

| Alternative | Why not |
|-------------|---------|
| Keep `hatchling`, mandate an sdist allowlist fleet-wide | Fails closed by configuration rather than construction. Every new repo must remember; every audit must verify. The ten repos already on `uv_build` would gain a maintenance burden to reach the safety they already have. |
| Keep both, document the tradeoff | The standard already said one thing while the fleet did another for six months, and nobody noticed until an artifact leaked. A standard that permits both permits the unsafe one. |
| Move to `hatchling` fleet-wide, matching the written standard | Would take ten repos from fails-closed to fails-open to satisfy a document. The document is what is wrong. |
| Leave punt-kit on `hatchling` since its allowlist now works | Leaves the tool that scaffolds and audits every other repo as the sole exception to the fleet's shape, and leaves its safety dependent on a list. A standards repo that is the exception to its own standard is a defect in itself. |

### Consequences

- punt-kit migrates to `uv_build`. Verified before adopting: the wheel
  already ships only `punt_kit/` and dist-info — no root-level content —
  and package data inside the module survives (vox's `uv_build` wheel ships
  `punt_vox/assets/*.mp3` and `py.typed`). Nothing punt-kit needs from
  hatchling was in use.
- The published sdist stops carrying `standards/`, `docs/`, `playbooks/`.
  Nothing consumes them from PyPI; they are browsed on GitHub. The wheel is
  unchanged, which is what users install.
- `[tool.hatch.build.targets.sdist]` is deleted, and with it the obligation
  to keep an allowlist current.
- refactory also uses `hatchling` and migrates too. It is a spike, which
  is why it was overlooked, and a spike is exactly where an untracked
  scratch file is most likely to be sitting when someone builds.
- A backend swap on the repo that runs the release process is not a
  free change. It is verified by building both backends and diffing the
  wheel and sdist member lists, not by reasoning — the same discipline
  applied to the sdist allowlist itself.

### Note on how this was found

The standard was written on 2026-02-17, in punt-kit's first commit, and
never revisited. The fleet migrated to `uv_build` afterwards and the
document did not follow. It took a published artifact carrying session
transcripts to notice, and even then the discovery was incidental — the
question asked was "why did the release fail", not "is the standard true".

The standing rule in this repo's CLAUDE.md is that a standard generalises
the most advanced deployed reality or explicitly supersedes it with stated
rationale. Neither happened here. This ADR is the correction, and the
finding it should leave behind is that *the compliant repo was the
vulnerable one* — compliance with a stale standard is not safety.

### Correction, 2026-08-14

This ADR was first written claiming refactory declared no build backend. It
does declare one — `hatchling` — so the fleet had **two** hatchling repos,
not one, and the sentence "punt-kit was the only compliant repo" was wrong
about the census while right about the incident.

The error came from the measurement, not the reasoning. The census grepped a
three-line window after `[build-system]`, and refactory spreads `requires`
across multiple lines, which pushed `build-backend` outside the window. The
repo was silently miscounted as having none. Parsing the TOML instead of
grepping around it gives the true answer in one pass and cannot drift with
formatting.

The finding this ADR ends on — that compliance with a stale standard is not
safety — survives unchanged. What changes is the count, and the discipline
that produced it: a census assembled by grep is a claim about text, not about
configuration. Ask the parser.

## DES-027: Four-Surface Parity, DRY Commands, Noun-First Grouping

**Date:** 2026-08-18
**Status:** SETTLED
**Topic:** How every Punt Labs project shapes its client surfaces —
one vocabulary across CLI, MCP, REST, and library; one command class
per operation; noun-first grouping; rename trains, never aliases

### Design

Every Punt Labs project realizing the projection model
(`standards/architecture.md`) applies three rules to its client
surfaces:

1. **One vocabulary across the four surfaces.** An engine operation
   has one name — the same noun and verb — on the library, the CLI,
   the MCP tool, and the REST route, adjusted only for transport
   syntax. Grouping is **noun-first** for tools with more than one
   noun (`lux scene show`, `lux session ls`, `bd issue list`) and
   single-verb only for genuinely single-noun tools (`quarry
   search`, `biff who`).

2. **DRY commands as the default.** Every non-leaf project puts each
   engine operation in `src/<package>/commands/` as a `@final`
   callable class returning `CommandResult`, exported as a
   module-level singleton the four adapters share. Direct delegation
   is the single-surface exception, not the default. Vox's
   `src/punt_vox/commands/voice.py` is the reference shape.

3. **Rename trains, never aliases.** A rename lands atomically across
   every surface. No shims, no aliases, no deprecation windows.
   Cross-repo consumers are notified before merge per
   `standards/integration.md § Cross-repo rename trains`.

The corresponding standards updates:

- **`standards/cli.md`** — the `noun verb` naming rule replaces
  "subcommands are single verbs"; Humble Object Commands are Pattern
  2 (default), direct delegation (Pattern 1) is the single-surface
  exception; every MCP tool has a slash equivalent unless a
  considered exception is stated; the assess-omissions rule is
  stated.
- **`standards/python.md`** — Rule 5 now says every non-leaf project
  uses the commands layer; the reference example is the `@final`
  callable class shape (vox's `voice.py`), not the earlier
  module-level-function shape (biff's `who.py`); the
  "when to add a commands layer" table now defaults to the layer.
- **`standards/plugins.md`** — MCP tool names are `noun_verb`; every
  tool has a slash equivalent unless a considered exception is
  stated.
- **`standards/architecture.md`** — the vocabulary-and-renames rule
  is added as a cross-cutting section, so a future project reads it
  alongside the four projection-model invariants.
- **`standards/tool-enable-disable.md`** — `enable`/`disable` are
  named as their own tier — per-repo tool integration — orthogonal to
  the admin/client split; every Punt Labs tool implements it across
  the surfaces that standard defines (today CLI + MCP + slash +
  library, per vox's shipped pattern).
- **`standards/permissions.md`** — a new §8 (Engine-Level Scoping)
  documents the no-superuser rule: every write and every content
  read is scoped to the caller's identity; the CLI's identity flags
  are per-invocation, not privilege elevation; admin verbs stay on
  the CLI.
- **`standards/integration.md`** — a new §Cross-repo rename trains
  documents the coordination runbook consumers depend on.
- **`standards/workflow.md`** — the `DESIGN.md` guidance is amended:
  a design mission always produces both a design doc and a
  `DESIGN.md` ADR entry.

### Context

The rules are ratified by the reference lux epic `lux-0shg`
(DES-087, design mission `m-2026-08-18-002`). The lux epic
motivates them concretely: lux had four client surfaces of one
engine, four different vocabularies for the same operations, 23 MCP
tools with no grouping convention, admin-only CLI, and library
surfaces that exposed transport objects rather than engine nouns.
Every operation was written four times. The vocabulary tables and
the Humble Object commands pattern are how the epic reunifies the
surfaces.

Vox is the load-bearing reference for the DRY pattern.
`../vox/src/punt_vox/commands/voice.py` shows the `@final` callable
class shape, `CommandResult` return type with `Ctx` dependency
injection, and four thin adapters sharing one instance. That is the
shape the standard now names as the default.

The standards updates lag no more than one PR behind the lux
epic's ratified decisions; both PRs merge before implementation
begins in either repo (bead `lux-0shg.1`).

### Alternatives rejected

**Per-project decision, no org-wide standard.** Rejected because the
four-surface problem is not lux-specific. Every project shipping
multiple client surfaces faces the same drift; leaving the decision
to each project produces four different shapes across the org. The
one-vocabulary rule is the one that pays off across a portfolio, not
inside one repo.

**Keep the commands layer conditional (the pre-DES-027 python.md).**
Rejected because "conditional" in a project with four adapters over
30 operations is "always" — the conditional was a hedge, and the
hedge cost is drift between adapters. Making the layer the default
puts the decision above the code, where it belongs.

**Verb-first grouping (`show scene`, `list scenes`).** Rejected. The
noun is the stable axis; the verbs vary and grow. Noun-first groups
related operations in help output, in library discovery, and in the
MCP tool list, and lets the vocabulary grow without renaming the
surface.

**Aliases during rename trains.** Rejected. Two names for one
operation across four surfaces is exactly the drift the standard
exists to end. The coordination cost of a train is paid once; the
cost of aliases is paid every time a caller has to decide, every
time a review has to check both, and every time a new consumer
arrives to a surface that speaks two languages.

**Superuser MCP surface for admin verbs.** Rejected per DES-086
(lux) and per the no-superuser rule stated in permissions.md §8.
MCP is a client surface, not an operator one.

---

## DES-028: Playbooks Are Plugin Content; Root Files Still Ship

**Date:** 2026-08-19
**Status:** SETTLED
**Topic:** What moved into `plugin/` when punt-kit adopted DES-025, and what
`git-subdir` does not exclude

### Design

punt-kit's shippable surface is `plugin/.claude-plugin/`, `plugin/commands/`,
`plugin/skills/`, and — the repo-specific part — **`plugin/playbooks/`**.

DES-025 enumerates `.claude-plugin/`, `commands/`, `hooks/`, `skills/`, and
`agents/`. `playbooks/` is not on that list, but it is part of punt-kit's
runtime surface: the `auto` skill's discovery order names
`${CLAUDE_PLUGIN_ROOT}/playbooks/<name>.yaml`, and no Python code reads
playbooks at all — discovery is entirely the skill's job. Under the old
`github` marketplace source the whole repo landed in the plugin cache, so that
path happened to resolve. Under `git-subdir` a `playbooks/` left at the repo
root is neither inside `${CLAUDE_PLUGIN_ROOT}` nor shipped, so
`/punt:auto release` would find no playbooks at all on a marketplace install.

The generalizable rule, which DES-025's file list only implies: **the surface
is whatever `${CLAUDE_PLUGIN_ROOT}` names, not a fixed set of directory
names.** Grep for `${CLAUDE_PLUGIN_ROOT}` before the move and move everything
it reaches.

The deliberate outward references that remain are all in the `-dev`
commands: `uv run --project "${CLAUDE_PLUGIN_ROOT}/.."`, which needs this
repo's `pyproject.toml`, and `/punt-dev:reconcile-dev`'s reads of
`${CLAUDE_PLUGIN_ROOT}/../standards/` and `../src/punt_kit/templates/`, which
make it check a project against the checkout's standards rather than a
published copy. `release-plugin.sh` deletes every `*-dev.md` from the tagged
commit, so no released plugin contains them.

### Cone mode still ships every repo-root file

Measured on this branch, 2026-08-19. A blobless partial clone plus
`git sparse-checkout set --cone plugin` materializes `plugin/` **and every
file sitting in the repo root**:

```text
AGENTS.md  CHANGELOG.md  CLAUDE.md  DESIGN.md  .envrc  .gitattributes
.gitignore  install.sh  LICENSE  Makefile  .markdownlint*.jsonc  plugin/
prfaq.bib  prfaq.pdf  prfaq.tex  pyproject.toml  README.md  scoreboard.md
uv.lock
```

Cone mode excludes whole *directories*, not root files. Every directory is
gone — `src/`, `tests/`, `standards/`, `lang-rules/`, `patterns/`, `docs/`,
`scripts/`, `tools/`, `research/`, `.github/`, `.beads/`, `.punt-labs/`,
`.claude/` — which is where the size win comes from. But DES-025's claim that
`.envrc` and `prfaq.tex` "stay at the repo root and are **not** shipped to
plugin users" is **false as written**: they are root files, so they travel.
`.envrc` in particular carries the Dolt server hostname and database user.

That is not a regression — those files ship today under the `github` source
too, so `git-subdir` is still a strict improvement. It is a correction to the
DES-025 text and a bound on what the mechanism buys. Shrinking the remainder
means moving root documents into a subdirectory or untracking `.envrc`; both
are org-wide decisions affecting all ten plugin repos and neither is attempted
here.

### Why

Leaving `playbooks/` at the root and dropping discovery path 2 was the
alternative. It would have made `/punt:auto` work only for developers who
happen to have punt-kit checked out as a sibling — path 3 is
`../punt-kit/plugin/playbooks/`. The playbooks are how the org runs releases
and rollouts; a marketplace install that cannot see them is not a working
plugin.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| Keep `playbooks/` at the repo root, delete discovery path 2 | Degrades `/punt:auto` to sibling-checkout-only for every marketplace user. The playbooks are the product of the `auto` command. |
| Keep `playbooks/` at the root and have the skill read `${CLAUDE_PLUGIN_ROOT}/../playbooks/` | Depends on cone mode materializing a sibling directory, which it does not — cone mode excludes directories. It would resolve in a checkout and silently fail on every install: the worst of both. |
| Duplicate `playbooks/` into `plugin/` and keep the root copy | Two writable copies of the release procedure, drifting. `punt audit` would have to grow a sync check for a problem the move removes. |
| Ship `AGENTS.md` inside `plugin/` so `claude2cursor` finds its rules source | AGENTS.md is a 1,000-line internal standards index, not plugin-user documentation. The command reads the plugin root's parent instead and reports when it finds nothing. |
| Move root documents into `docs/` to shrink the install further | Correct direction, but it is a ten-repo decision about repo shape, not part of adopting `git-subdir` in one repo. Recorded here as the open remainder. |

### Consequences

- `${CLAUDE_PLUGIN_ROOT}` is `plugin/`. `make`-less dev launch is
  `claude --plugin-dir plugin`.
- `punt`'s own detection code no longer assumes the repo root:
  `ProjectInfo.plugin_manifest` / `.plugin_root` resolve
  `plugin/.claude-plugin/plugin.json` first and the two pre-DES-025 shapes
  after, because `punt audit` and `punt release` run against the eight
  siblings that have not migrated. `punt audit` fails when it finds more than
  one manifest, so a half-finished move cannot sit unnoticed.
- Both release scripts resolve the plugin root the same way and exit non-zero
  when neither shape is present. A silent no-op there tags a release whose
  plugin was never swapped to its prod name.
- The marketplace entry for `punt` must move to
  `"source": "git-subdir"` + `"path": "plugin"` with a post-restructure
  `ref`. Until it does, installs keep working from the old `ref`; after it
  does, an install stops carrying `src/`, `tests/`, and `standards/`.

## DES-029: Interrupt-Aware Polling, Not Interrupt-Aware Joining

**Date:** 2026-08-31
**Status:** SETTLED
**Topic:** Why a SIGINT during Phase 10 needs the poll loop itself to check
for the interrupt, not just the main thread's signal handler

### Context: the vox v5.0.4 incident

The vox v5.0.4 release's post-release PR (Phase 9: dev-restore + README SHA)
landed on GitHub, but all three Phase 10 propagators (`.github`,
`claude-plugins`, `public-website`) produced nothing, and Phase 11 never ran
to flag the gap. Reconstructing from the code (no run log survived): the
leading hypothesis is an operator interrupt during a Phase 10 sibling-PR
check-wait hang — the same zero-checks hang pkit-plxh fixes — after which
the release was never resumed and nobody noticed, because nothing printed a
diagnosis.

### The gap DES-018 didn't cover

DES-018 documents the concurrency model: `_cleanup_handler` sets
`_interrupted` and raises `KeyboardInterrupt` in the main thread; "after
`ThreadPoolExecutor.__exit__` joins worker threads, the main release flow
observes the interrupt." That description is accurate about the mechanism
and silent about its timing. `ThreadPoolExecutor.__exit__` calls
`shutdown(wait=True)` unconditionally — it blocks until every submitted task
returns, regardless of the pending `KeyboardInterrupt` propagating past the
`with` block. A worker thread polling `RequiredChecksWaiter.wait()` only
checked a wall-clock deadline (7200s) before pkit-plxh/pkit-d7mz — it had no
way to learn a SIGINT had fired, because **only the main thread receives a
signal**; a worker thread's `time.sleep(15)` between polls just keeps
sleeping. The net effect: pressing Ctrl-C during a Phase 10 hang did not
abort the release. It queued an abort behind a join that could not complete
for up to two hours. An operator who does not wait two hours for a
terminal that looks frozen kills the process outright (SIGKILL, closing the
pane) — bypassing `run_release`'s `finally` entirely, which is the only
place that resets propagation siblings and now prints a diagnosis. Nothing
is ever recorded as failed; the release just stops mid-flight.

### Decision

Every long-running poll loop that can run inside a `ThreadPoolExecutor`
worker takes the shared `threading.Event` and checks `interrupted.is_set()`
at the top of each iteration, alongside its own deadline check. Bounding the
*wait*, not just handling the *signal*, is what lets `shutdown(wait=True)`
return promptly — `RequiredChecksWaiter.wait()` is the first and, at time of
writing, only such loop. The event is release.py's own module-level
`_interrupted`; `RequiredChecksWaiter` and its collaborators only ever see it
via an injected parameter (§1a's rule: nothing outside release.py touches
the bare `_interrupted` name).

Paired with this: `RequiredChecksWaiter.wait()`'s no-checks grace window
(`NO_CHECKS_GRACE`, pkit-plxh) independently bounds the worst case even
without an interrupt — a commit that will never register a check now fails
in 5 minutes, not 2 hours, so the window during which an operator might
reach for Ctrl-C in the first place is much shorter.

On the orchestration side (`run_release`): an interrupt or a Phase 9/10
failure now always prints, before the process exits, which phase it stopped
in, every phase from there to the end that is not confirmed to have landed,
the exact `--resume-from` command, and any outstanding manual actions
(`ReleasePipeline.print_manual_actions`, extracted from the success-path
summary so both paths share it). Phase 11 verify still runs after a caught
Phase 9/10 failure — it is the actual check of what landed — and the
release still exits non-zero afterward, crediting the resume hint to the
phase that must be re-entered (post-release/propagate), not to verify,
which would never retry the propagation it is reporting on.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| Cancel the running futures on interrupt (`future.cancel()`) | `concurrent.futures` cannot cancel a future whose task has already started running — `cancel()` only works on tasks still queued. The propagator threads are already inside `RequiredChecksWaiter.wait()` by the time SIGINT fires; cancellation would silently no-op. |
| Use `multiprocessing` with `terminate()` instead of threads | DES-018 already rejected this for the unrelated reason (no CPU-bound work, shared memory needed for error collection). Terminating a process mid-`git`/`gh` call risks a half-written propagation branch with no cleanup hook to run — worse than the current interrupted-but-diagnosed state. |
| Shrink `CI_WATCH` (the overall 2-hour deadline) instead of adding an interrupt check | Fixes the worst case but not the actual complaint — an operator who wants to stop *now* still waits out whatever the shorter deadline is. The interrupt check is what makes Ctrl-C mean "now" instead of "eventually." |
| Detect the stuck join with a watchdog thread and force-exit | Adds a second interrupt mechanism with its own race conditions (how long is "stuck"?) on top of the one Python already provides. Checking the existing `_interrupted` event from inside the loop that can actually observe it is simpler and has no new failure mode. |

## DES-030: Install-SHA Pin Verification Is Currency + Identity + Host, Not Ancestry

**Date:** 2026-09-18
**Status:** SETTLED — mechanism amended by DES-031 (the shared matcher now lives in `InstallUrlRecognizer`, currency in `PinCurrency`; `WebsitePropagator` no longer has its own `re.sub`)
**Topic:** What Phase 11 must prove about a pinned `install.sh` SHA (the product's own README `curl | sh` lines and `public-website`'s `projects.json` `installCommand`) for the pin to count as verified

### Design

A pinned install SHA is verified only when all three hold:

1. **Currency, not reachability.** The pin must name the *current* installer
   commit — `ReleaseProject.install_sh_sha()`, the commit that last modified
   `install.sh` — not merely a commit reachable from the release tag. Every
   release advances that commit (it bumps `VERSION="X.Y.Z"`), and every prior
   release's installer commit stays on `main`, so ancestry is trivially
   satisfied by a pin left one release behind. Ancestry answers "is this a real
   commit on our history"; it does not answer "is this *this* release."
2. **Resolved commit identity, not text.** Both the pinned SHA and the expected
   SHA are resolved to full object IDs (`git rev-parse <sha>^{commit}`) and
   compared for equality. A pin that does not resolve to a real commit fails; a
   textual prefix is never treated as identity.
3. **Trusted URL host/owner/repo.** A SHA is only trusted when it sits in the
   exact `raw.githubusercontent.com/<owner>/<repo>/<sha>/install.sh` shape the
   release itself writes (one shared matcher in `ReadmeShaPin`, used by both the
   pin writer and the verifier so they cannot drift). A SHA-shaped `install.sh`
   URL on any other host or owner fails loud; a non-SHA install URL
   (version-tag or branch pin) is skipped, matching `WebsitePropagator`'s own
   `re.sub` no-op tolerance.

Extends DES-022 ("verification over trust") to the two pin consumers the
earlier pass (pkit-9n6q) left unchecked.

### Why

The whole point of Phase 11 is to catch when an earlier phase failed to update
a pin. The realistic failure is a pin left at the *previous* release's
installer commit — which is an ancestor of the new tag, so an ancestry-only
check is blind to exactly the rot it exists to find. Textual prefix comparison
lets a fabricated or prefix-colliding hash pass without being a real commit,
and matching a bare `/<project>/<sha>/install.sh` path on any host would stamp
`https://evil.example/<project>/<current-sha>/install.sh` as verified. Each
weaker check gives a false "verified" for a different reason; only currency +
resolved identity + trusted host together mean what the check claims.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| Ancestry-only (`git merge-base --is-ancestor <pin> <tag>`) | A previous release's installer commit is an ancestor of every later tag, so a pin left one release behind passes silently — the exact rot the check targets. |
| Textual prefix match (`re.fullmatch(f"{short_sha}[0-9a-f]*", pin)`) | Treats a string prefix as commit identity; a fabricated/longer hash beginning with the short SHA, or a prefix collision, passes without resolving to a real commit. |
| Match `/<project>/<sha>/install.sh` on any host | Accepts a SHA-shaped path on an untrusted host/owner as verified — a security hole that would stamp attacker-hosted install content as current. |
| Substring/regex match for `raw.githubusercontent.com/<owner>/<repo>/…` | The trusted string can sit in the *path* of an attacker URL (`https://evil.example/raw.githubusercontent.com/<owner>/<repo>/<sha>/install.sh`) or a lookalike host (`raw.githubusercontent.com.evil.com`) and pass. The authority must be parsed (`urlparse`) and the host compared with `==`, not matched as a substring. |
| Reject untrusted URLs only when no trusted pin is found | A command carrying one trusted current-SHA URL and a second untrusted-host SHA URL would pass on the strength of the first; untrusted SHA-shaped install URLs are rejected independently of any trusted pin present. |
| Duplicate the pin URL regex in the writer and the verifier | Drifts silently — a change to the written URL leaves the verifier matching the old shape and passing vacuously; one shared source in `ReadmeShaPin` keeps them equal by construction. |

### Threat model and scope

The check's purpose is **rot prevention**: catching a release-process failure that
leaves a real, legitimately-formatted install pin at the *previous* release's
commit. Against that — the operational bug this exists for — it is complete.

As a **secondary** benefit it flags a project-referencing install URL pointing at
an untrusted host/owner, and the classifier is hardened to see through the
realistic obfuscations of normal committed content: case variation (GitHub routes
repos case-insensitively), percent-encoding to a bounded fixed point, whitespace
evasion (`${IFS}`, non-greedy split), and multiple/glued URLs per token (every
`install.sh` span is scanned, not just the first). A candidate that references the
project but is not a clean, fully-matching trusted URL — including one whose
encoding never resolves within the decode cap — is failed closed, never silently
dropped.

The encoding tail is closed categorically rather than case by case: a URL-shaped
install candidate that does not reach a percent-decode fixed point within a
bounded number of passes (`_MAX_DECODE_DEPTH`) is failed closed unconditionally.
A legitimately-written pin carries zero encoding layers (`bump()` emits a plain
URL), so any token still changing after the cap is definitively not normal
content and cannot be treated as trusted — which removes the whole "one more
nesting layer" class of evasion in one rule instead of chasing depths.

**Explicitly out of scope (accepted risk):** an adversary who can *write to the
repo's `README.md` or the website's `projects.json`* is not the threat this check
defends against. Such an adversary already has strictly stronger, less
conspicuous attacks — most directly, replacing `install.sh` at the very commit
the pin legitimately names — that no URL-text check can see. This verifier is
defense-in-depth on the pinned URL's shape and destination, not a general
supply-chain-injection control; the controls for repo-write compromise are branch
protection, review, and signing (DES-022's "verification over trust" applies to
the *release process's own* state, not to a hostile committer).

## DES-031: One Owner per Release Rule — Process Spawn, Pins, Changelog, File I/O

**Date:** 2026-10-24
**Status:** SETTLED
**Topic:** How `punt release` enforces its cross-cutting rules (hook timeouts, pin currency, changelog structure, file encoding, error reporting) after the `release.py` → `phases/` decomposition

### Context

Removing the dead `release.py` delegation wrappers exposed a pattern: each
cross-cutting rule had been implemented more than once, and the copies drifted.
The README pin writer and Phase 11's verifier recognized pinned URLs with
different patterns (case, owner, shape), so a stale pin could pass the writer
and fail only after PyPI publish. Changelog structure was read with several
regexes over prose, so an `[Unreleased]` holding only `### Added` headings
counted as non-empty and `- Non-breaking tweak` forced a major bump.
`gh pr merge --delete-branch` ran local git — and the bd hooks — on the 60s
default timeout because nothing tied "this command fires a hook" to "this
command gets the hook budget". Review rounds kept finding new instances of each
class while the fixes stayed local.

### Decision

Each rule has exactly one owner, and every caller goes through it:

| Rule | Owner | Consequence |
|---|---|---|
| Process spawn and timeout | `phases/shared/command_runner.CommandRunner` (via `release._run`) | The only spawn site on the release path. It classifies the **concrete argv** with `HookFiringCommand` (git verbs that can run a hook, gh commands that run local git, `env`/`sh -c`/`.sh` wrappers) and floors hook-firing commands at `GIT_HOOK`; it never lowers a caller's longer timeout. Over-classification only lengthens a ceiling. |
| Pin recognition | `phases/shared/install_urls.InstallUrlRecognizer`, `pin_rules.ShaPin` | One recognizer per pin kind, shared by the writer (Phase 4/9/10) and the verifier (Phase 11). |
| Pin currency | `phases/shared/pin_currency.PinCurrency` | Resolve-and-compare (DES-030's identity rule) for every writer and the verifier, so the writer can repair everything the verifier would flag. |
| Changelog structure | `phases/shared/changelog_parser.ChangelogDocument` | CommonMark via `markdown-it-py` token stream; preflight, version suggestion, notes, the stamp check, and the Phase 2 stamp all read it. |
| File encoding | `phases/shared/text_file.TextFile`, `json_file.JsonFile` | Every release-managed file is read and written without newline translation, keeping BOM, line endings, final newline, and non-ASCII text; decode and parse errors become `ReleaseError` naming the file. |
| Remote slug | `phases/shared/repo_slug.RepoSlug` | The only remote-URL/slug interpreter, including redaction of credentials before any text is printed. |
| Error reporting | `phases/shared/errors.OperationalFailure`, `ReportedReleaseError` | Every failure prints exactly once; operational errors are one redacted line, bugs keep their traceback. |

Each owner is backed by a guard test (`tests/test_release_spawns.py`,
`tests/test_release_invariants.py`) that fails when a second implementation
appears. The guards are tripwires for plausible forms, not proofs; each states
the forms it does not see.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| Static AST audit of every `ops.run(...)` call site for the right `timeout=` | Shipped and leaked in two consecutive review rounds: it had to guess runtime argv from source and missed clustered short flags (`-sd`), wrapper binaries (`env git push`, `sh -c`), variables holding argv, and aliases. Classifying the concrete argv at the single spawn point removes the defect class instead of auditing for it. |
| Keep per-call-site `timeout=GIT_HOOK` as the only mechanism | Correct only as long as every author remembers; the `gh pr merge --delete-branch` default-timeout bug is exactly that failure. The explicit arguments stay where they exist, but the floor makes them a convenience, not the guarantee. |
| Regex fixes to the hand-rolled changelog scanner | Fence and comment edge cases (stray fences pairing with later closers, `-->` in prose, 4-backtick openers) failed review twice; CommonMark already defines every case. A small, pure-Python runtime dependency is cheaper than a fourth round of patches. |
| Separate writer and verifier pin patterns, kept in sync by review | They drifted in practice (case sensitivity, owner anchoring, tag pins). One recognizer makes agreement true by construction. |
| A blanket `# pyright: reportPrivateUsage=false` in the large test module | Replaces visible, per-seam suppressions with an invisible one that hides future private access in a 14k-line file; the tests use public seams and helpers instead. |

## DES-032: Local Review First; Qodo and Bugbot Once; Copilot on Request

**Date:** 2026-10-26
**Status:** SETTLED — Bugbot removed by DES-049
**Topic:** Which reviewers gate a PR, and how many remote rounds it pays
**Supersedes:** DES-005 point 2 ("blocking CI and Copilot review") and its
"skip Copilot review for small changes" rejection

### Context

Under DES-005 every PR requested Copilot, and Copilot, Bugbot, and Qodo
re-reviewed on every push. In an org-wide sample of 923 merged PRs the median
remote review rounds rose from 1–2 to 4 in October 2026 (p90 10.6), driven by
re-review of fix pushes; 28 of 49 bugs a reduced remote review missed were in
code added by those pushes. A 4-line change could not merge. The vox pilot
(vox-2q95, PRs #522–#528) tested the alternative: review each diff locally
before it is pushed, and let the remote bots review once.

### Design

`standards/pr-review.md` is the full specification. In short:

1. **Local review before the PR and before every fix push:** Qodo's
   `start-pre-pr-review` (Qodo MCP server) + silent-failure-hunter +
   code-reviewer on the full diff and on fix diffs of 20+ lines; the Qodo
   review alone under 20 lines; the security reviewer on
   credential diffs. From round 2 the scope is regressions and Highs in the
   diff. At most four fix rounds plus a verifying review.
2. **Remote review:** Qodo once at open (`.pr_agent.toml` from
   `src/punt_kit/templates/pr_agent.toml`: no push trigger, Highs inline,
   Mediums in the summary, Lows dropped) and Bugbot once at open. Round 2
   only after a High fix; hard cap of two.
3. **Copilot is on request only.** No repo ruleset carries a
   `copilot_code_review` rule (removed from every readable repo on
   2026-10-26). Rulesets keep `required_review_thread_resolution` and the
   required status checks.
4. **merge_gate** is CI green, no review pending, the reviewed head equals
   the PR head, every finding answered, zero unresolved threads, round ≤ 2.

### Evidence

On vox, local review fixed 89 real defects before five PRs opened; remote
review then found 10. Four of the five merged in one or two remote rounds.
Under the old model one docs PR (punt-labs#155) took 9 remote rounds and 26
bot findings. Figures: `punt-labs/.docs/review-strategy/SUMMARY.md`.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| Keep Copilot on every push and cap rounds | Each push still costs a full remote round; the cap only moves where the PR stalls. Copilot's real-bug share of comments was the lowest of the three bots (12%). |
| Remove remote review entirely | Remote review still found runtime facts no diff reader saw (vox#527's cache and mirror findings). One round at open keeps that value. |
| Lower the bar by making threads non-blocking | Untested, and it trades fewer rounds for unanswered findings. The vox model cuts rounds while keeping every finding answered. |

## DES-033: The Review State Machine Is Model-Checked, as Two Machines

**Date:** 2026-10-27
**Status:** SETTLED — machine B and the split removed by DES-049
**Topic:** How `pr-review.md`'s review terms, `poll_tick`, and `merge_gate`
are kept correct

### Context

Rolling DES-032 out to every repo ran eight review rounds on the prose of
`reviewed_head`, `delta_head`, the Bugbot rounds, and the rulings. Each round
fixed one defect and surfaced the next. The repeated defect class meets the
formal-model trigger in `workflow.md`: stop opening empirical rounds and
model-check the state machine.

### Design

1. `standards/pr-review-model.tex` (machine A) models commits and rebases, the
   review markers, Qodo sessions and the outage fallback, findings, fix and
   dismiss rulings, and escalations. `standards/pr-review-model-bugbot.tex`
   (machine B) models Bugbot runs, `rerun(N)`, the 30-minute window, and the
   stuck-run proceed and wait rulings.
2. The machines share only `round`, `skipped`, and `merged`. Each stands in
   for the other with events that allow at least every real behaviour, and
   `merge_gate` is the conjunction of both machines' conjuncts. A's header
   states why the split is sound; B's `Quiescent` lemma (I6) carries the
   deadlock half.
3. Both are type-checked with fuzz and model-checked with ProB. A is checked
   at COMMIT 3 / FINDING 1 and COMMIT 2 / FINDING 2; B at RUN 3. Each check
   stays under 8 GB and 15 minutes.
4. Every defect found during the rollout is kept as a fidelity variant: the
   model with that one fix removed must produce a counterexample.
5. The prose in `pr-review.md` and `workflow.md` says what the checked
   model says. A change to either rule set changes the model first.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| Keep fixing the prose round by round | Eight rounds each produced the next defect in the same state; the rounds were not converging. |
| One combined machine | Interleaving Bugbot, Qodo, commit, and finding events reached 899,610 states at COMMIT 2 and 30 GB before finishing at COMMIT 3. No single variable caused it, so no bound short of the split fit. |
| Symmetry reduction at COMMIT 3 / FINDING 2 | Did not finish within 8 GB twice; ProB also warns symmetry hashing may be imprecise for the ancestry relation. The precise COMMIT 2 / FINDING 2 run covers two findings exactly. |

## DES-034: A Python `__version__` Is Classified From the Syntax Tree

**Date:** 2026-11-04
**Status:** SETTLED
**Topic:** How release phases 2 (bump) and 11 (verify) treat a module's
`__version__`

### Context

Phase 2 matched `__version__` as text. It took a value to be computed only
when the file mentioned `importlib.metadata`, and failed every other value
that was not a plain quoted string. vox reads its version through its own
helper (`__version__ = installed_version()`) and never names
`importlib.metadata`, so the 5.0.6 release stopped at the bump (pkit-bl6s).
The text rule also failed the other way: a docstring that mentioned
`__version__` could be taken for the assignment, and an `importlib.metadata`
import anywhere in the file skipped a hardcoded literal.

### Design

`src/punt_kit/phases/shared/module_version.py` parses the module with `ast`
and classifies `__version__` into one of three outcomes. Both phases use the
same result. Computed is an allow-list. Each review round on a block-list
(reject a call when a hardcoded version reaches it) found a new way to hide
one: a same-module helper, separately bound ints, a list, `.format()`, bytes,
a dynamic import. An allow-list stops that.

1. **Literal.** A plain string, or a same-module name bound to one. Phase 2
   rewrites that string in place, keeping quotes, line endings, and comments.
   Phase 11 checks it.
2. **Computed.** Exactly one call, reached through same-module name aliases,
   whose callee is a function imported from another module. An attribute
   callee is an imported module's path plus exactly one attribute
   (`importlib.metadata.version`, `metadata.version` after
   `from importlib import metadata`); a longer chain may end on a value, so
   it is refused. Every binding of the callee's root name must be such an
   import, so a from-import that shadows `md` or `metadata` is refused. The
   arguments are an allow-list too. Each one is a plain string with no digit
   in it, or a name bound once, by a plain assignment, to such a string. A
   metadata reader may also take an imported name or `__name__`/`__package__`,
   as in `version(DIST)`. Phase 2 reports it as not bumped. Phase 11 reports a
   passing line naming the source.
3. **Unpinnable.** Everything else fails both phases with the reason and the
   line:
   - any other expression;
   - any `from X import *` when the value is computed, since a star can
     rebind the callee or an argument at any point; for a literal, a star
     that is not strictly before every binding on its chain (compared by line
     and column);
   - more than one binding of the name: a later import, a walrus
     anywhere evaluated at module scope, a `type` alias, or a fallback in an
     `except` branch, which python.md's Version Reporting rule forbids;
   - an assignment only inside a block;
   - an imported `__version__`, or a `from X import *` that could supply it
     when nothing binds it explicitly;
   - a file that does not parse.

The rule rests on one invariant. The tool never reports success while the
shipped version is a stale hardcoded literal. The cost is that some values
that do read metadata fail too, such as `version("x").split("+")[0]` or
versioneer's `get_versions()["version"]`. They fail loudly with the fix
named (a plain string, or one call to an imported reader), which is the safe
direction. No Punt Labs repo uses either form. One trust remains: an imported
helper is taken to read metadata, because the classifier does not open the
module it comes from. The project's own helper is the case this exists for
(vox's `installed_version()`).

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| Keep the text rule and widen its evidence (also accept a helper call) | A regex cannot tell an assignment from a docstring, a block, or a later rebinding. Each reviewer round found a new stale-literal-passes case in the text rule. |
| Treat every call as computed | `str("1.0")`, `os.environ.get("V", "1.0")` and `".".join(map(str, (1, 0)))` ship a stale hardcoded version with a green check. |
| Block-list: computed when a call is present and no hardcoded version reaches it | Two review rounds each found new hiding places: a same-module helper, separately bound ints, a list, `.format()`, bytes, a dynamic import. The list of ways to hide a literal never closes. |
| Require an `importlib.metadata` import for a call to count as computed | It fails vox, which reads metadata through its own helper module, the case this bead exists to fix. |
| Follow an imported helper into its module | It needs path resolution across packages and still stops at C extensions and dynamic code. The project's own helper is trusted instead, and that trust is stated above. |

## DES-035: The Built Wheel's `__version__` Is Verified at Run Time

**Date:** 2026-11-04
**Status:** SETTLED
**Topic:** The behavioural backstop for DES-034's static `__version__` check

### Context

DES-034 classifies `__version__` from the syntax tree. Five rounds of local
review on it each found new ways a stale literal could pass a static read: a
same-module helper, an unpacked name, a shadowed import, a monkeypatched
reader, a `globals()` rebind. A static check cannot be made complete. The
question it is a proxy for is simply what the shipped package reports.

### Design

`WheelVersionCheck` (`src/punt_kit/phases/shared/wheel_version.py`) runs at
the end of phase 3, after `uv build` and the twine check. Phase 3 is the last
point before anything leaves the machine: phase 4 merges the release PR and
phase 5 tags, which publishes.

1. **Which module.** `[tool.uv.build-backend] module-name` (a string or a
   list). Otherwise the project name normalised as uv does, as a package or a
   `<name>.py` module, under the module root or the repo root. Otherwise the
   single package or `.py` module under the module root (`src/`), or the
   single package at the repo root when the module root has none; loose
   `.py` files at the repo root (`noxfile.py`, `conftest.py`) never count.
   Otherwise the single importable top-level name the built wheel ships,
   which covers custom layouts such as `lib/`. Otherwise the phase fails,
   naming what it searched.
2. **The probe.** The parent first requires the wheel to ship the module:
   `<path>.py`, an extension module, a `.data/purelib` or `.data/platlib`
   path, or a directory holding code. For each wheel and module it then runs
   `uv run --isolated --no-project --with <wheel> [--python <requires-python>]
   python -I -c <probe> <module> <nonce> <dist>`, with a fresh
   `secrets.token_hex(16)` nonce each time. Before importing, the probe takes
   its arguments, clears `sys.argv`, and binds `os.write`, `os._exit` and
   the path helpers it needs, so a package that rewrites them during import
   changes nothing. After the import it works out the module's origin,
   whether that origin is in the standard library, and whether it is one of
   the files `<dist>` installs. Only a module that came from the wheel has
   `__version__` read. It counts as absent only for a plain module: an
   exact `ModuleType` with neither `__version__` nor `__getattr__` in its
   namespace. Otherwise it is read directly, and any exception fails the
   release with a message to define `__version__` as a plain attribute.
   Earlier rounds tried to tell a missing lazy attribute from a broken
   reader by inspecting the `AttributeError`; every refinement left a new
   silent pass, so the check now fails loudly instead of guessing.
   Every hashed RECORD entry under the module's path must still match the
   file on disk, so a dependency that overwrites any of them, including a
   generated `_version.py`, is caught.
   The probe writes exactly one record tagged
   with the nonce to file descriptor 1 and calls `os._exit(0)`. Every
   module is imported; no static pre-filter decides whether to look,
   because the static reader is blind to exactly the cases this check
   exists for.
3. **The comparison.** Exactly one record with the run's nonce is required.
   A module with no file origin, one loaded from the standard library,
   one that is not among the wheel's files, or one whose file was
   overwritten fails, each with its own message.
   The value must be a `str` equal to the release version as written, or to
   its canonical PEP 440 form, so `1.0.0-rc1` matches a package reporting
   `1.0.0rc1` while `v1.0.0` or `1.0` do not. Probe output is decoded with
   replacement, so a stray non-UTF-8 byte cannot crash the release. Code
   inside the package can still read the nonce and forge a record on
   purpose; the check guards against accident, not a hostile package.
   The wheel is installed exactly as a user would get it, so a dependency
   that resolves only through a `[tool.uv.sources]` git pin fails the
   install loudly; the project must publish that dependency or set the pin
   in its wheel metadata.
4. **Skips.** A module with no `__version__` at run time is recorded with
   the `SkipRecorder`, so it appears in the end-of-run recap. A run resumed
   past phase 3 records that the check did not run and says to re-run from
   `build` if `dist/` changed. An import failure, a mismatch, a malformed or
   missing record, a module absent from the wheel, an invalid release
   version, or an empty `dist/` fails the phase, naming both values and the
   wheel.

DES-034 still decides what phase 2 bumps. This check decides whether the
release may proceed, so a miss in the static classifier becomes a loud
failure instead of a stale ship.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| Keep tightening the static classifier | Each round found a new hiding place; static analysis of arbitrary Python cannot be sealed. |
| Skip the import when the static reader finds no `__version__` | The static reader is blind to `globals()`, `setattr`, `exec` and PEP 562 versions, the exact cases this check exists for; review showed each one passing. |
| Verify in phase 11 | Phase 11 runs after the tag publishes, too late to stop a bad release. |
| Import the source tree instead of the wheel | It tests the checkout, not the artifact that ships; packaging mistakes would pass. |

## DES-036: Release Verify Matches the User's Install, and the Tap Is Propagated

**Date:** 2026-11-04
**Status:** SETTLED
**Topic:** What Phase 8 installs and restarts, and how the Homebrew tap stays current

### Context

Phase 8 ran `uv tool install <pkg>==<ver>`, which ignores the project's lock.
For quarry v3.5.5 that put the operator's tool env on lancedb 0.41.0, though
the release was locked and tested on 0.40.0. Phase 8 also never restarted the
running daemon, so doctor checked a process still running the previous
release. The release verified an environment no user receives. Separately,
no phase touched the Homebrew tap, so quarry's formula stayed on 3.0.3 for
many releases.

### Design

1. **Pins come from the release tag.** Phase 8 reads `install-constraints.txt`
   and `install-overrides.txt` with `git show v<X>:<file>`, never from the
   working tree, so the verified pins are the shipped pins. The tag must
   resolve; it is fetched once if missing. An empty `ls-tree` means the file
   is absent, so the install is unpinned and the release logs it. Any other
   git error fails the phase. A pin read never degrades silently.
2. **Restart is declared, never guessed.** A project names its user service
   in `[tool.punt-kit.release.service]` (`systemd`, `launchd`). With no
   declaration nothing is restarted. With one, the manager is chosen from the
   declared names that are available on this host, preferring the platform's
   native manager. If the manager cannot be queried, the phase fails. If the
   service is not loaded, the release records a manual-action skip. A
   restart must yield a new nonzero PID. If the tool was linked
   to a checkout, that checkout is relinked in a `finally`; otherwise the
   published release stays installed.
3. **The tap is propagated like any sibling.** A project opts in by having a
   `brew-formula` make target. Phase 10e regenerates
   `../homebrew-tap/Formula/<name>.rb` through that target, requires both the
   formula's `version` and its archive URL to name the release, adds the tap
   CHANGELOG entry, and PRs it. Recovery owns only that project's formula and
   the tap CHANGELOG, and only for an opted-in project, so another tool's
   in-progress formula edit is never reset. Phase 11 checks the formula
   committed on `origin/main`, not the working tree.

The invariant: a green release means the published package, installed the
way users install it, ran as the live service, and every opted-in channel
names the release.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| Read the pins from the working tree | The working tree can differ from the tag, so the release would verify pins it did not ship. |
| Treat any `git show` failure as "no pins" | A missing local tag (a resumed run on another clone) would silently verify an unpinned install, the exact drift this exists to stop. |
| Guess the service from the CLI name | It could restart a daemon the project never registered, or miss one named differently. |
| Treat an unreachable service manager as "no service" | The release would again verify the old daemon, with no signal. |
| Own all of `Formula/` in the tap | A release of one tool would reset another tool's uncommitted formula edit. |
| Regenerate the formula with `brew update-python-resources` | It resolves the newest dependency versions, not the lock, which is the drift being fixed. Generation belongs to the project, from its own `uv.lock`. |

## DES-037: MCP Caller Identity Comes From Hooks, and Sessions Belong to the Engine

**Date:** 2026-11-04
**Status:** SETTLED
**Topic:** How an engine learns which Claude Code session and agent is calling

### Context

Claude Code tells an MCP server nothing about who is calling. Measured against
Claude Code 2.1.309: a subagent shares its leader's MCP connection, the
connection id changes on every reconnect, and Claude Code prefers the
stateless 2026-07-28 protocol, which has no connection at all. Engines had each
improvised: lux keyed its MCP scope on a random per-connection key, vox on a
per-process UUID plus per-repo files, ethos on a hook-declared caller. ethos
(DES-074) showed hooks are the one place Claude Code states the session and
agent.

### Design

`standards/mcp-caller-identity.md` is the full specification. In short:

1. **Layer 1, required:** each plugin's PreToolUse hook stamps
   `_caller {session_id, agent_id}` on its own server's tools; the server
   strips it before validation and refuses a call that carries neither
   `_caller` nor another declared credential.
2. **Layer 2, for any engine holding per-session or per-agent state:** the
   engine opens its own session record (idempotent per `session_id`), issues a
   handle, and every session client — MCP leg, hooks, applets — presents it.
   A lease reaps abandoned sessions; SessionEnd closes them.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| Key on the MCP connection (`Mcp-Session-Id`) | Shared by the leader and every subagent, replaced on reconnect, absent in the stateless protocol (all measured). |
| Bridge through mcp-proxy | It passes only the Claude process id, no session or agent; it speaks WebSocket only; Claude Code already reconnects HTTP servers itself. |
| Use OAuth identity | An MCP token authorizes a user through a client and is reused across sessions; it does not name a session or agent. Authorization and caller identity are separate concerns. |
| Detect Claude Code (env, process tree, `clientInfo`) and demand `_caller` only from it | Detection misfires (ethos records `CLAUDECODE=1` inherited by non-Claude clients), and reading `clientInfo` per call from fastmcp middleware was not shown to work. Declared channels per client type remove the guess. |
| Declare `_caller` on every tool schema | Puts transport plumbing in every tool and in what agents see; middleware stripping keeps tools unchanged. Allowed where a framework cannot strip (ethos, Go). |
| Stamp Claude's `session_id` only, no engine session | Leaves the engine without authority over its own records and gives hooks and applets nothing shared; vox's split state is the result. |
| Key main-thread state on `CLAUDE_PID` | The pid changes on every `--resume` (measured), orphaning the leader's state. |

## DES-038: One Shared Sibling Lock for Every Tool's `CLAUDE.md` Import

**Date:** 2026-11-15
**Status:** SETTLED
**Topic:** How `punt enable` and the other tools serialize edits to one repo
`CLAUDE.md` and `.claude/settings.json`, and why punt copies biff's writers

### Context

Every punt CLI's `enable`/`disable` edits the same repo `CLAUDE.md` (its
`@`-import line) and `.claude/settings.json` (its permission rules). Two tools
toggled at once must not lose each other's edit. Writes land through an atomic
temp-file rename, so the host file's inode changes on every write.

### Design

1. **The lock is a sibling, not the host.** Each writer takes an exclusive
   `flock` on `.<host-name>.punt-import.lock` beside the host for the whole
   read-modify-write. A lock on the host would be held on an inode the rename
   replaces, so a second writer opening the new file would not wait.
2. **The name is tool-agnostic.** `punt-import`, not `<tool>-import`, so every
   tool contends on one inode (`tool-enable-disable.md` §2.4). The file stays
   after the write, so all tools keep sharing that inode; `punt init`
   gitignores `*.punt-import.lock`.
3. **The lock opens with `O_NOFOLLOW` and without `O_TRUNC`**, so a lock path
   committed as a symlink cannot redirect or truncate a file outside the repo.
4. **The writers are copied from biff, not imported or symlinked.**
   `claude_md.py` and `claude_permissions.py` are ports of biff's reference
   implementation, held to the same tests.

### Rejected alternatives

| Alternative | Why rejected |
|---|---|
| Lock the host file itself | The atomic rename replaces the inode, so the lock no longer covers the file the next writer reads. |
| Per-tool lock names | Two tools would hold different locks and race on the same host. |
| Delete the lock after each write | A writer could lock a just-unlinked inode while another creates a new one, splitting the lock. |
| Depend on biff as a library | punt-kit would install biff's runtime (MCP server, NATS relay) to reuse two small modules. |
| Symlink biff's files into punt-kit | A symlink into a sibling checkout does not survive a wheel build or a fresh clone. |

## DES-039: CLI `ask` Carve-Out Is Per-Unsafe-Verb Only, No Flag Catch-All

### Design

A tool's `enable` set grants a broad allow per surface (`Bash(<cli>:*)`, the
MCP server wildcard, `Skill(<plugin>:*)`) plus exact `ask` carve-outs. For the
CLI surface the carve-out is `Bash(<cli> <verb>:*)` for each unsafe verb and
nothing more. There is no `Bash(<cli> -*)` catch-all.

### Why

The `ask` tier is a safety net, not a security boundary. It surfaces the common
form of a mutating verb (`<cli> uninstall`) so a person sees it before it runs;
it does not attempt to gate every spelling of every operation. Punt Labs tools
ship no operation dangerous enough to need a real gate here — `ask` beats
allow only to raise a prompt, and a prompt is a courtesy, not a control.

A catch-all `Bash(<cli> -*)` was previously listed to also prompt a global
option placed before the verb (`<cli> --quiet uninstall`). It is removed
because the same glob matches read-only `<cli> --version` and `<cli> --help`,
which have no verb and are not unsafe — so every tool's `enable` made those
harmless commands prompt. That is noise, not safety, and it is the cost the
catch-all actually imposed in practice (`biff --version` prompting on every
call). A global flag before an unsafe verb now runs under the broad allow,
accepted deliberately.

### Rejected Alternatives

| Alternative | Why Rejected |
|-------------|-------------|
| Keep `Bash(<cli> -*)` in the ask tier | It prompts read-only `--version`/`--help` (no verb, not unsafe) on every call — noise with no safety gain, since the tier is a net, not a boundary. |
| Keep the catch-all, add explicit allow exceptions for `--version`/`--help` | Maintains a growing exception list and re-breaks on each new read-only flag; the per-verb rule needs no exceptions. |
| Treat the flag-before-verb bypass as a security hole to close | The `ask` tier was never a security boundary; closing a "bypass" in a courtesy prompt is effort against a threat model Punt Labs tools do not have. |

## DES-040: Shared Observability and One Span per CLI Invocation

**Date:** 2026-11-19
**Status:** SETTLED
**Topic:** Private diagnostics and privacy-safe local command telemetry

### Context

Punt needs durable diagnostics at each process entry point and typed local
telemetry without recording arguments, paths, subprocess output or exception
content. Logging, privacy, rotation and telemetry transport belong in the shared
`punt-observe` package, not in each consumer.

### Design

Initially, `punt-observe` was pinned to Git commit
`53e657555cab240795c850ea7f0e4dd77a8d98fc` because it was not yet on PyPI.
PyPI rejects direct-reference dependencies: a punt-kit PyPI release therefore
required publishing punt-observe first and replacing the Git reference with a
released version. Publication timing was Jim's call; the adoption change published
neither package.

Release prerequisites reject direct URL references in `[project].dependencies`
and every `[project.optional-dependencies]` group, including VCS, archive and
local-file references. The metadata-only PyPI-compatibility check runs before phase selection on
every invocation, including resumed releases, and at the start of Phase 1.
Its remedy names the dependency and any optional group: publish it to PyPI and
pin a version before releasing. This prevents discovering the distribution
constraint only during a post-tag PyPI upload.

`EntryPointLogging` binds the process role and terminal policy to the shared
configuration boundary. Libraries only obtain module loggers. Diagnostics
remain separate from the shared package's local SQLite telemetry store.

`ObservedGroup` wraps Typer's outer invocation boundary, not individual command
callbacks. It records one `punt.cli.command` v1 span for success, help, usage
errors and failed commands, with a closed vocabulary derived from the actual
registered commands, an outcome enum and a JSON-output boolean. Nonzero exits
are errors; zero exits are successful. Original exceptions and exit codes are
preserved. Shutdown waits at most two seconds. Off switches and failure isolation
remain owned by the shared facade; instrumentation never imports exporters.

### Amendment — 2026-11-20: PyPI distribution

`punt-observe` is now published on PyPI and pinned as `punt-observe==0.1.0`.
This supersedes the Git pin and publication prerequisite above. The general
PyPI-compatibility release guard and its tests remain: direct references in
runtime dependencies or any optional-dependency group are rejected before
tagging, both in Phase 1 and before phase selection on resumed releases.
The check is independent of punt-observe's distribution source. Releases no
longer need to wait for the shared package's publication. Version 0.1.0 includes
the fork-hook and exit-flush fixes; schema and lifecycle ownership remain unchanged.

### Rejected Alternatives

| Alternative | Why Rejected |
|---|---|
| Vendor diagnostics or telemetry code | Duplicates security-sensitive rotation, redaction and failure isolation. |
| Use an unpinned Git branch | Makes installation and release inputs mutable. |
| Publish punt-kit with the direct Git dependency | PyPI rejects direct-reference dependencies. |
| Decorate individual callbacks | Misses help and parsing failures and can double-count grouped dispatch. |
| Record raw argv or exception messages | Exposes paths and content outside the closed telemetry schema. |

## DES-042: Advisory Edit Checks and One Handoff Dispatcher

**Date:** 2026-11-23
**Status:** SETTLED
**Topic:** Repository agent quality gates

### Context

Running the full quality gate after every edit blocks incomplete work and
repeats expensive tests. The ethos plugin already dispatches `SubagentStop`.

### Design

Select the repository's named `punt-kit` check set through `.punt-labs/ethos.yaml`.
Edits run scoped, read-only advisory checks and fail open. Commits block on
staged-file checks and source ratchets. Handoff blocks on `files: all`,
`make check`, with the matching ethos plugin as its sole dispatcher.
Ethos skips handoff checks, including `files: all`, for a provably read-only
agent: an unchanged start fingerprint and no own or recent unattributed
mutating audit entries. Missing or unreadable evidence runs the gate.
Generated agents remain owned by ethos; seed the full bundle before regeneration.
The check set and its prerequisites document, `docs/advisory-checks.md`, were removed with ethos from this repository; they remain in git history.

### Rejected Alternatives

| Alternative | Why Rejected |
|---|---|
| Full `make check` after each edit | Blocks partial work and repeats the whole suite. |
| Add a project `SubagentStop` dispatcher | Duplicates the plugin dispatcher and runs the full gate twice. |
| Hand-edit generated agent hooks | Regeneration overwrites local changes; the generator owns stdin forwarding. |

## DES-043: CLAUDE.md Marker Migration Has a Dedicated Collaborator

**Date:** 2026-11-23
**Status:** SETTLED
**Topic:** Safe removal of legacy managed CLAUDE.md sections during init

### Design

`punt init` delegates CLAUDE.md marker migration and standards-reference
updates to `punt_kit.claude_markers.ClaudeMarkers`. Complete, matching
`punt:begin` / `punt:end` sections are deleted, preserving surrounding user
prose and bare imports. Fenced examples are ordinary content. Makefile marker
sections remain a separate mechanism and are untouched.

Malformed, nested, mismatched or unterminated marker structures produce a
warning and skip stripping the file; missing standards references are still
appended. The update holds the shared CLAUDE.md import lock and uses atomic
replacement, preserving the file's BOM, line endings and permissions.

### Why

The collaborator isolates the migration grammar and file-update behavior from
init's orchestration. Inlining it regressed init's complexity and module size.
Extraction instead improves init's average complexity from 6.50 to 6.36 and
module size from 560 to 548. Its added dependency raises efferent coupling
from 7 to 8, accepted through a file-scoped, audited coupling relaxation with
source `PL-971`, not a blanket rebaseline.

### Rejected Alternatives

| Alternative | Why Rejected |
|---|---|
| Inline marker migration in init | Regresses init's complexity and size ratchets and mixes parsing with orchestration. |
| Reuse seed's section replacement parser | Normalizes line endings and treats malformed sections as fatal; migration must preserve user content and continue reference initialization. |
| Strip through an unmatched begin marker | Risks deleting user-owned content without a matching section boundary. |

## DES-046: Enable Has a Shared and a Personal Scope

**Date:** 2026-11-27

**Decision.** `<tool> enable` / `disable` take `--scope project|local`,
defaulting to `local`. Shared (`project`) scope writes the committed marker,
guide, `CLAUDE.md` import and `.claude/settings.json` grants; personal
(`local`) scope writes only ignored files: `.punt-labs/local/<tool>/`,
`CLAUDE.local.md` and `.claude/settings.local.json`. Tool-owned import lines
and permission entries are inserted in sorted position and never moved; a
write whose bytes would not change does not happen; a deposited guide changes
only on `enable --refresh`. A committed `.punt-labs/<tool>/opt-out` records a
deliberate project-wide off that `enable` and automation honor. "Off" is
defined: MCP tools dormant, hooks no-op, daemons ignore the repo. See
[tool-enable-disable.md](standards/tool-enable-disable.md) §2.3–§2.8, §2.15.

**Why.** One writer expressed both team policy and personal intent, so a
personal toggle dirtied tracked files. Appending imports and grants made the
committed bytes depend on enable order (PL-1752); `enable` as the upgrade path
let any version difference rewrite committed guides (PL-1111); and with no
recorded opt-out, agent-start enable loops re-enabled tools a repo had turned
off by hand.

**Rejected.**

- *Move all configuration to home.* Clones would stop being reproducible, and
  team policy would leave code review.
- *Default to shared scope.* Keeps the churn: a person trying a tool would
  still edit `CLAUDE.md` and `.claude/settings.json`. Team enablement is the
  rarer, reviewed act, so it carries the flag.
- *Sort the whole host file or settings array.* Reorders human lines and
  entries the tool does not own.
- *Opt-out as a key in tool config.* Every tool would need its own parser, and
  hooks gate with a file test; an empty file needs neither.
- *Pin guide bytes by version stamp.* Still rewrites on every pin bump; an
  explicit refresh makes the upgrade one reviewable diff.

## DES-047: Punt Adopts Scoped Enablement Through Its Existing CLI

**Date:** 2026-11-28

**Decision.** Punt ships the personal default immediately, matching the ethos,
lux and vox rollouts, rather than staging the default change across two releases
as described in TED-32. Existing project markers, guides, imports and grants stay
where they are. A shared change must explicitly pass `--scope project`. In a
checkout without the personal ignore baseline, punt provisions Git's local
`info/exclude` and verifies the targets are ignored and untracked.
Refusing personal enablement when the baseline is missing would make it
unusable in otherwise valid checkouts; vox's local excludes showed that
refusal is unnecessary.

**TED-35 exception.** Punt's plugin is CLI-backed and ships no MCP tools (see the
[permissions standard](standards/permissions.md)). `/punt:enable` and
`/punt:disable` call the CLI, which calls the same library implementation; a
dedicated MCP server would add another runtime without adding an enablement
capability.

## DES-048: The Required-Checks Waiter Bounds Its Wait for a Required Check

**Date:** 2026-12-07

**Decision.** `punt release` waits for the required checks on the release PR,
and each wait has a bound that is shorter than the overall `CI_WATCH` deadline:

- The no-checks grace window (`NO_CHECKS_GRACE`, 5 minutes) runs only while
  nothing is registered or running. It is suspended while other registered
  checks run, and it starts again at the first poll that sees none running. A
  required job that depends on other jobs (a `check` job gated on the test
  matrix) has no check run until those jobs finish, so a fixed grace would
  fail a healthy release.
- A required check that branch protection or a ruleset names but that is not
  listed on the PR, and a listed required check that stays pending, each have
  a limit of `REQUIRED_CHECK_APPEAR` (45 minutes). Each pending check run has
  its own limit, keyed by its run id (a status context, which has none, by its
  name), counted from the first poll of an unbroken run of polls that saw it
  pending; a re-run or a replacement run of the same name starts its own.
- A test matrix that gates a required job and runs past 45 minutes fails the
  release, even while its jobs are still running. Split the matrix, or require
  a check that runs sooner.
- The overall wait is still bounded by `CI_WATCH` (2 hours).

**Rejected alternative.** Waiting unbounded until `CI_WATCH` for any check to
appear. A check that never finishes (a dead runner, an environment awaiting
approval, a status stuck pending) would hold the release for the full two hours
before failing, and the operator would learn nothing from the failure. The
45-minute limit covers a test matrix that gates a required job and surfaces a
stuck check long before the overall deadline.

## DES-049: Qodo Is the Only Remote Reviewer

**Date:** 2026-12-07
**Status:** SETTLED
**Supersedes:** the Bugbot half of DES-032 point 2 and DES-033's machine B

**Decision.** Qodo is the only remote PR reviewer (operator ruling
2026-12-07). `merge_gate` in `standards/pr-review.md` has no Bugbot terms:
`pending(pr)` waits on Qodo (and a requested Copilot review) for the current
round, and round 2 is one `/agentic_review` comment. `bugbot_in`, `rerun(N)`,
`bugbot_open`, `bugbot_stuck`, and the stuck-run proceed and wait rulings are
gone from the standard, from `workflow.md`, and from the formal model.
`standards/pr-review-model.tex` is one machine: with no Bugbot side there is
no second machine to split off, and its deadlock-freedom argument no longer
needs machine B's lemma. ProB visits every state with no counterexample at
COMMIT 3 / FINDING 1 (660,063 states) and COMMIT 2 / FINDING 2 (243,246
states), each under 2 GB. `punt repo init` no longer lists a Bugbot setup
step.

**Alternatives.** *Keep Bugbot as an optional reviewer.* Every optional
reviewer adds terms to `pending` and `merge_gate` that each repo must read
the same way; no repo uses Bugbot, so the terms would gate nothing.
*Keep machine B in the tree unreferenced.* A model nobody checks drifts from
the prose it claims to describe.

## DES-050: Layers and Goal Gates in `make check`, Layers Goal Enforced

**Date:** 2026-12-08
**Status:** SETTLED

**Decision.** `make check` runs the six oo-ratchet gates python-oo-ratchet
runs on itself: `check-oo`, `check-coupling`, `check-suppressions`,
`check-layers`, `check-design` and `check-goal`. `check-layers` fails on any
import between rings that the committed layers baseline does not list.
`check-goal` runs `oo-ratchet goal show`, which exits 1 when an enforced goal
is over its allowance. The layers goal is enforced at `allow = 86`, today's
count, and the other goals stay advisory.

Three things keep the crossing count from rising. `check-layers` with
`--require-base` reads the baseline at the merge base, so neither a new
import nor a hand-edited baseline gets past it. `goal show` only warns when
an allowance rises, so `tests/test_ratchet_workflow.py` asserts the layers
goal is enforced with `allow` equal to the measured count. That test fails a
raised allowance, and it fails a commit that retires a crossing without
lowering `allow`, so `check-goal` keeps failing on the next new crossing.

The Ratchet workflow runs every gate in a step even after one fails, then
fails the step if any did, so each gate's verdict reaches the log. On a pull
request it runs layers and goal against the merge base. On a push to `main`
it runs layers, design and goal against the pre-push tip, with `--tripwire`
for layers. When that tip is not in the clone it compares against `HEAD~1`
and emits a warning saying so. `design-shadow` is renamed `check-design`,
keeping its environment-quoted `DESIGN_BASE` ref.

**Alternatives.** *The noun-verb CLI (`oo-ratchet oo check SRC`)* that
python-oo-ratchet's Makefile uses. The pinned 0.10.0 parses `check` as a source
path and exits 2. The noun-verb CLI exists only on python-oo-ratchet's `main`,
after the v0.10.0 tag, so the targets keep the flag syntax until a release
carries it. *Enforce layers at `allow = 0`*, as python-oo-ratchet does. That
fails `make check` on 86 existing crossings. Clearing them is a package
restructuring that needs its own ratified design. *Leave the layers goal
advisory.* Then only the baseline gate would catch a new crossing, and the
goal would never fail CI.

## DES-052: A Tool Is One Daemon Reached by Thin Clients

**Date:** 2026-12-09
**Status:** SETTLED (directed by Jim, 2026-12-09). Three call rules and the
schema format in the design are marked there as not yet decided.

**Decision.** Every Punt Labs tool follows
[docs/designs/tool-architecture.md](docs/designs/tool-architecture.md). In
brief:

1. One daemon holds all logic and all state, per user and per client. The
   command line, the library, hooks and AI tools are thin clients that keep
   only a read cache. A local daemon is always an option; a remote one is a
   choice.
2. Every daemon serves REST for every command and every hook, serves MCP, and
   pushes notices on a WebSocket the client opens.
3. Mutual TLS on every connection, local included. Daemons are multi-user.
   Secrets are held by the daemon.
4. Claude Code reaches a daemon through `mcp-proxy`. Session identity is what
   the AI tool declares; nothing reads the process tree.
5. Python code is a workspace of distributions (wire, client, command line,
   daemon, and a no-code `punt-<tool>`), each with fixed subpackages and a
   four-ring oo-ratchet table with every goal at zero. The command line may be
   Go or Rust. Wire types are generated from one schema.
6. A small tool may run without a daemon, written so that a later move to one
   changes nothing for its users.

The standards in `standards/` are rewritten one at a time to state these
rules. Until a standard is rewritten, this decision governs where the two
disagree.

**Alternatives.** *A REST interface only where a tool needs one.* Rejected:
commands and hooks then travel different paths in different tools, and one
`mcp-proxy` cannot serve them all. *Client-side state for speed.* Rejected in
favour of a read cache that the daemon's replies fill, so a client is never an
authority. *A weaker, token-based path for local connections.* Rejected: a
local daemon and a remote one are the same daemon. *One distribution with
optional extras.* Rejected: a client could still import the daemon's code, and
nothing but review stopped it. *Identity inferred from the process tree.*
Rejected: ethos measured it resolving six concurrent sessions to one key.

**Amendment 2026-12-10 (directed by Jim, 2026-12-09).** The call rules are
decided, and the design document states them:

1. A read is sync. A write is async by default: the daemon records it, replies
   that it is accepted with a job id, and pushes a notice when it finishes. A
   write is sync only as a named exception.
2. The operation is sync or async, never the caller. No flag changes it.
3. Every write carries a client-chosen request id; a repeat returns the first
   result.
4. The command line returns as soon as a write is accepted. This makes clause
   CLI-18 of `standards/cli.md` uniform.
5. Looking up a job is an ordinary read operation on every interface. There is
   no special MCP tool for it.

Also recorded: the wire schema format is not chosen, with OpenAPI plus JSON
Schema and Protocol Buffers served with Connect as the candidates; a system may
add a binary stream for a measured high-rate path, never between an AI tool and
a daemon; and opencode and pi are described from their documentation, which
shows opencode needs a plugin for session identity, pi's extension is
TypeScript with no client class, and neither documents client certificates for
MCP.

## DES-053: Agents use the Qodo MCP server for reviews

**Decision.** Use the managed MCP tools for local and remote reviews.
Keep the operation ID, honor the polling interval, and report an incomplete
review after 15 minutes. Retrieve and verify every result page.

**Alternatives.** The CLI requires repeated interactive sign-in. Reading
rendered comments loses the reviewed commit and finding state.

**Outcome.** The local and remote review procedures use the same server.
The review standard defines the tools and the workflow names their results.

## DES-054: Test plugin selection through the consumer installer

**Date:** 2026-12-19

**Decision.** Biff owns the first implementation. Punt Kit publishes the
[selection contract](standards/install-cli-only.md) and compares observations
from the consumer's test adapter. Extract reusable code after installed
artifacts demonstrate the behavior. Duplicating detection in a template or
requiring a separate release would create another version to coordinate
before the first consumer can prove the contract.

**Alternatives.** A boolean skip flag cannot express arbitrary subsets of
four hosts. A separate `install-cli.sh` would duplicate core installation.
Installing then removing a plugin fails on policy-blocked machines and can
leave marketplace registrations behind. Making core-only the default drops
integration for users expecting automatic setup. Inferring policy from an
install failure would hide network and authentication errors. Accepting
truthy strings would change what existing environment values mean.

**Outcome.** One entry point takes a list or `none`. Legacy opt-outs remain
safe during migration. The checker reports mismatched field names without
printing potentially sensitive adapter output.

## DES-055: punt install registers the marketplace by its HTTPS address

**Date:** 2026-12-30

**Decision.** `punt install` registers the marketplace as
`https://github.com/punt-labs/claude-plugins.git`, which clones without an SSH
key. It accepts an existing registration of that repository by short name,
HTTPS or SSH address, and updates it without registering it again. For the
Claude Code command it runs, each form of a punt-labs address that Git would
fetch from GitHub without HTTPS is rewritten to HTTPS. Git set to use another
host, such as a mirror, keeps using it.

**Alternatives.** Registering again by HTTPS: Claude Code refuses to add a
marketplace over one of the same name. Rewriting every form to HTTPS whatever
Git is set to do: it bypassed a user's mirror. Leaving Git's settings alone: a
user whose Git sends GitHub traffic over SSH, and who has no usable key, could
not register the marketplace.

**Outcome.** An address with an unusual spelling, such as `Punt-Labs`, is
accepted but not rewritten, because Git matches addresses by exact case. If Git
uses SSH for it and there is no key, the update fails with an error.
