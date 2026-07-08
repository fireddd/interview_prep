"""
Day 35: IGMP - Internet Group Management Protocol
===================================================

Topics Covered:
    1. IGMP purpose (host-to-router signaling for multicast groups)
    2. IGMPv1 (query/report mechanism)
    3. IGMPv2 (leave group, max response time, group-specific queries)
    4. IGMPv3 (source filtering, SSM support)
    5. IGMP message format (8-byte structure)
    6. Querier election (lowest IP wins)
    7. IGMP snooping (switch-level multicast optimization)
    8. IGMP timers and their impact on convergence

=============================================================================
SECTION 1: IGMP OVERVIEW - HOST TO ROUTER SIGNALING
=============================================================================

IGMP (Internet Group Management Protocol) operates between hosts and their
local multicast router. It allows hosts to signal which multicast groups
they want to receive traffic for. Without IGMP, routers would have no way
to know which subnets have interested receivers.

    Key insight: IGMP is NOT a routing protocol. It does not determine
    how multicast traffic flows between routers (that is PIM's job).
    IGMP only manages the last hop -- the link between a router and
    the hosts on its directly-connected subnets.

    Multicast Traffic Flow:

    +-----------+       PIM/MSDP        +-----------+
    |  Source   | --------------------> |  Router A | (upstream)
    +-----------+                       +-----------+
                                             |
                                        IGMP | (last hop)
                                             |
                                    +--------+--------+
                                    |    LAN Switch    |
                                    +--+-----+-----+--+
                                       |     |     |
                                    +--+  +--+  +--+
                                    |H1|  |H2|  |H3|
                                    +--+  +--+  +--+
                                    Join  Join   --
                                  239.1.1.1  239.1.1.1

    H1 and H2 send IGMP Membership Reports to tell Router A they want
    traffic for group 239.1.1.1. Router A then requests the multicast
    tree from upstream via PIM. H3 sends nothing -- it receives nothing.

    IGMP operates at Layer 3 (IP protocol number 2). All IGMP messages
    are sent with TTL=1, ensuring they never leave the local subnet.

    INTERVIEW: Q: Why does IGMP use TTL=1?
    INTERVIEW: A: IGMP is strictly a local-subnet protocol. Setting TTL=1
        ensures that IGMP messages are never forwarded by a router to
        another network segment. The router itself processes the IGMP
        message and acts on it -- it does not relay it. This is a
        security and correctness measure: group membership is a
        per-subnet concern, and leaking IGMP messages could cause
        incorrect multicast forwarding elsewhere in the network.

    HFT Relevance:
    - Market data feeds (e.g., CME, Nasdaq, NYSE Arca) are distributed
      via IP multicast. Each feed is a separate multicast group.
    - A trading server must send IGMP joins for every feed it needs.
    - Join latency (time from IGMP report to first data packet) directly
      affects how quickly a firm can start receiving a new feed.
    - Typical join latency: 1-10ms on well-configured switches.


=============================================================================
SECTION 2: IGMP VERSIONS (v1, v2, v3 EVOLUTION)
=============================================================================

IGMPv1 (RFC 1112, 1989):
    - First standardized version.
    - Two message types: Membership Query and Membership Report.
    - Router periodically sends a General Query to 224.0.0.1 (all hosts).
    - Hosts respond with a Report for each group they belong to.
    - No explicit leave mechanism -- router relies on timeouts.
    - Report suppression: if a host sees another host's report for the
      same group, it suppresses its own (reduces traffic).

    Problem with IGMPv1:
    - No leave message means the router must wait for the group
      membership timeout (typically 260 seconds) before it stops
      forwarding. This wastes bandwidth for minutes after the last
      member leaves.

IGMPv2 (RFC 2236, 1997):
    - Adds Leave Group message (sent to 224.0.0.2, all-routers).
    - Adds Group-Specific Query (router can query a single group).
    - Adds Max Response Time field in queries (controls report delay).
    - Querier election: when multiple routers exist on a subnet, the
      one with the lowest IP address becomes the querier.
    - Leave processing: when a host sends Leave, the router sends a
      Group-Specific Query. If no one responds within the max response
      time, the router stops forwarding for that group.

    IGMPv2 Improvement:
    - Leave latency reduced from ~260s (timeout) to ~2-3 seconds
      (last member query interval).

IGMPv3 (RFC 3376, 2002):
    - Adds source filtering: hosts can specify they want traffic from
      specific sources only (INCLUDE mode) or from all sources except
      certain ones (EXCLUDE mode).
    - Reports sent to 224.0.0.22 (IGMPv3-capable routers).
    - Eliminates report suppression (every host reports independently).
    - Enables Source-Specific Multicast (SSM) -- critical for HFT.
    - Report format is variable-length (supports multiple group records
      in a single report).

    SSM (Source-Specific Multicast):
    - Uses the 232.0.0.0/8 address range.
    - Host specifies both group AND source: "I want 232.1.1.1 from
      source 10.0.0.5 only."
    - Eliminates the need for RP (Rendezvous Point) and shared trees.
    - Simpler, more secure, and more efficient.

    INTERVIEW: Q: Why is IGMPv3 preferred in HFT environments?
    INTERVIEW: A: IGMPv3 enables Source-Specific Multicast (SSM), which
        allows a trading server to subscribe to a specific source for a
        multicast group. This is critical because: (1) it prevents
        receiving unwanted traffic from rogue or misconfigured sources,
        (2) it eliminates the need for a Rendezvous Point (RP), reducing
        complexity and potential single points of failure, and (3) SSM
        trees are always shortest-path, minimizing latency. Exchange
        feeds typically specify both the multicast group and the source
        IP, making SSM a natural fit.


=============================================================================
SECTION 3: IGMP MESSAGE FORMAT
=============================================================================

IGMPv2 Message Format (8 bytes):

     0                   1                   2                   3
     0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |     Type      | Max Resp Time |          Checksum             |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                       Group Address                           |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+

    Type (8 bits):
        0x11 = Membership Query (General or Group-Specific)
        0x12 = IGMPv1 Membership Report
        0x16 = IGMPv2 Membership Report
        0x17 = Leave Group
        0x22 = IGMPv3 Membership Report

    Max Response Time (8 bits):
        - In 1/10ths of a second (0-255 -> 0-25.5 seconds).
        - Only meaningful in Query messages.
        - Hosts pick a random delay in [0, Max Response Time] before
          sending their report. This spreads reports over time to
          avoid an "implosion" of simultaneous responses.
        - Default: 100 (10 seconds).

    Checksum (16 bits):
        - Standard IP checksum over the 8-byte IGMP message.

    Group Address (32 bits):
        - For General Queries: 0.0.0.0
        - For Group-Specific Queries: the group being queried
        - For Reports: the group being joined
        - For Leaves: the group being left

    INTERVIEW: Q: How is the IGMP checksum calculated?
    INTERVIEW: A: The IGMP checksum uses the same algorithm as the IP
        header checksum: ones-complement sum of the 16-bit words in the
        message, then ones-complement of the result. For IGMPv2, this
        is computed over the 8-byte message. The checksum field is set
        to zero before computation. This is a simple error-detection
        mechanism, not a security feature.


=============================================================================
SECTION 4: IGMP SNOOPING
=============================================================================

IGMP Snooping is a Layer 2 switch optimization. Without it, a switch
treats all multicast traffic as broadcast -- flooding it to every port.
With snooping, the switch inspects IGMP messages passing through it and
builds a table mapping multicast groups to specific switch ports.

    Without IGMP Snooping:

    +----------------------------------------------+
    |              Layer 2 Switch                   |
    |  Multicast frame for 239.1.1.1 arrives       |
    |  Switch has no group info -> FLOOD to ALL     |
    +---+------+------+------+------+------+-------+
        |      |      |      |      |      |
       P1     P2     P3     P4     P5     P6
       H1     H2     H3     H4     H5     H6
      Want   Want    --     --     --     --
      239.x  239.x

    Result: H3-H6 receive unwanted multicast traffic.
    They must process and discard it, wasting CPU and bandwidth.


    With IGMP Snooping:

    +----------------------------------------------+
    |              Layer 2 Switch                   |
    |  Snooping Table:                              |
    |    239.1.1.1 -> {P1, P2, P7(router)}         |
    |  Multicast for 239.1.1.1 -> forward to       |
    |    P1, P2, P7 ONLY                            |
    +---+------+------+------+------+------+-------+
        |      |      |      |      |      |
       P1     P2     P3     P4     P5     P6
       H1     H2     H3     H4     H5     H6
      Want   Want    --     --     --     --

    Result: Only H1 and H2 (and the router port) receive the traffic.
    H3-H6 are completely shielded.

    How Snooping Works:
    1. Switch intercepts IGMP Join/Report messages from hosts.
    2. Extracts the multicast group address and the source port.
    3. Adds the (group -> port) mapping to its snooping table.
    4. When a Leave is seen, the switch may send a Group-Specific
       Query on that port to confirm no other host on the port
       still wants the group.
    5. The router port (mrouter port) is learned by observing IGMP
       Queries or PIM Hellos. All multicast traffic is always
       forwarded to the mrouter port.

    INTERVIEW: Q: Why is IGMP snooping critical in HFT data centers?
    INTERVIEW: A: Without snooping, every server on the VLAN receives
        every multicast feed, even feeds it has not subscribed to.
        In a market data environment, this can mean hundreds of
        megabits or gigabits of unwanted traffic per server. This
        wastes NIC bandwidth, triggers unnecessary interrupts, and
        can increase latency for the feeds the server actually cares
        about. IGMP snooping ensures each server only receives the
        specific market data feeds it has joined, dramatically
        reducing noise and CPU overhead. Most managed switches
        (Arista, Cisco Nexus) support IGMP snooping and it is
        typically enabled by default.

    Fast Leave (Immediate Leave):
    - Some switches support "fast leave" where the switch removes
      the port from the snooping table immediately upon receiving
      a Leave message, without sending a Group-Specific Query.
    - Safe only when there is exactly one host per port (common
      with servers directly connected to top-of-rack switches).
    - Reduces leave latency from ~2-3 seconds to near-zero.


=============================================================================
SECTION 5: IGMP TIMERS AND QUERIER ELECTION
=============================================================================

Key IGMP Timers:

    Timer                      Default     Purpose
    -------------------------  ----------  ----------------------------------
    Query Interval             125 sec     How often the querier sends
                                           General Queries
    Query Response Interval    10 sec      Max time hosts have to respond
                                           (Max Response Time field)
    Group Membership Interval  260 sec     Time before a group is declared
                                           dead if no reports received
                                           (= 2 * Query Interval + Response)
    Last Member Query Interval 1 sec       Interval between Group-Specific
                                           Queries after a Leave
    Last Member Query Count    2           Number of Group-Specific Queries
                                           sent after a Leave
    Other Querier Present      255 sec     Time before a non-querier assumes
                                           the querier is dead

    Group Membership Interval = (Robustness * Query Interval) + Query Response
                              = (2 * 125) + 10 = 260 seconds

    INTERVIEW: Q: How would you tune IGMP timers for an HFT environment?
    INTERVIEW: A: The defaults are designed for general-purpose networks
        and are far too slow for HFT. Typical HFT tuning: (1) Reduce
        Query Interval to 30-60 seconds for faster detection of dead
        queriers, (2) Reduce Last Member Query Interval to 100-500ms
        for faster leave processing, (3) Reduce Query Response Interval
        to 1-3 seconds to tighten membership tracking. However, be
        careful not to reduce timers so aggressively that normal packet
        loss causes false group removals. A robustness variable of 2-3
        combined with shorter intervals gives a good balance.

Querier Election:
    - When multiple IGMP-capable routers exist on the same subnet,
      they all initially act as queriers.
    - Each router sends General Queries with its source IP.
    - A router that sees a query from a LOWER IP address stops being
      the querier and becomes a "non-querier."
    - The router with the lowest IP wins and becomes the sole querier.
    - Non-queriers set the Other Querier Present timer. If it expires
      without seeing a query, they resume querier duties (failover).

    INTERVIEW: Q: What happens if the IGMP querier fails in a multi-
        router subnet?
    INTERVIEW: A: Non-querier routers monitor for General Queries. If
        the Other Querier Present timer (default 255 seconds) expires
        without receiving a query, all non-queriers resume sending
        queries and a new election occurs. The new lowest-IP router
        wins. During the failover window, hosts retain their group
        memberships (they do not time out for 260 seconds by default),
        so there is typically no traffic loss. However, 255 seconds
        of potential detection delay is too slow for HFT -- firms
        often reduce this timer or use router redundancy protocols
        (VRRP, HSRP) to provide sub-second failover.


=============================================================================
SECTION 6: HFT AND IGMP
=============================================================================

    Critical HFT Considerations:

    1. Join Latency: Time from IGMP Membership Report to receiving the
       first multicast packet. Affected by: switch snooping update speed,
       router PIM join propagation, and upstream multicast tree setup.
       On a warm tree (source already active), join latency is typically
       under 5ms on a well-tuned network.

    2. Leave Latency: Time from Leave Group to traffic actually stopping.
       With fast-leave enabled, this can be near-instantaneous. Without
       it, the router's Last Member Query process takes ~2 seconds.
       Fast leave matters when a server is shutting down or failing
       over -- you do not want stale multicast traffic consuming
       bandwidth on the old path.

    3. Multicast Feed Management: HFT servers subscribe to many feeds
       simultaneously (sometimes 50-100+ groups per server). Efficient
       IGMP processing at the NIC and kernel level is essential.
       Some NICs (Solarflare, Mellanox) support hardware-accelerated
       multicast filtering, so only subscribed groups reach the host
       CPU.

    4. Redundancy: Exchange feeds often provide two copies of the same
       data on different multicast groups (Line A and Line B). The
       trading system joins both and arbitrates between them. IGMP
       must handle rapid joins and leaves as feeds fail over.

    5. IGMP and Kernel Bypass: When using kernel bypass (ef_vi, DPDK),
       the application may need to handle IGMP signaling itself or
       rely on the kernel to maintain group memberships while the
       bypass stack handles data-plane traffic. Some bypass stacks
       implement their own IGMP to avoid kernel involvement entirely.

    INTERVIEW: Q: A trading firm notices that after a network failover,
        it takes 3 minutes to start receiving market data on the backup
        path. What IGMP-related issues could cause this?
    INTERVIEW: A: Several possibilities: (1) The Group Membership
        Interval on the backup router is set to the default 260 seconds,
        meaning it takes that long for old state to expire and new state
        to be established. (2) The IGMP querier on the backup segment
        may not have been elected yet (Other Querier Present timer
        default is 255 seconds). (3) The switch on the backup path
        may not have snooping entries, requiring a General Query cycle
        before the switch learns port mappings. Fix: pre-configure
        static IGMP joins on the backup path, reduce timer values,
        and ensure snooping tables are populated proactively.
"""

