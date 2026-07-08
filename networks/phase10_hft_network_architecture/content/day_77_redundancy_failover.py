"""
Day 77: Redundancy and Failover in HFT Networks
=================================================

Topics Covered:
    1. Active-Passive Failover (standby systems, state synchronization)
    2. Active-Active (dual processing, load balancing, conflict resolution)
    3. Link Failover (bonding, LACP, 802.3ad)
    4. Sequence Number Management During Failover (gap detection, replay)
    5. Heartbeat Mechanisms (detection intervals, false positive prevention)
    6. Split-Brain Prevention (quorum, fencing, STONITH)
    7. Failover Latency Budget (target < 1ms for HFT)
    8. Network Redundancy at Every Layer (NIC, switch, path, datacenter)

=============================================================================
SECTION 1: ACTIVE-PASSIVE FAILOVER
=============================================================================

In active-passive failover, one node handles all traffic (active) while
a standby node remains idle, continuously receiving state updates. When
the active node fails, the passive node takes over.

    Active-Passive Failover Architecture:

        +-------------------+       State Sync       +-------------------+
        |   ACTIVE NODE     |<---------------------->|   PASSIVE NODE    |
        |                   |   (order book, seqs,   |   (HOT STANDBY)   |
        |  - Order Gateway  |    positions, session)  |                   |
        |  - Matching Engine|                         |  - Mirrored State |
        |  - Risk Engine    |                         |  - Ready to Take  |
        |                   |                         |    Over Instantly  |
        +--------+----------+                         +---------+---------+
                 |                                              |
                 |  VIP (Virtual IP)                             |
                 |  floats to active node                        |
                 +------------------+---------------------------+
                                    |
                              +-----+-----+
                              |  SWITCH /  |
                              |  NETWORK   |
                              +-----+------+
                                    |
                        +-----------+-----------+
                        |                       |
                   +----+----+            +-----+----+
                   | Exchange|            | Exchange |
                   | Feed A  |            | Feed B   |
                   +---------+            +----------+

Key design decisions for HFT:
    - State synchronization must be sub-millisecond
    - Virtual IP (VIP) migration via gratuitous ARP: ~100-500 us
    - Hardware-assisted failover (FPGA/SmartNIC) can achieve < 10 us
    - Session layer must handle TCP re-establishment to exchanges


=============================================================================
SECTION 2: ACTIVE-ACTIVE WITH SHARED STATE
=============================================================================

Both nodes actively process traffic, sharing load and maintaining
consistent state. This is harder to implement but eliminates the
idle-resource waste of active-passive.

    Active-Active with Shared State:

        +-------------------+       Shared State      +-------------------+
        |   NODE A          |<========================>|   NODE B          |
        |   (Active)        |   Replicated via RDMA    |   (Active)        |
        |                   |   or kernel bypass       |                   |
        |  Handles:         |                          |  Handles:         |
        |  - Symbols A-M    |  Conflict Resolution:    |  - Symbols N-Z    |
        |  - Even order IDs |  - Deterministic split   |  - Odd order IDs  |
        |                   |  - Lamport timestamps    |                   |
        +--------+----------+  - No shared mutable     +---------+---------+
                 |             state (partition by      |
                 |             symbol or ID)            |
                 +------------------+-------------------+
                                    |
                              +-----+-----+
                              |  LOAD     |
                              |  BALANCER |
                              +-----+-----+
                                    |
                              (to exchanges)

Conflict resolution strategies:
    - Partition by symbol: each node owns a disjoint symbol set
    - Partition by function: node A = market data, node B = order entry
    - Deterministic routing: hash(order_id) mod N -> node assignment
    - Avoid shared mutable state entirely (best for latency)


=============================================================================
SECTION 3: LINK FAILOVER -- LACP AND 802.3AD
=============================================================================

Link Aggregation Control Protocol (LACP, IEEE 802.3ad) bonds multiple
physical links into a single logical link, providing both bandwidth
and redundancy.

    LACP Link Aggregation:

        +------------------+                    +------------------+
        |   TRADING        |   Bond0 (LACP)     |   TOP-OF-RACK    |
        |   SERVER         +====================+   SWITCH         |
        |                  |   4 x 25 GbE       |                  |
        |  +--------+      |   = 100 GbE        |                  |
        |  | NIC 1  +------+---Link 1 (25G)-----+---Port 1        |
        |  +--------+      |                    |                  |
        |  +--------+      |                    |                  |
        |  | NIC 1  +------+---Link 2 (25G)-----+---Port 2        |
        |  | Port 2 +      |                    |                  |
        |  +--------+      |                    |                  |
        |  +--------+      |                    |                  |
        |  | NIC 2  +------+---Link 3 (25G)-----+---Port 3        |
        |  +--------+      |                    |                  |
        |  +--------+      |                    |                  |
        |  | NIC 2  +------+---Link 4 (25G)-----+---Port 4        |
        |  | Port 2 +      |                    |                  |
        |  +--------+      |                    |                  |
        +------------------+                    +------------------+

    LACP modes:
        - Active:  node sends LACPDU frames to negotiate bonding
        - Passive: node waits for partner to initiate
        - Both sides should be active for fastest convergence

    Hash policies for load distribution:
        - Layer 2 (src/dst MAC) -- poor distribution
        - Layer 3 (src/dst IP)  -- better
        - Layer 3+4 (src/dst IP + port) -- best distribution
        - In HFT, Layer 3+4 hashing ensures market data and order
          flows are distributed across links

    Failover timing:
        - LACP fast rate: LACPDU every 1 second, timeout 3 seconds
        - For HFT: carrier-loss detection in microseconds via NIC
        - Sub-millisecond link failover with proper NIC firmware


=============================================================================
SECTION 4: SEQUENCE NUMBER MANAGEMENT DURING FAILOVER
=============================================================================

When a failover occurs mid-session, sequence numbers must be managed
to prevent duplicate processing or missed messages.

    Sequence Number Gap Detection During Failover:

    Timeline:
    --------+--------+--------+--------+--------+--------+-------->
            |        |        |        |        |        |
    Active: Seq 100  Seq 101  Seq 102  [FAIL]
                                         |
    Passive:                             +-- Takes over
                                         |
                                         Seq 103?  <-- Must know
                                         |             last confirmed
                                         v             sequence
                                    Check: did peer
                                    process 102?

    Gap detection window:
    +-----+-----+-----+-----+-----+-----+-----+-----+
    | 098 | 099 | 100 | 101 | 102 | ??? | 103 | 104 |
    +-----+-----+-----+-----+-----+-----+-----+-----+
      OK    OK    OK    OK   Maybe  GAP!   |     |
                               |           |     |
                     Last confirmed    Replay from
                     by exchange       last confirmed + 1

    Recovery strategies:
        - Request retransmission from exchange for gap range
        - Replay from local journal (persistent write-ahead log)
        - Snapshot + journal: restore last snapshot, replay journal
        - Gap fill timeout: if gap not filled in N us, skip and alert


=============================================================================
SECTION 5: HEARTBEAT MECHANISMS
=============================================================================

Heartbeats detect node failure. The challenge in HFT is balancing
detection speed against false positives (declaring a healthy node dead
due to a transient delay).

    Heartbeat and Split-Brain Detection:

        +------------+                           +------------+
        |  NODE A    |   Heartbeat (every 100us) |  NODE B    |
        |            +-------------------------->|            |
        |            |                           |            |
        |            |<--------------------------+            |
        |            |   Heartbeat (every 100us) |            |
        +------+-----+                           +------+-----+
               |                                        |
               |            +----------+                |
               +----------->|  WITNESS |<---------------+
                            |  NODE    |
                            | (quorum) |
                            +----------+

    Detection parameters:
        - Heartbeat interval: 100 us - 1 ms (HFT typical)
        - Miss threshold: 3-5 missed heartbeats before failover
        - Detection time = interval x threshold
        - Example: 200 us interval x 3 misses = 600 us detection

    False positive prevention:
        - Multiple heartbeat paths (network + shared memory + PCIe)
        - Adaptive thresholds based on observed jitter
        - Require confirmation from witness/quorum node
        - Never failover on a single missed heartbeat


=============================================================================
SECTION 6: SPLIT-BRAIN PREVENTION
=============================================================================

Split-brain occurs when both nodes believe they are the active node,
leading to duplicate orders, conflicting state, and potential
catastrophic financial loss.

    Prevention mechanisms:
        - Quorum voting: majority of N nodes must agree (minimum 3 nodes)
        - STONITH (Shoot The Other Node In The Head): forcibly power off
          the suspect node via IPMI/BMC before taking over
        - Fencing: isolate the suspect node from the network
        - Shared disk with SCSI reservations: only one node can hold
          the reservation and act as primary

    Two-node cluster problem:
        - With only 2 nodes, no majority is possible
        - Solutions: add a lightweight witness/tiebreaker node
        - Witness can be a separate process, a cloud endpoint, or a
          dedicated hardware device (e.g., quorum disk)

    In HFT specifically:
        - Split-brain = potential rogue orders hitting exchange
        - Kill-switch integration: if split-brain detected, BOTH nodes
          halt trading and cancel all open orders immediately
        - Recovery requires manual intervention to prevent duplicates


=============================================================================
SECTION 7: FAILOVER LATENCY BUDGET
=============================================================================

For HFT, total failover time is critical and must be budgeted:

    Component                           Typical Latency
    -----------------------------------------------
    Failure detection (heartbeat)       100 - 600 us
    State validation on standby          50 - 200 us
    VIP migration (gratuitous ARP)      100 - 500 us
    TCP session re-establishment        500 - 2000 us
    Sequence reconciliation             100 - 500 us
    -----------------------------------------------
    Total budget (software)             850 us - 3.8 ms
    Total budget (FPGA-assisted)        < 50 us

    To achieve < 1 ms failover:
        - Pre-established TCP sessions on standby (warm connections)
        - FPGA-based heartbeat and VIP takeover
        - Shared memory state sync (no network round-trip)
        - Pre-computed sequence numbers on standby


=============================================================================
SECTION 8: NETWORK REDUNDANCY AT EVERY LAYER
=============================================================================

    Layer       Component          Redundancy Strategy
    ----------------------------------------------------------------
    NIC         Network card       Dual-port NICs, separate PCIe slots
    Link        Cable/fiber        LACP bonding, diverse cable paths
    Switch      ToR switch         Dual ToR with MLAG/VPC
    Spine       Aggregation        Multiple spine switches (CLOS fabric)
    WAN         Cross-DC link      Diverse fiber routes, microwave backup
    Datacenter  Entire facility    Active-active across 2+ datacenters
    ----------------------------------------------------------------

    No single point of failure (NSPOF) is the design target.


=============================================================================
SECTION 9: HFT INTERVIEW Q&A
=============================================================================

Q1: What is the maximum acceptable failover time in HFT?
A1: For ultra-low-latency strategies (market making, stat arb), the
    target is under 1 millisecond. For less latency-sensitive strategies,
    up to 5-10 ms may be acceptable. FPGA-based systems can achieve
    failover in under 50 microseconds. The key constraint is that
    failover must complete before the market moves enough to make
    the firm's outstanding orders stale or toxic.

Q2: How do you prevent split-brain in a two-node cluster?
A2: A two-node cluster cannot form a majority quorum on its own. The
    standard solution is to add a lightweight witness (tiebreaker) node
    that participates in voting but does not process traffic. If the
    interconnect between the two nodes fails, each node contacts the
    witness. The node that reaches the witness first wins. Additionally,
    STONITH (fencing) ensures the losing node is forcibly powered off
    before the winner takes over, preventing both nodes from acting
    as primary simultaneously.

Q3: Explain sequence number management during failover.
A3: The active node continuously replicates its last-sent and last-
    received sequence numbers to the standby. On failover, the standby
    checks for gaps between its last known sequence and the exchange's
    last acknowledged sequence. Any gap is filled by requesting
    retransmission from the exchange or replaying from a local journal.
    The standby must never re-send a message the active already sent
    (duplicate order risk) and must never skip a message (missed fill
    risk). Write-ahead logging with synchronous replication is the
    standard mechanism.

Q4: Compare active-active vs active-passive for trading systems.
A4: Active-passive is simpler: one node does everything, the other is
    a hot standby. Failover is a clean cutover. Active-active provides
    better resource utilization and can halve latency by partitioning
    symbols, but requires careful conflict resolution and state sync.
    Most HFT firms use active-passive for order entry (to avoid duplicate
    orders) and active-active for market data processing (where both
    nodes can independently consume multicast feeds).

Q5: How does LACP improve network resilience?
A5: LACP (802.3ad) aggregates multiple physical links into one logical
    link. If one physical link fails, traffic is redistributed across
    remaining links within microseconds (carrier-loss detection). This
    provides both redundancy and increased bandwidth. The hash policy
    (Layer 3+4 recommended) determines how flows are distributed.
    In HFT, LACP ensures that a single cable or transceiver failure
    does not cause a trading outage.

Q6: What is STONITH and why is it important?
A6: STONITH = Shoot The Other Node In The Head. It is a fencing mechanism
    that forcibly powers off or isolates a node suspected of being
    unhealthy before the surviving node takes over. Without STONITH, a
    "zombie" node with network issues might continue processing orders
    while the new primary also processes orders, causing split-brain.
    In HFT, STONITH is implemented via IPMI/BMC commands to the server's
    baseboard management controller.

Q7: How do you handle exchange sessions during failover?
A7: The standby maintains "warm" (pre-authenticated but idle) TCP
    sessions to the exchange. On failover, it sends a session-level
    logon with the correct sequence numbers. Some exchanges support
    "session takeover" where the new node presents the old session's
    credentials. The critical path is: detect failure -> fence old
    node -> send logon on warm connection -> reconcile sequences ->
    resume trading. Total time must be under the exchange's heartbeat
    timeout (typically 30 seconds, but trading opportunity is lost
    in milliseconds).
"""

