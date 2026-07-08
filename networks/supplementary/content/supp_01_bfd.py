"""
===============================================================================
SUPPLEMENTARY 1 — BFD (BIDIRECTIONAL FORWARDING DETECTION)
===============================================================================

Gap filled: Phase 10 Day 77 (Redundancy & Failover)
Asked at: Jump Trading, Citadel Securities

BFD (RFC 5880) is a lightweight protocol that detects link or path failures
in milliseconds — far faster than routing protocol hello timers.

Without BFD:
  - OSPF dead interval: 40 seconds (default)
  - BGP hold timer: 90 seconds (default)
  - Result: exchange link failure goes undetected for up to 90 seconds

With BFD:
  - Detection time: 30 milliseconds (typical HFT setting)
  - BFD notifies OSPF/BGP instantly → routing converges in <1 second

=============================================================================
SECTION 1: WHY BFD EXISTS
=============================================================================

Routing protocols detect neighbor failure through hello/keepalive timers.
These timers are coarse (seconds to minutes) because routing protocols are
designed for stability, not speed.

    Without BFD:
    +---------+                              +---------+
    |  Router |--- Exchange Link (fails) --->|  Router |
    |    A    |                              |    B    |
    +---------+                              +---------+
         |                                        |
         |  BGP Hold Timer = 90s                  |
         |  A doesn't know link is dead           |
         |  for up to 90 SECONDS                  |
         +----------------------------------------+

    With BFD:
    +---------+       BFD: 10ms intervals    +---------+
    |  Router |<===========================>|  Router |
    |    A    |       3x multiplier = 30ms   |    B    |
    +---------+       detection time         +---------+
         |                                        |
         |  BFD detects failure in 30ms           |
         |  Notifies BGP immediately              |
         |  BGP reconverges in <1s                |
         +----------------------------------------+

INTERVIEW: "What is BFD and why is it better than relying on BGP hold timers?"
    BFD is a lightweight, protocol-independent failure detection mechanism.
    It runs in the data plane (often in hardware/firmware) with millisecond
    timers. When BFD detects failure, it notifies the control plane (BGP,
    OSPF) which then reconverges. This decouples fast detection from slow
    routing protocol timers.

=============================================================================
SECTION 2: BFD PACKET FORMAT
=============================================================================

BFD packets are UDP (port 3784 for single-hop, 4784 for multi-hop).
Minimal overhead: 24-byte BFD header + UDP/IP headers.

    0                   1                   2                   3
    0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
   +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
   |Vers |  Diag   |Sta|P|F|C|A|D|M|  Detect Mult  |    Length     |
   +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
   |                       My Discriminator                        |
   +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
   |                      Your Discriminator                       |
   +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
   |                    Desired Min TX Interval                    |
   +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
   |                   Required Min RX Interval                    |
   +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
   |                 Required Min Echo RX Interval                 |
   +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+

Key fields:
  - State (Sta): AdminDown(0), Down(1), Init(2), Up(3)
  - Detect Mult: How many missed packets = failure (typically 3)
  - My/Your Discriminator: Session identifiers (like a connection ID)
  - Desired Min TX: How often THIS side wants to send (microseconds)
  - Required Min RX: Fastest rate THIS side can receive (microseconds)
  - Detection time = Detect Mult × max(negotiated TX interval)

INTERVIEW: "How does BFD negotiate timer intervals?"
    Each side advertises its Desired Min TX and Required Min RX. The actual
    TX interval used is max(local Desired Min TX, remote Required Min RX).
    This ensures neither side sends faster than the other can handle.

=============================================================================
SECTION 3: BFD STATE MACHINE
=============================================================================

    +------------------+
    |    AdminDown     |<---- Administratively disabled
    +------------------+
           |
           | (enabled)
           v
    +------------------+     recv Down/Init     +------------------+
    |      Down        |<---------------------->|       Init       |
    |  (sending Down)  |----------------------->|  (sending Init)  |
    +------------------+   recv Init from peer  +------------------+
           ^                                           |
           |                                           | recv Up from peer
           |            +------------------+           |
           +------------|       Up         |<----------+
              timeout   |   (operational)  |
                        +------------------+

    Session establishment:
      1. Both sides start in Down, sending Down packets
      2. Side A receives Down from B → moves to Init, sends Init
      3. Side B receives Init from A → moves to Up, sends Up
      4. Side A receives Up from B → moves to Up
      5. Session is established — both sides monitor

    Failure detection:
      - If no BFD packet received within (Detect Mult × TX interval)
      - Session transitions from Up → Down
      - BFD notifies registered clients (BGP, OSPF, static routes)

=============================================================================
SECTION 4: HFT DEPLOYMENT
=============================================================================

Typical HFT BFD settings:
  - Desired Min TX: 10,000 μs (10 ms)
  - Required Min RX: 10,000 μs (10 ms)
  - Detect Multiplier: 3
  - Detection time: 3 × 10ms = 30ms

    Trading Server                                Exchange Router
    +----------------+                            +----------------+
    |  Strategy      |                            |                |
    |  Engine        |                            |   Exchange     |
    |                |     Primary Link           |   Matching     |
    |  NIC 1 -------|============================|-- Engine       |
    |  (BFD session)|     BFD: 10ms/3x = 30ms    |                |
    |                |                            |                |
    |  NIC 2 -------|============================|--              |
    |  (BFD session)|     Backup Link             |                |
    |                |     BFD: 10ms/3x = 30ms    |                |
    +----------------+                            +----------------+

    Failover sequence (total ~30-50ms):
      1. Primary link fails                          t=0
      2. BFD detects (3 missed packets)              t=30ms
      3. BFD notifies BGP/routing                    t=30ms
      4. BGP withdraws route, installs backup        t=35-45ms
      5. Traffic flows on backup link                 t=40-50ms

INTERVIEW: "How do you achieve sub-second failover to a backup exchange link?"
    Use BFD with aggressive timers (10ms interval, 3x multiplier = 30ms
    detection). BFD runs independently of routing protocols and notifies
    BGP/OSPF on failure. The routing protocol then reconverges using the
    backup path. Total failover: ~50ms. Without BFD, you'd wait 90 seconds
    for BGP hold timer expiry.
"""

