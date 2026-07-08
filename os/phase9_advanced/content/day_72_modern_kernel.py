"""
Day 72: Modern Kernel Features
===============================

Topics Covered:
    - cgroups v2: unified hierarchy, controllers, delegation
    - Pressure Stall Information (PSI) for resource monitoring
    - Memory tiering: CXL, NUMA extension, demotion/promotion policies
    - I/O controllers: io.latency, io.cost, and cpu.max bandwidth control
    - Resource isolation strategies for HFT shared infrastructure

=============================================================================
SECTION 1: CGROUPS v2 -- UNIFIED HIERARCHY
=============================================================================

Control Groups (cgroups) are the Linux kernel mechanism for organizing
processes into hierarchical groups and applying resource limits, accounting,
and isolation to those groups.

cgroups v1 (2007):
    - Each controller (cpu, memory, blkio, net_cls, ...) had its own
      independent hierarchy.
    - A process could belong to different groups in different hierarchies.
    - Led to inconsistencies, race conditions, and unpredictable behavior
      when controllers interacted.

cgroups v2 (2016, default since kernel 5.2+):
    - SINGLE unified hierarchy. One tree, all controllers.
    - A process belongs to exactly ONE cgroup.
    - Controllers are enabled/disabled per-node in the tree.
    - Clean delegation model: unprivileged subtree management.
    - Pressure Stall Information (PSI) built in.

    cgroups v1 (multiple hierarchies)       cgroups v2 (unified)
    ==================================      ========================

    cpu hierarchy:    memory hierarchy:      Single hierarchy:
         /                  /                      /
        / \                / \                    / \
      A    B             X    Y                  A    B
                                                / \
    Process P can be                            C   D
    in cpu/A AND mem/Y
    (inconsistent!)                     Process P is in exactly
                                        one cgroup (e.g. /A/C)
                                        ALL controllers apply there.

    FILESYSTEM LAYOUT (cgroups v2):

    /sys/fs/cgroup/                         <- root cgroup
    |-- cgroup.controllers                  <- available controllers
    |-- cgroup.subtree_control              <- controllers enabled for children
    |-- cpu.max                             <- CPU bandwidth limit
    |-- memory.max                          <- memory limit (bytes)
    |-- memory.current                      <- current memory usage
    |-- io.max                              <- I/O bandwidth limit
    |-- io.latency                          <- I/O latency target
    |-- io.cost.qos                         <- I/O cost model QoS
    |-- cpu.pressure                        <- PSI for CPU
    |-- memory.pressure                     <- PSI for memory
    |-- io.pressure                         <- PSI for I/O
    |-- cgroup.procs                        <- PIDs in this cgroup
    |
    |-- trading/                            <- child cgroup
    |   |-- cgroup.controllers
    |   |-- cpu.max
    |   |-- memory.max
    |   |-- cgroup.procs                    <- trading engine PIDs
    |   |
    |   |-- market_data/                    <- grandchild
    |   |   |-- cpu.max
    |   |   |-- cgroup.procs
    |   |
    |   |-- strategy/
    |       |-- cpu.max
    |       |-- cgroup.procs
    |
    |-- batch_jobs/                         <- sibling cgroup
        |-- cpu.max                         <- limited bandwidth
        |-- memory.max                      <- hard memory cap
        |-- cgroup.procs

The "no internal process" constraint (relaxed in recent kernels):
    Originally, cgroups v2 required that processes could only live in
    LEAF cgroups. A cgroup with children could not directly contain
    processes. This ensured clean resource distribution. Kernel 6.x
    relaxed this with "threaded" cgroups.

INTERVIEW: Q: Why did Linux move from cgroups v1 to v2? What problem
              does the unified hierarchy solve?
           A: cgroups v1 allowed each controller to have an independent
              hierarchy, so a process could be in cpu/groupA but
              memory/groupB. This created inconsistencies -- when the
              CPU controller throttled a group, the memory controller
              might see it in a different group with different limits.
              Resource decisions that span controllers (e.g., OOM killer
              considering both memory and CPU priority) were impossible
              to make consistently. v2 forces a single hierarchy: one
              process, one cgroup, all controllers apply there. This also
              enables PSI (Pressure Stall Information) which aggregates
              resource pressure per-cgroup across all resource types.

INTERVIEW: Q: In an HFT environment, how would you use cgroups to
              isolate a trading engine from other workloads?
           A: Create a dedicated cgroup for the trading engine with:
              (1) cpu.max set to guarantee bandwidth (or use cpuset to
              pin to specific cores), (2) memory.max set high enough to
              never trigger OOM but prevent runaway allocations,
              (3) io.latency set to prioritize the engine's disk I/O
              (e.g., for logging or memory-mapped files). Put all
              non-critical workloads (monitoring, log shipping, batch
              analytics) in a separate cgroup with lower limits. This
              ensures a misbehaving batch job cannot steal CPU, memory,
              or I/O bandwidth from the latency-sensitive trading path.
              Also monitor PSI metrics on the trading cgroup -- any
              non-zero "some" pressure indicates resource contention.


=============================================================================
SECTION 2: PRESSURE STALL INFORMATION (PSI)
=============================================================================

PSI (added in kernel 4.20) answers the question: "How much are my
workloads suffering due to lack of resources?"

Traditional metrics (CPU utilization, free memory) tell you how BUSY
a resource is, not how much work is STALLED waiting for it.

    Example: 90% CPU utilization might mean:
    (a) Efficient use -- all tasks are running, no one is waiting.
    (b) Severe contention -- tasks are queued, latency is spiking.

    PSI distinguishes these cases by measuring STALL TIME.

PSI tracks three resources: CPU, Memory, I/O.
For each, it reports two pressure levels:

    "some": percentage of time at least ONE task is stalled
    "full": percentage of time ALL tasks are stalled (complete halt)

    Format in /proc/pressure/{cpu,memory,io}:
    some avg10=0.00 avg60=0.00 avg300=0.00 total=0
    full avg10=0.00 avg60=0.00 avg300=0.00 total=0

    avg10/60/300 = exponentially weighted moving average over 10s/60s/300s
    total = cumulative stall time in microseconds

    PSI Pressure Levels:

    some=0%, full=0%     ->  No contention at all (ideal for HFT)
    some=5%, full=0%     ->  Some tasks occasionally wait (acceptable)
    some=20%, full=5%    ->  Significant contention (investigate)
    some=50%, full=20%   ->  Severe contention (workloads degraded)
    full=100%            ->  Complete resource starvation

    PSI for HFT Capacity Planning:

    Time ------>
    |                    * some=25%
    |              *           "We need to shed load or
    |        *                  add capacity BEFORE
    |  *                        some reaches 30%"
    |*_____________________________
    0%        Threshold = 20%       Trigger: migrate workload

    Compare with naive approach:
    CPU utilization = 85% --> "Are we fine or about to fall off a cliff?"
    PSI some=2%           --> "We're fine, plenty of headroom."

    OR:
    CPU utilization = 60% --> "Looks OK..."
    PSI some=35%          --> "Actually, memory pressure is causing
                               frequent reclaims and stalls!"

Per-cgroup PSI:
    Each cgroup in v2 gets its own PSI files:
    /sys/fs/cgroup/<cgroup>/cpu.pressure
    /sys/fs/cgroup/<cgroup>/memory.pressure
    /sys/fs/cgroup/<cgroup>/io.pressure

    This lets you monitor pressure on SPECIFIC workloads, not just
    system-wide. Critical for multi-tenant HFT infrastructure.

PSI Triggers (event-based monitoring):
    You can set up poll()-able triggers to be notified when pressure
    exceeds a threshold, instead of polling the files:

    echo "some 150000 1000000" > /proc/pressure/memory
    ^     ^      ^       ^
    |     |      |       +-- window in microseconds (1 second)
    |     |      +---------- threshold in microseconds (150ms)
    |     +----------------- level (some or full)
    +----------------------- write to the pressure file

    "Notify me when memory pressure exceeds 150ms/1s (15%) for
     the 'some' level."

INTERVIEW: Q: What is PSI and why is it superior to CPU utilization
              for capacity planning in low-latency systems?
           A: PSI (Pressure Stall Information) measures the fraction
              of time tasks are STALLED waiting for a resource (CPU,
              memory, I/O), reported as "some" (at least one task
              stalled) and "full" (all tasks stalled). CPU utilization
              tells you how busy the CPU is, but a CPU at 80% might
              have zero contention (tasks are just doing work) or
              severe contention (tasks are queued behind each other).
              PSI directly measures the user-visible impact: stall
              time. For HFT, even 1% "some" CPU pressure on the
              trading cgroup means some order was delayed waiting for
              CPU -- that's a p99 latency spike you need to
              investigate. PSI also supports per-cgroup monitoring,
              so you can distinguish trading engine pressure from
              background job pressure on the same machine.


=============================================================================
SECTION 3: MEMORY TIERING -- CXL AND NUMA EXTENSIONS
=============================================================================

Modern servers have heterogeneous memory:

    Tier 0: HBM (High Bandwidth Memory) -- on-package, fastest
    Tier 1: Local DRAM -- attached to the socket, ~80-100ns
    Tier 2: Remote DRAM (cross-NUMA) -- ~120-200ns
    Tier 3: CXL-attached memory -- ~200-400ns
    Tier 4: Persistent memory (PMEM/Optane) -- ~300-500ns
    Tier 5: NVMe (block storage) -- ~10,000ns+

    Memory Tiering Hierarchy:

    +------------------+    Fastest, smallest, most expensive
    |   HBM / L3       |    ~10-30ns
    +------------------+
    |   Local DRAM     |    ~80-100ns, main working set
    +------------------+
    |   Remote DRAM    |    ~150ns, cross-socket NUMA access
    +------------------+
    |   CXL Memory     |    ~250-400ns, capacity tier
    +------------------+
    |   Persistent Mem |    ~300-500ns, optane/PMEM
    +------------------+
    |   NVMe / SSD     |    ~10,000ns+
    +------------------+    Slowest, largest, cheapest

CXL (Compute Express Link):
    - Industry standard interconnect (CXL 2.0/3.0) for attaching
      additional memory to servers.
    - Appears as a new NUMA node to the kernel.
    - Higher latency than local DRAM but much higher capacity.
    - Use case: expand memory beyond socket DRAM limits without
      going to swap (which is catastrophic for latency).

Kernel Memory Tiering (kernel 5.18+):
    The kernel tracks memory nodes by performance tier:
    - "top tier" nodes: fast DRAM
    - "lower tier" nodes: CXL, PMEM, remote DRAM

    Promotion: cold->hot page detected by access pattern monitoring,
               moved from lower tier to top tier.
    Demotion:  under memory pressure, cold pages on top tier are
               moved DOWN to lower tier instead of being swapped out.

    Without tiering:
        Memory pressure -> swap to disk -> 10,000ns+ latency spike

    With tiering:
        Memory pressure -> demote to CXL tier -> 250ns latency
        (40x better than swap!)

    Page Migration Flow:

    HOT pages                       COLD pages
    (frequently accessed)           (idle for N seconds)

    +-- Top Tier (DRAM) ---------+
    |  Page A (hot)     <------+ |    PROMOTION: access pattern
    |  Page B (hot)            | |    monitoring detects cold page
    +----------------------------|    on top tier -> page stays;
                                |     hot page on low tier -> promote
    +-- Low Tier (CXL/PMEM) ----+
    |  Page C (cold)   -------> |     DEMOTION: memory pressure on
    |  Page D (warm)            |     top tier -> move cold pages
    +----------------------------+    down instead of swapping

    NUMA topology with CXL:

    Socket 0                    Socket 1
    +----------+               +----------+
    | CPU 0    |               | CPU 1    |
    | Local    |  QPI/UPI      | Local    |
    | DRAM     |<=============>| DRAM     |
    | Node 0   |               | Node 1   |
    +----------+               +----------+
         |                          |
         | CXL                      | CXL
         v                          v
    +----------+               +----------+
    | CXL Mem  |               | CXL Mem  |
    | Node 2   |               | Node 3   |
    +----------+               +----------+

    The kernel sees 4 NUMA nodes. Memory allocation policy (mbind,
    set_mempolicy) can prefer node 0/1 for hot data and allow
    demotion to node 2/3 under pressure.

INTERVIEW: Q: What is CXL memory and how does it change capacity
              planning for memory-intensive HFT applications?
           A: CXL (Compute Express Link) allows attaching additional
              memory pools to a server that appear as NUMA nodes. The
              latency is ~2-4x higher than local DRAM (~250-400ns vs
              ~80-100ns) but orders of magnitude better than swap/SSD
              (~10,000ns+). For HFT, this means: (1) You can keep
              larger datasets (historical ticks, order book snapshots)
              in-memory without risking swap. (2) The kernel's tiering
              subsystem automatically promotes hot pages to DRAM and
              demotes cold pages to CXL. (3) Your hot path data
              (active order book, position state) stays in fast DRAM
              while reference data lives in CXL memory. The key is
              ensuring the hot path working set fits in top-tier DRAM
              -- if it spills to CXL, you add 150-300ns per access.
              Use numactl or mbind() to explicitly place critical
              allocations on the fast NUMA node.


=============================================================================
SECTION 4: I/O AND CPU CONTROLLERS IN CGROUPS v2
=============================================================================

cgroups v2 provides three key I/O controllers:

1. io.max -- Hard bandwidth/IOPS limits
   Format: MAJOR:MINOR rbps=<bytes> wbps=<bytes> riops=<ops> wiops=<ops>
   Example: echo "8:0 rbps=10485760 wbps=5242880" > io.max
   (Limit /dev/sda to 10 MB/s read, 5 MB/s write)

2. io.latency -- Latency-based I/O priority
   Format: MAJOR:MINOR target=<microseconds>
   Example: echo "8:0 target=5000" > io.latency
   "Prioritize this cgroup's I/O to achieve <5ms latency"
   The controller throttles OTHER cgroups to meet this target.
   This is the preferred controller for latency-sensitive workloads.

3. io.cost -- Proportional I/O weight with cost model
   Files: io.cost.qos, io.cost.model, io.weight
   Based on a cost model of the device (IOPS and bandwidth capacity).
   Distributes I/O proportionally by weight.
   More sophisticated than io.max -- adapts to actual device behavior.

    How io.latency works:

    Trading cgroup:  target=2000us (2ms)
    Batch cgroup:    target=50000us (50ms)

    When trading I/O latency > 2ms:
        -> Controller detects target violation
        -> Throttles batch cgroup's I/O
        -> Trading cgroup gets priority
        -> Latency drops back below 2ms

    When no contention:
        -> Both cgroups get fair share
        -> No throttling applied

CPU Bandwidth Control (cpu.max):
    Format: $MAX $PERIOD (both in microseconds)
    Example: echo "200000 1000000" > cpu.max
    "Allow this cgroup 200ms of CPU time per 1000ms period" (20% of one CPU)

    Special: echo "max 100000" > cpu.max
    "Unlimited CPU (no throttling)" -- used for critical workloads.

    cpu.max for HFT vs batch:

    trading/cpu.max  = "max 100000"      <- unlimited, never throttle
    batch/cpu.max    = "200000 1000000"  <- 20% of one CPU max

    This guarantees the trading engine never hits CPU throttling,
    while batch jobs are contained to leftover capacity.

    cpu.weight (proportional sharing):
    Range: 1-10000, default 100.
    When multiple cgroups compete for CPU:
        trading/cpu.weight = 10000  (100x priority)
        batch/cpu.weight   = 100   (default)

    Trading gets 10000/(10000+100) = 99% of contested CPU time.

INTERVIEW: Q: Explain the difference between io.max, io.latency, and
              io.cost. Which would you use for a trading system?
           A: io.max sets hard bandwidth/IOPS limits -- simple but
              static, wastes capacity when the capped workload is
              idle. io.cost distributes I/O proportionally by weight,
              adapting to device characteristics -- good for fair
              sharing. io.latency is target-based: you specify a
              latency goal, and the controller throttles OTHER cgroups
              to meet it. For a trading system, io.latency is ideal
              because: (1) you specify what matters -- latency, not
              bandwidth, (2) when there's no contention, all cgroups
              get full throughput (no waste), (3) under contention,
              the trading cgroup is automatically prioritized. Combine
              with cpu.max="max" and high cpu.weight to ensure the
              trading engine is never throttled on any resource axis.

INTERVIEW: Q: A batch analytics job on the same server causes periodic
              latency spikes in the trading engine. How do you diagnose
              and fix this with cgroups v2?
           A: First, check PSI metrics for the trading cgroup:
              cat /sys/fs/cgroup/trading/cpu.pressure (look for
              non-zero "some"), repeat for memory.pressure and
              io.pressure. This tells you WHICH resource is contended.
              If io.pressure shows stalls, the batch job is competing
              for disk I/O -- apply io.latency with a tight target on
              the trading cgroup. If cpu.pressure shows stalls, set
              cpu.max on the batch cgroup to cap its CPU usage, or
              increase cpu.weight on the trading cgroup. If
              memory.pressure is elevated, the batch job may be
              causing memory reclaim -- set memory.max on the batch
              cgroup to prevent it from evicting the trading engine's
              pages from the page cache. The key insight: diagnose
              with PSI first, then apply the targeted controller.


=============================================================================
SECTION 5: KEY TAKEAWAYS
=============================================================================

    1. CGROUPS V2 UNIFIED HIERARCHY: One tree, one process placement,
       all controllers. Eliminates the inconsistencies of v1 where
       a process could be in different groups for different resources.
       Every modern container runtime (Docker, Kubernetes) uses v2.

    2. PSI OVER UTILIZATION: CPU utilization tells you how busy a
       resource is. PSI tells you how much work is STALLED. For HFT,
       stall time directly translates to latency. Monitor PSI on
       trading cgroups -- any non-zero pressure is a red flag.

    3. MEMORY TIERING IS THE NEW NUMA: With CXL and heterogeneous
       memory, the kernel now manages multi-tier memory automatically.
       Hot pages stay in fast DRAM, cold pages demote to CXL/PMEM
       instead of swapping to disk. This is a game-changer for
       memory-heavy applications that cannot tolerate swap latency.

    4. IO.LATENCY FOR LATENCY-SENSITIVE WORKLOADS: Unlike hard limits
       (io.max), io.latency specifies a TARGET and throttles competing
       workloads only when needed. This preserves throughput when
       there's no contention and protects latency when there is.

    5. DEFENSE IN DEPTH WITH CGROUPS: For HFT shared infrastructure,
       layer cgroup controls: cpu.weight + cpu.max for CPU isolation,
       io.latency for I/O priority, memory.max for memory containment,
       and PSI triggers for automated alerting. No single control is
       sufficient -- they work together to provide comprehensive
       resource isolation.
"""

