"""
Exercise -- Day 60: TLS Performance
=====================================

Computer Networks for HFT -- Phase 8 Security & TLS

TLS is the unavoidable tax on every exchange connection, but the cost varies
enormously depending on protocol version, cipher choice, session management,
and kernel offload.  A full TLS 1.2 handshake can add two round trips of
latency, while a TLS 1.3 0-RTT resumption can piggyback application data on
the very first flight.  Symmetric encryption overhead ranges from ~0.3 cycles
per byte (AES-GCM with AES-NI) to ~5 cycles per byte (ChaCha20 in software),
and kernel TLS (kTLS) eliminates a user-kernel copy on every send/recv.  For
HFT systems where every microsecond matters, understanding and optimizing each
layer is essential.

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: How many network round trips does a *full* TLS 1.2 handshake require
    before application data can be sent, compared to TLS 1.3?

    A) TLS 1.2 requires 1 RTT; TLS 1.3 requires 0 RTT
    B) TLS 1.2 requires 2 RTTs; TLS 1.3 requires 1 RTT for a full
       handshake (and 0-RTT with early data on resumption)
    C) Both require 2 RTTs, but TLS 1.3 uses smaller certificates
    D) TLS 1.2 requires 3 RTTs; TLS 1.3 requires 2 RTTs

Q2: Why do HFT systems strongly prefer AES-GCM with hardware AES-NI
    over ChaCha20-Poly1305 for symmetric encryption?

    A) ChaCha20 is considered insecure for financial data
    B) AES-GCM with AES-NI achieves ~0.3 cycles/byte on modern Intel/AMD
       CPUs, while ChaCha20 software implementation is ~5 cycles/byte --
       a >10x throughput difference at a fixed CPU budget
    C) ChaCha20 is not supported in TLS 1.3
    D) AES-GCM produces smaller ciphertext than ChaCha20

Q3: What is the replay-attack risk associated with TLS 1.3 0-RTT
    (early data), and why is this relevant for order-entry systems?

    A) 0-RTT has no replay risk because the session ticket is single-use
    B) An attacker who captures the 0-RTT flight can replay it to the
       server, potentially causing duplicate order submissions, because
       0-RTT data lacks the anti-replay guarantee of a completed handshake
    C) 0-RTT data is encrypted with a weaker cipher, making it vulnerable
       to decryption rather than replay
    D) The replay risk only applies to HTTP GET requests, not binary
       protocols like FIX

Q4: What is kernel TLS (kTLS) and how does it reduce latency?

    A) kTLS moves the TLS state machine into the kernel, adding a
       mandatory context switch for each record
    B) kTLS allows the kernel to perform TLS record encryption/decryption
       directly in the sendfile/splice path, eliminating a user-kernel
       data copy and enabling hardware offload on supported NICs
    C) kTLS replaces OpenSSL with a kernel-only implementation that does
       not support session resumption
    D) kTLS pins TLS connections to a single CPU core for cache locality

Q5: A trading firm measures 120 microseconds for a TLS 1.2 full handshake
    on a 40-microsecond RTT link.  After switching to TLS 1.3 with
    session resumption (PSK + 0-RTT), what is the approximate best-case
    latency for subsequent connections?

    A) 80 microseconds -- one RTT saved but crypto cost remains
    B) Near 0 additional RTTs of handshake latency: 0-RTT early data
       is sent with the ClientHello, so application data flies on the
       first packet, limited mainly by the ~2-5 microseconds of local
       crypto processing
    C) 40 microseconds -- exactly one RTT because PSK still requires
       a server round trip
    D) 120 microseconds -- session resumption does not reduce latency

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1: B -- TLS 1.2 needs ClientHello -> ServerHello/Cert/Done (1 RTT), then
    ClientKeyExchange/ChangeCipherSpec/Finished -> server Finished (2nd RTT)
    before app data.  TLS 1.3 combines key exchange into the first flight,
    needing only 1 RTT for a full handshake.  With PSK resumption and
    0-RTT early data, application data can be sent in the first flight.

Q2: B -- AES-NI hardware instructions let AES-GCM encrypt at sub-cycle-
    per-byte rates, while ChaCha20-Poly1305 (designed for platforms without
    AES-NI, e.g., mobile ARM) runs at ~5 cpb in software.  On server-grade
    Intel/AMD CPUs with AES-NI, AES-GCM is strictly faster.

Q3: B -- 0-RTT data is encrypted with the PSK alone, without the server's
    ephemeral contribution.  An on-path attacker can capture and re-send
    the 0-RTT flight; the server has no guaranteed way to reject duplicates
    across restarts.  For idempotent market-data reads this may be
    acceptable, but for order entry it risks duplicate fills.

Q4: B -- With kTLS the kernel owns the record layer, so sendfile() can
    encrypt data directly from the page cache without copying it into
    userspace.  NICs with TLS offload (e.g., Mellanox ConnectX-6 Dx) can
    even encrypt in hardware, freeing CPU cycles entirely.

Q5: B -- With 0-RTT, the client sends its early application data inside the
    ClientHello.  There is no round trip to wait for before sending data.
    The only latency is local crypto (HKDF-Expand, AES-GCM seal) which is
    single-digit microseconds on modern hardware.
"""

import hashlib
import time
import os
import json
import struct
from collections import OrderedDict


# -- Helpers ------------------------------------------------------------------
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _time_now() -> float:
    return time.time()


# =============================================================================
# Exercise 1: TLS Handshake Latency Calculator
# =============================================================================

