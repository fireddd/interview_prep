"""
Day 3: Processes
================

Topics Covered:
    1. What is a process? Process vs program
    2. Process creation: fork() and exec()
    3. Process states (R, S, D, Z, T) and transitions
    4. Process Control Block (PCB) internals
    5. Process lifecycle: creation, execution, termination
    6. Zombie and orphan processes
    7. wait() and waitpid() for child reaping
    8. HFT angle: process isolation for trading components

=============================================================================
SECTION 1: WHAT IS A PROCESS?
=============================================================================

A program is a static file on disk (an executable binary or script).
A process is a program in execution — it has its own:
  - Virtual address space (code, data, heap, stack)
  - CPU register state (PC, SP, general-purpose registers)
  - Open file descriptors
  - Signal handlers
  - Process ID (PID)

    +---------------------+         +------------------------------+
    |  PROGRAM (on disk)  |         |  PROCESS (in memory)         |
    |                     |  exec   |                              |
    |  ELF / Mach-O       | ------> |  Text (code)                 |
    |  binary or script   |         |  Data (globals)              |
    |                     |         |  Heap (malloc)               |
    +---------------------+         |  Stack (function calls)      |
                                    |  PCB (kernel metadata)       |
                                    +------------------------------+

Every process has exactly one parent (except PID 1, the init/launchd process).
Processes form a tree rooted at PID 1.

INTERVIEW: Q: What is the difference between a program and a process?
           A: A program is a passive entity — an executable file stored on disk.
              A process is an active entity — an instance of a program in
              execution, with its own address space, CPU state, and OS
              resources. Multiple processes can run the same program (e.g.,
              two terminal windows both running /bin/bash).

=============================================================================
SECTION 2: PROCESS CREATION — fork() AND exec()
=============================================================================

Unix process creation uses a two-step model:

  1. fork()  — Clone the calling process. The child is a near-exact copy.
  2. exec()  — Replace the child's address space with a new program.

    Parent (PID 100)
        |
        |  fork()
        |----------+
        |          |
        v          v
    Parent       Child (PID 101)
    (PID 100)    [copy of parent]
                   |
                   |  exec("/bin/ls")
                   v
                 Child (PID 101)
                 [now running /bin/ls]

fork() returns:
  - In parent: child's PID (positive integer)
  - In child:  0
  - On error:  -1

Copy-on-Write (CoW):
  Modern kernels do NOT physically copy all parent memory on fork().
  Instead, both parent and child share the same physical pages marked
  read-only. Only when either process writes to a page does the kernel
  copy that page. This makes fork() very cheap for processes that
  immediately exec().

    BEFORE fork():
    +---+---+---+---+
    | A | B | C | D |   Parent's pages
    +---+---+---+---+

    AFTER fork() (CoW):
    Parent page table ----+     +---- Child page table
                          |     |
                          v     v
                      +---+---+---+---+
                      | A | B | C | D |   Shared physical pages
                      +---+---+---+---+   (read-only)

    AFTER child writes to page B:
    Parent:  | A | B | C | D |   (A, C, D still shared)
    Child:   | A | B'| C | D |   (B' is child's private copy)

INTERVIEW: Q: Why does Unix use fork()+exec() instead of a single
              "create process with this program" call like Windows CreateProcess()?
           A: Separation of concerns. Between fork() and exec(), the child
              can manipulate its own file descriptors, signal masks, and
              environment without affecting the parent. This enables powerful
              patterns like I/O redirection (dup2 on stdin/stdout before exec)
              and is fundamental to how shells work. The downside is that
              fork() on large processes can be expensive even with CoW (page
              table duplication), which is why vfork() and posix_spawn() exist.

=============================================================================
SECTION 3: PROCESS STATES
=============================================================================

A process is always in one of these states:

    +-------+       schedule       +---------+
    | READY | ------------------> | RUNNING |
    |  (R)  | <------------------ |   (R)   |
    +-------+     preempt/yield   +---------+
        ^                            |    |
        |                            |    |
        |         I/O complete       |    |  wait for I/O
        |  +-------<----------------+    |  or event
        |  |                              |
        |  |    +----------+              |
        +--+--- | SLEEPING | <-----------+
                |   (S/D)  |
                +----------+
                     |
    +---------+      |  signal (SIGSTOP/SIGTSTP)
    | STOPPED | <----+
    |   (T)   |
    +---------+
         |
         |  SIGCONT
         v
    (back to READY)

    +---------+      exit()       +--------+
    | RUNNING | ----------------> | ZOMBIE |
    +---------+                   |  (Z)   |
                                  +--------+
                                       |
                                       |  parent calls wait()
                                       v
                                  (removed from
                                   process table)

State key:
  R — Running or Runnable (on the run queue, ready to execute)
  S — Interruptible Sleep (waiting for an event; can be woken by signals)
  D — Uninterruptible Sleep (waiting for I/O; CANNOT be killed — even SIGKILL)
  Z — Zombie (process exited, but parent hasn't called wait() yet)
  T — Stopped (suspended by SIGSTOP or SIGTSTP, e.g., Ctrl+Z)

INTERVIEW: Q: What is a zombie process and why is it harmful?
           A: A zombie is a process that has finished execution (called exit())
              but still occupies an entry in the process table because its
              parent hasn't called wait() to read its exit status. The zombie
              consumes no CPU or memory (its address space is freed), but it
              holds a PID and a slot in the kernel's process table. In systems
              with many short-lived child processes (like an HFT system
              spawning helper processes), leaked zombies can exhaust the PID
              space (typically 32768 on Linux, though configurable).

=============================================================================
SECTION 4: PROCESS CONTROL BLOCK (PCB)
=============================================================================

The kernel maintains a PCB (called task_struct on Linux, proc on BSD/macOS)
for every process. This is the kernel's representation of a process.

    +-------------------------------------------+
    |          PROCESS CONTROL BLOCK             |
    +-------------------------------------------+
    | PID: 12345                                 |
    | PPID: 12300  (parent PID)                  |
    | State: RUNNING                             |
    +-------------------------------------------+
    | CPU Registers (saved on context switch):   |
    |   PC (Program Counter)                     |
    |   SP (Stack Pointer)                       |
    |   General-purpose registers                |
    |   Floating-point registers                 |
    +-------------------------------------------+
    | Memory Management:                         |
    |   Page table base pointer                  |
    |   Virtual memory areas (VMAs)              |
    |   brk (heap boundary)                      |
    +-------------------------------------------+
    | Scheduling Info:                           |
    |   Priority / nice value                    |
    |   CPU time consumed                        |
    |   Scheduling policy (SCHED_FIFO, etc.)     |
    +-------------------------------------------+
    | File Descriptors:                          |
    |   fd 0 -> stdin                            |
    |   fd 1 -> stdout                           |
    |   fd 2 -> stderr                           |
    |   fd 3 -> /tmp/data.csv                    |
    +-------------------------------------------+
    | Signal Handling:                           |
    |   Pending signals mask                     |
    |   Signal handler table                     |
    +-------------------------------------------+
    | Credentials:                               |
    |   UID, GID, effective UID/GID              |
    +-------------------------------------------+

Context Switch:
  When the OS switches from Process A to Process B:
    1. Save A's CPU registers into A's PCB
    2. Load B's CPU registers from B's PCB
    3. Switch the page table pointer (TLB flush!)
    4. Resume execution at B's saved PC

  Cost: ~1-10 microseconds on modern hardware, but TLB flush
  and cache pollution make the real cost much higher.

INTERVIEW: Q: Why are context switches expensive in an HFT system?
           A: The direct cost (saving/restoring registers) is small (~1us).
              The indirect cost dominates: (1) TLB flush forces page table
              walks for every memory access until the TLB is warm again,
              (2) L1/L2/L3 cache pollution — the new process's working set
              evicts the old process's hot cache lines, causing cache misses
              for potentially milliseconds, (3) branch predictor state is
              lost. In HFT, where you care about sub-microsecond latency,
              you pin critical threads to dedicated cores (CPU affinity) and
              use isolcpus to prevent the scheduler from placing other
              work on those cores, eliminating context switches entirely.

=============================================================================
SECTION 5: ZOMBIE AND ORPHAN PROCESSES
=============================================================================

Zombie Process:
  - Child exits, parent has NOT called wait()
  - Child's address space is freed, but its PID and exit status remain
    in the process table
  - Shows as state 'Z' in ps output
  - Cannot be killed (it's already dead; it just hasn't been reaped)

Orphan Process:
  - Parent exits BEFORE the child
  - The child is "re-parented" to PID 1 (init/launchd)
  - PID 1 periodically calls wait() to reap orphans
  - This is a safety net — orphan processes do NOT become zombies
    permanently because init cleans them up

    ZOMBIE SCENARIO:                    ORPHAN SCENARIO:
    Parent (alive, not waiting)         Parent exits
        |                                  X
        +-- Child (Z) [zombie]             |
            exit status waiting            +-- Child (still running)
            for parent to read                 re-parented to PID 1
                                               init/launchd will
                                               reap it when it exits

How to avoid zombies:
  1. Parent calls wait()/waitpid() after each child
  2. Double-fork trick: parent forks, child forks grandchild,
     child exits immediately (parent reaps child), grandchild
     is adopted by init which reaps it automatically
  3. Install SIGCHLD handler that calls waitpid(-1, WNOHANG)
  4. Set SIGCHLD to SIG_IGN (tells kernel to auto-reap)

=============================================================================
SECTION 6: HFT ANGLE — PROCESS ISOLATION FOR TRADING SYSTEMS
=============================================================================

In HFT firms, trading systems are typically structured as a pipeline
of separate processes:

    +----------+     +----------+     +----------+     +----------+
    | Market   | --> | Strategy | --> | Risk     | --> | Order    |
    | Data     |     | Engine   |     | Manager  |     | Gateway  |
    | Handler  |     |          |     |          |     |          |
    +----------+     +----------+     +----------+     +----------+
      Process A        Process B        Process C        Process D
      (PID 1001)       (PID 1002)       (PID 1003)       (PID 1004)

Why separate processes instead of threads?
  - Fault isolation: if the strategy engine segfaults, the risk
    manager and order gateway keep running
  - Independent deployment: update the strategy without restarting
    market data handling
  - Resource limits: each process can have its own cgroup limits
  - Security: different privilege levels per process

Why threads are ALSO used (within each process):
  - Shared memory access without IPC overhead
  - Lower context-switch cost (no TLB flush for same-process threads)
  - The strategy engine itself may use multiple threads for
    different instruments

The tradeoff:
  - Inter-process communication (IPC) is slower than shared memory
  - HFT systems use shared memory (mmap), Unix domain sockets,
    or kernel bypass (DPDK/RDMA) to minimize IPC cost
  - Some firms run everything in one process with strict thread
    isolation to avoid IPC entirely

INTERVIEW: Q: When would you choose processes over threads in a
              latency-sensitive system?
           A: Use processes when fault isolation is critical — if one
              component crashes, others must survive (e.g., the risk
              manager must keep running even if the strategy engine dies).
              Use threads when shared-memory access patterns dominate and
              you need the lowest possible communication latency. Many HFT
              systems use a hybrid: separate processes for major components
              (market data, strategy, risk, execution) communicating via
              shared memory, with multiple threads within each process for
              parallelism. The key insight is that process boundaries are
              fault boundaries — threads in the same process share fate.
"""

