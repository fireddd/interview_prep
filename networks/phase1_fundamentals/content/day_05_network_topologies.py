"""
Day 5: Network Topologies
=========================
Computer Networks for HFT -- Phase 1 Fundamentals

Topics Covered:
    1. Star Topology
    2. Ring Topology
    3. Mesh Topology (Full and Partial)
    4. Tree Topology (Hierarchical)
    5. Fat-Tree Topology (Clos Networks)
    6. Leaf-Spine Architecture
    7. Bisection Bandwidth Analysis
    8. Oversubscription Ratios

=============================================================================
SECTION 1: STAR TOPOLOGY
=============================================================================

All nodes connect to a single central switch/hub.

        +---+
        | A |
        +---+
          |
    +---+ | +---+
    | B |--+--| C |
    +---+ | +---+
          |
    +---+ | +---+
    | D |--+--| E |
    +---+   +---+
          |
       [SWITCH]

Properties:
    - Hop count: always 2 between any two hosts (host -> switch -> host)
    - Single point of failure: the central switch
    - Easy to add/remove nodes
    - Cable cost: N cables for N nodes
    - Used in: small office LANs, simple trading floor segments

HFT relevance:
    - Deterministic 2-hop latency is attractive but the central switch is a
      bottleneck and single point of failure -- unacceptable for prod systems.

=============================================================================
SECTION 2: RING TOPOLOGY
=============================================================================

Each node connects to exactly two neighbors, forming a closed loop.

    +---+     +---+     +---+
    | A |-----| B |-----| C |
    +---+     +---+     +---+
      |                   |
      |                   |
    +---+     +---+     +---+
    | F |-----| E |-----| D |
    +---+     +---+     +---+

Properties:
    - Hop count: worst case N/2 for N nodes
    - Dual-ring variants add redundancy (SONET/SDH, token ring)
    - Deterministic access in token ring (bounded worst-case latency)
    - Failure of one link breaks the ring (unless dual-ring)
    - Used in: legacy SONET fiber rings, some exchange interconnects

HFT relevance:
    - Token ring's bounded latency was historically attractive, but modern
      switched Ethernet has far lower latency. Fiber rings still used for
      WAN connectivity between data centers.

=============================================================================
SECTION 3: MESH TOPOLOGY
=============================================================================

Full mesh: every node connects to every other node.
Partial mesh: some nodes have direct connections, others route through hops.

Full Mesh (4 nodes -- 6 links):

    +---+----------+---+
    | A |          | B |
    +---+--+    +--+---+
      |     \  /     |
      |      \/      |
      |      /\      |
      |     /  \     |
    +---+--+    +--+---+
    | C |          | D |
    +---+----------+---+

Properties:
    - Links in full mesh: N*(N-1)/2
    - Hop count: always 1 in full mesh
    - Maximum redundancy: can survive (N-2) link failures per node
    - Very expensive to cable at scale
    - Used in: backbone interconnects, exchange cross-connects

HFT relevance:
    - Full mesh between a small number of core switches gives minimum latency
      and maximum fault tolerance. Common for connecting top-of-rack switches
      to spine layer.

=============================================================================
SECTION 4: TREE (HIERARCHICAL) TOPOLOGY
=============================================================================

Traditional 3-tier data center architecture:

                      [Core Switch]
                     /             \
              [Aggregation]   [Aggregation]
              /          \    /          \
        [Access]    [Access] [Access]   [Access]
        / | \        / | \    / | \      / | \
       H  H  H     H  H  H  H  H  H   H  H  H

Properties:
    - Hierarchical, easy to manage and scale by adding branches
    - Oversubscription increases toward the root (bottleneck)
    - Hop count varies: hosts under same access switch = 2 hops,
      across aggregation = 4 hops, across core = 6 hops
    - North-south traffic model (client -> server)

HFT relevance:
    - The traditional 3-tier model is POOR for HFT. East-west traffic
      (server-to-server within the DC) suffers from high hop counts and
      oversubscription at aggregation/core layers. This is why leaf-spine
      replaced it.

=============================================================================
SECTION 5: FAT-TREE TOPOLOGY (CLOS NETWORK)
=============================================================================

A folded Clos network that provides full bisection bandwidth.
Invented by Charles Leiserson (1985), based on Clos (1953).

k-ary fat-tree (k=4 example):

    Core Switches (k^2/4 = 4):
        [C0]  [C1]  [C2]  [C3]

    Pod 0:                        Pod 1:
    [Agg0] [Agg1]               [Agg2] [Agg3]
    [ToR0] [ToR1]               [ToR2] [ToR3]
     H H    H H                  H H    H H

    Each pod has k/2 aggregation and k/2 ToR (edge) switches.
    Each ToR connects to k/2 hosts and k/2 aggregation switches.
    Each aggregation switch connects to k/2 ToR and k/2 core switches.

Properties:
    - Full bisection bandwidth: any permutation traffic pattern is supported
      at line rate
    - All paths between any two hosts have exactly the same hop count
    - Uses cheap commodity switches (not expensive chassis switches)
    - Total hosts: k^3/4 (for k=48: 27,648 hosts)
    - Invented specifically to eliminate oversubscription

HFT relevance:
    - Fat-tree provides predictable, uniform latency between ANY two servers
      in the DC. This is critical when matching engines, market data handlers,
      and order routers must all communicate with minimal jitter.

=============================================================================
SECTION 6: LEAF-SPINE ARCHITECTURE
=============================================================================

Simplified 2-tier Clos network widely deployed in modern data centers.

    Spine Layer:  [S1]   [S2]   [S3]   [S4]
                   |\ \   /|\ \   /|\ \   /|
                   | \ \ / | \ \ / | \ \ / |
                   |  \ X  |  \ X  |  \ X  |
                   |  / \ \|  / \ \|  / \   |
                   | /   \ | /   \ | /   \  |
    Leaf Layer:  [L1]   [L2]   [L3]   [L4]   [L5]   [L6]
                  |:|    |:|    |:|    |:|    |:|    |:|
                 Hosts  Hosts  Hosts  Hosts  Hosts  Hosts

    Every leaf connects to EVERY spine. No leaf-to-leaf or spine-to-spine.

Properties:
    - Exactly 3 hops between any two hosts on different leaves
      (leaf -> spine -> leaf)
    - 1 hop for hosts on the same leaf
    - Predictable latency (no variable hop count like tree)
    - Easy to scale: add more spines for bandwidth, more leaves for ports
    - Non-blocking when spine_count >= leaf_uplink_count
    - ECMP (Equal-Cost Multi-Path) for load balancing across spines

HFT relevance:
    - PREDICTABLE LATENCY is everything. Leaf-spine guarantees the same
      number of hops regardless of source/destination.
    - Low oversubscription (often 1:1 or 2:1) means no congestion-induced
      tail latency spikes.
    - ECMP across spines means link failures degrade bandwidth gracefully,
      not connectivity.

=============================================================================
INTERVIEW Q&A
=============================================================================

Q1: Why do modern data centers use leaf-spine instead of 3-tier?
A1: 3-tier suffers from variable hop counts (2-6 hops) and oversubscription
    at aggregation/core, creating unpredictable latency. Leaf-spine gives a
    uniform 3-hop path between any two hosts on different leaves, supports
    east-west traffic patterns (server-to-server), and scales horizontally
    by adding spines (bandwidth) or leaves (ports). ECMP across spines
    provides built-in load balancing and fault tolerance.

Q2: What topology minimizes worst-case latency?
A2: Full mesh (1 hop always), but it does not scale beyond ~10-20 nodes due
    to O(N^2) link cost. For data centers, fat-tree/leaf-spine minimizes
    worst-case latency at scale by guaranteeing uniform hop counts and full
    bisection bandwidth using commodity switches.

Q3: What is bisection bandwidth and why does it matter for HFT?
A3: Bisection bandwidth is the minimum bandwidth across any cut that
    divides the network into two equal halves. Full bisection bandwidth
    means any half of the hosts can communicate with the other half at
    full line rate simultaneously. This matters for HFT because it
    guarantees no bandwidth bottleneck regardless of traffic pattern --
    critical when market data storms hit and every server needs data.

Q4: What is oversubscription and what ratio is acceptable for HFT?
A4: Oversubscription is the ratio of total access bandwidth to uplink
    bandwidth. A 3:1 ratio means only 1/3 of hosts can send at line rate
    simultaneously to the rest of the network. For HFT, 1:1 (non-blocking)
    is ideal. 2:1 is sometimes acceptable. Anything above 3:1 risks
    tail latency spikes during market volatility.

Q5: How does ECMP work in a leaf-spine network?
A5: ECMP (Equal-Cost Multi-Path) distributes traffic across multiple
    equal-cost paths. In leaf-spine, every leaf has a path through every
    spine to any other leaf -- all paths are equal cost. The leaf switch
    hashes packet headers (src/dst IP, ports, protocol) to select a spine,
    distributing load. If a spine fails, traffic redistributes across
    remaining spines automatically.

Q6: How does a fat-tree differ from leaf-spine?
A6: Fat-tree is a 3-stage folded Clos (edge, aggregation, core) organized
    into pods. Leaf-spine is a simplified 2-stage Clos (leaf, spine). Both
    provide full bisection bandwidth. Leaf-spine is simpler to deploy and
    manage. Fat-tree scales to more hosts (k^3/4) but requires more
    complex routing (3 stages vs 2).

Q7: Explain the trade-off between redundancy and cost in mesh networks.
A7: Full mesh gives maximum redundancy (N-1 paths per node) but requires
    N*(N-1)/2 links -- O(N^2) cost. Partial mesh reduces cost by removing
    some links but creates variable hop counts and potential bottlenecks.
    The engineering challenge is finding the minimum set of links that
    meets latency and redundancy requirements.
"""

