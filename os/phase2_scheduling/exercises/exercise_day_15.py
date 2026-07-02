"""
Exercise -- Day 15: Multiprocessor Scheduling
===============================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_15.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What is the key difference between SMP (Symmetric Multiprocessing) and
    AMP (Asymmetric Multiprocessing) scheduling?
    A) SMP uses one scheduler per core; AMP uses a single global scheduler
    B) In SMP any core can run any task; in AMP a master core handles
       scheduling decisions and may assign specific roles to cores
    C) SMP only works with identical cores; AMP only works with heterogeneous
    D) SMP requires hardware support; AMP is purely software-based

Q2: What is the primary advantage of per-CPU run queues over a single global
    run queue in a multiprocessor scheduler?
    A) Per-CPU queues use less total memory
    B) Per-CPU queues guarantee perfect load balance at all times
    C) Per-CPU queues eliminate lock contention on the run queue, improving
       scalability and cache locality
    D) Per-CPU queues simplify the scheduler algorithm

Q3: In Linux CFS load balancing, what is the difference between push
    migration and pull migration?
    A) Push migration moves tasks to faster cores; pull migration moves
       tasks to slower cores
    B) Push migration is triggered periodically by the balancer to move
       tasks from busy to idle CPUs; pull migration is triggered when a
       CPU goes idle and steals work from a busy CPU
    C) Push migration uses DMA; pull migration uses IPI
    D) Push migration is for real-time tasks; pull migration is for normal tasks

Q4: In Linux scheduling domains, what is the typical hierarchy from
    innermost to outermost?
    A) NUMA -> Core -> SMT
    B) SMT -> Core -> NUMA (or Die)
    C) Core -> SMT -> NUMA
    D) Package -> Cache -> Thread

Q5: What is "cache-line bouncing" and why does it hurt multiprocessor
    scheduling performance?
    A) Cache lines physically moving between DRAM banks causing wear
    B) A cache line modified by one core forces invalidation on all other
       cores holding it, causing expensive coherency traffic -- shared
       scheduler data structures suffer this under contention
    C) Cache lines being evicted and reloaded within the same core
    D) The CPU prefetcher loading incorrect cache lines speculatively

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  In SMP, the OS treats all processors as equals -- any core can run
        any process, and each core typically runs its own scheduler instance.
        In AMP, a designated master processor handles scheduling and may
        assign different roles or task types to different cores. Modern
        big.LITTLE ARM chips use a hybrid approach where the scheduler is
        aware of core capabilities.

Q2 = C  A global run queue requires a single lock that every core contends
        for on every scheduling decision -- this becomes a severe bottleneck
        beyond ~8 cores. Per-CPU queues let each core make scheduling
        decisions with its own lock, and tasks tend to stay on the same core,
        preserving warm caches and TLB entries. The trade-off is that load
        balancing must be done separately.

Q3 = B  Push migration runs periodically (e.g., every 1-4ms in Linux) via
        the load balancer, which checks for imbalance and migrates tasks
        from overloaded CPUs to underloaded ones. Pull migration happens
        on-demand when a CPU's run queue becomes empty -- it searches
        other CPUs' queues for stealable tasks. Pull migration provides
        faster response to sudden imbalances.

Q4 = B  The hierarchy proceeds from the tightest sharing to the loosest:
        SMT (hyperthreads sharing a core), Core (cores sharing an L2/L3
        cache within a package), then NUMA/Die (separate memory
        controllers). Load balancing frequency and migration cost
        increase at each level. The kernel balances aggressively at
        the SMT level but cautiously across NUMA boundaries.

Q5 = B  When one core writes to a cache line, the hardware coherency
        protocol (e.g., MESI) must invalidate or update that line on every
        other core that has a copy. If a shared data structure (like a
        global run queue lock or shared counter) is accessed by many cores,
        the cache line "bounces" between cores at the cost of ~50-100ns
        per invalidation. This is why per-CPU data structures and lock-free
        algorithms are critical for scalable scheduling.
"""

