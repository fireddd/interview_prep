"""
Exercise Day 42: QUIC Protocol
===============================

QUIC (Quick UDP Internet Connections) is a transport protocol built on UDP
that provides multiplexed connections, integrated TLS 1.3, connection migration,
and eliminates head-of-line (HoL) blocking at the transport layer.

In HFT contexts, QUIC matters because:
- Lower handshake latency (1-RTT or 0-RTT vs 2-3 RTT for TCP+TLS)
- No HoL blocking means one lost packet does not stall independent streams
- Connection migration allows seamless failover when network paths change
- Independent packet number spaces reduce ambiguity in loss detection

Instructions:
1. Answer the quiz questions (Q1-Q5) before checking the answers.
2. Implement each exercise function following the docstring specification.
3. Compare your implementations against the solutions at the bottom.
4. Run the file to see all solutions in action.
"""

import time
import random
from collections import defaultdict
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# QUIZ SECTION
# =============================================================================
#
# Q1: How many round trips does a QUIC 1-RTT handshake require compared to
#     TCP + TLS 1.2?
#     A) QUIC 1-RTT = 1 round trip; TCP+TLS 1.2 = 2 round trips
#     B) QUIC 1-RTT = 1 round trip; TCP+TLS 1.2 = 3 round trips
#     C) QUIC 1-RTT = 0 round trips; TCP+TLS 1.2 = 3 round trips
#     D) QUIC 1-RTT = 2 round trips; TCP+TLS 1.2 = 4 round trips
#
# Q2: What does QUIC 0-RTT resumption allow?
#     A) Establishing a connection with zero network latency
#     B) Sending application data in the very first flight of packets
#     C) Eliminating the need for TLS entirely
#     D) Using pre-shared symmetric keys without any handshake state
#
# Q3: How does QUIC solve head-of-line blocking compared to TCP?
#     A) QUIC uses larger receive buffers to absorb lost packets
#     B) QUIC retransmits packets faster than TCP
#     C) QUIC multiplexes streams independently so a lost packet on one
#        stream does not block delivery on other streams
#     D) QUIC disables congestion control to avoid blocking
#
# Q4: How does QUIC support connection migration?
#     A) By using DNS-based failover to a new server
#     B) By identifying connections with Connection IDs rather than the
#        4-tuple (src IP, src port, dst IP, dst port)
#     C) By maintaining duplicate TCP connections in the background
#     D) By tunneling through a fixed relay server
#
# Q5: Why does QUIC use separate packet number spaces for Initial,
#     Handshake, and Application data?
#     A) To allow packet numbers to wrap around more frequently
#     B) To reduce the total number of packets sent
#     C) To avoid ambiguity in ACK processing and loss detection across
#        different encryption levels
#     D) To support more than 2^32 packets per connection


# =============================================================================
# QUIZ ANSWERS
# =============================================================================
#
# Q1: B
#     TCP requires a 3-way handshake (1 RTT). TLS 1.2 adds a full handshake
#     on top (2 more RTT for ClientHello/ServerHello + key exchange). Total:
#     3 RTT. QUIC integrates the crypto handshake into the transport handshake,
#     completing both in 1 RTT for a new connection.
#
# Q2: B
#     0-RTT allows a client that has previously connected to a server to send
#     encrypted application data in the first packet, before the handshake
#     completes. This uses cached keys from a prior session. The tradeoff is
#     that 0-RTT data is susceptible to replay attacks.
#
# Q3: C
#     TCP delivers bytes in order across the entire connection. If one segment
#     is lost, all subsequent data is held in the kernel buffer until the gap
#     is filled, even if that data belongs to a different logical stream.
#     QUIC assigns each chunk to a specific stream, so loss on stream X does
#     not delay delivery on streams Y and Z.
#
# Q4: B
#     QUIC connections are identified by Connection IDs embedded in packet
#     headers, not by the underlying IP/port 4-tuple. When a client's IP
#     changes (e.g., WiFi to cellular), both endpoints can continue the
#     connection using the same Connection ID (or a new one negotiated via
#     NEW_CONNECTION_ID frames) without re-handshaking.
#
# Q5: C
#     Each encryption level (Initial, Handshake, 1-RTT Application) has its
#     own packet number space starting from 0. This prevents confusion when
#     ACKing packets: an ACK in the Handshake space only refers to Handshake
#     packets, not Initial packets that might share the same number. This
#     simplifies loss detection and avoids retransmission ambiguity.


