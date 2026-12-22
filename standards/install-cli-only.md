# CLI-Only Install and Plugin Selection

**Introduced:** 2026-07-24 · **Updated:** 2026-12-21

`install.sh` installs the core tool and optionally integrates it with local
AI tools (hosts). `--plugins none` is the core-only path, including on
machines where policy forbids plugins. See [distribution](distribution.md)
for packaging and [plugins](plugins.md) for marketplace requirements.

## Selection

### INST-1: Accept an exact selection before doing any work

Accept one `--plugins LIST` or `<TOOL>_PLUGINS=LIST` on the shell reading
the script. Use the uppercase tool name. A list contains distinct lowercase
names separated by commas, in any order, or the single word `none`. The
pilot names are `claude`, `devin`, `opencode`, `pi`. A flag takes precedence
over the list environment variable. Omission requests detection.

```sh
sh install.sh
sh install.sh --plugins pi,opencode
sh -s -- --plugins none < install.sh
BIFF_PLUGINS=claude,devin sh < install.sh
```

Document both piped forms: `curl -fsSL URL | sh -s -- --plugins none` and
`curl -fsSL URL | BIFF_PLUGINS=none sh`. Publish the default one-liner too.
Reject missing or empty values, empty elements, duplicates, repeated flags,
unknown options or names and mixed `none` with usage and exit 2 before any
writes. Help exits 0 without changes.

### INST-2: Preserve the legacy opt-out

During transition accept `--no-plugin` and exactly `<TOOL>_NO_PLUGIN=1`
as deprecated aliases for `--plugins none`. Ignore other legacy environment
values, including `true`, `yes`, `0` and empty. Explain the replacement.
Reject a legacy opt-out combined with a nonempty host selection as a usage
error. A legacy invocation must never start installing additional plugins.
Keep the published single-host contract on installers awaiting migration:
skip Claude marketplace registration and installation on opt-out or absent
Claude or Git. Preserve their existing core steps and separately requested
`enable` hooks. The selection flags belong only to `install.sh`.

### INST-3: Document the scope of a plugin selection

On a fresh default run select all eligible local hosts. Document and test
one repeat-install policy for the product:

- **Per invocation** (Biff): detect all eligible hosts on every plain run.
  Ignore prior selections, including `none` and legacy saved exclusions.
  Users can set `<TOOL>_PLUGINS` for a persistent preference. Run the shared
  acceptance suite with `--rediscover`.
- **Saved selection**: on upgrades subtract saved exclusions from detection.
  A successful explicit selection saves omitted hosts as exclusions, including
  all four for `none`. A later explicit selection replaces those preferences
  after verification. Use the default acceptance suite.

Never infer opt-out
from absence, failed probes, policy, dry runs or failures. Never uninstall or
disable an omitted host. With no selected host run core installation and the
health check; report CLI next steps and how to add a plugin later. Suppress
instructions to restart a host that received no plugin.

## Preflight

### INST-4: Verify the executable and version

Resolve the host's executable on PATH or use the operator's documented
absolute executable override for that host, even outside PATH. Pin the
resolved path for both probes and installation. An invalid override fails
closed without searching for another executable. Never evaluate a command
string from configuration. Ignore config directories as evidence of presence.

Use bounded, read-only native identity and version probes outside the project.
Match the product identifier and supported version range in the release
catalog. For ambiguous version-only output require independent native help
or package metadata identifying Claude Code, Devin CLI, OpenCode or the Pi
coding agent. Reject a calculator named `pi` even when it emits a valid
version number. A timeout, unrecognized identity or unparseable version
cannot qualify a host. Check prerequisites such as Git separately.

### INST-5: Report independent evidence for each state

| State | Evidence |
| --- | --- |
| Present | Verified host identity, including an unsupported release |
| Installable | Supported version, prerequisites, permitted scope, policy and required sign-in |
| Installed | Native inventory confirms package, scope and version |
| Active | Host confirms the integration loaded in the intended session |
| Authenticated | Native sign-in or authenticated session check succeeds |

Report unknown when evidence is unavailable. Check daemon authentication
separately from host login. Report missing, wrong identity, unsupported,
policy blocked, logged out and excluded separately. Use authoritative policy
and login checks. A failed install command is an error; never interpret a
network failure as policy. Default detection skips ineligible hosts with
reasons. Explicit ineligible targets fail the whole request before mutation
with exit 1, even alongside an eligible target. Show the plan before applying;
`--dry-run` writes nothing. A piped, noninteractive run cannot prompt, sign
in or obtain wider permissions to make an operation succeed.

### INST-6: Keep machine installation independent of trust

Preserve core binary, PATH, tool directories, seeds and final health checks.
Never infer project trust, enable a repository, authorize automatic replies,
edit managed policy or export host credentials. Repository enablement and
its audit hooks require a separate request. Preserve custom status lines,
unrelated extensions, JSONC comments and other MCP registrations.

## Native installation and recovery

### INST-7: Preserve native packages and scopes

- Claude Code: install the marketplace plugin over HTTPS without SSH rewrites.
  For installers supporting `--plugins`, this requirement supersedes the
  SSH fallback in [distribution](distribution.md), including delegated setup.
  Fail if the native channel cannot use HTTPS directly.
  Verify version and scope. Check optional mods, Channels and MCP independently.
- Devin: use the native plugin locally. Personal, cloud and organization
  installations each require explicit scope selection and policy approval.
- OpenCode: install one pinned V2 package containing server and TUI. Identify
  a legacy fixed-user entry before attempting any owned migration.
- Pi: install the pinned native extension using the client class. Respect
  project and global scope. Disable only the owned legacy `pi-tools` resource
  after verifying its replacement.

### INST-8: Resolve the proxy minimum by transport

Claude requires `mcp-proxy` via Homebrew. Devin and OpenCode may use direct
HTTP only when the client satisfies daemon policy, including mutual TLS when
required. Otherwise require a supported authenticated bridge. Pi's native
client alone requires no proxy. Never weaken policy or silently downgrade.

For selected bridges resolve the highest catalog minimum and the union of
required capabilities. Compare numeric release versions, accepting equality.
Check the independently versioned profile schema, discovery, authentication,
transport and harness capabilities. Reject unknown versions, fields and
incompatible combinations before daemon I/O. If no compatible package is
available, fail preflight. Acquire any required upgrade through the native
channel. Verify the actual executable visible to the host before registration.
Never switch a consumer to an unverified binary or missing profile.

Use the versioned proxy contract for opaque named profiles. Register a
private product-owned profile with credential references, verify it before
switching consumers and isolate installed and per-worktree profiles. Verify
per-call attribution with two concurrent sessions; a healthy connection alone
is insufficient. Leave direct clients and user-owned profiles intact.

### INST-9: Recover only owned changes

Record ownership, prior state and expected new contents before each mutation.
Verify via native inventory and `biff doctor` for the pilot, including exact
CLI and daemon version agreement. Repeat twice without duplicate changes.
Repair a broken adapter or profile independently. On interruption, offline
failure or failed verification, reverse owned steps in reverse order. Restore
the prior working profile and registration. Never overwrite a concurrent edit.
If rollback is incomplete, return failure, identify the retained resource and
give exact recovery instructions. Partial removal must preserve other hosts,
shared proxy binaries, services, certificates and user configuration.

## Acceptance

Run the [portable cases](../tests/fixtures/installer.jsonl) with the
[consumer test protocol](../docs/installer-fixtures.md). Biff owns the pilot
implementation. Its bootstrap must run without Punt Kit, a sibling checkout
or a separately released installer library. Keep installer logic out of
scaffolds. Require installed-artifact proof before extracting shared code.
