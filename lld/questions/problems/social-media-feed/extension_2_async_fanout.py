"""Extension 2 (Senior) — asynchronous fan-out with at-least-once delivery.

Today `publish` fans out inline, so publishing to a large following blocks the publisher for the
whole write amplification. Follow-up 4 in the README asks how to make that asynchronous *without
losing posts*. Three things have to hold at once, and each one is a different kind of hard:

1. **Atomicity of the enqueue.** The post is durable in the author timeline before the job exists.
   A job may therefore run for a post that readers can already reach; a job may never exist for a
   post that is not durable. Never the other way round.
2. **Idempotent inbox insert keyed on post id.** At-least-once means the same job runs twice. The
   read path de-duplicates a *pool*, but a duplicated inbox row is a permanent duplicate that also
   wastes one of the reader's bounded inbox slots.
3. **Ordering.** `TimelineStore.push_to_inbox` is `appendleft`, which encodes the assumption that
   writes arrive in publish order — true for inline fan-out, false for a worker pool. Under a
   bounded inbox that assumption is not cosmetic: deliver five posts newest-first into a
   3-slot inbox with `appendleft` and the reader keeps the three *oldest* posts.

While a job is queued the post is undelivered but not lost: `QueuedFanout.pull_authors` adds every
author with outstanding work to the reader's pull leg, so the pull source is the recovery path
exactly as the README says it should be. A job that exhausts its retries is dead-lettered, and the
author *stays* on the pull list — a dead letter is an operations problem, not a deletion, and the
contract's asymmetry is that a late post is acceptable and a dropped post is not.

`OrderedInboxStore` subclasses `TimelineStore` because the ordered idempotent insert cannot be
composed onto it: `push_to_inbox` is the only write and it hard-codes `appendleft`. `FeedService`
constructs its store inline and exposes it read-only, so `AsyncFeedService` subclasses the service
purely to swap the store in. Both subclasses are the same smell — a collaborator that is built
rather than injected — and in this codebase the fix is one constructor parameter.

Client contract delta, and it is real:
  - `publish` no longer delivers. It still guarantees the post is in the author's timeline before
    returning, but the "delivery happens inline, visible as wall-clock time" sentence is now false;
    publish is O(1) in follower count. Callers who timed publish to infer delivery are broken, and
    that is the intended breakage.
  - The observer event keeps its meaning. `on_publish(post, inbox_writes)` still reports the true
    write amplification, because the queue *plans* the recipient list synchronously (it runs the
    wrapped policy against a recording stand-in) and reports its size. Reporting 0 at publish time
    and the real number later would have made `FanoutMetrics` — the instrument you use to set the
    celebrity threshold — measure queue latency instead of amplification.
  - `feed` is unchanged in every respect. Same posts, same order, before and after the queue
    drains. That equality is asserted below and is the whole point of the exercise.

    python3 problems/social-media-feed/extension_2_async_fanout.py
"""
from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Callable

from solution import (
    ChronologicalRanking,
    FanoutMetrics,
    FanoutOnWrite,
    FanoutPolicy,
    FeedService,
    HybridFanout,
    Post,
    RankingStrategy,
    TimelineStore,
    User,
)


class FakeClock:
    def __init__(self, start: float = 0.0) -> None:
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


class OrderedInboxStore(TimelineStore):
    """`TimelineStore` plus an insert that is order-preserving and idempotent.

    Subclassed rather than wrapped: `push_to_inbox` is the store's only inbox write and it is
    `appendleft`, so there is no seam to decorate. Insert position is by `(created_at, post_id)`
    descending, which is the order the inbox already claims to be in.
    """

    def insert_ordered(self, user_id: str, post: Post) -> bool:
        """True if the row was written. False means "already there" or "older than everything a
        full inbox is keeping" — both are successful no-ops, not failures."""
        with self._lock:
            box = self._inbox[user_id]
            if any(p.post_id == post.post_id for p in box):
                return False  # at-least-once delivery, exactly-once row
            key = (post.created_at, post.post_id)
            index = len(box)
            for i, existing in enumerate(box):
                if key > (existing.created_at, existing.post_id):
                    index = i
                    break
            if box.maxlen is not None and len(box) == box.maxlen:
                if index >= box.maxlen:
                    return False  # would be evicted the moment it landed
                box.pop()  # evict the oldest to make room; deque.insert refuses when full
            box.insert(index, post)
            return True