import collections
import itertools
import random


# ---------------------------------------------------------------------------
# Topology builders -- return adjacency lists as dict[str, list[str]]
# ---------------------------------------------------------------------------

def build_star(n_hosts: int) -> dict:
    """Build a star topology with n_hosts hosts connected to one switch."""
    adj = collections.defaultdict(list)
    switch = "SW"
    for i in range(n_hosts):
        host = f"H{i}"
        adj[switch].append(host)
        adj[host].append(switch)
    return dict(adj)


def build_ring(n_hosts: int) -> dict:
    """Build a ring topology connecting n_hosts in a loop."""
    adj = collections.defaultdict(list)
    nodes = [f"H{i}" for i in range(n_hosts)]
    for i in range(n_hosts):
        left = nodes[i]
        right = nodes[(i + 1) % n_hosts]
        adj[left].append(right)
        adj[right].append(left)
    return dict(adj)


def build_full_mesh(n_hosts: int) -> dict:
    """Build a full mesh topology -- every host connects to every other."""
    adj = collections.defaultdict(list)
    nodes = [f"H{i}" for i in range(n_hosts)]
    for a, b in itertools.combinations(nodes, 2):
        adj[a].append(b)
        adj[b].append(a)
    return dict(adj)


def build_tree(fanout: int = 2, depth: int = 3) -> dict:
    """
    Build a tree (hierarchical) topology.
    fanout: number of children per non-leaf node.
    depth: number of levels (1 = root only).
    """
    adj = collections.defaultdict(list)
    node_id = 0
    levels = [[f"N{node_id}"]]
    node_id += 1
    for _ in range(depth - 1):
        level = []
        for parent in levels[-1]:
            for _ in range(fanout):
                child = f"N{node_id}"
                node_id += 1
                adj[parent].append(child)
                adj[child].append(parent)
                level.append(child)
        levels.append(level)
    return dict(adj), levels


