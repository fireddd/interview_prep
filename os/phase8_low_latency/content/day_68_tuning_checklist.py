"""
DAY 68: SYSTEM TUNING CHECKLIST -- The Complete HFT Server Tuning Playbook
===========================================================================

This is THE comprehensive checklist that every HFT systems engineer follows.
From BIOS settings to application-level optimizations, this covers every
layer of the stack that must be tuned for sub-microsecond latency.

The philosophy: eliminate ALL sources of non-determinism. Every jitter
source -- power management, interrupts, scheduler ticks, page faults,
memory allocation -- must be removed from the critical path.


=============================================================================
SECTION 1: THE TUNING STACK (ALL LAYERS)
=============================================================================

    +-----------------------------------------------------------------+
    |                    APPLICATION LAYER                             |
    |  mlockall(), SCHED_FIFO, CPU affinity, huge pages, TCP_NODELAY  |
    |  Pre-allocated pools, no malloc on hot path                     |
    +-----------------------------------------------------------------+
    |                    NIC / NETWORK LAYER                           |
    |  IRQ affinity, ring buffers, coalescing, busy poll              |
    |  Disable GRO/GSO, RSS pinning                                   |
    +-----------------------------------------------------------------+
    |                    KERNEL / SYSCTL LAYER                         |
    |  swappiness=0, THP=never, busy_poll, sched tuning               |
    |  net.core.rmem_max, zone_reclaim_mode=0                         |
    +-----------------------------------------------------------------+
    |                    BOOT PARAMETERS                               |
    |  isolcpus, nohz_full, rcu_nocbs, idle=poll                      |
    |  intel_idle.max_cstate=0, tsc=reliable                          |
    +-----------------------------------------------------------------+
    |                    BIOS / FIRMWARE                                |
    |  Disable C-states, P-states, SpeedStep, C1E, HyperThreading    |
    |  Performance mode, NUMA interleave OFF                          |
    +-----------------------------------------------------------------+
    |                    HARDWARE                                       |
    |  FPGA NIC (Solarflare/Xilinx), kernel bypass, NUMA topology     |
    +-----------------------------------------------------------------+


=============================================================================
SECTION 2: BIOS SETTINGS
=============================================================================

    +--------------------------+-------------------+----------------------+
    | Setting                  | Default           | HFT Recommended      |
    +--------------------------+-------------------+----------------------+
    | CPU Power Management     | Enabled           | DISABLED             |
    | C-States (C1E, C3, C6)  | Enabled           | ALL DISABLED         |
    | P-States / SpeedStep     | Enabled           | DISABLED             |
    | Turbo Boost              | Enabled           | DISABLED (debatable) |
    | HyperThreading (SMT)     | Enabled           | DISABLED             |
    | NUMA Interleave          | Disabled           | OFF (let OS manage) |
    | Hardware Prefetcher      | Enabled           | DISABLED (debatable) |
    | Power Profile            | Balanced          | PERFORMANCE          |
    | SR-IOV                   | Disabled           | ENABLED (for bypass) |
    +--------------------------+-------------------+----------------------+

    WHY DISABLE HYPERTHREADING?
    ---------------------------
    Two logical cores share ONE physical core's resources:

        Physical Core 0
        +--------------------------------------------+
        |  Execution Units (shared)                   |
        |  +--------+  +--------+                     |
        |  | ALU    |  | ALU    |  ... shared ...     |
        |  +--------+  +--------+                     |
        |                                             |
        |  +-------------------+  +----------------+  |
        |  | Logical Core 0   |  | Logical Core 1 |  |
        |  | (YOUR thread)    |  | (NOISY thread) |  |
        |  | - Registers      |  | - Registers    |  |
        |  | - Small buffers  |  | - Small buffers|  |
        |  +-------------------+  +----------------+  |
        |                                             |
        |  L1 Cache (shared), L2 Cache (shared)       |
        +--------------------------------------------+

    With HT enabled, a "noisy neighbor" on the sibling logical core:
    - Evicts YOUR data from L1/L2 cache
    - Competes for execution units, reorder buffer, TLB entries
    - Causes unpredictable latency spikes (jitter)

    HFT cares about WORST CASE latency, not throughput.
    HT improves throughput but DESTROYS latency determinism.


=============================================================================
SECTION 3: KERNEL BOOT PARAMETERS
=============================================================================

    Example /etc/default/grub GRUB_CMDLINE_LINUX:

    isolcpus=2-7 nohz_full=2-7 rcu_nocbs=2-7
    intel_idle.max_cstate=0 processor.max_cstate=0
    idle=poll nosoftlockup tsc=reliable
    transparent_hugepage=never
    skew_tick=1 nmi_watchdog=0

    PARAMETER BREAKDOWN:
    +---------------------------+------------------------------------------+
    | Parameter                 | Purpose                                  |
    +---------------------------+------------------------------------------+
    | isolcpus=2-7              | Remove cores 2-7 from scheduler;         |
    |                           | only explicitly pinned tasks run there   |
    +---------------------------+------------------------------------------+
    | nohz_full=2-7             | Disable timer tick on isolated cores;    |
    |                           | eliminates ~1000 interrupts/sec/core     |
    +---------------------------+------------------------------------------+
    | rcu_nocbs=2-7             | Move RCU callback processing off         |
    |                           | isolated cores to housekeeping cores     |
    +---------------------------+------------------------------------------+
    | intel_idle.max_cstate=0   | Prevent CPU from entering deep sleep;    |
    |                           | C-state wakeup can take 100+ us          |
    +---------------------------+------------------------------------------+
    | idle=poll                 | CPU busy-waits when idle instead of      |
    |                           | sleeping. Burns power but 0 wakeup cost  |
    +---------------------------+------------------------------------------+
    | tsc=reliable              | Trust TSC as clocksource, skip slow      |
    |                           | calibration; prevents fallback to HPET   |
    +---------------------------+------------------------------------------+
    | transparent_hugepage=never| Disable THP to avoid compaction stalls;  |
    |                           | use explicit huge pages instead          |
    +---------------------------+------------------------------------------+
    | nosoftlockup              | Disable soft lockup detector; it fires   |
    |                           | on isolated cores running tight loops    |
    +---------------------------+------------------------------------------+
    | skew_tick=1               | Offset timer ticks across cores to       |
    |                           | avoid synchronized cache line bouncing   |
    +---------------------------+------------------------------------------+

    idle=poll TRADEOFF:
    +---------------------+--------------------+
    |     idle=poll ON    |   idle=poll OFF     |
    +---------------------+--------------------+
    | Wakeup: 0 ns        | Wakeup: 1-200 us   |
    | Power: MAX (200W+)  | Power: Normal       |
    | Temp: Very High     | Temp: Normal        |
    | Latency: Best       | Latency: Variable   |
    +---------------------+--------------------+
    Worth it for HFT. Power cost is trivial vs trading revenue.


=============================================================================
SECTION 4: SYSCTL TUNINGS
=============================================================================

    # Memory
    vm.swappiness = 0                        # Never swap
    vm.zone_reclaim_mode = 0                 # Disable NUMA zone reclaim
    vm.min_free_kbytes = 1048576             # Keep 1GB free to avoid reclaim
    vm.overcommit_memory = 1                 # Always allow (we pre-allocate)
    vm.nr_hugepages = 1024                   # Pre-allocate 1024 x 2MB pages

    # Scheduler
    kernel.sched_min_granularity_ns = 10000000   # 10ms min timeslice
    kernel.sched_rt_runtime_us = -1              # No RT throttling

    # Network
    net.core.rmem_max = 16777216             # 16MB receive buffer
    net.core.wmem_max = 16777216             # 16MB send buffer
    net.core.rmem_default = 16777216
    net.core.wmem_default = 16777216
    net.core.netdev_max_backlog = 65536
    net.core.somaxconn = 65536
    net.core.busy_poll = 50                  # Busy-poll for 50us
    net.core.busy_read = 50                  # Busy-read for 50us
    net.ipv4.tcp_fastopen = 3                # Enable TFO


    # Disable THP (belt and suspenders with boot param)
    /sys/kernel/mm/transparent_hugepage/enabled = never


=============================================================================
SECTION 5: NIC TUNING
=============================================================================

    # Interrupt coalescing -- minimize batching delay
    ethtool -C eth0 rx-usecs 0 tx-usecs 0   # No coalescing delay
    ethtool -C eth0 rx-frames 1              # Interrupt per packet

    # Ring buffer sizes -- prevent drops under burst
    ethtool -G eth0 rx 4096 tx 4096

    # Disable offloads that add latency
    ethtool -K eth0 gro off gso off tso off lro off

    # RSS: Pin each NIC RX queue to a specific core
    # /proc/irq/<IRQ>/smp_affinity_list

    NIC INTERRUPT FLOW (tuned vs untuned):

    UNTUNED (high latency):
    Packet -> NIC -> Wait 100us (coalescing) -> IRQ -> Kernel -> App
                     ^^^^^^^^^^^^^^^^^^^^^^^^
                     This delay kills you

    TUNED (low latency):
    Packet -> NIC -> IRQ immediately -> Pinned core -> App
              (rx-usecs=0, rx-frames=1)

    KERNEL BYPASS (ultimate):
    Packet -> NIC -> DPDK/ef_vi -> App (no kernel at all)
              ~1-2 us end-to-end


=============================================================================
SECTION 6: APPLICATION-LEVEL TUNING
=============================================================================

    1. CPU AFFINITY: Pin trading thread to isolated core
       sched_setaffinity() / pthread_setaffinity_np()

    2. SCHED_FIFO: Real-time scheduling with highest priority
       sched_setscheduler(pid, SCHED_FIFO, {.priority = 99})

    3. mlockall(): Lock ALL pages in RAM, prevent page faults
       mlockall(MCL_CURRENT | MCL_FUTURE)

    4. HUGE PAGES: 2MB pages reduce TLB misses by 512x
       mmap(MAP_HUGETLB | MAP_HUGE_2MB)

    5. PRE-FAULT: Touch every page at startup to populate page tables
       memset(buffer, 0, size)  // force page table entries

    6. TCP_NODELAY: Disable Nagle's algorithm
       setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, 1)

    7. MEMORY POOLS: Pre-allocate everything, no malloc on hot path

    8. LOCK-FREE: Use atomic operations, avoid mutexes on hot path


    APPLICATION STARTUP SEQUENCE (HFT best practice):
    +-------------------------------------------------------+
    |  1. mlockall(MCL_CURRENT | MCL_FUTURE)                |
    |  2. Allocate all memory pools (huge pages)            |
    |  3. Pre-fault all allocated memory                    |
    |  4. Set CPU affinity to isolated core                 |
    |  5. Set SCHED_FIFO priority 99                        |
    |  6. Set TCP_NODELAY on all sockets                    |
    |  7. Warm up caches (run hot path with dummy data)     |
    |  8. Signal ready -- begin trading                     |
    +-------------------------------------------------------+


=============================================================================
INTERVIEW Q&A
=============================================================================

INTERVIEW: Q: Walk me through how you'd tune a Linux server for low-latency
              trading from bare metal to application.
           A: Start bottom-up:
              1. BIOS: Disable all power management (C-states, P-states,
                 SpeedStep). Disable HyperThreading. Set Performance mode.
              2. BOOT: isolcpus + nohz_full + rcu_nocbs for trading cores.
                 idle=poll, intel_idle.max_cstate=0, transparent_hugepage=never.
              3. SYSCTL: swappiness=0, zone_reclaim_mode=0, large socket
                 buffers (16MB+), busy_poll/busy_read, pre-allocate huge pages.
              4. NIC: Disable interrupt coalescing (rx-usecs=0), disable
                 offloads (GRO/GSO/TSO), set large ring buffers, pin IRQs.
                 Ideally use kernel bypass (DPDK, Solarflare ef_vi).
              5. APP: mlockall, SCHED_FIFO, CPU affinity to isolated cores,
                 huge pages, pre-fault memory, TCP_NODELAY, pre-allocated
                 pools, zero allocations on hot path, lock-free data structures.
              Key principle: eliminate ALL sources of non-determinism.

INTERVIEW: Q: Why disable hyperthreading for HFT?
           A: HyperThreading shares physical core resources (execution units,
              L1/L2 cache, TLB, branch predictor) between two logical cores.
              A "noisy neighbor" on the sibling core can evict your cache lines,
              compete for execution ports, and cause unpredictable latency
              spikes. HFT cares about worst-case (tail) latency, not throughput.
              Disabling HT gives each trading thread exclusive access to all
              core resources, eliminating this source of jitter. The throughput
              loss (typically ~20-30%) is irrelevant for HFT workloads which
              are latency-bound, not throughput-bound.

INTERVIEW: Q: What kernel boot parameters do you set for a trading server?
           A: The critical ones:
              - isolcpus=2-7: Reserve cores for trading threads only
              - nohz_full=2-7: Disable timer tick (~1000 IRQs/sec/core gone)
              - rcu_nocbs=2-7: Move RCU callbacks off trading cores
              - intel_idle.max_cstate=0: Prevent deep C-state sleep
              - idle=poll: Busy-wait instead of sleeping (0ns wakeup)
              - tsc=reliable: Use TSC clocksource, skip calibration
              - transparent_hugepage=never: Prevent THP compaction stalls
              - nosoftlockup: Prevent false lockup detection on busy cores
              Together these eliminate timer interrupts, RCU processing,
              C-state wakeup latency, and THP compaction from trading cores.

INTERVIEW: Q: Explain the tradeoff of idle=poll.
           A: idle=poll makes the CPU spin in a busy loop when idle instead of
              entering a low-power C-state. The benefit is zero wakeup latency
              -- when work arrives, the CPU is already fully powered and
              running, so it can begin processing immediately. Without it,
              waking from C1 takes ~1-10us, C3 ~50-100us, C6 ~100-200us.
              The cost is power: the CPU runs at full power 24/7 even when
              idle, consuming 100-200W extra per socket. For HFT, this is
              an easy tradeoff -- the power cost is maybe $500/year per server,
              while the latency improvement can be worth millions in trading
              edge. You combine this with intel_idle.max_cstate=0 as belt
              and suspenders.

=============================================================================
"""

