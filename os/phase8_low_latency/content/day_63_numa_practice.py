"""
Day 63: NUMA in Practice
=========================

Topics Covered:
    - NUMA architecture: why multi-socket servers have non-uniform memory access
    - NUMA topology detection: numactl --hardware, lscpu, /sys/devices/system/node
    - NUMA distance matrix: local vs remote access latency (1.0x local vs 1.5-2x remote)
    - Memory placement policies: numactl --membind, --preferred, --interleave
    - First-touch policy: memory allocated on the NUMA node where it's first accessed
    - Thread-to-node binding: ensuring threads and their data are co-located

Target Audience: HFT firm interviews (HRT, Jane Street, Jump Trading, Citadel)

=============================================================================
SECTION 1: NUMA ARCHITECTURE
=============================================================================

NUMA = Non-Uniform Memory Access. In multi-socket servers, each CPU socket
has its own directly attached memory. Accessing memory attached to the
local socket is FAST; accessing memory attached to a remote socket must
traverse an interconnect (QPI/UPI on Intel, Infinity Fabric on AMD) and
is SLOW -- typically 1.5x to 2x the latency.

Why does this matter for HFT?
    - A single cross-NUMA memory access adds 40-90 ns of latency
    - On a hot path processing 10M market data events/sec, that is
      400ms-900ms of cumulative overhead PER SECOND
    - The difference between local and remote NUMA access can be the
      difference between filling an order and missing it

ASCII DIAGRAM - 2-Socket NUMA Topology:

    NUMA NODE 0                              NUMA NODE 1
    ===========                              ===========

    +--------+--------+--------+             +--------+--------+--------+
    | Core 0 | Core 1 | Core 2 |  ...        | Core 8 | Core 9 |Core 10 |  ...
    +--------+--------+--------+             +--------+--------+--------+
         |        |        |                      |        |        |
    +----+--------+--------+----+            +----+--------+--------+----+
    |       L3 Cache (shared)   |            |       L3 Cache (shared)   |
    |         ~30 MB            |            |         ~30 MB            |
    +------------+--------------+            +-------------+-------------+
                 |                                         |
    +------------+--------------+            +-------------+-------------+
    |     Memory Controller 0   |            |     Memory Controller 1   |
    +------------+--------------+            +-------------+-------------+
                 |                                         |
    +------------+--------------+            +-------------+-------------+
    |   LOCAL MEMORY (DDR4/5)   |            |   LOCAL MEMORY (DDR4/5)   |
    |     64 GB - 256 GB        |            |     64 GB - 256 GB        |
    +------------+--------------+            +-------------+-------------+
                 |                                         |
                 |        QPI / UPI Interconnect           |
                 +=========================================+
                       ~40-90 ns additional latency
                       ~20-40 GB/s bandwidth

    LOCAL ACCESS (Core 0 -> Node 0 Memory):
        L3 miss -> Memory Controller 0 -> DRAM
        Latency: ~80-100 ns

    REMOTE ACCESS (Core 0 -> Node 1 Memory):
        L3 miss -> QPI/UPI -> Memory Controller 1 -> DRAM -> QPI/UPI back
        Latency: ~130-190 ns  (1.5x - 2x local!)

    BANDWIDTH IMPACT:
        Local bandwidth:  ~50-80 GB/s per socket
        Remote bandwidth: ~20-40 GB/s (shared QPI/UPI link)
        Remote access also CONTENDS with Node 1's local traffic


NUMA DISTANCE MATRIX:
    The kernel exposes a "distance" matrix quantifying relative access cost.
    A distance of 10 = local, higher = remote.

    Typical 2-socket Intel system:
    +--------+--------+--------+
    |        | Node 0 | Node 1 |
    +--------+--------+--------+
    | Node 0 |   10   |   21   |
    | Node 1 |   21   |   10   |
    +--------+--------+--------+

    Typical 4-socket AMD EPYC (with 8 NUMA nodes):
    +--------+------+------+------+------+------+------+------+------+
    |        |  N0  |  N1  |  N2  |  N3  |  N4  |  N5  |  N6  |  N7  |
    +--------+------+------+------+------+------+------+------+------+
    |   N0   |  10  |  12  |  12  |  12  |  32  |  32  |  32  |  32  |
    |   N1   |  12  |  10  |  12  |  12  |  32  |  32  |  32  |  32  |
    |   N2   |  12  |  12  |  10  |  12  |  32  |  32  |  32  |  32  |
    |   N3   |  12  |  12  |  12  |  10  |  32  |  32  |  32  |  32  |
    |   N4   |  32  |  32  |  32  |  32  |  10  |  12  |  12  |  12  |
    |   N5   |  32  |  32  |  32  |  32  |  12  |  10  |  12  |  12  |
    |   N6   |  32  |  32  |  32  |  32  |  12  |  12  |  10  |  12  |
    |   N7   |  32  |  32  |  32  |  32  |  12  |  12  |  12  |  10  |
    +--------+------+------+------+------+------+------+------+------+

    Distance 10 = local, 12 = same socket different die, 32 = cross-socket

=============================================================================
SECTION 2: FIRST-TOUCH MEMORY PLACEMENT POLICY
=============================================================================

Linux uses a FIRST-TOUCH policy by default for memory allocation:
    - malloc() / mmap() reserves VIRTUAL address space but does NOT
      allocate physical pages
    - The physical page is allocated on the NUMA node of the CPU that
      FIRST ACCESSES (reads or writes) the virtual page
    - This means: the thread that initializes memory determines which
      NUMA node it lives on

This is a TRAP for the unwary:

    WRONG PATTERN (common mistake):
        Thread 0 (on Node 0) allocates and initializes a large buffer
        Thread 1 (on Node 1) then processes the buffer
        -> All memory is on Node 0, Thread 1 pays remote penalty!

    RIGHT PATTERN:
        Thread 0 allocates the buffer (virtual only)
        Each thread initializes its OWN portion of the buffer
        -> Memory pages land on the node of the thread that touches them

    BEST PATTERN (explicit control):
        Use numactl --membind=1 to force allocation on a specific node
        Or use mbind() / set_mempolicy() syscalls for per-allocation control

=============================================================================
SECTION 3: MEMORY PLACEMENT COMMANDS
=============================================================================

numactl (Linux only) -- control NUMA policy for a process:

    numactl --hardware
        Show NUMA topology: nodes, CPUs, memory per node

    numactl --membind=0 ./my_program
        Force ALL memory allocations to Node 0

    numactl --preferred=1 ./my_program
        PREFER Node 1, but fall back to other nodes if full

    numactl --interleave=0,1 ./my_program
        Round-robin pages across Nodes 0 and 1 (good for
        data accessed equally by all nodes)

    numactl --cpunodebind=0 --membind=0 ./my_program
        Pin threads to Node 0 CPUs AND memory to Node 0
        -> Guarantees co-location (the HFT best practice)

    numastat -p <pid>
        Show per-node memory usage for a running process

    migratepages <pid> <from_node> <to_node>
        Move pages between nodes for a running process

=============================================================================
INTERVIEW Q&A
=============================================================================

INTERVIEW: Q: What is NUMA and why does it matter for HFT?
           A: NUMA (Non-Uniform Memory Access) is the memory architecture
              of multi-socket servers where each CPU socket has its own
              directly attached memory. Accessing local memory takes ~80-100ns,
              while accessing remote memory on another socket requires
              traversing the QPI/UPI interconnect and costs ~130-190ns --
              a 1.5-2x penalty. For HFT, this matters because:
              (1) Every nanosecond counts on the critical trading path.
              (2) A single remote NUMA access adds 40-90ns of latency.
              (3) On data-intensive workloads processing millions of events
              per second, cross-NUMA access can add hundreds of milliseconds
              of cumulative overhead. The fix is to co-locate threads and
              their data on the same NUMA node using numactl --cpunodebind
              and --membind, or programmatically via set_mempolicy()/mbind().

INTERVIEW: Q: Explain first-touch memory allocation policy.
           A: First-touch is Linux's default NUMA memory placement policy.
              When a process calls malloc(), the kernel only reserves virtual
              address space -- no physical memory is allocated yet. The
              physical page is placed on the NUMA node of the CPU core that
              FIRST accesses (reads or writes) that virtual page. This means
              if Thread A on Node 0 initializes a buffer, all pages land on
              Node 0 -- even if Thread B on Node 1 is the primary consumer.
              The correct pattern is to have each thread initialize its own
              portion of shared data, or use explicit placement with
              numactl --membind or the mbind() syscall. In HFT, this is
              critical: a common bug is initializing order book data on the
              wrong node, causing every lookup to pay the cross-NUMA penalty.

INTERVIEW: Q: How do you ensure a thread's memory is local to its NUMA node?
           A: Three approaches, in order of increasing control:
              (1) numactl --cpunodebind=N --membind=N: pins the entire
              process to Node N for both CPU and memory. Simple but coarse.
              (2) Per-thread binding: use pthread_setaffinity_np() to pin
              each thread to cores on a specific node, then use
              set_mempolicy(MPOL_BIND, node_mask) so that thread's
              allocations go to its local node.
              (3) Per-allocation binding: use mbind() on specific memory
              regions to control placement at page granularity. This is
              what HFT systems do for critical data structures like order
              books and ring buffers -- each is explicitly placed on the
              node where it will be accessed.
              Additionally, ensure first-touch initialization is done by
              the correct thread, and use numastat to verify placement.

INTERVIEW: Q: What's the latency penalty for cross-NUMA memory access?
           A: On typical Intel Xeon 2-socket systems with QPI/UPI:
              - Local DRAM access: ~80-100ns
              - Remote DRAM access: ~130-190ns
              - Penalty: ~50-90ns per access (1.5-2x ratio)
              On AMD EPYC with multiple dies per socket:
              - Same die: ~80-90ns
              - Different die, same socket: ~100-120ns
              - Cross-socket: ~150-200ns
              The penalty is not just latency -- remote accesses also
              consume interconnect bandwidth (~20-40 GB/s shared), which
              can create contention and amplify the penalty under load.
              In an HFT order book with millions of lookups per second,
              even 50ns extra per access adds up to 50ms per million
              lookups -- an eternity in trading.
"""

