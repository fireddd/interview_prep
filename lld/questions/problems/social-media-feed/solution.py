"""Social Media Feed — timeline delivery under a follower distribution that spans six orders
of magnitude.

Central abstraction: a two-phase read — `CandidateSource`s produce a pool of posts, then a
`RankingStrategy` orders it. Delivery itself is a `FanoutPolicy`: push into per-user inboxes on
write, pull from authors on read, or the hybrid that pushes for normal users and pulls for
celebrities. Patterns: Strategy (fan-out, ranking), Composite (candidate sources), Observer.
"""

from __future__ import annotations

import bisect
import itertools
import threading
import time
from abc import ABC, abstractmethod
from collections import defaultdict, deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Iterable, Protocol, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class FeedError(Exception):
    """Base class for failures raised by this module."""


class UnknownUserError(FeedError):
    """Referenced a user id that was never registered."""


class SelfFollowError(FeedError):
    """A user tried to follow themselves."""


class PostTooLongError(FeedError):
    """Post body exceeded the allowed length."""


# ---------------------------------------------------------------------------
# Entities
# ---------------------------------------------------------------------------


class PostKind(Enum):
    TEXT = "TEXT"
    IMAGE = "IMAGE"
    REPOST = "REPOST"


@dataclass(frozen=True, slots=True)
class Post:
    """Immutable. Feeds hand the same object to thousands of readers, so it must not be mutable;
    engagement counters live in `EngagementStore` beside it, not on it."""

    post_id: int
    author_id: str
    body: str
    kind: PostKind
    created_at: float


@dataclass(slots=True)
class User:
    user_id: str
    handle: str
    followers: set[str] = field(default_factory=set)
    following: set[str] = field(default_factory=set)

    @property
    def follower_count(self) -> int:
        return len(self.followers)


class EngagementStore:
    """Mutable counters kept out of `Post` so posts stay immutable and shareable. A real system
    would back this with a counter service; the ranking code only needs the read interface."""

    def __init__(self) -> None:
        self._likes: dict[int, int] = defaultdict(int)
        self._reposts: dict[int, int] = defaultdict(int)
        self._lock = threading.Lock()

    def like(self, post_id: int, n: int = 1) -> None:
        with self._lock:  # counters are the one genuinely hot shared write path
            self._likes[post_id] += n

    def repost(self, post_id: int, n: int = 1) -> None:
        with self._lock:
            self._reposts[post_id] += n

    def score(self, post_id: int) -> float:
        return self._likes[post_id] + 2.0 * self._reposts[post_id]


# ---------------------------------------------------------------------------
# Storage: author timelines and per-user inboxes
# ---------------------------------------------------------------------------


class TimelineStore:
    """Two structures, one for each fan-out direction.

    `_by_author` is the pull side: every author's own posts, append-only and already sorted by
    time, so a read-time merge is a tail slice per followee. `_inbox` is the push side: a bounded
    deque per user that writers append to. One lock guards both because a single publish touches
    the author timeline and N inboxes and readers must not see a half-applied fan-out.
    """

    def __init__(self, inbox_limit: int = 200) -> None:
        self.inbox_limit = inbox_limit
        self._by_author: dict[str, list[Post]] = defaultdict(list)
        self._inbox: dict[str, deque[Post]] = defaultdict(lambda: deque(maxlen=inbox_limit))
        self._lock = threading.RLock()

    def append_author_post(self, post: Post) -> None:
        with self._lock:
            self._by_author[post.author_id].append(post)

    def push_to_inbox(self, user_id: str, post: Post) -> None:
        with self._lock:
            self._inbox[user_id].appendleft(post)

    def inbox(self, user_id: str, limit: int) -> list[Post]:
        with self._lock:
            return list(itertools.islice(self._inbox[user_id], limit))

    def author_posts_since(self, author_id: str, since: float, limit: int) -> list[Post]:
        """Binary search into an append-only, time-sorted list: O(log n + k), not O(n)."""
        with self._lock:
            posts = self._by_author[author_id]
            start = bisect.bisect_right(posts, since, key=lambda p: p.created_at)
            return posts[start:][-limit:][::-1]

    def inbox_size(self, user_id: str) -> int:
        with self._lock:
            return len(self._inbox[user_id])


