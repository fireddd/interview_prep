"""
Exercise -- Day 77: Redundancy and Failover
================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_77.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: In an active-passive failover configuration, what is the PRIMARY
    challenge when the standby takes over a trading session?
    A) Recompiling the trading application
    B) Re-establishing TCP connections and recovering sequence numbers
       to avoid duplicate or missed messages
    C) Switching the DNS entry to point to the new server
    D) Migrating the database to the standby node

Q2: What does LACP (Link Aggregation Control Protocol) provide in a
    trading network?
    A) Encryption of network traffic between data centers
    B) Bundling of multiple physical links into one logical link for
       bandwidth and redundancy
    C) Automatic routing of orders to the lowest-latency path
    D) Load balancing of FIX sessions across multiple gateways

Q3: In sequence-number-based protocols (like FIX), what happens if the
    failover system sends a message with a sequence number the exchange
    has already seen?
    A) The exchange silently accepts the duplicate
    B) The exchange responds with a Reject and may force a
       sequence reset or session disconnect
    C) The message is queued until the sequence gap is resolved
    D) The exchange automatically increments the sequence number

Q4: What is "split-brain" in the context of active-passive failover?
    A) When the network splits into two VLANs
    B) When both nodes believe they are the active primary, potentially
       sending duplicate or conflicting orders
    C) When the CPU is shared between trading and risk processes
    D) When the primary processes buy orders and the standby processes sells

Q5: What is the typical heartbeat interval for detecting node failure
    in ultra-low-latency trading systems?
    A) 30-60 seconds (standard TCP keepalive)
    B) 5-10 seconds (application-level health check)
    C) 100-500 milliseconds (sub-second detection is critical)
    D) 1-5 minutes (to avoid false positives)

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  The standby must resume the FIX session with correct inbound and
        outbound sequence numbers. Sending a wrong sequence number causes
        the exchange to reject messages or force a resync, causing
        precious seconds of downtime.

Q2 = B  LACP (IEEE 802.3ad) bonds multiple physical Ethernet links into a
        single logical channel, providing both increased bandwidth and link
        redundancy. If one link fails, traffic continues on the remaining
        links.

Q3 = B  FIX and similar protocols enforce strictly incrementing sequence
        numbers. A duplicate sequence number triggers a Reject (MsgType=3)
        and may cause a forced logout, requiring a sequence number reset
        negotiation.

Q4 = B  Split-brain occurs when network partition makes each node unable
        to see the other's heartbeat, so both promote themselves to active.
        This can cause duplicate orders, conflicting position states, and
        serious financial risk.

Q5 = C  HFT systems use sub-second heartbeat intervals (often 100-500ms)
        because even a few seconds of undetected failure means missed
        trading opportunities or unmanaged risk exposure.
"""

import time
import threading
import queue
from typing import Dict, List, Optional, Tuple, Callable
from enum import Enum
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# ============================================================================
# Exercise 1: Heartbeat Monitor
# ============================================================================
# Implement a heartbeat monitoring system that detects node failures
# based on missed heartbeats and triggers failover callbacks.