import os
import sys
import time
import signal
import struct
import platform
import subprocess
import multiprocessing


# =============================================================================
# DEMO 1: Fork a Child Process with os.fork()
# =============================================================================

def demo_1_fork_basics():
    """Demonstrate basic fork() behavior: parent vs child, PID values."""
    print("DEMO 1: Fork Basics")
    print("-" * 40)
    print(f"[Before fork] PID={os.getpid()}, PPID={os.getppid()}")

    pid = os.fork()

    if pid < 0:
        print("fork() failed!")
        sys.exit(1)
    elif pid == 0:
        # ---------- CHILD PROCESS ----------
        print(f"[Child]  PID={os.getpid()}, PPID={os.getppid()}, fork() returned {pid}")
        # Demonstrate that the child has a COPY of parent's variables
        my_var = "I am the child"
        print(f"[Child]  my_var = {my_var!r}")
        time.sleep(0.1)
        os._exit(0)  # Always use os._exit() in forked children, not sys.exit()
    else:
        # ---------- PARENT PROCESS ----------
        my_var = "I am the parent"
        print(f"[Parent] PID={os.getpid()}, child PID={pid}, fork() returned {pid}")
        print(f"[Parent] my_var = {my_var!r}")
        # Wait for child to finish
        child_pid, status = os.waitpid(pid, 0)
        exit_code = os.WEXITSTATUS(status) if os.WIFEXITED(status) else -1
        print(f"[Parent] Child {child_pid} exited with status {exit_code}")

    print()


