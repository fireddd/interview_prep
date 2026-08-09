# Extensions — Social Media Feed

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Sponsored posts *(SDE-1)*

**Ask.** Sales has sold inventory in the feed. Ads have to appear inside the timeline, but an ad may
never be the first thing a reader sees, two ads may never sit next to each other, a reader must not
be shown the same campaign more times than the advertiser bought, and a campaign only runs against
the audience segments it was sold for. Nothing else about the feed changes.

**Requirements.**
1. Ads are woven into the ranked result at fixed positions — never index 0, never adjacent.
2. A frequency cap keyed on `(reader, campaign)` that survives across reads. "Cap" to an advertiser
   means lifetime, not per-request.
3. Segment targeting: an untargeted campaign runs everywhere, a targeted one only where it was
   bought.
4. Organic posts are demoted by the insertion, never dropped — the same rule
   `AuthorDiversityRanking` already follows.
5. It must stack: sponsored over diversity over engagement, with the organic subsequence identical
   to whatever the inner stack produced.

**Contract delta.** None of the stated guarantees move — still at most `limit` posts, still
de-duplicated by id, still ranked over the whole pool, still deterministic for a given reader and
clock. One unstated assumption does break: the feed may now contain posts by authors the reader
does not follow.

**Why this tier.** It drops straight into `RankingStrategy` as a decorator, so it composes with
whatever ranker is live and `FeedService` never changes. Worth noticing while you do it: the
*better* home for ad inventory is a `CandidateSource` in the composite (follow-up 5), and you
cannot use it, because `feed` builds `CompositeSource(...)` inline on every call. A seam you cannot
inject into is not a seam.

Solution: [`extension_1_sponsored_posts.py`](extension_1_sponsored_posts.py)

## Extension 2 — Asynchronous fan-out *(Senior)*

**Ask.** Publishing currently blocks the author for the entire fan-out, so posting to a large
following is slow in proportion to how popular you are. Move delivery onto a worker queue. The
publisher should return immediately and no post may ever be lost — including when the queue is
behind, when a job runs twice, and when a job fails permanently.

**Requirements.**
1. `publish` writes the post to the author timeline and enqueues a delivery job; it performs no
   inbox writes.
2. Inbox insert is idempotent keyed on post id, because at-least-once delivery means the same job
   will run twice.
3. A post whose job has not run yet is still returned by `feed`, in the right position. The pull
   leg is the recovery path — that is what it is for.
4. Delivery order is not guaranteed by a worker pool, and `push_to_inbox` is `appendleft`. Under a
   bounded inbox that is not cosmetic: deliver five posts newest-first into three slots with
   `appendleft` and the reader keeps the three *oldest*.
5. Failed jobs retry, then dead-letter. A dead letter is an operations problem, not a deletion — the
   post stays readable until an operator replays it.

**Contract delta.** `publish` no longer delivers, so the documented "delivery happens inline,
visible to the caller as wall-clock time" is now false and publish is O(1) in follower count.
`feed` is unchanged in every respect: same posts, same order, before and after the queue drains.
The observer event keeps its meaning — the queue computes the recipient list synchronously and
reports its size, so `FanoutMetrics` still measures write amplification rather than queue latency.

**Why this tier.** It adds a lifecycle (queued → retrying → delivered → dead-lettered) whose every
state has to preserve an existing invariant, and it forces the ordering question that inline
fan-out let you ignore. It also forces two honest subclasses: `TimelineStore` has no seam for an
ordered idempotent insert, and `FeedService` builds its store inline and exposes it read-only.

Solution: [`extension_2_async_fanout.py`](extension_2_async_fanout.py)

## Extension 3 — Paging a ranked feed *(Staff)*

**Ask.** Readers need to scroll past the first screen. Follow-up 2 answers this with a
`(created_at, post_id)` cursor — which is only correct because the default ranker is chronological.
Under `EngagementRanking` the sort key is mutable (likes arrive) and clock-dependent (everything
decays), so a cursor over it is not a cursor. Define what a paginated ranked feed promises, and
build it.

**Requirements.**
1. Show the failure concretely first: with a live ranker and an offset, produce a specific post
   returned twice and a specific post never returned, from one like landing between two pages.
2. A session must return each post at most once and, walked to exhaustion, return everything that
   was reachable when the session opened.
3. The cursor is a small opaque token. No server-side materialised result set, no per-session TTL,
   no seen-set that grows with the number of pages.
4. The ranking used for pages must be the *same* ranking `feed` uses, not a second implementation
   that will drift.
5. Handle the README's hard case across pages: an author who crosses the celebrity threshold
   between page 1 and page 2 moves from the push leg to the pull leg, so posts already in the
   reader's inbox start arriving through the pull leg too. `CompositeSource` de-duplicates within a
   call, which does not help here.

**The tension.** Three properties, any two: **stability** (no duplicates, no omissions across a
session), **freshness** (each page reflects the ranking as of now), **stateless cursor**. Freshness
plus a stateless cursor is what everyone writes first, and it loses stability outright. Stability
plus freshness costs the cursor — you materialise the ranked list per session and inherit a cache
with a TTL and an eviction policy, for readers who mostly never ask for page 2.

I gave up freshness *within a session*. A session pins its inputs and the cursor carries the pin:
the clock instant, the engagement-counter version, and the highest post id in existence at page 0.
Ranking is already promised to be deterministic for a given reader and clock, so a pinned session
re-derives the identical total order on every page and a keyset cursor over it is exact — three
numbers, no server state. This is why the extension needs a versioned engagement store: a counter
store you can only read at "now" cannot be pinned, and then freshness is not a choice you get to
make. The new guarantee is strictly stronger than `feed`'s, which de-duplicates only within one
call. The price is that a post published mid-session, and any reordering from likes that arrive
mid-session, wait for the next refresh — the right trade, because readers scroll for seconds and
refresh constantly, and a duplicate two screens apart is a visible bug while a slightly stale page
3 is invisible. The pin also settles the crossover case for free: a post whose frozen key is not
strictly below the cursor is behind the reader, whichever leg produced it.

**Contract delta.** `feed` is untouched. This is the second, deeper read the contract already told
callers to expect — deep pagination is a different query against author timelines, not a larger
`limit` — so the paginator builds its own `CompositeSource` rather than calling `feed`, whose
`limit * 3` candidate fetch is sized for page 0.

Solution: [`extension_3_ranked_pagination.py`](extension_3_ranked_pagination.py)
