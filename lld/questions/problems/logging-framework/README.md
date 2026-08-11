# Logging Framework

> Build the logging library the rest of the codebase depends on: a named logger hierarchy,
> inherited level filtering, pluggable appenders and formatters, and an async handler that never
> blocks the caller.

**Archetype:** Parser / Framework · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/logging-framework)

## Problem

Every service has one. A developer writes `logger.debug("checked out connection")` in a hot path
and expects it to cost nothing in production, an operator wants to turn on debug output for the
database layer only, at three in the morning, without redeploying, and a platform team wants every
line shipped as JSON to a log pipeline while humans still get readable text on stdout. Those three
audiences pull in different directions and the design has to serve all of them.

The organising idea is a hierarchy keyed by dotted name. `app.db.pool` is a child of `app.db`,
which is a child of `app`, which is a child of the root. A logger with no level of its own
inherits its nearest configured ancestor's, which is what makes "turn on debug for the db layer"
a single call rather than a hunt for every logger in that subtree. Records propagate the other
way: a record emitted at `app.db.pool` is offered to that logger's handlers, then its parent's,
up to the root - so one handler on the root captures the whole application.

The parts that separate a good answer from a mediocre one are the ones nobody thinks about until
production. A `logger.debug(...)` call that is going to be discarded must not build a record, or
format a string, or evaluate an expensive argument - the level check has to come first and be
cheap. A handler whose disk is full must not propagate an exception into the request that logged.
And synchronous I/O in a handler turns every log line into a latency spike, which is why the async
handler exists and why its queue is bounded: under pressure you drop log lines, you do not stall
the thread serving a customer.

## Requirements

### Functional

1. Loggers are named and interned: asking twice for `app.db.pool` returns the same object, and
   materialises the intermediate `app` and `app.db` nodes.
2. A logger may set an explicit level or inherit; the effective level is the nearest ancestor's
   explicit level, defaulting to the root's.
3. `log`/`debug`/`info`/`warning`/`error`/`fatal` accept a message plus arbitrary structured
   context as keyword arguments.
4. A record is offered to the emitting logger's handlers and then to each ancestor's, unless a
   logger is marked non-additive, which stops propagation there.
5. Handlers have their own level and an ordered list of filters, so one logger can feed a verbose
   console and a warnings-only audit sink.
6. Formatters are pluggable per handler; at minimum a human-readable pattern formatter and a JSON
   formatter.
7. An exception raised inside a handler is contained: it is counted, the remaining handlers still
   run, and the caller sees nothing.
8. An async handler decorates any handler, delivering records on a background worker in batches,
   with a bounded queue, an explicit drop count, and a `flush` that blocks until drained.
9. Shutdown flushes and closes every handler exactly once, even when one handler is attached to
   several loggers.

### Non-functional

A suppressed call must be close to free - one integer comparison against a cached level, with no
record allocation and no string formatting. Emission must be thread-safe: many threads log
concurrently and no line may be interleaved with another. The async path must never block a
producer, which means a bounded queue and a drop policy rather than backpressure. Timestamps come
from an injected clock, so tests are deterministic and a future move to a coarse cached clock is a
one-line change.

### Out of scope

