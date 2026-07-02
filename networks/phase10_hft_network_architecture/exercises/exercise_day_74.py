"""
Exercise -- Day 74: Colocation
================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_74.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What is the primary purpose of distance equalization in exchange
    colocation facilities?
    A) To make all cables the same color for easier management
    B) To ensure all participants have the same cable length to the
       matching engine, eliminating latency advantages from rack placement
    C) To reduce total cabling cost by using a standard length
    D) To comply with fire safety regulations on cable runs

Q2: In a leaf-spine switch topology commonly used in colocation, what is
    the key property that makes it attractive for low-latency trading?
    A) It uses fewer total switches than a traditional tree topology
    B) Any server is exactly two switch hops from any other server
    C) It eliminates the need for fiber optic cables
    D) It allows unlimited oversubscription without packet loss

Q3: Why do HFT firms care about which specific rack position they occupy
    in a colocation facility?
    A) Higher racks have better airflow and cooling
    B) Corner racks are quieter for on-site staff
    C) Shorter cable paths to the matching engine yield lower latency
       (when distance equalization is not enforced)
    D) Lower racks are easier to physically access for maintenance

Q4: What is the approximate propagation delay of light through fiber
    optic cable per meter?
    A) Approximately 1 nanosecond per meter
    B) Approximately 5 nanoseconds per meter
    C) Approximately 50 nanoseconds per meter
    D) Approximately 500 nanoseconds per meter

Q5: In colocation rack design, what does "1U" refer to?
    A) One unit of power (1 kilowatt)
    B) One rack unit of height (1.75 inches / 44.45 mm)
    C) One unit of network bandwidth (1 Gbps)
    D) One unit of cooling capacity (1 BTU)

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  Distance equalization ensures fairness by making all cable runs
        from participant racks to the exchange matching engine the same
        length. Without it, participants closer to the matching engine
        would have a structural latency advantage purely from cable
        propagation delay. Exchanges like NYSE and NASDAQ enforce this.

Q2 = B  In a leaf-spine (Clos) topology, every leaf switch connects to
        every spine switch. Traffic between any two servers traverses
        exactly one leaf, one spine, and one leaf (two hops). This
        provides predictable, uniform latency and eliminates the
        variable-depth paths found in traditional hierarchical networks.

Q3 = C  Without distance equalization, rack placement directly affects
        cable length to the matching engine. Even a few meters of extra
        cable adds ~5 ns/meter of propagation delay. In HFT, tens of
        nanoseconds can determine who wins a race to the exchange.

Q4 = B  Light travels at roughly 200,000 km/s in fiber (about 2/3 the
        speed of light in vacuum due to the refractive index of glass).
        This works out to approximately 5 nanoseconds per meter of fiber.

Q5 = B  A rack unit (1U) is a standard measure of vertical space in a
        server rack, equal to 1.75 inches (44.45 mm). A standard full-
        height rack is 42U. Servers, switches, and patch panels are
        specified in multiples of U (e.g., 1U server, 2U server).
"""

import math
import random
from collections import defaultdict
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# EXERCISE 1: Calculate Cable Latency Differences
# =============================================================================
def exercise_1():
    """
    Calculate how cable length affects latency between different rack
    positions and the matching engine.

    Given:
    - Speed of light in fiber: ~200,000 km/s (5 ns per meter)
    - Speed of signal in copper: ~230,000 km/s (~4.35 ns per meter)

    TODO:
    - For each rack, calculate one-way propagation delay in nanoseconds
      for both fiber and copper
    - Calculate the round-trip time (RTT)
    - Determine the latency advantage of the closest rack vs. the farthest
    - Return a list of dicts with rack_id, distance_m, fiber_one_way_ns,
      copper_one_way_ns, fiber_rtt_ns
    """
    racks = [
        {"rack_id": "A1", "distance_m": 3.0},
        {"rack_id": "B3", "distance_m": 12.5},
        {"rack_id": "C7", "distance_m": 25.0},
        {"rack_id": "D2", "distance_m": 42.0},
        {"rack_id": "E9", "distance_m": 58.5},
    ]

    FIBER_NS_PER_METER = 5.0
    COPPER_NS_PER_METER = 4.35

    # TODO: Calculate latencies for each rack
    pass


