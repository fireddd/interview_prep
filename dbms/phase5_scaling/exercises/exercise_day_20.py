"""
Exercise — Day 20: Partitioning & Sharding (hash routing, reshuffle, hot keys)

Design/simulation exercise. Pure deterministic functions (hashlib), no network.
Fill in the stubs, then check against the reference and run tests().

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement the routing math for a sharded store:
  - stable_hash(key) -> int           : process-stable 64-bit hash (hashlib)
  - hash_shard(key, n) -> int         : shard index in [0, n)
  - reshuffle_fraction(keys, old, new): fraction of keys that change shard when
                                        resharding old -> new under `hash % N`
  - hottest_shard_load(requests, n)   : (shard, count) of the most-loaded shard
                                        for a request stream (skew-aware)
Then implement fan_out_key(key, n) -> list[str] that splits a hot key into n
sub-keys ("{key}#0".."{key}#(n-1)") so its load can spread across shards.

=============================================================================
QUIZ (answer before coding)
=============================================================================
Q1. Range vs hash vs directory sharding — one sentence on when each wins.
Q2. Why is `hash(key) % N` resharding so painful, and what fixes it?
Q3. A perfect hash still melts one shard under load. Why, and how do you fix it?
Q4. What is a partition key, and what makes a GOOD one?
Q5. Why use hashlib instead of Python's built-in hash() for shard routing?

--- ANSWERS ---
A1. Range wins for range scans (contiguous keys together) but hot-spots on
    monotonic keys. Hash wins for even write spread but loses range scans.
    Directory wins for per-key flexibility (pin/relocate a hot tenant) at the
    cost of a lookup hop and a metadata service.
A2. Changing N changes the modulus for almost every key, so ~all data moves at
    once. Consistent hashing or a large fixed set of virtual partitions bounds
    the move to ~1/N of keys.
A3. Skew is in the WORKLOAD, not the keyspace: one hot KEY (a celebrity) always
    routes to a single shard. Fix by fanning the key out with a suffix, caching
    it, or giving it a dedicated shard.
A4. The column(s) used to decide a row's shard. A good one has high cardinality
    and even access (spreads load), and matches your query pattern so common
    queries hit few shards.
A5. Built-in hash(str) is salted per process (PYTHONHASHSEED), so ownership
    would change every run — non-reproducible and untestable. hashlib is stable.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

import hashlib
from collections import Counter


def stable_hash(key: str) -> int:
    # TODO(you): first 8 bytes of sha1(key), big-endian int
    raise NotImplementedError


def hash_shard(key: str, n: int) -> int:
    # TODO(you): stable_hash(key) % n (validate n > 0)
    raise NotImplementedError


def reshuffle_fraction(keys: list[str], old: int, new: int) -> float:
    # TODO(you): fraction of keys whose shard changes going old -> new
    raise NotImplementedError


def hottest_shard_load(requests: list[str], n: int) -> tuple[int, int]:
    # TODO(you): (shard_index, request_count) of the busiest shard
    raise NotImplementedError


def fan_out_key(key: str, n: int) -> list[str]:
    # TODO(you): ["{key}#0", ..., "{key}#(n-1)"]
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_stable_hash(key: str) -> int:
    digest = hashlib.sha1(key.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


def _ref_hash_shard(key: str, n: int) -> int:
    if n <= 0:
        raise ValueError("n must be positive")
    return _ref_stable_hash(key) % n


def _ref_reshuffle_fraction(keys: list[str], old: int, new: int) -> float:
    moved = sum(1 for k in keys
                if _ref_hash_shard(k, old) != _ref_hash_shard(k, new))
    return moved / len(keys)


def _ref_hottest_shard_load(requests: list[str], n: int) -> tuple[int, int]:
    load = Counter(_ref_hash_shard(k, n) for k in requests)
    return load.most_common(1)[0]


def _ref_fan_out_key(key: str, n: int) -> list[str]:
    return [f"{key}#{i}" for i in range(n)]


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # stable + deterministic across calls
    assert _ref_stable_hash("x") == _ref_stable_hash("x")
    assert 0 <= _ref_hash_shard("user:1", 8) < 8

    # even spread of many keys over shards
    keys = [f"user:{i}" for i in range(10_000)]
    dist = Counter(_ref_hash_shard(k, 8) for k in keys)
    assert len(dist) == 8
    ideal = len(keys) / 8
    spread = (max(dist.values()) - min(dist.values())) / ideal
    assert spread < 0.15, spread

    # naive modulo resharding moves the vast majority of keys
    frac = _ref_reshuffle_fraction(keys, 4, 5)
    assert frac > 0.70, frac

    # a hot key concentrates load on one shard
    requests = ["user:celeb"] * 9000 + [f"user:{i}" for i in range(1000)]
    shard, count = _ref_hottest_shard_load(requests, 8)
    assert count >= 9000

    # fan-out spreads the hot key across multiple shards (hottest < 50%)
    fanned = _ref_fan_out_key("user:celeb", 8)
    assert fanned[0] == "user:celeb#0" and len(fanned) == 8
    fan_requests = [fanned[i % 8] for i in range(9000)]
    _, fan_count = _ref_hottest_shard_load(fan_requests, 8)
    assert fan_count / 9000 < 0.50, fan_count / 9000


if __name__ == "__main__":
    tests()
    print("All tests passed.")
