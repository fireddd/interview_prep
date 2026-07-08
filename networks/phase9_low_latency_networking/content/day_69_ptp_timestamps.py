"""
================================================================================
  DAY 69 - PTP (IEEE 1588) PRECISION TIME PROTOCOL AND HARDWARE TIMESTAMPS
================================================================================

PTP (Precision Time Protocol, IEEE 1588) synchronizes clocks across a
network to sub-microsecond accuracy. For HFT, precise timestamps are
essential: regulatory requirements (MiFID II requires microsecond-level
timestamping), latency measurement, event ordering across distributed
systems, and arbitrage timing.

Hardware timestamping pushes timestamp capture into the NIC PHY layer,
eliminating software jitter and achieving nanosecond-level precision.

================================================================================
  WHY TIME MATTERS IN HFT
================================================================================

1. Regulatory compliance:
   - MiFID II: timestamps accurate to 1 microsecond for HFT firms
   - SEC Rule 613 (CAT): 50 ms (being tightened)
   - Must prove timestamp traceability to UTC

2. Latency measurement:
   - One-way delay = T_recv - T_send (requires synchronized clocks)
   - Without sync, you can only measure round-trip time
   - Clock drift of 1 ppm = 1 us/s -- unusable for ns-level measurement

3. Event ordering:
   - "Did our order arrive before the competitor's?"
   - Distributed systems need a common time base
   - Lamport clocks insufficient when physical ordering matters

4. Arbitrage timing:
   - Cross-exchange arbitrage windows: 1-100 us
   - Clock error > window = missed opportunities or rogue trades

================================================================================
  PTP vs NTP -- ACCURACY COMPARISON
================================================================================

  +------------------+---------------------------+-------------------------+
  | Protocol         | NTP                       | PTP (IEEE 1588)         |
  +------------------+---------------------------+-------------------------+
  | Typical accuracy | 1-10 ms (internet)        | 10-100 ns (with HW TS) |
  |                  | 100 us (LAN, best case)   | < 1 us (software only) |
  +------------------+---------------------------+-------------------------+
  | Timestamping     | Software only             | Hardware (PHY/MAC)      |
  +------------------+---------------------------+-------------------------+
  | Hierarchy        | Stratum (1-15)            | Master-Slave (BMCA)     |
  +------------------+---------------------------+-------------------------+
  | Transport        | UDP port 123              | UDP port 319/320        |
  |                  |                           | or L2 (Ethernet)        |
  +------------------+---------------------------+-------------------------+
  | Hardware support | None required             | PTP-aware NIC, switch   |
  +------------------+---------------------------+-------------------------+
  | Use case         | General purpose           | HFT, telecom, 5G       |
  +------------------+---------------------------+-------------------------+

  HFT requires PTP with hardware timestamping. NTP is insufficient.

================================================================================
  PTP MESSAGE EXCHANGE -- CLOCK SYNCHRONIZATION
================================================================================

  The core PTP exchange determines offset and delay between master and slave:

    Master                                Slave
    (Grandmaster Clock)                   (Ordinary Clock)
      |                                     |
      |------- Sync (T1) ----------------->|  T1 = master TX timestamp
      |                                     |  T2 = slave RX timestamp
      |------- Follow_Up (T1) ------------>|  (carries precise T1 if
      |                                     |   two-step mode)
      |                                     |
      |                                     |  Slave calculates:
      |                                     |    offset = T2 - T1 - delay
      |                                     |
      |<------ Delay_Req (T3) -------------|  T3 = slave TX timestamp
      |                                     |
      |------- Delay_Resp (T4) ----------->|  T4 = master RX timestamp
      |                                     |
      |                                     |  Now slave has T1,T2,T3,T4:
      |                                     |
      |                                     |  delay = ((T2-T1)+(T4-T3))/2
      |                                     |  offset = ((T2-T1)-(T4-T3))/2
      |                                     |
      |                                     |  Adjust local clock by offset

  Key formulas:
    Path delay    = ((T2 - T1) + (T4 - T3)) / 2
    Clock offset  = ((T2 - T1) - (T4 - T3)) / 2

  Assumptions:
    - Symmetric path delay (same delay in both directions)
    - If asymmetric (common in Ethernet due to buffering), error increases

================================================================================
  PTP CLOCK HIERARCHY AND BMCA
================================================================================

  PTP uses Best Master Clock Algorithm (BMCA) to elect the grandmaster:

    +-------------------+
    | GPS Receiver      |   <-- Stratum 1 source (UTC traceable)
    | (Grandmaster)     |
    +--------+----------+
             |
    +--------v----------+
    | PTP-aware Switch  |   <-- Boundary Clock (BC) or
    | (Boundary Clock)  |       Transparent Clock (TC)
    +--------+----------+
             |
      +------+------+
      |             |
  +---v---+    +----v--+
  | Slave |    | Slave |   <-- Ordinary Clocks
  | Clock |    | Clock |       (trading servers)
  +-------+    +-------+

  Clock types:
    Grandmaster (GM):  Source of time, usually GPS-disciplined
    Boundary Clock:    Has multiple PTP ports, relays sync per-segment
    Transparent Clock: Corrects residence time in switch, does not sync
    Ordinary Clock:    Single-port clock, typically an endpoint (server)

  BMCA selects grandmaster based on:
    1. Priority1 (configurable)
    2. Clock class (GPS=6, holdover=7, etc.)
    3. Clock accuracy
    4. Variance (stability)
    5. Priority2 (tiebreaker)
    6. Clock identity (MAC-based, final tiebreaker)

================================================================================
  HARDWARE vs SOFTWARE TIMESTAMPS
================================================================================

  Software Timestamp:
    +-------------------------------------------------------------------+
    |  Application                                                      |
    |    |                                                              |
    |    v                                                              |
    |  send()/recv()                                                    |
    |    |                                                              |
    |    v                                                              |
    |  Kernel: <-- SW TIMESTAMP HERE (kernel clock_gettime)             |
    |    |         Jitter: 1-50 us (scheduling, interrupts, caches)     |
    |    v                                                              |
    |  Driver                                                           |
    |    |                                                              |
    |    v                                                              |
    |  NIC (actual wire time is NOT captured)                           |
    +-------------------------------------------------------------------+

  Hardware Timestamp:
    +-------------------------------------------------------------------+
    |  Application                                                      |
    |    |                                                              |
    |    v                                                              |
    |  send()/recv()                                                    |
    |    |                                                              |
    |    v                                                              |
    |  Kernel / Driver                                                  |
    |    |                                                              |
    |    v                                                              |
    |  NIC PHY Layer: <-- HW TIMESTAMP HERE (NIC's PTP clock)          |
    |    |                Jitter: < 10 ns (crystal oscillator)          |
    |    v                                                              |
    |  Wire                                                             |
    +-------------------------------------------------------------------+

  The difference matters because software timestamps include variable
  kernel processing time (scheduling, interrupt coalescing, cache misses).
  Hardware timestamps capture the exact moment the packet crosses the
  PHY -- the closest point to the wire.

================================================================================
  SO_TIMESTAMPING -- LINUX SOCKET OPTION
================================================================================

  Linux provides SO_TIMESTAMPING for fine-grained timestamp control:

  Timestamp points:
    SOF_TIMESTAMPING_TX_SOFTWARE    Software TX timestamp
    SOF_TIMESTAMPING_TX_HARDWARE    Hardware TX timestamp (NIC PHY)
    SOF_TIMESTAMPING_RX_SOFTWARE    Software RX timestamp
    SOF_TIMESTAMPING_RX_HARDWARE    Hardware RX timestamp (NIC PHY)
    SOF_TIMESTAMPING_TX_SCHED       TX scheduled timestamp
    SOF_TIMESTAMPING_TX_ACK         TX ACK received timestamp

  Reporting flags:
    SOF_TIMESTAMPING_SOFTWARE       Report SW timestamps
    SOF_TIMESTAMPING_RAW_HARDWARE   Report HW timestamps

  Usage:
    setsockopt(fd, SOL_SOCKET, SO_TIMESTAMPING, flags)
    Timestamps arrive as ancillary data (cmsg) with recvmsg()

  Three timestamps returned per packet (struct scm_timestamping):
    ts[0]: Software timestamp
    ts[1]: Hardware timestamp (deprecated on some drivers)
    ts[2]: Raw hardware timestamp (preferred)

================================================================================
  CLOCK DOMAINS IN TRADING
================================================================================

    +-----------+     PTP      +-----------+     PTP      +-----------+
    |  Exchange |<------------>|  Network  |<------------>|  Trading  |
    |  Clock    |   fiber      |  Switch   |   fiber      |  Server   |
    | (GPS ref) |              | (BC/TC)   |              | (slave)   |
    +-----------+              +-----------+              +-----------+
         |                                                     |
    UTC traceable                                   Local PTP-synced clock
    (< 100 ns to UTC)                               (< 1 us to exchange)

  Clock domains in a trading system:
    1. Exchange timestamp (in market data / execution reports)
    2. NIC hardware clock (PTP-synced, PHY-level)
    3. System clock (CLOCK_REALTIME, disciplined by PTP via phc2sys)
    4. TSC (CPU timestamp counter, monotonic but not synced to wall clock)

  Mapping between domains:
    - phc2sys: synchronizes system clock to NIC PTP clock
    - ts2phc: synchronizes NIC PTP clock to PPS (pulse per second) input
    - cross-timestamping: correlates TSC <-> PHC at known points

  For HFT latency measurement:
    - Use NIC HW timestamps for network latency (most accurate)
    - Use CLOCK_MONOTONIC / TSC for application processing latency
    - Combine both for end-to-end measurement

================================================================================
  PTP MESSAGE TYPES
================================================================================

  Event Messages (timestamped by hardware):
    Sync          Master -> Slave    Carries T1 (one-step) or triggers it
    Delay_Req     Slave -> Master    Slave measures T3
    Pdelay_Req    Peer -> Peer       Peer delay measurement (P2P mode)
    Pdelay_Resp   Peer -> Peer       Response to Pdelay_Req

  General Messages (NOT timestamped):
    Follow_Up     Master -> Slave    Carries T1 for two-step clocks
    Delay_Resp    Master -> Slave    Carries T4
    Announce      Master -> All      BMCA election, clock quality
    Signaling     Any                Negotiation (unicast, intervals)
    Management    Any                Configuration, monitoring

  One-Step vs Two-Step:
    One-step: Sync message itself contains T1 (written by HW on TX)
    Two-step: Sync sent first, Follow_Up carries T1 afterward
    One-step is better (lower jitter) but needs HW support for inline TS

================================================================================
  INTERVIEW Q&A
================================================================================

Q1: Why is NTP insufficient for HFT, and what does PTP provide instead?
A1: NTP achieves 1-10 ms accuracy (internet) or ~100 us on LAN. HFT
    requires microsecond or sub-microsecond accuracy for: regulatory
    compliance (MiFID II mandates 1 us for HFT), one-way latency
    measurement, and cross-exchange event ordering. PTP with hardware
    timestamping achieves 10-100 ns accuracy because timestamps are
    captured at the NIC PHY layer, eliminating kernel jitter entirely.

Q2: Explain the four PTP timestamps T1-T4 and how offset is calculated.
A2: T1 = master sends Sync (master's TX timestamp). T2 = slave receives
    Sync (slave's RX timestamp). T3 = slave sends Delay_Req (slave's TX
    timestamp). T4 = master receives Delay_Req (master's RX timestamp).
    Path delay = ((T2-T1) + (T4-T3)) / 2. Clock offset = ((T2-T1) -
    (T4-T3)) / 2. The slave adjusts its clock by subtracting the offset.
    This assumes symmetric path delay.

Q3: What is the difference between hardware and software timestamps?
A3: Software timestamps are taken by the kernel when the packet passes
    through the network stack -- subject to variable delays from scheduling,
    interrupt coalescing, and cache effects (jitter: 1-50 us). Hardware
    timestamps are captured by the NIC's PHY layer at the exact moment
    the packet crosses the wire (jitter: < 10 ns). For PTP, hardware
    timestamps are essential to achieve sub-microsecond synchronization.

Q4: What is SO_TIMESTAMPING and how would you use it in a trading system?
A4: SO_TIMESTAMPING is a Linux socket option that enables per-packet
    timestamps at various points (TX hardware, TX software, RX hardware,
    etc.). In a trading system, you enable SOF_TIMESTAMPING_RX_HARDWARE
    and SOF_TIMESTAMPING_TX_HARDWARE, then read timestamps from ancillary
    data (cmsg) on recvmsg(). This gives you NIC-level TX/RX timestamps
    for every order and market data packet, enabling sub-microsecond
    latency measurement without specialized capture hardware.

Q5: Explain Boundary Clock vs Transparent Clock in a PTP network.
A5: A Boundary Clock (BC) terminates PTP on each port and runs its own
    clock synchronization -- it is a full PTP slave on the upstream port
    and a master on downstream ports. Each segment is independently
    synchronized. A Transparent Clock (TC) does NOT synchronize its own
    clock -- it measures the residence time (how long the packet was in
    the switch) and adds a correction field to PTP messages. TCs are
    simpler but BCs provide better isolation of jitter between segments.

Q6: What happens if path delay is asymmetric in PTP?
A6: The PTP offset formula assumes symmetric delay. If the forward path
    takes 100 ns and the reverse takes 200 ns, the calculated delay is
    150 ns (average), but the actual offset has a 50 ns error. In HFT
    networks, asymmetry comes from different cable lengths, switch port
    buffering, and traffic patterns. Mitigation: use Transparent Clocks
    (corrects switch residence time), measure asymmetry statically and
    configure correction, or use PTP profiles that support asymmetry
    correction (e.g., ITU-T G.8275.1).

Q7: How does phc2sys work and why is it needed?
A7: phc2sys synchronizes the Linux system clock (CLOCK_REALTIME) to the
    NIC's PTP Hardware Clock (PHC). The NIC's PHC is synced to the PTP
    grandmaster, but the system clock runs independently. phc2sys reads
    the PHC, compares to the system clock, and applies corrections via
    clock_adjtime(). Without phc2sys, only packets get accurate timestamps;
    with it, clock_gettime(CLOCK_REALTIME) is also PTP-accurate, which
    matters for application-level timestamping.

Q8: Describe the clock domains in an HFT system and how they relate.
A8: Four clock domains: (1) Exchange time -- the reference for trade
    timestamps, usually GPS-traceable. (2) NIC PHC -- PTP-synced to
    exchange via grandmaster chain, captures wire-level timestamps.
    (3) System clock -- synced to PHC via phc2sys, used by applications
    for clock_gettime(). (4) CPU TSC -- monotonic counter, not synced
    to wall clock, used for low-overhead interval measurement. For
    end-to-end latency: use NIC HW timestamps for network hops, TSC
    for application processing, and system clock for regulatory reporting.

================================================================================
"""

