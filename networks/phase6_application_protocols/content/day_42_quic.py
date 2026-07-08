"""
Day 42: QUIC Protocol
======================

Topics Covered:
    1. QUIC Motivation (TCP+TLS latency, Head-of-Line blocking)
    2. QUIC = UDP + TLS 1.3 + Multiplexed Streams
    3. 0-RTT Connection Establishment
    4. Connection Migration (Connection IDs)
    5. No Head-of-Line Blocking (Independent Streams)
    6. QUIC Packet Format
    7. Flow Control (Per-Stream and Connection-Level)
    8. Loss Detection (Packet Numbers, Not Sequence Numbers)
    9. HTTP/3 over QUIC
    10. Comparison with TCP+TLS

=============================================================================
SECTION 1: QUIC MOTIVATION
=============================================================================

TCP+TLS has served the internet for decades, but its design imposes
latency costs that matter at the microsecond level in HFT:

    Problem 1: Handshake Latency
    ----------------------------
    TCP requires a 3-way handshake (1 RTT), then TLS 1.3 adds another
    handshake (1 RTT). Total: 2 RTTs before any application data flows.

    TCP + TLS 1.3 Connection Setup:

        Client                              Server
          |                                    |
          |---------- SYN ------------------>  |   \
          |<--------- SYN+ACK -------------- |    > 1 RTT (TCP)
          |---------- ACK ------------------>  |   /
          |                                    |
          |---------- ClientHello ---------->  |   \
          |<--------- ServerHello+Certs -----  |    > 1 RTT (TLS 1.3)
          |---------- Finished ------------->  |   /
          |                                    |
          |======== Application Data =======>  |   (finally!)
          |                                    |

    At 10 ms RTT: 20 ms wasted before first byte.
    At 1 ms RTT (co-located): still 2 ms wasted.

    Problem 2: Head-of-Line (HoL) Blocking
    ---------------------------------------
    TCP guarantees in-order delivery. If packet N is lost, packets
    N+1, N+2, ... are held in the kernel receive buffer until N is
    retransmitted, even if they belong to completely independent
    application-level streams.

    TCP with multiplexed streams (e.g., HTTP/2):

        Stream A: [pkt1] [pkt2] [pkt3]
        Stream B: [pkt4] [pkt5] [pkt6]

        Wire order: pkt1, pkt2, pkt4, pkt3, pkt5, pkt6
                              ^
                          pkt4 lost!

        TCP behavior: pkt3, pkt5, pkt6 ALL blocked waiting for pkt4
        Even though pkt3 belongs to Stream A (unrelated to pkt4).

    In HFT, this means a single lost packet on one market data stream
    can stall ALL streams on that TCP connection -- including the one
    carrying a fill notification you need to hedge immediately.

    Problem 3: Ossification
    -----------------------
    TCP headers are parsed by middleboxes (firewalls, NATs, load
    balancers). Any protocol change risks breaking these devices.
    QUIC encrypts nearly everything, preventing middlebox interference.


INTERVIEW: Q/A -- QUIC Motivation
---------------------------------
Q: Why was TCP+TLS insufficient for modern low-latency applications?
A: Three reasons: (1) 2-RTT handshake latency before first data byte;
   (2) head-of-line blocking across multiplexed streams because TCP
   enforces in-order delivery at the byte-stream level; (3) protocol
   ossification -- middleboxes inspect and sometimes mangle TCP options,
   making it nearly impossible to deploy TCP extensions.

Q: Why does HoL blocking matter more in HFT than in web browsing?
A: In web browsing, HoL blocking adds milliseconds to page load -- an
   annoyance. In HFT, a stalled fill notification or stale quote can
   mean a position is unhedged for microseconds to milliseconds, which
   can translate to significant P&L impact during volatile markets.

Q: If QUIC runs over UDP, does it lose reliability?
A: No. QUIC implements its own reliability, ordering (per-stream),
   congestion control, and flow control on top of UDP. UDP is merely
   the substrate to bypass kernel TCP stack limitations.


=============================================================================
SECTION 2: QUIC = UDP + TLS 1.3 + MULTIPLEXED STREAMS
=============================================================================

QUIC (RFC 9000) is a transport protocol that provides:
    - Reliable, stream-multiplexed transport
    - Integrated TLS 1.3 encryption (RFC 9001)
    - Connection migration via Connection IDs
    - Userspace implementation (not locked in kernel)

    Architecture Comparison:

    +---------------------+          +---------------------+
    |   TCP/TLS Stack     |          |   QUIC Stack        |
    +---------------------+          +---------------------+
    | HTTP/2              |          | HTTP/3              |
    +---------------------+          +---------------------+
    | TLS 1.3             |          | QUIC Transport      |
    +---------------------+          | (includes TLS 1.3)  |
    | TCP                 |          +---------------------+
    +---------------------+          | UDP                 |
    | IP                  |          +---------------------+
    +---------------------+          | IP                  |
                                     +---------------------+

    Key differences:
    - TLS is fused INTO QUIC, not layered on top separately
    - Streams are a first-class primitive (not bolted on like HTTP/2)
    - Runs in userspace -- updates deploy as app updates, not OS patches
    - Loss recovery is per-stream, not per-connection

    HFT Relevance:
    - Userspace implementation means trading firms can tune congestion
      control, loss detection, and pacing without kernel patches
    - Stream independence means market data, order flow, and heartbeats
      can share one connection without interfering with each other
    - Deploying protocol improvements is as fast as deploying a new binary


=============================================================================
SECTION 3: 0-RTT CONNECTION ESTABLISHMENT
=============================================================================

QUIC combines the transport and crypto handshakes into a single flight.
New connection: 1 RTT. Resumed connection: 0 RTT.

    QUIC 1-RTT Handshake (new connection):

        Client                              Server
          |                                    |
          |--- Initial[ClientHello] -------->  |   \
          |<-- Initial[ServerHello]             |    > 1 RTT
          |    Handshake[Certs, Finished] ---   |   /
          |--- Handshake[Finished] ---------->  |
          |                                    |
          |======== Application Data =======>  |  (1 RTT total!)

    vs TCP+TLS = 2 RTTs. QUIC saves 1 full RTT on every new connection.

    QUIC 0-RTT Resumption (previously connected):

        Client                              Server
          |                                    |
          |--- Initial[ClientHello]            |
          |    + 0-RTT[App Data] ----------->  |   0 RTT!
          |<-- Initial[ServerHello]            |
          |    Handshake[Finished] ----------  |
          |                                    |

    The client sends application data in its FIRST packet using a
    pre-shared key (PSK) from the previous session. The server can
    process it immediately.

    0-RTT Security Caveat:
    - 0-RTT data is NOT forward-secret (uses PSK from prior session)
    - 0-RTT data is replayable -- an attacker can capture and resend it
    - Servers must ensure 0-RTT requests are idempotent
    - For HFT: order submissions in 0-RTT would be dangerous (replay
      risk). Market data subscriptions or heartbeats are safer candidates.

INTERVIEW: Q/A -- 0-RTT
------------------------
Q: How does QUIC achieve 0-RTT on resumed connections?
A: The client caches a Pre-Shared Key (PSK) and transport parameters
   from a prior session. On reconnection, it encrypts early data with
   the PSK and sends it alongside the ClientHello. The server decrypts
   using the same PSK before completing the new handshake.

Q: Why is 0-RTT data considered unsafe for trading orders?
A: 0-RTT data can be replayed by a network-level attacker. If a 0-RTT
   packet contains "BUY 1000 AAPL", an attacker could replay it and
   cause duplicate order submission. Servers must either reject replays
   or restrict 0-RTT to idempotent operations.

Q: What is the total latency saving of QUIC 0-RTT vs TCP+TLS 1.3?
A: TCP+TLS 1.3 = 2 RTTs. QUIC 0-RTT = 0 RTTs for early data.
   Saving = 2 RTTs. At 5 ms RTT, that is 10 ms saved -- an eternity
   in HFT, where strategies measure alpha in single-digit microseconds.


=============================================================================
SECTION 4: CONNECTION MIGRATION (CONNECTION IDS)
=============================================================================

TCP connections are identified by the 4-tuple:
    (src_ip, src_port, dst_ip, dst_port)

If any element changes (e.g., NAT rebinding, interface switch), the
TCP connection breaks and must be re-established.

QUIC connections are identified by Connection IDs (CIDs):

    +---------------------------------------------------------------+
    | TCP Identification          | QUIC Identification             |
    +---------------------------------------------------------------+
    | (10.0.0.1, 54321,          | Connection ID: 0xABCD1234       |
    |  172.16.0.1, 443)          | (independent of IP/port)        |
    +---------------------------------------------------------------+
    | NAT rebind changes port    | NAT rebind: CID unchanged,      |
    | --> connection DEAD        | --> connection SURVIVES          |
    +---------------------------------------------------------------+

    Migration Flow:

        Client (WiFi: 10.0.0.5)               Server
          |  CID=0xABCD                          |
          |--- QUIC pkt, CID=0xABCD ---------->  |
          |<-- QUIC pkt, CID=0xABCD ----------   |
          |                                      |
          ... (client switches to 4G: 172.16.0.9)
          |                                      |
          |--- QUIC pkt, CID=0xABCD ---------->  |
          |    (new src IP, same CID)            |
          |<-- PATH_CHALLENGE -----------------  |
          |--- PATH_RESPONSE ----------------->  |
          |<-- QUIC pkt, CID=0xABCD ----------   |
          |    (migration complete!)             |

    The server validates the new path with PATH_CHALLENGE/PATH_RESPONSE
    to prevent spoofing attacks, then continues using the new address.

    HFT Relevance:
    - Primary/backup network failover without reconnection delay
    - If a firm has redundant network paths (common in co-located setups),
      QUIC can migrate seamlessly when the primary path fails
    - No need to re-establish TCP connections, re-authenticate, or
      re-subscribe to market data feeds after a network blip


=============================================================================
SECTION 5: NO HEAD-OF-LINE BLOCKING
=============================================================================

QUIC streams are independent. Loss on Stream A does not block Stream B.

    TCP (HTTP/2) with packet loss:

        Stream 0: |Frame A1|Frame A2|          |Frame A3|
        Stream 1: |Frame B1|         |Frame B2|
                                      ^
                                  B2 LOST on wire

        TCP receive buffer:
        [A1][A2][  hole  ][A3][...]
                    ^
            Everything after the hole is blocked.
            A3 cannot be delivered even though it is complete.
            Stream 0 is punished for Stream 1's lost packet.

    QUIC with packet loss:

        Stream 0: |Frame A1|Frame A2|Frame A3|  --> delivered immediately
        Stream 1: |Frame B1|  (hole) |Frame B2| --> B1 delivered, B2 waits
                              ^
                          loss only affects Stream 1

        Stream 0 is completely unaffected by Stream 1's loss.

    This is the single biggest advantage of QUIC for applications
    that multiplex independent data streams:

    +----------------------------------------------+
    | Protocol   | Streams | HoL Blocking?         |
    +----------------------------------------------+
    | HTTP/1.1   | 1/conn  | Yes (sequential reqs)  |
    | HTTP/2+TCP | N/conn  | Yes (TCP-level)        |
    | HTTP/3+QUIC| N/conn  | No (per-stream only)   |
    +----------------------------------------------+


INTERVIEW: Q/A -- HoL Blocking
-------------------------------
Q: Explain how QUIC eliminates head-of-line blocking.
A: QUIC implements independent byte-stream ordering per stream. Each
   stream has its own sequence space. A lost packet only blocks the
   stream(s) whose data it carried. Other streams continue delivery
   unimpeded. This contrasts with TCP, where a single lost segment
   blocks ALL data behind it regardless of stream membership.

Q: In an HFT context, give a concrete scenario where QUIC's lack
   of HoL blocking provides an advantage.
A: A trading gateway multiplexes three streams over one connection:
   (1) market data, (2) order acknowledgments, (3) heartbeats. If a
   market data packet is lost, TCP would stall order acknowledgments
   and heartbeats too. With QUIC, only the market data stream pauses
   for retransmission; order acks arrive without delay.


=============================================================================
SECTION 6: QUIC PACKET FORMAT
=============================================================================

QUIC has two header forms: Long Header (handshake) and Short Header
(post-handshake, most traffic).

    Long Header (used during handshake):

     0                   1                   2                   3
     0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
    +-+-+-+-+-+-+-+-+
    |1|1|T T|X X X X|  Header Form (1=Long), Fixed Bit, Type, Reserved
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                         Version (32)                          |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |DCID Len (8)   |   Destination Connection ID (0..160)          |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |SCID Len (8)   |   Source Connection ID (0..160)               |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                    Type-Specific Payload ...                   |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+

    Short Header (1-RTT, post-handshake -- most traffic):

     0                   1                   2                   3
     0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
    +-+-+-+-+-+-+-+-+
    |0|1|S|R|R|K|P P|  Header Form (0=Short), Fixed, Spin, Rsvd, KeyPhase, PktNumLen
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |          Destination Connection ID (0..160)                   |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |             Packet Number (8/16/24/32)                        |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |                  Protected Payload (*)                        |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+

    Key points:
    - Short header has NO Source CID (saves bytes per packet)
    - Packet Number is variable-length (1-4 bytes) to save overhead
    - Everything after the header byte is encrypted (except CID)
    - Spin bit (S) can be used for passive RTT measurement

    QUIC Frame Types (inside the encrypted payload):
    +----------+---------------------+-----------------------------+
    | Type     | Name                | Purpose                     |
    +----------+---------------------+-----------------------------+
    | 0x00     | PADDING             | Pad to minimum size         |
    | 0x01     | PING                | Keep-alive, RTT probe       |
    | 0x02-0x03| ACK                 | Acknowledge received pkts   |
    | 0x04     | RESET_STREAM        | Abruptly terminate a stream |
    | 0x05     | STOP_SENDING        | Request peer stop sending   |
    | 0x06     | CRYPTO              | Handshake crypto data       |
    | 0x07     | NEW_TOKEN           | Token for 0-RTT             |
    | 0x08-0x0f| STREAM              | Stream data (with variants) |
    | 0x10     | MAX_DATA            | Connection-level flow ctrl  |
    | 0x11     | MAX_STREAM_DATA     | Per-stream flow control     |
    | 0x12-0x13| MAX_STREAMS         | Limit number of streams     |
    | 0x1a     | PATH_CHALLENGE      | Path validation             |
    | 0x1b     | PATH_RESPONSE       | Path validation response    |
    | 0x1c-0x1d| CONNECTION_CLOSE    | Close connection            |
    +----------+---------------------+-----------------------------+


=============================================================================
SECTION 7: FLOW CONTROL
=============================================================================

QUIC provides TWO levels of flow control:

    1. Connection-Level: total bytes across ALL streams
    2. Per-Stream: bytes within a single stream

    This prevents any single stream from monopolizing the connection.

    Flow Control Mechanism:

        Sender                              Receiver
          |                                    |
          |  MAX_STREAM_DATA(stream=1, 64KB)   |
          |<-----------------------------------| (receiver grants 64KB)
          |                                    |
          |  STREAM(stream=1, offset=0, 32KB)  |
          |----------------------------------->| (sender uses 32KB)
          |                                    |
          |  STREAM(stream=1, offset=32K, 32KB)|
          |----------------------------------->| (sender hits limit)
          |                                    |
          |  MAX_STREAM_DATA(stream=1, 128KB)  |
          |<-----------------------------------| (receiver extends)
          |                                    |

    Connection-level MAX_DATA works identically but sums across all
    streams. The sender must respect BOTH limits.

    HFT Relevance:
    - Per-stream flow control prevents a high-bandwidth market data
      stream from starving a low-bandwidth order entry stream
    - Firms can tune flow control windows per stream type to match
      expected data rates


=============================================================================
SECTION 8: LOSS DETECTION -- PACKET NUMBERS, NOT SEQUENCE NUMBERS
=============================================================================

TCP uses byte-sequence numbers. A retransmitted segment carries the
SAME sequence number as the original. This creates the "retransmission
ambiguity" problem: the ACK could be for the original or the retransmit.

QUIC uses strictly increasing packet numbers. A retransmitted frame
gets a NEW packet number. This eliminates ambiguity.

    TCP Retransmission Ambiguity:

        Sender                        Receiver
          |--- SEQ=1000, 100 bytes -->|   (lost)
          |                           |
          |--- SEQ=1000, 100 bytes -->|   (retransmit)
          |<-- ACK=1100 --------------|
          |                           |
          Was this ACK for the original or the retransmit?
          RTT measurement is ambiguous (Karn's algorithm needed).

    QUIC Unambiguous Loss Detection:

        Sender                        Receiver
          |--- PKT#5, STREAM data --->|   (lost)
          |                           |
          |--- PKT#8, same STREAM data|   (retransmit, NEW pkt number)
          |---------------------------> |
          |<-- ACK(8) ----------------|
          |                           |
          ACK is clearly for PKT#8. RTT = time(PKT#8 sent to ACK rcvd).
          PKT#5 is known lost because it was never ACKed.

    QUIC uses three mechanisms for loss detection:
    1. Packet threshold: a packet is lost if 3+ higher-numbered packets
       are acknowledged (similar to TCP's 3 dup-ACK rule)
    2. Time threshold: a packet is lost if not acknowledged within
       max(kTimeThreshold * smoothed_RTT, kGranularity)
    3. Probe Timeout (PTO): when no ACKs arrive, send probe packets
       to elicit ACKs (replaces TCP's RTO)

INTERVIEW: Q/A -- Loss Detection
---------------------------------
Q: Why are QUIC packet numbers always increasing, never reused?
A: Reusing sequence numbers (as TCP does for retransmissions) creates
   ambiguity in RTT measurement and loss detection. QUIC's monotonic
   packet numbers let the sender unambiguously determine which packet
   an ACK corresponds to, enabling precise RTT estimation and faster
   loss recovery.

Q: How does QUIC's loss detection compare to TCP for HFT?
A: QUIC detects losses faster because: (1) no retransmission ambiguity
   means more accurate RTT estimates and tighter loss timeouts; (2)
   per-stream retransmission means only the affected stream stalls;
   (3) the PTO mechanism is more aggressive than TCP's exponential
   backoff RTO. For HFT, faster loss recovery means stale data is
   replaced sooner.


=============================================================================
SECTION 9: HTTP/3 OVER QUIC
=============================================================================

HTTP/3 (RFC 9114) is HTTP semantics mapped onto QUIC streams.

    HTTP/2 over TCP:                HTTP/3 over QUIC:

    +-------------------+          +-------------------+
    | HTTP/2 Framing    |          | HTTP/3 Framing    |
    +-------------------+          +-------------------+
    | HTTP/2 Streams    |          | QUIC Streams      |
    | (in-TCP mux)      |          | (native mux)      |
    +-------------------+          +-------------------+
    | TLS 1.3           |          | QUIC (w/ TLS 1.3) |
    +-------------------+          +-------------------+
    | TCP               |          | UDP               |
    +-------------------+          +-------------------+

    HTTP/3 uses QUIC streams directly:
    - Request/response pairs each get their own bidirectional stream
    - QPACK header compression uses dedicated unidirectional streams
    - Server push uses unidirectional streams

    Stream mapping in HTTP/3:
    +--------------------+----------------------------+
    | QUIC Stream Type   | HTTP/3 Usage               |
    +--------------------+----------------------------+
    | Client bidi        | Request streams            |
    | Server bidi        | (not used)                 |
    | Client uni         | Control, QPACK encoder     |
    | Server uni         | Control, QPACK decoder,    |
    |                    | push streams               |
    +--------------------+----------------------------+

    HFT Relevance:
    - HTTP/3 is primarily relevant for REST-based trading APIs
    - FIX protocol and proprietary binary protocols over QUIC are
      more likely for direct exchange connectivity
    - HTTP/3 adoption signals QUIC maturity for broader deployment


=============================================================================
SECTION 10: TCP+TLS vs QUIC COMPARISON
=============================================================================

    +-----------------------------+------------------+------------------+
    | Feature                     | TCP + TLS 1.3    | QUIC             |
    +-----------------------------+------------------+------------------+
    | Handshake RTTs (new)        | 2 (1 TCP + 1 TLS)| 1                |
    | Handshake RTTs (resume)     | 1 (TLS 0-RTT)   | 0 (0-RTT)       |
    | HoL Blocking                | Yes (all streams)| No (per-stream)  |
    | Connection Migration        | No               | Yes (via CIDs)   |
    | Encryption                  | Payload only     | Headers + payload|
    | Implementation              | Kernel           | Userspace        |
    | Middlebox traversal         | Well-supported   | May be blocked   |
    | Congestion control          | Kernel-managed   | App-configurable |
    | Loss detection              | Seq-num based    | Pkt-num based    |
    | Stream multiplexing         | App-layer only   | Native           |
    | Header compression          | HPACK (HTTP/2)   | QPACK (HTTP/3)   |
    | Spin bit (passive RTT)      | No               | Yes              |
    +-----------------------------+------------------+------------------+

    HFT-Specific Considerations:

    Arguments FOR QUIC in trading:
    - 0-RTT reconnection after network blips
    - No HoL blocking across multiplexed data streams
    - Userspace = full control over congestion/pacing
    - Connection migration for network redundancy
    - Encrypted headers prevent middlebox interference

    Arguments AGAINST QUIC in trading (current reality):
    - UDP is blocked by many enterprise firewalls
    - Exchanges do not currently offer QUIC connectivity
    - Kernel bypass (DPDK, ef_vi) already operates at UDP level
    - Existing FIX/OUCH/ITCH protocols are TCP-based
    - QUIC userspace overhead may exceed kernel TCP for local links
    - Less battle-tested than TCP in ultra-low-latency environments

INTERVIEW: Q/A -- Comparison
-----------------------------
Q: Would you recommend QUIC for an HFT trading system today? Why or why not?
A: Not for direct exchange connectivity today, because exchanges offer
   TCP-based protocols (FIX, OUCH, ITCH) and kernel-bypass solutions
   (DPDK, Solarflare ef_vi) already minimize TCP overhead. However,
   QUIC is compelling for inter-datacenter communication, REST-based
   broker APIs, and disaster recovery scenarios where 0-RTT resumption
   and connection migration provide real advantages. As exchanges
   modernize, QUIC adoption may follow.

Q: What is the biggest obstacle to QUIC adoption in HFT networks?
A: Firewall/middlebox UDP blocking is the operational obstacle.
   Technically, the bigger issue is that QUIC runs in userspace, adding
   syscall overhead vs kernel-bypass TCP. For sub-microsecond latency
   budgets, any additional userspace processing is unacceptable.

Q: If an HFT firm used QUIC, which feature would provide the most value?
A: Connection migration. HFT firms invest heavily in network redundancy.
   QUIC's ability to seamlessly migrate connections when a primary NIC
   or switch fails -- without re-handshaking, re-authenticating, or
   re-subscribing to market data -- could reduce failover time from
   seconds (TCP reconnect) to near-zero.
"""