def build_leaf_spine(n_leaves: int, n_spines: int,
                     hosts_per_leaf: int = 2) -> dict:
    """
    Build a leaf-spine topology.
    Every leaf connects to every spine. Hosts attach to leaves.
    """
    adj = collections.defaultdict(list)
    leaves = [f"L{i}" for i in range(n_leaves)]
    spines = [f"S{i}" for i in range(n_spines)]

    # Leaf-spine full mesh
    for leaf in leaves:
        for spine in spines:
            adj[leaf].append(spine)
            adj[spine].append(leaf)

    # Hosts per leaf
    host_id = 0
    for leaf in leaves:
        for _ in range(hosts_per_leaf):
            host = f"H{host_id}"
            host_id += 1
            adj[leaf].append(host)
            adj[host].append(leaf)

    return dict(adj)


# ---------------------------------------------------------------------------
# BFS shortest path utility
# ---------------------------------------------------------------------------

def bfs_shortest_path(adj: dict, src: str, dst: str) -> list:
    """Return shortest path from src to dst using BFS."""
    if src == dst:
        return [src]
    visited = {src}
    queue = collections.deque([(src, [src])])
    while queue:
        node, path = queue.popleft()
        for neighbor in adj.get(node, []):
            if neighbor == dst:
                return path + [neighbor]
            if neighbor not in visited:
                visited.add(neighbor)
                queue.append((neighbor, path + [neighbor]))
    return []  # unreachable


