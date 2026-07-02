#!/usr/bin/env python3
"""
Exercise -- Day 65: Kernel Bypass in Practice
===============================================
Phase 8: Low Latency

Focus: DPDK poll-mode drivers, AF_XDP ring semantics, OpenOnload transparent
       bypass, zero-copy networking, poll vs interrupt mode tradeoffs, and
       understanding what you lose when you bypass the kernel network stack.
       These are the primary mechanisms HFT firms use to shave microseconds
       off market data ingestion and order submission paths.

Instructions:
    1. Read the quiz and answer before revealing solutions.
    2. Implement each exercise function from its docstring spec.
    3. Compare your output to the reference solutions at the bottom.

Prerequisites: time, threading, struct, mmap, random, math, os, socket
"""

import time
import threading
import struct
import mmap
import random
import math
import os
import socket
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
|          DAY 65 QUIZ: KERNEL BYPASS IN PRACTICE                      |
+======================================================================+

Q1. Walk through the layers of the Linux kernel network stack and the
    approximate latency cost of each when receiving a UDP packet:

    A) NIC DMA -> user recv() -- single copy, ~1us total
    B) NIC DMA -> hard IRQ (~0.5us) -> softIRQ/NAPI (~1-3us) ->
       protocol stack processing (~1-2us) -> socket buffer copy to
       userspace via copy_to_user (~1-3us) -> syscall overhead (~0.5us)
       = total 5-15us
    C) NIC -> kernel -> user -- two context switches, ~50us total
    D) NIC -> ring buffer -> user mmap -- zero-copy, ~2us total

    Answer: B

Q2. When would you choose DPDK over AF_XDP, and vice versa?

    A) DPDK for any Linux system; AF_XDP only for Solarflare NICs
    B) DPDK when you need absolute minimum latency (0.5-1us) and can
       dedicate full cores and NICs to your application; AF_XDP when
       you need kernel coexistence (firewall, tcpdump, other apps
       sharing the NIC) with good bypass performance (1-3us)
    C) AF_XDP is always faster because eBPF runs in kernel space
    D) DPDK for UDP only; AF_XDP for TCP and UDP

    Answer: B

Q3. What is a poll-mode driver and why does it reduce latency compared
    to interrupt-driven I/O?

    A) It polls the OS scheduler for available CPU time, reducing
       context switches
    B) A driver that continuously checks the NIC descriptor ring for
       new packets in a tight loop, eliminating interrupt delivery
       latency (~2-5us), interrupt coalescing delays, softIRQ
       scheduling, and context switch overhead -- at the cost of
       burning 100% of one or more CPU cores
    C) It uses select()/poll() syscalls which are faster than read()
    D) It polls the kernel network stack for new socket data

    Answer: B

Q4. What capabilities do you lose when you bypass the kernel network
    stack entirely (e.g., with DPDK)?

    A) Nothing -- kernel bypass is strictly superior
    B) You lose: iptables/nftables firewall rules, tcpdump/Wireshark
       packet capture, kernel TCP/IP stack (must implement in userspace
       or use a library), network namespace isolation, standard socket
       API compatibility, and kernel security features (SELinux network
       policy, audit logging)
    C) You only lose TCP support; UDP works identically
    D) You lose hardware offload capabilities like checksum offload

    Answer: B

Q5. How does OpenOnload's LD_PRELOAD approach work, and what is its
    key tradeoff?

    A) It replaces the kernel with a custom microkernel for networking
    B) It intercepts standard socket API calls (socket, bind, send,
       recv) via LD_PRELOAD, redirecting them to a userspace network
       stack that talks directly to Solarflare NICs. The tradeoff is
       that it only works with Solarflare/Xilinx NICs and provides
       moderate bypass (2-5us) compared to DPDK (0.5-1us), but
       requires zero application code changes
    C) It preloads network data into CPU cache before the application
       requests it
    D) It replaces libc entirely with a networking-optimized version

    Answer: B
