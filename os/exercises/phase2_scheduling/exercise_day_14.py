"""
Exercise -- Day 14: CPU Affinity
=================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_14.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What is the difference between soft affinity and hard affinity, and
    which does sched_setaffinity() set?
    A) Soft affinity is a kernel hint; sched_setaffinity sets hard affinity
    B) Hard affinity is a kernel hint; sched_setaffinity sets soft affinity
    C) They are identical; sched_setaffinity sets both simultaneously
    D) Soft affinity is per-thread; hard affinity is per-process only

Q2: What does the isolcpus kernel boot parameter do, and why do HFT firms
    use it?
    A) It overclocks the specified CPUs for higher single-thread performance
    B) It removes specified CPUs from the general scheduler so only
       explicitly pinned tasks run on them, eliminating jitter
    C) It disables hyperthreading on the specified cores
    D) It assigns dedicated L3 cache partitions to isolated cores

Q3: How do cpuset cgroups differ from sched_setaffinity() for controlling
    CPU placement?
    A) cpuset cgroups are per-thread; sched_setaffinity is per-group
    B) cpuset cgroups provide hierarchical group-level control and can also
       constrain memory nodes; sched_setaffinity is per-task only
    C) sched_setaffinity can restrict memory NUMA nodes; cpuset cannot
    D) There is no practical difference; they use the same kernel mechanism

Q4: What happens when a thread accesses memory allocated on a remote NUMA
    node (not the node its CPU belongs to)?
    A) The access fails with a segmentation fault
    B) The memory is silently migrated to the local node automatically
    C) The access succeeds but incurs higher latency due to cross-
       interconnect traversal (50-100+ ns penalty)
    D) The kernel transparently copies the page to local memory before access

Q5: Why does migrating a thread from one CPU core to another hurt latency,
    even if both cores are idle?
    A) The thread's priority is reset to default on migration
    B) The thread's L1/L2 cache lines are cold on the new core, requiring
       expensive re-fetching from L3 or main memory (cache warming cost)
    C) The kernel must recompile the thread's code for the new core
    D) All file descriptors must be re-validated on the new core

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = A  Soft affinity is the kernel's natural tendency to keep a thread on
        the same CPU (cache warmth), but it can migrate if load-balancing
        demands it. sched_setaffinity() sets hard affinity -- a strict mask
        the scheduler must respect. The thread will never run on a CPU
        outside its hard affinity mask.

Q2 = B  isolcpus removes the specified CPUs from the kernel's default
        scheduler domain. No process is scheduled on them unless explicitly
        pinned via sched_setaffinity or cpuset. HFT firms use this to
        guarantee their critical trading threads run alone on a core with
        zero interference from OS housekeeping, interrupts, or batch work.

Q3 = B  cpuset cgroups operate at the cgroup (group of tasks) level and
        provide hierarchical containment: a parent cgroup can restrict the
        CPUs and NUMA memory nodes available to all children. In contrast,
        sched_setaffinity() is a per-task system call that only constrains
        CPU placement for a single thread/process. cpuset can also pin
        memory allocation to specific NUMA nodes.

Q4 = C  NUMA (Non-Uniform Memory Access) means each CPU socket has local
        memory with fast access. Accessing memory on a remote node works
        but traverses the interconnect (QPI/UPI on Intel, Infinity Fabric
        on AMD), adding 50-100+ ns of latency. This is why NUMA-aware
        allocation (numactl, mbind) is critical for latency-sensitive work.

Q5 = B  When a thread migrates to a new core, its working set is not in
        the new core's L1 or L2 cache. Every memory access incurs cache
        misses until the working set is "warmed" back into cache. For a
        thread with a large working set, this can mean thousands of L2/L3
        misses, each costing 5-40+ ns. If the migration crosses L3
        boundaries (different socket), even L3 is cold.
"""
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: CPU Mask Operations
# =============================================================================
def cpu_mask_operations(num_cpus, operations):
    """
    TODO: Implement a CPU affinity bitmask with set/clear/test/list operations.

    Args:
        num_cpus: int, total number of CPUs in the system.
        operations: list of tuples, each one of:
            ("set", cpu_id)        - set bit for cpu_id
            ("clear", cpu_id)      - clear bit for cpu_id
            ("test", cpu_id)       - return True if cpu_id bit is set
            ("to_list",)           - return list of set cpu_ids
            ("from_list", [ids])   - replace mask with only these cpu_ids set
    Returns:
        {"final_mask": int, "final_cpu_list": [int, ...],
         "operation_results": [result_per_op, ...]}
    Notes:
        Start with all CPUs set (mask = (1 << num_cpus) - 1).
        "set"/"clear" return the new mask value. "test" returns bool.
        "to_list" returns sorted list. "from_list" returns new mask value.
    Example:
        cpu_mask_operations(4, [("clear", 2), ("test", 2), ("to_list",)])
        -> mask starts 0b1111; clear bit 2 -> 0b1011; test 2 -> False;
           to_list -> [0, 1, 3]; final_mask=11
    """
    pass


