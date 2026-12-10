---
description: Scan for personally identifiable information
argument-hint: "[project-path] [--staged] [--config FILE]"
allowed-tools: Bash(punt:*)
---

# Punt PII

Scan a repository for personally identifiable information (emails, local paths, hostnames).

## Input

Arguments: $ARGUMENTS (defaults to `.` if empty; pass `--staged` for pre-commit use)

## Process

Run the PII scanner:

Build the command from the arguments. Wrap the project path in single quotes, `'<project-path>'`, so the shell
expands nothing inside it (no `$`, backtick or space handling); write each
single quote inside the path as `'\''`. Never paste the raw `$ARGUMENTS`
text into the command. Use `'.'` when no path is given. Add a flag only when the user passed it. The same quoting rule applies to the `--config` filename.

```bash
punt repo scan-pii [--staged] [--config '<file>'] -- '<project-path>'
```

Report the output to the user. If findings are detected, explain each category and suggest remediation (replace personal emails with org identity, use relative paths, etc.).

If the user wants to configure allowlists, point them to `[tool.punt.pii]` in `pyproject.toml` or `.punt-pii.toml` for non-Python projects.
