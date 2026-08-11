# Task Management

> Tickets that move through a real status machine, nest into epics that compute their own progress,
> and block each other through a graph that refuses to become cyclic.

**Archetype:** Workflow / State Machine · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/task-management)

## Problem

Build the core of a work tracker — Jira, Linear, Asana, pick one. A task has a title, an assignee,
a priority, an estimate, some labels, and a status that moves through a defined lifecycle. Tasks
nest: an epic contains subtasks, and a subtask can itself contain more. Tasks depend on each other:
the payments API blocks the checkout UI, and starting the UI before the API is done is not a
scheduling preference, it is a mistake the system should refuse. Everything that happens gets
recorded, because "who moved this to done and when" is the question every retro starts with.

Three things make this more than CRUD. The first is that status is a state machine, not a string.
BACKLOG to DONE in one hop should be impossible; DONE back to IN_PROGRESS should be possible,
because reopening tickets is real. If the legal moves are scattered across the methods that perform
them, nobody can answer "what can this ticket do next" without reading the whole service.

The second is the nesting, which is where the Composite pattern earns its keep. An epic's progress,
its total effort and its set of assignees are all rollups over its subtree. If the epic stores its
own status you now have two sources of truth and a nightly job to reconcile them. If it derives its
status, closing the last subtask closes the epic and there is nothing to reconcile.

The third is the dependency graph. It has to be a DAG, and the only useful moment to enforce that
is when the edge is added — once A blocks B blocks C blocks A exists in the data, nothing in the
cycle can ever start and there is no correct automatic repair. Enforcing it on insert means a
reachability check on every edge, which also gives you the error message that tells the user which
path they just closed.

## Requirements

### Functional

1. Create tasks and epics with title, priority, estimate, assignee and labels; nest either under an
   epic to any depth.
2. Move a task between statuses through an explicit transition table; reject illegal moves with an
   error naming both states.
3. Derive an epic's status, effort, completed effort and assignee set from its subtree rather than
   storing them.
4. Declare that one task blocks another; reject any edge that would close a cycle, and report the
   path that would have been created.
5. Refuse to start a task with open blockers, and automatically return a blocked task to TODO when
   its last blocker completes.
6. Enforce a per-assignee work-in-progress limit and an assignee-required-to-start rule, both as
   configurable policy.
7. Query tasks by composable predicates over assignee, label, status and priority.
8. Order the startable set through a pluggable strategy, with at least priority-first,
   shortest-job-first and unblocks-the-most-work implementations.
9. Record every state change, assignment and label as an immutable activity entry, indexed by task.

### Non-functional

One `RLock` guards the board, because the interesting operations span the registry, the dependency
graph and several tasks at once — completing a task mutates its status *and* unblocks its
dependents, and a reader must never observe half of that. Timestamps come from an injected clock so
the activity log is deterministic in the demo. The activity log is append-only; nothing in the API
can rewrite history.

### Out of scope

Persistence, sprints and boards-as-first-class-objects, time tracking and burndown charts,
comments and attachments, permissions and visibility rules, full-text search, and notification
delivery (the `Notifier` collects what would be sent and stops there). Recurring tasks. Custom
per-project workflows, which would turn `_LEGAL` from a module constant into a configurable object.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `TaskComponent` | Composite interface: effort, completed effort, status, and a depth-first walk. |
| `Task` | The leaf. Owns a stored status and the only method that mutates it. |
| `Epic` | The branch. Holds children and derives its status and rollups from them. |
| `TaskStatus` | The closed set of statuses, with `_LEGAL` declaring the permitted moves. |
| `Priority` | Ordered `IntEnum`, because sorting a backlog is the most common operation. |
| `DependencyGraph` | Blocker edges, cycle rejection on insert, and a topological ordering. |
| `TaskBoard` | The service: registry, tree roots, graph, policy, lock and observers. |
| `BoardPolicy` | WIP limit, auto-block-on-dependency and assignee-required, in one place. |
| `Activity` | One immutable line of history: when, who, which task, what verb, what detail. |
| `TaskListener` | Observer interface over activity. |
| `ActivityLog` | Append-only history, indexed by task. |
| `Notifier` | Subscribes to the same stream but only forwards what would interrupt a human. |
| `TaskFilter` | Specification interface with `&` and `~` combinators. |
| `ByAssignee` / `ByLabel` / `ByStatus` / `ByMinPriority` | The leaf specifications. |
| `WorkQueueStrategy` | Strategy interface for ordering the startable set. |
| `PriorityFirstStrategy` | Highest priority, then oldest. |
| `ShortestJobFirstStrategy` | Smallest estimate first; maximises throughput. |
| `UnblockingFirstStrategy` | Prefers work that frees the most downstream tasks. |
| `FakeClock` | Monotonic tick, so every activity timestamp in the demo is fixed. |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

