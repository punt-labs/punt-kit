# PR and Review Standard

**Updated:** 2026-12-26

## Philosophy

A pull request is not a review mechanism — it is a merge gate. All review
happens before the PR, locally, and code review is agent-owned end to end:
the local review agents before the PR, and remote review (Qodo) as
an automated second opinion on already-clean code, bounded to at most two
rounds. There is no human
code-review gate — the operator may read the diff in the IDE, but that
inspection is non-gating, feeds design discussion only, and nothing in this
sequence waits on it. Human judgment binds at the workflow standard's gates:
direction before code (design ratification) and behavior before the PR opens —
a QA agent drives the real product through its real entry point and confirms it
works (see "The verification gate") — never the diff between (see the Roles
section of the [Workflow standard](workflow.md)).

Coding is not the whole task, and neither is reviewing it. Code that compiles,
passes tests, and passes review has not been shown to work. Verification is a
separate activity from writing code and from reviewing the diff: the artifact
the user receives is installed, run, and driven against the real integration
target by a QA agent, with expected-versus-actual output recorded. A PR opened
before this is done is premature.

This standard governs PR boundaries and review sequencing. Commit discipline
(micro-commits, 1–5 files per commit, quality gates per commit) is defined
separately in the "Branch Discipline" section of the workflow standard and is not relaxed here. Micro-commits
within a branch remain required; this standard prohibits micro-PRs across
branches.

## PR Boundaries

**One PR = one complete, locally-verified unit of work.**

A unit is defined by rollback granularity: if this change broke production,
what would you need to revert together? That is your PR. Split when you want
independent revert capability — not to manage reviewer cognitive load, not to
keep diffs small, not because the work is "getting big."

**Prohibited reasons to split a PR:**

- "The diff is large" — size is not a boundary criterion
- "I'll clean it up in a follow-on PR" — known work belongs in this PR
- "It's a separate concern" — if it ships together and reverts together, it belongs together

**Valid reasons to split a PR:**

- Independent rollback — you want to revert one part without the other
- Sequential dependency — the second PR cannot be written until the first merges
- Blast radius — the changes touch systems that are independently shippable and
  independently revertible. Test: if component A's tests fail, can component B
  ship without it? If no, they are not orthogonal and belong in one PR.

## The Review Sequence

Every change follows this sequence. Local gates run first. Remote gates run
last. Do not invert this.

```text
Mission → Code → Install → Test → Local Review → [repeat] → Next Mission
                                                              (repeat above)
All missions done → Full-diff Local Review → PR → Remote Review → Merge
```

### After each coding mission

Run local review immediately after each mission completes, before starting the
next mission. Starting a new mission without completing local review on the
prior mission is a procedural violation — equivalent to skipping `make check`.
If missions were batched without per-mission review, treat the entire batch as
one mission and run the full sequence on the combined diff before proceeding.

1. `make check` — must pass, zero exceptions
2. Install locally — see "What Installed Means" below
3. Run automated tests against the installed artifact
   - If the changed code has no automated test covering it, that is a required
     finding. Write the test before marking step 3 complete. Running a suite
     that does not cover the change is not verification.
4. Exercise the feature manually — run it, observe output
   - Before running: write down expected output for each case
   - After running: compare actual to expected. Differences are bugs.
   - Exercise failure modes, not just the happy path:
     - One case where input is invalid or malformed
     - One case where a dependency is unavailable or returns an error
     - One boundary condition (empty, oversized, or at the limit)
   - Paste the actual output. The paste is a record of the expected-vs-actual
     comparison, not proof that a command ran.
5. Run `local_review` on the diff (see "Local review" below): the reviewer
   set depends on the diff's size and content
6. Fix every finding. To dismiss a finding as inapplicable, document in the
   review record: (a) the exact finding text, (b) the specific reason it does
   not apply to this code, (c) the code reference. "Intentional," "expected,"
   "by design," and "pre-existing pattern" do not qualify as reasons.
7. `local_review` exits on the first round that produces no findings — there
   is no minimum round count — and never runs more than four fix rounds plus
   one verifying review.

### Before opening a PR

After all missions for the feature complete and each has passed per-mission
local review:

1. `make check` on the full accumulated diff
2. Run `local_review` on the complete diff, which is the unit's first full
   diff — cross-mission issues only appear when the full change is visible
3. Fix all findings using the same documentation standard as above
4. Operator IDE inspection **may** happen here — the operator reading the
   full diff in the IDE. It is optional and non-gating: anything it surfaces
   feeds design discussion (or is fixed like any other local finding), and
   nothing in this sequence waits on it.
