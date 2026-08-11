"""Extension 3 (Staff) — Bound the cache by bytes instead of by entry count.

Entry count is a proxy for memory that stops working the moment values vary in size. Ten
thousand 40-byte session tokens and ten thousand 2 MB rendered pages are the same number to
`LRUCache(10_000)` and four orders of magnitude apart to the machine. So the ceiling becomes
`max_bytes`, measured by an injected `sizer`.

THE TENSION. Two things the README states in writing collide with that, and both have to be
renegotiated out loud rather than quietly broken.

*First*, `put` guarantees: "at capacity, **exactly one** least-recently-used entry is evicted."
Under a byte budget that is unsatisfiable. Admitting a 700-byte value into a 1000-byte cache
holding three 300-byte values must evict three. Admitting a 10-byte value usually evicts zero.
And a value larger than the whole budget can never fit, so a naive loop would evict *everything*
and still fail. I renegotiate all three: `put` now evicts **zero or more** victims and returns
them, and an oversized value is **rejected** with a typed error, leaving the cache untouched.
Rejecting beats emptying — a caller who hands us something that cannot fit has a bug, and
destroying a warm cache to prove it is the worst possible response. The rejection is the honest
signal; a silent no-op would let the caller believe the value was cached.

*Second*, and this is the sharper one: `purge_expired` is documented as guaranteeing "nothing
about correctness — lazy expiry on read already guarantees that. Calling it never changes what
any subsequent `get` returns." That note is true only while capacity is counted in entries and
observed behaviour is limited to reads. Under a byte budget it is false. An expired-but-unswept
entry still holds its bytes, so whether the sweep has run decides whether the next `put` is
admitted and which live keys it destroys — the README's own "a cache can be 'full' of nothing",
now with teeth. Lazy expiry no longer covers correctness because *writes* have become
observers of expiry, not just reads.

I resolve it by making the sweep part of the write path: before evicting anything live, `put`
sweeps. The new guarantee is "**a live entry is only evicted when the budget cannot be met by
reclaiming dead ones**", which restores the property the original note was really protecting —
that `purge_expired` is an optimisation, not a correctness obligation on the caller. The cost is
that `put` is now amortised O(n) rather than O(1), paid only on the writes that actually
overflow; a heap of expiries keyed on deadline buys back O(log n) and is the next move if
overflow writes are common. The `sweep_on_pressure=False` flag exists purely so the demo can
show what the unresolved version costs.

Client contract delta, stated as a caller would need it:
  - `put` returns `list[K]` (the victims) instead of `None`, and may evict 0..n of them.
  - `put` raises `ValueTooLargeError` if `sizer(value) > max_bytes`; the cache is unchanged.
  - `byte_size` never exceeds `max_bytes` after any completed call.
  - `purge_expired` still returns a count, but is now an optimisation *only* — the write path
    calls it for you. The original "never changes what a subsequent get returns" survives;
    "never changes what a subsequent put does" was never claimed and is now explicitly false
    for timing, though not for outcome.
  - Entry capacity still applies underneath: whichever ceiling binds first wins.

This composes an unmodified `LRUCache`. `EvictionPolicy` is deliberately value-blind — the
README makes size-awareness an explicit interface change, not a smuggled one — so the wrapper
keeps its own recency index rather than widening the policy with a `peek()` that only this
feature would use. That duplication is the price of the narrow interface and I would pay it.

    python3 problems/lru-cache/extension_3_byte_budget.py
"""
from __future__ import annotations

import threading
from collections import OrderedDict
from typing import Callable, Generic, Hashable, Iterator, TypeVar

from solution import CacheError, Eviction, EvictionPolicy, FakeClock, LRUCache

K = TypeVar("K", bound=Hashable)
V = TypeVar("V")

_ABSENT = object()


class ValueTooLargeError(CacheError):
    """Raised when a single value cannot fit the byte budget even in an empty cache."""


def default_sizer(value: object) -> int:
    if isinstance(value, (bytes, bytearray)):
        return len(value)
    if isinstance(value, str):
        return len(value.encode("utf-8"))
    raise TypeError(f"no default size for {type(value).__name__}; inject a sizer")


