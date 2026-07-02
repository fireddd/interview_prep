"""
Exercise Day 9: MAC Learning and Switching
===========================================

Topics: CAM/MAC address table, unknown unicast flooding, forwarding vs
        filtering, aging timers, MAC flooding attacks.

Quiz Questions:

    1. When a switch receives a frame with an unknown destination MAC, it:
       a) Drops the frame
       b) Sends an ARP request
       c) Floods the frame out all ports except the ingress port
       d) Sends an ICMP unreachable message

    2. A switch learns source MAC addresses from:
       a) The destination MAC field of incoming frames
       b) The source MAC field of incoming frames
       c) ARP reply packets only
       d) Spanning Tree BPDUs

    3. What happens when a switch receives a frame whose destination MAC
       is on the same port as the source MAC?
       a) The frame is forwarded to all ports
       b) The frame is flooded
       c) The frame is filtered (dropped)
       d) The frame is sent to the CPU

    4. The default CAM table aging time on most Cisco switches is:
       a) 30 seconds
       b) 120 seconds
       c) 300 seconds (5 minutes)
       d) 600 seconds (10 minutes)

    5. A MAC flooding attack aims to:
       a) Corrupt the switch firmware
       b) Fill the CAM table so the switch fails open and floods all traffic
       c) Cause a spanning tree recalculation
       d) Overwrite legitimate MAC entries with attacker MACs

    Answers: 1-c, 2-b, 3-c, 4-c, 5-b
"""

import time
from collections import OrderedDict
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# ============================================================================
# Exercise 1: CAM Table with Learn, Lookup, and Age
# ============================================================================

class Exercise1CAMTable:
    """
    Implement a Content Addressable Memory (CAM) table for a layer-2 switch.

    The table maps MAC addresses to port numbers and tracks when each entry
    was last seen. Entries older than `aging_time` seconds should be removed
    when age() is called.

    Methods to implement:
        learn(mac, port)  - Add or update an entry
        lookup(mac)       - Return the port for a MAC, or None
        age()             - Remove entries older than aging_time
        entries()         - Return a dict of {mac: (port, timestamp)}
    """

    def __init__(self, aging_time: float = 300.0):
        self.aging_time = aging_time
        # TODO: Initialize internal data structure
        pass

    def learn(self, mac: str, port: int) -> None:
        """Learn that `mac` is reachable via `port`. Update timestamp."""
        # TODO: Implement
        pass

    def lookup(self, mac: str) -> int | None:
        """Return the port number for `mac`, or None if not found."""
        # TODO: Implement
        pass

    def age(self) -> list:
        """Remove entries older than aging_time. Return list of aged-out MACs."""
        # TODO: Implement
        pass

    def entries(self) -> dict:
        """Return current table as {mac: (port, timestamp)}."""
        # TODO: Implement
        pass


# ============================================================================
# Exercise 2: Switch Forwarding Logic
# ============================================================================

def exercise_2_forward_frame(cam_table: dict, src_mac: str, dst_mac: str,
                              ingress_port: int, all_ports: list) -> dict:
    """
    Determine the forwarding action for an incoming Ethernet frame.

    Steps:
        1. Learn the source MAC on the ingress port (update cam_table in place).
        2. Look up the destination MAC:
           - If dst is broadcast (FF:FF:FF:FF:FF:FF): flood
           - If dst is unknown (not in cam_table): flood
           - If dst is known and on the same port as ingress: filter (drop)
           - If dst is known and on a different port: forward

    Args:
        cam_table: dict mapping MAC -> port (simplified, no timestamps)
        src_mac: Source MAC address
        dst_mac: Destination MAC address
        ingress_port: Port number the frame arrived on
        all_ports: List of all port numbers on the switch

    Returns:
        dict with:
            "action": one of "flood", "forward", "filter"
            "egress_ports": list of port numbers to send the frame out
            "cam_table": the updated CAM table
    """
    # TODO: Implement
    pass


# ============================================================================
# Exercise 3: Process Frame Sequence and Track CAM State
# ============================================================================

def exercise_3_process_frames(frames: list, all_ports: list) -> list:
    """
    Process a sequence of frames through a switch and record the CAM table
    state and forwarding decision after each frame.

    Args:
        frames: List of tuples (src_mac, dst_mac, ingress_port)
        all_ports: List of all port numbers on the switch

    Returns:
        List of dicts, one per frame, each containing:
            "frame_num": int (1-based)
            "action": str ("flood", "forward", "filter")
            "egress_ports": list of int
            "cam_snapshot": dict of {mac: port} after processing the frame
    """
    # TODO: Implement
    pass


# ============================================================================
# Exercise 4: CAM Table Aging with Configurable Timeout
# ============================================================================

