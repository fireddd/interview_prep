"""
================================================================================
DAY 58: TLS HANDSHAKE -- SECURING THE WIRE FOR HIGH-FREQUENCY TRADING
================================================================================

Transport Layer Security (TLS) is the protocol that encrypts virtually all
network traffic today. For HFT systems, understanding the handshake mechanics
is critical because every microsecond of connection setup latency directly
impacts order fill rates and market data freshness.

This module covers TLS 1.2 and 1.3 handshake mechanics, cipher suite
selection, session resumption, and the extensions (SNI, ALPN) that matter
most for low-latency trading infrastructure.

================================================================================
SECTION 1: TLS 1.2 FULL HANDSHAKE
================================================================================

The TLS 1.2 handshake requires 2 round trips (2-RTT) before application data
can flow. This is the single biggest latency cost of TLS for trading systems.

    Client                                              Server
      |                                                    |
      |  1. ClientHello                                    |
      |    - max version (TLS 1.2)                         |
      |    - client random (32 bytes)                      |
      |    - session ID                                    |
      |    - cipher suites list                            |
      |    - extensions (SNI, ALPN, ...)                   |
      |--------------------------------------------------->|
      |                                                    |
      |  2. ServerHello                                    |
      |    - chosen version                                |
      |    - server random (32 bytes)                      |
      |    - chosen cipher suite                           |
      |    - session ID                                    |
      |<---------------------------------------------------|
      |  3. Certificate (server's X.509 chain)             |
      |<---------------------------------------------------|
      |  4. ServerKeyExchange (DHE/ECDHE params)           |
      |<---------------------------------------------------|
      |  5. ServerHelloDone                                |
      |<---------------------------------------------------|
      |                                                    |
      |  6. ClientKeyExchange (premaster secret / DH pub)  |
      |--------------------------------------------------->|
      |  7. ChangeCipherSpec                               |
      |--------------------------------------------------->|
      |  8. Finished (encrypted, verify handshake)         |
      |--------------------------------------------------->|
      |                                                    |
      |  9. ChangeCipherSpec                               |
      |<---------------------------------------------------|
      | 10. Finished                                       |
      |<---------------------------------------------------|
      |                                                    |
      |  *** APPLICATION DATA FLOWS (2-RTT elapsed) ***    |
      |<=================================================>|

Key messages:
  ClientHello    -- client's supported versions, cipher suites, extensions
  ServerHello    -- server's chosen version and cipher suite
  Certificate    -- server's X.509 chain for identity verification
  ServerKeyExchange -- ECDHE/DHE params signed with server's private key
  ClientKeyExchange -- client's DH public value (or encrypted premaster)
  ChangeCipherSpec  -- signal that subsequent records are encrypted
  Finished       -- MAC over entire transcript proving integrity

INTERVIEW: Why does TLS 1.2 require 2 round trips?
  Key exchange (ClientKeyExchange) and cipher activation (ChangeCipherSpec
  + Finished) happen in separate flights. The client cannot send encrypted
  data until it receives the server's Finished confirming mutual keys.

================================================================================
SECTION 2: TLS 1.3 -- THE 1-RTT HANDSHAKE
================================================================================

TLS 1.3 (RFC 8446) redesigned the handshake to complete in 1 round trip.
This is a 50% reduction in handshake latency compared to TLS 1.2.

    Client                                              Server
      |                                                    |
      |  1. ClientHello                                    |
      |    - supported versions (1.3)                      |
      |    - key_share (ECDHE public key)                  |
      |    - cipher suites                                 |
      |    - extensions (SNI, ALPN, ...)                   |
      |--------------------------------------------------->|
      |                                                    |
      |  2. ServerHello                                    |
      |    - key_share (server's ECDHE public key)         |
      |<---------------------------------------------------|
      |  {EncryptedExtensions}                             |
      |  {Certificate}                                     |
      |  {CertificateVerify}                               |
      |  {Finished}                                        |
      |<---------------------------------------------------|
      |                                                    |
      |  {Finished}                                        |
      |--------------------------------------------------->|
      |                                                    |
      |  *** APPLICATION DATA FLOWS (1-RTT elapsed) ***   |
      |<=================================================>|

    Messages in {} are encrypted with handshake traffic keys.

The key insight: the client sends its key_share (DH public value) in the
very first message. The server can derive the shared secret immediately
and encrypt everything after ServerHello. No separate KeyExchange flight
is needed.

Removed from TLS 1.3:
  - RSA key transport (no forward secrecy)
  - Static DH cipher suites
  - ChangeCipherSpec (encryption starts implicitly)
  - Compression (CRIME attack mitigation)
  - Renegotiation

INTERVIEW: How does TLS 1.3 achieve 1-RTT?
  The client speculatively sends key_share extensions with its preferred
  DH groups in the ClientHello. If the server supports one of those groups,
  it can compute the shared secret immediately and respond with encrypted
  data in the same flight as ServerHello. The entire handshake completes
  in one round trip.

================================================================================
SECTION 3: TLS 1.3 0-RTT (EARLY DATA)
================================================================================

For resumed connections, TLS 1.3 supports 0-RTT mode. The client can send
encrypted application data alongside the ClientHello, using a pre-shared
key (PSK) from a previous session.

    Client                                              Server
      |                                                    |
      |  ClientHello + early_data + key_share              |
      |  (Application Data)  <-- encrypted with PSK        |
      |--------------------------------------------------->|
      |                                                    |
      |  ServerHello + key_share                           |
      |  {EncryptedExtensions}                             |
      |  {Finished}                                        |
      |<---------------------------------------------------|
      |                                                    |
      |  *** 0-RTT data already delivered ***              |
      |  *** Full 1-RTT handshake also completes ***       |

HFT RELEVANCE: When reconnecting to an exchange gateway after a brief
disconnect, 0-RTT lets a trading system send its first order or market
data subscription immediately -- zero round trips of latency for the
initial payload.

WARNING: 0-RTT data is NOT replay-safe. An attacker who captures the
ClientHello can replay it. Servers must implement replay protection
(e.g., single-use tickets, strike registers). For trading, this means
0-RTT should carry idempotent requests only (market data subscriptions,
not order submissions).

INTERVIEW: What is the replay risk of TLS 1.3 0-RTT?
  0-RTT early data lacks the anti-replay guarantee of the full handshake
  because it uses only the PSK (no fresh server contribution to the key).
  An attacker can record and replay the ClientHello + early data. Servers
  must reject replayed 0-RTT or applications must ensure the data is
  idempotent.

================================================================================
SECTION 4: CIPHER SUITES
================================================================================

A cipher suite defines the algorithms used for:
  1. Key Exchange (e.g., ECDHE)
  2. Authentication (e.g., RSA, ECDSA)
  3. Bulk Encryption (e.g., AES-128-GCM, ChaCha20-Poly1305)
  4. Hash / PRF (e.g., SHA-256, SHA-384)

TLS 1.2 format: TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256
  - Key Exchange:  ECDHE
  - Auth:          RSA
  - Cipher:        AES-128-GCM
  - Hash:          SHA-256

TLS 1.3 format: TLS_AES_128_GCM_SHA256
  - Key exchange is always ECDHE or DHE (negotiated via extensions)
  - Auth is always via certificates (negotiated via extensions)
  - Only the AEAD cipher and hash are in the suite name

TLS 1.3 defines exactly 5 cipher suites:
  TLS_AES_128_GCM_SHA256          (0x13, 0x01)  -- mandatory
  TLS_AES_256_GCM_SHA384          (0x13, 0x02)
  TLS_CHACHA20_POLY1305_SHA256    (0x13, 0x03)
  TLS_AES_128_CCM_SHA256          (0x13, 0x04)
  TLS_AES_128_CCM_8_SHA256        (0x13, 0x05)

HFT CIPHER SELECTION:
  - AES-128-GCM is preferred on hardware with AES-NI instructions (all
    modern Intel/AMD server CPUs). AES-NI makes AES-GCM extremely fast.
  - ChaCha20-Poly1305 is faster on CPUs without AES-NI (some ARM).
  - AES-256-GCM adds security margin but costs ~40% more CPU per byte.
  - For HFT, AES-128-GCM with AES-NI is the standard choice.

INTERVIEW: Why is AES-128-GCM preferred over AES-256-GCM in HFT?
  AES-128-GCM is faster (fewer key schedule rounds) and 128-bit keys
  provide more than sufficient security. On AES-NI hardware, AES-128-GCM
  can encrypt at >10 Gbps with negligible CPU overhead. The extra
  security margin of AES-256 is unnecessary for trading data that has
  a very short confidentiality window.

================================================================================
SECTION 5: SESSION RESUMPTION
================================================================================

Full TLS handshakes are expensive. Session resumption avoids repeating
certificate verification and key exchange on reconnection.

TLS 1.2 Session Resumption:

  a) Session IDs: The server assigns a session ID during the initial
     handshake. On reconnection, the client sends this ID in ClientHello.
     If the server has the session cached, it skips Certificate and
     KeyExchange, reducing the handshake to 1-RTT.

  b) Session Tickets (RFC 5077): The server encrypts the session state
     into a ticket and sends it to the client. On reconnection, the
     client presents the ticket. The server decrypts it to restore
     session state without maintaining server-side storage.

TLS 1.3 Session Resumption:

  Uses Pre-Shared Keys (PSK). After a successful handshake, the server
  sends a NewSessionTicket message. The client stores this and uses it
  as a PSK in subsequent ClientHellos. Combined with 0-RTT, this enables
  zero-latency reconnection.

HFT RELEVANCE: Trading systems maintain persistent connections to exchange
gateways, but connections can drop. Session resumption with tickets/PSK
minimizes reconnection latency. Some firms pre-establish TLS sessions to
multiple exchange endpoints to enable instant failover.

INTERVIEW: Session IDs vs Session Tickets -- tradeoffs?
  Session IDs require server-side storage (memory per session) and do not
  work well with load balancers unless sessions are pinned or shared.
  Session tickets are stateless on the server but the ticket encryption
  key becomes a high-value target. If compromised, all sessions using
  tickets encrypted with that key lose forward secrecy. Rotating ticket
  keys frequently mitigates this.

================================================================================
SECTION 6: SNI AND ALPN
================================================================================

Server Name Indication (SNI):
  An extension in ClientHello that specifies the hostname the client is
  connecting to. This allows a single IP address to host multiple TLS
  domains. Without SNI, the server would not know which certificate to
  present before the handshake completes.

  SNI is sent in plaintext in TLS 1.2 and 1.3. Encrypted Client Hello
  (ECH, draft) encrypts the SNI to prevent passive observers from seeing
  which hostname the client is connecting to.

Application-Layer Protocol Negotiation (ALPN):
  An extension in ClientHello that lists the application protocols the
  client supports (e.g., "h2" for HTTP/2, "http/1.1"). The server selects
  one in ServerHello. ALPN avoids an extra round trip that would be needed
  to negotiate the application protocol after the TLS handshake.

HFT RELEVANCE: Exchanges and trading venues may use ALPN to negotiate
proprietary binary protocols (e.g., FIX/FAST over TLS). SNI is critical
when multiple exchange environments (prod, UAT, DR) share infrastructure.

INTERVIEW: Why is SNI necessary?
  Virtual hosting. A single server (or load balancer) at one IP address
  may serve multiple domains, each with its own certificate. The server
  must know which certificate to use before the handshake completes, and
  the only way to signal this is via the SNI extension in the unencrypted
  ClientHello.

================================================================================
KEY TAKEAWAYS FOR HFT INTERVIEWS
================================================================================

  1. TLS 1.3 saves 1 full RTT vs TLS 1.2 (1-RTT vs 2-RTT handshake).
     At 100us network RTT, this saves 100us per new connection.

  2. 0-RTT early data enables zero-latency reconnection but is vulnerable
     to replay attacks -- use only for idempotent operations.

  3. AES-128-GCM with AES-NI is the performance-optimal cipher suite for
     HFT on x86 hardware.

  4. Session resumption (tickets / PSK) is essential for fast reconnection
     to exchange gateways after failover or disconnects.

  5. ALPN negotiates the application protocol in the TLS handshake itself,
     avoiding an extra round trip for protocol negotiation.

  6. Forward secrecy (ECDHE) is mandatory in TLS 1.3. Every connection
     uses ephemeral keys, so compromising the server's long-term key
     does not decrypt past traffic.

================================================================================
"""