class ByteBudgetCache(Generic[K, V]):
    """Byte-ceilinged cache wrapping an unmodified `LRUCache`.

    Locking. `_lock` is an `RLock`, not a `Lock`, for a specific reason: `LRUCache` invokes
    the eviction listener *outside* its lock on the capacity path but *inside* it on the lazy
    expiry path. The listener is therefore re-entered from a thread that already holds this
    wrapper's lock, and a plain `Lock` would self-deadlock on the expiry path. The listener
    also never calls back into the inner cache, so there is no lock-order inversion.
    """

    def __init__(
        self,
        *,
        max_bytes: int,
        entry_capacity: int = 1 << 20,
        sizer: Callable[[V], int] = default_sizer,
        policy: EvictionPolicy | None = None,
        default_ttl: float | None = None,
        clock: Callable[[], float] | None = None,
        sweep_on_pressure: bool = True,
    ) -> None:
        if max_bytes <= 0:
            raise ValueError(f"max_bytes must be positive, got {max_bytes}")
        self._max_bytes = max_bytes
        self._sizer = sizer
        self._sweep_on_pressure = sweep_on_pressure
        self._sizes: "OrderedDict[K, int]" = OrderedDict()  # front == least recent
        self._bytes = 0
        self._lock = threading.RLock()
        kwargs = {} if clock is None else {"clock": clock}
        self._cache: LRUCache[K, V] = LRUCache(
            entry_capacity,
            policy=policy,
            default_ttl=default_ttl,
            on_evict=self._forget,
            **kwargs,  # type: ignore[arg-type]
        )
        self.byte_evictions = 0
        self.swept_bytes = 0

    # -- accounting --------------------------------------------------------------------
    def _forget(self, eviction: Eviction[K, V]) -> None:
        """Listener: the inner cache dropped a key on its own (entry capacity, or lazy TTL)."""
        with self._lock:
            size = self._sizes.pop(eviction.key, None)
            if size is not None:
                self._bytes -= size

    def _reconcile(self) -> None:
        """`delete` and `purge_expired` do not notify, so reclaim their bytes by hand."""
        for key in list(self._sizes):
            if key not in self._cache:
                self._bytes -= self._sizes.pop(key)

    @property
    def byte_size(self) -> int:
        with self._lock:
            return self._bytes

    @property
    def max_bytes(self) -> int:
        return self._max_bytes

    @property
    def stats(self):  # noqa: ANN201 - mirrors LRUCache.stats
        return self._cache.stats

    # -- reads -------------------------------------------------------------------------
    def get(self, key: K, default: V | None = None) -> V | None:
        with self._lock:
            value = self._cache.get(key, default=_ABSENT)  # type: ignore[arg-type]
            if value is _ABSENT:
                return default
            self._sizes.move_to_end(key)  # keep the wrapper's recency in step with the cache
            return value

    def __contains__(self, key: object) -> bool:
        return key in self._cache

    def __len__(self) -> int:
        return len(self._cache)

    def keys(self) -> Iterator[K]:
        with self._lock:
            return iter(list(reversed(self._sizes)))  # most-recent first

    # -- writes ------------------------------------------------------------------------
    def put(self, key: K, value: V, *, ttl: float | None = None) -> list[K]:
        size = self._sizer(value)
        if size > self._max_bytes:
            raise ValueTooLargeError(
                f"{key!r} needs {size}B, budget is {self._max_bytes}B; refusing to "
                f"evict a warm cache for a value that still would not fit"
            )
        with self._lock:
            previous = self._sizes.pop(key, None)
            if previous is not None:
                self._bytes -= previous
            self._cache.put(key, value, ttl=ttl)
            self._sizes[key] = size
            self._bytes += size
            return self._make_room(protect=key)

    def delete(self, key: K) -> bool:
        with self._lock:
            removed = self._cache.delete(key)
            if removed:
                self._bytes -= self._sizes.pop(key, 0)
            return removed

    def purge_expired(self) -> int:
        with self._lock:
            swept = self._cache.purge_expired()
            self._reconcile()
            return swept

    # -- the renegotiated eviction path ------------------------------------------------
    def _make_room(self, *, protect: K) -> list[K]:
        if self._bytes <= self._max_bytes:
            return []

        if self._sweep_on_pressure:
            # The load-bearing line. Dead bytes are reclaimed before any live key is
            # considered, so `purge_expired` stays an optimisation for the caller.
            before = self._bytes
            if self._cache.purge_expired():
                self._reconcile()
                self.swept_bytes += before - self._bytes

        victims: list[K] = []
        while self._bytes > self._max_bytes:
            victim = next((k for k in self._sizes if k != protect), None)
            if victim is None:  # unreachable: size <= max_bytes was checked in put
                break
            self._cache.delete(victim)
            self._bytes -= self._sizes.pop(victim)
            self.byte_evictions += 1
            victims.append(victim)
        return victims


