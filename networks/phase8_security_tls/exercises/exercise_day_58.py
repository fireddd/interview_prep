"""
Exercise Day 58: TLS Handshake
==============================

Computer Networks for HFT -- Phase 8 Security & TLS

Quiz Questions:

    1. How many round trips does a TLS 1.2 full handshake require before
       application data can flow?
       (a) 0-RTT -- data is sent with ClientHello
       (b) 1-RTT -- server encrypts immediately after ServerHello
       (c) 2-RTT -- ClientHello/ServerHello, then KeyExchange/Finished
       (d) 3-RTT -- an extra round trip is needed for certificate validation

    2. What key improvement in TLS 1.3 reduces the full handshake to 1-RTT?
       (a) The server certificate is no longer sent
       (b) The client sends key_share extensions in ClientHello, so the
           server can derive keys and encrypt from ServerHello onward
       (c) TLS 1.3 eliminates the Finished message entirely
       (d) TLS 1.3 uses only symmetric cryptography, skipping key exchange

    3. Why is TLS 1.3 0-RTT early data considered risky for trading
       operations like order submission?
       (a) 0-RTT data is sent unencrypted
       (b) 0-RTT data is vulnerable to replay attacks because it lacks
           full anti-replay guarantees, making it unsafe for non-idempotent
           operations
       (c) 0-RTT only works with RSA key exchange
       (d) 0-RTT reduces cipher strength to 64-bit keys

    4. Which cipher suite is mandatory in TLS 1.3?
       (a) TLS_RSA_WITH_AES_128_CBC_SHA256
       (b) TLS_ECDHE_RSA_WITH_AES_256_GCM_SHA384
       (c) TLS_AES_128_GCM_SHA256
       (d) TLS_CHACHA20_POLY1305_SHA256

    5. Why is forward secrecy particularly important for a trading firm
       that transmits order flow over TLS connections?
       (a) Forward secrecy makes TLS connections faster
       (b) If the server's long-term private key is later compromised,
           past session keys (derived via ephemeral ECDHE) cannot be
           recovered, protecting historical traffic
       (c) Forward secrecy prevents DNS spoofing attacks
       (d) Forward secrecy eliminates the need for certificate validation

    Answers: 1-c, 2-b, 3-b, 4-c, 5-b
"""

import struct
import hashlib
import hmac
import time
import os
import json


# -- Helpers ------------------------------------------------------------------

# TLS 1.3 cipher suites (IANA values)

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

TLS13_CIPHER_SUITES = {
    0x1301: {"name": "TLS_AES_128_GCM_SHA256", "key_len": 16, "iv_len": 12, "tag_len": 16, "hash": "sha256"},
    0x1302: {"name": "TLS_AES_256_GCM_SHA384", "key_len": 32, "iv_len": 12, "tag_len": 16, "hash": "sha384"},
    0x1303: {"name": "TLS_CHACHA20_POLY1305_SHA256", "key_len": 32, "iv_len": 12, "tag_len": 16, "hash": "sha256"},
    0x1304: {"name": "TLS_AES_128_CCM_SHA256", "key_len": 16, "iv_len": 12, "tag_len": 16, "hash": "sha256"},
    0x1305: {"name": "TLS_AES_128_CCM_8_SHA256", "key_len": 16, "iv_len": 12, "tag_len": 8, "hash": "sha256"},
}

# TLS handshake message types
HANDSHAKE_TYPES = {
    1: "ClientHello",
    2: "ServerHello",
    11: "Certificate",
    12: "ServerKeyExchange",
    13: "CertificateRequest",
    14: "ServerHelloDone",
    15: "CertificateVerify",
    16: "ClientKeyExchange",
    20: "Finished",
}

# TLS record content types
CONTENT_TYPES = {
    20: "ChangeCipherSpec",
    21: "Alert",
    22: "Handshake",
    23: "ApplicationData",
}


def _bytes_to_hex(data: bytes) -> str:
    return data.hex()


def _hex_to_bytes(hex_str: str) -> bytes:
    return bytes.fromhex(hex_str)


# =============================================================================
# Exercise 1: TLS ClientHello Builder
# =============================================================================

