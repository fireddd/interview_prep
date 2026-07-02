"""
Exercise Day 24: NUMA Architecture
===================================

Non-Uniform Memory Access (NUMA) is a memory design where access time depends
on the memory location relative to the processor. In NUMA systems, each CPU
has fast "local" memory and slower "remote" memory attached to other CPUs.

For HFT systems, NUMA awareness is critical: a thread accessing remote memory
can see 1.5-3x higher latency, which directly impacts order-to-trade times.

Topics covered:
- NUMA topology detection
- Local vs remote memory access latency
- NUMA allocation policies (local, interleave, bind)
- Thread-to-memory affinity mapping
- Memory bandwidth estimation under NUMA
"""

import os
import sys
import time
import random
import platform
import subprocess
import threading
import struct
from collections import defaultdict
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# ============================================================
# QUIZ QUESTIONS (answers at bottom)
# ============================================================

# Q1: What does NUMA stand for?
# a) Non-Unified Memory Architecture
# b) Non-Uniform Memory Access
# c) Networked Unified Memory Allocation
# d) Non-Uniform Memory Allocation

# Q2: What is the typical ratio of remote-to-local memory access latency
#     on a modern two-socket NUMA system?
# a) 1.0x (no difference)
# b) 1.5x - 3x slower for remote
# c) 10x - 100x slower for remote
# d) Remote memory is inaccessible

# Q3: What does `numactl --interleave=all` do?
# a) Binds a process to a single NUMA node
# b) Disables NUMA and uses UMA mode
# c) Spreads memory allocations round-robin across all NUMA nodes
# d) Migrates all pages to the local node

# Q4: What is the default Linux NUMA memory allocation policy?
# a) Interleave across all nodes
# b) Bind to node 0
# c) Local allocation (allocate on the node where the thread runs)
# d) Random node selection

# Q5: Why must HFT systems be NUMA-aware?
# a) NUMA increases total memory capacity only
# b) Remote memory access adds unpredictable latency that impacts trade execution
# c) NUMA only matters for disk I/O performance
# d) NUMA is only relevant for systems with more than 64 cores

# ============================================================
# CODING EXERCISES
# ============================================================

# Exercise 1: NUMA Topology Detector
# Write a function that detects NUMA topology by reading:
#   - Linux: /sys/devices/system/node/
#   - macOS: system_profiler SPHardwareDataType
# Return a dict with node count, CPUs per node, and memory per node.
def exercise_1():
    """Detect NUMA topology of the current system."""
    pass


# Exercise 2: NUMA Memory Access Simulator
# Simulate a NUMA system with configurable local/remote latencies.
# Model N nodes, each with local memory. Measure throughput difference
# when a "thread" on node 0 accesses local vs remote memory.
def exercise_2():
    """Simulate NUMA local vs remote memory access patterns."""
    pass


# Exercise 3: NUMA Allocation Policies
# Implement three allocation policies in simulation:
#   - Local: always allocate on the requesting node
#   - Interleave: round-robin across all nodes
#   - Bind: force all allocations to a specific node
# Given a stream of allocation requests from different nodes,
# show where each page lands and compute average access latency.
def exercise_3():
    """Implement and compare NUMA allocation policies."""
    pass


# Exercise 4: NUMA-Aware Thread-to-Memory Mapper
# Given N threads and M NUMA nodes with known capacities,
# produce an optimal binding that minimizes remote memory access.
# Consider thread memory requirements and node capacities.
def exercise_4():
    """Map threads to NUMA nodes for optimal memory locality."""
    pass


# Exercise 5: NUMA Memory Bandwidth Estimator
# Estimate memory bandwidth by performing sequential and random
# memory accesses on arrays of different sizes. Compare throughput
# for access patterns that simulate local vs remote NUMA behavior.
def exercise_5():
    """Estimate memory bandwidth under different access patterns."""
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