import ssl
import socket
import time
import struct
import contextlib


# ---------------------------------------------------------------------------
# Demo 1: TLS connection showing negotiated parameters
# ---------------------------------------------------------------------------

def demo_tls_connection_parameters():
    """
    Establish a TLS connection and inspect the negotiated parameters:
    protocol version, cipher suite, certificate details.
    """
    print("=" * 72)
    print("DEMO 1: TLS Connection -- Negotiated Parameters")
    print("=" * 72)

    host = "www.google.com"
    port = 443

    context = ssl.create_default_context()

    with socket.create_connection((host, port), timeout=5) as sock:
        with context.wrap_socket(sock, server_hostname=host) as tls_sock:
            # Protocol version
            version = tls_sock.version()
            print(f"\n  Negotiated protocol : {version}")

            # Cipher suite
            cipher = tls_sock.cipher()
            print(f"  Cipher suite        : {cipher[0]}")
            print(f"  Protocol (cipher)   : {cipher[1]}")
            print(f"  Key size (bits)     : {cipher[2]}")

            # Compression (should be None in TLS 1.3)
            compression = tls_sock.compression()
            print(f"  Compression         : {compression}")

            # Peer certificate
            cert = tls_sock.getpeercert()
            subject = dict(x[0] for x in cert.get("subject", ()))
            issuer = dict(x[0] for x in cert.get("issuer", ()))
            print(f"\n  Certificate subject : {subject.get('commonName', 'N/A')}")
            print(f"  Certificate issuer  : {issuer.get('organizationName', 'N/A')}")
            print(f"  Valid from          : {cert.get('notBefore', 'N/A')}")
            print(f"  Valid until         : {cert.get('notAfter', 'N/A')}")

            # SAN entries
            san = cert.get("subjectAltName", ())
            san_dns = [val for typ, val in san if typ == "DNS"]
            print(f"  SAN DNS entries     : {len(san_dns)}")
            if san_dns:
                print(f"    first few         : {san_dns[:3]}")

            # Shared ciphers (what server was willing to use)
            shared = tls_sock.shared_ciphers()
            if shared:
                print(f"\n  Shared ciphers (first 5):")
                for c in shared[:5]:
                    print(f"    {c[0]:45s}  {c[1]:8s}  {c[2]} bits")

    print()


