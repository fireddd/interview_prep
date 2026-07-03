"""
Exercise — Day 9: Database Scaling (Sharding)

Asked (in various forms) at: Uber, DE Shaw, Amazon, Stripe, Databricks.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build a sharded table and demonstrate the cost the shard-key choice controls:
a query on the partition key touches ONE shard; a query on any other column
must scatter-gather across ALL shards. Also show a bad (low-cardinality) key
creating a hot shard.

-----------------------------------------------------------------------------
TASK
-----------------------------------------------------------------------------
1. ShardedTable(n, partition_key, id_key): route each row by hash(partition_key)
   % n, but STORE it under its unique id_key so many rows sharing a
   partition-key value coexist on one shard.
2. get_by_key(value): touch exactly one shard (count it).
3. find_by(column, value): scatter-gather across all shards (count them).
4. shards_touched(): how many shards served a query since the last reset.

-----------------------------------------------------------------------------
EXTENSION
-----------------------------------------------------------------------------
Add load_distribution() and show a low-cardinality partition key (e.g. country)
piles rows onto few shards (a hot shard) while a high-cardinality key spreads
evenly.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What determines whether a query is a cheap single-shard lookup or an
    expensive scatter-gather?
Q2. Give two properties of a GOOD shard key.
Q3. Why is the partition key considered nearly irreversible?
Q4. Replication vs sharding: which scales reads, which scales writes, and why
    isn't replication enough on its own?
Q5. Why does sharding push you toward denormalization?

--- ANSWERS ---
A1. Whether the query filters on the PARTITION KEY. If it does, you can compute
    the one owning shard and touch only it. If it filters on any other column,
    no shard is implied, so you must fan out to every shard and merge.
A2. High cardinality (many distinct values) and even distribution, aligned with
    the dominant access pattern so hot queries stay single-shard. (Avoid
    monotonic keys that send all new writes to the last shard.)
A3. Changing it re-derives every row's shard, so nearly all data must physically
    move — a massive, risky migration. You essentially design it once.
A4. Replication scales READS (and adds HA) by copying the whole dataset to
    replicas; every replica still applies every write and holds all the data, so
    it does nothing for write throughput or storage. Sharding splits rows across
    shards, so WRITES and storage scale horizontally.
A5. Sharding breaks cross-shard JOINs and transactions, so you pre-compute reads
    by duplicating/embedding data (denormalization) to keep hot reads on one
    shard — paying with write fan-out and consistency of the copies.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

import hashlib


def stable_hash(text: str) -> int:
    return int.from_bytes(hashlib.sha1(text.encode()).digest()[:8], "big")


class ShardedTable:
    def __init__(self, n_shards: int, partition_key: str, id_key: str = "id"):
        # TODO(you): n shards (each a dict row_id->row + query counter),
        #            partition_key, id_key
        raise NotImplementedError

    def insert(self, row: dict) -> None:
        # TODO(you): route by partition_key, store under id_key
        raise NotImplementedError

    def get_by_key(self, pk_value: str) -> list[dict]:
        # TODO(you): single shard; count 1
        raise NotImplementedError

    def find_by(self, column: str, value) -> list[dict]:
        # TODO(you): scatter-gather all shards; count each
        raise NotImplementedError

    def shards_touched(self) -> int:
        raise NotImplementedError

    def reset_counters(self) -> None:
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefShard:
    def __init__(self):
        self.rows: dict[str, dict] = {}
        self.queries = 0

    def scan(self, predicate):
        self.queries += 1
        return [r for r in self.rows.values() if predicate(r)]


class _RefSharded:
    def __init__(self, n_shards: int, partition_key: str, id_key: str = "id"):
        self._shards = [_RefShard() for _ in range(n_shards)]
        self._pk = partition_key
        self._id = id_key

    def _route(self, pk_value: str) -> _RefShard:
        return self._shards[stable_hash(pk_value) % len(self._shards)]

    def insert(self, row: dict) -> None:
        shard = self._route(str(row[self._pk]))
        shard.rows[str(row[self._id])] = row

    def get_by_key(self, pk_value: str) -> list[dict]:
        return self._route(pk_value).scan(lambda r: str(r[self._pk]) == pk_value)

    def find_by(self, column: str, value) -> list[dict]:
        out: list[dict] = []
        for s in self._shards:
            out.extend(s.scan(lambda r: r.get(column) == value))
        return out

    def shards_touched(self) -> int:
        return sum(1 for s in self._shards if s.queries > 0)

    def reset_counters(self) -> None:
        for s in self._shards:
            s.queries = 0

    def load_distribution(self) -> list[int]:
        return [len(s.rows) for s in self._shards]


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    def seed(table):
        for i in range(6000):
            table.insert({
                "id": f"u{i}",
                "country": "US" if i % 3 else "IN",
                "email": f"u{i}@ex.com",
            })

    # Good key: shard by id (high cardinality) => even spread.
    t = _RefSharded(4, partition_key="id", id_key="id")
    seed(t)
    dist = t.load_distribution()
    ideal = sum(dist) / len(dist)
    assert max(dist) - min(dist) < 0.10 * ideal, dist

    # Single-shard lookup on the partition key touches exactly one shard.
    t.reset_counters()
    rows = t.get_by_key("u1234")
    assert len(rows) == 1 and rows[0]["email"] == "u1234@ex.com"
    assert t.shards_touched() == 1

    # Non-key query scatter-gathers across all shards.
    t.reset_counters()
    us = t.find_by("country", "US")
    assert len(us) == 4000
    assert t.shards_touched() == 4

    # Bad key: shard by country (2 distinct values) => hot shard + dead shards.
    t2 = _RefSharded(4, partition_key="country", id_key="id")
    seed(t2)
    dist2 = t2.load_distribution()
    assert sum(1 for d in dist2 if d > 0) <= 2, dist2     # <=2 shards used
    assert max(dist2) >= 0.5 * sum(dist2), dist2          # one shard holds >=half


if __name__ == "__main__":
    tests()
    print("All tests passed.")
