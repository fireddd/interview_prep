"""
=============================================================================
PHASE 10 CAPSTONE: THREAD-SAFE CONCURRENT TICKET / SEAT BOOKING
=============================================================================
A self-contained concurrency machine-coding build. MANY threads try to book
seats at the same time, hammering the SAME hot seats, and the system must
guarantee the one invariant every HFT / infra interviewer probes here:

        NO SEAT IS EVER DOUBLE-BOOKED, under any interleaving.

The problem (as an interviewer would state it)
----------------------------------------------
  "Design a thread-safe seat-booking service. Requests arrive concurrently
   from many threads and contend on the same popular seats. A seat goes
   AVAILABLE -> HELD -> BOOKED. Guarantee no seat is ever sold twice, keep an
   accurate audit of outcomes, and shut everything down cleanly. I will pile
   on contention -- make the final state provably correct, not just usually
   correct."

WHAT THIS COMPOSES (every idea from D76-D81 in one system)
----------------------------------------------------------
  D76 Bounded blocking queue -> BoundedBlockingQueue feeds worker threads,
                                blocks producers when full (backpressure).
  D77 Striped locking        -> SeatMap shards its locks across N stripes so
                                two threads booking different seats rarely
                                block each other (vs one global lock).
  D78 Thread pool / executor -> ThreadPool of worker threads pulls booking
                                requests off the queue and processes them.
  D79 Bounded resource pool  -> the seat inventory itself is the bounded
                                resource; total booked can never exceed it.
  D80 Deadlock-free design   -> each booking touches exactly ONE seat lock
                                (single-lock discipline); no lock is ever
                                held while acquiring another -> no deadlock.
  D81 Hold-then-confirm       -> hold() reserves a seat with an EXPIRING hold;
                                confirm() finalizes it; expired holds are
                                reaped so an abandoned hold frees the seat.

THE SHARED-STATE / LOCK CONTRACT  (state -- invariant -- guarding lock)
----------------------------------------------------------------------
  SeatMap._states[seat] / _hold_expiry[seat] / _hold_owner[seat]
      Invariant: a seat is in exactly one of AVAILABLE / HELD / BOOKED; only
                 an AVAILABLE seat may be held; only the HELD owner may
                 confirm; BOOKED is terminal (never reverts).
      Guarded by: the seat's STRIPE lock (self._stripe_for(seat)). Every read
                 or write of that seat's triple happens under that one lock,
                 so the AVAILABLE->BOOKED transition is atomic (compare-and-set).

  BoundedBlockingQueue._q / _closed
      Invariant: never holds more than `capacity` items; once closed, drains
                 remaining items then reports CLOSED forever.
      Guarded by: self._lock (a Condition's underlying lock); producers wait
                 on _not_full, consumers on _not_empty.

  AuditLog._booked / _rejected / _outcomes
      Invariant: every processed request contributes EXACTLY ONE outcome;
                 _booked == count of "booked" outcomes == distinct BOOKED seats.
      Guarded by: self._lock.

WHY THE FINAL ASSERTIONS ARE DETERMINISTIC (not flaky)
------------------------------------------------------
  We never assert on timing, ordering, or "a race happened". We build a fixed
  request set where every seat is requested by many threads. Under correct
  compare-and-set locking, each seat is won by exactly ONE request and lost by
  all others -- so the FINAL counts are fixed no matter how threads interleave:
      booked   == number of DISTINCT seats requested
      rejected == total requests - booked
  These hold on every run; the file exits 0 reliably.

Usage:
    python3 capstone_concurrent_ticket_booking.py

Dependencies: Python stdlib only (threading). No input(). Single file.
=============================================================================
"""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass
from enum import Enum, auto


# ===========================================================================
# SEAT STATE
# ===========================================================================

class SeatState(Enum):
    AVAILABLE = auto()
    HELD = auto()
    BOOKED = auto()


# ===========================================================================
# D77 + D80 + D81 : STRIPED-LOCK SEAT MAP  (the double-booking guard)
# ===========================================================================

