# LinkedIn

> Model a professional network as an undirected graph, and make "how far away is this person from
> me" the cheap query that everything else is built on.

**Archetype:** Matching / Feed · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/linkedin)

## Problem

Design the core of a professional network. Members have profiles with a headline, a location, a
list of past and current positions, and a set of skills. They connect to each other by sending an
invitation that the recipient accepts, ignores, or lets sit. Everything else the product does —
search, recommendations, message permissions, feed visibility — is a function of the resulting
graph.

The distinguishing query is degree of separation. Unlike a follow graph, connections here are
symmetric and the product surfaces the distance everywhere: this person is a 2nd-degree
connection, you have four mutual connections, you are out of network. Computing that naively means
a breadth-first search from the viewer, and on a network where the average member has hundreds of
connections, a third-degree BFS touches hundreds of millions of nodes. The fix is bidirectional
BFS — search from both endpoints and stop when the frontiers meet, which reduces the work from
b^d to roughly b^(d/2). That is the algorithmic content of this problem, and it is worth
implementing properly rather than gesturing at.

The other half is people-you-may-know. Candidate generation is almost always friends-of-friends,
because that is where both the signal and the tractable candidate set live. Scoring is where the
product differentiates: mutual connections is the honest baseline, but shared employers, shared
skills and co-location all carry weight, and the weights change constantly. Keep candidate
generation fixed and shared, make scoring pluggable, and the follow-up "now also weight people who
viewed your profile" is a new class rather than a rewrite.

## Requirements

### Functional

1. Members join with a profile carrying a headline, location, skills, and a position history.
2. A member invites another with an optional note; self-invitations, duplicates, and invitations
   to existing connections are rejected with distinct errors.
3. An invitation is PENDING and moves to exactly one of ACCEPTED, IGNORED or WITHDRAWN; any later
   transition is rejected.
4. Accepting an invitation creates a symmetric connection edge.
5. A member has a cap on outstanding invitations, enforced at send time.
6. Degree of separation between any two members is computed up to a bound, returning a sentinel
   for out-of-network.
7. The path explaining a connection ("you know X, who knows Y") is retrievable.
8. People-you-may-know generates second-degree candidates and ranks them with a pluggable scorer;
   people with a pending invitation are excluded.
9. Search by skill or company returns matches ordered by network proximity.

### Non-functional

Degree of separation is the hot query and must not scale with the size of the network — only with
the local branching factor, which is what bidirectional search delivers. The graph is shared
mutable state read far more often than written, so writes are serialised and reads take
consistent snapshots. Invitation checks and creation must be atomic against each other, or two
simultaneous invites between the same pair both pass the duplicate check. Everything is in-memory
and single-process; the clock is injected.

### Out of scope

