"""
=============================================================================
Day 17b — Change Data Capture (CDC): the Dual-Write Problem & Log-Based CDC
=============================================================================

Probed at: Uber (signature), Stripe, Airbnb, DoorDash, Amazon, DE Shaw, Netflix.

Day 17 built the OUTBOX pattern to publish an event atomically with a DB write.
This lesson generalizes that idea to its industrial form: CHANGE DATA CAPTURE —
turning a database's own commit log into a reliable, ordered stream of every row
change, which you then fan out to caches, search indexes, warehouses, and other
services. It's how Uber, Stripe, and Airbnb keep dozens of derived stores in sync
with the system-of-record without dual writes.

Everything below is deterministic and in-process: an append-only log with
monotonically increasing LSNs, a CDC reader that tails from an offset, two
downstream consumers (a cache and a search index), a crash mid-stream, and a
resume from the last committed offset. We assert NO change is lost and that
idempotent apply makes a redelivered event a no-op.

-----------------------------------------------------------------------------
THE DUAL-WRITE PROBLEM (why CDC exists)
-----------------------------------------------------------------------------
You update a row AND you want the rest of the system to know (invalidate a cache,
update a search index, notify a service). The naive code:

    db.update(order)          # write 1: the database
    kafka.publish(event)      # write 2: the message broker

There is NO transaction spanning the DB and the broker, so a crash BETWEEN the
two writes diverges them permanently:
    - crash after db.update, before publish -> DB changed, NOBODY was told.
    - publish first, then db.update fails    -> a PHANTOM event for a change that
                                                never committed.
Retries don't save you: the process can die at the worst moment every time. This
is the dual-write problem, and it silently corrupts every derived store.

Day 17's OUTBOX is one fix: write the business row AND an outbox row in ONE local
transaction, then a relay ships the outbox. CDC is the other, and it needs NO
application change at all.

-----------------------------------------------------------------------------
LOG-BASED CDC (Debezium tailing the WAL / binlog)
-----------------------------------------------------------------------------
Every durable database ALREADY writes an ordered, append-only commit log for its
own crash recovery and replication:
    - Postgres: the WAL (Write-Ahead Log), read via logical replication slots.
    - MySQL:    the binlog (row-based).
    - MongoDB:  the oplog.
Each committed change gets a monotonically increasing position — an LSN (Log
Sequence Number) / GTID / offset.

A CDC connector (Debezium is the de-facto open-source one) acts as a REPLICATION
CLIENT: it tails that log and emits one event per row change, IN COMMIT ORDER,
into Kafka. Because the change and its capture are the SAME log the DB already
committed, there is no second write to diverge — the dual-write problem is gone
by construction.

    ┌──────────┐   commit    ┌───────────────┐   tail    ┌──────────┐
    │ App      │────────────▶│  DB + WAL/     │──────────▶│ Debezium │
    │ (normal  │             │  binlog (LSN   │  logical  │  (CDC)   │
    │  writes) │             │  ordered log)  │  repl.    └────┬─────┘
    └──────────┘             └───────────────┘                │ ordered
                                                              ▼ events
                                                        ┌───────────┐
                                                        │  Kafka    │
                                                        └─┬───┬───┬─┘
                                          cache invalidate│   │   │search index
                                                          ▼   ▼   ▼
                                                 warehouse / other services

CDC vs POLLING ("SELECT * WHERE updated_at > last_seen"):
    - Polling MISSES intermediate states (two updates between polls collapse to
      one), can't see DELETEs (the row is gone), adds load to the primary, and
      trades latency for query cost. CDC captures EVERY change, in order,
      including deletes, off the log the DB writes anyway.

GUARANTEES:
    - ORDERING: events arrive in commit order (per partition/key). This matters —
      applying "set price=10" then "set price=20" out of order corrupts the copy.
    - DELIVERY is AT-LEAST-ONCE: after a crash the reader resumes from its last
      COMMITTED offset, so the last few events may be REDELIVERED. You never lose
      a change, but you may see it twice.
    - So consumers must APPLY IDEMPOTENTLY: keep the last-applied LSN per key (or
      make the write naturally idempotent — an upsert), and DROP any event whose
      LSN <= the one already applied. That turns at-least-once into an
      effectively-once EFFECT (exactly the Day 17 lesson: exactly-once =
      at-least-once delivery + idempotent handler).
    - EXACTLY-ONCE end-to-end is a myth here too: the honest posture is
      at-least-once + idempotent apply, not a magic "exactly-once" checkbox.

USE CASES: cache invalidation, search-index sync (DB -> Elasticsearch),
data-lake / warehouse ingestion (DB -> S3/Snowflake), cross-region replication,
and event-driven microservices (a service reacts to another's row changes without
a shared database).

CAVEAT (what this file simplifies): a real WAL has transactions, schema changes,
compaction, snapshots for initial load, and backpressure; our log is a flat list
of committed row-changes with integer LSNs. Ordering is global here (one
partition); production orders per key/partition. "Committing an offset" is a
local variable, not a durable store. The point is the RESUME-WITHOUT-LOSS and
IDEMPOTENT-APPLY mechanics, not a production connector.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional


# --- The dual-write problem, made concrete -----------------------------------

def dual_write_diverges(crash_after_db: bool) -> bool:
    """Model the dual-write anti-pattern: db.update() then broker.publish() with
    no transaction across them. Returns True if the two stores DIVERGED.

    crash_after_db=True: the process dies after the DB write but before publish,
    so the DB changed and the event was never sent -> divergence. That's the bug
    CDC / outbox exist to remove."""
    db_written = True                       # db.update() committed
    event_published = not crash_after_db    # publish() never ran if we crashed
    return db_written and not event_published


# --- The database commit log (WAL / binlog) ----------------------------------

@dataclass(frozen=True)
class ChangeEvent:
    """One row change as it appears in the commit log. `lsn` is the monotonic Log
    Sequence Number that both orders events and drives idempotent apply."""
    lsn: int
    key: str
    op: str                                 # "upsert" | "delete"
    value: Optional[str] = None


class CommitLog:
    """Append-only, ordered log — the WAL/binlog the DB already writes for its own
    durability. A committed transaction appends one ChangeEvent with the next LSN.
    CDC reads FROM this log; there is no separate 'publish' to diverge."""

    def __init__(self) -> None:
        self._events: List[ChangeEvent] = []

    def commit(self, key: str, op: str, value: Optional[str] = None) -> int:
        """Commit a row change: append it with the next monotonic LSN. In a real
        DB this is the same log write that makes the change durable."""
        lsn = len(self._events) + 1
        self._events.append(ChangeEvent(lsn, key, op, value))
        return lsn

    def read_from(self, offset: int) -> List[ChangeEvent]:
        """Return all events with lsn > offset, in commit order. This is the tail
        a CDC connector (Debezium) reads via a logical replication slot."""
        return [e for e in self._events if e.lsn > offset]


# --- Idempotent downstream consumers -----------------------------------------

class IdempotentStore:
    """A derived store (cache, search index, ...) that applies change events
    idempotently: it tracks the highest LSN applied PER KEY and drops any event at
    or below it. So a redelivered event (at-least-once) is a NO-OP. Delete removes
    the key but still advances the applied-LSN so a replayed delete is safe too."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.data: Dict[str, str] = {}
        self._applied_lsn: Dict[str, int] = {}
        self.applied_count = 0              # how many events actually mutated state
        self.skipped_count = 0             # redelivered events dropped as no-ops

    def apply(self, event: ChangeEvent) -> bool:
        """Apply one event idempotently. Returns True if it mutated state, False if
        it was a duplicate/stale replay (dropped). Idempotency key = (key, lsn)."""
        last = self._applied_lsn.get(event.key, 0)
        if event.lsn <= last:              # already applied (or older) -> no-op
            self.skipped_count += 1
            return False
        if event.op == "upsert":
            self.data[event.key] = event.value
        elif event.op == "delete":
            self.data.pop(event.key, None)
        else:
            raise ValueError(f"unknown op {event.op!r}")
        self._applied_lsn[event.key] = event.lsn
        self.applied_count += 1
        return True


