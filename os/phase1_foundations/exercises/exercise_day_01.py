"""
Exercise -- Day 1: What Is an OS?
==================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_01.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: In a modern x86-64 CPU, which protection ring does the Linux kernel
    execute in?
    A) Ring 3
    B) Ring 1
    C) Ring 0
    D) Ring -1

Q2: Which of the following is a system call, NOT a standard library wrapper?
    A) printf()
    B) malloc()
    C) write(2)
    D) strlen()

Q3: In a microkernel architecture, which component runs in user space?
    A) Interrupt handlers
    B) CPU scheduler
    C) File system driver
    D) Page table management

Q4: What is the primary purpose of the syscall boundary between kernel
    and user space?
    A) Improve application performance by batching I/O
    B) Protect kernel memory and hardware from unprivileged code
    C) Allow multiple programming languages to coexist
    D) Enable dynamic linking of shared libraries

Q5: Which statement about monolithic kernels is TRUE from an HFT latency
    perspective?
    A) They always have lower tail latency than microkernels
    B) Syscalls are slower because the kernel is larger
    C) In-kernel drivers avoid user-kernel context switches for I/O
    D) They cannot support kernel bypass networking (DPDK)

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = C  Ring 0 is "supervisor mode." Ring 3 is user space. Ring -1 is the
        hypervisor (VMX root) but the kernel itself runs in Ring 0.

Q2 = C  write(2) is the actual POSIX syscall. printf() and malloc() are
        libc wrappers that may or may not invoke syscalls internally.
        strlen() is pure computation with no kernel involvement.

Q3 = C  In a microkernel (e.g., L4, QNX), file system and device drivers
        run as user-space servers. The kernel retains only scheduling,
        IPC, and basic memory management.

Q4 = B  The syscall boundary enforces privilege separation. User code
        cannot directly access hardware or kernel data structures,
        preventing bugs or malice from corrupting the system.

Q5 = C  Monolithic kernels keep drivers in kernel space, so device I/O
        does not require extra user-kernel transitions. This is why
        many HFT firms still prefer tuned monolithic kernels (Linux)
        for NIC-to-application paths when not using full kernel bypass.
"""

import os
import sys
import time
import ctypes
import subprocess
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Easy    Time limit: 10 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# EXERCISE 1: Identify Syscall vs Library Call
# =============================================================================
def exercise_1():
    """
    TODO: Classify each operation below as 'syscall' or 'library'.
    Return a dict mapping the operation name to its classification.

    Operations to classify:
        "getpid"   - get the current process ID
        "strlen"   - compute length of a string
        "open"     - open a file descriptor
        "qsort"    - sort an array in memory
        "mmap"     - map memory pages
    """
    classifications = {
        "getpid": "???",
        "strlen": "???",
        "open":   "???",
        "qsort":  "???",
        "mmap":   "???",
    }
    return classifications


# =============================================================================
# EXERCISE 2: Measure Syscall Overhead
# =============================================================================
def exercise_2(iterations=100_000):
    """
    TODO: Measure the average time of a trivial syscall (os.getpid())
    versus a pure-Python no-op function call.

    Steps:
        1. Time `iterations` calls to os.getpid() using time.perf_counter_ns().
        2. Time `iterations` calls to a no-op lambda (lambda: None).
        3. Return a dict with keys:
           - "syscall_ns":  average nanoseconds per os.getpid() call
           - "noop_ns":     average nanoseconds per no-op call
           - "ratio":       syscall_ns / noop_ns (how many times slower)
    """
    pass


# =============================================================================
# EXERCISE 3: Explore Process Information via /proc (or sysctl on macOS)
# =============================================================================
def exercise_3():
    """
    TODO: Collect information about the current process WITHOUT using
    the `psutil` library. Use only os/subprocess and the system itself.

    Return a dict with:
        - "pid":        current process ID (int)
        - "ppid":       parent process ID (int)
        - "uid":        effective user ID (int)
        - "cwd":        current working directory (str)
        - "num_fds":    number of currently open file descriptors (int)
                        Hint on macOS: count entries returned by os.listdir
                        on /dev/fd, or use subprocess with lsof.
    """
    pass


# =============================================================================
# EXERCISE 4: Kernel Architecture Comparison
# =============================================================================
def exercise_4():
    """
    TODO: Build a comparison table of monolithic vs microkernel architectures.

    Return a list of dicts, each with keys:
        "feature", "monolithic", "microkernel"

    Include at least these features:
        1. "driver_location"       - where device drivers run
        2. "ipc_overhead"          - relative IPC cost
        3. "failure_isolation"     - what happens when a driver crashes
        4. "syscall_latency"       - relative syscall cost
        5. "example_os"            - real-world example OS
    """
    pass


