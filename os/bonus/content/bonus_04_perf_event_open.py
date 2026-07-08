#!/usr/bin/env python3
"""
Bonus 04: Hardware Performance Counters (perf_event_open)
=========================================================

OS Internals for HFT Interviews
Target firms: HRT, Jane Street, Jump Trading, Citadel, Two Sigma

=============================================================================
THEORY: The perf_event_open Syscall and CPU Performance Monitoring Units
=============================================================================

perf_event_open is the raw Linux syscall (#298 on x86_64) that provides
direct access to the CPU's Performance Monitoring Unit (PMU). While most
engineers use the `perf` CLI tool, the syscall is the underlying interface
that allows programs to embed hardware counter monitoring directly into
their own code -- critical for HFT systems that need per-trade metrics.

    int perf_event_open(
        struct perf_event_attr *attr,   // what to count
        pid_t pid,                      // which process (-1 = any)
        int cpu,                        // which CPU (-1 = any)
        int group_fd,                   // counter group leader (-1 = none)
        unsigned long flags             // PERF_FLAG_FD_CLOEXEC, etc.
    );

Returns a file descriptor. read() on that fd returns the counter value.
close() stops counting. ioctl() enables/disables/resets.

=============================================================================
PMU Architecture: How Hardware Counters Work
=============================================================================

    +-----------------------------------------------------------------------+
    |                         CPU Core                                      |
    |                                                                       |
    |   +-------------------+      +-------------------+                    |
    |   | Execution Units   |      | Branch Predictor  |                    |
    |   | (ALU, FPU, AGU)   |      | (BTB, BHT, RSB)   |                    |
    |   +---------+---------+      +---------+---------+                    |
    |             |                           |                              |
    |             |  events                   |  events                      |
    |             v                           v                              |
    |   +------------------------------------------------------------+      |
    |   |            Performance Monitoring Unit (PMU)                |      |
    |   |                                                            |      |
    |   |   Fixed Counters (3 on Intel):                             |      |
    |   |     [0] Instructions Retired                               |      |
    |   |     [1] Core Cycles (unhalted)                             |      |
    |   |     [2] Reference Cycles (TSC-based)                       |      |
    |   |                                                            |      |
    |   |   Programmable Counters (4-8 on modern Intel):             |      |
    |   |     [GP0] configured via perf_event_attr.config            |      |
    |   |     [GP1] e.g. L1-dcache-load-misses                      |      |
    |   |     [GP2] e.g. LLC-load-misses                             |      |
    |   |     [GP3] e.g. dTLB-load-misses                            |      |
    |   |     [GP4] e.g. branch-misses                               |      |
    |   |     [GP5] ...                                              |      |
    |   |     [GP6] ...                                              |      |
    |   |     [GP7] ...                                              |      |
    |   |                                                            |      |
    |   |   Each counter:                                            |      |
    |   |     - Counts at hardware speed (no overhead)               |      |
    |   |     - Can generate interrupt on overflow (for sampling)    |      |
    |   |     - Read via RDPMC instruction (user-space, ~20 cycles)  |      |
    |   |     - Read via read() on perf fd (~200 cycles, syscall)    |      |
    |   +------------------------------------------------------------+      |
    |                                                                       |
    +-----------------------------------------------------------------------+

=============================================================================
The perf_event_attr Structure
=============================================================================

    struct perf_event_attr {
        __u32 type;            // PERF_TYPE_HARDWARE, _HW_CACHE, _SOFTWARE,
                               // _TRACEPOINT, _RAW, _BREAKPOINT

        __u32 size;            // sizeof(struct perf_event_attr)

        __u64 config;          // Which event within the type:
                               //   HARDWARE: PERF_COUNT_HW_CPU_CYCLES,
                               //             PERF_COUNT_HW_INSTRUCTIONS,
                               //             PERF_COUNT_HW_CACHE_MISSES, ...
                               //   HW_CACHE: encodes cache_id | op | result

        __u64 sample_period;   // For sampling: overflow every N events
        __u64 sample_type;     // What to record: PERF_SAMPLE_IP, _TID, _TIME

        __u64 read_format;     // PERF_FORMAT_TOTAL_TIME_ENABLED,
                               // PERF_FORMAT_TOTAL_TIME_RUNNING,
                               // PERF_FORMAT_GROUP

        // Bit flags:
        __u64 disabled       : 1;   // Start disabled, enable via ioctl
        __u64 inherit        : 1;   // Count children too
        __u64 pinned         : 1;   // Must be on PMU, fail if not possible
        __u64 exclusive      : 1;   // Only group on PMU
        __u64 exclude_user   : 1;   // Don't count user-space
        __u64 exclude_kernel : 1;   // Don't count kernel
        __u64 exclude_hv     : 1;   // Don't count hypervisor
        __u64 exclude_idle   : 1;   // Don't count when idle
        ...
    };

=============================================================================
Counter Types
=============================================================================

    PERF_TYPE_HARDWARE (type=0):
    +---------------------------+-------+-----------------------------------+
    | Event                     | Value | Description                       |
    +---------------------------+-------+-----------------------------------+
    | PERF_COUNT_HW_CPU_CYCLES  |   0   | Total CPU clock cycles            |
    | PERF_COUNT_HW_INSTRUCTIONS|   1   | Retired instructions              |
    | PERF_COUNT_HW_CACHE_REFS  |   2   | Cache accesses (L1 typically)     |
    | PERF_COUNT_HW_CACHE_MISSES|   3   | Cache misses (last-level)         |
    | PERF_COUNT_HW_BRANCH_INSTR|   4   | Branch instructions retired       |
    | PERF_COUNT_HW_BRANCH_MISS |   5   | Branch mispredictions             |
    | PERF_COUNT_HW_BUS_CYCLES  |   6   | Bus cycles                        |
    | PERF_COUNT_HW_STALLED_FEND|   7   | Stalled cycles front-end          |
    | PERF_COUNT_HW_STALLED_BEND|   8   | Stalled cycles back-end           |
    | PERF_COUNT_HW_REF_CYCLES  |   9   | Ref cycles (not affected by freq) |
    +---------------------------+-------+-----------------------------------+

    PERF_TYPE_HW_CACHE (type=3):
    Encoded as: (cache_id) | (op << 8) | (result << 16)

    cache_id: L1D=0, L1I=1, LL=2, DTLB=3, ITLB=4, BPU=5, NODE=6
    op:       READ=0, WRITE=1, PREFETCH=2
    result:   ACCESS=0, MISS=1

    Example: LLC read misses = 2 | (0 << 8) | (1 << 16) = 0x10002

=============================================================================
Counter Groups and Multiplexing
=============================================================================

    Physical counters are limited (typically 4-8 programmable + 3 fixed).
    When you request more events than available counters:

    Request: 12 events                Available: 4 programmable counters
    +---+---+---+---+---+---+---+---+---+---+---+---+
    | A | B | C | D | E | F | G | H | I | J | K | L |
    +---+---+---+---+---+---+---+---+---+---+---+---+

    Kernel multiplexes: time-shares the physical counters

    Time Slot 1:  [A] [B] [C] [D]  -- counting
    Time Slot 2:  [E] [F] [G] [H]  -- counting
    Time Slot 3:  [I] [J] [K] [L]  -- counting
    Time Slot 1:  [A] [B] [C] [D]  -- counting again
    ...

    read_format includes TOTAL_TIME_ENABLED and TOTAL_TIME_RUNNING
    so you can compute the scaled count:

        scaled_count = raw_count * (time_enabled / time_running)

    Counter groups (group_fd parameter) ensure a set of counters are
    scheduled TOGETHER on the PMU -- critical for computing ratios
    like IPC (instructions and cycles must be counted simultaneously).

=============================================================================
Perf Ring Buffer (Sampling Mode)
=============================================================================

    For perf record / sampling, the kernel writes samples into an mmap'd
    circular buffer shared with user space:

    User-space mmap:
    +------------------------------------------------------------------+
    |  metadata page (struct perf_event_mmap_page)                     |
    |    .data_head = write position (updated by kernel, atomic)       |
    |    .data_tail = read position (updated by user, atomic)          |
    +------------------------------------------------------------------+
    |  data pages (ring buffer, power-of-2 size)                       |
    |  +------+------+------+------+------+------+------+------+       |
    |  |sample|sample|sample|      |      |      |sample|sample|       |
    |  |  #7  |  #8  |  #9  | free | free | free |  #5  |  #6  |       |
    |  +------+------+------+------+------+------+------+------+       |
    |        ^                                          ^              |
    |     data_head                                  data_tail         |
    +------------------------------------------------------------------+

    Each sample contains (based on sample_type flags):
    - PERF_SAMPLE_IP:        instruction pointer
    - PERF_SAMPLE_TID:       pid + tid
    - PERF_SAMPLE_TIME:      timestamp
    - PERF_SAMPLE_CALLCHAIN: full call stack
    - PERF_SAMPLE_CPU:       which CPU core
    - PERF_SAMPLE_WEIGHT:    latency of the event (for memory loads)

=============================================================================
Relationship to perf CLI Tools
=============================================================================

    +-------------------------------------------------------------------+
    |  User runs perf CLI                                               |
    |                                                                   |
    |  perf stat ./app    --> calls perf_event_open() for each counter  |
    |                         read() at end to get final counts         |
    |                         Prints: cycles, instructions, IPC, etc.   |
    |                                                                   |
    |  perf record ./app  --> calls perf_event_open() with sampling     |
    |                         mmap() ring buffer for samples            |
    |                         Writes samples to perf.data file          |
    |                                                                   |
    |  perf report        --> reads perf.data                           |
    |                         resolves IPs to symbols (via ELF/DWARF)   |
    |                         displays per-function sample counts       |
    |                                                                   |
    |  perf top           --> live sampling, real-time display          |
    |                         like "top" but for PMU events             |
    +-------------------------------------------------------------------+

=============================================================================
HFT RELEVANCE
=============================================================================

In HFT systems, perf_event_open is used to:

1. Embed counters directly in the trading loop: open counters at startup,
   read them after each order to track per-order cache misses, IPC, etc.

2. Detect microarchitectural regressions: a code change that increases LLC
   misses by 2x might add 200ns to the hot path -- undetectable by wall
   clock but visible via counters.

3. Monitor production systems: lightweight counter reads (RDPMC, ~20 cycles)
   can run continuously without measurable overhead.

4. Validate core isolation: confirm zero context-switches and cpu-migrations
   on the pinned trading core.

5. Profile at the instruction level: perf record with PEBS (Precise Event
   Based Sampling) pinpoints the exact load instruction causing LLC misses.

=============================================================================
INTERVIEW Q&A
=============================================================================

Q1: "Write a program that counts L1 cache misses for a function."
A1: Use perf_event_open with type=PERF_TYPE_HW_CACHE, config encoding
    L1D | READ | MISS (0x10000). Set exclude_kernel=1, disabled=1. Call
    ioctl(fd, PERF_EVENT_IOC_ENABLE) before the function, call
    ioctl(fd, PERF_EVENT_IOC_DISABLE) after, then read(fd, &count, 8).
    In practice:
      struct perf_event_attr pe = {0};
      pe.type = PERF_TYPE_HW_CACHE;
      pe.config = PERF_COUNT_HW_CACHE_L1D | (PERF_COUNT_HW_CACHE_OP_READ<<8)
                  | (PERF_COUNT_HW_CACHE_RESULT_MISS<<16);
      pe.disabled = 1; pe.exclude_kernel = 1;
      int fd = perf_event_open(&pe, 0, -1, -1, 0);
      ioctl(fd, PERF_EVENT_IOC_RESET, 0);
      ioctl(fd, PERF_EVENT_IOC_ENABLE, 0);
      my_function();
      ioctl(fd, PERF_EVENT_IOC_DISABLE, 0);
      read(fd, &count, sizeof(count));

Q2: "What is IPC and how do you measure it?"
A2: IPC = Instructions Per Cycle = retired instructions / CPU cycles.
    It measures how effectively the CPU superscalar pipeline is utilized.
    A modern out-of-order CPU can retire 4-6 instructions per cycle at peak.
    Measure it by opening two counters in a GROUP (same group_fd) so they
    are counted simultaneously: one for PERF_COUNT_HW_INSTRUCTIONS, one for
    PERF_COUNT_HW_CPU_CYCLES. Grouping is essential -- if they are
    multiplexed independently, the ratio is meaningless. IPC < 1.0 signals
    memory-bound code; IPC > 2.0 signals compute-bound, well-pipelined code.

Q3: "How do hardware performance counters work?"
A3: Each CPU core contains a PMU with dedicated counter registers. These
    registers increment on specific microarchitectural events (cache miss,
    branch misprediction, instruction retired, etc.) at hardware speed with
    zero overhead to the executing program. The OS programs these counters
    via MSR (Model Specific Register) writes. User space accesses counters
    either through the perf_event_open syscall (kernel mediates) or via the
    RDPMC instruction (direct, ~20 cycles, requires CR4.PCE bit set).
    Fixed counters always count the same event; programmable counters can be
    configured to count any supported event from the CPU's event table.

Q4: "What happens when you run out of physical counters?" (Multiplexing)
A4: When more events are requested than physical counters available, the
    kernel time-shares (multiplexes) the counters. Each event gets only a
    fraction of the total measurement time. The kernel tracks time_enabled
    (how long the event was supposed to count) and time_running (how long
    it actually counted). The scaled value is:
      scaled = raw_count * (time_enabled / time_running)
    This introduces statistical error. To avoid it: (1) use counter groups
    to ensure related events are co-scheduled, (2) use the pinned flag so
    the counter fails rather than multiplexes, (3) minimize the number of
    simultaneous events to stay within the physical counter budget.

=============================================================================
"""

