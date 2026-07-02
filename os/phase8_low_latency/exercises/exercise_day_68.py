#!/usr/bin/env python3
"""
Exercise -- Day 68: System Tuning Checklist
=============================================
Phase 8: Low Latency

Focus: The full HFT system tuning stack from BIOS through application layer.
       BIOS settings (C-states, P-states, HyperThreading), kernel boot
       parameters (isolcpus, nohz_full, rcu_nocbs, idle=poll), sysctl
       knobs (swappiness, hugepages, network buffers), NIC tuning
       (ethtool coalescing, ring buffers, offloads), and application-level
       techniques (mlockall, SCHED_FIFO, CPU affinity, TCP_NODELAY,
       memory pre-faulting, startup sequencing).

Prerequisites: os, sys, platform, subprocess, socket, time, struct, ctypes,
               ctypes.util, math
"""

import os
import sys
import platform
import subprocess
import socket
import time
import struct
import ctypes
import ctypes.util
import math
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# QUIZ QUESTIONS
# =============================================================================

QUIZ = """
+======================================================================+
|           DAY 68 QUIZ: SYSTEM TUNING CHECKLIST                       |
+======================================================================+

Q1. In HFT systems the kernel boot parameter idle=poll is used despite
    consuming 100% CPU power on idle cores. Why is this tradeoff
    acceptable?

    A) It saves power by keeping the CPU in a shallow sleep state
    B) It prevents the CPU from entering any sleep state at all,
       eliminating the 2-100+ microsecond wakeup latency that C-states
       incur when new work arrives on an idle core
    C) It makes the CPU run faster by overclocking idle cores
    D) It only affects cores that are not running any application

Q2. What is the combined effect of using isolcpus, nohz_full, and
    rcu_nocbs together on a set of CPU cores?

    A) They each independently speed up the CPU clock frequency
    B) isolcpus removes the cores from the general scheduler so no
       unrelated work lands there, nohz_full stops the periodic timer
       tick eliminating scheduler jitter, and rcu_nocbs offloads RCU
       callback processing -- together they create a near-bare-metal
       execution environment with no kernel-induced interruptions
    C) They disable the cores entirely so only FPGA logic can run
    D) They enable the cores to bypass the kernel and run in ring 0

Q3. Why is HyperThreading (SMT) disabled on HFT servers?

    A) HyperThreading doubles the number of physical cores
    B) Logical siblings share L1/L2 caches, execution units, and TLB
       resources. A sibling thread (even a kernel thread or another
       process) can evict cache lines and compete for execution ports,
       creating unpredictable latency spikes -- the noisy neighbor
       problem at the hardware level
    C) HyperThreading slows down single-threaded performance by 50%
    D) HyperThreading is incompatible with Linux

Q4. What is the correct application startup sequence for an HFT
    trading system?

    A) Begin trading -> allocate memory -> set CPU affinity -> lock pages
    B) Set CPU affinity -> SCHED_FIFO -> allocate memory -> mlockall ->
       begin trading
    C) mlockall (lock future pages) -> allocate memory pool -> pre-fault
       all pages -> set CPU affinity -> set SCHED_FIFO priority -> set
       TCP_NODELAY on sockets -> warm caches -> begin trading
    D) Allocate memory -> begin trading -> mlockall -> set affinity

Q5. If an HFT system uses mlockall to lock pages in RAM, why is
    setting vm.swappiness=0 also necessary?

    A) mlockall and swappiness=0 do exactly the same thing
    B) mlockall only protects the calling process's pages; swappiness=0
       prevents the kernel from swapping other processes' pages, which
       would cause disk I/O contention, page table lock contention,
       and could still trigger reclaim scanning overhead that affects
       the locked process through shared kernel data structures
    C) swappiness=0 makes mlockall run faster
    D) mlockall does not work without swappiness=0

+======================================================================+
"""

