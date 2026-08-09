"""Extension 2 (Senior) — Trending terms via a rotating hot window.

A pure all-time frequency trie cannot surface a breaking query. `python` has half a million
lifetime uses; a term that appeared an hour ago and is being typed thousands of times a minute is
still buried, and it will stay buried for weeks. Swapping in `RecencyWeightedRanker` does not fix
it either: a decayed score goes stale with **no write to invalidate it**, because caches are only
refreshed on `record`, so a term whose traffic stopped keeps its old score until something happens
to touch its path.

The production shape (README follow-up 4) is two indexes — a large slow one over all history and a
small hot one over recent traffic, merged at read time. This builds that, with the hot side as a
*pair* of fixed windows rather than one:

* `current` accumulates the window in progress; `previous` keeps the window just finished at half
  weight. **Rotation is a pointer hand-off under the lock** — `previous = current; current = fresh`
  — so there is no instant in which traffic from a second ago is invisible. A single-bucket design
  drops the whole trend to zero at every boundary, and that flicker is the bug the pair prevents.
* Rotation is evaluated lazily **on read as well as on write**, so a trend decays when traffic
  stops. Rotating only on writes would freeze a dead trend forever — the stale-cached-score
  problem again, one level up.
* A jump of two or more windows discards both buckets in O(1) instead of looping.

The blended score is `all_time + trend_weight * (current + 0.5 * previous)`, so overtaking an
entrenched term costs a computable amount of recent traffic; the demo asserts that threshold from
both sides. That is the anti-starvation property — a genuinely trending term *can* reach the top,
and the price is stated rather than emergent.

Client contract delta, and it is a real one: `suggest` no longer returns a deterministic order for
identical statistics. Ranking is now a function of the statistics **and the clock**, so two
identical keystrokes a window apart may legitimately differ with no write in between. Everything
else holds: `suggest` is still O(len(prefix)) (three prefix walks instead of one, a constant),
exact matches still precede fuzzy ones with their edit penalty, ties still break on the term, and
`record` still refreshes every ancestor of the term — now in two tiers instead of one, which is
the write amplification this design pays for freshness.

    python3 problems/typeahead-autocomplete/extension_2_trending_window.py
"""
from __future__ import annotations

import threading
import time
from typing import Callable

from solution import AutocompleteService, FakeClock, FrequencyRanker, Suggestion

PREVIOUS_WINDOW_WEIGHT = 0.5


