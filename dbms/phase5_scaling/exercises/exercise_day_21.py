"""
Exercise — Day 21: CAP & choosing a data store

Design/simulation exercise. Fill in the stubs, then check against the reference
and run tests().

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Part A — model CAP's C-vs-A choice UNDER PARTITION. Implement a two-replica
cluster with a cuttable link and a mode of "CP" or "AP":
  - write(replica, value): if linked, replicate to both (ok). If partitioned:
      CP -> return "unavailable" (refuse to stay consistent);
      AP -> write the target replica only (ok, but replicas diverge).
  - divergent(): True if the two replicas disagree.
Part B — implement recommend_store(access, consistency, relationships) returning
a short store-family label, capturing the decision guide from the lesson.

=============================================================================
QUIZ (answer before coding)
=============================================================================
Q1. State CAP precisely. When does the C-vs-A tradeoff actually apply?
Q2. What does a CP system do during a partition? What does an AP system do?
Q3. Order these strong->weak: eventual, linearizable, read-your-writes, causal.
Q4. Give a workload that fits key-value, one that fits a graph DB, and one that
    fits wide-column — and say why for each.
Q5. What does denormalization buy, and what does it cost?

--- ANSWERS ---
A1. Of Consistency, Availability, Partition-tolerance you can guarantee only two
    — but ONLY during a network partition. Since networks partition, you keep P
    and, during a partition, choose C or A. With no partition you get both.
A2. CP refuses/blocks requests it cannot make consistent (stays consistent,
    becomes unavailable on the cut side). AP keeps serving on both sides (stays
    available) and lets replicas diverge, reconciling later (eventual).
A3. linearizable > causal > read-your-writes > eventual (strongest to weakest).
A4. Key-value: session/cart lookup by a known key at high throughput (O(1) get/
    put, no joins). Graph: fraud rings / social "friends of friends" (multi-hop
    traversal is the core op). Wide-column: time-series/event ingestion at huge
    write volume, queried by partition key (Cassandra).
A5. Denormalization buys join-free, single-shot fast reads. It costs write
    amplification and update anomalies: one logical change must be fanned out to
    every duplicated copy, or you serve stale data.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations


class Cluster:
    def __init__(self, mode: str):
        # TODO(you): mode in {"CP","AP"}; two replica values (None); linked=True
        raise NotImplementedError

    def partition(self) -> None:
        raise NotImplementedError

    def heal(self) -> None:
        raise NotImplementedError

    def write(self, replica: str, value: str) -> str:
        # TODO(you): replica is "A" or "B". Return "ok" or "unavailable"
        #   linked        -> write both, "ok"
        #   partition+CP  -> "unavailable"
        #   partition+AP  -> write only the target, "ok"
        raise NotImplementedError

    def divergent(self) -> bool:
        # TODO(you): True if replica A value != replica B value
        raise NotImplementedError


def recommend_store(access: str, consistency: str, relationships: bool) -> str:
    # TODO(you): return a short label such as:
    #   "relational", "key-value", "document", "wide-column", "graph"
    # Guide: graph access -> "graph"; relationships & strong -> "relational";
    #        access "key_lookup" -> "key-value"; "document" -> "document";
    #        "wide_column" -> "wide-column"; else default "relational".
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefCluster:
    def __init__(self, mode: str):
        assert mode in ("CP", "AP")
        self.mode = mode
        self._val = {"A": None, "B": None}
        self.linked = True

    def partition(self) -> None:
        self.linked = False

    def heal(self) -> None:
        self.linked = True

    def write(self, replica: str, value: str) -> str:
        assert replica in ("A", "B")
        if self.linked:
            self._val["A"] = value
            self._val["B"] = value
            return "ok"
        if self.mode == "CP":
            return "unavailable"
        self._val[replica] = value          # AP: local write, diverge
        return "ok"

    def divergent(self) -> bool:
        return self._val["A"] != self._val["B"]


def _ref_recommend_store(access: str, consistency: str, relationships: bool) -> str:
    if access == "graph":
        return "graph"
    if relationships and consistency == "strong":
        return "relational"
    if access == "wide_column":
        return "wide-column"
    if access == "document":
        return "document"
    if access == "key_lookup":
        return "key-value"
    return "relational"


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # linked: both modes consistent + available
    for mode in ("CP", "AP"):
        c = _RefCluster(mode)
        assert c.write("A", "v1") == "ok"
        assert not c.divergent()

    # CP under partition refuses the write; never diverges
    cp = _RefCluster("CP")
    cp.write("A", "v1")
    cp.partition()
    assert cp.write("A", "v2") == "unavailable"
    assert not cp.divergent()
    cp.heal()

    # AP under partition accepts and diverges
    ap = _RefCluster("AP")
    ap.write("A", "v1")
    ap.partition()
    assert ap.write("A", "v2") == "ok"
    assert ap.divergent()

    # recommend_store decision guide
    assert _ref_recommend_store("relational", "strong", True) == "relational"
    assert _ref_recommend_store("key_lookup", "eventual", False) == "key-value"
    assert _ref_recommend_store("document", "eventual", False) == "document"
    assert _ref_recommend_store("wide_column", "eventual", False) == "wide-column"
    assert _ref_recommend_store("graph", "strong", True) == "graph"
    # relationships without strong consistency still isn't graph/kv here:
    assert _ref_recommend_store("anything", "eventual", True) == "relational"


if __name__ == "__main__":
    tests()
    print("All tests passed.")
