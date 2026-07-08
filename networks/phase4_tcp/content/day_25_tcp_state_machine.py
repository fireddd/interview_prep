"""
Day 25: TCP State Machine
==========================
Topics Covered:
    1. The 11 TCP states and their meanings
    2. State transition diagram (complete)
    3. Normal connection open (three-way handshake) transitions
    4. Normal connection close (four-way teardown) transitions
    5. Active close vs passive close
    6. TIME_WAIT state: purpose, duration (2*MSL), and implications
    7. TIME_WAIT assassination
    8. Simultaneous close (both sides send FIN)
    9. Half-close via shutdown(SHUT_WR)
    10. HFT implications: TIME_WAIT accumulation, SO_REUSEADDR, CLOSE_WAIT leaks

=============================================================================
SECTION 1: THE 11 TCP STATES
=============================================================================

Every TCP connection exists in exactly one of 11 states at any point in time.
These states are defined in RFC 793 and govern how the TCP stack processes
incoming segments and application requests.

    State           Description
    -----           -----------
    CLOSED          No connection exists. This is the fictional starting and
                    ending state -- no TCB (Transmission Control Block) exists.
    LISTEN          Server waiting for incoming SYN. Passive open has been
                    issued by the application (bind + listen).
    SYN_SENT        Client has sent SYN, waiting for SYN-ACK. Active open
                    has been issued (connect() called).
    SYN_RECEIVED    Server received SYN, sent SYN-ACK, waiting for final ACK
                    of the three-way handshake.
    ESTABLISHED     Connection is open. Data flows in both directions. This is
                    the steady-state for active connections.
    FIN_WAIT_1      Application has called close(). FIN has been sent, waiting
                    for ACK of the FIN or a FIN from the remote side.
    FIN_WAIT_2      Our FIN has been ACKed. Waiting for remote side's FIN.
                    The connection is half-closed (we can still receive).
    CLOSE_WAIT      Remote side has sent FIN (received by us). We ACKed it.
                    Waiting for our application to call close().
                    [HFT: CLOSE_WAIT accumulation = application bug, not closing
                    sockets after the remote end disconnects.]
    CLOSING         Both sides sent FIN simultaneously. We sent FIN, received
                    FIN (not ACK of our FIN yet). Rare in practice.
    LAST_ACK        We were in CLOSE_WAIT, our application called close(),
                    we sent FIN, waiting for the final ACK.
    TIME_WAIT       We have received the final FIN and sent ACK. RFC 793
                    defines the duration as 2*MSL, but Linux hardcodes it to
                    60 seconds (TCP_TIMEWAIT_LEN) -- it is NOT tunable, and
                    net.ipv4.tcp_fin_timeout does NOT control it (that governs
                    FIN_WAIT_2).
                    [HFT: TIME_WAIT accumulation on rapid reconnects to exchanges
                    can exhaust ephemeral ports and prevent new connections.]

=============================================================================
SECTION 2: TCP STATE TRANSITION DIAGRAM
=============================================================================

Complete TCP state machine showing all transitions:

                              +--------+  active open / SYN
                              | CLOSED |-----------------------------+
                              +--------+                             |
                         passive open |                              |
                                      v                              v
                              +--------+          +----------+
                              | LISTEN |          | SYN_SENT |
                              +--------+          +----------+
                           rcv SYN /   |          | rcv SYN-ACK / ACK
                        SYN,ACK        |          v
                                       |    +-----------+
                                       +--->|ESTABLISHED|<----+
                          +----------+      +-----------+     |
                          |SYN_RCVD  |----->      |           |
                          +----------+  rcv ACK   |           |
                             ^                    |           |
                             |              close / FIN       |
                    rcv SYN /|                    |           |
                    SYN,ACK  |                    v           |
                             |           +------------+      |
                             +-----------|  FIN_WAIT_1|      |
                                         +------------+      |
                                    rcv ACK /  |  rcv FIN /  |
                                    ---        |  ACK        |
                                    |          v             |
                             +------+    +---------+         |
                             |FIN_  |    | CLOSING |         |
                             |WAIT_2|    +---------+         |
                             +------+     rcv ACK /|         |
                            rcv FIN /     ---      |         |
                            ACK  |           |     |         |
                                 |           v     |         |
                                 |     +-----------+         |
                                 +---->| TIME_WAIT |         |
                                       +-----------+         |
                                       2*MSL timeout|        |
                                              |     |        |
                                              v     |        |
                                         +--------+ |        |
                                         | CLOSED |<+        |
                                         +--------+          |
                                                              |
                    PASSIVE CLOSE SIDE:                       |
                                                              |
                    ESTABLISHED --(rcv FIN / ACK)--> CLOSE_WAIT
                    CLOSE_WAIT  --(close / FIN)----> LAST_ACK
                    LAST_ACK    --(rcv ACK / --)---> CLOSED

    SIMPLIFIED NORMAL FLOWS:

    Active Open (Client):   CLOSED -> SYN_SENT -> ESTABLISHED
    Passive Open (Server):  CLOSED -> LISTEN -> SYN_RECEIVED -> ESTABLISHED

    Active Close:           ESTABLISHED -> FIN_WAIT_1 -> FIN_WAIT_2 -> TIME_WAIT -> CLOSED
    Passive Close:          ESTABLISHED -> CLOSE_WAIT -> LAST_ACK -> CLOSED

    Simultaneous Close:     ESTABLISHED -> FIN_WAIT_1 -> CLOSING -> TIME_WAIT -> CLOSED

=============================================================================
SECTION 3: TIME_WAIT DEEP DIVE
=============================================================================

WHY TIME_WAIT EXISTS (two reasons):

    1. RELIABLE TERMINATION: The final ACK from the active closer might be
       lost. If it is, the passive closer retransmits its FIN. The active
       closer must remain in TIME_WAIT to re-ACK this retransmitted FIN.
       Without TIME_WAIT, the active closer would have no TCB and would
       respond with RST, causing an error on the passive closer.

    2. OLD DUPLICATE PROTECTION: If a new connection is created with the
       same 4-tuple (src IP, src port, dst IP, dst port) immediately after
       close, old delayed segments from the previous connection could be
       mistakenly delivered to the new one. TIME_WAIT (2*MSL) ensures all
       old segments have expired from the network.

    Duration:  RFC 793 defines TIME_WAIT as 2 * MSL (Maximum Segment Lifetime).
               Linux does NOT derive it from MSL or any sysctl: it is hardcoded
               to 60 seconds (TCP_TIMEWAIT_LEN in include/net/tcp.h) and cannot
               be changed without recompiling the kernel.
               COMMON MISCONCEPTION: net.ipv4.tcp_fin_timeout (default 60s) does
               NOT control TIME_WAIT -- it controls how long an orphaned socket
               stays in FIN_WAIT_2. TIME_WAIT and FIN_WAIT_2 are different states.

    HFT IMPACT:
    - An HFT system connecting/disconnecting to exchange feeds rapidly can
      accumulate thousands of TIME_WAIT sockets, exhausting ephemeral ports
      (default range: 32768-60999 = ~28000 ports on Linux).
    - At 60s TIME_WAIT with ~28000 ports, max sustained reconnect rate to
      a single destination is ~470 connections/second before port exhaustion.

    MITIGATIONS:
    - SO_REUSEADDR: Allows bind() to succeed on a port in TIME_WAIT.
      Essential for servers that restart and need to re-bind quickly.
    - SO_REUSEPORT: Allows multiple sockets to bind to the same port.
    - tcp_tw_reuse (Linux): Allows reusing TIME_WAIT sockets for outbound
      connections if the timestamp is newer. Safe with TCP timestamps.
    - tcp_tw_recycle (removed in Linux 4.12): Was unsafe behind NAT.
    - Note: TIME_WAIT duration is fixed at 60s on Linux and is NOT tunable.
      Reducing tcp_fin_timeout does NOT shorten it (that only affects
      FIN_WAIT_2). Use SO_REUSEADDR / tcp_tw_reuse / pooling instead.

TIME_WAIT ASSASSINATION (RFC 1337):
    If a RST arrives for a connection in TIME_WAIT, some implementations
    immediately destroy the TCB and move to CLOSED. This "assassinates"
    the TIME_WAIT state, defeating its purpose. RFC 1337 recommends
    ignoring RSTs in TIME_WAIT. Linux follows this recommendation.

=============================================================================
SECTION 4: HALF-CLOSE AND SIMULTANEOUS CLOSE
=============================================================================

HALF-CLOSE:
    TCP is full-duplex. Each direction is closed independently. When an
    application calls shutdown(SHUT_WR), it sends a FIN but can still
    receive data. This is a half-close:

        Host A                          Host B
        shutdown(SHUT_WR)
        FIN ----->                      (rcv FIN, can still send)
             <----- ACK
             <----- data                (A can still receive)
             <----- data
             <----- FIN                 (B done sending)
        ACK ----->

    HFT usage: some exchange protocols use half-close as a signal that
    the client is done sending orders but still wants to receive fills.

SIMULTANEOUS CLOSE:
    Both sides call close() at the same time, crossing FINs:

        Host A                          Host B
        close()                         close()
        FIN ----->              <----- FIN
        (FIN_WAIT_1)                    (FIN_WAIT_1)
             <----- FIN
        ACK ----->              <----- ACK
        (CLOSING)                       (CLOSING)
             <----- ACK        ACK ----->
        (TIME_WAIT)                     (TIME_WAIT)

    Both sides end up in TIME_WAIT. This is rare but valid.

=============================================================================
SECTION 5: INTERVIEW Q&A
=============================================================================

Q1: What are the 11 TCP states? Walk through a normal connection lifecycle.
A1: CLOSED, LISTEN, SYN_SENT, SYN_RECEIVED, ESTABLISHED, FIN_WAIT_1,
    FIN_WAIT_2, CLOSE_WAIT, CLOSING, LAST_ACK, TIME_WAIT.
    Normal lifecycle:
      Open:  Client CLOSED->SYN_SENT->ESTABLISHED
             Server CLOSED->LISTEN->SYN_RECEIVED->ESTABLISHED
      Close: Active closer ESTABLISHED->FIN_WAIT_1->FIN_WAIT_2->TIME_WAIT->CLOSED
             Passive closer ESTABLISHED->CLOSE_WAIT->LAST_ACK->CLOSED

Q2: Why does TIME_WAIT last 2*MSL? What are the two reasons it exists?
A2: (1) To retransmit the final ACK if it was lost -- the passive closer will
    retransmit its FIN, and the active closer needs a TCB to re-ACK it.
    (2) To prevent old duplicate segments from a previous connection being
    delivered to a new connection with the same 4-tuple. 2*MSL ensures all
    old segments have expired (one MSL for the segment, one MSL for the reply).

Q3: You see 20,000 CLOSE_WAIT sockets on your HFT gateway. What is wrong?
A3: CLOSE_WAIT means the remote side sent FIN (the exchange disconnected us)
    but our application never called close() on those sockets. This is an
    APPLICATION BUG -- a socket leak. The fix is in the application code:
    ensure every received disconnect (read() returning 0) triggers a close().
    Unlike TIME_WAIT (which is normal and self-resolving), CLOSE_WAIT only
    clears when the application closes the socket or the process exits.

Q4: How do you handle TIME_WAIT accumulation on an HFT system that
    reconnects to exchange feeds hundreds of times per second?
A4: (1) Use SO_REUSEADDR on the socket before bind().
    (2) Enable net.ipv4.tcp_tw_reuse=1 (safe with TCP timestamps).
    (3) Use connection pooling to avoid creating/destroying connections.
    (4) Consider persistent connections instead of reconnecting.
    (5) Widen the ephemeral port range (net.ipv4.ip_local_port_range).
    (6) Note: you cannot shorten TIME_WAIT on Linux -- it is hardcoded to
        60s. tcp_fin_timeout only affects FIN_WAIT_2, not TIME_WAIT.

Q5: What is simultaneous close? What states does each side pass through?
A5: Both sides send FIN at the same time. Each side transitions:
    ESTABLISHED -> FIN_WAIT_1 -> CLOSING -> TIME_WAIT -> CLOSED.
    Both sides end up in TIME_WAIT. The CLOSING state only appears during
    simultaneous close -- it means "sent FIN, received FIN, waiting for
    ACK of our FIN."

Q6: Explain TIME_WAIT assassination. Why is it dangerous?
A6: If a RST arrives for a TIME_WAIT connection, some implementations
    immediately destroy the TCB. This defeats both purposes of TIME_WAIT:
    the final ACK can no longer be retransmitted, and old duplicates from
    the previous incarnation could corrupt a new connection with the same
    4-tuple. RFC 1337 recommends silently dropping RSTs in TIME_WAIT.
    Linux follows this recommendation. Some older systems do not.

Q7: How would you monitor TCP connection states on a production HFT system?
A7: Use `ss -s` for a summary of all states, or `ss -tan state time-wait`
    to count TIME_WAIT sockets specifically. For continuous monitoring:
    `ss -tan | awk '{print $1}' | sort | uniq -c | sort -rn` gives a
    breakdown by state. Alert on: (1) CLOSE_WAIT count > 0 (app bug),
    (2) TIME_WAIT count approaching ephemeral port range size,
    (3) SYN_SENT count spiking (connectivity issue to exchange).
"""

