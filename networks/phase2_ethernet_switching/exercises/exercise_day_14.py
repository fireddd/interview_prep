"""
Exercise Day 14: Link Aggregation -- LACP, Hashing, and Failover
================================================================

Link Aggregation (LAG / port-channel / bond) combines multiple physical links
into one logical link for increased bandwidth and redundancy. In HFT, LAG
hashing determines which flows traverse which physical links -- poor hash
distribution creates hot-spots that inflate tail latency. LACP (802.3ad)
negotiates membership, and fast failover detection is critical for maintaining
sub-second recovery times.

Quiz Questions:

    1. Which IEEE standard defines Link Aggregation Control Protocol (LACP)?
       (a) 802.1Q  (b) 802.3ad  (c) 802.1D  (d) 802.3ae

    2. In an L3+L4 LAG hash, which fields are typically used?
       (a) Source and destination MAC addresses only
       (b) Source and destination IP addresses plus L4 port numbers
       (c) VLAN ID and EtherType
       (d) TTL and IP protocol number

    3. What is the LACP "fast" timeout interval?
       (a) 30 seconds  (b) 3 seconds  (c) 1 second  (d) 100 milliseconds

    4. When one member link of a 4-link LAG fails, what fraction of flows
       are potentially rehashed?
       (a) 1/4 (only flows on the failed link)
       (b) Up to 1/4 if using modular hashing
       (c) All flows are rehashed
       (d) It depends on the hash algorithm -- modular rehashes all, consistent
           hashing rehashes approximately 1/4

    5. Which LAG bonding mode sends all traffic on all member links
       (for fault tolerance only, not load balancing)?
       (a) balance-rr       (b) active-backup
       (c) balance-xor      (d) 802.3ad

    Answers: 1-b, 2-b, 3-c, 4-d, 5-b
"""

import struct
import hashlib
import collections
import random
import math
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# ============================================================================
# Exercise 1: LAG Hash Functions (L2, L3, L3+L4)
# ============================================================================

def exercise_1_lag_hash(packet, num_links, hash_mode="l3l4"):
    """
    Implement L2, L3, and L3+L4 hash functions for LAG member link selection.

    The packet is a dict with:
        "src_mac": str (e.g. "AA:BB:CC:DD:EE:01")
        "dst_mac": str
        "src_ip": str (e.g. "10.0.0.1")
        "dst_ip": str
        "src_port": int (TCP/UDP source port)
        "dst_port": int (TCP/UDP destination port)

    Hash modes:
        "l2":   Hash key = src_mac + dst_mac (concatenated strings)
        "l3":   Hash key = src_ip + dst_ip (concatenated strings)
        "l3l4": Hash key = src_ip + dst_ip + str(src_port) + str(dst_port)

    Compute: hashlib.md5(key.encode()).digest(), interpret first 4 bytes as
    big-endian unsigned int, then modulo num_links.

    Args:
        packet: Dict with src_mac, dst_mac, src_ip, dst_ip, src_port, dst_port.
        num_links: Number of member links in the LAG bundle.
        hash_mode: One of "l2", "l3", "l3l4".

    Returns:
        Int: the selected link index (0 to num_links-1).
    """
    # TODO: Implement LAG hash function
    pass


# ============================================================================
# Exercise 2: Traffic Distribution Simulation
# ============================================================================

def exercise_2_traffic_distribution(num_flows, num_links, hash_mode="l3l4", seed=42):
    """
    Simulate traffic distribution across a LAG bundle.

    Generate `num_flows` random flows, each with random:
        src_ip: "10.0.{a}.{b}" where a,b in [0,255]
        dst_ip: "10.1.{a}.{b}"
        src_port: random int [1024, 65535]
        dst_port: random int [1, 1024]
        src_mac: "AA:BB:CC:{:02X}:{:02X}:{:02X}" (random bytes)
        dst_mac: "DD:EE:FF:{:02X}:{:02X}:{:02X}" (random bytes)

    For each flow, use the hash function from Exercise 1 (or your own
    equivalent implementation) to determine which link it maps to.

    Args:
        num_flows: Number of flows to simulate.
        num_links: Number of LAG member links.
        hash_mode: Hash mode string.
        seed: Random seed.

    Returns:
        Dict with:
            "distribution": dict mapping link_index -> flow_count,
            "imbalance_ratio": float
                max_count / expected_count where expected = num_flows / num_links.
                A value of 1.0 means perfect balance.
            "chi_squared": float
                Sum of (observed - expected)^2 / expected across all links.
            "empty_links": int (number of links with zero flows),
    """
    # TODO: Implement traffic distribution simulation
    pass