# =============================================================================
# EXERCISES
# =============================================================================

def exercise_1(rtt_ms):
    """
    Handshake RTT Calculator

    Given a network round-trip time in milliseconds, calculate the total
    handshake latency for each protocol variant:

    - TCP + TLS 1.2: 3 RTT (1 TCP handshake + 2 TLS 1.2 handshake)
    - TCP + TLS 1.3: 2 RTT (1 TCP handshake + 1 TLS 1.3 handshake)
    - QUIC 1-RTT:    1 RTT (combined transport + crypto handshake)
    - QUIC 0-RTT:    0 RTT (application data sent immediately on resumption)

    Args:
        rtt_ms: Round-trip time in milliseconds (float or int).

    Returns:
        A dict mapping protocol name to handshake latency in ms:
        {
            "tcp_tls12": <float>,
            "tcp_tls13": <float>,
            "quic_1rtt": <float>,
            "quic_0rtt": <float>,
        }

    HFT relevance: Every RTT saved on connection establishment matters.
    At 10ms RTT, TCP+TLS 1.2 costs 30ms before any data flows. QUIC 0-RTT
    sends data immediately, which can be the difference between getting a
    fill and missing it.
    """
    # TODO: Implement this function
    pass


def exercise_2(num_streams, packet_loss_indices, per_packet_delay_ms, retransmit_delay_ms):
    """
    Head-of-Line Blocking Simulator

    Simulate sending data across num_streams logical streams. Each stream
    sends exactly one packet, sequentially numbered 0..num_streams-1.

    packet_loss_indices is a list of packet indices (0-based) that are "lost"
    and require retransmission.

    TCP behavior (single ordered byte stream):
        All streams share one ordered channel. If packet i is lost, every
        packet j > i is blocked until packet i is retransmitted and received.
        - Packets before the first loss: delay = per_packet_delay_ms
        - Lost packet itself: delay = per_packet_delay_ms + retransmit_delay_ms
        - Packets after a lost packet: blocked until all prior losses are
          resolved. Their delay = max(resolution_time_of_prior_losses,
          own_arrival_time). Concretely, each packet j gets:
            arrival = (j + 1) * per_packet_delay_ms
            if j is lost: arrival += retransmit_delay_ms
            delivery = max(arrival, delivery_of_packet_j-1)
          The delay for stream j = delivery time of packet j.

    QUIC behavior (independent streams):
        Each stream is independent. If packet i is lost, only stream i is
        delayed by retransmit_delay_ms. Other streams are unaffected.
        - Normal stream delay: per_packet_delay_ms
        - Lost stream delay:   per_packet_delay_ms + retransmit_delay_ms

    Args:
        num_streams: Number of streams/packets (int).
        packet_loss_indices: List of int indices that are lost.
        per_packet_delay_ms: Base delay per packet in ms (float).
        retransmit_delay_ms: Additional delay for retransmission in ms (float).

    Returns:
        A dict with two keys:
        {
            "tcp":  [delay_stream_0, delay_stream_1, ...],
            "quic": [delay_stream_0, delay_stream_1, ...],
        }
    """
    # TODO: Implement this function
    pass


