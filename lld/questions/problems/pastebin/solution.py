"""Pastebin: short-key text snippets with expiry, visibility and syntax metadata.

Central abstraction: an immutable `Paste` addressed by an opaque key, plus two strategy
seams that carry everything interesting. `KeyGenerator` decides how keys are minted
(random, sequential, content-hashed) and the service retries on collision; `ExpiryPolicy`
decides when a paste stops existing (never, after a TTL, after N reads, or any
combination) so "burn after reading" is a class rather than an if-branch. Patterns:
Strategy, Composite (`AnyExpiry`), Value Object, Enum for the closed sets.
"""

from __future__ import annotations

import hashlib
import random
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Sequence

ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"


# --------------------------------------------------------------------------------------
# Errors
# --------------------------------------------------------------------------------------
class PastebinError(Exception):
    """Base class for pastebin failures."""


class PasteNotFoundError(PastebinError):
    """No paste with that key. Deliberately indistinguishable from an expired one."""


class PasteExpiredError(PastebinError):
    """The paste existed but its expiry policy has retired it."""


class AccessDeniedError(PastebinError):
    """A private paste was requested by someone who is not its author."""


class KeyCollisionError(PastebinError):
    """The generator could not produce a free key within the retry budget."""


class ContentTooLargeError(PastebinError):
    """Paste body exceeds the configured limit."""


class ReservedKeyError(PastebinError):
    """A custom key collides with a route name or an existing paste."""


# --------------------------------------------------------------------------------------
# Closed sets
# --------------------------------------------------------------------------------------
class Visibility(Enum):
    """Three levels, and the difference between the last two is the interesting part.

    PUBLIC is listed and readable. UNLISTED is readable by anyone holding the key but
    never listed — its security is entirely the entropy of the key. PRIVATE additionally
    checks the requester against the author.
    """

    PUBLIC = "public"
    UNLISTED = "unlisted"
    PRIVATE = "private"


class Language(Enum):
    """Syntax metadata. A closed set here; a registry if users can add grammars."""

    PLAIN = "plain"
    PYTHON = "python"
    JAVASCRIPT = "javascript"
    SQL = "sql"
    JSON = "json"
    MARKDOWN = "markdown"

    @classmethod
    def from_filename(cls, filename: str) -> "Language":
        _, _, extension = filename.rpartition(".")
        return _EXTENSIONS.get(extension.lower(), cls.PLAIN)


_EXTENSIONS: dict[str, Language] = {
    "py": Language.PYTHON,
    "js": Language.JAVASCRIPT,
    "mjs": Language.JAVASCRIPT,
    "sql": Language.SQL,
    "json": Language.JSON,
    "md": Language.MARKDOWN,
    "txt": Language.PLAIN,
}


# --------------------------------------------------------------------------------------
# Key generation seam
# --------------------------------------------------------------------------------------
class KeyGenerator(ABC):
    """Mints candidate keys. The service owns uniqueness; the generator owns entropy."""

    name: str = "generator"

    @abstractmethod
    def generate(self, content: str, attempt: int) -> str:
        """`attempt` lets a generator perturb itself after a collision."""


class RandomKeyGenerator(KeyGenerator):
    """Base62 random keys. The right default: unguessable, so UNLISTED means something.

    Eight characters is 62^8, about 2.2e14 keys. At a million pastes the chance of any
    collision is small but not zero, which is why the service retries rather than
    assuming uniqueness.
    """

    name = "random"

    def __init__(self, length: int = 8, seed: int | None = None) -> None:
        self.length = length
        self._rng = random.Random(seed)  # seeded in tests; SystemRandom in production

    def generate(self, content: str, attempt: int) -> str:
        return "".join(self._rng.choice(ALPHABET) for _ in range(self.length))


class SequentialKeyGenerator(KeyGenerator):
    """Base62 of a counter: collision-free and dense, but keys are enumerable.

    Fine when every paste is public. Catastrophic with UNLISTED, because guessing the
    next key is addition.
    """

    name = "sequential"

    def __init__(self, start: int = 1000) -> None:
        self._counter = start
        self._lock = threading.Lock()

    def generate(self, content: str, attempt: int) -> str:
        with self._lock:  # the counter is the one piece of shared mutable state here
            self._counter += 1
            value = self._counter
        digits = ""
        while value:
            value, remainder = divmod(value, 62)
            digits = ALPHABET[remainder] + digits
        return digits


