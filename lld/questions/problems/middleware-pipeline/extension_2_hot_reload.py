"""Extension 2 (Senior) — Reconfiguring a running pipeline.

Ops wants to turn a stage on without a deploy: enable the envelope, add a shadow-traffic
stage, drop a broken filter. The base design deliberately makes this hard — `Pipeline`
composes once at build time into a closure with no cursor and no per-run state, and that
immutability is exactly where the thread-safety and re-entrancy guarantees come from.

Two obvious ways to get reconfigurability both destroy something. Rebuilding the chain per
request throws away the "composition happens once" guarantee and makes the hot path
allocate N closures. Mutating `Pipeline._stages` in place is worse: a request already
inside the onion can observe a half-updated stage list, so it runs three stages of the old
configuration and two of the new.

`ReloadablePipeline` takes the third way. It composes the new chain *off to the side* and
publishes it with a single attribute store, and `run` reads that reference exactly once per
request. In-flight requests keep running the closure they started on until they finish; the
next request picks up the new one. Copy-on-write publish of one reference, no lock on the
read path, and the composed `Pipeline` stays as immutable as it was.

The second half is lifecycle, and it is the part people get wrong. Reload must rebuild the
*arrangement*, not the *stages*: the token bucket and the cache are long-lived objects that
the composer closes over. Rebuild them and `reload()` becomes a rate-limit reset button that
anyone who can flip a feature flag can pull.

Client contract delta.
  - `ReloadablePipeline.run(ctx)` guarantees a request executes exactly one configuration
    end to end. It does **not** guarantee which one: a request that starts during a reload
    may run the old or the new arrangement, never a mix.
  - "Composition happens once" becomes "composition happens once per reload", which is
    still O(1) per request rather than O(N) closures per request.
  - Stage state survives reload. That is a promise, not an accident — stages are supplied
    to the composer, not created by it.
  - `generation` is diagnostics only: it is bumped next to the publish, not atomically with
    it, so a reader may see the new chain one instant before the new number.

    python3 problems/middleware-pipeline/extension_2_hot_reload.py
"""
from __future__ import annotations

import threading
from typing import Callable

from solution import (
    CacheMiddleware,
    Context,
    ErrorMiddleware,
    FakeClock,
    FunctionMiddleware,
    Middleware,
    Next,
    Phase,
    Pipeline,
    PipelineBuilder,
    RateLimitMiddleware,
    envelope,
    middleware,
)


class ReloadablePipeline(Middleware):
    """A stable handle in front of a sequence of immutable composed pipelines.

    Composition by delegation rather than by subclassing `Pipeline`: the point is that the
    composed pipeline stays immutable, so wrapping one is honest and subclassing one to add
    mutation would not be. Being a `Middleware` keeps the Composite property — a reloadable
    pipeline is still a legal stage of another pipeline.
    """

    def __init__(self, compose: Callable[[], Pipeline], name: str = "reloadable") -> None:
        self._compose = compose
        self._current = compose()
        self._generation = 1
        self.name = name

    @property
    def current(self) -> Pipeline:
        return self._current

    @property
    def generation(self) -> int:
        return self._generation

    @property
    def order(self) -> list[str]:
        return self._current.order

    def reload(self) -> Pipeline:
        """Compose off to the side, then publish with one store.

        Everything expensive happens before the assignment, so the window in which readers
        could disagree is a single bytecode. Nothing here touches the old chain, which is
        why in-flight requests are unaffected.
        """
        fresh = self._compose()
        self._current = fresh
        self._generation += 1
        return fresh

    def run(self, ctx: Context) -> Context:
        pipeline = self._current  # one read; this request is now pinned to this chain
        return pipeline.run(ctx)

    def __call__(self, ctx: Context, nxt: Next) -> Context:
        return self._current(ctx, nxt)


