"""
Day 50: UDP Client/Server Programming
=======================================

Topics Covered:
    1. UDP Socket Basics (SOCK_DGRAM, bind, sendto, recvfrom)
    2. sendto/recvfrom API -- Address-per-message Semantics
    3. Connected UDP Sockets -- connect() on DGRAM, send/recv, ICMP Errors
    4. ICMP Port Unreachable and Error Delivery
    5. UDP in HFT -- Market Data, Fire-and-Forget, Reliable UDP

=============================================================================
SECTION 1: UDP SOCKET BASICS
=============================================================================

UDP (User Datagram Protocol) provides connectionless, unreliable datagram
delivery.  Unlike TCP, there is no handshake, no sequence numbers, no flow
control, and no retransmission.  Each sendto() maps to exactly one IP
datagram; each recvfrom() returns exactly one complete datagram.

    Application                        Application
        |                                  |
     sendto()                          recvfrom()
        |                                  |
    +--------+                        +--------+
    |  UDP   | ------- network -----> |  UDP   |
    +--------+                        +--------+
        |                                  |
    +--------+                        +--------+
    |   IP   |                        |   IP   |
    +--------+                        +--------+

    Creating a UDP socket:

        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    Key properties:
        - No connection state -- each datagram is independent
        - Message boundaries preserved -- one send = one receive
        - No guarantees on ordering, delivery, or duplication
        - Header overhead: 8 bytes (vs TCP's 20-60 bytes)

    UDP Header (8 bytes total):

    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |          Source Port          |       Destination Port        |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
    |            Length             |           Checksum            |
    +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+

    [HFT Note] UDP's minimal overhead (8-byte header, no handshake, no
    retransmission delay) makes it ideal for market data distribution
    where latency matters more than guaranteed delivery.  Lost packets
    are detected via application-layer sequence numbers, not TCP retransmit.


=============================================================================
SECTION 2: sendto/recvfrom API
=============================================================================

The primary UDP API uses sendto() and recvfrom(), which carry the remote
address with every call:

    Sending:
        bytes_sent = sock.sendto(data, (host, port))

    Receiving:
        data, (host, port) = sock.recvfrom(buffer_size)

    +------------------------------------------------------------------+
    | Function   | Description                                         |
    +------------------------------------------------------------------+
    | sendto()   | Send datagram to specified address. No connection    |
    |            | required. Returns number of bytes sent.              |
    +------------------------------------------------------------------+
    | recvfrom() | Receive datagram and return sender's address.        |
    |            | Blocks until a datagram arrives (or timeout).        |
    |            | buffer_size limits how much data is read.            |
    +------------------------------------------------------------------+
    | sendmsg()  | Advanced: send with ancillary data (cmsg).           |
    +------------------------------------------------------------------+
    | recvmsg()  | Advanced: receive with ancillary data.               |
    +------------------------------------------------------------------+

    Buffer sizing for recvfrom():
        - If buffer_size < datagram size, the excess bytes are DISCARDED
          (truncated) -- they are lost permanently.
        - Typical safe size: 65535 (max UDP payload) or 1472 (MTU-safe).
        - In HFT: buffer to expected message size + margin.

    [HFT Note] Market data feeds define fixed or bounded message sizes.
    Allocating exact-size buffers avoids waste and reduces cache misses
    in the hot path.  Typical market data messages are 64-512 bytes.


=============================================================================
SECTION 3: CONNECTED UDP SOCKETS
=============================================================================

Calling connect() on a UDP socket does NOT establish a connection (no
handshake).  It tells the kernel:

    1. Filter incoming datagrams -- only deliver from the connected peer.
    2. Allow send()/recv() instead of sendto()/recvfrom().
    3. Deliver ICMP errors to this socket (ECONNREFUSED, etc.).

    Unconnected UDP:
        sock.sendto(data, ("10.0.1.5", 9000))   # address each time
        data, addr = sock.recvfrom(4096)          # from anyone

    Connected UDP:
        sock.connect(("10.0.1.5", 9000))          # set default peer
        sock.send(data)                            # no address needed
        data = sock.recv(4096)                     # only from peer

    +---------------------+------------------+---------------------+
    | Feature             | Unconnected      | Connected           |
    +---------------------+------------------+---------------------+
    | Send API            | sendto(data,addr)| send(data)          |
    | Recv API            | recvfrom(bufsz)  | recv(bufsz)         |
    | Source filtering    | None (any sender)| Kernel filters      |
    | ICMP error delivery | Silently ignored | Raises OSError      |
    | Peer change         | Per-datagram     | connect() again     |
    | Performance         | Route lookup/msg | Route cached        |
    +---------------------+------------------+---------------------+

    [HFT Note] Connected UDP is faster for unicast feeds because the
    kernel caches the route lookup.  For multicast market data, you
    typically use unconnected sockets bound to a multicast group.


=============================================================================
SECTION 4: ICMP PORT UNREACHABLE
=============================================================================

When a UDP datagram arrives at a host where no process is listening on
the destination port, the host generates an ICMP Port Unreachable
message (ICMP Type 3, Code 3) back to the sender.

    Sender                           Receiver
      |                                |
      |--- UDP datagram (port 9000)--->|  No process on port 9000
      |                                |
      |<-- ICMP Port Unreachable ------|  ICMP Type 3, Code 3
      |                                |

    Behavior by socket type:
        - Unconnected UDP:  ICMP error is received by the kernel but
          there is no way to associate it with the sending socket (the
          socket could have sent to many destinations).  The error is
          SILENTLY DISCARDED.
        - Connected UDP:  The kernel knows which socket sent to that
          destination.  The next send() or recv() on that socket raises:
              OSError: [Errno 111] Connection refused  (Linux)
              ConnectionRefusedError                   (Python)

    [HFT Note] When connecting to an exchange gateway, using connected
    UDP lets you detect a dead endpoint immediately via ICMP errors,
    rather than silently sending into a black hole.  This is critical
    for failover detection -- if the primary gateway is down, the ICMP
    error triggers an immediate switch to the backup.


=============================================================================
SECTION 5: HFT INTERVIEW Q&A
=============================================================================

Q1: What is the difference between sendto/recvfrom and send/recv on a
    UDP socket?
A1: sendto/recvfrom carry the remote address with each call, allowing
    a single socket to communicate with multiple peers.  send/recv
    require a prior connect() call that sets a default peer address.
    Connected UDP also enables kernel-side source filtering (only
    datagrams from the connected peer are delivered) and ICMP error
    delivery. Performance-wise, connected UDP is slightly faster because
    the kernel caches the routing decision rather than looking it up on
    every sendto().

Q2: What happens when you send a UDP datagram to a closed port?
A2: The receiving host's kernel generates an ICMP Port Unreachable
    message (Type 3, Code 3) back to the sender.  On the sender side,
    if the UDP socket is connected, the next send() or recv() call
    raises an error (ECONNREFUSED / ConnectionRefusedError).  If the
    socket is unconnected, the ICMP error is silently discarded because
    the kernel cannot determine which socket to deliver it to.  Note
    that firewalls often block ICMP, so you cannot rely on this for
    reachability detection in production.

Q3: Why does connected UDP receive ICMP errors but unconnected UDP
    does not?
A3: An unconnected UDP socket can send to many different destinations
    via sendto().  When an ICMP error arrives, the kernel sees the
    original destination address in the ICMP payload but has no way to
    know which socket sent to that address (multiple sockets may have).
    A connected UDP socket has a single associated peer, so the kernel
    can unambiguously match the ICMP error to the socket.  Linux does
    offer IP_RECVERR to get ICMP errors on unconnected sockets, but
    that is non-portable.

Q4: What is the maximum UDP datagram size and what are the implications?
A4: The UDP Length field is 16 bits, so the maximum UDP datagram
    (header + payload) is 65535 bytes.  Subtracting the 8-byte UDP
    header gives a max payload of 65527 bytes.  However, any datagram
    larger than the path MTU (typically 1500 bytes Ethernet -> 1472
    bytes UDP payload after IP+UDP headers) will be fragmented at the
    IP layer.  IP fragmentation is very bad for HFT: losing a single
    fragment forces retransmission of the entire datagram, and
    reassembly adds latency.  HFT systems keep UDP messages below
    MTU to avoid fragmentation entirely.

Q5: Why do HFT market data feeds use UDP multicast instead of TCP?
A5: Three reasons: (1) Fan-out efficiency -- one multicast packet
    serves hundreds of subscribers without the source maintaining per-
    subscriber TCP connections.  (2) Latency -- no handshake, no
    retransmission delays, no head-of-line blocking.  A slow subscriber
    does not stall others.  (3) Fairness -- all subscribers receive
    the same packet at effectively the same time (within switch
    replication latency).  TCP would require separate streams and could
    deliver data to different subscribers at different times.

Q6: How would you detect packet loss on a UDP market data feed?
A6: Application-layer sequence numbers.  Each published message carries
    a monotonically increasing sequence number.  The subscriber tracks
    the expected next sequence number.  A gap indicates packet loss.
    Recovery options: (1) Request retransmission via a separate TCP
    channel (retransmission server).  (2) Wait for a periodic snapshot
    to resync state.  (3) Request the gap range from an A/B redundant
    feed.  Modern exchanges (e.g., CME MDP 3.0, NASDAQ ITCH) all use
    this pattern.
"""

