# Workflow Standards

**Updated:** 2026-12-26

How Punt Labs teams track work, delegate it, develop code, and ship it. All
work runs as **three nested loops**. The outermost loop owns the backlog:
what is worth doing and in what order. The middle loop owns one pull request:
a single shippable, revertible change. The innermost loop owns one mission: a
single delegated piece of work inside that change. The unit of delegation is
the **ethos mission** — a typed contract that replaces prose instructions
with declared roles, file boundaries, success criteria, and bounded review
rounds.

```text
Level 1 — Backlog loop   one iteration = one work batch     (Linear)
  Level 2 — PR loop      one iteration = one pull request
    Level 3 — Mission    one iteration = one delegated mission
                         (design, code, test — a do-while)
```

Each level hands work down and receives finished results back. Two flow
rules bind the levels together:

- **Scope escalates up, never down.** A mission that uncovers a bigger
  problem grows its PR; a PR that uncovers a genuinely new line of work files
  an issue in Linear for the backlog loop. Never demote mid-flight.
- **Defects flow down, never up.** Anything found while a PR is open is
  fixed in that PR — never sent back to the backlog as a "follow-up issue."

This standard is the normative home of the loop structure. Each repo deploys
a `docs/WORKFLOW.md` that instantiates it — naming that repo's verification (or
declaring that it has none; silence leaves the merge gate incomplete), its
worker/evaluator table, its formal-verification classes, and its
backlog-ordering specifics — and points here for the frame. This document
carries what those instantiations share; it never absorbs per-repo specifics.

---

## 1. Scope and Ownership

This standard owns the work lifecycle: the three loops, issue tracking,
workflow tiers, mission-based delegation, human-in-the-loop gates, branch and
commit discipline, quality gates, and session protocol. Adjacent concerns are
owned by neighboring documents — cross-reference them, do not restate them:

| Concern | Owning standard |
|---------|-----------------|
| PR boundaries, local and remote review sequencing, what "installed" means | [PR and Review](pr-review.md) |
| Judgment defaults: reversibility, test proportionality, confidence calibration | [Agent Engineering](agent-engineering.md) |
| `make check` targets and gate composition | [Makefile](makefile.md) |
| Branch protection, CI, review-bot configuration | [GitHub](github.md) |
| Release phases and cross-repo propagation | [Release Process](release-process.md) |
| Mission contract schema, archetypes, pipeline templates, mission CLI | ethos documentation (see §6) |
| Per-repo instantiation: the verification, worker/evaluator table, formal classes | each repo's `docs/WORKFLOW.md` |

Terms used throughout:

- **Operator** — the human accountable for the repo.
- **Leader** — the session (human or agent, e.g. `claude`) that owns the
  branch, dispatches missions, and merges.
- **Worker** — the specialist a mission delegates work to (e.g. `rmh`).
- **Evaluator** — the reviewer named in the mission contract, distinct from
  both leader and worker.

---

## 2. Loop State

The pseudocode at each level gives the control flow; a small Z schema at
each level gives the doorway conditions — what must be true to enter an
iteration and what must be true to leave it. The state those schemas observe:

```text
LoopState
  signals       : ℙ SIGNAL  -- issues, alerts, messages not yet triaged
  open          : ℙ ISSUE   -- open Linear issues for this repo
  validated     : ℙ ISSUE   -- re-proven against current main
  claimed       : ℙ ISSUE   -- the current batch
  closed        : ℙ ISSUE   -- closed in Linear at ship time; merged at
                            --   every batch exit (reopened if their PR is
                            --   abandoned)
  activeWorkers : ℙ WORKER  -- sub-agents editing the units' worktrees
  testCount     : ℕ         -- tests collected by the suite
  ------------------------------------------------------------------
  validated ⊆ open
  claimed   ⊆ validated
  open ∩ closed = ∅         -- an issue is open or closed, never both
```

An issue's lifecycle is a walk through these sets: `open → validated →
claimed → closed`. Steps that were performed ("the recap was sent") appear
as named predicates over declared terms, never as bare primed flags. Below,
"issue" names a Linear issue (§4), identified by its Linear key (e.g.
`PL-1051`).

The schemas in this standard are the org-wide minimum. A per-repo
`docs/WORKFLOW.md` **may** extend them — add state components, or strengthen
a doorway with extra conjuncts (e.g. an OO-improvement obligation on mission
exit, or a repo-specific verification predicate on PR exit). It **must not** weaken
them: every conjunct stated here holds in every repo.

### Unit and stage predicates

A **unit** is one rollback-coherent set of issues that ships as one PR (§5).
A **stage** is one mission of the unit's pipeline run; every stage of a run
carries the run's pipeline id and names the stages it depends on
(`depends_on`). A mission's **verdict** is `pass`, `fail` or `escalate`. The
doorway schemas in §5 and §6 use these predicates:

- `architectural(u)` — unit `u` adds a new contract, new types or a
  cross-cutting flow, and its target is undecided. Each repo's `WORKFLOW.md`
  names its classes.
- `designStagePlanned(u)` — `u`'s pipeline has a design stage, and every stage
  that writes code depends on it.
- `afterDesign(m)` — mission `m` depends, directly or through other stages, on
  its unit's design stage.
- `designReviewed(u)` — the leader has read `u`'s closed design end to end
  and written down each substantive issue with a recommendation, or found
  none (§7).
- `issuesRaised(u)` — that review sent at least one issue to the operator.
- `designRatified(u)` — the operator has ruled on every issue the review
  sent.
- `successor(s, f)` — mission `s` was dispatched to replace stage `f` after `f`
  failed or was abandoned. `s` carries the run's pipeline id and `f`'s
  `depends_on`. Ethos does not record which mission replaced which, so the
  leader tracks it.
- `satisfied(d)` — stage `d`, or a successor of `d` (or of a successor of
  `d`), closed with verdict `pass`, and its work is committed on the unit's
  branch.

```text
UNIT == ℙ ISSUE
architectural      : ℙ UNIT
designStagePlanned : ℙ UNIT
afterDesign        : ℙ MISSION
designReviewed     : ℙ UNIT
issuesRaised       : ℙ UNIT
designRatified     : ℙ UNIT
successor          : MISSION ↔ MISSION   -- s ↦ f: s replaces f
satisfied          : ℙ MISSION
------------------------------------------------------------------
designStagePlanned = { u : UNIT | ∃ ds : stagesOf(u) • isDesign(ds)
                       ∧ (∀ m : stagesOf(u) • writesCode(m)
                            ⇒ ds ∈ dependsOn⁺(m)) }
afterDesign        = { m : MISSION | ∃ ds : stagesOf(unitOf(m)) •
                       isDesign(ds) ∧ ds ∈ dependsOn⁺(m) }
issuesRaised       ⊆ designReviewed
designRatified     = { u : issuesRaised | ∀ i : sentIssues(u) • ruled(i) }
∀ s, f : MISSION | s ↦ f ∈ successor •
    (verdict(f) = fail ∨ abandoned(f))
  ∧ pipelineId(s) = pipelineId(f)
  ∧ dependsOn(s) = dependsOn(f)
