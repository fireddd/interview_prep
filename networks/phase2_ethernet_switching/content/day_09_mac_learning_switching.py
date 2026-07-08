"""
Day 9: MAC Learning and Switch Operation
==========================================
Topics Covered:
    1. How Ethernet switches learn MAC addresses
    2. CAM (Content Addressable Memory) / MAC address table
    3. Switch forwarding decisions: flood, forward, filter
    4. Unknown unicast flooding
    5. Broadcast and multicast handling
    6. CAM table aging and expiration
    7. MAC table overflow and security implications

=============================================================================
SECTION 1: SWITCH OPERATION FUNDAMENTALS
=============================================================================

An Ethernet switch is a Layer 2 device that forwards frames based on
destination MAC addresses. Unlike a hub (which floods every frame out
every port), a switch learns which MAC addresses are reachable on which
ports and forwards frames only where needed.

THE THREE SWITCH ACTIONS:

    1. FLOODING  -- Send frame out ALL ports except the one it arrived on.
                    Done for unknown unicast (dst MAC not in CAM table)
                    and for broadcast frames (dst = FF:FF:FF:FF:FF:FF).

    2. FORWARDING -- Send frame out a SINGLE specific port.
                     Done when the dst MAC is in the CAM table and the
                     destination port differs from the source port.

    3. FILTERING  -- DROP the frame (do not forward it).
                     Done when the dst MAC is in the CAM table and the
                     destination port is the SAME as the source port
                     (the sender and receiver are on the same segment).

CAM TABLE (Content Addressable Memory):

    A CAM table maps MAC addresses to switch ports. "Content Addressable"
    means you look up by content (the MAC address) rather than by index.

    +-------------------+------+-----------+
    | MAC Address       | Port | Age Timer |
    +-------------------+------+-----------+
    | AA:BB:CC:DD:EE:01 |  1   | 180 sec   |
    | AA:BB:CC:DD:EE:02 |  3   | 45 sec    |
    | AA:BB:CC:DD:EE:03 |  2   | 300 sec   |
    +-------------------+------+-----------+

    Default aging time: 300 seconds (5 minutes) on most switches.
    Cisco default: 300 seconds.

=============================================================================
SECTION 2: MAC LEARNING PROCESS (Step by Step)
=============================================================================

Consider a 4-port switch with an empty CAM table.

    Host A (AA:AA) ---[Port 1]---+
    Host B (BB:BB) ---[Port 2]---+---[ SWITCH ]
    Host C (CC:CC) ---[Port 3]---+
    Host D (DD:DD) ---[Port 4]---+

STEP 1: Host A sends a frame to Host C.

    Frame arrives on Port 1: Src=AA:AA, Dst=CC:CC

    LEARN: Switch sees Src=AA:AA on Port 1.
           CAM table entry: AA:AA -> Port 1

    LOOKUP: Dst=CC:CC -- not in CAM table (unknown unicast).
    ACTION: FLOOD out Ports 2, 3, 4 (all except ingress Port 1).

    CAM Table:
    +-------+------+
    | AA:AA | P1   |
    +-------+------+

STEP 2: Host C replies to Host A.

    Frame arrives on Port 3: Src=CC:CC, Dst=AA:AA

    LEARN: Switch sees Src=CC:CC on Port 3.
           CAM table entry: CC:CC -> Port 3

    LOOKUP: Dst=AA:AA -- found in CAM table -> Port 1.
    ACTION: FORWARD out Port 1 only.

    CAM Table:
    +-------+------+
    | AA:AA | P1   |
    | CC:CC | P3   |
    +-------+------+

STEP 3: Host A sends another frame to Host C.

    Frame arrives on Port 1: Src=AA:AA, Dst=CC:CC

    LEARN: AA:AA already on Port 1 -- refresh age timer.
    LOOKUP: CC:CC found in CAM table -> Port 3.
    ACTION: FORWARD out Port 3 only. No flooding needed.

    Result: After initial exchange, traffic between A and C
    is forwarded directly without flooding.

STEP 4: Host B sends a broadcast (e.g., ARP request).

    Frame arrives on Port 2: Src=BB:BB, Dst=FF:FF:FF:FF:FF:FF

    LEARN: BB:BB -> Port 2
    LOOKUP: Dst is broadcast.
    ACTION: FLOOD out Ports 1, 3, 4.

    Broadcasts are ALWAYS flooded, even if the switch has a
    full CAM table. This is by design -- broadcasts must reach
    all hosts on the LAN segment.

=============================================================================
SECTION 3: CAM TABLE AGING
=============================================================================

    - Each CAM entry has an age timer, typically starting at 300 seconds.
    - When a frame with a known source MAC arrives, the timer resets.
    - When the timer expires, the entry is removed.
    - Purpose: handle host mobility and topology changes. If a host is
      unplugged and moved to a different port, the stale entry ages out
      and the new port is learned.
    - Trade-off: shorter aging = faster convergence after topology change
      but more flooding. Longer aging = less flooding but slower to adapt.

=============================================================================
SECTION 4: INTERVIEW Q&A
=============================================================================

Q1: What happens when the CAM table is full?
A1: When the CAM table reaches capacity, the switch cannot learn new MAC
    addresses. New unknown unicasts are flooded to all ports. Some switches
    drop the oldest entry; others simply stop learning. A full CAM table
    effectively turns the switch into a hub for unknown destinations,
    which is exploited in MAC flooding attacks.

Q2: How does a MAC flooding attack work?
A2: An attacker sends thousands of frames with random source MACs to fill
    the CAM table. Once full, the switch cannot learn legitimate MACs, so
    all traffic (including unicast meant for specific hosts) gets flooded
    to all ports. The attacker can then sniff traffic not intended for them.
    Defense: port security (limit MACs per port), dynamic ARP inspection,
    802.1X authentication.

Q3: What is the typical CAM table aging time, and why?
A3: 300 seconds (5 minutes) is the IEEE 802.1D default. This balances
    two concerns: (1) keeping the table current when hosts move or
    disconnect, and (2) minimizing unnecessary flooding from expired
    entries. In practice, most active hosts refresh their entries well
    before the 300-second timeout through regular traffic.

Q4: What is the difference between a hub, a switch, and a router?
A4: Hub: Layer 1, floods all frames to all ports (shared collision domain).
    Switch: Layer 2, forwards based on MAC addresses (separate collision
    domains per port, shared broadcast domain).
    Router: Layer 3, forwards based on IP addresses (separate broadcast
    domains per interface). In HFT networks, switches are often configured
    with minimal features (no STP, static VLANs) to reduce latency.

Q5: Can two hosts on the same switch port communicate?
A5: If both hosts share a port (via a downstream hub or daisy-chain), the
    switch sees both MACs on the same port. If Host A sends to Host B and
    both are on Port 1, the switch looks up B's MAC, finds Port 1, and
    FILTERS the frame (does not forward it). The downstream hub handles
    local delivery. This is the filtering action.

Q6: What is TCAM and how does it relate to CAM?
A6: CAM does exact match (MAC -> port). TCAM (Ternary CAM) supports
    wildcard matching with don't-care bits, used for ACLs, QoS policies,
    and routing table lookups. TCAM is more expensive and power-hungry.
    In HFT switches (e.g., Memory-map or cut-through models), TCAM size
    and lookup latency directly affect forwarding speed.

Q7: In HFT, what switch-level optimizations are common?
A7: (1) Cut-through switching: forward as soon as dst MAC is read, before
    receiving full frame (vs store-and-forward which waits for FCS).
    (2) Minimal CAM table sizes since HFT networks have few hosts.
    (3) Disable STP to eliminate convergence delays.
    (4) PTP (Precision Time Protocol) hardware timestamping in the switch.
    (5) VLAN isolation for market data vs. order entry traffic.
"""