import os
import sys
import platform
import time
import struct
import json
from pathlib import Path

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo simulates cgroups v2 hierarchy, PSI metrics, and memory tiering
# using Python classes. In production C/C++, you would use direct cgroup v2
# filesystem writes and /proc/pressure/* interfaces for real resource control.
# The GIL serializes threads, masking real concurrency bugs.
# See the C/C++ pseudocode section at the end for the real implementation.
# ============================================================================


# =============================================================================
# DEMO 1: Explore cgroup v2 Hierarchy
# =============================================================================
def demo_cgroup_hierarchy():
    """Explore the cgroup v2 filesystem hierarchy and enumerate controllers."""
    print("=" * 70)
    print("DEMO 1: Exploring cgroup v2 Hierarchy")
    print("=" * 70)

    if platform.system() != "Linux":
        print(f"\n  [Platform: {platform.system()}]")
        print("  cgroups are a Linux-specific feature.")
        print("  Simulating cgroup hierarchy exploration...\n")

        # Simulate the hierarchy for non-Linux platforms
        simulated_tree = {
            "/sys/fs/cgroup/": {
                "controllers": ["cpu", "cpuset", "io", "memory", "pids"],
                "subtree_control": ["cpu", "io", "memory", "pids"],
                "children": {
                    "system.slice/": {
                        "controllers": ["cpu", "io", "memory", "pids"],
                        "procs": 142,
                    },
                    "user.slice/": {
                        "controllers": ["cpu", "io", "memory", "pids"],
                        "procs": 87,
                        "children": {
                            "user-1000.slice/": {
                                "procs": 87,
                            },
                        },
                    },
                    "trading.slice/": {
                        "controllers": ["cpu", "io", "memory"],
                        "procs": 4,
                        "cpu.max": "max 100000",
                        "cpu.weight": 10000,
                        "memory.max": "8589934592",  # 8 GB
                        "children": {
                            "market_data/": {"procs": 1},
                            "strategy/": {"procs": 1},
                            "order_entry/": {"procs": 1},
                            "risk/": {"procs": 1},
                        },
                    },
                    "batch.slice/": {
                        "controllers": ["cpu", "io", "memory"],
                        "procs": 12,
                        "cpu.max": "200000 1000000",
                        "cpu.weight": 100,
                        "memory.max": "4294967296",  # 4 GB
                    },
                },
            }
        }

        def print_tree(node, path, indent=0):
            prefix = "  " * indent
            print(f"{prefix}{path}")
            if isinstance(node, dict):
                for key, val in node.items():
                    if key == "children":
                        for child_name, child_node in val.items():
                            print_tree(child_node, child_name, indent + 1)
                    elif key == "controllers":
                        print(f"{prefix}  controllers: {' '.join(val)}")
                    elif key == "subtree_control":
                        print(f"{prefix}  subtree_control: {' '.join(val)}")
                    elif key == "procs":
                        print(f"{prefix}  processes: {val}")
                    elif key not in ("children",):
                        print(f"{prefix}  {key}: {val}")

        for root_path, root_node in simulated_tree.items():
            print_tree(root_node, root_path)

        print("\n  Key observations (what you'd see on Linux):")
        print("  - Root cgroup lists available controllers")
        print("  - subtree_control enables controllers for children")
        print("  - Each cgroup has cgroup.procs listing member PIDs")
        print("  - trading.slice has cpu.max='max' (unlimited)")
        print("  - batch.slice has cpu.max='200000 1000000' (20% cap)")
        return

    # --- Actual Linux cgroup v2 exploration ---
    cgroup_root = Path("/sys/fs/cgroup")

    if not cgroup_root.exists():
        print("  cgroup filesystem not mounted at /sys/fs/cgroup")
        return

    # Check if this is cgroups v2 (unified) by looking for cgroup.controllers
    controllers_file = cgroup_root / "cgroup.controllers"
    if controllers_file.exists():
        controllers = controllers_file.read_text().strip()
        print(f"\n  cgroups v2 (unified) detected")
        print(f"  Available controllers: {controllers}")
    else:
        print("  cgroups v2 not available (may be v1 or hybrid mode)")
        return

    # Show subtree_control
    subtree_file = cgroup_root / "cgroup.subtree_control"
    if subtree_file.exists():
        subtree = subtree_file.read_text().strip()
        print(f"  Active subtree controllers: {subtree}")

    # Enumerate top-level cgroups
    print(f"\n  Top-level cgroups in {cgroup_root}:")
    try:
        for entry in sorted(cgroup_root.iterdir()):
            if entry.is_dir() and not entry.name.startswith("."):
                # Count processes
                procs_file = entry / "cgroup.procs"
                proc_count = 0
                if procs_file.exists():
                    try:
                        proc_count = len(procs_file.read_text().strip().split("\n"))
                    except (PermissionError, OSError):
                        proc_count = -1

                # Check controllers
                ctrl_file = entry / "cgroup.controllers"
                ctrls = ""
                if ctrl_file.exists():
                    try:
                        ctrls = ctrl_file.read_text().strip()
                    except (PermissionError, OSError):
                        ctrls = "<permission denied>"

                print(f"    {entry.name}/")
                print(f"      processes: {proc_count}, controllers: {ctrls}")

                # Show up to 3 children
                child_count = 0
                for child in sorted(entry.iterdir()):
                    if child.is_dir() and child_count < 3:
                        print(f"        {child.name}/")
                        child_count += 1
                if child_count > 0:
                    remaining = sum(1 for c in entry.iterdir() if c.is_dir()) - child_count
                    if remaining > 0:
                        print(f"        ... and {remaining} more")
    except PermissionError:
        print("    <permission denied -- run as root for full view>")

    # Find which cgroup the current process is in
    print(f"\n  Current process (PID {os.getpid()}) cgroup membership:")
    try:
        with open(f"/proc/{os.getpid()}/cgroup", "r") as f:
            for line in f:
                print(f"    {line.strip()}")
    except (FileNotFoundError, PermissionError) as e:
        print(f"    <could not read: {e}>")

    print()


