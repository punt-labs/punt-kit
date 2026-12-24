# Architecture Standards

**Updated:** 2026-12-24

What a Punt Labs tool is: one engine, thin client surfaces. Language-agnostic;
the per-language standards and distribution.md cross-reference this.

---

## User intent across Punt Labs products

These tenets apply to every user-controlled behavior, including connections,
automatic wake, notifications and subscriptions. They apply equally to every
client and to the engine that acts on a user's behalf.

1. **The user is in charge.** An explicit choice remains authoritative within
   its scope until the user changes it. Defaults apply only before a choice.
2. **Preferences are durable.** Save the choice before starting an effect.
   Preserve both enabled and disabled values across reloads, restarts,
   upgrades, crashes and temporary outages. Migrate old settings. Report
   failed writes and unreadable settings; never overwrite them with defaults.
   Off takes effect immediately, even if saving fails. Cancel pending work,
   retry saving until successful or superseded and warn that a restart may
   restore the older choice until the save succeeds.
3. **Track intent separately from observed state.** A lost connection means
   disconnected. Only the user can request disconnection. Apply the same
   distinction to an inactive subscription or a suspended feature.
4. **Recover automatically.** On startup and whenever dependencies recover,
   restore the requested state without another command. Reestablish required
   subscriptions and callbacks. Reconcile settings idempotently; never replay
   an uncertain send, payment or model turn to recover a connection.
5. **Retry indefinitely.** Use exponential backoff. Cap the delay, never the
   number of attempts. Bound each attempt. Stop retrying when the user turns
   the feature off. Cancel pending work and reject stale completions so they
   cannot undo a newer choice.
6. **Preserve usability and enforce real authority.** Name the concrete threat
   and use a proportionate safeguard. Recheck identity, permissions and
   isolation when resuming. Lost authorization suspends the effect without
   revoking the preference. Never transfer consent to a different principal
   or repeatedly prompt during background recovery.
7. **Controls are symmetric.** Connect means stay connected; disconnect means
   stay disconnected. On means on; off means off. Accept explicit, repeatable
   settings even during outages. A toggle must follow the saved choice.
   Disconnecting pauses dependent features without erasing their settings.
8. **Make failures visible and recoverable.** Explain what failed, the saved
   choice, what is retrying, and whether the user must intervene. Give a
   specific remedy when needed. Show recovery, avoid repeated alerts and
   never expose credentials or private content.
9. **Keep products consistent.** Apply established behavior across products.
   Document a genuine technical difference, its user impact and the closest
   supported behavior. A different implementation language is insufficient.

Test both directions through the real controls. Exercise restart, upgrade,
storage failure, permission loss and restoration, a prolonged outage beyond
the backoff cap, and turning off during a retry or failed save. Verify that the last choice
wins, recovery requires no repeat command and a second user stays isolated.

## The Projection Model (canonical)

This is the canonical description of the engine-and-clients model. python.md,
cli.md, plugins.md, and distribution.md cross-reference this section; they do not
restate it.

### Principle: one engine, many thin clients

Every project is an **engine** fronted by thin clients. The engine is the core —
it holds the logic, the state, and the authority. Every surface a caller uses —
library import, CLI, MCP server, REST API — is a thin client of that one engine.
The library is a client too; it is not the core.

Four invariants hold for every product. No product may vary them.

**1. One engine, implemented once, never duplicated per client or per surface.**
The engine may be a single process or a small set of cooperating processes,
possibly on separate machines — but it is split only for (a) an architectural
boundary, or (b) network distribution. The split is decomposition, never
duplication:

- *Decomposition* (allowed): complementary parts of one engine. lux splits its
  engine into the **Hub**, which owns authority, state, and handler dispatch,
  and the **Display**, which owns rendering and input. Two processes, one
  engine, complementary jobs.
- *Duplication* (forbidden): the same functionality standing up once per surface
  or per session. This is the multiplication vox eliminated when eight
  per-session audio processes collapsed into one `voxd` daemon.

Clients reach the one engine through its front door — in lux, the Hub — and
never talk to its internal components. A lux client never talks to the Display.

**2. Every surface is a thin client of the engine.** Library, CLI, MCP, REST —
none reimplements or forks the engine logic.

**3. One code path.** A given capability runs the same engine-side code no
matter which surface it entered from. quarry's `search` runs the identical
engine code whether it arrived from the Python import, the `quarry search` CLI,
the MCP tool, or the REST endpoint.