import os
import sys
import time
import random
import struct
import ctypes
import platform
import collections
import timeit
from typing import Dict, List, Tuple, Optional


# =============================================================================
# Constants: perf_event_open definitions (from linux/perf_event.h)
# =============================================================================

# perf_type_id
PERF_TYPE_HARDWARE = 0
PERF_TYPE_SOFTWARE = 1
PERF_TYPE_TRACEPOINT = 2
PERF_TYPE_HW_CACHE = 3
PERF_TYPE_RAW = 4
PERF_TYPE_BREAKPOINT = 5

# perf_hw_id (config values for PERF_TYPE_HARDWARE)
PERF_COUNT_HW_CPU_CYCLES = 0
PERF_COUNT_HW_INSTRUCTIONS = 1
PERF_COUNT_HW_CACHE_REFERENCES = 2
PERF_COUNT_HW_CACHE_MISSES = 3
PERF_COUNT_HW_BRANCH_INSTRUCTIONS = 4
PERF_COUNT_HW_BRANCH_MISSES = 5
PERF_COUNT_HW_BUS_CYCLES = 6
PERF_COUNT_HW_STALLED_CYCLES_FRONTEND = 7
PERF_COUNT_HW_STALLED_CYCLES_BACKEND = 8
PERF_COUNT_HW_REF_CPU_CYCLES = 9