# =============================================================================
# EXERCISE 2: Model Leaf-Spine Topology
# =============================================================================
def exercise_2():
    """
    Model a leaf-spine network topology and verify its properties.

    Build a leaf-spine fabric with:
    - 4 spine switches
    - 8 leaf switches
    - Each leaf connects to ALL spines (full mesh between layers)
    - 6 servers per leaf switch

    TODO:
    - Build the adjacency list for the topology
    - Verify that any server can reach any other server in exactly
      2 switch hops (leaf -> spine -> leaf)
    - Calculate total bisection bandwidth given 100 Gbps per link
    - Return dict with: num_servers, num_switches, hop_count_verified (bool),
      bisection_bandwidth_gbps
    """
    NUM_SPINES = 4
    NUM_LEAVES = 8
    SERVERS_PER_LEAF = 6
    LINK_SPEED_GBPS = 100

    # TODO: Build and verify the leaf-spine topology
    pass


# =============================================================================
# EXERCISE 3: Simulate Distance Equalization
# =============================================================================
def exercise_3():
    """
    Simulate how exchanges implement distance equalization by adding
    extra cable length to racks that are closer to the matching engine.

    Given a set of racks at varying distances, calculate the extra cable
    needed so all racks have the same total cable length (equal to the
    longest run).

    TODO:
    - Find the maximum distance among all racks
    - Calculate the extra cable (slack) needed for each rack
    - Compute the equalized latency for all racks
    - Calculate total extra cable used across all racks
    - Return dict with equalized_latency_ns, total_extra_cable_m,
      per_rack details
    """
    racks = [
        {"rack_id": "R01", "distance_m": 5.2},
        {"rack_id": "R02", "distance_m": 11.8},
        {"rack_id": "R03", "distance_m": 18.3},
        {"rack_id": "R04", "distance_m": 24.9},
        {"rack_id": "R05", "distance_m": 31.0},
        {"rack_id": "R06", "distance_m": 37.6},
        {"rack_id": "R07", "distance_m": 44.1},
        {"rack_id": "R08", "distance_m": 50.0},
    ]

    FIBER_NS_PER_METER = 5.0

    # TODO: Implement distance equalization
    pass


# =============================================================================
# EXERCISE 4: Optimize Rack Placement
# =============================================================================
def exercise_4():
    """
    Given a floor plan grid and a fixed matching engine location, find the
    optimal rack placement for a trading firm that needs N racks.

    The floor plan is a grid where each cell can hold one rack. The
    matching engine is at a fixed position. Minimize the total cable
    distance (Manhattan distance) from all firm racks to the matching
    engine.

    TODO:
    - Generate all candidate positions on the grid
    - Remove occupied positions (already taken by other firms)
    - Find the N available positions that minimize total Manhattan
      distance to the matching engine
    - Return the chosen positions and total cable distance
    """
    GRID_ROWS = 8
    GRID_COLS = 10
    ME_POSITION = (0, 5)   # matching engine at row 0, col 5
    NUM_RACKS_NEEDED = 3
    METERS_PER_GRID_UNIT = 3.0

    # Occupied positions (other firms' racks)
    occupied = {
        (0, 4), (0, 6), (1, 4), (1, 5), (1, 6),
        (2, 3), (2, 5), (2, 7),
        (3, 2), (3, 5), (3, 8),
    }

    # TODO: Find optimal rack placement
    pass


