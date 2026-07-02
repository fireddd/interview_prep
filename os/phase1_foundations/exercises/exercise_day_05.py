"""
Exercise -- Day 5: System Calls Deep Dive
==========================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_05.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: On x86-64, what is the primary advantage of the `syscall` instruction
    over the legacy `int 0x80` mechanism?
    A) syscall supports more system call numbers (>256)
    B) syscall avoids the IDT lookup and privilege-level checks through
       the interrupt gate, using MSRs instead for a faster transition
    C) syscall automatically batches multiple system calls together
    D) syscall bypasses the kernel entirely and runs in userspace

Q2: The vDSO (Linux) / commpage (macOS) accelerates certain syscalls by:
    A) Caching the result of the previous syscall and returning it
    B) Mapping a kernel-provided page into userspace so calls like
       gettimeofday() execute without a ring transition
    C) Running the syscall on a dedicated CPU core to avoid contention
    D) Using shared memory between all processes to amortize the cost

Q3: In HFT, which syscall is MOST likely on the hot path?
    A) fork()
    B) clock_gettime() / gettimeofday()
    C) open()
    D) exec()

Q4: Why does strace/dtruss make the traced process much slower?
    A) The tracer disables CPU caching for the traced process
    B) Each syscall triggers a ptrace stop, context-switching to the
       tracer and back, adding hundreds of microseconds per call
    C) The kernel recompiles syscall handlers in debug mode
    D) The traced process is moved to a low-priority scheduling class

Q5: With vDSO, clock_gettime() takes approximately:
    A) Same cost as a real syscall -- vDSO provides no benefit
    B) ~20ns (userspace read of mapped memory) vs ~200-500ns (real
       syscall with ring transition)
    C) ~1us (vDSO) vs ~10us (real syscall)
    D) vDSO is slower because it adds an extra indirection layer

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  syscall uses MSRs for target RIP and kernel stack pointer,
        avoiding IDT lookup and interrupt-gate checks. Saves ~40-100 cycles.
Q2 = B  A kernel-maintained page is mapped into every process. Functions
        like gettimeofday() read it in ring 3 with no mode switch.
Q3 = B  clock_gettime is called on every tick for timestamps and latency
        measurement. HFT firms use vDSO, RDTSC, or HW timestamping.
Q4 = B  ptrace stops the tracee at each syscall entry/exit, context-
        switches to the tracer, then resumes. 10-100x slowdown.
Q5 = B  vDSO reads a kernel-updated page (~15-25ns). A real syscall
        needs ring transition + register save/restore (~200-500ns).
"""

import ctypes
import ctypes.util
import os
import platform
import re
import subprocess
import time
from collections import defaultdict
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Easy    Time limit: 10 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Raw Syscall with ctypes
# =============================================================================
def exercise_1():
    """
    Call getpid() through libc via ctypes, bypassing os.getpid().
    Load libc with ctypes.util.find_library("c").
    TODO: Load libc, call libc.getpid(), compare with os.getpid().
    """
    libc = None  # TODO: ctypes.CDLL(ctypes.util.find_library("c"))
    libc_pid = None  # TODO: libc.getpid()
    python_pid = None  # TODO: os.getpid()
    print(f"libc: {libc_pid}  os: {python_pid}  match: {libc_pid == python_pid}")


# =============================================================================
# EXERCISE 2: Measure Syscall Overhead
# =============================================================================
def exercise_2():
    """
    Benchmark per-call cost (ns) of these operations over N=100_000 iters:
      a) os.getpid()          -- may be cached by libc
      b) time.time()          -- commpage/vDSO-accelerated
      c) os.open+os.close     -- file descriptor syscall pair
      d) os.read /dev/zero    -- I/O syscall (1 byte)
    Use time.perf_counter_ns() for measurement.
    TODO: Fill in each benchmark loop and compute avg ns/call.
    """
    N = 100_000
    getpid_ns = 0  # TODO
    time_ns = 0  # TODO
    open_close_ns = 0  # TODO
    read_ns = 0  # TODO
    print(f"{'Operation':<25} {'ns/call':>10}")
    print("-" * 37)
    for label, val in [("os.getpid()", getpid_ns), ("time.time()", time_ns),
                       ("open+close", open_close_ns), ("read 1B", read_ns)]:
        print(f"{label:<25} {val:>10.1f}")