class HeartbeatMonitor:
    """
    Monitors heartbeats from a remote node. If no heartbeat is received
    within the timeout window, declares the node dead and invokes a
    failover callback.
    """

    def __init__(self, node_id: str, timeout_ms: float,
                 max_missed: int = 3):
        """
        Args:
            node_id: identifier of the node being monitored
            timeout_ms: expected interval between heartbeats (milliseconds)
            max_missed: number of consecutive missed heartbeats before
                        declaring failure
        """
        self.node_id = node_id
        self.timeout_ms = timeout_ms
        self.max_missed = max_missed
        self.last_heartbeat: Optional[float] = None  # timestamp
        self.missed_count = 0
        self.is_alive = True
        self.callbacks: List[Callable] = []
        self.heartbeat_log: List[dict] = []

    def register_callback(self, callback: Callable):
        """Register a function to call when node is declared dead."""
        self.callbacks.append(callback)

    def receive_heartbeat(self, timestamp: float):
        """
        Process an incoming heartbeat.

        Updates last_heartbeat, resets missed_count, sets is_alive = True.
        Logs the event.
        """
        # TODO: Implement heartbeat reception
        pass

    def check(self, current_time: float) -> bool:
        """
        Check if the monitored node is still alive.

        Compare current_time against last_heartbeat + timeout_ms.
        If overdue, increment missed_count. If missed_count >= max_missed,
        set is_alive = False and invoke all callbacks.

        Returns:
            True if node is still considered alive.
        """
        # TODO: Implement liveness check
        pass

    def get_latency_stats(self) -> dict:
        """
        Compute min, max, avg interval between consecutive heartbeats
        from heartbeat_log.

        Returns:
            {"min_ms": float, "max_ms": float, "avg_ms": float, "count": int}
        """
        # TODO: Implement statistics calculation
        pass


# ============================================================================
# Exercise 2: Failover with Sequence Recovery
# ============================================================================
# Simulate a primary/standby system where the standby must recover
# the correct sequence number state when taking over.

class SequencedMessage:
    def __init__(self, seq_num: int, msg_type: str, payload: str):
        self.seq_num = seq_num
        self.msg_type = msg_type
        self.payload = payload


class SequenceManager:
    """
    Manages inbound and outbound sequence numbers for a FIX-like session.
    Supports snapshotting state for replication to standby.
    """

    def __init__(self):
        self.outbound_seq = 1
        self.inbound_seq = 1
        self.sent_messages: List[SequencedMessage] = []
        self.received_messages: List[SequencedMessage] = []

    def next_outbound(self) -> int:
        """Get and increment the next outbound sequence number."""
        seq = self.outbound_seq
        self.outbound_seq += 1
        return seq

    def validate_inbound(self, seq_num: int) -> str:
        """
        Validate an inbound sequence number.
        Returns:
            "OK" if seq_num matches expected
            "GAP" if seq_num > expected (messages were missed)
            "DUPLICATE" if seq_num < expected
        """
        # TODO: Implement sequence validation
        pass

    def snapshot(self) -> dict:
        """
        Create a snapshot of current sequence state for replication.
        Returns dict with outbound_seq, inbound_seq, and count of
        sent/received messages.
        """
        # TODO: Implement snapshot
        pass

    def restore(self, snapshot: dict):
        """
        Restore sequence state from a snapshot (used by standby on failover).
        """
        # TODO: Implement restore
        pass


def simulate_failover(primary: SequenceManager, standby: SequenceManager,
                      messages_before_failure: int,
                      snapshot_interval: int) -> dict:
    """
    Simulate a primary processing messages, snapshotting periodically,
    then failing. Standby restores from last snapshot and must handle
    the gap.

    Args:
        primary: the primary SequenceManager
        standby: the standby SequenceManager
        messages_before_failure: how many messages primary processes
        snapshot_interval: how often primary snapshots to standby

    Returns:
        {
            "messages_processed": int,
            "last_snapshot_at": int,
            "gap_size": int,  # messages between last snapshot and failure
            "standby_outbound_after_restore": int,
            "standby_inbound_after_restore": int,
        }
    """
    # TODO: Implement failover simulation
    # 1. Primary processes messages, incrementing outbound seq each time
    # 2. Every snapshot_interval messages, snapshot to standby
    # 3. After messages_before_failure, primary "fails"
    # 4. Standby restores from last snapshot
    # 5. Calculate and return the gap
    pass


# ============================================================================
# Exercise 3: Active-Passive State Machine
# ============================================================================
# Model the state transitions of an active-passive node.

class NodeRole(Enum):
    STANDBY = "STANDBY"
    ACTIVE = "ACTIVE"
    FENCED = "FENCED"  # isolated to prevent split-brain