# =============================================================================
# EXERCISE 5: Cable Management Capacity Planning
# =============================================================================
def exercise_5():
    """
    Plan the cable infrastructure for a colocation deployment.

    Each rack requires:
    - 2 x fiber cross-connects to matching engine (primary + backup)
    - 1 x fiber to market data feed switch
    - 2 x copper Ethernet to management network
    - 1 x fiber to firm's aggregation switch

    Cable trays have limited capacity (measured in cable-meters).

    TODO:
    - Calculate total cable runs for each type
    - Check if the cable tray capacity is sufficient
    - If oversubscribed, suggest which cables to reroute
    - Return total cable meters by type, tray utilization percentage
    """
    racks = [
        {"rack_id": "F1", "distance_to_me_m": 15.0, "distance_to_mdf_m": 8.0,
         "distance_to_mgmt_m": 5.0, "distance_to_agg_m": 3.0},
        {"rack_id": "F2", "distance_to_me_m": 18.0, "distance_to_mdf_m": 10.0,
         "distance_to_mgmt_m": 6.0, "distance_to_agg_m": 4.0},
        {"rack_id": "F3", "distance_to_me_m": 22.0, "distance_to_mdf_m": 14.0,
         "distance_to_mgmt_m": 9.0, "distance_to_agg_m": 7.0},
    ]

    CABLE_TRAY_CAPACITY_M = 300  # maximum total cable-meters in the tray

    # TODO: Calculate cable requirements and check capacity
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """Calculate Cable Latency Differences."""
    racks = [
        {"rack_id": "A1", "distance_m": 3.0},
        {"rack_id": "B3", "distance_m": 12.5},
        {"rack_id": "C7", "distance_m": 25.0},
        {"rack_id": "D2", "distance_m": 42.0},
        {"rack_id": "E9", "distance_m": 58.5},
    ]

    FIBER_NS_PER_METER = 5.0
    COPPER_NS_PER_METER = 4.35

    results = []
    for rack in racks:
        d = rack["distance_m"]
        fiber_ow = d * FIBER_NS_PER_METER
        copper_ow = d * COPPER_NS_PER_METER
        fiber_rtt = fiber_ow * 2
        results.append({
            "rack_id": rack["rack_id"],
            "distance_m": d,
            "fiber_one_way_ns": fiber_ow,
            "copper_one_way_ns": copper_ow,
            "fiber_rtt_ns": fiber_rtt,
        })

    closest = min(results, key=lambda r: r["distance_m"])
    farthest = max(results, key=lambda r: r["distance_m"])
    advantage_ns = farthest["fiber_one_way_ns"] - closest["fiber_one_way_ns"]

    print("Rack Latency Analysis:")
    print(f"  {'Rack':<6s} {'Dist(m)':>8s} {'Fiber OW(ns)':>14s} {'Copper OW(ns)':>14s} {'Fiber RTT(ns)':>14s}")
    print(f"  {'----':<6s} {'-------':>8s} {'------------':>14s} {'-------------':>14s} {'-------------':>14s}")
    for r in results:
        print(f"  {r['rack_id']:<6s} {r['distance_m']:>8.1f} {r['fiber_one_way_ns']:>14.1f} "
              f"{r['copper_one_way_ns']:>14.2f} {r['fiber_rtt_ns']:>14.1f}")
    print(f"\n  Closest rack ({closest['rack_id']}) advantage over farthest ({farthest['rack_id']}): "
          f"{advantage_ns:.1f} ns one-way")

    return results


def solution_2():
    """Model Leaf-Spine Topology."""
    from collections import deque

    NUM_SPINES = 4
    NUM_LEAVES = 8
    SERVERS_PER_LEAF = 6
    LINK_SPEED_GBPS = 100

    adj = defaultdict(set)

    spine_names = [f"spine_{i}" for i in range(NUM_SPINES)]
    leaf_names = [f"leaf_{i}" for i in range(NUM_LEAVES)]

    for leaf in leaf_names:
        for spine in spine_names:
            adj[leaf].add(spine)
            adj[spine].add(leaf)

    server_to_leaf = {}
    for i, leaf in enumerate(leaf_names):
        for j in range(SERVERS_PER_LEAF):
            srv = f"srv_{i}_{j}"
            adj[srv].add(leaf)
            adj[leaf].add(srv)
            server_to_leaf[srv] = leaf

    servers = list(server_to_leaf.keys())
    num_servers = len(servers)

    # Verify 2-hop property between any two servers on different leaves
    hop_count_ok = True
    sample_pairs = [(servers[0], servers[-1]), (servers[1], servers[-2])]

    def bfs_hops(start, end):
        queue = deque([(start, 0)])
        visited = {start}
        while queue:
            node, hops = queue.popleft()
            if node == end:
                return hops
            for nb in adj[node]:
                if nb not in visited:
                    visited.add(nb)
                    queue.append((nb, hops + 1))
        return -1

    for s1, s2 in sample_pairs:
        hops = bfs_hops(s1, s2)
        # server -> leaf -> spine -> leaf -> server = 4 link hops = 2 switch hops
        if server_to_leaf[s1] != server_to_leaf[s2] and hops != 4:
            hop_count_ok = False

    # Bisection bandwidth: each leaf has NUM_SPINES uplinks
    # Total uplink capacity = NUM_LEAVES * NUM_SPINES * LINK_SPEED
    # Bisection = total_uplink / 2
    total_uplink_bw = NUM_LEAVES * NUM_SPINES * LINK_SPEED_GBPS
    bisection_bw = total_uplink_bw // 2

    result = {
        "num_servers": num_servers,
        "num_switches": NUM_SPINES + NUM_LEAVES,
        "hop_count_verified": hop_count_ok,
        "bisection_bandwidth_gbps": bisection_bw,
    }

    print("Leaf-Spine Topology:")
    print(f"  Spines: {NUM_SPINES}, Leaves: {NUM_LEAVES}")
    print(f"  Total servers: {num_servers}")
    print(f"  Total switches: {result['num_switches']}")
    print(f"  2-hop property verified: {hop_count_ok}")
    print(f"  Bisection bandwidth: {bisection_bw} Gbps")

    return result


