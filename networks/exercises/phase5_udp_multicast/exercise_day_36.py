"""
Exercise Day 36: Multicast Routing
===================================

Multicast routing ensures that traffic from a source reaches all interested
receivers without unnecessary duplication. Unlike unicast (one-to-one) or
broadcast (one-to-all), multicast delivers one-to-many efficiently by building
distribution trees through the network.

Key concepts covered:
- RPF (Reverse Path Forwarding) check: the fundamental loop-prevention mechanism
- PIM-DM (Dense Mode): flood-and-prune approach, assumes all hosts want traffic
- PIM-SM (Sparse Mode): explicit join model using a Rendezvous Point (RP)
- SPT (Shortest Path Tree) switchover: moving from shared tree to source tree
- PIM-SSM (Source-Specific Multicast): channel model (S,G) only, no RP needed

HFT relevance:
- Market data feeds (e.g., OPRA, CTA/UTP) are delivered via multicast
- RPF failures cause silent packet loss -- a critical issue for feed handlers
- Shared tree vs SPT tradeoffs affect first-packet latency for new sources
- RP placement and failover directly impact multicast convergence time
- (S,G) state is preferred in HFT to eliminate RP dependency and reduce latency

Instructions:
1. Read each quiz question and select your answer before checking the answers section
2. Implement each exercise function following the TODO in its docstring
3. Compare your implementation against the solution functions
4. Run the script to verify all solutions produce correct output
"""

import hashlib
import struct
import socket
from typing import Dict, List, Optional, Set, Tuple
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# QUIZ SECTION
# =============================================================================

QUIZ = """
Q1: What does the RPF (Reverse Path Forwarding) check verify?

    A) That the destination IP is reachable via the interface the packet arrived on
    B) That the source IP is reachable via the interface the packet arrived on
    C) That the TTL has not expired before forwarding
    D) That the multicast group address is valid

Q2: How does PIM-DM differ from PIM-SM in initial traffic distribution?

    A) PIM-DM sends traffic only to receivers that have explicitly joined
    B) PIM-SM floods traffic to all interfaces and then prunes
    C) PIM-DM floods traffic everywhere and then prunes unneeded branches
    D) PIM-DM uses a Rendezvous Point to coordinate initial distribution

Q3: What role does the Rendezvous Point (RP) serve in PIM-SM?

    A) It acts as the source of all multicast traffic
    B) It performs NAT translation for multicast addresses
    C) It serves as the root of the shared distribution tree (*,G)
    D) It encrypts multicast traffic before forwarding

Q4: Why does a PIM-SM router perform an SPT switchover?

    A) To reduce the load on the RP by shifting traffic to the source tree
    B) To increase the hop count for redundancy purposes
    C) To comply with IGMP version requirements
    D) To convert multicast traffic into unicast for the last hop

Q5: What distinguishes PIM-SSM from standard PIM-SM?

    A) PIM-SSM uses IGMPv2 while PIM-SM uses IGMPv3
    B) PIM-SSM requires an RP for every group
    C) PIM-SSM uses (S,G) channels only, eliminating the need for an RP
    D) PIM-SSM operates exclusively over IPv6
"""

# =============================================================================
# QUIZ ANSWERS
# =============================================================================

QUIZ_ANSWERS = """
Q1: B
    The RPF check verifies that a multicast packet arrived on the interface
    that the unicast routing table considers the best path back toward the
    source. If the packet arrives on any other interface, it is dropped to
    prevent forwarding loops.

Q2: C
    PIM Dense Mode assumes all segments have interested receivers. It floods
    multicast traffic out of all interfaces (except the incoming one) and then
    removes branches that send Prune messages. PIM-SM takes the opposite
    approach: traffic flows only where receivers have explicitly joined.

Q3: C
    The RP is the root of the shared tree (*,G). Receivers join the shared
    tree toward the RP, and sources register their traffic with the RP. The
    RP then forwards traffic down the shared tree to all joined receivers.

Q4: A
    Once a last-hop router receives traffic on the shared tree, it may
    determine that a shorter path to the source exists. It initiates an SPT
    switchover by sending a (S,G) Join toward the source, building a
    shortest-path tree that bypasses the RP and reduces latency.

Q5: C
    PIM-SSM (Source-Specific Multicast) uses IGMPv3 to allow receivers to
    specify both the source and the group. This creates (S,G) state directly,
    completely eliminating the need for an RP and shared trees. In HFT, SSM
    is preferred for market data feeds because it removes RP as a single
    point of failure and reduces join latency.
"""