import struct
import time
from enum import Enum, auto
from collections import defaultdict


# =============================================================================
# TCP STATE MACHINE DEFINITIONS
# =============================================================================

class TCPState(Enum):
    CLOSED = auto()
    LISTEN = auto()
    SYN_SENT = auto()
    SYN_RECEIVED = auto()
    ESTABLISHED = auto()
    FIN_WAIT_1 = auto()
    FIN_WAIT_2 = auto()
    CLOSE_WAIT = auto()
    CLOSING = auto()
    LAST_ACK = auto()
    TIME_WAIT = auto()


class TCPEvent(Enum):
    # Application events
    ACTIVE_OPEN = auto()     # connect() call
    PASSIVE_OPEN = auto()    # listen() call
    SEND = auto()            # send() call
    CLOSE = auto()           # close() call
    TIMEOUT_2MSL = auto()    # TIME_WAIT timer expired

    # Segment arrivals
    RCV_SYN = auto()
    RCV_SYN_ACK = auto()
    RCV_ACK = auto()
    RCV_FIN = auto()
    RCV_RST = auto()


# Complete TCP state transition table
# Maps (current_state, event) -> (new_state, action_description)
STATE_TRANSITIONS = {
    # --- Connection establishment ---
    (TCPState.CLOSED, TCPEvent.ACTIVE_OPEN):
        (TCPState.SYN_SENT, "Send SYN"),
    (TCPState.CLOSED, TCPEvent.PASSIVE_OPEN):
        (TCPState.LISTEN, "Wait for SYN"),
    (TCPState.LISTEN, TCPEvent.RCV_SYN):
        (TCPState.SYN_RECEIVED, "Send SYN,ACK"),
    (TCPState.SYN_SENT, TCPEvent.RCV_SYN_ACK):
        (TCPState.ESTABLISHED, "Send ACK"),
    (TCPState.SYN_SENT, TCPEvent.RCV_SYN):
        (TCPState.SYN_RECEIVED, "Send SYN,ACK (simultaneous open)"),
    (TCPState.SYN_RECEIVED, TCPEvent.RCV_ACK):
        (TCPState.ESTABLISHED, "Connection established"),

    # --- Connection termination (active close) ---
    (TCPState.ESTABLISHED, TCPEvent.CLOSE):
        (TCPState.FIN_WAIT_1, "Send FIN"),
    (TCPState.FIN_WAIT_1, TCPEvent.RCV_ACK):
        (TCPState.FIN_WAIT_2, "Our FIN acknowledged"),
    (TCPState.FIN_WAIT_2, TCPEvent.RCV_FIN):
        (TCPState.TIME_WAIT, "Send ACK, start 2*MSL timer"),
    (TCPState.TIME_WAIT, TCPEvent.TIMEOUT_2MSL):
        (TCPState.CLOSED, "Delete TCB"),

    # --- Connection termination (passive close) ---
    (TCPState.ESTABLISHED, TCPEvent.RCV_FIN):
        (TCPState.CLOSE_WAIT, "Send ACK"),
    (TCPState.CLOSE_WAIT, TCPEvent.CLOSE):
        (TCPState.LAST_ACK, "Send FIN"),
    (TCPState.LAST_ACK, TCPEvent.RCV_ACK):
        (TCPState.CLOSED, "Delete TCB"),

    # --- Simultaneous close ---
    (TCPState.FIN_WAIT_1, TCPEvent.RCV_FIN):
        (TCPState.CLOSING, "Send ACK"),
    (TCPState.CLOSING, TCPEvent.RCV_ACK):
        (TCPState.TIME_WAIT, "Start 2*MSL timer"),

    # --- RST handling ---
    (TCPState.SYN_RECEIVED, TCPEvent.RCV_RST):
        (TCPState.LISTEN, "Return to LISTEN"),
    (TCPState.ESTABLISHED, TCPEvent.RCV_RST):
        (TCPState.CLOSED, "Connection reset, delete TCB"),
    # TIME_WAIT ignores RST per RFC 1337 (Linux behavior)
}