def exercise_3():
    """
    Connection ID Manager

    Implement a ConnectionIDManager class that manages QUIC connection IDs.

    The class must support:
        - add_connection(conn_id: str, client_addr: str) -> None
            Register a new connection with the given connection ID and client
            address (e.g., "192.168.1.1:5000").

        - get_connection(conn_id: str) -> dict or None
            Look up a connection by its connection ID. Returns a dict:
            {"conn_id": str, "client_addr": str, "active_ids": list[str]}
            or None if not found.

        - migrate_connection(old_conn_id: str, new_conn_id: str,
                             new_client_addr: str) -> bool
            Simulate connection migration: associate new_conn_id with the
            same logical connection as old_conn_id, update the client address,
            and keep old_conn_id valid (both IDs resolve to the same connection).
            Returns True on success, False if old_conn_id not found.

        - retire_connection_id(conn_id: str) -> bool
            Retire a connection ID so it no longer resolves. The logical
            connection remains active if it has other active IDs.
            Returns True if the ID was found and retired, False otherwise.

        - list_active_connections() -> list[dict]
            Return a list of all active connections (those with at least one
            active connection ID), each as the dict format from get_connection.

    Returns:
        The ConnectionIDManager class (not an instance).

    HFT relevance: Connection migration is critical for failover. When a
    primary NIC or network path fails, QUIC connections can migrate to a
    backup path without re-establishing state, avoiding the latency hit of
    a new TCP+TLS handshake.
    """
    # TODO: Implement the ConnectionIDManager class and return it
    pass


def exercise_4():
    """
    Packet Number Space Tracker

    Implement a PacketNumberTracker class that tracks packet numbers across
    QUIC's three independent packet number spaces: "initial", "handshake",
    and "application".

    The class must support:
        - record_packet(space: str, packet_number: int) -> None
            Record that a packet with the given number was received in the
            specified space. Raise ValueError if space is not one of the
            three valid spaces. Raise ValueError if the packet number has
            already been recorded in that space (duplicate).

        - get_received(space: str) -> list[int]
            Return a sorted list of all packet numbers received in the
            given space.

        - detect_gaps(space: str) -> list[tuple[int, int]]
            Return a list of (start, end) tuples representing gaps in the
            packet number sequence for the given space. A gap is a range of
            missing packet numbers between two received packets.
            Example: if received = [0, 1, 5, 6, 10], gaps = [(2, 4), (7, 9)].

        - get_largest_received(space: str) -> int or None
            Return the largest packet number received in the given space,
            or None if no packets have been received.

    Returns:
        The PacketNumberTracker class (not an instance).

    HFT relevance: Accurate packet number tracking is essential for loss
    detection. Gaps in packet numbers trigger retransmission requests (ACK
    frames with gap information). In latency-sensitive systems, fast and
    correct gap detection directly impacts recovery time.
    """
    # TODO: Implement the PacketNumberTracker class and return it
    pass


def exercise_5(features):
    """
    QUIC vs TCP Feature Comparison

    Given a list of feature name strings, return a dict mapping each feature
    to a sub-dict indicating whether TCP and QUIC support that feature.

    Supported feature names and their values:
        "multiplexed_streams"       -> TCP: False, QUIC: True
        "integrated_tls"            -> TCP: False, QUIC: True
        "zero_rtt_resumption"       -> TCP: False, QUIC: True
        "connection_migration"      -> TCP: False, QUIC: True
        "no_hol_blocking"           -> TCP: False, QUIC: True
        "ordered_delivery"          -> TCP: True,  QUIC: True
        "congestion_control"        -> TCP: True,  QUIC: True
        "reliable_delivery"         -> TCP: True,  QUIC: True
        "os_kernel_support"         -> TCP: True,  QUIC: False
        "udp_based"                 -> TCP: False, QUIC: True
        "header_encryption"         -> TCP: False, QUIC: True
        "stateless_reset"           -> TCP: False, QUIC: True
        "explicit_ack_delay"        -> TCP: False, QUIC: True
        "path_mtu_discovery"        -> TCP: True,  QUIC: True

    If a feature name is not in the known set, map it to:
        {"tcp": None, "quic": None}

    Args:
        features: List of feature name strings.

    Returns:
        Dict mapping each feature name to {"tcp": bool|None, "quic": bool|None}.

    HFT relevance: Choosing the right transport protocol requires understanding
    the feature tradeoffs. QUIC's userspace implementation (no kernel support)
    means higher CPU overhead but more flexibility. TCP's kernel-level support
    gives lower per-packet CPU cost. The choice depends on whether latency
    savings from fewer handshake RTTs and no HoL blocking outweigh the
    userspace processing overhead.
    """
    # TODO: Implement this function
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1(rtt_ms):
    """Solution for Exercise 1: Handshake RTT Calculator."""
    rtt = float(rtt_ms)
    return {
        "tcp_tls12": rtt * 3,
        "tcp_tls13": rtt * 2,
        "quic_1rtt": rtt * 1,
        "quic_0rtt": 0.0,
    }


