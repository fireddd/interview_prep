#!/usr/bin/env python3
"""
Day 24 - NUMA (Non-Uniform Memory Access)
==========================================

Modern multi-socket servers have non-uniform memory access latency:
each CPU socket has its own local memory, and accessing memory attached
to another socket crosses an interconnect with measurable penalty.

CORE CONCEPTS
-------------

1. What is NUMA?

   In a Uniform Memory Access (UMA) system, all CPUs share a single
   memory bus and every address takes the same time to access.

   In a NUMA system, memory is physically distributed across "nodes"
   (typically one node per CPU socket). Each node has:
   - Local memory: fast access (~80-100 ns)
   - Remote memory: slower access via interconnect (~120-300 ns, 1.5-3x)

   The interconnect between sockets is Intel QPI/UPI or AMD Infinity
   Fabric. Each hop adds latency.

2. NUMA Topology

   +------------------+          +------------------+
   | Node 0           |   QPI/   | Node 1           |
   | +------+------+  |   UPI    | +------+------+  |
   | |Core 0|Core 1|  |  Inter-  | |Core 4|Core 5|  |
   | |Core 2|Core 3|  |  connect | |Core 6|Core 7|  |
   | +------+------+  |<========>| +------+------+  |
   | | L3 Cache     | |          | | L3 Cache     | |
   | +--------------+ |          | +--------------+ |
   | | Local DRAM   | |          | | Local DRAM   | |
   | | (fast: ~80ns)| |          | | (fast: ~80ns)| |
   | +--------------+ |          | +--------------+ |
   +------------------+          +------------------+
        |                              |
        | Remote access: ~150ns+       | Remote access: ~150ns+
        +------------------------------+

   Core 0 accessing Node 0 DRAM: ~80 ns  (local)
   Core 0 accessing Node 1 DRAM: ~150 ns (remote, crosses QPI/UPI)

3. Memory Allocation Policies

   a) Local Allocation (default):
      Memory allocated on the node where the thread is currently running.
      Best when threads stay on their node (CPU affinity).

   b) Bind (MPOL_BIND):
      Force allocation to specific node(s). Allocation fails (OOM) if
      those nodes are full. Used when you need guaranteed locality.

   c) Interleave (MPOL_INTERLEAVE):
      Round-robin pages across all (or specified) nodes. Averages out
      access latency. Good for data accessed by all nodes equally.

   d) Preferred (MPOL_PREFERRED):
      Try to allocate on a preferred node; fall back to others if full.
      Softer than bind - no OOM if preferred node is full.

4. Key System Calls and Tools

   numactl --hardware          Show NUMA topology
   numactl --membind=0 ./app   Bind memory to node 0
   numactl --cpunodebind=0     Bind CPUs to node 0
   numactl --interleave=all    Interleave across all nodes

   mbind(addr, len, mode, nodemask, ...):
     Set NUMA policy for a memory range.

   set_mempolicy(mode, nodemask, ...):
     Set default NUMA policy for the calling thread.

   get_mempolicy(): Query current policy.

   move_pages(): Migrate pages between NUMA nodes.

5. /sys Topology Interface (Linux)

   /sys/devices/system/node/          - List of NUMA nodes
   /sys/devices/system/node/node0/    - Node 0 details
     cpulist                          - CPUs on this node
     meminfo                          - Memory stats for this node
     distance                         - Distance to other nodes
   /sys/devices/system/node/node0/distance:
     "10 21"  => local=10, to node1=21 (relative latency units)

6. First-Touch Allocation Policy

   Physical memory pages are allocated on first ACCESS, not at
   mmap()/malloc() time. malloc() reserves virtual address space;
   the kernel only assigns a physical page (on a specific NUMA node)
   when the process first reads or writes that address, triggering a
   page fault. This is the "first-touch" policy.

   Why it matters:
   The thread that first touches a page determines which NUMA node
   owns it for the lifetime of that allocation. If the wrong thread
   touches it first, the page lives on the wrong node forever.

   THE DANGEROUS PATTERN (memory ends up on wrong node):

     // Main thread runs on node 0
     char *buf = malloc(HUGE_SIZE);   // Virtual only, no physical pages
     memset(buf, 0, HUGE_SIZE);       // FIRST TOUCH! All pages on node 0
     pthread_create(&t, NULL, worker, buf);
     set_affinity(t, node_1_cores);   // Worker pinned to node 1
     // Worker now accesses buf across interconnect -- every access
     // pays the 1.5-3x NUMA penalty because pages are on node 0

   THE CORRECT PATTERN (memory on the accessing node):

     pthread_create(&t, NULL, worker, NULL);
     // Inside worker:
     set_affinity(pthread_self(), node_1_cores);  // Pin first
     char *buf = malloc(HUGE_SIZE);                // Virtual only
     memset(buf, 0, HUGE_SIZE);   // FIRST TOUCH on node 1 -- correct!
     // Now buf's pages are local to the worker thread

   Fix patterns for existing code:

   a) numactl --interleave=all for process init, then switch to
      set_mempolicy(MPOL_BIND, node_mask) per-thread after pinning.
      This ensures init-phase allocations are spread evenly rather
      than all landing on node 0.

   b) Pre-fault with MAP_POPULATE in mmap() flags -- forces the
      kernel to allocate physical pages immediately, so they go on
      the calling thread's current node.

   c) Explicit per-thread memset after pinning: each worker thread
      zeros its own portion of a shared buffer after being pinned,
      so first-touch places pages on the correct node.

   d) mbind() after allocation: use MPOL_BIND with MPOL_MF_MOVE to
      migrate pages to the desired node (expensive but corrective).


HFT RELEVANCE
--------------
- Wrong NUMA node access = 1.5-3x memory latency penalty
- For an order book lookup that takes 200ns on local memory,
  remote access could add 100-200ns => potentially doubling latency
- Always pin trading threads AND their memory to the same NUMA node
- Use numactl --cpunodebind=N --membind=N ./trading_engine
- Network card IRQs should be handled by cores on the same node
  as the NIC's PCIe attachment (check /sys/class/net/eth0/device/numa_node)
- Huge pages + NUMA binding = optimal memory access pattern
- Monitor with numastat to detect remote access (numa_miss, numa_foreign)


INTERVIEW Q&A
-------------

Q: "What is NUMA and why does it matter for performance?"
A: NUMA means different memory regions have different access latencies
   depending on which CPU accesses them. In multi-socket servers, each
   socket has local DRAM (~80-100ns) and must cross an interconnect
   (QPI/UPI) to reach another socket's DRAM (~150-300ns). This 1.5-3x
   penalty matters enormously for latency-sensitive applications.
   A cache miss to remote DRAM can double an operation's latency.

Q: "What happens when a thread accesses memory on a remote NUMA node?"
A: The CPU issues a memory request. The memory controller detects the
   physical address belongs to another node and routes the request
   across the interconnect (QPI/UPI). The remote memory controller
   services it and sends data back. Total latency: ~150-300ns vs
   ~80-100ns local. The kernel tracks these events as numa_miss in
   /proc/vmstat. Additionally, interconnect bandwidth is shared among
   all cores, so heavy remote access can saturate the link.

Q: "How do you ensure NUMA-local memory allocation in a multi-socket system?"
A: Three complementary techniques:
   1) Pin threads to specific cores with sched_setaffinity() or
      taskset/numactl --cpunodebind
   2) Bind memory allocation to the same node with mbind() or
      numactl --membind
   3) Allocate memory AFTER pinning the thread (default local policy
      will allocate on the current node)
   Also: set IRQ affinity for NICs to cores on the same NUMA node as
   the NIC, use huge pages to reduce TLB misses, and monitor with
   numastat for any numa_miss events.

Q: "What is the first-touch NUMA allocation policy and why is it dangerous?"
A: Under first-touch, the kernel allocates a physical page on the NUMA
   node where the thread that first accesses (reads/writes) that virtual
   address is running -- not where malloc() was called, since malloc()
   only reserves virtual address space. The danger: if the main thread
   (on node 0) initializes a buffer with memset() before spawning
   worker threads pinned to node 1, all pages end up on node 0. Every
   access from the worker crosses the interconnect at 1.5-3x penalty.
   Fix: allocate and initialize memory AFTER pinning each thread to its
   target node, so first-touch places pages locally.

Q: "A developer malloc's a large buffer, memsets it, then spawns NUMA-
   pinned worker threads. What goes wrong and how do you fix it?"
A: All physical pages are faulted in during memset on the main thread's
   node (typically node 0). Workers on other nodes pay remote-access
   latency for every access. Three fixes:
   1) Move allocation + initialization into each worker AFTER pinning
      (let first-touch work correctly).
   2) Use numactl --interleave=all for the init phase, then switch to
      MPOL_BIND per thread (spreads pages across nodes).
   3) After pinning workers, have each worker memset its own portion
      of the shared buffer, triggering first-touch on the correct node.

Q: "How does MAP_POPULATE interact with NUMA first-touch policy?"
A: MAP_POPULATE in mmap() forces the kernel to pre-fault all pages
   immediately rather than lazily on first access. Combined with
   first-touch, this means pages are allocated on the node where the
   calling thread is currently running at mmap() time. This is useful
   when you want deterministic page placement -- pin the thread first,
   then mmap with MAP_POPULATE to guarantee all pages land on the
   local node. Without MAP_POPULATE, pages are faulted lazily and
   could end up on different nodes if the thread migrates between
   mmap() and first access.
"""