`TaskBoard` is the service. `Task`, `Epic`, `TaskStatus`, `Priority` and `Activity` cross the
boundary as values you read. The filter and work-queue objects you pass in are yours to compose.

### `create_task(title, ...) -> Task` / `create_epic(title, ...) -> Epic`
- **Guarantees** an id, and that passing `parent=` nests the new node under an existing epic to any
  depth.
- **Raises** `UnknownTaskError` for an unknown parent; `CompositionError` if the nesting would make
  a node its own ancestor or move a node that already has a parent.

### `transition(task_id, target, *, actor='system') -> TaskStatus`
**The single mutating path for status.** Returns the previous status.

- **Guarantees** two separate layers of refusal, and they raise differently on purpose. The
  *shape* of the move is checked against the lifecycle table — BACKLOG straight to DONE does not
  exist — and raises `IllegalTransitionError` naming both states. The *contextual* rules are
  checked on top of that and raise their own types.
- **Raises** `DependencyNotMetError` listing the open blockers when you try to start blocked work;
  `WipLimitExceededError` naming the assignee's current in-progress tickets; `TaskError` if the
  board requires an assignee before starting and there is none.
- **Guarantees** DONE is not a dead end: reopening is a legal move, and the activity entry says
  "reopened" rather than "moved".
- **Guarantees** that completing a task and sweeping its dependents happen in **one** critical
  section. Two threads completing two different blockers of the same task can never both conclude
  "there is still one blocker open" and leave it BLOCKED with nothing blocking it.
- **Guarantees** an illegal or refused transition changes nothing — no status write, no activity
  entry, no dependent sweep.

### `add_dependency(blocker, blocked, *, actor='system') -> None`
- **Guarantees** the cycle check happens **here, at insert**, not later when a queue is computed.
  An accepted edge can never have closed a cycle.
- **Raises** `CircularDependencyError` naming the path that would have been created — which is the
  only version of this message that helps the user decide which edge to drop. Detecting cycles at
  scheduling time instead means the invalid state exists in the data with no correct automatic
  repair.
- **Guarantees** (under the default policy) that adding a blocker to open work moves it to BLOCKED
  automatically, and that clearing the last blocker moves it back to TODO. Blocked-ness is a derived
  fact, not a human judgement — but this is opinionated enough to be a policy flag, because some
  teams want blocked to mean "a person said so".

### Epic rollups
- **Guarantees** an epic's status, effort, completed effort and assignee set are **derived from its
  subtree on every read**, never stored. "Close the epic" is therefore not an operation at all: it
  happens when the last child closes, and reopening a subtask reopens the epic.
- **Guarantees nothing about snapshot consistency.** A rollup walked while another thread is
  transitioning a child can mix before and after. Fine for a UI; wrong for a report, which should
  either take the board lock around the walk or be computed from the activity log.

### `find(spec) -> list[Task]`
Composable predicates over assignee, label, status and priority, combined with `&` and `~`.
**Guarantees** a pure read that mutates nothing. The result is a snapshot list, not a live view.

### `startable(assignee=None)` / `next_up(assignee=None, strategy=None)` / `suggested_order()`
- `startable` is the set with no open blockers. **Guarantees nothing about whether starting one
  will succeed** — the WIP limit and the assignee rule are enforced by `transition`, not here, so
  this is a suggestion and the check-then-act race is real.
- `next_up` orders that set through a strategy. **Guarantees** the board's own strategy is used
  unless you pass one, and that the three shipped strategies genuinely disagree — "what should I
  work on next" is a product opinion, not a `sorted(key=...)`.
- `suggested_order()` is a topological ordering over the dependency graph.

### Activity log
- **Guarantees append-only.** Every status change, assignment and label is one immutable entry with
  when, who, which task, what verb and what detail. Nothing in the API can rewrite it, which is why
  it is the right source for a report.
- **Guarantees nothing about retention.** It grows without bound and is never compacted.

### Listeners
A listener sees every activity. **Guarantees** it cannot influence the outcome. Note the cost:
callbacks run **inside the board lock**, so a subscriber doing real notification delivery stalls
every mutation on the board.

### Read-only views
`node(id)`, `task(id)`, `all_tasks()`, `open_blockers(id)`, `downstream_count(id)`. `node` returns
the live object, not a copy. `downstream_count` walks the graph on every call, which is why sorting
by it is superlinear.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — a task dict with a status field

