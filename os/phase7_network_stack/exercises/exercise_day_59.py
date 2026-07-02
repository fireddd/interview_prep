"""
Exercise -- Day 59: Network Timestamps
========================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_59.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: Why is CLOCK_MONOTONIC_RAW preferred over CLOCK_REALTIME for
    latency measurement in HFT systems?
    A) CLOCK_MONOTONIC_RAW has higher precision hardware
    B) CLOCK_REALTIME can jump forward or backward due to NTP
       adjustments and wall-clock corrections, while
       CLOCK_MONOTONIC_RAW is immune to any frequency slewing
    C) CLOCK_REALTIME is deprecated on modern kernels
    D) CLOCK_MONOTONIC_RAW uses GPS as its source

Q2: What accuracy does PTP (IEEE 1588) achieve compared to NTP?
    A) PTP: ~1ms, NTP: ~1us -- NTP is more accurate
    B) Both achieve ~1ms accuracy on LAN
    C) PTP: 10-100ns with hardware timestamping, NTP: ~1ms
    D) PTP: ~1us, NTP: ~10us -- similar accuracy

Q3: What does VDSO (Virtual Dynamic Shared Object) provide for
    clock_gettime()?
    A) Hardware clock access bypassing the OS entirely
    B) A kernel-mapped memory page allowing clock_gettime to
       execute in userspace without a syscall context switch
    C) Encrypted timestamps for secure audit trails
    D) Automatic NTP synchronization in userspace

Q4: What does SO_TIMESTAMPING provide compared to SO_TIMESTAMP?
    A) SO_TIMESTAMP is newer and more precise
    B) SO_TIMESTAMPING provides software, hardware, and raw hardware
       timestamps plus transmit timestamps, while SO_TIMESTAMP only
       gives a software receive timestamp
    C) SO_TIMESTAMPING works only on TCP, SO_TIMESTAMP on UDP
    D) They are identical but SO_TIMESTAMPING is the Linux-specific name

Q5: Why is the TSC (Time Stamp Counter) the preferred clocksource
    for HFT applications?
    A) TSC is synchronized across all machines on the network
    B) TSC reads are a single RDTSC instruction (~20ns) executed
       entirely in userspace, with no syscall or memory bus overhead
    C) TSC provides nanosecond wall-clock time directly
    D) TSC automatically compensates for CPU frequency scaling

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  CLOCK_REALTIME tracks wall-clock time and is subject to NTP step
        corrections (jumps) and frequency slewing (gradual adjustments).
        CLOCK_MONOTONIC avoids jumps but is still slewed. Only
        CLOCK_MONOTONIC_RAW reads the hardware counter directly with
        zero NTP influence, giving true elapsed-time measurement.

Q2 = C  PTP with hardware timestamping achieves 10-100ns accuracy by
        having the NIC stamp packets at the PHY layer. NTP operates in
        software and achieves ~1ms on a LAN (~10ms over WAN). This
        three-order-of-magnitude difference is why exchanges mandate PTP.

Q3 = B  VDSO maps a kernel page into every process's address space. The
        kernel updates clock data in that page, and clock_gettime reads
        it directly -- no syscall trap, no context switch. This reduces
        clock_gettime overhead from ~250ns (syscall) to ~20ns (VDSO).

Q4 = B  SO_TIMESTAMP provides a single software timestamp (struct timeval)
        at receive time. SO_TIMESTAMPING (Linux 2.6.30+) supports three
        layers: software, SYS (before driver), and hardware (NIC PHY).
        It also supports transmit timestamps, enabling precise one-way
        delay measurement and PTP implementations.

Q5 = B  The RDTSC instruction reads the CPU cycle counter in ~20 CPU
        cycles without any privilege transition. On modern CPUs with
        constant_tsc and nonstop_tsc flags, the TSC ticks at a fixed
        rate regardless of power management. Combined with VDSO,
        clock_gettime(CLOCK_MONOTONIC_RAW) reads TSC with minimal overhead.
"""

