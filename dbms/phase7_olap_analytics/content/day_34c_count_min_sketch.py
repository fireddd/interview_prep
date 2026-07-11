"""
=============================================================================
Day 34c — Count-Min Sketch: approximate frequencies in fixed memory
=============================================================================

Probed at: Databricks, streaming/analytics loops, ad-tech and abuse/rate-limit
teams — "find the heavy hitters in a firehose you can't store," "top-K trending
in one pass," "per-key counters for a billion keys in a few MB."

Day 34b (HyperLogLog) answered "how MANY distinct items?" This is its sibling for
the other streaming question: "how OFTEN does each item appear?" A Count-Min
Sketch (CMS) estimates the FREQUENCY of every key in a stream using a fixed 2D
array of counters — memory independent of the number of distinct keys — with a
one-sided, bounded error. It's what powers "top trending search", per-flow packet
counts, approximate GROUP BY counts, and heavy-hitter detection.

-----------------------------------------------------------------------------
WHY NOT JUST A HASH MAP OF COUNTERS (the problem)
-----------------------------------------------------------------------------
An exact `dict[key] -> count` grows with the number of DISTINCT keys. A billion
distinct URLs / IPs / search terms is gigabytes, and it doesn't fit in a router,
a per-core budget, or a hot streaming operator. For "which keys are hot" you
don't need every count exactly — you need the big ones, approximately. CMS trades
a small, bounded OVER-count for O(w*d) memory that never grows with the stream.

-----------------------------------------------------------------------------
THE IDEA (hash into shared counters, take the min)
-----------------------------------------------------------------------------
Keep a d x w grid of counters and d independent hash functions (one per row).

  ADD(key, c):   for each row i, bump counter[i][ h_i(key) % w ] by c.
  ESTIMATE(key): return MIN over the d rows of counter[i][ h_i(key) % w ].

Each row is a hash table where COLLISIONS pile other keys' counts on top of
yours — so any single row OVER-counts. But different rows hash differently, so a
collision in one row is unlikely in all d rows. Taking the MINIMUM across rows
picks the least-polluted estimate. Hence:

  - CMS NEVER UNDER-counts: estimate(key) >= true(key), always (one-sided error).
  - The overshoot is bounded: with width w = ceil(e/epsilon) and depth
    d = ceil(ln(1/delta)), estimate <= true + epsilon*N with probability >=
    1 - delta, where N is the total count in the stream. More width => tighter
    error; more depth => higher confidence.

-----------------------------------------------------------------------------
CMS vs its cousins (say the distinction unprompted)
-----------------------------------------------------------------------------
  - vs HyperLogLog (Day 34b): HLL counts DISTINCT items (cardinality); CMS counts
    FREQUENCY per item. Different questions, both fixed-memory, both mergeable.
  - vs a Bloom filter: a Bloom filter answers "have I seen this key?" (membership,
    one bit); CMS answers "how many times?" (a count). CMS is essentially a
    counting, multi-row generalization.
  - HEAVY HITTERS: CMS gives per-key estimates; pair it with a small top-K heap of
    candidate keys to report the trending items in one pass.

-----------------------------------------------------------------------------
1. HOW IT WORKS  (the guarantees, once)
-----------------------------------------------------------------------------
  grid[d][w] of counters, d hash functions.
  add(key, c):      grid[i][h_i(key) % w] += c   for i in 0..d-1
  estimate(key):    min_i grid[i][h_i(key) % w]
  w = ceil(e / epsilon),  d = ceil(ln(1 / delta))
  guarantee: true <= estimate <= true + epsilon*N  w.p. >= 1 - delta
  merge:     elementwise SUM of two same-shape grids (union of streams).

-----------------------------------------------------------------------------
2. WHEN TO USE / WHEN NOT
-----------------------------------------------------------------------------
USE CMS for approximate per-key frequencies at scale where a small over-count is
fine: heavy hitters / top-K trending, per-flow or per-key rate counters, approx
GROUP BY counts, feature counts for a model. It shines when keys are many and the
stream is unbounded.
Do NOT use it when you need EXACT counts (billing), when you need the count of a
RARE key precisely (the relative error is worst for small counts — collisions
from hot keys dominate a cold key's estimate), or when you need to ENUMERATE the
keys (CMS stores no keys — only a key you ask about can be queried; pair with a
heap/space-saving structure to know WHICH keys are hot).

-----------------------------------------------------------------------------
3. THE MISCONCEPTION TO CORRECT
-----------------------------------------------------------------------------
"CMS can be off in either direction." — No. The error is ONE-SIDED: CMS never
under-counts, it only over-counts (collisions can only ADD to a counter). So
`estimate >= true` is a hard guarantee, and the overshoot is bounded by
epsilon*N, not unbounded. That one-sidedness is exactly why the "min across
rows" trick works and why it's safe for "is this key at least this frequent?"
=============================================================================
"""

