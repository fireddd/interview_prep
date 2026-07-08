"""
Day 60: TLS Performance Optimization for Low-Latency Systems
=============================================================

In high-frequency trading, TLS is a necessary evil: regulators and exchanges
mandate encrypted connections, but every layer of encryption adds latency.
This module dissects exactly where TLS spends time and how to minimize it.

=============================================================
1. TLS HANDSHAKE COST BREAKDOWN
=============================================================

A full TLS 1.3 handshake requires 1-RTT (down from 2-RTT in TLS 1.2).
A TLS 1.2 full handshake looks like this:

    Client                              Server
      |                                   |
      |--- ClientHello ------------------>|   \
      |<-- ServerHello, Cert, Done -------|    | 1 RTT
      |--- KeyExchange, ChangeCipher ---->|   /
      |<-- ChangeCipher, Finished --------|    | 1 RTT (total: 2 RTT)
      |                                   |

    TLS 1.3 collapses this:

    Client                              Server
      |                                   |
      |--- ClientHello + KeyShare ------->|   \
      |<-- ServerHello + KeyShare --------|    | 1 RTT
      |    + EncryptedExtensions          |   /
      |    + Cert + Finished              |
      |--- Finished -------------------->|
      |                                   |

Cost breakdown for a typical TLS 1.3 handshake:
  - Network RTT:           ~50-500 us (datacenter) or ~10-100 ms (WAN)
  - ECDHE key exchange:    ~0.1-0.5 ms (P-256), ~0.05 ms (X25519)
  - Certificate verify:    ~0.5-2.0 ms (RSA-2048), ~0.1-0.3 ms (ECDSA)
  - Key derivation (HKDF): ~0.01 ms
  - Symmetric key setup:   ~0.001 ms

INTERVIEW: "What dominates TLS handshake latency in a datacenter?"
    In a datacenter with sub-100us RTT, the CPU cost of asymmetric
    cryptography dominates. RSA-2048 signature verification takes ~0.5ms,
    which is 5-10x the network RTT. This is why HFT firms prefer ECDSA
    certificates (P-256 or Ed25519) -- verification is 3-5x faster.

=============================================================
2. SYMMETRIC ENCRYPTION OVERHEAD
=============================================================

Once the handshake completes, all data flows through symmetric encryption.
Modern ciphers used in TLS:

    Cipher              | Throughput (AES-NI) | Throughput (no AES-NI)
    --------------------|---------------------|----------------------
    AES-128-GCM         | ~5-8 GB/s           | ~200-400 MB/s
    AES-256-GCM         | ~4-7 GB/s           | ~150-350 MB/s
    ChaCha20-Poly1305   | ~2-4 GB/s           | ~1-2 GB/s

For a typical HFT market data message (~200 bytes):
  - AES-128-GCM with AES-NI: ~25 ns per message
  - Without AES-NI: ~500 ns per message

INTERVIEW: "Why might ChaCha20 outperform AES on some systems?"
    AES-GCM relies on hardware AES-NI instructions. On CPUs without
    AES-NI (some ARM, older x86), ChaCha20-Poly1305 uses only
    standard ALU operations and can be 3-5x faster. In HFT, all
    production servers have AES-NI, so AES-GCM is the clear winner.

=============================================================
3. KERNEL TLS (kTLS)
=============================================================

Traditional TLS flow (userspace):

    Application
        |
        v
    [OpenSSL / userspace TLS] -- encrypt/decrypt in userspace
        |
        v
    [syscall: write()/read()]
        |
        v
    Kernel (TCP stack)
        |
        v
    NIC

kTLS flow (kernel offload):

    Application
        |
        v
    [syscall: write()/read()]  -- plaintext goes directly to kernel
        |
        v
    Kernel (TCP stack + TLS encryption)
        |
        v
    NIC (optional hardware offload)

Benefits of kTLS:
  - Eliminates one copy between userspace and kernel
  - Enables sendfile() for TLS -- zero-copy from disk to encrypted socket
  - Enables hardware TLS offload on supported NICs (Mellanox ConnectX-6+)
  - Reduces CPU usage by 5-15% for bulk data transfers

INTERVIEW: "How does kTLS reduce latency for HFT applications?"
    kTLS eliminates the userspace encrypt -> syscall -> kernel copy path.
    With kTLS, the application writes plaintext via a normal syscall and
    the kernel encrypts inline. This saves one memory copy and one context
    switch worth of latency (~1-3 us). With NIC offload, encryption
    happens in hardware, freeing CPU cycles entirely.

    Linux: socket option SOL_TLS + TLS_TX/TLS_RX after handshake.
    The handshake still happens in userspace; only record encryption
    is offloaded.

=============================================================
4. SESSION TICKETS FOR FAST RESUMPTION
=============================================================

    Full handshake:        1-RTT (TLS 1.3) or 2-RTT (TLS 1.2)
    Session resumption:    1-RTT (TLS 1.3 PSK)
    0-RTT resumption:      0-RTT (TLS 1.3 early data) -- DANGEROUS

    First connection:
    Client                              Server
      |--- ClientHello + KeyShare ------>|
      |<-- ServerHello + ... + Ticket ---|   Server issues session ticket
      |                                  |

    Subsequent connection (PSK resumption):
    Client                              Server
      |--- ClientHello + PSK ident ----->|
      |<-- ServerHello (PSK mode) -------|   No certificate exchange needed
      |                                  |   Saves ~0.5ms of crypto

    0-RTT (early data):
    Client                              Server
      |--- ClientHello + PSK + Data ---->|   Data sent BEFORE handshake!
      |<-- ServerHello ------------------|
      |                                  |

    WARNING: 0-RTT is vulnerable to replay attacks. An attacker can
    capture and resend the ClientHello + early data. Never use 0-RTT
    for non-idempotent operations like order submission.

INTERVIEW: "How would you design session caching for exchange connections?"
    For HFT, you maintain persistent connections to each exchange, but
    must handle reconnects (network blips, exchange resets). Strategy:
    1. Cache session tickets per exchange endpoint in memory
    2. Pre-compute PSK binders during idle time
    3. On disconnect, immediately attempt PSK resumption (saves ~0.5ms)
    4. Never use 0-RTT for order flow (replay risk)
    5. Warm up connections during pre-market with dummy heartbeats

=============================================================
5. TLS RECORD SIZE OPTIMIZATION
=============================================================

TLS wraps application data in records:

    +-------------------+
    | ContentType (1B)  |
    | Version (2B)      |
    | Length (2B)        |   <-- 5 byte header
    +-------------------+
    | Payload           |   <-- up to 16,384 bytes (2^14)
    +-------------------+
    | Auth Tag (16B)    |   <-- GCM/Poly1305 tag
    +-------------------+
    | Padding (opt)     |
    +-------------------+

    Total overhead per record: 5 (header) + 8 (nonce, implicit in 1.3)
                               + 16 (auth tag) = 21-29 bytes

Trade-offs:
  - Small records (< 1 KB): More overhead ratio, but lower latency
    because receiver can decrypt sooner (no waiting for full record)
  - Large records (16 KB): Better throughput, but higher latency
    because receiver must wait for entire record before decrypting

For HFT market data (small messages, latency-critical):
  - Use small TLS records (match message size)
  - Disable Nagle's algorithm (TCP_NODELAY) to prevent buffering
  - Avoid record coalescing -- send each message as its own record

For bulk data (historical data downloads):
  - Use large TLS records (up to 16 KB) for throughput
  - Dynamic record sizing: start small, grow as connection warms up

INTERVIEW: "What is the optimal TLS record size for market data?"
    For small, latency-sensitive messages (typical market data is
    100-500 bytes), set record size equal to message size. Each
    message becomes one TLS record, one TCP segment. This avoids
    head-of-line blocking where the receiver waits for more data
    to fill a record. Combined with TCP_NODELAY, this minimizes
    time-to-first-byte on the receiving end.

=============================================================
6. HARDWARE ACCELERATION (AES-NI)
=============================================================

AES-NI is a set of x86 instructions for AES operations:
  - AESENC / AESENCLAST:  One round of AES encryption
  - AESDEC / AESDECLAST:  One round of AES decryption
  - AESKEYGENASSIST:      Key schedule generation
  - PCLMULQDQ:            Carry-less multiplication for GCM

Without AES-NI, AES requires table lookups (vulnerable to cache
timing side-channels) and takes ~15-20 cycles per byte.
With AES-NI: ~1-2 cycles per byte (10x improvement).

    # Check for AES-NI support:
    # Linux:  grep aes /proc/cpuinfo
    # macOS:  sysctl hw.optional.aes

INTERVIEW: "Why is AES-NI critical for HFT TLS performance?"
    Without AES-NI, AES-GCM encryption of a 200-byte market data
    message takes ~500ns. With AES-NI, it takes ~25ns. At 10 million
    messages/second, that is the difference between 5 seconds and
    0.25 seconds of CPU time per second -- AES-NI makes TLS overhead
    negligible. Every modern HFT server has AES-NI; its absence
    would be a disqualifying hardware deficiency.

=============================================================
7. CONNECTION COALESCING
=============================================================

TLS connection coalescing multiplexes multiple logical streams
over a single TLS connection, amortizing the handshake cost.

    Without coalescing:
    Stream A ---[TLS handshake]--- encrypted channel A
    Stream B ---[TLS handshake]--- encrypted channel B
    Stream C ---[TLS handshake]--- encrypted channel C
    Cost: 3 handshakes

    With coalescing (HTTP/2 style):
    Stream A \
    Stream B  }---[1 TLS handshake]--- single encrypted channel
    Stream C /
    Cost: 1 handshake

Requirements for coalescing:
  - Same server IP and compatible certificate (SAN wildcard)
  - HTTP/2 or QUIC multiplexing
  - Same TLS parameters (ALPN, SNI considerations)

HFT consideration: Coalescing reduces handshake count but introduces
head-of-line blocking at the TLS layer. For independent exchange feeds,
separate connections with pre-established sessions may be preferable
to avoid one slow stream blocking another.

=============================================================
8. TLS FALSE START
=============================================================

TLS False Start allows the client to send application data before
the handshake is fully complete (before receiving the server Finished).

    Standard TLS 1.2:
    Client                              Server
      |--- ClientHello ----------------->|
      |<-- ServerHello, Cert, Done ------|
      |--- KeyExchange, CCS, Finished -->|
      |<-- CCS, Finished ---------------|   <- must wait for this
      |--- Application Data ------------>|

    TLS False Start:
    Client                              Server
      |--- ClientHello ----------------->|
      |<-- ServerHello, Cert, Done ------|
      |--- KeyExchange, CCS, Finished -->|
      |--- Application Data ------------>|   <- sent immediately!
      |<-- CCS, Finished ---------------|

    Saves: 1 RTT of latency for the first application message.

    Note: TLS 1.3 inherently achieves this -- the 1-RTT handshake
    already allows data on the first flight after ServerHello.
    False Start is mainly relevant for TLS 1.2 legacy systems.

INTERVIEW: "What is the security trade-off of TLS False Start?"
    The client sends data before confirming the server's identity
    is fully authenticated (server Finished not yet received). If
    the server is an impostor, the client has already leaked data.
    Mitigation: only enable False Start with forward-secret cipher
    suites (ECDHE) so the data cannot be decrypted later even if
    the server key is compromised.

=============================================================
KEY TAKEAWAYS FOR HFT INTERVIEWS
=============================================================

1. TLS 1.3 reduces handshake to 1-RTT; session resumption avoids
   the costly asymmetric crypto entirely (~0.5ms saved).
2. AES-NI makes symmetric encryption nearly free (~25ns per message).
3. kTLS offloads encryption to kernel/NIC, saving copies and syscalls.
4. Record size should match message size for latency-sensitive feeds.
5. Session ticket caching is essential for fast reconnects to exchanges.
6. 0-RTT is tempting but dangerous for order flow (replay attacks).
7. Connection coalescing amortizes handshake cost but risks HOL blocking.
8. Always use ECDSA certs over RSA -- 3-5x faster verification.
"""