# perf_hw_cache_id
PERF_COUNT_HW_CACHE_L1D = 0
PERF_COUNT_HW_CACHE_L1I = 1
PERF_COUNT_HW_CACHE_LL = 2
PERF_COUNT_HW_CACHE_DTLB = 3
PERF_COUNT_HW_CACHE_ITLB = 4
PERF_COUNT_HW_CACHE_BPU = 5
PERF_COUNT_HW_CACHE_NODE = 6

# perf_hw_cache_op_id
PERF_COUNT_HW_CACHE_OP_READ = 0
PERF_COUNT_HW_CACHE_OP_WRITE = 1
PERF_COUNT_HW_CACHE_OP_PREFETCH = 2

# perf_hw_cache_op_result_id
PERF_COUNT_HW_CACHE_RESULT_ACCESS = 0
PERF_COUNT_HW_CACHE_RESULT_MISS = 1

# ioctl commands
PERF_EVENT_IOC_ENABLE = 0x2400
PERF_EVENT_IOC_DISABLE = 0x2401
PERF_EVENT_IOC_RESET = 0x2403

# Syscall number for perf_event_open
SYS_PERF_EVENT_OPEN = 298  # x86_64 Linux

# Names for display
HW_EVENT_NAMES = {
    PERF_COUNT_HW_CPU_CYCLES: "cpu-cycles",
    PERF_COUNT_HW_INSTRUCTIONS: "instructions",
    PERF_COUNT_HW_CACHE_REFERENCES: "cache-references",
    PERF_COUNT_HW_CACHE_MISSES: "cache-misses",
    PERF_COUNT_HW_BRANCH_INSTRUCTIONS: "branch-instructions",
    PERF_COUNT_HW_BRANCH_MISSES: "branch-misses",
    PERF_COUNT_HW_BUS_CYCLES: "bus-cycles",
    PERF_COUNT_HW_STALLED_CYCLES_FRONTEND: "stalled-cycles-frontend",
    PERF_COUNT_HW_STALLED_CYCLES_BACKEND: "stalled-cycles-backend",
    PERF_COUNT_HW_REF_CPU_CYCLES: "ref-cycles",
}

HW_CACHE_NAMES = {
    PERF_COUNT_HW_CACHE_L1D: "L1-dcache",
    PERF_COUNT_HW_CACHE_L1I: "L1-icache",
    PERF_COUNT_HW_CACHE_LL: "LLC",
    PERF_COUNT_HW_CACHE_DTLB: "dTLB",
    PERF_COUNT_HW_CACHE_ITLB: "iTLB",
    PERF_COUNT_HW_CACHE_BPU: "branch",
    PERF_COUNT_HW_CACHE_NODE: "node",
}

HW_CACHE_OP_NAMES = {
    PERF_COUNT_HW_CACHE_OP_READ: "load",
    PERF_COUNT_HW_CACHE_OP_WRITE: "store",
    PERF_COUNT_HW_CACHE_OP_PREFETCH: "prefetch",
}

HW_CACHE_RESULT_NAMES = {
    PERF_COUNT_HW_CACHE_RESULT_ACCESS: "accesses",
    PERF_COUNT_HW_CACHE_RESULT_MISS: "misses",
}


def encode_hw_cache_config(cache_id: int, op: int, result: int) -> int:
    """Encode a PERF_TYPE_HW_CACHE config value."""
    return cache_id | (op << 8) | (result << 16)


def decode_hw_cache_config(config: int) -> Tuple[int, int, int]:
    """Decode a PERF_TYPE_HW_CACHE config value."""
    cache_id = config & 0xFF
    op = (config >> 8) & 0xFF
    result = (config >> 16) & 0xFF
    return cache_id, op, result


