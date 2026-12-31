# Permissions Standards

**Updated:** 2026-11-27

Rules for Claude Code permission configuration across all Punt Labs projects.
Defines what agents can do automatically, what requires approval, and what is
blocked entirely. Each obligation is a `PERM-<n>` clause; implementation rules
live in [Python](../lang-rules/python/python-enablement.md) and
[Go](../lang-rules/go/go-enablement.md).

---

## 1. Permission Tiers

Claude Code uses a three-tier permission model:

| Tier | Behavior | Where defined |
|------|----------|---------------|
| **Allow** | Auto-approved, no prompt | `settings.json` (checked in) or `settings.local.json` (gitignored) |
| **Prompt** | User approves or rejects each time | Default for anything not in allow or deny |
| **Deny** | Blocked entirely, cannot be approved | `settings.json` (checked in) |

### PERM-1: Promote a rule to allow or deny deliberately

**Applies to:** python, go

The prompt tier is the safety net. Most tools fall here by default. Only
promote to allow when the tool is safe for autonomous use; only promote to
deny when the tool should never run, even with explicit approval.

### PERM-2: Write path rules only as `Read(path)` or `Edit(path)`

**Applies to:** python, go

Claude Code matches path-scoped rules under exactly two tool names:

| Form | Covers |
|------|--------|
| `Read(path)` | Read, Glob |
| `Edit(path)` | Write, Edit, MultiEdit, NotebookEdit |

**`Write(path)`, `MultiEdit(path)`, `NotebookEdit(path)`, and `Glob(path)` are
not valid rule forms.** Each matches nothing and prints a warning at every
session start, in every project that carries it:

> Permission allow rule (...): `Write(.env)` is not matched by file permission
> checks — only `Edit(path)` rules are. Use `Edit(.env)` instead (Edit rules
> cover all file-editing tools).

This applies to all three tiers. A dead `deny` rule is not an unenforced guard
— it grants nothing and blocks nothing — but it is warning noise in every
session, so it must still be removed.

The bare tool name (`Write` with no parentheses) is a different thing and is
valid: it gates the tool itself rather than a path. See section 3.

This applies to `settings.local.json` exactly as it does to `settings.json` —
the warning names whichever file the rule came from.

`punt repo audit` reports unmatched rules in both files. `punt repo init` removes them.

### PERM-3: Remove dead rules and never rewrite them

**Applies to:** python, go

**Cleanup drops dead rules; it never rewrites them.** Every rule it removes
was already inert, so effective permissions are identical before and after.
Rewriting would not be — in either tier:

| Tier | Rewriting an orphan would... |
|------|------------------------------|
| `allow` | switch on a grant that has never been in effect |
| `deny`, `ask` | switch on a block that has never been in effect |

Neither is a cleanup; both are policy changes wearing a cleanup's clothes. The
deny case is the more damaging of the two, because a deny cannot be overridden
by approval — activating one can hard-break a workflow that has been writing
that path for months, with no escape but editing the file.

#### Why the wrong intuition is attractive

The rule above was originally written the other way round, on the reasoning
that repairing a broken *guard* only tightens things, and tightening is the
safe direction. That reasoning is wrong, and it is worth naming the error
because it is easy to re-derive.

**"Safe direction for security" and "safe to do silently" are different
properties.** They come apart precisely when the operation is billed as a
cleanup, because a cleanup carries an implicit promise: nothing about the
system's behavior changes, only dead weight goes away. A silent tightening
breaks that promise. That is what makes it a defect rather than an
improvement — not the direction it moves in, but the fact that it moves at
all while claiming not to.

The test to apply is not *"is this change more restrictive?"* but *"could a
user observe a behavior difference after this command that they did not ask
for?"* If yes, it belongs behind an explicit action, not inside a cleanup.

A tool may always report what it found. Deciding what a rule was *supposed*
to do requires knowing the author's intent, and the tool does not have it.

So the tool reports and lets the operator decide. Each removal says which case
it was:

```text
dead rule removed: Write(.env) — Edit(.env) already covers it
dead rule removed: Write(build/**) — never took effect; add Edit(build/**) to deny if you meant it
```

The first is purely redundant. The second is a rule that never did anything,
and only a human can say whether it was supposed to.

---

## 2. File Split

### PERM-4: Split grants between the shared and the local settings file

**Applies to:** python, go

Permissions are split across two files based on portability:

#### `settings.json` (checked in)

Portable permissions that apply to all collaborators on the project.

Contains:

