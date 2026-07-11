"""
=============================================================================
Day 24c — The Skip List (the ordered structure inside a Redis Sorted Set)
=============================================================================

Probed at: Uber, Discord, Stripe, Amazon — anywhere a leaderboard, a priority
queue, or a "top-N by score" shows up, and the follow-up is "what's the data
structure, and why not a balanced tree?"

Day 24 said a Redis ZSET (leaderboard, rate window, priority queue) is backed by
a SKIP LIST. This file builds one. A skip list is an ORDERED map that gives
O(log n) EXPECTED search / insert / delete AND cheap in-order RANGE scans — the
two things a leaderboard needs (rank a member by score, then read a contiguous
slice, `ZRANGEBYSCORE`) — without the rotations and rebalancing of a red-black
or AVL tree.

The idea in one line: take an ordered linked list (which is O(n) to search) and
add EXPRESS LANES on top of it. Level 0 links every node in order. Level 1 links
roughly every 2nd node, level 2 roughly every 4th, and so on — each higher level
is a sparser fast lane. To search, you start at the top-left, sprint right along
a high lane until the next node would overshoot the target, then drop down a
level and repeat. You skip over huge spans in a few hops, so search is O(log n).

     L3:  HEAD ------------------------------> 25 -------------------> NIL
     L2:  HEAD ----------> 9 ----------------> 25 ----------> 41 ----> NIL
     L1:  HEAD ----> 6 --> 9 ------> 17 ------> 25 --> 30 --> 41 ----> NIL
     L0:  HEAD 3 -> 6 --> 9 -> 12 -> 17 -> 21 -> 25 -> 30 -> 41 -> 55  NIL

The magic (and the catch): a node's height is chosen by COIN FLIPS at insert
time — keep flipping heads, keep adding a level (p = 0.5). No global rebalance
ever runs; the level distribution is geometric ON AVERAGE, which is what makes
the bounds EXPECTED, not worst-case. That randomization is exactly why Redis and
LevelDB's memtable like it: inserts are local (just splice pointers at each
level), which is far simpler to make concurrent/lock-friendly than tree
rotations that touch a whole subtree.

This is a CLEARLY-LABELED IN-PROCESS DATA-STRUCTURE BUILD. No network, no Redis.
We implement `SkipList` (search / insert / delete / range) ordered by
(score, member) like a ZSET, and check every claim against a sorted-list oracle.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
a) NODES AND FORWARD POINTERS. Each node stores its key and a `forward` list:
   forward[i] is the next node AT LEVEL i. A tall node appears in several lanes;
   a short node only in level 0. A HEAD sentinel of max height anchors every lane.

b) SEARCH. Start at the head, at the highest level. While the next node at this
   level exists and is < target, move right. When it would overshoot, drop down
   one level and continue. At level 0 the next node is either the target or where
   it would go. O(log n) expected because each lane roughly halves the span.

c) INSERT. Do the search, but REMEMBER the last node visited at each level (the
   `update` array — the predecessors that must point at the newcomer). Flip coins
   for the new node's height; splice it into levels 0..height by rewiring
   forward pointers, exactly like a linked-list insert but at each level.

d) DELETE. Same predecessor search, then unlink the node at every level it
   appears in. No rebalancing — just pointer splices.

e) RANGE (`ZRANGEBYSCORE`). Walk level 0 from the first node >= lo until you pass
   hi. This is the payoff over a hash table: the bottom lane IS a sorted linked
   list, so a range scan is a straight walk — O(log n) to find the start, then
   O(result size). A hash map has no order, so it can't do this at all.

-----------------------------------------------------------------------------
2. WHEN TO USE / WHEN NOT (what to reach for instead)
-----------------------------------------------------------------------------
USE a skip list (or an ordered structure) when you need BOTH ordered access
(rank, range, min/max, "next larger") AND dynamic insert/delete: leaderboards,
priority queues, rate-limit sliding windows, an LSM memtable, an ordered index.

Do NOT use it when:
  - You only ever do point lookups by exact key -> a HASH TABLE is O(1), simpler,
    smaller. Order is the only reason to pay log n.
  - You need HARD worst-case guarantees (e.g. real-time / adversarial input) ->
    a balanced BST (red-black / AVL / B-tree) gives O(log n) WORST case; a skip
    list's bound is only expected, and a pathological run of coin flips (or an
    attacker who controls the RNG seed) can degrade it.
  - Data is on disk, not in RAM -> a B+ TREE, whose fat nodes match a disk page
    and minimize seeks, wins. Skip lists are a RAM structure (pointer-chasing).

-----------------------------------------------------------------------------
3. WHAT TO MONITOR / THE 3AM ANGLE
-----------------------------------------------------------------------------
For a ZSET the real operational risk isn't the skip list's math — it's SIZE. A
huge ZSET makes `ZRANGE ... WITHSCORES` return a massive reply that the single
Redis thread must serialize, stalling every other command (the Day 24 pathology:
one slow command stalls everybody). Watch member count per key and the reply
size of range commands; page on a `O(N)`-reply command over a big key, and
prefer `ZRANGEBYSCORE ... LIMIT offset count` to bound the slice.

-----------------------------------------------------------------------------
4. THE MISCONCEPTION TO CORRECT
-----------------------------------------------------------------------------
"Skip lists are O(log n)." — Only in EXPECTATION. Heights come from coin flips,
so the guarantee is probabilistic: the *average* case is O(log n) with
exponentially unlikely bad cases, unlike a balanced tree's *worst-case* O(log n).
In practice this is fine (and simpler to make concurrent), which is why Redis
chose it — but say "expected O(log n)," not "O(log n)," or a sharp interviewer
will catch it.
=============================================================================
"""

