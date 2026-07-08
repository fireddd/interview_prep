"""
Day 62: CPU Pinning & Isolation
================================

Topics Covered:
    - Why CPU affinity matters for latency-critical systems
    - Cache warming and migration overhead
    - isolcpus kernel parameter: reserving cores from the general scheduler
    - cpuset cgroups: hierarchical CPU isolation
    - taskset command and sched_setaffinity() syscall
    - nohz_full: tick-less operation on isolated cores
    - rcu_nocbs: offloading RCU callbacks from latency-sensitive cores
    - IRQ affinity: steering interrupts away from trading cores

=============================================================================
SECTION 1: WHY CPU AFFINITY MATTERS
=============================================================================

In a standard Linux system, the scheduler (CFS) is free to migrate any
thread to any available CPU core at any time. This is great for throughput
and fairness, but terrible for latency:

    WITHOUT CPU PINNING (default scheduler behavior):
    =================================================

    Time T=0          Time T=1          Time T=2
    +------+------+   +------+------+   +------+------+
    | CPU0 | CPU1 |   | CPU0 | CPU1 |   | CPU0 | CPU1 |
    +------+------+   +------+------+   +------+------+
    | ThdA |      |   |      | ThdA |   | ThdA |      |
    +------+------+   +------+------+   +------+------+
      ^                 ^                 ^
      L1/L2 warm        COLD! Cache       COLD again!
      for ThdA          miss storm        Another migration

    Each migration means:
      1. L1 cache (32-64 KB): COMPLETELY COLD -- every access is a miss
      2. L2 cache (256 KB - 1 MB): COMPLETELY COLD
      3. L3 shared, but access latency varies by core distance
      4. TLB (translation lookaside buffer): FLUSHED -- page walks needed
      5. Branch predictor state: LOST -- mispredictions spike

    Cost of a single core migration:
      - L1 cache refill: 10-50 us of elevated latency
      - TLB refill: additional 1-10 us
      - Branch predictor retraining: 1-5 us
      - Total: 10-100 us of jitter -- UNACCEPTABLE in HFT


    WITH CPU PINNING (sched_setaffinity):
    ======================================

    Time T=0          Time T=1          Time T=2
    +------+------+   +------+------+   +------+------+
    | CPU0 | CPU1 |   | CPU0 | CPU1 |   | CPU0 | CPU1 |
    +------+------+   +------+------+   +------+------+
    | ThdA |      |   | ThdA |      |   | ThdA |      |
    +------+------+   +------+------+   +------+------+
      ^                 ^                 ^
      L1/L2 warm        STILL WARM!       STILL WARM!
                        No migration      Deterministic latency

    Benefits:
      1. Cache stays warm: L1/L2 hit rates stay high (>99%)
      2. No migration overhead: zero unexpected cache misses
      3. Deterministic latency: jitter drops from microseconds to nanoseconds
      4. NUMA locality: thread always accesses its local memory controller


=============================================================================
SECTION 2: ISOLCPUS -- RESERVE CORES FROM THE SCHEDULER
=============================================================================

isolcpus is a Linux kernel boot parameter that removes specified CPUs
from the general scheduler's pool. Only threads explicitly pinned to
these CPUs will run on them.

    Kernel command line: isolcpus=2,3,4,5

    +--------+--------+--------+--------+--------+--------+
    | CPU 0  | CPU 1  | CPU 2  | CPU 3  | CPU 4  | CPU 5  |
    +--------+--------+--------+--------+--------+--------+
    | GENERAL POOL    | ISOLATED -- scheduler will NOT     |
    | (all processes  |   place any process here unless    |
    |  run here)      |   explicitly pinned via taskset    |
    |                 |   or sched_setaffinity()           |
    +-----------------+------------------------------------+
      ^                 ^
      OS daemons,       ONLY your trading threads:
      interrupts,         - Market data parser
      logging,            - Strategy engine
      monitoring          - Order entry

    How to set it:
      1. Edit /etc/default/grub:
         GRUB_CMDLINE_LINUX="isolcpus=2,3,4,5"
      2. Run: update-grub && reboot
      3. Verify: cat /sys/devices/system/cpu/isolated

    Key point: isolcpus removes cores from CFS scheduling. No kernel
    thread, cron job, or random daemon will ever land on these cores.
    This is the FIRST step in HFT core isolation.


=============================================================================
SECTION 3: CPUSET CGROUPS -- HIERARCHICAL CPU ISOLATION
=============================================================================

cpuset is a cgroup controller that provides finer-grained CPU isolation
than isolcpus. You can create hierarchical groups of processes with
specific CPU and memory node assignments.

    /sys/fs/cgroup/cpuset/
    +-- system/               <-- General workloads
    |   +-- cpuset.cpus = 0-1
    |   +-- cpuset.mems = 0
    |   +-- tasks = [systemd, sshd, cron, ...]
    |
    +-- trading/              <-- Latency-critical
        +-- cpuset.cpus = 2-5
        +-- cpuset.mems = 0
        +-- market_data/
        |   +-- cpuset.cpus = 2
        |   +-- tasks = [md_parser]
        |
        +-- strategy/
        |   +-- cpuset.cpus = 3
        |   +-- tasks = [strategy_engine]
        |
        +-- order_entry/
            +-- cpuset.cpus = 4
            +-- tasks = [oe_thread]

    Advantages over isolcpus:
      - Dynamic: can change assignments without rebooting
      - Hierarchical: nest groups for organizational structure
      - Memory nodes: also controls NUMA memory placement
      - Per-group: different applications get different CPU sets

    Disadvantage: more complex to set up, and does NOT prevent kernel
    threads from landing on the CPUs (isolcpus is still needed for
    truly exclusive access).

    NOTE -- cgroups v1 vs v2: the tree above shows the LEGACY v1 layout
    (dedicated /sys/fs/cgroup/cpuset/ hierarchy, a `tasks` file). Modern
    distros (2020+) default to the v2 UNIFIED hierarchy -- expect questions
    on it. v2 equivalents:

        # enable the cpuset controller for children
        echo "+cpuset" > /sys/fs/cgroup/cgroup.subtree_control
        mkdir /sys/fs/cgroup/trading
        echo 2-5 > /sys/fs/cgroup/trading/cpuset.cpus
        echo 0   > /sys/fs/cgroup/trading/cpuset.mems
        # make it an EXCLUSIVE partition (v2's answer to isolcpus)
        echo root > /sys/fs/cgroup/trading/cpuset.cpus.partition
        # move a process in (v2 uses cgroup.procs, not `tasks`)
        echo $PID > /sys/fs/cgroup/trading/cgroup.procs

    `cpuset.cpus.partition=root` gives exclusive CPUs dynamically, and is
    increasingly preferred over the static boot-time `isolcpus=` (which is
    effectively deprecated in favour of cpuset partitions + nohz_full).


=============================================================================
SECTION 4: TASKSET AND SCHED_SETAFFINITY()
=============================================================================

    taskset -- command-line tool to set/get CPU affinity:

      # Pin process to CPU 2:
      taskset -c 2 ./my_trading_app

      # Pin existing PID to CPUs 2-3:
      taskset -cp 2,3 <pid>

      # Show current affinity:
      taskset -cp <pid>

    sched_setaffinity() -- the underlying syscall:

      #include <sched.h>
      int sched_setaffinity(pid_t pid, size_t cpusetsize,
                            const cpu_set_t *mask);

    Python exposes this via os.sched_setaffinity() (Linux only):

      import os
      # Pin current process to CPU 2
      os.sched_setaffinity(0, {2})

      # Get current affinity
      cpus = os.sched_getaffinity(0)  # returns set of CPU IDs

    macOS limitation: macOS does not expose sched_setaffinity(). It has
    thread_policy_set() with THREAD_AFFINITY_POLICY, but this is only
    a HINT to the scheduler -- not a hard pin. For true CPU isolation,
    HFT firms use Linux.


=============================================================================
SECTION 5: NOHZ_FULL -- TICK-LESS OPERATION
=============================================================================

By default, the Linux kernel sends a timer interrupt (the "tick") to
every CPU at HZ frequency (typically 250 or 1000 times per second).
Each tick causes:
    - Scheduler accounting (update vruntime, check preemption)
    - Timer expiry checks
    - RCU processing
    - Jiffies update

For a latency-critical thread running alone on a core, these ticks
are pure overhead -- 1-5 us of jitter every 1-4 ms.

    nohz_full kernel parameter disables ticks on specified CPUs
    when only one runnable task is present:

    Kernel command line: nohz_full=2,3,4,5

    NORMAL CPU (ticks every 1ms at HZ=1000):
    =========================================
    Time -->
    |--tick--|--tick--|--tick--|--tick--|--tick--|
    | work   | work   | work   | work   | work  |
    ^        ^        ^        ^        ^
    1-5us    1-5us    1-5us    1-5us    1-5us
    jitter   jitter   jitter   jitter   jitter

    NOHZ_FULL CPU (tick disabled, one task running):
    =================================================
    Time -->
    |------- uninterrupted work ----------------------|
    No ticks, no jitter, no scheduler overhead
    The thread runs with ZERO kernel interference

    Requirements for nohz_full:
      1. Only ONE runnable task on the CPU (if two tasks, ticks resume)
      2. RCU callbacks offloaded (see rcu_nocbs below)
      3. No timers pending on that CPU

INTERVIEW: Q: What is nohz_full and why do HFT systems use it?
           A: nohz_full is a Linux kernel parameter that disables the
              periodic timer tick on specified CPUs when only one task
              is runnable. Normally, the kernel interrupts every CPU
              250-1000 times per second for scheduler bookkeeping. Each
              tick costs 1-5 microseconds of jitter. For an HFT trading
              thread that needs sub-microsecond determinism, these ticks
              are unacceptable noise. With nohz_full, the isolated core
              runs tick-free -- the thread gets uninterrupted CPU time
              with no kernel interference. Combined with isolcpus (to
              keep other tasks off the core) and rcu_nocbs (to offload
              RCU work), this creates a near-bare-metal execution
              environment.


=============================================================================
SECTION 6: RCU_NOCBS -- OFFLOAD RCU CALLBACKS
=============================================================================

RCU (Read-Copy-Update) is a kernel synchronization mechanism used
extensively in the networking stack, VFS, and scheduler. RCU callbacks
(deferred work after a grace period) normally run on the CPU that
registered them, in softirq context.

On an isolated core, RCU callbacks cause unwanted jitter:

    Kernel command line: rcu_nocbs=2,3,4,5

    Without rcu_nocbs:          With rcu_nocbs:
    =================          ================
    CPU 2 (isolated)            CPU 2 (isolated)
    +--trading work---+         +--trading work--------+
    |    |            |         |                      |
    |    +-> RCU cb   |         | (no RCU callbacks)   |
    |    |  (jitter!) |         |                      |
    |    |            |         | Callbacks offloaded   |
    +--trading work---+         | to CPU 0 (housekeep) |
                                +----------------------+

    rcu_nocbs=2,3,4,5 tells the kernel to run RCU callbacks for
    CPUs 2-5 on dedicated rcuo kernel threads, which are pinned
    to the housekeeping CPUs (0-1). The isolated cores never
    execute RCU callback work.


=============================================================================
SECTION 7: IRQ AFFINITY -- STEERING INTERRUPTS
=============================================================================

Hardware interrupts (network packets arriving, disk I/O completion,
timer events) are delivered to CPUs. By default, the irqbalance
daemon distributes interrupts across all CPUs for throughput.

For HFT: you MUST steer ALL interrupts away from isolated cores,
EXCEPT the NIC interrupt for the trading network (which should go
to a dedicated core).

    /proc/irq/<N>/smp_affinity       -- bitmask of CPUs
    /proc/irq/<N>/smp_affinity_list  -- CPU list (human-readable)

    Example: 8-core system, isolate cores 2-5

    IRQ Routing:
    +---------+-------------+------------------+
    | IRQ     | Device      | smp_affinity     |
    +---------+-------------+------------------+
    | 0       | timer       | 03 (CPUs 0,1)    |
    | 24      | eth0 (mgmt) | 03 (CPUs 0,1)    |
    | 25      | eth1 (mktd) | 04 (CPU 2 only)  |
    | 26      | nvme0       | 03 (CPUs 0,1)    |
    | 27      | USB         | 03 (CPUs 0,1)    |
    +---------+-------------+------------------+

    # Steer IRQ 26 (nvme) away from trading cores:
    echo 03 > /proc/irq/26/smp_affinity

    # Pin market data NIC interrupt to dedicated core:
    echo 04 > /proc/irq/25/smp_affinity

    Also: disable irqbalance service, it fights manual pinning:
      systemctl stop irqbalance
      systemctl disable irqbalance


=============================================================================
SECTION 8: INTERVIEW QUESTIONS
=============================================================================

INTERVIEW: Q: How do you isolate a CPU core for a latency-critical thread?
           A: Full isolation requires multiple layers:
              1) isolcpus=N boot parameter to remove cores from CFS
              2) nohz_full=N to disable timer ticks on those cores
              3) rcu_nocbs=N to offload RCU callbacks
              4) IRQ affinity: steer all interrupts to housekeeping cores
              5) sched_setaffinity() or taskset to pin your thread
              6) Set SCHED_FIFO with high priority (sched_setscheduler)
              7) Disable irqbalance service
              8) Optional: cpuset cgroups for dynamic management
              The result is a core that runs ONLY your thread with
              near-zero kernel interference.

INTERVIEW: Q: What happens if you don't pin your trading thread to a core?
           A: Without pinning, the scheduler may migrate your thread
              between cores at any time. Each migration flushes L1/L2
              caches (32KB-1MB of hot data gone), invalidates TLB
              entries, and resets branch predictor state. This causes
              a "cache cold start" costing 10-100 microseconds of
              elevated latency. In HFT, where the entire trade decision
              needs to happen in 1-10 microseconds, a single migration
              can mean the difference between capturing and missing a
              trading opportunity. Every HFT firm pins threads -- it is
              the single most impactful latency optimization.

INTERVIEW: Q: Explain the difference between isolcpus and cpuset.
           A: isolcpus is a boot-time kernel parameter that permanently
              removes CPUs from the CFS scheduler's domain. No process
              will be scheduled on an isolated CPU unless explicitly
              pinned via sched_setaffinity/taskset. It is simple but
              static -- changing it requires a reboot.
              cpuset is a cgroup controller that dynamically assigns
              processes to CPU sets. You can create, modify, and destroy
              cpusets at runtime without rebooting. However, cpuset alone
              does NOT prevent kernel threads from running on those CPUs.
              In practice, HFT firms use BOTH: isolcpus for hard
              isolation from kernel activity, and cpuset for organizing
              trading processes into groups.

INTERVIEW: Q: What is nohz_full and why do HFT systems use it?
           A: (See SECTION 5 above for the detailed answer.)

=============================================================================
"""

