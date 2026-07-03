"""
Machine Coding Exercise — Day 71: URL Shortener / TinyURL
Time limit: 90 minutes

Asked at Google, Amazon, and Bitly.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build the in-memory core of a URL shortener. shorten(long_url) returns a short
code; expand(code) returns the original URL (or fails if missing/expired). The
headline decision is code generation: BASE62 over an incrementing counter
(deterministic, collision-free) via a swappable Strategy. Support custom
aliases (reject if taken), per-code expiry against an injected clock, click
analytics, and idempotent shorten.

-----------------------------------------------------------------------------
REQUIREMENTS
-----------------------------------------------------------------------------
1. shorten(long_url, owner=None, ttl=None, alias=None) -> code.
2. Codes from a CodeGenerator Strategy; default = base62 of a monotonic id.
3. Custom alias used verbatim; reject with AliasTaken if already in use.
4. expand(code) -> long_url; raise NotFound if missing OR expired.
5. Per-code expiry evaluated against an injected Clock (no wall-clock).
6. Analytics: each successful expand bumps hits + records last-accessed.
7. Idempotent shorten: same (owner, long_url) returns the SAME code.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- In-memory only; Python 3 stdlib only; no DB/UI/network; no input().
- Deterministic: injected Clock; base62-counter is deterministic.

-----------------------------------------------------------------------------
EXTENSION REQUIREMENT (implement this too)
-----------------------------------------------------------------------------
- Per-code hit cap: shorten(..., max_hits=N) disables the code after N
  successful expands (further expand -> NotFound).

-----------------------------------------------------------------------------
RUBRIC
-----------------------------------------------------------------------------
- Working demo (tests pass) | SRP split (generator/mapping/service) | OCP via
  CodeGenerator Strategy | correctness (alias collision, expiry, missing,
  base62 monotonicity, idempotent shorten, hit cap) | cleanliness (clean
  base62 codec, clear exceptions, no dead code).

=============================================================================
QUIZ (answer before coding)
=============================================================================
Q1: Why does base62-of-a-counter beat random+retry for code generation?
Q2: What does encode_base62 map ids 61 and 62 to, and why does the length grow?
Q3: How do you make shorten idempotent, and what is the index key?
Q4: How is expiry made deterministic and testable?
Q5: Which pattern lets you replace base62-counter with random generation
    without editing the service, and what property does the service depend on?

Answers:
A1: A monotonic counter is unique by construction, so its base62 encoding
    cannot collide — no read-before-write, no retry, predictable latency.
    Random codes must check for collisions and retry, and collisions grow as
    the keyspace fills (birthday paradox).
A2: 61 -> 'Z' (last single-digit symbol) and 62 -> '10' (carry into a new
    digit). Length grows because base62 is positional: every 62x more ids adds
    one character (62**n codes in n chars).
A3: Keep a reverse index (owner, long_url) -> code; on shorten, return the
    existing code if the key is present instead of minting a new one.
A4: Time comes from an injected Clock; a mapping stores expires_at = created +
    ttl, and expand treats now >= expires_at as NotFound. Tests advance the
    clock by hand — no wall-clock, no sleep.
A5: Strategy (CodeGenerator). The service depends only on the abstract
    generate(id, is_taken) method, so any scheme plugs in (OCP).
=============================================================================
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from itertools import count
from typing import Optional


# ===========================================================================
# YOUR CODE — fill in the stubs. Run this file; tests() must pass.
# ===========================================================================

class Clock:
    def __init__(self, now: int = 0):
        self._now = now

    def now(self) -> int:
        raise NotImplementedError  # TODO(you)

    def advance(self, seconds: int) -> None:
        raise NotImplementedError  # TODO(you)


_ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"


def encode_base62(n: int) -> str:
    # TODO(you): encode a non-negative int as base62 (0 -> '0').
    raise NotImplementedError


class AliasTaken(Exception):
    pass


class NotFound(Exception):
    pass


class CodeGenerator(ABC):
    @abstractmethod
    def generate(self, new_id: int, is_taken) -> str:
        ...


class Base62Counter(CodeGenerator):
    def generate(self, new_id: int, is_taken) -> str:
        # TODO(you): encode the id in base62 (unique -> no retry needed).
        raise NotImplementedError


@dataclass
class Mapping:
    code: str
    long_url: str
    owner: Optional[str]
    created_at: int
    expires_at: Optional[int] = None
    hits: int = 0
    last_accessed: Optional[int] = None
    max_hits: Optional[int] = None


class ShortenerService:
    def __init__(self, clock: Clock, generator: CodeGenerator,
                 idempotent: bool = True):
        # TODO(you): clock, generator, idempotent flag, by_code store,
        # (owner,url)->code reverse index, id counter.
        raise NotImplementedError

    def shorten(self, long_url: str, owner: Optional[str] = None,
                ttl: Optional[int] = None, alias: Optional[str] = None,
                max_hits: Optional[int] = None) -> str:
        # TODO(you): idempotent lookup when no alias; accept/reject alias;
        # else generate a code; build a Mapping with expiry; index it.
        raise NotImplementedError

    def expand(self, code: str) -> str:
        # TODO(you): NotFound if missing/expired/exhausted; else bump hits +
        # last_accessed and return the long url.
        raise NotImplementedError

    def stats(self, code: str) -> Mapping:
        raise NotImplementedError  # TODO(you)


# ===========================================================================
# REFERENCE SOLUTION (don't peek until done)
# ===========================================================================

def _install_reference_solution() -> dict:
    """Return a namespace of fully-working reference classes for the tests."""

    class Clock:
        def __init__(self, now=0):
            self._now = now

        def now(self):
            return self._now

        def advance(self, seconds):
            if seconds < 0:
                raise ValueError("no backwards time")
            self._now += seconds

    ALPHABET = _ALPHABET
    BASE = len(ALPHABET)

    def encode_base62(n):
        if n < 0:
            raise ValueError("id must be non-negative")
        if n == 0:
            return ALPHABET[0]
        out = []
        while n > 0:
            n, rem = divmod(n, BASE)
            out.append(ALPHABET[rem])
        return "".join(reversed(out))

    def decode_base62(code):
        n = 0
        for ch in code:
            n = n * BASE + ALPHABET.index(ch)
        return n

    class AliasTaken(Exception):
        pass

    class NotFound(Exception):
        pass

    class ReservedAlias(Exception):
        pass

    class CodeGenerator(ABC):
        @abstractmethod
        def generate(self, new_id, is_taken):
            ...

    class Base62Counter(CodeGenerator):
        def generate(self, new_id, is_taken):
            return encode_base62(new_id)

    class RandomCode(CodeGenerator):
        def __init__(self, seq):
            self._seq = iter(seq)

        def generate(self, new_id, is_taken):
            for cand in self._seq:
                if not is_taken(cand):
                    return cand
            raise RuntimeError("exhausted candidates")

    @dataclass
    class Mapping:
        code: str
        long_url: str
        owner: Optional[str]
        created_at: int
        expires_at: Optional[int] = None
        hits: int = 0
        last_accessed: Optional[int] = None
        max_hits: Optional[int] = None

        def is_expired(self, now):
            return self.expires_at is not None and now >= self.expires_at

        def is_exhausted(self):
            return self.max_hits is not None and self.hits >= self.max_hits

    class ShortenerService:
        def __init__(self, clock, generator, idempotent=True, reserved=None):
            self._clock = clock
            self._generator = generator
            self._idempotent = idempotent
            self._reserved = reserved or set()
            self._by_code = {}
            self._by_owner_url = {}
            self._id_seq = count(1)

        def _is_taken(self, code):
            return code in self._by_code

        def _accept_alias(self, alias):
            if alias in self._reserved:
                raise ReservedAlias(f"{alias} reserved")
            if self._is_taken(alias):
                raise AliasTaken(f"{alias} taken")
            return alias

        def shorten(self, long_url, owner=None, ttl=None, alias=None,
                    max_hits=None):
            if self._idempotent and alias is None:
                existing = self._by_owner_url.get((owner, long_url))
                if existing is not None:
                    return existing
            if alias is not None:
                code = self._accept_alias(alias)
            else:
                new_id = next(self._id_seq)
                code = self._generator.generate(new_id, self._is_taken)
                if self._is_taken(code):
                    raise AliasTaken(f"generated {code} collided")
            now = self._clock.now()
            m = Mapping(code, long_url, owner, now,
                        (now + ttl) if ttl is not None else None,
                        max_hits=max_hits)
            self._by_code[code] = m
            self._by_owner_url.setdefault((owner, long_url), code)
            return code

        def expand(self, code):
            m = self._by_code.get(code)
            now = self._clock.now()
            if m is None or m.is_expired(now) or m.is_exhausted():
                raise NotFound(f"{code} invalid")
            m.hits += 1
            m.last_accessed = now
            return m.long_url

        def stats(self, code):
            m = self._by_code.get(code)
            if m is None:
                raise NotFound(f"{code} missing")
            return m

    return {
        "Clock": Clock, "encode_base62": encode_base62,
        "decode_base62": decode_base62, "AliasTaken": AliasTaken,
        "NotFound": NotFound, "ReservedAlias": ReservedAlias,
        "Base62Counter": Base62Counter, "RandomCode": RandomCode,
        "ShortenerService": ShortenerService,
    }


# ===========================================================================
# TESTS
# ===========================================================================

def tests() -> None:
    ns = _install_reference_solution()
    Clock = ns["Clock"]
    encode_base62 = ns["encode_base62"]
    decode_base62 = ns["decode_base62"]
    AliasTaken = ns["AliasTaken"]
    NotFound = ns["NotFound"]
    ReservedAlias = ns["ReservedAlias"]
    Base62Counter = ns["Base62Counter"]
    RandomCode = ns["RandomCode"]
    ShortenerService = ns["ShortenerService"]

    # base62 codec + monotonicity
    assert encode_base62(0) == "0"
    assert encode_base62(61) == "Z"
    assert encode_base62(62) == "10"
    assert decode_base62("10") == 62

    clock = Clock(1000)
    svc = ShortenerService(clock, Base62Counter(), idempotent=True,
                           reserved={"admin", "api"})

    # round-trip + analytics
    c1 = svc.shorten("https://ex.com/a", owner="alice")
    assert svc.expand(c1) == "https://ex.com/a"
    assert svc.stats(c1).hits == 1

    # monotonic codes in creation order
    c2 = svc.shorten("https://ex.com/b", owner="alice")
    c3 = svc.shorten("https://ex.com/c", owner="alice")
    assert (c1, c2, c3) == ("1", "2", "3")

    # idempotent shorten: same (owner,url) -> same code; other owner -> new
    assert svc.shorten("https://ex.com/a", owner="alice") == c1
    assert svc.shorten("https://ex.com/a", owner="bob") != c1

    # custom alias + collision rejection
    assert svc.shorten("https://ex.com/promo", alias="sale") == "sale"
    assert svc.expand("sale") == "https://ex.com/promo"
    taken = False
    try:
        svc.shorten("https://ex.com/x", alias="sale")
    except AliasTaken:
        taken = True
    assert taken

    # reserved alias blocked
    reserved = False
    try:
        svc.shorten("https://ex.com/y", alias="admin")
    except ReservedAlias:
        reserved = True
    assert reserved

    # expiry against injected clock
    eph = svc.shorten("https://ex.com/temp", owner="alice", ttl=60)
    assert svc.expand(eph) == "https://ex.com/temp"
    clock.advance(60)
    expired = False
    try:
        svc.expand(eph)
    except NotFound:
        expired = True
    assert expired

    # missing code
    missing = False
    try:
        svc.expand("nope")
    except NotFound:
        missing = True
    assert missing

    # extension: per-code hit cap
    capped = svc.shorten("https://ex.com/limited", owner="alice", max_hits=2)
    assert svc.expand(capped) == "https://ex.com/limited"
    assert svc.expand(capped) == "https://ex.com/limited"
    over = False
    try:
        svc.expand(capped)
    except NotFound:
        over = True
    assert over
    assert svc.stats(capped).hits == 2

    # Strategy swap: random generator retries past a collision. Occupy a code
    # via an alias, then let the random scheme skip it on its first pick.
    rnd = ShortenerService(clock, RandomCode(["sale", "zzz"]),
                           idempotent=False)
    rnd.shorten("https://ex.com/occupy", alias="sale")
    assert rnd.shorten("https://ex.com/rand") == "zzz"


if __name__ == "__main__":
    tests()
    print("All tests passed.")