import struct
import time
import collections

# =============================================================================
# Demo 1: BFD Packet Parser
# =============================================================================

BFD_PORT = 3784
BFD_HEADER_LEN = 24

BFD_STATES = {0: "AdminDown", 1: "Down", 2: "Init", 3: "Up"}
BFD_DIAG = {
    0: "No Diagnostic",
    1: "Control Detection Time Expired",
    2: "Echo Function Failed",
    3: "Neighbor Signaled Session Down",
    4: "Forwarding Plane Reset",
    5: "Path Down",
    6: "Concatenated Path Down",
    7: "Administratively Down",
}


def parse_bfd_packet(data):
    """Parse a BFD control packet (24 bytes minimum)."""
    if len(data) < BFD_HEADER_LEN:
        raise ValueError(f"BFD packet too short: {len(data)} bytes")

    byte0, byte1, detect_mult, length = struct.unpack("!BBBB", data[0:4])

    version = (byte0 >> 5) & 0x07
    diag = byte0 & 0x1F
    state = (byte1 >> 6) & 0x03
    poll = bool(byte1 & 0x20)
    final = bool(byte1 & 0x10)
    cpi = bool(byte1 & 0x08)
    auth = bool(byte1 & 0x04)
    demand = bool(byte1 & 0x02)
    multipoint = bool(byte1 & 0x01)

    my_disc, your_disc, desired_tx, required_rx, echo_rx = struct.unpack(
        "!IIIII", data[4:24]
    )

    return {
        "version": version,
        "diagnostic": BFD_DIAG.get(diag, f"Unknown({diag})"),
        "state": BFD_STATES.get(state, f"Unknown({state})"),
        "poll": poll,
        "final": final,
        "control_plane_independent": cpi,
        "authentication": auth,
        "demand_mode": demand,
        "detect_multiplier": detect_mult,
        "my_discriminator": my_disc,
        "your_discriminator": your_disc,
        "desired_min_tx_us": desired_tx,
        "required_min_rx_us": required_rx,
        "required_min_echo_rx_us": echo_rx,
        "detection_time_ms": (detect_mult * max(desired_tx, required_rx)) / 1000,
    }


def build_bfd_packet(state, my_disc, your_disc, detect_mult=3,
                     desired_tx_us=10000, required_rx_us=10000,
                     diag=0, poll=False, final=False):
    """Build a BFD control packet."""
    state_codes = {"AdminDown": 0, "Down": 1, "Init": 2, "Up": 3}
    st = state_codes.get(state, 1)

    byte0 = (1 << 5) | (diag & 0x1F)  # version=1
    byte1 = (st << 6)
    if poll:
        byte1 |= 0x20
    if final:
        byte1 |= 0x10

    return struct.pack(
        "!BBBBIIIII",
        byte0, byte1, detect_mult, BFD_HEADER_LEN,
        my_disc, your_disc,
        desired_tx_us, required_rx_us, 0,
    )