import os
import sys
import platform
import subprocess
import struct
import ctypes
import ctypes.util
import textwrap
import socket
import time

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo reads and displays system tuning parameters using Python
# subprocess and file reads. In production, real tuning requires direct
# sysfs/procfs writes, MSR register access, and BIOS configuration in C.
# The GIL serializes threads, masking real concurrency bugs.
# See the C/C++ pseudocode section at the end for the real implementation.
# ============================================================================


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _run_cmd(cmd, shell=True):
    """Run a shell command and return stdout, or None on failure."""
    try:
        result = subprocess.run(
            cmd, shell=shell, capture_output=True, text=True, timeout=5
        )
        return result.stdout.strip() if result.returncode == 0 else None
    except Exception:
        return None


def _read_file(path):
    """Read a file and return contents, or None on failure."""
    try:
        with open(path, "r") as f:
            return f.read().strip()
    except Exception:
        return None


IS_LINUX = sys.platform.startswith("linux")
IS_MACOS = sys.platform == "darwin"


# ===========================================================================
# DEMO 1: System Audit -- Read ALL Current Low-Latency Settings
# ===========================================================================

def demo_1_system_audit():
    """
    DEMO 1: Audit current system settings relevant to low-latency.

    Reads CPU governor, huge pages, swappiness, scheduler parameters,
    transparent huge pages status, and other kernel tunables.
    Works on both Linux and macOS (with reduced info on macOS).
    """
    print("=" * 60)
    print("DEMO 1: System Audit -- Current Low-Latency Settings")
    print("=" * 60)
    print()

    results = {}

    # --- CPU Information ---
    print("[CPU Information]")
    cpu_count = os.cpu_count()
    print(f"  CPU count:          {cpu_count}")
    print(f"  Architecture:       {platform.machine()}")
    print(f"  Platform:           {sys.platform}")

    if IS_LINUX:
        # CPU model
        model = _run_cmd("grep -m1 'model name' /proc/cpuinfo | cut -d: -f2")
        if model:
            print(f"  CPU model:         {model.strip()}")

        # CPU frequency
        for i in range(min(cpu_count or 1, 4)):
            freq_path = f"/sys/devices/system/cpu/cpu{i}/cpufreq/scaling_cur_freq"
            freq = _read_file(freq_path)
            if freq:
                freq_mhz = int(freq) / 1000
                print(f"  CPU {i} frequency:    {freq_mhz:.0f} MHz")

        # CPU governor
        gov_path = "/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor"
        governor = _read_file(gov_path)
        if governor:
            print(f"  CPU governor:       {governor}")
            results["governor"] = governor
        else:
            print("  CPU governor:       [not readable]")

        # Hyperthreading
        smt = _read_file("/sys/devices/system/cpu/smt/active")
        if smt is not None:
            ht_status = "ENABLED" if smt == "1" else "DISABLED"
            print(f"  HyperThreading:     {ht_status}")
            results["hyperthreading"] = ht_status

        # Isolated CPUs
        isolated = _read_file("/sys/devices/system/cpu/isolated")
        if isolated is not None:
            print(f"  Isolated CPUs:      {isolated if isolated else '(none)'}")
            results["isolated_cpus"] = isolated

        # nohz_full
        nohz = _run_cmd("cat /proc/cmdline | tr ' ' '\\n' | grep nohz_full")
        if nohz:
            print(f"  nohz_full:          {nohz}")
        else:
            print("  nohz_full:          NOT SET")

    elif IS_MACOS:
        model = _run_cmd("sysctl -n machdep.cpu.brand_string 2>/dev/null")
        if model:
            print(f"  CPU model:         {model}")
        else:
            chip = _run_cmd("sysctl -n machdep.cpu.brand 2>/dev/null")
            if chip:
                print(f"  CPU:               {chip}")

        freq = _run_cmd("sysctl -n hw.cpufrequency 2>/dev/null")
        if freq:
            print(f"  CPU frequency:      {int(freq) // 1_000_000} MHz")

    print()

    # --- Memory Settings ---
    print("[Memory Settings]")

    if IS_LINUX:
        # Swappiness
        swappiness = _read_file("/proc/sys/vm/swappiness")
        if swappiness:
            print(f"  vm.swappiness:      {swappiness}")
            results["swappiness"] = swappiness

        # Zone reclaim mode
        zrm = _read_file("/proc/sys/vm/zone_reclaim_mode")
        if zrm:
            print(f"  zone_reclaim_mode:  {zrm}")
            results["zone_reclaim_mode"] = zrm

        # Transparent Huge Pages
        thp = _read_file("/sys/kernel/mm/transparent_hugepage/enabled")
        if thp:
            # Format: "always [madvise] never" -- brackets show active
            import re
            active = re.search(r'\[(\w+)\]', thp)
            active_val = active.group(1) if active else thp
            print(f"  THP:                {active_val}")
            results["thp"] = active_val

        # Huge pages
        hp_total = _read_file("/proc/sys/vm/nr_hugepages")
        hp_free = _read_file("/proc/meminfo")
        if hp_total:
            print(f"  nr_hugepages:       {hp_total}")
            results["nr_hugepages"] = hp_total
        if hp_free:
            for line in hp_free.split("\n"):
                if "HugePages_Free" in line:
                    print(f"  {line.strip()}")
                elif "Hugepagesize" in line:
                    print(f"  {line.strip()}")

        # Overcommit
        overcommit = _read_file("/proc/sys/vm/overcommit_memory")
        if overcommit:
            print(f"  overcommit_memory:  {overcommit}")

        # Min free kbytes
        min_free = _read_file("/proc/sys/vm/min_free_kbytes")
        if min_free:
            print(f"  min_free_kbytes:    {min_free}")

    elif IS_MACOS:
        swap_usage = _run_cmd("sysctl -n vm.swapusage 2>/dev/null")
        if swap_usage:
            print(f"  Swap usage:         {swap_usage}")
        mem_size = _run_cmd("sysctl -n hw.memsize 2>/dev/null")
        if mem_size:
            gb = int(mem_size) / (1024**3)
            print(f"  Physical memory:    {gb:.1f} GB")
        print("  (THP, huge pages, swappiness are Linux-specific)")

    print()

    # --- Network Settings ---
    print("[Network Settings]")

    if IS_LINUX:
        rmem = _read_file("/proc/sys/net/core/rmem_max")
        wmem = _read_file("/proc/sys/net/core/wmem_max")
        busy_poll = _read_file("/proc/sys/net/core/busy_poll")
        busy_read = _read_file("/proc/sys/net/core/busy_read")
        backlog = _read_file("/proc/sys/net/core/netdev_max_backlog")

        if rmem:
            print(f"  net.core.rmem_max:      {rmem} ({int(rmem)//1024//1024}MB)")
        if wmem:
            print(f"  net.core.wmem_max:      {wmem} ({int(wmem)//1024//1024}MB)")
        if busy_poll:
            print(f"  net.core.busy_poll:     {busy_poll}")
            results["busy_poll"] = busy_poll
        if busy_read:
            print(f"  net.core.busy_read:     {busy_read}")
        if backlog:
            print(f"  net.core.netdev_max_backlog: {backlog}")

    elif IS_MACOS:
        rmem = _run_cmd("sysctl -n net.inet.tcp.recvspace 2>/dev/null")
        wmem = _run_cmd("sysctl -n net.inet.tcp.sendspace 2>/dev/null")
        if rmem:
            print(f"  tcp.recvspace:      {rmem}")
        if wmem:
            print(f"  tcp.sendspace:      {wmem}")
        print("  (busy_poll is Linux-specific)")

    print()

    # --- Scheduler Settings ---
    print("[Scheduler Settings]")

    if IS_LINUX:
        sched_gran = _read_file("/proc/sys/kernel/sched_min_granularity_ns")
        rt_runtime = _read_file("/proc/sys/kernel/sched_rt_runtime_us")
        if sched_gran:
            print(f"  sched_min_granularity_ns: {sched_gran}")
        if rt_runtime:
            print(f"  sched_rt_runtime_us:      {rt_runtime}")
            results["rt_runtime"] = rt_runtime

        # Check boot command line
        cmdline = _read_file("/proc/cmdline")
        if cmdline:
            print(f"\n  [Boot Command Line]")
            params = cmdline.split()
            hft_params = [
                "isolcpus", "nohz_full", "rcu_nocbs", "idle=",
                "intel_idle", "processor.max_cstate", "tsc=",
                "transparent_hugepage", "nosoftlockup", "skew_tick",
                "nmi_watchdog"
            ]
            found_any = False
            for param in params:
                for hp in hft_params:
                    if hp in param:
                        print(f"    {param}")
                        found_any = True
                        break
            if not found_any:
                print("    (no HFT-specific boot parameters found)")

    elif IS_MACOS:
        print("  (Linux scheduler tunables not available on macOS)")
        # Show macOS scheduling info
        kern_hz = _run_cmd("sysctl -n kern.clockrate 2>/dev/null")
        if kern_hz:
            print(f"  kern.clockrate:     {kern_hz}")

    print()
    return results


