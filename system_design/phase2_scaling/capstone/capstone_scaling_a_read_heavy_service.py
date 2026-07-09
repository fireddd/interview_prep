"""
=============================================================================
CAPSTONE — Scaling a Read-Heavy Service (the four moves that actually matter)
=============================================================================

Probed at: Uber, Amazon, Meta, Stripe, Airbnb, Databricks (the "walk me through
how you'd scale it" round, where the follow-ups are the real exam).

This capstone ties Phase 2 together by scaling ONE read-heavy service (think a
URL shortener or a product catalog) past the point a single box survives, using
the four levers the days taught — and proving each with a runnable core that
makes the FAILURE MODE and its FIX show up in the numbers:

  - CONSISTENT HASHING + VNODES (Day 8): adding a node to an N-node ring remaps
    only ~1/(N+1) of keys, while `hash % N` remaps the majority; vnodes flatten
    load skew. Asserted head-to-head.
  - CACHE-ASIDE + THUNDERING HERD (Day 7): N concurrent misses on one cold key
    cause N origin loads; single-flight collapses that to 1. Asserted with
    threads coordinated by a barrier so the counts are deterministic.
  - READ-REPLICA ROUTING + REPLICATION LAG (Day 5, Day 9): a read right after a
    write hits a lagging replica and returns STALE; read-your-writes routing
    fixes it. Both asserted.
  - CELL-BASED BLAST RADIUS (Day 9b): one failing cell takes down only ~1/N of
    users, versus a shared-everything design that takes down ALL of them.

Everything is an IN-PROCESS MODEL: the ring, cache, replica lag, and cells are
real logic; there is no network, no Redis, no DB. Deterministic (stable hashing,
injected clocks, barrier-coordinated threads), stdlib only, exits 0.

-----------------------------------------------------------------------------
THE SCALING LADDER THIS CAPSTONE CLIMBS  (Day 5)
-----------------------------------------------------------------------------
  reads dominate  ->  add a CACHE (Day 7)        -> herd risk on a hot key
  DB read-bound   ->  add READ REPLICAS (Day 5/9) -> replication lag / stale reads
  one DB too small->  SHARD via a hash RING (Day 8)-> bounded churn on resize
  one blob = SPOF ->  slice into CELLS (Day 9b)    -> blast radius = 1/N
=============================================================================
"""

from __future__ import annotations

import bisect
import hashlib
import threading
from collections import defaultdict
from typing import Callable, Dict, List, Optional


def _hash(text: str) -> int:
    """Stable 64-bit hash (hashlib, NOT Python's salted built-in hash) so the
    ring layout and cell mapping are reproducible across processes."""
    return int.from_bytes(hashlib.sha1(text.encode()).digest()[:8], "big")


# --- Move 1: consistent-hash ring with virtual nodes (Day 8) -----------------

def modulo_fraction_moved(keys: List[str], n_before: int, n_after: int) -> float:
    """Fraction of keys whose owner changes under `hash % N` when N grows. For
    random hashes this trends to ~1 - 1/n_after (i.e. the vast majority)."""
    moved = sum(1 for k in keys
                if _hash(k) % n_before != _hash(k) % n_after)
    return moved / len(keys)


class HashRing:
    """Consistent-hashing ring. Each physical node owns `vnodes` tokens; a key
    is owned by the first token clockwise of hash(key). Adding/removing a node
    only disturbs its adjacent arcs, so only ~1/N of keys move."""

    def __init__(self, vnodes: int = 150):
        self._vnodes = vnodes
        self._ring: Dict[int, str] = {}
        self._tokens: List[int] = []
        self._nodes: set[str] = set()

    def add_node(self, name: str) -> None:
        self._nodes.add(name)
        for i in range(self._vnodes):
            self._ring.setdefault(_hash(f"{name}#{i}"), name)
        self._tokens = sorted(self._ring)

    def owner(self, key: str) -> str:
        idx = bisect.bisect_left(self._tokens, _hash(key))
        if idx == len(self._tokens):
            idx = 0                        # wrap past the top of the ring
        return self._ring[self._tokens[idx]]

    def load_by_node(self, keys: List[str]) -> Dict[str, int]:
        counts: Dict[str, int] = {n: 0 for n in self._nodes}
        for k in keys:
            counts[self.owner(k)] += 1
        return counts