# =============================================================================
# DEMO 2: Create a Zombie Process, Observe with ps
# =============================================================================

def demo_2_zombie_process():
    """Create a zombie process and observe it in the process table.

    A zombie exists when a child exits but the parent hasn't called wait().
    We intentionally delay the wait() so you can see the zombie in ps output.
    """
    print("DEMO 2: Zombie Process")
    print("-" * 40)

    pid = os.fork()

    if pid == 0:
        # Child: exit immediately, becoming a zombie until parent waits
        print(f"[Child]  PID={os.getpid()} — exiting immediately to become zombie")
        os._exit(42)
    else:
        # Parent: sleep before calling wait(), creating a window where
        # the child is a zombie
        print(f"[Parent] Child PID={pid} — sleeping 2s to let zombie form...")
        time.sleep(0.5)

        # Show the zombie in ps output
        print(f"\n[Parent] Checking process table for zombie (PID {pid}):")
        try:
            # On macOS, zombie state shows as 'Z' or 'Z+' in the STAT column
            result = subprocess.run(
                ["ps", "-o", "pid,ppid,stat,comm", "-p", str(pid)],
                capture_output=True, text=True, timeout=5
            )
            if result.stdout.strip():
                print(result.stdout)
                if "Z" in result.stdout:
                    print("    ^^^ See the 'Z' state — that's our zombie!")
                else:
                    print("    (Zombie may have already been reaped by the system)")
            else:
                print("    (Process already gone — system reaped it quickly)")
        except Exception as e:
            print(f"    Could not check ps: {e}")

        # Now reap the zombie
        child_pid, status = os.waitpid(pid, 0)
        exit_code = os.WEXITSTATUS(status) if os.WIFEXITED(status) else -1
        print(f"[Parent] Reaped zombie child {child_pid}, exit code = {exit_code}")

        # Verify it's gone
        time.sleep(0.2)
        result = subprocess.run(
            ["ps", "-o", "pid,stat", "-p", str(pid)],
            capture_output=True, text=True
        )
        lines = result.stdout.strip().split("\n")
        if len(lines) <= 1:
            print(f"[Parent] PID {pid} is now completely removed from process table")

    print()