# =============================================================================
# EXERCISE 5: Syscall Tracing (macOS: dtruss/dtrace, or strace concept)
# =============================================================================
def exercise_5():
    """
    TODO: Write a function that demonstrates how many syscalls a simple
    Python operation triggers.

    Steps:
        1. Write a small string to a temporary file using open()/write()/close()
           style (use os.open, os.write, os.close -- raw syscall wrappers).
        2. Read it back using os.open, os.read, os.close.
        3. Remove the file with os.unlink.
        4. Return a list of strings describing each raw OS call you made,
           e.g., ["os.open(tmpfile, O_WRONLY|O_CREAT)", "os.write(fd, data)", ...]

    This exercise builds intuition for what the kernel actually sees.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """Classify operations as syscall or library call."""
    classifications = {
        "getpid": "syscall",   # Directly queries kernel for PID
        "strlen": "library",   # Pure computation, no kernel involvement
        "open":   "syscall",   # Kernel must allocate a file descriptor
        "qsort":  "library",   # Sorting happens entirely in user space
        "mmap":   "syscall",   # Kernel must manipulate page tables
    }
    print("  Syscall vs Library Classification:")
    for op, kind in classifications.items():
        marker = "[KERNEL]" if kind == "syscall" else "[USER]  "
        print(f"    {marker} {op}")
    return classifications


def solution_2(iterations=100_000):
    """Measure syscall overhead vs no-op function call."""
    noop = lambda: None  # noqa: E731

    # Measure syscall (getpid)
    start = time.perf_counter_ns()
    for _ in range(iterations):
        os.getpid()
    syscall_total = time.perf_counter_ns() - start

    # Measure no-op
    start = time.perf_counter_ns()
    for _ in range(iterations):
        noop()
    noop_total = time.perf_counter_ns() - start

    syscall_avg = syscall_total / iterations
    noop_avg = noop_total / iterations
    ratio = syscall_avg / noop_avg if noop_avg > 0 else float("inf")

    result = {
        "syscall_ns": round(syscall_avg, 1),
        "noop_ns": round(noop_avg, 1),
        "ratio": round(ratio, 1),
    }
    print(f"  getpid() avg:   {result['syscall_ns']:>8.1f} ns")
    print(f"  no-op avg:      {result['noop_ns']:>8.1f} ns")
    print(f"  Overhead ratio: {result['ratio']:>8.1f}x")
    print(f"  ({iterations:,} iterations each)")
    return result


def solution_3():
    """Collect process information using OS primitives."""
    pid = os.getpid()
    ppid = os.getppid()
    uid = os.getuid()
    cwd = os.getcwd()

    # Count open file descriptors
    # macOS exposes /dev/fd as a virtual directory listing open FDs
    try:
        num_fds = len(os.listdir("/dev/fd"))
    except OSError:
        # Fallback: try iterating possible FD numbers
        num_fds = 0
        for fd in range(1024):
            try:
                os.fstat(fd)
                num_fds += 1
            except OSError:
                pass

    result = {
        "pid": pid,
        "ppid": ppid,
        "uid": uid,
        "cwd": cwd,
        "num_fds": num_fds,
    }
    print("  Process Information:")
    for key, val in result.items():
        print(f"    {key:>10}: {val}")
    return result


def solution_4():
    """Kernel architecture comparison table."""
    table = [
        {
            "feature": "driver_location",
            "monolithic": "Kernel space (Ring 0)",
            "microkernel": "User space (Ring 3 servers)",
        },
        {
            "feature": "ipc_overhead",
            "monolithic": "Low (direct function calls)",
            "microkernel": "Higher (message passing between processes)",
        },
        {
            "feature": "failure_isolation",
            "monolithic": "Driver crash can panic entire kernel",
            "microkernel": "Driver crash isolated; can restart server",
        },
        {
            "feature": "syscall_latency",
            "monolithic": "Lower (single context switch)",
            "microkernel": "Higher (may require multiple IPC hops)",
        },
        {
            "feature": "example_os",
            "monolithic": "Linux, FreeBSD",
            "microkernel": "QNX, L4, MINIX 3",
        },
    ]

    # Pretty-print
    print("  Monolithic vs Microkernel Comparison:")
    print(f"  {'Feature':<22} {'Monolithic':<38} {'Microkernel'}")
    print("  " + "-" * 95)
    for row in table:
        print(f"  {row['feature']:<22} {row['monolithic']:<38} {row['microkernel']}")
    return table


def solution_5():
    """Demonstrate raw syscall wrappers for file I/O."""
    import tempfile

    tmpdir = tempfile.gettempdir()
    tmpfile = os.path.join(tmpdir, "os_exercise_day01.tmp")
    data = b"Hello from raw syscalls!\n"
    trace = []

    # Write
    fd = os.open(tmpfile, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
    trace.append(f"os.open({tmpfile!r}, O_WRONLY|O_CREAT|O_TRUNC) -> fd={fd}")

    written = os.write(fd, data)
    trace.append(f"os.write(fd={fd}, {len(data)} bytes) -> wrote {written}")

    os.close(fd)
    trace.append(f"os.close(fd={fd})")

    # Read
    fd = os.open(tmpfile, os.O_RDONLY)
    trace.append(f"os.open({tmpfile!r}, O_RDONLY) -> fd={fd}")

    content = os.read(fd, 4096)
    trace.append(f"os.read(fd={fd}, 4096) -> got {len(content)} bytes")

    os.close(fd)
    trace.append(f"os.close(fd={fd})")

    # Cleanup
    os.unlink(tmpfile)
    trace.append(f"os.unlink({tmpfile!r})")

    print("  Raw Syscall Trace:")
    for i, entry in enumerate(trace, 1):
        print(f"    [{i}] {entry}")
    print(f"\n  Total raw OS calls: {len(trace)}")
    print(f"  Data round-tripped: {content.decode().strip()!r}")
    return trace


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 1: WHAT IS AN OS?")
    print("=" * 60)

    print("\n--- Solution 1: Syscall vs Library Classification ---")
    solution_1()

    print("\n--- Solution 2: Syscall Overhead Measurement ---")
    solution_2()

    print("\n--- Solution 3: Process Information ---")
    solution_3()

    print("\n--- Solution 4: Kernel Architecture Comparison ---")
    solution_4()

    print("\n--- Solution 5: Raw Syscall Tracing ---")
    solution_5()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