import time
import random
import threading
import enum


# =============================================================================
# DEMO 1: Heartbeat-Based Failure Detection Simulator
# =============================================================================

def demo_heartbeat_failure_detection():
    """Simulate heartbeat-based failure detection with configurable parameters."""
    print("=" * 60)
    print("DEMO 1: Heartbeat-Based Failure Detection")
    print("=" * 60)

    class NodeState(enum.Enum):
        ALIVE = "ALIVE"
        SUSPECTED = "SUSPECTED"
        DEAD = "DEAD"

    class HeartbeatMonitor:
        def __init__(self, node_name, interval_us=200, miss_threshold=3):
            self.node_name = node_name
            self.interval_us = interval_us
            self.miss_threshold = miss_threshold
            self.consecutive_misses = 0
            self.state = NodeState.ALIVE
            self.total_heartbeats = 0
            self.total_misses = 0
            self.detection_time_us = None

        def receive_heartbeat(self, received):
            """Process one heartbeat interval. Returns True if state changed."""
            self.total_heartbeats += 1
            old_state = self.state

            if received:
                self.consecutive_misses = 0
                self.state = NodeState.ALIVE
            else:
                self.consecutive_misses += 1
                self.total_misses += 1

                if self.consecutive_misses >= self.miss_threshold:
                    self.state = NodeState.DEAD
                    if old_state != NodeState.DEAD:
                        self.detection_time_us = (
                            self.consecutive_misses * self.interval_us
                        )
                elif self.consecutive_misses >= 1:
                    self.state = NodeState.SUSPECTED

            return self.state != old_state

    # Scenario: node fails at heartbeat #15
    print("\n  Simulating heartbeat monitoring (interval=200us, threshold=3)")
    print("  Node fails at heartbeat #15\n")

    monitor = HeartbeatMonitor("NodeA", interval_us=200, miss_threshold=3)

    print(f"  {'Beat#':<8} {'Received':<12} {'Misses':<10} {'State':<12} {'Event'}")
    print("  " + "-" * 56)

    for i in range(1, 25):
        # Node is alive for beats 1-14, fails from beat 15 onward
        received = i < 15
        state_changed = monitor.receive_heartbeat(received)
        event = ""

        if i == 15:
            event = "<-- NODE FAILS"
        elif state_changed:
            event = f"<-- State -> {monitor.state.value}"
            if monitor.state == NodeState.DEAD:
                event += f" (detected in {monitor.detection_time_us} us)"

        if i >= 12 or state_changed:
            print(f"  {i:<8} {'Yes' if received else 'No':<12} "
                  f"{monitor.consecutive_misses:<10} "
                  f"{monitor.state.value:<12} {event}")

    # Compare different configurations
    print("\n  --- Detection Time vs False Positive Rate ---")
    print(f"  {'Interval(us)':<15} {'Threshold':<12} {'Detection(us)':<16} "
          f"{'False Pos Risk'}")
    print("  " + "-" * 56)

    configs = [
        (100, 2, "HIGH (aggressive)"),
        (100, 3, "MEDIUM"),
        (200, 3, "LOW"),
        (200, 5, "VERY LOW"),
        (500, 3, "MINIMAL"),
        (1000, 3, "NEGLIGIBLE"),
    ]

    for interval, threshold, risk in configs:
        detection = interval * threshold
        print(f"  {interval:<15} {threshold:<12} {detection:<16} {risk}")

    print()


