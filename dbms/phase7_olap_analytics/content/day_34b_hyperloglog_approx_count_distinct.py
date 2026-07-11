"""
=============================================================================
Day 34b — HyperLogLog: counting billions of DISTINCT things in ~12 KB
=============================================================================

Probed at: Google, Snowflake, Databricks, Redis Labs, and any data-platform loop
that asks "your warehouse's `APPROX_COUNT_DISTINCT` returned 4.99M, not 5M — is
that a bug?" The one-line answer is NO: `APPROX_COUNT_DISTINCT` (BigQuery),
`APPROX_COUNT_DISTINCT`/`HLL_COUNT` (Redshift/Presto/Spark), and Redis `PFCOUNT`
are all the SAME algorithm — HyperLogLog — and a ~1-2% error is the PRICE you pay
to count unique things in KILOBYTES instead of gigabytes. This day is what those
functions actually do, and WHY you would accept that error on purpose.

The one thing an engineer who has run this at scale says that a reader doesn't:
counting distinct is the EXPENSIVE aggregate. `COUNT(*)` and `SUM` are streaming —
one running number, O(1) memory. `COUNT(DISTINCT x)` is NOT: to know whether the
next value is new you must REMEMBER every value you've seen, so exact distinct
count is O(n) memory (a hash set) and, distributed, forces a giant shuffle to
collect all the keys on one place to dedup. On a billion unique users that set is
gigabytes and the shuffle is the whole query. HyperLogLog replaces the set with a
tiny fixed array of small counters and answers "roughly how many distinct" from
the STATISTICS of the hashed values — no set, no shuffle, constant memory.

This is a REAL, RUNNABLE HyperLogLog (not a labeled simulation like the warehouse
days — the algorithm is small enough to build for real in stdlib). We hash with
blake2b for a stable 64-bit hash, keep 2^p one-byte registers, and estimate with
the HLL harmonic-mean formula plus the small-range (linear-counting) correction.
The numbers you see — ~0.8% error at p=14, 12 KB of state for a billion items,
merge = union — are the real algorithm's numbers, not teaching stand-ins.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
The whole idea is one probabilistic observation. HASH each item to a uniform
random-looking bitstring. In a stream of DISTINCT hashes, the more distinct
values you see, the more likely you are to have seen one with a long run of
LEADING ZEROS. Seeing a hash that starts with k zeros is like flipping k heads in
a row: it happens about once per 2^k distinct values. So if the longest leading-
zero run you have EVER seen is `R`, a good guess for the number of distinct items
is about 2^R. That single-counter estimator (Flajolet-Martin) works but is wildly
noisy — one lucky hash throws it off by 2x.

HyperLogLog fixes the noise by AVERAGING many independent estimators:
  a) Use the first p bits of the hash to pick one of m = 2^p REGISTERS (buckets).
  b) Use the REMAINING bits to compute the rank = (position of the leftmost 1) =
     (leading zeros in those bits) + 1.
  c) Keep register[bucket] = MAX rank ever seen for that bucket. (MAX, so re-adding
     the same item is idempotent — its hash lands in the same bucket with the same
     rank and changes nothing. That's why a set isn't needed: the register already
     encodes "the rarest event I've seen in this bucket.")
  d) ESTIMATE by combining all m registers. Each register is a 1/m sample of the
     stream giving its own 2^register estimate; HLL takes their HARMONIC MEAN
     (which tames the large outliers a plain mean is dominated by) and applies a
     bias constant alpha_m:

         E = alpha_m * m^2 / sum_j( 2^(-register[j]) )

Why the harmonic mean and m^2: each of the m buckets sees ~n/m distinct items, so
its register ~ log2(n/m); the reciprocal sum 2^(-register) averages the m buckets,
and multiplying by m^2 rescales the per-bucket count back up to the total. alpha_m
(~0.7213 for large m) corrects the systematic bias of that estimator.

THE ACCURACY KNOB. The standard error is ~1.04 / sqrt(m). More registers (bigger
p) means more independent samples means tighter estimate — and it costs memory
LINEARLY in m while accuracy improves as sqrt(m). The famous Redis default is
p=14 -> m=16384 registers -> ~0.81% standard error, and because the max rank on a
64-bit hash needs only 6 bits, that's 16384 * 6 bits = 12 KB of state — to count
up to BILLIONS of distinct values. That 12 KB does not grow with n.

CORRECTIONS at the extremes (the raw formula is biased there):
  - SMALL range: when the estimate E <= 2.5*m and some registers are still EMTPY
    (rank 0), switch to LINEAR COUNTING: E = m * ln(m / V) where V = number of
    empty registers. This is the same "count by how many buckets stayed empty"
    trick as a Bloom-filter fill estimate, and it's far more accurate than the HLL
    formula when the table is mostly empty (few distinct items).
  - LARGE range: the original 2007 paper adds a correction near the hash space
    limit (for a 32-bit hash, when E > 2^32/30). With a 64-bit hash that ceiling is
    astronomically high, so we don't need it here; later variants (HLL++) replace
    both corrections with an empirical bias table. We implement the small-range fix
    (which you DO hit routinely) and note the large-range one.

MERGE = UNION, for free. To combine two HLLs built on different shards, take the
ELEMENTWISE MAX of their register arrays. The result is exactly the HLL you would
have built by feeding both streams into one sketch, so its estimate is the
cardinality of the UNION. This is the property that makes HLL a warehouse
primitive: each worker/partition/day builds its own sketch independently, and you
merge them with no re-scan and no shuffle of the raw keys. It's why BigQuery can
store an `HLL_COUNT.INIT` sketch per day and later `HLL_COUNT.MERGE` a year of
them to get yearly uniques without touching a single raw row — and why Redis
`PFMERGE` combines `PFADD` sets in O(m). (Union is exact-mergeable; INTERSECTION
is NOT — see the misconception below.)

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- COUNT(DISTINCT) over huge or high-cardinality data where a ~1-2% error is fine:
  unique visitors/day, distinct IPs, unique search terms, distinct devices. This
  is exactly `APPROX_COUNT_DISTINCT` in BigQuery/Redshift/Presto/Spark.
- STREAMING / unbounded cardinality where you cannot hold a growing set in memory:
  a fixed 12 KB sketch counts a firehose of new keys forever.
- PRE-AGGREGATED, mergeable rollups: store one sketch per (day, dimension) and
  MERGE arbitrary ranges/segments later without re-scanning raw events — the
  Druid/Pinot/warehouse rollup pattern for distinct counts.
- DISTRIBUTED distinct counts: each shard builds a sketch locally, the coordinator
  merges m-length arrays instead of shuffling billions of keys to one node.
- Redis `PFADD`/`PFCOUNT`/`PFMERGE` for cardinality of sets you refuse to store.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT (and what to use instead)
-----------------------------------------------------------------------------
- You need the EXACT count (billing, financial reconciliation, "did we cross
  exactly 1,000,000 users") -> use `COUNT(DISTINCT)` / a real set. HLL is an
  ESTIMATE; it will say 999,142 for a true 1,000,000. Never bill on it.
- SMALL cardinalities (a few hundred / few thousand distinct) -> a plain Python
  `set` or `COUNT(DISTINCT)` is smaller, exact, and simpler than a 12 KB sketch.
  HLL only pays off when the exact set would be big.
- You need the actual MEMBERS, not just how many ("WHICH users", "is user X in the
  set?") -> HLL stores no elements at all; use a set, or a Bloom filter for
  membership. HLL answers ONE question: approximately how many distinct.
- You need INTERSECTION / distinct-count of an AND of conditions -> HLL merges
  unions exactly but NOT intersections (inclusion-exclusion on two ~1% estimates
  can have enormous relative error). Use a different sketch (e.g. Theta/KMV
  sketches) or exact methods for intersections.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- PRECISION p (register count m) vs the error you actually need: p=14 -> 0.81%,
  p=12 -> 1.6%, p=16 -> 0.4%. Under-provisioning p is the usual cause of "the
  approx count is too far off"; over-provisioning wastes memory for accuracy you
  don't need. The knob is 1.04/sqrt(m).
- CARDINALITY REGIME: near the small-range boundary (n around a few * m) confirm
  the linear-counting correction is active, or estimates for small distinct counts
  read high. This is the classic "APPROX_COUNT_DISTINCT is wrong for small groups"
  bug — the raw formula without the correction.
- SKETCH COMPATIBILITY on MERGE: two sketches can only be merged if they share the
  same p (and hash). Merging mismatched-precision sketches is a silent correctness
  bug; warehouses store the precision in the sketch header for exactly this.
- HASH QUALITY / collisions: HLL assumes uniform hashing. A weak or truncated hash
  biases the leading-zero distribution and the estimate. (Not a concern with a
  good 64-bit hash; a real worry if someone hashes to 32 bits at scale.)

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "What does `APPROX_COUNT_DISTINCT` / Redis `PFCOUNT` actually do, and why is it
   so much cheaper than `COUNT(DISTINCT)`?"
A: It's HyperLogLog. `COUNT(DISTINCT)` must remember every value to dedup — O(n)
   memory and, distributed, a full shuffle of the keys. HLL hashes each value into
   one of m fixed registers, keeps the max leading-zero rank per register, and
   estimates the count from those m small numbers via a harmonic mean. Constant
   memory (~12 KB at p=14), one pass, no shuffle — for a ~1% error.

Q: "Why leading zeros? Why does that count anything?"
A: A uniform hash starts with k zeros with probability 2^-k, so among N distinct
   hashes you expect to see a k-zero prefix once per ~2^k values — the max run of
   leading zeros is ~log2(N). One such counter is noisy, so HLL keeps m of them
   (bucketed by the first p bits) and harmonic-means their 2^rank estimates to
   cut the variance to ~1.04/sqrt(m).

Q: "How accurate, and how do I make it more accurate?"
A: Standard error ~= 1.04/sqrt(m) with m = 2^p registers. Raise the precision p:
   p=12 -> ~1.6%, p=14 -> ~0.81%, p=16 -> ~0.4%. Memory grows linearly in m; error
   shrinks only as sqrt(m), so accuracy gets expensive fast.

Q: "How do you count distinct across 365 daily shards without re-scanning?"
A: Build one HLL per day, store the sketch (not the rows). To get yearly uniques,
   MERGE the sketches by elementwise MAX and estimate — the merge equals the sketch
   you'd have built over all the raw events (union), so it's exact-mergeable. No
   raw re-scan, no key shuffle. That's `HLL_COUNT.MERGE` / `PFMERGE`.

Q: "MISCONCEPTION — 'HyperLogLog stores a sample of the elements / I can ask it
   whether user X is in the set, or intersect two of them.'"
A: No. HLL stores NO elements — only m small max-rank counters — so it cannot do
   membership (that's a Bloom filter) and cannot recover any value. And while
   UNION merges exactly (elementwise max), INTERSECTION does not: estimating
   |A ∩ B| via inclusion-exclusion subtracts two ~1%-error numbers and the
   relative error on the (often small) result explodes. HLL answers exactly one
   question — approximately how many DISTINCT — and unions of that question.

Q: "The finance team says the approx unique-users number doesn't match the invoice
   count. Bug?"
A: Working as intended: HLL is an estimate (~1%). Anything that must be EXACT —
   billing, audits, crossing-an-exact-threshold — uses `COUNT(DISTINCT)`/a set.
   Reserve HLL for dashboards/analytics where 1% is invisible but the 1000x memory
   saving is not.

=============================================================================
IMPLEMENTATION (a real HyperLogLog, stdlib only, deterministic)
=============================================================================
blake2b gives a stable 64-bit hash so runs are reproducible. Registers are a
Python list of ints (the real thing packs 6 bits each). We implement add(),
estimate() with the small-range linear-counting correction, and merge() as
elementwise max. Omitted vs production HLL: 6-bit register packing, the sparse
representation for low cardinality, and HLL++'s empirical bias correction — all
constant-factor refinements that don't change the ideas above.
"""