import os
import sys
import time
import socket
import struct
import statistics
import ctypes
import ctypes.util
from collections import OrderedDict
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Compare Clock Source Overhead
# =============================================================================
def exercise_1():
    """TODO: Benchmark different Python clock sources.

    Requirements:
    - Measure the per-call overhead of each clock source:
        * time.time()
        * time.perf_counter()
        * time.perf_counter_ns()
        * time.monotonic()
        * time.monotonic_ns()
        * time.clock_gettime(time.CLOCK_REALTIME)
        * time.clock_gettime(time.CLOCK_MONOTONIC)
        * time.clock_gettime_ns(time.CLOCK_MONOTONIC)
    - Also try CLOCK_MONOTONIC_RAW if available (Linux only)
    - For each clock, call it N=100000 times in a tight loop
    - Report: mean overhead per call in nanoseconds
    - Rank them from fastest to slowest
    - Explain which would be preferred for HFT latency measurement
    """
    pass


# =============================================================================
# EXERCISE 2: Measure Clock Resolution
# =============================================================================
def exercise_2():
    """TODO: Find the minimum non-zero delta for each clock source.

    Requirements:
    - For each clock source, repeatedly read it twice in succession
    - Record the delta when it is non-zero
    - Collect 1000 non-zero deltas
    - Report: min delta, median delta, and clock_getres value
    - Compare the measured resolution vs the advertised resolution
    - This reveals the true granularity of each clock
    """
    pass


# =============================================================================
# EXERCISE 3: PTP Offset and Delay Calculation
# =============================================================================
def exercise_3():
    """TODO: Simulate PTP (Precision Time Protocol) synchronization.

    PTP uses four timestamps for clock synchronization:
        t1: master sends Sync message (master clock)
        t2: slave receives Sync message (slave clock)
        t3: slave sends Delay_Req (slave clock)
        t4: master receives Delay_Req (master clock)

    Formulas:
        offset = ((t2 - t1) - (t4 - t3)) / 2
        delay  = ((t2 - t1) + (t4 - t3)) / 2

    Requirements:
    - Simulate a master and slave clock with a known offset
    - Add realistic network jitter (asymmetric, ~100ns-1us)
    - Run multiple PTP exchanges and compute offset/delay per exchange
    - Apply a simple filter (e.g., median of last N) to reduce jitter
    - Track convergence: how quickly the estimated offset approaches
      the true offset
    - Report: true offset, estimated offset, estimation error, delay
    """
    pass


# =============================================================================
# EXERCISE 4: Nanosecond-Precision Event Logger
# =============================================================================
def exercise_4():
    """TODO: Build a high-precision event logger for latency tracking.

    Requirements:
    - EventLogger class with:
        * log(event_name): record event with ns timestamp
        * span(name): context manager that logs start/end and duration
        * lap(name): record delta since last lap (like a stopwatch)
        * report(): print all events with deltas from first event
        * histogram(event_name): show latency distribution for a
          repeated event (min, p50, p95, p99, max)
    - Use time.perf_counter_ns() for all timestamps
    - Support tagging events for grouping
    - Demonstrate with a simulated order lifecycle:
        market_data_received -> signal_generated -> order_created ->
        order_sent -> ack_received
    """
    pass


# =============================================================================
# EXERCISE 5: Socket Timestamp Demonstration
# =============================================================================
def exercise_5():
    """TODO: Demonstrate kernel socket timestamps using SO_TIMESTAMP.

    Requirements:
    - Create a UDP socket pair (sender + receiver)
    - Enable SO_TIMESTAMP on the receiver socket
    - Send messages and receive them with recvmsg() to get cmsg data
    - Extract the kernel timestamp from the ancillary data
    - Compare kernel timestamp vs userspace timestamp (perf_counter)
    - Measure the delta between kernel and userspace timestamps
    - Run multiple iterations and report statistics on the delta
    - Note: On macOS, SO_TIMESTAMP returns a struct timeval via cmsg.
      On Linux, similar approach with SCM_TIMESTAMP.
    """
    pass


# =====================================================================
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# =====================================================================