# =============================================================================
# EXERCISE 2: Affinity-Aware Scheduler
# =============================================================================
def affinity_scheduler(tasks, num_cpus, time_slices):
    """
    TODO: Schedule tasks onto CPUs respecting per-task affinity masks.

    Args:
        tasks: list of dicts, each with:
            {"tid": int, "affinity_mask": int, "burst": int}
        num_cpus: int, number of CPUs available.
        time_slices: int, scheduling quantum per time slice.
    Returns:
        {"schedule": [(time, cpu, tid), ...],
         "cpu_utilization": {cpu_id: busy_time, ...},
         "completion_times": {tid: finish_time, ...}}
    Notes:
        Assign each task to its least-loaded allowed CPU (from affinity_mask).
        Break ties by lowest cpu_id. Round-robin within each CPU's queue
        using time_slices as the quantum. Simulate time step by step.
    Example:
        tasks=[{"tid":1,"affinity_mask":0b11,"burst":4},
               {"tid":2,"affinity_mask":0b10,"burst":3}], num_cpus=2, quantum=2
        -> tid 1 on cpu 0 (least loaded of {0,1}), tid 2 on cpu 1 (only option)
    """
    pass


# =============================================================================
# EXERCISE 3: NUMA-Aware Task Placement
# =============================================================================
def numa_task_placement(numa_topology, tasks):
    """
    TODO: Place tasks on NUMA nodes to minimize remote memory accesses.

    Args:
        numa_topology: dict of node_id -> {
            "cpus": [cpu_ids], "memory_mb": int,
            "local_latency_ns": int, "remote_latency_ns": int}
        tasks: list of dicts:
            {"tid": int, "cpu_need": int, "memory_mb": int}
    Returns:
        {"placement": {tid: node_id, ...},
         "total_local_accesses": int, "total_remote_accesses": int,
         "estimated_latency_overhead_ns": int}
    Notes:
        Greedily place each task on the node with enough free CPUs and memory.
        Prefer the node with lowest local_latency_ns. If no node has capacity,
        place on the node with most free CPUs (remote access penalty applies).
        Track local vs remote based on whether task fits on one node.
    Example:
        2-node system, task needing 4 CPUs placed on node with 8 CPUs
        -> local access. Task on full node -> remote access penalty.
    """
    pass


# =============================================================================
# EXERCISE 4: Cache Warming Cost Calculator
# =============================================================================
def calculate_cache_warming_cost(cache_params, working_set_kb, migrations):
    """
    TODO: Calculate the cache warming penalty for CPU migrations.

    Args:
        cache_params: dict with l1_size_kb, l2_size_kb, l3_size_kb,
            l1_latency_ns, l2_latency_ns, l3_latency_ns, mem_latency_ns.
        working_set_kb: int, size of the thread's working set in KB.
        migrations: list of dicts:
            {"tid": int, "from_cpu": int, "to_cpu": int, "same_l3": bool}
    Returns:
        {"per_migration": [{"tid": int, "cost_ns": int,
                            "cache_lines_invalidated": int}, ...],
         "total_warming_cost_ns": int,
         "cache_lines_invalidated": int}
    Notes:
        Cache line size = 64 bytes. If same_l3 is True, only L1+L2 need
        re-warming (working set capped at L1+L2 size). If same_l3 is False,
        all cache levels are cold: cost comes from re-fetching from main
        memory. Calculate lines = working_set_bytes / 64.
    Example:
        working_set=256KB, same_l3=True, L1=32KB, L2=256KB ->
        warming L1 (32KB) from L2 + L2 (224KB) from L3.
    """
    pass