**4. Client-specific state lives in the engine, keyed by client.** Working
directory, active repo, which features are on or off, session context — the
engine holds these authoritatively. A client carries only its own identity and
the context it alone can originate, such as its working directory, and pushes
that into the engine. Keep clients thin; default to holding their state in the
engine. The lux Hub holds each client's scenes, menu entries, and subscriptions,
keyed by the client, not the client process. Where a Claude Code session is
the client, the key comes from the session itself, never from an MCP
connection or process: see [mcp-caller-identity.md](mcp-caller-identity.md).

### The four surfaces

One engine, four client surfaces. Each reaches a different caller; none
reimplements the engine.

| Surface | Caller |
|---------|--------|
| Library import | code in the same process |
| CLI | human at a terminal, shell script, CI |
| MCP server | AI agent in an MCP-aware host |
| REST API | app, web frontend, webhook, remote client |

Build the surfaces that have callers — but treat the CLI as present by default,
because scripts, automation, and humans always give it one. `punt repo init`
scaffolds the surfaces from the first commit; a surface with no caller stays thin
scaffolding until one appears.

### Surfaces versus channels

A **surface** is how a caller reaches the engine. A **channel** is how a surface
is shipped. One surface can ship through several channels; do not confuse the two
axes. For the concrete channel mapping — which channel ships which surface — see
[distribution.md](distribution.md#surfaces-versus-channels).

The **plugin shell** and the **`.mcpb` desktop bundle** are distribution
channels for the MCP surface, not separate surfaces — a plugin wraps the MCP
server (see plugins.md). A **native app** is a distribution channel for a
platform-native front end (App Store, TestFlight, Homebrew), outside the four
client surfaces of the engine.

### Bounded choices (product judgment)

The invariants are fixed. Three choices are left to each product:

**Transport: REST/HTTP, a local socket, or stdio.** Choose by latency and
reachability. quarry uses REST because search tolerates network latency. lux uses
a local socket because display I/O is at millisecond scale.

**When the engine must become a daemon.** Required once clients share mutable
state, contend for a device, or run concurrently. Deferrable before that, but
only if the surfaces are already thin clients over a clean engine boundary, so
adding the daemon later is a deployment change, not a rewrite. ethos — repo
state on disk, no concurrency pressure — defers its daemon until scale demands
it. vox's `voxd` owns the audio device, so it is a daemon.

**Which surfaces to build.** Only those with callers — though the CLI
effectively always has one.

### Carve-out: the stateless leaf

A pure stateless leaf has no engine. langlearn-types exports types and protocols
only — no state, no device, no authority — so it is plain importable code, the
one non-client case. This is not an exception to invariant 1; it is the absence
of an engine to have clients of.

---

## Vocabulary and Renames Across the Four Surfaces

The projection model above says every surface is a thin client of one
engine. Two rules on the *shape* of that surface follow.

**One vocabulary across the four surfaces.** An engine operation has
one name, applied identically on the library, CLI, MCP, and REST
surfaces — adjusted only for transport syntax. A REST route uses
`/nouns/{id}`, a CLI uses `noun verb`, an MCP tool uses `noun_verb`,
a library caller uses `client.noun.verb`; the *vocabulary* — the nouns
and the verbs — is the same. A surface that ships an operation under
one name while another surface ships the same operation under a
different name has broken the one-code-path invariant at the
vocabulary layer: even if the code path is one, the caller reads four
different languages for one system. Grouping is **noun-first** — the
noun names what the engine holds, the verb names what happens to it —
because the noun is the stable axis and the verbs grow around it.

**Rename trains, never aliases.** When an engine operation is renamed,
every surface's name changes in one atomic release. No shims. No
aliases. No deprecation windows. Two names for one operation across
the four surfaces is exactly the drift that erodes the one-code-path
invariant over time — one caller moves, one does not, and the
surface carries both names forever. The coordination cost of a rename
train is paid once; the cost of aliases is paid every time a caller
has to decide which name to use, every time a reviewer has to check
both are still working, and every time a new consumer arrives and
learns the surface has two vocabularies. Consumers in other repos
are notified in advance (per
[integration.md § Cross-repo rename trains](integration.md#cross-repo-rename-trains))
and update in lockstep with the merge.

These rules extend the projection model's four invariants; they do
not replace them. The reference implementation is lux (DES-087 — client
surface parity across CLI, MCP, REST, and library).