def demo_packet_parsing():
    """Demo: Build and parse BFD packets."""
    print("=" * 60)
    print("Demo 1: BFD Packet Parsing")
    print("=" * 60)

    pkt = build_bfd_packet("Up", my_disc=0x1001, your_disc=0x2002,
                           detect_mult=3, desired_tx_us=10000)
    parsed = parse_bfd_packet(pkt)
    print(f"\n  Packet size: {len(pkt)} bytes")
    for key, val in parsed.items():
        print(f"  {key}: {val}")
    print(f"\n  Detection time: {parsed['detection_time_ms']:.1f} ms")


# =============================================================================
# Demo 2: BFD State Machine Simulator
# =============================================================================

class BFDSession:
    """Simulates one side of a BFD session."""

    def __init__(self, name, my_disc, detect_mult=3, tx_interval_ms=10):
        self.name = name
        self.my_disc = my_disc
        self.your_disc = 0
        self.state = "Down"
        self.detect_mult = detect_mult
        self.tx_interval_ms = tx_interval_ms
        self.detection_time_ms = detect_mult * tx_interval_ms
        self.last_rx_time = 0
        self.transitions = []

    def _set_state(self, new_state, time_ms):
        if new_state != self.state:
            self.transitions.append((time_ms, self.state, new_state))
            self.state = new_state

    def receive_packet(self, remote_state, remote_disc, time_ms):
        """Process a received BFD packet from the peer."""
        self.your_disc = remote_disc
        self.last_rx_time = time_ms

        if self.state == "Down":
            if remote_state in ("Down", "Init"):
                self._set_state("Init", time_ms)
        elif self.state == "Init":
            if remote_state in ("Init", "Up"):
                self._set_state("Up", time_ms)
        elif self.state == "Up":
            if remote_state == "Down":
                self._set_state("Down", time_ms)

    def check_timeout(self, current_time_ms):
        """Check if detection timer has expired."""
        if self.state == "Up" and self.last_rx_time > 0:
            elapsed = current_time_ms - self.last_rx_time
            if elapsed >= self.detection_time_ms:
                self._set_state("Down", current_time_ms)
                return True
        return False

    def make_packet(self):
        """Generate a BFD packet to send."""
        return {"state": self.state, "disc": self.my_disc}


def demo_state_machine():
    """Demo: BFD session establishment and failure detection."""
    print("\n" + "=" * 60)
    print("Demo 2: BFD State Machine — Session Lifecycle")
    print("=" * 60)

    a = BFDSession("Router_A", my_disc=0x1001, detect_mult=3, tx_interval_ms=10)
    b = BFDSession("Router_B", my_disc=0x2002, detect_mult=3, tx_interval_ms=10)

    print("\n  --- Session Establishment ---")
    # Simulate packet exchanges at 10ms intervals
    for t in range(0, 100, 10):
        pkt_a = a.make_packet()
        pkt_b = b.make_packet()
        a.receive_packet(pkt_b["state"], pkt_b["disc"], t)
        b.receive_packet(pkt_a["state"], pkt_a["disc"], t)

    for sess in (a, b):
        print(f"\n  {sess.name} transitions:")
        for t, old, new in sess.transitions:
            print(f"    t={t:3d}ms: {old} -> {new}")
        print(f"    Final state: {sess.state}")

    # Simulate link failure — B stops sending
    print("\n  --- Link Failure (B stops sending at t=100ms) ---")
    a_transitions_before = len(a.transitions)
    for t in range(100, 200, 10):
        # A keeps sending, B does not respond
        a.check_timeout(t)
        if len(a.transitions) > a_transitions_before:
            break

    if len(a.transitions) > a_transitions_before:
        _, old, new = a.transitions[-1]
        detect_time = a.transitions[-1][0] - 100
        print(f"  Router_A detected failure at t={a.transitions[-1][0]}ms")
        print(f"  Detection time: {detect_time}ms (expected: {a.detection_time_ms}ms)")
    else:
        print("  (failure not yet detected within simulation window)")


# =============================================================================
# Demo 3: Failover Latency Comparison
# =============================================================================

