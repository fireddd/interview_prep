"""
================================================================================
DAY 31 - TCP SOCKET TUNING: SO_SNDBUF, SO_RCVBUF, TCP_CORK, TCP_QUICKACK
================================================================================

Phase 4: TCP Deep Dive | Socket Options and Sysctl Parameters for Performance

================================================================================
SECTION 1: SOCKET BUFFER FUNDAMENTALS
================================================================================

Every TCP socket has two kernel-managed buffers:

    Application                         Network
    (userspace)                         (wire)
        |                                 |
        |   write()/send()                |
        +---> [ SO_SNDBUF (send buffer) ] ---> TCP segments out --->
        |                                 |
        |   read()/recv()                 |
        +<--- [ SO_RCVBUF (recv buffer) ] <--- TCP segments in  <---
        |                                 |

    Send Buffer (SO_SNDBUF):
    +-------+-------+-------+-------+-------+
    | sent  | sent  | unsent| unsent| free  |
    | ACKed | unACK | data  | data  | space |
    +-------+-------+-------+-------+-------+
    ^                                       ^
    |<-- can be freed -->|<--- app wrote -->||<-- app can write -->|

    Receive Buffer (SO_RCVBUF):
    +-------+-------+-------+-------+-------+
    | read  | unread| unread| OOO   | free  |
    | by app| data  | data  | data  | space |
    +-------+-------+-------+-------+-------+
    ^                                       ^
    |<- freed ->|<-- app can read -->|      |<-- kernel fills --->|

KEY INSIGHT: The kernel DOUBLES the buffer size you request via setsockopt().
The extra space is for kernel bookkeeping (sk_buff overhead, metadata).

    setsockopt(SO_SNDBUF, 65536)
         |
         v
    Actual kernel allocation: 131072 bytes (2x)
    Usable payload space:     ~65536 bytes

================================================================================
SECTION 2: TCP AUTO-TUNING (Linux tcp_wmem / tcp_rmem)
================================================================================

Linux dynamically adjusts buffer sizes via sysctl parameters:

    net.ipv4.tcp_rmem = min  default  max
                        4096  131072  6291456

    net.ipv4.tcp_wmem = min  default  max
                        4096  16384   4194304

    Auto-tuning behavior:
    +-------------------------------------------------------------------+
    |                                                                   |
    |  min ----+---- default ----+---- max                              |
    |          |                 |                                      |
    |  Emergency    Normal       Upper bound                            |
    |  minimum      starting     (kernel won't exceed                   |
    |  (memory      size for     this even under                        |
    |  pressure)    new sockets  memory pressure)                       |
    |                                                                   |
    +-------------------------------------------------------------------+

    IMPORTANT: Calling setsockopt(SO_SNDBUF) or setsockopt(SO_RCVBUF)
    DISABLES auto-tuning for that socket. The kernel will NOT dynamically
    grow the buffer. This is a common pitfall -- sometimes it is better
    to let auto-tuning work and just raise the max.

    Global hard limits (cap what setsockopt can set):
        net.core.rmem_max = 16777216   (16 MB)
        net.core.wmem_max = 16777216   (16 MB)

    If you setsockopt(SO_RCVBUF, 32MB) but rmem_max is 16MB,
    the kernel silently clamps to 16MB (then doubles to 32MB internal).

================================================================================
SECTION 3: BANDWIDTH-DELAY PRODUCT (BDP) AND BUFFER SIZING
================================================================================

The BDP tells you how much data can be "in flight" on the network:

    BDP = Bandwidth (bytes/sec) * RTT (seconds)

    Example: 10 Gbps link, 0.5 ms RTT (typical intra-datacenter):
    BDP = (10 * 10^9 / 8) * 0.0005 = 625,000 bytes = ~610 KB

    Example: 10 Gbps link, 50 ms RTT (cross-country):
    BDP = (10 * 10^9 / 8) * 0.050 = 62,500,000 bytes = ~60 MB

    For full throughput, buffer >= BDP:

    Sender                               Receiver
    +--------+                           +--------+
    | SNDBUF |=====[  BDP in flight ]=====| RCVBUF |
    +--------+                           +--------+
    |<-- must hold at least BDP -------->|

    HFT RELEVANCE: Intra-datacenter HFT (sub-ms RTT) needs smaller buffers
    than you might think. A 10G link at 100us RTT => BDP = ~122 KB.
    Over-sizing wastes memory and increases latency for queued data.

================================================================================
SECTION 4: TCP_CORK -- BATCHING SMALL WRITES
================================================================================

TCP_CORK prevents sending partial segments. Data accumulates until:
  (a) A full MSS-sized segment is ready, OR
  (b) TCP_CORK is cleared (uncorked), OR
  (c) 200ms timeout fires

    Without TCP_CORK (Nagle may still coalesce, but not guaranteed):

    write("H")  --> [H]              --> 1-byte segment
    write("e")  --> [e]              --> 1-byte segment
    write("l")  --> [l]              --> 1-byte segment
    write("lo") --> [lo]             --> 2-byte segment
                    4 segments total!

    With TCP_CORK:

    cork()
    write("H")  --> [H_______]       --> buffered
    write("e")  --> [He______]       --> buffered
    write("l")  --> [Hel_____]       --> buffered
    write("lo") --> [Hello___]       --> buffered
    uncork()     --> [Hello]          --> 1 segment!

    TCP_CORK vs TCP_NODELAY:
    +-------------+---------------------------+-----------------------------+
    | Option      | Behavior                  | Use Case                    |
    +-------------+---------------------------+-----------------------------+
    | TCP_NODELAY | Disable Nagle algorithm,  | Low-latency: send every     |
    |             | send immediately          | write ASAP (HFT orders)     |
    +-------------+---------------------------+-----------------------------+
    | TCP_CORK    | Hold all data until full  | Batching: combine multiple  |
    |             | segment or uncork         | writes (HTTP response hdrs) |
    +-------------+---------------------------+-----------------------------+
    | Both OFF    | Nagle active: coalesce    | Default TCP behavior        |
    |             | small writes if unACKed   |                             |
    +-------------+---------------------------+-----------------------------+

    HFT RELEVANCE: TCP_CORK is used when constructing multi-part messages
    (e.g., FIX header + body) to avoid sending partial messages. Cork before
    writing header, write body, uncork to flush as a single segment.
    For order entry, TCP_NODELAY is generally preferred.

================================================================================
SECTION 5: TCP_QUICKACK -- DEFEATING DELAYED ACK
================================================================================

By default, TCP uses "delayed ACKs" -- the receiver waits up to 40ms
(Linux default) before sending an ACK, hoping to piggyback it on data:

    Without TCP_QUICKACK (delayed ACK):

    Sender                        Receiver
      |   data segment #1          |
      |--------------------------->|
      |                            | (wait up to 40ms...)
      |                            | (or until 2nd segment)
      |          ACK               |
      |<---------------------------|
      |                            |
      Total: up to 40ms ACK delay

    With TCP_QUICKACK:

    Sender                        Receiver
      |   data segment #1          |
      |--------------------------->|
      |          ACK               |
      |<---------------------------|  <-- immediate ACK!
      |                            |
      Total: ~0 ACK delay

    IMPORTANT: TCP_QUICKACK is NOT a persistent flag! The kernel may
    re-enable delayed ACKs after processing. You must set it repeatedly
    (e.g., after each recv()) if you want to keep it active.

    HFT RELEVANCE: Delayed ACKs are devastating for latency-sensitive
    trading. A 40ms delay on an ACK can mean the sender's congestion
    window stalls. Always set TCP_QUICKACK on market data feeds and
    order channels. Some HFT firms set it after every recv() call.

================================================================================
SECTION 6: KEY SYSCTL PARAMETERS REFERENCE
================================================================================

    Parameter                        Default     HFT Recommended
    ---------------------------------------------------------------
    net.ipv4.tcp_rmem               4096 131072  4096 1048576
                                    6291456      16777216
    net.ipv4.tcp_wmem               4096 16384   4096 1048576
                                    4194304      16777216
    net.core.rmem_max               212992       16777216
    net.core.wmem_max               212992       16777216
    net.ipv4.tcp_window_scaling     1 (on)       1 (on)
    net.ipv4.tcp_timestamps         1 (on)       0 (off) *
    net.ipv4.tcp_sack               1 (on)       0 (off) *
    net.ipv4.tcp_tw_reuse           0 (off)      1 (on)
    net.ipv4.tcp_fin_timeout        60           5-10
    net.ipv4.tcp_slow_start_after   1 (on)       0 (off)
    _idle

    * tcp_timestamps: Adds 12 bytes per segment. HFT disables to save
      header space and processing. Risk: PAWS protection lost.
    * tcp_sack: Selective ACK adds overhead. In ultra-low-loss datacenter
      networks, SACK is rarely triggered so the overhead isn't justified.

    tcp_tw_reuse: Allows reusing TIME_WAIT sockets for new outgoing
    connections. Critical for HFT systems that rapidly open/close
    connections to exchanges.

    tcp_fin_timeout: How long to remain in FIN_WAIT_2. Default 60s is
    far too long for HFT -- wastes socket resources.

================================================================================
SECTION 7: INTERVIEW QUESTIONS AND ANSWERS
================================================================================

Q1: Why does the kernel double the SO_SNDBUF/SO_RCVBUF value you set?
A1: The kernel allocates extra space beyond the requested payload buffer for
    internal bookkeeping: sk_buff structures, packet headers, alignment
    padding, and metadata. The doubling ensures that the usable payload
    space approximately matches what was requested. You can verify with
    getsockopt() -- it returns the doubled value. This is Linux-specific;
    other OSes may handle overhead differently.

Q2: When should you manually set buffer sizes vs. let auto-tuning work?
A2: Let auto-tuning work for most cases -- just raise net.core.rmem_max
    and tcp_rmem max. Manual setsockopt() disables auto-tuning for that
    socket, which can hurt if you guess wrong. Manually set buffers only
    when you know the exact BDP and want deterministic behavior, such as
    in HFT market data connections where you have measured the RTT and
    bandwidth and want predictable memory usage.

Q3: TCP_NODELAY vs TCP_CORK -- can you use both?
A3: Yes. On Linux, TCP_CORK takes precedence. While corked, even with
    TCP_NODELAY set, data is held. When you uncork, TCP_NODELAY ensures
    the accumulated data flushes immediately without Nagle interfering.
    Pattern: set TCP_NODELAY permanently, then cork/uncork around
    multi-write message construction. This gives you: immediate sends
    normally + batched sends when composing multi-part messages.

Q4: Why is TCP_QUICKACK not persistent, and how do HFT systems handle it?
A4: The kernel treats TCP_QUICKACK as a hint for the "next ACK" and may
    re-enable delayed ACKs afterward as part of its congestion control
    heuristics. HFT systems handle this by re-setting TCP_QUICKACK after
    every recv() call. Some use a wrapper function:
        def hft_recv(sock, bufsize):
            data = sock.recv(bufsize)
            sock.setsockopt(SOL_TCP, TCP_QUICKACK, 1)
            return data

Q5: What is the BDP and why does it matter for buffer sizing?
A5: BDP (Bandwidth-Delay Product) = bandwidth * RTT. It represents the
    maximum amount of unacknowledged data that can be in transit. If your
    socket buffer is smaller than the BDP, the sender must stop and wait
    for ACKs before the pipe is full, leaving bandwidth unused. For HFT
    intra-datacenter links (~100us RTT), BDP is small (tens of KB on
    10G links), so moderate buffer sizes suffice. Cross-datacenter links
    need much larger buffers.

Q6: Why do some HFT firms disable TCP timestamps?
A6: TCP timestamps add 12 bytes to every TCP header (10 bytes for the
    option plus 2 bytes of padding). In HFT, every byte matters for
    serialization latency on the wire. Disabling saves ~12 bytes per
    segment. The risk is losing PAWS (Protection Against Wrapped
    Sequence numbers), which matters mainly on very long-lived, very
    high-bandwidth connections. In datacenter environments with short
    connections and moderate sequence number churn, this risk is minimal.

Q7: What happens if you set SO_RCVBUF too small for incoming data rate?
A7: The receive buffer fills up, the receiver advertises a zero window,
    and the sender enters "zero window probing" mode -- it stops sending
    and periodically probes with 1-byte segments. This creates massive
    latency spikes. For market data feeds, this means missed ticks and
    stale quotes. The fix: size buffers to handle burst traffic, not
    just average throughput.

================================================================================
"""

