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

Build the command from the arguments. Wrap the project path in single quotes, `'<project-path>'`, so the shell
expands nothing inside it, and write each single quote inside the path as
`'\''`. Put it last, after `--`, so a path that starts with a dash is not
read as an option. Never paste the raw `$ARGUMENTS` text into the command.
Use `'.'` when no path is given. Add a flag
only when the user passed it.

```bash
uv run --project "${CLAUDE_PLUGIN_ROOT}/.." punt repo audit [--fix] [--lint-markdown] -- '<project-path>'
```

Report the output to the user. Summarize the pass/fail results.

If there are failures that `--fix` can resolve, suggest re-running with `--fix`. For issues requiring contextual judgment, suggest `/punt-dev:reconcile-dev`.