- MCP wildcards: the baseline `mcp__github__*`, plus each enabled tool's
  MCP wildcard, plugin-bundled or native (section 3)
- Build tool Bash commands
- `Skill()` rules, each owned by its plugin's `enable` (section 3)
- WebFetch domain allowlist
- Deny rules
- Project-specific entries (hooks, env, additionalDirectories)

#### `settings.local.json` (gitignored)

Machine-specific permissions tied to local paths or OS-specific tools.

Contains:

- `Read(path)`/`Edit(path)` with absolute or `~` paths
- OS-specific commands (e.g., `Bash(say:*)` on macOS)

**Every project must gitignore `settings.local.json`.** Add to `.gitignore`:

```gitignore
.claude/settings.local.json
```

---

## 3. Required Allow Rules

### PERM-5: Grant each MCP wildcard from the baseline or one tool's `enable`

**Applies to:** python, go

**A permission value lives in exactly one place**: either in this section's
baseline, or in exactly one tool's `<tool> enable` set ([PERM-14](#perm-14-grant-every-surface-on-enable-with-ask-carve-outs)). Never both. The baseline holds only values no `enable` owns.

The baseline MCP wildcard is one entry:

```json
"mcp__github__*"
```

`github` is not a Punt Labs plugin — it ships with Claude Code, no `enable`
owns it, and these settings scaffold a development environment.

Every Punt Labs plugin wildcard (`mcp__plugin_vox_mic__*`,
`mcp__plugin_quarry_quarry__*`, and so on) is granted by that tool's `enable`
and removed by its `disable`. `punt repo init` never seeds one, and a repo carries a
plugin wildcard only because that tool is enabled there.

Each plugin wildcard is the tool prefix Claude Code derives from the plugin manifest:
`mcp__plugin_<plugin>_<server>__*`, where `<server>` is a key under
`mcpServers` in the plugin's manifest — `.claude-plugin/plugin.json` under the
plugin root, which is `plugin/.claude-plugin/plugin.json` in a DES-025 repo and
the checked-out subdirectory itself in an install. Derive the prefix
from the manifest rather than guessing it — `prfaq` and `punt` ship no MCP
server, and a wildcard naming a plugin that has none matches nothing while
looking like a working grant.

The wildcard a tool's `enable` grants is the one its own installer registers
the server under: `mcp__plugin_<plugin>_<server>__*` when the plugin manifest
is the registration, `mcp__<name>__*` when the tool registers the server
natively through `claude mcp add` (`mcp__quarry__*`, `mcp__beadle-email__*`).
A plugin manifest may declare the server as well, but once a native server
exists the plugin proxy namespace grants no real permission, so the native
prefix is the grant. One value per tool, and the tool decides which; `disable`
removes the same value, under the same partition as every other `enable`
entry. A server registered by hand that no tool owns stays in
`settings.local.json`.

### PERM-6: Allow the baseline build tools, never `bash` or `sed`

**Applies to:** python, go

Every project must allow these generic Bash commands:

```json
"Bash(cat:*)",
"Bash(chmod +x:*)",
"Bash(claude mcp:*)",
"Bash(claude plugin:*)",
"Bash(export:*)",
"Bash(find:*)",
"Bash(gh:*)",
"Bash(git:*)",
"Bash(ls:*)",
"Bash(make:*)",
"Bash(pip index:*)",
"Bash(punt:*)",
"Bash(shellcheck:*)",
"Bash(tail:*)",
"Bash(test:*)"
```

**`Bash(bash:*)` and `Bash(sed:*)` must not be allowed.**

`Bash(bash:*)` permits any command at all, because `bash -c "<anything>"`
matches it. That makes every other entry in this list decorative and reaches
straight through the deny rules in section 4 — `bash -c "curl ..."` satisfies
the allow list while `Bash(curl:*)` is denied. Allowing it grants an
unrestricted shell in a file that is committed and rarely re-read.

`Bash(sed:*)` edits any file in place, bypassing the `Edit(path)` rules that
gate file modification.

`git` and `gh` stay. They are development tools, and these settings scaffold a
development environment.

Projects add their own build tools as needed:

