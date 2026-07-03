"""
Exercise — Day 26: DynamoDB — Single-Table Design & Access-Pattern Modeling

Asked (in various forms) at: Amazon, Uber, Netflix, Stripe.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Model an e-commerce app in ONE DynamoDB table so the required access patterns are
each a single-partition Query. Then implement a tiny table (PK routing + SK range
Query + a GSI) and prove the access patterns work. In-process, deterministic.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What do the partition key and the sort key each control?
Q2. What is single-table design and why does DynamoDB push you toward it?
Q3. GSI vs LSI — the two-line difference and when you reach for each.
Q4. What causes a hot partition and what are two fixes?
Q5. Eventually vs strongly consistent reads — cost and where strong is unavailable.

--- ANSWERS ---
A1. Partition key = WHERE the item lives (hash -> partition, O(1) point get). Sort
    key = ORDER within the partition, which enables range Queries (begins_with,
    between, latest-N).
A2. Putting many entity types in one table, pre-joined into shared item
    collections keyed so one Query returns everything a screen needs. DynamoDB
    has no joins, so you denormalize/co-locate instead of joining at read time.
A3. LSI = same partition key, different sort key (local re-sort, create-time only,
    strong reads possible). GSI = a brand-new partition+sort key over the same
    items (new access pattern, own capacity, eventually consistent, add anytime).
    When in doubt it's a GSI.
A4. A low-cardinality or monotonic partition key (a date, a celebrity user) that
    concentrates traffic on one partition. Fixes: choose a high-cardinality key;
    add a write-sharding suffix and fan reads across shards.
A5. Eventually consistent is the default, half the cost, and may miss a very
    recent write. Strongly consistent reads hit the leader replica, cost 2x, and
    are NOT available on GSIs.

=============================================================================
YOUR TASK
=============================================================================
Design keys for these access patterns (write them in KEY_DESIGN), then implement
`MiniTable`:
  - put(item): item has "PK" and "SK".
  - query(pk, sk_prefix=None): items under pk, SK-sorted, optional begins_with.
  - add_gsi(name, gpk_attr) + query_gsi(name, gpk): reshaped view by another attr.

Access patterns to support:
  AP1: get a user's profile           -> Query(PK="USER#<id>", SK begins "PROFILE")
  AP2: list a user's orders newest..  -> Query(PK="USER#<id>", SK begins "ORDER#")
  AP3: all orders with a given status -> GSI on "status"
"""

from __future__ import annotations

import bisect
from collections import defaultdict
from typing import Any, Optional


KEY_DESIGN = {
    # TODO(you): fill in the PK/SK you'd use for each entity (strings).
    "user_profile": ("USER#<id>", "PROFILE"),
    "order":        ("USER#<id>", "ORDER#<orderid>"),
}


class MiniTable:
    def __init__(self):
        # TODO(you): partition-key -> SK-sorted list of (sk, item); gsis
        raise NotImplementedError

    def put(self, item: dict) -> None:
        raise NotImplementedError

    def query(self, pk: str, sk_prefix: Optional[str] = None) -> list[dict]:
        raise NotImplementedError

    def add_gsi(self, name: str, gpk_attr: str) -> None:
        raise NotImplementedError

    def query_gsi(self, name: str, gpk: str) -> list[dict]:
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefTable:
    def __init__(self):
        self._parts: dict[str, list[tuple[str, dict]]] = defaultdict(list)
        self._gsis: dict[str, tuple[str, dict[str, list[dict]]]] = {}

    def put(self, item: dict) -> None:
        pk, sk = item["PK"], item.get("SK", "")
        bucket = self._parts[pk]
        keys = [s for s, _ in bucket]
        i = bisect.bisect_left(keys, sk)
        if i < len(keys) and keys[i] == sk:
            bucket[i] = (sk, item)
        else:
            bucket.insert(i, (sk, item))
        for name, (attr, index) in self._gsis.items():
            if attr in item:
                index.setdefault(str(item[attr]), []).append(item)

    def query(self, pk: str, sk_prefix: Optional[str] = None) -> list[dict]:
        return [dict(it) for sk, it in self._parts.get(pk, [])
                if sk_prefix is None or sk.startswith(sk_prefix)]

    def add_gsi(self, name: str, gpk_attr: str) -> None:
        index: dict[str, list[dict]] = defaultdict(list)
        for bucket in self._parts.values():
            for _, item in bucket:
                if gpk_attr in item:
                    index[str(item[gpk_attr])].append(item)
        self._gsis[name] = (gpk_attr, index)

    def query_gsi(self, name: str, gpk: str) -> list[dict]:
        _, index = self._gsis[name]
        return [dict(it) for it in index.get(gpk, [])]


# =============================================================================
# TESTS
# =============================================================================

def _run(TableCls) -> None:
    t = TableCls()
    t.put({"PK": "USER#1", "SK": "PROFILE", "name": "alice"})
    t.put({"PK": "USER#1", "SK": "ORDER#1002", "status": "NEW"})
    t.put({"PK": "USER#1", "SK": "ORDER#1001", "status": "SHIPPED"})
    t.put({"PK": "USER#2", "SK": "PROFILE", "name": "bob"})
    t.put({"PK": "USER#2", "SK": "ORDER#2001", "status": "SHIPPED"})

    # AP1: user profile
    prof = t.query("USER#1", "PROFILE")
    assert len(prof) == 1 and prof[0]["name"] == "alice"

    # AP2: a user's orders, SK-sorted (so 1001 before 1002)
    orders = t.query("USER#1", "ORDER#")
    assert [o["SK"] for o in orders] == ["ORDER#1001", "ORDER#1002"]

    # item collection: profile + orders in ONE partition Query
    everything = t.query("USER#1")
    assert len(everything) == 3

    # AP3: all SHIPPED orders across users via GSI
    t.add_gsi("by_status", "status")
    shipped = t.query_gsi("by_status", "SHIPPED")
    assert sorted(o["SK"] for o in shipped) == ["ORDER#1001", "ORDER#2001"]

    # a NEW put is reflected in the GSI
    t.put({"PK": "USER#2", "SK": "ORDER#2002", "status": "SHIPPED"})
    assert len(t.query_gsi("by_status", "SHIPPED")) == 3


def tests() -> None:
    _run(_RefTable)
    try:
        _run(MiniTable)
        print("Your MiniTable: all cases pass.")
    except NotImplementedError:
        print("MiniTable not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()
    print("All tests passed.")
