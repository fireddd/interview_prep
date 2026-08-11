"""Extension 2 (Senior) — Reaping expired links without scanning the table.

Expiry today is lazy: `resolve` notices the link is dead, deletes it, and raises. That is correct
and it is not enough. A promo link that nobody ever clicks again is never resolved, so it is never
reaped — it sits in memory forever, it keeps its code out of circulation, and (the part that
actually bites) it keeps the owner's idempotency entry alive so `stats` and dashboards still count
it as a live link. Somebody has to walk the expired ones on a schedule, and "walk" must not mean
"scan every link", because the whole point of a shortener is that there are a great many links and
very few of them expire in any given minute.

So: a min-heap keyed on expiry time, and `sweep_expired(budget=...)` that touches only entries that
are actually due. Two things make this Senior rather than a for-loop.

**Stale index entries are the normal case, not the error case.** The heap is a hint, never the
truth. An entry can point at a code that `resolve` already reaped, at a code its owner deleted, or
— the nasty one — at a code that was deleted and then re-claimed as somebody else's custom alias
with a later expiry. Reaping on the strength of the heap entry alone deletes a live link belonging
to a different customer. Every pop must re-read the link under the service lock and re-decide.

**It uncovers a real bug in the lazy reaper.** `resolve` deletes `self._links[code]` but leaves
`self._by_url[(owner, url)] -> code` behind. Shorten that URL again as the same owner and the
reuse path does `self._links[existing]` on a code that no longer exists: a bare `KeyError` out of
a public method. The sweep would have written the same bug a second time, so it is fixed once here
in a `_forget` helper that both paths share. The demo reproduces the base failure first.

Client contract delta: `shorten` no longer raises `KeyError` after a lazily-reaped link (it mints
a fresh code, which is what a caller expects). New `sweep_expired(*, budget=None) -> list[str]`,
intended for a housekeeping thread. `resolve`, `peek` and expiry semantics are unchanged — lazy
reaping stays, because a sweep on any interval still leaves a window in which an expired link
would otherwise resolve.

    python3 problems/url-shortener/extension_2_expiry_sweep.py
"""
from __future__ import annotations

import heapq
import threading
import time
from collections import Counter

from solution import (
    CodeNotFoundError,
    FakeClock,
    LinkExpiredError,
    ShortLink,
    UrlShortener,
)


class SweepingShortener(UrlShortener):
    """Subclass: the base offers no hook between allocating a code and inserting the link,
    and the expiry index has to be updated inside the same critical section as the delete.
    It reuses the service lock rather than adding a second one — the heap is service state,
    a push is a pointer move, and a second lock would buy nothing but a lock-ordering rule.

    The price of sharing the lock is that a sweep blocks resolves while it runs, which is
    exactly why `budget` exists: the housekeeping thread calls this in a loop with a small
    budget instead of holding the lock for a hundred thousand reaps.
    """

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._expiry: list[tuple[float, str]] = []  # min-heap of (expires_at, code)
        self._origin: dict[str, tuple[str, str]] = {}  # code -> (owner, url), for O(1) forgetting
        self.sweep_pops = 0  # heap entries examined: the "not a table scan" evidence
        self.stale_entries = 0
        self.repaired_reuse_entries = 0

    # -- write --------------------------------------------------------------------------
    def shorten(self, long_url: str, **kwargs) -> ShortLink:
        link = super().shorten(long_url, **kwargs)
        with self._lock:
            self._origin[link.code] = (link.owner, link.long_url)
            if link.expires_at is not None:
                heapq.heappush(self._expiry, (link.expires_at, link.code))
        return link

    # -- read ---------------------------------------------------------------------------
    def resolve(self, code: str, **kwargs) -> str:
        try:
            return super().resolve(code, **kwargs)
        except LinkExpiredError:
            # The base reaper removed the link but not the reuse index. Fix it here, on the
            # cold path, so the owner can shorten that URL again.
            self._forget(code)
            raise

    # -- maintenance --------------------------------------------------------------------
    def sweep_expired(self, *, budget: int | None = None) -> list[str]:
        """Reap due links, oldest expiry first. O(reaped * log n), never O(links)."""
        now = self._clock()
        reaped: list[str] = []
        while budget is None or len(reaped) < budget:
            with self._lock:
                if not self._expiry or self._expiry[0][0] > now:
                    return reaped
                _, code = heapq.heappop(self._expiry)
                self.sweep_pops += 1
                link = self._links.get(code)
                if link is None:
                    self.stale_entries += 1  # already reaped on read, or deleted by its owner
                    continue
                if not link.is_expired(now):
                    # The code was recycled — deleted, then re-claimed with a later expiry.
                    # Trusting the heap entry here would delete a live link.
                    self.stale_entries += 1
                    if link.expires_at is not None:
                        heapq.heappush(self._expiry, (link.expires_at, code))
                    continue
                del self._links[code]
                self._forget_locked(code, link.owner, link.long_url)
                reaped.append(code)
        return reaped

    # -- helpers ------------------------------------------------------------------------
    def _forget(self, code: str) -> None:
        with self._lock:
            owner_url = self._origin.get(code)
            if owner_url is not None:
                self._forget_locked(code, *owner_url)

    def _forget_locked(self, code: str, owner: str, url: str) -> None:
        """Caller holds the lock. Drop the reuse entry only if it still points at *this* code,
        or a concurrent re-shorten of the same URL loses its brand new mapping."""
        if self._by_url.get((owner, url)) == code:
            del self._by_url[(owner, url)]
            self.repaired_reuse_entries += 1
        self._origin.pop(code, None)


