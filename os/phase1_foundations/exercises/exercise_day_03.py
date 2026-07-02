"""
Exercise -- Day 3: Processes
==============================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_03.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: When a process calls fork() on Linux, what values are returned?
    A) Both parent and child receive the child's PID
    B) The parent receives the child's PID; the child receives 0
    C) The parent receives 0; the child receives the parent's PID
    D) Both parent and child receive 0

Q2: What does the 'D' (TASK_UNINTERRUPTIBLE) state mean for a process in
    Linux, and why is it relevant to HFT?
    A) The process is in a debug breakpoint; irrelevant to HFT
    B) The process is in uninterruptible sleep waiting for I/O completion
       (e.g., disk or NIC DMA); it cannot be killed and blocks the CPU
       thread, creating unpredictable latency
    C) The process is dead and waiting to be reaped by its parent
    D) The process is deliberately sleeping and can be woken by any signal

Q3: What creates a zombie process, and how can you prevent them?
    A) A zombie is created when a process runs out of memory; prevented by
       increasing swap space
    B) A zombie is created when a child process exits but its parent has not
       called wait()/waitpid(); prevented by having the parent reap children
       or ignoring SIGCHLD
    C) A zombie is created when a process is killed with SIGKILL; prevented
       by using SIGTERM instead
    D) A zombie is created when two processes share the same PID; prevented
       by the kernel's PID allocator

Q4: Which of the following is stored in a Process Control Block (PCB)?
    A) Only the process's source code and compiled binary
    B) PID, register state, program counter, memory mappings, open file
       descriptors, scheduling priority, and process state
    C) Only the process's PID and its parent's PID
    D) The CPU microcode and interrupt vector table

Q5: What is a key difference between processes and threads, and which is
    generally preferred in HFT?
    A) Processes share memory; threads do not. HFT prefers threads for
       isolation.
    B) Threads share the address space (heap, globals, FDs) within a
       process; processes have separate address spaces. HFT typically uses
       threads for shared-memory speed and processes for fault isolation
       between components.
    C) There is no meaningful difference; HFT uses only coroutines.
    D) Threads are always faster than processes for all workloads.

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  fork() returns the child's PID to the parent (>0) and 0 to the
        child. On failure, -1 is returned to the parent and no child is
        created. This lets each side know its role immediately.

Q2 = B  'D' state means the process is waiting for I/O that cannot be
        interrupted (e.g., a disk read or NIC DMA). On the HFT hot path,
        a thread entering D state causes unpredictable stalls -- this is
        why kernel-bypass (DPDK, RDMA) avoids kernel I/O entirely.

Q3 = B  When a child exits, it remains in the process table as a zombie
        until the parent calls wait(). Preventions: (1) parent calls
        wait()/waitpid(), (2) use a SIGCHLD handler, (3) set SIGCHLD to
        SIG_IGN, or (4) double-fork so init adopts and reaps the child.

Q4 = B  The PCB (task_struct on Linux) contains all metadata the kernel
        needs to manage the process: PID, PPID, register state, PC, memory
        maps, FD table, scheduling info, credentials, signal masks, etc.

Q5 = B  Threads share heap/globals/FDs (fast communication, less overhead),
        but a crash in one thread kills all. HFT uses threads within a
        component (e.g., order manager) for speed, and separate processes
        between components (e.g., risk engine vs. gateway) for fault
        isolation.
"""

from collections import deque
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Easy    Time limit: 10 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Simulate Fork Tree
# =============================================================================
def simulate_fork_tree(num_forks):
    """
    TODO: Simulate the effect of sequential fork() calls.

    Args:
        num_forks: int, number of sequential fork() calls executed by
                   every process (each process that exists at the time
                   of a fork call will fork once).
    Returns:
        dict with:
            "total_processes": int, total number of processes after all forks
            "tree": dict mapping parent_id -> list of child_ids
            "process_ids": list of all process IDs (0-indexed, 0 is the root)
    Notes:
        Each fork doubles the number of running processes. N sequential
        forks produce 2^N total processes. Build the tree by tracking
        which process spawned which child at each fork step.
    Example:
        simulate_fork_tree(3)
        -> total_processes=8, tree={0:[1,2,4], 1:[3,5], 2:[6], 4:[7], ...}
           (exact child IDs depend on your numbering scheme)
    """
    pass


