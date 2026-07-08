"""
=============================================================================
Day 21 — CAP, Consistency Models, and Choosing SQL vs NoSQL
=============================================================================

Probed at: Google, Amazon, DE Shaw, Databricks — the "which database?" round.

Once data spans machines (Days 19–20), the machines can lose contact with each
other: a NETWORK PARTITION. The CAP theorem is a precise statement about what
you must give up when that happens — and it is constantly misquoted. This file
nails the definition, models it as an IN-PROCESS SIMULATION (two replicas whose
"link" you can cut), lays out the consistency-model ladder, and gives a small
deterministic `recommend_store(...)` that turns workload attributes into a
store recommendation you can defend in an interview.

-----------------------------------------------------------------------------
CAP, STATED PRECISELY (this exact phrasing is the point)
-----------------------------------------------------------------------------
Of Consistency, Availability, and Partition-tolerance, you can guarantee only
TWO — but ONLY WHEN A PARTITION IS HAPPENING.
  - CONSISTENCY (C): every read sees the most recent write (linearizable).
  - AVAILABILITY (A): every request to a non-failed node gets a non-error reply.
  - PARTITION TOLERANCE (P): the system keeps working when the network drops
    messages between nodes.
Because networks WILL partition, P is not optional for a distributed system.
So the real, only-under-partition choice is C vs A:
  - CP: during a partition, refuse requests that can't be made consistent
    (return errors / block) -> stays consistent, sacrifices availability.
  - AP: during a partition, keep serving on both sides -> stays available, but
    the two sides diverge and you must reconcile later (eventual consistency).
When there is NO partition, a good system delivers BOTH C and A. CAP only forces
the tradeoff during the partition. (PACELC extends it: Else, in normal
operation, you also trade Latency vs Consistency.)

        NO partition:  you can have C AND A.
        partition hits: ---> CP: reject/block (consistent, unavailable)
                        ---> AP: accept on both (available, divergent)

-----------------------------------------------------------------------------
THE CONSISTENCY LADDER (strong -> weak)
-----------------------------------------------------------------------------
  LINEARIZABLE  : reads always see the latest committed write; behaves like one
                  copy. Strongest, most expensive across a WAN.
  SEQUENTIAL / CAUSAL : operations respect causal order (if A caused B, everyone
                  sees A before B), but concurrent ops may be seen in different
                  orders. A sweet spot for many apps.
  READ-YOUR-WRITES / MONOTONIC : per-client guarantees (see your own writes;
                  never go backwards in time) layered on eventual consistency.
  EVENTUAL      : if writes stop, replicas converge "eventually". Cheapest, most
                  available; the app must tolerate temporary disagreement.

-----------------------------------------------------------------------------
RELATIONAL vs THE NoSQL FAMILIES
-----------------------------------------------------------------------------
  RELATIONAL (Postgres/MySQL): rows+schema, JOINs, multi-row ACID txns, ad-hoc
      queries. Default choice when relationships and strong consistency matter.
  KEY-VALUE (DynamoDB/Redis): O(1) get/put by key, massive scale, no joins.
      For known-access-pattern, high-throughput lookups (sessions, carts).
  DOCUMENT (MongoDB): self-contained JSON docs, flexible schema, query within a
      doc. For aggregates read/written as a unit (a product with its variants).
  WIDE-COLUMN (Cassandra/HBase): partitioned rows with wide, sparse columns,
      tuned for huge write throughput and time-series; query = your partition key.
  GRAPH (Neo4j): nodes+edges, cheap multi-hop traversal. For relationship-first
      questions (fraud rings, social graph, "friends of friends who liked X").

-----------------------------------------------------------------------------
DENORMALIZATION — the NoSQL tax you pay knowingly
-----------------------------------------------------------------------------
NoSQL stores usually can't JOIN at scale, so you PRE-JOIN by duplicating data
(embed the author's name inside every post). Reads get fast and single-shot; the
cost is WRITE AMPLIFICATION and UPDATE ANOMALIES — change the author's name and
you must fan out an update to every copy, or accept staleness. Normalize for
write integrity, denormalize for read speed; know which you're buying.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass


# --- CAP simulation: two replicas with a cuttable link ----------------------

class Replica:
    """One node holding a (version, value). Part of a two-node cluster whose
    interconnect can be partitioned. Pure in-memory simulation."""

    def __init__(self, name: str):
        self.name = name
        self.version = 0
        self.value: str | None = None


class CutLinkCluster:
    """Two replicas + a `linked` flag. Under a partition (linked=False) the
    cluster must choose CP (reject writes it can't replicate) or AP (accept on
    one side and diverge). We model BOTH modes to make the tradeoff concrete.
    """

    def __init__(self, mode: str):
        assert mode in ("CP", "AP")
        self.mode = mode
        self.a = Replica("A")
        self.b = Replica("B")
        self.linked = True

    def partition(self) -> None:
        self.linked = False

    def heal(self) -> None:
        self.linked = True

    def write(self, replica: Replica, value: str) -> str:
        """Write to `replica`. Returns "ok" or "unavailable".

        Linked: replicate synchronously to both (consistent + available).
        Partitioned + CP: refuse (can't guarantee consistency) -> unavailable.
        Partitioned + AP: accept locally only -> available but now divergent.
        """
        if self.linked:
            for r in (self.a, self.b):
                r.version += 1
                r.value = value
            return "ok"
        # network is down between A and B
        if self.mode == "CP":
            return "unavailable"           # sacrifice A to keep C
        replica.version += 1               # AP: sacrifice C to keep A
        replica.value = value
        return "ok"

    def divergent(self) -> bool:
        """True if the two replicas disagree (only possible after AP writes)."""
        return self.a.value != self.b.value


# --- Store recommendation engine (deterministic, importable) ----------------

@dataclass(frozen=True)
class Workload:
    """The workload attributes an interviewer hands you. Keep them crisp."""
    access: str            # 'key_lookup' | 'document' | 'relational' | 'graph' |
                           # 'wide_column' | 'analytics'
    consistency: str       # 'strong' | 'eventual'
    relationships: bool    # are cross-entity JOIN-style relationships central?
    scale: str             # 'single_node' | 'horizontal'
    flexible_schema: bool  # does the schema change often / vary per record?


def recommend_store(w: Workload) -> str:
    """Map a workload to a store family with a one-line justification.

    This is a heuristic decision guide, not gospel — but it captures the
    reasoning an interviewer wants to hear: match the access pattern and the
    consistency need to the engine built for them.
    """
    # Relationship-first traversal -> graph, regardless of scale.
    if w.access == "graph":
        return "Neo4j (graph) — multi-hop traversals over relationships are its core op"

    # Heavy analytical scans/aggregations -> columnar analytics engine.
    if w.access == "analytics":
        return ("ClickHouse / BigQuery (columnar OLAP) — scan-heavy aggregates over "
                "columns, not row-at-a-time OLTP")

    # Strong consistency + real relationships + joins -> relational.
    if w.relationships and w.consistency == "strong":
        if w.scale == "horizontal":
            return ("NewSQL (CockroachDB / Spanner) — relational + ACID that also "
                    "shards horizontally")
        return ("PostgreSQL (relational) — JOINs + multi-row ACID transactions for "
                "related, strongly-consistent data")

    # Huge write throughput / time-series, query by partition key -> wide-column.
    if w.access == "wide_column":
        return ("Cassandra (wide-column) — massive write throughput and time-series, "
                "queried by partition key (eventual consistency)")

    # Self-contained aggregates with a shifting schema -> document.
    if w.access == "document" or (w.flexible_schema and not w.relationships):
        return ("MongoDB (document) — flexible self-contained JSON aggregates read/"
                "written as a unit")

    # Known-key, high-throughput lookups -> key-value.
    if w.access == "key_lookup":
        return ("DynamoDB / Redis (key-value) — O(1) get/put by key at scale for a "
                "known access pattern")

    # Fallback: when in doubt and relationships exist, relational is the safe default.
    return "PostgreSQL (relational) — the safe default until a specific need forces NoSQL"


# --- Demos ------------------------------------------------------------------

def demo_cap_cp_vs_ap() -> None:
    print("Demo 1: CAP only bites UNDER A PARTITION — CP vs AP behavior")

    # With the link up, both modes are consistent AND available.
    for mode in ("CP", "AP"):
        c = CutLinkCluster(mode)
        assert c.write(c.a, "v1") == "ok"
        assert not c.divergent()               # both replicas hold v1
    print("  link UP: both CP and AP clusters are consistent AND available")

    # CP under partition: refuse the write to stay consistent.
    cp = CutLinkCluster("CP")
    cp.write(cp.a, "v1")
    cp.partition()
    result = cp.write(cp.a, "v2")
    print(f"  CP + partition: write -> {result!r} (rejected to preserve consistency)")
    assert result == "unavailable"
    assert not cp.divergent()                  # never diverged

    # AP under partition: accept the write, replicas now disagree.
    ap = CutLinkCluster("AP")
    ap.write(ap.a, "v1")
    ap.partition()
    result = ap.write(ap.a, "v2")              # only replica A sees v2
    print(f"  AP + partition: write -> {result!r} (accepted; replicas now diverge)")
    assert result == "ok"
    assert ap.divergent()                      # A=v2, B=v1 until healed
    assert ap.a.value == "v2" and ap.b.value == "v1"


def demo_denormalization_tradeoff() -> None:
    print("Demo 2: denormalization — fast reads bought with write amplification")
    # Normalized: author name stored once; a post read must 'join' to get it.
    authors = {1: "Ada"}
    posts_norm = [{"id": 10, "author_id": 1, "text": "hi"},
                  {"id": 11, "author_id": 1, "text": "yo"}]
    joined = [{**p, "author": authors[p["author_id"]]} for p in posts_norm]  # a JOIN
    assert all(p["author"] == "Ada" for p in joined)

    # Denormalized: author name COPIED into every post -> read needs no join...
    posts_denorm = [{"id": 10, "author": "Ada", "text": "hi"},
                    {"id": 11, "author": "Ada", "text": "yo"}]
    # ...but renaming the author must fan out to EVERY copy (write amplification).
    writes = 0
    for p in posts_denorm:
        p["author"] = "Ada Lovelace"
        writes += 1
    print(f"  normalized: 1 author row, reads pay a join")
    print(f"  denormalized: reads are join-free, but the rename touched {writes} rows")
    assert writes == len(posts_denorm)         # update anomaly surface = N copies


def demo_recommendations() -> None:
    print("Demo 3: recommend_store maps workload -> engine")
    cases = [
        (Workload("relational", "strong", True, "single_node", False), "PostgreSQL"),
        (Workload("relational", "strong", True, "horizontal", False), "NewSQL"),
        (Workload("key_lookup", "eventual", False, "horizontal", False), "key-value"),
        (Workload("document", "eventual", False, "horizontal", True), "document"),
        (Workload("wide_column", "eventual", False, "horizontal", False), "wide-column"),
        (Workload("graph", "strong", True, "single_node", False), "graph"),
        (Workload("analytics", "eventual", False, "horizontal", False), "OLAP"),
    ]
    for w, expected_fragment in cases:
        rec = recommend_store(w)
        print(f"  {w.access:12s} / {w.consistency:8s} -> {rec.split(' — ')[0]}")
        assert expected_fragment in rec, (w, rec)


def main() -> None:
    demo_cap_cp_vs_ap()
    print()
    demo_denormalization_tradeoff()
    print()
    demo_recommendations()
    print("\nAll CAP / store-selection demos passed (in-process SIMULATION).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - CAP is a claim about PARTITIONS ONLY: since networks partition, you keep P
#   and, DURING a partition, choose CP (reject/block to stay consistent) or AP
#   (keep serving and diverge). With no partition you get both C and A. PACELC
#   adds the Else: even healthy, you trade Latency vs Consistency.
# - Consistency is a ladder, not a bit: linearizable > causal/sequential >
#   read-your-writes/monotonic > eventual. Pick the weakest level the app can
#   tolerate; stronger costs latency and availability.
# - Match the engine to the access pattern: relational for joins + strong ACID;
#   key-value for known-key high-throughput lookups; document for self-contained
#   aggregates; wide-column for write-heavy time-series; graph for traversals;
#   columnar for analytics. recommend_store() encodes exactly this reasoning.
# - Denormalization trades write amplification + update anomalies for join-free
#   reads. Normalize for integrity, denormalize for read speed — and say which.
# - The interviewer is testing whether you say "it depends on the workload" AND
#   can then name the specific attribute (consistency need, access pattern,
#   relationships, scale) that decides it — not whether you memorized CAP.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Gilbert, S. & Lynch, N., "Brewer's Conjecture..." (2002, SIGACT News) —
#   the formal proof that C, A, and P cannot all hold under an async
#   partition —
#   https://www.cs.cornell.edu/courses/cs6464/2009sp/papers/brewer.pdf
# - Brewer, E., "CAP Twelve Years Later: How the 'Rules' Have Changed" (2012)
#   — why the tradeoff only bites DURING a partition, plus PACELC —
#   https://www.infoq.com/articles/cap-twelve-years-later-how-the-rules-have-changed/
# - Jepsen — "Consistency Models" — the full strong->weak ladder mapped, with
#   which models stay available under a partition —
#   https://jepsen.io/consistency
# - Corbett, J. C. et al., "Spanner: Google's Globally-Distributed Database"
#   (2012, OSDI) — TrueTime buying externally-consistent txns across a WAN —
#   https://research.google.com/archive/spanner-osdi2012.pdf
# =============================================================================
