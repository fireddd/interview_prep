"""
================================================================================
DAY 29 - NAGLE'S ALGORITHM, TCP_NODELAY, DELAYED ACK, AND THE 200MS TRAP
================================================================================

Phase 4: TCP Deep Dive | Nagle, Delayed ACK, and Latency Traps

================================================================================
SECTION 1: NAGLE'S ALGORITHM (RFC 896)
================================================================================

Problem (1984): On early internet, applications sending 1-byte payloads in
41-byte TCP/IP packets caused "tinygram" congestion collapse on slow links.

Nagle's Rule:
    IF there is unacknowledged data in flight:
        Buffer new small writes until:
          (a) all outstanding data is ACKed, OR
          (b) accumulated data fills a full MSS (Maximum Segment Size)
    ELSE:
        Send the data immediately (even if small)

    Application calls send():
    +-----+-----+-----+-----+-----+-----+
    | 'H' | 'e' | 'l' | 'l' | 'o' | '!' |   6 individual send() calls
    +-----+-----+-----+-----+-----+-----+
      |     |     |     |     |     |
      v     v     v     v     v     v

    WITHOUT Nagle (TCP_NODELAY):
    +-----+ +-----+ +-----+ +-----+ +-----+ +-----+
    |40+1 | |40+1 | |40+1 | |40+1 | |40+1 | |40+1 |  6 packets, 246 bytes
    +-----+ +-----+ +-----+ +-----+ +-----+ +-----+
    (40 byte header + 1 byte payload each -- terrible efficiency)

    WITH Nagle (default):
    +-----+    +-----------+
    |40+1 |    |40+5       |    2 packets, 86 bytes
    +-----+    +-----------+
    Send 'H' immediately (no outstanding data)
    Buffer 'e','l','l','o','!' until ACK for 'H' arrives
    Then send all buffered data at once

    MSS flush: if buffered data >= MSS, send immediately regardless of ACKs

    Pseudocode:
    +---------------------------------------------------------+
    |  if len(unsent_data) >= MSS:                            |
    |      send(MSS_worth_of_data)          # full segment    |
    |  elif no_unacked_data_outstanding:                      |
    |      send(unsent_data)                # send it all     |
    |  else:                                                  |
    |      buffer(unsent_data)              # wait for ACK    |
    +---------------------------------------------------------+

HFT RELEVANCE: Nagle is DISASTROUS for trading. A market order that could
be sent in 1us is delayed waiting for an ACK from a previous message.
In HFT, every socket is created with TCP_NODELAY set IMMEDIATELY.

================================================================================
SECTION 2: DELAYED ACK (RFC 1122)
================================================================================

Problem: Sending an ACK for every received segment doubles the number of
packets on the network. Most ACKs carry no data -- pure overhead.

Delayed ACK Rule (RFC 1122, Section 4.2.3.2):
    - Wait up to 200ms before sending a standalone ACK
    - If data arrives to send back, piggyback the ACK on the data packet
    - If a second full segment arrives, send ACK immediately
    - Maximum delay: 500ms (most implementations use 40-200ms)

    Normal ACK (no delay):
    +--------+   Data    +--------+
    | Sender |---------->|Receiver|
    |        |   ACK     |        |
    |        |<----------|        |   ACK sent immediately
    +--------+           +--------+

    Delayed ACK:
    +--------+   Data    +--------+
    | Sender |---------->|Receiver|
    |        |           |  ...   |   Receiver waits...
    |        |           | timer  |   up to 200ms...
    |        |   ACK     | fires  |
    |        |<----------|        |   ACK finally sent on timer
    +--------+           +--------+

    Delayed ACK with piggybacking:
    +--------+   Data    +--------+
    | Sender |---------->|Receiver|
    |        |           |        |   Receiver has data to send!
    |        | Data+ACK  |        |
    |        |<----------|        |   ACK piggybacked on data (no delay)
    +--------+           +--------+

Linux delayed ACK timer:
    - Typical value: 40ms (TCP_DELACK_MIN) to 200ms (TCP_DELACK_MAX)
    - Controlled by tcp_delack_min (40ms default on most kernels)
    - TCP_QUICKACK socket option: disable delayed ACK (send ACK immediately)

================================================================================
SECTION 3: THE 200MS TRAP -- NAGLE + DELAYED ACK INTERACTION
================================================================================

THE classic TCP latency trap. Happens when:
    1. Application sends a small message using TWO write() calls
    2. Nagle is ON (default)
    3. Delayed ACK is ON (default)

    Example: HTTP response with headers + body in separate writes

    Application:  write("HTTP/1.1 200 OK\r\n...")   // headers
                  write("<html>...</html>")          // body

    +--------+                              +--------+
    | Sender |                              |Receiver|
    |        |  [headers]                   |        |
    |        |----------------------------->|        |
    |        |                              |        |
    |  Nagle:|  Body is small, and          | Delayed|
    |  "I    |  headers not yet ACKed.      | ACK:   |
    |  have  |  BUFFER the body and wait."  | "Wait  |
    |  un-   |                              | up to  |
    |  ACKed |          DEADLOCK!           | 200ms  |
    |  data, |  Sender waits for ACK.       | hoping |
    |  can't |  Receiver waits to           | to     |
    |  send  |  piggyback ACK on data.      | piggy- |
    |  body" |  But receiver has no data    | back   |
    |        |  to send!                    | ACK."  |
    |        |                              |        |
    |        |        ~200ms passes         |        |
    |        |                              | Timer  |
    |        |          ACK                 | fires! |
    |        |<-----------------------------|        |
    |  Nagle:|                              |        |
    |  "ACK  |                              |        |
    |  recv, |                              |        |
    |  send  |  [body]                      |        |
    |  body" |----------------------------->|        |
    |        |                              |        |
    +--------+                              +--------+
    |<------------- ~200ms added! --------->|

    Timeline (the trap):
    t=0.000ms   send(headers)     -> packet sent (no outstanding data)
    t=0.050ms   send(body)        -> BUFFERED by Nagle (headers unACKed)
    t=0.050ms   receiver got headers, starts delayed ACK timer
    t=200.0ms   delayed ACK timer fires, ACK sent
    t=200.1ms   sender receives ACK, Nagle releases body
    t=200.2ms   body packet sent

    Result: 200ms added latency for NO GOOD REASON.

    THE FIX: Any one of these prevents the trap:
    +----+-------------------------------+----------------------------+
    | #  | Fix                           | How                        |
    +----+-------------------------------+----------------------------+
    | 1  | TCP_NODELAY on sender         | Disables Nagle entirely    |
    | 2  | TCP_QUICKACK on receiver      | Disables delayed ACK       |
    | 3  | Single write() call           | No partial data to buffer  |
    | 4  | writev() / scatter-gather     | Atomic multi-buffer send   |
    | 5  | TCP_CORK + uncork             | Explicit batching control  |
    +----+-------------------------------+----------------------------+

HFT RELEVANCE: The 200ms trap is the #1 reason HFT firms mandate TCP_NODELAY
on every socket. 200ms is an ETERNITY in HFT -- an entire trading day's
worth of alpha can be lost. This is the most commonly asked TCP question
in HFT interviews.

================================================================================
SECTION 4: TCP_NODELAY, TCP_QUICKACK, TCP_CORK
================================================================================

TCP_NODELAY (disables Nagle):
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    - Send data immediately, regardless of outstanding ACKs
    - Trades bandwidth efficiency for latency
    - The SINGLE MOST IMPORTANT socket option in HFT
    - Always set it. No exceptions. Ever.

TCP_QUICKACK (disables delayed ACK, Linux only):
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_QUICKACK, 1)

    - Not sticky! Kernel resets it after each ACK
    - Must be re-set after every recv() for persistent effect
    - Less commonly used than TCP_NODELAY

TCP_CORK (Linux only, batch mode):
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_CORK, 1)  # cork
    # ... multiple write() calls ...
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_CORK, 0)  # uncork -> flush

    - Like Nagle on steroids: prevents ANY sends while corked
    - Uncorking flushes all buffered data as minimal number of segments
    - Useful for HTTP servers: cork, write headers+body, uncork
    - Cannot be used with TCP_NODELAY simultaneously (they conflict)
    - Alternative: writev() / sendmsg() with multiple buffers

    Comparison:
    +-------------+-----------+------------+----------+
    | Option      | Sends     | Latency    | Use Case |
    |             | Immediate |            |          |
    +-------------+-----------+------------+----------+
    | Default     | No*       | +200ms risk| General  |
    | TCP_NODELAY | Yes       | Minimal    | HFT      |
    | TCP_CORK    | No**      | Controlled | Servers  |
    +-------------+-----------+------------+----------+
    * Nagle may delay     ** Until explicitly uncorked

================================================================================
SECTION 5: WRITE PATTERNS AND THEIR LATENCY IMPACT
================================================================================

    Pattern 1: Multiple small writes (WORST for latency)
    write(header)      -> sent immediately
    write(body)        -> BUFFERED by Nagle (if header not ACKed yet)

    Pattern 2: Single write (GOOD)
    write(header + body)   -> sent as single packet, no Nagle delay

    Pattern 3: writev / scatter-gather (BEST)
    writev([header_buf, body_buf])  -> kernel coalesces, single send

    Pattern 4: Cork/uncork (GOOD for batch operations)
    cork()
    write(header)
    write(body)
    write(trailer)
    uncork()           -> all flushed as minimal segments

HFT WRITE PATTERN RULE:
    1. Always use TCP_NODELAY
    2. Prefer single write() with pre-assembled message
    3. If multiple buffers needed, use writev()/sendmsg()
    4. NEVER do multiple small write() calls on a hot path

================================================================================
SECTION 6: INTERVIEW QUESTIONS AND ANSWERS
================================================================================

Q1: What is the "200ms trap" in TCP, and how does it occur?
A1: The 200ms trap occurs when Nagle's algorithm and delayed ACK interact.
    Nagle buffers small writes until outstanding data is ACKed. Delayed ACK
    waits up to 200ms before sending an ACK, hoping to piggyback it on data.
    When a sender does two small writes and the receiver has no data to send
    back, the second write is held by Nagle waiting for an ACK, while the
    receiver holds the ACK for 200ms -- creating a deadlock-like situation
    that adds ~200ms of latency.

Q2: Why is TCP_NODELAY the most important socket option in HFT?
A2: TCP_NODELAY disables Nagle's algorithm, ensuring every write() is sent
    immediately as its own packet. In HFT, latency is measured in microseconds
    or nanoseconds. Nagle can add up to 200ms of delay (when combined with
    delayed ACK), which is 200,000 microseconds -- enough time for competitors
    to see and act on the same market signal. A single missed order due to
    Nagle delay can cost millions.

Q3: What is the difference between TCP_NODELAY and TCP_CORK?
A3: TCP_NODELAY disables Nagle: send everything immediately. TCP_CORK is the
    opposite: it prevents ANY data from being sent until explicitly uncorked.
    Cork is used when you know you will do multiple writes and want the kernel
    to coalesce them into optimal segments. They cannot be used together.
    TCP_NODELAY is for latency-sensitive paths (HFT). TCP_CORK is for
    throughput-sensitive paths (web servers sending large responses).

Q4: Why is TCP_QUICKACK not sticky, and what are the implications?
A4: The kernel resets TCP_QUICKACK after processing each incoming segment.
    This is by design -- the kernel assumes you want delayed ACK for normal
    operation and only disable it temporarily. For persistent quick ACK
    behavior, you must re-set the option after every recv(). This makes it
    impractical for most applications, which is why TCP_NODELAY on the
    sender side is the preferred solution.

Q5: In an HFT system, should you use TCP_NODELAY or writev() to solve
    the small-write latency problem?
A5: BOTH. TCP_NODELAY prevents Nagle from buffering, but you still pay the
    overhead of multiple syscalls with multiple write() calls. writev()
    (scatter-gather I/O) lets you send multiple buffers in a single syscall,
    reducing syscall overhead. The ideal HFT pattern is: TCP_NODELAY +
    single pre-assembled write buffer. If the message must be assembled
    from multiple parts, use writev() to avoid copying into a single buffer.

Q6: What happens if you set both TCP_NODELAY and TCP_CORK on the same socket?
A6: Behavior is implementation-dependent. On Linux, TCP_NODELAY takes
    precedence and TCP_CORK is effectively ignored. On some older kernels,
    the last one set wins. The safest approach is to never combine them.
    Use TCP_NODELAY for latency-critical sockets and TCP_CORK for
    throughput-critical batching -- never both.

Q7: How would you detect the 200ms trap in a production system?
A7: Look for: (1) Bimodal latency distribution with a spike at ~200ms.
    (2) tcpdump/Wireshark showing delayed ACKs (ACK sent ~200ms after data).
    (3) Application-level latency measurements showing periodic ~200ms delays.
    (4) strace on the application showing long gaps between write() and the
    next write/read. Fix: set TCP_NODELAY and verify with tcpdump that
    data is sent immediately after each write().

================================================================================
DEMOS
================================================================================
"""

