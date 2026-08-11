"""Extension 3 (Staff) — pagination over a ranked feed.

Follow-up 2 in the README answers "how do you page backwards?" with a `(created_at, post_id)`
cursor. That answer is only correct because the default ranker is chronological: `created_at` is
immutable, and the sort key of the ranking *is* the cursor key. Swap in `EngagementRanking` — the
ranker the product actually wants — and the sort key becomes `(likes + 2*reposts + 1) * 0.5^(age/H)`,
which is mutable (likes arrive) and clock-dependent (everything decays). A cursor over a key that
moves is not a cursor.

Three properties are all reasonable to want, and you can have any two:

  P1 **Stability** — across one session, no post is returned twice and none is skipped.
  P2 **Freshness** — every page reflects the ranking as of the moment it is served.
  P3 **Stateless cursor** — a small opaque token, no per-session server-side result set.

Keeping P2 and P3 is what an offset (or a live keyset) gives you, and it loses P1 outright: the
demo below shows a concrete duplicate and a concrete omission from a single like landing between
two pages. Keeping P1 and P2 costs P3 — you materialise the whole ranked list per session, plus a
TTL, plus eviction, and a feed session is a lot of state to hold for a reader who may never ask for
page 2. Keeping P1 and P3 costs P2, and that is what I chose.

**The resolution: a session pins the ranking inputs, and the cursor carries the pin.** Ranking is
already promised to be deterministic for a given reader and clock, so if the cursor freezes every
input — the clock instant, the engagement-counter version, and the highest post id in existence at
page 0 — then every page re-derives the *same* total order and a keyset cursor over it is exact.
Three numbers, no server state. This is why `VersionedEngagementStore` exists: an engagement store
you can only read at "now" cannot be pinned, and freshness is then not a choice you get to make.

Two consequences worth stating plainly rather than discovering in production:

  - **The new guarantee.** Within a session, `page()` returns each post at most once and, walked to
    exhaustion, returns every post that existed and was reachable when the session opened. That is
    strictly stronger than what `feed` promises, which is de-duplication *within a single call*.
  - **The price.** A post published mid-session does not appear until the reader pulls to refresh,
    and likes that arrive mid-session do not reorder the pages below. Both are asserted below. This
    is the right trade: readers scroll for seconds and refresh constantly, and a duplicate two
    screens apart is a visible bug while a slightly stale page 3 is invisible.

The pin also settles the README's hard case, for free and without a seen-set. An author who crosses
the celebrity threshold *between two pages* moves from the push leg to the pull leg mid-session, so
posts of theirs already sitting in the reader's inbox start arriving through the pull leg as well.
`CompositeSource` de-duplicates within one call, which does not help across pages. The keyset cursor
does: a post whose frozen key is not strictly below the cursor is behind the reader, whichever leg
produced it. De-duplication by post id becomes de-duplication across the whole session, and the
cursor stays three numbers wide.

Client contract delta: `feed` is untouched. This adds a second, deeper read — which the contract
already told callers to expect, since it says deep pagination is a different query against author
timelines rather than a larger `limit`. `PaginatedReader` therefore builds its own
`CompositeSource` instead of calling `feed`, whose `limit * 3` candidate fetch is sized for page 0.

    python3 problems/social-media-feed/extension_3_ranked_pagination.py
"""
from __future__ import annotations

import bisect
from collections import defaultdict
from dataclasses import dataclass, replace
from threading import Lock
from typing import Callable, Iterable

from solution import (
    CompositeSource,
    EngagementRanking,
    EngagementStore,
    FanoutPolicy,
    FeedService,
    HybridFanout,
    InboxSource,
    Post,
    PullSource,
    User,
)

HALF_LIFE = 3600.0


class FakeClock:
    def __init__(self, start: float = 0.0) -> None:
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


# ---------------------------------------------------------------------------
# A counter store you can read at a past version
# ---------------------------------------------------------------------------