import struct
import socket
import time
import random


# =============================================================================
# DEMO 1: Parse IGMP Message Format
# =============================================================================

def demo_1_igmp_message_format():
    """Parse and display IGMP message fields using struct."""
    print("=" * 70)
    print("DEMO 1: IGMP Message Format -- Parsing with struct")
    print("=" * 70)

    # IGMP message type codes
    IGMP_TYPES = {
        0x11: "Membership Query",
        0x12: "IGMPv1 Membership Report",
        0x16: "IGMPv2 Membership Report",
        0x17: "Leave Group",
        0x22: "IGMPv3 Membership Report",
    }

    def compute_igmp_checksum(data):
        """Compute IGMP checksum (ones-complement sum of 16-bit words)."""
        if len(data) % 2 != 0:
            data += b'\x00'
        total = 0
        for i in range(0, len(data), 2):
            word = (data[i] << 8) + data[i + 1]
            total += word
        while total >> 16:
            total = (total & 0xFFFF) + (total >> 16)
        return ~total & 0xFFFF

    def build_igmp_message(msg_type, max_resp_time, group_ip_str):
        """Build a raw 8-byte IGMP message."""
        group_ip = socket.inet_aton(group_ip_str)
        # Pack with checksum = 0 first
        partial = struct.pack("!BBH4s", msg_type, max_resp_time, 0, group_ip)
        checksum = compute_igmp_checksum(partial)
        return struct.pack("!BBH4s", msg_type, max_resp_time, checksum, group_ip)

    def parse_igmp_message(data):
        """Parse an 8-byte IGMP message and return fields."""
        msg_type, max_resp, checksum, group_raw = struct.unpack("!BBH4s", data)
        group_ip = socket.inet_ntoa(group_raw)
        type_name = IGMP_TYPES.get(msg_type, f"Unknown (0x{msg_type:02x})")
        max_resp_sec = max_resp / 10.0
        return {
            "type": msg_type,
            "type_name": type_name,
            "max_response_time": max_resp,
            "max_response_sec": max_resp_sec,
            "checksum": checksum,
            "group_address": group_ip,
        }

    # Build and parse various IGMP messages
    test_messages = [
        (0x11, 100, "0.0.0.0",       "General Query (router -> all hosts)"),
        (0x11,  10, "239.1.1.1",     "Group-Specific Query (after Leave)"),
        (0x16,   0, "239.1.1.1",     "IGMPv2 Join for 239.1.1.1"),
        (0x16,   0, "239.255.0.100", "IGMPv2 Join for 239.255.0.100"),
        (0x17,   0, "239.1.1.1",     "Leave Group 239.1.1.1"),
        (0x12,   0, "239.10.20.30",  "IGMPv1 Report (legacy)"),
    ]

    print(f"\n{'Description':<42} {'Type':<8} {'MaxResp':<8} "
          f"{'Chksum':<10} {'Group Address'}")
    print("-" * 70)

    for msg_type, max_resp, group_ip, description in test_messages:
        raw = build_igmp_message(msg_type, max_resp, group_ip)
        parsed = parse_igmp_message(raw)

        # Verify checksum
        verify = compute_igmp_checksum(raw)

        print(f"{description:<42} 0x{parsed['type']:02x}   "
              f"{parsed['max_response_sec']:>4.1f}s   "
              f"0x{parsed['checksum']:04x}   {parsed['group_address']}")

    # Show raw bytes of one message
    sample = build_igmp_message(0x16, 0, "239.1.1.1")
    print(f"\nRaw bytes of IGMPv2 Join for 239.1.1.1:")
    print(f"  Hex:    {sample.hex()}")
    print(f"  Bytes:  {' '.join(f'{b:02x}' for b in sample)}")
    print(f"  Length: {len(sample)} bytes (fixed for IGMPv2)")

    # Show the 8-byte layout
    print(f"\n  Byte layout:")
    print(f"    [0]    Type:          0x{sample[0]:02x} (IGMPv2 Membership Report)")
    print(f"    [1]    Max Resp Time: 0x{sample[1]:02x} ({sample[1] / 10.0:.1f} seconds)")
    print(f"    [2:4]  Checksum:      0x{sample[2]:02x}{sample[3]:02x}")
    print(f"    [4:8]  Group Address: {socket.inet_ntoa(sample[4:8])}")
    print()


