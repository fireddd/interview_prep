"""Extension 1 (SDE-1) — Per-attempt timeouts.

The README names the missing timeout as the largest hole in the contract: "a breaker only trips
on failures it hears about, and the common real failure is latency, not errors". This extension
closes it without touching a single line of the core.

The whole point is that it costs you *nothing* in `ApiGateway`. `Filter` plus the ordering bands
are already the seam, so a deadline is one more filter that declares a band — and *which* band is
the entire design decision.

Filters sort ascending and lower numbers wrap higher ones, so the deadline must sit at
`CIRCUIT_BREAK + 5`: **inside** the breaker, not between RETRY and CIRCUIT_BREAK as looks natural.
Get this backwards and the extension silently does nothing useful. A deadline filter outside the
breaker raises *after* the breaker has already returned, so the breaker records a success and
never trips — you have built a timeout that the very component it exists to feed cannot see.
Two consequences fall out of the correct number:

  * inside the breaker, so a slow call reaches it as an `UpstreamError` it counts and trips on;
  * inside retry too, so every attempt gets its own fresh budget rather than sharing one.

`DeadlineExceededError` subclasses `UpstreamError` on purpose. The breaker only counts
`UpstreamError`, so a timeout modelled as anything else is a timeout the breaker never hears
about — which would have left the hole exactly where it was.

Honest limitation, stated because it is the interesting half: this filter enforces the deadline
on the *response*, it does not cancel the in-flight call. A real gateway pushes the budget down
into the HTTP client's socket timeout, which is why the filter also forwards the remaining budget
as `X-Deadline-Ms` — the upstream is the only party that can actually stop working.

Client contract delta: one new status. A route carrying a `TimeoutFilter` can now answer 504,
and `handle` still never raises. Everything else is unchanged.

    python3 problems/api-gateway/extension_1_timeouts.py
"""
from __future__ import annotations

from typing import Any, Callable

from solution import (
    AccessLogFilter,
    ApiGateway,
    BreakerState,
    CircuitBreakerFilter,
    ErrorTranslationFilter,
    FakeClock,
    Filter,
    FilterOrder,
    GatewayRequest,
    GatewayResponse,
    Method,
    RetryFilter,
    RouteBuilder,
    RouteTable,
    ServiceRegistry,
    Upstream,
    UpstreamError,
)


class DeadlineExceededError(UpstreamError):
    """A subclass of UpstreamError, not a sibling of it.

    Retry already retries `UpstreamError` for idempotent verbs and the breaker already counts
    it. Inheriting means both behaviours apply to slow calls for free; a fresh GatewayError
    subclass would have needed edits in both of those core filters.
    """

    status = 504


class TimeoutFilter(Filter):
    """Enforces a per-attempt deadline using the injected clock.

    Band 55: after RETRY (50), before CIRCUIT_BREAK (60).
    """

    order, name = FilterOrder.CIRCUIT_BREAK + 5, "timeout"

    def __init__(self, budget_seconds: float, clock: Callable[[], float]) -> None:
        self._budget = budget_seconds
        self._clock = clock
        self.expired = 0

    def apply(self, request: GatewayRequest,
              nxt: Callable[[GatewayRequest], GatewayResponse]) -> GatewayResponse:
        started = self._clock()
        # Deadline propagation: the upstream is the only party that can actually abandon the
        # work. We can only refuse to wait for it.
        request.headers["X-Deadline-Ms"] = str(int(self._budget * 1000))
        response = nxt(request)
        elapsed = self._clock() - started
        if elapsed > self._budget:
            self.expired += 1
            raise DeadlineExceededError(
                f"{request.path} took {elapsed:.1f}s, budget {self._budget:.1f}s")
        return response


class SlowUpstream(Upstream):
    """Always succeeds — eventually. It advances the fake clock instead of sleeping, so the
    demo is deterministic and instant while still being 'slow' as far as the gateway sees."""

    def __init__(self, name: str, latency: float, clock: FakeClock) -> None:
        super().__init__(name)
        self._latency = latency
        self._clock = clock

    def handle(self, request: GatewayRequest) -> GatewayResponse:
        self.calls += 1
        self._clock.advance(self._latency)
        return GatewayResponse(200, {"served_by": self.name,
                                     "deadline_ms": request.headers.get("X-Deadline-Ms")},
                               {"X-Upstream": self.name})


