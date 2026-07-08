"""
=============================================================================
Day 16 — Fault Tolerance: Timeouts, Retries, Circuit Breakers, Bulkheads
=============================================================================

Probed at: Amazon, Stripe, Uber, Netflix-style loops, Google, DE Shaw.

Distributed systems fail PARTIALLY: one dependency gets slow, and if you're not
careful your whole service melts down retrying it. This lesson builds the
standard resilience toolkit as a runnable IN-PROCESS model — a flaky dependency
whose failures are INJECTED deterministically, driven through a real circuit
breaker state machine.

No real time passes (a FakeClock), no real randomness in asserts (seeded), no
real network. The point is to watch the state machine transition and to see why
JITTER matters in the numbers.

-----------------------------------------------------------------------------
THE FAILURE YOU'RE DEFENDING AGAINST
-----------------------------------------------------------------------------
A downstream slows down. Callers block on it, threads/connections pile up, the
caller runs out of workers, and now the CALLER is down too — the failure has
CASCADED. Worse, everyone retries at once and hammers the recovering dependency
back into the ground (a RETRY STORM / THUNDERING HERD). The tools below each cut
one link in that chain.

-----------------------------------------------------------------------------
1. TIMEOUTS — never wait forever
-----------------------------------------------------------------------------
Every remote call needs a deadline. Without one, a hung dependency holds your
resources hostage indefinitely. Set it from the dependency's p99, not a guess.
No timeout is the #1 cause of cascading failure.

-----------------------------------------------------------------------------
2. RETRIES + EXPONENTIAL BACKOFF + JITTER
-----------------------------------------------------------------------------
Retry only IDEMPOTENT / retryable failures (timeouts, 503, connection reset) —
never a 400/409. Back off exponentially: 1st retry after ~b, then 2b, 4b, 8b...
so you stop hammering. But pure exponential backoff SYNCHRONIZES clients: if 1000
callers failed at t=0 they ALL retry at t=b, again at t=2b — thundering herd.

JITTER breaks the synchronization by randomizing each delay. "Full jitter"
picks a uniform delay in [0, backoff]. It spreads the retries across the window
so the recovering dependency sees a smooth trickle, not a spike. This demo
MEASURES the spread with and without jitter to prove it.

    backoff(attempt) = base * 2**attempt           (cap it!)
    no jitter : delay = backoff                     (everyone lands together)
    full jitter: delay = uniform(0, backoff)        (spread out)

-----------------------------------------------------------------------------
3. CIRCUIT BREAKER — stop calling a thing that's clearly down
-----------------------------------------------------------------------------
Retries help transient blips; they HURT a hard-down dependency (you just add
load). A circuit breaker is a state machine that trips OPEN after N consecutive
failures and then FAILS FAST (no call) for a cooldown, giving the dependency
room to recover. States:

    CLOSED     normal; calls pass through; count consecutive failures.
       | failure_count >= threshold
       v
    OPEN       fail fast immediately (don't even call) until cooldown elapses.
       | cooldown elapsed
       v
    HALF_OPEN  let a LIMITED number of trial calls through.
       |-- trial succeeds (enough) --> CLOSED   (recovered)
       '-- trial fails            --> OPEN      (back off again)

This is the single most-asked resilience pattern. Be able to name the three
states and every transition.

-----------------------------------------------------------------------------
4. BULKHEAD ISOLATION
-----------------------------------------------------------------------------
Named after a ship's watertight compartments: partition resources so one
flooded compartment doesn't sink the ship. Give each dependency its OWN pool
(threads / connections / concurrency limit). If dependency X hangs, it can
exhaust only X's pool — calls to Y still have capacity. Prevents one slow
dependency from consuming ALL the caller's threads.

-----------------------------------------------------------------------------
5. GRACEFUL DEGRADATION
-----------------------------------------------------------------------------
When a dependency is unavailable, return a DEGRADED-but-useful response instead
of an error: serve stale cache, hide the personalized module and show a generic
one, drop the recommendation carousel but still render the page. Decide per
feature what "good enough" looks like when a dependency is down.

-----------------------------------------------------------------------------
WHY THIS MATTERS / THE GOTCHA
-----------------------------------------------------------------------------
The gotcha: candidates say "add retries" and stop. Retries WITHOUT a circuit
breaker, backoff, and jitter AMPLIFY an outage. The senior answer layers them:
timeout -> bounded retries with jittered backoff -> circuit breaker to fail fast
-> bulkhead to contain -> graceful degradation for the user. Name the layers.
=============================================================================
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Callable


# --- Injectable clock (deterministic; no wall-clock) ------------------------

class FakeClock:
    def __init__(self, start: float = 0.0):
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


# --- A flaky dependency with DETERMINISTIC, injected failures ---------------

class FlakyDependency:
    """Simulates a downstream service. `fail_plan` is an explicit list of
    booleans consumed one per call (True = this call fails) so tests are exactly
    reproducible — no randomness, no real I/O."""

    def __init__(self, fail_plan: list[bool]):
        self._plan = list(fail_plan)
        self._i = 0
        self.calls = 0

    def call(self) -> str:
        self.calls += 1
        fail = self._plan[self._i] if self._i < len(self._plan) else False
        self._i += 1
        if fail:
            raise ConnectionError("dependency failed")
        return "ok"


# --- Backoff with optional full jitter --------------------------------------

def backoff_delay(attempt: int, base: float, cap: float,
                  jitter: bool, rng: random.Random) -> float:
    """Exponential backoff for a retry `attempt` (0-indexed), capped.

    jitter=False -> deterministic base*2**attempt (capped): SYNCHRONIZED.
    jitter=True  -> uniform(0, capped_backoff): 'full jitter', spreads clients.
    """
    raw = min(cap, base * (2 ** attempt))
    if not jitter:
        return raw
    return rng.uniform(0, raw)


# --- Circuit breaker state machine ------------------------------------------

class CircuitOpenError(RuntimeError):
    """Raised by a breaker that is OPEN — the call fails fast, never reaching
    the dependency."""


@dataclass
class CircuitBreaker:
    """Closed/Open/Half-open breaker over a callable.

    - CLOSED: pass calls through; count CONSECUTIVE failures. At `fail_threshold`
      consecutive failures -> trip OPEN.
    - OPEN: reject immediately (fail fast) until `cooldown` has elapsed on the
      injected clock, then -> HALF_OPEN.
    - HALF_OPEN: allow trial calls; `success_threshold` consecutive successes ->
      CLOSED; any failure -> OPEN again (reset the cooldown).
    """

    clock: FakeClock
    fail_threshold: int = 3
    cooldown: float = 30.0
    success_threshold: int = 2

    state: str = "CLOSED"
    _consecutive_failures: int = 0
    _consecutive_successes: int = 0
    _opened_at: float = 0.0
    trips: int = 0  # how many times we've tripped OPEN (observability)

    def _trip_open(self) -> None:
        self.state = "OPEN"
        self._opened_at = self.clock.now()
        self._consecutive_failures = 0
        self._consecutive_successes = 0
        self.trips += 1

    def call(self, fn: Callable[[], str]) -> str:
        """Run `fn` under the breaker. May raise CircuitOpenError (fast-fail) or
        propagate the dependency's own exception."""
        if self.state == "OPEN":
            if self.clock.now() - self._opened_at >= self.cooldown:
                self.state = "HALF_OPEN"          # cooldown elapsed: probe
                self._consecutive_successes = 0
            else:
                raise CircuitOpenError("circuit is OPEN — failing fast")

        try:
            result = fn()
        except Exception:
            # Any failure in CLOSED or HALF_OPEN counts against us.
            if self.state == "HALF_OPEN":
                self._trip_open()                 # probe failed: re-open
            else:
                self._consecutive_failures += 1
                if self._consecutive_failures >= self.fail_threshold:
                    self._trip_open()
            raise

        # Success path.
        if self.state == "HALF_OPEN":
            self._consecutive_successes += 1
            if self._consecutive_successes >= self.success_threshold:
                self.state = "CLOSED"             # recovered
                self._consecutive_failures = 0
        else:
            self._consecutive_failures = 0        # reset the streak
        return result


