"""
=============================================================================
Day 81 — Read-Write Lock + Thread-Safe Config Registry (Thread-Safe LLD)
=============================================================================

Asked (in various forms) at: Google, Uber, Databricks, and HFT firms
(Optiver, IMC, Jane Street) for market-data / config caches.

This is a 90-minute concurrency LLD round: implement a ReadWriteLock from
scratch on a threading.Condition, then build a small concurrent component that
uses it — a thread-safe in-memory config registry read by many threads and
occasionally written by one. "Design a thread-safe X" where the core challenge
is a correct reader/writer protocol that avoids WRITER STARVATION.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Many threads read a shared config far more often than it changes. A plain Lock
would serialize the reads even though concurrent reads are safe. We want:
  - Multiple readers to hold the lock simultaneously (shared mode), OR
  - Exactly one writer to hold it alone (exclusive mode), never both.

Build ReadWriteLock with read_lock()/write_lock() CONTEXT MANAGERS, then a
ConfigRegistry that stores key->value and exposes get/snapshot (readers) and
set/update (writers). Reads never block each other; a write is exclusive.

Policy choice — WRITER PREFERENCE (to avoid writer starvation): once a writer
is WAITING, new readers block and queue behind it. Without this, a steady
stream of overlapping readers can keep the lock in shared mode forever and a
writer never gets in (reader-preference starvation). Writer preference bounds
how long a writer waits to "until the current batch of active readers drains."

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. ReadWriteLock with:
     - read_lock():  a context manager for shared access.
     - write_lock(): a context manager for exclusive access.
   Reentrancy is NOT required (documented); don't re-enter the same lock.
2. Concurrent readers allowed; writers exclusive.
3. Writer preference: a waiting writer blocks NEW readers from starting.
4. ConfigRegistry built ON TOP of the lock:
     - get(key, default=None), snapshot()  -> take the read lock.
     - set(key, value), update(mapping)     -> take the write lock.
   update() applies a whole mapping atomically under one write lock.

-----------------------------------------------------------------------------
CONCURRENCY REQUIREMENTS  (the heart of the problem)
-----------------------------------------------------------------------------
INVARIANT 1 (mutual exclusion of writers): a writer never runs concurrently
  with any reader or any other writer. At any instant either
  (readers active, no writer) or (one writer, no readers) or (idle) — never
  a writer overlapping anyone.
INVARIANT 2 (consistent reads / no torn reads): a reader observes only fully
  committed values. A multi-key update() is not visible half-applied; a
  snapshot() returns a coherent whole-map view, never a mix of pre- and
  post-write state.
INVARIANT 3 (no writer starvation): a continuously-arriving stream of readers
  cannot postpone a waiting writer indefinitely.

Shared state inside ReadWriteLock and the primitive guarding each:
  - _readers (count of active readers), _writer_active (bool),
    _writers_waiting (count of writers blocked wanting the lock) are ALL guarded
    by a single threading.Condition `_cond` (which wraps a Lock). Every read or
    mutation of this bookkeeping happens while holding _cond.
  - Threads wait on _cond and are woken by notify_all when state changes, then
    re-check their predicate in a while-loop (guard against spurious/????
    wakeups and lost races).
ConfigRegistry:
  - _data (the dict) is guarded by the ReadWriteLock: read ops under read_lock,
    write ops under write_lock. The RW-lock IS the synchronization for _data.

Deadlock analysis:
  ReadWriteLock uses exactly ONE lock (inside the Condition). A single lock can
  never deadlock against itself (no lock-ordering cycle possible). Threads only
  ever BLOCK on the Condition and are always eventually notified when a reader
  leaves or a writer exits, so there is progress. The registry acquires only the
  RW-lock (never two locks at once), so no cross-lock cycle exists either.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- Pure in-memory. Python 3, standard library only (threading). No input().
- Deterministic tests: assert FINAL INVARIANTS after joining every thread.
  Never assert a race happened; never sleep for correctness. (We DO run a live
  monitor DURING the test that checks mutual exclusion continuously, and assert
  it never observed a violation — an invariant check, not a timing assumption.)

-----------------------------------------------------------------------------
CLARIFYING QUESTIONS (ask before coding)
-----------------------------------------------------------------------------
- Reader- or writer-preference? (Writer preference — bounds writer wait, avoids
  starvation; the classic choice for read-mostly config that must reflect the
  latest write promptly.)
- Is the lock reentrant / upgradable? (No, by default. Reentrancy and read->
  write upgrade are extensions; naive upgrade can self-deadlock.)
- Do readers need a consistent multi-key view? (Yes — snapshot() copies the map
  under the read lock so callers get a coherent frozen view.)
- Should update() be atomic across keys? (Yes — one write lock for the batch.)

-----------------------------------------------------------------------------
EVALUATION RUBRIC
-----------------------------------------------------------------------------
- Correctness under contention: many readers + writers; final value is the last
  committed one; no torn reads observed.
- No data races: all _data access mediated by the RW-lock; all lock bookkeeping
  under the Condition; predicates re-checked in while-loops.
- NO DEADLOCK: single internal lock; notify_all on every state change; writer
  preference does not stall forever.
- Class design: ReadWriteLock (mechanism) vs ConfigRegistry (policy/use) split;
  context managers for RAII acquire/release.
- Cleanliness: no dead code, clear names, main() spawns real threads.

-----------------------------------------------------------------------------
DESIGN
-----------------------------------------------------------------------------
Entities:
  ReadWriteLock — the primitive. State: reader count, writer-active flag,
                  waiting-writer count. One Condition guards all of it. Exposes
                  acquire_read/release_read/acquire_write/release_write plus two
                  context managers.
  ConfigRegistry — a read-mostly key/value store that USES the lock. Readers
                   take read_lock, writers take write_lock. Owns _data.

Synchronization strategy & why:
  - One Condition (one underlying Lock) — simplest correct core; no lock
    ordering to get wrong, so no deadlock. All coordination is predicate-wait.
  - Writer preference via _writers_waiting: acquire_read blocks while a writer
    is active OR waiting; acquire_write bumps _writers_waiting, waits until no
    readers and no active writer, then proceeds. This stops a reader stream from
    starving writers while still letting readers share among themselves.
  - notify_all on every release so both a waiting writer and a batch of waiting
    readers re-evaluate; the while-loop predicate decides who proceeds.

TIME BUDGET (90 min):
  10 read/clarify + design (pick writer preference, state fields)
  25 ReadWriteLock: acquire/release read+write on a Condition, while-predicates
  10 read_lock()/write_lock() context managers
  15 ConfigRegistry (get/snapshot/set/update) on top of the lock
  20 main(): reader/writer threads + a live mutual-exclusion monitor + asserts
  10 live extension: try_acquire_write(timeout) / upgrade sketch
=============================================================================
"""

