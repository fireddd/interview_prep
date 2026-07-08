r"""
=============================================================================
Day 8 — Consistent Hashing
=============================================================================

Probed at: Amazon (DynamoDB), Uber, Discord, Databricks, Meta.

When you spread keys across N servers/shards, the naive scheme is
`server = hash(key) % N`. It's perfectly balanced — until N changes. Add or
remove ONE node and the modulus changes, so ALMOST EVERY key remaps to a
different server. In a cache that means a near-total miss storm; in a data
store it means moving nearly all the data. Consistent hashing fixes this: on a
membership change only ~1/N of keys move.

We build a runnable hash RING and MEASURE the fraction of keys that move when a
node is added, then contrast it with modulo-N on the same keys. The theory
(~1/N moves) shows up directly in the measured numbers. In-process; the hashing
math is real, there's no cluster.

-----------------------------------------------------------------------------
WHY MODULO-N IS A TRAP
-----------------------------------------------------------------------------
With 4 nodes, key k lives on `hash(k) % 4`. Go to 5 nodes and it's
`hash(k) % 5` — a completely different arithmetic. For random hashes, roughly
(1 - 1/newN) of keys land somewhere new: ~80% move when going 4->5. That's
catastrophic for a cache (mass misses) and for a datastore (mass rebalancing).

    modulo-4:  k -> hash(k) % 4
    modulo-5:  k -> hash(k) % 5      # almost every key's target changes

-----------------------------------------------------------------------------
THE RING
-----------------------------------------------------------------------------
Map both KEYS and NODES onto the same circular hash space [0, 2^b). A key is
owned by the FIRST node found walking CLOCKWISE from the key's position
(wrapping past the top). Adding a node inserts one new point on the ring; it
only steals the arc between itself and the previous node counter-clockwise.
Everything else keeps its owner. Removing a node hands its single arc to the
next node clockwise. Either way: only ~1/N of keys move.

        (0)───────────────
       /        keyX        \
      nodeB                 nodeA   <- keyX walks CW to nodeA
      |                       |
       \        nodeC        /
        ───────────────────

-----------------------------------------------------------------------------
VIRTUAL NODES (the load-balance fix)
-----------------------------------------------------------------------------
With ONE point per node, arcs are uneven (luck of the hash) and removing a node
dumps its whole arc onto ONE neighbor (a hot spot). Give each physical node
MANY tokens (virtual nodes) scattered around the ring: arcs average out
(smoother load), and a departed node's keys split across MANY survivors instead
of one. More vnodes => tighter balance and lower reshuffle variance, at the
cost of a bigger ring to search.

-----------------------------------------------------------------------------
REBALANCING COST
-----------------------------------------------------------------------------
The point of ~1/N movement is bounded DATA MOVEMENT / cache churn on resize.
When you add the Nth node you migrate about 1/N of the keyspace to it (from its
new neighbors), not the whole dataset. This is why consistent hashing underpins
Dynamo/Cassandra partitioning, Memcached/Redis client sharding, and CDN request
routing.

-----------------------------------------------------------------------------
THE GOTCHA THEY'RE TESTING
-----------------------------------------------------------------------------
"You have a 10-node cache and add an 11th. How many keys move?" Modulo-N: ~91%
(disaster). Consistent hashing: ~1/11 (~9%). If you can't explain WHY the ring
bounds the movement — and why virtual nodes are needed for even load — you
don't understand the primitive that half of distributed storage is built on.
=============================================================================
"""

from __future__ import annotations

import bisect
import hashlib


def _hash(text: str) -> int:
    """Stable 64-bit hash (hashlib, not salted built-in hash) => reproducible."""
    return int.from_bytes(hashlib.sha1(text.encode()).digest()[:8], "big")


# --- Modulo-N placement (the trap we measure against) ------------------------

def modulo_owner(key: str, node_count: int) -> int:
    """`hash(key) % N` — the naive scheme. Returns a node index in [0, N)."""
    return _hash(key) % node_count


def modulo_fraction_moved(keys: list[str], n_before: int, n_after: int) -> float:
    """Fraction of keys whose owner changes when the pool grows n_before->n_after.

    Importable helper — for random hashes this trends toward ~1 - 1/n_after.
    """
    moved = sum(1 for k in keys
                if modulo_owner(k, n_before) != modulo_owner(k, n_after))
    return moved / len(keys)


