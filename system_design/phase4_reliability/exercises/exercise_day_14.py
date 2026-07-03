"""
Exercise — Day 14: CAP, PACELC & Consistency Models

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Model a replicated register you can PARTITION, then implement BOTH the CP and
the AP behavior over the same code so the tradeoff shows up in the return values
(not in prose). You will also write the tiny PACELC classifier.

Fill in the stubs marked TODO(you). A `tests()` function asserts a reference
implementation, so you can check your understanding against it. Deterministic,
stdlib only, no real network — a "partition" is a boolean that drops replication.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why is "CAP = pick two of three" wrong? What are you ACTUALLY choosing, and
    when?
Q2. A shopping cart chooses to always accept "add to cart" even during a network
    partition, reconciling later. Is that CP or AP? What consistency anomaly can
    a user see?
Q3. Give the PACELC classification of DynamoDB and of Google Spanner, and say
    what each pays.
Q4. Order these strongest -> weakest: eventual, causal, strong (linearizable),
    read-your-writes. Which two are SESSION guarantees?
Q5. Your service shows a user their own just-posted comment reliably, but two
    different users might briefly see different comment counts. Which consistency
    model(s) are you providing, and why is that a reasonable choice?

--- ANSWERS ---
A1. Partitions are a fact of distributed systems, not a choice — you can't
    "give up P". The theorem is only about what happens DURING a partition: a
    node cut off from the latest write must either refuse to answer (choose C,
    lose A) or answer with stale data (choose A, lose C). So you choose between
    C and A, and only while partitioned.
A2. AP: it stays available and serves/accepts writes despite the partition. The
    anomaly: conflicting concurrent updates (two devices both "add", or an item
    re-appears after being removed — the classic Dynamo "deleted item
    resurrection") must be merged on heal; the user can briefly see a stale or
    conflicting cart.
A3. DynamoDB = PA/EL: under Partition it stays Available; Else it favors low
    Latency (reads from a replica). It pays with weaker/eventual consistency.
    Spanner = PC/EC: under Partition it stays Consistent (may reject); Else still
    Consistent. It pays LATENCY (TrueTime commit-wait + Paxos coordination).
A4. strong (linearizable) > causal > read-your-writes > eventual. Read-your-
    writes and monotonic reads are the SESSION guarantees (per-client), weaker
    than global causal/strong but exactly what users notice.
A5. Read-your-writes (you always see your own comment) plus eventual consistency
    for the aggregate count. Reasonable because a wrong count for a moment is
    harmless, but a user not seeing their own post feels broken — you spend your
    consistency budget where users actually notice.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from typing import Optional


class Unavailable(RuntimeError):
    """A CP store raises this instead of serving stale data under partition."""


class PartitionableRegister:
    """A leader + follower holding one key. Writes go to the leader and replicate
    to the follower UNLESS partitioned. `mode` is "CP" or "AP" and decides what a
    stale, partitioned follower does on read."""

    def __init__(self, mode: str):
        # TODO(you): store mode; leader/follower each as (version, value) or None;
        # a partitioned flag; a monotonically increasing version counter.
        raise NotImplementedError

    def partition(self, on: bool = True) -> None:
        # TODO(you): set the partition flag
        raise NotImplementedError

    def write(self, value: object) -> None:
        # TODO(you): bump version, write leader; replicate to follower unless
        # partitioned.
        raise NotImplementedError

    def read_follower(self) -> Optional[object]:
        # TODO(you): if partitioned AND follower is behind the leader's version:
        #   mode == "CP" -> raise Unavailable
        #   mode == "AP" -> return the follower's (stale) value
        # otherwise return the follower's value.
        raise NotImplementedError

    def heal(self) -> None:
        # TODO(you): clear the partition and copy the leader's latest to the
        # follower (anti-entropy / convergence).
        raise NotImplementedError


def classify_pacelc(when_partitioned: str, else_case: str) -> str:
    # TODO(you): return "P<A|C>/E<L|C>", validating the inputs.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefRegister:
    def __init__(self, mode: str):
        if mode not in ("CP", "AP"):
            raise ValueError("mode must be 'CP' or 'AP'")
        self.mode = mode
        self._leader: Optional[tuple[int, object]] = None
        self._follower: Optional[tuple[int, object]] = None
        self._partitioned = False
        self._version = 0

    def partition(self, on: bool = True) -> None:
        self._partitioned = on

    def write(self, value: object) -> None:
        self._version += 1
        self._leader = (self._version, value)
        if not self._partitioned:
            self._follower = (self._version, value)

    def read_follower(self) -> Optional[object]:
        fver = self._follower[0] if self._follower else 0
        if self._partitioned and fver < self._version:
            if self.mode == "CP":
                raise Unavailable("behind + partitioned: refusing stale (CP)")
            # AP falls through and serves whatever it has.
        return self._follower[1] if self._follower else None

    def heal(self) -> None:
        self._partitioned = False
        self._follower = self._leader


def _ref_classify(when_partitioned: str, else_case: str) -> str:
    if when_partitioned not in ("A", "C"):
        raise ValueError("when_partitioned must be 'A' or 'C'")
    if else_case not in ("L", "C"):
        raise ValueError("else_case must be 'L' or 'C'")
    return f"P{when_partitioned}/E{else_case}"


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # CP refuses a stale read under partition.
    cp = _RefRegister("CP")
    cp.write("v1")
    assert cp.read_follower() == "v1"          # healthy read is fine
    cp.partition(True)
    cp.write("v2")                             # follower misses it
    refused = False
    try:
        cp.read_follower()
    except Unavailable:
        refused = True
    assert refused, "CP must refuse a stale read"

    # AP serves stale, then converges after heal.
    ap = _RefRegister("AP")
    ap.write("v1")
    ap.partition(True)
    ap.write("v2")
    assert ap.read_follower() == "v1", "AP serves stale, not an error"
    ap.heal()
    assert ap.read_follower() == "v2", "AP converges after heal"

    # PACELC classifier.
    assert _ref_classify("A", "L") == "PA/EL"   # DynamoDB
    assert _ref_classify("C", "C") == "PC/EC"   # Spanner
    for bad in (("X", "L"), ("A", "X")):
        raised = False
        try:
            _ref_classify(*bad)
        except ValueError:
            raised = True
        assert raised

    print("All tests passed.")


if __name__ == "__main__":
    tests()
