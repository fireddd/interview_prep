"""Extension 1 (SDE-1) — Composite trip policy: trip when *any* signal says so.

Consecutive-failure trips fast on a total outage and is blind to a steady 40% error rate.
Failure-rate catches the steady bleed but needs a minimum sample count, so it sits on its hands
through the first three hard failures of a real outage. Production wants both, and the answer is
not a third policy with two thresholds inside it — it is a policy that *composes* policies.

`AnyOfPolicy` is a TripPolicy that holds other TripPolicies, fans `record`/`reset` out to all of
them, and trips as soon as one of them would. `CircuitBreaker` is untouched: it already talks to
the `TripPolicy` interface and never asks what is behind it. If you found yourself adding a second
threshold to `CircuitBreaker.__init__`, or an `if` in `_on_failure`, the Strategy seam was there
and you walked past it.

Two details that are easy to get wrong and are what this tier is actually testing:
  * `reset()` must fan out. The breaker resets the policy when it closes; a composite that resets
    only itself leaves a full rate window behind and re-trips on the next single failure.
  * `describe()` must name the child that fired, because the breaker passes `describe()` straight
    into the transition reason. "50% failure over 7 calls" and "3 consecutive failures" are
    different pages for the on-call engineer.

Client contract delta: none. `call` behaves identically; only the transition *reason* string gets
richer. That is the tell that this belonged behind the existing seam.

    python3 problems/circuit-breaker/extension_1_composite_policy.py
"""
from __future__ import annotations

from solution import (
    BreakerConfig,
    BreakerState,
    CircuitBreaker,
    CircuitOpenError,
    ConsecutiveFailurePolicy,
    FailureRatePolicy,
    FakeClock,
    FlakyService,
    InvalidConfigError,
    Outcome,
    TransitionLog,
    TripPolicy,
    UpstreamDown,
)


class AnyOfPolicy(TripPolicy):
    """Trips when any member policy would trip. Members stay independent and reusable."""

    def __init__(self, *policies: TripPolicy) -> None:
        if not policies:
            raise InvalidConfigError("AnyOfPolicy needs at least one member policy")
        self._policies = policies
        self._fired: TripPolicy | None = None

    def record(self, outcome: Outcome, now: float) -> None:
        # Every member sees every outcome, including REJECTED — each decides what to ignore.
        for policy in self._policies:
            policy.record(outcome, now)

    def should_trip(self, now: float) -> bool:
        for policy in self._policies:
            if policy.should_trip(now):
                self._fired = policy  # remembered so describe() can name the cause
                return True
        return False

    def reset(self) -> None:
        for policy in self._policies:
            policy.reset()
        self._fired = None

    def describe(self, now: float) -> str:
        if self._fired is not None:
            return f"{self._fired.name}: {self._fired.describe(now)}"
        return " | ".join(f"{p.name}({p.describe(now)})" for p in self._policies)

    @property
    def name(self) -> str:
        return f"AnyOf({', '.join(p.name for p in self._policies)})"


def _build(clock: FakeClock, policy: TripPolicy, log: TransitionLog) -> CircuitBreaker:
    breaker = CircuitBreaker(
        "orders",
        policy=policy,
        config=BreakerConfig(cool_down_seconds=5.0, half_open_max_probes=2, half_open_successes_to_close=2),
        clock=clock,
    )
    breaker.subscribe(log)
    return breaker


def _drive(breaker: CircuitBreaker, service: FlakyService, calls: int, clock: FakeClock) -> None:
    for _ in range(calls):
        try:
            breaker.call(service.fetch)
        except (UpstreamDown, CircuitOpenError):
            pass
        clock.advance(1.0)


def main() -> None:
    # --- case 1: a hard outage. The streak policy fires first, before the rate policy has
    #             enough samples to say anything at all. --------------------------------------
    clock, log = FakeClock(), TransitionLog()
    fast = _build(clock, AnyOfPolicy(ConsecutiveFailurePolicy(3), FailureRatePolicy(0.5, 30.0, 6)), log)
    _drive(fast, FlakyService([False]), calls=3, clock=clock)

    assert fast.state is BreakerState.OPEN, fast.status()
    assert len(log.entries) == 1, log.render()
    assert log.entries[0].reason.startswith("ConsecutiveFailurePolicy:"), log.entries[0].reason
    assert "3/3 consecutive failures" in log.entries[0].reason, log.entries[0].reason
    print(f"hard outage  -> {log.entries[0].render()}")

    rate_only = CircuitBreaker("orders-rate", policy=FailureRatePolicy(0.5, 30.0, 6), clock=FakeClock())
    _drive(rate_only, FlakyService([False]), calls=3, clock=FakeClock())
    assert rate_only.state is BreakerState.CLOSED, "3 samples is under the minimum; rate alone waits"
    print(f"  same traffic, FailureRatePolicy alone: still {rate_only.state.value} — {rate_only.status()}")

    # --- case 2: a steady bleed. Never 3 failures in a row, so only the rate policy fires. ----
    clock, log = FakeClock(), TransitionLog()
    steady = _build(clock, AnyOfPolicy(ConsecutiveFailurePolicy(3), FailureRatePolicy(0.5, 30.0, 6)), log)
    _drive(steady, FlakyService([False, True] * 6), calls=7, clock=clock)

    assert steady.state is BreakerState.OPEN, steady.status()
    assert log.entries[0].reason.startswith("FailureRatePolicy:"), log.entries[0].reason
    assert "57% failure over 7 call(s)" in log.entries[0].reason, log.entries[0].reason
    print(f"steady bleed -> {log.entries[0].render()}")

    streak_only = CircuitBreaker("orders-streak", policy=ConsecutiveFailurePolicy(3), clock=FakeClock())
    _drive(streak_only, FlakyService([False, True] * 6), calls=7, clock=FakeClock())
    assert streak_only.state is BreakerState.CLOSED, "alternating traffic never reaches 3 in a row"
    print(f"  same traffic, ConsecutiveFailurePolicy alone: still {streak_only.state.value}")

    # --- case 3: reset must fan out to every member. -----------------------------------------
    # The breaker resets the policy when it closes. At this point the rate window holds
    # 4 failures / 3 successes = 57%, comfortably over its 50% threshold with 7 >= 6 samples.
    # If the composite swallowed reset(), the very next failure would re-open the circuit.
    clock.advance(5.0)  # t=12, cool-down elapsed
    assert steady.state is BreakerState.HALF_OPEN, steady.status()
    recovered = FlakyService([True, True])
    steady.call(recovered.fetch)
    assert steady.state is BreakerState.HALF_OPEN, "one probe is not enough"
    steady.call(recovered.fetch)
    assert steady.state is BreakerState.CLOSED, steady.status()

    clock.advance(1.0)  # t=13, still well inside the 30s rate window
    try:
        steady.call(FlakyService([False]).fetch)
    except UpstreamDown:
        pass
    assert steady.state is BreakerState.CLOSED, "reset did not fan out: a stale window re-tripped it"
    status = steady.status()
    assert "1/3 consecutive failures" in status, status
    assert "over 1 call(s)" in status, status  # window cleared: only the post-close failure is in it
    print(f"after close  -> {status}")

    # --- guard rails ---------------------------------------------------------------------------
    try:
        AnyOfPolicy()
        raise AssertionError("an empty composite must be rejected")
    except InvalidConfigError as exc:
        print(f"config validated: {exc}")

    assert len(log.entries) == 3, log.render()  # open, half_open, closed
    print("transition log:")
    for line in log.render():
        print(f"  {line}")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
