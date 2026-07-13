"""
Exercise — Day 27b: Graph Databases — k-Hop Traversal & Cycle Detection

Asked (in various forms) at: Uber, Stripe, LinkedIn/Meta, and any fraud /
recommendations / social loop.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Model a property graph's adjacency as a dict `adj: {node -> [neighbor, ...]}`
(this IS index-free adjacency — each node holds its own edge list). Implement a
BFS k-hop reachability query and a directed-triangle (fraud-ring) test. In-process,
deterministic, stdlib only.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What is index-free adjacency, and why does it make a hop O(degree) instead of
    O(log N)?
Q2. Does "index-free" mean a graph DB has no indexes? What is the ANCHOR?
Q3. Why does a graph DB beat a relational DB on a deep multi-hop query as the data
    grows?
Q4. When should you NOT use a graph DB (name the shallow-join case and the scale
    case)?
Q5. What is a supernode and why does it hurt traversal + sharding?

--- ANSWERS ---
A1. Each node stores direct pointers to its edges, so going to a neighbor is
    following a reference — O(degree of that node) — with no index lookup and no
    dependence on the total node count. A relational hop is a B-tree index lookup on
    the edge table, O(log N) and rising as the table grows.
A2. No. You still index PROPERTIES to FIND the start node(s) — that lookup is the
    ANCHOR. Index-free adjacency applies only to the HOPS between already-located
    nodes; no usable anchor index means a full node scan.
A3. A hop in the graph costs O(degree) regardless of total size; a relational hop
    costs O(log N) and grows with the edge table, and k hops compound it. So the
    graph's cost tracks the data you touch, the relational cost tracks the whole
    table — they diverge as N grows.
A4. Shallow/fixed relationships (a 1-2 level join) — use Postgres + a foreign key.
    High-write / massive horizontal scale — graphs shard badly, use Cassandra/
    DynamoDB. (Also analytics/aggregations -> columnar/OLAP.)
A5. A node with enormous degree (a celebrity / a shared 'USD' node). Any traversal
    touching it fans out over all its edges (latency spike) and it pins load to one
    partition, which is a big reason graphs are hard to shard.

=============================================================================
YOUR TASK
=============================================================================
Implement:
  friends_within(adj, start, k) -> set of nodes reachable in 1..k hops from
      `start` (EXCLUDING start itself). BFS over adjacency.
  is_triangle(adj, a) -> True iff `a` lies on a directed 3-cycle a -> x -> y -> a.
"""

from __future__ import annotations

from collections import deque
from typing import Any


Adj = dict[Any, list[Any]]


def friends_within(adj: Adj, start: Any, k: int) -> set:
    # TODO(you): BFS to depth k, following each node's own edge list; exclude start
    raise NotImplementedError


def is_triangle(adj: Adj, a: Any) -> bool:
    # TODO(you): is there a -> x -> y -> a ?
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_friends_within(adj: Adj, start: Any, k: int) -> set:
    seen = {start}
    frontier = {start}
    for _ in range(k):
        nxt = set()
        for n in frontier:
            for m in adj.get(n, []):
                if m not in seen:
                    seen.add(m)
                    nxt.add(m)
        frontier = nxt
    return seen - {start}


def _ref_is_triangle(adj: Adj, a: Any) -> bool:
    for x in adj.get(a, []):
        for y in adj.get(x, []):
            if y != a and a in adj.get(y, []):
                return True
    return False


# =============================================================================
# TESTS
# =============================================================================

def _run(fw, tri) -> None:
    # A friendship graph (undirected -> both directions stored):
    #   alice - bob - carol - dave ; alice - erin - carol
    adj: Adj = {
        "alice": ["bob", "erin"],
        "bob": ["alice", "carol"],
        "carol": ["bob", "dave", "erin"],
        "dave": ["carol"],
        "erin": ["alice", "carol"],
    }
    # within 1 hop = direct friends
    assert fw(adj, "alice", 1) == {"bob", "erin"}
    # within 2 hops adds carol (via bob/erin); still not dave
    assert fw(adj, "alice", 2) == {"bob", "erin", "carol"}
    # within 3 hops reaches dave
    assert fw(adj, "alice", 3) == {"bob", "erin", "carol", "dave"}
    # unknown start -> nothing
    assert fw(adj, "nobody", 2) == set()

    # A payment ring A -> B -> C -> A (directed), plus a non-cycle leg A -> D.
    ring: Adj = {"A": ["B", "D"], "B": ["C"], "C": ["A"], "D": []}
    assert tri(ring, "A") is True          # A -> B -> C -> A
    assert tri(ring, "D") is False         # D is a sink, on no cycle
    # No triangle when the cycle is longer than 3 (A -> B -> C -> E -> A).
    square: Adj = {"A": ["B"], "B": ["C"], "C": ["E"], "E": ["A"]}
    assert tri(square, "A") is False


def tests() -> None:
    _run(_ref_friends_within, _ref_is_triangle)
    try:
        _run(friends_within, is_triangle)
        print("Your implementation: all cases pass.")
    except NotImplementedError:
        print("Not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()
    print("All tests passed.")
