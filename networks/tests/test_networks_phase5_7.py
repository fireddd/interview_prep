"""Pytest coverage for deterministic exercises in phases 5-7.

Covers pure-computation solution functions only (multicast address/MAC/TTL
math, DNS/HTTP/FIX parsing & encoding, binary message framing). Deliberately
avoids any solution that opens sockets, binds ports, spawns threads, sleeps,
or returns wall-clock timings.

Day 45 (ITCH) is intentionally NOT covered here; it is already tested in
test_networks_exercises.py.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from phase5_udp_multicast.exercises import exercise_day_34 as d34
from phase6_application_protocols.exercises import exercise_day_40 as d40
from phase6_application_protocols.exercises import exercise_day_41 as d41
from phase6_application_protocols.exercises import exercise_day_44 as d44
from phase7_socket_programming.exercises import exercise_day_48 as d48
from phase7_socket_programming.exercises import exercise_day_55 as d55

import pytest


# =========================================================================
# PHASE 5 -- Day 34: Multicast address concepts (pure computation)
# =========================================================================

def test_day34_classify_multicast_scope():
    """solution_1 classifies Class D addresses into their multicast scope."""
    assert d34.solution_1("224.0.0.1") == "link_local"
    assert d34.solution_1("232.1.1.1") == "ssm"
    assert d34.solution_1("239.1.1.1") == "admin_scoped"
    assert d34.solution_1("233.1.2.3") == "global"
    assert d34.solution_1("10.0.0.1") == "not_multicast"


def test_day34_multicast_mac_mapping():
    """solution_2 maps a multicast IP to its 01:00:5e low-23-bit MAC."""
    assert d34.solution_2("224.0.0.1") == "01:00:5e:00:00:01"
    assert d34.solution_2("239.1.2.3") == "01:00:5e:01:02:03"
    # 224.128.x drops the high bit of octet 2 -> same MAC as 224.0.x (ambiguity).
    assert d34.solution_2("224.128.1.1") == "01:00:5e:00:01:01"


def test_day34_ttl_scope_thresholds():
    """solution_3 maps a TTL value to its multicast scope band."""
    assert d34.solution_3(0) == "restricted"
    assert d34.solution_3(1) == "link_local"
    assert d34.solution_3(15) == "site_local"
    assert d34.solution_3(64) == "continent_to_continent"
    assert d34.solution_3(255) == "global"


def test_day34_mac_collision_detection():
    """solution_5 detects distinct IPs that collapse to the same multicast MAC."""
    # 224.1.1.1 and 224.129.1.1 share low-23 bits -> one MAC, two IPs.
    collisions = d34.solution_5(["224.1.1.1", "224.129.1.1", "239.2.2.2"])
    assert collisions == {"01:00:5e:01:01:01": ["224.1.1.1", "224.129.1.1"]}


# =========================================================================
# PHASE 6 -- Day 40: DNS header / QNAME / record-type helpers
# =========================================================================

def test_day40_parse_dns_header():
    """solution_1 unpacks the 12-byte DNS header into its bit fields."""
    # id=0x1234, flags=0x0100 (RD set), qdcount=1, others 0.
    parsed = d40.solution_1("1234" + "0100" + "0001" + "0000" * 3)
    assert parsed["id"] == 0x1234
    assert parsed["rd"] == 1
    assert parsed["qr"] == 0
    assert parsed["qdcount"] == 1
    assert parsed["ancount"] == 0


def test_day40_qname_wire_encoding():
    """solution_2 length-prefixes each label and terminates with a root byte."""
    assert d40.solution_2("example.com") == b"\x07example\x03com\x00"
    assert d40.solution_2("") == b"\x00"  # root


def test_day40_record_type_classifier():
    """solution_4 names known DNS record type codes and flags unknowns."""
    assert d40.solution_4(1) == "A"
    assert d40.solution_4(28) == "AAAA"
    assert d40.solution_4(99) == "UNKNOWN(99)"


# =========================================================================
# PHASE 6 -- Day 41: HTTP request parsing & response building
# =========================================================================

def test_day41_parse_http_request():
    """solution_1 splits an HTTP/1.1 request line + headers into fields."""
    parsed = d41.solution_1(
        "GET /index.html HTTP/1.1\r\nHost: example.com\r\n\r\n"
    )
    assert parsed["method"] == "GET"
    assert parsed["path"] == "/index.html"
    assert parsed["version"] == "HTTP/1.1"
    assert parsed["headers"]["Host"] == "example.com"


def test_day41_build_http_response():
    """solution_2 renders a response with an auto-computed Content-Length."""
    resp = d41.solution_2(200, {"Content-Type": "text/plain"}, "hi")
    assert resp.startswith("HTTP/1.1 200 OK\r\n")
    assert "Content-Length: 2\r\n" in resp
    assert resp.endswith("\r\n\r\nhi")


def test_day41_h2_stream_state_machine():
    """solution_4 advances the HTTP/2 stream FSM and rejects bad transitions."""
    assert d41.solution_4("idle", "send_headers") == "open"
    assert d41.solution_4("open", "send_end_stream") == "half_closed_local"
    assert d41.solution_4("half_closed_local", "recv_end_stream") == "closed"
    with pytest.raises(ValueError):
        d41.solution_4("idle", "send_request")


# =========================================================================
# PHASE 6 -- Day 44: FIX parsing / checksum / build round-trip / sequencing
# =========================================================================

def test_day44_parse_fix_message():
    """solution_1 parses SOH-delimited tag=value pairs into an int-keyed dict."""
    msg = "8=FIX.4.2\x019=12\x0135=D\x0110=000\x01"
    parsed = d44.solution_1(msg)
    assert parsed[8] == "FIX.4.2"
    assert parsed[35] == "D"
    assert parsed[10] == "000"


def test_day44_checksum_mod256():
    """solution_3 sums bytes mod 256 and zero-pads to 3 digits."""
    assert d44.solution_3("8=FIX.4.2\x019=5\x0135=0\x01") == "161"


def test_day44_build_parse_roundtrip():
    """solution_2 builds a wire message that solution_1 parses back correctly."""
    built = d44.solution_2({35: "D", 49: "SENDER", 56: "TARGET"})
    parsed = d44.solution_1(built)
    assert parsed[8] == "FIX.4.2"
    assert parsed[35] == "D"
    assert parsed[49] == "SENDER"
    assert parsed[56] == "TARGET"
    # Body length (tag 9) and checksum (tag 10) are self-consistent.
    assert parsed[9] == "25"
    assert parsed[10] == "195"


def test_day44_sequence_gap_detection():
    """solution_4's SequenceTracker flags OK / GAP / DUPLICATE inbound seqs."""
    tracker = d44.solution_4()
    assert tracker.next_outbound_seq() == 1
    assert tracker.next_outbound_seq() == 2
    assert tracker.validate_inbound_seq(1) == "OK"
    assert tracker.validate_inbound_seq(2) == "OK"
    assert tracker.validate_inbound_seq(5) == "GAP"       # jumped past 3,4
    assert tracker.validate_inbound_seq(3) == "DUPLICATE"  # already advanced