| Project type | Additional allows |
|-------------|-------------------|
| Python | `Bash(uv:*)`, `Bash(uvx:*)`, `Bash(python3:*)` |
| Node.js | `Bash(npx:*)`, `Bash(npm:*)` |
| Swift | `Bash(xcodebuild:*)`, `Bash(xcodegen:*)`, `Bash(swiftformat:*)`, `Bash(swiftlint:*)` |
| CLI project | `Bash(<cli-name>-server:*)` when the project declares a `<cli-name>-server` entry point; nothing otherwise. The CLI rule itself is in `<tool> enable`'s set and reaches the tool's own repo the way it reaches every repo: by running `<tool> enable` there. `enable` grants the CLI, not the server binary, so the server rule stays here. |

`Bash(punt:*)` is baseline because `punt repo init` scaffolds this file and the
standards tool must run unprompted from the first scaffold; `punt enable`'s
set (tool-enable-disable.md § 2.10) is its guide import and its
`Skill(punt:*)` rule, never a CLI rule, so the value is in one place.

### PERM-7: Grant skills only by plugin-scoped name

**Applies to:** python, go

`Skill()` rules **are** enforced. `SkillTool` has its own permission layer,
documented in Claude Code's skills architecture:

> - explicit deny rules win first;
> - explicit allow rules are honored next;
> - prompt commands whose populated properties are all in a safe-property
>   allowlist are auto-allowed;
> - otherwise, the runtime asks the user and offers exact-skill and
>   `skill:*` local-settings rule suggestions.

A `Skill()` allow entry is required: without it, a skill whose
prompt-command properties fall outside the safe-property allowlist prompts the
user on every invocation. New properties default to requiring permission until
reviewed, so an auto-allowed skill can start prompting after an upstream
change.