# =============================================================================
# EXERCISE FUNCTIONS
# =============================================================================

def exercise_1():
    """
    RPF Check Implementation

    TODO:
    Given a unicast routing table (mapping destination prefixes to
    next-hop interfaces) and a multicast packet's source IP plus the
    interface it arrived on, determine whether the packet passes the
    RPF check.

    Steps:
    1. Perform a longest-prefix match on the source IP against the
       routing table to find the expected RPF interface.
    2. Compare the expected interface with the actual arrival interface.
    3. Return (pass/fail, expected_interface, actual_interface).

    The routing table is a list of (network_address, prefix_length, interface)
    tuples. Use bitwise operations for prefix matching.

    HFT context: RPF failures on a market data feed mean silent drops.
    Detecting them quickly is critical for feed handler monitoring.
    """
    pass


def exercise_2():
    """
    PIM-DM Prune Simulation

    TODO:
    Simulate PIM Dense Mode flood-and-prune behavior for a simple
    network topology.

    Given:
    - A router with a set of interfaces
    - The interface on which the multicast packet arrived (upstream)
    - A set of interfaces that have sent Prune messages (no receivers downstream)

    Implement:
    1. flood(): return all interfaces except the incoming one (the OIL)
    2. process_prunes(oil, prune_set): remove pruned interfaces from OIL
    3. graft(oil, graft_interface): re-add a previously pruned interface
    4. Simulate a full cycle: flood -> prune -> graft -> final OIL

    Track state transitions and return the OIL at each stage.
    """
    pass


def exercise_3():
    """
    Shared Tree vs SPT Path Comparison

    TODO:
    Given a network topology as an adjacency list with link latencies,
    compare the path metrics for reaching a receiver via:
    1. Shared tree: Source -> RP -> Receiver
    2. Shortest-path tree: Source -> Receiver (direct shortest path)

    Implement Dijkstra's algorithm to compute shortest paths between nodes.
    Then compare hop count and total latency for both tree types.

    Return a report showing:
    - Shared tree path, hop count, and total latency
    - SPT path, hop count, and total latency
    - Latency savings from SPT switchover (in microseconds)

    HFT context: SPT switchover latency savings directly translate to
    faster market data delivery. Even a few microseconds matter.
    """
    pass


def exercise_4():
    """
    RP Selection via Hash

    TODO:
    Implement a hash-based RP selection mechanism (simplified BSR-style).
    Given a set of candidate RPs (each with an IP and priority) and a
    multicast group address, select the RP for that group.

    Algorithm:
    1. For each candidate RP, compute:
       hash_value = hash(group_address + rp_address) & 0x7FFFFFFF
    2. Among candidates with the highest priority (lowest value = highest),
       select the one with the highest hash value.
    3. If there is a tie in hash value, select the RP with the highest
       IP address (numerically).

    Test with multiple groups to verify different groups can map to
    different RPs, distributing load.

    HFT context: RP placement and deterministic selection affect multicast
    convergence time. Predictable RP mapping aids network troubleshooting.
    """
    pass