import struct
import time
import hashlib
import os
import socket


# ============================================================================
# DEMO 1: TCP+TLS vs QUIC Handshake Comparison (RTT Analysis)
# ============================================================================

def demo_1_handshake_rtt_comparison():
    """Compare handshake latency: TCP+TLS 1.3 vs QUIC (new and resumed)."""
    print("=" * 65)
    print("  DEMO 1: TCP+TLS vs QUIC Handshake RTT Comparison")
    print("=" * 65)

    rtt_values_ms = [0.05, 0.1, 0.5, 1.0, 5.0, 10.0, 50.0]

    print("\n  Scenario: New Connection (never connected before)")
    print("  " + "-" * 61)
    print(f"  {'RTT (ms)':>10} | {'TCP+TLS 1.3':>14} | {'QUIC 1-RTT':>14} | {'Saved':>10}")
    print("  " + "-" * 61)

    for rtt in rtt_values_ms:
        tcp_tls = 2 * rtt     # 1 RTT TCP + 1 RTT TLS 1.3
        quic_new = 1 * rtt    # 1 RTT combined handshake
        saved = tcp_tls - quic_new
        pct = (saved / tcp_tls) * 100
        print(f"  {rtt:>10.2f} | {tcp_tls:>11.2f} ms | {quic_new:>11.2f} ms | {saved:>6.2f} ms ({pct:.0f}%)")

    print()
    print("  Scenario: Resumed Connection (previously connected)")
    print("  " + "-" * 61)
    print(f"  {'RTT (ms)':>10} | {'TCP+TLS 0-RTT':>14} | {'QUIC 0-RTT':>14} | {'Saved':>10}")
    print("  " + "-" * 61)

    for rtt in rtt_values_ms:
        # TCP+TLS 0-RTT: still need TCP handshake (1 RTT) + TLS early data
        tcp_resume = 1 * rtt   # TCP SYN/SYN-ACK still required
        quic_resume = 0.0      # 0-RTT: data in first packet
        saved = tcp_resume - quic_resume
        print(f"  {rtt:>10.2f} | {tcp_resume:>11.2f} ms | {quic_resume:>11.2f} ms | {saved:>6.2f} ms (100%)")

    # Simulate cumulative savings over a trading day
    print()
    print("  Cumulative Savings Over a Trading Day:")
    print("  " + "-" * 61)
    reconnects_per_day = [10, 50, 100, 500]
    rtt_ms = 0.5  # typical co-located RTT

    for n in reconnects_per_day:
        tcp_total = n * (1 * rtt_ms)   # TCP+TLS resume = 1 RTT each
        quic_total = 0.0               # QUIC 0-RTT = 0 RTT each
        saved_ms = tcp_total - quic_total
        print(f"    {n:>4} reconnects x {rtt_ms} ms RTT: "
              f"TCP={tcp_total:>8.1f} ms, QUIC={quic_total:>5.1f} ms, "
              f"saved={saved_ms:>8.1f} ms")

    print()