def solution_2(num_streams, packet_loss_indices, per_packet_delay_ms, retransmit_delay_ms):
    """Solution for Exercise 2: Head-of-Line Blocking Simulator."""
    loss_set = set(packet_loss_indices)

    # --- TCP: ordered delivery across all streams ---
    tcp_delays = []
    prev_delivery = 0.0
    for i in range(num_streams):
        arrival = (i + 1) * per_packet_delay_ms
        if i in loss_set:
            arrival += retransmit_delay_ms
        delivery = max(arrival, prev_delivery)
        tcp_delays.append(delivery)
        prev_delivery = delivery

    # --- QUIC: independent streams ---
    quic_delays = []
    for i in range(num_streams):
        delay = per_packet_delay_ms
        if i in loss_set:
            delay += retransmit_delay_ms
        quic_delays.append(delay)

    return {
        "tcp": tcp_delays,
        "quic": quic_delays,
    }


def solution_3():
    """Solution for Exercise 3: Connection ID Manager."""

    class ConnectionIDManager:
        def __init__(self):
            # conn_id -> internal connection key
            self._id_to_key = {}
            # internal key -> connection state
            self._connections = {}
            self._next_key = 0

        def add_connection(self, conn_id, client_addr):
            key = self._next_key
            self._next_key += 1
            self._id_to_key[conn_id] = key
            self._connections[key] = {
                "client_addr": client_addr,
                "active_ids": [conn_id],
            }

        def get_connection(self, conn_id):
            if conn_id not in self._id_to_key:
                return None
            key = self._id_to_key[conn_id]
            if key not in self._connections:
                return None
            state = self._connections[key]
            return {
                "conn_id": conn_id,
                "client_addr": state["client_addr"],
                "active_ids": list(state["active_ids"]),
            }

        def migrate_connection(self, old_conn_id, new_conn_id, new_client_addr):
            if old_conn_id not in self._id_to_key:
                return False
            key = self._id_to_key[old_conn_id]
            if key not in self._connections:
                return False
            self._id_to_key[new_conn_id] = key
            state = self._connections[key]
            state["client_addr"] = new_client_addr
            state["active_ids"].append(new_conn_id)
            return True

        def retire_connection_id(self, conn_id):
            if conn_id not in self._id_to_key:
                return False
            key = self._id_to_key.pop(conn_id)
            if key in self._connections:
                self._connections[key]["active_ids"].remove(conn_id)
                if not self._connections[key]["active_ids"]:
                    del self._connections[key]
            return True

        def list_active_connections(self):
            results = []
            seen_keys = set()
            for conn_id, key in self._id_to_key.items():
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                if key not in self._connections:
                    continue
                state = self._connections[key]
                primary_id = state["active_ids"][0]
                results.append({
                    "conn_id": primary_id,
                    "client_addr": state["client_addr"],
                    "active_ids": list(state["active_ids"]),
                })
            return results

    return ConnectionIDManager


