# Git Standard

**Introduced:** 2026-07-27 · **Updated:** 2026-12-26

The mechanical git operations between starting work and pushing it: which
branch a commit lands on, how a branch's history is protected once it is
pushed, how base conflicts are resolved, how local refs are cleaned up after a
merge, when a worktree is warranted and how it is retired, how submodules are
carried, and which operations stop for the operator. This standard owns the
commands; the *workflow* those commands serve — the loops, the PR gate, the
review sequence — belongs to neighboring documents.

Every rule here traces to a failure that happened: a commit on the wrong
branch, a checkout left on a feature branch, a `branch -d` warning after a
squash merge, seven stale worktrees in one repo, a conflict resolved correctly
but recorded nowhere. The mechanics are simple; getting them wrong is
expensive.

---

## 1. Scope and Ownership

This standard owns git mechanics only. Adjacent concerns are owned elsewhere —
cross-reference them, never restate them:

| Concern | Owning standard |
|---------|-----------------|
| Branch-prefix table, commit-message format, the PR loop, poll tick, and merge gate | [Workflow](workflow.md) |
| Local and remote review sequencing, thread resolution, dismissal rules | [PR and Review](pr-review.md) |
| Branch protection, CI, Copilot configuration, merge-button settings | [GitHub](github.md) |
| Destructive-operation consent and the pre-operation safety checks | org-level `CLAUDE.md` § Destructive Operations |

What remains — and what this document specifies — is the sequence of git
commands an agent runs by hand: the branch check, the no-rewrite rule,
conflict resolution, post-merge cleanup, worktree lifecycle, submodule
handling, committing ethos files and mission records, the stop-and-ask list,
and the session-close push.

---

## 2. Check the branch before every commit

Before any commit, run:

```bash
git branch --show-current
```

If it prints `main`, stop and create a branch first
([Workflow](workflow.md) owns the prefix table):

```bash
git checkout -b <prefix>/short-description main
```

`main` has branch protection in every repo; direct pushes are rejected
([GitHub](github.md) § Branch Protection). A commit on `main` is not a
shortcut — it is work that cannot be pushed, made in a tree that another
session may be sharing. The check is one command and it precedes *every*
commit, including docs-only and single-line fixes. An agent working in the
main tree rather than a worktree checks the branch each time precisely because
nothing else guards it.

---

## 3. Never rewrite a pushed branch's history

**Never `git rebase` or `git push --force` (or `--force-with-lease`) on a
branch with an open PR.** A force-push rewrites commit SHAs. Reviewers —
Qodo, Copilot, and any human — anchor their in-flight comments to SHAs;
rewriting the SHAs orphans every one of those comments, and the review round
restarts from nothing.

When the branch falls behind `main` and needs the base, **merge — do not
rebase:**

```bash
git fetch origin main
git merge origin/main
git push
```

Or click **Update branch** in the PR UI. Both add a merge commit and preserve
every existing SHA, so open review threads stay attached. When the PR carries
ethos mission records, use the local merge, and publish them again before the
push (§7). A conflict is
resolved the same way: merge `origin/main` into the branch, fix the conflict,
commit, push. This is the mechanism behind the CHANGELOG-only conflict a recent
session resolved correctly but recorded nowhere — merging the base in is
SHA-preserving and correct; it is written here so it is no longer folklore.

---

## 4. Post-merge cleanup

After a squash merge, four commands in this order:

```bash
git checkout main
git pull --ff-only origin main
git branch -d <branch>
git fetch --prune origin
```

**The order is load-bearing.** A squash merge writes a *new* commit on `main`,
so the feature branch's tip is not reachable from `main`. `git branch -d`
verifies the branch is merged against its **upstream** — the remote-tracking
ref `origin/<branch>` it tracks (falling back to `HEAD` when no upstream is
set) — and `origin/<branch>` still points at the branch tip, so the check
passes and the delete succeeds. If you prune first, that upstream ref is gone,
`-d` can no longer prove the branch merged, and it refuses with a warning —
forcing a `-D` that discards the safety check entirely.

Use `-D` only after confirming the branch carries nothing unmerged:

```bash
git log <branch> ^main        # empty output → safe to -D
```

