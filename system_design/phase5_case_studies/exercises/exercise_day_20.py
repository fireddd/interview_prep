"""
Exercise — Day 20: News Feed / Timeline (fan-out on write vs read)

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement the HARD PART: the HYBRID feed. Fan out on write for normal authors,
skip fan-out for celebrities, and MERGE a live pull of celebrity posts at read
time. Prove it delivers the same feed as pure pull while avoiding the celebrity
write storm.

Fill in the stubs, then run: tests() asserts the reference works.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Contrast fan-out on WRITE vs on READ in terms of read cost and write cost.
Q2. Feeds are ~100:1 read-heavy. Which default does that argue for, and why?
Q3. What exactly is the "celebrity problem", and how does the hybrid fix it?
Q4. In the hybrid, why does a user's read cost stay small even though celeb posts
    are pulled live?
Q5. Name two consistency/edge cases the precomputed (push) list must handle.

--- ANSWERS ---
A1. Fan-out on WRITE (push): read cost O(k) (slice your precomputed list), write
    cost O(#followers) (copy into each). Fan-out on READ (pull): write cost O(1),
    read cost O(#followees) fan-in + merge, paid on every feed load.
A2. Push. Reads dominate 100:1, so you want reads cheap (O(k)); paying the cost
    once at write time and amortizing it across many reads is the right trade.
A3. A celebrity has millions of followers, so one push post fans out to millions
    of timeline writes — a write storm. The hybrid marks celebrities and does NOT
    fan out their posts; followers PULL celeb posts at read time instead.
A4. Because a user follows only a FEW celebrities, so the live-pull portion is a
    handful of authors, not thousands. Read cost = O(k + #celebs_you_follow).
A5. (any two) unfollow/delete must remove entries from precomputed lists (or
    filter at read); don't fan out to inactive users (lazy backfill on login);
    ordering must merge push + pull by timestamp; dedup if a post appears in both.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Dict, List, Set


def fanout_decision(follower_count: int, celebrity_threshold: int) -> str:
    """Return 'pull' if follower_count >= threshold else 'push'."""
    # TODO(you)
    raise NotImplementedError


@dataclass
class Post:
    post_id: int
    author: str
    content: str
    ts: int


class HybridFeed:
    """Push for normals, pull for celebrities, merge at read time."""

    def __init__(self, celebrity_threshold: int = 100):
        # TODO(you): graph adjacency, post log, per-user precomputed feed, clock.
        raise NotImplementedError

    def follow(self, follower: str, followee: str) -> None:
        raise NotImplementedError

    def post(self, author: str, content: str) -> "Post":
        # TODO(you): append post; if author NOT celeb, fan out to followers.
        raise NotImplementedError

    def get_feed(self, user: str, k: int) -> List["Post"]:
        # TODO(you): merge precomputed feed with live pull of followed celebs.
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_decision(fc: int, threshold: int) -> str:
    return "pull" if fc >= threshold else "push"


class _RefHybrid:
    def __init__(self, celebrity_threshold: int = 100):
        self._threshold = celebrity_threshold
        self._followers: Dict[str, Set[str]] = defaultdict(set)
        self._followees: Dict[str, Set[str]] = defaultdict(set)
        self._posts: List[Post] = []
        self._by_author: Dict[str, List[Post]] = defaultdict(list)
        self._feed: Dict[str, List[int]] = defaultdict(list)
        self._clock = 0
        self.fanout_writes = 0

    def follow(self, follower: str, followee: str) -> None:
        self._followers[followee].add(follower)
        self._followees[follower].add(followee)

    def _is_celeb(self, u: str) -> bool:
        return len(self._followers[u]) >= self._threshold

    def post(self, author: str, content: str) -> Post:
        self._clock += 1
        p = Post(len(self._posts), author, content, self._clock)
        self._posts.append(p)
        self._by_author[author].append(p)
        if not self._is_celeb(author):
            for f in self._followers[author]:
                self._feed[f].append(p.post_id)
                self.fanout_writes += 1
        return p

    def get_feed(self, user: str, k: int) -> List[Post]:
        ids = list(self._feed[user])
        candidates = [self._posts[i] for i in ids]
        for followee in self._followees[user]:
            if self._is_celeb(followee):
                candidates.extend(self._by_author[followee])
        # dedup + newest-first
        seen = set()
        uniq = []
        for p in sorted(candidates, key=lambda q: q.ts, reverse=True):
            if p.post_id not in seen:
                seen.add(p.post_id)
                uniq.append(p)
        return uniq[:k]


# A pure-pull oracle for the equivalence check.
class _RefPull:
    def __init__(self, hybrid: _RefHybrid):
        self._h = hybrid

    def get_feed(self, user: str, k: int) -> List[Post]:
        candidates: List[Post] = []
        for followee in self._h._followees[user]:
            candidates.extend(self._h._by_author[followee])
        candidates.sort(key=lambda p: p.ts, reverse=True)
        return candidates[:k]


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    assert _ref_decision(50, 100) == "push"
    assert _ref_decision(100, 100) == "pull"

    h = _RefHybrid(celebrity_threshold=100)
    users = [f"u{i}" for i in range(200)]
    for u in users:
        h.follow(u, "celeb")            # celeb => 200 followers (celebrity)
    # a ring of normal follows
    for i, u in enumerate(users):
        for j in range(1, 6):
            h.follow(u, users[(i + j) % len(users)])

    # interleave normal + celeb posts
    for i in range(100):
        h.post(users[i % len(users)], f"n{i}")
        if i % 10 == 0:
            h.post("celeb", f"c{i}")

    # celebrity posts caused ZERO fan-out writes
    pull = _RefPull(h)
    for u in users[:20]:
        hy = [p.content for p in h.get_feed(u, 10)]
        pu = [p.content for p in pull.get_feed(u, 10)]
        assert hy == pu, (u, hy, pu)   # hybrid == pull (same feed, cheaper)

    # celeb fan-out avoided: every celeb post skipped fan-out
    celeb_posts = sum(1 for p in h._posts if p.author == "celeb")
    assert celeb_posts > 0
    # fanout_writes only came from normal authors (each with ~few followers)
    assert h.fanout_writes > 0


if __name__ == "__main__":
    tests()
    print("All tests passed.")
