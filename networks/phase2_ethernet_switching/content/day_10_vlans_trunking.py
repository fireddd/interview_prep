"""
Day 10: VLANs and Trunking (802.1Q)
====================================
Topics Covered:
    1. VLAN Fundamentals - Broadcast Domain Segmentation
    2. 802.1Q Tag Format (TPID, PCP, DEI, VID)
    3. Access Ports vs Trunk Ports
    4. Native VLAN Behavior
    5. VLAN Hopping Attacks (Double-Tagging)

=============================================================================
SECTION 1: VLAN FUNDAMENTALS
=============================================================================

A VLAN (Virtual LAN) partitions a single physical switch into multiple
isolated broadcast domains. Without VLANs, every port on a switch shares
one broadcast domain -- a broadcast from ANY port floods to ALL ports.

Why this matters in trading:
    - Market data feeds (multicast) must not pollute order-entry networks
    - Regulatory requirement: segregate client traffic from proprietary
    - Reduce broadcast noise = reduce jitter on latency-sensitive paths
    - Microsecond-level interference from ARP storms is unacceptable

    Physical Switch (no VLANs)           With VLANs
    +---------------------------+        +---------------------------+
    | Port1 Port2 Port3 Port4  |        | [VLAN 10]   [VLAN 20]    |
    |   |     |     |     |    |        | Port1 Port2  Port3 Port4 |
    |   +-----+-----+-----+   |        |   |     |      |     |   |
    |   ALL in ONE broadcast   |        |   +--+--+      +--+--+   |
    |   domain (BAD for HFT)   |        |   Broadcast    Broadcast |
    +---------------------------+        |   Domain A    Domain B   |
                                         +---------------------------+

=============================================================================
SECTION 2: 802.1Q TAG FORMAT
=============================================================================

802.1Q inserts a 4-byte tag between the Source MAC and EtherType fields
of a standard Ethernet frame:

    Standard Ethernet II Frame:
    +--------+--------+-----------+------------------+-----+
    | Dst MAC| Src MAC| EtherType |     Payload      | FCS |
    | 6B     | 6B     | 2B        |   46-1500B       | 4B  |
    +--------+--------+-----------+------------------+-----+

    802.1Q Tagged Frame:
    +--------+--------+------+------+-----------+----------+-----+
    | Dst MAC| Src MAC| TPID | TCI  | EtherType | Payload  | FCS |
    | 6B     | 6B     | 2B   | 2B   | 2B        | 42-1500B | 4B  |
    +--------+--------+------+------+-----------+----------+-----+

    TPID = 0x8100 (Tag Protocol Identifier -- marks frame as tagged)

    TCI (Tag Control Information) -- 2 bytes, 16 bits:
    +-----+-----+-----------------------------+
    | PCP | DEI |           VID               |
    | 3b  | 1b  |           12b               |
    +-----+-----+-----------------------------+

    PCP (Priority Code Point): 3 bits -> 0-7 priority levels (CoS)
        - In HFT: order traffic gets PCP=7, market data PCP=5
    DEI (Drop Eligible Indicator): 1 bit -> can be dropped under congestion
    VID (VLAN Identifier): 12 bits -> 0-4095 (0 and 4095 reserved)
        - Usable range: 1-4094

=============================================================================
SECTION 3: ACCESS PORTS vs TRUNK PORTS
=============================================================================

    Access Port: belongs to exactly ONE VLAN
        - Frames ENTER untagged -> switch adds VLAN tag internally
        - Frames LEAVE untagged -> switch strips VLAN tag
        - End hosts (servers, trading engines) connect here

    Trunk Port: carries MULTIPLE VLANs simultaneously
        - Frames are 802.1Q tagged (except native VLAN)
        - Used for switch-to-switch and switch-to-router links
        - Essential for carrying VLANs across multiple switches

    Trading Server                 Switch A              Switch B
    [VLAN 10]----[Access Port]----[Trunk Port]=====[Trunk Port]
                  untagged          tagged (802.1Q)       tagged

=============================================================================
SECTION 4: NATIVE VLAN
=============================================================================

The native VLAN is the VLAN whose traffic is sent UNTAGGED on a trunk port.
Default is VLAN 1. This creates a security risk:

    - If native VLANs mismatch between trunk endpoints, frames leak
    - Double-tagging attack exploits native VLAN behavior

Best practice in trading environments:
    - Change native VLAN from default (VLAN 1) to an unused VLAN
    - Tag native VLAN explicitly (vlan dot1q tag native)
    - Never put production traffic on VLAN 1

=============================================================================
SECTION 5: VLAN HOPPING -- DOUBLE-TAGGING ATTACK
=============================================================================

Attack scenario: attacker on access port sends a double-tagged frame.
Outer tag = native VLAN, inner tag = target VLAN.

    Attacker Frame:
    +--------+--------+----------+----------+-----------+---------+
    | Dst MAC| Src MAC| Tag(VLAN1)| Tag(VLAN20)| EtherType| Payload|
    +--------+--------+----------+----------+-----------+---------+

    1. Switch A strips outer tag (native VLAN) -- thinks frame is normal
    2. Switch A forwards frame with inner tag (VLAN 20) over trunk
    3. Switch B sees VLAN 20 tag -- delivers to VLAN 20 ports
    4. Attacker reached VLAN 20 from VLAN 1 -- security breach!

    Mitigation:
    - Never use VLAN 1 as native VLAN
    - Explicitly tag native VLAN on trunks
    - Disable unused ports, assign to black-hole VLAN

=============================================================================
INTERVIEW Q&A
=============================================================================

Q1: Why use VLANs in a trading environment?
A1: VLANs isolate broadcast domains, preventing market data multicast
    from interfering with order-entry traffic. In HFT, even a single
    unexpected broadcast storm can add microseconds of jitter. VLANs
    also enforce regulatory segregation (client vs proprietary traffic)
    and reduce the failure blast radius.

Q2: What is the maximum number of VLANs supported by 802.1Q?
A2: The VID field is 12 bits, giving 4096 values (0-4095). VLANs 0
    and 4095 are reserved, so the usable range is 1-4094. For larger
    environments, Q-in-Q (802.1ad) or VXLAN provides more identifiers.

Q3: What is VLAN hopping and how do you prevent it?
A3: VLAN hopping allows an attacker to send traffic to a VLAN they
    are not a member of. The double-tagging attack exploits native VLAN
    behavior on trunk ports. Prevention: never use default VLAN 1 as
    native VLAN, explicitly tag native VLAN, disable DTP, and put
    unused ports into a dead VLAN.

Q4: How does a double-tagging attack work step by step?
A4: The attacker crafts a frame with two 802.1Q tags. The outer tag
    matches the native VLAN (so the first switch strips it). The inner
    tag is the target VLAN. When forwarded over the trunk, only the
    inner tag remains, causing the receiving switch to deliver it to
    the target VLAN. This is unidirectional -- the attacker cannot
    receive replies.

Q5: Why is PCP (Priority Code Point) important for trading firms?
A5: PCP provides Layer 2 QoS (Class of Service). Trading firms map
    order traffic to the highest priority (PCP 7) and background
    traffic to lower priorities. When switch queues are congested,
    higher PCP frames are forwarded first, minimizing latency for
    critical trading messages.

Q6: Access port vs trunk port -- when would you use each?
A6: Access ports connect end devices (servers, trading engines) to a
    single VLAN. Trunk ports interconnect switches or connect to routers
    for inter-VLAN routing, carrying multiple VLANs via 802.1Q tags.
    A trading server running a single strategy connects via access port;
    a hypervisor hosting VMs in multiple VLANs might use a trunk port.
"""