import ssl
import socket
import time
import hashlib
import hmac
import os
import struct
import threading
import statistics


# ---------------------------------------------------------------------------
# Demo 1: Benchmark TLS Handshake Latency
# ---------------------------------------------------------------------------

def demo_handshake_latency():
    """
    Measure TLS handshake latency by connecting to a local TLS server.
    We simulate the handshake cost by measuring the time to establish
    an ssl-wrapped connection vs a plain TCP connection.
    """
    print("=" * 70)
    print("DEMO 1: TLS Handshake Latency Benchmark")
    print("=" * 70)

    # We measure the computational cost of SSL context creation and
    # the wrap_socket operation (without actual network I/O) to isolate
    # the crypto overhead.

    # Measure SSL context creation time
    iterations = 1000
    ctx_times = []
    for _ in range(iterations):
        start = time.perf_counter_ns()
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        elapsed = time.perf_counter_ns() - start
        ctx_times.append(elapsed)

    avg_ctx = statistics.mean(ctx_times)
    med_ctx = statistics.median(ctx_times)
    p99_ctx = sorted(ctx_times)[int(0.99 * len(ctx_times))]

    print(f"\nSSL Context Creation ({iterations} iterations):")
    print(f"  Average:  {avg_ctx / 1000:.1f} us")
    print(f"  Median:   {med_ctx / 1000:.1f} us")
    print(f"  P99:      {p99_ctx / 1000:.1f} us")

    # Measure a real TLS handshake against a public server
    # (only if network is available)
    handshake_times = []
    tcp_times = []
    target_host = "www.google.com"
    target_port = 443
    num_attempts = 5

    print(f"\nTLS Handshake to {target_host}:{target_port} ({num_attempts} attempts):")

    for i in range(num_attempts):
        try:
            # Measure plain TCP connect
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(3)
            tcp_start = time.perf_counter_ns()
            sock.connect((target_host, target_port))
            tcp_elapsed = time.perf_counter_ns() - tcp_start
            tcp_times.append(tcp_elapsed)

            # Measure TLS handshake on top of existing TCP connection
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            ctx.check_hostname = True
            ctx.verify_mode = ssl.CERT_REQUIRED
            ctx.load_default_certs()

            tls_start = time.perf_counter_ns()
            ssl_sock = ctx.wrap_socket(sock, server_hostname=target_host)
            tls_elapsed = time.perf_counter_ns() - tls_start
            handshake_times.append(tls_elapsed)

            proto = ssl_sock.version()
            cipher = ssl_sock.cipher()
            ssl_sock.close()

            print(f"  Attempt {i+1}: TCP={tcp_elapsed/1e6:.2f}ms, "
                  f"TLS={tls_elapsed/1e6:.2f}ms, "
                  f"proto={proto}, cipher={cipher[0] if cipher else 'N/A'}")
        except (socket.timeout, socket.error, ssl.SSLError) as e:
            print(f"  Attempt {i+1}: Failed ({e})")

    if handshake_times:
        avg_tls = statistics.mean(handshake_times)
        avg_tcp = statistics.mean(tcp_times)
        print(f"\n  Average TCP connect: {avg_tcp/1e6:.2f} ms")
        print(f"  Average TLS handshake: {avg_tls/1e6:.2f} ms")
        print(f"  TLS overhead (handshake only): {avg_tls/1e6:.2f} ms")
        print(f"  Ratio TLS/TCP: {avg_tls/avg_tcp:.1f}x")
    else:
        print("  (No network available -- skipping live handshake test)")

    print()