from __future__ import annotations

import hashlib
import heapq
import math
from typing import Dict, List, Tuple


def _hash(row: int, key: str, w: int) -> int:
    """Row-specific hash: salting by the row index gives d independent-enough
    hash functions from one primitive. Deterministic across runs."""
    h = hashlib.blake2b(key.encode(), digest_size=8, salt=row.to_bytes(2, "big"))
    return int.from_bytes(h.digest(), "big") % w


class CountMinSketch:
    """Approximate frequency counter in fixed O(w*d) memory. Never under-counts."""

    def __init__(self, epsilon: float = 0.001, delta: float = 0.01):
        # width controls error size; depth controls the confidence in the bound.
        self.w = math.ceil(math.e / epsilon)
        self.d = math.ceil(math.log(1.0 / delta))
        self.grid: List[List[int]] = [[0] * self.w for _ in range(self.d)]
        self.total = 0

    def add(self, key: str, count: int = 1) -> None:
        self.total += count
        for i in range(self.d):
            self.grid[i][_hash(i, key, self.w)] += count

    def estimate(self, key: str) -> int:
        # Min across rows = the least collision-polluted counter for this key.
        return min(self.grid[i][_hash(i, key, self.w)] for i in range(self.d))

    def merge(self, other: "CountMinSketch") -> "CountMinSketch":
        """Union of two streams = elementwise SUM of same-shape grids."""
        assert self.w == other.w and self.d == other.d, "shapes must match"
        out = CountMinSketch.__new__(CountMinSketch)
        out.w, out.d, out.total = self.w, self.d, self.total + other.total
        out.grid = [[a + b for a, b in zip(ra, rb)]
                    for ra, rb in zip(self.grid, other.grid)]
        return out

    def memory_cells(self) -> int:
        return self.w * self.d


def heavy_hitters(cms: CountMinSketch, candidates: List[str], k: int
                  ) -> List[Tuple[str, int]]:
    """Report the top-k candidate keys by estimated frequency. CMS stores no
    keys, so you feed it the candidate set (in practice, a small heap of keys
    seen). Returns (key, estimate) sorted high-to-low."""
    scored = [(cms.estimate(c), c) for c in set(candidates)]
    top = heapq.nlargest(k, scored)
    return [(key, est) for est, key in top]


# --- demos: watch the guarantees hold ----------------------------------------

def _zipf_stream(n_keys: int, n_events: int, seed: int) -> List[str]:
    """A skewed stream (a few very hot keys, a long cold tail) — the realistic
    shape where heavy-hitter detection matters. Deterministic LCG, no RNG import
    needed to keep it fully reproducible."""
    state = seed
    out = []
    weights = [1.0 / (r + 1) for r in range(n_keys)]      # Zipf-ish
    cum = []
    s = 0.0
    for wt in weights:
        s += wt
        cum.append(s)
    for _ in range(n_events):
        state = (1103515245 * state + 12345) & 0x7FFFFFFF
        u = (state / 0x7FFFFFFF) * s
        # pick the key whose cumulative weight first exceeds u
        lo, hi = 0, n_keys - 1
        while lo < hi:
            mid = (lo + hi) // 2
            if cum[mid] < u:
                lo = mid + 1
            else:
                hi = mid
        out.append(f"key{lo}")
    return out


def demo_never_undercounts() -> None:
    # The defining guarantee: estimate >= true for EVERY key, always.
    cms = CountMinSketch(epsilon=0.01, delta=0.01)
    stream = _zipf_stream(n_keys=500, n_events=50_000, seed=1)
    truth: Dict[str, int] = {}
    for k in stream:
        cms.add(k)
        truth[k] = truth.get(k, 0) + 1
    for key, t in truth.items():
        assert cms.estimate(key) >= t          # one-sided error: never under
    print(f"[ok] never under-counts: estimate >= true for all {len(truth)} keys "
          f"(one-sided error)")