5. A QA agent runs the complete user-facing workflow from install through
   terminal output, including at least one path through a dependency (file I/O,
   network, subprocess), and certifies the unit works (see "The verification
   gate"). The agent records the output and verifies the changed code was
   actually exercised by checking that expected behavior changed in the expected
   way. The certification is bound to the commit SHA it ran against; that SHA is
   the branch head when the PR opens, or its ancestor with only `verify_exempt`
   files changed since.
6. Every fix diff goes through `local_review` again before it is pushed,
   including fixes made for PR findings
7. The leader publishes the PR's ethos mission records as the last commit
   before the push ([Git](git.md) §7)

Only open the PR after step 7 and once the QA agent has certified the branch.
The records commit changes no behavior, so it needs no new certification. A PR
opened before local review is clean, or before that certification, is a
procedural violation. The certification is recorded on the PR at open (the
leader's `verified: <sha>` comment names the certified commit); a later push
re-certifies the new head before merge. Verification is a check on observed
behavior at a commit, not a diff review, and it does not change the review
sequence.

### Local review

Local rounds are cheap and bugs die here; the PR gate stays short. Local
review is a function the leader runs on a diff, before the PR opens and before
every fix push:

```text
function local_review(diff):
    for round in 1..5:
        if this is the unit's first full diff or diff is 20 lines or more:
            reviewers = qodo_local + silent_failure_hunter + code_reviewer
        else:
            reviewers = qodo_local       # a small fix diff
        if diff touches credentials, secrets, or caller text that reaches
                a file, a log line, or a header:
            reviewers += djb             # whatever the diff's size
        if this is not the unit's first full diff:
            scope: regressions this diff introduces, and High findings
                inside it — nothing outside the diff, no Medium or Low on
                unchanged behaviour
        run reviewers in parallel        # qodo_local: start-pre-pr-review
                                         #   with the worktree's diff sent
                                         #   inline against the pushed base
        re-run once any reviewer that did not complete (error, outage)
        if a reviewer still has not completed:
            report it to the operator
            return blocked               # a review that never ran is not
                                         #   clean
        findings = every reviewer's findings
        if round == 5 and a finding needs a fix:
            report the open findings to the operator
            return blocked
        answer each finding: fix it, or dismiss it with the exact finding,
            the specific reason, and the code reference
        close each local Qodo finding through the Qodo MCP server
            (pr-review-mark-implemented or pr-review-dismiss, with its
            finding id and its local_review_id) —
            an unclosed one comes back as still_open in every later run
        if no finding was fixed:
            return clean                 # nothing found, or all dismissed
        make check; commit
        diff = this round's fix diff     # every change is reviewed,
                                         #   Low fixes included
    # at most four fix rounds, plus a fifth review that only verifies the
    # fourth round's fixes. No deferral issues. Every caller acts only on
    # clean: on blocked, nothing opens and nothing is pushed until the
    # operator rules and local_review then returns clean.
```

The three reviewers are not substitutes — in the vox pilot each found defects
the other two missed — so every first full diff and every fix diff of 20 lines
or more gets all three. A fix diff under 20 lines gets the Qodo local review
alone.
`djb` (the security reviewer) joins any diff that touches credentials,
secrets, or caller text that reaches a file, a log line, or a header,
whatever its size.

From round 2 on, the review is scoped to what the diff changed: regressions
it introduces and Highs inside it. Without that boundary a failure-focused
reviewer walks outward into code the diff never touched and the rounds do not
converge.

Agents call Qodo only through its MCP server, `qodo-managed-tools`
(`https://sdk.qodo.ai/v1/tools/mcp/`), never through the `qodo` CLI, whose
login token keeps expiring. The Qodo local review (`qodo_local` above) is the
`start-pre-pr-review` tool: the worktree's diff is sent inline against a
pushed base SHA, and the tool returns an operation ID. Check that ID with
`get-managed-agent-operation` at the returned `poll_interval_seconds` or
longer. Stop at a terminal state or after 15 minutes. On timeout preserve the
ID and report incomplete coverage. Never submit a new review to check progress.
On success read `get-managed-agent-result` through the last `next_cursor`
page and verify the byte count and digest. Match finding IDs to local review
IDs using `meta.local_review_ids`.

The Qodo local review is the engine that later reviews the PR, so what it
finds locally does not come back as a PR round. Close each local Qodo finding
with `pr-review-mark-implemented` or `pr-review-dismiss`, passing its id in
`finding_ids` and its `local_review_id` (`pr-review-dismiss` also takes a
`reason`: `false_positive`, `intentional`, `deferred` or `rejected`); an
unclosed finding returns as `still_open` in every later run.

### Remote review: Qodo, at most two rounds

Remote review is automated-only — there is no human reviewer in this phase,
and none earlier: code review is agent-owned throughout (see Philosophy).
Because local review already ran to clean, remote findings should be few.
The remote budget is fixed: at most two rounds, and the second only after a
High was fixed.

**Qodo** is the only remote reviewer, configured by `.pr_agent.toml` (from
the punt-kit `pr_agent.toml` template). It reviews once, when the PR opens,
and never on push. High findings post inline as threads; the
`required_review_thread_resolution` ruleset rule makes each one block the
merge. Medium findings appear in the summary. Lows are dropped by
`comments_routing`.

**Round 2** — one `/agentic_review` comment — happens only when round 1's
fixes included a High, and it is the last round. A new High in round 2 goes
to the operator; it is never fixed or dismissed on the leader's own
authority.

**Copilot is not a default reviewer.** Repo rulesets carry no
`copilot_code_review` rule (as of 2026-10-26), so Copilot reviews only when
requested. A repo may request one Copilot review per PR, at open and
never on push; its findings are findings like any other.

The model holds only when these settings are in place:

- `.pr_agent.toml` is on the default branch. Qodo reads it from there, so a PR
  opened before it merged runs on the portal defaults.
- "Review every push" is Disabled in the Qodo portal (the portal default is
  Enabled).
- The ruleset has no `copilot_code_review` rule.

#### Terms

All terms are read from GitHub, except mission records, which [Git](git.md) §7
says how to check; Qodo's login is `qodo-code-review[bot]`.
The review markers, Qodo sessions, findings, rulings, and `merge_gate` are
model-checked in [pr-review-model.tex](pr-review-model.tex).

```text
round(pr)    = 1 + the number of "/agentic_review" comments the leader has
               posted on the PR
trigger(N)   = the PR open, for N = 1; the leader's (N-1)th
               "/agentic_review" comment, for N > 1
head(N)      = the PR head commit when trigger(N) happened
qodo_in(N)   = the Qodo MCP tool `get-pr-review-findings` (pr_url) reports
               review_session.status "completed" with a started_at at or
               after trigger(N) and a commit_sha that is head(N) or a later
               commit on the branch; or the outage fallback ran for round N.
               A session that started before trigger(N) — a round-1 session
               for N = 2 — never completes round N, and a clean review
               counts like any other.
copilot_in   = no Copilot review was requested on the PR, or one was and
               (a review by copilot-pull-request-reviewer exists or 30
               minutes have passed since the request)
pending(pr)  = (not skipped(pr) and not qodo_in(round(pr)))
               or not copilot_in
               # a requested Copilot review counts on a skipped
               # (bot-authored) PR too
finding      = any unresolved review thread, from any author, any Medium
               in Qodo's summary, a finding reopened after a force-push
               or rebase (answered(f)), or stale mission records —
               whenever it arrives, late ones included.
               Mission records are stale when `.punt-labs/ethos/enabled` is
               committed in the repo and the PR's records are not current
               as git.md §7 defines it. A PR with no mission has none
answered(f)  = one path per source, never both:
               - a finding with a Qodo id (from get-pr-review-findings):
                 its attribution_status is closed (implemented, dismissed,
                 outdated); close it with `pr-review-mark-implemented`
                 (finding_ids; the explanation names the fix sha) or
                 `pr-review-dismiss` (finding_ids, a reason, and the
                 explanation with file:line), no local_review_id. A ledger line
                 does not close it, except a reopened one (below).
               - any other finding — a security automation, Copilot,
                 a human, the local outage fallback: fixed by a commit on
                 the PR head, or a ledger comment gives the reason and
                 file:line.
               - stale mission records: answered exactly while the records
                 are current on the present PR head and `main`. Checked
                 again on every tick and right before the merge; an earlier
                 answer never carries over, and the publish commit needs no
                 local_review. The rest of this term does not apply to it.
               Whatever the source, and whether or not it was escalated, a
               finding answered by a fix is answered only once its fix
               commit is on the PR head and passed local_review. A finding
               whose latest ruling is "fix" is answered only by its fix; a
               "dismiss" ruling, including one after a blocked fix,
               answers it once recorded.
               After a force-push or rebase, a finding answered by a fix,
               from any source, is reopened, unanswered, only if that
               fix's change is no longer in the branch; new commit ids
               alone do not reopen it. The leader unresolves a reopened
               finding's review thread; a finding with no review thread (a
               local or a Qodo summary finding) is recorded by a ledger
               line `reopened: <finding> <fix sha>`.
               A Qodo finding is answered again by a ledger line naming its
               Qodo id and a new fix sha, which is its recorded fix; any
               other by a new fix commit; both under the fix rule above.
               A finding repeated from an earlier round keeps its answer,
               unless it was reopened.
new High     = a High raised by a round-2 review (one that started at or
               after trigger(2)) and not raised in an earlier round; a manual
               review may re-scan the whole PR and repeat old findings, and a
               round-1 High that arrives late is not new — it takes the
               normal fix path
escalation   = the leader's "escalated:" comment on one new round-2 High,
               on a fix-ruled finding whose fix was blocked in
               local_review, or on a blocked local_review; closed by a later
               ledger entry recording the operator's ruling. The entry
               closes the escalation, not the finding (see answered(f))
skipped(pr)  = the PR author is a bot ([github_app] ignore_bot_pr in
               .pr_agent.toml); no title or label lets an author skip
reviewed_head = set by a completing Qodo review or outage fallback to the
               commit that review ran on (not the head when it completed),
               or by promoting a delta_head that is the PR head once every
               finding its delta review raised is answered. It never moves
               backward: a completing review moves it only when it is
               unset, is not in the head's history (a rebase orphaned it),
               or is an ancestor of the reviewed commit. A skipped
               (bot-authored) PR has none until a delta review promotes one
delta_head   = the PR head a local delta review ran on, set only when that
               review completes; unset until the first one completes
delta_base   = the markers among reviewed_head and delta_head that are set
               and are the head or an ancestor of it; empty when neither
               is — no marker yet, or a rebase orphaned both
delta range  = the PR's own commits in the head's history that no
               delta_base commit reaches:
               `git log <head> --not <delta_base> <base branch>`; with
               delta_base empty, `git log <head> --not <base branch>`, the
               merge-base(base branch, head)..head diff. Excluding the base
               branch keeps commits merged in from it out of every range
```

"Ledger comment" is a PR comment that records one finding, its reason, and
the code reference. "Pre-existing," "intentional," "expected," and "by
design" are not reasons.

#### The poll loop

The leader polls the PR in the background, never with a blocking watch and
never with a foreground sleep loop. Cadence is 3 minutes while anything is
pending and 15 minutes after, when only CI or a late thread can change state.

```text
function poll_tick(pr):
    state = current reviews, threads, checks, mission records
    N = round(pr)
    if CI failed: fix in this PR
    if not skipped(pr) and not qodo_in(N)
            and 30 minutes have passed since trigger(N)
            and the fallback has not yet run for round N:
        run code_reviewer locally on the diff Qodo was asked to review;
            it completes round N for qodo_in only if it completed — on an
            error, re-run once, then report to the operator and stop;
            its findings have no Qodo id, so they take the ledger path
                                                   # outage fallback
    for each finding not answered(f) and not under an open escalation
            nor in a diff whose block escalation is open:
        if N == 2 and f is a new High with no ruling:
            post an escalation comment; the operator rules
        else:
            fix it now (answered after the push, below), or answer it by
                its source's path (answered(f))
            # never re-litigated; Qodo Lows are dropped by comments_routing;
            # no deferral issues; the latest ruling governs
    for each escalation the operator has ruled on:
        record the ruling in a ledger comment   # closes the escalation,
                                                #   not the finding
        a "dismiss" ruling answers the finding (a Qodo id:
            `pr-review-dismiss`)
    if fixes were made: delegate them to a bare agent; make check; commit
        if local_review(the fix diff) is blocked:
            post an escalation comment naming the blocked fix commit and
                what blocked it, and one on each fix-ruled finding in the
                diff; every other finding in the diff stays unanswered
                and is taken again after the operator rules on the block:
                "retry" (the fix is reworked and passes local_review
                before any push) or "drop" (the blocked fix commit is
                discarded unpushed and its findings return unanswered,
                and the next local_review starts fresh, not resumed, so
                the dropped fix's closures carry no weight); either
                ruling's ledger entry closes the escalation; stop
    if no block escalation is open, every unpushed fix commit has passed
            local_review, no mission of the PR is still running, and there
            are commits to push or the mission records are stale:
        if the PR has missions and the repo commits .punt-labs/ethos/enabled:
            the leader, never a delegate (git.md §7):
                closes or abandons each mission still open
                merges origin/main if main changed a file this PR changes
                publishes the PR's mission records as the last commit
        push once                          # every fix reaches the PR head
    answer each finding fixed this tick, or fix-ruled, whose fix commit is
        now on the PR head and passed local_review — a Qodo id by
        `pr-review-mark-implemented` (a reopened one by a ledger line
        naming its Qodo id and the new fix sha), any other source by that
        commit, named in its ledger entry
        # whatever the source: answered earlier, a stopped fix would merge
        #   unfixed, with no open escalation and no unanswered finding
    resolve each thread that is answered, one by one — the leader
        resolves, not the agent
    if not skipped(pr) and not pending(pr) and N == 1
            and a High was fixed since trigger(1):
        comment "/agentic_review"          # opens round 2, the last
    if not pending(pr) and no delta review is running
            and the PR head is neither reviewed_head nor delta_head:
        run code_reviewer locally on the delta range; its findings are
            findings like any other; when it completes, set delta_head to
            the head it ran on
                                         # an unset delta_head or a marker a
                                         #   rebase orphaned never blocks it
    if delta_head is the PR head, reviewed_head is not, and every finding
            that delta review raised is answered(f):
        set reviewed_head to delta_head  # bounded rounds, but no unreviewed
                                         #   merge, bot-authored PRs included
    if verified_ok(pr) is false and nothing was pushed this tick:
        if the repo defines a verification: a QA agent drives it per the repo's
            WORKFLOW.md or CLAUDE.md through the real entry point; once it passes
            on the head, the leader comments "verified: <sha>" naming the head
            exercised. Where the repo's verification names a human-judged
            exception (behavior machine verification cannot reach), the operator
            confirms that part before the comment. On a failure the leader
            comments "verification failed: <sha>" with what was observed, and the
            failure is a finding like any other
        else: report to the operator and stop  # no verification policy: the
                                               #   gate is incomplete
                                               # see "The verification gate"
                                               #   below
    if not pending(pr) and no finding is unanswered:
        cadence = 15m
    else: cadence = 3m
    if the poll's interval is not cadence:
        cancel the poll job; schedule the poll at cadence in its place
    re-read state                          # the gate must see this tick's
                                           #   push and comment
    if merge_gate(state): merge (squash, pinned to the head, with the
        provenance body when the head has a manifest: git.md §7);
        close_out()

function merge_gate(state) -> bool:
    return CI green on the latest commit
       and not pending(pr)                 # no requested review outstanding
       and reviewed_head is the PR head    # bot-authored PRs included
       and every finding is answered
       and zero unresolved review threads
       and round(pr) <= 2
       and no escalation is open
       and verified_ok(pr)                 # false while the repo has no
                                           #   verification policy; true for a
                                           #   declared no-verification repo
    # A push restarts CI, not review. When this returns true: merge
    # explicitly. No auto-merge. No admin override. Do not ask, do not wait.
```

A finding that arrives late is handled the moment it arrives, like any other.
A fix push is reviewed locally first (`local_review` on the fix diff) and is
never followed by a request for another remote review; the only way back into
remote review is round 2, and only after a High fix.

#### The verification gate

Writing code and reviewing code do not prove it works. Before the PR opens, a
QA agent drives the real product through its real entry point — install, run,
exercise the happy path and the failure modes, record expected-versus-actual
output — and certifies the unit works. This is the default, and it is machine
work: the QA agent is distinct from the implementer and the reviewer, and its
certification is a separate activity from both. Each repo's `docs/WORKFLOW.md`
or `CLAUDE.md` defines its verification — what is driven, through which entry
point, and which QA agent drives it — or explicitly declares that it has none. A
repo that does neither has an incomplete gate, not a passing one. A failed
verification is a finding like any other. An internal, non-exempt change that the
QA agent certifies does not wait for an operator reply.

**Human-judged exception.** A narrow class of behavior resists machine
verification — audio the operator must listen to, rendered output a human must
read for correctness. For such a case the repo's verification names the specific
human-judged part, and the operator confirms it. The exception is scoped to what
machine verification genuinely cannot reach, and each such case is a gap to
close as verification tooling improves — the operator in the loop is the
fallback, never the default path. Everything a QA agent can drive, a QA agent
drives.

The standard fixes the shape of `verified_ok`; each repo fills in its own
`verify_exempt` set:

```text
verify_exempt(f) = f is a file the repo lists as not changing behavior (for
                 example *.md, docs/, tests/, ratchet files), and is not under
                 plugin/ or .github/workflows/ — commands, skills, agents, and
                 hooks under plugin/ are behavior even when Markdown (Claude Code
                 executes them), and a workflow under .github/workflows/ is
                 behavior that runs in CI. A PR changing .github/workflows/
                 states how the workflow was exercised (its own run on the PR
                 head, or the release workflow's build-only check where a full
                 run cannot precede merge). In every repo, listed or not,
                 missions/, missions.jsonl, provenance/ and adrs/ under
                 .punt-labs/ethos/ are verify_exempt: they are records that
                 ethos writes, and nothing runs them
verified_ok(pr) = the repo explicitly declares it has no verification (in its
                 docs/WORKFLOW.md or CLAUDE.md); or the repo defines a
                 verification and either every file the PR changes is
                 verify_exempt, or verified_head exists, is the head or an
                 ancestor of it, and every file changed since it is
                 verify_exempt. With no verification definition and no
                 declaration, verified_ok is false.
verified_head  = the commit the QA agent has certified works, newer than any
                 "verification failed:" record; the leader records it on the PR
                 as a "verified: <sha>" comment (the first one captures the
                 pre-open certification of the head the PR opened on, or of its
                 ancestor per verified_ok; each later push that changes a
                 file not verify_exempt adds one for the new head), with the operator's
                 confirmation only for a human-judged part the repo's
                 verification names
```

A plugin-only Markdown PR is therefore not docs-only, and an edit to
`plugin/*.md` after verification needs re-verification.

#### Close-out

```text
function close_out():
    cancel the poll loop
    ethos provenance verify <merge sha>    # when the squash body carried
                                           #   Ethos-Provenance; on failure
                                           #   keep the branch (git.md §7)
    delete the branch; checkout main; pull # refused over mission records:
                                           #   git.md §7
    send the merge recap                   # every merge, unprompted, with the
                                           #   review data block below
    start the next unit immediately        # no stopping to report
```

The merge recap carries a review data block, pasted verbatim, from the
workspace script (`.bin/review-metrics.py` in the `punt-labs` workspace repo):

```bash
.bin/review-metrics.py pr <owner/repo> <N> --format recap
```

## What "Installed" Means by Project Type

"Installed" means exercising the artifact the user receives, not the source
tree you developed against.

| Project type | What "installed" means |
|---|---|
| Python CLI | `uv build` → `uv tool install --force dist/*.whl` |
| Python MCP server | Register the server config, verify tool appears in Claude tool list. MCP server changes require a Claude restart — ask the user and wait. |
| Pure plugin | Copy to `~/.claude/plugins/`, verify command appears in `/help`. Plugin prompts reload automatically. |
| Go binary | `go install ./...`, verify binary is on PATH and runs |
| Library | Install wheel into a consumer project's venv, run the consumer's tests |

For all types: run the automated test suite against the installed artifact, not
via `uv run` or `go run` from the source tree.

## Anti-Patterns

**Micro-PR**: Opening a PR for each mission, each file, or each layer of a
feature. Each PR incurs remote review latency (4–7 minutes, fixed cost)
regardless of size. The correct unit is one rollback-coherent feature.

**Review at the end**: Running local review agents only before opening the PR.
Cross-mission interactions are only visible when the full diff is assembled —
but per-mission review catches the issues while the code is still fresh and
context is available. Both passes are required.

**Code as the deliverable**: Marking a mission complete when code compiles and
tests pass. The deliverable is verified, installed, running behavior — not
source code.

**Dismissal without documentation**: Calling a review finding "not valid"
without specifying why in the documented format. "I don't think this applies"
is not a dismissal — it is a skipped finding.

---

## Related Standards

- [Workflow](workflow.md) — development loop, branch discipline, commits
- [Git](git.md) — git mechanics: no-rewrite rule, conflict resolution, post-merge cleanup, worktrees, submodules, ethos files and mission records, stop-and-ask
- [Agent Engineering](agent-engineering.md) — engineering principles including reversibility and test coverage
- Destructive git operations (`git reset --hard`, `git push --force`, `git stash drop`, etc.) require explicit operator consent before execution — see org-level `CLAUDE.md` § Destructive Operations
