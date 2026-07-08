"""
=============================================================================
Day 15 — Consensus, Replication & Quorums
=============================================================================

Probed at: Amazon, Google, Databricks, Uber, DE Shaw, Rubrik.

Day 14 said that under a partition you must choose C or A. This lesson is about
the machinery that lets you MOVE THE KNOB: quorum reads/writes (tune per-op) and
consensus/leader election (one agreed order of writes). We model an N-replica
quorum store IN-PROCESS and prove the central inequality by watching a read go
stale when the quorums don't overlap.

No real network, no real Raft. The "replicas" are objects; a "down" replica just
refuses to answer. The value is seeing R + W > N stop a stale read in the return
values, and R + W <= N let one through.

-----------------------------------------------------------------------------
REPLICATION, FIRST
-----------------------------------------------------------------------------
You keep N copies of the data so a node loss doesn't lose data or availability.
Two big families:
  - LEADER-BASED (single-leader): all writes go through one leader, which orders
    them and ships a replication log to followers. Reads can go to followers
    (scale, but may be stale) or the leader (fresh, but a bottleneck). This is
    Postgres/MySQL replication, Kafka partitions, Raft.
  - LEADERLESS (Dynamo-style): the client (or a coordinator) writes to several
    replicas directly and reads from several; QUORUMS reconcile. Cassandra,
    DynamoDB, Riak.

-----------------------------------------------------------------------------
QUORUMS — the one inequality to memorize
-----------------------------------------------------------------------------
With N replicas, a write waits for W acks and a read gathers R responses.

        R + W > N   guarantees the read set and any write set OVERLAP
                    in at least one replica -> the read sees the latest write.

Why: a write touched W replicas; a read touched R. If R + W > N, by pigeonhole
they share at least one replica, and that replica has the newest version — the
read picks the highest version it sees. If R + W <= N the sets can be DISJOINT
and the read can miss the write entirely (a stale read).

    N=3, W=2, R=2  ->  R+W=4 > 3  -> overlap guaranteed  (strong-ish reads)
    N=3, W=1, R=1  ->  R+W=2 <= 3 -> may be disjoint      (fast, may be stale)

Common tunings:
  W=N, R=1 : fast reads, slow/fragile writes (every replica must ack).
  W=1, R=N : fast writes, slow reads.
  W=R=quorum (floor(N/2)+1) : balanced; the usual default. Also, W > N/2
  guarantees two writes overlap, so there's a single latest version to pick.

"read-your-writes" falls out of R + W > N *for the same coordinator*: your write
hit W replicas, your later read of R replicas is guaranteed to include one of
them. That is the concrete mechanism behind Day 14's session guarantee.

-----------------------------------------------------------------------------
CONSENSUS & RAFT — at HLD altitude (no proof)
-----------------------------------------------------------------------------
Quorum voting gives you overlap but not a single agreed ORDER of operations and
not automatic leader handoff. CONSENSUS (Raft, Paxos, Zab) gives a replicated
LOG that every node agrees on, in the same order. Raft, the one to be able to
sketch:

  - TERMS: logical time. Each term has at most one leader; a term number only
    grows. A stale leader is detected because its term is old.
  - LEADER ELECTION: nodes are follower/candidate/leader. A follower that hears
    no heartbeat times out (randomized, to avoid split votes), becomes a
    candidate, bumps the term, and requests votes. A node grants ONE vote per
    term. A candidate that gets a MAJORITY (quorum!) becomes leader.
  - LOG REPLICATION: clients talk to the leader; the leader appends to its log
    and replicates to followers. An entry is COMMITTED once a majority have it —
    then it's applied to the state machine. Majority = quorum again.
  - SAFETY: because every commit needs a majority and a new leader must have the
    most up-to-date log, committed entries are never lost. Split-brain is
    impossible: two leaders would each need a majority, but two majorities of
    the same cluster must overlap.

The through-line: quorum/majority is the SAME idea powering both leaderless
reads (R+W>N) and leader-based consensus (commit needs a majority). If you
remember one thing, remember "majorities always overlap."

-----------------------------------------------------------------------------
WHY THIS MATTERS / THE GOTCHA
-----------------------------------------------------------------------------
Interviewers probe whether you can DERIVE, not recite, R+W>N, and whether you
understand it only bounds staleness — it does NOT by itself give linearizability
(concurrent writes, read-repair, and last-write-wins clock skew still bite).
The senior move: pick per-operation quorums for the consistency each op needs.
=============================================================================
"""