# --- The CDC reader (tails the log, fans out, commits offsets) ----------------

class CDCReader:
    """Tails the commit log from a committed offset and fans each event out to all
    downstream consumers. It commits its offset only AFTER a batch is delivered, so
    a crash before commit causes at-least-once REDELIVERY on resume — never loss."""

    def __init__(self, log: CommitLog, consumers: List[IdempotentStore]) -> None:
        self._log = log
        self._consumers = consumers
        self.committed_offset = 0          # last LSN we durably acknowledged

    def poll_once(self, commit: bool = True, crash_before_commit: bool = False) -> int:
        """Read new events, deliver each to every consumer, then (optionally)
        commit the offset. If crash_before_commit is set, we deliver but DON'T
        advance the offset — modeling a crash after apply, before ack. Returns the
        number of events delivered in this batch."""
        batch = self._log.read_from(self.committed_offset)
        for event in batch:
            for consumer in self._consumers:
                consumer.apply(event)
        if crash_before_commit:
            return len(batch)              # offset NOT advanced -> will redeliver
        if commit and batch:
            self.committed_offset = batch[-1].lsn
        return len(batch)


# --- Demos -------------------------------------------------------------------

def demo_dual_write_problem() -> None:
    # A crash between db.update and broker.publish diverges the two stores.
    assert dual_write_diverges(crash_after_db=True) is True     # DB changed, no event
    assert dual_write_diverges(crash_after_db=False) is False   # both happened
    print("[ok] dual-write: crash between DB write and publish -> stores diverge "
          "(the bug CDC/outbox remove)")