class NodeEvent(Enum):
    PEER_HEARTBEAT_LOST = "PEER_HEARTBEAT_LOST"
    PEER_HEARTBEAT_RESTORED = "PEER_HEARTBEAT_RESTORED"
    PROMOTE = "PROMOTE"
    DEMOTE = "DEMOTE"
    FENCE = "FENCE"
    UNFENCE = "UNFENCE"


class ActivePassiveNode:
    """
    State machine for an active-passive failover node.

    Valid transitions:
        STANDBY + PEER_HEARTBEAT_LOST -> ACTIVE (auto-promote)
        STANDBY + PROMOTE -> ACTIVE
        ACTIVE + DEMOTE -> STANDBY
        ACTIVE + FENCE -> FENCED
        FENCED + UNFENCE -> STANDBY
        STANDBY + FENCE -> FENCED
    """

    def __init__(self, node_id: str, initial_role: NodeRole = NodeRole.STANDBY):
        self.node_id = node_id
        self.role = initial_role
        self.transition_log: List[dict] = []
        self.epoch = 0  # incremented on each promotion

    def handle_event(self, event: NodeEvent, timestamp: float = 0.0) -> bool:
        """
        Process a state machine event. Apply the transition if valid.
        Log all transitions (including rejected ones).

        Returns:
            True if the transition was applied, False if rejected.
        """
        # TODO: Implement the state machine
        # Follow the valid transitions listed above
        # Increment epoch on promotion to ACTIVE
        # Log every event with: node_id, old_role, new_role, event, timestamp, accepted
        pass

    def get_history(self) -> List[dict]:
        """Return the transition log."""
        return self.transition_log


# ============================================================================
# Exercise 4: Split-Brain Detection
# ============================================================================
# Detect and resolve split-brain scenarios where both nodes think
# they are active.

class ClusterMonitor:
    """
    Monitors a two-node cluster and detects split-brain conditions.
    Uses epoch numbers and a witness/arbiter to resolve conflicts.
    """

    def __init__(self):
        self.nodes: Dict[str, ActivePassiveNode] = {}
        self.network_partition = False
        self.events_log: List[dict] = []

    def add_node(self, node: ActivePassiveNode):
        self.nodes[node.node_id] = node

    def detect_split_brain(self) -> bool:
        """
        Check if multiple nodes have role == ACTIVE.
        Returns True if split-brain detected.
        """
        # TODO: Implement split-brain detection
        pass

    def resolve_split_brain(self, strategy: str = "highest_epoch") -> Optional[str]:
        """
        Resolve a split-brain by fencing all but the chosen active node.

        Strategies:
            "highest_epoch": keep the node with the highest epoch number
            "lowest_id": keep the node whose node_id sorts first (tie-breaker)

        Returns:
            node_id of the surviving active node, or None if no split-brain.
        """
        # TODO: Implement resolution
        # 1. Detect if split-brain exists
        # 2. Among active nodes, pick winner based on strategy
        # 3. FENCE all other active nodes
        # 4. Log the resolution
        pass

    def simulate_partition_and_recovery(
        self, node_a_id: str, node_b_id: str, partition_duration_steps: int
    ) -> List[dict]:
        """
        Simulate a network partition between two nodes:
        1. Both nodes lose each other's heartbeat
        2. Standby promotes itself (split-brain)
        3. After partition_duration_steps, detect and resolve

        Returns:
            Timeline of events as list of dicts.
        """
        # TODO: Implement partition simulation
        # 1. Record initial state
        # 2. Both nodes handle PEER_HEARTBEAT_LOST
        # 3. Check for split-brain
        # 4. Resolve using highest_epoch strategy
        # 5. Return timeline
        pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

# ============================================================================
# Solutions
# ============================================================================