Tasks live in a registry keyed by id, `status` is a field you assign, and an epic stores its own
status beside its children's ids.

**What breaks.** A dropdown moves a ticket from BACKLOG straight to DONE, skipping review, and
there is nowhere to forbid it because every write is an assignment. An epic whose last child just
closed still reads IN_PROGRESS until a human closes it by hand.

### V2 — a transition table and derived rollups

`TaskStatus` closes, `_LEGAL` declares every permitted move in one place, and `transition` becomes
the only mutating path. `Epic.status()` is computed from its children on every read.

**What breaks.** Legality is only about *shape*. T-9 is blocked by T-4, and TODO -> IN_PROGRESS is
a legal shape, so T-9 starts anyway. A blockers list on the task catches nothing either: A blocks
B blocks C blocks A goes in unnoticed and the queue simply comes back empty.

### V3 — a dependency graph and contextual refusals

`DependencyGraph` rejects a cycle at insert and names the path it would have created; `transition`
layers `DependencyNotMetError` and `WipLimitExceededError` on top of the table; completing a task
sweeps its dependents back to TODO.

**What breaks.** Two threads complete T-4 and T-5, both blockers of T-9. Each writes DONE, then
each reads the other as still open, and T-9 stays BLOCKED with nothing blocking it. The write and
the sweep have to be one critical section.

### V4 — one lock, with policy and strategy pulled out

Shipped: an `RLock` spans the status write and the sweep; `BoardPolicy` holds the WIP limit and the
auto-block flag; `TaskFilter` composes queries with `&` and `~`; `WorkQueueStrategy` answers "what
next" three genuinely disagreeing ways.

**What it costs.** Listeners run inside the board lock, so a slow subscriber stalls every mutation,
and rollups are not snapshot-consistent. `startable` skips the WIP check deliberately, so the
check-then-act race is real and `transition` is the only authority. Per-project workflows would
make `_LEGAL` configurable rather than a constant — name that; do not build it unprompted.

## Design patterns

**Composite** is `TaskComponent` with `Task` as leaf and `Epic` as branch. The three rollup
questions — how much work is here, how much is finished, who is involved — are each one recursive
method rather than a type check at every call site. The important design choice inside it is that
`Epic.status()` is computed from its children every time it is asked. That makes "close the epic"
not an operation at all: it happens when the last child closes, and the demo asserts exactly that,
then reopens a subtask and watches the epic reopen with it.

**State machine**, expressed as the `_LEGAL` table and `Task.transition`, which is the only method
that writes a status. Legality and policy are deliberately separated: `_LEGAL` says which shapes of
move exist, and `TaskBoard.transition` layers the contextual rules on top (no starting with open
blockers, no starting unassigned, no exceeding the WIP limit). Keeping them apart means the table
stays readable as a diagram, and it means an internal correction like auto-blocking can bypass
policy via `_force` while still being unable to make an illegal move.

**Strategy** is `WorkQueueStrategy`. "What should I work on next" is the single most opinionated
question in a tracker and the one whose answer changes most often, which is the textbook signal for
an interface rather than a `sorted(key=...)`. The three implementations genuinely disagree — the
demo asserts all three produce different orderings over the same startable set — and
`UnblockingFirstStrategy` needs graph information no individual has, which is the strongest
argument for making it pluggable at all.

**Observer** is `TaskListener`, with `ActivityLog` and `Notifier` subscribing to the same stream.
They exist separately because "record everything" and "interrupt a human" are different policies
owned by different people; the board emits one event and neither subscriber knows the other exists.
The interface has one method rather than one per verb, so a new event type does not break every
subscriber.

**Specification** is `TaskFilter` with `__and__` and `__invert__`. Two combinators plus four leaves
compose into any board view — `ByLabel("frontend") & ~ByStatus(DONE)` reads exactly as the filter
bar it represents — without the board growing a `find_by_label_and_not_status` method.

## Key decisions and trade-offs

I chose to derive an epic's status rather than store it. Storing it is faster and it lets a human
override the rollup, which is occasionally what people want. Deriving it makes drift impossible,
which is worth more: a stored epic status is wrong every time somebody closes a subtask through an
API that forgot to reconcile, and that bug is invisible until a report is wrong. I would flip if
epics grew to thousands of children, at which point I would cache the rollup and invalidate up the
parent chain on every child transition — the parent pointer is already there for it.

