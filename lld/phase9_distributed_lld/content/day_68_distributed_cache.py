"""
=============================================================================
Day 68 — Distributed Cache with Consistent Hashing (Machine Coding Round)
=============================================================================

Asked (in various forms) at: Databricks, Uber, Discord.

This is a 90-minute "machine coding" round. We simulate a DISTRIBUTED cache
IN-PROCESS: a cluster is a collection of Node objects living in one Python
program. There is NO real networking and NO external library — the "distributed"
behavior (key routing, replication, failover, minimal reshuffle on membership
change) is modeled with plain objects so the design is testable and instant.

Marks are for a running demo, clean SRP-respecting classes, and being able to
bolt on the mid-round "live extension" (configurable replication / read-repair)
without rewriting the ring.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Build the control + data plane of a sharded, replicated cache (think of the
core of Memcached-behind-a-router, DynamoDB's partitioning, or Discord's
session cache). Keys are spread across a cluster of nodes using a CONSISTENT
HASHING ring with VIRTUAL NODES so that adding/removing a physical node moves
only a small, bounded slice of keys instead of rehashing the whole keyspace.
Each write is REPLICATED to the next N distinct physical nodes clockwise; reads
go to the primary and FAIL OVER to a replica if the primary is down. Values
carry a per-key TTL evaluated against an injectable clock.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. A cluster of cache Nodes, each an independent in-memory store keyed by
   string. A Node can be marked up/down to simulate failure.
2. A consistent-hashing RING with VIRTUAL NODES (a configurable number of
   replicas/tokens per physical node) that maps any key -> owning physical
   node by walking clockwise to the first token >= hash(key).
3. get(key) / set(key, value, ttl) / delete(key) routed to the owning node(s).
4. Per-key TTL evaluated LAZILY against an INJECTED clock (no wall-clock sleep).
5. add_node(node) / remove_node(node) that remap only the affected key range —
   the vast majority of keys keep their owner (minimal reshuffle).
6. REPLICATION factor N: every write lands on the primary plus the next N-1
   DISTINCT physical nodes clockwise (the "preference list"). A read hits the
   primary and, if it is down, fails over to the next live replica in that list.
7. The ring hash is pluggable (Strategy) so the placement function can be
   swapped; the default uses hashlib for a stable, well-distributed hash.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- In-memory SIMULATION only. Python 3, standard library only. No real sockets,
  no threads required, no external services — nodes are objects in one process.
- Deterministic and unattended: no input(), no real sleep, no wall-clock reads
  in assertions. Time comes from an injectable Clock. The hash is stable
  (hashlib), so ring layout and key ownership are reproducible across runs.

-----------------------------------------------------------------------------
CLARIFYING QUESTIONS (ask these before coding)
-----------------------------------------------------------------------------
- How many virtual nodes per physical node? (More tokens => smoother load
  balance and smaller reshuffle variance; we make it configurable, default 100.)
- Is replication synchronous to all N replicas, or primary-then-async? (We do
  synchronous fan-out to N for simplicity; async hinting is out of scope.)
- On a read, do we read from one replica or quorum? (Primary with failover to a
  replica here; quorum reads are a noted extension.)
- What happens to a key's replicas when a node is added between primary and its
  replica? (The preference list is recomputed from the ring at each op, so it
  self-heals; we don't eagerly migrate data — reads self-repair as an extension.)
- Are keys re-replicated automatically when a node dies? (No background repair
  in scope; we fail over on read. Anti-entropy is out of scope.)

-----------------------------------------------------------------------------
OUT OF SCOPE
-----------------------------------------------------------------------------
- Real networking, RPC, serialization, gossip/membership protocols.
- Quorum reads/writes, vector clocks, conflict resolution (last-write-wins only).
- Background anti-entropy / hinted handoff / Merkle-tree repair.
- Thread-safety (single-threaded model; a per-node lock is a one-line extension).
- Persistence and durability.

-----------------------------------------------------------------------------
LIVE EXTENSIONS (interviewer adds one mid-round)
-----------------------------------------------------------------------------
- "Make the replication factor configurable and add READ-REPAIR." Enabled by the
  preference-list design: N is already a cluster parameter, and because reads
  recompute the preference list, a read that finds the value on a replica but
  missing on the (recovered) primary can write it back. The ring/router do not
  change — read_repair is a thin method over existing primitives.
- (Others they might throw:) a different hash Strategy; weighted nodes (more
  vnodes for bigger boxes); quorum read (R of N must agree).

-----------------------------------------------------------------------------
EVALUATION RUBRIC
-----------------------------------------------------------------------------
- Working demo: main() runs, asserts pass, exit 0.
- Class design & SRP: Clock, Node, HashStrategy, ConsistentHashRing, and the
  ClusterCache router each own exactly one concern.
- Extensibility & OCP: a new hash Strategy or read-repair needs zero ring edits.
- Correctness & edge cases: stable ownership, minimal reshuffle on add_node,
  replica failover when primary is down, TTL expiry, N > cluster size clamp.
- Cleanliness: no dead code, clear names, main() exercises every path.

-----------------------------------------------------------------------------
DESIGN
-----------------------------------------------------------------------------
Entities:
  Clock (interface) / SystemClock / FakeClock  — injectable time source.
  Entry                                         — value + optional expiry time.
  Node                                          — one cache server: in-memory
                                                  map + up/down flag.
  HashStrategy (Strategy) / Sha1Hash            — key/token -> point on the ring.
  ConsistentHashRing                            — sorted token ring with virtual
                                                  nodes; maps key -> preference
                                                  list of DISTINCT physical nodes.
  ClusterCache                                  — the router/facade: get/set/
                                                  delete, replication, failover.

Patterns & why:
  Strategy            — hash function swapped without touching the ring (OCP).
  Dependency Injection — Clock injected so TTL tests are deterministic.
  Facade              — ClusterCache is the single public surface over ring+nodes.
  Consistent hashing  — virtual nodes give near-uniform load and O(K/N) reshuffle
                        when membership changes, instead of O(K) full rehash.

Why virtual nodes: with one token per node, removing a node dumps ALL its keys
onto its single clockwise neighbor (hot spot), and load is lumpy. Spreading each
physical node across many tokens averages the load and splits a departed node's
keys across many survivors — and, crucially, an ADD only steals the arcs
immediately counter-clockwise of the new node's tokens, so most keys stay put.

TIME BUDGET (90 min):
  10 read/clarify + sketch ring + preference-list idea
  15 Clock + Entry + Node (store with TTL, up/down)
  20 HashStrategy + ConsistentHashRing (vnodes, sorted tokens, bisect lookup)
  20 ClusterCache: routing, replication fan-out, read failover
  10 add_node/remove_node minimal-reshuffle wiring
  15 main() demo + asserts + read-repair live extension
=============================================================================
"""