import time
from collections import OrderedDict


# =============================================================================
# DEMO 1: Switch with MAC Learning (Dict-based CAM Table)
# =============================================================================

def demo_switch_mac_learning():
    """Simulate a basic Ethernet switch with MAC address learning."""
    print("=" * 60)
    print("DEMO 1: Switch with MAC Learning")
    print("=" * 60)

    class EthernetSwitch:
        """Simple Ethernet switch simulator with CAM table."""

        def __init__(self, name, num_ports, aging_time=300):
            self.name = name
            self.num_ports = num_ports
            self.aging_time = aging_time
            # CAM table: {mac_address: {"port": int, "timestamp": float}}
            self.cam_table = {}

        def learn(self, src_mac, port, timestamp):
            """Learn a source MAC address on a port."""
            if src_mac in self.cam_table:
                old_port = self.cam_table[src_mac]["port"]
                if old_port != port:
                    print(f"    [LEARN] {src_mac} moved: Port {old_port} -> Port {port}")
                else:
                    print(f"    [LEARN] {src_mac} on Port {port} (timer refreshed)")
            else:
                print(f"    [LEARN] {src_mac} -> Port {port} (new entry)")
            self.cam_table[src_mac] = {"port": port, "timestamp": timestamp}

        def lookup(self, dst_mac):
            """Look up destination MAC in CAM table."""
            if dst_mac == "FF:FF:FF:FF:FF:FF":
                return None  # broadcast -- always flood
            entry = self.cam_table.get(dst_mac)
            if entry:
                return entry["port"]
            return None  # unknown unicast

        def process_frame(self, src_mac, dst_mac, ingress_port, timestamp):
            """Process a frame: learn source, then forward/flood/filter."""
            print(f"\n  Frame: {src_mac} -> {dst_mac} (arrived Port {ingress_port})")

            # Step 1: Learn source MAC
            self.learn(src_mac, ingress_port, timestamp)

            # Step 2: Determine forwarding action
            is_broadcast = (dst_mac == "FF:FF:FF:FF:FF:FF")
            dst_port = self.lookup(dst_mac)

            if is_broadcast:
                flood_ports = [p for p in range(1, self.num_ports + 1) if p != ingress_port]
                print(f"    [FLOOD] Broadcast -> Ports {flood_ports}")
                return ("flood", flood_ports)
            elif dst_port is None:
                flood_ports = [p for p in range(1, self.num_ports + 1) if p != ingress_port]
                print(f"    [FLOOD] Unknown unicast -> Ports {flood_ports}")
                return ("flood", flood_ports)
            elif dst_port == ingress_port:
                print(f"    [FILTER] Dst on same port as src (Port {ingress_port})")
                return ("filter", [])
            else:
                print(f"    [FORWARD] -> Port {dst_port}")
                return ("forward", [dst_port])

        def show_cam_table(self):
            """Display the current CAM table."""
            print(f"\n  CAM Table for {self.name}:")
            print(f"  {'MAC Address':<20s} {'Port':<6s} {'Age(s)':<8s}")
            print(f"  {'-'*20} {'-'*6} {'-'*8}")
            now = time.time()
            for mac, entry in sorted(self.cam_table.items()):
                age = now - entry["timestamp"]
                print(f"  {mac:<20s} {entry['port']:<6d} {age:<8.1f}")
            if not self.cam_table:
                print(f"  (empty)")

    # Simulate the learning process
    sw = EthernetSwitch("SW1", num_ports=4)
    t = time.time()

    print("\n--- Scenario: Learning and forwarding ---")

    # Step 1: A -> C (unknown unicast, will flood)
    sw.process_frame("AA:AA:AA:AA:AA:01", "CC:CC:CC:CC:CC:03", 1, t)
    sw.show_cam_table()

    # Step 2: C -> A (known unicast, will forward)
    sw.process_frame("CC:CC:CC:CC:CC:03", "AA:AA:AA:AA:AA:01", 3, t + 1)
    sw.show_cam_table()

    # Step 3: A -> C again (now both known, direct forward)
    sw.process_frame("AA:AA:AA:AA:AA:01", "CC:CC:CC:CC:CC:03", 1, t + 2)

    # Step 4: B sends broadcast
    sw.process_frame("BB:BB:BB:BB:BB:02", "FF:FF:FF:FF:FF:FF", 2, t + 3)
    sw.show_cam_table()

    # Step 5: D -> D on same port (filter)
    sw.cam_table["DD:DD:DD:DD:DD:04"] = {"port": 4, "timestamp": t}
    sw.process_frame("DD:DD:DD:DD:DD:04", "DD:DD:DD:DD:DD:04", 4, t + 4)


