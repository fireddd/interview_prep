"""
Day 11: Spanning Tree Protocol (STP/RSTP)
==========================================
Topics Covered:
    1. Why Layer 2 Loops Are Catastrophic
    2. STP Operation and Root Bridge Election
    3. Port Roles (Root, Designated, Blocked)
    4. Port States (Blocking, Listening, Learning, Forwarding)
    5. BPDU Format and Propagation
    6. RSTP (802.1w) Improvements
    7. Impact on Trading Network Latency

=============================================================================
SECTION 1: WHY LAYER 2 LOOPS ARE CATASTROPHIC
=============================================================================

Unlike IP (Layer 3) which has TTL to kill looping packets, Ethernet
frames have NO hop counter. A frame entering a loop circulates FOREVER,
multiplying with each pass through the loop.

    Without STP -- Broadcast Storm:

    Switch A ------link1------ Switch B
       |                          |
       +--------link2-------------+

    1. Host sends broadcast on Switch A
    2. Switch A floods to Switch B via link1 AND link2
    3. Switch B floods BACK to Switch A via the other link
    4. Each switch keeps flooding -- exponential multiplication
    5. Within milliseconds: 100% link utilization, all traffic drops
    6. MAC table instability: MACs flap between ports

    Impact on trading:
    - Complete network outage in < 1 second
    - All order traffic, market data, and risk feeds STOP
    - Recovery requires manual intervention (unplug cables)
    - Could mean millions in losses during volatile markets

=============================================================================
SECTION 2: STP OPERATION (IEEE 802.1D)
=============================================================================

STP creates a loop-free LOGICAL topology from a PHYSICAL topology
that may contain loops (for redundancy).

    Algorithm:
    1. Elect ONE root bridge (lowest Bridge ID)
    2. Each non-root switch finds shortest path to root -> Root Port
    3. Each segment gets one Designated Port (closest to root)
    4. All other ports are BLOCKED (no data forwarding)

    Bridge ID (8 bytes):
    +------------------+-------------------+
    | Bridge Priority  |    MAC Address    |
    |     2 bytes      |     6 bytes       |
    +------------------+-------------------+
    Default priority = 32768 (0x8000)
    Lower Bridge ID wins -> becomes root bridge

    Physical Topology:              Logical (after STP):

    SW-A (BID: 100)                 SW-A [ROOT BRIDGE]
     / \                             / \
    /   \                           /   \
   SW-B  SW-C                     SW-B  SW-C
    \   /                          \   /
     \ /                            \ X  <- BLOCKED
    SW-D                           SW-D

=============================================================================
SECTION 3: PORT ROLES
=============================================================================

    Root Port (RP):
        - One per non-root switch
        - Port with lowest cost path to root bridge
        - Forwards data toward the root

    Designated Port (DP):
        - One per network segment
        - Port on the switch closest to root on that segment
        - All ports on root bridge are designated ports
        - Forwards data away from root

    Blocked Port (BP) / Alternate Port:
        - Does NOT forward data frames
        - Still receives BPDUs (to detect topology changes)
        - Provides redundancy -- activates if active path fails

    Port Cost (default, 802.1D):
        10 Mbps  = 100
        100 Mbps = 19
        1 Gbps   = 4
        10 Gbps  = 2

=============================================================================
SECTION 4: PORT STATES (802.1D STP)
=============================================================================

    State        Learns MACs?  Forwards Data?  Duration
    ---------    -----------   --------------  ---------
    Blocking     No            No              until topology stable
    Listening    No            No              15 sec (forward delay)
    Learning     Yes           No              15 sec (forward delay)
    Forwarding   Yes           Yes             stable state
    Disabled     No            No              admin shutdown

    Total convergence: 30-50 seconds (2x forward delay + max age)
        max_age = 20 sec (how long to wait for BPDU before acting)
        forward_delay = 15 sec (time in listening + learning each)

    THIS IS WHY STP IS PROBLEMATIC FOR TRADING:
    30-50 seconds of no data forwarding = catastrophic in HFT

=============================================================================
SECTION 5: BPDU FORMAT
=============================================================================

    Bridge Protocol Data Units (BPDUs) are sent every 2 seconds
    by the root bridge, relayed by all other switches.

    BPDU Frame (Configuration BPDU = 35 bytes):
    +------------------+--------+
    | Protocol ID      | 2B     |  0x0000
    | Version          | 1B     |  0x00 (STP) or 0x02 (RSTP)
    | Type             | 1B     |  0x00 (Config) or 0x80 (TCN)
    | Flags            | 1B     |  TC, TCA bits
    | Root Bridge ID   | 8B     |  Priority (2B) + MAC (6B)
    | Root Path Cost   | 4B     |  Cumulative cost to root
    | Sender Bridge ID | 8B     |  This switch's Bridge ID
    | Port ID          | 2B     |  Priority (4b) + Port Number (12b)
    | Message Age      | 2B     |  Time since root sent original BPDU
    | Max Age          | 2B     |  20 seconds default
    | Hello Time       | 2B     |  2 seconds default
    | Forward Delay    | 2B     |  15 seconds default
    +------------------+--------+

    Destination MAC for BPDUs: 01:80:C2:00:00:00 (STP multicast)

=============================================================================
SECTION 6: RSTP (802.1w) IMPROVEMENTS
=============================================================================

    RSTP reduces convergence from 30-50 seconds to ~1-6 seconds.

    Key differences:
    +-------------------+------------------+--------------------+
    | Feature           | STP (802.1D)     | RSTP (802.1w)      |
    +-------------------+------------------+--------------------+
    | Convergence       | 30-50 sec        | 1-6 sec            |
    | Port states       | 5                | 3 (Disc/Learn/Fwd) |
    | Topology change   | Root notified    | Local detection     |
    | BPDU origin       | Root only        | All switches        |
    | Backup port role  | No               | Yes (Backup Port)   |
    | Proposal/Agreement| No               | Yes (fast handshake)|
    +-------------------+------------------+--------------------+

    RSTP Port Roles:
    - Root Port (same as STP)
    - Designated Port (same as STP)
    - Alternate Port (replaces Blocked -- backup path to root)
    - Backup Port (backup for designated port on same segment)

    Proposal/Agreement mechanism:
    1. Designated port sends proposal (want to forward)
    2. Downstream switch blocks all non-edge ports
    3. Downstream sends agreement
    4. Both ports transition to forwarding immediately
    Result: sub-second convergence for point-to-point links

    Trading environment note:
    Even RSTP's 1-6 second convergence is too slow for HFT.
    Many firms use alternative approaches:
    - Disable STP entirely on leaf switches (careful design required)
    - Use MLAG/VPC for loop-free redundancy without STP
    - Layer 3 everywhere (routed links, no L2 loops possible)
    - Solarflare/Xilinx NICs with kernel bypass (no L2 dependency)

=============================================================================
INTERVIEW Q&A
=============================================================================

Q1: Why is STP convergence time problematic for trading?
A1: STP takes 30-50 seconds to converge after a topology change (link
    failure, switch reboot). During convergence, affected ports do not
    forward data -- meaning order traffic and market data feeds are
    black-holed. In HFT, even microsecond-level disruptions matter;
    30 seconds of downtime during volatile markets can mean millions
    in losses. This is why many trading firms avoid STP entirely by
    using Layer 3 routing everywhere or MLAG for L2 redundancy.

Q2: How does RSTP improve on STP?
A2: RSTP (802.1w) reduces convergence to 1-6 seconds through several
    mechanisms: (1) Proposal/Agreement handshake allows immediate
    transition to forwarding on point-to-point links, (2) All switches
    generate BPDUs (not just root), enabling faster failure detection,
    (3) Alternate/Backup port roles provide pre-computed failover paths,
    (4) Reduced port states (3 vs 5) eliminate unnecessary delays.

Q3: What is the impact of a topology change on latency?
A3: A topology change (TC) triggers MAC table flushing on switches in
    the affected path. This causes temporary flooding of unicast frames
    (since destination MACs are unknown), increasing bandwidth usage
    and latency. In STP, the TC notification must travel to the root
    and back. In RSTP, TC is handled locally. Either way, the MAC
    table rebuild period causes indeterminate latency spikes.

Q4: How is the root bridge elected?
A4: The switch with the lowest Bridge ID becomes root. Bridge ID is
    composed of priority (2 bytes, default 32768) + MAC address (6 bytes).
    To control root election, administrators set priority to a low value
    (e.g., 4096) on the desired root switch. If priorities tie, the
    lowest MAC address wins. In trading networks, the root bridge
    should be a core switch to minimize path costs.

Q5: What happens if you have a Layer 2 loop with NO spanning tree?
A5: Without STP, a broadcast frame entering the loop is replicated at
    each switch and sent back around the loop. Each copy generates more
    copies -- exponential multiplication. Within milliseconds, every
    link is saturated, MAC tables thrash (same MAC seen on multiple
    ports), all legitimate traffic is dropped, and the network is
    completely unusable until the loop is physically broken.

Q6: Why might a trading firm disable STP entirely?
A6: Some firms use strictly designed L2 topologies with no physical
    loops (tree structure) or replace STP with faster alternatives
    like MLAG/VPC (Multi-chassis Link Aggregation) that provide
    redundancy without the convergence delay. Others move to a
    fully routed (Layer 3) design where ECMP handles failover in
    under 50ms. The goal is always: sub-millisecond failover.
"""