# =============================================================================
# DEMO 2: Active-Passive Failover State Machine
# =============================================================================

def demo_active_passive_failover():
    """Simulate an active-passive failover state machine with VIP migration."""
    print("=" * 60)
    print("DEMO 2: Active-Passive Failover State Machine")
    print("=" * 60)

    class FailoverState(enum.Enum):
        NORMAL = "NORMAL"
        FAILURE_DETECTED = "FAILURE_DETECTED"
        FENCING = "FENCING"
        VIP_MIGRATION = "VIP_MIGRATION"
        STATE_VALIDATION = "STATE_VALIDATION"
        SESSION_RECOVERY = "SESSION_RECOVERY"
        ACTIVE = "ACTIVE"

    class FailoverController:
        def __init__(self):
            self.state = FailoverState.NORMAL
            self.vip = "10.0.1.100"
            self.active_node = "NodeA"
            self.passive_node = "NodeB"
            self.timeline = []
            self.elapsed_us = 0

        def log(self, msg, duration_us):
            self.elapsed_us += duration_us
            self.timeline.append((self.elapsed_us, self.state.value, msg))

        def execute_failover(self):
            """Run through the full failover sequence."""
            # Step 1: Failure detected
            self.state = FailoverState.FAILURE_DETECTED
            detection_us = 600  # 3 misses x 200us
            self.log(f"Heartbeat timeout on {self.active_node}", detection_us)

            # Step 2: Fence the failed node
            self.state = FailoverState.FENCING
            fence_us = 150
            self.log(f"STONITH: power-off {self.active_node} via IPMI", fence_us)

            # Step 3: Migrate VIP
            self.state = FailoverState.VIP_MIGRATION
            vip_us = 200
            self.log(f"Gratuitous ARP: {self.vip} -> {self.passive_node}",
                     vip_us)

            # Step 4: Validate state on standby
            self.state = FailoverState.STATE_VALIDATION
            validate_us = 100
            self.log(
                "Verify order book, positions, sequence numbers",
                validate_us
            )

            # Step 5: Recover exchange sessions
            self.state = FailoverState.SESSION_RECOVERY
            session_us = 350
            self.log("Re-logon to exchange with warm TCP connections",
                     session_us)

            # Step 6: Active
            self.state = FailoverState.ACTIVE
            self.active_node, self.passive_node = (
                self.passive_node, self.active_node
            )
            self.log(f"{self.active_node} is now primary", 0)

    controller = FailoverController()
    print(f"\n  Initial state: Active={controller.active_node}, "
          f"Passive={controller.passive_node}")
    print(f"  VIP: {controller.vip}\n")

    controller.execute_failover()

    print(f"  {'Time(us)':<12} {'State':<22} {'Action'}")
    print("  " + "-" * 60)
    for elapsed, state, msg in controller.timeline:
        print(f"  {elapsed:<12} {state:<22} {msg}")

    total = controller.elapsed_us
    target = 1000
    print(f"\n  Total failover time: {total} us ({total/1000:.1f} ms)")
    print(f"  Target:              {target} us ({target/1000:.1f} ms)")
    print(f"  Status:              "
          f"{'WITHIN BUDGET' if total <= target else 'EXCEEDS BUDGET'}")
    print(f"  New active node:     {controller.active_node}")
    print()


