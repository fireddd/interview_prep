"""Extension 1 (SDE-1) — A coalescing (last-value-per-topic) mailbox.

A `sensors.#` subscriber watching a hundred devices through a 32-slot mailbox does not want the
*newest 32 readings* — it wants the *newest reading from each of 32 devices*. `DropOldest` gives it
the former, and quietly starves every slow-publishing sensor behind a chatty one.

`OverflowPolicy` is already the seam for "the consumer is behind", so a coalescing mailbox is a
policy that, on overflow, looks for a queued message on the *same topic* and replaces it instead of
evicting somebody else's. It composes: the fallback for a genuinely new topic is any other policy,
so `CoalesceByTopic(RejectPublish())` coalesces repeats and pushes real breadth overflow back at
the publisher. Nothing in `Broker`, `Subscription` or the trie changes.

Client contract delta: none. `publish` still returns the number of queues that accepted, `poll`
still returns messages in publish order (the coalesced message is re-appended at the tail, so the
delivered sequence stays strictly FIFO), and the mailbox is still bounded by `max_queue`. Only
*which* messages survive an overflow changes, and choosing that is exactly what an `OverflowPolicy`
is allowed to decide.

One honest wart: `Subscription.offer` bumps `stats.dropped` whenever a policy accepts a message
into a full queue, because the base class assumes acceptance means eviction. Under coalescing the
replaced message is the same topic's own stale value, so `dropped` over-reports staleness as loss.
Fixing that would mean editing the core, which at this tier is the wrong trade.

    python3 problems/pub-sub-system/extension_1_coalescing_mailbox.py
"""
from __future__ import annotations

from collections import deque

from solution import (
    Broker,
    DropOldest,
    FakeClock,
    Message,
    OverflowPolicy,
    QueueOverflowError,
    RejectPublish,
)


class CoalesceByTopic(OverflowPolicy):
    """Last-value-wins per topic: on overflow, replace this topic's stale entry rather than evict.

    Decorator over another policy, which handles the case coalescing cannot: the arriving message
    is for a topic that is not in the queue at all, so there is nothing to collapse and a real
    eviction decision has to be made.
    """

    def __init__(self, fallback: OverflowPolicy | None = None) -> None:
        self._fallback = fallback or DropOldest()

    def on_full(self, queue: deque[Message], message: Message, subscription_id: str) -> bool:
        for index, queued in enumerate(queue):
            if queued.topic == message.topic:
                # Remove and re-append rather than assign in place: the caller is promised
                # publish-order delivery, and the newest value must not inherit an older slot.
                del queue[index]
                queue.append(message)
                return True
        return self._fallback.on_full(queue, message, subscription_id)

    @property
    def name(self) -> str:
        return f"CoalesceByTopic({self._fallback.name})"


def _drain(broker: Broker, subscription: object) -> list[tuple[str, object]]:
    return [(m.topic, m.payload) for m in broker.poll(subscription, max_messages=100)]


def main() -> None:
    clock = FakeClock()
    broker = Broker(clock)

    coalescing = broker.subscribe("sensors.#", max_queue=3, overflow=CoalesceByTopic())
    ring = broker.subscribe("sensors.#", max_queue=3, overflow=DropOldest())

    # Sensor a is chatty, c reports once. Six publishes into two 3-slot mailboxes.
    for topic, reading in [
        ("sensors.a", 1),
        ("sensors.b", 1),
        ("sensors.c", 1),
        ("sensors.a", 2),
        ("sensors.b", 2),
        ("sensors.a", 3),
    ]:
        broker.publish(topic, reading)

    got_coalesced = _drain(broker, coalescing)
    got_ring = _drain(broker, ring)

    # Coalescing keeps exactly one live reading per device, and it is the newest one.
    assert got_coalesced == [("sensors.c", 1), ("sensors.b", 2), ("sensors.a", 3)], got_coalesced
    # DropOldest keeps a stale reading for a and loses device c entirely.
    assert got_ring == [("sensors.a", 2), ("sensors.b", 2), ("sensors.a", 3)], got_ring
    assert "sensors.c" not in {topic for topic, _ in got_ring}
    assert len({topic for topic, _ in got_coalesced}) == 3

    print(f"coalescing mailbox (cap 3, 6 published): {got_coalesced}")
    print(f"DropOldest mailbox (cap 3, 6 published): {got_ring}   <- sensors.c never seen")

    # Delivered order is still publish order of the survivors: c(3rd), b(5th), a(6th).
    assert [payload for _, payload in got_coalesced] == [1, 2, 3]
    print("survivors are still delivered strictly in publish order — no contract delta")

    # The fallback owns everything coalescing cannot answer. With RejectPublish underneath,
    # a repeat of a known topic is absorbed silently and a fourth distinct topic backpressures.
    strict = broker.subscribe("dev.#", max_queue=2, overflow=CoalesceByTopic(RejectPublish()))
    broker.publish("dev.x", 1)
    broker.publish("dev.y", 1)
    assert broker.publish("dev.x", 2) == 1, "a repeat coalesces even though the mailbox is full"
    assert strict.backlog == 2
    try:
        broker.publish("dev.z", 1)
        raise AssertionError("a third distinct topic must reach the fallback and raise")
    except QueueOverflowError as exc:
        print(f"CoalesceByTopic(RejectPublish) absorbed the repeat, backpressured the new topic: {exc}")

    survivors = _drain(broker, strict)
    assert survivors == [("dev.y", 1), ("dev.x", 2)], survivors
    assert strict.overflow.name == "CoalesceByTopic(RejectPublish)"

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