import array
import ctypes
import ctypes.util
import multiprocessing
import os
import platform
import struct
import subprocess
import sys
import threading
import time

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo simulates NUMA topology and memory placement using Python
# threads and arrays. In production C/C++, you would use libnuma,
# mbind(), set_mempolicy(), and numa_alloc_onnode() instead.
# The GIL serializes threads, masking real concurrency bugs.
# See the C/C++ pseudocode section at the end for the real implementation.
# ============================================================================

# =============================================================================
# PLATFORM DETECTION
# =============================================================================

IS_MACOS = platform.system() == "Darwin"
IS_LINUX = platform.system() == "Linux"
IS_ARM64 = platform.machine() in ("arm64", "aarch64")
IS_X86_64 = platform.machine() in ("x86_64", "AMD64")


# =============================================================================
# DEMO 1: Detect NUMA Topology
# =============================================================================

def demo_1_detect_topology():
    """
    Detect NUMA topology of the current system.

    On Linux: reads /sys/devices/system/node/ to discover NUMA nodes,
    their CPUs, and memory. Also tries numactl --hardware and lscpu.

    On macOS: uses sysctl to read CPU and memory info. macOS does not
    expose NUMA topology to userspace (even on Apple Silicon with
    efficiency/performance cores, it presents as UMA).

    On single-node systems, explains what a multi-node system looks like.
    """
    print("\n[1] System Information:")
    print(f"    Platform:     {platform.system()} {platform.machine()}")
    print(f"    CPU count:    {multiprocessing.cpu_count()} logical CPUs")
    print(f"    Python:       {sys.version.split()[0]}")

    numa_nodes = {}

    if IS_LINUX:
        # --- Method 1: Read /sys/devices/system/node ---
        node_base = "/sys/devices/system/node"
        if os.path.isdir(node_base):
            print(f"\n[2] Reading NUMA topology from {node_base}/")

            # Discover nodes
            node_dirs = sorted([
                d for d in os.listdir(node_base)
                if d.startswith("node") and d[4:].isdigit()
            ])

            for node_dir in node_dirs:
                node_id = int(node_dir[4:])
                node_path = os.path.join(node_base, node_dir)
                node_info = {"id": node_id}

                # Read CPUs for this node
                cpulist_path = os.path.join(node_path, "cpulist")
                if os.path.isfile(cpulist_path):
                    with open(cpulist_path) as f:
                        node_info["cpulist"] = f.read().strip()

                # Read memory for this node
                meminfo_path = os.path.join(node_path, "meminfo")
                if os.path.isfile(meminfo_path):
                    mem_total = 0
                    mem_free = 0
                    with open(meminfo_path) as f:
                        for line in f:
                            if "MemTotal" in line:
                                parts = line.split()
                                mem_total = int(parts[-2])  # kB
                            elif "MemFree" in line:
                                parts = line.split()
                                mem_free = int(parts[-2])
                    node_info["mem_total_mb"] = mem_total // 1024
                    node_info["mem_free_mb"] = mem_free // 1024

                numa_nodes[node_id] = node_info

            # Display results
            if numa_nodes:
                print(f"    Found {len(numa_nodes)} NUMA node(s):\n")
                print(f"    {'Node':<8} {'CPUs':<25} {'Total (MB)':>12} "
                      f"{'Free (MB)':>12}")
                print(f"    {'-'*8} {'-'*25} {'-'*12} {'-'*12}")
                for nid in sorted(numa_nodes):
                    info = numa_nodes[nid]
                    cpus = info.get("cpulist", "N/A")
                    total = info.get("mem_total_mb", 0)
                    free = info.get("mem_free_mb", 0)
                    print(f"    Node {nid:<4} {cpus:<25} {total:>12,} "
                          f"{free:>12,}")
            else:
                print("    No NUMA nodes found in /sys/devices/system/node/")

        # --- Method 2: Try numactl --hardware ---
        print(f"\n[3] Attempting numactl --hardware:")
        try:
            result = subprocess.run(
                ["numactl", "--hardware"],
                capture_output=True, text=True, timeout=5,
            )
            if result.returncode == 0:
                for line in result.stdout.strip().split("\n"):
                    print(f"    {line}")
            else:
                print(f"    numactl returned error: {result.stderr.strip()}")
        except FileNotFoundError:
            print("    numactl not installed. Install with: "
                  "apt-get install numactl")
        except subprocess.TimeoutExpired:
            print("    numactl timed out")

        # --- Method 3: Try lscpu for NUMA info ---
        print(f"\n[4] NUMA info from lscpu:")
        try:
            result = subprocess.run(
                ["lscpu"],
                capture_output=True, text=True, timeout=5,
            )
            if result.returncode == 0:
                for line in result.stdout.strip().split("\n"):
                    if any(kw in line.lower() for kw in
                           ["numa", "socket", "core", "thread", "node"]):
                        print(f"    {line.strip()}")
        except FileNotFoundError:
            print("    lscpu not available")
        except subprocess.TimeoutExpired:
            print("    lscpu timed out")

    elif IS_MACOS:
        print(f"\n[2] macOS NUMA Information:")
        print("    macOS presents a UMA (Uniform Memory Access) model to")
        print("    userspace, even on Apple Silicon which has P/E cores.")
        print("    There is no /sys/devices/system/node/ equivalent.\n")

        # Read CPU info via sysctl
        sysctl_keys = [
            "hw.ncpu",
            "hw.physicalcpu",
            "hw.logicalcpu",
            "hw.memsize",
            "hw.cachelinesize",
            "hw.l1dcachesize",
            "hw.l2cachesize",
            "hw.l3cachesize",
            "machdep.cpu.brand_string",
        ]

        print("    Relevant sysctl values:")
        for key in sysctl_keys:
            try:
                result = subprocess.run(
                    ["sysctl", "-n", key],
                    capture_output=True, text=True, timeout=2,
                )
                if result.returncode == 0:
                    val = result.stdout.strip()
                    # Convert byte values to human-readable
                    if key in ("hw.memsize", "hw.l1dcachesize",
                               "hw.l2cachesize", "hw.l3cachesize"):
                        try:
                            bytes_val = int(val)
                            if bytes_val >= 1024 * 1024 * 1024:
                                val = f"{val} ({bytes_val // (1024**3)} GB)"
                            elif bytes_val >= 1024 * 1024:
                                val = f"{val} ({bytes_val // (1024**2)} MB)"
                            elif bytes_val >= 1024:
                                val = f"{val} ({bytes_val // 1024} KB)"
                        except ValueError:
                            pass
                    print(f"      {key}: {val}")
            except (FileNotFoundError, subprocess.TimeoutExpired):
                pass

        # Detect Apple Silicon P/E core topology (not NUMA, but related)
        if IS_ARM64:
            print("\n    Apple Silicon Core Topology:")
            for key in ["hw.perflevel0.logicalcpu", "hw.perflevel0.name",
                         "hw.perflevel1.logicalcpu", "hw.perflevel1.name"]:
                try:
                    result = subprocess.run(
                        ["sysctl", "-n", key],
                        capture_output=True, text=True, timeout=2,
                    )
                    if result.returncode == 0:
                        print(f"      {key}: {result.stdout.strip()}")
                except (FileNotFoundError, subprocess.TimeoutExpired):
                    pass
            print("\n    Note: P-cores and E-cores share the same memory")
            print("    controller. Apple Silicon is UMA, not NUMA.")

    else:
        print(f"\n[2] Platform {platform.system()} -- NUMA detection "
              f"not implemented")

    # --- Show what the topology SHOULD look like on a real HFT server ---
    if len(numa_nodes) <= 1:
        print(f"\n[5] This system has {max(len(numa_nodes), 1)} NUMA node "
              f"(UMA / single-socket).")
        print("    On a typical HFT trading server (2-socket Intel Xeon):")
        print("""
    $ numactl --hardware
    available: 2 nodes (0-1)
    node 0 cpus: 0 1 2 3 4 5 6 7 16 17 18 19 20 21 22 23
    node 0 size: 131072 MB
    node 0 free: 120450 MB
    node 1 cpus: 8 9 10 11 12 13 14 15 24 25 26 27 28 29 30 31
    node 1 size: 131072 MB
    node 1 free: 119800 MB
    node distances:
    node   0   1
      0:  10  21
      1:  21  10

    The key numbers:
      - 2 nodes with 16 logical CPUs each (8 physical + HT)
      - 128 GB RAM per node (256 GB total)
      - Distance 10 = local, 21 = remote (~2.1x relative cost)
    """)