**Scoped names only — short forms are banned.** Every skill is named, invoked,
and granted only by its plugin-scoped name: `biff:who`, `quarry:find`,
`vox:recap` — never the bare alias `who`, `find`, `recap`. This matches the plugin
namespace invariant ([plugins.md](plugins.md#namespace-scope): "the plugin name
prefixes **everything** — commands, MCP server tools, skills, agents, hooks").
A `Skill()` value is always plugin-scoped: the skill namespace is noisy — bare
names like `mail`, `send`, `inbox`, `find` collide across plugins, so an
unqualified `Skill(mail)` grant is ambiguous and over-broad. A tool must not expose a
short-form skill name, and no repo grants one. A short-form `Skill()` entry —
any skill name with no `plugin:` prefix — is non-conformant.

**`Skill()` rules are owned by the plugin's `enable`, not the baseline.** Each
plugin's `enable` set allows `Skill(<plugin>:*)` and puts an exact
`Skill(<plugin>:<cmd>)` in `permissions.ask` for each command whose
`allowed-tools` would make an unsafe operation run unprompted ([PERM-14](#perm-14-grant-every-surface-on-enable-with-ask-carve-outs)). `punt repo init` never seeds a `Skill()` rule; a repo carries one
only because that tool is enabled there, and `<tool> disable` removes it.

### PERM-8: Allow bare `Read`, `Edit` and `Write`

**Applies to:** python, go

Every project must allow file operations across the monorepo workspace.
Sub-agents do not honor path-scoped `Read(path)`/`Edit(path)` rules from
`settings.json` or `settings.local.json` — only the bare tool-name form
unblocks sub-agent file operations. Sub-agents silently fail every file
operation, including reads inside the current repo, when the allow list
contains only path-scoped entries like `Read(../**)`.

```json
"Read",
"Edit",
"Write"
```

The bare form grants Read/Edit/Write across the entire filesystem scope the
user runs Claude Code in; the path-scoped alternative was false protection
because sub-agents bypassed it, and the main session already has that scope
anyway. Deny rules (section 4) still enforce `.env`, `.envrc`, and
dangerous-bash guards.

#### Why

Claude Code sub-agents inherit the permissions allow list from
`settings.json`. When `Read`/`Write`/`Edit` are not present as bare entries,
the default tier is `prompt`, which auto-denies in non-interactive background
sub-agent execution. Path-scoped forms (`Read(../**)`) are not honored by
sub-agents in testing. The bare form is the only reliable unblock.

### PERM-9: Allow the research WebFetch domains

**Applies to:** python, go

Allow research domains relevant to org work:

```json
"WebFetch(domain:claude.com)",
"WebFetch(domain:docs.anthropic.com)",
"WebFetch(domain:elevenlabs.io)",
"WebFetch(domain:ics.uci.edu)",
"WebFetch(domain:survey.stackoverflow.co)",
"WebFetch(domain:venturebeat.com)",
"WebFetch(domain:www.anthropic.com)",
"WebFetch(domain:www.cartesia.ai)"
```

---

## 4. Required Deny Rules

### PERM-10: Deny the required operations in every project

**Applies to:** python, go

Every project must deny these operations. Deny rules block the operation
entirely — the user cannot approve them even if prompted.

#### Destructive operations

| Rule | Rationale |
|------|-----------|
| `Bash(rm -rf /:*)` | System destruction |
| `Bash(rm -rf ~:*)` | Home directory destruction |
| `Bash(dd:*)` | Raw disk writes, can overwrite devices |

#### Privilege escalation

| Rule | Rationale |
|------|-----------|
| `Bash(sudo:*)` | No agent should have root access |
| `Bash(su:*)` | No agent should switch users |

#### Network access

| Rule | Rationale |
|------|-----------|
| `Bash(curl:*)` | Arbitrary HTTP requests |
| `Bash(wget:*)` | Arbitrary HTTP downloads |
| `Bash(ssh:*)` | Remote shell access |
| `Bash(scp:*)` | Remote file transfer |
| `Bash(ftp:*)` | Remote file transfer |
| `Bash(tftp:*)` | Remote file transfer |
| `Bash(nc:*)` | Raw network connections, reverse shells |
| `Bash(netcat:*)` | Raw network connections |
| `Bash(ncat:*)` | Raw network connections |
| `Bash(telnet:*)` | Plain text remote access |
| `Bash(socat:*)` | Advanced network proxy |

#### Secrets and environment

| Rule | Rationale |
|------|-----------|
| `Edit(.env)` | Prevent creating or modifying environment secrets |
| `Edit(.envrc)` | Prevent creating or modifying direnv configuration |
| `Bash(direnv allow:*)` | Prevent trusting untrusted `.envrc` files |

`Edit(.env)` covers the Write tool as well as Edit — there is no separate
`Write(.env)` rule to add, and adding one produces a startup warning without
adding any protection (section 1).

#### Secret disclosure

| Rule | Rationale |
|------|-----------|
| `Bash(env)` | Bare `env` prints every variable, API keys included, into the transcript |
| `Bash(env:*)` | `env FOO=bar` with no command, `env --null` and `env -0` print the same dump |
| `Bash(printenv)` | Bare `printenv`, listed apart because a prefix rule may not match the zero-argument form |
| `Bash(printenv:*)` | Prints any one variable's value, or the whole environment |
| `Bash(set)` | Bare `set` prints shell variables and functions |
| `Bash(export)` | Bare `export` prints every exported variable with its value |
| `Bash(export -*)` | Every flag form of `export` (`-p`, `-n`, `-np`, `-n -p`, `--`) can print values |
| `Bash(declare)` | Bare `declare` prints every variable with its value |
| `Bash(declare -*)` | Every flag form of `declare` (`-p`, `-x`, `--`, combinations) can print values |
| `Bash(typeset)` | Bare `typeset`, the bash/zsh synonym of `declare`, prints every variable with its value |
| `Bash(typeset -*)` | Every flag form of `typeset`, the synonym of `declare` |

Deny the bare command and every flag form. Flags combine and reorder (`export
-np`, `export -n -p`, `export -pn`, `export -n --`), so enumerating them always
misses one; a single `-*` rule per command covers them all. A prefix rule may
not match the zero-argument form, so the bare command is denied as well.

Write the flag rules with no space before the `*`. Claude Code treats the `:*`
suffix as equivalent to a space-star, so `Bash(export -:*)` means `export - *`
and would miss `export -p`, `export -np` and `export --`, where the flag is
attached to the dash. `Bash(export -*)` is a character glob that matches every
word beginning with `export -`. Deny rules also match past a leading `VAR=x`
assignment, so `FOO=1 export -p` is refused too.

`env` is denied entirely. To set a variable for one command, use the shell
form: `VAR=value command`. To see what is set without printing values, use
`compgen -e`: it lists names only.

Plain assignment stays usable, because `export VAR=value` does not start with
`export -`. Set variables with `export VAR=value` or plain `VAR=value`. An
exact deny wins over a prefix allow, so `Bash(export)` is refused even though
`Bash(export:*)` is allowed. As a side effect, `declare` and `typeset` with any
flag (`-a`, `-i`, `-x` and so on) are refused too.

#### Known limitations

Deny rules match on command prefixes. Flags placed after arguments (e.g.,
`git push origin main --force`) may not match a deny rule for
`Bash(git push --force:*)`. These rules are guardrails against common
mistakes, not a sandbox.

Allowed interpreters (`python3`, `uv run`) can bypass network deny rules
programmatically. The deny list prevents direct invocation of network tools,
not all possible network access.

Allowed interpreters can likewise read the environment (`python3 -c` with
`os.environ`). The secret disclosure rules stop the common accident, not a
determined read.

---

## 5. Local-Only Permissions

### PERM-11: Keep machine-specific grants in `settings.local.json`

**Applies to:** python, go

The `settings.local.json` file contains machine-specific entries. These are
not checked in because they contain local paths or OS-specific commands.

#### Temporary file access

```json
"Read(/tmp/**)",
"Edit(/tmp/**)"
```

#### OS-specific commands

| OS | Rule |
|----|------|
| macOS | `Bash(say:*)` |

---

## 6. Plugin-Distributed Permissions

Plugins installed via the marketplace operate in arbitrary projects — not just
the plugin's own repo. They still need permissions so commands, skills, and
hooks run without constant approval prompts. Where those rules land is the
whole of this section.

### PERM-12: Grant plugin rules at repo scope, never globally

**Applies to:** python, go

Principle 1. **Repo scope, never global.** Every rule — Bash, `Edit`, web, and MCP tool
wildcards alike — goes in the repo's `.claude/settings.json`. No Punt Labs
tool, installer, or hook writes permission rules to
`~/.claude/settings.json`. A plugin has no business granting itself standing
permission in projects the user never pointed it at.

### PERM-13: Never write settings from a hook

**Applies to:** python, go

Principle 2. **No hook writes settings.** The SessionStart hook deploys commands; it
never edits a settings file — see [plugins.md](plugins.md).

### PERM-14: Grant every surface on `enable`, with `ask` carve-outs

**Applies to:** python, go

Principle 3. **The user asks for it.** The installer installs; it does not grant. Rules
land when the user runs `<tool> enable` (or the plugin's own permissions
command) inside a repo. Installing a plugin is not consent to edit files in
every repo on the machine. `enable` grants every surface the tool ships, and
`disable` removes exactly the set `enable` computes, and the retired `ask`
values of TED-25, by exact value-match.
A permission value lives in exactly one place: either in the section 3
baseline or in exactly one tool's `enable` set, never both. That partition
is what makes exact value-match safe: a value in section 3 is never in an
`enable` set, so `disable` cannot remove a baseline rule, and a flat string
array needs no author attribution. The set is a broad allow per surface plus exact
`ask` carve-outs, so a new safe command, MCP tool or skill works the day it
ships, with no fleet-wide rule update:

| Surface | `permissions.allow` | `permissions.ask` |
|---------|---------------------|-------------------|
| CLI | `Bash(<cli>:*)` | `Bash(<cli> <verb>:*)` for each unsafe verb |
| MCP | the server's tool wildcard as Claude Code names it (`mcp__plugin_<plugin>_<server>__*` for a plugin-bundled server, `mcp__<name>__*` for one the tool registers natively; see [PERM-5](#perm-5-grant-each-mcp-wildcard-from-the-baseline-or-one-tools-enable)) | `mcp__<prefix>__<tool>` for each unsafe tool |
| Skills | `Skill(<plugin>:*)` | `Skill(<plugin>:<cmd>)` for each unsafe command |

An operation is unsafe, and gets an `ask` rule, when it fails PERM-15
or [plugins.md](plugins.md) principle 4: it installs or uninstalls
software, changes permissions other than through `enable` and `disable`,
manages credentials, deletes data the user cannot recover from the repo, or
sends something outside the machine that the tool's own checks do not gate.
Starting, stopping, restarting or checking the tool's own service is not
unsafe, nor is clearing its cache.

`enable` and `disable` are not unsafe, in any scope: the CLI verb, the MCP
tool that runs either, and the skill all run under the broad allow. Asking for
a change is all the consent it needs, and the other verb undoes it (after
`--opt-out`, `enable --scope project --clear-opt-out` does). A form of either
that deletes data the user cannot recover, such as `--purge` where a tool stores
saved notes, keeps its own `ask` rule, `Bash(<cli> disable *--purge*)`, which
matches the flag anywhere after the verb. An MCP tool has one rule for all its
arguments, so it does not offer that form. Both verbs remove the `ask` rules
that earlier versions wrote
([TED-25](tool-enable-disable.md#ted-25-edit-settings-files-additively-under-the-shared-lock)).

Claude Code evaluates deny, then
ask, then allow, so an exact `ask` rule prompts even though the broad
allow also matches. Carve-outs use `ask`, never `deny`: a deny cannot be
approved, so it would break the command for the user too. The verb rules
match only a verb right after the CLI name (`Bash(<cli> <verb>:*)`); a
global option placed before the verb (`<cli> --quiet uninstall`) runs under
the broad allow and is deliberately not carved out. The `ask` tier is a
safety net, not a security boundary — it catches the common form of a
mutating verb so a person sees it, nothing more. No catch-all flag rule
(`Bash(<cli> -*)`): it would also prompt on read-only `--version` and
`--help`, which is noise, not safety (see [DESIGN.md](../DESIGN.md) DES-039).
A tool
with no CLI or no MCP server adds no rule for it, and no `-dev` rule is
ever granted — the dev plugin only exists in a maintainer's checkout.
Claude Code matches `Skill(<plugin>:*)` as a plain prefix of the skill
name, colon excluded (verified in Claude Code 2.1.325), so in a
maintainer's checkout it also allows the `<plugin>-dev:` commands, and the
exact `ask` rules do not cover their `-dev` twins. That is accepted: a
maintainer loading their own dev plugin is not the user this rule protects.
`punt` is the one tool whose `enable` set carries no CLI rule:
`Bash(punt:*)` is section 3 baseline (see Build tools).

### PERM-15: Allow only what the plugin does autonomously

**Applies to:** python, go

Principle 4. **Least privilege.** Only allow operations the plugin performs
autonomously. Risky, rare, or destructive operations stay at the prompt
tier.

### PERM-16: Keep plugin patterns narrow

**Applies to:** python, go

Principle 5. **Pattern specificity.** Patterns must be narrow enough not to reach
unrelated files — use the plugin name or a domain term (`*prfaq*.tex`, not
`*.tex`).

### PERM-17: Use `Edit(path)` for every path rule

**Applies to:** python, go

Principle 6. **`Edit(path)` for every path rule.** `Write(path)` matches nothing and
warns at every session start (section 1).

### PERM-18: Make permission writes idempotent

**Applies to:** python, go

Principle 7. **Idempotent.** Running the command twice must not duplicate rules,
reorder existing user permissions, or rewrite the file when there is
nothing to add. A no-op that dirties the user's git status is not a no-op.

### PERM-19: Insert new rules in sorted position

**Applies to:** python, go

Principle 8. **Sorted insertion.** Each new rule goes in its sorted position
([TED-25](tool-enable-disable.md#ted-25-edit-settings-files-additively-under-the-shared-lock));
existing entries never move.

### PERM-20: Make every added rule removable

**Applies to:** python, go

Principle 9. **Reversible.** Every rule the plugin adds must be removable by the plugin
(`<tool> disable`, or the permissions command's `--remove`). The file is
version-controlled, so the write is atomic rather than backed up.

Precedent: prfaq shipped installer-injected global rules in v1.5.0 and carried
them to v1.6.1. The result was a plugin holding standing permission to edit
`README.md` and `.gitignore` and to reach the web in every project the user
ever opened. A user hit it in an unrelated repo — eight warnings per session,
from a plugin that repo does not use. Removed in v1.7.0.

### What to auto-allow

| Category | Auto-allow when... | Example |
|----------|-------------------|---------|
| Bash (build tools) | Deterministic, non-destructive | `Bash(bash */compile_prfaq.sh *)` |
| Bash (scaffolding) | Creates empty directories only | `Bash(mkdir -p meetings)` |
| Bash (utilities) | No side effects, no network | `Bash(uuidgen)` |
| Edit (plugin output) | Pattern contains plugin name or is plugin-owned | `Edit(*prfaq*.tex)` |
| Edit (plugin config) | Plugin's own config files | `Edit(.claude/prfaq.local.md)` |
| WebSearch | Plugin performs research as core functionality | `WebSearch` |
| WebFetch | Plugin fetches from arbitrary domains as core functionality | `WebFetch` |
| MCP tools | Plugin's own MCP server tools | `mcp__plugin_<name>_<server>__*` |

There is no separate Write row. `Edit(pattern)` is the only path-scoped
edit form and it already covers the Write tool.

### What to never auto-allow

| Category | Rationale |
|----------|-----------|
| `Bash(curl *)`, `Bash(wget *)` | Network requests to external endpoints |
| `Bash(rm *)` | File deletion — users approve every delete |
| Broad `Edit(*)` | Patterns that match files outside the plugin's domain |
| `Write(anything)` | Not a working form — use `Edit(...)` |
| Anything in `~/.claude/settings.json` | Applies in every project the user opens |
| Bash with side effects | Package installs, process management, system config. A tool's own `enable`, `disable` and service verbs are the exception ([PERM-14](#perm-14-grant-every-surface-on-enable-with-ask-carve-outs)) |

### Pattern specificity

```text
# Good — scoped to plugin output
"Edit(*prfaq*.tex)"
"Edit(.punt-labs/vox/**)"
"Edit(*prfaq*.bib)"

# Bad — matches any .tex file
"Edit(*.tex)"

# Bad — matches nothing, warns every session
"Write(*prfaq*.tex)"
```

### PERM-21: Refuse global and invalid settings files

**Applies to:** python, go

The plugin ships one script, invoked by one command
(`/<plugin>:permissions`), operating on one file:
`<project>/.claude/settings.json`. It supports `--add`, `--check`, and
`--remove`, refuses to write when the target resolves to `$HOME`, refuses to
touch a file that is not valid JSON, and exits without touching the file when
there is nothing to do.

**Note on Bash rule syntax.** Project-level settings (section 3) use
per-command patterns like `Bash(make:*)` — broad within one tool, but naming
the tool. Plugin-distributed rules are narrower still, like
`Bash(bash */compile_prfaq.sh *)`, because the user is granting them to a
plugin rather than to themselves. Neither tier may use `Bash(bash:*)`: it
names no tool at all and permits everything (section 3).

```sh
PLUGIN_RULES='[
  "Bash(bash */compile_prfaq.sh *)",
  "Edit(*prfaq*.tex)"
]'

# Resolve both sides before comparing: an unset, relative, trailing-slash, or
# symlinked path would slip past a bare string comparison and let the command
# write the user's global settings file.
PROJECT_DIR=$(cd "${CLAUDE_PROJECT_DIR:-$PWD}" 2>/dev/null && pwd -P) || {
  echo "Cannot resolve the project directory." >&2
  exit 1
}

if [ "$PROJECT_DIR" = "$(cd "$HOME" && pwd -P)" ]; then
  echo "Refusing to write the global settings file." >&2
  exit 1
fi

SETTINGS_FILE="$PROJECT_DIR/.claude/settings.json"

if command -v jq >/dev/null 2>&1; then
  # Ensure valid JSON exists
  if [ ! -f "$SETTINGS_FILE" ]; then
    mkdir -p "$(dirname "$SETTINGS_FILE")"
    printf '{}' > "$SETTINGS_FILE"
  elif ! jq -e . "$SETTINGS_FILE" >/dev/null 2>&1; then
    echo "$SETTINGS_FILE is not valid JSON; fix it and re-run." >&2
    exit 1
  fi

  # Count new rules, then insert each in sorted position (idempotent;
  # existing entries never move; no write when nothing is missing)
  ADDED=$(jq -r --argjson new "$PLUGIN_RULES" '
    (.permissions.allow // []) as $orig
    | [$new[] | select(. as $r | $orig | index($r) | not)] | length
  ' "$SETTINGS_FILE")

  if [ "$ADDED" -gt 0 ]; then
    jq --argjson new "$PLUGIN_RULES" '
      (.permissions.allow // []) as $orig
      | .permissions.allow = reduce
          ($new[] | select(. as $r | $orig | index($r) | not)) as $r
          ($orig; (map(. > $r) | index(true)) as $i
            | if $i == null then . + [$r] else .[:$i] + [$r] + .[$i:] end)
    ' "$SETTINGS_FILE" > "${SETTINGS_FILE}.tmp" && mv "${SETTINGS_FILE}.tmp" "$SETTINGS_FILE"
    echo "$ADDED permission rule(s) added to $SETTINGS_FILE"
  else
    echo "permissions already configured"
  fi
else
  echo "jq not found — add these rules manually to $SETTINGS_FILE under permissions.allow:"
  printf '%s\n' "$PLUGIN_RULES"
fi
```

### PERM-22: Remove only the rules the plugin added

**Applies to:** python, go

The uninstaller removes only the rules the plugin added, from the project file
it added them to:

```sh
jq --argjson remove "$PLUGIN_RULES" '
  .permissions.allow = [(.permissions.allow // [])[] | select(. as $r | $remove | index($r) | not)]
' "$SETTINGS_FILE" > "${SETTINGS_FILE}.tmp" && mv "${SETTINGS_FILE}.tmp" "$SETTINGS_FILE"
```

### Repo-scoped `enable` / `disable`

The same mechanics serve `<tool> enable` / `disable` for repo-scoped hook,
config, and permission entries — written to `<repo>/.claude/settings.json` by
shared-scope `enable --scope project`, and to `<repo>/.claude/settings.local.json`
by personal-scope `enable`; never to `~/.claude/settings.json`. The tool
computes a deterministic entry set;
`enable` adds the missing members in sorted position with the insertion above;
`disable` recomputes the identical set and removes those exact values with the
removal pattern above. Both also remove the tool's retired `ask` values (TED-25). **Exact value-match is the contract — no tag schema.**
Because the file is shared across tools and invocations, the read-modify-write
takes an exclusive lock. See
[tool-enable-disable.md § 2.8](tool-enable-disable.md#28-hooks-and-config).

---

## 7. Applying These Standards

### New repositories

1. Create `settings.json` with the baseline allow rules (section 3) and deny
   rules (section 4), plus any project-specific build tool allows. Plugin MCP
   wildcards and `Skill()` rules are not part of this step; each arrives when
   its tool's `enable` runs in the repo.
2. Create `settings.local.json` with local path permissions (section 5).
3. Add `.claude/settings.local.json` to `.gitignore`.
4. Verify with `punt repo audit`.

### Existing repositories

Run `punt repo audit` to check compliance. The audit checks:

- All required deny rules are present
- `mcp__github__*` is present (section 3)
- No unmatched path rules (`Write(path)`, `MultiEdit(path)`,
  `NotebookEdit(path)`, `Glob(path)`) in any tier of either settings file
- `settings.local.json` is gitignored
- No local paths appear in `settings.json`

`punt repo init` removes unmatched path rules from both `settings.json` and
`settings.local.json`, per the table in section 1.

### PERM-23: Apply a new deny rule to every project at once

**Applies to:** python, go

When adding a new deny rule, apply it to all projects simultaneously. Use a
script to merge the rule into every project's `settings.json` to maintain
consistency.

---

## 8. Engine-Level Scoping — the No-Superuser Rule

The Claude Code permission tiers above gate Claude's *tool
invocations*. They do not gate what one engine operation, running on
behalf of one client, is allowed to see or change on behalf of
another. That scoping is the engine's responsibility, not the
permission file's.

### PERM-24: Scope every engine write to the caller

**Applies to:** python, go

**Every write is caller-scoped.** An engine operation invoked over
any client surface (CLI, MCP, REST, library) composes its store keys,
its ownership fields, and its authorization checks on the caller's
identity — the `ConnectionId` in the lux reference (DES-086),
whatever the equivalent shape is in a given project. No operation on
any client surface accepts an `owner=` override letting the caller
act on someone else's state. The engine has no admin path exposed on
a client surface.

### PERM-25: Scope every content read to the caller

**Applies to:** python, go

**Every content read is caller-scoped.** Operations that return
content another client owns (`scene inspect`, `event ls`, `error ls`,
`screenshot` — the lux vocabulary; the equivalent in any other
project) compose on the caller's identity and return only what the
caller owns. Metadata that is not confidential (peer-discovery lists,
identity strings, connect times) can stay visible to all callers;
content cannot.

### PERM-26: Treat CLI identity flags as identity, never privilege

**Applies to:** python, go

**The CLI's per-invocation identity flags are not privilege
elevation.** A CLI that accepts `--as/--kind/--name/--repo/--agent`
(lux) or an equivalent identity-composition flag lets one invocation
*be* a different client for that call. It does not grant the caller
any operation the declared identity would not have; it declares a
fresh identity for the invocation. This is how tests exercise
multi-client scenarios without a superuser path.

### PERM-27: Keep admin verbs on the CLI

**Applies to:** python, go

**Admin verbs stay on the CLI.** Process supervision, install,
uninstall, and doctor never appear on MCP, REST, or
the library surface; `enable` and `disable` reach MCP only as the enablement
tool of [TED-35](tool-enable-disable.md#ted-35-write-the-same-markers-from-cli-and-mcp) (see [tool-enable-disable.md § 2.3](tool-enable-disable.md#23-the-enable--disable-convention)
and [CLI-9](cli.md#cli-9-project-product-capabilities-without-exposing-administration)). Exposing any
other admin verb on a client surface an agent-turn can reach recreates the
superuser surface this rule forbids; the TED-35 tool is the one exception, and
it writes only what `enable` and `disable` write under TED-9 and TED-10.