# Quiz Answers:
# Q1: b) Non-Uniform Memory Access - the name reflects that memory access
#     time is non-uniform, depending on the physical distance between CPU
#     and memory.
#
# Q2: b) 1.5x - 3x slower for remote - on a typical two-socket Intel/AMD
#     server, remote NUMA access is about 1.5-3x the latency of local
#     access due to inter-socket interconnect (QPI/UPI/Infinity Fabric).
#
# Q3: c) Spreads memory allocations round-robin across all NUMA nodes -
#     interleave distributes pages across nodes, which averages out access
#     latency and avoids hotspots at the cost of losing locality benefits.
#
# Q4: c) Local allocation - by default, Linux uses "local" policy where
#     memory is allocated on the NUMA node where the faulting thread is
#     currently running (first-touch policy).
#
# Q5: b) Remote memory access adds unpredictable latency that impacts
#     trade execution - in HFT, even 50-100ns of extra latency from a
#     remote NUMA access can impact tick-to-trade times. Pinning threads
#     and memory to the same NUMA node is essential.


# Exercise 1 Solution:
def solution_1():
    """Detect NUMA topology of the current system."""
    topology = {
        "platform": platform.system(),
        "nodes": [],
        "total_nodes": 0,
    }

    if platform.system() == "Linux":
        node_base = "/sys/devices/system/node"
        if os.path.exists(node_base):
            node_dirs = sorted([
                d for d in os.listdir(node_base)
                if d.startswith("node") and d[4:].isdigit()
            ])
            topology["total_nodes"] = len(node_dirs)

            for node_dir in node_dirs:
                node_id = int(node_dir[4:])
                node_path = os.path.join(node_base, node_dir)
                node_info = {"id": node_id, "cpus": [], "memory_mb": 0}

                # Read CPUs for this node
                cpulist_path = os.path.join(node_path, "cpulist")
                if os.path.exists(cpulist_path):
                    with open(cpulist_path) as f:
                        cpulist_str = f.read().strip()
                    node_info["cpus"] = _parse_cpu_list(cpulist_str)

                # Read memory for this node
                meminfo_path = os.path.join(node_path, "meminfo")
                if os.path.exists(meminfo_path):
                    with open(meminfo_path) as f:
                        for line in f:
                            if "MemTotal" in line:
                                parts = line.split()
                                # Value is in kB
                                kb = int(parts[3])
                                node_info["memory_mb"] = kb // 1024
                                break

                topology["nodes"].append(node_info)
        else:
            # Single-node fallback
            topology["total_nodes"] = 1
            cpu_count = os.cpu_count() or 1
            topology["nodes"].append({
                "id": 0,
                "cpus": list(range(cpu_count)),
                "memory_mb": _get_linux_total_memory_mb(),
            })

    elif platform.system() == "Darwin":
        # macOS doesn't expose NUMA topology the same way
        # Use system_profiler for hardware info
        topology["total_nodes"] = 1  # macOS typically reports as UMA
        try:
            result = subprocess.run(
                ["sysctl", "-n", "hw.ncpu"],
                capture_output=True, text=True, timeout=5
            )
            cpu_count = int(result.stdout.strip())
        except Exception:
            cpu_count = os.cpu_count() or 1

        try:
            result = subprocess.run(
                ["sysctl", "-n", "hw.memsize"],
                capture_output=True, text=True, timeout=5
            )
            mem_bytes = int(result.stdout.strip())
            mem_mb = mem_bytes // (1024 * 1024)
        except Exception:
            mem_mb = 0

        topology["nodes"].append({
            "id": 0,
            "cpus": list(range(cpu_count)),
            "memory_mb": mem_mb,
        })
    else:
        topology["total_nodes"] = 1
        topology["nodes"].append({
            "id": 0,
            "cpus": list(range(os.cpu_count() or 1)),
            "memory_mb": 0,
        })

    # Print results
    print(f"NUMA Topology ({topology['platform']})")
    print(f"Total NUMA nodes: {topology['total_nodes']}")
    for node in topology["nodes"]:
        print(f"  Node {node['id']}: {len(node['cpus'])} CPUs, "
              f"{node['memory_mb']} MB memory")
        if len(node["cpus"]) <= 16:
            print(f"    CPUs: {node['cpus']}")
        else:
            print(f"    CPUs: {node['cpus'][:8]}...{node['cpus'][-4:]}")

    return topology