def solution_1():
    """Compare clock source overhead."""
    N = 100_000

    clocks = OrderedDict()
    clocks["time.time()"] = time.time
    clocks["time.perf_counter()"] = time.perf_counter
    clocks["time.perf_counter_ns()"] = time.perf_counter_ns
    clocks["time.monotonic()"] = time.monotonic
    clocks["time.monotonic_ns()"] = time.monotonic_ns

    # clock_gettime variants
    clocks["clock_gettime(REALTIME)"] = lambda: time.clock_gettime(time.CLOCK_REALTIME)
    clocks["clock_gettime(MONOTONIC)"] = lambda: time.clock_gettime(time.CLOCK_MONOTONIC)
    clocks["clock_gettime_ns(MONOTONIC)"] = lambda: time.clock_gettime_ns(time.CLOCK_MONOTONIC)

    # CLOCK_MONOTONIC_RAW is Linux-only
    if hasattr(time, "CLOCK_MONOTONIC_RAW"):
        clocks["clock_gettime(MONO_RAW)"] = lambda: time.clock_gettime(time.CLOCK_MONOTONIC_RAW)
        clocks["clock_gettime_ns(MONO_RAW)"] = lambda: time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)

    results = {}

    for name, func in clocks.items():
        # Warm up
        for _ in range(1000):
            func()

        start = time.perf_counter_ns()
        for _ in range(N):
            func()
        elapsed = time.perf_counter_ns() - start
        per_call_ns = elapsed / N
        results[name] = per_call_ns

    # Sort by overhead
    ranked = sorted(results.items(), key=lambda x: x[1])

    print(f"  Clock source overhead ({N:,} calls each):\n")
    print(f"  {'Clock Source':<35} {'ns/call':>10}")
    print(f"  {'-'*35} {'-'*10}")
    for name, ns in ranked:
        print(f"  {name:<35} {ns:>10.1f}")

    print(f"\n  Fastest: {ranked[0][0]} ({ranked[0][1]:.1f} ns/call)")
    print(f"  Slowest: {ranked[-1][0]} ({ranked[-1][1]:.1f} ns/call)")
    print(f"\n  [HFT note] For latency measurement, prefer perf_counter_ns().")
    print(f"  On Linux, CLOCK_MONOTONIC_RAW via VDSO is ideal (NTP-immune).")


def solution_2():
    """Measure clock resolution -- minimum non-zero delta."""
    TARGET = 1000  # non-zero deltas to collect

    clock_funcs = OrderedDict()
    clock_funcs["time.time()"] = time.time
    clock_funcs["perf_counter()"] = time.perf_counter
    clock_funcs["perf_counter_ns()"] = time.perf_counter_ns
    clock_funcs["monotonic()"] = time.monotonic
    clock_funcs["monotonic_ns()"] = time.monotonic_ns

    # Also get advertised resolution via clock_getres
    res_clocks = {
        "CLOCK_REALTIME": time.CLOCK_REALTIME,
        "CLOCK_MONOTONIC": time.CLOCK_MONOTONIC,
    }
    if hasattr(time, "CLOCK_MONOTONIC_RAW"):
        res_clocks["CLOCK_MONOTONIC_RAW"] = time.CLOCK_MONOTONIC_RAW

    print("  Advertised clock resolution (clock_getres):\n")
    for name, clk_id in res_clocks.items():
        res = time.clock_getres(clk_id)
        print(f"    {name:<25} {res*1e9:>10.1f} ns")

    print(f"\n  Measured minimum non-zero deltas ({TARGET} samples):\n")
    print(f"  {'Clock':<25} {'Min (ns)':>12} {'Median (ns)':>12}")
    print(f"  {'-'*25} {'-'*12} {'-'*12}")

    for name, func in clock_funcs.items():
        deltas = []
        is_ns = name.endswith("_ns()")
        attempts = 0
        max_attempts = TARGET * 200

        while len(deltas) < TARGET and attempts < max_attempts:
            a = func()
            b = func()
            diff = b - a
            if diff > 0:
                if not is_ns:
                    diff_ns = diff * 1e9
                else:
                    diff_ns = float(diff)
                deltas.append(diff_ns)
            attempts += 1

        if deltas:
            min_d = min(deltas)
            med_d = statistics.median(deltas)
            print(f"  {name:<25} {min_d:>12.1f} {med_d:>12.1f}")
        else:
            print(f"  {name:<25} {'(no data)':>12} {'':>12}")

    print(f"\n  [Note] The minimum non-zero delta reveals the true")
    print(f"  granularity. If min delta >> clock_getres, the clock")
    print(f"  is quantized at a coarser level (common in VMs).")


