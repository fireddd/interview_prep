"""Extension 2 (Senior) — Bulkhead: cap concurrent in-flight calls per dependency.

An open circuit protects you from a dependency that *fails*. It does nothing about one that
*hangs*: every thread that calls it is still parked in `fn()`, the breaker is CLOSED and happy,
and the pool drains until the whole process is dead from one sick downstream. The bulkhead is the
second admission gate — at most N calls to this dependency may be in flight at once, and callers
beyond N are rejected instantly rather than queueing on the dependency itself.

Structurally this is the same reservation shape as the half-open probe budget: reserve at
admission, release at completion. The interesting question is **which gate goes first**, and it
has exactly one right answer:

    the bulkhead slot must be taken *before* the breaker admits, never after.

Both alternatives are demonstrated below, because both are things people actually write:

  * **Slot taken inside the guarded call** (`_InsideFnBulkhead`). Saturation now leaves the
    bulkhead as an exception thrown by `fn`, so the failure *detector* sees it and books it as a
    dependency failure. A load spike against a perfectly healthy service trips its circuit — and
    in HALF_OPEN, one shed call kills the trial outright. The breaker manufactures the outage.
  * **Slot taken in `_admit`, after the probe reservation** (`_AdmitBulkhead`). The tempting one,
    since `_admit` is genuinely where reservations belong. But the probe reservation is released
    only by an *outcome* — `_on_success` or `_on_failure` — and a shed caller has no outcome to
    report and no public method to hand the reservation back. `_probes_started` stays
    incremented, and once the leak drops the budget below `half_open_successes_to_close` the
    breaker is wedged in HALF_OPEN forever: no cool-down applies to HALF_OPEN, so nothing rescues
    it. This is the hung-probe wedge, reached by a different route.

The price of the correct ordering, stated plainly: a call that the *breaker* would have rejected
still occupies a bulkhead slot for the duration of the rejection. That is local work only —
microseconds — because an OPEN breaker never touches the dependency, so the slot is returned
before it matters.

Second decision: **bulkhead rejections are not fed to the trip policy.** Saturation correlates
with a slow dependency, so it is tempting. But then a traffic spike against a perfectly healthy
service opens its circuit — the breaker manufacturing the outage it exists to contain. Saturation
gets its own counter (`Bulkhead.rejections`) and its own alert, not a vote on health.

Client contract delta:
  * `call` may now raise `BulkheadFullError` **while the circuit is CLOSED**. It means "we are
    saturated", not "the dependency is down", and it carries no `retry_after` because recovery
    depends on other callers finishing, not on a clock.
  * A rejected call still never reaches `fn`, and still never affects the trip policy or the
    probe budget.
  * The bulkhead sits outside the breaker, so a fallback configured on the breaker does **not**
    see `BulkheadFullError`. Wrap the outer object if you want saturation degraded too.

    python3 problems/circuit-breaker/extension_2_bulkhead.py
"""
from __future__ import annotations

import threading
from typing import Callable, TypeVar

from solution import (
    BreakerConfig,
    BreakerState,
    CircuitBreaker,
    CircuitBreakerError,
    ConsecutiveFailurePolicy,
    FakeClock,
    FlakyService,
    InvalidConfigError,
    TooManyProbesError,
)

T = TypeVar("T")


class BulkheadFullError(CircuitBreakerError):
    """Raised when the concurrency budget for this dependency is exhausted."""

    def __init__(self, name: str, limit: int) -> None:
        super().__init__(f"bulkhead {name!r} is full; {limit} call(s) already in flight")
        self.name = name
        self.limit = limit