QUIZ_ANSWERS = """
+======================================================================+
|          DAY 68 QUIZ ANSWERS                                         |
+======================================================================+

Q1: B
    idle=poll prevents the CPU from entering any C-state deeper than C0.
    Without it, an idle core enters C1 or deeper (C3, C6), saving power
    but requiring 2us (C1) to 100+us (C6) to wake up when an interrupt
    or new task arrives. In HFT, the trading core must respond to a
    market data packet within nanoseconds -- a 100us wakeup penalty is
    unacceptable. idle=poll keeps the core spinning in a tight loop,
    burning power but ensuring sub-microsecond response to new work.
    Combined with intel_idle.max_cstate=0, this is standard practice.

Q2: B
    These three parameters form the holy trinity of HFT core isolation:
    - isolcpus=N removes core N from the CFS scheduler domain. The
      kernel will never schedule arbitrary tasks there. Only explicitly
      pinned tasks (via taskset/sched_setaffinity) run on these cores.
    - nohz_full=N stops the scheduler tick (HZ timer interrupt) on
      core N when it has 0 or 1 runnable tasks. This eliminates the
      periodic 1-10us tick overhead that disrupts cache-hot execution.
    - rcu_nocbs=N offloads RCU callback processing to rcuo kthreads
      on housekeeping cores, preventing deferred kernel cleanup work
      from running on the isolated core and causing latency spikes.
    Together they create an environment where the trading thread runs
    with near-zero kernel interference.

Q3: B
    HyperThreading (SMT) makes two logical cores share one physical
    core's resources: L1 data cache, L1 instruction cache, L2 cache,
    TLB entries, branch predictor state, and execution ports. Even if
    the sibling thread is idle, the kernel may schedule housekeeping
    work there. When the sibling is active, it evicts cache lines the
    trading thread needs, causing 50-200ns reloads from L3 or DRAM.
    It also competes for execution ports, causing pipeline stalls. In
    HFT, predictable latency matters more than throughput -- disabling
    HT eliminates this entire class of interference. BIOS setting:
    disable "Intel Hyper-Threading Technology."

Q4: C
    The correct sequence is critical because each step has dependencies:
    1. mlockall(MCL_CURRENT|MCL_FUTURE) -- lock all current and future
       pages so nothing gets swapped. Must be first before allocations.
    2. Allocate memory pool -- all dynamic memory the app will ever use.
    3. Pre-fault pages -- touch every page (write a byte) to force the
       kernel to back virtual pages with physical frames. Without this,
       first access triggers a page fault (5-50us).
    4. Set CPU affinity -- pin to isolated core. Done after allocation
       because malloc may trigger kernel work we want on housekeeping.
    5. Set SCHED_FIFO -- elevate to real-time priority. Done after
       affinity to avoid running RT on a non-isolated core.
    6. Set TCP_NODELAY -- disable Nagle on trading sockets.
    7. Warm caches -- run the hot path a few thousand times to prime
       instruction and data caches.
    8. Begin trading -- signal readiness to the exchange gateway.

Q5: B
    mlockall prevents the calling process's pages from being swapped
    out, but it does not prevent the kernel from running its memory
    reclaim scanner (kswapd, direct reclaim) on behalf of OTHER
    processes. When swappiness > 0, the kernel may decide to swap out
    other processes' pages, which causes disk I/O (saturating the I/O
    subsystem), takes page table locks (which the locked process may
    also need), and triggers reclaim scanning that walks page lists
    under zone locks. Even though the trading process's pages are
    locked, this kernel-level contention can add microseconds of
    jitter. swappiness=0 tells the kernel to strongly avoid swapping,
    reducing reclaim activity system-wide. Belt and suspenders: mlockall
    protects your pages, swappiness=0 calms the kernel's reclaim path.

+======================================================================+
"""

# =============================================================================
# EXERCISE 1: System Tuning Auditor
# =============================================================================

"""
Exercise 1: System Tuning Auditor
------------------------------------
Read current system settings and compare them against HFT best-practice
recommendations. Check the following where available (gracefully skip
settings that cannot be read on the current OS):

  - vm.swappiness (recommend: 0)
  - Transparent Huge Pages (recommend: never)
  - Number of huge pages allocated (recommend: > 0)
  - CPU frequency governor (recommend: performance)
  - vm.zone_reclaim_mode (recommend: 0)

For each setting, print PASS if the current value matches the HFT
recommendation, FAIL with the current vs recommended value otherwise,
or SKIP if the setting cannot be read on this platform.
"""

def exercise_1():
    pass


# =============================================================================
# EXERCISE 2: TCP_NODELAY Demonstrator
# =============================================================================