from __future__ import annotations

from typing import Optional


# --- N-replica leaderless quorum store (in-process simulation) --------------

class QuorumReplica:
    """One replica: stores (version, value) for a key and can be marked down.
    A version is a monotonically increasing integer assigned by the coordinator
    so we can pick 'the latest' when reads disagree."""

    def __init__(self, name: str):
        self.name = name
        self.up = True
        self._data: dict[str, tuple[int, object]] = {}

    def write(self, key: str, version: int, value: object) -> bool:
        if not self.up:
            return False
        cur = self._data.get(key)
        if cur is None or version > cur[0]:
            self._data[key] = (version, value)
        return True

    def read(self, key: str) -> Optional[tuple[int, object]]:
        if not self.up:
            return None
        return self._data.get(key)


class QuorumStore:
    """Leaderless store over N replicas with tunable R and W.

    write(): send to all replicas, succeed if >= W acked.
    read():  gather from all reachable replicas, succeed if >= R responded, and
             return the value with the HIGHEST version among them (read-repair-
             free last-write-wins by version).
    """

    def __init__(self, n: int, r: int, w: int):
        if not (1 <= r <= n and 1 <= w <= n):
            raise ValueError("need 1<=R<=N and 1<=W<=N")
        self.n, self.r, self.w = n, r, w
        self.replicas = [QuorumReplica(f"R{i}") for i in range(n)]
        self._version = 0

    def overlap_guaranteed(self) -> bool:
        """The theorem: R + W > N guarantees read/write sets intersect."""
        return self.r + self.w > self.n

    def write(self, key: str, value: object) -> int:
        """Assign a new version, fan out, require W acks. Returns the version."""
        self._version += 1
        acks = sum(rep.write(key, self._version, value) for rep in self.replicas)
        if acks < self.w:
            raise RuntimeError(f"write failed: {acks} acks < W={self.w}")
        return self._version

    def write_to_subset(self, key: str, value: object, indices: list[int]) -> int:
        """Deterministically write to ONLY the given replicas (models a write
        that reached exactly W replicas, e.g. the rest were slow/partitioned).
        Used to make the staleness demo reproducible."""
        self._version += 1
        for i in indices:
            self.replicas[i].write(key, self._version, value)
        return self._version

    def read_from_subset(self, key: str, indices: list[int]) -> Optional[object]:
        """Read from exactly the given replicas (models a read that gathered R
        responses from those replicas) and return the freshest value seen."""
        responses = [self.replicas[i].read(key) for i in indices]
        responses = [resp for resp in responses if resp is not None]
        if len(responses) < self.r:
            # Not enough replicas answered to satisfy the read quorum.
            return None
        latest = max(responses, key=lambda vv: vv[0])  # highest version wins
        return latest[1]


# --- Importable helper -------------------------------------------------------

def quorum_read_is_fresh(n: int, r: int, w: int) -> bool:
    """Pure predicate: does this (N,R,W) config guarantee a read sees the latest
    committed write? True iff R + W > N. This is the whole exam answer."""
    return r + w > n


# --- Demos ------------------------------------------------------------------

def demo_overlap_prevents_stale_read() -> None:
    """N=3, W=2, R=2 (R+W=4>3). Any W-write and any R-read must share a replica,
    so even a read that avoids one replica still sees the latest version."""
    store = QuorumStore(n=3, r=2, w=2)
    assert store.overlap_guaranteed()

    store.write("k", "v1")                      # version 1 everywhere
    # A newer write reaches only replicas {0,1} (exactly W=2).
    store.write_to_subset("k", "v2", indices=[0, 1])
    # A read that gathers R=2 from replicas {1,2} — note it AVOIDS replica 0.
    got = store.read_from_subset("k", indices=[1, 2])
    # Overlap at replica 1 (which has v2) rescues freshness.
    assert got == "v2", f"R+W>N should give the latest, got {got!r}"
    print("[ok] R+W>N (3,2,2): read overlaps the write set -> sees latest v2")