def solution_3():
    """PTP offset and delay simulation."""
    import random

    TRUE_OFFSET_NS = 12_345  # slave is 12.345us ahead of master
    NETWORK_DELAY_NS = 50_000  # base one-way delay: 50us
    JITTER_NS = 500  # +/- jitter range
    NUM_EXCHANGES = 50
    FILTER_WINDOW = 8

    offsets_raw = []
    offsets_filtered = []
    delays = []
    filter_buf = []

    print(f"  PTP Simulation")
    print(f"  True clock offset:  {TRUE_OFFSET_NS:>10,} ns (slave ahead)")
    print(f"  Base network delay: {NETWORK_DELAY_NS:>10,} ns one-way")
    print(f"  Jitter range:       +/- {JITTER_NS:>6,} ns (asymmetric)\n")

    random.seed(42)

    for i in range(NUM_EXCHANGES):
        # Simulate asymmetric jitter
        fwd_jitter = random.gauss(0, JITTER_NS)
        rev_jitter = random.gauss(0, JITTER_NS)

        fwd_delay = NETWORK_DELAY_NS + fwd_jitter
        rev_delay = NETWORK_DELAY_NS + rev_jitter

        # t1: master sends Sync (master clock time)
        t1_master = i * 1_000_000  # master advances 1ms per exchange

        # t2: slave receives Sync (slave clock time)
        # slave_time = master_time + offset + forward_delay
        t2_slave = t1_master + TRUE_OFFSET_NS + fwd_delay

        # t3: slave sends Delay_Req (slave clock time)
        t3_slave = t2_slave + 10_000  # 10us processing delay

        # t4: master receives Delay_Req (master clock time)
        # master_time = slave_time - offset + reverse_delay
        t4_master = t3_slave - TRUE_OFFSET_NS + rev_delay

        # PTP formulas
        offset = ((t2_slave - t1_master) - (t4_master - t3_slave)) / 2.0
        delay = ((t2_slave - t1_master) + (t4_master - t3_slave)) / 2.0

        offsets_raw.append(offset)
        delays.append(delay)

        # Median filter for jitter reduction
        filter_buf.append(offset)
        if len(filter_buf) > FILTER_WINDOW:
            filter_buf.pop(0)
        filtered = statistics.median(filter_buf)
        offsets_filtered.append(filtered)

    # Report header
    print(f"  {'Exchange':>8} {'Raw Offset':>14} {'Filtered':>14} {'Error':>10} {'Delay':>12}")
    print(f"  {'-'*8} {'-'*14} {'-'*14} {'-'*10} {'-'*12}")

    # Show first 5 and last 5
    show_indices = list(range(5)) + list(range(NUM_EXCHANGES - 5, NUM_EXCHANGES))
    for idx in show_indices:
        if idx == 5:
            print(f"  {'...':<8}")
        raw = offsets_raw[idx]
        filt = offsets_filtered[idx]
        err = abs(filt - TRUE_OFFSET_NS)
        dly = delays[idx]
        print(f"  {idx+1:>8} {raw:>14.1f} {filt:>14.1f} {err:>10.1f} {dly:>12.1f}")

    # Final stats
    final_errors = [abs(o - TRUE_OFFSET_NS) for o in offsets_filtered[-10:]]
    raw_errors = [abs(o - TRUE_OFFSET_NS) for o in offsets_raw]

    print(f"\n  Raw offset error:      mean={statistics.mean(raw_errors):.1f} ns, "
          f"stdev={statistics.stdev(raw_errors):.1f} ns")
    print(f"  Filtered offset error: mean={statistics.mean(final_errors):.1f} ns "
          f"(last 10 exchanges)")
    print(f"  Mean network delay:    {statistics.mean(delays):.1f} ns")
    print(f"\n  [Note] The median filter reduces jitter significantly.")
    print(f"  Real PTP implementations use PI controllers and hardware")
    print(f"  timestamps for sub-100ns synchronization.")


