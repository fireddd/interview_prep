# Social Media Feed

> Assemble a personalised timeline for a reader, cheaply, when one author may have four followers
> and the next may have forty million.

**Archetype:** Matching / Feed · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/social-media-feed)

## Problem

Design the timeline system for a social network. Users follow each other, publish short posts, and
open the app expecting a screen of relevant content in under a hundred milliseconds. The write
volume is modest; the read volume is enormous. That asymmetry is what makes the problem
interesting, because it means you are allowed to do a lot of work on the write path to make the
read path trivial.

The classic move is fan-out on write: when someone posts, immediately copy a reference into every
follower's inbox, so a feed read is one sequential slice of a list the user already owns. It works
beautifully until you hit the follower distribution. Follower counts follow a power law across six
orders of magnitude, and one post from an account with forty million followers becomes forty
million writes — a spike that stalls the queue for everybody. The opposite approach, fan-out on
read, merges every followee's timeline at request time; writes are free and reads get slower the
more people you follow. Neither is right, and the answer every large system converges on is the
hybrid: push for ordinary authors, pull for celebrities, merge the two legs at read time. The
interviewer is looking for you to reach that conclusion by reasoning about the distribution, not
by reciting it.

The second axis is ranking. Chronological is a real product choice and the baseline every ranker
is measured against, but any engagement-driven product will want to reorder by predicted interest,
then apply business rules on top — no more than two posts from one author, no two ads in a row,
demote things you have already seen. The clean decomposition separates *candidate generation*
(which posts could appear) from *ranking* (in what order), because those two change for completely
different reasons and at completely different rates.

## Requirements

### Functional

1. Users register, follow and are followed; self-follows are rejected.
2. A user publishes a post with a body under a length limit and a kind (text, image, repost).
3. Delivery strategy is pluggable: fan-out on write, fan-out on read, and a hybrid selecting per
   author by follower count.
4. Reading a feed returns the top N posts for a reader across all delivery legs, de-duplicated.
5. Ranking is pluggable: chronological, engagement-with-time-decay, and a diversity rule that
   caps posts per author.
6. Per-user inboxes are bounded, so memory per user is capped regardless of how much the people
   they follow post.
7. Likes and reposts are recorded and feed into ranking.
8. Publishing emits an event that subscribers (fan-out metrics, mention notifications) consume
   without the service knowing about them.

### Non-functional

Feed reads must be O(limit) work in the common case, which is what fan-out on write buys.
Publishing must not have unbounded write amplification, which is what the hybrid buys. The
follower graph and both stores are shared mutable state and are guarded; posts themselves are
immutable so they can be handed to any number of readers without copying. The clock is injected
so time-decay ranking is reproducible. Feeds are allowed to be eventually consistent — a post
appearing a second late is fine, a feed that drops a post is not.

### Out of scope