class _PlanRecorder:
    """Stand-in store handed to the wrapped policy so it computes the recipient list without
    performing any writes. The policy stays untouched and unaware."""

    def __init__(self) -> None:
        self.recipients: list[str] = []

    def push_to_inbox(self, user_id: str, post: Post) -> None:
        self.recipients.append(user_id)


@dataclass(slots=True)
class FanoutJob:
    post: Post
    recipients: tuple[str, ...]
    attempts: int = 0
    delivered: set[str] = field(default_factory=set)


class QueuedFanout(FanoutPolicy):
    """Decorator over any `FanoutPolicy`: plans delivery synchronously, performs it later."""

    def __init__(self, inner: FanoutPolicy, max_attempts: int = 3) -> None:
        self._inner = inner
        self.max_attempts = max_attempts
        self._queue: deque[FanoutJob] = deque()
        self._outstanding: dict[str, int] = defaultdict(int)  # author -> jobs not yet delivered
        self._store: OrderedInboxStore | None = None
        self.dead_letters: list[FanoutJob] = []
        self.rows_written = 0
        self.duplicate_rows_suppressed = 0
        self.attempts = 0

    # -- write path ---------------------------------------------------------

    def on_publish(self, post: Post, author: User, store: TimelineStore) -> int:
        recorder = _PlanRecorder()
        self._inner.on_publish(post, author, recorder)  # type: ignore[arg-type]
        recipients = tuple(recorder.recipients)
        if not recipients:
            return 0  # celebrity under the hybrid, or nobody follows them: nothing to queue
        assert isinstance(store, OrderedInboxStore), "async fan-out needs the ordered inbox"
        self._store = store
        self._queue.append(FanoutJob(post, recipients))
        self._outstanding[post.author_id] += 1
        return len(recipients)  # true amplification, measured at publish time

    # -- read path ----------------------------------------------------------

    def pull_authors(self, reader: User) -> set[str]:
        """Whatever the wrapped policy pulls, plus every followee with work outstanding. This is
        the backstop: a post the queue has not delivered is still readable from its author
        timeline, so the queue is invisible to readers rather than lossy."""
        return self._inner.pull_authors(reader) | {
            uid for uid in reader.following if self._outstanding[uid]
        }

    # -- worker -------------------------------------------------------------

    @property
    def pending(self) -> int:
        return len(self._queue)

    def drain(
        self,
        *,
        lifo: bool = False,
        should_fail: Callable[[FanoutJob], bool] | None = None,
        max_jobs: int | None = None,
    ) -> int:
        """Run queued jobs. `lifo` is the adversarial schedule a real worker pool can produce;
        `should_fail` injects transient failures deterministically instead of with an RNG."""
        assert self._store is not None
        done = 0
        while self._queue and (max_jobs is None or done < max_jobs):
            job = self._queue.pop() if lifo else self._queue.popleft()
            job.attempts += 1
            self.attempts += 1
            if should_fail is not None and should_fail(job):
                if job.attempts >= self.max_attempts:
                    self.dead_letters.append(job)  # author stays on the pull list
                else:
                    self._queue.append(job)
                continue
            for user_id in job.recipients:
                if user_id in job.delivered:
                    continue
                if self._store.insert_ordered(user_id, job.post):
                    self.rows_written += 1
                else:
                    self.duplicate_rows_suppressed += 1
                job.delivered.add(user_id)
            self._outstanding[job.post.author_id] -= 1
            done += 1
        return done

    def redeliver(self, job: FanoutJob) -> None:
        """Simulate at-least-once: the broker hands back a job whose ack was lost."""
        job.delivered.clear()
        self._queue.append(job)
        self._outstanding[job.post.author_id] += 1

    def replay_dead_letters(self) -> int:
        """Requeue without touching `_outstanding`: a dead letter was never marked delivered, so
        its author has been on the pull list the whole time and must stay counted exactly once."""
        dead, self.dead_letters = self.dead_letters, []
        for job in dead:
            job.attempts = 0
            job.delivered.clear()
            self._queue.append(job)
        return len(dead)