import struct
import time
import random
from collections import defaultdict


# ---------------------------------------------------------------------------
# DEMO 1: Build and Parse 802.1Q Tagged Frames
# ---------------------------------------------------------------------------
def demo_build_8021q_frame():
    """Build an 802.1Q tagged Ethernet frame using struct and parse it back."""
    print("=" * 60)
    print("DEMO 1: Building and Parsing 802.1Q Tagged Frames")
    print("=" * 60)

    def mac_to_bytes(mac_str):
        """Convert 'AA:BB:CC:DD:EE:FF' to 6 bytes."""
        return bytes(int(b, 16) for b in mac_str.split(":"))

    def bytes_to_mac(mac_bytes):
        """Convert 6 bytes to 'AA:BB:CC:DD:EE:FF' string."""
        return ":".join(f"{b:02X}" for b in mac_bytes)

    def build_tagged_frame(dst_mac, src_mac, vlan_id, pcp=0, dei=0,
                           ethertype=0x0800, payload=b""):
        """
        Build an 802.1Q tagged Ethernet frame.

        Frame layout:
            [Dst MAC 6B][Src MAC 6B][TPID 2B][TCI 2B][EtherType 2B][Payload]
        """
        dst = mac_to_bytes(dst_mac)
        src = mac_to_bytes(src_mac)

        tpid = 0x8100  # 802.1Q tag protocol identifier

        # TCI: PCP (3 bits) | DEI (1 bit) | VID (12 bits)
        tci = ((pcp & 0x07) << 13) | ((dei & 0x01) << 12) | (vlan_id & 0x0FFF)

        frame = struct.pack("!6s6sHHH",
                            dst, src, tpid, tci, ethertype) + payload
        return frame

    def parse_tagged_frame(frame):
        """Parse an 802.1Q tagged frame and extract all fields."""
        dst = frame[0:6]
        src = frame[6:12]
        tpid = struct.unpack("!H", frame[12:14])[0]

        result = {
            "dst_mac": bytes_to_mac(dst),
            "src_mac": bytes_to_mac(src),
        }

        if tpid == 0x8100:
            tci = struct.unpack("!H", frame[14:16])[0]
            result["tagged"] = True
            result["pcp"] = (tci >> 13) & 0x07
            result["dei"] = (tci >> 12) & 0x01
            result["vlan_id"] = tci & 0x0FFF
            result["ethertype"] = struct.unpack("!H", frame[16:18])[0]
            result["payload"] = frame[18:]
        else:
            result["tagged"] = False
            result["ethertype"] = tpid
            result["payload"] = frame[14:]

        return result

    # Build a tagged frame: VLAN 100, PCP 7 (highest priority), IPv4
    frame = build_tagged_frame(
        dst_mac="FF:FF:FF:FF:FF:FF",
        src_mac="00:1A:2B:3C:4D:5E",
        vlan_id=100,
        pcp=7,       # Highest priority -- order traffic
        dei=0,       # Not drop-eligible
        ethertype=0x0800,
        payload=b"MARKET_ORDER_BUY_100_AAPL"
    )

    print(f"\nRaw frame ({len(frame)} bytes):")
    print(f"  Hex: {frame.hex()}")

    parsed = parse_tagged_frame(frame)
    print(f"\nParsed fields:")
    print(f"  Dst MAC:    {parsed['dst_mac']}")
    print(f"  Src MAC:    {parsed['src_mac']}")
    print(f"  Tagged:     {parsed['tagged']}")
    print(f"  VLAN ID:    {parsed['vlan_id']}")
    print(f"  PCP:        {parsed['pcp']} (priority)")
    print(f"  DEI:        {parsed['dei']}")
    print(f"  EtherType:  0x{parsed['ethertype']:04X} (IPv4)")
    print(f"  Payload:    {parsed['payload']}")

    # Show TCI bit layout
    tci = struct.unpack("!H", frame[14:16])[0]
    print(f"\n  TCI binary: {tci:016b}")
    print(f"               {'PCP':>3} D {'VID':>12}")
    print(f"              |{tci >> 13:03b}|{(tci >> 12) & 1}|{tci & 0xFFF:012b}|")
    print()