class SeatMap:
    """Thread-safe seat inventory.

    Locking model (striped, D77): seats are partitioned across `num_stripes`
    locks by hash(seat_id). Two threads booking seats on different stripes run
    fully in parallel; only threads hitting the SAME stripe serialize. This
    scales far better than one global lock while remaining trivially correct.

    Deadlock freedom (D80): a booking operation acquires exactly ONE stripe
    lock and never holds it while taking another lock -> no lock-ordering
    cycle is possible -> no deadlock, no need for a global ordering.

    Hold expiry (D81): `clock` is injectable so hold expiry can be tested
    deterministically with a fake clock. In the concurrent hot path we
    hold+confirm under a single lock acquisition (an atomic compare-and-set
    of AVAILABLE->BOOKED), so a hold never leaks there.
    """

    def __init__(self, seat_ids, hold_ttl_seconds: float = 30.0,
                 num_stripes: int = 16, clock=time.monotonic) -> None:
        self._num_stripes = num_stripes
        self._stripes = [threading.RLock() for _ in range(num_stripes)]
        self._hold_ttl = hold_ttl_seconds
        self._clock = clock
        self._states: dict[str, SeatState] = {}
        self._hold_expiry: dict[str, float] = {}
        self._hold_owner: dict[str, str | None] = {}
        for sid in seat_ids:
            self._states[sid] = SeatState.AVAILABLE
            self._hold_expiry[sid] = 0.0
            self._hold_owner[sid] = None

    @property
    def capacity(self) -> int:
        return len(self._states)

    def _stripe_for(self, seat_id: str) -> threading.RLock:
        return self._stripes[hash(seat_id) % self._num_stripes]

    def _reap_expired(self, seat_id: str) -> None:
        """Free a seat whose hold has expired. MUST be called while holding
        this seat's stripe lock. This is what makes the hold 'expiring'."""
        if (self._states[seat_id] is SeatState.HELD
                and self._clock() >= self._hold_expiry[seat_id]):
            self._states[seat_id] = SeatState.AVAILABLE
            self._hold_owner[seat_id] = None
            self._hold_expiry[seat_id] = 0.0

    def hold(self, seat_id: str, owner: str) -> bool:
        """AVAILABLE -> HELD (with expiry). Returns True iff this owner won
        the hold. Atomic under the seat's stripe lock."""
        if seat_id not in self._states:
            raise KeyError(f"unknown seat: {seat_id}")
        with self._stripe_for(seat_id):
            self._reap_expired(seat_id)
            if self._states[seat_id] is SeatState.AVAILABLE:
                self._states[seat_id] = SeatState.HELD
                self._hold_owner[seat_id] = owner
                self._hold_expiry[seat_id] = self._clock() + self._hold_ttl
                return True
            return False

    def confirm(self, seat_id: str, owner: str) -> bool:
        """HELD -> BOOKED, only by the hold's owner and only before expiry.
        Returns True iff the seat was finalized to this owner."""
        with self._stripe_for(seat_id):
            self._reap_expired(seat_id)
            if (self._states[seat_id] is SeatState.HELD
                    and self._hold_owner[seat_id] == owner):
                self._states[seat_id] = SeatState.BOOKED
                self._hold_expiry[seat_id] = 0.0
                return True
            return False

    def book_atomic(self, seat_id: str, owner: str) -> bool:
        """Hot-path hold-then-confirm as ONE atomic compare-and-set under a
        single stripe-lock acquisition: AVAILABLE -> HELD -> BOOKED. Exactly
        one concurrent caller for a seat returns True; all others get False.
        This is the operation that guarantees no double-booking."""
        if seat_id not in self._states:
            raise KeyError(f"unknown seat: {seat_id}")
        with self._stripe_for(seat_id):
            self._reap_expired(seat_id)
            if self._states[seat_id] is not SeatState.AVAILABLE:
                return False
            self._hold_owner[seat_id] = owner            # HELD (transient)
            self._states[seat_id] = SeatState.BOOKED      # confirmed
            self._hold_expiry[seat_id] = 0.0
            return True

    def state_of(self, seat_id: str) -> SeatState:
        with self._stripe_for(seat_id):
            return self._states[seat_id]

    def booked_seats(self) -> set[str]:
        """Snapshot of BOOKED seats. Called after all workers have joined, so
        no lock contention -- but we still take each stripe lock for a clean
        happens-before read."""
        result: set[str] = set()
        for sid in self._states:
            with self._stripe_for(sid):
                if self._states[sid] is SeatState.BOOKED:
                    result.add(sid)
        return result