# =============================================================================
# DEMO 3: Sequence Number Gap Detection and Replay
# =============================================================================

def demo_sequence_gap_detection():
    """Simulate sequence number gap detection during failover and replay."""
    print("=" * 60)
    print("DEMO 3: Sequence Number Gap Detection and Replay")
    print("=" * 60)

    class SequenceTracker:
        def __init__(self):
            self.journal = {}  # seq_num -> message
            self.last_confirmed = 0
            self.last_sent = 0

        def send_message(self, seq, msg):
            """Record a sent message in the journal."""
            self.journal[seq] = msg
            self.last_sent = seq

        def confirm(self, seq):
            """Mark a sequence as confirmed by the exchange."""
            self.last_confirmed = seq

    # Phase 1: Active node sends messages
    print("\n  Phase 1: Active node sending messages")
    print("  " + "-" * 50)

    active = SequenceTracker()
    messages = [
        (100, "BUY  AAPL  100 @ 150.25"),
        (101, "SELL MSFT   50 @ 340.10"),
        (102, "BUY  GOOGL  25 @ 2800.00"),
        (103, "SELL TSLA   75 @ 245.50"),
        (104, "BUY  AMZN   30 @ 3400.75"),
        (105, "SELL META   60 @ 330.20"),
    ]

    for seq, msg in messages:
        active.send_message(seq, msg)
        print(f"    Sent seq {seq}: {msg}")

    # Exchange confirms up to 103
    active.confirm(103)
    print(f"\n  Exchange confirmed up to seq: {active.last_confirmed}")
    print(f"  Active node last sent seq:   {active.last_sent}")

    # Phase 2: Active node fails -- standby knows up to seq 102
    print(f"\n  Phase 2: ACTIVE NODE FAILS")
    print("  " + "-" * 50)
    standby_last_replicated = 102
    print(f"  Standby last replicated seq: {standby_last_replicated}")
    print(f"  Exchange last confirmed seq:  {active.last_confirmed}")

    # Phase 3: Gap detection
    print(f"\n  Phase 3: Gap Detection on Standby")
    print("  " + "-" * 50)

    exchange_confirmed = active.last_confirmed  # 103
    gaps = []
    certain_unsent = []

    for seq in range(standby_last_replicated + 1, active.last_sent + 1):
        if seq <= exchange_confirmed:
            # Exchange saw it but standby does not have the confirm
            print(f"    Seq {seq}: exchange confirmed, standby state may lag"
                  f" -- safe (already processed)")
        else:
            # Uncertain: was it sent? Was it processed?
            gaps.append(seq)
            print(f"    Seq {seq}: UNCERTAIN -- need retransmit check")

    # Phase 4: Recovery
    print(f"\n  Phase 4: Recovery Actions")
    print("  " + "-" * 50)

    print(f"  1. Request retransmission from exchange for seqs "
          f">{exchange_confirmed}")
    print(f"  2. Replay from local journal for seqs "
          f"{standby_last_replicated + 1} to {active.last_sent}")
    print(f"  3. Resume sending from seq {active.last_sent + 1}")

    # Show the journal replay
    print(f"\n  Journal replay:")
    for seq in range(standby_last_replicated + 1, active.last_sent + 1):
        msg = active.journal.get(seq, "MISSING")
        status = "CONFIRMED" if seq <= exchange_confirmed else "REPLAY NEEDED"
        print(f"    Seq {seq}: {msg}  [{status}]")

    print(f"\n  New standby resumes sending from seq: {active.last_sent + 1}")
    print()