def solution_4():
    """Nanosecond-precision event logger."""
    from contextlib import contextmanager

    class EventLogger:
        def __init__(self):
            self._events = []        # (name, timestamp_ns, tag)
            self._spans = {}         # name -> list of durations
            self._last_lap_ns = None

        def log(self, event_name, tag=None):
            ts = time.perf_counter_ns()
            self._events.append((event_name, ts, tag))
            return ts

        @contextmanager
        def span(self, name, tag=None):
            start = time.perf_counter_ns()
            self._events.append((f"{name}:start", start, tag))
            try:
                yield
            finally:
                end = time.perf_counter_ns()
                self._events.append((f"{name}:end", end, tag))
                duration = end - start
                self._spans.setdefault(name, []).append(duration)

        def lap(self, name, tag=None):
            now = time.perf_counter_ns()
            delta = None
            if self._last_lap_ns is not None:
                delta = now - self._last_lap_ns
            self._last_lap_ns = now
            self._events.append((f"lap:{name}", now, tag))
            return delta

        def report(self):
            if not self._events:
                print("    (no events recorded)")
                return
            t0 = self._events[0][1]
            print(f"    {'Event':<30} {'Offset (ns)':>14} {'Delta (ns)':>14}")
            print(f"    {'-'*30} {'-'*14} {'-'*14}")
            prev = t0
            for name, ts, tag in self._events:
                offset = ts - t0
                delta = ts - prev
                tag_str = f" [{tag}]" if tag else ""
                print(f"    {name + tag_str:<30} {offset:>14,} {delta:>14,}")
                prev = ts

        def histogram(self, span_name):
            durations = self._spans.get(span_name, [])
            if not durations:
                print(f"    No data for span '{span_name}'")
                return
            durations_sorted = sorted(durations)
            n = len(durations_sorted)
            p50 = durations_sorted[int(n * 0.50)]
            p95 = durations_sorted[int(n * 0.95)] if n >= 20 else durations_sorted[-1]
            p99 = durations_sorted[int(n * 0.99)] if n >= 100 else durations_sorted[-1]

            print(f"    Latency histogram for '{span_name}' ({n} samples):")
            print(f"      Min:  {min(durations):>12,} ns")
            print(f"      P50:  {p50:>12,} ns")
            print(f"      P95:  {p95:>12,} ns")
            print(f"      P99:  {p99:>12,} ns")
            print(f"      Max:  {max(durations):>12,} ns")
            print(f"      Mean: {statistics.mean(durations):>12,.0f} ns")

    # Demonstrate with simulated order lifecycle
    logger = EventLogger()

    print("  Order lifecycle simulation (50 iterations):\n")

    import random
    random.seed(99)

    for i in range(50):
        with logger.span("full_cycle", tag=f"order_{i}"):
            logger.log("market_data_received", tag=f"order_{i}")
            # Simulate processing delays
            _x = sum(range(random.randint(50, 200)))

            logger.log("signal_generated", tag=f"order_{i}")
            _x = sum(range(random.randint(20, 80)))

            logger.log("order_created", tag=f"order_{i}")
            _x = sum(range(random.randint(10, 50)))

            logger.log("order_sent", tag=f"order_{i}")
            _x = sum(range(random.randint(100, 500)))

            logger.log("ack_received", tag=f"order_{i}")

    # Show report for last cycle
    print("  Event trace (last few events):")
    last_events = logger._events[-14:]
    if last_events:
        t0 = last_events[0][1]
        print(f"    {'Event':<35} {'Delta (ns)':>14}")
        print(f"    {'-'*35} {'-'*14}")
        prev = t0
        for name, ts, tag in last_events:
            delta = ts - prev
            tag_str = f" [{tag}]" if tag else ""
            label = f"{name}{tag_str}"
            print(f"    {label:<35} {delta:>14,}")
            prev = ts

    print()
    logger.histogram("full_cycle")

    # Demonstrate lap timer
    print(f"\n  Lap timer demonstration:")
    logger2 = EventLogger()
    logger2.lap("start")
    for j in range(5):
        _x = sum(range(100 * (j + 1)))
        delta = logger2.lap(f"step_{j}")
        if delta is not None:
            print(f"    Lap step_{j}: {delta:>10,} ns")


