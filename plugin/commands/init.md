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

Pass the project path as one quoted shell word, `"<project-path>"`, never the
raw `$ARGUMENTS` text: a path with a space must reach the CLI as one argument.

First, detect the language with the read-only audit. It writes nothing:

```bash
punt repo audit "<project-path>"
```

Read the `Language:` line of its header. A project that is not set up yet
fails most checks and the audit exits 1; that is expected here and is not a
reason to stop. If it says `Language: none`, ask the
user which language the project uses (python, node, go, swift) with
AskUserQuestion, then scaffold with that language:

```bash
punt repo init --language <chosen-language> "<project-path>"
```

If a language was detected, scaffold with it:

```bash
punt repo init "<project-path>"
```

Report the output to the user. Explain what files were generated and what manual steps remain.

If the user wants contextual reconciliation (workflow diffing, CLAUDE.md quality review, permission cleanup), suggest `/punt:reconcile` as the next step.
