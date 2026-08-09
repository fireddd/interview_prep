"""Extension 2 (Senior) — Priority lanes with ageing, so the bottom class cannot starve.

The README lists priorities as out of scope, "which turn the queue into a heap and introduce
starvation", and the *Concurrency and failure modes* section names the gap precisely: "there is no
fairness: `BoundedTaskQueue` is FIFO, so a burst of cheap tasks queued ahead of an urgent one
delays it, which is what a priority queue would fix at the cost of starvation." This extension
takes that trade and then pays off the debt it creates.

Two things make this a senior-tier exercise rather than a data-structure swap.

**There is no seam for the queue.** `ThreadPoolExecutor.__init__` builds `BoundedTaskQueue` inline
*and starts every worker in the same constructor*, so by the time you own the object its threads
are already reading `self.queue`. There is nowhere to inject a different one. `PriorityThreadPool`
therefore subclasses and turns `queue` into a property whose setter discards what the base
constructor assigns — the smallest honest interception, and the fact that it is needed is the
finding: `queue_factory` should have been a constructor argument. Wrapping cannot work here,
because a wrapper's queue is not the queue the already-running workers took.

**A strict priority queue is a starvation bug with good manners.** Under sustained high-priority
load the bottom lane is never served, and nothing in the pool notices — the tasks are not lost, not
failed, and not counted anywhere, so the symptom is a support ticket six weeks later. Ageing is the
fix, and it has to be applied at *selection* time: a heap keyed on a priority that changes with age
cannot reorder itself once an item is in it, which is why this is a small set of FIFO lanes with an
O(k) selection rule rather than a heap with a clever key.

Client contract delta:
  * New: `submit_at(priority, fn, *args, **kwargs)`. Plain `submit` still works and lands in the
    normal lane, so every existing caller is unaffected.
  * **Submission order no longer implies execution order.** FIFO is preserved *within* a lane only.
    `map` still submits in order and, as before, returns futures rather than results.
  * New promise, replacing the fairness gap: a task that has reached the head of its lane is
    dispatched no later than `max_wait_seconds` after doing so, whatever arrives above it. Note
    what this does *not* say — a task queued behind fifty siblings in its own lane still waits for
    them. Ageing bounds inter-class starvation, not intra-class queueing.
  * `DiscardOldestPolicy` changes meaning: "oldest" becomes "the head of the lowest-priority
    occupied lane". Shedding the cheapest work first is what the domain wants; evicting the
    stalest *urgent* task to make room for a bulk one would be the wrong reading.
  * Unchanged: capacity is still the total across lanes, so the memory bound is the same;
    `shutdown_now` still drains and cancels every queued task; futures settle exactly once.

    python3 problems/thread-pool/extension_2_priority_lanes.py
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from typing import Any, Callable

from solution import (
    BoundedTaskQueue,
    Future,
    RejectionPolicy,
    Task,
    ThreadPoolExecutor,
    until,
    wait_all,
)

URGENT, NORMAL, BULK = 0, 5, 9


class FakeClock:
    """Time as an argument. The ageing bound is asserted exactly rather than slept for."""

    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class _Prioritised:
    """Carries a lane on the callable, so `submit`'s signature — and the contract — do not move."""

    __slots__ = ("fn", "priority")

    def __init__(self, fn: Callable[..., Any], priority: int) -> None:
        self.fn = fn
        self.priority = priority

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        return self.fn(*args, **kwargs)


def priority_of(task: Task) -> int:
    return getattr(task.fn, "priority", NORMAL)