from __future__ import annotations

import hashlib
import math

HASH_BITS = 64          # blake2b(digest_size=8) -> a stable 64-bit hash


def _hash64(item) -> int:
    """A stable, uniform-ish 64-bit hash of any item (deterministic across runs).
    HLL only needs a good hash; the algorithm's accuracy assumes uniform bits."""
    data = repr(item).encode("utf-8")
    return int.from_bytes(hashlib.blake2b(data, digest_size=8).digest(), "big")


def _rank(w: int, bits: int) -> int:
    """rank = position of the leftmost 1-bit in a `bits`-wide word, counted from
    the MSB = (number of leading zeros) + 1. All-zeros -> bits + 1 (the rarest
    event). This is the 'how many heads in a row' the estimator counts."""
    if w == 0:
        return bits + 1
    # w.bit_length() is the 1-indexed position of the highest set bit from the LSB,
    # so leading zeros within the field = bits - w.bit_length().
    return bits - w.bit_length() + 1


def _alpha(m: int) -> float:
    """The bias-correction constant alpha_m from the HLL paper (small-m special
    cases, then the large-m limit 0.7213/(1 + 1.079/m))."""
    if m == 16:
        return 0.673
    if m == 32:
        return 0.697
    if m == 64:
        return 0.709
    return 0.7213 / (1.0 + 1.079 / m)