import socket
import struct
import time
import threading
import os


# =============================================================================
# DEMO 1: UDP Socket Basics -- sendto/recvfrom on Loopback
# =============================================================================

def demo_udp_socket_basics():
    """Create a UDP server and client on loopback, exchange datagrams."""
    print("=" * 70)
    print("DEMO 1: UDP Socket Basics -- sendto/recvfrom")
    print("=" * 70)

    server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server.bind(("127.0.0.1", 0))
    server_addr = server.getsockname()
    server.settimeout(2.0)

    client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    client.settimeout(2.0)

    print(f"\n  Server bound to {server_addr}")
    print(f"  Socket type: {server.type} (SOCK_DGRAM = {socket.SOCK_DGRAM})")
    print(f"  Protocol:    UDP (no connection state)")

    # Send three datagrams
    messages = [b"AAPL 150.25 100", b"GOOG 2800.50 50", b"MSFT 310.00 200"]
    print(f"\n  Sending {len(messages)} datagrams to server...")
    for msg in messages:
        sent = client.sendto(msg, server_addr)
        print(f"    sendto({msg!r}) -> {sent} bytes sent")

    print(f"\n  Receiving datagrams on server...")
    for _ in range(len(messages)):
        data, addr = server.recvfrom(4096)
        print(f"    recvfrom() -> {data!r} from {addr}")

    server.close()
    client.close()
    print(f"\n  [Key] Each sendto() = one datagram, each recvfrom() = one datagram")
    print(f"  [Key] No connection setup or teardown required")
    print()


