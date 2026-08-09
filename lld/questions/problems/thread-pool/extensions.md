# Extensions — Thread Pool Executor

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Per-class load shedding *(SDE-1)*

**Ask.** One pool serves four kinds of work: card charges, user-facing lookups, bulk re-indexing
and telemetry pings. Today the pool has exactly one answer for overload, and it is wrong for at
least three of them — dropping a payment is unacceptable, blocking a caller on a telemetry ping is
absurd, and a stale metric is worth less than a fresh one. Let each class of work declare what
should happen to it when the queue is full.

**Requirements.**
1. Work is tagged with a shed class at the call site; untagged work falls to a stated default.
2. Each class routes to one of the four existing behaviours — abort, caller-runs, discard-oldest,
   discard — chosen at pool construction time, not hard-coded per class.
3. Every counter still moves exactly as its own policy moves it: `AbortPolicy` still raises out of
   `submit` and increments `rejected`, `CallerRunsPolicy` still runs inline and increments
   `caller_ran`.
4. Overload counts are broken down per class, because "we shed 4,000 tasks" is not an actionable
   number.
5. Nothing in `ThreadPoolExecutor`, `submit`, `BoundedTaskQueue` or `Worker` changes.

**Contract delta.** None. `submit` still returns a `Future`, overflow still resolves through
`RejectionPolicy`, and no new promise is made. The caller sees a *different* behaviour per task
class, which is the feature, and the rest of the contract is untouched.

**Why this tier.** `RejectionPolicy` is already the seam and the four shipped policies already
cover every sensible behaviour, so the answer is a *composite* policy that routes to them rather
than a fifth behaviour. The only thing that makes it possible is that `Task` is a first-class
Command object rather than a tuple, so the policy can inspect the callable it was asked to shed. If
you find yourself editing `submit`, the seam was there and you did not use it.

Solution: [`extension_1_shed_by_class.py`](extension_1_shed_by_class.py)

## Extension 2 — Priority lanes with ageing *(Senior)*

**Ask.** An urgent task queued behind fifty cheap ones waits for all fifty. Add priorities so
urgent work jumps the queue — and then make sure the bottom class still runs, because a strict
priority queue under sustained load is a starvation bug with good manners: nothing is lost, nothing
fails, no counter moves, and the symptom arrives six weeks later as a support ticket.

**Requirements.**
1. `submit_at(priority, fn, *args)` places work in a lane. Plain `submit` still works and lands in
   the normal lane.
2. FIFO is preserved within a lane; higher priority wins across lanes.
3. A task that has reached the head of its lane is dispatched no later than `max_wait_seconds`
   after doing so, whatever arrives above it — and that bound is asserted on an injected clock, not
   slept for.
4. Total capacity is unchanged: the memory bound is the sum across lanes, not per lane.
5. `discard_oldest` must be redefined, since "oldest" is no longer well defined across lanes.
6. `shutdown_now` still drains and cancels every queued task, in a defined order.

**Contract delta.** **Submission order no longer implies execution order** — FIFO holds within a
lane only. In exchange there is a new promise that closes the fairness gap the README names: a
starved lane head is served within a bounded wait. Note what that does *not* say — a task queued
behind fifty siblings in its own lane still waits for them; ageing bounds inter-class starvation,
not intra-class queueing. `DiscardOldestPolicy` changes meaning to "the head of the lowest-priority
occupied lane", because shedding the cheapest work first is what the domain wants.

**Why this tier.** Two things lift it above a data-structure swap. First, **there is no seam for
the queue**: `ThreadPoolExecutor.__init__` builds `BoundedTaskQueue` inline *and starts every worker
in the same constructor*, so by the time you own the object its threads are already reading
`self.queue`. Wrapping cannot work — a wrapper's queue is not the queue the running workers took —
so the extension subclasses and intercepts the assignment, and the fact that this is necessary is
the finding: `queue_factory` should have been a constructor argument. Second, an ageing priority is
a function of *now*, and a heap cannot re-key items it is already holding, so ageing must be applied
at *selection* time — which is why the answer is a small set of FIFO lanes with an O(k) selection
rule, not a heap with a clever key.

Solution: [`extension_2_priority_lanes.py`](extension_2_priority_lanes.py)

## Extension 3 — Re-entrant submission *(Staff)*

**Ask.** A team writes the obvious fan-out: a pool task splits its input, submits the pieces to the
same pool, and waits for them. It passes every test on a developer laptop and wedges in production.
With `pool_size` such tasks in flight, every worker is blocked on work that can only be run by a
blocked worker, and nothing in the pool says so — no counter moves, no exception is raised, the
queue simply stops draining. Decide what the pool should do about it.

**Requirements.**
1. Demonstrate the deadlock on the unmodified pool: runnable tasks queued, every worker alive, no
   progress. Keep it deterministic and bounded — never an unbounded `result()` in a demo.
2. Detect that a submission originates from a thread already executing a task of this pool.
3. Choose inline execution or refusal, and defend the choice against the guarantee it costs.
4. Detection must cover `front -> nested -> front`, not just `pool -> pool`. The failure is a cycle
   in the pool dependency graph; same-pool re-entry is only the length-1 case.
5. The check must run *before* the rejection policy, or `CallerRunsPolicy` reintroduces the
   rejected design through the back door of a full queue.
6. Legitimate fire-and-forget from inside a worker must keep working — refusing it would be a false
   positive.
7. Expose the counter the README says does not exist.

**Contract delta.** `submit` gains one failure mode, `ReentrantSubmissionError`, raised *instead of*
returning a future — nothing is queued, exactly like `ExecutorShutdownError`. It is deliberately
**not** a subclass of `RejectedExecutionError`: overload handlers retry, and retrying a re-entrant
submission is an infinite loop against a bug that will never clear. New: `submit_detached(...)`,
which submits into the same pool and returns no handle, and a `reentrant_refused` counter.
Unchanged, and this is the whole point: at most `pool_size` callables run at any instant.

**Why this tier.** The code is a thread-local and a tuple. The work is deciding what to promise,
and the README hands you the gap in the Staff differentiators — "a task blocking on a future from
the same pool is thread-pool deadlock, and ... `pool_size` such tasks wedge the pool with no counter
that makes it obvious" — while follow-up 4 states the rule the pool does nothing to enforce.

**The tension.** There are exactly two ways out and they trade against different promises. *Run it
inline*, as `CallerRunsPolicy` does for overflow, and the deadlock disappears along with the
headline guarantee: a nested task runs *on top of* its parent on the same worker, so a fan-out of
depth d puts `pool_size + d` callables in flight, each pinning its parent's stack, and a
self-recursive task converts a bounded queue into an unbounded stack — `RecursionError` instead of
backpressure. It also jumps every task already queued, and it does all of this silently: the author
of the bug gets working code and learns nothing until the nested stage gets slow and the
concurrency bound is off by the fan-out factor under load. *Refuse it* and every existing guarantee
stands exactly as written, while a hang becomes an exception on the offending thread, at the submit
that would have deadlocked, with a stack trace pointing at the bug. I chose refusal: a pool's value
proposition is a bound that actually holds, and trading the bound to rescue a caller who broke a
documented rule is the wrong trade. The cost is real and is paid by the caller — fork/join inside a
task no longer compiles — so the refusal ships with the two restructurings that make it survivable:
`submit_detached` for work nobody waits on, and a second pool for the nested stage, with cycle
detection across pools so the two-pool version of the same mistake is caught too.

Solution: [`extension_3_reentrant_submission.py`](extension_3_reentrant_submission.py)
