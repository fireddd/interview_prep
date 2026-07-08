"""
Day 36: Multicast Routing - RPF, PIM, and Exchange Feed Topology
=================================================================

Topics Covered:
    1. Why multicast routing differs from unicast routing
    2. Reverse Path Forwarding (RPF)
    3. PIM Dense Mode (PIM-DM) -- flood and prune
    4. PIM Sparse Mode (PIM-SM) -- explicit join, shared tree
    5. Rendezvous Point (RP) election and role
    6. RPT vs SPT switchover
    7. PIM Source-Specific Multicast (PIM-SSM)
    8. MSDP (Multicast Source Discovery Protocol)

=============================================================================
SECTION 1: WHY MULTICAST ROUTING IS DIFFERENT
=============================================================================

Unicast routing: destination address is in the routing table. The router
looks up the destination IP and forwards toward it. Simple.

Multicast routing: the destination is a GROUP ADDRESS (224.0.0.0/4). No
router has a route "to" 239.1.1.1 -- that address does not live anywhere.
Instead, multicast routing must build a TREE from the source toward all
interested receivers. The fundamental question flips:

    Unicast:    "Where is the destination?"
    Multicast:  "Where is the source, and who wants this traffic?"

    Unicast Forwarding:
    +--------+       +--------+       +--------+
    | Sender | ----> | Router | ----> | Recv   |
    +--------+       +--------+       +--------+
    Route table: dst 10.1.1.0/24 -> next-hop 10.2.2.1

    Multicast Forwarding:
    +--------+       +--------+       +--------+
    | Source | ----> | Router | ---+-> | Recv A |
    +--------+       +--------+   |   +--------+
                                  |
                                  +-> +--------+
                                      | Recv B |
                                      +--------+
    No route to 239.1.1.1 -- router builds a distribution TREE.

Key differences:
    - Unicast: one copy, one path, one destination
    - Multicast: one copy in, potentially many copies out
    - Multicast state is (S, G) or (*, G) -- source + group pairs
    - Routers maintain per-group, per-interface forwarding state
    - Loop prevention uses RPF, not TTL/hop-limit alone

INTERVIEW: Q/A
    Q: Why can't you just use unicast routing tables for multicast?
    A: Unicast tables map destination prefixes to next-hops. A multicast
       group address (e.g., 239.1.1.1) is not a host -- it has no
       topological location. You need a source-rooted or shared tree that
       delivers traffic to all group members. The forwarding decision is
       "replicate out every interface with downstream receivers," not
       "forward to one next-hop." This requires entirely different state:
       (S,G) or (*,G) entries with outgoing interface lists (OILs).


=============================================================================
SECTION 2: REVERSE PATH FORWARDING (RPF)
=============================================================================

RPF is the loop-prevention mechanism for multicast. Instead of checking
where the packet is GOING, RPF checks where it CAME FROM:

    "Did this multicast packet arrive on the interface I would use
     to send unicast traffic BACK to the source?"

    If YES  -> Accept and forward (packet is on the shortest path)
    If NO   -> Drop (packet arrived via a suboptimal/looped path)

    RPF Check Diagram:
    +----------+     eth0     +----------+     eth1     +----------+
    | Source   | -----------> | Router R | -----------> | Recv     |
    | 10.1.1.1 |              |          |              |          |
    +----------+              +----------+              +----------+

    R's unicast route to 10.1.1.1: via eth0
    Packet from 10.1.1.1 arrives on eth0 -> RPF PASS (accept)
    Packet from 10.1.1.1 arrives on eth1 -> RPF FAIL (drop)

RPF uses the UNICAST routing table (or a separate multicast RIB like
MBGP) to determine the expected incoming interface for a given source.

INTERVIEW: Q/A
    Q: Why is RPF necessary? Why not just use TTL to prevent loops?
    A: TTL prevents infinite loops but does not prevent DUPLICATE delivery.
       Without RPF, a packet could arrive at a router from two directions;
       the router would forward both copies, creating duplicate data on
       every downstream branch. RPF ensures only the copy arriving on the
       shortest path from the source is accepted. In HFT, duplicate
       market data packets waste processing time and can confuse sequence
       number tracking in feed handlers.


=============================================================================
SECTION 3: PIM DENSE MODE (PIM-DM) -- FLOOD AND PRUNE
=============================================================================

PIM-DM assumes all routers want the multicast traffic (dense receivers).
It uses a flood-and-prune approach:

    1. FLOOD: Source sends, all PIM-DM routers forward everywhere
    2. PRUNE: Routers with no interested receivers send Prune messages
       upstream to stop receiving traffic on that branch
    3. GRAFT: If a new receiver appears on a pruned branch, a Graft
       message re-attaches it immediately (no waiting)

    Flood Phase:                    Prune Phase:
    +--+    +--+    +--+           +--+    +--+    +--+
    |S | -> |R1| -> |R2|           |S | -> |R1| -> |R2|
    +--+    +--+    +--+           +--+    +--+    +--+
              |                              |
              v                              X (pruned)
            +--+                           +--+
            |R3| (no receivers)            |R3|
            +--+                           +--+

    State timer: Prune state expires after ~3 minutes, then traffic
    floods again. This periodic flood-and-prune cycle wastes bandwidth.

PIM-DM builds a SOURCE-SPECIFIC TREE (SPT) by flooding from the source
and trimming branches. Each router holds (S,G) state.

INTERVIEW: Q/A
    Q: Why is PIM-DM unsuitable for large-scale multicast like exchange
       feeds?
    A: PIM-DM periodically floods traffic to ALL routers, even those
       without receivers, then prunes. This wastes bandwidth on every
       flood cycle (default ~3 min). Exchange feed networks have sparse
       receivers relative to total routers -- most routers do not need the
       feed. PIM-SM with explicit joins is far more efficient. No major
       exchange or HFT network uses PIM-DM for production feeds.


=============================================================================
SECTION 4: PIM SPARSE MODE (PIM-SM) -- EXPLICIT JOIN
=============================================================================

PIM-SM assumes most routers do NOT want multicast traffic. Receivers
must explicitly join a group. PIM-SM introduces two tree types:

    1. SHARED TREE (RPT - Rendezvous Point Tree):
       - Rooted at the RP (Rendezvous Point)
       - Receivers join toward the RP using (*,G) state
       - Traffic from any source flows: Source -> RP -> Receivers
       - Suboptimal paths (traffic always traverses the RP)

    2. SHORTEST PATH TREE (SPT):
       - Rooted at the source
       - Built when traffic rate exceeds a threshold
       - Uses (S,G) state -- optimal path from source to each receiver
       - Bypasses the RP for lower latency

    Shared Tree (RPT):              Shortest Path Tree (SPT):
    +--+         +----+             +--+
    |S | ------> | RP | -----+     |S | ------+------+
    +--+         +----+      |     +--+       |      |
                   |         |               |      |
                 +--+      +--+            +--+   +--+
                 |R1|      |R2|            |R1|   |R2|
                 +--+      +--+            +--+   +--+
    Traffic: S->RP->R1,R2           Traffic: S->R1, S->R2
    Path may be suboptimal          Optimal (shortest) path

    RPT-to-SPT Switchover:
    1. Receiver joins (*,G) -- traffic arrives via RP (shared tree)
    2. First-hop router sees source, registers with RP
    3. Last-hop router sees (S,G) traffic, initiates SPT switchover
    4. Last-hop router sends (S,G) Join toward source directly
    5. Once SPT is built, router prunes (S,G) from the RPT
    6. Traffic now flows directly: Source -> Receiver (optimal)

    Default Cisco threshold for SPT switchover: 0 kbps (switch
    immediately after first packet). This means RPT is only used
    briefly during initial join.

INTERVIEW: Q/A
    Q: In an HFT network receiving exchange multicast feeds, would you
       use RPT or SPT?
    A: SPT, always. The RPT adds an unnecessary hop through the RP,
       increasing latency. HFT feed handlers need the shortest possible
       path from the exchange feed source to the receiver. Most routers
       are configured with "ip pim spt-threshold 0" to switch to SPT
       immediately upon receiving the first packet. The RP/RPT is only
       used momentarily during the initial join process.


=============================================================================
SECTION 5: RENDEZVOUS POINT (RP)
=============================================================================

The RP is the root of the shared tree in PIM-SM. All sources register
with the RP; all receivers join toward the RP. It serves as the meeting
point between sources and receivers.

    RP Election Methods:
    1. Static RP:       Manually configured on all routers (simple, fragile)
    2. Auto-RP:         Cisco proprietary, uses 224.0.1.39/40
    3. BSR (Bootstrap): Standard (RFC 5059), routers elect via BSR messages
    4. Anycast RP:      Multiple RPs share same IP via MSDP (redundancy)

    RP Role in PIM-SM:
    +------+                    +----+                    +------+
    |Source| ---(Register)----> | RP | <---(Join *,G)---- | Recv |
    +------+                    +----+                    +------+
       |                          |                          |
       |    Source Register:      |    Shared Tree:          |
       |    Encapsulated data     |    (*,G) Join travels    |
       |    sent to RP in         |    hop-by-hop toward RP  |
       |    unicast Register msg  |                          |

    When RP receives Register from source, it either:
    a) Forwards data down the shared tree to receivers, OR
    b) Sends Register-Stop if no receivers exist for that group

INTERVIEW: Q/A
    Q: What happens if the RP fails in a PIM-SM network?
    A: If the RP fails: (1) existing SPTs continue working -- they do not
       depend on the RP; (2) new joins for (*,G) fail since there is no
       RP to join toward; (3) new sources cannot register. Redundancy is
       achieved via Anycast RP + MSDP or BSR with backup candidates. In
       HFT, RP failure is mitigated by using PIM-SSM which eliminates the
       RP entirely -- receivers join (S,G) directly toward the source.


=============================================================================
SECTION 6: PIM-SSM (SOURCE-SPECIFIC MULTICAST)
=============================================================================

PIM-SSM eliminates the RP entirely. Receivers specify both the source
AND the group they want to join using IGMPv3:

    IGMPv2: "Join group 239.1.1.1"           -> (*,G) -- any source
    IGMPv3: "Join group 239.1.1.1 from 10.1.1.1" -> (S,G) -- specific source

    PIM-SSM builds ONLY source-specific trees (S,G). No shared tree,
    no RP, no Register messages, no RPT-to-SPT switchover.

    SSM Address Range: 232.0.0.0/8 (reserved for SSM)

    PIM-SSM Join:
    +--------+                              +--------+
    | Source | <----(S,G) Join------------- | Recv   |
    | 10.1.1.1|   hop-by-hop toward source  |        |
    +--------+                              +--------+
    Group: 232.1.1.1                     IGMPv3 Join:
    No RP involved at all                INCLUDE 10.1.1.1

    Advantages for HFT:
    - No RP = no single point of failure, no extra hop
    - No Register/RPT phase = faster initial data delivery
    - Source validation built-in = security (cannot spoof source)
    - Deterministic tree = predictable, auditable path
    - Exchanges publish (source_ip, group) pairs -- SSM is natural fit

INTERVIEW: Q/A
    Q: Why do HFT firms prefer PIM-SSM for exchange multicast feeds?
    A: Exchange feeds publish from known source IPs to known group
       addresses. PIM-SSM is the perfect fit: receivers specify the exact
       (source, group) pair via IGMPv3, building a direct SPT with no RP
       dependency. This gives the lowest latency path, eliminates RP as a
       failure point, and provides inherent source validation (only
       packets from the declared source are accepted). CME, Nasdaq, NYSE
       all publish feed specifications as (source_ip, group, port) tuples
       designed for SSM consumption.


=============================================================================
SECTION 7: MSDP (MULTICAST SOURCE DISCOVERY PROTOCOL)
=============================================================================

MSDP allows multiple PIM-SM domains (each with its own RP) to share
source information across domain boundaries.

    +-------------------+         +-------------------+
    |   PIM Domain A    |  MSDP   |   PIM Domain B    |
    |   RP-A            | <-----> |   RP-B            |
    |   Source S1        |  SA msg |   Receiver R1     |
    +-------------------+         +-------------------+

    1. Source S1 registers with RP-A
    2. RP-A sends MSDP Source-Active (SA) message to RP-B
    3. RP-B now knows about S1 and can build a tree toward it
    4. Receiver R1 in Domain B can receive traffic from S1

    Also used for Anycast RP: multiple RPs share the same IP address.
    MSDP keeps them synchronized about active sources.

    Note: MSDP is largely obsoleted by PIM-SSM in modern networks.
    SSM does not need inter-domain source discovery because receivers
    already know the source IP.

INTERVIEW: Q/A
    Q: Is MSDP relevant in modern HFT networks?
    A: Rarely. MSDP was designed for inter-domain ASM (Any-Source
       Multicast) where receivers do not know the source IP. In HFT,
       receivers always know the source IP (published by the exchange),
       so PIM-SSM is used instead. MSDP may appear in legacy networks
       or where Anycast RP is deployed for PIM-SM redundancy, but
       greenfield HFT network designs avoid it entirely.
"""

