"""
Exercise Day 20: Routing Fundamentals
======================================

Computer Networks for HFT -- Phase 3 IP Routing

Quiz Questions:

    1. In a routing table with entries 10.0.0.0/8, 10.1.0.0/16, and
       10.1.2.0/24, which entry is selected for destination 10.1.2.5?
       (a) 10.0.0.0/8 because it was added first
       (b) 10.1.0.0/16 because it is the middle match
       (c) 10.1.2.0/24 because Longest Prefix Match selects it
       (d) All three are used for load balancing

    2. A router has two routes to 192.168.1.0/24: one via OSPF (AD 110)
       and one via BGP (AD 20). Which is installed?
       (a) OSPF because it is an interior protocol
       (b) BGP because lower administrative distance is preferred
       (c) Both are installed for redundancy
       (d) The one with the lower metric regardless of protocol

    3. What is the purpose of ECMP (Equal-Cost Multi-Path) routing?
       (a) To select the route with the lowest latency
       (b) To distribute traffic across multiple equal-cost paths
       (c) To provide automatic failover to a backup route
       (d) To encrypt traffic across multiple interfaces

    4. In HFT, why is deterministic routing preferred over adaptive
       routing for market data feeds?
       (a) Deterministic routing uses less bandwidth
       (b) It ensures consistent, predictable latency with minimal jitter
       (c) Adaptive routing cannot handle multicast traffic
       (d) Deterministic routing is required by exchange regulations

    5. A trading firm connects to exchanges via BGP. Which attribute is
       most commonly used to influence outbound path selection?
       (a) BGP Community
       (b) Local Preference
       (c) MED (Multi-Exit Discriminator)
       (d) Origin type

    Answers: 1-c, 2-b, 3-b, 4-b, 5-b
"""

import struct
import socket
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


QUIZ = [
    {
        "question": "Which entry matches destination 10.1.2.5 given 10.0.0.0/8, 10.1.0.0/16, 10.1.2.0/24?",
        "options": ["10.0.0.0/8 (added first)", "10.1.0.0/16 (middle)", "10.1.2.0/24 (LPM)", "All three (load balance)"],
        "answer": "c",
        "explanation": "Longest Prefix Match always selects the most specific (longest) matching prefix.",
    },
    {
        "question": "OSPF (AD 110) vs BGP (AD 20) route to the same prefix -- which is installed?",
        "options": ["OSPF (interior)", "BGP (lower AD)", "Both (redundancy)", "Lower metric wins"],
        "answer": "b",
        "explanation": "Administrative distance is compared first; BGP's AD of 20 beats OSPF's 110.",
    },
    {
        "question": "What is the purpose of ECMP routing?",
        "options": ["Select lowest latency", "Distribute across equal-cost paths", "Automatic failover", "Encrypt traffic"],
        "answer": "b",
        "explanation": "ECMP distributes flows across multiple next-hops that share the same lowest cost.",
    },
    {
        "question": "Why is deterministic routing preferred in HFT for market data?",
        "options": ["Less bandwidth", "Consistent latency, minimal jitter", "Adaptive can't multicast", "Exchange regulations"],
        "answer": "b",
        "explanation": "Deterministic paths eliminate jitter from route changes, critical for time-sensitive trading.",
    },
    {
        "question": "Which BGP attribute influences outbound path selection toward an exchange?",
        "options": ["Community", "Local Preference", "MED", "Origin type"],
        "answer": "b",
        "explanation": "Local Preference is the primary knob for outbound path selection within an AS.",
    },
]


# -- Helpers ------------------------------------------------------------------

def _ip_to_int(ip_str: str) -> int:
    return struct.unpack("!I", socket.inet_aton(ip_str))[0]

def _int_to_ip(ip_int: int) -> str:
    return socket.inet_ntoa(struct.pack("!I", ip_int))

def _prefix_mask(prefix_len: int) -> int:
    return (0xFFFFFFFF << (32 - prefix_len)) & 0xFFFFFFFF if prefix_len else 0


# =============================================================================
# Exercise 1: Longest Prefix Match (LPM) Lookup
# =============================================================================

def exercise_1_lpm_lookup(routing_table: list, destination_ip: str) -> dict | None:
    """Return best LPM match for destination_ip in routing_table.

    routing_table: list of (network_str, prefix_len, next_hop_str).
    Returns dict with "network" ("x.x.x.x/n"), "next_hop", "prefix_len"
    or None if no match. On ties, first entry wins.
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 2: Routing Table Class
# =============================================================================

class RoutingTable:
    """Routing table with add, delete, lookup (LPM + metric tiebreak)."""

    def __init__(self):
        """Initialize routes list."""
        # TODO
        pass

    def add_route(self, network: str, prefix_len: int, next_hop: str,
                  metric: int = 0) -> bool:
        """Add route. Mask host bits. Return False if duplicate (same net/pfx/nh)."""
        # TODO
        pass

    def delete_route(self, network: str, prefix_len: int, next_hop: str) -> bool:
        """Remove route. Return True if found and removed."""
        # TODO
        pass

    def lookup(self, destination_ip: str) -> dict | None:
        """LPM lookup; among equal prefix_len, prefer lowest metric.
        Returns dict with network (str), prefix_len, next_hop, metric."""
        # TODO
        pass

    def get_all_routes(self) -> list:
        """Return list of route dicts with string network addresses."""
        # TODO
        pass


# =============================================================================
# Exercise 3: Route Selection by Metric with Tiebreaking
# =============================================================================

def exercise_3_select_best_route(routes: list) -> dict:
    """Select best route: lowest admin_distance, then metric, then next_hop IP.

    routes: list of dicts with "next_hop", "admin_distance", "metric".
    Raises ValueError if empty.
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 4: ECMP Hashing
# =============================================================================