def _parse_cpu_list(cpulist_str):
    """Parse a CPU list string like '0-3,8-11' into a list of ints."""
    cpus = []
    if not cpulist_str:
        return cpus
    for part in cpulist_str.split(","):
        if "-" in part:
            start, end = part.split("-", 1)
            cpus.extend(range(int(start), int(end) + 1))
        else:
            cpus.append(int(part))
    return cpus


def _get_linux_total_memory_mb():
    """Read total memory from /proc/meminfo."""
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemTotal"):
                    return int(line.split()[1]) // 1024
    except Exception:
        pass
    return 0


# Exercise 2 Solution:
def solution_2():
    """Simulate NUMA local vs remote memory access patterns."""
    NUM_NODES = 4
    PAGES_PER_NODE = 1000
    LOCAL_LATENCY_NS = 80     # ~80ns local access
    REMOTE_LATENCY_NS = 200   # ~200ns remote access (1 hop)
    NUM_ACCESSES = 50000

    # Build simulated memory: dict of node_id -> list of page values
    memory = {}
    for node in range(NUM_NODES):
        memory[node] = [random.randint(0, 255) for _ in range(PAGES_PER_NODE)]

    def simulate_accesses(thread_node, target_node, num_accesses):
        """Simulate memory accesses and return total simulated latency."""
        total_latency_ns = 0
        checksum = 0
        for _ in range(num_accesses):
            page_idx = random.randint(0, PAGES_PER_NODE - 1)
            value = memory[target_node][page_idx]
            checksum += value

            if thread_node == target_node:
                total_latency_ns += LOCAL_LATENCY_NS
            else:
                total_latency_ns += REMOTE_LATENCY_NS

        return total_latency_ns, checksum

    print("NUMA Memory Access Simulation")
    print(f"Nodes: {NUM_NODES}, Pages/node: {PAGES_PER_NODE}")
    print(f"Local latency: {LOCAL_LATENCY_NS}ns, "
          f"Remote latency: {REMOTE_LATENCY_NS}ns")
    print(f"Accesses per test: {NUM_ACCESSES}")
    print()

    # Thread on node 0 accessing each node
    thread_node = 0
    for target in range(NUM_NODES):
        latency_ns, _ = simulate_accesses(thread_node, target, NUM_ACCESSES)
        avg_ns = latency_ns / NUM_ACCESSES
        throughput = NUM_ACCESSES / (latency_ns / 1e9)
        locality = "LOCAL" if target == thread_node else "REMOTE"
        print(f"  Thread@Node{thread_node} -> Memory@Node{target} [{locality}]: "
              f"avg={avg_ns:.0f}ns, throughput={throughput/1e6:.2f}M accesses/s")

    # Compare: all-local vs all-remote
    local_lat, _ = simulate_accesses(0, 0, NUM_ACCESSES)
    remote_lat, _ = simulate_accesses(0, 1, NUM_ACCESSES)
    ratio = remote_lat / local_lat
    print(f"\n  Remote/Local latency ratio: {ratio:.2f}x")
    print(f"  Throughput loss from remote access: "
          f"{(1 - local_lat/remote_lat) * 100:.1f}%")