# =============================================================================
# DEMO 2: NUMA Distance Matrix
# =============================================================================

def demo_2_distance_matrix():
    """
    Show or simulate the NUMA distance matrix.

    On Linux: reads /sys/devices/system/node/nodeN/distance for real data.
    On any platform: displays reference distance matrices for common
    server configurations and explains what the numbers mean.
    """
    real_matrix = {}

    if IS_LINUX:
        node_base = "/sys/devices/system/node"
        if os.path.isdir(node_base):
            node_dirs = sorted([
                d for d in os.listdir(node_base)
                if d.startswith("node") and d[4:].isdigit()
            ])

            for node_dir in node_dirs:
                node_id = int(node_dir[4:])
                dist_path = os.path.join(node_base, node_dir, "distance")
                if os.path.isfile(dist_path):
                    with open(dist_path) as f:
                        distances = [int(x) for x in f.read().split()]
                    real_matrix[node_id] = distances

    if real_matrix:
        num_nodes = len(real_matrix)
        print(f"\n[1] LIVE NUMA Distance Matrix ({num_nodes} nodes):\n")
        # Header
        header = "    Node  " + "".join(f"  {i:>4}" for i in range(num_nodes))
        print(header)
        print("    " + "-" * (len(header) - 4))
        for nid in sorted(real_matrix):
            dists = real_matrix[nid]
            row = f"      {nid}:  " + "".join(f"  {d:>4}" for d in dists)
            print(row)

        # Analyze the matrix
        local_dist = real_matrix[0][0]
        max_dist = max(max(dists) for dists in real_matrix.values())
        ratio = max_dist / local_dist if local_dist > 0 else 0

        print(f"\n    Local distance:  {local_dist}")
        print(f"    Max distance:    {max_dist}")
        print(f"    Worst-case ratio: {ratio:.1f}x")
        print(f"    Estimated latency penalty: "
              f"~{int((ratio - 1) * 80)}-{int((ratio - 1) * 100)}ns")
    else:
        print("\n[1] No live NUMA distance data available (single-node system).")

    # --- Reference matrices for common server configs ---
    print("\n[2] Reference NUMA Distance Matrices:\n")

    # 2-socket Intel Xeon
    print("    2-Socket Intel Xeon (Cascade Lake / Ice Lake):")
    print("    +---------+--------+--------+")
    print("    |         | Node 0 | Node 1 |")
    print("    +---------+--------+--------+")
    print("    | Node 0  |   10   |   21   |")
    print("    | Node 1  |   21   |   10   |")
    print("    +---------+--------+--------+")
    print("    Ratio: 21/10 = 2.1x -> Remote access ~2x slower")
    print("    Absolute: ~80ns local, ~170ns remote\n")

    # 4-socket Intel
    print("    4-Socket Intel Xeon (Skylake-SP):")
    print("    +---------+------+------+------+------+")
    print("    |         |  N0  |  N1  |  N2  |  N3  |")
    print("    +---------+------+------+------+------+")
    print("    |   N0    |  10  |  21  |  21  |  31  |")
    print("    |   N1    |  21  |  10  |  31  |  21  |")
    print("    |   N2    |  21  |  31  |  10  |  21  |")
    print("    |   N3    |  31  |  21  |  21  |  10  |")
    print("    +---------+------+------+------+------+")
    print("    Two hop levels: direct neighbor (21) vs diagonal (31)")
    print("    N0->N3 must traverse TWO QPI links -> 3.1x penalty\n")

    # AMD EPYC (NPS4 mode)
    print("    AMD EPYC 7003 (Milan) - NPS4 mode (4 NUMA nodes per socket):")
    print("    Same-die: 10, Cross-die same-socket: 12, Cross-socket: 32")
    print("    -> Cross-socket penalty: 3.2x\n")

    # --- Interpreting the numbers ---
    print("[3] How to Read the Distance Matrix:")
    print("""
    - Distance 10 = LOCAL access (baseline, fastest)
    - Distance 12-15 = Same socket, different die (AMD chiplet)
    - Distance 20-21 = Direct cross-socket (1 QPI/UPI hop)
    - Distance 30-31 = Indirect cross-socket (2+ hops)
    - Distance 40+ = Very distant (4+ socket systems)

    The ratio (remote/local) predicts the latency multiplier:
      distance 21 / distance 10 = 2.1x latency ratio
      If local access = 80ns, remote = 80 * 2.1 = ~168ns

    IMPORTANT: These distances are RELATIVE, not absolute nanoseconds.
    Actual latency depends on memory technology, frequency, and load.

    HFT RULE OF THUMB:
      Always keep threads and their data on the SAME NUMA node.
      The cost of getting this wrong:
        - 1 remote access:  ~50-90ns penalty
        - 1M remote accesses: ~50-90ms penalty
        - Per-packet processing with remote data: hundreds of us added
    """)


