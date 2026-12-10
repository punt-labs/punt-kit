---
description: "[DEV] LLM-powered standards reconciliation using the working tree"
argument-hint: "[project-path]"
allowed-tools: Read, Glob, Grep, Edit, Write, Bash(uv:*), Bash(punt:*), Bash(git:*)
---

# Reconcile Project with Punt Labs Standards (Dev)

This is the **working tree** version of `/punt:reconcile`. It uses the local
punt-kit source (via `uv run`) instead of the installed CLI. Use this when
developing punt-kit to test reconciliation changes before publishing.

## Input

Project path: $ARGUMENTS (defaults to `.` if empty)

## Process

Follow the same process as `/punt:reconcile`, with three differences.

1. Run every `punt` CLI call from the working tree. Wrap the project path in
   single quotes, writing each single quote inside it as `'\''`, and put it
   last, after `--`, so a path that starts with a dash is not read as an
   option. Never paste the raw `$ARGUMENTS` text into the command:

   ```bash
   uv run --project "${CLAUDE_PLUGIN_ROOT}/.." punt <subcommand> [options] -- '<project-path>'
   ```

2. Read the standards from the working tree, `${CLAUDE_PLUGIN_ROOT}/../standards/`,
   wherever the target project is. Do not look for a sibling `../punt-kit` and
   do not fetch them from GitHub: this command exists to test the local edits.

3. Read templates from `${CLAUDE_PLUGIN_ROOT}/../src/punt_kit/templates/`.

Run in the user's current directory. `${CLAUDE_PLUGIN_ROOT}` is punt-kit's
`plugin/` subdirectory; `--project` selects its parent as the source project
without changing the current directory or the meaning of relative target paths.

Refer to the full reconciliation process in `${CLAUDE_PLUGIN_ROOT}/commands/reconcile.md`
for the complete workflow (detect, audit, load standards, reconcile workflows/CLAUDE.md/pyproject.toml, report).