class HyperLogLog:
    """A real HyperLogLog sketch. p precision bits -> m = 2^p registers.
    Memory is O(m) and INDEPENDENT of how many items you add."""

    def __init__(self, p: int = 14) -> None:
        if not 4 <= p <= 18:
            raise ValueError("p must be in [4, 18]")
        self.p = p
        self.m = 1 << p
        self.registers = [0] * self.m         # each holds the max rank seen
        self.alpha = _alpha(self.m)
        self._rank_bits = HASH_BITS - p       # bits left after the bucket index

    # --- the two lines an interviewer asks you to write -----------------------

    def add(self, item) -> None:
        """Hash the item, use the first p bits to pick a register, and store the
        MAX leading-zero rank of the remaining bits. MAX makes re-adding the same
        item a no-op (idempotent) — which is why no set of elements is needed."""
        x = _hash64(item)
        idx = x >> self._rank_bits                       # first p bits = bucket
        w = x & ((1 << self._rank_bits) - 1)             # remaining bits
        rank = _rank(w, self._rank_bits)
        if rank > self.registers[idx]:
            self.registers[idx] = rank

    def estimate(self) -> float:
        """The HLL harmonic-mean estimator with the small-range (linear-counting)
        correction. Returns an approximate distinct count."""
        m = self.m
        inv_sum = 0.0
        for r in self.registers:
            inv_sum += 2.0 ** (-r)
        raw = self.alpha * m * m / inv_sum               # E = alpha * m^2 / sum

        # SMALL-RANGE correction: when the raw estimate is small and some registers
        # never got hit, linear counting (count by empty buckets) is far better.
        if raw <= 2.5 * m:
            empties = self.registers.count(0)
            if empties > 0:
                return m * math.log(m / empties)         # linear counting
        # LARGE-RANGE correction (near the 2^32 hash ceiling) is unnecessary with a
        # 64-bit hash; HLL++ replaces both corrections with an empirical bias table.
        return raw

    # --- the property that makes HLL a warehouse primitive --------------------

    def merge(self, other: "HyperLogLog") -> "HyperLogLog":
        """Union of two sketches = elementwise MAX of their registers. The result
        estimates |A ∪ B| exactly as if both streams fed one sketch — no re-scan,
        no key shuffle. (This is `HLL_COUNT.MERGE` / Redis `PFMERGE`.)"""
        if self.p != other.p:
            raise ValueError("cannot merge HLLs of different precision")
        out = HyperLogLog(self.p)
        out.registers = [max(a, b) for a, b in zip(self.registers, other.registers)]
        return out

    def state_bytes(self) -> int:
        """Bytes of sketch STATE if registers were packed at 6 bits each (as Redis
        does) — the number that stays CONSTANT no matter how many items you add."""
        return math.ceil(self.m * 6 / 8)


