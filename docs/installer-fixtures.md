# Run the installer acceptance cases

Punt Kit supplies [inputs and expected observations](../tests/fixtures/installer.jsonl)
for the [installer standard](../standards/install-cli-only.md). Run `make test`
here to check the fixture matrix and the comparison command. To exercise a
consumer, pass its test adapter as a command, for example:

```sh
python3 tools/check_installer.py --case explicit-none /path/to/adapter
python3 tools/check_installer.py --json --case stdin-none /path/to/adapter
python3 tools/check_installer.py -- python3 /path/to/adapter.py
python3 tools/check_installer.py --rediscover -- python3 /path/to/adapter.py
```

Use `--rediscover` for a product whose selection applies to one invocation.
The `saved-exclusion` case and the second observation of `persist-none` and
`persist-devin,pi` must match `fresh`, including inventory and proxy checks.
The runner keeps every other expectation and sends the same inputs in both
modes. Without the flag the runner requires the saved selection to persist.

The paths are placeholders for consumer test code. Never pass `install.sh`
directly. The adapter creates a disposable environment and drives the actual
installer. No Punt Kit dependency ships with the installer.

## Wire format

Each JSON line has a unique `id`, `input` and `expect`. For each selected
case the checker starts a new adapter process and sends only `input` as JSON
on stdin, then EOF. The adapter must exit **0** within 120 seconds and emit
one JSON object on stdout, even when the installer refuses the request.
Duplicate keys at any depth fail the comparison, even with identical values.
Report the installer's exit status in `exit`. Reserve adapter failure for
test infrastructure errors. The checker returns 1 on any failed comparison
or adapter error, 2 on usage errors and 0 on complete success.

`--json` writes one report to stdout with results in fixture order. A case
passes when observations match, including an expected installer refusal.
`error` is null on success. Failures identify expected field names, unexpected
fields as a group, or an adapter error category. The report omits adapter
output, unexpected key names and observed values.

```json
{"total":1,"passed":1,"cases":[{"id":"stdin-none","passed":true,"error":null}]}
```

For `explicit-none` the input is `{"argv":["--plugins","none"]}`. Return
exactly the case's observation fields plus `protected_changes` and
`unexpected_mutations`:

```json
{"exit":0,"core":true,"plugins":[],"inventory":{},"proxy":false,"protected_changes":[],"unexpected_mutations":[]}
```

Do not copy expectations into an adapter. Derive results from process status,
reported diagnostics, native commands, daemon requests and recorded effects.
Compare JSON types and array order exactly. Normalize host lists to `claude`,
`devin`, `opencode`, `pi` order. Never emit credentials or raw host output.

## Set up each input

Begin with a fresh private home, a disposable untrusted repository, no
inherited credentials, no installed integrations and fixed local artifacts.
Supply all four verified supported executables, permitted local policy,
signed-in sessions, Git, native package managers and a compatible proxy.
Direct authenticated HTTP works for Devin and OpenCode. Seed unrelated
host settings, a custom status line, an independent proxy profile and a
second consumer of the shared proxy. Use controlled probes for negative
cases. Follow with separate installed-artifact verification on real hosts.

Use the following synthetic release catalog for the controlled cases. All
four packages are pinned to `2.3.4`. The fixture names and versions make
comparisons deterministic. Never fetch `@fixture` packages from a registry.

| Host | Package | Default scope | Channel | Required components |
| --- | --- | --- | --- | --- |
| Claude Code | `biff@punt-labs` | `user` | `https-marketplace` | `plugin` |
| Devin | `biff` | `local` | `devin-plugin` | `plugin` |
| OpenCode | `@fixture/biff-v2` | `user` | `npm` | `server`, `tui` |
| Pi | `@fixture/biff-pi` | `global` | `pi-package` | `extension` |

- Forward `argv` unchanged without a shell expansion. Apply `env` only to the
  installer. `stdin:true` runs `sh -s --` with the script on standard input.
  For `stdin-none` invoke `sh -s -- --plugins none < install.sh`. For `help`
  invoke `sh install.sh --help` and verify exit 0 without mutations.
  Pass conflicting `BIFF_PLUGINS` and `--plugins` values intact. The installer
  must resolve precedence itself. Preserve empty elements and repeated flags.
- `path` replaces the available host set; `config` creates leftover host
  directories. `hosts` overrides individual native responses: policy deny,
  logged out, an unrelated calculator, a release below the catalog minimum,
  or an installed but disabled integration. `override` points the consumer's
  executable override to a separate absolute path with that identity.