class TCPStateMachine:
    """Simulates a TCP endpoint's state transitions.

    HFT relevance: understanding the state machine is critical for diagnosing
    connection issues -- CLOSE_WAIT leaks, TIME_WAIT exhaustion, and stuck
    connections to exchange gateways.
    """

    def __init__(self, name="endpoint"):
        self.name = name
        self.state = TCPState.CLOSED
        self.history = [(TCPState.CLOSED, "Initial state", None)]

    def process_event(self, event):
        """Process a TCP event and transition to the new state."""
        key = (self.state, event)
        if key in STATE_TRANSITIONS:
            new_state, action = STATE_TRANSITIONS[key]
            old_state = self.state
            self.state = new_state
            self.history.append((new_state, action, event))
            return old_state, new_state, action
        else:
            return self.state, self.state, f"No transition for {event.name} in {self.state.name}"

    def get_history(self):
        return self.history


# =============================================================================
# DEMO 1: TCP State Machine Simulator
# =============================================================================

def demo_state_machine_simulator():
    """Interactive-style simulation of the TCP state machine with various
    event sequences. Shows how each event triggers a state transition."""
    print("=" * 60)
    print("DEMO 1: TCP State Machine Simulator")
    print("=" * 60)

    sm = TCPStateMachine("demo")

    events = [
        (TCPEvent.ACTIVE_OPEN, "Application calls connect()"),
        (TCPEvent.RCV_SYN_ACK, "Server responds with SYN-ACK"),
        (TCPEvent.CLOSE, "Application calls close()"),
        (TCPEvent.RCV_ACK, "Remote ACKs our FIN"),
        (TCPEvent.RCV_FIN, "Remote sends its FIN"),
        (TCPEvent.TIMEOUT_2MSL, "TIME_WAIT timer expires (60 seconds on Linux)"),
    ]

    print(f"\n  Starting state: {sm.state.name}")
    print(f"  {'Event':<25} {'Trigger':<35} {'Old State':<15} {'New State':<15} Action")
    print(f"  {'-'*25} {'-'*35} {'-'*15} {'-'*15} {'-'*30}")

    for event, trigger in events:
        old, new, action = sm.process_event(event)
        print(f"  {event.name:<25} {trigger:<35} {old.name:<15} {new.name:<15} {action}")

    # Demonstrate an invalid transition
    sm2 = TCPStateMachine("invalid")
    old, new, action = sm2.process_event(TCPEvent.RCV_FIN)
    print(f"\n  Invalid transition test:")
    print(f"  Sending RCV_FIN in CLOSED state -> {action}")
    print()