The `--delete-branch` flag on the merge already removed the *remote* branch;
this sequence cleans up the local branch and stale remote-tracking refs, which
git never removes on its own. When `git pull` refuses over ethos mission
records, follow §7 "Bring the main checkout up to date". A merged PR whose
local branch is left behind is unfinished work — and a checkout left on that
dead branch is how the next session commits into a stale base.

---

## 5. Worktrees

The default is one working tree per repo, one writer in it — the sole-writer
invariant from [Workflow](workflow.md) § Level 3. A worktree is warranted when
that invariant would otherwise break: two or more sessions must write the same
repo at once. `/who` showing another active agent is the trigger.

```bash
git worktree add ../<repo>-<branch> -b <prefix>/short-description main
# ... work, commit, push, merge the PR ...
git worktree remove ../<repo>-<branch>
```

**Removal is an obligation, not a courtesy.** A worktree outlives the branch
that justified it unless you remove it; unremoved, they accumulate — one repo
reached seven stale worktrees before anyone noticed. Remove the worktree as
soon as its branch merges, in the same close-out as the branch delete.

Audit what exists:

```bash
git worktree list           # every worktree and its checked-out branch
git worktree prune          # drop administrative refs for deleted directories
```

When two workers genuinely must share one worktree, sequence them so no two
edit the same uncommitted lines at once — the constraint is not losing work,
not isolating scope (deployed practice, quarry `docs/WORKFLOW.md`).

---

## 6. Submodules

A submodule is a **gitlink**: the parent repo records one commit SHA of the
child, not its files. No repo in the fleet carries one: the ethos registry at
`.punt-labs/ethos/` is ordinary tracked files (§7). These rules apply if a repo
adds one.

- **Detached HEAD is normal.** A submodule checks out a specific commit, not a
  branch. `git status` inside it showing detached HEAD is the expected state,
  not an error.
- **Updating the pinned ref is one parent commit.** Advancing the child is a
  detached checkout of the new commit — not a commit itself; only the parent
  records a commit, staging the moved gitlink:

  ```bash
  git -C <path> fetch origin
  git -C <path> checkout origin/main     # detached checkout, no commit
  git add <path>                         # stages the new gitlink SHA
  git commit -m "chore: update <name>"   # the one commit
  ```

  That parent commit moves the pin; consuming repos see the change only after
  their own pin is updated.
- **A leading `-` in `git submodule status` means uninitialized** — the
  submodule's files are not checked out. Initialize before use:

  ```bash
  git submodule update --init
  ```

---

## 7. Ethos files and mission records

Ethos writes four kinds of file into a repo. Each has one way into git:

| Files | How they are committed |
|-------|------------------------|
| **Team source**: `.punt-labs/ethos.yaml`; `identities/`, `roles/`, `teams/`, `personalities/`, `writing-styles/` and `talents/` under `.punt-labs/ethos/`; the `.claude/agents/*.md` generated from them | Ordinary `git add` by path, in the PR that changes them. Commit the generated agents with the source that produced them |
| **Mission records**: `.punt-labs/ethos/missions/<id>/`, `missions.jsonl`, `provenance/`, and `adrs/` records linked to a mission | `ethos mission publish`, by the leader, on the branch that did the work (below) |
| **Trace copies**, only where `.punt-labs/ethos.yaml` sets `record: full`: prompts, reflections, event and audit chunks | Ethos writes the copies into the record tree and stages the audit chunks at commit; stage the others by path. The default, `record: blame`, makes no copies |
| **Private state**: `.punt-labs/local/` | Never. It is gitignored; never force-add it |

Never stage the record tree in bulk: no `git add .punt-labs/ethos`, `git add -A`
or `git commit -a` while it holds changes. It can hold other sessions' missions.
Merging `main` into a branch is not bulk staging.