# =============================================================================
# EXERCISE 2: Process State Machine
# =============================================================================
def process_state_machine(transitions):
    """
    TODO: Simulate a process state machine with valid state transitions.

    Args:
        transitions: list of (pid, event) tuples where event is one of:
            "create", "schedule", "preempt", "io_wait", "io_complete",
            "exit", "wait_child"
    Returns:
        dict with:
            "final_states": dict mapping pid -> current state string
            "transition_log": list of (pid, old_state, event, new_state) tuples
            "rejected": list of (pid, state, event, reason) tuples
    Notes:
        Valid states: "CREATED", "READY", "RUNNING", "SLEEPING",
                      "DISK_WAIT", "ZOMBIE", "STOPPED"
        Transition rules:
            create      -> CREATED (only if pid not already known)
            CREATED     + schedule    -> RUNNING
            READY       + schedule    -> RUNNING
            RUNNING     + preempt     -> READY
            RUNNING     + io_wait     -> DISK_WAIT
            RUNNING     + wait_child  -> SLEEPING
            RUNNING     + exit        -> ZOMBIE
            DISK_WAIT   + io_complete -> READY
            SLEEPING    + io_complete -> READY
        Any other combination is rejected.
    Example:
        process_state_machine([(1,"create"),(1,"schedule"),(1,"preempt")])
        -> final_states={1:"READY"}, transition_log=[...], rejected=[]
    """
    pass


# =============================================================================
# EXERCISE 3: Simulate Process Creation with PCB
# =============================================================================
def create_process_table(process_specs):
    """
    TODO: Build a process table with PCB entries from specifications.

    Args:
        process_specs: list of dicts, each with keys:
            "pid" (int), "ppid" (int), "name" (str),
            "priority" (int), "memory_kb" (int)
    Returns:
        dict mapping pid -> PCB dict with keys:
            "pid", "ppid", "name", "state" (default "READY"),
            "priority", "program_counter" (start at 0),
            "registers" (dict with "rax","rbx","rcx","rdx","rsp","rip",
                         all initialized to 0),
            "memory_start" (cumulative allocation starting at 0x400000),
            "memory_size" (from memory_kb),
            "open_files" (default list: ["stdin","stdout","stderr"])
    Notes:
        Memory regions are assigned contiguously: first process starts
        at 0x400000, next starts at 0x400000 + first process's size, etc.
        Process with pid 1 (init) should have ppid 0.
    Example:
        create_process_table([{"pid":1,"ppid":0,"name":"init",
                               "priority":0,"memory_kb":1024}])
        -> {1: {"pid":1, "ppid":0, "name":"init", "state":"READY", ...}}
    """
    pass


# =============================================================================
# EXERCISE 4: Zombie and Orphan Detection
# =============================================================================
def detect_zombies_and_orphans(process_table):
    """
    TODO: Analyze a process table to find zombie and orphan processes.

    Args:
        process_table: list of dicts, each with keys:
            "pid" (int), "ppid" (int), "state" (str),
            "exit_code" (int or None)
    Returns:
        dict with:
            "zombies": list of pids where state == "ZOMBIE"
            "orphans": list of pids where the ppid refers to a process
                       that is not in the table or has state "ZOMBIE",
                       and the process itself is still running (state
                       not in ["ZOMBIE", "STOPPED"])
            "suggestions": list of strings with cleanup recommendations
    Notes:
        In real Linux, orphans are reparented to init (PID 1). Zombies
        are reaped when the parent calls wait(). In HFT, leaked zombies
        waste PID space and orphans may indicate a crashed supervisor.
    Example:
        detect_zombies_and_orphans([
            {"pid":1,"ppid":0,"state":"RUNNING","exit_code":None},
            {"pid":2,"ppid":1,"state":"ZOMBIE","exit_code":0},
            {"pid":3,"ppid":99,"state":"RUNNING","exit_code":None},
        ]) -> zombies=[2], orphans=[3], suggestions=[...]
    """
    pass


