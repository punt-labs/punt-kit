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

Pass the project path as one quoted shell word, `"<project-path>"`, never the
raw `$ARGUMENTS` text: a path with a space must reach the CLI as one argument.

First, detect the language with the read-only audit. It writes nothing:

```bash
uv run --project "${CLAUDE_PLUGIN_ROOT}/.." punt repo audit "<project-path>"
```

Read the `Language:` line of its header. A project that is not set up yet
fails most checks and the audit exits 1; that is expected here and is not a
reason to stop. If it says `Language: none`, ask the
user which language the project uses (python, node, go, swift) with
AskUserQuestion, then scaffold with that language:

```bash
uv run --project "${CLAUDE_PLUGIN_ROOT}/.." punt repo init --language <chosen-language> "<project-path>"
```

If a language was detected, scaffold with it:

```bash
uv run --project "${CLAUDE_PLUGIN_ROOT}/.." punt repo init "<project-path>"
```

Report the output to the user. Explain what files were generated and what manual steps remain.

If the user wants contextual reconciliation, suggest `/punt-dev:reconcile-dev` as the next step.
