"""Pytest coverage for deterministic exercises in phases 8-10.

Covers pure-computation solutions only (TLS handshake/cert logic, latency and
DMA arithmetic, HFT data-center topology math). Nothing here opens sockets,
spawns threads, sleeps, or depends on wall-clock/random state.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from phase8_security_tls.exercises.exercise_day_58 import (
    solution_3_parse_cipher_suite,
    solution_5_handshake_latency,
)
from phase8_security_tls.exercises.exercise_day_59 import (
    solution_2_validate_chain,
    solution_5_monitor_expiry,
)
from phase9_low_latency_networking.exercises.exercise_day_64 import (
    solution_1 as prop_delay,
    solution_4 as store_forward_vs_cut_through,
    SPEED_OF_LIGHT,
)
from phase9_low_latency_networking.exercises.exercise_day_65 import (
    solution_1 as ring_buffer_stats,
    solution_4 as dma_transfer,
)
from phase10_hft_network_architecture.exercises.exercise_day_74 import (
    solution_1 as cable_latency,
    solution_2 as leaf_spine,
    solution_3 as distance_equalization,
    solution_4 as rack_placement,
)

# Fixed epoch used for cert validity math (avoids time.time()).
_NOW = 1_000_000_000
_DAY = 86400


# =========================================================================
# Phase 8 / Day 58: TLS handshake analysis
# =========================================================================

def test_parse_cipher_suite_tls13():
    """A TLS 1.3 suite has an implicit ECDHE exchange and is AEAD."""
    r = solution_3_parse_cipher_suite("TLS_AES_128_GCM_SHA256")
    assert r["tls_version"] == "1.3"
    assert r["cipher"] == "AES_128_GCM"
    assert r["mac"] == "SHA256"
    assert r["key_exchange"] == "ECDHE (implicit)"
    assert r["forward_secrecy"] is True
    assert r["aead"] is True


def test_parse_cipher_suite_tls12_variants():
    """TLS 1.2 suites split at _WITH_; CBC suites are not AEAD."""
    gcm = solution_3_parse_cipher_suite("TLS_ECDHE_RSA_WITH_AES_256_GCM_SHA384")
    assert gcm["tls_version"] == "1.2"
    assert gcm["key_exchange"] == "ECDHE_RSA"
    assert gcm["cipher"] == "AES_256_GCM"
    assert gcm["mac"] == "SHA384"
    assert gcm["forward_secrecy"] is True
    assert gcm["aead"] is True

    cbc = solution_3_parse_cipher_suite("TLS_RSA_WITH_AES_128_CBC_SHA256")
    assert cbc["key_exchange"] == "RSA"
    assert cbc["forward_secrecy"] is False  # static RSA, no PFS
    assert cbc["aead"] is False             # CBC+HMAC, not AEAD


def test_handshake_latency_rtt_and_ttfb():
    """RTT counts drive network latency; 0-RTT hides crypto behind first byte."""
    full12 = solution_5_handshake_latency("1.2", 10, 2, 3)
    assert full12["rtt_count"] == 2
    assert full12["network_latency_ms"] == 20
    assert full12["crypto_latency_ms"] == 5   # key_exchange + cert_verify
    assert full12["total_latency_ms"] == 25

    full13 = solution_5_handshake_latency("1.3", 10, 2, 3)
    assert full13["rtt_count"] == 1           # 1.3 full handshake is 1-RTT
    assert full13["total_latency_ms"] == 15

    zero_rtt = solution_5_handshake_latency("1.3", 10, 2, 3, resumed=True, zero_rtt=True)
    assert zero_rtt["mode"] == "0-RTT"
    assert zero_rtt["rtt_count"] == 0
    assert zero_rtt["time_to_first_byte_ms"] == 2  # crypto only, no network RTT


# =========================================================================
# Phase 8 / Day 59: X.509 chain validation & expiry monitoring
# =========================================================================

def _cert(cn, fp, signed_by, is_ca=False, sans=None, nb=None, na=None):
    """Build a minimal in-memory cert dict for chain validation."""
    return {
        "subject": {"CN": cn},
        "fingerprint": fp,
        "signed_by_fingerprint": signed_by,
        "validity": {
            "not_before": _NOW - _DAY if nb is None else nb,
            "not_after": _NOW + _DAY if na is None else na,
        },
        "extensions": {
            "subject_alt_names": sans or [],
            "basic_constraints": {"is_ca": is_ca},
        },
    }


def test_validate_chain_full_success():
    """A well-formed leaf->intermediate->root chain passes every check."""
    leaf = _cert("www.example.com", "LEAF", "INT", sans=["www.example.com"])
    inter = _cert("Int CA", "INT", "ROOT", is_ca=True)
    roots = [{"fingerprint": "ROOT", "subject": {"CN": "Root CA"}}]
    r = solution_2_validate_chain([leaf, inter], roots, "www.example.com", _NOW)
    assert r["valid"] is True
    assert r["root_matched"] == "Root CA"
    assert r["chain_length"] == 2
    assert r["checks_passed"] == [
        "chain_not_empty", "hostname_match", "validity_period",
        "signature_chain", "trusted_root", "ca_constraints",
    ]


def test_validate_chain_rejects_hostname_and_expiry():
    """Hostname mismatch fails early; an expired leaf fails after hostname."""
    leaf = _cert("www.example.com", "LEAF", "INT", sans=["www.example.com"])
    inter = _cert("Int CA", "INT", "ROOT", is_ca=True)
    roots = [{"fingerprint": "ROOT", "subject": {"CN": "Root CA"}}]

    bad_host = solution_2_validate_chain([leaf, inter], roots, "evil.com", _NOW)
    assert bad_host["valid"] is False
    assert bad_host["checks_passed"] == ["chain_not_empty"]

    expired_leaf = _cert("www.example.com", "LEAF", "INT",
                         sans=["www.example.com"], na=_NOW - 1)
    expired = solution_2_validate_chain([expired_leaf, inter], roots,
                                        "www.example.com", _NOW)
    assert expired["valid"] is False
    assert expired["checks_passed"] == ["chain_not_empty", "hostname_match"]


def test_monitor_expiry_buckets_certs():
    """Certs are bucketed valid/warning/critical/expired by days remaining."""
    certs = [
        {"name": "ok", "subject": "ok.com", "not_after": _NOW + 100 * _DAY, "auto_renew": True},
        {"name": "warn", "subject": "w.com", "not_after": _NOW + 20 * _DAY, "auto_renew": False},
        {"name": "crit", "subject": "c.com", "not_after": _NOW + 3 * _DAY, "auto_renew": True},
        {"name": "exp", "subject": "e.com", "not_after": _NOW - _DAY, "auto_renew": False},
    ]
    m = solution_5_monitor_expiry(certs, _NOW)
    assert m["total"] == 4
    assert (m["valid"], m["warning"], m["critical"], m["expired"]) == (1, 1, 1, 1)
    statuses = {r["name"]: r["status"] for r in m["certificates"]}
    assert statuses == {"ok": "valid", "warn": "warning",
                        "crit": "critical", "exp": "expired"}
    days = {r["name"]: r["days_remaining"] for r in m["certificates"]}
    assert days == {"ok": 100, "warn": 20, "crit": 3, "exp": -1}


# =========================================================================
# Phase 9 / Day 64: propagation & store-and-forward latency
# =========================================================================

def test_propagation_delay_fiber():
    """One-way fiber delay = distance / (c / 1.5); 300m ~= 1.501 microseconds."""
    d = prop_delay(300, "fiber")
    assert abs(d - 300 * 1.5 / SPEED_OF_LIGHT) < 1e-15
    assert abs(d - 1.5010384e-6) < 1e-9


def test_store_and_forward_vs_cut_through():
    """Cut-through only serializes the 14B header per hop, so it beats S&F."""
    r = store_forward_vs_cut_through(3, 1500, 10e9, 200)
    # 3 hops * (1500*8/10e9*1e9 + 200) = 3 * (1200 + 200) = 4200 ns
    assert r["store_and_forward_ns"] == 4200.0
    # 3 * (14*8/10e9*1e9 + 200) + full_serial = 3*(11.2+200) + 1200 = 1833.6
    assert abs(r["cut_through_ns"] - 1833.6) < 1e-9
    assert abs(r["savings_ns"] - 2366.4) < 1e-9
    assert r["cut_through_ns"] < r["store_and_forward_ns"]


# =========================================================================
# Phase 9 / Day 65: NIC ring buffer & DMA transfer math
# =========================================================================

def test_ring_buffer_overflow_drops():
    """11 produces into an 8-slot ring after 4 consumes -> 3 dropped, 7 occupied."""
    stats = ring_buffer_stats()
    assert stats["produced"] == 11
    assert stats["consumed"] == 4
    assert stats["dropped"] == 3
    assert stats["occupancy"] == 7


def test_dma_transfer_arithmetic():
    """Per-packet DMA = serialization + fixed setup; efficiency excludes setup."""
    r = dma_transfer(1000, 1500, 16, 100)
    assert r["per_packet_transfer_ns"] == 750.0        # 1500*8 / 16e9 * 1e9
    assert r["per_packet_total_ns"] == 850.0           # + 100ns setup
    assert r["total_time_us"] == 850.0                 # 1000 pkts
    assert abs(r["dma_efficiency_pct"] - (750.0 / 850.0 * 100)) < 1e-9


# =========================================================================
# Phase 10 / Day 74: HFT data-center topology & cabling
# =========================================================================

def test_cable_latency_differences():
    """Fiber one-way = 5 ns/m; RTT is double; copper is 4.35 ns/m."""
    results = cable_latency()
    assert len(results) == 5
    a1 = results[0]
    assert a1["rack_id"] == "A1"
    assert a1["distance_m"] == 3.0
    assert a1["fiber_one_way_ns"] == 15.0    # 3m * 5 ns/m
    assert a1["fiber_rtt_ns"] == 30.0
    assert abs(a1["copper_one_way_ns"] - 3.0 * 4.35) < 1e-9


def test_leaf_spine_topology():
    """8 leaves x 6 servers = 48 servers, 12 switches, 2-hop verified."""
    r = leaf_spine()
    assert r["num_servers"] == 48
    assert r["num_switches"] == 12           # 4 spines + 8 leaves
    assert r["hop_count_verified"] is True
    assert r["bisection_bandwidth_gbps"] == 1600  # 8*4*100 / 2


def test_distance_equalization():
    """Every rack is padded to the max distance (50m -> 250ns one-way)."""
    r = distance_equalization()
    assert r["equalized_latency_ns"] == 250.0   # 50m * 5 ns/m
    assert r["total_extra_cable_m"] == 177.1
    assert len(r["details"]) == 8
    # No rack exceeds the equalized latency.
    assert all(d["equalized_latency_ns"] == 250.0 for d in r["details"])


def test_rack_placement_picks_closest_free_cells():
    """Greedy Manhattan placement chooses 3 nearest unoccupied cells to the ME."""
    r = rack_placement()
    assert set(r["positions"]) == {(0, 3), (0, 7), (0, 2)}
    assert r["total_cable_m"] == 21.0        # (2+2+3) units * 3 m/unit
