# Plugins across hosts

**Introduced:** 2026-12-23

This standard governs a product's integrations with coding hosts. A host
adapter translates host actions and lifecycle events into product operations.
The product engine owns the operations. The [Claude Code standard](plugins.md)
continues to govern the marketplace package. See also
[architecture](architecture.md), [caller identity](mcp-caller-identity.md),
[activation](tool-enable-disable.md), [testing](testing.md) and [CI](ci.md).

## Distribution

### HOST-1: Inventory each independently installable artifact

Maintain one machine-readable catalog per product. For each host record the
authoring root, published root, build inputs, version authority, installer,
transport, runtime and host requirements, engine compatibility, advertised
capabilities and the tests that prove them. Include generated packages and
optional helpers. A catalog entry is a claim to check against the built
artifact. An absent or contradictory entry fails the artifact check.

### HOST-2: Preserve published roots

Claude Code uses `plugin/` in every project, including development. Preserve
its development and production namespaces and tagged marketplace source.
Use `plugins/<host>/` for other new hosts. Keep established paths such as
`devin-plugin/` where consumers resolve them. Give each
file one authoring location. Shared contracts and conformance cases belong
outside host packages. Generate or bundle shared resources at build time.
Test each published root alone. Its runtime imports, hooks and file references
must resolve there or through a declared installed dependency. The presence
of the repository or a sibling package must never be required.

### HOST-3: Migrate installed consumers before retiring a path

List consumers first: marketplace and direct URLs, local development loads,
release and restore scripts, installers, generated catalogs, hooks and docs.
Keep the old entry point usable while testing fresh installation, upgrade
from the previous release and rollback. Verify command names, settings and
activation survive. Retire the path only after dependent owners agree and
the replacement works from the published artifact. A checkout symlink alone
cannot establish that an archive or sparse checkout works.

### HOST-4: Keep installation, activation and delivery separate

Discovery reports availability. Installation registers only selected hosts.
Activation follows the product's checkout policy. Delivery follows the user's
session choices. Each step reports its own failure and preserves unrelated
registrations. A registration name or matching version alone cannot establish
ownership for upgrade or removal. Verify repeated installation, selective
uninstall, conflicting registrations and rollback after a later host fails.

## Authority and lifecycle

### HOST-5: Have one authority for account and resource ownership

Follow [caller identity](mcp-caller-identity.md) for caller facts and routing.
A session handle identifies a route. Account access additionally requires an
authenticated principal or an owner-authorized grant scoped to the principal,
operation and run. The engine checks this authority independently of caller
claims. A transport connection, terminal number, repository default, expected
address or model argument alone cannot select an account. A hook may veto
a mismatch. Reject missing authority, stale grants and conflicting owners
before reading or changing private data, even if a hook is skipped. Keep
safe diagnostics available. Stateless operations need no artificial session.

### HOST-6: Retire a run without disturbing its successor

Bind tools, commands, hooks, notifications and cleanup to the same owner.
Define behavior for fork, resume, project change, interruption, disconnect,
disable, reload and expiry. Revalidate after asynchronous work and before
every effect. Cancel pending authorizations and delivery on revocation. A
late callback, response or end hook cannot affect a replacement. Preserve
resources whose lifetime is independently owned by the user or an applet.
Keep agents within a session separate. Where a terminal controls an agent
mailbox, bind the controlling profile atomically and reject competing claims.

### HOST-7: Keep product decisions in the engine

Use the same engine operations and refusal semantics through every adapter.
The host owns command syntax, rendering, permission requests and local
interaction. Share versioned schemas, examples and test vectors. An adapter
must not recreate account selection, business rules or another application's
window management. A fixed user command executes directly where supported;
label a model-mediated skill as such. Recording a command must never run it
a second time.

### HOST-8: Reconcile state changed outside the adapter

Identify the authority for every displayed value. Update after external
changes as well as local calls. A user ending a scene or another client
reading shared mail must invalidate the affected view. Keep visibility,
requested removal and confirmed removal distinct. Ignore late updates for
an older showing. If freshness cannot be established, mark the view stale
and offer an explicit refresh. Rendering cannot consume input, request
permission, activate a checkout or start a model turn. A collapsible panel
shows a one-line summary when collapsed and details when expanded. Verify
supported keyboard and pointer actions, narrow layouts and Unicode text.

