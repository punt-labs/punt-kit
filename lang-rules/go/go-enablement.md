---
paths:
  - "**/*.go"
---

# Go Enablement, Hooks, Integration and Permissions

**Introduced:** 2026-11-27

Implements the [tool enable/disable](../../standards/tool-enable-disable.md),
[hook](../../standards/hooks.md), [integration](../../standards/integration.md)
and [permissions](../../standards/permissions.md) policies for tools written
in Go. The named evaluator reviews the consuming tool's code and tests for
these cases; this file does not imply that punt-kit executes Go tests.

## GO-TED-1: Write host files under the shared import contract

**Implements:** TED-1, TED-13, TED-14, TED-15 · **Gate:** `review` (enablement evaluator)

Read host files with `os.ReadFile` and never translate line endings. Hold
`syscall.Flock(fd, syscall.LOCK_EX)` on the sibling
`.<host>.punt-import.lock` for the whole read-modify-write, named from the
host path as written. Resolve the target with `filepath.EvalSymlinks` when it
exists. When the host is a link whose target is missing, follow the chain:
read each link with `os.Readlink`, join a relative result to that link's
directory, and repeat until the path is not a link, refusing a chain longer
than 40 links as a loop. Refuse the chain before any file changes if any link
text has a `..` component: past a missing directory, `filepath.Join` cleans
`missing/../AGENTS.md` lexically to a path the link never reaches, so the
write would replace an existing file or leave the host dangling. Refuse it too
when the final path exists: a linked directory on the way can climb with `..`
onto an existing file that the host cannot be read through. Otherwise
resolve the final path's deepest existing ancestor with `filepath.EvalSymlinks` (a linked
directory on the way is followed, a loop refused) and join the missing
components, which the write creates; check that path, so a dangling
link outside, directly, through an inside link or under a linked directory, is
refused rather than replaced by a regular file. When the host itself is
missing, resolve its parent directory and join the name.
If `filepath.Rel` from the host's resolved directory to the target fails, is
`..`, or starts with `..` followed by `filepath.Separator`, refuse before any
file changes with an error naming the target with `%q`, so control characters
are escaped. A name such as `..notes` is inside the directory. Write
`os.CreateTemp` in the
resolved target's directory, so the rename never crosses a filesystem,
`Chmod` it to the original mode (`0644` for a new file) and `os.Rename` it over
the resolved target. Test LF, CRLF and lone-CR
hosts, a dangling fence, a host linked into its own directory (written
through, link kept), a host linked outside it (refused, target unchanged), a
dangling link outside it (refused, no file created), an inside link to a
dangling link outside (refused, no file created), a dangling link that climbs
with `..` past a missing directory, onto an existing file or not (refused, no
file changed or created), a link loop
(refused), the
lock's name for a linked host, and two parallel writers.

## GO-TED-2: Implement scoped enable and disable

**Implements:** TED-5, TED-6, TED-7, TED-8, TED-9, TED-10, TED-11, TED-12, TED-17, TED-22, TED-23, TED-38, TED-39, TED-40 · **Gate:** `review` (enablement evaluator)

Take the scope as a flag validated to `project` or `local`. Before a personal
write or removal, resolve the target as GO-TED-1 does (an absent target
through its parent directory) and run
`git check-ignore -q` and `git ls-files --error-unmatch` on it; refuse when the
target is not ignored or is tracked. Use `bytes.Equal` against the current
file and skip the write when nothing changes. Check the opt-out before any
write. Test repeated `enable` and `disable` with `git status --porcelain`
empty afterwards.

Run the plugin step last, after the repo steps succeed and never after a
refusal: `enable` runs `claude plugin enable <plugin>@punt-labs --scope <scope>`
and `disable` runs `claude plugin disable` the same way (TED-38, TED-39). Find
`claude` with `exec.LookPath` and run it with `exec.CommandContext` and a
timeout. `doctor` reads `enabled` from `claude plugin list --json` with
`encoding/json` (TED-40). Test with a stub `claude` on `PATH` that records its arguments: `enable`
and `disable` in each scope run the matching command with that `--scope`; a
missing `claude` or plugin prints the fix and succeeds; a failing command exits
non-zero; a refused `enable` runs no `claude` command; no verb passes
`--scope user`.

## GO-TED-3: Merge settings entries in sorted position

**Implements:** TED-25, TED-26, TED-27, PERM-12, PERM-13, PERM-14, PERM-15, PERM-16, PERM-17, PERM-18, PERM-19, PERM-20, PERM-21, PERM-22 · **Gate:** `review` (permissions evaluator)

Decode the settings file into `map[string]any`, refuse a file that is not a
JSON object, and refuse a target whose resolved project directory is the home
directory. Insert each missing entry before the first existing entry that
sorts after it, or append; never sort or move existing entries. Remove by
exact value, and write under the sibling lock with the atomic replace of
GO-TED-1 only when an entry changed. Refuse to replace a CI workflow whose
bytes are not the tool's current render unless the operator passes the explicit
override.

## GO-TED-4: Decide effective state in one function

**Implements:** TED-21, TED-24, TED-37, INT-3 · **Gate:** `review` (enablement evaluator)