def all_hop_counts(adj: dict) -> dict:
    """Compute hop counts between all pairs of nodes."""
    nodes = sorted(adj.keys())
    result = {}
    for src in nodes:
        for dst in nodes:
            if src < dst:
                path = bfs_shortest_path(adj, src, dst)
                result[(src, dst)] = len(path) - 1 if path else float("inf")
    return result


# ===================================================================
# DEMO 1: Topology Modeling and Hop Count Analysis
# ===================================================================

def demo_topology_hop_counts():
    print("=" * 60)
    print("DEMO 1: Topology Modeling and Hop Count Analysis")
    print("=" * 60)

    n = 6
    topologies = {
        "Star": build_star(n),
        "Ring": build_ring(n),
        "Full Mesh": build_full_mesh(n),
    }

    for name, adj in topologies.items():
        hops = all_hop_counts(adj)
        hop_values = list(hops.values())
        total_links = sum(len(v) for v in adj.values()) // 2

        print(f"\n--- {name} Topology ({n} hosts) ---")
        print(f"  Total links:     {total_links}")
        print(f"  Min hops:        {min(hop_values)}")
        print(f"  Max hops:        {max(hop_values)}")
        print(f"  Avg hops:        {sum(hop_values) / len(hop_values):.2f}")

        # Show adjacency list for small topologies
        if n <= 6:
            print(f"  Adjacency list:")
            for node in sorted(adj.keys()):
                print(f"    {node}: {sorted(adj[node])}")

    # Leaf-spine
    ls = build_leaf_spine(4, 2, hosts_per_leaf=2)
    hops = all_hop_counts(ls)
    # Filter to host-to-host pairs only
    host_hops = {k: v for k, v in hops.items()
                 if k[0].startswith("H") and k[1].startswith("H")}
    hop_values = list(host_hops.values())
    print(f"\n--- Leaf-Spine (4 leaves, 2 spines, 2 hosts/leaf) ---")
    print(f"  Host-to-host min hops: {min(hop_values)}")
    print(f"  Host-to-host max hops: {max(hop_values)}")
    print(f"  Host-to-host avg hops: {sum(hop_values) / len(hop_values):.2f}")
    print(f"  [Same-leaf hosts: 2 hops, cross-leaf hosts: 4 hops]")


# ===================================================================
# DEMO 2: Bisection Bandwidth Calculation
# ===================================================================