import os
import sys
import time
import platform
import struct
import subprocess
import ctypes
import multiprocessing
import statistics

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo demonstrates CPU pinning concepts using Python's os module.
# In production C/C++, you would use the sched_setaffinity syscall,
# pthread_setaffinity_np, and isolcpus kernel parameters instead.
# The GIL serializes threads, masking real concurrency bugs.
# See the C/C++ pseudocode section at the end for the real implementation.
# ============================================================================


# =============================================================================
# DEMO 1: CPU Topology Detection
# =============================================================================
def demo_1_cpu_topology():
    """
    Detect and display the CPU topology of the current system.
    Uses os.sched_getaffinity (Linux), sysctl (macOS), or /proc/cpuinfo
    to determine core count, online CPUs, and socket information.
    """
    print("=" * 60)
    print("DEMO 1: CPU TOPOLOGY DETECTION")
    print("=" * 60)

    system = platform.system()
    print(f"\n  Platform: {system}")
    print(f"  Architecture: {platform.machine()}")
    print(f"  Processor: {platform.processor() or 'N/A'}")

    # --- Logical CPU count ---
    logical_cpus = multiprocessing.cpu_count()
    print(f"  Logical CPUs (multiprocessing.cpu_count()): {logical_cpus}")

    # --- Available CPUs (affinity mask) ---
    if hasattr(os, 'sched_getaffinity'):
        # Linux: returns the set of CPUs the process is allowed to run on
        affinity = os.sched_getaffinity(0)
        print(f"  Available CPUs (os.sched_getaffinity): {sorted(affinity)}")
        print(f"  Affinity count: {len(affinity)}")

        # Check for isolated CPUs (difference between logical and available)
        all_cpus = set(range(logical_cpus))
        isolated = all_cpus - affinity
        if isolated:
            print(f"  Isolated CPUs (not in affinity): {sorted(isolated)}")
            print(f"  [!] These cores may have isolcpus set")
        else:
            print(f"  No isolated CPUs detected (all {logical_cpus} available)")
    else:
        print(f"  os.sched_getaffinity: not available on {system}")
        print(f"  (macOS does not expose CPU affinity to userspace)")

    # --- Linux-specific: parse /proc/cpuinfo for topology ---
    if system == "Linux":
        try:
            with open("/proc/cpuinfo", "r") as f:
                cpuinfo = f.read()

            # Extract unique physical IDs (sockets) and core IDs
            physical_ids = set()
            core_ids = set()
            processors = []
            current = {}

            for line in cpuinfo.split("\n"):
                if line.startswith("processor"):
                    if current:
                        processors.append(current)
                    current = {"processor": line.split(":")[1].strip()}
                elif line.startswith("physical id"):
                    val = line.split(":")[1].strip()
                    current["physical_id"] = val
                    physical_ids.add(val)
                elif line.startswith("core id"):
                    val = line.split(":")[1].strip()
                    current["core_id"] = val
                    core_ids.add(val)
                elif line.startswith("cpu MHz"):
                    current["mhz"] = line.split(":")[1].strip()
                elif line.startswith("cache size"):
                    current["cache"] = line.split(":")[1].strip()
            if current:
                processors.append(current)

            print(f"\n  /proc/cpuinfo topology:")
            print(f"    Physical sockets: {len(physical_ids)}")
            print(f"    Unique core IDs: {len(core_ids)}")
            print(f"    Logical processors: {len(processors)}")
            if len(processors) > len(core_ids) and len(core_ids) > 0:
                print(f"    Hyperthreading: YES "
                      f"({len(processors)//len(core_ids)}x SMT)")
            if processors and "mhz" in processors[0]:
                print(f"    CPU MHz: {processors[0]['mhz']}")
            if processors and "cache" in processors[0]:
                print(f"    Cache size: {processors[0]['cache']}")

            # Check for isolated CPUs from kernel cmdline
            try:
                with open("/proc/cmdline", "r") as f:
                    cmdline = f.read().strip()
                if "isolcpus" in cmdline:
                    for param in cmdline.split():
                        if param.startswith("isolcpus="):
                            print(f"\n  Kernel isolcpus parameter: {param}")
                else:
                    print(f"\n  No isolcpus in kernel command line")
            except (FileNotFoundError, PermissionError):
                pass

        except FileNotFoundError:
            print("  /proc/cpuinfo not found")

    # --- macOS-specific: use sysctl ---
    elif system == "Darwin":
        sysctl_keys = [
            ("hw.physicalcpu", "Physical cores"),
            ("hw.logicalcpu", "Logical cores (with HT)"),
            ("hw.packages", "CPU packages (sockets)"),
            ("hw.l1dcachesize", "L1 data cache (bytes)"),
            ("hw.l2cachesize", "L2 cache (bytes)"),
            ("hw.l3cachesize", "L3 cache (bytes)"),
            ("hw.cachelinesize", "Cache line size (bytes)"),
        ]
        print(f"\n  macOS sysctl topology:")
        for key, label in sysctl_keys:
            try:
                result = subprocess.run(
                    ["sysctl", "-n", key],
                    capture_output=True, text=True, timeout=5
                )
                if result.returncode == 0:
                    val = result.stdout.strip()
                    if "cache" in key and val.isdigit():
                        val_int = int(val)
                        if val_int >= 1024:
                            val = f"{val_int} ({val_int // 1024} KB)"
                    print(f"    {label}: {val}")
            except (subprocess.SubprocessError, FileNotFoundError):
                pass

    # --- Display as ASCII topology diagram ---
    phys_cores = logical_cpus
    if system == "Darwin":
        try:
            result = subprocess.run(
                ["sysctl", "-n", "hw.physicalcpu"],
                capture_output=True, text=True, timeout=5
            )
            if result.returncode == 0:
                phys_cores = int(result.stdout.strip())
        except (subprocess.SubprocessError, FileNotFoundError, ValueError):
            phys_cores = logical_cpus // 2  # assume HT

    has_ht = logical_cpus > phys_cores

    print(f"\n  CPU Topology Diagram:")
    print(f"  +{'='*50}+")
    if has_ht:
        print(f"  | Physical cores: {phys_cores}, "
              f"Logical: {logical_cpus} (Hyperthreading ON) |"
              if len(f"Physical cores: {phys_cores}, "
                     f"Logical: {logical_cpus} (Hyperthreading ON)") <= 48
              else f"  | Phys: {phys_cores}, "
                   f"Logical: {logical_cpus} (HT ON)"
                   f"{' '*(47 - len(f'Phys: {phys_cores}, Logical: {logical_cpus} (HT ON)'))}|")
    else:
        label = f"Physical = Logical: {logical_cpus} cores (no HT)"
        print(f"  | {label}{' '*(48 - len(label))}|")
    print(f"  +{'='*50}+")

    # Show first few cores
    cores_to_show = min(phys_cores, 8)
    for i in range(cores_to_show):
        if has_ht:
            print(f"  | Core {i}: [CPU {i*2}] [CPU {i*2+1}]"
                  f"{' '*(33 - len(f'Core {i}: [CPU {i*2}] [CPU {i*2+1}]'))}|")
        else:
            print(f"  | Core {i}: [CPU {i}]"
                  f"{' '*(42 - len(f'Core {i}: [CPU {i}]'))}|")
    if phys_cores > 8:
        print(f"  | ... ({phys_cores - 8} more cores)"
              f"{' '*(37 - len(f'... ({phys_cores - 8} more cores)'))}|")
    print(f"  +{'='*50}+")
    print()