# ============================================================================
# DEMO 2: Head-of-Line Blocking Demonstration
# ============================================================================

def demo_2_hol_blocking():
    """Demonstrate HoL blocking difference between TCP and QUIC."""
    print("=" * 65)
    print("  DEMO 2: Head-of-Line Blocking -- TCP vs QUIC")
    print("=" * 65)

    # Simulate packets from 3 independent streams
    streams = {
        0: "MarketData",
        1: "OrderAcks",
        2: "Heartbeat",
    }

    # Generate 15 packets across 3 streams
    packets = []
    for i in range(15):
        stream_id = i % 3
        seq_in_stream = i // 3
        packets.append({
            "pkt_num": i,
            "stream": stream_id,
            "stream_name": streams[stream_id],
            "seq": seq_in_stream,
            "data": f"S{stream_id}_D{seq_in_stream}",
        })

    # Simulate loss of packets 4 and 7
    lost_packets = {4, 7}

    print("\n  Packets sent (3 streams interleaved):")
    print("  " + "-" * 55)
    for p in packets:
        lost_marker = " <-- LOST!" if p["pkt_num"] in lost_packets else ""
        print(f"    Pkt#{p['pkt_num']:>2}: Stream {p['stream']} "
              f"({p['stream_name']:>11}) seq={p['seq']}{lost_marker}")

    # TCP behavior: everything after first lost packet is blocked
    print("\n  TCP Behavior (in-order delivery, all streams share one pipe):")
    print("  " + "-" * 55)
    first_loss = min(lost_packets)
    tcp_delivered = []
    tcp_blocked = []
    for p in packets:
        if p["pkt_num"] < first_loss:
            tcp_delivered.append(p)
        else:
            tcp_blocked.append(p)

    print(f"    Delivered immediately: {len(tcp_delivered)} packets "
          f"(pkt# 0-{first_loss - 1})")
    print(f"    BLOCKED (waiting for retransmit of pkt#{first_loss}): "
          f"{len(tcp_blocked)} packets")

    blocked_by_stream = {}
    for p in tcp_blocked:
        name = p["stream_name"]
        if name not in blocked_by_stream:
            blocked_by_stream[name] = 0
        blocked_by_stream[name] += 1

    for name, count in blocked_by_stream.items():
        has_loss = any(p["stream_name"] == name and p["pkt_num"] in lost_packets
                       for p in packets)
        reason = "(owns the lost packet)" if has_loss else "(INNOCENT BYSTANDER)"
        print(f"      {name:>12}: {count} packets blocked {reason}")

    # QUIC behavior: only affected streams are blocked
    print("\n  QUIC Behavior (per-stream ordering, independent delivery):")
    print("  " + "-" * 55)

    # Find which streams have losses
    streams_with_loss = set()
    for p in packets:
        if p["pkt_num"] in lost_packets:
            streams_with_loss.add(p["stream"])

    quic_delivered = 0
    quic_blocked = 0

    for stream_id, stream_name in streams.items():
        stream_pkts = [p for p in packets if p["stream"] == stream_id]
        if stream_id in streams_with_loss:
            # Find first lost seq in this stream
            lost_seqs = [p["seq"] for p in stream_pkts
                         if p["pkt_num"] in lost_packets]
            first_lost_seq = min(lost_seqs)
            delivered = sum(1 for p in stream_pkts
                           if p["seq"] < first_lost_seq)
            blocked = len(stream_pkts) - delivered
            quic_delivered += delivered
            quic_blocked += blocked
            print(f"    Stream {stream_id} ({stream_name:>11}): "
                  f"{delivered} delivered, {blocked} blocked (has loss)")
        else:
            quic_delivered += len(stream_pkts)
            print(f"    Stream {stream_id} ({stream_name:>11}): "
                  f"{len(stream_pkts)} delivered, 0 blocked (unaffected)")

    print()
    print(f"  Summary:")
    print(f"    TCP:  {len(tcp_delivered):>2} delivered, "
          f"{len(tcp_blocked):>2} blocked (ALL streams stalled)")
    print(f"    QUIC: {quic_delivered:>2} delivered, "
          f"{quic_blocked:>2} blocked (only affected streams stalled)")
    improvement = quic_delivered - len(tcp_delivered)
    print(f"    QUIC delivered {improvement} more packets immediately!")
    print()