# =============================================================================
# DEMO 2: Read and Interpret PSI Metrics
# =============================================================================
def demo_psi_metrics():
    """Read and interpret Pressure Stall Information (PSI) metrics."""
    print("=" * 70)
    print("DEMO 2: Pressure Stall Information (PSI) Metrics")
    print("=" * 70)

    def parse_psi_line(line):
        """Parse a PSI line like 'some avg10=0.00 avg60=0.00 avg300=0.00 total=0'."""
        parts = line.strip().split()
        if len(parts) < 2:
            return None
        level = parts[0]  # "some" or "full"
        metrics = {}
        for part in parts[1:]:
            key, val = part.split("=")
            metrics[key] = float(val)
        return level, metrics

    def interpret_pressure(avg10, resource):
        """Provide HFT-relevant interpretation of pressure values."""
        if avg10 == 0.0:
            return "OPTIMAL - No contention"
        elif avg10 < 1.0:
            return "LOW - Occasional stalls (monitor for trends)"
        elif avg10 < 5.0:
            return "MODERATE - Some tasks delayed (investigate for HFT)"
        elif avg10 < 20.0:
            return f"HIGH - Significant {resource} contention (action needed)"
        else:
            return f"CRITICAL - Severe {resource} starvation (immediate action)"

    if platform.system() != "Linux":
        print(f"\n  [Platform: {platform.system()}]")
        print("  PSI is a Linux kernel feature (4.20+).")
        print("  Simulating PSI metric analysis...\n")

        # Simulated PSI data representing different scenarios
        scenarios = {
            "Healthy trading server": {
                "cpu": [
                    "some avg10=0.00 avg60=0.00 avg300=0.01 total=45231",
                    "full avg10=0.00 avg60=0.00 avg300=0.00 total=0",
                ],
                "memory": [
                    "some avg10=0.00 avg60=0.00 avg300=0.00 total=12044",
                    "full avg10=0.00 avg60=0.00 avg300=0.00 total=0",
                ],
                "io": [
                    "some avg10=0.12 avg60=0.08 avg300=0.03 total=892341",
                    "full avg10=0.00 avg60=0.00 avg300=0.00 total=0",
                ],
            },
            "Server under batch job pressure": {
                "cpu": [
                    "some avg10=12.45 avg60=8.23 avg300=3.11 total=9823412",
                    "full avg10=1.23 avg60=0.89 avg300=0.34 total=412234",
                ],
                "memory": [
                    "some avg10=34.56 avg60=28.12 avg300=15.67 total=45123890",
                    "full avg10=8.90 avg60=5.34 avg300=2.12 total=8923451",
                ],
                "io": [
                    "some avg10=45.23 avg60=38.90 avg300=22.45 total=78123456",
                    "full avg10=12.34 avg60=8.56 avg300=4.23 total=12345678",
                ],
            },
        }

        for scenario_name, resources in scenarios.items():
            print(f"  --- Scenario: {scenario_name} ---\n")

            for resource, lines in resources.items():
                print(f"  /proc/pressure/{resource}:")
                for line in lines:
                    print(f"    {line}")
                    parsed = parse_psi_line(line)
                    if parsed:
                        level, metrics = parsed
                        interpretation = interpret_pressure(
                            metrics.get("avg10", 0), resource
                        )
                        if level == "some":
                            print(f"      -> {interpretation}")
                print()

            # HFT diagnosis
            cpu_some = float(
                resources["cpu"][0].split("avg10=")[1].split()[0]
            )
            mem_some = float(
                resources["memory"][0].split("avg10=")[1].split()[0]
            )
            io_some = float(
                resources["io"][0].split("avg10=")[1].split()[0]
            )

            print("  HFT Diagnosis:")
            if cpu_some == 0 and mem_some == 0 and io_some < 1:
                print("    ALL CLEAR - No resource pressure on trading path")
            else:
                if cpu_some > 0:
                    print(f"    WARNING: CPU pressure {cpu_some}% - check for "
                          f"competing workloads, consider cpuset isolation")
                if mem_some > 0:
                    print(f"    WARNING: Memory pressure {mem_some}% - check for "
                          f"page reclaim, set memory.max on batch cgroups")
                if io_some > 1:
                    print(f"    WARNING: I/O pressure {io_some}% - check for "
                          f"disk contention, apply io.latency controller")
            print()

        return

    # --- Actual Linux PSI reading ---
    psi_dir = Path("/proc/pressure")
    if not psi_dir.exists():
        print("  PSI not available (requires kernel 4.20+ with CONFIG_PSI=y)")
        return

    print(f"\n  System-wide PSI metrics:\n")
    for resource in ["cpu", "memory", "io"]:
        psi_file = psi_dir / resource
        if psi_file.exists():
            print(f"  /proc/pressure/{resource}:")
            try:
                content = psi_file.read_text().strip()
                for line in content.split("\n"):
                    print(f"    {line}")
                    parsed = parse_psi_line(line)
                    if parsed:
                        level, metrics = parsed
                        if level == "some":
                            interpretation = interpret_pressure(
                                metrics.get("avg10", 0), resource
                            )
                            print(f"      -> {interpretation}")
            except PermissionError:
                print("    <permission denied>")
            print()

    # Check per-cgroup PSI if available
    cgroup_path = None
    try:
        with open(f"/proc/{os.getpid()}/cgroup", "r") as f:
            for line in f:
                parts = line.strip().split(":")
                if len(parts) >= 3:
                    cgroup_path = parts[2]
    except (FileNotFoundError, PermissionError):
        pass

    if cgroup_path:
        cg_psi_dir = Path(f"/sys/fs/cgroup{cgroup_path}")
        print(f"  Per-cgroup PSI (current cgroup: {cgroup_path}):")
        for resource_file in ["cpu.pressure", "memory.pressure", "io.pressure"]:
            full_path = cg_psi_dir / resource_file
            if full_path.exists():
                try:
                    content = full_path.read_text().strip()
                    print(f"    {resource_file}: {content.split(chr(10))[0]}")
                except PermissionError:
                    pass
    print()