# ---------------------------------------------------------------------------
# Demo 2: Measure Symmetric Encryption Throughput
# ---------------------------------------------------------------------------

def demo_symmetric_throughput():
    """
    Benchmark symmetric encryption primitives available in Python's
    hashlib/hmac to estimate encryption overhead. We use AES-equivalent
    operations via hashlib to measure throughput.
    """
    print("=" * 70)
    print("DEMO 2: Symmetric Encryption Throughput")
    print("=" * 70)

    # Simulate encryption overhead using available crypto primitives.
    # Python's ssl module does not expose raw AES, so we benchmark
    # the hash-based operations that approximate MAC computation costs.

    data_sizes = [64, 256, 1024, 4096, 16384]
    algorithms = ["sha256", "sha384", "sha512", "blake2b"]

    print(f"\n{'Algorithm':<14} {'Size':>6} {'Ops/sec':>12} {'Throughput':>14} {'Per-op':>10}")
    print("-" * 62)

    for algo in algorithms:
        for size in data_sizes:
            data = os.urandom(size)
            iterations = 50000

            start = time.perf_counter()
            for _ in range(iterations):
                hashlib.new(algo, data).digest()
            elapsed = time.perf_counter() - start

            ops_per_sec = iterations / elapsed
            throughput_mbps = (iterations * size) / (elapsed * 1024 * 1024)
            per_op_ns = (elapsed / iterations) * 1e9

            print(f"  {algo:<12} {size:>6} {ops_per_sec:>12,.0f} "
                  f"{throughput_mbps:>10.1f} MB/s {per_op_ns:>8.0f} ns")

    # HMAC benchmark (simulates TLS MAC computation)
    print(f"\nHMAC-SHA256 Benchmark (simulates TLS record authentication):")
    print(f"  {'Size':>6} {'Ops/sec':>12} {'Throughput':>14} {'Per-op':>10}")
    print("  " + "-" * 48)

    key = os.urandom(32)
    for size in data_sizes:
        data = os.urandom(size)
        iterations = 50000

        start = time.perf_counter()
        for _ in range(iterations):
            hmac.new(key, data, hashlib.sha256).digest()
        elapsed = time.perf_counter() - start

        ops_per_sec = iterations / elapsed
        throughput_mbps = (iterations * size) / (elapsed * 1024 * 1024)
        per_op_ns = (elapsed / iterations) * 1e9

        print(f"  {size:>6} {ops_per_sec:>12,.0f} "
              f"{throughput_mbps:>10.1f} MB/s {per_op_ns:>8.0f} ns")

    # Compare with raw memory copy to show crypto overhead ratio
    print(f"\nRaw memory copy baseline (memoryview):")
    large_data = os.urandom(16384)
    iterations = 200000
    start = time.perf_counter()
    for _ in range(iterations):
        _ = bytes(large_data)
    elapsed = time.perf_counter() - start
    copy_ns = (elapsed / iterations) * 1e9
    copy_throughput = (iterations * 16384) / (elapsed * 1024 * 1024)
    print(f"  16384 bytes copy: {copy_ns:.0f} ns, {copy_throughput:.1f} MB/s")
    print()