# =============================================================================
# EXERCISE 3: Syscall Categorizer
# =============================================================================
def exercise_3():
    """
    Parse dtruss-style output, categorize each syscall into:
      FILE_IO, PROCESS, MEMORY, NETWORK, SIGNAL, OTHER
    TODO: Extract syscall name (word before '('), classify, count.
    Return dict: {category: {syscall_name: count}}.
    """
    sample = [
        "open(\"/dev/null\", 0x0)         = 3 0",
        "fstat64(0x3, 0x7FF7B2A0)        = 0 0",
        "read(0x3, \"\\0\", 0x1)           = 1 0",
        "close(0x3)                       = 0 0",
        "mmap(0x0, 0x1000, 0x3)          = 0x1004D3000 0",
        "socket(0x2, 0x1, 0x0)           = 4 0",
        "connect(0x4, 0x7FF7B2B0)        = 0 0",
        "getpid(0x0, 0x0, 0x0)           = 1234 0",
        "sigaction(0x2, 0x7FF7B2C0)      = 0 0",
        "write(0x1, \"hello\\n\", 0x6)     = 6 0",
        "mprotect(0x100000, 0x1000)      = 0 0",
        "select(0x5, 0x7FF7B2D0)         = 1 0",
    ]

    def categorize(lines):
        result = defaultdict(lambda: defaultdict(int))
        # TODO: parse and categorize
        return result

    for cat, calls in sorted(categorize(sample).items()):
        print(f"  {cat}:")
        for name, n in sorted(calls.items()):
            print(f"    {name:<20} x{n}")


# =============================================================================
# EXERCISE 4: Commpage / vDSO Timing Exploration
# =============================================================================
def exercise_4():
    """
    Show that commpage-accelerated calls are faster than real syscalls.
    Benchmark over N=200_000 iterations:
      a) time.time()            -- commpage
      b) ctypes gettimeofday()  -- commpage via libc
      c) os.getpid()            -- may be cached
      d) os.stat("/dev/null")   -- always a real syscall
    TODO: Set up ctypes gettimeofday (Timeval struct), benchmark each.
    Hint: class Timeval(ctypes.Structure):
              _fields_ = [("tv_sec", ctypes.c_long), ("tv_usec", ctypes.c_int32)]
    """
    N = 200_000
    time_ns = 0  # TODO
    gtod_ns = 0  # TODO
    getpid_ns = 0  # TODO
    stat_ns = 0  # TODO
    print(f"{'Operation':<28} {'ns/call':>10}  Note")
    print("-" * 60)
    for label, val, note in [
        ("time.time()", time_ns, "commpage"),
        ("ctypes gettimeofday()", gtod_ns, "commpage"),
        ("os.getpid()", getpid_ns, "cached?"),
        ("os.stat(\"/dev/null\")", stat_ns, "real syscall"),
    ]:
        print(f"{label:<28} {val:>10.1f}  {note}")