# =============================================================================
# DEMO 3: Process Tree Exploration
# =============================================================================

def demo_3_process_tree():
    """Show parent/child relationships by forking a small tree of processes.

    Creates this tree:
        Parent
        +-- Child A
        |   +-- Grandchild A1
        +-- Child B
    """
    print("DEMO 3: Process Tree")
    print("-" * 40)

    parent_pid = os.getpid()
    children = []

    # Fork Child A
    pid_a = os.fork()
    if pid_a == 0:
        # We are Child A
        print(f"  [Child A]      PID={os.getpid()}, PPID={os.getppid()}")

        # Fork Grandchild A1 from Child A
        pid_a1 = os.fork()
        if pid_a1 == 0:
            # We are Grandchild A1
            print(f"  [Grandchild A1] PID={os.getpid()}, PPID={os.getppid()}")
            time.sleep(0.1)
            os._exit(0)
        else:
            os.waitpid(pid_a1, 0)
            os._exit(0)
    else:
        children.append(pid_a)

    # Fork Child B (only parent reaches here)
    pid_b = os.fork()
    if pid_b == 0:
        # We are Child B
        print(f"  [Child B]      PID={os.getpid()}, PPID={os.getppid()}")
        time.sleep(0.1)
        os._exit(0)
    else:
        children.append(pid_b)

    # Parent waits for all children
    for cpid in children:
        os.waitpid(cpid, 0)

    print(f"\n  Process tree (conceptual):")
    print(f"    Parent (PID {parent_pid})")
    print(f"    +-- Child A (PID {pid_a})")
    print(f"    |   +-- Grandchild A1")
    print(f"    +-- Child B (PID {pid_b})")

    # Show actual process tree using pstree or ps if available
    print(f"\n  Current process's ancestors:")
    current = os.getpid()
    ancestors = []
    try:
        # Walk up the process tree via PPID
        p = current
        for _ in range(5):
            result = subprocess.run(
                ["ps", "-o", "ppid=", "-p", str(p)],
                capture_output=True, text=True, timeout=5
            )
            ppid_str = result.stdout.strip()
            if not ppid_str or ppid_str == "0":
                break
            ancestors.append((p, int(ppid_str)))
            p = int(ppid_str)
        ancestors.append((p, 0))

        for pid_val, ppid_val in reversed(ancestors):
            depth = len(ancestors) - ancestors.index((pid_val, ppid_val)) - 1
            indent = "    " + "  " * depth
            label = " <-- this script" if pid_val == current else ""
            print(f"{indent}PID {pid_val} (PPID {ppid_val}){label}")
    except Exception as e:
        print(f"    Could not walk process tree: {e}")

    print()