import os
import sys
import time
import struct
import subprocess
import multiprocessing
import ctypes


def demo_detect_numa_topology():
    """Demo 1: Detect NUMA topology - nodes, CPUs per node."""
    print("=" * 70)
    print("DEMO 1: Detect NUMA Topology")
    print("=" * 70)

    is_linux = sys.platform.startswith("linux")
    is_macos = sys.platform == "darwin"

    if is_linux:
        node_path = "/sys/devices/system/node"
        if os.path.exists(node_path):
            nodes = sorted([d for d in os.listdir(node_path) if d.startswith("node")])
            print(f"  NUMA nodes found: {len(nodes)}")

            for node in nodes:
                node_dir = os.path.join(node_path, node)

                # CPUs on this node
                cpulist_path = os.path.join(node_dir, "cpulist")
                if os.path.exists(cpulist_path):
                    with open(cpulist_path) as f:
                        cpus = f.read().strip()
                    print(f"\n  {node}:")
                    print(f"    CPUs: {cpus}")

                # Memory info
                meminfo_path = os.path.join(node_dir, "meminfo")
                if os.path.exists(meminfo_path):
                    with open(meminfo_path) as f:
                        for line in f:
                            if "MemTotal" in line or "MemFree" in line:
                                print(f"    {line.strip()}")

                # Distance to other nodes
                distance_path = os.path.join(node_dir, "distance")
                if os.path.exists(distance_path):
                    with open(distance_path) as f:
                        distances = f.read().strip()
                    print(f"    Distances: {distances}")
                    parts = distances.split()
                    if len(parts) > 1:
                        local = int(parts[0])
                        remote_min = min(int(x) for x in parts[1:])
                        print(f"    Local latency unit: {local}")
                        print(f"    Min remote latency unit: {remote_min}")
                        print(f"    Remote/local ratio: {remote_min/local:.1f}x")
        else:
            print("  /sys/devices/system/node not found")
            print("  This system may not expose NUMA topology via sysfs")
            # Try numactl
            try:
                result = subprocess.run(["numactl", "--hardware"],
                                        capture_output=True, text=True, timeout=5)
                if result.returncode == 0:
                    print("\n  numactl --hardware output:")
                    for line in result.stdout.strip().split("\n"):
                        print(f"    {line}")
            except (FileNotFoundError, subprocess.TimeoutExpired):
                print("  numactl not available")

    elif is_macos:
        print("  macOS does not expose NUMA topology via /sys")
        print("  Querying system info via sysctl:")

        cpu_count = multiprocessing.cpu_count()
        print(f"\n  CPU cores: {cpu_count}")

        try:
            result = subprocess.run(["sysctl", "-n", "hw.packages"],
                                    capture_output=True, text=True, timeout=5)
            if result.returncode == 0:
                sockets = int(result.stdout.strip())
                print(f"  CPU sockets (packages): {sockets}")
                if sockets > 1:
                    print(f"  Multi-socket system: likely NUMA")
                else:
                    print(f"  Single-socket system: UMA (uniform memory access)")
        except (FileNotFoundError, subprocess.TimeoutExpired, ValueError):
            print("  Could not determine socket count")

        try:
            result = subprocess.run(["sysctl", "-n", "hw.memsize"],
                                    capture_output=True, text=True, timeout=5)
            if result.returncode == 0:
                mem_bytes = int(result.stdout.strip())
                print(f"  Total memory: {mem_bytes // (1024**3)} GB")
        except (FileNotFoundError, subprocess.TimeoutExpired, ValueError):
            pass

        try:
            result = subprocess.run(["sysctl", "-n", "hw.cachelinesize"],
                                    capture_output=True, text=True, timeout=5)
            if result.returncode == 0:
                print(f"  Cache line size: {result.stdout.strip()} bytes")
        except (FileNotFoundError, subprocess.TimeoutExpired, ValueError):
            pass

        print(f"\n  Note: Apple Silicon Macs are single-socket UMA.")
        print(f"  NUMA matters on multi-socket Intel/AMD servers.")
    else:
        print(f"  Platform {sys.platform} - attempting generic detection")
        print(f"  CPU count: {multiprocessing.cpu_count()}")

    print()


