"""Composable middleware pipeline: onion composition, short-circuiting, error stages, ordering.

The central abstraction is Middleware — `(Context, Next) -> Context` — and the Pipeline that
folds a list of them into one callable. Composition is closed: a Pipeline is itself a Middleware,
so pipelines nest. Context propagates immutably-ish through the onion with scoped state.
Patterns: Chain of Responsibility (the fold), Decorator (each stage wraps the next), Composite
(a Pipeline is a Middleware), Builder (PipelineBuilder with ordering guarantees), Strategy.
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Callable, Iterator, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class PipelineError(Exception):
    """Base for pipeline construction and execution failures."""


class ShortCircuit(PipelineError):
    """Raised by a stage to abandon the rest of the pipeline while still unwinding the
    stages already entered. Distinct from a bug: carries the context that stopped."""

    def __init__(self, context: "Context", reason: str) -> None:
        super().__init__(reason)
        self.context = context
        self.reason = reason


class StageOrderError(PipelineError):
    """Two stages declared incompatible ordering, or a required stage is missing."""


class TerminalMissingError(PipelineError):
    """Ran a pipeline with no terminal handler at the centre of the onion."""


# ---------------------------------------------------------------------------
# Context: what flows through the onion
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Context:
    """One unit of work travelling through the pipeline.

    `state` is deliberately a plain dict rather than typed fields: middleware written by
    different teams needs somewhere to put things without editing a shared class. `with_*`
    helpers return copies so a stage can hand a modified context inward without mutating
    what the outer stages still hold — that is the difference between 'the auth stage saw
    the original path' and 'everyone sees whatever the last stage did'."""

    payload: Any
    state: dict[str, Any] = field(default_factory=dict)
    result: Any = None
    trail: list[str] = field(default_factory=list)

    def with_payload(self, payload: Any) -> "Context":
        # State is copied; the trail is shared on purpose. Diagnostics are per request,
        # not per copy, and a forked trail would be useless for reading the onion.
        return Context(payload, dict(self.state), self.result, self.trail)

    def with_state(self, **updates: Any) -> "Context":
        merged = dict(self.state)
        merged.update(updates)
        return Context(self.payload, merged, self.result, self.trail)

    def enter(self, name: str) -> None:
        self.trail.append(f">{name}")

    def exit(self, name: str) -> None:
        self.trail.append(f"<{name}")


Next = Callable[[Context], Context]


# ---------------------------------------------------------------------------
# Middleware
# ---------------------------------------------------------------------------


class Middleware(ABC):
    """One layer of the onion. Everything before `nxt(ctx)` runs outside-in; everything
    after runs inside-out. That symmetry is the entire value of this shape."""

    name: str = "middleware"

    @abstractmethod
    def __call__(self, ctx: Context, nxt: Next) -> Context: ...

    def __repr__(self) -> str:
        return f"{self.name}"


class FunctionMiddleware(Middleware):
    """Adapter so a plain function can be a stage without subclassing."""

    def __init__(self, fn: Callable[[Context, Next], Context], name: str | None = None) -> None:
        self._fn = fn
        self.name = name or getattr(fn, "__name__", "fn")

    def __call__(self, ctx: Context, nxt: Next) -> Context:
        return self._fn(ctx, nxt)


def middleware(name: str) -> Callable[[Callable[[Context, Next], Context]], Middleware]:
    """Decorator turning `def f(ctx, nxt)` into a named Middleware."""

    def wrap(fn: Callable[[Context, Next], Context]) -> Middleware:
        return FunctionMiddleware(fn, name)

    return wrap


class Terminal(Middleware):
    """The innermost layer: it has no `next` to call. Modelling it as a Middleware that
    ignores `nxt` keeps the fold uniform — no special case at the centre."""

    def __init__(self, handler: Callable[[Context], Any], name: str = "terminal") -> None:
        self._handler = handler
        self.name = name

    def __call__(self, ctx: Context, nxt: Next) -> Context:
        ctx.result = self._handler(ctx)
        return ctx


# ---------------------------------------------------------------------------
# Ordering
# ---------------------------------------------------------------------------


class Phase(IntEnum):
    """Named ordering bands. Stages sort by phase, then by insertion order within a phase,
    so two teams adding stages independently still get a defined arrangement — and nobody
    has to guess whether 5 comes before 10."""

    OBSERVE = 10      # tracing, metrics: outermost, sees everything including errors
    RECOVER = 20      # error translation: must be outside anything that can throw
    GUARD = 30        # auth, rate limit: reject early, before expensive work
    TRANSFORM = 40    # normalise payload
    CACHE = 50        # skip the terminal entirely on a hit
    EXECUTE = 60      # innermost decorations around the terminal