satisfied          = { d : MISSION | ∃ s : {d} ∪ (successor⁺)∼ ⦇ {d} ⦈ •
                       verdict(s) = pass ∧ committed(s) }
```

`dependsOn⁺(m)` is every stage `m` depends on, directly or through other
stages. `(successor⁺)∼ ⦇ {d} ⦈` is every mission that replaced `d` or replaced
one of `d`'s replacements.

---

## 3. Roles

The operator owns requirements and design direction, rules on genuine design
forks, and confirms the narrow human-judged part of verification that a machine
cannot attest. The leader runs
everything else: the backlog, the missions, the review cycles, and the
merges.

**Review of code is agent-owned end to end**: the evaluator inside each
mission, the local review agents on the diff, and the remote reviewer
(Qodo) on the PR. There is no human code-review gate. The
operator reads code in the IDE, but that inspection is separate, feeds
design discussion only, and nothing in these loops waits on it; when it
happens, it happens locally, before the PR — the PR is a merge gate, not a
review mechanism ([PR and Review](pr-review.md)).

Two human gates do exist, and neither is a diff review:

- **The design-ratification gate** (§7). When a design stage closes and the
  leader's review sends substantive issues to the operator, the unit's later
  stages wait for the operator's ruling. This gates *direction, before code
  exists*.
- **Verification** (Level 2, §5). A QA agent drives the real product through
  its real entry point and certifies it works before the PR opens — behavior,
  not the diff ([PR and Review](pr-review.md) owns the gate). Only a narrow
  human-judged part (behavior machine verification cannot reach) waits on the
  operator.

"There is no human review gate" and "the operator must ratify designs"
therefore never conflict: the first is a statement about diffs, the second
about direction. Human judgment binds before implementation (design); behavior
is verified by a QA agent before the PR opens, with the operator in the loop
only for the human-judged exception — never on the diff between.

---

## 4. Level 1 — The Backlog Loop

The backlog loop keeps Linear true and decides what to work on next.
Linear is the single funnel: every piece of work above the trivial tier
(T4, below), whatever its origin, is a Linear issue before it is
anything else. One iteration selects and completes one batch of work. The
loop runs at session start and again whenever the current batch is done.

```text
function backlog_loop():

    # 1. INTAKE — every signal becomes a Linear issue or is disposed at the door
    for signal in [github_issues, dependabot_alerts, biff_messages,
                   operator_requests, new_scope_found_while_working]:
                   # a defect inside an open PR's unit is fixed in that PR,
                   # never filed — only genuinely NEW scope arrives here
        if duplicate(signal):  close_at_door(signal, link_existing_issue)
        elif invalid(signal):  close_at_door(signal, stated_reason)
        else:                  linear_create(signal, labels, link_back_to_source)
                               # save_issue on team PL, with the repo label
                               #   plus a type label

    # 2. VALIDATE — an issue must be true before it is workable
    for issue in candidates(open, unblocked for this repo):
        confirm it is still real against current main
        confirm nothing merged or decided has superseded it
        confirm it is one rollback-coherent unit (split or merge if not)
        confirm its blocked-by links reflect reality
        otherwise: fix the issue, or close it with the reason

    # 3. ASSESS — automatic ordering; escalate only on a genuine fork
    order = sort(validated, by:
        security severity                  # open HIGH/CRITICAL first, always
        > broken user journeys             # bugs on paths users actually hit
        > active epic continuity           # finish what is started
        > debt that blocks throughput      # decomposition, testability
        > features)
    if the ordering hits a fork the charter cannot resolve:
        ask the operator for a focus ruling
    else:
        proceed without asking

    # 4. SELECT AND EXECUTE
    batch = claim a realistic set from the top of the order
    for each unit in rollback_coherent_units(batch), at once:
        pr_loop(unit)                      # Level 2; own worktree each

    # 5. CLOSE OUT
    close GitHub issues resolved by the merged PRs, linking each PR
    send the batch recap                   # covers what the per-merge recaps
                                           # do not: intake dispositions, issues
                                           # closed at validation, order changes
    return to intake — new signals have accrued while working
```

Entry and exit for one batch iteration:

```text
EnterBatch ≙ [ LoopState ]                -- no precondition: the backlog loop
                                          -- is a do-while(true); intake always
                                          -- has standing to run

ExitBatch ≙ [ Δ LoopState; mergedPRs : ℙ PR |   -- the PRs merged this batch
  intakeDisposed(signals)                 -- every signal observed at this
                                          --   iteration's intake became an
                                          --   issue or was closed at the door
                                          --   with a reason; new signals keep
                                          --   accruing, so the live queue is
                                          --   never empty
  ∧ claimed′ = ∅ ∧ claimed ⊆ closed′      -- the batch drained: every claimed
                                          --   issue closed by a merged PR
  ∧ resolvedIssuesClosed(mergedPRs)       -- GitHub issues answered with their PR
  ∧ batchRecapSent(claimed) ]