import socket
import struct
import time
import os
import select
import errno

# ---------------------------------------------------------------------------
#  PTP Constants (IEEE 1588)
# ---------------------------------------------------------------------------

PTP_EVENT_PORT = 319
PTP_GENERAL_PORT = 320
PTP_PRIMARY_MCAST = "224.0.1.129"
PTP_PDELAY_MCAST = "224.0.0.107"

# PTP message types
PTP_MSG_SYNC = 0x0
PTP_MSG_DELAY_REQ = 0x1
PTP_MSG_PDELAY_REQ = 0x2
PTP_MSG_PDELAY_RESP = 0x3
PTP_MSG_FOLLOW_UP = 0x8
PTP_MSG_DELAY_RESP = 0x9
PTP_MSG_PDELAY_RESP_FOLLOW_UP = 0xA
PTP_MSG_ANNOUNCE = 0xB
PTP_MSG_SIGNALING = 0xC
PTP_MSG_MANAGEMENT = 0xD

PTP_MSG_NAMES = {
    PTP_MSG_SYNC: "Sync",
    PTP_MSG_DELAY_REQ: "Delay_Req",
    PTP_MSG_PDELAY_REQ: "Pdelay_Req",
    PTP_MSG_PDELAY_RESP: "Pdelay_Resp",
    PTP_MSG_FOLLOW_UP: "Follow_Up",
    PTP_MSG_DELAY_RESP: "Delay_Resp",
    PTP_MSG_PDELAY_RESP_FOLLOW_UP: "Pdelay_Resp_Follow_Up",
    PTP_MSG_ANNOUNCE: "Announce",
    PTP_MSG_SIGNALING: "Signaling",
    PTP_MSG_MANAGEMENT: "Management",
}