# ============================================================================
# Exercise 3: Simplified LACP State Machine
# ============================================================================

def exercise_3_lacp_state_machine(events):
    """
    Implement a simplified LACP state machine for one link.

    States: "detached", "waiting", "attached", "collecting_distributing"

    Transitions:
        "detached" + "partner_detected"   -> "waiting"
        "waiting"  + "timeout_expired"    -> "attached"
        "waiting"  + "partner_lost"       -> "detached"
        "attached" + "sync_achieved"      -> "collecting_distributing"
        "attached" + "partner_lost"       -> "detached"
        "collecting_distributing" + "partner_lost"  -> "detached"
        "collecting_distributing" + "admin_disable" -> "detached"
        Any state  + "admin_disable"      -> "detached"

    If an event causes no valid transition, the state remains unchanged.

    Args:
        events: List of event strings.

    Returns:
        Dict with:
            "final_state": str,
            "state_history": list of str (state AFTER each event, same length
                             as events),
            "transitions": int (number of actual state changes),
    """
    # TODO: Implement LACP state machine
    pass


# ============================================================================
# Exercise 4: Link Failure Detection and Failover
# ============================================================================

def exercise_4_failover(
    num_links,
    flows,
    failure_link,
    hash_mode="l3l4",
):
    """
    Simulate link failure and failover in a LAG bundle.

    Steps:
        1. Hash each flow to a link using the hash function (md5-based, same
           as Exercise 1) with `num_links` member links.
        2. Record the pre-failure assignment.
        3. Remove `failure_link` from the bundle (now num_links - 1 active).
        4. Rehash all flows across the remaining links. The remaining links
           are renumbered 0..num_links-2. Use modular hashing: same hash
           value mod (num_links - 1).
        5. Compare pre and post assignments to count rehashed flows.

    Each flow is a dict with the same fields as Exercise 1.

    Args:
        num_links: Original number of LAG member links.
        flows: List of flow dicts.
        failure_link: Index of the link that fails (0-based).
        hash_mode: Hash mode for link selection.

    Returns:
        Dict with:
            "pre_failure": dict mapping link_index -> list of flow indices,
            "post_failure": dict mapping link_index -> list of flow indices,
            "flows_on_failed_link": int,
            "total_rehashed": int (flows that changed link assignment),
            "rehash_ratio": float (total_rehashed / total_flows),
    """
    # TODO: Implement failover simulation
    pass


# ============================================================================
# Exercise 5: Hash Distribution Uniformity Analysis
# ============================================================================

def exercise_5_hash_uniformity(num_links_options, num_flows=10000, seed=42):
    """
    Analyze how the number of member links affects hash distribution uniformity.

    For each value in `num_links_options`, generate `num_flows` random flows
    (same random flows for each, using the seed), hash them with L3+L4 mode,
    and compute distribution statistics.

    Args:
        num_links_options: List of int, e.g. [2, 4, 8, 16, 32].
        num_flows: Number of flows to generate.
        seed: Random seed for flow generation.

    Returns:
        List of dicts, one per num_links value:
            {
                "num_links": int,
                "std_dev": float (standard deviation of per-link flow counts),
                "cv": float (coefficient of variation = std_dev / mean),
                "max_imbalance_pct": float
                    ((max_count - expected) / expected * 100),
                "min_utilization_pct": float
                    (min_count / expected * 100),
                "is_power_of_2": bool,
            }
    """
    # TODO: Implement hash uniformity analysis
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def _compute_lag_hash(packet, num_links, hash_mode="l3l4"):
    """Shared hash function used across solutions."""
    if hash_mode == "l2":
        key = packet["src_mac"] + packet["dst_mac"]
    elif hash_mode == "l3":
        key = packet["src_ip"] + packet["dst_ip"]
    elif hash_mode == "l3l4":
        key = (packet["src_ip"] + packet["dst_ip"]
               + str(packet["src_port"]) + str(packet["dst_port"]))
    else:
        raise ValueError(f"Unknown hash mode: {hash_mode}")

    digest = hashlib.md5(key.encode()).digest()
    hash_val = struct.unpack(">I", digest[:4])[0]
    return hash_val % num_links


