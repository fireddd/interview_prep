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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