class AgeingPriorityQueue(BoundedTaskQueue):
    """One FIFO lane per priority, with a selection rule that promotes a starved head.

    Subclasses `BoundedTaskQueue` so the workers, the rejection policies and `shutdown_now` keep
    talking to the interface they already know; only the storage and the choice of which task to
    hand out change. The condition variable, the closed flag and `close()` are inherited unchanged,
    because the producer/consumer protocol was never the part that needed to differ.

    Selection is O(k) in the number of occupied lanes, which is a small constant — three here. That
    is the reason for lanes rather than a heap: an ageing priority is a function of *now*, and a
    heap cannot re-key items it is already holding.
    """

    def __init__(
        self,
        capacity: int,
        max_wait_seconds: float = 5.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__(capacity)
        if max_wait_seconds < 0:
            raise ValueError("max_wait_seconds must not be negative")
        self._max_wait = max_wait_seconds
        self._clock = clock
        self._lanes: dict[int, deque[tuple[float, Task]]] = defaultdict(deque)
        self.promotions = 0          # observability: how often ageing overrode priority

    # -- storage ------------------------------------------------------------
    def _total(self) -> int:
        return sum(len(lane) for lane in self._lanes.values())

    def __len__(self) -> int:
        with self._cond:
            return self._total()

    def offer(self, task: Task, timeout: float = 0.0) -> bool:
        with self._cond:
            if self._closed:
                return False
            if not self._cond.wait_for(
                lambda: self._total() < self.capacity or self._closed, timeout=timeout
            ):
                return False
            if self._closed:
                return False
            self._lanes[priority_of(task)].append((self._clock(), task))
            self._cond.notify()
            return True

    def take(self, timeout: float) -> Task | None:
        with self._cond:
            if not self._cond.wait_for(lambda: self._total() > 0 or self._closed, timeout=timeout):
                return None
            if self._total() == 0:
                return None
            _queued_at, task = self._lanes[self._select_lane()].popleft()
            self._cond.notify()
            return task

    def _select_lane(self) -> int:
        """Best priority, unless a lower lane's head has waited out its patience.

        Called with `_cond` held. Among starved heads the one that has waited longest wins, and an
        exact tie is broken towards the *lower*-priority lane. That second rule is the one that
        actually delivers the bound: a starved URGENT head will be picked by the ordinary priority
        rule on the very next `take` anyway, whereas the BULK head only ever gets served when
        ageing hands it the slot. Breaking the tie the other way — best priority first — is the
        bug this had, and it lets a lane that is refilled faster than it drains hold the slot for
        ever while both heads sit "equally starved".
        """
        occupied = sorted(p for p, lane in self._lanes.items() if lane)
        best = occupied[0]
        now = self._clock()
        starved = [p for p in occupied if now - self._lanes[p][0][0] >= self._max_wait]
        if not starved:
            return best
        oldest = min(starved, key=lambda p: (self._lanes[p][0][0], -p))
        if oldest != best:
            self.promotions += 1
        return oldest

    def discard_oldest(self) -> Task | None:
        """Shed the cheapest work first: the head of the *lowest*-priority occupied lane."""
        with self._cond:
            occupied = sorted((p for p, lane in self._lanes.items() if lane), reverse=True)
            if not occupied:
                return None
            _queued_at, task = self._lanes[occupied[0]].popleft()
            self._cond.notify()
            return task

    def drain(self) -> list[Task]:
        with self._cond:
            dropped = [task for p in sorted(self._lanes) for _at, task in self._lanes[p]]
            self._lanes.clear()
            self._cond.notify_all()
            return dropped

    def head_wait_times(self) -> dict[int, float]:
        """Snapshot for the operator: how long each lane's head has been waiting."""
        with self._cond:
            now = self._clock()
            return {p: now - lane[0][0] for p, lane in sorted(self._lanes.items()) if lane}


class PriorityThreadPool(ThreadPoolExecutor):
    """`ThreadPoolExecutor` over lanes. Subclassed because the base builds its queue inline.

    The property below is load-bearing: `ThreadPoolExecutor.__init__` executes
    `self.queue = BoundedTaskQueue(capacity)` and then starts the workers, so the swap has to
    happen *during* the base constructor, not after it. Assigning in a subclass `__init__` after
    `super().__init__()` returns would race every worker that has already read `self.queue`.
    """

    def __init__(
        self,
        pool_size: int = 4,
        queue_capacity: int = 16,
        rejection_policy: RejectionPolicy | None = None,
        max_wait_seconds: float = 5.0,
        clock: Callable[[], float] = time.monotonic,
        **kwargs: Any,
    ) -> None:
        self._lanes_queue = AgeingPriorityQueue(queue_capacity, max_wait_seconds, clock)
        super().__init__(pool_size, queue_capacity, rejection_policy, **kwargs)

    @property
    def queue(self) -> AgeingPriorityQueue:
        return self._lanes_queue

    @queue.setter
    def queue(self, _value: BoundedTaskQueue) -> None:
        """Swallow the FIFO the base constructor builds. See the class docstring."""

    def submit_at(self, priority: int, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Future[Any]:
        """Submit into a specific lane. `submit` itself is untouched and lands in NORMAL."""
        return self.submit(_Prioritised(fn, priority), *args, **kwargs)


def _task(name: str, priority: int) -> Task:
    """A bare `Task` for the queue-level assertions — no pool, no threads, no timing."""
    fn = _Prioritised(lambda: name, priority)
    return Task(name, fn, (), {}, Future(name), 0.0)


def main() -> None:
    # --- 1. the ageing bound, asserted exactly on a fake clock --------------
    clock = FakeClock()
    q = AgeingPriorityQueue(capacity=16, max_wait_seconds=5.0, clock=clock)
    bulk = _task("bulk-1", BULK)
    q.offer(bulk)
    for n in range(1, 4):
        q.offer(_task(f"urgent-{n}", URGENT))

    assert q.take(0.0).task_id == "urgent-1", "priority must win before the bound expires"
    clock.advance(4.999)
    assert q.take(0.0).task_id == "urgent-2", "4.999s of waiting is not yet starvation"
    assert q.promotions == 0
    clock.advance(0.001)                       # bulk-1 has now waited exactly max_wait
    assert q.take(0.0) is bulk, "the starved head must be promoted over a higher lane"
    assert q.promotions == 1
    assert q.take(0.0).task_id == "urgent-3"
    assert len(q) == 0
    print(f"  queue-level: BULK head waited exactly 5.0s and jumped 1 URGENT task "
          f"(promotions={q.promotions})")

    # --- 2. strict priority, end to end -------------------------------------
    order: list[str] = []
    order_lock = threading.Lock()

    def record(name: str) -> str:
        with order_lock:
            order.append(name)
        return name

    gate = threading.Event()
    strict = PriorityThreadPool(pool_size=1, queue_capacity=16, max_wait_seconds=3600.0,
                                name="strict")
    strict.submit(gate.wait, 2.0)                       # pins the only worker
    assert until(lambda: strict.queue_size == 0), "the worker should have claimed the blocker"
    low = strict.submit_at(BULK, record, "bulk")
    highs = [strict.submit_at(URGENT, record, f"urgent-{n}") for n in range(1, 4)]
    assert strict.queue_size == 4
    gate.set()
    wait_all([low, *highs], timeout=3.0)
    assert order == ["urgent-1", "urgent-2", "urgent-3", "bulk"], order
    assert strict.queue.promotions == 0
    strict.shutdown(wait=True, timeout=2.0)
    print(f"  pool-level, ageing off: {order}")

    # --- 3. the same submission, with ageing on ----------------------------
    order.clear()
    gate2 = threading.Event()
    fair = PriorityThreadPool(pool_size=1, queue_capacity=16, max_wait_seconds=0.0, name="fair")
    fair.submit(gate2.wait, 2.0)
    assert until(lambda: fair.queue_size == 0)
    low2 = fair.submit_at(BULK, record, "bulk")
    highs2 = [fair.submit_at(URGENT, record, f"urgent-{n}") for n in range(1, 4)]
    gate2.set()
    wait_all([low2, *highs2], timeout=3.0)
    # Every head is past its patience, so the globally oldest wins: the bulk task submitted first.
    assert order == ["bulk", "urgent-1", "urgent-2", "urgent-3"], order
    assert fair.queue.promotions == 1, fair.queue.promotions
    assert low2.result(timeout=1.0) == "bulk"
    print(f"  pool-level, ageing on:  {order} (promotions={fair.queue.promotions})")

    # --- 4. sustained urgent load does not starve the bottom lane -----------
    order.clear()
    gate3 = threading.Event()
    loaded = PriorityThreadPool(pool_size=1, queue_capacity=64, max_wait_seconds=0.0, name="loaded")
    loaded.submit(gate3.wait, 2.0)
    assert until(lambda: loaded.queue_size == 0)
    starving = loaded.submit_at(BULK, record, "bulk-victim")
    flood = [loaded.submit_at(URGENT, record, f"u{n}") for n in range(30)]
    gate3.set()
    wait_all([starving, *flood], timeout=5.0)
    assert starving.result(timeout=1.0) == "bulk-victim"
    # The bound in action: it ran first, not thirty-first.
    assert order.index("bulk-victim") == 0, order[:3]
    loaded.shutdown(wait=True, timeout=2.0)
    assert loaded.stats.completed == 32, loaded.stats
    print(f"  30 URGENT tasks queued behind 1 BULK task: BULK ran at position "
          f"{order.index('bulk-victim')}, not 30")

    # --- 5. discard-oldest sheds the cheapest work, not the stalest urgent ---
    shed = AgeingPriorityQueue(capacity=8, max_wait_seconds=5.0, clock=FakeClock())
    urgent_head = _task("urgent-head", URGENT)
    shed.offer(urgent_head)
    shed.offer(_task("bulk-head", BULK))
    victim = shed.discard_oldest()
    assert victim is not None and victim.task_id == "bulk-head", victim
    assert shed.take(0.0) is urgent_head
    print("  discard-oldest evicted the BULK head and left the URGENT one queued")

    fair.shutdown(wait=True, timeout=2.0)
    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