# =============================================================================
# DEMO 2: CPU Affinity Get/Set
# =============================================================================
def demo_2_affinity_get_set():
    """
    Demonstrate getting and setting CPU affinity.
    On Linux: uses os.sched_getaffinity() and os.sched_setaffinity().
    On macOS: explains the limitation and shows equivalent commands.
    """
    print("=" * 60)
    print("DEMO 2: CPU AFFINITY GET/SET")
    print("=" * 60)

    system = platform.system()
    pid = os.getpid()
    print(f"\n  Current PID: {pid}")
    print(f"  Platform: {system}")

    if hasattr(os, 'sched_getaffinity') and hasattr(os, 'sched_setaffinity'):
        # --- Linux path: full affinity control ---
        original_affinity = os.sched_getaffinity(0)
        print(f"\n  Original CPU affinity: {sorted(original_affinity)}")
        print(f"  Number of available CPUs: {len(original_affinity)}")

        if len(original_affinity) >= 2:
            # Pick first available CPU to pin to
            target_cpu = min(original_affinity)
            print(f"\n  Pinning to single CPU: {target_cpu}")
            print(f"    os.sched_setaffinity(0, {{{target_cpu}}})")

            os.sched_setaffinity(0, {target_cpu})
            new_affinity = os.sched_getaffinity(0)
            print(f"    New affinity: {sorted(new_affinity)}")
            assert new_affinity == {target_cpu}, "Affinity set failed!"
            print(f"    [OK] Process is now pinned to CPU {target_cpu}")

            # Pin to two CPUs
            cpus = sorted(original_affinity)
            target_pair = {cpus[0], cpus[1]}
            print(f"\n  Pinning to two CPUs: {sorted(target_pair)}")
            print(f"    os.sched_setaffinity(0, {target_pair})")

            os.sched_setaffinity(0, target_pair)
            new_affinity = os.sched_getaffinity(0)
            print(f"    New affinity: {sorted(new_affinity)}")
            assert new_affinity == target_pair, "Affinity set failed!"
            print(f"    [OK] Process pinned to CPUs {sorted(target_pair)}")

            # Restore original affinity
            os.sched_setaffinity(0, original_affinity)
            restored = os.sched_getaffinity(0)
            print(f"\n  Restored original affinity: {sorted(restored)}")
            assert restored == original_affinity, "Restore failed!"
            print(f"  [OK] Affinity restored successfully")
        else:
            print(f"\n  Only 1 CPU available -- cannot demonstrate pinning")

        # Show the underlying syscall numbers
        print(f"\n  Underlying syscall (Linux):")
        print(f"    sched_setaffinity(pid=0, cpusetsize, mask)")
        print(f"    sched_getaffinity(pid=0, cpusetsize, mask)")
        print(f"    pid=0 means 'current process'")

    else:
        # --- macOS path: explain limitations ---
        print(f"\n  macOS CPU Affinity Limitations:")
        print(f"  ================================")
        print(f"  macOS does NOT support sched_setaffinity().")
        print(f"  os.sched_getaffinity and os.sched_setaffinity are")
        print(f"  NOT available in Python on macOS.")
        print()
        print(f"  macOS provides thread_policy_set() with")
        print(f"  THREAD_AFFINITY_POLICY, but this is only an")
        print(f"  AFFINITY TAG -- it tells the scheduler to keep")
        print(f"  threads with the same tag on the same core, but")
        print(f"  it does NOT guarantee a specific core assignment.")
        print()
        print(f"  For HFT production systems, Linux is used because")
        print(f"  it provides:")
        print(f"    - sched_setaffinity(): hard CPU pinning")
        print(f"    - isolcpus: core reservation at boot")
        print(f"    - cpuset cgroups: dynamic isolation")
        print(f"    - nohz_full: tick elimination")
        print()
        print(f"  Equivalent Linux commands:")
        print(f"    taskset -c 2 ./my_app        # pin to CPU 2")
        print(f"    taskset -cp 2,3 <pid>        # pin running process")
        print(f"    taskset -cp <pid>            # query affinity")

        # Show what we CAN detect on macOS
        try:
            result = subprocess.run(
                ["sysctl", "-n", "hw.logicalcpu"],
                capture_output=True, text=True, timeout=5
            )
            if result.returncode == 0:
                ncpu = int(result.stdout.strip())
                print(f"\n  Detected {ncpu} logical CPUs on this Mac")
                print(f"  All {ncpu} are available (no isolation on macOS)")
        except (subprocess.SubprocessError, FileNotFoundError, ValueError):
            pass

    print()


