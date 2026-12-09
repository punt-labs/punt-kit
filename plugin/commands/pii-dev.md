---
description: "[DEV] Scan for PII using the working tree"
argument-hint: "[project-path] [--staged] [--config FILE]"
allowed-tools: Bash(uv:*), Bash(punt:*)
---

# Punt PII (Dev)

Scan a repository for personally identifiable information (emails, local paths,
hostnames) using the **local working tree** (not the installed CLI).
Use this when developing punt-kit to test changes before publishing.

## Input

Arguments: $ARGUMENTS (defaults to `.` if empty; pass `--staged` for pre-commit use)

## Process

Run in the user's current directory. `${CLAUDE_PLUGIN_ROOT}` is punt-kit's
`plugin/` subdirectory; `--project` selects its parent as the source project
without changing the current directory or the meaning of relative target paths.

```bash
uv run --project "${CLAUDE_PLUGIN_ROOT}/.." punt repo scan-pii $ARGUMENTS
```

Report the output to the user. If findings are detected, explain each category and suggest remediation (replace personal emails with org identity, use relative paths, etc.).

If the user wants to configure allowlists, point them to `[tool.punt.pii]` in `pyproject.toml` or `.punt-pii.toml` for non-Python projects.