def demo_error_is_bounded() -> None:
    # Overshoot for any key is at most epsilon*N (with high probability). Check
    # every key stays within the theoretical bound.
    eps = 0.001
    cms = CountMinSketch(epsilon=eps, delta=0.01)
    stream = _zipf_stream(n_keys=1000, n_events=200_000, seed=2)
    truth: Dict[str, int] = {}
    for k in stream:
        cms.add(k)
        truth[k] = truth.get(k, 0) + 1
    bound = eps * cms.total
    overs = [cms.estimate(k) - t for k, t in truth.items()]
    assert max(overs) <= bound                 # every key within epsilon*N
    print(f"[ok] error bounded: max overshoot {max(overs)} <= epsilon*N "
          f"({bound:.0f}); avg overshoot {sum(overs)/len(overs):.1f} "
          f"({cms.d}x{cms.w} grid)")


def demo_heavy_hitters() -> None:
    # The point query in action: recover the hottest keys from a skewed stream.
    cms = CountMinSketch(epsilon=0.001, delta=0.01)
    stream = _zipf_stream(n_keys=2000, n_events=300_000, seed=3)
    truth: Dict[str, int] = {}
    for k in stream:
        cms.add(k)
        truth[k] = truth.get(k, 0) + 1
    true_top = [k for k, _ in sorted(truth.items(), key=lambda kv: -kv[1])[:5]]
    got_top = [k for k, _ in heavy_hitters(cms, list(truth.keys()), k=5)]
    assert got_top == true_top                 # exact top-5 recovered
    print(f"[ok] heavy hitters: top-5 by estimate == true top-5 {true_top}")


def demo_constant_memory() -> None:
    # Grid size depends only on (epsilon, delta), never on the stream length or
    # the number of distinct keys.
    small = CountMinSketch(epsilon=0.001, delta=0.01)
    big = CountMinSketch(epsilon=0.001, delta=0.01)
    for i in range(100):
        small.add(f"k{i}")
    for i in range(1_000_000):
        big.add(f"k{i % 50000}")
    assert small.memory_cells() == big.memory_cells()
    print(f"[ok] O(w*d) memory: {small.memory_cells():,} counters whether the "
          f"stream is 100 or 1,000,000 events — independent of distinct-key count")


def demo_merge_is_union() -> None:
    # Two shards' sketches sum elementwise into a sketch over the combined stream.
    a = CountMinSketch(epsilon=0.001, delta=0.01)
    b = CountMinSketch(epsilon=0.001, delta=0.01)
    sa = _zipf_stream(500, 40_000, seed=4)
    sb = _zipf_stream(500, 40_000, seed=5)
    truth: Dict[str, int] = {}
    for k in sa:
        a.add(k); truth[k] = truth.get(k, 0) + 1
    for k in sb:
        b.add(k); truth[k] = truth.get(k, 0) + 1
    merged = a.merge(b)
    for key, t in truth.items():
        assert merged.estimate(key) >= t                 # still no under-count
    assert merged.total == a.total + b.total
    print(f"[ok] merge = union of streams (elementwise sum): combined total "
          f"{merged.total:,}, still never under-counts")


def main() -> None:
    demo_never_undercounts()
    demo_error_is_bounded()
    demo_heavy_hitters()
    demo_constant_memory()
    demo_merge_is_union()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A Count-Min Sketch estimates per-key FREQUENCIES in fixed O(w*d) memory,
#   independent of the number of distinct keys — for heavy hitters, top-K
#   trending, per-key rate counters, and approximate GROUP BY counts.
# - Mechanism: a d x w counter grid + d hashes. add() bumps one counter per row;
#   estimate() takes the MIN across rows (the least collision-polluted counter).
# - The error is ONE-SIDED (the misconception): CMS NEVER under-counts, only
#   over-counts, and the overshoot is bounded by epsilon*N with probability
#   1 - delta. Width w=ceil(e/epsilon) sets error size; depth d=ceil(ln(1/delta))
#   sets confidence.
# - It stores NO keys — you can only QUERY a key you supply, so pair it with a
#   small heap of candidate keys to know WHICH keys are hot. Worst relative error
#   is on RARE keys (hot-key collisions dominate their tiny counts).
# - HLL (Day 34b) counts DISTINCT items; CMS counts FREQUENCY per item; a Bloom
#   filter answers membership. All three are fixed-memory and MERGEABLE
#   (CMS union = elementwise sum), so per-shard sketches roll up with no re-scan.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Cormode & Muthukrishnan 2005 — "An Improved Data Stream Summary: The
#   Count-Min Sketch and its Applications" (the original paper) —
#   http://dimacs.rutgers.edu/~graham/pubs/papers/cm-full.pdf
# - Cormode — "Count-Min Sketch" (encyclopedia entry, the guarantees distilled) —
#   http://dimacs.rutgers.edu/~graham/pubs/papers/cmencyc.pdf
# - Redis / RedisBloom — CMS.INCRBY / CMS.QUERY (a production Count-Min Sketch).
# =============================================================================
