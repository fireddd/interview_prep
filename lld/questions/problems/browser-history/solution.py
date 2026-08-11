"""Browser History — back/forward per tab, redirect collapsing, closed-tab restore, session dump.

Central abstraction: `Tab`, which owns a back stack, a current entry and a forward stack. Every
navigation semantic falls out of what each operation does to those three: a link push clears
forward, a redirect replaces the current entry instead of pushing, and `go(delta)` walks the
stacks without re-running the navigation policy.

Patterns: Strategy (NavigationPolicy for push/replace/ignore, VisitRecorder for normal vs
incognito), Memento (SessionSnapshot as JSON, and closed tabs on a reopen stack), Observer
(HistoryListener), Facade (Browser over tabs), injected clock for deterministic timestamps.
"""

from __future__ import annotations

import json
import threading
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Iterable

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class BrowserError(Exception):
    """Base class for navigation refusals."""


class NoHistoryError(BrowserError):
    """Back or forward was requested past the end of the stack."""


class UnknownTabError(BrowserError):
    """No tab with that id in this session."""


class NothingToReopenError(BrowserError):
    """The closed-tab stack is empty."""


class InvalidUrlError(BrowserError):
    """The address bar contents are not a navigable URL."""


# ---------------------------------------------------------------------------
# Entries
# ---------------------------------------------------------------------------


class NavigationType(Enum):
    """Why the navigation happened. This is not decoration: the policy that decides push versus
    replace keys off it, and so does whether the visit is recorded in the history page."""

    TYPED = "TYPED"          # user typed in the address bar
    LINK = "LINK"            # clicked a link
    REDIRECT = "REDIRECT"    # server sent a 3xx
    RELOAD = "RELOAD"        # F5
    RESTORE = "RESTORE"      # session or closed-tab restore
    TRAVERSE = "TRAVERSE"    # back, forward or go(n)


@dataclass(slots=True)
class HistoryEntry:
    """One position in a tab's history.

    Scroll offset and form state live here rather than on the page because they are what makes
    going *back* different from navigating to the same URL again: a browser restores where you
    were, not just what you were looking at.
    """

    url: str
    title: str = ""
    visited_at: float = 0.0
    scroll: int = 0
    form_state: dict[str, str] = field(default_factory=dict)
    navigation: NavigationType = NavigationType.TYPED

    @property
    def host(self) -> str:
        rest = self.url.split("://", 1)[-1]
        return rest.split("/", 1)[0]

    def to_dict(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "title": self.title,
            "visited_at": self.visited_at,
            "scroll": self.scroll,
            "form_state": dict(self.form_state),
            "navigation": self.navigation.value,
        }

    @staticmethod
    def from_dict(raw: dict[str, Any]) -> "HistoryEntry":
        return HistoryEntry(
            url=raw["url"],
            title=raw.get("title", ""),
            visited_at=raw.get("visited_at", 0.0),
            scroll=raw.get("scroll", 0),
            form_state=dict(raw.get("form_state", {})),
            navigation=NavigationType(raw.get("navigation", "TYPED")),
        )

    def __repr__(self) -> str:
        return f"Entry({self.url!r})"


# ---------------------------------------------------------------------------
# Navigation policy — Strategy over "push, replace, or ignore?"
# ---------------------------------------------------------------------------


class Disposition(Enum):
    PUSH = "PUSH"        # new entry; forward stack is discarded
    REPLACE = "REPLACE"  # overwrite the current entry; back stack untouched
    IGNORE = "IGNORE"    # do nothing at all