# --- Consistent-hashing ring with virtual nodes ------------------------------

class HashRing:
    """A consistent-hashing ring. Each physical node owns `vnodes` tokens.

    owner(key): walk clockwise to the first token >= hash(key), wrapping.
    Adding/removing a node moves only the keys in the affected arcs (~1/N).
    """

    def __init__(self, vnodes: int = 100):
        if vnodes <= 0:
            raise ValueError("vnodes must be positive")
        self._vnodes = vnodes
        self._ring: dict[int, str] = {}       # token -> node name
        self._tokens: list[int] = []          # sorted token positions
        self._nodes: set[str] = set()

    def add_node(self, name: str) -> None:
        if name in self._nodes:
            raise ValueError(f"{name} already present")
        self._nodes.add(name)
        for i in range(self._vnodes):
            tok = _hash(f"{name}#{i}")
            self._ring.setdefault(tok, name)  # ignore astronomically-rare clashes
        self._tokens = sorted(self._ring)

    def remove_node(self, name: str) -> None:
        if name not in self._nodes:
            raise KeyError(name)
        self._ring = {t: n for t, n in self._ring.items() if n != name}
        self._nodes.discard(name)
        self._tokens = sorted(self._ring)

    def owner(self, key: str) -> str:
        if not self._tokens:
            raise RuntimeError("empty ring")
        idx = bisect.bisect_left(self._tokens, _hash(key))
        if idx == len(self._tokens):
            idx = 0                            # wrap past the top of the ring
        return self._ring[self._tokens[idx]]

    def owners(self, keys: list[str]) -> dict[str, str]:
        return {k: self.owner(k) for k in keys}

    def node_count(self) -> int:
        return len(self._nodes)


def ring_fraction_moved(keys: list[str], vnodes: int,
                        nodes_before: list[str], added: str) -> float:
    """Build a ring, snapshot owners, add a node, and MEASURE fraction moved.

    Importable helper used by demo + tests. With enough vnodes this lands near
    1/(nodes_before+1) — the theoretical target.
    """
    ring = HashRing(vnodes=vnodes)
    for n in nodes_before:
        ring.add_node(n)
    before = ring.owners(keys)
    ring.add_node(added)
    after = ring.owners(keys)
    moved = sum(1 for k in keys if before[k] != after[k])
    return moved / len(keys)


# --- Demos -------------------------------------------------------------------

def demo_modulo_is_catastrophic() -> None:
    """Growing 4 -> 5 nodes under modulo-N remaps the vast majority of keys."""
    keys = [f"key:{i}" for i in range(20_000)]
    frac = modulo_fraction_moved(keys, n_before=4, n_after=5)
    print(f"  modulo-N: growing 4 -> 5 nodes moved {frac:.1%} of keys")
    # Theory: ~1 - 1/5 = 80% move. Assert it's a catastrophe (well over half).
    assert frac > 0.70, frac
    print("[ok] modulo-N remaps ~80% of keys on a single resize (disaster)")


def demo_ring_moves_one_over_n() -> None:
    """Adding the 5th node to a 4-node RING moves only ~1/5 of keys."""
    keys = [f"key:{i}" for i in range(20_000)]
    frac = ring_fraction_moved(
        keys, vnodes=200, nodes_before=["A", "B", "C", "D"], added="E")
    print(f"  ring: adding 5th node moved {frac:.1%} of keys (target ~{1/5:.1%})")
    # Should be close to 1/5 = 20%; allow a band for hash variance.
    assert 0.12 < frac < 0.28, frac
    print("[ok] consistent hashing moves ~1/N of keys on add (bounded churn)")


def demo_ring_beats_modulo_head_to_head() -> None:
    """On the SAME keys and resize, the ring moves far fewer keys than modulo."""
    keys = [f"user:{i}" for i in range(20_000)]
    modulo = modulo_fraction_moved(keys, 10, 11)     # 10 -> 11 nodes
    ring = ring_fraction_moved(
        keys, vnodes=200,
        nodes_before=[f"n{i}" for i in range(10)], added="n10")
    print(f"  10 -> 11 nodes | modulo moved {modulo:.1%} | ring moved {ring:.1%}")
    assert modulo > 0.80                              # ~91% under modulo
    assert ring < 0.15                                # ~1/11 under the ring
    assert ring < modulo / 4                          # ring is dramatically better
    print("[ok] ring beats modulo by a wide margin on the same resize")


