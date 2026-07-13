"""
=============================================================================
PROBLEM 7: Pub-Sub Messaging System — Design Guide
=============================================================================

=============================================================================
REQUIREMENTS
=============================================================================

Functional:
  - Publishers publish messages to topics
  - Subscribers subscribe to topics
  - Messages delivered to all subscribers of that topic
  - Support for message filtering
  - Acknowledge/retry mechanism
  - Message ordering within a topic

Non-Functional:
  - Decoupled publishers and subscribers
  - Scalable to many topics and subscribers
  - At-least-once delivery guarantee

=============================================================================
KEY CLASSES
=============================================================================

  MessageBroker (Facade/Mediator)
    ├── Topic → name, subscribers
    ├── Publisher → publish messages
    ├── Subscriber → receive messages
    ├── Message → id, topic, payload, timestamp
    └── DeliveryStrategy → sync, async, queue-based
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Optional
from collections import defaultdict
import logging
import threading
import time

logger = logging.getLogger("pubsub")


@dataclass(frozen=True)
class Message:
    message_id: str
    topic: str
    payload: Any
    timestamp: datetime = field(default_factory=datetime.now)
    headers: dict = field(default_factory=dict)


class Subscriber(ABC):
    """
    WHY DO WE NEED THIS?
    Decoupling publishers from subscribers is the entire point of pub-sub, and
    this interface is where that decoupling actually lives. The broker must fan a
    message out to "anything that can handle one" — a plain function, a stateful
    consumer, a DB writer — without knowing or importing any of them. One method
    is all it needs. The bool return is doing real work too: it's the ACK, so the
    broker can tell "handled" from "failed" and drive the retry/redelivery the
    at-least-once guarantee above promises — a raw callable gives you nowhere to
    put that signal. FunctionSubscriber below is an Adapter that lets an ordinary
    function satisfy this contract, so callers get both styles for free.
    """

    @abstractmethod
    def on_message(self, message: Message) -> bool:
        """Process message. Return True if acknowledged."""
        pass


class FunctionSubscriber(Subscriber):
    """Wraps a function as a subscriber."""
    def __init__(self, name: str, handler: Callable):
        self.name = name
        self._handler = handler

    def on_message(self, message):
        self._handler(message)
        return True

    def __repr__(self):
        return f"Subscriber({self.name})"


class FilteredSubscriber(Subscriber):
    """Only receives messages matching a filter."""
    def __init__(self, inner: Subscriber, filter_fn: Callable[[Message], bool]):
        self._inner = inner
        self._filter = filter_fn

    def on_message(self, message):
        if self._filter(message):
            return self._inner.on_message(message)
        return True  # filtered out, but acknowledged


class Topic:
    def __init__(self, name: str):
        self.name = name
        self._subscribers: list[Subscriber] = []
        self._message_log: list[Message] = []
        self._lock = threading.Lock()

    def subscribe(self, subscriber: Subscriber):
        with self._lock:
            self._subscribers.append(subscriber)
            logger.debug("topic=%s subscriber=%s subscribed", self.name, subscriber)

    def unsubscribe(self, subscriber: Subscriber):
        with self._lock:
            self._subscribers.remove(subscriber)
            logger.debug("topic=%s subscriber=%s unsubscribed", self.name, subscriber)

    def publish(self, message: Message) -> int:
        """Publish to all subscribers. Returns number of successful deliveries.

        =====================================================================
        DELIVERY SEMANTICS — what the bool ACK actually buys us (be honest)
        =====================================================================
        The requirements promise "at-least-once delivery" and on_message()
        returns a bool ACK — which STRONGLY implies redelivery: a failed/False
        handler should be retried until it succeeds (or lands in a dead-letter
        queue). That retry is NOT implemented here. So it's worth pinning down
        the three standard guarantees and stating exactly which one this code
        gives:

          - AT-MOST-ONCE: fire and forget. Deliver once; if the handler fails,
            drop it. No duplicates ever, but messages CAN be lost.
          - AT-LEAST-ONCE: keep retrying until the consumer ACKs. Never lost,
            but the SAME message can arrive MORE THAN ONCE (a retry after a
            handler that actually succeeded but whose ACK was lost) — so
            consumers must be IDEMPOTENT.
          - EXACTLY-ONCE: the hard one; needs dedup/transactional state on top.

        WHAT THIS CODE ACTUALLY GUARANTEES TODAY: at-MOST-once. Each subscriber
        is called exactly once per publish inside this loop. If on_message
        returns False or raises, we merely DON'T count it (and log the
        exception) — we never retry it. So a False return is observed but has
        NO redelivery consequence. The bool is currently just a delivery TALLY,
        not the ACK/retry signal the requirement implies.

        HOW REDELIVERY-ON-NACK WOULD MAKE IT AT-LEAST-ONCE (design sketch):
          Wrap each subscriber call in a bounded retry:
            for attempt in range(max_retries):
                try:
                    if sub.on_message(message):   # True == ACK
                        break                     # delivered
                except Exception:
                    logger.exception(...)         # treat as NACK
                backoff(attempt)                  # sleep, growing
            else:
                dead_letter.append((sub, message))  # give up -> DLQ
          Key consequences to say out loud: retries mean a handler that
          succeeds but whose ACK we miss will run AGAIN, so consumers must be
          idempotent; and per-subscriber retry state means one slow/broken
          subscriber shouldn't block the others (in a real broker, delivery is
          per-subscriber and async, not this synchronous fan-out loop). We stop
          at the note rather than build the full retry+DLQ+async machinery here.
        """
        with self._lock:
            self._message_log.append(message)
            logger.info("topic=%s message_id=%s publishing to %d subscribers",
                        self.name, message.message_id, len(self._subscribers))
            delivered = 0
            for sub in self._subscribers:
                try:
                    if sub.on_message(message):
                        delivered += 1
                except Exception as e:
                    logger.exception("Delivery failed to %s: %s", sub, e)
            logger.debug("topic=%s message_id=%s delivered=%d/%d",
                         self.name, message.message_id, delivered, len(self._subscribers))
            return delivered

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)


class MessageBroker:
    """Central broker — manages topics and routing."""
    def __init__(self):
        self._topics: dict[str, Topic] = {}
        self._msg_counter = 0
        self._lock = threading.Lock()

    def create_topic(self, name: str) -> Topic:
        if name not in self._topics:
            self._topics[name] = Topic(name)
            logger.info("topic created: %s", name)
        return self._topics[name]

    def get_topic(self, name: str) -> Optional[Topic]:
        return self._topics.get(name)

    def subscribe(self, topic_name: str, subscriber: Subscriber):
        topic = self.create_topic(topic_name)
        topic.subscribe(subscriber)

    def unsubscribe(self, topic_name: str, subscriber: Subscriber):
        topic = self._topics.get(topic_name)
        if topic:
            topic.unsubscribe(subscriber)

    def publish(self, topic_name: str, payload: Any, headers: dict = None) -> Message:
        with self._lock:
            self._msg_counter += 1
            msg = Message(
                message_id=f"MSG-{self._msg_counter:06d}",
                topic=topic_name,
                payload=payload,
                headers=headers or {},
            )
        logger.info("publish topic=%s message_id=%s", topic_name, msg.message_id)
        topic = self.create_topic(topic_name)
        delivered = topic.publish(msg)
        return msg

    def list_topics(self) -> list[str]:
        return list(self._topics.keys())


"""
=============================================================================
DESIGN PATTERNS USED
=============================================================================

  Observer   → Topic/Subscriber (core pattern)
  Mediator   → MessageBroker coordinates between publishers and subscribers
  Decorator  → FilteredSubscriber wraps another subscriber
  Strategy   → Delivery strategy (sync, async, queue)
  Facade     → MessageBroker as single entry point

