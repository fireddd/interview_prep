"""
=============================================================================
Day 18b — Distributed Transactions: 2PC, 3PC, Paxos Commit & Sagas
=============================================================================

Probed at: Uber, Google, Amazon, Stripe, DE Shaw, Databricks — anywhere a single
business operation straddles two databases or two services.

Days 14-18 gave you ACID inside ONE database: a single lock manager, a single
undo log, a single commit record. The moment a transaction spans TWO nodes, the
commit itself becomes a distributed agreement problem — and the interesting
question stops being "what does the DB guarantee?" and becomes "who decides, and
what happens when the decider dies?"

This file is a CLEARLY-LABELED IN-PROCESS SIMULATION. There are no sockets, no
threads and no clocks. Failures are injected explicitly (`crash_at=`) and the
network is a Python function call, so every run is deterministic. What we model
is the STATE MACHINE and the FAILURE ARGUMENT — which is exactly the part an
interviewer probes.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
THE ATOMIC COMMIT PROBLEM. N participants each hold part of a transaction. Every
participant must reach the SAME decision (commit or abort), and a participant
that has said "I can commit" must be able to honour that even after a crash. The
protocols below differ only in how they survive the coordinator dying.

  a) TWO-PHASE COMMIT (2PC)

       Phase 1 (PREPARE / voting): coordinator asks each participant "can you
         commit?" A participant that answers YES must first make its changes
         DURABLE (write undo+redo, keep the locks) so it can honour either
         outcome after a crash. It has given up the right to abort unilaterally.
       Phase 2 (COMMIT / decision): if all voted YES, the coordinator writes a
         COMMIT record to its own log — that write IS the decision, the instant
         the transaction becomes committed — then tells everyone to apply.
         Any NO vote (or timeout) means ABORT.

       coordinator            p1            p2
            |-- prepare ----->|             |
            |-- prepare ------------------->|
            |<-- yes ---------|             |
            |<-- yes -----------------------|
            | [fsync COMMIT]  |             |   <-- the decision point
            |-- commit ------>|             |
            |-- commit -------------------->|

     WHY 2PC BLOCKS. Suppose every participant voted YES and then the
     coordinator crashes before anyone hears the decision. A participant is
     stuck in PREPARED. It cannot abort (maybe the coordinator decided commit)
     and it cannot commit (maybe another participant voted NO). It must WAIT —
     holding its locks — until the coordinator returns. Participants can gossip
     (the COOPERATIVE TERMINATION protocol): if any one of them already heard
     the decision, it can tell the others. But if the coordinator and every
     participant that heard the decision are all down, the rest genuinely
     cannot proceed. 2PC is a BLOCKING protocol, and the thing it blocks is
     your lock table.

  b) THREE-PHASE COMMIT (3PC) — the textbook answer, and a trap

       Phase 1 CAN-COMMIT   : collect votes (nobody is durable yet)
       Phase 2 PRE-COMMIT   : "everyone voted yes" — participants durably record
                              PRECOMMITTED. This is the extra phase: it publishes
                              the fact that the decision WILL be commit, before
                              anyone actually commits.
       Phase 3 DO-COMMIT    : apply.

     Now a participant that times out on the coordinator can decide for itself:
       - if it is PRECOMMITTED, everyone must have voted yes -> COMMIT
       - if it is only PREPARED, nobody has pre-committed  -> ABORT
     So 3PC is non-blocking... under a SYNCHRONOUS network with fail-STOP
     crashes and a perfect failure detector.

     WHY NOBODY USES IT. Drop the synchrony assumption and 3PC loses ATOMICITY,
     which is worse than blocking. Partition the cluster so that pre-committed
     participants are on one side and merely-prepared participants on the other.
     Each side times out. The first side commits. The second side aborts. The
     transaction both committed and aborted. A blocking protocol makes you wait;
     3PC under partition makes you WRONG. (See `demo_3pc_partition_breaks_atomicity`.)

  c) PAXOS/RAFT COMMIT — what production actually does

     The real defect in 2PC is not the two phases; it is that the COORDINATOR IS
     A SINGLE POINT OF FAILURE holding the only copy of the decision. So don't
     run one coordinator — replicate the decision through a consensus group. Any
     replica can then recover the outcome, so a coordinator crash costs you a
     leader election (milliseconds), not an unbounded stall.

     This is Gray & Lamport's "Consensus on Transaction Commit" and it is what
     Spanner does: 2PC across shards, where each shard AND the coordinator are
     themselves Paxos groups. 2PC is still the commit protocol; consensus makes
     each of its roles fault-tolerant. The right interview answer to "how do you
     get a non-blocking atomic commit?" is *this*, not 3PC.

  d) SAGA — give up atomicity on purpose

     Break the long transaction into a sequence of LOCAL transactions T1..Tn,
     each with a COMPENSATING transaction C1..Cn that semantically undoes it.
     Run forward; on failure at Ti, run C(i-1)..C1 backwards.

        T1 create order -> T2 reserve stock -> T3 charge card -> T4 ship
                                     failure at T3
        C2 release stock <- C1 cancel order

     A saga is ACD, not ACID: there is NO ISOLATION. Between T2 and T3 the world
     can see stock reserved for an order that will never be paid for. You buy
     back what isolation you need with COUNTERMEASURES: a semantic lock (an
     explicit `PENDING` status other readers must respect), commutative updates
     (`balance += x` rather than `balance = y`), or a reread-and-verify.

     Compensations are semantic, not physical: you cannot un-send an email, so
     you send an apology. They must be IDEMPOTENT (retries are guaranteed) and
     they must not themselves fail permanently — a compensation that can't
     succeed is an operator page, not a rollback.

     ORCHESTRATION (a central saga coordinator drives each step; easy to see the
     state, one thing to run) vs CHOREOGRAPHY (each service reacts to the
     previous service's event; no central component, but the flow exists only in
     everyone's head and cycles are easy to create). Prefer orchestration once
     you pass ~3 steps.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- 2PC (over a replicated coordinator): short, low-latency, small-fan-out writes
  that MUST be all-or-nothing across shards — a cross-shard transfer, a Spanner
  read-write transaction, an XA write to a DB plus a JMS broker.
- Saga: long-lived, multi-service business flows where holding locks for the
  duration is unacceptable — order fulfilment, travel booking, onboarding, any
  workflow with a human or a third-party API in the middle.
- Outbox + idempotent consumer: the boring 90% case — you don't need distributed
  atomicity, you need "write my DB row and publish my event exactly once."
  Write both in ONE local transaction (the row + an outbox row) and relay the
  outbox asynchronously. Reach for this BEFORE 2PC. (See Day 22.)

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- Don't use 2PC across microservices you don't own. It couples their
  availability to yours (any prepared participant blocks on your coordinator)
  and holds locks across a network hop. Availability multiplies downward.
- Don't use 2PC on a hot row. Prepared participants hold locks for the whole
  round trip; contention on the coordinator's critical path is a throughput cliff.
- Don't use 3PC. It trades blocking for a real atomicity violation under
  partition, and partitions are the one failure you are guaranteed to get.
- Don't use a Saga where you actually need isolation and the intermediate state
  is externally visible and harmful (a negative balance a user can withdraw).
  Either add a semantic lock or use a real transaction.
- Don't reach for any of these if a single-node transaction, or an outbox, will
  do. The best distributed transaction is the one you designed away by putting
  the two writes in the same database.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- IN-DOUBT / PREPARED TRANSACTION COUNT and their age. This is the 3am page: a
  prepared transaction is holding locks. In MySQL/Postgres, an abandoned
  prepared XA txn will silently block everything touching those rows, and a
  forgotten `PREPARE TRANSACTION` in Postgres also pins the oldest xmin and stops
  vacuum. Alert on age, not just count.
- COORDINATOR RECOVERY TIME and the number of transactions resolved by the
  recovery path rather than the happy path.
- SAGA: compensation rate (how often we roll back), compensation FAILURE rate
  (these need humans), step retry counts, and the age of the oldest saga stuck
  mid-flight.
- Lock wait time / deadlock rate on participants, since 2PC lengthens every
  lock's lifetime by a network round trip.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Walk me through 2PC and tell me exactly where it blocks."
   Prepare (participants make changes durable, keep locks, lose the right to
   abort) then commit (the coordinator's COMMIT log write is the decision). It
   blocks when the coordinator crashes after collecting all YES votes but before
   the decision reaches anyone: a PREPARED participant can't abort (the decision
   may have been commit) and can't commit (a peer may have voted no). It waits,
   holding locks. Cooperative termination rescues it only if some live
   participant already heard the decision.

Q: "So use 3PC?"
   No. 3PC's extra PRE-COMMIT phase gives participants enough information to
   decide after a timeout, but only under a synchronous network with fail-stop
   crashes. Under a network partition, pre-committed nodes commit and prepared
   nodes abort — atomicity is violated. Blocking is a liveness bug; that is a
   safety bug. In practice you keep 2PC and make the coordinator fault-tolerant
   by replicating its log through Paxos/Raft (Gray & Lamport, "Consensus on
   Transaction Commit"). That is what Spanner does.

Q: "Why can't we have a non-blocking atomic commit in general?"
   Atomic commit needs every correct participant to agree on one value; that is
   consensus, and with an asynchronous network and even one crash you cannot
   guarantee termination (FLP). Consensus-based commit doesn't dodge FLP — it
   just makes the common case fast and keeps SAFETY always, sacrificing liveness
   only while a quorum is unreachable.

Q: "2PC vs Saga?"
   2PC gives atomicity AND isolation but blocks and holds locks across the
   network — use it for short cross-shard writes inside one trust boundary.
   A saga gives atomicity (via compensation) and durability but NO isolation,
   and never blocks — use it for long, cross-service, human-speed workflows.
   The saga's cost is that you must design a semantic undo for every step, and
   handle the intermediate states other people can see.

Q: "Your saga's compensation fails. Now what?"
   You do not roll the rollback back. Compensations retry with backoff and must
   be idempotent; a compensation that exhausts retries goes to a dead-letter
   queue and pages a human, because the system is now in a state no code path
   knows how to fix. This is why you order saga steps to put the retriable,
   reversible work first and the irreversible work (charge the card, send the
   email) as late as possible.

Q: "Choreography or orchestration?"
   Choreography for 2-3 steps: no central component, services just react to
   events. Orchestration beyond that: the flow lives in one place you can read,
   log and query, instead of being an emergent property of everyone's event
   handlers. Temporal/Cadence exist because orchestration state is itself a
   durability problem.

=============================================================================
SIMULATION (a model, not a real transaction manager)
=============================================================================
Below: a 2PC coordinator with injectable crash points that demonstrates the
blocking window and cooperative termination; the same 2PC over a replicated
(Raft-like) coordinator log showing recovery instead of a stall; a 3PC run that
is non-blocking on a clean crash but VIOLATES ATOMICITY under partition; and an
orchestrated Saga with idempotent compensations plus the dirty read that proves
a saga has no isolation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Optional


# =============================================================================
# Shared vocabulary
# =============================================================================
class State(str, Enum):
    """Participant states. The durable ones are what survive a crash."""
    INIT = "INIT"
    PREPARED = "PREPARED"          # 2PC/3PC: durable, locks held, cannot abort alone
    PRECOMMITTED = "PRECOMMITTED"  # 3PC only: "the decision will be commit"
    COMMITTED = "COMMITTED"
    ABORTED = "ABORTED"


class Decision(str, Enum):
    COMMIT = "COMMIT"
    ABORT = "ABORT"


class Blocked(Exception):
    """Raised when a participant can make no safe unilateral decision."""


# =============================================================================
# 2PC
# =============================================================================
@dataclass
class Participant:
    """A resource manager with a durable log.

    `vote` is what it answers in phase 1. `heard_decision` models whether the
    phase-2 message reached it before the coordinator died — the difference
    between a participant that can rescue its peers and one that cannot.
    """
    name: str
    vote: Decision = Decision.COMMIT
    state: State = State.INIT
    heard_decision: Optional[Decision] = None
    alive: bool = True

    def prepare(self) -> Decision:
        """Phase 1. A YES vote is a durable promise: changes are flushed and
        locks stay held until someone tells us the outcome."""
        if self.vote is Decision.ABORT:
            self.state = State.ABORTED
            return Decision.ABORT
        self.state = State.PREPARED
        return Decision.COMMIT

    def apply(self, decision: Decision) -> None:
        """Phase 2."""
        self.heard_decision = decision
        self.state = State.COMMITTED if decision is Decision.COMMIT else State.ABORTED

    # -- recovery ------------------------------------------------------------
    def decide_alone(self) -> Decision:
        """What can this participant conclude with no coordinator?

        This is the whole argument for why 2PC blocks. INIT means we never
        promised anything, so a unilateral abort is safe. PREPARED means we gave
        up that right and genuinely do not know the outcome.
        """
        if self.state is State.INIT:
            return Decision.ABORT            # never promised; safe to abort
        if self.state in (State.COMMITTED, State.ABORTED):
            return Decision.COMMIT if self.state is State.COMMITTED else Decision.ABORT
        raise Blocked(f"{self.name} is PREPARED and cannot decide alone")


def cooperative_termination(stuck: Participant,
                            peers: list[Participant]) -> Decision:
    """Ask live peers whether anyone already learned the decision.

    Rescues `stuck` iff some live peer heard phase 2 (or unilaterally aborted).
    If every peer that knew is also down, we are still blocked — which is the
    point.
    """
    for p in peers:
        if p.alive and p.heard_decision is not None:
            return p.heard_decision
        if p.alive and p.state is State.ABORTED:
            return Decision.ABORT
    raise Blocked(f"{stuck.name}: no live peer knows the decision")


@dataclass
class Coordinator2PC:
    """`crash_at` injects a failure at a named point in the protocol."""
    participants: list[Participant]
    log: list[str] = field(default_factory=list)
    alive: bool = True

    def run(self, crash_at: Optional[str] = None,
            deliver_to: Optional[list[str]] = None) -> Optional[Decision]:
        """Returns the decision, or None if we died before making/announcing one.

        `deliver_to` limits which participants receive phase 2 — used to model a
        coordinator that dies part-way through the broadcast.
        """
        if crash_at == "before_prepare":
            self.alive = False
            return None

        votes = [p.prepare() for p in self.participants]
        decision = (Decision.COMMIT if all(v is Decision.COMMIT for v in votes)
                    else Decision.ABORT)

        if crash_at == "after_votes":
            # Died holding the votes. Nothing durable, nobody told. Worst case.
            self.alive = False
            return None

        # THE DECISION POINT: this log write is the commit.
        self.log.append(decision.value)

        if crash_at == "after_decision_logged":
            self.alive = False
            return None

        targets = self.participants
        if deliver_to is not None:
            targets = [p for p in self.participants if p.name in deliver_to]
        for p in targets:
            p.apply(decision)

        if crash_at == "during_broadcast":
            self.alive = False
        return decision


# =============================================================================
# 2PC over a replicated coordinator (Paxos/Raft commit)
# =============================================================================
@dataclass
class ReplicatedLog:
    """A consensus group standing in for the coordinator's log.

    The decision is durable once a QUORUM has it. A replacement coordinator
    reads it back, so a crash costs an election, not an unbounded stall.
    """
    replicas: int = 3
    entries: dict[int, str] = field(default_factory=dict)  # replica_id -> decision
    down: set[int] = field(default_factory=set)

    @property
    def quorum(self) -> int:
        return self.replicas // 2 + 1

    def append(self, decision: Decision) -> bool:
        live = [i for i in range(self.replicas) if i not in self.down]
        if len(live) < self.quorum:
            return False
        for i in live:
            self.entries[i] = decision.value
        return True

    def recover(self) -> Optional[Decision]:
        """Any quorum intersects any prior quorum, so a committed entry is seen."""
        live = [i for i in range(self.replicas) if i not in self.down]
        if len(live) < self.quorum:
            return None                     # no quorum: unavailable, but SAFE
        for i in live:
            if i in self.entries:
                return Decision(self.entries[i])
        return None


def run_paxos_commit(participants: list[Participant],
                     log: ReplicatedLog,
                     crash_leader_after_decision: bool = False) -> Decision:
    """2PC whose coordinator role is played by a consensus group."""
    votes = [p.prepare() for p in participants]
    decision = (Decision.COMMIT if all(v is Decision.COMMIT for v in votes)
                else Decision.ABORT)
    assert log.append(decision), "no quorum: we would abort, never diverge"

    if crash_leader_after_decision:
        # The leader dies right after the decision is durable, before telling
        # anyone. A new leader reads the decision back and finishes the job.
        recovered = log.recover()
        assert recovered is not None
        decision = recovered

    for p in participants:
        p.apply(decision)
    return decision


# =============================================================================
# 3PC
# =============================================================================
@dataclass
class Coordinator3PC:
    participants: list[Participant]
    alive: bool = True

    def run(self, crash_at: Optional[str] = None,
            precommit_only: Optional[list[str]] = None) -> Optional[Decision]:
        votes = [p.prepare() for p in self.participants]
        if any(v is Decision.ABORT for v in votes):
            for p in self.participants:
                p.apply(Decision.ABORT)
            return Decision.ABORT

        if crash_at == "after_votes":
            self.alive = False
            return None

        # Phase 2: publish "we WILL commit" to (some of) the participants.
        targets = self.participants
        if precommit_only is not None:
            targets = [p for p in self.participants if p.name in precommit_only]
        for p in targets:
            p.state = State.PRECOMMITTED

        if crash_at == "after_precommit":
            return None

        for p in self.participants:
            p.apply(Decision.COMMIT)
        return Decision.COMMIT


def decide_after_timeout_3pc(p: Participant) -> Decision:
    """The 3PC termination rule — non-blocking, and unsafe under partition.

    PRECOMMITTED implies everyone voted yes, so commit. PREPARED implies nobody
    pre-committed *as far as I can see*, so abort. Under a partition, "as far as
    I can see" is a lie, and the two sides decide differently.
    """
    if p.state is State.PRECOMMITTED:
        return Decision.COMMIT
    if p.state is State.PREPARED:
        return Decision.ABORT
    return Decision.ABORT


# =============================================================================
# Saga
# =============================================================================
@dataclass
class SagaStep:
    name: str
    action: Callable[[dict], None]
    compensation: Callable[[dict], None]


class SagaFailure(Exception):
    pass


@dataclass
class SagaOrchestrator:
    """Central orchestrator: run forward, compensate backwards on failure."""
    steps: list[SagaStep]
    executed: list[str] = field(default_factory=list)
    compensated: list[str] = field(default_factory=list)

    def run(self, ctx: dict) -> bool:
        for step in self.steps:
            try:
                step.action(ctx)
                self.executed.append(step.name)
            except SagaFailure:
                self._compensate(ctx)
                return False
        return True

    def _compensate(self, ctx: dict) -> None:
        """Backwards, over exactly the steps that succeeded."""
        for step in reversed(self.steps):
            if step.name in self.executed:
                step.compensation(ctx)
                self.compensated.append(step.name)


# =============================================================================
# Demos
# =============================================================================
def demo_2pc_happy_path() -> None:
    ps = [Participant("orders"), Participant("inventory")]
    c = Coordinator2PC(ps)
    assert c.run() is Decision.COMMIT
    assert all(p.state is State.COMMITTED for p in ps)
    print("[ok] 2PC happy path: all YES -> all COMMITTED")


def demo_2pc_one_no_vote_aborts() -> None:
    ps = [Participant("orders"), Participant("inventory", vote=Decision.ABORT)]
    c = Coordinator2PC(ps)
    assert c.run() is Decision.ABORT
    assert all(p.state is State.ABORTED for p in ps)
    print("[ok] 2PC: a single NO vote aborts the whole transaction")


def demo_2pc_blocks_when_coordinator_dies() -> None:
    """The canonical failure: everyone PREPARED, nobody knows the outcome."""
    ps = [Participant("orders"), Participant("inventory")]
    c = Coordinator2PC(ps)
    assert c.run(crash_at="after_votes") is None
    assert not c.alive
    assert all(p.state is State.PREPARED for p in ps)

    for p in ps:
        try:
            p.decide_alone()
            raise AssertionError("a PREPARED participant must not decide alone")
        except Blocked:
            pass
    # ...and gossip does not save them, because nobody heard phase 2.
    try:
        cooperative_termination(ps[0], ps[1:])
        raise AssertionError("expected to stay blocked")
    except Blocked:
        pass
    print("[ok] 2PC blocks: coordinator died after votes, both peers stuck "
          "PREPARED holding locks")


def demo_2pc_cooperative_termination_rescues() -> None:
    """If ONE participant heard the decision, it can unblock the others."""
    ps = [Participant("orders"), Participant("inventory")]
    c = Coordinator2PC(ps)
    # Coordinator delivers to `orders` only, then dies mid-broadcast.
    c.run(crash_at="during_broadcast", deliver_to=["orders"])
    assert ps[0].state is State.COMMITTED and ps[1].state is State.PREPARED

    rescued = cooperative_termination(ps[1], [ps[0]])
    ps[1].apply(rescued)
    assert rescued is Decision.COMMIT and ps[1].state is State.COMMITTED
    print("[ok] 2PC cooperative termination: a peer that heard COMMIT unblocks "
          "the rest")

    # But kill that peer too, and we are blocked again — no live node knows.
    ps2 = [Participant("orders"), Participant("inventory")]
    c2 = Coordinator2PC(ps2)
    c2.run(crash_at="during_broadcast", deliver_to=["orders"])
    ps2[0].alive = False
    try:
        cooperative_termination(ps2[1], [ps2[0]])
        raise AssertionError("expected to stay blocked")
    except Blocked:
        pass
    print("[ok] 2PC: kill the coordinator AND the one peer that knew -> blocked "
          "again (this is why 2PC is called blocking)")


def demo_paxos_commit_survives_coordinator_crash() -> None:
    """Replicate the decision; a crash costs an election, not a stall."""
    ps = [Participant("orders"), Participant("inventory")]
    log = ReplicatedLog(replicas=3)
    decision = run_paxos_commit(ps, log, crash_leader_after_decision=True)
    assert decision is Decision.COMMIT
    assert all(p.state is State.COMMITTED for p in ps)

    # Lose one replica: quorum (2 of 3) still holds, decision still readable.
    log.down.add(0)
    assert log.recover() is Decision.COMMIT
    # Lose a second: no quorum. We become UNAVAILABLE, never inconsistent.
    log.down.add(1)
    assert log.recover() is None
    print("[ok] Paxos commit: coordinator crash -> new leader recovers the "
          "decision; losing quorum costs availability, never atomicity")


def demo_3pc_nonblocking_on_clean_crash() -> None:
    """3PC's selling point, under the assumptions it needs."""
    ps = [Participant("orders"), Participant("inventory")]
    c = Coordinator3PC(ps)
    assert c.run(crash_at="after_precommit") is None
    assert all(p.state is State.PRECOMMITTED for p in ps)
    # Every participant times out and reaches the SAME conclusion alone.
    decisions = {decide_after_timeout_3pc(p) for p in ps}
    assert decisions == {Decision.COMMIT}
    print("[ok] 3PC: all PRECOMMITTED -> every participant independently "
          "commits after timeout, no blocking")