I chose to reject dependency cycles at insert time rather than detect them at scheduling time. The
check is a reachability walk on every edge, which is `O(V + E)` and utterly irrelevant at tracker
scale. The alternative — allow anything, detect cycles when computing the queue — means the invalid
state exists in the database, gets replicated, and has no correct automatic repair, because which
edge to drop is a product decision. Rejecting on insert also lets the error name the path that
would have closed, which is the only version of this message that helps the user.

I chose to auto-transition a task to BLOCKED when a dependency is added and back to TODO when the
last blocker clears, rather than leaving status purely manual. This is a real opinion: it means the
board moves tickets without a human asking. The justification is that BLOCKED-ness is a derived
fact, not a judgement — either there are open blockers or there are not — so making it manual
guarantees stale data. The escape hatch is `BoardPolicy.auto_block_on_dependency`, because some
teams treat blocked as a human annotation and would find this infuriating.

I chose to keep the WIP limit and the assignee-required rule in `BoardPolicy` on the board rather
than in the transition table. They are per-team configuration, not per-task shape, and putting them
in the table would mean the table no longer describes the ticket lifecycle. The cost is that
`TaskBoard.transition` is the second place status rules live, which is why the split is documented
in the method rather than left for the reader to infer.

I chose one lock for the whole board. Per-task locks would be finer, but every interesting
operation touches at least two tasks and the graph — completing a blocker unblocks its dependents —
so per-task locking would need an ordering discipline to avoid deadlock and would buy nothing at
the read volume a tracker sees. If this became a multi-tenant service I would shard the lock by
project, which is the natural boundary because dependencies rarely cross projects.

## Concurrency and failure modes

Shared mutable state is the task registry, each task's status and assignee, the epic children
lists, and the dependency graph. All of it is behind one `RLock`, re-entrant because `transition`
calls `_unblock_dependents`, which calls `_force`, which re-enters the emit path.

The race worth naming is complete-and-unblock. Without the lock, two threads completing two
different blockers of the same task can both observe "there is still one open blocker" and neither
unblocks it — a lost wakeup, and the task sits in BLOCKED forever with nothing blocking it. Holding
the lock across the status write *and* the dependent sweep makes that impossible. The same lock
makes the WIP check meaningful: without it, two concurrent starts both see one active task and both
succeed against a limit of two.

Reads are not snapshot-consistent. `Epic.status()` walks the subtree without the lock, so a
concurrent transition can produce a rollup that mixes before and after. For a UI that is fine; for
a report it is not, and the fix is to take the board lock around the rollup or to compute reports
from the activity log, which is immutable.

What still breaks. Listener callbacks run inside the lock, so a slow subscriber — anything doing
real notification delivery — stalls every mutation; the fix is to hand activities to a queue and
dispatch off-thread, at the cost of losing events on a crash. The activity log grows without bound
and is never compacted. `downstream_count` walks the graph on every comparison inside
`UnblockingFirstStrategy.order`, which makes that sort superlinear and would need memoising at real
scale. And nothing here is durable: there is no write-ahead log, so a crash loses the board and the
history together.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** One task is blocked by two others, and both blockers are completed at the same
> moment. Each completion asks "are there still open blockers?", each sees the other's blocker still
> open, and neither unblocks the task — which then sits in BLOCKED forever with nothing blocking it.
> The status write and the dependent sweep have to be one critical section, and no read may observe
> half of it.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Tasks carry status, priority, assignee and labels, and status is an enum with a defined lifecycle
  rather than a free string.
- Tasks nest under epics, and the tree can be walked.

### Senior — expected
- The legal moves live in one table that reads as a diagram, and there is exactly one method that
  writes a status.
- An epic derives its status and its rollups from its children rather than storing them, so closing
  the last subtask closes the epic and nothing can drift.
- Dependency cycles are rejected when the edge is added, with an error naming the path — because
  once the cycle exists in the data nothing in it can start and there is no correct auto-repair.
- Completing a blocker and unblocking its dependents happen together, under one lock, and the WIP
  check is inside the same critical section as the start it guards.

### Staff — differentiators
- Separates lifecycle *shape* from team *policy* — the transition table versus the WIP limit and
  the assignee rule — and can say why an internal correction may bypass policy but never legality.
- Points out that reads are not snapshot-consistent: an epic rollup walked during a transition
  mixes before and after, which is fine for a UI and wrong for a report.
- Names auto-blocking as an opinion the board is imposing, gives it an off switch, and can argue
  both sides — derived facts should not be manual, but some teams treat BLOCKED as a human
  annotation.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Storing the epic's status and updating it in the same method that updates the child. It works until
the second code path that closes a task, and then the epic is wrong in a way nobody notices for a
week.