# =============================================================================
# DEMO 4: LACP Link Aggregation Simulator
# =============================================================================

def demo_lacp_link_aggregation():
    """Simulate LACP bond with link failure and traffic redistribution."""
    print("=" * 60)
    print("DEMO 4: LACP Link Aggregation Simulator")
    print("=" * 60)

    class LACPBond:
        def __init__(self, name, links):
            self.name = name
            self.links = {link_id: True for link_id in links}  # all up
            self.stats = {link_id: 0 for link_id in links}

        def active_links(self):
            return [lid for lid, up in self.links.items() if up]

        def total_bandwidth_gbps(self):
            return len(self.active_links()) * 25  # 25 GbE per link

        def hash_flow(self, src_ip, dst_ip, src_port, dst_port):
            """Layer 3+4 hash to select a link."""
            h = hash((src_ip, dst_ip, src_port, dst_port))
            active = self.active_links()
            if not active:
                return None
            selected = active[h % len(active)]
            self.stats[selected] += 1
            return selected

        def fail_link(self, link_id):
            self.links[link_id] = False

        def restore_link(self, link_id):
            self.links[link_id] = True

    bond = LACPBond("bond0", ["eth0", "eth1", "eth2", "eth3"])

    # Generate some flows
    flows = [
        ("10.0.1.10", "10.0.2.20", 12345, 4001),
        ("10.0.1.10", "10.0.2.30", 12346, 4002),
        ("10.0.1.11", "10.0.2.20", 23456, 4001),
        ("10.0.1.11", "10.0.2.30", 23457, 4003),
        ("10.0.1.12", "10.0.2.40", 34567, 4001),
        ("10.0.1.12", "10.0.2.50", 34568, 4004),
        ("10.0.1.13", "10.0.2.20", 45678, 4002),
        ("10.0.1.13", "10.0.2.60", 45679, 4005),
    ]

    # Phase 1: All links up
    print(f"\n  Phase 1: All links up ({bond.total_bandwidth_gbps()} Gbps)")
    print("  " + "-" * 50)
    bond.stats = {lid: 0 for lid in bond.links}

    for src, dst, sp, dp in flows:
        link = bond.hash_flow(src, dst, sp, dp)
        print(f"    Flow {src}:{sp} -> {dst}:{dp}  =>  {link}")

    print(f"\n    Distribution: {dict(bond.stats)}")

    # Phase 2: Fail one link
    bond.fail_link("eth1")
    print(f"\n  Phase 2: eth1 FAILED ({bond.total_bandwidth_gbps()} Gbps)")
    print("  " + "-" * 50)
    bond.stats = {lid: 0 for lid in bond.links}

    for src, dst, sp, dp in flows:
        link = bond.hash_flow(src, dst, sp, dp)
        print(f"    Flow {src}:{sp} -> {dst}:{dp}  =>  {link}")

    print(f"\n    Distribution: {dict(bond.stats)}")
    print(f"    Bandwidth reduced: 100 Gbps -> {bond.total_bandwidth_gbps()}"
          f" Gbps (graceful degradation)")

    # Phase 3: Fail second link
    bond.fail_link("eth2")
    print(f"\n  Phase 3: eth2 also FAILED ({bond.total_bandwidth_gbps()} Gbps)")
    print("  " + "-" * 50)
    bond.stats = {lid: 0 for lid in bond.links}

    for src, dst, sp, dp in flows:
        link = bond.hash_flow(src, dst, sp, dp)
        print(f"    Flow {src}:{sp} -> {dst}:{dp}  =>  {link}")

    print(f"\n    Distribution: {dict(bond.stats)}")
    print(f"    Still operational with {len(bond.active_links())} links")
    print()


