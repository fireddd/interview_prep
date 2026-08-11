"""Extension 2 (Senior) — The back-forward cache.

What makes Back feel instant in a real browser is not the history stacks, it is that the page you
left is kept *alive* — DOM, JS heap, half-played video, open sockets — and re-attached on return
instead of refetched. That is the bfcache, and it is a second lifecycle bolted to the side of the
history stacks: pages get suspended, restored, refused and evicted under a memory budget, on a
schedule that has very little to do with when history entries are created.

Built entirely on the existing `HistoryListener` seam — `Tab` and `Browser` are untouched. Four
rules fall out, and each is a real bug if you miss it:

  * **Suspend on leave, restore on arrive.** A PUSH suspends the page being left; a traversal
    suspends the departure page and tries to restore the arrival page.
  * **Only the endpoints of `go(n)`.** `back(3)` steps over two entries that never rendered.
    Restoring or reloading them would be work for a page nobody saw.
  * **REPLACE must not suspend.** A reload overwrites the current entry; caching the outgoing
    page would mean a later Back serves pre-reload content.
  * **A dropped entry drops its page.** An entry evicted by the per-tab cap can never be reached
    again, so a page still cached against it is a pure leak.

The cache is keyed by entry *identity*, not URL: the same URL can sit at three positions with
three different heaps. It therefore keeps a strong reference to every entry it caches — without
one, CPython may recycle the `id()` onto a new object and a Back press restores somebody else's
page.

**Where the seam runs out, stated rather than hidden.** `HistoryListener` reports navigation,
traversal and cap eviction. It does *not* report the two other ways an entry dies: the forward
branch being discarded by a push, and a tab being closed. Pages cached against those entries are
unreachable but still resident, and are reclaimed only by LRU pressure — the demo asserts this
leak rather than pretending it away. Closing it properly needs two more notifications
(`on_branch_discarded`, `on_tab_closed`), which is a core change and therefore not this tier.

Client contract delta: none to `Browser`. One new promise, deliberately narrow: **the bfcache is
a cache and never a source of truth.** A miss changes how a page arrives (a reload rather than a
restore), never whether the traversal works or where it lands. History is exact; the page under
it is best-effort, and `cache.last_arrival` says which you got.

    python3 problems/browser-history/extension_2_bfcache.py
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from solution import (
    Browser,
    Disposition,
    HistoryEntry,
    HistoryListener,
    NavigationType,
)

COSTS = {
    "https://video.example/watch": 40,
    "https://feed.example/": 30,
    "https://docs.example/spec": 30,
    "https://huge.example/map": 500,
}


def cost_of(url: str) -> int:
    return COSTS.get(url, 10)


@dataclass
class LivePage:
    """Stand-in for a renderer's live page: the DOM, the JS heap, the open sockets."""

    url: str
    cost: int
    heap: dict[str, Any] = field(default_factory=dict)
    suspended: bool = False


@dataclass
class CachedPage:
    entry: HistoryEntry  # strong ref on purpose: keyed by id(), so the object must stay alive
    page: LivePage
    used_at: int