def main() -> None:
    kb = lambda n: b"x" * n  # noqa: E731 - a sizer-friendly value of known length

    # --- zero, one, or many victims for a single put ----------------------------------
    cache: ByteBudgetCache[str, bytes] = ByteBudgetCache(max_bytes=1000)
    assert cache.put("a", kb(300)) == []
    assert cache.put("b", kb(300)) == []
    assert cache.put("c", kb(300)) == []
    assert cache.byte_size == 900, cache.byte_size
    assert cache.get("a") == kb(300), "reading a makes b the coldest key"

    one = cache.put("d", kb(400))
    assert one == ["b"], one
    assert cache.byte_size == 1000, cache.byte_size
    print(f"one victim:   put(d,400B) evicted {one}, now {cache.byte_size}B/1000B")

    many = cache.put("e", kb(700))
    assert many == ["c", "a", "d"], many  # LRU order, three keys for one write
    assert cache.byte_size == 700, cache.byte_size
    assert sorted(cache.keys()) == ["e"], sorted(cache.keys())
    print(f"three victims: put(e,700B) evicted {many} — 'exactly one' is dead")

    zero = cache.put("f", kb(200))
    assert zero == [], zero
    assert cache.byte_size == 900

    # --- oversized is rejected, not accommodated --------------------------------------
    try:
        cache.put("whale", kb(1200))
    except ValueTooLargeError as exc:
        print(f"rejected:     {str(exc)[:58]}...")
    else:  # pragma: no cover
        raise AssertionError("a 1200B value must not be admitted to a 1000B cache")
    assert cache.byte_size == 900, "a rejected put must not disturb the cache"
    assert sorted(cache.keys()) == ["e", "f"], sorted(cache.keys())

    # --- purge_expired is now load-bearing: the unresolved version ---------------------
    naive_clock = FakeClock()
    naive: ByteBudgetCache[str, bytes] = ByteBudgetCache(
        max_bytes=1000, clock=naive_clock, sweep_on_pressure=False
    )
    naive.put("live", kb(400))  # no TTL: this one must survive
    naive.put("dead", kb(400), ttl=5.0)
    naive_clock.advance(6.0)
    assert "dead" not in naive, "expired to a reader..."
    assert naive.byte_size == 800, "...but still holding 400 bytes against the budget"
    lost = naive.put("new", kb(400))
    assert lost == ["live"], lost
    assert "live" not in naive and "dead" in naive._sizes  # noqa: SLF001 - showing the wreckage
    print(f"unresolved:   evicted {lost} (live!) while 400B of expired data sat there")

    # --- and the resolution -----------------------------------------------------------
    fixed_clock = FakeClock()
    fixed: ByteBudgetCache[str, bytes] = ByteBudgetCache(max_bytes=1000, clock=fixed_clock)
    fixed.put("live", kb(400))
    fixed.put("dead", kb(400), ttl=5.0)
    fixed_clock.advance(6.0)
    kept = fixed.put("new", kb(400))
    assert kept == [], kept  # the hard part: zero live victims
    assert fixed.swept_bytes == 400, fixed.swept_bytes
    assert fixed.byte_size == 800, fixed.byte_size
    assert fixed.get("live") == kb(400), "the live key survives the pressure"
    assert fixed.get("dead") is None
    assert fixed.byte_evictions == 0, fixed.byte_evictions
    print(f"resolved:     swept {fixed.swept_bytes}B of dead data first, evicted {kept}")

    # --- the ceiling holds under concurrent writers -----------------------------------
    shared: ByteBudgetCache[int, bytes] = ByteBudgetCache(max_bytes=4000)
    errors: list[BaseException] = []

    def hammer(worker: int) -> None:
        try:
            for i in range(300):
                shared.put((worker * 300 + i) % 120, kb(100 + (i % 5) * 50))
                shared.get(i % 120)
        except BaseException as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=hammer, args=(w,)) for w in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, errors
    assert shared.byte_size <= 4000, shared.byte_size
    tracked = sum(shared._sizes.values())  # noqa: SLF001 - invariant check
    assert tracked == shared.byte_size, (tracked, shared.byte_size)
    assert len(shared._sizes) == len(shared), (len(shared._sizes), len(shared))  # noqa: SLF001
    print(f"concurrency:  {shared.byte_size}B/4000B, accounting exact across 6 writers")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