# =============================================================================
# DEMO 2: Normal Connection Lifecycle Walkthrough
# =============================================================================

def demo_normal_lifecycle():
    """Walk through a complete TCP connection from both client and server
    perspectives, showing every state transition in the handshake and teardown.

    HFT relevance: the three-way handshake adds 1 RTT of latency before data
    can flow. This is why persistent connections and TCP Fast Open matter.
    """
    print("=" * 60)
    print("DEMO 2: Normal Connection Lifecycle")
    print("=" * 60)

    client = TCPStateMachine("client")
    server = TCPStateMachine("server")

    steps = [
        # (who_acts, event, description, packet_sent)
        ("server", TCPEvent.PASSIVE_OPEN,  "Server calls listen()",           None),
        ("client", TCPEvent.ACTIVE_OPEN,   "Client calls connect()",          "SYN ->"),
        ("server", TCPEvent.RCV_SYN,       "Server receives SYN",            "<- SYN,ACK"),
        ("client", TCPEvent.RCV_SYN_ACK,   "Client receives SYN-ACK",        "ACK ->"),
        ("server", TCPEvent.RCV_ACK,       "Server receives ACK",            None),
        # -- data transfer happens here --
        ("client", TCPEvent.CLOSE,         "Client calls close()",            "FIN ->"),
        ("server", TCPEvent.RCV_FIN,       "Server receives FIN",            "<- ACK"),
        ("server", TCPEvent.CLOSE,         "Server calls close()",            "<- FIN"),
        ("client", TCPEvent.RCV_ACK,       "Client receives ACK of FIN",     None),
        ("client", TCPEvent.RCV_FIN,       "Client receives server's FIN",   "ACK ->"),
        ("server", TCPEvent.RCV_ACK,       "Server receives final ACK",      None),
        ("client", TCPEvent.TIMEOUT_2MSL,  "Client TIME_WAIT expires",       None),
    ]

    print(f"\n  {'Step':<4} {'Who':<8} {'Description':<35} {'Client State':<15} {'Server State':<15} {'Wire':<12}")
    print(f"  {'-'*4} {'-'*8} {'-'*35} {'-'*15} {'-'*15} {'-'*12}")

    for i, (who, event, desc, wire) in enumerate(steps, 1):
        if who == "client":
            client.process_event(event)
        else:
            server.process_event(event)

        wire_str = wire if wire else ""
        print(f"  {i:<4} {who:<8} {desc:<35} {client.state.name:<15} {server.state.name:<15} {wire_str:<12}")

    # HFT: Construct a SYN packet to show the actual bytes on the wire
    # during the three-way handshake
    print("\n  SYN packet bytes (three-way handshake, step 2):")
    src_port = 49152   # Ephemeral port
    dst_port = 4001    # Exchange gateway
    seq_num = 1000
    ack_num = 0
    data_offset = 5    # 5 * 4 = 20 bytes, no options
    flags = 0x02       # SYN flag
    window = 65535
    checksum = 0       # Placeholder
    urgent = 0

    # HFT note: data_offset_and_flags packing -- offset in upper nibble
    offset_and_flags = (data_offset << 12) | flags
    syn_header = struct.pack('!HHIIHHH',
                             src_port, dst_port, seq_num, ack_num,
                             offset_and_flags, window, checksum)
    # Urgent pointer as separate field
    syn_header += struct.pack('!H', urgent)

    print(f"    Raw bytes: {syn_header.hex()}")
    print(f"    Src port:  {src_port} (ephemeral)")
    print(f"    Dst port:  {dst_port} (exchange)")
    print(f"    Seq num:   {seq_num}")
    print(f"    Flags:     0x{flags:02x} (SYN)")
    print()


