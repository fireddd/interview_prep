"""Pub/Sub System — topic-tree routing with wildcards, bounded per-subscriber queues, and acks.

Central abstraction: `Broker.publish(topic, payload)` fans a `Message` out to every `Subscription`
whose compiled filter matches, appending to that subscriber's own bounded queue. Delivery
semantics (at-most-once vs at-least-once with ack deadlines, redelivery and a dead-letter queue)
and overflow behaviour are both interfaces, not if-statements.

Patterns: Strategy (DeliveryStrategy, OverflowPolicy), Observer (fan-out to subscribers),
Composite/trie routing (_TrieNode), injected clock so every redelivery deadline is deterministic.
"""

from __future__ import annotations

import itertools
import threading
import time
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Iterable, Iterator

# ---------------------------------------------------------------------------
# Errors and value objects
# ---------------------------------------------------------------------------


class BrokerError(Exception):
    """Base class for every failure this module raises."""


class InvalidTopicError(BrokerError):
    """Raised for a malformed topic name or subscription filter."""


class UnknownSubscriptionError(BrokerError):
    """Raised when polling or acking against a subscription that has been closed."""


class QueueOverflowError(BrokerError):
    """Raised by RejectPublish when a subscriber's queue is full — backpressure to the publisher."""

    def __init__(self, subscription_id: str, topic: str) -> None:
        super().__init__(f"subscription {subscription_id!r} queue full while publishing to {topic!r}")
        self.subscription_id = subscription_id
        self.topic = topic


class UnackedMessageError(BrokerError):
    """Raised when acking a message id that this subscription is not holding in flight."""


SEGMENT_WILDCARD = "*"  # matches exactly one segment
TAIL_WILDCARD = "#"  # matches one or more trailing segments, only valid as the last segment


@dataclass(frozen=True, slots=True)
class Message:
    """An immutable published record. `attempt` is bumped on redelivery, never mutated in place."""

    id: str
    topic: str
    payload: object
    published_at: float
    attempt: int = 1

    def retried(self) -> Message:
        return Message(self.id, self.topic, self.payload, self.published_at, self.attempt + 1)


@dataclass(frozen=True, slots=True)
class DeadLetter:
    """A message the broker gave up on, plus enough context to debug why."""

    message: Message
    subscription_id: str
    reason: str
    failed_at: float


class DeliveryMode(Enum):
    AT_MOST_ONCE = "at-most-once"
    AT_LEAST_ONCE = "at-least-once"


# ---------------------------------------------------------------------------
# Topic filters and the routing trie
# ---------------------------------------------------------------------------


def _split(topic: str, *, allow_wildcards: bool) -> tuple[str, ...]:
    if not topic or topic.startswith(".") or topic.endswith(".") or ".." in topic:
        raise InvalidTopicError(f"malformed topic {topic!r}")
    segments = tuple(topic.split("."))
    for index, segment in enumerate(segments):
        if segment in (SEGMENT_WILDCARD, TAIL_WILDCARD):
            if not allow_wildcards:
                raise InvalidTopicError(f"wildcard {segment!r} is not allowed when publishing")
            if segment == TAIL_WILDCARD and index != len(segments) - 1:
                raise InvalidTopicError(f"{TAIL_WILDCARD!r} is only valid as the final segment")
    return segments


@dataclass(frozen=True, slots=True)
class TopicFilter:
    """A compiled subscription pattern. `orders.*.created` or `orders.#` or a literal topic.

    Compiling once at subscribe time rather than re-parsing on every publish is the whole point:
    publishes outnumber subscribes by orders of magnitude in any real deployment.
    """

    segments: tuple[str, ...]

    @staticmethod
    def parse(pattern: str) -> TopicFilter:
        return TopicFilter(_split(pattern, allow_wildcards=True))

    def matches(self, topic: str) -> bool:
        """Kept for direct use and for testing the trie against a linear reference implementation."""
        return self._match(self.segments, _split(topic, allow_wildcards=False))

    @staticmethod
    def _match(pattern: tuple[str, ...], topic: tuple[str, ...]) -> bool:
        for index, segment in enumerate(pattern):
            if segment == TAIL_WILDCARD:
                return len(topic) > index
            if index >= len(topic):
                return False
            if segment != SEGMENT_WILDCARD and segment != topic[index]:
                return False
        return len(topic) == len(pattern)

    def __str__(self) -> str:
        return ".".join(self.segments)