# ===========================================================================
# DEMO 2: Complete Tuning Checklist with Current vs Recommended
# ===========================================================================

def demo_2_tuning_checklist():
    """
    DEMO 2: Display the complete tuning checklist.

    Shows current value vs recommended value for every tunable,
    with a PASS/FAIL/WARN indicator for each.
    """
    print("=" * 60)
    print("DEMO 2: Tuning Checklist -- Current vs Recommended")
    print("=" * 60)
    print()

    # Define all checks: (name, file/command, recommended, check_type)
    # check_type: 'eq' (must equal), 'gte' (must be >=), 'contains'
    checklist = []

    if IS_LINUX:
        checklist = [
            # --- Memory ---
            ("vm.swappiness", "/proc/sys/vm/swappiness", "0", "eq"),
            ("vm.zone_reclaim_mode", "/proc/sys/vm/zone_reclaim_mode", "0", "eq"),
            ("vm.overcommit_memory", "/proc/sys/vm/overcommit_memory", "1", "eq"),
            ("vm.nr_hugepages", "/proc/sys/vm/nr_hugepages", "1024", "gte"),
            ("vm.min_free_kbytes", "/proc/sys/vm/min_free_kbytes", "1048576", "gte"),
            # --- Network ---
            ("net.core.rmem_max", "/proc/sys/net/core/rmem_max", "16777216", "gte"),
            ("net.core.wmem_max", "/proc/sys/net/core/wmem_max", "16777216", "gte"),
            ("net.core.busy_poll", "/proc/sys/net/core/busy_poll", "50", "gte"),
            ("net.core.busy_read", "/proc/sys/net/core/busy_read", "50", "gte"),
            ("net.core.netdev_max_backlog", "/proc/sys/net/core/netdev_max_backlog",
             "65536", "gte"),
            # --- Scheduler ---
            ("kernel.sched_rt_runtime_us", "/proc/sys/kernel/sched_rt_runtime_us",
             "-1", "eq"),
        ]
    elif IS_MACOS:
        # macOS has fewer tunables but we can still check some
        checklist = [
            ("net.inet.tcp.delayed_ack", "sysctl:net.inet.tcp.delayed_ack", "0", "eq"),
        ]

    if not checklist:
        print("  No checklist items available for this platform.")
        print("  This checklist is designed for Linux servers.")
        print()
        _print_reference_checklist()
        return

    # Header
    fmt = "  {:<35} {:>12} {:>12}  {}"
    print(fmt.format("PARAMETER", "CURRENT", "RECOMMEND", "STATUS"))
    print("  " + "-" * 76)

    pass_count = 0
    fail_count = 0
    warn_count = 0

    for name, source, recommended, check_type in checklist:
        # Get current value
        if source.startswith("sysctl:"):
            param = source.split(":", 1)[1]
            current = _run_cmd(f"sysctl -n {param} 2>/dev/null")
        else:
            current = _read_file(source)

        if current is None:
            status = "SKIP"
            current_display = "[N/A]"
        else:
            current_display = current[:12]  # truncate for display
            if check_type == "eq":
                if current.strip() == recommended:
                    status = "PASS"
                    pass_count += 1
                else:
                    status = "FAIL"
                    fail_count += 1
            elif check_type == "gte":
                try:
                    if int(current.strip()) >= int(recommended):
                        status = "PASS"
                        pass_count += 1
                    else:
                        status = "FAIL"
                        fail_count += 1
                except ValueError:
                    status = "WARN"
                    warn_count += 1
            elif check_type == "contains":
                if recommended in current:
                    status = "PASS"
                    pass_count += 1
                else:
                    status = "FAIL"
                    fail_count += 1

        # Color-code status
        status_str = f"[{status}]"
        print(fmt.format(name, current_display, recommended, status_str))

    # Additional boot parameter checks (Linux only)
    if IS_LINUX:
        print()
        print("  [Boot Parameter Checks]")
        print("  " + "-" * 76)
        cmdline = _read_file("/proc/cmdline") or ""

        boot_checks = [
            ("isolcpus", "isolcpus=<cores>"),
            ("nohz_full", "nohz_full=<cores>"),
            ("rcu_nocbs", "rcu_nocbs=<cores>"),
            ("idle=poll", "idle=poll"),
            ("intel_idle.max_cstate=0", "intel_idle.max_cstate=0"),
            ("transparent_hugepage=never", "transparent_hugepage=never"),
            ("tsc=reliable", "tsc=reliable"),
            ("nosoftlockup", "nosoftlockup"),
        ]

        for param, display in boot_checks:
            present = param in cmdline
            status = "PASS" if present else "FAIL"
            current_display = "SET" if present else "NOT SET"
            if not present:
                fail_count += 1
            else:
                pass_count += 1
            print(fmt.format(display, current_display, "SET", f"[{status}]"))

    # THP check
    if IS_LINUX:
        thp = _read_file("/sys/kernel/mm/transparent_hugepage/enabled")
        if thp:
            import re
            active = re.search(r'\[(\w+)\]', thp)
            thp_val = active.group(1) if active else "unknown"
            status = "PASS" if thp_val == "never" else "FAIL"
            if status == "FAIL":
                fail_count += 1
            else:
                pass_count += 1
            print(fmt.format("THP enabled", thp_val, "never", f"[{status}]"))

    print()
    total = pass_count + fail_count + warn_count
    print(f"  RESULTS: {pass_count}/{total} PASS, "
          f"{fail_count}/{total} FAIL, {warn_count}/{total} WARN")
    if fail_count > 0:
        print(f"  >>> {fail_count} settings need tuning for optimal latency")
    else:
        print("  >>> All checked settings are properly tuned!")
    print()

    if IS_MACOS:
        _print_reference_checklist()


