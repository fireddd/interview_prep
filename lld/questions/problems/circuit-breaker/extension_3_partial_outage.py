"""Extension 3 (Staff) — Partial outages: when the health signal itself is a lie.

The base design states a contract in plain words: **one breaker per dependency**, and sharing one
across dependencies is a bug, because a failing service must not open the circuit for a healthy
one. That rule assumes a dependency is a single thing that is either up or down.

Real dependencies are not. A datastore whose primary is gone serves reads perfectly and fails
every write. A search cluster degrades on one index. Under one breaker per dependency, the write
failures trip the circuit and the reads — which were *working* — are rejected for a full
cool-down. The breaker was not wrong about the dependency; the question it was asked was wrong.
And a breaker that rejects healthy traffic is worse than no breaker at all: no breaker costs you
the failing calls, a wrong breaker costs you the succeeding ones too.

So we partition: one breaker per (dependency, operation class). That is the easy half. It also
breaks two things, and deciding what to promise instead is the actual work.

**Tension 1 — "one breaker per dependency" is now false, and `state` has no single answer.**
Renegotiated: a partition is the unit of *admission*; the dependency is the unit of *reporting*.
`states()` returns the per-class truth and is what a dashboard should show. The aggregate `state`
is defined as worst-of, purely so an existing alert keeps working, and it deliberately does not
match what `call` will do — a `PartitionedBreaker` can report OPEN and serve your read in the same
millisecond. The base contract already forbids branching on `state` and then calling; here that
stops being advice and becomes load-bearing.

**Tension 2 — partitioning multiplies the cost of a *total* outage.** Three partitions at a
threshold of three failures means nine failed calls before the dependency is fully fenced off,
instead of three. Isolation bought for the partial case is paid for in the case that matters most.

Resolution: **quorum escalation.** When a quorum of classes is open *at the same time*, the shared
substrate is presumed dead and every remaining class is force-opened — including classes that have
not failed once. The promise being made is explicit, and it is a probabilistic one:

    when 2 of 3 operation classes against one dependency are simultaneously open, we assume the
    third is about to fail and we stop calling it. We may be wrong.

What makes that defensible is that being wrong is *bounded*: an escalated partition opens for
exactly one cool-down and then probes like any other, and evidence beats presumption — a partition
that closes on its own successful probes is never re-escalated until the quorum has been broken
and re-formed. Escalation is a guess with an expiry, never a latch.

Two implementation notes that are part of the design, not incidental:
  * Escalation is evaluated **lazily at admission**, matching how the base design handles the
    cool-down — no timer thread, and a breaker nobody calls costs nothing.
  * It is deliberately **not** done from a `StateListener`, even though a transition is exactly
    when you would want to react. Listeners run synchronously inside the transitioning breaker's
    lock; force-opening a sibling from there takes a second breaker's lock while holding the
    first, and two partitions tripping concurrently invert the order and deadlock. The whole
    component exists to survive failure, so it may not contain one.
  * The quorum counts OPEN only, never HALF_OPEN. A partition under trial has no verdict yet, so
    stale evidence ages out of the quorum by itself as cool-downs elapse.

Client contract delta:
  * `call(op_class, fn)` — every call now names its operation class; an unknown class is a config
    error, not a silent new partition.
  * `state` becomes an aggregate (worst-of) and is **reporting only**. `states()` is the real view.
  * **New:** a call may be rejected with `CircuitOpenError` for a class that has never failed,
    because a quorum of its siblings is open. `retry_after` is that partition's own full
    cool-down, measured from the escalation.
  * Unchanged: an open partition still never touches the dependency, no lock is held across `fn`,
    and per-partition probe budgets are enforced at admission exactly as before.

    python3 problems/circuit-breaker/extension_3_partial_outage.py
"""
from __future__ import annotations

import threading
from collections import Counter
from typing import Callable, Iterable, TypeVar

from solution import (
    BreakerConfig,
    BreakerRegistry,
    BreakerState,
    CircuitBreaker,
    CircuitOpenError,
    ConsecutiveFailurePolicy,
    FakeClock,
    InvalidConfigError,
    StateListener,
    Transition,
    UpstreamDown,
)

T = TypeVar("T")

# Worst-of ordering for the aggregate view.
_SEVERITY = {BreakerState.CLOSED: 0, BreakerState.HALF_OPEN: 1, BreakerState.OPEN: 2}


class NamedLog(StateListener):
    """The base TransitionLog drops the breaker name; with partitions the name is the point."""

    def __init__(self) -> None:
        self.entries: list[tuple[str, Transition]] = []

    def on_transition(self, name: str, transition: Transition) -> None:
        self.entries.append((name, transition))

    def render(self) -> list[str]:
        return [f"{name:<18} {t.render()}" for name, t in self.entries]