import random
import math
from collections import defaultdict
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# EXERCISE 1: Per-CPU Run Queue Simulator
# =============================================================================
def per_cpu_run_queue(tasks, num_cpus):
    """
    TODO: Assign tasks to per-CPU run queues and compute per-CPU load.

    Each task arrives and should be assigned to the CPU with the current
    lowest total load (shortest queue by total burst time). If multiple CPUs
    are tied, assign to the lowest-numbered CPU.

    Args:
        tasks: list of dicts, each with:
            {"name": str, "burst_ms": float}
        num_cpus: int, number of CPUs (each has its own run queue).

    Returns:
        dict with:
            {"queues": dict,         # cpu_id (int) -> list of task names
             "loads": dict,          # cpu_id (int) -> total burst_ms on that CPU
             "max_load": float,      # highest load among all CPUs
             "min_load": float,      # lowest load among all CPUs
             "imbalance_pct": float} # (max - min) / max * 100, or 0 if max == 0

    Example:
        >>> tasks = [{"name": "A", "burst_ms": 10}, {"name": "B", "burst_ms": 20},
        ...          {"name": "C", "burst_ms": 5}]
        >>> result = per_cpu_run_queue(tasks, 2)
        >>> result["queues"]  # {0: ["A", "C"], 1: ["B"]}
    """
    pass


# =============================================================================
# EXERCISE 2: Load Balancing with Migration
# =============================================================================
def load_balance_migrate(queues, loads, imbalance_threshold_pct=25.0):
    """
    TODO: Detect load imbalance across CPUs and migrate tasks to restore
    balance. Implement a simplified push-migration algorithm.

    Algorithm:
        1. Compute average load across all CPUs.
        2. Identify overloaded CPUs (load > avg * (1 + threshold/100)) and
           underloaded CPUs (load < avg * (1 - threshold/100)).
        3. For each overloaded CPU, try to migrate its shortest task to the
           most underloaded CPU. Repeat until the CPU is no longer overloaded
           or has only one task left.
        4. After each migration, update loads for both CPUs.

    Args:
        queues: dict of cpu_id -> list of (task_name, burst_ms) tuples.
        loads: dict of cpu_id -> float (total burst_ms).
        imbalance_threshold_pct: float, percentage above/below average that
            triggers migration (default 25%).

    Returns:
        dict with:
            {"migrations": list of (task_name, from_cpu, to_cpu),
             "final_queues": dict,   # cpu_id -> list of (task_name, burst_ms)
             "final_loads": dict,    # cpu_id -> float
             "was_balanced": bool}   # True if no migrations were needed

    Notes:
        - Always migrate the shortest task first (least cache disruption).
        - Do not migrate if it would make the destination more loaded than
          the source after migration.
    """
    pass


# =============================================================================
# EXERCISE 3: Scheduling Domain Hierarchy Builder
# =============================================================================
def build_scheduling_domains(topology):
    """
    TODO: Build a hierarchical scheduling domain tree from a CPU topology
    description, mirroring the Linux kernel's scheduling domain layers.

    The hierarchy has three levels (innermost to outermost):
        - SMT domain: hyperthreads sharing a physical core
        - Core domain: cores sharing an L2/L3 cache (same package)
        - NUMA domain: packages in different NUMA nodes

    Args:
        topology: dict describing the system, e.g.:
            {"numa_nodes": [
                {"node_id": 0, "packages": [
                    {"pkg_id": 0, "cores": [
                        {"core_id": 0, "threads": [0, 1]},
                        {"core_id": 1, "threads": [2, 3]}
                    ]}
                ]},
                {"node_id": 1, "packages": [
                    {"pkg_id": 1, "cores": [
                        {"core_id": 2, "threads": [4, 5]},
                        {"core_id": 3, "threads": [6, 7]}
                    ]}
                ]}
            ]}

    Returns:
        dict with:
            {"smt_domains": list of sets of CPU ids sharing a core,
             "core_domains": list of sets of CPU ids sharing a package,
             "numa_domains": list of sets of CPU ids in a NUMA node,
             "cpu_to_smt": dict,   # cpu_id -> index into smt_domains
             "cpu_to_core": dict,  # cpu_id -> index into core_domains
             "cpu_to_numa": dict}  # cpu_id -> index into numa_domains

    Example:
        >>> topo = {"numa_nodes": [{"node_id": 0, "packages": [
        ...     {"pkg_id": 0, "cores": [
        ...         {"core_id": 0, "threads": [0, 1]},
        ...         {"core_id": 1, "threads": [2, 3]}]}]}]}
        >>> result = build_scheduling_domains(topo)
        >>> result["smt_domains"]  # [{0, 1}, {2, 3}]
    """
    pass