def _print_reference_checklist():
    """Print the reference checklist for non-Linux systems."""
    print("  [Reference Checklist -- What to Tune on a Linux Trading Server]")
    print()
    items = [
        ("BIOS", [
            "Disable C-states, P-states, SpeedStep, C1E",
            "Disable HyperThreading",
            "Set Performance power profile",
            "Disable hardware prefetcher (optional)",
        ]),
        ("Boot Parameters", [
            "isolcpus=<trading_cores>",
            "nohz_full=<trading_cores>",
            "rcu_nocbs=<trading_cores>",
            "intel_idle.max_cstate=0",
            "idle=poll",
            "tsc=reliable",
            "transparent_hugepage=never",
            "nosoftlockup",
        ]),
        ("Sysctl", [
            "vm.swappiness=0",
            "vm.zone_reclaim_mode=0",
            "vm.nr_hugepages=1024+",
            "net.core.rmem_max=16777216",
            "net.core.wmem_max=16777216",
            "net.core.busy_poll=50",
            "kernel.sched_rt_runtime_us=-1",
        ]),
        ("NIC", [
            "ethtool -C eth0 rx-usecs 0 tx-usecs 0",
            "ethtool -G eth0 rx 4096 tx 4096",
            "ethtool -K eth0 gro off gso off tso off",
            "Pin IRQs to specific cores",
        ]),
        ("Application", [
            "mlockall(MCL_CURRENT | MCL_FUTURE)",
            "SCHED_FIFO priority 99",
            "CPU affinity to isolated core",
            "Huge pages (MAP_HUGETLB)",
            "Pre-fault all memory",
            "TCP_NODELAY on all sockets",
            "No malloc on hot path",
        ]),
    ]

    for category, settings in items:
        print(f"  [{category}]")
        for s in settings:
            print(f"    [ ] {s}")
        print()