import struct
import time
import random
from collections import defaultdict


# ---------------------------------------------------------------------------
# DEMO 1: Root Bridge Election
# ---------------------------------------------------------------------------
def demo_root_bridge_election():
    """Simulate STP root bridge election based on Bridge IDs."""
    print("=" * 60)
    print("DEMO 1: Root Bridge Election")
    print("=" * 60)

    class Bridge:
        """Represents a switch participating in STP."""

        def __init__(self, name, priority, mac):
            self.name = name
            self.priority = priority
            self.mac = mac
            self.root_bridge_id = self._bridge_id()  # initially thinks it's root
            self.root_path_cost = 0
            self.is_root = False

        def _bridge_id(self):
            """Bridge ID = priority (2 bytes) + MAC (6 bytes)."""
            return (self.priority, self.mac)

        def bridge_id_numeric(self):
            """Convert bridge ID to a comparable numeric value."""
            mac_int = int(self.mac.replace(":", ""), 16)
            return (self.priority << 48) | mac_int

    # Create switches with different priorities and MACs
    switches = [
        Bridge("CoreSW-1",  4096,  "00:00:00:00:00:01"),  # Low priority
        Bridge("CoreSW-2",  4096,  "00:00:00:00:00:02"),  # Same priority
        Bridge("AggSW-1",   32768, "00:AA:BB:CC:00:01"),   # Default priority
        Bridge("AggSW-2",   32768, "00:AA:BB:CC:00:02"),   # Default priority
        Bridge("AccessSW-1", 61440, "00:DD:EE:FF:00:01"),  # High priority
    ]

    print(f"\nAll switches (before election):")
    print(f"  {'Name':<14} {'Priority':<10} {'MAC':<20} {'Bridge ID'}")
    print(f"  {'-' * 65}")
    for sw in switches:
        bid = sw.bridge_id_numeric()
        print(f"  {sw.name:<14} {sw.priority:<10} {sw.mac:<20} {bid}")

    # Election: lowest Bridge ID wins
    print(f"\nElection process (round-by-round BPDU exchange):")

    # Sort by bridge ID to find root
    sorted_switches = sorted(switches, key=lambda s: s.bridge_id_numeric())

    for round_num in range(1, 4):
        print(f"\n  Round {round_num}:")
        # Each switch compares its current root with received BPDUs
        current_best = sorted_switches[0]
        for sw in switches:
            old_root = sw.root_bridge_id
            if current_best.bridge_id_numeric() < sw.bridge_id_numeric():
                sw.root_bridge_id = current_best._bridge_id()
                if old_root != sw.root_bridge_id:
                    print(f"    {sw.name}: updates root to "
                          f"{current_best.name} (BID {current_best.priority}/"
                          f"{current_best.mac})")
                else:
                    print(f"    {sw.name}: root unchanged -> "
                          f"{current_best.name}")

    root = sorted_switches[0]
    root.is_root = True

    print(f"\n  Election result:")
    print(f"    ROOT BRIDGE: {root.name}")
    print(f"    Priority: {root.priority}, MAC: {root.mac}")
    print(f"    Bridge ID: {root.bridge_id_numeric()}")
    print(f"\n  Why {root.name}? Lowest priority ({root.priority}).")
    print(f"  CoreSW-2 has same priority but higher MAC -> loses tiebreak.")

    # Show port costs
    print(f"\n  Standard path costs:")
    costs = [(10, 100), (100, 19), (1000, 4), (10000, 2)]
    for speed_mbps, cost in costs:
        if speed_mbps >= 1000:
            label = f"{speed_mbps // 1000} Gbps"
        else:
            label = f"{speed_mbps} Mbps"
        print(f"    {label:<10} -> cost {cost}")
    print()