# =============================================================================
# EXERCISE 4: Work-Stealing Scheduler Simulation
# =============================================================================
def work_stealing_scheduler(initial_queues, num_steps):
    """
    TODO: Simulate a work-stealing scheduler over multiple time steps.

    At each time step:
        1. Each CPU dequeues and "runs" its front task for 1 ms
           (decrement its remaining burst by 1). Remove tasks that finish.
        2. Any CPU with an empty queue attempts to STEAL: it picks the CPU
           with the longest queue and takes that queue's LAST task (back of
           queue, to minimize cache disruption on the victim).
        3. Record the event (run, complete, steal, or idle) for each CPU.

    Args:
        initial_queues: dict of cpu_id -> list of (task_name, remaining_ms).
            Example: {0: [("A", 3), ("B", 2)], 1: [("C", 1)], 2: []}
        num_steps: int, number of 1-ms time steps to simulate.

    Returns:
        dict with:
            {"log": list of (step, cpu_id, event_type, detail_str),
             "total_steals": int,
             "total_idle_steps": int,  # CPU-steps where a CPU had nothing to do
             "completion_order": list of (task_name, finish_step)}

    Notes:
        - Ties in longest-queue: steal from lowest-numbered CPU.
        - A CPU cannot steal from itself.
        - If all other queues are empty, the CPU is idle for that step.
    """
    pass


# =============================================================================
# EXERCISE 5: Cache Migration Cost Calculator
# =============================================================================
def cache_migration_cost(task_working_set_kb, l2_miss_latency_ns,
                         cache_line_bytes, same_domain_hit_rate,
                         cross_domain_hit_rate, is_cross_domain):
    """
    TODO: Estimate the performance penalty when a task migrates between cores.

    When a task migrates to a new core, its working set is cold in the new
    core's L1/L2 cache. The cost depends on how many cache lines need to be
    refilled and whether migration is within the same scheduling domain
    (shared L3) or across domains (separate NUMA node).

    Args:
        task_working_set_kb: float, size of task's hot working set in KB.
        l2_miss_latency_ns: float, latency of an L2 cache miss in nanoseconds
            (this is the refill cost per cache line).
        cache_line_bytes: int, size of one cache line (typically 64).
        same_domain_hit_rate: float, fraction of cache lines that will hit
            in shared L3 after migrating within the same domain (0.0-1.0).
        cross_domain_hit_rate: float, fraction that hit after cross-domain
            migration (typically much lower).
        is_cross_domain: bool, whether the migration crosses a NUMA/domain
            boundary.

    Returns:
        dict with:
            {"total_cache_lines": int,
             "lines_needing_refill": int,
             "refill_cost_ns": float,
             "refill_cost_us": float,
             "migration_type": str}  # "same_domain" or "cross_domain"

    Example:
        >>> result = cache_migration_cost(256, 50, 64, 0.7, 0.2, False)
        >>> result["total_cache_lines"]  # 4096
        >>> result["lines_needing_refill"]  # 1229  (4096 * 0.3)
    """
    pass


# ============================================================================
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# ============================================================================


def solution_per_cpu_run_queue(tasks, num_cpus):
    """Solution: Assign tasks to per-CPU run queues using shortest-queue."""
    queues = {cpu: [] for cpu in range(num_cpus)}
    loads = {cpu: 0.0 for cpu in range(num_cpus)}

    for task in tasks:
        # Find the CPU with the lowest load (ties go to lowest id)
        target = min(range(num_cpus), key=lambda c: (loads[c], c))
        queues[target].append(task["name"])
        loads[target] += task["burst_ms"]

    max_load = max(loads.values()) if loads else 0.0
    min_load = min(loads.values()) if loads else 0.0
    imbalance = ((max_load - min_load) / max_load * 100) if max_load > 0 else 0.0

    result = {
        "queues": queues,
        "loads": loads,
        "max_load": max_load,
        "min_load": min_load,
        "imbalance_pct": round(imbalance, 2),
    }

    print("  Per-CPU Run Queue Assignment:")
    for cpu in range(num_cpus):
        task_list = ", ".join(queues[cpu]) if queues[cpu] else "(empty)"
        print(f"    CPU {cpu}: [{task_list}]  load={loads[cpu]:.1f} ms")
    print(f"    Max load: {max_load:.1f} ms, Min load: {min_load:.1f} ms")
    print(f"    Imbalance: {imbalance:.1f}%")
    return result


