"""
Day 24: TCP Three-Way Handshake
================================
Topics Covered:
    1. Three-way handshake sequence (SYN -> SYN-ACK -> ACK)
    2. Initial Sequence Numbers (ISN) and their generation
    3. Why three packets, not two
    4. SYN flood attacks and SYN cookie defense
    5. Connection setup latency (1 RTT before data)
    6. Simultaneous open (rare but valid)
    7. TCP Fast Open (TFO) preview
    8. Connection establishment in code (connect() triggers SYN)

=============================================================================
SECTION 1: THE THREE-WAY HANDSHAKE
=============================================================================

Before any data flows over TCP, both endpoints must agree on initial
parameters -- most critically, the starting sequence numbers in each
direction. The three-way handshake accomplishes this in exactly three
packets.

FULL HANDSHAKE SEQUENCE:

    Client                                          Server
      |                                               |
      |  1. SYN  (seq=ISN_C)                          |
      |  flags: SYN=1, ACK=0                          |
      |  "I want to connect. My starting seq is X."   |
      |---------------------------------------------->|
      |                                               |
      |  2. SYN-ACK  (seq=ISN_S, ack=ISN_C+1)        |
      |  flags: SYN=1, ACK=1                          |
      |  "OK. My starting seq is Y. I got your X."    |
      |<----------------------------------------------|
      |                                               |
      |  3. ACK  (seq=ISN_C+1, ack=ISN_S+1)          |
      |  flags: SYN=0, ACK=1                          |
      |  "Got your Y. Connection established."        |
      |---------------------------------------------->|
      |                                               |
      |  ESTABLISHED <---> ESTABLISHED                |
      |                                               |
      |  Data can flow in both directions now.        |
      |                                               |

    Timeline: client sends SYN at t=0, gets SYN-ACK at t=RTT/2,
              sends ACK at t=RTT/2, server gets ACK at t=RTT.
              Total setup cost: 1 full RTT before data can flow.

TCP HEADER FLAGS INVOLVED:

    Bit     Flag    Handshake Role
    ---     ----    --------------
    1       SYN     Synchronize sequence numbers (set in packets 1 & 2)
    4       ACK     Acknowledgment field is valid (set in packets 2 & 3)

    Packet 1 (SYN):      flags = 0x02   (SYN only)
    Packet 2 (SYN-ACK):  flags = 0x12   (SYN + ACK)
    Packet 3 (ACK):      flags = 0x10   (ACK only)

TCP HEADER FORMAT (20 bytes minimum, relevant fields highlighted):

     0                   1                   2                   3
     0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |          Source Port          |       Destination Port        |  <-- Offset 0
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                    Sequence Number (ISN)                      |  <-- Offset 4
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                 Acknowledgment Number                        |  <-- Offset 8
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    | Offset| Rsv |U|A|P|R|S|F|         Window Size               |  <-- Offset 12
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |           Checksum            |       Urgent Pointer          |  <-- Offset 16
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+

    S = SYN flag (bit 1), A = ACK flag (bit 4)

=============================================================================
SECTION 2: INITIAL SEQUENCE NUMBERS (ISN)
=============================================================================

Each side of a TCP connection independently chooses an Initial Sequence
Number (ISN). The ISN is sent in the SYN packet. All subsequent data
bytes are numbered relative to this starting point.

WHY ISNs MUST BE UNPREDICTABLE:
    - Predictable ISNs allow TCP session hijacking: an attacker who can
      guess the server's ISN can inject packets into an established
      connection without seeing return traffic.
    - The original RFC 793 spec used a simple counter incremented by 1
      every 4 microseconds. This was exploited in the famous Kevin
      Mitnick attack (1994).

MODERN ISN GENERATION (RFC 6528):
    ISN = Hash(src_ip, src_port, dst_ip, dst_port, secret_key) + timer

    The hash makes ISN unpredictable to outsiders. The timer component
    ensures ISNs increase over time (avoiding old-segment confusion).

ISN EXCHANGE DIAGRAM:

    Client ISN = 1000              Server ISN = 5000
    (chosen by client)             (chosen by server)

    Client                                          Server
      |  SYN  seq=1000                                |
      |---------------------------------------------->|
      |  SYN-ACK  seq=5000, ack=1001                  |
      |<----------------------------------------------|
      |  ACK  seq=1001, ack=5001                      |
      |---------------------------------------------->|
      |                                               |
      |  First data byte from client: seq=1001        |
      |  First data byte from server: seq=5001        |

    Note: SYN consumes one sequence number. So after the SYN carrying
    seq=1000, the next byte is seq=1001. Same for the server side.

=============================================================================
SECTION 3: WHY THREE PACKETS, NOT TWO?
=============================================================================

A two-way handshake (SYN, SYN-ACK) would leave the server unsure whether
the client received its ISN. Consider this failure scenario:

    TWO-WAY HANDSHAKE FAILURE:

    Client                                          Server
      |  SYN  seq=100                                 |
      |---------------------------------------------->|
      |  SYN-ACK  seq=300, ack=101                    |
      |<------X  (lost!)                              |
      |                                               |
      | Client retransmits SYN  seq=100               |
      |---------------------------------------------->|
      |  Server thinks: new connection? duplicate?    |
      |  SYN-ACK  seq=500, ack=101                    |
      |<----------------------------------------------|
      |                                               |
      | Now server has TWO half-open connections,     |
      | wasting resources. With a 3-way handshake,   |
      | the ACK disambiguates: the client confirms    |
      | which SYN-ACK it is responding to.            |

    The third packet (ACK) serves as confirmation that the client
    received the server's ISN. Without it, the server cannot distinguish
    old duplicates from new connection attempts.

=============================================================================
SECTION 4: SYN FLOOD AND SYN COOKIES
=============================================================================

SYN FLOOD ATTACK:
    An attacker sends a massive volume of SYN packets with spoofed source
    IPs. The server allocates a TCB (Transmission Control Block) for each
    SYN and enters SYN_RECEIVED state. Since the spoofed clients never
    respond with ACK, these half-open connections fill the server's backlog
    queue, preventing legitimate connections.

    Attacker                                        Server
      |  SYN (spoofed IP 1)                           |
      |---------------------------------------------->| allocate TCB #1
      |  SYN (spoofed IP 2)                           |
      |---------------------------------------------->| allocate TCB #2
      |  SYN (spoofed IP 3)                           |
      |---------------------------------------------->| allocate TCB #3
      |  ... thousands more ...                       |
      |---------------------------------------------->| backlog FULL
      |                                               |
      |  Legitimate Client                            |
      |  SYN ----X  (dropped, no room)                |

SYN COOKIES DEFENSE (RFC 4987):
    Instead of allocating state on SYN, the server encodes connection
    parameters into the ISN of the SYN-ACK:

    ISN_cookie = Hash(src_ip, src_port, dst_ip, dst_port, time_counter,
                      secret_key) + encoded_MSS

    When the ACK comes back, the server recomputes the hash from the
    ACK's ack_number - 1 to verify it is a legitimate response to a
    real SYN-ACK, then allocates the TCB.

    Result: ZERO state stored per SYN. The backlog cannot be exhausted.

    Trade-off: SYN cookies cannot carry TCP options (window scale,
    SACK, timestamps) in the ISN encoding. Some implementations encode
    a few MSS classes in the low bits.

=============================================================================
SECTION 5: CONNECTION SETUP LATENCY
=============================================================================

    LATENCY BREAKDOWN:

    t = 0.0 RTT   Client sends SYN
    t = 0.5 RTT   Server receives SYN, sends SYN-ACK
    t = 1.0 RTT   Client receives SYN-ACK, sends ACK + first data
                   (with TCP Fast Open, data can ride with the SYN)

    Total cost: 1 RTT before the first data byte can be sent.

    HFT IMPACT:
    - At 1 microsecond RTT within a data center, 1 RTT = 1 us overhead.
    - To an exchange 10 km away with ~100 us RTT, handshake costs 100 us.
    - Strategy: pre-establish connections before market open. Keep
      connections warm with heartbeats to avoid reconnection cost.
    - TCP Fast Open (TFO): allows data in the SYN packet on repeat
      connections using a cached cookie, saving 1 RTT on connection reuse.

    SIMULTANEOUS OPEN (rare):
    Both sides send SYN at the same time. Each receives the other's SYN
    and responds with SYN-ACK. Result: 4 packets instead of 3, but the
    connection still establishes. This is vanishingly rare in practice.

    Client                                          Server
      |  SYN  seq=100                                 |
      |---------------------------------------------->|
      |                    SYN  seq=300                |
      |<----------------------------------------------|
      |  SYN-ACK  seq=100, ack=301                    |
      |---------------------------------------------->|
      |              SYN-ACK  seq=300, ack=101        |
      |<----------------------------------------------|
      |  ESTABLISHED <---> ESTABLISHED                |

=============================================================================
SECTION 6: INTERVIEW Q&A
=============================================================================

Q1: Walk through the TCP three-way handshake and explain each packet's role.
A1: (1) Client sends SYN with its ISN -- "I want to connect, my sequence
    starts at X." (2) Server replies SYN-ACK with its own ISN and ack =
    client_ISN+1 -- "Acknowledged your X, my sequence starts at Y."
    (3) Client sends ACK with ack = server_ISN+1 -- "Got your Y, we are
    synchronized." After packet 3, both sides are ESTABLISHED. The handshake
    exchanges ISNs and confirms both directions of communication work.

Q2: Why does TCP need three packets for connection setup instead of two?
A2: Two packets would leave the server unable to confirm the client received
    its ISN. Old duplicate SYNs could cause the server to allocate resources
    for phantom connections. The third packet (ACK) proves the client is
    alive and acknowledges the server's ISN, preventing half-open connection
    buildup from stale or replayed SYNs.

Q3: Why must ISNs be unpredictable? What attack does predictable ISN enable?
A3: Predictable ISNs enable TCP session hijacking (blind spoofing). If an
    attacker can predict the server's ISN for a new connection, they can
    forge ACK packets with valid sequence numbers and inject data into the
    session without seeing any return traffic. Modern OSes use RFC 6528:
    ISN = Hash(4-tuple, secret) + timer, making ISNs cryptographically
    unpredictable.

Q4: What is a SYN flood attack and how do SYN cookies mitigate it?
A4: A SYN flood sends millions of SYNs with spoofed source IPs. The server
    allocates a TCB for each and waits for ACKs that never come, exhausting
    its backlog queue. SYN cookies eliminate per-SYN state by encoding
    connection parameters into the SYN-ACK's ISN. When the ACK returns,
    the server recomputes the hash to validate it and only then allocates
    the TCB. Trade-off: TCP options (window scale, SACK) are lost.

Q5: In an HFT system, why do you pre-establish TCP connections before
    market open?
A5: The three-way handshake costs 1 full RTT before any data can flow. In
    latency-sensitive trading, even 50-100 us of setup latency is
    unacceptable when you need to react to the opening auction in single-
    digit microseconds. Pre-connecting eliminates this overhead. Connections
    are kept warm with application-level heartbeats to prevent idle timeouts
    and to detect path failures early.

Q6: What is TCP Fast Open and how does it help?
A6: TCP Fast Open (RFC 7413) allows data in the SYN packet on subsequent
    connections to the same server. On the first connection, the server
    issues a TFO cookie. On reconnection, the client includes the cookie
    and data in the SYN; the server can deliver data to the application
    before the handshake completes, saving 1 RTT. Useful for reconnection
    scenarios but not a substitute for persistent connections in HFT.

Q7: What happens during a simultaneous open?
A7: Both sides independently send SYN at the same time. Each receives the
    other's SYN and responds with SYN-ACK. Both transition from SYN_SENT
    to SYN_RECEIVED, then to ESTABLISHED upon receiving the SYN-ACK.
    This uses 4 packets instead of 3 but is fully valid per RFC 793.
    It is extremely rare in practice because it requires both sides to
    initiate at nearly the same instant.
"""

