"""
Phase 5, Problem 7: Pub-Sub Messaging System
Key Patterns: Observer, Mediator, Command

Design a publish-subscribe system that:
- Publishers publish messages to topics
- Subscribers subscribe to topics
- Message broker mediates between publishers and subscribers
- Supports message filtering and replay
"""

# ============================================================================
# SOLUTION
# ============================================================================
from dataclasses import dataclass, field
from datetime import datetime
from collections import defaultdict, deque
from typing import Protocol, Callable


@dataclass
class Message:
    topic: str
    payload: dict
    timestamp: datetime = field(default_factory=datetime.now)
    message_id: str = ""

    def __post_init__(self):
        if not self.message_id:
            self.message_id = f"msg-{id(self)}"


class Subscriber(Protocol):
    def on_message(self, message: Message) -> None:
        ...


class PrintSubscriber:
    def __init__(self, name):
        self._name = name
        self.received = []

    def on_message(self, message):
        self.received.append(message)
        print(f"  [{self._name}] Received on '{message.topic}': {message.payload}")


class FilteredSubscriber:
    def __init__(self, name, filter_fn):
        self._name = name
        self._filter = filter_fn
        self.received = []

    def on_message(self, message):
        if self._filter(message):
            self.received.append(message)
            print(f"  [{self._name}] Filtered match on '{message.topic}': {message.payload}")


class MessageBroker:
    def __init__(self, max_history=100):
        self._subscriptions = defaultdict(list)
        self._history = defaultdict(lambda: deque(maxlen=max_history))
        self._message_count = 0

    def subscribe(self, topic, subscriber):
        self._subscriptions[topic].append(subscriber)

    def unsubscribe(self, topic, subscriber):
        self._subscriptions[topic].remove(subscriber)

    def publish(self, topic, payload):
        self._message_count += 1
        message = Message(
            topic=topic,
            payload=payload,
            message_id=f"msg-{self._message_count:06d}",
        )
        self._history[topic].append(message)

        for subscriber in self._subscriptions.get(topic, []):
            subscriber.on_message(message)

        for subscriber in self._subscriptions.get("*", []):
            subscriber.on_message(message)

        return message

    def replay(self, topic, subscriber, count=None):
        messages = list(self._history.get(topic, []))
        if count:
            messages = messages[-count:]
        for msg in messages:
            subscriber.on_message(msg)

    def topic_stats(self):
        return {topic: len(msgs) for topic, msgs in self._history.items()}


def _verify():
    """Self-verifying asserts of pub-sub broker behavior vs spec."""
    broker = MessageBroker(max_history=100)
    orders = PrintSubscriber("orders")
    star = PrintSubscriber("star")
    urgent = FilteredSubscriber("urgent", lambda m: m.payload.get("priority") == "high")

    broker.subscribe("orders", orders)
    broker.subscribe("*", star)          # wildcard sees every topic
    broker.subscribe("alerts", urgent)

    m1 = broker.publish("orders", {"id": 1})
    broker.publish("orders", {"id": 2})
    broker.publish("alerts", {"priority": "low"})
    broker.publish("alerts", {"priority": "high"})

    # Topic-scoped delivery: orders subscriber got only the 2 order messages.
    assert len(orders.received) == 2
    assert [msg.payload["id"] for msg in orders.received] == [1, 2]

    # Wildcard subscriber received all 4 messages.
    assert len(star.received) == 4

    # Filtered subscriber only kept the high-priority alert.
    assert len(urgent.received) == 1
    assert urgent.received[0].payload["priority"] == "high"

    # Messages carry unique ids and correct topic.
    assert m1.topic == "orders"
    assert m1.message_id == "msg-000001"

    # Unsubscribe stops further delivery.
    broker.unsubscribe("orders", orders)
    broker.publish("orders", {"id": 3})
    assert len(orders.received) == 2  # unchanged

    # Replay of last N history messages for a topic (3 orders published total).
    replay_sub = PrintSubscriber("replay")
    broker.replay("orders", replay_sub, count=2)
    assert [msg.payload["id"] for msg in replay_sub.received] == [2, 3]

    # Topic stats count messages retained in history per topic.
    stats = broker.topic_stats()
    assert stats["orders"] == 3
    assert stats["alerts"] == 2


if __name__ == "__main__":
    print("=== Pub-Sub System ===\n")
    broker = MessageBroker()

    order_sub = PrintSubscriber("OrderService")
    email_sub = PrintSubscriber("EmailService")
    analytics = PrintSubscriber("Analytics")
    urgent_sub = FilteredSubscriber("UrgentAlerts", lambda m: m.payload.get("priority") == "high")

    broker.subscribe("orders", order_sub)
    broker.subscribe("orders", email_sub)
    broker.subscribe("*", analytics)
    broker.subscribe("alerts", urgent_sub)

    print("Publishing messages:")
    broker.publish("orders", {"order_id": "ORD-001", "item": "Laptop", "amount": 999.99})
    broker.publish("orders", {"order_id": "ORD-002", "item": "Mouse", "amount": 29.99})
    broker.publish("alerts", {"message": "Low stock", "priority": "low"})
    broker.publish("alerts", {"message": "Server down!", "priority": "high"})

    print(f"\nAnalytics received {len(analytics.received)} messages (subscribed to *)")
    print(f"UrgentAlerts received {len(urgent_sub.received)} messages (filtered)")

    print("\nReplaying last 2 order messages:")
    replay_sub = PrintSubscriber("ReplayViewer")
    broker.replay("orders", replay_sub, count=2)

    print(f"\nTopic stats: {broker.topic_stats()}")

    _verify()
    print("[OK] exercise_day_41.py verification passed")