def solution_load_balance_migrate(queues, loads, imbalance_threshold_pct=25.0):
    """Solution: Push-migration load balancer."""
    # Deep copy inputs
    queues = {cpu: list(q) for cpu, q in queues.items()}
    loads = {cpu: float(l) for cpu, l in loads.items()}
    migrations = []

    avg_load = sum(loads.values()) / len(loads) if loads else 0.0
    upper = avg_load * (1 + imbalance_threshold_pct / 100)
    lower = avg_load * (1 - imbalance_threshold_pct / 100)

    was_balanced = all(loads[c] <= upper for c in loads)

    changed = True
    while changed:
        changed = False
        overloaded = [c for c in sorted(loads) if loads[c] > upper and len(queues[c]) > 1]
        underloaded = [c for c in sorted(loads) if loads[c] < lower]

        for src in overloaded:
            if not underloaded:
                break
            if len(queues[src]) <= 1:
                continue

            # Pick shortest task from source
            shortest_idx = min(range(len(queues[src])),
                               key=lambda i: queues[src][i][1])
            task_name, task_burst = queues[src][shortest_idx]

            # Pick most underloaded destination
            dst = min(underloaded, key=lambda c: loads[c])

            # Only migrate if destination stays lighter than source
            if loads[dst] + task_burst >= loads[src] - task_burst:
                continue

            queues[src].pop(shortest_idx)
            queues[dst].append((task_name, task_burst))
            loads[src] -= task_burst
            loads[dst] += task_burst
            migrations.append((task_name, src, dst))
            changed = True

            # Recompute thresholds
            avg_load = sum(loads.values()) / len(loads)
            upper = avg_load * (1 + imbalance_threshold_pct / 100)
            lower = avg_load * (1 - imbalance_threshold_pct / 100)
            underloaded = [c for c in sorted(loads) if loads[c] < lower]
            break  # restart outer loop

    result = {
        "migrations": migrations,
        "final_queues": queues,
        "final_loads": loads,
        "was_balanced": was_balanced,
    }

    print("  Load Balancing (Push Migration):")
    if was_balanced:
        print("    System was already balanced. No migrations needed.")
    else:
        print(f"    Average load: {avg_load:.1f} ms")
        print(f"    Migrations performed: {len(migrations)}")
        for task, src, dst in migrations:
            print(f"      {task}: CPU {src} -> CPU {dst}")
    print("    Final state:")
    for cpu in sorted(queues):
        tasks_str = ", ".join(f"{t[0]}({t[1]}ms)" for t in queues[cpu]) or "(empty)"
        print(f"      CPU {cpu}: [{tasks_str}]  load={loads[cpu]:.1f} ms")
    return result