# ============================================================================
# DEMO 3: QUIC Connection ID and Migration Simulation
# ============================================================================

def demo_3_connection_migration():
    """Simulate QUIC connection migration using Connection IDs."""
    print("=" * 65)
    print("  DEMO 3: QUIC Connection ID and Migration Simulation")
    print("=" * 65)

    # Generate a connection ID
    def generate_cid(length=8):
        return os.urandom(length)

    def format_cid(cid):
        return "0x" + cid.hex().upper()

    # Simulate a connection with migration
    initial_cid = generate_cid()
    new_cid = generate_cid()  # CID rotated after migration for privacy

    print("\n  Phase 1: Initial Connection")
    print("  " + "-" * 55)
    src_ip_1 = "10.0.1.50"
    src_port_1 = 54321
    dst_ip = "172.16.0.100"
    dst_port = 443

    print(f"    Client address:  {src_ip_1}:{src_port_1}")
    print(f"    Server address:  {dst_ip}:{dst_port}")
    print(f"    Connection ID:   {format_cid(initial_cid)}")
    print(f"    TCP 4-tuple:     ({src_ip_1}, {src_port_1}, {dst_ip}, {dst_port})")

    # Simulate some packets
    print("\n    Packets flowing normally:")
    for i in range(3):
        print(f"      --> PKT#{i}: CID={format_cid(initial_cid)}, "
              f"src={src_ip_1}:{src_port_1}")

    # Simulate network change (e.g., NIC failover)
    print("\n  Phase 2: Network Event -- Primary NIC Fails")
    print("  " + "-" * 55)
    src_ip_2 = "10.0.2.50"   # backup NIC, different subnet
    src_port_2 = 61234

    print(f"    Primary NIC (10.0.1.x) DOWN!")
    print(f"    Backup NIC active: {src_ip_2}:{src_port_2}")

    print("\n    TCP behavior:")
    print(f"      4-tuple changed: ({src_ip_1}, {src_port_1}, ...) "
          f"--> ({src_ip_2}, {src_port_2}, ...)")
    print(f"      TCP connection: DEAD -- must reconnect (1-2 RTTs)")
    print(f"      Must re-authenticate, re-subscribe to feeds")

    print("\n    QUIC behavior:")
    print(f"      Connection ID unchanged: {format_cid(initial_cid)}")
    print(f"      4-tuple changed but QUIC ignores it")

    # Path validation
    print("\n  Phase 3: QUIC Path Validation")
    print("  " + "-" * 55)
    challenge = os.urandom(8)
    print(f"    Server sends PATH_CHALLENGE:  data={challenge.hex()}")
    print(f"    Client sends PATH_RESPONSE:   data={challenge.hex()}")
    print(f"    Server validates: challenge == response? True")
    print(f"    Migration COMPLETE -- connection continues!")

    # CID rotation for privacy
    print("\n  Phase 4: CID Rotation (Linkability Prevention)")
    print("  " + "-" * 55)
    print(f"    Old CID: {format_cid(initial_cid)}")
    print(f"    New CID: {format_cid(new_cid)}")
    print(f"    An observer on the old path cannot link old/new CIDs")
    print(f"    to the same connection (prevents tracking)")

    # Packets on new path
    print("\n    Packets flowing on new path:")
    for i in range(3, 6):
        print(f"      --> PKT#{i}: CID={format_cid(new_cid)}, "
              f"src={src_ip_2}:{src_port_2}")

    # Migration timing comparison
    print("\n  Migration Latency Comparison:")
    print("  " + "-" * 55)
    rtt = 0.5  # ms
    tcp_reconnect = 2 * rtt + 5.0   # handshake + re-auth + re-subscribe
    quic_migrate = 1 * rtt           # just path validation
    print(f"    RTT: {rtt} ms")
    print(f"    TCP failover:  ~{tcp_reconnect:.1f} ms "
          f"(reconnect + auth + resubscribe)")
    print(f"    QUIC migration: ~{quic_migrate:.1f} ms "
          f"(path validation only)")
    print(f"    Savings: {tcp_reconnect - quic_migrate:.1f} ms")
    print()


