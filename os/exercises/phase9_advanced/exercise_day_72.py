"""
Exercise -- Day 72: Modern Kernel Features
============================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_72.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: In cgroups v2, what does "unified hierarchy" mean?
    A) All controllers share a single directory tree; a process belongs
       to exactly one cgroup
    B) Multiple hierarchies exist but share a unified config file
    C) Controllers are unified into a single kernel module
    D) CPU and memory controllers are merged into one controller

Q2: PSI (Pressure Stall Information) provides three metrics: some, full,
    and avg. What does "some" measure?
    A) The percentage of time at least one task is stalled waiting for
       the resource
    B) The percentage of tasks that experienced any stall
    C) The total number of stalls in the measurement window
    D) The median stall duration across all tasks

Q3: Memory tiering with CXL (Compute Express Link) allows CPUs to access
    remote memory pools. What is the primary latency concern?
    A) CXL memory is read-only and must be copied to local DRAM first
    B) CXL adds 1-2 orders of magnitude latency (50-200 ns extra)
       compared to local DRAM, requiring intelligent page placement
    C) CXL memory cannot be used for anonymous pages
    D) CXL requires dedicated CPU cores for memory management

Q4: The io.latency controller in cgroups v2 is designed to:
    A) Limit the maximum IOPS a cgroup can perform
    B) Set a target latency guarantee -- the kernel throttles competing
       cgroups if the target cgroup's I/O latency exceeds the threshold
    C) Record I/O latency histograms for monitoring only
    D) Enforce a minimum throughput for each cgroup

Q5: In cgroups v2, the cpu.max file uses a "quota period" format like
    "50000 100000". What does this mean?
    A) The cgroup gets 50000 CPU cycles every 100000 cycles
    B) The cgroup can use up to 50000 microseconds of CPU time within
       each 100000-microsecond period (50% bandwidth)
    C) 50000 tasks can run concurrently out of 100000 total system tasks
    D) The cgroup has priority 50000 out of a maximum 100000

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = A  Cgroups v2 enforces a single unified hierarchy. Unlike v1 where
        each controller could have its own hierarchy, v2 puts all
        controllers on one tree. A process can only belong to one leaf
        cgroup. This eliminates the inconsistencies and complexity of
        v1's multiple independent hierarchies.

Q2 = A  PSI "some" tracks the percentage of wall-clock time during which
        at least one runnable task was stalled waiting for the resource
        (CPU, memory, or I/O). "full" tracks time when ALL runnable
        tasks were stalled simultaneously. These are complementary:
        "some" shows contention exists, "full" shows total throughput
        loss.

Q3 = B  CXL-attached memory adds roughly 50-200 ns of additional
        latency over local DRAM (~80-100 ns). This makes it suitable
        as a capacity tier but not for latency-critical hot data. The
        kernel's memory tiering (NUMA balancing, page demotion/
        promotion) must classify pages as hot or cold and place them
        on the appropriate tier.

Q4 = B  io.latency is a work-conserving, latency-targeted controller.
        You set a target latency for a cgroup, and the kernel begins
        throttling other (lower-priority) cgroups if the protected
        cgroup's I/O latency exceeds the target. Unlike io.max (hard
        IOPS/BPS limits), io.latency adapts dynamically.

Q5 = B  cpu.max uses "quota period" in microseconds. "50000 100000"
        means the cgroup can consume at most 50 ms of CPU time in
        every 100 ms window, equivalent to 50% of one CPU. Setting
        quota to "max" removes the limit. For multi-core use, quota
        can exceed period (e.g., "200000 100000" = 2 full cores).
"""

import os
import sys
import time
import json
import threading
import collections
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Parse and Interpret PSI Metrics (Simulated)
# =============================================================================
def exercise_1():
    """
    TODO: Parse and interpret PSI (Pressure Stall Information) metrics.

    PSI data format (from /proc/pressure/{cpu,memory,io}):
        some avg10=4.50 avg60=2.30 avg300=1.10 total=12345678
        full avg10=1.20 avg60=0.80 avg300=0.40 total=6543210

    Implement a parser that:
    1. Takes a list of PSI-format strings (simulated)
    2. Parses each line into a dict with keys: type, avg10, avg60, avg300, total
    3. Classifies pressure level as: "nominal" (<5%), "moderate" (5-20%),
       "critical" (>20%) based on avg10
    4. Returns a summary dict with parsed data and classification for each
       resource (cpu, memory, io)

    Use this simulated input:
        cpu_lines = [
            "some avg10=2.50 avg60=1.80 avg300=0.90 total=5432100",
            "full avg10=0.00 avg60=0.00 avg300=0.00 total=0"
        ]
        memory_lines = [
            "some avg10=15.30 avg60=8.20 avg300=4.10 total=98765432",
            "full avg10=6.40 avg60=3.10 avg300=1.50 total=34567890"
        ]
        io_lines = [
            "some avg10=25.60 avg60=18.40 avg300=12.30 total=123456789",
            "full avg10=22.10 avg60=15.20 avg300=9.80 total=112233445"
        ]

    Return a dict keyed by resource name with parsed + classified data.
    """
    pass