# ---------------------------------------------------------------------------
# DEMO 2: VLAN-Aware Switch Simulation
# ---------------------------------------------------------------------------
def demo_vlan_switch():
    """Simulate a VLAN-aware switch with access and trunk ports."""
    print("=" * 60)
    print("DEMO 2: VLAN-Aware Switch Simulation")
    print("=" * 60)

    class VLANSwitch:
        """
        Simulates a basic VLAN-aware Ethernet switch.

        Each port is either:
          - ACCESS: assigned to one VLAN, frames are untagged
          - TRUNK:  carries multiple VLANs, frames are 802.1Q tagged
        """

        def __init__(self, name):
            self.name = name
            self.ports = {}          # port_id -> {"mode": "access"|"trunk", ...}
            self.mac_table = {}      # (mac, vlan) -> port_id
            self.forwarded = []      # log of forwarding decisions

        def add_access_port(self, port_id, vlan_id):
            self.ports[port_id] = {
                "mode": "access",
                "vlan": vlan_id,
                "allowed_vlans": {vlan_id},
            }

        def add_trunk_port(self, port_id, allowed_vlans, native_vlan=1):
            self.ports[port_id] = {
                "mode": "trunk",
                "vlan": native_vlan,
                "allowed_vlans": set(allowed_vlans),
                "native_vlan": native_vlan,
            }

        def receive_frame(self, ingress_port, src_mac, dst_mac, vlan_tag=None):
            """Process a frame arriving on ingress_port."""
            port_cfg = self.ports[ingress_port]

            # Determine VLAN for this frame
            if port_cfg["mode"] == "access":
                vlan_id = port_cfg["vlan"]
            elif vlan_tag is not None:
                vlan_id = vlan_tag
            else:
                vlan_id = port_cfg.get("native_vlan", 1)

            # Learn source MAC
            self.mac_table[(src_mac, vlan_id)] = ingress_port

            # Forward decision
            if (dst_mac, vlan_id) in self.mac_table:
                egress_ports = [self.mac_table[(dst_mac, vlan_id)]]
                method = "unicast"
            elif dst_mac == "FF:FF:FF:FF:FF:FF":
                egress_ports = [
                    p for p, cfg in self.ports.items()
                    if p != ingress_port and vlan_id in cfg["allowed_vlans"]
                ]
                method = "broadcast"
            else:
                egress_ports = [
                    p for p, cfg in self.ports.items()
                    if p != ingress_port and vlan_id in cfg["allowed_vlans"]
                ]
                method = "flood (unknown unicast)"

            for ep in egress_ports:
                ep_cfg = self.ports[ep]
                if ep_cfg["mode"] == "access":
                    out_tag = "untagged"
                elif vlan_id == ep_cfg.get("native_vlan"):
                    out_tag = "untagged (native)"
                else:
                    out_tag = f"tagged VLAN {vlan_id}"

                self.forwarded.append({
                    "src": src_mac, "dst": dst_mac,
                    "vlan": vlan_id, "ingress": ingress_port,
                    "egress": ep, "method": method, "out_tag": out_tag,
                })

            return egress_ports, method, vlan_id

    # Build a switch with trading-relevant VLAN layout
    sw = VLANSwitch("TradingFloorSW1")

    # VLAN 10: Order Entry, VLAN 20: Market Data, VLAN 30: Management
    sw.add_access_port("Gi0/1", vlan_id=10)   # Trading Engine A
    sw.add_access_port("Gi0/2", vlan_id=10)   # Trading Engine B
    sw.add_access_port("Gi0/3", vlan_id=20)   # Market Data Feed Handler
    sw.add_access_port("Gi0/4", vlan_id=20)   # Analytics Server
    sw.add_access_port("Gi0/5", vlan_id=30)   # Management Console
    sw.add_trunk_port("Gi0/24", allowed_vlans={10, 20, 30}, native_vlan=999)

    print(f"\nSwitch: {sw.name}")
    print(f"Port configuration:")
    for port, cfg in sorted(sw.ports.items()):
        if cfg["mode"] == "access":
            print(f"  {port}: ACCESS VLAN {cfg['vlan']}")
        else:
            vlans = sorted(cfg["allowed_vlans"])
            print(f"  {port}: TRUNK VLANs {vlans}, native={cfg['native_vlan']}")

    # Scenario 1: Trading Engine A broadcasts ARP on VLAN 10
    print(f"\n--- Scenario 1: ARP broadcast from Trading Engine A (VLAN 10) ---")
    ports, method, vlan = sw.receive_frame(
        "Gi0/1", "AA:AA:AA:00:00:01", "FF:FF:FF:FF:FF:FF"
    )
    print(f"  Method: {method}, VLAN: {vlan}")
    print(f"  Reached ports: {ports}")
    print(f"  NOTE: Did NOT reach Gi0/3,Gi0/4 (VLAN 20) or Gi0/5 (VLAN 30)")

    # Scenario 2: Market data multicast on VLAN 20
    print(f"\n--- Scenario 2: Market data on VLAN 20 ---")
    ports, method, vlan = sw.receive_frame(
        "Gi0/3", "BB:BB:BB:00:00:01", "FF:FF:FF:FF:FF:FF"
    )
    print(f"  Method: {method}, VLAN: {vlan}")
    print(f"  Reached ports: {ports}")
    print(f"  NOTE: Isolated from VLAN 10 order traffic")

    # Scenario 3: Unicast after MAC learning
    print(f"\n--- Scenario 3: Unicast from Engine B -> Engine A (VLAN 10) ---")
    ports, method, vlan = sw.receive_frame(
        "Gi0/2", "AA:AA:AA:00:00:02", "AA:AA:AA:00:00:01"
    )
    print(f"  Method: {method}, VLAN: {vlan}")
    print(f"  Reached ports: {ports} (direct unicast, no flooding)")

    # Show forwarding log
    print(f"\nForwarding log ({len(sw.forwarded)} entries):")
    for entry in sw.forwarded:
        print(f"  {entry['ingress']} -> {entry['egress']}: "
              f"VLAN {entry['vlan']}, {entry['method']}, {entry['out_tag']}")
    print()