# ============================================================================
# DEMO 4: QUIC Packet Format Analysis
# ============================================================================

def demo_4_packet_format():
    """Analyze QUIC packet format using struct for header construction."""
    print("=" * 65)
    print("  DEMO 4: QUIC Packet Format Analysis")
    print("=" * 65)

    # Build a QUIC Long Header (Initial packet)
    print("\n  Building a QUIC Long Header (Initial Packet):")
    print("  " + "-" * 55)

    version = 0x00000001        # QUIC v1
    dcid = os.urandom(8)       # 8-byte Destination CID
    scid = os.urandom(8)       # 8-byte Source CID

    # First byte: 1 (long form) | 1 (fixed) | 00 (Initial type) | 0000 (reserved+pkt_num_len)
    # Binary: 1100_0000 = 0xC0 for Initial type, + 0x03 for 4-byte pkt num = 0xC3
    first_byte = 0xC3

    # Build the header
    header = struct.pack("!B", first_byte)          # 1 byte: flags
    header += struct.pack("!I", version)             # 4 bytes: version
    header += struct.pack("!B", len(dcid))           # 1 byte: DCID length
    header += dcid                                    # N bytes: DCID
    header += struct.pack("!B", len(scid))           # 1 byte: SCID length
    header += scid                                    # N bytes: SCID
    # Token length (varint) + token (0 for Initial from client)
    header += struct.pack("!B", 0)                   # token length = 0
    # Payload length (varint, 2-byte encoding for simplicity)
    payload_len = 1200                                # typical Initial size
    header += struct.pack("!H", 0x4000 | payload_len) # 2-byte varint
    # Packet number (4 bytes)
    pkt_num = 0
    header += struct.pack("!I", pkt_num)

    print(f"    First byte:   0x{first_byte:02X} (binary: {first_byte:08b})")
    print(f"      Bit 7:      {(first_byte >> 7) & 1} (Header Form: Long)")
    print(f"      Bit 6:      {(first_byte >> 6) & 1} (Fixed Bit)")
    print(f"      Bits 5-4:   {(first_byte >> 4) & 0x3:02b} (Packet Type: Initial)")
    print(f"      Bits 1-0:   {first_byte & 0x3:02b} (Packet Number Length: {(first_byte & 0x3) + 1} bytes)")
    print(f"    Version:      0x{version:08X}")
    print(f"    DCID ({len(dcid)} B):  0x{dcid.hex().upper()}")
    print(f"    SCID ({len(scid)} B):  0x{scid.hex().upper()}")
    print(f"    Token Len:    0")
    print(f"    Payload Len:  {payload_len} bytes")
    print(f"    Packet Num:   {pkt_num}")
    print(f"    Total header: {len(header)} bytes")

    # Build a QUIC Short Header (1-RTT)
    print("\n  Building a QUIC Short Header (1-RTT Packet):")
    print("  " + "-" * 55)

    # First byte: 0 (short) | 1 (fixed) | 0 (spin) | 00 (reserved) | 0 (key phase) | 01 (2-byte pkt num)
    short_first = 0x41  # 0100_0001
    short_pkt_num = 42

    short_header = struct.pack("!B", short_first)
    short_header += dcid  # Only DCID in short header (no SCID!)
    short_header += struct.pack("!H", short_pkt_num)  # 2-byte packet number

    print(f"    First byte:   0x{short_first:02X} (binary: {short_first:08b})")
    print(f"      Bit 7:      {(short_first >> 7) & 1} (Header Form: Short)")
    print(f"      Bit 6:      {(short_first >> 6) & 1} (Fixed Bit)")
    print(f"      Bit 5:      {(short_first >> 5) & 1} (Spin Bit)")
    print(f"      Bit 2:      {(short_first >> 2) & 1} (Key Phase)")
    print(f"      Bits 1-0:   {short_first & 0x3:02b} (Pkt Num Len: {(short_first & 0x3) + 1} bytes)")
    print(f"    DCID ({len(dcid)} B):  0x{dcid.hex().upper()}")
    print(f"    Packet Num:   {short_pkt_num}")
    print(f"    Total header: {len(short_header)} bytes")

    # Compare header overhead
    print("\n  Header Overhead Comparison:")
    print("  " + "-" * 55)
    tcp_hdr = 20    # minimum TCP header
    tls_overhead = 5 + 8 + 16  # TLS record header + nonce + AEAD tag
    ip_hdr = 20
    udp_hdr = 8

    print(f"    TCP + TLS 1.3 per-packet overhead:")
    print(f"      IP header:      {ip_hdr} bytes")
    print(f"      TCP header:     {tcp_hdr} bytes (min)")
    print(f"      TLS record:     {tls_overhead} bytes (header + nonce + tag)")
    print(f"      Total:          {ip_hdr + tcp_hdr + tls_overhead} bytes")
    print()
    print(f"    QUIC (short header) per-packet overhead:")
    print(f"      IP header:      {ip_hdr} bytes")
    print(f"      UDP header:     {udp_hdr} bytes")
    print(f"      QUIC short hdr: {len(short_header)} bytes")
    quic_crypto = 16   # AEAD tag
    print(f"      AEAD tag:       {quic_crypto} bytes")
    quic_total = ip_hdr + udp_hdr + len(short_header) + quic_crypto
    tcp_total = ip_hdr + tcp_hdr + tls_overhead
    print(f"      Total:          {quic_total} bytes")
    print()
    diff = tcp_total - quic_total
    if diff > 0:
        print(f"    QUIC saves {diff} bytes per packet vs TCP+TLS")
    elif diff < 0:
        print(f"    QUIC adds {-diff} bytes per packet vs TCP+TLS")
    else:
        print(f"    Overhead is identical")

    # QUIC Frame construction (STREAM frame)
    print("\n  Building a QUIC STREAM Frame:")
    print("  " + "-" * 55)

    # STREAM frame type: 0x08 | FIN(0x01) | LEN(0x02) | OFF(0x04)
    frame_type = 0x0E  # STREAM with OFF and LEN bits set (0x08|0x04|0x02)
    stream_id = 4      # client-initiated bidirectional stream 1
    offset = 0
    stream_data = b"BUY AAPL 100 @ 185.50"

    frame = struct.pack("!B", frame_type)
    # Stream ID as varint (1 byte for small values)
    frame += struct.pack("!B", stream_id)
    # Offset as varint (2-byte encoding)
    frame += struct.pack("!H", 0x4000 | offset)
    # Length as varint (1 byte for small values)
    frame += struct.pack("!B", len(stream_data))
    frame += stream_data

    print(f"    Frame type:   0x{frame_type:02X} (STREAM + OFF + LEN)")
    print(f"    Stream ID:    {stream_id}")
    print(f"    Offset:       {offset}")
    print(f"    Data length:  {len(stream_data)} bytes")
    print(f"    Data:         {stream_data.decode()}")
    print(f"    Total frame:  {len(frame)} bytes")
    print(f"    Wire bytes:   {frame.hex()}")
    print()