def demo_3pc_partition_breaks_atomicity() -> None:
    """The reason 3PC is a trap. Blocking is liveness; THIS is safety."""
    ps = [Participant("orders"), Participant("inventory")]
    c = Coordinator3PC(ps)
    # Coordinator reaches only `orders` with PRE-COMMIT, then the network splits.
    c.run(crash_at="after_precommit", precommit_only=["orders"])
    assert ps[0].state is State.PRECOMMITTED
    assert ps[1].state is State.PREPARED

    left = decide_after_timeout_3pc(ps[0])    # sees PRECOMMITTED -> commit
    right = decide_after_timeout_3pc(ps[1])   # sees PREPARED     -> abort
    assert left is Decision.COMMIT and right is Decision.ABORT
    assert left is not right, "atomicity violated — and that is the point"
    print("[ok] 3PC under partition: one side COMMITs, the other ABORTs — "
          "atomicity violated. Blocking (2PC) is the safer failure.")


def demo_saga_compensates_in_reverse() -> None:
    ctx = {"stock": 10, "order": None, "charged": False, "log": []}

    def create_order(c: dict) -> None:
        c["order"] = "o-1"; c["log"].append("create_order")

    def cancel_order(c: dict) -> None:
        c["order"] = None; c["log"].append("cancel_order")

    def reserve_stock(c: dict) -> None:
        c["stock"] -= 3; c["log"].append("reserve_stock")

    def release_stock(c: dict) -> None:
        c["stock"] += 3; c["log"].append("release_stock")

    def charge_card(c: dict) -> None:
        raise SagaFailure("card declined")

    def refund(c: dict) -> None:                      # never runs: T3 never succeeded
        c["charged"] = False; c["log"].append("refund")

    saga = SagaOrchestrator([
        SagaStep("order", create_order, cancel_order),
        SagaStep("stock", reserve_stock, release_stock),
        SagaStep("payment", charge_card, refund),
    ])
    assert saga.run(ctx) is False
    assert ctx["stock"] == 10, "stock must be restored"
    assert ctx["order"] is None, "order must be cancelled"
    # Compensations ran backwards, and only for steps that actually succeeded.
    assert saga.compensated == ["stock", "order"]
    assert "refund" not in ctx["log"]
    print("[ok] Saga: payment fails -> release_stock then cancel_order "
          "(reverse order, only for completed steps)")


