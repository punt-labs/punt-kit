---
paths:
  - "**/*.py"
---

# Python host adapters

**Introduced:** 2026-12-23

## PY-HOST-1: Verify the wheel and its independently installed adapters

**Implements:** HOST-1, HOST-2, HOST-3, HOST-4 · **Gate:** `make test` and installed-candidate CI

Compare the catalog to built wheel resources and archives, including helper
scripts, versions, runtime requirements and licenses. Install into an empty
environment outside the source tree. Use disposable host homes and a working
directory with no inherited project configuration. Exercise discovery,
selective install, upgrade, rollback and removal. Verify files and host
registrations independently. Preserve other hosts and unmanaged entries.

## PY-HOST-2: Test the service boundary without trusting the adapter

**Implements:** HOST-5, HOST-6, HOST-7 · **Gate:** `make test` and review (security evaluator)

Pass a typed caller context into the same engine operation from each entry
point. Test a direct request without a hook, a forged caller, wrong account,
wrong project and stale run. Show that each refusal leaves protected state
unchanged. Race two initial attachments and delayed teardown. Check distinct
agents in one session and separate sessions sharing an account.

## PY-HOST-3: Drive lifecycle and delivery through the installed transport

**Implements:** HOST-8, HOST-9, HOST-10, HOST-12 · **Gate:** `make test` and installed-host CI

Run isolated owner and peer clients against the same service. Change state
from another client and verify the visible result. Count notifications,
model turns and reads separately. For automatic delivery, test denial,
backlog, a delayed notice, a new event behind older input, interrupted
submission, revocation and reconnect. Restart the host against the same
isolated settings. Assert on and off both survive, retries continue past
the delay cap and cancellation prevents a late reconnect. Inject an off
write failure; assert immediate suspension, a visible warning and recovery
of the latest choice when storage returns. Run each
advertised host direction through its actual entry point at the live trigger.

## PY-HOST-4: Require evidence for each support claim

**Implements:** HOST-11, HOST-13, HOST-14, HOST-15 · **Gate:** `make check`, coverage CI and review (release evaluator)

Include Python adapters and standalone hooks in the project's formatter,
lint, type, dependency and coverage checks. Reject missing modules or a
coverage regression. Compare machine-readable diagnostics with observed
installation, activation, owner and delivery state. Require a test record
for every claimed tier, host and environment. Keep simulated and signed-in
results separate.