class BFCache(HistoryListener):
    """Bounded store of suspended pages, driven purely by history notifications."""

    def __init__(self, *, budget: int, cost: Callable[[str], int] = cost_of) -> None:
        self.budget = budget
        self._cost = cost
        self._pages: dict[int, CachedPage] = {}
        self._live: dict[str, LivePage] = {}
        self._last: dict[str, HistoryEntry] = {}
        self._seq = 0
        self.loads: dict[str, int] = {}          # network fetches per URL
        self.hits = 0
        self.misses = 0
        self.evicted: list[str] = []
        self.refused: list[str] = []
        self.last_arrival = ""                   # "restore" or "load"

    # -- reading -----------------------------------------------------------
    @property
    def bytes_used(self) -> int:
        return sum(c.page.cost for c in self._pages.values())

    @property
    def size(self) -> int:
        return len(self._pages)

    def cached_urls(self) -> set[str]:
        return {c.entry.url for c in self._pages.values()}

    def live(self, tab_id: str) -> LivePage:
        return self._live[tab_id]

    # -- the renderer ------------------------------------------------------
    def _load(self, url: str) -> LivePage:
        self.loads[url] = self.loads.get(url, 0) + 1
        self.last_arrival = "load"
        return LivePage(url, self._cost(url))

    def _suspend(self, entry: HistoryEntry, page: LivePage) -> None:
        """Park the page being left. Refuse it outright if it cannot fit even in an empty cache:
        evicting everything for a page that still will not fit is strictly worse than not
        caching it at all."""
        if page.cost > self.budget:
            self.refused.append(page.url)
            return
        page.suspended = True
        self._seq += 1
        self._pages[id(entry)] = CachedPage(entry, page, self._seq)
        self._evict_to_fit(protect=id(entry))

    def _evict_to_fit(self, *, protect: int) -> None:
        while self.bytes_used > self.budget:
            victim = min((k for k in self._pages if k != protect),
                         key=lambda k: self._pages[k].used_at, default=None)
            if victim is None:          # the page we just parked is alone and still too big
                return
            self.evicted.append(self._pages.pop(victim).page.url)

    def _restore(self, entry: HistoryEntry) -> LivePage:
        cached = self._pages.pop(id(entry), None)
        if cached is None:
            self.misses += 1
            return self._load(entry.url)
        assert cached.entry is entry, "id() reuse: the cache must pin the entries it keys on"
        self.hits += 1
        self.last_arrival = "restore"
        cached.page.suspended = False
        return cached.page

    def _purge(self, entry: HistoryEntry) -> None:
        self._pages.pop(id(entry), None)

    # -- HistoryListener ---------------------------------------------------
    def on_navigated(self, tab_id: str, entry: HistoryEntry, disposition: Disposition) -> None:
        previous = self._last.get(tab_id)
        page = self._live.get(tab_id)
        if previous is not None and page is not None:
            if disposition is Disposition.PUSH:
                self._suspend(previous, page)
            else:
                # REPLACE overwrote the current entry object. Suspending the outgoing page here
                # would let a later Back serve pre-reload content; the entry it belonged to is
                # gone, so anything already cached against it is purged instead.
                self._purge(previous)
        self._live[tab_id] = self._load(entry.url)
        self._last[tab_id] = entry

    def on_traversed(self, tab_id: str, entry: HistoryEntry, delta: int) -> None:
        previous = self._last.get(tab_id)
        page = self._live.get(tab_id)
        if previous is not None and page is not None:
            self._suspend(previous, page)
        # Only the endpoint. The |delta| - 1 entries stepped over never rendered.
        self._live[tab_id] = self._restore(entry)
        self._last[tab_id] = entry

    def on_dropped(self, tab_id: str, entry: HistoryEntry) -> None:
        self._purge(entry)


def scenario_restore() -> None:
    """Back re-attaches the live page; go(n) touches only its endpoints; reload does not cache."""
    cache = BFCache(budget=100)
    browser = Browser(clock=lambda: 0.0, listeners=[cache])
    tab = browser.open_tab("https://video.example/watch", title="Video")

    watching = cache.live(tab.id)
    watching.heap["playhead"] = 137.5
    browser.navigate("https://docs.example/spec", title="Spec")
    assert watching.suspended is True
    browser.back()
    restored = cache.live(tab.id)
    assert restored is watching, "Back must re-attach the live page, not build a new one"
    assert restored.heap["playhead"] == 137.5
    assert cache.loads["https://video.example/watch"] == 1, cache.loads
    assert cache.last_arrival == "restore"
    print(f"back to the video: {cache.last_arrival}, playhead {restored.heap['playhead']} kept, "
          f"{cache.loads['https://video.example/watch']} network load ever")

    browser.forward()
    for url in ("https://a.example/1", "https://a.example/2", "https://a.example/3"):
        browser.navigate(url)
    hits_before, loads_before = cache.hits, dict(cache.loads)
    browser.back(3)
    assert tab.url == "https://docs.example/spec", tab.url
    assert cache.hits == hits_before + 1, (cache.hits, hits_before)
    assert cache.loads == loads_before, "the entries stepped over must not be touched"
    assert {"https://a.example/1", "https://a.example/2"} <= cache.cached_urls()
    print("back(3): 1 restore, 0 loads; the 2 pages stepped over stayed suspended exactly as "
          "they were")

    browser.forward(3)
    assert tab.url == "https://a.example/3"
    cache.live(tab.id).heap["draft"] = "half-typed"
    size_before, depth_before = cache.size, tab.back_depth
    browser.navigate("https://a.example/3", navigation=NavigationType.RELOAD)
    assert cache.size == size_before, "a reload must not suspend the page it is replacing"
    assert cache.loads["https://a.example/3"] == 2, cache.loads
    assert cache.live(tab.id).heap == {}
    assert tab.back_depth == depth_before
    assert (cache.hits, cache.misses) == (4, 0), (cache.hits, cache.misses)
    print(f"reload: refetched (loads={cache.loads['https://a.example/3']}), cache size unchanged "
          f"at {cache.size} — Back can never serve pre-reload content")