from __future__ import annotations

import random
from typing import List, Optional, Tuple

# A ZSET key is ordered by (score, member) so ties on score break by member —
# exactly Redis's ordering. We store that tuple as the node's key.
Key = Tuple[float, str]

MAX_LEVEL = 16          # supports ~2^16 elements before the top lane saturates
P = 0.5                 # coin-flip probability of promoting to the next level


class _Node:
    __slots__ = ("key", "forward")

    def __init__(self, key: Optional[Key], level: int):
        self.key = key
        self.forward: List[Optional["_Node"]] = [None] * (level + 1)


class SkipList:
    """An ordered set of (score, member) keys with O(log n) expected search /
    insert / delete and O(log n + result) range scans. Mirrors a Redis ZSET."""

    def __init__(self, seed: int = 0):
        self.head = _Node(None, MAX_LEVEL)   # sentinel, taller than any node
        self.level = 0                        # current highest occupied level
        self.rng = random.Random(seed)
        self.size = 0

    def _random_level(self) -> int:
        lvl = 0
        while lvl < MAX_LEVEL and self.rng.random() < P:
            lvl += 1
        return lvl

    def _predecessors(self, key: Key) -> List[Optional[_Node]]:
        """For each level, the last node whose key < `key` — the nodes that must
        be rewired around an insert/delete at `key`."""
        update: List[Optional[_Node]] = [None] * (MAX_LEVEL + 1)
        x = self.head
        for i in range(self.level, -1, -1):
            while x.forward[i] is not None and x.forward[i].key < key:
                x = x.forward[i]
            update[i] = x
        return update

    def search(self, key: Key) -> bool:
        x = self.head
        for i in range(self.level, -1, -1):
            while x.forward[i] is not None and x.forward[i].key < key:
                x = x.forward[i]           # sprint along this lane
        x = x.forward[0]                   # drop to level 0, one step past
        return x is not None and x.key == key

    def insert(self, score: float, member: str) -> None:
        key = (score, member)
        update = self._predecessors(key)
        nxt = update[0].forward[0]
        if nxt is not None and nxt.key == key:
            return                          # already present (set semantics)

        lvl = self._random_level()
        if lvl > self.level:                # newcomer is taller than everything:
            for i in range(self.level + 1, lvl + 1):
                update[i] = self.head       # its new top lanes start at the head
            self.level = lvl

        node = _Node(key, lvl)
        for i in range(lvl + 1):            # splice into each of its levels
            node.forward[i] = update[i].forward[i]
            update[i].forward[i] = node
        self.size += 1

    def delete(self, score: float, member: str) -> bool:
        key = (score, member)
        update = self._predecessors(key)
        x = update[0].forward[0]
        if x is None or x.key != key:
            return False
        for i in range(self.level + 1):     # unlink at every level it appears in
            if update[i].forward[i] is x:
                update[i].forward[i] = x.forward[i]
        while self.level > 0 and self.head.forward[self.level] is None:
            self.level -= 1                 # shrink empty top lanes
        self.size -= 1
        return True

    def range_by_score(self, lo: float, hi: float) -> List[Key]:
        """ZRANGEBYSCORE: all keys with lo <= score <= hi, in order. O(log n) to
        find the start, then a straight walk along level 0."""
        x = self.head
        for i in range(self.level, -1, -1):
            while x.forward[i] is not None and x.forward[i].key[0] < lo:
                x = x.forward[i]
        x = x.forward[0]
        out: List[Key] = []
        while x is not None and x.key[0] <= hi:
            out.append(x.key)
            x = x.forward[0]
        return out

    def to_sorted_list(self) -> List[Key]:
        out, x = [], self.head.forward[0]
        while x is not None:
            out.append(x.key)
            x = x.forward[0]
        return out

    def _level_histogram(self) -> List[int]:
        """Count nodes reaching >= each level (to show the geometric decay)."""
        hist = [0] * (MAX_LEVEL + 1)
        x = self.head.forward[0]
        while x is not None:
            for i in range(len(x.forward)):
                hist[i] += 1
            x = x.forward[0]
        return hist


# --- demos: check every claim against a sorted-list oracle -------------------

