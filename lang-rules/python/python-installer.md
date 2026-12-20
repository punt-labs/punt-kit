---
paths:
  - "**/*.py"
---

# Python Installer Acceptance Tests

**Introduced:** 2026-12-19

Apply the [installer standard](../../standards/install-cli-only.md) through
the consumer's public installer and native host commands.

## PY-INST-1: Exercise selection in isolated subprocesses

**Implements:** INST-1, INST-2, INST-3, INST-4, INST-5, INST-6 · **Gate:** `review` (installer evaluator)

Use `subprocess.run` with argument arrays and a timeout. Supply a disposable
home, explicit PATH, empty credentials and controlled host probes. Test both
file and stdin invocation. Capture exit status, plan and native inventory.
Compare protected files byte for byte and record writes even when undone.

## PY-INST-2: Verify native effects and rollback

**Implements:** INST-7, INST-8, INST-9 · **Gate:** `review` (installer evaluator)

Use the [fixture protocol](../../docs/installer-fixtures.md) with a consumer
adapter. Interrupt each mutation in a fresh home. Compare the ownership
journal with native listings and file snapshots. Also test released packages
on each supported platform with actual native package managers.