# =============================================================================
# EXERCISE 5: Core Isolation Planner
# =============================================================================
def plan_core_isolation(total_cores, workloads):
    """
    TODO: Plan CPU core assignments with isolation for critical workloads.

    Args:
        total_cores: int, number of CPU cores available (0-indexed).
        workloads: list of dicts:
            {"name": str, "type": "critical"|"batch"|"system",
             "cores_needed": int, "priority": int}
    Returns:
        {"assignments": {workload_name: [core_ids], ...},
         "isolated_cores": [int, ...],
         "shared_cores": [int, ...],
         "unassigned_cores": [int, ...],
         "feasible": bool}
    Notes:
        1. Reserve core 0 for "system" workloads (at minimum).
        2. Assign "critical" workloads first (sorted by priority desc),
           each gets dedicated/isolated cores (no sharing).
        3. Remaining cores are shared among "batch" workloads.
        4. If not enough cores for all critical workloads, feasible=False
           but still do best-effort assignment.
    Example:
        8 cores, 1 critical needing 2 cores, 1 batch needing 4 ->
        system: [0], critical: [1,2] (isolated), batch: [3,4,5,6] (shared),
        unassigned: [7]
    """
    pass


# ============================================================================
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# ============================================================================


def solution_cpu_mask_operations(num_cpus, operations):
    """CPU affinity bitmask operations."""
    mask = (1 << num_cpus) - 1
    results = []

    for op in operations:
        if op[0] == "set":
            cpu_id = op[1]
            mask |= (1 << cpu_id)
            results.append(mask)
        elif op[0] == "clear":
            cpu_id = op[1]
            mask &= ~(1 << cpu_id)
            results.append(mask)
        elif op[0] == "test":
            cpu_id = op[1]
            results.append(bool(mask & (1 << cpu_id)))
        elif op[0] == "to_list":
            cpu_list = [i for i in range(num_cpus) if mask & (1 << i)]
            results.append(cpu_list)
        elif op[0] == "from_list":
            cpu_ids = op[1]
            mask = 0
            for cid in cpu_ids:
                mask |= (1 << cid)
            results.append(mask)

    final_cpu_list = [i for i in range(num_cpus) if mask & (1 << i)]
    result = {
        "final_mask": mask,
        "final_cpu_list": final_cpu_list,
        "operation_results": results,
    }

    print("  CPU Mask Operations:")
    print(f"    Initial mask: {(1 << num_cpus) - 1:#0{num_cpus + 2}b} "
          f"(all {num_cpus} CPUs)")
    for i, op in enumerate(operations):
        op_name = op[0]
        op_detail = f" cpu={op[1]}" if len(op) > 1 and op[0] != "from_list" else ""
        if op[0] == "from_list":
            op_detail = f" cpus={op[1]}"
        print(f"    {op_name:<10}{op_detail:<20} -> {results[i]}")
    print(f"    Final mask:   {mask:#0{num_cpus + 2}b} -> CPUs {final_cpu_list}")
    return result