class NavigationPolicy(ABC):
    """Decides what a navigation does to the stacks.

    This is the single most under-appreciated part of browser history. "Every navigation pushes"
    produces a back button that walks you through a redirect chain one hop at a time and a reload
    that adds an entry, both of which real browsers deliberately avoid.
    """

    @abstractmethod
    def disposition(self, current: HistoryEntry | None, target: str,
                    navigation: NavigationType) -> Disposition: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class StandardNavigationPolicy(NavigationPolicy):
    """What a real browser does. Redirects and reloads replace; everything else pushes."""

    def disposition(self, current: HistoryEntry | None, target: str,
                    navigation: NavigationType) -> Disposition:
        if current is None:
            return Disposition.PUSH
        if navigation is NavigationType.REDIRECT:
            # A 3xx must not leave a step in the back stack, or Back bounces the user forward
            # again through the same redirect — the classic redirect trap.
            return Disposition.REPLACE
        if navigation is NavigationType.RELOAD:
            return Disposition.REPLACE
        if navigation is NavigationType.LINK and target == current.url:
            return Disposition.REPLACE  # clicking a link to the page you are on is a reload
        return Disposition.PUSH


class AlwaysPushPolicy(NavigationPolicy):
    """Every hop is an entry. Useful for a debugging or crawler view where the redirect chain is
    the thing you want to see, and included to make the difference concrete."""

    def disposition(self, current: HistoryEntry | None, target: str,
                    navigation: NavigationType) -> Disposition:
        return Disposition.PUSH


class KioskPolicy(NavigationPolicy):
    """A single-page kiosk: never accumulate history, and refuse to leave the allowed host."""

    def __init__(self, allowed_host: str) -> None:
        self.allowed_host = allowed_host

    def disposition(self, current: HistoryEntry | None, target: str,
                    navigation: NavigationType) -> Disposition:
        host = target.split("://", 1)[-1].split("/", 1)[0]
        if host != self.allowed_host:
            return Disposition.IGNORE
        return Disposition.PUSH if current is None else Disposition.REPLACE


# ---------------------------------------------------------------------------
# Visit recording — Strategy, and the reason incognito is one line
# ---------------------------------------------------------------------------


class VisitRecorder(ABC):
    """The history *page* — the searchable log of everywhere you have been — as opposed to a
    tab's back stack. Separating them is what makes private browsing a swap rather than a flag
    threaded through every method."""

    @abstractmethod
    def record(self, tab_id: str, entry: HistoryEntry) -> None: ...

    @abstractmethod
    def search(self, needle: str) -> list[HistoryEntry]: ...

    @abstractmethod
    def __len__(self) -> int: ...


class PersistentVisitLog(VisitRecorder):
    """Append-only, with a per-URL visit count so a real implementation could rank by frecency."""

    def __init__(self) -> None:
        self._visits: list[tuple[str, HistoryEntry]] = []
        self._counts: dict[str, int] = {}
        self._lock = threading.Lock()

    def record(self, tab_id: str, entry: HistoryEntry) -> None:
        with self._lock:
            self._visits.append((tab_id, entry))
            self._counts[entry.url] = self._counts.get(entry.url, 0) + 1

    def search(self, needle: str) -> list[HistoryEntry]:
        lowered = needle.lower()
        with self._lock:
            return [
                e for _, e in self._visits
                if lowered in e.url.lower() or lowered in e.title.lower()
            ]

    def visit_count(self, url: str) -> int:
        with self._lock:
            return self._counts.get(url, 0)

    def most_visited(self, limit: int = 3) -> list[tuple[str, int]]:
        with self._lock:
            return sorted(self._counts.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]

    def __len__(self) -> int:
        with self._lock:
            return len(self._visits)


class IncognitoVisitLog(VisitRecorder):
    """Records nothing. The back button still works inside the window — that is the tab's own
    stack — but nothing survives the window closing, which is exactly the product promise."""

    def record(self, tab_id: str, entry: HistoryEntry) -> None:
        return None

    def search(self, needle: str) -> list[HistoryEntry]:
        return []

    def __len__(self) -> int:
        return 0


# ---------------------------------------------------------------------------
# Observers
# ---------------------------------------------------------------------------


class HistoryListener(ABC):
    """Anything watching navigation: the toolbar, telemetry, an extension."""

    def on_navigated(self, tab_id: str, entry: HistoryEntry, disposition: Disposition) -> None: ...

    def on_traversed(self, tab_id: str, entry: HistoryEntry, delta: int) -> None: ...

    def on_dropped(self, tab_id: str, entry: HistoryEntry) -> None: ...


