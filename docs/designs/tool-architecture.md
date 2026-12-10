# Punt Labs tool architecture

A Punt Labs tool is one daemon reached by thin clients. The daemon is the only
place where logic runs or state is kept. It can run on the same machine or a
remote one, and it serves many users. The code is laid out so that this is
visible from the folder names and checked by tools.

This document is the design that the standards in `standards/` implement. It
describes a tool with a daemon first, then a small tool without one.

## 1. Overview

| Term | Meaning |
|------|---------|
| Daemon | The tool's long-running program, `<tool>d` |
| Operation | One unit of the tool's logic, inside the daemon: send a message, run a search |
| Client | Any program that asks the daemon to run an operation |
| Client class | The one class through which code in a given language (Python, Go or Rust) reaches the daemon |
| Command | What a person types, such as `<tool> mail send`. It runs one operation |
| AI tool | A coding agent that uses the tool: Claude Code, Devin, opencode, pi |
| MCP | Model Context Protocol, the protocol an AI tool uses to call another program's tools |
| Hook | A program an AI tool runs at a fixed moment, such as session start or before a tool call |
| Session | One conversation in an AI tool |

```mermaid
flowchart LR
    person["Person or script"] --> cli["command line"]
    cli --> client["client class"]
    program["Program using library"] --> client
    hook["Hook"] -- "hook payloads" --> rest
    ai["AI tools: Claude Code, Devin, opencode, pi"] -- "tool calls" --> mcp
    client -- "commands" --> rest
    events -- "notices" --> client

    subgraph daemon["daemon"]
        events["events"]
        rest["REST"]
        mcp["MCP"]
        ops["operations: all logic"]
        state["state"]
        events --> ops
        rest --> ops
        mcp --> ops
        ops --> state
    end
```

Every caller reaches the daemon through one of three interfaces, and each
interface only calls an operation. No caller runs the tool's logic itself.

## 2. Logic and state

- **All logic runs in the daemon.** No client runs it in its own process, and
  none falls back to doing so when the daemon is down: it reports the daemon
  unreachable and exits non-zero.
- **All state lives in the daemon**, kept separately for each user and each
  client: sessions, settings, toggles, delivery records, rate limits, keys.
- **A client keeps only a read cache.** Every write goes to the daemon. The
  daemon's reply says which state the client may cache, and the client caches
  only that, with its age. The cache is a fast path and a way to skip a call,
  never an authority.
- **One code path.** A command runs the same operation whichever interface it
  came through. The health check, `doctor`, is an ordinary command: it calls
  the daemon's real operations.
- **The daemon decides what a client writes.** When a command must change files
  on the user's machine, such as turning the tool on or off in a repository,
  the client calls the daemon, the daemon replies with the content, and the
  client writes exactly that. The client holds no logic about what the files
  say.
- **Each user's files stay under that user's home.** What a client keeps (the
  read cache, its credentials, files in a repository) lives under the user's
  own home folder or repository. The daemon may be on another machine and serve
  many users; it keeps each user's state apart.
- **A local daemon is always an option.** A user can run the daemon on the same
  machine as the clients. A remote daemon is a choice, not a requirement.
- **Setup runs locally.** Installing, starting and stopping the daemon run
  without it. So does the per-repository setup a session-start hook performs,
  which is configuration in the same sense as install.
- **Dev daemons.** Developing a tool needs a daemon built from the working
  tree, kept apart from the installed one. Several run at once, one per git
  worktree. Tests use them too: a test starts its own daemon and stops it
  afterwards.

## 3. Security

- **Mutual TLS on every connection, local included.** The daemon and every
  client present certificates issued by the tool's own private certificate
  authority, and both sides pin that authority. There is no weaker local path.
- **The certificate names the user and the client.** That is how the daemon
  knows whose state a request may touch.
- **No bearer token crosses the network.** A client's private key never leaves
  the client, and one client can be revoked without affecting the rest.
- **Secrets live with the daemon.** API keys and other secrets a tool needs are
  held by the daemon, never by a client.
- **Multi-user by design.** The daemon never assumes one user per daemon, and
  never lets one user's request reach another's state.
