"""
Exercise Day 35: IGMP (Internet Group Management Protocol)

IGMP is the protocol that enables hosts to join and leave multicast groups
on their local network. In HFT, multicast is the primary mechanism for
market data distribution -- exchanges like CME, NYSE, and OPRA all use
UDP multicast feeds. Understanding IGMP is essential because:

- Missed IGMP joins mean missed market data
- IGMP snooping misconfigurations cause feed gaps or floods
- Querier election failures can silently break multicast forwarding
- Source filtering (IGMPv3) controls which exchange sources you receive

This exercise covers IGMP message parsing, state machines, snooping tables,
querier election, and IGMPv3 source filtering.

Instructions:
1. Work through the QUIZ section first to test conceptual understanding.
2. Implement each exercise function following the TODO in its docstring.
3. Compare your implementations against the SOLUTIONS section.
4. Run this file to execute all solutions and verify correctness.
"""

import struct
import socket
import enum
import time
from typing import Dict, List, Set, Tuple, Optional
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# QUIZ SECTION
# =============================================================================
"""
Q1: Which IGMP version introduced the "Max Response Time" field to reduce
    leave latency?
    A) IGMPv1
    B) IGMPv2
    C) IGMPv3
    D) IGMP was always designed with Max Response Time

Q2: What is the IGMP message type code for a Membership Query?
    A) 0x11
    B) 0x12
    C) 0x16
    D) 0x17

Q3: What is the primary purpose of IGMP snooping?
    A) To encrypt multicast traffic between switches
    B) To allow switches to prune multicast traffic from ports that have
       no interested receivers
    C) To replace the multicast router's querier function
    D) To convert multicast traffic into unicast for each receiver

Q4: In IGMP querier election, which router becomes the querier?
    A) The router with the highest IP address
    B) The router with the lowest IP address
    C) The router that first sends a query
    D) The router with the longest uptime

Q5: In IGMPv3, what happens when a source filter is in EXCLUDE mode with
    an empty exclude list?
    A) No traffic is received for the group
    B) All sources for that group are received (equivalent to a full join)
    C) Only the first source to transmit is received
    D) The membership is considered invalid and dropped
"""

# =============================================================================
# QUIZ ANSWERS
# =============================================================================
"""
A1: B) IGMPv2
    IGMPv1 (RFC 1112) had no Max Response Time field -- it was fixed at 10
    seconds. IGMPv2 (RFC 2236) introduced a tunable Max Response Time field
    in the query message, allowing faster leave detection. In HFT, this
    matters because stale group memberships waste bandwidth.

A2: A) 0x11
    IGMP type 0x11 is Membership Query (used by both v2 and v3).
    0x12 is IGMPv1 Membership Report, 0x16 is IGMPv2 Membership Report,
    and 0x17 is IGMPv2 Leave Group. Knowing these codes is essential
    when parsing raw IGMP packets off a market data interface.

A3: B) To allow switches to prune multicast traffic from ports that have
       no interested receivers
    Without snooping, switches flood multicast to all ports like broadcast.
    IGMP snooping examines IGMP messages to build a table of which ports
    need which groups, then only forwards multicast to those ports. In HFT,
    this prevents unwanted multicast from consuming NIC or kernel resources.

A4: B) The router with the lowest IP address
    Per RFC 2236, when multiple IGMP-capable routers exist on a subnet,
    the one with the numerically lowest IP address wins the querier election.
    Other routers become non-queriers and suppress their own queries.

A5: B) All sources for that group are received (equivalent to a full join)
    EXCLUDE({}) means "exclude nothing" -- i.e., include everything. This is
    how IGMPv3 represents a traditional (*,G) join. Conversely, INCLUDE({})
    means "include nothing" -- equivalent to leaving the group.
"""


# =============================================================================
# IGMP CONSTANTS
# =============================================================================

IGMP_MEMBERSHIP_QUERY = 0x11
IGMP_V1_MEMBERSHIP_REPORT = 0x12
IGMP_V2_MEMBERSHIP_REPORT = 0x16
IGMP_V2_LEAVE_GROUP = 0x17
IGMP_V3_MEMBERSHIP_REPORT = 0x22

