"""Extension 2 (Senior) — A circuit-breaker aspect, and where it sits relative to retry.

A breaker is the third thing only around advice can do, after retry (proceed many times) and
cache (proceed zero times): proceed *conditionally*, based on state accumulated across previous
join points. Adding it forces two decisions the framework already has opinions about.

First, **state must be keyed by target.** One advice instance is shared by every proxy the
factory makes, exactly as the contract says, so a breaker keyed only on `jp.signature` would trip
`FlakyGateway.charge` for every gateway in the process the moment one region went down. The key
here is `(id(target), signature)`, the same shape `CachingAspect` uses and for the same reason.

Second, and this is the real content: **the order number decides what a "failure" means.** With
the breaker outside retry it counts one failure per logical call, so `attempts x threshold`
requests hit the dying dependency before it opens. With the breaker inside retry it counts one
failure per attempt, opens mid-call, and the remaining attempts short-circuit — retry then fails
with `CircuitOpenError` rather than the transport error. Both are defensible; the demo runs the
identical aspects in both arrangements and asserts the different downstream call counts.

Client contract delta: one addition. A method under a breaker may now raise `CircuitOpenError`
without ever being invoked, so the target's own exception set is no longer the only thing a
caller can see. That is a change to the target's contract, in the same way the README says a
retry advisor is — advice authors do not get to add it transparently.

    python3 problems/aop-framework/extension_2_circuit_breaker.py
"""
from __future__ import annotations

import time
from typing import Any, Callable

from solution import (
    AopError,
    Advisor,
    AroundAdvice,
    AspectRegistry,
    FlakyGateway,
    JoinPoint,
    MethodNamePointcut,
    Order,
    ProxyFactory,
    RetryAspect,
)


class CircuitOpenError(AopError):
    """Raised instead of proceeding while a circuit is open."""