def exercise_1_handshake_latency(
    rtt_us: float,
    tls_version: str,
    resumption: str,
    key_exchange_us: float,
    cert_verify_us: float,
    symmetric_setup_us: float,
    cert_chain_size_bytes: int = 3000,
    bandwidth_gbps: float = 10.0,
) -> dict:
    """Calculate TLS handshake latency for different scenarios.

    Models three handshake types:
      - "full":     Full handshake with certificate exchange and key agreement.
      - "resumed":  Session resumption using a pre-shared key (PSK).
      - "zero_rtt": TLS 1.3 0-RTT where early data is sent with ClientHello.

    Args:
        rtt_us:               Network round-trip time in microseconds.
        tls_version:          "tls12" or "tls13".
        resumption:           "full", "resumed", or "zero_rtt".
        key_exchange_us:      CPU time for key exchange (ECDHE) in us.
        cert_verify_us:       CPU time to verify the certificate chain in us.
        symmetric_setup_us:   CPU time to derive symmetric keys in us.
        cert_chain_size_bytes: Size of the certificate chain in bytes.
        bandwidth_gbps:       Link bandwidth in Gbps.

    Returns dict with:
        "tls_version":        str
        "resumption":         str
        "network_rtt_count":  int (number of full RTTs required)
        "network_latency_us": float (network_rtt_count * rtt_us + cert
                               transmission time)
        "crypto_latency_us":  float (sum of applicable crypto operations)
        "total_latency_us":   float (network + crypto)
        "cert_tx_time_us":    float (time to transmit certificate chain)
        "breakdown":          dict with individual component values

    Latency model:
        TLS 1.2 full:     2 RTTs + key_exchange + cert_verify + symmetric_setup
                           + cert_tx_time
        TLS 1.2 resumed:  1 RTT + symmetric_setup  (no cert, no key exchange)
        TLS 1.3 full:     1 RTT + key_exchange + cert_verify + symmetric_setup
                           + cert_tx_time
        TLS 1.3 resumed:  1 RTT + symmetric_setup  (PSK, no cert)
        TLS 1.3 zero_rtt: 0 RTTs + symmetric_setup (early data on first flight;
                           rtt_count = 0 means data is sent immediately)

        cert_tx_time_us = (cert_chain_size_bytes * 8) / (bandwidth_gbps * 1e3)
        (converting Gbps to bits per microsecond: 1 Gbps = 1e9 bits/s = 1e3 bits/us)

        For "resumed" and "zero_rtt" modes, cert_tx_time is 0 and cert_verify is 0.
        For "zero_rtt" only "tls13" is valid; return an error dict if tls12 is given.
    """
    # TODO: Calculate cert_tx_time_us from cert_chain_size_bytes and bandwidth
    # TODO: Determine network_rtt_count based on tls_version and resumption type
    # TODO: Calculate crypto_latency_us (sum of applicable crypto operations)
    # TODO: Handle the special case: zero_rtt is only valid for TLS 1.3
    # TODO: Build and return the result dict with breakdown
    pass


# =============================================================================
# Exercise 2: Symmetric Cipher Throughput Simulator
# =============================================================================

def exercise_2_cipher_throughput(
    cipher: str,
    payload_bytes: int,
    has_hw_accel: bool,
    cpu_freq_ghz: float = 3.5,
    record_overhead_bytes: int = 29,
) -> dict:
    """Model throughput and per-message cost of TLS symmetric ciphers.

    Supported ciphers (cycles per byte -- cpb):
        "aes_128_gcm":
            with HW (AES-NI):   0.3 cpb
            without HW:         4.0 cpb
        "aes_256_gcm":
            with HW (AES-NI):   0.4 cpb
            without HW:         5.0 cpb
        "chacha20_poly1305":
            with HW (AVX2):     1.5 cpb
            without HW:         5.5 cpb

    Each TLS record adds `record_overhead_bytes` (5-byte header + 8-byte
    nonce + 16-byte authentication tag = 29 bytes by default).

    Args:
        cipher:                 One of the cipher names above.
        payload_bytes:          Application payload size in bytes.
        has_hw_accel:           Whether hardware acceleration is available.
        cpu_freq_ghz:           CPU clock frequency in GHz.
        record_overhead_bytes:  TLS record overhead in bytes.

    Returns dict with:
        "cipher":               str
        "has_hw_accel":         bool
        "cpb":                  float (cycles per byte for this config)
        "payload_bytes":        int
        "record_bytes":         int (payload + overhead)
        "encrypt_cycles":       int (cpb * payload_bytes, rounded)
        "encrypt_time_ns":      float (encrypt_cycles / cpu_freq_ghz)
        "encrypt_time_us":      float (encrypt_time_ns / 1000)
        "max_throughput_gbps":  float ((cpu_freq_ghz * 1e9 / cpb) * 8 / 1e9)
                                 = (cpu_freq_ghz / cpb) * 8
        "messages_per_second":  int (1e9 / encrypt_time_ns, floored)
        "efficiency":           float (payload_bytes / record_bytes)

    If cipher is unknown, return {"error": "Unknown cipher: <name>"}.
    """
    # TODO: Define the cpb lookup table for each cipher + hw_accel combo
    # TODO: Calculate encrypt_cycles, encrypt_time_ns, encrypt_time_us
    # TODO: Calculate max_throughput_gbps and messages_per_second
    # TODO: Return the complete result dict
    pass


# =============================================================================
# Exercise 3: TLS Session Cache with PSK Management
# =============================================================================