"""
Exercise 2: TCP_NODELAY Demonstrator
---------------------------------------
Create a TCP socket and demonstrate the effect of the Nagle algorithm
setting (TCP_NODELAY):

  1. Create a TCP socket
  2. Read the default TCP_NODELAY value (Nagle is ON by default, so
     TCP_NODELAY should be 0)
  3. Enable TCP_NODELAY (disable Nagle)
  4. Verify the new value
  5. Print an explanation of why Nagle's algorithm adds latency in
     HFT: it buffers small writes for up to 200ms waiting for more
     data or an ACK, which is catastrophic for time-critical order
     submission.
  6. Close the socket properly
"""

def exercise_2():
    pass


# =============================================================================
# EXERCISE 3: Tuning Script Generator
# =============================================================================

"""
Exercise 3: Tuning Script Generator
--------------------------------------
Generate a complete bash tuning script (as a multi-line string) that
applies all recommended sysctl and ethtool settings for an HFT system.
The script should include:

  - Sysctl settings: swappiness, zone_reclaim_mode, nr_hugepages,
    net.core.rmem_max, net.core.wmem_max, net.core.busy_poll,
    kernel.sched_rt_runtime_us, transparent_hugepage
  - Ethtool settings for a network interface: rx-usecs 0,
    ring buffer rx 4096, disable GRO/GSO/TSO
  - Comments explaining each setting

Print the generated script with line numbers.
"""

def exercise_3():
    pass


# =============================================================================
# EXERCISE 4: Application Startup Sequence Simulator
# =============================================================================

"""
Exercise 4: Application Startup Sequence Simulator
-----------------------------------------------------
Simulate the correct HFT application startup sequence. For each step,
print what the step does and measure the wall-clock time it takes.
Steps to simulate:

  1. mlockall -- attempt MCL_CURRENT | MCL_FUTURE (or simulate if not
     available / insufficient privileges)
  2. Allocate memory pool -- allocate a large block (e.g., 64 MB)
  3. Pre-fault pages -- write to every page to force physical backing
  4. Set CPU affinity -- attempt to pin to a specific core (or simulate)
  5. Set SCHED_FIFO priority -- attempt to set real-time scheduling
     (or simulate if not root)
  6. Set TCP_NODELAY -- create a socket and disable Nagle
  7. Warm caches -- run a dummy computation loop
  8. Ready to trade -- print final status

Report the total startup time.
"""

def exercise_4():
    pass


# =============================================================================
# EXERCISE 5: Latency Source Identifier
# =============================================================================

"""
Exercise 5: Latency Source Identifier
---------------------------------------
Given a set of observed latency symptoms (provided as scenario
descriptions), identify the most likely cause from the system tuning
checklist and recommend specific fixes.

Implement a function that takes a symptom description string and
returns a diagnosis with:
  - Likely root cause
  - Affected tuning layer (BIOS / Boot / Sysctl / NIC / Application)
  - Recommended fix (specific command or setting)

Test with at least 5 different symptom scenarios:
  1. "Periodic 4ms latency spikes every 1 second"
  2. "Latency doubles when a second process starts on the server"
  3. "First trade of the day has 50us latency, subsequent trades are 5us"
  4. "Sporadic 200ms freezes under memory pressure"
  5. "Small TCP messages are delayed by up to 200ms"
"""