def exercise_5():
    """
    Multicast Routing Table: (S,G) and (*,G) Entries

    TODO:
    Build a multicast routing table (mroute table) that supports:
    1. Adding (*,G) entries with an incoming interface (toward RP) and OIL
    2. Adding (S,G) entries with an incoming interface (toward source) and OIL
    3. Looking up the forwarding state for a given (source, group) pair:
       - If an (S,G) entry exists, use it (more specific)
       - Otherwise, fall back to the (*,G) entry
       - If neither exists, drop (return None)
    4. Listing all entries in the table with their state

    Each entry should track:
    - Entry type: (S,G) or (*,G)
    - Incoming interface (IIF)
    - Outgoing interface list (OIL)
    - Packet/byte counters
    - Flags (e.g., "T" for SPT, "J" for join pending)

    HFT context: Understanding mroute state is essential when debugging
    why a feed handler is not receiving expected market data.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """RPF Check Implementation"""

    def ip_to_int(ip_str: str) -> int:
        """Convert dotted-decimal IP to 32-bit integer."""
        octets = ip_str.split(".")
        return (int(octets[0]) << 24 | int(octets[1]) << 16
                | int(octets[2]) << 8 | int(octets[3]))

    def longest_prefix_match(
        routing_table: List[Tuple[str, int, str]], source_ip: str
    ) -> Optional[str]:
        """Find the outgoing interface for the longest prefix match."""
        source_int = ip_to_int(source_ip)
        best_match_len = -1
        best_interface = None

        for network, prefix_len, interface in routing_table:
            network_int = ip_to_int(network)
            if prefix_len == 0:
                mask = 0
            else:
                mask = (0xFFFFFFFF << (32 - prefix_len)) & 0xFFFFFFFF

            if (source_int & mask) == (network_int & mask):
                if prefix_len > best_match_len:
                    best_match_len = prefix_len
                    best_interface = interface

        return best_interface

    def rpf_check(
        routing_table: List[Tuple[str, int, str]],
        source_ip: str,
        arrival_interface: str,
    ) -> Tuple[bool, Optional[str], str]:
        """
        Perform RPF check.
        Returns (passed, expected_interface, arrival_interface).
        """
        expected = longest_prefix_match(routing_table, source_ip)
        passed = expected is not None and expected == arrival_interface
        return (passed, expected, arrival_interface)

    # --- Test cases ---
    routing_table = [
        ("0.0.0.0",     0,  "eth0"),      # default route
        ("10.0.0.0",    8,  "eth1"),      # 10/8 via eth1
        ("10.1.0.0",    16, "eth2"),      # 10.1/16 via eth2
        ("10.1.1.0",    24, "eth3"),      # 10.1.1/24 via eth3
        ("192.168.1.0", 24, "eth4"),      # 192.168.1/24 via eth4
    ]

    test_cases = [
        ("10.1.1.50",  "eth3", True,  "Longest match /24 -> eth3"),
        ("10.1.1.50",  "eth2", False, "Should be eth3, not eth2"),
        ("10.1.2.100", "eth2", True,  "Matches 10.1/16 -> eth2"),
        ("10.2.0.1",   "eth1", True,  "Matches 10/8 -> eth1"),
        ("8.8.8.8",    "eth0", True,  "Default route -> eth0"),
        ("8.8.8.8",    "eth1", False, "Default is eth0, not eth1"),
    ]

    print("=" * 65)
    print("Solution 1: RPF Check Implementation")
    print("=" * 65)

    for source, arrival, expected_pass, description in test_cases:
        passed, expected_iface, actual_iface = rpf_check(
            routing_table, source, arrival
        )
        status = "PASS" if passed else "FAIL"
        indicator = "[OK]" if (passed == expected_pass) else "[ERROR]"
        print(f"  {indicator} Source={source:<14} Arrived={arrival:<6} "
              f"RPF={status:<4} (expected iface: {expected_iface}) "
              f"-- {description}")

    print()


def solution_2():
    """PIM-DM Prune Simulation"""

    class PimDmState:
        """Tracks PIM-DM forwarding state for a single (S,G) entry."""

        def __init__(self, all_interfaces: Set[str], incoming: str):
            self.all_interfaces = all_interfaces
            self.incoming = incoming
            self.oil: Set[str] = set()
            self.pruned: Set[str] = set()
            self.history: List[Tuple[str, Set[str]]] = []

        def flood(self) -> Set[str]:
            """Initial flood: forward on all interfaces except incoming."""
            self.oil = self.all_interfaces - {self.incoming}
            self.pruned.clear()
            self._record("FLOOD")
            return set(self.oil)

        def process_prunes(self, prune_interfaces: Set[str]) -> Set[str]:
            """Remove pruned interfaces from OIL."""
            for iface in prune_interfaces:
                if iface in self.oil:
                    self.oil.discard(iface)
                    self.pruned.add(iface)
            self._record("PRUNE")
            return set(self.oil)

        def graft(self, graft_interface: str) -> Set[str]:
            """Re-add a previously pruned interface (immediate rejoin)."""
            if graft_interface in self.pruned:
                self.pruned.discard(graft_interface)
                self.oil.add(graft_interface)
            self._record(f"GRAFT({graft_interface})")
            return set(self.oil)

        def _record(self, event: str):
            self.history.append((event, set(self.oil)))

    # --- Simulation ---
    interfaces = {"eth0", "eth1", "eth2", "eth3", "eth4"}
    incoming = "eth0"  # upstream interface toward source

    dm = PimDmState(interfaces, incoming)

    print("=" * 65)
    print("Solution 2: PIM-DM Prune Simulation")
    print("=" * 65)
    print(f"  Router interfaces: {sorted(interfaces)}")
    print(f"  Upstream (incoming): {incoming}")
    print()

    # Step 1: Flood
    oil = dm.flood()
    print(f"  After FLOOD:  OIL = {sorted(oil)}")

    # Step 2: Prune from interfaces with no receivers
    prunes = {"eth2", "eth4"}
    oil = dm.process_prunes(prunes)
    print(f"  After PRUNE({sorted(prunes)}): OIL = {sorted(oil)}")

    # Step 3: Graft -- a new receiver appeared on eth2
    oil = dm.graft("eth2")
    print(f"  After GRAFT(eth2):  OIL = {sorted(oil)}")

    # Step 4: Another prune
    oil = dm.process_prunes({"eth3"})
    print(f"  After PRUNE(eth3):  OIL = {sorted(oil)}")

    print()
    print("  State transition history:")
    for event, state in dm.history:
        print(f"    {event:<20} -> OIL = {sorted(state)}")

    print()


def solution_3():
    """Shared Tree vs SPT Path Comparison"""

    import heapq

    def dijkstra(
        graph: Dict[str, List[Tuple[str, float]]], start: str
    ) -> Tuple[Dict[str, float], Dict[str, Optional[str]]]:
        """
        Compute shortest paths from start to all reachable nodes.
        graph: adjacency list {node: [(neighbor, latency_us), ...]}
        Returns (distances, predecessors).
        """
        dist: Dict[str, float] = {start: 0.0}
        prev: Dict[str, Optional[str]] = {start: None}
        pq = [(0.0, start)]

        while pq:
            d, u = heapq.heappop(pq)
            if d > dist.get(u, float("inf")):
                continue
            for v, w in graph.get(u, []):
                new_dist = d + w
                if new_dist < dist.get(v, float("inf")):
                    dist[v] = new_dist
                    prev[v] = u
                    heapq.heappush(pq, (new_dist, v))

        return dist, prev

    def reconstruct_path(
        prev: Dict[str, Optional[str]], target: str
    ) -> List[str]:
        """Reconstruct path from predecessor map."""
        path = []
        node: Optional[str] = target
        while node is not None:
            path.append(node)
            node = prev.get(node)
        path.reverse()
        return path

    # --- Network topology (link latencies in microseconds) ---
    # Simulates a data center / exchange network
    topology: Dict[str, List[Tuple[str, float]]] = {
        "SRC":    [("SW1", 5.0),  ("SW2", 8.0)],
        "SW1":    [("SRC", 5.0),  ("SW3", 3.0), ("RP", 10.0)],
        "SW2":    [("SRC", 8.0),  ("SW3", 2.0), ("RP", 4.0)],
        "SW3":    [("SW1", 3.0),  ("SW2", 2.0), ("RCV", 3.0)],
        "RP":     [("SW1", 10.0), ("SW2", 4.0), ("RCV", 6.0)],
        "RCV":    [("SW3", 3.0),  ("RP", 6.0)],
    }

    print("=" * 65)
    print("Solution 3: Shared Tree vs SPT Path Comparison")
    print("=" * 65)

    # Shared tree: SRC -> RP, then RP -> RCV
    dist_from_src, prev_from_src = dijkstra(topology, "SRC")
    dist_from_rp, prev_from_rp = dijkstra(topology, "RP")

    shared_src_to_rp = reconstruct_path(prev_from_src, "RP")
    shared_rp_to_rcv = reconstruct_path(prev_from_rp, "RCV")
    shared_path = shared_src_to_rp + shared_rp_to_rcv[1:]  # avoid dup RP
    shared_latency = dist_from_src["RP"] + dist_from_rp["RCV"]
    shared_hops = len(shared_path) - 1

    # SPT: SRC -> RCV directly
    spt_path = reconstruct_path(prev_from_src, "RCV")
    spt_latency = dist_from_src["RCV"]
    spt_hops = len(spt_path) - 1

    print()
    print(f"  Shared tree (via RP):")
    print(f"    Path:    {' -> '.join(shared_path)}")
    print(f"    Hops:    {shared_hops}")
    print(f"    Latency: {shared_latency:.1f} us")
    print()
    print(f"  Shortest-path tree (SPT):")
    print(f"    Path:    {' -> '.join(spt_path)}")
    print(f"    Hops:    {spt_hops}")
    print(f"    Latency: {spt_latency:.1f} us")
    print()

    savings = shared_latency - spt_latency
    print(f"  SPT switchover saves: {savings:.1f} us "
          f"({savings / shared_latency * 100:.1f}% reduction)")
    print(f"  Hop reduction: {shared_hops - spt_hops} fewer hops")
    print()


def solution_4():
    """RP Selection via Hash"""

    def ip_to_int(ip_str: str) -> int:
        octets = ip_str.split(".")
        return (int(octets[0]) << 24 | int(octets[1]) << 16
                | int(octets[2]) << 8 | int(octets[3]))

    def compute_rp_hash(group_ip: str, rp_ip: str) -> int:
        """
        Compute a hash for RP selection.
        Uses MD5 of (group + rp) to get a deterministic, well-distributed value.
        """
        data = group_ip.encode() + rp_ip.encode()
        digest = hashlib.md5(data).digest()
        value = struct.unpack("!I", digest[:4])[0]
        return value & 0x7FFFFFFF

    def select_rp(
        candidates: List[Tuple[str, int]],  # (rp_ip, priority)
        group_ip: str,
    ) -> Tuple[str, int]:
        """
        Select RP for a group using hash-based selection.
        Lower priority value = higher preference.
        Among same-priority candidates, highest hash wins.
        Tie-break: highest IP address.
        Returns (selected_rp_ip, hash_value).
        """
        best_priority = min(p for _, p in candidates)
        eligible = [(ip, p) for ip, p in candidates if p == best_priority]

        best_rp = None
        best_hash = -1

        for rp_ip, _ in eligible:
            h = compute_rp_hash(group_ip, rp_ip)
            rp_int = ip_to_int(rp_ip)

            if (h > best_hash
                    or (h == best_hash
                        and (best_rp is None
                             or rp_int > ip_to_int(best_rp)))):
                best_hash = h
                best_rp = rp_ip

        return (best_rp, best_hash)

    # --- Test ---
    candidates = [
        ("10.0.0.1", 0),   # priority 0 (highest)
        ("10.0.0.2", 0),
        ("10.0.0.3", 0),
        ("10.0.0.4", 1),   # priority 1 (lower preference)
    ]

    groups = [
        "239.1.1.1",
        "239.1.1.2",
        "239.1.1.3",
        "239.2.0.0",
        "239.10.10.10",
        "239.255.255.255",
    ]

    print("=" * 65)
    print("Solution 4: RP Selection via Hash")
    print("=" * 65)
    print()
    print(f"  Candidate RPs:")
    for rp_ip, prio in candidates:
        print(f"    {rp_ip} (priority={prio})")
    print()

    rp_usage: Dict[str, int] = {}
    for group in groups:
        selected_rp, hash_val = select_rp(candidates, group)
        rp_usage[selected_rp] = rp_usage.get(selected_rp, 0) + 1
        print(f"  Group {group:<18} -> RP {selected_rp} "
              f"(hash=0x{hash_val:08X})")

    print()
    print("  RP load distribution:")
    for rp_ip, count in sorted(rp_usage.items()):
        bar = "#" * (count * 4)
        print(f"    {rp_ip}: {count} groups {bar}")
    print()


def solution_5():
    """Multicast Routing Table: (S,G) and (*,G) Entries"""

    class MrouteEntry:
        """A single multicast routing table entry."""

        def __init__(
            self,
            source: Optional[str],  # None for (*,G)
            group: str,
            iif: str,
            oil: Set[str],
            flags: Optional[Set[str]] = None,
        ):
            self.source = source
            self.group = group
            self.iif = iif
            self.oil = set(oil)
            self.flags = flags if flags else set()
            self.packets = 0
            self.bytes = 0

        @property
        def entry_type(self) -> str:
            if self.source:
                return f"({self.source}, {self.group})"
            return f"(*, {self.group})"

        def forward(self, packet_size: int) -> Set[str]:
            """Forward a packet; update counters; return outgoing interfaces."""
            self.packets += 1
            self.bytes += packet_size
            return set(self.oil)

        def __repr__(self) -> str:
            flags_str = ",".join(sorted(self.flags)) if self.flags else "-"
            return (f"{self.entry_type:<30} IIF={self.iif:<6} "
                    f"OIL={sorted(self.oil)} "
                    f"Flags=[{flags_str}] "
                    f"Pkts={self.packets} Bytes={self.bytes}")

    class MrouteTable:
        """Multicast routing table supporting (S,G) and (*,G) lookups."""

        def __init__(self):
            self.sg_entries: Dict[Tuple[str, str], MrouteEntry] = {}
            self.star_g_entries: Dict[str, MrouteEntry] = {}

        def add_star_g(
            self, group: str, iif: str, oil: Set[str],
            flags: Optional[Set[str]] = None,
        ):
            """Add or update a (*,G) entry."""
            entry = MrouteEntry(None, group, iif, oil, flags)
            self.star_g_entries[group] = entry

        def add_sg(
            self, source: str, group: str, iif: str, oil: Set[str],
            flags: Optional[Set[str]] = None,
        ):
            """Add or update an (S,G) entry."""
            entry = MrouteEntry(source, group, iif, oil, flags)
            self.sg_entries[(source, group)] = entry

        def lookup(
            self, source: str, group: str
        ) -> Optional[MrouteEntry]:
            """
            Look up forwarding state.
            (S,G) takes precedence over (*,G).
            """
            sg = self.sg_entries.get((source, group))
            if sg is not None:
                return sg
            return self.star_g_entries.get(group)

        def forward_packet(
            self, source: str, group: str, packet_size: int
        ) -> Optional[Set[str]]:
            """Forward a packet and return the set of outgoing interfaces."""
            entry = self.lookup(source, group)
            if entry is None:
                return None
            return entry.forward(packet_size)

        def show_mroute(self):
            """Display all mroute entries (similar to 'show ip mroute')."""
            all_entries = (
                list(self.star_g_entries.values())
                + list(self.sg_entries.values())
            )
            all_entries.sort(key=lambda e: (e.group, e.source or ""))
            for entry in all_entries:
                print(f"    {entry}")

    # --- Build and test ---
    print("=" * 65)
    print("Solution 5: Multicast Routing Table")
    print("=" * 65)
    print()

    table = MrouteTable()

    # Market data feed groups
    table.add_star_g(
        group="239.1.1.1",
        iif="eth0",  # toward RP
        oil={"eth1", "eth2", "eth3"},
        flags={"J"},  # joined
    )
    table.add_star_g(
        group="239.1.1.2",
        iif="eth0",
        oil={"eth1", "eth4"},
        flags={"J"},
    )

    # SPT entries for specific high-rate sources
    table.add_sg(
        source="10.10.1.1",
        group="239.1.1.1",
        iif="eth5",  # direct toward source
        oil={"eth1", "eth2", "eth3"},
        flags={"T"},  # SPT bit set
    )
    table.add_sg(
        source="10.10.2.1",
        group="239.1.1.1",
        iif="eth0",
        oil={"eth2"},
        flags={"J"},
    )

    print("  Multicast routing table:")
    table.show_mroute()
    print()

    # Forward test packets
    test_packets = [
        ("10.10.1.1", "239.1.1.1", 1500, "(S,G) match expected"),
        ("10.10.2.1", "239.1.1.1", 800,  "(S,G) match expected"),
        ("10.10.9.9", "239.1.1.1", 1200, "(*,G) fallback expected"),
        ("10.10.1.1", "239.1.1.2", 500,  "(*,G) fallback expected"),
        ("10.10.1.1", "239.9.9.9", 100,  "No entry, drop expected"),
    ]

    print("  Forwarding test:")
    for src, grp, size, description in test_packets:
        result = table.forward_packet(src, grp, size)
        entry = table.lookup(src, grp)
        if result is None:
            print(f"    ({src}, {grp}) -> DROPPED "
                  f"-- {description}")
        else:
            print(f"    ({src}, {grp}) -> {sorted(result)} "
                  f"via {entry.entry_type} -- {description}")

    print()
    print("  Table after forwarding (counters updated):")
    table.show_mroute()
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print()
    print("Day 36: Multicast Routing")
    print("=" * 65)
    print()

    print(QUIZ)
    print("-" * 65)
    print("Scroll down for answers after attempting the quiz.")
    print("-" * 65)
    print(QUIZ_ANSWERS)

    solution_1()
    solution_2()
    solution_3()
    solution_4()
    solution_5()

    print("=" * 65)
    print("All solutions executed successfully.")
    print("=" * 65)
