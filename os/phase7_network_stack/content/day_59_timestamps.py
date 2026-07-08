"""
Day 59: Network Timestamps
===========================

Precise timestamping is the foundation of latency measurement, regulatory
compliance, and clock synchronization in HFT systems. This day covers the
full stack from userspace clocks to NIC hardware timestamps.

=============================================================================
SECTION 1: WHY TIMESTAMPS MATTER IN HFT
=============================================================================

Every exchange-facing system must know EXACTLY when an event occurred:
  - MiFID II requires microsecond-accurate timestamps on all orders
  - Latency measurement needs nanosecond precision to detect regressions
  - Clock sync across servers enables meaningful cross-system comparisons

Timestamp accuracy hierarchy:
    +-----------------------------------------------------------+
    | Source              | Typical Accuracy   | Use Case        |
    +-----------------------------------------------------------+
    | time.time()         | ~1 ms              | Logging         |
    | time.perf_counter() | ~100 ns            | Benchmarking    |
    | clock_gettime()     | ~20-50 ns          | Precise timing  |
    | NIC hardware TS     | ~5-10 ns           | Regulatory, PTP |
    | FPGA timestamps     | ~1-5 ns            | Ultra-low lat   |
    +-----------------------------------------------------------+


=============================================================================
SECTION 2: CLOCK SOURCES IN THE KERNEL
=============================================================================

Linux exposes multiple clock sources through clock_gettime():

    CLOCK_REALTIME        -- Wall clock, affected by NTP adjustments
    CLOCK_MONOTONIC       -- Steady clock, never goes backward
    CLOCK_MONOTONIC_RAW   -- Like MONOTONIC but NO NTP slewing
    CLOCK_BOOTTIME        -- Like MONOTONIC but includes suspend time
    CLOCK_TAI             -- International Atomic Time (no leap seconds)

For HFT benchmarking:
    CLOCK_MONOTONIC_RAW is preferred because NTP can slew CLOCK_MONOTONIC
    by up to 500 ppm (0.5 ms per second), corrupting latency measurements.

    Application code              clock_gettime(CLOCK_MONOTONIC_RAW)
         |                                    |
         v                                    v
    +-----------+                    +------------------+
    | gettimeofday() |               | VDSO fast path   |
    | (legacy)       |               | (no syscall!)    |
    +-----------+                    +------------------+
         |                                    |
         v                                    v
    +---------------------------------------------------+
    |          Kernel clocksource subsystem              |
    |  TSC (x86)  |  HPET  |  ACPI PM Timer  |  jiffies|
    +---------------------------------------------------+
         |
         v
    +---------------------------------------------------+
    |  Hardware: CPU TSC register (rdtsc / rdtscp)      |
    |  ~1 ns resolution on modern Intel/AMD             |
    +---------------------------------------------------+

The TSC (Time Stamp Counter) is the preferred clocksource on modern x86:
  - Invariant TSC: frequency does not change with CPU frequency scaling
  - rdtscp instruction: serializing, includes core ID
  - VDSO maps TSC parameters to userspace -- clock_gettime() avoids syscall


=============================================================================
SECTION 3: SOFTWARE vs HARDWARE TIMESTAMPS
=============================================================================

Where timestamps are captured in the network stack:

    APPLICATION
    +----------------------------------------------------+
    |  recv() returns -> userspace timestamp (worst)      | <-- SW TS 4
    +----------------------------------------------------+
                         |
    KERNEL ───────────── | ──────────────────────────────
                         v
    +----------------------------------------------------+
    |  Socket layer: SO_TIMESTAMP / SO_TIMESTAMPNS       | <-- SW TS 3
    |  (cmsg ancillary data on recvmsg)                  |
    +----------------------------------------------------+
                         |
    +----------------------------------------------------+
    |  Network stack: netif_receive_skb()                 | <-- SW TS 2
    |  skb->tstamp = ktime_get_real()                     |
    +----------------------------------------------------+
                         |
    +----------------------------------------------------+
    |  Device driver: NAPI poll / interrupt handler       | <-- SW TS 1
    +----------------------------------------------------+
                         |
    +----------------------------------------------------+
    |  NIC HARDWARE: PHY / MAC timestamp unit            | <-- HW TS
    |  Stamped at wire time -- most accurate              |
    |  Accessed via SO_TIMESTAMPING + cmsg               |
    +----------------------------------------------------+
                         |
    +----------------------------------------------------+
    |  WIRE (photons / electrons)                         |
    +----------------------------------------------------+

    HW timestamps remove ALL software jitter:
      - No interrupt latency
      - No kernel scheduling delay
      - No protocol stack processing time
      - Accuracy: 5-10 ns (vs 1-50 us for software)


=============================================================================
SECTION 4: SO_TIMESTAMPING INTERFACE
=============================================================================

The SO_TIMESTAMPING socket option (Linux) requests timestamps via cmsg:

    setsockopt(fd, SOL_SOCKET, SO_TIMESTAMPING, flags)

    Flags (bitwise OR):
      SOF_TIMESTAMPING_TX_HARDWARE   -- HW timestamp on transmit
      SOF_TIMESTAMPING_TX_SOFTWARE   -- SW timestamp on transmit
      SOF_TIMESTAMPING_RX_HARDWARE   -- HW timestamp on receive
      SOF_TIMESTAMPING_RX_SOFTWARE   -- SW timestamp on receive
      SOF_TIMESTAMPING_SOFTWARE      -- Report SW timestamps
      SOF_TIMESTAMPING_RAW_HARDWARE  -- Report raw HW timestamps

    Timestamps arrive as ancillary data (cmsg) on recvmsg():
      struct scm_timestamping {
          struct timespec ts[3];   // [0]=SW, [1]=deprecated, [2]=HW
      };


=============================================================================
SECTION 5: PTP -- PRECISION TIME PROTOCOL (IEEE 1588)
=============================================================================

PTP synchronizes clocks across a network to nanosecond accuracy.
NTP achieves ~1 ms; PTP achieves ~10-100 ns with hardware timestamping.

    PTP Sync Message Exchange (IEEE 1588v2):

    MASTER (Grandmaster Clock)              SLAVE
    ===========================             =====
         |                                    |
         |--- Sync (t1) ------>               |
         |                            t2 = RX timestamp
         |--- Follow_Up (t1) -->              |
         |                                    |
         |                  Delay_Req (t3) ---|
         |          t4 = RX timestamp         |
         |--- Delay_Resp (t4) -->             |
         |                                    |

    Offset = ((t2 - t1) - (t4 - t3)) / 2
    Delay  = ((t2 - t1) + (t4 - t3)) / 2

    With HW timestamps at t1, t2, t3, t4 the offset accuracy is ~10 ns.

    PTP in HFT:
      - Exchanges provide PTP grandmaster clocks
      - Trading servers sync to exchange clock via PTP
      - NIC hardware timestamping is required for accuracy
      - linuxptp (ptp4l + phc2sys) is the standard implementation
      - Boundary clocks at each switch reduce error accumulation


=============================================================================
SECTION 6: NTP LIMITATIONS
=============================================================================

NTP (Network Time Protocol) has fundamental accuracy limits:

    +-------------------------------------------------+
    | Factor           | NTP          | PTP           |
    +-------------------------------------------------+
    | Accuracy         | 1-10 ms      | 10-100 ns     |
    | Timestamping     | Software     | Hardware      |
    | Network support  | Any          | PTP-aware SW  |
    | Leap seconds     | Smeared      | TAI (no leap) |
    | Asymmetry comp.  | No           | Yes           |
    +-------------------------------------------------+

    NTP's software timestamps add variable kernel/network delay.
    PTP's hardware timestamps eliminate this variability.


=============================================================================
INTERVIEW QUESTIONS & ANSWERS
=============================================================================

Q1: Why do HFT systems use CLOCK_MONOTONIC_RAW instead of CLOCK_REALTIME
    for latency measurement?

A1: CLOCK_REALTIME can jump forward or backward due to NTP step adjustments
    and is subject to NTP frequency slewing (up to 500 ppm). CLOCK_MONOTONIC
    never jumps backward but is still slewed by NTP. CLOCK_MONOTONIC_RAW is
    completely free of NTP adjustments, giving the truest interval measurement
    for latency benchmarks. In HFT, a 500 ppm slew could add 0.5 us error
    per millisecond of measured interval -- unacceptable for ns-level work.

Q2: What is the difference between SO_TIMESTAMP and SO_TIMESTAMPING?

A2: SO_TIMESTAMP delivers a single software timestamp (struct timeval) via
    cmsg on received packets. SO_TIMESTAMPING is the more powerful interface:
    it supports both TX and RX timestamps, both software and hardware sources,
    and delivers three timestamps (SW, legacy HW, raw HW) via a struct
    scm_timestamping in cmsg. HFT systems use SO_TIMESTAMPING for HW stamps.

Q3: Explain PTP offset and delay calculation.

A3: PTP exchanges four timestamps: t1 (master TX), t2 (slave RX),
    t3 (slave TX), t4 (master RX). Assuming symmetric path delay:
    offset = ((t2-t1) - (t4-t3)) / 2, which is the clock difference.
    delay = ((t2-t1) + (t4-t3)) / 2, which is the one-way path delay.
    With NIC hardware timestamps, t1-t4 accuracy is ~5-10 ns, giving
    sub-100 ns synchronization.

Q4: Why is the TSC the preferred clocksource for HFT?

A4: The TSC (Time Stamp Counter) on modern Intel/AMD CPUs provides:
    (1) Sub-nanosecond resolution, (2) invariant frequency (not affected
    by CPU scaling), (3) VDSO userspace access avoiding syscall overhead,
    (4) rdtscp for serialized reads with core ID. clock_gettime() with
    TSC backing typically takes 15-25 ns via VDSO, compared to hundreds
    of nanoseconds for a real syscall.

Q5: How do exchanges use PTP for regulatory compliance?

A5: Under MiFID II, all order/trade timestamps must be accurate to 1
    microsecond and traceable to UTC. Exchanges provide PTP grandmaster
    clocks synced to GPS/atomic time. Trading firms deploy PTP slaves
    (using linuxptp ptp4l + phc2sys) with hardware timestamping NICs
    to sync their server clocks. The NIC's PHC (PTP Hardware Clock) is
    disciplined to the grandmaster, then phc2sys syncs the system clock
    to the PHC, achieving ~50-100 ns accuracy.


=============================================================================
KEY TAKEAWAYS FOR HFT
=============================================================================
- Use CLOCK_MONOTONIC_RAW for benchmarking -- immune to NTP adjustments
- Hardware timestamps at the NIC eliminate kernel jitter (~5 ns vs ~1 us)
- PTP with HW timestamps gives sub-100 ns sync (vs NTP's ~1 ms)
- TSC + VDSO = ~20 ns clock reads without syscall overhead
- MiFID II requires microsecond-accurate UTC timestamps on all orders
- SO_TIMESTAMPING with cmsg is the Linux interface for HW timestamps
"""