# =============================================================================
# EXERCISE 5: Process Tree Builder
# =============================================================================
def build_process_tree(relationships):
    """
    TODO: Build a process tree from parent-child relationships.

    Args:
        relationships: list of (parent_pid, child_pid) tuples
    Returns:
        dict with:
            "tree": dict mapping pid -> list of child pids (adjacency list)
            "root_pid": int, the pid with no parent in any relationship
            "depth": int, maximum depth of the tree (root is depth 0)
            "leaves": list of pids that have no children, sorted
            "bfs_order": list of pids in breadth-first traversal order
            "dfs_order": list of pids in depth-first (pre-order) traversal
    Notes:
        Assume a single-rooted tree with no cycles. The root is the pid
        that appears as a parent but never as a child.
    Example:
        build_process_tree([(1,2),(1,3),(2,4),(2,5)])
        -> tree={1:[2,3],2:[4,5],3:[],4:[],5:[]}, root_pid=1, depth=2,
           leaves=[3,4,5], bfs_order=[1,2,3,4,5], dfs_order=[1,2,4,5,3]
    """
    pass


# ============================================================================
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# ============================================================================


def solution_simulate_fork_tree(num_forks):
    """Simulate sequential fork() calls and build the process tree."""
    tree = {}
    next_id = 0
    # Start with just the initial process
    current_processes = [next_id]
    tree[next_id] = []
    next_id += 1

    for fork_num in range(num_forks):
        new_processes = []
        for proc in current_processes:
            child_id = next_id
            next_id += 1
            tree[proc].append(child_id)
            tree[child_id] = []
            new_processes.append(child_id)
        current_processes = current_processes + new_processes

    all_ids = sorted(tree.keys())
    result = {
        "total_processes": len(all_ids),
        "tree": tree,
        "process_ids": all_ids,
    }

    print(f"  Fork calls: {num_forks}")
    print(f"  Total processes: {result['total_processes']} (expected 2^{num_forks} = {2**num_forks})")
    print(f"  Process IDs: {all_ids}")
    print(f"  Tree (parent -> children):")
    for pid in sorted(tree.keys()):
        if tree[pid]:
            print(f"    PID {pid} -> {tree[pid]}")
    return result


def solution_process_state_machine(transitions):
    """Simulate process state transitions with validation."""
    VALID_TRANSITIONS = {
        "CREATED":   {"schedule": "RUNNING"},
        "READY":     {"schedule": "RUNNING"},
        "RUNNING":   {"preempt": "READY", "io_wait": "DISK_WAIT",
                      "wait_child": "SLEEPING", "exit": "ZOMBIE"},
        "DISK_WAIT": {"io_complete": "READY"},
        "SLEEPING":  {"io_complete": "READY"},
        "ZOMBIE":    {},
        "STOPPED":   {},
    }

    states = {}
    transition_log = []
    rejected = []

    for pid, event in transitions:
        if event == "create":
            if pid in states:
                rejected.append((pid, states[pid], event,
                                 "process already exists"))
            else:
                states[pid] = "CREATED"
                transition_log.append((pid, None, event, "CREATED"))
        else:
            if pid not in states:
                rejected.append((pid, None, event,
                                 "process does not exist"))
                continue
            old_state = states[pid]
            valid = VALID_TRANSITIONS.get(old_state, {})
            if event in valid:
                new_state = valid[event]
                states[pid] = new_state
                transition_log.append((pid, old_state, event, new_state))
            else:
                rejected.append((pid, old_state, event,
                                 f"invalid event '{event}' in state '{old_state}'"))

    result = {
        "final_states": dict(states),
        "transition_log": transition_log,
        "rejected": rejected,
    }

    print(f"  Transitions processed: {len(transitions)}")
    print(f"  Final states:")
    for pid in sorted(states.keys()):
        print(f"    PID {pid}: {states[pid]}")
    print(f"  Transition log:")
    for pid, old, event, new in transition_log:
        old_str = old if old else "(none)"
        print(f"    PID {pid}: {old_str} --[{event}]--> {new}")
    if rejected:
        print(f"  Rejected transitions:")
        for pid, state, event, reason in rejected:
            print(f"    PID {pid}: {reason} (event='{event}')")
    else:
        print(f"  No rejected transitions.")
    return result