# ---------------------------------------------------------------------------
# Demo 2: Compare TLS 1.2 vs 1.3 handshake time
# ---------------------------------------------------------------------------

def demo_compare_tls_versions():
    """
    Measure handshake time for TLS 1.2 vs TLS 1.3 to the same server.
    TLS 1.3 should be faster due to 1-RTT vs 2-RTT.
    """
    print("=" * 72)
    print("DEMO 2: TLS 1.2 vs TLS 1.3 Handshake Time Comparison")
    print("=" * 72)

    host = "www.cloudflare.com"
    port = 443
    iterations = 3

    def measure_handshake(context_factory, label):
        """Measure average handshake time over several iterations."""
        times = []
        for _ in range(iterations):
            ctx = context_factory()
            try:
                with socket.create_connection((host, port), timeout=5) as sock:
                    start = time.perf_counter()
                    with ctx.wrap_socket(sock, server_hostname=host) as tls_sock:
                        elapsed = time.perf_counter() - start
                        version = tls_sock.version()
                        times.append(elapsed)
            except (ssl.SSLError, OSError) as e:
                print(f"  [{label}] Connection failed: {e}")
                return None, None
        avg = sum(times) / len(times)
        return avg, version

    # TLS 1.2 context
    def make_tls12_context():
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.maximum_version = ssl.TLSVersion.TLSv1_2
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_default_certs()
        return ctx

    # TLS 1.3 context
    def make_tls13_context():
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_3
        ctx.load_default_certs()
        return ctx

    print(f"\n  Target: {host}:{port}")
    print(f"  Iterations per version: {iterations}")
    print()

    avg_12, ver_12 = measure_handshake(make_tls12_context, "TLS 1.2")
    avg_13, ver_13 = measure_handshake(make_tls13_context, "TLS 1.3")

    if avg_12 is not None:
        print(f"  TLS 1.2 ({ver_12}):")
        print(f"    Average handshake time: {avg_12 * 1000:.2f} ms")
    else:
        print("  TLS 1.2: Not supported or connection failed")

    if avg_13 is not None:
        print(f"  TLS 1.3 ({ver_13}):")
        print(f"    Average handshake time: {avg_13 * 1000:.2f} ms")
    else:
        print("  TLS 1.3: Not supported or connection failed")

    if avg_12 is not None and avg_13 is not None:
        diff = avg_12 - avg_13
        pct = (diff / avg_12) * 100 if avg_12 > 0 else 0
        print(f"\n  Difference: {diff * 1000:.2f} ms ({pct:.1f}% faster with 1.3)")
        print(f"  At 100us RTT, TLS 1.3 saves ~1 RTT = ~100us per connection")

    print()


