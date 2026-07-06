"""Pytest coverage for deterministic exercises in phases 1-4.

Covers pure-computation solution functions: subnetting/address math,
MAC-table switching, longest-prefix-match routing, IP fragmentation,
IPv6 address math, and TCP handshake/window/congestion math.

Timing- and IO-based solutions are deliberately excluded; only
algorithmically-guaranteed invariants and directly-observed return
values are asserted. Day 29 (Nagle) is covered in
test_networks_exercises.py and is not duplicated here.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# Phase 1: Fundamentals
from phase1_fundamentals.exercises.exercise_day_01 import (
    solution_3_calculate_overhead,
)
from phase1_fundamentals.exercises.exercise_day_06 import (
    solution_subnet_info,
    solution_ip_to_int,
    solution_int_to_ip,
    solution_same_subnet,
    solution_needs_gateway,
)

# Phase 2: Ethernet & Switching
from phase2_ethernet_switching.exercises.exercise_day_09 import (
    solution_2_forward_frame,
)
from phase2_ethernet_switching.exercises.exercise_day_11 import (
    solution_2_stp_port_cost,
)
from phase2_ethernet_switching.exercises.exercise_day_12 import (
    solution_1_mss_from_mtu,
    solution_4_fragment_packet,
)

# Phase 3: IP & Routing
from phase3_ip_routing.exercises.exercise_day_19 import (
    solution_3_calculate_offsets,
)
from phase3_ip_routing.exercises.exercise_day_20 import (
    solution_1_lpm_lookup,
)
from phase3_ip_routing.exercises.exercise_day_22 import (
    solution_1_compress_ipv6,
    solution_1_expand_ipv6,
    solution_3_mac_to_eui64,
)

# Phase 4: TCP
from phase4_tcp.exercises.exercise_day_23 import (
    solution_2a_encode_flags,
    solution_2b_decode_flags,
)
from phase4_tcp.exercises.exercise_day_24 import (
    solution_1_handshake_sequence_numbers,
)
from phase4_tcp.exercises.exercise_day_26 import (
    solution_calculate_bdp,
    solution_compute_window_scale,
)
from phase4_tcp.exercises.exercise_day_28 import (
    solution_2_cubic_cwnd,
)
from phase4_tcp.exercises.exercise_day_30 import (
    solution_3_exponential_backoff,
)


# =========================================================================
# Phase 1 - Day 06: IPv4 subnetting & address math
# =========================================================================

def test_subnet_info_class_c():
    """A /24 has network .0, broadcast .255, and 254 usable hosts."""
    info = solution_subnet_info("192.168.1.10/24")
    assert info["network"] == "192.168.1.0"
    assert info["broadcast"] == "192.168.1.255"
    assert info["netmask"] == "255.255.255.0"
    assert info["first_host"] == "192.168.1.1"
    assert info["last_host"] == "192.168.1.254"
    assert info["num_hosts"] == "254"


def test_ip_int_roundtrip_and_gateway():
    """ip<->int is a lossless roundtrip; gateway is needed only off-subnet."""
    assert solution_ip_to_int("192.168.1.1") == 3232235777
    assert solution_int_to_ip(3232235777) == "192.168.1.1"
    # Same /24 -> local delivery, no gateway.
    assert solution_same_subnet("192.168.1.10", "192.168.1.20", 24) is True
    assert solution_needs_gateway("192.168.1.10", "192.168.1.99", 24) is False
    # Different /24 -> gateway required.
    assert solution_same_subnet("192.168.1.10", "192.168.2.20", 24) is False
    assert solution_needs_gateway("192.168.1.10", "10.0.0.1", 24) is True


# =========================================================================
# Phase 1 - Day 01: Encapsulation header overhead
# =========================================================================

def test_header_overhead_totals():
    """Total frame size = payload + fixed header stack; percentages consistent."""
    result = solution_3_calculate_overhead(100)
    assert result["payload_size"] == 100
    assert result["total_headers"] == 58
    assert result["total_frame_size"] == 158
    assert result["overhead_percentage"] == 36.71
    assert result["efficiency_percentage"] == 63.29


# =========================================================================
# Phase 2 - Day 12: MSS derivation & IP fragmentation
# =========================================================================

def test_mss_from_ethernet_mtu():
    """Standard 1500B MTU minus 20B IP + 20B TCP headers = 1460B MSS."""
    assert solution_1_mss_from_mtu(1500) == 1460


def test_fragment_packet_preserves_payload():
    """Fragments cover the whole payload; only the last clears the MF flag."""
    frags = solution_4_fragment_packet(4000, 1500)
    assert len(frags) == 3
    assert [f["mf"] for f in frags] == [True, True, False]
    # 4000B packet minus its 20B IP header = 3980B of payload, spread across frags.
    assert sum(f["payload"] for f in frags) == 3980


# =========================================================================
# Phase 2 - Day 09: Learning switch CAM-table forwarding
# =========================================================================

def test_switch_floods_unknown_and_learns_source():
    """Unknown destination floods to all other ports; source MAC is learned."""
    result = solution_2_forward_frame(
        {}, "aa:aa:aa:aa:aa:aa", "bb:bb:bb:bb:bb:bb", 1, ["1", "2", "3"]
    )
    assert result["action"] == "flood"
    assert result["egress_ports"] == ["1", "2", "3"]
    assert result["cam_table"]["aa:aa:aa:aa:aa:aa"] == 1


def test_switch_forwards_known_destination():
    """Known destination forwards out its single learned port, not flooded."""
    result = solution_2_forward_frame(
        {"bb:bb:bb:bb:bb:bb": 2},
        "aa:aa:aa:aa:aa:aa", "bb:bb:bb:bb:bb:bb", 1, ["1", "2", "3"]
    )
    assert result["action"] == "forward"
    assert result["egress_ports"] == [2]
    assert result["cam_table"]["aa:aa:aa:aa:aa:aa"] == 1


# =========================================================================
# Phase 2 - Day 11: STP port path cost
# =========================================================================

def test_stp_port_cost_by_speed():
    """IEEE 802.1D short-mode costs: 100 Mbps -> 19, 1 Gbps -> 4."""
    assert solution_2_stp_port_cost(100) == 19
    assert solution_2_stp_port_cost(1000) == 4


# =========================================================================
# Phase 3 - Day 20: Longest-prefix-match routing
# =========================================================================

def test_lpm_longest_prefix_wins():
    """The most specific matching prefix is selected over broader ones."""
    table = [
        ("0.0.0.0", 0, "default"),
        ("10.0.0.0", 8, "A"),
        ("10.1.0.0", 16, "B"),
        ("10.1.1.0", 24, "C"),
    ]
    assert solution_1_lpm_lookup(table, "10.1.1.5")["prefix_len"] == 24
    assert solution_1_lpm_lookup(table, "10.1.1.5")["next_hop"] == "C"
    # Falls back to the /8 when the /16 and /24 do not match.
    assert solution_1_lpm_lookup(table, "10.9.9.9")["next_hop"] == "A"
    # Only the default route matches an unrelated destination.
    assert solution_1_lpm_lookup(table, "8.8.8.8")["prefix_len"] == 0


# =========================================================================
# Phase 3 - Day 19: IP fragment offset fields
# =========================================================================

def test_fragment_offset_field_is_bytes_over_8():
    """The offset field is byte-offset/8; last fragment clears MF."""
    frags = solution_3_calculate_offsets(4000, 1500)
    assert frags[0]["offset_field_value"] == 0
    assert frags[1]["byte_offset"] == 1480
    assert frags[1]["offset_field_value"] == 185  # 1480 / 8
    assert frags[-1]["mf"] == 0
    assert sum(f["length"] for f in frags) == 4000


# =========================================================================
# Phase 3 - Day 22: IPv6 compression & EUI-64
# =========================================================================

def test_ipv6_compress_expand_roundtrip():
    """:: compression and expansion are exact inverses."""
    full = "2001:0db8:0000:0000:0000:0000:0000:0001"
    assert solution_1_compress_ipv6(full) == "2001:db8::1"
    assert solution_1_expand_ipv6("2001:db8::1") == full


def test_mac_to_eui64_flips_ul_bit():
    """MAC->EUI-64 inserts fffe and flips the U/L bit (00->02 in first byte)."""
    assert solution_3_mac_to_eui64("00:1a:2b:3c:4d:5e") == "fe80::21a:2bff:fe3c:4d5e"


# =========================================================================
# Phase 4 - Day 23: TCP flag encode/decode
# =========================================================================

def test_tcp_flags_encode_decode():
    """SYN|ACK encodes to 0x12; decoding 0x12 yields exactly those flags."""
    assert solution_2a_encode_flags(["SYN", "ACK"]) == 0x12
    assert set(solution_2b_decode_flags(0x12)) == {"SYN", "ACK"}


# =========================================================================
# Phase 4 - Day 24: Three-way handshake sequence numbers
# =========================================================================

def test_handshake_sequence_numbers():
    """SYN consumes one sequence number; server ACKs client_isn+1 and vice versa."""
    packets = solution_1_handshake_sequence_numbers(1000, 5000)
    assert packets[0]["flags"] == "SYN" and packets[0]["seq"] == 1000
    assert packets[1]["flags"] == "SYN-ACK"
    assert packets[1]["seq"] == 5000 and packets[1]["ack"] == 1001
    assert packets[2]["flags"] == "ACK"
    assert packets[2]["seq"] == 1001 and packets[2]["ack"] == 5001


# =========================================================================
# Phase 4 - Day 26: BDP and TCP window scaling
# =========================================================================

def test_bdp_and_window_scale():
    """1 Gbps x 100ms = 12.5 MB BDP; window-scale is a left shift by the factor."""
    bdp = solution_calculate_bdp(1, "gbps", 100)
    assert bdp["bdp_bits"] == 100_000_000.0
    assert bdp["bdp_bytes"] == 12_500_000.0
    assert bdp["optimal_window"] == 12_500_000
    # Scale factor 7 multiplies the advertised window by 2**7 = 128.
    assert solution_compute_window_scale(1000, 7) == 128000


# =========================================================================
# Phase 4 - Day 28: CUBIC congestion window
# =========================================================================

def test_cubic_cwnd_at_epoch_start():
    """At t=0 CUBIC reports a positive inflection K and starts in the concave phase."""
    result = solution_2_cubic_cwnd(100, 0)
    assert result["k"] > 0
    assert result["w_cubic_int"] == 30
    assert result["phase"] == "concave"


# =========================================================================
# Phase 4 - Day 30: Exponential RTO backoff
# =========================================================================

def test_exponential_backoff_doubles():
    """Each retransmission doubles the RTO: 200, 400, 800, 1600, 3200, 6400."""
    result = solution_3_exponential_backoff(200, 5)
    assert result["rto_sequence"] == [200, 400.0, 800.0, 1600.0, 3200.0, 6400.0]
    assert result["total_time_ms"] == 12600.0