from __future__ import annotations

import bisect
import hashlib
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Optional


# --- Clock (injectable time source) -----------------------------------------

class Clock(ABC):
    @abstractmethod
    def now(self) -> float:
        """Absolute-ish seconds. Only differences matter for TTL."""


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


# --- Node (one cache server) ------------------------------------------------

class Node:
    """A single cache server: an in-memory map plus an up/down flag.

    Knows nothing about the ring or replication — it just stores and serves
    keys and honors TTL against the shared clock. SRP: pure storage.
    """

    def __init__(self, name: str, clock: Clock):
        self.name = name
        self._clock = clock
        self._data: dict[str, Entry] = {}
        self.up = True

    # -- failure simulation --------------------------------------------------

    def bring_down(self) -> None:
        self.up = False

    def bring_up(self) -> None:
        self.up = True

    # -- storage (raises if the node is down, like an unreachable server) -----

    def put(self, key: str, entry: Entry) -> None:
        if not self.up:
            raise NodeDownError(self.name)
        self._data[key] = entry

    def fetch(self, key: str) -> Optional[Entry]:
        if not self.up:
            raise NodeDownError(self.name)
        entry = self._data.get(key)
        if entry is None:
            return None
        if entry.is_expired(self._clock.now()):
            del self._data[key]  # lazy expiry
            return None
        return entry

    def erase(self, key: str) -> None:
        if not self.up:
            raise NodeDownError(self.name)
        self._data.pop(key, None)

    def live_keys(self) -> set[str]:
        """Keys currently present and not expired (for tests/inspection)."""
        now = self._clock.now()
        return {k for k, e in self._data.items() if not e.is_expired(now)}

    def __repr__(self) -> str:
        return f"Node({self.name}, {'up' if self.up else 'DOWN'})"