def exercise_5():
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """System Tuning Auditor"""
    print("=" * 70)
    print("SOLUTION 1: System Tuning Auditor")
    print("=" * 70)

    is_linux = platform.system() == "Linux"

    recommendations = {
        "vm.swappiness": {
            "path": "/proc/sys/vm/swappiness",
            "recommended": "0",
            "description": "Memory swappiness (0 = avoid swapping)"
        },
        "transparent_hugepages": {
            "path": "/sys/kernel/mm/transparent_hugepage/enabled",
            "recommended": "never",
            "description": "Transparent Huge Pages (never = disabled)"
        },
        "nr_hugepages": {
            "path": "/proc/sys/vm/nr_hugepages",
            "recommended": ">0",
            "description": "Explicit huge pages allocated (should be > 0)"
        },
        "zone_reclaim_mode": {
            "path": "/proc/sys/vm/zone_reclaim_mode",
            "recommended": "0",
            "description": "Zone reclaim mode (0 = disabled)"
        },
    }

    results = {"PASS": 0, "FAIL": 0, "SKIP": 0}

    print(f"\n{'Setting':<28} {'Status':<8} {'Current':<20} {'Recommended':<15}")
    print("-" * 70)

    for name, info in recommendations.items():
        if not is_linux:
            status = "SKIP"
            current = "N/A (not Linux)"
            results["SKIP"] += 1
            print(f"{name:<28} {status:<8} {current:<20} {info['recommended']:<15}")
            continue

        try:
            with open(info["path"], "r") as f:
                raw = f.read().strip()

            # THP has format like "always defer [never]"
            if name == "transparent_hugepages":
                if "[" in raw:
                    # Extract the active setting in brackets
                    current = raw.split("[")[1].split("]")[0]
                else:
                    current = raw
            else:
                current = raw

            # Check against recommendation
            if info["recommended"] == ">0":
                passed = int(current) > 0
            elif info["recommended"] == "never":
                passed = current == "never"
            else:
                passed = current == info["recommended"]

            status = "PASS" if passed else "FAIL"
            results[status] += 1
            print(f"{name:<28} {status:<8} {current:<20} {info['recommended']:<15}")

        except (FileNotFoundError, PermissionError, ValueError) as e:
            status = "SKIP"
            results["SKIP"] += 1
            print(f"{name:<28} {status:<8} {'error: ' + str(e)[:12]:<20} {info['recommended']:<15}")

    # Check CPU governor (different path structure)
    gov_name = "cpu_governor"
    gov_path = "/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor"
    if is_linux:
        try:
            with open(gov_path, "r") as f:
                current = f.read().strip()
            passed = current == "performance"
            status = "PASS" if passed else "FAIL"
            results[status] += 1
            print(f"{gov_name:<28} {status:<8} {current:<20} {'performance':<15}")
        except (FileNotFoundError, PermissionError):
            results["SKIP"] += 1
            print(f"{gov_name:<28} {'SKIP':<8} {'not available':<20} {'performance':<15}")
    else:
        results["SKIP"] += 1
        print(f"{gov_name:<28} {'SKIP':<8} {'N/A (not Linux)':<20} {'performance':<15}")

    print("-" * 70)
    print(f"\nAudit Summary: {results['PASS']} PASS, "
          f"{results['FAIL']} FAIL, {results['SKIP']} SKIP")

    if not is_linux:
        print("\n[Note] Running on non-Linux platform -- most checks are skipped.")
        print("       In production, this auditor would run on a Linux HFT server")
        print("       and flag any deviations from optimal settings.")

    print()


def solution_2():
    """TCP_NODELAY Demonstrator"""
    print("=" * 70)
    print("SOLUTION 2: TCP_NODELAY Demonstrator")
    print("=" * 70)

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    try:
        # Step 1: Read default TCP_NODELAY value
        default_nodelay = sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY)
        print(f"\n1. Created TCP socket (fd={sock.fileno()})")
        print(f"2. Default TCP_NODELAY value: {default_nodelay}")
        print(f"   -> Nagle's algorithm is {'DISABLED' if default_nodelay else 'ENABLED (default)'}")

        # Step 2: Enable TCP_NODELAY
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        new_nodelay = sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY)
        print(f"\n3. Set TCP_NODELAY = 1")
        print(f"4. Verified TCP_NODELAY value: {new_nodelay}")
        print(f"   -> Nagle's algorithm is {'DISABLED' if new_nodelay else 'ENABLED'}")

        # Step 3: Explain why Nagle hurts HFT
        print(f"\n5. Why Nagle's algorithm is catastrophic for HFT:")
        print(f"   -----------------------------------------------")
        print(f"   Nagle's algorithm (RFC 896) buffers small TCP segments,")
        print(f"   waiting for one of two conditions before sending:")
        print(f"     a) Enough data accumulates to fill an MSS (~1460 bytes)")
        print(f"     b) The ACK for the previous segment arrives")
        print(f"")
        print(f"   The ACK wait can take up to 200ms (delayed ACK timer on")
        print(f"   the receiver). For HFT order messages (typically 50-200")
        print(f"   bytes), this means:")
        print(f"     - Without TCP_NODELAY: order sits in buffer up to 200ms")
        print(f"     - With TCP_NODELAY:    order is sent immediately")
        print(f"")
        print(f"   200ms = 200,000 microseconds. In a market where price")
        print(f"   changes happen in single-digit microseconds, this delay")
        print(f"   makes the difference between profit and loss.")
        print(f"")
        print(f"   TCP_NODELAY tells the kernel: send every write() to the")
        print(f"   wire immediately, regardless of segment size.")

    finally:
        sock.close()
        print(f"\n6. Socket closed.")

    print()