def solution_4():
    """Solution for Exercise 4: Packet Number Space Tracker."""

    class PacketNumberTracker:
        VALID_SPACES = {"initial", "handshake", "application"}

        def __init__(self):
            self._spaces = {space: set() for space in self.VALID_SPACES}

        def _validate_space(self, space):
            if space not in self.VALID_SPACES:
                raise ValueError(
                    "Invalid packet number space '{}'. Must be one of: {}".format(
                        space, ", ".join(sorted(self.VALID_SPACES))
                    )
                )

        def record_packet(self, space, packet_number):
            self._validate_space(space)
            if packet_number in self._spaces[space]:
                raise ValueError(
                    "Duplicate packet number {} in space '{}'".format(
                        packet_number, space
                    )
                )
            self._spaces[space].add(packet_number)

        def get_received(self, space):
            self._validate_space(space)
            return sorted(self._spaces[space])

        def detect_gaps(self, space):
            self._validate_space(space)
            received = self.get_received(space)
            if len(received) < 2:
                return []
            gaps = []
            for i in range(1, len(received)):
                if received[i] - received[i - 1] > 1:
                    gap_start = received[i - 1] + 1
                    gap_end = received[i] - 1
                    gaps.append((gap_start, gap_end))
            return gaps

        def get_largest_received(self, space):
            self._validate_space(space)
            if not self._spaces[space]:
                return None
            return max(self._spaces[space])

    return PacketNumberTracker