def demo_vnodes_smooth_load() -> None:
    """More virtual nodes => more even key distribution across physical nodes."""
    keys = [f"key:{i}" for i in range(30_000)]

    def imbalance(vnodes: int) -> float:
        ring = HashRing(vnodes=vnodes)
        for n in ("A", "B", "C"):
            ring.add_node(n)
        counts: dict[str, int] = {}
        for k in keys:
            o = ring.owner(k)
            counts[o] = counts.get(o, 0) + 1
        # Imbalance = (max share - min share) / ideal share. Lower is better.
        ideal = len(keys) / len(counts)
        return (max(counts.values()) - min(counts.values())) / ideal

    few = imbalance(vnodes=1)          # one token per node: lumpy
    many = imbalance(vnodes=300)       # many tokens: smooth
    print(f"  imbalance with 1 vnode/node:   {few:.2f}")
    print(f"  imbalance with 300 vnodes/node:{many:.2f}")
    assert many < few                  # more vnodes => flatter load
    print("[ok] virtual nodes smooth the load (imbalance shrinks as vnodes grow)")


def demo_removal_reassigns_to_survivors() -> None:
    """Removing a node reassigns ONLY its keys; untouched keys keep their owner."""
    keys = [f"key:{i}" for i in range(20_000)]
    ring = HashRing(vnodes=200)
    for n in ("A", "B", "C", "D"):
        ring.add_node(n)
    before = ring.owners(keys)
    ring.remove_node("C")
    after = ring.owners(keys)

    # Only keys that were on C should have moved; every other key is stable.
    moved_keys = [k for k in keys if before[k] != after[k]]
    assert all(before[k] == "C" for k in moved_keys)         # only C's keys move
    assert all(after[k] != "C" for k in keys)                # C is gone
    frac = len(moved_keys) / len(keys)
    print(f"  removing C moved {frac:.1%} of keys — and ONLY keys that were on C")
    assert 0.15 < frac < 0.35                                # ~1/4 lived on C
    print("[ok] removal reassigns only the departed node's keys to survivors")


def main() -> None:
    print("=== Day 8: Consistent hashing — the ring vs modulo-N ===\n")
    demo_modulo_is_catastrophic();           print()
    demo_ring_moves_one_over_n();            print()
    demo_ring_beats_modulo_head_to_head();   print()
    demo_vnodes_smooth_load();               print()
    demo_removal_reassigns_to_survivors()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - `hash(key) % N` is balanced but brittle: change N and ~(1 - 1/N) of keys
#   remap. Growing 10 -> 11 nodes moves ~91% of keys — a cache miss-storm and a
#   data-migration nightmare. The demo measures it.
# - Consistent hashing maps keys AND nodes onto a ring; a key is owned by the
#   first node clockwise. Adding/removing a node only touches its adjacent arc,
#   so only ~1/N of keys move — bounded churn. The demo lands near 1/N.
# - Virtual nodes (many tokens per physical node) are what make load EVEN and
#   keep a removed node's keys from dumping onto a single neighbor. More vnodes
#   => flatter distribution and lower reshuffle variance; the demo shows
#   imbalance shrinking as vnodes grow.
# - Rebalancing cost is proportional to 1/N of the keyspace, not the whole
#   dataset — that's the property that makes online resizing affordable.
# - Use a STABLE hash (hashlib), never Python's salted built-in hash(), or the
#   ring layout changes every process and ownership becomes non-reproducible.
# - This is the primitive under Dynamo/Cassandra partitioning, Memcached/Redis
#   client sharding, and CDN/request routing. Know it cold.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - David Karger et al., "Consistent Hashing and Random Trees" (1997, STOC) —
#   the ring + hashing construction where only ~1/N keys move on a membership
#   change —
#   https://www.cs.princeton.edu/courses/archive/fall09/cos518/papers/chash.pdf
# - Giuseppe DeCandia et al., "Dynamo: Amazon's Highly Available Key-value
#   Store" (2007, ACM SOSP) — consistent hashing with virtual nodes, sloppy
#   quorums, hinted handoff, in production —
#   https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf
# =============================================================================
