"""
Exercise — Day 24c: Skip List (search + insert)

Python 3 stdlib only. Deterministic. Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement the two core skip-list operations — `search` and `insert` — on a
provided skeleton (nodes, the head sentinel, and the coin-flip level helper are
given). Keys are (score, member) tuples, ordered like a Redis sorted set. Your
implementation must stay correct against a plain sorted-set oracle.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What does a skip list add on top of an ordered linked list, and what does
    that buy you?
Q2. How does search work — what makes it ~O(log n) instead of O(n)?
Q3. On insert, what is the "update"/predecessor array, and why must you build it
    before splicing the new node in?
Q4. Is the O(log n) bound worst-case or expected, and why? Name one structure
    with the other guarantee.
Q5. Why does Redis use a skip list for ZSETs instead of a plain hash table?

--- ANSWERS ---
A1. Geometric EXPRESS LANES (higher levels link ~every 2nd, 4th, ... node). They
    let a search skip over large spans, turning O(n) linked-list search into
    ~O(log n), while the bottom lane stays a sorted list so RANGE scans are cheap.
A2. Start at the head at the highest level; move right while the next node is
    still < target; when it would overshoot, drop down a level and repeat. Each
    lane roughly halves the remaining span, so you reach the target in ~log n hops.
A3. `update[i]` is the last node visited at level i whose key < the target — the
    predecessor whose forward[i] pointer must be rewired to point at the new
    node. You capture it during the descent because after inserting you need each
    level's predecessor to splice the newcomer in at that level.
A4. EXPECTED, not worst-case: node heights come from coin flips, so the average
    is O(log n) with exponentially unlikely bad cases. A balanced BST (red-black /
    AVL) or a B-tree gives worst-case O(log n).
A5. A ZSET needs ORDER (rank, ZRANGEBYSCORE range scans, min/max), which a hash
    table can't provide. The skip list gives ordered O(log n) ops with local,
    rebalance-free inserts that are simple to make concurrent; Redis keeps a hash
    alongside it for O(1) member->score lookups.

=============================================================================
YOUR TASK (fill in the stubs)
=============================================================================
Implement SkipList.search(key) and SkipList.insert(score, member):
  search(key) -> bool: True iff key is present.
  insert(score, member): add (score, member) if absent (set semantics).
Use `_predecessors(key)` (given) to find the per-level predecessors, and
`_random_level()` (given) for the new node's height. Remember to raise
`self.level` and point new top-level predecessors at the head when the newcomer
is taller than everything currently in the list.
"""

from __future__ import annotations

import random
from typing import List, Optional, Tuple

Key = Tuple[float, str]
MAX_LEVEL = 16
P = 0.5


class _Node:
    __slots__ = ("key", "forward")

    def __init__(self, key: Optional[Key], level: int):
        self.key = key
        self.forward: List[Optional["_Node"]] = [None] * (level + 1)


class SkipList:
    def __init__(self, seed: int = 0):
        self.head = _Node(None, MAX_LEVEL)
        self.level = 0
        self.rng = random.Random(seed)
        self.size = 0

    def _random_level(self) -> int:
        lvl = 0
        while lvl < MAX_LEVEL and self.rng.random() < P:
            lvl += 1
        return lvl

    def _predecessors(self, key: Key) -> List[Optional[_Node]]:
        update: List[Optional[_Node]] = [None] * (MAX_LEVEL + 1)
        x = self.head
        for i in range(self.level, -1, -1):
            while x.forward[i] is not None and x.forward[i].key < key:
                x = x.forward[i]
            update[i] = x
        return update

    def search(self, key: Key) -> bool:
        # TODO(you): descend the levels, drop down when the next node would
        # overshoot, then check the level-0 successor. Remove and implement.
        raise NotImplementedError

    def insert(self, score: float, member: str) -> None:
        # TODO(you): find predecessors, skip if present, pick a random level,
        # raise self.level if taller than everything, splice in at each level,
        # bump self.size. Remove and implement.
        raise NotImplementedError

    def to_sorted_list(self) -> List[Key]:
        out, x = [], self.head.forward[0]
        while x is not None:
            out.append(x.key)
            x = x.forward[0]
        return out


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefSkipList(SkipList):
    def search(self, key: Key) -> bool:
        x = self.head
        for i in range(self.level, -1, -1):
            while x.forward[i] is not None and x.forward[i].key < key:
                x = x.forward[i]
        x = x.forward[0]
        return x is not None and x.key == key

    def insert(self, score: float, member: str) -> None:
        key = (score, member)
        update = self._predecessors(key)
        nxt = update[0].forward[0]
        if nxt is not None and nxt.key == key:
            return
        lvl = self._random_level()
        if lvl > self.level:
            for i in range(self.level + 1, lvl + 1):
                update[i] = self.head
            self.level = lvl
        node = _Node(key, lvl)
        for i in range(lvl + 1):
            node.forward[i] = update[i].forward[i]
            update[i].forward[i] = node
        self.size += 1


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    ref = _RefSkipList(seed=1)
    oracle = set()
    rng = random.Random(42)
    for _ in range(600):
        key = (float(rng.randint(0, 150)), f"m{rng.randint(0, 80)}")
        ref.insert(key[0], key[1])
        oracle.add(key)

    # order + membership match the oracle
    assert ref.to_sorted_list() == sorted(oracle)
    assert ref.size == len(oracle)
    for k in list(oracle)[:30]:
        assert ref.search(k) is True
    assert ref.search((999.0, "ghost")) is False

    # set semantics: re-inserting doesn't grow the list
    before = ref.size
    for k in list(oracle)[:10]:
        ref.insert(k[0], k[1])
    assert ref.size == before

    # if the student implemented the stubs, they must match the reference
    student = SkipList(seed=1)
    try:
        student.insert(5.0, "a")
        present = student.search((5.0, "a"))
    except NotImplementedError:
        present = None
    if present is not None:
        s2 = SkipList(seed=7)
        r2 = _RefSkipList(seed=7)
        data = [(float(i % 40), f"m{i}") for i in range(300)]
        for sc, mb in data:
            s2.insert(sc, mb); r2.insert(sc, mb)
        assert s2.to_sorted_list() == r2.to_sorted_list()
        assert all(s2.search(k) == r2.search(k) for k in data[:20])
        assert s2.search((999.0, "nope")) is False


if __name__ == "__main__":
    tests()
    print("All tests passed.")