class NodeDownError(RuntimeError):
    """Raised when an operation targets a node that is marked down."""


# --- Hash strategy (Strategy pattern) ---------------------------------------

class HashStrategy(ABC):
    """Maps a string (a key, or a node's virtual-token label) to a ring point.

    Swapping this changes placement without touching the ring or router (OCP).
    Must be STABLE across runs so ownership is reproducible in tests.
    """

    @abstractmethod
    def hash(self, text: str) -> int: ...


class Sha1Hash(HashStrategy):
    """Stable, well-distributed hash from hashlib. 64-bit ring space."""

    _MASK = (1 << 64) - 1

    def hash(self, text: str) -> int:
        digest = hashlib.sha1(text.encode("utf-8")).digest()
        return int.from_bytes(digest[:8], "big") & self._MASK


# --- Consistent hash ring with virtual nodes --------------------------------

class ConsistentHashRing:
    """A sorted token ring. Each physical node owns `vnodes` tokens.

    lookup(key) walks clockwise to the first token >= hash(key) (wrapping) and
    returns that token's physical node. preference_list(key, n) continues
    clockwise collecting the next N DISTINCT physical nodes — the replica set.
    """

    def __init__(self, hasher: HashStrategy, vnodes: int = 100):
        if vnodes <= 0:
            raise ValueError("vnodes must be positive")
        self._hasher = hasher
        self._vnodes = vnodes
        self._ring: dict[int, str] = {}          # token -> physical node name
        self._sorted_tokens: list[int] = []      # sorted token points
        self._nodes: dict[str, Node] = {}        # name -> Node

    # -- membership ----------------------------------------------------------

    def add_node(self, node: Node) -> None:
        if node.name in self._nodes:
            raise ValueError(f"node {node.name} already in ring")
        self._nodes[node.name] = node
        for token in self._tokens_for(node.name):
            # Collisions in a 64-bit space are astronomically unlikely; guard
            # anyway so two vnodes never silently share a slot.
            if token not in self._ring:
                self._ring[token] = node.name
        self._sorted_tokens = sorted(self._ring)

    def remove_node(self, name: str) -> None:
        if name not in self._nodes:
            raise KeyError(name)
        for token in list(self._ring):
            if self._ring[token] == name:
                del self._ring[token]
        del self._nodes[name]
        self._sorted_tokens = sorted(self._ring)

    def _tokens_for(self, name: str) -> list[int]:
        return [self._hasher.hash(f"{name}#{i}") for i in range(self._vnodes)]

    # -- lookup --------------------------------------------------------------

    def owner(self, key: str) -> str:
        """The primary physical node name for `key` (first token clockwise)."""
        if not self._sorted_tokens:
            raise RuntimeError("ring is empty")
        point = self._hasher.hash(key)
        idx = bisect.bisect_left(self._sorted_tokens, point)
        if idx == len(self._sorted_tokens):
            idx = 0  # wrap around the ring
        token = self._sorted_tokens[idx]
        return self._ring[token]

    def preference_list(self, key: str, n: int) -> list[str]:
        """The primary plus the next N-1 DISTINCT physical nodes clockwise.

        Clamps to the number of physical nodes so N > cluster size is safe.
        """
        if not self._sorted_tokens:
            raise RuntimeError("ring is empty")
        want = min(n, len(self._nodes))
        point = self._hasher.hash(key)
        idx = bisect.bisect_left(self._sorted_tokens, point)
        result: list[str] = []
        count = len(self._sorted_tokens)
        i = idx % count
        # Walk clockwise, collecting distinct physical nodes until we have N.
        for _ in range(count):
            name = self._ring[self._sorted_tokens[i]]
            if name not in result:
                result.append(name)
                if len(result) == want:
                    break
            i = (i + 1) % count
        return result

    def node(self, name: str) -> Node:
        return self._nodes[name]

    def node_names(self) -> list[str]:
        return list(self._nodes)


# --- Cluster cache (router / facade) ----------------------------------------