# =============================================================================
# DEMO 3: Measure CPU Migration Impact
# =============================================================================
def demo_3_measure_migration():
    """
    Measure the latency impact of CPU migration vs pinned execution.
    Runs a tight loop and measures iteration-to-iteration timing jitter.
    On Linux: compares pinned (single CPU) vs unpinned (all CPUs).
    On macOS: shows jitter measurement technique (cannot pin).
    """
    print("=" * 60)
    print("DEMO 3: MEASURING CPU MIGRATION IMPACT")
    print("=" * 60)

    iterations = 10000
    can_pin = hasattr(os, 'sched_setaffinity')

    def measure_jitter(label, iterations_count):
        """
        Run a tight timing loop and collect per-iteration deltas.
        Returns list of delta times in nanoseconds.
        """
        deltas = []
        # Warm up
        for _ in range(1000):
            time.perf_counter_ns()

        prev = time.perf_counter_ns()
        for _ in range(iterations_count):
            # Do a small fixed amount of work (not just timing overhead)
            total = 0
            for j in range(50):
                total += j * j
            now = time.perf_counter_ns()
            deltas.append(now - prev)
            prev = now

        return deltas

    def report_stats(label, deltas_ns):
        """Print statistics for a timing run."""
        deltas_us = [d / 1000.0 for d in deltas_ns]
        mean = statistics.mean(deltas_us)
        median = statistics.median(deltas_us)
        stdev = statistics.stdev(deltas_us) if len(deltas_us) > 1 else 0
        p99 = sorted(deltas_us)[int(len(deltas_us) * 0.99)]
        p999 = sorted(deltas_us)[int(len(deltas_us) * 0.999)]
        max_val = max(deltas_us)
        min_val = min(deltas_us)

        print(f"\n  {label}:")
        print(f"    {'Metric':<20} {'Value (us)':>12}")
        print(f"    {'-'*34}")
        print(f"    {'Mean':<20} {mean:>12.2f}")
        print(f"    {'Median':<20} {median:>12.2f}")
        print(f"    {'Std Dev':<20} {stdev:>12.2f}")
        print(f"    {'Min':<20} {min_val:>12.2f}")
        print(f"    {'P99':<20} {p99:>12.2f}")
        print(f"    {'P99.9':<20} {p999:>12.2f}")
        print(f"    {'Max':<20} {max_val:>12.2f}")

        # Count outliers (> 2x median)
        outliers = sum(1 for d in deltas_us if d > 2 * median)
        print(f"    {'Outliers (>2x med)':<20} {outliers:>12} "
              f"({outliers/len(deltas_us)*100:.2f}%)")

        return {
            "mean": mean, "median": median, "stdev": stdev,
            "p99": p99, "p999": p999, "max": max_val, "outliers": outliers
        }

    print(f"\n  Measuring iteration-to-iteration jitter over {iterations} "
          f"iterations")
    print(f"  Each iteration: 50 multiply-accumulate operations + timestamp")

    if can_pin:
        # --- Linux: compare pinned vs unpinned ---
        original_affinity = os.sched_getaffinity(0)

        # Test 1: All CPUs available (migration possible)
        os.sched_setaffinity(0, original_affinity)
        print(f"\n  Running UNPINNED (affinity: all {len(original_affinity)} CPUs)...")
        unpinned_deltas = measure_jitter("UNPINNED", iterations)
        unpinned_stats = report_stats("UNPINNED (all CPUs)", unpinned_deltas)

        # Test 2: Pinned to single CPU
        target_cpu = min(original_affinity)
        os.sched_setaffinity(0, {target_cpu})
        print(f"\n  Running PINNED (affinity: CPU {target_cpu} only)...")
        pinned_deltas = measure_jitter("PINNED", iterations)
        pinned_stats = report_stats(f"PINNED (CPU {target_cpu})", pinned_deltas)

        # Restore
        os.sched_setaffinity(0, original_affinity)

        # Compare
        print(f"\n  Comparison:")
        print(f"    {'Metric':<20} {'Unpinned':>12} {'Pinned':>12} {'Ratio':>8}")
        print(f"    {'-'*54}")
        for metric in ["stdev", "p99", "p999", "max"]:
            u = unpinned_stats[metric]
            p = pinned_stats[metric]
            ratio = u / p if p > 0 else float('inf')
            unit = "us"
            if metric == "outliers":
                unit = ""
            print(f"    {metric:<20} {u:>11.2f}{unit} {p:>11.2f}{unit} "
                  f"{ratio:>7.1f}x")

        print(f"\n  [INSIGHT] Lower stdev and tail latencies when pinned.")
        print(f"  In HFT, the P99.9 and max matter most -- a single outlier")
        print(f"  during a market event can cost millions.")

    else:
        # --- macOS: measure jitter (cannot pin) ---
        print(f"\n  macOS: Cannot set CPU affinity, measuring baseline jitter...")
        print(f"  (On Linux, you would see a clear difference pinned vs unpinned)")
        deltas = measure_jitter("BASELINE", iterations)
        report_stats("BASELINE (macOS, no pinning available)", deltas)

        print(f"\n  [NOTE] On macOS, the scheduler may still migrate this process.")
        print(f"  On Linux with isolcpus + sched_setaffinity, the pinned P99.9")
        print(f"  would typically be 2-10x better than unpinned.")
        print(f"  This is why HFT production runs on Linux, not macOS.")

    print()


