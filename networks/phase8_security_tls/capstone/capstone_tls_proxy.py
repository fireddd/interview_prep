"""
TLS Proxy Simulator -- Capstone Project (Phase 8)
Implements: TLS 1.2/1.3 handshake simulation, cipher suite benchmarking,
TCP proxy with TLS termination, session resumption with 0-RTT,
encryption overhead measurement with/without TLS baseline comparison.
Designed for Computer Networks study targeting HFT firm interviews.

Key concepts covered:
- TLS 1.2 (2-RTT) vs TLS 1.3 (1-RTT) handshake latency
- Cipher suite performance: AES-128-GCM, AES-256-GCM, ChaCha20-Poly1305
- RSA-2048 vs ECDHE key exchange cost
- TLS termination proxy architecture
- Session ticket resumption and 0-RTT
- Encryption overhead impact on HFT message latency
"""

import hashlib
import hmac
import os
import time
from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# CipherSuite
# ---------------------------------------------------------------------------

@dataclass
class CipherSuite:
    """Models a TLS cipher suite with simulated performance characteristics."""
    name: str
    key_bits: int
    key_exchange: str       # RSA-2048 or ECDHE
    kx_latency_us: float    # key exchange cost in microseconds
    enc_throughput_mbps: float
    dec_throughput_mbps: float

    def encrypt(self, plaintext: bytes) -> bytes:
        """Simulate encryption: HMAC-SHA256 as stand-in, returns tag+data."""
        key = os.urandom(self.key_bits // 8)
        tag = hmac.new(key, plaintext, hashlib.sha256).digest()[:16]
        return tag + plaintext

    def decrypt(self, ciphertext: bytes) -> bytes:
        return ciphertext[16:]

    def encrypt_latency_us(self, msg_bytes: int) -> float:
        return (msg_bytes / (self.enc_throughput_mbps * 1e6 / 8)) * 1e6

    def decrypt_latency_us(self, msg_bytes: int) -> float:
        return (msg_bytes / (self.dec_throughput_mbps * 1e6 / 8)) * 1e6


SUITES = {
    "TLS_AES_128_GCM_SHA256": CipherSuite(
        "TLS_AES_128_GCM_SHA256", 128, "ECDHE",
        120.0, enc_throughput_mbps=6400, dec_throughput_mbps=6500),
    "TLS_AES_256_GCM_SHA384": CipherSuite(
        "TLS_AES_256_GCM_SHA384", 256, "ECDHE",
        120.0, enc_throughput_mbps=5800, dec_throughput_mbps=5900),
    "TLS_CHACHA20_POLY1305_SHA256": CipherSuite(
        "TLS_CHACHA20_POLY1305_SHA256", 256, "ECDHE",
        110.0, enc_throughput_mbps=4800, dec_throughput_mbps=4900),
    "TLS_RSA_AES_128_GCM_SHA256": CipherSuite(
        "TLS_RSA_AES_128_GCM_SHA256", 128, "RSA-2048",
        1500.0, enc_throughput_mbps=6400, dec_throughput_mbps=6500),
}


# ---------------------------------------------------------------------------
# TLSHandshake
# ---------------------------------------------------------------------------

@dataclass
class HandshakeStep:
    direction: str   # "C->S" or "S->C"
    messages: list[str] = field(default_factory=list)
    latency_us: float = 0.0


class TLSHandshake:
    """Simulates TLS 1.2 and 1.3 handshake sequences with timing."""
    RTT_US = 50.0

    def __init__(self, version: str, suite: CipherSuite):
        self.version, self.suite = version, suite
        self.steps: list[HandshakeStep] = []
        self.total_us = 0.0
        self.session_id = ""

    def execute(self) -> float:
        self.steps.clear()
        self.total_us = 0.0
        if self.version == "TLS1.2":
            self._handshake_12()
        elif self.version == "TLS1.3":
            self._handshake_13()
        else:
            raise ValueError(f"Unknown version: {self.version}")
        self.session_id = hashlib.sha256(os.urandom(32)).hexdigest()[:16]
        return self.total_us

    def _add_step(self, direction: str, messages: list[str],
                  extra_us: float = 0.0) -> None:
        latency = self.RTT_US / 2 + extra_us
        self.steps.append(HandshakeStep(direction, list(messages), latency))
        self.total_us += latency

    def _handshake_12(self) -> None:
        """TLS 1.2: 2-RTT handshake."""
        self._add_step("C->S", ["ClientHello"])
        self._add_step("S->C", ["ServerHello", "Certificate",
                                 "ServerKeyExchange", "ServerHelloDone"],
                       extra_us=80.0)
        self._add_step("C->S", ["ClientKeyExchange", "ChangeCipherSpec",
                                 "Finished"],
                       extra_us=self.suite.kx_latency_us)
        self._add_step("S->C", ["ChangeCipherSpec", "Finished"],
                       extra_us=40.0)

    def _handshake_13(self) -> None:
        """TLS 1.3: 1-RTT handshake with fewer round trips."""
        self._add_step("C->S", ["ClientHello + key_share"],
                       extra_us=self.suite.kx_latency_us * 0.3)
        self._add_step("S->C", ["ServerHello", "EncryptedExtensions",
                                 "Certificate", "CertificateVerify",
                                 "Finished"],
                       extra_us=self.suite.kx_latency_us * 0.5)
        self._add_step("C->S", ["Finished"], extra_us=20.0)


# ---------------------------------------------------------------------------
# SessionResumption
# ---------------------------------------------------------------------------

class SessionResumption:
    """TLS session ticket cache enabling 0-RTT resumption."""

    def __init__(self):
        self._tickets: dict[str, dict] = {}

    def store_ticket(self, session_id: str, suite_name: str) -> None:
        self._tickets[session_id] = {
            "suite": suite_name, "created": time.monotonic(), "uses": 0}

    def attempt_resume(self, session_id: str,
                       rtt_us: float = 50.0) -> tuple[bool, float]:
        ticket = self._tickets.get(session_id)
        if ticket is None:
            return False, 0.0
        ticket["uses"] += 1
        return True, rtt_us / 2 + 15.0  # 0-RTT: single flight

    def has_ticket(self, session_id: str) -> bool:
        return session_id in self._tickets


# ---------------------------------------------------------------------------
# TLSProxy
# ---------------------------------------------------------------------------

@dataclass
class Connection:
    conn_id: int
    client_addr: str
    backend_addr: str
    tls_version: str
    suite_name: str
    handshake_us: float = 0.0
    resumed: bool = False
    messages_forwarded: int = 0
    total_encrypt_us: float = 0.0


class TLSProxy:
    """Simulated TCP proxy performing TLS termination."""

    def __init__(self, listen_addr: str, backend_addr: str,
                 default_version: str = "TLS1.3",
                 default_suite: str = "TLS_AES_128_GCM_SHA256"):
        self.listen_addr, self.backend_addr = listen_addr, backend_addr
        self.default_version = default_version
        self.default_suite_name = default_suite
        self.resumption = SessionResumption()
        self._connections: list[Connection] = []
        self._next_id = 1

    def accept_connection(self, client_addr: str,
                          session_id: str | None = None) -> Connection:
        conn = Connection(self._next_id, client_addr, self.backend_addr,
                          self.default_version, self.default_suite_name)
        self._next_id += 1
        # Try session resumption first
        if session_id and self.resumption.has_ticket(session_id):
            ok, latency = self.resumption.attempt_resume(session_id)
            if ok:
                conn.handshake_us, conn.resumed = latency, True
                self._connections.append(conn)
                return conn
        # Full handshake
        suite = SUITES[self.default_suite_name]
        hs = TLSHandshake(self.default_version, suite)
        conn.handshake_us = hs.execute()
        self.resumption.store_ticket(hs.session_id, suite.name)
        self._connections.append(conn)
        return conn

    def forward_message(self, conn: Connection, payload: bytes) -> float:
        """Encrypt then decrypt (TLS termination). Returns overhead in us."""
        suite = SUITES[conn.suite_name]
        overhead = suite.encrypt_latency_us(len(payload)) + \
            suite.decrypt_latency_us(len(payload))
        _ = suite.decrypt(suite.encrypt(payload))
        conn.messages_forwarded += 1
        conn.total_encrypt_us += overhead
        return overhead

    def stats(self) -> dict:
        total_hs = sum(c.handshake_us for c in self._connections)
        return {
            "connections": len(self._connections),
            "resumed": sum(1 for c in self._connections if c.resumed),
            "avg_handshake_us": total_hs / max(len(self._connections), 1),
        }


# ---------------------------------------------------------------------------
# Simulation
# ---------------------------------------------------------------------------

def _section(title: str) -> None:
    print(f"\n{'=' * 60}\n  {title}\n{'=' * 60}")


def _print_handshake(hs: TLSHandshake) -> None:
    for i, step in enumerate(hs.steps, 1):
        msgs = ", ".join(step.messages)
        print(f"  Flight {i} [{step.direction}]: {msgs}")
        print(f"    latency: {step.latency_us:.1f} us")


def run_simulation() -> None:
    print("=" * 60)
    print("  Capstone: TLS Proxy -- Handshake, Cipher, and Latency")
    print("=" * 60)

    # Phase 1: TLS 1.2 handshake
    _section("Phase 1: TLS 1.2 Handshake Simulation")
    suite12 = SUITES["TLS_RSA_AES_128_GCM_SHA256"]
    hs12 = TLSHandshake("TLS1.2", suite12)
    total12 = hs12.execute()
    _print_handshake(hs12)
    print(f"\n  Total handshake latency: {total12:.1f} us")
    print(f"  Key exchange: {suite12.key_exchange} ({suite12.kx_latency_us:.0f} us)")

    # Phase 2: TLS 1.3 handshake comparison
    _section("Phase 2: TLS 1.3 Handshake vs TLS 1.2")
    suite13 = SUITES["TLS_AES_128_GCM_SHA256"]
    hs13 = TLSHandshake("TLS1.3", suite13)
    total13 = hs13.execute()
    _print_handshake(hs13)
    saved = total12 - total13
    pct = (saved / total12) * 100
    print(f"\n  TLS 1.3: {total13:.1f} us | TLS 1.2: {total12:.1f} us")
    print(f"  Savings: {saved:.1f} us ({pct:.1f}%)")
    print(f"  HFT insight: TLS 1.3 eliminates one full RTT ({hs13.RTT_US:.0f} us).")

    # Phase 3: cipher suite benchmark
    _section("Phase 3: Cipher Suite Performance Benchmark")
    sizes = [64, 256, 1024, 4096]
    print(f"  {'Suite':<36} {'KX':>8} {'64B':>8} {'256B':>8} "
          f"{'1KB':>8} {'4KB':>8}")
    print(f"  {'-'*34}  {'-'*8} {'-'*8} {'-'*8} {'-'*8} {'-'*8}")
    for name, suite in SUITES.items():
        lats = [f"{suite.encrypt_latency_us(s)+suite.decrypt_latency_us(s):.3f}"
                for s in sizes]
        print(f"  {name:<36} {suite.key_exchange:>8} "
              + " ".join(f"{l:>8}" for l in lats))
    print(f"\n  (Values in microseconds: encrypt + decrypt round-trip)")
    print(f"  HFT insight: AES-GCM with ECDHE dominates. RSA key exchange")
    print(f"  adds >1 ms -- unacceptable for sub-microsecond paths.")

    # Phase 4: TLS proxy forwarding
    _section("Phase 4: TLS Proxy Forwarding with Encryption Overhead")
    proxy = TLSProxy("0.0.0.0:8443", "10.0.1.100:8080")
    order = b'{"symbol":"AAPL","side":"BUY","qty":100,"px":150.25}'
    t0 = time.perf_counter_ns()
    _ = len(order)
    plain_ns = max(time.perf_counter_ns() - t0, 10)
    print(f"  Plaintext baseline (no TLS): ~{plain_ns} ns overhead\n")
    conn = proxy.accept_connection("192.168.1.50:54321")
    print(f"  Connection: {conn.client_addr} -> {conn.backend_addr}")
    print(f"  Handshake: {conn.handshake_us:.1f} us ({conn.tls_version})\n")
    total_ov = 0.0
    for i in range(5):
        ov = proxy.forward_message(conn, order)
        total_ov += ov
        print(f"  Msg {i+1}: {len(order)}B, overhead: {ov:.3f} us")
    print(f"\n  Avg per-message: {total_ov/5:.3f} us | Total: {total_ov:.3f} us")

    # Phase 5: session resumption
    _section("Phase 5: Session Resumption (0-RTT)")
    proxy2 = TLSProxy("0.0.0.0:8443", "10.0.1.100:8080")
    c1 = proxy2.accept_connection("192.168.1.50:54321")
    print(f"  Conn #1 (full):    {c1.handshake_us:.1f} us, resumed={c1.resumed}")
    tid = list(proxy2.resumption._tickets.keys())[0]
    c2 = proxy2.accept_connection("192.168.1.50:54322", session_id=tid)
    print(f"  Conn #2 (resumed): {c2.handshake_us:.1f} us, resumed={c2.resumed}")
    r_saved = c1.handshake_us - c2.handshake_us
    print(f"\n  Resumption saves: {r_saved:.1f} us "
          f"({r_saved/c1.handshake_us*100:.1f}%)")
    print(f"  0-RTT sends early data in first flight -- critical for HFT")
    print(f"  reconnection after failover or session migration.")

    # Phase 6: summary table
    _section("Phase 6: Configuration Comparison Summary")
    rows: list[tuple] = [("Plaintext", "N/A", "N/A", 0.0, 0.0)]
    for ver in ("TLS1.2", "TLS1.3"):
        for sn, su in SUITES.items():
            hs = TLSHandshake(ver, su)
            rows.append((ver, sn, su.key_exchange, hs.execute(),
                         su.encrypt_latency_us(256)))
    rows.append(("TLS1.3", "0-RTT Resume", "ECDHE", 40.0, 0.020))

    print(f"\n  {'Config':<9} {'Suite':<34} {'KX':<9} "
          f"{'HS(us)':>7} {'Enc256B':>8}")
    print(f"  {'-'*7}   {'-'*32}   {'-'*7}   {'-'*7} {'-'*8}")
    for ver, sn, kx, hs_us, enc_us in rows:
        print(f"  {ver:<9} {sn:<34} {kx:<9} {hs_us:>7.1f} {enc_us:>8.3f}")

    # HFT implications
    _section("HFT Latency Implications")
    full = [r for r in rows if r[0] not in ("Plaintext",)
            and "Resume" not in r[1] and r[3] > 0]
    best, worst = min(r[3] for r in full), max(r[3] for r in full)
    print(f"  Best full handshake (TLS 1.3 + ECDHE): {best:.1f} us")
    print(f"  Worst full handshake (TLS 1.2 + RSA):  {worst:.1f} us")
    print(f"  0-RTT resumption:                       ~40.0 us")
    print(f"  Plaintext (no TLS):                     0 us\n")
    print(f"  Recommendations for ultra-low-latency trading:")
    print(f"  1. TLS 1.3 exclusively -- saves one full RTT")
    print(f"  2. ECDHE key exchange -- 10x faster than RSA-2048")
    print(f"  3. AES-128-GCM for data -- hardware-accelerated")
    print(f"  4. Session tickets -- 0-RTT cuts {best:.0f} us to ~40 us")
    print(f"  5. TLS termination at proxy keeps backend plaintext")
    print(f"     for kernel-bypass / FPGA forwarding")
    print(f"  6. Pin cipher suites to avoid negotiation overhead")
    print()


if __name__ == "__main__":
    run_simulation()
