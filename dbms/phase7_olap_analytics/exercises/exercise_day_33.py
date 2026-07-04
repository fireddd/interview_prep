"""
Exercise — Day 33: Trino/Presto — MPP partial/final aggregate + federated join

Asked (in various forms) at: Uber, Meta, Netflix, Amazon (Athena).

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Model the two Trino ideas:
  1. partial_agg(rows, group, measure) -> {group: partial sum}  (runs on a worker)
     merge_partials(partials) -> {group: total}                 (runs on coordinator)
  2. federated_join(left, right, key) -> rows joined across two connectors.
Deterministic, stdlib only.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Name the pieces: coordinator, worker, split, exchange.
Q2. How does a distributed GROUP BY run (partial vs final)?
Q3. Why is Trino interactive where Hive is batch?
Q4. What is federation and why does Uber care?
Q5. What is pushdown, and why does one federated query fly and another crawls?

--- ANSWERS ---
A1. Coordinator plans SQL into stages and schedules tasks; workers run tasks over
    SPLITS (chunks of a source); an EXCHANGE shuffles data between stages.
A2. Each worker computes a PARTIAL aggregate over its splits; an exchange
    repartitions by group key; a FINAL stage merges the partials into the answer.
A3. Trino runs a pipelined, in-memory, streaming model (nothing hits disk between
    stages); Hive compiles to MapReduce that writes intermediates to disk.
A4. One SQL query JOINs data across multiple existing stores (lake + Postgres +
    Kafka) with no ETL/copy; Uber runs Trino as a shared query layer over its lake.
A5. Pushing filters/projections/aggregates INTO the connector so fewer rows/cols
    cross the wire; pushdown support varies by connector, which decides the speed.

=============================================================================
YOUR TASK
=============================================================================
1. partial_agg(rows, group, measure): {group_value: summed measure} over `rows`.
2. merge_partials(partials): merge a list of partial dicts into a total dict.
3. federated_join(left, right, key): inner-join two row lists on `key`; each
   output row merges both sides' columns.
"""

from __future__ import annotations

from collections import defaultdict


def partial_agg(rows: list[dict], group: str, measure: str) -> dict:
    # TODO(you)
    raise NotImplementedError


def merge_partials(partials: list[dict]) -> dict:
    # TODO(you)
    raise NotImplementedError


def federated_join(left: list[dict], right: list[dict], key: str) -> list[dict]:
    # TODO(you)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_partial_agg(rows, group, measure):
    out: dict = defaultdict(float)
    for r in rows:
        out[r[group]] += r[measure]
    return dict(out)


def _ref_merge_partials(partials):
    out: dict = defaultdict(float)
    for p in partials:
        for g, v in p.items():
            out[g] += v
    return dict(out)


def _ref_federated_join(left, right, key):
    index: dict = defaultdict(list)
    for r in right:
        index[r[key]].append(r)
    joined = []
    for l in left:
        for r in index.get(l[key], []):
            joined.append({**r, **l})
    return joined


# =============================================================================
# TESTS
# =============================================================================

def _run(partial_fn, merge_fn, join_fn) -> None:
    rows = [{"region": "US", "amount": 10.0}, {"region": "EU", "amount": 20.0},
            {"region": "US", "amount": 5.0}, {"region": "EU", "amount": 1.0}]
    # Split into two "workers"; partial then merge == single-node aggregate.
    p1 = partial_fn(rows[:2], "region", "amount")
    p2 = partial_fn(rows[2:], "region", "amount")
    assert merge_fn([p1, p2]) == {"US": 15.0, "EU": 21.0}

    # Federated join: events (lake) x users (postgres) on user_id.
    events = [{"user_id": 1, "amount": 10.0}, {"user_id": 2, "amount": 5.0},
              {"user_id": 1, "amount": 2.0}]
    users = [{"user_id": 1, "tier": "pro"}, {"user_id": 2, "tier": "free"}]
    joined = join_fn(events, users, "user_id")
    assert len(joined) == 3
    by_tier: dict = defaultdict(float)
    for r in joined:
        by_tier[r["tier"]] += r["amount"]
    assert dict(by_tier) == {"pro": 12.0, "free": 5.0}


def tests() -> None:
    _run(_ref_partial_agg, _ref_merge_partials, _ref_federated_join)
    try:
        _run(partial_agg, merge_partials, federated_join)
        print("Your implementation: all cases pass.")
    except NotImplementedError:
        print("Not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()
    print("All tests passed.")