# ---------------------------------------------------------------------------
# DEMO 3: Frame Tagging and Untagging at Port Boundaries
# ---------------------------------------------------------------------------
def demo_tag_untag():
    """Show how frames are tagged/untagged as they cross port boundaries."""
    print("=" * 60)
    print("DEMO 3: Frame Tagging/Untagging at Port Boundaries")
    print("=" * 60)

    def frame_repr(src, dst, vlan_tag=None, payload="DATA"):
        """Return a visual representation of a frame."""
        if vlan_tag is not None:
            return (f"[Dst:{dst}][Src:{src}]"
                    f"[TPID:8100][VLAN:{vlan_tag}][0x0800][{payload}]")
        else:
            return f"[Dst:{dst}][Src:{src}][0x0800][{payload}]"

    src_mac = "AA:00:00:00:00:01"
    dst_mac = "BB:00:00:00:00:02"
    payload = "ORDER_SELL_500_MSFT"

    print("\nPath: Server (VLAN 10 access) -> Switch A -> Trunk -> Switch B"
          " -> Server (VLAN 10 access)\n")

    # Step 1: Server sends untagged frame
    step1 = frame_repr(src_mac, dst_mac, payload=payload)
    print(f"  Step 1 - Server sends (untagged):")
    print(f"    {step1}")

    # Step 2: Ingress access port adds VLAN tag internally
    step2 = frame_repr(src_mac, dst_mac, vlan_tag=10, payload=payload)
    print(f"\n  Step 2 - Switch A ingress (access port VLAN 10 adds tag):")
    print(f"    {step2}")

    # Step 3: Egress trunk port keeps 802.1Q tag
    print(f"\n  Step 3 - Switch A egress (trunk port, VLAN 10 != native):")
    print(f"    {step2}")
    print(f"    Frame goes on wire WITH 802.1Q tag")

    # Step 4: Switch B ingress trunk reads VLAN tag
    print(f"\n  Step 4 - Switch B ingress (trunk port reads VLAN 10 tag):")
    print(f"    {step2}")

    # Step 5: Egress access port strips VLAN tag
    step5 = frame_repr(src_mac, dst_mac, payload=payload)
    print(f"\n  Step 5 - Switch B egress (access port VLAN 10 strips tag):")
    print(f"    {step5}")
    print(f"    Destination server receives clean untagged frame")

    # Now show native VLAN behavior
    print(f"\n  --- Native VLAN Behavior on Trunk ---")
    print(f"  If VLAN 10 were the native VLAN on the trunk:")
    print(f"    Step 3 would send the frame UNTAGGED on the trunk")
    print(f"    Step 4 would assign untagged frame to native VLAN (10)")
    print(f"    Security risk: untagged frames can be double-tagged!")
    print()