def exercise_1_build_client_hello(
    tls_version: tuple,
    cipher_suites: list,
    sni_hostname: str,
    alpn_protocols: list,
) -> dict:
    """Build a simplified TLS ClientHello message structure.

    Args:
        tls_version: (major, minor) e.g. (3, 3) for TLS 1.2, (3, 4) for TLS 1.3
        cipher_suites: list of cipher suite code integers (e.g. [0x1301, 0x1302])
        sni_hostname: hostname for SNI extension (e.g. "exchange.example.com")
        alpn_protocols: list of protocol strings (e.g. ["h2", "http/1.1"])

    Returns a dict with keys:
        "msg_type": 1 (ClientHello)
        "version": {"major": int, "minor": int}
        "random": 32-byte hex string (use os.urandom)
        "session_id": 32-byte hex string (use os.urandom)
        "cipher_suites": list of suite code ints
        "extensions": dict with:
            "sni": sni_hostname
            "alpn": alpn_protocols
            "supported_versions": list of (major, minor) tuples
            "key_share_groups": list of named group strings if TLS 1.3
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 2: TLS Handshake State Machine
# =============================================================================

class TLSHandshakeStateMachine:
    """Simulates TLS 1.2 and 1.3 handshake message sequences.

    Tracks the expected sequence of handshake messages and validates
    that messages arrive in the correct order.
    """

    def __init__(self, tls_version: str):
        """Initialize the state machine.

        Args:
            tls_version: "1.2" or "1.3"

        The machine should track:
            - self.version: the TLS version string
            - self.state: current state name (starts at "INIT")
            - self.messages_seen: list of message names processed so far
            - self.rtt_count: number of round trips completed
            - self.handshake_complete: bool
        """
        # TODO: Implement this function
        pass

    def process_message(self, msg_name: str, sender: str) -> dict:
        """Process a handshake message and advance state.

        Args:
            msg_name: e.g. "ClientHello", "ServerHello", "Finished"
            sender: "client" or "server"

        Returns dict with:
            "accepted": bool -- whether the message was valid for current state
            "new_state": str -- state after processing
            "error": str or None -- error description if rejected

        TLS 1.2 full handshake sequence:
            client: ClientHello -> server: ServerHello -> server: Certificate ->
            server: ServerKeyExchange -> server: ServerHelloDone ->
            client: ClientKeyExchange -> client: ChangeCipherSpec ->
            client: Finished -> server: ChangeCipherSpec -> server: Finished

        TLS 1.3 full handshake sequence:
            client: ClientHello -> server: ServerHello ->
            server: EncryptedExtensions -> server: Certificate ->
            server: CertificateVerify -> server: Finished ->
            client: Finished
        """
        # TODO: Implement this function
        pass

    def get_rtt_count(self) -> int:
        """Return the number of network round trips completed so far."""
        # TODO: Implement this function
        pass


# =============================================================================
# Exercise 3: Cipher Suite Parser and Validator
# =============================================================================

def exercise_3_parse_cipher_suite(suite_name: str) -> dict:
    """Parse a TLS cipher suite name into its component algorithms.

    Handles both TLS 1.2 and TLS 1.3 naming conventions.

    TLS 1.2 format: TLS_<KeyExchange>_WITH_<Cipher>_<MAC>
        Example: "TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256"
        -> key_exchange="ECDHE_RSA", cipher="AES_128_GCM", mac="SHA256"

    TLS 1.3 format: TLS_<Cipher>_<MAC>  (key exchange is always ECDHE)
        Example: "TLS_AES_128_GCM_SHA256"
        -> key_exchange="ECDHE (implicit)", cipher="AES_128_GCM", mac="SHA256"

    Returns dict with:
        "name": original suite name
        "tls_version": "1.2" or "1.3"
        "key_exchange": str
        "cipher": str
        "mac": str
        "forward_secrecy": bool (True if key_exchange contains "ECDHE" or "DHE")
        "aead": bool (True if cipher contains "GCM" or "CCM" or "CHACHA20")
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 4: Session Resumption Simulator
# =============================================================================