class ContentHashKeyGenerator(KeyGenerator):
    """Key derived from the content, so posting the same snippet twice returns one key.

    Gives free deduplication and idempotent retries; leaks that a given text exists,
    since anyone can compute the key for content they guess.
    """

    name = "content-hash"

    def __init__(self, length: int = 10) -> None:
        self.length = length

    def generate(self, content: str, attempt: int) -> str:
        salted = content if attempt == 0 else f"{content}#{attempt}"
        return hashlib.sha256(salted.encode()).hexdigest()[: self.length]


# --------------------------------------------------------------------------------------
# Expiry seam
# --------------------------------------------------------------------------------------
class ExpiryPolicy(ABC):
    """Decides when a paste stops being readable. Evaluated lazily, on read."""

    name: str = "expiry"

    def expires_at(self, created_at: float) -> float | None:
        """Absolute deadline if the policy has one, for display and for eager sweeps."""
        return None

    @abstractmethod
    def is_expired(self, paste: "Paste", now: float) -> bool: ...


class NeverExpires(ExpiryPolicy):
    name = "never"

    def is_expired(self, paste: "Paste", now: float) -> bool:
        return False


class TimeToLive(ExpiryPolicy):
    """Wall-clock expiry. The common case: 10 minutes, a day, a month."""

    name = "ttl"

    def __init__(self, seconds: float) -> None:
        if seconds <= 0:
            raise PastebinError("ttl must be positive")
        self.seconds = seconds

    def expires_at(self, created_at: float) -> float:
        return created_at + self.seconds

    def is_expired(self, paste: "Paste", now: float) -> bool:
        return now >= paste.created_at + self.seconds


class BurnAfterReading(ExpiryPolicy):
    """View-count expiry. Note it is checked *before* the read that would exceed it."""

    name = "burn"

    def __init__(self, max_views: int = 1) -> None:
        if max_views < 1:
            raise PastebinError("max_views must be at least 1")
        self.max_views = max_views

    def is_expired(self, paste: "Paste", now: float) -> bool:
        return paste.views >= self.max_views


class AnyExpiry(ExpiryPolicy):
    """Composite: expired as soon as any child says so. 'One day or three reads.'"""

    name = "any-of"

    def __init__(self, policies: Sequence[ExpiryPolicy]) -> None:
        if not policies:
            raise PastebinError("AnyExpiry needs at least one policy")
        self.policies = list(policies)

    def expires_at(self, created_at: float) -> float | None:
        deadlines = [p.expires_at(created_at) for p in self.policies]
        real = [d for d in deadlines if d is not None]
        return min(real) if real else None

    def is_expired(self, paste: "Paste", now: float) -> bool:
        return any(policy.is_expired(paste, now) for policy in self.policies)


# --------------------------------------------------------------------------------------
# Entities
# --------------------------------------------------------------------------------------
@dataclass(slots=True)
class Paste:
    """Content is immutable; only the view counter changes after creation.

    Editing is deliberately not supported: a paste is a permalink, and letting the body
    change under a key that other people have already shared is a footgun. An edit
    creates a new paste.
    """

    key: str
    content: str
    author: str
    language: Language
    visibility: Visibility
    created_at: float
    expiry: ExpiryPolicy
    title: str = ""
    views: int = 0

    @property
    def size(self) -> int:
        return len(self.content.encode())

    @property
    def line_count(self) -> int:
        return self.content.count("\n") + (0 if self.content.endswith("\n") else 1)


@dataclass(frozen=True, slots=True)
class PasteMetadata:
    """What a listing shows: everything except the body."""

    key: str
    title: str
    author: str
    language: str
    visibility: str
    size: int
    lines: int
    views: int
    created_at: float
    expires_at: float | None

    def summary(self) -> str:
        deadline = "never" if self.expires_at is None else f"t={self.expires_at:.0f}"
        return (
            f"{self.key:>10}  {self.language:<10} {self.visibility:<8} "
            f"{self.size:>4}B {self.lines:>2}L views={self.views} expires={deadline}"
        )


