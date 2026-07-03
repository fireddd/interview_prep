"""
Exercise — Day 18: URL Shortener (unique key generation at scale)

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement the HARD PART of a URL shortener: a key generator that is unique BY
CONSTRUCTION (no collision check), plus the base62 codec it relies on. Then
compare it against a hash+collision-check approach and prove the counter design
never needs a store read on the write path.

Fill in the stubs, then run this file: tests() asserts the reference works.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why does a COUNTER + base62 key generator need no collision check, while a
    hash-of-URL approach does?
Q2. The shared counter would be a bottleneck at high write rates. How do you keep
    it from being hit on every write, while staying globally unique?
Q3. Why is a Snowflake id (timestamp|machine|seq) attractive vs a central counter,
    and what's the cost?
Q4. base62^7 ~= 3.5e12. At 100M new URLs/day, is 7 characters enough? Show the math.
Q5. The service is ~100:1 read-heavy. Why does cache-aside give a ~99%+ hit rate
    here specifically (what property of keys makes it work)?

--- ANSWERS ---
A1. A monotonic counter yields a distinct integer per URL, so its base62 encoding
    is distinct — uniqueness is guaranteed without reading the store. A hash maps
    different URLs into a fixed space, so two URLs can collide; you must read the
    store to detect the collision and retry (an extra read + a race per write).
A2. Lease ID RANGES (blocks): a server reserves, say, 1000 ids at once by
    advancing the shared counter by 1000, then mints keys locally from that block.
    The counter is touched once per 1000 writes, and disjoint blocks => disjoint
    keys with near-zero coordination.
A3. Snowflake generates unique, time-sortable ids locally with NO central
    coordination (machine_id separates nodes, seq separates same-ms ids). Cost:
    ids are larger => slightly longer keys, and you must manage machine_id
    assignment and clock skew.
A4. 62^7 = 3,521,614,606,208 ~= 3.5e12. 3.5e12 / 100e6 per day = 35,216 days ~=
    96 years. Yes — 7 chars lasts ~a century at that rate (6 chars ~570 days).
A5. Keys are IMMUTABLE once created (a key always maps to the same URL). So after
    the first read, a key stays valid in cache indefinitely; the store only sees
    cold/evicted keys. Immutability is what makes the cache hit rate ~100%.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"


def base62_encode(n: int) -> str:
    """Encode a non-negative int as base62 (0 -> '0')."""
    # TODO(you): repeatedly divmod by 62, map remainder via _ALPHABET, reverse.
    raise NotImplementedError


def base62_decode(s: str) -> int:
    """Inverse of base62_encode."""
    # TODO(you): fold digits: n = n*62 + index(ch).
    raise NotImplementedError


class CounterKeyGenerator:
    """Mint unique keys from a leased id range; unique by construction."""

    def __init__(self, start: int = 1, block_size: int = 1000):
        # TODO(you): track the shared counter, block size, and local lease window.
        raise NotImplementedError

    def next_key(self) -> str:
        # TODO(you): lease a new block when the local window drains; encode id.
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_encode(n: int) -> str:
    if n < 0:
        raise ValueError("non-negative only")
    if n == 0:
        return _ALPHABET[0]
    out = []
    while n:
        n, r = divmod(n, 62)
        out.append(_ALPHABET[r])
    return "".join(reversed(out))


def _ref_decode(s: str) -> int:
    n = 0
    for ch in s:
        n = n * 62 + _ALPHABET.index(ch)
    return n


class _RefCounterGen:
    def __init__(self, start: int = 1, block_size: int = 1000):
        self._next_global = start
        self._block = block_size
        self._local = 0
        self._end = 0

    def _lease(self) -> None:
        self._local = self._next_global
        self._end = self._next_global + self._block
        self._next_global = self._end

    def next_key(self) -> str:
        if self._local >= self._end:
            self._lease()
        id_ = self._local
        self._local += 1
        return _ref_encode(id_)


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # base62 round-trips
    for n in (0, 1, 61, 62, 12345, 3_521_614_606_207):
        assert _ref_decode(_ref_encode(n)) == n

    # 7 chars covers a large id space compactly
    assert len(_ref_encode(3_521_614_606_207)) == 7

    # counter generator: unique by construction, monotonic, no checks
    gen = _RefCounterGen(start=1, block_size=1000)
    keys = [gen.next_key() for _ in range(5000)]
    assert len(set(keys)) == 5000
    ids = [_ref_decode(k) for k in keys]
    assert ids == list(range(1, 5001))

    # two servers leasing disjoint blocks never collide
    a = _RefCounterGen(start=1, block_size=100)
    a._lease()
    b = _RefCounterGen(start=a._next_global, block_size=100)
    b._lease()
    ak = {a.next_key() for _ in range(100)}
    bk = {b.next_key() for _ in range(100)}
    assert ak.isdisjoint(bk)

    # capacity math sanity: 7 chars lasts ~a century at 100M/day
    keyspace = 62 ** 7
    days = keyspace / 100_000_000
    assert days > 30_000  # ~35k days ~= ~96 years


if __name__ == "__main__":
    tests()
    print("All tests passed.")
