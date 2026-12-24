---
paths:
  - "plugins/README.md"
  - "plugins/**/README.md"
  - "TESTING.md"
  - "docs/**/*plugin*.md"
---

# Host plugin evidence

**Introduced:** 2026-12-23

## MD-HOST-1: Publish a product inventory and migration evidence

**Implements:** HOST-1, HOST-2, HOST-3, HOST-4 · **Gate:** review (release evaluator)

Link the product's catalog from the plugin index. Name the authoring and
published roots, external consumers, install command, compatibility window,
upgrade and rollback evidence for each host. Include a marketplace install
from the sparse checkout and a direct URL upgrade when those paths exist.
Keep fixture evidence distinct from a signed-in installation.

## MD-HOST-2: Describe each operation and its owner

**Implements:** HOST-5, HOST-6, HOST-7, HOST-8, HOST-9, HOST-10 · **Gate:** review (architecture evaluator)

Document the trusted identity source and authority for private state. State
what survives a disconnect and how an external change reaches an open view.
Identify direct commands, model-mediated skills, prompts and automatic turns.
Document opt-in, revocation, cost, offline behavior and manual recovery.
Describe the scope and lifetime of saved choices, how to turn them off
during an outage and when authorization must be restored.
Check these descriptions against the installed artifact's failure paths.

## MD-HOST-3: Report comparable evidence

**Implements:** HOST-11, HOST-12, HOST-13, HOST-14, HOST-15 · **Gate:** review (test evaluator)

In the product's testing documentation, use one row per capability, host
and environment. Record the expected result, observed result, test command,
artifact identity and limitations. Link each supported direction to a test.
Verify the repository check target covers all adapters and helper scripts.
Show unsupported and unverified cells rather than inferring them from another
host, a transport handshake or a count of available commands.
Name the core and complete workflows. Record target and verified tiers
independently. Include diagnostic examples for a healthy installation, a
mismatched owner and an engine missing a capability.