import socket
import struct
import sys
import os
import time


# ---------------------------------------------------------------------------
# Demo 1: Socket Buffer Size Configuration and Verification
# ---------------------------------------------------------------------------

def demo_buffer_sizing():
    """Demonstrate SO_SNDBUF/SO_RCVBUF sizing and kernel doubling."""
    print("=" * 72)
    print("DEMO 1: Socket Buffer Size Configuration and Verification")
    print("=" * 72)

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    # Read default buffer sizes
    default_sndbuf = sock.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
    default_rcvbuf = sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
    print(f"\n[Default Buffer Sizes]")
    print(f"  SO_SNDBUF: {default_sndbuf:>10,} bytes ({default_sndbuf / 1024:.1f} KB)")
    print(f"  SO_RCVBUF: {default_rcvbuf:>10,} bytes ({default_rcvbuf / 1024:.1f} KB)")

    # Set custom buffer sizes and observe kernel doubling
    requested_sizes = [8192, 65536, 262144, 1048576]
    print(f"\n[Kernel Doubling Demonstration]")
    print(f"  {'Requested':>12}  {'Actual (getsockopt)':>20}  {'Ratio':>6}")
    print(f"  {'-'*12}  {'-'*20}  {'-'*6}")

    for req_size in requested_sizes:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, req_size)
        actual = sock.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
        ratio = actual / req_size
        print(f"  {req_size:>10,}    {actual:>18,}    {ratio:.1f}x")

    # Show the clamping behavior with rmem_max/wmem_max
    print(f"\n[Buffer Size Clamping]")
    print(f"  The kernel caps setsockopt values at net.core.rmem_max / wmem_max.")
    print(f"  Attempting to set very large buffer (128 MB)...")
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 128 * 1024 * 1024)
    actual_large = sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
    print(f"  Requested: {128 * 1024 * 1024:>12,} bytes (128 MB)")
    print(f"  Actual:    {actual_large:>12,} bytes ({actual_large / 1024 / 1024:.1f} MB)")
    print(f"  --> Clamped to 2 * net.core.rmem_max")

    # HFT-relevant: show memory cost of many sockets with large buffers
    print(f"\n[HFT Consideration: Memory Budget]")
    num_connections = 500  # typical: exchange feeds + order channels
    buf_per_sock = 2 * 1024 * 1024  # 2 MB per direction
    total_mem = num_connections * buf_per_sock * 2  # send + recv
    print(f"  Connections:      {num_connections}")
    print(f"  Buffer/direction: {buf_per_sock / 1024 / 1024:.0f} MB")
    print(f"  Total TCP memory: {total_mem / 1024 / 1024:.0f} MB "
          f"({total_mem / 1024 / 1024 / 1024:.1f} GB)")
    print(f"  --> Budget socket buffers carefully in production!")

    sock.close()
    print(f"\n[*] Demo 1 complete.\n")