def demo_saga_compensation_must_be_idempotent() -> None:
    """Retries are guaranteed, so a compensation run twice must equal once."""
    ctx = {"stock": 7, "released": set()}

    def release_once(c: dict, order_id: str = "o-1") -> None:
        if order_id in c["released"]:        # the idempotency key
            return
        c["released"].add(order_id)
        c["stock"] += 3

    release_once(ctx)
    release_once(ctx)                        # duplicate delivery
    release_once(ctx)
    assert ctx["stock"] == 10, "non-idempotent compensation would give 16"
    print("[ok] Saga: idempotent compensation — 3 deliveries, 1 effect")


def demo_saga_has_no_isolation() -> None:
    """The dirty read a saga cannot prevent, and the semantic lock that hides it."""
    ctx = {"stock": 10, "order_status": None}

    def reserve(c: dict) -> None:
        c["stock"] -= 3
        c["order_status"] = "PENDING"        # <- the semantic lock

    reserve(ctx)
    # A concurrent reader sees stock already decremented for an order that may
    # never be paid for. No isolation exists between saga steps.
    assert ctx["stock"] == 7
    assert ctx["order_status"] == "PENDING"
    # The countermeasure is not isolation; it is making the intermediate state
    # explicit so other readers can choose to ignore it.
    visible_to_customers = ctx["order_status"] == "CONFIRMED"
    assert visible_to_customers is False
    print("[ok] Saga: intermediate state IS visible (no isolation); a semantic "
          "lock (status=PENDING) is how you make it harmless")