# =============================================================================
# DEMO 2: Flooding vs Forwarding Decision Logic
# =============================================================================

def demo_flooding_vs_forwarding():
    """Show how a switch decides between flooding and forwarding."""
    print("\n" + "=" * 60)
    print("DEMO 2: Flooding vs Forwarding Decision Logic")
    print("=" * 60)

    print("""
    Switch decision tree for each incoming frame:

    1. LEARN source MAC on ingress port (always)
    2. Look up destination MAC:
       +-- Is it broadcast (FF:FF:FF:FF:FF:FF)?
       |   YES -> FLOOD to all ports except ingress
       |
       +-- Is dst MAC in CAM table?
       |   NO  -> FLOOD (unknown unicast)
       |   YES -> Is dst port == ingress port?
       |          YES -> FILTER (drop)
       |          NO  -> FORWARD to dst port
    """)

    # Decision matrix
    scenarios = [
        ("Unicast, dst unknown",     "AA:AA", "BB:BB", 1, {},                        "FLOOD"),
        ("Unicast, dst known",       "AA:AA", "BB:BB", 1, {"BB:BB": 2},              "FORWARD"),
        ("Unicast, dst same port",   "AA:AA", "BB:BB", 1, {"BB:BB": 1},              "FILTER"),
        ("Broadcast",                "AA:AA", "FF:FF:FF:FF:FF:FF", 1, {"AA:AA": 1},  "FLOOD"),
        ("Multicast (01:00:5E:*)",   "AA:AA", "01:00:5E:00:00:01", 1, {},            "FLOOD"),
    ]

    print(f"  {'Scenario':<28s} {'Src':<8s} {'Dst':<20s} {'Port':<6s} {'CAM':<14s} {'Action':<10s}")
    print(f"  {'-'*28} {'-'*8} {'-'*20} {'-'*6} {'-'*14} {'-'*10}")

    for desc, src, dst, port, cam, expected in scenarios:
        cam_str = str(cam) if cam else "{}"
        if len(cam_str) > 14:
            cam_str = cam_str[:11] + "..."

        # Determine action
        if dst == "FF:FF:FF:FF:FF:FF" or dst.startswith("01:00:5E"):
            action = "FLOOD"
        elif dst in cam:
            if cam[dst] == port:
                action = "FILTER"
            else:
                action = "FORWARD"
        else:
            action = "FLOOD"

        match_str = "ok" if action == expected else "MISMATCH"
        print(f"  {desc:<28s} {src:<8s} {dst:<20s} {port:<6d} {cam_str:<14s} {action:<10s} [{match_str}]")

    # Count-based analysis
    print("\n  Traffic reduction example:")
    print("  4-port switch, 100 frames between known hosts:")
    num_ports = 4
    frames = 100
    flood_copies = frames * (num_ports - 1)  # if all unknown
    forward_copies = frames * 1               # if all known
    print(f"    Without learning (all flood): {flood_copies} frame copies")
    print(f"    With learning (all forward):  {forward_copies} frame copies")
    print(f"    Bandwidth saved: {((flood_copies - forward_copies) / flood_copies) * 100:.0f}%")


