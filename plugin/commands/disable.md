---
description: Disable punt for this checkout or the project
argument-hint: "[local|project] [--opt-out]"
allowed-tools: Bash(punt disable:*)
---

Run `punt disable --scope local` by default, or `punt disable --scope project`
if the user specified project scope. Pass `--opt-out` only when explicitly
supplied; it requires project scope.

Arguments: $ARGUMENTS

Report the CLI result. A personal disable does not unload an existing shared
guide or remove its grants. Do not commit or modify enablement files yourself.