class _TrieNode:
    """One segment of the topic tree. Wildcards are ordinary children keyed by `*` and `#`."""

    __slots__ = ("children", "subscriptions")

    def __init__(self) -> None:
        self.children: dict[str, _TrieNode] = {}
        self.subscriptions: set[str] = set()


class SubscriptionIndex:
    """Routing table: topic segments -> subscription ids, with wildcard branches.

    Matching costs O(segments x branches-taken) rather than O(subscriptions), which is what keeps
    publish cheap when ten thousand subscribers share a topic prefix. Not internally locked —
    the broker owns the lock, because insert/remove/match must be atomic with respect to the
    subscription registry it indexes.
    """

    def __init__(self) -> None:
        self._root = _TrieNode()

    def add(self, filter_: TopicFilter, subscription_id: str) -> None:
        node = self._root
        for segment in filter_.segments:
            node = node.children.setdefault(segment, _TrieNode())
        node.subscriptions.add(subscription_id)

    def remove(self, filter_: TopicFilter, subscription_id: str) -> None:
        path: list[tuple[_TrieNode, str]] = []
        node = self._root
        for segment in filter_.segments:
            child = node.children.get(segment)
            if child is None:
                return
            path.append((node, segment))
            node = child
        node.subscriptions.discard(subscription_id)
        # Prune empty branches so an index churned by short-lived subscribers does not leak nodes.
        for parent, segment in reversed(path):
            child = parent.children[segment]
            if child.subscriptions or child.children:
                break
            del parent.children[segment]

    def match(self, topic: str) -> set[str]:
        segments = _split(topic, allow_wildcards=False)
        found: set[str] = set()
        self._walk(self._root, segments, 0, found)
        return found

    def _walk(self, node: _TrieNode, segments: tuple[str, ...], index: int, out: set[str]) -> None:
        tail = node.children.get(TAIL_WILDCARD)
        if tail is not None and index < len(segments):
            out |= tail.subscriptions  # '#' swallows every remaining segment
        if index == len(segments):
            out |= node.subscriptions
            return
        for key in (segments[index], SEGMENT_WILDCARD):
            child = node.children.get(key)
            if child is not None:
                self._walk(child, segments, index + 1, out)


# ---------------------------------------------------------------------------
# Overflow policy — the seam for "what do we do when a subscriber falls behind"
# ---------------------------------------------------------------------------


class OverflowPolicy(ABC):
    """Called with the subscriber's full queue. Return True if the new message was accepted.

    A slow subscriber is the defining failure of pub/sub, and there is no universally right
    answer: metrics want the newest sample, an audit log wants the oldest event, and a command
    stream wants the publisher to feel the backpressure.
    """

    @abstractmethod
    def on_full(self, queue: deque[Message], message: Message, subscription_id: str) -> bool: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class DropOldest(OverflowPolicy):
    """Ring-buffer semantics: keep the freshest window. Right for telemetry and presence."""

    def on_full(self, queue: deque[Message], message: Message, subscription_id: str) -> bool:
        queue.popleft()
        queue.append(message)
        return True


class DropNewest(OverflowPolicy):
    """Keep the backlog intact and shed the arrival. Right when order-from-the-start matters."""

    def on_full(self, queue: deque[Message], message: Message, subscription_id: str) -> bool:
        return False


class RejectPublish(OverflowPolicy):
    """Propagate backpressure to the publisher by raising. Right for command/work queues."""

    def on_full(self, queue: deque[Message], message: Message, subscription_id: str) -> bool:
        raise QueueOverflowError(subscription_id, message.topic)


# ---------------------------------------------------------------------------
# Delivery strategy — at-most-once vs at-least-once
# ---------------------------------------------------------------------------


class DeliveryStrategy(ABC):
    """Decides what happens to a message the instant it leaves the queue toward a consumer."""

    mode: DeliveryMode

    @abstractmethod
    def on_dequeue(self, subscription: Subscription, message: Message, now: float) -> None:
        """Record (or deliberately forget) the message so redelivery can or cannot happen."""

    @property
    def requires_ack(self) -> bool:
        return self.mode is DeliveryMode.AT_LEAST_ONCE