import time
import random
import collections


# =============================================================================
# DEMO 1: RPF Check Simulation
# =============================================================================

def demo_1_rpf_check():
    """Simulate Reverse Path Forwarding checks on a multi-interface router."""
    print("=" * 70)
    print("DEMO 1: Reverse Path Forwarding (RPF) Check Simulation")
    print("=" * 70)

    # Simulated unicast routing table: source_prefix -> best_interface
    # This is what the router uses to determine RPF interface
    unicast_rib = {
        "10.1.0.0/16":  "eth0",   # Exchange feed source network
        "10.2.0.0/16":  "eth1",   # Partner firm network
        "172.16.0.0/12": "eth2",  # Internal trading network
        "192.168.1.0/24": "eth0", # Management network
    }

    print("\n  Unicast Routing Table (used for RPF lookups):")
    print("  " + "-" * 50)
    print(f"  {'Prefix':<20} {'Best Interface':<15}")
    print("  " + "-" * 50)
    for prefix, iface in unicast_rib.items():
        print(f"  {prefix:<20} {iface:<15}")

    # Incoming multicast packets to check
    test_packets = [
        ("10.1.1.50",  "239.1.1.1", "eth0", "CME market data"),
        ("10.1.1.50",  "239.1.1.1", "eth2", "CME data (wrong iface)"),
        ("10.2.5.10",  "239.2.2.2", "eth1", "Partner feed"),
        ("10.2.5.10",  "239.2.2.2", "eth0", "Partner feed (wrong iface)"),
        ("172.16.3.1", "239.3.3.3", "eth2", "Internal broadcast"),
        ("172.16.3.1", "239.3.3.3", "eth1", "Internal (wrong iface)"),
    ]

    def longest_prefix_match(source_ip, rib):
        """Find the best matching prefix for a source IP."""
        best_match = None
        best_len = -1
        # Simple simulation: parse prefix and check containment
        src_octets = list(map(int, source_ip.split(".")))
        for prefix, iface in rib.items():
            net_str, mask_str = prefix.split("/")
            mask_len = int(mask_str)
            net_octets = list(map(int, net_str.split(".")))
            # Convert to integers for comparison
            src_val = sum(o << (8 * (3 - i)) for i, o in enumerate(src_octets))
            net_val = sum(o << (8 * (3 - i)) for i, o in enumerate(net_octets))
            mask = (0xFFFFFFFF << (32 - mask_len)) & 0xFFFFFFFF
            if (src_val & mask) == (net_val & mask) and mask_len > best_len:
                best_match = iface
                best_len = mask_len
        return best_match

    print("\n  RPF Check Results:")
    print("  " + "-" * 66)
    print(f"  {'Source':<14} {'Group':<14} {'Arrived On':<12} "
          f"{'RPF Iface':<12} {'Result':<8} {'Note'}")
    print("  " + "-" * 66)

    pass_count = 0
    fail_count = 0

    for src, grp, arrived_on, note in test_packets:
        rpf_iface = longest_prefix_match(src, unicast_rib)
        passed = (arrived_on == rpf_iface)
        result = "PASS" if passed else "FAIL"
        if passed:
            pass_count += 1
        else:
            fail_count += 1
        print(f"  {src:<14} {grp:<14} {arrived_on:<12} "
              f"{rpf_iface:<12} {result:<8} {note}")

    print(f"\n  Summary: {pass_count} passed, {fail_count} failed (dropped)")
    print("  RPF failures prevent duplicate delivery and loop formation.")
    print("  [HFT] A misconfigured route causing RPF failure means feed loss.")
    print()