@dataclass(frozen=True, slots=True)
class Stage:
    """A middleware plus its declared position. Ordering is data, not call order."""

    phase: Phase
    sequence: int
    middleware: Middleware

    @property
    def name(self) -> str:
        return self.middleware.name


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------


class Pipeline(Middleware):
    """A composed sequence of middleware. Being a Middleware itself is the point: a
    pipeline can be a stage of another pipeline, so an application composes a global
    pipeline out of per-concern sub-pipelines without a new concept."""

    def __init__(self, stages: Sequence[Stage], name: str = "pipeline") -> None:
        self._stages = list(stages)
        self.name = name

    def __iter__(self) -> Iterator[Stage]:
        return iter(self._stages)

    def __len__(self) -> int:
        return len(self._stages)

    @property
    def order(self) -> list[str]:
        return [s.name for s in self._stages]

    def __call__(self, ctx: Context, nxt: Next) -> Context:
        """As a nested stage: run our onion, then hand the result to the outer `next`."""
        return nxt(self._compose(lambda c: c)(ctx))

    def _compose(self, innermost: Next) -> Next:
        """Fold right-to-left so the first stage ends up outermost. Each closure captures
        exactly one stage and the already-built remainder — no index arithmetic, no shared
        cursor, and therefore no re-entrancy problem when a stage calls `nxt` twice."""
        chain = innermost
        for stage in reversed(self._stages):
            chain = self._link(stage.middleware, chain)
        return chain

    @staticmethod
    def _link(mw: Middleware, nxt: Next) -> Next:
        """Trail bookkeeping lives here, not in each stage, so the mirror property —
        every stage entered is exited, innermost first — is structural rather than a
        convention every middleware author has to remember. The `finally` is what makes
        it hold when an inner stage raises."""

        def call(ctx: Context) -> Context:
            ctx.enter(mw.name)
            try:
                return mw(ctx, nxt)
            finally:
                ctx.exit(mw.name)

        return call

    def run(self, ctx: Context) -> Context:
        """Entry point for a top-level pipeline. Requires a terminal so that 'nobody
        handled it' is an error at compose time rather than a None at runtime."""
        if not any(isinstance(s.middleware, Terminal) for s in self._stages):
            raise TerminalMissingError(f"pipeline {self.name!r} has no terminal stage")
        return self._compose(self._no_more)(ctx)

    @staticmethod
    def _no_more(ctx: Context) -> Context:
        raise TerminalMissingError("a stage called next() past the terminal")


class PipelineBuilder:
    """Builder enforcing the ordering guarantees. Stages are stored with their phase and
    an insertion counter, and sorted once at build time — so registration order matters
    only within a phase, which is exactly the guarantee worth promising."""

    def __init__(self, name: str = "pipeline") -> None:
        self._name = name
        self._stages: list[Stage] = []
        self._counter = 0

    def use(self, mw: Middleware, phase: Phase = Phase.TRANSFORM) -> "PipelineBuilder":
        self._counter += 1
        self._stages.append(Stage(phase, self._counter, mw))
        return self

    def terminal(self, handler: Callable[[Context], Any], name: str = "handler",
                 ) -> "PipelineBuilder":
        return self.use(Terminal(handler, name), Phase.EXECUTE)

    def build(self) -> Pipeline:
        ordered = sorted(self._stages, key=lambda s: (s.phase, s.sequence))
        terminals = [s for s in ordered if isinstance(s.middleware, Terminal)]
        if len(terminals) > 1:
            raise StageOrderError(f"{len(terminals)} terminals: {[t.name for t in terminals]}")
        if terminals and ordered[-1] is not terminals[0]:
            raise StageOrderError(f"terminal {terminals[0].name!r} is not innermost")
        return Pipeline(ordered, self._name)


# ---------------------------------------------------------------------------
# Concrete middleware
# ---------------------------------------------------------------------------


class TracingMiddleware(Middleware):
    """Outermost. Records entry and exit even when an inner stage raises, which is why
    it belongs in the OBSERVE phase rather than wherever it happened to be added."""

    name = "trace"

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self.durations: list[tuple[str, float]] = []

    def __call__(self, ctx: Context, nxt: Next) -> Context:
        started = self._clock()
        try:
            return nxt(ctx)
        finally:
            self.durations.append((str(ctx.payload), self._clock() - started))


class ErrorMiddleware(Middleware):
    """Error stage: catches what inner stages raise and converts it into a result. Placed
    outside every stage that can throw, and inside tracing so tracing still sees the frame."""

    name = "errors"

    def __init__(self, translate: Callable[[BaseException], Any]) -> None:
        self._translate = translate
        self.caught: list[str] = []

    def __call__(self, ctx: Context, nxt: Next) -> Context:
        try:
            return nxt(ctx)
        except ShortCircuit as sc:
            self.caught.append(f"short-circuit: {sc.reason}")
            return sc.context
        except Exception as exc:
            self.caught.append(f"{type(exc).__name__}: {exc}")
            ctx.result = self._translate(exc)
            return ctx