def _generate_flows(num_flows, rng):
    """Generate random flows for simulation."""
    flows = []
    for _ in range(num_flows):
        flow = {
            "src_mac": "AA:BB:CC:{:02X}:{:02X}:{:02X}".format(
                rng.randint(0, 255), rng.randint(0, 255), rng.randint(0, 255)),
            "dst_mac": "DD:EE:FF:{:02X}:{:02X}:{:02X}".format(
                rng.randint(0, 255), rng.randint(0, 255), rng.randint(0, 255)),
            "src_ip": "10.0.{}.{}".format(rng.randint(0, 255), rng.randint(0, 255)),
            "dst_ip": "10.1.{}.{}".format(rng.randint(0, 255), rng.randint(0, 255)),
            "src_port": rng.randint(1024, 65535),
            "dst_port": rng.randint(1, 1024),
        }
        flows.append(flow)
    return flows


def solution_1_lag_hash(packet, num_links, hash_mode="l3l4"):
    """Solution for Exercise 1."""
    return _compute_lag_hash(packet, num_links, hash_mode)


def solution_2_traffic_distribution(num_flows, num_links, hash_mode="l3l4", seed=42):
    """Solution for Exercise 2."""
    rng = random.Random(seed)
    flows = _generate_flows(num_flows, rng)

    distribution = collections.defaultdict(int)
    for flow in flows:
        link = _compute_lag_hash(flow, num_links, hash_mode)
        distribution[link] += 1

    distribution = dict(distribution)
    expected = num_flows / num_links
    counts = [distribution.get(i, 0) for i in range(num_links)]
    max_count = max(counts)
    chi_sq = sum((c - expected) ** 2 / expected for c in counts)
    empty = sum(1 for c in counts if c == 0)

    return {
        "distribution": distribution,
        "imbalance_ratio": round(max_count / expected, 4),
        "chi_squared": round(chi_sq, 4),
        "empty_links": empty,
    }


def solution_3_lacp_state_machine(events):
    """Solution for Exercise 3."""
    transitions_table = {
        ("detached", "partner_detected"): "waiting",
        ("waiting", "timeout_expired"): "attached",
        ("waiting", "partner_lost"): "detached",
        ("attached", "sync_achieved"): "collecting_distributing",
        ("attached", "partner_lost"): "detached",
        ("collecting_distributing", "partner_lost"): "detached",
        ("collecting_distributing", "admin_disable"): "detached",
    }

    state = "detached"
    history = []
    transition_count = 0

    for event in events:
        if event == "admin_disable":
            if state != "detached":
                transition_count += 1
            state = "detached"
        else:
            new_state = transitions_table.get((state, event), state)
            if new_state != state:
                transition_count += 1
            state = new_state
        history.append(state)

    return {
        "final_state": state,
        "state_history": history,
        "transitions": transition_count,
    }


def solution_4_failover(num_links, flows, failure_link, hash_mode="l3l4"):
    """Solution for Exercise 4."""
    pre_failure = collections.defaultdict(list)
    hash_values = []

    for idx, flow in enumerate(flows):
        if hash_mode == "l3l4":
            key = (flow["src_ip"] + flow["dst_ip"]
                   + str(flow["src_port"]) + str(flow["dst_port"]))
        elif hash_mode == "l3":
            key = flow["src_ip"] + flow["dst_ip"]
        else:
            key = flow["src_mac"] + flow["dst_mac"]

        digest = hashlib.md5(key.encode()).digest()
        hv = struct.unpack(">I", digest[:4])[0]
        hash_values.append(hv)

        link = hv % num_links
        pre_failure[link].append(idx)

    post_failure = collections.defaultdict(list)
    new_num_links = num_links - 1

    for idx, hv in enumerate(hash_values):
        link = hv % new_num_links
        post_failure[link].append(idx)

    pre_dict = dict(pre_failure)
    post_dict = dict(post_failure)

    pre_assignment = {}
    for link, idxs in pre_dict.items():
        for i in idxs:
            pre_assignment[i] = link

    post_assignment = {}
    for link, idxs in post_dict.items():
        for i in idxs:
            post_assignment[i] = link

    total_rehashed = sum(
        1 for i in range(len(flows))
        if pre_assignment.get(i) != post_assignment.get(i)
    )

    flows_on_failed = len(pre_dict.get(failure_link, []))

    return {
        "pre_failure": pre_dict,
        "post_failure": post_dict,
        "flows_on_failed_link": flows_on_failed,
        "total_rehashed": total_rehashed,
        "rehash_ratio": round(total_rehashed / len(flows), 4) if flows else 0,
    }