def demo_matches_sorted_oracle() -> None:
    # Insert/delete a random workload; membership and order must match a plain
    # sorted set at every step.
    sl = SkipList(seed=1)
    oracle = set()
    rng = random.Random(42)
    for _ in range(500):
        score = rng.randint(0, 200)
        member = f"m{rng.randint(0, 99)}"
        key = (float(score), member)
        if rng.random() < 0.7:
            sl.insert(score, member); oracle.add(key)
        elif oracle:
            k = next(iter(oracle))
            sl.delete(k[0], k[1]); oracle.discard(k)

    assert sl.to_sorted_list() == sorted(oracle)      # same elements, in order
    assert sl.size == len(oracle)
    for k in list(oracle)[:20]:
        assert sl.search(k) is True                   # every member found
    assert sl.search((999.0, "ghost")) is False       # absent member not found
    print(f"[ok] skip list matches the sorted-set oracle exactly "
          f"({sl.size} members, insert/delete/search all correct)")


def demo_range_query() -> None:
    # The payoff over a hash table: an ordered range scan (ZRANGEBYSCORE).
    sl = SkipList(seed=2)
    for s in [5, 1, 9, 3, 7, 2, 8, 4, 6]:
        sl.insert(float(s), f"m{s}")
    got = [int(score) for score, _ in sl.range_by_score(3, 7)]
    assert got == [3, 4, 5, 6, 7]                     # exactly [lo, hi], in order
    print(f"[ok] range_by_score(3,7) -> {got} (in order) — a hash table cannot "
          f"do this; the sorted bottom lane can")


def demo_level_distribution_is_geometric() -> None:
    # Heights come from coin flips (p=0.5), so ~half the nodes reach level>=1,
    # ~a quarter level>=2, etc. This is WHY search is ~O(log n).
    sl = SkipList(seed=3)
    n = 4000
    for i in range(n):
        sl.insert(float(i), f"m{i}")
    hist = sl._level_histogram()
    assert hist[0] == n                               # every node is at level 0
    # level>=1 should be roughly n/2, level>=2 roughly n/4 (wide tolerance band)
    assert 0.35 * n <= hist[1] <= 0.65 * n, hist[1]
    assert 0.15 * n <= hist[2] <= 0.35 * n, hist[2]
    print(f"[ok] geometric levels: L0={hist[0]} L1={hist[1]} L2={hist[2]} L3={hist[3]} "
          f"(~halving each level => ~O(log n) search)")


def demo_search_is_sublinear() -> None:
    # Count pointer hops per search on a big list; it must be << n (log-ish),
    # not a linear scan.
    sl = SkipList(seed=4)
    n = 8000
    for i in range(n):
        sl.insert(float(i), "x")

    def hops(key: Key) -> int:
        x, h = sl.head, 0
        for i in range(sl.level, -1, -1):
            while x.forward[i] is not None and x.forward[i].key < key:
                x = x.forward[i]; h += 1
        return h

    rng = random.Random(7)
    worst = max(hops((float(rng.randint(0, n)), "x")) for _ in range(200))
    assert worst < n // 50                            # far from a linear scan
    print(f"[ok] search is sublinear: worst-case {worst} hops over n={n} "
          f"(a linked list would be ~{n})")


def main() -> None:
    demo_matches_sorted_oracle()
    demo_range_query()
    demo_level_distribution_is_geometric()
    demo_search_is_sublinear()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A skip list is an ordered linked list with geometric EXPRESS LANES on top:
#   search sprints along a high sparse lane, drops a level when it would
#   overshoot, and reaches the target in O(log n) EXPECTED hops.
# - Node heights come from coin flips (p=0.5) at insert time; there is NO global
#   rebalance. That makes inserts local pointer-splices — simpler to make
#   concurrent/lock-friendly than tree rotations — which is why Redis (ZSET) and
#   LSM memtables use it.
# - It gives what a hash table can't: ordered access — rank, min/max, next-key,
#   and cheap in-order RANGE scans (ZRANGEBYSCORE = find start in O(log n), then
#   walk level 0). Order is the ONLY reason to pay log n over a hash table's O(1).
# - The bound is EXPECTED, not worst-case (the misconception): a balanced BST or
#   B-tree gives worst-case O(log n) and is the right pick when you need hard
#   guarantees or the data lives on disk (B+ tree matches a page).
# - Redis ZSET keeps TWO structures in sync: a hash (member -> score, O(1) score
#   lookup) AND this skip list (ordered by (score, member), for rank/range). The
#   operational risk is a giant ZSET making an O(N)-reply range command stall the
#   single command thread.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - William Pugh 1990 — "Skip Lists: A Probabilistic Alternative to Balanced
#   Trees" (the original paper) —
#   https://15721.courses.cs.cmu.edu/spring2018/papers/08-oltpindexes1/pugh-skiplists-cacm1990.pdf
# - Redis source — t_zset.c and the zskiplist structure (the real ZSET skip list).
# - Redis docs — Sorted Sets — https://redis.io/docs/data-types/sorted-sets/
# =============================================================================