# =============================================================================
# DEMO 3: CAM Table Aging with Timestamps
# =============================================================================

def demo_cam_table_aging():
    """Simulate CAM table aging and entry expiration."""
    print("\n" + "=" * 60)
    print("DEMO 3: CAM Table Aging with Timestamps")
    print("=" * 60)

    class AgingCAMTable:
        """CAM table with aging timer support."""

        def __init__(self, aging_time=300):
            self.aging_time = aging_time
            self.entries = {}  # mac -> {"port": int, "last_seen": float}

        def learn(self, mac, port, current_time):
            self.entries[mac] = {"port": port, "last_seen": current_time}

        def age_out(self, current_time):
            """Remove entries older than aging_time."""
            expired = []
            for mac, entry in self.entries.items():
                age = current_time - entry["last_seen"]
                if age > self.aging_time:
                    expired.append(mac)
            for mac in expired:
                del self.entries[mac]
            return expired

        def show(self, current_time):
            print(f"    {'MAC Address':<20s} {'Port':<6s} {'Age(s)':<10s} {'TTL(s)':<10s}")
            print(f"    {'-'*20} {'-'*6} {'-'*10} {'-'*10}")
            for mac, entry in sorted(self.entries.items()):
                age = current_time - entry["last_seen"]
                ttl = self.aging_time - age
                status = f"{ttl:.0f}" if ttl > 0 else "EXPIRED"
                print(f"    {mac:<20s} {entry['port']:<6d} {age:<10.0f} {status:<10s}")
            if not self.entries:
                print(f"    (empty)")

    # Simulate with a short aging time for demonstration
    AGING_TIME = 30  # 30 seconds for demo (real switches use 300)
    cam = AgingCAMTable(aging_time=AGING_TIME)

    print(f"\n  Aging time: {AGING_TIME} seconds (real default: 300 seconds)")

    # Use a simulated clock instead of real time
    clock = 0.0

    # T=0: Learn three MACs
    print(f"\n  T={clock:.0f}s: Three hosts send frames")
    cam.learn("AA:AA:AA:AA:AA:01", 1, clock)
    cam.learn("BB:BB:BB:BB:BB:02", 2, clock)
    cam.learn("CC:CC:CC:CC:CC:03", 3, clock)
    cam.show(clock)

    # T=10: Host A sends again (refreshes timer)
    clock = 10.0
    print(f"\n  T={clock:.0f}s: Host A sends another frame (timer refreshed)")
    cam.learn("AA:AA:AA:AA:AA:01", 1, clock)
    cam.show(clock)

    # T=20: Host A sends again
    clock = 20.0
    print(f"\n  T={clock:.0f}s: Host A active again")
    cam.learn("AA:AA:AA:AA:AA:01", 1, clock)
    cam.show(clock)

    # T=31: B and C should age out (last seen at T=0, age=31 > 30)
    clock = 31.0
    expired = cam.age_out(clock)
    print(f"\n  T={clock:.0f}s: Aging check -- expired entries: {expired}")
    cam.show(clock)

    # T=51: A should age out (last seen at T=20, age=31 > 30)
    clock = 51.0
    expired = cam.age_out(clock)
    print(f"\n  T={clock:.0f}s: Aging check -- expired entries: {expired}")
    cam.show(clock)

    print(f"""
    Key observations:
    - Active hosts refresh their CAM entry with every frame sent.
    - Silent hosts age out and must be re-learned (via flooding).
    - In HFT networks, aging timers are sometimes set very low (e.g., 30s)
      to quickly adapt to failover scenarios, or very high to prevent
      unnecessary flooding on quiet but valid links.
    """)