# ---------------------------------------------------------------------------
# Strategy seam 1: fan-out
# ---------------------------------------------------------------------------


class FanoutPolicy(ABC):
    """Decides, per post, whether delivery happens at write time or read time. This is *the*
    decision in feed design, and it is a policy because the right answer depends on the author's
    follower count, not on the code path."""

    @abstractmethod
    def on_publish(self, post: Post, author: User, store: TimelineStore) -> int:
        """Returns how many inboxes were written (0 for pure pull)."""

    @abstractmethod
    def pull_authors(self, reader: User) -> set[str]:
        """Authors whose timelines must be merged at read time for this reader."""


class FanoutOnWrite(FanoutPolicy):
    """Push. Reads are a single inbox slice; writes cost O(followers). Correct choice when the
    follower graph is shallow and reads massively outnumber writes."""

    def on_publish(self, post: Post, author: User, store: TimelineStore) -> int:
        for follower_id in author.followers:
            store.push_to_inbox(follower_id, post)
        return len(author.followers)

    def pull_authors(self, reader: User) -> set[str]:
        return set()


class FanoutOnRead(FanoutPolicy):
    """Pull. Writes are O(1); reads merge every followee's timeline. Correct when writes are hot
    and the read fan-in is small, and the only sane option for an account with 50M followers."""

    def on_publish(self, post: Post, author: User, store: TimelineStore) -> int:
        return 0

    def pull_authors(self, reader: User) -> set[str]:
        return set(reader.following)


class HybridFanout(FanoutPolicy):
    """What production actually does. Push for ordinary authors, pull for celebrities above
    `celebrity_threshold` followers, and merge the two at read time. Bounds the write amplification
    of a single Bieber tweet without giving up cheap reads for the other 99.9% of authors."""

    def __init__(self, users: dict[str, User], celebrity_threshold: int = 3) -> None:
        self._users = users
        self.celebrity_threshold = celebrity_threshold

    def is_celebrity(self, user: User) -> bool:
        return user.follower_count >= self.celebrity_threshold

    def on_publish(self, post: Post, author: User, store: TimelineStore) -> int:
        if self.is_celebrity(author):
            return 0  # readers will pull this one
        for follower_id in author.followers:
            store.push_to_inbox(follower_id, post)
        return len(author.followers)

    def pull_authors(self, reader: User) -> set[str]:
        return {
            uid
            for uid in reader.following
            if uid in self._users and self.is_celebrity(self._users[uid])
        }


# ---------------------------------------------------------------------------
# Candidate generation
# ---------------------------------------------------------------------------


class CandidateSource(Protocol):
    """Produces posts a reader might want. Ranking is a separate concern, so a source is free to
    over-produce: recall here, precision in the ranker."""

    def candidates(self, reader: User, since: float, limit: int) -> list[Post]: ...


class InboxSource:
    """Pushed posts already sitting in the reader's inbox."""

    def __init__(self, store: TimelineStore) -> None:
        self._store = store

    def candidates(self, reader: User, since: float, limit: int) -> list[Post]:
        return [p for p in self._store.inbox(reader.user_id, limit) if p.created_at > since]


class PullSource:
    """Read-time merge over the authors the fan-out policy says were not pushed."""

    def __init__(self, store: TimelineStore, policy: FanoutPolicy) -> None:
        self._store = store
        self._policy = policy

    def candidates(self, reader: User, since: float, limit: int) -> list[Post]:
        out: list[Post] = []
        for author_id in self._policy.pull_authors(reader):
            out.extend(self._store.author_posts_since(author_id, since, limit))
        return out


class CompositeSource:
    """Composite: fans a request out to several sources and de-duplicates by post id. Adding
    "posts your friends liked" or an ads source is a new element in this list."""

    def __init__(self, sources: Sequence[CandidateSource]) -> None:
        self._sources = list(sources)

    def candidates(self, reader: User, since: float, limit: int) -> list[Post]:
        seen: dict[int, Post] = {}
        for source in self._sources:
            for post in source.candidates(reader, since, limit):
                seen.setdefault(post.post_id, post)
        return list(seen.values())