- **A remote daemon is the same daemon.** CI uses a remote one, so no path
  skips the daemon.
- **Certificates come from one shared tool.** A separate Punt Labs tool creates
  each certificate authority and issues, renews and revokes client
  certificates, for programs written in any language.

## 4. Interfaces

| Interface | Carries | Rule |
|-----------|---------|------|
| REST | Every command and every hook | Every daemon serves it. A route authenticates, decodes the request, calls one operation and encodes the result. A hook that waits gets the reply; a fire-and-forget hook gets 202 |
| MCP | Tool calls from AI tools | Served by the daemon, over HTTP and over a WebSocket. Never served by a Python process started per session. Tool descriptions are fixed |
| Events | Pushed notices | A WebSocket the client opens |
| Library | The same commands | The client class. The first one is in the command line's language; the others are added once a tool gains adoption, so an adopted tool offers Python, Go and Rust. In each language it is the only library API, and it calls REST. Every language's client uses the same operation names and wire types |
| Command line | The same commands | Parses, calls the client class, formats. Holds no logic. A tool has exactly one command line. It need not be in the daemon's language; Go or Rust is preferred over Python for start-up speed. It uses the client class of its own language |

The command line follows the command-line standard: `<tool> <noun> <verb>`
form, except where a tool's command names are its product (biff keeps
`biff write`, `biff finger`, `biff wall`). It is built on one command-line
library per language: typer for Python and Cobra for Go. The Rust library is
not yet chosen.

REST, MCP and events are required of every daemon. A system may add a binary
stream for a measured high-rate path, between its own daemons or from the
client class to a daemon. An AI tool speaks only MCP, so such a stream is never
on the path from an AI tool to a daemon. Its form depends on the schema format,
which is not yet chosen (section 8).

An operation has one name on every interface: the noun and verb are the same in
the REST route, the command, the MCP tool and the library method. A parity test
runs two interfaces against one fixture and compares the results field by
field.

## 5. Calls and push

A read is sync: the daemon answers in the same request. A write is async: the
daemon records it, replies at once that it is accepted, with a job id, and
pushes a notice when it finishes. A write is sync only as a named exception,
such as a hook that must block a tool call on the answer.

The operation is sync or async, never the caller. Every interface behaves the
same way for the same operation, and no flag changes it.

### A sync call

```mermaid
sequenceDiagram
    participant C as caller
    participant L as client class
    participant R as REST route
    participant O as operation
    participant S as state
    C->>L: mail list
    L->>R: GET /mail
    R->>O: authenticate, decode, call
    O->>S: read
    S-->>O: data
    O-->>R: result
    R-->>L: 200: result, what to cache
    L-->>C: result
```

The caller is the command line, a program using the library, or an MCP tool
call. Every read looks like this, and so does a write that is a named sync
exception.

### An async call

```mermaid
sequenceDiagram
    participant C as caller
    participant L as client class
    participant R as REST route
    participant O as operation
    participant E as events
    C->>L: mail send
    L->>R: POST /mail/send, request id
    R->>O: record and start
    R-->>L: 202: accepted, job id
    L-->>C: job handle
    Note over O: the operation keeps running
    O->>E: finished
    E->>L: notice: job finished (no content)
    L->>R: GET /jobs/id
    R-->>L: 200: result
    L-->>C: result
```

Every write looks like this. Steps up to the job handle return at once. A
caller that does not need the outcome, such as the command line, stops there.

- **Accepted means recorded.** The daemon stores a write durably before it
  replies, so an accepted write survives a crash.
- **Library.** A read returns the result. A write returns a job handle. A
  caller that needs the outcome waits on the handle; waiting uses the notice,
  and polls `GET /jobs/id` only when no events connection is open.
- **Command line.** Returns as soon as a write is accepted. Exit zero means
  accepted. It does not wait for the job.
- **MCP.** A write returns accepted and the job id, exactly as it does to the
  command line.
- **Looking up a job is an ordinary read.** It is an operation like any other,
  so it has a REST route, a command and an MCP tool under one name.