# ---------------------------------------------------------------------------
# Demo 2: TCP_CORK Batching Demonstration
# ---------------------------------------------------------------------------

def demo_tcp_cork():
    """Simulate TCP_CORK batching behavior with message construction."""
    print("=" * 72)
    print("DEMO 2: TCP_CORK Batching Demonstration")
    print("=" * 72)

    # We simulate the cork/uncork pattern since we can't send on the wire
    # without a peer. This shows the programming pattern and segment math.

    MSS = 1460  # typical MSS for Ethernet (1500 MTU - 20 IP - 20 TCP)

    class CorkSimulator:
        """Simulates TCP_CORK buffering behavior."""
        def __init__(self, mss):
            self.mss = mss
            self.corked = False
            self.buffer = b""
            self.segments_sent = []

        def cork(self):
            self.corked = True

        def uncork(self):
            """Flush all buffered data as segments."""
            if self.buffer:
                while len(self.buffer) > 0:
                    segment = self.buffer[:self.mss]
                    self.buffer = self.buffer[self.mss:]
                    self.segments_sent.append(segment)
            self.corked = False

        def write(self, data):
            if self.corked:
                self.buffer += data
                # If buffer exceeds MSS, send full segments
                while len(self.buffer) >= self.mss:
                    segment = self.buffer[:self.mss]
                    self.buffer = self.buffer[self.mss:]
                    self.segments_sent.append(segment)
            else:
                # Without cork, each write is its own segment
                self.segments_sent.append(data)

    # Scenario 1: Without cork -- multiple small writes = multiple segments
    print(f"\n[Scenario 1: Without TCP_CORK]")
    sim_nocork = CorkSimulator(MSS)
    parts = [b"FIX-HEADER:", b"8=FIX.4.4|", b"35=D|", b"49=SENDER|",
             b"56=TARGET|", b"BODY-DATA-HERE"]
    for part in parts:
        sim_nocork.write(part)
    total_bytes = sum(len(p) for p in parts)
    print(f"  Wrote {len(parts)} times, total {total_bytes} bytes")
    print(f"  Segments sent: {len(sim_nocork.segments_sent)}")
    for i, seg in enumerate(sim_nocork.segments_sent):
        print(f"    Segment {i+1}: {len(seg):>4} bytes  [{seg[:40]}...]")

    # Scenario 2: With cork -- all writes batched into minimum segments
    print(f"\n[Scenario 2: With TCP_CORK]")
    sim_cork = CorkSimulator(MSS)
    sim_cork.cork()
    for part in parts:
        sim_cork.write(part)
    sim_cork.uncork()
    print(f"  Wrote {len(parts)} times, total {total_bytes} bytes")
    print(f"  Segments sent: {len(sim_cork.segments_sent)}")
    for i, seg in enumerate(sim_cork.segments_sent):
        print(f"    Segment {i+1}: {len(seg):>4} bytes  [batched]")

    # Show actual setsockopt code pattern
    print(f"\n[TCP_CORK Code Pattern (Linux)]")
    print(f"  import socket")
    print(f"  TCP_CORK = 3  # Linux-specific option number")
    print(f"  ")
    print(f"  # Before multi-part write:")
    print(f"  sock.setsockopt(socket.IPPROTO_TCP, TCP_CORK, 1)")
    print(f"  sock.send(header)")
    print(f"  sock.send(body)")
    print(f"  sock.send(trailer)")
    print(f"  # Flush everything as one batch:")
    print(f"  sock.setsockopt(socket.IPPROTO_TCP, TCP_CORK, 0)")

    # Demonstrate the cork + nodelay pattern for HFT
    # HFT: TCP_NODELAY is always on; use TCP_CORK for multi-part messages
    print(f"\n[HFT Pattern: TCP_NODELAY + TCP_CORK]")
    print(f"  # At socket creation:")
    print(f"  sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)")
    print(f"  ")
    print(f"  # For single-write messages (order entry):")
    print(f"  sock.send(order_msg)  # sent immediately (NODELAY)")
    print(f"  ")
    print(f"  # For multi-part messages (FIX with header+body):")
    print(f"  sock.setsockopt(socket.IPPROTO_TCP, TCP_CORK, 1)  # hold")
    print(f"  sock.send(fix_header)")
    print(f"  sock.send(fix_body)")
    print(f"  sock.setsockopt(socket.IPPROTO_TCP, TCP_CORK, 0)  # flush")

    print(f"\n[*] Demo 2 complete.\n")