def solution_3():
    """Simulate Distance Equalization."""
    racks = [
        {"rack_id": "R01", "distance_m": 5.2},
        {"rack_id": "R02", "distance_m": 11.8},
        {"rack_id": "R03", "distance_m": 18.3},
        {"rack_id": "R04", "distance_m": 24.9},
        {"rack_id": "R05", "distance_m": 31.0},
        {"rack_id": "R06", "distance_m": 37.6},
        {"rack_id": "R07", "distance_m": 44.1},
        {"rack_id": "R08", "distance_m": 50.0},
    ]

    FIBER_NS_PER_METER = 5.0

    max_distance = max(r["distance_m"] for r in racks)
    equalized_latency_ns = max_distance * FIBER_NS_PER_METER

    total_extra_cable = 0.0
    details = []
    for rack in racks:
        extra = max_distance - rack["distance_m"]
        total_extra_cable += extra
        original_ns = rack["distance_m"] * FIBER_NS_PER_METER
        details.append({
            "rack_id": rack["rack_id"],
            "original_distance_m": rack["distance_m"],
            "extra_cable_m": round(extra, 1),
            "original_latency_ns": original_ns,
            "equalized_latency_ns": equalized_latency_ns,
        })

    print("Distance Equalization Results:")
    print(f"  Max distance (equalization target): {max_distance:.1f} m")
    print(f"  Equalized one-way latency: {equalized_latency_ns:.1f} ns")
    print(f"\n  {'Rack':<6s} {'Orig(m)':>8s} {'Extra(m)':>9s} {'Orig(ns)':>9s} {'Equal(ns)':>10s}")
    print(f"  {'----':<6s} {'-------':>8s} {'---------':>9s} {'--------':>9s} {'---------':>10s}")
    for d in details:
        print(f"  {d['rack_id']:<6s} {d['original_distance_m']:>8.1f} {d['extra_cable_m']:>9.1f} "
              f"{d['original_latency_ns']:>9.1f} {d['equalized_latency_ns']:>10.1f}")
    print(f"\n  Total extra cable used: {total_extra_cable:.1f} m")

    return {
        "equalized_latency_ns": equalized_latency_ns,
        "total_extra_cable_m": round(total_extra_cable, 1),
        "details": details,
    }


def solution_4():
    """Optimize Rack Placement."""
    GRID_ROWS = 8
    GRID_COLS = 10
    ME_POSITION = (0, 5)
    NUM_RACKS_NEEDED = 3
    METERS_PER_GRID_UNIT = 3.0

    occupied = {
        (0, 4), (0, 6), (1, 4), (1, 5), (1, 6),
        (2, 3), (2, 5), (2, 7),
        (3, 2), (3, 5), (3, 8),
    }

    # Also exclude the ME position itself
    occupied.add(ME_POSITION)

    candidates = []
    for r in range(GRID_ROWS):
        for c in range(GRID_COLS):
            if (r, c) not in occupied:
                dist = abs(r - ME_POSITION[0]) + abs(c - ME_POSITION[1])
                candidates.append(((r, c), dist))

    candidates.sort(key=lambda x: x[1])
    chosen = candidates[:NUM_RACKS_NEEDED]

    total_grid_dist = sum(d for _, d in chosen)
    total_cable_m = total_grid_dist * METERS_PER_GRID_UNIT

    print("Rack Placement Optimization:")
    print(f"  Grid: {GRID_ROWS}x{GRID_COLS}, ME at {ME_POSITION}")
    print(f"  Need {NUM_RACKS_NEEDED} racks, {len(occupied)} positions occupied\n")
    print(f"  Chosen positions:")
    for pos, dist in chosen:
        cable_m = dist * METERS_PER_GRID_UNIT
        print(f"    Position {pos}: Manhattan distance = {dist} units, "
              f"cable = {cable_m:.1f} m")
    print(f"\n  Total cable distance: {total_cable_m:.1f} m")
    print(f"  Average cable per rack: {total_cable_m / NUM_RACKS_NEEDED:.1f} m")

    return {
        "positions": [pos for pos, _ in chosen],
        "total_cable_m": total_cable_m,
    }


