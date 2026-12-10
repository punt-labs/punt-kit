---
description: Scaffold missing files for a Punt Labs project
argument-hint: "[project-path]"
allowed-tools: Bash(punt:*), AskUserQuestion
---

# Punt Init

Run the deterministic scaffolding tool for a Punt Labs project.

## Input

Project path: $ARGUMENTS (defaults to `.` if empty)

## Process

Wrap the project path in single quotes, `'<project-path>'`, so the shell
expands nothing inside it, and write each single quote inside the path as
`'\''`. Put it last, after `--`, so a path that starts with a dash is not
read as an option. Never paste the raw `$ARGUMENTS` text into the command.
Use `'.'` when no path is given.

First, detect the language. `punt status` reads the project's files and
writes nothing:

```bash
punt status --json -- '<project-path>'
```

If it exits non-zero, report its error and stop. Otherwise read the
`language` field of its JSON. If it is `null`, ask the user which language
the project uses (python, node, go, swift) with AskUserQuestion, then
scaffold with that language:

```bash
punt repo init --language <chosen-language> -- '<project-path>'
```

If a language was detected, scaffold with it:

```bash
punt repo init -- '<project-path>'
```

Report the output to the user. Explain what files were generated and what manual steps remain.

If the user wants contextual reconciliation (workflow diffing, CLAUDE.md quality review, permission cleanup), suggest `/punt:reconcile` as the next step.