def solution_5(features):
    """Solution for Exercise 5: QUIC vs TCP Feature Comparison."""
    known_features = {
        "multiplexed_streams":   {"tcp": False, "quic": True},
        "integrated_tls":        {"tcp": False, "quic": True},
        "zero_rtt_resumption":   {"tcp": False, "quic": True},
        "connection_migration":  {"tcp": False, "quic": True},
        "no_hol_blocking":       {"tcp": False, "quic": True},
        "ordered_delivery":      {"tcp": True,  "quic": True},
        "congestion_control":    {"tcp": True,  "quic": True},
        "reliable_delivery":     {"tcp": True,  "quic": True},
        "os_kernel_support":     {"tcp": True,  "quic": False},
        "udp_based":             {"tcp": False, "quic": True},
        "header_encryption":     {"tcp": False, "quic": True},
        "stateless_reset":       {"tcp": False, "quic": True},
        "explicit_ack_delay":    {"tcp": False, "quic": True},
        "path_mtu_discovery":    {"tcp": True,  "quic": True},
    }
    result = {}
    for feature in features:
        if feature in known_features:
            result[feature] = dict(known_features[feature])
        else:
            result[feature] = {"tcp": None, "quic": None}
    return result


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("Day 42 - QUIC Protocol Exercises")
    print("=" * 70)

    # --- Solution 1: Handshake RTT Calculator ---
    print("\n--- Solution 1: Handshake RTT Calculator ---")
    for rtt in [1.0, 10.0, 50.0]:
        result = solution_1(rtt)
        print("  RTT = {} ms:".format(rtt))
        for proto, latency in sorted(result.items()):
            print("    {:<12s} -> {:>6.1f} ms handshake latency".format(proto, latency))
    savings_10ms = solution_1(10.0)
    print("  At 10ms RTT, QUIC 0-RTT saves {:.1f} ms vs TCP+TLS 1.2".format(
        savings_10ms["tcp_tls12"] - savings_10ms["quic_0rtt"]
    ))

    # --- Solution 2: HoL Blocking Simulator ---
    print("\n--- Solution 2: HoL Blocking Simulator ---")
    result = solution_2(
        num_streams=8,
        packet_loss_indices=[2, 5],
        per_packet_delay_ms=1.0,
        retransmit_delay_ms=10.0,
    )
    print("  8 streams, packets 2 and 5 lost, 1ms/pkt, 10ms retransmit:")
    print("  TCP delays:  {}".format(
        ["%.1f" % d for d in result["tcp"]]
    ))
    print("  QUIC delays: {}".format(
        ["%.1f" % d for d in result["quic"]]
    ))
    tcp_total = sum(result["tcp"])
    quic_total = sum(result["quic"])
    print("  TCP total delay:  {:.1f} ms".format(tcp_total))
    print("  QUIC total delay: {:.1f} ms".format(quic_total))
    print("  QUIC advantage:   {:.1f} ms total saved".format(tcp_total - quic_total))

    # --- Solution 3: Connection ID Manager ---
    print("\n--- Solution 3: Connection ID Manager ---")
    CIDManager = solution_3()
    mgr = CIDManager()
    mgr.add_connection("cid_aaa111", "10.0.0.1:4433")
    mgr.add_connection("cid_bbb222", "10.0.0.2:4433")
    print("  Added 2 connections")
    print("  Lookup cid_aaa111: {}".format(mgr.get_connection("cid_aaa111")))

    # Simulate migration: client moves from WiFi to cellular
    migrated = mgr.migrate_connection("cid_aaa111", "cid_aaa999", "172.16.0.50:4433")
    print("  Migrated cid_aaa111 -> cid_aaa999 (new addr): {}".format(migrated))
    print("  Lookup via old ID:  {}".format(mgr.get_connection("cid_aaa111")))
    print("  Lookup via new ID:  {}".format(mgr.get_connection("cid_aaa999")))

    # Retire old connection ID
    retired = mgr.retire_connection_id("cid_aaa111")
    print("  Retired cid_aaa111: {}".format(retired))
    print("  Lookup via old ID after retire: {}".format(mgr.get_connection("cid_aaa111")))
    print("  Lookup via new ID after retire: {}".format(mgr.get_connection("cid_aaa999")))
    print("  Active connections: {}".format(mgr.list_active_connections()))

    # --- Solution 4: Packet Number Space Tracker ---
    print("\n--- Solution 4: Packet Number Space Tracker ---")
    PNTracker = solution_4()
    tracker = PNTracker()

    # Simulate receiving packets out of order with gaps
    for pn in [0, 1, 2, 5, 6, 10]:
        tracker.record_packet("initial", pn)
    for pn in [0, 1, 2, 3]:
        tracker.record_packet("handshake", pn)
    for pn in [0, 3, 7, 8, 15]:
        tracker.record_packet("application", pn)

    for space in ["initial", "handshake", "application"]:
        received = tracker.get_received(space)
        gaps = tracker.detect_gaps(space)
        largest = tracker.get_largest_received(space)
        print("  Space '{}':".format(space))
        print("    Received:        {}".format(received))
        print("    Gaps:            {}".format(gaps))
        print("    Largest PN:      {}".format(largest))

    # Test duplicate detection
    try:
        tracker.record_packet("initial", 0)
        print("  ERROR: Should have raised ValueError for duplicate")
    except ValueError as e:
        print("  Duplicate detection: correctly raised ValueError")

    # Test invalid space
    try:
        tracker.record_packet("invalid_space", 0)
        print("  ERROR: Should have raised ValueError for invalid space")
    except ValueError as e:
        print("  Invalid space detection: correctly raised ValueError")

    # --- Solution 5: Feature Comparison ---
    print("\n--- Solution 5: QUIC vs TCP Feature Comparison ---")
    test_features = [
        "multiplexed_streams",
        "integrated_tls",
        "connection_migration",
        "ordered_delivery",
        "os_kernel_support",
        "congestion_control",
        "udp_based",
        "unknown_feature",
    ]
    comparison = solution_5(test_features)
    print("  {:<25s} {:>5s} {:>5s}".format("Feature", "TCP", "QUIC"))
    print("  " + "-" * 37)
    for feature in test_features:
        tcp_val = comparison[feature]["tcp"]
        quic_val = comparison[feature]["quic"]
        tcp_str = str(tcp_val) if tcp_val is not None else "N/A"
        quic_str = str(quic_val) if quic_val is not None else "N/A"
        print("  {:<25s} {:>5s} {:>5s}".format(feature, tcp_str, quic_str))

    # Summary: highlight QUIC-only advantages
    quic_only = [f for f in test_features
                 if comparison[f]["quic"] is True and comparison[f]["tcp"] is False]
    print("\n  QUIC-only advantages from queried features:")
    for f in quic_only:
        print("    - {}".format(f))

    print("\n" + "=" * 70)
    print("All solutions executed successfully.")
    print("=" * 70)