# ---------------------------------------------------------------------------
# Demo 3: Sysctl Parameter Reference with HFT Values
# ---------------------------------------------------------------------------

def demo_sysctl_reference():
    """Display and explain key sysctl parameters for TCP tuning."""
    print("=" * 72)
    print("DEMO 3: Sysctl Parameter Reference (HFT Recommended Values)")
    print("=" * 72)

    # Define sysctl parameters with default and HFT values
    params = [
        {
            "name": "net.ipv4.tcp_rmem",
            "default": "4096 131072 6291456",
            "hft": "4096 1048576 16777216",
            "desc": "Per-socket receive buffer: min default max (bytes)",
            "note": "Raise max for high-throughput market data feeds",
        },
        {
            "name": "net.ipv4.tcp_wmem",
            "default": "4096 16384 4194304",
            "hft": "4096 1048576 16777216",
            "desc": "Per-socket send buffer: min default max (bytes)",
            "note": "Raise max for burst order submission",
        },
        {
            "name": "net.core.rmem_max",
            "default": "212992",
            "hft": "16777216",
            "desc": "Hard upper limit for SO_RCVBUF via setsockopt",
            "note": "Must be >= tcp_rmem max for setsockopt to work",
        },
        {
            "name": "net.core.wmem_max",
            "default": "212992",
            "hft": "16777216",
            "desc": "Hard upper limit for SO_SNDBUF via setsockopt",
            "note": "Must be >= tcp_wmem max for setsockopt to work",
        },
        {
            "name": "net.ipv4.tcp_window_scaling",
            "default": "1 (enabled)",
            "hft": "1 (enabled)",
            "desc": "Allow windows > 64KB (RFC 1323)",
            "note": "Required for buffers > 64KB; always keep on",
        },
        {
            "name": "net.ipv4.tcp_timestamps",
            "default": "1 (enabled)",
            "hft": "0 (disabled)",
            "desc": "TCP timestamp option in every segment",
            "note": "Saves 12 bytes/segment; lose PAWS protection",
        },
        {
            "name": "net.ipv4.tcp_sack",
            "default": "1 (enabled)",
            "hft": "0 (disabled)",
            "desc": "Selective acknowledgment for loss recovery",
            "note": "Overhead not justified in low-loss DC networks",
        },
        {
            "name": "net.ipv4.tcp_tw_reuse",
            "default": "0 (disabled)",
            "hft": "1 (enabled)",
            "desc": "Reuse TIME_WAIT sockets for outgoing connections",
            "note": "Critical for rapid connection recycling to exchanges",
        },
        {
            "name": "net.ipv4.tcp_fin_timeout",
            "default": "60",
            "hft": "5",
            "desc": "Seconds to stay in FIN_WAIT_2 state",
            "note": "60s wastes socket resources; 5s sufficient in DC",
        },
        {
            "name": "net.ipv4.tcp_slow_start_after_idle",
            "default": "1 (enabled)",
            "hft": "0 (disabled)",
            "desc": "Reset cwnd after idle period",
            "note": "Prevents throughput drop after quiet periods",
        },
    ]

    for p in params:
        print(f"\n  {p['name']}")
        print(f"    Description: {p['desc']}")
        print(f"    Default:     {p['default']}")
        print(f"    HFT value:   {p['hft']}")
        print(f"    Why:         {p['note']}")

    # Show how to read current values on Linux
    print(f"\n{'=' * 72}")
    print(f"[Reading Current Values (Linux)]")
    print(f"  sysctl net.ipv4.tcp_rmem")
    print(f"  cat /proc/sys/net/ipv4/tcp_rmem")
    print(f"")
    print(f"[Setting Values (Linux, requires root)]")
    print(f"  sysctl -w net.ipv4.tcp_rmem='4096 1048576 16777216'")
    print(f"  echo '4096 1048576 16777216' > /proc/sys/net/ipv4/tcp_rmem")
    print(f"")
    print(f"[Persistent (survives reboot)]")
    print(f"  Add to /etc/sysctl.conf or /etc/sysctl.d/99-hft-tcp.conf")
    print(f"  Then run: sysctl -p")

    # Try to read actual values on this system (works on Linux)
    print(f"\n[Attempting to Read System Values...]")
    sysctl_files = {
        "tcp_rmem": "/proc/sys/net/ipv4/tcp_rmem",
        "tcp_wmem": "/proc/sys/net/ipv4/tcp_wmem",
        "rmem_max": "/proc/sys/net/core/rmem_max",
        "wmem_max": "/proc/sys/net/core/wmem_max",
    }
    for label, path in sysctl_files.items():
        try:
            with open(path, "r") as f:
                value = f.read().strip()
            print(f"  {label}: {value}")
        except FileNotFoundError:
            print(f"  {label}: (not available -- likely not Linux)")
        except PermissionError:
            print(f"  {label}: (permission denied)")

    print(f"\n[*] Demo 3 complete.\n")