# --- Bulkhead: a per-dependency concurrency limit ----------------------------

@dataclass
class Bulkhead:
    """A simple concurrency permit pool. `acquire()` fails fast when the pool is
    exhausted so a hung dependency can consume only ITS quota of workers, not
    the whole service. (Single-threaded model: we track a counter.)"""

    limit: int
    in_use: int = 0

    def acquire(self) -> bool:
        if self.in_use >= self.limit:
            return False              # bulkhead full: shed this call
        self.in_use += 1
        return True

    def release(self) -> None:
        if self.in_use > 0:
            self.in_use -= 1


# --- Demos ------------------------------------------------------------------

def demo_jitter_spreads_the_herd() -> None:
    """1000 clients all fail at once and retry. Measure the SPREAD of their retry
    delays with and without jitter. No jitter -> all identical (a spike). Full
    jitter -> spread across the window (a trickle)."""
    rng = random.Random(42)
    base, cap = 1.0, 30.0
    attempt = 3                                   # backoff = min(30, 8) = 8s

    no_jitter = [backoff_delay(attempt, base, cap, jitter=False, rng=rng)
                 for _ in range(1000)]
    jittered = [backoff_delay(attempt, base, cap, jitter=True, rng=rng)
                for _ in range(1000)]

    # Without jitter every client lands on the exact same instant (thundering herd).
    assert len(set(no_jitter)) == 1
    assert no_jitter[0] == 8.0
    # With jitter they spread across (0, 8): many distinct times, low collision.
    assert len(set(jittered)) > 900
    assert min(jittered) >= 0.0 and max(jittered) <= 8.0
    spread = max(jittered) - min(jittered)
    assert spread > 6.0, f"jitter should spread retries widely, got {spread:.2f}"
    print(f"[ok] jitter: no-jitter spread=0.0 (all at t=8.0), "
          f"full-jitter spread={spread:.2f}s across the window")