# ---------------------------------------------------------------------------
# Demo 3: Session Ticket Reuse Performance Comparison
# ---------------------------------------------------------------------------

def demo_session_ticket_reuse():
    """
    Demonstrate the performance difference between full TLS handshakes
    and session-resumed handshakes by connecting to the same server
    multiple times with and without session caching.
    """
    print("=" * 70)
    print("DEMO 3: Session Ticket Reuse Performance")
    print("=" * 70)

    target_host = "www.google.com"
    target_port = 443
    num_connections = 5

    # --- Without session caching (fresh context each time) ---
    print(f"\nFull handshakes (no session reuse) to {target_host}:")
    full_times = []

    for i in range(num_connections):
        try:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            ctx.check_hostname = True
            ctx.verify_mode = ssl.CERT_REQUIRED
            ctx.load_default_certs()
            # Explicitly disable session tickets for this test
            ctx.options |= ssl.OP_NO_TICKET

            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(3)
            sock.connect((target_host, target_port))

            start = time.perf_counter_ns()
            ssl_sock = ctx.wrap_socket(sock, server_hostname=target_host)
            elapsed = time.perf_counter_ns() - start
            full_times.append(elapsed)

            print(f"  Connection {i+1}: {elapsed/1e6:.2f} ms "
                  f"(cipher: {ssl_sock.cipher()[0]})")
            ssl_sock.close()
        except (socket.timeout, socket.error, ssl.SSLError) as e:
            print(f"  Connection {i+1}: Failed ({e})")

    # --- With session caching (reuse context and sessions) ---
    print(f"\nResumed handshakes (session reuse) to {target_host}:")
    resumed_times = []

    # Single context with session cache for all connections
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.load_default_certs()

    for i in range(num_connections):
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(3)
            sock.connect((target_host, target_port))

            start = time.perf_counter_ns()
            ssl_sock = ctx.wrap_socket(sock, server_hostname=target_host)
            elapsed = time.perf_counter_ns() - start
            resumed_times.append(elapsed)

            stats = ctx.session_stats()
            print(f"  Connection {i+1}: {elapsed/1e6:.2f} ms "
                  f"(hits={stats.get('hits', 0)}, "
                  f"misses={stats.get('misses', 0)})")
            ssl_sock.close()
        except (socket.timeout, socket.error, ssl.SSLError) as e:
            print(f"  Connection {i+1}: Failed ({e})")

    if full_times and resumed_times:
        avg_full = statistics.mean(full_times)
        avg_resumed = statistics.mean(resumed_times)
        # Compare second-and-later connections (first is always full)
        if len(resumed_times) > 1:
            avg_resumed_warm = statistics.mean(resumed_times[1:])
            print(f"\n  Average full handshake:      {avg_full/1e6:.2f} ms")
            print(f"  Average resumed (warm):      {avg_resumed_warm/1e6:.2f} ms")
            savings_pct = (1 - avg_resumed_warm / avg_full) * 100
            if savings_pct > 0:
                print(f"  Savings from resumption:     {savings_pct:.1f}%")
            else:
                print(f"  Note: session reuse gain depends on server behavior")
    else:
        print("\n  (No network available -- skipping live test)")

    # Simulate session cache strategy for HFT
    print("\n  HFT Session Cache Strategy (simulated):")
    exchanges = ["CME", "NYSE", "NASDAQ", "CBOE", "ICE"]
    session_cache = {}
    for exch in exchanges:
        # Simulate cached session ticket (32-byte random ticket)
        session_cache[exch] = {
            "ticket": os.urandom(32),
            "created": time.time(),
            "lifetime": 7200,  # 2 hours typical
            "cipher": "TLS_AES_256_GCM_SHA384",
        }
    print(f"  Cached sessions for {len(session_cache)} exchanges:")
    for exch, info in session_cache.items():
        age = 0  # just created
        remaining = info["lifetime"] - age
        print(f"    {exch}: cipher={info['cipher']}, "
              f"remaining={remaining}s")
    print()


