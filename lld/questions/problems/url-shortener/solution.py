"""URL Shortener: base62 codes, custom aliases, collision handling and click analytics.

Central abstraction: `Base62` turns an integer id into the short code and back, and a
`CodeStrategy` decides which integer (or digest) a URL gets. Three strategies ship —
plain sequential, a multiplicatively scrambled sequence that is still perfectly
invertible, and a content hash with collision retry — because "how do you stop people
enumerating your links" is the follow-up this problem always produces. Analytics is a
second seam so recording a click can be exact, sampled or switched off entirely.
Patterns: Strategy, Value Object, Registry, injected clock.
"""

from __future__ import annotations

import hashlib
import re
import threading
import time
from abc import ABC, abstractmethod
from collections import Counter
from dataclasses import dataclass
from typing import Callable


# --------------------------------------------------------------------------------------
# Errors
# --------------------------------------------------------------------------------------
class ShortenerError(Exception):
    """Base class for shortener failures."""


class InvalidUrlError(ShortenerError):
    """The long URL is not something worth storing."""


class InvalidAliasError(ShortenerError):
    """A custom alias failed validation or hit the reserved list."""


class AliasTakenError(ShortenerError):
    """The requested alias already points somewhere else."""


class CodeNotFoundError(ShortenerError):
    """No link with that code."""


class LinkExpiredError(ShortenerError):
    """The link existed but its time-to-live has passed."""


class CodeExhaustionError(ShortenerError):
    """The strategy could not find a free code within its retry budget."""


# --------------------------------------------------------------------------------------
# Base62: the core encoding
# --------------------------------------------------------------------------------------
class Base62:
    """Integer to short string and back.

    62 symbols because URLs are case-sensitive and alphanumerics survive copy-paste,
    logging and double-clicking. Six characters give 62^6 ~ 5.7e10 codes, which is
    comfortably more links than anyone will ever create; seven gives 3.5e12.
    """

    ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    BASE = len(ALPHABET)
    _INDEX = {char: value for value, char in enumerate(ALPHABET)}

    @classmethod
    def encode(cls, number: int, width: int = 1) -> str:
        if number < 0:
            raise ShortenerError("base62 encodes non-negative integers only")
        digits: list[str] = []
        while number:
            number, remainder = divmod(number, cls.BASE)
            digits.append(cls.ALPHABET[remainder])
        code = "".join(reversed(digits)) or cls.ALPHABET[0]
        return code.rjust(width, cls.ALPHABET[0])

    @classmethod
    def decode(cls, code: str) -> int:
        value = 0
        for char in code:
            digit = cls._INDEX.get(char)
            if digit is None:
                raise InvalidAliasError(f"{char!r} is not a base62 digit")
            value = value * cls.BASE + digit
        return value


# --------------------------------------------------------------------------------------
# Code strategies (seam #1)
# --------------------------------------------------------------------------------------
class CodeStrategy(ABC):
    """Produces a candidate short code. The service owns uniqueness; this owns shape."""

    name: str = "strategy"

    @abstractmethod
    def next_code(self, url: str, attempt: int) -> str: ...


class SequentialBase62(CodeStrategy):
    """Base62 of a counter. Dense, collision-free, and trivially enumerable.

    Perfect for internal links where enumeration is harmless, and a privacy incident
    waiting to happen for anything else: `AbC1` implies `AbC2`.
    """

    name = "sequential"

    def __init__(self, start: int = 1, width: int = 6) -> None:
        self._counter = start
        self._width = width
        self._lock = threading.Lock()

    def next_code(self, url: str, attempt: int) -> str:
        with self._lock:  # the counter is the only shared mutable state in here
            value = self._counter
            self._counter += 1
        return Base62.encode(value, self._width)