Persistence, sharding and replication. Privacy, blocking and visibility rules — every post here is
public to followers. Media storage. Real ML ranking (the interface is present, the model is not).
Comment threads and nested replies. Ads and their auction. Notification delivery beyond the
in-process observer. Pagination cursors beyond a simple `since` timestamp.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Post` | Immutable content record: author, body, kind, timestamp. |
| `PostKind` | Closed set of post types. |
| `User` | Identity plus the two sides of the follow edge. |
| `EngagementStore` | Thread-safe like and repost counters, kept off the immutable `Post`. |
| `TimelineStore` | Author timelines (pull side) and bounded per-user inboxes (push side). |
| `FanoutPolicy` | Interface: decide push-versus-pull per post and per reader. |
| `FanoutOnWrite` | Push a copy into every follower inbox at publish time. |
| `FanoutOnRead` | Write nothing; merge author timelines at read time. |
| `HybridFanout` | Push for ordinary authors, pull for accounts above a follower threshold. |
| `CandidateSource` | Protocol: produce posts a reader might want to see. |
| `InboxSource` | Candidates from the reader's pushed inbox. |
| `PullSource` | Candidates merged from the authors the policy declined to push. |
| `CompositeSource` | Fans out to several sources and de-duplicates by post id. |
| `RankingStrategy` | Interface: order a candidate pool for a reader. |
| `ChronologicalRanking` | Newest first. |
| `EngagementRanking` | Engagement with exponential time decay plus author affinity. |
| `AuthorDiversityRanking` | Decorates a ranker, demoting posts beyond a per-author cap. |
| `FeedObserver` | Protocol for publish-time subscribers. |
| `FanoutMetrics` | Observer recording write amplification per post. |
| `MentionNotifier` | Observer extracting @mentions from the body. |
| `FeedService` | Facade over graph, stores, fan-out policy and ranker. |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `publish(author_id, body, kind=PostKind.TEXT) -> Post`
- **Guarantees** the returned `Post` is **immutable** and is stamped with a service-side
  timestamp, never a client-supplied one — feed order is the service's to own.
- **Guarantees** the post is durably in the author's own timeline before the call returns.
  Delivery to followers is a separate promise, below.
- **Guarantees nothing about latency.** Delivery happens inline, so publishing to a large
  following blocks the publisher for the duration of the fan-out. That is the write amplification
  the fan-out policy exists to bound, and it is visible to the caller as wall-clock time.
- **Raises** `PostTooLongError`; nothing is written and nothing is delivered.

### `feed(reader_id, limit=10, since=-1.0) -> list[Post]`
The read path, and the method the whole design is arranged around.
- **Guarantees** at most `limit` posts, **de-duplicated by post id**. A post reachable through
  both the pushed inbox and the pulled author timelines appears exactly once — the caller must
  never have to de-duplicate, because the two legs are not disjoint by construction.
- **Guarantees** the ordering is whatever ranking is configured, applied to the whole candidate
  pool, not to each leg separately. A pull-leg post can outrank an inbox post.
- **Guarantees** the result is a **snapshot** and stable: the same reader with an unchanged graph
  and an unchanged clock gets the same list in the same order. Ranking is deterministic, not
  randomised — reproducibility is part of the contract, not an accident of implementation.
- **Explicitly does not guarantee** that a post published a moment ago is present. Feeds are
  eventually consistent by design. What *is* guaranteed is the other direction: a post that has
  been delivered is never silently dropped by the read path, because the pull leg can always
  recover it from the author timeline.
- **Weak guarantee worth naming:** inboxes are bounded, so a reader who follows very prolific
  accounts will not find old posts through the inbox. Deep pagination is a different query
  against author timelines, not a larger `limit` here.

### `follow(follower_id, followee_id) -> None`
- **Guarantees** the edge is written on both sides or neither — a reader never exists who receives
  posts but is not counted in the author's follower total, since that count is what decides push
  versus pull.
- **Guarantees nothing** about posts published concurrently with the follow. Whether they land is
  an interleaving, and both outcomes are correct; the contract only promises nothing is corrupted.
- **Raises** `SelfFollowError`, `UnknownUserError`. Following someone you already follow is
  **idempotent** and not an error.

### `register(user_id, handle) -> User`
Creates or returns the member record. Handles are display data, not identity — `user_id` is the
key everywhere in this contract.

### `subscribe(observer)` / `set_fanout(policy)` / `set_ranking(ranking)`
Publish-time events are delivered **synchronously, in order, on the publishing thread**; a slow
subscriber slows publishing. Swapping the fan-out policy affects **future posts only** — posts
already pushed into inboxes stay there and are not retracted, which is exactly why the read path
de-duplicates rather than trusting the legs to partition cleanly.

### Read-only views
`users` and `store` are **snapshots** for inspection and metrics. Do not check a follower count
here and infer which delivery leg a post will take; that decision is made inside `publish` at
publish time and the answer can change between your read and the next post.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — push a copy to every follower

`publish` walks the author's followers and appends the post to each one's list. `feed` is a slice
of a list the reader already owns — the fastest read there is, and reads outnumber writes.

**What breaks.** One account with forty million followers turns one `publish` into forty million
list appends, and because delivery is inline the publisher blocks for the whole thing. The lists
also grow without bound: follow twenty prolific accounts and your inbox holds every post they ever
wrote, forever.

### V2 — merge author timelines at read time

Write nothing on publish; keep one timeline per author and merge the followees' timelines when the
reader opens the app. Writes are now O(1) and memory is one copy per post.

**What breaks.** A reader following five hundred authors does five hundred timeline slices and a
merge per screen refresh, on the path with the hundred-millisecond budget. You moved the cost from
the rare event to the constant one.

### V3 — hybrid by follower count, bounded inboxes

`HybridFanout.is_celebrity` splits authors at `celebrity_threshold`: push for ordinary accounts,
pull for the few large ones, and `TimelineStore` caps each inbox with a `deque(maxlen=...)`.

**What breaks.** The two legs are not disjoint. An account that crosses the threshold has old posts
sitting in inboxes *and* is now pulled, so the same post arrives twice — and `feed` returns nine
distinct posts when the caller asked for ten. Ranking is also still hard-coded newest-first, so
"cap two posts per author" means editing the read path.

### V4 — sources compose, ranking is a strategy

`InboxSource` and `PullSource` sit behind one `CandidateSource` protocol; `CompositeSource`
de-duplicates by post id, so overlap is a property of the merge rather than a bug. Ranking is a
separate `RankingStrategy` over the whole pool, and `AuthorDiversityRanking` decorates any ranker
rather than replacing it — it demotes rather than drops, so the feed stays `limit` long.

**What this costs.** Two extra passes and a dictionary per read, plus the discipline that
`on_publish` and `pull_authors` must agree on `is_celebrity` or posts go missing entirely. Worth it
because both axes — where content comes from, and in what order — are known to move independently.

## Design patterns

**Strategy** carries the two decisions that matter. `FanoutPolicy` abstracts delivery: `publish`
calls `on_publish` and `feed` calls `pull_authors`, and neither knows whether the system is push,
pull or hybrid — which is what makes "we are switching the celebrity threshold from 10k to 50k" a
configuration change. `RankingStrategy` abstracts ordering, so a new model is a new class rather
than an edit to the read path.

**Composite** is `CompositeSource`. It implements the same `CandidateSource` protocol as its
children and merges their output with de-duplication, so the hybrid read — inbox plus pull — is
just two elements in a list. Adding "posts your friends liked" or an ads source is one more
element and no change to `FeedService`.

**Decorator** is `AuthorDiversityRanking`, which wraps any `RankingStrategy` and reorders its
output. Business rules stack this way — a "no two ads in a row" decorator composes with a "cap per
author" decorator over an engagement model — without any of them knowing about the others. Note
that it demotes rather than drops: a decorator that silently deletes candidates makes the feed
shorter than the caller asked for.

**Observer** hangs off publish. `FanoutMetrics` records write amplification, which is the exact
number you watch to know when to raise the celebrity threshold, and `MentionNotifier` extracts
@mentions. Both are additive and neither is known to `FeedService`.

**Facade** is `FeedService`, which sequences graph mutation, storage, fan-out and ranking, and
holds nothing else. The read path is deliberately four lines: build the composite source, get
candidates, rank, slice.

## Key decisions and trade-offs

I chose **hybrid fan-out with a follower-count threshold** over pure push, because pure push has
unbounded write amplification and a single celebrity post can saturate the fan-out queue for
minutes. The cost is that reads are now two code paths that have to be merged and de-duplicated,
and the merge is only correct if `pull_authors` and `on_publish` agree about who is a celebrity —
they share `is_celebrity`, which is deliberate. I would flip to pure push if the product were
follower-capped (a work chat, a family app) because then the hybrid's complexity buys nothing.

I chose to **make the threshold a property of the author, evaluated at publish time**, rather than
a per-post flag. That means an account crossing the threshold changes behaviour for future posts
only, and posts published while it was a normal account stay in the inboxes they were pushed to.
That is the right semantics — it avoids a mass delete — but it means the same post can be reached
through both legs, which is precisely why `CompositeSource` de-duplicates by id rather than
trusting the legs to be disjoint.

I chose to **separate candidate generation from ranking** rather than having one method that
"gets the feed". They change for different reasons: candidate sources change when you add a new
content type, rankers change when the model ships. Keeping them apart also lets sources
over-produce — recall is cheap, and precision is the ranker's job. The cost is one extra pass over
the pool and a de-duplication dictionary per read, which is trivially worth it.

I chose to **bound inboxes with a fixed-size deque** rather than letting them grow. Memory per
user becomes constant, and the eviction is free. The trade-off is that a user who has not opened
the app in a month cannot page backwards through their inbox — but they can, through the author
timelines, which is exactly what the pull leg does. Deep pagination and recent feed are different
queries and it is correct that they hit different structures.

I chose to **keep `Post` immutable and put counters in `EngagementStore`**. Feeds hand the same
post object to thousands of readers; a mutable like-count on the post would make every read a
potential data race and every cache entry stale. The separation also matches production reality,
where counters are a different service with different consistency guarantees.

## Concurrency and failure modes

The genuinely hot shared write is the engagement counter, and it takes its own lock — a viral post
gets thousands of concurrent likes and `+= 1` is not atomic. `TimelineStore` uses one `RLock`
across both structures because a publish touches the author timeline and N inboxes, and a reader
must not observe a fan-out that is half applied: seeing a post in one follower's inbox and not
another's is fine (they are independent), but seeing it in the author timeline while the pull leg
believes it was pushed is not. The follow graph is mutated under the service lock because a follow
writes both sides of the edge and a half-written edge produces a user who receives posts but is
not counted as a follower.

Fan-out on write and following race in an interesting way: if A follows B at the same moment B
publishes, the post may or may not land in A's inbox depending on interleaving. Neither outcome is
wrong — "did I follow before or after the post" has no true answer at that granularity — but it
must not corrupt anything, and it does not, because the worst case is one missing post that the
next pull or backfill recovers.

What still breaks: fan-out here is synchronous, so a publish to a hundred thousand followers
blocks the publisher. In production the fan-out is a queue job, which introduces the real failure
mode — a post that is durably written but never fanned out, invisible to everyone. The mitigation
is that the read path can always fall back to pulling, which is another argument for keeping
`PullSource` in the composite even when the policy is pure push. A slow observer stalls publish,
because `_emit` is synchronous. And a clock that moves backwards produces posts that sort ahead of
newer ones, which is why the service stamps posts from its own injected monotonic clock rather
than from a client timestamp.

## Expectations by level

Target level: **Senior / Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** An author who crosses the celebrity threshold between two posts. Their older
> post is already sitting in follower inboxes while the newer one is only reachable by pull, so a
> single feed read touches both legs and the same post can arrive twice — and if you fix that by
> making the legs disjoint instead of de-duplicating by id, the crossover post vanishes entirely.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Users follow each other, posts are stored, and a feed comes back newest-first.
- Posts and users are objects with a post-kind enum, not dicts with string type fields.

### Senior — expected
- Reaches hybrid fan-out by reasoning about the follower distribution, and can say what write amplification a pure-push design costs on a single celebrity post.
- Candidate generation and ranking are separate stages; sources may over-produce because precision is the ranker's job.
- The two delivery legs are merged and de-duplicated by post id rather than assumed disjoint.
- Inboxes are bounded so per-user memory is constant, and deep pagination is knowingly routed to author timelines instead.

### Staff — differentiators
- Says ranking must be deterministic for a given reader and clock, and why a non-reproducible feed is untestable and un-debuggable in production.
- Names the asymmetry that matters: a late post is acceptable, a dropped post is not — and keeps the pull leg in the composite precisely as the recovery path when async fan-out fails.
- Points out that a ranking decorator must demote rather than drop, or the feed silently comes back shorter than the caller asked for.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×3 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×1 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Picking one of push or pull and defending it. The interviewer is not testing which one you know;
they are testing whether you notice that the follower distribution makes a single answer wrong.
Say the word "power law" and describe the hybrid.

Fanning out the post object into every inbox as a copy. Store references (or ids) — a post with a
2KB body copied into a million inboxes is two gigabytes for one tweet.

Ranking inside the storage layer. Once `get_inbox` sorts by score, you cannot change the ranker
without touching storage, and you certainly cannot A/B test two rankers over the same candidate
pool.

Unbounded inboxes. It looks harmless in a demo and is the reason feed services run out of memory.
Cap it, and let deep pagination fall through to author timelines.

Forgetting de-duplication in the hybrid. The two legs are not disjoint in general — an author who
crossed the celebrity threshold mid-stream appears in both — and duplicate posts in a feed are the
most visible possible bug.

Treating "unfollow" as only removing an edge. The unfollowed author's posts are still sitting in
the inbox; either filter at read time against the current following set or accept the staleness
explicitly. Silently showing posts from someone you just unfollowed is a trust bug.

## Follow-up questions

1. **Where do you set the celebrity threshold?** Where the marginal cost of pushing exceeds the
   marginal cost of pulling, which is a function of the author's post rate and their followers'
   read rate — not a round number. `FanoutMetrics` is the instrumentation that tells you.
2. **How do you page backwards through a feed?** Not through the inbox, which is bounded. Use a
   cursor of `(created_at, post_id)` and serve deep pages from the author timelines, accepting the
   higher latency for a rarer query.
3. **How would you deduplicate posts the user has already seen?** A per-user seen-set (a Bloom
   filter in practice) consulted during candidate generation, not during ranking — it is a recall
   filter, not a scoring signal.
4. **How do you make fan-out asynchronous without losing posts?** Write the post durably first,
   then enqueue the fan-out job with at-least-once delivery and an idempotent inbox insert keyed
   on post id. The pull leg is the backstop when the queue is behind.
5. **How would you add ads or recommended posts?** A new `CandidateSource` in the composite plus a
   ranking decorator enforcing placement rules. That the answer is "two additive classes" is the
   test of whether the decomposition is real.
6. **What changes when a user follows fifty thousand accounts?** The pull leg becomes the
   bottleneck. Cap the merge to the top-K most-interacted-with followees and accept lossy recall,
   or precompute a per-reader materialised view.
7. **How do you handle deleted posts already fanned out?** Filter at read time against a tombstone
   set rather than chasing a million inboxes; the read path already de-duplicates, so a filter step
   is cheap and correct immediately.
8. **How would you A/B test a new ranker?** Because ranking is a strategy over a shared candidate
   pool, assign readers to a ranker by hash of user id and record engagement per bucket. No change
   to delivery, which is the point of separating the two phases.

## Complexity

Publish under fan-out on write is O(F) in the author's follower count; under the hybrid it is O(F)
for ordinary authors and O(1) for celebrities. Feed read is O(L) to slice the inbox plus
O(C * (log P + K)) for the pull leg, where C is the number of celebrity followees, P the posts in
each author timeline (binary search) and K the posts returned per author. De-duplication is O(n)
in the pool size. Chronological ranking is O(n log n); engagement ranking is O(n log n) with an
O(1) score per post; the diversity decorator adds O(n). Space is O(U * I) for bounded inboxes plus
O(P) for the author timelines, plus O(E) for the follow edges.

## Run it

```bash
python3 problems/social-media-feed/solution.py
```

The demo builds a small follow graph, publishes under pure push and reports the inbox writes, then
shows a celebrity post costing one write per follower before switching to the hybrid and costing
zero — while the reader still sees the post through the pull leg. It then swaps chronological
ranking for engagement ranking, applies the author-diversity decorator to a flood of posts from one
account, shows a bounded inbox evicting old pushes while the author timeline keeps everything, and
finishes on three rejected invalid operations.