import time
import sys
import os
import struct
import socket
import statistics
import threading


# =============================================================================
# DEMO 1: High-Resolution Timestamp Comparison
# =============================================================================

def demo_1_clock_comparison():
    """Compare resolution and overhead of different Python clock sources."""

    clocks = [
        ("time.time()",           time.time),
        ("time.time_ns()",        time.time_ns),
        ("time.perf_counter()",   time.perf_counter),
        ("time.perf_counter_ns()", time.perf_counter_ns),
        ("time.monotonic()",      time.monotonic),
        ("time.monotonic_ns()",   time.monotonic_ns),
    ]

    # --- Add platform-specific clock_gettime clocks ---
    clock_ids = [
        ("CLOCK_REALTIME",   time.CLOCK_REALTIME),
        ("CLOCK_MONOTONIC",  time.CLOCK_MONOTONIC),
    ]
    if hasattr(time, "CLOCK_MONOTONIC_RAW"):
        clock_ids.append(("CLOCK_MONOTONIC_RAW", time.CLOCK_MONOTONIC_RAW))
    if hasattr(time, "CLOCK_BOOTTIME"):
        clock_ids.append(("CLOCK_BOOTTIME", time.CLOCK_BOOTTIME))

    print("  Part A: Current values from each clock source")
    print("  " + "-" * 56)
    for name, fn in clocks:
        val = fn()
        print(f"    {name:<28s} = {val}")

    print()
    for name, cid in clock_ids:
        val = time.clock_gettime_ns(cid)
        print(f"    clock_gettime({name:<20s}) = {val} ns")

    # --- Measure call overhead ---
    print(f"\n  Part B: Call overhead (median of 1000 calls)")
    print("  " + "-" * 56)
    iterations = 1000

    for name, fn in clocks:
        times = []
        for _ in range(iterations):
            s = time.perf_counter_ns()
            fn()
            e = time.perf_counter_ns()
            times.append(e - s)
        med = statistics.median(times)
        print(f"    {name:<28s}: {med:>6.0f} ns")

    for name, cid in clock_ids:
        times = []
        for _ in range(iterations):
            s = time.perf_counter_ns()
            time.clock_gettime_ns(cid)
            e = time.perf_counter_ns()
            times.append(e - s)
        med = statistics.median(times)
        print(f"    clock_gettime({name:<20s}): {med:>6.0f} ns")