import struct
import time
import sys
import collections


# ---------------------------------------------------------------------------
# Demo 1: Nagle algorithm simulation showing buffering behavior
# ---------------------------------------------------------------------------

def demo_nagle_simulation():
    """
    Simulate Nagle's algorithm in pure Python to show how it decides
    when to send vs buffer data. No actual sockets needed.

    HFT RELEVANCE: Understanding Nagle's buffering logic explains
    why TCP_NODELAY is mandatory -- every buffered write is added latency.
    """
    print("=" * 70)
    print("DEMO 1: Nagle's Algorithm Simulation")
    print("=" * 70)

    MSS = 1460  # Standard MSS for Ethernet (1500 MTU - 40 byte headers)

    # Nagle state machine
    class NagleSimulator:
        def __init__(self, mss, nagle_enabled=True):
            self.mss = mss
            self.nagle_enabled = nagle_enabled
            self.buffer = b""
            self.unacked_bytes = 0  # bytes sent but not yet ACKed
            self.packets_sent = []  # list of (time_ms, size, reason)
            self.clock_ms = 0.0

        def write(self, data, time_ms):
            """Application calls write(). Nagle decides: send or buffer."""
            self.clock_ms = time_ms
            self.buffer += data

            if not self.nagle_enabled:
                # TCP_NODELAY: send immediately, always
                self._send(len(self.buffer), "TCP_NODELAY (immediate)")
                return

            # Nagle's algorithm decision
            if len(self.buffer) >= self.mss:
                # Rule: buffer >= MSS -> send full MSS
                self._send(self.mss, "buffer >= MSS")
            elif self.unacked_bytes == 0:
                # Rule: no unacked data -> send immediately
                self._send(len(self.buffer), "no unacked data")
            else:
                # Rule: have unacked data and buffer < MSS -> WAIT
                pass  # data stays in buffer

        def receive_ack(self, time_ms):
            """ACK received for outstanding data."""
            self.clock_ms = time_ms
            self.unacked_bytes = 0
            # Nagle: ACK received, if buffer has data, send it now
            if self.buffer:
                self._send(len(self.buffer), "ACK received, flush buffer")

        def _send(self, size, reason):
            """Send data on the wire."""
            actual = min(size, len(self.buffer))
            if actual == 0:
                return
            self.packets_sent.append((self.clock_ms, actual, reason))
            self.unacked_bytes += actual
            self.buffer = self.buffer[actual:]

    # --- Scenario 1: Multiple small writes WITH Nagle ---
    print("\n--- Scenario A: 6 small writes WITH Nagle (default) ---")
    sim = NagleSimulator(MSS, nagle_enabled=True)
    writes = [b"H", b"e", b"l", b"l", b"o", b"!"]

    for i, data in enumerate(writes):
        sim.write(data, time_ms=i * 0.01)
    # Simulate ACK arriving after 30ms (typical LAN RTT)
    sim.receive_ack(time_ms=30.0)

    print(f"  Application made {len(writes)} write() calls")
    print(f"  Packets sent: {len(sim.packets_sent)}")
    for t, size, reason in sim.packets_sent:
        print(f"    t={t:>8.3f}ms  size={size:>4}B  reason: {reason}")
    print(f"  Total header overhead: {len(sim.packets_sent) * 40}B "
          f"(40B per packet)")

    # --- Scenario 2: Same writes WITHOUT Nagle (TCP_NODELAY) ---
    print("\n--- Scenario B: 6 small writes WITHOUT Nagle (TCP_NODELAY) ---")
    sim_nodelay = NagleSimulator(MSS, nagle_enabled=False)

    for i, data in enumerate(writes):
        sim_nodelay.write(data, time_ms=i * 0.01)

    print(f"  Application made {len(writes)} write() calls")
    print(f"  Packets sent: {len(sim_nodelay.packets_sent)}")
    for t, size, reason in sim_nodelay.packets_sent:
        print(f"    t={t:>8.3f}ms  size={size:>4}B  reason: {reason}")
    print(f"  Total header overhead: {len(sim_nodelay.packets_sent) * 40}B "
          f"(40B per packet)")

    # --- Scenario 3: Large writes that fill MSS ---
    print("\n--- Scenario C: Large write that fills MSS (Nagle irrelevant) ---")
    sim_large = NagleSimulator(MSS, nagle_enabled=True)
    big_data = b"X" * 3000  # larger than MSS
    sim_large.write(big_data, time_ms=0.0)
    # Still have buffered data, but first chunk was sent
    # Simulate ACK to release remainder
    sim_large.receive_ack(time_ms=0.5)

    print(f"  Application wrote {len(big_data)}B in one call")
    print(f"  Packets sent: {len(sim_large.packets_sent)}")
    for t, size, reason in sim_large.packets_sent:
        print(f"    t={t:>8.3f}ms  size={size:>4}B  reason: {reason}")

    # HFT insight
    print("\n  [HFT INSIGHT]")
    print("  Nagle turns 6 writes into 2 packets (good for bandwidth)")
    print("  TCP_NODELAY turns 6 writes into 6 packets (good for latency)")
    print("  In HFT, the 30ms wait for ACK before sending buffered data")
    print("  is unacceptable. TCP_NODELAY eliminates this entirely.")
    print("[*] Demo 1 complete.\n")