def demo_how_real_systems_differ() -> None:
    print(
        "[note] How the real system differs: real 2PC runs over sockets with "
        "timeouts, fsynced WAL records at every state change, an XA/presumed-"
        "abort optimization so the coordinator can forget aborted txns, and a "
        "recovery scan that reconciles in-doubt transactions at startup. "
        "Production systems (Spanner, CockroachDB, YugabyteDB) replicate both "
        "the participants and the coordinator via Paxos/Raft, which is what "
        "removes the blocking window — nobody deploys 3PC. Sagas in production "
        "are durable workflows (Temporal, Cadence, Step Functions) whose event "
        "history is itself replicated. This file models the state machines and "
        "the failure arguments, not the networking or the durability."
    )


def main() -> None:
    demo_2pc_happy_path()
    demo_2pc_one_no_vote_aborts()
    demo_2pc_blocks_when_coordinator_dies()
    demo_2pc_cooperative_termination_rescues()
    demo_paxos_commit_survives_coordinator_crash()
    demo_3pc_nonblocking_on_clean_crash()
    demo_3pc_partition_breaks_atomicity()
    demo_saga_compensates_in_reverse()
    demo_saga_compensation_must_be_idempotent()
    demo_saga_has_no_isolation()
    demo_how_real_systems_differ()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - 2PC: a YES vote is a durable promise that surrenders the right to abort. The