# =============================================================================
# DEMO 2: Socket-Level Timestamps (SO_TIMESTAMP)
# =============================================================================

def demo_2_socket_timestamps():
    """Demonstrate SO_TIMESTAMP on a UDP socket for packet-level timestamps."""

    print("  Requesting kernel timestamps on a UDP socket via SO_TIMESTAMP.")

    # SO_TIMESTAMP is available on macOS and Linux
    server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    port = server.getsockname()[1]

    # Enable SO_TIMESTAMP
    SO_TIMESTAMP = getattr(socket, "SO_TIMESTAMP", 29)  # Linux default
    if sys.platform == "darwin":
        SO_TIMESTAMP = 0x0400  # macOS SO_TIMESTAMP
    try:
        server.setsockopt(socket.SOL_SOCKET, SO_TIMESTAMP, 1)
        print(f"    SO_TIMESTAMP enabled on UDP socket (port {port})")
    except OSError as e:
        print(f"    SO_TIMESTAMP not supported on this platform: {e}")
        server.close()
        return

    # Send a test packet
    client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    for i in range(3):
        msg = f"packet-{i}".encode()
        send_time = time.perf_counter_ns()
        client.sendto(msg, ("127.0.0.1", port))

        # Receive with ancillary data
        data, ancdata, flags, addr = server.recvmsg(1024, 1024)
        recv_time = time.perf_counter_ns()

        print(f"\n    Packet {i}: {data.decode()}")
        print(f"      Userspace send->recv: {recv_time - send_time:,} ns")

        if ancdata:
            for cmsg_level, cmsg_type, cmsg_data in ancdata:
                print(f"      cmsg level={cmsg_level}, type={cmsg_type}, "
                      f"len={len(cmsg_data)} bytes")
                # Interpret as struct timeval (seconds, microseconds)
                if len(cmsg_data) >= 16:
                    sec, usec = struct.unpack("ll", cmsg_data[:16])
                    print(f"      Kernel timestamp: {sec}.{usec:06d}")
                elif len(cmsg_data) >= 8:
                    sec, usec = struct.unpack("ll", cmsg_data[:8])
                    print(f"      Kernel timestamp: {sec}.{usec:06d}")
        else:
            print("      (No ancillary timestamp data returned)")

        time.sleep(0.01)

    client.close()
    server.close()