# =============================================================================
# DEMO 4: Process State Transitions
# =============================================================================

def demo_4_process_states():
    """Demonstrate process state transitions: Running -> Stopped -> Running.

    Uses SIGSTOP and SIGCONT to move a child between states.
    """
    print("DEMO 4: Process State Transitions")
    print("-" * 40)

    def get_process_state(pid):
        """Get the state character of a process from ps output."""
        try:
            result = subprocess.run(
                ["ps", "-o", "stat=", "-p", str(pid)],
                capture_output=True, text=True, timeout=5
            )
            state = result.stdout.strip()
            return state if state else "?"
        except Exception:
            return "?"

    pid = os.fork()

    if pid == 0:
        # Child: just spin doing light work so we can observe state changes
        count = 0
        while True:
            count += 1
            time.sleep(0.01)
            if count > 1000:
                break
        os._exit(0)
    else:
        time.sleep(0.3)

        # 1. Check initial state (should be S — sleeping in time.sleep)
        state = get_process_state(pid)
        print(f"  Child PID {pid} state after creation: {state}")
        if "S" in state:
            print(f"    -> 'S' = Interruptible Sleep (child is in time.sleep)")

        # 2. Stop the child with SIGSTOP
        print(f"\n  Sending SIGSTOP to child {pid}...")
        os.kill(pid, signal.SIGSTOP)
        time.sleep(0.3)
        state = get_process_state(pid)
        print(f"  Child state after SIGSTOP: {state}")
        if "T" in state:
            print(f"    -> 'T' = Stopped (suspended by signal)")

        # 3. Resume with SIGCONT
        print(f"\n  Sending SIGCONT to child {pid}...")
        os.kill(pid, signal.SIGCONT)
        time.sleep(0.3)
        state = get_process_state(pid)
        print(f"  Child state after SIGCONT: {state}")
        if "S" in state:
            print(f"    -> 'S' = Back to Interruptible Sleep (resumed)")

        # 4. Terminate and observe zombie briefly
        print(f"\n  Sending SIGTERM to child {pid}...")
        os.kill(pid, signal.SIGTERM)
        time.sleep(0.1)
        state = get_process_state(pid)
        print(f"  Child state after SIGTERM (before wait): {state}")
        if "Z" in state:
            print(f"    -> 'Z' = Zombie (exited, waiting to be reaped)")

        # 5. Reap
        os.waitpid(pid, 0)
        print(f"  Child reaped — removed from process table")

        print(f"""
  State transition summary:
    S (sleeping) --SIGSTOP--> T (stopped) --SIGCONT--> S (sleeping)
    S (sleeping) --SIGTERM--> Z (zombie)  --wait()--> [removed]
""")


# =============================================================================
# DEMO 5: Measure fork() Overhead
# =============================================================================

