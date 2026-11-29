---
paths:
  - ".github/workflows/*.yaml"
  - ".github/workflows/*.yml"
  - ".github/actions/**/action.yaml"
  - ".github/actions/**/action.yml"
---

# GitHub Actions CI rules

**Introduced:** 2026-11-29

## YAML-CI-1: Declare tier-specific runner matrices

**Implements:** CI-1, CI-2, CI-3 · **Gate:** workflow and matrix review (CI evaluator)

Use `strategy.matrix` for the applicable runner, install channel and
toolchain entries. Include each promised combination in the broad matrix;
use native runners for the PR's OS-specific paths. Review the expanded legs
against the product's support and installer branches.

## YAML-CI-2: Bound jobs and cancel only superseded PR runs

**Implements:** CI-2 · **Gate:** workflow review and observed PR run times (CI evaluator)

Set `timeout-minutes` for each job and use dependency-cache keys tied to
the runner, toolchain and lockfile inputs. Keep independent checks out of
each other's `needs`. Key PR concurrency by workflow and PR number and
enable `cancel-in-progress` only on PR events. Do not attach live provider
credentials to PR test jobs.

## YAML-CI-3: Schedule the broad main run and report failure

**Implements:** CI-3 · **Gate:** Nightly workflow run and failure notification

Schedule against the default branch. Compare its commit to the last
successful Nightly before fan-out. Run broad matrix legs and publish the
documented coverage results when applicable. Route a failed required
Nightly result to the named owner through Biff, including the failing run
link.

## YAML-CI-4: Pass the candidate artifact to the release checks and publisher

**Implements:** CI-4 · **Gate:** candidate jobs, publication dependency and published smoke

Upload the output of each build as a workflow artifact; download the same
output in candidate jobs and in publication. Bind publishing to successful
candidate jobs in `needs`. If using a staging registry, include the staging
install check in those dependencies. Run published smoke after publication.

## YAML-CI-5: Review additions to the blocking path

**Implements:** CI-5, CI-13 · **Gate:** review (CI evaluator)

Review a new PR job or an added required dependency against the tier budget.
For a promoted Nightly check, use the linked failure to verify the regression
and the smaller reproduction if one is used. Require evidence in the PR
description that the added gate rejected an invalid input.

## YAML-CI-6: Run the same checks local and hosted

**Implements:** CI-6, CI-9 · **Gate:** workflow review (CI evaluator)

Invoke the documented local targets or equivalent underlying checks.
Use the shipped installer in its applicable matrix legs and drive the
installed entry point. Pass the exact PR merge base to applicable ratchets;
repeat on the merged commit with the previous main commit as the baseline.

## YAML-CI-7: Wire required contexts so no leg can silently pass

**Implements:** CI-7, CI-8 · **Gate:** branch ruleset and failing gate proof

Require the actual matrix contexts, or require a stable aggregate job with
unconditional result evaluation of all necessary `needs`. Require each
result to equal `success`; do not use `continue-on-error` for required
evidence. GitHub can treat a skipped job as a passing required check.
For a directly required context, do not use a job-level `if:` or an event
path or branch filter that can skip it on a PR to main. If a required leg
can skip, put it behind the aggregate and treat `skipped` as failure.
Require an aggregate to run on every PR to main, even if its dependencies
fail or skip. Across separate workflows, require the contexts directly
unless the aggregate verifies their results on the same SHA.
Require the PR Gitleaks job or include it in the
aggregate. Run the version and committed config in
[Git §10](../../standards/git.md#10-secret-scanning-pre-commit) against the
PR change; a scan error must not pass.

## YAML-CI-8: Keep failure evidence through reruns and repair red main

**Implements:** CI-10, CI-11 · **Gate:** review (CI evaluator)

Classify a failed Actions run before rerunning and keep its original link.
For red main, link the revert or fix and do not clear merge to main for an
unrelated change first.

## YAML-CI-9: Pin Actions and separate trust

**Implements:** CI-12 · **Gate:** workflow review (CI evaluator)

Use full commit SHAs for external actions. Declare read-only top-level
`permissions` and grant write access only to the job that needs it. Pass
untrusted values through environment variables, quoting them as data in
shell commands. Privileged `pull_request_target` and secret-bearing
`workflow_run` jobs must not check out or execute untrusted PR code.

## YAML-CI-10: Review release provenance configuration

**Implements:** CI-14 · **Gate:** review (CI evaluator)

Record the [SLSA](https://slsa.dev/spec/v1.0/levels) target in the repo's
release documentation. Check its hosted build and attestation configuration
against that target.