# ---------------------------------------------------------------------------
# Demo 4: TLS Record Size Impact on Latency
# ---------------------------------------------------------------------------

def demo_record_size_impact():
    """
    Demonstrate how TLS record size affects per-message overhead.
    We simulate record framing to show the overhead ratio at different
    payload sizes.
    """
    print("=" * 70)
    print("DEMO 4: TLS Record Size Impact on Latency")
    print("=" * 70)

    # TLS 1.3 record overhead:
    #   ContentType: 1 byte (encrypted, appended to payload)
    #   Header:      5 bytes (type + version + length)
    #   Auth tag:    16 bytes (AES-GCM or ChaCha20-Poly1305)
    #   Total:       22 bytes per record

    RECORD_HEADER = 5
    AUTH_TAG = 16
    CONTENT_TYPE = 1  # Inner content type in TLS 1.3
    TOTAL_OVERHEAD = RECORD_HEADER + AUTH_TAG + CONTENT_TYPE
    MAX_RECORD_PAYLOAD = 16384  # 2^14

    print(f"\nTLS 1.3 per-record overhead: {TOTAL_OVERHEAD} bytes")
    print(f"  Header: {RECORD_HEADER}B, Auth tag: {AUTH_TAG}B, "
          f"Content type: {CONTENT_TYPE}B")
    print(f"  Max record payload: {MAX_RECORD_PAYLOAD} bytes")

    print(f"\n{'Payload':>10} {'Wire Size':>10} {'Overhead':>10} "
          f"{'Overhead%':>10} {'Records':>8} {'HFT Use Case':<30}")
    print("-" * 82)

    test_cases = [
        (32, "Heartbeat / ping"),
        (64, "Order cancel"),
        (128, "Single order"),
        (256, "Market data tick"),
        (512, "Order + metadata"),
        (1024, "Multi-leg order"),
        (1460, "MSS-optimized"),
        (4096, "Batch update"),
        (8192, "Snapshot chunk"),
        (16384, "Max record"),
        (32768, "Large payload (2 records)"),
        (65536, "Bulk download (4 records)"),
    ]

    for payload_size, use_case in test_cases:
        num_records = (payload_size + MAX_RECORD_PAYLOAD - 1) // MAX_RECORD_PAYLOAD
        total_overhead = num_records * TOTAL_OVERHEAD
        wire_size = payload_size + total_overhead
        overhead_pct = (total_overhead / wire_size) * 100

        print(f"  {payload_size:>8} {wire_size:>10} {total_overhead:>10} "
              f"{overhead_pct:>9.1f}% {num_records:>7}  {use_case:<30}")

    # Benchmark: simulate record framing overhead
    print(f"\nRecord framing benchmark (simulate encrypt + frame):")
    print(f"  {'Payload':>8} {'Frame time':>12} {'Encrypt sim':>12} {'Total':>12}")
    print("  " + "-" * 50)

    key = os.urandom(32)
    nonce_counter = 0

    for payload_size in [64, 256, 1024, 4096, 16384]:
        data = os.urandom(payload_size)
        iterations = 20000

        # Simulate record framing
        frame_start = time.perf_counter()
        for _ in range(iterations):
            # Build TLS record header
            header = struct.pack("!BHH", 23, 0x0303, payload_size + AUTH_TAG + CONTENT_TYPE)
            _ = header + data
        frame_elapsed = time.perf_counter() - frame_start
        frame_ns = (frame_elapsed / iterations) * 1e9

        # Simulate encryption (HMAC as proxy for AEAD)
        enc_start = time.perf_counter()
        for i in range(iterations):
            nonce = struct.pack("!Q", i)
            hmac.new(key, nonce + data, hashlib.sha256).digest()
        enc_elapsed = time.perf_counter() - enc_start
        enc_ns = (enc_elapsed / iterations) * 1e9

        total_ns = frame_ns + enc_ns
        print(f"  {payload_size:>8} {frame_ns:>10.0f} ns {enc_ns:>10.0f} ns "
              f"{total_ns:>10.0f} ns")

    print()


