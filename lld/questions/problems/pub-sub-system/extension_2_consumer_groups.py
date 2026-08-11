"""Extension 2 (Senior) — Consumer groups: N workers share one subscription's stream.

Fan-out and work-sharing are different problems and the README says so: a subscription broadcasts,
a consumer group load-balances. This adds the group without touching the broadcast path. The group
owns exactly one `Subscription` — one queue, so a message can only be popped once and therefore
reaches exactly one member — and layers *per-member leases* on top of the subscription's single
in-flight table, so one worker crashing redelivers only the work it was holding.

The hard parts, and what the assertions below prove:

* **Poll and lease must be one atomic step.** `Subscription.poll` pops under its own lock; if the
  group recorded ownership afterwards there is a window where a message is off the queue and owned
  by nobody, and a concurrent `leave()` would fail to return it. The group lock is held across the
  pop, so lock order is always group -> subscription and never the reverse (a `Subscription` never
  calls back into the group, which is what makes that safe).
* **A lease can be stolen out from under its holder.** `Broker.sweep()` knows nothing about groups:
  when a member's ack deadline lapses the message is requeued and another member can take it. The
  group re-points ownership on every poll and the original holder's late ack is then *rejected*,
  rather than acking a message somebody else is already working on.
* **A member may only ack its own lease.** Without that check, a buggy worker acking a foreign id
  silently cancels another worker's redelivery.

Client contract delta — this is where it is real:
* Callers must stop calling `Broker.poll/ack/nack` on a grouped subscription and go through the
  group; mixing the two corrupts the lease map. The group takes the subscription over.
* `AT_MOST_ONCE` is rejected at construction. In a group a lost message is not "one consumer missed
  a sample", it is "that work item was never done by anybody", so leases are mandatory.
* Ordering weakens. The subscription still enqueues in publish order, but two members consume in
  parallel, so there is **no order guarantee across members** — only "each message to exactly one
  member". Per-key order needs lanes, which is a different extension.

    python3 problems/pub-sub-system/extension_2_consumer_groups.py
"""
from __future__ import annotations

import threading

from solution import (
    Broker,
    BrokerError,
    DeliveryMode,
    DropNewest,
    FakeClock,
    Message,
    Subscription,
)


class GroupError(BrokerError):
    """Raised for a member-protocol violation: unknown member, or acking a foreign lease."""


class ConsumerGroup:
    """A load-balancing view over one at-least-once `Subscription`.

    Composition, not a subclass: the group holds the subscription and mediates every consumer-side
    call. `Subscription` keeps its single queue and single in-flight table exactly as written; all
    the group adds is the message-id -> member-id map that the base class has no concept of.
    """

    def __init__(self, broker: Broker, subscription: Subscription, name: str = "group") -> None:
        if subscription.strategy.mode is not DeliveryMode.AT_LEAST_ONCE:
            raise GroupError(
                "a consumer group needs AT_LEAST_ONCE: a dropped message is unperformed work, "
                "not a missed sample"
            )
        self.name = name
        self._broker = broker
        self._sub = subscription
        self._lock = threading.Lock()
        self._members: set[str] = set()
        self._owner: dict[str, str] = {}
        self._leases: dict[str, set[str]] = {}

    # -- membership ---------------------------------------------------------

    def join(self, member_id: str) -> None:
        with self._lock:
            if member_id in self._members:
                raise GroupError(f"{member_id!r} is already a member of {self.name!r}")
            self._members.add(member_id)
            self._leases[member_id] = set()

    def leave(self, member_id: str) -> int:
        """Member left or crashed. Its leases go back to the queue for somebody else.

        Returns the number of messages handed back. This is the fast path that a sweep would
        otherwise take `ack_timeout` to notice — a clean shutdown should not cost a deadline.
        """
        with self._lock:
            self._require_member(member_id)
            held = sorted(self._leases.pop(member_id))
            self._members.discard(member_id)
            for message_id in held:
                self._owner.pop(message_id, None)
        # nack outside the group lock: it takes the subscription lock, and holding both while
        # calling into the broker's DLQ path is the inversion this design exists to avoid.
        for message_id in held:
            self._broker.nack(self._sub, message_id)
        return len(held)

    # -- consumption --------------------------------------------------------

    def poll(self, member_id: str, max_messages: int = 1) -> list[Message]:
        with self._lock:
            self._require_member(member_id)
            batch = self._broker.poll(self._sub, max_messages)
            for message in batch:
                # A sweep may have requeued this from a stalled member; ownership moves here.
                previous = self._owner.get(message.id)
                if previous is not None and previous in self._leases:
                    self._leases[previous].discard(message.id)
                self._owner[message.id] = member_id
                self._leases[member_id].add(message.id)
            return batch

    def ack(self, member_id: str, message_id: str) -> None:
        with self._lock:
            self._require_member(member_id)
            holder = self._owner.get(message_id)
            if holder != member_id:
                raise GroupError(
                    f"{member_id!r} does not hold {message_id!r} (held by {holder!r}) — either a "
                    f"foreign ack or a lease reassigned after its deadline lapsed"
                )
            self._owner.pop(message_id)
            self._leases[member_id].discard(message_id)
            self._broker.ack(self._sub, message_id)

    def _require_member(self, member_id: str) -> None:
        if member_id not in self._members:
            raise GroupError(f"{member_id!r} is not a member of {self.name!r}")

    # -- introspection ------------------------------------------------------

    def leases(self, member_id: str) -> set[str]:
        with self._lock:
            self._require_member(member_id)
            return set(self._leases[member_id])

    @property
    def members(self) -> set[str]:
        with self._lock:
            return set(self._members)


