"""Extension 2 (Senior) — `get_or_load` with stampede protection and negative caching.

The README names the failure and declines to fix it: "nothing here bounds a stampede —
when a hot key expires, every thread misses at once and hits the backing store together."
This extension bounds it. `LoadingCache.get_or_load(key, loader)` merges lookup and fill so
that when N threads miss the same key, exactly *one* of them calls the loader and the other
N-1 park on an event until the value lands.

Three things make this Senior rather than SDE-1:

1. **The loader must run outside every lock.** It talks to a database. Holding `LRUCache._lock`
   across it would serialise the whole process behind one slow query — precisely the disease
   this is meant to cure. So the critical section covers *electing* the loader, not *running*
   it, and the in-flight table is the only shared state that spans the gap.
2. **A failing loader must not poison the key.** If the leader raises, the marker has to be
   torn down and the exception handed to every waiter; otherwise the first transient timeout
   makes the key permanently unloadable, which is worse than the stampede.
3. **A negative result needs its own short TTL.** `get` is documented as ambiguous when values
   can be `None`, so "loader found nothing" is stored as a private sentinel with a
   `negative_ttl` rather than as a `None` value. Without a separate TTL a missing row becomes
   a permanent miss; with the same TTL as a hit, a 404 storm is cached for an hour.

Client contract delta: additive. Everything `LRUCache` promises still holds and this wrapper
delegates to it unchanged. The new method adds one guarantee: **for a given key, at most one
loader call is in flight at a time, and every concurrent caller sees that call's outcome —
value or exception.** It explicitly does *not* promise the loader runs at most once overall:
a load that completes and is then evicted before the next read will run again.

    python3 problems/lru-cache/extension_2_loading_cache.py
"""
from __future__ import annotations

import threading
import time
from typing import Callable, Generic, Hashable, TypeVar

from solution import FakeClock, KeyNotCachedError, LRUCache

K = TypeVar("K", bound=Hashable)
V = TypeVar("V")

_NEGATIVE = object()  # "the loader looked and there was nothing there"


class _InFlight:
    """One load in progress. The leader fills `value` or `error`, then sets `done`."""

    __slots__ = ("done", "value", "error", "waiters")

    def __init__(self) -> None:
        self.done = threading.Event()
        self.value: object = None
        self.error: BaseException | None = None
        self.waiters = 0


class LoadingCache(Generic[K, V]):
    """Read-through cache: composition over an unmodified `LRUCache`.

    Lock discipline: `_lock` guards only `_inflight` and is never held across a loader
    call or a cache mutation that could block. `LRUCache` keeps its own lock, so the two
    are independent and always taken in the order wrapper-then-cache, never the reverse.
    """

    def __init__(
        self,
        cache: LRUCache[K, object],
        *,
        negative_ttl: float | None = 5.0,
    ) -> None:
        self._cache = cache
        self._negative_ttl = negative_ttl
        self._inflight: dict[K, _InFlight] = {}
        self._lock = threading.Lock()
        self.loads = 0
        self.coalesced = 0

    # -- pass-throughs -----------------------------------------------------------------
    @property
    def stats(self):  # noqa: ANN201 - mirrors LRUCache.stats
        return self._cache.stats

    def __contains__(self, key: object) -> bool:
        return key in self._cache

    def __len__(self) -> int:
        return len(self._cache)

    def invalidate(self, key: K) -> bool:
        return self._cache.delete(key)

    def waiters(self, key: K) -> int:
        """How many callers are currently parked on an in-flight load. Test hook."""
        with self._lock:
            record = self._inflight.get(key)
            return 0 if record is None else record.waiters

    # -- the new capability ------------------------------------------------------------
    def get_or_load(self, key: K, loader: Callable[[K], V | None]) -> V | None:
        try:
            cached = self._cache.require(key)  # the unambiguous read the contract recommends
        except KeyNotCachedError:
            pass
        else:
            return None if cached is _NEGATIVE else cached  # type: ignore[return-value]

        with self._lock:
            record = self._inflight.get(key)
            if record is not None:
                record.waiters += 1
                self.coalesced += 1
                leader = False
            else:
                record = self._inflight[key] = _InFlight()
                leader = True

        if not leader:
            record.done.wait()
            if record.error is not None:
                raise record.error
            return None if record.value is _NEGATIVE else record.value  # type: ignore[return-value]

        # Leader. No lock is held here on purpose: the loader may take seconds.
        try:
            self.loads += 1
            loaded = loader(key)
            if loaded is None:
                self._cache.put(key, _NEGATIVE, ttl=self._negative_ttl)
                record.value = _NEGATIVE
            else:
                self._cache.put(key, loaded)
                record.value = loaded
        except BaseException as exc:
            record.error = exc
            raise
        finally:
            # Tear the marker down *before* waking anyone, so a failed load leaves no
            # trace and the next caller is free to become a new leader.
            with self._lock:
                self._inflight.pop(key, None)
            record.done.set()
        return loaded


