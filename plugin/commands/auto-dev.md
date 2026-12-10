---
description: "[DEV] Execute local playbooks with the local executor skill"
allowed-tools:
  - "Read"
  - "Edit"
  - "Write"
  - "Glob"
  - "Grep"
  - "Bash(git:*)"
  - "Bash(gh:*)"
  - "Bash(uv:*)"
  - "Bash(make:*)"
  - "Bash(punt:*)"
  - "Bash(python3:*)"
  - "Bash(shellcheck:*)"
  - "Bash(npx:*)"
  - "Bash(npm:*)"
  - "Bash(fly:*)"
  - "Bash(vercel:*)"
  - "Bash(test:*)"
  - "Bash(grep:*)"
  - "Bash(find:*)"
  - "Bash(mkdir:*)"
  - "mcp__linear__list_issues"
  - "mcp__linear__get_issue"
  - "mcp__linear__list_comments"
  - "mcp__linear__save_issue"
  - "mcp__github__*"
  - "mcp__plugin_github_github__*"
---

Load and execute the playbook specified below. Follow the executor protocol
defined in the `auto` skill (`${CLAUDE_PLUGIN_ROOT}/skills/auto/SKILL.md`).

Read the skill file first, then execute the playbook.

This selects the working tree's playbook and executor instructions, and runs
the working tree's CLI: wherever a step's command starts with the word `punt`, run it as

```text
uv run --project "${CLAUDE_PLUGIN_ROOT}/.." punt <rest of the command>
```

so a change to punt-kit is exercised before it is published. The rule covers
every `punt` call of the run, not only script steps: a judgment step's
sub-agent, a postcondition check, and failure recovery or diagnosis also run
`punt` this way. When you delegate a judgment step, include this rule and the
launcher line above in the sub-agent's prompt. Every other command runs as
written in its playbook.

Pass this launcher rule to every judgment agent you delegate to, in its context.
A judgment step can run `punt` itself (the release playbook's recovery resumes
with `punt release run --resume-from`), and it must use the same working-tree CLI
as the script steps.

IMPORTANT: `${CLAUDE_PLUGIN_ROOT}` is used ONLY to locate plugin files (the
`auto` skill and the playbook YAML). All preconditions and steps execute in the
user's current working directory — the project they invoked this command from,
NOT punt-kit.

Arguments: $ARGUMENTS
