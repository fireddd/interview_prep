# Browser History

> Back, forward, and the four rules that make them behave: forward dies on new navigation,
> redirects collapse, every tab has its own stack, and closing a tab keeps the whole stack.

**Archetype:** Workflow / State Machine · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/browser-history)

## Problem


Model the navigation history of a browser. The obvious core is a back stack and a forward stack,
and if that were all of it this would be a fifteen-minute problem. The reason it is not is that
almost every interesting behaviour is a rule about when an entry is *not* created, or about which
stack a thing belongs to, and each of those rules exists because the naive version produces a
browser people hate.

Three examples. A server sends a 301 to a tracker which sends a 302 to the real page. If every hop
becomes a history entry, pressing Back lands on the tracker, which immediately redirects forward
again, and the user is trapped — they cannot go back at all. So a redirect must *replace* the
current entry rather than push a new one. Pressing F5 must not add an entry either, or the back
button turns into a reload counter. And when a user goes back three pages and then clicks a link,
the three pages they had gone back past become unreachable, because history is a line and it just
branched; the forward stack is discarded, permanently.

The other half of the problem is that a browser is not one history, it is many. Each tab has an
independent stack, so going back in one tab must not move another. Closing a tab has to preserve
its whole history rather than its address, because "reopen closed tab" that gives you back a URL
without its back stack is a bookmark. And the window as a whole has to be serialisable, because
session restore after a crash is expected to bring back not just the tabs but where you were
scrolled to and what you had half-typed into a form.

It is worth being explicit about what this is *not*. Back/forward looks like undo/redo and is
governed by different rules. Undo reverses an edit; Back does not reverse a navigation, it moves a
cursor along a trail while the pages themselves are unchanged. There is no "redo a page you
navigated away from," there is no coalescing of rapid navigations, and there is no rollback of side
effects. Conflating the two produces a design that is wrong in both directions.

## Requirements


### Functional

1. Navigate to a URL, pushing a new entry and discarding the forward branch.
2. Go back and forward one step, and `go(n)` for an arbitrary number of steps.
3. Replace rather than push for redirects, reloads and same-URL link clicks, under a pluggable
   policy.
4. Keep per-entry page state — scroll offset and form contents — and restore it on traversal.
5. Maintain fully independent history per tab; open, focus, duplicate and close tabs.
6. Reopen the most recently closed tab with its back *and* forward stacks intact.
7. Serialise the whole window to JSON and restore it, including per-entry page state.
8. Maintain a separate searchable visit log (the history page) with a recorder that can be swapped
   for a no-op to implement private browsing.
9. Bound each tab's history and report entries evicted by the cap.

### Non-functional

The window-level lock guards the tab registry, the focus pointer and the closed-tab stack. Per-tab
histories are deliberately *not* locked: in a real browser one renderer process owns a tab, so
there is no cross-thread mutation of a single tab's stacks, and adding a lock there would be
decoration. Timestamps come from an injected clock. The session blob must round-trip exactly —
restoring it and re-serialising must produce the same trails — since a session that loses the
forward stack is a session restore that half worked.

### Out of scope

Actually fetching pages, caching and the bfcache (which is what makes a real Back instant). Cookies,
storage partitioning and anything security-related. Frames and same-document `pushState`
navigation, which subdivide entries further. Synchronisation of history across devices. Ranking the
history page by frecency — the visit counts are collected, the ranking function is not built.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

`Browser` is the window; `Tab` is what it hands back. `HistoryEntry`, `Disposition` and
`NavigationType` cross the boundary as values. Whether a tab keeps two stacks or a list and an
index is behind the line.

### `navigate(url, *, title='', tab_id=None, navigation=LINK) -> Disposition`
The only way a new position enters a tab.

- **Caller must** supply an honest `NavigationType`. The push-versus-replace decision keys off it
  rather than inferring intent from timing or URL shape, because the network layer genuinely knows
  whether that was a 301. A caller that reports every hop as `LINK` gets the redirect trap back —
  and that is the bug this models, so the parameter is documentation as much as input.
- **Guarantees** the return value tells you what actually happened: `PUSH`, `REPLACE` or `IGNORE`.
  Do not assume a navigation created an entry.