# =============================================================================
# DEMO 2: IGMP State Machine Simulation
# =============================================================================

def demo_2_igmp_state_machine():
    """Simulate the IGMP host-side state machine for group membership."""
    print("=" * 70)
    print("DEMO 2: IGMP Host-Side State Machine Simulation")
    print("=" * 70)

    # IGMPv2 host-side state machine per group:
    #
    #   States:
    #     NON_MEMBER      -- host is not a member of the group
    #     DELAYING_MEMBER  -- host is a member, report timer is running
    #     IDLE_MEMBER      -- host is a member, no pending report
    #
    #   Transitions:
    #     NON_MEMBER -> DELAYING_MEMBER : application joins group
    #     DELAYING_MEMBER -> IDLE_MEMBER : report timer fires (report sent)
    #     IDLE_MEMBER -> DELAYING_MEMBER : query received (restart timer)
    #     DELAYING_MEMBER -> NON_MEMBER  : application leaves group
    #     IDLE_MEMBER -> NON_MEMBER      : application leaves group

    class IGMPHostState:
        NON_MEMBER = "NON_MEMBER"
        DELAYING_MEMBER = "DELAYING_MEMBER"
        IDLE_MEMBER = "IDLE_MEMBER"

        def __init__(self, host_id, group):
            self.host_id = host_id
            self.group = group
            self.state = self.NON_MEMBER
            self.report_timer = 0
            self.log = []

        def _transition(self, new_state, reason):
            old = self.state
            self.state = new_state
            entry = f"  [{self.host_id}] {old} -> {new_state} ({reason})"
            self.log.append(entry)

        def join_group(self):
            if self.state == self.NON_MEMBER:
                self.report_timer = random.uniform(0, 10.0)
                self._transition(self.DELAYING_MEMBER,
                                 f"app join, timer={self.report_timer:.1f}s")
                return f"Send unsolicited Report for {self.group}"
            return "Already a member"

        def leave_group(self):
            if self.state != self.NON_MEMBER:
                old_state = self.state
                self._transition(self.NON_MEMBER, "app leave")
                return f"Send Leave for {self.group}"
            return "Not a member"

        def query_received(self, max_response_time):
            if self.state == self.IDLE_MEMBER:
                self.report_timer = random.uniform(0, max_response_time)
                self._transition(self.DELAYING_MEMBER,
                                 f"query rx, timer={self.report_timer:.1f}s")
                return "Timer started"
            elif self.state == self.DELAYING_MEMBER:
                new_timer = random.uniform(0, max_response_time)
                if new_timer < self.report_timer:
                    self.report_timer = new_timer
                return f"Timer adjusted to {self.report_timer:.1f}s"
            return "Not a member, ignoring query"

        def timer_expired(self):
            if self.state == self.DELAYING_MEMBER:
                self._transition(self.IDLE_MEMBER, "report timer expired")
                return f"Send Report for {self.group}"
            return "No timer running"

        def report_heard(self):
            """Another host on the subnet sent a report for this group."""
            if self.state == self.DELAYING_MEMBER:
                self.report_timer = 0
                self._transition(self.IDLE_MEMBER, "report suppressed (heard another)")
                return "Cancelled own report (suppression)"
            return "No effect"

    # Simulate a scenario with two hosts
    random.seed(42)

    h1 = IGMPHostState("Host-A", "239.1.1.1")
    h2 = IGMPHostState("Host-B", "239.1.1.1")

    print("\n--- Scenario: Two hosts joining the same group ---\n")

    events = [
        ("t=0s",  "Host-A joins 239.1.1.1",        lambda: h1.join_group()),
        ("t=1s",  "Host-B joins 239.1.1.1",        lambda: h2.join_group()),
        ("t=3s",  "Host-A report timer expires",   lambda: h1.timer_expired()),
        ("t=3s",  "Host-B hears Host-A report",    lambda: h2.report_heard()),
        ("t=125s","Router sends General Query",     lambda: (h1.query_received(10.0),
                                                             h2.query_received(10.0))),
        ("t=130s","Host-A report timer expires",   lambda: h1.timer_expired()),
        ("t=130s","Host-B hears Host-A report",    lambda: h2.report_heard()),
        ("t=200s","Host-B leaves 239.1.1.1",       lambda: h2.leave_group()),
        ("t=200s","Router sends Group-Specific Q", lambda: h1.query_received(1.0)),
        ("t=201s","Host-A report timer expires",   lambda: h1.timer_expired()),
        ("t=300s","Host-A leaves 239.1.1.1",       lambda: h1.leave_group()),
    ]

    for timestamp, description, action in events:
        result = action()
        if isinstance(result, tuple):
            result_str = "; ".join(str(r) for r in result)
        else:
            result_str = str(result)
        print(f"  {timestamp:<8} {description:<38} -> {result_str}")

    print("\n--- State Transition Log ---")
    for entry in h1.log + h2.log:
        print(entry)

    # Show the state machine diagram
    print("\n--- IGMPv2 Host State Machine ---")
    print("""
    +-------------+   join_group()   +-------------------+
    |             | ---------------> |                   |
    | NON_MEMBER  |                  | DELAYING_MEMBER   |
    |             | <--------------- | (report timer on) |
    +-------------+   leave_group()  +-------------------+
                                        |           ^
                            timer fires |           | query received
                                        v           |
                                     +-------------------+
                                     |                   |
                                     |   IDLE_MEMBER     |
                                     | (no pending timer)|
                                     +-------------------+
                                        |
                                        | leave_group()
                                        v
                                     +-------------+
                                     | NON_MEMBER  |
                                     +-------------+
    """)
    print()