def demo_memory_access_latency():
    """Demo 2: Measure/simulate local vs remote memory access latency."""
    print("=" * 70)
    print("DEMO 2: Memory Access Latency - Local vs Remote NUMA")
    print("=" * 70)

    # On a single-node system we simulate NUMA effects.
    # On a real multi-node system, this would use numactl to bind
    # memory to specific nodes and measure actual latency differences.

    array_size = 1024 * 1024  # 1M entries
    stride_local = 64         # Sequential-ish access (cache-friendly)
    stride_remote = 4096      # Strided access (simulates cross-node TLB misses)

    print(f"  Array size: {array_size} integers ({array_size * 8 // 1024} KB)")
    print(f"\n  Simulating NUMA effect via access patterns:")
    print(f"  'Local' = sequential stride ({stride_local} bytes) -> cache-friendly")
    print(f"  'Remote' = large stride ({stride_remote} bytes) -> cache-hostile")

    # Create array
    data = bytearray(array_size * 8)
    for i in range(0, len(data), 8):
        struct.pack_into("Q", data, i, i // 8)

    # "Local" access pattern: sequential (cache-friendly)
    iterations = 10
    total_local = 0
    for _ in range(iterations):
        start = time.perf_counter_ns()
        accesses = 0
        offset = 0
        while offset < len(data) - 8:
            val = struct.unpack_from("Q", data, offset)[0]
            offset += stride_local
            accesses += 1
        elapsed = time.perf_counter_ns() - start
        total_local += elapsed
    avg_local = total_local / iterations
    local_per_access = avg_local / accesses

    # "Remote" access pattern: strided (cache-hostile)
    total_remote = 0
    for _ in range(iterations):
        start = time.perf_counter_ns()
        accesses_r = 0
        offset = 0
        while offset < len(data) - 8:
            val = struct.unpack_from("Q", data, offset)[0]
            offset += stride_remote
            accesses_r += 1
        elapsed = time.perf_counter_ns() - start
        total_remote += elapsed
    avg_remote = total_remote / iterations
    remote_per_access = avg_remote / accesses_r

    print(f"\n  'Local' (sequential) access:")
    print(f"    Total time: {avg_local/1e6:.2f} ms")
    print(f"    Per access:  {local_per_access:.1f} ns ({accesses} accesses)")

    print(f"\n  'Remote' (strided) access:")
    print(f"    Total time: {avg_remote/1e6:.2f} ms")
    print(f"    Per access:  {remote_per_access:.1f} ns ({accesses_r} accesses)")

    ratio = remote_per_access / local_per_access if local_per_access > 0 else 0
    print(f"\n  Latency ratio (remote/local): {ratio:.2f}x")
    print(f"""
  On a real 2-socket NUMA system:
    Local DRAM access:  ~80-100 ns
    Remote DRAM access: ~150-300 ns  (1.5-3x penalty)

  The simulation above uses cache effects as a proxy:
    Sequential access hits L1/L2 cache -> low latency
    Strided access misses cache -> higher latency
    Real NUMA penalty is on top of cache miss penalty.
    """)


def demo_numa_allocation_policies():
    """Demo 3: Demonstrate NUMA allocation policies conceptually."""
    print("=" * 70)
    print("DEMO 3: NUMA Allocation Policies (Simulation)")
    print("=" * 70)

    import random

    num_nodes = 4
    pages_per_node = 100
    total_pages = 20

    class NUMASimulator:
        """Simulate NUMA memory allocation policies."""

        def __init__(self, num_nodes, pages_per_node):
            self.num_nodes = num_nodes
            self.pages_per_node = pages_per_node
            # Track allocated pages per node
            self.allocated = [0] * num_nodes

        def reset(self):
            self.allocated = [0] * self.num_nodes

        def allocate_local(self, current_node, num_pages):
            """Local policy: allocate on current node."""
            result = []
            for _ in range(num_pages):
                if self.allocated[current_node] < self.pages_per_node:
                    self.allocated[current_node] += 1
                    result.append(current_node)
                else:
                    # Fall back to any node with space
                    for n in range(self.num_nodes):
                        if self.allocated[n] < self.pages_per_node:
                            self.allocated[n] += 1
                            result.append(n)
                            break
            return result

        def allocate_bind(self, bind_node, num_pages):
            """Bind policy: allocate only on specified node."""
            result = []
            for _ in range(num_pages):
                if self.allocated[bind_node] < self.pages_per_node:
                    self.allocated[bind_node] += 1
                    result.append(bind_node)
                else:
                    result.append(-1)  # OOM on that node
            return result

        def allocate_interleave(self, num_pages, nodes=None):
            """Interleave: round-robin across nodes."""
            if nodes is None:
                nodes = list(range(self.num_nodes))
            result = []
            for i in range(num_pages):
                node = nodes[i % len(nodes)]
                if self.allocated[node] < self.pages_per_node:
                    self.allocated[node] += 1
                    result.append(node)
            return result

        def allocate_preferred(self, preferred_node, num_pages):
            """Preferred: try preferred node, fall back."""
            result = []
            for _ in range(num_pages):
                if self.allocated[preferred_node] < self.pages_per_node:
                    self.allocated[preferred_node] += 1
                    result.append(preferred_node)
                else:
                    for n in range(self.num_nodes):
                        if self.allocated[n] < self.pages_per_node:
                            self.allocated[n] += 1
                            result.append(n)
                            break
            return result

    sim = NUMASimulator(num_nodes, pages_per_node)

    # 1. Local allocation
    sim.reset()
    current_node = 1
    pages = sim.allocate_local(current_node, total_pages)
    print(f"  [1] LOCAL policy (thread on node {current_node}):")
    print(f"      Allocations: {pages}")
    print(f"      Per-node counts: {sim.allocated}")
    print(f"      All pages on local node: {all(p == current_node for p in pages)}")

    # 2. Bind allocation
    sim.reset()
    bind_node = 2
    pages = sim.allocate_bind(bind_node, total_pages)
    print(f"\n  [2] BIND policy (bound to node {bind_node}):")
    print(f"      Allocations: {pages}")
    print(f"      Per-node counts: {sim.allocated}")
    print(f"      All pages on bound node: {all(p == bind_node for p in pages)}")

    # 3. Interleave allocation
    sim.reset()
    pages = sim.allocate_interleave(total_pages)
    print(f"\n  [3] INTERLEAVE policy (round-robin across all nodes):")
    print(f"      Allocations: {pages}")
    print(f"      Per-node counts: {sim.allocated}")

    # 4. Preferred allocation
    sim.reset()
    pref_node = 0
    pages = sim.allocate_preferred(pref_node, total_pages)
    print(f"\n  [4] PREFERRED policy (prefer node {pref_node}):")
    print(f"      Allocations: {pages}")
    print(f"      Per-node counts: {sim.allocated}")

    # Calculate simulated access latencies
    print(f"\n  Simulated access latency comparison:")
    latencies = {0: 80, 1: 80, 2: 80, 3: 80}  # Local latency per node
    remote_penalty = {  # Latency from node i to node j
        (0, 1): 150, (0, 2): 200, (0, 3): 250,
        (1, 0): 150, (1, 2): 150, (1, 3): 200,
        (2, 0): 200, (2, 1): 150, (2, 3): 150,
        (3, 0): 250, (3, 1): 200, (3, 2): 150,
    }
    accessing_node = 0

    for policy, allocs in [("Local (node 0)", sim.allocate_local(0, total_pages)),
                           ("Interleave", sim.allocate_interleave(total_pages))]:
        sim.reset()
        total_lat = 0
        for page_node in allocs:
            if page_node == accessing_node:
                total_lat += latencies[page_node]
            else:
                total_lat += remote_penalty.get((accessing_node, page_node), 200)
        avg_lat = total_lat / len(allocs) if allocs else 0
        print(f"    {policy:25s}: avg latency = {avg_lat:.0f} ns/access")

    print(f"""
  KEY INSIGHT:
    Local policy is optimal when a thread accesses only its own data.
    Interleave is optimal when ALL threads access ALL data equally
    (averages out latency, avoids hotspots on one node).
    Bind is for guaranteed locality with strict failure semantics.
    """)


def demo_numa_statistics():
    """Demo 4: Show NUMA statistics and memory distribution."""
    print("=" * 70)
    print("DEMO 4: NUMA Statistics and Memory Distribution")
    print("=" * 70)

    is_linux = sys.platform.startswith("linux")

    if is_linux:
        # Read /proc/vmstat for NUMA-related counters
        vmstat_path = "/proc/vmstat"
        if os.path.exists(vmstat_path):
            print("  NUMA statistics from /proc/vmstat:")
            numa_stats = {}
            with open(vmstat_path) as f:
                for line in f:
                    if "numa" in line.lower():
                        parts = line.strip().split()
                        if len(parts) == 2:
                            numa_stats[parts[0]] = int(parts[1])
                            print(f"    {parts[0]:30s} = {int(parts[1]):>12,}")

            if numa_stats:
                hit = numa_stats.get("numa_hit", 0)
                miss = numa_stats.get("numa_miss", 0)
                total = hit + miss
                if total > 0:
                    print(f"\n    NUMA hit rate: {hit/total*100:.2f}%")
                    print(f"    NUMA miss rate: {miss/total*100:.2f}%")
                    if miss > 0:
                        print(f"\n    WARNING: {miss:,} remote allocations detected!")
                        print(f"    Consider binding threads and memory to same node.")
            else:
                print("    No NUMA stats found (single-node system?)")

        # Per-node memory info
        node_path = "/sys/devices/system/node"
        if os.path.exists(node_path):
            nodes = sorted([d for d in os.listdir(node_path) if d.startswith("node")])
            print(f"\n  Per-node memory distribution:")
            for node in nodes:
                meminfo = os.path.join(node_path, node, "meminfo")
                if os.path.exists(meminfo):
                    with open(meminfo) as f:
                        total_kb = free_kb = 0
                        for line in f:
                            if "MemTotal" in line:
                                total_kb = int(line.split()[-2])
                            elif "MemFree" in line:
                                free_kb = int(line.split()[-2])
                    used_kb = total_kb - free_kb
                    print(f"    {node}: total={total_kb//1024}MB  "
                          f"used={used_kb//1024}MB  free={free_kb//1024}MB  "
                          f"util={used_kb/total_kb*100:.1f}%" if total_kb else "")

        # Try numastat
        try:
            result = subprocess.run(["numastat"], capture_output=True, text=True, timeout=5)
            if result.returncode == 0:
                print(f"\n  numastat output:")
                for line in result.stdout.strip().split("\n"):
                    print(f"    {line}")
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass

    else:
        print(f"  Platform: {sys.platform} (NUMA stats not directly available)")
        print(f"\n  On macOS, NUMA is typically not applicable (single socket).")
        print(f"  Showing general memory statistics instead:")

        try:
            result = subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=5)
            if result.returncode == 0:
                print(f"\n  vm_stat output:")
                for line in result.stdout.strip().split("\n")[:10]:
                    print(f"    {line}")
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass

        print(f"""
  On a NUMA-aware Linux server, you would see:
    numa_hit:       allocations satisfied from local node
    numa_miss:      allocations that went to a remote node
    numa_foreign:   allocations intended for this node, served elsewhere
    local_node:     allocations on the node where the task ran
    other_node:     allocations on a different node

  A high numa_miss count indicates poor NUMA locality.
  Fix: pin threads with taskset/numactl, allocate after pinning.
        """)
    print()