# SO_TIMESTAMPING flags (Linux)
SOF_TIMESTAMPING_TX_HARDWARE = (1 << 0)
SOF_TIMESTAMPING_TX_SOFTWARE = (1 << 1)
SOF_TIMESTAMPING_RX_HARDWARE = (1 << 2)
SOF_TIMESTAMPING_RX_SOFTWARE = (1 << 3)
SOF_TIMESTAMPING_SOFTWARE = (1 << 4)
SOF_TIMESTAMPING_SYS_HARDWARE = (1 << 5)
SOF_TIMESTAMPING_RAW_HARDWARE = (1 << 6)
SOF_TIMESTAMPING_OPT_ID = (1 << 7)
SOF_TIMESTAMPING_TX_SCHED = (1 << 8)
SOF_TIMESTAMPING_TX_ACK = (1 << 9)

SO_TIMESTAMPING = 37  # Linux socket option number


def demo_ptp_offset_calculation():
    """
    DEMO 1: PTP clock offset and delay calculation.

    Simulates the four-timestamp PTP exchange (Sync, Follow_Up, Delay_Req,
    Delay_Resp) and calculates the clock offset and path delay.
    """
    print("=" * 70)
    print("DEMO 1: PTP Clock Offset and Delay Calculation")
    print("=" * 70)

    class PtpClock:
        """Simulates a PTP clock with configurable offset and drift."""
        def __init__(self, name, offset_ns=0, drift_ppb=0):
            self.name = name
            self.offset_ns = offset_ns  # offset from true time
            self.drift_ppb = drift_ppb  # parts per billion drift rate
            self.base_time = time.time_ns()
            self.corrections_applied = 0

        def now_ns(self):
            """Current time as seen by this clock."""
            elapsed = time.time_ns() - self.base_time
            drift = int(elapsed * self.drift_ppb / 1e9)
            return time.time_ns() + self.offset_ns + drift

        def adjust(self, correction_ns):
            """Apply a clock correction."""
            self.offset_ns -= correction_ns
            self.corrections_applied += 1

    # Scenario 1: Symmetric path delay
    print("\n  SCENARIO 1: Symmetric path delay")
    print("  Master -> Slave path delay: 500 ns")
    print("  Slave -> Master path delay: 500 ns")
    print("  True slave clock offset: +2000 ns (slave is 2 us ahead)")

    master = PtpClock("Master", offset_ns=0)
    slave = PtpClock("Slave", offset_ns=2000)

    path_delay_fwd = 500   # ns, master->slave
    path_delay_rev = 500   # ns, slave->master

    # Simulate PTP exchange
    t1 = master.now_ns()                          # Master sends Sync
    t2 = slave.now_ns() + path_delay_fwd          # Slave receives Sync
    # Master sends Follow_Up with T1
    t3 = slave.now_ns()                            # Slave sends Delay_Req
    t4 = master.now_ns() + path_delay_rev          # Master receives Delay_Req
    # Master sends Delay_Resp with T4

    calc_delay = ((t2 - t1) + (t4 - t3)) / 2
    calc_offset = ((t2 - t1) - (t4 - t3)) / 2

    print(f"\n  Timestamps:")
    print(f"    T1 (master TX Sync):      {t1}")
    print(f"    T2 (slave RX Sync):       {t2}")
    print(f"    T3 (slave TX Delay_Req):  {t3}")
    print(f"    T4 (master RX Delay_Req): {t4}")
    print(f"\n  Calculations:")
    print(f"    T2 - T1 = {t2 - t1} ns (includes offset + fwd delay)")
    print(f"    T4 - T3 = {t4 - t3} ns (includes -offset + rev delay)")
    print(f"    Calculated delay  = ((T2-T1) + (T4-T3)) / 2 = {calc_delay:.1f} ns")
    print(f"    Calculated offset = ((T2-T1) - (T4-T3)) / 2 = {calc_offset:.1f} ns")
    print(f"    True offset: ~2000 ns")

    # Scenario 2: Asymmetric path delay
    print("\n  SCENARIO 2: Asymmetric path delay")
    print("  Master -> Slave: 300 ns (short fiber)")
    print("  Slave -> Master: 700 ns (longer path through switch)")

    path_delay_fwd_asym = 300
    path_delay_rev_asym = 700

    t1_a = master.now_ns()
    t2_a = slave.now_ns() + path_delay_fwd_asym
    t3_a = slave.now_ns()
    t4_a = master.now_ns() + path_delay_rev_asym

    calc_delay_a = ((t2_a - t1_a) + (t4_a - t3_a)) / 2
    calc_offset_a = ((t2_a - t1_a) - (t4_a - t3_a)) / 2

    true_delay_avg = (path_delay_fwd_asym + path_delay_rev_asym) / 2
    asymmetry_error = (path_delay_rev_asym - path_delay_fwd_asym) / 2

    print(f"\n  Calculated delay:  {calc_delay_a:.1f} ns (true avg: {true_delay_avg} ns)")
    print(f"  Calculated offset: {calc_offset_a:.1f} ns")
    print(f"  Asymmetry error:   ~{asymmetry_error:.0f} ns")
    print(f"  (Asymmetry introduces {asymmetry_error:.0f} ns error in offset!)")

    # Scenario 3: Multi-iteration convergence
    print("\n  SCENARIO 3: Clock convergence over multiple Sync intervals")
    conv_slave = PtpClock("Slave", offset_ns=5000)  # 5 us initial offset
    conv_master = PtpClock("Master", offset_ns=0)
    path_ns = 500

    print(f"    Initial slave offset: {conv_slave.offset_ns} ns")
    for i in range(8):
        t1_c = conv_master.now_ns()
        t2_c = conv_slave.now_ns() + path_ns
        t3_c = conv_slave.now_ns()
        t4_c = conv_master.now_ns() + path_ns

        offset_c = ((t2_c - t1_c) - (t4_c - t3_c)) / 2

        # Apply correction with a servo filter (proportional, gain=0.5)
        correction = offset_c * 0.5
        conv_slave.adjust(correction)

        print(f"    Iteration {i + 1}: measured offset={offset_c:>8.1f} ns, "
              f"correction={correction:>8.1f} ns, "
              f"remaining offset={conv_slave.offset_ns:>8.1f} ns")

    print()