class Bulkhead:
    """A counting semaphore with metrics. Reserve at admission, release on completion."""

    def __init__(self, name: str, max_concurrent: int, max_wait_seconds: float = 0.0) -> None:
        if max_concurrent <= 0:
            raise InvalidConfigError("max_concurrent must be positive")
        if max_wait_seconds < 0:
            raise InvalidConfigError("max_wait_seconds must not be negative")
        self.name = name
        self.limit = max_concurrent
        self._wait = max_wait_seconds
        self._slots = threading.Semaphore(max_concurrent)
        self._lock = threading.Lock()
        self.in_flight = 0
        self.peak_in_flight = 0
        self.rejections = 0

    def acquire(self) -> None:
        """Reserve a slot or raise. A bounded wait is allowed; an unbounded one is not — that is
        just the dependency's queue moved into your process."""
        got = self._slots.acquire(blocking=self._wait > 0, timeout=self._wait or None)
        if not got:
            with self._lock:
                self.rejections += 1
            raise BulkheadFullError(self.name, self.limit)
        with self._lock:
            self.in_flight += 1
            self.peak_in_flight = max(self.peak_in_flight, self.in_flight)

    def release(self) -> None:
        with self._lock:
            self.in_flight -= 1
        self._slots.release()

    def render(self) -> str:
        return f"{self.name}: {self.in_flight}/{self.limit} in flight, peak {self.peak_in_flight}, shed {self.rejections}"


class BulkheadBreaker:
    """Composes a bulkhead with a breaker. Slot first, breaker second — see the module docstring."""

    def __init__(self, breaker: CircuitBreaker, bulkhead: Bulkhead) -> None:
        self._breaker = breaker
        self._bulkhead = bulkhead

    def call(self, fn: Callable[[], T]) -> T:
        self._bulkhead.acquire()
        try:
            return self._breaker.call(fn)
        finally:
            # finally, not else: a CircuitOpenError must return the slot too, or an open circuit
            # would leak the whole concurrency budget in a few milliseconds.
            self._bulkhead.release()

    def guard(self, fn: Callable[..., T]) -> Callable[..., T]:
        def wrapper(*args: object, **kwargs: object) -> T:
            return self.call(lambda: fn(*args, **kwargs))

        return wrapper

    @property
    def state(self) -> BreakerState:
        return self._breaker.state

    def status(self) -> str:
        return f"{self._breaker.status()} | {self._bulkhead.render()}"


class _InsideFnBulkhead:
    """Wrong ordering #1: the slot is taken inside the guarded call. Do not copy.

    Saturation now surfaces as an exception raised by `fn`, so the failure detector classifies it
    as a dependency failure. A load spike against a healthy service trips its circuit.
    """

    def __init__(self, breaker: CircuitBreaker, bulkhead: Bulkhead) -> None:
        self._breaker = breaker
        self._bulkhead = bulkhead

    def call(self, fn: Callable[[], T]) -> T:
        def gated() -> T:
            self._bulkhead.acquire()
            try:
                return fn()
            finally:
                self._bulkhead.release()

        return self._breaker.call(gated)


class _AdmitBulkhead(CircuitBreaker):
    """Wrong ordering #2: the slot is taken in `_admit`, after the probe reservation. Do not copy.

    This is the tempting one, because `_admit` is genuinely where reservations belong. But the
    probe slot is reserved by `super()._admit` one line earlier and is released only by an
    outcome, so a shed call leaks it. (Note also that `_admit` runs under the breaker's lock: a
    bulkhead with a queue would block there, holding the lock across a wait — the one thing the
    design promises never to do.)
    """

    def __init__(self, bulkhead: Bulkhead, **kwargs: object) -> None:
        super().__init__(**kwargs)  # type: ignore[arg-type]
        self._bh = bulkhead
        self._local = threading.local()

    def _admit(self, now: float) -> None:
        super()._admit(now)      # reserves a probe slot in HALF_OPEN
        self._bh.acquire()       # raises here -> that reservation is never handed back
        self._local.held = True

    def call(self, fn: Callable[[], T]) -> T:
        self._local.held = False
        try:
            return super().call(fn)
        finally:
            if getattr(self._local, "held", False):
                self._local.held = False
                self._bh.release()