def scenario_budget() -> None:
    """The budget evicts; a miss is a reload, never a lost entry; an oversized page is refused."""
    cache = BFCache(budget=100)
    browser = Browser(clock=lambda: 0.0, listeners=[cache])
    tab = browser.open_tab("https://feed.example/", title="Feed")
    cache.live(tab.id).heap["scroll_items"] = 900

    browser.navigate("https://video.example/watch")   # suspends feed  (30)
    browser.navigate("https://docs.example/spec")     # suspends video (70)
    browser.navigate("https://pad.example/1")         # suspends docs  (100, at budget)
    browser.navigate("https://pad.example/2")         # suspends pad/1 (110 -> evict LRU)
    assert cache.bytes_used == 80 and cache.bytes_used <= cache.budget, cache.bytes_used
    assert cache.evicted == ["https://feed.example/"], cache.evicted

    browser.back(4)
    assert tab.url == "https://feed.example/", tab.url
    assert cache.last_arrival == "load" and cache.misses == 1
    assert cache.live(tab.id).heap == {}, "an evicted page comes back empty — it was refetched"
    assert tab.forward_depth == 4, "history is exact even where the cache is not"
    print(f"budget {cache.budget}: used {cache.bytes_used}, evicted {cache.evicted}; Back still "
          f"landed on {tab.url!r} with all {tab.forward_depth} forward entries — as a "
          f"{cache.last_arrival}, not a restore")

    # Navigating from a back position discards the forward branch. Nothing tells the cache.
    browser.navigate("https://huge.example/map")
    assert tab.forward_depth == 0
    reachable = {u.strip("[]") for u in tab.trail()}
    leaked = cache.cached_urls() - reachable
    assert leaked == {"https://docs.example/spec", "https://pad.example/1",
                      "https://pad.example/2"}, leaked
    print(f"the discarded forward branch leaked {len(leaked)} suspended pages: {sorted(leaked)} — "
          f"no on_branch_discarded notification exists, so only LRU will reclaim them")

    used_before = cache.bytes_used
    browser.navigate("https://pad.example/3")
    assert cache.refused == ["https://huge.example/map"], cache.refused
    assert cache.bytes_used == used_before, cache.bytes_used
    browser.back()
    assert tab.url == "https://huge.example/map"
    assert cache.last_arrival == "load" and cache.misses == 2
    print(f"a {cost_of('https://huge.example/map')}-unit page against a {cache.budget}-unit "
          f"budget was refused rather than evicting the world (used stayed {cache.bytes_used}); "
          f"its Back is a {cache.last_arrival}")


def scenario_lifetime() -> None:
    """No page outlives the entry that points at it — where the seam reports the death."""
    cache = BFCache(budget=100)
    browser = Browser(clock=lambda: 0.0, listeners=[cache], max_entries_per_tab=4)
    tab = browser.open_tab("https://cap.example/0")
    for index in range(1, 7):
        browser.navigate(f"https://cap.example/{index}")

    assert tab.back_depth + 1 == 4, tab.back_depth
    assert cache.cached_urls() == {"https://cap.example/3", "https://cap.example/4",
                                   "https://cap.example/5"}, cache.cached_urls()
    print(f"per-tab cap of 4: trail {tab.trail()}; the pages of the evicted prefix went with "
          f"their entries, leaving {sorted(cache.cached_urls())}")

    trail_before = tab.trail()
    browser.close_tab(tab.id)
    assert cache.size == 3, "closing a tab is not reported either — its pages are still resident"
    reopened = browser.reopen_closed_tab()
    assert reopened.trail() == trail_before
    browser.back(tab_id=reopened.id)
    assert reopened.url == "https://cap.example/5"
    assert cache.last_arrival == "load" and cache.hits == 0, (cache.last_arrival, cache.hits)
    print(f"reopened {reopened.id} with its trail intact and its cache cold: the restored entries "
          f"are new objects, so Back was a {cache.last_arrival} — the history came back, the "
          f"renderer state did not")


def main() -> None:
    scenario_restore()
    print()
    scenario_budget()
    print()
    scenario_lifetime()
    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