# =============================================================================
# DEMO 3: Simulate Memory Tiering and NUMA Topology
# =============================================================================
def demo_memory_tiering():
    """Explore NUMA topology and simulate memory tiering decisions."""
    print("=" * 70)
    print("DEMO 3: Memory Tiering and NUMA Topology")
    print("=" * 70)

    print("\n  Memory tier latency comparison:\n")

    tiers = [
        ("L1 Cache",         "0.5ns",     0.5,    "32-64 KB"),
        ("L2 Cache",         "3-5ns",     4.0,    "256 KB-1 MB"),
        ("L3 Cache",         "10-30ns",   20.0,   "8-64 MB"),
        ("Local DRAM",       "80-100ns",  90.0,   "32-512 GB"),
        ("Remote DRAM(NUMA)","120-200ns", 160.0,  "32-512 GB"),
        ("CXL Memory",      "200-400ns", 300.0,   "128 GB-2 TB"),
        ("PMEM/Optane",      "300-500ns", 400.0,  "128 GB-4 TB"),
        ("NVMe SSD",         "10-20us",   15000.0, "1-16 TB"),
        ("HDD",             "5-10ms",     7500000.0, "1-20 TB"),
    ]

    print(f"    {'Tier':<20} {'Latency':<15} {'vs DRAM':<12} {'Typical Size':<15}")
    print(f"    {'-'*20} {'-'*15} {'-'*12} {'-'*15}")

    dram_latency = 90.0
    for name, latency_str, latency_ns, capacity in tiers:
        ratio = latency_ns / dram_latency
        bar_len = min(int(ratio * 2), 50)
        bar = "#" * max(bar_len, 1)
        print(f"    {name:<20} {latency_str:<15} {ratio:>8.1f}x    {capacity:<15} {bar}")

    # Explore actual NUMA topology on this system
    print(f"\n  System NUMA information:\n")

    if platform.system() == "Linux":
        numa_dir = Path("/sys/devices/system/node")
        if numa_dir.exists():
            nodes = sorted([d for d in numa_dir.iterdir()
                           if d.is_dir() and d.name.startswith("node")])
            print(f"    NUMA nodes detected: {len(nodes)}")
            for node in nodes:
                meminfo = node / "meminfo"
                if meminfo.exists():
                    try:
                        content = meminfo.read_text()
                        for line in content.split("\n"):
                            if "MemTotal" in line or "MemFree" in line:
                                print(f"      {node.name}: {line.strip()}")
                    except PermissionError:
                        print(f"      {node.name}: <permission denied>")

                # Show distance to other nodes
                distance_file = node / "distance"
                if distance_file.exists():
                    try:
                        distances = distance_file.read_text().strip()
                        print(f"      {node.name} distances: {distances}")
                    except PermissionError:
                        pass
        else:
            print("    NUMA information not available")

        # Check for CXL devices
        cxl_path = Path("/sys/bus/cxl/devices")
        if cxl_path.exists():
            cxl_devices = list(cxl_path.iterdir())
            print(f"\n    CXL devices detected: {len(cxl_devices)}")
            for dev in cxl_devices[:5]:
                print(f"      {dev.name}")
        else:
            print("\n    No CXL bus found (kernel may lack CXL support)")

        # Check memory tiering status
        tiering_path = Path("/sys/kernel/mm/numa")
        if tiering_path.exists():
            print(f"\n    NUMA memory tiering info:")
            for f in sorted(tiering_path.rglob("*")):
                if f.is_file():
                    try:
                        val = f.read_text().strip()
                        print(f"      {f.relative_to(tiering_path)}: {val}")
                    except (PermissionError, OSError):
                        pass
    else:
        # macOS -- use sysctl for memory info
        print(f"    [Platform: {platform.system()}]")
        try:
            import subprocess
            result = subprocess.run(
                ["sysctl", "-n", "hw.memsize"],
                capture_output=True, text=True, timeout=5
            )
            if result.returncode == 0:
                mem_bytes = int(result.stdout.strip())
                mem_gb = mem_bytes / (1024**3)
                print(f"    Total physical memory: {mem_gb:.1f} GB")

            result = subprocess.run(
                ["sysctl", "-n", "hw.packages"],
                capture_output=True, text=True, timeout=5
            )
            if result.returncode == 0:
                print(f"    CPU packages (sockets): {result.stdout.strip()}")

            result = subprocess.run(
                ["sysctl", "-n", "hw.ncpu"],
                capture_output=True, text=True, timeout=5
            )
            if result.returncode == 0:
                print(f"    Logical CPUs: {result.stdout.strip()}")

        except (FileNotFoundError, subprocess.TimeoutExpired):
            print("    Could not query system memory info")

        print("\n    Note: macOS does not support NUMA or CXL.")
        print("    Apple Silicon has a unified memory architecture (UMA).")
        print("    In HFT, NUMA awareness matters on multi-socket x86 servers.")

    # Simulate tiering decision
    print(f"\n  Simulated memory tiering decision engine:\n")

    class SimulatedPage:
        def __init__(self, page_id, access_count, last_access_ms, tier):
            self.page_id = page_id
            self.access_count = access_count
            self.last_access_ms = last_access_ms
            self.tier = tier

    pages = [
        SimulatedPage("OrderBook_L1", 98234, 0, "DRAM"),
        SimulatedPage("OrderBook_L2", 45123, 2, "DRAM"),
        SimulatedPage("PositionState", 78456, 0, "DRAM"),
        SimulatedPage("HistTicks_1hr", 1234, 300, "DRAM"),
        SimulatedPage("HistTicks_24hr", 89, 5000, "CXL"),
        SimulatedPage("RefData_Syms", 456, 1200, "CXL"),
        SimulatedPage("LogBuffer", 23456, 5, "DRAM"),
        SimulatedPage("Analytics_WS", 12, 45000, "CXL"),
    ]

    now_ms = 50000  # simulated current time
    dram_pressure = True  # simulate memory pressure

    print(f"    {'Page':<20} {'Accesses':<12} {'Age(ms)':<12} {'Tier':<8} {'Action':<15}")
    print(f"    {'-'*20} {'-'*12} {'-'*12} {'-'*8} {'-'*15}")

    for page in pages:
        age_ms = now_ms - page.last_access_ms
        action = "STAY"

        if page.tier == "DRAM" and dram_pressure:
            # Demote cold pages from DRAM to CXL
            if page.access_count < 500 and age_ms > 1000:
                action = "DEMOTE->CXL"
        elif page.tier == "CXL":
            # Promote hot pages from CXL to DRAM
            if page.access_count > 10000 or age_ms < 100:
                action = "PROMOTE->DRAM"

        print(f"    {page.page_id:<20} {page.access_count:<12} {age_ms:<12} "
              f"{page.tier:<8} {action:<15}")

    print(f"\n    Under DRAM pressure, cold pages (low access count, old) are")
    print(f"    demoted to CXL instead of being swapped to disk.")
    print(f"    Hot path data (OrderBook, PositionState) stays in DRAM.\n")


