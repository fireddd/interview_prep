"""
=============================================================================
Day 64 — In-Memory Key-Value Store / Cache (Machine Coding Round)
=============================================================================

Asked (in various forms) at: Meesho, Flipkart, Atlassian, Arcesium.

This is a 90-minute "machine coding" round: you build a working, tested
program end-to-end with no interviewer hand-holding. Marks are for a running
demo, clean SRP-respecting classes, and the ability to bolt on the mid-round
"live extension" without rewriting the engine.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Build an in-memory key-value store (the guts of a cache like Redis, minus the
network). It stores string keys against arbitrary values, expires keys on a
per-key TTL, evicts under memory pressure using a pluggable policy, and
supports nestable transactions with commit/rollback.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. get(key) / set(key, value) / delete(key) with dictionary semantics.
2. Per-key TTL: set(key, value, ttl=seconds). An expired key behaves as if
   absent. Expiry is LAZY (checked on access), computed against an INJECTED
   clock so tests never sleep on the wall clock.
3. Capacity limit. When the store is full and a NEW key is inserted, an
   eviction policy chooses a victim. Policy is pluggable via Strategy;
   implement LRU (least-recently-used) and LFU (least-frequently-used).
4. Transactions: begin() / commit() / rollback(), NESTABLE. Writes inside an
   open transaction are isolated (not visible to reads that bypass the txn view
   only if... — here reads DO see your own uncommitted writes, standard
   read-your-writes). commit() flushes the innermost layer down; rollback()
   discards it. Outermost commit lands changes in the base store.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- Pure in-memory. Python 3, standard library only. No external services.
- Deterministic and unattended: no input(), no real sleep, no wall-clock
  reads in assertions. Time comes from an injectable Clock.

-----------------------------------------------------------------------------
CLARIFYING QUESTIONS (ask these before coding)
-----------------------------------------------------------------------------
- Does a read of an expired key delete it eagerly or just hide it? (We do
  lazy delete on access.)
- Do transactions isolate TTLs too, or only values? (We isolate the full
  entry: value + expiry.)
- On eviction, does an expired-but-not-yet-collected key count toward
  capacity? (We opportunistically purge expired keys before evicting a live
  one.)
- Are reads inside a transaction supposed to see uncommitted writes of that
  transaction? (Yes — read-your-writes.)

-----------------------------------------------------------------------------
OUT OF SCOPE
-----------------------------------------------------------------------------
- Persistence / durability / AOF / snapshots.
- Networking, serialization protocol, clustering, replication.
- Thread-safety (single-threaded model; mention a lock as an extension).
- Active/background TTL sweeping.

-----------------------------------------------------------------------------
LIVE EXTENSIONS (interviewer adds one mid-round)
-----------------------------------------------------------------------------
- "Add a FIFO eviction policy." Enabled by the Strategy pattern: implement one
  more EvictionPolicy subclass and inject it. The engine does not change.
- (Others they might throw:) size-based capacity instead of count; a
  write-through observer; get-with-default.

-----------------------------------------------------------------------------
EVALUATION RUBRIC
-----------------------------------------------------------------------------
- Working demo: main() runs, asserts pass, exit 0.
- Class design & SRP: Clock, Store, EvictionPolicy, TransactionLayer each own
  one concern.
- Extensibility & OCP: new eviction policy needs zero engine edits.
- Correctness & edge cases: TTL expiry, evict-when-full, nested rollback,
  delete-of-missing, commit ordering.
- Cleanliness: no dead code, clear names, main() exercises every path.

-----------------------------------------------------------------------------
DESIGN
-----------------------------------------------------------------------------
Entities:
  Clock (interface) / SystemClock / FakeClock  — injectable time source.
  Entry                                         — value + optional expiry time.
  EvictionPolicy (Strategy) / LRU / LFU / FIFO  — picks the victim key.
  KVStore                                       — the engine (Facade over the
                                                  base map, TTL, eviction, txns).
  TransactionLayer                              — an overlay dict of pending
                                                  writes / tombstones.

Patterns & why:
  Strategy   — eviction policy swapped without touching the store (OCP).
  Dependency Injection — Clock injected so tests are deterministic.
  Facade     — KVStore is the single public surface.
  Overlay stack — transactions modeled as a stack of copy-on-write layers,
                  giving isolation + nesting + O(1) rollback.

TIME BUDGET (90 min):
  10 read/clarify + design classes
  20 KVStore get/set/delete + Entry + Clock (TTL)
  20 EvictionPolicy Strategy (LRU, LFU) + capacity wiring
  25 transactions (begin/commit/rollback, nesting)
  15 main() demo + asserts + FIFO live extension
=============================================================================
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Optional


# --- Clock (injectable time source) -----------------------------------------

class Clock(ABC):
    @abstractmethod
    def now(self) -> float:
        """Monotonic-ish seconds. Only differences matter for TTL."""


class SystemClock(Clock):
    def now(self) -> float:
        import time
        return time.monotonic()


class FakeClock(Clock):
    """Test clock. Time only moves when you advance() it — never on its own."""

    def __init__(self, start: float = 0.0):
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


# --- Entry ------------------------------------------------------------------

@dataclass
class Entry:
    value: Any
    expires_at: Optional[float] = None  # absolute clock time, or None = never

    def is_expired(self, now: float) -> bool:
        return self.expires_at is not None and now >= self.expires_at


# --- Eviction policies (Strategy) -------------------------------------------

class EvictionPolicy(ABC):
    """Tracks key usage and names a victim when the store is full.

    The store calls record_access on every get/set of a live key, remove when
    a key leaves, and evict_candidate to pick who dies on an over-capacity
    insert. Policies never touch the store's data — only key bookkeeping.
    """

    @abstractmethod
    def record_access(self, key: str) -> None: ...

    @abstractmethod
    def remove(self, key: str) -> None: ...

    @abstractmethod
    def evict_candidate(self) -> str: ...


class LRUPolicy(EvictionPolicy):
    """Least-recently-used. OrderedDict keeps insertion/touch order."""

    def __init__(self):
        self._order: "OrderedDict[str, None]" = OrderedDict()

    def record_access(self, key: str) -> None:
        self._order.pop(key, None)
        self._order[key] = None  # most-recent at the end

    def remove(self, key: str) -> None:
        self._order.pop(key, None)

    def evict_candidate(self) -> str:
        # oldest = front
        return next(iter(self._order))


class LFUPolicy(EvictionPolicy):
    """Least-frequently-used; ties broken by earliest insertion order."""

    def __init__(self):
        self._counts: dict[str, int] = {}
        self._seq: dict[str, int] = {}
        self._tick = 0

    def record_access(self, key: str) -> None:
        self._counts[key] = self._counts.get(key, 0) + 1
        if key not in self._seq:
            self._tick += 1
            self._seq[key] = self._tick

    def remove(self, key: str) -> None:
        self._counts.pop(key, None)
        self._seq.pop(key, None)

    def evict_candidate(self) -> str:
        # min frequency, then min sequence (oldest) as tiebreak
        return min(self._counts, key=lambda k: (self._counts[k], self._seq[k]))


class FIFOPolicy(EvictionPolicy):
    """Live extension: first-in-first-out. Access does not change position."""

    def __init__(self):
        self._order: "OrderedDict[str, None]" = OrderedDict()

    def record_access(self, key: str) -> None:
        if key not in self._order:  # only insertion matters, not reads/updates
            self._order[key] = None

    def remove(self, key: str) -> None:
        self._order.pop(key, None)

    def evict_candidate(self) -> str:
        return next(iter(self._order))


# --- Transaction layer ------------------------------------------------------

_TOMBSTONE = object()  # marks a key deleted within a transaction overlay


class TransactionLayer:
    """Copy-on-write overlay: pending writes and deletes for one txn level."""

    def __init__(self):
        self.pending: dict[str, Any] = {}  # key -> Entry | _TOMBSTONE


# --- The store (engine / facade) --------------------------------------------

class KVStore:
    def __init__(self, capacity: int, policy: EvictionPolicy,
                 clock: Optional[Clock] = None):
        if capacity <= 0:
            raise ValueError("capacity must be positive")
        self._capacity = capacity
        self._policy = policy
        self._clock = clock or SystemClock()
        self._base: dict[str, Entry] = {}
        self._txns: list[TransactionLayer] = []  # innermost = last

    # -- internal view resolution -------------------------------------------

    def _resolve(self, key: str):
        """Return (found, Entry|None) honoring the txn stack, top-down."""
        for layer in reversed(self._txns):
            if key in layer.pending:
                val = layer.pending[key]
                if val is _TOMBSTONE:
                    return True, None
                return True, val
        if key in self._base:
            return True, self._base[key]
        return False, None

    # -- public API ----------------------------------------------------------

    def set(self, key: str, value: Any, ttl: Optional[float] = None) -> None:
        expires_at = None if ttl is None else self._clock.now() + ttl
        entry = Entry(value, expires_at)
        if self._txns:
            self._txns[-1].pending[key] = entry
            return
        self._commit_entry(key, entry)

    def get(self, key: str) -> Optional[Any]:
        found, entry = self._resolve(key)
        if not found or entry is None:
            return None
        if entry.is_expired(self._clock.now()):
            self._lazy_delete(key)
            return None
        # record usage only for keys materialized in the base map
        if not self._txns and key in self._base:
            self._policy.record_access(key)
        return entry.value

    def delete(self, key: str) -> bool:
        found, entry = self._resolve(key)
        existed = found and entry is not None and not entry.is_expired(self._clock.now())
        if self._txns:
            self._txns[-1].pending[key] = _TOMBSTONE
        else:
            if key in self._base:
                del self._base[key]
                self._policy.remove(key)
        return existed

    def __contains__(self, key: str) -> bool:
        return self.get(key) is not None

    def __len__(self) -> int:
        # size of the committed base only (uncommitted writes not yet counted)
        return len(self._base)

    # -- transactions --------------------------------------------------------

    def begin(self) -> None:
        self._txns.append(TransactionLayer())

    def rollback(self) -> None:
        if not self._txns:
            raise RuntimeError("no active transaction")
        self._txns.pop()  # discard the innermost overlay wholesale

    def commit(self) -> None:
        if not self._txns:
            raise RuntimeError("no active transaction")
        layer = self._txns.pop()
        target = self._txns[-1].pending if self._txns else None
        for key, val in layer.pending.items():
            if target is not None:
                target[key] = val  # merge down one level
            elif val is _TOMBSTONE:
                if key in self._base:
                    del self._base[key]
                    self._policy.remove(key)
            else:
                self._commit_entry(key, val)

    # -- helpers -------------------------------------------------------------

    def _commit_entry(self, key: str, entry: Entry) -> None:
        """Land an entry in the base map, evicting if needed (OCP via policy)."""
        if key not in self._base:
            self._make_room()
        self._base[key] = entry
        self._policy.record_access(key)

    def _make_room(self) -> None:
        if len(self._base) < self._capacity:
            return
        self._purge_expired()
        if len(self._base) < self._capacity:
            return
        victim = self._policy.evict_candidate()
        del self._base[victim]
        self._policy.remove(victim)

    def _purge_expired(self) -> None:
        now = self._clock.now()
        dead = [k for k, e in self._base.items() if e.is_expired(now)]
        for k in dead:
            del self._base[k]
            self._policy.remove(k)

    def _lazy_delete(self, key: str) -> None:
        if self._txns:
            self._txns[-1].pending[key] = _TOMBSTONE
        elif key in self._base:
            del self._base[key]
            self._policy.remove(key)


# --- Demo -------------------------------------------------------------------

def main() -> None:
    clock = FakeClock(start=1000.0)

    # ---- Happy path: get/set/delete -------------------------------------
    store = KVStore(capacity=3, policy=LRUPolicy(), clock=clock)
    store.set("a", 1)
    store.set("b", 2)
    assert store.get("a") == 1
    assert store.get("b") == 2
    assert store.get("missing") is None
    assert store.delete("a") is True
    assert store.get("a") is None
    assert store.delete("a") is False  # already gone
    print("[ok] get/set/delete")

    # ---- TTL expiry against the injected clock (no real sleep) ----------
    store.set("temp", "boom", ttl=5)
    assert store.get("temp") == "boom"
    clock.advance(4)
    assert store.get("temp") == "boom"     # not yet expired
    clock.advance(1)
    assert store.get("temp") is None       # expired lazily on access
    print("[ok] TTL lazy expiry")

    # ---- LRU eviction when full ------------------------------------------
    lru = KVStore(capacity=2, policy=LRUPolicy(), clock=clock)
    lru.set("x", 1)
    lru.set("y", 2)
    lru.get("x")            # touch x -> y becomes least-recently-used
    lru.set("z", 3)         # full -> evict y
    assert lru.get("y") is None
    assert lru.get("x") == 1
    assert lru.get("z") == 3
    print("[ok] LRU eviction")

    # ---- LFU eviction ----------------------------------------------------
    lfu = KVStore(capacity=2, policy=LFUPolicy(), clock=clock)
    lfu.set("p", 1)
    lfu.set("q", 2)
    lfu.get("p"); lfu.get("p"); lfu.get("q")  # p:3 accesses, q:2
    lfu.set("r", 3)                            # evict q (least frequent)
    assert lfu.get("q") is None
    assert lfu.get("p") == 1
    print("[ok] LFU eviction")

    # ---- Transactions: rollback discards -------------------------------
    tx = KVStore(capacity=5, policy=LRUPolicy(), clock=clock)
    tx.set("k", "base")
    tx.begin()
    tx.set("k", "dirty")
    assert tx.get("k") == "dirty"     # read-your-writes
    tx.rollback()
    assert tx.get("k") == "base"      # discarded
    print("[ok] transaction rollback")

    # ---- Transactions: commit lands changes -----------------------------
    tx.begin()
    tx.set("k", "committed")
    tx.set("new", 42)
    tx.commit()
    assert tx.get("k") == "committed"
    assert tx.get("new") == 42
    print("[ok] transaction commit")

    # ---- Nested transactions --------------------------------------------
    n = KVStore(capacity=5, policy=LRUPolicy(), clock=clock)
    n.set("v", 0)
    n.begin()
    n.set("v", 1)
    n.begin()
    n.set("v", 2)
    assert n.get("v") == 2
    n.rollback()              # drop inner
    assert n.get("v") == 1    # back to outer's value
    n.commit()                # outer lands
    assert n.get("v") == 1
    print("[ok] nested transactions")

    # ---- Transactional delete + commit ----------------------------------
    d = KVStore(capacity=5, policy=LRUPolicy(), clock=clock)
    d.set("gone", 1)
    d.begin()
    d.delete("gone")
    assert d.get("gone") is None
    d.rollback()
    assert d.get("gone") == 1     # delete undone
    d.begin()
    d.delete("gone")
    d.commit()
    assert d.get("gone") is None  # delete persisted
    print("[ok] transactional delete")

    # ---- LIVE EXTENSION: FIFO eviction, zero engine change --------------
    fifo = KVStore(capacity=2, policy=FIFOPolicy(), clock=clock)
    fifo.set("1", 1)
    fifo.set("2", 2)
    fifo.get("1")           # access does NOT save "1" under FIFO
    fifo.set("3", 3)        # evict "1" (first in)
    assert fifo.get("1") is None
    assert fifo.get("2") == 2
    assert fifo.get("3") == 3
    print("[ok] FIFO live extension")

    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Inject the clock. TTL logic tested by advancing a FakeClock, never sleep().
#   Deterministic + instant tests; the store never reads the wall clock itself.
# - Eviction is a Strategy. LRU/LFU/FIFO are interchangeable; adding FIFO mid-
#   round is a new subclass and one constructor argument — the engine is closed
#   for modification, open for extension (OCP).
# - Transactions as a stack of copy-on-write overlays give isolation, nesting,
#   read-your-writes, O(1) rollback (drop a dict), and commit-merges-down for
#   free. A tombstone sentinel distinguishes "deleted in txn" from "absent".
# - SRP: Clock owns time, EvictionPolicy owns victim choice, TransactionLayer
#   owns pending writes, KVStore orchestrates. Each is unit-testable alone.
# - Lazy expiry keeps the hot path simple; _purge_expired reclaims space before
#   evicting a live key so stale entries don't cause premature eviction.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Redis docs: EXPIRE command — how a real KV store models per-key TTL and
#   lazy-expiry semantics —
#   https://redis.io/docs/latest/commands/expire/
# - Redis docs: Key eviction — LRU/LFU eviction policies once the store hits
#   its memory bound —
#   https://redis.io/docs/latest/develop/reference/eviction/
# =============================================================================