class ClusterCache:
    """Routes ops to nodes via the ring, replicates writes, fails over reads.

    Facade over (ring + nodes). The replication factor N is a cluster-level
    parameter. Writes fan out to the whole preference list; reads try the
    primary and fall through to the next live replica.
    """

    def __init__(self, hasher: Optional[HashStrategy] = None,
                 replication_factor: int = 2, vnodes: int = 100,
                 clock: Optional[Clock] = None):
        if replication_factor <= 0:
            raise ValueError("replication_factor must be positive")
        self._clock = clock or SystemClock()
        self._ring = ConsistentHashRing(hasher or Sha1Hash(), vnodes=vnodes)
        self._n = replication_factor

    # -- membership (delegates to ring) --------------------------------------

    def add_node(self, name: str) -> Node:
        node = Node(name, self._clock)
        self._ring.add_node(node)
        return node

    def remove_node(self, name: str) -> None:
        self._ring.remove_node(name)

    def node(self, name: str) -> Node:
        return self._ring.node(name)

    def owner_of(self, key: str) -> str:
        return self._ring.owner(key)

    def replicas_of(self, key: str) -> list[str]:
        return self._ring.preference_list(key, self._n)

    # -- data plane ----------------------------------------------------------

    def set(self, key: str, value: Any, ttl: Optional[float] = None) -> int:
        """Write to every live node in the preference list. Returns write count.

        A down replica is skipped (best-effort replication); at least the
        primary or one replica must accept, else the write fails.
        """
        expires_at = None if ttl is None else self._clock.now() + ttl
        entry = Entry(value, expires_at)
        writes = 0
        for name in self._ring.preference_list(key, self._n):
            node = self._ring.node(name)
            if not node.up:
                continue
            node.put(key, entry)
            writes += 1
        if writes == 0:
            raise RuntimeError(f"no live node accepted write for {key!r}")
        return writes

    def get(self, key: str) -> Optional[Any]:
        """Read from the primary; fail over to the next live replica in order."""
        for name in self._ring.preference_list(key, self._n):
            node = self._ring.node(name)
            if not node.up:
                continue
            entry = node.fetch(key)
            if entry is not None:
                return entry.value
        return None

    def delete(self, key: str) -> None:
        """Delete from every live node in the preference list."""
        for name in self._ring.preference_list(key, self._n):
            node = self._ring.node(name)
            if node.up:
                node.erase(key)

    # -- LIVE EXTENSION: read-repair -----------------------------------------

    def get_with_read_repair(self, key: str) -> Optional[Any]:
        """Read with failover; if a stale replica in the preference list is
        missing the value that a later replica has, write it back.

        Uses only existing primitives (preference_list + node.put/fetch); the
        ring is untouched — the OCP-clean extension the interviewer asks for.
        """
        pref = self._ring.preference_list(key, self._n)
        found_value: Optional[Any] = None
        found_entry: Optional[Entry] = None
        missing: list[str] = []
        for name in pref:
            node = self._ring.node(name)
            if not node.up:
                continue
            entry = node.fetch(key)
            if entry is None:
                missing.append(name)
            elif found_entry is None:
                found_entry = entry
                found_value = entry.value
        if found_entry is not None:
            # Repair the live replicas that were missing the value.
            for name in missing:
                node = self._ring.node(name)
                if node.up:
                    node.put(key, found_entry)
        return found_value


# --- Demo -------------------------------------------------------------------