import struct
import hashlib
import time
import os


# =============================================================================
# DEMO 1: Simulate Full Three-Way Handshake with Sequence Numbers
# =============================================================================

def demo_three_way_handshake():
    """Simulate the complete SYN -> SYN-ACK -> ACK exchange using raw
    TCP header construction with struct.pack/unpack."""
    print("=" * 65)
    print("DEMO 1: Full Three-Way Handshake Simulation")
    print("=" * 65)

    # TCP flag constants
    FIN = 0x01
    SYN = 0x02
    RST = 0x04
    PSH = 0x08
    ACK = 0x10
    URG = 0x20

    def flag_str(flags):
        """Convert flag byte to human-readable string."""
        names = []
        if flags & SYN: names.append("SYN")
        if flags & ACK: names.append("ACK")
        if flags & FIN: names.append("FIN")
        if flags & RST: names.append("RST")
        if flags & PSH: names.append("PSH")
        if flags & URG: names.append("URG")
        return "|".join(names) if names else "NONE"

    def build_tcp_header(src_port, dst_port, seq, ack_num, flags, window=65535):
        """Build a 20-byte TCP header (no options).

        TCP Header format (20 bytes, no options):
            src_port:   2 bytes (H)
            dst_port:   2 bytes (H)
            seq:        4 bytes (I)
            ack_num:    4 bytes (I)
            offset+flags: 2 bytes (H) -- data offset=5 (20 bytes), reserved=0
            window:     2 bytes (H)
            checksum:   2 bytes (H) -- 0 for simulation
            urgent_ptr: 2 bytes (H) -- 0
        """
        data_offset = 5  # 5 * 4 = 20 bytes, no options
        offset_and_flags = (data_offset << 12) | flags
        header = struct.pack("!HHIIHHH",
                             src_port, dst_port,
                             seq, ack_num,
                             offset_and_flags,
                             window,
                             0)  # checksum placeholder
        # Urgent pointer
        header += struct.pack("!H", 0)
        return header

    def parse_tcp_header(raw):
        """Parse a 20-byte TCP header, return dict of fields."""
        src_port, dst_port, seq, ack_num, offset_flags, window, checksum = \
            struct.unpack("!HHIIHHH", raw[:18])
        urgent = struct.unpack("!H", raw[18:20])[0]
        data_offset = (offset_flags >> 12) & 0x0F
        flags = offset_flags & 0x3F
        return {
            "src_port": src_port,
            "dst_port": dst_port,
            "seq": seq,
            "ack": ack_num,
            "data_offset": data_offset,
            "flags": flags,
            "flags_str": flag_str(flags),
            "window": window,
        }

    def print_packet(direction, label, parsed):
        arrow = "-->" if direction == "right" else "<--"
        print(f"\n  [{label}] {arrow}")
        print(f"    Src Port: {parsed['src_port']}")
        print(f"    Dst Port: {parsed['dst_port']}")
        print(f"    Seq:      {parsed['seq']}")
        print(f"    Ack:      {parsed['ack']}")
        print(f"    Flags:    {parsed['flags_str']} (0x{parsed['flags']:02X})")
        print(f"    Window:   {parsed['window']}")

    # Connection parameters
    client_port = 49152
    server_port = 443    # HTTPS -- HFT: exchange market data feed port
    client_isn = 1000000
    server_isn = 5000000

    print(f"\n  Client: port {client_port}, ISN = {client_isn}")
    print(f"  Server: port {server_port}, ISN = {server_isn}")

    # -- Packet 1: SYN --
    syn = build_tcp_header(client_port, server_port,
                           seq=client_isn, ack_num=0,
                           flags=SYN, window=65535)
    parsed = parse_tcp_header(syn)
    print_packet("right", "Packet 1: SYN", parsed)
    print(f"    Raw hex:  {syn.hex()}")

    # -- Packet 2: SYN-ACK --
    syn_ack = build_tcp_header(server_port, client_port,
                               seq=server_isn, ack_num=client_isn + 1,
                               flags=SYN | ACK, window=65535)
    parsed = parse_tcp_header(syn_ack)
    print_packet("left", "Packet 2: SYN-ACK", parsed)
    print(f"    Raw hex:  {syn_ack.hex()}")

    # -- Packet 3: ACK --
    ack_pkt = build_tcp_header(client_port, server_port,
                               seq=client_isn + 1, ack_num=server_isn + 1,
                               flags=ACK, window=65535)
    parsed = parse_tcp_header(ack_pkt)
    print_packet("right", "Packet 3: ACK", parsed)
    print(f"    Raw hex:  {ack_pkt.hex()}")

    print(f"\n  Connection ESTABLISHED.")
    print(f"  Next client data byte: seq = {client_isn + 1}")
    print(f"  Next server data byte: seq = {server_isn + 1}")
    # HFT relevance: this 1-RTT cost is why HFT pre-connects before market open
    print(f"\n  [HFT] This handshake costs 1 full RTT. At 100 us RTT to an")
    print(f"  exchange, that is 100 us before any order can be sent.")


