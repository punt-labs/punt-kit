# Run the installer acceptance cases

Punt Kit supplies [inputs and expected observations](../tests/fixtures/installer.jsonl)
for the [installer standard](../standards/install-cli-only.md). Run `make test`
here to check the fixture matrix and the comparison command. To exercise a
consumer, pass its test adapter as a command, for example:

```sh
python3 tools/check_installer.py --case explicit-none /path/to/adapter
python3 tools/check_installer.py -- python3 /path/to/adapter.py
```

The paths are placeholders for consumer test code. Never pass `install.sh`
directly. The adapter creates a disposable environment and drives the actual
installer. No Punt Kit dependency ships with the installer.

## Wire format

Each JSON line has a unique `id`, `input` and `expect`. For each selected
case the checker starts a new adapter process and sends only `input` as JSON
on stdin, then EOF. The adapter must exit **0** within 120 seconds and emit
one JSON object on stdout, even when the installer refuses the request.
Report the installer's exit status in `exit`. Reserve adapter failure for
test infrastructure errors. The checker returns 1 on any failed comparison
or adapter error, 2 on usage errors and 0 on complete success.

For `explicit-none` the input is `{"argv":["--plugins","none"]}`. Return
exactly the case's observation fields plus `protected_changes`:

```json
{"exit":0,"core":true,"plugins":[],"proxy":false,"protected_changes":[]}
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

- Forward `argv` unchanged without a shell expansion. Apply `env` only to the
  installer. `stdin:true` runs `sh -s --` with the script on standard input.
- `path` replaces the available host set; `config` creates leftover host
  directories. `hosts` overrides individual native responses: policy deny,
  logged out, an unrelated calculator, a release below the catalog minimum,
  or an installed but disabled integration. `override` points the consumer's
  executable override to a separate absolute path with that identity.
- `excluded` seeds saved preferences through a prior successful explicit
  selection of the complement. Start measuring after setup.
- `direct` replaces the set able to authenticate directly. `minimum` and
  `proxyVersion` are synthetic catalog and executable versions. A null version
  means absent. `offline` prevents package acquisition. `schema` and
  `capabilities` replace the profile schema and advertised capability set.
- `fault` injects the named failure on an upgrade with a working owned
  profile. Interrupt after profile replacement, fail final doctor, misroute
  session two, or edit the replacement externally before failing doctor.
  Complete crash recovery before recording final state.

## Observe effects

- Always return `protected_changes`: list any unauthorized writes, including
  transient changes to project trust, activation, automatic replies, policy,
  credentials, unrelated settings, shared resources or a concurrent edit.
  Only an empty list passes. `writes` lists **all** mutations when required.
- `core` means the core health check passed. `plugins` lists the requested
  integrations verified through native inventory, including unchanged ones.
  `proxy` means a selected integration uses the verified proxy. `plan` lists
  proposed hosts. `attributed` requires calls from two concurrent sessions
  to arrive under their respective identities.
- `reason` and `skipped` use the fixture's diagnostic categories. Normalize
  an unrelated Pi executable to `wrong-pi`. For `inactive`, report the five
  independent Devin states from the preview.
- `restored` means all owned changes were reversed and the prior installation
  still verifies. `recovery` requires the failure report to identify the
  conflicting resource and a concrete safe recovery action.