class PartitionedBreaker:
    """One breaker per (dependency, operation class), with quorum escalation across them."""

    def __init__(
        self,
        name: str,
        classes: Iterable[str],
        factory: Callable[[str], CircuitBreaker],
        quorum: int | None = None,
    ) -> None:
        self.name = name
        self._classes = tuple(classes)
        if len(self._classes) < 2:
            raise InvalidConfigError("partitioning needs at least two operation classes")
        # Reuse the registry: it already guarantees one breaker per name, created once.
        self._registry = BreakerRegistry(factory)
        for cls in self._classes:
            self._registry.get(self._key(cls))  # eager, so states() is complete before any call
        self._quorum = quorum if quorum is not None else len(self._classes) // 2 + 1
        if not 2 <= self._quorum <= len(self._classes):
            # A quorum of 1 means "any class down fences the whole dependency", which is exactly
            # the unpartitioned behaviour we are here to avoid.
            raise InvalidConfigError("quorum must be between 2 and the number of classes")
        self._lock = threading.Lock()
        self._escalated = False
        self.escalations = 0

    def _key(self, cls: str) -> str:
        return f"{self.name}.{cls}"

    def _partition(self, cls: str) -> CircuitBreaker:
        if cls not in self._classes:
            raise InvalidConfigError(f"unknown operation class {cls!r}; declared: {self._classes}")
        return self._registry.get(self._key(cls))

    # -- escalation --------------------------------------------------------
    def _evaluate(self) -> None:
        """Lazily, at admission. Never from a listener — see the module docstring."""
        with self._lock:
            # Reading .state applies each partition's cool-down, so the quorum is computed from
            # currently-open partitions, not from partitions that were open some time ago.
            states = {cls: self._partition(cls).state for cls in self._classes}
            open_now = [cls for cls, state in states.items() if state is BreakerState.OPEN]
            if len(open_now) < self._quorum:
                self._escalated = False  # quorum broken: re-arm for the next round of evidence
                return
            if self._escalated:
                return  # already presumed dead; a partition that recovered on probes stays closed
            self._escalated = True
            self.escalations += 1
            reason = f"escalated: {len(open_now)}/{len(self._classes)} classes open ({','.join(sorted(open_now))})"
            for cls, state in states.items():
                if state is not BreakerState.OPEN:
                    self._partition(cls).force_open(reason)

    # -- the public call path ---------------------------------------------
    def call(self, op_class: str, fn: Callable[[], T]) -> T:
        self._evaluate()
        return self._partition(op_class).call(fn)

    def guard(self, op_class: str, fn: Callable[..., T]) -> Callable[..., T]:
        def wrapper(*args: object, **kwargs: object) -> T:
            return self.call(op_class, lambda: fn(*args, **kwargs))

        return wrapper

    # -- read-only views ---------------------------------------------------
    def states(self) -> dict[str, BreakerState]:
        """The real view. This is what a dashboard shows."""
        return {cls: self._partition(cls).state for cls in self._classes}

    @property
    def state(self) -> BreakerState:
        """Aggregate, worst-of. Reporting only — it is NOT what `call` will decide."""
        return max(self.states().values(), key=lambda s: _SEVERITY[s])

    def status(self) -> str:
        rendered = ", ".join(f"{cls}={state.value}" for cls, state in self.states().items())
        return f"{self.name}[{self.state.value}] {{{rendered}}} escalations={self.escalations}"


class PartialOutage:
    """One dependency whose health differs per operation class — up for reads, down for writes."""

    def __init__(self) -> None:
        self.healthy: dict[str, bool] = {}
        self.attempts: Counter[str] = Counter()

    def op(self, op_class: str) -> Callable[[], str]:
        def run() -> str:
            self.attempts[op_class] += 1
            if not self.healthy.get(op_class, True):
                raise UpstreamDown(f"{op_class} is failing")
            return f"{op_class}-payload"

        return run


def _drive(pb: PartitionedBreaker, dep: PartialOutage, cls: str, times: int, clock: FakeClock) -> None:
    for _ in range(times):
        try:
            pb.call(cls, dep.op(cls))
        except (UpstreamDown, CircuitOpenError):
            pass
        clock.advance(1.0)


