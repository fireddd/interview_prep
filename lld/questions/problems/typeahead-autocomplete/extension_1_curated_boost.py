"""Extension 1 (SDE-1) — Curated boosts for merchandised terms.

Marketing wants `pytest` pinned above organic traffic for the duration of a campaign. The wrong
way to do it is to call `record("pytest", 5000)` and let the counter carry the lie: raw usage
statistics are the feature store the ranker, the analytics and any future model all read, and
once they are inflated nobody can ever tell the campaign apart from real demand. The contract
says it out loud — `set_ranker` "guarantees raw usage statistics survive the swap untouched, only
derived scores change" — which is the sentence that tells you a boost is a *ranking* concern.

So this is a `Ranker` decorator: it wraps any other ranker and multiplies the score of curated
terms. Multiplicative rather than additive so it composes with `RecencyWeightedRanker` as well as
`FrequencyRanker` — a boosted term still decays, it just decays from higher up.

The boost table is immutable and publishing a change means constructing a new ranker and calling
`set_ranker`. That is not a limitation, it is the honest shape: every cached top-K on every node
has to be rebuilt for a boost to be visible at the prefixes users actually type, and `set_ranker`
is the one operation documented as a control-plane action that does exactly that.

Client contract delta: none. `record` and `suggest` behave identically, `stats_for` still returns
untouched counts, and swapping the plain ranker back reproduces the previous ordering exactly.

    python3 problems/typeahead-autocomplete/extension_1_curated_boost.py
"""
from __future__ import annotations

from collections.abc import Mapping

from solution import (
    AutocompleteService,
    FakeClock,
    FrequencyRanker,
    Ranker,
    RecencyWeightedRanker,
    TermStats,
)


class CuratedBoostRanker(Ranker):
    """Decorator: multiply the wrapped ranker's score for terms on a curated list.

    Knows nothing about how the inner ranker scores, which is why it survives the switch from
    popularity to recency without an edit.
    """

    def __init__(self, inner: Ranker, boosts: Mapping[str, float]) -> None:
        self._inner = inner
        self._boosts = {term.strip().lower(): float(factor) for term, factor in boosts.items()}
        if any(factor <= 0 for factor in self._boosts.values()):
            raise ValueError("a boost factor must be positive; use a blocklist to remove a term")

    def score(self, stats: TermStats, now: float) -> float:
        return self._inner.score(stats, now) * self._boosts.get(stats.term, 1.0)

    def boosted(self, term: str) -> float:
        return self._boosts.get(term.strip().lower(), 1.0)

    @property
    def name(self) -> str:
        return f"CuratedBoost({self._inner.name}, {len(self._boosts)} terms)"


SEED_TRAFFIC: list[tuple[str, int]] = [
    ("python", 120),
    ("pytorch", 90),
    ("pytest", 60),
    ("pypi", 40),
    ("pyramid", 10),
    ("java", 200),
    ("javascript", 150),
]


def main() -> None:
    clock = FakeClock()
    organic = FrequencyRanker()
    service = AutocompleteService(k=3, ranker=organic, clock=clock)
    for term, weight in SEED_TRAFFIC:
        service.record(term, weight)

    before_py = [s.term for s in service.suggest("py")]
    before_p = [s.term for s in service.suggest("p")]
    assert before_py == ["python", "pytorch", "pytest"], before_py
    print(f"organic  suggest('py') -> {before_py}")
    print(f"organic  suggest('p')  -> {before_p}")

    # --- the campaign: pytest x3, pyramid x8 -------------------------------
    campaign = CuratedBoostRanker(organic, {"pytest": 3.0, "PYRAMID": 8.0})
    service.set_ranker(campaign)

    after_py = [s.term for s in service.suggest("py")]
    assert after_py == ["pytest", "python", "pytorch"], after_py
    assert service.suggest("py")[0].score == 180.0, service.suggest("py")[0]
    # pyramid got the bigger multiplier and still did not make the cut: 10*8 = 80 is under
    # pytorch's organic 90. A boost is a multiplier on real demand, not an override, and a
    # merchandiser who wants a guaranteed slot needs a pin — which is a different feature.
    assert "pyramid" not in after_py, after_py
    assert campaign.boosted("pyramid") == 8.0
    assert [s.term for s in service.suggest("p")][0] == "pytest", service.suggest("p")
    print(f"campaign suggest('py') -> {after_py}   (pytest 60x3=180 > python 120)")
    print(f"campaign suggest('p')  -> {[s.term for s in service.suggest('p')]}  "
          "— the boost reached every ancestor prefix, not just the term's own node")

    # --- the guarantee that makes this safe: raw statistics are untouched --
    for term, weight in SEED_TRAFFIC:
        stats = service.stats_for(term)
        assert stats is not None and stats.count == weight, (term, stats)
    print("every TermStats.count is still exactly what real traffic put there")

    # --- and the campaign is reversible, bit for bit -----------------------
    service.set_ranker(organic)
    assert [s.term for s in service.suggest("py")] == before_py, service.suggest("py")
    assert [s.term for s in service.suggest("p")] == before_p, service.suggest("p")
    print("campaign ended: ordering restored exactly, because nothing but derived scores moved")

    # --- it composes with the other ranker, unchanged ----------------------
    clock.advance(7200)               # two half-lives for everything...
    service.record("pypi", 1)         # ...except this one
    decayed = CuratedBoostRanker(RecencyWeightedRanker(half_life_seconds=3600.0), {"pytest": 3.0})
    service.set_ranker(decayed)
    blended = service.suggest("py")
    assert [s.term for s in blended] == ["pytest", "pypi", "python"], blended
    assert round(blended[0].score, 4) == round(60 * 0.25 * 3.0, 4), blended[0]
    assert blended[1].score == 41.0, blended[1]   # pypi: 41 uses, none of them decayed yet
    print(f"boost x recency: suggest('py') -> {[s.term for s in blended]} "
          f"(pytest = 60 decayed to 15.0, boosted to {blended[0].score:.1f}; "
          "the decorator never had to know decay existed)")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
