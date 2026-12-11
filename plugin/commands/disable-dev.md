---
description: "[DEV] Disable punt using the working tree"
argument-hint: "[local|project] [--opt-out]"
allowed-tools: Bash(uv:*)
---

Run in the user's current directory using the local working tree, not the
installed CLI:

```bash
uv run --project "${CLAUDE_PLUGIN_ROOT}/.." punt disable --scope local
```

Use `--scope project` if the user specified project scope. Pass `--opt-out`
only when explicitly supplied; it requires project scope.

Arguments: $ARGUMENTS

Report the CLI result. A personal disable does not unload an existing shared
guide or remove its grants. Do not commit or modify enablement files yourself.