- **Hooks.** Most hooks are fire-and-forget: they get 202 and no job id. Only a
  few wait, and a waiting hook is one of the named sync exceptions, within the
  hook budget. A waiting hook that guards a tool call fails closed: when the
  daemon is unreachable, the call is blocked.
- **Retries.** Every write carries a client-chosen request id. The daemon
  keeps recent request ids with their results and checks them before it
  records a write. A repeat of the same id returns the first result and does
  not run the operation again, so a retried POST after a dropped connection is
  safe. How long ids are kept is set in the daemon protocol standard.
- **Errors.** A malformed request is rejected at once with a 4xx. A failure
  found later is the job's final state, fetched like a result and announced by
  a notice.

### Push

The client always opens the connection, so push works the same for a local
daemon, a remote one, a laptop behind NAT and a CI runner.

```mermaid
sequenceDiagram
    participant U as upstream source
    participant D as daemon
    participant L as client
    participant A as AI tool
    L->>D: connect, prove identity, subscribe
    D->>L: snapshot: what is true now
    U->>D: poke: something arrived
    Note over D: reads what is new, applies gate and rate limit, numbers it
    D->>L: notice
    L->>A: notice, via the tool's adapter
    L->>D: acknowledge: delivered
    L->>D: later: REST request for the content
    D-->>L: content
```

- **Snapshot, then notices.** On subscribe the daemon sends what is true now,
  then one numbered notice per change. There is no replay log: a client that
  reconnects gets a fresh snapshot.
- **Notices carry no content.** A notice says what changed. The client fetches
  content over REST, so a lost or repeated notice is harmless.
- **The daemon owns delivery state:** what each client has been told, the rate
  limit, whether the session accepts messages. A missing acknowledgement means
  a resend.
- **Upstream pokes only wake the daemon.** A poke carries no data; the daemon
  re-reads.
- **The last hop is a per-tool adapter.** The daemon's notices name no AI tool
  and carry finished text. For Claude Code the daemon sends them as channel
  notifications on the MCP connection. Other AI tools use whatever they offer;
  where a tool offers nothing, the client polls. A tool description never
  changes to signal an arrival.

## 6. Sessions and identity

| Question | Answer |
|----------|--------|
| Which user? | The user named in the client's certificate |
| Which session opens? | The session-start hook reports the `session_id` in its payload; the daemon opens or revives that session |
| Which session is this MCP connection? | The program holding the connection names it when it connects, from the `CLAUDE_CODE_SESSION_ID` variable Claude Code sets |
| Which session and agent made this tool call? | The before-tool-call hook stamps `_caller` (session, agent) into the call. The daemon strips it, and re-labels the connection if the session changed |
| How is a resumed session told from the run it replaces? | Claude Code puts `CLAUDE_PID` in the environment of every hook and MCP server process. The client sends that value as the run label. It is a label the AI tool declared, compared only for equality. The session-start hook records the run; a different label for a known session is a new run, and the daemon then refuses the old run's connections |
| What never identifies a session? | The process tree, a transport connection id, git, or the OS user |

`CLAUDE_CODE_SESSION_ID` is fixed when a process starts, so the value an MCP
connection was labelled with goes stale when a conversation is cleared. The
connection belongs to the AI tool's process, not to one conversation, so
notices still arrive; only the daemon's session label is stale. The daemon
keeps delivery state per connection and treats the session as a label on it.
The session-start hook re-labels the connection at once when exactly one of
the user's connections matches the hook's working folder; otherwise the next
stamped tool call does. This re-labelling is not yet verified against Claude
Code.

The table above is Claude Code. The other AI tools declare the same facts by
their own means:

| AI tool | How the session is declared |
|---------|-----------------------------|
| opencode | One opencode server hosts many sessions and shares one MCP connection across them, so the connection never identifies a session. A plugin running inside opencode writes the session onto every tool call and reports session start and end |
| pi | Its extension runs inside pi and supplies the session id itself, on every request it makes |
| Devin | It cannot write onto tool arguments. One fixed caller is named when its connection is set up |

The opencode and pi rows come from each tool's documentation and have not been
run.

## 7. mcp-proxy: the bridge for Claude Code