def demo_numa_aware_threading():
    """Demo 5: NUMA-aware thread placement demonstration."""
    print("=" * 70)
    print("DEMO 5: NUMA-Aware Thread Placement")
    print("=" * 70)

    cpu_count = multiprocessing.cpu_count()
    is_linux = sys.platform.startswith("linux")

    print(f"  System has {cpu_count} CPUs")

    def memory_intensive_work(thread_id, cpu_id, result_dict):
        """Perform memory-intensive work, optionally pinned to a CPU."""
        # Try to set CPU affinity (Linux only)
        pinned = False
        if is_linux and cpu_id is not None:
            try:
                os.sched_setaffinity(0, {cpu_id})
                pinned = True
            except (AttributeError, OSError):
                pass

        # Allocate and access memory (allocated AFTER potential pinning)
        size = 512 * 1024  # 512 KB
        data = bytearray(size)

        # Write pattern
        start = time.perf_counter_ns()
        for i in range(0, size, 64):  # Touch every cache line
            data[i] = i & 0xFF
        write_time = time.perf_counter_ns() - start

        # Read pattern
        start = time.perf_counter_ns()
        total = 0
        for i in range(0, size, 64):
            total += data[i]
        read_time = time.perf_counter_ns() - start

        result_dict[thread_id] = {
            "cpu": cpu_id,
            "pinned": pinned,
            "write_ns": write_time,
            "read_ns": read_time,
            "total": total,
        }

    # Run threads with and without CPU pinning
    manager = multiprocessing.Manager()
    results = manager.dict()

    # Unpinned threads
    print("\n  [1] Unpinned threads (OS decides placement):")
    processes = []
    for i in range(min(4, cpu_count)):
        p = multiprocessing.Process(target=memory_intensive_work,
                                    args=(f"unpinned_{i}", None, results))
        processes.append(p)
        p.start()
    for p in processes:
        p.join()

    for key in sorted(results.keys()):
        if key.startswith("unpinned"):
            r = results[key]
            print(f"    Thread {key}: write={r['write_ns']/1e6:.2f}ms  "
                  f"read={r['read_ns']/1e6:.2f}ms  pinned={r['pinned']}")

    # Pinned threads (each to a different CPU)
    print(f"\n  [2] Pinned threads (bound to specific CPUs):")
    processes = []
    for i in range(min(4, cpu_count)):
        p = multiprocessing.Process(target=memory_intensive_work,
                                    args=(f"pinned_{i}", i, results))
        processes.append(p)
        p.start()
    for p in processes:
        p.join()

    for key in sorted(results.keys()):
        if key.startswith("pinned"):
            r = results[key]
            print(f"    Thread {key}: write={r['write_ns']/1e6:.2f}ms  "
                  f"read={r['read_ns']/1e6:.2f}ms  cpu={r['cpu']}  "
                  f"pinned={r['pinned']}")

    if is_linux:
        # Show how to detect NIC's NUMA node
        print(f"\n  [3] NIC NUMA node detection (for network-bound HFT):")
        net_path = "/sys/class/net"
        if os.path.exists(net_path):
            for iface in sorted(os.listdir(net_path)):
                numa_file = os.path.join(net_path, iface, "device", "numa_node")
                if os.path.exists(numa_file):
                    with open(numa_file) as f:
                        node = f.read().strip()
                    print(f"    {iface}: NUMA node {node}")
            print(f"\n    Pin network threads to same NUMA node as the NIC!")

    print(f"""
  NUMA-AWARE DEPLOYMENT CHECKLIST (HFT):
  =======================================
  1. Identify NUMA topology:  numactl --hardware
  2. Find NIC NUMA node:      cat /sys/class/net/eth0/device/numa_node
  3. Pin trading process:     numactl --cpunodebind=N --membind=N ./engine
  4. Pin IRQs to same node:   echo <cpumask> > /proc/irq/<irq>/smp_affinity
  5. Allocate huge pages on that node:
     echo 1024 > /sys/devices/system/node/nodeN/hugepages/.../nr_hugepages
  6. Monitor with:            numastat -c
  7. Verify no remote access: check numa_miss in /proc/vmstat
    """)