def _solution_heartbeat_monitor():
    class Sol(HeartbeatMonitor):
        def receive_heartbeat(self, timestamp):
            self.last_heartbeat = timestamp
            self.missed_count = 0
            self.is_alive = True
            self.heartbeat_log.append({"time": timestamp, "event": "received"})

        def check(self, current_time):
            if self.last_heartbeat is None:
                return True
            elapsed = (current_time - self.last_heartbeat) * 1000
            if elapsed > self.timeout_ms:
                self.missed_count += 1
                self.heartbeat_log.append(
                    {"time": current_time, "event": "missed",
                     "count": self.missed_count})
                if self.missed_count >= self.max_missed:
                    self.is_alive = False
                    for cb in self.callbacks:
                        cb(self.node_id, current_time)
            return self.is_alive

        def get_latency_stats(self):
            times = [e["time"] for e in self.heartbeat_log
                     if e["event"] == "received"]
            if len(times) < 2:
                return {"min_ms": 0, "max_ms": 0, "avg_ms": 0,
                        "count": len(times)}
            intervals = [(times[i+1] - times[i]) * 1000
                         for i in range(len(times) - 1)]
            return {
                "min_ms": round(min(intervals), 2),
                "max_ms": round(max(intervals), 2),
                "avg_ms": round(sum(intervals) / len(intervals), 2),
                "count": len(times),
            }
    return Sol


def _solution_sequence_manager():
    class Sol(SequenceManager):
        def validate_inbound(self, seq_num):
            if seq_num == self.inbound_seq:
                self.inbound_seq += 1
                return "OK"
            elif seq_num > self.inbound_seq:
                return "GAP"
            else:
                return "DUPLICATE"

        def snapshot(self):
            return {
                "outbound_seq": self.outbound_seq,
                "inbound_seq": self.inbound_seq,
                "sent_count": len(self.sent_messages),
                "received_count": len(self.received_messages),
            }

        def restore(self, snapshot):
            self.outbound_seq = snapshot["outbound_seq"]
            self.inbound_seq = snapshot["inbound_seq"]
    return Sol


def _solution_simulate_failover(primary_cls, standby_cls,
                                 messages_before_failure, snapshot_interval):
    primary = primary_cls()
    standby = standby_cls()
    last_snapshot = None
    last_snapshot_at = 0
    for i in range(1, messages_before_failure + 1):
        seq = primary.next_outbound()
        primary.sent_messages.append(
            SequencedMessage(seq, "D", f"order_{i}"))
        if i % snapshot_interval == 0:
            last_snapshot = primary.snapshot()
            last_snapshot_at = i
    if last_snapshot:
        standby.restore(last_snapshot)
    gap = messages_before_failure - last_snapshot_at
    return {
        "messages_processed": messages_before_failure,
        "last_snapshot_at": last_snapshot_at,
        "gap_size": gap,
        "standby_outbound_after_restore": standby.outbound_seq,
        "standby_inbound_after_restore": standby.inbound_seq,
    }


def _solution_active_passive_node():
    TRANSITIONS = {
        (NodeRole.STANDBY, NodeEvent.PEER_HEARTBEAT_LOST): NodeRole.ACTIVE,
        (NodeRole.STANDBY, NodeEvent.PROMOTE): NodeRole.ACTIVE,
        (NodeRole.ACTIVE, NodeEvent.DEMOTE): NodeRole.STANDBY,
        (NodeRole.ACTIVE, NodeEvent.FENCE): NodeRole.FENCED,
        (NodeRole.FENCED, NodeEvent.UNFENCE): NodeRole.STANDBY,
        (NodeRole.STANDBY, NodeEvent.FENCE): NodeRole.FENCED,
    }

    class Sol(ActivePassiveNode):
        def handle_event(self, event, timestamp=0.0):
            old_role = self.role
            key = (self.role, event)
            if key in TRANSITIONS:
                self.role = TRANSITIONS[key]
                if self.role == NodeRole.ACTIVE:
                    self.epoch += 1
                self.transition_log.append({
                    "node_id": self.node_id, "old_role": old_role.value,
                    "new_role": self.role.value, "event": event.value,
                    "timestamp": timestamp, "accepted": True,
                })
                return True
            self.transition_log.append({
                "node_id": self.node_id, "old_role": old_role.value,
                "new_role": old_role.value, "event": event.value,
                "timestamp": timestamp, "accepted": False,
            })
            return False
    return Sol


