"""Extension 3 (Staff) — Per-request filtering, and the recall we can no longer promise.

**The requirement.** The search box now sits on a storefront. A suggestion must only be shown if
the product is in stock in the shopper's region, and that varies per request, so it cannot be
baked into the index. Product's ask, verbatim: "if there is a matching in-stock product under
what they typed, show it."

**The contradiction.** The contract's headline guarantee is that `suggest` costs
`O(len(prefix))`, "independent of how many terms share that prefix" — it says this "is the entire
product requirement, and it is the one guarantee a caller builds a UI around". That guarantee is
bought by materialising a top-K list on every node. A per-request predicate is invisible to that
precomputation, so post-filtering a cached top-K produces **false empties**: `sh` has fifty
matches, the cached twelve are all sold out, and the shopper is told nothing matches even though
something does. Getting it right means scanning the subtree under the prefix, which is exactly
the cost the cache exists to avoid — and it is unbounded in the number of terms sharing the
prefix, which is the one thing the contract promised it would never be.

Completeness under an arbitrary per-request predicate and constant-cost prefix answers cannot
both hold. There is no clever data structure that rescues this, because the predicate is not
known when the cache is built.

**The resolution.** Keep the cost guarantee; weaken recall, explicitly and measurably.

* Cache at `K * over_fetch` and serve `K`, so the filter has a wider window to work with. This is
  the contract's own advice — "cache at the largest K you will ever serve and slice down" —
  applied to selectivity instead of page size. Cost stays `O(len(prefix) + K*over_fetch)`, still
  independent of how many terms share the prefix.
* **Soundness stays exact.** Every suggestion returned matches the prefix *and* passes the
  predicate. There are no false positives, ever; a shopper is never shown something out of stock.
* **Recall becomes bounded, and the bound is stated:** a term is guaranteed to be returned if it
  ranks within the top `K * over_fetch` for that prefix. Below that it may be missed.
* `truncated` is the honesty flag. It is `False` when the whole candidate window was *not*
  consumed — which means the prefix was narrow enough that the answer is complete, and an empty
  result genuinely means "nothing matches". It is `True` only when the window was exhausted, so
  the UI can say "keep typing to narrow this down" rather than "no results", which is a lie.
* The exact answer still exists, as `suggest_exhaustive`, documented as `O(terms under prefix)`
  and meant for offline evaluation of how often the fast path misses. Keeping it in the codebase
  is how the approximation stays measurable instead of becoming folklore.

Rejected: simply raising `K` for everyone. It multiplies the memory of *every* node in the trie by
the worst-case selectivity of any filter, and it still only moves the cliff rather than removing
it — it converts a stated bound into an unstated one.

Client contract delta. `suggest(prefix, limit)` is unchanged and still complete. The new
`suggest(prefix, predicate)` makes a **weaker promise on purpose**: sound but not complete, with
recall bounded by `K * over_fetch` and truncation reported on the result rather than inferred
from an empty list. A caller must branch on `truncated`; treating a short filtered result the way
it treats a short unfiltered one is now a bug.

    python3 problems/typeahead-autocomplete/extension_3_filtered_suggestions.py
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable

from solution import AutocompleteService, FakeClock, FrequencyRanker, Ranker, Suggestion

Predicate = Callable[[str], bool]


@dataclass(frozen=True, slots=True)
class FilteredResult:
    """Suggestions plus the two numbers a caller needs to know how much to trust them."""

    suggestions: list[Suggestion]
    truncated: bool   # the candidate window was consumed; matches may exist below it
    cost: int         # trie nodes walked plus candidates examined

    @property
    def terms(self) -> list[str]:
        return [s.term for s in self.suggestions]


class FilteredAutocomplete:
    """Prefix suggestions under a per-request predicate, with bounded recall."""

    def __init__(
        self,
        k: int = 5,
        over_fetch: int = 4,
        ranker: Ranker | None = None,
        clock: Callable[[], float] = FakeClock(),
        max_edits: int = 1,
    ) -> None:
        self._k = k
        self._window = k * over_fetch
        self._ranker: Ranker = ranker or FrequencyRanker()
        self._clock = clock
        self._service = AutocompleteService(
            k=self._window, ranker=self._ranker, clock=clock, max_edits=max_edits
        )

    def record(self, term: str, weight: int = 1) -> None:
        self._service.record(term, weight)

    @property
    def recall_bound(self) -> int:
        """A term ranked within this many positions for a prefix is guaranteed to be returned."""
        return self._window

    # -- the fast path: constant cost, bounded recall -----------------------
    def suggest(self, prefix: str, predicate: Predicate, limit: int | None = None) -> FilteredResult:
        limit = limit or self._k
        raw = self._service.suggest(prefix, limit=self._window)
        exact = [s for s in raw if s.edits == 0]
        near = [s for s in raw if s.edits]
        picked = [s for s in exact if predicate(s.term)][:limit]
        if len(picked) < limit:
            picked += [s for s in near if predicate(s.term)][: limit - len(picked)]
        # The window is only "consumed" when the exact tier filled it. If it did not, every
        # matching term under this prefix was examined and an empty answer is the truth.
        truncated = len(picked) < limit and len(exact) >= self._window
        return FilteredResult(picked, truncated, len(prefix) + 1 + len(raw))

    # -- the exact path, kept so the approximation stays measurable ---------
    def suggest_exhaustive(
        self, prefix: str, predicate: Predicate, limit: int | None = None
    ) -> FilteredResult:
        """O(terms under prefix). Exact prefix matches only — no fuzzy tier."""
        limit = limit or self._k
        node = self._service._trie.walk(prefix.strip().lower())  # noqa: SLF001 - deliberate
        cost = len(prefix) + 1
        if node is None:
            return FilteredResult([], False, cost)
        matches: list[str] = []
        stack = [(prefix.strip().lower(), node)]
        while stack:
            text, current = stack.pop()
            cost += 1
            if current.is_term and predicate(text):
                matches.append(text)
            for char, child in current.child_items():
                stack.append((text + char, child))
        now = self._clock()
        scored = sorted(
            Suggestion(term, self._ranker.score(self._service.stats_for(term), now))
            for term in matches
        )
        return FilteredResult(scored[:limit], False, cost)


def build(term_count: int, in_stock: Iterable[str]) -> tuple[FilteredAutocomplete, set[str]]:
    """`term_count` shoe SKUs under the prefix 'sh', most popular first."""
    stock = set(in_stock)
    service = FilteredAutocomplete(k=3, over_fetch=4, clock=FakeClock())
    for i in range(term_count):
        service.record(f"shoe-{i:03d}", weight=10_000 - i * 10)
    return service, stock


def main() -> None:
    service, stock = build(50, in_stock={"shoe-030"})
    everything = lambda term: True                                    # noqa: E731
    available = lambda term: term in stock                            # noqa: E731
    assert service.recall_bound == 12

    unfiltered = service.suggest("sh", everything)
    assert unfiltered.terms == ["shoe-000", "shoe-001", "shoe-002"], unfiltered.terms
    assert not unfiltered.truncated
    print(f"unfiltered suggest('sh') -> {unfiltered.terms} (cost {unfiltered.cost})")

    # --- the false empty, and the flag that stops it being a lie -----------
    missed = service.suggest("sh", available)
    assert missed.suggestions == [], missed.terms
    assert missed.truncated is True, "an empty filtered answer over a full window must say so"
    exact = service.suggest_exhaustive("sh", available)
    assert exact.terms == ["shoe-030"], exact.terms
    print(f"filtered suggest('sh') -> [] truncated={missed.truncated} (cost {missed.cost}); "
          f"the exhaustive scan finds {exact.terms} for {exact.cost} node visits")
    print("  -> the UI renders 'keep typing', never 'no results', because truncated is set")

    # --- the stated bound actually holds ------------------------------------
    service2, stock2 = build(50, in_stock={"shoe-005", "shoe-030"})
    within = service2.suggest("sh", lambda t: t in stock2)
    assert within.terms == ["shoe-005"], within.terms
    ranked = [s.term for s in service2.suggest("sh", everything, limit=12).suggestions]
    assert "shoe-005" in ranked and "shoe-030" not in ranked
    # A partial answer over a consumed window is still flagged. Finding *a* match does not make
    # the answer complete: shoe-030 is in stock, ranks 31st, and was genuinely missed. Clearing
    # the flag here because the list came back non-empty is the subtle version of the same lie
    # the empty case tells — it would report a lossy answer as exhaustive.
    assert within.truncated is True, "a short answer over a full window may still be hiding matches"
    print(f"recall bound holds: shoe-005 ranks 6th (inside the top {service2.recall_bound}) and is "
          f"returned; shoe-030 ranks 31st, is missed, and truncated={within.truncated} says so")

    # --- soundness is never traded away ------------------------------------
    for result in (missed, within, service2.suggest("shoe-0", lambda t: t in stock2)):
        assert all(t in {"shoe-005", "shoe-030"} for t in result.terms), result.terms
    print("soundness is exact in every case: nothing out of stock is ever offered")

    # --- narrowing the prefix restores completeness, which is the escape ---
    narrow = service.suggest("shoe-03", available)
    narrow_exact = service.suggest_exhaustive("shoe-03", available)
    assert narrow.terms == narrow_exact.terms == ["shoe-030"], (narrow.terms, narrow_exact.terms)
    assert not narrow.truncated
    print(f"suggest('shoe-03') -> {narrow.terms}: only 10 terms share the prefix, the window was "
          "never full, so the fast path is complete and says so")

    # --- and the cost guarantee the whole trade exists to protect ----------
    small, _ = build(50, in_stock={"shoe-030"})
    large, _ = build(500, in_stock={"shoe-030"})
    fast_small = small.suggest("sh", available).cost
    fast_large = large.suggest("sh", available).cost
    slow_small = small.suggest_exhaustive("sh", available).cost
    slow_large = large.suggest_exhaustive("sh", available).cost
    assert fast_small == fast_large == 15, (fast_small, fast_large)
    assert slow_large > 5 * slow_small, (slow_small, slow_large)
    print(f"vocabulary 50 -> 500 under the same prefix: fast path cost {fast_small} -> {fast_large} "
          f"(flat), exhaustive {slow_small} -> {slow_large} (linear in the subtree)")
    print("  -> that flat number is the guarantee we refused to give up, and recall is what paid")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