def demo_circuit_breaker_lifecycle() -> None:
    """Drive the breaker CLOSED -> OPEN -> HALF_OPEN -> CLOSED with an injected
    fail plan and a fake clock."""
    clock = FakeClock()
    cb = CircuitBreaker(clock=clock, fail_threshold=3, cooldown=30.0,
                        success_threshold=2)

    # 3 consecutive failures trip the breaker OPEN.
    dep = FlakyDependency(fail_plan=[True, True, True])
    for _ in range(3):
        try:
            cb.call(dep.call)
        except ConnectionError:
            pass
    assert cb.state == "OPEN" and cb.trips == 1
    print("[ok] CLOSED -> OPEN after 3 consecutive failures")

    # While OPEN, calls FAIL FAST without touching the dependency.
    calls_before = dep.calls
    fast_failed = False
    try:
        cb.call(dep.call)
    except CircuitOpenError:
        fast_failed = True
    assert fast_failed and dep.calls == calls_before  # dependency NOT called
    print("[ok] OPEN: fails fast, does not call the dependency")

    # After cooldown elapses, the next call transitions to HALF_OPEN and probes.
    clock.advance(30.0)
    healthy = FlakyDependency(fail_plan=[False, False])  # dependency recovered
    assert cb.call(healthy.call) == "ok"
    assert cb.state == "HALF_OPEN"                 # first probe succeeded
    print("[ok] cooldown elapsed -> HALF_OPEN, first probe succeeds")

    # A second consecutive success closes the circuit (fully recovered).
    assert cb.call(healthy.call) == "ok"
    assert cb.state == "CLOSED"
    print("[ok] HALF_OPEN -> CLOSED after success_threshold probes")


def demo_half_open_failure_reopens() -> None:
    """A probe that FAILS in HALF_OPEN must slam the breaker back OPEN and reset
    the cooldown — you don't want to keep probing a still-broken dependency."""
    clock = FakeClock()
    cb = CircuitBreaker(clock=clock, fail_threshold=2, cooldown=10.0)
    dep = FlakyDependency(fail_plan=[True, True])
    for _ in range(2):
        try:
            cb.call(dep.call)
        except ConnectionError:
            pass
    assert cb.state == "OPEN"

    clock.advance(10.0)                            # cooldown up -> will probe
    still_broken = FlakyDependency(fail_plan=[True])
    try:
        cb.call(still_broken.call)                 # probe in HALF_OPEN, fails
    except ConnectionError:
        pass
    assert cb.state == "OPEN" and cb.trips == 2    # re-opened
    print("[ok] HALF_OPEN probe fails -> back to OPEN (cooldown reset)")