# ============================================================================
# DEMO 5: 0-RTT Resumption Flow Visualization
# ============================================================================

def demo_5_zero_rtt_flow():
    """Visualize QUIC 0-RTT resumption with timing analysis."""
    print("=" * 65)
    print("  DEMO 5: 0-RTT Resumption Flow Visualization")
    print("=" * 65)

    rtt_ms = 0.5  # typical co-located RTT

    # Phase 1: Initial connection (1-RTT)
    print(f"\n  Configuration: RTT = {rtt_ms} ms")

    print("\n  Phase 1: Initial QUIC Handshake (first time, 1-RTT)")
    print("  " + "-" * 55)

    t = 0.0
    events_initial = []

    events_initial.append((t, "CLIENT", "Send Initial[ClientHello]"))
    t += rtt_ms / 2
    events_initial.append((t, "SERVER", "Recv Initial[ClientHello]"))
    events_initial.append((t, "SERVER", "Send Initial[ServerHello] + Handshake[EE, Cert, CertVerify, Fin]"))
    t += rtt_ms / 2
    events_initial.append((t, "CLIENT", "Recv ServerHello + Handshake"))
    events_initial.append((t, "CLIENT", "Derive 1-RTT keys"))
    events_initial.append((t, "CLIENT", "Send Handshake[Finished] + 1-RTT[App Data]"))
    t += rtt_ms / 2
    events_initial.append((t, "SERVER", "Recv Finished, connection ESTABLISHED"))
    events_initial.append((t, "SERVER", "Send NEW_SESSION_TICKET (for future 0-RTT)"))
    t += rtt_ms / 2
    events_initial.append((t, "CLIENT", "Recv NEW_SESSION_TICKET, cache PSK + transport params"))

    for ts, side, event in events_initial:
        arrow = "-->" if side == "CLIENT" else "<--"
        print(f"    t={ts:>6.2f} ms [{side:>6}] {arrow} {event}")

    first_data_time = rtt_ms  # 1 RTT
    print(f"\n    First application data at: t = {first_data_time} ms (1 RTT)")

    # Simulate PSK derivation
    session_key = os.urandom(32)
    psk = hashlib.sha256(session_key + b"resumption").digest()
    print(f"\n    Cached PSK: {psk[:16].hex()}... (256-bit)")
    print(f"    Cached transport params: max_idle_timeout=30s, "
          f"max_udp_payload=1472")

    # Phase 2: 0-RTT Resumption
    print("\n  Phase 2: 0-RTT Resumption (reconnection)")
    print("  " + "-" * 55)

    t = 0.0
    events_resume = []

    events_resume.append((t, "CLIENT", "Send Initial[ClientHello + PSK] + 0-RTT[Early Data]"))
    early_data = "SUBSCRIBE: AAPL,MSFT,GOOG quotes"
    events_resume.append((t, "CLIENT", f"  0-RTT payload: \"{early_data}\""))
    t += rtt_ms / 2
    events_resume.append((t, "SERVER", "Recv ClientHello, validate PSK"))
    events_resume.append((t, "SERVER", "Decrypt 0-RTT data with PSK-derived key"))
    events_resume.append((t, "SERVER", f"  Process early data: \"{early_data}\""))
    events_resume.append((t, "SERVER", "  Begin streaming quotes IMMEDIATELY"))
    events_resume.append((t, "SERVER", "Send Initial[ServerHello] + Handshake[Finished]"))
    t += rtt_ms / 2
    events_resume.append((t, "CLIENT", "Recv ServerHello, derive 1-RTT keys"))
    events_resume.append((t, "CLIENT", "Send Handshake[Finished]"))
    events_resume.append((t, "CLIENT", "Connection fully established with forward secrecy"))

    for ts, side, event in events_resume:
        arrow = "-->" if side == "CLIENT" else "<--"
        print(f"    t={ts:>6.2f} ms [{side:>6}] {arrow} {event}")

    print(f"\n    Early data processed at: t = {rtt_ms / 2} ms (0.5 RTT)")
    print(f"    Full handshake done at:  t = {rtt_ms} ms (1 RTT)")

    # Comparison table
    print("\n  Timing Comparison (all values in ms):")
    print("  " + "-" * 55)
    print(f"  {'Protocol':<25} {'First Data':<14} {'Full Handshake':<14}")
    print("  " + "-" * 55)
    print(f"  {'TCP+TLS 1.3 (new)':<25} {2*rtt_ms:<14.2f} {2*rtt_ms:<14.2f}")
    print(f"  {'TCP+TLS 1.3 (resume)':<25} {1*rtt_ms:<14.2f} {1*rtt_ms:<14.2f}")
    print(f"  {'QUIC (new)':<25} {1*rtt_ms:<14.2f} {1*rtt_ms:<14.2f}")
    print(f"  {'QUIC (0-RTT resume)':<25} {0.0:<14.2f} {1*rtt_ms:<14.2f}")

    # Security analysis of 0-RTT
    print("\n  0-RTT Security Properties:")
    print("  " + "-" * 55)
    properties = [
        ("Confidentiality",      "YES", "Encrypted with PSK-derived key"),
        ("Forward Secrecy",      "NO",  "PSK compromise reveals 0-RTT data"),
        ("Replay Protection",    "NO",  "Server must handle idempotency"),
        ("Source Validation",    "YES", "PSK proves prior relationship"),
    ]
    for prop, status, note in properties:
        print(f"    {prop:<24} [{status:>3}]  {note}")

    # HFT 0-RTT use cases
    print("\n  HFT 0-RTT Use Case Analysis:")
    print("  " + "-" * 55)
    use_cases = [
        ("Market data subscribe",  "SAFE",   "Idempotent, replay = no harm"),
        ("Heartbeat/ping",         "SAFE",   "Idempotent"),
        ("Order submission",       "UNSAFE", "Replay = duplicate orders!"),
        ("Cancel order",           "RISKY",  "Replay could cancel new order"),
        ("Position query",         "SAFE",   "Read-only, idempotent"),
    ]
    for action, safety, reason in use_cases:
        print(f"    {action:<26} [{safety:>6}]  {reason}")

    print()