"""

# =============================================================================
# EXERCISE STUBS
# =============================================================================

def exercise_1():
    """
    Kernel Path Latency Calculator
    ================================
    Model each layer of the Linux kernel network stack with its latency
    contribution (min/typical/max in microseconds):

        1. Hard IRQ from NIC:         0.3 / 0.5 / 1.0 us
        2. softIRQ / NAPI polling:    1.0 / 2.0 / 3.0 us
        3. Protocol stack (IP/UDP):   0.5 / 1.0 / 2.0 us
        4. Socket buffer + copy:      0.5 / 1.5 / 3.0 us
        5. Syscall overhead (recv):   0.2 / 0.5 / 1.0 us
        6. Context switch (if needed):0.0 / 1.0 / 5.0 us

    Calculate the total best/typical/worst case latency through the
    kernel path. Then compare against bypass technologies:
        - DPDK:       0.3 / 0.7 / 1.0 us
        - AF_XDP:     0.5 / 1.5 / 3.0 us
        - OpenOnload: 1.0 / 3.0 / 5.0 us

    Print a formatted comparison table showing the latency savings of
    each bypass technology vs the kernel path.
    """
    pass


def exercise_2():
    """
    Zero-Copy vs Copy Benchmark
    =============================
    Simulate the difference between copy-based and zero-copy packet
    processing for varying packet sizes.

    Copy-based path (kernel default):
        - NIC DMA writes to kernel buffer (simulate with bytearray)
        - memcpy #1: kernel buffer -> socket buffer
        - memcpy #2: socket buffer -> userspace via copy_to_user
        - Application reads from userspace buffer

    Zero-copy path (DPDK / AF_XDP):
        - NIC DMA writes directly to userspace-mapped buffer (mmap)
        - Application reads via pointer offset (no copy)

    Test with packet sizes: 64, 128, 512, 1024, 1500, 9000 bytes
    Process 100,000 packets for each size in each mode.
    Report throughput (packets/sec) and per-packet latency for both.
    """
    pass


def exercise_3():
    """
    Poll Mode vs Interrupt Mode Simulator
    ========================================
    Simulate two event notification strategies:

    Poll mode (DPDK-style):
        - Dedicated thread runs a tight loop checking a shared flag
        - When producer sets the flag, consumer sees it on next iteration
        - Latency = time between flag set and flag read
        - CPU usage: 100% always

    Interrupt mode (kernel-style):
        - Consumer blocks on threading.Event.wait()
        - Producer calls event.set() to wake consumer
        - Latency = time to wake blocked thread
        - CPU usage: near 0% when idle

    Run 1000 event deliveries for each mode. Collect latency samples.
    Report: min, median, mean, p99, max latency for each mode.
    Show the latency vs CPU cost tradeoff.
    """
    pass


def exercise_4():
    """
    Bypass Architecture Decision Matrix
    ======================================
    Given a set of requirements, score DPDK, AF_XDP, and OpenOnload
    on how well each fits. Requirements to evaluate:

        1. Latency target (sub-1us / 1-3us / 3-5us / >5us)
        2. NIC vendor (Solarflare/Xilinx, Intel, Mellanox, Any)
        3. Kernel coexistence (need firewall/tcpdump? yes/no)
        4. TCP support needed (yes/no)
        5. Code modification allowed (yes/no)
        6. CPU budget (dedicated cores OK / must share)

    Build 3-4 HFT scenario profiles (e.g., "market data feed handler",
    "order gateway", "risk engine", "surveillance system") and run each
    through the decision matrix. Print ranked recommendations with
    scores and reasoning.
    """
    pass


def exercise_5():
    """
    AF_XDP Ring Buffer Descriptor Simulator
    ==========================================
    Implement the four-ring AF_XDP UMEM model:

        FILL ring:       Userspace -> Kernel (empty buffer addrs for RX)
        RX ring:         Kernel -> Userspace (received packet descriptors)
        TX ring:         Userspace -> Kernel (packet descriptors to send)
        COMPLETION ring: Kernel -> Userspace (sent packet addrs, now free)

    Each ring is a fixed-size circular buffer of descriptors (addr, len).
    Simulate a packet receive + transmit echo flow:
        1. Userspace posts buffer addresses to FILL ring
        2. "Kernel" (simulated) moves entries from FILL to RX with data
        3. Userspace reads RX ring, processes packet
        4. Userspace posts response to TX ring
        5. "Kernel" sends TX, posts address to COMPLETION ring
        6. Userspace recycles COMPLETION addrs back to FILL ring

    Run 50 packets through the pipeline, printing ring states at each
    step for the first 3 packets, then summary statistics for all 50.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """Kernel Path Latency Calculator"""
    print("=" * 70)
    print("  SOLUTION 1: Kernel Path Latency Calculator")
    print("=" * 70)

    # Kernel stack layers: (name, min_us, typical_us, max_us)
    kernel_layers = [
        ("Hard IRQ (NIC -> CPU)",      0.3, 0.5, 1.0),
        ("softIRQ / NAPI polling",     1.0, 2.0, 3.0),
        ("Protocol stack (IP/UDP)",    0.5, 1.0, 2.0),
        ("Socket buffer + copy_to_user", 0.5, 1.5, 3.0),
        ("Syscall overhead (recv)",    0.2, 0.5, 1.0),
        ("Context switch (if needed)", 0.0, 1.0, 5.0),
    ]

    # Bypass technologies: (name, min_us, typical_us, max_us)
    bypass_techs = [
        ("DPDK (poll-mode, hugepages)",  0.3, 0.7, 1.0),
        ("AF_XDP (eBPF + UMEM rings)",   0.5, 1.5, 3.0),
        ("OpenOnload (LD_PRELOAD)",       1.0, 3.0, 5.0),
    ]

    print("\n  --- Kernel Network Stack Breakdown ---")
    print(f"  {'Layer':<35} {'Min':>6} {'Typ':>6} {'Max':>6}  (us)")
    print(f"  {'-'*35} {'-'*6} {'-'*6} {'-'*6}")

    total_min = 0.0
    total_typ = 0.0
    total_max = 0.0

    for name, lo, mid, hi in kernel_layers:
        print(f"  {name:<35} {lo:>6.1f} {mid:>6.1f} {hi:>6.1f}")
        total_min += lo
        total_typ += mid
        total_max += hi

    print(f"  {'-'*35} {'-'*6} {'-'*6} {'-'*6}")
    print(f"  {'TOTAL KERNEL PATH':<35} {total_min:>6.1f} {total_typ:>6.1f} {total_max:>6.1f}")

    print("\n  --- Bypass Technology Latencies ---")
    print(f"  {'Technology':<35} {'Min':>6} {'Typ':>6} {'Max':>6}  (us)")
    print(f"  {'-'*35} {'-'*6} {'-'*6} {'-'*6}")

    for name, lo, mid, hi in bypass_techs:
        print(f"  {name:<35} {lo:>6.1f} {mid:>6.1f} {hi:>6.1f}")

    print("\n  --- Latency Savings vs Kernel Path ---")
    print(f"  {'Technology':<35} {'Typ Save':>9} {'Typ %':>7} {'Max Save':>9} {'Max %':>7}")
    print(f"  {'-'*35} {'-'*9} {'-'*7} {'-'*9} {'-'*7}")

    for name, lo, mid, hi in bypass_techs:
        typ_save = total_typ - mid
        typ_pct = (typ_save / total_typ) * 100
        max_save = total_max - hi
        max_pct = (max_save / total_max) * 100
        print(f"  {name:<35} {typ_save:>8.1f}us {typ_pct:>6.1f}% {max_save:>8.1f}us {max_pct:>6.1f}%")

    # Throughput comparison at line rate
    print("\n  --- Throughput Implication (64-byte packets) ---")
    line_rate_10g_pps = 14_880_952  # theoretical 10GbE line rate for 64B
    for name, lo, mid, hi in [("Kernel path", total_min, total_typ, total_max)] + bypass_techs:
        max_pps = 1_000_000 / mid  # packets/sec per core at typical latency
        pct_line = (max_pps / line_rate_10g_pps) * 100
        print(f"  {name:<35} {max_pps:>12,.0f} pkt/s/core ({pct_line:>5.1f}% of 10G line rate)")

    print()