from __future__ import annotations

import random
import threading
from contextlib import contextmanager
from typing import Any, Iterator, Optional


# --- ReadWriteLock (the primitive) ------------------------------------------

class ReadWriteLock:
    """Shared/exclusive lock with WRITER PREFERENCE.

    State (ALL guarded by self._cond — read/written only while holding it):
      _readers          : number of readers currently inside the lock.
      _writer_active    : True while a writer holds it exclusively.
      _writers_waiting  : number of writers blocked wanting the lock. A nonzero
                          value makes NEW readers wait, giving writer preference
                          and thus bounding writer wait time (no starvation).
    Correctness rule: every wait uses a while-loop over its predicate, and every
    state change calls notify_all so blocked readers AND writers re-check.
    """

    def __init__(self):
        self._cond = threading.Condition()
        self._readers = 0
        self._writer_active = False
        self._writers_waiting = 0

    # -- shared (reader) side ------------------------------------------------
    def acquire_read(self) -> None:
        with self._cond:
            # Wait while a writer holds it OR any writer is waiting (preference).
            while self._writer_active or self._writers_waiting > 0:
                self._cond.wait()
            self._readers += 1

    def release_read(self) -> None:
        with self._cond:
            self._readers -= 1
            if self._readers == 0:
                # Last reader out: wake a waiting writer (or anyone) to proceed.
                self._cond.notify_all()

    # -- exclusive (writer) side --------------------------------------------
    def acquire_write(self) -> None:
        with self._cond:
            self._writers_waiting += 1
            try:
                # Wait until no readers are active and no other writer holds it.
                while self._readers > 0 or self._writer_active:
                    self._cond.wait()
                self._writer_active = True
            finally:
                self._writers_waiting -= 1

    def release_write(self) -> None:
        with self._cond:
            self._writer_active = False
            self._cond.notify_all()  # let waiting writers/readers re-evaluate

    # -- context managers (RAII acquire/release) ----------------------------
    @contextmanager
    def read_lock(self) -> Iterator[None]:
        self.acquire_read()
        try:
            yield
        finally:
            self.release_read()

    @contextmanager
    def write_lock(self) -> Iterator[None]:
        self.acquire_write()
        try:
            yield
        finally:
            self.release_write()

    # --- LIVE EXTENSION: bounded-wait writer acquire ------------------------
    def try_acquire_write(self, timeout: float) -> bool:
        """Attempt to take the write lock within `timeout` seconds. Returns True
        if acquired (caller must release_write), False on timeout. Still honors
        writer preference while waiting. Uses Condition.wait_until's deadline."""
        with self._cond:
            self._writers_waiting += 1
            try:
                # wait_for returns False if the predicate is still false at the
                # deadline; it handles the shrinking-timeout math for us.
                acquired = self._cond.wait_for(
                    lambda: not (self._readers > 0 or self._writer_active),
                    timeout=timeout)
                if acquired:
                    self._writer_active = True
                return acquired
            finally:
                self._writers_waiting -= 1
                if not self._writer_active:
                    # We gave up; a reader that deferred to us may now proceed.
                    self._cond.notify_all()