# ---------------------------------------------------------------------------
# Demo 4: BDP-Based Buffer Sizing Calculator
# ---------------------------------------------------------------------------

def demo_bdp_calculator():
    """Calculate optimal buffer sizes based on Bandwidth-Delay Product."""
    print("=" * 72)
    print("DEMO 4: BDP-Based Buffer Sizing Calculator")
    print("=" * 72)

    def calculate_bdp(bandwidth_gbps, rtt_us):
        """Calculate BDP and recommended buffer sizes.

        Args:
            bandwidth_gbps: Link bandwidth in Gbps
            rtt_us: Round-trip time in microseconds
        Returns:
            dict with BDP and recommendations
        """
        bandwidth_bytes = bandwidth_gbps * 1e9 / 8  # convert to bytes/sec
        rtt_sec = rtt_us / 1e6  # convert to seconds
        bdp = bandwidth_bytes * rtt_sec

        # Recommended buffer = 2x BDP for headroom
        recommended = int(bdp * 2)
        # Round up to nearest page size (4096 bytes)
        page_size = 4096
        recommended = ((recommended + page_size - 1) // page_size) * page_size
        # Account for kernel doubling
        setsockopt_value = recommended // 2

        return {
            "bandwidth_gbps": bandwidth_gbps,
            "rtt_us": rtt_us,
            "bdp_bytes": int(bdp),
            "recommended_buffer": recommended,
            "setsockopt_value": setsockopt_value,
        }

    # HFT-relevant scenarios
    scenarios = [
        ("Co-located (same rack)",          10, 5),
        ("Same datacenter (cross-rack)",    10, 50),
        ("Same datacenter (far switch)",    10, 200),
        ("Cross-datacenter (same city)",    10, 1000),
        ("Cross-datacenter (same region)",  10, 5000),
        ("Cross-country (NY-Chicago)",      10, 13000),
        ("Transatlantic (NY-London)",       10, 70000),
        ("25G co-located",                  25, 5),
        ("100G co-located",                100, 5),
    ]

    print(f"\n  {'Scenario':<35} {'BW':>5} {'RTT':>8} {'BDP':>12} {'Buffer':>12} {'setsockopt':>12}")
    print(f"  {'-'*35} {'-'*5} {'-'*8} {'-'*12} {'-'*12} {'-'*12}")

    for name, bw, rtt in scenarios:
        result = calculate_bdp(bw, rtt)
        bdp_str = f"{result['bdp_bytes']:,}"
        buf_str = f"{result['recommended_buffer']:,}"
        sso_str = f"{result['setsockopt_value']:,}"
        print(f"  {name:<35} {bw:>4}G {rtt:>6}us {bdp_str:>12} {buf_str:>12} {sso_str:>12}")

    # Highlight the key insight for HFT
    print(f"\n[Key HFT Insight]")
    print(f"  Co-located HFT (5us RTT, 10G):")
    colo = calculate_bdp(10, 5)
    print(f"    BDP = {colo['bdp_bytes']:,} bytes ({colo['bdp_bytes'] / 1024:.1f} KB)")
    print(f"    A 64KB buffer is MORE than sufficient!")
    print(f"    Default Linux SO_SNDBUF (~16KB) may be tight for bursts.")
    print(f"    Recommended: 128KB-256KB for headroom, not megabytes.")
    print(f"")
    print(f"  Cross-country HFT (NY-Chicago, 13ms RTT, 10G):")
    cross = calculate_bdp(10, 13000)
    print(f"    BDP = {cross['bdp_bytes']:,} bytes ({cross['bdp_bytes'] / 1024 / 1024:.1f} MB)")
    print(f"    Need ~{cross['recommended_buffer'] / 1024 / 1024:.0f} MB buffers for full throughput.")
    print(f"    Default Linux rmem_max (~208KB) is WAY too small!")

    print(f"\n[*] Demo 4 complete.\n")


# ---------------------------------------------------------------------------
# Demo 5: Complete HFT TCP Socket Configuration Checklist
# ---------------------------------------------------------------------------

def demo_hft_socket_config():
    """Show the complete TCP socket configuration for HFT systems."""
    print("=" * 72)
    print("DEMO 5: Complete HFT TCP Socket Configuration Checklist")
    print("=" * 72)

    # Create a real socket to demonstrate configuration
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    # Build configuration with explanations
    config_steps = []

    # Step 1: TCP_NODELAY
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    val = sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY)
    config_steps.append(("TCP_NODELAY = 1", val,
        "Disable Nagle; send immediately (most critical for HFT)"))

    # Step 2: SO_SNDBUF
    target_sndbuf = 262144  # 256 KB
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, target_sndbuf)
    val = sock.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
    config_steps.append((f"SO_SNDBUF = {target_sndbuf} ({target_sndbuf//1024}KB)", val,
        f"Send buffer (kernel reports {val} after doubling)"))

    # Step 3: SO_RCVBUF
    target_rcvbuf = 262144  # 256 KB
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, target_rcvbuf)
    val = sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
    config_steps.append((f"SO_RCVBUF = {target_rcvbuf} ({target_rcvbuf//1024}KB)", val,
        f"Recv buffer (kernel reports {val} after doubling)"))

    # Step 4: SO_REUSEADDR
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    val = sock.getsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR)
    config_steps.append(("SO_REUSEADDR = 1", val,
        "Reuse address immediately after close (avoid EADDRINUSE)"))

    # Step 5: SO_KEEPALIVE
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
    val = sock.getsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE)
    config_steps.append(("SO_KEEPALIVE = 1", val,
        "Detect dead peers; critical for exchange connections"))

    # Step 6: TCP_QUICKACK (Linux only, may fail on macOS)
    TCP_QUICKACK = 12  # Linux value
    try:
        sock.setsockopt(socket.IPPROTO_TCP, TCP_QUICKACK, 1)
        val = sock.getsockopt(socket.IPPROTO_TCP, TCP_QUICKACK)
        config_steps.append(("TCP_QUICKACK = 1", val,
            "Disable delayed ACK (Linux only; re-set after each recv)"))
    except OSError:
        config_steps.append(("TCP_QUICKACK = 1", "N/A (not Linux)",
            "Disable delayed ACK (Linux only; re-set after each recv)"))

    # Print configuration checklist
    print(f"\n  {'#':<3} {'Option':<35} {'Value':<16} {'Purpose'}")
    print(f"  {'-'*3} {'-'*35} {'-'*16} {'-'*45}")
    for i, (option, value, purpose) in enumerate(config_steps, 1):
        print(f"  {i:<3} {option:<35} {str(value):<16} {purpose}")

    # Show the complete configuration function
    print(f"\n[Complete HFT Socket Setup Function]")
    print(f"  def configure_hft_socket(sock, sndbuf=262144, rcvbuf=262144):")
    print(f"      '''Configure a TCP socket for low-latency HFT use.'''")
    print(f"      import socket")
    print(f"      TCP_QUICKACK = 12")
    print(f"      ")
    print(f"      # 1. Disable Nagle (most important)")
    print(f"      sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)")
    print(f"      ")
    print(f"      # 2. Set buffer sizes (disables auto-tuning)")
    print(f"      sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, sndbuf)")
    print(f"      sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, rcvbuf)")
    print(f"      ")
    print(f"      # 3. Allow address reuse")
    print(f"      sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)")
    print(f"      ")
    print(f"      # 4. Enable keepalive")
    print(f"      sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)")
    print(f"      ")
    print(f"      # 5. Disable delayed ACK (Linux only)")
    print(f"      try:")
    print(f"          sock.setsockopt(socket.IPPROTO_TCP, TCP_QUICKACK, 1)")
    print(f"      except OSError:")
    print(f"          pass  # not on Linux")
    print(f"      ")
    print(f"      return sock")

    # Show sysctl companion script
    print(f"\n[Companion sysctl Configuration (run as root)]")
    sysctl_cmds = [
        "sysctl -w net.core.rmem_max=16777216",
        "sysctl -w net.core.wmem_max=16777216",
        "sysctl -w net.ipv4.tcp_rmem='4096 1048576 16777216'",
        "sysctl -w net.ipv4.tcp_wmem='4096 1048576 16777216'",
        "sysctl -w net.ipv4.tcp_window_scaling=1",
        "sysctl -w net.ipv4.tcp_timestamps=0",
        "sysctl -w net.ipv4.tcp_sack=0",
        "sysctl -w net.ipv4.tcp_tw_reuse=1",
        "sysctl -w net.ipv4.tcp_fin_timeout=5",
        "sysctl -w net.ipv4.tcp_slow_start_after_idle=0",
    ]
    for cmd in sysctl_cmds:
        print(f"  {cmd}")

    # Verification
    print(f"\n[Verification Commands]")
    print(f"  ss -tnip              # Show TCP sockets with buffer info")
    print(f"  ss -tm                # Show memory usage per socket")
    print(f"  cat /proc/net/sockstat  # System-wide socket memory stats")

    sock.close()
    print(f"\n[*] Demo 5 complete.\n")