def solution_affinity_scheduler(tasks, num_cpus, time_slices):
    """Affinity-aware scheduler with round-robin per CPU."""
    from collections import deque

    # Determine allowed CPUs for each task
    def allowed_cpus(affinity_mask, num_cpus):
        return [c for c in range(num_cpus) if affinity_mask & (1 << c)]

    # Assign each task to its least-loaded allowed CPU
    cpu_load = {c: 0 for c in range(num_cpus)}
    cpu_queues = {c: deque() for c in range(num_cpus)}
    task_remaining = {}

    for task in sorted(tasks, key=lambda t: t["tid"]):
        allowed = allowed_cpus(task["affinity_mask"], num_cpus)
        if not allowed:
            continue
        best_cpu = min(allowed, key=lambda c: (cpu_load[c], c))
        cpu_load[best_cpu] += task["burst"]
        cpu_queues[best_cpu].append(task["tid"])
        task_remaining[task["tid"]] = task["burst"]

    # Simulate round-robin on each CPU independently
    schedule = []
    cpu_utilization = {c: 0 for c in range(num_cpus)}
    completion_times = {}
    time = 0
    max_time = sum(t["burst"] for t in tasks) + 1

    # Run time step by step across all CPUs
    cpu_current = {c: None for c in range(num_cpus)}
    cpu_current_remaining = {c: 0 for c in range(num_cpus)}

    for t in range(max_time):
        if not task_remaining:
            break
        for c in range(num_cpus):
            # Need a new task or quantum expired
            if cpu_current[c] is None or cpu_current_remaining[c] <= 0:
                # Re-queue current if unfinished
                if cpu_current[c] is not None and task_remaining.get(cpu_current[c], 0) > 0:
                    cpu_queues[c].append(cpu_current[c])
                cpu_current[c] = None
                if cpu_queues[c]:
                    tid = cpu_queues[c].popleft()
                    cpu_current[c] = tid
                    cpu_current_remaining[c] = min(time_slices, task_remaining[tid])
                    schedule.append((t, c, tid))

            if cpu_current[c] is not None:
                tid = cpu_current[c]
                task_remaining[tid] -= 1
                cpu_current_remaining[c] -= 1
                cpu_utilization[c] += 1
                if task_remaining[tid] <= 0:
                    completion_times[tid] = t + 1
                    del task_remaining[tid]
                    cpu_current[c] = None
                    cpu_current_remaining[c] = 0

    result = {
        "schedule": schedule,
        "cpu_utilization": cpu_utilization,
        "completion_times": completion_times,
    }

    print("  Affinity-Aware Schedule:")
    print(f"    {'Time':>4}  {'CPU':>3}  {'TID':>3}")
    print("    " + "-" * 18)
    for t, c, tid in schedule:
        print(f"    t={t:<3}  cpu={c}  tid={tid}")
    print(f"    CPU Utilization: {cpu_utilization}")
    print(f"    Completion Times: {completion_times}")
    return result


def solution_numa_task_placement(numa_topology, tasks):
    """NUMA-aware task placement minimizing remote memory accesses."""
    # Track available resources per node
    node_free_cpus = {}
    node_free_mem = {}
    for nid, info in numa_topology.items():
        node_free_cpus[nid] = len(info["cpus"])
        node_free_mem[nid] = info["memory_mb"]

    placement = {}
    access_type = {}  # tid -> "LOCAL" or "REMOTE"
    total_local = 0
    total_remote = 0
    total_latency_overhead = 0

    # Sort tasks by resource need (largest first for better packing)
    sorted_tasks = sorted(tasks, key=lambda t: (t["cpu_need"], t["memory_mb"]),
                          reverse=True)

    for task in sorted_tasks:
        tid = task["tid"]
        cpu_need = task["cpu_need"]
        mem_need = task["memory_mb"]

        # Find nodes with enough capacity, prefer lowest local latency
        candidates = []
        for nid, info in numa_topology.items():
            if node_free_cpus[nid] >= cpu_need and node_free_mem[nid] >= mem_need:
                candidates.append((info["local_latency_ns"], nid))

        if candidates:
            # Place locally on best-latency node
            candidates.sort()
            _, best_node = candidates[0]
            placement[tid] = best_node
            access_type[tid] = "LOCAL"
            node_free_cpus[best_node] -= cpu_need
            node_free_mem[best_node] -= mem_need
            total_local += 1
        else:
            # No node has full capacity -- place on node with most free CPUs
            fallback = max(numa_topology.keys(),
                           key=lambda n: (node_free_cpus[n], -numa_topology[n]["remote_latency_ns"]))
            placement[tid] = fallback
            access_type[tid] = "REMOTE"
            node_free_cpus[fallback] -= min(cpu_need, node_free_cpus[fallback])
            node_free_mem[fallback] -= min(mem_need, node_free_mem[fallback])
            total_remote += 1
            # Latency overhead = difference between remote and local latency
            remote_lat = numa_topology[fallback]["remote_latency_ns"]
            local_lat = numa_topology[fallback]["local_latency_ns"]
            total_latency_overhead += (remote_lat - local_lat)

    result = {
        "placement": placement,
        "total_local_accesses": total_local,
        "total_remote_accesses": total_remote,
        "estimated_latency_overhead_ns": total_latency_overhead,
    }

    print("  NUMA-Aware Task Placement:")
    print(f"    {'TID':>4}  {'Node':>4}  {'Access':<8}")
    print("    " + "-" * 24)
    for task in sorted_tasks:
        tid = task["tid"]
        node = placement[tid]
        print(f"    {tid:>4}  {node:>4}  {access_type[tid]:<8}")
    print(f"    Local accesses:  {total_local}")
    print(f"    Remote accesses: {total_remote}")
    print(f"    Latency overhead: {total_latency_overhead} ns")
    return result


