"""
=============================================================================
Day 14 — CAP, PACELC & Consistency Models
=============================================================================

Probed at: Amazon (DynamoDB team loves this), Uber, DE Shaw, Google, Databricks.

CAP is the most MISQUOTED theorem in interviews. If you say "pick two of
consistency, availability, partition tolerance" you have already failed the
question. This lesson states it correctly and models the choice IN-PROCESS: a
tiny two-replica store that we deliberately PARTITION so you can watch the CP
side reject and the AP side serve stale.

There is NO real network here — a "partition" is just a boolean flag that stops
one replica from talking to the other. The point is to make the tradeoff appear
in the return values, not to build a real database.

-----------------------------------------------------------------------------
CAP, STATED CORRECTLY
-----------------------------------------------------------------------------
CAP is about what happens DURING a network PARTITION (P) — when nodes cannot
talk to each other. Partitions are not optional in a distributed system; the
network WILL drop packets, so you don't "choose" P. What you choose, WHEN a
partition is happening, is between:

  C (Consistency, specifically LINEARIZABILITY): every read sees the latest
    acknowledged write, or an error. One global, up-to-date view.
  A (Availability): every request to a live node gets a non-error response,
    even if that response might be stale.

During a partition you cannot have both: a node cut off from the latest write
must either REFUSE to answer (choose C, sacrifice A) or ANSWER WITH STALE DATA
(choose A, sacrifice C). That is the entire theorem.

    Client ---write X=1---> [Replica A] ~~X~~  [Replica B] <---read X--- Client
                                          ^ partition: A can't reach B
    CP choice: B says "unavailable / error"        (never lies, may refuse)
    AP choice: B returns X=0 (its stale value)      (always answers, may lie)

-----------------------------------------------------------------------------
PACELC — the half of the story CAP forgets
-----------------------------------------------------------------------------
CAP only speaks about the (rare) partitioned case. PACELC extends it to the
common case:

  IF Partition:  choose between Availability and Consistency   (the CAP part)
  ELSE:          choose between Latency and Consistency         (the "EC" part)

Even with a healthy network, strong consistency costs LATENCY: to guarantee a
read sees the latest write you must coordinate (quorum, leader round-trip,
consensus) before answering. Relax consistency and you can answer from the
nearest replica immediately. So the real design axis is *always* on: you pay
for consistency in availability when partitioned and in latency when not.

+----------------------+------+--------+--------------------------------+
| Store                | CAP  | PACELC | Typical use                    |
+----------------------+------+--------+--------------------------------+
| DynamoDB (default)   | AP   | PA/EL  | carts, sessions, ecommerce KV  |
| Cassandra            | AP   | PA/EL  | write-heavy, time-series       |
| MongoDB (default)    | CP   | PC/EC  | general apps, documents        |
| Spanner              | CP   | PC/EC  | global txns, strong SQL        |
| HBase / BigTable     | CP   | PC/EC  | wide-column, analytics         |
| Single-node RDBMS    | CA*  | -/EC   | OLTP, ACID, joins              |
+----------------------+------+--------+--------------------------------+
  CAP = choice DURING a partition; PACELC = (P)artition -> A/C, (E)lse -> L/C.
  * A single node has no partitions to tolerate, so CAP's "CA" is degenerate;
    PACELC has no P-branch, only the Else (consistent) case.
  Notes: DynamoDB/Cassandra/Mongo are TUNABLE (e.g. DynamoDB strong reads,
  Mongo w:majority) — the row shows the common default. Spanner pays latency
  for global linearizability via TrueTime + Paxos.

-----------------------------------------------------------------------------
CONSISTENCY MODELS — the vocabulary they probe (strong -> weak)
-----------------------------------------------------------------------------
- STRONG (linearizable): reads see the latest write, as if one copy existed.
  Costs coordination/latency. The gold standard, the expensive one.
- CAUSAL: writes that are causally related (this one "happened-before" that
  one) are seen in that order by everyone; concurrent writes may differ. Cheaper
  than strong, preserves cause->effect (e.g. reply never shows before its post).
- READ-YOUR-WRITES (a session guarantee): a client always sees its OWN prior
  writes, even if others lag. What users actually notice ("I posted it, where
  is it?"). Often given by pinning the client to the primary or a quorum read.
- MONOTONIC READS (a session guarantee): once you've seen a value, you never
  see an OLDER one on a later read. No going back in time within a session.
- EVENTUAL: if writes stop, replicas eventually converge. Says NOTHING about
  what you read in the meantime. The weakest useful model; cheapest, most
  available.

The gotcha they're testing: can you name a WEAKER-than-strong model that still
gives a good UX? "Read-your-writes + monotonic reads" is the senior answer for
social/feed systems — cheap, available, and users never see time travel.

-----------------------------------------------------------------------------
WHY THIS MATTERS
-----------------------------------------------------------------------------
Almost every design question has a hidden consistency requirement. Money and
inventory usually need strong/linearizable (double-spend is unacceptable).
Likes, view counts, feeds, presence tolerate eventual. Stating which parts of
YOUR system are CP and which are AP — and why — is the mark of a senior answer.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


# --- A deliberately tiny two-replica store we can partition -----------------

class Replica:
    """One copy of a single register (key -> value). No networking; a replica
    is just a dict plus a version, so we can compare who is fresher."""

    def __init__(self, name: str):
        self.name = name
        self._data: dict[str, tuple[int, object]] = {}  # key -> (version, value)

    def apply(self, key: str, version: int, value: object) -> None:
        cur = self._data.get(key)
        if cur is None or version > cur[0]:
            self._data[key] = (version, value)

    def read_local(self, key: str) -> tuple[int, Optional[object]]:
        v = self._data.get(key)
        return (0, None) if v is None else v


class Unavailable(RuntimeError):
    """CP systems raise this instead of returning a possibly-stale value."""


@dataclass
class TwoReplicaStore:
    """A leader (A) + follower (B). Writes go to the leader and REPLICATE to the
    follower — unless a partition is up, in which case replication is dropped.

    `mode` picks the behavior of a read served from a replica cut off from the
    latest write: "CP" refuses, "AP" serves what it has (possibly stale).
    """

    mode: str  # "CP" or "AP"
    leader: Replica = field(default_factory=lambda: Replica("A"))
    follower: Replica = field(default_factory=lambda: Replica("B"))
    partitioned: bool = False
    _version: int = 0

    def partition(self, on: bool = True) -> None:
        """Cut (or heal) the link between leader and follower."""
        self.partitioned = on

    def write(self, key: str, value: object) -> None:
        """Write to the leader; replicate to the follower unless partitioned."""
        self._version += 1
        self.leader.apply(key, self._version, value)
        if not self.partitioned:
            self.follower.apply(key, self._version, value)

    def read_from_follower(self, key: str) -> Optional[object]:
        """Read served by the follower — the node that may have MISSED the last
        write because of a partition. This is where CAP forces a choice."""
        fver, fval = self.follower.read_local(key)
        if self.partitioned and fver < self._version:
            # The follower is behind the leader AND cannot catch up right now.
            if self.mode == "CP":
                raise Unavailable(
                    f"{self.follower.name} is behind and partitioned: refusing "
                    f"to serve stale (CP)"
                )
            # AP: answer with whatever we have, even though it's stale.
        return fval

    def heal_and_replicate(self, key: str) -> None:
        """Partition ends: leader ships its latest to the follower (anti-entropy).
        This is how an AP system 'eventually' converges."""
        self.partitioned = False
        ver, val = self.leader.read_local(key)
        self.follower.apply(key, ver, val)


# --- Importable helper: classify a system on the PACELC axes ----------------

def classify_pacelc(when_partitioned: str, else_case: str) -> str:
    """Return a PACELC label like 'PA/EL' from the two choices.

    when_partitioned: "A" or "C"   (availability vs consistency under partition)
    else_case:        "L" or "C"   (latency vs consistency when healthy)

    This is the exact shorthand a senior candidate uses to place a datastore.
    """
    if when_partitioned not in ("A", "C"):
        raise ValueError("when_partitioned must be 'A' or 'C'")
    if else_case not in ("L", "C"):
        raise ValueError("else_case must be 'L' or 'C'")
    return f"P{when_partitioned}/E{else_case}"


# --- Demos ------------------------------------------------------------------

def demo_cp_refuses_under_partition() -> None:
    store = TwoReplicaStore(mode="CP")
    store.write("x", 1)
    assert store.read_from_follower("x") == 1          # healthy: follower fresh

    store.partition(True)
    store.write("x", 2)                                # only leader sees it
    # Follower is stale AND partitioned: CP refuses rather than lie.
    refused = False
    try:
        store.read_from_follower("x")
    except Unavailable:
        refused = True
    assert refused, "CP store must refuse a stale read under partition"
    print("[ok] CP: under partition the follower REFUSES (sacrifices A for C)")


def demo_ap_serves_stale_then_converges() -> None:
    store = TwoReplicaStore(mode="AP")
    store.write("x", 1)
    store.partition(True)
    store.write("x", 2)                                # leader=2, follower=1

    stale = store.read_from_follower("x")
    assert stale == 1, "AP store should serve the stale value, not error"
    print(f"[ok] AP: under partition the follower SERVES STALE (x={stale}) "
          f"— chose A over C")

    store.heal_and_replicate("x")                      # partition ends
    assert store.read_from_follower("x") == 2          # eventual convergence
    print("[ok] AP: after the partition heals it CONVERGES (eventual consistency)")


def demo_pacelc_classification() -> None:
    dynamo = classify_pacelc(when_partitioned="A", else_case="L")
    spanner = classify_pacelc(when_partitioned="C", else_case="C")
    assert dynamo == "PA/EL"     # available under partition, low latency else
    assert spanner == "PC/EC"    # consistent always, pays latency
    print(f"[ok] PACELC labels: DynamoDB={dynamo}, Spanner={spanner}")


def demo_consistency_model_ladder() -> None:
    """A read-your-writes + monotonic-reads session, modeled as a version watermark.

    We DON'T pin to the leader; instead the client remembers the highest version
    it has ever observed and refuses to accept anything older (monotonic reads),
    while its own writes bump that watermark (read-your-writes)."""
    seen_version = 0
    timeline: list[int] = []

    def observe(version: int) -> int:
        """Return the version the client is allowed to 'see' given its session
        guarantees. Never regresses below what it has already seen."""
        nonlocal seen_version
        effective = max(version, seen_version)  # monotonic: never go backwards
        seen_version = effective
        timeline.append(effective)
        return effective

    # Client writes v3 (read-your-writes: it must never see < 3 afterward).
    observe(3)
    # A lagging replica offers v1; monotonic reads forbids showing older data.
    got = observe(1)
    assert got == 3, "monotonic reads / read-your-writes must not show v1 < v3"
    # A fresher replica offers v5; that's allowed to move forward.
    got = observe(5)
    assert got == 5
    # Timeline is non-decreasing — no time travel within the session.
    assert timeline == sorted(timeline), timeline
    print(f"[ok] session guarantees: observed versions {timeline} never regress")


def main() -> None:
    demo_cp_refuses_under_partition()
    demo_ap_serves_stale_then_converges()
    demo_pacelc_classification()
    demo_consistency_model_ladder()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - CAP is NOT "pick 2 of 3". Partitions are a fact, not a choice; the theorem
#   says that DURING a partition you must choose Consistency (refuse/err) OR
#   Availability (serve possibly-stale). Saying "pick two" fails the question.
# - PACELC completes it: Else (no partition) you still trade Latency vs
#   Consistency — strong reads need coordination, which costs latency even on a
#   healthy network. The consistency knob is ALWAYS costing you something.
# - Place datastores with the shorthand: DynamoDB/Cassandra = PA/EL, Spanner =
#   PC/EC (TrueTime + Paxos pays latency for global linearizability).
# - Know the model ladder strong -> causal -> read-your-writes -> monotonic
#   reads -> eventual. "Read-your-writes + monotonic reads" is the cheap,
#   available answer for feeds/social: users never see their own write vanish
#   or time-travel backwards.
# - Design answer pattern: split the system — money/inventory = CP/linearizable
#   (double-spend is fatal); likes/views/presence/feed = AP/eventual. Naming
#   which parts are which, and why, is the senior signal.
# - This file is a SIMULATION: a "partition" is a boolean that drops replication;
#   real systems detect it via timeouts/failure detectors and use quorums or
#   consensus (Day 15) to make the C-vs-A choice concrete.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Gilbert & Lynch, "Brewer's Conjecture and the Feasibility of
#   Consistent, Available, Partition-Tolerant Web Services" (2002) — the
#   formal proof that C and A are impossible together under a partition —
#   https://groups.csail.mit.edu/tds/papers/Gilbert/Brewer2.pdf
# - Daniel Abadi, "Consistency Tradeoffs in Modern Distributed Database
#   System Design" (2012) — PACELC: else-no-partition you still trade
#   Latency vs Consistency —
#   https://www.cs.umd.edu/~abadi/papers/abadi-pacelc.pdf
# =============================================================================