# ===========================================================================
# DEMO 3: Generate Complete Tuning Script
# ===========================================================================

def demo_3_generate_tuning_script():
    """
    DEMO 3: Generate a complete bash script that applies all recommended
    tunings for an HFT trading server.

    The script is printed to stdout and can be redirected to a file.
    In production, this would be run once at boot via a systemd service.
    """
    print("=" * 60)
    print("DEMO 3: Generate Complete Tuning Script")
    print("=" * 60)
    print()

    script = textwrap.dedent("""\
    #!/bin/bash
    #
    # HFT Server Tuning Script
    # =========================
    # Apply all recommended tunings for low-latency trading.
    # Run as root at boot time (e.g., via systemd oneshot service).
    #
    # Usage: sudo ./hft_tune.sh [TRADING_CORES]
    # Example: sudo ./hft_tune.sh 2-7
    #
    # WARNING: This script modifies system settings. Review before running.
    #          Some settings (BIOS, boot params) must be set separately.

    set -euo pipefail

    TRADING_CORES="${1:-2-7}"
    echo "=== HFT Server Tuning Script ==="
    echo "Trading cores: $TRADING_CORES"
    echo ""

    # ---------------------------------------------------------------
    # 1. MEMORY TUNING
    # ---------------------------------------------------------------
    echo "[1/6] Memory tuning..."

    # Never swap -- trading data must stay in RAM
    sysctl -w vm.swappiness=0

    # Disable NUMA zone reclaim -- let the allocator choose freely
    sysctl -w vm.zone_reclaim_mode=0

    # Allow overcommit (we pre-allocate and mlockall anyway)
    sysctl -w vm.overcommit_memory=1

    # Keep 1GB free to avoid sudden reclaim storms
    sysctl -w vm.min_free_kbytes=1048576

    # Pre-allocate huge pages (2MB each, 1024 = 2GB)
    sysctl -w vm.nr_hugepages=1024

    # Disable Transparent Huge Pages (causes compaction stalls)
    echo never > /sys/kernel/mm/transparent_hugepage/enabled
    echo never > /sys/kernel/mm/transparent_hugepage/defrag

    echo "  Memory tuning applied."

    # ---------------------------------------------------------------
    # 2. NETWORK TUNING
    # ---------------------------------------------------------------
    echo "[2/6] Network tuning..."

    # Large socket buffers (16MB)
    sysctl -w net.core.rmem_max=16777216
    sysctl -w net.core.wmem_max=16777216
    sysctl -w net.core.rmem_default=16777216
    sysctl -w net.core.wmem_default=16777216

    # Large backlog to prevent drops
    sysctl -w net.core.netdev_max_backlog=65536
    sysctl -w net.core.somaxconn=65536

    # Kernel busy polling -- spin for 50us waiting for packets
    sysctl -w net.core.busy_poll=50
    sysctl -w net.core.busy_read=50

    # TCP optimizations
    sysctl -w net.ipv4.tcp_fastopen=3

    echo "  Network tuning applied."

    # ---------------------------------------------------------------
    # 3. SCHEDULER TUNING
    # ---------------------------------------------------------------
    echo "[3/6] Scheduler tuning..."

    # Disable RT throttling (allows SCHED_FIFO to use 100% of core)
    sysctl -w kernel.sched_rt_runtime_us=-1

    # Increase minimum scheduler granularity
    sysctl -w kernel.sched_min_granularity_ns=10000000

    echo "  Scheduler tuning applied."

    # ---------------------------------------------------------------
    # 4. CPU TUNING
    # ---------------------------------------------------------------
    echo "[4/6] CPU tuning..."

    # Set performance governor on all cores
    for cpu in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do
        echo performance > "$cpu" 2>/dev/null || true
    done

    # Disable CPU frequency boost (more deterministic)
    if [ -f /sys/devices/system/cpu/cpufreq/boost ]; then
        echo 0 > /sys/devices/system/cpu/cpufreq/boost
    fi
    if [ -f /sys/devices/system/cpu/intel_pstate/no_turbo ]; then
        echo 1 > /sys/devices/system/cpu/intel_pstate/no_turbo
    fi

    echo "  CPU tuning applied."

    # ---------------------------------------------------------------
    # 5. IRQ AFFINITY -- Move all IRQs off trading cores
    # ---------------------------------------------------------------
    echo "[5/6] IRQ affinity tuning..."

    # Calculate housekeeping core mask (cores NOT in TRADING_CORES)
    # For simplicity, pin all IRQs to core 0
    HOUSEKEEPING_MASK="1"

    # Move all IRQs to housekeeping cores
    for irq_dir in /proc/irq/[0-9]*; do
        irq=$(basename "$irq_dir")
        echo "$HOUSEKEEPING_MASK" > "/proc/irq/$irq/smp_affinity" 2>/dev/null || true
    done

    # Set default IRQ affinity for new devices
    echo "$HOUSEKEEPING_MASK" > /proc/irq/default_smp_affinity 2>/dev/null || true

    echo "  IRQ affinity tuning applied."

    # ---------------------------------------------------------------
    # 6. NIC TUNING (adapt interface name as needed)
    # ---------------------------------------------------------------
    echo "[6/6] NIC tuning..."

    NIC="${NIC_IFACE:-eth0}"

    if command -v ethtool &>/dev/null && ip link show "$NIC" &>/dev/null; then
        # Disable interrupt coalescing -- immediate interrupts
        ethtool -C "$NIC" rx-usecs 0 tx-usecs 0 2>/dev/null || true
        ethtool -C "$NIC" rx-frames 1 2>/dev/null || true

        # Maximize ring buffer
        ethtool -G "$NIC" rx 4096 tx 4096 2>/dev/null || true

        # Disable offloads that add latency
        ethtool -K "$NIC" gro off 2>/dev/null || true
        ethtool -K "$NIC" gso off 2>/dev/null || true
        ethtool -K "$NIC" tso off 2>/dev/null || true
        ethtool -K "$NIC" lro off 2>/dev/null || true

        echo "  NIC ($NIC) tuning applied."
    else
        echo "  NIC tuning skipped (ethtool not available or $NIC not found)"
    fi

    # ---------------------------------------------------------------
    # SUMMARY
    # ---------------------------------------------------------------
    echo ""
    echo "=== Tuning Complete ==="
    echo ""
    echo "REMINDER: The following must be set separately:"
    echo "  1. BIOS: Disable C-states, P-states, HyperThreading"
    echo "  2. GRUB: Add to GRUB_CMDLINE_LINUX in /etc/default/grub:"
    echo "     isolcpus=$TRADING_CORES nohz_full=$TRADING_CORES \\\\"
    echo "     rcu_nocbs=$TRADING_CORES intel_idle.max_cstate=0 \\\\"
    echo "     processor.max_cstate=0 idle=poll nosoftlockup \\\\"
    echo "     tsc=reliable transparent_hugepage=never \\\\"
    echo "     skew_tick=1 nmi_watchdog=0"
    echo "     Then: update-grub && reboot"
    echo ""
    echo "Verify with: cat /proc/cmdline"
    """)

    # Print with line numbers for readability
    lines = script.split("\n")
    for i, line in enumerate(lines, 1):
        print(f"  {i:3d} | {line}")

    print()
    print(f"  Total: {len(lines)} lines")
    print("  Save with: python3 day_68_tuning_checklist.py > /dev/null")
    print("  (In production, redirect DEMO 3 output to hft_tune.sh)")
    print()