# ---------------------------------------------------------------------------
# Strategy seam 2: ranking
# ---------------------------------------------------------------------------


class RankingStrategy(ABC):
    """Orders the candidate pool. The axis that changes weekly in any real product, which is why
    it is an interface rather than a `sorted(key=...)` buried in the service."""

    @abstractmethod
    def rank(self, reader: User, candidates: Iterable[Post], now: float) -> list[Post]: ...


class ChronologicalRanking(RankingStrategy):
    """Newest first. Still the correct default for messaging-shaped products, and the baseline
    every engagement ranker gets compared against."""

    def rank(self, reader: User, candidates: Iterable[Post], now: float) -> list[Post]:
        return sorted(candidates, key=lambda p: p.created_at, reverse=True)


class EngagementRanking(RankingStrategy):
    """Engagement decayed by age, plus an affinity bump for authors the reader interacts with.
    Half-life is a constructor argument because it is the knob product managers actually turn."""

    def __init__(
        self,
        engagement: EngagementStore,
        affinity: dict[tuple[str, str], float] | None = None,
        half_life_s: float = 3600.0,
    ) -> None:
        self._engagement = engagement
        self._affinity = affinity or {}
        self.half_life_s = half_life_s

    def score(self, reader: User, post: Post, now: float) -> float:
        age = max(0.0, now - post.created_at)
        decay = 0.5 ** (age / self.half_life_s)
        affinity = self._affinity.get((reader.user_id, post.author_id), 0.0)
        return (1.0 + self._engagement.score(post.post_id)) * decay + affinity

    def rank(self, reader: User, candidates: Iterable[Post], now: float) -> list[Post]:
        # Sort by score desc, then post_id desc, so ties are stable and reproducible.
        return sorted(candidates, key=lambda p: (-self.score(reader, p, now), -p.post_id))


class AuthorDiversityRanking(RankingStrategy):
    """Decorates a ranker with a per-author cap so one prolific account cannot own the feed."""

    def __init__(self, inner: RankingStrategy, max_per_author: int = 2) -> None:
        self._inner = inner
        self.max_per_author = max_per_author

    def rank(self, reader: User, candidates: Iterable[Post], now: float) -> list[Post]:
        ranked = self._inner.rank(reader, candidates, now)
        used: dict[str, int] = defaultdict(int)
        kept, overflow = [], []
        for post in ranked:
            if used[post.author_id] < self.max_per_author:
                used[post.author_id] += 1
                kept.append(post)
            else:
                overflow.append(post)
        return kept + overflow  # demoted, not dropped


# ---------------------------------------------------------------------------
# Observer seam
# ---------------------------------------------------------------------------


class FeedObserver(Protocol):
    def on_publish(self, post: Post, inbox_writes: int) -> None: ...


class FanoutMetrics:
    """Records write amplification per post — the number you watch to know when to raise the
    celebrity threshold."""

    def __init__(self) -> None:
        self.writes: list[tuple[int, int]] = []

    def on_publish(self, post: Post, inbox_writes: int) -> None:
        self.writes.append((post.post_id, inbox_writes))

    @property
    def total_writes(self) -> int:
        return sum(n for _, n in self.writes)


class MentionNotifier:
    """Second observer: scans the body for @handles. Deliberately naive; the point is that it
    hangs off the same publish event rather than being wired into the service."""

    def __init__(self) -> None:
        self.notifications: list[tuple[str, int]] = []

    def on_publish(self, post: Post, inbox_writes: int) -> None:
        for token in post.body.split():
            if token.startswith("@"):
                self.notifications.append((token[1:].strip(".,!"), post.post_id))


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------

MAX_BODY = 280