def standard_error(p: int) -> float:
    """The HLL relative standard error for precision p: ~1.04 / sqrt(m)."""
    return 1.04 / math.sqrt(1 << p)


# --- Demos ------------------------------------------------------------------

def demo_accuracy_large_n() -> None:
    print("Demo 1: within ~1% of the TRUE distinct count for large n (p=14)")
    n = 1_000_000
    hll = HyperLogLog(p=14)
    for i in range(n):                       # i is distinct -> true count = n
        hll.add(i)
    est = hll.estimate()
    rel_err = abs(est - n) / n
    print(f"  true distinct = {n:,}")
    print(f"  HLL estimate  = {est:,.0f}   (relative error {rel_err*100:.3f}%)")
    print(f"  predicted standard error at p=14 = {standard_error(14)*100:.2f}%")
    assert rel_err < 0.05, rel_err          # comfortably inside a few percent
    print("  [ok] a fixed sketch estimated a MILLION uniques to ~1%")


def demo_standard_error_shrinks_with_m() -> None:
    print("\nDemo 2: standard error ~= 1.04/sqrt(m) — bigger m, tighter estimate")
    n = 200_000
    prev_se = None
    for p in (8, 10, 12, 14):
        hll = HyperLogLog(p=p)
        for i in range(n):
            hll.add(i)
        est = hll.estimate()
        emp_err = abs(est - n) / n
        se = standard_error(p)
        print(f"  p={p:>2} m={hll.m:>6}: predicted SE {se*100:5.2f}%  "
              f"empirical err {emp_err*100:5.2f}%  (est {est:,.0f})")
        if prev_se is not None:
            assert se < prev_se             # theoretical error strictly shrinks
        prev_se = se
    # And the biggest sketch is accurate on this dataset.
    assert emp_err < 0.02
    print("  [ok] accuracy improves as sqrt(m); memory grows linearly in m")