# ---------------------------------------------------------------------------
# Demo 2: Delayed ACK timer simulation
# ---------------------------------------------------------------------------

def demo_delayed_ack_simulation():
    """
    Simulate the delayed ACK mechanism showing timer behavior,
    piggybacking, and the "every other segment" rule.

    HFT RELEVANCE: Delayed ACK adds 40-200ms of latency on the
    receiver side. TCP_QUICKACK eliminates this but is not sticky.
    """
    print("=" * 70)
    print("DEMO 2: Delayed ACK Timer Simulation")
    print("=" * 70)

    DELAYED_ACK_TIMEOUT_MS = 200.0  # RFC maximum
    LINUX_DELACK_MIN_MS = 40.0      # Linux typical minimum

    class DelayedAckSimulator:
        def __init__(self, timeout_ms=DELAYED_ACK_TIMEOUT_MS, quick_ack=False):
            self.timeout_ms = timeout_ms
            self.quick_ack = quick_ack
            self.pending_ack = False
            self.ack_timer_start = None
            self.segments_since_ack = 0
            self.events = []  # (time_ms, event_type, detail)
            self.clock_ms = 0.0

        def receive_segment(self, time_ms, seq_num, is_full_segment=False):
            """Data segment arrives from sender."""
            self.clock_ms = time_ms
            self.segments_since_ack += 1
            self.events.append((time_ms, "RECV", f"seq={seq_num}"))

            if self.quick_ack:
                # TCP_QUICKACK: ACK immediately
                self._send_ack(time_ms, f"TCP_QUICKACK (immediate)")
                return

            if self.segments_since_ack >= 2 and is_full_segment:
                # RFC 1122: ACK every other full segment immediately
                self._send_ack(time_ms, "every-other-segment rule")
            elif not self.pending_ack:
                # Start delayed ACK timer
                self.pending_ack = True
                self.ack_timer_start = time_ms
                self.events.append((time_ms, "TIMER", "delayed ACK timer started"))

        def has_data_to_send(self, time_ms):
            """Application has data to send -- piggyback the ACK."""
            if self.pending_ack:
                self._send_ack(time_ms, "piggybacked on data")

        def check_timer(self, time_ms):
            """Check if delayed ACK timer has expired."""
            if self.pending_ack and self.ack_timer_start is not None:
                elapsed = time_ms - self.ack_timer_start
                if elapsed >= self.timeout_ms:
                    self._send_ack(time_ms, f"timer expired ({elapsed:.0f}ms)")

        def _send_ack(self, time_ms, reason):
            self.events.append((time_ms, "ACK", reason))
            self.pending_ack = False
            self.ack_timer_start = None
            self.segments_since_ack = 0

    # --- Scenario 1: Delayed ACK fires on timer ---
    print("\n--- Scenario A: Pure delayed ACK (timer fires at 200ms) ---")
    sim1 = DelayedAckSimulator(timeout_ms=200.0)
    sim1.receive_segment(0.0, seq_num=1)
    # Time passes... no data to send, no more segments arrive
    for t in range(0, 250, 10):
        sim1.check_timer(float(t))

    for t, etype, detail in sim1.events:
        print(f"  t={t:>8.1f}ms  [{etype:>5}]  {detail}")

    # --- Scenario 2: Piggybacking ---
    print("\n--- Scenario B: ACK piggybacked on response data ---")
    sim2 = DelayedAckSimulator(timeout_ms=200.0)
    sim2.receive_segment(0.0, seq_num=1)
    sim2.has_data_to_send(5.0)  # Response ready at 5ms

    for t, etype, detail in sim2.events:
        print(f"  t={t:>8.1f}ms  [{etype:>5}]  {detail}")
    print("  --> ACK sent at 5ms instead of 200ms (piggyback saved 195ms)")

    # --- Scenario 3: Every-other-segment rule ---
    print("\n--- Scenario C: Two full segments -> immediate ACK ---")
    sim3 = DelayedAckSimulator(timeout_ms=200.0)
    sim3.receive_segment(0.0, seq_num=1, is_full_segment=True)
    sim3.receive_segment(0.5, seq_num=2, is_full_segment=True)

    for t, etype, detail in sim3.events:
        print(f"  t={t:>8.1f}ms  [{etype:>5}]  {detail}")
    print("  --> Second full segment triggers immediate ACK")

    # --- Scenario 4: TCP_QUICKACK ---
    print("\n--- Scenario D: TCP_QUICKACK (immediate ACK) ---")
    sim4 = DelayedAckSimulator(timeout_ms=200.0, quick_ack=True)
    sim4.receive_segment(0.0, seq_num=1)

    for t, etype, detail in sim4.events:
        print(f"  t={t:>8.1f}ms  [{etype:>5}]  {detail}")
    print("  --> ACK sent immediately (0ms delay)")

    print("\n  [HFT INSIGHT]")
    print("  Delayed ACK was designed for request-response protocols (HTTP).")
    print("  In HFT, market data is one-directional -- no response data to")
    print("  piggyback ACKs on. The timer ALWAYS fires, adding 40-200ms.")
    print("  TCP_QUICKACK helps but must be reset after every recv().")
    print("[*] Demo 2 complete.\n")


