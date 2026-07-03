"""
=============================================================================
Day 71 (Distributed LLD): URL Shortener / TinyURL
=============================================================================

The classic 90-minute machine-coding round as run by Google, Amazon, and
Bitly. You build the core of a URL shortener in memory: shorten a long URL to
a compact code, expand a code back to its URL, support custom aliases, enforce
per-code expiry against an injectable clock, and track click analytics. The
headline design decision is how you generate codes: BASE62 over an
incrementing counter (deterministic, collision-free) versus random-and-retry
(hope you don't collide). We make the scheme a Strategy so both are swappable.

Everything is in-memory and deterministic: no DB, no network, no wall-clock.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Build a service that maps long URLs to short codes and back. shorten(long_url)
returns a short code; expand(code) returns the original URL or fails if the
code is missing or expired. Users can request a CUSTOM ALIAS (rejected if
taken). Each mapping can carry a TTL after which it expires. Every successful
expand is counted for analytics (hit count + last-accessed time). Shortening
the same URL for the same owner can be made idempotent (returns the same code).

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. shorten(long_url, owner=None, ttl=None, alias=None) -> code.
2. Codes come from a swappable CodeGenerator Strategy. The default is BASE62
   over a monotonically incrementing id: deterministic and collision-free.
3. Custom alias: use it verbatim; reject with AliasTaken if already in use.
4. expand(code) -> long_url; raise NotFound if missing; treat an expired
   mapping as NotFound (a real service returns 404/410).
5. Per-code expiry evaluated against an INJECTABLE clock (no wall-clock).
6. Click analytics: each successful expand bumps a hit count and records the
   last-accessed time.
7. Idempotent shorten (configurable): the same (owner, long_url) returns the
   SAME code instead of minting a new one.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- In-memory only. No DB, no network, no UI, no external libraries.
- Python 3, standard library only.
- No input(); the demo is fully scripted and unattended.
- Deterministic: an injectable Clock supplies time; code generation is
  deterministic for the base62-counter scheme.

-----------------------------------------------------------------------------
WHY BASE62-OF-COUNTER BEATS RANDOM+RETRY
-----------------------------------------------------------------------------
- A monotonic counter is globally unique by construction, so encoding it in
  base62 ([0-9a-zA-Z]) yields a code that CANNOT collide — zero retries, no
  read-before-write to check uniqueness.
- Random codes must be checked against existing codes and RETRIED on collision;
  as the keyspace fills, the birthday paradox makes collisions (and retries)
  more frequent and latency less predictable.
- Base62 is compact: 62**7 ~ 3.5 trillion codes in 7 chars. The counter also
  gives you a natural creation ordering for free.
- Trade-off: sequential codes are guessable/enumerable. If that matters, keep
  the counter but pass it through a reversible permutation (e.g. Feistel) —
  same collision-free property, non-sequential output. (Extension point.)

-----------------------------------------------------------------------------
CLARIFYING QUESTIONS TO ASK IN THE ROUND
-----------------------------------------------------------------------------
- Are codes global or namespaced per user/domain? (Global here.)
- Should shortening be idempotent per URL, per (user, URL), or always fresh?
  (Configurable; default per-owner idempotent.)
- What is the expiry policy — TTL per code, a global default, or none? (TTL
  per code against an injected clock; None = never expires.)
- What character set / code length? (Base62; length grows with the counter.)
- What happens on expand of an expired/missing code? (Treat both as NotFound;
  a real API returns 404/410.)
- Do we need custom vanity aliases, and are they first-come-first-served?
  (Yes, FCFS; reject if taken.)

-----------------------------------------------------------------------------
OUT OF SCOPE (say this out loud so you don't over-build)
-----------------------------------------------------------------------------
- Persistence, sharding, distributed counter allocation (mention ranges).
- Real HTTP redirects, DNS, CDN, caching layers.
- Auth / user management beyond an opaque owner id.
- Rich analytics (geo, referrer, unique visitors) — hit count only.

-----------------------------------------------------------------------------
LIVE EXTENSIONS the interviewer commonly adds mid-round
-----------------------------------------------------------------------------
- "Add a per-code hit cap (disable after N clicks)."
    -> Store a max_hits on the mapping; expand checks it. Core untouched.
- "Block reserved words as custom aliases (admin, api, login...)."
    -> A blocklist checked in shorten() before accepting an alias.
- "Swap in random code generation."
    -> Provide a RandomCodeGenerator Strategy; the service is unchanged (OCP).

-----------------------------------------------------------------------------
EVALUATION RUBRIC (how the interviewer scores you)
-----------------------------------------------------------------------------
- Working demo:            code runs, prints, and asserts pass.
- Class design & SRP:      CodeGenerator, Mapping, Store, ShortenerService each
                           own one responsibility.
- Extensibility & OCP:     new code schemes / hit caps / blocklists bolt on
                           without editing the service core.
- Correctness & edge cases: alias collision, expiry, missing code, base62
                           monotonicity, idempotent shorten.
- Cleanliness:             clear base62 codec, enums/exceptions, no dead code.

-----------------------------------------------------------------------------
DESIGN (entities + patterns and WHY)
-----------------------------------------------------------------------------
Entities:
  CodeGenerator   - Strategy: id -> code. Base62Counter (default) and
                    RandomCode (with collision retry) implement it.
  Mapping         - one short-code record: code, long_url, owner, created_at,
                    expiry, hits, last_accessed, optional max_hits.
  ShortenerService (Facade) - the single public API. Owns the id counter, the
                    code<->mapping store, the reverse index for idempotency,
                    and the injected clock.

Patterns and why:
  - Strategy : CodeGenerator — swap base62-counter vs random without touching
               the service (OCP). This is THE design axis of the problem.
  - Facade   : ShortenerService — one coherent API over generation + storage.
  - Value-ish object : Mapping — the unit of truth for a code's state.
  - Dependency injection : Clock — expiry is testable and deterministic.

-----------------------------------------------------------------------------
TIME BUDGET (90 minutes)
-----------------------------------------------------------------------------
  0-10  Clarify: code scheme, expiry, idempotency, aliases.
 10-20  Base62 codec + CodeGenerator Strategy; explain counter vs random.
 20-45  Mapping + ShortenerService.shorten (counter, alias, idempotency).
 45-65  expand + expiry against injected clock + analytics.
 65-78  Edge cases: alias taken, missing, expired, monotonic codes.
 78-88  Live extension: per-code hit cap or reserved-word blocklist.
 88-90  Run demo, walk asserts, discuss Feistel/sharded-counter extensions.
=============================================================================
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from itertools import count
from typing import Optional


# ---------------------------------------------------------------------------
# Deterministic clock — expiry is tested against injected time, not wall-clock.
# ---------------------------------------------------------------------------

class Clock:
    """A manual clock in whole seconds. Tests advance it by hand."""

    def __init__(self, now: int = 0):
        self._now = now

    def now(self) -> int:
        return self._now

    def advance(self, seconds: int) -> None:
        if seconds < 0:
            raise ValueError("cannot move time backwards")
        self._now += seconds


# ---------------------------------------------------------------------------
# Base62 codec — the compact alphabet behind short codes.
# ---------------------------------------------------------------------------

_ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
_BASE = len(_ALPHABET)  # 62


def encode_base62(n: int) -> str:
    """Encode a non-negative integer id as a base62 string (0 -> '0')."""
    if n < 0:
        raise ValueError("id must be non-negative")
    if n == 0:
        return _ALPHABET[0]
    digits: list[str] = []
    while n > 0:
        n, rem = divmod(n, _BASE)
        digits.append(_ALPHABET[rem])
    return "".join(reversed(digits))


def decode_base62(code: str) -> int:
    """Inverse of encode_base62 (handy for enumerating / debugging)."""
    n = 0
    for ch in code:
        n = n * _BASE + _ALPHABET.index(ch)
    return n


# ---------------------------------------------------------------------------
# Strategy: how a code is generated. THE design axis of this problem.
# ---------------------------------------------------------------------------

class CodeGenerator(ABC):
    """Strategy for turning a fresh id into a unique short code."""

    @abstractmethod
    def generate(self, new_id: int, is_taken) -> str:
        """Return a unique code. `is_taken(code)->bool` tests collisions."""
        ...


class Base62Counter(CodeGenerator):
    """Encode the monotonic id in base62. Unique by construction: no retries."""

    def generate(self, new_id: int, is_taken) -> str:
        return encode_base62(new_id)  # counter is unique -> code is unique


class RandomCode(CodeGenerator):
    """Random fixed-length codes; MUST check-and-retry on collision.

    Deterministic here via an injected pseudo-random sequence so the demo is
    reproducible — the point is to show the retry loop base62-counter avoids.
    """

    def __init__(self, seq: list[str]):
        self._seq = iter(seq)

    def generate(self, new_id: int, is_taken) -> str:
        for candidate in self._seq:
            if not is_taken(candidate):
                return candidate
        raise RuntimeError("exhausted random candidates (keyspace too full)")


# ---------------------------------------------------------------------------
# Exceptions + Mapping record
# ---------------------------------------------------------------------------

class AliasTaken(Exception):
    """Requested custom alias (or code) already exists."""


class NotFound(Exception):
    """Code does not exist, or has expired / been disabled (404/410)."""


class ReservedAlias(Exception):
    """Requested alias is on the reserved-words blocklist (live extension)."""


@dataclass
class Mapping:
    code: str
    long_url: str
    owner: Optional[str]
    created_at: int
    expires_at: Optional[int] = None      # None => never expires
    hits: int = 0
    last_accessed: Optional[int] = None
    max_hits: Optional[int] = None        # None => unlimited (live extension)

    def is_expired(self, now: int) -> bool:
        return self.expires_at is not None and now >= self.expires_at

    def is_exhausted(self) -> bool:
        return self.max_hits is not None and self.hits >= self.max_hits


# ---------------------------------------------------------------------------
# Facade: ShortenerService — the single public API.
# ---------------------------------------------------------------------------

class ShortenerService:
    def __init__(self, clock: Clock, generator: CodeGenerator,
                 idempotent: bool = True,
                 reserved: Optional[set[str]] = None):
        self._clock = clock
        self._generator = generator
        self._idempotent = idempotent
        self._reserved = reserved or set()
        self._by_code: dict[str, Mapping] = {}
        # Reverse index for idempotent shorten: (owner, long_url) -> code.
        self._by_owner_url: dict[tuple, str] = {}
        self._id_seq = count(1)

    def shorten(self, long_url: str, owner: Optional[str] = None,
                ttl: Optional[int] = None, alias: Optional[str] = None,
                max_hits: Optional[int] = None) -> str:
        # Idempotent shorten: same (owner, url) returns the existing code
        # (only when no custom alias is requested).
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
                # Belt-and-braces: base62-counter never trips this, random can.
                raise AliasTaken(f"generated code {code!r} collided")

        now = self._clock.now()
        mapping = Mapping(
            code=code,
            long_url=long_url,
            owner=owner,
            created_at=now,
            expires_at=(now + ttl) if ttl is not None else None,
            max_hits=max_hits,
        )
        self._by_code[code] = mapping
        self._by_owner_url.setdefault((owner, long_url), code)
        return code

    def expand(self, code: str) -> str:
        mapping = self._by_code.get(code)
        now = self._clock.now()
        if mapping is None or mapping.is_expired(now) or mapping.is_exhausted():
            raise NotFound(f"code {code!r} not found or no longer valid")
        # Analytics: count the hit and stamp last-accessed.
        mapping.hits += 1
        mapping.last_accessed = now
        return mapping.long_url

    def stats(self, code: str) -> Mapping:
        mapping = self._by_code.get(code)
        if mapping is None:
            raise NotFound(f"code {code!r} not found")
        return mapping

    # -- internals ----------------------------------------------------------

    def _is_taken(self, code: str) -> bool:
        return code in self._by_code

    def _accept_alias(self, alias: str) -> str:
        if alias in self._reserved:
            raise ReservedAlias(f"alias {alias!r} is reserved")
        if self._is_taken(alias):
            raise AliasTaken(f"alias {alias!r} is already in use")
        return alias


# ---------------------------------------------------------------------------
# Driver: happy path + edge cases + live extension, all asserted.
# ---------------------------------------------------------------------------

def main() -> None:
    print("=" * 70)
    print("URL Shortener / TinyURL — machine coding demo")
    print("=" * 70)

    clock = Clock(now=1000)
    svc = ShortenerService(clock, Base62Counter(), idempotent=True,
                           reserved={"admin", "api", "login"})

    # --- shorten + round-trip (happy path) ---
    c1 = svc.shorten("https://example.com/very/long/path", owner="alice")
    print(f"\nShortened -> {c1!r}")
    assert svc.expand(c1) == "https://example.com/very/long/path"
    assert svc.stats(c1).hits == 1  # the expand above counted

    # --- BASE62 MONOTONICITY: ids 1,2,3.. -> '1','2','3'.. (deterministic) ---
    c2 = svc.shorten("https://example.com/second", owner="alice")
    c3 = svc.shorten("https://example.com/third", owner="alice")
    print(f"Codes in creation order: {c1}, {c2}, {c3}")
    assert (c1, c2, c3) == ("1", "2", "3")               # counter -> base62
    assert decode_base62(c3) - decode_base62(c1) == 2    # strictly monotonic
    # base62 wraps to a new digit at 62: id 62 -> '10'.
    assert encode_base62(62) == "10"
    assert encode_base62(61) == "Z"

    # --- IDEMPOTENT shorten: same (owner, url) returns the SAME code ---
    c1_again = svc.shorten("https://example.com/very/long/path", owner="alice")
    print(f"Idempotent shorten -> {c1_again!r} (same as first)")
    assert c1_again == c1
    # A different owner shortening the same URL gets its OWN code.
    c_bob = svc.shorten("https://example.com/very/long/path", owner="bob")
    assert c_bob != c1

    # --- CUSTOM ALIAS + collision rejection ---
    vanity = svc.shorten("https://example.com/promo", owner="alice",
                         alias="summer-sale")
    print(f"\nCustom alias -> {vanity!r}")
    assert vanity == "summer-sale"
    assert svc.expand("summer-sale") == "https://example.com/promo"
    taken = None
    try:
        svc.shorten("https://example.com/other", owner="bob",
                    alias="summer-sale")
    except AliasTaken as e:
        taken = e
    print(f"Re-using alias 'summer-sale' -> AliasTaken: {bool(taken)}")
    assert taken is not None

    # --- reserved word blocklist ---
    reserved = None
    try:
        svc.shorten("https://example.com/x", alias="admin")
    except ReservedAlias as e:
        reserved = e
    print(f"Reserved alias 'admin' -> ReservedAlias: {bool(reserved)}")
    assert reserved is not None

    # --- EXPIRY against the injected clock ---
    ephemeral = svc.shorten("https://example.com/temp", owner="alice", ttl=60)
    print(f"\nEphemeral code {ephemeral!r} with ttl=60s")
    assert svc.expand(ephemeral) == "https://example.com/temp"  # still valid
    clock.advance(60)  # now == expires_at -> expired
    missing = None
    try:
        svc.expand(ephemeral)
    except NotFound as e:
        missing = e
    print(f"After ttl elapses, expand -> NotFound: {bool(missing)}")
    assert missing is not None

    # --- missing code -> NotFound ---
    gone = None
    try:
        svc.expand("does-not-exist")
    except NotFound as e:
        gone = e
    assert gone is not None

    # --- LIVE EXTENSION: per-code hit cap disables after N clicks ---
    print("\n--- Live extension: per-code hit cap ---")
    capped = svc.shorten("https://example.com/limited", owner="alice",
                         max_hits=2)
    assert svc.expand(capped) == "https://example.com/limited"   # hit 1
    assert svc.expand(capped) == "https://example.com/limited"   # hit 2
    exhausted = None
    try:
        svc.expand(capped)  # hit 3 -> over the cap
    except NotFound as e:
        exhausted = e
    print(f"Hit cap of 2 reached -> 3rd expand NotFound: {bool(exhausted)}")
    assert exhausted is not None
    assert svc.stats(capped).hits == 2

    # --- swap the Strategy: random code generation (with retry) ---
    print("\n--- Strategy swap: random code generator (check-and-retry) ---")
    # Feed a sequence where the first candidate collides an existing code to
    # prove the retry loop that base62-counter makes unnecessary.
    rnd = ShortenerService(clock, RandomCode(["summer-sale", "xY9",  "xY9"]),
                           idempotent=False)
    rnd.shorten("https://example.com/a", alias="summer-sale")  # occupy 'summer-sale'
    rcode = rnd.shorten("https://example.com/b")  # first pick collides -> retry
    print(f"Random generator skipped the collision -> {rcode!r}")
    assert rcode == "xY9"

    print("\nAll assertions passed. Round-trip, aliases, expiry, analytics OK.")


if __name__ == "__main__":
    main()


"""
=============================================================================
KEY TAKEAWAYS
=============================================================================
1. BASE62-of-a-counter is unique by construction: no collision check, no
   retry, predictable latency. Random codes need check-and-retry and degrade
   as the keyspace fills (birthday paradox). This is THE interview point.
2. Make the code scheme a Strategy (CodeGenerator) so base62-counter, random,
   or a Feistel-permuted counter swap in without touching the service (OCP).
3. Expiry and analytics both hang off an INJECTED clock, so expiry is tested
   deterministically and last-accessed is meaningful without wall-clock.
4. Custom aliases are first-come-first-served: reject taken ones (AliasTaken)
   and reserved words (ReservedAlias) before minting the mapping.
5. Idempotent shorten via a reverse (owner, url) -> code index avoids minting
   duplicate codes for the same intent — a small memoization that mirrors the
   idempotency-key idea from payment APIs.
=============================================================================
"""