Claude Code delivers channel notifications only from an MCP server it started
itself as a subprocess over stdio. So one small process per Claude Code session
is unavoidable, and Python is too slow to start for that. `mcp-proxy` is a
static Go binary that does the job for every tool: each tool points it at its
own daemon.

- It forwards MCP messages unread in both directions, between Claude Code's
  stdio and the daemon's MCP WebSocket.
- It sends hook payloads to the daemon's REST interface.
- It holds no logic and no state.
- Before a hook relays anything it makes two local checks, each a line of code:
  the kill switch, and whether the tool is on in this repository, read from the
  client's cache. Turning a tool on or off goes to the daemon, which updates
  that cache.
- One hook also does local work: the session-start hook runs the tool's setup
  for the repository, then reports the session to the daemon.
- It authenticates with a client certificate.
- It names the session from `CLAUDE_CODE_SESSION_ID` and the run from
  `CLAUDE_PID`. It does not walk the process tree.

An AI tool that needs no channel can connect to the daemon's MCP interface over
HTTP with no such process, provided it can present a client certificate. The
MCP configuration of opencode and of pi documents request headers, not client
certificates. Where a tool cannot present one, it starts `mcp-proxy` as a
stdio MCP server, and `mcp-proxy` presents the certificate. Which case applies
to each tool has not been tested.

## 8. Python code structure

Most Punt Labs tools are Python, and some may move to Rust. Python laid out by
Rust's rules (crates, declared dependencies, one public face, no cycles) can be
ported one distribution at a time, each becoming one crate.

Three levels, one to one. A **distribution** is what PyPI installs. It holds
exactly one **import package**, the name code imports. That holds a fixed set
of **subpackages**, which are folders. No code from one distribution sits in
another's folders, and the structure is readable from the tree alone.

```text
packages/
  punt-biff-wire/     pyproject.toml   src/punt_biff_wire/
  punt-biff-client/   pyproject.toml   src/punt_biff_client/    link/
  punt-biff-cli/      pyproject.toml   src/punt_biff_cli/       cli/  commands/
  punt-biff-daemon/   pyproject.toml   src/punt_biff_daemon/    app/  rest/  mcp/  events/  operations/  stores/  domain/
pyproject.toml        # punt-biff: no code; depends on the four above
schema/               # the one source of the wire types
```

The command line is its own unit, because it need not be Python. Written in
Python it is the `punt-<tool>-cli` distribution shown here. Written in Go or
Rust it is a module or crate of the same name with the same two parts, `cli`
and `commands`, and it uses that language's client class.

### Distributions and import packages

| Distribution | Import package | Program | Depends on |
|--------------|----------------|---------|------------|
| `punt-<tool>-wire` | `punt_<tool>_wire` | | Nothing. Holds the request, reply and notice types both sides share, generated from `schema/` |
| `punt-<tool>-client` | `punt_<tool>_client` | | wire. The Python library |
| `punt-<tool>-cli` | `punt_<tool>_cli` | `<tool>` | client, wire. Only when the command line is Python |
| `punt-<tool>-daemon` | `punt_<tool>_daemon` | `<tool>d` | wire |
| `punt-<tool>` | none: no code | Declares `<tool>d`, and `<tool>` when the command line is Python | client, daemon, the command line when it is Python, and `punt-service`, each pinned to the same version |
| `punt-<tool>-testing` | `punt_<tool>_testing` | | client. Holds test helpers other projects use |
| `punt-service` | `punt_service` | | Nothing. Install, start and stop, shared by every tool |

The import package is the distribution name with `-` written as `_`.

**One schema for the wire types.** The request, reply and notice types are
defined once, in a language-neutral schema in `schema/`. `punt-<tool>-wire` is
generated from it, and so are the Go and Rust types, so the client libraries
cannot drift apart. No wire type is written by hand. The schema format is not
yet chosen. The candidates are OpenAPI with JSON Schema, and Protocol Buffers
served with Connect, which answers plain HTTP with JSON and gRPC from one
handler.

### Subpackages