def hw_cache_config_name(config: int) -> str:
    """Human-readable name for a HW_CACHE config."""
    cache_id, op, result = decode_hw_cache_config(config)
    cache = HW_CACHE_NAMES.get(cache_id, f"cache-{cache_id}")
    operation = HW_CACHE_OP_NAMES.get(op, f"op-{op}")
    res = HW_CACHE_RESULT_NAMES.get(result, f"result-{result}")
    return f"{cache}-{operation}-{res}"


# =============================================================================
# DEMO 1: PMU Architecture Overview
# =============================================================================

def demo_1_pmu_overview():
    """
    Show PMU architecture, available counter types, and the perf_event_attr
    structure. On Linux, read from /proc/sys/kernel. On other platforms,
    display the architecture with simulated values.
    """
    print("=" * 72)
    print("DEMO 1: PMU Architecture and Available Counter Types")
    print("=" * 72)
    print()

    system = platform.system()
    machine = platform.machine()
    print(f"  Platform: {system} ({machine})")
    print()

    # Attempt to read real PMU info on Linux
    pmu_info = {}
    if system == "Linux":
        print("  [Linux] Reading PMU information from /sys and /proc...")
        print()

        # Check perf_event_paranoid
        try:
            with open("/proc/sys/kernel/perf_event_paranoid", "r") as f:
                paranoid = int(f.read().strip())
                pmu_info["perf_event_paranoid"] = paranoid
                print(f"  /proc/sys/kernel/perf_event_paranoid = {paranoid}")
                if paranoid >= 2:
                    print("    WARNING: paranoid >= 2 restricts counter access.")
                    print("    Fix: sudo sysctl kernel.perf_event_paranoid=-1")
                elif paranoid == -1:
                    print("    Full access to all performance events.")
        except (OSError, IOError):
            print("  Could not read perf_event_paranoid.")

        # Check number of PMU counters
        pmu_base = "/sys/bus/event_source/devices"
        try:
            pmu_devices = os.listdir(pmu_base)
            for dev in sorted(pmu_devices):
                dev_path = os.path.join(pmu_base, dev)
                type_path = os.path.join(dev_path, "type")
                if os.path.isfile(type_path):
                    with open(type_path) as f:
                        pmu_type = f.read().strip()
                    print(f"  PMU device: {dev:20s}  type={pmu_type}")
        except (OSError, IOError):
            print("  Could not enumerate PMU devices.")

    else:
        print(f"  [Non-Linux] PMU direct access requires Linux perf_event_open.")
        print(f"  Displaying architecture reference for interview preparation.")

    print()
    print("  --- PERF_TYPE_HARDWARE events ---")
    print(f"  {'Value':<8} {'Config Name':<40} {'perf CLI name'}")
    print(f"  {'-'*8} {'-'*40} {'-'*25}")
    for config_val, cli_name in sorted(HW_EVENT_NAMES.items()):
        const_name = [k for k, v in globals().items()
                      if k.startswith("PERF_COUNT_HW_") and v == config_val
                      and "CACHE" not in k]
        const = const_name[0] if const_name else f"config={config_val}"
        print(f"  {config_val:<8} {const:<40} {cli_name}")

    print()
    print("  --- PERF_TYPE_HW_CACHE event encoding ---")
    print(f"  config = cache_id | (op << 8) | (result << 16)")
    print()
    print(f"  {'Hex Config':<14} {'Name':<35} {'Description'}")
    print(f"  {'-'*14} {'-'*35} {'-'*30}")

    # Show key HW_CACHE combinations for HFT
    key_cache_events = [
        (PERF_COUNT_HW_CACHE_L1D, PERF_COUNT_HW_CACHE_OP_READ,
         PERF_COUNT_HW_CACHE_RESULT_MISS, "Data cache read misses"),
        (PERF_COUNT_HW_CACHE_L1D, PERF_COUNT_HW_CACHE_OP_READ,
         PERF_COUNT_HW_CACHE_RESULT_ACCESS, "Data cache read accesses"),
        (PERF_COUNT_HW_CACHE_LL, PERF_COUNT_HW_CACHE_OP_READ,
         PERF_COUNT_HW_CACHE_RESULT_MISS, "LLC read misses (-> DRAM!)"),
        (PERF_COUNT_HW_CACHE_LL, PERF_COUNT_HW_CACHE_OP_READ,
         PERF_COUNT_HW_CACHE_RESULT_ACCESS, "LLC read accesses"),
        (PERF_COUNT_HW_CACHE_DTLB, PERF_COUNT_HW_CACHE_OP_READ,
         PERF_COUNT_HW_CACHE_RESULT_MISS, "Data TLB misses (page walks)"),
        (PERF_COUNT_HW_CACHE_ITLB, PERF_COUNT_HW_CACHE_OP_READ,
         PERF_COUNT_HW_CACHE_RESULT_MISS, "Instruction TLB misses"),
        (PERF_COUNT_HW_CACHE_BPU, PERF_COUNT_HW_CACHE_OP_READ,
         PERF_COUNT_HW_CACHE_RESULT_MISS, "Branch mispredictions (BPU)"),
    ]
    for cache_id, op, result, desc in key_cache_events:
        config = encode_hw_cache_config(cache_id, op, result)
        name = hw_cache_config_name(config)
        print(f"  0x{config:08X}    {name:<35} {desc}")

    print()
    print("  --- Counter Limits ---")
    print("  Intel Skylake/Cascade Lake: 3 fixed + 8 programmable")
    print("  Intel Ice Lake:             3 fixed + 8 programmable")
    print("  AMD Zen 3/4:                6 programmable (no fixed)")
    print("  Apple M1/M2/M3:             10 PMU counters (limited docs)")
    print()
    print("  When you exceed physical counters, the kernel multiplexes.")
    print("  Use counter groups to ensure related events are co-scheduled.")
    print()


# =============================================================================
# DEMO 2: Cache-Friendly vs Cache-Hostile Access Patterns
# =============================================================================