# =============================================================================
# EXERCISE 5: Syscall Tracer Wrapper (macOS: dtruss)
# =============================================================================
def exercise_5():
    """
    Run a command under dtruss (macOS) or strace (Linux), parse the
    summary, print top-10 syscalls by count. Falls back to sample data
    if dtruss/strace is unavailable.
    TODO:
      1. Detect platform (Darwin vs Linux).
      2. Build trace command: dtruss -c (macOS) or strace -c (Linux).
      3. Run via subprocess.run, capture stderr.
      4. Parse summary lines into {syscall: count}.
      5. Print top-10 by count.
    """
    SAMPLE = """\
CALL                                        COUNT
open                                           12
close                                          12
read                                           45
write                                           8
mmap                                           23
mprotect                                       14
stat64                                         31
fstat64                                        18
ioctl                                           5
fcntl                                           3
getpid                                          2
sigaction                                       6
munmap                                          7
access                                          4
"""

    def parse_summary(text):
        counts = {}
        # TODO: parse each line into {name: count}
        return counts

    result = parse_summary(SAMPLE)
    print(f"  {'Syscall':<20} {'Count':>8}")
    print("  " + "-" * 30)
    for name, count in sorted(result.items(), key=lambda x: -x[1])[:10]:
        print(f"  {name:<20} {count:>8}")


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    print("--- Solution 1: Raw Syscall with ctypes ---")
    libc = ctypes.CDLL(ctypes.util.find_library("c"))
    libc_pid = libc.getpid()
    python_pid = os.getpid()
    assert libc_pid == python_pid, "PIDs must match"
    print(f"  libc: {libc_pid}  os: {python_pid}  match: True\n")


def solution_2():
    print("--- Solution 2: Syscall Overhead Benchmark ---")
    N = 100_000

    start = time.perf_counter_ns()
    for _ in range(N):
        os.getpid()
    getpid_ns = (time.perf_counter_ns() - start) / N

    start = time.perf_counter_ns()
    for _ in range(N):
        time.time()
    time_ns = (time.perf_counter_ns() - start) / N

    start = time.perf_counter_ns()
    for _ in range(N):
        fd = os.open("/dev/null", os.O_RDONLY)
        os.close(fd)
    open_close_ns = (time.perf_counter_ns() - start) / N

    fd = os.open("/dev/zero", os.O_RDONLY)
    start = time.perf_counter_ns()
    for _ in range(N):
        os.read(fd, 1)
    read_ns = (time.perf_counter_ns() - start) / N
    os.close(fd)

    print(f"  {'Operation':<25} {'ns/call':>10}")
    print("  " + "-" * 37)
    for label, val in [("os.getpid()", getpid_ns), ("time.time()", time_ns),
                       ("open+close", open_close_ns), ("read 1B", read_ns)]:
        print(f"  {label:<25} {val:>10.1f}")
    print("  (commpage calls should be fastest; open+close slowest)\n")


def solution_3():
    print("--- Solution 3: Syscall Categorizer ---")
    CAT_MAP = {
        "FILE_IO": {"open", "close", "read", "write", "stat", "fstat",
                     "lstat", "access", "unlink", "rename", "lseek",
                     "openat", "stat64", "fstat64", "open_nocancel"},
        "PROCESS": {"fork", "vfork", "execve", "exit", "wait4", "kill",
                     "getpid", "posix_spawn"},
        "MEMORY":  {"mmap", "munmap", "mprotect", "brk", "madvise"},
        "NETWORK": {"socket", "bind", "listen", "accept", "connect",
                     "send", "recv", "sendto", "recvfrom", "select", "poll"},
        "SIGNAL":  {"sigaction", "sigprocmask", "sigreturn", "sigaltstack"},
    }
    sample = ["open(\"/dev/null\", 0x0)   = 3 0",
              "fstat64(0x3, 0x7FF7B2A0)  = 0 0",
              "read(0x3, \"\\0\", 0x1)     = 1 0",
              "close(0x3)                 = 0 0",
              "mmap(0x0, 0x1000, 0x3)    = 0x1004D3000 0",
              "socket(0x2, 0x1, 0x0)     = 4 0",
              "connect(0x4, 0x7FF7B2B0)  = 0 0",
              "getpid(0x0, 0x0, 0x0)     = 1234 0",
              "sigaction(0x2, 0x7FF7B2C0) = 0 0",
              "write(0x1, \"hello\", 0x6)  = 6 0",
              "mprotect(0x100000, 0x1000) = 0 0",
              "select(0x5, 0x7FF7B2D0)   = 1 0"]

    def classify(name):
        for cat, names in CAT_MAP.items():
            if name in names:
                return cat
        return "OTHER"

    categories = defaultdict(lambda: defaultdict(int))
    for line in sample:
        m = re.match(r"(\w+)\(", line.strip())
        if m:
            name = m.group(1)
            categories[classify(name)][name] += 1

    for cat, calls in sorted(categories.items()):
        print(f"  {cat}:")
        for name, n in sorted(calls.items()):
            print(f"    {name:<20} x{n}")
    print()