```

### Linear: the single funnel

Every repo's tracker of record is **Linear**: the durable, cross-session
source of truth for what work exists and what state it is in. One hosted
team, **Punt Labs** (key `PL`), holds every repo's work; a `repo:<name>`
label on each issue says which repo owns it, and every read and write names
that label so one repo's issues stay separate from the rest.

- Create, edit, claim, and close in Linear.
- Scope every read to this repo with the `repo:<name>` label.

The full command set — creating, listing, claiming, and closing issues from
the Linear web app or the Linear MCP tools — is in the deposited guide
`.punt-labs/punt/CLAUDE.md`, not here.

Issues must have: a clear title in imperative form; a description with
enough context for another engineer (or agent) to act on; correct type and
priority; and dependencies declared when applicable as a `blocks` relation
in Linear.

### Intake

Work arrives from five places: GitHub issues, Dependabot security alerts,
biff messages from agents in other repositories, requests from the operator,
and new lines of work discovered while building. That last source carries a
boundary: a defect found inside the unit of an open PR is fixed in that PR
and never becomes a Linear issue; only genuinely new scope — discovered
outside any open PR, or clearly a separate rollback unit — enters at intake.
At intake, each signal is either turned into a Linear issue or closed at the
door with a stated reason — duplicate of an existing issue, or invalid.
Nothing is left sitting in an external queue: a GitHub issue gets a reply
naming its Linear issue, and it is closed when that issue closes.

Security alerts map severity to priority: a critical or high alert becomes a
P1 issue and goes to the front of the order. Security work does not wait in
the backlog.

Intake must not depend on remembering to look. A recurring poll or a
session-start sweep checks the GitHub issue list and the Dependabot alert
list, so an alert filed overnight is a Linear issue by the time the first
batch is selected.

### Validation

The codebase moves; issues rot. Before an issue is workable, confirm it is
still real: reproduce the bug or re-check the premise against current main,
confirm no merged PR or design decision has superseded it, confirm it
describes one rollback-coherent unit (split or merge if not), and confirm
its dependency links are correct. A stale issue is closed with a note
stating what was checked. A bloated issue is split. Validation covers the
candidates for the coming batch, not the whole backlog every time.

Dispatching a fix for a bug that no longer reproduces wastes a full mission
round; validation costs minutes.

### Assessment

Ordering is automatic in the steady state. The sort is: security severity,
then broken user journeys, then active epic continuity (an epic in flight
keeps its claim until done — interleaving epics is how a backlog churns
without shipping), then debt that blocks throughput, then features. Each
repo's `docs/WORKFLOW.md` states what each rank means for its product.

The operator is asked for a focus ruling only when the ordering hits a
genuine fork the rules cannot resolve: two epics competing to be active, a
strategic pivot, or a drift in the debt-versus-feature balance. Direction
belongs to the operator; sequencing inside a settled direction does not
require asking.

### Tiers: matching ceremony to design ambiguity

Selection also decides how much workflow a unit gets. The deciding factor is
**design ambiguity**, not size. Each tier maps to an ethos pipeline template
(§6). The leader starts a unit's missions by instantiating that pipeline, so
the pipeline determines which mission stages the work passes through.

| Tier | Scope | Pipeline | Tracking |
|------|-------|----------|----------|
| **T1** | Epics, cross-cutting work, competing design approaches | `full` | Issues with dependencies |
| **T2** | Features: multi-file, clear goal, needs exploration | `standard` | Issues + missions |
| **T3** | Tasks and bugs with an obvious implementation path, worth tracking | `quick` | Issues + the `quick` pipeline's missions |
| **T4** | Trivial: typo, single-line fix, mechanical refactor with no design choice | none — direct change | No issue; the commit is the record |

T4 is the one exit from the funnel: work too trivial to track skips the issue
and the mission — the commit is its whole record. Default to T4 when in
doubt: the cost of under-tiering is one escalation; the cost of over-tiering
is ceremony on every trivial change.

**Nature overrides size.** When the work has a recognizable nature, use the
matching pipeline instead of the size-based default: `docs` for
documentation-only changes, `product` for new user-facing features (PR/FAQ
first), `formal` for stateful systems and protocols (spec first), `coe` for
cause-of-error investigations, `coverage` for targeted test-coverage work.
`ethos mission lint` suggests a pipeline from the contract's context and
write set; the suggestion is advisory and the leader decides.

**Escalation only goes up.** If T3 work reveals unexpected scope, escalate
to T2. Never demote mid-flight — the loop-frame scope rule applied to tiers.

### Issues vs session task lists

Linear is the record; in-session task lists are the display. Use the
session task list (e.g. `TaskCreate`) only to make the current batch visible
to the operator — one entry per claimed issue, marked complete as each closes.
Work that spans sessions must be a Linear issue, never only a session
task.

### Batch close-out and session close

Close-out is inside the loop: close the GitHub issues the merged PRs
resolved (linking each PR), send the batch recap, and return to intake.

Before ending any session:

```bash
git status              # Check for uncommitted work
git add <files>         # Stage changes
git commit -m "..."     # Commit
git push                # Push to remote
```

Work is **not** complete until `git push` succeeds. (Mission workers stop at
the commit — the push belongs to the leader, per §6.)

---

## 5. Level 2 — The PR Loop

One iteration of the PR loop produces one merged pull request. It is entered
when the backlog loop hands down a unit of work sized for throughput, and it
runs the missions (Level 3) needed to build that unit. All repos require
PRs — no direct pushes to main, even for docs; branch protection enforces
this with zero bypass actors.

### Sizing: throughput, not purity

Nobody reads these diffs line by line for style. Agents review them, and
they squash-merge. So the size of a PR is an economic decision, not a
hygiene one:

- **The floor is transaction cost.** Every PR pays a roughly fixed
  overhead — branch, full-diff review rounds, verification, CI, remote
  review cycles, the merge gate, the recap. A PR too small pays that
  overhead for too little value.
- **The ceiling is reviewer effectiveness.** The reviewers are agents, and
  past a certain diff size their quality drops. A PR too large buys
  throughput at the cost of review quality.
- **The typical right size** is several small issues batched together, or one
  coherent slice of a larger issue. Related small fixes discovered in one
  validation or review pass ship as a single cohesive round-up PR — one
  rollback unit — rather than one PR per fix. An issue too large to slice into
  one PR is mis-filed: decompose it into an epic whose child issues fit the
  band.
- **Rollback coherence still binds.** Whatever merges must revert together
  sensibly. That is the one structural constraint — the same
  rollback-granularity criterion [PR and Review](pr-review.md) uses to
  prohibit micro-PRs. "Purity," "one concern per PR," and "keep the diff
  small" are not criteria — a docs fix, a debt paydown, or an adjacent bug
  fix riding along is welcome, and an improvement is never held back or
  split out for tidiness.

```text
function pr_loop(unit):

    # A. BUILD — the unit's pipeline, stage by stage
    branch from main                      # feat/ fix/ refactor/ docs/
                                          #   release/ chore/
    pipeline = choose(unit)               # §4 tier or nature; an
                                          #   architectural unit uses one
                                          #   with a design stage
    if unit is architectural (new contract, new types, cross-cutting flow —
                              each repo's WORKFLOW.md names its classes):
        dispatch the stages up to and including design, in order
                                          # mission dispatch carrying the
                                          #   run's pipeline id; the design
                                          #   has no prescribed write-set
        leader reviews the design end-to-end (§7)
        substantive issues go to the operator as concrete decisions (§7)
        no later stage's contract exists until the operator rules
        dispatch the remaining stages     # same pipeline id and depends_on;
                                          #   write sets from the design
    else:
        instantiate(pipeline)             # the pipeline MCP tool, or ethos
                                          #   mission pipeline instantiate;
                                          #   dry run first; per-stage workers
                                          #   and evaluators, shared context,
                                          #   ticket and time box
        if its design stage sent issues to the operator: wait for the
            ruling; abandon each later stage the ruling changes (no worker
            has spawned on it) and dispatch its successor with the run's
            pipeline id (§7)
    for each stage in depends_on order:   # ready when each stage it depends
                                          #   on, or that stage's successor,
                                          #   closed with verdict pass and its
                                          #   work is committed on the unit's
                                          #   branch (satisfied, §2); after a
                                          #   design stage, also after the
                                          #   leader's review and any ruling
                                          #   it needs (§7)
        outcome = mission_loop(stage's mission)  # Level 3
        if outcome is failed: dispatch a re-scoped successor (§2) with the
            run's pipeline id and the failed stage's depends_on; its pass
            releases the failed stage's dependents. Ethos does not record
            which mission replaced which: the leader tracks it
        # bug fixes are TDD: a failing test reproduces the defect first
        # coverage rises with every mission

    # B. FULL-DIFF VERIFICATION (local, before any PR exists)
    make check                            # full gate on the accumulated diff
    if local_review(full diff) is blocked: stop the unit until the
        operator rules                    # local_review: pr-review.md; at
                                          #   most four fix rounds plus a
                                          #   verifying review; no deferrals

    # C. VERIFY — drive the real entry point, not just the tests
    install the built artifact            # pr-review.md "What Installed Means"
    restart any long-running process      # a live daemon serves old code
                                          #   until restarted
    write down the expected outcome, then a QA agent exercises the change
        through its real entry point; compare actual to expected
    the operator confirms only the human-judged part a machine cannot attest
                                          # each repo's WORKFLOW.md names its own
                                          # verification and its human-judged part

    # D. SHIP
    publish the unit's mission records    # ethos mission publish, one commit,
                                          #   the last before the push; the
                                          #   leader does it, unprompted
                                          #   (git.md §7); skipped when the
                                          #   unit had no mission or the repo
                                          #   does not commit
                                          #   .punt-labs/ethos/enabled
    close the unit's issue(s) in Linear   # set status Done. Close before
                                          #   push, once the unit is verified
                                          #   and merge-ready
    push; create the PR
        # Qodo reviews once, on open (.pr_agent.toml); a Copilot review is
        #   requested only if the repo's WORKFLOW.md says so
    schedule a background poll            # 3m while a review is pending, 15m
                                          #   after; never a blocking watch,
                                          #   never a foreground sleep loop
    # Closing at ship time declares the work complete, not the merge: if the
    # PR is later abandoned or closed unmerged, reopen its issue(s) in Linear
    # (set status back to open) as part of abandoning the PR — the one case
    # where a closed issue returns to the funnel, so "closed" still means
    # merged at every batch exit.

# Terms (round, trigger, head, qodo_in, copilot_in, pending, finding,
# answered, new High, escalation, skipped, reviewed_head, delta_head,
# delta_base, delta range) are defined in pr-review.md, with the full
# poll_tick; pr-review-model.tex model-checks them.
# A round is the PR open (round 1) or one "/agentic_review" comment
# (round 2, only after a High fix; the last).

function poll_tick(pr):
    state = current reviews, threads, checks, mission records
    N = round(pr)
    if CI failed: fix in this PR
    if not skipped(pr) and not qodo_in(N)
            and 30 minutes have passed since trigger(N)
            and the fallback has not yet run for round N:
        run code_reviewer locally on the diff Qodo was asked to review;
            it completes round N only if it completed — on an error, re-run
            once, then report to the operator and stop
                                          # outage fallback; ledger path
    for each finding not answered(f) and not under an open escalation
            nor in a diff whose block escalation is open:
        if N == 2 and f is a new High with no ruling:
            post an escalation comment; the operator rules
        else:
            fix it now (answered after the push, below), or answer it by
                its source's path (answered(f))
            # handled now, never on a later tick; never re-litigated; no
            # deferral issues; the latest ruling governs. A fix answers a
            # finding only once its commit is on the PR head and passed
            # local_review. A Qodo finding closes through the Qodo MCP
            # tool pr-review-mark-implemented, its explanation naming the
            # fix sha. Any other finding closes
            # by a landed commit or a ledger comment with the exact
            # finding, the specific reason, and the code reference. After
            # a force-push or rebase, a finding of any source answered by
            # a fix reopens only if that fix's change left the branch, and
            # the leader unresolves its thread (no thread: a ledger line
            # `reopened: <finding> <fix sha>`); a Qodo one is answered
            # again by a ledger line with its Qodo id and a new fix sha,
            # any other by a new fix commit, under the same fix rule
    for each escalation the operator has ruled on:
        record the ruling in a ledger comment   # closes the escalation,
                                                #   not the finding
        a "dismiss" ruling answers the finding (a Qodo id: `dismiss`)
    if fixes were made: delegate them to a bare agent; make check; commit
        if local_review(the fix diff) is blocked: post an escalation
            comment naming the blocked fix commit and what blocked it, and
            one on each fix-ruled finding in the diff; every other finding
            in the diff stays unanswered and is taken again after the
            operator rules on the block: "retry" (the fix is reworked and
            passes local_review before any push) or "drop" (the blocked
            fix commit is discarded unpushed and its findings return
            unanswered, and the next local_review starts fresh, not
            resumed, so the dropped fix's closures carry no weight);
            either ruling's ledger entry closes the escalation; stop
    if no block escalation is open, every unpushed fix commit has passed
            local_review, no mission of the PR is still running, and there
            are commits to push or the mission records are stale:
        if the PR has missions and the repo commits .punt-labs/ethos/enabled:
            the leader, never a delegate (git.md §7):
                closes or abandons each mission still open
                merges origin/main if main changed a file this PR changes
                publishes the PR's mission records as the last commit
        push once                         # each push restarts CI, not review
    answer each finding fixed this tick, or fix-ruled, whose fix commit is
        now on the PR head and passed local_review — a Qodo id by
        `pr-review-mark-implemented` (a reopened one by a ledger line naming its
        Qodo id and the new fix sha), any other source by that commit,
        named in its ledger entry
        # whatever the source: answered earlier, a stopped fix would merge
        #   unfixed, with no open escalation and no unanswered finding
    resolve each answered thread, one by one   # the leader resolves, not the
                                          #   worker
    if not skipped(pr) and not pending(pr) and N == 1
            and a High was fixed since trigger(1):
        comment "/agentic_review"         # round 2, the last
    if not pending(pr) and no delta review is running
            and the PR head is neither reviewed_head nor delta_head:
        run code_reviewer locally on the delta range; its findings are
            findings like any other; when it completes, set delta_head to
            the head it ran on
    if delta_head is the PR head, reviewed_head is not, and every finding
            that delta review raised is answered(f):
        set reviewed_head to delta_head   # bounded rounds, no unreviewed merge
    if verified_ok(pr) is false and nothing was pushed this tick:
        if the repo defines a verification: a QA agent drives it per its
            WORKFLOW.md or CLAUDE.md; once it certifies the head, the leader
            comments "verified: <sha>" naming the certified commit, after the
            operator's confirmation only for a human-judged part the
            verification names; on a failure it comments
            "verification failed: <sha>" with what was observed, and the
            failure is a finding like any other
        else: report to the operator and stop   # no verification policy: the
                                          #   gate is incomplete
    cadence = 15m if not pending(pr) and no finding is unanswered, else 3m
                                          # reschedule the poll when it changes
    re-read state                         # the gate must see this tick's push
    if merge_gate(state): merge (squash, pinned to the head, with the
        provenance body when the head has a manifest: git.md §7); close_out()

function merge_gate(state) -> bool:
    return CI green on the latest commit
       and not pending(pr)                # Qodo in for the round
                                          #   (and Copilot, if requested)
       and reviewed_head is the PR head   # bot-authored PRs included
       and every finding is answered
       and zero unresolved review threads
       and round(pr) <= 2
       and no escalation is open
       and verified_ok(pr)                # false while the repo has no
                                          #   verification policy (pr-review.md)
    # A push restarts CI, not review. When this returns true: merge. Do not
    # ask, do not wait.

function close_out():
    cancel the poll loop
    ethos provenance verify <merge sha>   # when the squash body carried
                                          #   Ethos-Provenance; on failure keep
                                          #   the branch (git.md §7)
    delete the branch; checkout main; pull
                                          # pull refuses over mission records:
                                          #   git.md §7
    send the merge recap                  # every merge, unprompted, with the
                                          #   review-metrics block (pr-review.md)
    start the next unit immediately       # no stopping to report
```

Entry and exit for one PR iteration. `merge_gate` in the pseudocode is the
pre-merge subset of these conditions; `ExitPR` describes the state after
close-out completes.

```text
EnterPR ≙ [ LoopState; unit : ℙ ISSUE |
  unit ⊆ claimed
  ∧ rollbackCoherent(unit)                -- reverts together sensibly
  ∧ inThroughputBand(unit)                -- above transaction cost,
                                          --   below reviewer degradation
  ∧ (architectural(unit) ⇒ designStagePlanned(unit)) ]
                                          -- when the design review raises
                                          --   issues, the operator rules
                                          --   before the next stage starts
                                          --   (EnterMission)

ExitPR ≙ [ Δ LoopState; pr : PR |
  merged(pr)
  ∧ localFindings(pr) = ∅                 -- held BEFORE the PR opened
  ∧ verified(pr)                          -- a QA agent drove it through its
                                          --   real entry point BEFORE the PR
                                          --   opened; the operator confirmed
                                          --   only the human-judged part
  ∧ ciGreen(head(pr))
  ∧ ¬ pending(pr)                         -- every requested review is in
  ∧ reviewedHead(pr) = head(pr)           -- merged code was reviewed, bot-
                                          --   authored PRs included
  ∧ (∀ f : findings(pr) • answered(f))    -- fixed on head, or reasoned
  ∧ round(pr) ≤ 2                         -- round 2 only after a High fix
  ∧ unresolvedThreads(pr) = ∅
  ∧ openEscalations(pr) = ∅               -- each closed by a recorded ruling
  ∧ verifiedOk(pr)                        -- the repo's verification certified
                                          --   on the head, or an explicit
                                          --   no-verification declaration
  ∧ issuesOf(pr) ⊆ closed′
  ∧ (ethosEnabled ⇒ ∀ m : missionsOf(pr) • recordMerged(m))
                                          -- each mission listed in the PR has
                                          --   its record in the merge commit,
                                          --   whatever its verdict (git.md §7)
  ∧ mergeRecapSent(pr) ]
```

### Branch discipline

All code changes go on feature branches. Never commit directly to main.

```bash
git checkout -b feat/short-description main
```

| Prefix | Use |
|--------|-----|
| `feat/` | New features |
| `fix/` | Bug fixes |
| `refactor/` | Code improvements |
| `docs/` | Documentation only |
| `release/` | Release version bumps |
| `chore/` | Maintenance and housekeeping |

Micro-commits: one logical change per commit, 1–5 files, quality gates pass
before every commit (§7). Commit messages follow Conventional Commits
format: `type(scope): description`.

Set a biff plan (`/plan "short description"`) before starting work so
teammates can see what you are doing. If `/who` shows another human or agent
active in the same repo, work in a worktree (`git worktree add` or the
`--worktree` session flag) to avoid file conflicts — mission workers should
run in isolated worktrees by default.

### Local review before the PR

Full-diff local review is where issues die cheaply: a local round costs
seconds; a remote review cycle costs minutes to hours. The review sequence —
per-mission review, the full-diff pass, agent selection, and the dismissal
documentation standard — is owned by [PR and Review](pr-review.md). Every
finding is fixed in this PR; opening a PR with unresolved local findings is
a procedural violation.

### The verification gate

`make check` passing means the code compiles and the tests pass. It does not
mean the feature works. Before any PR opens, the feature is driven through
its real entry point — the installed artifact, any long-running process
restarted so the running code is the just-built code — with the expected
outcome written down first, then compared against actual output
([PR and Review](pr-review.md) owns the mechanics and what "installed"
means per project type).

Verification is machine work by default: a QA agent drives the real product and
certifies it. The **human-judged exception** is the narrow part no introspection
API and no QA agent can attest — audio that sounded right, pixels that rendered,
a message a human must confirm was delivered. For that part the operator
confirms observed behavior, never reviews code (§3); each repo's
`docs/WORKFLOW.md` names which part is human-judged. It is a gap to close as
verification tooling improves, not the default path. Docs-only changes are
verified by a lint pass and a read-through.

### Remote review and merge

Remote review (Qodo) is an automated second opinion on
already-clean code, at most two rounds — sequencing, dismissal rules, and the
round-2 trigger are owned by [PR and Review](pr-review.md). The `merge_gate` predicate above
is the whole merge decision: when it returns true, merge — do not ask, do
not wait for one more empty round.

### Mission records in the diff

A PR carries the records of the missions that built it: contract, results,
delegations and corrections. Committing them is the leader's step, taken every
time without being asked. [Git](git.md) §7 owns the commands, the merge body
and the recovery when a pull or a publish refuses.

- **List the missions.** The PR description names every mission id of the unit.
- **Before the push that opens the PR**, publish every mission of the unit as
  the branch's last commit. The records are then part of what is reviewed.
- **On every later push**, publish again in the same push. This covers fixes,
  merges of `main` and missions closed since.
- **Stale records are a finding** ([PR and Review](pr-review.md), Terms), so
  the merge gate does not pass while a record is missing or out of date. Never
  collect records for a later catch-up PR.
- **Nothing to publish** when the PR had no mission at all (T4 work) or the repo
  does not commit `.punt-labs/ethos/enabled`.

### Documentation in the diff

A PR that changes user-facing behavior updates its docs in the same diff —
the entry is part of what gets reviewed, never added retroactively on main.

- **CHANGELOG.** Projects that maintain a CHANGELOG follow
  [Keep a Changelog](https://keepachangelog.com/) format, with bracketed
  version headings (`## [Unreleased]`, `## [X.Y.Z] - YYYY-MM-DD`) — release
  tooling parses the brackets. Entries go under `## [Unreleased]`, grouped
  as Added, Changed, Fixed, Removed (omit empty groups). Internal-only
  changes (CI config, dev tooling, test-only) do not get entries.
- **DESIGN.md.** Use `DESIGN.md` at the repo root. Write an ADR entry when a
  decision is non-obvious, has rejected alternatives worth recording, or
  would confuse a future reader. Consult the log before **any** design
  proposal — a design mission, a design review, and a naming, UX, or
  architecture suggestion the leader makes directly to the operator alike —
  not only before changing settled architecture. Look up by topic, not by
  number, across every decision log:
  `grep -inE '^(## ([A-Z]+-)?[0-9]+|\*\*Topic:\*\*).*<topic>' DESIGN*.md` (concern-specific
  logs such as `DESIGN-INSTALLER.md` carry their own prefix, and some, such as langlearn's, number entries
  bare, `## 0001`; the pattern matches headings and `**Topic:**` fields). Read every
  matching entry in full; if the topic word finds nothing, scan the full
  heading list (`grep -nE '^## ([A-Z]+-)?[0-9]+' DESIGN*.md`) before
  concluding the log is silent. Cite the ADRs consulted in the proposal; a proposal on a topic the
  log covers that cites none has skipped the step and is returned. Do not
  revisit a settled decision without new evidence. See
  [Design Decision Log](../patterns/design-decision-log.md) for the full
  pattern.

  **A design mission always produces a `DESIGN.md` ADR entry.** A design
  mission (per §6 The Mission Loop) exists precisely for the non-obvious
  cases the paragraph above describes — that is the mission's trigger.
  Ratification of a design mission's output therefore always produces
  two artifacts: the design doc (the record of the decision, the
  alternatives, and the reasoning) *and* the ADR entry in `DESIGN.md`
  (the log entry a future reader finds by grep). Draft the proposed
  ADR text at the end of the design doc so the leader can paste it at
  merge time; a design mission that closes without a `DESIGN.md`
  entry has left the log incomplete.

### The merge recap

After merging a PR, send a recap email via beadle to the operator's
configured recap address (the org-level `CLAUDE.md` names the current
recipient) — every merge, unprompted.

- **Subject**: `[repo-name] PR #N merged: <title>`
- **Required**: issue ID, PR link, 1-paragraph summary of what changed, why,
  and how it left the system better
- **Include when relevant**: design decisions made, test coverage notes,
  follow-up work created

---

## 6. Level 3 — The Mission Loop

One iteration is one delegated mission: a single piece of design,
implementation, test, or review work executed by a specialist sub-agent
under an ethos mission contract. A stage's mission starts when each stage it
depends on, or that stage's successor (§2), has closed with verdict `pass`
and its work is committed on the unit's branch. A successor is the mission
dispatched to replace a failed or abandoned stage; it carries the run's
pipeline id and that stage's `depends_on`. The seeded pipelines are straight chains, so a unit's stages
run one after another; parallel work comes from running several units at
once, each in its own worktree.

The mission loop is a do-while: the work runs at least once, and the
review-and-fix cycle repeats until a round comes back clean.

```text
function mission_loop(mission):
    contract = write_contract(mission)   # problem, invariants, quality bar,
                                         #   commit discipline — never a
                                         #   write-set for design work
    dispatch(contract)                   # the contract already written by
                                         #   instantiate or mission dispatch,
                                         #   + a background spawn of a fresh
                                         #   worker each round; verify the
                                         #   worker runs
    do:
        worker designs / codes / tests   # tests lead; TDD for bug fixes
        worker commits locally           # each commit passes make check
        result   = worker submits
        findings = evaluator review      # a DISTINCT specialist
                 + leader verification   # run the change; review agents on
                                         #   the mission diff
        if findings: reflect(findings)   # another round, same mission
    while findings remain
    close(mission)
```

Entry and exit for one mission iteration:

```text
EnterMission ≙ [ LoopState; m : MISSION |
  contracted(m)                           -- problem, invariants, quality bar,
                                          --   commit-per-step discipline
  ∧ workerRunning(m)                      -- dispatch is two operations; a
                                          --   contract alone is orphaned work
  ∧ soleWriter(m)                         -- one writer per worktree; a second
                                          --   concurrent writer gets its own
                                          --   git worktree
  ∧ (∀ d : dependsOn(m) • satisfied(d))  -- each earlier stage, or its
                                          --   successor, closed with pass,
                                          --   its work on the unit's branch
  ∧ (afterDesign(m) ⇒ designReviewed(unitOf(m)))
                                          -- the leader's review (§7)
  ∧ (afterDesign(m) ∧ issuesRaised(unitOf(m))
       ⇒ designRatified(unitOf(m)))      -- the operator has ruled on every
                                          --   issue the review sent, for any
                                          --   unit, architectural or not
  ∧ (formalClass(m) ⇒ modelChecked(m)) ]  -- each repo's WORKFLOW.md names the
                                          --   classes that require a model
                                          --   check before implementation (§7)

ExitMission ≙ [ Δ LoopState; m : MISSION |
  verdict(m) = pass                       -- from an evaluator ≠ worker
  ∧ findings(m) = ∅                       -- the do-while ran dry
  ∧ (∀ c : commitsOf(m) • checkGreen(c))  -- every commit passed make check
  ∧ testCount′ ≥ testCount                -- coverage never decreases
  ∧ missionClosed(m) ]
```

### Missions: typed delegation

Prose delegation fails in two known ways: the worker drifts (touches files
outside the intent, revises its own success criteria mid-round), and the
decision context evaporates (nobody can later answer why approach A beat
approach B). A **mission contract** fixes both. It is a typed YAML document
that declares, before any work starts:

- **leader**, **worker**, and **evaluator** — the evaluator's definition is
  content-hash-pinned at creation so review criteria cannot drift
  mid-mission
- **write set** — the files the worker may modify; the store refuses
  overlapping write sets between open missions, except between missions that
  carry the same pipeline id. Stages of one run share that id, so they skip
  the check. The leader runs them in `depends_on` order; Ethos does not
  enforce that order. The store also rejects self-review: an evaluator that
  is also the worker, or that shares the worker's role on a team
- **success criteria** — testable statements, verified before close
- **budget** — a bounded number of rounds, with a reflection recorded
  between rounds
- **results and reflections** — append-only artifacts that survive the
  session

The contract schema, archetype constraints, and validation rules are defined
in the ethos documentation — reference them, do not restate them:

- [Archetypes and Pipelines Guide](https://github.com/punt-labs/ethos/blob/main/docs/archetypes-and-pipelines.md)
  — contract fields, built-in archetypes, pipeline templates, worked examples
- [Audited Delegation](https://github.com/punt-labs/ethos/blob/main/docs/audited-delegation.md)
  — Tier A (ad-hoc) vs Tier B (contract-bound) spawns, audit records
- The ethos MCP tools — `pipeline` (list, show, instantiate) and `mission`
  (dispatch, create, show, list, result, reflect, advance, close and more). Agents use
  these first; the ethos MCP server's instructions say when.
- `ethos mission --help` — the CLI fallback (create, dispatch, claim, show,
  log, results, reflect, advance, close, pipeline)

### When a mission is required

A mission contract is **required** whenever code or normative-document work
is delegated to a worker at tiers T1–T3 (§4) — that is, any delegated change
that touches multiple files, alters user-facing behavior or a public
contract, or amends a standard consumed by other repos.

A mission is **not required** for:

- T4 changes — no issue, no mission; the commit is the record
- Review-cycle fix rounds — findings from local review agents or the remote
  reviewer (Qodo) may be fixed by a bare `Agent()` spawn without
  a mission contract. The finding is the spec and the write set is obvious,
  so a contract adds nothing. Spawn the domain specialist, not a generic
  shell — a Python finding goes to the Python worker. The leader reviews the
  finding before delegating, which collapses (not skips) the design step.
  Bare spawns are still audit-tagged by ethos (Tier A audited delegation)
  but carry no write-set enforcement or evaluator. This is the one
  delegation that is not a mission. The exception is for *mechanical*
  fixes only: a fix that changes a design — new classes, moved
  responsibilities, resolving a quality-ratchet regression — is a mission
  with an evaluator, whatever review raised it. A bare spawn has nothing
  checking it before its report reaches the leader. A ratchet session
  (below) is the one exception: there the leader makes the change itself.

A leader **may** still wrap either case in a mission when the audit surface
is worth the ceremony (e.g. a T4 change to release mechanics).

### Per-repo instantiation

Each repo's `CLAUDE.md` (or its `docs/WORKFLOW.md`) must carry a
worker/evaluator table mapping the repo's task types to identity handles —
the local instantiation of the mission harness. Example rows from punt-kit:

| Task type | Worker | Evaluator |
|-----------|--------|-----------|
| Standards doc authoring (`standards/*.md`) | `mdm` | `rop` |
| Python implementation (`punt` CLI) | `rmh` | `gvr` |

Within each row the worker and evaluator must be distinct handles, and the
leader is never the evaluator. Ethos enforces this at contract creation; the
table makes the assignment predictable before a contract exists.

### Who does what

The leader runs the workflow; the specialists produce the work. The boundary
is strict in both directions.

**The leader owns the workflow.** The backlog, the mission contract,
dispatch, monitoring, the local review agents (run on each mission's diff
and on the full diff), the verification, and every git and GitHub operation:
creating branches, publishing mission records, pushing, opening the PR, driving
remote review, resolving threads, merging, and closing out. The leader does not
write production code, with one exception: a ratchet session, one the oo-ratchet improve
guide drives (`oo-ratchet goal guide`, run as `/oo-ratchet:improve`). There
the leader writes each change, because the ratchet's output after each
change decides the next one and that loop does not survive a handoff
([PY-RF-1](../lang-rules/python/python-refactoring-protocol.md#py-rf-1-the-refactoring-loop)).
The guide stands in for the evaluator only for the keep-or-revert decision on
each change: it applies its own rules (`oo-ratchet goal guide`, step 4), and
`make check` must pass. A ratchet session never blesses a baseline
(`oo-ratchet oo rebaseline`) or decides a ratchet regression on its own; those
go to an agent or operator other than the one that wrote the change. The
branch still goes through local review and PR review. A
design fix for a ratchet regression made outside such a session is a
mission with an evaluator, and a worker meeting the must-improve obligation
inside its own implementation mission is not a ratchet session.

**The worker owns the work.** The thinking and the code inside its mission —
the design decisions its contract leaves open, the tests, the
implementation, and local commits on the current branch, inside its write
set, on its own timeline. A worker never creates branches, never pushes,
never opens PRs, never commits mission records, and never touches review
threads — a worker that finishes its write set reports a result; it does not ship. Putting workflow
operations into a worker's prompt is a contract defect.

**The evaluator** — always a different specialist from the worker, per the
repo's table — reviews the worker's result inside the mission before the
leader accepts it.

### The contract

The leader writes the mission contract: the problem, the invariants, the
quality bar, and the commit discipline. A design mission's contract never
prescribes a write-set — the specialist decides what to create, split, or
extract. The design brief must answer:

1. What this mission changes
2. How it leaves the system better — structural improvement, not just
   feature delivery: coupling, cohesion, naming, module boundaries
3. What approach was chosen and why

If the design reveals a non-obvious decision with rejected alternatives
worth recording, write a `DESIGN.md` ADR entry (§5). The commit message is
sufficient for most changes.

Every implementation mission must include commit-per-step in its success
criteria. Workers that accumulate uncommitted changes across many files are
a session-timeout liability — if the worker terminates mid-edit, the leader
must either commit by proxy or lose the work. Required criterion text:

> Commit incrementally — one commit per logical step (file group, single
> concern, or single PR-equivalent slice). Each commit must pass
> `make check`. Do not accumulate more than 30 minutes of uncommitted
> changes.

**The standing worker contract.** Every implementation mission carries one
standing contract verbatim; the leader never paraphrases it per round,
because guardrails rewritten from memory drift and a worker reads a missing
rule as permission. A repo with a `docs/WORKFLOW.md` keeps the contract
there; a repo without one carries the reference block below verbatim in its
mission contracts. Either way it must state:

- **The goal as design, metrics as signals.** The goal is stated as
  responsibilities (which object owns what, who depends on what). Quality
  ratchet numbers are signals of that design, never targets; no contract
  sets a numeric target for a ratchet metric. A change that moves a number
  without improving responsibilities is rejected even when the gate passes.
- **The forbidden operations.** Writing ratchet baseline or audit files by
  any means but the repo's update targets; any baseline bless (a leader-only
  act); restoring files from git; destructive git; pushing or touching a PR.
- **Stop on regression.** On any ratchet regression the worker stops and
  reports the design and the numbers; it does not extract to move the
  number, bless, or commit.
- **Evidence, not claims.** The worker saves the full gate output to a file
  and cites it. The evaluator and the leader re-run the gate; a report that
  disagrees with their run rejects the work.

Reference block, to be carried verbatim (a repo may rename the make
targets and ratchet files to its own):

> **Goal.** Good design, stated as responsibilities: which unit (type,
> module, or package) owns what, who depends on what. The language
> standard (`standards/<lang>.md`) says what good design means in that
> language. The ratchet numbers are *signals* of that design, never
> targets. A change that moves a number without improving responsibilities
> — a grab-bag unit, a bundle of collaborators handed out for callers to
> reach through, a second facade forwarding to the first — is rejected even
> when the gate goes green.
>
> **Forbidden.** Writing the ratchet baseline or audit files by any means
> other than the repo's update targets (`make update-oo`,
> `make update-coupling`). Blessing a baseline (`oo-ratchet oo rebaseline --file`) at all;
> it is the leader's act alone. Restoring any file from git
> (`git show REV:path > path`, `checkout --`, `restore`, `reset`, `stash`),
> `rm`, `clean`, or switching branches. Pushing, or touching a PR. Piping a
> gate through `head`, `tail`, or `grep`.
>
> **On any ratchet regression: stop.** Do not extract a class to move the
> number, do not bless, do not commit. Report the design and the numbers to
> the leader, who decides.
>
> **Evidence, not claims.** Run `make check` with output saved to a file
> under `.tmp/`; cite the file and its final summary line. Commit only after
> that file shows exit 0. The evaluator and the leader re-run it; a report
> that disagrees with their run rejects the work.

### Dispatch is two operations

Instantiating a pipeline, `mission` dispatch, and their CLI equivalents
(`ethos mission pipeline instantiate`, `dispatch`, `create`) only write
contracts. Each worker is spawned by a separate
`Agent(subagent_type=<worker>, run_in_background=true)` call. After every
dispatch, verify the worker is actually running before considering the
mission active. Forgetting the spawn leaves the contract orphaned — nothing
happens, and nobody notices until the round budget is audited.

### Execution: tests lead

Write the failing test first, then the code that makes it pass — a bug fix
starts from a failing test that reproduces the defect, and the fix is done
when it passes. Tests and code land in the same commit. If writing the test
first is impractical, write the code first and the test immediately after —
the same-commit rule still holds. The test count never goes down.
Proportionality (what deserves how much testing) is owned by
[Agent Engineering](agent-engineering.md) §10.

If a worker hits a decision point mid-implementation, it stops and surfaces
the decision. Implementation does not resume until the design question is
answered — by the leader, or by the operator when the gate in §7 applies.

### Monitoring a running mission

Judge worker progress by the filesystem, never by commits. A worker editing
files is working, even with zero commits — analysis and reading are
invisible; the absence of a commit is not a stall and never a reason to
intervene, commit by proxy, or kill the agent. Only a genuine filesystem
stall (no edits changing over a long window) with an unresponsive worker
justifies a status message and, as a last resort, taking over.

---

## 7. Gates

The loops pass through gates at their handoffs. One is mechanical and binds
every commit at every level; the rest are where the human decides. The
operator's rulings are not advisory — work does not proceed past a gate
until the ruling exists.

### Quality gates bind every commit

`make check` is the quality-gate entry point and must pass before every
commit — not before the PR, before each commit, at every level of the loops:
the worker's commits inside a mission, the leader's fix commits on an open
PR. A commit that fails `make check` is a broken commit. The
[Makefile standard](makefile.md) owns what `check` composes per project
type.

Zero violations, zero errors, all tests green. When gates fail, fix the
issue — do not commit with known failures, and do not skip gates with
`--no-verify` or equivalent.

Suppressions (`# noqa`, `# type: ignore`, `xfail`, lint disables) are not an
authorized way to make gates pass. A suppression is permitted only when a
standard explicitly pre-authorizes its class, or the operator approves the
specific instance. The volume of errors does not change this rule — every
error is fixed or escalated, never suppressed autonomously.

### The design → implementation gate

Between a design stage closing and the next stage's worker spawning, for
every unit, the leader **must** review the design for substantive issues and escalate
them to the operator. A **substantive issue** is anything that deviates from
the operator's stated structure or goals, introduces a layering violation,
breaks a documented invariant, creates a naming conflict, or would cost more
to fix in implementation than in the design.

Required pattern:

1. Read the merged design end-to-end. Cite file:line for each issue found.
2. For each issue, write a concrete "recommend X" alternative.
3. Present to the operator with an explicit ask per issue: "Decision needed
   on each before implementation dispatches."
4. Wait for the operator's ruling. This holds for every unit whose design
   review sent issues, architectural or not (`issuesRaised ⇒
   designRatified` in EnterMission, §6). Do not spawn the next stage's
   worker, create branches, or write code in the interim. For an
   architectural unit, do not create the implementation contract either:
   its stages are dispatched after the ruling, with write sets from the
   design (§5).
5. If the operator says "proceed as designed," that is ratification —
   spawn the next stage's worker, or dispatch it for an architectural unit.
6. If the operator wants amendments, amend the design first. For an
   architectural unit, then dispatch the later stages against the amended
   design. For an instantiated unit, the later stages' missions already
   exist and no worker has spawned on them. Abandon each one the ruling
   changes (`mission abandon`), then dispatch its successor (§2) against the
   amended design, with the run's pipeline id and the abandoned stage's
   `depends_on`.

Forbidden patterns:

- Presenting issues without a recommendation per issue — a list of open
  questions hides the leader's judgment and gives the operator no clear ask.
- Dispatching implementation while a "should we discuss?" question is
  outstanding — the implementation builds on decisions the operator has not
  ratified.
- Treating discovery during implementation as equivalent to design-time
  resolution. Implementation discovery is expensive: each defect triggers an
  audit, an amendment, and a re-review cycle. Design-time resolution is one
  conversation.

### Formal models before code

Some defects are not fixable by writing another test. Each repo's
`docs/WORKFLOW.md` names its **formal classes** — typically stateful
protocols, concurrency and lock disciplines, and trust models — and a change
in a formal class is model-checked before the implementation mission
dispatches (the `formalClass(m) ⇒ modelChecked(m)` doorway in §6). One
trigger is org-wide: the moment the same class of defect surfaces across two
or more fix/review rounds, stop opening empirical rounds — formalize the
state machine and model-check it.

### Other operator gates

- **Verification** — a QA agent certifies observed behavior before the PR opens
  (§5); the operator confirms only the narrow human-judged part a machine cannot
  attest. Behavior, never a diff review (§3).
- **Destructive operations** (`git reset --hard`, force pushes, deletions,
  migrations) require operator consent before execution.
- **Release approval** — the PyPI deployment gate; owned by
  [Release Process](release-process.md).

---

## 8. Invariants

1. **Linear is the single funnel.** Every piece of work above T4 is a
   Linear issue — on team `PL`, carrying this repo's `repo:<name>` label —
   before it is anything else; external queues (GitHub issues, alerts) drain
   into it at intake (§4).
2. **A satisfied merge gate means merge now.** The gate is the only path to
   a merge, and nothing waits once it passes.
3. **Findings never wait.** Review feedback is handled the moment it
   arrives, not on the next poll tick and never in a follow-up PR.
4. **A push restarts CI, not review.** Local rounds run until clean (at most
   four fix rounds plus a verifying review) before the PR opens and before
   every fix push. PR rounds are at most two, and the second only after a
   High fix.
5. **Defects flow inward, scope flows outward.** A defect found while a PR
   is open is fixed in that PR. Only genuinely new lines of work become
   Linear issues.
6. **The operator gates designs, the human-judged part of verification, and
   direction — never diffs or sequencing.**
7. **Close-out is inside the loop.** The recap email, branch hygiene, and
   starting the next unit are steps of the loop, not afterthoughts.
8. **Mission records merge with the work.** The PR that merges a mission's work
   carries that mission's record. The operator never has to ask for it.

---

## 9. Cross-Project Integration

Integrations must be optional (the project works fully without the
dependency), graceful (falls back silently when absent), and one-way (A uses
B; B does not know about A).

When a change affects a package consumed by other projects:

1. Producer runs `make build` and notifies the consumer via biff
2. Consumer installs from the built wheel and runs `make check`
3. Both proceed with independent PRs

Cross-repo breaking changes additionally require explicit agreement from the
consuming repo's owner before either side merges.

---

## Related Standards

- [PR and Review](pr-review.md) — PR boundaries, review sequencing, installed semantics
- [Git](git.md) — git mechanics: branch check, no-rewrite rule, conflict resolution, post-merge cleanup, worktrees, submodules, ethos files and mission records
- [Agent Engineering](agent-engineering.md) — judgment defaults for AI coding agents
- [Makefile](makefile.md) — quality-gate composition
- [GitHub](github.md) — branch protection, CI, review-bot configuration
- [Release Process](release-process.md) — the release playbook
- [Archetypes and Pipelines Guide](https://github.com/punt-labs/ethos/blob/main/docs/archetypes-and-pipelines.md) — the mission harness reference