# =============================================================================
# DEMO 3: Local vs Remote Memory Access Benchmark
# =============================================================================

def demo_3_local_vs_remote_bench():
    """
    Benchmark memory access patterns that simulate local vs remote NUMA
    access characteristics.

    Even on a single-node system, we can demonstrate the CONCEPT by
    comparing sequential (cache-friendly) vs strided (cache-hostile)
    access patterns. Strided access that misses L3 cache approximates
    the behavior of remote NUMA access where data is not local.

    On a real multi-NUMA system, the strided pattern would be even
    slower due to interconnect latency on top of cache misses.
    """
    # --- Setup: create a large array that exceeds L3 cache ---
    # Typical L3 cache is 16-36 MB. We use 64 MB to guarantee misses.
    array_size = 16 * 1024 * 1024  # 16M integers = 64 MB at 4 bytes each
    iterations = 5

    print(f"\n[1] Allocating {array_size * 4 / (1024*1024):.0f} MB array "
          f"({array_size:,} 32-bit integers)...")

    # Use array module for compact memory layout (like C array)
    data = array.array('i', range(array_size))

    print(f"    Array allocated. Running {iterations} iterations each...\n")

    # --- Pattern 1: Sequential access (simulates LOCAL NUMA access) ---
    # Sequential access is cache-line friendly. Each 64-byte cache line
    # holds 16 integers. Prefetchers can predict sequential patterns.
    # This is analogous to accessing memory on the LOCAL NUMA node
    # where the memory controller is directly attached.

    sequential_times = []
    stride = 1
    count = min(array_size, 4 * 1024 * 1024)  # 4M accesses

    for iteration in range(iterations):
        total = 0
        start = time.perf_counter_ns()
        for i in range(0, count, stride):
            total += data[i]
        elapsed = time.perf_counter_ns() - start
        sequential_times.append(elapsed)

    seq_avg_ns = sum(sequential_times) / len(sequential_times)
    seq_per_access = seq_avg_ns / count

    # --- Pattern 2: Strided access (simulates REMOTE NUMA access) ---
    # Large stride defeats prefetchers and causes cache misses on every
    # access. Each access goes to a different cache line. This is
    # analogous to accessing memory on a REMOTE NUMA node where each
    # access must traverse the interconnect.

    strided_times = []
    # Stride of 16 integers = 64 bytes = 1 cache line
    # This ensures every access is a NEW cache line
    cache_line_stride = 16
    strided_count = count // cache_line_stride

    for iteration in range(iterations):
        total = 0
        start = time.perf_counter_ns()
        for i in range(0, strided_count * cache_line_stride, cache_line_stride):
            total += data[i]
        elapsed = time.perf_counter_ns() - start
        strided_times.append(elapsed)

    strided_avg_ns = sum(strided_times) / len(strided_times)
    strided_per_access = strided_avg_ns / strided_count

    # --- Pattern 3: Random access (simulates WORST CASE cross-NUMA) ---
    # Random access defeats all prefetching and caching. On a NUMA
    # system with interleaved allocation, ~50% of accesses would be
    # remote. This simulates the worst-case scenario.

    import random
    random.seed(42)
    random_count = min(strided_count, 500_000)
    indices = [random.randint(0, array_size - 1) for _ in range(random_count)]

    random_times = []
    for iteration in range(iterations):
        total = 0
        start = time.perf_counter_ns()
        for idx in indices:
            total += data[idx]
        elapsed = time.perf_counter_ns() - start
        random_times.append(elapsed)

    random_avg_ns = sum(random_times) / len(random_times)
    random_per_access = random_avg_ns / random_count

    # --- Results ---
    print(f"    {'Pattern':<30} {'Total (ms)':>12} {'ns/access':>12} "
          f"{'Ratio':>8}")
    print(f"    {'-'*30} {'-'*12} {'-'*12} {'-'*8}")

    baseline = seq_per_access if seq_per_access > 0 else 1

    patterns = [
        ("Sequential (local analog)", seq_avg_ns, seq_per_access, count),
        ("Cache-line stride (remote)", strided_avg_ns, strided_per_access,
         strided_count),
        ("Random (worst case)", random_avg_ns, random_per_access,
         random_count),
    ]

    for name, total_ns, per_ns, cnt in patterns:
        ratio = per_ns / baseline
        print(f"    {name:<30} {total_ns/1e6:>12.2f} {per_ns:>12.1f} "
              f"{ratio:>7.1f}x")

    print(f"""
    INTERPRETATION:
    ---------------
    - Sequential access benefits from hardware prefetching and cache
      line spatial locality. This is what LOCAL NUMA access looks like.

    - Strided access (1 cache line apart) defeats the prefetcher and
      causes an L3 miss on every access. On a NUMA system, these misses
      would go to REMOTE memory, adding interconnect latency.

    - Random access is the WORST case: no prefetching, no spatial
      locality, and on NUMA, random distribution across nodes.

    ON A REAL 2-SOCKET NUMA SYSTEM:
      Sequential local:  ~3-5 ns/access   (L1/L2 hits)
      Sequential remote: ~5-8 ns/access   (prefetcher helps, but remote)
      Cache-miss local:  ~80-100 ns/access (L3 miss -> local DRAM)
      Cache-miss remote: ~130-190 ns/access (L3 miss -> remote DRAM)
      Random remote:     ~150-200+ ns/access (worst case)

    The NUMA penalty is ON TOP of the cache miss penalty.
    """)