## Delivery and proof

### HOST-9: Distinguish manual receive, next-prompt notice and idle wake

Declare each supported mode separately. A notice identifies readiness using
the minimum data needed for routing. Only the authorized read returns private
contents. Treat event data as untrusted. A notification grants no authority
to act or reply. A passive indicator, prompt hook, scheduled model check or
synthetic test injection cannot establish native idle wake.

### HOST-10: Make automatic turns explicit and bounded

Default wake to off. Explain model cost. Require an explicit user action on
a trusted host control. A direct toggle suffices where host policy permits.
Neither model calls, untrusted input nor replayed requests may enable wake.
Report the actual state and allow immediate revocation.
Bind consent to a run and an engine-confirmed boundary. Older input alone
cannot trigger a turn; fresh input behind a backlog must still be signaled.
Coalesce bursts, bound retries and reads, defer while busy, and recheck the
owner, permissions and pending work immediately before submission. Never retry
an uncertain submission blindly. Keep manual receive available on failure.

### HOST-11: Compare outcomes with installed evidence

For each host and environment publish a capability matrix with separate
columns for target, implementation, evidence and limitations. Distinguish
unsupported, disabled, unverified, failed and verified. Record the tested
commit or artifact digest, host and engine versions, environment and result.
Separate unit, simulated, installed, signed-in and published-release evidence.
Only a successful test in the claimed environment can establish that claim.
Desktop, local CLI and cloud are separate environments.

### HOST-12: Exercise isolation and interoperability

Run common cases against each installed adapter. Include two owners, two
sessions of one account, a mismatched account, a forged caller with the
stamping hook absent, a reused local name, stale cleanup, a disabled checkout
and an unavailable engine. Where supported, test leader and subagent access,
simultaneous initial pairing, takeover by a second profile and replay after
revocation or run replacement. Verify unsupported actions fail safely.
Assert both the intended effect and absence of peer effects. For messaging
test every advertised ordered direction: four mutually interoperable hosts
require twelve directions. For a shared display, verify coexistence, scoped
updates and teardown. Record unsupported directions explicitly.

### HOST-13: Apply the repository quality gates to every shipped adapter

Cover production code, helpers, generators and tests. Require reproducible
dependency resolution, formatting, lint, strict static checks, behavior tests,
coverage with a non-regression gate and isolated package tests. Run them from
the repository's ordinary check target and in required CI using offline
fixtures and packed artifacts. Fail on a missing
gate, empty suite, stale generated output or untested shipped entry point.
Track exceptions with an owner, justification, compensating test and expiry.
Real-host and signed-in checks follow the trusted triggers in
[Testing](testing.md). Missing required evidence blocks the corresponding
support claim and promotion at that trigger.

### HOST-14: Report cumulative support tiers

Set a target and a separately verified tier per host, version, environment
and delivery mode. Leave the verified tier unset until every requirement
through that tier passes. Ownership, permissions and credential protection
apply at every tier. An adapter with unsafe account selection cannot earn
a lower tier by dropping a feature from its claim.

| Tier | User outcome | Required proof |
| --- | --- | --- |
| 1 — Guided | The user completes a core workflow with the CLI and guidance or skills. | Run the documented workflow from a clean installation. |
| 2 — Integrated | Host tools preserve identity and session lifetime. The user learns about changes in a declared delivery mode. | Prove lifecycle, isolation, delivery and fallback in the host. |
| 3 — Native | The host supports the full product workflow and native interaction. | Exercise the complete capability matrix, including independent user controls and supported event handling. |

Declare the product's core and complete workflows before evaluating hosts.
For example, a shared display needs owner-specific scene changes where a
mail product needs owner-specific mail delivery. A manual or next-prompt
test cannot satisfy a requirement for idle wake. A generic CLI consumer
can qualify for tier 1 without entering native plugin discovery.

### HOST-15: Diagnose each host independently

Report installed source and version, checkout activation, transport health,
observed account or resource owner, and delivery availability separately.
State which facts were checked and which remain unknown. When configured
state and installed files disagree, report drift. Provide machine-readable
results and one corrective action per failure. Distinguish missing host
support from denial, disconnection and engine version mismatch. A diagnostic
must not read private payloads, consume a notice or start a model turn.