def demo_cdc_fans_out_in_order() -> None:
    """A CDC reader tails the WAL and keeps a cache and a search index in sync,
    applying every change in commit (LSN) order."""
    log = CommitLog()
    cache = IdempotentStore("cache")
    search = IdempotentStore("search")
    reader = CDCReader(log, [cache, search])

    log.commit("order-1", "upsert", "placed")
    log.commit("order-2", "upsert", "placed")
    log.commit("order-1", "upsert", "shipped")   # later state wins (higher LSN)

    delivered = reader.poll_once()
    assert delivered == 3
    # Both derived stores converged to the DB's latest committed state.
    assert cache.data == {"order-1": "shipped", "order-2": "placed"}
    assert search.data == {"order-1": "shipped", "order-2": "placed"}
    assert reader.committed_offset == 3
    print("[ok] CDC fan-out: cache + search index both synced in LSN order "
          f"(offset={reader.committed_offset})")


def demo_consumer_crash_resumes_without_loss() -> None:
    """The reader delivers a batch, then CRASHES before committing its offset. On
    resume it re-reads from the last committed offset -> at-least-once redelivery.
    Idempotent apply makes the redelivered events no-ops. No change is lost."""
    log = CommitLog()
    cache = IdempotentStore("cache")
    reader = CDCReader(log, [cache])

    log.commit("a", "upsert", "1")
    log.commit("b", "upsert", "2")
    reader.poll_once()                           # commit offset -> 2
    assert reader.committed_offset == 2

    log.commit("c", "upsert", "3")
    log.commit("a", "upsert", "4")               # update a again (lsn 4)
    # Deliver the new batch but CRASH before committing the offset.
    delivered = reader.poll_once(crash_before_commit=True)
    assert delivered == 2
    assert reader.committed_offset == 2          # offset NOT advanced (crash)
    assert cache.data == {"a": "4", "b": "2", "c": "3"}
    applied_before = cache.applied_count

    # Resume: re-reads events 3 and 4 (at-least-once) and REDELIVERS them.
    redelivered = reader.poll_once()
    assert redelivered == 2                       # same two events seen again
    # Idempotent apply: both were already applied -> dropped as no-ops.
    assert cache.skipped_count == 2
    assert cache.applied_count == applied_before  # no extra mutations
    # State is correct and no change was ever lost.
    assert cache.data == {"a": "4", "b": "2", "c": "3"}
    assert reader.committed_offset == 4           # now safely committed
    print("[ok] crash + resume: events redelivered (at-least-once), idempotent "
          "apply drops duplicates -> no loss, effectively-once")


def demo_idempotent_replay_is_noop() -> None:
    # Replaying the exact same event stream twice must not change the result.
    store = IdempotentStore("cache")
    events = [
        ChangeEvent(1, "k", "upsert", "v1"),
        ChangeEvent(2, "k", "upsert", "v2"),
        ChangeEvent(3, "k", "delete"),
    ]
    for e in events:
        store.apply(e)
    assert "k" not in store.data                  # ended deleted
    # Full replay: every event is stale (lsn <= applied) -> all no-ops.
    for e in events:
        assert store.apply(e) is False
    assert store.skipped_count == 3
    assert "k" not in store.data                  # unchanged
    print("[ok] idempotent replay: re-applying the whole stream is a no-op "
          "(at-least-once + idempotency = effectively-once)")


def main() -> None:
    demo_dual_write_problem()
    demo_cdc_fans_out_in_order()
    demo_consumer_crash_resumes_without_loss()
    demo_idempotent_replay_is_noop()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - The DUAL-WRITE problem: db.update() then broker.publish() with no transaction
#   across them diverges permanently on a crash between the two (changed DB but no
#   event, or a phantom event for an uncommitted change). Retries can't fix it.
# - CDC removes the second write: the database ALREADY writes an ordered commit
#   log (Postgres WAL, MySQL binlog, Mongo oplog) with monotonic LSNs. A connector
#   (Debezium) tails that log as a replication client and emits one ordered event
#   per row change. The capture IS the DB's own log, so nothing can diverge.
# - CDC beats POLLING (SELECT ... WHERE updated_at > x): polling misses
#   intermediate states and deletes, and loads the primary; CDC captures EVERY
#   change, in order, including deletes, off the log the DB writes anyway.
# - Delivery is AT-LEAST-ONCE: on crash the reader resumes from its last COMMITTED
#   offset, so recent events may be REDELIVERED. Consumers must apply IDEMPOTENTLY
#   — track the last-applied LSN per key (or upsert) and drop lsn <= applied.
#   at-least-once delivery + idempotent apply = effectively-once EFFECT (Day 17).
#   "Exactly-once" end-to-end is still a myth; don't promise it.
# - USE CASES: cache invalidation, search-index sync, warehouse/data-lake
#   ingestion, cross-region replication, event-driven microservices. It's the
#   generalization of Day 17's outbox — same guarantee, zero application change.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Debezium docs — "Debezium Architecture": connectors as replication
#   clients tailing the WAL/binlog and emitting ordered change events —
#   https://debezium.io/documentation/reference/stable/architecture.html
# - Netflix Tech Blog — "DBLog: A Generic Change-Data-Capture Framework":
#   log tailing plus watermark-based snapshots, in-order at-least-once —
#   https://netflixtechblog.com/dblog-a-generic-change-data-capture-framework-69351fb9099b
# =============================================================================