class AuthMiddleware(Middleware):
    """Short-circuits by returning, not raising: outer stages still run their exit code.
    Returning is the polite short-circuit; raising ShortCircuit is the loud one."""

    name = "auth"

    def __init__(self, allowed: Sequence[str]) -> None:
        self._allowed = set(allowed)

    def __call__(self, ctx: Context, nxt: Next) -> Context:
        user = ctx.state.get("user")
        if user not in self._allowed:
            ctx.result = {"status": 401, "error": f"user {user!r} not permitted"}
            return ctx  # never calls nxt: the rest of the onion is skipped
        return nxt(ctx.with_state(authenticated=True))


class RateLimitMiddleware(Middleware):
    """Token bucket with an injected clock so the demo is deterministic. Short-circuits
    loudly, to show the other style: a raise unwinds to the error stage."""

    name = "ratelimit"

    def __init__(self, capacity: int, refill_per_second: float,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._capacity = capacity
        self._refill = refill_per_second
        self._clock = clock
        self._tokens = float(capacity)
        self._last = clock()

    def __call__(self, ctx: Context, nxt: Next) -> Context:
        now = self._clock()
        self._tokens = min(self._capacity, self._tokens + (now - self._last) * self._refill)
        self._last = now
        if self._tokens < 1:
            ctx.result = {"status": 429, "error": "rate limited"}
            raise ShortCircuit(ctx, "rate limit exceeded")
        self._tokens -= 1
        return nxt(ctx)


class CacheMiddleware(Middleware):
    """Skips everything inward on a hit. Only a stage that owns the call to `nxt` can do
    this, which is why the onion shape beats a list of before/after callbacks."""

    name = "cache"

    def __init__(self) -> None:
        self.store: dict[Any, Any] = {}
        self.hits = 0

    def __call__(self, ctx: Context, nxt: Next) -> Context:
        key = ctx.payload
        if key in self.store:
            self.hits += 1
            ctx.result = self.store[key]
            return ctx
        result = nxt(ctx)
        self.store[key] = result.result
        return result


@middleware("normalise")
def normalise(ctx: Context, nxt: Next) -> Context:
    """Transforms the context on the way in. Because `with_payload` copies, the outer
    stages still see the original payload on the way out."""
    inner = nxt(ctx.with_payload(str(ctx.payload).strip().lower()))
    ctx.result = inner.result
    return ctx


@middleware("envelope")
def envelope(ctx: Context, nxt: Next) -> Context:
    """Transforms the result on the way out — the 'after' half of the onion."""
    result = nxt(ctx)
    result.result = {"status": 200, "body": result.result}
    return result


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


class FakeClock:
    """Injectable monotonic clock: no sleeps, fully deterministic."""

    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def build_pipeline(clock: FakeClock) -> tuple[Pipeline, dict[str, Any]]:
    tracing = TracingMiddleware(clock)
    errors = ErrorMiddleware(lambda exc: {"status": 500, "error": str(exc)})
    limiter = RateLimitMiddleware(capacity=2, refill_per_second=1.0, clock=clock)
    cache = CacheMiddleware()
    calls: list[str] = []

    def handler(ctx: Context) -> Any:
        calls.append(str(ctx.payload))
        if ctx.payload == "boom":
            raise RuntimeError("handler exploded")
        return f"handled:{ctx.payload}"

    builder = PipelineBuilder("http")
    # Deliberately registered out of order to prove the phase sort is what decides.
    builder.use(cache, Phase.CACHE)
    builder.use(envelope, Phase.TRANSFORM)
    builder.use(AuthMiddleware(["ada", "grace"]), Phase.GUARD)
    builder.use(tracing, Phase.OBSERVE)
    builder.use(normalise, Phase.TRANSFORM)
    builder.use(limiter, Phase.GUARD)
    builder.use(errors, Phase.RECOVER)
    builder.terminal(handler)
    parts = {"tracing": tracing, "errors": errors, "cache": cache, "calls": calls,
             "limiter": limiter}
    return builder.build(), parts


def demo() -> None:
    clock = FakeClock()
    pipeline, parts = build_pipeline(clock)

    print("== composition order (registration order was scrambled) ==")
    print(f"  {' -> '.join(pipeline.order)}")
    assert pipeline.order == ["trace", "errors", "auth", "ratelimit", "envelope",
                              "normalise", "cache", "handler"], pipeline.order

    print("\n== happy path: onion in, onion out ==")
    ctx = pipeline.run(Context("  Hello  ", {"user": "ada"}))
    assert ctx.result == {"status": 200, "body": "handled:hello"}, ctx.result
    print(f"  result: {ctx.result}")
    print(f"  trail:  {' '.join(ctx.trail)}")
    # Every stage entered was also exited, and in mirror order.
    entered = [t[1:] for t in ctx.trail if t.startswith(">")]
    exited = [t[1:] for t in ctx.trail if t.startswith("<")]
    assert exited == list(reversed(entered)), (entered, exited)
    print(f"  exits mirror entries: {exited == list(reversed(entered))}")

    print("\n== normalise copied the context, so outer stages kept the original ==")
    assert ctx.payload == "  Hello  ", ctx.payload
    print(f"  outer payload still {ctx.payload!r}, handler saw {parts['calls'][0]!r}")

    print("\n== cache short-circuits everything inward ==")
    before = len(parts["calls"])
    ctx = pipeline.run(Context("  Hello  ", {"user": "grace"}))
    assert len(parts["calls"]) == before and parts["cache"].hits == 1
    assert ctx.result == {"status": 200, "body": "handled:hello"}
    print(f"  second call: handler invocations still {before}, cache hits "
          f"{parts['cache'].hits}")
    assert "handler" not in "".join(ctx.trail)
    print(f"  trail stops at cache: {' '.join(ctx.trail)}")

    print("\n== auth short-circuits by returning ==")
    ctx = pipeline.run(Context("secret", {"user": "mallory"}))
    assert ctx.result == {"status": 401, "error": "user 'mallory' not permitted"}, ctx.result
    print(f"  result: {ctx.result}")
    assert ">trace" in ctx.trail and "<trace" in ctx.trail
    print(f"  trail:  {' '.join(ctx.trail)}")
    print("  tracing (outermost) still recorded the request")

    print("\n== rate limit short-circuits by raising ==")
    for i in range(2):
        pipeline.run(Context(f"req{i}", {"user": "ada"}))
    ctx = pipeline.run(Context("req-over", {"user": "ada"}))
    assert ctx.result == {"status": 429, "error": "rate limited"}, ctx.result
    print(f"  third request in the same instant: {ctx.result}")
    assert parts["errors"].caught[-1] == "short-circuit: rate limit exceeded"
    print(f"  error stage saw: {parts['errors'].caught[-1]}")
    clock.advance(2.0)
    ctx = pipeline.run(Context("req-later", {"user": "ada"}))
    assert ctx.result["status"] == 200, ctx.result
    print(f"  after the clock advances 2s the bucket refilled: {ctx.result}")

    print("\n== error stage converts an exception into a result ==")
    ctx = pipeline.run(Context("boom", {"user": "ada"}))
    assert ctx.result == {"status": 500, "error": "handler exploded"}, ctx.result
    print(f"  result: {ctx.result}")
    assert parts["errors"].caught[-1] == "RuntimeError: handler exploded"
    print(f"  caught: {parts['errors'].caught[-1]}")
    print("  note: envelope sits inside errors, so a 500 is NOT wrapped by it")

    print("\n== pipelines compose: a pipeline is a middleware ==")
    inner = (PipelineBuilder("inner")
             .use(FunctionMiddleware(lambda c, n: n(c.with_state(tenant="acme")), "tenant"))
             .terminal(lambda c: f"inner:{c.payload}:{c.state.get('tenant')}")
             .build())
    outer = (PipelineBuilder("outer")
             .use(TracingMiddleware(clock), Phase.OBSERVE)
             .use(inner, Phase.TRANSFORM)
             .terminal(lambda c: c.result, "passthrough")
             .build())
    ctx = outer.run(Context("nested"))
    assert ctx.result == "inner:nested:acme", ctx.result
    print(f"  nested pipeline result: {ctx.result!r}")
    print(f"  outer order: {outer.order}, inner order: {inner.order}")

    print("\n== construction-time guarantees ==")
    try:
        PipelineBuilder("bad").terminal(lambda c: 1, "a").terminal(lambda c: 2, "b").build()
        raise AssertionError("expected StageOrderError")
    except StageOrderError as exc:
        print(f"  two terminals rejected: {exc}")
    try:
        PipelineBuilder("bad").use(envelope, Phase.TRANSFORM).build().run(Context("x"))
        raise AssertionError("expected TerminalMissingError")
    except TerminalMissingError as exc:
        print(f"  no terminal rejected: {exc}")

    print(f"\n  tracing recorded {len(parts['tracing'].durations)} requests")
    assert len(parts["tracing"].durations) == 8, parts["tracing"].durations
    print("\nall assertions passed")


if __name__ == "__main__":
    demo()