IGMP_TYPE_NAMES = {
    IGMP_MEMBERSHIP_QUERY: "Membership Query",
    IGMP_V1_MEMBERSHIP_REPORT: "IGMPv1 Membership Report",
    IGMP_V2_MEMBERSHIP_REPORT: "IGMPv2 Membership Report",
    IGMP_V2_LEAVE_GROUP: "Leave Group",
    IGMP_V3_MEMBERSHIP_REPORT: "IGMPv3 Membership Report",
}


# =============================================================================
# EXERCISE FUNCTIONS
# =============================================================================

def exercise_1():
    """
    Exercise 1: Parse IGMP Messages

    TODO: Implement a function parse_igmpv2(data: bytes) that parses an 8-byte
    IGMPv2 message and returns a dictionary with keys:
      - "type": int (message type code)
      - "type_name": str (human-readable name from IGMP_TYPE_NAMES)
      - "max_response_time_ms": int (max response time in milliseconds;
         the raw field is in units of 1/10 second)
      - "checksum": int (16-bit checksum)
      - "group_address": str (dotted-decimal group address)
      - "checksum_valid": bool (True if computed checksum over the message is 0)

    The IGMPv2 message format (8 bytes):
      Byte 0:    Type (8 bits)
      Byte 1:    Max Response Time (8 bits, in units of 1/10 second)
      Bytes 2-3: Checksum (16 bits)
      Bytes 4-7: Group Address (32 bits)

    For checksum validation, compute the ones-complement sum of all 16-bit
    words in the message. If the result is 0xFFFF, the checksum is valid.

    HFT context: When debugging multicast feed issues, you may need to
    parse raw IGMP packets captured on the wire to verify that joins are
    being sent for the correct group addresses.
    """
    pass


def exercise_2():
    """
    Exercise 2: IGMP State Machine

    TODO: Implement an IGMPMemberStateMachine class that tracks the state of
    a host's membership for a single multicast group. States:
      - NON_MEMBER: Not a member of the group
      - DELAYING_MEMBER: Member, report timer running (waiting to send report)
      - IDLE_MEMBER: Member, report timer not running

    Transitions:
      - join() from NON_MEMBER -> DELAYING_MEMBER (start timer)
      - leave() from any member state -> NON_MEMBER
      - query_received(max_response_time_ms) in IDLE_MEMBER -> DELAYING_MEMBER
        (restart timer with random delay up to max_response_time)
      - query_received() in DELAYING_MEMBER -> stays DELAYING_MEMBER but
        timer is reduced if new max_response_time is less than remaining time
      - report_sent() in DELAYING_MEMBER -> IDLE_MEMBER
      - timer_expired() in DELAYING_MEMBER -> IDLE_MEMBER (and flag that
        a report should be sent)

    The class should expose:
      - state property returning current state
      - join(), leave(), query_received(max_resp_ms), report_sent(),
        timer_expired() methods
      - needs_report property: True if timer_expired was called and report
        has not yet been sent

    HFT context: Understanding the IGMP state machine helps diagnose why
    a feed handler might intermittently lose its multicast group membership.
    """
    pass


def exercise_3():
    """
    Exercise 3: IGMP Snooping Table

    TODO: Implement an IGMPSnoopingTable class that a switch would use to
    track which ports have members of which multicast groups.

    Methods:
      - process_join(port: int, group: str) -> None
        Add a (port, group) entry to the table.
      - process_leave(port: int, group: str) -> None
        Remove a (port, group) entry from the table.
      - process_query(querier_port: int, group: str) -> None
        Record that the querier is on querier_port. If group is "0.0.0.0",
        it is a general query (applies to all groups).
      - get_forwarding_ports(group: str) -> Set[int]
        Return the set of ports to which traffic for this group should be
        forwarded. Always include the querier port (router port).
      - get_group_members() -> Dict[str, Set[int]]
        Return the full table: {group_address: {port1, port2, ...}}
      - get_port_groups(port: int) -> Set[str]
        Return all groups that have members on a given port.

    HFT context: Misconfigured snooping tables are a common cause of
    market data loss. This exercise simulates the data structure that
    determines whether your server's port receives the feed.
    """
    pass