class Toolbar(HistoryListener):
    """Back and forward button state for the focused tab, plus the address bar."""

    def __init__(self) -> None:
        self.address = ""
        self.back_enabled = False
        self.forward_enabled = False

    def refresh(self, tab: "Tab") -> None:
        self.address = tab.current.url if tab.current else ""
        self.back_enabled = tab.can_go_back
        self.forward_enabled = tab.can_go_forward


class DropAudit(HistoryListener):
    """Entries evicted by the per-tab cap. Worth surfacing: they are pages Back can never reach."""

    def __init__(self) -> None:
        self.dropped: list[str] = []

    def on_dropped(self, tab_id: str, entry: HistoryEntry) -> None:
        self.dropped.append(entry.url)


# ---------------------------------------------------------------------------
# The tab
# ---------------------------------------------------------------------------


class Tab:
    """One tab's history: a back stack, a current entry, a forward stack.

    The three-part split is not the only representation — a list plus an index is equivalent — but
    it makes the two rules that define browser navigation impossible to get wrong. Pushing appends
    the old current to `back` and *clears* `forward`; traversing moves entries between the stacks
    and touches nothing else. With a list-and-index you have to remember to truncate on push, and
    forgetting is the single most common bug in this problem.
    """

    def __init__(
        self,
        tab_id: str,
        *,
        max_entries: int = 50,
        policy: NavigationPolicy | None = None,
        clock: Callable[[], float] = lambda: 0.0,
    ) -> None:
        self.id = tab_id
        self.max_entries = max_entries
        self.policy = policy or StandardNavigationPolicy()
        self._clock = clock
        self._back: deque[HistoryEntry] = deque()
        self._current: HistoryEntry | None = None
        self._forward: list[HistoryEntry] = []
        self._dropped: list[HistoryEntry] = []

    # -- reading -----------------------------------------------------------
    @property
    def current(self) -> HistoryEntry | None:
        return self._current

    @property
    def url(self) -> str:
        return self._current.url if self._current else "about:blank"

    @property
    def can_go_back(self) -> bool:
        return bool(self._back)

    @property
    def can_go_forward(self) -> bool:
        return bool(self._forward)

    @property
    def back_depth(self) -> int:
        return len(self._back)

    @property
    def forward_depth(self) -> int:
        return len(self._forward)

    def trail(self) -> list[str]:
        """Oldest to newest, with the current position marked. What the long-press menu shows."""
        return ([e.url for e in self._back]
                + ([f"[{self._current.url}]"] if self._current else [])
                + [e.url for e in reversed(self._forward)])

    def dropped(self) -> list[HistoryEntry]:
        return list(self._dropped)

    # -- navigating --------------------------------------------------------
    def navigate(self, url: str, *, title: str = "",
                 navigation: NavigationType = NavigationType.LINK) -> Disposition:
        if not url or "://" not in url and not url.startswith("about:"):
            raise InvalidUrlError(f"not a navigable URL: {url!r}")
        disposition = self.policy.disposition(self._current, url, navigation)
        if disposition is Disposition.IGNORE:
            return disposition
        entry = HistoryEntry(url, title or url, self._clock(), navigation=navigation)
        if disposition is Disposition.REPLACE and self._current is not None:
            self._current = entry
            return disposition
        if self._current is not None:
            self._back.append(self._current)
        self._current = entry
        # Rule that separates this from undo/redo: a new navigation makes the forward branch
        # unreachable. There is no "redo" of a page you navigated away from.
        self._forward.clear()
        self._enforce_cap()
        return Disposition.PUSH

    def back(self, steps: int = 1) -> HistoryEntry:
        return self.go(-abs(steps))

    def forward(self, steps: int = 1) -> HistoryEntry:
        return self.go(abs(steps))

    def go(self, delta: int) -> HistoryEntry:
        """Multi-step traversal, as `history.go(n)` and the long-press back menu do.

        Deliberately atomic: it validates the whole distance before moving, so `go(-5)` with three
        entries behind raises rather than silently landing on the oldest. Silent clamping is what
        real browsers do and it is worse — the caller cannot tell where it ended up.
        """
        if self._current is None:
            raise NoHistoryError("tab has no current entry")
        if delta == 0:
            return self._current
        if delta < 0 and len(self._back) < -delta:
            raise NoHistoryError(f"cannot go back {-delta}; only {len(self._back)} entries behind")
        if delta > 0 and len(self._forward) < delta:
            raise NoHistoryError(f"cannot go forward {delta}; only {len(self._forward)} ahead")
        for _ in range(abs(delta)):
            if delta < 0:
                self._forward.append(self._current)
                self._current = self._back.pop()
            else:
                self._back.append(self._current)
                self._current = self._forward.pop()
        self._current.navigation = NavigationType.TRAVERSE
        return self._current

    def reload(self) -> HistoryEntry:
        if self._current is None:
            raise NoHistoryError("nothing to reload")
        self.navigate(self._current.url, title=self._current.title,
                      navigation=NavigationType.RELOAD)
        assert self._current is not None
        return self._current

    # -- page state --------------------------------------------------------
    def record_scroll(self, offset: int) -> None:
        """Called as the user scrolls. This is why Back is not the same as re-navigating: the
        offset is attached to the entry and restored when you come back to it."""
        if self._current is not None:
            self._current.scroll = offset

    def record_form(self, field_name: str, value: str) -> None:
        if self._current is not None:
            self._current.form_state[field_name] = value

    # -- capacity ----------------------------------------------------------
    def _enforce_cap(self) -> None:
        """Bound the tab's history. Drop from the *back* end: the pages you are least likely to
        return to are the oldest, and dropping anything else would break the forward branch."""
        while len(self._back) + 1 + len(self._forward) > self.max_entries and self._back:
            self._dropped.append(self._back.popleft())

    # -- serialisation (Memento) -------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "max_entries": self.max_entries,
            "back": [e.to_dict() for e in self._back],
            "current": self._current.to_dict() if self._current else None,
            "forward": [e.to_dict() for e in self._forward],
        }

    @staticmethod
    def from_dict(raw: dict[str, Any], *, policy: NavigationPolicy | None = None,
                  clock: Callable[[], float] = lambda: 0.0) -> "Tab":
        tab = Tab(raw["id"], max_entries=raw.get("max_entries", 50), policy=policy, clock=clock)
        tab._back = deque(HistoryEntry.from_dict(e) for e in raw.get("back", ()))
        tab._current = HistoryEntry.from_dict(raw["current"]) if raw.get("current") else None
        tab._forward = [HistoryEntry.from_dict(e) for e in raw.get("forward", ())]
        return tab

    def __repr__(self) -> str:
        return f"Tab({self.id!r}, {self.url!r}, back={self.back_depth}, fwd={self.forward_depth})"


