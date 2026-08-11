# Extensions — Browser History

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Timed meta refresh *(SDE-1)*

**Ask.** Some pages redirect you with `<meta http-equiv="refresh">` instead of a 3xx. When the
delay is zero it is indistinguishable from a server redirect and must collapse the same way. When
the delay is eight seconds, the user read that page, and Back has to bring them back *to it* —
which is exactly what real browsers do, and what stops "you are being redirected in 5 seconds"
interstitials from being unescapable. Meanwhile a dashboard that refreshes itself onto its own URL
every minute must never turn the back button into a refresh counter.

**Requirements.**
1. A client refresh arriving within a configurable quiet window behaves as today: it replaces.
2. A refresh arriving after the quiet window, to a *different* URL, pushes a real entry.
3. A refresh to the URL already displayed always replaces, however long the dwell.
4. Server redirect chains are unaffected — a three-hop 301/302 chain still costs one Back press.
5. The rule must compose with any policy, not just the standard one.

**Contract delta.** None. `navigate` still returns a `Disposition`, the caller still supplies an
honest `NavigationType`, and `follow_redirect` still guarantees one Back press per chain. The only
visible change is that a *timed* refresh now costs one Back press instead of zero.

**Why this tier.** `NavigationPolicy` is already the seam that answers "push, replace or ignore",
and `HistoryEntry.visited_at` plus the injected clock already carry everything the rule needs. If
you find yourself adding a `dwell` argument to `Tab.navigate`, the Strategy seam is not being used.

Solution: [`extension_1_meta_refresh.py`](extension_1_meta_refresh.py)

## Extension 2 — The back-forward cache *(Senior)*

**Ask.** Back is instant in a real browser because the page you left is kept alive — DOM, JS heap,
half-played video, open sockets — and re-attached on return rather than refetched. Add that cache,
under a fixed memory budget, on top of the existing history stacks.

**Requirements.**
1. Leaving a page suspends it; arriving at an entry restores its page if it is still resident.
2. `go(n)` touches only its endpoints. The entries stepped over never rendered and must not be
   restored, reloaded or otherwise disturbed.
3. A reload must not cache the page it replaces, or a later Back serves pre-reload content.
4. A page evicted by the per-tab cap takes its cached page with it — the entry is unreachable, so
   the page is a pure leak.
5. Total resident bytes never exceed the budget; eviction is LRU, and a page larger than the whole
   budget is refused rather than evicting everything and still not fitting.
6. Cache identity is per *entry*, not per URL — the same URL at three positions is three pages.

**Contract delta.** None to `Browser`. One new promise, deliberately narrow: **the bfcache is a
cache and never a source of truth.** A miss changes how a page arrives — a reload rather than a
restore — never whether the traversal works or where it lands. History stays exact; the page under
it is best-effort, and callers read `last_arrival` to find out which they got.

**Why this tier.** It adds a whole second lifecycle with its own budget and eviction, running on a
schedule unrelated to when entries are created, and it forces the ordering questions: suspend
before restore, endpoints only, and never cache across a REPLACE. It also runs out of seam, on
purpose — `HistoryListener` reports pushes, traversals and cap evictions but *not* the forward
branch being discarded or a tab being closed, so pages cached against those entries leak until LRU
reclaims them. The extension asserts the leak instead of hiding it, and names the two notifications
`Tab` would need to close it.

Solution: [`extension_2_bfcache.py`](extension_2_bfcache.py)

## Extension 3 — Crash recovery *(Staff)*

**Ask.** `save_session`/`restore_session` promise an exact round trip, but a crash never calls
`save_session`. Make the window recoverable from what is actually on disk: a periodic full
checkpoint plus an append-only journal. The catch is that traversals cannot be journaled — Back is
a keystroke-speed event and an fsync per press is absurd — so what survives is every navigation
plus a *cursor hint* written lazily on idle and never fsynced. Decide what Back is guaranteed to
mean after the machine comes back up.

**Requirements.**
1. One durable record per navigation; traversals produce none; cursor hints are buffered and lossy.
2. Replay reconstructs the trail exactly, including collapsed redirect chains and the entries a
   cap evicted.
3. A push from a back position must stay destructive across recovery: the abandoned branch is not
   resurrected, even though those pages appear as earlier records in the same journal.
4. A torn final record — a navigation half-written when the power went — must be handled explicitly.
5. Every recovered tab reports how much of its forward stack is trustworthy.
6. The clean `save_session`/`restore_session` path keeps its exact round-trip guarantee unchanged.

**Contract delta.** `recover_crashed_session` is a **weaker sibling** of `restore_session`, not a
drop-in: back exact, forward sound-but-incomplete, page state only as fresh as the last checkpoint,
and a per-tab `forward_uncertain` flag so a UI can grey the Forward button and say why.

**The tension.** Two guarantees in the client contract collide and only one survives a crash. "A
session restore that loses the forward stack is a restore that half worked" argues for rebuilding
forward optimistically from the last cursor hint. "On a PUSH the forward branch is discarded
**permanently** — there is no redoing a page you navigated away from" is the defining rule of the
problem, and a truncated navigation record may have been exactly such a push. Optimism resurrects
pages the user deliberately killed; caution loses a branch they still had.

The costs are asymmetric, and that decides it. A resurrected forward entry is a visible correctness
bug the user cannot undo — a Forward button replaying an abandoned branch, which this problem names
as its most common failure. A missing forward entry is a lost affordance repaired by navigating
again. So the resolution is an asymmetric guarantee: `recovered_forward` is always a *subset* of
the true forward stack, never a superset, and a torn tail drops it entirely and window-wide,
because the torn record cannot be reliably attributed to a tab. **After a crash, Back is a promise
and Forward is a hint** — and the recovery report says so out loud rather than presenting a
shortened history as though it were whole.

Solution: [`extension_3_crash_recovery.py`](extension_3_crash_recovery.py)