# ===========================================================================
# DEMO 4: NIC Audit -- Check Network Interface Settings
# ===========================================================================

def demo_4_nic_audit():
    """
    DEMO 4: Audit NIC settings for low-latency readiness.

    Checks ring buffer sizes, interrupt coalescing, offload settings,
    and driver information. Uses ethtool on Linux, networksetup on macOS.
    """
    print("=" * 60)
    print("DEMO 4: NIC Audit -- Network Interface Settings")
    print("=" * 60)
    print()

    # Find the primary network interface
    if IS_LINUX:
        # Get default route interface
        iface = _run_cmd(
            "ip route show default 2>/dev/null | awk '{print $5}' | head -1"
        )
        if not iface:
            iface = _run_cmd("ls /sys/class/net/ | grep -v lo | head -1")
    elif IS_MACOS:
        iface = _run_cmd(
            "route -n get default 2>/dev/null | awk '/interface:/{print $2}'"
        )
        if not iface:
            iface = _run_cmd(
                "networksetup -listallhardwareports 2>/dev/null "
                "| awk '/Device:/{print $2}' | head -1"
            )
    else:
        iface = None

    if not iface:
        print("  Could not determine primary network interface.")
        print("  Showing reference NIC tuning checklist instead.")
        print()
        _print_nic_reference()
        return

    print(f"  Primary interface: {iface}")
    print()

    if IS_LINUX:
        # Driver info
        print("  [Driver Information]")
        driver_info = _run_cmd(f"ethtool -i {iface} 2>/dev/null")
        if driver_info:
            for line in driver_info.split("\n")[:4]:
                print(f"    {line}")
        else:
            print("    ethtool not available (install: apt install ethtool)")
        print()

        # Ring buffer
        print("  [Ring Buffer Sizes]")
        ring_info = _run_cmd(f"ethtool -g {iface} 2>/dev/null")
        if ring_info:
            for line in ring_info.split("\n"):
                if line.strip():
                    print(f"    {line}")
        else:
            print("    Not available")
        print()

        # Coalescing
        print("  [Interrupt Coalescing]")
        coal_info = _run_cmd(f"ethtool -c {iface} 2>/dev/null")
        if coal_info:
            for line in coal_info.split("\n"):
                stripped = line.strip()
                if any(k in stripped.lower() for k in
                       ["rx-usecs:", "tx-usecs:", "rx-frames:", "adaptive"]):
                    print(f"    {stripped}")
                    if "rx-usecs:" in stripped:
                        try:
                            val = int(stripped.split(":")[1].strip())
                            rec = "GOOD (0)" if val == 0 else f"TUNE (set to 0, currently {val})"
                            print(f"      -> {rec}")
                        except (ValueError, IndexError):
                            pass
        else:
            print("    Not available")
        print()

        # Offloads
        print("  [Offload Settings]")
        offload_info = _run_cmd(f"ethtool -k {iface} 2>/dev/null")
        if offload_info:
            check_offloads = [
                "generic-receive-offload",
                "generic-segmentation-offload",
                "tcp-segmentation-offload",
                "large-receive-offload",
            ]
            for line in offload_info.split("\n"):
                for offload in check_offloads:
                    if offload in line:
                        on_off = "on" if ": on" in line else "off"
                        rec = "GOOD" if on_off == "off" else "TUNE (disable for latency)"
                        print(f"    {line.strip()}  -> {rec}")
        else:
            print("    Not available")
        print()

        # IRQ affinity for NIC
        print("  [IRQ Affinity]")
        irqs = _run_cmd(f"grep {iface} /proc/interrupts 2>/dev/null")
        if irqs:
            lines = irqs.strip().split("\n")
            print(f"    Found {len(lines)} IRQ(s) for {iface}")
            for line in lines[:4]:  # Show first 4
                irq_num = line.split(":")[0].strip()
                affinity = _read_file(f"/proc/irq/{irq_num}/smp_affinity_list")
                if affinity:
                    print(f"    IRQ {irq_num}: pinned to core(s) {affinity}")
        else:
            print("    No IRQ info available")

    elif IS_MACOS:
        # macOS has limited NIC tuning visibility
        print("  [Interface Details]")
        ifconfig = _run_cmd(f"ifconfig {iface} 2>/dev/null")
        if ifconfig:
            for line in ifconfig.split("\n"):
                stripped = line.strip()
                if any(k in stripped for k in
                       ["mtu", "media:", "status:", "inet "]):
                    print(f"    {stripped}")
        print()

        # Show what we'd check on Linux
        print("  [macOS Limitations]")
        print("    macOS does not expose NIC tuning parameters like Linux.")
        print("    On a Linux trading server, you would check:")
        print("      ethtool -g <iface>   (ring buffers)")
        print("      ethtool -c <iface>   (coalescing)")
        print("      ethtool -k <iface>   (offloads)")
        print("      ethtool -i <iface>   (driver)")
        print()
        _print_nic_reference()

    print()


def _print_nic_reference():
    """Print reference NIC tuning commands."""
    print("  [Reference NIC Tuning Commands]")
    cmds = [
        ("Disable coalescing", "ethtool -C eth0 rx-usecs 0 tx-usecs 0"),
        ("Single-frame IRQ", "ethtool -C eth0 rx-frames 1"),
        ("Max ring buffers", "ethtool -G eth0 rx 4096 tx 4096"),
        ("Disable GRO", "ethtool -K eth0 gro off"),
        ("Disable GSO", "ethtool -K eth0 gso off"),
        ("Disable TSO", "ethtool -K eth0 tso off"),
        ("Disable LRO", "ethtool -K eth0 lro off"),
        ("Pin IRQ to core", "echo 4 > /proc/irq/<NIC_IRQ>/smp_affinity"),
    ]
    for desc, cmd in cmds:
        print(f"    {desc:25s} {cmd}")