# =============================================================================
# EXERCISE 2: Simulate Cgroup Resource Allocation and Enforcement
# =============================================================================
def exercise_2():
    """
    TODO: Simulate a cgroups v2 resource controller.

    Model a simplified cgroup hierarchy:
        /
        +-- system.slice    (cpu.weight=100, memory.max=512MB)
        |   +-- sshd        (cpu.weight=100, memory.max=128MB)
        |   +-- logging     (cpu.weight=50,  memory.max=64MB)
        +-- workload.slice  (cpu.weight=400, memory.max=2048MB)
            +-- app1        (cpu.weight=200, memory.max=1024MB)
            +-- app2        (cpu.weight=200, memory.max=1024MB)

    Implement:
    1. A CgroupNode class with: name, cpu_weight, memory_max_mb, children, parent
    2. build_hierarchy() to construct the tree above
    3. compute_cpu_shares(total_cpu_ms=1000) -- distribute CPU time proportionally
       by weight within each level. The root distributes to system.slice and
       workload.slice by weight ratio (100:400 = 20%:80%). Each slice then
       distributes its allocation to children.
    4. check_memory_limits(usage_dict) -- given a dict of {cgroup_name: usage_mb},
       return a list of cgroups exceeding their memory.max (including parent limits)

    Return a dict with cpu_allocations and memory_violations.
    """
    pass


# =============================================================================
# EXERCISE 3: Model Memory Tiering Decisions
# =============================================================================
def exercise_3():
    """
    TODO: Simulate memory tiering with hot/cold page classification.

    Model a system with two tiers:
        Tier 0: Local DRAM (fast, 8 GB capacity, ~100 ns access)
        Tier 1: CXL memory  (slow, 32 GB capacity, ~300 ns access)

    Simulate page access patterns:
    1. Create 10000 pages, each with a page_id
    2. Simulate 50000 accesses using a Zipfian-like distribution:
       - 20% of pages ("hot") receive 80% of accesses
       - Track access count and last access time for each page
    3. Implement a tiering decision function that:
       - Classifies pages as hot (top 20% by access frequency) or cold
       - Places hot pages in Tier 0, cold pages in Tier 1
       - If hot pages exceed Tier 0 capacity, demote least-hot among them
       - Calculate average access latency with this placement
    4. Compare latency vs a naive round-robin placement

    Return a dict with:
        "hot_page_count", "cold_page_count",
        "tiered_avg_latency_ns", "naive_avg_latency_ns",
        "latency_improvement_pct"
    """
    pass


# =============================================================================
# EXERCISE 4: I/O Budget Controller (io.cost-style)
# =============================================================================
def exercise_4():
    """
    TODO: Implement an I/O budget controller inspired by io.cost.

    The io.cost model assigns each cgroup a budget based on weight.
    Each I/O operation costs a certain number of "cost units" depending
    on type (read/write) and size.

    Setup:
    - Total device budget: 10000 cost units per second
    - Cost model: read_cost = 1 per 4KB, write_cost = 3 per 4KB
                  sequential bonus: 0.5x cost, random penalty: 1.5x cost
    - Three cgroups with weights: db=500, web=300, batch=200
      (budget split proportionally: 5000, 3000, 2000 units/sec)

    Simulate:
    1. Generate 100 I/O requests per cgroup, each with:
       - type: "read" or "write"
       - size_kb: 4, 8, 16, 32, 64
       - pattern: "sequential" or "random"
    2. Calculate cost for each request
    3. Track budget consumption and identify when each cgroup exceeds budget
    4. Implement throttling: once budget is exceeded, delay subsequent I/Os
       (calculate how long the delay would be to stay within budget)

    Return a dict per cgroup with: total_cost, budget, exceeded (bool),
    throttle_delay_ms, requests_completed_within_budget.
    """
    pass


