"""
=============================================================================
Day 02 — Apache Pulsar: broker/storage separation and the 4 subscription modes
=============================================================================

Probed at: Yahoo (its birthplace), StreamNative, Splunk, Tencent, Verizon
Media, Iterable, and anyone comparing "Kafka vs Pulsar" in a design round.

Pulsar is a distributed pub/sub + streaming system whose headline idea is the
SEPARATION of serving from storage: stateless BROKERS handle client traffic,
while a separate cluster (Apache BookKeeper) durably stores the log. That
decoupling is the whole interview — it changes how you scale, rebalance, and
reason about the system versus Kafka's broker-owns-its-disks model.

This file SIMULATES the mechanism in one process. No broker, no BookKeeper, no
network. The point is to make the broker/storage split and — the most-tested
part — the FOUR SUBSCRIPTION MODES' delivery behavior concrete and testable.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
Two clusters, cleanly separated:

    Producers/Consumers
           |
      +----v-----+   stateless: owns NO data, just serves a set of topics.
      |  BROKER  |   Can be killed/added freely; another broker picks up the
      +----+-----+   topic instantly (fast rebalance, no data copy).
           |  writes/reads the log via...
      +----v---------------------------+
      |  BookKeeper (BOOKIES)          |  the storage layer. A topic's log is a
      |  Ledger1  Ledger2  Ledger3 ... |  sequence of LEDGERS; each ledger is
      |  (segments, striped+replicated |  striped across bookies with quorum
      |   across many bookies)         |  writes (ensemble/write-quorum/ack-qorum).
      +--------------------------------+
           |  cold segments offloaded to...
      +----v-----+
      | Tiered   |  S3 / GCS. Old ledgers move to object storage transparently;
      | storage  |  consumers still read them through the broker.
      +----------+

SEGMENT-CENTRIC STORAGE: a topic is NOT tied to one broker's disk. Its log is a
chain of ledgers spread across ALL bookies. So a single topic/partition can
exceed one node's disk, and adding a bookie instantly shares new writes — no
partition-by-partition data rebalance like Kafka needs.

CURSORS: consumption position (Pulsar's "offset") is stored server-side per
SUBSCRIPTION as a managed cursor in BookKeeper, tracking individually-acked
messages (so it can ack out of order and redeliver only the gaps).

MULTI-TENANCY is first-class: the namespace is `tenant/namespace/topic`. Quotas,
auth, retention, and geo-replication are set per tenant/namespace — Pulsar was
built to be one shared cluster for many teams, not one cluster per team.

SUBSCRIPTION MODES (a subscription = a named consumption group on a topic):
  - EXCLUSIVE: only ONE consumer may attach; others error out. Strict single
    reader, strict order.
  - FAILOVER: many consumers attach but only the ACTIVE one gets messages;
    the rest are hot standbys that take over in order if the active one dies.
    Ordered, with HA.
  - SHARED (round-robin): messages are fan-outed across all consumers for
    throughput. NO ordering guarantee, no per-key affinity — a work queue.
  - KEY_SHARED: like shared, but all messages of the same KEY always go to the
    same consumer, so you get per-key ordering AND horizontal scale.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- You want ONE platform for both queuing (work-queue, per-message ack) AND
  streaming (replay, retention) — Pulsar's shared+key_shared cover queue
  semantics that Kafka lacks natively.
- Heavy MULTI-TENANCY: many teams/apps on one cluster with isolation, quotas,
  and per-namespace policies.
- You need to scale STORAGE and SERVING independently, or a single topic bigger
  than one node's disk, or very fast broker failover with no data movement.
- Built-in GEO-REPLICATION across regions per namespace.
- Millions of topics (Pulsar handles many lightweight topics better than Kafka).
- Tiered storage: keep infinite history cheaply in S3 while serving hot data.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT  (be honest — this is tested)
-----------------------------------------------------------------------------
- Your org already runs Kafka and the ECOSYSTEM matters (Kafka Connect, Kafka
  Streams, ksqlDB, Debezium, the huge tooling/hiring pool). USE INSTEAD: Kafka
  (Day 01). Pulsar's ecosystem and community are smaller.
- You want the SIMPLEST possible operational footprint. Pulsar is TWO systems
  to run (brokers + BookKeeper, plus metadata in ZooKeeper/etcd) — more moving
  parts. USE INSTEAD: Kafka (KRaft removed its ZooKeeper), or a managed queue.
- Small scale / a basic task queue. USE INSTEAD: RabbitMQ or SQS (Day 03/04) —
  a full Pulsar cluster is overkill.
- Pure request/response or ultra-low-latency RPC. USE INSTEAD: gRPC/HTTP.
- You need a mature managed offering everywhere. Kafka's managed market (MSK,
  Confluent Cloud) is broader; Pulsar managed options are fewer.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- BACKLOG per subscription (the Pulsar analogue of Kafka consumer lag): number
  of un-acked messages a subscription is behind. Rising backlog = consumers not
  keeping up. This is the primary freshness alert. (`pulsar_subscription_back_log`)
- BOOKIE health: journal & ledger disk usage and write-latency. BookKeeper is
  the durability layer; a slow/full bookie stalls writes. Watch bookie ensemble
  changes and under-replicated ledgers.
- Broker CPU / topic-ownership churn: brokers are stateless, so watch for
  load-balancer thrash (topics bouncing between brokers) and per-broker msg
  rate/throughput imbalance.
- Publish latency p99 and end-to-end (publish->ack) latency.
- Storage-size vs retention/quota per namespace; tiered-offload lag (is cold
  data actually moving to S3?).
- ZooKeeper/metadata store health (leader, request latency) — the control plane.
- Deduplication and message-expiry (TTL) rates per namespace.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Pulsar vs Kafka — the one-sentence difference?"
A: Kafka couples serving and storage on the broker's own disks; Pulsar splits
   them (stateless brokers + BookKeeper), which buys fast failover, independent
   scaling, and topics bigger than one node — at the cost of a second system to
   run and a smaller ecosystem.

Q: "Explain the four subscription modes."
A: Exclusive = one consumer, strict order. Failover = active + ordered standbys
   (HA, ordered). Shared = round-robin fan-out, no order (work queue).
   Key_Shared = shared but same key -> same consumer (per-key order + scale).

Q: "How do I get a work queue AND per-key ordering?"
A: Key_Shared — that's the mode Kafka has no direct native equivalent of; in
   Kafka you'd emulate it with partitions-by-key.

Q: "Why can a Pulsar topic outgrow a node when a Kafka partition can't?"
A: The topic's log is a chain of ledgers striped across ALL bookies, not pinned
   to one broker's disk. Segment-centric storage.

Q: "Where does Pulsar keep the consumption position?"
A: Server-side, as a managed CURSOR per subscription in BookKeeper, tracking
   individual acks — so it can ack out of order and redeliver only gaps
   (unlike a single Kafka offset high-water mark).

Q: "When would you NOT pick Pulsar?"
A: When Kafka's ecosystem/tooling/hiring or a simpler two-fewer-systems ops
   story matters more than independent scaling and multi-tenancy.

=============================================================================
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


# =============================================================================
# IN-PROCESS SIMULATION  (a model, NOT real Pulsar / BookKeeper)
# =============================================================================
# A topic's log lives in a BookKeeperStore (a list of ledgers = segments), fully
# decoupled from the Broker that serves it. Subscriptions dispatch messages to
# consumers according to the four subscription modes. No network, no real disk.


@dataclass
class Message:
    value: Any
    key: Optional[str] = None
    entry_id: int = -1  # position in the ledger chain (Pulsar's message id)


class BookKeeperStore:
    """The STORAGE layer, separate from any broker. A topic's log is a chain of
    ledgers (segments). We model a ledger as a list and the chain as a list of
    ledgers so that "rolling to a new ledger" and "offloading old ledgers" are
    explicit — the segment-centric idea."""

    def __init__(self, entries_per_ledger: int = 4):
        self.entries_per_ledger = entries_per_ledger
        self.ledgers: list[list[Message]] = [[]]  # start with one open ledger
        self.offloaded: list[int] = []            # ledger indices moved to tier-2
        self._count = 0

    def append(self, msg: Message) -> int:
        """Append to the current ledger, rolling to a new ledger when full.
        Returns a global entry_id across the whole ledger chain."""
        if len(self.ledgers[-1]) >= self.entries_per_ledger:
            self.ledgers.append([])  # roll to a new ledger (segment)
        msg.entry_id = self._count
        self.ledgers[-1].append(msg)
        self._count += 1
        return msg.entry_id

    def read(self, entry_id: int) -> Optional[Message]:
        if 0 <= entry_id < self._count:
            # Flatten-locate; fine for a model. Real BK indexes by (ledger,entry).
            running = 0
            for ledger in self.ledgers:
                if entry_id < running + len(ledger):
                    return ledger[entry_id - running]
                running += len(ledger)
        return None

    def total_entries(self) -> int:
        return self._count

    def offload_closed_ledgers(self) -> int:
        """TIERED STORAGE: move every CLOSED (non-last) ledger to cold storage.
        Returns how many ledgers were offloaded this call. Consumers can still
        read them (the broker fetches from tier-2 transparently)."""
        moved = 0
        for i in range(len(self.ledgers) - 1):  # never offload the open ledger
            if i not in self.offloaded and self.ledgers[i]:
                self.offloaded.append(i)
                moved += 1
        return moved


class SubscriptionMode(Enum):
    EXCLUSIVE = "exclusive"
    FAILOVER = "failover"
    SHARED = "shared"
    KEY_SHARED = "key_shared"


class Subscription:
    """A named consumption group on a topic. Its dispatch behavior depends on the
    mode. `cursor` is the count of individually-acked messages (a simplification
    of BookKeeper's managed cursor)."""

    def __init__(self, name: str, mode: SubscriptionMode):
        self.name = name
        self.mode = mode
        self.consumers: list[str] = []
        self.cursor = 0
        self._rr = 0  # round-robin pointer for SHARED

    def add_consumer(self, consumer_id: str) -> None:
        if self.mode == SubscriptionMode.EXCLUSIVE and self.consumers:
            raise RuntimeError(
                f"exclusive subscription {self.name!r} already has a consumer")
        self.consumers.append(consumer_id)

    def dispatch(self, msg: Message) -> Optional[str]:
        """Return the consumer_id this message is delivered to (or None if no
        consumer). Encodes the four modes' delivery rules."""
        if not self.consumers:
            return None
        if self.mode in (SubscriptionMode.EXCLUSIVE, SubscriptionMode.FAILOVER):
            # Exclusive: the one consumer. Failover: the ACTIVE (first) consumer;
            # the rest are ordered hot standbys.
            return self.consumers[0]
        if self.mode == SubscriptionMode.SHARED:
            # Round-robin fan-out; no ordering guarantee.
            c = self.consumers[self._rr % len(self.consumers)]
            self._rr += 1
            return c
        if self.mode == SubscriptionMode.KEY_SHARED:
            # Same key -> same consumer (stable hash), so per-key order holds
            # while still scaling across consumers.
            key = msg.key if msg.key is not None else ""
            h = int.from_bytes(hashlib.sha1(key.encode()).digest()[:8], "big")
            return self.consumers[h % len(self.consumers)]
        raise AssertionError(self.mode)

    def failover(self) -> Optional[str]:
        """FAILOVER mode: the active consumer died; the next standby takes over
        IN ORDER. Returns the new active consumer."""
        if self.mode != SubscriptionMode.FAILOVER:
            raise RuntimeError("failover only applies to FAILOVER subscriptions")
        if self.consumers:
            self.consumers.pop(0)
        return self.consumers[0] if self.consumers else None


class Broker:
    """The stateless SERVING layer. Owns no data — it reads/writes the topic's
    log in the BookKeeperStore and dispatches to subscriptions. A different
    broker could serve the same topic by pointing at the same store."""

    def __init__(self, store: BookKeeperStore):
        self.store = store
        self.subscriptions: dict[str, Subscription] = {}

    def subscribe(self, name: str, mode: SubscriptionMode) -> Subscription:
        sub = self.subscriptions.setdefault(name, Subscription(name, mode))
        if sub.mode != mode:
            raise RuntimeError(f"subscription {name!r} already exists as {sub.mode}")
        return sub

    def publish(self, value: Any, key: Optional[str] = None) -> int:
        return self.store.append(Message(value, key))

    def deliver_all(self, sub_name: str) -> list[tuple[Any, Optional[str]]]:
        """Deliver every stored message through a subscription's dispatch rule.
        Returns [(value, delivered_to_consumer), ...] in log order."""
        sub = self.subscriptions[sub_name]
        out = []
        for entry_id in range(self.store.total_entries()):
            msg = self.store.read(entry_id)
            out.append((msg.value, sub.dispatch(msg)))
        return out


# --- Importable, deterministic helper (unit-testable) -----------------------

def group_delivery_by_consumer(
    deliveries: list[tuple[Any, Optional[str]]]
) -> dict[str, list[Any]]:
    """Invert a delivery list into {consumer_id: [values...]}. Lets a test assert
    fan-out (shared) vs single-owner (exclusive/failover) vs per-key affinity
    (key_shared). Pure function -> easy to test."""
    by: dict[str, list[Any]] = {}
    for value, consumer in deliveries:
        if consumer is None:
            continue
        by.setdefault(consumer, []).append(value)
    return by


# =============================================================================
# DEMOS
# =============================================================================

def demo_broker_storage_separation() -> None:
    store = BookKeeperStore(entries_per_ledger=4)
    broker = Broker(store)
    for i in range(10):
        broker.publish(f"m{i}", key=f"k{i}")
    # 10 entries, 4 per ledger -> 3 ledgers (segment-centric log).
    assert len(store.ledgers) == 3, f"expected 3 ledgers, got {len(store.ledgers)}"
    assert store.total_entries() == 10
    print(f"[ok] topic log spread across {len(store.ledgers)} ledgers (segments), "
          f"not pinned to one broker disk")

    # A brand-new broker can serve the SAME topic by pointing at the same store
    # (stateless brokers => fast failover, no data copy).
    broker2 = Broker(store)
    assert broker2.store.total_entries() == 10
    print("[ok] a second stateless broker serves the same store (no data moved)")


def demo_tiered_storage() -> None:
    store = BookKeeperStore(entries_per_ledger=3)
    broker = Broker(store)
    for i in range(9):  # 3 full ledgers + start of a 4th? 9/3 = exactly 3 ledgers
        broker.publish(f"e{i}")
    # 9 entries / 3 per ledger. Append rolls BEFORE writing when full, so we get
    # ledgers of sizes [3,3,3] across 3 ledgers; the last is "open".
    moved = store.offload_closed_ledgers()
    assert moved >= 1, "closed ledgers should offload to tiered storage"
    # The open (last) ledger is never offloaded.
    assert (len(store.ledgers) - 1) not in store.offloaded
    # Cold data is still readable through the broker.
    assert store.read(0).value == "e0"
    print(f"[ok] tiered storage offloaded {moved} closed ledger(s) to S3-like tier; "
          f"cold entries still readable")


def demo_exclusive_and_failover() -> None:
    store = BookKeeperStore()
    broker = Broker(store)
    for i in range(4):
        broker.publish(f"x{i}")

    ex = broker.subscribe("sub-ex", SubscriptionMode.EXCLUSIVE)
    ex.add_consumer("c1")
    try:
        ex.add_consumer("c2")  # exclusive: second consumer rejected
        raise AssertionError("exclusive must reject a second consumer")
    except RuntimeError:
        pass
    got = group_delivery_by_consumer(broker.deliver_all("sub-ex"))
    assert list(got.keys()) == ["c1"] and got["c1"] == ["x0", "x1", "x2", "x3"]
    print("[ok] EXCLUSIVE: single consumer, strict order")

    fo = broker.subscribe("sub-fo", SubscriptionMode.FAILOVER)
    for c in ("a", "b", "c"):
        fo.add_consumer(c)
    got = group_delivery_by_consumer(broker.deliver_all("sub-fo"))
    assert set(got.keys()) == {"a"}, "failover delivers only to the ACTIVE consumer"
    new_active = fo.failover()  # active 'a' dies
    assert new_active == "b", "standby takes over IN ORDER"
    got2 = group_delivery_by_consumer(broker.deliver_all("sub-fo"))
    assert set(got2.keys()) == {"b"}
    print("[ok] FAILOVER: active consumer gets all; ordered standby takes over on death")


def demo_shared_and_key_shared() -> None:
    store = BookKeeperStore()
    broker = Broker(store)
    # SHARED: round-robin fan-out, no ordering/affinity.
    sh = broker.subscribe("sub-sh", SubscriptionMode.SHARED)
    for c in ("w1", "w2", "w3"):
        sh.add_consumer(c)
    for i in range(6):
        broker.publish(f"job{i}", key=f"user{i % 2}")
    got = group_delivery_by_consumer(broker.deliver_all("sub-sh"))
    assert set(got.keys()) == {"w1", "w2", "w3"}, "shared fans out to all consumers"
    assert all(len(v) == 2 for v in got.values()), "6 msgs / 3 workers = 2 each"
    print(f"[ok] SHARED: round-robin fan-out across workers -> {'/'.join(got.keys())}, "
          f"no key affinity")

    # KEY_SHARED: same key -> same consumer (per-key order + horizontal scale).
    store2 = BookKeeperStore()
    broker2 = Broker(store2)
    ks = broker2.subscribe("sub-ks", SubscriptionMode.KEY_SHARED)
    for c in ("ws1", "ws2", "ws3"):
        ks.add_consumer(c)
    for i in range(9):
        broker2.publish(f"evt{i}", key=f"acct-{i % 3}")  # 3 distinct keys
    deliveries = broker2.deliver_all("sub-ks")
    # Every message of a given key must go to exactly one consumer.
    owner_of_key: dict[str, str] = {}
    for (value, consumer), entry_id in zip(deliveries, range(len(deliveries))):
        msg = store2.read(entry_id)
        prev = owner_of_key.setdefault(msg.key, consumer)
        assert prev == consumer, f"key {msg.key} split across consumers!"
    print(f"[ok] KEY_SHARED: each key pinned to one consumer -> per-key order kept "
          f"while scaling ({owner_of_key})")


# =============================================================================
# HOW THE REAL SYSTEM DIFFERS
# =============================================================================
# - Real BookKeeper stripes each ledger across an ENSEMBLE of bookies with
#   write-quorum/ack-quorum for durability and low tail latency; here a ledger is
#   just a Python list and there is no replication/quorum.
# - Brokers are truly stateless and coordinate topic ownership via a metadata
#   store (ZooKeeper/etcd) and a load manager; our Broker just holds a reference
#   to the store. Failover, load-shedding, and bundle assignment are not modeled.
# - Cursors are managed cursors persisted in BookKeeper with individual-ack
#   tracking (out-of-order ack, negative ack, redelivery of gaps); we model a
#   cursor as a simple counter and don't track per-message acks.
# - Tiered offload is an async background job to S3/GCS with its own read path;
#   we offload synchronously and keep the data in memory.
# - Real subscription dispatch handles flow control, unacked-message limits,
#   redelivery, and (for key_shared) consistent-hashing ranges that reshuffle on
#   consumer join/leave; our dispatch is a pure function of the current consumers.


def main() -> None:
    print("=== Day 02: Pulsar — broker/storage split + subscription modes ===\n")
    demo_broker_storage_separation()
    demo_tiered_storage()
    demo_exclusive_and_failover()
    demo_shared_and_key_shared()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Pulsar's headline is SEPARATION of serving (stateless brokers) from storage
#   (BookKeeper). That buys fast broker failover with no data copy, independent
#   scaling, and topics bigger than one node — vs Kafka's broker-owns-its-disks.
# - Storage is SEGMENT-CENTRIC: a topic's log is a chain of ledgers striped
#   across all bookies, so a single topic isn't capped by one node's disk.
# - The FOUR SUBSCRIPTION MODES are the most-tested detail: exclusive (one
#   consumer, order), failover (active + ordered standbys, HA), shared
#   (round-robin work queue, no order), key_shared (same key -> same consumer:
#   per-key order AND scale — the mode Kafka has no direct native equivalent for).
# - Consumption position is a server-side managed CURSOR per subscription with
#   individual acks; multi-tenancy (tenant/namespace/topic), geo-replication,
#   and tiered storage are first-class.
# - MONITOR subscription backlog (the lag analogue), bookie disk/latency,
#   broker topic-ownership churn, and metadata-store health.
# - Choose Pulsar for multi-tenancy, independent scaling, and unified
#   queue+stream semantics; stay on Kafka when its ecosystem/tooling/ops
#   simplicity outweigh those.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Pulsar docs, "Architecture Overview" — the broker/BookKeeper split,
#   stateless brokers, and segment-centric (ledger) storage —
#   https://pulsar.apache.org/docs/concepts-architecture-overview/
# - Pulsar docs, "Messaging" — the four subscription modes (exclusive,
#   failover, shared, key_shared) and cursor-based acknowledgement —
#   https://pulsar.apache.org/docs/concepts-messaging/
# - Apache BookKeeper docs, "Concepts" — ledgers, ensembles, and
#   write/ack quorums: the durable log Pulsar decouples storage onto —
#   https://bookkeeper.apache.org/docs/getting-started/concepts/
# =============================================================================
