"""
Exercise — Day 34b: HyperLogLog — implement APPROX_COUNT_DISTINCT

Asked (in various forms) at: Google, Snowflake, Databricks, Redis Labs.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build the core of a real HyperLogLog — the algorithm behind
`APPROX_COUNT_DISTINCT` (BigQuery/Redshift/Presto/Spark) and Redis `PFCOUNT`.
The hashing, the rank/alpha helpers, and `merge()` are GIVEN. You implement the
two lines an interviewer asks for:

  1. HyperLogLog.add(item): hash -> first p bits pick a register -> store the MAX
     leading-zero rank of the remaining bits in that register.
  2. HyperLogLog.estimate(): the harmonic-mean estimator
        E = alpha_m * m^2 / sum_j( 2^(-register[j]) )
     PLUS the small-range correction: if E <= 2.5*m and V = number of EMPTY
     registers is > 0, return linear counting  m * ln(m / V)  instead.

stdlib only, deterministic (blake2b hash), runs to exit 0.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why is COUNT(DISTINCT) O(n) memory while HyperLogLog is O(1)?
Q2. Why leading zeros — how do they estimate a count?
Q3. What is the standard error in terms of m, and how do you make it smaller?
Q4. Why keep the MAX rank per register (and what does that buy you)?
Q5. How do you count distinct across 365 daily shards without re-scanning?

--- ANSWERS ---
A1. COUNT(DISTINCT) must REMEMBER every value to dedup (a hash set = O(n), plus a
    shuffle to collect keys distributed). HLL keeps a fixed m = 2^p array of small
    registers and estimates from their statistics — constant memory, one pass.
A2. A uniform hash starts with k zeros with probability 2^-k, so among N distinct
    hashes you first see a k-zero prefix around every 2^k values; the max leading-
    zero run ~ log2(N). HLL buckets by the first p bits and harmonic-means m such
    estimators to cut the variance.
A3. ~1.04 / sqrt(m), m = 2^p. Increase p (more registers): p=12 -> 1.6%, p=14 ->
    0.81%, p=16 -> 0.4%. Memory grows linearly in m; error shrinks as sqrt(m).
A4. MAX makes add() IDEMPOTENT — re-adding the same item hashes to the same bucket
    with the same rank and changes nothing — so no set of elements is needed to
    dedup. The register encodes "rarest event seen in this bucket."
A5. Build one sketch per day, store the SKETCH (not rows). Merge sketches by
    elementwise MAX (= union) and estimate — exactly the sketch you'd get over all
    events, with no raw re-scan and no key shuffle (`HLL_COUNT.MERGE` / `PFMERGE`).

=============================================================================
YOUR TASK
=============================================================================
Fill in HyperLogLog.add() and HyperLogLog.estimate() below (the `TODO(you)`
methods). Use the GIVEN helpers: self._rank_bits, _rank(w, bits), self.registers,
self.m, self.alpha. Then run this file; `tests()` checks accuracy, idempotence,
and merge = union.
"""

from __future__ import annotations

import hashlib
import math

HASH_BITS = 64


# --- GIVEN helpers (do not change) ------------------------------------------

def _hash64(item) -> int:
    """Stable, uniform-ish 64-bit hash of any item (deterministic across runs)."""
    return int.from_bytes(
        hashlib.blake2b(repr(item).encode("utf-8"), digest_size=8).digest(), "big")


def _rank(w: int, bits: int) -> int:
    """rank = (leading zeros in a `bits`-wide word) + 1 = position of the leftmost
    1-bit from the MSB. All-zeros -> bits + 1."""
    if w == 0:
        return bits + 1
    return bits - w.bit_length() + 1


def _alpha(m: int) -> float:
    """HLL bias-correction constant alpha_m."""
    if m == 16:
        return 0.673
    if m == 32:
        return 0.697
    if m == 64:
        return 0.709
    return 0.7213 / (1.0 + 1.079 / m)


class HyperLogLog:
    """m = 2^p registers; memory O(m), independent of items added."""

    def __init__(self, p: int = 14) -> None:
        self.p = p
        self.m = 1 << p
        self.registers = [0] * self.m
        self.alpha = _alpha(self.m)
        self._rank_bits = HASH_BITS - p        # bits left after the p-bit bucket

    def add(self, item) -> None:
        # TODO(you): x = _hash64(item); idx = first p bits; w = remaining bits;
        # rank = _rank(w, self._rank_bits); keep the MAX rank in self.registers[idx].
        raise NotImplementedError

    def estimate(self) -> float:
        # TODO(you): E = self.alpha * m^2 / sum(2^-r). If E <= 2.5*m and there are
        # empty registers V, return linear counting m*ln(m/V). Else return E.
        raise NotImplementedError

    def merge(self, other: "HyperLogLog") -> "HyperLogLog":
        """GIVEN: union = elementwise MAX of registers."""
        out = HyperLogLog(self.p)
        out.registers = [max(a, b) for a, b in zip(self.registers, other.registers)]
        return out


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_add(hll: HyperLogLog, item) -> None:
    x = _hash64(item)
    idx = x >> hll._rank_bits
    w = x & ((1 << hll._rank_bits) - 1)
    rank = _rank(w, hll._rank_bits)
    if rank > hll.registers[idx]:
        hll.registers[idx] = rank


def _ref_estimate(hll: HyperLogLog) -> float:
    m = hll.m
    inv_sum = sum(2.0 ** (-r) for r in hll.registers)
    raw = hll.alpha * m * m / inv_sum
    if raw <= 2.5 * m:
        empties = hll.registers.count(0)
        if empties > 0:
            return m * math.log(m / empties)
    return raw


# =============================================================================
# TESTS
# =============================================================================

def _build(add_fn, est_fn, p, items):
    """Build an HLL using the given add/estimate callables and return (hll, est)."""
    hll = HyperLogLog(p=p)
    for it in items:
        add_fn(hll, it)
    return hll, est_fn(hll)


def _run(add_fn, est_fn) -> None:
    # 1) ACCURACY: 200k distinct at p=14 -> within a few percent.
    n = 200_000
    hll, est = _build(add_fn, est_fn, 14, range(n))
    assert abs(est - n) / n < 0.03, (est, n)

    # 2) SMALL-RANGE correction: tiny cardinality stays accurate (linear counting).
    _, est_small = _build(add_fn, est_fn, 14, range(50))
    assert abs(est_small - 50) <= 3, est_small

    # 3) IDEMPOTENCE: re-adding every element changes nothing.
    hll2, est2 = _build(add_fn, est_fn, 12, range(10_000))
    regs_before = list(hll2.registers)
    for it in range(10_000):
        add_fn(hll2, it)
    for _ in range(5):
        add_fn(hll2, 42)
    assert hll2.registers == regs_before
    assert est_fn(hll2) == est2

    # 4) MERGE = UNION: A={0..99999}, B={50000..149999}, union=150000.
    a, _ = _build(add_fn, est_fn, 14, range(0, 100_000))
    b, _ = _build(add_fn, est_fn, 14, range(50_000, 150_000))
    merged = a.merge(b)
    union_est = est_fn(merged)
    assert abs(union_est - 150_000) / 150_000 < 0.03, union_est


def tests() -> None:
    _run(_ref_add, _ref_estimate)                 # reference always verifies
    try:
        _run(lambda h, it: h.add(it), lambda h: h.estimate())
        print("Your implementation: all cases pass.")
    except NotImplementedError:
        print("Not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()
    print("All tests passed.")