def _solution_cluster_monitor():
    SolNode = _solution_active_passive_node()

    class Sol(ClusterMonitor):
        def detect_split_brain(self):
            active = [n for n in self.nodes.values()
                      if n.role == NodeRole.ACTIVE]
            return len(active) > 1

        def resolve_split_brain(self, strategy="highest_epoch"):
            if not self.detect_split_brain():
                return None
            active = [n for n in self.nodes.values()
                      if n.role == NodeRole.ACTIVE]
            if strategy == "highest_epoch":
                active.sort(key=lambda n: (-n.epoch, n.node_id))
            else:
                active.sort(key=lambda n: n.node_id)
            winner = active[0]
            for node in active[1:]:
                node.handle_event(NodeEvent.FENCE)
                self.events_log.append({
                    "action": "FENCE",
                    "node": node.node_id,
                    "reason": f"split_brain_{strategy}",
                })
            self.events_log.append({
                "action": "RESOLVE",
                "winner": winner.node_id,
                "strategy": strategy,
            })
            return winner.node_id

        def simulate_partition_and_recovery(self, node_a_id, node_b_id,
                                            partition_duration_steps):
            timeline = []
            a = self.nodes[node_a_id]
            b = self.nodes[node_b_id]
            timeline.append({
                "step": 0, "event": "initial",
                "a_role": a.role.value, "b_role": b.role.value,
            })
            a.handle_event(NodeEvent.PEER_HEARTBEAT_LOST, 1.0)
            b.handle_event(NodeEvent.PEER_HEARTBEAT_LOST, 1.0)
            timeline.append({
                "step": 1, "event": "partition",
                "a_role": a.role.value, "b_role": b.role.value,
                "split_brain": self.detect_split_brain(),
            })
            for step in range(2, 2 + partition_duration_steps):
                timeline.append({
                    "step": step, "event": "partitioned",
                    "a_role": a.role.value, "b_role": b.role.value,
                })
            winner = self.resolve_split_brain("highest_epoch")
            timeline.append({
                "step": 2 + partition_duration_steps,
                "event": "resolved",
                "winner": winner,
                "a_role": a.role.value, "b_role": b.role.value,
            })
            return timeline
    return Sol


# ============================================================================
# Test Harness
# ============================================================================