def demo_2_cache_miss_measurement():
    """
    Measure cache-friendly (sequential) vs cache-hostile (random) access
    patterns. While we cannot read hardware counters directly from Python,
    the timing difference clearly reveals cache behavior, and we show what
    perf_event_open would report.
    """
    print("=" * 72)
    print("DEMO 2: Cache-Friendly vs Cache-Hostile Access Patterns")
    print("=" * 72)
    print()

    # Build a large array that exceeds L3 cache
    # CPython list of ints: each element ~28 bytes, so 2M entries ~ 56 MB
    ARRAY_SIZE = 2_000_000
    ACCESS_COUNT = 500_000

    print(f"  Array size: {ARRAY_SIZE:,} elements (~{ARRAY_SIZE * 28 // (1024*1024)} MB in CPython)")
    print(f"  Access count: {ACCESS_COUNT:,}")
    print()

    data = list(range(ARRAY_SIZE))

    # --- Sequential access (cache-friendly) ---
    sequential_indices = list(range(ACCESS_COUNT))

    t0 = time.perf_counter_ns()
    total_seq = 0
    for i in sequential_indices:
        total_seq += data[i]
    elapsed_seq = time.perf_counter_ns() - t0

    # --- Strided access (partial cache utilization) ---
    stride = 64  # Skip 64 elements ~ skip one cache line worth
    strided_indices = [(i * stride) % ARRAY_SIZE for i in range(ACCESS_COUNT)]

    t0 = time.perf_counter_ns()
    total_stride = 0
    for i in strided_indices:
        total_stride += data[i]
    elapsed_stride = time.perf_counter_ns() - t0

    # --- Random access (cache-hostile) ---
    random.seed(42)
    random_indices = [random.randint(0, ARRAY_SIZE - 1) for _ in range(ACCESS_COUNT)]

    t0 = time.perf_counter_ns()
    total_rand = 0
    for i in random_indices:
        total_rand += data[i]
    elapsed_rand = time.perf_counter_ns() - t0

    # --- Results ---
    ns_per_access_seq = elapsed_seq / ACCESS_COUNT
    ns_per_access_stride = elapsed_stride / ACCESS_COUNT
    ns_per_access_rand = elapsed_rand / ACCESS_COUNT

    print("  Results:")
    print(f"  {'Pattern':<20} {'Total (ms)':<14} {'ns/access':<12} {'Relative'}")
    print(f"  {'-'*20} {'-'*14} {'-'*12} {'-'*10}")
    print(f"  {'Sequential':<20} {elapsed_seq/1e6:<14.2f} {ns_per_access_seq:<12.1f} 1.0x")

    ratio_stride = elapsed_stride / elapsed_seq if elapsed_seq > 0 else 0
    print(f"  {'Stride-64':<20} {elapsed_stride/1e6:<14.2f} "
          f"{ns_per_access_stride:<12.1f} {ratio_stride:.1f}x")

    ratio_rand = elapsed_rand / elapsed_seq if elapsed_seq > 0 else 0
    print(f"  {'Random':<20} {elapsed_rand/1e6:<14.2f} "
          f"{ns_per_access_rand:<12.1f} {ratio_rand:.1f}x")

    print()
    print("  What perf_event_open would show (estimated):")
    print()
    print("  +-------------------+------------+------------+------------+")
    print("  | Counter           | Sequential | Stride-64  | Random     |")
    print("  +-------------------+------------+------------+------------+")
    print("  | L1-dcache-misses  | ~0.1%      | ~10-20%    | ~30-50%    |")
    print("  | LLC-load-misses   | ~0%        | ~1-5%      | ~20-40%    |")
    print("  | dTLB-load-misses  | ~0%        | ~0.01%     | ~1-5%      |")
    print("  | IPC               | >2.0       | ~1.0-1.5   | <0.5       |")
    print("  +-------------------+------------+------------+------------+")
    print()
    print("  The C code to measure this with perf_event_open:")
    print("    // Open L1-dcache-load-misses counter")
    print("    pe.type = PERF_TYPE_HW_CACHE;")
    print("    pe.config = 0 | (0 << 8) | (1 << 16);  // L1D | READ | MISS")
    print("    int fd = perf_event_open(&pe, 0, -1, -1, 0);")
    print("    ioctl(fd, PERF_EVENT_IOC_ENABLE);")
    print("    // ... run access pattern ...")
    print("    ioctl(fd, PERF_EVENT_IOC_DISABLE);")
    print("    read(fd, &count, 8);")
    print()


# =============================================================================
# DEMO 3: IPC Measurement for Different Workloads
# =============================================================================

def demo_3_ipc_measurement():
    """
    Estimate Instructions Per Cycle for different workload types.
    Since Python cannot read PMU counters directly, we use timing and
    known instruction counts to estimate IPC, and show what real perf
    output would look like.
    """
    print("=" * 72)
    print("DEMO 3: IPC Measurement for Different Workloads")
    print("=" * 72)
    print()

    print("  IPC = Instructions / Cycles")
    print("  Modern CPUs: 4-6 wide superscalar, IPC 0.2 (stalled) to 4.0+ (SIMD)")
    print()

    # Workload A: Compute-intensive (high IPC expected)
    def workload_compute(n):
        total = 0.0
        for i in range(n):
            total += (i * 3.14) / (i + 1.0)
        return total

    # Workload B: Memory-intensive with random access (low IPC expected)
    def workload_memory(n, data, indices):
        total = 0
        for i in range(n):
            total += data[indices[i]]
        return total

    # Workload C: Dependency chain (medium IPC, serialized)
    def workload_dependency(n):
        val = 1.0
        for i in range(n):
            val = (val * 1.0001 + 0.0001) / 1.00005
        return val

    # Workload D: Independent operations (high IPC, parallelizable)
    def workload_independent(n):
        a, b, c, d = 0, 0, 0, 0
        for i in range(0, n, 4):
            a += i
            b += i + 1
            c += i + 2
            d += i + 3
        return a + b + c + d

    N = 500_000
    big_data = list(range(N))
    random.seed(99)
    rand_idx = [random.randint(0, N - 1) for _ in range(N)]

    workloads = [
        ("A: Compute (FP ops)", workload_compute, (N,)),
        ("B: Random memory", workload_memory, (N, big_data, rand_idx)),
        ("C: Dependency chain", workload_dependency, (N,)),
        ("D: Independent ops", workload_independent, (N,)),
    ]

    # Estimate CPU frequency for IPC calculation
    # Run a tight calibration loop
    cal_n = 2_000_000
    t0 = time.perf_counter_ns()
    x = 0
    for i in range(cal_n):
        x += 1
    cal_ns = time.perf_counter_ns() - t0
    est_freq_ghz = cal_n / (cal_ns)  # Very rough: ~1 iteration per cycle

    print(f"  Estimated loop throughput: {est_freq_ghz:.3f} GHz "
          f"(rough calibration, Python overhead included)")
    print()

    results = []
    for name, func, args in workloads:
        # Multiple runs for stability
        times_ns = []
        for _ in range(3):
            t0 = time.perf_counter_ns()
            func(*args)
            times_ns.append(time.perf_counter_ns() - t0)
        median_ns = sorted(times_ns)[1]
        results.append((name, median_ns))

    # Display results and simulated perf output
    print(f"  {'Workload':<25} {'Time (ms)':<12} {'Relative':<10} {'Expected IPC'}")
    print(f"  {'-'*25} {'-'*12} {'-'*10} {'-'*20}")

    base_ns = results[0][1]
    expected_ipcs = ["2.0 - 3.0", "0.3 - 0.8", "0.8 - 1.2", "2.5 - 4.0"]
    for i, (name, ns) in enumerate(results):
        ratio = ns / base_ns if base_ns > 0 else 0
        print(f"  {name:<25} {ns/1e6:<12.2f} {ratio:<10.2f} {expected_ipcs[i]}")

    print()
    print("  Simulated perf stat output for Workload B (memory-bound):")
    print()
    print("    Performance counter stats:")
    print("      1,200,000,000  cycles")
    print("        380,000,000  instructions           # 0.32 insn per cycle")
    print("         45,000,000  cache-references")
    print("         18,000,000  cache-misses            # 40.0% of cache refs")
    print("         12,000,000  LLC-loads")
    print("          9,600,000  LLC-load-misses          # 80.0% of LLC loads")
    print()
    print("    Diagnosis: IPC = 0.32 -> severely memory-bound.")
    print("    The CPU is stalled ~70% of the time waiting for DRAM.")
    print()
    print("  Simulated perf stat output for Workload D (compute-bound):")
    print()
    print("    Performance counter stats:")
    print("        200,000,000  cycles")
    print("        650,000,000  instructions           # 3.25 insn per cycle")
    print("          1,000,000  cache-references")
    print("             10,000  cache-misses            # 1.0% of cache refs")
    print("            500,000  LLC-loads")
    print("              5,000  LLC-load-misses          # 1.0% of LLC loads")
    print()
    print("    Diagnosis: IPC = 3.25 -> excellent pipeline utilization.")
    print("    Independent operations allow superscalar execution.")
    print()