# ---------------------------------------------------------------------------
# The browser
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class ClosedTab:
    """A closed tab kept whole, so Ctrl+Shift+T restores the history and not just the URL."""

    snapshot: dict[str, Any]
    closed_at: float

    @property
    def url(self) -> str:
        current = self.snapshot.get("current")
        return current["url"] if current else "about:blank"


class Browser:
    """Facade over a set of tabs plus the cross-tab concerns: the visit log, the closed-tab stack,
    session save/restore and the focused tab.

    The lock guards the tab registry and the closed stack. Per-tab histories are not shared between
    threads in a real browser — one renderer owns a tab — so the tabs themselves are left unlocked
    and that choice is deliberate rather than an omission.
    """

    def __init__(
        self,
        *,
        recorder: VisitRecorder | None = None,
        policy: NavigationPolicy | None = None,
        max_entries_per_tab: int = 50,
        max_closed_tabs: int = 5,
        clock: Callable[[], float] = lambda: 0.0,
        listeners: Iterable[HistoryListener] = (),
    ) -> None:
        # `is not None`, not `or`: IncognitoVisitLog defines __len__ and is therefore falsy when
        # empty, so `recorder or PersistentVisitLog()` would silently start recording. This is the
        # exact bug that makes "private browsing" a headline.
        self._recorder = recorder if recorder is not None else PersistentVisitLog()
        self._policy = policy or StandardNavigationPolicy()
        self._max_entries = max_entries_per_tab
        self._clock = clock
        self._listeners = list(listeners)
        self._tabs: dict[str, Tab] = {}
        self._order: list[str] = []
        self._closed: deque[ClosedTab] = deque(maxlen=max_closed_tabs)
        self._focus: str | None = None
        self._next_id = 1
        self._lock = threading.RLock()

    # -- tab lifecycle -----------------------------------------------------
    def open_tab(self, url: str | None = None, *, title: str = "",
                 tab_id: str | None = None) -> Tab:
        with self._lock:
            tid = tab_id or f"tab-{self._next_id}"
            self._next_id += 1
            tab = Tab(tid, max_entries=self._max_entries, policy=self._policy, clock=self._clock)
            self._tabs[tid] = tab
            self._order.append(tid)
            self._focus = tid
            if url:
                self.navigate(url, title=title, tab_id=tid,
                              navigation=NavigationType.TYPED)
            return tab

    def tab(self, tab_id: str) -> Tab:
        try:
            return self._tabs[tab_id]
        except KeyError:
            raise UnknownTabError(f"no tab {tab_id!r}") from None

    @property
    def focused(self) -> Tab:
        if self._focus is None:
            raise UnknownTabError("no tab is focused")
        return self.tab(self._focus)

    def focus(self, tab_id: str) -> Tab:
        with self._lock:
            tab = self.tab(tab_id)
            self._focus = tab_id
            return tab

    @property
    def tab_ids(self) -> list[str]:
        return list(self._order)

    def close_tab(self, tab_id: str) -> ClosedTab:
        """Closing preserves the whole tab, not just its address. That is the difference between
        'reopen closed tab' being useful and being a bookmark."""
        with self._lock:
            tab = self.tab(tab_id)
            closed = ClosedTab(tab.to_dict(), self._clock())
            self._closed.append(closed)
            del self._tabs[tab_id]
            self._order.remove(tab_id)
            if self._focus == tab_id:
                self._focus = self._order[-1] if self._order else None
            return closed

    def reopen_closed_tab(self) -> Tab:
        with self._lock:
            if not self._closed:
                raise NothingToReopenError("no recently closed tabs")
            closed = self._closed.pop()
            tab = Tab.from_dict(closed.snapshot, policy=self._policy, clock=self._clock)
            if tab.id in self._tabs:                      # reopening over a reused id
                tab.id = f"{tab.id}-restored"
            self._tabs[tab.id] = tab
            self._order.append(tab.id)
            self._focus = tab.id
            return tab

    def duplicate_tab(self, tab_id: str) -> Tab:
        """Duplicating copies the history too, which is why `to_dict`/`from_dict` earn their keep
        three separate times: closing, duplicating and session restore all use the same memento."""
        with self._lock:
            source = self.tab(tab_id)
            snapshot = source.to_dict()
            snapshot["id"] = f"tab-{self._next_id}"
            self._next_id += 1
            clone = Tab.from_dict(snapshot, policy=self._policy, clock=self._clock)
            self._tabs[clone.id] = clone
            self._order.append(clone.id)
            return clone

    # -- navigation --------------------------------------------------------
    def navigate(self, url: str, *, title: str = "", tab_id: str | None = None,
                 navigation: NavigationType = NavigationType.LINK) -> Disposition:
        with self._lock:
            tab = self.tab(tab_id) if tab_id else self.focused
            disposition = tab.navigate(url, title=title, navigation=navigation)
            if disposition is Disposition.IGNORE:
                return disposition
            entry = tab.current
            assert entry is not None
            if navigation is not NavigationType.RELOAD:
                self._recorder.record(tab.id, entry)
            for listener in self._listeners:
                listener.on_navigated(tab.id, entry, disposition)
            self._drain_drops(tab)
            return disposition

    def follow_redirect(self, chain: Iterable[str], *, tab_id: str | None = None) -> Disposition:
        """A 3xx chain: the first hop is a real navigation, the rest replace it in place."""
        last = Disposition.IGNORE
        for index, url in enumerate(chain):
            last = self.navigate(
                url, tab_id=tab_id,
                navigation=NavigationType.LINK if index == 0 else NavigationType.REDIRECT,
            )
        return last

    def go(self, delta: int, *, tab_id: str | None = None) -> HistoryEntry:
        with self._lock:
            tab = self.tab(tab_id) if tab_id else self.focused
            entry = tab.go(delta)
            for listener in self._listeners:
                listener.on_traversed(tab.id, entry, delta)
            return entry

    def back(self, steps: int = 1, *, tab_id: str | None = None) -> HistoryEntry:
        return self.go(-abs(steps), tab_id=tab_id)

    def forward(self, steps: int = 1, *, tab_id: str | None = None) -> HistoryEntry:
        return self.go(abs(steps), tab_id=tab_id)

    def _drain_drops(self, tab: Tab) -> None:
        for entry in tab.dropped():
            for listener in self._listeners:
                listener.on_dropped(tab.id, entry)
        tab._dropped.clear()  # noqa: SLF001 - same module, drained once per navigation

    # -- history page ------------------------------------------------------
    @property
    def visit_log(self) -> VisitRecorder:
        return self._recorder

    def search_history(self, needle: str) -> list[HistoryEntry]:
        return self._recorder.search(needle)

    # -- session (Memento) -------------------------------------------------
    def save_session(self) -> str:
        with self._lock:
            return json.dumps(
                {
                    "tabs": [self._tabs[t].to_dict() for t in self._order],
                    "focus": self._focus,
                    "closed": [{"snapshot": c.snapshot, "closed_at": c.closed_at}
                               for c in self._closed],
                },
                sort_keys=True,
            )

    def restore_session(self, blob: str) -> int:
        """Replaces the whole window. Entries come back with their scroll offsets and form state,
        which is the difference between restoring a session and opening a list of bookmarks."""
        raw = json.loads(blob)
        with self._lock:
            self._tabs.clear()
            self._order.clear()
            self._closed.clear()
            for snapshot in raw.get("tabs", ()):
                tab = Tab.from_dict(snapshot, policy=self._policy, clock=self._clock)
                self._tabs[tab.id] = tab
                self._order.append(tab.id)
            for item in raw.get("closed", ()):
                self._closed.append(ClosedTab(item["snapshot"], item["closed_at"]))
            self._focus = raw.get("focus") if raw.get("focus") in self._tabs else (
                self._order[-1] if self._order else None
            )
            return len(self._order)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        self.now += 1.0
        return self.now