# =============================================================================
# DEMO 2: PIM-DM Flood and Prune Simulation
# =============================================================================

def demo_2_pim_dm_flood_prune():
    """Simulate PIM Dense Mode flood-and-prune behavior on a network."""
    print("=" * 70)
    print("DEMO 2: PIM-DM Flood and Prune Simulation")
    print("=" * 70)

    # Network topology as adjacency list
    # S is source, R1-R6 are routers, H1-H3 are receivers
    topology = {
        "S":  ["R1"],
        "R1": ["S", "R2", "R3"],
        "R2": ["R1", "R4", "R5"],
        "R3": ["R1", "R6"],
        "R4": ["R2"],         # Leaf -- no receivers
        "R5": ["R2", "H1"],   # H1 is a receiver
        "R6": ["R3", "H2", "H3"],  # H2, H3 are receivers
    }

    receivers = {"H1", "H2", "H3"}
    source = "S"
    group = "239.10.10.10"

    print(f"\n  Network Topology (source={source}, group={group}):")
    print("""
      [S] ---> [R1] ---> [R2] ---> [R4] (no receivers)
                |          |
                |          +-----> [R5] ---> [H1]
                |
                +-------> [R3] ---> [R6] ---> [H2]
                                     |
                                     +------> [H3]
    """)

    # Phase 1: Flood -- BFS from source, forward to all neighbors
    print("  --- Phase 1: FLOOD (forward to all downstream neighbors) ---")
    visited = set()
    flood_order = []
    queue = collections.deque([source])
    visited.add(source)
    parent = {source: None}

    while queue:
        node = queue.popleft()
        for neighbor in topology.get(node, []):
            if neighbor not in visited:
                visited.add(neighbor)
                parent[neighbor] = node
                queue.append(neighbor)
                flood_order.append((node, neighbor))

    for src_node, dst_node in flood_order:
        is_recv = dst_node in receivers
        marker = " <-- RECEIVER" if is_recv else ""
        print(f"    {src_node:>3} -> {dst_node:<4} [flooded]{marker}")

    # Phase 2: Prune -- leaf routers with no receivers send prune upstream
    print("\n  --- Phase 2: PRUNE (routers with no receivers prune) ---")
    # Find leaf routers (non-receiver nodes with no downstream non-visited neighbors)
    # In our tree, R4 has no receivers downstream
    pruned = set()

    def should_prune(node):
        """A router prunes if it has no receivers and no un-pruned downstream."""
        if node in receivers:
            return False
        if node == source:
            return False
        children = [n for n in topology.get(node, [])
                     if parent.get(n) == node]
        if not children:
            # Leaf router, not a receiver
            return node not in receivers
        # Internal router: prune if all children are pruned
        return all(c in pruned for c in children)

    # Iterative pruning (bottom-up)
    changed = True
    while changed:
        changed = False
        for node in visited:
            if node not in pruned and node not in receivers and should_prune(node):
                pruned.add(node)
                p = parent.get(node)
                if p:
                    print(f"    {node:>3} -> {p:<4} [PRUNE] "
                          f"(no receivers downstream of {node})")
                changed = True

    # Phase 3: Show final tree
    print("\n  --- Final Multicast Tree (after pruning) ---")
    active_links = []
    for src_node, dst_node in flood_order:
        if dst_node not in pruned:
            active_links.append((src_node, dst_node))
            is_recv = dst_node in receivers
            marker = " <-- RECEIVER" if is_recv else ""
            print(f"    {src_node:>3} -> {dst_node:<4} [active]{marker}")

    print(f"\n  Pruned routers: {sorted(pruned) if pruned else 'none'}")
    print("  Flood-and-prune cycle repeats every ~3 minutes (wasteful).")
    print("  [HFT] PIM-DM is never used for exchange feeds -- too noisy.")
    print()


