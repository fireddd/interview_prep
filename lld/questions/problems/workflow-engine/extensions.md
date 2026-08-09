# Extensions — Workflow Engine

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Else-arms on a conditional branch *(SDE-1)*

**Ask.** Orders arrive tagged with a fulfilment channel, and the router branches on it. Today an
order whose channel we do not recognise falls through every arm — and because a node with no live
incoming edge is skipped, and skipping cascades, the entire tail of the workflow is pruned and the
run reports `SUCCEEDED` having done nothing. Give a branch a default arm, so an unroutable order
lands in a manual review queue instead of evaporating.

**Requirements.**
1. A branch may declare one default target that is live exactly when no named arm is live.
2. Exactly one arm of a branch may ever run — the default must not fire alongside a matched arm.
3. The default arm must stay **declarative**. If every named arm's guard survives a round trip to
   a store, the default arm's guard must too; reaching for `PredicateGuard` is the easy answer and
   it silently costs the definition its serialisability.
4. `describe()` on the default guard must render a readable condition, not `<lambda>`.
5. No change to `WorkflowDefinition.branch`, to readiness, or to the skip cascade.

**Contract delta.** None. The default arm is an ordinary edge with an ordinary guard, decided by
the same rule as every other edge. That is the point of this tier: the feature is a request for a
new `Guard`, and `Guard` already exists.

**Why this tier.** `Guard` is Strategy on edges and is the seam this drops into. `NotGuard` and
`AnyOfGuard` are composites over guards you already have; the only judgement call is noticing that
composing declarative guards keeps the result declarative.

Solution: [`extension_1_else_arm.py`](extension_1_else_arm.py)

## Extension 2 — Dynamic fan-out over a run-time collection *(Senior)*

**Ask.** An order's lines are held across however many warehouses happen to stock them — two today,
nine tomorrow. Each warehouse needs its own courier booking, and they should go out in parallel.
The count is not known when the definition is built, so this cannot be a fork in the DAG: a fork is
static, and `validate()` only means anything because the topology is fixed. Add a map step that
expands at run time.

**Requirements.**
1. One step in the definition; N executions at run time, N read from a context key. The definition
   stays static and `validate()` keeps its meaning.
2. Shards run through an injected `StepExecutor`, so a fan-out of eight really is concurrent.
3. Shard outputs are merged under one namespace, and the merged record must survive the JSON
   checkpoint — including the detail that JSON has no integer keys.
4. **If one shard fails, the shards that already succeeded must be undone before the step reports
   failure**, in reverse shard-completion order.
5. If a *later* step fails, the outer saga must be able to undo the whole map — after a resume, in
   a different process, with nothing but the checkpoint.

**Contract delta.** `start`, `resume` and `validate` are unchanged; a map step is an ordinary
`Step`. Two new promises are added and both are deliberately narrow: after success,
`context[namespace]` is a dict keyed by shard index *as a string* and `context[namespace + ":order"]`
is the real completion order; and a map step is atomic from the outside — it merges every shard or
merges nothing and has undone what it ran — **except** when a shard's own inverse throws, which
surfaces as a `MapCompensationError` naming the shards that need a human.

**Why this tier.** Two invariants collide. First, the engine's "forked branches write disjoint
keys" is a convention it cannot enforce, and a shard count chosen at run time is exactly where a
convention stops being good enough — so shards must return values rather than write the shared
`Context`, and the merge must be a single atomic update. Second, the outer saga walks
`completion_order`, which only ever contains steps that *succeeded*; a FAILED map step is therefore
never compensated by the engine, so it has to own an inner saga. Neither point is visible until you
try to write it.

Solution: [`extension_2_dynamic_fanout.py`](extension_2_dynamic_fanout.py)

## Extension 3 — Replay-deterministic control flow *(Staff)*

**Ask.** A run consults the shipping channel at two decision points. Between them, the pod is
evicted. While the run is dead, ops flips the channel. The run resumes, reserves physical stock
from the decision it made before the crash, emails a licence key from the decision it makes after
it, books no courier, and finishes `SUCCEEDED`. Nothing failed, so the saga never ran, and the
engine has no way to know it just produced an order that the definition does not permit. Decide
what the engine should promise about the path a resumed run takes, and make it true.

**Requirements.**
1. A resumed run must execute the same path the original run was taking, regardless of what the
   outside world did while it was dead.
2. Any nondeterministic input to control flow is sampled **once per run** and is durable — it must
   survive in the checkpoint, not in a live object.
3. A guard that would decide on an unrecorded input must fail loudly rather than evaluate false.
   A missing key quietly evaluating false is how a run prunes half its graph in silence.
4. Step semantics do not move: execution stays at-least-once and steps stay idempotent.
5. State, and defend, what is lost — because something is.

**Contract delta.** A new guarantee is added beside the existing ones: *control flow is decided
once per run.* The set of steps a run will execute is a durable fact in the checkpoint, not a
function re-derived on every wave. Callers gain the right to reason about a resumed run's path from
the stored state alone. Callers lose late binding: a decision recorded before a crash is **not**
revised on resume, so a run pinned to a carrier retired ten minutes later keeps routing to it until
it fails on its own.

**The tension.** The base engine states two things that cannot both hold. `resume` takes no
argument but the run id "because everything else is in the store"; and `PredicateGuard` is
"arbitrary Python", free to read a flag, a clock, or a database. If a guard reads outside the
context then the store does *not* contain everything else, and `resume` is not a resume — it is a
second, differently-informed run wearing the first one's id. Late-binding guards or durable
execution: pick one.

The resolution is to demote nondeterminism from a decision to an *observation*, because
observations are side effects and the engine already knows how to make those durable. A
`RecordedDecision` step samples the world once and writes the answer into the context; guards read
only recorded answers, and refuse to decide when none exists. The price is that a run cannot change
its mind, and that price is worth paying: a run that finishes down a stale branch is an anomaly a
human can find and fix, whereas a run that compensates a path it never executed is an anomaly
nobody can even describe. Re-deciding mid-run buys freshness and pays with a saga whose inverse
does not match its forward — and that inverse is the only thing between a crash and an orphaned
charge.

Solution: [`extension_3_replay_determinism.py`](extension_3_replay_determinism.py)