def demo() -> None:
    clock, toolbar, audit = FakeClock(), Toolbar(), DropAudit()
    browser = Browser(clock=clock, listeners=[toolbar, audit], max_entries_per_tab=5)

    # --- 1. linear browsing --------------------------------------------------
    tab = browser.open_tab("https://news.example/", title="News")
    for url, title in [("https://news.example/tech", "Tech"),
                       ("https://news.example/tech/chips", "Chips"),
                       ("https://blog.example/post/1", "A post")]:
        browser.navigate(url, title=title)
    toolbar.refresh(tab)
    assert tab.url == "https://blog.example/post/1"
    assert tab.back_depth == 3 and not tab.can_go_forward
    print(f"{tab.id}: {tab.back_depth} pages behind, address bar {toolbar.address!r}, "
          f"forward_enabled={toolbar.forward_enabled}")
    print(f"  trail: {tab.trail()}")

    # --- 2. back and forward -------------------------------------------------
    tab.record_scroll(1200)
    tab.record_form("comment", "half-written reply")
    browser.back()
    browser.back()
    assert tab.url == "https://news.example/tech", tab.url
    assert tab.forward_depth == 2
    toolbar.refresh(tab)
    print(f"two backs -> {toolbar.address!r}, forward_enabled={toolbar.forward_enabled} "
          f"(depth {tab.forward_depth})")
    browser.forward(2)
    assert tab.url == "https://blog.example/post/1"
    assert tab.current is not None and tab.current.scroll == 1200
    assert tab.current.form_state == {"comment": "half-written reply"}
    print(f"forward(2) came back to {tab.url!r} with scroll={tab.current.scroll} and the "
          f"half-typed form intact — that is why Back is not a re-navigation")

    # --- 3. a new navigation destroys the forward branch --------------------
    browser.back(2)
    assert tab.forward_depth == 2
    browser.navigate("https://docs.example/guide", title="Guide")
    assert tab.forward_depth == 0, "navigating from a back position must clear forward"
    assert tab.url == "https://docs.example/guide"
    print(f"navigated from a back position -> forward branch discarded "
          f"(depth {tab.forward_depth}); trail is now {tab.trail()}")
    try:
        browser.forward()
        raise AssertionError("forward should be impossible here")
    except NoHistoryError as exc:
        print(f"  {exc}")

    # --- 4. go(n) is atomic, not clamped ------------------------------------
    try:
        browser.back(99)
        raise AssertionError("an over-long go must raise rather than clamp")
    except NoHistoryError as exc:
        print(f"go(-99): {exc}")
    assert tab.url == "https://docs.example/guide", "a rejected traversal must not move the tab"

    # --- 5. redirects collapse ----------------------------------------------
    depth_before = tab.back_depth
    browser.follow_redirect([
        "https://short.example/x7",
        "https://tracker.example/?to=final",
        "https://final.example/landing",
    ])
    assert tab.url == "https://final.example/landing"
    assert tab.back_depth == depth_before + 1, tab.back_depth
    print(f"3-hop redirect chain added exactly 1 back entry ({depth_before} -> "
          f"{tab.back_depth}); one Back returns to {tab.trail()[-2]!r}")
    browser.back()
    assert tab.url == "https://docs.example/guide", tab.url
    browser.forward()

    # --- 6. reload replaces rather than pushes ------------------------------
    depth_before = tab.back_depth
    tab.reload()
    assert tab.back_depth == depth_before, "reload must not grow history"
    print(f"reload kept the back depth at {tab.back_depth}")

    # --- 7. tabs are independent --------------------------------------------
    second = browser.open_tab("https://mail.example/inbox", title="Inbox")
    browser.navigate("https://mail.example/inbox/42", title="Message")
    assert second.back_depth == 1
    assert tab.url == "https://final.example/landing", "the first tab did not move"
    print(f"opened {second.id}: its own stack (back={second.back_depth}), "
          f"{tab.id} still on {tab.url!r}")
    browser.back(tab_id=second.id)
    assert second.url == "https://mail.example/inbox"
    assert tab.url == "https://final.example/landing"
    print(f"back in {second.id} left {tab.id} untouched — histories are per tab, not global")

    # --- 8. closing and reopening restores the whole history ----------------
    trail_before = second.trail()
    browser.close_tab(second.id)
    assert second.id not in browser.tab_ids
    reopened = browser.reopen_closed_tab()
    assert reopened.trail() == trail_before, (reopened.trail(), trail_before)
    assert reopened.can_go_forward, "the forward branch survived the close"
    print(f"closed and reopened {reopened.id}: trail restored exactly {reopened.trail()}")
    try:
        browser.reopen_closed_tab()
        raise AssertionError("the closed stack is empty")
    except NothingToReopenError as exc:
        print(f"  {exc}")

    # --- 9. duplicating copies the history -----------------------------------
    clone = browser.duplicate_tab(reopened.id)
    assert clone.trail() == reopened.trail() and clone.id != reopened.id
    clone.navigate("https://mail.example/settings")
    assert reopened.trail() != clone.trail(), "the copy is independent after duplication"
    print(f"duplicated {reopened.id} -> {clone.id}; the clone diverged on its next navigation")

    # --- 10. bounded history: the oldest pages become unreachable -----------
    small = browser.open_tab("https://a.example/0")
    for index in range(1, 9):
        browser.navigate(f"https://a.example/{index}")
    assert small.back_depth + 1 == 5, small.back_depth
    assert len(audit.dropped) == 4, audit.dropped
    print(f"per-tab cap of 5: 9 navigations -> {small.back_depth + 1} entries, "
          f"{len(audit.dropped)} evicted ({audit.dropped[0]} ... {audit.dropped[-1]})")
    browser.back(4)
    assert small.url == "https://a.example/4", small.url
    try:
        browser.back()
        raise AssertionError("the evicted prefix is unreachable")
    except NoHistoryError:
        print(f"  Back stops at {small.url!r}; the evicted prefix is gone for good")

    # --- 11. session save and restore ---------------------------------------
    blob = browser.save_session()
    tabs_before = {t: browser.tab(t).trail() for t in browser.tab_ids}
    restored_count = browser.restore_session(blob)
    assert restored_count == len(tabs_before)
    assert {t: browser.tab(t).trail() for t in browser.tab_ids} == tabs_before
    revived = browser.tab(reopened.id)
    assert revived.can_go_forward, "forward branches survive a session restore"
    print(f"session round trip: {len(blob)} bytes, {restored_count} tabs restored with their "
          f"back AND forward stacks intact")

    # --- 12. the history page vs the back stack -----------------------------
    log = browser.visit_log
    assert isinstance(log, PersistentVisitLog)
    hits = browser.search_history("mail.example")
    print(f"history page: {len(log)} visits recorded, {len(hits)} match 'mail.example'; "
          f"most visited {log.most_visited(2)}")

    # --- 13. incognito: back works, nothing is recorded ---------------------
    private = Browser(recorder=IncognitoVisitLog(), clock=clock)
    ghost = private.open_tab("https://secret.example/")
    private.navigate("https://secret.example/page2")
    private.back()
    assert ghost.url == "https://secret.example/", ghost.url
    assert len(private.visit_log) == 0 and private.search_history("secret") == []
    print(f"incognito: back still works ({ghost.url!r}) but the visit log holds "
          f"{len(private.visit_log)} entries")

    # --- 14. a different navigation policy, same tab code -------------------
    kiosk = Browser(policy=KioskPolicy("kiosk.example"), clock=clock)
    screen = kiosk.open_tab("https://kiosk.example/home")
    kiosk.navigate("https://kiosk.example/menu")
    kiosk.navigate("https://kiosk.example/pay")
    assert screen.back_depth == 0 and screen.url == "https://kiosk.example/pay"
    assert kiosk.navigate("https://evil.example/") is Disposition.IGNORE
    assert screen.url == "https://kiosk.example/pay", "off-host navigation refused"
    print(f"KioskPolicy: 3 navigations -> back_depth {screen.back_depth}, and an off-host "
          f"URL was {Disposition.IGNORE.name}d")

    # --- 15. AlwaysPushPolicy shows the redirect chain ----------------------
    debug = Browser(policy=AlwaysPushPolicy(), clock=clock)
    debug.open_tab("https://start.example/")
    debug.follow_redirect(["https://short.example/x7", "https://tracker.example/?to=final",
                           "https://final.example/landing"])
    assert debug.focused.back_depth == 3, debug.focused.back_depth
    print(f"AlwaysPushPolicy on the same chain -> back_depth {debug.focused.back_depth} "
          f"(every hop visible), vs 1 under StandardNavigationPolicy")

    print("all browser history invariants hold")


if __name__ == "__main__":
    demo()
