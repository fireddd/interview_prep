# Middleware Pipeline

> Compose independent stages into an onion where each one wraps the next, and get ordering,
> short-circuiting and error handling as properties of the composition rather than as conventions.

**Archetype:** Parser / Framework · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/middleware-pipeline)

## Problem


You have a unit of work — an HTTP request, a message off a queue, a build step — and a list of
concerns that must run around it: tracing, error translation, authentication, rate limiting,
payload normalisation, caching. Each concern is independently written, independently tested, and
independently deployable. The design question is how they combine.

The naive answer is a list you iterate: run each `before` hook, call the handler, run each `after`
hook. It works until a stage needs to *not* call the handler. Caching wants to skip everything
inward on a hit. Auth wants to reject before the expensive work. A retry wants to invoke the rest
of the chain more than once. None of these are expressible with before/after hooks, and all of
them are trivial if each stage owns the call to the next one. That is the onion: everything before
`next(ctx)` runs outside-in, everything after runs inside-out, and the whole thing is one
function.

The second half of the problem is context propagation and ordering. Stages need somewhere to put
information for stages further in — the authenticated user, a tenant id, a correlation id — without
every team editing a shared struct. And the arrangement of stages is semantic, not cosmetic: an
error stage placed inside a tracing stage produces different telemetry than one placed outside,
and a rate limiter placed inside a cache means cache hits do not consume tokens. If ordering
comes from registration order, then which module imported first decides your production
behaviour.

## Requirements


### Functional

1. A stage is `(Context, Next) -> Context`; the composition of stages is itself a stage.
2. Composing a list of stages yields one callable, with the first stage outermost.
3. A stage may short-circuit — return without calling `next` — and the stages outside it still run
   their post-processing.
4. A stage may also short-circuit loudly by raising, and an error stage further out converts that
   into a result.
5. An error stage catches exceptions from anything inside it and turns them into a normal return.
6. Stages carry a declared phase; the builder sorts by phase, then by insertion order within the
   phase.
7. The context carries free-form state, and a stage may hand a modified context inward without the
   outer stages seeing the modification.
8. Every stage that was entered is exited, in mirror order, even when an inner stage raises.
9. Construction-time validation: exactly one terminal, and it must be innermost.

### Non-functional

Composition happens once at build time, not per invocation, so the per-request cost is N function
frames and nothing else. The fold must be re-entrant: a stage calling `next` twice must work, so
there can be no shared cursor or index. Ordering must be deterministic and independent of import
order. Stages are stateless with respect to the pipeline; any state they keep is their own problem
and is called out as such.

### Out of scope

Not an HTTP framework: routing, request parsing and view rendering are the MVC Framework problem
and are deliberately absent here. No async or streaming stages, no per-stage timeouts or
cancellation, no distributed tracing propagation, no dynamic reconfiguration of a running
pipeline. Concurrency safety of individual middleware instances is discussed but not implemented.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

Two callers: the application assembling a pipeline, and the stage author writing one layer.

### `PipelineBuilder.use(middleware, phase=Phase.TRANSFORM) -> PipelineBuilder` / `.terminal(handler, name='handler')`
- **Guarantees** composition order is by declared phase first, insertion order second — never by
  which module imported first. Registration order matters only *within* a phase, and that is
  exactly the guarantee worth promising: two teams adding stages independently still get the same
  onion.
- Fluent; both return the builder.

### `PipelineBuilder.build() -> Pipeline`
- **Guarantees** composition happens **once**, here. The per-invocation cost is N function frames
  and nothing else; building the chain per request is pure overhead.
- **Raises** `StageOrderError` for more than one terminal, or for a terminal that is not innermost.
  An invalid arrangement cannot be constructed rather than failing on the first request.
- A pipeline with **no** terminal builds successfully; the failure surfaces at `run`. That is the
  one construction-time check the builder does not make.

### `Pipeline.run(ctx) -> Context`
- **Raises** `TerminalMissingError` when the pipeline has no terminal, and again if a stage calls
  `next` one time past the end — "one stage too many" is an error rather than a `None` leaking out.
- **Guarantees re-entrancy.** The composed pipeline is a closure over immutable stage references
  with no cursor and no per-run state, so it is safe to invoke from many threads *and* safe for a
  stage to call `next` more than once. That second property is what makes retry middleware possible
  at all, and an index-driven composer does not have it.
- **Guarantees** every stage entered is exited, in mirror order, even when an inner stage raises.
  The bookkeeping is structural — no middleware author writes any of it.
- **Guarantees nothing about the stages' own state.** A stage holding a cache or a token count is
  shared across every invocation and is yours to make thread-safe; the pipeline will not do it for
  you.

### Middleware contract — `(ctx, nxt) -> Context`
- Everything before `nxt(ctx)` runs outside-in; everything after runs inside-out. There is no
  separate "process response" hook to keep in sync.
- **Short-circuit by returning** without calling `nxt`: every stage *outside* you still runs its
  post-processing normally. This is the right default.
- **Short-circuit by raising `ShortCircuit`**: unwinds to the nearest error stage, skipping the
  post-processing of everything in between. Right when a decision must escape several layers at
  once. `ShortCircuit` carries the stopping context and a reason, so an error stage can tell a
  deliberate rejection from a bug and not log both as errors.
- **Not detected**: a stage that forgets to call `nxt` truncates the pipeline silently and is
  indistinguishable from a deliberate short-circuit. A stage that raises during its
  post-processing, after `nxt` returned, unwinds past stages that already believe they succeeded.

### `Context.with_payload(payload) -> Context` / `Context.with_state(**updates) -> Context`
- **Guarantees the state dict is copied.** Hand a modified context inward and the outer stages
  still hold the original — that is the difference between "the auth stage saw the original path"
  and "everyone sees whatever the last stage did".
- **Guarantees the trail list is shared.** Deliberately asymmetric: diagnostics describe the
  request, not one copy of it, and a forked trail would be useless for reading the onion.
- Mutating `ctx.state` in place instead defeats both properties.

### Composition
A `Pipeline` **is** a `Middleware`, so a pipeline is a legal stage of another pipeline. "The auth
pipeline" and "the observability pipeline" need no second concept for a group of middleware.

### Read-only views
`ctx.trail` is the entered/exited log; `len(pipeline)` and iteration expose the composed stage
order, which is how you assert on ordering in a test rather than inferring it from output.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