def solution_3():
    """Tuning Script Generator"""
    print("=" * 70)
    print("SOLUTION 3: Tuning Script Generator")
    print("=" * 70)

    script = '''#!/bin/bash
# =============================================================
# HFT System Tuning Script
# Generated for low-latency trading infrastructure
# Run as root: sudo bash hft_tune.sh
# =============================================================
set -euo pipefail

IFACE="${1:-eth0}"  # Network interface, override via argument

echo "=== HFT System Tuning: Starting ==="
echo "Target NIC: $IFACE"

# ---------------------------------------------------------
# SYSCTL: Memory settings
# ---------------------------------------------------------

# Disable swapping -- we use mlockall, but belt-and-suspenders
sysctl -w vm.swappiness=0

# Disable zone reclaim -- prevents NUMA zone rebalancing stalls
sysctl -w vm.zone_reclaim_mode=0

# Allocate 1024 x 2MB huge pages = 2GB for application memory pools
sysctl -w vm.nr_hugepages=1024

# Disable transparent huge pages -- they cause compaction stalls
echo never > /sys/kernel/mm/transparent_hugepage/enabled
echo never > /sys/kernel/mm/transparent_hugepage/defrag

# ---------------------------------------------------------
# SYSCTL: Network buffer sizes (16 MB each)
# ---------------------------------------------------------

# Max socket receive buffer -- room for burst market data
sysctl -w net.core.rmem_max=16777216

# Max socket send buffer -- room for burst order submission
sysctl -w net.core.wmem_max=16777216

# Default socket receive buffer
sysctl -w net.core.rmem_default=16777216

# Default socket send buffer
sysctl -w net.core.wmem_default=16777216

# ---------------------------------------------------------
# SYSCTL: Network busy polling
# ---------------------------------------------------------

# Busy-poll for 50us before blocking on socket reads
# Trades CPU for latency: the kernel spins polling the NIC
# instead of sleeping and waiting for an interrupt
sysctl -w net.core.busy_poll=50
sysctl -w net.core.busy_read=50

# ---------------------------------------------------------
# SYSCTL: Scheduler -- allow RT tasks to use 100% of CPU
# ---------------------------------------------------------

# Default is 950000 (95%) -- RT tasks get throttled 50ms/sec
# Set to -1 to disable RT throttling entirely
# WARNING: a runaway RT task will make the core unresponsive
sysctl -w kernel.sched_rt_runtime_us=-1

# ---------------------------------------------------------
# ETHTOOL: NIC interrupt coalescing -- disable for lowest latency
# ---------------------------------------------------------

# Set RX interrupt coalescing to 0us
# Default is ~50us (batches interrupts to reduce CPU load)
# We want every packet to trigger an immediate interrupt
ethtool -C "$IFACE" rx-usecs 0 tx-usecs 0 || true

# ---------------------------------------------------------
# ETHTOOL: NIC ring buffer -- increase to handle bursts
# ---------------------------------------------------------

# Increase RX ring buffer to 4096 descriptors
# Prevents packet drops during market data bursts
ethtool -G "$IFACE" rx 4096 || true

# ---------------------------------------------------------
# ETHTOOL: Disable NIC offloads -- they add latency and jitter
# ---------------------------------------------------------

# GRO (Generic Receive Offload) -- batches packets, adds latency
ethtool -K "$IFACE" gro off || true

# GSO (Generic Segmentation Offload) -- defers segmentation
ethtool -K "$IFACE" gso off || true

# TSO (TCP Segmentation Offload) -- defers segmentation to NIC
ethtool -K "$IFACE" tso off || true

# LRO (Large Receive Offload) -- coalesces packets
ethtool -K "$IFACE" lro off || true

# ---------------------------------------------------------
# CPU frequency governor -- lock to maximum
# ---------------------------------------------------------

for cpu in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do
    echo performance > "$cpu" 2>/dev/null || true
done

echo ""
echo "=== HFT System Tuning: Complete ==="
echo "Reminder: also verify BIOS settings:"
echo "  - C-states:        DISABLED"
echo "  - P-states:        DISABLED (or Hardware P-states only)"
echo "  - HyperThreading:  DISABLED"
echo "  - Power profile:   PERFORMANCE"
echo "  - Turbo Boost:     ENABLED (or disabled for consistency)"
echo ""
echo "Reminder: also verify kernel boot parameters:"
echo "  isolcpus=2-7 nohz_full=2-7 rcu_nocbs=2-7"
echo "  idle=poll intel_idle.max_cstate=0 tsc=reliable"
echo "  transparent_hugepage=never"
'''

    print("\nGenerated HFT Tuning Script:")
    print("-" * 60)
    for i, line in enumerate(script.strip().split("\n"), 1):
        print(f"  {i:3d} | {line}")
    print("-" * 60)
    print(f"\nTotal lines: {len(script.strip().split(chr(10)))}")
    print()


