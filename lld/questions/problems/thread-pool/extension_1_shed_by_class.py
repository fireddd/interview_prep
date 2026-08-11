"""Extension 1 (SDE-1) — Per-class load shedding.

One pool serves card charges, user-facing lookups, bulk re-indexing and telemetry. Today the pool
has exactly one answer for overload, and that is wrong for at least three of those four: dropping a
payment is unacceptable, blocking the caller on a telemetry ping is absurd, and a stale metric is
worth less than a fresh one.

`RejectionPolicy` is already the seam, and the four policies that ship with the pool already cover
every sensible behaviour — so the extension is a *composite* policy that routes to them, not a
fifth behaviour. Nothing in `ThreadPoolExecutor`, `submit`, `BoundedTaskQueue` or `Worker` changes.
The one thing that makes it possible is that `Task` is a first-class Command object rather than a
tuple, so the policy can look at the callable it was asked to shed.

Client contract delta: none. `submit` still returns a `Future`; overflow still resolves through
`RejectionPolicy`; every counter still moves the way its own policy moves it — `AbortPolicy` still
raises out of `submit` and increments `rejected`, `CallerRunsPolicy` still runs inline on the
calling thread and increments `caller_ran`. The caller sees a *different* behaviour per task class,
which is the point, and no new promise.

    python3 problems/thread-pool/extension_1_shed_by_class.py
"""
from __future__ import annotations

import threading
from typing import Any, Callable

from solution import (
    AbortPolicy,
    CallerRunsPolicy,
    DiscardOldestPolicy,
    DiscardPolicy,
    RejectedExecutionError,
    RejectionPolicy,
    Task,
    ThreadPoolExecutor,
    until,
)

DEFAULT_CLASS = "best_effort"


def shed_class(name: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Tag a callable with the overload behaviour its work deserves.

    An attribute on the function rather than a parameter on `submit`, precisely so that `submit`'s
    signature — and therefore the client contract — does not move.
    """

    def decorate(fn: Callable[..., Any]) -> Callable[..., Any]:
        fn.shed_class = name  # type: ignore[attr-defined]
        return fn

    return decorate


class ShedByClassPolicy(RejectionPolicy):
    """Composite: route an overflowing task to the policy its class deserves.

    Deliberately owns no shedding behaviour of its own. Every outcome — raise, run inline, evict
    the head, drop — comes from one of the existing four, so the counters, the future states and
    the exception types stay exactly as documented.
    """

    def __init__(
        self,
        policies: dict[str, RejectionPolicy],
        default: RejectionPolicy,
        classifier: Callable[[Task], str] | None = None,
    ) -> None:
        if not policies:
            raise ValueError("at least one class must be routed")
        self._policies = dict(policies)
        self._default = default
        self._classify = classifier or (lambda t: getattr(t.fn, "shed_class", DEFAULT_CLASS))
        self.shed_by_class: dict[str, int] = {}

    def reject(self, task: Task, executor: ThreadPoolExecutor) -> None:
        name = self._classify(task)
        self.shed_by_class[name] = self.shed_by_class.get(name, 0) + 1
        # No try/except: `AbortPolicy` raising through here is the documented behaviour, and
        # swallowing it would be the bug. The count above is recorded before the hand-off so an
        # aborted class is still counted.
        self._policies.get(name, self._default).reject(task, executor)

    @property
    def name(self) -> str:
        routes = ", ".join(f"{k}->{v.name}" for k, v in sorted(self._policies.items()))
        return f"ShedByClass({routes}, default={self._default.name})"


def main() -> None:
    ran_in: list[str] = []

    @shed_class("critical")
    def charge_card(amount: int) -> str:
        ran_in.append(threading.current_thread().name)
        return f"charged {amount}"

    @shed_class("interactive")
    def search(term: str) -> str:
        return f"results for {term}"

    @shed_class("telemetry")
    def report_gauge(value: int) -> int:
        return value

    def housekeeping() -> str:          # untagged: falls to the default class
        return "swept"

    policy = ShedByClassPolicy(
        policies={
            "critical": CallerRunsPolicy(),      # never lost; the submitter pays for it
            "interactive": AbortPolicy(),        # a fast 503 beats a slow page
            "telemetry": DiscardOldestPolicy(),  # the newest sample supersedes the old
        },
        default=DiscardPolicy(),                 # best-effort work is droppable by definition
    )
    print(f"== policy: {policy.name} ==")

    hold = threading.Event()
    pool = ThreadPoolExecutor(pool_size=1, queue_capacity=2, rejection_policy=policy, name="shed")
    pool.submit(hold.wait, 1.0)                              # occupies the only worker
    assert until(lambda: pool.queue_size == 0), "the worker should have claimed the blocker"
    filler = [pool.submit(housekeeping) for _ in range(2)]   # queue is now full
    assert pool.queue_size == 2, pool.queue_size

    # --- best-effort work is dropped, silently and cheaply ------------------
    dropped = pool.submit(housekeeping)
    assert dropped.cancelled(), dropped.state
    assert pool.stats.discarded == 1, pool.stats
    print(f"  best_effort overflow -> dropped ({dropped.state.value}), queue still "
          f"{pool.queue_size}/{pool.queue_capacity}")

    # --- a payment is never dropped: the submitter runs it -------------------
    paid = pool.submit(charge_card, 4500)
    assert paid.done(), paid.state
    assert paid.result(timeout=0.1) == "charged 4500"
    assert ran_in == ["MainThread"], ran_in
    assert pool.stats.caller_ran == 1
    print(f"  critical overflow -> ran inline on {ran_in[0]}: {paid.result(timeout=0.1)!r}")

    # --- an interactive request fails fast, loudly ---------------------------
    try:
        pool.submit(search, "sofa")
        raise AssertionError("the interactive class must abort, not queue")
    except RejectedExecutionError as exc:
        print(f"  interactive overflow -> RejectedExecutionError: {exc}")
    assert pool.stats.rejected == 1, pool.stats

    # --- telemetry evicts the stalest sample and takes its place -------------
    gauge = pool.submit(report_gauge, 99)
    assert filler[0].cancelled(), "discard-oldest should have evicted the head"
    assert not gauge.cancelled()
    assert pool.stats.discarded == 2, pool.stats
    print(f"  telemetry overflow -> evicted {filler[0].task_id}, queued {gauge.task_id}")

    # --- every class was routed, and only through the existing four ---------
    assert policy.shed_by_class == {
        "best_effort": 1, "critical": 1, "interactive": 1, "telemetry": 1
    }, policy.shed_by_class
    print(f"  shed counts by class: {policy.shed_by_class}")

    hold.set()
    pool.shutdown(wait=True, timeout=2.0)
    assert gauge.result(timeout=1.0) == 99
    assert filler[1].result(timeout=1.0) == "swept"
    assert pool.stats.submitted == 7, pool.stats
    print(f"  drained: submitted={pool.stats.submitted} completed={pool.stats.completed} "
          f"rejected={pool.stats.rejected} discarded={pool.stats.discarded} "
          f"caller_ran={pool.stats.caller_ran}")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
