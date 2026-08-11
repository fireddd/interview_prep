"""Extension 3 (Staff) — Telling a deliberate stop from a dropped request.

The ask is small and the contract says it is impossible. Production is losing a fraction of
requests: the client gets a 200 with an empty body and no trace of a handler ever running.
Someone's stage forgot to call `nxt` on a branch. Ops wants an alert.

The README is explicit that this cannot be observed:

    Not detected: a stage that forgets to call `nxt` truncates the pipeline silently and
    is indistinguishable from a deliberate short-circuit.

That sentence is true, and it is worth being precise about *why*, because the fix falls out
of the reason. Two facts are being conflated. Whether a stage called `nxt` is a mechanical
fact the composer can observe — it hands out `nxt` itself. *Why* it didn't is intent, and
`(ctx, nxt) -> Context` has nowhere to put intent. So detection is free and classification
is not.

    python3 problems/middleware-pipeline/extension_3_dropped_requests.py

## The tension

The obvious fix is the one the README prices: make stages return `Continue`/`Stop`. That
makes intent explicit and undeniable — and it changes the middleware signature, so every
stage ever written by every team stops compiling. For a framework whose entire value
proposition is that other people's code plugs into it, a breaking signature change is the
most expensive thing on the menu. It also loses the property that a stage is just a
function, which is what makes stages testable without a framework.

The resolution here is to keep the signature and split the promise in two:

  - **Detection is exact.** Every stage that stopped the pipeline is reported, with no
    false negatives. The composer wraps the `nxt` it hands each stage in a probe, so this
    is a mechanical fact, not a heuristic.
  - **Classification is opt-in and one-sided.** A stage declares a legitimate stop, either
    by raising `ShortCircuit` (which already carries intent — that is what it is for) or by
    being marked with `declares_stop`. Anything that stops without declaring is reported as
    a suspected drop.

So the new guarantee is deliberately asymmetric: **no false negatives, and false positives
only from undeclared stages.** A silently-dropping stage can never hide. A legitimate
short-circuiter that nobody annotated will page you once, and then someone annotates it.
That is the right direction for the error to point — a noisy alert costs an annotation, a
missing alert costs the requests you never knew you lost. The migration cost is real and
should be quoted honestly: every legitimate short-circuiter in the codebase — auth on
reject, cache on hit — needs one decorator before this can be turned on.

The second cost is why this is a separate `Pipeline` subclass rather than a change to the
base. The probe is a closure and a flag allocated per stage per request, which breaks the
"per-invocation cost is N function frames and nothing else" promise. Making it opt-in keeps
that promise intact for everyone who has not asked for auditing, which is the same reason
`Terminal` is exempt by type rather than by annotation: the one stage that is *defined* by
ignoring `nxt` should not need paperwork.

## Client contract delta

  - New type `AuditedPipeline(Pipeline)`. `run` behaves identically; it additionally appends
    a `Drop` to `incidents` for every stage that returned without calling `nxt` and without
    declaring. Existing `Pipeline` is untouched and pays nothing.
  - New guarantee: *every* stage that stops the onion is recorded. Not a sampling, not a
    heuristic.
  - New obligation on stage authors: a stage that deliberately stops must say so, via
    `ShortCircuit` or `declares_stop`. Undeclared deliberate stops are reported.
  - Non-guarantee, stated plainly: a stage that calls `nxt` and then discards the result is
    not detected. It called `nxt`. That case needs the `Continue`/`Stop` signature and is
    not bought here.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

from solution import (
    AuthMiddleware,
    CacheMiddleware,
    Context,
    ErrorMiddleware,
    FakeClock,
    Middleware,
    Next,
    Phase,
    Pipeline,
    PipelineBuilder,
    RateLimitMiddleware,
    ShortCircuit,
    Stage,
    Terminal,
    TracingMiddleware,
    middleware,
)

DECLARED = "__declares_stop__"


def declares_stop(mw: Middleware) -> Middleware:
    """Mark a stage as a legitimate short-circuiter. Returns it, so it reads inline."""
    setattr(mw, DECLARED, True)
    return mw


@dataclass(frozen=True, slots=True)
class Drop:
    """One request that a stage stopped without saying it meant to."""

    stage: str
    payload: Any
    trail: tuple[str, ...]

    def __str__(self) -> str:
        return f"{self.stage!r} stopped payload {self.payload!r} without declaring"


class AuditedPipeline(Pipeline):
    """A `Pipeline` whose composer hands each stage an instrumented `nxt`.

    This is a subclass rather than a wrapper, and the reason is worth saying out loud: the
    probe has to sit *between* every stage and its successor, which is precisely the
    composer's job. `_link` is the only seam that exists there, and it is internal. A
    decorator around `Pipeline` can see the request going in and coming out; it cannot see
    which layer of the onion stopped it. When the thing you want to observe is the wiring,
    you have to be the one doing the wiring.

    Stage *ordering* is not re-derived here — `PipelineBuilder` still does that, including
    its terminal validation. `audited()` below re-wraps an already-built pipeline's stage
    list, so nothing about composition semantics is forked.
    """

    def __init__(self, stages: Sequence[Stage], name: str = "pipeline") -> None:
        super().__init__(stages, name)
        self.incidents: list[Drop] = []

    def _link(self, mw: Middleware, nxt: Next) -> Next:  # type: ignore[override]
        # Note this is an instance method where the base is a staticmethod; `_compose`
        # calls `self._link(...)`, so the override binds cleanly.
        incidents = self.incidents
        # A Terminal is defined by ignoring `nxt`. Exempt by type, not by annotation.
        exempt = isinstance(mw, Terminal)

        def call(ctx: Context) -> Context:
            called = False
            declared = exempt or bool(getattr(mw, DECLARED, False))

            def probe(c: Context) -> Context:
                nonlocal called
                called = True
                return nxt(c)

            ctx.enter(mw.name)
            try:
                return mw(ctx, probe)
            except ShortCircuit:
                # Raising ShortCircuit *is* the declaration: it carries the stopping
                # context and a reason, which is more intent than an annotation conveys.
                declared = True
                raise
            finally:
                if not called and not declared:
                    incidents.append(Drop(mw.name, ctx.payload, tuple(ctx.trail)))
                ctx.exit(mw.name)

        return call


def audited(pipeline: Pipeline) -> AuditedPipeline:
    """Re-wrap a built pipeline's stages with auditing. Ordering is already decided."""
    return AuditedPipeline(list(pipeline), pipeline.name)


