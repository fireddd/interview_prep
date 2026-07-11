"""
Exercise — Day 34c: Count-Min Sketch (add + estimate)

Python 3 stdlib only. Deterministic. Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement the two core Count-Min Sketch operations on a provided skeleton (the
grid dimensions and the row-hash helper are given): `add` a key with a count,
and `estimate` a key's frequency. Your implementation must satisfy the defining
guarantee — it may over-count but must NEVER under-count.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What does a Count-Min Sketch estimate, and how is that different from what a
    HyperLogLog estimates?
Q2. Why does `estimate` take the MIN across the d rows?
Q3. Is the error one-sided or two-sided, and which direction?
Q4. What do the width w and depth d each control, in terms of the error bound?
Q5. Why can't a CMS tell you WHICH keys are the heavy hitters by itself?

--- ANSWERS ---
A1. CMS estimates the FREQUENCY (count) of each key. HyperLogLog estimates the
    number of DISTINCT keys (cardinality). Different questions; both use fixed
    memory and are mergeable.
A2. Each row is a hash table where other keys' counts collide onto yours, so
    every row OVER-counts. Different rows hash differently, so the MIN across
    rows picks the least collision-polluted counter — the tightest safe estimate.
A3. ONE-SIDED: CMS never under-counts, it only over-counts (collisions can only
    ADD). So estimate >= true is a hard guarantee.
A4. Width w = ceil(e/epsilon) controls the SIZE of the error (overshoot <=
    epsilon*N); depth d = ceil(ln(1/delta)) controls the CONFIDENCE that the
    bound holds (prob >= 1 - delta).
A5. A CMS stores no keys — only counters. You can query a key you supply but
    can't enumerate keys. To find WHICH keys are hot, pair it with a small heap /
    space-saving structure that tracks candidate keys.

=============================================================================
YOUR TASK (fill in the stubs)
=============================================================================
Implement CountMinSketch.add(key, count) and CountMinSketch.estimate(key):
  add(key, count):  for each row i in 0..d-1, add `count` to
                    grid[i][ _hash(i, key, w) ]. Also track total.
  estimate(key):    return the MIN over rows i of grid[i][ _hash(i, key, w) ].
Use the provided `_hash(row, key, w)`.
"""

from __future__ import annotations

import hashlib
import math
from typing import List


def _hash(row: int, key: str, w: int) -> int:
    h = hashlib.blake2b(key.encode(), digest_size=8, salt=row.to_bytes(2, "big"))
    return int.from_bytes(h.digest(), "big") % w


class CountMinSketch:
    def __init__(self, epsilon: float = 0.001, delta: float = 0.01):
        self.w = math.ceil(math.e / epsilon)
        self.d = math.ceil(math.log(1.0 / delta))
        self.grid: List[List[int]] = [[0] * self.w for _ in range(self.d)]
        self.total = 0

    def add(self, key: str, count: int = 1) -> None:
        # TODO(you): bump one counter per row; track total. Remove and implement.
        raise NotImplementedError

    def estimate(self, key: str) -> int:
        # TODO(you): min across rows of this key's counters. Remove and implement.
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefCMS(CountMinSketch):
    def add(self, key: str, count: int = 1) -> None:
        self.total += count
        for i in range(self.d):
            self.grid[i][_hash(i, key, self.w)] += count

    def estimate(self, key: str) -> int:
        return min(self.grid[i][_hash(i, key, self.w)] for i in range(self.d))


# =============================================================================
# TESTS
# =============================================================================

def _stream(seed: int, n: int, k: int) -> List[str]:
    state, out = seed, []
    for _ in range(n):
        state = (1103515245 * state + 12345) & 0x7FFFFFFF
        # skew: square the uniform so low indices (hot keys) dominate
        idx = int((state / 0x7FFFFFFF) ** 2 * k)
        out.append(f"k{idx}")
    return out


def tests() -> None:
    cms = _RefCMS(epsilon=0.001, delta=0.01)
    stream = _stream(seed=1, n=100_000, k=1000)
    truth = {}
    for key in stream:
        cms.add(key)
        truth[key] = truth.get(key, 0) + 1

    # never under-counts (the HARD, defining guarantee — holds for every key)
    for key, t in truth.items():
        assert cms.estimate(key) >= t
    # error bound epsilon*N is PROBABILISTIC (holds per key w.p. >= 1 - delta),
    # so assert the vast majority of keys fall within it, not every single one.
    bound = 0.001 * cms.total
    within = sum(1 for k, t in truth.items() if cms.estimate(k) - t <= bound)
    assert within / len(truth) >= 0.99
    # an unseen key estimates >= 0 (and small)
    assert cms.estimate("never-seen") >= 0
    # heavy hitter: the hottest true key is estimated at least as high as any other
    hottest = max(truth, key=truth.get)
    assert cms.estimate(hottest) == max(cms.estimate(k) for k in truth)

    # if the student implemented the stubs, they must match the reference
    student = CountMinSketch(epsilon=0.01, delta=0.05)
    try:
        student.add("a", 3)
        got = student.estimate("a")
    except NotImplementedError:
        got = None
    if got is not None:
        ref = _RefCMS(epsilon=0.01, delta=0.05)
        s2 = CountMinSketch(epsilon=0.01, delta=0.05)
        for key in _stream(seed=9, n=5000, k=200):
            ref.add(key); s2.add(key)
        assert all(s2.estimate(k) == ref.estimate(k)
                   for k in {f"k{i}" for i in range(200)})


if __name__ == "__main__":
    tests()
    print("All tests passed.")
