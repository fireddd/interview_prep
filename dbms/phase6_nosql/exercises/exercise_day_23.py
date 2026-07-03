"""
Exercise — Day 23: NoSQL Taxonomy & Store Selection

Asked (in various forms) at: Amazon, Uber, Google, Netflix.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
You are the storage architect. Given a workload description, pick the right
store FAMILY and justify it. Then implement a small classifier that encodes the
decision so it is testable. In-process only, stdlib only, deterministic.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What does "NoSQL" actually mean, and roughly how many families are there?
Q2. State the ACID vs BASE trade in one sentence each.
Q3. Under CAP, when are you actually forced to choose between C and A?
Q4. Give two workloads where you should NOT reach for NoSQL — stay relational.
Q5. What is "polyglot persistence" and why is it the usual senior answer?

--- ANSWERS ---
A1. "Not Only SQL" — not the absence of SQL. ~7 families: key-value, document,
    wide-column, time-series, search, in-memory, graph (plus relational as the
    baseline).
A2. ACID: atomic, consistent, isolated, durable — one correct up-to-date truth,
    paid for with coordination. BASE: basically available, soft state, eventually
    consistent — stays up and fast under scale/partition, replicas converge later.
A3. Only under a network PARTITION: with the network split you must choose to
    stay Available (serve possibly-stale data) or Consistent (reject to avoid
    divergence). A single-node RDBMS never faces the choice; a distributed one does.
A4. (1) Multi-row/multi-table transactions with strong invariants (a payments
    ledger). (2) Ad-hoc analytics with JOINs across many entities (reporting/BI).
    Both are the relational sweet spot.
A5. Using different stores for different workloads (SQL system-of-record + Redis
    cache + Elasticsearch search + a time-series DB for metrics). It is senior
    because no single store fits every access pattern well; you route each
    workload to the store whose model fits and justify the cost.

=============================================================================
YOUR TASK
=============================================================================
Implement `classify(workload)` returning one of the family strings:
  "relational" | "key_value" | "document" | "wide_column" |
  "time_series" | "search" | "in_memory" | "graph"

Rules (apply IN THIS ORDER — earlier rules win):
  1. needs_txn=True                         -> "relational"
  2. needs_joins=True                       -> "relational"
  3. access == "full_text"                  -> "search"
  4. access == "traversal"                  -> "graph"
  5. access == "append"                     -> "time_series"
  6. ephemeral=True and low_latency=True    -> "in_memory"
  7. write_heavy=True and huge_scale=True   -> "wide_column"
  8. schema == "nested"                     -> "document"
  9. access == "point" and (low_latency or huge_scale) -> "key_value"
 10. otherwise                              -> "relational"
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Workload:
    access: str = "point"        # point | append | full_text | traversal | adhoc
    needs_txn: bool = False
    needs_joins: bool = False
    low_latency: bool = False
    write_heavy: bool = False
    huge_scale: bool = False
    ephemeral: bool = False
    schema: str = "fixed"       # fixed | nested


def classify(workload: Workload) -> str:
    # TODO(you): implement the ordered decision rules above.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_classify(w: Workload) -> str:
    if w.needs_txn:
        return "relational"
    if w.needs_joins or w.access == "adhoc":
        return "relational"
    if w.access == "full_text":
        return "search"
    if w.access == "traversal":
        return "graph"
    if w.access == "append":
        return "time_series"
    if w.ephemeral and w.low_latency:
        return "in_memory"
    if w.write_heavy and w.huge_scale:
        return "wide_column"
    if w.schema == "nested":
        return "document"
    if w.access == "point" and (w.low_latency or w.huge_scale):
        return "key_value"
    return "relational"


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    cases = [
        (Workload(needs_txn=True), "relational"),
        (Workload(needs_joins=True), "relational"),
        (Workload(access="adhoc"), "relational"),
        (Workload(access="full_text"), "search"),
        (Workload(access="traversal"), "graph"),
        (Workload(access="append"), "time_series"),
        (Workload(ephemeral=True, low_latency=True), "in_memory"),
        (Workload(write_heavy=True, huge_scale=True), "wide_column"),
        (Workload(schema="nested"), "document"),
        (Workload(access="point", low_latency=True), "key_value"),
        (Workload(access="point", huge_scale=True), "key_value"),
        (Workload(), "relational"),
        # priority: a txn requirement beats a write-heavy scale pattern
        (Workload(needs_txn=True, write_heavy=True, huge_scale=True), "relational"),
    ]
    for wl, expected in cases:
        assert _ref_classify(wl) == expected, (wl, expected)
    # If the learner implemented classify(), it must match the reference.
    try:
        for wl, expected in cases:
            assert classify(wl) == expected, (wl, expected)
        print("classify(): all cases pass.")
    except NotImplementedError:
        print("classify() not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()
    print("All tests passed.")