def solution_2():
    """Zero-Copy vs Copy Benchmark"""
    print("=" * 70)
    print("  SOLUTION 2: Zero-Copy vs Copy Benchmark")
    print("=" * 70)

    packet_sizes = [64, 128, 512, 1024, 1500, 9000]
    num_packets = 100_000

    print(f"\n  Processing {num_packets:,} packets per size per mode")
    print(f"\n  {'Size':>6} | {'--- Copy-Based (2x memcpy) ---':^32} | {'--- Zero-Copy (ptr only) ---':^32} | {'Speedup':>8}")
    print(f"  {'(B)':>6} | {'Latency/pkt':>14} {'Throughput':>16} | {'Latency/pkt':>14} {'Throughput':>16} | {'':>8}")
    print(f"  {'-'*6}-+-{'-'*32}-+-{'-'*32}-+-{'-'*8}")

    for pkt_size in packet_sizes:
        # Simulate kernel copy-based path
        # Allocate "NIC DMA buffer" (kernel)
        nic_buf = bytearray(os.urandom(pkt_size))

        # Copy-based: two memcpy operations per packet
        start = time.perf_counter()
        for _ in range(num_packets):
            # memcpy 1: NIC DMA buffer -> socket buffer (kernel internal)
            sk_buf = bytearray(nic_buf)
            # memcpy 2: socket buffer -> userspace (copy_to_user)
            user_buf = bytearray(sk_buf)
            # "Process" -- read first byte
            _ = user_buf[0]
        copy_elapsed = time.perf_counter() - start
        copy_per_pkt_ns = (copy_elapsed / num_packets) * 1e9
        copy_pps = num_packets / copy_elapsed

        # Zero-copy: use mmap-backed buffer, pointer arithmetic only
        # Simulate with memoryview (no copy, just a view)
        shared_region = mmap.mmap(-1, pkt_size * 2)
        shared_region.write(nic_buf)
        shared_region.seek(0)
        mv = memoryview(shared_region)

        start = time.perf_counter()
        for _ in range(num_packets):
            # Zero-copy: NIC DMA writes to userspace-visible buffer
            # Application reads via memoryview slice (no copy)
            pkt_view = mv[:pkt_size]
            # "Process" -- read first byte
            _ = pkt_view[0]
        zc_elapsed = time.perf_counter() - start
        zc_per_pkt_ns = (zc_elapsed / num_packets) * 1e9
        zc_pps = num_packets / zc_elapsed

        del pkt_view
        del mv
        shared_region.close()

        speedup = copy_per_pkt_ns / zc_per_pkt_ns if zc_per_pkt_ns > 0 else 0

        print(f"  {pkt_size:>6} | {copy_per_pkt_ns:>10.0f} ns  {copy_pps:>13,.0f} p/s | {zc_per_pkt_ns:>10.0f} ns  {zc_pps:>13,.0f} p/s | {speedup:>6.1f}x")

    print(f"\n  Key Insight:")
    print(f"    - Copy cost grows linearly with packet size (memcpy is O(n))")
    print(f"    - Zero-copy cost is nearly constant (pointer arithmetic is O(1))")
    print(f"    - For jumbo frames (9000B), zero-copy advantage is largest")
    print(f"    - Real DPDK/AF_XDP gains are even larger due to eliminated")
    print(f"      syscalls, context switches, and cache pollution\n")