class ManualClock:
    """Injected time. A breaker without a clock seam is untestable — you would need `sleep`."""

    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def time(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class _BreakerState:
    __slots__ = ("failures", "opened_at", "open")

    def __init__(self) -> None:
        self.failures = 0
        self.opened_at = 0.0
        self.open = False


class CircuitBreakerAspect:
    """Around advice that stops proceeding once a join point has failed `threshold` times.

    Closed -> (threshold failures) -> Open -> (cooldown elapsed) -> Half-open -> one trial:
    success closes it and resets the count, failure re-opens it with a fresh cooldown.
    """

    def __init__(self, threshold: int = 2, cooldown: float = 30.0,
                 clock: Callable[[], float] | None = None) -> None:
        self.threshold = threshold
        self.cooldown = cooldown
        self._clock = clock or time.monotonic
        self._states: dict[tuple[int, str], _BreakerState] = {}
        self.events: list[str] = []

    def _state(self, join_point: JoinPoint) -> _BreakerState:
        # Keyed by target identity, not just signature: the advice object is shared by every
        # proxy, so one dying gateway must not open the circuit for a healthy sibling.
        key = (id(join_point.target), join_point.signature)
        if key not in self._states:
            self._states[key] = _BreakerState()
        return self._states[key]

    def status(self, target: Any, signature: str) -> str:
        state = self._states.get((id(target), signature))
        if state is None or not state.open:
            return "CLOSED"
        return "HALF_OPEN" if self._clock() - state.opened_at >= self.cooldown else "OPEN"

    def failures(self, target: Any, signature: str) -> int:
        state = self._states.get((id(target), signature))
        return 0 if state is None else state.failures

    def advice(self) -> AroundAdvice:
        def around(jp: JoinPoint, proceed: Callable[[], Any]) -> Any:
            state = self._state(jp)
            if state.open:
                if self._clock() - state.opened_at < self.cooldown:
                    self.events.append(f"SHORT-CIRCUIT {jp.signature}")
                    raise CircuitOpenError(f"circuit open for {jp.signature}")
                self.events.append(f"HALF-OPEN {jp.signature}")
            try:
                result = proceed()
            except CircuitOpenError:
                raise  # our own refusal is not evidence the dependency failed
            except Exception:
                state.failures += 1
                if state.failures >= self.threshold:
                    state.open, state.opened_at = True, self._clock()
                    self.events.append(f"OPEN {jp.signature} after {state.failures}")
                raise  # observe and re-raise; advice never translates the target's exception
            if state.open or state.failures:
                self.events.append(f"CLOSE {jp.signature}")
            state.open, state.failures = False, 0
            return result

        return AroundAdvice(around, "breaker")


def _factory(breaker_order: int, retry_order: int,
             retry: RetryAspect, breaker: CircuitBreakerAspect) -> ProxyFactory:
    pointcut = MethodNamePointcut("FlakyGateway.charge")
    registry = AspectRegistry()
    registry.register(Advisor(pointcut, breaker.advice(), breaker_order))
    registry.register(Advisor(pointcut, retry.advice(), retry_order))
    return ProxyFactory(registry)


def main() -> None:
    sig = "FlakyGateway.charge"

    # --- arrangement A: breaker OUTSIDE retry (order 20 vs 30) --------------------------
    clock = ManualClock()
    breaker_a = CircuitBreakerAspect(threshold=2, cooldown=30.0, clock=clock.time)
    retry_a = RetryAspect(attempts=3, sleeper=lambda _: None)
    gw_a = FlakyGateway(fail_times=99)
    proxy_a = _factory(Order.TRANSACTION, Order.RETRY, retry_a, breaker_a).wrap(gw_a)

    for expected_calls, expected_failures in ((3, 1), (6, 2)):
        try:
            proxy_a.charge(10)
            raise AssertionError("expected ConnectionError")
        except ConnectionError:
            pass
        assert gw_a.calls == expected_calls, gw_a.calls
        assert breaker_a.failures(gw_a, sig) == expected_failures, breaker_a.failures(gw_a, sig)
    assert breaker_a.status(gw_a, sig) == "OPEN", breaker_a.status(gw_a, sig)
    print(f"A: breaker outside retry -> {gw_a.calls} gateway calls before opening "
          f"({breaker_a.failures(gw_a, sig)} counted failures, {retry_a.retries} retries)")

    # Open: the target is never invoked at all.
    try:
        proxy_a.charge(10)
        raise AssertionError("expected CircuitOpenError")
    except CircuitOpenError as exc:
        print(f"   next call short-circuits: {exc}")
    assert gw_a.calls == 6, gw_a.calls

    # --- arrangement B: breaker INSIDE retry (order 30 vs 20) ---------------------------
    breaker_b = CircuitBreakerAspect(threshold=2, cooldown=30.0, clock=clock.time)
    retry_b = RetryAspect(attempts=3, sleeper=lambda _: None)
    gw_b = FlakyGateway(fail_times=99)
    factory_b = _factory(Order.RETRY, Order.TRANSACTION, retry_b, breaker_b)
    proxy_b = factory_b.wrap(gw_b)

    try:
        proxy_b.charge(10)
        raise AssertionError("expected CircuitOpenError")
    except CircuitOpenError:
        pass
    # Same two aspects, same target, same threshold — order alone changed the blast radius.
    assert gw_b.calls == 2, gw_b.calls
    assert breaker_b.status(gw_b, sig) == "OPEN", breaker_b.status(gw_b, sig)
    assert breaker_b.events == [f"OPEN {sig} after 2", f"SHORT-CIRCUIT {sig}"], breaker_b.events
    print(f"B: breaker inside retry  -> {gw_b.calls} gateway calls in ONE logical call, and the "
          f"caller sees CircuitOpenError, not ConnectionError")
    # explain() reports weave order outermost-first, and does not invoke the gateway.
    applies = factory_b.explain(gw_b, "charge", 10)
    assert [a.split(" @ ")[0] for a in applies] == ["retry", "breaker"], applies
    assert gw_b.calls == 2, gw_b.calls
    print(f"   explain(): {[a.split(' @ ')[0] for a in applies]} (gateway untouched)")

    # --- per-target keying: a healthy sibling is unaffected -----------------------------
    gw_healthy = FlakyGateway(fail_times=0)
    assert factory_b.wrap(gw_healthy).charge(5) == "charged 5"
    assert breaker_b.status(gw_healthy, sig) == "CLOSED"
    assert breaker_b.status(gw_b, sig) == "OPEN"
    print("per-target state: sibling gateway still serves while gw_b's circuit is open")

    # --- half-open recovery -------------------------------------------------------------
    assert breaker_a.status(gw_a, sig) == "OPEN"
    clock.advance(30.0)
    assert breaker_a.status(gw_a, sig) == "HALF_OPEN", breaker_a.status(gw_a, sig)
    gw_a.fail_times = 0  # dependency recovers
    assert proxy_a.charge(10) == "charged 10"
    assert gw_a.calls == 7, gw_a.calls
    assert breaker_a.status(gw_a, sig) == "CLOSED"
    assert breaker_a.failures(gw_a, sig) == 0
    assert breaker_a.events == [f"OPEN {sig} after 2", f"SHORT-CIRCUIT {sig}",
                                f"HALF-OPEN {sig}", f"CLOSE {sig}"], breaker_a.events
    print(f"half-open trial after cooldown: {breaker_a.events[-2:]}")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