# =============================================================================
# DEMO 2: Connected vs Unconnected UDP
# =============================================================================

def demo_connected_vs_unconnected():
    """Show the difference between connected and unconnected UDP."""
    print("=" * 70)
    print("DEMO 2: Connected vs Unconnected UDP Sockets")
    print("=" * 70)

    server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server.bind(("127.0.0.1", 0))
    server_addr = server.getsockname()
    server.settimeout(2.0)

    # --- Unconnected: sendto/recvfrom ---
    print("\n  --- Unconnected UDP ---")
    unconnected = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    unconnected.settimeout(2.0)
    try:
        peer = unconnected.getpeername()
    except socket.error as e:
        print(f"  getpeername() -> error: {e} (no peer set)")

    unconnected.sendto(b"hello-unconnected", server_addr)
    data, addr = server.recvfrom(4096)
    print(f"  sendto({server_addr}) -> server received: {data!r} from {addr}")

    # --- Connected: connect + send/recv ---
    print("\n  --- Connected UDP ---")
    connected = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    connected.settimeout(2.0)
    connected.connect(server_addr)
    peer = connected.getpeername()
    print(f"  connect({server_addr}) -> getpeername() = {peer}")

    connected.send(b"hello-connected")
    data, addr = server.recvfrom(4096)
    print(f"  send() -> server received: {data!r} from {addr}")

    # Connected socket filters source
    print(f"\n  --- Source Filtering ---")
    other = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    other.bind(("127.0.0.1", 0))
    other_addr = other.getsockname()
    print(f"  Connected socket only receives from {server_addr}")
    print(f"  Datagrams from {other_addr} would be filtered by kernel")

    unconnected.close()
    connected.close()
    server.close()
    other.close()
    print()


# =============================================================================
# DEMO 3: UDP Message Boundaries
# =============================================================================

