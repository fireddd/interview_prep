"""
Exercise — Day 02: Apache Pulsar (broker/storage split, subscription modes)

Probed at: Yahoo, StreamNative, Splunk, Tencent.

(a) A 5-question quiz including a "when would you NOT use Pulsar / what would you
monitor" question, then (b) extend the subscription-dispatch simulation to add
KEY_SHARED dispatch and a backlog calculation.

In-process MODEL only — no real broker/BookKeeper. Deterministic, stdlib only.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What is Pulsar's headline architectural difference from Kafka, and name the
    two clusters involved.
Q2. Name the four subscription modes and, in one phrase each, their delivery
    behavior.
Q3. Which mode gives you BOTH per-key ordering AND horizontal scale, and how?
Q4. Why can a single Pulsar topic exceed one node's disk when a Kafka partition
    cannot?
Q5. (WHEN-NOT / MONITOR) Give two reasons you'd choose Kafka over Pulsar, and
    name the Pulsar metric that is the analogue of Kafka consumer lag.

--- ANSWERS ---
A1. Pulsar SEPARATES serving from storage: stateless BROKERS handle client
    traffic; a separate BookKeeper cluster (bookies) durably stores the log.
    Kafka couples both on the broker's own disks.
A2. EXCLUSIVE = one consumer only, strict order. FAILOVER = active consumer gets
    all, ordered standbys take over on death (HA). SHARED = round-robin fan-out,
    no ordering (work queue). KEY_SHARED = shared but same key -> same consumer.
A3. KEY_SHARED: it hashes each message's key to a consumer, so all messages of a
    key go to one consumer (order preserved per key) while different keys spread
    across consumers (scale).
A4. A Pulsar topic's log is a chain of LEDGERS (segments) striped across ALL
    bookies, not pinned to one broker's disk — segment-centric storage. A Kafka
    partition lives on its leader broker's disks, so it's capped by that node.
A5. Choose Kafka when its ECOSYSTEM/tooling/hiring pool matters (Connect,
    Streams, ksqlDB, Debezium) or when you want FEWER moving parts (Pulsar is
    brokers + BookKeeper + metadata store). The lag analogue is the subscription
    BACKLOG (un-acked message count per subscription).

=============================================================================
HANDS-ON TASK
=============================================================================
The reference simulation dispatches messages to consumers per subscription mode
but leaves two pieces for you:

  1. dispatch_key_shared(consumers, key) -> consumer_id
        Deterministically map a key to one consumer (stable hash % len). Same
        key -> same consumer; None/empty consumers -> return None.

  2. subscription_backlog(total_published, acked) -> int
        The Pulsar backlog for a subscription = published messages not yet
        acked. Never negative.

Fill in the stubs; tests() must pass and the file must exit 0.
"""

from __future__ import annotations

import hashlib
from typing import Optional


# =============================================================================
# PROVIDED SIMULATION (a model, not real Pulsar) — do not edit
# =============================================================================

def dispatch_shared(consumers: list[str], rr_counter: int) -> Optional[str]:
    """SHARED: round-robin fan-out (no key affinity)."""
    if not consumers:
        return None
    return consumers[rr_counter % len(consumers)]


def dispatch_exclusive_or_failover(consumers: list[str]) -> Optional[str]:
    """EXCLUSIVE/FAILOVER: the active (first) consumer gets everything."""
    return consumers[0] if consumers else None


# =============================================================================
# YOUR IMPLEMENTATION (fill in the stubs)
# =============================================================================

def dispatch_key_shared(consumers: list[str], key: str) -> Optional[str]:
    """KEY_SHARED: same key -> same consumer via a STABLE hash. Empty -> None."""
    # TODO(you): stable-hash the key and pick consumers[h % len].
    raise NotImplementedError


def subscription_backlog(total_published: int, acked: int) -> int:
    """Backlog = published - acked, clamped to >= 0."""
    # TODO(you)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek)
# =============================================================================

def _ref_dispatch_key_shared(consumers: list[str], key: str) -> Optional[str]:
    if not consumers:
        return None
    h = int.from_bytes(hashlib.sha1(key.encode()).digest()[:8], "big")
    return consumers[h % len(consumers)]


def _ref_subscription_backlog(total_published: int, acked: int) -> int:
    return max(0, total_published - acked)


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    try:
        _ks = dispatch_key_shared
        _bl = subscription_backlog
        _ks(["a"], "k")
        _bl(1, 0)
    except NotImplementedError:
        _ks = _ref_dispatch_key_shared
        _bl = _ref_subscription_backlog

    consumers = ["c1", "c2", "c3"]

    # KEY_SHARED: same key -> same consumer (stable), keys spread across consumers.
    assert _ks(consumers, "acct-1") == _ks(consumers, "acct-1"), "stable per key"
    owners = {_ks(consumers, f"acct-{i}") for i in range(30)}
    assert owners <= set(consumers)
    assert len(owners) > 1, "different keys should spread across consumers"
    assert _ks([], "x") is None

    # Every message of a given key must go to exactly one consumer.
    seen: dict[str, str] = {}
    for i in range(60):
        key = f"user-{i % 4}"
        c = _ks(consumers, key)
        assert seen.setdefault(key, c) == c, "a key must not split across consumers"

    # SHARED fan-out uses all consumers over time.
    got = {dispatch_shared(consumers, i) for i in range(6)}
    assert got == set(consumers)

    # EXCLUSIVE/FAILOVER -> active (first) consumer.
    assert dispatch_exclusive_or_failover(consumers) == "c1"
    assert dispatch_exclusive_or_failover([]) is None

    # Backlog.
    assert _bl(100, 40) == 60
    assert _bl(40, 100) == 0  # never negative
    assert _bl(0, 0) == 0

    # Reference sanity.
    assert _ref_dispatch_key_shared(consumers, "z") in consumers
    assert _ref_subscription_backlog(10, 3) == 7

    print("All tests passed.")


if __name__ == "__main__":
    tests()