# =============================================================================
# DEMO 4: Branch Prediction -- Sorted vs Unsorted
# =============================================================================

def demo_4_branch_prediction():
    """
    Classic branch prediction benchmark: sorted vs unsorted data.
    This is one of the most famous Stack Overflow questions and a
    frequent HFT interview topic. We show what perf_event_open counters
    for branch-misses would reveal.
    """
    print("=" * 72)
    print("DEMO 4: Branch Prediction -- Sorted vs Unsorted")
    print("=" * 72)
    print()

    N = 500_000
    random.seed(12345)
    data = [random.randint(0, 255) for _ in range(N)]
    sorted_data = sorted(data)
    threshold = 128

    # --- Unsorted ---
    t0 = time.perf_counter_ns()
    total_unsorted = 0
    for val in data:
        if val >= threshold:
            total_unsorted += val
    elapsed_unsorted = time.perf_counter_ns() - t0

    # --- Sorted ---
    t0 = time.perf_counter_ns()
    total_sorted = 0
    for val in sorted_data:
        if val >= threshold:
            total_sorted += val
    elapsed_sorted = time.perf_counter_ns() - t0

    # --- Branchless (simulated via arithmetic) ---
    t0 = time.perf_counter_ns()
    total_branchless = 0
    for val in data:
        # Branchless: multiply by 0 or 1 based on condition
        # In C: mask = -(val >= threshold); total += val & mask;
        total_branchless += val * (val >= threshold)
    elapsed_branchless = time.perf_counter_ns() - t0

    ratio = elapsed_unsorted / elapsed_sorted if elapsed_sorted > 0 else 0
    ratio_bl = elapsed_branchless / elapsed_sorted if elapsed_sorted > 0 else 0

    print(f"  Data: {N:,} random integers [0, 255], threshold = {threshold}")
    print()
    print(f"  {'Method':<20} {'Time (ms)':<14} {'Relative':<10} {'Result'}")
    print(f"  {'-'*20} {'-'*14} {'-'*10} {'-'*15}")
    print(f"  {'Sorted':<20} {elapsed_sorted/1e6:<14.2f} {'1.0x':<10} {total_sorted:,}")
    print(f"  {'Unsorted':<20} {elapsed_unsorted/1e6:<14.2f} {ratio:<10.1f}x {total_unsorted:,}")
    print(f"  {'Branchless':<20} {elapsed_branchless/1e6:<14.2f} {ratio_bl:<10.1f}x {total_branchless:,}")

    print()
    print("  What perf_event_open with PERF_COUNT_HW_BRANCH_MISSES shows:")
    print()
    print("  +-------------------+------------------+------------------+")
    print("  | Counter           | Sorted           | Unsorted         |")
    print("  +-------------------+------------------+------------------+")
    print("  | branch-instr      | ~500,000         | ~500,000         |")
    print("  | branch-misses     | ~1,000 (0.2%)    | ~125,000 (25%)   |")
    print("  | Cycles wasted     | ~15,000          | ~1,875,000       |")
    print("  +-------------------+------------------+------------------+")
    print()
    print("  Why sorted is faster:")
    print("    Sorted: [0,0,1,3,...,127,128,130,...,255]")
    print("    Branch pattern: FFFFFFFFFF...TTTTTTTTTT")
    print("    Predictor learns: first half False, second half True.")
    print("    Mispredictions only at the transition point (~1 miss).")
    print()
    print("  Why unsorted is slower:")
    print("    Unsorted: [142,23,201,67,189,12,...]")
    print("    Branch pattern: TFTFTFTTTFFTFT... (random)")
    print("    Predictor cannot learn -- ~50% miss rate.")
    print("    Each miss costs ~15-20 cycles of pipeline flush.")
    print()
    print("  HFT fix: use branchless code in hot paths:")
    print("    // C branchless conditional add:")
    print("    int mask = -(val >= threshold);  // 0 or -1 (all bits set)")
    print("    total += val & mask;             // 0 or val, no branch")
    print()
    print("  perf_event_open code to measure branch misses:")
    print("    pe.type = PERF_TYPE_HARDWARE;")
    print("    pe.config = PERF_COUNT_HW_BRANCH_MISSES;  // config = 5")
    print("    int fd = perf_event_open(&pe, 0, -1, -1, 0);")
    print()


