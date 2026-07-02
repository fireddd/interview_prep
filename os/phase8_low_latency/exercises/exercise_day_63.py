#!/usr/bin/env python3
"""
Exercise -- Day 63: NUMA in Practice
======================================
Phase 8: Low Latency

Focus: NUMA architecture and memory locality, local vs remote access latency,
       NUMA distance matrices, first-touch placement policy, numactl commands,
       thread-to-node binding, per-node data structures, cross-NUMA traffic
       minimization, and disabling numa_balancing for HFT workloads.

Prerequisites: os, time, threading, random, collections
"""

import os
import time
import threading
import random
import collections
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
|              DAY 63 QUIZ: NUMA IN PRACTICE                           |
+======================================================================+

Q1. Why is the first-touch memory placement policy a trap for HFT apps?

    A) First-touch is slow because it requires a system call per allocation
    B) Under first-touch, pages land on the node of the thread that first
       writes them. If one init thread zeroes all data, every page lands
       on that thread's node -- workers on other nodes pay 100% remote cost
    C) First-touch only affects mmap'd memory, not heap allocations
    D) First-touch always places pages on node 0

Q2. Given this distance matrix:
         node0  node1  node2  node3
    node0:  10    21     31     21
    node1:  21    10     21     31
    Which pair has the WORST inter-node latency?

    A) Node 0 and Node 1 (distance 21)
    B) Node 0 and Node 2 (distance 31)
    C) Node 1 and Node 2 (distance 21)
    D) Node 2 and Node 3 (distance 21)

Q3. What is the difference between numactl --cpunodebind and --membind?

    A) They are synonyms -- both bind a process to a specific node
    B) --cpunodebind restricts which CPUs a process runs on;
       --membind restricts where memory pages are allocated.
       They control orthogonal resources and should be used together
    C) --cpunodebind is for threads; --membind is for processes
    D) --membind overrides --cpunodebind, so only one can be active

Q4. Why do HFT systems disable automatic numa_balancing?

    A) NUMA balancing uses too much CPU time for scanning
    B) It periodically unmaps pages to detect access patterns, causing
       minor faults (~1-5us) and migrations (~10-50us) at unpredictable
       intervals -- latency spikes that can exceed the entire HFT budget
    C) NUMA balancing conflicts with hugepages
    D) NUMA balancing only works with cgroups v2

Q5. If an HFT loop does 10,000 memory accesses per update at 100K
    updates/sec, what is the per-update cost of 50% remote accesses
    (local=90ns, remote=160ns)?

    A) Negligible -- under 1ns total per update
    B) ~500us extra per update
    C) 5000 remote accesses * 70ns penalty = 350us extra per update,
       meaning every trade decision arrives 350us late
    D) The penalty is only 10ns total per update
"""

QUIZ_ANSWERS = """
Q1: B -- Linux first-touch places pages on the faulting thread's node.
    Single-thread init causes all pages on one node; fix with per-thread
    init or numactl --interleave during initialization.

Q2: B -- Distance 31 (node 0 <-> node 2) means 2 QPI/UPI hops. Distance
    10 = local, 21 = 1 hop. Always co-locate communicating threads on
    nodes with the lowest distance.

Q3: B -- --cpunodebind controls CPU scheduling, --membind controls page
    allocation. Use both: "numactl --cpunodebind=0 --membind=0 ./app"
    guarantees 100% local memory access.

Q4: B -- numa_balancing unmaps pages to build heatmaps, then migrates
    them. Each event is 1-50us of unpredictable jitter. HFT disables
    it (echo 0 > /proc/sys/kernel/numa_balancing) and uses explicit
    placement via numactl/mbind().

Q5: C -- 5000 * 70ns = 350us per update. At 100K updates/sec, that is
    35 seconds of cumulative overhead per second of wall time for the
    remote accesses alone -- consistently losing to competitors with
    proper NUMA placement.