def solution_create_process_table(process_specs):
    """Build a process table with fully populated PCB entries."""
    table = {}
    mem_cursor = 0x400000

    for spec in process_specs:
        pid = spec["pid"]
        mem_size = spec["memory_kb"] * 1024  # convert KB to bytes
        pcb = {
            "pid": pid,
            "ppid": spec["ppid"],
            "name": spec["name"],
            "state": "READY",
            "priority": spec["priority"],
            "program_counter": 0,
            "registers": {
                "rax": 0, "rbx": 0, "rcx": 0,
                "rdx": 0, "rsp": 0, "rip": 0,
            },
            "memory_start": mem_cursor,
            "memory_size": spec["memory_kb"],
            "open_files": ["stdin", "stdout", "stderr"],
        }
        table[pid] = pcb
        mem_cursor += mem_size

    print(f"  Process table ({len(table)} entries):")
    print(f"  {'PID':>5} {'PPID':>5} {'Name':<16} {'State':<8} {'Pri':>3} "
          f"{'Mem(KB)':>8} {'Mem Start':>12} {'Open FDs':>8}")
    print(f"  {'-' * 72}")
    for pid in sorted(table.keys()):
        pcb = table[pid]
        print(f"  {pcb['pid']:>5} {pcb['ppid']:>5} {pcb['name']:<16} "
              f"{pcb['state']:<8} {pcb['priority']:>3} "
              f"{pcb['memory_size']:>8} {pcb['memory_start']:>#12x} "
              f"{len(pcb['open_files']):>8}")
    return table


def solution_detect_zombies_and_orphans(process_table):
    """Detect zombie and orphan processes in a process table."""
    pid_set = {p["pid"] for p in process_table}
    state_map = {p["pid"]: p["state"] for p in process_table}

    zombies = []
    orphans = []
    suggestions = []

    for proc in process_table:
        pid = proc["pid"]
        ppid = proc["ppid"]
        state = proc["state"]

        # Zombie detection: exited but not reaped
        if state == "ZOMBIE":
            zombies.append(pid)
            if ppid in pid_set and state_map[ppid] != "ZOMBIE":
                suggestions.append(
                    f"PID {ppid} should call wait() to reap zombie PID {pid}")
            else:
                suggestions.append(
                    f"Zombie PID {pid} has no live parent to reap it; "
                    f"init should adopt and reap")

        # Orphan detection: parent missing or parent is zombie,
        # and this process is still alive
        if state not in ("ZOMBIE", "STOPPED"):
            parent_missing = ppid not in pid_set and ppid != 0
            parent_zombie = ppid in pid_set and state_map[ppid] == "ZOMBIE"
            if parent_missing or parent_zombie:
                orphans.append(pid)
                suggestions.append(
                    f"Orphan PID {pid} (ppid={ppid}) should be reparented "
                    f"to init (PID 1)")

    result = {
        "zombies": sorted(zombies),
        "orphans": sorted(orphans),
        "suggestions": suggestions,
    }

    print(f"  Process table entries: {len(process_table)}")
    print(f"  Zombies found: {result['zombies']}")
    print(f"  Orphans found: {result['orphans']}")
    print(f"  Suggestions:")
    for s in suggestions:
        print(f"    - {s}")
    return result


