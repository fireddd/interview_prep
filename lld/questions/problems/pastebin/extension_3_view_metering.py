"""Extension 3 (Staff) — View counting: exact where it decides, approximate where it displays.

THE TENSION. Two things the service already promises pull against each other the moment traffic
is real.

1. *"For a burn-after-reading paste, the check and the decrement are atomic: under concurrent
   readers exactly one receives the content."* That guarantee is the feature. It requires a
   serialised read-modify-write on shared state, per read.
2. *Reads dominate writes by orders of magnitude, and `PasteMetadata.views` is a count.* Every
   read being a write to the paste object under one global lock is what stops the read path
   from ever being served by a cache or a replica — and pastes are immutable, so caching them
   is otherwise free. The view counter is the only reason a read has to touch the origin.

You cannot have both. A counter that is exact under concurrency is a contention point on the
hottest path; a counter cheap enough for a million reads per second is not exact.

THE RESOLUTION, and why. Do not compromise the counter — **split it**, by what it is for.

*Views that decide something* stay exact. A paste whose expiry depends on its view count is
never cached and always goes through `PasteService.read`, single lock, check-and-increment
atomic. The burn-after-reading guarantee survives verbatim, character for character, and the
demo re-runs the eight-racer proof against this subclass to show it.

*Views that merely display* become approximate. Reads of everything else are served from an
immutable snapshot and recorded in per-shard buffers that fold into the paste once per `batch`
hits. The approximation is stated, not hand-waved:

    stored ≤ true ≤ stored + shards × (batch − 1)

It never over-counts, it is monotonic, and `flush()` makes it exact at any chosen instant. That
one-sided error is the property worth engineering for: an under-counted display is a stale
number, an over-counted burn budget is a leaked secret.

Classifying a policy is fail-closed. Only policies known to ignore `views` (`NeverExpires`,
`TimeToLive`, and composites of those) are cacheable; anything unrecognised — including a
third-party policy, including extension 1's read-window — is treated as view-dependent and
takes the exact path. Guessing wrong in that direction costs latency; guessing wrong in the
other direction costs the guarantee. The clean version is a `depends_on_views` property on
`ExpiryPolicy`; walking the composite is what you can do without editing the seam.

Client contract delta:
- `describe().views` is no longer a count. It is a **lower bound**, monotonic, never above the
  truth, within `shards × (batch − 1)` of it, and exact immediately after `flush()`. Callers
  that compared it for equality were relying on something a cached read path cannot offer.
- Everything else is unchanged: `read` raises the same three distinct errors, TTL is still
  enforced on read (the snapshot carries the absolute deadline, and a read past it falls back to
  the origin so the paste is still reaped), `delete` evicts, and burn-after-reading is exact.
- Views buffered for a paste that expires before the next `flush` are dropped. Under-count
  again, deliberately, and the reason the bound is one-sided.

    python3 problems/pastebin/extension_3_view_metering.py
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Callable

from solution import (
    AccessDeniedError,
    AnyExpiry,
    BurnAfterReading,
    ExpiryPolicy,
    FakeClock,
    NeverExpires,
    Paste,
    PasteExpiredError,
    PasteNotFoundError,
    PasteService,
    RandomKeyGenerator,
    TimeToLive,
    Visibility,
)

_VIEW_INDEPENDENT = (NeverExpires, TimeToLive)


def view_independent(policy: ExpiryPolicy) -> bool:
    """Fail closed: unless we can prove a policy ignores `views`, treat it as if it does not."""
    if isinstance(policy, AnyExpiry):
        return all(view_independent(child) for child in policy.policies)
    return isinstance(policy, _VIEW_INDEPENDENT)


@dataclass(frozen=True, slots=True)
class Snapshot:
    """Everything a read needs, all of it immutable on the paste. That immutability is the
    licence to cache: content, author and visibility never change, and the TTL deadline is an
    absolute instant rather than a countdown."""

    content: str
    author: str
    visibility: Visibility
    deadline: float | None


class ShardedCounter:
    """Per-shard hit buffers, folded into the origin once per `batch`.

    Sharding by thread identity means concurrent readers rarely touch the same bucket, and a
    fold happens once every `batch` reads instead of once per read. The residual in any bucket
    is at most `batch - 1`, which is where the error bound comes from.
    """

    def __init__(self, shards: int, batch: int, sink: Callable[[str, int], None]) -> None:
        if shards < 1 or batch < 1:
            raise ValueError("shards and batch must be positive")
        self.shards, self.batch = shards, batch
        self._sink = sink
        self._buckets: list[dict[str, int]] = [{} for _ in range(shards)]
        self._locks = [threading.Lock() for _ in range(shards)]

    @property
    def max_lag(self) -> int:
        return self.shards * (self.batch - 1)

    def hit(self, key: str) -> int:
        index = threading.get_ident() % self.shards
        with self._locks[index]:
            bucket = self._buckets[index]
            bucket[key] = bucket.get(key, 0) + 1
            if bucket[key] < self.batch:
                return 0
            folded = bucket.pop(key)
        self._sink(key, folded)  # outside the shard lock: never hold two locks at once
        return folded

    def pending(self, key: str) -> int:
        total = 0
        for lock, bucket in zip(self._locks, self._buckets):
            with lock:
                total += bucket.get(key, 0)
        return total

    def drain(self) -> dict[str, int]:
        drained: dict[str, int] = {}
        for lock, bucket in zip(self._locks, self._buckets):
            with lock:
                for key, count in bucket.items():
                    drained[key] = drained.get(key, 0) + count
                bucket.clear()
        return drained


class ViewMeteredPasteService(PasteService):
    """`PasteService` with a two-speed read path.

    Subclassed rather than wrapped because the snapshot has to be taken from the live `Paste`
    under the service lock, and because `delete` must evict. Nothing in the base class changes.
    """

    def __init__(self, *, shards: int = 8, batch: int = 16, **kwargs: object) -> None:
        super().__init__(**kwargs)  # type: ignore[arg-type]
        self._cache: dict[str, Snapshot] = {}
        self._counter = ShardedCounter(shards, batch, self._fold)

    @property
    def max_lag(self) -> int:
        return self._counter.max_lag

    def cached_keys(self) -> list[str]:
        return sorted(self._cache)

    def pending(self, key: str) -> int:
        return self._counter.pending(key)

    def approx_views(self, key: str, *, viewer: str = "anonymous") -> int:
        """Best number this node can offer: the folded count plus what it is still holding."""
        return self.describe(key, viewer=viewer).views + self._counter.pending(key)

    def read(self, key: str, *, viewer: str = "anonymous") -> str:
        snapshot = self._cache.get(key)
        if snapshot is None:
            content = super().read(key, viewer=viewer)  # exact path; this view is counted there
            with self._lock:
                paste = self._pastes.get(key)
                if paste is not None and view_independent(paste.expiry):
                    self._cache[key] = self._snapshot(paste)
            return content

        if snapshot.visibility is Visibility.PRIVATE and viewer != snapshot.author:
            raise AccessDeniedError(f"{key} is private")
        if snapshot.deadline is not None and self._clock() >= snapshot.deadline:
            # Past the deadline the cache is worthless: fall back to the origin so the paste is
            # reaped and the caller gets PasteExpiredError, exactly as before.
            self._cache.pop(key, None)
            return super().read(key, viewer=viewer)
        self._counter.hit(key)
        return snapshot.content

    def delete(self, key: str, *, requester: str) -> None:
        super().delete(key, requester=requester)  # raises before we evict, on purpose
        self._cache.pop(key, None)

    def flush(self) -> int:
        """Fold every buffered hit into the origin. After this, with no concurrent readers,
        `describe().views` is exact."""
        drained = self._counter.drain()
        applied = 0
        with self._lock:
            for key, count in drained.items():
                paste = self._pastes.get(key)
                if paste is not None:
                    paste.views += count
                    applied += count
        return applied

    def _fold(self, key: str, count: int) -> None:
        with self._lock:
            paste = self._pastes.get(key)
            if paste is not None:
                paste.views += count

    def _snapshot(self, paste: Paste) -> Snapshot:
        return Snapshot(
            content=paste.content,
            author=paste.author,
            visibility=paste.visibility,
            deadline=paste.expiry.expires_at(paste.created_at),
        )


def main() -> None:
    clock = FakeClock()
    svc = ViewMeteredPasteService(
        shards=8, batch=16, key_generator=RandomKeyGenerator(seed=23), clock=clock
    )

    print("== the exact path: burn-after-reading is untouched ==")
    single = svc.create("one-time token\n", author="alice", expiry=BurnAfterReading(1)).key
    wins: list[str] = []
    wins_lock = threading.Lock()

    def race() -> None:
        try:
            content = svc.read(single)
        except (PasteExpiredError, PasteNotFoundError):
            return
        with wins_lock:
            wins.append(content)

    racers = [threading.Thread(target=race) for _ in range(8)]
    for t in racers:
        t.start()
    for t in racers:
        t.join()
    assert len(wins) == 1, f"exactly one reader may win a one-view paste, got {len(wins)}"
    assert svc.cached_keys() == [], "a view-dependent paste is never cached"
    print(f"  8 racers, {len(wins)} winner, cache empty")

    print("== the approximate path: 8 threads x 100 reads on a public paste ==")
    text = "SELECT 1;\n"
    hot = svc.create(text, author="alice", filename="q.sql").key
    assert svc.read(hot) == text  # primes the cache; counted exactly on the origin
    assert svc.cached_keys() == [hot]
    served = [0]
    served_lock = threading.Lock()

    def hammer() -> None:
        local = 0
        for _ in range(100):
            if svc.read(hot) == text:
                local += 1
        with served_lock:
            served[0] += local

    readers = [threading.Thread(target=hammer) for _ in range(8)]
    for t in readers:
        t.start()
    for t in readers:
        t.join()

    true_views = served[0] + 1  # the priming read
    stored = svc.describe(hot).views
    lag = svc.pending(hot)
    assert true_views == 801, true_views
    assert stored + lag == true_views, (stored, lag, true_views)  # nothing is lost, only late
    assert 0 <= lag <= svc.max_lag == 120, (lag, svc.max_lag)
    assert stored <= true_views, "the counter never over-counts"
    assert svc.approx_views(hot) == true_views
    print(f"  true={true_views} stored={stored} pending={lag} (bound {svc.max_lag}), folds happened")
    assert stored > 1, "batched folds did reach the origin"

    applied = svc.flush()
    assert applied == lag and svc.pending(hot) == 0
    assert svc.describe(hot).views == true_views, svc.describe(hot).views
    print(f"  flush folded {applied}; describe().views is now exact at {true_views}")

    print("== TTL still fires through the cache, and still reaps ==")
    perishable = svc.create("expiring\n", author="alice", expiry=TimeToLive(60)).key
    assert svc.read(perishable) == "expiring\n"
    assert perishable in svc.cached_keys(), "a TTL paste is cacheable: the deadline is absolute"
    clock.advance(30)
    assert svc.read(perishable) == "expiring\n", "served from cache, inside the deadline"
    clock.advance(31)
    try:
        svc.read(perishable)
        raise AssertionError("the cache must not outlive the deadline")
    except PasteExpiredError as exc:
        print(f"  PasteExpiredError: {exc}")
    assert perishable not in svc.cached_keys(), "evicted on the way through"
    try:
        svc.read(perishable)
        raise AssertionError("the origin reaped it")
    except PasteNotFoundError:
        print("  second attempt: PasteNotFoundError, same as before")

    print("== delete evicts; private stays private on the cached path ==")
    gone = svc.create("delete me\n", author="alice").key
    svc.read(gone)
    assert gone in svc.cached_keys()
    svc.delete(gone, requester="alice")
    assert gone not in svc.cached_keys()
    try:
        svc.read(gone)
        raise AssertionError("a deleted paste must not be served from cache")
    except PasteNotFoundError:
        print("  deleted paste: PasteNotFoundError, not a stale cache hit")

    secret = svc.create("shh\n", author="alice", visibility=Visibility.PRIVATE).key
    assert svc.read(secret, viewer="alice") == "shh\n"
    assert secret in svc.cached_keys()
    try:
        svc.read(secret, viewer="bob")
        raise AssertionError("the cached path must re-check visibility")
    except AccessDeniedError as exc:
        print(f"  AccessDeniedError: {exc}")

    print("== classification is fail-closed ==")

    class HouseRulesExpiry(ExpiryPolicy):
        """A policy this service has never heard of. Like `BurnAfterReading`, it is checked
        *before* the read that would exceed it, so three reads are served and the fourth is not."""

        name = "house-rules"

        def is_expired(self, paste: Paste, now: float) -> bool:
            return paste.views >= 3

    assert view_independent(AnyExpiry([TimeToLive(5), NeverExpires()])) is True
    assert view_independent(AnyExpiry([TimeToLive(5), BurnAfterReading(2)])) is False
    assert view_independent(HouseRulesExpiry()) is False
    unknown = svc.create("careful\n", author="alice", expiry=HouseRulesExpiry()).key
    for _ in range(3):
        assert svc.read(unknown) == "careful\n"
    assert unknown not in svc.cached_keys(), "an unknown policy takes the exact path"
    assert svc.describe(unknown).views == 3 and svc.pending(unknown) == 0
    try:
        svc.read(unknown)
        raise AssertionError("the unknown policy's own rule must still fire")
    except PasteExpiredError:
        print("  unknown policy: uncached, counted exactly, fired on its own terms")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
