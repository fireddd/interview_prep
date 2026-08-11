"""Extension 1 (SDE-1) — Retry as an ordinary stage.

Flaky upstreams should be retried a few times before the request is failed. In this design
that is one more middleware and nothing else: `RetryMiddleware` calls `nxt` again on failure.

This is the extension that proves the fold was worth it. The README says composition is a
right fold of closures with no shared cursor precisely so that a stage may call `nxt` more
than once — retry is the stage that actually does it. On an index-driven dispatcher this
same 15 lines either double-advances the cursor or skips stages, and you would be editing
the composer instead of adding a file. If you found yourself touching `Pipeline`,
`_compose` or `_link`, the re-entrancy guarantee was not being used.

The one judgement call is what *not* to retry: `ShortCircuit` is a deliberate decision
travelling outward, not a failure, so retry re-raises it untouched. Retrying a 402 would
turn a policy answer into three policy answers.

Client contract delta: none. `run` still returns a `Context`; stages outside retry cannot
tell that the inside of the onion ran three times, because retry never escapes its own
frame. `ctx.trail` is the one place it shows — inner stages appear once per attempt, and
the exits still mirror the entries.

    python3 problems/middleware-pipeline/extension_1_retry_stage.py
"""
from __future__ import annotations

from typing import Any

from solution import (
    Context,
    ErrorMiddleware,
    FakeClock,
    Middleware,
    Next,
    Phase,
    PipelineBuilder,
    ShortCircuit,
    TracingMiddleware,
    envelope,
)


class RetryMiddleware(Middleware):
    """Re-invokes the remainder of the pipeline on failure.

    Composition, not a special case in the composer: `nxt` is an ordinary callable and
    calling it twice is legal, so retry is a loop around it.
    """

    name = "retry"

    def __init__(self, attempts: int = 3, retry_on: tuple[type[BaseException], ...] = (Exception,)) -> None:
        if attempts < 1:
            raise ValueError("attempts must be >= 1")
        self._attempts = attempts
        self._retry_on = retry_on
        self.calls = 0  # attempts made across all requests, for the demo's assertions

    def __call__(self, ctx: Context, nxt: Next) -> Context:
        last: BaseException | None = None
        for attempt in range(1, self._attempts + 1):
            self.calls += 1
            try:
                return nxt(ctx.with_state(attempt=attempt))
            except ShortCircuit:
                # A deliberate stop, not a failure. Let it unwind to the error stage.
                raise
            except self._retry_on as exc:
                last = exc
        assert last is not None
        raise last


class QuotaMiddleware(Middleware):
    """A guard placed *inside* retry, so the demo can show a `ShortCircuit` crossing it."""

    name = "quota"

    def __init__(self, allowance: int) -> None:
        self.remaining = allowance

    def __call__(self, ctx: Context, nxt: Next) -> Context:
        if self.remaining <= 0:
            ctx.result = {"status": 402, "error": "quota exhausted"}
            raise ShortCircuit(ctx, "quota exhausted")
        self.remaining -= 1
        return nxt(ctx)


def main() -> None:
    clock = FakeClock()
    tracing = TracingMiddleware(clock)
    errors = ErrorMiddleware(lambda exc: {"status": 500, "error": str(exc)})
    retry = RetryMiddleware(attempts=3)
    quota = QuotaMiddleware(allowance=5)
    calls: list[str] = []

    def handler(ctx: Context) -> Any:
        calls.append(str(ctx.payload))
        if ctx.payload == "flaky" and calls.count("flaky") < 3:
            raise ConnectionError("upstream reset")
        return f"handled:{ctx.payload}"

    builder = PipelineBuilder("http")
    builder.use(tracing, Phase.OBSERVE)
    builder.use(errors, Phase.RECOVER)
    builder.use(envelope, Phase.TRANSFORM)
    # EXECUTE is "innermost decorations around the terminal"; within a phase, insertion
    # order decides, so retry registered before quota puts quota inside the retry loop.
    builder.use(retry, Phase.EXECUTE)
    builder.use(quota, Phase.EXECUTE)
    builder.terminal(handler)
    pipeline = builder.build()

    assert pipeline.order == ["trace", "errors", "envelope", "retry", "quota", "handler"], pipeline.order
    print(f"order: {' -> '.join(pipeline.order)}")

    print("\n== two failures then a success ==")
    ctx = pipeline.run(Context("flaky"))
    assert ctx.result == {"status": 200, "body": "handled:flaky"}, ctx.result
    assert calls == ["flaky", "flaky", "flaky"], calls
    assert retry.calls == 3, retry.calls
    print(f"  result: {ctx.result}")
    print(f"  handler invocations: {len(calls)}, retry attempts: {retry.calls}")

    # The hard part: calling nxt three times from one stage is legal, and the composer's
    # bookkeeping survives it. Inner stages appear three times; exits still mirror entries.
    assert ctx.trail.count(">handler") == 3, ctx.trail
    assert ctx.trail.count(">quota") == 3, ctx.trail
    assert ctx.trail.count(">trace") == 1, ctx.trail
    entered = [t[1:] for t in ctx.trail if t.startswith(">")]
    exited = [t[1:] for t in ctx.trail if t.startswith("<")]
    assert exited == list(reversed(entered)), (entered, exited)
    print(f"  trail: {' '.join(ctx.trail)}")
    print(f"  handler entered {ctx.trail.count('>handler')}x, exits still mirror entries")

    # Outer stages never learn about the retries: envelope wrapped once, not three times.
    assert ctx.result["body"] == "handled:flaky", ctx.result
    assert len(tracing.durations) == 1, tracing.durations
    print("  envelope wrapped once; tracing recorded one request")

    print("\n== a deliberate short-circuit is not a failure ==")
    quota.remaining = 0
    before = retry.calls
    ctx = pipeline.run(Context("blocked"))
    assert ctx.result == {"status": 402, "error": "quota exhausted"}, ctx.result
    assert retry.calls == before + 1, (before, retry.calls)
    assert calls.count("blocked") == 0, calls
    print(f"  result: {ctx.result}")
    print(f"  attempts made: {retry.calls - before} (ShortCircuit re-raised, not retried)")

    print("\n== a real failure exhausts the attempts and reaches the error stage ==")
    quota.remaining = 9

    def always_bad(ctx: Context) -> Any:
        raise ConnectionError("upstream down")

    dead = (PipelineBuilder("dead")
            .use(ErrorMiddleware(lambda exc: {"status": 502, "error": str(exc)}), Phase.RECOVER)
            .use(RetryMiddleware(attempts=4), Phase.EXECUTE)
            .terminal(always_bad, "bad")
            .build())
    ctx = dead.run(Context("x"))
    assert ctx.result == {"status": 502, "error": "upstream down"}, ctx.result
    assert ctx.trail.count(">bad") == 4, ctx.trail
    print(f"  result after 4 attempts: {ctx.result}")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