# =============================================================================
# DEMO 3: IGMP Snooping Simulation
# =============================================================================

def demo_3_igmp_snooping():
    """Simulate a switch performing IGMP snooping."""
    print("=" * 70)
    print("DEMO 3: IGMP Snooping -- Switch Forwarding Table Simulation")
    print("=" * 70)

    class SnoopingSwitch:
        def __init__(self, name, num_ports):
            self.name = name
            self.num_ports = num_ports
            # group -> set of ports
            self.snooping_table = {}
            # port(s) where the multicast router is connected
            self.mrouter_ports = set()
            self.log = []

        def _log(self, msg):
            self.log.append(msg)

        def detect_mrouter(self, port, reason):
            """Mark a port as an mrouter port (router detected)."""
            self.mrouter_ports.add(port)
            self._log(f"  Mrouter detected on port {port} ({reason})")

        def process_join(self, port, group):
            """Process an IGMP Join/Report seen on a port."""
            if group not in self.snooping_table:
                self.snooping_table[group] = set()
            self.snooping_table[group].add(port)
            self._log(f"  JOIN: port {port} -> group {group}")

        def process_leave(self, port, group, fast_leave=False):
            """Process an IGMP Leave seen on a port."""
            if group in self.snooping_table:
                if fast_leave:
                    self.snooping_table[group].discard(port)
                    self._log(f"  LEAVE (fast): port {port} removed from {group}")
                    if not self.snooping_table[group]:
                        del self.snooping_table[group]
                        self._log(f"  Group {group} removed (no members)")
                else:
                    self._log(f"  LEAVE: port {port} for {group} "
                              f"(sending Group-Specific Query, waiting...)")
                    # In reality, switch would query and wait for response.
                    # Simulate: remove after timeout
                    self.snooping_table[group].discard(port)
                    if not self.snooping_table[group]:
                        del self.snooping_table[group]

        def get_forward_ports(self, group):
            """Determine which ports to forward multicast traffic to."""
            ports = set(self.snooping_table.get(group, set()))
            ports |= self.mrouter_ports  # always include router port
            return ports

        def print_table(self):
            """Display the snooping table."""
            print(f"\n  Snooping Table for {self.name}:")
            print(f"  {'Group':<20} {'Ports':<30} {'+ Mrouter Ports'}")
            print(f"  {'-' * 65}")
            if not self.snooping_table:
                print(f"  (empty)")
            for group, ports in sorted(self.snooping_table.items()):
                port_str = ", ".join(f"P{p}" for p in sorted(ports))
                mrouter_str = ", ".join(f"P{p}" for p in sorted(self.mrouter_ports))
                print(f"  {group:<20} {port_str:<30} {mrouter_str}")

    # Create a switch with 8 ports
    sw = SnoopingSwitch("TOR-Switch-1", 8)

    print("\n--- Scenario: Market Data Switch with Multiple Feeds ---\n")

    # Step 1: Router detected on port 8
    print("Step 1: Router detected on port 8 (IGMP Query received)")
    sw.detect_mrouter(8, "IGMP General Query seen")
    sw.print_table()

    # Step 2: Hosts join various groups
    print("\nStep 2: Trading servers join market data feeds")
    joins = [
        (1, "239.1.1.1",   "Server-1 joins CME ES feed"),
        (1, "239.1.1.2",   "Server-1 joins CME NQ feed"),
        (2, "239.1.1.1",   "Server-2 joins CME ES feed"),
        (3, "239.1.1.1",   "Server-3 joins CME ES feed"),
        (3, "239.2.1.1",   "Server-3 joins NYSE Arca feed"),
        (4, "239.2.1.1",   "Server-4 joins NYSE Arca feed"),
        (5, "239.3.1.1",   "Server-5 joins Nasdaq ITCH feed"),
    ]
    for port, group, desc in joins:
        print(f"  {desc}")
        sw.process_join(port, group)
    sw.print_table()

    # Step 3: Show forwarding decisions
    print("\nStep 3: Forwarding decisions for incoming multicast")
    test_groups = ["239.1.1.1", "239.1.1.2", "239.2.1.1", "239.3.1.1", "239.9.9.9"]
    for group in test_groups:
        fwd_ports = sw.get_forward_ports(group)
        port_str = ", ".join(f"P{p}" for p in sorted(fwd_ports))
        status = "FORWARD" if fwd_ports - sw.mrouter_ports else "mrouter only"
        print(f"  {group} -> {port_str:<25} [{status}]")

    # Step 4: Server leaves a group (fast leave)
    print("\nStep 4: Server-3 leaves CME ES feed (fast leave enabled)")
    sw.process_leave(3, "239.1.1.1", fast_leave=True)
    sw.print_table()

    # Step 5: Show bandwidth savings
    print("\nStep 5: Bandwidth savings analysis")
    total_ports = sw.num_ports
    for group in ["239.1.1.1", "239.2.1.1", "239.3.1.1"]:
        fwd_ports = sw.get_forward_ports(group)
        member_ports = len(fwd_ports)
        saved_ports = total_ports - member_ports
        savings_pct = (saved_ports / total_ports) * 100
        print(f"  {group}: forwarding to {member_ports}/{total_ports} ports "
              f"({savings_pct:.0f}% bandwidth saved vs flooding)")

    # Show log
    print("\n--- Switch Event Log ---")
    for entry in sw.log:
        print(entry)
    print()