# =============================================================================
# DEMO 5: Split-Brain Detection with Quorum Voting
# =============================================================================

def demo_split_brain_quorum():
    """Simulate split-brain detection using quorum voting with a witness."""
    print("=" * 60)
    print("DEMO 5: Split-Brain Detection with Quorum Voting")
    print("=" * 60)

    class ClusterNode:
        def __init__(self, name, is_witness=False):
            self.name = name
            self.is_witness = is_witness
            self.can_reach = set()  # nodes this node can communicate with
            self.vote = None

        def __repr__(self):
            role = "witness" if self.is_witness else "data"
            return f"{self.name}({role})"

    class QuorumCluster:
        def __init__(self):
            self.nodes = {
                "NodeA": ClusterNode("NodeA"),
                "NodeB": ClusterNode("NodeB"),
                "Witness": ClusterNode("Witness", is_witness=True),
            }
            # Initially everyone can reach everyone
            for name, node in self.nodes.items():
                node.can_reach = set(self.nodes.keys()) - {name}

        def partition(self, side_a, side_b):
            """Create a network partition between two groups."""
            for a_name in side_a:
                for b_name in side_b:
                    self.nodes[a_name].can_reach.discard(b_name)
                    self.nodes[b_name].can_reach.discard(a_name)

        def resolve_quorum(self, node_name):
            """Determine if a node has quorum (majority of 3)."""
            node = self.nodes[node_name]
            votes = 1  # node votes for itself
            voters = [node_name]

            for peer_name in node.can_reach:
                votes += 1
                voters.append(peer_name)

            has_quorum = votes > len(self.nodes) // 2  # majority
            return has_quorum, votes, voters

    # Scenario 1: Normal operation
    print("\n  Scenario 1: Normal Operation (all nodes connected)")
    print("  " + "-" * 50)
    cluster = QuorumCluster()
    for name in ["NodeA", "NodeB", "Witness"]:
        has_q, votes, voters = cluster.resolve_quorum(name)
        print(f"    {name}: quorum={has_q} (votes={votes}/3, "
              f"sees={voters})")

    # Scenario 2: NodeA-NodeB link fails (interconnect failure)
    print("\n  Scenario 2: Interconnect Failure (NodeA <-X-> NodeB)")
    print("  " + "-" * 50)
    cluster = QuorumCluster()
    cluster.partition(["NodeA"], ["NodeB"])

    for name in ["NodeA", "NodeB", "Witness"]:
        has_q, votes, voters = cluster.resolve_quorum(name)
        action = "REMAIN ACTIVE" if has_q else "STEP DOWN"
        print(f"    {name}: quorum={has_q} (votes={votes}/3, "
              f"sees={voters}) -> {action}")

    print("    Result: Both NodeA and NodeB still have quorum via Witness")
    print("    Action: Use STONITH -- Witness decides who stays primary")

    # Scenario 3: NodeA fully isolated
    print("\n  Scenario 3: NodeA Fully Isolated (network failure)")
    print("  " + "-" * 50)
    cluster = QuorumCluster()
    cluster.partition(["NodeA"], ["NodeB", "Witness"])

    for name in ["NodeA", "NodeB", "Witness"]:
        has_q, votes, voters = cluster.resolve_quorum(name)
        action = "REMAIN ACTIVE" if has_q else "STEP DOWN"
        if name == "NodeA" and not has_q:
            action = "STEP DOWN + HALT TRADING"
        elif name == "NodeB" and has_q:
            action = "BECOME PRIMARY"
        print(f"    {name}: quorum={has_q} (votes={votes}/3, "
              f"sees={voters}) -> {action}")

    print("    Result: NodeA loses quorum, NodeB takes over")
    print("    NodeA halts all trading activity immediately")

    # Scenario 4: Witness fails (two-node cluster remains)
    print("\n  Scenario 4: Witness Node Fails")
    print("  " + "-" * 50)
    cluster = QuorumCluster()
    cluster.partition(["Witness"], ["NodeA", "NodeB"])

    for name in ["NodeA", "NodeB", "Witness"]:
        has_q, votes, voters = cluster.resolve_quorum(name)
        action = "REMAIN ACTIVE" if has_q else "STEP DOWN"
        if name == "Witness":
            action = "OFFLINE"
        print(f"    {name}: quorum={has_q} (votes={votes}/3, "
              f"sees={voters}) -> {action}")

    print("    Result: NodeA and NodeB still have quorum (2/3 majority)")
    print("    WARNING: If interconnect also fails now, split-brain is")
    print("    possible -- repair witness urgently")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 77: REDUNDANCY AND FAILOVER IN HFT NETWORKS")
    print("=" * 60 + "\n")

    demo_heartbeat_failure_detection()
    demo_active_passive_failover()
    demo_sequence_gap_detection()
    demo_lacp_link_aggregation()
    demo_split_brain_quorum()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. Active-passive failover is the standard for HFT order entry
       systems. The standby node must maintain a hot copy of all
       critical state (order book, positions, sequence numbers) via
       sub-millisecond synchronous replication.

    2. Active-active designs work well for market data processing
       (both nodes consume multicast independently) but require
       careful partitioning for order entry to avoid duplicate orders.

    3. LACP (802.3ad) link aggregation provides both bandwidth scaling
       and link-level redundancy. Use Layer 3+4 hashing for optimal
       flow distribution. A single link failure causes graceful
       degradation, not an outage.

    4. Sequence number management is critical during failover. The
       standby must reconcile its last-known state against the
       exchange's last-confirmed sequence to detect and fill gaps.
       Never re-send confirmed messages; never skip unconfirmed ones.

    5. Heartbeat tuning is a tradeoff: aggressive intervals (100 us)
       detect failure fast but risk false positives from transient
       jitter. Use multiple heartbeat paths and require 3+ misses
       before declaring a node dead.

    6. Split-brain is the most dangerous failure mode in trading
       infrastructure. Always use quorum (minimum 3 voting members)
       combined with STONITH fencing. In a two-node cluster, a
       lightweight witness node provides the tiebreaker.

    7. The total failover latency budget for HFT must be under 1 ms
       for competitive strategies. This requires pre-warmed TCP
       sessions, FPGA-assisted VIP migration, and shared-memory
       state synchronization.

    8. Design for no single point of failure at every layer: dual
       NICs, bonded links, redundant switches (MLAG), diverse fiber
       paths, and multi-datacenter active-active where possible.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - ClusterLabs — Pacemaker "Fencing" chapter (STONITH, quorum, split-brain
#   prevention in two-node clusters) —
#   https://clusterlabs.org/projects/pacemaker/doc/2.1/Pacemaker_Explained/html/fencing.html
# - Linux kernel — bonding driver docs (LACP/802.3ad modes, xmit hash
#   policies, link-failure detection) —
#   https://docs.kernel.org/networking/bonding.html
# - RFC 5880 — Bidirectional Forwarding Detection (BFD): sub-second
#   heartbeat/liveness for fast link failover —
#   https://www.rfc-editor.org/rfc/rfc5880
# =============================================================================