File appenders with size or time based rotation, compression and retention (the sink is a
callable, so a rotating file writer is a sink concern), configuration from YAML or environment
variables, exception traceback capture and chaining, distributed trace and span correlation
beyond passing them as context, sampling by trace ID, and the network protocols a real shipper
would speak.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Level` | IntEnum of severities; ordering makes filtering a comparison |
| `LogRecord` | Immutable event: timestamp, level, logger name, message, context, thread |
| `Formatter` | Abstract record-to-string strategy |
| `PatternFormatter` | Human-readable line from a `str.format` template |
| `JsonFormatter` | One JSON object per line for machine ingestion |
| `Filter` | Abstract predicate applied by a handler after the level check |
| `NameFilter` | Accepts records whose logger name matches a prefix |
| `RateLimitFilter` | Caps records per logger per window using the injected clock |
| `Handler` | Base appender: owns level, formatter and filters; `handle` guards `emit` |
| `StreamHandler` | Writes formatted lines to any callable sink, serialised by a lock |
| `CollectingHandler` | Keeps records in memory with an optional capacity |
| `AsyncHandler` | Decorator: bounded queue plus a batching worker thread |
| `Logger` | Node in the dotted-name tree; level inheritance and record dispatch |
| `LoggerManager` | Interns loggers, materialises ancestors, owns the clock and shutdown |
| `ManualClock` | Deterministic clock used by the demo |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

There are two distinct callers here and the contract is different for each: **application code**,
which only ever calls `debug`/`info`/`error`, and **configuration code**, which runs at startup and
wires levels and appenders.

### `manager.get(name) -> Logger`
- **Guarantees** interning: two calls with the same dotted name return the **same object**, and the
  ancestors implied by the name are materialised at the same time. This is what makes configuration
  order-independent — a module that grabs `app.db.pool` at import time and a config block that
  lowers `app.db` at startup see the same objects whichever ran first.
- Safe to call concurrently; the racing case still yields one object per name.

### `logger.log(level, message, **context) -> None` and the level shorthands
The only call application code makes. There is no return value and there is no error path.
- **Guarantees** a suppressed call costs one comparison against the effective level. **No record is
  allocated, no clock is read, no string is formatted.** What it cannot do is stop the caller from
  evaluating arguments — `logger.debug(f"state={expensive()}")` pays in full before `log` is
  entered, which is what `is_enabled_for` exists to let you avoid.
- **Guarantees it never raises.** A handler whose sink is broken is counted on that handler's
  `errors` and the remaining handlers still run, including the ancestors'. A logging call can never
  fail the request that made it.
- **Guarantees** the record is offered to this logger's handlers in attachment order, then to each
  ancestor's, up to the root — unless a logger on that path has `additive = False`, which stops
  propagation *at that logger*, ancestors included.
- **No deduplication.** A handler attached to both `app` and the root receives the record twice.
  That is the caller's configuration mistake to avoid, not something the framework detects.
- `context` is arbitrary keyword data carried through to the formatter verbatim. It is not merged
  with a parent's context and it is not validated.

### `logger.set_level(level | None) -> Logger`
`None` is not "no logging" — it means **inherit**, and it is how you undo an override. The
effective level is the nearest ancestor with an explicit level, and the root's default is `INFO`.
- **Guarantees** the change is visible to every descendant that has not set its own level, without
  enumerating them.

### `handler.add_filter(f)` / `handler.level`
- **Guarantees** ordering: the handler's own level is checked first, then every filter must pass.
  A handler's level is independent of the logger's — a record that survived the logger can still be
  dropped here, which is how one logger feeds a verbose console and a warnings-only audit sink.

### `AsyncHandler(delegate, capacity=1024, batch_size=16)`
- **Guarantees `emit` never blocks the producer.** Ever. That is the entire reason it exists.
- **When the queue is full, records are dropped**, not queued and not backpressured. This is a loss
  of data by design, and it is observable: `dropped` counts it. A caller who cannot tolerate loss
  must not use this handler.
- `flush()` blocks until everything **queued at the time of the call** has been delivered. It is
  not a barrier — records enqueued by other threads while it runs may or may not be included.
- `close()` waits for the worker with a **timeout** and then gives up; the worker is a daemon
  thread, so a process that exits without shutting down loses whatever was still queued.

### `manager.shutdown() -> None`
- **Guarantees** each distinct handler is flushed and closed **once per call**, even when the same
  handler object is attached to several loggers.

### Read-only views
`logger.effective_level`, `logger.is_enabled_for(level)`, `manager.names()`, `handler.errors`,
`AsyncHandler.dropped`. Each is a snapshot read on live mutable state — `dropped` and `errors` are
counters that keep moving, so treat them as monotonic gauges to alert on, never as a value to
compare and act upon.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — one global logger, one threshold

A module-level `log(level, message)` that formats a line and prints it if `level >= MINIMUM`. One
line per call site, nothing to configure, and genuinely where most services start.

**What breaks.** The connection pool misbehaves and you want `app.db` at DEBUG. The only knob is
global, so you also get DEBUG from the HTTP layer, the serializer and the cache — the three lines
you needed arrive inside forty thousand you did not. Severity cannot express *which part of the
program*.

### V2 — a tree of named loggers

`LoggerManager` interns loggers by dotted name and materialises ancestors, so `app.db.pool` creates
`app` and `app.db`. `level = None` means inherit, and records walk up the parent chain so one root
handler still catches everything. Setting `app.db` to DEBUG leaves `app.api` at INFO.

**What breaks.** Routing stays all-or-nothing. Ops wants WARNING and above as JSON in an audit
buffer while the console keeps human lines; a retry loop emits ten identical warnings a second; and
a sink raising `RuntimeError("disk full")` takes down the request that was merely logging.

### V3 — the handler owns policy and failure

Each `Handler` carries its own `level`, `Formatter` and list of `Filter`s; `handle` checks all
three, then calls `emit` inside a `try` that counts the failure. `RateLimitFilter` keeps 3 of 10
retry warnings, `NameFilter` scopes by prefix, and the broken handler's error never reaches
`api.error`.

**What breaks.** `emit` still runs on the caller's thread, so two hundred job lines are two hundred
synchronous writes inside the request and one slow fsync is a latency spike.

### V4 — asynchrony as a wrapper, not a mode

`AsyncHandler` implements `Handler` and holds one, so any existing handler becomes async by
wrapping. A bounded queue feeds a batching worker; `flush` joins the queue and `close` drains it.

**What it costs.** Delivery becomes lossy on purpose: capacity 5 with 12 offered drops 7 rather
than stalling the producer, and the burst most worth reading is the one most likely dropped. It
also buys a lifecycle — `LoggerManager.shutdown` must close each handler exactly once by identity,
because unflushed records vanish on exit.

## Design patterns

**Composite** is the logger tree. `Logger` holds a parent reference and the manager builds the
tree from dotted names, so `app.db.pool` is structurally a leaf under `app.db`. The composite is
what makes both inheritance directions work: levels resolve upward, records propagate upward, and
neither needs a registry scan.

**Chain of Responsibility** is `_dispatch`. The record walks from the emitting logger to the root,
and each node gets a chance to handle it. Unlike the classic form, the chain does not stop at the
first handler - logging deliberately wants every interested appender to see the record - but the
`additive` flag gives a logger the classic "consume it here" behaviour, which is how you keep a
noisy subsystem out of the shared console.

**Strategy** appears twice. `Formatter` decides how a record becomes text and is set per handler,
so the same record leaves the process as an aligned console line and as a JSON object at the same
time. `Filter` decides whether a record survives beyond the level check; `NameFilter` and
`RateLimitFilter` are unrelated policies that compose because the handler simply requires all of
them to pass.

**Decorator** is `AsyncHandler`. It is a `Handler` that wraps a `Handler` and adds asynchrony
without knowing anything about the delegate, which means any current or future appender becomes
async by being wrapped. This is why the queue lives in the decorator rather than in a base class:
handlers that do not need it pay nothing.

**Registry** is `LoggerManager`. Interning by name is what makes configuration order-independent -
a module that grabs its logger at import time and a config block that lowers `app.db` at startup
see the same object regardless of which ran first.

**Template Method** is `Handler.handle`. The base class fixes the sequence - level check, filter
chain, guarded `emit` - and subclasses supply only `emit`. That is what guarantees no subclass can
forget the exception isolation.

## Key decisions and trade-offs

I chose level inheritance up the tree over an explicit level on every logger. Inheritance means an
operator changes one node and the whole subtree follows, which is the single most valuable
operational feature a logging library has. The cost is that `effective_level` walks the ancestor
chain on every call - three or four pointer hops, cheap but not free. Real implementations cache
the resolved level per logger and invalidate the cache on any configuration change; I would add
that the moment logging showed up in a profile, and the invalidation is a tree walk from the
changed node, which is why the parent pointers alone are not enough - you need children too.

I chose a bounded queue with a drop counter over an unbounded queue or a blocking put. An
unbounded queue turns a slow sink into an out-of-memory crash, and a blocking put turns a slow
sink into a latency outage in the request path. Dropping is the only option that degrades rather
than fails, and exposing `dropped` as a counter means the loss is observable instead of silent. I
would flip to blocking only for audit logs with a legal retention requirement, and then I would
say clearly that the service is now only as available as its log sink.

I chose to keep the message a plain string with structured context as keyword arguments, rather
than printf-style lazy interpolation. Structured context survives into JSON without re-parsing,
which is what a log pipeline actually wants, and it means the message string is a stable
identifier you can group by. The trade-off is that callers who want interpolation must pay for it
at the call site, which reintroduces the cost that lazy formatting was meant to avoid - so the
level guard runs before anything else in `log`, and the documented rule is that expensive context
belongs behind `is_enabled_for`.

I chose per-handler locks over one global lock. The contended resource is the sink, not the tree,
and two handlers writing to different destinations have no reason to serialise. `StreamHandler`
locks around the sink call so a line is atomic; `CollectingHandler` locks around list mutation;
`AsyncHandler` needs no lock on the emit path at all because `queue.Queue` is already
thread-safe. `LoggerManager` holds an `RLock` only for creation, which is rare and recursive
because creating `app.db.pool` creates its ancestors.

I chose to swallow handler exceptions and count them rather than let them propagate or install a
global error hook. A logging call is not part of a request's business logic and must never be able
to fail it. Counting rather than silently ignoring is the compromise: `handler.errors` is
inspectable, and a monitoring system can alert on it. The refinement in a real library is a
last-resort stderr write with its own rate limit, because a handler that fails on every record
should be noticed once, not a million times.

## Concurrency and failure modes

The shared mutable state is the logger registry, each handler's sink, and the async queue.
Creation races are handled by the manager's lock: two threads asking for `app.db.pool`
simultaneously get one object, and the recursive ancestor creation is safe because the lock is
reentrant. Emission races are handled per handler, which keeps the hot path lock-free except for
the one lock the destination genuinely needs.

Configuration is deliberately not locked. Setting a level or appending a handler while another
thread is logging is a data race in the strict sense; in practice it is benign because
`self.handlers` is a list appended to and iterated, and Python's GIL makes those operations
atomic enough that a concurrent reader sees either the old or the new list contents. On a runtime
without that guarantee I would swap the list rather than mutate it - copy, append, assign - which
gives readers a consistent snapshot with no lock.

The async handler's failure modes are the interesting ones. Records queued but not yet drained are
lost if the process dies, which is why `shutdown` exists and why `flush` blocks on `queue.join()`
rather than sleeping. The worker is a daemon thread, so a process that exits without calling
shutdown will lose the tail of the buffer - a deliberate choice, since the alternative is a
non-daemon thread that can hang exit forever on a wedged sink. If the delegate handler blocks
indefinitely, `close` gives up after a timeout instead of hanging, and the queued records go with
it.

The subtler bug the batching worker has to avoid is `task_done` accounting. Every item taken from
the queue must be marked done exactly once, including on the shutdown path, or `flush` blocks
forever. That is why `_drain` calls `task_done` per record rather than per batch, and why the
shutdown sentinel drains the partial batch it interrupted before returning.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** The async handler's shutdown. The worker takes records off the queue in
> batches; if the shutdown sentinel arrives mid-batch and the partially assembled batch is
> abandoned without marking every item taken as done, `flush()`'s `queue.join()` blocks forever and
> the process hangs on exit. No happy-path demo produces it — it needs a shutdown that races a
> partly-filled batch. The companion decision is what a *full* queue does: dropping with a visible
> counter, blocking the request thread, or growing until the process dies.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Loggers are named and interned, records reach a handler, and a level below the threshold produces no output.
- Level is an ordered enum so filtering is a comparison, and a record is a value object rather than a pre-formatted string.

### Senior — expected
- The level guard runs before the record is built — no timestamp, no dict, no formatting on a suppressed call.
- Level resolution walks *up* the tree and record propagation walks *up* the tree, and `set_level(None)` means inherit rather than silence.
- A handler exception is contained and counted; the remaining handlers on the chain still run and the caller sees nothing.
- The async path is a decorator over an ordinary handler with a **bounded** queue, so any present or future appender becomes async by being wrapped and none of them can OOM the process.

### Staff — differentiators
- States the drop-versus-block trade explicitly and names the one case that flips it — audit logs with a retention obligation — while admitting that makes the service only as available as its log sink.
- Notices that a handler attached at both a logger and its ancestor duplicates output, and decides whether that is the framework's problem or the operator's.
- Points at `effective_level` walking the ancestor chain per call as the first thing to cache, and identifies the hard part as invalidation — which needs child pointers, not just parent pointers.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×2 | | |
| 3 | Concurrency / atomicity | ×3 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×3 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Formatting the message before checking the level. `logger.debug(f"state = {expensive()}")` costs
full price even when debug is off, and no framework can save a caller who does that - but a
framework that formats internally before its own level check makes it unavoidable.

Making the level check walk the ancestor chain twice, once in `is_enabled_for` and again inside
the record construction. Resolve it once per call.

Letting propagation duplicate output. If a handler is attached to both `app` and the root, a
record from `app.api` reaches it twice. Real frameworks hit this constantly; the fix is either
non-additive loggers or handler identity checks, and the design should say which it uses.

Building the hierarchy with string splitting at emit time instead of parent pointers at creation
time. Recomputing ancestors per record is pure waste in the hottest path in the library.

An unbounded async queue. It looks like the safe choice - no records lost - and it converts a slow
disk into an OOM kill.

Forgetting `task_done`, or calling it once per batch, so `flush` deadlocks. This is the single
most common bug in a hand-rolled async appender.

Sharing one `Formatter` instance that holds mutable state. Formatters here are frozen dataclasses
for exactly this reason; a formatter that caches the last timestamp string is a classic source of
corrupted output under concurrency.

Putting the filter list on the logger instead of the handler, or the level on only one of them.
Both need both: the logger level is the cheap global gate, the handler level is what lets one sink
be quieter than another.

## Follow-up questions

1. **How do you make the level check free?** Cache the resolved effective level on each logger and
   invalidate the subtree when any ancestor's level changes. That requires child pointers in
   addition to parent pointers, and a version counter on the manager is a simpler approximation:
   bump it on any config change, and each logger recomputes lazily when its cached version is
   stale.
2. **How would you add a rotating file handler?** It is a `StreamHandler` whose sink owns a file
   object, tracks bytes written, and swaps files when it crosses a threshold. Wrap it in
   `AsyncHandler` so the rename and reopen never happen on a request thread.
3. **How do you correlate logs across services?** Put trace and span IDs into a context-local
   (`contextvars`, which propagates across await boundaries) and have the logger merge them into
   every record's context. A `TraceFilter` can then sample: keep all records for a sampled trace,
   drop debug records for the rest.
4. **What happens when the log sink is slower than the producers, permanently?** The queue fills,
   the drop counter climbs, and the service stays up. The right response is to alert on the drop
   counter and to degrade the level programmatically - a self-adjusting handler that raises its
   own level when the queue stays above a watermark.
5. **How would you support per-request buffering, where you keep debug records but only emit them
   if the request fails?** A `CollectingHandler` with a capacity, scoped to the request context,
   plus a decision at the end: on success discard, on failure replay the buffer into the real
   handler. This is the pattern that gives you debug detail without debug volume.
6. **How would you test a logging framework?** Inject the clock and use `CollectingHandler` as the
   assertion surface - the demo does exactly this. For the async path, assert on `flush` followed
   by record count rather than sleeping, and test the drop path by constructing the handler with
   the worker unstarted, which is deterministic.
7. **Two threads log to the same `StreamHandler`. What guarantees do you give?** Each formatted
   line is written atomically, so lines never interleave. Ordering between threads is queue
   arrival order, not wall-clock order of the calls, and once `AsyncHandler` is involved even
   that is only per-thread. Say so, because people assume global ordering and are wrong.
8. **How would you let operators change levels at runtime?** An admin endpoint that calls
   `manager.get(name).set_level(level)`. Because loggers are interned and levels are inherited,
   that one call is the entire feature - which is the payoff for the hierarchy.

## Complexity

`get(name)` is O(depth) on first call, creating the missing ancestors, and O(1) afterwards from
the dictionary. `effective_level` is O(depth), typically two to four hops; with caching it is
O(1) amortised.

A suppressed call is O(depth) for the level resolution and allocates nothing. An emitted call
costs one record allocation plus O(depth * handlers per logger) for dispatch, and each handler
costs O(filters) plus the formatter, which is O(message length) for both formatters.

`AsyncHandler.emit` is O(1) - one bounded queue put, never blocking. The worker amortises delivery
over batches of up to `batch_size`, so the number of sink calls falls by that factor. `flush` is
O(queued records). Space is O(loggers) for the registry, O(capacity) for the async queue, and
O(records) for `CollectingHandler` unless a capacity is set, in which case it is O(capacity).

## Run it

```bash
python3 problems/logging-framework/solution.py
```

The demo builds an `app.api` / `app.db.pool` hierarchy on a deterministic clock, shows a child
inheriting the root's INFO level and then one subtree being lowered to DEBUG in isolation, attaches
a warnings-only JSON audit handler alongside the console, rate-limits a retry loop down to three
records out of ten, proves that a handler raising `RuntimeError` neither reaches the caller nor
stops the other handlers, drains two hundred records through the async handler, and finishes by
overflowing a five-slot queue to show seven records dropped with no producer blocked.