# =============================================================================
# DEMO 4: IGMPv2 vs IGMPv3 Feature Comparison
# =============================================================================

def demo_4_igmpv2_vs_v3():
    """Compare IGMPv2 and IGMPv3 features in detail."""
    print("=" * 70)
    print("DEMO 4: IGMPv2 vs IGMPv3 Feature Comparison")
    print("=" * 70)

    features = [
        ("RFC",
         "RFC 2236 (1997)",
         "RFC 3376 (2002)"),
        ("Source Filtering",
         "No -- joins entire group",
         "Yes -- INCLUDE/EXCLUDE mode per source"),
        ("SSM Support",
         "No",
         "Yes -- enables 232.0.0.0/8 with specific sources"),
        ("Leave Mechanism",
         "Leave Group msg to 224.0.0.2",
         "State-change report to 224.0.0.22"),
        ("Report Destination",
         "Group address being joined",
         "224.0.0.22 (all IGMPv3 routers)"),
        ("Report Suppression",
         "Yes -- host suppresses if it hears another",
         "No -- every host reports independently"),
        ("Message Format",
         "Fixed 8 bytes",
         "Variable length (multiple group records)"),
        ("Group-Specific Query",
         "Yes",
         "Yes, plus Group-and-Source-Specific Query"),
        ("Backward Compatibility",
         "Compatible with IGMPv1",
         "Compatible with IGMPv1 and IGMPv2"),
        ("RP Requirement",
         "Yes (for ASM, via PIM-SM)",
         "No (SSM uses shortest-path trees only)"),
        ("Security",
         "No source validation",
         "Source filtering prevents rogue sources"),
        ("HFT Suitability",
         "Adequate for simple setups",
         "Preferred -- SSM for exchange feeds"),
    ]

    print(f"\n  {'Feature':<28} {'IGMPv2':<32} {'IGMPv3'}")
    print(f"  {'=' * 92}")

    for feature, v2, v3 in features:
        # Handle long lines by wrapping
        print(f"  {feature:<28} {v2:<32} {v3}")

    # Demonstrate source filtering concepts
    print("\n--- IGMPv3 Source Filtering Modes ---")
    print("""
    INCLUDE Mode:
      Host says: "I want group G from sources {S1, S2} ONLY"
      Router forwards traffic for G only from S1 and S2.
      Any other source sending to G is filtered out.

      Example: Join 239.1.1.1 INCLUDE {10.0.0.5}
        -> Only receive CME market data from primary source 10.0.0.5
        -> Ignore any other source sending to 239.1.1.1

    EXCLUDE Mode:
      Host says: "I want group G from ALL sources EXCEPT {S3}"
      Router forwards traffic for G from every source except S3.

      Example: Join 239.1.1.1 EXCLUDE {10.0.0.99}
        -> Receive from all sources except the known-bad 10.0.0.99
        -> Useful for blocking misbehaving sources

    SSM (Source-Specific Multicast):
      Uses INCLUDE mode exclusively with 232.0.0.0/8 range.
      Application calls: setsockopt(IP_ADD_SOURCE_MEMBERSHIP)
      instead of: setsockopt(IP_ADD_MEMBERSHIP)
    """)

    # Simulate join operations for both versions
    print("--- Simulated Join Operations ---\n")

    class IGMPv2Join:
        def __init__(self, group):
            self.group = group
            self.version = 2

        def __str__(self):
            return f"IGMPv2 Report: JOIN {self.group} (all sources)"

    class IGMPv3Join:
        def __init__(self, group, mode, sources):
            self.group = group
            self.mode = mode  # INCLUDE or EXCLUDE
            self.sources = sources
            self.version = 3

        def __str__(self):
            src_str = ", ".join(self.sources) if self.sources else "(none)"
            return (f"IGMPv3 Report: JOIN {self.group} "
                    f"{self.mode} {{{src_str}}}")

    v2_joins = [
        IGMPv2Join("239.1.1.1"),
        IGMPv2Join("239.1.1.2"),
    ]

    v3_joins = [
        IGMPv3Join("232.1.1.1", "INCLUDE", ["10.0.0.5"]),
        IGMPv3Join("232.1.1.2", "INCLUDE", ["10.0.0.5", "10.0.0.6"]),
        IGMPv3Join("239.1.1.1", "EXCLUDE", ["10.0.0.99"]),
    ]

    print("  IGMPv2 joins:")
    for j in v2_joins:
        print(f"    {j}")

    print("\n  IGMPv3 joins (with source filtering):")
    for j in v3_joins:
        print(f"    {j}")

    print(f"\n  [HFT Note] Exchange feeds specify both group and source IP.")
    print(f"  Using IGMPv3 SSM ensures you only receive from the legitimate")
    print(f"  exchange source, rejecting any traffic from other sources that")
    print(f"  might be misconfigured or malicious on the same group address.")
    print()