def ring_fraction_moved(keys: List[str], vnodes: int,
                        nodes_before: List[str], added: str) -> float:
    """Build a ring, snapshot owners, add ONE node, measure fraction moved.
    Lands near 1/(len(nodes_before)+1)."""
    ring = HashRing(vnodes=vnodes)
    for n in nodes_before:
        ring.add_node(n)
    before = {k: ring.owner(k) for k in keys}
    ring.add_node(added)
    return sum(1 for k in keys if before[k] != ring.owner(k)) / len(keys)


def load_skew(vnodes: int, nodes: List[str], keys: List[str]) -> float:
    """max/min keys-per-node ratio. 1.0 is perfectly flat; more vnodes lowers it."""
    ring = HashRing(vnodes=vnodes)
    for n in nodes:
        ring.add_node(n)
    counts = list(ring.load_by_node(keys).values())
    return max(counts) / min(counts)


# --- Move 2: cache-aside + thundering herd / single-flight (Day 7) -----------

class Origin:
    """The slow authoritative store. Counts loads so the herd shows in numbers.
    An optional barrier forces every concurrent caller to arrive BEFORE any
    load returns — making the naive herd deterministically N."""

    def __init__(self, values: Dict[str, str],
                 gate: Optional[threading.Barrier] = None):
        self._values = values
        self._gate = gate
        self.loads = 0
        self._lock = threading.Lock()

    def load(self, key: str) -> str:
        if self._gate is not None:
            self._gate.wait()              # all callers rendezvous here first
        with self._lock:
            self.loads += 1
        return self._values[key]


class ReadCache:
    """Cache-aside read path. With single_flight=True, a per-key lock ensures
    only the FIRST concurrent miss loads from origin; the rest wait and reuse
    the populated value (request coalescing)."""

    def __init__(self, single_flight: bool = False):
        self._data: Dict[str, str] = {}
        self._single_flight = single_flight
        self._key_locks: Dict[str, threading.Lock] = defaultdict(threading.Lock)
        self._guard = threading.Lock()
        self.hits = 0
        self.misses = 0

    def _lock_for(self, key: str) -> threading.Lock:
        with self._guard:
            return self._key_locks[key]

    def get(self, key: str, origin: Origin) -> str:
        cached = self._data.get(key)
        if cached is not None:
            with self._guard:
                self.hits += 1
            return cached
        if not self._single_flight:
            with self._guard:
                self.misses += 1
            val = origin.load(key)         # every herd member loads -> stampede
            self._data[key] = val
            return val
        # single-flight: serialize on a per-key lock, double-check inside.
        with self._lock_for(key):
            cached = self._data.get(key)
            if cached is not None:
                with self._guard:
                    self.hits += 1
                return cached
            with self._guard:
                self.misses += 1
            val = origin.load(key)         # only the leader reaches origin
            self._data[key] = val
            return val