def solution_calculate_cache_warming_cost(cache_params, working_set_kb, migrations):
    """Calculate cache warming cost for CPU migrations."""
    CACHE_LINE_BYTES = 64
    l1_kb = cache_params["l1_size_kb"]
    l2_kb = cache_params["l2_size_kb"]
    l3_kb = cache_params["l3_size_kb"]
    l1_lat = cache_params["l1_latency_ns"]
    l2_lat = cache_params["l2_latency_ns"]
    l3_lat = cache_params["l3_latency_ns"]
    mem_lat = cache_params["mem_latency_ns"]

    per_migration = []
    total_cost = 0
    total_lines = 0

    for mig in migrations:
        ws_kb = min(working_set_kb, l1_kb + l2_kb + l3_kb)

        if mig["same_l3"]:
            # Only L1 and L2 are cold; L3 is shared and still warm
            # L1 portion: min(working_set, l1_size) lines fetched from L2
            l1_fill_kb = min(working_set_kb, l1_kb)
            l2_fill_kb = min(working_set_kb, l1_kb + l2_kb) - l1_fill_kb
            l1_lines = (l1_fill_kb * 1024) // CACHE_LINE_BYTES
            l2_lines = (l2_fill_kb * 1024) // CACHE_LINE_BYTES
            # L1 miss -> served from L2 (l2_lat), L2 miss -> served from L3 (l3_lat)
            cost = l1_lines * l2_lat + l2_lines * l3_lat
            lines_invalidated = l1_lines + l2_lines
        else:
            # All caches cold -- must fetch from main memory
            total_ws_kb = min(working_set_kb, l1_kb + l2_kb + l3_kb)
            lines_invalidated = (total_ws_kb * 1024) // CACHE_LINE_BYTES
            cost = lines_invalidated * mem_lat

        per_migration.append({
            "tid": mig["tid"],
            "cost_ns": cost,
            "cache_lines_invalidated": lines_invalidated,
        })
        total_cost += cost
        total_lines += lines_invalidated

    result = {
        "per_migration": per_migration,
        "total_warming_cost_ns": total_cost,
        "cache_lines_invalidated": total_lines,
    }

    print("  Cache Warming Cost Calculator:")
    print(f"    Working set: {working_set_kb} KB, Cache line: {CACHE_LINE_BYTES} B")
    print(f"    L1={l1_kb}KB({l1_lat}ns) L2={l2_kb}KB({l2_lat}ns) "
          f"L3={l3_kb}KB({l3_lat}ns) Mem={mem_lat}ns")
    print(f"    {'TID':>4}  {'From':>4} -> {'To':<4}  {'Same L3':<7}  "
          f"{'Lines':>6}  {'Cost (ns)':>10}")
    print("    " + "-" * 52)
    for i, mig in enumerate(migrations):
        m = per_migration[i]
        print(f"    {m['tid']:>4}  cpu{mig['from_cpu']:<2} -> cpu{mig['to_cpu']:<2}  "
              f"{'Yes' if mig['same_l3'] else 'No':<7}  "
              f"{m['cache_lines_invalidated']:>6}  {m['cost_ns']:>10}")
    print(f"    Total warming cost: {total_cost:,} ns "
          f"({total_cost / 1_000_000:.3f} ms)")
    print(f"    Total cache lines invalidated: {total_lines:,}")
    return result