def solution_build_process_tree(relationships):
    """Build a process tree and compute traversals."""
    tree = {}
    all_children = set()
    all_parents = set()

    for parent, child in relationships:
        all_parents.add(parent)
        all_children.add(child)
        if parent not in tree:
            tree[parent] = []
        tree[parent].append(child)
        if child not in tree:
            tree[child] = []

    # Root is a parent that is never a child
    root_candidates = all_parents - all_children
    root_pid = min(root_candidates) if root_candidates else min(tree.keys())

    # Compute depth via BFS
    depth = 0
    bfs_order = []
    queue = deque([(root_pid, 0)])
    while queue:
        pid, d = queue.popleft()
        bfs_order.append(pid)
        if d > depth:
            depth = d
        for child in tree.get(pid, []):
            queue.append((child, d + 1))

    # DFS pre-order traversal
    dfs_order = []
    stack = [root_pid]
    while stack:
        pid = stack.pop()
        dfs_order.append(pid)
        # Push children in reverse so leftmost is visited first
        for child in reversed(tree.get(pid, [])):
            stack.append(child)

    # Leaves: nodes with no children
    leaves = sorted([pid for pid in tree if not tree[pid]])

    result = {
        "tree": tree,
        "root_pid": root_pid,
        "depth": depth,
        "leaves": leaves,
        "bfs_order": bfs_order,
        "dfs_order": dfs_order,
    }

    print(f"  Root PID: {root_pid}")
    print(f"  Tree depth: {depth}")
    print(f"  Total nodes: {len(tree)}")
    print(f"  Adjacency list:")
    for pid in bfs_order:
        children = tree[pid]
        if children:
            print(f"    PID {pid} -> {children}")
        else:
            print(f"    PID {pid} -> (leaf)")
    print(f"  Leaves: {leaves}")
    print(f"  BFS order: {bfs_order}")
    print(f"  DFS order: {dfs_order}")
    return result


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 03: PROCESSES")
    print("=" * 60)

    print("\n--- Solution 1: Simulate Fork Tree ---")
    solution_simulate_fork_tree(3)
    print()
    solution_simulate_fork_tree(4)

    print("\n--- Solution 2: Process State Machine ---")
    solution_process_state_machine([
        (1, "create"),
        (2, "create"),
        (1, "schedule"),    # CREATED -> RUNNING
        (2, "schedule"),    # CREATED -> RUNNING
        (1, "io_wait"),     # RUNNING -> DISK_WAIT
        (2, "preempt"),     # RUNNING -> READY
        (1, "io_complete"), # DISK_WAIT -> READY
        (2, "schedule"),    # READY -> RUNNING
        (1, "schedule"),    # READY -> RUNNING
        (1, "exit"),        # RUNNING -> ZOMBIE
        (2, "exit"),        # RUNNING -> ZOMBIE
        (3, "schedule"),    # rejected: process does not exist
        (1, "schedule"),    # rejected: invalid in ZOMBIE state
    ])

    print("\n--- Solution 3: Process Creation with PCB ---")
    solution_create_process_table([
        {"pid": 1, "ppid": 0, "name": "init",          "priority": 0, "memory_kb": 512},
        {"pid": 2, "ppid": 1, "name": "market_data",   "priority": 10, "memory_kb": 2048},
        {"pid": 3, "ppid": 1, "name": "order_gateway",  "priority": 15, "memory_kb": 4096},
        {"pid": 4, "ppid": 1, "name": "risk_engine",    "priority": 20, "memory_kb": 1024},
        {"pid": 5, "ppid": 2, "name": "feed_handler",   "priority": 10, "memory_kb": 512},
    ])

    print("\n--- Solution 4: Zombie and Orphan Detection ---")
    solution_detect_zombies_and_orphans([
        {"pid": 1,  "ppid": 0,  "state": "RUNNING", "exit_code": None},
        {"pid": 2,  "ppid": 1,  "state": "RUNNING", "exit_code": None},
        {"pid": 3,  "ppid": 2,  "state": "ZOMBIE",  "exit_code": 0},
        {"pid": 4,  "ppid": 2,  "state": "ZOMBIE",  "exit_code": 1},
        {"pid": 5,  "ppid": 99, "state": "RUNNING", "exit_code": None},
        {"pid": 6,  "ppid": 3,  "state": "RUNNING", "exit_code": None},
        {"pid": 7,  "ppid": 1,  "state": "SLEEPING","exit_code": None},
        {"pid": 8,  "ppid": 50, "state": "RUNNING", "exit_code": None},
    ])

    print("\n--- Solution 5: Process Tree Builder ---")
    solution_build_process_tree([
        (1, 2), (1, 3), (1, 10),
        (2, 4), (2, 5),
        (3, 6), (3, 7),
        (5, 8), (5, 9),
    ])

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