# =============================================================================
# DEMO 2: ISN Generation Strategies
# =============================================================================

def demo_isn_generation():
    """Compare ISN generation strategies: naive counter vs cryptographic."""
    print("\n" + "=" * 65)
    print("DEMO 2: ISN Generation Strategies")
    print("=" * 65)

    # --- Strategy 1: RFC 793 counter (INSECURE) ---
    print("\n  Strategy 1: RFC 793 counter (INSECURE)")
    print("  " + "-" * 50)
    print("  ISN increments by 1 every 4 microseconds (250,000 / sec).")
    print("  An attacker who observes one ISN can predict the next.\n")

    class NaiveISNGenerator:
        """Original RFC 793 approach -- DO NOT USE in production."""
        def __init__(self):
            self.counter = 0

        def get_isn(self):
            # Simulated: increment by ~1 per 4 us
            self.counter = (self.counter + 64000) & 0xFFFFFFFF
            return self.counter

    naive = NaiveISNGenerator()
    print("  Sequential ISNs from naive generator:")
    isns = [naive.get_isn() for _ in range(5)]
    for i, isn in enumerate(isns):
        diff = isns[i] - isns[i - 1] if i > 0 else 0
        print(f"    Connection {i + 1}: ISN = {isn:>12d}  "
              f"(delta = {diff:>8d})")
    print("  --> Predictable! Attacker can guess next ISN.")

    # --- Strategy 2: RFC 6528 cryptographic (SECURE) ---
    print(f"\n  Strategy 2: RFC 6528 cryptographic (SECURE)")
    print("  " + "-" * 50)
    print("  ISN = HMAC(secret, src_ip + dst_ip + src_port + dst_port) + timer\n")

    secret_key = os.urandom(32)  # Server-side secret, rotated periodically

    def rfc6528_isn(src_ip, src_port, dst_ip, dst_port, secret):
        """Generate ISN per RFC 6528."""
        data = f"{src_ip}:{src_port}:{dst_ip}:{dst_port}".encode()
        h = hashlib.sha256(secret + data).digest()
        hash_component = struct.unpack("!I", h[:4])[0]
        # Timer component: microseconds modulo 2^32
        timer = int(time.monotonic() * 1_000_000) & 0xFFFFFFFF
        return (hash_component + timer) & 0xFFFFFFFF

    # Same client connecting to the same server -- ISNs still differ
    print("  ISNs for same 4-tuple with cryptographic generator:")
    for i in range(5):
        isn = rfc6528_isn("10.0.0.1", 49152 + i, "10.0.0.2", 443, secret_key)
        print(f"    Connection {i + 1}: ISN = {isn:>12d}")
    print("  --> Unpredictable! Attacker cannot guess next ISN.")

    # Show how different 4-tuples produce wildly different ISNs
    print("\n  ISNs for different source ports (same moment):")
    for port in [49152, 49153, 49154]:
        isn = rfc6528_isn("10.0.0.1", port, "10.0.0.2", 443, secret_key)
        print(f"    src_port={port}: ISN = {isn:>12d}")
    print("  --> Different 4-tuples yield uncorrelated ISNs.")

    # HFT relevance: ISN generation adds negligible latency (< 1 us)
    # but the security it provides prevents connection hijacking
    print(f"\n  [HFT] ISN generation via HMAC-SHA256 adds < 1 us overhead.")
    print(f"  Negligible cost, but prevents TCP session hijacking attacks")
    print(f"  that could inject rogue orders into a trading session.")


