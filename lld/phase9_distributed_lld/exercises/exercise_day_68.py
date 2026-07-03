"""
Machine Coding Exercise — Day 68: Distributed Cache with Consistent Hashing
Time limit: 90 minutes

Asked (in various forms) at: Databricks, Uber, Discord.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Simulate a sharded, replicated in-memory cache IN ONE PROCESS (no real network,
no external libs). A cluster of Node objects stores string keys. A consistent-
hashing ring with VIRTUAL NODES maps each key to an owning node. Writes are
replicated to the next N distinct physical nodes clockwise (the preference
list); reads hit the primary and fail over to a replica if the primary is down.
Values carry a per-key TTL against an injected clock.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. Node: an in-memory store with an up/down flag; honors TTL on read (lazy).
2. ConsistentHashRing with `vnodes` tokens per physical node; owner(key) walks
   clockwise to the first token >= hash(key) (wrapping). Use hashlib for a
   STABLE hash so ownership is reproducible.
3. preference_list(key, n): primary + next N-1 DISTINCT physical nodes clockwise
   (clamped to cluster size).
4. ClusterCache router: set (replicate to the preference list), get (primary
   with failover to a live replica), delete (all replicas).
5. add_node / remove_node that move only a minority of keys (minimal reshuffle).
6. Per-key TTL evaluated against an INJECTED clock — no real sleep.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
In-memory simulation only, Python 3 stdlib only (hashlib, bisect), deterministic
(inject the clock; stable hash), no input(), no wall-clock sleep in tests.

-----------------------------------------------------------------------------
EXTENSION (attempt after the core works)
-----------------------------------------------------------------------------
Add READ-REPAIR: a read that finds the value on a later replica but missing on
an earlier live replica writes it back — WITHOUT changing the ring. Prove the
preference-list seam holds.

-----------------------------------------------------------------------------
RUBRIC
-----------------------------------------------------------------------------
Working demo | class design & SRP (Node / Ring / Router separate) | extensibility
& OCP (swap hash Strategy, add read-repair with zero ring edits) | correctness &
edge cases (stable ownership, minimal reshuffle, failover, TTL, N > cluster size)
| cleanliness (no dead code).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why use VIRTUAL NODES instead of one token per physical node?
Q2. When you add a node to the ring, which keys move — and roughly how many?
Q3. Why must the ring hash come from hashlib (stable) rather than Python's
    built-in hash() of a str?
Q4. What is a "preference list" and how does it give you both replication and
    read failover from the same structure?
Q5. Why does read-repair NOT require any change to the ConsistentHashRing class?

--- ANSWERS ---
A1. One token per node makes load lumpy and, on removal, dumps ALL of a node's
    keys onto its single clockwise neighbor (a hot spot). Many virtual tokens
    per node average the load and split a departed node's keys across many
    survivors; they also bound reshuffle when membership changes.
A2. Only the keys whose hash falls in the arcs immediately counter-clockwise of
    the NEW node's tokens — those get stolen from the previous owners. Roughly
    K/(new node count) of all keys, i.e. a minority; everyone else stays put.
A3. Python's built-in hash() of a str is salted per process (PYTHONHASHSEED), so
    ring layout and ownership would change every run — non-deterministic and
    untestable. hashlib.sha1 is stable across runs and processes.
A4. The preference list is the primary plus the next N-1 distinct physical nodes
    clockwise. Writing to the whole list gives N-way replication; reading down
    the list and skipping down nodes gives failover — one structure, both jobs.
A5. Read-repair is built entirely from existing primitives: preference_list to
    find the replicas, node.fetch to detect a miss, node.put to backfill. The
    ring's job (placement) is unchanged, so it is closed for modification — the
    repair logic lives in the router. Open/Closed Principle.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

import bisect
import hashlib
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Optional


class Clock(ABC):
    @abstractmethod
    def now(self) -> float: ...


class FakeClock(Clock):
    def __init__(self, start: float = 0.0):
        # TODO(you): store the start time
        raise NotImplementedError

    def now(self) -> float:
        # TODO(you): return current fake time
        raise NotImplementedError

    def advance(self, seconds: float) -> None:
        # TODO(you): move fake time forward
        raise NotImplementedError


class Node:
    def __init__(self, name: str, clock: Clock):
        # TODO(you): name, clock, in-memory map, up flag
        raise NotImplementedError

    def put(self, key: str, value: Any, expires_at: Optional[float]) -> None:
        # TODO(you): raise if down; store value + expiry
        raise NotImplementedError

    def fetch(self, key: str) -> Optional[Any]:
        # TODO(you): raise if down; lazy-expire; return value or None
        raise NotImplementedError

    def erase(self, key: str) -> None:
        raise NotImplementedError


class ConsistentHashRing:
    def __init__(self, vnodes: int = 100):
        # TODO(you): token->name map, sorted tokens, name->Node, vnodes
        raise NotImplementedError

    def add_node(self, node: Node) -> None:
        # TODO(you): add vnodes tokens (hashlib), resort
        raise NotImplementedError

    def remove_node(self, name: str) -> None:
        raise NotImplementedError

    def owner(self, key: str) -> str:
        # TODO(you): first token clockwise >= hash(key), wrapping
        raise NotImplementedError

    def preference_list(self, key: str, n: int) -> list[str]:
        # TODO(you): next N distinct physical nodes clockwise (clamped)
        raise NotImplementedError


class ClusterCache:
    def __init__(self, replication_factor: int = 2, vnodes: int = 100,
                 clock: Optional[Clock] = None):
        raise NotImplementedError

    def add_node(self, name: str) -> Node:
        raise NotImplementedError

    def set(self, key: str, value: Any, ttl: Optional[float] = None) -> int:
        raise NotImplementedError

    def get(self, key: str) -> Optional[Any]:
        raise NotImplementedError

    def delete(self, key: str) -> None:
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefFakeClock(Clock):
    def __init__(self, start: float = 0.0):
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


@dataclass
class _Entry:
    value: Any
    expires_at: Optional[float] = None

    def is_expired(self, now: float) -> bool:
        return self.expires_at is not None and now >= self.expires_at


def _ring_hash(text: str) -> int:
    digest = hashlib.sha1(text.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


class _RefNode:
    def __init__(self, name: str, clock: Clock):
        self.name = name
        self._clock = clock
        self._data: dict[str, _Entry] = {}
        self.up = True

    def bring_down(self) -> None:
        self.up = False

    def bring_up(self) -> None:
        self.up = True

    def put(self, key, entry: _Entry) -> None:
        if not self.up:
            raise RuntimeError(f"{self.name} down")
        self._data[key] = entry

    def fetch(self, key) -> Optional[_Entry]:
        if not self.up:
            raise RuntimeError(f"{self.name} down")
        e = self._data.get(key)
        if e is None:
            return None
        if e.is_expired(self._clock.now()):
            del self._data[key]
            return None
        return e

    def erase(self, key) -> None:
        if not self.up:
            raise RuntimeError(f"{self.name} down")
        self._data.pop(key, None)


class _RefRing:
    def __init__(self, vnodes: int = 100):
        self._vnodes = vnodes
        self._ring: dict[int, str] = {}
        self._tokens: list[int] = []
        self._nodes: dict[str, _RefNode] = {}

    def add_node(self, node: _RefNode) -> None:
        self._nodes[node.name] = node
        for i in range(self._vnodes):
            tok = _ring_hash(f"{node.name}#{i}")
            self._ring.setdefault(tok, node.name)
        self._tokens = sorted(self._ring)

    def remove_node(self, name: str) -> None:
        for tok in [t for t, n in self._ring.items() if n == name]:
            del self._ring[tok]
        self._nodes.pop(name, None)
        self._tokens = sorted(self._ring)

    def owner(self, key: str) -> str:
        idx = bisect.bisect_left(self._tokens, _ring_hash(key))
        if idx == len(self._tokens):
            idx = 0
        return self._ring[self._tokens[idx]]

    def preference_list(self, key: str, n: int) -> list[str]:
        want = min(n, len(self._nodes))
        idx = bisect.bisect_left(self._tokens, _ring_hash(key))
        count = len(self._tokens)
        i = idx % count
        out: list[str] = []
        for _ in range(count):
            name = self._ring[self._tokens[i]]
            if name not in out:
                out.append(name)
                if len(out) == want:
                    break
            i = (i + 1) % count
        return out

    def node(self, name: str) -> _RefNode:
        return self._nodes[name]

    def names(self) -> list[str]:
        return list(self._nodes)


class _RefCluster:
    def __init__(self, replication_factor=2, vnodes=100, clock=None):
        self._clock = clock or _RefFakeClock()
        self._ring = _RefRing(vnodes=vnodes)
        self._n = replication_factor

    def add_node(self, name: str) -> _RefNode:
        node = _RefNode(name, self._clock)
        self._ring.add_node(node)
        return node

    def remove_node(self, name: str) -> None:
        self._ring.remove_node(name)

    def node(self, name: str) -> _RefNode:
        return self._ring.node(name)

    def owner_of(self, key: str) -> str:
        return self._ring.owner(key)

    def replicas_of(self, key: str) -> list[str]:
        return self._ring.preference_list(key, self._n)

    def set(self, key, value, ttl=None) -> int:
        exp = None if ttl is None else self._clock.now() + ttl
        entry = _Entry(value, exp)
        writes = 0
        for name in self._ring.preference_list(key, self._n):
            node = self._ring.node(name)
            if not node.up:
                continue
            node.put(key, entry)
            writes += 1
        if writes == 0:
            raise RuntimeError(f"no live node for {key!r}")
        return writes

    def get(self, key):
        for name in self._ring.preference_list(key, self._n):
            node = self._ring.node(name)
            if not node.up:
                continue
            e = node.fetch(key)
            if e is not None:
                return e.value
        return None

    def delete(self, key) -> None:
        for name in self._ring.preference_list(key, self._n):
            node = self._ring.node(name)
            if node.up:
                node.erase(key)

    # EXTENSION: read-repair (router-only; ring untouched)
    def get_with_read_repair(self, key):
        pref = self._ring.preference_list(key, self._n)
        found: Optional[_Entry] = None
        missing: list[str] = []
        for name in pref:
            node = self._ring.node(name)
            if not node.up:
                continue
            e = node.fetch(key)
            if e is None:
                missing.append(name)
            elif found is None:
                found = e
        if found is not None:
            for name in missing:
                node = self._ring.node(name)
                if node.up:
                    node.put(key, found)
        return found.value if found is not None else None


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    clock = _RefFakeClock(1000.0)

    cache = _RefCluster(replication_factor=2, vnodes=150, clock=clock)
    for name in ("A", "B", "C"):
        cache.add_node(name)

    # routed get/set/delete
    cache.set("user:1", "alice")
    assert cache.get("user:1") == "alice"
    assert cache.get("missing") is None
    cache.set("user:2", "bob")
    cache.delete("user:2")
    assert cache.get("user:2") is None

    # stable ownership (same key -> same owner)
    keys = [f"key:{i}" for i in range(2000)]
    for k in keys:
        cache.set(k, k.upper())
    owners_before = {k: cache.owner_of(k) for k in keys}
    assert all(cache.owner_of(k) == owners_before[k] for k in keys)

    # replication to N distinct nodes
    pref = cache.replicas_of("user:1")
    assert len(pref) == 2 and len(set(pref)) == 2
    copies = sum(1 for n in pref if cache.node(n).fetch("user:1") is not None)
    assert copies == 2

    # TTL against injected clock (no sleep)
    cache.set("s", "tok", ttl=5)
    clock.advance(4)
    assert cache.get("s") == "tok"
    clock.advance(1)
    assert cache.get("s") is None

    # add_node -> only a minority of keys move
    cache.add_node("D")
    owners_after = {k: cache.owner_of(k) for k in keys}
    moved = sum(1 for k in keys if owners_before[k] != owners_after[k])
    frac = moved / len(keys)
    assert 0.10 < frac < 0.40, f"reshuffle out of range: {frac:.2%}"

    # failover: downed primary served from replica
    primary = cache.owner_of("user:1")
    cache.node(primary).bring_down()
    assert cache.get("user:1") == "alice"
    cache.node(primary).bring_up()

    # N > cluster size is clamped
    small = _RefCluster(replication_factor=9, vnodes=50, clock=clock)
    small.add_node("X"); small.add_node("Y")
    assert len(small.replicas_of("anything")) == 2

    # EXTENSION: read-repair backfills a laggard replica
    rr = _RefCluster(replication_factor=3, vnodes=150, clock=clock)
    for name in ("A", "B", "C", "D"):
        rr.add_node(name)
    pref = rr.replicas_of("hot")
    assert len(pref) == 3
    laggard = pref[1]
    rr.node(laggard).bring_down()
    rr.set("hot", "value")
    rr.node(laggard).bring_up()
    assert rr.node(laggard).fetch("hot") is None
    assert rr.get_with_read_repair("hot") == "value"
    assert rr.node(laggard).fetch("hot") is not None


if __name__ == "__main__":
    tests()
    print("All tests passed.")
