---
description: "[DEV] Enable punt using the working tree"
argument-hint: "[local|project] [--refresh] [--clear-opt-out]"
allowed-tools: Bash(uv:*)
---

Run in the user's current directory using the local working tree, not the
installed CLI:

```bash
uv run --project "${CLAUDE_PLUGIN_ROOT}/.." punt enable --scope local
```

Use `--scope project` if the user specified project scope. Pass `--refresh`
or `--clear-opt-out` only when explicitly supplied. The latter requires
project scope.

Arguments: $ARGUMENTS

Report the CLI result. Do not commit or modify enablement files yourself.