def solution_4():
    """Application Startup Sequence Simulator"""
    print("=" * 70)
    print("SOLUTION 4: Application Startup Sequence Simulator")
    print("=" * 70)

    total_start = time.perf_counter()
    step_times = []

    def timed_step(step_num, name, func):
        """Execute a step and measure its duration."""
        print(f"\n  Step {step_num}: {name}")
        start = time.perf_counter()
        result = func()
        elapsed_us = (time.perf_counter() - start) * 1_000_000
        step_times.append((name, elapsed_us))
        print(f"    -> Completed in {elapsed_us:,.0f} us")
        if result:
            print(f"    -> {result}")
        return elapsed_us

    print("\n--- HFT Application Startup Sequence ---\n")

    # Step 1: mlockall
    def do_mlockall():
        if platform.system() == "Linux":
            try:
                libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
                MCL_CURRENT = 1
                MCL_FUTURE = 2
                ret = libc.mlockall(MCL_CURRENT | MCL_FUTURE)
                if ret == 0:
                    return "mlockall(MCL_CURRENT|MCL_FUTURE) succeeded"
                else:
                    errno = ctypes.get_errno()
                    return f"mlockall failed (errno={errno}) -- need root or CAP_IPC_LOCK"
            except OSError as e:
                return f"mlockall not available: {e}"
        else:
            return f"Simulated on {platform.system()} (mlockall is Linux-specific)"

    timed_step(1, "mlockall -- Lock all pages in RAM", do_mlockall)

    # Step 2: Allocate memory pool
    POOL_SIZE = 64 * 1024 * 1024  # 64 MB

    def do_allocate():
        pool = bytearray(POOL_SIZE)
        # Store reference to prevent GC
        do_allocate.pool = pool
        return f"Allocated {POOL_SIZE // (1024*1024)} MB memory pool"

    timed_step(2, "Allocate memory pool", do_allocate)

    # Step 3: Pre-fault all pages
    PAGE_SIZE = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096

    def do_prefault():
        pool = do_allocate.pool
        pages_touched = 0
        for offset in range(0, len(pool), PAGE_SIZE):
            pool[offset] = 0x42  # Write to force page fault / physical backing
            pages_touched += 1
        return f"Pre-faulted {pages_touched} pages ({PAGE_SIZE} bytes each)"

    timed_step(3, "Pre-fault all pages", do_prefault)

    # Step 4: Set CPU affinity
    def do_affinity():
        target_core = 2  # Typical isolated core
        if platform.system() == "Linux":
            try:
                os.sched_setaffinity(0, {target_core})
                actual = os.sched_getaffinity(0)
                return f"Pinned to core(s): {actual}"
            except (AttributeError, PermissionError, OSError) as e:
                return f"Could not set affinity: {e} (simulated: pin to core {target_core})"
        else:
            return f"Simulated on {platform.system()}: would pin to core {target_core}"

    timed_step(4, "Set CPU affinity", do_affinity)

    # Step 5: Set SCHED_FIFO
    def do_sched_fifo():
        if platform.system() == "Linux":
            try:
                SCHED_FIFO = 1
                param = os.sched_param(50)  # Priority 50 (range 1-99)
                os.sched_setscheduler(0, SCHED_FIFO, param)
                return "SCHED_FIFO priority 50 set successfully"
            except (AttributeError, PermissionError, OSError) as e:
                return f"Could not set SCHED_FIFO: {e} (need root or CAP_SYS_NICE)"
        else:
            return f"Simulated on {platform.system()}: would set SCHED_FIFO priority 50"

    timed_step(5, "Set SCHED_FIFO real-time priority", do_sched_fifo)

    # Step 6: TCP_NODELAY
    def do_tcp_nodelay():
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            val = sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY)
            return f"TCP_NODELAY={val} on fd={sock.fileno()}"
        finally:
            sock.close()

    timed_step(6, "Set TCP_NODELAY on trading socket", do_tcp_nodelay)

    # Step 7: Warm caches
    def do_warm_caches():
        # Simulate a hot-path computation to prime instruction + data caches
        pool = do_allocate.pool
        checksum = 0
        iterations = 10000
        for i in range(iterations):
            # Access pattern that mimics order book operations
            idx = (i * 64) % len(pool)
            checksum += pool[idx]
            checksum &= 0xFFFFFFFF
        return f"Warmed caches with {iterations} iterations (checksum={checksum:#x})"

    timed_step(7, "Warm instruction and data caches", do_warm_caches)

    # Step 8: Ready
    def do_ready():
        return "READY TO TRADE -- all systems nominal"

    timed_step(8, "Signal readiness", do_ready)

    # Summary
    total_us = (time.perf_counter() - total_start) * 1_000_000
    print("\n--- Startup Timing Summary ---\n")
    print(f"  {'Step':<45} {'Time (us)':>12}")
    print(f"  {'-'*45} {'-'*12}")
    for name, us in step_times:
        bar = "#" * max(1, int(us / (total_us / 40)))
        print(f"  {name:<45} {us:>12,.0f}  {bar}")
    print(f"  {'-'*45} {'-'*12}")
    print(f"  {'TOTAL':<45} {total_us:>12,.0f}")
    print()

    # Clean up
    del do_allocate.pool