class ScrambledBase62(CodeStrategy):
    """Sequential ids, non-sequential codes, still perfectly invertible.

    Multiply the id by a constant coprime to the code space, modulo that space. Because
    the multiplier is invertible mod 62^width, every id maps to a distinct code — no
    collisions, ever — and `unscramble` recovers the id, so a code carries its own
    database key. This is the cheap answer to enumeration; the strong one is encrypting
    the counter with a block cipher over the same domain.
    """

    name = "scrambled"
    MULTIPLIER = 1_580_030_173  # odd, not a factor of 62^width, so invertible

    def __init__(self, start: int = 1, width: int = 6) -> None:
        self._counter = start
        self._width = width
        self._modulus = Base62.BASE**width
        self._inverse = pow(self.MULTIPLIER, -1, self._modulus)
        self._lock = threading.Lock()

    def next_code(self, url: str, attempt: int) -> str:
        with self._lock:
            value = self._counter
            self._counter += 1
        return Base62.encode((value * self.MULTIPLIER) % self._modulus, self._width)

    def unscramble(self, code: str) -> int:
        """Recover the id a code was minted from. Handy for sharding and debugging."""
        return (Base62.decode(code) * self._inverse) % self._modulus


class HashBase62(CodeStrategy):
    """Digest of the URL, rendered base62. Same URL in, same code out.

    Gives idempotent shortening for free — a client retrying a request gets the same
    code rather than a second link — at the cost of genuine collisions, which is why
    `attempt` salts the digest and the service retries.
    """

    name = "hash"

    def __init__(self, width: int = 7) -> None:
        self._width = width
        self._space = Base62.BASE**width

    def next_code(self, url: str, attempt: int) -> str:
        payload = url if attempt == 0 else f"{url}#{attempt}"
        digest = int.from_bytes(hashlib.sha256(payload.encode()).digest()[:8], "big")
        return Base62.encode(digest % self._space, self._width)


class ShardedSequentialBase62(SequentialBase62):
    """Ids congruent to `shard` mod `shards`, so N hosts mint codes without coordination.

    The distributed answer that does not need a central counter: each host owns a
    residue class. Codes stay dense-ish and every host is independently collision-free.
    """

    name = "sharded"

    def __init__(self, shard: int, shards: int, width: int = 6) -> None:
        if not 0 <= shard < shards:
            raise ShortenerError(f"shard {shard} out of range for {shards} shards")
        super().__init__(start=shard, width=width)
        self._stride = shards

    def next_code(self, url: str, attempt: int) -> str:
        with self._lock:
            value = self._counter
            self._counter += self._stride
        return Base62.encode(value, self._width)


