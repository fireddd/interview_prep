# Workflow Engine

> A DAG of steps that forks, branches, retries, checkpoints after every move, and knows how to
> undo itself when the last step fails.

**Archetype:** Workflow / State Machine · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/workflow-engine)

## Problem

You are building the thing that runs a business process. An order is placed, and what follows is
five or six operations against different systems: validate the cart, reserve inventory, charge the
card, then depending on whether the goods are digital either email a download link or book a
courier, and finally notify the customer. Some of those steps are independent and should run at the
same time. Some of them only apply on one branch. All of them talk to a network, which means all of
them can fail, and the ones that fail transiently should be retried before anyone panics.

The part that makes this a real design problem rather than a script is what happens when a step
fails for good. You have already reserved inventory and possibly charged a card. There is no
distributed transaction to roll back — the payment provider does not participate in your two-phase
commit. So the engine has to walk backwards through the steps that succeeded and run their inverse
operations, in the reverse of the order they actually completed. That is the saga pattern, and it
is the reason a step is a *pair* of operations rather than one.

The second thing that makes it real is that the process outlives the process. A workflow can take
minutes; the machine running it can be redeployed, OOM-killed, or preempted halfway through.
Whatever the engine holds in memory is not durable, so after every state change the engine has to
write a snapshot somewhere that survives it, and it has to be able to rebuild an entire run from
that snapshot with nothing but a run id. That single requirement is what forces the run state to be
plain serialisable data rather than a graph of live objects, and it is what forces every step to be
idempotent, because a crash between "the step succeeded" and "we recorded that it succeeded" means
that step will run again.

## Requirements

### Functional

1. Define a workflow as a directed acyclic graph of named steps; reject cycles at build time, not
   at run time.
2. Run independent steps in parallel (a fork) and wait for all of them at a join point.
3. Branch conditionally on run state, so guards on edges decide which subgraph executes and the
   unselected subgraph is marked skipped rather than left pending forever.
4. Retry a failed step under a per-step policy, with at least fixed-delay and exponential-backoff
   implementations.
5. On terminal failure, compensate every step that succeeded, in reverse completion order, and
   report whether the rollback itself was clean.
6. Checkpoint the full run state to a pluggable store after every step transition.
7. Resume a run from its id alone, after the engine that started it no longer exists.
8. Expose per-step status (pending, running, succeeded, failed, skipped, compensated) and the
   attempt count for observability.

### Non-functional

The run state must be JSON-round-trippable, because a store that cannot serialise it is not
durable. Parallel branches share exactly one mutable object, the `Context`, which is internally
locked; the design constraint that makes that sufficient is that forked branches write disjoint
keys. Checkpoint writes are on the hot path, so they must be small and frequent rather than large
and rare. All timing in the demo is injected — `sleep` is a parameter — so backoff is exercised
without the test taking seconds.

### Out of scope