# =============================================================================
# DEMO 3: PIM-SM Shared Tree (RPT) vs Shortest Path Tree (SPT)
# =============================================================================

def demo_3_rpt_vs_spt():
    """Compare RPT and SPT paths and latencies in a sample network."""
    print("=" * 70)
    print("DEMO 3: PIM-SM -- RPT vs SPT Comparison")
    print("=" * 70)

    # Network with link latencies (microseconds)
    # Nodes: S (source), RP, A, B, C, R (receiver)
    graph = {
        "S":  {"A": 10, "B": 25},
        "A":  {"S": 10, "RP": 15, "C": 12},
        "B":  {"S": 25, "RP": 8, "R": 20},
        "RP": {"A": 15, "B": 8, "C": 30},
        "C":  {"A": 12, "R": 5},
        "R":  {"B": 20, "C": 5},
    }

    print(f"\n  Network Topology (link latencies in microseconds):")
    print("""
                  15us         8us
          [S]---10us---[A]----[RP]----[B]
           |            |      |       |
          25us         12us   30us    20us
           |            |      |       |
           +----[B]    [C]----[RP]    [R]
                        |              |
                       5us             |
                        +----- [R] ----+
    """)

    def dijkstra(graph, start, end):
        """Find shortest path and total latency."""
        dist = {node: float("inf") for node in graph}
        dist[start] = 0
        prev = {node: None for node in graph}
        unvisited = set(graph.keys())

        while unvisited:
            current = min(unvisited, key=lambda n: dist[n])
            if current == end:
                break
            unvisited.remove(current)
            for neighbor, weight in graph[current].items():
                if neighbor in unvisited:
                    new_dist = dist[current] + weight
                    if new_dist < dist[neighbor]:
                        dist[neighbor] = new_dist
                        prev[neighbor] = current

        # Reconstruct path
        path = []
        node = end
        while node is not None:
            path.append(node)
            node = prev[node]
        path.reverse()
        return path, dist[end]

    # RPT path: Source -> RP -> Receiver (via RP always)
    # First find S -> RP, then RP -> R
    path_s_to_rp, lat_s_to_rp = dijkstra(graph, "S", "RP")
    path_rp_to_r, lat_rp_to_r = dijkstra(graph, "RP", "R")
    rpt_path = path_s_to_rp + path_rp_to_r[1:]  # avoid duplicating RP
    rpt_latency = lat_s_to_rp + lat_rp_to_r

    # SPT path: Source -> Receiver (direct shortest path)
    spt_path, spt_latency = dijkstra(graph, "S", "R")

    print("  Shared Tree (RPT) -- traffic must traverse the RP:")
    print(f"    Path:    {' -> '.join(rpt_path)}")
    print(f"    Latency: {rpt_latency} us")

    print("\n  Shortest Path Tree (SPT) -- direct from source:")
    print(f"    Path:    {' -> '.join(spt_path)}")
    print(f"    Latency: {spt_latency} us")

    improvement = rpt_latency - spt_latency
    pct = (improvement / rpt_latency) * 100 if rpt_latency > 0 else 0
    print(f"\n  SPT Improvement: {improvement} us faster ({pct:.1f}% reduction)")
    print(f"  SPT switchover threshold: 0 kbps (switch immediately)")

    print("\n  Switchover Timeline:")
    print("    t=0.000ms  Receiver sends (*,G) Join toward RP")
    print("    t=0.050ms  Join reaches RP, shared tree established")
    print(f"    t=0.050ms  First data arrives via RPT ({rpt_latency} us path)")
    print("    t=0.051ms  Last-hop router triggers SPT switchover")
    print("    t=0.100ms  (S,G) Join reaches source, SPT established")
    print(f"    t=0.100ms  Data now arrives via SPT ({spt_latency} us path)")
    print("    t=0.150ms  RPT branch pruned for this (S,G)")

    print("\n  [HFT] Even 1us matters. SPT switchover is mandatory for feed")
    print("  handlers. The brief RPT phase during join is acceptable because")
    print("  it only occurs once at feed startup, not during trading hours.")
    print()