def demo_no_overlap_allows_stale_read() -> None:
    """N=3, W=1, R=1 (R+W=2<=3). The write set and read set can be DISJOINT, so
    a read can miss the newest write and return stale data."""
    store = QuorumStore(n=3, r=1, w=1)
    assert not store.overlap_guaranteed()

    store.write("k", "v1")                      # version 1 everywhere
    # New write lands on ONLY replica 0 (W=1).
    store.write_to_subset("k", "v2", indices=[0])
    # Read hits ONLY replica 2 (R=1) — disjoint from the write.
    got = store.read_from_subset("k", indices=[2])
    assert got == "v1", f"disjoint sets should return stale v1, got {got!r}"
    print("[ok] R+W<=N (3,1,1): disjoint sets -> read returns STALE v1")


def demo_read_your_writes_from_quorum() -> None:
    """Read-your-writes is R+W>N applied to the same coordinator: your write hit
    W replicas, your next R-read is guaranteed to include one of them."""
    store = QuorumStore(n=5, r=3, w=3)          # R+W=6>5
    assert store.overlap_guaranteed()
    store.write("profile", "old")
    # My write reaches the write quorum {0,1,2}.
    store.write_to_subset("profile", "new", indices=[0, 1, 2])
    # My read gathers {2,3,4}; overlap at replica 2 -> I see my own write.
    assert store.read_from_subset("profile", indices=[2, 3, 4]) == "new"
    print("[ok] read-your-writes: overlapping quorums surface my own latest write")


def demo_majorities_always_overlap() -> None:
    """The consensus through-line: any two majorities of N share a node. That's
    why a new Raft leader (majority vote) always overlaps the previous commit
    (majority replication) — no committed entry is ever lost, no split-brain."""
    n = 5
    majority = n // 2 + 1                        # 3
    # Two disjoint majorities would need 2*majority <= n; prove that's impossible.
    assert 2 * majority > n, "two majorities must overlap"
    print(f"[ok] majorities overlap: 2*{majority} > {n} — no two disjoint quorums")


def main() -> None:
    demo_overlap_prevents_stale_read()
    demo_no_overlap_allows_stale_read()
    demo_read_your_writes_from_quorum()
    demo_majorities_always_overlap()
    # The helper agrees with the simulation.
    assert quorum_read_is_fresh(3, 2, 2) is True
    assert quorum_read_is_fresh(3, 1, 1) is False
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Memorize and be able to DERIVE R + W > N: with N replicas, a W-write set and
#   an R-read set must share a replica, so the read sees the newest version.
#   R + W <= N lets the sets be disjoint -> stale reads (main() shows both).
# - Quorums let you tune consistency PER OPERATION: W=N/R=1 (fast reads), W=1/R=N
#   (fast writes), or W=R=majority (balanced default). W > N/2 also makes writes
#   totally ordered by version so there's a single 'latest' to return.
# - Read-your-writes is just R+W>N for the same coordinator: your write hit W,
#   your read hits R, they overlap — the concrete mechanism behind Day 14's
#   session guarantee.
# - Consensus (Raft) gives an agreed LOG ORDER and automatic leader handoff,
#   which bare quorum voting does not. Sketch: terms (logical time, one leader
#   each), randomized election timeouts, commit = replicated to a MAJORITY.
# - The unifying idea is "majorities always overlap" (2*(floor(N/2)+1) > N): it
#   powers leaderless reads AND makes Raft split-brain-proof and lossless.
# - Caveat for the interview: R+W>N bounds STALENESS, it is NOT linearizability
#   by itself — concurrent writes, clock-skew last-write-wins, and read-repair
#   still need care. Saying that is the senior signal.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Ongaro & Ousterhout, "In Search of an Understandable Consensus
#   Algorithm" (2014, USENIX ATC) — Raft: terms, leader election, log
#   replication, safety — https://raft.github.io/raft.pdf
# - raft.github.io — the interactive Raft visualization: watch elections,
#   heartbeats, and log commit on a majority — https://raft.github.io/
# - Leslie Lamport, "Paxos Made Simple" (2001) — the single-decree and
#   multi-Paxos consensus core Raft is an understandable retelling of —
#   https://lamport.azurewebsites.net/pubs/paxos-simple.pdf
# - DeCandia et al., "Dynamo: Amazon's Highly Available Key-value Store"
#   (2007, SOSP) — leaderless replication where R + W > N tunes staleness —
#   https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf
# =============================================================================