# ---------------------------------------------------------------------------
# Demo 3: Cipher suite enumeration and selection
# ---------------------------------------------------------------------------

def demo_cipher_suites():
    """
    Enumerate available cipher suites for TLS 1.2 and TLS 1.3 separately.
    Show which suites are available and which would be selected.
    """
    print("=" * 72)
    print("DEMO 3: Cipher Suite Enumeration and Selection")
    print("=" * 72)

    # --- TLS 1.3 suites ---
    ctx13 = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx13.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx13.load_default_certs()

    print("\n  TLS 1.3 cipher suites (from ssl module):")
    tls13_ciphers = ctx13.get_ciphers()
    for i, c in enumerate(tls13_ciphers, 1):
        name = c.get("name", "unknown")
        protocol = c.get("protocol", "unknown")
        bits = c.get("alg_bits", 0)
        print(f"    {i}. {name:45s}  {protocol:8s}  {bits} bits")

    # --- TLS 1.2 suites ---
    ctx12 = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx12.maximum_version = ssl.TLSVersion.TLSv1_2
    ctx12.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx12.load_default_certs()

    print("\n  TLS 1.2 cipher suites (first 15):")
    tls12_ciphers = ctx12.get_ciphers()
    for i, c in enumerate(tls12_ciphers[:15], 1):
        name = c.get("name", "unknown")
        protocol = c.get("protocol", "unknown")
        bits = c.get("alg_bits", 0)
        print(f"    {i}. {name:45s}  {protocol:8s}  {bits} bits")
    if len(tls12_ciphers) > 15:
        print(f"    ... and {len(tls12_ciphers) - 15} more")

    # --- HFT recommendation ---
    print("\n  HFT Cipher Selection Guidance:")
    print("  -----------------------------------------------")
    hft_preferred = [
        ("TLS_AES_128_GCM_SHA256", "Best on AES-NI hardware (Intel/AMD)"),
        ("TLS_CHACHA20_POLY1305_SHA256", "Best on non-AES-NI (some ARM)"),
        ("TLS_AES_256_GCM_SHA384", "Higher margin, ~40% slower per byte"),
    ]
    for name, note in hft_preferred:
        available = any(c["name"] == name for c in tls13_ciphers)
        status = "available" if available else "not available"
        print(f"    {name:40s}  [{status}]  {note}")

    # --- Actually negotiate and show selected cipher ---
    print("\n  Negotiated cipher with www.google.com:")
    try:
        with socket.create_connection(("www.google.com", 443), timeout=5) as sock:
            with ctx13.wrap_socket(sock, server_hostname="www.google.com") as ts:
                cipher = ts.cipher()
                print(f"    Selected: {cipher[0]} ({cipher[1]}, {cipher[2]} bits)")
    except (ssl.SSLError, OSError) as e:
        print(f"    Connection failed: {e}")

    print()


