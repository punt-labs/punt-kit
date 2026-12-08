---
description: Check compliance against Punt Labs standards
argument-hint: "[project-path] [--fix] [--lint-markdown]"
allowed-tools: Bash(punt:*)
---

# Punt Audit

Run the deterministic compliance checker for a Punt Labs project.

## Input

Arguments: $ARGUMENTS (defaults to `.` if empty; pass `--fix` to auto-create missing mechanical files; pass `--lint-markdown` to also lint the tracked Markdown, which runs the repository's own markdownlint config and custom rules, so only on a checkout you trust)

## Process

Run the audit command:

```bash
punt repo audit $ARGUMENTS
```

Report the output to the user. Summarize the pass/fail results.

If there are failures that `--fix` can resolve, suggest re-running with `--fix`. For issues requiring contextual judgment, suggest `/punt:reconcile`.