class FeedService:
    """Facade over the graph, the stores, the fan-out policy and the ranker."""

    def __init__(
        self,
        fanout: FanoutPolicy | None = None,
        ranking: RankingStrategy | None = None,
        clock: Callable[[], float] = time.monotonic,
        inbox_limit: int = 200,
    ) -> None:
        self._users: dict[str, User] = {}
        self._store = TimelineStore(inbox_limit)
        self.engagement = EngagementStore()
        self._fanout = fanout or FanoutOnWrite()
        self._ranking = ranking or ChronologicalRanking()
        self._clock = clock
        self._ids = itertools.count(1)
        self._observers: list[FeedObserver] = []
        self._lock = threading.RLock()

    # -- graph --------------------------------------------------------------

    @property
    def users(self) -> dict[str, User]:
        return self._users

    @property
    def store(self) -> TimelineStore:
        return self._store

    def register(self, user_id: str, handle: str) -> User:
        with self._lock:
            user = User(user_id, handle)
            self._users[user_id] = user
            return user

    def _user(self, user_id: str) -> User:
        try:
            return self._users[user_id]
        except KeyError:
            raise UnknownUserError(user_id) from None

    def follow(self, follower_id: str, followee_id: str) -> None:
        if follower_id == followee_id:
            raise SelfFollowError(f"{follower_id} cannot follow themselves")
        with self._lock:  # both sides of the edge must change together
            follower, followee = self._user(follower_id), self._user(followee_id)
            follower.following.add(followee_id)
            followee.followers.add(follower_id)

    # -- write path ---------------------------------------------------------

    def subscribe(self, observer: FeedObserver) -> None:
        self._observers.append(observer)

    def set_fanout(self, policy: FanoutPolicy) -> None:
        self._fanout = policy

    def set_ranking(self, ranking: RankingStrategy) -> None:
        self._ranking = ranking

    def publish(self, author_id: str, body: str, kind: PostKind = PostKind.TEXT) -> Post:
        if len(body) > MAX_BODY:
            raise PostTooLongError(f"{len(body)} > {MAX_BODY} characters")
        author = self._user(author_id)
        post = Post(next(self._ids), author_id, body, kind, self._clock())
        self._store.append_author_post(post)
        writes = self._fanout.on_publish(post, author, self._store)
        for observer in self._observers:
            observer.on_publish(post, writes)
        return post

    # -- read path ----------------------------------------------------------

    def feed(self, reader_id: str, limit: int = 10, since: float = -1.0) -> list[Post]:
        """Two phases: generate candidates from every source, then rank. Keeping them separate is
        what lets ranking change without touching delivery, and vice versa."""
        reader = self._user(reader_id)
        source = CompositeSource(
            [InboxSource(self._store), PullSource(self._store, self._fanout)]
        )
        pool = source.candidates(reader, since, limit * 3)
        return self._ranking.rank(reader, pool, self._clock())[:limit]


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def demo() -> None:
    # Injectable clock: one tick per call, 60 seconds apart, so decay maths is reproducible.
    ticks = iter([60.0 * i for i in range(1, 500)])
    clock: Callable[[], float] = lambda: next(ticks)

    service = FeedService(FanoutOnWrite(), ChronologicalRanking(), clock)
    metrics, mentions = FanoutMetrics(), MentionNotifier()
    service.subscribe(metrics)
    service.subscribe(mentions)

    for uid, handle in [("u1", "asha"), ("u2", "bala"), ("u3", "chen"), ("u4", "dev")]:
        service.register(uid, handle)
    service.register("star", "popstar")

    for uid in ("u1", "u2", "u3", "u4"):
        service.follow(uid, "star")
    service.follow("u1", "u2")
    service.follow("u1", "u3")
    print(f"graph: popstar has {service.users['star'].follower_count} followers, "
          f"asha follows {len(service.users['u1'].following)}")

    # --- fan-out on write: every follower gets an inbox copy ------------------
    p1 = service.publish("u2", "morning run done")
    p2 = service.publish("u3", "shipped the parser, thanks @bala", PostKind.IMAGE)
    print(f"push fan-out wrote {metrics.total_writes} inbox rows for 2 posts")
    assert service.store.inbox_size("u1") == 2, "asha follows both authors"
    assert mentions.notifications == [("bala", p2.post_id)], "observer saw the mention"

    timeline = service.feed("u1")
    print(f"asha's chronological feed: {[p.post_id for p in timeline]}")
    assert [p.post_id for p in timeline] == [p2.post_id, p1.post_id], "newest first"

    # --- the celebrity problem ------------------------------------------------
    before = metrics.total_writes
    service.publish("star", "new album out")
    push_cost = metrics.total_writes - before
    print(f"celebrity post under pure push cost {push_cost} inbox writes")
    assert push_cost == 4, "one write per follower — this is what does not scale"

    hybrid = HybridFanout(service.users, celebrity_threshold=3)
    service.set_fanout(hybrid)
    before = metrics.total_writes
    star_post = service.publish("star", "tour dates soon")
    print(f"same post under hybrid fan-out cost {metrics.total_writes - before} inbox writes")
    assert metrics.total_writes == before, "celebrities are pulled, never pushed"
    assert hybrid.is_celebrity(service.users["star"]) and not hybrid.is_celebrity(
        service.users["u2"]
    )

    # --- but the reader still sees it, via the pull leg -----------------------
    merged = service.feed("u1", limit=5)
    print(f"asha's merged feed: {[p.post_id for p in merged]}")
    assert star_post.post_id in {p.post_id for p in merged}, "pull leg fills the gap"
    assert len({p.post_id for p in merged}) == len(merged), "composite de-duplicates"

    # --- swap the ranker: engagement beats recency ----------------------------
    service.engagement.like(p1.post_id, 40)
    service.engagement.repost(p1.post_id, 5)
    service.set_ranking(EngagementRanking(service.engagement, half_life_s=1800.0))
    ranked = service.feed("u1", limit=5)
    print(f"engagement-ranked feed: {[p.post_id for p in ranked]}")
    assert ranked[0].post_id == p1.post_id, "50 points of engagement outweigh 4 minutes of age"

    # --- diversity decorator caps a single loud author ------------------------
    for _ in range(4):
        service.publish("u2", "another thought")
    flood = service.feed("u1", limit=6)
    from_bala = sum(1 for p in flood[:3] if p.author_id == "u2")
    service.set_ranking(
        AuthorDiversityRanking(EngagementRanking(service.engagement), max_per_author=2)
    )
    diverse = service.feed("u1", limit=6)
    capped = sum(1 for p in diverse[:3] if p.author_id == "u2")
    print(f"top-3 posts from bala: {from_bala} unconstrained -> {capped} with diversity cap")
    assert capped <= 2, "diversity decorator demotes the flood"

    # --- pure pull: no inbox writes at all, feed assembled at read time -------
    puller = FeedService(FanoutOnRead(), ChronologicalRanking(), clock)
    puller.register("x", "x")
    puller.register("y", "y")
    puller.follow("x", "y")
    puller.publish("y", "pulled at read time")
    assert puller.store.inbox_size("x") == 0, "fan-out on read never writes an inbox"
    assert len(puller.feed("x")) == 1, "the merge still finds it"
    print("pure pull: 0 inbox writes, feed still assembled from author timelines")

    # --- bounded inbox: old pushes are evicted, pull still has them -----------
    small = FeedService(FanoutOnWrite(), ChronologicalRanking(), clock, inbox_limit=3)
    small.register("a", "a")
    small.register("b", "b")
    small.follow("a", "b")
    for i in range(6):
        small.publish("b", f"post {i}")
    print(f"inbox capped at {small.store.inbox_size('a')} of 6 pushed posts")
    assert small.store.inbox_size("a") == 3, "deque maxlen bounds memory per user"
    assert len(small.store.author_posts_since("b", -1.0, 10)) == 6, "author timeline keeps all"

    # --- validation ----------------------------------------------------------
    for bad, err in ((lambda: service.follow("u1", "u1"), SelfFollowError),
                     (lambda: service.publish("u1", "x" * 400), PostTooLongError),
                     (lambda: service.feed("nobody"), UnknownUserError)):
        try:
            bad()
        except err as exc:
            print(f"rejected: {type(exc).__name__}: {exc}")
        else:  # pragma: no cover
            raise AssertionError(f"expected {err.__name__}")

    print("all social-media-feed invariants hold")


if __name__ == "__main__":
    demo()