This section applies where `.punt-labs/ethos/enabled` is committed. The storage
rules behind it are in the ethos
[storage contract](https://github.com/punt-labs/ethos/blob/main/docs/storage-layout.md).

### Commit trailers

Commit-message *format* — Conventional Commits, `type(scope): description` —
is owned by [Workflow](workflow.md) § Branch discipline; do not restate the
prefix table here.

A commit produced under an ethos mission **should** carry `Mission:` and
`Delegation:` git trailers, so the chain `git blame → commit → trailer →
mission contract` is reconstructable: a line of code leads back to the contract
that authorized it.

```text
feat(release): pin org profile to post-merge installer SHA

Mission: m-2026-07-27-020
Delegation: d-2026-07-27-031
```

The commit-msg hook that `ethos enable --scope project` installs stamps the
trailers from the active mission, so an agent never types them by hand. The
branch's trailers do not survive a squash merge; the published records do.

### When a PR's records are current

A PR may merge only while its records are **current**. All three must hold:

1. Every mission of the PR is closed or abandoned.
2. The PR head is the commit that published all of them.
3. `main` has not changed a file this PR also changes (outside `.punt-labs/`)
   since the branch last merged it. Verification compares those files, so a
   clean GitHub merge still fails it.

A PR with no mission has nothing to publish and is always current. "When
`publish` refuses" below gives the one substitute for condition 2.

**The PR's missions** are every mission created for its unit, whatever the
verdict: design, failed, abandoned and replacement missions included. The PR
description lists their ids. The leader adds each one when dispatching it, or
when opening the PR for those that came before. Check the list before each
publish: `ethos mission list --status all --pipeline <run id>` for each
pipeline run, and the `Mission:` trailers in `git log origin/main..HEAD`.

### Publish mission records with the work

Ethos keeps every worktree's mission records in the **main checkout**. In a
linked worktree, `git status` therefore shows nothing to commit, and the branch
gets the records only when the leader publishes them. An empty `git status` is
not evidence that they are committed.

Close or abandon every mission of the PR first. A mission whose worker ran
needs a submitted result before it can close. Then, with every other commit
made, run this in the checkout that holds the PR branch:

```bash
git fetch origin main
ethos mission publish <id>... --base "$(git merge-base origin/main HEAD)"
git diff --cached --stat       # only the named missions, missions.jsonl,
                               #   linked adrs/ and one provenance/ manifest
git commit -m "chore(ethos): publish mission records"
```

- **Name every mission of the PR in one command.** `publish` checks only the
  ids it is given and does not report one you left out.
- **Pass the merge base.** `--base origin/main` is refused once `main` has
  moved past the branch.
- **Publish last.** The manifest describes the branch as it stood, and
  `ethos provenance message` accepts only a head commit that adds one. A later
  commit of any kind needs a new publish, including a fix, or a merge of
  `main` (§3).
- **Commit one publish before running the next.** A publish that is staged and
  not committed makes the next one refuse with "selected indexed target
  diverges".
- **A `missions.jsonl` conflict** when merging `main` means two PRs each added
  rows. Keep both sides: delete only the three conflict-marker lines, and leave
  one row per mission id. Then `git add` the file, commit the merge and publish
  again. Do not take one side whole. In the main checkout this file is also the
  copy `publish` reads, so a dropped row makes it refuse.

### Carry the records through the squash

GitHub writes the squash commit, so local hooks do not run on it. Check
condition 3, generate the body from the reviewed PR head, and pin the merge to
that head:

```bash
git fetch origin main
git diff --name-only HEAD...origin/main            # what main changed
git diff --name-only origin/main...HEAD            # what this PR changed
git rev-parse HEAD                                 # must be the PR head
ethos provenance message HEAD > .tmp/squash-body.txt
gh pr merge <N> --squash --match-head-commit <head sha> --body-file .tmp/squash-body.txt
gh pr view <N> --json mergeCommit --jq .mergeCommit.oid
git fetch origin main
ethos provenance verify <merge sha>
```

If the two lists share a file outside `.punt-labs/`, stop: merge `main`,
publish again and push.

The GitHub MCP tool `merge_pull_request` is equivalent: pass the generated text
as `commit_message` and the head as `expectedHeadSha`. Do not hand-write or
trim the `Ethos-Provenance:` line. A merged commit's message cannot be
repaired.

A PR with no manifest on its head (no missions, or records committed by path)
merges with an ordinary body, still pinned to the head, and has nothing to
verify. If `verify` fails, keep the branch, report the exact message in the
merge recap and file an ethos issue.

### Bring the main checkout up to date

The main checkout still holds its own copies of the records that just merged,
so `git pull` there refuses, with "untracked working tree files would be
overwritten" or "local changes to `missions.jsonl`". `git checkout main` and
`git merge` can refuse for the same reason. Move the copies aside; do not
reset, clean or stash:

```bash
git fetch origin main
git ls-tree --name-only origin/main .punt-labs/ethos/missions/ .punt-labs/ethos/adrs/
mkdir -p .tmp/ethos-records-<merge sha>
mv .punt-labs/ethos/missions.jsonl .tmp/ethos-records-<merge sha>/
mv .punt-labs/ethos/missions/<id> .tmp/ethos-records-<merge sha>/
mv .punt-labs/ethos/adrs/<adr>.yaml .tmp/ethos-records-<merge sha>/
git checkout main
git pull --ff-only origin main
diff -r .tmp/ethos-records-<merge sha>/<id> .punt-labs/ethos/missions/<id>
diff .tmp/ethos-records-<merge sha>/<adr>.yaml .punt-labs/ethos/adrs/<adr>.yaml
```

`git ls-tree` prints what has merged. Move each mission directory and ADR file
that it lists and that is untracked here. Use a new backup directory each time,
and write its path out in full: a shell variable does not survive between an
agent's separate tool calls. Git puts `missions.jsonl` back from `main`. Leave
the directories of missions that have not merged where they are. Then put
back those missions' summary rows, which belong to other PRs:

```bash
jq -c --slurpfile have .punt-labs/ethos/missions.jsonl \
  'select(.id as $id | any($have[]; .id == $id) | not)' \
  .tmp/ethos-records-<merge sha>/missions.jsonl > .tmp/ethos-records-<merge sha>/unmerged.jsonl
cat .tmp/ethos-records-<merge sha>/unmerged.jsonl >> .punt-labs/ethos/missions.jsonl
```

If another session is closing a mission in this repo at that moment, wait for
it: the close appends to the same file. A `diff` that shows only redacted text
or formatting needs nothing. If it shows a result, delegation or correction
that is missing from the merged copy, publish that mission again in the next
PR.

### When `publish` refuses

Read the message; it names the file or the mission.

- **"changed binary source … has no supported line provenance"**: the PR adds
  or changes an image, PDF or other binary file. Run the same command with
  `--base HEAD`. The records are published, redacted and verifiable; the
  manifest has no line links for this PR's files, so say so in a ledger
  comment. Condition 3 does not apply to such a PR.
- **It names something else in this PR.** Fix that and publish again. If a
  record needs redaction, never commit it by hand to get past the check.
- **It names only a mission this PR did not select, or says a selected mission
  is "fenced from publication".** Copy this PR's `missions/<id>/` directories
  and their `missions.jsonl` rows from the main checkout. `publish` would have
  redacted them, so first check them for credentials, home paths and private
  names; if there are any, stop and report to the operator. Otherwise stage
  them by path and commit. Record the exact message in a ledger comment on the
  PR, and file or link the ethos issue. The records are then current while
  that commit holds every mission of the PR.

### Regenerating agents

`ethos enable --agents-only` run in a linked worktree reads the team files of
the main checkout, not the worktree's, and still exits 0. After changing team
source on a branch, generate from a standalone clone of that branch, and check
that `git diff` shows the change.

---

## 8. Stop and ask

The following change shared state in ways that are hard to reverse. **Stop and
ask the operator before running any of them.** This list sharpens the
authoritative enumeration in the org-level `CLAUDE.md` § Destructive
Operations — where a rule there is broader, that rule governs:

- `git push --force` / `--force-with-lease` on a branch with an open PR (§3)
- `git rebase` on a branch with an open PR (§3)
- `git reset --hard` anywhere except a worktree you just created and have not
  pushed
- `git branch -D` before `git log <branch> ^main` confirms nothing unmerged
  (§4)
- `git clean -f` and `git stash drop` — both discard work git cannot recover
- Closing or re-opening a PR
- Deleting a branch the operator may not have pulled

Before any destructive git operation, run the safety checks the org standard
requires: `biff who`, `biff finger @<agent>`, then `git branch` and
`git status`. If another agent is active in the repo, confine writes to
`.tmp/`.

---

## 9. Session close and PR prose

**Work is not complete until `git push` succeeds.** A session that ends with
commits sitting only in the local repo has stranded that work. Session close's
job is to push the *current* branch's committed work (the full close-out
sequence lives in [Workflow](workflow.md) § Batch close-out):