# ---------------------------------------------------------------------------
# Demo 4: Session resumption demonstration
# ---------------------------------------------------------------------------

def demo_session_resumption():
    """
    Demonstrate TLS session resumption by connecting twice to the same server
    and checking if the second handshake is faster (resumed).
    """
    print("=" * 72)
    print("DEMO 4: Session Resumption")
    print("=" * 72)

    host = "www.google.com"
    port = 443

    # Create a context that supports session caching
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    context.check_hostname = True
    context.verify_mode = ssl.CERT_REQUIRED

    # Enable session tickets and session cache
    context.options &= ~ssl.OP_NO_TICKET  # ensure tickets are allowed

    print(f"\n  Target: {host}:{port}")
    print(f"  Session cache mode: {context.session_stats()}")

    # First connection -- full handshake
    print("\n  --- Connection 1 (full handshake) ---")
    session = None
    start = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=5) as sock:
            with context.wrap_socket(sock, server_hostname=host) as tls_sock:
                elapsed1 = time.perf_counter() - start
                print(f"    Version   : {tls_sock.version()}")
                print(f"    Cipher    : {tls_sock.cipher()[0]}")
                print(f"    Time      : {elapsed1 * 1000:.2f} ms")
                session = tls_sock.session
                print(f"    Session   : {'obtained' if session else 'none'}")
    except (ssl.SSLError, OSError) as e:
        print(f"    Connection 1 failed: {e}")
        print()
        return

    # Second connection -- attempt resumption
    print("\n  --- Connection 2 (attempting resumption) ---")
    start = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=5) as sock:
            tls_sock = context.wrap_socket(sock, server_hostname=host,
                                           session=session)
            elapsed2 = time.perf_counter() - start
            print(f"    Version   : {tls_sock.version()}")
            print(f"    Cipher    : {tls_sock.cipher()[0]}")
            print(f"    Time      : {elapsed2 * 1000:.2f} ms")
            resumed = tls_sock.session_reused
            print(f"    Resumed   : {resumed}")
            tls_sock.close()
    except (ssl.SSLError, OSError) as e:
        print(f"    Connection 2 failed: {e}")
        print()
        return

    # Compare
    print("\n  --- Comparison ---")
    print(f"    Full handshake : {elapsed1 * 1000:.2f} ms")
    print(f"    Resumed        : {elapsed2 * 1000:.2f} ms")
    diff = elapsed1 - elapsed2
    if diff > 0:
        pct = (diff / elapsed1) * 100
        print(f"    Savings        : {diff * 1000:.2f} ms ({pct:.1f}% faster)")
    else:
        print(f"    Note: resumed was not faster (network variance)")

    stats = context.session_stats()
    print(f"\n  Session cache stats: {stats}")
    print()


