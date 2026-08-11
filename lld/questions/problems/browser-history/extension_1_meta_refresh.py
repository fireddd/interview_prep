"""Extension 1 (SDE-1) — Timed meta refresh.

`<meta http-equiv="refresh" content="0;url=...">` is a redirect. `content="8;url=..."` is not:
the user sat on that page for eight seconds and read it, so Back must return *to it*. Real
browsers draw exactly this line — an instant client refresh is indistinguishable from a 3xx and
replaces, a delayed one is a page the user visited and pushes.

The whole point of this tier is that it costs nothing in `Tab` or `Browser`. `NavigationPolicy`
is already the seam that answers "push, replace or ignore", so a refresh rule is a policy that
wraps another policy and decides based on how long the current entry has been on screen —
`HistoryEntry.visited_at` is already recorded, and the clock is already injectable. If you found
yourself adding a `dwell` parameter to `Tab.navigate`, the Strategy seam was not being used.

Client contract delta: none. `navigate` still returns a `Disposition`, the caller still supplies
an honest `NavigationType`, and a server redirect chain still costs exactly one Back press
because its hops arrive with zero dwell. What changes is that a *timed* refresh now costs one
Back press instead of zero, which is the behaviour that stops "you are being redirected in 5
seconds" interstitials from being unescapable.

    python3 problems/browser-history/extension_1_meta_refresh.py
"""
from __future__ import annotations

from typing import Callable

from solution import (
    AlwaysPushPolicy,
    Browser,
    Disposition,
    HistoryEntry,
    NavigationPolicy,
    NavigationType,
    StandardNavigationPolicy,
)


class ManualClock:
    """`FakeClock` in solution.py advances one second per *call*, which is fine for timestamps
    and useless for measuring dwell — the policy reads the clock, so reading it would itself
    move time. This one only moves when the test says so."""

    def __init__(self, start: float = 1_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class MetaRefreshPolicy(NavigationPolicy):
    """Decorator: a REDIRECT that arrives after the user has been on the page long enough is a
    navigation, not a redirect hop.

    Composition rather than a subclass of `StandardNavigationPolicy`, so it wraps *any* policy —
    the kiosk, the always-push debug view — without knowing how that policy prices anything else.

    Three cases, in order:
      1. dwell < `quiet_seconds` — indistinguishable from a 3xx. Delegate (Standard replaces),
         which is what keeps the redirect trap closed.
      2. dwell >= `quiet_seconds` but the target is the URL we are already on — a self-refreshing
         dashboard. REPLACE, or the back button becomes a refresh counter, which is the same bug
         as F5 pushing.
      3. dwell >= `quiet_seconds` to a different URL — an interstitial the user actually read.
         PUSH, so one Back returns to it.
    """

    def __init__(self, inner: NavigationPolicy, *, clock: Callable[[], float],
                 quiet_seconds: float = 1.0) -> None:
        self._inner = inner
        self._clock = clock
        self.quiet_seconds = quiet_seconds

    def disposition(self, current: HistoryEntry | None, target: str,
                    navigation: NavigationType) -> Disposition:
        if current is None or navigation is not NavigationType.REDIRECT:
            return self._inner.disposition(current, target, navigation)
        dwell = self._clock() - current.visited_at
        if dwell < self.quiet_seconds:
            return self._inner.disposition(current, target, navigation)
        if target == current.url:
            return Disposition.REPLACE
        return Disposition.PUSH

    @property
    def name(self) -> str:
        return f"MetaRefresh({self._inner.name})"


def main() -> None:
    clock = ManualClock()
    policy = MetaRefreshPolicy(StandardNavigationPolicy(), clock=clock, quiet_seconds=1.0)
    browser = Browser(policy=policy, clock=clock)
    tab = browser.open_tab("https://news.example/", title="News")

    # --- 1. a server chain still collapses: every hop has zero dwell --------
    clock.advance(10)
    before = tab.back_depth
    browser.follow_redirect([
        "https://short.example/x7",
        "https://tracker.example/?to=article",
        "https://news.example/article",
    ])
    assert tab.back_depth == before + 1, tab.back_depth
    assert tab.url == "https://news.example/article", tab.url
    print(f"instant 3-hop chain: back_depth {before} -> {tab.back_depth} (still one Back press)")
    browser.back()
    assert tab.url == "https://news.example/", tab.url
    browser.forward()

    # --- 2. a timed refresh is a page the user read ------------------------
    clock.advance(8)  # the user sat on the article for eight seconds
    before = tab.back_depth
    disposition = browser.navigate("https://news.example/sponsor",
                                   title="Sponsor", navigation=NavigationType.REDIRECT)
    assert disposition is Disposition.PUSH, disposition
    assert tab.back_depth == before + 1, tab.back_depth
    print(f"8s meta refresh -> {disposition.name}; back_depth {before} -> {tab.back_depth}")
    landed = browser.back()
    assert landed.url == "https://news.example/article", landed.url
    print(f"  one Back returns to the page the user was reading: {landed.url!r}")
    browser.forward()

    # --- 3. a self-refreshing dashboard must not become a refresh counter --
    browser.navigate("https://status.example/live", title="Live status")
    before = tab.back_depth
    for _ in range(5):
        clock.advance(60)
        d = browser.navigate("https://status.example/live", title="Live status",
                             navigation=NavigationType.REDIRECT)
        assert d is Disposition.REPLACE, d
    assert tab.back_depth == before, tab.back_depth
    assert tab.current is not None and tab.current.visited_at == clock.now
    print(f"5 same-URL refreshes over 5 minutes: back_depth stayed {tab.back_depth}, "
          f"entry timestamp refreshed to {tab.current.visited_at:.0f}")

    # --- 4. the boundary is the dwell, not the URL -------------------------
    clock.advance(0.5)
    d = browser.navigate("https://status.example/incident", navigation=NavigationType.REDIRECT)
    assert d is Disposition.REPLACE, d
    assert tab.url == "https://status.example/incident"
    print(f"0.5s refresh to a new URL -> {d.name} (under the {policy.quiet_seconds}s line)")

    # --- 5. it wraps any policy, not just the standard one -----------------
    debug = Browser(policy=MetaRefreshPolicy(AlwaysPushPolicy(), clock=clock), clock=clock)
    debug.open_tab("https://start.example/")
    debug.follow_redirect(["https://short.example/x7", "https://tracker.example/?to=final",
                           "https://final.example/landing"])
    assert debug.focused.back_depth == 3, debug.focused.back_depth
    assert policy.name == "MetaRefresh(StandardNavigationPolicy)", policy.name
    print(f"wrapping AlwaysPushPolicy delegates untouched: back_depth "
          f"{debug.focused.back_depth}; policy name {policy.name!r}")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
