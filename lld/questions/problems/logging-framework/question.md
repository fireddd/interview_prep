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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