# Exercise 3 Solution:
def solution_3():
    """Implement and compare NUMA allocation policies."""
    NUM_NODES = 4
    LOCAL_LATENCY_NS = 80
    REMOTE_LATENCY_NS = 200
    NUM_ALLOCATIONS = 100

    # Simulate allocation requests from random nodes
    requests = [(random.randint(0, NUM_NODES - 1), i)
                for i in range(NUM_ALLOCATIONS)]

    def policy_local(requests, num_nodes):
        """Allocate on the requesting node."""
        placements = []  # (request_node, allocated_node)
        for req_node, _ in requests:
            placements.append((req_node, req_node))
        return placements

    def policy_interleave(requests, num_nodes):
        """Round-robin across all nodes."""
        placements = []
        for i, (req_node, _) in enumerate(requests):
            alloc_node = i % num_nodes
            placements.append((req_node, alloc_node))
        return placements

    def policy_bind(requests, num_nodes, bind_node=0):
        """Force all allocations to a specific node."""
        placements = []
        for req_node, _ in requests:
            placements.append((req_node, bind_node))
        return placements

    def compute_avg_latency(placements):
        """Compute average access latency for the placements."""
        total = 0
        for req_node, alloc_node in placements:
            if req_node == alloc_node:
                total += LOCAL_LATENCY_NS
            else:
                total += REMOTE_LATENCY_NS
        return total / len(placements)

    def count_distribution(placements, num_nodes):
        """Count how many pages ended up on each node."""
        dist = defaultdict(int)
        for _, alloc_node in placements:
            dist[alloc_node] += 1
        return {n: dist.get(n, 0) for n in range(num_nodes)}

    print("NUMA Allocation Policy Comparison")
    print(f"Nodes: {NUM_NODES}, Allocations: {NUM_ALLOCATIONS}")
    print()

    policies = [
        ("Local", policy_local(requests, NUM_NODES)),
        ("Interleave", policy_interleave(requests, NUM_NODES)),
        ("Bind(node=0)", policy_bind(requests, NUM_NODES, bind_node=0)),
    ]

    for name, placements in policies:
        avg_lat = compute_avg_latency(placements)
        dist = count_distribution(placements, NUM_NODES)
        local_pct = sum(1 for r, a in placements if r == a) / len(placements) * 100
        print(f"  {name:20s}: avg_latency={avg_lat:.1f}ns, "
              f"local_hits={local_pct:.0f}%, distribution={dist}")

    print()
    print("Analysis:")
    print("  - Local policy: best latency but may cause imbalanced memory usage")
    print("  - Interleave: balanced distribution, averaged latency")
    print("  - Bind: worst for remote threads, best for threads on bind node")


# Exercise 4 Solution:
def solution_4():
    """Map threads to NUMA nodes for optimal memory locality."""
    class NUMAMapper:
        def __init__(self, num_nodes, node_capacities_mb):
            self.num_nodes = num_nodes
            self.node_capacities = list(node_capacities_mb)
            self.node_used = [0] * num_nodes
            self.assignments = {}  # thread_id -> node_id

        def assign_thread(self, thread_id, memory_required_mb, preferred_node=None):
            """Assign a thread to a NUMA node with sufficient capacity."""
            # Try preferred node first
            if preferred_node is not None:
                if self._can_fit(preferred_node, memory_required_mb):
                    return self._place(thread_id, preferred_node, memory_required_mb)

            # Find node with most free capacity
            best_node = None
            best_free = -1
            for n in range(self.num_nodes):
                free = self.node_capacities[n] - self.node_used[n]
                if free >= memory_required_mb and free > best_free:
                    best_node = n
                    best_free = free

            if best_node is not None:
                return self._place(thread_id, best_node, memory_required_mb)

            return None  # No node has enough capacity

        def _can_fit(self, node, mem_mb):
            return (self.node_capacities[node] - self.node_used[node]) >= mem_mb

        def _place(self, thread_id, node, mem_mb):
            self.assignments[thread_id] = node
            self.node_used[node] += mem_mb
            return node

        def report(self):
            print(f"\nNUMA Thread Mapping Report ({self.num_nodes} nodes)")
            for n in range(self.num_nodes):
                used = self.node_used[n]
                cap = self.node_capacities[n]
                threads = [t for t, nd in self.assignments.items() if nd == n]
                print(f"  Node {n}: {used}/{cap} MB used, "
                      f"threads: {threads}")
            unassigned = [t for t in range(max(self.assignments.keys()) + 1)
                          if t not in self.assignments]
            if unassigned:
                print(f"  Unassigned threads: {unassigned}")

    # Scenario: 4 NUMA nodes, 16GB each; 12 threads with varying memory needs
    mapper = NUMAMapper(
        num_nodes=4,
        node_capacities_mb=[16384, 16384, 16384, 16384]
    )

    threads = [
        (0, 4096, 0),   # Market data thread, 4GB, prefers node 0
        (1, 4096, 0),   # Market data thread, 4GB, prefers node 0
        (2, 8192, 1),   # Strategy engine, 8GB, prefers node 1
        (3, 8192, 1),   # Strategy engine, 8GB, prefers node 1
        (4, 2048, 2),   # Order router, 2GB, prefers node 2
        (5, 2048, 2),   # Order router, 2GB, prefers node 2
        (6, 6144, 3),   # Risk engine, 6GB, prefers node 3
        (7, 6144, 3),   # Risk engine, 6GB, prefers node 3
        (8, 4096, None), # Logger, 4GB, no preference
        (9, 2048, None), # Monitor, 2GB, no preference
        (10, 8192, 0),   # Overflow thread, 8GB, prefers node 0
        (11, 4096, None), # Aux thread, 4GB, no preference
    ]

    print("Assigning threads to NUMA nodes...")
    for tid, mem_mb, pref in threads:
        node = mapper.assign_thread(tid, mem_mb, pref)
        status = f"-> Node {node}" if node is not None else "-> FAILED (no capacity)"
        pref_str = f"(prefers {pref})" if pref is not None else "(no preference)"
        print(f"  Thread {tid:2d}: {mem_mb:5d}MB {pref_str:20s} {status}")

    mapper.report()