# ---------------------------------------------------------------------------
# DEMO 2: Build and Parse BPDU Frames
# ---------------------------------------------------------------------------
def demo_bpdu_frames():
    """Build and parse STP/RSTP BPDU frames using struct."""
    print("=" * 60)
    print("DEMO 2: Building and Parsing BPDU Frames")
    print("=" * 60)

    def mac_to_bytes(mac_str):
        return bytes(int(b, 16) for b in mac_str.split(":"))

    def bytes_to_mac(mac_bytes):
        return ":".join(f"{b:02X}" for b in mac_bytes)

    def build_config_bpdu(root_priority, root_mac, root_path_cost,
                          sender_priority, sender_mac, port_id,
                          message_age=0, max_age=20, hello_time=2,
                          forward_delay=15, version=0, flags=0):
        """
        Build a Configuration BPDU (35 bytes).

        All time values are in units of 1/256 second in the wire format.
        """
        protocol_id = 0x0000
        bpdu_type = 0x00  # Configuration BPDU

        root_bid = struct.pack("!H6s", root_priority,
                               mac_to_bytes(root_mac))
        sender_bid = struct.pack("!H6s", sender_priority,
                                 mac_to_bytes(sender_mac))

        bpdu = struct.pack("!HBBb",
                           protocol_id, version, bpdu_type, flags)
        bpdu += root_bid
        bpdu += struct.pack("!I", root_path_cost)
        bpdu += sender_bid
        bpdu += struct.pack("!H", port_id)
        # Times in 1/256 sec units
        bpdu += struct.pack("!HHHH",
                            message_age * 256,
                            max_age * 256,
                            hello_time * 256,
                            forward_delay * 256)
        return bpdu

    def parse_config_bpdu(bpdu):
        """Parse a Configuration BPDU and return fields."""
        protocol_id, version, bpdu_type, flags = struct.unpack(
            "!HBBb", bpdu[0:5])

        root_priority = struct.unpack("!H", bpdu[5:7])[0]
        root_mac = bytes_to_mac(bpdu[7:13])
        root_path_cost = struct.unpack("!I", bpdu[13:17])[0]
        sender_priority = struct.unpack("!H", bpdu[17:19])[0]
        sender_mac = bytes_to_mac(bpdu[19:25])
        port_id = struct.unpack("!H", bpdu[25:27])[0]
        msg_age, max_age, hello, fwd_delay = struct.unpack(
            "!HHHH", bpdu[27:35])

        return {
            "protocol_id": protocol_id,
            "version": "STP" if version == 0 else "RSTP",
            "type": "Configuration" if bpdu_type == 0 else "TCN",
            "flags": flags,
            "root_priority": root_priority,
            "root_mac": root_mac,
            "root_path_cost": root_path_cost,
            "sender_priority": sender_priority,
            "sender_mac": sender_mac,
            "port_id": f"0x{port_id:04X}",
            "message_age": msg_age // 256,
            "max_age": max_age // 256,
            "hello_time": hello // 256,
            "forward_delay": fwd_delay // 256,
        }

    # Build BPDU from root bridge
    root_bpdu = build_config_bpdu(
        root_priority=4096,
        root_mac="00:00:00:00:00:01",
        root_path_cost=0,          # root has cost 0 to itself
        sender_priority=4096,
        sender_mac="00:00:00:00:00:01",
        port_id=0x8001,            # priority 128, port 1
    )

    print(f"\nRoot bridge BPDU ({len(root_bpdu)} bytes):")
    print(f"  Hex: {root_bpdu.hex()}")

    parsed = parse_config_bpdu(root_bpdu)
    print(f"\n  Parsed BPDU fields:")
    for key, value in parsed.items():
        print(f"    {key:<20}: {value}")

    # Build BPDU from non-root bridge relaying root's BPDU
    relay_bpdu = build_config_bpdu(
        root_priority=4096,
        root_mac="00:00:00:00:00:01",  # root info stays the same
        root_path_cost=4,               # added 1Gbps link cost
        sender_priority=32768,
        sender_mac="00:AA:BB:CC:00:01",  # THIS switch's ID
        port_id=0x8003,
        message_age=1,                   # incremented by 1
    )

    print(f"\nNon-root relayed BPDU ({len(relay_bpdu)} bytes):")
    parsed2 = parse_config_bpdu(relay_bpdu)
    print(f"  Parsed BPDU fields:")
    for key, value in parsed2.items():
        print(f"    {key:<20}: {value}")

    print(f"\n  Note: root_path_cost increased by 4 (1Gbps link cost)")
    print(f"  Note: sender changed but root info unchanged")
    print(f"  Note: message_age incremented (tracks hop count from root)")
    print()