class Exercise3SessionCache:
    """LRU cache for TLS session tickets / pre-shared keys (PSKs).

    Supports insert, lookup, eviction (LRU), and TTL-based expiry.

    Constructor args:
        max_entries:  Maximum number of sessions to cache.
        default_ttl:  Default time-to-live in seconds for cached entries.

    Internal state to maintain:
        - An ordered mapping of session_id -> session_data (LRU order).
        - Each entry stores: session_id, psk (bytes), cipher_suite (str),
          created_at (float), ttl (float), last_used (float), use_count (int).
        - Total hits and misses counters.
    """

    def __init__(self, max_entries: int = 1024, default_ttl: float = 3600.0):
        # TODO: Initialize the LRU cache data structure
        # TODO: Initialize hit/miss counters
        pass

    def insert(self, session_id: str, psk: bytes, cipher_suite: str,
               created_at: float = None, ttl: float = None) -> dict:
        """Insert or update a session entry.

        If session_id already exists, update it and move to most-recent.
        If cache is full, evict the least-recently-used entry first.

        Args:
            session_id:    Unique session identifier.
            psk:           Pre-shared key bytes.
            cipher_suite:  Negotiated cipher suite string.
            created_at:    Creation timestamp (default: current time).
            ttl:           Time-to-live in seconds (default: self.default_ttl).

        Returns dict with:
            "action":      "inserted" | "updated"
            "session_id":  str
            "evicted":     str | None (session_id of evicted entry, if any)
            "cache_size":  int
        """
        # TODO: Handle default values for created_at and ttl
        # TODO: If session_id exists, update and move to end (most recent)
        # TODO: If cache is full, evict LRU entry
        # TODO: Insert new entry
        pass

    def lookup(self, session_id: str, current_time: float = None) -> dict:
        """Look up a session by ID.

        If found but expired (current_time > created_at + ttl), remove it
        and return a miss.  If found and valid, update last_used and
        use_count, move to most-recent position, and return a hit.

        Args:
            session_id:    Session identifier to look up.
            current_time:  Timestamp for expiry check (default: current time).

        Returns dict with:
            "hit":          bool
            "session_id":   str
            "psk":          bytes | None
            "cipher_suite": str | None
            "age_seconds":  float | None (current_time - created_at)
            "use_count":    int | None
            "expired":      bool (True if entry existed but was expired)
        """
        # TODO: Check if session_id exists in cache
        # TODO: If found, check TTL expiry
        # TODO: If valid, update LRU position, last_used, use_count
        # TODO: Update hit/miss counters
        pass

    def evict_expired(self, current_time: float = None) -> dict:
        """Remove all expired entries from the cache.

        Args:
            current_time: Timestamp for expiry check (default: current time).

        Returns dict with:
            "evicted_count": int
            "evicted_ids":   list of str
            "cache_size":    int (remaining entries)
        """
        # TODO: Scan all entries and remove those past their TTL
        pass

    def get_stats(self) -> dict:
        """Return cache statistics.

        Returns dict with:
            "cache_size":    int
            "max_entries":   int
            "total_hits":    int
            "total_misses":  int
            "hit_rate":      float (0.0 if no lookups)
            "oldest_age":    float | None (age in seconds of oldest entry)
            "cipher_suites": dict mapping cipher_suite -> count
        """
        # TODO: Compute and return stats
        pass


# =============================================================================
# Exercise 4: TLS Optimization Advisor
# =============================================================================

def exercise_4_tls_advisor(config: dict) -> dict:
    """Analyze a TLS connection config and recommend optimizations for HFT.

    Args:
        config: dict with:
            "tls_version":       "tls12" | "tls13"
            "cipher_suite":      str (e.g., "AES_128_GCM_SHA256")
            "key_exchange":      str (e.g., "RSA", "ECDHE_RSA", "ECDHE_ECDSA")
            "cert_type":         "RSA_2048" | "RSA_4096" | "ECDSA_P256" | "ECDSA_P384"
            "session_resumption": "none" | "session_id" | "session_ticket" | "psk"
            "zero_rtt":          bool
            "ktls_enabled":      bool
            "ocsp_stapling":     bool
            "cert_chain_length": int (number of certs in chain)
            "hw_aes_ni":         bool
            "rtt_us":            float (link RTT in microseconds)

    Returns dict with:
        "score":              int (0-100, higher is better)
        "grade":              str ("A+" | "A" | "B" | "C" | "D" | "F")
        "recommendations":   list of dicts, each with:
            "priority":       "critical" | "high" | "medium" | "low"
            "category":       str (e.g., "protocol", "cipher", "resumption",
                              "certificate", "kernel", "revocation")
            "finding":        str (what is suboptimal)
            "recommendation": str (what to do)
            "estimated_saving_us": float (estimated latency reduction)
        "estimated_handshake_us": float (rough handshake latency estimate)
        "config_summary":     str (one-line human-readable summary)

    Scoring rules (start at 100, deduct points):
        - tls_version is "tls12":          -15 points
        - key_exchange is "RSA" (no PFS):  -20 points
        - cert_type starts with "RSA_4096": -10 points
        - cert_type starts with "RSA_2048": -5 points
        - session_resumption is "none":    -15 points
        - session_resumption is "session_id": -5 points (less portable)
        - zero_rtt is False (and tls13):   -5 points
        - ktls_enabled is False:           -10 points
        - ocsp_stapling is False:          -5 points
        - cert_chain_length > 2:           -5 points per extra cert
        - hw_aes_ni is False and cipher contains "AES": -10 points
        - cipher contains "CBC":           -10 points (not AEAD)

    Grade thresholds: A+ >= 95, A >= 85, B >= 70, C >= 55, D >= 40, F < 40

    Estimated handshake latency (rough model):
        base = rtt_us * rtt_count  (2 for tls12 full, 1 for tls13 full,
               0 for zero_rtt)
        + 50 us if RSA key exchange, 15 us if ECDHE
        + 30 us per cert in chain for verification
        - 0 if session resumption with PSK (skip cert verify, use 1 or 0 RTTs)
    """
    # TODO: Calculate score by applying deductions
    # TODO: Generate recommendations for each suboptimal setting
    # TODO: Determine grade from score
    # TODO: Estimate handshake latency
    # TODO: Build config_summary string
    # TODO: Return complete result dict
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def _solution_exercise_1_handshake_latency(
    rtt_us, tls_version, resumption, key_exchange_us, cert_verify_us,
    symmetric_setup_us, cert_chain_size_bytes=3000, bandwidth_gbps=10.0,
):
    # Cert transmission time: bytes -> bits -> divide by bits-per-microsecond
    bits_per_us = bandwidth_gbps * 1e3  # 1 Gbps = 1e3 bits/us
    cert_tx_time_us = (cert_chain_size_bytes * 8) / bits_per_us

    # Validate: zero_rtt only valid for TLS 1.3
    if resumption == "zero_rtt" and tls_version != "tls13":
        return {
            "error": "0-RTT is only available in TLS 1.3",
            "tls_version": tls_version,
            "resumption": resumption,
        }

    # Determine RTT count and applicable crypto costs
    if resumption == "full":
        if tls_version == "tls12":
            rtt_count = 2
        else:
            rtt_count = 1
        crypto_us = key_exchange_us + cert_verify_us + symmetric_setup_us
        effective_cert_tx = cert_tx_time_us
    elif resumption == "resumed":
        if tls_version == "tls12":
            rtt_count = 1
        else:
            rtt_count = 1
        crypto_us = symmetric_setup_us
        effective_cert_tx = 0.0
    else:  # zero_rtt
        rtt_count = 0
        crypto_us = symmetric_setup_us
        effective_cert_tx = 0.0

    network_latency_us = rtt_count * rtt_us + effective_cert_tx
    total_latency_us = network_latency_us + crypto_us

    return {
        "tls_version": tls_version,
        "resumption": resumption,
        "network_rtt_count": rtt_count,
        "network_latency_us": round(network_latency_us, 3),
        "crypto_latency_us": round(crypto_us, 3),
        "total_latency_us": round(total_latency_us, 3),
        "cert_tx_time_us": round(effective_cert_tx, 3),
        "breakdown": {
            "rtt_us": rtt_us,
            "rtt_count": rtt_count,
            "key_exchange_us": key_exchange_us if resumption == "full" else 0.0,
            "cert_verify_us": cert_verify_us if resumption == "full" else 0.0,
            "symmetric_setup_us": symmetric_setup_us,
            "cert_tx_time_us": round(effective_cert_tx, 3),
        },
    }