def solution_5():
    """Socket timestamp demonstration using SO_TIMESTAMP."""
    import select

    HOST = "127.0.0.1"
    PORT = 0  # OS assigns a free port

    # Create UDP receiver
    recv_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    recv_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    recv_sock.bind((HOST, PORT))
    actual_port = recv_sock.getsockname()[1]

    # Enable SO_TIMESTAMP
    SO_TIMESTAMP = getattr(socket, "SO_TIMESTAMP", None)
    if SO_TIMESTAMP is None:
        # Platform-specific fallback
        if sys.platform == "darwin":
            SO_TIMESTAMP = 0x0400
        elif sys.platform.startswith("linux"):
            SO_TIMESTAMP = 29
        else:
            print("  SO_TIMESTAMP not available on this platform.")
            recv_sock.close()
            return

    try:
        recv_sock.setsockopt(socket.SOL_SOCKET, SO_TIMESTAMP, 1)
    except OSError as e:
        print(f"  Failed to set SO_TIMESTAMP: {e}")
        recv_sock.close()
        return

    recv_sock.settimeout(1.0)

    # Create UDP sender
    send_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    NUM_MESSAGES = 100
    deltas_us = []
    kernel_timestamps = []

    print(f"  Sending {NUM_MESSAGES} UDP packets to localhost:{actual_port}")
    print(f"  with SO_TIMESTAMP enabled on receiver...\n")

    SCM_TIMESTAMP = getattr(socket, "SCM_TIMESTAMP", 1)

    for i in range(NUM_MESSAGES):
        msg = f"pkt_{i:05d}".encode()

        # Record userspace send time
        send_ts = time.perf_counter_ns()
        send_sock.sendto(msg, (HOST, actual_port))

        try:
            # recvmsg returns (data, ancdata, flags, address)
            data, ancdata, flags, addr = recv_sock.recvmsg(1024, 1024)
            recv_ts = time.perf_counter_ns()

            # Parse ancillary data for the kernel timestamp
            kernel_ts_us = None
            for cmsg_level, cmsg_type, cmsg_data in ancdata:
                if cmsg_level == socket.SOL_SOCKET:
                    # struct timeval: seconds (long) + microseconds (long)
                    # Size depends on platform (8 bytes each on 64-bit)
                    if len(cmsg_data) >= 16:
                        tv_sec, tv_usec = struct.unpack("ll", cmsg_data[:16])
                        kernel_ts_us = tv_sec * 1_000_000 + tv_usec
                        kernel_timestamps.append(kernel_ts_us)
                    elif len(cmsg_data) >= 8:
                        tv_sec, tv_usec = struct.unpack("ii", cmsg_data[:8])
                        kernel_ts_us = tv_sec * 1_000_000 + tv_usec
                        kernel_timestamps.append(kernel_ts_us)

            # Measure send-to-recv in userspace
            rtt_ns = recv_ts - send_ts
            deltas_us.append(rtt_ns / 1000.0)

        except socket.timeout:
            pass

    send_sock.close()
    recv_sock.close()

    if not deltas_us:
        print("  No packets received successfully.")
        return

    # Report
    print(f"  Packets sent/received: {NUM_MESSAGES}/{len(deltas_us)}")
    print(f"\n  Userspace send-to-recv latency (perf_counter):")
    print(f"    Min:    {min(deltas_us):>10.2f} us")
    print(f"    Median: {statistics.median(deltas_us):>10.2f} us")
    print(f"    Mean:   {statistics.mean(deltas_us):>10.2f} us")
    print(f"    Max:    {max(deltas_us):>10.2f} us")

    if len(kernel_timestamps) >= 2:
        # Show kernel timestamp inter-packet deltas
        kt_deltas = []
        for j in range(1, len(kernel_timestamps)):
            d = kernel_timestamps[j] - kernel_timestamps[j - 1]
            kt_deltas.append(d)

        print(f"\n  Kernel timestamp inter-packet delta:")
        print(f"    Min:    {min(kt_deltas):>10} us")
        print(f"    Median: {statistics.median(kt_deltas):>10.0f} us")
        print(f"    Max:    {max(kt_deltas):>10} us")
        print(f"    (Kernel timestamps retrieved from {len(kernel_timestamps)} packets)")
    else:
        print(f"\n  Kernel timestamps: extracted from {len(kernel_timestamps)} packet(s)")
        print(f"  (Need >= 2 for inter-packet analysis)")

    print(f"\n  [HFT note] SO_TIMESTAMP gives software timestamps (~us precision).")
    print(f"  For hardware timestamps (ns precision), use SO_TIMESTAMPING with")
    print(f"  SOF_TIMESTAMPING_RX_HARDWARE on supported NICs (Mellanox, Intel).")
    print(f"  MiFID II requires timestamps accurate to 1 microsecond for most")
    print(f"  trading activities, and 100 microseconds for HFT firms.")


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 59: NETWORK TIMESTAMPS")
    print("=" * 60)

    print("\n--- Solution 1: Clock Source Overhead Comparison ---")
    solution_1()

    print("\n--- Solution 2: Clock Resolution Measurement ---")
    solution_2()

    print("\n--- Solution 3: PTP Offset & Delay Simulation ---")
    solution_3()

    print("\n--- Solution 4: Nanosecond Event Logger ---")
    solution_4()

    print("\n--- Solution 5: Socket Timestamp (SO_TIMESTAMP) Demo ---")
    solution_5()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