class AtMostOnceDelivery(DeliveryStrategy):
    """Fire and forget. The message is dropped from broker state the moment it is handed over,
    so a consumer that crashes mid-processing loses it. Cheapest, and correct for telemetry."""

    mode = DeliveryMode.AT_MOST_ONCE

    def on_dequeue(self, subscription: Subscription, message: Message, now: float) -> None:
        return None


class AtLeastOnceDelivery(DeliveryStrategy):
    """Hold the message in flight with an ack deadline; redeliver on timeout or nack.

    Duplicates are the price and they are unavoidable — a consumer can process then die before
    acking. Consumers must be idempotent; the broker cannot make them so.
    """

    mode = DeliveryMode.AT_LEAST_ONCE

    def on_dequeue(self, subscription: Subscription, message: Message, now: float) -> None:
        subscription.mark_in_flight(message, now)


# ---------------------------------------------------------------------------
# Subscription — one queue, one lock, one consumer
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class SubscriptionStats:
    enqueued: int = 0
    delivered: int = 0
    acked: int = 0
    redelivered: int = 0
    dropped: int = 0
    dead_lettered: int = 0


class Subscription:
    """A subscriber's mailbox: a bounded FIFO plus, for at-least-once, an in-flight table.

    Each subscription carries its own lock. Publish takes the broker lock only long enough to
    resolve matching ids, then takes each subscriber's lock independently, so one slow consumer's
    critical section never blocks fan-out to the others.
    """

    def __init__(
        self,
        subscription_id: str,
        filter_: TopicFilter,
        strategy: DeliveryStrategy,
        *,
        max_queue: int = 64,
        overflow: OverflowPolicy | None = None,
        ack_timeout: float = 5.0,
        max_attempts: int = 3,
    ) -> None:
        if max_queue <= 0:
            raise BrokerError("max_queue must be positive; an unbounded queue is not a queue")
        self.id = subscription_id
        self.filter = filter_
        self.strategy = strategy
        self.max_queue = max_queue
        self.overflow = overflow or DropOldest()
        self.ack_timeout = ack_timeout
        self.max_attempts = max_attempts
        self.stats = SubscriptionStats()
        self.closed = False
        self._queue: deque[Message] = deque()
        self._in_flight: dict[str, tuple[Message, float]] = {}
        self._lock = threading.Lock()

    # -- producer side ------------------------------------------------------

    def offer(self, message: Message) -> bool:
        """Called by the broker on publish. Returns False if the policy shed the message."""
        with self._lock:
            if self.closed:
                return False
            if len(self._queue) >= self.max_queue:
                accepted = self.overflow.on_full(self._queue, message, self.id)
                if not accepted:
                    self.stats.dropped += 1
                    return False
                self.stats.dropped += 1  # the evicted one still counts as lost
                self.stats.enqueued += 1
                return True
            self._queue.append(message)
            self.stats.enqueued += 1
            return True

    # -- consumer side ------------------------------------------------------

    def poll(self, now: float, max_messages: int = 1) -> list[Message]:
        with self._lock:
            if self.closed:
                raise UnknownSubscriptionError(f"subscription {self.id!r} is closed")
            batch: list[Message] = []
            while self._queue and len(batch) < max_messages:
                message = self._queue.popleft()
                self.strategy.on_dequeue(self, message, now)
                self.stats.delivered += 1
                batch.append(message)
            return batch

    def mark_in_flight(self, message: Message, now: float) -> None:
        """Called from the strategy while the subscription lock is already held."""
        self._in_flight[message.id] = (message, now + self.ack_timeout)

    def ack(self, message_id: str) -> None:
        with self._lock:
            if not self.strategy.requires_ack:
                return  # acking an at-most-once subscription is a harmless no-op
            if self._in_flight.pop(message_id, None) is None:
                raise UnackedMessageError(f"{message_id!r} is not in flight on {self.id!r}")
            self.stats.acked += 1

    def nack(self, message_id: str, now: float) -> list[DeadLetter]:
        """Explicit failure: requeue immediately instead of waiting out the ack deadline."""
        with self._lock:
            entry = self._in_flight.pop(message_id, None)
            if entry is None:
                raise UnackedMessageError(f"{message_id!r} is not in flight on {self.id!r}")
            return self._retry_or_dead_letter(entry[0], now, reason="nacked by consumer")

    def sweep_expired(self, now: float) -> list[DeadLetter]:
        """Ack deadlines are checked lazily by the broker's sweeper, not by a timer per message."""
        with self._lock:
            expired = [msg for msg, deadline in self._in_flight.values() if deadline <= now]
            dead: list[DeadLetter] = []
            for message in expired:
                del self._in_flight[message.id]
                dead.extend(self._retry_or_dead_letter(message, now, reason="ack deadline expired"))
            return dead

    def _retry_or_dead_letter(self, message: Message, now: float, reason: str) -> list[DeadLetter]:
        """Caller holds the lock. Returns dead letters rather than writing them, so the broker
        stays the single owner of the DLQ."""
        if message.attempt >= self.max_attempts:
            self.stats.dead_lettered += 1
            return [DeadLetter(message, self.id, f"{reason} after {message.attempt} attempts", now)]
        retry = message.retried()
        self._queue.appendleft(retry)  # head of line: a retry outranks fresh traffic
        self.stats.redelivered += 1
        return []

    # -- introspection ------------------------------------------------------

    @property
    def backlog(self) -> int:
        with self._lock:
            return len(self._queue)

    @property
    def in_flight(self) -> int:
        with self._lock:
            return len(self._in_flight)

    def close(self) -> None:
        with self._lock:
            self.closed = True
            self._queue.clear()
            self._in_flight.clear()