def demo_constant_memory() -> None:
    print("\nDemo 3: memory is O(m), CONSTANT — 100 items and 1,000,000 items agree")
    small = HyperLogLog(p=14)
    for i in range(100):
        small.add(i)
    big = HyperLogLog(p=14)
    for i in range(1_000_000):
        big.add(i)
    # Both sketches are exactly m registers regardless of n.
    assert len(small.registers) == small.m == 16384
    assert len(big.registers) == big.m == 16384
    assert len(small.registers) == len(big.registers)
    # An EXACT set would need O(n): ~1e6 entries for `big`, vs a fixed 12 KB sketch.
    exact_set_entries = 1_000_000
    print(f"  100-item sketch:     {len(small.registers):,} registers")
    print(f"  1,000,000-item sketch: {len(big.registers):,} registers "
          f"(same array)")
    print(f"  packed sketch state = {big.state_bytes():,} bytes (~12 KB), "
          f"independent of n")
    print(f"  an exact set for `big` would hold {exact_set_entries:,} elements")
    assert big.state_bytes() < 13_000       # ~12 KB at p=14, 6 bits/register
    print("  [ok] ~12 KB counts up to billions — that's the whole pitch")


def demo_merge_is_union() -> None:
    print("\nDemo 4: merge(A, B) estimates |A ∪ B| (elementwise max = union)")
    a = HyperLogLog(p=14)
    for i in range(0, 100_000):              # A = {0 .. 99,999}
        a.add(i)
    b = HyperLogLog(p=14)
    for i in range(50_000, 150_000):         # B = {50,000 .. 149,999}
        b.add(i)
    union_true = 150_000                     # |A ∪ B| = {0 .. 149,999}
    merged = a.merge(b)
    est = merged.estimate()
    rel_err = abs(est - union_true) / union_true
    print(f"  |A| ~ {a.estimate():,.0f}, |B| ~ {b.estimate():,.0f}, "
          f"true |A ∪ B| = {union_true:,}")
    print(f"  merged estimate = {est:,.0f}   (relative error {rel_err*100:.3f}%)")
    assert rel_err < 0.05
    print("  [ok] per-shard sketches merge with no re-scan — the warehouse trick")