"""

# =============================================================================
# EXERCISE 1: NUMA Topology Simulator
# =============================================================================
"""
Build a NUMATopology class: num_nodes, cpus_per_node, memory_per_node_mb,
optional distance_matrix. Auto-generate ring distances if none given
(local=10, 1-hop=21, 2-hop=31). Methods: get_distance(n1,n2),
get_local_cpus(node), is_local(cpu,node), get_node_for_cpu(cpu),
describe(). Test with 2-socket and 4-socket configs.
"""
def exercise_1(): pass

# =============================================================================
# EXERCISE 2: First-Touch Policy Simulator
# =============================================================================
"""
Model N pages, track which NUMA node each is placed on via first-touch.
Scenario A (WRONG): thread 0 inits ALL pages, then each node's thread
accesses its range -- count remote accesses. Scenario B (RIGHT): each
thread inits its own range. Print comparison of remote-access ratios.
"""
def exercise_2(): pass

# =============================================================================
# EXERCISE 3: NUMA-Aware Memory Access Cost Calculator
# =============================================================================
"""
Given num_accesses per op, ops/sec, local_latency_ns, remote_latency_ns,
compare OPTIMAL (100% local), NAIVE (50/50), WORST (100% remote).
Compute per-op latency, overhead vs optimal, daily cumulative overhead.
"""
def exercise_3(): pass

# =============================================================================
# EXERCISE 4: Per-Node Data Structure Pattern
# =============================================================================
"""
PerNodeOrderBook: replicated order book per NUMA node. Local updates are
lock-free, cross-node sync is batched every N updates. Compare throughput
against a NaiveSharedOrderBook with a global lock and remote accesses.
"""
def exercise_4(): pass

# =============================================================================
# EXERCISE 5: NUMA Placement Advisor
# =============================================================================
"""
Given a NUMATopology and threads with memory_regions [(region_id, access_count)]
and affinities, recommend: which node each thread goes on, which node each
region goes on, expected local ratio, savings vs random, numactl commands.
"""
def exercise_5(): pass

# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    print("=" * 70)
    print("SOLUTION 1: NUMA Topology Simulator")
    print("=" * 70)

    class NUMATopology:
        def __init__(self, num_nodes, cpus_per_node, mem_mb, distance_matrix=None):
            self.num_nodes = num_nodes
            self.cpus_per_node = cpus_per_node
            self.mem_mb = mem_mb
            self.dist = distance_matrix or self._ring_distances()
            self.node_cpus = {n: list(range(n*cpus_per_node, (n+1)*cpus_per_node))
                              for n in range(num_nodes)}
            self.cpu_to_node = {c: n for n, cpus in self.node_cpus.items() for c in cpus}

        def _ring_distances(self):
            m = []
            for i in range(self.num_nodes):
                row = []
                for j in range(self.num_nodes):
                    hops = min(abs(i-j), self.num_nodes - abs(i-j))
                    row.append(10 if hops == 0 else 10 + hops * 10 + 1)
                m.append(row)
            return m

        def get_distance(self, n1, n2): return self.dist[n1][n2]
        def get_local_cpus(self, node): return list(self.node_cpus[node])
        def is_local(self, cpu, node): return self.cpu_to_node.get(cpu) == node
        def get_node_for_cpu(self, cpu): return self.cpu_to_node.get(cpu, -1)

        def describe(self):
            print(f"\n  {self.num_nodes} nodes, {self.cpus_per_node} CPUs/node, "
                  f"{self.mem_mb}MB/node, {self.num_nodes*self.cpus_per_node} total CPUs")
            for n in range(self.num_nodes):
                c = self.node_cpus[n]
                print(f"    Node {n}: CPUs {c[0]}-{c[-1]}")
            print("  Distance Matrix:")
            hdr = "         " + "  ".join(f"n{n}" for n in range(self.num_nodes))
            print(f"  {hdr}")
            for i in range(self.num_nodes):
                row = "  ".join(f"{self.dist[i][j]:3d}" for j in range(self.num_nodes))
                print(f"    n{i}: {row}")

    print("\n--- 2-Socket ---")
    t2 = NUMATopology(2, 12, 65536, [[10,21],[21,10]])
    t2.describe()
    print(f"  CPU 0 local to node 0: {t2.is_local(0,0)}, dist 0->1: {t2.get_distance(0,1)}")

    print("\n--- 4-Socket ---")
    t4 = NUMATopology(4, 16, 131072, [[10,21,31,21],[21,10,21,31],[31,21,10,21],[21,31,21,10]])
    t4.describe()
    print(f"  CPU 48 on node {t4.get_node_for_cpu(48)}, dist 0->2: {t4.get_distance(0,2)}")

    print("\n--- 8-Node Ring (auto-generated) ---")
    t8 = NUMATopology(8, 8, 32768)
    t8.describe()
    print()


def solution_2():
    print("=" * 70)
    print("SOLUTION 2: First-Touch Policy Simulator")
    print("=" * 70)

    NUM_PAGES, NUM_NODES = 1024, 4
    PPT = NUM_PAGES // NUM_NODES  # pages per thread

    class FTSim:
        def __init__(self):
            self.page_node = [-1] * NUM_PAGES
        def touch(self, page, node):
            if self.page_node[page] == -1:
                self.page_node[page] = node
        def count(self, node, pages):
            local = sum(1 for p in pages if self.page_node[p] == node)
            return local, len(pages) - local

    # Scenario A: single-thread init (WRONG)
    print("\n  Scenario A: Single-thread init (WRONG)")
    sa = FTSim()
    for p in range(NUM_PAGES):
        sa.touch(p, 0)  # Thread 0 inits everything
    tot_l, tot_r = 0, 0
    for n in range(NUM_NODES):
        l, r = sa.count(n, range(n*PPT, (n+1)*PPT))
        tot_l += l; tot_r += r
        print(f"    Node {n}: local={l}, remote={r} ({r*100//(l+r)}% remote)")
    print(f"  TOTAL: {tot_l} local ({tot_l*100//(tot_l+tot_r)}%), "
          f"{tot_r} remote ({tot_r*100//(tot_l+tot_r)}%)")

    # Scenario B: per-thread init (RIGHT)
    print(f"\n  Scenario B: Per-thread init (RIGHT)")
    sb = FTSim()
    for n in range(NUM_NODES):
        for p in range(n*PPT, (n+1)*PPT):
            sb.touch(p, n)
    tot_l, tot_r = 0, 0
    for n in range(NUM_NODES):
        l, r = sb.count(n, range(n*PPT, (n+1)*PPT))
        tot_l += l; tot_r += r
        print(f"    Node {n}: local={l}, remote={r} ({r*100//(l+r) if l+r else 0}% remote)")
    print(f"  TOTAL: {tot_l} local (100%), {tot_r} remote (0%)")
    print(f"\n  Per-thread init eliminates ALL remote accesses (70ns * {NUM_PAGES*3//4} = "
          f"{70*NUM_PAGES*3//4/1000:.1f}us saved per pass)")
    print()


def solution_3():
    print("=" * 70)
    print("SOLUTION 3: NUMA Access Cost Calculator")
    print("=" * 70)

    LOCAL, REMOTE, PENALTY = 90, 160, 70
    TRADING_DAY_S = 6.5 * 3600

    def calc(name, accesses, ops_sec, local_ratio):
        remote_ratio = 1.0 - local_ratio
        per_op_ns = int(accesses * local_ratio) * LOCAL + int(accesses * remote_ratio) * REMOTE
        per_op_us = per_op_ns / 1000
        return name, per_op_us

    scenarios = [
        ("Order Book", 10000, 100000),
        ("Market Data", 500, 1000000),
        ("Risk Calc", 100000, 10000),
    ]
    for sname, acc, ops in scenarios:
        print(f"\n  --- {sname}: {acc:,} accesses/op, {ops:,} ops/sec ---")
        baseline_us = None
        for strategy, ratio in [("OPTIMAL (100% local)", 1.0),
                                ("NAIVE   ( 50% local)", 0.5),
                                ("WORST   (  0% local)", 0.0)]:
            _, per_op_us = calc(strategy, acc, ops, ratio)
            if baseline_us is None:
                baseline_us = per_op_us
            overhead_us = per_op_us - baseline_us
            day_s = overhead_us * ops * TRADING_DAY_S / 1e6 if overhead_us > 0 else 0
            tp = baseline_us / per_op_us * 100 if per_op_us > 0 else 100
            print(f"    {strategy}: {per_op_us:>10.1f}us/op  "
                  f"overhead: {'+' + f'{overhead_us:.1f}us' if overhead_us > 0 else 'baseline':>12s}  "
                  f"day: {day_s:>10.0f}s  throughput: {tp:>5.1f}%")
    print()


def solution_4():
    print("=" * 70)
    print("SOLUTION 4: Per-Node Data Structure Pattern")
    print("=" * 70)

    LOCAL_NS, REMOTE_NS = 90, 160
    NUM_NODES, UPDATES = 4, 50000
    BATCH = 100

    class NaiveBook:
        def __init__(self):
            self.book, self.lock = {}, threading.Lock()
            self.latency_ns = 0
        def update(self, price, qty, remote=False):
            with self.lock:
                self.latency_ns += REMOTE_NS if remote else LOCAL_NS
                self.book[price] = self.book.get(price, 0) + qty

    class PerNodeBook:
        def __init__(self):
            self.books = [{} for _ in range(NUM_NODES)]
            self.pending = [[] for _ in range(NUM_NODES)]
            self.locks = [threading.Lock() for _ in range(NUM_NODES)]
            self.local_ops, self.sync_ops = [0]*NUM_NODES, [0]*NUM_NODES
            self.latency_ns = [0]*NUM_NODES
        def update(self, node, price, qty):
            with self.locks[node]:
                self.latency_ns[node] += LOCAL_NS
                self.books[node][price] = self.books[node].get(price, 0) + qty
                self.local_ops[node] += 1
                self.pending[node].append((price, qty))
                if len(self.pending[node]) >= BATCH:
                    self._flush(node)
        def _flush(self, src):
            agg = {}
            for p, q in self.pending[src]:
                agg[p] = agg.get(p, 0) + q
            for tgt in range(NUM_NODES):
                if tgt == src: continue
                with self.locks[tgt]:
                    for p, q in agg.items():
                        self.latency_ns[tgt] += REMOTE_NS
                        self.books[tgt][p] = self.books[tgt].get(p, 0) + q
                    self.sync_ops[tgt] += 1
            self.pending[src] = []
        def flush_all(self):
            for n in range(NUM_NODES): self._flush(n)

    # Naive benchmark
    naive = NaiveBook()
    t0 = time.perf_counter()
    for node in range(NUM_NODES):
        for i in range(UPDATES):
            naive.update(10000 + i % 200, random.randint(1, 100), remote=(node != 0))
    naive_t = time.perf_counter() - t0
    total = NUM_NODES * UPDATES
    print(f"\n  Naive shared book: {total:,} updates in {naive_t*1000:.1f}ms, "
          f"simulated latency={naive.latency_ns/1e6:.1f}ms, "
          f"remote ratio=75%")

    # Per-node benchmark
    pn = PerNodeBook()
    t0 = time.perf_counter()
    for node in range(NUM_NODES):
        for i in range(UPDATES):
            pn.update(node, 10000 + i % 200, random.randint(1, 100))
    pn.flush_all()
    pn_t = time.perf_counter() - t0
    pn_lat = sum(pn.latency_ns)
    syncs = sum(pn.sync_ops)
    print(f"  Per-node book:    {total:,} updates in {pn_t*1000:.1f}ms, "
          f"simulated latency={pn_lat/1e6:.1f}ms, "
          f"syncs={syncs} (batched {BATCH}x)")

    # Per-update comparison (what matters for HFT)
    naive_per = naive.latency_ns / total
    pn_per = sum(pn.latency_ns[:]) / sum(pn.local_ops)  # per local update
    print(f"\n  Per-update simulated latency:")
    print(f"    Naive: {naive_per:.0f}ns/update (includes 75% remote penalty)")
    print(f"    Per-node: {LOCAL_NS}ns/local update + amortized sync")
    print(f"  Key: local updates are ALWAYS {LOCAL_NS}ns, sync cost is amortized")
    print()


def solution_5():
    print("=" * 70)
    print("SOLUTION 5: NUMA Placement Advisor")
    print("=" * 70)

    LOCAL_NS, REMOTE_NS = 90, 160

    class Thread:
        def __init__(self, tid, regions, affinities=None):
            self.tid = tid
            self.regions = regions  # [(region_id, access_count)]
            self.affinities = affinities or []

    class Advisor:
        def __init__(self, num_nodes, cpus_per_node, dist):
            self.nn, self.cpn, self.dist = num_nodes, cpus_per_node, dist

        def recommend(self, threads):
            # Build region -> {tid: count} map
            reg_acc = collections.defaultdict(dict)
            for t in threads:
                for rid, cnt in t.regions:
                    reg_acc[rid][t.tid] = cnt

            # Build affinity scores between thread pairs
            aff = collections.defaultdict(int)
            for rid, accs in reg_acc.items():
                tids = list(accs.keys())
                for i in range(len(tids)):
                    for j in range(i+1, len(tids)):
                        aff[(min(tids[i],tids[j]), max(tids[i],tids[j]))] += accs[tids[i]] + accs[tids[j]]
            for t in threads:
                for o in t.affinities:
                    aff[(min(t.tid, o), max(t.tid, o))] += 10000

            # Greedy placement: heaviest threads first
            tmap = {t.tid: t for t in threads}
            order = sorted(threads, key=lambda t: sum(c for _, c in t.regions), reverse=True)
            place = {}
            load = [0] * self.nn

            for t in order:
                scores = []
                for n in range(self.nn):
                    if load[n] >= self.cpn:
                        scores.append(-float('inf')); continue
                    s = 0
                    for pt, pn in place.items():
                        key = (min(t.tid, pt), max(t.tid, pt))
                        if pn == n:
                            s += aff.get(key, 0)
                        else:
                            s -= aff.get(key, 0) * (self.dist[n][pn] / 10)
                    scores.append(s)
                best = max(range(self.nn), key=lambda n: scores[n])
                place[t.tid] = best
                load[best] += 1

            # Place regions on node with most demand
            reg_place = {}
            for rid, accs in reg_acc.items():
                demand = [0] * self.nn
                for tid, cnt in accs.items():
                    demand[place[tid]] += cnt
                reg_place[rid] = max(range(self.nn), key=lambda n: demand[n])

            # Metrics
            total, local, opt_lat, rand_lat = 0, 0, 0, 0
            avg_lat = (LOCAL_NS + REMOTE_NS * (self.nn - 1)) / self.nn
            for t in threads:
                for rid, cnt in t.regions:
                    total += cnt
                    if place[t.tid] == reg_place[rid]:
                        local += cnt
                        opt_lat += cnt * LOCAL_NS
                    else:
                        opt_lat += cnt * REMOTE_NS
                    rand_lat += int(cnt * avg_lat)

            return place, reg_place, local/total if total else 0, opt_lat, rand_lat

    # Test: HFT trading system
    dist = [[10,21,31,21],[21,10,21,31],[31,21,10,21],[21,31,21,10]]
    adv = Advisor(4, 2, dist)  # 2 CPUs/node forces distribution
    threads = [
        Thread(0, [(0,100000),(1,5000)], [1]),       # Market data handler
        Thread(1, [(0,80000),(2,50000)], [0,2]),      # Strategy engine
        Thread(2, [(2,90000),(3,10000)], [1,3]),       # Order manager
        Thread(3, [(0,30000),(2,30000),(3,60000)], [2]), # Risk engine
        Thread(4, [(4,200000)], []),                    # Logger (isolated)
        Thread(5, [(0,70000),(2,40000)], [1]),          # Secondary strategy
    ]
    regions = {0:"MarketData", 1:"Config", 2:"OrderBook", 3:"RiskState", 4:"LogBuffer"}

    place, rplace, local_r, opt_ns, rand_ns = adv.recommend(threads)

    print("\n  Thread Placement:")
    for tid in sorted(place):
        t = next(x for x in threads if x.tid == tid)
        regs = ", ".join(f"{regions[r]}({c})" for r, c in t.regions)
        print(f"    T{tid} -> Node {place[tid]}  [{regs}]")

    print("\n  Memory Region Placement:")
    for rid in sorted(rplace):
        print(f"    {regions[rid]:12s} -> Node {rplace[rid]}")

    print(f"\n  Local access ratio: {local_r*100:.1f}%")
    print(f"  Optimized latency:  {opt_ns/1e6:.2f}ms")
    print(f"  Random latency:     {rand_ns/1e6:.2f}ms")
    savings = (rand_ns - opt_ns) / rand_ns * 100 if rand_ns > 0 else 0
    print(f"  Savings:            {savings:.1f}%")

    # Generate numactl commands
    node_threads = collections.defaultdict(list)
    for tid, n in place.items():
        node_threads[n].append(tid)
    print("\n  numactl Commands:")
    for n in sorted(node_threads):
        tids = ",".join(str(t) for t in sorted(node_threads[n]))
        print(f"    numactl --cpunodebind={n} --membind={n} ./trading_engine --threads={tids}")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print(QUIZ)
    print(QUIZ_ANSWERS)
    print("\nRunning all solutions...\n")
    solution_1()
    solution_2()
    solution_3()
    solution_4()
    solution_5()