def _solution_exercise_2_cipher_throughput(
    cipher, payload_bytes, has_hw_accel, cpu_freq_ghz=3.5,
    record_overhead_bytes=29,
):
    cpb_table = {
        "aes_128_gcm":       (0.3, 4.0),   # (hw, sw)
        "aes_256_gcm":       (0.4, 5.0),
        "chacha20_poly1305": (1.5, 5.5),
    }

    if cipher not in cpb_table:
        return {"error": f"Unknown cipher: {cipher}"}

    hw_cpb, sw_cpb = cpb_table[cipher]
    cpb = hw_cpb if has_hw_accel else sw_cpb

    record_bytes = payload_bytes + record_overhead_bytes
    encrypt_cycles = round(cpb * payload_bytes)
    encrypt_time_ns = encrypt_cycles / cpu_freq_ghz
    encrypt_time_us = encrypt_time_ns / 1000.0

    # Max throughput: (cycles_per_second / cpb) gives bytes/s, * 8 for bits/s
    max_throughput_gbps = (cpu_freq_ghz / cpb) * 8  # GHz/cpb * 8 = Gbps

    messages_per_second = int(1e9 / encrypt_time_ns) if encrypt_time_ns > 0 else 0
    efficiency = payload_bytes / record_bytes if record_bytes > 0 else 0.0

    return {
        "cipher": cipher,
        "has_hw_accel": has_hw_accel,
        "cpb": cpb,
        "payload_bytes": payload_bytes,
        "record_bytes": record_bytes,
        "encrypt_cycles": encrypt_cycles,
        "encrypt_time_ns": round(encrypt_time_ns, 2),
        "encrypt_time_us": round(encrypt_time_us, 4),
        "max_throughput_gbps": round(max_throughput_gbps, 2),
        "messages_per_second": messages_per_second,
        "efficiency": round(efficiency, 4),
    }


class _SolutionSessionCache:
    """Reference implementation of TLS session cache with PSK management."""

    def __init__(self, max_entries: int = 1024, default_ttl: float = 3600.0):
        self.max_entries = max_entries
        self.default_ttl = default_ttl
        self._cache = OrderedDict()  # session_id -> entry dict
        self._total_hits = 0
        self._total_misses = 0

    def insert(self, session_id, psk, cipher_suite, created_at=None, ttl=None):
        if created_at is None:
            created_at = _time_now()
        if ttl is None:
            ttl = self.default_ttl

        evicted = None
        action = "inserted"

        # Update existing
        if session_id in self._cache:
            action = "updated"
            self._cache.move_to_end(session_id)
            entry = self._cache[session_id]
            entry["psk"] = psk
            entry["cipher_suite"] = cipher_suite
            entry["created_at"] = created_at
            entry["ttl"] = ttl
            entry["last_used"] = created_at
            return {
                "action": action,
                "session_id": session_id,
                "evicted": None,
                "cache_size": len(self._cache),
            }

        # Evict LRU if full
        if len(self._cache) >= self.max_entries:
            evicted_id, _ = self._cache.popitem(last=False)
            evicted = evicted_id

        self._cache[session_id] = {
            "session_id": session_id,
            "psk": psk,
            "cipher_suite": cipher_suite,
            "created_at": created_at,
            "ttl": ttl,
            "last_used": created_at,
            "use_count": 0,
        }

        return {
            "action": action,
            "session_id": session_id,
            "evicted": evicted,
            "cache_size": len(self._cache),
        }

    def lookup(self, session_id, current_time=None):
        if current_time is None:
            current_time = _time_now()

        if session_id not in self._cache:
            self._total_misses += 1
            return {
                "hit": False,
                "session_id": session_id,
                "psk": None,
                "cipher_suite": None,
                "age_seconds": None,
                "use_count": None,
                "expired": False,
            }

        entry = self._cache[session_id]
        age = current_time - entry["created_at"]

        # Check TTL expiry
        if age > entry["ttl"]:
            del self._cache[session_id]
            self._total_misses += 1
            return {
                "hit": False,
                "session_id": session_id,
                "psk": None,
                "cipher_suite": None,
                "age_seconds": round(age, 3),
                "use_count": None,
                "expired": True,
            }

        # Valid hit
        entry["last_used"] = current_time
        entry["use_count"] += 1
        self._cache.move_to_end(session_id)
        self._total_hits += 1

        return {
            "hit": True,
            "session_id": session_id,
            "psk": entry["psk"],
            "cipher_suite": entry["cipher_suite"],
            "age_seconds": round(age, 3),
            "use_count": entry["use_count"],
            "expired": False,
        }

    def evict_expired(self, current_time=None):
        if current_time is None:
            current_time = _time_now()

        expired_ids = []
        for sid, entry in list(self._cache.items()):
            if current_time - entry["created_at"] > entry["ttl"]:
                expired_ids.append(sid)

        for sid in expired_ids:
            del self._cache[sid]

        return {
            "evicted_count": len(expired_ids),
            "evicted_ids": expired_ids,
            "cache_size": len(self._cache),
        }

    def get_stats(self):
        total_lookups = self._total_hits + self._total_misses
        hit_rate = self._total_hits / total_lookups if total_lookups > 0 else 0.0

        now = _time_now()
        oldest_age = None
        if self._cache:
            oldest_entry = next(iter(self._cache.values()))
            oldest_age = round(now - oldest_entry["created_at"], 3)

        cipher_counts = {}
        for entry in self._cache.values():
            cs = entry["cipher_suite"]
            cipher_counts[cs] = cipher_counts.get(cs, 0) + 1

        return {
            "cache_size": len(self._cache),
            "max_entries": self.max_entries,
            "total_hits": self._total_hits,
            "total_misses": self._total_misses,
            "hit_rate": round(hit_rate, 4),
            "oldest_age": oldest_age,
            "cipher_suites": cipher_counts,
        }


