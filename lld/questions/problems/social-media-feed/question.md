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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