# ---------------------------------------------------------------------------
# DEMO 4: Inter-VLAN Routing Requirement
# ---------------------------------------------------------------------------
def demo_inter_vlan_routing():
    """Show why inter-VLAN communication requires a router (Layer 3)."""
    print("=" * 60)
    print("DEMO 4: Inter-VLAN Routing Requirement")
    print("=" * 60)

    class Layer3Switch:
        """
        Simulates a Layer 3 switch performing inter-VLAN routing.
        Each VLAN has a Switch Virtual Interface (SVI) with an IP.
        """

        def __init__(self):
            self.vlan_subnets = {}   # vlan_id -> {"network", "gateway"}
            self.host_table = {}     # ip -> {"mac", "vlan", "port"}
            self.routed_packets = []

        def add_vlan_svi(self, vlan_id, gateway_ip, network):
            self.vlan_subnets[vlan_id] = {
                "gateway": gateway_ip,
                "network": network,
            }

        def add_host(self, ip, mac, vlan_id, port):
            self.host_table[ip] = {
                "mac": mac, "vlan": vlan_id, "port": port,
            }

        def route_packet(self, src_ip, dst_ip):
            """Route a packet between VLANs."""
            if src_ip not in self.host_table:
                return f"ERROR: Unknown source {src_ip}"
            if dst_ip not in self.host_table:
                return f"ERROR: Unknown destination {dst_ip}"

            src = self.host_table[src_ip]
            dst = self.host_table[dst_ip]

            steps = []
            if src["vlan"] == dst["vlan"]:
                steps.append(f"Same VLAN ({src['vlan']}): Layer 2 switching")
                steps.append(f"  {src['port']} -> {dst['port']} (no routing)")
            else:
                src_gw = self.vlan_subnets[src["vlan"]]["gateway"]
                dst_gw = self.vlan_subnets[dst["vlan"]]["gateway"]
                steps.append(
                    f"Different VLANs: {src['vlan']} -> {dst['vlan']}")
                steps.append(f"  1. {src_ip} sends to gateway {src_gw}")
                steps.append(f"     (ARP for gateway MAC, frame stays in "
                             f"VLAN {src['vlan']})")
                steps.append(f"  2. L3 switch routes: VLAN {src['vlan']} -> "
                             f"VLAN {dst['vlan']}")
                steps.append(f"     (Lookup routing table, decrement TTL)")
                steps.append(f"  3. Switch sends to {dst_ip} via "
                             f"VLAN {dst['vlan']}")
                steps.append(f"     (ARP for destination MAC in "
                             f"VLAN {dst['vlan']})")
                steps.append(f"  LATENCY COST: routing adds ~1-3us vs "
                             f"pure L2 switching")

            self.routed_packets.append({
                "src": src_ip, "dst": dst_ip,
                "src_vlan": src["vlan"], "dst_vlan": dst["vlan"],
            })
            return "\n".join(steps)

    l3sw = Layer3Switch()

    # Setup: typical trading floor network
    l3sw.add_vlan_svi(10, "10.10.10.1", "10.10.10.0/24")   # Order Entry
    l3sw.add_vlan_svi(20, "10.10.20.1", "10.10.20.0/24")   # Market Data
    l3sw.add_vlan_svi(30, "10.10.30.1", "10.10.30.0/24")   # Risk/Management

    l3sw.add_host("10.10.10.10", "AA:00:00:00:10:01", 10, "Gi0/1")
    l3sw.add_host("10.10.10.11", "AA:00:00:00:10:02", 10, "Gi0/2")
    l3sw.add_host("10.10.20.10", "BB:00:00:00:20:01", 20, "Gi0/3")
    l3sw.add_host("10.10.30.10", "CC:00:00:00:30:01", 30, "Gi0/5")

    print(f"\nNetwork layout:")
    print(f"  VLAN 10 (Order Entry):  10.10.10.0/24, GW 10.10.10.1")
    print(f"  VLAN 20 (Market Data):  10.10.20.0/24, GW 10.10.20.1")
    print(f"  VLAN 30 (Risk/Mgmt):    10.10.30.0/24, GW 10.10.30.1")

    # Case 1: Same VLAN communication
    print(f"\n--- Case 1: Engine A -> Engine B (same VLAN 10) ---")
    result = l3sw.route_packet("10.10.10.10", "10.10.10.11")
    print(f"  {result}")

    # Case 2: Cross-VLAN communication
    print(f"\n--- Case 2: Engine A -> Market Data (VLAN 10 -> 20) ---")
    result = l3sw.route_packet("10.10.10.10", "10.10.20.10")
    print(f"  {result}")

    # Case 3: Risk system checking order engine
    print(f"\n--- Case 3: Risk -> Order Engine (VLAN 30 -> 10) ---")
    result = l3sw.route_packet("10.10.30.10", "10.10.10.10")
    print(f"  {result}")

    print(f"\n  HFT Consideration: Inter-VLAN routing adds latency.")
    print(f"  Some firms use Layer 2 only for the critical path and")
    print(f"  reserve inter-VLAN routing for non-latency-sensitive flows.")
    print()