def solution_4():
    print("--- Solution 4: Commpage / vDSO Timing ---")
    N = 200_000
    libc = ctypes.CDLL(ctypes.util.find_library("c"))

    class Timeval(ctypes.Structure):
        _fields_ = [("tv_sec", ctypes.c_long), ("tv_usec", ctypes.c_int32)]

    tv = Timeval()
    libc.gettimeofday.argtypes = [ctypes.POINTER(Timeval), ctypes.c_void_p]
    libc.gettimeofday.restype = ctypes.c_int

    results = {}
    for label, fn in [("time.time()", lambda: time.time()),
                      ("gettimeofday()", lambda: libc.gettimeofday(
                          ctypes.byref(tv), None)),
                      ("os.getpid()", lambda: os.getpid()),
                      ("os.stat()", lambda: os.stat("/dev/null"))]:
        start = time.perf_counter_ns()
        for _ in range(N):
            fn()
        results[label] = (time.perf_counter_ns() - start) / N

    print(f"  {'Operation':<28} {'ns/call':>10}")
    print("  " + "-" * 40)
    for label, val in results.items():
        print(f"  {label:<28} {val:>10.1f}")
    print("  Insight: time calls use commpage (no ring transition).")
    print("  HFT uses RDTSC for ~5-10ns timestamps.\n")


def solution_5():
    print("--- Solution 5: Syscall Tracer Wrapper ---")
    SAMPLE = ("CALL  COUNT\nopen  12\nclose  12\nread  45\nwrite  8\n"
              "mmap  23\nmprotect  14\nstat64  31\nfstat64  18\n"
              "ioctl  5\nfcntl  3\ngetpid  2\nsigaction  6\n"
              "munmap  7\naccess  4\n")

    def parse_summary(text):
        counts = {}
        for line in text.strip().splitlines():
            line = line.strip()
            if not line or line.startswith("CALL") or line.startswith("-"):
                continue
            parts = line.split()
            if len(parts) >= 2:
                try:
                    counts[parts[0]] = int(parts[-1])
                except ValueError:
                    pass
        return counts

    def trace_command(cmd):
        is_darwin = platform.system() == "Darwin"
        trace_cmd = (["sudo", "dtruss", "-c"] if is_darwin
                     else ["strace", "-c"])
        trace_cmd += cmd.split() if isinstance(cmd, str) else cmd
        try:
            r = subprocess.run(trace_cmd, capture_output=True,
                               text=True, timeout=10)
            parsed = parse_summary(r.stderr or r.stdout)
            if parsed:
                return parsed
        except (subprocess.TimeoutExpired, FileNotFoundError, PermissionError):
            pass
        print("  (Using sample -- dtruss/strace unavailable)")
        return parse_summary(SAMPLE)

    result = trace_command("echo hello")
    total = sum(result.values())
    print(f"  {'Syscall':<20} {'Count':>8} {'Pct':>7}")
    print("  " + "-" * 37)
    for name, count in sorted(result.items(), key=lambda x: -x[1])[:10]:
        print(f"  {name:<20} {count:>8} {100*count/total:>6.1f}%")
    print(f"  Total: {total}\n")


# =====================================================================
# MAIN
# =====================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 5: SYSTEM CALLS DEEP DIVE")
    print("=" * 60 + "\n")

    for label, fn in [("1: Raw Syscall", solution_1),
                      ("2: Overhead Benchmark", solution_2),
                      ("3: Syscall Categorizer", solution_3),
                      ("4: Commpage/vDSO Timing", solution_4),
                      ("5: Tracer Wrapper", solution_5)]:
        print("=" * 60)
        print(f"  Running Solution {label}")
        print("=" * 60 + "\n")
        try:
            fn()
        except Exception as e:
            print(f"  Error: {e}\n")