def solution_plan_core_isolation(total_cores, workloads):
    """Plan core isolation for critical, batch, and system workloads."""
    all_cores = list(range(total_cores))
    assignments = {}
    isolated_cores = []
    shared_cores = []
    feasible = True

    # Separate workloads by type
    system_wl = [w for w in workloads if w["type"] == "system"]
    critical_wl = sorted([w for w in workloads if w["type"] == "critical"],
                         key=lambda w: w["priority"], reverse=True)
    batch_wl = sorted([w for w in workloads if w["type"] == "batch"],
                      key=lambda w: w["priority"], reverse=True)

    # Step 1: Reserve core 0 for system workloads
    system_cores = [0]
    remaining_cores = list(range(1, total_cores))

    for sw in system_wl:
        needed = sw["cores_needed"]
        assigned = system_cores[:needed]
        # If system needs more than 1, extend from remaining
        if needed > len(assigned) and remaining_cores:
            extra = needed - len(assigned)
            assigned += remaining_cores[:extra]
            remaining_cores = remaining_cores[extra:]
        assignments[sw["name"]] = assigned

    if not system_wl:
        # Still reserve core 0 for system even if no explicit system workload
        remaining_cores = list(range(1, total_cores))

    # Step 2: Assign critical workloads (isolated, no sharing)
    for cw in critical_wl:
        needed = cw["cores_needed"]
        if needed <= len(remaining_cores):
            assigned = remaining_cores[:needed]
            remaining_cores = remaining_cores[needed:]
            assignments[cw["name"]] = assigned
            isolated_cores.extend(assigned)
        else:
            # Not enough cores -- best effort
            feasible = False
            assigned = remaining_cores[:needed]
            remaining_cores = remaining_cores[len(assigned):]
            assignments[cw["name"]] = assigned
            isolated_cores.extend(assigned)

    # Step 3: Remaining cores shared among batch workloads
    batch_pool = list(remaining_cores)
    shared_cores = list(batch_pool)

    if batch_wl:
        # Distribute shared cores among batch workloads proportionally
        total_batch_need = sum(bw["cores_needed"] for bw in batch_wl)
        assigned_so_far = 0
        for i, bw in enumerate(batch_wl):
            if i == len(batch_wl) - 1:
                # Last batch gets remaining
                assigned = batch_pool[assigned_so_far:]
            else:
                if total_batch_need > 0:
                    share = max(1, (bw["cores_needed"] * len(batch_pool))
                                // total_batch_need)
                else:
                    share = 0
                assigned = batch_pool[assigned_so_far:assigned_so_far + share]
                assigned_so_far += share
            assignments[bw["name"]] = assigned

    # Unassigned cores
    all_assigned = set()
    for cores in assignments.values():
        all_assigned.update(cores)
    unassigned_cores = sorted(set(all_cores) - all_assigned)

    result = {
        "assignments": assignments,
        "isolated_cores": sorted(isolated_cores),
        "shared_cores": sorted(shared_cores),
        "unassigned_cores": unassigned_cores,
        "feasible": feasible,
    }

    print("  Core Isolation Planner:")
    print(f"    Total cores: {total_cores}")
    print(f"    {'Workload':<20} {'Type':<10} {'Cores'}")
    print("    " + "-" * 48)
    for wl in workloads:
        cores = assignments.get(wl["name"], [])
        print(f"    {wl['name']:<20} {wl['type']:<10} {cores}")
    print(f"    Isolated cores: {sorted(isolated_cores)}")
    print(f"    Shared cores:   {sorted(shared_cores)}")
    print(f"    Unassigned:     {unassigned_cores}")
    print(f"    Feasible:       {feasible}")
    return result


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 14: CPU AFFINITY")
    print("=" * 60)

    print("\n--- Solution 1: CPU Mask Operations ---")
    solution_cpu_mask_operations(8, [
        ("clear", 2),
        ("clear", 5),
        ("test", 2),
        ("test", 3),
        ("to_list",),
        ("set", 2),
        ("from_list", [0, 1, 4, 7]),
        ("to_list",),
    ])

    print("\n  Small 4-CPU system:")
    solution_cpu_mask_operations(4, [
        ("clear", 0),
        ("clear", 3),
        ("to_list",),
        ("test", 1),
        ("set", 0),
        ("to_list",),
    ])

    print("\n--- Solution 2: Affinity-Aware Scheduler ---")
    solution_affinity_scheduler(
        tasks=[
            {"tid": 1, "affinity_mask": 0b1111, "burst": 6},
            {"tid": 2, "affinity_mask": 0b0010, "burst": 4},
            {"tid": 3, "affinity_mask": 0b1100, "burst": 5},
            {"tid": 4, "affinity_mask": 0b0001, "burst": 3},
        ],
        num_cpus=4,
        time_slices=2,
    )

    print("\n--- Solution 3: NUMA-Aware Task Placement ---")
    solution_numa_task_placement(
        numa_topology={
            0: {"cpus": [0, 1, 2, 3], "memory_mb": 16384,
                "local_latency_ns": 80, "remote_latency_ns": 150},
            1: {"cpus": [4, 5, 6, 7], "memory_mb": 16384,
                "local_latency_ns": 80, "remote_latency_ns": 150},
        },
        tasks=[
            {"tid": 1, "cpu_need": 2, "memory_mb": 4096},
            {"tid": 2, "cpu_need": 3, "memory_mb": 8192},
            {"tid": 3, "cpu_need": 2, "memory_mb": 4096},
            {"tid": 4, "cpu_need": 2, "memory_mb": 8192},
        ],
    )

    print("\n  Oversubscribed scenario:")
    solution_numa_task_placement(
        numa_topology={
            0: {"cpus": [0, 1], "memory_mb": 8192,
                "local_latency_ns": 70, "remote_latency_ns": 140},
            1: {"cpus": [2, 3], "memory_mb": 8192,
                "local_latency_ns": 75, "remote_latency_ns": 145},
        },
        tasks=[
            {"tid": 1, "cpu_need": 2, "memory_mb": 4096},
            {"tid": 2, "cpu_need": 2, "memory_mb": 4096},
            {"tid": 3, "cpu_need": 2, "memory_mb": 4096},
        ],
    )

    print("\n--- Solution 4: Cache Warming Cost ---")
    solution_calculate_cache_warming_cost(
        cache_params={
            "l1_size_kb": 32, "l2_size_kb": 256, "l3_size_kb": 8192,
            "l1_latency_ns": 1, "l2_latency_ns": 5,
            "l3_latency_ns": 20, "mem_latency_ns": 100,
        },
        working_set_kb=512,
        migrations=[
            {"tid": 1, "from_cpu": 0, "to_cpu": 1, "same_l3": True},
            {"tid": 2, "from_cpu": 0, "to_cpu": 4, "same_l3": False},
            {"tid": 3, "from_cpu": 2, "to_cpu": 3, "same_l3": True},
        ],
    )

    print("\n--- Solution 5: Core Isolation Planner ---")
    solution_plan_core_isolation(
        total_cores=16,
        workloads=[
            {"name": "os_kernel", "type": "system", "cores_needed": 1, "priority": 0},
            {"name": "trading_engine", "type": "critical", "cores_needed": 4, "priority": 10},
            {"name": "market_data", "type": "critical", "cores_needed": 2, "priority": 9},
            {"name": "risk_calc", "type": "batch", "cores_needed": 4, "priority": 5},
            {"name": "logging", "type": "batch", "cores_needed": 2, "priority": 3},
        ],
    )

    print("\n  Infeasible scenario:")
    solution_plan_core_isolation(
        total_cores=4,
        workloads=[
            {"name": "os_services", "type": "system", "cores_needed": 1, "priority": 0},
            {"name": "algo_trading", "type": "critical", "cores_needed": 3, "priority": 10},
            {"name": "risk_engine", "type": "critical", "cores_needed": 2, "priority": 8},
        ],
    )

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