# =============================================================================
# DEMO 4: Rendezvous Point Election and Tree Building
# =============================================================================

def demo_4_rp_election():
    """Simulate BSR-based RP election and shared tree construction."""
    print("=" * 70)
    print("DEMO 4: Rendezvous Point Election and Tree Building")
    print("=" * 70)

    # BSR (Bootstrap Router) election: highest priority wins,
    # then highest IP breaks ties
    rp_candidates = [
        {"router": "R1", "ip": "10.0.0.1", "priority": 100, "uptime_hrs": 720},
        {"router": "R2", "ip": "10.0.0.2", "priority": 150, "uptime_hrs": 360},
        {"router": "R3", "ip": "10.0.0.3", "priority": 150, "uptime_hrs": 1440},
        {"router": "R4", "ip": "10.0.0.4", "priority": 50,  "uptime_hrs": 2160},
    ]

    print("\n  RP Candidate Routers:")
    print("  " + "-" * 58)
    print(f"  {'Router':<10} {'IP':<15} {'Priority':<12} {'Uptime (hrs)':<14}")
    print("  " + "-" * 58)
    for c in rp_candidates:
        print(f"  {c['router']:<10} {c['ip']:<15} {c['priority']:<12} "
              f"{c['uptime_hrs']:<14}")

    # Election: highest priority, then highest IP as tiebreaker
    # Sort by (-priority, -ip_as_int)
    def ip_to_int(ip):
        octets = list(map(int, ip.split(".")))
        return sum(o << (8 * (3 - i)) for i, o in enumerate(octets))

    elected = sorted(rp_candidates,
                     key=lambda c: (-c["priority"], -ip_to_int(c["ip"])))[0]

    print(f"\n  BSR Election Result:")
    print(f"    Winner: {elected['router']} ({elected['ip']}) "
          f"-- priority {elected['priority']}")
    print(f"    Rule: Highest priority wins. Ties broken by highest IP.")
    all_at_max = [c for c in rp_candidates
                  if c["priority"] == elected["priority"]]
    if len(all_at_max) > 1:
        tied = ", ".join(c["router"] for c in all_at_max)
        print(f"    Tiebreaker applied: {tied} tied at priority "
              f"{elected['priority']}, {elected['router']} wins by IP")

    # Simulate shared tree construction from RP
    print(f"\n  Building Shared Tree from RP ({elected['router']}):")

    # Simulated group with receivers joining
    group = "239.100.1.1"
    join_events = [
        ("Recv-A", "R5", 0.0),
        ("Recv-B", "R6", 0.5),
        ("Recv-C", "R7", 1.2),
    ]

    # Simulated path from each receiver's DR to the RP
    paths_to_rp = {
        "R5": ["R5", "R2", elected["router"]],
        "R6": ["R6", "R1", elected["router"]],
        "R7": ["R7", "R4", "R1", elected["router"]],
    }

    tree_links = set()
    print(f"\n  Group: {group}")
    print("  " + "-" * 55)

    for recv, dr, join_time in join_events:
        path = paths_to_rp[dr]
        print(f"\n  t={join_time:.1f}s  {recv} triggers (*,G) Join from {dr}:")
        print(f"          Join path: {' -> '.join(path)}")
        for i in range(len(path) - 1):
            link = (path[i], path[i + 1])
            is_new = link not in tree_links
            tree_links.add(link)
            status = "NEW branch" if is_new else "existing branch"
            print(f"          {path[i]} -> {path[i+1]}: {status}")

    print(f"\n  Final Shared Tree Links ({len(tree_links)} active):")
    for a, b in sorted(tree_links):
        print(f"    {a} -> {b}")

    print(f"\n  [HFT] Static RP is preferred over BSR in production trading")
    print(f"  networks for determinism. BSR election adds convergence time")
    print(f"  during failures. Anycast RP + MSDP or PIM-SSM (no RP) is better.")
    print()