class TrendingAutocomplete:
    """All-time index plus a rotating pair of recent-traffic indexes, merged at read time."""

    def __init__(
        self,
        k: int = 5,
        window_seconds: float = 900.0,
        trend_weight: float = 1.0,
        clock: Callable[[], float] = time.monotonic,
        candidate_factor: int = 3,
    ) -> None:
        self._k = k
        self._window = window_seconds
        self._trend_weight = trend_weight
        self._clock = clock
        # Each tier caches more than it serves, so the merge chooses from a wider candidate set
        # than any single tier would have offered alone.
        self._cache_k = k * candidate_factor
        self._all_time = self._new_tier()
        self._current = self._new_tier()
        self._previous = self._new_tier()
        self._window_started = clock()
        self._rotations = 0
        self._lock = threading.RLock()

    def _new_tier(self) -> AutocompleteService:
        # FrequencyRanker inside every tier, so a tier's score *is* its count and the blend below
        # is honest arithmetic rather than a mix of incomparable scales.
        return AutocompleteService(k=self._cache_k, ranker=FrequencyRanker(), clock=self._clock)

    # -- window management -------------------------------------------------
    def _rotate_if_due(self) -> None:
        with self._lock:
            elapsed = self._clock() - self._window_started
            if elapsed < self._window:
                return
            steps = int(elapsed // self._window)
            if steps >= 2:
                self._previous = self._new_tier()   # both windows are entirely in the past
            else:
                self._previous = self._current      # hand-off: never a gap
            self._current = self._new_tier()
            self._window_started += steps * self._window
            self._rotations += steps

    # -- write path --------------------------------------------------------
    def record(self, term: str, weight: int = 1) -> None:
        self._rotate_if_due()
        with self._lock:
            self._all_time.record(term, weight)
            self._current.record(term, weight)

    # -- read path ---------------------------------------------------------
    def suggest(self, prefix: str, limit: int | None = None) -> list[Suggestion]:
        self._rotate_if_due()
        limit = limit or self._k
        with self._lock:
            candidates: set[str] = set()
            fuzzy: list[Suggestion] = []
            for tier in (self._all_time, self._current, self._previous):
                for suggestion in tier.suggest(prefix, limit=self._cache_k):
                    if suggestion.edits:
                        fuzzy.append(suggestion)     # near misses keep the base contract's tier
                    else:
                        candidates.add(suggestion.term)
            exact = sorted(Suggestion(term, self._blend(term)) for term in candidates)
            if len(exact) >= limit:
                return exact[:limit]
            seen = {s.term for s in exact}
            tail = sorted(s for s in fuzzy if s.term not in seen)
            return exact + tail[: limit - len(exact)]

    def trend_score(self, term: str) -> float:
        """Recent-traffic component only: `current + 0.5 * previous`."""
        self._rotate_if_due()
        with self._lock:
            return self._trend(term)

    def _trend(self, term: str) -> float:
        current = self._current.stats_for(term)
        previous = self._previous.stats_for(term)
        return (current.count if current else 0) + PREVIOUS_WINDOW_WEIGHT * (
            previous.count if previous else 0
        )

    def _blend(self, term: str) -> float:
        lifetime = self._all_time.stats_for(term)
        return (lifetime.count if lifetime else 0) + self._trend_weight * self._trend(term)

    # -- views -------------------------------------------------------------
    @property
    def rotations(self) -> int:
        return self._rotations

    def all_time_suggest(self, prefix: str, limit: int | None = None) -> list[Suggestion]:
        """What the single-trie design would have answered. Kept for comparison."""
        return self._all_time.suggest(prefix, limit=limit or self._k)


SEED_TRAFFIC: list[tuple[str, int]] = [
    ("python", 500),
    ("pytorch", 400),
    ("pytest", 300),
    ("pypi", 200),
    ("pyramid", 1),
    ("java", 900),
]

WINDOW = 900.0


def main() -> None:
    clock = FakeClock()
    service = TrendingAutocomplete(k=3, window_seconds=WINDOW, trend_weight=1.0, clock=clock)
    for term, weight in SEED_TRAFFIC:
        service.record(term, weight)
    clock.advance(WINDOW * 2)          # let the seed traffic age out of both hot windows
    baseline = [s.term for s in service.suggest("py")]
    assert baseline == ["python", "pytorch", "pytest"], baseline
    assert service.rotations == 2, service.rotations
    assert service.trend_score("python") == 0.0
    print(f"all-time ordering, no recent traffic: suggest('py') -> {baseline}")

    # --- a burst inside the current window ---------------------------------
    for _ in range(400):
        service.record("pyramid")
    trending = [s.term for s in service.suggest("py")]
    assert trending[0] == "pyramid", trending
    assert service.trend_score("pyramid") == 400.0, service.trend_score("pyramid")
    assert service.suggest("py")[0].score == 401 + 400, service.suggest("py")[0]
    # ...visible at every prefix a user would actually type, not only at the term's own node.
    assert [s.term for s in service.suggest("p")][0] == "pyramid", service.suggest("p")
    assert [s.term for s in service.suggest("pyr")][0] == "pyramid"
    print(f"400 uses in one window: suggest('py') -> {trending} (blended "
          f"{service.suggest('py')[0].score:.0f} = 401 lifetime + 400 trend)")

    # --- and the single-trie design would still be showing python ----------
    all_time = [s.term for s in service.all_time_suggest("py")]
    assert all_time[0] == "python", all_time
    assert all_time == ["python", "pyramid", "pytorch"], all_time
    print(f"the all-time tier alone still answers {all_time} — the hot window is what made the "
          "spike visible now rather than after it stops being news")

    # --- crossing a window boundary must not flicker -----------------------
    before = service.trend_score("pyramid")
    clock.advance(WINDOW)              # current -> previous, fresh current
    after = service.trend_score("pyramid")
    assert service.rotations == 3, service.rotations
    assert after == before * PREVIOUS_WINDOW_WEIGHT == 200.0, (before, after)
    assert [s.term for s in service.suggest("py")][0] == "pyramid", "the trend must not vanish at the seam"
    print(f"window rotated: trend {before:.0f} -> {after:.0f} at half weight, pyramid still leads — "
          "no instant in which recent traffic was invisible")

    # --- ...and then it decays to nothing, with no write to trigger it -----
    clock.advance(WINDOW * 2)
    assert service.trend_score("pyramid") == 0.0, service.trend_score("pyramid")
    assert service.rotations == 5, service.rotations
    cooled = [s.term for s in service.suggest("py")]
    assert cooled == ["python", "pyramid", "pytorch"], cooled
    print(f"two silent windows later: trend is 0 with no write in between, ranking back to "
          f"pure lifetime demand -> {cooled}")

    # --- the exact price of overtaking, asserted from both sides -----------
    calm = TrendingAutocomplete(k=3, window_seconds=WINDOW, trend_weight=1.0, clock=FakeClock())
    calm.record("python", 500)         # lifetime 500 + trend 500 = 1000
    calm.record("pyramid", 498)        # 498 + 498 = 996: not enough
    assert [s.term for s in calm.suggest("py")][0] == "python", calm.suggest("py")
    calm.record("pyramid", 1)          # 998: still not enough
    assert [s.term for s in calm.suggest("py")][0] == "python", calm.suggest("py")
    calm.record("pyramid", 1)          # 1000: a tie, broken by term
    top = calm.suggest("py")
    assert top[0].term == "pyramid" and top[0].score == 1000.0, top
    assert top[1].term == "python" and top[1].score == 1000.0, top
    print(f"overtake threshold is arithmetic, not luck: {top[0].term}={top[0].score:.0f} vs "
          f"{top[1].term}={top[1].score:.0f}, tie broken by term exactly as the contract promises")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
