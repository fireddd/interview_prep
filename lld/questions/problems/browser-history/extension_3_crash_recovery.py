"""Extension 3 (Staff) — Crash recovery, and what Back is allowed to mean afterwards.

`save_session`/`restore_session` promise an exact round trip: "restoring and re-serialising
produces the same trails, including forward stacks and per-entry scroll and form state." That
promise is only payable on a *clean* shutdown, because it depends on somebody having called
`save_session` at the right moment. A crash does not call anything.

The realistic mechanism is a periodic full checkpoint plus an append-only journal of navigations.
And here is the thing that makes this a design problem rather than a serialisation problem:

    **traversals are not journaled.**

Journaling every Back press means an fsync per keystroke-speed event, and the whole point of Back
is that it is instant. So what survives a crash is: every navigation (one durable write per page
load — affordable), plus a *cursor hint* written lazily on idle and never fsynced. From that you
can rebuild the trail exactly. You cannot rebuild where the cursor was, and therefore you cannot
rebuild the split between the back stack and the forward stack.

## The tension

Two guarantees in the client contract collide, and after a crash you can only keep one.

  * "A session restore that loses the forward stack is a restore that half worked." — argues for
    reconstructing forward optimistically from the last cursor hint.
  * "On a PUSH the forward branch is discarded **permanently**. There is no redoing a page you
    navigated away from." — the defining rule of the whole problem. If the crash truncated a
    navigation record mid-write, that navigation may have been a push from a back position, and
    restoring the hint's forward branch resurrects pages the user deliberately abandoned.

The costs are asymmetric, and that is what decides it. A resurrected forward entry is a visible
correctness bug the user cannot undo — a Forward button that replays a branch they killed, which
this README names as the single most common bug in the problem. A missing forward entry is a lost
affordance the user repairs by navigating again. So:

## The new contract, stated rather than implied

`recover_crashed_session(journal)` is a **weaker sibling** of `restore_session`, not a drop-in:

  1. **Back is exact.** The recovered trail is a prefix-accurate replay of durable navigations.
     Every entry present really was visited, in that order; no entry discarded by a later push is
     ever resurrected; redirect chains stay collapsed, so the hard case survives the crash.
  2. **Forward is sound, not complete.** `recovered_forward` is always a subset of the true
     forward stack — never larger, sometimes empty. A torn final record drops it entirely, and
     window-wide, because the torn record cannot be reliably attributed to a tab.
  3. **Page state is only as fresh as the last checkpoint.** Scroll offsets and half-typed forms
     recovered from the journal are empty; the journal records navigations, not keystrokes.
  4. Every tab reports `forward_uncertain`, so a UI can grey the Forward button out and say why
     rather than silently presenting a shorter history as if it were whole.

Slogan for the release note: **after a crash, Back is a promise and Forward is a hint.**

Composition only — `Tab` and `Browser` are untouched. The journal is a `HistoryListener`, and
recovery ends by synthesising a session blob and handing it to the existing `restore_session`,
which is the tell that Memento was the right abstraction: crash recovery is the fourth caller.

    python3 problems/browser-history/extension_3_crash_recovery.py
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable

from solution import (
    Browser,
    Disposition,
    FakeClock,
    HistoryEntry,
    HistoryListener,
)


@dataclass(frozen=True)
class TabRecovery:
    """What the UI needs to be honest about a recovered tab."""

    tab_id: str
    entries: int
    cursor: int
    forward_kept: int
    forward_uncertain: bool


class NavigationJournal(HistoryListener):
    """Append-only log: durable navigations, lossy cursor hints, periodic full checkpoints.

    Navigations are fsynced (one write per page load). Cursor hints are buffered and may be lost,
    which is the whole source of the ambiguity above — journaling them durably would mean an
    fsync per Back press.
    """

    def __init__(self) -> None:
        self.durable: list[str] = []
        self._pending: list[str] = []
        self._browser: Browser | None = None

    def bind(self, browser: Browser) -> "NavigationJournal":
        self._browser = browser
        return self

    def _write(self, record: dict[str, Any]) -> None:
        self.durable.append(json.dumps(record, sort_keys=True))

    # -- HistoryListener ---------------------------------------------------
    def on_navigated(self, tab_id: str, entry: HistoryEntry, disposition: Disposition) -> None:
        assert self._browser is not None, "journal must be bound to its browser"
        tab = self._browser.tab(tab_id)
        # An ordering trap worth knowing about. `back_depth` is read *after* the navigation, so
        # it is the index of the new current entry — but the cap has already evicted from the
        # front by then, while `on_dropped` does not fire until after every listener has seen
        # `on_navigated`. Replaying "push at index i" onto a pre-eviction trail therefore
        # truncates one entry too few. The pending drops are readable here (`tab.dropped()` is
        # drained after the notifications), so the count rides along on the navigation record and
        # replay can undo both effects in the right order. It is also one fsync instead of two.
        self._write({
            "op": "push" if disposition is Disposition.PUSH else "replace",
            "tab": tab_id,
            "index": tab.back_depth,
            "drops": len(tab.dropped()),
            "url": entry.url,
            "title": entry.title,
            "at": entry.visited_at,
        })

    def on_traversed(self, tab_id: str, entry: HistoryEntry, delta: int) -> None:
        return None  # deliberately not journaled — see the module docstring

    def on_dropped(self, tab_id: str, entry: HistoryEntry) -> None:
        return None  # already carried by the navigation record that caused it, see above

    # -- the two writes the browser makes on its own schedule ---------------
    def checkpoint(self, browser: Browser) -> None:
        """The periodic full snapshot. Durable, and the only thing carrying page state."""
        self._write({"op": "checkpoint", "session": browser.save_session()})

    def note_cursor(self, browser: Browser) -> None:
        """The idle write. Buffered on purpose: this is the one we are willing to lose."""
        for tab_id in browser.tab_ids:
            self._pending.append(json.dumps({
                "op": "cursor", "tab": tab_id, "index": browser.tab(tab_id).back_depth,
            }, sort_keys=True))

    def flush(self) -> None:
        self.durable.extend(self._pending)
        self._pending.clear()

    def crash(self, *, tear: bool = False) -> list[str]:
        """What is on disk after the power goes. Unflushed hints are gone; `tear` models a
        navigation record that was half written when the process died."""
        lines = list(self.durable)
        if tear and lines:
            lines[-1] = lines[-1][: len(lines[-1]) // 2]
        return lines


def _entry(record: dict[str, Any]) -> dict[str, Any]:
    """A journal record as a `HistoryEntry` dict. Scroll and form state are empty by definition:
    the journal records navigations, not keystrokes."""
    return {
        "url": record["url"],
        "title": record["title"],
        "visited_at": record["at"],
        "scroll": 0,
        "form_state": {},
        "navigation": "RESTORE",
    }


def recover_crashed_session(
    lines: list[str], *, clock: Callable[[], float] = lambda: 0.0, max_entries: int = 50,
) -> tuple[Browser, dict[str, TabRecovery]]:
    """Replay checkpoint + journal into a fresh window. See the contract in the module docstring."""
    trails: dict[str, list[dict[str, Any]]] = {}
    cursors: dict[str, int] = {}
    caps: dict[str, int] = {}
    focus: str | None = None
    torn = False

    for raw in lines:
        try:
            record = json.loads(raw)
        except json.JSONDecodeError:
            # Only ever the last line. A navigation was in flight; it may have been a push from a
            # back position, which would have destroyed the forward branch of *some* tab.
            torn = True
            continue

        op = record["op"]
        if op == "checkpoint":
            session = json.loads(record["session"])
            trails.clear(), cursors.clear(), caps.clear()
            for snapshot in session.get("tabs", ()):
                entries = list(snapshot.get("back", ()))
                if snapshot.get("current"):
                    entries.append(snapshot["current"])
                cursors[snapshot["id"]] = len(entries) - 1
                entries.extend(reversed(snapshot.get("forward", ())))
                trails[snapshot["id"]] = entries
                caps[snapshot["id"]] = snapshot.get("max_entries", max_entries)
            focus = session.get("focus")
            continue

        tab_id = record["tab"]
        trail = trails.setdefault(tab_id, [])
        caps.setdefault(tab_id, max_entries)
        if op == "push":
            index, drops = record["index"], record["drops"]
            # Undo the two effects in the order they happened: the push truncated the abandoned
            # forward branch (at the pre-eviction position), then the cap evicted from the front.
            del trail[index + drops:]    # the abandoned forward branch, gone for good
            trail.append(_entry(record))
            del trail[:drops]
            cursors[tab_id] = index
        elif op == "replace":
            index = record["index"]
            if index < len(trail):
                trail[index] = _entry(record)   # a redirect hop: no entry is added
            else:
                trail.append(_entry(record))
            cursors[tab_id] = index
        elif op == "cursor":
            index = record["index"]
            if 0 <= index < len(trail):
                cursors[tab_id] = index

    tabs: list[dict[str, Any]] = []
    reports: dict[str, TabRecovery] = {}
    for tab_id, trail in trails.items():
        if not trail:
            continue
        cursor = min(cursors.get(tab_id, len(trail) - 1), len(trail) - 1)
        ahead = trail[cursor + 1:]
        # The one decision this whole extension exists to make.
        forward = [] if torn else list(reversed(ahead))
        tabs.append({
            "id": tab_id,
            "max_entries": caps.get(tab_id, max_entries),
            "back": trail[:cursor],
            "current": trail[cursor],
            "forward": forward,
        })
        reports[tab_id] = TabRecovery(tab_id, len(trail), cursor, len(forward), torn)

    blob = json.dumps({
        "tabs": tabs,
        "focus": focus if focus in reports else None,
        "closed": [],
    })
    browser = Browser(clock=clock)
    browser.restore_session(blob)
    return browser, reports


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def urls(tab: Any) -> list[str]:
    return [u.strip("[]") for u in tab.trail()]


def forward_urls(tab: Any) -> set[str]:
    trail = urls(tab)
    return set(trail[len(trail) - tab.forward_depth:]) if tab.forward_depth else set()


def main() -> None:
    clock = FakeClock()
    journal = NavigationJournal()
    browser = Browser(clock=clock, listeners=[journal])
    journal.bind(browser)

    tab = browser.open_tab("https://news.example/", title="News")
    browser.navigate("https://news.example/tech", title="Tech", tab_id=tab.id)
    browser.navigate("https://news.example/tech/chips", title="Chips", tab_id=tab.id)
    tab.record_scroll(1200)
    tab.record_form("comment", "half-written reply")
    mail = browser.open_tab("https://mail.example/inbox", title="Inbox")
    browser.navigate("https://mail.example/42", title="Message", tab_id=mail.id)

    journal.checkpoint(browser)      # the periodic full write; the only carrier of page state

    # --- everything after the checkpoint survives only as journal records ---
    browser.navigate("https://blog.example/post/1", title="A post", tab_id=tab.id)
    browser.follow_redirect([
        "https://short.example/x7",
        "https://tracker.example/?to=final",
        "https://final.example/landing",
    ], tab_id=tab.id)
    tab.record_scroll(400)           # after the checkpoint: this is going to be lost
    assert urls(tab) == ["https://news.example/", "https://news.example/tech",
                         "https://news.example/tech/chips", "https://blog.example/post/1",
                         "https://final.example/landing"], urls(tab)

    browser.back(2, tab_id=tab.id)   # traversal: not journaled
    browser.back(tab_id=mail.id)
    journal.note_cursor(browser)
    journal.flush()                  # the idle write lands: both cursors are now durable
    browser.back(tab_id=tab.id)      # one more Back, and its hint never gets flushed
    journal.note_cursor(browser)     # buffered, and about to die with the process

    live_trail, live_forward = urls(tab), forward_urls(tab)
    assert tab.url == "https://news.example/tech" and tab.forward_depth == 3

    # --- 1. clean crash: back exact, forward a strict subset ---------------
    recovered, reports = recover_crashed_session(journal.crash())
    r_tab, r_mail = recovered.tab(tab.id), recovered.tab(mail.id)
    assert urls(r_tab) == live_trail, (urls(r_tab), live_trail)
    assert len(live_trail) == 5, "the 3-hop redirect chain is still one entry after recovery"
    assert r_tab.url == "https://news.example/tech/chips", r_tab.url
    assert forward_urls(r_tab) < live_forward, (forward_urls(r_tab), live_forward)
    assert (r_tab.forward_depth, tab.forward_depth) == (2, 3)
    assert reports[tab.id] == TabRecovery(tab.id, 5, 2, 2, False), reports[tab.id]
    print(f"crash recovered {len(reports)} tabs; trail exact ({len(live_trail)} entries, redirect "
          f"chain still collapsed)")
    print(f"  back stack exact: {urls(r_tab)[:r_tab.back_depth]} -> [{r_tab.url}]")
    print(f"  forward kept {r_tab.forward_depth} of the {tab.forward_depth} the user really had "
          f"— sound, not complete")

    # --- 2. page state is only as fresh as the last checkpoint -------------
    landed = recovered.back(tab_id=tab.id)
    assert landed.url == "https://news.example/tech", landed.url
    chips = recovered.forward(tab_id=tab.id)
    assert chips.url == "https://news.example/tech/chips" and chips.scroll == 1200, chips
    assert chips.form_state == {"comment": "half-written reply"}
    ahead = recovered.forward(tab_id=tab.id)
    assert ahead.url == "https://blog.example/post/1" and ahead.scroll == 0
    print(f"  page state: the checkpointed entry kept scroll={chips.scroll} and its half-typed "
          f"form; the post-checkpoint entry came back with scroll={ahead.scroll}")

    # --- 3. the resurrection test ------------------------------------------
    browser.navigate("https://docs.example/guide", title="Guide", tab_id=tab.id)
    assert tab.forward_depth == 0, "the live push discarded three entries"
    recovered2, _ = recover_crashed_session(journal.crash())
    r2 = recovered2.tab(tab.id)
    assert urls(r2) == urls(tab) == ["https://news.example/", "https://news.example/tech",
                                     "https://docs.example/guide"], urls(r2)
    assert "https://blog.example/post/1" not in urls(r2)
    assert "https://final.example/landing" not in urls(r2)
    assert r2.forward_depth == 0
    print(f"a push from a back position: replay truncated at its index, so the 3 abandoned "
          f"entries stayed dead — {urls(r2)}")

    # --- 4. a torn tail costs the forward stack, window-wide ---------------
    browser.navigate("https://docs.example/guide#part2", title="Part 2", tab_id=tab.id)
    browser.back(tab_id=tab.id)
    journal.note_cursor(browser)
    journal.flush()
    browser.navigate("https://elsewhere.example/", title="Elsewhere", tab_id=tab.id)
    torn_recovered, torn_reports = recover_crashed_session(journal.crash(tear=True))
    t3 = torn_recovered.tab(tab.id)
    assert all(r.forward_uncertain for r in torn_reports.values()), torn_reports
    assert t3.url == "https://docs.example/guide", t3.url
    assert urls(t3) == ["https://news.example/", "https://news.example/tech",
                        "https://docs.example/guide"], urls(t3)
    assert "https://docs.example/guide#part2" not in urls(t3), "the torn push may have killed it"
    assert t3.forward_depth == 0 and torn_recovered.tab(mail.id).forward_depth == 0
    assert torn_reports[mail.id].forward_kept == 0, "the blunt rule costs the other tab too"
    print(f"torn final record: forward dropped for all {len(torn_reports)} tabs "
          f"(mail lost a real forward entry as collateral) rather than risk resurrecting "
          f"'#part2', which the in-flight push may already have destroyed")

    # --- 5. the strong guarantee still holds on a clean shutdown -----------
    blob = browser.save_session()
    browser.restore_session(blob)
    assert browser.save_session() == blob, "a clean round trip is still exact, forward included"
    print(f"clean shutdown is unchanged: save/restore/save is byte-identical ({len(blob)} bytes)")

    # --- 6. journal-only replay stays in lockstep with cap eviction --------
    audit_journal = NavigationJournal()
    capped = Browser(clock=clock, listeners=[audit_journal], max_entries_per_tab=4)
    audit_journal.bind(capped)
    small = capped.open_tab("https://cap.example/0")
    for index in range(1, 7):
        capped.navigate(f"https://cap.example/{index}", tab_id=small.id)
    capped.back(2, tab_id=small.id)
    audit_journal.note_cursor(capped)
    audit_journal.flush()
    replayed, cap_reports = recover_crashed_session(audit_journal.crash(), max_entries=4)
    r_small = replayed.tab(small.id)
    assert urls(r_small) == urls(small) == ["https://cap.example/3", "https://cap.example/4",
                                            "https://cap.example/5", "https://cap.example/6"]
    assert r_small.url == small.url == "https://cap.example/4"
    assert cap_reports[small.id] == TabRecovery(small.id, 4, 1, 2, False), cap_reports[small.id]
    print(f"with no checkpoint at all, pure journal replay reproduced the capped tab exactly: "
          f"{urls(r_small)} at [{r_small.url}] — drops replay in lockstep with pushes")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
