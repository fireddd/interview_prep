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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Context` | The unit of work in flight: payload, free-form state, result, trail |
| `Middleware` | Interface for one layer: `(ctx, next) -> ctx` |
| `FunctionMiddleware` | Adapter making a plain function into a named stage |
| `Terminal` | The innermost layer; ignores `next` and produces the result |
| `Phase` | Named ordering bands that decide composition order |
| `Stage` | A middleware plus its phase and insertion sequence |
| `Pipeline` | Folds stages into one callable; is itself a `Middleware` |
| `PipelineBuilder` | Collects stages, enforces ordering and terminal invariants, builds |
| `TracingMiddleware` | Outermost observation, timing via an injected clock |
| `ErrorMiddleware` | Converts exceptions and loud short-circuits into results |
| `AuthMiddleware` | Guard that short-circuits by returning |
| `RateLimitMiddleware` | Token bucket guard that short-circuits by raising |
| `CacheMiddleware` | Skips everything inward on a hit |
| `ShortCircuit` | Control-flow exception carrying the context that stopped |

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

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — a list of before and after hooks

`for h in hooks: h.before(ctx)`, call the handler, then the same list in reverse for `after`. It is
easy to read, easy to test, and every stage is obviously independent.

**What breaks.** A stage cannot decline to run what comes after it. `CacheMiddleware` on a hit must
skip everything inward; `AuthMiddleware` must reject before the expensive work; a retry must run
the remainder twice. None is expressible with before/after, and all three are why anyone builds
this.

### V2 — each stage calls the next one

Give every stage `(ctx, next) -> ctx` and let it decide. A dispatcher holds the stage list and an
index; `next` bumps the index and invokes `stages[i]`. Short-circuiting is now just not calling
`next`.

**What breaks.** The index is shared state across one invocation. A retry stage that calls `next`
twice advances the cursor twice, so the second attempt starts one stage further in and the terminal
never runs. The bug only appears for the exact feature the redesign was for.

### V3 — fold the stages into closures

`_compose` walks the list in reverse and wraps each stage around the chain already built, so each
closure captures its own successor and there is no cursor to corrupt. `Pipeline` is itself a
`Middleware`, so a pipeline nests inside another one.

**What breaks.** Order is registration order, which is import order, which is whichever module
loaded first. Error-inside-tracing and tracing-inside-error produce different telemetry, and a
cache outside a rate limiter means hits stop consuming tokens. A pipeline assembled with two
terminals, or a terminal in the middle, also fails on its first production request rather than at
build time.

### V4 — a builder that sorts, validates and books

`PipelineBuilder` collects `Stage`s carrying a `Phase` and sorts by phase then insertion — you
cannot sort a list you have already folded, which is the whole reason collection and composition
are separate. The one-terminal, terminal-innermost invariants are checked at `build()`.
`Pipeline._link` does the trail enter/exit in a `finally`, so "every stage entered is exited" is
structural. `Context.with_state` copies the state dict but shares the trail: a cleaned payload goes
inward without outer stages seeing it, while diagnostics still describe one request.

**What this costs.** N stack frames per invocation and a traceback that is a wall of `call` frames.
A stage that forgets to call `next` truncates the pipeline in total silence. And supporting both
short-circuit styles — `AuthMiddleware` returns, `RateLimitMiddleware` raises `ShortCircuit` —
means "did something stop this" has two answers to look for.

## Design patterns

**Chain of Responsibility, built by folding.** `Pipeline._compose` walks the stage list in reverse
and wraps each stage around the chain already built. The result is a single closure. Folding
rather than iterating with an index is not a style preference: an index-based dispatcher has a
shared cursor, so a stage that calls `next` twice — a retry — either double-advances or needs a
per-call cursor object. The fold has neither problem, because each closure captures exactly its
own successor.

**Decorator.** Every stage decorates the remainder of the pipeline. The type of `next` is the same
as the type of the whole composed pipeline, which is why the pattern composes without limit.

**Composite.** `Pipeline` extends `Middleware`, so a pipeline is a legal stage of another pipeline.
The demo nests one inside another. This is what lets an application assemble a global pipeline out
of per-concern sub-pipelines — "the auth pipeline", "the observability pipeline" — without a
second concept for "group of middleware".

**Builder.** `PipelineBuilder` separates collecting stages from composing them, which is what makes
phase-based sorting possible at all: you cannot sort a list you have already folded. It is also
where the invariants live — one terminal, terminal innermost — so an invalid pipeline cannot be
constructed rather than failing on the first request.

**Strategy.** Each concrete middleware is a strategy for one concern, selected by putting it in the
builder. Adding compression, request signing or a circuit breaker is a class plus a `use()` call.

**Template Method, lightly.** `Pipeline._link` owns the trail bookkeeping — enter before, exit in a
`finally` — so the "every stage entered is exited" property is structural rather than something
each middleware author must remember. Individual middleware contains no bookkeeping at all.

## Key decisions and trade-offs

I chose the onion (`next` owned by each stage) over before/after hook lists, because
short-circuiting, caching and retry are inexpressible with hooks and are the reason the pattern
exists. The cost is stack depth — N frames per request, and a traceback from a deep pipeline is a
wall of `call` frames — and the fact that a stage that forgets to call `next` silently truncates
the pipeline. Hooks are easier to read and strictly less powerful; I would use them only where the
stage set is fixed and no stage ever needs to skip the rest.

I chose phase-based ordering over registration order. Two modules registering stages have no
reliable relative order, and the difference between error-inside-tracing and
tracing-inside-error is a real observability difference. Named phases also document intent: a
reader can see that guards run before transforms because rejecting early is cheaper. The cost is a
shared enum that someone must own, and the escape hatch — insertion order within a phase — is
where the remaining ambiguity lives.

I chose to support both styles of short-circuit and to demonstrate the difference. `AuthMiddleware`
returns without calling `next`, so every outer stage runs its post-processing normally; that is
the right default. `RateLimitMiddleware` raises `ShortCircuit`, which unwinds to the error stage;
that is right when the decision needs to escape several layers at once. Having only the raising
form makes short-circuiting expensive and skips outer post-processing; having only the returning
form makes deep short-circuits awkward. The trade is that "did this stage stop the pipeline" now
has two answers to look for.

I chose to make `Context.with_state` and `with_payload` copy the state dict but *share* the trail
list. Copying state is what lets `normalise` hand a cleaned payload inward while the outer stages
still see the original — the demo asserts this. Sharing the trail is deliberate in the other
direction: diagnostics describe the request, not a particular copy of it, and a forked trail would
be useless for reading the onion. That asymmetry is the kind of thing worth saying out loud rather
than leaving for someone to discover.

I chose a free-form `state` dict over typed context fields. Typed fields are better in every way
except the one that matters: a middleware written by another team cannot add one without editing a
shared class, which turns the pipeline into a coupling point. In a typed language I would use a
key-based context (`ctx.get(UserKey)`) to get both properties; the dict is the Python-shaped
version of the same idea.

## Concurrency and failure modes

The composed pipeline is a pure closure over immutable stage references, so running it from many
threads is safe — there is no cursor, no per-run state on the `Pipeline`, and each invocation gets
its own `Context`. That is a property of the fold and it is worth stating explicitly, because the
index-based alternative does not have it.

The stages themselves are where the races are, and the file is honest about which. `CacheMiddleware`
and `RateLimitMiddleware` hold shared mutable state — a dictionary and a token count — that every
thread touches. The token bucket in particular does read-modify-write on `_tokens` and `_last`
with no lock, so under concurrency it will admit more requests than its capacity. A `Lock` around
the bucket update is the correct fix and is one line; I left it out because the point of this
problem is composition, and the Rate Limiter problem covers the bucket properly. The clock is
injected rather than called inline, which is both better design and what makes the demo's refill
assertion deterministic.

Ordering failures are the interesting ones. Because `envelope` sits inside `ErrorMiddleware`, a
500 produced by the error stage is not wrapped by the envelope — the demo prints this. Whether
that is correct depends on whether your error responses should share the success envelope, and the
fix is a phase change, not a code change, which is exactly the property phases exist to give you.
Similarly, the rate limiter sits outside the cache, so cache hits still consume tokens; swapping
their phases changes the product behaviour and nothing else.

What still breaks. A stage that forgets to call `next` truncates the pipeline silently, and there
is no way to distinguish that from a deliberate short-circuit — a stricter design would have
stages return an explicit `Continue`/`Stop`. A stage that raises during its post-processing
(after `next` returned) unwinds past stages that already believe they succeeded. `Pipeline.run`
installs a terminal that raises if anyone calls `next` past the end, which turns "one stage too
many" into a clear error rather than a `None`. And nothing bounds recursion depth, so a
pathologically nested pipeline will hit Python's stack limit.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A stage short-circuiting before the terminal is ever reached — a cache hit, or
> auth rejecting — while every stage outside it still runs its post-processing and its exit still
> mirrors its entry. The index-driven version of this passes a happy-path demo and then breaks the
> day someone adds a retry stage that calls `next` twice.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Stages compose into one callable and run in a defined order around a handler.
- A stage is an object with one method and the context is a real type, rather than a dict passed
  by convention with fields nobody declared.

### Senior — expected
- Composition is a right fold of closures, not an index-driven loop, so a stage may call `next`
  more than once and the composed pipeline is safe to share across threads.
- Ordering is a declared phase per stage, not registration order — so a stage's position does not
  depend on which module imported first.
- Enter/exit bookkeeping lives in the composer, so the mirror property survives an inner stage
  raising.
- The terminal is a middleware that ignores `next`, which removes the `if last` branch from the
  composer and turns "no terminal" into a detectable condition instead of a `None`.

### Staff — differentiators
- Supports both short-circuit styles — returning and raising — and says when each is correct,
  rather than picking one and calling it the pattern.
- Says out loud that a forgotten `next` is indistinguishable from a deliberate stop, and prices the
  alternative: stages returning an explicit `Continue`/`Stop`.
- Names which shared state actually races — the token bucket and the cache dict, not the composed
  chain — instead of defensively locking everything.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×3 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Iterating a list with an index instead of folding closures. It looks equivalent, and it breaks the
moment a stage calls `next` twice, which is exactly what retry middleware does.

Putting the error handler outside everything including tracing, so the trace never records the
failure — or inside the stage that throws, so it never catches it. Error middleware belongs
outside everything that can throw and inside everything that must observe.

Mutating the shared context in place and being surprised that an outer stage sees the inner
stage's edit. Copy-on-write for the state the outer stages care about is the fix, and it needs a
decision, not an accident.

Deriving order from registration. Works in one file; breaks the first time two modules register
independently.

Making the terminal handler a special case in the composer — `if i == len - 1: call handler`.
Modelling it as a middleware that ignores `next` removes the branch and makes "no terminal" a
detectable condition.

Short-circuiting by raising a bare exception. Then the error stage cannot tell a deliberate
rejection from a bug, and both get logged as errors. `ShortCircuit` carries the context and the
reason for exactly this reason.

Building the chain per request. It is pure overhead: the composition depends only on the stage
list, which does not change between requests.

## Follow-up questions

1. **How would you make this async?** `Next` becomes `Callable[[Context], Awaitable[Context]]` and
   every stage becomes a coroutine. The fold is character-for-character the same, which is the
   strongest evidence the shape is right. Mixing sync and async stages requires either a thread
   pool bridge or a rule that a pipeline is uniformly one or the other.
2. **How would you add per-stage timeouts?** A wrapper middleware that races `next` against a
   timer — trivial in the async version, and requiring a thread or a signal in the sync one, which
   is a good illustration of why frameworks migrate to async for this.
3. **How do you express that stage A must run before stage B without a global phase enum?**
   Declare `before`/`after` constraints per stage and topologically sort at build time. That is
   strictly more expressive; phases are the cheap 90% version, and a cycle in the constraints
   becomes a build error.
4. **How would you support branching — different sub-pipelines by payload type?** A dispatch
   middleware holding a map from predicate to `Pipeline` and calling the matching one. Because a
   pipeline is a middleware, no new abstraction is needed.
5. **How do you propagate a correlation id into logs from stages that never see the context?**
   A `ContextVar` set by the outermost stage. It is the async-safe replacement for a thread-local
   and it survives across `await` points, unlike a thread-local.
6. **What if a stage needs to modify the result on the way out but only on success?** That is the
   code after `next(ctx)`, guarded by a check on the result — or a small `AfterSuccess` helper
   middleware so the intent is declarative. `envelope` in this file is that shape.
7. **How would you test a single middleware?** Compose it with a stub `next` that records what it
   received and returns a fixed context. Because `next` is just a callable, no framework or mock
   library is needed — that testability is a direct consequence of the signature.
8. **What changes if stages can be added at runtime?** The composed closure has to be rebuilt and
   published atomically; readers keep using the old closure until the swap. That is a
   copy-on-write publish of one reference, which is much simpler than locking the stage list.

## Complexity

Composition is O(N) closures for N stages and happens once at build time; the builder's sort adds
O(N log N). An invocation costs O(N) function calls plus whatever the stages do, and the constant
matters — this is a hot path, so the design keeps per-call allocation to the context copies stages
explicitly request. `with_state` and `with_payload` are O(len(state)) because the dict is copied;
a persistent map would make it O(log n) if contexts grew large, which they do not. Space is O(N)
for the composed chain, O(N) stack frames per in-flight request, and O(1) context objects per
stage that copies.

## Run it

```bash
python3 problems/middleware-pipeline/solution.py
```

The demo registers eight stages in deliberately scrambled order and shows the phase sort producing
the intended onion, then runs a request through and prints the entry/exit trail, asserting that
exits mirror entries. It then exercises each composition mechanic in turn: `normalise` handing a
modified context inward while outer stages keep the original, caching skipping everything inward,
auth short-circuiting by returning while the outer tracing stage still records, a token bucket
short-circuiting by raising into the error stage and recovering after an injected clock advance,
and an exception from the handler becoming a 500. It closes by nesting one pipeline inside another
and rejecting two invalid pipelines at construction time.