class VersionedEngagementStore(EngagementStore):
    """`EngagementStore` plus an append-only history, so a score can be read *as of* a version.

    Subclassed, not wrapped: `score(post_id)` has no version parameter and the ranker calls it
    directly, so there is nothing to decorate. The history append bumps the version last, which
    means a reader who samples `version` sees a consistent prefix of the log — the counters
    themselves are still only eventually consistent with it, which is exactly the guarantee a real
    counter service gives you and is why the ranking pins a version rather than a wall-clock time.
    """

    def __init__(self) -> None:
        super().__init__()
        self._version = 0
        self._history: dict[int, list[tuple[int, float]]] = defaultdict(list)
        self._hlock = Lock()

    @property
    def version(self) -> int:
        return self._version

    def like(self, post_id: int, n: int = 1) -> None:
        super().like(post_id, n)
        self._append(post_id, float(n))

    def repost(self, post_id: int, n: int = 1) -> None:
        super().repost(post_id, n)
        self._append(post_id, 2.0 * n)  # same weighting as EngagementStore.score

    def _append(self, post_id: int, delta: float) -> None:
        with self._hlock:
            history = self._history[post_id]
            running = history[-1][1] if history else 0.0
            self._version += 1
            history.append((self._version, running + delta))

    def score_at(self, post_id: int, version: int) -> float:
        history = self._history.get(post_id)
        if not history:
            return 0.0
        i = bisect.bisect_right(history, version, key=lambda entry: entry[0])
        return history[i - 1][1] if i else 0.0


class _PinnedScores:
    """Adapter with the one method `EngagementRanking` needs, frozen at a version."""

    def __init__(self, store: VersionedEngagementStore, version: int) -> None:
        self._store = store
        self._version = version

    def score(self, post_id: int) -> float:
        return self._store.score_at(post_id, self._version)


# ---------------------------------------------------------------------------
# Cursor and the ranking it pins
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Cursor:
    """The whole session state. Opaque to the caller, three numbers plus a key on the wire."""

    version: int
    frozen_now: float
    max_post_id: int
    after: tuple[float, int] | None = None


class PinnedPageRanking(EngagementRanking):
    """`EngagementRanking` evaluated at the cursor's pin, then sliced at the cursor's key.

    The `now` argument is accepted and deliberately ignored: the caller's clock is the thing being
    frozen out. Everything else — the decay curve, the affinity term, the tie-break on post id —
    is inherited, because a session that ranked by a *different* formula than `feed` would be a
    second ranking implementation to keep in sync, which is how paginated feeds drift.
    """

    def __init__(
        self,
        store: VersionedEngagementStore,
        cursor: Cursor,
        affinity: dict[tuple[str, str], float] | None = None,
        half_life_s: float = HALF_LIFE,
    ) -> None:
        super().__init__(_PinnedScores(store, cursor.version), affinity, half_life_s)  # type: ignore[arg-type]
        self.cursor = cursor

    def key(self, reader: User, post: Post) -> tuple[float, int]:
        return (self.score(reader, post, self.cursor.frozen_now), post.post_id)

    def rank(self, reader: User, candidates: Iterable[Post], now: float) -> list[Post]:
        pool = [p for p in candidates if p.post_id <= self.cursor.max_post_id]
        ranked = super().rank(reader, pool, self.cursor.frozen_now)
        if self.cursor.after is None:
            return ranked
        # The order is total and frozen, so "strictly below the cursor key" is exactly "not yet
        # returned" — no seen-set, and correct no matter which leg produced the post.
        return [p for p in ranked if self.key(reader, p) < self.cursor.after]


# ---------------------------------------------------------------------------
# The paginated read
# ---------------------------------------------------------------------------