def build(clock: FakeClock) -> tuple[ApiGateway, dict[str, Any]]:
    fast = SlowUpstream("reports-fast", latency=0.2, clock=clock)
    slow = SlowUpstream("reports-slow", latency=2.0, clock=clock)

    registry = ServiceRegistry()
    registry.register("reports", [fast])
    registry.register("tarpit", [slow])
    registry.register("tarpit-unguarded", [slow])

    guarded_breaker = CircuitBreakerFilter(threshold=2, cooldown=5.0, clock=clock)
    naive_breaker = CircuitBreakerFilter(threshold=2, cooldown=5.0, clock=clock)
    timeout = TimeoutFilter(budget_seconds=1.0, clock=clock)
    retry = RetryFilter(attempts=2, sleeper=lambda _: None)

    table = RouteTable()
    table.add(RouteBuilder("/api/reports", "reports").named("reports-fast")
              .filter(timeout, retry, guarded_breaker).build())
    table.add(RouteBuilder("/api/tarpit", "tarpit").named("reports-slow")
              .filter(timeout, retry, guarded_breaker).build())
    # Control group: identical wiring minus the deadline. This is the gateway as shipped.
    table.add(RouteBuilder("/api/tarpit-unguarded", "tarpit-unguarded").named("no-deadline")
              .filter(retry, naive_breaker).build())

    log, errors = AccessLogFilter(), ErrorTranslationFilter()
    gateway = ApiGateway(table, registry, globals_=[log, errors])
    return gateway, {"log": log, "timeout": timeout, "retry": retry, "slow": slow, "fast": fast,
                     "guarded": guarded_breaker, "naive": naive_breaker}


def main() -> None:
    clock = FakeClock()
    gateway, parts = build(clock)

    print("== a call inside its budget is untouched ==")
    response = gateway.handle(GatewayRequest(Method.GET, "/api/reports"))
    assert response.status == 200, response
    assert response.body["deadline_ms"] == "1000", response.body
    assert parts["timeout"].expired == 0
    print(f"  {response.status} served_by={response.body['served_by']} "
          f"(upstream was told its budget: {response.body['deadline_ms']}ms)")

    print("\n== a slow upstream now fails, and the breaker hears about it ==")
    response = gateway.handle(GatewayRequest(Method.GET, "/api/tarpit"))
    assert response.status == 504, response
    assert response.body["type"] == "DeadlineExceededError", response.body
    # Two attempts, each with its own 1s budget: retry is outside the deadline, so a slow first
    # attempt does not eat the second one's time.
    assert parts["timeout"].expired == 2, parts["timeout"].expired
    assert parts["retry"].retries == 1, parts["retry"].retries
    assert parts["guarded"].state is BreakerState.OPEN, parts["guarded"].state
    print(f"  {response.status} {response.body['error']}")
    print(f"  {parts['timeout'].expired} attempts expired, breaker "
          f"{parts['guarded'].transitions} -> {parts['guarded'].state.value}")

    print("\n== so the next caller fails fast instead of waiting 2s to be disappointed ==")
    at_entry = clock.now
    response = gateway.handle(GatewayRequest(Method.GET, "/api/tarpit"))
    assert response.status == 503 and response.body["type"] == "CircuitOpenError", response
    assert clock.now == at_entry, "an open circuit must not spend any time downstream"
    print(f"  {response.status} {response.body['error']} after {clock.now - at_entry:.1f}s")

    print("\n== control: the same upstream with no deadline filter ==")
    before = parts["slow"].calls
    at_entry = clock.now
    response = gateway.handle(GatewayRequest(Method.GET, "/api/tarpit-unguarded"))
    assert response.status == 200, response
    assert clock.now - at_entry == 2.0, clock.now - at_entry
    assert parts["slow"].calls == before + 1
    # The hard part of this tier, asserted: without a deadline the breaker sees a perfectly
    # healthy service, because latency is not an error unless somebody decides it is.
    assert parts["naive"].state is BreakerState.CLOSED, parts["naive"].state
    assert parts["naive"].transitions == [], parts["naive"].transitions
    print(f"  {response.status} after {clock.now - at_entry:.1f}s, breaker still "
          f"{parts['naive'].state.value} — a hung upstream is invisible to it")

    print("\n== access log ==")
    for line in parts["log"].entries:
        print(f"  {line}")
    assert [int(e.rsplit(" ", 1)[1]) for e in parts["log"].entries] == [200, 504, 503, 200]

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