# --------------------------------------------------------------------------------------
# Service
# --------------------------------------------------------------------------------------
class PasteService:
    """Create, read, list and reap pastes.

    Thread safety: one `Lock`. Two operations genuinely contend — key allocation (two
    creators must not be handed the same key) and the view counter (burn-after-reading
    is only correct if check-and-increment is atomic, otherwise two simultaneous readers
    both see views=0 on a one-view paste and both get the content).
    """

    MAX_ATTEMPTS = 5
    RESERVED = frozenset({"api", "about", "login", "new", "raw", "settings"})

    def __init__(
        self,
        *,
        key_generator: KeyGenerator | None = None,
        clock: Callable[[], float] = time.time,
        max_bytes: int = 512 * 1024,
    ) -> None:
        self._keys = key_generator or RandomKeyGenerator(seed=42)
        self._clock = clock
        self._max_bytes = max_bytes
        self._pastes: dict[str, Paste] = {}
        self._lock = threading.Lock()
        self.expired_reads = 0

    # -- write -------------------------------------------------------------------------
    def create(
        self,
        content: str,
        *,
        author: str = "anonymous",
        title: str = "",
        language: Language | None = None,
        filename: str | None = None,
        visibility: Visibility = Visibility.PUBLIC,
        expiry: ExpiryPolicy | None = None,
        custom_key: str | None = None,
    ) -> Paste:
        if len(content.encode()) > self._max_bytes:
            raise ContentTooLargeError(f"{len(content.encode())}B exceeds {self._max_bytes}B")
        if language is None:
            language = Language.from_filename(filename) if filename else Language.PLAIN
        policy = expiry or NeverExpires()
        with self._lock:
            key = self._allocate(content, custom_key)
            paste = Paste(
                key=key,
                content=content,
                author=author,
                language=language,
                visibility=visibility,
                created_at=self._clock(),
                expiry=policy,
                title=title or (filename or "untitled"),
            )
            self._pastes[key] = paste
            return paste

    def _allocate(self, content: str, custom_key: str | None) -> str:
        """Caller holds the lock. Custom keys are checked, generated keys are retried."""
        if custom_key is not None:
            if custom_key in self.RESERVED:
                raise ReservedKeyError(f"{custom_key!r} is a reserved route")
            if custom_key in self._pastes:
                raise ReservedKeyError(f"{custom_key!r} is already taken")
            return custom_key
        for attempt in range(self.MAX_ATTEMPTS):
            candidate = self._keys.generate(content, attempt)
            if candidate not in self._pastes:
                return candidate
            if isinstance(self._keys, ContentHashKeyGenerator) and attempt == 0:
                existing = self._pastes[candidate]
                if existing.content == content:
                    return candidate  # same bytes, same key: dedup, not collision
        raise KeyCollisionError(
            f"{self._keys.name} generator produced {self.MAX_ATTEMPTS} taken keys; "
            "widen the key space"
        )

    def delete(self, key: str, *, requester: str) -> None:
        with self._lock:
            paste = self._pastes.get(key)
            if paste is None:
                raise PasteNotFoundError(key)
            if paste.author != requester:
                raise AccessDeniedError(f"{requester} does not own {key}")
            del self._pastes[key]

    # -- read --------------------------------------------------------------------------
    def read(self, key: str, *, viewer: str = "anonymous") -> str:
        """Check-then-increment under one lock: that is what makes burn-after-reading work."""
        with self._lock:
            paste = self._pastes.get(key)
            if paste is None:
                raise PasteNotFoundError(key)
            if paste.visibility is Visibility.PRIVATE and viewer != paste.author:
                raise AccessDeniedError(f"{key} is private")
            if paste.expiry.is_expired(paste, self._clock()):
                del self._pastes[key]  # reap on read; the sweeper is only for memory
                self.expired_reads += 1
                raise PasteExpiredError(f"{key} has expired ({paste.expiry.name})")
            paste.views += 1
            return paste.content

    def describe(self, key: str, *, viewer: str = "anonymous") -> PasteMetadata:
        with self._lock:
            paste = self._pastes.get(key)
            if paste is None:
                raise PasteNotFoundError(key)
            if paste.visibility is Visibility.PRIVATE and viewer != paste.author:
                raise AccessDeniedError(f"{key} is private")
            return self._metadata(paste)

    def list_public(self) -> list[PasteMetadata]:
        """Only PUBLIC pastes are listed; UNLISTED ones exist but are unenumerable."""
        now = self._clock()
        with self._lock:
            return [
                self._metadata(p)
                for p in self._pastes.values()
                if p.visibility is Visibility.PUBLIC and not p.expiry.is_expired(p, now)
            ]

    def purge_expired(self) -> int:
        """Eager sweep. Lazy expiry on read is what makes it *correct*; this reclaims
        memory held by pastes nobody will ever ask for again."""
        now = self._clock()
        with self._lock:
            dead = [k for k, p in self._pastes.items() if p.expiry.is_expired(p, now)]
            for key in dead:
                del self._pastes[key]
        return len(dead)

    def _metadata(self, paste: Paste) -> PasteMetadata:
        return PasteMetadata(
            key=paste.key,
            title=paste.title,
            author=paste.author,
            language=paste.language.value,
            visibility=paste.visibility.value,
            size=paste.size,
            lines=paste.line_count,
            views=paste.views,
            created_at=paste.created_at,
            expires_at=paste.expiry.expires_at(paste.created_at),
        )

    def __len__(self) -> int:
        with self._lock:
            return len(self._pastes)