def _run_herd(cache: ReadCache, origin: Origin, key: str, n: int) -> None:
    """Fire n threads at one cold key, released together by a barrier."""
    start = threading.Barrier(n)

    def worker() -> None:
        start.wait()                       # all n start simultaneously
        cache.get(key, origin)

    threads = [threading.Thread(target=worker) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()


# --- Move 3: read-replica router with replication lag (Day 5, Day 9) ---------

class ReplicatedStore:
    """Writes -> primary; reads -> replica. The replica only catches up when
    replicate() is called, exposing replication LAG. read_your_writes() routes
    a user to the primary until the replica has caught up to that user's own
    last write — a per-user session-consistency token. Clock is injected."""

    def __init__(self, clock: Callable[[], int]):
        self._clock = clock
        self._primary: Dict[str, str] = {}
        self._primary_ver: Dict[str, int] = {}
        self._replica: Dict[str, str] = {}
        self._replica_ver: Dict[str, int] = {}
        self._user_last_write: Dict[str, tuple[str, int]] = {}

    def write(self, key: str, value: str, user: str) -> None:
        ver = self._clock()
        self._primary[key] = value
        self._primary_ver[key] = ver
        self._user_last_write[user] = (key, ver)

    def replicate(self) -> None:
        """Apply the primary's state to the replica (async catch-up)."""
        self._replica = dict(self._primary)
        self._replica_ver = dict(self._primary_ver)

    def read_replica(self, key: str) -> Optional[str]:
        """Naive read: always the replica -> may be STALE under lag."""
        return self._replica.get(key)

    def read_your_writes(self, key: str, user: str) -> Optional[str]:
        """Route to the primary while the replica is behind this user's last
        write; otherwise serve the (cheaper) replica."""
        last = self._user_last_write.get(user)
        if last is not None and last[0] == key \
                and self._replica_ver.get(key, -1) < last[1]:
            return self._primary.get(key)      # fresh — read from primary
        return self._replica.get(key)


# --- Move 4: cell-based blast-radius containment (Day 9b) --------------------

class CellRouter:
    """Partitions users across N independent cells. A failed cell takes down
    ONLY its users; cells never talk to each other, so the blast radius is 1/N."""

    def __init__(self, num_cells: int):
        self._num_cells = num_cells
        self._failed: set[int] = set()

    def cell_for(self, user: str) -> int:
        return _hash(user) % self._num_cells

    def fail_cell(self, cell: int) -> None:
        self._failed.add(cell)

    def is_user_healthy(self, user: str) -> bool:
        return self.cell_for(user) not in self._failed


class SharedEverything:
    """The anti-pattern: one shared fleet. One failure takes down EVERYONE."""

    def __init__(self) -> None:
        self._down = False

    def fail(self) -> None:
        self._down = True

    def is_user_healthy(self, user: str) -> bool:
        return not self._down


# --- Demos: prove each move and its failure-mode fix -------------------------

def demo_ring_beats_modulo_and_vnodes_flatten() -> None:
    print("Demo 1: consistent hashing — bounded churn + vnodes flatten load")
    keys = [f"key:{i}" for i in range(20_000)]
    # Grow 10 -> 11 nodes. Modulo remaps the majority; the ring moves ~1/11.
    modulo = modulo_fraction_moved(keys, 10, 11)
    ring = ring_fraction_moved(
        keys, vnodes=200, nodes_before=[f"n{i}" for i in range(10)], added="n10")
    assert modulo > 0.80, modulo                      # ~91% under modulo
    assert ring < 0.15, ring                          # ~1/11 = 9% under the ring
    assert ring < modulo / 4                          # dramatically fewer keys move
    # Vnodes flatten skew: max/min load ratio drops sharply as vnodes grow.
    nodes = ["A", "B", "C", "D", "E"]
    skew_1 = load_skew(vnodes=1, nodes=nodes, keys=keys)
    skew_200 = load_skew(vnodes=200, nodes=nodes, keys=keys)
    assert skew_200 < skew_1                           # more vnodes => flatter
    assert skew_200 < 1.5                              # near-even with 200 vnodes
    print(f"  10->11 nodes: modulo moved {modulo:.0%}, ring moved {ring:.0%} "
          f"(target ~{1/11:.0%})")
    print(f"  load skew (max/min): 1 vnode = {skew_1:.2f}, 200 vnodes = {skew_200:.2f}")
    print("[ok] ring moves ~1/N on resize; vnodes flatten load")


def demo_thundering_herd_single_flight() -> None:
    print("Demo 2: thundering herd — N concurrent misses vs single-flight")
    n = 50
    # Naive cache-aside: all N miss the cold key at once -> N origin loads.
    naive_origin = Origin({"hot": "V"}, gate=threading.Barrier(n))
    naive_cache = ReadCache(single_flight=False)
    _run_herd(naive_cache, naive_origin, "hot", n)
    assert naive_origin.loads == n, naive_origin.loads       # a stampede
    # Single-flight: the leader loads once; the rest coalesce onto it.
    sf_origin = Origin({"hot": "V"})
    sf_cache = ReadCache(single_flight=True)
    _run_herd(sf_cache, sf_origin, "hot", n)
    assert sf_origin.loads == 1, sf_origin.loads             # collapsed to ONE
    print(f"  {n} concurrent misses: naive origin loads = {naive_origin.loads} "
          f"(stampede), single-flight = {sf_origin.loads}")
    print("[ok] single-flight collapses a herd of N to exactly 1 origin load")


def demo_cache_hit_ratio() -> None:
    print("Demo 3: cache-aside hit ratio on a repeated read workload")
    origin = Origin({f"k{i}": f"v{i}" for i in range(10)})
    cache = ReadCache(single_flight=False)
    # 10 distinct keys, then read each 9 more times: 100 reads, 10 cold misses.
    for _ in range(10):
        for i in range(10):
            cache.get(f"k{i}", origin)
    total = cache.hits + cache.misses
    assert total == 100
    assert cache.misses == 10 and cache.hits == 90
    assert origin.loads == 10                          # only the cold misses hit origin
    hit_ratio = cache.hits / total
    assert abs(hit_ratio - 0.90) < 1e-9
    print(f"  100 reads: {cache.hits} hits / {cache.misses} misses "
          f"-> hit ratio {hit_ratio:.0%}, origin loads {origin.loads}")
    print("[ok] cache-aside serves the hot set from RAM, shielding the origin")


def demo_replication_lag_and_read_your_writes() -> None:
    print("Demo 4: replication lag — stale read vs read-your-writes")
    tick = iter(range(1, 1_000))
    store = ReplicatedStore(clock=lambda: next(tick))
    store.replicate()                                  # replica starts empty/synced
    store.write("profile:alice", "bio=v2", user="alice")
    # Read the replica IMMEDIATELY after the write: replica hasn't caught up.
    assert store.read_replica("profile:alice") is None           # STALE (missing)
    # Read-your-writes routes alice to the primary until the replica catches up.
    assert store.read_your_writes("profile:alice", "alice") == "bio=v2"  # FRESH
    # Once replication runs, even the plain replica read is fresh.
    store.replicate()
    assert store.read_replica("profile:alice") == "bio=v2"
    assert store.read_your_writes("profile:alice", "alice") == "bio=v2"
    print("  right after write: replica=STALE(None), read-your-writes=FRESH(bio=v2)")
    print("  after replicate(): replica=FRESH(bio=v2)")
    print("[ok] route to primary within the staleness window to read your writes")


def demo_cell_blast_radius() -> None:
    print("Demo 5: blast radius — cells contain a failure to 1/N of users")
    users = [f"user-{i}" for i in range(8_000)]
    cells = CellRouter(num_cells=8)
    cells.fail_cell(3)
    affected = [u for u in users if not cells.is_user_healthy(u)]
    # Only cell 3's users are down; blast radius ~= 1/8 = 12.5%.
    assert all(cells.cell_for(u) == 3 for u in affected)
    assert abs(len(affected) / len(users) - 1 / 8) < 0.03
    # Shared-everything: the SAME failure takes down ALL users.
    shared = SharedEverything()
    shared.fail()
    assert all(not shared.is_user_healthy(u) for u in users)
    print(f"  cells: {len(affected)}/{len(users)} users down "
          f"({len(affected)/len(users):.1%} ~= 1/8) vs shared-everything: 100%")
    print("[ok] cells cut a global outage down to a 1/N blast radius")


def main() -> None:
    print("=== CAPSTONE: scaling a read-heavy service (Phase 2) ===\n")
    demo_ring_beats_modulo_and_vnodes_flatten()
    print()
    demo_thundering_herd_single_flight()
    print()
    demo_cache_hit_ratio()
    print()
    demo_replication_lag_and_read_your_writes()
    print()
    demo_cell_blast_radius()
    print("\nAll capstone demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Sharding needs consistent hashing, not `hash % N`: growing 10 -> 11 nodes
#   remaps ~91% of keys under modulo (a cache-miss storm + data migration) but
#   only ~1/N under the ring; virtual nodes are what make the per-node load even.
# - A cache's headline failure is the THUNDERING HERD: when a hot key expires,
#   N concurrent misses stampede the origin with N loads. Single-flight (a
#   per-key lock + double-check) collapses that to exactly 1 — the demo proves it
#   deterministically with barrier-synchronized threads.
# - Read replicas scale reads but introduce replication LAG: a read right after a
#   write can hit a behind replica and return stale data. Read-your-writes routes
#   a user to the primary until the replica has caught up to that user's own
#   write — session consistency without going fully strongly-consistent.
# - Cell-based architecture turns a global outage into a 1/N one: partition users
#   into independent cells and a bad deploy or poison request hits only one cell,
#   versus a shared-everything fleet where one failure takes down everyone.
# - Every move trades one problem for a smaller, named one (cache -> herd;
#   replicas -> lag; sharding -> cross-shard queries; cells -> a tiny shared
#   router). Scaling is a disciplined sequence of trades, not a pile of buzzwords.
# =============================================================================
