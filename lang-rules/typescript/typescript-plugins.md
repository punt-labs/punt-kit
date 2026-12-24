---
paths:
  - "**/*.{ts,tsx,mts,cts,js,jsx,mjs,cjs}"
  - "**/package.json"
  - "**/tsconfig*.json"
---

# TypeScript host adapters

**Introduced:** 2026-12-23

## TS-HOST-1: Check the complete package

**Implements:** HOST-1, HOST-2, HOST-13 · **Gate:** `make check-plugins` and `npm run test:installed`

Give each package a manifest, lockfile and checked-in compiler configuration.
Declare supported Node and host versions and test the minimum. Install with
`npm ci --ignore-scripts` in a clean directory. Inspect the packed file list
and resolve every export and host manifest entry, including `pi.extensions`,
from the isolated package. Compare generated commands, skills, versions and
schemas with their authoritative inputs. Independently enumerate tracked
source, packed files, host entry points and standalone helpers outside npm.
Map every first-party file to compiler and lint inputs. Fail on omissions.
At the installed-host trigger, load each entry with its real peer dependencies.

## TS-HOST-2: Make strict checking reproducible

**Implements:** HOST-13 · **Gate:** `npm run typecheck`

Use the locked TypeScript compiler with `--noEmit`, `strict`,
`noUncheckedIndexedAccess`, `noUnusedLocals` and `noUnusedParameters`.
Include tests, declarations, scripts and tooling. Cover JavaScript with
`allowJs` and `checkJs` or convert it. Verify the compiler input list against
the package inventory. Do not hide code by narrowing `include`. Review
declaration exclusions. Compile a separate compatibility test against the
actual SDK declarations without local ambient substitutes or `skipLibCheck`.
Narrow `unknown` values at runtime before using them.

## TS-HOST-3: Check formatting and unsafe code separately

**Implements:** HOST-13 · **Gate:** `npm run format:check` and `npm run lint`

Pin a formatter and a type-aware linter. Run a non-writing formatting
check and fail lint on warnings. Detect floating promises, unsafe use of
`any`, ignored failures and unsupported imports. A compiler run alone does
not satisfy lint. Require narrow, explained suppressions with a test. Review
module size, duplicated parsing, dependency direction and lifecycle ownership
when the language lacks a mechanical architecture check.

## TS-HOST-4: Keep host code thin and validate ownership

**Implements:** HOST-5, HOST-6, HOST-7 · **Gate:** `npm test` and review (security evaluator)

Validate host metadata, RPC inputs and transport messages at the boundary.
Follow the engine's session contract where applicable. Never derive account authority from a display
label, environment default, caller payload or successful connection. Keep
per-run state separate from terminal preferences. Check identity and
cancellation after awaits; drop outdated completions. Dispose timers,
listeners and in-flight work on retirement. Exercise missing metadata,
misrouted requests, revoked permission and competing generations. Test a
forged `_caller` with stamping disabled. Where supported, race two terminal
profiles and verify that one agent cannot read a sibling's private state.

## TS-HOST-5: Test the view and delivery independently

**Implements:** HOST-8, HOST-9, HOST-10 · **Gate:** `npm test` and `npm run test:installed`

Use delayed responses and controlled clocks for race tests. Exercise a
change initiated outside the plugin and assert the visible state in the
running host. For panels, verify supported layouts, keyboard and pointer
actions, Unicode, resize and owner switching. Keep external text out of
generated instructions. Reject unsupported activation. For wake, reject
model calls, notifications and stale consent after revocation or replacement.
Test duplicate and lost notices, delayed input across opt-in, new input behind
a backlog, revocation during authorization and an uncertain submission. Count
turns and receipts independently. Prove zero unintended turns and reads.
Reload the installed host with the same storage. Verify enabled and disabled
preferences, offline changes, retry past the delay cap, restored permissions
and cancellation of delayed work. Never reuse a retired run's grant.
Fail an off write and verify immediate suspension, a visible warning,
automatic persistence after recovery and no stale save after a newer choice.

## TS-HOST-6: Give the repository one required entry point

**Implements:** HOST-11, HOST-12, HOST-13 · **Gate:** `make check-plugins` and required CI

Run the package format, lint, type, unit and coverage checks from
`make check-plugins`, called by `make check`. Require all scripts explicitly;
`--if-present` cannot pass a required gate. Use Node's test runner with
coverage or equivalent tooling. Report statements, branches and functions
per package. Reject drops against the reviewed baseline, missing source and
zero tests. Exclude generated output only with a generator parity test.
Run isolated artifact and real-host suites at the triggers in the product's
testing contract. Record host, versions and whether the provider was scripted.

## TS-HOST-7: Exercise upgrade and diagnostics in the target host

**Implements:** HOST-3, HOST-4, HOST-14, HOST-15 · **Gate:** `npm run test:installed` and review (release evaluator)

Install the packed adapter in a disposable host profile outside the checkout.
Compare the host's loaded package path and bytes with the candidate. Exercise
upgrade, rollback and selective removal with another host installed. Test
missing peers, disabled projects and unsupported engine versions separately.
Check the reported owner and delivery mode without reading messages. Record
the highest cumulative tier supported by these results, including any missing
real-host evidence.