# =============================================================================
# DEMO 3: TIME_WAIT Analysis
# =============================================================================

def demo_time_wait_analysis():
    """Demonstrate TIME_WAIT implications for HFT systems.

    Simulates rapid connection cycling and shows how TIME_WAIT sockets
    accumulate, potentially exhausting ephemeral ports.
    """
    print("=" * 60)
    print("DEMO 3: TIME_WAIT Accumulation Analysis")
    print("=" * 60)

    # Simulate rapid connect/disconnect cycles
    # Linux fixes TIME_WAIT at 60s (TCP_TIMEWAIT_LEN) -- NOT 2*MSL, NOT tunable.
    TIME_WAIT_DURATION = 60   # seconds, hardcoded in the Linux kernel
    EPHEMERAL_LOW = 32768
    EPHEMERAL_HIGH = 60999
    TOTAL_PORTS = EPHEMERAL_HIGH - EPHEMERAL_LOW + 1

    print(f"\n  System parameters:")
    print(f"    TIME_WAIT duration:      {TIME_WAIT_DURATION} seconds (Linux TCP_TIMEWAIT_LEN, fixed)")
    print(f"    Ephemeral port range:    {EPHEMERAL_LOW}-{EPHEMERAL_HIGH}")
    print(f"    Total ephemeral ports:   {TOTAL_PORTS}")

    # Scenario: exchange feed handler reconnecting at various rates
    reconnect_rates = [10, 50, 100, 250, 500]

    print(f"\n  TIME_WAIT accumulation by reconnect rate:")
    print(f"  (assuming each connection to same destination IP:port)")
    print(f"  {'Rate (conn/s)':<16} {'TIME_WAIT sockets':<22} {'% of ports used':<18} {'Status'}")
    print(f"  {'-'*16} {'-'*22} {'-'*18} {'-'*20}")

    for rate in reconnect_rates:
        # Steady-state TIME_WAIT count = rate * TIME_WAIT_DURATION
        tw_count = rate * TIME_WAIT_DURATION
        pct_used = (tw_count / TOTAL_PORTS) * 100
        if pct_used >= 100:
            status = "PORT EXHAUSTION"
        elif pct_used >= 80:
            status = "CRITICAL"
        elif pct_used >= 50:
            status = "WARNING"
        else:
            status = "OK"
        print(f"  {rate:<16} {tw_count:<22} {pct_used:<18.1f} {status}")

    max_safe_rate = TOTAL_PORTS // TIME_WAIT_DURATION
    print(f"\n  Max sustainable rate (single dest): ~{max_safe_rate} conn/s")

    # Show socket option bytes for SO_REUSEADDR
    print(f"\n  Mitigation: SO_REUSEADDR socket option")
    print(f"    Python:   sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)")
    print(f"    C:        setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &optval, sizeof(optval));")

    # Show the TCP header with RST flag (TIME_WAIT assassination)
    print(f"\n  TIME_WAIT assassination -- RST packet that kills TIME_WAIT:")
    src_port = 4001
    dst_port = 49152
    seq_num = 2001
    ack_num = 0
    data_offset = 5
    rst_flag = 0x04   # RST
    window = 0
    checksum = 0
    urgent = 0

    offset_and_flags = (data_offset << 12) | rst_flag
    rst_header = struct.pack('!HHIIHHHH',
                             src_port, dst_port, seq_num, ack_num,
                             offset_and_flags, window, checksum, urgent)

    print(f"    RST header bytes: {rst_header.hex()}")
    print(f"    Flags:  0x{rst_flag:02x} (RST)")
    print(f"    Linux:  Ignores RST in TIME_WAIT (RFC 1337 compliant)")
    print(f"    Danger: Non-compliant stacks destroy TCB, enabling old duplicate delivery")
    print()