# --------------------------------------------------------------------------------------
# Entities
# --------------------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class ClickEvent:
    """One resolution. Frozen, because analytics must not be able to edit history."""

    code: str
    at: float
    referrer: str
    device: str

    @property
    def day(self) -> int:
        return int(self.at // 86_400)


@dataclass(frozen=True, slots=True)
class ClickReport:
    total: int
    by_referrer: dict[str, int]
    by_device: dict[str, int]
    by_day: dict[int, int]
    estimated: bool = False

    @property
    def top_referrer(self) -> str:
        return max(self.by_referrer, key=lambda k: self.by_referrer[k], default="none")


@dataclass(slots=True)
class ShortLink:
    code: str
    long_url: str
    owner: str
    created_at: float
    expires_at: float | None = None
    custom: bool = False
    clicks: int = 0

    def is_expired(self, now: float) -> bool:
        return self.expires_at is not None and now >= self.expires_at


# --------------------------------------------------------------------------------------
# Analytics (seam #2)
# --------------------------------------------------------------------------------------
class AnalyticsSink(ABC):
    """Where click events go. Deliberately separable: the redirect must not depend on it."""

    name: str = "analytics"

    @abstractmethod
    def record(self, event: ClickEvent) -> None: ...

    @abstractmethod
    def report(self, code: str) -> ClickReport: ...


class NullAnalytics(AnalyticsSink):
    """Privacy mode, or a load-shedding fallback. The redirect still works."""

    name = "null"

    def record(self, event: ClickEvent) -> None:
        return None

    def report(self, code: str) -> ClickReport:
        return ClickReport(0, {}, {}, {})


class InMemoryAnalytics(AnalyticsSink):
    """Exact counts, bucketed by referrer, device and day.

    Its own lock, not the service's: click recording is far hotter than link creation and
    should never contend with it.
    """

    name = "in-memory"

    def __init__(self) -> None:
        self._referrers: dict[str, Counter[str]] = {}
        self._devices: dict[str, Counter[str]] = {}
        self._days: dict[str, Counter[int]] = {}
        self._totals: Counter[str] = Counter()
        self._lock = threading.Lock()

    def record(self, event: ClickEvent) -> None:
        with self._lock:
            self._totals[event.code] += 1
            self._referrers.setdefault(event.code, Counter())[event.referrer] += 1
            self._devices.setdefault(event.code, Counter())[event.device] += 1
            self._days.setdefault(event.code, Counter())[event.day] += 1

    def report(self, code: str) -> ClickReport:
        with self._lock:
            return ClickReport(
                total=self._totals.get(code, 0),
                by_referrer=dict(self._referrers.get(code, Counter())),
                by_device=dict(self._devices.get(code, Counter())),
                by_day=dict(self._days.get(code, Counter())),
            )


class SamplingAnalytics(AnalyticsSink):
    """Records one click in `rate` and scales the totals back up.

    The trade every high-volume analytics pipeline makes: exact counts on a hot link cost
    more than they are worth, and an estimate within a percent is enough to draw a graph.
    Deterministic here (every Nth) rather than random, so tests can assert on it.
    """

    name = "sampling"

    def __init__(self, rate: int = 10) -> None:
        if rate < 1:
            raise ShortenerError("sampling rate must be >= 1")
        self.rate = rate
        self._inner = InMemoryAnalytics()
        self._seen: Counter[str] = Counter()
        self._lock = threading.Lock()

    def record(self, event: ClickEvent) -> None:
        with self._lock:
            self._seen[event.code] += 1
            sampled = self._seen[event.code] % self.rate == 0
        if sampled:
            self._inner.record(event)

    def report(self, code: str) -> ClickReport:
        exact = self._inner.report(code)
        scale = self.rate
        return ClickReport(
            total=exact.total * scale,
            by_referrer={k: v * scale for k, v in exact.by_referrer.items()},
            by_device={k: v * scale for k, v in exact.by_device.items()},
            by_day={k: v * scale for k, v in exact.by_day.items()},
            estimated=True,
        )


# --------------------------------------------------------------------------------------
# Service
# --------------------------------------------------------------------------------------
class UrlShortener:
    """Shorten, resolve, and report.

    Thread safety: one `Lock` over the code map. The contended operations are code
    allocation (two shorteners must not be handed the same code) and the per-link click
    counter. Analytics keeps its own lock so the hot redirect path does not serialise
    behind link creation, and the click event is recorded *outside* the service lock.
    """

    ALIAS_PATTERN = re.compile(r"^[A-Za-z0-9_-]{3,32}$")
    RESERVED = frozenset({"api", "admin", "login", "signup", "stats", "static", "health"})
    MAX_ATTEMPTS = 5

    def __init__(
        self,
        *,
        domain: str = "sho.rt",
        strategy: CodeStrategy | None = None,
        analytics: AnalyticsSink | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.domain = domain
        self._strategy = strategy or ScrambledBase62()
        self._analytics = analytics or InMemoryAnalytics()
        self._clock = clock
        self._links: dict[str, ShortLink] = {}
        self._by_url: dict[tuple[str, str], str] = {}  # (owner, url) -> code, for idempotency
        self._lock = threading.Lock()
        self.collisions = 0

    # -- write -------------------------------------------------------------------------
    def shorten(
        self,
        long_url: str,
        *,
        owner: str = "anonymous",
        alias: str | None = None,
        ttl: float | None = None,
        reuse: bool = True,
    ) -> ShortLink:
        url = self._normalise(long_url)
        now = self._clock()
        with self._lock:
            if alias is None and reuse:
                existing = self._by_url.get((owner, url))
                if existing is not None and not self._links[existing].is_expired(now):
                    return self._links[existing]  # idempotent: same owner, same URL
            code = self._allocate(url, alias, owner, now)
            link = ShortLink(
                code=code,
                long_url=url,
                owner=owner,
                created_at=now,
                expires_at=None if ttl is None else now + ttl,
                custom=alias is not None,
            )
            self._links[code] = link
            self._by_url.setdefault((owner, url), code)
            return link

    def _allocate(self, url: str, alias: str | None, owner: str, now: float) -> str:
        """Caller holds the lock. Custom aliases are validated; generated ones retried."""
        if alias is not None:
            if not self.ALIAS_PATTERN.match(alias):
                raise InvalidAliasError(f"{alias!r} must be 3-32 chars of [A-Za-z0-9_-]")
            if alias.lower() in self.RESERVED:
                raise InvalidAliasError(f"{alias!r} is a reserved path")
            if alias in self._links:
                raise AliasTakenError(f"{alias!r} is already in use")
            return alias
        for attempt in range(self.MAX_ATTEMPTS):
            candidate = self._strategy.next_code(url, attempt)
            existing = self._links.get(candidate)
            if existing is None:
                return candidate
            if existing.is_expired(now):
                self._drop_link(candidate, existing)  # dead link: the code is free again
                return candidate
            if existing.long_url == url and existing.owner == owner:
                return candidate  # hash strategy re-deriving this owner's own code
            self.collisions += 1
        raise CodeExhaustionError(
            f"{self._strategy.name} strategy could not find a free code in "
            f"{self.MAX_ATTEMPTS} attempts"
        )

    def delete(self, code: str, *, requester: str) -> None:
        with self._lock:
            link = self._links.get(code)
            if link is None:
                raise CodeNotFoundError(code)
            if link.owner != requester:
                raise ShortenerError(f"{requester} does not own {code}")
            self._drop_link(code, link)

    def _drop_link(self, code: str, link: ShortLink) -> None:
        """Drop a link and every index that points at it. Caller holds the lock.

        The two structures must die together. Dropping `_links` alone leaves
        `_by_url` pointing at a code that no longer exists, and the next `shorten`
        of that URL by that owner indexes a missing key.
        """
        self._links.pop(code, None)
        if self._by_url.get((link.owner, link.long_url)) == code:
            del self._by_url[(link.owner, link.long_url)]

    # -- read --------------------------------------------------------------------------
    def resolve(self, code: str, *, referrer: str = "direct", device: str = "desktop") -> str:
        """The hot path. Lookup and counter under the lock, analytics outside it."""
        now = self._clock()
        with self._lock:
            link = self._links.get(code)
            if link is None:
                raise CodeNotFoundError(code)
            if link.is_expired(now):
                self._drop_link(code, link)
                raise LinkExpiredError(f"{code} expired at {link.expires_at:.0f}")
            link.clicks += 1
            target = link.long_url
        self._analytics.record(ClickEvent(code, now, referrer, device))
        return target

    def peek(self, code: str) -> ShortLink:
        """Resolve without counting a click, for previews and moderation."""
        with self._lock:
            link = self._links.get(code)
            if link is None:
                raise CodeNotFoundError(code)
            return link

    def stats(self, code: str) -> ClickReport:
        return self._analytics.report(code)

    def short_url(self, link: ShortLink) -> str:
        return f"https://{self.domain}/{link.code}"

    def __len__(self) -> int:
        with self._lock:
            return len(self._links)

    # -- helpers -----------------------------------------------------------------------
    @staticmethod
    def _normalise(url: str) -> str:
        """Canonicalise before hashing or deduping, or the same page gets two codes."""
        candidate = url.strip()
        if not candidate.lower().startswith(("http://", "https://")):
            raise InvalidUrlError(f"{url!r} must be an absolute http(s) URL")
        scheme, _, rest = candidate.partition("://")
        host, slash, path = rest.partition("/")
        normalised = f"{scheme.lower()}://{host.lower()}"
        return f"{normalised}{slash}{path}".rstrip("/") if path else normalised


# --------------------------------------------------------------------------------------
# Demo
# --------------------------------------------------------------------------------------
class FakeClock:
    __slots__ = ("now",)

    def __init__(self, start: float = 1_700_000_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def demo() -> None:
    print("== Base62 round-trips ==")
    samples = {v: Base62.encode(v, width=6) for v in (61, 62, 3843, 1_000_000)}
    assert all(Base62.decode(c) == v for v, c in samples.items()), "encode/decode are inverse"
    print(f"  {samples}")

    print("== Sequential codes are enumerable; scrambled ones are not ==")
    seq, scr = SequentialBase62(start=1000), ScrambledBase62(start=1000)
    seq_codes = [seq.next_code("https://example.com", 0) for _ in range(4)]
    scr_codes = [scr.next_code("https://example.com", 0) for _ in range(4)]
    print(f"  sequential: {seq_codes}")
    print(f"  scrambled : {scr_codes}")
    assert scr.unscramble(scr_codes[2]) == 1002, "scrambling stays invertible"
    assert len(set(scr_codes)) == 4, "a coprime multiplier cannot collide"

    clock = FakeClock()
    svc = UrlShortener(strategy=ScrambledBase62(), analytics=InMemoryAnalytics(), clock=clock)

    print("== Shorten and resolve ==")
    link = svc.shorten("https://Example.com/Docs/getting-started/", owner="alice")
    print(f"  {svc.short_url(link)} -> {link.long_url}")
    assert svc.resolve(link.code) == "https://example.com/Docs/getting-started"
    assert link.long_url.endswith("getting-started"), "host lowercased, trailing slash dropped"

    same = svc.shorten("https://example.com/Docs/getting-started", owner="alice")
    assert same.code == link.code, "same owner and URL is idempotent"
    other = svc.shorten("https://example.com/Docs/getting-started", owner="bob")
    assert other.code != link.code, "a different owner gets their own code and analytics"
    print(f"  alice={link.code} bob={other.code} (idempotent per owner)")

    print("== Custom aliases, with the guard rails ==")
    vanity = svc.shorten("https://example.com/launch", owner="alice", alias="launch-2026")
    print(f"  {svc.short_url(vanity)} (custom={vanity.custom})")
    assert svc.resolve("launch-2026") == "https://example.com/launch"
    rejections: list[str] = []
    for bad, error in (("ab", InvalidAliasError), ("admin", InvalidAliasError),
                       ("launch 26", InvalidAliasError), ("launch-2026", AliasTakenError)):
        try:
            svc.shorten("https://example.com/x", owner="bob", alias=bad)
            raise AssertionError(f"{bad!r} should have been rejected")
        except (InvalidAliasError, AliasTakenError) as exc:
            assert isinstance(exc, error), f"wrong error type for {bad!r}"
            rejections.append(f"{bad!r}->{type(exc).__name__}")
    print(f"  rejected {', '.join(rejections)}")

    print("== Hash strategy: idempotent codes, and real collisions ==")
    hashed = UrlShortener(strategy=HashBase62(width=7), clock=FakeClock())
    first = hashed.shorten("https://example.com/a", owner="alice")
    repeat = hashed.shorten("https://example.com/a", owner="alice", reuse=False)
    assert first.code == repeat.code, "the digest of the same URL is the same code"
    print(f"  same URL twice -> {first.code} (no second link: {len(hashed)} stored)")

    class CollidingStrategy(CodeStrategy):
        """Returns one code for the first two attempts, forcing the retry path."""

        name = "colliding"

        def next_code(self, url: str, attempt: int) -> str:
            return "SAME01" if attempt == 0 else f"ALT{attempt:03d}"

    colliding = UrlShortener(strategy=CollidingStrategy(), clock=FakeClock())
    a = colliding.shorten("https://example.com/one", owner="alice")
    b = colliding.shorten("https://example.com/two", owner="alice")
    print(f"  collision on {a.code!r} -> retried into {b.code!r} (collisions={colliding.collisions})")
    assert a.code != b.code and colliding.collisions == 1, "retry, do not overwrite"
    assert colliding.resolve(a.code) == "https://example.com/one", "the first link is intact"

    print("== Expiry ==")
    temp = svc.shorten("https://example.com/promo", owner="alice", ttl=3600)
    clock.advance(3601)
    try:
        svc.resolve(temp.code)
    except LinkExpiredError as exc:
        print(f"  LinkExpiredError: {exc}")
    try:
        svc.resolve(temp.code)
    except CodeNotFoundError as exc:
        print(f"  reaped on read, so now: CodeNotFoundError: {exc}")

    print("== Click analytics ==")
    traffic = [("twitter", "mobile"), ("twitter", "mobile"), ("newsletter", "desktop"),
               ("direct", "desktop"), ("twitter", "tablet")]
    for referrer, device in traffic:
        svc.resolve(link.code, referrer=referrer, device=device)
    clock.advance(86_400)  # next day
    svc.resolve(link.code, referrer="newsletter", device="mobile")
    report = svc.stats(link.code)
    print(f"  total={report.total} top_referrer={report.top_referrer}")
    print(f"  by_referrer={report.by_referrer} by_device={report.by_device} "
          f"days={sorted(report.by_day.values())}")
    assert report.total == 7, "6 tracked clicks plus the very first resolve"
    assert report.top_referrer == "twitter" and len(report.by_day) == 2, "bucketed by day"
    assert svc.peek(link.code).clicks == 7, "peek does not add a click"

    print("== Analytics is swappable: sampling and off ==")
    sampled = UrlShortener(strategy=ScrambledBase62(), analytics=SamplingAnalytics(rate=10),
                           clock=FakeClock())
    hot = sampled.shorten("https://example.com/viral", owner="alice")
    for _ in range(1000):
        sampled.resolve(hot.code, referrer="tiktok")
    estimate = sampled.stats(hot.code)
    print(f"  1000 clicks -> estimate={estimate.total} (estimated={estimate.estimated})")
    assert estimate.total == 1000 and estimate.estimated, "1-in-10 sampling scaled back up"
    assert sampled.peek(hot.code).clicks == 1000, "the exact counter is unaffected"

    private = UrlShortener(analytics=NullAnalytics(), clock=FakeClock())
    quiet = private.shorten("https://example.com/private", owner="alice")
    private.resolve(quiet.code, referrer="somewhere")
    assert private.stats(quiet.code).total == 0, "privacy mode records nothing"
    print(f"  NullAnalytics: redirect still works, stats total={private.stats(quiet.code).total}")

    print("== Sharded generation: two hosts, no coordination, no collisions ==")
    hosts = [ShardedSequentialBase62(shard=i, shards=2) for i in range(2)]
    minted = [h.next_code("https://example.com", 0) for h in hosts for _ in range(3)]
    print(f"  host codes={minted}")
    assert len(set(minted)) == len(minted), "residue classes cannot overlap"

    print("== Concurrency: 8 threads shortening and resolving ==")
    conc = UrlShortener(strategy=ScrambledBase62(), clock=FakeClock())
    shared = conc.shorten("https://example.com/hot", owner="alice")
    errors: list[BaseException] = []
    codes: list[str] = []
    codes_lock = threading.Lock()

    def worker(index: int) -> None:
        try:
            local = [conc.shorten(f"https://example.com/p/{index}/{i}", owner=f"u{index}").code
                     for i in range(50)]
            with codes_lock:
                codes.extend(local)
            for _ in range(50):
                conc.resolve(shared.code, referrer=f"w{index}")
        except BaseException as exc:  # pragma: no cover - surfaced by the assert
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, f"workers raised: {errors}"
    assert len(set(codes)) == len(codes) == 400, "every generated code is unique"
    assert conc.stats(shared.code).total == 400, "no click was lost to a race"
    print(f"  {len(codes)} unique codes, {conc.stats(shared.code).total} clicks counted exactly")
    print("all assertions passed")


if __name__ == "__main__":
    demo()