# =============================================================================
# DEMO 3: Clock Resolution and Precision Measurement
# =============================================================================

def demo_3_clock_resolution():
    """Measure the actual resolution of available clock sources."""

    print("  Part A: clock_getres() -- advertised resolution")
    print("  " + "-" * 50)

    clock_ids = [
        ("CLOCK_REALTIME",   time.CLOCK_REALTIME),
        ("CLOCK_MONOTONIC",  time.CLOCK_MONOTONIC),
    ]
    if hasattr(time, "CLOCK_MONOTONIC_RAW"):
        clock_ids.append(("CLOCK_MONOTONIC_RAW", time.CLOCK_MONOTONIC_RAW))

    for name, cid in clock_ids:
        res = time.clock_getres(cid)
        res_ns = res * 1e9
        print(f"    {name:<22s}: {res_ns:>10.1f} ns")

    # --- Measure ACTUAL resolution by finding minimum non-zero delta ---
    print(f"\n  Part B: Measured resolution (min non-zero delta, 10000 reads)")
    print("  " + "-" * 50)

    for name, cid in clock_ids:
        deltas = []
        for _ in range(10000):
            t1 = time.clock_gettime_ns(cid)
            t2 = time.clock_gettime_ns(cid)
            d = t2 - t1
            if d > 0:
                deltas.append(d)
        if deltas:
            min_d = min(deltas)
            med_d = statistics.median(deltas)
            print(f"    {name:<22s}: min={min_d:>5d} ns, "
                  f"median={med_d:>7.0f} ns")
        else:
            print(f"    {name:<22s}: all reads returned same value (too fast)")

    # --- Precision: standard deviation of successive reads ---
    print(f"\n  Part C: Precision (stddev of 1000 perf_counter_ns deltas)")
    print("  " + "-" * 50)
    deltas = []
    for _ in range(1000):
        s = time.perf_counter_ns()
        e = time.perf_counter_ns()
        deltas.append(e - s)
    nonzero = [d for d in deltas if d > 0]
    if nonzero:
        print(f"    perf_counter_ns back-to-back delta:")
        print(f"      min={min(nonzero)} ns, max={max(nonzero)} ns, "
              f"mean={statistics.mean(nonzero):.1f} ns, "
              f"stdev={statistics.stdev(nonzero):.1f} ns")