def demo_failover_comparison():
    """Compare failover detection times: BFD vs OSPF vs BGP."""
    print("\n" + "=" * 60)
    print("Demo 3: Failover Detection — BFD vs Routing Protocols")
    print("=" * 60)

    scenarios = [
        {
            "name": "BGP (default timers)",
            "keepalive_ms": 60_000,
            "dead_multiplier": 3,
            "description": "Keepalive=60s, Hold=180s",
        },
        {
            "name": "BGP (aggressive timers)",
            "keepalive_ms": 10_000,
            "dead_multiplier": 3,
            "description": "Keepalive=10s, Hold=30s",
        },
        {
            "name": "OSPF (default timers)",
            "keepalive_ms": 10_000,
            "dead_multiplier": 4,
            "description": "Hello=10s, Dead=40s",
        },
        {
            "name": "OSPF (fast timers)",
            "keepalive_ms": 1_000,
            "dead_multiplier": 4,
            "description": "Hello=1s, Dead=4s",
        },
        {
            "name": "BFD (standard)",
            "keepalive_ms": 100,
            "dead_multiplier": 3,
            "description": "TX=100ms, Mult=3",
        },
        {
            "name": "BFD (aggressive / HFT)",
            "keepalive_ms": 10,
            "dead_multiplier": 3,
            "description": "TX=10ms, Mult=3",
        },
    ]

    print(f"\n  {'Protocol':<30} {'Timers':<25} {'Detection':>12}")
    print(f"  {'-'*30} {'-'*25} {'-'*12}")
    for s in scenarios:
        detection_ms = s["keepalive_ms"] * s["dead_multiplier"]
        if detection_ms >= 1000:
            det_str = f"{detection_ms / 1000:.1f} s"
        else:
            det_str = f"{detection_ms} ms"
        print(f"  {s['name']:<30} {s['description']:<25} {det_str:>12}")

    print(f"\n  BFD (HFT) is {180_000 / 30:.0f}x faster than default BGP")
    print(f"  BFD (HFT) is {40_000 / 30:.0f}x faster than default OSPF")


# =============================================================================
# Demo 4: BFD + BGP Integration Simulation
# =============================================================================

def demo_bfd_bgp_integration():
    """Simulate BFD-triggered BGP failover."""
    print("\n" + "=" * 60)
    print("Demo 4: BFD + BGP Failover Simulation")
    print("=" * 60)

    events = []
    t = 0

    # Normal operation
    events.append((t, "INFO", "Primary link UP, BFD session established"))
    events.append((t, "INFO", "BGP session UP via primary link"))
    events.append((t, "INFO", "Routes installed: primary preferred (LOCAL_PREF=200)"))

    # Link failure at t=1000ms
    t = 1000
    events.append((t, "FAIL", "Primary link physical failure"))

    # BFD detection at t=1030ms (3 × 10ms)
    t = 1030
    events.append((t, "BFD", "BFD session Down (3 packets missed)"))
    events.append((t, "BFD", "BFD notifies BGP: neighbor unreachable"))

    # BGP processes notification
    t = 1031
    events.append((t, "BGP", "BGP session reset for primary neighbor"))
    events.append((t, "BGP", "Withdrawing primary routes"))

    # Backup takes over
    t = 1035
    events.append((t, "BGP", "Backup routes now best (LOCAL_PREF=100)"))
    events.append((t, "BGP", "Installing backup routes in FIB"))

    # Traffic flowing on backup
    t = 1040
    events.append((t, "INFO", "Traffic flowing via backup link"))
    events.append((t, "INFO", f"Total failover time: {t - 1000}ms"))

    print()
    for time_ms, level, msg in events:
        print(f"  [{time_ms:6d}ms] [{level:4s}] {msg}")

    # Compare without BFD
    print(f"\n  Without BFD: failover would take ~90,000ms (BGP hold timer)")
    print(f"  With BFD:    failover took 40ms — {90_000 / 40:.0f}x faster")


# =============================================================================
# Key Takeaways
# =============================================================================

KEY_TAKEAWAYS = """
KEY TAKEAWAYS
=============

1. BFD detects link failures in milliseconds (vs seconds/minutes for
   routing protocol timers alone).

2. Typical HFT settings: 10ms TX interval × 3 multiplier = 30ms detection.

3. BFD is protocol-independent — works with BGP, OSPF, IS-IS, static routes.

4. BFD runs in the data plane (often hardware-assisted), keeping detection
   fast even when the control plane is busy.

5. The state machine is simple: Down → Init → Up → (timeout) → Down.

6. For exchange connectivity, BFD enables sub-100ms failover to backup links,
   which is the difference between losing a few trades and losing minutes
   of market access.

7. BFD is NOT a replacement for routing protocols — it's a fast failure
   detector that NOTIFIES routing protocols to reconverge.
"""


if __name__ == "__main__":
    demo_packet_parsing()
    demo_state_machine()
    demo_failover_comparison()
    demo_bfd_bgp_integration()
    print("\n" + KEY_TAKEAWAYS)

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 5880 — Bidirectional Forwarding Detection (BFD) —
#   https://www.rfc-editor.org/rfc/rfc5880
# - RFC 5881 — BFD for IPv4 and IPv6 (Single Hop) —
#   https://www.rfc-editor.org/rfc/rfc5881
# - Juniper — Understanding How BFD Detects Network Failures
#   (detection timers, faster-than-routing-protocol failover) —
#   https://www.juniper.net/documentation/us/en/software/junos/high-availability/topics/topic-map/bfd.html
# =============================================================================