# ============================================================================
# MAIN
# ============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 65)
    print("  DAY 42: QUIC PROTOCOL")
    print("=" * 65 + "\n")

    demo_1_handshake_rtt_comparison()
    demo_2_hol_blocking()
    demo_3_connection_migration()
    demo_4_packet_format()
    demo_5_zero_rtt_flow()

    print("=" * 65)
    print("KEY TAKEAWAYS")
    print("=" * 65)
    print("""
    1. QUIC ELIMINATES HEAD-OF-LINE BLOCKING by implementing independent
       streams at the transport layer. In HFT, this prevents a lost
       market data packet from stalling order acknowledgments -- each
       stream recovers independently without affecting others.

    2. 0-RTT RESUMPTION lets previously connected clients send data in
       their very first packet, saving 2 full RTTs vs TCP+TLS 1.3. For
       HFT disaster recovery and reconnection scenarios, this means
       market data subscriptions resume near-instantly after failover.

    3. CONNECTION MIGRATION via Connection IDs allows seamless failover
       between NICs or network paths without re-handshaking. This is
       the most compelling QUIC feature for HFT, where firms maintain
       redundant network paths and need sub-millisecond failover.

    4. QUIC's PACKET NUMBERS (strictly increasing, never reused) solve
       TCP's retransmission ambiguity problem, enabling precise RTT
       measurement and faster loss detection. The short header format
       is compact, with only 1 byte of fixed overhead plus the CID.

    5. QUIC TODAY IS NOT USED FOR DIRECT EXCHANGE CONNECTIVITY because
       exchanges offer TCP-based protocols (FIX, OUCH, ITCH) and kernel
       bypass (DPDK, ef_vi) already minimizes TCP overhead. However,
       QUIC is viable for inter-datacenter links, REST broker APIs,
       and any path where connection migration or 0-RTT matters.

    6. THE BIGGEST OBSTACLE to QUIC in HFT is that UDP traffic is often
       blocked by enterprise firewalls, and QUIC's userspace processing
       adds overhead compared to kernel-bypass TCP. As QUIC matures and
       exchanges explore modern protocols, adoption may grow.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 9000 — QUIC transport: connection IDs/migration, streams, flow
#   control, and packet-number-based loss detection this lesson covers —
#   https://www.rfc-editor.org/rfc/rfc9000
# - RFC 9114 — HTTP/3: how HTTP semantics map onto QUIC streams —
#   https://www.rfc-editor.org/rfc/rfc9114
# - Langley et al., SIGCOMM 2017 — "The QUIC Transport Protocol: Design
#   and Internet-Scale Deployment": the original design rationale —
#   https://research.google/pubs/the-quic-transport-protocol-design-and-internet-scale-deployment/
# - Cloudflare — HTTP/3: the past, present, and future: 0-RTT, connection
#   migration, and head-of-line-blocking removal, in plain terms —
#   https://blog.cloudflare.com/http3-the-past-present-and-future/
# =============================================================================