# =============================================================================
# DEMO 4: Multi-Port Switch Processing a Sequence of Frames
# =============================================================================

def demo_multi_port_switch():
    """Process a realistic sequence of frames through a switch."""
    print("\n" + "=" * 60)
    print("DEMO 4: Multi-Port Switch Frame Processing")
    print("=" * 60)

    class Switch:
        def __init__(self, num_ports):
            self.num_ports = num_ports
            self.cam = {}
            self.stats = {
                "total_frames": 0,
                "floods": 0,
                "forwards": 0,
                "filters": 0,
            }

        def process(self, src_mac, dst_mac, ingress_port):
            self.stats["total_frames"] += 1
            # Learn
            self.cam[src_mac] = ingress_port

            # Forward decision
            is_broadcast = (dst_mac == "FF:FF:FF:FF:FF:FF")
            is_multicast = dst_mac.startswith("01:")

            if is_broadcast or is_multicast:
                self.stats["floods"] += 1
                egress = [p for p in range(1, self.num_ports + 1) if p != ingress_port]
                return "FLOOD", egress
            elif dst_mac not in self.cam:
                self.stats["floods"] += 1
                egress = [p for p in range(1, self.num_ports + 1) if p != ingress_port]
                return "FLOOD", egress
            elif self.cam[dst_mac] == ingress_port:
                self.stats["filters"] += 1
                return "FILTER", []
            else:
                self.stats["forwards"] += 1
                return "FORWARD", [self.cam[dst_mac]]

    sw = Switch(num_ports=4)

    # Network topology:
    # Port 1: Server A (AA:01), Server B (AA:02) -- via hub
    # Port 2: Client C (CC:03)
    # Port 3: Client D (DD:04)
    # Port 4: Uplink to router (RR:05)

    print("""
    Network topology:
        Port 1: Server A (AA:01), Server B (AA:02) -- shared via hub
        Port 2: Client C (CC:03)
        Port 3: Client D (DD:04)
        Port 4: Uplink to router (RR:05)
    """)

    frames = [
        # (src, dst, port, description)
        ("AA:01", "CC:03", 1, "Server A -> Client C (unknown)"),
        ("CC:03", "AA:01", 2, "Client C -> Server A (known)"),
        ("DD:04", "AA:01", 3, "Client D -> Server A (known)"),
        ("AA:02", "DD:04", 1, "Server B -> Client D (known)"),
        ("RR:05", "FF:FF:FF:FF:FF:FF", 4, "Router ARP broadcast"),
        ("AA:01", "RR:05", 1, "Server A -> Router (known)"),
        ("CC:03", "DD:04", 2, "Client C -> Client D (known)"),
        ("AA:02", "AA:01", 1, "Server B -> Server A (same port, filter)"),
    ]

    print(f"  {'#':<4s} {'Description':<42s} {'Action':<10s} {'Egress':<12s} {'CAM size':<10s}")
    print(f"  {'-'*4} {'-'*42} {'-'*10} {'-'*12} {'-'*10}")

    for i, (src, dst, port, desc) in enumerate(frames, 1):
        action, egress = sw.process(src, dst, port)
        egress_str = str(egress) if egress else "[]"
        print(f"  {i:<4d} {desc:<42s} {action:<10s} {egress_str:<12s} {len(sw.cam):<10d}")

    print(f"\n  Final CAM table:")
    print(f"    {'MAC':<8s} {'Port':<6s}")
    print(f"    {'-'*8} {'-'*6}")
    for mac, port in sorted(sw.cam.items()):
        print(f"    {mac:<8s} {port:<6d}")

    print(f"\n  Statistics:")
    print(f"    Total frames:  {sw.stats['total_frames']}")
    print(f"    Floods:        {sw.stats['floods']}")
    print(f"    Forwards:      {sw.stats['forwards']}")
    print(f"    Filters:       {sw.stats['filters']}")
    efficiency = sw.stats['forwards'] / sw.stats['total_frames'] * 100 if sw.stats['total_frames'] else 0
    print(f"    Efficiency:    {efficiency:.1f}% direct forwards")