# =============================================================================
# DEMO 4: Resource Control Configuration Builder
# =============================================================================
def demo_resource_control():
    """Build and validate cgroup v2 resource control configurations for HFT."""
    print("=" * 70)
    print("DEMO 4: cgroup v2 Resource Control Configuration")
    print("=" * 70)

    print("\n  Building resource isolation config for HFT infrastructure...\n")

    class CgroupConfig:
        """Represents a cgroup v2 resource configuration."""

        def __init__(self, name, parent="/sys/fs/cgroup"):
            self.name = name
            self.path = f"{parent}/{name}"
            self.cpu_max = None          # (max_us, period_us)
            self.cpu_weight = 100        # 1-10000
            self.memory_max = None       # bytes, or "max"
            self.memory_high = None      # bytes (soft limit / pressure trigger)
            self.io_latency = {}         # {device: target_us}
            self.io_max = {}             # {device: (rbps, wbps)}
            self.pids_max = None         # max processes
            self.children = []

        def set_cpu_unlimited(self):
            self.cpu_max = ("max", 100000)
            return self

        def set_cpu_limit(self, percent, period_us=100000):
            max_us = int(period_us * percent / 100)
            self.cpu_max = (max_us, period_us)
            return self

        def set_cpu_weight(self, weight):
            self.cpu_weight = max(1, min(10000, weight))
            return self

        def set_memory_max(self, gb):
            self.memory_max = int(gb * 1024 * 1024 * 1024)
            return self

        def set_memory_high(self, gb):
            self.memory_high = int(gb * 1024 * 1024 * 1024)
            return self

        def set_io_latency(self, device, target_us):
            self.io_latency[device] = target_us
            return self

        def set_io_max(self, device, read_mbps, write_mbps):
            self.io_max[device] = (
                read_mbps * 1024 * 1024,
                write_mbps * 1024 * 1024,
            )
            return self

        def set_pids_max(self, count):
            self.pids_max = count
            return self

        def add_child(self, child):
            self.children.append(child)
            return self

        def render(self, indent=0):
            prefix = "    " + "  " * indent
            lines = []
            lines.append(f"{prefix}cgroup: {self.path}/")
            lines.append(f"{prefix}  cpu.weight: {self.cpu_weight}")

            if self.cpu_max:
                max_val, period = self.cpu_max
                if max_val == "max":
                    lines.append(f"{prefix}  cpu.max: max {period}  "
                                 f"(unlimited CPU)")
                else:
                    pct = max_val / period * 100
                    lines.append(f"{prefix}  cpu.max: {max_val} {period}  "
                                 f"({pct:.0f}% of one CPU)")

            if self.memory_max:
                gb = self.memory_max / (1024**3)
                lines.append(f"{prefix}  memory.max: {self.memory_max}  "
                             f"({gb:.1f} GB)")

            if self.memory_high:
                gb = self.memory_high / (1024**3)
                lines.append(f"{prefix}  memory.high: {self.memory_high}  "
                             f"({gb:.1f} GB, soft limit)")

            for dev, target in self.io_latency.items():
                lines.append(f"{prefix}  io.latency: {dev} target={target}  "
                             f"({target/1000:.1f}ms target)")

            for dev, (rbps, wbps) in self.io_max.items():
                lines.append(f"{prefix}  io.max: {dev} rbps={rbps} wbps={wbps}  "
                             f"(r={rbps//1048576}MB/s w={wbps//1048576}MB/s)")

            if self.pids_max:
                lines.append(f"{prefix}  pids.max: {self.pids_max}")

            for child in self.children:
                lines.extend(child.render(indent + 1).split("\n"))

            return "\n".join(lines)

        def generate_setup_script(self, indent=0):
            """Generate shell commands to apply this configuration."""
            prefix = "    " + "  " * indent
            lines = []
            lines.append(f"{prefix}# Setup {self.name}")
            lines.append(f"{prefix}mkdir -p {self.path}")

            if self.cpu_max:
                max_val, period = self.cpu_max
                lines.append(
                    f'{prefix}echo "{max_val} {period}" > {self.path}/cpu.max'
                )

            lines.append(
                f'{prefix}echo "{self.cpu_weight}" > {self.path}/cpu.weight'
            )

            if self.memory_max:
                lines.append(
                    f'{prefix}echo "{self.memory_max}" > {self.path}/memory.max'
                )

            if self.memory_high:
                lines.append(
                    f'{prefix}echo "{self.memory_high}" > {self.path}/memory.high'
                )

            for dev, target in self.io_latency.items():
                lines.append(
                    f'{prefix}echo "{dev} target={target}" > {self.path}/io.latency'
                )

            for dev, (rbps, wbps) in self.io_max.items():
                lines.append(
                    f'{prefix}echo "{dev} rbps={rbps} wbps={wbps}" > '
                    f"{self.path}/io.max"
                )

            if self.pids_max:
                lines.append(
                    f'{prefix}echo "{self.pids_max}" > {self.path}/pids.max'
                )

            for child in self.children:
                lines.append(child.generate_setup_script(indent + 1))

            return "\n".join(lines)

    # Build an HFT-oriented cgroup hierarchy
    trading = CgroupConfig("trading")
    trading.set_cpu_unlimited() \
           .set_cpu_weight(10000) \
           .set_memory_max(16) \
           .set_memory_high(14) \
           .set_io_latency("8:0", 2000) \
           .set_pids_max(64)

    market_data = CgroupConfig("market_data", trading.path)
    market_data.set_cpu_unlimited() \
               .set_cpu_weight(8000) \
               .set_memory_max(4)

    strategy = CgroupConfig("strategy", trading.path)
    strategy.set_cpu_unlimited() \
            .set_cpu_weight(9000) \
            .set_memory_max(8)

    order_entry = CgroupConfig("order_entry", trading.path)
    order_entry.set_cpu_unlimited() \
               .set_cpu_weight(10000) \
               .set_memory_max(2)

    trading.add_child(market_data) \
           .add_child(strategy) \
           .add_child(order_entry)

    batch = CgroupConfig("batch")
    batch.set_cpu_limit(30) \
         .set_cpu_weight(50) \
         .set_memory_max(8) \
         .set_memory_high(6) \
         .set_io_max("8:0", 50, 25) \
         .set_pids_max(256)

    monitoring = CgroupConfig("monitoring")
    monitoring.set_cpu_limit(10) \
              .set_cpu_weight(200) \
              .set_memory_max(2) \
              .set_pids_max(32)

    # Display configuration
    print("  Rendered cgroup configuration:\n")
    print(trading.render())
    print()
    print(batch.render())
    print()
    print(monitoring.render())

    print("\n\n  Generated setup script (would be run as root):\n")
    print("    #!/bin/bash")
    print("    # Enable controllers at root level")
    print('    echo "+cpu +memory +io +pids" > '
          "/sys/fs/cgroup/cgroup.subtree_control")
    print()
    print(trading.generate_setup_script())
    print()
    print(batch.generate_setup_script())
    print()
    print(monitoring.generate_setup_script())

    # Validation checks
    print("\n\n  Configuration validation:\n")

    checks = [
        ("Trading cpu.max is unlimited",
         trading.cpu_max[0] == "max",
         "Trading engine must never be CPU-throttled"),
        ("Trading cpu.weight is max priority",
         trading.cpu_weight == 10000,
         "Trading must win CPU contention against all other cgroups"),
        ("Batch CPU is capped",
         batch.cpu_max[0] != "max",
         "Batch jobs must be limited to prevent stealing from trading"),
        ("Trading has io.latency set",
         len(trading.io_latency) > 0,
         "I/O latency target ensures trading disk I/O is prioritized"),
        ("Batch has io.max set (not io.latency)",
         len(batch.io_max) > 0,
         "Batch should have hard I/O limits, not latency targets"),
        ("memory.high < memory.max for trading",
         trading.memory_high < trading.memory_max,
         "Soft limit triggers reclaim before OOM kill"),
    ]

    all_passed = True
    for desc, passed, reason in checks:
        status = "PASS" if passed else "FAIL"
        symbol = "[+]" if passed else "[-]"
        print(f"    {symbol} {status}: {desc}")
        if not passed:
            print(f"            Reason: {reason}")
            all_passed = False

    print(f"\n    {'All checks passed!' if all_passed else 'Some checks FAILED.'}\n")