def demo_idempotent_add() -> None:
    print("\nDemo 5: adding the same element twice changes NOTHING (idempotent)")
    hll = HyperLogLog(p=12)
    for i in range(10_000):
        hll.add(i)
    before = list(hll.registers)
    est_before = hll.estimate()
    for i in range(10_000):                  # add every element a SECOND time
        hll.add(i)
    for _ in range(5):                       # and one element many more times
        hll.add(42)
    assert hll.registers == before           # MAX-rank means no change
    assert hll.estimate() == est_before
    print(f"  10,000 distinct added, then re-added: registers identical, "
          f"estimate {est_before:,.0f} unchanged")
    print("  [ok] MAX per register = no set of elements needed to dedup")


def demo_small_range_correction() -> None:
    print("\nDemo 6: small cardinalities use LINEAR COUNTING (the small-range fix)")
    # With few distinct items most registers stay empty; the raw HLL formula is
    # biased there, so estimate() switches to m*ln(m/V). Show it stays accurate.
    for n in (10, 50, 200):
        hll = HyperLogLog(p=14)
        for i in range(n):
            hll.add(i)
        est = hll.estimate()
        print(f"  n={n:>4}: estimate {est:7.1f}  (abs error {abs(est-n):.1f})")
        assert abs(est - n) <= max(3, 0.05 * n)
    print("  [ok] linear counting keeps small counts accurate where raw HLL drifts")


def demo_no_membership() -> None:
    print("\nDemo 7: HLL stores NO elements — it cannot answer membership")
    hll = HyperLogLog(p=12)
    for i in range(1000):
        hll.add(("user", i))
    # The registers are max-rank counters, not values: nothing here says which
    # users were added. There is deliberately no `contains()` method.
    assert not hasattr(hll, "contains")
    distinct_values_in_state = len(set(hll.registers))
    print(f"  1000 users added; sketch holds {len(hll.registers):,} small "
          f"counters with only {distinct_values_in_state} distinct rank values")
    print("  [ok] 'is user X in the set?' needs a Bloom filter/set — not HLL")


def demo_how_real_systems_differ() -> None:
    """One honest print about the gap between this and production HLL."""
    print(
        "\n[note] How the real system differs: BigQuery `APPROX_COUNT_DISTINCT` / "
        "`HLL_COUNT.*`, Redshift/Presto/Spark `APPROX_COUNT_DISTINCT`, and Redis "
        "`PFADD`/`PFCOUNT`/`PFMERGE` all run HyperLogLog, but pack registers at 6 "
        "bits each (12 KB at p=14, not a Python list), keep a SPARSE representation "
        "for low cardinality, and use HLL++'s 64-bit hash + empirical bias table "
        "instead of the paper's small/large-range corrections. The mergeable sketch "
        "is a stored, portable value — that's how a warehouse pre-aggregates one "
        "sketch per day and merges a year of them without re-scanning a row."
    )


def main() -> None:
    demo_accuracy_large_n()
    demo_standard_error_shrinks_with_m()
    demo_constant_memory()
    demo_merge_is_union()
    demo_idempotent_add()
    demo_small_range_correction()
    demo_no_membership()
    demo_how_real_systems_differ()
    print("\nAll demos passed (a real HyperLogLog — the same algorithm behind "
          "APPROX_COUNT_DISTINCT and Redis PFCOUNT).")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW THE REAL SYSTEMS DIFFER