def solution_5():
    """Latency Source Identifier"""
    print("=" * 70)
    print("SOLUTION 5: Latency Source Identifier")
    print("=" * 70)

    # Knowledge base: symptoms -> diagnoses
    diagnoses = [
        {
            "symptom": "Periodic 4ms latency spikes every 1 second",
            "cause": "Scheduler tick (timer interrupt) firing on the trading core. "
                     "With HZ=250, the tick fires every 4ms. The tick handler runs "
                     "for 1-10us, evicts cache lines, and causes jitter.",
            "layer": "Boot Parameters",
            "fix": "Add nohz_full=<trading_cores> to kernel boot parameters. "
                   "This stops the periodic tick when a single task is running. "
                   "Also verify isolcpus includes the same cores."
        },
        {
            "symptom": "Latency doubles when a second process starts on the server",
            "cause": "HyperThreading (SMT) is enabled. The new process is scheduled "
                     "on the sibling logical core, sharing L1/L2 caches, TLB, and "
                     "execution units with the trading thread. Cache eviction from "
                     "the sibling causes 50-200ns reload penalties per access.",
            "layer": "BIOS",
            "fix": "Disable HyperThreading in BIOS (Intel: 'Hyper-Threading "
                   "Technology' = Disabled). If HT cannot be disabled, use isolcpus "
                   "to isolate BOTH sibling cores and pin trading to one of them."
        },
        {
            "symptom": "First trade of the day has 50us latency, subsequent trades are 5us",
            "cause": "Cold caches and/or page faults on first access. The application "
                     "did not pre-fault its memory pool or warm its instruction/data "
                     "caches before the first trade. The 50us penalty is from minor "
                     "page faults (kernel allocating physical frames) and L1/L2 cache "
                     "misses hitting L3 or DRAM.",
            "layer": "Application",
            "fix": "Add a warmup phase to the startup sequence: after allocating the "
                   "memory pool, write to every page (pre-fault), then run the hot "
                   "path 1000+ times to prime instruction and data caches. Only "
                   "signal readiness to the exchange after warmup completes."
        },
        {
            "symptom": "Sporadic 200ms freezes under memory pressure",
            "cause": "The kernel is entering direct memory reclaim or triggering "
                     "transparent huge page compaction. Even with mlockall, if other "
                     "processes consume memory and vm.swappiness > 0, the kernel's "
                     "reclaim path runs under zone locks that can block the trading "
                     "process. THP compaction can stall allocations for hundreds of "
                     "milliseconds while it defragments physical memory.",
            "layer": "Sysctl",
            "fix": "Set vm.swappiness=0, disable THP (echo never > "
                   "/sys/kernel/mm/transparent_hugepage/enabled), use explicit huge "
                   "pages (vm.nr_hugepages=N), and ensure the application calls "
                   "mlockall(MCL_CURRENT|MCL_FUTURE) at startup."
        },
        {
            "symptom": "Small TCP messages are delayed by up to 200ms",
            "cause": "Nagle's algorithm (enabled by default) is buffering small TCP "
                     "segments. It holds data until either an MSS-worth (~1460 bytes) "
                     "accumulates or the ACK for the previous segment arrives. The "
                     "receiver's delayed ACK timer (typically 40-200ms) determines "
                     "how long the data sits in the send buffer.",
            "layer": "Application",
            "fix": "Set TCP_NODELAY=1 on all trading sockets: "
                   "sock.setsockopt(IPPROTO_TCP, TCP_NODELAY, 1). Also consider "
                   "TCP_QUICKACK=1 on the receive side to disable delayed ACKs."
        },
    ]

    def diagnose(symptom_query):
        """Find the best matching diagnosis for a symptom description."""
        # Simple keyword matching -- production would use more sophisticated matching
        best_match = None
        best_score = 0

        # Build keyword sets for matching
        query_words = set(symptom_query.lower().split())

        for diag in diagnoses:
            symptom_words = set(diag["symptom"].lower().split())
            overlap = len(query_words & symptom_words)
            if overlap > best_score:
                best_score = overlap
                best_match = diag

        return best_match

    print("\n--- Latency Diagnosis Engine ---\n")

    test_scenarios = [
        "Periodic 4ms latency spikes every 1 second",
        "Latency doubles when a second process starts on the server",
        "First trade of the day has 50us latency, subsequent trades are 5us",
        "Sporadic 200ms freezes under memory pressure",
        "Small TCP messages are delayed by up to 200ms",
    ]

    for i, scenario in enumerate(test_scenarios, 1):
        print(f"Scenario {i}: \"{scenario}\"")
        print("-" * 60)

        diag = diagnose(scenario)
        if diag:
            print(f"  Root Cause:  {diag['cause']}")
            print(f"  Layer:       {diag['layer']}")
            print(f"  Fix:         {diag['fix']}")
        else:
            print("  No matching diagnosis found.")
        print()

    # Print the tuning stack summary
    print("=" * 60)
    print("THE HFT TUNING STACK (bottom to top)")
    print("=" * 60)
    layers = [
        ("BIOS",        "Disable C-states, P-states, HyperThreading; Performance mode"),
        ("Boot Params", "isolcpus, nohz_full, rcu_nocbs, idle=poll, tsc=reliable"),
        ("Sysctl",      "swappiness=0, nr_hugepages, rmem/wmem_max, busy_poll"),
        ("NIC",         "ethtool: rx-usecs 0, rx 4096, disable GRO/GSO/TSO"),
        ("Application", "mlockall, SCHED_FIFO, affinity, TCP_NODELAY, pre-fault"),
    ]
    for layer, settings in layers:
        print(f"  [{layer:<12}] {settings}")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print()
    print("#" * 70)
    print("#  DAY 68: SYSTEM TUNING CHECKLIST                                  #")
    print("#  Phase 8: Low Latency -- HFT Interview Preparation                #")
    print("#" * 70)

    # Print quiz
    print(QUIZ)

    # Print answers
    print(QUIZ_ANSWERS)

    # Run all solutions
    print()

    solution_1()
    solution_2()
    solution_3()
    solution_4()
    solution_5()

    print("=" * 70)
    print("DAY 68 COMPLETE")
    print("=" * 70)
    print()
    print("Key Takeaways:")
    print("  1. Tuning is layered: BIOS -> Boot -> Sysctl -> NIC -> Application")
    print("  2. Each layer addresses a different source of jitter/latency")
    print("  3. Missing ANY layer leaves latency on the table")
    print("  4. Application startup sequence ORDER matters (mlockall first)")
    print("  5. Belt-and-suspenders: redundant protections at multiple layers")
    print()