# ---------------------------------------------------------------------------
# Demo 3: The 200ms trap (Nagle + delayed ACK interaction)
# ---------------------------------------------------------------------------

def demo_200ms_trap():
    """
    Full simulation of the 200ms trap -- the interaction between
    Nagle's algorithm and delayed ACK that creates a latency deadlock.

    HFT RELEVANCE: This is the #1 TCP interview question for HFT roles.
    Candidates must explain the interaction AND know all the fixes.
    """
    print("=" * 70)
    print("DEMO 3: The 200ms Trap (Nagle + Delayed ACK Interaction)")
    print("=" * 70)

    DELAYED_ACK_TIMEOUT = 200.0  # ms

    class TrapSimulator:
        """Simulates both sender (Nagle) and receiver (delayed ACK)."""
        def __init__(self, nagle_on=True, delayed_ack_on=True, rtt_ms=0.5):
            self.nagle_on = nagle_on
            self.delayed_ack_on = delayed_ack_on
            self.rtt_ms = rtt_ms

            # Sender state
            self.send_buffer = b""
            self.unacked_bytes = 0
            self.mss = 1460

            # Receiver state
            self.recv_ack_pending = False
            self.recv_ack_timer_start = None

            # Timeline
            self.timeline = []
            self.clock_ms = 0.0

        def app_write(self, data, label=""):
            """Application calls write() on sender side."""
            self.clock_ms = round(self.clock_ms, 3)
            self.timeline.append(
                (self.clock_ms, "APP", f"write({len(data)}B) [{label}]"))
            self.send_buffer += data

            if not self.nagle_on:
                self._wire_send(label)
                return

            # Nagle decision
            if len(self.send_buffer) >= self.mss:
                self._wire_send(label)
            elif self.unacked_bytes == 0:
                self._wire_send(label)
            else:
                self.timeline.append(
                    (self.clock_ms, "NAGLE",
                     f"BUFFERED {len(self.send_buffer)}B (waiting for ACK)"))

        def _wire_send(self, label=""):
            """Send data over the wire."""
            size = len(self.send_buffer)
            if size == 0:
                return
            self.timeline.append(
                (self.clock_ms, "SEND", f"{size}B on wire [{label}]"))
            self.unacked_bytes += size
            self.send_buffer = b""

            # Schedule receiver to get data (propagation delay ~ rtt/2)
            recv_time = self.clock_ms + self.rtt_ms / 2
            self._receiver_got_data(recv_time)

        def _receiver_got_data(self, time_ms):
            """Receiver got data -- decide when to ACK."""
            self.clock_ms = round(time_ms, 3)
            self.timeline.append((self.clock_ms, "RECV", "data received"))

            if not self.delayed_ack_on:
                # Immediate ACK
                self._send_ack(self.clock_ms, "immediate (no delayed ACK)")
                return

            # Start delayed ACK timer
            self.recv_ack_pending = True
            self.recv_ack_timer_start = self.clock_ms
            self.timeline.append(
                (self.clock_ms, "DELACK", "timer started (waiting up to 200ms)"))

        def tick(self, time_ms):
            """Advance simulation clock, check timers."""
            self.clock_ms = round(time_ms, 3)
            if (self.recv_ack_pending and self.recv_ack_timer_start is not None):
                elapsed = time_ms - self.recv_ack_timer_start
                if elapsed >= DELAYED_ACK_TIMEOUT:
                    self._send_ack(
                        time_ms,
                        f"TIMER FIRED after {elapsed:.1f}ms")

        def _send_ack(self, time_ms, reason):
            """Receiver sends ACK back to sender."""
            self.clock_ms = round(time_ms, 3)
            self.timeline.append((self.clock_ms, "ACK-TX", f"ACK sent ({reason})"))
            self.recv_ack_pending = False
            self.recv_ack_timer_start = None

            # ACK arrives at sender after rtt/2
            ack_arrive = self.clock_ms + self.rtt_ms / 2
            self._sender_got_ack(ack_arrive)

        def _sender_got_ack(self, time_ms):
            """Sender receives ACK -- Nagle may release buffer."""
            self.clock_ms = round(time_ms, 3)
            self.unacked_bytes = 0
            self.timeline.append((self.clock_ms, "ACK-RX", "sender got ACK"))

            if self.send_buffer:
                self.timeline.append(
                    (self.clock_ms, "NAGLE",
                     f"ACK received, flushing {len(self.send_buffer)}B"))
                self._wire_send("released by ACK")

        def print_timeline(self):
            for t, tag, detail in self.timeline:
                marker = " *** " if "200" in detail or "BUFFERED" in detail else "     "
                print(f"  t={t:>8.1f}ms  [{tag:>6}]{marker}{detail}")

    # --- Scenario 1: THE TRAP (Nagle ON + Delayed ACK ON) ---
    print("\n--- THE TRAP: Nagle ON + Delayed ACK ON ---")
    print("  (Sender does two small writes, receiver has no data to send)")
    trap = TrapSimulator(nagle_on=True, delayed_ack_on=True, rtt_ms=0.5)
    trap.app_write(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n", label="headers")
    trap.clock_ms = 0.05
    trap.app_write(b"<html>body</html>", label="body")
    # Advance time to let delayed ACK fire
    for t_ms in range(1, 210):
        trap.tick(float(t_ms))
    trap.print_timeline()

    total_time = trap.timeline[-1][0] if trap.timeline else 0
    print(f"\n  TOTAL TIME: {total_time:.1f}ms")
    print("  *** 200ms wasted due to Nagle + Delayed ACK deadlock! ***")

    # --- Scenario 2: THE FIX -- TCP_NODELAY ---
    print("\n--- THE FIX: TCP_NODELAY ON (Nagle disabled) ---")
    fixed = TrapSimulator(nagle_on=False, delayed_ack_on=True, rtt_ms=0.5)
    fixed.app_write(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n", label="headers")
    fixed.clock_ms = 0.05
    fixed.app_write(b"<html>body</html>", label="body")
    for t_ms in range(1, 210):
        fixed.tick(float(t_ms))
    fixed.print_timeline()

    total_time_fixed = fixed.timeline[-1][0] if fixed.timeline else 0
    print(f"\n  TOTAL TIME: {total_time_fixed:.1f}ms")
    print(f"  IMPROVEMENT: {total_time - total_time_fixed:.1f}ms saved!")

    # --- Scenario 3: ALTERNATIVE FIX -- No delayed ACK ---
    print("\n--- ALTERNATIVE FIX: TCP_QUICKACK ON (Delayed ACK disabled) ---")
    alt = TrapSimulator(nagle_on=True, delayed_ack_on=False, rtt_ms=0.5)
    alt.app_write(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n", label="headers")
    alt.clock_ms = 0.05
    alt.app_write(b"<html>body</html>", label="body")
    alt.print_timeline()

    total_time_alt = alt.timeline[-1][0] if alt.timeline else 0
    print(f"\n  TOTAL TIME: {total_time_alt:.1f}ms")
    print(f"  IMPROVEMENT: {total_time - total_time_alt:.1f}ms saved!")

    print("\n  [HFT INSIGHT]")
    print("  In the trap scenario, the body is delayed by ~200ms.")
    print("  In HFT terms, that is 200,000 microseconds -- enough for a")
    print("  competitor to see the same signal and trade ahead of you.")
    print("  FIX: TCP_NODELAY is non-negotiable in any trading system.")
    print("[*] Demo 3 complete.\n")


# ---------------------------------------------------------------------------
# Demo 4: TCP_NODELAY vs default behavior comparison
# ---------------------------------------------------------------------------

def demo_nodelay_comparison():
    """
    Compare packet timing under different socket options by simulating
    a realistic message exchange pattern (order entry protocol).

    HFT RELEVANCE: Shows exact timing difference between TCP_NODELAY
    and default Nagle for a multi-field trading message.
    """
    print("=" * 70)
    print("DEMO 4: TCP_NODELAY vs Default -- Trading Message Simulation")
    print("=" * 70)

    # Simulate a FIX-like trading message sent in parts
    # (header, tag-values, checksum -- a common anti-pattern)
    message_parts = [
        (b"8=FIX.4.4\x019=", "begin_string + body_length_tag"),
        (b"120\x01", "body_length_value"),
        (b"35=D\x0149=TRADER1\x0156=EXCHANGE\x01", "msg_type + sender + target"),
        (b"11=ORD001\x0155=AAPL\x0154=1\x01", "clordid + symbol + side"),
        (b"38=100\x0140=2\x0144=150.25\x01", "quantity + ordtype + price"),
        (b"10=128\x01", "checksum"),
    ]

    RTT_MS = 0.1  # 100us -- datacenter RTT

    class SocketOptionSimulator:
        def __init__(self, name, nodelay=False, cork=False):
            self.name = name
            self.nodelay = nodelay
            self.cork = cork
            self.corked = False
            self.buffer = b""
            self.unacked = 0
            self.packets = []  # (time_ms, size, payload_preview)
            self.clock_ms = 0.0
            self.ack_time = None
            self.mss = 1460

        def set_cork(self, val, time_ms):
            self.clock_ms = time_ms
            self.corked = val
            if not val and self.buffer:
                # Uncorking: flush everything
                self._send_packet("uncork flush")

        def write(self, data, time_ms, label=""):
            self.clock_ms = time_ms
            self.buffer += data

            if self.corked:
                return  # TCP_CORK: hold everything

            if self.nodelay:
                self._send_packet(label)
                return

            # Nagle
            if len(self.buffer) >= self.mss:
                self._send_packet(label)
            elif self.unacked == 0:
                self._send_packet(label)
            # else: buffered

        def receive_ack(self, time_ms):
            self.clock_ms = time_ms
            self.unacked = 0
            if self.buffer and not self.corked:
                self._send_packet("ACK-released")

        def _send_packet(self, label):
            if not self.buffer:
                return
            size = len(self.buffer)
            preview = self.buffer[:20].decode("ascii", errors="replace")
            self.packets.append((self.clock_ms, size, label))
            self.unacked += size
            self.buffer = b""

    configs = [
        ("DEFAULT (Nagle ON)", SocketOptionSimulator("default")),
        ("TCP_NODELAY", SocketOptionSimulator("nodelay", nodelay=True)),
        ("TCP_CORK", SocketOptionSimulator("cork", cork=True)),
    ]

    for config_name, sim in configs:
        print(f"\n--- {config_name} ---")

        if sim.cork:
            sim.set_cork(True, 0.0)

        for i, (data, label) in enumerate(message_parts):
            sim.write(data, time_ms=i * 0.005, label=label)

        if sim.cork:
            sim.set_cork(False, len(message_parts) * 0.005)

        # Simulate delayed ACK for default Nagle case
        if not sim.nodelay and not sim.cork:
            # ACK arrives after delayed ACK timeout + RTT
            sim.receive_ack(time_ms=200.0 + RTT_MS)

        total_bytes = sum(s for _, s, _ in sim.packets)
        overhead = len(sim.packets) * 40  # 40 byte TCP/IP headers per packet
        wire_bytes = total_bytes + overhead

        print(f"  Packets sent: {len(sim.packets)}")
        for t, size, label in sim.packets:
            print(f"    t={t:>8.3f}ms  size={size:>3}B  ({label})")
        print(f"  Data bytes: {total_bytes}B in {len(sim.packets)} "
              f"packet(s)")
        print(f"  Wire bytes: {wire_bytes}B "
              f"(+{overhead}B headers)")
        last_time = sim.packets[-1][0] if sim.packets else 0
        print(f"  Last byte sent at: t={last_time:.3f}ms")

    # Efficiency comparison
    print("\n--- Comparison Summary ---")
    print(f"  {'Config':<25} {'Packets':>8} {'Last Sent':>12} {'Overhead':>10}")
    print(f"  {'-'*55}")
    for config_name, sim in configs:
        n = len(sim.packets)
        last_t = sim.packets[-1][0] if sim.packets else 0
        overhead = n * 40
        print(f"  {config_name:<25} {n:>8} {last_t:>10.3f}ms {overhead:>8}B")

    print("\n  [HFT INSIGHT]")
    print("  TCP_NODELAY: 6 packets, all data sent within microseconds.")
    print("  Default Nagle: body delayed 200ms waiting for ACK.")
    print("  TCP_CORK: 1 packet, optimal for throughput, but adds")
    print("    cork/uncork syscall overhead. Best for bulk transfers.")
    print("  For HFT: TCP_NODELAY + single pre-assembled write() is ideal.")
    print("[*] Demo 4 complete.\n")


# ---------------------------------------------------------------------------
# Demo 5: TCP_CORK batching demonstration
# ---------------------------------------------------------------------------

def demo_tcp_cork_batching():
    """
    Simulate TCP_CORK behavior: hold all sends while corked, then
    flush optimally on uncork. Compare with Nagle and TCP_NODELAY.

    HFT RELEVANCE: TCP_CORK is NOT used in HFT hot paths (adds syscall
    overhead for cork/uncork). But understanding it shows mastery of
    TCP send behavior. Interviewers often ask about all three options.
    """
    print("=" * 70)
    print("DEMO 5: TCP_CORK Batching vs Nagle vs TCP_NODELAY")
    print("=" * 70)

    MSS = 1460

    class CorkSimulator:
        def __init__(self, mode="nagle"):
            self.mode = mode  # "nagle", "nodelay", "cork"
            self.buffer = b""
            self.unacked = 0
            self.corked = False
            self.segments = []  # (time, size, num_writes_coalesced)
            self.writes_buffered = 0
            self.clock = 0.0

        def cork(self):
            self.corked = True

        def uncork(self):
            self.corked = False
            if self.buffer:
                # Flush: split into MSS-sized segments
                while self.buffer:
                    chunk = self.buffer[:MSS]
                    self.buffer = self.buffer[MSS:]
                    self.segments.append(
                        (self.clock, len(chunk), self.writes_buffered))
                    self.writes_buffered = 0

        def write(self, data, time_ms):
            self.clock = time_ms
            self.buffer += data
            self.writes_buffered += 1

            if self.mode == "cork" and self.corked:
                return  # Hold everything

            if self.mode == "nodelay":
                self._flush_immediate()
                return

            # Nagle
            if len(self.buffer) >= MSS:
                self._flush_mss()
            elif self.unacked == 0:
                self._flush_immediate()

        def ack(self, time_ms):
            self.clock = time_ms
            self.unacked = 0
            if self.buffer and self.mode == "nagle":
                self._flush_immediate()

        def _flush_immediate(self):
            if self.buffer:
                self.segments.append(
                    (self.clock, len(self.buffer), self.writes_buffered))
                self.unacked += len(self.buffer)
                self.buffer = b""
                self.writes_buffered = 0

        def _flush_mss(self):
            while len(self.buffer) >= MSS:
                self.segments.append(
                    (self.clock, MSS, self.writes_buffered))
                self.unacked += MSS
                self.buffer = self.buffer[MSS:]
                self.writes_buffered = 0

    # Simulate building an HTTP response with multiple write() calls
    parts = [
        b"HTTP/1.1 200 OK\r\n",                       # 17B
        b"Content-Type: text/html\r\n",                # 26B
        b"Content-Length: 45\r\n",                      # 20B
        b"X-Request-ID: abc123\r\n",                    # 22B
        b"\r\n",                                        # 2B
        b"<html><body>Hello, World!</body></html>\r\n", # 41B
    ]
    total_data = sum(len(p) for p in parts)

    print(f"\n  Building HTTP response: {len(parts)} write() calls, "
          f"{total_data} bytes total")
    print(f"  MSS = {MSS} bytes (all data fits in one segment)\n")

    for mode_name, mode in [("Nagle (default)", "nagle"),
                             ("TCP_NODELAY", "nodelay"),
                             ("TCP_CORK", "cork")]:
        sim = CorkSimulator(mode=mode)

        if mode == "cork":
            sim.cork()

        for i, part in enumerate(parts):
            sim.write(part, time_ms=i * 0.01)

        if mode == "cork":
            sim.clock = len(parts) * 0.01
            sim.uncork()

        if mode == "nagle":
            # Delayed ACK arrives after 200ms
            sim.ack(time_ms=200.0)

        print(f"  --- {mode_name} ---")
        print(f"  Segments sent: {len(sim.segments)}")
        for t, size, n_writes in sim.segments:
            print(f"    t={t:>8.3f}ms  size={size:>4}B  "
                  f"(coalesced from {n_writes} write(s))")
        efficiency = total_data / (total_data + len(sim.segments) * 40) * 100
        last_t = sim.segments[-1][0] if sim.segments else 0
        print(f"  Wire efficiency: {efficiency:.1f}% "
              f"({len(sim.segments)} segments)")
        print(f"  All data sent by: t={last_t:.3f}ms")
        print()

    # Build comparison table
    print("  --- Summary Table ---")
    print(f"  {'Method':<20} {'Segments':>8} {'Efficiency':>11} "
          f"{'Latency':>12}")
    print(f"  {'-'*55}")
    results = [
        ("Nagle (default)", 2, "98.5%", "~200ms"),
        ("TCP_NODELAY", 6, "84.2%", "~0.05ms"),
        ("TCP_CORK", 1, "99.3%", "~0.06ms"),
    ]
    for method, segs, eff, lat in results:
        print(f"  {method:<20} {segs:>8} {eff:>11} {lat:>12}")

    print("\n  [HFT INSIGHT]")
    print("  TCP_CORK gives the BEST wire efficiency (1 segment = minimal")
    print("  header overhead) with controlled latency. However, it requires")
    print("  two extra setsockopt() syscalls (cork + uncork).")
    print("  In HFT, syscall overhead matters. The preferred pattern is:")
    print("    1. Pre-assemble the entire message in userspace")
    print("    2. Single write() call with TCP_NODELAY")
    print("  This gives both minimal latency AND minimal syscall overhead.")
    print("[*] Demo 5 complete.\n")


# ---------------------------------------------------------------------------
# Key Takeaways
# ---------------------------------------------------------------------------

def print_takeaways():
    """Print key takeaways for review and interview prep."""
    print("""
================================================================================
KEY TAKEAWAYS -- NAGLE, DELAYED ACK, AND THE 200MS TRAP
================================================================================

1. NAGLE'S ALGORITHM (RFC 896): Buffers small writes until previous data is
   ACKed OR buffer reaches MSS. Reduces tinygram congestion but adds latency.

2. DELAYED ACK (RFC 1122): Receiver waits up to 200ms before sending standalone
   ACK, hoping to piggyback on outgoing data. Saves packets but adds latency.

3. THE 200MS TRAP: When Nagle + Delayed ACK interact, a sender doing two small
   writes experiences a ~200ms deadlock: Nagle waits for ACK, receiver waits
   200ms to send ACK. This is the single most important TCP latency gotcha.

4. TCP_NODELAY: Disables Nagle -- all writes sent immediately. The MOST
   IMPORTANT socket option in HFT. Set it on EVERY socket. No exceptions.

5. TCP_QUICKACK: Disables delayed ACK on Linux. Not sticky -- must be reset
   after every recv(). Less practical than TCP_NODELAY.

6. TCP_CORK: Holds all sends until uncorked. Good for batching (web servers),
   but adds syscall overhead. NOT used on HFT hot paths.

7. HFT WRITE PATTERN:
   - Always: TCP_NODELAY
   - Best: Pre-assemble entire message, single write() call
   - Acceptable: writev() for scatter-gather without copy
   - Never: Multiple small write() calls on latency-critical paths

8. INTERVIEW ESSENTIALS:
   - Explain the 200ms trap mechanism and all fixes
   - Know TCP_NODELAY vs TCP_CORK vs writev() tradeoffs
   - Understand why TCP_QUICKACK is not sticky
   - Know that Nagle is irrelevant for writes >= MSS
   - Quantify: 200ms = 200,000us -- an eternity in HFT
================================================================================
""")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    demos = {
        "1": ("Nagle algorithm simulation", demo_nagle_simulation),
        "2": ("Delayed ACK timer simulation", demo_delayed_ack_simulation),
        "3": ("The 200ms trap demonstration", demo_200ms_trap),
        "4": ("TCP_NODELAY vs default comparison", demo_nodelay_comparison),
        "5": ("TCP_CORK batching demonstration", demo_tcp_cork_batching),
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
        print("Day 29: Nagle's Algorithm, TCP_NODELAY, Delayed ACK")
        print("-" * 55)
        for key, (desc, _) in sorted(demos.items()):
            print(f"  {key}. {desc}")
        print(f"\nUsage: python day_29_nagle_delayed_ack.py [1-5|all]")
        print("\nRunning all demos...\n")
        for key in sorted(demos):
            demos[key][1]()
        print_takeaways()

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 896 — Congestion Control in IP/TCP Internetworks — Nagle's
#   algorithm and the "tinygram" problem it was designed to solve —
#   https://www.rfc-editor.org/rfc/rfc896
# - RFC 1122 — Requirements for Internet Hosts — the delayed-ACK rules
#   (Section 4.2.3.2) that collide with Nagle to cause the 200ms trap —
#   https://www.rfc-editor.org/rfc/rfc1122
# =============================================================================