# =============================================================================
# - PACKING: production HLL packs each register into 6 bits (max rank on a 64-bit
#   hash is ~51, which fits in 6 bits), so p=14 is 16384*6/8 = 12 KB — we use a
#   Python list of ints for clarity; the COUNT of registers and the math are real.
# - SPARSE MODE: for low cardinality, Redis/HLL++ store an explicit (index, rank)
#   list and only switch to the dense 12 KB array past a threshold — smaller state
#   AND more accurate when few distinct values have been seen.
# - HLL++ (Google, 2013): a 64-bit hash (avoids the 32-bit large-range problem) and
#   an EMPIRICAL bias-correction table that replaces both the linear-counting and
#   large-range corrections — better accuracy in the awkward mid-range.
# - The SKETCH IS A VALUE: `HLL_COUNT.INIT` emits a portable sketch you can store,
#   ship between systems, and `HLL_COUNT.MERGE` later; Redis persists the sketch in
#   a string key. Mergeability (elementwise max) is what makes per-shard / per-day
#   pre-aggregation of distinct counts possible with no raw re-scan.
#
# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - `APPROX_COUNT_DISTINCT` (BigQuery/Redshift/Presto/Spark) and Redis `PFCOUNT`
#   are all ONE algorithm: HyperLogLog. It answers "roughly how many DISTINCT" in
#   CONSTANT memory and one pass — no set, no shuffle.
# - COUNT(DISTINCT) is the expensive aggregate: it must remember every value (O(n)
#   memory, a distributed shuffle to dedup). HLL replaces the set with m = 2^p
#   small max-rank registers keyed by the first p hash bits.
# - The estimator: hash -> first p bits pick a register, remaining bits give a
#   leading-zero rank, register keeps the MAX rank; estimate = alpha_m * m^2 /
#   sum(2^-register). The harmonic mean tames outliers; MAX makes add() idempotent.
# - ACCURACY knob: standard error ~= 1.04/sqrt(m). p=12 -> 1.6%, p=14 -> 0.81%
#   (Redis default, 12 KB), p=16 -> 0.4%. Memory grows linearly in m; error only as
#   sqrt(m), so precision gets expensive fast.
# - Small cardinalities use LINEAR COUNTING (m*ln(m/V) over empty registers V) —
#   the raw formula is biased when the sketch is mostly empty.
# - MERGE = elementwise MAX = UNION, exactly. Per-shard/per-day sketches combine
#   with no re-scan and no key shuffle — the warehouse `HLL_COUNT.MERGE` / Redis
#   `PFMERGE` primitive. (Union is exact-mergeable; INTERSECTION is not.)
# - WHEN NOT TO: exact counts (billing/audit), small cardinalities (a set is
#   smaller+exact), needing the actual members (use a set/Bloom filter), or
#   intersections. HLL answers exactly one question — approximately how many
#   distinct — and unions of it. ~1-2% error is the price for KB-scale counting.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Flajolet, Fusy, Gandouet & Meunier — "HyperLogLog: the analysis of a near-
#   optimal cardinality estimation algorithm" (AofA 2007) — the original paper:
#   the leading-zero estimator, harmonic-mean averaging, alpha_m, and the small/
#   large-range corrections —
#   https://algo.inria.fr/flajolet/Publications/FlFuGaMe07.pdf
# - Heule, Nunkesser & Hall — "HyperLogLog in Practice" (Google, EDBT 2013) — the
#   HLL++ improvements Google/BigQuery ship: 64-bit hashing, sparse representation,
#   and the empirical bias correction —
#   https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/40671.pdf
# - Google Cloud — BigQuery `HLL_COUNT` / `APPROX_COUNT_DISTINCT` docs — the
#   mergeable-sketch functions (INIT / MERGE / MERGE_PARTIAL / EXTRACT) —
#   https://cloud.google.com/bigquery/docs/reference/standard-sql/hll_functions
# - Redis docs — "PFADD / PFCOUNT / PFMERGE" and the HyperLogLog explainer —
#   the 12 KB / 0.81% sketch as a string value —
#   https://redis.io/docs/latest/develop/data-types/probabilistic/hyperloglogs/
# =============================================================================