def demo_5_fork_overhead():
    """Measure the time cost of fork() on this system.

    In HFT, you avoid fork() on the hot path because even with CoW,
    duplicating the page table and kernel structures takes microseconds
    to milliseconds depending on process size.
    """
    print("DEMO 5: fork() Overhead Measurement")
    print("-" * 40)

    iterations = 100
    times_us = []

    print(f"  Forking {iterations} times to measure overhead...")
    print(f"  Parent PID: {os.getpid()}")
    print(f"  Platform: {platform.system()} {platform.machine()}")

    for i in range(iterations):
        start = time.perf_counter_ns()
        pid = os.fork()

        if pid == 0:
            # Child: exit immediately
            os._exit(0)
        else:
            # Parent: measure time and reap
            elapsed_ns = time.perf_counter_ns() - start
            times_us.append(elapsed_ns / 1000.0)
            os.waitpid(pid, 0)

    # Statistics
    times_us.sort()
    avg = sum(times_us) / len(times_us)
    median = times_us[len(times_us) // 2]
    p99 = times_us[int(len(times_us) * 0.99)]
    min_t = times_us[0]
    max_t = times_us[-1]

    print(f"\n  Results ({iterations} iterations):")
    print(f"    Min:    {min_t:>10.1f} us")
    print(f"    Median: {median:>10.1f} us")
    print(f"    Mean:   {avg:>10.1f} us")
    print(f"    P99:    {p99:>10.1f} us")
    print(f"    Max:    {max_t:>10.1f} us")

    # Memory footprint context
    try:
        import resource
        usage = resource.getrusage(resource.RUSAGE_SELF)
        rss_mb = usage.ru_maxrss  # On macOS this is in bytes, on Linux in KB
        if platform.system() == "Darwin":
            rss_mb = rss_mb / (1024 * 1024)
        else:
            rss_mb = rss_mb / 1024
        print(f"\n  Parent RSS: {rss_mb:.1f} MB")
        print(f"  (Larger RSS = more page table entries to duplicate on fork)")
    except ImportError:
        pass

    # Histogram
    print(f"\n  Distribution (log scale):")
    buckets = [0, 100, 200, 500, 1000, 5000, 10000, float('inf')]
    labels = ["<100", "100-200", "200-500", "500-1K", "1K-5K", "5K-10K", ">10K"]
    counts = [0] * len(labels)
    for t in times_us:
        for j in range(len(buckets) - 1):
            if buckets[j] <= t < buckets[j + 1]:
                counts[j] += 1
                break

    max_count = max(counts) if max(counts) > 0 else 1
    for label, count in zip(labels, counts):
        bar_len = int(40 * count / max_count)
        bar = "#" * bar_len
        if count > 0:
            print(f"    {label:>8s} us | {bar} ({count})")

    print(f"""
  HFT Insight:
    fork() takes {avg:.0f}us on average on this machine.
    At a tick-to-trade budget of 1-10us, fork() on the hot path
    would blow the entire latency budget. HFT systems pre-fork
    all processes at startup and never fork during trading hours.
    Some systems disable fork() entirely via seccomp filters.
""")


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 3: PROCESSES")
    print("=" * 60 + "\n")

    # Safety check: fork() requires Unix-like OS
    if platform.system() not in ("Darwin", "Linux"):
        print("WARNING: fork() demos require macOS or Linux.")
        print(f"Detected platform: {platform.system()}")
        print("Some demos may not work correctly.\n")

    demo_1_fork_basics()

    print("=" * 60)
    demo_2_zombie_process()

    print("=" * 60)
    demo_3_process_tree()

    print("=" * 60)
    demo_4_process_states()

    print("=" * 60)
    demo_5_fork_overhead()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
  1. A process = program + execution context (address space, PCB, PID).
     fork() creates a child process; exec() replaces it with a new program.

  2. fork() uses Copy-on-Write (CoW): pages are shared until modified.
     This makes fork() cheap for fork+exec patterns (like shells),
     but CoW faults on write-heavy workloads can cause latency spikes.

  3. Process states: R (running/runnable), S (sleeping), D (disk sleep),
     T (stopped), Z (zombie). Know the state machine cold for interviews.

  4. Zombies occur when a child exits before the parent calls wait().
     They waste PID table entries. Always reap your children — use
     waitpid(), SIGCHLD handlers, or the double-fork trick.

  5. Context switches are expensive: not from register save/restore
     (~1us), but from TLB flushes and cache pollution (100us+ effective
     cost). HFT systems pin threads to cores to avoid them entirely.

  6. HFT process architecture: major components (market data, strategy,
     risk, execution) run as separate processes for fault isolation,
     communicating via shared memory. Within each process, multiple
     threads handle parallel work without IPC overhead.

  7. Never fork() on the hot path in HFT. Pre-fork at startup.
     fork() overhead scales with process size (page table duplication).
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Arpaci-Dusseau & Arpaci-Dusseau, "Operating Systems: Three Easy
#   Pieces" (2018) -- process virtualization chapters.
#   https://pages.cs.wisc.edu/~remzi/OSTEP/
# - Silberschatz, Galvin & Gagne, "Operating System Concepts" (10th ed.,
#   2018) -- standard reference for processes and OS structure. (no URL)
# - Ritchie & Thompson, "The UNIX Time-Sharing System" (1974, CACM
#   17(7)) -- origin of the process/file abstractions.
# - fork(2) -- process creation via copy-on-write.
#   https://man7.org/linux/man-pages/man2/fork.2.html
# - execve(2) -- replacing the process image.
#   https://man7.org/linux/man-pages/man2/execve.2.html
# =============================================================================