```bash
git push                      # push the current branch's commits to its upstream
git status                    # must report the branch up to date with its upstream
```

Do not `git pull --ff-only origin main` here: on a feature branch that
fast-forwards the *current* branch toward `origin/main`, which fails or, worse,
drags main's history onto the branch. Updating local `main` belongs to
post-merge cleanup (§4), which runs on `main` after the merge — not to session
close, which runs on whatever branch you are on.

**Plain English over git internals in PR prose.** In a PR title, body, or
review reply, name the commit in words a reader need not decode: "the latest
commit" or a pasted SHA — never `HEAD`. `HEAD` is a pointer whose meaning
depends on who is reading and when; a pasted SHA is unambiguous forever.

---

## 10. Secret scanning (pre-commit)

A secret must never reach git history. The first gate is local: a `gitleaks`
pre-commit hook scans the staged change and blocks a commit that introduces a
key, token, or credential. `gitleaks` is the single secret-scanning tool across
the fleet — one tool, one config, one allowlist convention to learn and
maintain.

- **Pre-commit hook.** The hook runs `gitleaks` on the staged content only
  (`gitleaks git --pre-commit --staged`; the older `gitleaks protect --staged`
  is deprecated), so it reads the diff about to be committed, not
  the working tree or history. It is a local Go binary, offline, with no network
  call, so it adds negligible time to a commit. A finding blocks the commit and
  names the rule and location; the commit proceeds only once the secret is
  removed or the finding is allowlisted (below).