- **Guarantees** that on a `PUSH`, **the forward branch is discarded permanently**. Go back three
  pages, click a link, and those three are unreachable. This is the rule that separates back/forward
  from undo/redo: there is no redoing a page you navigated away from.
- **Guarantees** a `REPLACE` leaves the back stack untouched — the current entry is overwritten in
  place. That is what stops a redirect chain from trapping the user on a tracker that immediately
  bounces them forward again.
- **Guarantees** a reload does not reach the visit log, so the history page is not a reload counter.
- **Raises** `InvalidUrlError` for something unnavigable. Nothing is pushed.

### `follow_redirect(chain, *, tab_id=None) -> Disposition`
A 3xx chain. **Guarantees** the first hop is a real navigation and every subsequent hop replaces
it in place, so the whole chain costs exactly one Back press regardless of length.

### `go(delta, *, tab_id=None)` / `back(steps=1)` / `forward(steps=1)`
Traversal, and it is **atomic, not clamping**.

- **Guarantees** the whole distance is validated before anything moves. `go(-5)` with three entries
  behind **raises and leaves the tab exactly where it was** rather than quietly landing on the
  oldest. Real browsers clamp; a library that clamps cannot un-clamp, whereas a UI layer that wants
  clamping can catch the error.
- **Guarantees** traversal moves a cursor and never destroys a branch. Going back keeps the forward
  stack intact; only a new navigation discards it.
- **Guarantees** per-entry page state — scroll offset and form contents — is restored on arrival.
  That is what makes Back different from re-navigating to the same URL.
- **Raises** `NoHistoryError` naming how far it *could* have gone.

### `open_tab(url=None, *, title='', tab_id=None) -> Tab` / `focus(tab_id)` / `tab(tab_id)`
- **Guarantees** each tab's history is **fully independent**. Going back in one tab never moves
  another, and there is no window-level cursor.
- **Raises** `UnknownTabError` for an id that is closed or never existed.

### `close_tab(tab_id) -> ClosedTab`
- **Guarantees** the **entire** tab is preserved — back stack, current entry and forward stack —
  not just its address. A reopen that returns a URL without its back stack is a bookmark.
- **Guarantees** the close-then-reopen sequence is atomic at the window level: a tab can never be
  simultaneously on the closed stack and still open.

### `reopen_closed_tab() -> Tab`
Most-recently-closed first. **Guarantees** both stacks come back intact and the tab gets a fresh
id. **Raises** `NothingToReopenError` when the stack is empty.

### `duplicate_tab(tab_id) -> Tab`
**Guarantees** the copy has the full history, not just the current page, and that the two tabs are
independent from that moment on.

### `save_session() -> str` / `restore_session(blob) -> int`
- **Guarantees** an exact round trip: restoring and re-serialising produces the same trails,
  including forward stacks and per-entry scroll and form state. A session restore that loses the
  forward stack is a restore that half worked.
- **`restore_session` replaces the entire window.** Every currently open tab is discarded. A
  restore racing a newly opened tab loses that tab — a real implementation restores into a fresh
  window, and this one does not.

### Visit log
`visit_log` / `search_history(needle)` are the **history page**, deliberately separate from any
tab's back stack.

- **Guarantees** private browsing is a constructor argument, not a flag threaded through every
  navigation path: with a non-recording log, Back still works inside the window and nothing is
  written down.
- **Guarantees nothing about retention.** The log grows without bound and has no expiry, which is a
  privacy problem as much as a memory one. Search is a linear scan.

### Eviction
- **Guarantees** a tab over its cap drops from the **oldest** end of the back stack and announces
  each drop to listeners. Never from the forward stack, which is a branch the user is actively
  holding.
- **Honest consequence:** the evicted prefix is permanently unreachable. Back simply stops early
  and there is no error explaining why unless somebody surfaces the drop notification.

### Threading
The window-level registry, focus pointer and closed-tab stack are guarded. **A single tab's stacks
are not, deliberately** — one renderer owns one tab, so a per-tab lock would be ceremony. Navigate a
given tab from one thread only; concurrent traversal of the same tab tears.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