# =============================================================================
# DEMO 4: Simultaneous Close Scenario
# =============================================================================

def demo_simultaneous_close():
    """Simulate simultaneous close where both endpoints send FIN at the
    same time. Both end up in TIME_WAIT via the CLOSING state.

    HFT relevance: simultaneous close can happen during exchange
    maintenance windows when both sides initiate disconnect.
    """
    print("=" * 60)
    print("DEMO 4: Simultaneous Close Scenario")
    print("=" * 60)

    host_a = TCPStateMachine("host_a")
    host_b = TCPStateMachine("host_b")

    # Both start ESTABLISHED
    host_a.state = TCPState.ESTABLISHED
    host_a.history = [(TCPState.ESTABLISHED, "Start ESTABLISHED", None)]
    host_b.state = TCPState.ESTABLISHED
    host_b.history = [(TCPState.ESTABLISHED, "Start ESTABLISHED", None)]

    steps = [
        ("both",   TCPEvent.CLOSE,    TCPEvent.CLOSE,    "Both call close() -- FINs cross"),
        ("a_recv", TCPEvent.RCV_FIN,  None,              "Host A receives B's FIN"),
        ("b_recv", None,              TCPEvent.RCV_FIN,  "Host B receives A's FIN"),
        ("a_recv", TCPEvent.RCV_ACK,  None,              "Host A receives ACK of its FIN"),
        ("b_recv", None,              TCPEvent.RCV_ACK,  "Host B receives ACK of its FIN"),
        ("both",   TCPEvent.TIMEOUT_2MSL, TCPEvent.TIMEOUT_2MSL, "Both TIME_WAIT timers expire"),
    ]

    print(f"\n  {'Step':<5} {'Description':<45} {'Host A':<15} {'Host B':<15}")
    print(f"  {'-'*5} {'-'*45} {'-'*15} {'-'*15}")

    for i, (who, evt_a, evt_b, desc) in enumerate(steps, 1):
        if who == "both":
            if evt_a:
                host_a.process_event(evt_a)
            if evt_b:
                host_b.process_event(evt_b)
        elif who == "a_recv":
            host_a.process_event(evt_a)
        elif who == "b_recv":
            host_b.process_event(evt_b)

        print(f"  {i:<5} {desc:<45} {host_a.state.name:<15} {host_b.state.name:<15}")

    print(f"\n  Key observations:")
    print(f"    - Both sides pass through CLOSING (unique to simultaneous close)")
    print(f"    - Both sides end up in TIME_WAIT (doubling TIME_WAIT socket count)")
    print(f"    - CLOSING state is rarely seen in practice")

    # Show FIN packet structure
    print(f"\n  FIN packet header construction:")
    src_port = 49152
    dst_port = 4001
    seq_num = 5000
    ack_num = 3000
    data_offset = 5
    fin_ack_flags = 0x11  # FIN + ACK (typical: FIN is piggybacked with ACK)
    window = 32768
    checksum = 0
    urgent = 0

    offset_and_flags = (data_offset << 12) | fin_ack_flags
    fin_header = struct.pack('!HHIIHHHH',
                             src_port, dst_port, seq_num, ack_num,
                             offset_and_flags, window, checksum, urgent)

    print(f"    Raw bytes: {fin_header.hex()}")
    fields = struct.unpack('!HHIIHHHH', fin_header)
    print(f"    Parsed: src={fields[0]} dst={fields[1]} seq={fields[2]} ack={fields[3]}")
    flags_val = fields[4] & 0x3F
    flag_names = []
    if flags_val & 0x01: flag_names.append("FIN")
    if flags_val & 0x02: flag_names.append("SYN")
    if flags_val & 0x04: flag_names.append("RST")
    if flags_val & 0x08: flag_names.append("PSH")
    if flags_val & 0x10: flag_names.append("ACK")
    if flags_val & 0x20: flag_names.append("URG")
    print(f"    Flags:  0x{flags_val:02x} ({', '.join(flag_names)})")
    print()