def demo_udp_message_boundaries():
    """Show that UDP preserves message boundaries (unlike TCP streams)."""
    print("=" * 70)
    print("DEMO 3: UDP Message Boundaries")
    print("=" * 70)

    server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server.bind(("127.0.0.1", 0))
    server_addr = server.getsockname()
    server.settimeout(2.0)

    client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    client.settimeout(2.0)

    # Send three separate messages rapidly
    msgs = [b"MSG_ONE", b"MSG_TWO", b"MSG_THREE"]
    print(f"\n  Sending {len(msgs)} separate datagrams rapidly...")
    for m in msgs:
        client.sendto(m, server_addr)
        print(f"    Sent: {m!r} ({len(m)} bytes)")

    print(f"\n  Receiving -- each recv gets exactly one message:")
    for i in range(len(msgs)):
        data, addr = server.recvfrom(4096)
        print(f"    Recv {i+1}: {data!r} ({len(data)} bytes)")

    # Contrast with what TCP would do
    print(f"\n  --- TCP vs UDP Comparison ---")
    print(f"  +{'='*60}+")
    print(f"  | {'Property':<28} | {'TCP':<13} | {'UDP':<13} |")
    print(f"  +{'-'*60}+")
    print(f"  | {'Message boundaries':<28} | {'No (stream)':<13} | {'Yes':<13} |")
    print(f"  | {'3 sends of 7 bytes':<28} | {'1 recv of 21':<13} | {'3 recv of 7':<13} |")
    print(f"  | {'Partial reads possible':<28} | {'Yes':<13} | {'No':<13} |")
    print(f"  | {'Empty datagrams':<28} | {'N/A':<13} | {'Allowed':<13} |")
    print(f"  +{'='*60}+")

    server.close()
    client.close()
    print()


# =============================================================================
# DEMO 4: UDP Buffer Sizing and Truncation
# =============================================================================

def demo_udp_buffer_sizing():
    """Demonstrate buffer size effects and truncation behavior."""
    print("=" * 70)
    print("DEMO 4: UDP Buffer Sizing and Truncation")
    print("=" * 70)

    server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server.bind(("127.0.0.1", 0))
    server_addr = server.getsockname()
    server.settimeout(2.0)

    client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    client.settimeout(2.0)

    # Send a message and receive with different buffer sizes
    full_msg = b"MARKET_DATA:AAPL,150.25,100,BID"
    client.sendto(full_msg, server_addr)

    print(f"\n  Sent: {full_msg!r} ({len(full_msg)} bytes)")
    print(f"\n  Receiving with buffer = {len(full_msg)} (exact size):")
    data, _ = server.recvfrom(len(full_msg))
    print(f"    Received: {data!r} ({len(data)} bytes) -- complete")

    # Demonstrate truncation with small buffer
    client.sendto(full_msg, server_addr)
    small_buf = 10
    print(f"\n  Receiving with buffer = {small_buf} (too small):")
    data, _ = server.recvfrom(small_buf)
    print(f"    Received: {data!r} ({len(data)} bytes) -- TRUNCATED")
    print(f"    Lost {len(full_msg) - small_buf} bytes permanently!")

    # Size recommendations
    print(f"\n  --- Buffer Size Guidelines ---")
    print(f"  +{'='*55}+")
    print(f"  | {'Use Case':<25} | {'Recommended Buffer':<25} |")
    print(f"  +{'-'*55}+")
    print(f"  | {'General UDP':<25} | {'65535 (max UDP payload)':<25} |")
    print(f"  | {'MTU-safe datagrams':<25} | {'1472 bytes':<25} |")
    print(f"  | {'HFT market data':<25} | {'Message size + margin':<25} |")
    print(f"  | {'DNS':<25} | {'512 or 4096 (EDNS)':<25} |")
    print(f"  +{'='*55}+")

    # Max datagram size calculation
    print(f"\n  --- Maximum UDP Datagram Size ---")
    print(f"    UDP Length field:   16 bits -> max {2**16 - 1} bytes total")
    print(f"    UDP header:         8 bytes")
    print(f"    Max UDP payload:    {2**16 - 1 - 8} bytes")
    print(f"    IP header:          20 bytes (no options)")
    print(f"    Ethernet MTU:       1500 bytes")
    print(f"    MTU-safe payload:   {1500 - 20 - 8} bytes (no fragmentation)")

    server.close()
    client.close()
    print()


# =============================================================================
# DEMO 5: Simulated UDP Market Data with Sequence Numbers
# =============================================================================