class PaginatedReader:
    """The deep read. Owns its own candidate fetch because `feed`'s is sized for page 0."""

    def __init__(
        self,
        service: FeedService,
        fanout: FanoutPolicy,
        engagement: VersionedEngagementStore,
        clock: Callable[[], float],
        fetch: int = 200,
        half_life_s: float = HALF_LIFE,
    ) -> None:
        self._service = service
        self._fanout = fanout
        self._engagement = engagement
        self._clock = clock
        self._fetch = fetch
        self._half_life = half_life_s

    def _pool(self, reader: User) -> list[Post]:
        source = CompositeSource(
            [InboxSource(self._service.store), PullSource(self._service.store, self._fanout)]
        )
        return source.candidates(reader, -1.0, self._fetch)

    def open(self, reader_id: str) -> Cursor:
        """Pin the session. `max_post_id` is the newest post the reader could have seen at this
        instant; ids are monotonic, so it is also the boundary for "published mid-session"."""
        reader = self._service.users[reader_id]
        newest = max((p.post_id for p in self._pool(reader)), default=-1)
        return Cursor(self._engagement.version, self._clock(), newest)

    def page(self, reader_id: str, limit: int, cursor: Cursor | None = None) -> tuple[list[Post], Cursor]:
        cursor = cursor or self.open(reader_id)
        reader = self._service.users[reader_id]
        ranking = PinnedPageRanking(self._engagement, cursor, half_life_s=self._half_life)
        page = ranking.rank(reader, self._pool(reader), self._clock())[:limit]
        if not page:
            return [], cursor
        return page, replace(cursor, after=ranking.key(reader, page[-1]))

    def live_ranking(self, reader_id: str) -> list[Post]:
        """What an unpinned ranker would return right now — the baseline the pin is measured
        against, and the source of the naive pager's duplicates."""
        reader = self._service.users[reader_id]
        ranker = EngagementRanking(self._engagement, half_life_s=self._half_life)
        return ranker.rank(reader, self._pool(reader), self._clock())

    def naive_page(self, reader_id: str, limit: int, offset: int) -> list[Post]:
        """P2 + P3, no P1: rank live, slice by offset. This is what everybody writes first."""
        return self.live_ranking(reader_id)[offset : offset + limit]


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def main() -> None:
    clock = FakeClock()
    service = FeedService(clock=clock.now)
    engagement = VersionedEngagementStore()
    service.engagement = engagement
    hybrid = HybridFanout(service.users, celebrity_threshold=3)
    service.set_fanout(hybrid)

    for uid in ("u1", "a1", "a2", "a3", "x1", "x2"):
        service.register(uid, uid)
    for author in ("a1", "a2", "a3"):
        service.follow("u1", author)
    service.follow("x1", "a2")  # a2 now has 2 followers: one short of celebrity

    posts = []
    for i in range(6):
        clock.advance(60.0)
        posts.append(service.publish(f"a{i % 3 + 1}", f"post {i + 1}"))
    clock.advance(60.0)
    assert [p.post_id for p in posts] == [1, 2, 3, 4, 5, 6]
    assert hybrid.pull_authors(service.users["u1"]) == set(), "everyone is still pushed"

    reader = PaginatedReader(service, hybrid, engagement, clock.now)

    # --- P1 fails when you keep P2 and P3 -----------------------------------
    page1 = [p.post_id for p in reader.naive_page("u1", 3, offset=0)]
    assert page1 == [6, 5, 4], page1
    clock.advance(120.0)
    engagement.like(1, 20)  # one popular old post is enough
    assert [p.post_id for p in reader.live_ranking("u1")] == [1, 6, 5, 4, 3, 2]
    page2 = [p.post_id for p in reader.naive_page("u1", 3, offset=3)]
    seen = page1 + page2
    duplicates = sorted({pid for pid in seen if seen.count(pid) > 1})
    missing = {p.post_id for p in posts} - set(seen)
    assert page2 == [4, 3, 2], page2
    assert duplicates == [4], duplicates
    assert missing == {1}, missing
    print(f"offset pager: page1={page1} page2={page2} -> post {duplicates[0]} shown twice, "
          f"post {min(missing)} never shown at all")

    # --- pin the session: P1 and P3, P2 given up knowingly --------------------
    a_page1, cur = reader.page("u1", 3)
    assert [p.post_id for p in a_page1] == [1, 6, 5], a_page1
    assert cur.version == engagement.version and cur.max_post_id == 6

    # Mid-session interference: the clock moves, a post is liked hard enough to take first place,
    # and a brand-new post is published. All three would reorder a live ranker.
    clock.advance(120.0)
    engagement.like(3, 40)
    fresh_post = service.publish("a3", "published mid-session")
    live = [p.post_id for p in reader.live_ranking("u1")]
    assert live[0] == 3 and fresh_post.post_id == 7 and 7 in live, live

    a_page2, cur = reader.page("u1", 3, cur)
    a_page3, cur = reader.page("u1", 3, cur)
    a_page4, cur = reader.page("u1", 3, cur)
    walked = [p.post_id for p in a_page1 + a_page2 + a_page3]
    assert [p.post_id for p in a_page2] == [4, 3, 2], a_page2
    assert [p.post_id for p in a_page3] == [], a_page3
    assert a_page4 == [], "an exhausted session stays exhausted"
    assert walked == [1, 6, 5, 4, 3, 2], walked
    assert len(set(walked)) == len(walked), "no post returned twice"
    assert set(walked) == {p.post_id for p in posts}, "and none skipped"
    print(f"pinned session: {[p.post_id for p in a_page1]} + {[p.post_id for p in a_page2]} "
          f"= {walked}, while a live re-rank would now start at post {live[0]}")

    # The price, stated and then demonstrated: mid-session freshness is gone until you refresh.
    assert 7 not in walked, "a post published mid-session waits for the next session"
    b_page1, bcur = reader.page("u1", 4)
    assert bcur.max_post_id == 7
    assert [p.post_id for p in b_page1] == [3, 1, 7, 6], b_page1
    print(f"new session picks it all up: {[p.post_id for p in b_page1]} — post 3's 40 likes now "
          "lead, post 7 is present")

    # --- the hard case: an author crosses the threshold mid-session ----------
    inbox_ids = {p.post_id for p in service.store.inbox("u1", 100)}
    assert {2, 5} <= inbox_ids, "a2's posts were pushed while a2 was an ordinary account"
    service.follow("x2", "a2")  # third follower: a2 is a celebrity from this instant on
    assert hybrid.is_celebrity(service.users["a2"])
    assert hybrid.pull_authors(service.users["u1"]) == {"a2"}, "the pull leg grew mid-session"
    pulled = {
        p.post_id for p in PullSource(service.store, hybrid).candidates(service.users["u1"], -1.0, 100)
    }
    assert {2, 5} <= pulled, "the same posts now arrive by BOTH legs"

    b_page2, bcur = reader.page("u1", 4, bcur)
    b_page3, bcur = reader.page("u1", 4, bcur)
    b_walked = [p.post_id for p in b_page1 + b_page2 + b_page3]
    assert [p.post_id for p in b_page2] == [5, 4, 2], b_page2
    assert b_page3 == [], b_page3
    assert sorted(b_walked) == [1, 2, 3, 4, 5, 6, 7], b_walked
    assert len(set(b_walked)) == 7, "post 2 and post 5 crossed the legs and appeared exactly once"
    print(f"a2 crossed the celebrity threshold between pages; posts {sorted({2, 5})} were "
          f"reachable through both legs and the session returned {b_walked} — each exactly once")

    # --- the pin is a pin: replaying an old cursor replays the old order ------
    replay, _ = reader.page("u1", 3, Cursor(cur.version, cur.frozen_now, cur.max_post_id))
    assert [p.post_id for p in replay] == [1, 6, 5], replay
    assert [p.post_id for p in reader.live_ranking("u1")][:3] == [3, 1, 7]
    print("replaying session A's opening cursor reproduces [1, 6, 5] byte for byte, "
          "long after the live ranking moved on")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