def main() -> None:
    clock = FakeClock()
    inner: LRUCache[str, object] = LRUCache(10, clock=clock)
    cache: LoadingCache[str, int] = LoadingCache(inner, negative_ttl=30.0)

    # --- 8 threads, 1 database call ---------------------------------------------------
    gate = threading.Event()
    calls: list[str] = []
    call_lock = threading.Lock()

    def slow_loader(key: str) -> int:
        with call_lock:
            calls.append(key)
        gate.wait(timeout=10)  # held open until every follower has parked
        return 42

    results: list[int | None] = [None] * 8
    errors: list[BaseException] = []

    def worker(i: int) -> None:
        try:
            results[i] = cache.get_or_load("user:1", slow_loader)
        except BaseException as exc:  # pragma: no cover - surfaced by the assert below
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    deadline = time.monotonic() + 10
    while cache.waiters("user:1") < 7 and time.monotonic() < deadline:
        time.sleep(0.001)
    assert cache.waiters("user:1") == 7, cache.waiters("user:1")
    gate.set()
    for t in threads:
        t.join(timeout=10)

    assert not errors, errors
    assert calls == ["user:1"], calls  # the race is closed: exactly one backing-store call
    assert results == [42] * 8, results
    assert cache.coalesced == 7, cache.coalesced
    assert inner.stats.misses == 8 and inner.stats.hits == 0, inner.stats
    print(f"stampede:  8 concurrent callers -> {len(calls)} loader call, 7 coalesced")

    assert cache.get_or_load("user:1", slow_loader) == 42
    assert calls == ["user:1"], "a warm read must not touch the loader"
    assert inner.stats.hits == 1, inner.stats.hits
    print(f"warm read: hits={inner.stats.hits} misses={inner.stats.misses}")

    # --- negative caching: absent is cached, but only briefly -------------------------
    def missing_loader(key: str) -> int | None:
        calls.append(key)
        return None

    assert cache.get_or_load("user:404", missing_loader) is None
    assert calls == ["user:1", "user:404"]
    assert cache.get_or_load("user:404", missing_loader) is None
    assert calls == ["user:1", "user:404"], "the negative result is cached, not re-loaded"
    assert "user:404" in cache, "the sentinel really is occupying a slot"
    clock.advance(31.0)
    assert cache.get_or_load("user:404", missing_loader) is None
    assert calls == ["user:1", "user:404", "user:404"], "30s negative TTL expired"
    print(f"negative:  {calls.count('user:404')} loader calls for 3 reads of a missing key")

    # --- a failing loader is not a poison pill ----------------------------------------
    boom = RuntimeError("database down")
    fail_gate = threading.Event()

    def failing_loader(key: str) -> int:
        fail_gate.wait(timeout=10)
        raise boom

    caught: list[BaseException] = []

    def failer() -> None:
        try:
            cache.get_or_load("user:2", failing_loader)
        except BaseException as exc:
            caught.append(exc)

    pair = [threading.Thread(target=failer) for _ in range(2)]
    for t in pair:
        t.start()
    deadline = time.monotonic() + 10
    while cache.waiters("user:2") < 1 and time.monotonic() < deadline:
        time.sleep(0.001)
    fail_gate.set()
    for t in pair:
        t.join(timeout=10)

    assert len(caught) == 2 and all(e is boom for e in caught), caught
    assert cache.waiters("user:2") == 0, "the in-flight marker must be gone"
    assert "user:2" not in cache, "a failure must not be cached as a value"
    assert cache.get_or_load("user:2", lambda k: 7) == 7, "the key is loadable again"
    print("failure:   both callers saw the exception; marker cleared; key recovered")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