# --- ConfigRegistry (concurrent component using the lock) -------------------

class ConfigRegistry:
    """Read-mostly key/value config. _data is guarded by the RW-lock: reads take
    the read lock (share freely), writes take the write lock (exclusive). The
    RW-lock is the ONLY synchronization for _data."""

    def __init__(self, rwlock: Optional[ReadWriteLock] = None):
        self._lock = rwlock or ReadWriteLock()
        self._data: dict[str, Any] = {}     # guarded by self._lock

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock.read_lock():
            return self._data.get(key, default)

    def snapshot(self) -> dict[str, Any]:
        """A coherent frozen copy — never a half-applied update (no torn read)."""
        with self._lock.read_lock():
            return dict(self._data)

    def set(self, key: str, value: Any) -> None:
        with self._lock.write_lock():
            self._data[key] = value

    def update(self, mapping: dict[str, Any]) -> None:
        """Apply many keys atomically: readers see either all or none of them."""
        with self._lock.write_lock():
            self._data.update(mapping)


# --- Demo -------------------------------------------------------------------

def main() -> None:
    # ---- Basic single-thread sanity -------------------------------------
    reg = ConfigRegistry()
    reg.set("region", "us-east")
    assert reg.get("region") == "us-east"
    assert reg.get("missing", 42) == 42
    reg.update({"a": 1, "b": 2, "c": 3})
    assert reg.snapshot() == {"region": "us-east", "a": 1, "b": 2, "c": 3}
    print("[ok] single-thread get/set/snapshot/update")

    # ---- Concurrent readers + writers with a live invariant monitor -----
    # Every writer bumps a shared "version" and writes a set of keys that must
    # remain internally consistent (all equal to the version). Readers snapshot
    # and check the snapshot is self-consistent — a torn read (mixing versions)
    # would be caught. A monitor also verifies mutual exclusion continuously.
    lock = ReadWriteLock()
    config = ConfigRegistry(lock)
    config.update({"v": 0, "x": 0, "y": 0, "z": 0})

    # Live mutual-exclusion monitor: instruments the lock's own counters.
    violations: list[str] = []

    class _MonitoredLock(ReadWriteLock):
        def acquire_read(self):
            super().acquire_read()
            # On entry, a reader must never coexist with an active writer.
            with self._cond:
                if self._writer_active:
                    violations.append("reader saw active writer")

        def acquire_write(self):
            super().acquire_write()
            with self._cond:
                if self._readers > 0:
                    violations.append("writer saw active readers")

    mlock = _MonitoredLock()
    mconfig = ConfigRegistry(mlock)
    mconfig.update({"v": 0, "x": 0, "y": 0, "z": 0})

    num_writes = 500
    num_readers = 8
    reads_per_reader = 3000
    torn_reads: list[str] = []
    write_barrier = threading.Barrier(1 + num_readers)

    def writer() -> None:
        write_barrier.wait()
        for version in range(1, num_writes + 1):
            # Write all four keys to the SAME version, atomically.
            mconfig.update({"v": version, "x": version,
                            "y": version, "z": version})

    def reader() -> None:
        write_barrier.wait()
        for _ in range(reads_per_reader):
            snap = mconfig.snapshot()
            # Consistency: all four keys must share one version (no torn read).
            if not (snap["v"] == snap["x"] == snap["y"] == snap["z"]):
                torn_reads.append(str(snap))

    threads = [threading.Thread(target=writer)]
    threads += [threading.Thread(target=reader) for _ in range(num_readers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # ---- INVARIANTS on final state --------------------------------------
    assert not torn_reads, f"torn reads observed: {torn_reads[:3]}"
    assert not violations, f"mutual exclusion violated: {violations[:3]}"
    final = mconfig.snapshot()
    assert final == {"v": num_writes, "x": num_writes,
                     "y": num_writes, "z": num_writes}, final
    print(f"[ok] {num_readers} readers x {reads_per_reader} reads + "
          f"{num_writes} writes: no torn reads, mutual exclusion held, "
          f"final version == {num_writes}")

    # ---- Writers are not starved by a reader stream ---------------------
    # A continuous flood of readers plus one writer: with writer preference the
    # writer still completes all its writes. We assert the writer FINISHED (its
    # final value landed) — an invariant, not a timing measurement.
    starve_lock = ReadWriteLock()
    starve_cfg = ConfigRegistry(starve_lock)
    starve_cfg.set("w", 0)
    stop = threading.Event()
    writer_done = threading.Event()

    def flood_reader() -> None:
        while not stop.is_set():
            starve_cfg.get("w")

    def lone_writer() -> None:
        for i in range(1, 201):
            starve_cfg.set("w", i)
        writer_done.set()

    readers = [threading.Thread(target=flood_reader) for _ in range(6)]
    w = threading.Thread(target=lone_writer)
    for r in readers:
        r.start()
    w.start()
    w.join()                       # writer must be able to finish (no starvation)
    stop.set()
    for r in readers:
        r.join()
    assert writer_done.is_set()
    assert starve_cfg.get("w") == 200
    print("[ok] writer completed under a reader flood (no writer starvation)")

    # ---- LIVE EXTENSION: try_acquire_write with timeout -----------------
    ext = ReadWriteLock()
    # A reader holds the lock; a bounded writer times out rather than hanging.
    ext.acquire_read()
    got = ext.try_acquire_write(timeout=0.05)
    assert got is False           # reader present -> timed out
    ext.release_read()
    # Now uncontended -> should acquire immediately.
    got2 = ext.try_acquire_write(timeout=0.05)
    assert got2 is True
    ext.release_write()
    print("[ok] try_acquire_write(timeout): times out when held, "
          "succeeds when free")

    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A read-write lock lets MANY readers share OR ONE writer own — never both.
#   Build it on a single threading.Condition guarding three counters: active
#   readers, writer-active flag, waiting-writers count.
# - Always wait in a WHILE loop over the predicate and notify_all on every state
#   change. The predicate (not the wakeup) decides who proceeds — robust against
#   spurious wakeups and lost races.
# - WRITER PREFERENCE (new readers wait once a writer is waiting) prevents WRITER
#   STARVATION: a nonstop reader stream can't defer a writer forever. The trade
#   is slightly lower read throughput when writers are queued.
# - Split MECHANISM (ReadWriteLock) from USE (ConfigRegistry). The registry's
#   only synchronization for its dict is the RW-lock: reads under read_lock,
#   writes under write_lock; update() is atomic across keys.
# - No torn reads: snapshot() copies the whole map under the read lock, so a
#   multi-key write is seen all-or-nothing.
# - One internal lock => no lock-ordering cycle => the RW-lock itself can't
#   deadlock. Test by asserting FINAL INVARIANTS (last value, no torn reads,
#   mutual exclusion never violated by a live monitor) after joining threads.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Wikipedia: Readers-writers problem — the classic problem your
#   ReadWriteLock solves, incl. starvation trade-offs —
#   https://en.wikipedia.org/wiki/Readers%E2%80%93writers_problem
# - Python docs: Condition objects — the wait/notify primitive used to
#   coordinate readers and writers —
#   https://docs.python.org/3/library/threading.html#condition-objects
# =============================================================================