# --------------------------------------------------------------------------------------
# Demo
# --------------------------------------------------------------------------------------
class FakeClock:
    __slots__ = ("now",)

    def __init__(self, start: float = 1_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


SNIPPET = "def hello(name):\n    return f'hi {name}'\n"


def demo() -> None:
    clock = FakeClock()
    svc = PasteService(key_generator=RandomKeyGenerator(seed=42), clock=clock)

    print("== Create a public paste; syntax comes from the filename ==")
    paste = svc.create(SNIPPET, author="alice", filename="hello.py", title="greeting")
    print(f"  {svc.describe(paste.key).summary()}")
    assert paste.language is Language.PYTHON, "extension drove the language"
    assert svc.read(paste.key) == SNIPPET and paste.views == 1, "a read counts a view"
    assert paste.line_count == 2 and paste.size == len(SNIPPET), "syntax metadata"

    print("== Visibility: unlisted is readable but never listed ==")
    unlisted = svc.create("secret-ish\n", author="alice", visibility=Visibility.UNLISTED)
    private = svc.create("really secret\n", author="alice", visibility=Visibility.PRIVATE)
    listed = [m.key for m in svc.list_public()]
    print(f"  public listing={listed} (unlisted={unlisted.key}, private={private.key})")
    assert unlisted.key not in listed and private.key not in listed, "only PUBLIC is listed"
    assert svc.read(unlisted.key, viewer="bob") == "secret-ish\n", "key holders can read"
    assert svc.read(private.key, viewer="alice") == "really secret\n", "author can read"
    try:
        svc.read(private.key, viewer="bob")
    except AccessDeniedError as exc:
        print(f"  AccessDeniedError: {exc}")

    print("== TTL expiry, evaluated lazily on read ==")
    short = svc.create("expires soon\n", author="alice", expiry=TimeToLive(60))
    print(f"  {svc.describe(short.key).summary()}")
    clock.advance(59)
    assert svc.read(short.key) == "expires soon\n", "still alive at t+59"
    clock.advance(2)
    try:
        svc.read(short.key)
    except PasteExpiredError as exc:
        print(f"  PasteExpiredError: {exc}")
    try:
        svc.read(short.key)  # reaped on the failed read, so it is now simply absent
    except PasteNotFoundError:
        print("  a second attempt reports PasteNotFoundError, leaking nothing")

    print("== Burn after reading: the counter is the expiry condition ==")
    burn = svc.create("one-time token\n", author="alice", expiry=BurnAfterReading(max_views=2))
    assert svc.read(burn.key) == "one-time token\n", "first read"
    assert svc.read(burn.key) == "one-time token\n", "second read"
    try:
        svc.read(burn.key)
    except PasteExpiredError as exc:
        print(f"  third read -> PasteExpiredError: {exc}")

    print("== Composite expiry: whichever limit is hit first ==")
    both = svc.create(
        "sensitive\n",
        author="alice",
        expiry=AnyExpiry([TimeToLive(30), BurnAfterReading(5)]),
    )
    meta = svc.describe(both.key)
    print(f"  {meta.summary()} (deadline is the earlier of the two)")
    assert meta.expires_at == both.created_at + 30, "AnyExpiry reports the nearest deadline"
    svc.read(both.key)
    clock.advance(31)
    try:
        svc.read(both.key)
    except PasteExpiredError as exc:
        print(f"  time won the race: {exc}")

    print("== Key generators trade entropy against density ==")
    for generator in (
        RandomKeyGenerator(seed=7),
        SequentialKeyGenerator(start=238327),
        ContentHashKeyGenerator(),
    ):
        trial = PasteService(key_generator=generator, clock=FakeClock())
        keys = [trial.create(f"snippet {i}\n").key for i in range(3)]
        print(f"  {generator.name:>13}: {keys}")
    dedup = PasteService(key_generator=ContentHashKeyGenerator(), clock=FakeClock())
    first = dedup.create(SNIPPET, author="alice")
    again = dedup.create(SNIPPET, author="bob")
    assert first.key == again.key and len(dedup) == 1, "identical content dedups to one key"
    print(f"  content-hash dedup: two creates, one paste at {first.key}")

    print("== Collisions are retried, then reported ==")

    class StuckGenerator(KeyGenerator):
        name = "stuck"

        def generate(self, content: str, attempt: int) -> str:
            return "always-the-same"

    stuck = PasteService(key_generator=StuckGenerator(), clock=FakeClock())
    stuck.create("first\n")
    try:
        stuck.create("second\n")
    except KeyCollisionError as exc:
        print(f"  KeyCollisionError: {exc}")

    print("== Custom keys: vanity URLs with reserved-route protection ==")
    vanity = svc.create("readme\n", author="alice", custom_key="alice-notes")
    assert svc.read("alice-notes") == "readme\n", "custom key resolves"
    refused: list[str] = []
    for bad in ("api", "alice-notes"):
        try:
            svc.create("x\n", author="bob", custom_key=bad)
            raise AssertionError(f"{bad!r} should be refused")
        except ReservedKeyError as exc:
            refused.append(str(exc))
    try:
        svc.delete(vanity.key, requester="bob")
        raise AssertionError("a stranger must not delete a paste")
    except AccessDeniedError as exc:
        refused.append(str(exc))
    print(f"  refused: {'; '.join(refused)}")

    print("== Sweeping reclaims what lazy expiry left behind ==")
    for i in range(20):
        svc.create(f"temp {i}\n", author="bot", expiry=TimeToLive(5))
    clock.advance(10)
    before = len(svc)
    reclaimed = svc.purge_expired()
    print(f"  purged {reclaimed} pastes, {before} -> {len(svc)} remaining")
    assert reclaimed == 20, "every temp paste was reaped"

    print("== Concurrency: 8 authors, unique keys, atomic burn counter ==")
    conc = PasteService(key_generator=RandomKeyGenerator(length=10, seed=1), clock=FakeClock())
    errors: list[BaseException] = []
    minted: list[str] = []
    minted_lock = threading.Lock()

    def author(index: int) -> None:
        try:
            local = [conc.create(f"body {index}-{i}\n", author=f"u{index}").key for i in range(60)]
            with minted_lock:
                minted.extend(local)
        except BaseException as exc:  # pragma: no cover - surfaced by the assert
            errors.append(exc)

    threads = [threading.Thread(target=author, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, f"authors raised: {errors}"
    assert len(set(minted)) == len(minted) == 480, "no two pastes shared a key"

    single = conc.create("one shot\n", author="alice", expiry=BurnAfterReading(1))
    wins: list[str] = []

    def race() -> None:
        # The loser of the race sees Expired, and everyone after the reaping sees
        # NotFound. Both are correct answers to "give me a paste that is already gone".
        try:
            wins.append(conc.read(single.key))
        except (PasteExpiredError, PasteNotFoundError):
            pass

    racers = [threading.Thread(target=race) for _ in range(8)]
    for t in racers:
        t.start()
    for t in racers:
        t.join()
    print(f"  {len(minted)} unique keys; burn-after-reading served {len(wins)} of 8 racers")
    assert len(wins) == 1, "exactly one reader may win a one-view paste"
    print("all assertions passed")


if __name__ == "__main__":
    demo()