# =============================================================================
# DEMO 5: MAC Table Overflow Scenario
# =============================================================================

def demo_mac_table_overflow():
    """Simulate CAM table overflow and its effect on switch behavior."""
    print("\n" + "=" * 60)
    print("DEMO 5: MAC Table Overflow Scenario")
    print("=" * 60)

    class BoundedSwitch:
        """Switch with a fixed-size CAM table to demonstrate overflow."""

        def __init__(self, num_ports, cam_capacity):
            self.num_ports = num_ports
            self.cam_capacity = cam_capacity
            # Use OrderedDict to evict oldest entries on overflow
            self.cam = OrderedDict()
            self.overflow_count = 0

        def learn(self, src_mac, port):
            if src_mac in self.cam:
                # Move to end (most recently used)
                self.cam.move_to_end(src_mac)
                self.cam[src_mac] = port
            elif len(self.cam) >= self.cam_capacity:
                # Table full -- evict oldest entry
                evicted_mac, evicted_port = self.cam.popitem(last=False)
                self.cam[src_mac] = port
                self.overflow_count += 1
                return evicted_mac
            else:
                self.cam[src_mac] = port
            return None

        def lookup(self, dst_mac):
            if dst_mac == "FF:FF:FF:FF:FF:FF":
                return None
            return self.cam.get(dst_mac)

        def process(self, src_mac, dst_mac, ingress_port):
            evicted = self.learn(src_mac, ingress_port)
            dst_port = self.lookup(dst_mac)

            if dst_mac == "FF:FF:FF:FF:FF:FF" or dst_port is None:
                action = "FLOOD"
            elif dst_port == ingress_port:
                action = "FILTER"
            else:
                action = "FORWARD"

            return action, evicted

    # Small CAM table for demonstration
    CAM_SIZE = 8
    sw = BoundedSwitch(num_ports=4, cam_capacity=CAM_SIZE)

    print(f"\n  CAM table capacity: {CAM_SIZE} entries")
    print(f"  Simulating normal traffic then a MAC flooding attack.\n")

    # Phase 1: Normal traffic -- learn legitimate hosts
    legitimate_macs = [f"LE:GI:TI:MA:TE:{i:02X}" for i in range(1, 5)]

    print("  Phase 1: Normal traffic (4 legitimate hosts)")
    print(f"  {'-'*50}")
    for i, mac in enumerate(legitimate_macs):
        port = (i % 4) + 1
        action, evicted = sw.process(mac, "FF:FF:FF:FF:FF:FF", port)
        print(f"    Learned {mac} on Port {port}")

    print(f"  CAM table ({len(sw.cam)}/{CAM_SIZE}):")
    for mac, port in sw.cam.items():
        print(f"    {mac} -> Port {port}")

    # Phase 2: Verify legitimate forwarding works
    print(f"\n  Phase 2: Verify forwarding works")
    print(f"  {'-'*50}")
    action, _ = sw.process(legitimate_macs[0], legitimate_macs[1], 1)
    print(f"    {legitimate_macs[0]} -> {legitimate_macs[1]}: {action}")
    action, _ = sw.process(legitimate_macs[2], legitimate_macs[3], 3)
    print(f"    {legitimate_macs[2]} -> {legitimate_macs[3]}: {action}")

    # Phase 3: MAC flooding attack -- fill CAM with random MACs
    print(f"\n  Phase 3: MAC flooding attack (20 random MACs from Port 4)")
    print(f"  {'-'*50}")
    attack_macs = [f"AT:TA:CK:ER:{i:02X}:{i:02X}" for i in range(20)]

    evictions = []
    for mac in attack_macs:
        action, evicted = sw.process(mac, "FF:FF:FF:FF:FF:FF", 4)
        if evicted:
            evictions.append(evicted)

    print(f"    Sent {len(attack_macs)} frames with random source MACs")
    print(f"    Evictions: {len(evictions)} entries removed")
    print(f"    Legitimate MACs evicted: ", end="")
    legit_evicted = [m for m in evictions if m.startswith("LE:GI")]
    print(f"{len(legit_evicted)}: {legit_evicted}")

    # Phase 4: Check if legitimate forwarding still works
    print(f"\n  Phase 4: Test legitimate forwarding after attack")
    print(f"  {'-'*50}")
    for i in range(0, len(legitimate_macs) - 1, 2):
        src, dst = legitimate_macs[i], legitimate_macs[i + 1]
        action, _ = sw.process(src, dst, (i % 4) + 1)
        print(f"    {src} -> {dst}: {action}")

    print(f"""
    Result: After MAC flooding, legitimate entries were evicted.
    Traffic between known hosts is now FLOODED instead of FORWARDED.
    The attacker on Port 4 receives copies of all flooded traffic.

    Defenses:
    - Port Security: limit the number of MACs per port (e.g., max 5)
    - Dynamic ARP Inspection (DAI)
    - 802.1X port-based authentication
    - DHCP snooping
    - Storm control (rate-limit floods)

    CAM table sizes in real switches:
    - Low-end: 8,000 - 16,000 entries
    - Enterprise: 32,000 - 128,000 entries
    - Data center: 128,000 - 512,000+ entries
    """)


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 9: MAC LEARNING AND SWITCH OPERATION")
    print("=" * 60 + "\n")

    demo_switch_mac_learning()
    demo_flooding_vs_forwarding()
    demo_cam_table_aging()
    demo_multi_port_switch()
    demo_mac_table_overflow()

    print("\n" + "=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. Switches LEARN source MACs, LOOKUP destination MACs. The three
       actions are FLOOD (unknown/broadcast), FORWARD (known unicast to
       different port), and FILTER (known unicast to same port).

    2. The CAM table maps MAC addresses to ports with an aging timer
       (default 300 seconds). Active hosts constantly refresh their
       entries; idle hosts age out and must be re-learned.

    3. Unknown unicast flooding is the main inefficiency in switch
       networks. Once both endpoints are learned, traffic flows only
       on the necessary ports -- reducing bandwidth waste.

    4. MAC flooding attacks exploit finite CAM table size to turn a
       switch into a hub. Port security is the primary defense.

    5. For HFT: (a) Cut-through switches forward frames with minimal
       latency (~100ns vs ~10us for store-and-forward). (b) Small,
       well-configured CAM tables are sufficient since HFT networks
       have few hosts. (c) VLAN isolation prevents market data from
       flooding order entry ports. (d) CAM lookup latency is O(1)
       in hardware but table misses cause flooding latency spikes.

    6. Understand the full decision path: frame arrives -> learn src
       MAC -> lookup dst MAC -> flood/forward/filter. This maps
       directly to how real switch ASICs process every frame.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - NetworkAcademy.IO — Overview of Switching Logic: the flood-and-learn
#   process, building the MAC table, and the forward/filter/flood decision —
#   https://www.networkacademy.io/ccna/ethernet/switching-logic
# - Wikipedia — MAC flooding: how CAM-table overflow forces unknown-unicast
#   flooding, and the security implications —
#   https://en.wikipedia.org/wiki/MAC_flooding
# =============================================================================
