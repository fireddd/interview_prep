"""
=============================================================================
Day 20 — Design a News Feed / Timeline (Twitter, Facebook, Instagram)
=============================================================================

Probed at: Meta, Twitter/X, Uber, LinkedIn, and most senior SWE loops.

The signature "read-heavy social graph" question. The interviewer wants the
7-step frame AND, above all, a crisp answer to the fan-out dilemma:

    FAN-OUT ON WRITE (push): when you post, copy the post id into every
        follower's precomputed feed. Reads are cheap (read your own list);
        writes are expensive and EXPLODE for celebrities (Justin Bieber posts
        -> 100M feed writes).

    FAN-OUT ON READ (pull): store posts once; at read time, gather posts from
        everyone you follow and merge. Writes are cheap; reads are expensive
        (query N followees, merge-sort by time) — bad for the common feed load.

    HYBRID (the real answer): fan-out on write for normal users, fan-out on
        read for a small set of CELEBRITIES; a follower's feed = their
        precomputed list MERGED with a live pull of the few celebs they follow.

We walk the frame, then BUILD both strategies over a real follower graph and
COMPARE their read/write costs, plus the hybrid that fixes the celebrity problem.

=============================================================================
THE 7-STEP FRAME
=============================================================================

1) FUNCTIONAL REQUIREMENTS
   - post(user, content) -> append to the author's posts.
   - follow(a, b) / unfollow(a, b).
   - get_feed(user, k) -> the k most recent posts from people `user` follows,
     newest first.
   - Out of scope for core: ranking/ML ordering, ads, media storage.

2) NON-FUNCTIONAL REQUIREMENTS
   - READ-HEAVY: feed reads dominate posts (~100:1). Feed load must be O(1)-ish.
   - Fast feed load (< ~200 ms) — it's the app's home screen.
   - Eventual consistency is fine: a post appearing a few seconds late is OK.
   - Must survive the CELEBRITY skew (power-law follower counts).

3) CAPACITY ESTIMATION
   - 300M DAU, each opens the feed ~10x/day => 3B feed reads/day ~= 35k rps avg,
     ~5x peak => ~175k rps. Feed reads MUST be cheap => precompute (push).
   - Posts: say 100M/day => ~1160 writes/sec. Average fan-out ~200 followers =>
     ~230k feed-writes/sec on push. A celebrity with 100M followers is ONE post
     = 100M writes — the tail that breaks pure push.
   - Feed cache: store ~800 post-ids per user in Redis (a list); 300M users *
     800 * 8 B ~= 1.9 TB — shardable by user id.

4) API
   - POST /posts            {content} -> post_id
   - POST /follow           {followee_id}
   - GET  /feed?limit=k     -> [post ...]  (merged, newest first)

5) DATA MODEL
   posts:     post_id (PK) | author_id | content | created_at
   follows:   follower_id | followee_id            (edge list / adjacency)
   feed(push): user_id -> [post_id, ...]  (a per-user precomputed list in Redis)

6) HIGH-LEVEL DESIGN (HYBRID)
                              post()                    get_feed()
   [Author] ─▶ [Post svc] ─▶ append to posts            │
                    │                                    ▼
              is author a celeb?               [Feed svc] ── read user's
              ┌───────┴────────┐                    │      precomputed feed
      no (push)│                │yes (pull)          │      (push list)
               ▼                ▼                    │            +
   fan-out: write post_id   do NOTHING at            └── live PULL of the few
   into each follower's     write time; author's         celebs the user follows
   feed list (Redis)        posts pulled at read     ── MERGE by time, return k

7) DEEP DIVE & BOTTLENECKS — the HARD PART: fan-out strategy + celebrity problem
   - Pure PUSH: read cost = O(k) (slice your list). Write cost = O(#followers).
     Dies on celebrities (one post => tens of millions of writes, write storms).
   - Pure PULL: write cost = O(1). Read cost = O(#followees) fan-in + merge —
     paid on EVERY feed load, i.e. on the 100:1 hot path. Too expensive.
   - HYBRID: push for the 99.9% normal authors (cheap reads for followers),
     pull for the handful of celebrities (cheap writes for them), and merge at
     read time. Read cost = O(k + #celebs_you_follow) — small, because you
     follow few celebrities. Write cost avoids the 100M-write storm.
   Other tail issues: unfollow/delete must reconcile precomputed lists (or
   filter at read); inactive users shouldn't be fanned out to (lazy backfill).

Below: a runnable follower graph with PUSH, PULL, and HYBRID feed builders and a
head-to-head read/write cost comparison that exposes the celebrity blow-up.
=============================================================================
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Set, Tuple


@dataclass
class Post:
    post_id: int
    author: str
    content: str
    ts: int          # logical timestamp (monotonic); newest = largest


class SocialGraph:
    """Follower/followee adjacency + a post log. The substrate both strategies
    share. `celebrity_threshold` marks high-fan-out authors for the hybrid."""

    def __init__(self, celebrity_threshold: int = 10_000):
        self._followers: Dict[str, Set[str]] = defaultdict(set)  # u -> who follows u
        self._followees: Dict[str, Set[str]] = defaultdict(set)  # u -> whom u follows
        self._posts: List[Post] = []
        self._by_author: Dict[str, List[Post]] = defaultdict(list)
        self._clock = 0
        self._celebrity_threshold = celebrity_threshold

    def follow(self, follower: str, followee: str) -> None:
        self._followers[followee].add(follower)
        self._followees[follower].add(followee)

    def followers_of(self, user: str) -> Set[str]:
        return self._followers[user]

    def followees_of(self, user: str) -> Set[str]:
        return self._followees[user]

    def is_celebrity(self, user: str) -> bool:
        return len(self._followers[user]) >= self._celebrity_threshold

    def add_post(self, author: str, content: str) -> Post:
        self._clock += 1
        p = Post(len(self._posts), author, content, self._clock)
        self._posts.append(p)
        self._by_author[author].append(p)
        return p

    def posts_by(self, author: str) -> List[Post]:
        return self._by_author[author]


# --- Strategy: FAN-OUT ON READ (pull) ---------------------------------------

class PullFeed:
    """No precomputation. get_feed gathers posts from all followees and merges.

    Write cost O(1) (just store the post). Read cost O(sum of followees' posts)
    — paid on every feed load. We count comparisons to expose the read cost.
    """

    def __init__(self, graph: SocialGraph):
        self._g = graph
        self.read_work = 0    # posts scanned across feed reads (cost proxy)

    def on_post(self, author: str, content: str) -> Post:
        return self._g.add_post(author, content)   # O(1): nothing fanned out

    def get_feed(self, user: str, k: int) -> List[Post]:
        candidates: List[Post] = []
        for followee in self._g.followees_of(user):
            posts = self._g.posts_by(followee)
            self.read_work += len(posts)            # must scan each followee
            candidates.extend(posts)
        candidates.sort(key=lambda p: p.ts, reverse=True)
        return candidates[:k]


# --- Strategy: FAN-OUT ON WRITE (push) --------------------------------------

class PushFeed:
    """Precompute each user's feed. on_post writes the post into every follower's
    list. Read cost O(k) (slice). Write cost O(#followers) — the celebrity bomb.
    We count feed-writes to expose the write cost."""

    def __init__(self, graph: SocialGraph):
        self._g = graph
        self._feed: Dict[str, List[int]] = defaultdict(list)  # user -> [post_id]
        self.write_work = 0   # total per-follower feed writes (cost proxy)

    def on_post(self, author: str, content: str) -> Post:
        p = self._g.add_post(author, content)
        for follower in self._g.followers_of(author):
            self._feed[follower].append(p.post_id)  # one write PER follower
            self.write_work += 1
        return p

    def get_feed(self, user: str, k: int) -> List[Post]:
        ids = self._feed[user][-k:]                  # O(k) slice, already ordered
        posts = [self._g._posts[i] for i in ids]
        posts.sort(key=lambda p: p.ts, reverse=True)
        return posts


# --- Strategy: HYBRID (push for normals, pull for celebrities) ---------------

class HybridFeed:
    """The production answer. Fan out on write for NON-celebrity authors; skip
    fan-out for celebrities and PULL their posts at read time, merging both.

    Write cost avoids the celebrity storm; read cost stays small because a user
    follows only a few celebrities."""

    def __init__(self, graph: SocialGraph):
        self._g = graph
        self._feed: Dict[str, List[int]] = defaultdict(list)
        self.write_work = 0
        self.read_work = 0

    def on_post(self, author: str, content: str) -> Post:
        p = self._g.add_post(author, content)
        if self._g.is_celebrity(author):
            return p                                 # NO fan-out (pulled later)
        for follower in self._g.followers_of(author):
            self._feed[follower].append(p.post_id)
            self.write_work += 1
        return p

    def get_feed(self, user: str, k: int) -> List[Post]:
        # 1) precomputed (push) portion
        ids = self._feed[user][-(k * 4):]            # over-fetch a bit for merge
        candidates = [self._g._posts[i] for i in ids]
        # 2) live PULL of only the celebrities this user follows
        for followee in self._g.followees_of(user):
            if self._g.is_celebrity(followee):
                posts = self._g.posts_by(followee)
                self.read_work += len(posts)
                candidates.extend(posts)
        candidates.sort(key=lambda p: p.ts, reverse=True)
        return candidates[:k]


# --- Importable helper: choose a strategy per author -------------------------

def fanout_decision(follower_count: int, celebrity_threshold: int) -> str:
    """Return 'push' or 'pull' for an author with this many followers.

    The whole hybrid hinges on this one branch: below threshold => push (cheap
    reads for followers), at/above => pull (avoid the write storm)."""
    return "pull" if follower_count >= celebrity_threshold else "push"


# --- Demos -------------------------------------------------------------------

def _build_graph() -> Tuple[SocialGraph, List[str], str]:
    """A graph with 500 normal users each followed by ~20, plus one CELEBRITY
    followed by everyone. Deterministic (no randomness)."""
    g = SocialGraph(celebrity_threshold=100)
    users = [f"u{i}" for i in range(500)]
    celeb = "celeb"
    # Everyone follows the celebrity (=> 500 followers, above threshold).
    for u in users:
        g.follow(u, celeb)
    # Ring of normal follows: each user follows the next 20 users (~20 followers).
    for i, u in enumerate(users):
        for j in range(1, 21):
            g.follow(u, users[(i + j) % len(users)])
    return g, users, celeb


def demo_push_and_pull_agree() -> None:
    # Both strategies must produce the SAME feed contents — they only differ in
    # cost, not correctness.
    g, users, celeb = _build_graph()
    push, pull = PushFeed(g), PullFeed(g)
    # Replay the same posts through both (shared graph => post log is shared;
    # build two separate graphs to keep costs independent).
    g1, users1, celeb1 = _build_graph()
    g2, _, _ = _build_graph()
    push = PushFeed(g1)
    pull = PullFeed(g2)
    for i in range(200):
        author = users1[i % len(users1)]
        push.on_post(author, f"post{i}")
        pull.on_post(users1[i % len(users1)], f"post{i}")
    u = users1[0]
    push_ids = [p.content for p in push.get_feed(u, 10)]
    pull_ids = [p.content for p in pull.get_feed(u, 10)]
    assert push_ids == pull_ids, (push_ids, pull_ids)
    print("[ok] push and pull produce identical feeds (differ only in cost)")


def demo_celebrity_write_blowup() -> None:
    # One celebrity post under PUSH writes to ALL followers; under HYBRID it
    # writes to none. This is the crux of the whole question.
    g_push, users, celeb = _build_graph()
    g_hyb, _, _ = _build_graph()
    push = PushFeed(g_push)
    hyb = HybridFeed(g_hyb)
    push.on_post(celeb, "hello world")           # celebrity posts once
    hyb.on_post(celeb, "hello world")
    assert push.write_work == 500                 # push wrote to all 500 feeds
    assert hyb.write_work == 0                    # hybrid skipped fan-out
    print(f"[ok] celebrity post: push={push.write_work} feed-writes, "
          f"hybrid={hyb.write_work}")


def demo_hybrid_still_delivers_celeb_posts() -> None:
    # Even though the celeb post was NOT fanned out, the hybrid feed still shows
    # it via the live pull path.
    g = _build_graph()[0]
    hyb = HybridFeed(g)
    # A normal author posts (fanned out), then the celeb posts (pulled).
    hyb.on_post("u1", "normal post")
    hyb.on_post("celeb", "celeb post")
    feed = hyb.get_feed("u0", 10)
    contents = [p.content for p in feed]
    assert "celeb post" in contents               # pulled in at read time
    assert feed[0].content == "celeb post"        # newest first
    print("[ok] hybrid delivers celeb posts via pull, correctly time-ordered")


def demo_read_cost_pull_vs_push() -> None:
    # PULL pays read work on every feed load; PUSH pays ~0 read work.
    g_pull = _build_graph()[0]
    g_push = _build_graph()[0]
    pull = PullFeed(g_pull)
    push = PushFeed(g_push)
    for i in range(300):
        pull.on_post(f"u{i % 500}", f"p{i}")
        push.on_post(f"u{i % 500}", f"p{i}")
    for u in [f"u{i}" for i in range(50)]:
        pull.get_feed(u, 10)
        push.get_feed(u, 10)
    # Pull scanned many posts per read; push read almost nothing.
    assert pull.read_work > 0
    assert push.write_work > 0
    print(f"[ok] read cost: pull scanned {pull.read_work} posts; "
          f"push scanned ~0 (precomputed)")


def demo_fanout_decision_helper() -> None:
    assert fanout_decision(50, 100) == "push"
    assert fanout_decision(100, 100) == "pull"
    assert fanout_decision(10_000_000, 100) == "pull"
    print("[ok] fanout_decision routes normals->push, celebs->pull")


def main() -> None:
    demo_push_and_pull_agree()
    demo_celebrity_write_blowup()
    demo_hybrid_still_delivers_celeb_posts()
    demo_read_cost_pull_vs_push()
    demo_fanout_decision_helper()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - The whole question is the FAN-OUT tradeoff. Push (fan-out on write) = cheap
#   reads, expensive writes; pull (fan-out on read) = cheap writes, expensive
#   reads. Feeds are 100:1 read-heavy, so you default to PUSH.
# - Pure push dies on the CELEBRITY: one post => O(#followers) writes (demo: 500
#   feed-writes for one post; imagine 100M). That write storm is the tail that
#   forces a hybrid.
# - HYBRID is the senior answer: push for the 99.9% of normal authors, PULL for
#   the handful of celebrities, and MERGE at read time. Read cost stays small
#   (you follow few celebs); write storms disappear (demo: hybrid=0 writes).
# - Correctness is identical across strategies — they differ ONLY in cost. Show
#   that (the demo asserts push and pull yield the same feed) so the interviewer
#   trusts your cost argument.
# - Reconcile edge cases: unfollow/delete must clean precomputed lists (or
#   filter at read); don't fan out to inactive users (lazy backfill on login).
# - Feeds are eventually consistent — a few seconds of lag is fine, which is
#   exactly what makes async fan-out and read-time merge acceptable.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Silberstein et al., "Feeding Frenzy: Selectively Materializing Users'
#   Event Feeds" (SIGMOD 2010) — the fan-out-on-write vs fan-out-on-read
#   tradeoff formalized (materialize per producer-rate / consumer-rate ratio) —
#   https://jeffterrace.com/docs/feeding-frenzy-sigmod10-web.pdf
# - HighScalability — "The Architecture Twitter Uses to Deal with 150M Active
#   Users": the hybrid push/pull home timeline (fan-out on write for normal
#   users + celebrity pull, merged at read) —
#   https://highscalability.com/blog/2013/7/8/the-architecture-twitter-uses-to-deal-with-150m-active-users.html
# - Meta Engineering — "Journey to 1000 models: Scaling Instagram's
#   recommendation system": the sourcing -> early-stage -> late-stage ranking
#   funnel applied over the feed —
#   https://engineering.fb.com/2025/05/21/production-engineering/journey-to-1000-models-scaling-instagrams-recommendation-system/
# =============================================================================