def main() -> None:
    clock = FakeClock()
    breaker = CircuitBreaker(
        "inventory",
        policy=ConsecutiveFailurePolicy(threshold=3),
        config=BreakerConfig(cool_down_seconds=10.0, half_open_max_probes=2, half_open_successes_to_close=2),
        clock=clock,
    )
    bulkhead = Bulkhead("inventory", max_concurrent=3)
    guarded = BulkheadBreaker(breaker, bulkhead)

    # --- a healthy but hanging dependency: 8 threads, 3 slots -------------------------------
    gate = threading.Event()
    arrived = threading.Semaphore(0)
    calls_reaching_dependency = threading.Semaphore(0)

    def parked_call() -> str:
        calls_reaching_dependency.release()
        arrived.release()          # admitted: report, then hang like a slow dependency
        gate.wait(timeout=5.0)
        return "ok"

    verdicts: list[str] = []
    vlock = threading.Lock()

    def racer() -> None:
        try:
            guarded.call(parked_call)
            verdict = "admitted"
        except CircuitBreakerError as exc:
            arrived.release()
            verdict = type(exc).__name__
        with vlock:
            verdicts.append(verdict)

    workers = [threading.Thread(target=racer) for _ in range(8)]
    for w in workers:
        w.start()
    for _ in range(8):
        assert arrived.acquire(timeout=5.0), "a racer never reported"

    # Every thread has now been admitted or shed, and no admitted call has completed.
    assert bulkhead.in_flight == 3, bulkhead.in_flight
    gate.set()
    for w in workers:
        w.join(timeout=5.0)

    assert verdicts.count("admitted") == 3, verdicts
    assert verdicts.count("BulkheadFullError") == 5, verdicts
    assert bulkhead.peak_in_flight == 3, bulkhead.peak_in_flight
    assert bulkhead.in_flight == 0, "every slot must come back"
    assert bulkhead.rejections == 5, bulkhead.rejections
    reached = sum(1 for _ in iter(lambda: calls_reaching_dependency.acquire(blocking=False), False))
    assert reached == 3, f"only admitted calls may touch the dependency, got {reached}"
    print(f"8 threads, 3 slots: 3 admitted, 5 shed instantly — {guarded.status()}")

    # Shedding is not a health signal: the circuit never learned anything from those 5.
    assert breaker.state is BreakerState.CLOSED, breaker.status()
    assert breaker.metrics.failures == 0, breaker.metrics.render()
    assert breaker.metrics.calls == 3, "the breaker never saw the shed calls at all"
    print(f"  saturation did not vote on health: {breaker.metrics.render()}")

    # --- a bounded queue: a waiter gets the slot a finisher hands back -----------------------
    queued = Bulkhead("inventory-q", max_concurrent=1, max_wait_seconds=2.0)
    holder_gate = threading.Event()
    holding = threading.Semaphore(0)
    q_breaker = CircuitBreaker("inventory-q", clock=FakeClock())
    q_guarded = BulkheadBreaker(q_breaker, queued)
    results: list[str] = []

    def holder() -> None:
        def body() -> str:
            holding.release()
            holder_gate.wait(timeout=5.0)
            return "first"

        results.append(q_guarded.call(body))

    t = threading.Thread(target=holder)
    t.start()
    assert holding.acquire(timeout=5.0)
    holder_gate.set()
    results.append(q_guarded.call(lambda: "second"))  # waited for the slot instead of being shed
    t.join(timeout=5.0)
    assert sorted(results) == ["first", "second"], results
    assert queued.rejections == 0, "a bounded wait absorbed the contention"
    print(f"bounded wait: both calls served, none shed — {queued.render()}")

    # --- the two wrong orderings, each failing in its own way --------------------------------
    _show_saturation_read_as_failure()
    _show_the_wedge()

    # --- and the correct ordering under the same pressure ------------------------------------
    clock2 = FakeClock()
    ok_breaker = CircuitBreaker(
        "search",
        config=BreakerConfig(cool_down_seconds=10.0, half_open_max_probes=2, half_open_successes_to_close=2),
        clock=clock2,
    )
    tight = Bulkhead("search", max_concurrent=1)
    safe = BulkheadBreaker(ok_breaker, tight)
    ok_breaker.force_open("manual drain")
    clock2.advance(10.0)
    assert ok_breaker.state is BreakerState.HALF_OPEN

    probe_gate = threading.Event()
    probe_started = threading.Semaphore(0)
    service = FlakyService([True, True, True])

    def slow_probe() -> str:
        probe_started.release()
        probe_gate.wait(timeout=5.0)
        return service.fetch()

    first = threading.Thread(target=lambda: safe.call(slow_probe))
    first.start()
    assert probe_started.acquire(timeout=5.0)
    try:
        safe.call(service.fetch)  # bulkhead full — must be shed *before* a probe is reserved
        raise AssertionError("the tight bulkhead must shed this call")
    except BulkheadFullError:
        pass
    probe_gate.set()
    first.join(timeout=5.0)

    # The shed call cost nothing: probe 1 succeeded, probe 2 is still available, and using it
    # closes the circuit. With the naive ordering this second probe would have been consumed.
    assert ok_breaker.state is BreakerState.HALF_OPEN, ok_breaker.status()
    assert safe.call(service.fetch) == "payload(x)"
    assert ok_breaker.state is BreakerState.CLOSED, ok_breaker.status()
    assert tight.rejections == 1, tight.rejections
    print(f"correct ordering: shed call left the probe budget intact -> {ok_breaker.state.value}")

    print("\nextension 2 ok")


