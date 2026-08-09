# Extensions — LinkedIn

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

One fact runs underneath all three, and it is the same fact the README's hard case turns on: **a
relationship is one object with two owners.** That is why `_pending_by_pair` is keyed by a
`frozenset` — A inviting B while B invites A would otherwise leave two pending invitations for one
relationship, and accepting either would strand the other in `PENDING` forever with nobody able to
resolve it. It is why `connect` writes both halves of the edge under one lock. And it is why
extension 3 is hard: if an edge has two owners, neither of them alone can decide who gets to know
about it.

The second recurring fact is that **the graph knows nothing about who is asking.** `degree_of_separation`,
`mutual_connections` and `shortest_path` take member ids and return the truth. Extension 2 asks
*when* that truth was true; extension 3 asks *whose* truth it is.

## Extension 1 — Tenure overlap, and an invitation funnel *(SDE-1)*

**Ask.** `ProfileAffinityScorer` gives 3 points for a shared employer by intersecting
`Profile.companies` — a set of names with the years thrown away. So a colleague you sat beside for
three years and a stranger who left the same company a decade before you arrived score identically.
Fix the signal without touching the core. Then add a third observer that turns the existing event
stream into a sent / accepted / ignored funnel.

**Requirements.**
1. `TenureOverlapScorer` *wraps* another scorer rather than subclassing `ProfileAffinityScorer` —
   the bonus is orthogonal to whatever the delegate weighs, so it must compose over
   `MutualConnectionScorer` too.
2. A current role (`end_year is None`) runs to an **injected** horizon year, never to
   `datetime.now()`, or the same profile scores differently in January and December.
3. Overlap is credited once per company, not once per position pair, and is capped so one
   long-serving candidate cannot own the whole list.
4. `InvitationFunnel` reads only the four event names the service already emits, and keeps
   withdrawals out of the acceptance-rate denominator.

**Contract delta.** None. `set_scorer()` and `subscribe()` are the documented seams. No core class,
signature or exception changes, and a caller who installs neither object sees identical behaviour.

**Why this tier.** Both seams work exactly as advertised — Strategy for scoring, Observer for
events — and the interest is in what you notice while using them. The demo builds `dev` and `gus`
to be *provably* indistinguishable to the shipped scorer: same city, same skills, same employer,
one mutual each, both scoring 6.0 to the decimal. The tie is then broken only by member id, which
means the ranking today is alphabetical dressed up as relevance. The data needed to do better was
already on `Position` and simply never read. That is the SDE-1 lesson worth having: the seam being
open is not the same as the seam being used well.

Solution: [`extension_1_tenure_overlap.py`](extension_1_tenure_overlap.py)

## Extension 2 — Which graph is this answer about? *(Senior)*

**Ask.** `LinkedInService.search` calls `degree_of_separation` once per matching member, and each
call takes the graph lock on its own. Accept an invitation while that loop is running and the list
that comes back describes no graph that ever existed. Give search a consistent view, and make the
version it was computed against part of the answer.

**Requirements.**
1. `ProximityIndex` mirrors the graph copy-on-write: a writer publishes a *new* mapping in one
   rebind, so a reader holding a `Snapshot` finishes its walk on the graph as it was when the walk
   began.
2. One layered BFS from the viewer out to `max_degree`, replacing N independent bidirectional
   searches, and returning the same `(member_id, degree)` ordering as the core.
3. Only `ACCEPTED` moves the version. `INVITED`, `IGNORED` and `WITHDRAWN` move an invitation, not
   an edge, and a bumped version would invalidate every cached result for nothing.
4. Prove the tear rather than asserting it exists.

**Contract delta.** Additive. `ProximityIndex(service)` must be subscribed before the first
acceptance or seeded with `resync()` — the service publishes edge events but never member events,
which is also why membership goes in through `register()`. `search_within()` returns a
`SearchResult` (version, rows, nodes walked) instead of a bare list; `result.rows` holds the same
pairs in the same order. The index assumes edges are only ever added: `ConnectionGraph.disconnect`
exists but no service method reaches it, and `verify()` is what says so out loud if that ever
changes.

**Why this tier.** New state that has to stay honest against an invariant the core already
enforces differently. The graph writes both halves of an edge under a lock so no reader ever sees a
one-way connection; the index buys the same invariant by writing both halves into a mapping nobody
can see yet and making them visible in a single rebind. Same guarantee, different mechanism,
because the index has readers who hold their view across many operations and the core does not.