# ---------------------------------------------------------------------------
# Demo 5: SNI and ALPN inspection
# ---------------------------------------------------------------------------

def demo_sni_alpn():
    """
    Demonstrate SNI (Server Name Indication) and ALPN (Application-Layer
    Protocol Negotiation) by connecting with specific settings and
    inspecting what was negotiated.
    """
    print("=" * 72)
    print("DEMO 5: SNI and ALPN Inspection")
    print("=" * 72)

    host = "www.cloudflare.com"
    port = 443

    # --- ALPN negotiation ---
    print("\n  --- ALPN Negotiation ---")
    alpn_tests = [
        (["h2", "http/1.1"], "Prefer HTTP/2"),
        (["http/1.1"],        "HTTP/1.1 only"),
        (["h2"],              "HTTP/2 only"),
    ]

    for protocols, label in alpn_tests:
        ctx = ssl.create_default_context()
        ctx.set_alpn_protocols(protocols)
        try:
            with socket.create_connection((host, port), timeout=5) as sock:
                with ctx.wrap_socket(sock, server_hostname=host) as tls_sock:
                    selected = tls_sock.selected_alpn_protocol()
                    print(f"    Offered {str(protocols):30s} ({label})")
                    print(f"      -> Server selected: {selected}")
        except (ssl.SSLError, OSError) as e:
            print(f"    Offered {str(protocols):30s} -> Error: {e}")

    # --- SNI demonstration ---
    print("\n  --- SNI (Server Name Indication) ---")
    print(f"    SNI allows one IP to host multiple TLS domains.")

    sni_targets = [
        ("www.google.com", 443),
        ("www.github.com", 443),
        ("www.cloudflare.com", 443),
    ]

    for sni_host, sni_port in sni_targets:
        ctx = ssl.create_default_context()
        try:
            with socket.create_connection((sni_host, sni_port), timeout=5) as sock:
                with ctx.wrap_socket(sock, server_hostname=sni_host) as tls_sock:
                    cert = tls_sock.getpeercert()
                    subject = dict(x[0] for x in cert.get("subject", ()))
                    cn = subject.get("commonName", "N/A")
                    san = cert.get("subjectAltName", ())
                    san_count = len([v for t, v in san if t == "DNS"])
                    print(f"\n    SNI hostname: {sni_host}")
                    print(f"      Cert CN   : {cn}")
                    print(f"      SAN count : {san_count}")
                    print(f"      Version   : {tls_sock.version()}")
                    print(f"      Cipher    : {tls_sock.cipher()[0]}")
        except (ssl.SSLError, OSError) as e:
            print(f"\n    SNI hostname: {sni_host}")
            print(f"      Error: {e}")

    # --- Why SNI matters ---
    print("\n  --- HFT Context ---")
    print("    SNI is critical when exchange gateways multiplex multiple")
    print("    environments (production, UAT, DR) behind a single IP/VIP.")
    print("    Without SNI, the server cannot present the correct certificate.")
    print()
    print("    ALPN is used to negotiate binary trading protocols (e.g.,")
    print("    FIX/FAST, proprietary exchange protocols) directly during")
    print("    the TLS handshake, avoiding a post-handshake negotiation RTT.")
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print()
    print("*" * 72)
    print("  DAY 58: TLS HANDSHAKE DEEP DIVE")
    print("  Securing the Wire for High-Frequency Trading")
    print("*" * 72)
    print()

    demos = [
        ("TLS Connection Parameters", demo_tls_connection_parameters),
        ("TLS 1.2 vs 1.3 Comparison", demo_compare_tls_versions),
        ("Cipher Suite Enumeration", demo_cipher_suites),
        ("Session Resumption", demo_session_resumption),
        ("SNI and ALPN Inspection", demo_sni_alpn),
    ]

    for i, (name, func) in enumerate(demos, 1):
        print(f"--- Running Demo {i}: {name} ---\n")
        try:
            func()
        except Exception as e:
            print(f"  Demo {i} failed: {type(e).__name__}: {e}\n")

    print("=" * 72)
    print("KEY TAKEAWAYS")
    print("=" * 72)
    print("""
  1. TLS 1.3 achieves 1-RTT handshake vs 2-RTT for TLS 1.2, saving one
     full round trip (~100us at typical datacenter-to-exchange latency).

  2. 0-RTT early data in TLS 1.3 enables zero-latency reconnection but
     sacrifices replay protection -- use only for idempotent operations.

  3. AES-128-GCM is the optimal cipher for HFT on x86 with AES-NI,
     providing wire-speed encryption with negligible CPU overhead.

  4. Session resumption (via tickets or PSK) is essential for rapid
     reconnection to exchange gateways after failover events.

  5. SNI and ALPN are negotiated inside the TLS handshake, enabling
     multi-tenant hosting and zero-cost application protocol selection.

  6. Forward secrecy via ECDHE is mandatory in TLS 1.3 -- compromising
     the server key never reveals past session traffic.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - The Illustrated TLS 1.3 Connection — every handshake byte
#   decoded on the wire — https://tls13.xargs.org/
# - RFC 8446 — TLS 1.3: handshake, key schedule, 0-RTT early data —
#   https://www.rfc-editor.org/rfc/rfc8446
# - Cloudflare, "A Detailed Look at RFC 8446 (a.k.a. TLS 1.3)" —
#   what changed from 1.2 and why —
#   https://blog.cloudflare.com/rfc-8446-aka-tls-1-3/
# - High Performance Browser Networking, "Transport Layer Security
#   (TLS)" — 1.2 handshake, SNI, and ALPN —
#   https://hpbn.co/transport-layer-security-tls/
# =============================================================================