def main() -> None:
    clock, log = FakeClock(), NamedLog()

    def factory(name: str) -> CircuitBreaker:
        breaker = CircuitBreaker(
            name,
            policy=ConsecutiveFailurePolicy(threshold=3),
            config=BreakerConfig(cool_down_seconds=10.0, half_open_max_probes=2, half_open_successes_to_close=2),
            clock=clock,
        )
        breaker.subscribe(log)
        return breaker

    dep = PartialOutage()
    pb = PartitionedBreaker("orders-db", ["read", "write", "search"], factory, quorum=2)
    assert pb.states() == {c: BreakerState.CLOSED for c in ("read", "write", "search")}

    # --- the case one breaker per dependency gets wrong ------------------------------------
    dep.healthy["write"] = False
    _drive(pb, dep, "write", times=3, clock=clock)
    assert pb.states()["write"] is BreakerState.OPEN, pb.status()
    assert pb.states()["read"] is BreakerState.CLOSED, "writes must not fence off reads"

    assert pb.call("read", dep.op("read")) == "read-payload"
    assert dep.attempts["read"] == 1
    assert pb.escalations == 0
    print(f"primary gone: writes fenced, reads served — {pb.status()}")

    # The aggregate says OPEN while a read succeeds. That contradiction is the contract delta:
    # `state` is for alerting, `call` is for deciding. Branching on `state` was always wrong.
    assert pb.state is BreakerState.OPEN, pb.state
    print(f"  aggregate state={pb.state.value} yet the read above succeeded — reporting != admission")

    # --- quorum escalation: the total outage, caught without paying 3 failures per class ----
    dep.healthy["read"] = False
    _drive(pb, dep, "read", times=3, clock=clock)
    assert pb.states()["read"] is BreakerState.OPEN, pb.status()
    assert pb.states()["search"] is BreakerState.CLOSED, "not escalated until somebody calls"
    assert dep.attempts["search"] == 0, "search has never been exercised at all"

    try:
        pb.call("search", dep.op("search"))
        raise AssertionError("a quorum of open classes must fence off the remaining one")
    except CircuitOpenError as exc:
        assert exc.retry_after == 10.0, exc.retry_after  # a full cool-down, starting now
        print(f"quorum escalation: {exc}")

    assert pb.escalations == 1, pb.escalations
    assert pb.states()["search"] is BreakerState.OPEN, pb.status()
    assert dep.attempts["search"] == 0, "the escalated class was never called — that is the point"
    print(f"  search opened without a single failure of its own — {pb.status()}")

    # --- being wrong is bounded: one cool-down, then evidence beats presumption -------------
    dep.healthy["read"] = True
    dep.healthy["search"] = True  # the guess was wrong; search was fine all along
    clock.advance(10.0)
    assert pb.states()["search"] is BreakerState.HALF_OPEN, pb.status()

    assert pb.call("search", dep.op("search")) == "search-payload"
    assert pb.call("search", dep.op("search")) == "search-payload"
    assert pb.states()["search"] is BreakerState.CLOSED, pb.status()
    assert dep.attempts["search"] == 2
    print("escalation expired after one cool-down; search closed on its own probes")

    # Reads recover the same way. Writes are still broken and fail their probe immediately.
    assert pb.call("read", dep.op("read")) == "read-payload"
    assert pb.call("read", dep.op("read")) == "read-payload"
    assert pb.states()["read"] is BreakerState.CLOSED, pb.status()
    _drive(pb, dep, "write", times=1, clock=clock)
    assert pb.states()["write"] is BreakerState.OPEN, "one failed probe re-opens the partition"

    # Quorum is broken (1 of 3 open), so the recovered classes are NOT dragged down again.
    assert pb.escalations == 1, "a lone open class must never escalate"
    assert pb.call("search", dep.op("search")) == "search-payload"
    assert pb.call("read", dep.op("read")) == "read-payload"
    print(f"back to a partial outage: {pb.status()}")

    # --- and escalation re-arms once the quorum re-forms ------------------------------------
    dep.healthy["read"] = False
    _drive(pb, dep, "read", times=3, clock=clock)
    assert pb.states()["read"] is BreakerState.OPEN
    assert pb.states()["write"] is BreakerState.OPEN, "write's cool-down has not elapsed yet"
    before = dep.attempts["search"]
    try:
        pb.call("search", dep.op("search"))
        raise AssertionError("the re-formed quorum must escalate again")
    except CircuitOpenError:
        pass
    assert pb.escalations == 2, pb.escalations
    assert dep.attempts["search"] == before, "escalated again without touching the dependency"
    print(f"quorum re-formed -> escalation fired again ({pb.escalations} total)")

    # --- guard rails --------------------------------------------------------------------------
    try:
        pb.call("delete", dep.op("delete"))
        raise AssertionError("an undeclared operation class must not create a silent partition")
    except InvalidConfigError as exc:
        print(f"config validated: {exc}")
    try:
        PartitionedBreaker("x", ["read", "write"], factory, quorum=1)
        raise AssertionError("quorum 1 is just an unpartitioned breaker wearing a costume")
    except InvalidConfigError as exc:
        print(f"config validated: {exc}")

    print("transition log:")
    for line in log.render():
        print(f"  {line}")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