#   coordinator's COMMIT log write IS the decision. It BLOCKS when the
#   coordinator dies after collecting votes — PREPARED participants hold locks
#   and cannot safely decide. Cooperative termination helps only if some live
#   peer already heard the outcome.
# - 3PC is a trap. Its PRE-COMMIT phase buys non-blocking termination only under
#   a synchronous network and fail-stop crashes; under a PARTITION, pre-committed
#   nodes commit while prepared nodes abort and ATOMICITY is violated. Prefer a
#   liveness bug (blocking) over a safety bug (divergence).
# - The production answer to "non-blocking atomic commit" is 2PC with the
#   coordinator's log replicated by Paxos/Raft (Gray & Lamport; Spanner). A
#   coordinator crash then costs a leader election. Losing quorum costs
#   AVAILABILITY, never atomicity.
# - A SAGA trades isolation for liveness: local transactions plus semantic
#   compensations, run backwards on failure. It is ACD, not ACID — intermediate
#   state is visible, so you add countermeasures (semantic locks like
#   status=PENDING, commutative updates, reread-and-verify).
# - Compensations must be IDEMPOTENT (retries are guaranteed) and ordered so the
#   irreversible steps (charge, ship, email) happen LAST. A compensation that
#   permanently fails is a human page, not a rollback.
# - Design the distributed transaction away first: two writes in one local
#   transaction plus an outbox relay beats 2PC for the overwhelming majority of
#   "update the DB and publish an event" problems.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Gray & Lamport, "Consensus on Transaction Commit" (2004) — why you replicate
#   the coordinator instead of adding a third phase; the Paxos Commit algorithm —
#   https://arxiv.org/abs/cs/0408036
# - Skeen, "Nonblocking Commit Protocols" (SIGMOD 1981) — the original 3PC paper,
#   including the synchrony assumptions everyone forgets to quote —
#   https://dl.acm.org/doi/10.1145/582318.582339
# - Garcia-Molina & Salem, "Sagas" (SIGMOD 1987) — the original: long-lived
#   transactions, compensating transactions, and what you give up —
#   https://www.cs.cornell.edu/andru/cs711/2002fa/reading/sagas.pdf
# - Corbett et al., "Spanner: Google's Globally-Distributed Database" (OSDI 2012)
#   — 2PC layered over Paxos groups, the shape of every modern answer —
#   https://research.google/pubs/spanner-googles-globally-distributed-database/
# - Fischer, Lynch & Paterson, "Impossibility of Distributed Consensus with One
#   Faulty Process" (1985) — why no atomic commit protocol can be both always-safe
#   and always-live on an asynchronous network —
#   https://groups.csail.mit.edu/tds/papers/Lynch/jacm85.pdf
# =============================================================================