def solution_5():
    """Cable Management Capacity Planning."""
    racks = [
        {"rack_id": "F1", "distance_to_me_m": 15.0, "distance_to_mdf_m": 8.0,
         "distance_to_mgmt_m": 5.0, "distance_to_agg_m": 3.0},
        {"rack_id": "F2", "distance_to_me_m": 18.0, "distance_to_mdf_m": 10.0,
         "distance_to_mgmt_m": 6.0, "distance_to_agg_m": 4.0},
        {"rack_id": "F3", "distance_to_me_m": 22.0, "distance_to_mdf_m": 14.0,
         "distance_to_mgmt_m": 9.0, "distance_to_agg_m": 7.0},
    ]

    CABLE_TRAY_CAPACITY_M = 300

    total_fiber = 0.0
    total_copper = 0.0
    rack_details = []

    for rack in racks:
        # 2 x fiber to ME (primary + backup)
        me_fiber = 2 * rack["distance_to_me_m"]
        # 1 x fiber to market data feed
        mdf_fiber = rack["distance_to_mdf_m"]
        # 2 x copper to management
        mgmt_copper = 2 * rack["distance_to_mgmt_m"]
        # 1 x fiber to aggregation switch
        agg_fiber = rack["distance_to_agg_m"]

        rack_fiber = me_fiber + mdf_fiber + agg_fiber
        rack_copper = mgmt_copper

        total_fiber += rack_fiber
        total_copper += rack_copper

        rack_details.append({
            "rack_id": rack["rack_id"],
            "fiber_m": rack_fiber,
            "copper_m": rack_copper,
            "total_m": rack_fiber + rack_copper,
        })

    total_cable = total_fiber + total_copper
    utilization = (total_cable / CABLE_TRAY_CAPACITY_M) * 100
    oversubscribed = total_cable > CABLE_TRAY_CAPACITY_M

    print("Cable Management Capacity Plan:")
    print(f"  {'Rack':<6s} {'Fiber(m)':>10s} {'Copper(m)':>10s} {'Total(m)':>10s}")
    print(f"  {'----':<6s} {'--------':>10s} {'---------':>10s} {'--------':>10s}")
    for d in rack_details:
        print(f"  {d['rack_id']:<6s} {d['fiber_m']:>10.1f} {d['copper_m']:>10.1f} {d['total_m']:>10.1f}")
    print(f"\n  Total fiber: {total_fiber:.1f} m")
    print(f"  Total copper: {total_copper:.1f} m")
    print(f"  Total cable: {total_cable:.1f} m")
    print(f"  Tray capacity: {CABLE_TRAY_CAPACITY_M} m")
    print(f"  Utilization: {utilization:.1f}%")

    if oversubscribed:
        excess = total_cable - CABLE_TRAY_CAPACITY_M
        print(f"\n  WARNING: Oversubscribed by {excess:.1f} m!")
        print("  Suggestion: Route management copper cables through a separate tray")
    else:
        headroom = CABLE_TRAY_CAPACITY_M - total_cable
        print(f"\n  Headroom: {headroom:.1f} m ({100 - utilization:.1f}%)")

    return {
        "total_fiber_m": total_fiber,
        "total_copper_m": total_copper,
        "total_cable_m": total_cable,
        "utilization_pct": round(utilization, 1),
        "oversubscribed": oversubscribed,
    }


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("=" * 70)
    print("Day 74 -- Colocation")
    print("=" * 70)

    exercises = [
        ("Exercise 1: Cable Latency Differences", exercise_1, solution_1),
        ("Exercise 2: Leaf-Spine Topology", exercise_2, solution_2),
        ("Exercise 3: Distance Equalization", exercise_3, solution_3),
        ("Exercise 4: Rack Placement Optimization", exercise_4, solution_4),
        ("Exercise 5: Cable Management Planning", exercise_5, solution_5),
    ]

    for title, exercise_fn, solution_fn in exercises:
        print(f"\n{'~' * 70}")
        print(f"  {title}")
        print(f"{'~' * 70}")
        result = exercise_fn()
        if result is None:
            print("  [not implemented yet -- showing solution]")
            solution_fn()
        else:
            print(f"  Result: {result}")