# =============================================================================
# DEMO 5: IGMP Querier Election Simulation
# =============================================================================

def demo_5_querier_election():
    """Simulate IGMP querier election among multiple routers."""
    print("=" * 70)
    print("DEMO 5: IGMP Querier Election -- Lowest IP Wins")
    print("=" * 70)

    class IGMPRouter:
        def __init__(self, name, ip_address):
            self.name = name
            self.ip = ip_address
            self.ip_int = struct.unpack("!I", socket.inet_aton(ip_address))[0]
            self.is_querier = True  # all start as querier
            self.other_querier_timer = 255  # seconds
            self.queries_sent = 0

        def receive_query(self, from_ip_str):
            """Process a query received from another router."""
            from_ip_int = struct.unpack("!I", socket.inet_aton(from_ip_str))[0]
            if from_ip_int < self.ip_int:
                self.is_querier = False
                self.other_querier_timer = 255
                return (f"{self.name} ({self.ip}): heard query from "
                        f"{from_ip_str} (lower IP) -> becoming NON-QUERIER")
            else:
                return (f"{self.name} ({self.ip}): heard query from "
                        f"{from_ip_str} (higher IP) -> staying QUERIER")

        def send_query(self):
            if self.is_querier:
                self.queries_sent += 1
                return self.ip
            return None

        def querier_timeout(self):
            """Called when other querier present timer expires."""
            if not self.is_querier:
                self.is_querier = True
                return (f"{self.name} ({self.ip}): querier timeout expired "
                        f"-> resuming QUERIER role")
            return None

    # Create multiple routers on the same subnet
    routers = [
        IGMPRouter("Router-A", "10.0.0.3"),
        IGMPRouter("Router-B", "10.0.0.1"),
        IGMPRouter("Router-C", "10.0.0.5"),
        IGMPRouter("Router-D", "10.0.0.2"),
    ]

    print("\n--- Initial State: All routers start as querier ---\n")
    print(f"  {'Router':<12} {'IP Address':<16} {'Is Querier'}")
    print(f"  {'-' * 42}")
    for r in routers:
        print(f"  {r.name:<12} {r.ip:<16} {r.is_querier}")

    # Round 1: All routers send queries simultaneously
    print("\n--- Round 1: All routers send General Queries ---\n")
    query_sources = []
    for r in routers:
        src = r.send_query()
        if src:
            query_sources.append(src)
            print(f"  {r.name} ({r.ip}) sends General Query")

    # Each router processes queries from all others
    print("\n--- Round 1: Processing received queries ---\n")
    for r in routers:
        for src in query_sources:
            if src != r.ip:
                result = r.receive_query(src)
                print(f"  {result}")

    # Show state after election
    print("\n--- State After Election ---\n")
    print(f"  {'Router':<12} {'IP Address':<16} {'Is Querier':<12} {'Role'}")
    print(f"  {'-' * 54}")
    elected_querier = None
    for r in routers:
        role = "QUERIER" if r.is_querier else "Non-Querier"
        print(f"  {r.name:<12} {r.ip:<16} {str(r.is_querier):<12} {role}")
        if r.is_querier:
            elected_querier = r

    if elected_querier:
        print(f"\n  Winner: {elected_querier.name} ({elected_querier.ip}) "
              f"-- lowest IP address on the subnet")

    # Simulate querier failure and re-election
    print("\n--- Scenario: Querier Failure and Re-election ---\n")
    if elected_querier:
        print(f"  {elected_querier.name} ({elected_querier.ip}) goes offline...")
        failed_router = elected_querier
        active_routers = [r for r in routers if r is not failed_router]

        # Non-queriers wait for Other Querier Present timer
        print(f"  Other routers wait for Other Querier Present timer (255s)...")
        print(f"  Timer expires -- no queries heard from {failed_router.ip}")
        print()

        for r in active_routers:
            result = r.querier_timeout()
            if result:
                print(f"  {result}")

        # New election among remaining routers
        print(f"\n  New election round among active routers:")
        new_sources = []
        for r in active_routers:
            src = r.send_query()
            if src:
                new_sources.append(src)

        for r in active_routers:
            for src in new_sources:
                if src != r.ip:
                    result = r.receive_query(src)
                    print(f"  {result}")

        print(f"\n  {'Router':<12} {'IP Address':<16} {'Status':<12} {'Role'}")
        print(f"  {'-' * 54}")
        print(f"  {failed_router.name:<12} {failed_router.ip:<16} "
              f"{'OFFLINE':<12} --")
        new_querier = None
        for r in active_routers:
            role = "QUERIER" if r.is_querier else "Non-Querier"
            print(f"  {r.name:<12} {r.ip:<16} {'Active':<12} {role}")
            if r.is_querier:
                new_querier = r

        if new_querier:
            print(f"\n  New querier: {new_querier.name} ({new_querier.ip})")
            print(f"  Failover time: ~255 seconds (default)")
            print(f"  [HFT Note] This 255-second failover is far too slow.")
            print(f"  HFT firms reduce Other Querier Present timer to 30-60s")
            print(f"  and use VRRP/HSRP for sub-second router failover.")

    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("  DAY 35: IGMP - INTERNET GROUP MANAGEMENT PROTOCOL")
    print("  Targeting: HRT, Jane Street, Jump Trading Interviews")
    print("=" * 70 + "\n")

    demo_1_igmp_message_format()
    demo_2_igmp_state_machine()
    demo_3_igmp_snooping()
    demo_4_igmpv2_vs_v3()
    demo_5_querier_election()

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. IGMP is the host-to-router signaling protocol for multicast group
       membership. It operates at Layer 3 (IP protocol 2) with TTL=1,
       strictly within the local subnet. Without IGMP, routers cannot
       know which subnets have interested multicast receivers.

    2. IGMPv2 added Leave Group messages and querier election. IGMPv3
       added source filtering (INCLUDE/EXCLUDE modes) enabling SSM
       (Source-Specific Multicast), which is the preferred mode for
       HFT market data feeds because it eliminates RP dependency and
       prevents traffic from unauthorized sources.

    3. IGMP snooping at the switch layer prevents multicast flooding.
       Without snooping, every port receives every multicast feed,
       wasting NIC bandwidth and CPU cycles. With snooping, each
       server receives only the feeds it has explicitly joined.

    4. Querier election uses a simple lowest-IP-wins rule. In HFT
       environments, the default failover timer (255 seconds) is
       unacceptably slow. Reduce timers and use VRRP/HSRP for
       sub-second router redundancy.

    5. IGMP join latency (time from report to first data packet)
       directly affects how fast a trading system can start receiving
       a new market data feed. On a warm multicast tree with proper
       snooping, this should be under 5ms.

    6. Fast Leave (immediate port removal on Leave message) eliminates
       the Group-Specific Query delay. It is safe in HFT environments
       where each switch port connects to exactly one server, and it
       reduces leave latency from seconds to near-zero.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 3376 — IGMPv3: source filtering (INCLUDE/EXCLUDE lists) that
#   makes SSM possible, plus the v3 message format and timers —
#   https://www.rfc-editor.org/rfc/rfc3376
# - RFC 2236 — IGMPv2: leave-group, group-specific queries, and the
#   max-response-time field this lesson dissects —
#   https://www.rfc-editor.org/rfc/rfc2236
# - RFC 4541 — Considerations for IGMP and MLD Snooping Switches: how
#   switches learn membership and prune multicast at the last hop —
#   https://www.rfc-editor.org/rfc/rfc4541
# =============================================================================
