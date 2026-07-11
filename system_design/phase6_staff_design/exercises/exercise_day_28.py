"""
Exercise — Day 28: Naming Tradeoffs Unprompted

Python 3 stdlib only. Deterministic. Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
The staff habit: surface the tradeoff behind each choice BEFORE being asked, in
the shape CHOICE -> what you GIVE UP -> the CONDITION under which you'd choose
differently. Implement (1) `tradeoffs_to_raise(tags)` — given a design's context
tags, the specific tradeoffs to volunteer — and (2) `is_staff_tradeoff(t)` — a
checker that a stated tradeoff has all three parts (an enumeration without the
give-up and the condition is a senior answer).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What is the three-part shape of a staff tradeoff statement?
Q2. Which clause is the staff "tell", and why?
Q3. For a READ-HEAVY system, what tradeoff should you raise unprompted?
Q4. For a system that needs STRONG CONSISTENCY, what's the axis?
Q5. Why volunteer the tradeoff instead of waiting for "why?"

--- ANSWERS ---
A1. CHOICE -> what you're GIVING UP -> the CONDITION under which you'd choose
    differently ("I'd use X, trading A for B; if C changed I'd switch to Y").
A2. The CONDITION ("if X changed, I'd do Y"). It proves you CHOSE rather than
    defaulted — you know the boundary of your decision.
A3. A cache / read-replica: you trade freshness/consistency (stale reads,
    replication lag) for read throughput and latency.
A4. Consistency vs availability (CAP): under a partition you trade availability
    (or write latency, via consensus) for correctness.
A5. Waiting for "why?" makes the interviewer drive (a senior tell). Narrating the
    choice AND its cost in the same breath is the staff signal that you reasoned
    about the system rather than just drawing a correct one.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
Implement:
  tradeoffs_to_raise(tags) -> list[str]
      For each context tag present, return its tradeoff key (see _CATALOG),
      in a stable order, de-duplicated. Unknown tags contribute nothing.
  is_staff_tradeoff(t) -> bool
      t is a dict; True iff it has non-empty "choice", "gives_up", AND
      "condition" — the three-part shape.
"""

from __future__ import annotations

from typing import Dict, List

# context tag -> the tradeoff you should surface unprompted for it
_CATALOG = {
    "read_heavy": "cache/replica: trade freshness (stale reads, lag) for read throughput",
    "write_heavy": "shard by partition key: trade cross-shard queries/txns for write scale",
    "strong_consistency": "consistency vs availability (CAP): trade availability under partition for correctness",
    "spiky": "async queue: trade latency + complexity for burst absorption (backpressure)",
    "multi_region": "consistency posture: trade write latency / global consistency for locality",
    "low_latency": "precompute/denormalize: trade storage + write amplification for O(1) reads",
}
# a stable ordering so the output is deterministic
_ORDER = ["read_heavy", "write_heavy", "strong_consistency", "spiky",
          "multi_region", "low_latency"]


def tradeoffs_to_raise(tags: List[str]) -> List[str]:
    # TODO(you): the tradeoff for each known tag, stable order, de-duped.
    raise NotImplementedError


def is_staff_tradeoff(t: Dict[str, str]) -> bool:
    # TODO(you): True iff choice, gives_up, and condition are all present+non-empty.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_tradeoffs_to_raise(tags):
    present = set(tags)
    return [_CATALOG[t] for t in _ORDER if t in present]


def _ref_is_staff_tradeoff(t):
    return all(t.get(k) for k in ("choice", "gives_up", "condition"))


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # a read-heavy, spiky system: raise exactly the cache and the queue tradeoffs,
    # in the stable order.
    got = _ref_tradeoffs_to_raise(["spiky", "read_heavy"])
    assert got == [_CATALOG["read_heavy"], _CATALOG["spiky"]]      # order normalized
    # strong-consistency system surfaces the CAP tradeoff
    assert _CATALOG["strong_consistency"] in _ref_tradeoffs_to_raise(["strong_consistency"])
    # unknown tags contribute nothing; duplicates de-dupe
    assert _ref_tradeoffs_to_raise(["nonsense"]) == []
    assert _ref_tradeoffs_to_raise(["read_heavy", "read_heavy"]) == [_CATALOG["read_heavy"]]

    # the three-part shape check
    staff = {"choice": "sharded KV store",
             "gives_up": "multi-key transactions & query flexibility",
             "condition": "if we needed ad-hoc analytics I'd add an OLAP path"}
    assert _ref_is_staff_tradeoff(staff) is True
    # missing the CONDITION -> not staff (defaulted, didn't choose)
    assert _ref_is_staff_tradeoff({"choice": "NoSQL", "gives_up": "joins",
                                   "condition": ""}) is False
    # a bare choice with no give-up -> senior
    assert _ref_is_staff_tradeoff({"choice": "NoSQL"}) is False

    # match the student stubs if implemented
    try:
        r = tradeoffs_to_raise(["read_heavy"])
    except NotImplementedError:
        r = None
    if r is not None:
        assert tradeoffs_to_raise(["spiky", "read_heavy"]) == got
        assert is_staff_tradeoff(staff) is True
        assert is_staff_tradeoff({"choice": "NoSQL"}) is False


if __name__ == "__main__":
    tests()
    print("All tests passed.")
