---
description: Enable punt for this checkout or the project
argument-hint: "[local|project] [--refresh] [--clear-opt-out]"
allowed-tools: Bash(punt enable:*)
---

Run `punt enable --scope local` by default, or `punt enable --scope project`
if the user specified project scope. Pass `--refresh` or `--clear-opt-out`
only when explicitly supplied. The latter requires project scope.

Arguments: $ARGUMENTS

Report the CLI result. Do not commit or modify enablement files yourself.