# ===========================================================================
# DEMO 5: Application-Level Optimization Code Snippets
# ===========================================================================

def demo_5_application_checklist():
    """
    DEMO 5: Generate and demonstrate application-level optimizations.

    Shows working Python code for each optimization and the equivalent
    C code that you'd use in a real HFT system.
    """
    print("=" * 60)
    print("DEMO 5: Application-Level Optimization Checklist")
    print("=" * 60)
    print()

    # --- 1. CPU Affinity ---
    print("  [1] CPU AFFINITY -- Pin thread to specific core")
    print("  " + "-" * 56)

    if IS_LINUX:
        try:
            pid = os.getpid()
            current_affinity = os.sched_getaffinity(pid)
            print(f"    Current affinity: {sorted(current_affinity)}")

            # Demonstrate setting affinity (pick last core)
            target_core = max(current_affinity)
            os.sched_setaffinity(pid, {target_core})
            new_affinity = os.sched_getaffinity(pid)
            print(f"    Set affinity to core {target_core}: {sorted(new_affinity)}")

            # Restore
            os.sched_setaffinity(pid, current_affinity)
            print(f"    Restored affinity: {sorted(os.sched_getaffinity(pid))}")
        except (AttributeError, OSError) as e:
            print(f"    sched_setaffinity not available: {e}")
    elif IS_MACOS:
        print("    macOS does not support sched_setaffinity.")
        print("    Use thread_policy_set() with THREAD_AFFINITY_POLICY.")

    print()
    print("    C equivalent:")
    print("    -------------------------------------------------")
    print("    cpu_set_t cpuset;")
    print("    CPU_ZERO(&cpuset);")
    print("    CPU_SET(2, &cpuset);  // pin to core 2")
    print("    sched_setaffinity(0, sizeof(cpuset), &cpuset);")
    print("    // or: pthread_setaffinity_np(thread, ...)")
    print()

    # --- 2. SCHED_FIFO ---
    print("  [2] SCHED_FIFO -- Real-time scheduling priority")
    print("  " + "-" * 56)

    if IS_LINUX:
        try:
            pid = os.getpid()
            current_policy = os.sched_getscheduler(pid)
            policy_names = {0: "SCHED_OTHER", 1: "SCHED_FIFO", 2: "SCHED_RR"}
            print(f"    Current policy: {policy_names.get(current_policy, current_policy)}")

            # Show priority range
            fifo_min = os.sched_get_priority_min(os.SCHED_FIFO)
            fifo_max = os.sched_get_priority_max(os.SCHED_FIFO)
            print(f"    SCHED_FIFO priority range: {fifo_min}-{fifo_max}")
            print(f"    (HFT typically uses priority {fifo_max})")
            print(f"    Setting SCHED_FIFO requires root (CAP_SYS_NICE)")
        except (AttributeError, OSError) as e:
            print(f"    SCHED_FIFO not available: {e}")
    else:
        print("    SCHED_FIFO is Linux-specific.")
        print("    macOS equivalent: thread_policy_set with THREAD_TIME_CONSTRAINT_POLICY")

    print()
    print("    C equivalent:")
    print("    -------------------------------------------------")
    print("    struct sched_param param;")
    print("    param.sched_priority = 99;  // highest RT priority")
    print("    sched_setscheduler(0, SCHED_FIFO, &param);")
    print()

    # --- 3. mlockall ---
    print("  [3] mlockall() -- Lock all pages in RAM")
    print("  " + "-" * 56)

    MCL_CURRENT = 1
    MCL_FUTURE = 2

    libc_name = ctypes.util.find_library("c")
    if libc_name:
        try:
            libc = ctypes.CDLL(libc_name, use_errno=True)
            # Try mlockall (will fail without root/CAP_IPC_LOCK)
            result = libc.mlockall(MCL_CURRENT | MCL_FUTURE)
            if result == 0:
                print("    mlockall(MCL_CURRENT | MCL_FUTURE) = SUCCESS")
                print("    All current and future pages locked in RAM.")
                # Unlock
                libc.munlockall()
                print("    munlockall() called to clean up.")
            else:
                errno = ctypes.get_errno()
                print(f"    mlockall() failed (errno={errno}) -- requires root or CAP_IPC_LOCK")
                print("    In production: run with elevated privileges")
        except Exception as e:
            print(f"    mlockall not available: {e}")
    else:
        print("    libc not found")

    print()
    print("    C equivalent:")
    print("    -------------------------------------------------")
    print("    #include <sys/mman.h>")
    print("    mlockall(MCL_CURRENT | MCL_FUTURE);")
    print("    // MCL_CURRENT: lock all currently mapped pages")
    print("    // MCL_FUTURE:  lock all pages mapped in the future")
    print()

    # --- 4. Huge Pages ---
    print("  [4] HUGE PAGES -- 2MB pages reduce TLB misses by 512x")
    print("  " + "-" * 56)

    # Check huge page availability
    if IS_LINUX:
        hp_total = _read_file("/proc/sys/vm/nr_hugepages")
        hp_size = _read_file("/proc/meminfo")
        if hp_total:
            print(f"    Configured huge pages: {hp_total}")
        if hp_size:
            for line in hp_size.split("\n"):
                if "HugePages_Free" in line or "Hugepagesize" in line:
                    print(f"    {line.strip()}")
    elif IS_MACOS:
        # macOS supports superpage via VM_FLAGS_SUPERPAGE_SIZE_2MB
        print("    macOS supports 2MB superpages via mmap VM_FLAGS_SUPERPAGE_SIZE_2MB")

    # Demonstrate mmap with MAP_HUGETLB flag
    print()
    print("    C equivalent:")
    print("    -------------------------------------------------")
    print("    #include <sys/mman.h>")
    print("    void *p = mmap(NULL, size,")
    print("        PROT_READ | PROT_WRITE,")
    print("        MAP_PRIVATE | MAP_ANONYMOUS | MAP_HUGETLB | MAP_HUGE_2MB,")
    print("        -1, 0);")
    print("    if (p == MAP_FAILED) perror(\"mmap hugepage\");")
    print()
    print("    // Pre-fault all pages at startup:")
    print("    memset(p, 0, size);  // forces page table population")
    print()

    # --- 5. TCP_NODELAY ---
    print("  [5] TCP_NODELAY -- Disable Nagle's algorithm")
    print("  " + "-" * 56)

    # Demonstrate setting TCP_NODELAY
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        # Check current Nagle state
        current = sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY)
        print(f"    Default TCP_NODELAY: {current} ({'ON' if current else 'OFF'})")

        # Enable TCP_NODELAY
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        new_val = sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY)
        print(f"    After setting:       {new_val} ({'ON' if new_val else 'OFF'})")
        print("    Nagle's algorithm: DISABLED (packets sent immediately)")
        sock.close()
    except Exception as e:
        print(f"    TCP_NODELAY demo failed: {e}")

    print()
    print("    C equivalent:")
    print("    -------------------------------------------------")
    print("    int flag = 1;")
    print("    setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &flag, sizeof(flag));")
    print()

    # --- 6. SO_BUSY_POLL ---
    print("  [6] SO_BUSY_POLL -- Socket-level busy polling")
    print("  " + "-" * 56)

    if IS_LINUX:
        SO_BUSY_POLL = 46  # Linux-specific
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, SO_BUSY_POLL, 50)
            val = sock.getsockopt(socket.SOL_SOCKET, SO_BUSY_POLL)
            print(f"    SO_BUSY_POLL set to: {val} us")
            print("    Kernel will busy-poll for packets instead of sleeping")
            sock.close()
        except OSError as e:
            print(f"    SO_BUSY_POLL: {e}")
            print("    (Requires net.core.busy_poll sysctl to be set)")
    else:
        print("    SO_BUSY_POLL is Linux-specific.")
        print("    On Linux: setsockopt(fd, SOL_SOCKET, SO_BUSY_POLL, 50)")

    print()

    # --- 7. Pre-allocated Memory Pool Example ---
    print("  [7] PRE-ALLOCATED MEMORY POOL -- No malloc on hot path")
    print("  " + "-" * 56)
    print()

    # Demonstrate a simple pre-allocated pool in Python
    pool_size = 1024
    element_size = 64
    pool = bytearray(pool_size * element_size)
    free_list = list(range(pool_size))

    # Simulate allocation/deallocation
    allocated = []
    alloc_start = time.perf_counter_ns()
    for _ in range(pool_size):
        idx = free_list.pop()
        allocated.append(idx)
    alloc_time = time.perf_counter_ns() - alloc_start

    free_start = time.perf_counter_ns()
    for idx in allocated:
        free_list.append(idx)
    free_time = time.perf_counter_ns() - free_start

    print(f"    Pool: {pool_size} x {element_size}B = {pool_size * element_size // 1024}KB")
    print(f"    Allocate {pool_size} elements: {alloc_time:,} ns "
          f"({alloc_time / pool_size:.0f} ns/alloc)")
    print(f"    Free {pool_size} elements:     {free_time:,} ns "
          f"({free_time / pool_size:.0f} ns/free)")
    print("    vs malloc/free: ~100-500 ns/call with fragmentation risk")
    print()

    print("    C equivalent (lock-free pool):")
    print("    -------------------------------------------------")
    print("    struct Pool {")
    print("        char memory[POOL_SIZE * ELEM_SIZE];")
    print("        int free_stack[POOL_SIZE];")
    print("        atomic_int top;")
    print("    };")
    print("    void* pool_alloc(Pool* p) {")
    print("        int idx = atomic_fetch_sub(&p->top, 1) - 1;")
    print("        return &p->memory[p->free_stack[idx] * ELEM_SIZE];")
    print("    }")
    print()

    # --- Summary ---
    print("  [APPLICATION STARTUP SEQUENCE]")
    print("  " + "=" * 56)
    print("    1. mlockall(MCL_CURRENT | MCL_FUTURE)")
    print("    2. Allocate memory pools (huge pages, pre-fault)")
    print("    3. Set CPU affinity to isolated core")
    print("    4. Set SCHED_FIFO priority 99")
    print("    5. Set TCP_NODELAY on all sockets")
    print("    6. Set SO_BUSY_POLL on receive sockets")
    print("    7. Warm caches (run hot path with dummy data)")
    print("    8. Begin trading")
    print()