def main() -> None:
    clock = FakeClock()
    broker = Broker(clock)
    jobs = broker.subscribe(
        "jobs.#", mode=DeliveryMode.AT_LEAST_ONCE, max_queue=64, ack_timeout=5.0, max_attempts=5
    )
    group = ConsumerGroup(broker, jobs, name="renderers")
    for member in ("w1", "w2", "w3"):
        group.join(member)

    for n in range(6):
        broker.publish("jobs.render", n)

    got = {member: group.poll(member, max_messages=2) for member in ("w1", "w2", "w3")}
    payloads = [m.payload for batch in got.values() for m in batch]
    assert sorted(payloads) == [0, 1, 2, 3, 4, 5], payloads
    assert len(payloads) == len(set(payloads)), "a group member must not share work with another"
    assert jobs.backlog == 0
    print(f"6 jobs, 3 members: w1={[m.payload for m in got['w1']]} "
          f"w2={[m.payload for m in got['w2']]} w3={[m.payload for m in got['w3']]} — disjoint")

    # A member may not ack somebody else's lease.
    try:
        group.ack("w1", got["w2"][0].id)
        raise AssertionError("acking a foreign lease must be refused")
    except GroupError as exc:
        print(f"foreign ack refused: {exc}")

    # w1 finishes; w2 crashes holding both of its jobs. They come straight back.
    for message in got["w1"]:
        group.ack("w1", message.id)
    assert group.leases("w1") == set()

    returned = group.leave("w2")
    assert returned == 2, returned
    assert jobs.backlog == 2, jobs.backlog
    assert group.members == {"w1", "w3"}
    recovered = group.poll("w3", max_messages=2)
    assert sorted(m.payload for m in recovered) == sorted(m.payload for m in got["w2"])
    assert all(m.attempt == 2 for m in recovered), [m.attempt for m in recovered]
    print(f"w2 crashed holding 2 jobs -> requeued and re-run by w3 at attempt "
          f"{recovered[0].attempt}; no other member's work was disturbed")

    # w3 stalls silently on one of its originals: no ack, no leave. Only the sweep frees it,
    # and once it does, w3's late ack must lose to the new owner.
    stalled = got["w3"][0]
    for message in recovered:
        group.ack("w3", message.id)
    group.ack("w3", got["w3"][1].id)
    assert group.leases("w3") == {stalled.id}

    group.join("w4")
    clock.advance(6.0)
    assert broker.sweep() == 0, "a retry is due, not a dead letter"
    stolen = group.poll("w4")
    assert stolen[0].id == stalled.id and stolen[0].attempt == 2
    try:
        group.ack("w3", stalled.id)
        raise AssertionError("a stale holder must not ack a reassigned message")
    except GroupError as exc:
        print(f"lease stolen by the sweeper; stale holder rejected: {exc}")
    group.ack("w4", stalled.id)
    assert jobs.in_flight == 0 and jobs.backlog == 0

    # AT_MOST_ONCE is not a group.
    broadcast = broker.subscribe("telemetry.#")
    try:
        ConsumerGroup(broker, broadcast)
        raise AssertionError("at-most-once must be rejected for a group")
    except GroupError as exc:
        print(f"at-most-once refused: {exc}")

    # Contention: many members racing on one stream must still see each message once.
    hot_broker = Broker(FakeClock())
    stream = hot_broker.subscribe(
        "work.#",
        mode=DeliveryMode.AT_LEAST_ONCE,
        max_queue=1000,
        overflow=DropNewest(),
        ack_timeout=1e9,
        max_attempts=5,
    )
    hot = ConsumerGroup(hot_broker, stream, name="pool")
    for n in range(400):
        hot_broker.publish("work.item", n)

    seen: list[int] = []
    seen_lock = threading.Lock()

    def worker(member_id: str) -> None:
        hot.join(member_id)
        while True:
            batch = hot.poll(member_id, max_messages=7)
            if not batch:
                return
            with seen_lock:
                seen.extend(int(m.payload) for m in batch)
            for message in batch:
                hot.ack(member_id, message.id)

    threads = [threading.Thread(target=worker, args=(f"m{i}",)) for i in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(seen) == 400, len(seen)
    assert sorted(seen) == list(range(400)), "every item exactly once, none lost, none doubled"
    assert stream.in_flight == 0 and stream.backlog == 0
    print(f"4 members racing on 400 items: {len(seen)} handled, all distinct, 0 left in flight")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