Expose one function that stats the shared marker, personal marker, opt-out and
personal `disabled` at the git root and returns the effective state and the
deciding file. MCP tools, hooks, daemons, `status` and peer presence checks
call it. Test every row of the TED-24 table.

## GO-TED-5: Keep the rest of the enablement contract

**Implements:** TED-2, TED-3, TED-4, TED-16, TED-18, TED-19, TED-20, TED-28, TED-29, TED-30, TED-31, TED-32, TED-33, TED-34, TED-35, TED-36 · **Gate:** `review` (enablement evaluator)

Ship the user guide with `embed.FS`. Keep `enable` and `init` as separate
commands, and give the MCP enablement tool an `action` enum of `enable` and
`disable` and a `scope` enum of `project` and `local`, default `local`. Keep
personal preferences in `*.local.*` files.

## GO-TED-6: Tell the model about the MCP server

**Implements:** TED-41, TED-42 · **Gate:** `review` (enablement evaluator)

Pass the instructions to the server constructor (`server.WithInstructions` in
mark3labs/mcp-go). Keep the enabled text and one off text per deciding state
as constants in one file, and pick one at startup from the same effective-state
function the tools use (GO-TED-4). Write the three TED-41 tests in Go:

- For every TED-24 state, start the server in that state, read
  `instructions` from a real client initialize call, and check it equals
  that state's constant. An off text names what turned the tool off, and the
  opt-out text never names `enable`.
- Call the enablement tool to `enable`, then `disable`, in one session, and
  check each result says the state changed.
- List the server's registered tools and check each is named in the
  instructions or the embedded guide, and each tool those name is
  registered.

The embedded guide opens with the MCP tools and their command-line
fallbacks; the check for that order is review.

## GO-HOOK-1: Keep hook handlers pure and fast

**Implements:** HOOK-1, HOOK-2, HOOK-6, HOOK-7, HOOK-9, HOOK-25 · **Gate:** `review` (hook evaluator)

Handlers take the decoded payload struct and return the output struct. An
observation handler recovers from a panic and returns an empty result; a
mutation handler (a PreToolUse denial, a Stop block) lets the failure reach
the gate so it fails closed (HOOK-16). Start side effects with
`exec.Cmd.Start` and do not `Wait`. Expose handlers as a hidden `hook`
subcommand, and keep network clients and stores out of the hook path's
initialization.

## GO-HOOK-2: Read stdin with a deadline

**Implements:** HOOK-8 · **Gate:** `review` (hook evaluator)

Read hook stdin in a goroutine and stop waiting after a short timeout,
taking the bytes available; never block the handler on
`io.ReadAll(os.Stdin)`. The stdin descriptor Claude Code passes may not
support `SetReadDeadline`, so the timeout is the goroutine's, and the process
exits without waiting for the abandoned read. The shell gate hands stdin to
the handler directly; a `cat |` stage in front of it would wait for EOF and
hang the hook itself. Test with a pipe whose writer stays open.

## GO-HOOK-3: Gate, wire, register and test hooks

**Implements:** HOOK-3, HOOK-4, HOOK-5, HOOK-10, HOOK-11, HOOK-12, HOOK-13, HOOK-14, HOOK-15, HOOK-16, HOOK-17, HOOK-18, HOOK-19, HOOK-20, HOOK-21, HOOK-22, HOOK-23, HOOK-24 · **Gate:** `review` (hook evaluator)

Every handler has a shell gate that calls it and a registration: a
`hooks.json` entry for a plugin hook, or a shared-scope `enable` entry for a
repo-scoped hook (HOOK-17). Deny
with `permissionDecisionReason`, and check `stop_hook_active` before a Stop
hook blocks. Table-test each handler, and test the gate end to end with JSON
on stdin.

## GO-INT-1: Integrate with peers without importing them

**Implements:** INT-1, INT-2, INT-4, INT-5, INT-6, INT-7, INT-8, INT-10, INT-11, INT-12, INT-13, INT-14 · **Gate:** `review` (integration evaluator)

Declare hard dependencies in `go.mod`. Discover a peer binary with
`exec.LookPath` behind `sync.Once`, at first use. Never import a peer's module
to detect it, and open peer state files read-only.

## GO-PERM-1: Write repo settings to the baseline

**Implements:** PERM-1, PERM-2, PERM-3, PERM-4, PERM-5, PERM-6, PERM-7, PERM-8, PERM-9, PERM-10, PERM-11, PERM-23 · **Gate:** `review` (permissions evaluator)

A Go tool that writes `.claude/settings.json` or `settings.local.json` writes
exactly the rules its clauses require: the baseline allow and deny rules when
it scaffolds a repo, and its own `enable` set (CLI allow and `ask` carve-outs,
MCP wildcard, plugin-scoped `Skill()` values) when it enables. Every path rule
it writes is `Read(path)` or `Edit(path)`, and it never removes a baseline or
deny rule.

## GO-PERM-2: Scope engine operations to the caller

**Implements:** PERM-24, PERM-25, PERM-26, PERM-27 · **Gate:** `review` (security evaluator)

Engine operations take the caller identity as a required parameter and derive
store keys and ownership from it; no operation accepts an owner override.
Register installation and process supervision only as CLI commands; `enable`
and `disable` reach MCP only as the TED-35 enablement tool.