# =============================================================================
# DEMO 4: IRQ Affinity Inspection
# =============================================================================
def demo_4_irq_affinity():
    """
    Read and display IRQ affinity settings from /proc/irq/ (Linux).
    On macOS: explain the concept and show equivalent information.
    """
    print("=" * 60)
    print("DEMO 4: IRQ AFFINITY")
    print("=" * 60)

    system = platform.system()

    if system == "Linux":
        # --- Linux: read /proc/irq/<N>/smp_affinity_list ---
        print(f"\n  Reading IRQ affinity from /proc/irq/*/smp_affinity_list")
        print()

        irq_base = "/proc/irq"
        irq_data = []

        try:
            for entry in sorted(os.listdir(irq_base)):
                irq_path = os.path.join(irq_base, entry)
                if not os.path.isdir(irq_path) or not entry.isdigit():
                    continue

                irq_num = int(entry)
                affinity_file = os.path.join(irq_path, "smp_affinity_list")
                action_dir = os.path.join(irq_path)

                # Get affinity
                affinity = "?"
                try:
                    with open(affinity_file, "r") as f:
                        affinity = f.read().strip()
                except (PermissionError, FileNotFoundError, OSError):
                    continue

                # Try to get the device name from /proc/interrupts
                device = "unknown"
                try:
                    with open("/proc/interrupts", "r") as f:
                        for line in f:
                            parts = line.split()
                            if parts and parts[0].rstrip(":") == str(irq_num):
                                # Device name is usually the last field
                                device = parts[-1] if len(parts) > 1 else "unknown"
                                break
                except (PermissionError, FileNotFoundError):
                    pass

                irq_data.append({
                    "irq": irq_num,
                    "affinity": affinity,
                    "device": device,
                })

            if irq_data:
                print(f"  {'IRQ':<6} {'Affinity (CPUs)':<20} {'Device':<30}")
                print(f"  {'-'*56}")
                for irq in irq_data[:30]:  # Show first 30
                    print(f"  {irq['irq']:<6} {irq['affinity']:<20} "
                          f"{irq['device']:<30}")
                if len(irq_data) > 30:
                    print(f"  ... ({len(irq_data) - 30} more IRQs)")

                # Analyze: are any IRQs hitting isolated CPUs?
                if hasattr(os, 'sched_getaffinity'):
                    available = os.sched_getaffinity(0)
                    all_cpus = set(range(multiprocessing.cpu_count()))
                    isolated = all_cpus - available
                    if isolated:
                        print(f"\n  [WARNING] Isolated CPUs: {sorted(isolated)}")
                        for irq in irq_data:
                            # Parse affinity list
                            try:
                                aff_cpus = set()
                                for part in irq["affinity"].split(","):
                                    if "-" in part:
                                        lo, hi = part.split("-")
                                        aff_cpus.update(range(int(lo),
                                                              int(hi) + 1))
                                    else:
                                        aff_cpus.add(int(part))
                                overlap = aff_cpus & isolated
                                if overlap:
                                    print(f"  [!] IRQ {irq['irq']} "
                                          f"({irq['device']}) can hit "
                                          f"isolated CPUs: {sorted(overlap)}")
                            except (ValueError, TypeError):
                                pass
            else:
                print(f"  No IRQ affinity data readable (need root?)")

        except (PermissionError, FileNotFoundError) as e:
            print(f"  Cannot read {irq_base}: {e}")
            print(f"  (Requires Linux with /proc filesystem)")

        # Show how to modify
        print(f"\n  To steer IRQ away from trading cores (as root):")
        print(f"    echo 03 > /proc/irq/<N>/smp_affinity   # CPUs 0,1 only")
        print(f"    echo 0-1 > /proc/irq/<N>/smp_affinity_list  # same")

    else:
        # --- macOS: explain concept ---
        print(f"\n  macOS IRQ Affinity:")
        print(f"  ===================")
        print(f"  macOS does not expose /proc/irq or allow user control")
        print(f"  of interrupt routing. The XNU kernel handles IRQ")
        print(f"  distribution internally.")
        print()

        # Show interrupt counts if possible
        try:
            result = subprocess.run(
                ["sysctl", "hw.interrupts"],
                capture_output=True, text=True, timeout=5
            )
            if result.returncode == 0 and result.stdout.strip():
                print(f"  Interrupt info from sysctl:")
                for line in result.stdout.strip().split("\n")[:10]:
                    print(f"    {line}")
        except (subprocess.SubprocessError, FileNotFoundError):
            pass

        print(f"\n  On Linux, IRQ affinity is critical for HFT:")
        print(f"  ============================================")
        print()
        print(f"    1. Disable irqbalance daemon:")
        print(f"       systemctl stop irqbalance")
        print(f"       systemctl disable irqbalance")
        print()
        print(f"    2. Steer ALL interrupts to housekeeping cores (0-1):")
        print(f"       for irq in /proc/irq/*/smp_affinity; do")
        print(f"           echo 03 > $irq 2>/dev/null")
        print(f"       done")
        print()
        print(f"    3. Pin market data NIC to a dedicated core:")
        print(f"       # Find NIC IRQ: grep eth1 /proc/interrupts")
        print(f"       echo 4 > /proc/irq/25/smp_affinity  # CPU 2")
        print()
        print(f"    Why: A single interrupt on a trading core causes")
        print(f"    a context switch (save registers, run ISR, restore).")
        print(f"    This costs 5-20 us -- devastating for HFT latency.")
        print()
        print(f"    Diagram of IRQ steering:")
        print(f"    ========================")
        print(f"    NIC (market data)          NIC (management)")
        print(f"         |                          |")
        print(f"         v                          v")
        print(f"    IRQ 25 --> CPU 2           IRQ 24 --> CPU 0")
        print(f"    (dedicated core)           (housekeeping core)")
        print(f"         |")
        print(f"         v")
        print(f"    Market data parser         All other IRQs")
        print(f"    (pinned to CPU 2)          go to CPU 0-1")

    print()