def main() -> None:
    clock = FakeClock()
    # Long-lived stages, created once and closed over by the composer. Reload rearranges
    # them; it does not replace them.
    limiter = RateLimitMiddleware(capacity=3, refill_per_second=0.0, clock=clock)
    cache = CacheMiddleware()
    errors = ErrorMiddleware(lambda exc: {"status": 500, "error": str(exc)})
    flags = {"envelope": False, "mark": False}
    reloads: list[int] = []

    handle: ReloadablePipeline

    @middleware("reloader")
    def reloader(ctx: Context, nxt: Next) -> Context:
        """Triggers a reload from *inside* a request, which is the interesting case."""
        if ctx.state.get("trigger"):
            flags["mark"] = True
            handle.reload()
            reloads.append(handle.generation)
        return nxt(ctx)

    mark = FunctionMiddleware(lambda c, n: n(c.with_state(marked=True)), "mark")

    def compose() -> Pipeline:
        builder = PipelineBuilder("http")
        builder.use(errors, Phase.RECOVER)
        builder.use(limiter, Phase.GUARD)
        builder.use(reloader, Phase.GUARD)
        if flags["envelope"]:
            builder.use(envelope, Phase.TRANSFORM)
        if flags["mark"]:
            builder.use(mark, Phase.CACHE)
        builder.use(cache, Phase.CACHE)
        builder.terminal(lambda c: f"handled:{c.payload}")
        return builder.build()

    handle = ReloadablePipeline(compose, "http")

    print("== generation 1 ==")
    assert handle.order == ["errors", "ratelimit", "reloader", "cache", "handler"], handle.order
    ctx = handle.run(Context("a"))
    assert ctx.result == "handled:a", ctx.result
    print(f"  order:  {' -> '.join(handle.order)}")
    print(f"  result: {ctx.result!r}")

    print("\n== reload adds a stage; the next request uses it ==")
    flags["envelope"] = True
    handle.reload()
    assert handle.generation == 2, handle.generation
    assert handle.order == ["errors", "ratelimit", "reloader", "envelope", "cache", "handler"], handle.order
    ctx = handle.run(Context("b"))
    assert ctx.result == {"status": 200, "body": "handled:b"}, ctx.result
    print(f"  order:  {' -> '.join(handle.order)}")
    print(f"  result: {ctx.result}")

    print("\n== stage state survives reload (reload is not a rate-limit reset) ==")
    # Three tokens, three requests spent: a, b, and c. The fourth must be refused even
    # though the pipeline was recomposed in between.
    assert handle.run(Context("c")).result == {"status": 200, "body": "handled:c"}
    flags["envelope"] = False
    handle.reload()
    assert handle.generation == 3, handle.generation
    ctx = handle.run(Context("d"))
    assert ctx.result == {"status": 429, "error": "rate limited"}, ctx.result
    print(f"  after 3 requests and 2 reloads: {ctx.result}")
    print(f"  cache also survived: {len(cache.store)} entries kept across reloads")
    assert len(cache.store) == 3, cache.store

    print("\n== an in-flight request finishes on the chain it started ==")
    limiter._tokens = 50.0  # refill by hand; the bucket is not what this section tests
    generation_before = handle.generation
    ctx = handle.run(Context("inflight", {"trigger": True}))
    # `reloader` published a chain containing `mark` while this very request was between
    # the guard and the cache. A per-stage lookup would have picked it up mid-onion.
    assert handle.generation == generation_before + 1, handle.generation
    assert ">mark" not in ctx.trail, ctx.trail
    assert ctx.result == "handled:inflight", ctx.result
    print(f"  reloaded mid-request to generation {handle.generation}")
    print(f"  trail: {' '.join(ctx.trail)}")
    print("  the new 'mark' stage did NOT appear inside the running request")
    ctx = handle.run(Context("next-one"))
    assert ">mark" in ctx.trail, ctx.trail
    assert ctx.result == "handled:next-one", ctx.result
    print(f"  the following request has it: {' '.join(ctx.trail)}")

    print("\n== concurrent reloads never produce a torn configuration ==")
    version = {"v": 1}

    def compose_versioned() -> Pipeline:
        v = version["v"]  # baked in at composition time, in both stages
        builder = PipelineBuilder(f"v{v}")
        builder.use(FunctionMiddleware(lambda c, n: n(c.with_state(seen=f"s{v}")), f"stage{v}"))
        builder.terminal(lambda c: f"{c.state['seen']}/t{v}", f"handler{v}")
        return builder.build()

    racy = ReloadablePipeline(compose_versioned, "racy")
    observed: set[str] = set()
    failures: list[BaseException] = []
    stop = threading.Event()
    lock = threading.Lock()

    def worker() -> None:
        local: set[str] = set()
        try:
            for _ in range(300):
                local.add(str(racy.run(Context("x")).result))
        except BaseException as exc:  # noqa: BLE001 - the demo asserts this stays empty
            failures.append(exc)
        with lock:
            observed.update(local)

    def flipper() -> None:
        try:
            while not stop.is_set():
                version["v"] = 2 if version["v"] == 1 else 1
                racy.reload()
        except BaseException as exc:  # noqa: BLE001
            failures.append(exc)

    flip = threading.Thread(target=flipper)
    flip.start()
    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    stop.set()
    flip.join()

    # The proof: a request always sees one whole configuration. "s1/t2" would mean a
    # request ran generation-1's stage and generation-2's terminal.
    assert failures == [], failures
    assert observed <= {"s1/t1", "s2/t2"}, observed
    print(f"  1200 concurrent requests across {racy.generation - 1} reloads")
    print(f"  distinct results observed: {sorted(observed)} (no 's1/t2' mixtures)")

    # And both configurations really are reachable, run deterministically after the storm.
    version["v"] = 1
    racy.reload()
    assert racy.run(Context("x")).result == "s1/t1"
    version["v"] = 2
    racy.reload()
    assert racy.run(Context("x")).result == "s2/t2"
    print("  both configurations verified end to end after the storm")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