def solution_3():
    """Poll Mode vs Interrupt Mode Simulator"""
    print("=" * 70)
    print("  SOLUTION 3: Poll Mode vs Interrupt Mode Simulator")
    print("=" * 70)

    num_events = 1000

    # ---- Poll Mode ----
    poll_latencies = []
    poll_flag = [False]
    poll_timestamp = [0.0]
    poll_detected = [0.0]
    poll_done = threading.Event()
    poll_ready = threading.Event()
    poll_stop = [False]

    def poll_consumer():
        poll_ready.set()
        while not poll_stop[0]:
            if poll_flag[0]:
                poll_detected[0] = time.perf_counter()
                poll_flag[0] = False
                poll_done.set()

    consumer_thread = threading.Thread(target=poll_consumer, daemon=True)
    consumer_thread.start()
    poll_ready.wait()

    # Let thread stabilize
    time.sleep(0.01)

    for _ in range(num_events):
        poll_done.clear()
        poll_timestamp[0] = time.perf_counter()
        poll_flag[0] = True
        poll_done.wait(timeout=1.0)
        latency_us = (poll_detected[0] - poll_timestamp[0]) * 1e6
        poll_latencies.append(latency_us)

    poll_stop[0] = True
    time.sleep(0.01)

    # ---- Interrupt Mode ----
    intr_latencies = []
    intr_event = threading.Event()
    intr_timestamp = [0.0]
    intr_detected = [0.0]
    intr_done = threading.Event()
    intr_ready = threading.Event()
    intr_stop = [False]

    def intr_consumer():
        intr_ready.set()
        while not intr_stop[0]:
            intr_event.wait(timeout=1.0)
            if intr_event.is_set():
                intr_detected[0] = time.perf_counter()
                intr_event.clear()
                intr_done.set()

    intr_thread = threading.Thread(target=intr_consumer, daemon=True)
    intr_thread.start()
    intr_ready.wait()
    time.sleep(0.01)

    for _ in range(num_events):
        intr_done.clear()
        intr_timestamp[0] = time.perf_counter()
        intr_event.set()
        intr_done.wait(timeout=1.0)
        latency_us = (intr_detected[0] - intr_timestamp[0]) * 1e6
        intr_latencies.append(latency_us)

    intr_stop[0] = True
    time.sleep(0.01)

    def stats(samples):
        s = sorted(samples)
        n = len(s)
        mean_v = sum(s) / n
        median_v = s[n // 2]
        p99_v = s[int(n * 0.99)]
        return s[0], median_v, mean_v, p99_v, s[-1]

    poll_stats = stats(poll_latencies)
    intr_stats = stats(intr_latencies)

    print(f"\n  Events delivered: {num_events}")
    print(f"\n  {'Metric':<12} {'Poll Mode (us)':>16} {'Interrupt Mode (us)':>20} {'Ratio':>8}")
    print(f"  {'-'*12} {'-'*16} {'-'*20} {'-'*8}")

    labels = ["Min", "Median", "Mean", "P99", "Max"]
    for label, pv, iv in zip(labels, poll_stats, intr_stats):
        ratio = iv / pv if pv > 0 else float('inf')
        print(f"  {label:<12} {pv:>16.2f} {iv:>20.2f} {ratio:>7.1f}x")

    print(f"\n  CPU Cost Tradeoff:")
    print(f"    Poll mode:      100% CPU on the polling core (always spinning)")
    print(f"    Interrupt mode:  ~0% CPU when idle (wakes on event)")
    print(f"\n  HFT Decision:")
    print(f"    Use poll mode for the critical path (market data, order entry)")
    print(f"    where microseconds matter and dedicated cores are available.")
    print(f"    Use interrupt mode for non-critical paths (logging, risk,")
    print(f"    surveillance) where CPU efficiency matters more than latency.\n")


def solution_4():
    """Bypass Architecture Decision Matrix"""
    print("=" * 70)
    print("  SOLUTION 4: Bypass Architecture Decision Matrix")
    print("=" * 70)

    # Scoring rules for each technology
    # Each criterion: (weight, {requirement_value: score_for_each_tech})
    # Technologies: DPDK=0, AF_XDP=1, OpenOnload=2

    criteria = {
        "latency_target": {
            "weight": 30,
            "options": {
                "sub-1us":  (10, 3, 1),   # DPDK excels
                "1-3us":    (8, 10, 5),    # AF_XDP sweet spot
                "3-5us":    (5, 8, 10),    # OpenOnload fine
                ">5us":     (3, 5, 8),     # any works
            }
        },
        "nic_vendor": {
            "weight": 20,
            "options": {
                "Solarflare/Xilinx": (7, 7, 10),  # OpenOnload native
                "Intel":             (10, 10, 2),   # DPDK/AF_XDP great
                "Mellanox":          (10, 9, 3),    # DPDK best
                "Any/Unknown":       (8, 9, 3),     # OpenOnload locked out
            }
        },
        "kernel_coexistence": {
            "weight": 20,
            "options": {
                "yes": (2, 10, 8),    # AF_XDP keeps kernel path
                "no":  (10, 7, 6),    # DPDK is fine
            }
        },
        "tcp_needed": {
            "weight": 15,
            "options": {
                "yes": (3, 4, 10),    # OpenOnload has TCP; DPDK needs custom
                "no":  (10, 10, 8),   # all fine for UDP
            }
        },
        "code_modification": {
            "weight": 10,
            "options": {
                "yes": (10, 9, 10),   # all OK
                "no":  (2, 3, 10),    # only OpenOnload via LD_PRELOAD
            }
        },
        "cpu_budget": {
            "weight": 5,
            "options": {
                "dedicated_ok": (10, 8, 7),
                "must_share":   (2, 7, 8),
            }
        },
    }

    tech_names = ["DPDK", "AF_XDP", "OpenOnload"]

    # HFT scenarios
    scenarios = [
        {
            "name": "Market Data Feed Handler",
            "desc": "Ingest exchange multicast UDP at lowest possible latency",
            "requirements": {
                "latency_target": "sub-1us",
                "nic_vendor": "Mellanox",
                "kernel_coexistence": "no",
                "tcp_needed": "no",
                "code_modification": "yes",
                "cpu_budget": "dedicated_ok",
            }
        },
        {
            "name": "Order Gateway",
            "desc": "Send orders to exchange over TCP with minimal latency",
            "requirements": {
                "latency_target": "1-3us",
                "nic_vendor": "Solarflare/Xilinx",
                "kernel_coexistence": "no",
                "tcp_needed": "yes",
                "code_modification": "yes",
                "cpu_budget": "dedicated_ok",
            }
        },
        {
            "name": "Risk Engine",
            "desc": "Pre-trade risk checks, needs kernel tools for monitoring",
            "requirements": {
                "latency_target": "3-5us",
                "nic_vendor": "Intel",
                "kernel_coexistence": "yes",
                "tcp_needed": "yes",
                "code_modification": "yes",
                "cpu_budget": "must_share",
            }
        },
        {
            "name": "Surveillance System",
            "desc": "Regulatory capture of all traffic, must see all packets",
            "requirements": {
                "latency_target": ">5us",
                "nic_vendor": "Any/Unknown",
                "kernel_coexistence": "yes",
                "tcp_needed": "yes",
                "code_modification": "no",
                "cpu_budget": "must_share",
            }
        },
    ]

    for scenario in scenarios:
        print(f"\n  Scenario: {scenario['name']}")
        print(f"  Description: {scenario['desc']}")
        print(f"  {'-'*60}")

        scores = [0, 0, 0]  # DPDK, AF_XDP, OpenOnload
        details = [[], [], []]

        for crit_name, crit_def in criteria.items():
            req_val = scenario["requirements"][crit_name]
            weight = crit_def["weight"]
            tech_scores = crit_def["options"][req_val]

            for i in range(3):
                weighted = (tech_scores[i] * weight) / 10
                scores[i] += weighted
                details[i].append((crit_name, tech_scores[i], weighted))

        # Rank
        ranked = sorted(range(3), key=lambda i: scores[i], reverse=True)

        print(f"  {'Criterion':<25} {'Weight':>6} | {'DPDK':>6} {'AF_XDP':>8} {'Onload':>8}")
        print(f"  {'-'*25} {'-'*6}-+-{'-'*6}-{'-'*8}-{'-'*8}")
        for crit_name, crit_def in criteria.items():
            req_val = scenario["requirements"][crit_name]
            weight = crit_def["weight"]
            tech_scores = crit_def["options"][req_val]
            w_scores = [(s * weight) / 10 for s in tech_scores]
            print(f"  {crit_name:<25} {weight:>6} | {w_scores[0]:>6.1f} {w_scores[1]:>8.1f} {w_scores[2]:>8.1f}  ({req_val})")

        print(f"  {'-'*25} {'-'*6}-+-{'-'*6}-{'-'*8}-{'-'*8}")
        print(f"  {'TOTAL':<25} {'':>6} | {scores[0]:>6.1f} {scores[1]:>8.1f} {scores[2]:>8.1f}")

        print(f"\n  Recommendation: {tech_names[ranked[0]]} (score: {scores[ranked[0]]:.1f})")
        print(f"  Runner-up:      {tech_names[ranked[1]]} (score: {scores[ranked[1]]:.1f})")

    print()


def solution_5():
    """AF_XDP Ring Buffer Descriptor Simulator"""
    print("=" * 70)
    print("  SOLUTION 5: AF_XDP Ring Buffer Descriptor Simulator")
    print("=" * 70)

    RING_SIZE = 16
    NUM_PACKETS = 50
    VERBOSE_COUNT = 3

    class Descriptor:
        """A UMEM descriptor: address offset + length."""
        def __init__(self, addr, length=0):
            self.addr = addr
            self.length = length

        def __repr__(self):
            return f"Desc(addr={self.addr}, len={self.length})"

    class Ring:
        """Fixed-size circular ring buffer of descriptors."""
        def __init__(self, name, size):
            self.name = name
            self.size = size
            self.entries = [None] * size
            self.producer = 0  # write index
            self.consumer = 0  # read index
            self.count = 0

        def produce(self, desc):
            if self.count >= self.size:
                return False  # ring full
            self.entries[self.producer % self.size] = desc
            self.producer += 1
            self.count += 1
            return True

        def consume(self):
            if self.count == 0:
                return None  # ring empty
            desc = self.entries[self.consumer % self.size]
            self.consumer += 1
            self.count -= 1
            return desc

        def __repr__(self):
            return f"{self.name}[count={self.count}, prod={self.producer}, cons={self.consumer}]"

    # Create the four AF_XDP rings
    fill_ring = Ring("FILL", RING_SIZE)
    rx_ring = Ring("RX", RING_SIZE)
    tx_ring = Ring("TX", RING_SIZE)
    comp_ring = Ring("COMPLETION", RING_SIZE)

    # UMEM: simulated shared memory region, each frame = 2048 bytes
    FRAME_SIZE = 2048
    NUM_FRAMES = RING_SIZE * 2  # pool of available frames
    umem_data = bytearray(NUM_FRAMES * FRAME_SIZE)

    # Free frame pool
    free_frames = list(range(NUM_FRAMES))

    # Statistics
    stats = {
        "packets_received": 0,
        "packets_echoed": 0,
        "fill_posts": 0,
        "completion_recycles": 0,
    }

    print(f"\n  Ring size: {RING_SIZE} entries")
    print(f"  UMEM: {NUM_FRAMES} frames x {FRAME_SIZE}B = {NUM_FRAMES * FRAME_SIZE}B")
    print(f"  Simulating {NUM_PACKETS} packets (verbose for first {VERBOSE_COUNT})")

    for pkt_num in range(NUM_PACKETS):
        verbose = pkt_num < VERBOSE_COUNT

        if verbose:
            print(f"\n  {'='*55}")
            print(f"  Packet #{pkt_num + 1}")
            print(f"  {'='*55}")

        # Step 1: Userspace posts a buffer address to FILL ring
        if not free_frames:
            if verbose:
                print(f"    [!] No free frames, recycling from COMPLETION...")
            cdesc = comp_ring.consume()
            if cdesc:
                free_frames.append(cdesc.addr // FRAME_SIZE)
                stats["completion_recycles"] += 1

        if free_frames:
            frame_idx = free_frames.pop(0)
            addr = frame_idx * FRAME_SIZE
            fill_desc = Descriptor(addr, 0)
            fill_ring.produce(fill_desc)
            stats["fill_posts"] += 1
            if verbose:
                print(f"    1. FILL: userspace posted frame addr={addr} (frame #{frame_idx})")
                print(f"       {fill_ring}")

        # Step 2: "Kernel" (NIC DMA) takes from FILL, writes data, puts on RX
        fdesc = fill_ring.consume()
        if fdesc:
            # Simulate NIC writing packet data at the UMEM address
            pkt_data = f"PKT{pkt_num:04d}".encode().ljust(64, b'\x00')
            pkt_len = len(pkt_data)
            offset = fdesc.addr
            umem_data[offset:offset + pkt_len] = pkt_data

            rx_desc = Descriptor(fdesc.addr, pkt_len)
            rx_ring.produce(rx_desc)
            if verbose:
                print(f"    2. NIC DMA: wrote {pkt_len}B at addr={fdesc.addr}")
                print(f"       {rx_ring}")

        # Step 3: Userspace reads from RX ring (zero-copy -- just reads UMEM)
        rdesc = rx_ring.consume()
        if rdesc:
            # Read directly from UMEM (zero-copy!)
            data = umem_data[rdesc.addr:rdesc.addr + rdesc.length]
            stats["packets_received"] += 1
            if verbose:
                payload = data.rstrip(b'\x00').decode('utf-8', errors='replace')
                print(f"    3. RX: userspace read {rdesc.length}B from addr={rdesc.addr}")
                print(f"       Payload: '{payload}'")
                print(f"       {rx_ring}")

            # Step 4: Userspace echo -- write response to same buffer, post TX
            response = f"ACK{pkt_num:04d}".encode().ljust(64, b'\x00')
            resp_len = len(response)
            umem_data[rdesc.addr:rdesc.addr + resp_len] = response

            tx_desc = Descriptor(rdesc.addr, resp_len)
            tx_ring.produce(tx_desc)
            if verbose:
                print(f"    4. TX: userspace posted echo response at addr={rdesc.addr}")
                print(f"       {tx_ring}")

        # Step 5: "Kernel" reads from TX ring, "sends" packet
        tdesc = tx_ring.consume()
        if tdesc:
            sent_data = umem_data[tdesc.addr:tdesc.addr + tdesc.length]
            stats["packets_echoed"] += 1

            # Post the now-free address to COMPLETION ring
            comp_desc = Descriptor(tdesc.addr, 0)
            comp_ring.produce(comp_desc)
            if verbose:
                payload = sent_data.rstrip(b'\x00').decode('utf-8', errors='replace')
                print(f"    5. KERNEL: sent {tdesc.length}B from addr={tdesc.addr}")
                print(f"       Sent payload: '{payload}'")
                print(f"       {comp_ring}")

        # Step 6: Recycle completion descriptors back to free pool
        cdesc = comp_ring.consume()
        if cdesc:
            frame_idx = cdesc.addr // FRAME_SIZE
            free_frames.append(frame_idx)
            stats["completion_recycles"] += 1
            if verbose:
                print(f"    6. RECYCLE: frame #{frame_idx} (addr={cdesc.addr}) returned to pool")
                print(f"       Free frames: {len(free_frames)}")

    # Final summary
    print(f"\n  {'='*55}")
    print(f"  SUMMARY")
    print(f"  {'='*55}")
    print(f"  Packets received (RX):     {stats['packets_received']}")
    print(f"  Packets echoed (TX):       {stats['packets_echoed']}")
    print(f"  FILL ring posts:           {stats['fill_posts']}")
    print(f"  COMPLETION recycles:       {stats['completion_recycles']}")
    print(f"  Free frames remaining:     {len(free_frames)}")
    print(f"\n  Final ring states:")
    print(f"    {fill_ring}")
    print(f"    {rx_ring}")
    print(f"    {tx_ring}")
    print(f"    {comp_ring}")

    print(f"\n  AF_XDP Ring Flow:")
    print(f"    Userspace fills FILL ring with empty buffer addresses")
    print(f"    Kernel/NIC DMA writes packets, posts descriptors to RX ring")
    print(f"    Userspace reads RX (zero-copy from UMEM), writes TX")
    print(f"    Kernel sends TX, posts freed addresses to COMPLETION ring")
    print(f"    Userspace recycles COMPLETION addresses back to FILL ring")
    print(f"    --> Continuous zero-copy cycle with no kernel buffer copies\n")


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print(QUIZ)

    print("\n" + "=" * 70)
    print("  RUNNING ALL SOLUTIONS")
    print("=" * 70)

    solution_1()
    solution_2()
    solution_3()
    solution_4()
    solution_5()