def main() -> None:
    clock = FakeClock(start=1000.0)

    # ---- Build a cluster ---------------------------------------------------
    cache = ClusterCache(replication_factor=2, vnodes=150, clock=clock)
    for name in ("A", "B", "C"):
        cache.add_node(name)

    # ---- Happy path: routed get/set/delete ---------------------------------
    cache.set("user:1", "alice")
    cache.set("user:2", "bob")
    assert cache.get("user:1") == "alice"
    assert cache.get("user:2") == "bob"
    assert cache.get("missing") is None
    cache.delete("user:2")
    assert cache.get("user:2") is None
    print("[ok] routed get/set/delete")

    # ---- Ownership is STABLE and deterministic -----------------------------
    keys = [f"key:{i}" for i in range(2000)]
    for k in keys:
        cache.set(k, k.upper())
    owners_before = {k: cache.owner_of(k) for k in keys}
    # Same key -> same owner on repeat (stable hash, no randomness).
    assert all(cache.owner_of(k) == owners_before[k] for k in keys)
    print("[ok] key ownership stable")

    # ---- Replication: value lands on N distinct physical nodes -------------
    pref = cache.replicas_of("user:1")
    assert len(pref) == 2 and len(set(pref)) == 2   # 2 distinct replicas
    copies = sum(1 for name in pref
                 if cache.node(name).fetch("user:1") is not None)
    assert copies == 2                              # replicated to both
    print("[ok] replication to N distinct nodes")

    # ---- TTL expiry against injected clock (no real sleep) -----------------
    cache.set("session", "tok", ttl=5)
    assert cache.get("session") == "tok"
    clock.advance(4)
    assert cache.get("session") == "tok"
    clock.advance(1)
    assert cache.get("session") is None            # expired lazily on read
    print("[ok] TTL lazy expiry")

    # ---- Add a node: only a MINORITY of keys move (minimal reshuffle) ------
    cache.add_node("D")
    owners_after = {k: cache.owner_of(k) for k in keys}
    moved = sum(1 for k in keys if owners_before[k] != owners_after[k])
    fraction = moved / len(keys)
    # Theory: adding the 4th node should move ~1/4 of keys. Assert it stayed a
    # clear minority (well under half) — most keys keep their owner.
    assert fraction < 0.40, f"too many keys moved: {fraction:.2%}"
    assert 0.10 < fraction, f"suspiciously few keys moved: {fraction:.2%}"
    print(f"[ok] add_node minimal reshuffle ({fraction:.1%} of keys moved)")

    # ---- Downed primary still serves from a replica (failover) -------------
    primary = cache.owner_of("user:1")
    cache.node(primary).bring_down()
    # Primary is unreachable, but a replica in the preference list has the copy.
    assert cache.get("user:1") == "alice"
    print(f"[ok] failover: primary {primary} down, served from replica")
    cache.node(primary).bring_up()

    # ---- LIVE EXTENSION: configurable N already wired + read-repair --------
    # Bring a replica back that missed a write, then read-repair backfills it.
    rr = ClusterCache(replication_factor=3, vnodes=150, clock=clock)
    for name in ("A", "B", "C", "D"):
        rr.add_node(name)
    pref = rr.replicas_of("hot")
    assert len(pref) == 3                            # N is configurable => 3
    # Simulate a replica that missed the write (was down during set).
    laggard = pref[1]
    rr.node(laggard).bring_down()
    rr.set("hot", "value")                           # laggard skipped
    rr.node(laggard).bring_up()
    assert rr.node(laggard).fetch("hot") is None     # still missing the copy
    assert rr.get_with_read_repair("hot") == "value"
    assert rr.node(laggard).fetch("hot") is not None  # read-repair backfilled it
    print("[ok] read-repair live extension")

    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Consistent hashing + virtual nodes is the whole trick: keys map to the first
#   token clockwise, so adding a node only steals the arcs just before its new
#   tokens. Reshuffle is ~K/N, not K — main() asserts a clear minority moves.
# - Virtual nodes (many tokens per physical node) smooth load and split a
#   departed node's keys across many survivors instead of dumping them on one
#   neighbor. More vnodes => tighter balance and smaller reshuffle variance.
# - Replication = "preference list": the primary plus the next N-1 DISTINCT
#   physical nodes clockwise. Recomputing it per-op from the ring means it self-
#   heals across membership changes, and reads fail over down that same list.
# - The hash is a Strategy (hashlib-backed, STABLE) so placement is reproducible
#   and swappable without touching the ring — OCP. Determinism comes from a
#   stable hash + an injected Clock; TTL is tested by advancing FakeClock.
# - SRP throughout: Node = storage, Ring = placement, ClusterCache = routing/
#   replication/failover. Read-repair drops in as a method over existing
#   primitives — the ring never changes, proving the seam holds.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Wikipedia: Consistent hashing — the ring that maps keys to nodes with
#   minimal reshuffle on membership change —
#   https://en.wikipedia.org/wiki/Consistent_hashing
# - Redis docs: Scaling with Redis Cluster — how a real cache shards and
#   replicates keys across nodes —
#   https://redis.io/docs/latest/operate/oss_and_stack/management/scaling/
# =============================================================================