if __name__ == "__main__":
    passed = 0
    failed = 0

    def check(name, got, expected):
        global passed, failed
        if got == expected:
            passed += 1
            print(f"  [PASS] {name}")
        else:
            failed += 1
            print(f"  [FAIL] {name}: expected {expected}, got {got}")

    # -- Test Heartbeat Monitor --
    print("=== Exercise 1: Heartbeat Monitor ===")
    hm = HeartbeatMonitor("node-1", timeout_ms=200, max_missed=3)
    failover_triggered = [False]
    hm.register_callback(lambda nid, t: failover_triggered.__setitem__(0, True))

    SolHM = _solution_heartbeat_monitor()
    sol_hm = SolHM("node-1", timeout_ms=200, max_missed=3)

    hm.receive_heartbeat(1.0)
    sol_hm.receive_heartbeat(1.0)
    hm.receive_heartbeat(1.2)
    sol_hm.receive_heartbeat(1.2)
    hm.receive_heartbeat(1.4)
    sol_hm.receive_heartbeat(1.4)

    alive1 = hm.check(1.5)
    sol_hm.check(1.5)
    if alive1 is not None:
        check("Heartbeat alive after recent beat", alive1, True)
    else:
        failed += 1
        print("  [FAIL] check returned None")

    for t in [1.7, 1.9, 2.1]:
        hm.check(t)
    if hm.is_alive is not None:
        check("Heartbeat dead after 3 missed", hm.is_alive, False)
    else:
        failed += 1
        print("  [FAIL] is_alive is None")

    stats = hm.get_latency_stats()
    sol_stats = sol_hm.get_latency_stats()
    if stats is not None:
        check("Heartbeat stats count", stats["count"], sol_stats["count"])
    else:
        failed += 1
        print("  [FAIL] get_latency_stats returned None")

    # -- Test Sequence Manager --
    print("\n=== Exercise 2: Failover with Sequence Recovery ===")
    sm = SequenceManager()
    v1 = sm.validate_inbound(1)
    if v1 is not None:
        check("Seq validate OK", v1, "OK")
    else:
        failed += 1
        print("  [FAIL] validate_inbound returned None")

    v2 = sm.validate_inbound(5)
    if v2 is not None:
        check("Seq validate GAP", v2, "GAP")
    else:
        failed += 1
        print("  [FAIL] validate_inbound returned None")

    snap = sm.snapshot()
    if snap is not None:
        check("Snapshot outbound", snap["outbound_seq"], 1)
    else:
        failed += 1
        print("  [FAIL] snapshot returned None")

    SolSM = _solution_sequence_manager()
    fo_result = simulate_failover(SequenceManager, SequenceManager, 100, 25)
    sol_fo = _solution_simulate_failover(SolSM, SolSM, 100, 25)
    if fo_result is not None:
        check("Failover gap size", fo_result["gap_size"], sol_fo["gap_size"])
        check("Failover last snapshot", fo_result["last_snapshot_at"],
              sol_fo["last_snapshot_at"])
    else:
        failed += 1
        print("  [FAIL] simulate_failover returned None")

    # -- Test Active-Passive State Machine --
    print("\n=== Exercise 3: Active-Passive State Machine ===")
    node = ActivePassiveNode("A", NodeRole.STANDBY)
    r1 = node.handle_event(NodeEvent.PROMOTE, 1.0)
    if r1 is not None:
        check("Promote from STANDBY", r1, True)
        check("Role after promote", node.role, NodeRole.ACTIVE)
    else:
        failed += 1
        print("  [FAIL] handle_event returned None")

    r2 = node.handle_event(NodeEvent.PROMOTE, 2.0)
    if r2 is not None:
        check("Promote from ACTIVE rejected", r2, False)
    else:
        failed += 1
        print("  [FAIL] handle_event returned None")

    r3 = node.handle_event(NodeEvent.FENCE, 3.0)
    if r3 is not None:
        check("Fence from ACTIVE", r3, True)
        check("Role after fence", node.role, NodeRole.FENCED)
    else:
        failed += 1
        print("  [FAIL] handle_event returned None")

    # -- Test Split-Brain Detection --
    print("\n=== Exercise 4: Split-Brain Detection ===")
    cm = ClusterMonitor()
    na = ActivePassiveNode("node-A", NodeRole.ACTIVE)
    na.epoch = 2
    nb = ActivePassiveNode("node-B", NodeRole.ACTIVE)
    nb.epoch = 1
    cm.add_node(na)
    cm.add_node(nb)

    sb = cm.detect_split_brain()
    if sb is not None:
        check("Split-brain detected", sb, True)
    else:
        failed += 1
        print("  [FAIL] detect_split_brain returned None")

    winner = cm.resolve_split_brain("highest_epoch")
    SolCM = _solution_cluster_monitor()
    sol_cm = SolCM()
    SolNode = _solution_active_passive_node()
    sol_na = SolNode("node-A", NodeRole.ACTIVE)
    sol_na.epoch = 2
    sol_nb = SolNode("node-B", NodeRole.ACTIVE)
    sol_nb.epoch = 1
    sol_cm.add_node(sol_na)
    sol_cm.add_node(sol_nb)
    sol_winner = sol_cm.resolve_split_brain("highest_epoch")
    if winner is not None:
        check("Split-brain winner", winner, sol_winner)
    else:
        failed += 1
        print("  [FAIL] resolve_split_brain returned None")

    print(f"\n{'='*50}")
    print(f"Results: {passed} passed, {failed} failed")
