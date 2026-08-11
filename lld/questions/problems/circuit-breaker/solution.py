"""Circuit Breaker — a CLOSED / OPEN / HALF_OPEN state machine guarding a flaky dependency.

Central abstraction: `CircuitBreaker.call(fn)`, which consults the current `BreakerState`, runs
the call if permitted, and feeds the outcome back into a `TripPolicy`. The policy decides when to
trip (consecutive failures or windowed failure rate), so the state machine never grows an if-else.

Patterns: State machine with explicit guarded transitions, Strategy (TripPolicy, FailureDetector),
Observer (StateListener), Decorator (`guard` wraps any callable), injected clock for the cool-down.
"""

from __future__ import annotations

import threading
import time
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass
from enum import Enum
from functools import wraps
from typing import Callable, Iterable, TypeVar

T = TypeVar("T")

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class CircuitBreakerError(Exception):
    """Base class for breaker failures."""


class CircuitOpenError(CircuitBreakerError):
    """Raised when the breaker rejects a call without attempting it."""

    def __init__(self, name: str, retry_after: float) -> None:
        super().__init__(f"circuit {name!r} is open; retry in {retry_after:.2f}s")
        self.name = name
        self.retry_after = retry_after


class TooManyProbesError(CircuitBreakerError):
    """Raised in HALF_OPEN when the probe budget for this trial is already spent."""


class InvalidConfigError(CircuitBreakerError):
    """Raised when the breaker is configured with nonsensical parameters."""


# ---------------------------------------------------------------------------
# States and outcomes
# ---------------------------------------------------------------------------


class BreakerState(Enum):
    CLOSED = "closed"        # traffic flows, failures are counted
    OPEN = "open"            # traffic is rejected immediately, cool-down is ticking
    HALF_OPEN = "half_open"  # a limited number of probes are allowed through


# Explicit rather than implied: every transition in the code is checked against this.
_LEGAL: dict[BreakerState, frozenset[BreakerState]] = {
    BreakerState.CLOSED: frozenset({BreakerState.OPEN}),
    BreakerState.OPEN: frozenset({BreakerState.HALF_OPEN}),
    BreakerState.HALF_OPEN: frozenset({BreakerState.CLOSED, BreakerState.OPEN}),
}


class Outcome(Enum):
    SUCCESS = "success"
    FAILURE = "failure"
    REJECTED = "rejected"  # never attempted; must not be counted as a failure


@dataclass(frozen=True, slots=True)
class Transition:
    at: float
    frm: BreakerState
    to: BreakerState
    reason: str

    def render(self) -> str:
        return f"t={self.at:>6.1f}s  {self.frm.value:<9} -> {self.to.value:<9}  {self.reason}"


@dataclass(slots=True)
class Metrics:
    calls: int = 0
    successes: int = 0
    failures: int = 0
    rejections: int = 0
    trips: int = 0

    def render(self) -> str:
        return (
            f"calls={self.calls} ok={self.successes} fail={self.failures} "
            f"rejected={self.rejections} trips={self.trips}"
        )


# ---------------------------------------------------------------------------
# What counts as a failure (Strategy)
# ---------------------------------------------------------------------------


class FailureDetector(ABC):
    """Not every exception means the dependency is unhealthy.

    A 404 from a downstream service is a correct answer; counting it towards the trip threshold
    opens the circuit because a client asked for something that does not exist.
    """

    @abstractmethod
    def is_failure(self, exc: BaseException) -> bool: ...


class AnyExceptionDetector(FailureDetector):
    def is_failure(self, exc: BaseException) -> bool:
        return True


class TypedFailureDetector(FailureDetector):
    """Counts only the exception types that actually indicate an unhealthy dependency."""

    def __init__(self, failure_types: tuple[type[BaseException], ...], ignore: tuple[type[BaseException], ...] = ()) -> None:
        self._failures = failure_types
        self._ignore = ignore

    def is_failure(self, exc: BaseException) -> bool:
        if isinstance(exc, self._ignore):
            return False
        return isinstance(exc, self._failures)