# =============================================================================
# DEMO 3: SYN Flood Simulation and SYN Cookie Defense
# =============================================================================

def demo_syn_flood_and_cookies():
    """Simulate a SYN flood attack and demonstrate SYN cookie defense."""
    print("\n" + "=" * 65)
    print("DEMO 3: SYN Flood Simulation and SYN Cookie Defense")
    print("=" * 65)

    # --- Part A: Traditional server with backlog queue ---
    print("\n  Part A: Traditional server (finite backlog)")
    print("  " + "-" * 50)

    BACKLOG_SIZE = 8  # Small for demonstration

    class TraditionalServer:
        """Server that allocates a TCB for each SYN."""
        def __init__(self, backlog):
            self.backlog = backlog
            self.half_open = {}  # src -> TCB state
            self.established = {}

        def receive_syn(self, src_ip, src_port):
            key = (src_ip, src_port)
            if len(self.half_open) >= self.backlog:
                return False, "DROPPED (backlog full)"
            # Allocate TCB -- this is the vulnerability
            self.half_open[key] = {
                "state": "SYN_RECEIVED",
                "server_isn": struct.unpack("!I", os.urandom(4))[0],
            }
            return True, "SYN-ACK sent"

        def receive_ack(self, src_ip, src_port, ack_num):
            key = (src_ip, src_port)
            if key in self.half_open:
                entry = self.half_open.pop(key)
                self.established[key] = entry
                return True, "ESTABLISHED"
            return False, "No matching half-open connection"

    server = TraditionalServer(BACKLOG_SIZE)

    # Legitimate connection first
    ok, msg = server.receive_syn("10.0.0.100", 50000)
    print(f"\n  Legitimate SYN from 10.0.0.100:50000 -> {msg}")

    # SYN flood with spoofed IPs
    print(f"\n  SYN flood attack (backlog = {BACKLOG_SIZE}):")
    for i in range(12):
        spoofed_ip = f"192.168.{i // 256}.{i % 256}"
        ok, msg = server.receive_syn(spoofed_ip, 1234)
        status = "accepted" if ok else "DROPPED"
        print(f"    SYN from {spoofed_ip:>15s}:1234 -> {status}")

    print(f"\n  Half-open connections: {len(server.half_open)}")
    print(f"  Established:          {len(server.established)}")
    print(f"  Result: legitimate clients cannot connect!")

    # --- Part B: SYN cookie server ---
    print(f"\n  Part B: SYN cookie server (stateless until ACK)")
    print("  " + "-" * 50)

    class SynCookieServer:
        """Server using SYN cookies -- no per-SYN state."""
        def __init__(self, secret):
            self.secret = secret
            self.established = {}
            self.syns_processed = 0  # No backlog limit!

        def _compute_cookie(self, src_ip, src_port, dst_port, time_count):
            """Compute a SYN cookie ISN."""
            data = f"{src_ip}:{src_port}:{dst_port}:{time_count}".encode()
            h = hashlib.sha256(self.secret + data).digest()
            return struct.unpack("!I", h[:4])[0]

        def receive_syn(self, src_ip, src_port, dst_port=443):
            """Process SYN without allocating any state."""
            self.syns_processed += 1
            time_count = int(time.monotonic()) & 0x1F  # 5-bit time counter
            cookie = self._compute_cookie(src_ip, src_port, dst_port,
                                          time_count)
            # In reality, SYN-ACK is sent with seq=cookie
            return True, f"SYN-ACK sent (cookie=0x{cookie:08X})"

        def receive_ack(self, src_ip, src_port, ack_num, dst_port=443):
            """Validate the ACK against recomputed cookie."""
            # Try current and previous time counter (handle boundary)
            for delta in (0, 1):
                time_count = (int(time.monotonic()) & 0x1F) - delta
                expected = self._compute_cookie(src_ip, src_port, dst_port,
                                                time_count)
                if (ack_num - 1) & 0xFFFFFFFF == expected:
                    self.established[(src_ip, src_port)] = True
                    return True, "ESTABLISHED (cookie verified)"
            return False, "REJECTED (invalid cookie)"

    cookie_server = SynCookieServer(os.urandom(32))

    # Same flood -- but this time, no state exhaustion
    print(f"\n  SYN flood against cookie server:")
    for i in range(12):
        spoofed_ip = f"192.168.{i // 256}.{i % 256}"
        ok, msg = cookie_server.receive_syn(spoofed_ip, 1234)
        if i < 3 or i == 11:
            print(f"    SYN from {spoofed_ip:>15s}:1234 -> accepted (no state)")
        elif i == 3:
            print(f"    ... ({12 - 4} more SYNs, all accepted without state) ...")

    print(f"\n  SYNs processed:  {cookie_server.syns_processed}")
    print(f"  State allocated: 0 (zero! cookies are stateless)")

    # Legitimate client completes handshake with valid cookie
    print(f"\n  Legitimate client completing handshake:")
    _, msg = cookie_server.receive_syn("10.0.0.100", 50000)
    print(f"    SYN  -> {msg}")
    # Simulate: client echoes cookie + 1 in its ACK
    time_count = int(time.monotonic()) & 0x1F
    cookie_val = cookie_server._compute_cookie("10.0.0.100", 50000, 443,
                                                time_count)
    ok, msg = cookie_server.receive_ack("10.0.0.100", 50000, cookie_val + 1)
    print(f"    ACK  -> {msg}")

    # HFT relevance
    print(f"\n  [HFT] SYN cookies protect exchange gateways from SYN floods")
    print(f"  during high-volume connection bursts (e.g., market open).")
    print(f"  Trade-off: TCP options lost, but connection establishment")
    print(f"  remains possible under attack.")