- **Pinned version.** The `gitleaks` version is pinned in a committed record, at
  a version that supports the `git --pre-commit` form, so
  every machine and CI run the same scanner and the same rules. A floating
  version silently changes what the gate catches.
- **Config in the repo.** Scanner config lives in a committed `.gitleaks.toml`:
  the rule set the repo extends, plus a global `[[allowlists]]` that matches a
  reviewed value by its whole shape (anchored regexes), never by path. A path
  allowlist exempts a whole file and rots into a hole; a shape allowlist stays
  bound to the specific reviewed value.
- **Allowlist convention.** A reviewed false positive — an inert test fixture, a
  documented example credential — is exempted by its **gitleaks fingerprint**, the
  native mechanism: add the three-part fingerprint `path:rule:line` to a
  committed `.gitleaksignore`, one per line, each with a comment saying why it is
  safe. Use the three-part form, not the four-part `commit:path:rule:line` the
  history scan prints: only `path:rule:line` suppresses the pre-commit staged
  scan (which has no commit yet), and it also suppresses the CI history scan, so
  one entry covers both gates; the four-part form leaves the pre-commit hook
  blocking forever (training developers into the `--no-verify` habit this gate
  exists to prevent) and rots on the next squash-merge, when the embedded SHA
  changes. The three-part form is an exact `path:rule:line` match bound to the
  reviewed value's location and is SHA-independent, so a stale exemption cannot
  hide a new secret, and it needs no tooling beyond
  gitleaks itself. A repo that builds its own scan orchestration may use a
  stricter content-bound pin (agent-image pins each reviewed finding by the
  `sha256` of the matched bytes via custom tooling in `internal/scan`); that is a
  repo-level addition on top of the native `.gitleaksignore` floor, not a
  fleet requirement.

This is the local gate; CI re-runs `gitleaks` as a required check so a commit
made with `--no-verify` (or on a machine without the hook) is still caught
([CI-8](ci.md#ci-8-scan-every-pr-for-secrets)). GitHub's push protection and
secret scanning are the server-side backstop behind both
([github.md](github.md)). `gitleaks` catches **secrets** (keys, tokens,
credentials); it is distinct from the committed-content PII/profanity scrub
([punt-labs-dir.md PLD-8](punt-labs-dir.md#pld-8-shared-records-are-safe-to-distribute)), which covers personal data about
people — a different detector class. A repo whose threat model needs more than
regex+entropy secret detection (image or artifact scanning) may add a stricter
layer on top; the `gitleaks` pre-commit gate is the floor every repo meets.

---

## Related Standards

- [Workflow](workflow.md) — the three loops, branch-prefix table, commit format, PR loop, merge gate, session close-out
- [PR and Review](pr-review.md) — review sequencing, thread resolution, dismissal rules
- [GitHub](github.md) — branch protection, CI, Copilot configuration, merge-button settings
- org-level `CLAUDE.md` § Destructive Operations — the authoritative consent list and pre-operation safety checks