# ---------------------------------------------------------------------------
# DEMO 3: STP Port State Transitions
# ---------------------------------------------------------------------------
def demo_port_states():
    """Simulate STP port state machine transitions with timers."""
    print("=" * 60)
    print("DEMO 3: STP Port State Transitions")
    print("=" * 60)

    class STPPort:
        """Simulates STP port state machine."""

        STATES = ["DISABLED", "BLOCKING", "LISTENING", "LEARNING",
                   "FORWARDING"]

        def __init__(self, port_id, role="designated"):
            self.port_id = port_id
            self.role = role
            self.state = "BLOCKING"
            self.state_history = [("BLOCKING", 0.0)]
            self.learns_mac = False
            self.forwards_data = False
            self.elapsed = 0.0

        def transition(self, new_state, elapsed):
            """Transition to a new state."""
            self.state = new_state
            self.elapsed = elapsed
            self.learns_mac = new_state in ("LEARNING", "FORWARDING")
            self.forwards_data = new_state == "FORWARDING"
            self.state_history.append((new_state, elapsed))

    # Simulate full STP convergence on a designated port
    port = STPPort("Gi0/1", role="designated")

    forward_delay = 15.0  # seconds
    max_age = 20.0

    print(f"\nSTP Port State Transitions for {port.port_id} "
          f"(role: {port.role})")
    print(f"  Forward delay: {forward_delay}s, Max age: {max_age}s")
    print()

    transitions = [
        ("BLOCKING",    0.0,    "Initial state after link up"),
        ("LISTENING",   max_age, f"After max_age ({max_age}s) - "
                                 "sends/receives BPDUs only"),
        ("LEARNING",    max_age + forward_delay,
         f"After forward_delay ({forward_delay}s) - now learns MACs"),
        ("FORWARDING",  max_age + 2 * forward_delay,
         f"After another forward_delay ({forward_delay}s) - "
         "full forwarding"),
    ]

    print(f"  {'Time':<10} {'State':<14} {'Learns':<8} {'Forwards':<10} "
          f"Description")
    print(f"  {'-' * 75}")
    for state, elapsed, desc in transitions:
        port.transition(state, elapsed)
        print(f"  {elapsed:>6.1f}s   {state:<14} "
              f"{'Yes' if port.learns_mac else 'No':<8} "
              f"{'Yes' if port.forwards_data else 'No':<10} {desc}")

    total = max_age + 2 * forward_delay
    print(f"\n  TOTAL CONVERGENCE TIME: {total}s")
    print(f"  During this {total}s, NO user data is forwarded on this port!")

    # Compare with RSTP
    print(f"\n  RSTP Comparison:")
    print(f"  {'Time':<10} {'State':<14} Description")
    print(f"  {'-' * 50}")
    rstp_transitions = [
        ("DISCARDING", 0.0, "Link up (replaces Blocking+Listening)"),
        ("LEARNING",   0.5, "Proposal/Agreement handshake (~500ms)"),
        ("FORWARDING", 1.0, "Agreement received, immediate transition"),
    ]
    for state, elapsed, desc in rstp_transitions:
        print(f"  {elapsed:>6.1f}s   {state:<14} {desc}")
    print(f"\n  RSTP convergence: ~1s vs STP's {total}s ({total:.0f}x faster)")
    print()