def demo_first_touch_allocation():
    """Demo 6: First-Touch NUMA Allocation - Dangerous vs Safe Patterns."""
    print("=" * 70)
    print("DEMO 6: First-Touch NUMA Allocation Policy")
    print("=" * 70)

    ALLOC_SIZE = 4 * 1024 * 1024   # 4 MB per worker
    NUM_WORKERS = 4
    ACCESS_ITERATIONS = 5

    def _worker_allocate_and_access(size, iterations):
        """Worker allocates its OWN memory, then accesses it.
        Under first-touch, pages land on this process's node."""
        data = bytearray(size)
        # First touch: memset equivalent -- pages faulted NOW
        for i in range(0, size, 4096):
            data[i] = 0xAA

        # Timed access pass (all pages local under first-touch)
        start = time.perf_counter_ns()
        for _ in range(iterations):
            s = 0
            for i in range(0, size, 64):   # stride by cache line
                s += data[i]
        elapsed = time.perf_counter_ns() - start
        return elapsed

    def _worker_access_preallocated(shared_buf, offset, length, iterations):
        """Worker accesses a slice of PARENT-allocated memory.
        Pages were first-touched by the parent -> remote node."""
        start = time.perf_counter_ns()
        for _ in range(iterations):
            s = 0
            for i in range(offset, offset + length, 64):
                s += shared_buf[i]
        elapsed = time.perf_counter_ns() - start
        return elapsed

    # ── Pattern A: DANGEROUS ── parent allocates + touches, children access
    print("\n  [A] DANGEROUS PATTERN: parent allocates, children access")
    print("      malloc -> memset -> fork workers -> workers access")
    print(f"      Buffer: {ALLOC_SIZE * NUM_WORKERS // 1024} KB total, "
          f"{ALLOC_SIZE // 1024} KB per worker")

    parent_buf = bytearray(ALLOC_SIZE * NUM_WORKERS)
    # Parent first-touches ALL pages (would land on parent's NUMA node)
    for i in range(0, len(parent_buf), 4096):
        parent_buf[i] = 0xBB

    chunk = ALLOC_SIZE
    dangerous_times = []

    # Use sequential simulation since sharing bytearray across
    # multiprocessing requires shared memory (we simulate the effect)
    for w in range(NUM_WORKERS):
        offset = w * chunk
        elapsed = _worker_access_preallocated(
            parent_buf, offset, chunk, ACCESS_ITERATIONS
        )
        dangerous_times.append(elapsed)
        print(f"      Worker {w}: access time = {elapsed / 1e6:.2f} ms  "
              f"(pages on PARENT node)")

    avg_dangerous = sum(dangerous_times) / len(dangerous_times)

    # ── Pattern B: SAFE ── each worker allocates + touches its own memory
    print("\n  [B] SAFE PATTERN: each worker allocates its own memory")
    print("      fork workers -> pin affinity -> malloc -> memset -> access")

    safe_times = []
    # Simulate with multiprocessing: child allocates its own buffer
    with multiprocessing.Pool(NUM_WORKERS) as pool:
        results = pool.starmap(
            _worker_allocate_and_access,
            [(ALLOC_SIZE, ACCESS_ITERATIONS)] * NUM_WORKERS,
        )

    for w, elapsed in enumerate(results):
        safe_times.append(elapsed)
        print(f"      Worker {w}: access time = {elapsed / 1e6:.2f} ms  "
              f"(pages on WORKER node)")

    avg_safe = sum(safe_times) / len(safe_times)

    # ── Comparison ──
    print(f"\n  RESULTS COMPARISON:")
    print(f"    Dangerous (parent-allocated):  avg {avg_dangerous / 1e6:.2f} ms")
    print(f"    Safe (worker-allocated):       avg {avg_safe / 1e6:.2f} ms")
    if avg_safe > 0:
        ratio = avg_dangerous / avg_safe
        print(f"    Ratio (dangerous / safe):      {ratio:.2f}x")
    print(f"""
  NOTE: On a single-socket machine the ratio will be ~1.0 because
  there is only one NUMA node. On a real multi-socket NUMA server:
    - Dangerous pattern: ~1.5-3x slower (cross-node access)
    - Safe pattern:      baseline (local access)

  THE FIX IN PRODUCTION CODE:
  ============================
  Dangerous (DON'T):
    buf = malloc(SIZE);
    memset(buf, 0, SIZE);           // all pages on node 0
    pthread_create(&t, worker);
    set_affinity(t, node1_cores);   // too late, pages on node 0

  Safe (DO):
    pthread_create(&t, worker);
    // inside worker:
    set_affinity(self, node1_cores); // pin FIRST
    buf = malloc(SIZE);
    memset(buf, 0, SIZE);            // first-touch on correct node

  Alternative fix (interleave during init):
    numactl --interleave=all ./app
    // or programmatically:
    set_mempolicy(MPOL_INTERLEAVE, all_nodes);
    buf = malloc(SIZE);
    memset(buf, 0, SIZE);           // pages spread across nodes
    set_mempolicy(MPOL_BIND, local_node);  // switch back per-thread
    """)