# =============================================================================
# EXERCISE 5: CPU Bandwidth Limiter Simulation
# =============================================================================
def exercise_5():
    """
    TODO: Simulate cpu.max bandwidth control (CFS bandwidth throttling).

    Model 4 cgroups with different cpu.max settings on a 4-core system:
        latency_critical: "max 100000"     (unlimited -- no throttle)
        web_servers:      "200000 100000"  (200ms/100ms = 2 cores max)
        batch_jobs:       "50000 100000"   (50ms/100ms = 0.5 cores max)
        background:       "10000 100000"   (10ms/100ms = 0.1 cores max)

    Simulate 10 periods (each 100ms = 100000 us):
    1. Each cgroup has N threads wanting to run (latency=1, web=8, batch=4, bg=2)
    2. In each period, calculate:
       - demand_us = num_threads * period_us (how much CPU time they want)
       - granted_us = min(demand_us, quota_us) where quota_us is from cpu.max
       - throttled_us = demand_us - granted_us
    3. Track per-period and cumulative throttling
    4. Calculate effective CPU utilization per cgroup

    Return a dict per cgroup with: quota_us, demand_per_period_us,
    granted_per_period_us, throttled_per_period_us, utilization_pct,
    nr_throttled_periods.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """Parse and interpret PSI metrics."""
    cpu_lines = [
        "some avg10=2.50 avg60=1.80 avg300=0.90 total=5432100",
        "full avg10=0.00 avg60=0.00 avg300=0.00 total=0"
    ]
    memory_lines = [
        "some avg10=15.30 avg60=8.20 avg300=4.10 total=98765432",
        "full avg10=6.40 avg60=3.10 avg300=1.50 total=34567890"
    ]
    io_lines = [
        "some avg10=25.60 avg60=18.40 avg300=12.30 total=123456789",
        "full avg10=22.10 avg60=15.20 avg300=9.80 total=112233445"
    ]

    def parse_psi_line(line):
        parts = line.split()
        psi_type = parts[0]  # "some" or "full"
        metrics = {}
        for part in parts[1:]:
            key, val = part.split("=")
            metrics[key] = float(val) if "." in val else int(val)
        metrics["type"] = psi_type
        return metrics

    def classify_pressure(avg10):
        if avg10 < 5.0:
            return "nominal"
        elif avg10 <= 20.0:
            return "moderate"
        else:
            return "critical"

    results = {}
    for resource, lines in [("cpu", cpu_lines), ("memory", memory_lines),
                            ("io", io_lines)]:
        parsed = [parse_psi_line(line) for line in lines]
        some = next(p for p in parsed if p["type"] == "some")
        full = next(p for p in parsed if p["type"] == "full")
        classification = classify_pressure(some["avg10"])
        results[resource] = {
            "some": some,
            "full": full,
            "classification": classification,
        }

    # Display
    print("  PSI Metrics Summary:")
    print(f"  {'Resource':<10} {'Some avg10':>12} {'Full avg10':>12} {'Level':<12}")
    print(f"  {'-'*10} {'-'*12} {'-'*12} {'-'*12}")
    for res, data in results.items():
        level = data["classification"]
        marker = "  " if level == "nominal" else " !" if level == "moderate" else "!!"
        print(f"  {res:<10} {data['some']['avg10']:>11.2f}% "
              f"{data['full']['avg10']:>11.2f}% {level:<12} {marker}")

    print("\n  Interpretation:")
    print("    CPU:    Nominal -- minimal scheduling contention")
    print("    Memory: Moderate -- some reclaim/swap pressure, investigate")
    print("    I/O:    Critical -- severe I/O bottleneck, tasks fully stalled 22%")
    return results


def solution_2():
    """Simulate cgroup resource allocation and enforcement."""

    class CgroupNode:
        def __init__(self, name, cpu_weight=100, memory_max_mb=None, parent=None):
            self.name = name
            self.cpu_weight = cpu_weight
            self.memory_max_mb = memory_max_mb
            self.parent = parent
            self.children = []
            self.cpu_allocation_ms = 0.0

        def add_child(self, child):
            child.parent = self
            self.children.append(child)
            return child

    # Build hierarchy
    root = CgroupNode("/", cpu_weight=0, memory_max_mb=None)

    system = root.add_child(CgroupNode("system.slice", 100, 512))
    system.add_child(CgroupNode("sshd", 100, 128))
    system.add_child(CgroupNode("logging", 50, 64))

    workload = root.add_child(CgroupNode("workload.slice", 400, 2048))
    workload.add_child(CgroupNode("app1", 200, 1024))
    workload.add_child(CgroupNode("app2", 200, 1024))

    def distribute_cpu(node, available_ms):
        node.cpu_allocation_ms = available_ms
        if not node.children:
            return
        total_weight = sum(c.cpu_weight for c in node.children)
        if total_weight == 0:
            return
        for child in node.children:
            share = available_ms * (child.cpu_weight / total_weight)
            distribute_cpu(child, share)

    distribute_cpu(root, 1000.0)

    # Collect allocations
    cpu_alloc = {}

    def collect(node, depth=0):
        if node.name != "/":
            cpu_alloc[node.name] = round(node.cpu_allocation_ms, 1)
        for c in node.children:
            collect(c, depth + 1)

    collect(root)

    # Check memory limits
    usage = {"sshd": 64, "logging": 80, "app1": 900, "app2": 1200}
    violations = []

    def check_mem(node, usage_dict):
        if node.name in usage_dict:
            used = usage_dict[node.name]
            # Check own limit
            if node.memory_max_mb is not None and used > node.memory_max_mb:
                violations.append({
                    "cgroup": node.name,
                    "usage_mb": used,
                    "limit_mb": node.memory_max_mb,
                    "source": "own limit",
                })
            # Check parent limits (sum of children vs parent max)
            p = node.parent
            while p:
                if p.memory_max_mb is not None:
                    sibling_total = sum(
                        usage_dict.get(c.name, 0) for c in p.children
                    )
                    if sibling_total > p.memory_max_mb:
                        violations.append({
                            "cgroup": node.name,
                            "usage_mb": used,
                            "limit_mb": p.memory_max_mb,
                            "source": f"parent {p.name}",
                        })
                        break
                p = p.parent
        for c in node.children:
            check_mem(c, usage_dict)

    check_mem(root, usage)

    # Display
    print("  Cgroup CPU Allocation (1000 ms total):")

    def display_tree(node, indent=0):
        prefix = "  " + "  " * indent
        if node.name == "/":
            print(f"{prefix}/ (root)")
        else:
            pct = (node.cpu_allocation_ms / 1000) * 100
            print(f"{prefix}{node.name}: {node.cpu_allocation_ms:.1f} ms "
                  f"({pct:.1f}%) [weight={node.cpu_weight}, "
                  f"mem_max={node.memory_max_mb} MB]")
        for c in node.children:
            display_tree(c, indent + 1)

    display_tree(root)

    print(f"\n  Memory usage check: {usage}")
    if violations:
        print("  Violations detected:")
        for v in violations:
            print(f"    {v['cgroup']}: using {v['usage_mb']} MB, "
                  f"limit {v['limit_mb']} MB ({v['source']})")
    else:
        print("  No memory violations.")

    return {"cpu_allocations": cpu_alloc, "memory_violations": violations}


def solution_3():
    """Model memory tiering decisions with hot/cold page classification."""
    import random
    random.seed(42)

    NUM_PAGES = 10000
    NUM_ACCESSES = 50000
    TIER0_CAPACITY = 8 * 1024 // 4  # 8 GB / 4 KB pages = 2048 pages (scaled)
    # Scale down for simulation: Tier 0 holds 2000 pages
    TIER0_CAPACITY = 2000
    TIER0_LATENCY_NS = 100
    TIER1_LATENCY_NS = 300

    # Generate Zipfian-like distribution: 20% of pages get 80% of accesses
    hot_pages = set(range(int(NUM_PAGES * 0.2)))
    access_counts = collections.Counter()

    for _ in range(NUM_ACCESSES):
        if random.random() < 0.8:
            page_id = random.choice(list(hot_pages))
        else:
            page_id = random.randint(0, NUM_PAGES - 1)
        access_counts[page_id] += 1

    # Classify pages by access frequency
    sorted_pages = access_counts.most_common()
    hot_set = set(pid for pid, _ in sorted_pages[:TIER0_CAPACITY])
    cold_set = set(range(NUM_PAGES)) - hot_set

    # Calculate tiered latency
    total_tiered_latency = 0
    total_naive_latency = 0
    total_accesses = sum(access_counts.values())

    for page_id, count in access_counts.items():
        if page_id in hot_set:
            total_tiered_latency += count * TIER0_LATENCY_NS
        else:
            total_tiered_latency += count * TIER1_LATENCY_NS
        # Naive: round-robin, so roughly 50/50 split (scaled by capacity ratio)
        if page_id % 5 == 0:  # ~20% in Tier 0 naively
            total_naive_latency += count * TIER0_LATENCY_NS
        else:
            total_naive_latency += count * TIER1_LATENCY_NS

    tiered_avg = total_tiered_latency / total_accesses
    naive_avg = total_naive_latency / total_accesses
    improvement = ((naive_avg - tiered_avg) / naive_avg) * 100

    result = {
        "hot_page_count": len(hot_set),
        "cold_page_count": len(cold_set),
        "pages_with_accesses": len(access_counts),
        "tiered_avg_latency_ns": round(tiered_avg, 2),
        "naive_avg_latency_ns": round(naive_avg, 2),
        "latency_improvement_pct": round(improvement, 2),
    }

    # Display
    print("  Memory Tiering Simulation:")
    print(f"    Total pages:       {NUM_PAGES}")
    print(f"    Total accesses:    {NUM_ACCESSES}")
    print(f"    Tier 0 capacity:   {TIER0_CAPACITY} pages (local DRAM, "
          f"{TIER0_LATENCY_NS} ns)")
    print(f"    Tier 1 capacity:   unlimited (CXL, {TIER1_LATENCY_NS} ns)")
    print(f"\n    Pages accessed:    {len(access_counts)}")
    print(f"    Hot pages (Tier 0):{len(hot_set)}")
    print(f"    Cold pages (Tier 1):{len(cold_set)}")
    print(f"\n    Access distribution (top 10 pages):")
    for pid, cnt in sorted_pages[:10]:
        tier = "T0" if pid in hot_set else "T1"
        print(f"      Page {pid:>5}: {cnt:>5} accesses [{tier}]")
    print(f"\n    Tiered avg latency:  {tiered_avg:.2f} ns")
    print(f"    Naive avg latency:   {naive_avg:.2f} ns")
    print(f"    Improvement:         {improvement:.2f}%")
    return result


def solution_4():
    """Implement an io.cost-style I/O budget controller."""
    import random
    random.seed(123)

    TOTAL_BUDGET = 10000  # cost units per second
    CGROUPS = {
        "db":    {"weight": 500, "budget": 5000},
        "web":   {"weight": 300, "budget": 3000},
        "batch": {"weight": 200, "budget": 2000},
    }
    READ_COST_PER_4K = 1
    WRITE_COST_PER_4K = 3
    PATTERN_MULT = {"sequential": 0.5, "random": 1.5}

    results = {}
    for cg_name, cg_info in CGROUPS.items():
        total_cost = 0
        requests_within_budget = 0
        exceeded = False
        request_log = []

        for i in range(100):
            rtype = random.choice(["read", "write"])
            size_kb = random.choice([4, 8, 16, 32, 64])
            pattern = random.choice(["sequential", "random"])

            blocks = size_kb // 4
            base_cost = blocks * (READ_COST_PER_4K if rtype == "read"
                                  else WRITE_COST_PER_4K)
            cost = base_cost * PATTERN_MULT[pattern]

            total_cost += cost
            if total_cost <= cg_info["budget"]:
                requests_within_budget += 1
            elif not exceeded:
                exceeded = True

            request_log.append({
                "type": rtype, "size_kb": size_kb,
                "pattern": pattern, "cost": cost,
                "cumulative": total_cost,
            })

        # Throttle delay: if over budget, how long to wait to bring rate
        # back to budget (excess / budget * 1000ms)
        excess = max(0, total_cost - cg_info["budget"])
        throttle_delay_ms = round((excess / cg_info["budget"]) * 1000, 1)

        results[cg_name] = {
            "total_cost": round(total_cost, 1),
            "budget": cg_info["budget"],
            "exceeded": exceeded,
            "throttle_delay_ms": throttle_delay_ms,
            "requests_completed_within_budget": requests_within_budget,
        }

    # Display
    print("  I/O Cost Budget Controller:")
    print(f"    Total device budget: {TOTAL_BUDGET} cost units/sec")
    print(f"    Cost model: read={READ_COST_PER_4K}/4KB, "
          f"write={WRITE_COST_PER_4K}/4KB, "
          f"seq=0.5x, random=1.5x\n")
    print(f"    {'Cgroup':<8} {'Budget':>8} {'Used':>8} {'Exceeded':>10} "
          f"{'Throttle':>10} {'In-budget':>10}")
    print(f"    {'-'*8} {'-'*8} {'-'*8} {'-'*10} {'-'*10} {'-'*10}")
    for name, r in results.items():
        print(f"    {name:<8} {r['budget']:>8} {r['total_cost']:>8.1f} "
              f"{'YES' if r['exceeded'] else 'no':>10} "
              f"{r['throttle_delay_ms']:>8.1f}ms "
              f"{r['requests_completed_within_budget']:>10}")
    return results


def solution_5():
    """Simulate cpu.max bandwidth control."""
    PERIOD_US = 100000  # 100 ms
    NUM_PERIODS = 10
    NUM_CORES = 4

    cgroups = {
        "latency_critical": {"quota_us": PERIOD_US * NUM_CORES, "threads": 1},
        "web_servers":      {"quota_us": 200000, "threads": 8},
        "batch_jobs":       {"quota_us": 50000, "threads": 4},
        "background":       {"quota_us": 10000, "threads": 2},
    }

    results = {}
    for name, config in cgroups.items():
        quota = config["quota_us"]
        threads = config["threads"]
        demand_per_period = threads * PERIOD_US
        granted_per_period = min(demand_per_period, quota)
        throttled_per_period = demand_per_period - granted_per_period

        nr_throttled = 0
        period_log = []
        for p in range(NUM_PERIODS):
            was_throttled = throttled_per_period > 0
            if was_throttled:
                nr_throttled += 1
            period_log.append({
                "period": p,
                "demand_us": demand_per_period,
                "granted_us": granted_per_period,
                "throttled_us": throttled_per_period,
            })

        total_granted = granted_per_period * NUM_PERIODS
        total_available = PERIOD_US * NUM_CORES * NUM_PERIODS
        utilization = (total_granted / total_available) * 100

        results[name] = {
            "quota_us": quota,
            "threads": threads,
            "demand_per_period_us": demand_per_period,
            "granted_per_period_us": granted_per_period,
            "throttled_per_period_us": throttled_per_period,
            "utilization_pct": round(utilization, 2),
            "nr_throttled_periods": nr_throttled,
            "total_granted_us": total_granted,
        }

    # Display
    print(f"  CPU Bandwidth Controller (cpu.max) -- {NUM_CORES} cores, "
          f"{PERIOD_US} us period")
    print(f"\n    {'Cgroup':<20} {'Quota':>10} {'Threads':>8} {'Demand':>10} "
          f"{'Granted':>10} {'Throttled':>10} {'Util%':>8}")
    print(f"    {'-'*20} {'-'*10} {'-'*8} {'-'*10} {'-'*10} {'-'*10} {'-'*8}")
    for name, r in results.items():
        q_str = "max" if r["quota_us"] >= PERIOD_US * NUM_CORES else str(r["quota_us"])
        print(f"    {name:<20} {q_str:>10} {r['threads']:>8} "
              f"{r['demand_per_period_us']:>10} {r['granted_per_period_us']:>10} "
              f"{r['throttled_per_period_us']:>10} {r['utilization_pct']:>7.1f}%")

    print(f"\n    Throttled periods (out of {NUM_PERIODS}):")
    for name, r in results.items():
        status = ("never throttled" if r["nr_throttled_periods"] == 0
                  else f"throttled {r['nr_throttled_periods']}/{NUM_PERIODS}")
        print(f"      {name:<20}: {status}")

    total_granted = sum(r["total_granted_us"] for r in results.values())
    total_capacity = PERIOD_US * NUM_CORES * NUM_PERIODS
    print(f"\n    Total system utilization: "
          f"{total_granted}/{total_capacity} us "
          f"({total_granted/total_capacity*100:.1f}%)")
    return results


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 72: MODERN KERNEL FEATURES")
    print("=" * 60)

    print("\n--- Solution 1: PSI Metrics Parser ---")
    solution_1()

    print("\n--- Solution 2: Cgroup Resource Allocation ---")
    solution_2()

    print("\n--- Solution 3: Memory Tiering Decisions ---")
    solution_3()

    print("\n--- Solution 4: I/O Budget Controller ---")
    solution_4()

    print("\n--- Solution 5: CPU Bandwidth Limiter ---")
    solution_5()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
