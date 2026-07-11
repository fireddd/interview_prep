"""
Exercise — Day 15: Token Efficiency & Cost Engineering

Python 3 stdlib only. Deterministic. Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
The unit metric is COST PER TASK = tokens billed x price. Prompt caching is a
PREFIX match: a cache READ costs ~0.1x input price, the first WRITE ~1.25x, and
break-even is ~2 requests. The #1 cost bug is a SILENT INVALIDATOR — a
timestamp/UUID in the cached prefix — which forces a fresh write every turn
(cache_read == 0), worse than no caching. Model all of this.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What's the unit metric, and why are naive agents expensive?
Q2. How does prompt caching work, and what is the invariant?
Q3. Cache read multiplier, first-write multiplier, and break-even?
Q4. The #1 caching cost bug, and how do you detect it?
Q5. Two cost levers beyond caching.

--- ANSWERS ---
A1. COST PER TASK = tokens billed x price. An agent re-sends its growing history
    every turn, so a naive loop is quadratic in cost.
A2. A PREFIX match: cache a prefix, read it cheap (~0.1x) next time; first write
    ~1.25x. Invariant: any byte change ANYWHERE in the prefix invalidates
    everything after it. Freeze the prefix (system + tools); volatile content last.
A3. Read ~0.1x input price, first write ~1.25x, break-even ~2 requests
    (1.25 + 0.1 = 1.35 < 2.0).
A4. A SILENT INVALIDATOR in the prefix — a timestamp/UUID/unsorted-JSON/tool
    reorder. It forces a fresh write every turn; detect by asserting cache_read>0.
A5. CONTEXT MANAGEMENT (compaction/editing shrink the resent tail), MODEL/EFFORT
    SELECTION, TOKEN BUDGETS, BATCHING (~50% off), concise structured OUTPUT.

=============================================================================
YOUR TASK (fill in the stub)
=============================================================================
`prices` = {"input": <$/token>, "output": <$/token>,
            "cache_read": 0.1x input, "cache_write": 1.25x input}.
1. cost_per_task(input_tokens, output_tokens, prices): plain uncached cost =
   input_tokens*input + output_tokens*output.
2. cached_prefix_cost(prefix_tokens, n_requests, prices): serve `prefix_tokens`
   across `n_requests` requests with caching — the FIRST is a write (1.25x),
   the rest are reads (0.1x). Return total prefix cost.
3. break_even_requests(prices): the smallest n>=1 where cached prefix cost
   (per unit prefix) beats sending the prefix uncached n times. Should be ~2.
4. effective_prefix_cost(prefix_tokens, n_requests, prices, invalidated):
   if `invalidated` is True (a timestamp/UUID in the prefix), cache_read is
   never hit — EVERY request pays a fresh write (1.25x). Return total.
"""

from __future__ import annotations

from typing import Dict


def cost_per_task(input_tokens: int, output_tokens: int,
                  prices: Dict[str, float]) -> float:
    raise NotImplementedError


def cached_prefix_cost(prefix_tokens: int, n_requests: int,
                       prices: Dict[str, float]) -> float:
    raise NotImplementedError


def break_even_requests(prices: Dict[str, float]) -> int:
    raise NotImplementedError


def effective_prefix_cost(prefix_tokens: int, n_requests: int,
                          prices: Dict[str, float], invalidated: bool) -> float:
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_cost_per_task(input_tokens, output_tokens, prices):
    return input_tokens * prices["input"] + output_tokens * prices["output"]


def _ref_cached_prefix_cost(prefix_tokens, n_requests, prices):
    if n_requests <= 0:
        return 0.0
    write = prefix_tokens * prices["cache_write"]
    reads = prefix_tokens * prices["cache_read"] * (n_requests - 1)
    return write + reads


def _ref_uncached_prefix_cost(prefix_tokens, n_requests, prices):
    return prefix_tokens * prices["input"] * n_requests


def _ref_break_even_requests(prices):
    n = 1
    while n < 1000:
        cached = _ref_cached_prefix_cost(1.0, n, prices)
        uncached = _ref_uncached_prefix_cost(1.0, n, prices)
        if cached < uncached:
            return n
        n += 1
    return n


def _ref_effective_prefix_cost(prefix_tokens, n_requests, prices, invalidated):
    if invalidated:
        # silent invalidator: every request is a fresh write, no reads
        return prefix_tokens * prices["cache_write"] * n_requests
    return _ref_cached_prefix_cost(prefix_tokens, n_requests, prices)


# =============================================================================
# TESTS
# =============================================================================

def _prices():
    inp = 3e-6  # $3 / 1M input tokens
    return {"input": inp, "output": 15e-6,
            "cache_read": 0.1 * inp, "cache_write": 1.25 * inp}


def tests() -> None:
    p = _prices()

    # cost per task = tokens x price
    c = _ref_cost_per_task(1000, 200, p)
    assert abs(c - (1000 * p["input"] + 200 * p["output"])) < 1e-18

    # break-even is 2 requests (1.25x write + 0.1x read = 1.35x < 2.0x)
    assert _ref_break_even_requests(p) == 2

    # after break-even, caching beats uncached for a big looping prefix
    prefix = 10000
    n = 20
    cached = _ref_cached_prefix_cost(prefix, n, p)
    uncached = _ref_uncached_prefix_cost(prefix, n, p)
    assert cached < uncached                       # 20 reuses -> caching wins big
    # sanity: cached ~ (1.25 + 0.1*19) writes-equivalent vs 20 full prices
    assert cached < uncached * 0.25

    # single request: caching is WORSE (you only pay the 1.25x write)
    assert _ref_cached_prefix_cost(prefix, 1, p) > \
        _ref_uncached_prefix_cost(prefix, 1, p)

    # SILENT INVALIDATOR: a timestamp/UUID in the prefix kills cache_read.
    # Every request re-pays a fresh write -> worse than clean caching, and
    # worse even than uncached (1.25x > 1.0x per request).
    clean = _ref_effective_prefix_cost(prefix, n, p, invalidated=False)
    broken = _ref_effective_prefix_cost(prefix, n, p, invalidated=True)
    assert broken > clean                          # invalidator kills savings
    assert broken > uncached                       # worse than no caching at all
    # cache_read never hit: broken == n fresh writes
    assert abs(broken - prefix * p["cache_write"] * n) < 1e-18


if __name__ == "__main__":
    tests()
    print("All tests passed.")