class AsyncFeedService(FeedService):
    """`FeedService` with the ordered inbox store. Subclassed only because the store is built in
    `__init__` and exposed read-only; nothing else about the service changes."""

    def __init__(
        self,
        fanout: QueuedFanout,
        ranking: RankingStrategy | None = None,
        clock: Callable[[], float] | None = None,
        inbox_limit: int = 200,
    ) -> None:
        super().__init__(fanout, ranking, clock or (lambda: 0.0), inbox_limit)
        self._store = OrderedInboxStore(inbox_limit)


def main() -> None:
    clock = FakeClock()
    queue = QueuedFanout(FanoutOnWrite())
    service = AsyncFeedService(queue, ChronologicalRanking(), clock.now)
    metrics = FanoutMetrics()
    service.subscribe(metrics)
    for uid, handle in [("u1", "asha"), ("u2", "bala"), ("u3", "chen")]:
        service.register(uid, handle)
    service.follow("u1", "u2")
    service.follow("u3", "u2")

    # --- publish does not deliver -------------------------------------------
    posts = []
    for i in range(3):
        clock.advance(60.0)
        posts.append(service.publish("u2", f"post {i}"))
    clock.advance(60.0)

    assert service.store.inbox_size("u1") == 0, "publish only enqueued"
    assert queue.pending == 3
    assert metrics.total_writes == 6, metrics.total_writes  # 3 posts x 2 followers, planned
    print(f"3 publishes -> 0 inbox rows, {queue.pending} jobs queued, "
          f"metrics still report {metrics.total_writes} planned writes")

    # --- but the reader sees everything anyway, via the pull backstop --------
    before = [p.post_id for p in service.feed("u1", limit=10)]
    assert before == [p.post_id for p in reversed(posts)], before
    assert queue.pull_authors(service.users["u1"]) == {"u2"}, "backstop covers the pending author"
    print(f"feed with the queue untouched: {before} (all from the pull leg)")

    # --- draining is invisible to readers ------------------------------------
    assert queue.drain() == 3
    after = [p.post_id for p in service.feed("u1", limit=10)]
    assert after == before, (after, before)
    assert service.store.inbox_size("u1") == 3
    assert queue.pull_authors(service.users["u1"]) == set(), "nothing outstanding, nothing pulled"
    assert queue.rows_written == 6
    print(f"after drain: same feed {after}, now served from 3 inbox rows")

    # --- at-least-once: the same job runs twice, the inbox does not grow -----
    replayed = FanoutJob(posts[0], ("u1", "u3"))
    queue.redeliver(replayed)
    queue.drain()
    assert service.store.inbox_size("u1") == 3, "idempotent insert keyed on post id"
    assert queue.duplicate_rows_suppressed == 2, queue.duplicate_rows_suppressed
    assert [p.post_id for p in service.feed("u1", limit=10)] == after
    print(f"redelivered job {posts[0].post_id}: {queue.duplicate_rows_suppressed} duplicate rows "
          "suppressed, inbox still 3")

    # --- ordering: out-of-order delivery into a bounded inbox ----------------
    # The naive path first, so the bug is a number and not a worry.
    naive = TimelineStore(inbox_limit=3)
    small_clock = FakeClock()
    made: list[Post] = []
    for i in range(5):
        small_clock.advance(60.0)
        made.append(Post(100 + i, "b", f"p{i}", posts[0].kind, small_clock.now()))
    for post in reversed(made):  # worker pool happened to finish newest-first
        naive.push_to_inbox("a", post)
    naive_ids = [p.post_id for p in naive.inbox("a", 10)]
    assert naive_ids == [100, 101, 102], naive_ids
    print(f"appendleft + newest-first delivery keeps the OLDEST three: {naive_ids}")

    small_q = QueuedFanout(FanoutOnWrite())
    small = AsyncFeedService(small_q, ChronologicalRanking(), small_clock.now, inbox_limit=3)
    small.register("a", "a")
    small.register("b", "b")
    small.follow("a", "b")
    small_made = []
    for i in range(5):
        small_clock.advance(60.0)
        small_made.append(small.publish("b", f"p{i}"))
    small_q.drain(lifo=True)
    kept = [p.post_id for p in small.store.inbox("a", 10)]
    assert kept == [p.post_id for p in reversed(small_made[2:])], kept
    assert len(kept) == 3
    assert [p.post_id for p in small.feed("a", limit=3)] == kept
    print(f"ordered insert under the same schedule keeps the NEWEST three: {kept}")

    # --- transient failure: retried, and readable the whole time -------------
    clock.advance(60.0)
    flaky = service.publish("u2", "this one's job fails once")
    failed_once = {"n": 0}

    def fail_first(job: FanoutJob) -> bool:
        if job.post.post_id == flaky.post_id and failed_once["n"] == 0:
            failed_once["n"] = 1
            return True
        return False

    queue.drain(should_fail=fail_first)
    assert flaky.post_id in {p.post_id for p in service.feed("u1", limit=10)}
    assert queue.attempts >= 5
    assert service.store.inbox_size("u1") == 4, "the retry succeeded on the second attempt"
    print(f"post {flaky.post_id} failed once, retried, delivered — and was in the feed throughout")

    # --- dead letter: delivery gives up, the post does not disappear ---------
    clock.advance(60.0)
    doomed = service.publish("u2", "this one's job never succeeds")
    queue.drain(should_fail=lambda job: job.post.post_id == doomed.post_id)
    assert queue.pending == 0
    assert len(queue.dead_letters) == 1, queue.dead_letters
    assert queue.dead_letters[0].attempts == queue.max_attempts
    assert service.store.inbox_size("u1") == 4, "nothing was ever written for it"
    dead_feed = [p.post_id for p in service.feed("u1", limit=10)]
    assert doomed.post_id in dead_feed, dead_feed
    assert queue.pull_authors(service.users["u1"]) == {"u2"}, "the author stays on the pull list"
    print(f"dead-lettered after {queue.max_attempts} attempts, 0 inbox rows, still at the top of "
          f"the feed: {dead_feed[:2]}")

    assert queue.replay_dead_letters() == 1
    queue.drain()
    assert service.store.inbox_size("u1") == 5
    assert queue.pull_authors(service.users["u1"]) == set()
    assert [p.post_id for p in service.feed("u1", limit=10)] == dead_feed
    print("operator replayed the dead letter: delivered, pull list empty, feed byte-identical")

    # --- and it composes with the hybrid, which is the policy that matters ---
    hclock = FakeClock()
    hybrid_service = AsyncFeedService(
        QueuedFanout(FanoutOnWrite()), ChronologicalRanking(), hclock.now
    )
    hq = QueuedFanout(HybridFanout(hybrid_service.users, celebrity_threshold=2))
    hybrid_service.set_fanout(hq)
    for uid in ("star", "f1", "f2"):
        hybrid_service.register(uid, uid)
    hybrid_service.follow("f1", "star")
    hybrid_service.follow("f2", "star")
    hclock.advance(60.0)
    star_post = hybrid_service.publish("star", "album out")
    hclock.advance(60.0)
    assert hq.pending == 0, "a celebrity post is never queued because it is never pushed"
    assert hq.pull_authors(hybrid_service.users["f1"]) == {"star"}
    assert [p.post_id for p in hybrid_service.feed("f1")] == [star_post.post_id]
    print("wrapped around HybridFanout: celebrity posts bypass the queue entirely")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