Timers, human-approval steps and external signals that let a run block for days. Sub-workflows and
dynamic fan-out over a collection. Versioning a definition while runs against the old version are
in flight, which is the genuinely hard part of production workflow engines. Distributed execution
across a worker fleet with leases and heartbeats; here a single engine drives a run to completion.
Cron-style scheduling of runs.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Step` | One unit of work plus its inverse: `execute` and `compensate`. |
| `ActivityStep` | Wraps a callable pair so most steps need no subclass. |
| `NoOpStep` | Structural node used as a fork point, a join point or a named marker. |
| `Guard` | Strategy deciding whether an edge is live for this run. |
| `AlwaysGuard` | Unconditional edge. |
| `KeyEqualsGuard` | Declarative, serialisable condition on a context key. |
| `PredicateGuard` | Arbitrary Python escape hatch, at the cost of serialisability. |
| `Edge` | Immutable source, target and guard. |
| `JoinPolicy` | ALL for a join after a fork, ANY for a merge after a branch. |
| `WorkflowDefinition` | The DAG, its builder API, and Kahn's-algorithm validation. |
| `Context` | Locked, JSON-serialisable key/value bag threaded through the run. |
| `RetryPolicy` | Strategy returning the delay before the next attempt, or None to give up. |
| `NoRetryPolicy` | One attempt. |
| `FixedDelayRetryPolicy` | N attempts, constant delay. |
| `ExponentialBackoffRetryPolicy` | Doubling delay with a ceiling. |
| `StepExecutor` | Strategy dispatching one wave of ready steps. |
| `SequentialExecutor` | Deterministic in-thread execution. |
| `ThreadPoolExecutorStrategy` | Real parallelism for a fork. |
| `StepOutcome` | Immutable result of one step attempt sequence. |
| `RunState` | The complete durable snapshot of a run, with JSON round trip. |
| `RunStore` | Where checkpoints live. |
| `InMemoryRunStore` | Object-identity store: fast, and unable to catch unserialisable state. |
| `JsonRunStore` | Serialises on every write, exactly as a database-backed store would. |
| `WorkflowEngine` | The wave loop, readiness, retry accounting, checkpointing and compensation. |
| `StepStatus` / `RunStatus` | The two closed state sets. |
| `ProcessCrash` | A `BaseException` modelling process death, deliberately uncatchable by the engine. |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

Three things cross the boundary: the definition you build, the engine you drive it with, and the
`RunState` snapshot every call hands back. Your own step callables see one more — the `Context`.

### `WorkflowDefinition.add_step(step, join=JoinPolicy.ALL) -> self`
### `WorkflowDefinition.connect(source, target, guard=ALWAYS) -> self`
### `WorkflowDefinition.branch(source, arms) -> self`
Fluent, chainable, and order-independent for steps — but `connect` requires both endpoints to
exist already.

- **Caller must** supply a step name unique within the definition, and connect only names already
  added.
- **Guarantees** a step whose incoming edges are all `ALL`-joined waits for every one of them; an
  `ANY` join fires as soon as one arm decides. You need `ANY` on a merge after a branch, because
  the unselected arm will be skipped and an `ALL` join would wait for it forever.
- **Raises** `WorkflowError` on a duplicate step name, `UnknownStepError` on an edge to a name that
  does not exist.
- A `branch` does **not** need an else-arm. A node with no live incoming edge is marked SKIPPED,
  which decides its own outgoing edges, and the prune cascades to the end of that subgraph.

### `WorkflowDefinition.validate() -> self`
- **Guarantees** that after this returns, the graph is acyclic. Topology errors are found here, at
  assembly time — not by a run that has already charged a card.
- **Raises** `CycleError` naming the steps still on the cycle; `WorkflowError` if a step is
  unreachable or the graph is otherwise ill-formed.

### `WorkflowEngine.start(run_id, inputs=None) -> RunState`
Drives the run **to a terminal state before returning**. This is a blocking call, not a submission.

- **Caller must** supply a `run_id` no run has used, and `inputs` that are JSON-serialisable — the
  checkpoint store re-encodes them, so an unserialisable value fails here rather than at resume
  time, which is the entire reason to prefer the JSON store in tests.
- **Guarantees** the run state is checkpointed to the store after **every** status transition, so
  the snapshot on disk is never more than one wave behind reality.
- **Raises** `WorkflowError` if the run id already exists — deliberately not an implicit resume,
  because silently resuming a run you meant to start fresh replays side effects.
- **Guarantees nothing about wall-clock duration.** Nothing bounds how long a step may run, and a
  hung step holds its wave — and this call — open indefinitely.

### `WorkflowEngine.resume(run_id) -> RunState`
Rebuild and continue a run from **the id alone**. No other argument, because everything else is in
the store — that is the whole point.

- **Guarantees** any step the store shows as RUNNING is reset to PENDING and **executed again**.
  This is at-least-once, and it makes step idempotency a hard requirement on the caller, not a
  suggestion: a crash between the side effect and the checkpoint that records it is normal.
- **Idempotent on terminal runs**: resuming a run that already reached SUCCEEDED, COMPENSATED or
  FAILED returns the stored state unchanged and executes nothing.
- **Guarantees** the engine that resumes need not be the engine that started. A fresh process with
  the same definition and store is sufficient.

### Reading the returned `RunState`
`status` is the only thing that tells you whether a human is needed, and three of its values are
easy to conflate:

- `SUCCEEDED` — every reachable step ran.
- `COMPENSATED` — a step failed, and **every** compensation for the steps that had already
  committed ran cleanly. The world is back where it started. No action needed.
- `FAILED` — either the run failed with nothing to undo, or, far more importantly, the rollback
  itself failed. `error` then carries the original failure *and* a `compensation failed:` list
  naming each step whose inverse threw. **Those side effects are still live.** This is the one
  outcome the engine cannot resolve on its own, and collapsing it into `COMPENSATED` would hide an
  orphaned charge behind a green status.

`step_status`, `attempts` and `completion_order` are a snapshot for observability. `completion_order`
is the order steps *actually* finished, which under a fork is not the topological order.

### Compensation ordering
- **Guarantees** compensations run in reverse **completion** order, not reverse topological order.
  With a parallel fork the two genuinely differ, and only the inverse of what actually happened is
  safe.
- **Guarantees** the sweep continues past a failing compensation and attempts every remaining one.
  It does not stop at the first error and it does not retry — a half-finished rollback leaves more
  orphaned state than a completed one that reports its gaps.
- A step that declares no inverse is skipped silently. That declaration is a claim by the step's
  author that it had no side effect to undo.

### What your step callables may rely on
A step's `execute` receives the shared `Context` and returns a dict merged into it; raising is how
it fails. **Caller must** keep context values JSON-serialisable, and — this is a design rule the
engine does **not** enforce — steps on parallel branches of a fork must write **disjoint keys**.
`Context.update` is atomic per call, which stops the dict from corrupting; it does not stop two
branches from overwriting each other's value for the same key, and nothing here will tell you they
did.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — a function that calls the steps in order

`validate(); reserve(); charge(); ship()` inside one `try`, with an `except` that undoes whatever
it can. It reads top to bottom, which is genuinely the best thing about it.

**What breaks.** `reserve-inventory` and `charge-payment` are independent and each takes hundreds
of milliseconds, and they run one after the other for no reason. Worse, the `except` block has to
remember by hand which undos apply at which line, and it grows every time a step is inserted — the
day someone adds a step in the middle, the rollback is silently wrong.

### V2 — the steps become a validated DAG

`WorkflowDefinition` holds steps and edges, Kahn's algorithm rejects cycles at build time, and the
engine dispatches waves of ready steps through a `StepExecutor` — sequential for determinism, a
thread pool for a real fork.

**What breaks.** Conditional flow. A digital order must not ship, but readiness is "all
predecessors terminal", so `ship-parcel` either runs anyway or sits `PENDING` forever and the merge
below it never fires.

### V3 — guards on edges, and SKIPPED as a real status

Each `Edge` carries a `Guard`, `_has_live_input` decides whether a step has any live incoming edge,
and `JoinPolicy` distinguishes ALL (wait for the fork) from ANY (merge after a branch). Skipping
propagates, so an unselected arm prunes its whole subgraph with no special case.

**What breaks.** Failure. `charge-payment` gives up permanently while `reserve-inventory` has
already succeeded and is still holding stock. Unwinding in reverse *topological* order is wrong
once a fork has run two steps in parallel. And the engine's own process can die between two steps,
at which point everything above is gone.

### V4 — checkpoint every transition, compensate in reverse completion order

Shipped. `completion_order` records what actually finished, and `_compensate` walks it backwards —
the only ordering that is definitely safe under a fork. Compensation failures are collected rather
than raised, because abandoning the sweep halfway leaves more orphaned side effects than finishing
it. `_checkpoint` writes the whole `RunState` through a `RunStore` after every transition, so
`resume(run_id)` needs nothing but the id; a step left `RUNNING` by a crash is reset to `PENDING`.
`ProcessCrash` is a `BaseException` the retry loop deliberately refuses to catch.

**What it costs.** The store sits on the hot path, so the state has to stay small — right for a
row in a database, wasteful for a large context. Resume replays anything that was mid-flight, which
makes the guarantee at-least-once and pushes idempotence onto the step author. Parallel branches
share one `Context` that is locked but not transactional: "forked branches write disjoint keys" is
a rule the engine states and does not check. And a retry sleeps in-thread, holding its executor
slot while it waits.

## Design patterns

**Command**, in its saga form, is the shape of `Step`. Every step carries both the forward
operation and its inverse, which is what lets `_compensate` walk a list of completed step names and
undo them without knowing anything about what they did. Splitting execute and compensate onto the
same object rather than into two parallel registries means it is impossible to add a step and
forget where its rollback lives — the absence of a `compensate` override is itself a declaration
that the step has no side effect to undo, and `Step.compensatable` reads that declaration.

**Strategy** appears on the three axes that genuinely vary. `RetryPolicy` is per step, because a
payment gateway and a local validation want completely different retry behaviour. `StepExecutor`
decides whether a wave runs sequentially or on a thread pool, which is a deployment concern rather
than a workflow concern and therefore does not belong inside the engine. `Guard` decides whether an
edge is live, and it has two implementations for a reason: `KeyEqualsGuard` survives serialisation
so a definition could be stored as data, while `PredicateGuard` is arbitrary Python and cannot.

**Memento** is `RunState` plus `RunStore`. The engine's in-memory objects are the originator; the
`RunState` dataclass is a snapshot containing only data; the store keeps snapshots without knowing
what a workflow is. `JsonRunStore` exists specifically to make the memento's serialisability a
runtime property rather than a hope — it re-encodes the state on every write, so the first time
someone puts a non-JSON object in the context, a demo run fails instead of a production resume.

**Builder** is `WorkflowDefinition`'s fluent `add_step`/`connect`/`branch`/`validate` chain. The
important part is `validate()` as an explicit terminal step: topology errors are found once, at
assembly time, rather than discovered by a run that has already reserved inventory.

## Key decisions and trade-offs

I chose wave-based execution — compute every ready step, dispatch them together, fold results back
— over an event-driven scheduler where each completing step enqueues its successors. Waves make the
engine loop about twenty lines and make the checkpoint boundary obvious: state is consistent
between waves, never mid-wave. The cost is a straggler in a wave delays steps that were ready
earlier, so a workflow with one 30-second branch and ten 100ms ones is slower than it needs to be.
I would flip to per-step scheduling the moment step durations became wildly uneven, and I would pay
for it with much fussier checkpoint logic.

I chose to make skip propagation fall out of the readiness rule rather than be a separate pruning
pass. A step is ready when all its incoming edges are *decided*, and it runs when enough of them
are *live*; a node with no live input is marked SKIPPED, which decides its own outgoing edges, and
the prune cascades on its own. This is why the branch in the demo does not need an else-arm or a
reachability analysis. The trade-off is that the two-line rule is subtle enough to deserve the test
that asserts on it, which the demo has.

I chose reverse *completion* order for compensation rather than reverse topological order. With a
parallel fork the two genuinely differ, and the only ordering that is definitely safe is the
inverse of what actually happened — reverse topological order can undo a step before something that
ran after it. This is why `RunState` carries `completion_order` as a list rather than deriving it.

I chose to collect compensation failures rather than abort the rollback on the first one. A saga
that stops halfway leaves more orphaned state behind than one that finishes the sweep and reports
what it could not clean up. The run ends FAILED rather than COMPENSATED and the error string names
the steps that need a human. The alternative — retrying compensations forever — is defensible for
some domains, and the seam for it is `RetryPolicy` applied to `compensate`, which this version does
not do.

I chose to model a crash as a `BaseException` the engine deliberately does not catch. It would have
been easier to simulate a crash with a flag, but then the test would prove the engine's cleanup
path works rather than proving the checkpoint on disk is sufficient. Making the crash escape the
engine entirely, then resuming with a *different* engine instance and asserting the payment was not
charged twice, is the only version of that test that means anything.

## Concurrency and failure modes

Within a wave, steps run on a thread pool and share one mutable object: the `Context`. Its lock
makes each `update` atomic, but atomicity is not the whole story — two branches writing the same
key still race, and the resolution is a design rule (forked branches write disjoint keys) rather
than a mechanism. An engine that wanted to enforce it would have each step return outputs into a
private namespace and merge at the join, which is what the mature engines do.

Checkpoint writes are not transactional with the side effects they describe. The engine writes
"running" before dispatching a step and "succeeded" after it returns, so a crash in between leaves
a step marked RUNNING with its side effect already applied. `resume` resets RUNNING steps to
PENDING and re-executes them, which is correct only because steps are required to be idempotent.
That requirement is the price of at-least-once execution and it is not negotiable; the alternative,
exactly-once, needs the step's side effect and the checkpoint to share a transaction, which is
impossible across a network boundary.

The failure the design does not handle is a crash during compensation. A compensation that ran but
was not recorded runs again on resume — fine, because compensations are also required to be
idempotent — but a run that dies while COMPENSATING and is never resumed leaves the saga half
unwound with no alarm. In production that is what a reaper sweeping for runs stuck in a non-terminal
state past a deadline is for. Similarly, nothing here bounds how long a step may run: a hung step
holds its wave open forever, and there is no lease or heartbeat to let another engine take over.

## Expectations by level

Target level for this problem: **Staff**. Level definitions and scoring bands are in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A step fails after three earlier steps already committed side effects — and then the compensation for one of those steps fails too.
>
> This is what dimension 2 is scored against. Decide how you will handle it *before* you read the solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Workflows, steps and transitions are modelled; status is a closed set.
- A linear workflow runs to completion and records where it got to.

### Senior — expected
- Invalid transitions raise; the state machine is data, not scattered if-statements.
- Steps are retryable, with the retry policy configurable per step rather than global.
- Failure triggers compensation of completed steps in reverse order.
- Execution is resumable from persisted state, not only from the start.

### Staff — differentiators
- Treats compensation failure as a real case with a defined outcome, rather than assuming rollback always succeeds.
- Requires steps to be idempotent and says why at-least-once execution makes that mandatory.
- Distinguishes deterministic control flow from step side effects, and can explain why conflating them makes replay unsound.

## Self-review rubric

Score each dimension 0–2 using the definitions in [docs/grading.md](../../docs/grading.md), multiply by the weight, and total out of 36. Weights are tuned for this problem — they are not the same across the repo.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×1 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score after. A gap of ~6 points is normal; 15 means you graded your intentions.


## Common mistakes

Building the whole thing around a single linear list of steps and bolting branching on afterwards
with an if-else inside a step. It works for the first demo and collapses at the first fork, because
"wait for two things" has nowhere to live. Model the graph first; the linear case is the graph with
one path.

Compensating in reverse topological order because it is easy to compute from the definition. It is
wrong as soon as there is a fork, and it is wrong in a way that only shows up under specific
interleavings, which is the worst kind of wrong.

Deadlocking the join after a branch. If the merge node after a conditional branch uses ALL-join
semantics it will wait forever for the arm that was never taken. The demo's `notify-customer` is
explicitly an ANY-join and `fulfilment-gate` is explicitly an ALL-join; being unable to explain the
difference is a reliable signal the candidate has not thought about branch pruning.

Treating retry and compensation as the same mechanism. Retry is for transient failure and happens
inside a step; compensation is for terminal failure and happens across steps. Conflating them
produces an engine that rolls back on a network blip.

Keeping run state as live objects and adding a `save()` method later. Durability is not a feature
you add; it constrains what the state is allowed to be. If the context can hold an open socket, the
run can never be resumed, and no amount of storage engineering fixes that.

## Follow-up questions

1. **How do you add a step that waits for a human approval or an external webhook?** Add a
   `WAITING` step status and a `signal(run_id, step, payload)` entry point on the engine. The wave
   loop stops when the only non-terminal steps are waiting; the signal writes the payload into the
   context, flips the step to succeeded and re-enters `_drive`. Durability already works because
   the wait is just a checkpointed state.

2. **How do you version a workflow whose definition changes while runs are in flight?**
   `RunState` already records the definition version. The safe policy is pinning: a run always
   executes against the version it started on, so the engine holds a registry of versioned
   definitions and never migrates a live run. Migration is possible only when the change is
   additive at a point no live run has passed.

3. **How would you distribute this across a fleet of workers?** The wave loop becomes a queue: the
   engine writes ready steps as tasks with a lease, workers claim them, and completion writes the
   outcome and re-evaluates readiness. The new problems are lease expiry (a worker that hangs must
   have its task reclaimed, which means the step can run twice — idempotency again) and making
   readiness evaluation a single-writer operation per run.

4. **What if a step needs to fan out over a list of unknown length?** Add a dynamic map node that
   expands at run time into N child executions recorded in the run state rather than in the
   definition. The definition stays static and the state grows, which keeps validation meaningful.

5. **How do you stop a runaway workflow?** A cancel flag on the run, checked at wave boundaries;
   cancellation then follows the same path as failure and triggers compensation. Cancelling a step
   already in flight needs cooperative cancellation via a token in the context, because you cannot
   safely kill a thread mid-side-effect.

6. **Why is the context locked if the steps are supposed to write disjoint keys?** Because "supposed
   to" is a convention and a dict update from two threads without a lock can corrupt the dict
   itself, not just a value. The lock protects the invariant of the data structure; the convention
   protects the semantics of the workflow. They are different problems.

7. **How do you test a workflow engine without sleeping?** Inject the sleep function, as this one
   does, and assert on the attempt counts rather than on elapsed time. The backoff policy is a pure
   function of the attempt number and is tested directly.

8. **What would you use to detect a stuck run in production?** Every checkpoint carries a status;
   a periodic sweep over runs in RUNNING or COMPENSATING whose last write is older than a threshold
   finds them. That is also the mechanism that recovers from an engine that died without resuming.

## Complexity

Building and validating a definition is `O(V + E)` via Kahn's algorithm, done once. The wave loop
evaluates readiness by scanning all steps and their incoming edges, so a run costs `O(W * (V + E))`
where `W` is the number of waves, bounded by `V`; an index from step to incoming edges would make
it `O(V + E)` overall and is the obvious optimisation if `V` were large. Each step contributes one
retry loop bounded by its policy's `max_attempts`. Compensation is `O(V)` in the number of completed
steps. Space is `O(V)` for the run state plus the context; each checkpoint serialises the whole
state, so store traffic is `O(V)` writes of `O(V + context)` bytes — fine for tens of steps, and
the reason a large-payload workflow stores blobs by reference rather than inline.

## Run it

```bash
python3 problems/workflow-engine/solution.py
```

The demo runs an order-fulfilment workflow both ways through its conditional branch, absorbs two
payment-gateway timeouts with exponential backoff, forces a terminal payment failure and watches
the inventory reservation get rolled back, then kills the process mid-run with an uncatchable
exception and resumes the same run id on a brand-new engine — asserting the already-completed
charge is not replayed.