# ===========================================================================
# KEY TAKEAWAYS
# ===========================================================================

def print_takeaways():
    """Print key takeaways for interview preparation."""
    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. TUNE BOTTOM-UP: BIOS -> Boot Params -> Sysctl -> NIC -> App.
       Each layer matters. Missing any one can undo the others.

    2. THE BIG THREE BOOT PARAMS: isolcpus + nohz_full + rcu_nocbs
       on trading cores. This eliminates scheduler interference,
       timer ticks (~1000/sec), and RCU callback processing.

    3. idle=poll IS WORTH THE POWER COST: Zero wakeup latency vs
       1-200us C-state wakeup. Power cost is trivial compared to
       the value of consistent sub-microsecond latency.

    4. DISABLE HYPERTHREADING: Noisy neighbor on sibling logical
       core causes cache evictions and execution unit contention.
       HFT optimizes for worst-case latency, not throughput.

    5. APPLICATION STARTUP ORDER MATTERS: mlockall FIRST, then
       allocate (huge pages), pre-fault, set affinity, set SCHED_FIFO,
       configure sockets, warm caches, THEN begin trading.

    6. NIC TUNING IS CRITICAL: rx-usecs=0 eliminates coalescing
       delay. Disable GRO/GSO/TSO/LRO for latency. Pin IRQs.
       Ultimate: kernel bypass (DPDK, Solarflare ef_vi).

    7. ZERO ALLOCATIONS ON HOT PATH: Pre-allocate everything at
       startup. malloc/free can take microseconds with contention
       and cause page faults. Use memory pools.

    8. TRANSPARENT HUGE PAGES ARE THE ENEMY: THP causes compaction
       stalls (multi-millisecond). Use explicit huge pages
       (MAP_HUGETLB) instead. Disable THP in BOTH boot params
       AND sysfs (belt and suspenders).

    9. MEMORY LOCKING: mlockall(MCL_CURRENT | MCL_FUTURE) prevents
       page faults during trading. A single major page fault costs
       ~1-10ms -- catastrophic for HFT.

   10. INTERVIEW TIP: When asked "how would you tune a server for
       low-latency trading," walk through ALL five layers: BIOS,
       boot params, sysctl, NIC, application. Mention specific
       values (isolcpus=2-7, swappiness=0, rx-usecs=0). This shows
       you have DONE it, not just read about it.
""")


# ===========================================================================
# MAIN
# ===========================================================================

def main():
    print()
    print("*" * 70)
    print("*  DAY 68: SYSTEM TUNING CHECKLIST                                  *")
    print("*  The Complete HFT Server Tuning Playbook                          *")
    print("*" * 70)
    print()

    # Demo 1: Full system audit
    demo_1_system_audit()

    print("=" * 60)
    print()

    # Demo 2: Checklist with current vs recommended
    demo_2_tuning_checklist()

    print("=" * 60)
    print()

    # Demo 3: Generate tuning script
    demo_3_generate_tuning_script()

    print("=" * 60)
    print()

    # Demo 4: NIC audit
    demo_4_nic_audit()

    print("=" * 60)
    print()

    # Demo 5: Application-level optimizations
    demo_5_application_checklist()

    # Key takeaways
    print_takeaways()


if __name__ == "__main__":
    main()


# =============================================================================
# FURTHER READING
# =============================================================================
# - Erik Rigtorp, "Low Latency Tuning Guide" — an end-to-end HFT checklist:
#   C-states, isolcpus/nohz_full, IRQ steering, mlockall, and NIC tuning.
#   https://rigtorp.se/low-latency-guide/
# - Kernel docs, "Scaling in the Linux Networking Stack" — RSS/RPS/RFS/XPS,
#   the packet-steering layer this checklist configures.
#   https://docs.kernel.org/networking/scaling.html
# - Kernel boot parameters reference — the exact isolcpus / nohz_full /
#   rcu_nocbs / idle=poll / intel_idle.max_cstate knobs in the checklist.
#   https://docs.kernel.org/admin-guide/kernel-parameters.html
# =============================================================================