Modelling subtasks as a `parent_id` column and reimplementing the tree walk at every call site. The
Composite exists so `effort()` is one method; a `parent_id` with ad-hoc recursion scattered around
gives you the same tree with none of the leverage, and every new rollup is a new recursive function.

Detecting dependency cycles lazily. Candidates often say "I'll run a cycle check before scheduling."
By then the bad edge is persisted, possibly replicated, and the user who created it has left. Cycle
prevention belongs on the write path.

Conflating BLOCKED with "has dependencies." A task with a dependency that is already DONE is not
blocked. `open_blockers` filters on the blocker's status precisely for this, and forgetting it
produces a board where nothing ever becomes startable.

Letting the status machine be implied by the methods that mutate it — `start()`, `review()`,
`close()` — each with its own guard. Every guard is a partial copy of the table, and they disagree
within a month. One table, one `transition`.

Forgetting that reopening is legal. Real teams reopen tickets, and a lifecycle where DONE is
absorbing forces people to clone tickets instead, which destroys the history that made the tracker
worth having.

## Follow-up questions

1. **How do you support per-project custom workflows?** Turn `_LEGAL` from a module constant into a
   `Workflow` object held by the project, with `can_move_to` delegating to it. Every task then
   carries a reference to the workflow it was created under, which is also what lets a workflow
   change without invalidating in-flight tickets.

2. **How do you compute an epic's progress cheaply when it has 10,000 subtasks?** Cache
   `(effort, completed_effort)` on each `Epic` and invalidate up the parent chain when a child
   transitions. The parent pointer already exists; the transition path is already single-writer
   under the lock, so the invalidation is safe.

3. **How would you add "this task is a duplicate of that one" or "relates to"?** Those are
   different edge types on the same graph. Generalise `DependencyGraph` to hold typed edges and
   apply the cycle check only to the ordering relation — "relates to" is symmetric and cycles in it
   are meaningless, not illegal.

4. **What is the right way to find the critical path through an epic?** Longest path over the
   blocker DAG restricted to that subtree, weighting nodes by estimate. `topological_order` is
   already there; the extension is a single relaxation pass over it, and it is the natural next
   `WorkQueueStrategy`.

5. **How do you make the activity log the source of truth?** Event-source the board: every mutation
   appends an event and state is a fold over the log. You get audit, undo and time travel for free
   and you pay with replay cost on load, which snapshots solve. This is a genuinely different design
   and worth naming as such rather than bolting on.

6. **Two people move the same task at once — what should happen?** Last write wins today because the
   lock serialises them. If that is unacceptable, add a version to `Task` and make `transition`
   take the expected version, so the second caller gets a conflict rather than silently overwriting.
   That is also what a REST API would need for `If-Match`.

7. **How would you handle a task blocked by something in another project?** The graph is already
   keyed by task id, so cross-project edges work; what breaks is locking, because the two projects
   are separate lock domains. Either promote the dependency check to a global lock ordering or
   accept eventual consistency and reconcile blocked-ness asynchronously.

8. **Why is `Notifier` a separate listener rather than a flag on the log?** Because the decision
   about what deserves a human's attention changes on a different schedule, and is owned by
   different people, than the decision about what to record. Separate classes let one change without
   redeploying the other's tests.

## Complexity

Task creation, assignment, labelling and status transition are `O(1)` apart from the checks each one
runs. `open_blockers` is `O(B)` in the number of direct blockers. Adding a dependency costs a
reachability walk, `O(V + E)`. Completing a task sweeps its direct dependents, `O(D)`. `Epic`
rollups — `effort`, `completed_effort`, `status`, `assignees` — are `O(N)` in the subtree, and are
recomputed on every call by design. `_check_wip` and `find` scan all tasks, `O(N)`; both would be
index lookups in a real system, and the assignee index is the first one to add. `topological_order`
is `O(V + E)`. `UnblockingFirstStrategy.order` is the worst thing here: `O(N log N)` comparisons
each costing a graph walk, so `O(N log N * (V + E))` unless `downstream_count` is memoised. Space is
`O(N)` for tasks plus `O(E)` for edges plus an unbounded activity log.

## Run it

```bash
python3 problems/task-management/solution.py
```

The demo builds a three-subtask epic, wires up blockers and watches a cycle get rejected with the
path it would have closed, walks a ticket through the legal lifecycle and bounces an illegal move,
shows a completed blocker automatically unblocking its dependent, trips a WIP limit, runs the same
startable set through three orderings that all disagree, then closes every subtask and confirms the
epic goes DONE on its own — and reopens with the first subtask that reopens.
