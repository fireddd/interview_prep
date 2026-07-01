"""
Exercise Day 11: Spanning Tree Protocol (STP/RSTP)
====================================================

Computer Networks for HFT -- Phase 2 Ethernet Switching

Topics: STP bridge elections, port roles, convergence timing, BPDU processing,
        RSTP improvements, and why HFT firms avoid STP entirely.

Quiz Questions:

    1. Why are Layer 2 loops catastrophic in Ethernet networks?
       (a) They cause IP TTL to expire and generate ICMP errors
       (b) Ethernet frames have no TTL, so loops create broadcast storms
           that consume all bandwidth and crash switches
       (c) They trigger ARP cache poisoning on all hosts
       (d) They cause VLAN ID collisions across trunk ports

    2. How is the STP root bridge elected?
       (a) The switch with the highest MAC address becomes root
       (b) The switch with the most ports becomes root
       (c) The switch with the lowest Bridge ID (priority + MAC) wins
       (d) An administrator must manually designate the root bridge

    3. Which STP port roles exist on a non-root switch?
       (a) Root Port, Designated Port, Blocked Port
       (b) Upstream Port, Downstream Port, Standby Port
       (c) Primary Port, Secondary Port, Disabled Port
       (d) Forward Port, Listen Port, Learn Port

    4. What is the default STP convergence time?
       (a) 10 seconds (max_age only)
       (b) 30 seconds (2 * forward_delay)
       (c) 50 seconds (max_age 20s + 2 * forward_delay 15s)
       (d) 90 seconds (3 * max_age)

    5. Why do HFT firms avoid using STP in their network designs?
       (a) STP is too expensive to license for high-frequency use
       (b) STP convergence (30-50s) is unacceptable; firms use MLAG/VPC
           or L3-only (ECMP) designs for sub-second failover
       (c) STP cannot operate on 10Gbps or faster links
       (d) STP requires special hardware that adds latency to frames

    Answers: 1-b, 2-c, 3-a, 4-c, 5-b
"""

import struct
import heapq
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# Helpers
# =============================================================================

def _mac_to_bytes(mac: str) -> bytes:
    return bytes(int(b, 16) for b in mac.split(":"))

def _bytes_to_mac(b: bytes) -> str:
    return ":".join(f"{x:02X}" for x in b)

def _bid_int(bid: bytes) -> int:
    return int.from_bytes(bid, "big")


# =============================================================================
# Exercise 1: Build Bridge ID and Root Election
# =============================================================================

def exercise_1_build_bridge_id(priority: int, mac: str) -> bytes:
    """
    Construct an 8-byte STP Bridge ID.
    Bridge ID = priority (2 bytes big-endian) + MAC (6 bytes).
    Priority must be a multiple of 4096.
    """
    pass

def exercise_1_compare_bridge_ids(bid_a: bytes, bid_b: bytes) -> str:
    """Compare two Bridge IDs. Return "A", "B", or "TIE" (lowest wins)."""
    pass


# =============================================================================
# Exercise 2: Calculate STP Port Cost
# =============================================================================

def exercise_2_stp_port_cost(speed_mbps: int) -> int:
    """
    Return IEEE 802.1D STP cost for a link speed.
    10Mbps=100, 100Mbps=19, 1Gbps=4, 10Gbps=2. Return -1 if unsupported.
    """
    pass


# =============================================================================
# Exercise 3: Determine Port Roles in a Topology
# =============================================================================

def exercise_3_determine_port_roles(switches: dict, links: list) -> dict:
    """
    Given switches {name: bridge_id} and links [(sw_a, port_a, sw_b, port_b, cost)],
    find root bridge and assign port roles: "Root", "Designated", or "Blocked".
    Returns {"root_bridge": str, "port_roles": {(switch, port): role}}.
    """
    pass


# =============================================================================
# Exercise 4: Calculate STP/RSTP Convergence Time
# =============================================================================

def exercise_4_convergence_time(max_age: int = 20, forward_delay: int = 15,
                                rstp: bool = False) -> dict:
    """
    STP: max_age + 2*forward_delay (default 50s). RSTP: ~3s typical.
    Returns {"convergence_time": float, "is_rstp": bool,
             "meets_hft_requirement": bool (< 1s)}.
    """
    pass


# =============================================================================
# Exercise 5: Simulate BPDU Processing
# =============================================================================

def exercise_5_process_bpdus(own_bridge_id: bytes, bpdus: list) -> dict:
    """
    Process received BPDUs (each: root_bridge_id, path_cost, sender_bridge_id).
    Determine if this switch is root (own ID lowest). Find best BPDU by:
    lowest root_bridge_id, then lowest path_cost, then lowest sender_bridge_id.
    Returns {"is_root": bool, "best_root_id": bytes,
             "root_port_cost": int, "designated_bridge": bytes}.
    """
    pass


# =============================================================================
# Solution 1
# =============================================================================

# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
def solution_1_build_bridge_id(priority: int, mac: str) -> bytes:
    return struct.pack("!H", priority) + _mac_to_bytes(mac)

def solution_1_compare_bridge_ids(bid_a: bytes, bid_b: bytes) -> str:
    a, b = _bid_int(bid_a), _bid_int(bid_b)
    return "A" if a < b else ("B" if b < a else "TIE")


# =============================================================================
# Solution 2
# =============================================================================

def solution_2_stp_port_cost(speed_mbps: int) -> int:
    return {10: 100, 100: 19, 1000: 4, 10000: 2}.get(speed_mbps, -1)


# =============================================================================
# Solution 3
# =============================================================================

def solution_3_determine_port_roles(switches: dict, links: list) -> dict:
    root = min(switches, key=lambda s: _bid_int(switches[s]))

    # Build adjacency list
    adj = {s: [] for s in switches}
    for sa, pa, sb, pb, c in links:
        adj[sa].append((sb, pa, pb, c))
        adj[sb].append((sa, pb, pa, c))

    # Dijkstra from root to find shortest path cost and root port per switch
    dist = {s: float("inf") for s in switches}
    dist[root] = 0
    root_port_of = {}
    visited = set()
    heap = [(0, root, None)]  # (cost, switch, arriving_port_on_switch)

    while heap:
        d, sw, arr_port = heapq.heappop(heap)
        if sw in visited:
            continue
        visited.add(sw)
        dist[sw] = d
        if arr_port is not None:
            root_port_of[sw] = arr_port
        for nbr, my_port, nbr_port, cost in adj[sw]:
            nd = d + cost
            if nbr not in visited and nd < dist[nbr]:
                dist[nbr] = nd
                heapq.heappush(heap, (nd, nbr, nbr_port))

    # Assign roles per link
    port_roles = {}
    for sa, pa, sb, pb, cost in links:
        if sa == root:
            port_roles[(sa, pa)] = "Designated"
            port_roles[(sb, pb)] = "Root" if root_port_of.get(sb) == pb else "Blocked"
        elif sb == root:
            port_roles[(sb, pb)] = "Designated"
            port_roles[(sa, pa)] = "Root" if root_port_of.get(sa) == pa else "Blocked"
        else:
            # Closer to root (or lower BID on tie) gets Designated
            if dist[sa] < dist[sb] or (dist[sa] == dist[sb]
                    and _bid_int(switches[sa]) <= _bid_int(switches[sb])):
                dsw, dp, osw, op = sa, pa, sb, pb
            else:
                dsw, dp, osw, op = sb, pb, sa, pa
            port_roles[(dsw, dp)] = "Designated"
            port_roles[(osw, op)] = "Root" if root_port_of.get(osw) == op else "Blocked"

    return {"root_bridge": root, "port_roles": port_roles}


# =============================================================================
# Solution 4
# =============================================================================

def solution_4_convergence_time(max_age: int = 20, forward_delay: int = 15,
                                rstp: bool = False) -> dict:
    t = 3.0 if rstp else float(max_age + 2 * forward_delay)
    return {"convergence_time": t, "is_rstp": rstp, "meets_hft_requirement": t < 1.0}


# =============================================================================
# Solution 5
# =============================================================================

def solution_5_process_bpdus(own_bridge_id: bytes, bpdus: list) -> dict:
    own_val = _bid_int(own_bridge_id)
    all_ids = {own_val}
    for b in bpdus:
        all_ids.add(_bid_int(b["root_bridge_id"]))
        all_ids.add(_bid_int(b["sender_bridge_id"]))

    is_root = own_val == min(all_ids)

    if is_root or not bpdus:
        return {"is_root": True, "best_root_id": own_bridge_id,
                "root_port_cost": 0, "designated_bridge": own_bridge_id}

    best = min(bpdus, key=lambda b: (
        _bid_int(b["root_bridge_id"]), b["path_cost"],
        _bid_int(b["sender_bridge_id"])))
    return {"is_root": False, "best_root_id": best["root_bridge_id"],
            "root_port_cost": best["path_cost"],
            "designated_bridge": best["sender_bridge_id"]}