=============================================================================
EXTENSIONS
=============================================================================
  - Dead letter queue for failed deliveries
  - Message persistence (disk-based log)
  - Consumer groups (only one subscriber per group gets each message)
  - Async delivery with threading/asyncio
  - Message TTL and expiration
  - Replay from offset
"""

if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    broker = MessageBroker()

    print("=== Pub-Sub System ===\n")

    order_sub = FunctionSubscriber("OrderProcessor",
        lambda m: print(f"    📦 Processing order: {m.payload}"))
    email_sub = FunctionSubscriber("EmailService",
        lambda m: print(f"    📧 Email for: {m.payload}"))
    log_sub = FunctionSubscriber("Logger",
        lambda m: print(f"    📝 Log: [{m.topic}] {m.payload}"))

    high_value = FilteredSubscriber(
        FunctionSubscriber("HighValueAlert",
            lambda m: print(f"    🚨 HIGH VALUE: {m.payload}")),
        lambda m: m.payload.get("amount", 0) > 100 if isinstance(m.payload, dict) else False,
    )

    broker.subscribe("orders", order_sub)
    broker.subscribe("orders", email_sub)
    broker.subscribe("orders", log_sub)
    broker.subscribe("orders", high_value)
    broker.subscribe("notifications", email_sub)
    broker.subscribe("notifications", log_sub)

    print("  Publishing to 'orders':")
    broker.publish("orders", {"item": "Laptop", "amount": 999})
    print()
    broker.publish("orders", {"item": "Mouse", "amount": 29})

    print(f"\n  Publishing to 'notifications':")
    broker.publish("notifications", "Server maintenance tonight")

    print(f"\n  Topics: {broker.list_topics()}")
    for name in broker.list_topics():
        t = broker.get_topic(name)
        print(f"    {name}: {t.subscriber_count} subscribers")


# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Observer: the core subscribe/notify mechanic
#   underneath pub-sub
#   https://refactoring.guru/design-patterns/observer
# - Wikipedia -- Publish-subscribe pattern: topic-based decoupling and
#   how it differs from plain Observer
#   https://en.wikipedia.org/wiki/Publish%E2%80%93subscribe_pattern
# =============================================================================