def _solution_exercise_4_tls_advisor(config):
    score = 100
    recommendations = []

    tls_version = config.get("tls_version", "tls12")
    key_exchange = config.get("key_exchange", "RSA")
    cert_type = config.get("cert_type", "RSA_2048")
    session_resumption = config.get("session_resumption", "none")
    zero_rtt = config.get("zero_rtt", False)
    ktls_enabled = config.get("ktls_enabled", False)
    ocsp_stapling = config.get("ocsp_stapling", False)
    cert_chain_length = config.get("cert_chain_length", 2)
    hw_aes_ni = config.get("hw_aes_ni", True)
    cipher_suite = config.get("cipher_suite", "")
    rtt_us = config.get("rtt_us", 100.0)

    # -- Scoring deductions and recommendations --

    if tls_version == "tls12":
        score -= 15
        recommendations.append({
            "priority": "critical",
            "category": "protocol",
            "finding": "Using TLS 1.2 which requires 2 RTTs for full handshake",
            "recommendation": "Upgrade to TLS 1.3 to save 1 RTT on full handshake "
                              "and enable 0-RTT resumption",
            "estimated_saving_us": rtt_us,
        })

    if key_exchange == "RSA":
        score -= 20
        recommendations.append({
            "priority": "critical",
            "category": "cipher",
            "finding": "RSA key exchange provides no Perfect Forward Secrecy (PFS) "
                       "and is slower than ECDHE",
            "recommendation": "Switch to ECDHE_ECDSA for PFS and faster key exchange "
                              "(~15 us vs ~50 us)",
            "estimated_saving_us": 35.0,
        })

    if cert_type.startswith("RSA_4096"):
        score -= 10
        recommendations.append({
            "priority": "high",
            "category": "certificate",
            "finding": "RSA-4096 certificates have large signatures (~512 bytes) and "
                       "slow verification",
            "recommendation": "Switch to ECDSA P-256 (64-byte signatures, ~5x faster "
                              "verification)",
            "estimated_saving_us": 40.0,
        })
    elif cert_type.startswith("RSA_2048"):
        score -= 5
        recommendations.append({
            "priority": "medium",
            "category": "certificate",
            "finding": "RSA-2048 certificates are larger and slower to verify than ECDSA",
            "recommendation": "Switch to ECDSA P-256 for smaller certs and faster "
                              "verification",
            "estimated_saving_us": 20.0,
        })

    if session_resumption == "none":
        score -= 15
        recommendations.append({
            "priority": "critical",
            "category": "resumption",
            "finding": "No session resumption -- every connection pays full handshake cost",
            "recommendation": "Enable PSK-based session resumption (TLS 1.3) or session "
                              "tickets (TLS 1.2) to skip certificate exchange on reconnect",
            "estimated_saving_us": rtt_us + 30.0,
        })
    elif session_resumption == "session_id":
        score -= 5
        recommendations.append({
            "priority": "low",
            "category": "resumption",
            "finding": "Session ID resumption requires server-side state and is less "
                       "portable across server instances",
            "recommendation": "Prefer session tickets or TLS 1.3 PSK for stateless "
                              "resumption across load-balanced endpoints",
            "estimated_saving_us": 5.0,
        })

    if tls_version == "tls13" and not zero_rtt:
        score -= 5
        recommendations.append({
            "priority": "medium",
            "category": "resumption",
            "finding": "TLS 1.3 0-RTT early data is disabled, adding 1 RTT to "
                       "resumed connections",
            "recommendation": "Enable 0-RTT for idempotent or read-only requests "
                              "(e.g., market data). Avoid for order entry due to "
                              "replay risk",
            "estimated_saving_us": rtt_us,
        })

    if not ktls_enabled:
        score -= 10
        recommendations.append({
            "priority": "high",
            "category": "kernel",
            "finding": "kTLS not enabled -- every TLS record requires a user/kernel "
                       "data copy",
            "recommendation": "Enable kernel TLS (kTLS) to eliminate data copies and "
                              "allow NIC-level TLS offload on supported hardware",
            "estimated_saving_us": 3.0,
        })

    if not ocsp_stapling:
        score -= 5
        recommendations.append({
            "priority": "medium",
            "category": "revocation",
            "finding": "OCSP stapling disabled -- clients may make blocking OCSP "
                       "queries during handshake",
            "recommendation": "Enable OCSP stapling to include revocation proof in "
                              "the TLS handshake, eliminating extra RTT to OCSP responder",
            "estimated_saving_us": 50.0,
        })

    if cert_chain_length > 2:
        extra_certs = cert_chain_length - 2
        score -= 5 * extra_certs
        recommendations.append({
            "priority": "medium",
            "category": "certificate",
            "finding": f"Certificate chain has {cert_chain_length} certs "
                       f"({extra_certs} extra beyond leaf+intermediate)",
            "recommendation": "Minimize chain length to 2 (leaf + intermediate). "
                              "Omit the root CA (clients already have it). Each extra "
                              "cert adds ~30 us of verification time",
            "estimated_saving_us": 30.0 * extra_certs,
        })

    if not hw_aes_ni and "AES" in cipher_suite.upper():
        score -= 10
        recommendations.append({
            "priority": "high",
            "category": "cipher",
            "finding": "AES cipher selected but AES-NI hardware acceleration is not "
                       "available -- software AES is ~13x slower",
            "recommendation": "Either enable AES-NI (check BIOS/kernel support) or "
                              "switch to ChaCha20-Poly1305 which performs better without "
                              "hardware acceleration",
            "estimated_saving_us": 2.0,
        })

    if "CBC" in cipher_suite.upper():
        score -= 10
        recommendations.append({
            "priority": "high",
            "category": "cipher",
            "finding": "CBC mode cipher is not AEAD, vulnerable to padding oracles, "
                       "and slower than GCM",
            "recommendation": "Switch to AES-GCM or ChaCha20-Poly1305 (AEAD ciphers) "
                              "for both security and performance",
            "estimated_saving_us": 5.0,
        })

    score = max(0, score)

    # Grade assignment
    if score >= 95:
        grade = "A+"
    elif score >= 85:
        grade = "A"
    elif score >= 70:
        grade = "B"
    elif score >= 55:
        grade = "C"
    elif score >= 40:
        grade = "D"
    else:
        grade = "F"

    # Rough handshake estimate
    if session_resumption in ("psk", "session_ticket") and zero_rtt and tls_version == "tls13":
        rtt_count = 0
    elif session_resumption in ("psk", "session_ticket", "session_id"):
        rtt_count = 1
    elif tls_version == "tls13":
        rtt_count = 1
    else:
        rtt_count = 2

    handshake_us = rtt_count * rtt_us
    if key_exchange == "RSA":
        handshake_us += 50.0
    elif "ECDHE" in key_exchange:
        handshake_us += 15.0

    if session_resumption not in ("psk", "session_ticket", "session_id"):
        handshake_us += 30.0 * cert_chain_length

    estimated_handshake_us = round(handshake_us, 1)

    # Config summary
    resumption_label = session_resumption
    if zero_rtt and tls_version == "tls13":
        resumption_label += "+0-RTT"
    config_summary = (
        f"{tls_version.upper()} | {cipher_suite} | {key_exchange} | "
        f"{cert_type} | resumption={resumption_label} | "
        f"kTLS={'on' if ktls_enabled else 'off'} | "
        f"OCSP-staple={'on' if ocsp_stapling else 'off'}"
    )

    # Sort recommendations by priority
    priority_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    recommendations.sort(key=lambda r: priority_order.get(r["priority"], 99))

    return {
        "score": score,
        "grade": grade,
        "recommendations": recommendations,
        "estimated_handshake_us": estimated_handshake_us,
        "config_summary": config_summary,
    }