class HalfReapingShortener(UrlShortener):
    """Reaps the link on read but forgets the `(owner, url)` index that points at it.

    Deliberately wrong. The shipped `UrlShortener` drops both together in `_forget`,
    so this class exists only to show what that costs — a lazily-reaped URL whose
    idempotency entry outlives it, and a re-shorten that indexes a missing key.
    Do not copy it.
    """

    def resolve(self, code: str, *, referrer: str = "direct", device: str = "desktop") -> str:
        now = self._clock()
        with self._lock:
            link = self._links.get(code)
            if link is None:
                raise CodeNotFoundError(code)
            if link.is_expired(now):
                del self._links[code]        # <-- _by_url still points here
                raise LinkExpiredError(f"{code} expired at {link.expires_at:.0f}")
            link.clicks += 1
            target = link.long_url
        self._analytics.record(ClickEvent(code, now, referrer, device))
        return target


def main() -> None:
    # -- 1. the bug the sweep would otherwise duplicate ----------------------------------
    broken = HalfReapingShortener(clock=FakeClock())
    doomed = broken.shorten("https://example.com/promo", owner="alice", ttl=60)
    broken._clock.advance(61)  # type: ignore[attr-defined]
    try:
        broken.resolve(doomed.code)
        raise AssertionError("the link must be expired")
    except LinkExpiredError:
        pass
    try:
        broken.shorten("https://example.com/promo", owner="alice")
        raise AssertionError("expected the half-reaping version to blow up here")
    except KeyError as exc:
        assert exc.args == (doomed.code,), exc.args
        print(f"half-reaping: re-shortening a reaped URL raises KeyError({doomed.code!r})")

    # the shipped class drops link and index together, so the same sequence is clean
    fixed = UrlShortener(clock=FakeClock())
    gone = fixed.shorten("https://example.com/promo", owner="alice", ttl=60)
    fixed._clock.advance(61)  # type: ignore[attr-defined]
    try:
        fixed.resolve(gone.code)
    except LinkExpiredError:
        pass
    fresh = fixed.shorten("https://example.com/promo", owner="alice")
    assert fresh.code not in (None, ""), fresh
    print(f"shipped:      re-shortening after a reap mints {fresh.code!r} cleanly")

    clock = FakeClock()
    svc = SweepingShortener(clock=clock)
    again_doomed = svc.shorten("https://example.com/promo", owner="alice", ttl=60)
    clock.advance(61)
    # The sweep, not a read, is what reclaims the link here — and it is the sweep that has to
    # drop the reuse entry alongside it. `_forget_locked` is the counterpart of the base class's
    # `_drop_link`: same invariant, different trigger.
    assert svc.sweep_expired() == [again_doomed.code]
    assert svc.repaired_reuse_entries == 1, svc.repaired_reuse_entries
    replacement = svc.shorten("https://example.com/promo", owner="alice")
    assert replacement.code != again_doomed.code, "a fresh code, not a resurrected one"
    assert svc.resolve(replacement.code) == "https://example.com/promo"
    print(f"swept: the reuse entry died with the link; re-shorten mints {replacement.code}")

    # -- 2. the sweep is proportional to what expired, not to what exists -----------------
    clock2 = FakeClock()
    big = SweepingShortener(clock=clock2)
    for i in range(5_000):
        big.shorten(f"https://example.com/evergreen/{i}", owner="alice")
    campaign = [
        big.shorten(f"https://example.com/campaign/{i}", owner="bob", ttl=3600).code
        for i in range(50)
    ]
    assert len(big) == 5_050, len(big)
    clock2.advance(3601)
    reaped = big.sweep_expired()
    assert sorted(reaped) == sorted(campaign), "exactly the expired links"
    assert big.sweep_pops == 50, f"touched {big.sweep_pops} heap entries for 50 expiries"
    assert len(big) == 5_000, len(big)
    assert big.sweep_expired() == [] and big.sweep_pops == 50, "a second sweep does no work"
    print(f"5050 links, 50 expired: swept 50, examined {big.sweep_pops} index entries, 0 rescans")

    # A bounded sweep so the housekeeping thread cannot hold the lock for a hundred thousand rows.
    for i in range(30):
        big.shorten(f"https://example.com/flash/{i}", owner="bob", ttl=60)
    clock2.advance(61)
    assert len(big.sweep_expired(budget=10)) == 10, "budget caps the work per call"
    assert len(big) == 5_020, len(big)
    assert len(big.sweep_expired()) == 20, "the rest on the next pass"
    print("budgeted sweep: 10 then 20, the heap survives being interrupted")

    # -- 3. a recycled code must not be reaped by its predecessor's index entry -----------
    clock3 = FakeClock()
    recycled = SweepingShortener(clock=clock3)
    first = recycled.shorten("https://example.com/old", owner="alice", alias="black-friday",
                             ttl=100)
    assert first.code == "black-friday"
    recycled.delete("black-friday", requester="alice")  # owner frees the alias early
    second = recycled.shorten("https://example.com/new", owner="bob", alias="black-friday",
                              ttl=10_000)
    clock3.advance(200)  # past the *first* link's expiry, nowhere near the second's
    assert recycled.sweep_expired() == [], "the stale entry must not delete bob's live link"
    assert recycled.stale_entries == 1, recycled.stale_entries  # only the due entry popped
    assert recycled.resolve("black-friday") == "https://example.com/new", "bob's link is intact"
    assert recycled.peek("black-friday").owner == "bob"
    clock3.advance(10_000)
    assert recycled.sweep_expired() == ["black-friday"], "and it is reaped at its own expiry"
    assert second.is_expired(clock3()), "expired on its own schedule"
    print("recycled alias: stale heap entry ignored, live link survives, reaped at its own time")

    # -- 4. exactly-once reaping when the sweeper races the readers ----------------------
    clock4 = FakeClock()
    race = SweepingShortener(clock=clock4)
    codes = [race.shorten(f"https://example.com/r/{i}", owner="alice", ttl=60).code
             for i in range(60)]
    clock4.advance(61)  # everything is expired before a single thread starts

    expired_errors: Counter[str] = Counter()
    not_found: Counter[str] = Counter()
    swept: list[str] = []
    tally_lock = threading.Lock()
    errors: list[BaseException] = []

    def reader() -> None:
        try:
            time.sleep(0.001)  # let the sweeper get in first, so both reapers are exercised
            for code in codes:
                try:
                    race.resolve(code)
                    raise AssertionError(f"{code} resolved after expiry")
                except LinkExpiredError:
                    with tally_lock:
                        expired_errors[code] += 1
                except CodeNotFoundError:
                    with tally_lock:
                        not_found[code] += 1
        except BaseException as exc:  # pragma: no cover - surfaced by the assert
            errors.append(exc)

    def sweeper() -> None:
        try:
            for _ in range(30):
                got = race.sweep_expired(budget=1)  # capped, so the readers must win some
                with tally_lock:
                    swept.extend(got)
        except BaseException as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=sweeper)]
    threads.extend(threading.Thread(target=reader) for _ in range(6))
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    race.sweep_expired()  # drain whatever the budgeted sweeper did not reach

    assert not errors, f"workers raised: {errors}"
    assert len(swept) == len(set(swept)), "the sweeper reaped no code twice"
    assert len(swept) <= 30, f"the sweeper's budget allows at most 30, saw {len(swept)}"
    assert sum(expired_errors.values()) == 60 - len(swept), "the readers reaped exactly the rest"
    for code in codes:
        reaped_once = expired_errors[code] + (1 if code in set(swept) else 0)
        assert reaped_once == 1, (code, expired_errors[code], code in set(swept))
    assert sum(expired_errors.values()) + sum(not_found.values()) == 6 * 60, "every read accounted"
    assert len(race) == 0, len(race)
    print(
        f"60 codes, 6 readers + 1 sweeper: {len(swept)} reaped by the sweep, "
        f"{sum(expired_errors.values())} by lazy reads, each code exactly once"
    )

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