def solution_5_hash_uniformity(num_links_options, num_flows=10000, seed=42):
    """Solution for Exercise 5."""
    rng = random.Random(seed)
    flows = _generate_flows(num_flows, rng)

    results = []
    for num_links in num_links_options:
        counts = [0] * num_links
        for flow in flows:
            link = _compute_lag_hash(flow, num_links, "l3l4")
            counts[link] += 1

        expected = num_flows / num_links
        mean = sum(counts) / len(counts)
        variance = sum((c - mean) ** 2 for c in counts) / len(counts)
        std_dev = math.sqrt(variance)
        cv = std_dev / mean if mean > 0 else 0
        max_imb = (max(counts) - expected) / expected * 100
        min_util = (min(counts) / expected) * 100
        is_pow2 = (num_links & (num_links - 1)) == 0 and num_links > 0

        results.append({
            "num_links": num_links,
            "std_dev": round(std_dev, 2),
            "cv": round(cv, 4),
            "max_imbalance_pct": round(max_imb, 2),
            "min_utilization_pct": round(min_util, 2),
            "is_power_of_2": is_pow2,
        })

    return results


# ============================================================================
# Main -- run all solutions with sample inputs
# ============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("Day 14 Solutions: Link Aggregation")
    print("=" * 70)

    # Solution 1
    print("\n--- Solution 1: LAG Hash ---")
    pkt = {
        "src_mac": "AA:BB:CC:DD:EE:01", "dst_mac": "AA:BB:CC:DD:EE:02",
        "src_ip": "10.0.0.1", "dst_ip": "10.1.0.1",
        "src_port": 12345, "dst_port": 80,
    }
    for mode in ("l2", "l3", "l3l4"):
        link = solution_1_lag_hash(pkt, 4, mode)
        print(f"  {mode} hash -> link {link} (of 4)")

    # Solution 2
    print("\n--- Solution 2: Traffic Distribution ---")
    for n_links in (2, 4, 8):
        r = solution_2_traffic_distribution(10000, n_links, "l3l4")
        print(f"  {n_links} links: imbalance={r['imbalance_ratio']:.4f}, "
              f"chi2={r['chi_squared']:.2f}, empty={r['empty_links']}")
        dist_str = ", ".join(f"L{k}:{v}" for k, v in sorted(r["distribution"].items()))
        print(f"    distribution: {dist_str}")

    # Solution 3
    print("\n--- Solution 3: LACP State Machine ---")
    events = [
        "partner_detected", "timeout_expired", "sync_achieved",
        "partner_lost", "partner_detected", "timeout_expired",
        "admin_disable",
    ]
    r = solution_3_lacp_state_machine(events)
    print(f"  Events: {events}")
    print(f"  States: {r['state_history']}")
    print(f"  Final: {r['final_state']}, Transitions: {r['transitions']}")

    # Solution 4
    print("\n--- Solution 4: Failover ---")
    rng = random.Random(99)
    test_flows = _generate_flows(100, rng)
    r = solution_4_failover(4, test_flows, failure_link=1)
    print(f"  4-link LAG, 100 flows, link 1 fails:")
    print(f"    Flows on failed link: {r['flows_on_failed_link']}")
    print(f"    Total rehashed: {r['total_rehashed']}")
    print(f"    Rehash ratio: {r['rehash_ratio']:.4f}")
    pre_counts = {k: len(v) for k, v in sorted(r["pre_failure"].items())}
    post_counts = {k: len(v) for k, v in sorted(r["post_failure"].items())}
    print(f"    Pre-failure counts:  {pre_counts}")
    print(f"    Post-failure counts: {post_counts}")

    # Solution 5
    print("\n--- Solution 5: Hash Uniformity ---")
    results = solution_5_hash_uniformity([2, 3, 4, 5, 8, 16, 32])
    for r in results:
        p2 = "yes" if r["is_power_of_2"] else "no "
        print(f"  links={r['num_links']:>2} (pow2={p2}): "
              f"std={r['std_dev']:>6.1f}, cv={r['cv']:.4f}, "
              f"max_imb={r['max_imbalance_pct']:>+6.2f}%, "
              f"min_util={r['min_utilization_pct']:>6.2f}%")