The demo's centrepiece is that the tear is *scripted*, not argued. `service.graph` is a public
attribute, so an `InterleavingGraph` wrapper delegates everything and fires a callback before the
third degree query — no threads, no sleeps, no flake. The result is
`[('bala', 1), ('chen', 2), ('eve', 2)]`, and the demo then produces the two graphs that bracket
it: as of v8 the answer is `[1, 2, 3]`, as of v9 it is `[1, 1, 2]`. The returned list is neither.
Chen and Eve tie at 2, and exactly one of those two numbers is a lie — which is the failure mode
worth fearing, because nothing raised and both rows look perfectly reasonable.

Solution: [`extension_2_proximity_index.py`](extension_2_proximity_index.py)

## Extension 3 — Who is allowed to know that A and B are connected? *(Staff)*

**Ask.** A member asks for their connections not to be shown. Honour it — across mutual counts,
degree of separation, "how you are connected", and every PYMK reason string.

**Requirements.**
1. State the rule for when an edge may be disclosed to a viewer, and derive every query from it.
2. Defeat the mitigation everyone proposes first, executably.
3. Assert the cost. If nothing got worse, the fix is not real.

**The tension.** `mutual_connections(V, C)` never names anybody. It returns a number. And it is a
direct read of C's connection list, because V already knows V's own connections — "2 mutual
connections" tells V precisely which two of V's contacts C knows. The core's own PYMK card renders
that string today. So does `how_you_are_connected`, which names the intermediary outright, and so
does `degree(V, C) == 2`, which says "you share somebody" in one integer.

The trouble is that the edge V wants to know about belongs to two people. C can ask for privacy,
but the edge C—ana is equally ana's, and ana is public. Whose setting governs? Three answers exist.

**Let the owner of the profile being viewed decide** — the intuitive one, and it does not close the
hole: reading C's list through *ana's* public page returns the same edge. **Suppress small counts**
— show the number only at 3 or more, so no single edge is exposed. This is k-anonymity applied to a
quantity the attacker controls, and the demo breaks it in nine lines: read the count (suppressed to
0), connect to Dan, read again (now 3). The only edge that changed is the attacker's own, so the
jump names C—dan exactly. The mitigation is strictly *worse* than no mitigation here — the demo
asserts the leaked delta is larger, 3 instead of 1, because crossing the floor reveals the
suppressed value too.

**Or make disclosure require both endpoints.** An edge A—B is visible to V only if A permits V
*and* B permits V. One `and`, and every query is derived from it. That is the only rule that
survives the differencing probe, and the reason is structural rather than clever: the answer is now
a function of edges V is entitled to see, so a probe V controls can only move V's own edges and
learns nothing about anyone else's. The demo runs the identical probe against all three counters —
naive `(2, 3)`, thresholded `(0, 3)`, joint-predicate `(0, 0)`.

The bill comes due immediately, and the demo asserts every line of it. Dan really is three hops
from Vik, through Cara; `visible_degree` returns `UNREACHABLE`, and the caller cannot distinguish
"too far" from "hidden" — that collapse is deliberate, since a distinguishable *hidden* answer is
the same leak with an extra step. Vik's PYMK list becomes empty: the one suggestion he had was
Cara, and it existed only because of the edges Cara hid. And ana, who set nothing and wants to be
public, cannot show Bob her connection to Cara. **A member's connection list is no longer fully
theirs to publish.** The quieter endpoint wins, always. That is not a bug in the design; it is the
design, and any rule that lets ana override Cara here is a rule that makes Cara's setting
decorative.

One structural note the ask is really testing. The fix could not live in the `RecommendationScorer`
seam, even though scoring is where the leak is *rendered*. A scorer is handed the mutual set
already computed — by the time `score()` runs, `people_you_may_know` has read the raw graph and the
disclosure decision is behind it. The seam the core offers is the wrong seam for this problem, so
`PrivateNetworkView` rebuilds the read path with the viewer as a first-class parameter and keeps
the scorer seam intact, now fed visible mutuals. The core `ConnectionGraph` is left alone on
purpose: its job is to hold the truth, and the trusted callers — the member's own view, analytics,
abuse tooling — still need it. What changes is the contract on the read path, where the viewer is
finally known.

Solution: [`extension_3_connection_privacy.py`](extension_3_connection_privacy.py)