def demo_ptp_message_parser():
    """
    DEMO 2: PTP message header construction and parsing.

    Builds and parses PTP v2 message headers as they appear on the wire,
    covering all the fields relevant to time synchronization.
    """
    print("=" * 70)
    print("DEMO 2: PTP Message Header Construction and Parsing")
    print("=" * 70)

    def build_ptp_header(msg_type, domain=0, sequence_id=0,
                         clock_id=None, port_number=1,
                         timestamp_s=0, timestamp_ns=0,
                         correction_ns=0, flags=0):
        """
        Build a PTP v2 header (34 bytes).

        PTP Header Format:
          Byte 0:    transportSpecific (4 bits) | messageType (4 bits)
          Byte 1:    reserved (4 bits) | versionPTP (4 bits)
          Bytes 2-3: messageLength
          Byte 4:    domainNumber
          Byte 5:    reserved
          Bytes 6-7: flagField
          Bytes 8-15: correctionField (ns * 2^16, 8 bytes)
          Bytes 16-19: reserved
          Bytes 20-29: sourcePortIdentity (8 byte clockId + 2 byte port)
          Bytes 30-31: sequenceId
          Byte 32:   controlField
          Byte 33:   logMessageInterval
        """
        if clock_id is None:
            clock_id = os.urandom(8)

        # correctionField is in nanoseconds * 2^16
        correction_fixed = int(correction_ns * (1 << 16))

        header = struct.pack('!BBH',
                             (0 << 4) | (msg_type & 0x0F),  # transport + type
                             0x02,                           # PTP version 2
                             34)                             # header length
        header += struct.pack('!BB', domain, 0)              # domain, reserved
        header += struct.pack('!H', flags)                   # flags
        header += struct.pack('!q', correction_fixed)        # correction (8 bytes)
        header += b'\x00' * 4                                # reserved
        header += clock_id                                   # source clock identity
        header += struct.pack('!H', port_number)             # source port
        header += struct.pack('!H', sequence_id)             # sequence ID

        # Control field (deprecated but still present)
        control_map = {
            PTP_MSG_SYNC: 0, PTP_MSG_DELAY_REQ: 1,
            PTP_MSG_FOLLOW_UP: 2, PTP_MSG_DELAY_RESP: 3,
        }
        control = control_map.get(msg_type, 5)
        header += struct.pack('!Bb', control, 0)  # control, logMsgInterval

        return header

    def parse_ptp_header(data):
        """Parse a PTP v2 header."""
        if len(data) < 34:
            return None

        msg_type = data[0] & 0x0F
        version = data[1] & 0x0F
        msg_length = struct.unpack('!H', data[2:4])[0]
        domain = data[4]
        flags = struct.unpack('!H', data[6:8])[0]
        correction_raw = struct.unpack('!q', data[8:16])[0]
        correction_ns = correction_raw / (1 << 16)
        clock_id = data[20:28]
        port_number = struct.unpack('!H', data[28:30])[0]
        sequence_id = struct.unpack('!H', data[30:32])[0]

        return {
            "msg_type": msg_type,
            "msg_name": PTP_MSG_NAMES.get(msg_type, f"Unknown({msg_type})"),
            "version": version,
            "length": msg_length,
            "domain": domain,
            "flags": f"0x{flags:04x}",
            "correction_ns": correction_ns,
            "clock_id": clock_id.hex(),
            "port_number": port_number,
            "sequence_id": sequence_id,
        }

    # Build and parse various PTP messages
    test_messages = [
        ("Sync (from grandmaster)", {
            "msg_type": PTP_MSG_SYNC,
            "sequence_id": 42,
            "clock_id": bytes.fromhex("001122fffe334455"),
            "flags": 0x0200,  # two-step flag
        }),
        ("Follow_Up (carries T1)", {
            "msg_type": PTP_MSG_FOLLOW_UP,
            "sequence_id": 42,
            "clock_id": bytes.fromhex("001122fffe334455"),
        }),
        ("Delay_Req (from slave)", {
            "msg_type": PTP_MSG_DELAY_REQ,
            "sequence_id": 100,
            "clock_id": bytes.fromhex("aabbccfffe112233"),
        }),
        ("Delay_Resp (carries T4)", {
            "msg_type": PTP_MSG_DELAY_RESP,
            "sequence_id": 100,
            "clock_id": bytes.fromhex("001122fffe334455"),
        }),
        ("Announce (BMCA election)", {
            "msg_type": PTP_MSG_ANNOUNCE,
            "sequence_id": 1,
            "clock_id": bytes.fromhex("001122fffe334455"),
        }),
        ("Sync with TC correction", {
            "msg_type": PTP_MSG_SYNC,
            "sequence_id": 43,
            "correction_ns": 1250.5,  # switch residence time
        }),
    ]

    for name, params in test_messages:
        raw = build_ptp_header(**params)
        parsed = parse_ptp_header(raw)
        print(f"\n  {name}:")
        print(f"    Raw bytes ({len(raw)}): {raw.hex()}")
        for k, v in parsed.items():
            print(f"    {k:<18}: {v}")

    print()