# ===========================================================================
# D76 : BOUNDED BLOCKING QUEUE  (backpressure between producers and workers)
# ===========================================================================

_CLOSED = object()   # sentinel returned by get() when the queue is drained+closed


class BoundedBlockingQueue:
    """Classic bounded blocking queue built from a Condition. Producers block
    on put() when full; consumers block on get() when empty. close() lets
    consumers drain what's left and then unblocks them forever with _CLOSED.

    Invariant: 0 <= len(_q) <= capacity at all times. Guarded by self._lock."""

    def __init__(self, capacity: int) -> None:
        if capacity <= 0:
            raise ValueError("capacity must be positive")
        self._capacity = capacity
        self._q: deque = deque()
        self._lock = threading.Lock()
        self._not_full = threading.Condition(self._lock)
        self._not_empty = threading.Condition(self._lock)
        self._closed = False

    def put(self, item) -> None:
        with self._not_full:
            while len(self._q) >= self._capacity and not self._closed:
                self._not_full.wait()
            if self._closed:
                raise RuntimeError("put() on a closed queue")
            self._q.append(item)
            self._not_empty.notify()

    def get(self):
        with self._not_empty:
            while not self._q and not self._closed:
                self._not_empty.wait()
            if not self._q and self._closed:
                return _CLOSED            # drained and closed -> workers exit
            item = self._q.popleft()
            self._not_full.notify()
            return item

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._not_empty.notify_all()  # wake blocked consumers to see close
            self._not_full.notify_all()   # wake blocked producers to bail out


# ===========================================================================
# D78 : THREAD POOL / EXECUTOR
# ===========================================================================

class ThreadPool:
    """A fixed pool of worker threads that pull items off a blocking queue and
    run `handler(item)`. Graceful shutdown (D78/graceful-shutdown): close the
    queue, let workers drain remaining items, then each worker exits on the
    _CLOSED sentinel and we join them all -> no orphaned threads."""

    def __init__(self, num_workers: int, queue: BoundedBlockingQueue,
                 handler) -> None:
        self._queue = queue
        self._handler = handler
        self._workers = [
            threading.Thread(target=self._run, name=f"worker-{i}", daemon=False)
            for i in range(num_workers)
        ]

    def start(self) -> None:
        for w in self._workers:
            w.start()

    def _run(self) -> None:
        while True:
            item = self._queue.get()
            if item is _CLOSED:
                return
            self._handler(item)

    def shutdown_and_join(self) -> None:
        """Signal no more work, drain, and join every worker."""
        self._queue.close()
        for w in self._workers:
            w.join()

    def all_stopped(self) -> bool:
        return all(not w.is_alive() for w in self._workers)


# ===========================================================================
# AUDIT LOG  (lock-guarded outcome ledger -- exactly one outcome per request)
# ===========================================================================

@dataclass(frozen=True)
class BookingRequest:
    request_id: str
    seat_id: str
    user: str


