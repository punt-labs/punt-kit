---
description: "[DEV] Scaffold missing files using the working tree"
argument-hint: "[project-path]"
allowed-tools: Bash(uv:*), Bash(punt:*), AskUserQuestion
---

# Punt Init (Dev)

Run the scaffolding tool from the **local working tree** (not the installed CLI).
Use this when developing punt-kit to test changes before publishing.

## Input

Project path: $ARGUMENTS (defaults to `.` if empty)

## Process

Run in the user's current directory. `${CLAUDE_PLUGIN_ROOT}` is punt-kit's
`plugin/` subdirectory; `--project` selects its parent as the source project
without changing the current directory or the meaning of relative target paths.

Wrap the project path in single quotes, `'<project-path>'`, so the shell
expands nothing inside it, and write each single quote inside the path as
`'\''`. Put it last, after `--`, so a path that starts with a dash is not
read as an option. Never paste the raw `$ARGUMENTS` text into the command.
Use `'.'` when no path is given.

First, detect the language. `punt status` reads the project's files and
writes nothing:

```bash
uv run --project "${CLAUDE_PLUGIN_ROOT}/.." punt status --json -- '<project-path>'
```

If it exits non-zero, report its error and stop. Otherwise read the
`language` field of its JSON. If it is `null`, ask the user which language
the project uses (python, node, go, swift) with AskUserQuestion, then
scaffold with that language:

```bash
uv run --project "${CLAUDE_PLUGIN_ROOT}/.." punt repo init --language <chosen-language> -- '<project-path>'
```

If a language was detected, scaffold with it:

```bash
uv run --project "${CLAUDE_PLUGIN_ROOT}/.." punt repo init -- '<project-path>'
```

Report the output to the user. Explain what files were generated and what manual steps remain.

If the user wants contextual reconciliation, suggest `/punt-dev:reconcile-dev` as the next step.