class Exercise4AgingCAMTable:
    """
    A CAM table that supports manual time advancement for deterministic testing.

    Instead of using real wall-clock time, accept a `clock` parameter (float,
    seconds) in learn() and age(). This makes the aging behavior testable.

    Methods:
        learn(mac, port, clock)  - Learn with explicit timestamp
        lookup(mac)              - Return port or None
        age(clock)               - Age out old entries, return removed MACs
        size()                   - Return number of entries
    """

    def __init__(self, aging_time: float = 300.0):
        self.aging_time = aging_time
        # TODO: Initialize
        pass

    def learn(self, mac: str, port: int, clock: float = 0.0) -> None:
        # TODO: Implement
        pass

    def lookup(self, mac: str) -> int | None:
        # TODO: Implement
        pass

    def age(self, clock: float) -> list:
        # TODO: Implement
        pass

    def size(self) -> int:
        # TODO: Implement
        pass


# ============================================================================
# Exercise 5: MAC Flooding Attack Simulation
# ============================================================================

def exercise_5_mac_flood_simulation(cam_table_max_size: int,
                                     legitimate_macs: list,
                                     num_attack_macs: int) -> dict:
    """
    Simulate a MAC flooding attack against a switch with a fixed-size CAM table.

    Setup:
        1. Pre-populate the CAM table with legitimate_macs (list of
           (mac, port) tuples).
        2. Generate num_attack_macs random-looking MACs ("ATTACK:XX:XX:XX:XX:XX")
           each arriving on port 99.
        3. When the CAM table exceeds cam_table_max_size, the oldest entries
           are evicted (FIFO order).
        4. After the attack, check how many legitimate MACs remain.

    Args:
        cam_table_max_size: Maximum number of entries the CAM table can hold
        legitimate_macs: List of (mac_str, port_int) for legitimate hosts
        num_attack_macs: Number of spoofed MACs the attacker sends

    Returns:
        dict with:
            "table_size_before": int
            "table_size_after": int
            "legitimate_remaining": int
            "legitimate_evicted": int
            "attack_successful": bool  (True if any legitimate MAC was evicted)
    """
    # TODO: Implement
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

class Solution1CAMTable:
    def __init__(self, aging_time: float = 300.0):
        self.aging_time = aging_time
        self._table = {}  # mac -> (port, timestamp)

    def learn(self, mac: str, port: int) -> None:
        self._table[mac] = (port, time.time())

    def lookup(self, mac: str) -> int | None:
        entry = self._table.get(mac)
        if entry is None:
            return None
        return entry[0]

    def age(self) -> list:
        now = time.time()
        aged_out = []
        for mac, (port, ts) in list(self._table.items()):
            if now - ts > self.aging_time:
                aged_out.append(mac)
                del self._table[mac]
        return aged_out

    def entries(self) -> dict:
        return dict(self._table)


def solution_2_forward_frame(cam_table: dict, src_mac: str, dst_mac: str,
                              ingress_port: int, all_ports: list) -> dict:
    # Step 1: Learn source MAC
    cam_table[src_mac] = ingress_port

    # Step 2: Forwarding decision
    if dst_mac == "FF:FF:FF:FF:FF:FF":
        # Broadcast: flood to all ports except ingress
        action = "flood"
        egress = [p for p in all_ports if p != ingress_port]
    elif dst_mac not in cam_table:
        # Unknown unicast: flood
        action = "flood"
        egress = [p for p in all_ports if p != ingress_port]
    elif cam_table[dst_mac] == ingress_port:
        # Destination is on the same port: filter
        action = "filter"
        egress = []
    else:
        # Known unicast on a different port: forward
        action = "forward"
        egress = [cam_table[dst_mac]]

    return {
        "action": action,
        "egress_ports": egress,
        "cam_table": cam_table,
    }


def solution_3_process_frames(frames: list, all_ports: list) -> list:
    cam = {}
    results = []
    for i, (src_mac, dst_mac, ingress_port) in enumerate(frames, start=1):
        result = solution_2_forward_frame(cam, src_mac, dst_mac,
                                           ingress_port, all_ports)
        results.append({
            "frame_num": i,
            "action": result["action"],
            "egress_ports": result["egress_ports"],
            "cam_snapshot": dict(cam),
        })
    return results


class Solution4AgingCAMTable:
    def __init__(self, aging_time: float = 300.0):
        self.aging_time = aging_time
        self._table = {}  # mac -> (port, clock)

    def learn(self, mac: str, port: int, clock: float = 0.0) -> None:
        self._table[mac] = (port, clock)

    def lookup(self, mac: str) -> int | None:
        entry = self._table.get(mac)
        return entry[0] if entry else None

    def age(self, clock: float) -> list:
        aged_out = []
        for mac, (port, ts) in list(self._table.items()):
            if clock - ts > self.aging_time:
                aged_out.append(mac)
                del self._table[mac]
        return aged_out

    def size(self) -> int:
        return len(self._table)