# ---------------------------------------------------------------------------
# When to trip (Strategy)
# ---------------------------------------------------------------------------


class TripPolicy(ABC):
    """Consumes call outcomes and answers one question: should the circuit open now?"""

    @abstractmethod
    def record(self, outcome: Outcome, now: float) -> None: ...

    @abstractmethod
    def should_trip(self, now: float) -> bool: ...

    @abstractmethod
    def reset(self) -> None: ...

    @abstractmethod
    def describe(self, now: float) -> str:
        """Human-readable current reading, for the transition log."""

    @property
    def name(self) -> str:
        return type(self).__name__


class ConsecutiveFailurePolicy(TripPolicy):
    """Trips after N failures in a row. Simple, and blind to a steady 40% error rate."""

    def __init__(self, threshold: int = 5) -> None:
        if threshold <= 0:
            raise InvalidConfigError("threshold must be positive")
        self._threshold = threshold
        self._streak = 0

    def record(self, outcome: Outcome, now: float) -> None:
        if outcome is Outcome.FAILURE:
            self._streak += 1
        elif outcome is Outcome.SUCCESS:
            self._streak = 0  # one success clears the streak entirely

    def should_trip(self, now: float) -> bool:
        return self._streak >= self._threshold

    def reset(self) -> None:
        self._streak = 0

    def describe(self, now: float) -> str:
        return f"{self._streak}/{self._threshold} consecutive failures"


class FailureRatePolicy(TripPolicy):
    """Trips when the failure rate over a rolling window exceeds a threshold.

    Requires a minimum sample count, because 1 failure out of 1 call is 100% and means nothing.
    That guard is the difference between a working breaker and one that flaps on startup.
    """

    def __init__(self, threshold: float = 0.5, window_seconds: float = 30.0, minimum_calls: int = 10) -> None:
        if not 0 < threshold <= 1 or window_seconds <= 0 or minimum_calls <= 0:
            raise InvalidConfigError("threshold must be in (0,1], window and minimum must be positive")
        self._threshold = threshold
        self._window = window_seconds
        self._minimum = minimum_calls
        self._samples: deque[tuple[float, bool]] = deque()  # (at, was_failure)

    def _evict(self, now: float) -> None:
        cutoff = now - self._window
        while self._samples and self._samples[0][0] <= cutoff:
            self._samples.popleft()

    def record(self, outcome: Outcome, now: float) -> None:
        if outcome is Outcome.REJECTED:
            return  # a call we never made says nothing about the dependency's health
        self._samples.append((now, outcome is Outcome.FAILURE))
        self._evict(now)

    def _rate(self, now: float) -> tuple[int, float]:
        self._evict(now)
        total = len(self._samples)
        if total == 0:
            return 0, 0.0
        return total, sum(1 for _, failed in self._samples if failed) / total

    def should_trip(self, now: float) -> bool:
        total, rate = self._rate(now)
        return total >= self._minimum and rate >= self._threshold

    def reset(self) -> None:
        self._samples.clear()

    def describe(self, now: float) -> str:
        total, rate = self._rate(now)
        return f"{rate:.0%} failure over {total} call(s) in {self._window:.0f}s (min {self._minimum})"


# ---------------------------------------------------------------------------
# Observers
# ---------------------------------------------------------------------------


class StateListener(ABC):
    """Told about every transition. Alerting lives here, never inside the state machine."""

    @abstractmethod
    def on_transition(self, name: str, transition: Transition) -> None: ...


class TransitionLog(StateListener):
    def __init__(self) -> None:
        self.entries: list[Transition] = []

    def on_transition(self, name: str, transition: Transition) -> None:
        self.entries.append(transition)

    def render(self) -> list[str]:
        return [t.render() for t in self.entries]


class AlertCounter(StateListener):
    """Second listener: counts only the transitions an on-call engineer cares about."""

    def __init__(self) -> None:
        self.pages = 0

    def on_transition(self, name: str, transition: Transition) -> None:
        if transition.to is BreakerState.OPEN:
            self.pages += 1