# ---------------------------------------------------------------------------
# Key Takeaways
# ---------------------------------------------------------------------------

def print_takeaways():
    """Print key takeaways for interview preparation."""
    print("""
================================================================================
KEY TAKEAWAYS - TCP SOCKET TUNING FOR HFT
================================================================================

1. BUFFER SIZING: The kernel doubles SO_SNDBUF/SO_RCVBUF for bookkeeping.
   getsockopt() returns the doubled value. Size buffers to >= BDP for full
   throughput, but don't over-size in co-located setups (wastes memory).

2. AUTO-TUNING TRADEOFF: Calling setsockopt(SO_SNDBUF/SO_RCVBUF) disables
   auto-tuning for that socket. Prefer raising rmem_max/wmem_max and tcp_rmem
   max, letting the kernel auto-tune, unless you need deterministic sizing.

3. TCP_CORK + TCP_NODELAY: Use TCP_NODELAY always for HFT. Add TCP_CORK
   temporarily around multi-part message writes to batch them into one
   segment. Cork takes precedence while active; uncork flushes immediately.

4. TCP_QUICKACK IS NOT PERSISTENT: The kernel resets it. HFT systems re-set
   TCP_QUICKACK after every recv() to prevent 40ms delayed ACK penalties.

5. SYSCTL CHECKLIST: Disable timestamps (save 12 bytes/segment), disable
   SACK (unnecessary in low-loss DC), enable tw_reuse (recycle sockets fast),
   reduce fin_timeout (free resources faster), disable slow_start_after_idle.

6. BDP MATH: BDP = bandwidth * RTT. Co-located (5us RTT, 10G) = 6 KB.
   Cross-country (13ms RTT, 10G) = 16 MB. Buffer sizing is scenario-dependent.

7. INTERVIEW TIP: Know that these are Linux-specific. macOS/BSD have different
   knobs. Always mention the tradeoffs (timestamps: lose PAWS; SACK: slower
   loss recovery; fixed buffers: lose auto-tuning).
================================================================================
""")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    demos = {
        "1": ("Socket buffer sizing and kernel doubling", demo_buffer_sizing),
        "2": ("TCP_CORK batching demonstration", demo_tcp_cork),
        "3": ("Sysctl parameter reference (HFT values)", demo_sysctl_reference),
        "4": ("BDP-based buffer sizing calculator", demo_bdp_calculator),
        "5": ("Complete HFT TCP socket configuration", demo_hft_socket_config),
    }

    if len(sys.argv) > 1:
        choice = sys.argv[1]
        if choice in demos:
            demos[choice][1]()
        elif choice == "all":
            for key in sorted(demos):
                demos[key][1]()
            print_takeaways()
        else:
            print(f"Unknown demo: {choice}")
            print(f"Usage: python {sys.argv[0]} [1-5|all]")
    else:
        print("Day 31: TCP Socket Tuning -- SO_SNDBUF/SO_RCVBUF, TCP_CORK, TCP_QUICKACK")
        print("-" * 72)
        for key, (desc, _) in sorted(demos.items()):
            print(f"  {key}. {desc}")
        print(f"\nUsage: python day_31_tcp_tuning.py [1-5|all]")
        print(f"\nRunning all demos...\n")
        for key in sorted(demos):
            demos[key][1]()
        print_takeaways()


# =============================================================================
# FURTHER READING
# =============================================================================
# - Linux kernel — IP sysctl reference — tcp_rmem/tcp_wmem autotuning,
#   tcp_moderate_rcvbuf, and the socket-buffer sysctls —
#   https://docs.kernel.org/networking/ip-sysctl.html
# - man tcp(7) — TCP_NODELAY, TCP_CORK, and TCP_QUICKACK — exact
#   semantics of the socket options this lesson tunes —
#   https://man7.org/linux/man-pages/man7/tcp.7.html
# - Cloudflare — "Optimizing TCP for high throughput and low latency" —
#   how SO_SNDBUF/SO_RCVBUF sizing and autotuning trade off in practice —
#   https://blog.cloudflare.com/optimizing-tcp-for-high-throughput-and-low-latency/
# - High Performance Browser Networking — "Optimizing for TCP" — buffer
#   sizing, window scaling, and a slow-start tuning checklist —
#   https://hpbn.co/building-blocks-of-tcp/#optimizing-for-tcp
# =============================================================================
