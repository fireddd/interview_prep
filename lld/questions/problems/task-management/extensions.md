# Extensions — Task Management

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

Two things stay true throughout, and every extension leans on them. **`_LEGAL` is shape and the
board is policy** — the transition table says which moves exist, `TaskBoard.transition` says which
are allowed right now, and neither one ever moves into the other. And **an `Epic`'s status is
derived, never stored** — which means every new grouping you invent has to decide whether it is a
second tree (it usually isn't) or a set laid across the one that already exists.

## Extension 1 — Due dates, an overdue view, and earliest-deadline-first *(SDE-1)*

**Ask.** Tasks need deadlines. Add a due date, a way to ask "what is late", and a queue ordering
that works from deadlines instead of priority — without touching the core file.

**Requirements.**
1. Two new `TaskFilter` specifications (`ByDueBefore`, `IsOverdue`) that compose with the existing
   `&` and `~` combinators.
2. One new `WorkQueueStrategy` (`EarliestDueDateStrategy`) that `board.next_up(strategy=...)`
   accepts with no change to the board.
3. "Now" is injected, so overdue-ness is a pure function of (registry, clock) and time can pass in
   the demo without a single mutation to the board.

**Contract delta.** None. Purely additive: `TaskBoard`, `Task`, `TaskStatus` and `_LEGAL` are
untouched, and a board with no `DueDateRegistry` behaves exactly as before. Two rules get pinned
down because they are the ones people get wrong: a **terminal task is never overdue** (a shipped
task cannot be late and a cancelled one is nobody's problem), and an **undated task is not due
now** — it sorts *last* under EDD via a `+inf` sentinel rather than first, and asking for its
lateness raises rather than returning zero.

**Why this tier.** The solution already carved out `TaskFilter` and `WorkQueueStrategy` and said
out loud that the queue ordering "changes more often than anything else in a tracker". A deadline
is a new fact plus two predicates over it, so the whole extension is four small classes dropped
into seams that were built for exactly this. The one design call worth making is where the date
*lives*: `Task` has `__slots__`, so adding a field means editing the core — and a deadline is
scheduling metadata rather than part of what makes a task a task. It goes in a side table, which
is also how it would really arrive: a custom field somebody added later.

Solution: [`extension_1_due_dates.py`](extension_1_due_dates.py)

## Extension 2 — Sprints, capacity, and what a close actually does *(Senior)*

**Ask.** Add time-boxed sprints: commit tasks up to a point capacity, run the sprint, close it and
report velocity. Decide what happens to work that did not finish.

**Requirements.**
1. `PLANNING -> ACTIVE -> CLOSED`, with a closed sprint immutable.
2. Committed points never exceed capacity; a task belongs to at most one open sprint.
3. Committing a task whose open blocker is *outside* the sprint must have a defined answer.
4. `close(into=...)` returns a report: completed, cancelled, carried, dropped, velocity.

**Contract delta.** Additive. Four new refusals, all subclasses of the existing `TaskError`, so
existing `except TaskError` handlers keep working: `SprintStateError`, `SprintCapacityError`,
`ExternalBlockerError`, `DoubleCommitError`. `SprintBoard` emits `Activity` records through the
existing `TaskListener` interface, so one `ActivityLog` holds both worlds with no change to either
side. A board used without a `SprintBoard` has no sprint state at all.

**Why this tier.** The container is trivial; the value is in the four places sprint state collides
with invariants the core already enforces, and each collision has a wrong answer that looks fine.

*Epics.* An epic's status is derived from its children, so committing one would create a second,
contradictory source of truth about the same work. Only leaves are committable, which makes a
sprint a **cross-cutting set over the tree, not a second tree** — and lets `epic.progress()` and
sprint velocity disagree without either being wrong.

*Dependencies that leave the sprint.* Committing a task whose blocker is outside the sprint commits
work that provably cannot land inside it. Refusing by default is right; refusing *always* is not,
because teams really do commit optimistically. So it is a policy knob, and when it is on, the task
shows up in `at_risk()` — the difference between committing to it and committing to it by accident.

*Rollover is not a status change.* This is the one that bites. It is tempting to send carried work
back to `TODO`, and `_LEGAL` will not let you: `IN_REVIEW -> TODO` does not exist. That refusal is
telling you something true. "The sprint ended" is not a fact about whether the code is written.
Sprint membership and task status are orthogonal axes, and rollover only ever moves the first one.

*Velocity vs reopening.* `_LEGAL` permits `DONE -> IN_PROGRESS`. If velocity were derived live,
reopening a task in September would silently rewrite August's number — the demo reopens one task
and shows the live recompute drifting to 8pt against a recorded 3pt. Velocity is snapshotted at
close and never recomputed, because a closed sprint is history and history does not get edited.

Carry-over that does not fit the next sprint is **dropped back to the unplanned pool and named in
the report**, rather than quietly overflowing capacity. The report is the point: every committed
task is accounted for in exactly one bucket.

Solution: [`extension_2_sprints.py`](extension_2_sprints.py)

## Extension 3 — Several people edit one board at once *(Staff)*

**Ask.** Two people drag the same card at the same time. One retitles a task another just deleted.
Make the system stop destroying work — and be precise about which conflicts it resolves on its own
and which it must hand to a human.

**Requirements.**
1. Reads carry a version; writes carry the version their author was looking at.
2. Classify every write: applied, converged, merged, escalated, or refused by a board rule.
3. A losing write is never discarded — it is preserved verbatim until a person decides.
4. Deletion has to work when someone is mid-edit on the thing being deleted.
5. Deterministic, with no threads: stale reads are the entire phenomenon and they reproduce exactly.

**The tension.** `TaskBoard` holds one `RLock` and every mutator either succeeds or raises a
`TaskError` naming the rule it broke. That contract is *serializable* — no interleaving corrupts
the board — but it is not *intent-preserving*, because it has no notion of when the caller last
looked. Two people drag the same card out of `TODO` and both calls are individually correct; the
second silently overwrites the first, and `_LEGAL`, the dependency graph and the WIP check all stay
quiet, because nothing was violated. Mutual exclusion was never the problem being solved.

Fixing it honestly needs a third outcome the existing contract cannot express: *your change was not
applied, no rule was broken, and a human has to decide*. That is neither the success path nor a
`TaskError`. Putting it inside `TaskBoard` means a `base_version` parameter on every mutator and a
return value every caller must branch on — a tax paid by every single-user script that has no
concurrency at all. Sprinkling `base_version` over only the methods that "need" it would be worse
than either extreme, since the safety would then depend on which door you came through.

**The resolution.** The core stays a single-writer, exception-based service; the concurrency
contract lives in a `CollaborativeBoard` façade. It owns versions, the conflict inbox and archival,
and it calls the ordinary `TaskBoard` mutators for every accepted change — so `_LEGAL`, the
dependency rules and the WIP limit still fire, *including* when a human resolves a conflict as
`APPLY_MINE`, which is precisely when you most want them to. The demo shows both: a quarantined
`TODO -> BACKLOG` replayed against a board that has since moved to `IN_PROGRESS` comes back
`REFUSED` by the transition table, and a WIP violation through the façade is reported as `REFUSED`
rather than as a conflict, because nobody's work was lost — the move was simply illegal.

The admitted cost is two doors into one board: call `board.transition` directly and you bypass the
versioning entirely. That is a real weakness, and the right one to accept. The alternative makes
the common case pay for the rare one, and the boundary is at least honest — one object is the
collaborative contract, the other is the single-writer core it is built on.

**What gets resolved automatically, and why.** The classification is the actual deliverable:

- **CONVERGED** — identical intent. Both dragged the card to the same column; the second write is a
  no-op and does not even bump the version. Nothing is lost, so nobody is interrupted.
- **MERGED, disjoint fields** — one changed the assignee, the other a label, both from the same
  stale read. No contention, both survive.
- **MERGED, commutative field** — labels are a grow-only set, so union is order-independent. The
  core already made this choice: `TaskBoard.label()` adds and never removes.
- **ESCALATED, same field / different values** — status, assignee, title. **First writer wins the
  board** and the late value is quarantined intact. That inversion is the whole fix: the bug is
  last-write-wins silently destroying work, so the resolution is first-write-wins with the loser
  kept. Prose is never three-way merged — guessing at text is how you produce a sentence neither
  author wrote.
- **ESCALATED, edit vs archive, in both directions** — there is no merge between "this is gone" and
  "here is my new title for it". Which is also why **deletion becomes archival**: you cannot merge
  an edit with something that no longer exists, so nothing is ever hard-deleted, `APPLY_MINE` on an
  edit-of-archived restores the task before replaying, and archiving over someone's fresh edit
  waits for a human instead of winning by arriving second.
- **REFUSED** — the write was current and the board's own rules rejected it. Not a conflict; a
  `TaskError`, reported as one, with no version bump.

Solution: [`extension_3_concurrent_edits.py`](extension_3_concurrent_edits.py)