# ---------------------------------------------------------------------------
# The breaker
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BreakerConfig:
    cool_down_seconds: float = 10.0
    half_open_max_probes: int = 2
    half_open_successes_to_close: int = 2

    def validate(self) -> None:
        if self.cool_down_seconds <= 0:
            raise InvalidConfigError("cool_down_seconds must be positive")
        if self.half_open_max_probes <= 0:
            raise InvalidConfigError("half_open_max_probes must be positive")
        if self.half_open_successes_to_close > self.half_open_max_probes:
            raise InvalidConfigError("cannot require more successes than probes allowed")


class CircuitBreaker:
    """CLOSED -> OPEN -> HALF_OPEN -> (CLOSED | OPEN), with a bounded probe budget.

    Thread safety: one RLock guards the state, the probe counters and the trip policy. The
    critical section deliberately does *not* include the guarded call itself — holding a lock
    across a network call to a dependency that is already slow would turn a partial outage into
    a total one. State is read and updated under the lock; the call happens outside it, which
    means the probe budget is reserved before the call and released after.
    """

    def __init__(
        self,
        name: str,
        policy: TripPolicy | None = None,
        config: BreakerConfig | None = None,
        detector: FailureDetector | None = None,
        clock: Callable[[], float] = time.monotonic,
        fallback: Callable[[BaseException], object] | None = None,
    ) -> None:
        self.name = name
        self._policy: TripPolicy = policy or ConsecutiveFailurePolicy()
        self._config = config or BreakerConfig()
        self._config.validate()
        self._detector: FailureDetector = detector or AnyExceptionDetector()
        self._clock = clock
        self._fallback = fallback
        self._state = BreakerState.CLOSED
        self._opened_at = 0.0
        self._probes_in_flight = 0
        self._probes_started = 0
        self._probe_successes = 0
        self._listeners: list[StateListener] = []
        self.metrics = Metrics()
        self._lock = threading.RLock()

    # -- observation -------------------------------------------------------
    def subscribe(self, listener: StateListener) -> None:
        self._listeners.append(listener)

    @property
    def state(self) -> BreakerState:
        """Read the state, applying the cool-down first so callers never see a stale OPEN."""
        with self._lock:
            self._maybe_half_open(self._clock())
            return self._state

    def status(self) -> str:
        with self._lock:
            now = self._clock()
            return f"{self.name}[{self.state.value}] {self._policy.describe(now)} | {self.metrics.render()}"

    # -- transitions -------------------------------------------------------
    def _transition(self, target: BreakerState, reason: str, now: float) -> None:
        """Caller must hold the lock. Every state change in this class goes through here."""
        if target not in _LEGAL[self._state]:
            raise CircuitBreakerError(f"illegal transition {self._state.value} -> {target.value}")
        transition = Transition(now, self._state, target, reason)
        self._state = target
        if target is BreakerState.OPEN:
            self._opened_at = now
            self.metrics.trips += 1
            self._probes_started = self._probe_successes = self._probes_in_flight = 0
        elif target is BreakerState.HALF_OPEN:
            self._probes_started = self._probe_successes = self._probes_in_flight = 0
        elif target is BreakerState.CLOSED:
            self._policy.reset()
        for listener in self._listeners:
            listener.on_transition(self.name, transition)

    def _maybe_half_open(self, now: float) -> None:
        """Caller must hold the lock. The cool-down is checked lazily, not by a timer thread."""
        if self._state is BreakerState.OPEN and now - self._opened_at >= self._config.cool_down_seconds:
            self._transition(BreakerState.HALF_OPEN, "cool-down elapsed", now)

    # -- admission ---------------------------------------------------------
    def _admit(self, now: float) -> None:
        """Decide whether this call may proceed, reserving a probe slot if in HALF_OPEN."""
        self._maybe_half_open(now)
        if self._state is BreakerState.OPEN:
            self.metrics.rejections += 1
            self._policy.record(Outcome.REJECTED, now)
            raise CircuitOpenError(self.name, self._retry_after(now))
        if self._state is BreakerState.HALF_OPEN:
            if self._probes_started >= self._config.half_open_max_probes:
                self.metrics.rejections += 1
                raise TooManyProbesError(
                    f"circuit {self.name!r} is half-open; "
                    f"{self._config.half_open_max_probes} probe(s) already dispatched"
                )
            self._probes_started += 1
            self._probes_in_flight += 1

    def _retry_after(self, now: float) -> float:
        return max(0.0, self._opened_at + self._config.cool_down_seconds - now)

    # -- outcome handling --------------------------------------------------
    def _on_success(self, now: float) -> None:
        with self._lock:
            self.metrics.successes += 1
            self._policy.record(Outcome.SUCCESS, now)
            if self._state is BreakerState.HALF_OPEN:
                self._probes_in_flight -= 1
                self._probe_successes += 1
                if self._probe_successes >= self._config.half_open_successes_to_close:
                    self._transition(BreakerState.CLOSED, "probes succeeded", now)

    def _on_failure(self, now: float) -> None:
        with self._lock:
            self.metrics.failures += 1
            self._policy.record(Outcome.FAILURE, now)
            if self._state is BreakerState.HALF_OPEN:
                self._probes_in_flight -= 1
                # One failed probe is enough: the dependency is still sick, back off immediately.
                self._transition(BreakerState.OPEN, "probe failed", now)
            elif self._state is BreakerState.CLOSED and self._policy.should_trip(now):
                self._transition(BreakerState.OPEN, self._policy.describe(now), now)

    # -- the public call path ---------------------------------------------
    def call(self, fn: Callable[[], T]) -> T:
        """Run `fn` if the circuit permits. Raises CircuitOpenError without calling if it does not."""
        now = self._clock()
        with self._lock:
            self.metrics.calls += 1
            try:
                self._admit(now)
            except CircuitBreakerError as exc:
                if self._fallback is not None:
                    return self._fallback(exc)  # type: ignore[return-value]
                raise
        # Deliberately outside the lock: never hold a mutex across a call to a sick dependency.
        try:
            result = fn()
        except BaseException as exc:  # noqa: BLE001 - the detector decides what counts
            if self._detector.is_failure(exc):
                self._on_failure(self._clock())
            else:
                self._on_success(self._clock())  # a correct negative answer is a healthy call
            if self._fallback is not None:
                return self._fallback(exc)  # type: ignore[return-value]
            raise
        self._on_success(self._clock())
        return result

    def guard(self, fn: Callable[..., T]) -> Callable[..., T]:
        """Decorator form, so an existing client method can be wrapped without edits."""

        @wraps(fn)
        def wrapper(*args: object, **kwargs: object) -> T:
            return self.call(lambda: fn(*args, **kwargs))

        return wrapper

    def force_open(self, reason: str = "manual") -> None:
        """Operator override. Being able to trip a breaker by hand is a real requirement."""
        with self._lock:
            if self._state is not BreakerState.OPEN:
                self._transition(BreakerState.OPEN, reason, self._clock())


