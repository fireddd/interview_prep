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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Tab` | One tab's back stack, current entry and forward stack, plus traversal and the cap. |
| `HistoryEntry` | A position: URL, title, timestamp, scroll offset, form state, navigation type. |
| `NavigationType` | Why the navigation happened; the input the disposition policy keys off. |
| `Disposition` | Push, replace, or ignore — the three things a navigation can do to the stacks. |
| `NavigationPolicy` | Strategy deciding the disposition for a navigation. |
| `StandardNavigationPolicy` | Browser behaviour: redirects, reloads and same-URL links replace. |
| `AlwaysPushPolicy` | Every hop is an entry; makes the redirect chain visible. |
| `KioskPolicy` | Never accumulates history and refuses to leave one host. |
| `VisitRecorder` | Strategy for the history page, separate from any tab's back stack. |
| `PersistentVisitLog` | Append-only log with per-URL visit counts and substring search. |
| `IncognitoVisitLog` | Records nothing; back still works inside the window. |
| `Browser` | Facade over tabs: lifecycle, focus, closed-tab stack, session save and restore. |
| `ClosedTab` | A closed tab's full snapshot plus when it was closed. |
| `HistoryListener` | Observer for navigations, traversals and evictions. |
| `Toolbar` | Address bar text and back/forward button enablement. |
| `DropAudit` | Records entries evicted by the per-tab cap. |
| `FakeClock` | Deterministic timestamps for the demo. |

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

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — a list of URLs and a cursor index

One list, one index. `navigate` appends and advances, `back` decrements. It is the answer everyone
writes first and it passes every test you think to write.

**What breaks.** Push has to truncate everything ahead of the cursor, and forgetting is the classic
bug: go back three pages, click a link, and Forward walks into pages unreachable from where you
are. A four-hop 301 chain then costs four Back presses, each bouncing the user forward again.

### V2 — two stacks and a disposition policy

`Tab` keeps `_back`, `_current` and `_forward`. Pushing appends the old current and *clears*
forward, so truncation cannot be forgotten. `NavigationPolicy` returns PUSH, REPLACE or IGNORE from
the `NavigationType`, so a redirect chain replaces in place and costs one Back.

**What breaks.** The stacks hold URLs. Going back to a search page re-lands at the top with the
filter fields empty, which makes Back indistinguishable from re-navigating — and that difference is
the whole point of Back.

### V3 — per-tab histories over positions, not addresses

`HistoryEntry` becomes a position: URL, title, timestamp, scroll offset, form state, navigation
type. `Browser` owns the tab registry and focus, and the history page moves behind a
`VisitRecorder`, so private browsing is a constructor argument.

**What breaks.** Close a tab and reopen it. Storing the address gives back a bookmark, and the
visit log cannot fill the gap: it is a flat, time-ordered stream across every tab that never saw
the replaced redirect hops. The forward branch is a fact about a cursor, not about what was
visited.

### V4 — whole-tab snapshots that round-trip

Shipped: `close_tab` snapshots back, current *and* forward into a `ClosedTab`; `to_dict`/`from_dict`
serialise all three arrays so restore-then-resave is the identity; `go(delta)` validates the whole
distance before moving anything, raising rather than clamping.

**What it costs.** Eviction drops the oldest end of the back stack and that prefix is permanently
unreachable — Back just stops early, with no error. `restore_session` replaces the entire window,
so a concurrently opened tab is lost. A single tab's stacks are deliberately unlocked, because one
renderer owns one tab; name the per-tab lock, do not add it unprompted.

## Design patterns

**Strategy** appears twice and both instances are load-bearing. `NavigationPolicy` answers "does
this navigation push, replace, or get ignored," which is where every subtle browser behaviour
lives; the demo runs the identical three-hop redirect chain through `StandardNavigationPolicy` and
`AlwaysPushPolicy` and gets one back entry versus three, which is the whole point made in two lines.
`VisitRecorder` separates the searchable visit log from the tab's back stack, and that separation is
what makes private browsing a constructor argument instead of an `if incognito` threaded through
every navigation path — the highest-value refactor in the file.

**Memento** is `Tab.to_dict`/`from_dict`, and it earns its place three separate times: closing a tab
snapshots it onto the reopen stack, duplicating a tab clones the snapshot with a new id, and session
save serialises every tab's snapshot to JSON. Having written it once for one of those, the other two
are free — which is the tell that it was the right abstraction rather than an extra layer.

**Observer** is `HistoryListener`. `Toolbar` reflects the button state a UI needs, and `DropAudit`
records evictions, which matter because an evicted entry is a page Back can never reach again and a
browser that loses it silently is confusing.

**Facade** is `Browser`. Tabs know about their own stacks and nothing else; the browser adds the
cross-tab concerns — focus, the closed stack, the visit log, session serialisation. Keeping `Tab`
ignorant of the visit log is what lets an incognito window reuse the same `Tab` class unchanged.

## Key decisions and trade-offs

I chose three fields — back deque, current entry, forward list — over the more compact list-plus-
index representation. They carry identical information, but the split makes the two defining rules
structurally obvious: push appends the old current to `back` and calls `forward.clear()`, and
traversal only moves entries between stacks. With a list and an index you have to remember to
truncate the tail on every push, and forgetting that truncation is the single most common bug on
this problem. The cost is that "show me the whole trail" needs a concatenation, which `trail()`
does; if a history panel were a core feature I would flip to the list form.

I chose to make `go(delta)` atomic rather than clamping. Real browsers clamp — `history.go(-99)`
with three entries behind quietly does nothing or lands on the oldest — and that is worse for a
library, because the caller cannot distinguish "moved five" from "moved as far as it could." Raising
means a rejected traversal leaves the tab exactly where it was, which the demo asserts. A UI layer
that wants clamping can catch the error and clamp; a library that clamps cannot un-clamp.

I chose to key the push-versus-replace decision off a `NavigationType` supplied by the caller rather
than inferring it. Inferring "this was a redirect" from timing or from the URL shape is guesswork,
and the network layer genuinely knows the answer. The price is that the caller has to be honest, and
a caller that reports everything as `LINK` gets the redirect trap back — which is exactly the bug
this models, so the type being explicit is also documentation.

I chose to evict from the *oldest* end of the back stack when a tab exceeds its cap, and to announce
each eviction. Dropping the newest would be absurd, and dropping from the forward stack would break
a branch the user is actively holding. The honest consequence, which the demo asserts rather than
hides, is that the evicted prefix becomes permanently unreachable — Back stops early and there is no
error that explains why unless somebody surfaces `on_dropped`.

I chose not to lock individual tabs. A browser's concurrency model is one renderer per tab, and the
mutations to a tab's stacks all originate from that tab's own thread; the shared structures are the
registry, the focus and the closed stack, and those are locked. Putting a lock on `Tab` would look
more thorough and would be pure ceremony — which is a decision worth being able to defend rather
than defaulting to "lock everything."

I chose `recorder if recorder is not None else PersistentVisitLog()` over the shorter `or` form, and
the comment in the code says why: `IncognitoVisitLog` defines `__len__`, so an empty one is falsy,
and `or` would silently install a recording log in a private window. That is a one-character bug
with a headline attached, and it is the kind of thing worth pointing at.

## Concurrency and failure modes

The shared mutable state at the window level is the tab dictionary, the tab order, the focused id
and the closed-tab deque, all guarded by one `RLock` (re-entrant because `open_tab` calls
`navigate`, which takes the same lock). The genuinely racy operation is close-then-reopen: without
the lock, two threads closing tabs can interleave the snapshot and the deletion, and the reopen
stack ends up with a tab that is also still open.

Per-tab state is single-writer by design. If that assumption were violated — say an extension API
let another thread navigate a background tab — the visible failure would be a torn traversal, where
`go` has moved some entries between stacks and the reader sees a current entry that appears in
neither trail. The fix would be a per-tab lock, and the reason it is not there is stated above
rather than left implicit.

What still breaks. Session restore replaces the entire window, so a restore racing an open tab loses
the new tab; a real implementation restores into a fresh window. `_drain_drops` clears the tab's
drop list after notifying, so a listener that raises loses the remaining notifications. The visit
log grows without bound and has no retention policy, which is a genuine privacy problem as well as a
memory one. Search is a linear scan over every visit, which is fine for a demo and is why real
browsers keep an inverted index and a frecency score. And `HistoryEntry.host` does naive string
splitting rather than real URL parsing, so `KioskPolicy` would be trivially defeated by a
`user@evil.example` style URL — a parser is the right answer and the shortcut is called out here
rather than pretended away.

## Expectations by level

Target level: **SDE-1 / Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A link points at a 301, which points at a tracker, which 302s to the real
> page. Push an entry per hop and Back lands on the tracker, which immediately bounces the user
> forward again — they cannot leave the page at all. The redirect hops have to *replace* the
> current entry rather than push, and the decision has to come from the navigation type the network
> layer reports, because inferring "that was a redirect" from timing or URL shape is guesswork.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Back and forward move along a trail and refuse to move past either end.
- A new navigation clears the forward branch — the defining rule, and the one most often missed.

### Senior — expected
- Push, replace and ignore are three distinct outcomes of a navigation, chosen by a policy, so a
  redirect chain costs one Back press and a reload costs none.
- Each tab owns an independent history, and closing a tab preserves the whole stack rather than the
  address — otherwise "reopen closed tab" is a bookmark.
- Traversal restores per-entry page state, which is exactly what makes Back different from
  re-navigating to the same URL.
- `go(n)` validates the whole distance before moving anything, so a rejected traversal leaves the
  tab untouched instead of silently clamping to the end.

### Staff — differentiators
- States that back/forward is **not** undo/redo — a traversal moves a cursor and reverses no side
  effect — and refuses to reuse an undo design here.
- Defends *not* locking a tab: one renderer owns one tab, the shared structures are the registry
  and the closed stack, and a per-tab lock would be ceremony rather than safety.
- Names the eviction consequence out loud — the dropped prefix is unreachable and Back stops early
  with no explanation — and the fact that the visit log has no retention policy, which is a privacy
  problem before it is a memory one.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×3 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Forgetting to clear the forward stack on a new navigation. This is the defining rule and it is the
one most often missed, because the code path that pushes and the code path that traverses look
independent. The symptom is a forward button that replays a branch of history the user abandoned.

Treating this as undo/redo. They have the same two-stack shape and different semantics: Back does
not undo the navigation, it moves along a trail; there is no coalescing; there is no rollback of
what the page did. A candidate who says "this is just undo/redo" is about to build the wrong
guarantees.

Pushing an entry per redirect hop. It produces the redirect trap, where Back is unusable because
the intermediate URL immediately redirects forward again. Ask about redirects if the interviewer
does not mention them; it is the detail that shows you have thought about real browsers.

Sharing one history across tabs. It is the easiest thing to build and it is immediately, obviously
wrong to anyone who has used a browser — back in one tab moving another is a bug report.

Storing only URLs. Scroll position and form state are what make Back feel instant and lossless.
Without them the design cannot explain why going back differs from navigating to the same address.

Restoring a closed tab as a fresh navigation to its last URL. It loses the back stack, which is the
entire reason the feature exists.

Letting the history page and the tab's back stack be the same structure. They answer different
questions — "where have I ever been" versus "what is behind this tab" — have different lifetimes,
and only one of them is suppressed in private browsing.

## Follow-up questions

1. **How do you support `pushState` — same-document navigation?** Add a `Disposition` for entries
   that share a document: the entry is pushed, but traversing between two entries of the same
   document fires a `popstate` event instead of a load. The stacks are unchanged; what changes is
   what traversal *does*, which is why keeping traversal separate from navigation matters.

2. **How would you implement the back-forward cache?** Keep the page's live state (DOM, JS heap)
   attached to the `HistoryEntry` rather than just the scroll offset, with an eviction policy over
   total memory. `HistoryEntry` is already the right home; the hard parts are deciding which pages
   are cacheable and severing network connections on suspend.

3. **What happens with frames, where each frame has its own history?** An entry becomes a tree of
   per-frame positions rather than a single URL, and Back moves the whole tree to the previous
   joint state. This is why real history entries are far heavier than they look.

4. **How do you rank the history page?** Frecency: a score combining visit count, recency and
   navigation type — typed visits weigh more than link visits, which is why `NavigationType` is
   stored per entry. `PersistentVisitLog` already collects the inputs.

5. **How would you sync history across devices?** Each visit becomes a record with a device id and
   a timestamp, merged as a CRDT-style set union — visits are append-only and commutative, so this
   is one of the rare cases where sync is genuinely easy. Deletions are the hard part, because they
   must be tombstones or a deleted page reappears from another device.

6. **Should Back re-run the network request?** No — that is the difference between Back and a
   re-navigation, and it is why entries carry page state. Where it gets subtle is POST results: real
   browsers show a confirmation prompt rather than silently re-submitting, which is a per-entry flag
   this model would need.

7. **How would you cap total history across all tabs rather than per tab?** Move the cap to the
   `Browser` and evict globally by oldest `visited_at`, which requires the browser to be able to
   reach into a tab's stacks. The per-tab cap is simpler and gives every tab a guaranteed minimum,
   which is usually what users want.

8. **How do you test that a session round trip is lossless?** Serialise, restore, re-serialise, and
   compare the blobs — plus compare the trails per tab, which the demo does. Comparing blobs alone
   is not enough if the serialiser drops a field on both passes.

## Complexity

`navigate` is `O(1)` amortised: one policy call, one append, one `clear` of the forward list (which
is `O(f)` in the discarded branch, unavoidable since those entries are being freed). `go(delta)` is
`O(|delta|)` — genuinely proportional to the distance, since each step moves one entry between
stacks; the validity check up front is `O(1)`. The cap check is `O(1)` per navigation with the back
stack as a `deque`, since eviction is a `popleft`. `to_dict`/`from_dict` and therefore closing,
duplicating and session save are `O(n)` in a tab's entries. `PersistentVisitLog.search` is `O(V)`
over every visit ever recorded, which is the one operation here that would need an index in reality.
Space is `O(tabs × max_entries)` for the stacks plus `O(V)` for the unbounded visit log — the log,
not the stacks, is what actually grows.

## Run it

```bash
python3 problems/browser-history/solution.py
```

The demo browses four pages, goes back and comes forward to find the scroll offset and a half-typed
form still there, then navigates from a back position and watches the forward branch vanish. It
sends a three-hop redirect chain through and shows it collapse to one back entry, proves a reload
adds nothing, opens a second tab and confirms the two histories are independent, closes and reopens
it with both stacks intact, round-trips the whole window through JSON, and finishes by running the
same navigations under a kiosk policy and an always-push policy to show how much of the behaviour
lives in that one strategy.