def demo_bisection_bandwidth():
    print("\n" + "=" * 60)
    print("DEMO 2: Bisection Bandwidth Calculation")
    print("=" * 60)

    link_bw = 10  # Gbps per link

    print(f"\nAssume each link is {link_bw} Gbps.\n")

    # Star: bisection cuts the single switch link bundle
    # Worst case: cut separates 1 host from the rest -- 1 link
    # Best bisection: N/2 hosts on each side -- N/2 links through switch
    n = 8
    star_bisection = (n // 2) * link_bw
    print(f"Star ({n} hosts):")
    print(f"  Each host has 1 link to central switch")
    print(f"  Bisection bandwidth = (N/2) * link_bw = {n // 2} * {link_bw}"
          f" = {star_bisection} Gbps")

    # Ring: bisection always cuts exactly 2 links
    ring_bisection = 2 * link_bw
    print(f"\nRing ({n} hosts):")
    print(f"  Any bisection cuts exactly 2 links")
    print(f"  Bisection bandwidth = 2 * {link_bw} = {ring_bisection} Gbps")
    print(f"  ** Very poor -- ring is a bandwidth bottleneck **")

    # Full mesh: bisection cuts (N/2)^2 links
    mesh_bisection = (n // 2) * (n // 2) * link_bw
    print(f"\nFull Mesh ({n} hosts):")
    print(f"  Bisection cuts (N/2)^2 links")
    print(f"  Bisection bandwidth = {(n // 2) ** 2} * {link_bw}"
          f" = {mesh_bisection} Gbps")

    # Fat-tree: full bisection bandwidth by design
    # k-ary fat-tree: total host bandwidth = k^3/4 * link_bw
    # Bisection bandwidth = (k^3/4)/2 * link_bw = k^3/8 * link_bw
    k = 4
    n_hosts_ft = k ** 3 // 4
    ft_bisection = n_hosts_ft * link_bw // 2
    print(f"\nFat-Tree (k={k}, {n_hosts_ft} hosts):")
    print(f"  Full bisection bandwidth by design")
    print(f"  Each host has {link_bw} Gbps, total host BW"
          f" = {n_hosts_ft * link_bw} Gbps")
    print(f"  Bisection BW = {ft_bisection} Gbps (half can talk to other"
          f" half at line rate)")

    # Leaf-spine
    n_leaves = 8
    n_spines = 4
    hosts_per_leaf = 4
    total_hosts = n_leaves * hosts_per_leaf
    # Each leaf has n_spines uplinks, hosts_per_leaf downlinks
    uplink_bw = n_spines * link_bw
    downlink_bw = hosts_per_leaf * link_bw
    oversub = downlink_bw / uplink_bw
    ls_bisection = (n_leaves // 2) * n_spines * link_bw
    print(f"\nLeaf-Spine ({n_leaves} leaves, {n_spines} spines,"
          f" {hosts_per_leaf} hosts/leaf = {total_hosts} hosts):")
    print(f"  Each leaf: {hosts_per_leaf} downlinks, {n_spines} uplinks")
    print(f"  Oversubscription per leaf: {hosts_per_leaf}:{n_spines}"
          f" = {oversub:.1f}:1")
    print(f"  Bisection BW = (N_leaves/2) * N_spines * link_bw"
          f" = {ls_bisection} Gbps")


# ===================================================================
# DEMO 3: Path Redundancy and Failover Simulation
# ===================================================================

def find_all_paths(adj: dict, src: str, dst: str,
                   max_depth: int = 10) -> list:
    """Find all simple paths from src to dst (up to max_depth)."""
    results = []
    stack = [(src, [src])]
    while stack:
        node, path = stack.pop()
        if len(path) > max_depth:
            continue
        if node == dst:
            results.append(path)
            continue
        for neighbor in adj.get(node, []):
            if neighbor not in path:
                stack.append((neighbor, path + [neighbor]))
    return results


def demo_path_redundancy():
    print("\n" + "=" * 60)
    print("DEMO 3: Path Redundancy and Failover Simulation")
    print("=" * 60)

    # Build leaf-spine: 4 leaves, 4 spines, 2 hosts per leaf
    adj = build_leaf_spine(4, 4, hosts_per_leaf=2)

    src, dst = "H0", "H5"  # H0 on L0, H5 on L2
    print(f"\nLeaf-Spine topology: 4 leaves, 4 spines, 2 hosts/leaf")
    print(f"Finding all paths from {src} to {dst}:")

    paths = find_all_paths(adj, src, dst, max_depth=6)
    paths.sort(key=len)
    for i, path in enumerate(paths):
        print(f"  Path {i + 1} ({len(path) - 1} hops): {' -> '.join(path)}")
    print(f"\nTotal distinct paths: {len(paths)}")
    print(f"  (One through each spine = 4 paths expected for cross-leaf)")

    # Simulate spine failure
    print(f"\n--- Simulating spine S0 failure ---")
    adj_failed = {}
    for node, neighbors in adj.items():
        adj_failed[node] = [n for n in neighbors if n != "S0"]
    if "S0" in adj_failed:
        del adj_failed["S0"]

    paths_after = find_all_paths(adj_failed, src, dst, max_depth=6)
    paths_after.sort(key=len)
    print(f"Paths from {src} to {dst} after S0 failure:")
    for i, path in enumerate(paths_after):
        print(f"  Path {i + 1} ({len(path) - 1} hops): {' -> '.join(path)}")
    print(f"Remaining paths: {len(paths_after)}"
          f" (was {len(paths)}, lost {len(paths) - len(paths_after)})")
    print(f"  -> Graceful degradation: lost bandwidth, not connectivity")

    # Simulate second spine failure
    print(f"\n--- Simulating spine S0 + S1 failure ---")
    adj_failed2 = {}
    for node, neighbors in adj.items():
        adj_failed2[node] = [n for n in neighbors
                             if n not in ("S0", "S1")]
    for s in ("S0", "S1"):
        if s in adj_failed2:
            del adj_failed2[s]

    paths_after2 = find_all_paths(adj_failed2, src, dst, max_depth=6)
    print(f"Remaining paths after 2 spine failures: {len(paths_after2)}")
    print(f"  -> Still reachable through remaining spines")


# ===================================================================
# DEMO 4: Leaf-Spine vs Traditional 3-Tier Comparison
# ===================================================================

def demo_leaf_spine_vs_3tier():
    print("\n" + "=" * 60)
    print("DEMO 4: Leaf-Spine vs Traditional 3-Tier Comparison")
    print("=" * 60)

    # Build a 3-tier tree: core -> 2 agg -> 4 access -> 8 hosts
    adj_tree = collections.defaultdict(list)
    # Core
    core = "CORE"
    aggs = ["AGG0", "AGG1"]
    for agg in aggs:
        adj_tree[core].append(agg)
        adj_tree[agg].append(core)

    # Aggregation to access
    access_switches = []
    for i, agg in enumerate(aggs):
        for j in range(2):
            acc = f"ACC{i * 2 + j}"
            access_switches.append(acc)
            adj_tree[agg].append(acc)
            adj_tree[acc].append(agg)

    # Access to hosts
    host_id = 0
    for acc in access_switches:
        for _ in range(2):
            h = f"H{host_id}"
            host_id += 1
            adj_tree[acc].append(h)
            adj_tree[h].append(acc)

    adj_tree = dict(adj_tree)

    # Build equivalent leaf-spine: 4 leaves, 2 spines, 2 hosts/leaf
    adj_ls = build_leaf_spine(4, 2, hosts_per_leaf=2)

    # Compare hop counts
    hosts = [f"H{i}" for i in range(8)]
    print(f"\nComparing 8 hosts across both topologies:\n")

    tree_hops = []
    ls_hops = []

    for i, h1 in enumerate(hosts):
        for h2 in hosts[i + 1:]:
            t_path = bfs_shortest_path(adj_tree, h1, h2)
            t_h = len(t_path) - 1 if t_path else -1
            tree_hops.append(t_h)

            l_path = bfs_shortest_path(adj_ls, h1, h2)
            l_h = len(l_path) - 1 if l_path else -1
            ls_hops.append(l_h)

    print(f"  {'Metric':<30} {'3-Tier':>10} {'Leaf-Spine':>12}")
    print(f"  {'-' * 30} {'-' * 10} {'-' * 12}")
    print(f"  {'Min host-to-host hops':<30} {min(tree_hops):>10}"
          f" {min(ls_hops):>12}")
    print(f"  {'Max host-to-host hops':<30} {max(tree_hops):>10}"
          f" {max(ls_hops):>12}")
    print(f"  {'Avg host-to-host hops':<30}"
          f" {sum(tree_hops) / len(tree_hops):>10.2f}"
          f" {sum(ls_hops) / len(ls_hops):>12.2f}")

    # Unique hop counts (variance)
    tree_unique = sorted(set(tree_hops))
    ls_unique = sorted(set(ls_hops))
    print(f"  {'Distinct hop counts':<30} {str(tree_unique):>10}"
          f" {str(ls_unique):>12}")

    print(f"\n  Key insight: 3-tier has VARIABLE hop counts ({tree_unique})")
    print(f"  while leaf-spine has at most 2 distinct values ({ls_unique}).")
    print(f"  Variable hops -> variable latency -> jitter in HFT systems.")

    # Count single points of failure
    print(f"\n  Single points of failure:")
    print(f"    3-Tier: Core switch failure disconnects entire network")
    print(f"    Leaf-Spine: No single switch failure disconnects any host")
    print(f"      (spine failure only reduces bandwidth)")


# ===================================================================
# DEMO 5: Oversubscription Ratio Calculator
# ===================================================================

def demo_oversubscription():
    print("\n" + "=" * 60)
    print("DEMO 5: Oversubscription Ratio Calculator")
    print("=" * 60)

    print("\nOversubscription = Total Downlink BW / Total Uplink BW")
    print("(per switch or per tier)\n")

    configs = [
        # (name, host_ports, host_speed, uplink_ports, uplink_speed)
        ("Budget ToR (48x1G + 4x10G)", 48, 1, 4, 10),
        ("Standard ToR (48x10G + 4x40G)", 48, 10, 4, 40),
        ("Low-oversub ToR (48x10G + 6x40G)", 48, 10, 6, 40),
        ("Non-blocking ToR (24x10G + 24x10G)", 24, 10, 24, 10),
        ("HFT-grade ToR (48x25G + 8x100G)", 48, 25, 8, 100),
    ]

    print(f"  {'Configuration':<40} {'Down BW':>8} {'Up BW':>8}"
          f" {'Ratio':>8}")
    print(f"  {'-' * 40} {'-' * 8} {'-' * 8} {'-' * 8}")

    for name, hp, hs, up, us in configs:
        down_bw = hp * hs
        up_bw = up * us
        ratio = down_bw / up_bw
        print(f"  {name:<40} {down_bw:>6}G {up_bw:>6}G {ratio:>7.1f}:1")

    print(f"\n  For HFT systems:")
    print(f"    1:1 (non-blocking) -- Ideal, no contention possible")
    print(f"    2:1              -- Acceptable for most HFT workloads")
    print(f"    3:1              -- Risk of tail latency under bursts")
    print(f"    >3:1             -- Unacceptable for latency-sensitive paths")

    # Leaf-spine system-wide oversubscription
    print(f"\n--- System-Wide Oversubscription in Leaf-Spine ---")
    n_leaves = 32
    n_spines = 8
    hosts_per_leaf = 48
    host_speed = 25  # Gbps
    uplink_speed = 100  # Gbps

    total_host_bw = n_leaves * hosts_per_leaf * host_speed
    total_spine_bw = n_leaves * n_spines * uplink_speed  # per direction
    leaf_ratio = (hosts_per_leaf * host_speed) / (n_spines * uplink_speed)

    print(f"  {n_leaves} leaves, {n_spines} spines")
    print(f"  {hosts_per_leaf} hosts/leaf @ {host_speed}G,"
          f" {n_spines} uplinks/leaf @ {uplink_speed}G")
    print(f"  Total host bandwidth:   {total_host_bw:,} Gbps")
    print(f"  Total uplink bandwidth: {total_spine_bw:,} Gbps")
    print(f"  Per-leaf oversubscription: {leaf_ratio:.1f}:1")


# ===================================================================
# Main
# ===================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 5: NETWORK TOPOLOGIES")
    print("=" * 60 + "\n")

    demo_topology_hop_counts()
    demo_bisection_bandwidth()
    demo_path_redundancy()
    demo_leaf_spine_vs_3tier()
    demo_oversubscription()

    print("\n" + "=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
1. LEAF-SPINE IS THE MODERN DC STANDARD: Uniform hop count (3 hops
   cross-leaf), horizontal scalability, no single point of failure.
   This is the topology you will find in every HFT data center.

2. BISECTION BANDWIDTH DETERMINES WORST-CASE THROUGHPUT: Fat-tree and
   leaf-spine provide full bisection bandwidth. Ring topology has
   terrible bisection bandwidth (only 2 links). Always analyze the
   bisection cut, not just individual link speeds.

3. OVERSUBSCRIPTION IS THE HIDDEN LATENCY KILLER: A 3:1 oversubscribed
   ToR switch means 2/3 of traffic may queue during bursts. For HFT,
   target 1:1 (non-blocking) or at most 2:1. Know how to calculate
   it: (host_ports * host_speed) / (uplink_ports * uplink_speed).

4. ECMP PROVIDES FAULT TOLERANCE AND LOAD BALANCING: In leaf-spine,
   traffic hashes across all spines. Losing a spine degrades bandwidth
   proportionally but never disconnects hosts. This is graceful
   degradation -- essential for trading systems that cannot tolerate
   failover delays.

5. FULL MESH IS OPTIMAL BUT DOES NOT SCALE: O(N^2) links give 1-hop
   latency and maximum redundancy. Used for small clusters (core
   switch interconnects), not for connecting hundreds of servers.
   Leaf-spine achieves nearly the same properties at scale.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Al-Fares, Loukissas & Vahdat (SIGCOMM 2008) — "A Scalable, Commodity
#   Data Center Network Architecture": the fat-tree/Clos design that
#   delivers full bisection bandwidth from commodity switches —
#   http://ccr.sigcomm.org/online/files/p63-alfares.pdf
# - CS 168 Textbook (Berkeley) — Datacenter Topology: fat-tree, Clos,
#   bisection bandwidth, and oversubscription ratios worked through —
#   https://textbook.cs168.io/datacenter/topology.html
# =============================================================================