def solution_build_scheduling_domains(topology):
    """Solution: Build SMT/Core/NUMA scheduling domain hierarchy."""
    smt_domains = []
    core_domains = []
    numa_domains = []
    cpu_to_smt = {}
    cpu_to_core = {}
    cpu_to_numa = {}

    for node in topology["numa_nodes"]:
        numa_cpus = set()
        for pkg in node["packages"]:
            pkg_cpus = set()
            for core in pkg["cores"]:
                thread_set = set(core["threads"])
                smt_idx = len(smt_domains)
                smt_domains.append(thread_set)
                for t in core["threads"]:
                    cpu_to_smt[t] = smt_idx
                pkg_cpus |= thread_set
            core_idx = len(core_domains)
            core_domains.append(pkg_cpus)
            for c in pkg_cpus:
                cpu_to_core[c] = core_idx
            numa_cpus |= pkg_cpus
        numa_idx = len(numa_domains)
        numa_domains.append(numa_cpus)
        for c in numa_cpus:
            cpu_to_numa[c] = numa_idx

    result = {
        "smt_domains": smt_domains,
        "core_domains": core_domains,
        "numa_domains": numa_domains,
        "cpu_to_smt": cpu_to_smt,
        "cpu_to_core": cpu_to_core,
        "cpu_to_numa": cpu_to_numa,
    }

    print("  Scheduling Domain Hierarchy:")
    print(f"    SMT domains  ({len(smt_domains)}):")
    for i, d in enumerate(smt_domains):
        print(f"      SMT-{i}: CPUs {sorted(d)}")
    print(f"    Core domains ({len(core_domains)}):")
    for i, d in enumerate(core_domains):
        print(f"      Core-{i}: CPUs {sorted(d)}")
    print(f"    NUMA domains ({len(numa_domains)}):")
    for i, d in enumerate(numa_domains):
        print(f"      NUMA-{i}: CPUs {sorted(d)}")
    return result


def solution_work_stealing_scheduler(initial_queues, num_steps):
    """Solution: Simulate work-stealing over time steps."""
    # Deep copy
    queues = {cpu: list(q) for cpu, q in initial_queues.items()}
    log = []
    total_steals = 0
    total_idle = 0
    completion_order = []

    for step in range(num_steps):
        # Phase 1: Each CPU runs its front task for 1ms
        finished = {}
        for cpu in sorted(queues):
            if queues[cpu]:
                name, remaining = queues[cpu][0]
                remaining -= 1
                if remaining <= 0:
                    queues[cpu].pop(0)
                    log.append((step, cpu, "complete", name))
                    completion_order.append((name, step))
                    finished[cpu] = name
                else:
                    queues[cpu][0] = (name, remaining)
                    log.append((step, cpu, "run", f"{name} ({remaining}ms left)"))

        # Phase 2: CPUs with empty queues try to steal
        for cpu in sorted(queues):
            if not queues[cpu] and cpu not in finished:
                # Find CPU with longest queue
                candidates = [(c, len(q)) for c, q in queues.items()
                              if c != cpu and len(q) > 1]
                if candidates:
                    victim = min(candidates, key=lambda x: (-x[1], x[0]))[0]
                    stolen_task = queues[victim].pop(-1)  # steal from back
                    queues[cpu].append(stolen_task)
                    log.append((step, cpu, "steal",
                                f"{stolen_task[0]} from CPU {victim}"))
                    total_steals += 1
                else:
                    log.append((step, cpu, "idle", ""))
                    total_idle += 1

    result = {
        "log": log,
        "total_steals": total_steals,
        "total_idle_steps": total_idle,
        "completion_order": completion_order,
    }

    print("  Work-Stealing Scheduler Simulation:")
    for step, cpu, event, detail in log:
        print(f"    t={step:2d}  CPU {cpu}: {event:8s}  {detail}")
    print(f"    Total steals: {total_steals}")
    print(f"    Total idle CPU-steps: {total_idle}")
    if completion_order:
        print(f"    Completion order: ", end="")
        print(", ".join(f"{n}(t={s})" for n, s in completion_order))
    return result