# =============================================================================
# DEMO 4: Memory Placement Concepts
# =============================================================================

def demo_4_memory_placement():
    """
    Demonstrate memory placement concepts: first-touch policy, explicit
    binding, and interleaving. Shows the numactl commands and their
    programmatic equivalents.

    Since most developer machines are single-node, this demo explains the
    concepts with concrete examples and shows what happens on real servers.
    """
    print("\n[1] First-Touch Policy Demonstration:\n")

    # Simulate first-touch with threads
    num_threads = 4
    chunk_size = 1024 * 1024  # 1M integers per thread
    total_size = num_threads * chunk_size

    # Allocate shared buffer (virtual only -- no physical pages yet)
    shared_buffer = array.array('i', [0]) * total_size

    touch_results = {}
    lock = threading.Lock()

    def initialize_chunk(thread_id, buf, start, count):
        """Each thread initializes its own chunk -- first-touch policy
        would place these pages on the thread's NUMA node."""
        t_start = time.perf_counter_ns()

        # First touch: write to each page (4096 bytes = 1024 integers)
        page_stride = 1024  # touch one int per page
        pages_touched = 0
        for i in range(start, start + count, page_stride):
            buf[i] = thread_id
            pages_touched += 1

        elapsed = time.perf_counter_ns() - t_start

        with lock:
            touch_results[thread_id] = {
                "pages_touched": pages_touched,
                "elapsed_ns": elapsed,
                "ns_per_page": elapsed / max(pages_touched, 1),
                "start_index": start,
                "end_index": start + count,
            }

    # Launch threads to initialize their chunks
    threads = []
    for tid in range(num_threads):
        start_idx = tid * chunk_size
        t = threading.Thread(
            target=initialize_chunk,
            args=(tid, shared_buffer, start_idx, chunk_size),
        )
        threads.append(t)

    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # Show results
    print(f"    {'Thread':<10} {'Pages':<10} {'Range':<25} "
          f"{'Time (ms)':>10} {'ns/page':>10}")
    print(f"    {'-'*10} {'-'*10} {'-'*25} {'-'*10} {'-'*10}")

    for tid in sorted(touch_results):
        r = touch_results[tid]
        range_str = f"[{r['start_index']:>8,} - {r['end_index']:>8,})"
        print(f"    Thread {tid:<4} {r['pages_touched']:<10} "
              f"{range_str:<25} {r['elapsed_ns']/1e6:>10.2f} "
              f"{r['ns_per_page']:>10.0f}")

    print("""
    On a NUMA system, each thread's pages would be placed on the NUMA node
    where that thread is running. If Thread 0 runs on Node 0 and Thread 2
    runs on Node 1, their respective memory chunks would be local to their
    nodes -- exactly what we want for performance.

    THE FIRST-TOUCH TRAP:
    If a SINGLE thread initializes the entire buffer before spawning worker
    threads, ALL pages land on one node. Then worker threads on other nodes
    pay the remote penalty for every access.
    """)

    # --- Show numactl commands ---
    print("[2] Memory Placement Commands (Linux numactl):\n")

    commands = [
        ("numactl --membind=0 ./trading_engine",
         "Force ALL memory to Node 0.\n"
         "         Use when: single-threaded app, all data fits in one node."),
        ("numactl --preferred=0 ./trading_engine",
         "PREFER Node 0, fall back to others if Node 0 is full.\n"
         "         Use when: mostly local access, but need overflow capacity."),
        ("numactl --interleave=0,1 ./trading_engine",
         "Round-robin pages across nodes.\n"
         "         Use when: data accessed equally by all nodes (shared hash "
         "table)."),
        ("numactl --cpunodebind=0 --membind=0 ./trading_engine",
         "Pin CPUs to Node 0 AND memory to Node 0.\n"
         "         Use when: HFT hot path -- GUARANTEES co-location."),
        ("numactl --physcpubind=0-7 --membind=0 ./market_data",
         "Pin to specific physical CPUs 0-7 AND memory to Node 0.\n"
         "         Use when: need exact core assignment for latency isolation."),
    ]

    for cmd, explanation in commands:
        print(f"    $ {cmd}")
        print(f"         {explanation}\n")

    # --- Programmatic equivalents ---
    print("[3] Programmatic NUMA Control (C/Linux):\n")
    print("""    // set_mempolicy -- set default memory policy for current thread
    #include <numaif.h>

    // Bind all future allocations to Node 0
    unsigned long nodemask = 1UL << 0;  // Node 0
    set_mempolicy(MPOL_BIND, &nodemask, sizeof(nodemask) * 8);

    // Allocate -- this goes to Node 0 regardless of first-touch
    void *buf = malloc(64 * 1024 * 1024);

    // mbind -- control placement of specific memory region
    mbind(buf, size, MPOL_BIND, &nodemask, max_node + 2, MPOL_MF_MOVE);
    // MPOL_MF_MOVE: migrate existing pages to the target node

    // numa_alloc_onnode -- convenience wrapper
    #include <numa.h>
    void *local_buf = numa_alloc_onnode(size, 0);  // Allocate on Node 0

    // Move pages of a running process
    // migrate_pages(pid, old_nodes, new_nodes)
    """)

    # --- Check current system's NUMA memory stats ---
    if IS_LINUX:
        print("[4] Current NUMA Memory Statistics:")
        try:
            result = subprocess.run(
                ["numastat"],
                capture_output=True, text=True, timeout=5,
            )
            if result.returncode == 0:
                for line in result.stdout.strip().split("\n"):
                    print(f"    {line}")
            else:
                print("    numastat not available")
        except (FileNotFoundError, subprocess.TimeoutExpired):
            print("    numastat not installed (apt-get install numactl)")

        # Also check /proc/self/numa_maps for this process
        numa_maps = "/proc/self/numa_maps"
        if os.path.isfile(numa_maps):
            print(f"\n    First 10 lines of {numa_maps}:")
            with open(numa_maps) as f:
                for i, line in enumerate(f):
                    if i >= 10:
                        print("    ...")
                        break
                    print(f"    {line.rstrip()}")
    else:
        print("[4] NUMA memory statistics not available on this platform.")
        print("    On Linux, use: numastat, numastat -p <pid>, "
              "cat /proc/<pid>/numa_maps")