# =========================================================================
# PHASE 7 -- Day 48: manual inet_aton / inet_ntoa (pure struct packing)
# =========================================================================

def test_day48_inet_aton_ntoa_roundtrip():
    """solution_5 packs a dotted-quad to 4 bytes and back losslessly."""
    packed = d48.solution_5_manual_inet_aton("192.168.1.1")
    assert packed == b"\xc0\xa8\x01\x01"
    assert d48.solution_5_manual_inet_ntoa(packed) == "192.168.1.1"


def test_day48_inet_aton_rejects_bad_octet():
    """solution_5 raises on an out-of-range octet."""
    with pytest.raises(ValueError):
        d48.solution_5_manual_inet_aton("192.168.1.256")


# =========================================================================
# PHASE 7 -- Day 55: length-prefixed message framing (pure struct)
# =========================================================================

def test_day55_frame_encode_decode_roundtrip():
    """solution_5 encode/decode round-trips a typed, length-prefixed frame."""
    frame = d55.solution_5_encode(7, b"hello")
    assert frame == b"\x07\x00\x00\x00\x05hello"  # type(1B) + len(4B BE) + payload
    msg_type, payload = d55.solution_5_decode(frame)
    assert msg_type == 7
    assert payload == b"hello"


def test_day55_decode_rejects_length_mismatch():
    """solution_5_decode raises when the framed length disagrees with the data."""
    with pytest.raises(ValueError):
        d55.solution_5_decode(b"\x07\x00\x00\x00\x05hi")  # claims 5, has 2