# =============================================================================
# DEMO 5: HFT Performance Monitoring -- Embedded Counters
# =============================================================================

def demo_5_hft_monitoring():
    """
    HFT scenario: embed performance counter monitoring in a simulated
    order processing loop. Show how HFT firms use perf_event_open to
    track per-order microarchitectural metrics.
    """
    print("=" * 72)
    print("DEMO 5: HFT Embedded Performance Monitoring")
    print("=" * 72)
    print()

    print("  In HFT, counters are opened once at startup and read per order.")
    print("  This provides per-trade cache miss / branch miss / IPC metrics")
    print("  with < 50ns overhead per read (via RDPMC or read() syscall).")
    print()

    # Simulate an order book with realistic data
    class SimulatedPMU:
        """Simulates hardware performance counter reads for demonstration."""

        def __init__(self):
            self.counters = {
                "cycles": 0,
                "instructions": 0,
                "L1-dcache-load-misses": 0,
                "LLC-load-misses": 0,
                "branch-misses": 0,
                "dTLB-load-misses": 0,
            }
            self._snapshots = {}
            self._rng = random.Random(42)

        def reset_and_enable(self):
            """Simulate ioctl(fd, PERF_EVENT_IOC_RESET) + ENABLE."""
            self._snapshots = dict(self.counters)

        def disable_and_read(self, workload_type: str = "normal") -> dict:
            """Simulate ioctl(fd, PERF_EVENT_IOC_DISABLE) + read()."""
            # Generate realistic counter deltas based on workload type
            profiles = {
                "cache_friendly": {
                    "cycles": (800, 1200),
                    "instructions": (1500, 2500),
                    "L1-dcache-load-misses": (0, 3),
                    "LLC-load-misses": (0, 1),
                    "branch-misses": (0, 2),
                    "dTLB-load-misses": (0, 0),
                },
                "cache_hostile": {
                    "cycles": (3000, 8000),
                    "instructions": (1500, 2500),
                    "L1-dcache-load-misses": (20, 80),
                    "LLC-load-misses": (5, 30),
                    "branch-misses": (0, 3),
                    "dTLB-load-misses": (0, 2),
                },
                "branch_heavy": {
                    "cycles": (1500, 3000),
                    "instructions": (1500, 2500),
                    "L1-dcache-load-misses": (2, 10),
                    "LLC-load-misses": (0, 2),
                    "branch-misses": (10, 40),
                    "dTLB-load-misses": (0, 0),
                },
                "normal": {
                    "cycles": (1000, 2000),
                    "instructions": (1500, 2500),
                    "L1-dcache-load-misses": (3, 15),
                    "LLC-load-misses": (0, 3),
                    "branch-misses": (1, 5),
                    "dTLB-load-misses": (0, 1),
                },
            }
            profile = profiles.get(workload_type, profiles["normal"])
            deltas = {}
            for counter, (lo, hi) in profile.items():
                deltas[counter] = self._rng.randint(lo, hi)
                self.counters[counter] += deltas[counter]
            return deltas

    # Simulate order processing with embedded counters
    pmu = SimulatedPMU()
    order_types = ["market_buy", "market_sell", "limit_buy", "limit_sell", "cancel"]
    order_metrics = []

    NUM_ORDERS = 50
    random.seed(777)

    # Simulate a sequence of orders with varying cache behavior
    for i in range(NUM_ORDERS):
        order_type = random.choice(order_types)

        # Different order types have different cache/branch profiles
        if order_type == "cancel":
            workload = "cache_friendly"  # Simple hash lookup
        elif order_type.startswith("limit"):
            workload = "normal"  # Tree traversal, moderate
        elif order_type.startswith("market"):
            workload = "cache_hostile"  # Walk the book, potential LLC misses
        else:
            workload = "normal"

        # Simulate: reset counters, process order, read counters
        pmu.reset_and_enable()
        # ... order processing would happen here ...
        counters = pmu.disable_and_read(workload)

        ipc = (counters["instructions"] / counters["cycles"]
               if counters["cycles"] > 0 else 0)

        order_metrics.append({
            "order_id": i,
            "type": order_type,
            "counters": counters,
            "ipc": ipc,
        })

    # Aggregate and display
    print("  --- Per-Order Counter Samples (first 10) ---")
    print()
    print(f"  {'#':<4} {'Type':<14} {'Cycles':<8} {'Instr':<8} {'IPC':<6} "
          f"{'L1miss':<8} {'LLCmiss':<8} {'BrMiss':<8}")
    print(f"  {'-'*4} {'-'*14} {'-'*8} {'-'*8} {'-'*6} {'-'*8} {'-'*8} {'-'*8}")

    for m in order_metrics[:10]:
        c = m["counters"]
        print(f"  {m['order_id']:<4} {m['type']:<14} "
              f"{c['cycles']:<8} {c['instructions']:<8} "
              f"{m['ipc']:<6.2f} "
              f"{c['L1-dcache-load-misses']:<8} "
              f"{c['LLC-load-misses']:<8} "
              f"{c['branch-misses']:<8}")

    # Compute statistics per order type
    print()
    print("  --- Aggregate Statistics by Order Type ---")
    print()

    by_type = collections.defaultdict(list)
    for m in order_metrics:
        by_type[m["type"]].append(m)

    print(f"  {'Order Type':<14} {'Count':<6} {'Avg Cycles':<12} {'Avg IPC':<10} "
          f"{'Avg L1miss':<12} {'Avg LLCmiss':<12}")
    print(f"  {'-'*14} {'-'*6} {'-'*12} {'-'*10} {'-'*12} {'-'*12}")

    for otype in order_types:
        if otype not in by_type:
            continue
        metrics = by_type[otype]
        n = len(metrics)
        avg_cycles = sum(m["counters"]["cycles"] for m in metrics) / n
        avg_ipc = sum(m["ipc"] for m in metrics) / n
        avg_l1 = sum(m["counters"]["L1-dcache-load-misses"] for m in metrics) / n
        avg_llc = sum(m["counters"]["LLC-load-misses"] for m in metrics) / n
        print(f"  {otype:<14} {n:<6} {avg_cycles:<12.1f} {avg_ipc:<10.2f} "
              f"{avg_l1:<12.1f} {avg_llc:<12.1f}")

    # Detect anomalies
    print()
    print("  --- Anomaly Detection ---")
    print()

    all_cycles = [m["counters"]["cycles"] for m in order_metrics]
    mean_cycles = sum(all_cycles) / len(all_cycles)
    stdev_cycles = (sum((c - mean_cycles) ** 2 for c in all_cycles) /
                    len(all_cycles)) ** 0.5
    threshold = mean_cycles + 2 * stdev_cycles

    anomalies = [m for m in order_metrics if m["counters"]["cycles"] > threshold]
    if anomalies:
        print(f"  Found {len(anomalies)} orders exceeding 2-sigma cycle count "
              f"(>{threshold:.0f} cycles):")
        for m in anomalies[:5]:
            c = m["counters"]
            print(f"    Order #{m['order_id']} ({m['type']}): "
                  f"{c['cycles']} cycles, "
                  f"LLC-misses={c['LLC-load-misses']}, "
                  f"IPC={m['ipc']:.2f}")
    else:
        print("  No anomalous orders detected (all within 2-sigma).")

    print()
    print("  --- How to embed real perf_event_open in C/C++ HFT code ---")
    print()
    print("    // At startup (once):")
    print("    int fd_cycles = open_counter(PERF_COUNT_HW_CPU_CYCLES);")
    print("    int fd_instr  = open_counter(PERF_COUNT_HW_INSTRUCTIONS);")
    print("    int fd_llc    = open_cache_counter(LLC, READ, MISS);")
    print()
    print("    // Per order (hot path):")
    print("    ioctl(fd_cycles, PERF_EVENT_IOC_RESET);")
    print("    ioctl(fd_cycles, PERF_EVENT_IOC_ENABLE);")
    print("    process_order(order);")
    print("    ioctl(fd_cycles, PERF_EVENT_IOC_DISABLE);")
    print("    read(fd_cycles, &cycles, 8);")
    print()
    print("    // Even faster: use RDPMC (user-space direct read, ~20 cycles)")
    print("    // Requires: pe.exclude_kernel=1, pe.pinned=1, CR4.PCE=1")
    print("    uint64_t start = rdpmc(counter_index);")
    print("    process_order(order);")
    print("    uint64_t delta = rdpmc(counter_index) - start;")
    print()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================

