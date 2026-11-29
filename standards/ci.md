# CI Standards

**Introduced:** 2026-08-30 · **Updated:** 2026-11-29

CI owns required evidence, platform coverage, pipeline budgets and
enforcement. [Testing](testing.md) owns suite placement and proof obligations,
including coverage and isolation. [GitHub](github.md) owns repository
rulesets and Actions configuration. [Makefile](makefile.md) owns local command
contracts. [Release Process](release-process.md) owns publication.

## Clauses

### CI-1: Cover the promised platforms and install channels

Maintain a CI leg for every supported OS and install channel combination
the product promises. Support is established by what the
product advertises or ships (including installer platform branches). Apply
CI-2 to the PR subset, CI-3 to the full scheduled matrix and CI-4 to the
release matrix. Test the software and the applicable installation paths;
one does not substitute for the other. Exercise installer branches that
depend on optional tools where applicable. Repos that ship no software
have no installer or release matrix.

### CI-2: Bound the PR critical path

Developer wait time is the scarce resource before merge. Target five
minutes and keep the required PR pipeline under ten minutes wall clock,
not the sum of runner minutes ([Fowler][fowler], [DORA][dora]). Use Linux for
portable work by default; use a supported native runner when Linux is not
supported or when a promised installation or product path differs by OS.
Retain the evidence required by
[TST-1](testing.md#tst-1-assign-each-suite-to-the-earliest-suitable-trigger)
and [TST-2](testing.md#tst-2-select-tests-by-kind-independently-of-the-trigger).

Run independent legs in parallel, run fast checks first, set job timeouts,
reuse safely keyed dependency caches where practical, and cancel stale
runs superseded by a newer revision of the same PR. Do not cancel unrelated
PR, main, Nightly or release runs. Use the credential-free boundary of
[TST-4](testing.md#tst-4-isolate-credential-free-runs-from-ambient-state)
and [TST-6](testing.md#tst-6-keep-live-execution-explicit-and-trusted):
no live provider calls in this tier. Document the slowest required leg;
track budget overruns as defects rather than dropping required evidence.

### CI-3: Spend scheduled runner time on broader evidence

Schedule one trusted Nightly opportunity per day against main, within
one hour wall clock. Skip expensive jobs if main is unchanged from the
most recent successful Nightly; a failed Nightly must not suppress the next
attempt. Exercise the full supported OS and language version matrix and
applicable installers and live provider checks. Run the full applicable
coverage collection under
[TST-5](testing.md#tst-5-measure-coverage-where-the-product-code-runs),
not a universal percentage threshold. Nightly failures send a Biff alert
to a named owner. Nightly is not a PR check.

### CI-4: Gate publication on the exact release candidate

Spend the time needed for release evidence, with a documented bounded
candidate timeout and a post-release verification budget under two minutes
per run. Build each release artifact once. Gate promotion on verification
of that exact candidate for every promised OS and install channel under
[TST-7](testing.md#tst-7-prove-the-installed-candidate-before-promotion).
A staging registry is optional unless required by a language rule.
When configured, its install check must pass before production promotion;
staging does not replace candidate identity checks. After publishing, enforce
[TST-8](testing.md#tst-8-verify-the-published-distribution) separately:
post-release smoke failure fails verification but cannot undo publication.

### CI-5: Promote a Nightly check only after a missed regression

Move an additional check from Nightly to PR CI only when it caught a
regression after merge that needed to be blocked before merge. Record
the failure and why the promoted check or a smaller reproduction would
have prevented it. The new gate must fit CI-2 and preserve CI-7.
This rule does not defer missing required evidence or checks on newly
promised platform behavior.

### CI-6: Run the applicable local quality gates in CI

Use the same checks as the [local quality gate](makefile.md), in one job
or split into equivalent parallel jobs. Run applicable lint, static
checks and existing quality ratchets; compare ratchets to the PR merge
base and repeat on main as a post-merge tripwire. Run
[Testing's required suites](testing.md#tst-2-select-tests-by-kind-independently-of-the-trigger)
in their assigned tiers.

### CI-7: Make required PR evidence fail closed

Require every evidence-producing PR leg by its actual status name, or a
single required aggregate that runs after all its required legs and succeeds
only when all of them succeed. A directly required leg must be configured
to run on every PR covered by the gate. A missing, failed, cancelled, skipped or
timed-out required leg cannot produce a passing gate. Change the required
status configuration with changes to the gate. This does not turn advisory
reviewers, notifications, Nightly or release runs into PR gates.

### CI-8: Scan every PR for secrets

Require a secret scan over the PR content in every repo. Match the pinned
scanner and committed exceptions used by the
[pre-commit gate](git.md#10-secret-scanning-pre-commit); fail on any
finding that does not have a pinned exception. Neither a local hook nor
server-side push protection replaces the CI gate.

### CI-9: Run the shipped installer itself

Where software ships an installer, execute it in the applicable CI legs
instead of copying its steps into a workflow. Verify the result through the
installed path using the applicable [Testing proof obligations](testing.md).

### CI-10: Diagnose failing gates before rerunning them

Classify a failure before retrying and preserve the failed evidence. Fix
or quarantine a flaky test the day it is identified; use the quarantine
lifecycle in [TST-9](testing.md#tst-9-make-quarantines-temporary-and-visible).

### CI-11: Recover broken main before merging unrelated work

Treat a broken main as the top priority for whoever merged. Revert first
by default, and merge only the fix or revert while main is broken
([Fowler][fowler], [DORA][dora]).

### CI-12: Protect the pipeline's trust boundary

Lock external workflow dependencies to immutable versions and scope each
job to the privileges it needs. Never interpret untrusted input as commands
or let a privileged job execute untrusted PR code. Apply the hosting
implementation in [GitHub](github.md#workflow-standards)
([GitHub hardening][hardening], [OpenSSF Scorecard][scorecard]).

### CI-13: Demonstrate a new gate rejecting bad evidence

Before relying on a new gate, observe it fail on a deliberately invalid
input and record the result in the PR description.

### CI-14: Set a provenance target for shipped binaries and installers

Document the target assurance level for release provenance. Use
[SLSA][slsa] as the vocabulary; the org target range is L1–L2.

[fowler]: https://martinfowler.com/articles/continuousIntegration.html
[dora]: https://dora.dev/capabilities/continuous-integration/
[hardening]: https://docs.github.com/en/actions/security-guides/security-hardening-for-github-actions
[scorecard]: https://securityscorecards.dev/
[slsa]: https://slsa.dev/spec/v1.0/levels