def exercise_4_ecmp_hash(src_ip: str, dst_ip: str, next_hops: list) -> str:
    """Deterministic ECMP: hash src^dst with mixing, pick next_hops[hash % n].

    Mixing: h = src_int ^ dst_int, then twice apply
      h = ((h >> 16) ^ h) * 0x45D9F3B  (all ops mod 2^32)
    then h = (h >> 16) ^ h. Index = h % len(next_hops).
    Raises ValueError if next_hops is empty.
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 5: Default Route Handling
# =============================================================================

def exercise_5_route_with_default(routing_table: list, destination_ip: str,
                                  default_gateway: str) -> dict:
    """LPM lookup with fallback to default_gateway (0.0.0.0/0).

    Returns dict with "network", "next_hop", "prefix_len", "is_default" (bool).
    """
    # TODO: Implement this function
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_lpm_lookup(routing_table, destination_ip):
    dst = _ip_to_int(destination_ip)
    best, best_pfx = None, -1
    for net_str, pfx, nh in routing_table:
        mask = _prefix_mask(pfx)
        if (dst & mask) == (_ip_to_int(net_str) & mask) and pfx > best_pfx:
            best_pfx = pfx
            best = {"network": f"{net_str}/{pfx}", "next_hop": nh, "prefix_len": pfx}
    return best


class SolutionRoutingTable:
    def __init__(self):
        self._routes = []

    def add_route(self, network, prefix_len, next_hop, metric=0):
        net_int = _ip_to_int(network) & _prefix_mask(prefix_len)
        for r in self._routes:
            if r["network"] == net_int and r["prefix_len"] == prefix_len and r["next_hop"] == next_hop:
                return False
        self._routes.append({"network": net_int, "prefix_len": prefix_len,
                             "next_hop": next_hop, "metric": metric})
        return True

    def delete_route(self, network, prefix_len, next_hop):
        net_int = _ip_to_int(network) & _prefix_mask(prefix_len)
        for i, r in enumerate(self._routes):
            if r["network"] == net_int and r["prefix_len"] == prefix_len and r["next_hop"] == next_hop:
                self._routes.pop(i)
                return True
        return False

    def lookup(self, destination_ip):
        dst = _ip_to_int(destination_ip)
        best = None
        for r in self._routes:
            mask = _prefix_mask(r["prefix_len"])
            if (dst & mask) != r["network"]:
                continue
            if best is None or r["prefix_len"] > best["prefix_len"] or (
                r["prefix_len"] == best["prefix_len"] and r["metric"] < best["metric"]
            ):
                best = r
        if best is None:
            return None
        return {"network": _int_to_ip(best["network"]), "prefix_len": best["prefix_len"],
                "next_hop": best["next_hop"], "metric": best["metric"]}

    def get_all_routes(self):
        return [{"network": _int_to_ip(r["network"]), "prefix_len": r["prefix_len"],
                 "next_hop": r["next_hop"], "metric": r["metric"]} for r in self._routes]


def solution_3_select_best_route(routes):
    if not routes:
        raise ValueError("routes must not be empty")
    return min(routes, key=lambda r: (r["admin_distance"], r["metric"], _ip_to_int(r["next_hop"])))


def solution_4_ecmp_hash(src_ip, dst_ip, next_hops):
    if not next_hops:
        raise ValueError("next_hops must not be empty")
    h = (_ip_to_int(src_ip) ^ _ip_to_int(dst_ip)) & 0xFFFFFFFF
    h = (((h >> 16) ^ h) * 0x45D9F3B) & 0xFFFFFFFF
    h = (((h >> 16) ^ h) * 0x45D9F3B) & 0xFFFFFFFF
    h = ((h >> 16) ^ h) & 0xFFFFFFFF
    return next_hops[h % len(next_hops)]


def solution_5_route_with_default(routing_table, destination_ip, default_gateway):
    result = solution_1_lpm_lookup(routing_table, destination_ip)
    if result is not None:
        result["is_default"] = False
        return result
    return {"network": "0.0.0.0/0", "next_hop": default_gateway,
            "prefix_len": 0, "is_default": True}


# =============================================================================
# Main -- Run and verify all solutions
# =============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 20 Solutions: Routing Fundamentals")
    print("=" * 60)

    # -- Solution 1: LPM --
    print("\n--- Solution 1: Longest Prefix Match ---")
    table = [("10.0.0.0", 8, "192.168.1.1"), ("10.1.0.0", 16, "192.168.1.2"),
             ("10.1.2.0", 24, "192.168.1.3"), ("172.16.0.0", 12, "192.168.1.4")]
    for ip in ["10.1.2.5", "10.1.3.1", "10.2.0.1", "172.16.15.1", "8.8.8.8"]:
        m = solution_1_lpm_lookup(table, ip)
        print(f"  {ip:>15s} -> {m['network'] + ' via ' + m['next_hop'] if m else 'no match'}")
    assert solution_1_lpm_lookup(table, "10.1.2.5")["prefix_len"] == 24
    assert solution_1_lpm_lookup(table, "10.1.3.1")["prefix_len"] == 16
    assert solution_1_lpm_lookup(table, "10.2.0.1")["prefix_len"] == 8
    assert solution_1_lpm_lookup(table, "8.8.8.8") is None
    print("  Assertions passed.")

    # -- Solution 2: Routing Table Class --
    print("\n--- Solution 2: Routing Table Class ---")
    rt = SolutionRoutingTable()
    assert rt.add_route("10.0.0.0", 8, "192.168.1.1", metric=100) is True
    assert rt.add_route("10.1.0.0", 16, "192.168.1.2", metric=50) is True
    assert rt.add_route("10.1.0.0", 16, "192.168.1.5", metric=30) is True
    assert rt.add_route("10.0.0.0", 8, "192.168.1.1", metric=100) is False
    r = rt.lookup("10.1.5.1")
    assert r["prefix_len"] == 16 and r["next_hop"] == "192.168.1.5"
    print(f"  Lookup 10.1.5.1 -> {r['network']}/{r['prefix_len']} via {r['next_hop']}")
    assert rt.delete_route("10.1.0.0", 16, "192.168.1.5") is True
    assert rt.delete_route("10.1.0.0", 16, "192.168.1.5") is False
    r2 = rt.lookup("10.1.5.1")
    assert r2["next_hop"] == "192.168.1.2"
    print(f"  After delete -> via {r2['next_hop']}.  Assertions passed.")

    # -- Solution 3: Route Selection --
    print("\n--- Solution 3: Route Selection by Metric ---")
    candidates = [
        {"next_hop": "10.0.0.2", "admin_distance": 110, "metric": 20},
        {"next_hop": "10.0.0.3", "admin_distance": 20, "metric": 100},
        {"next_hop": "10.0.0.4", "admin_distance": 20, "metric": 100},
        {"next_hop": "10.0.0.1", "admin_distance": 20, "metric": 200},
    ]
    best = solution_3_select_best_route(candidates)
    assert best["admin_distance"] == 20 and best["metric"] == 100
    assert best["next_hop"] == "10.0.0.3"  # tiebreak: lowest IP
    try:
        solution_3_select_best_route([])
        assert False
    except ValueError:
        pass
    print(f"  Best: via {best['next_hop']} AD={best['admin_distance']} metric={best['metric']}")
    print("  Assertions passed.")

    # -- Solution 4: ECMP Hashing --
    print("\n--- Solution 4: ECMP Hashing ---")
    nhs = ["10.0.1.1", "10.0.1.2", "10.0.1.3", "10.0.1.4"]
    h1 = solution_4_ecmp_hash("192.168.1.100", "10.2.3.4", nhs)
    h2 = solution_4_ecmp_hash("192.168.1.100", "10.2.3.4", nhs)
    assert h1 == h2, "Must be deterministic"
    dist = {}
    for i in range(256):
        sel = solution_4_ecmp_hash(f"192.168.1.{i}", "10.0.0.1", nhs)
        dist[sel] = dist.get(sel, 0) + 1
    assert sum(1 for c in dist.values() if c > 0) >= 3, "Poor distribution"
    for nh in nhs:
        print(f"  {nh}: {dist.get(nh, 0)} flows")
    try:
        solution_4_ecmp_hash("1.1.1.1", "2.2.2.2", [])
        assert False
    except ValueError:
        pass
    print("  Assertions passed.")

    # -- Solution 5: Default Route --
    print("\n--- Solution 5: Default Route Handling ---")
    st = [("10.0.0.0", 8, "192.168.1.1"), ("172.16.0.0", 16, "192.168.1.2")]
    dgw = "192.168.1.254"
    r = solution_5_route_with_default(st, "10.5.5.5", dgw)
    assert not r["is_default"] and r["next_hop"] == "192.168.1.1"
    r = solution_5_route_with_default(st, "8.8.8.8", dgw)
    assert r["is_default"] and r["next_hop"] == dgw and r["prefix_len"] == 0
    r = solution_5_route_with_default(st, "172.16.1.1", dgw)
    assert not r["is_default"] and r["next_hop"] == "192.168.1.2"
    print(f"  Specific: 10.5.5.5 -> via 192.168.1.1")
    print(f"  Default:  8.8.8.8  -> via {dgw}")
    print("  Assertions passed.")

    print("\n" + "=" * 60)
    print("All Day 20 solutions executed and verified successfully.")
    print("=" * 60)