def print_takeaways():
    print("=" * 72)
    print("KEY TAKEAWAYS -- Bonus 04: Hardware Performance Counters (perf_event_open)")
    print("=" * 72)
    print("""
    1. perf_event_open IS THE RAW INTERFACE: It is the Linux syscall that
       underpins all of perf stat, perf record, and perf report. It returns
       a file descriptor tied to a hardware PMU counter. read() gets the
       count, ioctl() enables/disables/resets.

    2. PMU COUNTERS HAVE ZERO OVERHEAD: Hardware counters increment at CPU
       speed without any pipeline stalls. Reading via RDPMC costs ~20
       cycles. This makes them suitable for always-on production monitoring
       in HFT systems.

    3. COUNTER GROUPS ARE ESSENTIAL FOR RATIOS: To compute IPC (instructions
       / cycles), both counters MUST be in the same group (group_fd). Without
       grouping, multiplexing can make them count during different time
       windows, producing meaningless ratios.

    4. MULTIPLEXING INTRODUCES ERROR: When you request more events than
       physical counters, the kernel time-shares. Use time_enabled /
       time_running to scale, but the result is statistical. Minimize
       simultaneous events and use the pinned flag for critical counters.

    5. HFT EMBEDS COUNTERS IN THE TRADING LOOP: Open counters once at
       startup, reset/enable before each order, disable/read after. This
       gives per-trade L1 misses, LLC misses, branch misses, and IPC at
       negligible cost.

    6. CACHE MISSES DOMINATE HFT LATENCY: Sequential access (cache-friendly)
       can be 3-10x faster than random access (cache-hostile) for the same
       number of operations. perf_event_open makes this visible per-order.

    7. BRANCH PREDICTION IS MEASURABLE: The classic sorted vs unsorted
       benchmark shows 2-5x speedup from predictable branches. In HFT,
       use branchless code (cmov, conditional select) for hot-path decisions.

    8. KNOW THE COUNTER HIERARCHY: L1-dcache (~4 cycles), LLC (~40 cycles),
       DRAM (~200 cycles), dTLB miss (~7-100 cycles), branch miss (~15-20
       cycles). Each miss type requires a different fix strategy.

    INTERVIEW TIP: When asked "how would you measure cache misses for a
    specific function?", describe the perf_event_open flow: create attr
    struct with type=HW_CACHE and config encoding the specific cache level,
    open the fd, reset/enable around the function, disable/read the count.
    Mention counter groups for IPC and RDPMC for lowest-overhead reads.
    """)


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print()
    print("Bonus 04: Hardware Performance Counters (perf_event_open)")
    print("=" * 72)
    print("Target: HRT, Jane Street, Jump Trading interview preparation")
    print(f"Platform: {platform.system()} {platform.machine()}")
    print()

    demos = {
        "1": ("PMU Architecture Overview", demo_1_pmu_overview),
        "2": ("Cache Miss Measurement", demo_2_cache_miss_measurement),
        "3": ("IPC Measurement", demo_3_ipc_measurement),
        "4": ("Branch Prediction", demo_4_branch_prediction),
        "5": ("HFT Monitoring", demo_5_hft_monitoring),
    }

    if len(sys.argv) > 1:
        choice = sys.argv[1]
        if choice in demos:
            demos[choice][1]()
        elif choice == "all":
            for key in sorted(demos.keys()):
                demos[key][1]()
                print()
            print_takeaways()
        else:
            print(f"Unknown demo: {choice}")
            print(f"Usage: python {sys.argv[0]} [1-5|all]")
    else:
        for key in sorted(demos.keys()):
            demos[key][1]()
            print()
        print_takeaways()


# =============================================================================
# FURTHER READING
# =============================================================================
# - perf_event_open(2) man page — the raw PMU syscall: perf_event_attr,
#   counter groups, sampling, and ioctl enable/disable/reset control —
#   https://man7.org/linux/man-pages/man2/perf_event_open.2.html
# - Brendan Gregg, "Linux perf Examples" — perf one-liners, event selection,
#   CPU/off-CPU profiling, and flame graphs —
#   https://www.brendangregg.com/perf.html
# =============================================================================