# ---------------------------------------------------------------------------
# Demo 5: Compare Cipher Suite Performance
# ---------------------------------------------------------------------------

def demo_cipher_performance():
    """
    Compare the computational cost of different cryptographic operations
    that underlie common TLS cipher suites.
    """
    print("=" * 70)
    print("DEMO 5: Cipher Suite Performance Comparison")
    print("=" * 70)

    # We cannot directly benchmark AES-GCM from stdlib, but we can
    # benchmark the hash/MAC primitives and key derivation functions
    # that are part of TLS cipher suites.

    message_sizes = [200]  # Typical HFT message size
    iterations = 100000

    print(f"\nBenchmark: {iterations} operations on {message_sizes[0]}-byte "
          f"messages (typical HFT market data)")
    print(f"\n{'Operation':<35} {'Time/op':>10} {'Throughput':>12} {'TLS Role':<25}")
    print("-" * 85)

    data = os.urandom(200)
    key = os.urandom(32)

    benchmarks = [
        ("SHA-256 (PRF base)", lambda: hashlib.sha256(data).digest(),
         "TLS 1.2 PRF, HKDF"),
        ("SHA-384 (PRF base)", lambda: hashlib.sha384(data).digest(),
         "TLS_AES_256_GCM_SHA384"),
        ("HMAC-SHA256", lambda: hmac.new(key, data, hashlib.sha256).digest(),
         "TLS 1.2 record MAC"),
        ("HMAC-SHA384", lambda: hmac.new(key, data, hashlib.sha384).digest(),
         "TLS 1.3 record MAC"),
        ("BLAKE2b-256", lambda: hashlib.blake2b(data, digest_size=32).digest(),
         "Alternative MAC"),
        ("BLAKE2s-256", lambda: hashlib.blake2s(data, digest_size=32).digest(),
         "Alternative MAC"),
        ("SHA-512", lambda: hashlib.sha512(data).digest(),
         "Ed25519 signatures"),
        ("MD5 (legacy)", lambda: hashlib.md5(data).digest(),
         "TLS 1.0 (deprecated)"),
    ]

    results = []
    for name, func, role in benchmarks:
        start = time.perf_counter()
        for _ in range(iterations):
            func()
        elapsed = time.perf_counter() - start

        per_op_ns = (elapsed / iterations) * 1e9
        throughput = (iterations * 200) / (elapsed * 1024 * 1024)
        results.append((name, per_op_ns, throughput, role))
        print(f"  {name:<33} {per_op_ns:>8.0f} ns {throughput:>8.1f} MB/s  {role:<25}")

    # Key derivation benchmark (HKDF-like)
    print(f"\nKey Derivation (simulated HKDF-Expand):")
    print(f"  {'Operation':<35} {'Time/op':>10}")
    print("  " + "-" * 47)

    salt = os.urandom(32)
    ikm = os.urandom(32)
    info = b"tls13 derived"
    iterations_kdf = 50000

    # HKDF-Extract (single HMAC)
    start = time.perf_counter()
    for _ in range(iterations_kdf):
        prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    elapsed = time.perf_counter() - start
    extract_ns = (elapsed / iterations_kdf) * 1e9
    print(f"  {'HKDF-Extract (HMAC-SHA256)':<35} {extract_ns:>8.0f} ns")

    # HKDF-Expand (iterative HMAC)
    start = time.perf_counter()
    for _ in range(iterations_kdf):
        t = b""
        okm = b""
        for i in range(1, 3):  # 2 iterations for 64 bytes output
            t = hmac.new(prk, t + info + bytes([i]), hashlib.sha256).digest()
            okm += t
    elapsed = time.perf_counter() - start
    expand_ns = (elapsed / iterations_kdf) * 1e9
    print(f"  {'HKDF-Expand (2 iterations)':<35} {expand_ns:>8.0f} ns")

    total_kdf = extract_ns + expand_ns
    print(f"  {'Total HKDF (Extract+Expand)':<35} {total_kdf:>8.0f} ns")

    # Show available cipher suites on this system
    print(f"\nAvailable TLS cipher suites on this system:")
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)

    # Get TLS 1.3 ciphers if available
    try:
        tls13_ciphers = ctx.get_ciphers()
        # Group by protocol
        tls13_list = [c for c in tls13_ciphers if "TLSv1.3" in c.get("protocol", "")]
        tls12_list = [c for c in tls13_ciphers if "TLSv1.2" in c.get("protocol", "")]

        if tls13_list:
            print(f"  TLS 1.3 ({len(tls13_list)} suites):")
            for c in tls13_list[:5]:
                print(f"    {c['name']:<45} strength={c.get('alg_bits', '?')}")

        if tls12_list:
            print(f"  TLS 1.2 ({len(tls12_list)} suites, showing top 5):")
            for c in tls12_list[:5]:
                print(f"    {c['name']:<45} strength={c.get('alg_bits', '?')}")
    except Exception as e:
        print(f"  Could not enumerate ciphers: {e}")

    # AES-NI detection
    print(f"\nHardware acceleration detection:")
    import platform
    arch = platform.machine()
    print(f"  Architecture: {arch}")

    if arch in ("x86_64", "AMD64"):
        print(f"  AES-NI: likely available (x86_64)")
        print(f"  PCLMULQDQ: likely available (for GCM)")
    elif arch.startswith("arm") or arch == "aarch64" or arch == "arm64":
        print(f"  ARM Crypto Extensions: likely available")
        print(f"  PMULL: likely available (for GCM)")
    else:
        print(f"  Hardware crypto: unknown for {arch}")

    ssl_version = ssl.OPENSSL_VERSION
    print(f"  OpenSSL version: {ssl_version}")
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("TLS Performance Optimization for Low-Latency Systems")
    print("=" * 70)
    print("Benchmarking TLS overhead components relevant to HFT\n")

    demo_handshake_latency()
    demo_symmetric_throughput()
    demo_session_ticket_reuse()
    demo_record_size_impact()
    demo_cipher_performance()

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. TLS handshake latency is dominated by asymmetric crypto in datacenters
       (network RTT < 100us, but RSA verify ~ 500us). Use ECDSA certificates.

    2. Symmetric encryption with AES-NI adds ~25ns per 200-byte message --
       negligible at HFT message rates. Without AES-NI: 20x slower.

    3. Session ticket reuse eliminates the most expensive part of reconnection.
       Cache tickets per exchange; pre-warm connections during pre-market.

    4. TLS record size directly affects latency: for market data, match record
       size to message size. For bulk transfers, use 16KB records.

    5. HKDF key derivation takes ~500-1000ns total -- negligible compared
       to network RTT but relevant at nanosecond-level optimization.

    6. Always verify AES-NI/ARM Crypto Extensions are enabled. Missing
       hardware acceleration is a 10-20x performance cliff.

    7. kTLS (kernel TLS) saves 1-3us per message by eliminating the
       userspace-to-kernel copy for encryption. Essential for kernel bypass.

    8. For HFT: persistent connections + session caching + AES-NI +
       TCP_NODELAY + small TLS records = minimal TLS overhead.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - High Performance Browser Networking, "Transport Layer Security
#   (TLS)" — resumption, record sizing, and TLS tuning —
#   https://hpbn.co/transport-layer-security-tls/
# - Cloudflare, "TLS Session Resumption: Full-speed and Secure" —
#   session IDs vs tickets and 0-RTT tradeoffs —
#   https://blog.cloudflare.com/tls-session-resumption-full-speed-and-secure/
# - RFC 8446 — TLS 1.3: 1-RTT handshake and 0-RTT early data (§2.3)
#   — https://www.rfc-editor.org/rfc/rfc8446
# =============================================================================
