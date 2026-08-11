# Extensions — Logging Framework

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

Two things stay true throughout, and every extension leans on them. **A record is immutable and
formatting happens in the handler** — the call site attaches structured context and never decides
how it will be written, so any policy about *what the bytes say* belongs downstream. And **a
handler must never break the caller** — `Handler.handle` swallows sink exceptions and bumps
`errors`, `AsyncHandler` drops rather than blocks. Extensions 2 and 3 are both about what that
second promise costs, and who is told about the cost.

## Extension 1 — A redacting formatter and a level ceiling *(SDE-1)*

**Ask.** Secrets are reaching the log file: a `token=` in structured context, and an API key that
someone interpolated into a message string. Fix it without touching a single call site. Then split
one logger's output across two sinks — routine traffic to a cheap collector, ERROR and above to the
pager — which the base `Handler` cannot do, because `handler.level` is a floor with no ceiling.

**Requirements.**
1. Redaction must compose with *any* formatter, including `JsonFormatter`, rather than subclassing
   each one.
2. Two mechanisms, because leaks arrive two ways: sensitive context *keys*, and secret *literals*
   that appear anywhere in the rendered line.
3. The record itself must survive intact — a second handler on the same chain still sees the real
   value, because `_dispatch` hands one record to every ancestor's handlers.
4. Neither class costs the core file anything.

**Contract delta.** None. `RedactingFormatter` implements `Formatter`, `LevelRangeFilter`
implements `Filter`, and both attach through the existing `handler.formatter = ...` and
`handler.add_filter(...)` seams. Output is byte-identical unless a key is configured sensitive or
the ceiling excludes the level.

**Why this tier.** This is the Strategy seam working as advertised — and the interesting part is
what it forces you to notice on the way. `LogRecord` is `frozen=True`, so the formatter cannot
scrub in place; it rebuilds a record for its own rendering and leaves the original alone. That is
not a workaround, it is the reason the design works: the same record is fanned out to handlers with
different trust levels, and a mutating redactor would silently rewrite history for all of them. The
ceiling filter is a one-liner that exists only because the framework put the floor on the handler
and left everything else to `Filter`.

Solution: [`extension_1_context_formatter.py`](extension_1_context_formatter.py)

## Extension 2 — Sampling, with the drops on the record *(Senior)*

**Ask.** A hot path logs the same line thousands of times a second. Keep 1 in N — but a sampled log
stream is a lie unless the reader can tell that one surviving line meant fifty events. Emit the
drop counts into the same stream, periodically and on shutdown.

**Requirements.**
1. Deterministic sampling — a per-key counter, not a random draw — so a test can assert exact
   counts, and per (logger, message) so a chatty line cannot starve a rare one.
2. A severity escape hatch: nothing at ERROR or above is ever sampled away.
3. The drop ledger is read and reset atomically, so a summary can neither double-count nor lose a
   drop that arrived mid-read.
4. A quiet stream still gets its last summary — `flush()`/`close()` force it, and
   `LoggerManager.shutdown()` already calls `close()`.
5. It has to nest inside `AsyncHandler` unchanged.

**Contract delta.** Additive, but with three real obligations. The sink now receives records the
client never logged — synthetic summaries, tagged `synthetic=True` and named after the reporter, so
a downstream pipeline can tell them apart. Summaries are clock-driven off the injected clock, so
their arrival is tied to traffic rather than wall time. And a `SamplingFilter` instance must not be
shared across handlers on one logger chain: `_dispatch` calls every ancestor's handlers with the
same record, so a shared sampler counts one event twice and desynchronises every key's phase.
`SummarizingHandler` owns its sampler privately to make the safe arrangement the default.

**Why this tier.** New state that has to interact with invariants that already exist. Three of them
bite immediately.

Re-entrancy: the summary is a `LogRecord`, and the obvious way to emit it is to log it. Do that and
it re-enters the whole chain — it can be sampled away, duplicated across handlers, or counted as a
drop that then needs its own summary. So the summary is handed straight to `delegate.handle`,
bypassing the tree, which makes the reporting path finite and unconditional. The demo asserts it:
`sampler.offered` does not move when a summary is emitted.

Where the summary is triggered: the natural place is "after a record is kept", but the record that
crosses the window boundary is usually one that got *dropped* — the extension's own test hits this,
and the assertion (`suppressed == 10`, not 9) only balances because the check runs after the
sampling decision regardless of the outcome. Wiring the sampler as a plain `Filter` on the handler
would have made that impossible, since `handle()` returns before `emit()` for a filtered record;
`SummarizingHandler` owns the sampling call explicitly for exactly this reason.