# ---------------------------------------------------------------------------
# Broker
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class BrokerStats:
    published: int = 0
    fanned_out: int = 0
    shed: int = 0
    dead_lettered: int = 0


class Broker:
    """The registry, the router and the DLQ owner.

    Locking is two-tier on purpose. `_lock` guards the id -> subscription map and the routing
    trie, and is held only for the trie walk. The per-message enqueue then happens under each
    subscription's own lock, outside `_lock`, so a publisher never serialises on a consumer.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._subscriptions: dict[str, Subscription] = {}
        self._index = SubscriptionIndex()
        self._lock = threading.Lock()
        self._ids = itertools.count(1)
        self._message_ids = itertools.count(1)
        self._dlq: list[DeadLetter] = []
        self.stats = BrokerStats()

    # -- subscription lifecycle --------------------------------------------

    def subscribe(
        self,
        pattern: str,
        *,
        mode: DeliveryMode = DeliveryMode.AT_MOST_ONCE,
        max_queue: int = 64,
        overflow: OverflowPolicy | None = None,
        ack_timeout: float = 5.0,
        max_attempts: int = 3,
    ) -> Subscription:
        filter_ = TopicFilter.parse(pattern)
        strategy: DeliveryStrategy = (
            AtLeastOnceDelivery() if mode is DeliveryMode.AT_LEAST_ONCE else AtMostOnceDelivery()
        )
        with self._lock:
            sub_id = f"sub-{next(self._ids)}"
            subscription = Subscription(
                sub_id,
                filter_,
                strategy,
                max_queue=max_queue,
                overflow=overflow,
                ack_timeout=ack_timeout,
                max_attempts=max_attempts,
            )
            self._subscriptions[sub_id] = subscription
            self._index.add(filter_, sub_id)
            return subscription

    def unsubscribe(self, subscription: Subscription) -> None:
        with self._lock:
            if self._subscriptions.pop(subscription.id, None) is None:
                raise UnknownSubscriptionError(subscription.id)
            self._index.remove(subscription.filter, subscription.id)
        subscription.close()

    # -- publish ------------------------------------------------------------

    def publish(self, topic: str, payload: object) -> int:
        """Fan out to every matching subscriber. Returns how many queues accepted the message."""
        now = self._clock()
        with self._lock:
            message_id = f"msg-{next(self._message_ids)}"
            targets = [self._subscriptions[s] for s in self._index.match(topic) if s in self._subscriptions]
            self.stats.published += 1
        message = Message(message_id, topic, payload, now)
        accepted = 0
        for subscription in targets:
            if subscription.offer(message):
                accepted += 1
            else:
                with self._lock:
                    self.stats.shed += 1
        with self._lock:
            self.stats.fanned_out += accepted
        return accepted

    # -- consumer helpers ---------------------------------------------------

    def poll(self, subscription: Subscription, max_messages: int = 1) -> list[Message]:
        return subscription.poll(self._clock(), max_messages)

    def ack(self, subscription: Subscription, message_id: str) -> None:
        subscription.ack(message_id)

    def nack(self, subscription: Subscription, message_id: str) -> None:
        self._absorb(subscription.nack(message_id, self._clock()))

    def sweep(self) -> int:
        """Redeliver everything past its ack deadline; dead-letter what has exhausted attempts.

        A single sweeper beats one timer per in-flight message: the work is proportional to the
        number of in-flight messages, and it happens on a cadence the operator controls.
        """
        now = self._clock()
        with self._lock:
            subscriptions = list(self._subscriptions.values())
        dead: list[DeadLetter] = []
        for subscription in subscriptions:
            dead.extend(subscription.sweep_expired(now))
        self._absorb(dead)
        return len(dead)

    def _absorb(self, dead: Iterable[DeadLetter]) -> None:
        entries = list(dead)
        if not entries:
            return
        with self._lock:
            self._dlq.extend(entries)
            self.stats.dead_lettered += len(entries)

    @property
    def dead_letters(self) -> list[DeadLetter]:
        with self._lock:
            return list(self._dlq)

    def matching(self, topic: str) -> set[str]:
        with self._lock:
            return self._index.match(topic)

    def __iter__(self) -> Iterator[Subscription]:
        with self._lock:
            return iter(list(self._subscriptions.values()))


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


class FakeClock:
    """Ack deadlines are the reason the clock is injected: no sleeps, exact expiry assertions."""

    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def demo() -> None:
    clock = FakeClock()
    broker = Broker(clock)

    # --- 1. wildcard routing ----------------------------------------------
    exact = broker.subscribe("orders.us.created")
    single = broker.subscribe("orders.*.created")
    tail = broker.subscribe("orders.#")
    unrelated = broker.subscribe("payments.#")

    accepted = broker.publish("orders.us.created", {"id": 1})
    assert accepted == 3, accepted
    assert broker.matching("orders.us.created") == {exact.id, single.id, tail.id}
    print(f"published orders.us.created -> {accepted} matching subscribers "
          f"(literal, single-segment '*', tail '#')")

    assert broker.publish("orders.eu.cancelled", {"id": 2}) == 1, "only the '#' filter is that broad"
    assert broker.publish("payments.eu.settled", {"id": 3}) == 1
    assert unrelated.backlog == 1 and single.backlog == 1
    print(f"orders.eu.cancelled matched only 'orders.#'; payments traffic reached "
          f"{unrelated.filter} alone")

    # The trie must agree with the naive matcher on every pattern, or routing is silently wrong.
    for pattern in ("orders.#", "orders.*.created", "orders.us.created", "payments.#"):
        for topic in ("orders.us.created", "orders.eu.cancelled", "payments.eu.settled", "orders.us"):
            expected = TopicFilter.parse(pattern).matches(topic)
            actual = pattern in {str(s.filter) for s in broker if s.id in broker.matching(topic)}
            assert expected == actual, (pattern, topic, expected, actual)
    print("trie routing agrees with the linear reference matcher on all 16 pattern/topic pairs")

    # --- 2. at-most-once: no ack, no redelivery ---------------------------
    fire_and_forget = broker.subscribe("metrics.cpu", mode=DeliveryMode.AT_MOST_ONCE)
    broker.publish("metrics.cpu", 0.91)
    got = broker.poll(fire_and_forget)
    assert len(got) == 1 and fire_and_forget.in_flight == 0
    clock.advance(1000.0)
    assert broker.sweep() == 0 and fire_and_forget.backlog == 0
    print("at-most-once: message handed over and forgotten; 1000s later there is nothing to resend")

    # --- 3. at-least-once: unacked work comes back ------------------------
    worker = broker.subscribe(
        "jobs.#", mode=DeliveryMode.AT_LEAST_ONCE, ack_timeout=5.0, max_attempts=3
    )
    broker.publish("jobs.resize", {"file": "a.png"})
    broker.publish("jobs.encode", {"file": "b.mov"})
    first = broker.poll(worker, max_messages=2)
    assert len(first) == 2 and worker.in_flight == 2
    broker.ack(worker, first[0].id)
    assert worker.in_flight == 1
    print(f"at-least-once: polled 2 jobs, acked {first[0].payload['file']}, "
          f"{worker.in_flight} still in flight")

    clock.advance(6.0)  # the second job's ack deadline lapses
    assert broker.sweep() == 0, "a retry is due, not a dead letter"
    redelivered = broker.poll(worker)
    assert redelivered[0].id == first[1].id and redelivered[0].attempt == 2
    print(f"deadline lapsed: {redelivered[0].payload['file']} redelivered as attempt "
          f"{redelivered[0].attempt}")

    # --- 4. poison message goes to the dead-letter queue ------------------
    clock.advance(6.0)
    broker.sweep()  # attempt 2 expires -> attempt 3 queued
    third = broker.poll(worker)
    assert third[0].attempt == 3
    clock.advance(6.0)
    assert broker.sweep() == 1, "attempt 3 exhausts max_attempts"
    dlq = broker.dead_letters
    assert len(dlq) == 1 and dlq[0].message.attempt == 3 and dlq[0].subscription_id == worker.id
    print(f"poison message dead-lettered after {dlq[0].message.attempt} attempts: {dlq[0].reason}")

    # --- 5. explicit nack short-circuits the deadline ----------------------
    broker.publish("jobs.thumbnail", {"file": "c.gif"})
    handed = broker.poll(worker)
    broker.nack(worker, handed[0].id)
    again = broker.poll(worker)
    assert again[0].attempt == 2, again[0].attempt
    print("nack requeued immediately at attempt 2 rather than waiting out the 5s deadline")

    # --- 6. bounded queues: three answers to one slow consumer ------------
    fast_forget = broker.subscribe("ticks", max_queue=3, overflow=DropOldest())
    keep_backlog = broker.subscribe("ticks", max_queue=3, overflow=DropNewest())
    for value in range(6):
        broker.publish("ticks", value)
    newest = [m.payload for m in broker.poll(fast_forget, max_messages=10)]
    oldest = [m.payload for m in broker.poll(keep_backlog, max_messages=10)]
    assert newest == [3, 4, 5], newest
    assert oldest == [0, 1, 2], oldest
    print(f"bounded queue (size 3, 6 published): DropOldest kept {newest}, DropNewest kept {oldest}")

    strict = broker.subscribe("commands", max_queue=1, overflow=RejectPublish())
    broker.publish("commands", "deploy")
    try:
        broker.publish("commands", "rollback")
        raise AssertionError("RejectPublish should have raised backpressure")
    except QueueOverflowError as exc:
        print(f"RejectPublish pushed backpressure to the publisher: {exc}")
    assert strict.backlog == 1

    # --- 7. unsubscribe removes the route ---------------------------------
    broker.unsubscribe(tail)
    assert tail.id not in broker.matching("orders.eu.cancelled")
    assert broker.publish("orders.eu.cancelled", {"id": 9}) == 0, "no live subscriber left"
    try:
        broker.poll(tail)
        raise AssertionError("polling a closed subscription should raise")
    except UnknownSubscriptionError:
        print("unsubscribe pruned the trie branch and closed the mailbox")

    # --- 8. invalid filters are rejected at subscribe time ----------------
    for bad in ("orders..created", "orders.#.created", ""):
        try:
            TopicFilter.parse(bad)
            raise AssertionError(f"{bad!r} should be rejected")
        except InvalidTopicError:
            pass
    print("malformed filters rejected at parse time: empty, doubled dot, non-terminal '#'")

    # --- 9. concurrent publishers must not lose or duplicate --------------
    concurrent = Broker(FakeClock())
    sink = concurrent.subscribe("evt.#", max_queue=10_000, overflow=DropNewest())
    def publisher(worker_id: int) -> None:
        for n in range(200):
            concurrent.publish(f"evt.w{worker_id}", n)

    threads = [threading.Thread(target=publisher, args=(i,)) for i in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    drained = concurrent.poll(sink, max_messages=10_000)
    assert len(drained) == 1200, len(drained)
    assert len({m.id for m in drained}) == 1200, "message ids must be unique under contention"
    print(f"6 publishers x 200 messages -> {len(drained)} delivered, all ids distinct")

    print(f"broker totals: published={broker.stats.published} fanned_out={broker.stats.fanned_out} "
          f"shed={broker.stats.shed} dead_lettered={broker.stats.dead_lettered}")
    print("all pub/sub invariants hold")


if __name__ == "__main__":
    demo()