# =============================================================================
# DEMO 5: Connection State Monitor (parse ss output format)
# =============================================================================

def demo_connection_state_monitor():
    """Parse simulated `ss -tan` output to count TCP connection states.

    HFT relevance: production monitoring of TCP states is critical.
    CLOSE_WAIT accumulation indicates application socket leaks.
    TIME_WAIT accumulation indicates rapid reconnect patterns.
    SYN_SENT spikes indicate connectivity issues to exchanges.
    """
    print("=" * 60)
    print("DEMO 5: Connection State Monitor")
    print("=" * 60)

    # Simulated ss -tan output from a production HFT gateway
    # Format: State  Recv-Q  Send-Q  Local Address:Port  Peer Address:Port
    ss_output = """State       Recv-Q  Send-Q  Local Address:Port     Peer Address:Port
LISTEN      0       128     0.0.0.0:4001           0.0.0.0:*
LISTEN      0       128     0.0.0.0:4002           0.0.0.0:*
ESTAB       0       0       10.1.1.100:49152       10.2.2.1:4001
ESTAB       0       0       10.1.1.100:49153       10.2.2.1:4001
ESTAB       0       0       10.1.1.100:49154       10.2.2.2:4001
ESTAB       0       1450    10.1.1.100:49155       10.2.2.2:4001
ESTAB       0       0       10.1.1.100:49156       10.2.2.3:9100
TIME-WAIT   0       0       10.1.1.100:49200       10.2.2.1:4001
TIME-WAIT   0       0       10.1.1.100:49201       10.2.2.1:4001
TIME-WAIT   0       0       10.1.1.100:49202       10.2.2.1:4001
TIME-WAIT   0       0       10.1.1.100:49203       10.2.2.1:4001
TIME-WAIT   0       0       10.1.1.100:49204       10.2.2.1:4001
TIME-WAIT   0       0       10.1.1.100:49205       10.2.2.2:4001
CLOSE-WAIT  0       0       10.1.1.100:49300       10.2.2.4:9200
CLOSE-WAIT  0       0       10.1.1.100:49301       10.2.2.4:9200
FIN-WAIT-2  0       0       10.1.1.100:49400       10.2.2.5:8080
SYN-SENT    0       1       10.1.1.100:49500       10.2.2.6:4001"""

    # ss uses hyphenated names; map to standard state names
    ss_state_map = {
        "LISTEN": "LISTEN",
        "ESTAB": "ESTABLISHED",
        "SYN-SENT": "SYN_SENT",
        "SYN-RECV": "SYN_RECEIVED",
        "FIN-WAIT-1": "FIN_WAIT_1",
        "FIN-WAIT-2": "FIN_WAIT_2",
        "TIME-WAIT": "TIME_WAIT",
        "CLOSE-WAIT": "CLOSE_WAIT",
        "LAST-ACK": "LAST_ACK",
        "CLOSING": "CLOSING",
    }

    # Parse the output
    state_counts = defaultdict(int)
    connections_by_state = defaultdict(list)
    lines = ss_output.strip().split('\n')

    for line in lines[1:]:  # Skip header
        parts = line.split()
        if len(parts) < 5:
            continue
        raw_state = parts[0]
        local_addr = parts[3]
        peer_addr = parts[4]
        state_name = ss_state_map.get(raw_state, raw_state)
        state_counts[state_name] += 1
        connections_by_state[state_name].append((local_addr, peer_addr))

    print(f"\n  TCP Connection State Summary:")
    print(f"  {'State':<20} {'Count':<8} {'Alert Level'}")
    print(f"  {'-'*20} {'-'*8} {'-'*30}")

    alert_rules = {
        "CLOSE_WAIT": (0, "CRITICAL -- application socket leak!"),
        "TIME_WAIT": (100, "WARNING if > 100, CRITICAL if > 1000"),
        "SYN_SENT": (5, "WARNING -- possible connectivity issue"),
        "ESTABLISHED": (0, "Normal -- active connections"),
        "LISTEN": (0, "Normal -- listening sockets"),
        "FIN_WAIT_2": (10, "WARNING if stuck -- possible half-open"),
    }

    total = 0
    for state_name in sorted(state_counts.keys()):
        count = state_counts[state_name]
        total += count
        threshold, msg = alert_rules.get(state_name, (0, ""))
        if state_name == "CLOSE_WAIT" and count > 0:
            alert = "*** ALERT: " + msg
        elif threshold > 0 and count > threshold:
            alert = "* " + msg
        else:
            alert = msg
        print(f"  {state_name:<20} {count:<8} {alert}")

    print(f"  {'TOTAL':<20} {total:<8}")

    # Identify CLOSE_WAIT peer for diagnostics
    if "CLOSE_WAIT" in connections_by_state:
        print(f"\n  CLOSE_WAIT connections (application bug -- not calling close()):")
        for local, peer in connections_by_state["CLOSE_WAIT"]:
            print(f"    {local} <-> {peer}")
        print(f"    Action: check application code for socket leak to {peer.rsplit(':', 1)[0]}")

    # Identify TIME_WAIT peer for pattern analysis
    if "TIME_WAIT" in connections_by_state:
        tw_peers = defaultdict(int)
        for local, peer in connections_by_state["TIME_WAIT"]:
            tw_peers[peer] += 1
        print(f"\n  TIME_WAIT connections by peer:")
        for peer, count in sorted(tw_peers.items(), key=lambda x: -x[1]):
            print(f"    {peer}: {count} sockets in TIME_WAIT")
        print(f"    Action: consider connection pooling or SO_REUSEADDR")

    # Show the useful ss commands for production monitoring
    print(f"\n  Useful monitoring commands:")
    print(f"    ss -s                              # Summary of all states")
    print(f"    ss -tan state time-wait | wc -l    # Count TIME_WAIT sockets")
    print(f"    ss -tan state close-wait           # List CLOSE_WAIT (always a bug)")
    print(f"    ss -tan '( sport = :4001 )'        # Filter by local port")
    print(f"    watch -n1 'ss -s'                  # Continuous monitoring")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 25: TCP STATE MACHINE")
    print("=" * 60 + "\n")

    demo_state_machine_simulator()
    demo_normal_lifecycle()
    demo_time_wait_analysis()
    demo_simultaneous_close()
    demo_connection_state_monitor()

    print("\n" + "=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. TCP has 11 states. Know the complete state machine diagram and be
       able to trace both normal and abnormal paths through it. The three
       critical paths: active open, active close, passive close.

    2. TIME_WAIT exists for two reasons: (a) reliable retransmission of
       the final ACK, and (b) preventing old duplicate segments from
       corrupting a new connection on the same 4-tuple. RFC duration is
       2*MSL, but Linux hardcodes it to 60 seconds (not tunable;
       tcp_fin_timeout controls FIN_WAIT_2, not this). By design, not a bug.

    3. CLOSE_WAIT accumulation is ALWAYS an application bug -- the remote
       side closed the connection but your code never called close().
       TIME_WAIT accumulation is normal but can exhaust ephemeral ports
       on rapid-reconnect HFT systems.

    4. Mitigations for TIME_WAIT: SO_REUSEADDR (servers), tcp_tw_reuse
       (clients, with TCP timestamps), connection pooling, persistent
       connections, wider ephemeral port range.

    5. Simultaneous close (both sides FIN at once) causes both endpoints
       to pass through CLOSING -> TIME_WAIT. The CLOSING state only
       appears in this scenario.

    6. For HFT production monitoring: watch CLOSE_WAIT (app bug),
       TIME_WAIT count vs ephemeral port range (capacity), SYN_SENT
       spikes (exchange connectivity), and Send-Q buildup (backpressure).
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 9293 — Transmission Control Protocol — the full 11-state diagram,
#   including TIME_WAIT (2*MSL) and the connection-close transitions —
#   https://www.rfc-editor.org/rfc/rfc9293
# - RFC 1337 — TIME-WAIT Assassination Hazards in TCP — how stray old
#   segments can prematurely kill TIME_WAIT, and the PAWS fix —
#   https://www.rfc-editor.org/rfc/rfc1337
# - Vincent Bernat — "Coping with the TCP TIME-WAIT state on busy Linux
#   servers" — practical TIME_WAIT tuning, SO_REUSEADDR, and myths —
#   https://vincent.bernat.ch/en/blog/2014-tcp-time-wait-state-linux
# =============================================================================