# =============================================================================
# Main: Test All Solutions
# =============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 11 Solutions: Spanning Tree Protocol")
    print("=" * 60)

    # --- Solution 1: Bridge ID ---
    print("\n--- Solution 1: Bridge ID Construction and Comparison ---")
    bid1 = solution_1_build_bridge_id(32768, "AA:BB:CC:DD:EE:01")
    bid2 = solution_1_build_bridge_id(32768, "AA:BB:CC:DD:EE:02")
    bid3 = solution_1_build_bridge_id(4096, "FF:FF:FF:FF:FF:FF")
    assert len(bid1) == 8 and len(bid2) == 8
    print(f"  SW1 BID: {bid1.hex()}  SW2 BID: {bid2.hex()}  SW3 BID: {bid3.hex()}")

    assert solution_1_compare_bridge_ids(bid1, bid2) == "A"
    print(f"  SW1 vs SW2: {solution_1_compare_bridge_ids(bid1, bid2)} (lower MAC wins)")
    assert solution_1_compare_bridge_ids(bid3, bid1) == "A"
    print(f"  SW3 vs SW1: {solution_1_compare_bridge_ids(bid3, bid1)} (lower priority wins)")
    assert solution_1_compare_bridge_ids(bid1, bid1) == "TIE"
    print(f"  SW1 vs SW1: {solution_1_compare_bridge_ids(bid1, bid1)}")

    # --- Solution 2: Port Cost ---
    print("\n--- Solution 2: STP Port Cost ---")
    assert solution_2_stp_port_cost(10) == 100
    assert solution_2_stp_port_cost(100) == 19
    assert solution_2_stp_port_cost(1000) == 4
    assert solution_2_stp_port_cost(10000) == 2
    assert solution_2_stp_port_cost(400) == -1
    for s in [10, 100, 1000, 10000, 40000]:
        c = solution_2_stp_port_cost(s)
        print(f"  {s:>5} Mbps -> cost {c if c != -1 else 'unsupported'}")

    # --- Solution 3: Port Roles ---
    print("\n--- Solution 3: Port Role Determination ---")
    sw = {
        "SW1": solution_1_build_bridge_id(4096,  "00:00:00:00:00:01"),
        "SW2": solution_1_build_bridge_id(32768, "00:00:00:00:00:02"),
        "SW3": solution_1_build_bridge_id(32768, "00:00:00:00:00:03"),
    }
    lnk = [("SW1","e0","SW2","e0",4), ("SW1","e1","SW3","e0",4),
           ("SW2","e1","SW3","e1",19)]
    roles = solution_3_determine_port_roles(sw, lnk)
    print(f"  Root bridge: {roles['root_bridge']}")
    assert roles["root_bridge"] == "SW1"
    for (s, p), r in sorted(roles["port_roles"].items()):
        print(f"  {s}.{p}: {r}")
    assert roles["port_roles"][("SW1","e0")] == "Designated"
    assert roles["port_roles"][("SW1","e1")] == "Designated"
    assert roles["port_roles"][("SW2","e0")] == "Root"
    assert roles["port_roles"][("SW3","e0")] == "Root"
    assert roles["port_roles"][("SW2","e1")] == "Designated"
    assert roles["port_roles"][("SW3","e1")] == "Blocked"

    # --- Solution 4: Convergence ---
    print("\n--- Solution 4: STP/RSTP Convergence Time ---")
    stp = solution_4_convergence_time()
    assert stp["convergence_time"] == 50.0 and not stp["meets_hft_requirement"]
    print(f"  STP default: {stp['convergence_time']}s (HFT-ready: {stp['meets_hft_requirement']})")
    rstp = solution_4_convergence_time(rstp=True)
    assert rstp["convergence_time"] == 3.0 and rstp["is_rstp"]
    print(f"  RSTP:        {rstp['convergence_time']}s (HFT-ready: {rstp['meets_hft_requirement']})")
    print("  --> Neither meets HFT <1s; use MLAG/VPC or L3 ECMP instead.")

    # --- Solution 5: BPDU Processing ---
    print("\n--- Solution 5: BPDU Processing ---")
    own = solution_1_build_bridge_id(32768, "00:00:00:00:00:05")
    rid = solution_1_build_bridge_id(4096,  "00:00:00:00:00:01")
    nbr = solution_1_build_bridge_id(32768, "00:00:00:00:00:02")
    bpdus = [
        {"root_bridge_id": rid, "path_cost": 4, "sender_bridge_id": nbr},
        {"root_bridge_id": rid, "path_cost": 23,
         "sender_bridge_id": solution_1_build_bridge_id(32768, "00:00:00:00:00:03")},
    ]
    res = solution_5_process_bpdus(own, bpdus)
    assert not res["is_root"] and res["best_root_id"] == rid
    assert res["root_port_cost"] == 4 and res["designated_bridge"] == nbr
    print(f"  Is root: {res['is_root']}  Best root: {res['best_root_id'].hex()}")
    print(f"  Root port cost: {res['root_port_cost']}  Designated: {res['designated_bridge'].hex()}")

    # Root switch test
    low = solution_1_build_bridge_id(4096, "00:00:00:00:00:01")
    hb = [{"root_bridge_id": solution_1_build_bridge_id(32768, "00:00:00:00:00:AA"),
           "path_cost": 0,
           "sender_bridge_id": solution_1_build_bridge_id(32768, "00:00:00:00:00:AA")}]
    rr = solution_5_process_bpdus(low, hb)
    assert rr["is_root"] and rr["root_port_cost"] == 0
    print(f"  Root switch: is_root={rr['is_root']}, cost={rr['root_port_cost']}")

    print("\n" + "=" * 60)
    print("All assertions passed.")
    print("=" * 60)