def solution_cache_migration_cost(task_working_set_kb, l2_miss_latency_ns,
                                  cache_line_bytes, same_domain_hit_rate,
                                  cross_domain_hit_rate, is_cross_domain):
    """Solution: Estimate cache refill penalty from task migration."""
    total_bytes = task_working_set_kb * 1024
    total_lines = math.ceil(total_bytes / cache_line_bytes)

    if is_cross_domain:
        hit_rate = cross_domain_hit_rate
        migration_type = "cross_domain"
    else:
        hit_rate = same_domain_hit_rate
        migration_type = "same_domain"

    miss_rate = 1.0 - hit_rate
    lines_needing_refill = math.ceil(total_lines * miss_rate)
    refill_cost_ns = lines_needing_refill * l2_miss_latency_ns
    refill_cost_us = refill_cost_ns / 1000.0

    result = {
        "total_cache_lines": total_lines,
        "lines_needing_refill": lines_needing_refill,
        "refill_cost_ns": round(refill_cost_ns, 2),
        "refill_cost_us": round(refill_cost_us, 2),
        "migration_type": migration_type,
    }

    print(f"  Cache Migration Cost ({migration_type}):")
    print(f"    Working set:         {task_working_set_kb} KB")
    print(f"    Cache line size:     {cache_line_bytes} B")
    print(f"    Total cache lines:   {total_lines}")
    print(f"    L3 hit rate:         {hit_rate:.0%}")
    print(f"    Lines needing refill:{lines_needing_refill}")
    print(f"    L2 miss latency:     {l2_miss_latency_ns} ns")
    print(f"    Total refill cost:   {refill_cost_ns:,.0f} ns ({refill_cost_us:.1f} us)")
    return result


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 15: MULTIPROCESSOR SCHEDULING")
    print("=" * 60)

    # ------------------------------------------------------------------
    print("\n--- Solution 1: Per-CPU Run Queue Simulator ---")
    test_tasks = [
        {"name": "order_engine", "burst_ms": 10},
        {"name": "market_data", "burst_ms": 25},
        {"name": "risk_calc", "burst_ms": 15},
        {"name": "position_mgr", "burst_ms": 8},
        {"name": "logging", "burst_ms": 20},
        {"name": "monitoring", "burst_ms": 5},
        {"name": "backup", "burst_ms": 30},
        {"name": "reporting", "burst_ms": 12},
    ]
    solution_per_cpu_run_queue(test_tasks, num_cpus=4)

    # ------------------------------------------------------------------
    print("\n--- Solution 2: Load Balancing with Migration ---")
    # Deliberately unbalanced initial state
    unbalanced_queues = {
        0: [("strat_A", 30), ("strat_B", 25), ("risk", 20)],
        1: [("logging", 5)],
        2: [("md_feed", 10), ("monitor", 8)],
        3: [],
    }
    unbalanced_loads = {
        0: 75.0,
        1: 5.0,
        2: 18.0,
        3: 0.0,
    }
    solution_load_balance_migrate(unbalanced_queues, unbalanced_loads)

    # ------------------------------------------------------------------
    print("\n--- Solution 3: Scheduling Domain Hierarchy ---")
    topology = {
        "numa_nodes": [
            {"node_id": 0, "packages": [
                {"pkg_id": 0, "cores": [
                    {"core_id": 0, "threads": [0, 1]},
                    {"core_id": 1, "threads": [2, 3]},
                ]}
            ]},
            {"node_id": 1, "packages": [
                {"pkg_id": 1, "cores": [
                    {"core_id": 2, "threads": [4, 5]},
                    {"core_id": 3, "threads": [6, 7]},
                ]}
            ]},
        ]
    }
    solution_build_scheduling_domains(topology)

    # ------------------------------------------------------------------
    print("\n--- Solution 4: Work-Stealing Scheduler ---")
    initial = {
        0: [("task_A", 3), ("task_B", 2), ("task_C", 4)],
        1: [("task_D", 1)],
        2: [],
    }
    solution_work_stealing_scheduler(initial, num_steps=8)

    # ------------------------------------------------------------------
    print("\n--- Solution 5: Cache Migration Cost ---")
    print("\n  Scenario A: Same-domain migration (shared L3)")
    solution_cache_migration_cost(
        task_working_set_kb=256,
        l2_miss_latency_ns=50,
        cache_line_bytes=64,
        same_domain_hit_rate=0.7,
        cross_domain_hit_rate=0.2,
        is_cross_domain=False,
    )

    print("\n  Scenario B: Cross-NUMA migration")
    solution_cache_migration_cost(
        task_working_set_kb=256,
        l2_miss_latency_ns=50,
        cache_line_bytes=64,
        same_domain_hit_rate=0.7,
        cross_domain_hit_rate=0.2,
        is_cross_domain=True,
    )

    print("\n  Scenario C: Large working set, cross-NUMA")
    solution_cache_migration_cost(
        task_working_set_kb=2048,
        l2_miss_latency_ns=80,
        cache_line_bytes=64,
        same_domain_hit_rate=0.6,
        cross_domain_hit_rate=0.1,
        is_cross_domain=True,
    )

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