def exercise_4_session_resumption(
    mode: str,
    sessions: dict,
    client_id: str,
    session_data: dict = None,
) -> dict:
    """Simulate TLS session resumption mechanisms.

    Args:
        mode: "new", "resume_id", "resume_ticket", or "resume_psk"
        sessions: dict acting as server-side session store
            keys are session IDs, values are dicts with "master_secret",
            "cipher_suite", "created_at"
        client_id: identifier for the client
        session_data: for resume modes, dict with:
            "session_id": str (for resume_id)
            "ticket": str (for resume_ticket, hex-encoded)
            "psk_identity": str (for resume_psk)

    Returns dict with:
        "status": "new_session" | "resumed" | "fallback_new"
        "session_id": str
        "rtt_saved": int (0 for new, 1 for resumed, 2 for 0-RTT PSK)
        "cipher_suite": str
        "early_data": bool (True only for resume_psk)
        "detail": str (human-readable explanation)
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 5: TLS Handshake Latency Calculator
# =============================================================================

def exercise_5_handshake_latency(
    tls_version: str,
    rtt_ms: float,
    key_exchange_ms: float,
    cert_verify_ms: float,
    resumed: bool = False,
    zero_rtt: bool = False,
) -> dict:
    """Calculate total TLS handshake latency in milliseconds.

    Args:
        tls_version: "1.2" or "1.3"
        rtt_ms: one-way network latency * 2 (round-trip time)
        key_exchange_ms: ECDHE computation time (e.g., 0.1 to 0.5 ms)
        cert_verify_ms: certificate verification time (e.g., RSA ~1.0, ECDSA ~0.2)
        resumed: if True, session resumption (saves 1 RTT for 1.2, uses PSK for 1.3)
        zero_rtt: if True and tls_version is "1.3" and resumed, 0-RTT mode

    Latency breakdown:
        TLS 1.2 full:     2 * rtt_ms + key_exchange_ms + cert_verify_ms
        TLS 1.2 resumed:  1 * rtt_ms + key_exchange_ms
        TLS 1.3 full:     1 * rtt_ms + key_exchange_ms + cert_verify_ms
        TLS 1.3 resumed:  1 * rtt_ms + key_exchange_ms
        TLS 1.3 0-RTT:    0 * rtt_ms (early data sent immediately, but still
                           key_exchange_ms for the handshake completion)

    Returns dict with:
        "tls_version": str
        "mode": "full" | "resumed" | "0-RTT"
        "rtt_ms": float (input)
        "rtt_count": int (number of RTTs in the handshake)
        "network_latency_ms": rtt_count * rtt_ms
        "crypto_latency_ms": float
        "total_latency_ms": float
        "time_to_first_byte_ms": float (same as total_latency_ms for full/resumed,
            key_exchange_ms for 0-RTT since early data is sent immediately)
    """
    # TODO: Implement this function
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_build_client_hello(tls_version, cipher_suites, sni_hostname, alpn_protocols):
    is_tls13 = tls_version >= (3, 4)
    result = {
        "msg_type": 1,
        "version": {"major": tls_version[0], "minor": tls_version[1]},
        "random": os.urandom(32).hex(),
        "session_id": os.urandom(32).hex(),
        "cipher_suites": list(cipher_suites),
        "extensions": {
            "sni": sni_hostname,
            "alpn": list(alpn_protocols),
            "supported_versions": [(3, 4), (3, 3)] if is_tls13 else [(3, 3)],
            "key_share_groups": ["x25519", "secp256r1"] if is_tls13 else [],
        },
    }
    return result


class SolutionTLSHandshakeStateMachine:
    TLS12_SEQUENCE = [
        ("ClientHello", "client"),
        ("ServerHello", "server"),
        ("Certificate", "server"),
        ("ServerKeyExchange", "server"),
        ("ServerHelloDone", "server"),
        ("ClientKeyExchange", "client"),
        ("ChangeCipherSpec", "client"),
        ("Finished", "client"),
        ("ChangeCipherSpec", "server"),
        ("Finished", "server"),
    ]

    TLS13_SEQUENCE = [
        ("ClientHello", "client"),
        ("ServerHello", "server"),
        ("EncryptedExtensions", "server"),
        ("Certificate", "server"),
        ("CertificateVerify", "server"),
        ("Finished", "server"),
        ("Finished", "client"),
    ]

    # Messages where direction switches (approximation of RTT boundaries)
    TLS12_RTT_BOUNDARIES = {1, 5, 8}  # after ServerHelloDone, after client Finished, after server Finished
    TLS13_RTT_BOUNDARIES = {1, 5}     # after ServerHello+batch, after client Finished

    def __init__(self, tls_version):
        self.version = tls_version
        self.state = "INIT"
        self.messages_seen = []
        self.rtt_count = 0
        self.handshake_complete = False
        self._sequence = self.TLS12_SEQUENCE if tls_version == "1.2" else self.TLS13_SEQUENCE
        self._step = 0
        self._last_sender = None

    def process_message(self, msg_name, sender):
        if self.handshake_complete:
            return {"accepted": False, "new_state": self.state,
                    "error": "Handshake already complete"}

        if self._step >= len(self._sequence):
            return {"accepted": False, "new_state": self.state,
                    "error": "No more messages expected"}

        expected_name, expected_sender = self._sequence[self._step]
        if msg_name != expected_name or sender != expected_sender:
            return {
                "accepted": False,
                "new_state": self.state,
                "error": f"Expected {expected_name} from {expected_sender}, "
                         f"got {msg_name} from {sender}",
            }

        # Track RTT transitions (when sender changes direction)
        if self._last_sender is not None and sender != self._last_sender:
            self.rtt_count += 1
        self._last_sender = sender

        self.messages_seen.append(msg_name)
        self._step += 1
        self.state = f"AFTER_{msg_name.upper()}"

        if self._step == len(self._sequence):
            self.handshake_complete = True
            self.state = "CONNECTED"

        return {"accepted": True, "new_state": self.state, "error": None}

    def get_rtt_count(self):
        return self.rtt_count


def solution_3_parse_cipher_suite(suite_name):
    # Detect TLS 1.3 vs 1.2 by presence of "WITH"
    if "_WITH_" in suite_name:
        # TLS 1.2: TLS_<KeyExchange>_WITH_<Cipher>_<MAC>
        parts = suite_name.split("_WITH_")
        key_exchange = parts[0].replace("TLS_", "")
        remainder = parts[1]
        # The MAC is the last component after splitting; cipher is everything else
        # Handle cases like AES_128_GCM_SHA256 -> cipher=AES_128_GCM, mac=SHA256
        # and AES_256_CBC_SHA384 -> cipher=AES_256_CBC, mac=SHA384
        segments = remainder.split("_")
        mac = segments[-1]
        cipher = "_".join(segments[:-1])
        version = "1.2"
    else:
        # TLS 1.3: TLS_<Cipher>_<MAC>
        stripped = suite_name.replace("TLS_", "")
        segments = stripped.split("_")
        mac = segments[-1]
        cipher = "_".join(segments[:-1])
        key_exchange = "ECDHE (implicit)"
        version = "1.3"

    forward_secrecy = "DHE" in key_exchange.upper() or "ECDHE" in key_exchange.upper()
    aead = any(kw in cipher.upper() for kw in ["GCM", "CCM", "CHACHA20"])

    return {
        "name": suite_name,
        "tls_version": version,
        "key_exchange": key_exchange,
        "cipher": cipher,
        "mac": mac,
        "forward_secrecy": forward_secrecy,
        "aead": aead,
    }


def solution_4_session_resumption(mode, sessions, client_id, session_data=None):
    if mode == "new":
        sid = hashlib.sha256(f"{client_id}-{time.time()}".encode()).hexdigest()[:32]
        master_secret = os.urandom(48).hex()
        cipher_suite = "TLS_AES_128_GCM_SHA256"
        sessions[sid] = {
            "master_secret": master_secret,
            "cipher_suite": cipher_suite,
            "created_at": time.time(),
        }
        return {
            "status": "new_session",
            "session_id": sid,
            "rtt_saved": 0,
            "cipher_suite": cipher_suite,
            "early_data": False,
            "detail": "Full handshake performed; new session established",
        }

    if mode == "resume_id":
        sid = session_data.get("session_id", "") if session_data else ""
        if sid in sessions:
            return {
                "status": "resumed",
                "session_id": sid,
                "rtt_saved": 1,
                "cipher_suite": sessions[sid]["cipher_suite"],
                "early_data": False,
                "detail": "Session resumed via server-side session ID lookup",
            }
        # Fallback to full handshake
        new_sid = hashlib.sha256(f"{client_id}-{time.time()}".encode()).hexdigest()[:32]
        cipher_suite = "TLS_AES_128_GCM_SHA256"
        sessions[new_sid] = {
            "master_secret": os.urandom(48).hex(),
            "cipher_suite": cipher_suite,
            "created_at": time.time(),
        }
        return {
            "status": "fallback_new",
            "session_id": new_sid,
            "rtt_saved": 0,
            "cipher_suite": cipher_suite,
            "early_data": False,
            "detail": "Session ID not found; fell back to full handshake",
        }

    if mode == "resume_ticket":
        ticket_hex = session_data.get("ticket", "") if session_data else ""
        if ticket_hex:
            # Simulate decrypting the ticket to recover session state
            try:
                ticket_bytes = bytes.fromhex(ticket_hex)
                # Valid ticket: extract cipher suite hint from first bytes
                cipher_suite = "TLS_AES_128_GCM_SHA256"
                sid = hashlib.sha256(ticket_bytes).hexdigest()[:32]
                return {
                    "status": "resumed",
                    "session_id": sid,
                    "rtt_saved": 1,
                    "cipher_suite": cipher_suite,
                    "early_data": False,
                    "detail": "Session resumed via session ticket (server stateless)",
                }
            except ValueError:
                pass
        new_sid = hashlib.sha256(f"{client_id}-{time.time()}".encode()).hexdigest()[:32]
        cipher_suite = "TLS_AES_128_GCM_SHA256"
        sessions[new_sid] = {
            "master_secret": os.urandom(48).hex(),
            "cipher_suite": cipher_suite,
            "created_at": time.time(),
        }
        return {
            "status": "fallback_new",
            "session_id": new_sid,
            "rtt_saved": 0,
            "cipher_suite": cipher_suite,
            "early_data": False,
            "detail": "Invalid or missing ticket; fell back to full handshake",
        }

    if mode == "resume_psk":
        psk_id = session_data.get("psk_identity", "") if session_data else ""
        if psk_id in sessions:
            return {
                "status": "resumed",
                "session_id": psk_id,
                "rtt_saved": 2,
                "cipher_suite": sessions[psk_id]["cipher_suite"],
                "early_data": True,
                "detail": "TLS 1.3 PSK resumption with 0-RTT early data enabled",
            }
        new_sid = hashlib.sha256(f"{client_id}-{time.time()}".encode()).hexdigest()[:32]
        cipher_suite = "TLS_AES_128_GCM_SHA256"
        sessions[new_sid] = {
            "master_secret": os.urandom(48).hex(),
            "cipher_suite": cipher_suite,
            "created_at": time.time(),
        }
        return {
            "status": "fallback_new",
            "session_id": new_sid,
            "rtt_saved": 0,
            "cipher_suite": cipher_suite,
            "early_data": False,
            "detail": "PSK identity not found; fell back to full handshake",
        }

    raise ValueError(f"Unknown mode: {mode}")


def solution_5_handshake_latency(tls_version, rtt_ms, key_exchange_ms,
                                  cert_verify_ms, resumed=False, zero_rtt=False):
    if tls_version == "1.2":
        if resumed:
            mode = "resumed"
            rtt_count = 1
            crypto = key_exchange_ms
        else:
            mode = "full"
            rtt_count = 2
            crypto = key_exchange_ms + cert_verify_ms
    else:  # 1.3
        if resumed and zero_rtt:
            mode = "0-RTT"
            rtt_count = 0
            crypto = key_exchange_ms
        elif resumed:
            mode = "resumed"
            rtt_count = 1
            crypto = key_exchange_ms
        else:
            mode = "full"
            rtt_count = 1
            crypto = key_exchange_ms + cert_verify_ms

    network = rtt_count * rtt_ms
    total = network + crypto
    ttfb = crypto if mode == "0-RTT" else total

    return {
        "tls_version": tls_version,
        "mode": mode,
        "rtt_ms": rtt_ms,
        "rtt_count": rtt_count,
        "network_latency_ms": network,
        "crypto_latency_ms": crypto,
        "total_latency_ms": total,
        "time_to_first_byte_ms": ttfb,
    }


# =============================================================================
# Main -- Run and verify all solutions
# =============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 58 Solutions: TLS Handshake")
    print("=" * 60)

    # -- Solution 1: ClientHello Builder --
    print("\n--- Solution 1: TLS ClientHello Builder ---")
    hello13 = solution_1_build_client_hello(
        (3, 4), [0x1301, 0x1302, 0x1303], "exchange.cme.com", ["h2", "http/1.1"]
    )
    assert hello13["msg_type"] == 1
    assert hello13["version"]["major"] == 3 and hello13["version"]["minor"] == 4
    assert len(hello13["random"]) == 64  # 32 bytes hex
    assert len(hello13["session_id"]) == 64
    assert hello13["cipher_suites"] == [0x1301, 0x1302, 0x1303]
    assert hello13["extensions"]["sni"] == "exchange.cme.com"
    assert hello13["extensions"]["alpn"] == ["h2", "http/1.1"]
    assert (3, 4) in hello13["extensions"]["supported_versions"]
    assert len(hello13["extensions"]["key_share_groups"]) > 0
    print(f"  TLS 1.3 ClientHello: SNI={hello13['extensions']['sni']}")
    print(f"  Supported versions: {hello13['extensions']['supported_versions']}")
    print(f"  Key share groups: {hello13['extensions']['key_share_groups']}")

    hello12 = solution_1_build_client_hello(
        (3, 3), [0xC02F, 0xC030], "feed.nasdaq.com", ["http/1.1"]
    )
    assert hello12["extensions"]["key_share_groups"] == []
    assert hello12["extensions"]["supported_versions"] == [(3, 3)]
    print(f"  TLS 1.2 ClientHello: no key_share_groups (expected)")
    print("  Assertions passed.")

    # -- Solution 2: Handshake State Machine --
    print("\n--- Solution 2: TLS Handshake State Machine ---")
    sm12 = SolutionTLSHandshakeStateMachine("1.2")
    tls12_msgs = [
        ("ClientHello", "client"), ("ServerHello", "server"),
        ("Certificate", "server"), ("ServerKeyExchange", "server"),
        ("ServerHelloDone", "server"), ("ClientKeyExchange", "client"),
        ("ChangeCipherSpec", "client"), ("Finished", "client"),
        ("ChangeCipherSpec", "server"), ("Finished", "server"),
    ]
    for msg, sender in tls12_msgs:
        r = sm12.process_message(msg, sender)
        assert r["accepted"], f"TLS 1.2: {msg} from {sender} rejected: {r['error']}"
    assert sm12.handshake_complete
    assert sm12.get_rtt_count() >= 2
    print(f"  TLS 1.2 handshake: {len(sm12.messages_seen)} messages, "
          f"{sm12.get_rtt_count()} direction changes")

    sm13 = SolutionTLSHandshakeStateMachine("1.3")
    tls13_msgs = [
        ("ClientHello", "client"), ("ServerHello", "server"),
        ("EncryptedExtensions", "server"), ("Certificate", "server"),
        ("CertificateVerify", "server"), ("Finished", "server"),
        ("Finished", "client"),
    ]
    for msg, sender in tls13_msgs:
        r = sm13.process_message(msg, sender)
        assert r["accepted"], f"TLS 1.3: {msg} from {sender} rejected: {r['error']}"
    assert sm13.handshake_complete
    print(f"  TLS 1.3 handshake: {len(sm13.messages_seen)} messages, "
          f"{sm13.get_rtt_count()} direction changes")

    # Test invalid message order
    sm_bad = SolutionTLSHandshakeStateMachine("1.3")
    r = sm_bad.process_message("ServerHello", "server")
    assert not r["accepted"]
    print(f"  Invalid order rejected: {r['error']}")
    print("  Assertions passed.")

    # -- Solution 3: Cipher Suite Parser --
    print("\n--- Solution 3: Cipher Suite Parser ---")
    suites_to_test = [
        "TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256",
        "TLS_ECDHE_ECDSA_WITH_AES_256_GCM_SHA384",
        "TLS_RSA_WITH_AES_128_CBC_SHA256",
        "TLS_AES_128_GCM_SHA256",
        "TLS_CHACHA20_POLY1305_SHA256",
    ]
    for name in suites_to_test:
        parsed = solution_3_parse_cipher_suite(name)
        print(f"  {name}")
        print(f"    version={parsed['tls_version']} kx={parsed['key_exchange']} "
              f"cipher={parsed['cipher']} mac={parsed['mac']} "
              f"FS={parsed['forward_secrecy']} AEAD={parsed['aead']}")

    p1 = solution_3_parse_cipher_suite("TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256")
    assert p1["tls_version"] == "1.2"
    assert p1["key_exchange"] == "ECDHE_RSA"
    assert p1["cipher"] == "AES_128_GCM"
    assert p1["forward_secrecy"] is True
    assert p1["aead"] is True

    p2 = solution_3_parse_cipher_suite("TLS_RSA_WITH_AES_128_CBC_SHA256")
    assert p2["forward_secrecy"] is False
    assert p2["aead"] is False

    p3 = solution_3_parse_cipher_suite("TLS_AES_128_GCM_SHA256")
    assert p3["tls_version"] == "1.3"
    assert p3["forward_secrecy"] is True  # implicit ECDHE
    print("  Assertions passed.")

    # -- Solution 4: Session Resumption --
    print("\n--- Solution 4: Session Resumption Simulator ---")
    store = {}
    new = solution_4_session_resumption("new", store, "client-001")
    assert new["status"] == "new_session"
    assert new["rtt_saved"] == 0
    sid = new["session_id"]
    print(f"  New session: id={sid[:16]}... rtt_saved={new['rtt_saved']}")

    resumed = solution_4_session_resumption(
        "resume_id", store, "client-001", {"session_id": sid}
    )
    assert resumed["status"] == "resumed"
    assert resumed["rtt_saved"] == 1
    print(f"  Resumed (ID): rtt_saved={resumed['rtt_saved']}")

    bad_resume = solution_4_session_resumption(
        "resume_id", store, "client-001", {"session_id": "nonexistent"}
    )
    assert bad_resume["status"] == "fallback_new"
    print(f"  Bad ID: status={bad_resume['status']}")

    ticket = os.urandom(128).hex()
    ticket_resume = solution_4_session_resumption(
        "resume_ticket", store, "client-002", {"ticket": ticket}
    )
    assert ticket_resume["status"] == "resumed"
    assert ticket_resume["rtt_saved"] == 1
    print(f"  Resumed (ticket): rtt_saved={ticket_resume['rtt_saved']}")

    psk_id = new["session_id"]
    psk_resume = solution_4_session_resumption(
        "resume_psk", store, "client-001", {"psk_identity": psk_id}
    )
    assert psk_resume["status"] == "resumed"
    assert psk_resume["rtt_saved"] == 2
    assert psk_resume["early_data"] is True
    print(f"  Resumed (PSK 0-RTT): rtt_saved={psk_resume['rtt_saved']} "
          f"early_data={psk_resume['early_data']}")
    print("  Assertions passed.")

    # -- Solution 5: Handshake Latency Calculator --
    print("\n--- Solution 5: TLS Handshake Latency Calculator ---")
    scenarios = [
        ("1.2", 0.5, 0.3, 1.0, False, False),  # TLS 1.2 full
        ("1.2", 0.5, 0.3, 1.0, True, False),   # TLS 1.2 resumed
        ("1.3", 0.5, 0.3, 0.2, False, False),   # TLS 1.3 full, ECDSA
        ("1.3", 0.5, 0.3, 0.2, True, False),    # TLS 1.3 resumed
        ("1.3", 0.5, 0.3, 0.2, True, True),     # TLS 1.3 0-RTT
    ]
    for ver, rtt, kx, cv, res, zrtt in scenarios:
        lat = solution_5_handshake_latency(ver, rtt, kx, cv, res, zrtt)
        print(f"  TLS {lat['tls_version']} {lat['mode']:>8s}: "
              f"RTTs={lat['rtt_count']} network={lat['network_latency_ms']:.1f}ms "
              f"crypto={lat['crypto_latency_ms']:.1f}ms "
              f"total={lat['total_latency_ms']:.1f}ms "
              f"TTFB={lat['time_to_first_byte_ms']:.1f}ms")

    # Verify specific values
    full12 = solution_5_handshake_latency("1.2", 0.5, 0.3, 1.0)
    assert full12["rtt_count"] == 2
    assert abs(full12["total_latency_ms"] - 2.3) < 0.01  # 2*0.5 + 0.3 + 1.0

    full13 = solution_5_handshake_latency("1.3", 0.5, 0.3, 0.2)
    assert full13["rtt_count"] == 1
    assert abs(full13["total_latency_ms"] - 1.0) < 0.01  # 1*0.5 + 0.3 + 0.2

    zero_rtt = solution_5_handshake_latency("1.3", 0.5, 0.3, 0.2, True, True)
    assert zero_rtt["rtt_count"] == 0
    assert zero_rtt["mode"] == "0-RTT"
    assert abs(zero_rtt["time_to_first_byte_ms"] - 0.3) < 0.01
    print("  Assertions passed.")

    print("\n" + "=" * 60)
    print("All Day 58 solutions executed and verified successfully.")
    print("=" * 60)