def demo_bulkhead_contains_a_hang() -> None:
    """A hung dependency exhausts only its OWN bulkhead; a second dependency's
    pool is untouched, so its calls still get permits (isolation)."""
    slow = Bulkhead(limit=2)   # dependency X
    other = Bulkhead(limit=2)  # dependency Y

    # X hangs: two calls grab both permits and never release (simulated hang).
    assert slow.acquire() and slow.acquire()
    assert not slow.acquire(), "X bulkhead should be full -> shed the 3rd call"

    # Y is completely unaffected — its compartment is watertight.
    assert other.acquire() and other.acquire()
    print("[ok] bulkhead: X exhausted, Y still has capacity (blast radius contained)")


def demo_graceful_degradation() -> None:
    """When the personalization service is down (breaker OPEN), serve a generic
    but useful response instead of erroring the whole page."""
    clock = FakeClock()
    cb = CircuitBreaker(clock=clock, fail_threshold=1, cooldown=60.0)
    dep = FlakyDependency(fail_plan=[True])
    try:
        cb.call(dep.call)                          # trips OPEN immediately
    except ConnectionError:
        pass

    def render_home() -> str:
        try:
            personalized = cb.call(dep.call)
            return f"home[{personalized}]"
        except (CircuitOpenError, ConnectionError):
            return "home[generic]"                 # degraded, still useful

    page = render_home()
    assert page == "home[generic]"                 # degraded, not a 500
    print("[ok] graceful degradation: breaker OPEN -> served generic home page")


def main() -> None:
    demo_jitter_spreads_the_herd()
    demo_circuit_breaker_lifecycle()
    demo_half_open_failure_reopens()
    demo_bulkhead_contains_a_hang()
    demo_graceful_degradation()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - The enemy is the CASCADE: a slow dependency exhausts the caller's workers and
#   takes it down too, and synchronized retries hammer the recovering dependency
#   (thundering herd). Each tool cuts one link.
# - Layer them, don't just "add retries": TIMEOUT (bound the wait) -> bounded
#   RETRIES with EXPONENTIAL BACKOFF + JITTER -> CIRCUIT BREAKER (fail fast when
#   it's hard-down) -> BULKHEAD (contain blast radius) -> graceful DEGRADATION.
# - Jitter is not optional: pure exponential backoff synchronizes clients so they
#   all retry at the same instant. Full jitter = uniform(0, backoff) spreads them
#   — main() shows spread 0.0 (all at t=8) vs ~8s with jitter.
# - Circuit breaker = 3 states: CLOSED (count consecutive failures) -> OPEN at
#   threshold (fail fast for a cooldown, don't even call) -> HALF_OPEN (probe) ->
#   CLOSED on success or OPEN again on a failed probe. Name every transition.
# - Bulkhead = per-dependency resource pools so one hung dependency can exhaust
#   only its own quota, not all the caller's threads (watertight compartments).
# - Graceful degradation: pre-decide the 'good enough' fallback per feature
#   (stale cache, generic module) so an outage downgrades the UX instead of 500ing.
# - Retries are only safe on IDEMPOTENT/retryable failures — never a 400/409.
#   That ties straight into Day 17's idempotency keys.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Marc Brooker, AWS Builders' Library — "Timeouts, retries and backoff
#   with jitter": deadlines, bounded retries, and why full jitter beats a
#   thundering herd —
#   https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/
# - Marc Brooker, AWS Architecture Blog — "Exponential Backoff And
#   Jitter": the measured spread of "full jitter" vs plain backoff —
#   https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/
# - Martin Fowler — "CircuitBreaker": the CLOSED/OPEN/HALF-OPEN state
#   machine and every transition —
#   https://martinfowler.com/bliki/CircuitBreaker.html
# =============================================================================