def solution_5_mac_flood_simulation(cam_table_max_size: int,
                                     legitimate_macs: list,
                                     num_attack_macs: int) -> dict:
    # Use OrderedDict to implement FIFO eviction
    cam = OrderedDict()

    # Step 1: Populate with legitimate entries
    for mac, port in legitimate_macs:
        cam[mac] = port
        # Evict oldest if over capacity (should not happen normally)
        while len(cam) > cam_table_max_size:
            cam.popitem(last=False)

    table_size_before = len(cam)
    legitimate_set = {mac for mac, _ in legitimate_macs}

    # Step 2: Flood with attack MACs
    for i in range(num_attack_macs):
        attack_mac = f"ATTACK:{i:02X}:{(i >> 8) & 0xFF:02X}:" \
                     f"{(i >> 16) & 0xFF:02X}:{(i >> 24) & 0xFF:02X}:00"
        cam[attack_mac] = 99
        # Move to end if already exists (refresh), but attack MACs are unique
        # Evict oldest if over capacity
        while len(cam) > cam_table_max_size:
            cam.popitem(last=False)

    # Step 3: Count remaining legitimate entries
    remaining = sum(1 for mac in cam if mac in legitimate_set)
    evicted = len(legitimate_set) - remaining

    return {
        "table_size_before": table_size_before,
        "table_size_after": len(cam),
        "legitimate_remaining": remaining,
        "legitimate_evicted": evicted,
        "attack_successful": evicted > 0,
    }


if __name__ == "__main__":
    print("=== Day 9 Solutions: MAC Learning and Switching ===\n")

    # Solution 1
    print("--- Solution 1: CAM Table ---")
    cam = Solution1CAMTable(aging_time=300)
    cam.learn("AA:BB:CC:DD:EE:01", 1)
    cam.learn("AA:BB:CC:DD:EE:02", 2)
    cam.learn("AA:BB:CC:DD:EE:03", 3)
    print(f"Lookup AA:BB:CC:DD:EE:02 -> port {cam.lookup('AA:BB:CC:DD:EE:02')}")
    print(f"Lookup AA:BB:CC:DD:EE:99 -> port {cam.lookup('AA:BB:CC:DD:EE:99')}")
    print(f"Table size: {len(cam.entries())} entries")

    # Solution 2
    print("\n--- Solution 2: Forwarding Logic ---")
    table = {}
    ports = [1, 2, 3, 4]

    r = solution_2_forward_frame(table, "AA:00:00:00:00:01", "BB:00:00:00:00:02",
                                  1, ports)
    print(f"Unknown dst: action={r['action']}, egress={r['egress_ports']}")

    r = solution_2_forward_frame(table, "BB:00:00:00:00:02", "AA:00:00:00:00:01",
                                  2, ports)
    print(f"Known dst: action={r['action']}, egress={r['egress_ports']}")

    r = solution_2_forward_frame(table, "CC:00:00:00:00:03", "CC:00:00:00:00:03",
                                  3, ports)
    print(f"Same port: action={r['action']}, egress={r['egress_ports']}")

    r = solution_2_forward_frame(table, "DD:00:00:00:00:04",
                                  "FF:FF:FF:FF:FF:FF", 4, ports)
    print(f"Broadcast: action={r['action']}, egress={r['egress_ports']}")

    # Solution 3
    print("\n--- Solution 3: Frame Sequence ---")
    frames = [
        ("AA:00:00:00:00:01", "BB:00:00:00:00:02", 1),
        ("BB:00:00:00:00:02", "AA:00:00:00:00:01", 2),
        ("CC:00:00:00:00:03", "AA:00:00:00:00:01", 3),
        ("AA:00:00:00:00:01", "CC:00:00:00:00:03", 1),
    ]
    results = solution_3_process_frames(frames, [1, 2, 3, 4])
    for r in results:
        print(f"  Frame {r['frame_num']}: {r['action']:>7s} -> "
              f"ports {r['egress_ports']}, CAM={r['cam_snapshot']}")

    # Solution 4
    print("\n--- Solution 4: CAM Aging ---")
    aging_cam = Solution4AgingCAMTable(aging_time=10.0)
    aging_cam.learn("AA:00:00:00:00:01", 1, clock=0.0)
    aging_cam.learn("BB:00:00:00:00:02", 2, clock=5.0)
    aging_cam.learn("CC:00:00:00:00:03", 3, clock=8.0)
    print(f"Table size at t=8: {aging_cam.size()}")
    aged = aging_cam.age(clock=11.0)
    print(f"Aged out at t=11 (threshold 10s): {aged}")
    print(f"Table size at t=11: {aging_cam.size()}")
    aged = aging_cam.age(clock=20.0)
    print(f"Aged out at t=20: {aged}")
    print(f"Table size at t=20: {aging_cam.size()}")

    # Solution 5
    print("\n--- Solution 5: MAC Flooding Attack ---")
    legit = [(f"LEGIT:{i:02X}:00:00:00:00", i % 4 + 1) for i in range(10)]
    result = solution_5_mac_flood_simulation(
        cam_table_max_size=20,
        legitimate_macs=legit,
        num_attack_macs=25,
    )
    print(f"Table before: {result['table_size_before']}")
    print(f"Table after:  {result['table_size_after']}")
    print(f"Legitimate remaining: {result['legitimate_remaining']}")
    print(f"Legitimate evicted:   {result['legitimate_evicted']}")
    print(f"Attack successful:    {result['attack_successful']}")