The feed and posts — that is the social-media-feed problem in this archetype. Messaging. Jobs,
applications, and the recruiter product. Endorsements and recommendations-as-testimonials.
Privacy settings and blocking, which would filter every query in this file. Persistence, sharding
of the graph, and any notion of a graph database. Authentication.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Position` | Immutable employment record; knows whether it is current. |
| `Profile` | Member surface: headline, location, skills, positions. |
| `Invitation` | Connection request with its own state machine. |
| `InvitationState` | Closed set of invitation states. |
| `ConnectionGraph` | Undirected adjacency sets, degree of separation, paths, mutuals. |
| `Suggestion` | Immutable scored recommendation carrying a human-readable reason. |
| `RecommendationScorer` | Interface: score one candidate for one viewer. |
| `MutualConnectionScorer` | Baseline scorer: count of shared connections. |
| `ProfileAffinityScorer` | Weighted scorer over mutuals, employers, skills and location. |
| `NetworkObserver` | Protocol for network-event subscribers. |
| `ActivityLog` | Observer recording every invitation event. |
| `InvitationInbox` | Observer maintaining per-member pending badge counts. |
| `LinkedInService` | Facade over profiles, graph, invitations, recommendations, search. |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

Every id lookup raises a `NetworkError` on a miss — `UnknownMemberError` for a member, `UnknownInvitationError` for an invitation. A caller never sees a bare `KeyError`.

### `invite(sender_id, recipient_id, note='') -> Invitation`
The only genuinely contended write, and the one with four distinct rejections.
- **Guarantees** at most one PENDING invitation exists **per unordered pair** at any moment. Two
  members inviting each other simultaneously produce one invitation, not two — the second caller
  is rejected rather than creating a relationship request that can never be resolved.
- **Guarantees** the outstanding-invitation cap is enforced at send time, atomically with the
  creation, so a sender cannot slip past it by firing several invites at once.
- **Raises** four errors that are deliberately *not* collapsed, because the product shows a
  different message for each: `SelfConnectionError`, `AlreadyConnectedError`,
  `DuplicateInvitationError`, `InvitationLimitError`. In every case nothing is created.

### `accept(invitation_id)` / `ignore(invitation_id)` / `withdraw(invitation_id)`
- **Caller must** target a PENDING invitation. All three states are terminal; there is no path
  back to PENDING and no "unignore".
- `accept` **guarantees** the symmetric connection edge and the ACCEPTED invitation become visible
  together. There is no window in which one member is connected and the other is not, and no
  window in which the invitation is accepted but the graph disagrees.
- **Guarantees** the invitation record survives acceptance. It is not deleted, because the edge
  set is re-derivable from accepted invitations and that is the reconciliation path.
- **Raises** `IllegalInvitationTransitionError` on a second call — accept-after-ignore is a real
  bug this API refuses rather than tolerates.

### `degree(viewer_id, other_id) -> int`
- **Guarantees** the answer is bounded work: the search is capped at third degree and returns a
  sentinel for anything further, so a query against a disconnected component cannot walk the
  graph. Cost scales with the local branching factor, **not** with network size.
- **Guarantees** the relation is symmetric — `degree(a, b) == degree(b, a)` — and that self is 0.
- **Explicitly does not** tell you *which* path; ask `how_you_are_connected` for that, which is a
  deliberately rarer and more expensive call.

### `how_you_are_connected(viewer_id, other_id) -> list[str]`
Returns one shortest path as member ids, viewer first, or empty if out of network.
- **Guarantees** *a* shortest path, not *the* shortest path. Ties are broken arbitrarily and the
  choice may differ between calls as the graph changes. Do not build a UI that assumes stability.

### `people_you_may_know(viewer_id, limit=5) -> list[Suggestion]`
- **Guarantees** candidates are **second degree only** — never existing connections, never anyone
  with a pending invitation in either direction, never the viewer. That exclusion is the API's
  job, not the scorer's, so a caller supplying a new scorer cannot accidentally recommend somebody
  they already invited.
- **Guarantees** each suggestion carries a human-readable reason alongside its score, because the
  product must be able to explain a recommendation.
- Ordering depends entirely on the configured scorer; it is a **snapshot** and will change as the
  graph does.

### `search(viewer_id, *, skill=None, company=None) -> list[tuple[str, int]]`
Matches paired with the viewer's degree of separation, **ordered by proximity**. Out-of-network
matches still appear — proximity is a ranking signal here, not a visibility filter.

### `join(...)` / `profile(member_id) -> Profile`
`profile` **raises** `UnknownMemberError` rather than returning `None`. The returned profile is a
live object, not a copy.

### `subscribe(observer)` / `set_scorer(scorer)`
Network events are delivered **synchronously, in order, on the calling thread**; a slow subscriber
stalls the accept path. Pending-invitation badge counts are maintained from this event stream, so
a subscriber that throws leaves a badge that never clears.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — a set of friends, plain BFS

Each member holds a set of connection ids. An invitation is a `pending` boolean on the pair.
Degree of separation is a breadth-first search from the viewer until the target turns up.

**What breaks.** At an average degree of 500, third-degree BFS expands about 125 million nodes for
a badge that says "2nd". And with no bound the query on a disconnected member walks the whole
graph before answering "not found". Separately, a boolean cannot say whether an invitation was
ignored or withdrawn, so "accept after ignore" quietly recreates a request the recipient declined.

### V2 — meet in the middle, bounded at three

`ConnectionGraph.degree_of_separation` expands from both endpoints, always growing the smaller
frontier, and stops at `max_degree=3` because the product says "out of network" past that. Roughly
250 thousand nodes instead of 125 million. `Invitation.transition_to` checks a `_LEGAL` table, so
PENDING moves to exactly one terminal state.

**What breaks.** The frontiers meet but neither remembers how it got there, so "how you are
connected" has no path to show. And `people_you_may_know` now hard-codes mutual-connection count,
while the product wants shared employer, shared skills and co-location — weights that change every
sprint, inside the method that also does candidate generation.

### V3 — two algorithms, pluggable scoring

`shortest_path` deliberately uses plain BFS with parent pointers: it runs only when someone clicks
the explanation, and simpler code beats a constant factor there. `RecommendationScorer` takes
`(viewer, candidate, mutuals)`; the service keeps candidate generation and the
exclude-pending-invitees rule, because "is this a valid candidate" is policy, not score.

**What breaks.** Two members invite each other in the same millisecond. Both read no existing
invitation, both create one, and the pair now has two PENDING requests that can each be accepted.
The same gap lets a sender fire five invites at once and slip past the outstanding cap.

### V4 — one lock over check-and-create, observers for derived state

`LinkedInService.invite` holds the lock across the four rejection checks and the creation, so the
unordered pair has at most one PENDING invitation and the cap is enforced atomically. `ActivityLog`
and `InvitationInbox` subscribe rather than being incremented by hand in four service methods.

**What this costs.** All writes serialise on one lock, and the cap check is an O(I) scan rather
than a counter — deliberate, since a maintained counter is exactly the kind of thing that drifts
out of sync with the invitations it summarises.

## Design patterns

**Strategy** is `RecommendationScorer`. `LinkedInService.people_you_may_know` owns candidate
generation — second-degree neighbours minus existing connections minus pending invitees — and
delegates every scoring decision. That split is the design point: candidate generation is
expensive and stable, scoring is cheap and volatile, so only the volatile half is pluggable. The
demo runs both scorers over the identical candidate set and gets different orderings.

**State machine** is the `_LEGAL` table plus `Invitation.transition_to`. An invitation is the one
entity here with a lifecycle, and it is a lifecycle with three terminal states, which is exactly
the shape that produces "accept after ignore" bugs when it is modelled as booleans.

**Observer** decouples the service from the two consumers of network events. `ActivityLog` is the
audit trail; `InvitationInbox` maintains the pending-count badge, which is derived state that
would otherwise have to be incremented by hand in four different service methods.

**Facade** is `LinkedInService`. `ConnectionGraph` knows nothing about profiles or invitations —
it is a pure graph with a lock — and the scorers know nothing about the service. The facade is
what holds the invariant that an accepted invitation and a graph edge appear together.

There is deliberately no Factory and no Builder here. `Profile` has five fields and a
`@dataclass`; a builder for it would be pattern decoration, and saying so is a senior signal.

## Key decisions and trade-offs

I chose **bidirectional BFS over plain BFS** for degree of separation because the branching factor
in a professional network makes the difference between a query you can serve online and one you
cannot: at an average degree of 500, third-degree is 125 million nodes one-directionally and about
250 thousand from both ends. The cost is that path reconstruction is fiddlier, which is why
`shortest_path` deliberately uses plain BFS with parent pointers — it is a much rarer call, run
only when the user clicks "how you are connected", and the simpler code is worth more there than
the constant factor. Being willing to use two different algorithms for two different access
patterns is the point.

I chose to **bound the search at three degrees** rather than computing true distance. Beyond third
degree the product says "out of network" anyway, so computing it is pure waste, and the bound is
what makes the worst case predictable — without it, one query on a disconnected component walks
the entire graph. I would raise the bound only if a feature genuinely needed it, and then I would
precompute rather than search.

I chose **adjacency sets over an edge list or a matrix**. Membership tests (`are_connected`) and
mutual-connection computation (`neighbours(a) & neighbours(b)`) are both O(1)-ish and the natural
expression of the query; a matrix is unthinkable at this sparsity and an edge list makes every
query a scan. The cost is memory proportional to 2E, which is the right thing to spend it on.

I chose to **exclude pending invitees from recommendations inside the service** rather than in the
scorer. Whether somebody is a valid candidate is a policy about the graph and the invitation
state; how interesting they are is a scoring question. Mixing the two means every new scorer has
to remember the exclusion rule, and one of them will not.

I chose to **enforce the outstanding-invitation cap at send time with a scan** over the sender's
invitations. It is O(I) and obviously correct, and at realistic caps (a few tens) it never
matters. I would flip to a maintained counter per sender the moment invitation volume made the
scan visible — but adding the counter first, before it is needed, is the kind of premature
optimisation that produces the drift bugs it was meant to avoid.

## Concurrency and failure modes

The graph edge is the shared state that must not tear. `connect` and `disconnect` write both
directions under one `RLock` acquisition, because a half-written edge makes A a connection of B
but not the reverse, and every degree computation from then on disagrees with itself depending on
which end you start from. Reads return frozen snapshots, so a traversal cannot observe a set
mutating underneath it.

The interesting race is two simultaneous invitations between the same pair — A invites B while B
invites A. Both would pass an unsynchronised duplicate check and you would end up with two pending
invitations for one relationship, one of which can never be resolved. `invite` therefore holds the
service lock across the connected check, the duplicate check, the cap check and the registration.
That is a coarse critical section, and it is the right one: it is short, and the alternative
(optimistic insert plus reconciliation) is far more code for a path that is not hot.

Bidirectional BFS holds the graph lock for the duration of the search, which is the honest
weakness of this implementation: a long search blocks writers. In production the graph would be a
persistent snapshot or a copy-on-write structure so readers never block writers at all, and that
is the change I would make first under load.

What still breaks: accepting an invitation mutates the invitation and the graph in one lock but
not in one durable transaction, so a crash between them leaves an ACCEPTED invitation with no edge
— the reconciliation job is to re-derive edges from accepted invitations, which is why keeping the
invitation record after acceptance matters. `_emit` is synchronous, so a slow observer stalls the
accept path; and `InvitationInbox`'s counts are derived from events, so a dropped event leaves a
badge count that never clears until it is recomputed from the pending set.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A invites B at the same instant B invites A. Two pending invitations now
> describe one relationship, and accepting either leaves the other permanently unresolvable —
> a stuck badge and a request that can never be actioned.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Members, profiles and symmetric connections exist; an invitation can be sent and accepted.
- Invitation state is an enum with a transition table, not a pair of booleans.

### Senior — expected
- The connected check, duplicate check, cap check and invitation creation are one critical section — the pair is the unit of uniqueness, not the direction.
- Both sides of a connection edge are written atomically, so no two traversals of the same graph disagree.
- Degree of separation is bidirectional BFS bounded at three, so cost tracks branching factor rather than network size.
- Candidate exclusion (existing connections, pending invitees, self) lives in the service; only scoring is pluggable.

### Staff — differentiators
- Uses two different algorithms deliberately — bidirectional search for the hot degree query, plain BFS with parent pointers for the rare path explanation — and says why the simpler code wins in the rare path.
- Names the bound at three degrees as a product decision that makes worst-case cost predictable, and says what changes if a feature genuinely needs more (precompute, don't search).
- Spots that holding the graph lock for a whole traversal blocks writers, and reaches for a copy-on-write or snapshot graph rather than finer locks.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×3 | | |
| 5 | Extensibility | ×2 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Running a one-directional BFS and not noticing. It passes every test on a graph of ten nodes and
is the single thing this problem exists to test. Even if you write plain BFS for time, say the
words "bidirectional" and explain the exponent.

Modelling connections as a directed follow. It changes the meaning of mutual connections, degree
of separation, and the recommendation candidate set. If the interviewer says "connection", the
edge is symmetric and both directions must be written together.

Putting the recommendation scoring inline in the service. The interviewer's next question is
always "now weight it by X", and the answer should be a class, not a diff to an existing method.

Recomputing degree per candidate in people-you-may-know. Candidates are second degree *by
construction* — they came from friends-of-friends — so calling the BFS on each one is redundant
work that also hides the fact that you understood where they came from.

Forgetting that an ignored invitation is terminal. Candidates commonly store a boolean `accepted`
and end up allowing an accept after an ignore, or resurrecting a withdrawn invitation. Three
terminal states means an enum and a transition table.

Letting people-you-may-know suggest somebody with an invitation already pending. It is the most
visible possible bug in that feature and it is an exclusion rule, not a scoring adjustment.

## Follow-up questions

1. **How do you scale degree of separation to a billion members?** Shard the graph by member id
   and run the two halves of the bidirectional search on the shards owning each endpoint, meeting
   through a shared frontier. Cap the frontier size and degrade to "out of network" rather than
   letting a hub node blow up the query.
2. **How do you handle hub members with a hundred thousand connections?** Cap the expansion per
   node and expand the smaller frontier first — the implementation already swaps to the smaller
   side each round, which is what makes hubs survivable.
3. **How would you precompute people-you-may-know?** Batch it: for each member, materialise the
   second-degree candidate set with mutual counts nightly and score at request time. Scoring is
   cheap and volatile; candidate generation is expensive and stable, which is exactly why the code
   separates them.
4. **How do you add privacy so a blocked member is invisible?** A visibility filter applied during
   candidate generation and during path reconstruction, not as a post-filter on results — a path
   that routes through somebody who blocked you leaks the relationship even if you hide the node.
5. **How would you support "who viewed your profile" as a recommendation signal?** A new
   `RecommendationScorer` that reads a view-event store, composed with the affinity scorer. Note
   that this is the one signal with a privacy dimension, so it belongs behind a setting.
6. **What changes if connections gain a strength or a type?** The edge stops being a bare pair and
   becomes an object; `ConnectionGraph` grows an edge-attribute map, and degree of separation may
   want to ignore weak edges. The BFS is unchanged, which is a good sign about the decomposition.
7. **How do you deal with a member deleting their account?** Remove the node and all its edges,
   which is O(degree) with adjacency sets, and decide what happens to paths that ran through them
   — they simply get longer, and any cached degree values must be invalidated.
8. **How would you rank search results better than by degree alone?** Blend proximity with profile
   relevance in a scorer, and note that it is the same shape as the recommendation problem: fixed
   candidate generation, pluggable scoring.

## Complexity

Degree of separation is O(b^(d/2)) time and space with bidirectional search, versus O(b^d) plain,
bounded by `max_degree`. `shortest_path` is O(V + E) within the bound. `are_connected` and
`mutual_connections` are O(1) and O(min(deg(a), deg(b))) respectively. People-you-may-know is
O(sum of degrees over first-degree connections) to generate candidates plus O(n log n) to sort;
each `ProfileAffinityScorer` call is O(|skills| + |positions|). Search is O(M) profiles times the
cost of a degree query, which is the one operation here that would need an inverted index at
scale. Space is O(V + E) for the graph plus O(I) for invitations.

## Run it

```bash
python3 problems/linkedin/solution.py
```

The demo builds a small network by sending and accepting invitations, then reports second- and
third-degree separations, an out-of-network member, and the explaining path. It ranks
people-you-may-know first by mutual connections (a flat tie) and then by profile affinity (shared
employer and city break the tie), runs a proximity-ordered skill search, and finishes by rejecting
a duplicate invitation, an accept-after-ignore, an invitation to an existing connection, a fourth
outstanding invitation, a self-invitation, and a query against an unknown member.