def main() -> None:
    clock = FakeClock()
    tracing = TracingMiddleware(clock)
    errors = ErrorMiddleware(lambda exc: {"status": 500, "error": str(exc)})
    auth = declares_stop(AuthMiddleware(["ada", "grace"]))
    cache = declares_stop(CacheMiddleware())
    limiter = RateLimitMiddleware(capacity=2, refill_per_second=1.0, clock=clock)
    handled: list[str] = []

    @middleware("region")
    def region(ctx: Context, nxt: Next) -> Context:
        """The bug. On the EU branch someone returned instead of calling nxt."""
        if ctx.state.get("region") == "eu":
            return ctx
        return nxt(ctx)

    @middleware("beta")
    def beta(ctx: Context, nxt: Next) -> Context:
        """A *deliberate* stop that nobody annotated — the false positive, on purpose."""
        if ctx.payload == "beta-only":
            ctx.result = {"status": 404, "error": "feature not enabled"}
            return ctx
        return nxt(ctx)

    def build() -> Pipeline:
        return (PipelineBuilder("http")
                .use(tracing, Phase.OBSERVE)
                .use(errors, Phase.RECOVER)
                .use(auth, Phase.GUARD)
                .use(region, Phase.TRANSFORM)
                .use(beta, Phase.TRANSFORM)
                .use(cache, Phase.CACHE)
                .terminal(lambda c: handled.append(str(c.payload)) or f"handled:{c.payload}")
                .build())

    plain = build()
    pipeline = audited(build())
    assert pipeline.order == ["trace", "errors", "auth", "region", "beta", "cache",
                              "handler"], pipeline.order
    assert pipeline.order == plain.order, (pipeline.order, plain.order)
    print(f"order: {' -> '.join(pipeline.order)}")

    print("\n== a healthy request raises nothing ==")
    ctx = pipeline.run(Context("home", {"user": "ada", "region": "us"}))
    assert ctx.result == "handled:home", ctx.result
    assert pipeline.incidents == [], pipeline.incidents
    print(f"  result: {ctx.result!r}, incidents: {len(pipeline.incidents)}")

    print("\n== declared stops stay quiet ==")
    ctx = pipeline.run(Context("home", {"user": "mallory", "region": "us"}))
    assert ctx.result == {"status": 401, "error": "user 'mallory' not permitted"}, ctx.result
    ctx = pipeline.run(Context("home", {"user": "grace", "region": "us"}))
    assert ctx.result == "handled:home" and cache.hits == 1, (ctx.result, cache.hits)
    assert pipeline.incidents == [], pipeline.incidents
    print(f"  auth reject and cache hit ({cache.hits}) — incidents: "
          f"{len(pipeline.incidents)}")

    # Raising ShortCircuit needs no annotation at all: the exception *is* the declaration.
    burst = audited((PipelineBuilder("burst")
                     .use(ErrorMiddleware(lambda e: {"status": 500}), Phase.RECOVER)
                     .use(limiter, Phase.GUARD)
                     .terminal(lambda c: "ok")
                     .build()))
    assert burst.run(Context("1")).result == "ok"
    assert burst.run(Context("2")).result == "ok"
    ctx = burst.run(Context("3"))
    assert ctx.result == {"status": 429, "error": "rate limited"}, ctx.result
    assert burst.incidents == [], burst.incidents
    print(f"  ratelimit raised ShortCircuit, never annotated — incidents: "
          f"{len(burst.incidents)}")

    print("\n== the drop is caught, and it is the stage that did it ==")
    before = len(handled)
    ctx = pipeline.run(Context("orders", {"user": "ada", "region": "eu"}))
    # This is what production was seeing: a 200-shaped nothing.
    assert ctx.result is None, ctx.result
    assert len(handled) == before, handled
    assert len(pipeline.incidents) == 1, pipeline.incidents
    drop = pipeline.incidents[0]
    assert drop.stage == "region", drop
    assert drop.payload == "orders", drop
    # Detection is exact: the innermost non-caller is named, not its outer neighbours.
    assert drop.trail[-1] == ">region", drop.trail
    print(f"  request returned {ctx.result!r} and the handler never ran")
    print(f"  incident: {drop}")
    print(f"  trail at the stop: {' '.join(drop.trail)}")

    print("\n== no false negatives: every drop, every time ==")
    for i in range(5):
        pipeline.run(Context(f"eu-{i}", {"user": "ada", "region": "eu"}))
    assert len(pipeline.incidents) == 6, len(pipeline.incidents)
    assert {d.stage for d in pipeline.incidents} == {"region"}, pipeline.incidents
    print(f"  6 EU requests, 6 incidents, all from {'region'!r}")

    print("\n== the stated false positive, and its one-line cure ==")
    ctx = pipeline.run(Context("beta-only", {"user": "ada", "region": "us"}))
    assert ctx.result == {"status": 404, "error": "feature not enabled"}, ctx.result
    assert pipeline.incidents[-1].stage == "beta", pipeline.incidents[-1]
    print(f"  deliberate-but-undeclared stop reported: {pipeline.incidents[-1]}")
    declares_stop(beta)
    count = len(pipeline.incidents)
    ctx = pipeline.run(Context("beta-only", {"user": "ada", "region": "us"}))
    assert ctx.result == {"status": 404, "error": "feature not enabled"}, ctx.result
    assert len(pipeline.incidents) == count, pipeline.incidents
    print("  after declares_stop(beta): same behaviour, no incident")

    print("\n== the non-guarantee, demonstrated rather than buried ==")

    @middleware("swallow")
    def swallow(ctx: Context, nxt: Next) -> Context:
        nxt(ctx)          # calls next...
        return Context(ctx.payload, dict(ctx.state), None, ctx.trail)  # ...and bins it

    liar = audited((PipelineBuilder("liar")
                    .use(swallow, Phase.TRANSFORM)
                    .terminal(lambda c: "real-answer")
                    .build()))
    ctx = liar.run(Context("x"))
    assert ctx.result is None, ctx.result
    assert liar.incidents == [], liar.incidents
    print("  a stage that calls next and discards the result is NOT detected")
    print("  that case needs the Continue/Stop signature; it is not bought here")

    print("\n== opt-in: the unaudited pipeline is bit-for-bit the old one ==")
    ctx = plain.run(Context("orders", {"user": "ada", "region": "eu"}))
    assert ctx.result is None, ctx.result
    assert not hasattr(plain, "incidents")
    assert type(plain) is Pipeline
    print("  plain Pipeline still drops silently, and still allocates nothing extra")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