# =============================================================================
# DEMO 4: Connection Setup Latency Calculator
# =============================================================================

def demo_latency_calculator():
    """Calculate handshake latency for various network scenarios relevant
    to HFT infrastructure."""
    print("\n" + "=" * 65)
    print("DEMO 4: Connection Setup Latency Calculator")
    print("=" * 65)

    # HFT-relevant network scenarios
    scenarios = [
        ("Co-located server (same rack)", 0.5),
        ("Same data center (cross-rack)", 5.0),
        ("Campus network (same building)", 50.0),
        ("Metro fiber (NYC <-> NJ)", 200.0),
        ("Cross-country fiber (NYC <-> Chicago)", 13000.0),
        ("Transatlantic (NYC <-> London)", 70000.0),
        ("Microwave link (NYC <-> Chicago)", 8000.0),
    ]

    print(f"\n  {'Scenario':<42s} {'RTT':>10s} {'Handshake':>12s} {'TFO':>10s}")
    print(f"  {'-' * 42} {'-' * 10} {'-' * 12} {'-' * 10}")

    for name, rtt_us in scenarios:
        handshake_us = rtt_us      # Standard 3-way = 1 RTT
        tfo_us = 0.0               # TCP Fast Open = 0 RTT (data in SYN)

        # Format based on magnitude
        def fmt_us(val):
            if val >= 1000:
                return f"{val / 1000:.1f} ms"
            return f"{val:.1f} us"

        print(f"  {name:<42s} {fmt_us(rtt_us):>10s} "
              f"{fmt_us(handshake_us):>12s} {fmt_us(tfo_us):>10s}")

    # Detailed breakdown for a typical HFT scenario
    print(f"\n  Detailed breakdown: NYC data center to CME (Chicago)")
    print(f"  " + "-" * 55)

    rtt = 13000.0  # ~13 ms RTT fiber (~8 ms microwave); one-way ~6.5 ms fiber
    one_way = rtt / 2

    print(f"""
    Network RTT (fiber):     {rtt:.0f} us ({rtt / 1000:.1f} ms)
    One-way latency:         {one_way:.0f} us

    Standard TCP handshake:
      t=0       us  Client sends SYN
      t={one_way:.0f}  us  Server receives SYN, sends SYN-ACK
      t={rtt:.0f}  us  Client receives SYN-ACK, sends ACK + data
      t={rtt + one_way:.0f} us  Server receives first data

      Total until data arrives at server: {rtt + one_way:.0f} us ({(rtt + one_way) / 1000:.1f} ms)
      Handshake overhead (before data):   {rtt:.0f} us ({rtt / 1000:.1f} ms)

    With persistent connection (pre-connected):
      t=0       us  Client sends data immediately
      t={one_way:.0f}  us  Server receives data

      Savings: {rtt:.0f} us ({rtt / 1000:.1f} ms) -- the full handshake eliminated

    With TCP Fast Open (repeat connection):
      t=0       us  Client sends SYN + TFO cookie + data
      t={one_way:.0f}  us  Server delivers data to application
      t={rtt:.0f}  us  Client receives SYN-ACK (handshake completes)

      Savings: {one_way:.0f} us vs standard handshake""")

    # Connection warm-up considerations
    print(f"\n  [HFT] Connection warm-up considerations:")
    print(f"    - Pre-connect to all exchange gateways 30+ seconds before open")
    print(f"    - Send application heartbeats every 1-5 seconds to keep alive")
    print(f"    - Monitor connection state: a dropped connection at market open")
    print(f"      costs {rtt:.0f} us (handshake) + kernel buffer re-warming")
    print(f"    - Maintain backup connections to secondary gateways")