# =============================================================================
# DEMO 4: PTP-Style Clock Synchronization Simulation
# =============================================================================

def demo_4_ptp_simulation():
    """Simulate PTP sync message exchange and calculate offset/delay."""

    print("  Simulating PTP master-slave sync with known offset and delay.\n")

    # --- Simulate master and slave clocks ---
    true_offset_ns = 12345       # slave is 12.345 us ahead
    true_delay_ns = 50000        # 50 us one-way network delay
    noise_ns = 500               # +/- 500 ns jitter

    import random
    random.seed(42)

    offsets = []
    delays = []
    n_rounds = 20

    print(f"    True offset:  {true_offset_ns:>8d} ns")
    print(f"    True delay:   {true_delay_ns:>8d} ns")
    print(f"    Jitter:       +/- {noise_ns} ns")
    print()
    print(f"    {'Round':>5s}  {'Offset (ns)':>12s}  {'Delay (ns)':>12s}  "
          f"{'Offset Err':>12s}  {'Delay Err':>12s}")
    print("    " + "-" * 58)

    for i in range(n_rounds):
        # Master sends Sync at t1 (master clock)
        t1 = 1000000000 + i * 100000000  # arbitrary master time

        # Slave receives at t2 (slave clock = master + offset + delay + noise)
        jitter_fwd = random.randint(-noise_ns, noise_ns)
        t2 = t1 + true_offset_ns + true_delay_ns + jitter_fwd

        # Slave sends Delay_Req at t3 (slave clock)
        t3 = t2 + 10000  # 10 us processing time

        # Master receives at t4 (master clock = slave - offset + delay + noise)
        jitter_rev = random.randint(-noise_ns, noise_ns)
        t4 = t3 - true_offset_ns + true_delay_ns + jitter_rev

        # PTP offset and delay calculation
        offset = ((t2 - t1) - (t4 - t3)) // 2
        delay = ((t2 - t1) + (t4 - t3)) // 2

        offsets.append(offset)
        delays.append(delay)

        if i < 5 or i == n_rounds - 1:
            off_err = offset - true_offset_ns
            del_err = delay - true_delay_ns
            print(f"    {i:>5d}  {offset:>12d}  {delay:>12d}  "
                  f"{off_err:>+12d}  {del_err:>+12d}")
        elif i == 5:
            print(f"    {'...':>5s}")

    # --- Statistics ---
    off_mean = statistics.mean(offsets)
    off_std = statistics.stdev(offsets)
    del_mean = statistics.mean(delays)
    del_std = statistics.stdev(delays)

    print(f"\n    After {n_rounds} sync rounds:")
    print(f"      Offset: mean={off_mean:>10.1f} ns, stdev={off_std:>8.1f} ns "
          f"(true={true_offset_ns})")
    print(f"      Delay:  mean={del_mean:>10.1f} ns, stdev={del_std:>8.1f} ns "
          f"(true={true_delay_ns})")
    print(f"      Offset error: {abs(off_mean - true_offset_ns):>8.1f} ns mean")


# =============================================================================
# DEMO 5: Timestamped Message Logger with Nanosecond Precision
# =============================================================================