def exercise_4():
    """
    Exercise 4: Querier Election

    TODO: Implement a function elect_querier(router_ips: List[str]) -> str
    that takes a list of router IP address strings and returns the IP of
    the router that wins the IGMP querier election (lowest IP wins).

    Also implement a class QuerierElection that simulates the election over
    time:
      - __init__(self, own_ip: str) -- this router's IP
      - receive_query(sender_ip: str) -> None
        Process a query from another router. If sender_ip is lower than
        own_ip, become non-querier and start the "other querier present"
        timer.
      - timer_expired() -> None
        Called when the "other querier present" timer expires. Become
        querier again.
      - is_querier property: True if this router is currently the querier.
      - current_querier property: IP of the current querier.

    HFT context: If the querier goes down and election fails, the switch
    snooping table will eventually age out all entries, killing all
    multicast feeds on that VLAN.
    """
    pass


def exercise_5():
    """
    Exercise 5: IGMPv3 Source Filtering

    TODO: Implement an IGMPv3SourceFilter class that manages source-specific
    multicast group membership.

    The filter operates in one of two modes:
      - INCLUDE: only receive traffic from the listed sources
      - EXCLUDE: receive traffic from all sources EXCEPT the listed ones

    Methods:
      - __init__(self, group: str)
      - set_include(sources: Set[str]) -> None
        Switch to INCLUDE mode with the given source set.
        INCLUDE({}) = leave group (no sources wanted).
      - set_exclude(sources: Set[str]) -> None
        Switch to EXCLUDE mode with the given source set.
        EXCLUDE({}) = join group for all sources.
      - add_source(source: str) -> None
        In INCLUDE mode: add source to include list.
        In EXCLUDE mode: remove source from exclude list (allow it).
      - remove_source(source: str) -> None
        In INCLUDE mode: remove source from include list.
        In EXCLUDE mode: add source to exclude list (block it).
      - should_accept(source: str) -> bool
        Return True if traffic from this source should be accepted.
      - get_mode() -> str ("INCLUDE" or "EXCLUDE")
      - get_sources() -> Set[str]
      - is_member() -> bool
        True if effectively joined (INCLUDE with non-empty set, or EXCLUDE mode).

    HFT context: IGMPv3 source filtering lets you subscribe to specific
    exchange feed sources (e.g., Line A vs Line B of a CME feed) without
    receiving unwanted traffic from other sources on the same group.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def _compute_igmp_checksum(data: bytes) -> int:
    """Compute IGMP/IP ones-complement checksum over the given bytes."""
    if len(data) % 2 != 0:
        data = data + b'\x00'
    total = 0
    for i in range(0, len(data), 2):
        word = (data[i] << 8) | data[i + 1]
        total += word
    # Fold 32-bit sum into 16 bits
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return total & 0xFFFF


def build_igmpv2_message(msg_type: int, max_resp_time: int,
                         group_address: str) -> bytes:
    """Build a valid IGMPv2 message with correct checksum."""
    group_bytes = socket.inet_aton(group_address)
    # Pack without checksum first (checksum field = 0)
    partial = struct.pack("!BBH4s", msg_type, max_resp_time, 0, group_bytes)
    csum = _compute_igmp_checksum(partial)
    csum = (~csum) & 0xFFFF
    return struct.pack("!BBH4s", msg_type, max_resp_time, csum, group_bytes)


def solution_1():
    """Solution 1: Parse IGMP Messages"""

    def parse_igmpv2(data: bytes) -> dict:
        if len(data) < 8:
            raise ValueError(f"IGMPv2 message must be 8 bytes, got {len(data)}")

        msg_type, max_resp_time, checksum = struct.unpack("!BBH", data[0:4])
        group_addr_bytes = data[4:8]
        group_address = socket.inet_ntoa(group_addr_bytes)

        # Validate checksum: sum of all 16-bit words should yield 0xFFFF
        computed = _compute_igmp_checksum(data)
        checksum_valid = (computed == 0xFFFF)

        return {
            "type": msg_type,
            "type_name": IGMP_TYPE_NAMES.get(msg_type, f"Unknown (0x{msg_type:02x})"),
            "max_response_time_ms": max_resp_time * 100,
            "checksum": checksum,
            "group_address": group_address,
            "checksum_valid": checksum_valid,
        }

    # -- Test with a Membership Query for 239.1.1.1
    query_msg = build_igmpv2_message(IGMP_MEMBERSHIP_QUERY, 100, "239.1.1.1")
    parsed = parse_igmpv2(query_msg)
    print("=== Exercise 1: Parse IGMP Messages ===")
    print(f"  Type:              0x{parsed['type']:02x} ({parsed['type_name']})")
    print(f"  Max Response Time: {parsed['max_response_time_ms']} ms")
    print(f"  Checksum:          0x{parsed['checksum']:04x} "
          f"(valid={parsed['checksum_valid']})")
    print(f"  Group Address:     {parsed['group_address']}")
    assert parsed["type"] == 0x11
    assert parsed["max_response_time_ms"] == 10000
    assert parsed["group_address"] == "239.1.1.1"
    assert parsed["checksum_valid"] is True

    # -- Test with a V2 Report
    report_msg = build_igmpv2_message(IGMP_V2_MEMBERSHIP_REPORT, 0, "239.255.0.1")
    parsed2 = parse_igmpv2(report_msg)
    print(f"\n  Report type:   0x{parsed2['type']:02x} ({parsed2['type_name']})")
    print(f"  Group:         {parsed2['group_address']}")
    assert parsed2["type"] == 0x16
    assert parsed2["group_address"] == "239.255.0.1"
    assert parsed2["checksum_valid"] is True

    # -- Test with corrupted checksum
    corrupted = bytearray(query_msg)
    corrupted[2] ^= 0xFF
    parsed3 = parse_igmpv2(bytes(corrupted))
    print(f"\n  Corrupted checksum valid: {parsed3['checksum_valid']}")
    assert parsed3["checksum_valid"] is False

    print("  [PASS] All parsing tests passed.\n")


def solution_2():
    """Solution 2: IGMP State Machine"""

    class MemberState(enum.Enum):
        NON_MEMBER = "NON_MEMBER"
        DELAYING_MEMBER = "DELAYING_MEMBER"
        IDLE_MEMBER = "IDLE_MEMBER"

    class IGMPMemberStateMachine:
        def __init__(self, group: str):
            self.group = group
            self._state = MemberState.NON_MEMBER
            self._timer_remaining_ms: int = 0
            self._needs_report: bool = False

        @property
        def state(self) -> MemberState:
            return self._state

        @property
        def needs_report(self) -> bool:
            return self._needs_report

        @property
        def timer_remaining_ms(self) -> int:
            return self._timer_remaining_ms

        def join(self) -> None:
            if self._state == MemberState.NON_MEMBER:
                self._state = MemberState.DELAYING_MEMBER
                # In a real implementation, this would be a random value
                # up to the unsolicited report interval (typically 1s)
                self._timer_remaining_ms = 500
                self._needs_report = True

        def leave(self) -> None:
            if self._state != MemberState.NON_MEMBER:
                self._state = MemberState.NON_MEMBER
                self._timer_remaining_ms = 0
                self._needs_report = False

        def query_received(self, max_response_time_ms: int) -> None:
            if self._state == MemberState.IDLE_MEMBER:
                self._state = MemberState.DELAYING_MEMBER
                # Random delay up to max_response_time; use half for determinism
                self._timer_remaining_ms = max_response_time_ms // 2
                self._needs_report = False
            elif self._state == MemberState.DELAYING_MEMBER:
                new_delay = max_response_time_ms // 2
                if new_delay < self._timer_remaining_ms:
                    self._timer_remaining_ms = new_delay

        def report_sent(self) -> None:
            if self._state == MemberState.DELAYING_MEMBER:
                self._state = MemberState.IDLE_MEMBER
                self._timer_remaining_ms = 0
                self._needs_report = False

        def timer_expired(self) -> None:
            if self._state == MemberState.DELAYING_MEMBER:
                self._state = MemberState.IDLE_MEMBER
                self._timer_remaining_ms = 0
                self._needs_report = True

        def __repr__(self) -> str:
            return (f"IGMPMember(group={self.group}, "
                    f"state={self._state.value}, "
                    f"timer={self._timer_remaining_ms}ms)")

    # -- Tests
    print("=== Exercise 2: IGMP State Machine ===")

    sm = IGMPMemberStateMachine("239.1.1.1")
    assert sm.state == MemberState.NON_MEMBER
    print(f"  Initial:          {sm}")

    sm.join()
    assert sm.state == MemberState.DELAYING_MEMBER
    print(f"  After join:       {sm}")

    sm.timer_expired()
    assert sm.state == MemberState.IDLE_MEMBER
    assert sm.needs_report is True
    print(f"  Timer expired:    {sm} (needs_report={sm.needs_report})")

    sm.query_received(2000)
    assert sm.state == MemberState.DELAYING_MEMBER
    print(f"  Query received:   {sm}")

    sm.report_sent()
    assert sm.state == MemberState.IDLE_MEMBER
    assert sm.needs_report is False
    print(f"  Report sent:      {sm}")

    sm.leave()
    assert sm.state == MemberState.NON_MEMBER
    print(f"  After leave:      {sm}")

    # Edge case: query while already delaying should lower timer if appropriate
    sm2 = IGMPMemberStateMachine("239.1.1.2")
    sm2.join()
    original_timer = sm2.timer_remaining_ms
    sm2.query_received(200)  # 200ms -> delay = 100ms, less than 500ms
    assert sm2.timer_remaining_ms <= original_timer
    print(f"  Timer reduction:  {original_timer}ms -> {sm2.timer_remaining_ms}ms")

    print("  [PASS] All state machine tests passed.\n")


def solution_3():
    """Solution 3: IGMP Snooping Table"""

    class IGMPSnoopingTable:
        def __init__(self):
            # group_address -> set of ports
            self._table: Dict[str, Set[int]] = {}
            self._querier_port: Optional[int] = None

        def process_join(self, port: int, group: str) -> None:
            if group not in self._table:
                self._table[group] = set()
            self._table[group].add(port)

        def process_leave(self, port: int, group: str) -> None:
            if group in self._table:
                self._table[group].discard(port)
                if not self._table[group]:
                    del self._table[group]

        def process_query(self, querier_port: int, group: str) -> None:
            self._querier_port = querier_port

        def get_forwarding_ports(self, group: str) -> Set[int]:
            ports = set(self._table.get(group, set()))
            if self._querier_port is not None:
                ports.add(self._querier_port)
            return ports

        def get_group_members(self) -> Dict[str, Set[int]]:
            return {g: set(ports) for g, ports in self._table.items()}

        def get_port_groups(self, port: int) -> Set[str]:
            groups = set()
            for group, ports in self._table.items():
                if port in ports:
                    groups.add(group)
            return groups

        def __repr__(self) -> str:
            lines = [f"IGMPSnoopingTable (querier_port={self._querier_port}):"]
            for group, ports in sorted(self._table.items()):
                lines.append(f"  {group} -> ports {sorted(ports)}")
            return "\n".join(lines)

    # -- Tests
    print("=== Exercise 3: IGMP Snooping Table ===")

    table = IGMPSnoopingTable()

    # Simulate: router on port 24 sends a general query
    table.process_query(querier_port=24, group="0.0.0.0")

    # Hosts on various ports join multicast groups (market data feeds)
    table.process_join(port=1, group="239.1.1.1")   # CME feed A
    table.process_join(port=2, group="239.1.1.1")   # CME feed A
    table.process_join(port=1, group="239.1.1.2")   # CME feed B
    table.process_join(port=3, group="239.2.2.1")   # NYSE feed

    print(f"  {table}")

    fwd = table.get_forwarding_ports("239.1.1.1")
    print(f"\n  Forward 239.1.1.1 to ports: {sorted(fwd)}")
    assert fwd == {1, 2, 24}  # members + querier

    fwd2 = table.get_forwarding_ports("239.2.2.1")
    print(f"  Forward 239.2.2.1 to ports: {sorted(fwd2)}")
    assert fwd2 == {3, 24}

    # Port 2 leaves CME feed A
    table.process_leave(port=2, group="239.1.1.1")
    fwd3 = table.get_forwarding_ports("239.1.1.1")
    print(f"  After port 2 leave, forward 239.1.1.1 to: {sorted(fwd3)}")
    assert fwd3 == {1, 24}

    # Check per-port groups
    p1_groups = table.get_port_groups(1)
    print(f"  Port 1 groups: {sorted(p1_groups)}")
    assert p1_groups == {"239.1.1.1", "239.1.1.2"}

    # Unknown group should only go to querier
    fwd4 = table.get_forwarding_ports("239.9.9.9")
    print(f"  Unknown group forwarding: {sorted(fwd4)}")
    assert fwd4 == {24}

    print("  [PASS] All snooping table tests passed.\n")


def solution_4():
    """Solution 4: Querier Election"""

    def ip_to_int(ip: str) -> int:
        """Convert dotted-decimal IP to integer for comparison."""
        return struct.unpack("!I", socket.inet_aton(ip))[0]

    def elect_querier(router_ips: List[str]) -> str:
        """Elect IGMP querier: lowest IP wins."""
        if not router_ips:
            raise ValueError("At least one router IP required")
        return min(router_ips, key=ip_to_int)

    class QuerierElection:
        def __init__(self, own_ip: str):
            self.own_ip = own_ip
            self._own_ip_int = ip_to_int(own_ip)
            self._is_querier = True  # Start as querier
            self._current_querier = own_ip
            self._other_querier_timer_active = False

        @property
        def is_querier(self) -> bool:
            return self._is_querier

        @property
        def current_querier(self) -> str:
            return self._current_querier

        def receive_query(self, sender_ip: str) -> None:
            sender_int = ip_to_int(sender_ip)
            if sender_int < self._own_ip_int:
                # Lower IP wins; we become non-querier
                self._is_querier = False
                self._current_querier = sender_ip
                self._other_querier_timer_active = True
            # If sender_ip is higher, we ignore -- we remain querier

        def timer_expired(self) -> None:
            """Other-querier-present timer expired; reclaim querier role."""
            if self._other_querier_timer_active:
                self._is_querier = True
                self._current_querier = self.own_ip
                self._other_querier_timer_active = False

        def __repr__(self) -> str:
            role = "QUERIER" if self._is_querier else "NON-QUERIER"
            return (f"QuerierElection(own={self.own_ip}, "
                    f"role={role}, querier={self._current_querier})")

    # -- Tests
    print("=== Exercise 4: Querier Election ===")

    # Simple election
    routers = ["10.0.0.5", "10.0.0.1", "10.0.0.3", "10.0.0.2"]
    winner = elect_querier(routers)
    print(f"  Router IPs: {routers}")
    print(f"  Elected querier: {winner}")
    assert winner == "10.0.0.1"

    # Edge case: different subnets
    routers2 = ["192.168.1.1", "10.0.0.1", "172.16.0.1"]
    winner2 = elect_querier(routers2)
    print(f"  Mixed subnets: {routers2}")
    print(f"  Elected querier: {winner2}")
    assert winner2 == "10.0.0.1"

    # Stateful election simulation
    qe = QuerierElection("10.0.0.3")
    print(f"\n  Initial: {qe}")
    assert qe.is_querier is True

    # Receives query from lower IP
    qe.receive_query("10.0.0.1")
    print(f"  After query from 10.0.0.1: {qe}")
    assert qe.is_querier is False
    assert qe.current_querier == "10.0.0.1"

    # Receives query from higher IP -- should not change
    qe.receive_query("10.0.0.5")
    print(f"  After query from 10.0.0.5: {qe}")
    assert qe.is_querier is False
    assert qe.current_querier == "10.0.0.1"

    # Other querier goes away (timer expires)
    qe.timer_expired()
    print(f"  After timer expired: {qe}")
    assert qe.is_querier is True
    assert qe.current_querier == "10.0.0.3"

    print("  [PASS] All querier election tests passed.\n")


def solution_5():
    """Solution 5: IGMPv3 Source Filtering"""

    class FilterMode(enum.Enum):
        INCLUDE = "INCLUDE"
        EXCLUDE = "EXCLUDE"

    class IGMPv3SourceFilter:
        def __init__(self, group: str):
            self.group = group
            self._mode = FilterMode.INCLUDE
            self._sources: Set[str] = set()

        def set_include(self, sources: Set[str]) -> None:
            self._mode = FilterMode.INCLUDE
            self._sources = set(sources)

        def set_exclude(self, sources: Set[str]) -> None:
            self._mode = FilterMode.EXCLUDE
            self._sources = set(sources)

        def add_source(self, source: str) -> None:
            if self._mode == FilterMode.INCLUDE:
                self._sources.add(source)
            else:
                # EXCLUDE mode: remove from exclude list (allow it)
                self._sources.discard(source)

        def remove_source(self, source: str) -> None:
            if self._mode == FilterMode.INCLUDE:
                self._sources.discard(source)
            else:
                # EXCLUDE mode: add to exclude list (block it)
                self._sources.add(source)

        def should_accept(self, source: str) -> bool:
            if self._mode == FilterMode.INCLUDE:
                return source in self._sources
            else:
                return source not in self._sources

        def get_mode(self) -> str:
            return self._mode.value

        def get_sources(self) -> Set[str]:
            return set(self._sources)

        def is_member(self) -> bool:
            if self._mode == FilterMode.INCLUDE:
                return len(self._sources) > 0
            else:
                # EXCLUDE mode is always considered a member
                # (even EXCLUDE({}) means accept all)
                return True

        def __repr__(self) -> str:
            return (f"IGMPv3SourceFilter(group={self.group}, "
                    f"mode={self._mode.value}, "
                    f"sources={sorted(self._sources)})")

    # -- Tests
    print("=== Exercise 5: IGMPv3 Source Filtering ===")

    sf = IGMPv3SourceFilter("239.1.1.1")

    # Start with INCLUDE mode -- no sources = not a member
    assert sf.is_member() is False
    assert sf.get_mode() == "INCLUDE"
    print(f"  Initial:     {sf}")
    print(f"  Is member:   {sf.is_member()}")

    # Subscribe to specific exchange feed sources (Line A and Line B)
    sf.set_include({"10.100.1.1", "10.100.1.2"})
    print(f"\n  After INCLUDE(Line A, B): {sf}")
    assert sf.is_member() is True
    assert sf.should_accept("10.100.1.1") is True   # Line A
    assert sf.should_accept("10.100.1.2") is True   # Line B
    assert sf.should_accept("10.100.1.3") is False  # Line C (not wanted)
    print(f"  Accept 10.100.1.1 (Line A): {sf.should_accept('10.100.1.1')}")
    print(f"  Accept 10.100.1.3 (Line C): {sf.should_accept('10.100.1.3')}")

    # Switch to EXCLUDE mode -- receive everything except one noisy source
    sf.set_exclude({"10.200.0.99"})
    print(f"\n  After EXCLUDE(noisy): {sf}")
    assert sf.should_accept("10.100.1.1") is True
    assert sf.should_accept("10.200.0.99") is False
    assert sf.is_member() is True
    print(f"  Accept 10.100.1.1: {sf.should_accept('10.100.1.1')}")
    print(f"  Accept 10.200.0.99: {sf.should_accept('10.200.0.99')}")

    # EXCLUDE({}) = accept all sources (full group join)
    sf.set_exclude(set())
    assert sf.should_accept("10.200.0.99") is True
    assert sf.is_member() is True
    print(f"\n  EXCLUDE(empty) accepts all: {sf.should_accept('10.200.0.99')}")

    # INCLUDE({}) = leave group
    sf.set_include(set())
    assert sf.is_member() is False
    print(f"  INCLUDE(empty) is member: {sf.is_member()}")

    # Test add/remove in INCLUDE mode
    sf.set_include({"10.1.1.1"})
    sf.add_source("10.1.1.2")
    assert sf.should_accept("10.1.1.2") is True
    sf.remove_source("10.1.1.1")
    assert sf.should_accept("10.1.1.1") is False
    print(f"\n  After add/remove in INCLUDE: {sf}")

    # Test add/remove in EXCLUDE mode
    sf.set_exclude({"10.1.1.1", "10.1.1.2"})
    sf.add_source("10.1.1.1")  # Remove from exclude -> allow it
    assert sf.should_accept("10.1.1.1") is True
    assert sf.should_accept("10.1.1.2") is False
    sf.remove_source("10.1.1.3")  # Add to exclude -> block it
    assert sf.should_accept("10.1.1.3") is False
    print(f"  After add/remove in EXCLUDE: {sf}")

    print("  [PASS] All source filter tests passed.\n")


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("Day 35: IGMP (Internet Group Management Protocol)\n")
    solution_1()
    solution_2()
    solution_3()
    solution_4()
    solution_5()
    print("All exercises completed successfully.")