# =============================================================================
# DEMO 5: PSI-Based Capacity Planning Simulator
# =============================================================================
def demo_psi_capacity_planning():
    """Simulate PSI-based capacity planning and threshold alerting for HFT."""
    print("=" * 70)
    print("DEMO 5: PSI-Based Capacity Planning Simulator")
    print("=" * 70)

    print("\n  Simulating workload ramping and PSI pressure response...\n")

    import random
    random.seed(42)

    # Simulate a server running trading + batch workloads
    # As batch load increases, PSI pressure rises

    class PressureSimulator:
        """Simulate PSI metrics as load increases."""

        def __init__(self):
            self.cpu_some = 0.0
            self.mem_some = 0.0
            self.io_some = 0.0
            self.cpu_full = 0.0
            self.mem_full = 0.0
            self.io_full = 0.0

        def step(self, cpu_load_pct, mem_usage_pct, io_load_pct):
            """Update PSI based on resource utilization with noise."""
            noise = lambda: random.uniform(-0.5, 0.5)

            # PSI is non-linear: low pressure until utilization crosses
            # a threshold, then rises sharply
            def util_to_pressure(util, threshold=70):
                if util < threshold:
                    return max(0, util * 0.02 + noise())
                excess = util - threshold
                return max(0, threshold * 0.02 + excess * excess * 0.015 + noise())

            self.cpu_some = util_to_pressure(cpu_load_pct, 75)
            self.mem_some = util_to_pressure(mem_usage_pct, 80)
            self.io_some = util_to_pressure(io_load_pct, 65)

            # "full" pressure is much lower (all tasks stalled)
            self.cpu_full = max(0, self.cpu_some * 0.15 + noise() * 0.1)
            self.mem_full = max(0, self.mem_some * 0.2 + noise() * 0.1)
            self.io_full = max(0, self.io_some * 0.25 + noise() * 0.1)

    sim = PressureSimulator()

    # Thresholds for alerts
    WARN_THRESHOLD = 5.0    # PSI some > 5% -> warning
    CRIT_THRESHOLD = 15.0   # PSI some > 15% -> critical

    print(f"    Alert thresholds: WARN at {WARN_THRESHOLD}% some, "
          f"CRIT at {CRIT_THRESHOLD}% some\n")

    # Simulate 12 time steps with increasing batch load
    print(f"    {'Time':<8} {'CPU%':<8} {'Mem%':<8} {'IO%':<8} "
          f"{'CPU_psi':<10} {'Mem_psi':<10} {'IO_psi':<10} {'Status':<15}")
    print(f"    {'-'*8} {'-'*8} {'-'*8} {'-'*8} "
          f"{'-'*10} {'-'*10} {'-'*10} {'-'*15}")

    alerts_triggered = []

    for t in range(12):
        # Trading engine has constant load; batch ramps up
        trading_cpu = 25 + random.uniform(-2, 2)
        batch_cpu = 10 + t * 6 + random.uniform(-1, 1)
        total_cpu = min(100, trading_cpu + batch_cpu)

        trading_mem = 55
        batch_mem = 20 + t * 3 + random.uniform(-1, 1)
        total_mem = min(100, trading_mem + batch_mem)

        trading_io = 15 + random.uniform(-2, 2)
        batch_io = 5 + t * 7 + random.uniform(-1, 1)
        total_io = min(100, trading_io + batch_io)

        sim.step(total_cpu, total_mem, total_io)

        # Determine status
        max_some = max(sim.cpu_some, sim.mem_some, sim.io_some)
        if max_some >= CRIT_THRESHOLD:
            status = "!! CRITICAL !!"
        elif max_some >= WARN_THRESHOLD:
            status = "* WARNING *"
        else:
            status = "OK"

        print(f"    t={t:<5} {total_cpu:<8.1f} {total_mem:<8.1f} {total_io:<8.1f} "
              f"{sim.cpu_some:<10.2f} {sim.mem_some:<10.2f} {sim.io_some:<10.2f} "
              f"{status:<15}")

        if max_some >= WARN_THRESHOLD and len(alerts_triggered) == 0:
            alerts_triggered.append(("WARN", t, max_some))
        if max_some >= CRIT_THRESHOLD and len(alerts_triggered) < 2:
            alerts_triggered.append(("CRIT", t, max_some))

    # Summary
    print(f"\n  Capacity planning analysis:\n")

    for alert_type, t, pressure in alerts_triggered:
        if alert_type == "WARN":
            print(f"    First WARNING at t={t}: PSI some reached {pressure:.1f}%")
            print(f"      -> Action: Investigate resource contention source")
            print(f"      -> Consider: Reducing batch cgroup cpu.max / io.max")
        elif alert_type == "CRIT":
            print(f"    First CRITICAL at t={t}: PSI some reached {pressure:.1f}%")
            print(f"      -> Action: Immediate batch workload shedding")
            print(f"      -> Apply: io.latency on trading cgroup")
            print(f"      -> Consider: Migrating batch to separate server")

    print(f"\n  PSI trigger configuration (would be applied on Linux):\n")
    print(f"    # Alert when CPU pressure exceeds 5% over 1 second window")
    print(f'    echo "some 50000 1000000" > '
          f"/sys/fs/cgroup/trading/cpu.pressure")
    print(f"    # Alert when memory pressure exceeds 5% over 1 second window")
    print(f'    echo "some 50000 1000000" > '
          f"/sys/fs/cgroup/trading/memory.pressure")
    print(f"    # Alert when I/O pressure exceeds 5% over 1 second window")
    print(f'    echo "some 50000 1000000" > '
          f"/sys/fs/cgroup/trading/io.pressure")

    print(f"\n  Key insight for HFT capacity planning:")
    print(f"    Traditional: 'CPU is at 70%, we have 30% headroom'")
    print(f"    PSI-based:   'CPU PSI some=0.5%, actual headroom is large'")
    print(f"    OR:          'CPU is at 60% but PSI some=12%, contention is real'")
    print(f"\n    PSI measures IMPACT on workloads, not just resource busyness.")
    print(f"    For HFT, set tight PSI thresholds on the trading cgroup and")
    print(f"    use them to trigger proactive workload migration BEFORE")
    print(f"    latency degrades.\n")


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 72: MODERN KERNEL FEATURES")
    print("=" * 60 + "\n")

    demo_cgroup_hierarchy()
    demo_psi_metrics()
    demo_memory_tiering()
    demo_resource_control()
    demo_psi_capacity_planning()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. CGROUPS V2 UNIFIED HIERARCHY: One tree, one placement per
       process. All controllers (cpu, memory, io, pids) apply at the
       same cgroup node. This eliminates the v1 problem of inconsistent
       cross-controller grouping. Every modern container platform uses
       cgroups v2 as the foundation for resource isolation.

    2. PSI IS THE RIGHT METRIC: CPU utilization tells you how busy the
       resource is; PSI tells you how much work is STALLED. In HFT,
       stall time is latency. Even 0.1% PSI "some" on a trading cgroup
       means orders were delayed. Use PSI triggers for automated
       alerting instead of polling-based monitoring.

    3. MEMORY TIERING PREVENTS CATASTROPHIC SWAP: With CXL memory, the
       kernel can demote cold pages to a ~300ns tier instead of swapping
       to ~10,000ns+ disk. For HFT, this turns a potential multi-ms
       swap storm into a barely-noticeable memory access penalty. Ensure
       hot path working sets fit in top-tier DRAM via NUMA placement.

    4. IO.LATENCY > IO.MAX FOR TRADING: Hard I/O limits (io.max) waste
       capacity when the capped workload is idle. io.latency specifies
       a target and only throttles competitors when needed -- ideal for
       latency-sensitive workloads that need burst capacity.

    5. DEFENSE IN DEPTH: Layer cpu.weight + cpu.max + io.latency +
       memory.max + PSI triggers. No single controller handles every
       failure mode. The combination ensures the trading engine is
       protected against CPU starvation, memory pressure, I/O contention,
       and runaway process counts simultaneously.
""")


# =============================================================================
# FURTHER READING
# =============================================================================
# - Linux kernel docs: Control Group v2 — authoritative reference for the
#   unified hierarchy, cpu.max/cpu.weight, io.max/io.latency/io.cost,
#   memory.max, and the per-cgroup *.pressure (PSI) files (Sections 1 & 4)
#   — https://docs.kernel.org/admin-guide/cgroup-v2.html
# - LWN: "psi: introduce psi monitor" — poll()-able PSI triggers that fire
#   when stall time crosses a threshold, the mechanism in Section 2 —
#   https://lwn.net/Articles/779106/
# - LWN: "The block I/O latency controller" — how io.latency throttles
#   peer cgroups with looser targets to protect a tight one (Section 4) —
#   https://lwn.net/Articles/758963/
# - LWN: "mm/demotion: Memory tiers and demotion" — the kernel memory-
#   tiering framework that demotes cold pages to CXL/PMEM instead of
#   swapping to disk (Section 3) — https://lwn.net/Articles/901205/
# =============================================================================