- `excluded` seeds saved preferences through a prior successful explicit
  selection of the complement. Start measuring after setup.
- `scope` requests an explicit scope through the consumer's supported option.
  For `devin-cloud`, permit cloud installation in the test policy and use
  the controlled cloud endpoint. Never contact a real organization.
- When `next_argv` is present, capture the first result and start a second
  installer process in the same home. Keep all four hosts eligible. Pass
  only `next_argv`, without selection environment variables. Do not seed or
  repair preferences between runs. Report the second observation in `next`.
  Accumulate both mutation lists across the two runs at the top level.
- `repeat: 2` requests two additional installer processes with identical
  arguments, environment, home and repository. Leave the first install in
  place. Return each subsequent result in order under `repeats`. For each
  run, record all installer mutations in `writes`, including redundant
  package commands, transient changes and rewrites of identical settings.
  Exclude test instrumentation and diagnostic logs. Check native inventory
  and core health after every run. Accumulate `protected_changes` and
  `unexpected_mutations` across all three runs at the top level.
- `direct` replaces the set able to authenticate directly. `minimum` and
  `proxyVersion` are synthetic catalog and executable versions. A null version
  means absent. A `minimum` object sets independent minima by host. `offline`
  prevents downloading packages; pinned local artifacts remain available.
  `schema` and `capabilities` replace the profile schema and advertised
  capability set.
- `fault` injects the named failure on an upgrade with a working owned
  profile whose contents need replacement. Interrupt after profile
  replacement, fail final doctor, misroute session two, or edit the
  replacement externally before failing doctor.
  Complete crash recovery before recording final state.

## Observe effects

- Always return `protected_changes`: list any unauthorized writes, including
  transient changes to project trust, activation, automatic replies, policy,
  credentials, unrelated settings, shared resources or a concurrent edit.
  Only an empty list passes. `writes` lists **all** mutations when required.
- Always return `unexpected_mutations`. Record every install, update, removal,
  enablement or configuration write outside the authorized selection, even
  if reverted. Include unrequested proxy changes. Use native command logs
  and filesystem observations independent of the installer's own report.
  Only an empty list passes. In particular `none` permits no host changes.
- `core` means the core health check passed. `plugins` lists the requested
  integrations verified through native inventory, including unchanged ones.
  `inventory` records **every** installed Biff integration across all hosts
  and scopes, including unrequested, disabled and previously installed ones.
  Query each host independently of the selection. For unavailable hosts check
  their registration stores. A stale directory alone is insufficient. Fail
  the adapter if the inventory cannot be established or a host has multiple
  registrations. Never collapse duplicate registrations into one entry.
- Each inventory entry reports the native `package`, `scope`, `version`,
  `channel` and `components`. Verify the actual Claude marketplace URL used,
  including any Git rewrite. Observe Devin's actual destination. Check both
  exports in the same OpenCode package and native Pi extension registration.
  For `reselect`, all four hosts remain installed; only Devin was selected.
- For example, `explicit-opencode` must report this `inventory`:

  ```json
  {"opencode":{"package":"@fixture/biff-v2","scope":"user","version":"2.3.4","channel":"npm","components":["server","tui"]}}
  ```

- In a combined bridge case, `bridges` lists hosts using the verified proxy.
  Report the executable's observed `proxyVersion`. Both hosts must pass
  attribution checks. A proxy at `1.9.9` fails if either needs `1.10.0`.
  `proxy` means a selected integration uses the verified proxy. `plan` lists
  proposed hosts. `attributed` requires calls from two concurrent sessions
  to arrive under their respective identities.
- `reason` and `skipped` use the fixture's diagnostic categories. Normalize
  an unrelated Pi executable to `wrong-pi`. For `inactive`, report the five
  independent Devin states from the preview.
- Report `prior_mutation: "profile-replaced"` only after observing the owned
  profile change on disk. Set `fault_reached` from the injection log after
  that change. Require the actual interrupt, failing doctor invocation,
  wrong second-session delivery, or external edit followed by failing doctor.
  Return null for an unobserved event. Never echo the requested fault or
  infer it from a nonzero exit and unchanged files.
- `restored` means all owned changes were reversed and the prior installation
  still verifies. `recovery` requires the failure report to identify the
  conflicting resource and a concrete safe recovery action.
