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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