# =============================================================================
# DEMO 5: HFT Production Isolation Script Generator
# =============================================================================
def demo_5_isolation_script():
    """
    Generate a shell script that would configure a production HFT server
    with isolcpus, nohz_full, rcu_nocbs, IRQ affinity, and thread pinning.
    The script is printed to stdout (not executed) for educational purposes.
    """
    print("=" * 60)
    print("DEMO 5: HFT PRODUCTION ISOLATION SCRIPT")
    print("=" * 60)

    # Detect CPU count for the script
    ncpus = multiprocessing.cpu_count()

    # Define isolation layout
    # Typically: first 2 cores for housekeeping, rest for trading
    if ncpus >= 8:
        housekeeping = "0-1"
        isolated = f"2-{ncpus - 1}"
        md_core = "2"        # market data
        strat_core = "3"     # strategy
        oe_core = "4"        # order entry
        log_core = "5"       # logging
    elif ncpus >= 4:
        housekeeping = "0"
        isolated = f"1-{ncpus - 1}"
        md_core = "1"
        strat_core = "2"
        oe_core = "3"
        log_core = "1"  # share with md if short on cores
    else:
        housekeeping = "0"
        isolated = "1"
        md_core = "1"
        strat_core = "1"
        oe_core = "1"
        log_core = "0"

    script = f'''#!/bin/bash
# =============================================================================
# HFT CPU Isolation Setup Script
# =============================================================================
# Generated for a {ncpus}-CPU system
# Housekeeping cores: {housekeeping}
# Isolated cores: {isolated}
#
# WARNING: This script must be run as root.
# WARNING: Some settings require a reboot (kernel parameters).
# =============================================================================

set -euo pipefail

echo "=== HFT CPU Isolation Setup ==="
echo "Detected CPUs: {ncpus}"
echo "Housekeeping: {housekeeping}"
echo "Isolated: {isolated}"
echo ""

# -----------------------------------------------
# STEP 1: Kernel Boot Parameters (requires reboot)
# -----------------------------------------------
# Add to /etc/default/grub GRUB_CMDLINE_LINUX:
#
#   isolcpus={isolated}        -- Remove cores from CFS scheduler
#   nohz_full={isolated}       -- Disable timer ticks on isolated cores
#   rcu_nocbs={isolated}       -- Offload RCU callbacks to housekeeping
#   rcu_nocb_poll              -- Poll for RCU callbacks (no wakeup IPIs)
#   nosoftlockup               -- Disable soft lockup detector
#   nmi_watchdog=0             -- Disable NMI watchdog (periodic interrupts)
#   processor.max_cstate=0     -- Disable CPU idle states (C-states)
#   intel_idle.max_cstate=0    -- Same for Intel idle driver
#   idle=poll                  -- Busy-poll instead of halt (uses power)
#   transparent_hugepage=never -- Disable THP (causes latency spikes)
#   skew_tick=1                -- Spread timer ticks across CPUs
#
# After editing: update-grub && reboot

GRUB_PARAMS="isolcpus={isolated} nohz_full={isolated} rcu_nocbs={isolated}"
GRUB_PARAMS="$GRUB_PARAMS rcu_nocb_poll nosoftlockup nmi_watchdog=0"
GRUB_PARAMS="$GRUB_PARAMS processor.max_cstate=0 intel_idle.max_cstate=0"
GRUB_PARAMS="$GRUB_PARAMS transparent_hugepage=never skew_tick=1"

echo "[STEP 1] Kernel parameters to add to GRUB_CMDLINE_LINUX:"
echo "  $GRUB_PARAMS"
echo ""

# Verify current isolation
echo "Current isolated CPUs:"
cat /sys/devices/system/cpu/isolated 2>/dev/null || echo "  (none)"
echo "Current nohz_full CPUs:"
cat /sys/devices/system/cpu/nohz_full 2>/dev/null || echo "  (none)"
echo ""

# -----------------------------------------------
# STEP 2: Disable irqbalance
# -----------------------------------------------
echo "[STEP 2] Disabling irqbalance..."
systemctl stop irqbalance 2>/dev/null || true
systemctl disable irqbalance 2>/dev/null || true
echo "  irqbalance disabled"
echo ""

# -----------------------------------------------
# STEP 3: Steer ALL IRQs to housekeeping cores
# -----------------------------------------------
echo "[STEP 3] Steering IRQs to housekeeping cores ({housekeeping})..."

# Calculate affinity mask for housekeeping cores
# For cores 0-1: mask = 0x03 (binary: 11)
HOUSEKEEP_MASK="03"

for irq_dir in /proc/irq/[0-9]*/; do
    irq_num=$(basename "$irq_dir")
    if [ -w "$irq_dir/smp_affinity" ]; then
        echo "$HOUSEKEEP_MASK" > "$irq_dir/smp_affinity" 2>/dev/null || true
    fi
done
echo "  All IRQs steered to CPUs {housekeeping}"
echo ""

# -----------------------------------------------
# STEP 4: Set up cpuset cgroups
# -----------------------------------------------
echo "[STEP 4] Configuring cpuset cgroups..."

# Create system cpuset (housekeeping)
mkdir -p /sys/fs/cgroup/cpuset/system
echo {housekeeping} > /sys/fs/cgroup/cpuset/system/cpuset.cpus
echo 0 > /sys/fs/cgroup/cpuset/system/cpuset.mems
echo 1 > /sys/fs/cgroup/cpuset/system/cpuset.cpu_exclusive

# Create trading cpuset
mkdir -p /sys/fs/cgroup/cpuset/trading
echo {isolated} > /sys/fs/cgroup/cpuset/trading/cpuset.cpus
echo 0 > /sys/fs/cgroup/cpuset/trading/cpuset.mems
echo 1 > /sys/fs/cgroup/cpuset/trading/cpuset.cpu_exclusive

# Move all existing tasks to system cpuset
while read pid; do
    echo "$pid" > /sys/fs/cgroup/cpuset/system/tasks 2>/dev/null || true
done < /sys/fs/cgroup/cpuset/tasks

echo "  System cpuset: CPUs {housekeeping}"
echo "  Trading cpuset: CPUs {isolated}"
echo ""

# -----------------------------------------------
# STEP 5: Disable CPU frequency scaling
# -----------------------------------------------
echo "[STEP 5] Setting CPU governor to performance..."
for cpu_dir in /sys/devices/system/cpu/cpu[0-9]*/cpufreq/; do
    if [ -w "$cpu_dir/scaling_governor" ]; then
        echo performance > "$cpu_dir/scaling_governor"
    fi
done
echo "  All CPUs set to performance governor"
echo ""

# -----------------------------------------------
# STEP 6: Disable Transparent Huge Pages
# -----------------------------------------------
echo "[STEP 6] Disabling Transparent Huge Pages..."
echo never > /sys/kernel/mm/transparent_hugepage/enabled 2>/dev/null || true
echo never > /sys/kernel/mm/transparent_hugepage/defrag 2>/dev/null || true
echo "  THP disabled (prevents compaction-induced latency)"
echo ""

# -----------------------------------------------
# STEP 7: Pin trading application threads
# -----------------------------------------------
echo "[STEP 7] Thread pinning commands for trading application:"
echo ""
echo "  # Market data parser -> CPU {md_core}"
echo "  taskset -c {md_core} ./market_data_handler &"
echo "  MD_PID=$!"
echo "  chrt -f 90 -p $MD_PID  # SCHED_FIFO priority 90"
echo ""
echo "  # Strategy engine -> CPU {strat_core}"
echo "  taskset -c {strat_core} ./strategy_engine &"
echo "  STRAT_PID=$!"
echo "  chrt -f 85 -p $STRAT_PID  # SCHED_FIFO priority 85"
echo ""
echo "  # Order entry -> CPU {oe_core}"
echo "  taskset -c {oe_core} ./order_entry &"
echo "  OE_PID=$!"
echo "  chrt -f 95 -p $OE_PID  # SCHED_FIFO priority 95"
echo ""
echo "  # Logging (lower priority, housekeeping core)"
echo "  taskset -c {log_core} ./logger &"
echo ""

# -----------------------------------------------
# STEP 8: Verify isolation
# -----------------------------------------------
echo "[STEP 8] Verification commands:"
echo "  cat /sys/devices/system/cpu/isolated"
echo "  cat /proc/cmdline | tr ' ' '\\n' | grep -E 'isolcpus|nohz|rcu'"
echo "  cat /proc/interrupts  # check IRQ distribution"
echo "  taskset -cp <pid>     # verify thread affinity"
echo "  top -H -p <pid>       # see per-thread CPU usage"
echo "  perf stat -C {md_core} -a sleep 1  # verify core is quiet"
echo ""

echo "=== Setup Complete ==="
echo "NOTE: Kernel parameters require reboot to take effect."'''

    print(f"\n  Generated isolation script for {ncpus}-CPU system:")
    print(f"  Housekeeping cores: {housekeeping}")
    print(f"  Isolated cores: {isolated}")
    print(f"  Market data core: {md_core}")
    print(f"  Strategy core: {strat_core}")
    print(f"  Order entry core: {oe_core}")
    print(f"  Logging core: {log_core}")
    print()

    # Print the script with line numbers for readability
    print(f"  {'='*56}")
    print(f"  GENERATED SCRIPT (do NOT run on dev machine)")
    print(f"  {'='*56}")
    for i, line in enumerate(script.split("\n"), 1):
        print(f"  {i:>3}| {line}")

    # Summary of what each layer does
    print(f"\n  {'='*56}")
    print(f"  ISOLATION STACK SUMMARY")
    print(f"  {'='*56}")
    print(f"""
  Layer 1: isolcpus      -- Kernel scheduler ignores these CPUs
  Layer 2: nohz_full     -- No timer ticks on isolated CPUs
  Layer 3: rcu_nocbs     -- RCU callbacks run elsewhere
  Layer 4: IRQ steering  -- No interrupts on trading cores
  Layer 5: cpuset        -- Cgroup-based CPU partitioning
  Layer 6: CPU governor  -- Lock frequency (no scaling delays)
  Layer 7: THP disable   -- No memory compaction stalls
  Layer 8: taskset/chrt  -- Pin threads + SCHED_FIFO

  Combined effect: your trading thread runs on a core with
  ZERO interference from the kernel. It is as close to
  bare-metal execution as Linux allows.

  Expected improvement:
    - Mean latency: 10-30% reduction
    - P99 latency: 2-10x reduction
    - Max latency (jitter): 10-100x reduction
    - This is the #1 optimization every HFT firm implements.
""")
    print()


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 62: CPU PINNING & ISOLATION")
    print("=" * 60 + "\n")

    demo_1_cpu_topology()
    demo_2_affinity_get_set()
    demo_3_measure_migration()
    demo_4_irq_affinity()
    demo_5_isolation_script()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. CPU PINNING IS THE #1 LATENCY OPTIMIZATION: Every HFT firm
       (HRT, Jane Street, Jump Trading) pins latency-critical threads
       to isolated cores. Without pinning, CPU migration causes 10-100
       microsecond cache-cold penalties -- unacceptable when your
       entire trade decision must happen in under 10 microseconds.

    2. ISOLATION IS MULTI-LAYERED: True CPU isolation requires:
       isolcpus (remove from scheduler) + nohz_full (stop ticks) +
       rcu_nocbs (offload RCU) + IRQ affinity (steer interrupts) +
       sched_setaffinity (pin thread) + SCHED_FIFO (realtime priority).
       Each layer removes a different source of jitter.

    3. ISOLCPUS vs CPUSET: isolcpus is a boot-time kernel parameter
       that hard-removes cores from CFS. cpuset is a cgroup controller
       for dynamic CPU assignment. Production HFT uses BOTH: isolcpus
       for kernel-level exclusion, cpuset for process organization.

    4. NOHZ_FULL ELIMINATES TICK JITTER: The kernel's periodic timer
       tick (250-1000 Hz) costs 1-5 us per tick. nohz_full disables
       this on isolated cores, giving truly uninterrupted execution.
       This alone can improve P99.9 latency by 2-5x.

    5. IRQ STEERING IS CRITICAL: A single interrupt on a trading core
       causes a context switch costing 5-20 us. Disable irqbalance
       and manually route ALL interrupts to housekeeping cores.

    6. MACOS CANNOT DO THIS: macOS lacks sched_setaffinity, isolcpus,
       nohz_full, and IRQ affinity control. This is why every HFT
       production system runs on Linux. macOS is fine for development,
       but production latency tuning requires Linux kernel features.

    7. MEASURE, DON'T GUESS: Always measure jitter before and after
       isolation. Use perf stat, cyclictest, or custom timing loops.
       The P99.9 and max latency matter more than the mean -- a single
       outlier during a market event can be catastrophically expensive.
""")


# =============================================================================
# FURTHER READING
# =============================================================================
# - Kernel boot parameters: isolcpus, nohz_full, rcu_nocbs, irqaffinity —
#   the CPU-isolation stack for jitter-free cores.
#   https://docs.kernel.org/admin-guide/kernel-parameters.html
# - Kernel docs, "NO_HZ: Reducing Scheduling-Clock Ticks" — adaptive-tick /
#   tickless operation on isolated cores.
#   https://docs.kernel.org/timers/no_hz.html
# - cpuset(7) — hierarchical CPU/memory-node cgroup isolation and how it
#   composes with sched_setaffinity() and isolcpus.
#   https://man7.org/linux/man-pages/man7/cpuset.7.html
# =============================================================================