And the conservation law, which is the whole point: `offered == kept + dropped`, and
`dropped == reported + pending`, asserted on real values at every step. If sampling is going to
throw data away, the count of what it threw away is the one number that must never be approximate.

Solution: [`extension_2_sampling.py`](extension_2_sampling.py)

## Extension 3 — What does the logger promise when the sink is down? *(Staff)*

**Ask.** Logging lives on the failure path. The lines you most need are written while the disk is
full, the log volume is unmounted, or the collector is refusing connections — precisely when a
logger that blocks, allocates without bound, or throws turns a bad incident into an outage. State
what the logger guarantees under those conditions, and prove each guarantee executably.

**Requirements.**
1. `emit` is O(1), no I/O, no formatting, no unbounded allocation — measured worst-case caller
   latency, not asserted by inspection.
2. Nothing raises out of the handler, ever.
3. Bounded memory, with a *stated* eviction policy and a count of what it evicted.
4. Every blocking operation takes a deadline: flush, close, and the delegate's own close.
5. A conservation law over the counters, asserted:
   `accepted == delivered + rejected + shed + overflowed + pending`.
6. Stop hammering a sink that is known dead, and keep the most recent records for the post-mortem.

**The tension.** `Handler.flush()` means "block until everything queued has been delivered" —
`AsyncHandler.flush` is literally `queue.join()`. That promise is keepable only while the sink
works. When it does not, the *only* way to keep it is to block forever, and the framework will do
exactly that. [`extension_3_failsafe.py`](extension_3_failsafe.py) opens by reproducing it in eight
lines: `close()` puts the shutdown sentinel, the worker consumes it and retires, and any record
queued afterwards leaves `Queue.unfinished_tasks` at 1 permanently — so the next `flush()` hangs for
the life of the process. A daemon thread and a 0.2s join prove it, and the demo then unwedges the
thread so it leaves nothing behind.

The root cause is worth naming precisely, because it is not a typo. Control messages were put on
the record channel. Once the sentinel is a queue item, "have all records been processed" and "has
shutdown happened" are answered by the same counter, and every subtle case — sentinel landing
mid-batch, a record racing shutdown, a worker that dies before its `task_done` — is a chance for
those two questions to disagree. `queue.join()` then reports the disagreement as a hang, which is
the worst possible way to report anything.

Three answers exist. Keep the strong promise and accept that shutdown can wedge: defensible in a
batch job, indefensible in a service, and it fails hardest exactly when logging matters most. Make
`flush()` a no-op: honest about not blocking, useless to a caller who needs to know whether the
crash report got out. Or **weaken the promise and make it measurable** — bounded latency instead of
guaranteed delivery, plus exact counts of everything lost, plus a preserved tail.

The third is the only one that survives contact with a broken sink, so `FailsafeHandler` states its
contract in those terms: the caller's latency does not depend on the sink's health; memory is
capped and sheds the *oldest* first (during an incident the newest lines are the ones that explain
it); nothing is lost silently, because every category of loss has a counter and the last N records
are retrievable via `tail()`. `flush()` is reinterpreted as "spend at most `flush_deadline`, then
return", `drain(deadline)` gives callers the numbers, and progress is tracked with monotone counters
rather than `task_done` — control travels on `Event`s, records travel on a deque, and there is no
sentinel in the data channel at all.

Two consequences are deliberate and both are ugly enough to deserve defending. `flush()` does not
call `delegate.flush()` — a delegate flush is precisely the unbounded operation being contained, so
propagating it would hand the wedge straight back. And `close()` runs `delegate.close()` on a
quarantined daemon thread it is willing to abandon, recording the fact in
`delegate_close_timed_out`. Abandoning a thread is a real cost; holding a process hostage to an
arbitrary delegate during shutdown is a larger one, and the demo asserts a hanging delegate's close
returns in under a second with the flag set.

The circuit breaker adds the one genuinely new failure mode the client must learn: after three
consecutive sink errors the circuit opens for a cool-off window and records are shed *without the
sink being touched*, which the demo pins by asserting `backing.errors` stays at 3 across twenty
further records. Re-probing a dead collector once per log line during an incident is how logging
becomes the incident. The cost is that "the line is missing" no longer implies "the sink lost it" —
so `shed` is counted separately from `rejected`, and a half-open probe closes the circuit the moment
the sink recovers. One subtlety hides here: `Handler.handle` returns `False` both for a sink error
*and* for a record the delegate merely filtered out, so tripping on the return value would open the
circuit on a healthy handler with a level floor. The breaker reads `delegate.errors` instead — an
invariant the base class already maintains, and the only honest signal available.

Solution: [`extension_3_failsafe.py`](extension_3_failsafe.py)