# ---------------------------------------------------------------------------
# DEMO 5: Native VLAN and Double-Tagging Attack
# ---------------------------------------------------------------------------
def demo_double_tagging():
    """Simulate a VLAN hopping double-tagging attack."""
    print("=" * 60)
    print("DEMO 5: Native VLAN Behavior and Double-Tagging Attack")
    print("=" * 60)

    def build_double_tagged_frame(dst_mac, src_mac, outer_vlan, inner_vlan,
                                  ethertype=0x0800, payload=b""):
        """Build a frame with two 802.1Q tags (double-tagged)."""
        dst = bytes(int(b, 16) for b in dst_mac.split(":"))
        src = bytes(int(b, 16) for b in src_mac.split(":"))

        tpid = 0x8100
        outer_tci = outer_vlan & 0x0FFF
        inner_tci = inner_vlan & 0x0FFF

        frame = struct.pack("!6s6sHHHHH",
                            dst, src,
                            tpid, outer_tci,   # outer 802.1Q tag
                            tpid, inner_tci,   # inner 802.1Q tag
                            ethertype) + payload
        return frame

    def parse_tags(frame):
        """Parse all 802.1Q tags from a frame."""
        offset = 12  # skip MACs
        tags = []
        while offset < len(frame) - 1:
            tpid = struct.unpack("!H", frame[offset:offset + 2])[0]
            if tpid == 0x8100:
                tci = struct.unpack("!H", frame[offset + 2:offset + 4])[0]
                tags.append(tci & 0x0FFF)
                offset += 4
            else:
                break
        return tags

    # Attack scenario
    attacker_mac = "EE:EE:EE:00:00:01"
    victim_mac = "DD:DD:DD:00:00:01"
    native_vlan = 1     # default native VLAN (misconfigured!)
    target_vlan = 100   # victim's VLAN (order entry network)

    print(f"\n  Attack setup:")
    print(f"    Attacker on access port, VLAN {native_vlan} (native VLAN)")
    print(f"    Victim on VLAN {target_vlan} (order entry)")
    print(f"    Trunk native VLAN = {native_vlan} (MISCONFIGURED!)")

    # Step 1: Attacker crafts double-tagged frame
    attack_frame = build_double_tagged_frame(
        dst_mac=victim_mac,
        src_mac=attacker_mac,
        outer_vlan=native_vlan,
        inner_vlan=target_vlan,
        payload=b"MALICIOUS_CANCEL_ALL_ORDERS"
    )

    tags = parse_tags(attack_frame)
    print(f"\n  Step 1 - Attacker sends double-tagged frame:")
    print(f"    Tags found: {tags}")
    print(f"    Outer tag: VLAN {tags[0]} (native VLAN)")
    print(f"    Inner tag: VLAN {tags[1]} (target VLAN)")
    print(f"    Frame hex: {attack_frame[:26].hex()}...")

    # Step 2: First switch processes -- strips outer tag (native VLAN)
    print(f"\n  Step 2 - Switch A (ingress) processes frame:")
    print(f"    Outer tag = native VLAN {native_vlan} -> STRIP IT")
    # Simulate stripping outer tag: remove bytes 12-15 (first 802.1Q tag)
    after_strip = attack_frame[:12] + attack_frame[16:]
    remaining_tags = parse_tags(after_strip)
    print(f"    Remaining tags: {remaining_tags}")
    print(f"    Switch forwards frame over trunk with inner tag intact")

    # Step 3: Second switch receives
    print(f"\n  Step 3 - Switch B (receives on trunk):")
    print(f"    Sees VLAN tag: {remaining_tags[0]}")
    print(f"    Delivers to VLAN {remaining_tags[0]} ports!")
    print(f"    ATTACK SUCCESS: Frame reached VLAN {target_vlan}")

    # Mitigation
    print(f"\n  Mitigations:")
    mitigations = [
        "1. Change native VLAN to unused VLAN (e.g., VLAN 999)",
        "2. Tag native VLAN explicitly: 'vlan dot1q tag native'",
        "3. Disable DTP (Dynamic Trunking Protocol) on access ports",
        "4. Put unused ports in a black-hole VLAN and shut them down",
        "5. Use private VLANs for additional isolation",
        "6. Enable DHCP snooping and dynamic ARP inspection",
    ]
    for m in mitigations:
        print(f"    {m}")

    # Show the fix
    print(f"\n  With proper native VLAN (999, not used by attacker):")
    print(f"    Outer tag VLAN 1 != native VLAN 999")
    print(f"    Switch treats frame as tagged traffic for VLAN 1")
    print(f"    Inner tag is payload, NOT processed as a tag")
    print(f"    Attack FAILS")
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 10: VLANs AND TRUNKING (802.1Q)")
    print("=" * 60 + "\n")

    demo_build_8021q_frame()
    demo_vlan_switch()
    demo_tag_untag()
    demo_inter_vlan_routing()
    demo_double_tagging()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. VLANs segment broadcast domains on a single physical switch.
       In HFT, this isolates order traffic from market data and
       prevents broadcast storms from causing jitter.

    2. 802.1Q inserts a 4-byte tag (TPID 0x8100 + TCI) into Ethernet
       frames. The 12-bit VID supports up to 4094 VLANs. The 3-bit
       PCP field provides Layer 2 QoS for prioritizing trading traffic.

    3. Access ports carry one VLAN (untagged). Trunk ports carry
       multiple VLANs (tagged). Trading servers use access ports;
       switch interconnects use trunk ports.

    4. Native VLAN traffic is sent untagged on trunks -- this is a
       security risk. Always change native VLAN from default (VLAN 1)
       and explicitly tag it on trunk ports.

    5. Double-tagging attack exploits native VLAN to hop across VLANs.
       Mitigate by using a non-default native VLAN, tagging native
       VLAN, and disabling DTP on access ports.

    6. Inter-VLAN communication requires Layer 3 routing (router or
       L3 switch with SVIs). This adds 1-3us latency -- a critical
       consideration for HFT network design.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - IEEE 802.1Q-2014 — VLAN bridging: the 802.1Q tag, trunking, and the
#   native VLAN; PDF free via the IEEE GET program —
#   https://www.ieee802.org/1/pages/802.1Q-2014.html
# - NetworkLessons — VLAN Hopping: the switch-spoofing and double-tagging
#   attacks and the native-VLAN defense —
#   https://networklessons.com/cisco/ccnp-switch/vlan-hopping
# =============================================================================