# =============================================================================
# DEMO 5: NUMA-Aware Application Design Pattern
# =============================================================================

def demo_5_numa_aware_design():
    """
    Demonstrate a NUMA-aware application design pattern suitable for HFT.

    Key principles:
    1. Per-node data structures -- each NUMA node has its own copy
    2. Thread-to-node affinity -- threads are pinned to specific nodes
    3. First-touch initialization -- each thread initializes its own data
    4. Minimal cross-node communication -- use per-node queues

    This demo simulates a NUMA-aware market data processing pipeline:
    - Node 0: receives raw market data, processes feed A
    - Node 1: processes feed B
    - Each node has its own order book copy (local memory)
    - Cross-node updates are batched to minimize interconnect traffic
    """
    print("\n[1] NUMA-Aware Market Data Architecture:\n")
    print("""
    +================================================================+
    |                    NUMA-AWARE TRADING SYSTEM                    |
    +================================================================+
    |                                                                 |
    |  NODE 0 (Cores 0-7)              NODE 1 (Cores 8-15)           |
    |  ==================              ==================            |
    |                                                                 |
    |  +------------------+            +------------------+           |
    |  | Market Data Recv |            | Market Data Recv |           |
    |  | (Feed A)         |            | (Feed B)         |           |
    |  +--------+---------+            +--------+---------+           |
    |           |                               |                     |
    |           v                               v                     |
    |  +--------+---------+            +--------+---------+           |
    |  | Order Book       |            | Order Book       |           |
    |  | (LOCAL copy)     |            | (LOCAL copy)     |           |
    |  | - Node 0 memory  |            | - Node 1 memory  |           |
    |  +--------+---------+            +--------+---------+           |
    |           |                               |                     |
    |           v                               v                     |
    |  +--------+---------+            +--------+---------+           |
    |  | Strategy Engine  |            | Strategy Engine  |           |
    |  | (Node 0 thread)  |            | (Node 1 thread)  |           |
    |  +--------+---------+            +--------+---------+           |
    |           |                               |                     |
    |           +-------> Batched <-------------+                     |
    |                     Cross-Node                                  |
    |                     Updates                                     |
    |                        |                                        |
    |                        v                                        |
    |              +---------+---------+                              |
    |              | Order Router      |                              |
    |              | (dedicated core)  |                              |
    |              +-------------------+                              |
    +================================================================+
    """)

    # --- Simulate per-node data structures ---
    print("[2] Per-Node Data Structure Pattern:\n")

    class PerNodeOrderBook:
        """Simulates a per-NUMA-node order book.
        In production, each instance would be allocated with
        numa_alloc_onnode() and accessed only by threads pinned
        to that node."""

        def __init__(self, node_id, num_symbols):
            self.node_id = node_id
            self.num_symbols = num_symbols
            # Simulate order book data (bids/asks per symbol)
            # In production: flat arrays for cache efficiency
            self.bids = array.array('d', [0.0]) * num_symbols
            self.asks = array.array('d', [0.0]) * num_symbols
            self.update_count = 0
            self.init_thread = threading.current_thread().name

        def update(self, symbol_idx, bid, ask):
            """Update a symbol's BBO. Only called from the local node's thread."""
            self.bids[symbol_idx] = bid
            self.asks[symbol_idx] = ask
            self.update_count += 1

        def stats(self):
            return {
                "node": self.node_id,
                "symbols": self.num_symbols,
                "updates": self.update_count,
                "init_thread": self.init_thread,
            }

    # Simulate 2 NUMA nodes with per-node order books
    num_symbols = 10_000
    num_updates_per_node = 100_000
    node_books = {}
    node_results = {}
    lock = threading.Lock()

    def node_worker(node_id, num_syms, num_updates):
        """Simulates a NUMA-node-pinned worker thread.
        In production: pinned with pthread_setaffinity_np() and
        memory bound with set_mempolicy(MPOL_BIND)."""

        # First-touch: this thread allocates AND initializes the book
        # -> On NUMA, pages land on this thread's node
        book = PerNodeOrderBook(node_id, num_syms)

        # Simulate market data processing
        import random
        rng = random.Random(node_id)

        start = time.perf_counter_ns()
        for _ in range(num_updates):
            sym = rng.randint(0, num_syms - 1)
            bid = 100.0 + rng.random()
            ask = bid + 0.01
            book.update(sym, bid, ask)
        elapsed = time.perf_counter_ns() - start

        with lock:
            node_books[node_id] = book
            node_results[node_id] = {
                "elapsed_ns": elapsed,
                "updates": num_updates,
                "ns_per_update": elapsed / num_updates,
                "updates_per_sec": num_updates / (elapsed / 1e9),
            }

    # Launch one thread per simulated NUMA node
    threads = []
    for nid in range(2):
        t = threading.Thread(
            target=node_worker,
            args=(nid, num_symbols, num_updates_per_node),
            name=f"Node-{nid}-Worker",
        )
        threads.append(t)

    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # Display results
    print(f"    Simulated {num_symbols:,} symbols, "
          f"{num_updates_per_node:,} updates per node:\n")
    print(f"    {'Node':<8} {'Updates':>10} {'Time (ms)':>12} "
          f"{'ns/update':>12} {'Updates/sec':>15}")
    print(f"    {'-'*8} {'-'*10} {'-'*12} {'-'*12} {'-'*15}")

    for nid in sorted(node_results):
        r = node_results[nid]
        print(f"    Node {nid:<4} {r['updates']:>10,} "
              f"{r['elapsed_ns']/1e6:>12.2f} "
              f"{r['ns_per_update']:>12.1f} "
              f"{r['updates_per_sec']:>15,.0f}")

    print(f"\n    Book stats:")
    for nid in sorted(node_books):
        s = node_books[nid].stats()
        print(f"      Node {s['node']}: {s['updates']:,} updates, "
              f"initialized by {s['init_thread']}")

    # --- Cross-node communication pattern ---
    print(f"\n[3] Cross-Node Communication (Batching Pattern):\n")
    print("""    WRONG: Per-update cross-node notification
    -----------------------------------------------
    for each market data update:
        update_local_book(update)
        notify_remote_node(update)     # <- Cross-NUMA EVERY update!
                                       # 100-200ns penalty * millions = disaster

    RIGHT: Batched cross-node sync
    -----------------------------------------------
    batch = []
    for each market data update:
        update_local_book(update)
        batch.append(update)
        if len(batch) >= BATCH_SIZE:   # e.g., every 100 updates
            flush_to_remote(batch)      # One cross-NUMA transfer
            batch.clear()

    BEST: Lock-free SPSC ring buffer per node pair
    -----------------------------------------------
    // Producer (Node 0) writes to ring buffer in Node 0 memory
    // Consumer (Node 1) polls the ring buffer
    // Only the READ pointer crosses NUMA boundary (1 cache line)
    // Data stays in Node 0 memory -- consumer does remote reads
    // but they are sequential and prefetchable
    """)

    # --- NUMA-aware launch script ---
    print("[4] Production Launch Commands:\n")
    print("""    # Pin market data handler to Node 0
    $ numactl --cpunodebind=0 --membind=0 ./market_data_handler

    # Pin strategy engine to Node 1
    $ numactl --cpunodebind=1 --membind=1 ./strategy_engine

    # Pin with specific cores for maximum isolation
    $ taskset -c 2,3 numactl --membind=0 ./feed_handler_a
    $ taskset -c 4,5 numactl --membind=0 ./feed_handler_b
    $ taskset -c 10,11 numactl --membind=1 ./strategy_engine

    # Verify placement at runtime
    $ numastat -p $(pidof trading_engine)
    $ cat /proc/$(pidof trading_engine)/numa_maps | head

    # Check for cross-NUMA traffic (perf counters)
    $ perf stat -e node-load-misses,node-store-misses ./trading_engine

    # Monitor NUMA balance decisions
    $ cat /proc/sys/kernel/numa_balancing
    # DISABLE for HFT (kernel migration adds jitter):
    $ echo 0 > /proc/sys/kernel/numa_balancing
    """)

    # --- CPU affinity demonstration ---
    print("[5] Thread Affinity (Python os.sched_setaffinity):\n")

    if hasattr(os, "sched_getaffinity"):
        # Linux
        current_affinity = os.sched_getaffinity(0)
        print(f"    Current process CPU affinity: {sorted(current_affinity)}")
        print(f"    Number of available CPUs: {len(current_affinity)}")

        # Show how to set affinity
        print("""
    # Python thread affinity (Linux only):
    import os
    os.sched_setaffinity(0, {0, 1, 2, 3})  # Pin to cores 0-3 (Node 0)

    # C equivalent (more control):
    cpu_set_t cpuset;
    CPU_ZERO(&cpuset);
    CPU_SET(0, &cpuset);  // Core 0
    CPU_SET(1, &cpuset);  // Core 1
    pthread_setaffinity_np(thread, sizeof(cpuset), &cpuset);
        """)
    elif IS_MACOS:
        print("    macOS does not support sched_setaffinity().")
        print("    Use thread affinity tags (Mach API) for SUGGESTIONS:")
        print("""
    # macOS thread affinity (advisory, not binding):
    #include <mach/thread_policy.h>
    thread_affinity_policy_data_t policy = { .affinity_tag = 1 };
    thread_policy_set(mach_thread_self(),
                      THREAD_AFFINITY_POLICY,
                      (thread_policy_t)&policy,
                      THREAD_AFFINITY_POLICY_COUNT);

    # Note: macOS scheduler treats these as HINTS, not hard constraints.
    # For true CPU pinning, Linux is the production platform for HFT.
        """)
    else:
        print("    CPU affinity API not available on this platform.")


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("  DAY 63: NUMA IN PRACTICE")
    print(f"  Platform: {platform.system()} {platform.machine()}")
    print(f"  Python:   {sys.version.split()[0]}")
    print(f"  CPUs:     {multiprocessing.cpu_count()} logical")
    print("=" * 60)

    demos = [
        ("Demo 1: Detect NUMA Topology", demo_1_detect_topology),
        ("Demo 2: NUMA Distance Matrix", demo_2_distance_matrix),
        ("Demo 3: Local vs Remote Access Benchmark",
         demo_3_local_vs_remote_bench),
        ("Demo 4: Memory Placement Concepts", demo_4_memory_placement),
        ("Demo 5: NUMA-Aware Application Design", demo_5_numa_aware_design),
    ]

    for i, (name, func) in enumerate(demos, 1):
        print("\n" + "=" * 60)
        print(f"  {name}")
        print("=" * 60)
        try:
            func()
        except Exception as e:
            print(f"\n  ERROR in {name}: {e}")
            import traceback
            traceback.print_exc()
            print()

    # =========================================================================
    # KEY TAKEAWAYS
    # =========================================================================
    print("\n" + "=" * 60)
    print("  KEY TAKEAWAYS FOR HFT INTERVIEWS")
    print("=" * 60)
    print("""
  1. NUMA BASICS: Multi-socket servers have non-uniform memory access.
     Each socket has local memory (~80-100ns) and remote memory on other
     sockets (~130-190ns). The penalty is 1.5-2x latency and reduced
     bandwidth for cross-socket access.

  2. FIRST-TOUCH TRAP: Linux allocates physical pages on the NUMA node
     where memory is FIRST ACCESSED, not where it is allocated. If one
     thread initializes all data, it all lands on one node. Fix: have
     each thread initialize its own data, or use explicit placement.

  3. CO-LOCATE THREADS AND DATA: Use numactl --cpunodebind=N --membind=N
     to guarantee threads run on the same node as their memory. This is
     the single most important NUMA optimization for HFT.

  4. DISABLE NUMA BALANCING: The kernel's automatic page migration
     (numa_balancing) adds unpredictable latency spikes. HFT systems
     disable it: echo 0 > /proc/sys/kernel/numa_balancing

  5. PER-NODE DATA STRUCTURES: Replicate critical data structures
     (order books, symbol tables) per NUMA node. Each node's copy is
     in local memory. Cross-node updates are batched to minimize
     interconnect traffic.

  6. MONITOR AND VERIFY: Use numastat, /proc/pid/numa_maps, and
     perf stat -e node-load-misses to verify that memory placement
     matches your intent. Wrong NUMA placement is a silent performance
     killer -- everything works, just 2x slower.

  7. DISTANCE MATRIX: Read /sys/devices/system/node/nodeN/distance
     or numactl --hardware to understand your system's topology.
     Distance 10 = local, 21+ = remote. Plan your thread-to-core
     mapping around this matrix.
""")


# =============================================================================
# FURTHER READING
# =============================================================================
# - Kernel docs, "NUMA Memory Policy" — MPOL_BIND / _PREFERRED /
#   _INTERLEAVE and the first-touch allocation rule.
#   https://docs.kernel.org/admin-guide/mm/numa_memory_policy.html
# - numactl(8) — the command that drives --membind / --cpunodebind /
#   --interleave and prints the node distance matrix (--hardware).
#   https://man7.org/linux/man-pages/man8/numactl.8.html
# - Ulrich Drepper, "What Every Programmer Should Know About Memory" (2007) —
#   the cache/interconnect basis for NUMA tuning (Part 5 covers NUMA).
#   https://www.akkadia.org/drepper/cpumemory.pdf
# =============================================================================