def demo_5_timestamped_logger():
    """Build a high-precision timestamped event logger."""

    print("  Building a nanosecond-precision event logger.\n")

    class NanoLogger:
        """Event logger using monotonic nanosecond timestamps."""

        def __init__(self):
            self.events = []
            self.epoch_ns = time.monotonic_ns()
            self.epoch_wall = time.time_ns()

        def log(self, event_type, message, data=None):
            """Log an event with nanosecond timestamp."""
            ts_ns = time.monotonic_ns()
            self.events.append({
                "ts_ns": ts_ns,
                "relative_ns": ts_ns - self.epoch_ns,
                "type": event_type,
                "message": message,
                "data": data,
            })

        def get_events(self, event_type=None):
            """Retrieve events, optionally filtered by type."""
            if event_type:
                return [e for e in self.events if e["type"] == event_type]
            return list(self.events)

        def latency_between(self, idx_start, idx_end):
            """Calculate latency between two events in nanoseconds."""
            return self.events[idx_end]["ts_ns"] - self.events[idx_start]["ts_ns"]

        def print_report(self):
            """Print all events with relative timestamps."""
            print(f"    {'#':>3s}  {'Relative (ns)':>15s}  {'Delta (ns)':>12s}  "
                  f"{'Type':<12s}  Message")
            print("    " + "-" * 70)
            for i, ev in enumerate(self.events):
                delta = 0
                if i > 0:
                    delta = ev["ts_ns"] - self.events[i - 1]["ts_ns"]
                print(f"    {i:>3d}  {ev['relative_ns']:>15,d}  {delta:>12,d}  "
                      f"{ev['type']:<12s}  {ev['message']}")

        def summary(self):
            """Print timing summary statistics."""
            if len(self.events) < 2:
                print("    Not enough events for summary.")
                return
            deltas = []
            for i in range(1, len(self.events)):
                d = self.events[i]["ts_ns"] - self.events[i-1]["ts_ns"]
                deltas.append(d)
            print(f"    Total events:  {len(self.events)}")
            print(f"    Total span:    {self.events[-1]['relative_ns']:,} ns "
                  f"({self.events[-1]['relative_ns'] / 1e6:.3f} ms)")
            print(f"    Inter-event:   min={min(deltas):,} ns, "
                  f"max={max(deltas):,} ns, "
                  f"mean={statistics.mean(deltas):,.0f} ns")

    # --- Use the logger ---
    logger = NanoLogger()

    # Simulate an order lifecycle
    logger.log("ORDER",  "New order received", {"symbol": "AAPL", "qty": 100})

    # Simulate some processing
    total = 0
    for i in range(100):
        total += i * i
    logger.log("VALIDATE", "Order validated")

    # Risk check
    for i in range(50):
        total += i
    logger.log("RISK", "Risk check passed")

    # Route to exchange
    logger.log("ROUTE", "Sent to exchange")

    # Simulate network delay
    time.sleep(0.0001)  # 100 us simulated
    logger.log("ACK", "Exchange acknowledgment received")

    # Fill
    logger.log("FILL", "Order filled", {"price": 150.25, "qty": 100})

    print("  Event Log:")
    logger.print_report()
    print(f"\n  Summary:")
    logger.summary()

    e2e = logger.latency_between(0, len(logger.events) - 1)
    print(f"\n  End-to-end latency: {e2e:,} ns ({e2e / 1e3:.1f} us)")


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("  Day 59: Network Timestamps")
    print("=" * 70)

    print("\n[Demo 1: High-Resolution Timestamp Comparison]")
    demo_1_clock_comparison()

    print("\n" + "-" * 70)
    print("\n[Demo 2: Socket-Level Timestamps (SO_TIMESTAMP)]")
    demo_2_socket_timestamps()

    print("\n" + "-" * 70)
    print("\n[Demo 3: Clock Resolution and Precision Measurement]")
    demo_3_clock_resolution()

    print("\n" + "-" * 70)
    print("\n[Demo 4: PTP-Style Clock Synchronization Simulation]")
    demo_4_ptp_simulation()

    print("\n" + "-" * 70)
    print("\n[Demo 5: Timestamped Message Logger (Nanosecond Precision)]")
    demo_5_timestamped_logger()

    print("\n" + "=" * 70)
    print("  Key Takeaways:")
    print("  - CLOCK_MONOTONIC_RAW: immune to NTP, best for benchmarking")
    print("  - HW timestamps at NIC: ~5 ns accuracy, eliminates kernel jitter")
    print("  - PTP (IEEE 1588): sub-100 ns sync with HW timestamps")
    print("  - TSC + VDSO: ~20 ns clock reads without syscall overhead")
    print("  - SO_TIMESTAMPING + cmsg: Linux API for HW/SW timestamps")
    print("  - MiFID II: microsecond UTC timestamps on all orders")
    print("=" * 70)


# =============================================================================
# FURTHER READING
# =============================================================================
# - Kernel docs, "Timestamping" — the SO_TIMESTAMPING interface: software,
#   NIC-hardware (SOF_TIMESTAMPING_RAW_HARDWARE), and TX/RX flags.
#   https://docs.kernel.org/networking/timestamping.html
# - clock_gettime(2) — CLOCK_MONOTONIC / _RAW / TAI and the vDSO fast path
#   behind userspace timestamps.
#   https://man7.org/linux/man-pages/man2/clock_gettime.2.html
# - Kernel docs, "PTP Hardware Clock (PHC) Infrastructure" — how the NIC's
#   PTP clock is exposed and disciplined for regulatory-grade timestamps.
#   https://docs.kernel.org/driver-api/ptp.html
# =============================================================================