# =============================================================================
# DEMO 5: Simultaneous Open Scenario
# =============================================================================

def demo_simultaneous_open():
    """Simulate the rare simultaneous open where both sides send SYN."""
    print("\n" + "=" * 65)
    print("DEMO 5: Simultaneous Open Scenario")
    print("=" * 65)

    SYN = 0x02
    ACK = 0x10

    def flag_str(flags):
        parts = []
        if flags & SYN: parts.append("SYN")
        if flags & ACK: parts.append("ACK")
        return "|".join(parts)

    class TCPEndpoint:
        """Simplified TCP state machine for connection establishment."""
        CLOSED = "CLOSED"
        SYN_SENT = "SYN_SENT"
        SYN_RECEIVED = "SYN_RECEIVED"
        ESTABLISHED = "ESTABLISHED"

        def __init__(self, name, isn):
            self.name = name
            self.isn = isn
            self.state = self.CLOSED
            self.seq = isn
            self.peer_isn = None

        def send_syn(self):
            """Initiate connection: send SYN and move to SYN_SENT."""
            self.state = self.SYN_SENT
            pkt = {"seq": self.isn, "ack": 0, "flags": SYN}
            return pkt

        def receive(self, pkt):
            """Process an incoming packet and return response (if any)."""
            flags = pkt["flags"]
            response = None

            if self.state == self.SYN_SENT:
                if flags == SYN:
                    # Simultaneous open: received SYN while in SYN_SENT
                    # Transition to SYN_RECEIVED, reply with SYN-ACK
                    self.peer_isn = pkt["seq"]
                    self.state = self.SYN_RECEIVED
                    response = {
                        "seq": self.isn,
                        "ack": self.peer_isn + 1,
                        "flags": SYN | ACK,
                    }
                elif flags == (SYN | ACK):
                    # Normal handshake: received SYN-ACK
                    self.peer_isn = pkt["seq"]
                    self.state = self.ESTABLISHED
                    response = {
                        "seq": self.isn + 1,
                        "ack": self.peer_isn + 1,
                        "flags": ACK,
                    }

            elif self.state == self.SYN_RECEIVED:
                if flags == (SYN | ACK):
                    # Simultaneous open: received SYN-ACK
                    self.state = self.ESTABLISHED
                    # No response needed (or send ACK)

            return response

    # --- Normal handshake ---
    print(f"\n  Normal three-way handshake:")
    print(f"  " + "-" * 50)
    client = TCPEndpoint("Client", isn=1000)
    server_isn = 5000

    syn = client.send_syn()
    print(f"  1. Client -> SYN       seq={syn['seq']}, "
          f"flags={flag_str(syn['flags'])}")
    print(f"     Client state: {client.state}")

    # Server processes SYN (simplified)
    syn_ack = {"seq": server_isn, "ack": syn["seq"] + 1,
               "flags": SYN | ACK}
    print(f"  2. Server -> SYN|ACK   seq={syn_ack['seq']}, "
          f"ack={syn_ack['ack']}, flags={flag_str(syn_ack['flags'])}")

    ack = client.receive(syn_ack)
    print(f"  3. Client -> ACK       seq={ack['seq']}, "
          f"ack={ack['ack']}, flags={flag_str(ack['flags'])}")
    print(f"     Client state: {client.state}")
    print(f"     Packets exchanged: 3")

    # --- Simultaneous open ---
    print(f"\n  Simultaneous open (both sides SYN at the same time):")
    print(f"  " + "-" * 50)

    host_a = TCPEndpoint("Host A", isn=2000)
    host_b = TCPEndpoint("Host B", isn=7000)

    # Both send SYN simultaneously
    syn_a = host_a.send_syn()
    syn_b = host_b.send_syn()
    print(f"  1a. Host A -> SYN   seq={syn_a['seq']}, "
          f"flags={flag_str(syn_a['flags'])}")
    print(f"  1b. Host B -> SYN   seq={syn_b['seq']}, "
          f"flags={flag_str(syn_b['flags'])}")
    print(f"      Host A state: {host_a.state}")
    print(f"      Host B state: {host_b.state}")

    # Each receives the other's SYN (crosses in flight)
    resp_a = host_a.receive(syn_b)
    resp_b = host_b.receive(syn_a)
    print(f"\n  2a. Host A receives SYN from B, sends SYN|ACK")
    print(f"      -> seq={resp_a['seq']}, ack={resp_a['ack']}, "
          f"flags={flag_str(resp_a['flags'])}")
    print(f"      Host A state: {host_a.state}")
    print(f"  2b. Host B receives SYN from A, sends SYN|ACK")
    print(f"      -> seq={resp_b['seq']}, ack={resp_b['ack']}, "
          f"flags={flag_str(resp_b['flags'])}")
    print(f"      Host B state: {host_b.state}")

    # Each receives the other's SYN-ACK
    host_a.receive(resp_b)
    host_b.receive(resp_a)
    print(f"\n  3a. Host A receives SYN|ACK from B")
    print(f"      Host A state: {host_a.state}")
    print(f"  3b. Host B receives SYN|ACK from B")
    print(f"      Host B state: {host_b.state}")
    print(f"\n  Packets exchanged: 4 (vs 3 for normal handshake)")

    # HFT note
    print(f"\n  [HFT] Simultaneous open is extremely rare in practice.")
    print(f"  Trading systems always use client-server model: the trading")
    print(f"  engine connects to the exchange, never the reverse.")


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 65)
    print("  DAY 24: TCP THREE-WAY HANDSHAKE")
    print("=" * 65 + "\n")

    demo_three_way_handshake()
    demo_isn_generation()
    demo_syn_flood_and_cookies()
    demo_latency_calculator()
    demo_simultaneous_open()

    print("\n" + "=" * 65)
    print("KEY TAKEAWAYS")
    print("=" * 65)
    print("""
    1. The three-way handshake (SYN, SYN-ACK, ACK) costs exactly 1 RTT
       before any data can flow. Each side exchanges its ISN so both
       directions of the byte stream are synchronized.

    2. ISNs must be cryptographically unpredictable (RFC 6528) to prevent
       TCP session hijacking. Modern OSes use HMAC(secret, 4-tuple) + timer.

    3. The third packet (ACK) is essential: without it, the server cannot
       confirm the client received its ISN, and old duplicate SYNs could
       create phantom connections (the "two generals" problem).

    4. SYN floods exploit per-SYN state allocation. SYN cookies eliminate
       this by encoding connection state in the SYN-ACK's ISN, requiring
       zero memory per SYN. Trade-off: TCP options are not preserved.

    5. For HFT: pre-establish all connections before market open to avoid
       handshake latency. Keep connections warm with heartbeats. A dropped
       connection at a critical moment costs at minimum 1 RTT to restore
       plus kernel buffer re-warming time.

    6. TCP Fast Open (TFO) can eliminate the handshake RTT on repeat
       connections by sending data in the SYN packet, but persistent
       connections remain the primary HFT strategy.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 9293 — Transmission Control Protocol — the connection-setup state
#   machine: SYN, SYN-ACK, ACK and initial sequence number selection —
#   https://www.rfc-editor.org/rfc/rfc9293
# - RFC 4987 — TCP SYN Flooding Attacks and Common Mitigations — SYN
#   cookies and backlog defenses covered in this lesson —
#   https://www.rfc-editor.org/rfc/rfc4987
# - High Performance Browser Networking — "Three-Way Handshake" — why the
#   1-RTT setup cost dominates short-lived connections —
#   https://hpbn.co/building-blocks-of-tcp/#three-way-handshake
# =============================================================================