# Exercise 5 Solution:
def solution_5():
    """Estimate memory bandwidth under different access patterns."""
    ARRAY_SIZES = [1024, 4096, 16384, 65536, 262144, 1048576]
    ITERATIONS = 5

    def sequential_access(arr):
        """Sequential read through array."""
        total = 0
        for i in range(len(arr)):
            total += arr[i]
        return total

    def stride_access(arr, stride=64):
        """Strided access (simulates cache line skipping)."""
        total = 0
        i = 0
        while i < len(arr):
            total += arr[i]
            i += stride
        return total

    def random_access(arr, indices):
        """Random access (simulates cross-node / cache-unfriendly)."""
        total = 0
        for idx in indices:
            total += arr[idx]
        return total

    print("Memory Bandwidth Estimation")
    print(f"{'Size':>10s} {'Sequential':>14s} {'Stride-64':>14s} {'Random':>14s}")
    print("-" * 56)

    for size in ARRAY_SIZES:
        arr = list(range(size))
        random_indices = [random.randint(0, size - 1) for _ in range(size)]

        # Sequential
        times_seq = []
        for _ in range(ITERATIONS):
            start = time.perf_counter()
            sequential_access(arr)
            elapsed = time.perf_counter() - start
            times_seq.append(elapsed)
        avg_seq = sum(times_seq) / len(times_seq)
        bw_seq = (size * 8) / avg_seq / 1e6  # MB/s (8 bytes per int approx)

        # Stride
        times_stride = []
        for _ in range(ITERATIONS):
            start = time.perf_counter()
            stride_access(arr)
            elapsed = time.perf_counter() - start
            times_stride.append(elapsed)
        avg_stride = sum(times_stride) / len(times_stride)
        effective_accesses = size // 64
        bw_stride = (effective_accesses * 8) / avg_stride / 1e6

        # Random
        times_rand = []
        for _ in range(ITERATIONS):
            start = time.perf_counter()
            random_access(arr, random_indices)
            elapsed = time.perf_counter() - start
            times_rand.append(elapsed)
        avg_rand = sum(times_rand) / len(times_rand)
        bw_rand = (size * 8) / avg_rand / 1e6

        print(f"{size:>10d} {bw_seq:>11.1f}MB/s {bw_stride:>11.1f}MB/s "
              f"{bw_rand:>11.1f}MB/s")

    print()
    print("Note: Sequential access benefits from CPU prefetching and cache")
    print("locality (simulates local NUMA access). Random access suffers from")
    print("cache misses (simulates remote NUMA or cross-node access patterns).")
    print("In real NUMA systems, remote access adds interconnect latency on")
    print("top of cache miss penalties.")


if __name__ == "__main__":
    print("=" * 60)
    print("Day 24: NUMA Architecture")
    print("=" * 60)
    print("\n--- Solution 1: NUMA Topology Detector ---")
    solution_1()
    print("\n--- Solution 2: NUMA Memory Access Simulation ---")
    solution_2()
    print("\n--- Solution 3: NUMA Allocation Policies ---")
    solution_3()
    print("\n--- Solution 4: Thread-to-Memory Mapper ---")
    solution_4()
    print("\n--- Solution 5: Memory Bandwidth Estimator ---")
    solution_5()