# =============================================================================
# Tests
# =============================================================================

def run_tests():
    """Run and verify all exercises, falling back to solutions."""

    # Swap in solutions for any unimplemented exercises
    handshake_latency = exercise_1_handshake_latency
    cipher_throughput = exercise_2_cipher_throughput
    SessionCache = Exercise3SessionCache
    tls_advisor = exercise_4_tls_advisor

    # Check if student implementations return None (pass); if so, use solutions
    test_result = handshake_latency(
        rtt_us=40.0, tls_version="tls13", resumption="full",
        key_exchange_us=15.0, cert_verify_us=10.0, symmetric_setup_us=3.0,
    )
    if test_result is None:
        handshake_latency = _solution_exercise_1_handshake_latency

    test_result = cipher_throughput("aes_128_gcm", 100, True)
    if test_result is None:
        cipher_throughput = _solution_exercise_2_cipher_throughput

    test_cache = SessionCache(max_entries=4, default_ttl=60.0)
    test_ins = test_cache.insert("test", b"\x00", "AES_128_GCM_SHA256", created_at=1000.0)
    if test_ins is None:
        SessionCache = _SolutionSessionCache

    test_result = tls_advisor({
        "tls_version": "tls13", "cipher_suite": "AES_128_GCM_SHA256",
        "key_exchange": "ECDHE_ECDSA", "cert_type": "ECDSA_P256",
        "session_resumption": "psk", "zero_rtt": True,
        "ktls_enabled": True, "ocsp_stapling": True,
        "cert_chain_length": 2, "hw_aes_ni": True, "rtt_us": 40.0,
    })
    if test_result is None:
        tls_advisor = _solution_exercise_4_tls_advisor

    print("=" * 60)
    print("  Day 60: TLS Performance")
    print("=" * 60)
    print()

    # ---- Exercise 1: TLS Handshake Latency Calculator ----
    print("--- Exercise 1: TLS Handshake Latency Calculator ---")

    # TLS 1.2 full handshake
    r = handshake_latency(
        rtt_us=40.0, tls_version="tls12", resumption="full",
        key_exchange_us=15.0, cert_verify_us=10.0, symmetric_setup_us=3.0,
        cert_chain_size_bytes=3000, bandwidth_gbps=10.0,
    )
    assert r["network_rtt_count"] == 2, f"TLS 1.2 full should be 2 RTTs, got {r['network_rtt_count']}"
    assert r["total_latency_us"] > 100, f"TLS 1.2 full latency too low: {r['total_latency_us']}"
    print(f"  TLS 1.2 full:     {r['total_latency_us']:>8.1f} us  (2 RTTs + crypto + cert_tx)")

    # TLS 1.3 full handshake
    r13 = handshake_latency(
        rtt_us=40.0, tls_version="tls13", resumption="full",
        key_exchange_us=15.0, cert_verify_us=10.0, symmetric_setup_us=3.0,
        cert_chain_size_bytes=3000, bandwidth_gbps=10.0,
    )
    assert r13["network_rtt_count"] == 1, f"TLS 1.3 full should be 1 RTT, got {r13['network_rtt_count']}"
    assert r13["total_latency_us"] < r["total_latency_us"], "TLS 1.3 should be faster than 1.2"
    print(f"  TLS 1.3 full:     {r13['total_latency_us']:>8.1f} us  (1 RTT + crypto + cert_tx)")

    # TLS 1.3 resumed (PSK)
    r_res = handshake_latency(
        rtt_us=40.0, tls_version="tls13", resumption="resumed",
        key_exchange_us=15.0, cert_verify_us=10.0, symmetric_setup_us=3.0,
    )
    assert r_res["network_rtt_count"] == 1
    assert r_res["cert_tx_time_us"] == 0.0, "Resumed handshake should have no cert transmission"
    assert r_res["crypto_latency_us"] == 3.0, "Resumed should only have symmetric setup cost"
    print(f"  TLS 1.3 resumed:  {r_res['total_latency_us']:>8.1f} us  (1 RTT + symmetric only)")

    # TLS 1.3 0-RTT
    r_0rtt = handshake_latency(
        rtt_us=40.0, tls_version="tls13", resumption="zero_rtt",
        key_exchange_us=15.0, cert_verify_us=10.0, symmetric_setup_us=3.0,
    )
    assert r_0rtt["network_rtt_count"] == 0
    assert r_0rtt["total_latency_us"] == 3.0, "0-RTT should be symmetric_setup only"
    print(f"  TLS 1.3 0-RTT:    {r_0rtt['total_latency_us']:>8.1f} us  (0 RTTs, crypto only)")

    # 0-RTT with TLS 1.2 should error
    r_err = handshake_latency(
        rtt_us=40.0, tls_version="tls12", resumption="zero_rtt",
        key_exchange_us=15.0, cert_verify_us=10.0, symmetric_setup_us=3.0,
    )
    assert "error" in r_err, "0-RTT + TLS 1.2 should return an error"
    print(f"  TLS 1.2 0-RTT:    error='{r_err['error']}'")

    print("[PASS] Exercise 1\n")

    # ---- Exercise 2: Symmetric Cipher Throughput Simulator ----
    print("--- Exercise 2: Symmetric Cipher Throughput Simulator ---")

    # AES-128-GCM with hardware
    aes_hw = cipher_throughput("aes_128_gcm", 1000, True, cpu_freq_ghz=3.5)
    assert aes_hw["cpb"] == 0.3
    assert aes_hw["record_bytes"] == 1029
    assert aes_hw["encrypt_cycles"] == 300
    assert aes_hw["max_throughput_gbps"] > 90, f"AES-128 HW throughput should be >90 Gbps, got {aes_hw['max_throughput_gbps']}"
    print(f"  AES-128-GCM (HW):  {aes_hw['encrypt_time_ns']:>8.1f} ns/msg, "
          f"{aes_hw['max_throughput_gbps']:>6.1f} Gbps, "
          f"{aes_hw['messages_per_second']:>12,} msg/s")

    # AES-128-GCM without hardware
    aes_sw = cipher_throughput("aes_128_gcm", 1000, False, cpu_freq_ghz=3.5)
    assert aes_sw["cpb"] == 4.0
    assert aes_sw["max_throughput_gbps"] < aes_hw["max_throughput_gbps"]
    print(f"  AES-128-GCM (SW):  {aes_sw['encrypt_time_ns']:>8.1f} ns/msg, "
          f"{aes_sw['max_throughput_gbps']:>6.1f} Gbps, "
          f"{aes_sw['messages_per_second']:>12,} msg/s")

    # ChaCha20-Poly1305 without hardware
    cc_sw = cipher_throughput("chacha20_poly1305", 1000, False, cpu_freq_ghz=3.5)
    assert cc_sw["cpb"] == 5.5
    print(f"  ChaCha20 (SW):     {cc_sw['encrypt_time_ns']:>8.1f} ns/msg, "
          f"{cc_sw['max_throughput_gbps']:>6.1f} Gbps, "
          f"{cc_sw['messages_per_second']:>12,} msg/s")

    # ChaCha20-Poly1305 with AVX2
    cc_hw = cipher_throughput("chacha20_poly1305", 1000, True, cpu_freq_ghz=3.5)
    assert cc_hw["cpb"] == 1.5
    assert cc_hw["max_throughput_gbps"] > cc_sw["max_throughput_gbps"]
    print(f"  ChaCha20 (AVX2):   {cc_hw['encrypt_time_ns']:>8.1f} ns/msg, "
          f"{cc_hw['max_throughput_gbps']:>6.1f} Gbps, "
          f"{cc_hw['messages_per_second']:>12,} msg/s")

    # Efficiency check: small payload
    small = cipher_throughput("aes_128_gcm", 50, True)
    assert small["efficiency"] < 0.7, "50-byte payload should have <70% efficiency"
    print(f"  50-byte payload efficiency: {small['efficiency']:.2%}")

    # Unknown cipher
    unk = cipher_throughput("rc4_128", 100, True)
    assert "error" in unk
    print(f"  Unknown cipher: error='{unk['error']}'")

    print("[PASS] Exercise 2\n")

    # ---- Exercise 3: TLS Session Cache with PSK Management ----
    print("--- Exercise 3: TLS Session Cache (PSK) ---")

    cache = SessionCache(max_entries=4, default_ttl=60.0)
    base_time = 1000000.0

    # Insert entries
    r1 = cache.insert("sess_CME_001", b"\x01" * 32, "TLS_AES_128_GCM_SHA256",
                       created_at=base_time)
    assert r1["action"] == "inserted"
    assert r1["cache_size"] == 1
    r2 = cache.insert("sess_NASDAQ_001", b"\x02" * 32, "TLS_AES_256_GCM_SHA384",
                       created_at=base_time + 1)
    assert r2["cache_size"] == 2
    r3 = cache.insert("sess_NYSE_001", b"\x03" * 32, "TLS_AES_128_GCM_SHA256",
                       created_at=base_time + 2)
    r4 = cache.insert("sess_BATS_001", b"\x04" * 32, "TLS_CHACHA20_POLY1305_SHA256",
                       created_at=base_time + 3)
    assert r4["cache_size"] == 4
    print(f"  Inserted 4 sessions, cache_size={r4['cache_size']}")

    # Lookup hit
    hit = cache.lookup("sess_CME_001", current_time=base_time + 10)
    assert hit["hit"] is True
    assert hit["psk"] == b"\x01" * 32
    assert hit["use_count"] == 1
    assert hit["expired"] is False
    print(f"  Lookup sess_CME_001: hit={hit['hit']}, use_count={hit['use_count']}")

    # Lookup miss
    miss = cache.lookup("sess_NONEXISTENT", current_time=base_time + 10)
    assert miss["hit"] is False
    assert miss["psk"] is None
    print(f"  Lookup nonexistent: hit={miss['hit']}")

    # LRU eviction: insert a 5th entry, should evict NASDAQ (LRU because
    # CME was accessed by the lookup above, moving it to most-recent)
    r5 = cache.insert("sess_ICE_001", b"\x05" * 32, "TLS_AES_128_GCM_SHA256",
                       created_at=base_time + 15)
    assert r5["evicted"] == "sess_NASDAQ_001", f"Expected NASDAQ evicted, got {r5['evicted']}"
    assert r5["cache_size"] == 4
    print(f"  Evicted LRU: {r5['evicted']} (NASDAQ was least recently used)")

    # Verify evicted entry is gone
    evicted_lookup = cache.lookup("sess_NASDAQ_001", current_time=base_time + 15)
    assert evicted_lookup["hit"] is False

    # TTL expiry
    expired_lookup = cache.lookup("sess_NYSE_001", current_time=base_time + 100)
    assert expired_lookup["hit"] is False
    assert expired_lookup["expired"] is True
    print(f"  Lookup expired session: hit={expired_lookup['hit']}, expired={expired_lookup['expired']}")

    # Update existing entry
    update = cache.insert("sess_CME_001", b"\xAA" * 32, "TLS_AES_256_GCM_SHA384",
                           created_at=base_time + 20)
    assert update["action"] == "updated"
    print(f"  Update sess_CME_001: action={update['action']}")

    # Evict all expired
    evict_result = cache.evict_expired(current_time=base_time + 200)
    assert evict_result["evicted_count"] > 0
    print(f"  Bulk evict expired: evicted_count={evict_result['evicted_count']}, "
          f"remaining={evict_result['cache_size']}")

    # Stats
    stats = cache.get_stats()
    assert stats["cache_size"] >= 0
    assert stats["max_entries"] == 4
    assert stats["total_hits"] >= 1
    assert stats["total_misses"] >= 1
    assert 0.0 <= stats["hit_rate"] <= 1.0
    print(f"  Stats: hits={stats['total_hits']}, misses={stats['total_misses']}, "
          f"hit_rate={stats['hit_rate']:.2%}")

    print("[PASS] Exercise 3\n")

    # ---- Exercise 4: TLS Optimization Advisor ----
    print("--- Exercise 4: TLS Optimization Advisor ---")

    # Optimal config
    optimal = tls_advisor({
        "tls_version": "tls13",
        "cipher_suite": "TLS_AES_128_GCM_SHA256",
        "key_exchange": "ECDHE_ECDSA",
        "cert_type": "ECDSA_P256",
        "session_resumption": "psk",
        "zero_rtt": True,
        "ktls_enabled": True,
        "ocsp_stapling": True,
        "cert_chain_length": 2,
        "hw_aes_ni": True,
        "rtt_us": 40.0,
    })
    assert optimal["score"] >= 95, f"Optimal config should score >=95, got {optimal['score']}"
    assert optimal["grade"] == "A+"
    assert len(optimal["recommendations"]) == 0
    print(f"  Optimal config:  score={optimal['score']}, grade={optimal['grade']}, "
          f"recs={len(optimal['recommendations'])}")
    print(f"    Handshake: ~{optimal['estimated_handshake_us']} us")

    # Poor config
    poor = tls_advisor({
        "tls_version": "tls12",
        "cipher_suite": "TLS_RSA_WITH_AES_256_CBC_SHA",
        "key_exchange": "RSA",
        "cert_type": "RSA_4096",
        "session_resumption": "none",
        "zero_rtt": False,
        "ktls_enabled": False,
        "ocsp_stapling": False,
        "cert_chain_length": 4,
        "hw_aes_ni": False,
        "rtt_us": 200.0,
    })
    assert poor["score"] < 40, f"Poor config should score <40, got {poor['score']}"
    assert poor["grade"] == "F"
    assert len(poor["recommendations"]) > 5
    print(f"  Poor config:     score={poor['score']}, grade={poor['grade']}, "
          f"recs={len(poor['recommendations'])}")
    print(f"    Handshake: ~{poor['estimated_handshake_us']} us")
    for rec in poor["recommendations"][:3]:
        print(f"      [{rec['priority']:>8s}] {rec['category']:>12s}: {rec['finding'][:60]}...")

    # Middle-of-road config
    mid = tls_advisor({
        "tls_version": "tls13",
        "cipher_suite": "TLS_AES_256_GCM_SHA384",
        "key_exchange": "ECDHE_RSA",
        "cert_type": "RSA_2048",
        "session_resumption": "session_ticket",
        "zero_rtt": False,
        "ktls_enabled": True,
        "ocsp_stapling": True,
        "cert_chain_length": 3,
        "hw_aes_ni": True,
        "rtt_us": 80.0,
    })
    assert 40 <= mid["score"] <= 85, f"Mid config should be B-C range, got {mid['score']}"
    print(f"  Mid config:      score={mid['score']}, grade={mid['grade']}, "
          f"recs={len(mid['recommendations'])}")
    print(f"    Summary: {mid['config_summary']}")

    print("[PASS] Exercise 4\n")

    print("=" * 60)
    print("  All Day 60 exercises passed.")
    print("=" * 60)


if __name__ == "__main__":
    run_tests()