class AuditLog:
    """Every processed request records EXACTLY ONE outcome here. All mutation
    is under self._lock so counts and the outcome map never tear."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._booked = 0
        self._rejected = 0
        self._outcomes: dict[str, str] = {}   # request_id -> "booked"|"rejected"

    def record_booked(self, request_id: str) -> None:
        with self._lock:
            self._booked += 1
            self._outcomes[request_id] = "booked"

    def record_rejected(self, request_id: str) -> None:
        with self._lock:
            self._rejected += 1
            self._outcomes[request_id] = "rejected"

    @property
    def booked(self) -> int:
        with self._lock:
            return self._booked

    @property
    def rejected(self) -> int:
        with self._lock:
            return self._rejected

    def outcomes(self) -> dict[str, str]:
        with self._lock:
            return dict(self._outcomes)


# ===========================================================================
# BOOKING SERVICE  (facade wiring seat map + queue + pool + audit together)
# ===========================================================================

class BookingService:
    def __init__(self, seat_map: SeatMap, audit: AuditLog,
                 num_workers: int, queue_capacity: int) -> None:
        self._seats = seat_map
        self._audit = audit
        self._queue = BoundedBlockingQueue(queue_capacity)
        self._pool = ThreadPool(num_workers, self._queue, self._handle)

    def _handle(self, req: BookingRequest) -> None:
        # The single source of truth: an atomic compare-and-set on the seat.
        # Whether True or False, the request gets exactly one recorded outcome.
        if self._seats.book_atomic(req.seat_id, req.user):
            self._audit.record_booked(req.request_id)
        else:
            self._audit.record_rejected(req.request_id)

    def start(self) -> None:
        self._pool.start()

    def submit(self, req: BookingRequest) -> None:
        self._queue.put(req)

    def drain_and_stop(self) -> None:
        self._pool.shutdown_and_join()

    def workers_stopped(self) -> bool:
        return self._pool.all_stopped()


# ===========================================================================
# DETERMINISTIC EXPIRY DEMO  (single-threaded, fake clock -- no flakiness)
# ===========================================================================

class FakeClock:
    """A hand-cranked clock so hold-expiry can be tested with zero timing
    dependence. Not thread-shared in the demo below."""

    def __init__(self) -> None:
        self._now = 1000.0

    def __call__(self) -> float:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += seconds


def _run_expiry_demo() -> None:
    print("\n[PART A] Hold-then-confirm with an EXPIRING hold (deterministic)")
    print("-" * 70)
    clock = FakeClock()
    seats = SeatMap(["X1"], hold_ttl_seconds=10.0, num_stripes=4, clock=clock)

    # Alice holds X1.
    assert seats.hold("X1", "alice") is True
    assert seats.state_of("X1") is SeatState.HELD
    print("  alice holds X1                 -> HELD")

    # Bob cannot hold a held seat.
    assert seats.hold("X1", "bob") is False
    print("  bob tries to hold X1           -> rejected (still alice's hold)")

    # Time passes beyond the TTL; the hold expires and the seat frees on next
    # touch. Bob now wins the hold and confirms it.
    clock.advance(11.0)
    assert seats.hold("X1", "bob") is True
    print("  +11s (past 10s TTL): bob holds -> HELD (alice's hold expired)")
    assert seats.confirm("X1", "bob") is True
    assert seats.state_of("X1") is SeatState.BOOKED
    print("  bob confirms X1                -> BOOKED (terminal)")

    # A stale owner can no longer confirm; BOOKED never reverts.
    assert seats.confirm("X1", "alice") is False
    assert seats.book_atomic("X1", "carol") is False
    print("  alice/carol touch X1           -> rejected (BOOKED is terminal)")


# ===========================================================================
# CONCURRENT STRESS + INVARIANT CHECK
# ===========================================================================

NUM_SEATS = 10
NUM_WORKERS = 8
NUM_PRODUCERS = 5
REQUESTS_PER_SEAT = 12          # heavy contention: 12 threads fight per seat
QUEUE_CAPACITY = 16             # small -> exercises producer backpressure


def _build_requests() -> list[BookingRequest]:
    """A fixed, fully-specified request set. Every seat is requested exactly
    REQUESTS_PER_SEAT times, so under correct locking exactly NUM_SEATS
    bookings succeed on EVERY run -- the outcome counts are deterministic."""
    seat_ids = [f"S{i}" for i in range(NUM_SEATS)]
    requests: list[BookingRequest] = []
    n = 0
    for seat in seat_ids:                      # hot seats: many bidders each
        for k in range(REQUESTS_PER_SEAT):
            n += 1
            requests.append(
                BookingRequest(request_id=f"REQ-{n:04d}",
                               seat_id=seat, user=f"user-{seat}-{k}")
            )
    return requests


def _run_concurrent_test() -> None:
    print("\n[PART B] Concurrent booking storm (contention on every hot seat)")
    print("-" * 70)

    seat_ids = [f"S{i}" for i in range(NUM_SEATS)]
    seats = SeatMap(seat_ids, hold_ttl_seconds=30.0, num_stripes=8)
    audit = AuditLog()
    service = BookingService(seats, audit, NUM_WORKERS, QUEUE_CAPACITY)

    requests = _build_requests()
    total_requests = len(requests)
    distinct_seats = len({r.seat_id for r in requests})

    print(f"  seats={NUM_SEATS}  workers={NUM_WORKERS}  producers={NUM_PRODUCERS}"
          f"  requests={total_requests}  (per seat={REQUESTS_PER_SEAT})")

    service.start()

    # Many PRODUCER threads submit concurrently through the bounded queue,
    # interleaving with the worker pool -> maximal contention on hot seats.
    def produce(chunk: list[BookingRequest]) -> None:
        for req in chunk:
            service.submit(req)

    chunks: list[list[BookingRequest]] = [[] for _ in range(NUM_PRODUCERS)]
    for i, req in enumerate(requests):
        chunks[i % NUM_PRODUCERS].append(req)

    producers = [
        threading.Thread(target=produce, args=(chunk,), name=f"producer-{i}")
        for i, chunk in enumerate(chunks)
    ]
    for p in producers:
        p.start()
    for p in producers:
        p.join()

    # All work submitted; drain the queue and join every worker.
    service.drain_and_stop()

    # -----------------------------------------------------------------------
    # FINAL-STATE INVARIANTS  (deterministic -- no timing, no "a race happened")
    # -----------------------------------------------------------------------
    booked_seats = seats.booked_seats()
    outcomes = audit.outcomes()

    # (a) successful bookings == distinct seats actually BOOKED == no double-book.
    #     Every seat was requested, so exactly NUM_SEATS get booked, once each.
    assert audit.booked == NUM_SEATS, audit.booked
    assert len(booked_seats) == NUM_SEATS, booked_seats
    assert audit.booked == len(booked_seats)          # count == distinct seats
    assert booked_seats == set(seat_ids)              # every seat won once

    # (b) total booked can never exceed capacity (bounded resource, D79).
    assert audit.booked <= seats.capacity

    # (c) EVERY request produced exactly one outcome, and it's a valid one.
    assert len(outcomes) == total_requests
    assert set(outcomes) == {r.request_id for r in requests}   # no dup / miss
    assert set(outcomes.values()) <= {"booked", "rejected"}
    booked_outcomes = sum(1 for v in outcomes.values() if v == "booked")
    assert booked_outcomes == audit.booked            # ledger agrees with map
    assert audit.booked + audit.rejected == total_requests
    assert audit.rejected == total_requests - distinct_seats

    # (d) all worker threads shut down cleanly (no orphans).
    assert service.workers_stopped()

    print(f"  booked   : {audit.booked}  seats -> {sorted(booked_seats)}")
    print(f"  rejected : {audit.rejected}  (losers of the compare-and-set)")
    print(f"  outcomes : {len(outcomes)} == {total_requests} requests, one each")
    print("  workers  : all joined, none alive")
    print("  INVARIANT HELD: no seat double-booked; counts are exact.")


# ===========================================================================
# DRIVER
# ===========================================================================

def main() -> None:
    print("=" * 70)
    print("  PHASE 10 CAPSTONE: THREAD-SAFE CONCURRENT TICKET BOOKING")
    print("=" * 70)

    _run_expiry_demo()
    _run_concurrent_test()

    print("\n" + "=" * 70)
    print("  All capstone checks passed. Composed: bounded blocking queue")
    print("  (D76) + striped locking (D77) + thread pool (D78) + bounded")
    print("  inventory (D79) + single-lock deadlock-free booking (D80) +")
    print("  hold-then-confirm with expiry (D81). No seat double-booked.")
    print("=" * 70)


if __name__ == "__main__":
    main()