def demo_hw_vs_sw_timestamp_jitter():
    """
    DEMO 3: Hardware vs software timestamp jitter comparison.

    Measures timestamp jitter using the system clock (simulating software
    timestamping) and analyzes the statistical properties relevant to PTP.
    """
    print("=" * 70)
    print("DEMO 3: Hardware vs Software Timestamp Jitter Analysis")
    print("=" * 70)

    # Measure software timestamp jitter
    iterations = 10000
    sw_deltas = []

    print(f"\n  Collecting {iterations} consecutive timestamps...")
    timestamps = []
    for _ in range(iterations + 1):
        timestamps.append(time.perf_counter_ns())

    for i in range(len(timestamps) - 1):
        delta = timestamps[i + 1] - timestamps[i]
        sw_deltas.append(delta)

    sw_deltas.sort()

    # Statistics
    mean_ns = sum(sw_deltas) / len(sw_deltas)
    median_ns = sw_deltas[len(sw_deltas) // 2]
    p99_ns = sw_deltas[int(len(sw_deltas) * 0.99)]
    p999_ns = sw_deltas[int(len(sw_deltas) * 0.999)]
    min_ns = sw_deltas[0]
    max_ns = sw_deltas[-1]
    jitter = max_ns - min_ns

    print(f"\n  Software Timestamp Statistics (perf_counter_ns):")
    print(f"    Samples:   {len(sw_deltas)}")
    print(f"    Mean:      {mean_ns:.1f} ns")
    print(f"    Median:    {median_ns} ns")
    print(f"    Min:       {min_ns} ns")
    print(f"    Max:       {max_ns} ns")
    print(f"    P99:       {p99_ns} ns")
    print(f"    P99.9:     {p999_ns} ns")
    print(f"    Jitter:    {jitter} ns (max - min)")

    # Distribution histogram
    print(f"\n  Distribution:")
    buckets = [50, 100, 200, 500, 1000, 5000, 10000, 50000]
    prev = 0
    for bucket in buckets:
        count = sum(1 for d in sw_deltas if prev <= d < bucket)
        pct = count / len(sw_deltas) * 100
        bar = '#' * int(pct / 2)
        if count > 0:
            print(f"    {prev:>6}-{bucket:<6} ns: {count:>6} ({pct:>5.1f}%) {bar}")
        prev = bucket
    count = sum(1 for d in sw_deltas if d >= buckets[-1])
    if count > 0:
        pct = count / len(sw_deltas) * 100
        print(f"    {buckets[-1]:>6}+      ns: {count:>6} ({pct:>5.1f}%)")

    # Compare with typical hardware timestamp jitter
    print(f"\n  Comparison with typical hardware timestamp jitter:")
    print(f"    {'Metric':<20} {'Software':>15} {'Hardware (typical)':>20}")
    print(f"    {'-' * 20} {'-' * 15} {'-' * 20}")
    print(f"    {'Mean delta':<20} {mean_ns:>12.1f} ns {'10-20':>17} ns")
    print(f"    {'Jitter (max-min)':<20} {jitter:>12} ns {'5-10':>17} ns")
    print(f"    {'P99':<20} {p99_ns:>12} ns {'25':>17} ns")

    print(f"\n  Impact on PTP synchronization:")
    print(f"    Software TS jitter of {jitter} ns directly adds to PTP error")
    print(f"    Hardware TS jitter of ~10 ns enables sub-100 ns PTP accuracy")
    print(f"    For HFT: always use SOF_TIMESTAMPING_RX_HARDWARE")

    print()


def demo_so_timestamping_setup():
    """
    DEMO 4: SO_TIMESTAMPING socket option configuration.

    Shows how to configure a socket for hardware and software timestamping,
    including the exact flag combinations used in HFT systems.
    """
    print("=" * 70)
    print("DEMO 4: SO_TIMESTAMPING Socket Configuration")
    print("=" * 70)

    # Define all SO_TIMESTAMPING flags
    flags = [
        ("SOF_TIMESTAMPING_TX_HARDWARE", SOF_TIMESTAMPING_TX_HARDWARE,
         "Capture TX timestamp at NIC PHY (hardware)"),
        ("SOF_TIMESTAMPING_TX_SOFTWARE", SOF_TIMESTAMPING_TX_SOFTWARE,
         "Capture TX timestamp in kernel (software)"),
        ("SOF_TIMESTAMPING_RX_HARDWARE", SOF_TIMESTAMPING_RX_HARDWARE,
         "Capture RX timestamp at NIC PHY (hardware)"),
        ("SOF_TIMESTAMPING_RX_SOFTWARE", SOF_TIMESTAMPING_RX_SOFTWARE,
         "Capture RX timestamp in kernel (software)"),
        ("SOF_TIMESTAMPING_SOFTWARE", SOF_TIMESTAMPING_SOFTWARE,
         "Report software timestamps in cmsg"),
        ("SOF_TIMESTAMPING_SYS_HARDWARE", SOF_TIMESTAMPING_SYS_HARDWARE,
         "Report HW timestamps in sys format (deprecated)"),
        ("SOF_TIMESTAMPING_RAW_HARDWARE", SOF_TIMESTAMPING_RAW_HARDWARE,
         "Report HW timestamps in raw format (preferred)"),
        ("SOF_TIMESTAMPING_OPT_ID", SOF_TIMESTAMPING_OPT_ID,
         "Attach socket-level ID to TX timestamps"),
        ("SOF_TIMESTAMPING_TX_SCHED", SOF_TIMESTAMPING_TX_SCHED,
         "Capture timestamp when pkt enters Qdisc"),
        ("SOF_TIMESTAMPING_TX_ACK", SOF_TIMESTAMPING_TX_ACK,
         "Capture timestamp when TCP ACK received"),
    ]

    print("\n  All SO_TIMESTAMPING flags:")
    for name, value, desc in flags:
        print(f"    {name:<40} 0x{value:04x}  {desc}")

    # Common configurations for HFT
    configs = [
        {
            "name": "HFT Market Data Receiver (HW timestamps)",
            "flags": SOF_TIMESTAMPING_RX_HARDWARE | SOF_TIMESTAMPING_RAW_HARDWARE,
            "purpose": "Timestamp incoming market data at NIC PHY",
        },
        {
            "name": "HFT Order Gateway (TX + RX HW timestamps)",
            "flags": (SOF_TIMESTAMPING_TX_HARDWARE |
                      SOF_TIMESTAMPING_RX_HARDWARE |
                      SOF_TIMESTAMPING_RAW_HARDWARE),
            "purpose": "Measure order send time and execution report receive time",
        },
        {
            "name": "Latency Monitor (all timestamps)",
            "flags": (SOF_TIMESTAMPING_TX_HARDWARE |
                      SOF_TIMESTAMPING_TX_SOFTWARE |
                      SOF_TIMESTAMPING_RX_HARDWARE |
                      SOF_TIMESTAMPING_RX_SOFTWARE |
                      SOF_TIMESTAMPING_SOFTWARE |
                      SOF_TIMESTAMPING_RAW_HARDWARE),
            "purpose": "Compare HW vs SW timestamps for latency analysis",
        },
        {
            "name": "TCP Order Flow (with TX ACK)",
            "flags": (SOF_TIMESTAMPING_TX_HARDWARE |
                      SOF_TIMESTAMPING_TX_ACK |
                      SOF_TIMESTAMPING_RX_HARDWARE |
                      SOF_TIMESTAMPING_RAW_HARDWARE |
                      SOF_TIMESTAMPING_SOFTWARE),
            "purpose": "Measure time from order send to TCP ACK",
        },
    ]

    print("\n  Common HFT timestamp configurations:")
    for config in configs:
        print(f"\n    Configuration: {config['name']}")
        print(f"    Purpose: {config['purpose']}")
        print(f"    Flags value: 0x{config['flags']:04x}")
        active = [name for name, val, _ in flags if config['flags'] & val]
        for a in active:
            print(f"      | {a}")

    # Attempt to create a socket and set SO_TIMESTAMPING
    print("\n  --- Attempting SO_TIMESTAMPING on UDP socket ---")
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        ts_flags = (SOF_TIMESTAMPING_RX_HARDWARE |
                    SOF_TIMESTAMPING_RAW_HARDWARE |
                    SOF_TIMESTAMPING_SOFTWARE)
        sock.setsockopt(socket.SOL_SOCKET, SO_TIMESTAMPING,
                        struct.pack('I', ts_flags))
        # Verify
        result = sock.getsockopt(socket.SOL_SOCKET, SO_TIMESTAMPING, 4)
        result_val = struct.unpack('I', result)[0]
        print(f"    SO_TIMESTAMPING set: 0x{ts_flags:04x}")
        print(f"    Readback: 0x{result_val:04x}")
        if result_val == ts_flags:
            print("    Verified: flags match")
        sock.close()
    except (OSError, AttributeError) as e:
        print(f"    SO_TIMESTAMPING not available: {e}")
        print("    (Expected on non-Linux or systems without HW timestamping)")

    # Show how timestamps arrive via recvmsg
    print("\n  --- How timestamps arrive via recvmsg() ---")
    print("""
    struct msghdr msg;
    struct cmsghdr *cmsg;
    char control[256];
    msg.msg_control = control;
    msg.msg_controllen = sizeof(control);

    recvmsg(fd, &msg, 0);

    for (cmsg = CMSG_FIRSTHDR(&msg); cmsg; cmsg = CMSG_NXTHDR(&msg, cmsg)) {
        if (cmsg->cmsg_level == SOL_SOCKET &&
            cmsg->cmsg_type == SO_TIMESTAMPING) {

            struct scm_timestamping *ts = (void *)CMSG_DATA(cmsg);
            // ts->ts[0] = software timestamp
            // ts->ts[1] = hardware timestamp (deprecated)
            // ts->ts[2] = raw hardware timestamp (USE THIS)
        }
    }
    """)

    print()


def demo_clock_domain_mapping():
    """
    DEMO 5: Clock domain mapping and cross-timestamping in HFT.

    Demonstrates how different clock sources relate and how to map
    timestamps between domains for end-to-end latency measurement.
    """
    print("=" * 70)
    print("DEMO 5: Clock Domain Mapping for HFT Latency Measurement")
    print("=" * 70)

    class ClockDomain:
        """Represents a clock domain with offset from UTC."""
        def __init__(self, name, offset_ns, jitter_ns, resolution_ns):
            self.name = name
            self.offset_ns = offset_ns
            self.jitter_ns = jitter_ns
            self.resolution_ns = resolution_ns
            self.synced_to = None

        def read_ns(self):
            """Simulate a clock read with jitter."""
            import random
            jitter = random.gauss(0, self.jitter_ns / 3)
            return time.time_ns() + self.offset_ns + int(jitter)

    # Define clock domains in an HFT system
    clocks = {
        "exchange": ClockDomain(
            "Exchange (GPS-disciplined)",
            offset_ns=0,  # reference
            jitter_ns=5,
            resolution_ns=1,
        ),
        "gm_gps": ClockDomain(
            "Grandmaster (local GPS)",
            offset_ns=10,  # ~10 ns from UTC
            jitter_ns=10,
            resolution_ns=1,
        ),
        "nic_phc": ClockDomain(
            "NIC PHC (PTP-synced)",
            offset_ns=50,  # ~50 ns from GM
            jitter_ns=20,
            resolution_ns=1,
        ),
        "sys_clock": ClockDomain(
            "System Clock (phc2sys)",
            offset_ns=200,  # ~200 ns from PHC
            jitter_ns=500,
            resolution_ns=1,
        ),
        "tsc": ClockDomain(
            "CPU TSC (monotonic only)",
            offset_ns=None,  # not synced to wall clock
            jitter_ns=1,
            resolution_ns=1,
        ),
    }

    print("\n  Clock domains in an HFT trading server:")
    print(f"  {'Domain':<30} {'Offset from UTC':>18} {'Jitter':>10} "
          f"{'Resolution':>12}")
    print(f"  {'-' * 30} {'-' * 18} {'-' * 10} {'-' * 12}")
    for name, clk in clocks.items():
        offset_str = f"{clk.offset_ns} ns" if clk.offset_ns is not None else "N/A"
        print(f"  {clk.name:<30} {offset_str:>18} "
              f"{clk.jitter_ns:>7} ns {clk.resolution_ns:>9} ns")

    # Synchronization chain
    print("\n  Synchronization chain:")
    print("""
    UTC (SI second)
     |
     +-- GPS satellites (< 10 ns)
          |
          +-- Local GPS receiver / Grandmaster (~10 ns from UTC)
               |
               +-- PTP (over Ethernet, via Boundary/Transparent clocks)
                    |
                    +-- NIC PHC (~50-100 ns from GM)
                         |
                         +-- phc2sys (system clock, ~200-500 ns from PHC)
                         |
                         +-- cross-timestamping (TSC correlation)
    """)

    # End-to-end latency measurement example
    print("  --- End-to-End Latency Measurement Example ---")
    print("""
    Exchange sends market data            Trading server receives

    Exchange HW TS: T_exch                NIC HW TS: T_nic_rx
    (in exchange report)                  (via SO_TIMESTAMPING)

    Network latency = T_nic_rx - T_exch
    (requires both clocks synced to same PTP grandmaster or GPS)
    """)

    # Simulate latency measurement
    import random
    random.seed(42)

    print("  Simulated one-way latency measurements (exchange -> server):")
    print(f"  {'Seq':>5} {'Exchange TS':>20} {'NIC RX TS':>20} "
          f"{'One-way (ns)':>15} {'Notes'}")
    print(f"  {'-' * 5} {'-' * 20} {'-' * 20} {'-' * 15} {'-' * 20}")

    latencies = []
    base_delay_ns = 2500  # 2.5 us base network delay

    for seq in range(1, 11):
        jitter = random.gauss(0, 100)  # 100 ns std dev jitter
        clock_error = random.gauss(0, 50)  # 50 ns clock sync error

        exchange_ts = time.time_ns()
        actual_delay = base_delay_ns + jitter
        nic_rx_ts = exchange_ts + actual_delay + clock_error

        measured = nic_rx_ts - exchange_ts
        latencies.append(measured)

        note = ""
        if abs(measured - base_delay_ns) > 200:
            note = "<-- jitter spike"

        print(f"  {seq:>5} {exchange_ts % 1_000_000_000:>20} "
              f"{int(nic_rx_ts) % 1_000_000_000:>20} "
              f"{measured:>12.0f} ns {note}")

    mean_lat = sum(latencies) / len(latencies)
    min_lat = min(latencies)
    max_lat = max(latencies)
    sorted_lat = sorted(latencies)
    p50_lat = sorted_lat[len(sorted_lat) // 2]

    print(f"\n  Latency statistics:")
    print(f"    Mean:   {mean_lat:.0f} ns")
    print(f"    Min:    {min_lat:.0f} ns")
    print(f"    Max:    {max_lat:.0f} ns")
    print(f"    Median: {p50_lat:.0f} ns")
    print(f"    Jitter: {max_lat - min_lat:.0f} ns")

    # phc2sys synchronization example
    print("\n  --- phc2sys Synchronization ---")
    print("  phc2sys reads NIC PHC and adjusts system clock:")
    phc_offset = 200  # ns, initial offset
    for i in range(6):
        correction = phc_offset * 0.7  # PI controller, proportional term
        phc_offset -= correction
        phc_offset += random.gauss(0, 5)  # measurement noise
        print(f"    Iteration {i + 1}: PHC-SYS offset = {phc_offset:>8.1f} ns, "
              f"correction = {correction:>8.1f} ns")

    print()


# ---------------------------------------------------------------------------
#  KEY TAKEAWAYS
# ---------------------------------------------------------------------------

KEY_TAKEAWAYS = """
================================================================================
  KEY TAKEAWAYS -- DAY 69: PTP AND HARDWARE TIMESTAMPS
================================================================================

1. PTP (IEEE 1588) synchronizes clocks to sub-microsecond accuracy using a
   four-timestamp exchange (T1-T4). The offset formula assumes symmetric
   path delay; asymmetry introduces error.

2. Hardware timestamps captured at the NIC PHY layer have < 10 ns jitter,
   vs 1-50 us for software timestamps. For HFT, always use
   SOF_TIMESTAMPING_RX_HARDWARE / SOF_TIMESTAMPING_TX_HARDWARE.

3. PTP clock hierarchy: Grandmaster (GPS) -> Boundary/Transparent Clocks ->
   Ordinary Clocks (servers). BMCA elects the best grandmaster based on
   clock quality metrics.

4. Four clock domains in HFT: Exchange clock, NIC PHC (PTP-synced), System
   clock (phc2sys), and CPU TSC (monotonic). End-to-end latency measurement
   requires mapping between these domains.

5. SO_TIMESTAMPING socket option provides per-packet hardware timestamps via
   ancillary data (cmsg) on recvmsg(). This enables sub-microsecond latency
   measurement without dedicated capture appliances.

6. One-step PTP is preferred (Sync message carries T1 inline), but requires
   NIC hardware support. Two-step PTP uses a separate Follow_Up message to
   carry T1, adding slightly more jitter.
================================================================================
"""

if __name__ == "__main__":
    demo_ptp_offset_calculation()
    demo_ptp_message_parser()
    demo_hw_vs_sw_timestamp_jitter()
    demo_so_timestamping_setup()
    demo_clock_domain_mapping()
    print(KEY_TAKEAWAYS)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Linux kernel timestamping doc — SO_TIMESTAMPING flags, hardware NIC
#   PHY timestamps, scm_timestamping cmsg via recvmsg() —
#   https://docs.kernel.org/networking/timestamping.html
# - ptp4l(8) — linuxptp daemon: BC/OC/TC modes, hardware timestamping,
#   IEEE 1588 clock config — https://linuxptp.nwtime.org/documentation/ptp4l/
# - Meta Engineering — "It's time for a change: bringing PTP to production"
#   (why sub-microsecond PTP replaced NTP, and the hardware/GM design) —
#   https://engineering.fb.com/2022/11/21/production-engineering/future-computing-ptp/
# - IEEE 1588 — Precision Time Protocol standard (cited by name).
# =============================================================================
