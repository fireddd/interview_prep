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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