class BreakerRegistry:
    """One breaker per dependency, created lazily. Sharing a breaker across dependencies is a bug."""

    def __init__(self, factory: Callable[[str], CircuitBreaker]) -> None:
        self._factory = factory
        self._breakers: dict[str, CircuitBreaker] = {}
        self._lock = threading.Lock()

    def get(self, name: str) -> CircuitBreaker:
        with self._lock:
            breaker = self._breakers.get(name)
            if breaker is None:
                breaker = self._breakers[name] = self._factory(name)
            return breaker

    def states(self) -> dict[str, BreakerState]:
        with self._lock:
            return {name: b.state for name, b in self._breakers.items()}


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


class FakeClock:
    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class UpstreamDown(Exception):
    """The dependency is unhealthy."""


class NotFound(Exception):
    """A correct negative answer. Must not count towards the trip threshold."""


class FlakyService:
    """Scripted dependency: a list of outcomes replayed in order, so the demo is deterministic."""

    def __init__(self, script: Iterable[bool]) -> None:
        self._script = list(script)
        self._index = 0
        self.attempts = 0

    def fetch(self, item: str = "x") -> str:
        self.attempts += 1
        healthy = self._script[min(self._index, len(self._script) - 1)]
        self._index += 1
        if not healthy:
            raise UpstreamDown(f"upstream refused {item!r}")
        return f"payload({item})"