def demo_udp_market_data_sim():
    """Simulate a market data publisher/subscriber with gap detection."""
    print("=" * 70)
    print("DEMO 5: UDP Market Data Simulation with Gap Detection")
    print("=" * 70)

    server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server.bind(("127.0.0.1", 0))
    server_addr = server.getsockname()
    server.settimeout(2.0)

    publisher = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    # Market data format: seq_num (4 bytes) + symbol (8 bytes) + price (8 bytes)
    def pack_market_data(seq, symbol, price, qty):
        return struct.pack("!I8sd I", seq, symbol.ljust(8).encode(),
                           price, qty)

    def unpack_market_data(data):
        seq, symbol, price, qty = struct.unpack("!I8sd I", data)
        return seq, symbol.decode().strip(), price, qty

    # Publish 10 messages, "lose" messages 4 and 7
    lost_seqs = {4, 7}
    published = []
    updates = [
        ("AAPL", 150.25, 100), ("AAPL", 150.30, 200), ("GOOG", 2800.50, 50),
        ("AAPL", 150.35, 150), ("MSFT", 310.00, 300), ("GOOG", 2801.00, 75),
        ("AAPL", 150.20, 250), ("MSFT", 310.50, 100), ("AAPL", 150.40, 175),
        ("GOOG", 2799.75, 125),
    ]

    print(f"\n  --- Publishing {len(updates)} market data messages ---")
    for i, (sym, price, qty) in enumerate(updates, 1):
        pkt = pack_market_data(i, sym, price, qty)
        if i not in lost_seqs:
            publisher.sendto(pkt, server_addr)
            status = "delivered"
        else:
            status = "LOST"
        published.append(i)
        print(f"    Seq={i:2d}  {sym:4s}  {price:8.2f} x {qty:3d}  [{status}]")

    # Subscriber with gap detection
    print(f"\n  --- Subscriber receiving with gap detection ---")
    expected_seq = 1
    gaps = []
    received = 0

    for _ in range(len(updates) - len(lost_seqs)):
        try:
            data, addr = server.recvfrom(4096)
            seq, sym, price, qty = unpack_market_data(data)
            received += 1

            if seq > expected_seq:
                gap_range = list(range(expected_seq, seq))
                gaps.extend(gap_range)
                print(f"    Seq={seq:2d}  {sym:4s}  {price:8.2f} x {qty:3d}  "
                      f"*** GAP DETECTED: missing {gap_range}")
            else:
                print(f"    Seq={seq:2d}  {sym:4s}  {price:8.2f} x {qty:3d}")
            expected_seq = seq + 1
        except socket.timeout:
            break

    print(f"\n  --- Statistics ---")
    print(f"    Published:    {len(updates)} messages")
    print(f"    Received:     {received} messages")
    print(f"    Lost:         {len(lost_seqs)} messages (seqs: {lost_seqs})")
    print(f"    Gaps found:   {gaps if gaps else 'none'}")
    print(f"\n  [HFT Note] Real feed handlers request retransmission for gaps")
    print(f"  via a separate TCP recovery channel or wait for next snapshot.")

    publisher.close()
    server.close()
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("  DAY 50: UDP CLIENT/SERVER PROGRAMMING")
    print("=" * 70 + "\n")

    demo_udp_socket_basics()
    demo_connected_vs_unconnected()
    demo_udp_message_boundaries()
    demo_udp_buffer_sizing()
    demo_udp_market_data_sim()

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. UDP sockets (SOCK_DGRAM) provide connectionless datagram delivery.
       sendto/recvfrom carry the remote address with each call.  Each
       sendto() maps to exactly one datagram; message boundaries are
       preserved (unlike TCP's byte stream).

    2. Connected UDP (connect on DGRAM socket) sets a default peer,
       enables send/recv, kernel-side source filtering, and ICMP error
       delivery.  It does NOT establish a connection -- no handshake.

    3. ICMP Port Unreachable (Type 3, Code 3) is sent when a datagram
       arrives at a port with no listener.  Only connected UDP sockets
       receive this error (as ECONNREFUSED); unconnected sockets
       silently discard it.

    4. UDP buffer sizing matters: if recvfrom() buffer is smaller than
       the datagram, excess bytes are permanently lost (truncated).
       Keep datagrams under MTU (1472 bytes) to avoid IP fragmentation.

    5. HFT market data feeds use UDP multicast for fan-out efficiency,
       low latency, and subscriber fairness.  Application-layer
       sequence numbers detect gaps; recovery uses TCP retransmission
       channels or periodic snapshots.

    6. Connected UDP is preferred for unicast HFT connections (e.g.,
       order entry) because it caches routing, filters source addresses,
       and delivers ICMP errors for fast failover detection.
    """)


# =============================================================================
# FURTHER READING
# =============================================================================
# - Beej's Guide, "Datagram Sockets" — sendto/recvfrom and the
#   connectionless one-send-one-recv model —
#   https://beej.us/guide/bgnet/html/#datagram
# - udp(7) — Linux man page: UDP socket semantics, connected UDP,
#   and ICMP error delivery (ECONNREFUSED) —
#   https://man7.org/linux/man-pages/man7/udp.7.html
# - RFC 768 — User Datagram Protocol, the original 3-page spec —
#   https://www.rfc-editor.org/rfc/rfc768
# =============================================================================