# ---------------------------------------------------------------------------
# DEMO 4: Broadcast Storm Without STP
# ---------------------------------------------------------------------------
def demo_broadcast_storm():
    """Simulate broadcast storm showing exponential frame multiplication."""
    print("=" * 60)
    print("DEMO 4: Broadcast Storm Without STP (Packet Multiplication)")
    print("=" * 60)

    class SimpleSwitch:
        """Layer 2 switch without STP -- floods broadcasts on all ports."""

        def __init__(self, name, port_count):
            self.name = name
            self.ports = list(range(port_count))
            self.frames_processed = 0
            self.neighbors = {}  # port -> (switch, port)

        def connect(self, local_port, remote_switch, remote_port):
            self.neighbors[local_port] = (remote_switch, remote_port)
            remote_switch.neighbors[remote_port] = (self, local_port)

        def receive_broadcast(self, ingress_port, frame_id, ttl=10):
            """
            Process a broadcast frame. Floods to all ports except ingress.
            Returns list of (switch, port, frame_id) for further processing.
            """
            self.frames_processed += 1
            if ttl <= 0:
                return []

            outgoing = []
            for port in self.ports:
                if port == ingress_port:
                    continue
                if port in self.neighbors:
                    remote_sw, remote_port = self.neighbors[port]
                    outgoing.append((remote_sw, remote_port, frame_id, ttl - 1))
            return outgoing

    # Build a triangle topology (classic loop)
    #
    #     SW_A
    #    /    \
    #  SW_B -- SW_C
    #
    sw_a = SimpleSwitch("SW_A", 3)
    sw_b = SimpleSwitch("SW_B", 3)
    sw_c = SimpleSwitch("SW_C", 3)

    sw_a.connect(0, sw_b, 0)  # A:0 <-> B:0
    sw_a.connect(1, sw_c, 0)  # A:1 <-> C:0
    sw_b.connect(1, sw_c, 1)  # B:1 <-> C:1

    print(f"\n  Topology (triangle loop):")
    print(f"       SW_A")
    print(f"      /    \\")
    print(f"    SW_B -- SW_C")
    print(f"")
    print(f"  Host on SW_A port 2 sends ONE broadcast frame...")
    print()

    # Simulate broadcast propagation (with TTL to prevent infinite loop)
    pending = [(sw_a, 2, "BCAST_001", 8)]  # host sends on port 2
    round_num = 0

    switches = [sw_a, sw_b, sw_c]
    frame_counts_per_round = []

    while pending and round_num < 8:
        round_num += 1
        next_pending = []

        for sw, port, fid, ttl in pending:
            outgoing = sw.receive_broadcast(port, fid, ttl)
            next_pending.extend(outgoing)

        total_this_round = sum(s.frames_processed for s in switches)
        frame_counts_per_round.append(total_this_round)

        print(f"  Round {round_num}: {len(pending):>4} frames processed, "
              f"{len(next_pending):>4} new frames generated, "
              f"cumulative: {total_this_round}")
        pending = next_pending

    print(f"\n  Total frames from ONE broadcast: "
          f"{sum(s.frames_processed for s in switches)}")
    print(f"    SW_A processed: {sw_a.frames_processed}")
    print(f"    SW_B processed: {sw_b.frames_processed}")
    print(f"    SW_C processed: {sw_c.frames_processed}")

    print(f"\n  In reality (no TTL limit on Ethernet):")
    print(f"    Frames multiply EXPONENTIALLY with no bound")
    print(f"    1 Gbps link saturated in < 100ms")
    print(f"    All switch CPUs pegged at 100%")
    print(f"    MAC address tables thrashing constantly")
    print(f"    Zero legitimate traffic gets through")

    # Show what STP would do
    print(f"\n  With STP enabled:")
    print(f"    SW_A is root (lowest BID)")
    print(f"    SW_B port 1 (to SW_C) -> BLOCKED")
    print(f"    No loop -> broadcast reaches each switch exactly once")
    print(f"    1 broadcast = 3 frames total (not {sum(s.frames_processed for s in switches)})")
    print()


