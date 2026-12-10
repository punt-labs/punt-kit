---
description: "[DEV] Check compliance using the working tree"
argument-hint: "[project-path] [--fix] [--lint-markdown]"
allowed-tools: Bash(uv:*), Bash(punt:*)
---

# Punt Audit (Dev)

Run the compliance checker from the **local working tree** (not the installed CLI).
Use this when developing punt-kit to test changes before publishing.

## Input

Arguments: $ARGUMENTS (defaults to `.` if empty; pass `--fix` to auto-create missing mechanical files; pass `--lint-markdown` to also lint the tracked Markdown, which runs the repository's own markdownlint config and custom rules, so only on a checkout you trust)

## Process

Run in the user's current directory. `${CLAUDE_PLUGIN_ROOT}` is punt-kit's
`plugin/` subdirectory; `--project` selects its parent as the source project
without changing the current directory or the meaning of relative target paths.

Build the command from the arguments: the project path as one quoted shell
word (`"<project-path>"`, `"."` when none is given), then each flag as its own
word. Never paste the raw `$ARGUMENTS` text into the command: a path with a
space must reach the CLI as one argument.

```bash
uv run --project "${CLAUDE_PLUGIN_ROOT}/.." punt repo audit "<project-path>" [--fix] [--lint-markdown]
```

Report the output to the user. Summarize the pass/fail results.

If there are failures that `--fix` can resolve, suggest re-running with `--fix`. For issues requiring contextual judgment, suggest `/punt-dev:reconcile-dev`.