def demo() -> None:
    clock = FakeClock()
    log, alerts = TransitionLog(), AlertCounter()
    breaker = CircuitBreaker(
        "payments",
        policy=ConsecutiveFailurePolicy(threshold=3),
        config=BreakerConfig(cool_down_seconds=10.0, half_open_max_probes=2, half_open_successes_to_close=2),
        detector=TypedFailureDetector(failure_types=(UpstreamDown,), ignore=(NotFound,)),
        clock=clock,
    )
    breaker.subscribe(log)
    breaker.subscribe(alerts)

    healthy = FlakyService([True])
    assert breaker.call(healthy.fetch) == "payload(x)"
    assert breaker.state is BreakerState.CLOSED
    print(f"closed circuit passes traffic through: {breaker.status()}")

    # --- a NotFound is a correct answer, not a symptom ---------------------
    def missing() -> str:
        raise NotFound("no such customer")

    for _ in range(5):
        try:
            breaker.call(missing)
        except NotFound:
            pass
    assert breaker.state is BreakerState.CLOSED, "404s must never trip the breaker"
    print(f"5 NotFound errors ignored by the detector, still {breaker.state.value}")

    # --- three consecutive real failures trip it ---------------------------
    sick = FlakyService([False])
    for i in range(3):
        try:
            breaker.call(sick.fetch)
        except UpstreamDown:
            pass
        clock.advance(0.5)
    assert breaker.state is BreakerState.OPEN, breaker.state
    assert alerts.pages == 1, alerts.pages
    print(f"3 consecutive UpstreamDown -> {breaker.state.value}; on-call paged {alerts.pages}x")

    # --- open circuit fails fast without touching the dependency ----------
    attempts_before = sick.attempts
    try:
        breaker.call(sick.fetch)
        raise AssertionError("open circuit must reject")
    except CircuitOpenError as exc:
        print(f"fail fast: {exc}")
    assert sick.attempts == attempts_before, "an open circuit must not call the dependency at all"

    # --- cool-down elapses, but probes are strictly budgeted ---------------
    clock.advance(10.0)
    assert breaker.state is BreakerState.HALF_OPEN, breaker.state
    print(f"after a {10.0:.0f}s cool-down: {breaker.state.value}, probe budget 2")

    still_sick = FlakyService([False])
    try:
        breaker.call(still_sick.fetch)
    except UpstreamDown:
        pass
    assert breaker.state is BreakerState.OPEN, "one failed probe re-opens immediately"
    print("first probe failed -> straight back to open, no half-open storm")

    # --- half-open admits at most N probes, even if they are all in flight -
    clock.advance(10.0)
    assert breaker.state is BreakerState.HALF_OPEN
    hanging = FlakyService([True, True, True])
    breaker.call(hanging.fetch)  # probe 1 of 2 succeeds
    assert breaker.state is BreakerState.HALF_OPEN, "one success is not enough to close"
    breaker.call(hanging.fetch)  # probe 2 of 2 succeeds -> close
    assert breaker.state is BreakerState.CLOSED, breaker.state
    print(f"2 successful probes closed the circuit: {breaker.state.value}")

    # --- probe budget holds under real concurrency -------------------------
    # Five threads race into a half-open circuit whose probes are parked on a gate, so every
    # thread has been admitted-or-rejected before any probe completes. Exactly 2 may pass.
    breaker.force_open("manual drain")
    clock.advance(10.0)
    assert breaker.state is BreakerState.HALF_OPEN
    gate = threading.Event()
    attempted = threading.Semaphore(0)
    verdicts: list[str] = []
    verdict_lock = threading.Lock()

    def parked_probe() -> str:
        attempted.release()   # admitted: record the attempt, then block inside the call
        gate.wait(timeout=2.0)
        return "ok"

    def racer() -> None:
        try:
            breaker.call(parked_probe)
            outcome = "admitted"
        except CircuitBreakerError:
            attempted.release()  # rejected: record the attempt too
            outcome = "rejected"
        with verdict_lock:
            verdicts.append(outcome)

    racers = [threading.Thread(target=racer) for _ in range(5)]
    for thread in racers:
        thread.start()
    for _ in range(5):
        attempted.acquire()   # every racer has now been admitted or rejected
    gate.set()
    for thread in racers:
        thread.join()
    assert verdicts.count("admitted") == 2, verdicts
    assert verdicts.count("rejected") == 3, verdicts
    print(f"5 threads raced a half-open circuit: {verdicts.count('admitted')} probes admitted, "
          f"{verdicts.count('rejected')} rejected by the budget")
    assert breaker.state is BreakerState.CLOSED, "two successful probes close it"

    # --- fallback hook: degrade instead of raising -------------------------
    fallback_clock = FakeClock()
    cached = CircuitBreaker(
        "catalog",
        policy=ConsecutiveFailurePolicy(threshold=2),
        config=BreakerConfig(cool_down_seconds=5.0),
        clock=fallback_clock,
        fallback=lambda exc: "stale-cache",
    )
    down = FlakyService([False])
    results = [cached.call(down.fetch) for _ in range(4)]
    assert results == ["stale-cache"] * 4, results
    assert cached.state is BreakerState.OPEN, cached.state
    assert down.attempts == 2, f"only the pre-trip calls reached the dependency, got {down.attempts}"
    print(f"fallback served {len(results)} degraded responses; dependency touched {down.attempts}x")

    # --- decorator form -----------------------------------------------------
    ok = FlakyService([True])
    guarded = cached.guard(ok.fetch)
    assert guarded("sku-1") == "stale-cache", "still open, so the fallback answers"
    fallback_clock.advance(5.0)
    assert cached.state is BreakerState.HALF_OPEN
    assert guarded("sku-1") == "payload(sku-1)", "half-open probe reaches the real service"
    print("decorator form works and respects the same state machine")

    # --- the other trip policy: a steady error rate, never 3 in a row ------
    rate_clock = FakeClock()
    rated = CircuitBreaker(
        "search",
        policy=FailureRatePolicy(threshold=0.5, window_seconds=30.0, minimum_calls=6),
        config=BreakerConfig(cool_down_seconds=5.0),
        clock=rate_clock,
    )
    alternating = FlakyService([False, True] * 6)
    for _ in range(10):
        try:
            rated.call(alternating.fetch)
        except (UpstreamDown, CircuitOpenError):
            pass
        rate_clock.advance(1.0)
    assert rated.state is BreakerState.OPEN, rated.status()
    print("FailureRatePolicy tripped on alternating traffic that never had 3 failures in a row")
    print(f"  {rated.status()}")

    streaky = CircuitBreaker("search-consecutive", policy=ConsecutiveFailurePolicy(3), clock=FakeClock())
    alt2 = FlakyService([False, True] * 6)
    for _ in range(10):
        try:
            streaky.call(alt2.fetch)
        except (UpstreamDown, CircuitOpenError):
            pass
    assert streaky.state is BreakerState.CLOSED, "same traffic, the streak policy never trips"
    print("  same traffic under ConsecutiveFailurePolicy: still closed — the seam matters")

    # --- edge case: illegal configuration -----------------------------------
    try:
        BreakerConfig(half_open_max_probes=1, half_open_successes_to_close=3).validate()
        raise AssertionError("requiring more successes than probes must be rejected")
    except InvalidConfigError as exc:
        print(f"config validated: {exc}")

    # --- registry: one breaker per dependency -------------------------------
    registry = BreakerRegistry(lambda name: CircuitBreaker(name, clock=FakeClock()))
    registry.get("payments")
    registry.get("catalog")
    assert registry.get("payments") is registry.get("payments"), "same breaker per name"
    assert set(registry.states()) == {"payments", "catalog"}
    rendered = {name: state.value for name, state in registry.states().items()}
    print(f"registry holds {len(rendered)} independent breakers: {rendered}")

    print("transition log:")
    for line in log.render():
        print(f"  {line}")

    print("all circuit breaker invariants hold")


if __name__ == "__main__":
    demo()