# ---------------------------------------------------------------------------
# DEMO 5: STP vs RSTP Convergence Comparison
# ---------------------------------------------------------------------------
def demo_stp_vs_rstp():
    """Compare STP and RSTP convergence after a topology change."""
    print("=" * 60)
    print("DEMO 5: STP vs RSTP Convergence Time Comparison")
    print("=" * 60)

    class ConvergenceSimulator:
        """Simulate STP/RSTP convergence timeline after link failure."""

        def __init__(self, protocol):
            self.protocol = protocol  # "STP" or "RSTP"
            self.events = []
            self.total_downtime = 0.0

        def simulate_link_failure(self):
            """Simulate events after a link failure."""
            if self.protocol == "STP":
                self._simulate_stp()
            else:
                self._simulate_rstp()

        def _simulate_stp(self):
            """STP (802.1D) convergence timeline."""
            t = 0.0

            self.events.append((t, "Link failure detected"))
            t += 0.0

            # Switch must wait for max_age to expire before acting
            self.events.append((t, "Waiting for max_age timer..."))
            t += 20.0
            self.events.append(
                (t, "Max age expired - superior BPDU timed out"))

            # Blocked port transitions: Blocking -> Listening
            self.events.append((t, "Blocked port -> LISTENING state"))
            t += 15.0
            self.events.append(
                (t, "Forward delay expired -> LEARNING state"))

            t += 15.0
            self.events.append(
                (t, "Forward delay expired -> FORWARDING state"))
            self.events.append((t, "DATA FORWARDING RESUMES"))

            self.total_downtime = t

        def _simulate_rstp(self):
            """RSTP (802.1w) convergence timeline."""
            t = 0.0

            self.events.append((t, "Link failure detected"))
            t += 0.01  # 10ms
            self.events.append(
                (t, "Alternate port immediately available"))

            t += 0.05  # 50ms
            self.events.append(
                (t, "Proposal sent to downstream switch"))

            t += 0.1  # 100ms
            self.events.append(
                (t, "Agreement received from downstream"))

            t += 0.05
            self.events.append(
                (t, "Alternate port -> FORWARDING (sync)"))
            self.events.append((t, "DATA FORWARDING RESUMES"))

            self.total_downtime = t

    # STP convergence
    stp_sim = ConvergenceSimulator("STP")
    stp_sim.simulate_link_failure()

    print(f"\n  === STP (802.1D) Link Failure Recovery ===")
    print(f"  {'Time':>8}  Event")
    print(f"  {'-' * 55}")
    for t, event in stp_sim.events:
        print(f"  {t:>7.2f}s  {event}")
    print(f"\n  TOTAL DOWNTIME: {stp_sim.total_downtime:.1f} seconds")

    # RSTP convergence
    rstp_sim = ConvergenceSimulator("RSTP")
    rstp_sim.simulate_link_failure()

    print(f"\n  === RSTP (802.1w) Link Failure Recovery ===")
    print(f"  {'Time':>8}  Event")
    print(f"  {'-' * 55}")
    for t, event in rstp_sim.events:
        print(f"  {t:>7.3f}s  {event}")
    print(f"\n  TOTAL DOWNTIME: {rstp_sim.total_downtime:.3f} seconds")

    # Comparison
    speedup = stp_sim.total_downtime / rstp_sim.total_downtime
    print(f"\n  === Comparison ===")
    print(f"  STP downtime:   {stp_sim.total_downtime:>8.1f}s")
    print(f"  RSTP downtime:  {rstp_sim.total_downtime:>8.3f}s")
    print(f"  Speedup:        {speedup:>8.0f}x faster")

    # Trading impact analysis
    print(f"\n  === Trading Impact Analysis ===")
    orders_per_sec = 100000  # 100K orders/sec for a typical HFT firm
    avg_order_value = 50000  # $50K average

    stp_missed = int(stp_sim.total_downtime * orders_per_sec)
    rstp_missed = int(rstp_sim.total_downtime * orders_per_sec)

    print(f"  Assumed throughput: {orders_per_sec:,} orders/sec")
    print(f"  STP: ~{stp_missed:,} orders missed during convergence")
    print(f"  RSTP: ~{rstp_missed:,} orders missed during convergence")
    print(f"  Difference: {stp_missed - rstp_missed:,} fewer missed orders")

    print(f"\n  HFT Best Practice:")
    print(f"    - Even RSTP is too slow for critical trading paths")
    print(f"    - Use MLAG/VPC: active-active, no blocked ports, <50ms failover")
    print(f"    - Or use L3-only design: ECMP with BFD, ~50ms failover")
    print(f"    - Or use dedicated point-to-point links: no loops, no STP needed")
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 11: SPANNING TREE PROTOCOL (STP/RSTP)")
    print("=" * 60 + "\n")

    demo_root_bridge_election()
    demo_bpdu_frames()
    demo_port_states()
    demo_broadcast_storm()
    demo_stp_vs_rstp()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. Layer 2 loops are catastrophic: Ethernet has no TTL, so a
       single broadcast in a loop multiplies exponentially, saturating
       all links and crashing the network within milliseconds.

    2. STP (802.1D) prevents loops by electing a root bridge, computing
       shortest paths, and blocking redundant ports. But convergence
       takes 30-50 seconds -- unacceptable for trading.

    3. Root bridge election uses Bridge ID (priority + MAC). Control
       this by setting low priority on your core switches. Never let
       the root be elected by MAC address chance.

    4. BPDUs carry the root bridge info, path costs, and timers.
       They are sent to multicast address 01:80:C2:00:00:00 every
       2 seconds from the root, relayed by all other switches.

    5. RSTP (802.1w) reduces convergence to 1-6 seconds using
       Proposal/Agreement handshakes and pre-computed Alternate ports.
       Still too slow for HFT critical paths.

    6. Trading firms avoid STP overhead entirely by using:
       - MLAG/VPC for active-active Layer 2 (no blocked ports)
       - Full Layer 3 routed designs with ECMP + BFD
       - Point-to-point links with no physical loops
       The goal: sub-millisecond failover on the critical trading path.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - IEEE 802.1D — MAC Bridges: the standard that defines the Spanning Tree
#   Protocol; PDF free via the IEEE GET program —
#   https://www.ieee802.org/1/pages/802.1D.html
# - NetworkAcademy.IO — The Spanning-Tree Algorithm: root-bridge election,
#   root-path cost, and convergence —
#   https://www.networkacademy.io/ccna/spanning-tree/the-spanning-tree-algorithm
# - NetworkAcademy.IO — Spanning-Tree Port Roles: root, designated, and
#   blocked ports and how they are chosen —
#   https://www.networkacademy.io/ccna/spanning-tree/spanning-tree-port-roles
# =============================================================================