Clean architecture sorts code into four rings, outermost first: **entry**
(where a program or request starts), **adapters** (files, network, other
services), **application** (the logic's steps), **domain** (state and rules). A
ring imports only itself and rings further in. Each subpackage is one ring.
Inside each, one module or folder per feature noun, and the same noun
everywhere: `operations/mail.py`, `rest/mail.py`.

The ring rule applies inside one distribution. A call from one distribution to
another, such as the command line's `commands` calling the client class in
`link`, is governed by declared dependencies instead: the caller declares the
other distribution as a dependency and imports only from its package root.

| Import package | Subpackage | Ring | Holds |
|----------------|------------|------|-------|
| `punt_<tool>_wire` | modules only, one per feature | domain | Request, reply and notice types; errors |
| `punt_<tool>_client` | `link` | adapters | The client class and the read cache; the library API |
| `punt_<tool>_cli` | `cli` | entry | Argument parsing for the `<tool>` program |
| `punt_<tool>_cli` | `commands` | application | Parse, call the client class, format |
| `punt_<tool>_daemon` | `app` | entry | Start of the `<tool>d` program; wiring |
| `punt_<tool>_daemon` | `rest` | entry | REST routes |
| `punt_<tool>_daemon` | `mcp` | entry | MCP tools |
| `punt_<tool>_daemon` | `events` | entry | The events WebSocket and subscriptions |
| `punt_<tool>_daemon` | `operations` | application | One operation per command; the interfaces stores implement |
| `punt_<tool>_daemon` | `stores` | adapters | Storage, upstream services, providers |
| `punt_<tool>_daemon` | `domain` | domain | State and rules |

### Several daemons, and several tools in one repository

The single-daemon layout above is the simplest case. A repository may hold
several daemons, and several tools may merge into one system.

- **The unit is a component**: one daemon with its own wire and client
  distributions. A repository holds one or more components in one uv workspace
  and one `uv.lock`.
- **Naming:** `punt-<system>-<component>-{wire,client,daemon}`, program
  `<component>d`. A one-component tool drops the component part, as above. lux
  is `punt-lux-hub-*`, `punt-lux-display-*`, `punt-lux-pty-*`.
- **Each component owns its state.** No daemon reads another's store. One
  daemon calls another only through that component's client distribution, over
  mutual TLS, exactly as an outside caller would. A daemon distribution may
  depend on another component's client and wire; never on its daemon. The
  dependencies between components form no cycle.
- **One facade per system**: `punt-<system>` holds no code, declares every
  program, and pins every component to one version. Users install the system,
  not components.
- **One command line per system**: `lux`, not one per component. It uses each
  component's client class.
- **One `mcp-proxy` per session per system.** The daemon that faces AI tools
  serves the system's MCP tools and hooks; other daemons sit behind it. Which
  daemon that is, is a per-system decision recorded in its design log.

```text
packages/
  punt-lux-wire/                   # types shared by the whole system, if any
  punt-lux-hub-wire/     punt-lux-hub-client/     punt-lux-hub-daemon/
  punt-lux-display-wire/ punt-lux-display-client/ punt-lux-display-daemon/
  punt-lux-pty-wire/     punt-lux-pty-client/     punt-lux-pty-daemon/
  punt-lux-cli/                    # the one command line, lux, when it is Python
pyproject.toml                     # punt-lux: no code; declares the programs
```

## 9. Keeping it clean with oo-ratchet

oo-ratchet is the Punt Labs tool that checks a Python package against a table
of rings and a set of quality goals, and only lets the count of violations
fall.

| Level | What oo-ratchet reads |
|-------|-----------------------|
| Distribution | Its own `pyproject.toml`: ring table, goal allowances, baselines. Scanned and gated on its own |
| Import package | The scan target, found from the project name |
| Subpackage | One line of the ring table |

The daemon's whole configuration, identical in every tool apart from the name:

```toml
[tool.oo-ratchet.layers]
entry = ["punt_biff_daemon", "punt_biff_daemon.app", "punt_biff_daemon.app.*",
         "punt_biff_daemon.rest", "punt_biff_daemon.rest.*",
         "punt_biff_daemon.mcp", "punt_biff_daemon.mcp.*",
         "punt_biff_daemon.events", "punt_biff_daemon.events.*"]
adapters = ["punt_biff_daemon.stores", "punt_biff_daemon.stores.*"]
application = ["punt_biff_daemon.operations", "punt_biff_daemon.operations.*"]
domain = ["punt_biff_daemon.domain", "punt_biff_daemon.domain.*"]

[tool.oo-ratchet.goal.layers]
mode = "enforce"
allow = 0
```

The other distributions need less:

```toml
# punt-biff-cli
[tool.oo-ratchet.layers]
entry = ["punt_biff_cli", "punt_biff_cli.cli", "punt_biff_cli.cli.*"]
application = ["punt_biff_cli.commands", "punt_biff_cli.commands.*"]
```

```toml
# punt-biff-client
[tool.oo-ratchet.layers]
adapters = ["punt_biff_client", "punt_biff_client.link", "punt_biff_client.link.*"]
```

```toml
# punt-biff-wire
[tool.oo-ratchet.layers]
domain = ["punt_biff_wire", "punt_biff_wire.*"]
```

The package's own `__init__.py` goes in the outermost ring the distribution
has, because it re-exports from the others.

1. A new distribution starts every allowance at zero. One being migrated starts
   at today's count from `oo-ratchet goal show`.
2. The improve loop, `/oo-ratchet:improve`, takes the largest cause, makes one
   fix, runs the checks and lowers the allowance in the same commit. Allowances
   only go down.
3. CI runs `layers check` and `design check --base-ref` on every pull request.
   A change to a ring table is its own reviewed change.
4. In a repository with several components, each has its own ring table and
   allowances, so each is gated alone.

These four ring tables were run with oo-ratchet 0.11.1 against scratch
distributions with this layout. `oo-ratchet layers show` reported 0 violations
and 0 unassigned modules for each. It reported `domain -> entry: 1` when a
daemon `domain` module imported a `rest` module, and `application -> entry: 1`
when a command imported `cli`.

## 10. Enforcement: the model is a Cargo workspace

Each distribution behaves like a Rust crate. Where Rust's compiler enforces a
rule, this design names the check that does it in Python.

| Rust | This design | Enforced by |
|------|-------------|-------------|
| Workspace of crates, one lock file | uv workspace, `packages/*`, one `uv.lock` | uv |
| Crate name is the library name | Distribution name is the import package name | The naming rule |
| A crate uses only declared dependencies | A distribution imports only what it declares | CI installs each distribution alone and runs its tests |
| No cycles between crates | wire ← client ← command line, and wire ← daemon. A daemon may also use another component's client. Nothing depends on a daemon | The dependency lists |
| `lib.rs` is the one public face; private by default | `__init__.py` and `__all__` are the whole public API. Another distribution imports from the package root only | A lint rule |
| Thin `main.rs` | `cli` and `app` only parse and wire | oo-ratchet `thick-entry` |
| Explicit module tree | Fixed subpackages; a module in no ring fails | oo-ratchet `unlayered-module` |
| `deny(warnings)` | Every oo-ratchet goal at zero | oo-ratchet in CI |

### Where Python does not do this for you

| Python's behaviour | What the design needs |
|--------------------|-----------------------|
| Imports anything installed. In a workspace every member is installed, so a forbidden import works on a developer's machine | The CI job that installs each distribution alone |
| Has no private: any deep path can be imported | The root-only lint rule |
| Importing a package root runs its `__init__.py` and loads everything it re-exports | Lazy loading in each `__init__.py`, so the command line starts fast |
| `uv tool install` exposes only the programs the named distribution declares | `punt-<tool>` declares the programs itself, pointing at the daemon's code and, when the command line is Python, the command line's |
| Has no workspace-wide version | Exact pins between a tool's distributions; all released together |

### Mixed-language repositories

A repository may hold Python, Go and Rust units together: a Python daemon, a Go
or Rust command line, client libraries in all three. One front door, and each
language's own tool behind it.

- **`make` is the single interface.** Every repository answers the targets the
  Makefile standard requires, whatever its languages: `help`, `test`, `lint`,
  `check`, `format`, `build`, `clean`, plus `generate` where there is a schema.
  In a mixed repository each target fans out to one per language, for example
  `check: check-py check-go check-rs`. The Makefile only delegates to each
  language's tool.
- **Each language keeps its native tool and one workspace at the repository
  root.** No language's build compiles another language's code.
- **The schema is the only thing that crosses languages.** `make generate`
  produces the Python, Go and Rust wire types from `schema/`. CI runs it and
  fails when the generated files differ from what is committed.
- **One version for the whole tool.** All units release together under one
  number, whichever registry each goes to: PyPI for Python, Homebrew for Go and
  Rust programs, and each language's own registry for Go and Rust client
  libraries. `install.sh` stays the one install command.
- **CI runs one job per language**, plus the schema check. Each job runs the
  same `make` target, scoped to its units.
- **No cross-language build system.** Bazel or Pants would solve this fully but
  cost a lot to adopt.

| Language | Workspace file | Build and test | Quality gate |
|----------|----------------|----------------|--------------|
| Python | `pyproject.toml` (uv workspace), one `uv.lock` | `uv` | ruff, mypy, pyright, oo-ratchet |
| Rust | `Cargo.toml` (workspace), one `Cargo.lock` | `cargo` | The compiler's crate and visibility rules; clippy with warnings denied |
| Go | `go.work` or one `go.mod` | `go` | golangci-lint, govulncheck |

oo-ratchet checks Python only. The ring rules for Go and Rust code rest on the
compiler and on lint.

## 11. The whole picture

The overview from section 1, with every part named.

```mermaid
flowchart LR
    other["Devin, opencode"] -- "MCP over HTTP" --> mcp
    claude["Claude Code: tools, channels, hooks"] -- "MCP, stdio" --> proxy["mcp-proxy: one Go binary, no logic"]
    claude -- "hooks" --> proxy
    proxy -- "MCP, WebSocket" --> mcp
    proxy -- "hooks, REST" --> rest
    person["Person or script"] --> clicli
    program["Program using library"] --> link

    subgraph front["command line and library"]
        clicli["cli"] --> commands["commands"]
        commands --> link["link: client class, cache"]
    end

    link -- "commands, REST" --> rest
    events -- "events, WebSocket" --> link

    subgraph daemon["daemon: local or remote, mutual TLS on every connection"]
        mcp["mcp"] --> ops["operations: all logic"]
        rest["rest"] --> ops
        events["events"] --> ops
        ops --> domain["domain"]
        stores["stores"] --> ops
    end
```

Every arrow into the daemon ends at one of three entry points, and each entry
point only calls an operation. Nothing imports the daemon's code. `stores`
implement interfaces that `operations` define.

| Caller | Path to the daemon |
|--------|--------------------|
| Person, script, CI | `cli` → `commands` → client class in `link` → `rest` |
| Program using the library | client class in `link` → `rest`; notices from `events` |
| Claude Code | MCP over stdio to `mcp-proxy`, then a WebSocket to `mcp`. Tool calls and channel notifications share that connection |
| Claude Code hooks | `mcp-proxy` sends the hook payload to `rest` and prints the reply |
| Devin, opencode | MCP over HTTP straight to `mcp`, or through `mcp-proxy` where the tool cannot present a client certificate. opencode also runs a plugin that stamps the session and delivers notices |
| pi | Its extension is TypeScript running in pi's own process, and there is no TypeScript client class. It reaches `rest` and `events` directly or by running the tool's command line; which is decided per tool |

## 12. Tools without a daemon

| | Tier 1: daemon | Tier 2: no daemon |
|---|----------------|-------------------|
| Tools | Most: biff, vox, lux, quarry, beadle, and ethos once it gains its daemon | Small ones: punt-kit, z-spec, prfaq |
| Interfaces | REST, MCP, command line, library, events | MCP, command line, library. No REST |
| Where logic runs | In the daemon | In the command-line program's own process |
| Where state lives | In the daemon | Local files, reached only through `stores` |
| Security | Mutual TLS on every connection | None needed: no network connection |
| Distributions | `punt-<tool>`, `-wire`, `-client`, the command line, and one daemon distribution per daemon | `punt-<tool>`, `-wire`, `-client`, the command line |
| What applies | Every section | Sections 8, 9 and 10, without the daemon distribution |

A tier-2 tool is written so that moving to tier 1 changes nothing for its
users: the same commands, the same MCP tool names, the same library class and
methods.

- It ships the wire and client distributions from day one, so library users
  import `punt_<tool>_client` and `punt_<tool>_wire` before and after the move.
- The whole tool is written in one language, the command line's, because the
  logic runs in the command line's process. Its code is still split into the
  same parts. `cli` and `commands` are the command line. Until the tool has a
  daemon, `mcp`, `operations`, `stores` and `domain` sit in the client
  distribution beside `link`.
- `commands` and `mcp` call only the client class in `link`, never
  `operations`. Every client-class argument and result is a wire type. The
  client class calls the operations directly.
- Moving to tier 1 changes only the client class, which then calls REST, and
  moves `mcp`, `operations`, `stores` and `domain` into a daemon in the same
  language. Users see no change; a daemon in a different language would be a
  rewrite of those parts.
- The plugin's MCP entry changes from `<tool> mcp` to `mcp-proxy`. That stays
  invisible only if the plugin and `install.sh` are the only supported ways to
  register the MCP server.

The standard does not apply to python-oo-ratchet, nor to applications such as
cryptd.

## 13. Install

Installation is one `curl | sh` of an `install.sh` at a pinned commit, with a
pinned `VERSION`, and `doctor` as the last step. `--plugins` is a list of the
AI tools to install for: `claude`, `devin`, `opencode`, `pi`. By default the
installer installs for every AI tool it detects on the machine, and says which
it found. `--plugins=none` installs for none.

| AI tool | What the installer sets up for it |
|---------|-----------------------------------|
| `claude` | `mcp-proxy` (by `brew install`) and the Claude Code plugin, which registers `mcp-proxy` and the hooks |
| `devin`, `opencode` | An MCP server entry for the daemon's MCP interface, with the client certificate. For opencode, also the plugin that stamps the session and delivers notices |
| `pi` | The pi extension, which reaches the daemon's REST and events interfaces directly or through the tool's command line |

How each AI tool is detected is per tool and not yet written down.

| Step | What runs |
|------|-----------|
| Python code | `uv tool install punt-<tool>==VERSION`. `punt-<tool>` pulls in the client, daemon, wire, `punt-service` and, when it is Python, the command line, all at that version |
| Command line, when it is Go or Rust | `brew install`, at the same version |
| Daemon service | `<tool> daemon install` under launchd or systemd, using `punt-service`. It also has the enrolment tool create the tool's certificate authority and the local client's certificate |
| `mcp-proxy` | `install.sh` ensures `mcp-proxy` is present at a minimum version, with `brew install`. Only when `claude` is in the plugin list |
| Plugins | One per AI tool in the plugin list. For Claude Code, the marketplace plugin, which registers `mcp-proxy` pointed at the daemon |
| Verify | `<tool> doctor`, which exercises the daemon |

| Use case | What the user runs |
|----------|--------------------|
| Everything on one machine, for every AI tool found | `curl -fsSL .../<SHA>/install.sh \| sh` |
| Only some AI tools | The same with `--plugins=claude,opencode` |
| No AI tool plugins | The same with `--plugins=none` |
| Python library only | `uv add punt-<tool>-client` |
| A host that only runs the daemon | `uv tool install punt-<tool>-daemon==VERSION` |

### Dev daemons

The installer sets up the installed daemon. Developing a tool uses dev daemons,
built from the working tree.

- One dev daemon per git worktree, beside the installed daemon. Each has its
  own port, service name, state folder and certificate.
- All dev daemons on a machine share one dev certificate authority, separate
  from the installed daemon's.
- The `-dev` plugin points `mcp-proxy` at its worktree's dev daemon, and the
  command line run from a worktree reaches that worktree's dev daemon.
- Tests start their own dev daemon and stop it afterwards. No test depends on
  the installed daemon or on one left running.

How a dev daemon is named, found and cleaned up is not yet designed.