def _park_one_call_then_shed(target: object, service: FlakyService) -> None:
    """Park one call inside the guarded body so the next caller meets a full bulkhead."""
    gate = threading.Event()
    started = threading.Semaphore(0)

    def slow_probe() -> str:
        started.release()
        gate.wait(timeout=5.0)
        return service.fetch()

    t = threading.Thread(target=lambda: target.call(slow_probe))  # type: ignore[attr-defined]
    t.start()
    assert started.acquire(timeout=5.0)
    try:
        target.call(service.fetch)  # type: ignore[attr-defined]
        raise AssertionError("expected the bulkhead to shed this call")
    except BulkheadFullError:
        pass
    gate.set()
    t.join(timeout=5.0)


def _show_saturation_read_as_failure() -> None:
    """Wrong ordering #1: a load spike on a healthy dependency trips its circuit."""
    clock = FakeClock()
    breaker = CircuitBreaker(
        "spiky",
        config=BreakerConfig(cool_down_seconds=10.0, half_open_max_probes=2, half_open_successes_to_close=2),
        clock=clock,
    )
    naive = _InsideFnBulkhead(breaker, Bulkhead("spiky", max_concurrent=1))
    breaker.force_open("manual drain")
    clock.advance(10.0)
    assert breaker.state is BreakerState.HALF_OPEN
    service = FlakyService([True, True, True, True])
    _park_one_call_then_shed(naive, service)

    # The shed call never reached the dependency, yet the breaker booked it as a failed probe.
    assert breaker.metrics.failures == 1, breaker.metrics.render()
    assert breaker.state is BreakerState.OPEN, breaker.status()
    assert breaker.metrics.trips == 2, "the trial was killed by our own back-pressure"
    assert service.attempts == 1, service.attempts
    print(f"wrong ordering #1 (slot inside fn): healthy dependency re-opened -> {breaker.status()}")


def _show_the_wedge() -> None:
    """Wrong ordering #2: the slot is taken in `_admit`, and one shed call wedges HALF_OPEN."""
    clock = FakeClock()
    breaker = _AdmitBulkhead(
        Bulkhead("wedged", max_concurrent=1),
        name="wedged",
        config=BreakerConfig(cool_down_seconds=10.0, half_open_max_probes=2, half_open_successes_to_close=2),
        clock=clock,
    )
    breaker.force_open("manual drain")
    clock.advance(10.0)
    assert breaker.state is BreakerState.HALF_OPEN
    service = FlakyService([True, True, True, True])
    _park_one_call_then_shed(breaker, service)

    # Probe 1 succeeded, probe 2 was reserved and abandoned with no outcome. One success is not
    # two, so the circuit cannot close — and the budget is spent, so it can never be tried again.
    assert breaker.state is BreakerState.HALF_OPEN, breaker.status()
    clock.advance(1_000.0)  # no cool-down applies to HALF_OPEN; time does not help
    assert breaker.state is BreakerState.HALF_OPEN, "wedged forever"
    for _ in range(3):
        try:
            breaker.call(service.fetch)
            raise AssertionError("the probe budget is spent; this must be rejected")
        except TooManyProbesError as exc:
            last = exc
    print(f"wrong ordering #2 (slot in _admit): {last}")
    assert breaker.state is BreakerState.HALF_OPEN
    assert service.attempts == 1, f"a healthy dependency served exactly one call, got {service.attempts}"
    print("  a healthy dependency, permanently unreachable — this is why the slot goes first")


if __name__ == "__main__":
    main()
