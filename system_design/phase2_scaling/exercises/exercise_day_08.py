"""
Exercise — Day 8: Consistent Hashing

Asked (in various forms) at: Amazon, Uber, Discord, Databricks.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build a consistent-hashing ring with virtual nodes and PROVE the property that
makes it valuable: adding a node moves only ~1/N of keys, versus modulo-N which
moves almost everything. Measure both on the same keys.

-----------------------------------------------------------------------------
TASK
-----------------------------------------------------------------------------
1. Ring(vnodes): add_node/remove_node place `vnodes` tokens per node using a
   STABLE hash (hashlib). owner(key) walks clockwise to the first token
   >= hash(key), wrapping past the top.
2. modulo_owner(key, n): the naive `hash(key) % n` for comparison.
3. Measure the fraction of keys that move when you grow the pool by one node,
   under both schemes. Ring should be ~1/N; modulo should be ~(1 - 1/N).

-----------------------------------------------------------------------------
EXTENSION
-----------------------------------------------------------------------------
Show that MORE vnodes give a flatter key distribution across physical nodes
(smaller max-min spread).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Under `hash(key) % N`, roughly what fraction of keys remap when N goes from
    10 to 11, and why is that a disaster for a cache?
Q2. On the ring, which keys move when you add a node?
Q3. What problem do virtual nodes solve that a one-token-per-node ring has?
Q4. Why must the ring hash be hashlib-based, not Python's built-in hash()?
Q5. When you REMOVE a node from the ring, where do its keys go?

--- ANSWERS ---
A1. About 1 - 1/11 ~ 91% of keys change owner, because the modulus itself
    changes so the arithmetic maps almost every key somewhere new. For a cache
    that's a near-total miss storm; for a store it's near-total data movement.
A2. Only keys whose hash falls in the arc between the new node's token(s) and
    the previous token counter-clockwise — those are stolen from the node that
    used to own that arc. Everything else keeps its owner. ~1/N of keys.
A3. Even load and even reshuffle. One token per node makes arcs uneven (lumpy
    load) and, on removal, dumps a whole node's keys onto ONE neighbor. Many
    tokens per node average the arcs and split a departed node across survivors.
A4. Python's built-in hash() of a str is salted per process (PYTHONHASHSEED), so
    the ring layout and ownership would differ every run — non-deterministic and
    untestable. hashlib.sha1 is stable across runs and machines.
A5. To the next node clockwise from each of its tokens — its arcs are absorbed
    by its neighbors, and (with vnodes) spread across many survivors, not one.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

import bisect
import hashlib


def stable_hash(text: str) -> int:
    return int.from_bytes(hashlib.sha1(text.encode()).digest()[:8], "big")


class Ring:
    def __init__(self, vnodes: int = 100):
        # TODO(you): token->name map, sorted tokens, node set, vnodes
        raise NotImplementedError

    def add_node(self, name: str) -> None:
        # TODO(you): add vnodes tokens hash(f"{name}#{i}"); resort
        raise NotImplementedError

    def remove_node(self, name: str) -> None:
        raise NotImplementedError

    def owner(self, key: str) -> str:
        # TODO(you): first token clockwise >= hash(key), wrapping
        raise NotImplementedError


def modulo_owner(key: str, n: int) -> int:
    # TODO(you): naive hash(key) % n
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefRing:
    def __init__(self, vnodes: int = 100):
        self._vnodes = vnodes
        self._ring: dict[int, str] = {}
        self._tokens: list[int] = []
        self._nodes: set[str] = set()

    def add_node(self, name: str) -> None:
        self._nodes.add(name)
        for i in range(self._vnodes):
            self._ring.setdefault(stable_hash(f"{name}#{i}"), name)
        self._tokens = sorted(self._ring)

    def remove_node(self, name: str) -> None:
        self._ring = {t: n for t, n in self._ring.items() if n != name}
        self._nodes.discard(name)
        self._tokens = sorted(self._ring)

    def owner(self, key: str) -> str:
        idx = bisect.bisect_left(self._tokens, stable_hash(key))
        if idx == len(self._tokens):
            idx = 0
        return self._ring[self._tokens[idx]]


def _ref_modulo_owner(key: str, n: int) -> int:
    return stable_hash(key) % n


def _fraction_moved_ring(keys, vnodes, before_nodes, added):
    ring = _RefRing(vnodes=vnodes)
    for n in before_nodes:
        ring.add_node(n)
    before = {k: ring.owner(k) for k in keys}
    ring.add_node(added)
    after = {k: ring.owner(k) for k in keys}
    return sum(1 for k in keys if before[k] != after[k]) / len(keys)


def _fraction_moved_modulo(keys, n_before, n_after):
    return sum(1 for k in keys
               if _ref_modulo_owner(k, n_before) != _ref_modulo_owner(k, n_after)
               ) / len(keys)


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    keys = [f"key:{i}" for i in range(20_000)]

    # Ownership is stable and deterministic.
    ring = _RefRing(vnodes=150)
    for n in ("A", "B", "C"):
        ring.add_node(n)
    owners = {k: ring.owner(k) for k in keys}
    assert all(ring.owner(k) == owners[k] for k in keys)   # reproducible

    # Ring: adding the 11th node to 10 moves ~1/11 (~9%).
    ring_frac = _fraction_moved_ring(
        keys, vnodes=200, before_nodes=[f"n{i}" for i in range(10)], added="n10")
    assert 0.05 < ring_frac < 0.15, ring_frac

    # Modulo: same resize moves ~91%.
    mod_frac = _fraction_moved_modulo(keys, 10, 11)
    assert mod_frac > 0.85, mod_frac

    # Ring is dramatically better than modulo on the identical resize.
    assert ring_frac < mod_frac / 4

    # Removal reassigns ONLY the departed node's keys.
    ring2 = _RefRing(vnodes=200)
    for n in ("A", "B", "C", "D"):
        ring2.add_node(n)
    before = {k: ring2.owner(k) for k in keys}
    ring2.remove_node("B")
    after = {k: ring2.owner(k) for k in keys}
    moved = [k for k in keys if before[k] != after[k]]
    assert all(before[k] == "B" for k in moved)            # only B's keys moved
    assert all(after[k] != "B" for k in keys)              # B is gone

    # EXTENSION: more vnodes => flatter distribution.
    def spread(vnodes):
        r = _RefRing(vnodes=vnodes)
        for n in ("A", "B", "C"):
            r.add_node(n)
        counts: dict[str, int] = {}
        for k in keys:
            counts[r.owner(k)] = counts.get(r.owner(k), 0) + 1
        return max(counts.values()) - min(counts.values())
    assert spread(400) < spread(1), (spread(1), spread(400))


if __name__ == "__main__":
    tests()
    print("All tests passed.")