# =============================================================================
# DEMO 5: PIM-SSM Source-Specific Join Simulation
# =============================================================================

def demo_5_pim_ssm_join():
    """Simulate PIM-SSM (S,G) join for exchange feed subscription."""
    print("=" * 70)
    print("DEMO 5: PIM-SSM Source-Specific Join for Exchange Feeds")
    print("=" * 70)

    # Real-world exchange feed specifications (simplified)
    exchange_feeds = [
        {
            "exchange": "CME Globex",
            "feed": "Market Data Incremental",
            "source": "224.0.28.1",   # Simulated source IP
            "group": "232.1.1.1",
            "port": 14310,
        },
        {
            "exchange": "CME Globex",
            "feed": "Market Data Snapshot",
            "source": "224.0.28.2",
            "group": "232.1.1.2",
            "port": 15310,
        },
        {
            "exchange": "Nasdaq ITCH",
            "feed": "TotalView",
            "source": "198.51.100.10",
            "group": "232.2.2.1",
            "port": 26400,
        },
        {
            "exchange": "NYSE Arca",
            "feed": "XDP Integrated",
            "source": "203.0.113.50",
            "group": "232.3.3.1",
            "port": 11001,
        },
    ]

    print("\n  Exchange Feed Specifications:")
    print("  " + "-" * 72)
    print(f"  {'Exchange':<16} {'Feed':<24} {'Source':<16} "
          f"{'Group':<14} {'Port'}")
    print("  " + "-" * 72)
    for f in exchange_feeds:
        print(f"  {f['exchange']:<16} {f['feed']:<24} {f['source']:<16} "
              f"{f['group']:<14} {f['port']}")

    # Simulate IGMPv3 join process
    print("\n  --- IGMPv3 / PIM-SSM Join Sequence ---")

    # Network path: Receiver -> DR (last-hop router) -> ... -> Source
    network_hops = {
        "232.1.1.1": ["FeedHandler", "SW-TOR", "R-AGG", "R-CORE", "R-EDGE", "ExchPort"],
        "232.1.1.2": ["FeedHandler", "SW-TOR", "R-AGG", "R-CORE", "R-EDGE", "ExchPort"],
        "232.2.2.1": ["FeedHandler", "SW-TOR", "R-AGG", "R-CORE2", "R-EDGE2", "NasdaqPort"],
        "232.3.3.1": ["FeedHandler", "SW-TOR", "R-AGG", "R-CORE", "R-EDGE3", "NYSEPort"],
    }

    for feed in exchange_feeds:
        grp = feed["group"]
        src = feed["source"]
        path = network_hops[grp]

        print(f"\n  [{feed['exchange']} - {feed['feed']}]")
        print(f"    IGMPv3 Report: JOIN ({src}, {grp}) INCLUDE mode")

        # Step 1: IGMPv3 from host to DR
        print(f"    Step 1: {path[0]} -> {path[1]} "
              f"[IGMPv3 Membership Report]")

        # Step 2: PIM (S,G) Join propagates toward source
        for i in range(1, len(path) - 1):
            print(f"    Step {i+1}: {path[i]} -> {path[i+1]} "
                  f"[PIM (S,G) Join]")

        # Step 3: Data flows back
        print(f"    Data path: {' -> '.join(reversed(path))}")

    # Compare SSM vs ASM
    print("\n  --- SSM vs ASM (Any-Source Multicast) Comparison ---")
    print("  " + "-" * 62)
    print(f"  {'Property':<28} {'ASM (PIM-SM)':<17} {'SSM (PIM-SSM)'}")
    print("  " + "-" * 62)
    comparisons = [
        ("IGMP Version",           "IGMPv2",         "IGMPv3"),
        ("Join State",             "(*,G)",          "(S,G)"),
        ("RP Required",            "Yes",            "No"),
        ("Shared Tree (RPT)",      "Yes (initial)",  "Never"),
        ("Source Validation",      "No",             "Built-in"),
        ("Address Range",          "224.0.0.0/4",    "232.0.0.0/8"),
        ("SPT Switchover Needed",  "Yes",            "No (always SPT)"),
        ("Register Messages",      "Yes",            "No"),
        ("Latency (initial join)", "Higher (via RP)", "Lower (direct)"),
        ("HFT Suitability",       "Acceptable",     "Preferred"),
    ]
    for prop, asm, ssm in comparisons:
        print(f"  {prop:<28} {asm:<17} {ssm}")

    print("\n  [HFT] PIM-SSM is the standard for exchange feed consumption.")
    print("  Feed handlers use IGMPv3 INCLUDE mode to subscribe to exact")
    print("  (source, group) channels. This eliminates RP dependency and")
    print("  provides the most deterministic, lowest-latency multicast tree.")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("  DAY 36: MULTICAST ROUTING - RPF, PIM, AND EXCHANGE FEED TOPOLOGY")
    print("=" * 70 + "\n")

    demo_1_rpf_check()
    demo_2_pim_dm_flood_prune()
    demo_3_rpt_vs_spt()
    demo_4_rp_election()
    demo_5_pim_ssm_join()

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. Multicast routing builds distribution TREES, not point-to-point
       paths. The destination is a group address with no topological
       location -- routers must track (S,G) or (*,G) state with outgoing
       interface lists per group.

    2. RPF (Reverse Path Forwarding) prevents loops by accepting multicast
       packets ONLY on the interface used to reach the source via unicast.
       A failed RPF check means duplicate or looped traffic -- critical
       to get right for feed handler reliability.

    3. PIM-DM (flood-and-prune) is wasteful for sparse networks. PIM-SM
       (explicit join with RP) is better but adds RP dependency. PIM-SSM
       (source-specific, no RP) is the gold standard for exchange feeds
       where source IPs are known.

    4. RPT-to-SPT switchover eliminates the RP from the data path. HFT
       networks set spt-threshold to 0 (immediate switchover) to minimize
       latency. The RPT is only used momentarily during initial join.

    5. PIM-SSM + IGMPv3 is the standard for HFT feed consumption:
       receivers JOIN (source_ip, group) directly, building an SPT with
       no RP, no Register messages, and built-in source validation.
       Exchanges publish feed specs as (source, group, port) tuples.

    6. Understanding multicast tree topology is essential for HFT network
       design: every hop adds latency, every unnecessary branch wastes
       bandwidth, and RPF misconfigurations cause silent feed loss.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 7761 — PIM Sparse Mode (PIM-SM): explicit join, shared tree,
#   Rendezvous Point, and the RPT-to-SPT switchover this lesson covers —
#   https://www.rfc-editor.org/rfc/rfc7761
# - RFC 3973 — PIM Dense Mode: the flood-and-prune model —
#   https://www.rfc-editor.org/rfc/rfc3973
# - RFC 4607 — Source-Specific Multicast (SSM): the (S,G) model that
#   drops the RP entirely, used for exchange feeds —
#   https://www.rfc-editor.org/rfc/rfc4607
# - RFC 3618 — MSDP: inter-domain source discovery between RPs —
#   https://www.rfc-editor.org/rfc/rfc3618
# =============================================================================