# ─────────────────────────────────────────────────────────────
# KEY TAKEAWAYS
# ─────────────────────────────────────────────────────────────
KEY_TAKEAWAYS = """
KEY TAKEAWAYS - NUMA
=====================

1. NUMA = Non-Uniform Memory Access. Each CPU socket has local DRAM
   (~80-100ns) and remote DRAM (~150-300ns, 1.5-3x slower).

2. Default "local" allocation works well IF threads are pinned to
   CPUs and allocate memory after being pinned.

3. Four policies: Local (default), Bind (strict), Interleave
   (round-robin), Preferred (soft hint). Choose based on access
   pattern.

4. numactl is the primary tool: --cpunodebind to pin CPUs,
   --membind to pin memory, --interleave for shared data.

5. Monitor NUMA health: numa_hit vs numa_miss in /proc/vmstat,
   numastat for per-node breakdown.

6. For HFT: Always co-locate thread + memory + NIC on the same
   NUMA node. A remote access penalty of 50-200ns can mean the
   difference between getting a fill and missing it.

7. Network card IRQ affinity must match the NUMA node of the
   trading thread -- check /sys/class/net/<iface>/device/numa_node.
"""

if __name__ == "__main__":
    print(__doc__)
    demo_detect_numa_topology()
    demo_memory_access_latency()
    demo_numa_allocation_policies()
    demo_numa_statistics()
    demo_numa_aware_threading()
    demo_first_touch_allocation()
    print(KEY_TAKEAWAYS)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Christoph Lameter, "NUMA: An Overview" (2013, ACM Queue 11(7)) --
#   locality, node distances, and memory policy. (acm.org may 403 bots)
#   https://queue.acm.org/detail.cfm?id=2513149
# - Kernel docs, "NUMA Memory Policy" -- mbind, set_mempolicy, first-touch,
#   and interleaving semantics.
#   https://docs.kernel.org/admin-guide/mm/numa_memory_policy.html
# - set_mempolicy(2) -- setting a thread's NUMA allocation policy in code.
#   https://man7.org/linux/man-pages/man2/set_mempolicy.2.html
# =============================================================================
