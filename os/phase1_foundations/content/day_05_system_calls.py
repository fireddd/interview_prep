"""
Day 5: System Calls Deep Dive
==============================

Topics Covered:
    - Syscall mechanism (int 0x80 / syscall instruction), syscall table
    - strace/dtruss usage, syscall overhead measurement
    - vDSO optimization and HFT timestamp techniques
    - Raw syscalls via ctypes, Python-to-syscall translation

Target Audience: HFT firm interviews (HRT, Jane Street, Jump Trading, Citadel)

=============================================================================
SECTION 1: SYSCALL MECHANISM
=============================================================================

A system call (syscall) is the ONLY controlled entry point from user space
into kernel space. Every I/O, memory allocation, process operation, and
network packet ultimately funnels through a syscall. Understanding the
exact cost of each transition is critical for latency-sensitive systems.

How a syscall works (x86-64 Linux):
------------------------------------
  1. User code loads syscall NUMBER into RAX
  2. Arguments go into RDI, RSI, RDX, R10, R8, R9  (up to 6 args)
  3. Execute the SYSCALL instruction (replaces legacy INT 0x80)
  4. CPU switches to Ring 0 (kernel mode), jumps to entry_SYSCALL_64
  5. Kernel dispatches via sys_call_table[RAX]
  6. Kernel executes handler, stores return value in RAX
  7. SYSRET instruction returns to Ring 3 (user mode)

On macOS (x86-64), the convention is similar but syscall numbers differ
and are offset: Unix syscalls use class 2 (number | 0x2000000).
On macOS ARM64 (Apple Silicon), syscalls go through SVC #0x80.

ASCII DIAGRAM - Syscall Flow:

    USER SPACE (Ring 3)                 KERNEL SPACE (Ring 0)
    ===================                 =====================

    +------------------+
    | Application Code |
    | mov rax, 39      |  (getpid)
    | syscall           |
    +--------+---------+
             |
             | CPU mode switch
             | (Ring 3 -> Ring 0)
             | ~100-200 ns overhead
             |
             v
    +--------+---------+                +---------------------+
    | SYSCALL Entry     |  ==========>  | entry_SYSCALL_64    |
    | (MSR_LSTAR)       |               | - save registers    |
    +-------------------+               | - SWAPGS            |
                                        | - switch stack      |
                                        +----------+----------+
                                                   |
                                                   v
                                        +----------+----------+
                                        | sys_call_table[rax] |
                                        | lookup + dispatch   |
                                        +----------+----------+
                                                   |
                                                   v
                                        +----------+----------+
                                        | Syscall Handler     |
                                        | (e.g., sys_getpid)  |
                                        | - do actual work    |
                                        | - set return in rax |
                                        +----------+----------+
                                                   |
                                                   v
                                        +----------+----------+
                                        | SYSRET / IRET       |
                                        | - restore registers |
                                        | - Ring 0 -> Ring 3  |
                                        +----------+----------+
                                                   |
             +-------------------------------------+
             |
             v
    +--------+---------+
    | Application Code |
    | (return value     |
    |  now in rax)      |
    +------------------+


SYSCALL TABLE (partial, x86-64 Linux):

    +--------+-------------------+------+------+------+------+------+------+
    |  NR    |  Name             | RDI  | RSI  | RDX  | R10  | R8   | R9   |
    +--------+-------------------+------+------+------+------+------+------+
    |   0    | read              | fd   | buf  | count|      |      |      |
    |   1    | write             | fd   | buf  | count|      |      |      |
    |   2    | open              | path | flags| mode |      |      |      |
    |   3    | close             | fd   |      |      |      |      |      |
    |  39    | getpid            |      |      |      |      |      |      |
    |  60    | exit              | code |      |      |      |      |      |
    |  96    | gettimeofday      | tv   | tz   |      |      |      |      |
    | 228    | clock_gettime     | clk  | tp   |      |      |      |      |
    | 318    | getrandom         | buf  | len  | flags|      |      |      |
    +--------+-------------------+------+------+------+------+------+------+

macOS SYSCALL NUMBERS (x86-64, class 2 = 0x2000000):
    getpid      = 0x2000014  (20)
    gettimeofday = 0x2000074  (116)
    write       = 0x2000004  (4)

macOS SYSCALL NUMBERS (ARM64 / Apple Silicon):
    Same logical numbers (20, 116, 4 etc.) but invoked via SVC #0x80.
    The Mach-O ABI passes args in X0-X5, syscall number in X16.

=============================================================================
SECTION 2: vDSO / COMMPAGE - AVOIDING SYSCALLS ENTIRELY
=============================================================================

The vDSO (Virtual Dynamic Shared Object) is a small shared library that
the kernel maps into EVERY process's address space. It provides user-space
implementations of select syscalls that don't actually need kernel mode:

    - clock_gettime()    reads the kernel's time page directly
    - gettimeofday()     same mechanism
    - getcpu()           reads GDT entry
    - time()             simple wrapper

On macOS, the equivalent is the COMMPAGE: a shared memory page mapped at
a fixed address (0x00007fffffe00000 on x86-64, 0xFFFFFC000 on ARM64)
containing time data updated by the kernel.

ASCII DIAGRAM - vDSO Mapping:

    Process Virtual Address Space
    +---------------------------+  0xFFFFFFFFFFFF
    |       Kernel Space        |  (not accessible from Ring 3)
    +---------------------------+  0x7FFFFFFFFFFF (canonical boundary)
    |         Stack             |
    |           |               |
    |           v               |
    |                           |
    |     [ vDSO / commpage ]   |  <-- Kernel-mapped, user-readable
    |     clock_gettime() impl  |      NO ring transition needed!
    |     gettimeofday() impl   |      Reads shared time page
    |                           |
    |           ^               |
    |           |               |
    |         Heap              |
    +---------------------------+
    |     .text / .data / .bss  |
    +---------------------------+  0x000000400000
    |       (unmapped)          |
    +---------------------------+  0x000000000000

WHY THIS MATTERS FOR HFT:
    A regular clock_gettime syscall costs ~200-300ns (Ring 3->0->3).
    Via vDSO, the same call costs ~20-30ns (pure user-space memory read).
    At 10 million timestamps/second, that is:
        Syscall:  200ns * 10M = 2.0 seconds of CPU time
        vDSO:      25ns * 10M = 0.25 seconds of CPU time
    => 8x reduction. For an HFT strategy running at microsecond
       granularity, this is the difference between competitive and not.

    Jump Trading and HRT both use RDTSC (read timestamp counter) with
    calibrated TSC frequencies for sub-nanosecond timestamps when even
    vDSO is too slow. But vDSO/commpage is the first optimization step.

=============================================================================
SECTION 3: strace / dtruss - TRACING SYSCALLS
=============================================================================

strace (Linux) and dtruss (macOS) intercept and log every syscall a
process makes. Essential for debugging and performance analysis.

Usage:
    Linux:   strace -c ./my_program        (summary of syscall counts)
             strace -e trace=read,write     (filter specific syscalls)
             strace -T ./my_program        (show time spent in each)
    macOS:   sudo dtruss ./my_program      (requires root / SIP disabled)
             sudo dtruss -c ./my_program   (summary mode)

WARNING: On modern macOS with SIP (System Integrity Protection) enabled,
dtruss may not work on system binaries. It works on user-compiled programs
and scripts run via an uninstrumented interpreter.

=============================================================================
INTERVIEW Q&A
=============================================================================

INTERVIEW: Q: What is the difference between INT 0x80 and the SYSCALL
              instruction on x86-64?
           A: INT 0x80 is the legacy 32-bit syscall mechanism. It triggers
              a software interrupt, which goes through the IDT (Interrupt
              Descriptor Table), saves full CPU state, and is SLOW (~400ns).
              The SYSCALL instruction (introduced with AMD64) uses MSRs
              (Model Specific Registers) to jump directly to the kernel
              entry point, avoiding the IDT. It saves only RIP and RFLAGS
              (via RCX and R11), making it ~2x faster (~150-200ns).
              On x86-64 Linux, all 64-bit code uses SYSCALL. INT 0x80 is
              only used for 32-bit compatibility and uses a DIFFERENT
              syscall number table.

INTERVIEW: Q: Explain vDSO and why it matters for latency-sensitive
              applications like HFT systems.
           A: The vDSO (Virtual Dynamic Shared Object) is a small shared
              library that the kernel maps into every process's address
              space. It contains user-space implementations of certain
              "safe" syscalls (like clock_gettime, gettimeofday) that
              only need to read kernel-maintained data, not modify kernel
              state. This eliminates the Ring 3->0->3 transition entirely.
              For HFT: clock_gettime is called millions of times per second
              for timestamping orders, computing latency metrics, and
              scheduling. Reducing each call from ~200ns to ~25ns yields
              massive cumulative savings. Firms like HRT go even further
              with RDTSC + calibrated TSC for ~5ns timestamps.

INTERVIEW: Q: A process makes 100,000 write() calls writing 1 byte each
              vs 1 write() call writing 100,000 bytes. What is the
              performance difference and why?
           A: The 100,000 single-byte writes will be dramatically slower.
              Each write() incurs: (1) syscall overhead (~200ns mode switch),
              (2) kernel buffer management, (3) potential context switches.
              Total overhead: ~20ms just in mode switches alone. The single
              100KB write pays that cost once. This is why buffered I/O
              (stdio, Python's default file handling) exists -- it
              aggregates small writes into larger ones. In HFT, this
              principle extends to network I/O: batching multiple messages
              into a single sendmsg() or using writev() for scatter-gather.

INTERVIEW: Q: On Linux, how does the kernel know which syscall to execute?
           A: The syscall number is placed in the RAX register before
              executing the SYSCALL instruction. The kernel's entry point
              (entry_SYSCALL_64) reads RAX and uses it as an index into
              sys_call_table[], an array of function pointers. If RAX
              exceeds __NR_syscalls (the max syscall number), the kernel
              returns -ENOSYS. Arguments are passed in RDI, RSI, RDX,
              R10, R8, R9. The return value goes back in RAX. On error,
              RAX contains a negative errno value.

INTERVIEW: Q: Why do HFT systems often use SO_BUSY_POLL or busy-wait
              loops instead of blocking syscalls like poll()/epoll_wait()?
           A: Blocking syscalls like epoll_wait() put the thread to sleep
              when no data is available. Waking up requires an interrupt,
              a context switch back to the thread, and resuming from kernel
              mode -- all adding 5-15 microseconds of latency. With
              SO_BUSY_POLL or a user-space spin loop on a memory-mapped
              NIC buffer (kernel bypass), the thread never sleeps and
              detects new data within nanoseconds. The tradeoff is 100%
              CPU utilization on that core, but in HFT, a dedicated core
              burning cycles is far cheaper than microseconds of latency.
              This is why HFT firms use kernel bypass (DPDK, ef_vi,
              Solarflare OpenOnload) to eliminate syscalls from the
              hot path entirely.
"""

import ctypes
import ctypes.util
import os
import platform
import struct
import subprocess
import sys
import time

# =============================================================================
# PLATFORM DETECTION
# =============================================================================

IS_MACOS = platform.system() == "Darwin"
IS_LINUX = platform.system() == "Linux"
IS_ARM64 = platform.machine() in ("arm64", "aarch64")
IS_X86_64 = platform.machine() in ("x86_64", "AMD64")

# Syscall numbers vary by OS and architecture
if IS_MACOS:
    # macOS uses "class 2" offset for Unix syscalls on x86-64
    # On ARM64, the logical numbers are the same, invoked via SVC
    SYS_GETPID = 20  # getpid
    SYS_GETTIMEOFDAY = 116  # gettimeofday
    SYS_WRITE = 4  # write
    if IS_X86_64:
        # x86-64 macOS needs the 0x2000000 class prefix for raw syscalls
        SYS_GETPID_RAW = 0x2000000 | 20
        SYS_GETTIMEOFDAY_RAW = 0x2000000 | 116
        SYS_WRITE_RAW = 0x2000000 | 4
    else:
        # ARM64 macOS -- ctypes.CDLL(None).syscall() handles the convention
        SYS_GETPID_RAW = 20
        SYS_GETTIMEOFDAY_RAW = 116
        SYS_WRITE_RAW = 4
elif IS_LINUX:
    if IS_X86_64:
        SYS_GETPID = 39
        SYS_GETTIMEOFDAY = 96
        SYS_WRITE = 1
    elif IS_ARM64:
        SYS_GETPID = 172
        SYS_GETTIMEOFDAY = 169
        SYS_WRITE = 64
    else:
        SYS_GETPID = 20  # fallback (32-bit x86)
        SYS_GETTIMEOFDAY = 78
        SYS_WRITE = 4
    SYS_GETPID_RAW = SYS_GETPID
    SYS_GETTIMEOFDAY_RAW = SYS_GETTIMEOFDAY
    SYS_WRITE_RAW = SYS_WRITE
else:
    print(f"WARNING: Unsupported platform '{platform.system()}'. "
          f"Demos may not work correctly.")
    SYS_GETPID = SYS_GETPID_RAW = 0
    SYS_GETTIMEOFDAY = SYS_GETTIMEOFDAY_RAW = 0
    SYS_WRITE = SYS_WRITE_RAW = 0


# =============================================================================
# HELPER: Load libc for raw syscall access
# =============================================================================

def get_libc():
    """Load the C standard library for the current platform."""
    if IS_MACOS:
        return ctypes.CDLL("libSystem.B.dylib", use_errno=True)
    elif IS_LINUX:
        libc_name = ctypes.util.find_library("c")
        return ctypes.CDLL(libc_name or "libc.so.6", use_errno=True)
    else:
        return ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)


# Structures for gettimeofday
class Timeval(ctypes.Structure):
    """struct timeval { time_t tv_sec; suseconds_t tv_usec; }"""
    _fields_ = [
        ("tv_sec", ctypes.c_long),
        ("tv_usec", ctypes.c_long),
    ]


class Timespec(ctypes.Structure):
    """struct timespec { time_t tv_sec; long tv_nsec; }"""
    _fields_ = [
        ("tv_sec", ctypes.c_long),
        ("tv_nsec", ctypes.c_long),
    ]


# =============================================================================
# DEMO 1: Raw System Calls with ctypes
# =============================================================================

def demo_1_raw_syscalls():
    """
    Demonstrate making raw system calls using ctypes.

    We bypass Python's os.getpid() and directly invoke the kernel's getpid
    and gettimeofday syscalls. This shows:
      1. How syscall numbers map to kernel functions
      2. How arguments are marshaled via C structures
      3. The raw interface between user space and kernel

    On macOS, we can use libc's syscall() function or the direct libc
    wrappers (getpid, gettimeofday). We demonstrate both approaches.
    """
    print("=" * 70)
    print("DEMO 1: RAW SYSTEM CALLS WITH CTYPES")
    print("=" * 70)

    libc = get_libc()

    # --- Method 1: Direct libc wrapper (thin veneer over the syscall) ---
    print("\n[1a] Using libc getpid() wrapper:")
    libc.getpid.restype = ctypes.c_int
    pid_libc = libc.getpid()
    pid_python = os.getpid()
    print(f"     libc.getpid()   = {pid_libc}")
    print(f"     os.getpid()     = {pid_python}")
    print(f"     Match: {pid_libc == pid_python}")

    # --- Method 2: Using libc's syscall() function with raw number ---
    print("\n[1b] Using libc.syscall() with raw syscall number:")
    libc.syscall.restype = ctypes.c_long
    try:
        pid_raw = libc.syscall(SYS_GETPID_RAW)
        print(f"     syscall({SYS_GETPID_RAW:#x}) = {pid_raw}")
        print(f"     os.getpid()          = {pid_python}")
        print(f"     Match: {pid_raw == pid_python}")
    except OSError as e:
        print(f"     syscall() failed: {e}")

    # --- Method 3: gettimeofday via raw syscall ---
    print("\n[1c] Using gettimeofday via libc wrapper:")
    tv = Timeval()
    libc.gettimeofday.restype = ctypes.c_int
    result = libc.gettimeofday(ctypes.byref(tv), None)
    if result == 0:
        timestamp = tv.tv_sec + tv.tv_usec / 1_000_000.0
        print(f"     gettimeofday: {tv.tv_sec}.{tv.tv_usec:06d}")
        print(f"     As float:     {timestamp:.6f}")
        print(f"     time.time():  {time.time():.6f}")
    else:
        print(f"     gettimeofday failed with code {result}")

    # --- Method 4: Show syscall numbers for this platform ---
    print(f"\n[1d] Platform syscall number reference:")
    print(f"     Platform:       {platform.system()} {platform.machine()}")
    print(f"     SYS_getpid:     {SYS_GETPID} (raw: {SYS_GETPID_RAW:#x})")
    print(f"     SYS_gettimeofday: {SYS_GETTIMEOFDAY} "
          f"(raw: {SYS_GETTIMEOFDAY_RAW:#x})")
    print(f"     SYS_write:      {SYS_WRITE} (raw: {SYS_WRITE_RAW:#x})")

    # --- Method 5: Raw write() syscall to stdout ---
    print(f"\n[1e] Raw write() syscall to stdout (fd=1):")
    message = b"     Hello from raw write() syscall!\n"
    # Use libc.write() wrapper -- libc.syscall() with SYS_write is unreliable
    # on ARM64 macOS due to ABI differences in variadic syscall() wrapper
    libc.write.restype = ctypes.c_long
    libc.write.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t]
    bytes_written = libc.write(1, message, len(message))
    print(f"     Bytes written: {bytes_written}")
    print()


# =============================================================================
# DEMO 2: Syscall Overhead Measurement - vDSO vs Regular
# =============================================================================

def demo_2_vdso_overhead():
    """
    Compare vDSO-backed calls (gettimeofday, clock_gettime) vs real syscalls.
    Key insight: vDSO never enters the kernel; real syscalls always do.
    HFT angle: clock_gettime via vDSO ~25ns vs RDTSC ~5ns.
    """
    print("=" * 70)
    print("DEMO 2: SYSCALL OVERHEAD - vDSO vs REAL SYSCALLS")
    print("=" * 70)

    iterations = 500_000

    # --- Benchmark time.time() (gettimeofday via vDSO) ---
    print(f"\nBenchmarking {iterations:,} iterations each...\n")

    start = time.perf_counter_ns()
    for _ in range(iterations):
        time.time()
    elapsed_time_time = time.perf_counter_ns() - start
    ns_per_call_time = elapsed_time_time / iterations

    # --- Benchmark time.monotonic() (clock_gettime via vDSO) ---
    start = time.perf_counter_ns()
    for _ in range(iterations):
        time.monotonic()
    elapsed_monotonic = time.perf_counter_ns() - start
    ns_per_call_monotonic = elapsed_monotonic / iterations

    # --- Benchmark time.perf_counter_ns() (highest-res, vDSO) ---
    start = time.perf_counter_ns()
    for _ in range(iterations):
        time.perf_counter_ns()
    elapsed_perf = time.perf_counter_ns() - start
    ns_per_call_perf = elapsed_perf / iterations

    # --- Benchmark libc gettimeofday (direct C call, vDSO) ---
    libc = get_libc()
    libc.gettimeofday.restype = ctypes.c_int
    tv = Timeval()
    start = time.perf_counter_ns()
    for _ in range(iterations):
        libc.gettimeofday(ctypes.byref(tv), None)
    elapsed_gtod = time.perf_counter_ns() - start
    ns_per_call_gtod = elapsed_gtod / iterations

    # --- Benchmark os.getpid() (real syscall, NOT vDSO) ---
    # Note: Python caches getpid() after first call, so we measure the
    # cached version. The real syscall overhead is higher.
    start = time.perf_counter_ns()
    for _ in range(iterations):
        os.getpid()
    elapsed_getpid = time.perf_counter_ns() - start
    ns_per_call_getpid = elapsed_getpid / iterations

    # --- Benchmark libc.syscall(SYS_getpid) -- truly uncached ---
    libc.syscall.restype = ctypes.c_long
    # Reduce iterations for real syscall -- it is much slower
    real_syscall_iters = min(iterations, 100_000)
    start = time.perf_counter_ns()
    for _ in range(real_syscall_iters):
        libc.syscall(SYS_GETPID_RAW)
    elapsed_raw_getpid = time.perf_counter_ns() - start
    ns_per_call_raw_getpid = elapsed_raw_getpid / real_syscall_iters

    # --- Results ---
    print(f"  {'Method':<35} {'ns/call':>10}  {'Category':<20}")
    print(f"  {'-'*35} {'-'*10}  {'-'*20}")
    results = [
        ("time.time()", ns_per_call_time, "vDSO (gettimeofday)"),
        ("time.monotonic()", ns_per_call_monotonic, "vDSO (clock_gettime)"),
        ("time.perf_counter_ns()", ns_per_call_perf, "vDSO (best avail)"),
        ("libc.gettimeofday()", ns_per_call_gtod, "vDSO via ctypes"),
        ("os.getpid() [cached]", ns_per_call_getpid, "Python-cached"),
        (f"syscall(SYS_getpid) [n={real_syscall_iters:,}]",
         ns_per_call_raw_getpid, "REAL SYSCALL"),
    ]
    for name, ns, category in results:
        print(f"  {name:<35} {ns:>10.1f}  {category:<20}")

    # --- Analysis ---
    if ns_per_call_raw_getpid > 0:
        ratio = ns_per_call_raw_getpid / max(ns_per_call_perf, 1)
        print(f"\n  Real syscall is ~{ratio:.1f}x slower than vDSO-backed call")

    print(f"""
  KEY TAKEAWAY FOR HFT:
  ---------------------
  - vDSO-backed calls (gettimeofday, clock_gettime) avoid kernel entry
  - Real syscalls (getpid, read, write) ALWAYS enter the kernel
  - Python adds ~30-80ns overhead per call vs raw C
  - For HFT hot paths: use clock_gettime(CLOCK_MONOTONIC_RAW) in C
    or RDTSC with calibrated TSC frequency for ~5ns timestamps
  - Every nanosecond counts: at 10M calls/sec, 100ns overhead = 1 sec/sec
""")


# =============================================================================
# DEMO 3: Counting Syscalls with strace/dtruss
# =============================================================================

def demo_3_count_syscalls():
    """
    Count syscalls in a simple program. Uses strace (Linux) or dtruss (macOS).
    Falls back to a manual audit showing how even `print('hello')` makes
    ~70-100 syscalls for linking, init, the actual write, and cleanup.
    """
    print("=" * 70)
    print("DEMO 3: COUNTING SYSCALLS IN PROGRAMS")
    print("=" * 70)

    # The test program: a simple Python one-liner
    test_cmd = [sys.executable, "-c", "print('hello')"]
    print(f"\n  Target command: {' '.join(test_cmd)}")

    traced = False

    if IS_LINUX:
        # Try strace
        try:
            result = subprocess.run(
                ["strace", "-c", "-f"] + test_cmd,
                capture_output=True, text=True, timeout=10,
            )
            if result.returncode == 0:
                print("\n  strace output (syscall summary):")
                for line in result.stderr.strip().split("\n"):
                    print(f"    {line}")
                traced = True
        except (FileNotFoundError, subprocess.TimeoutExpired):
            print("  strace not available or timed out.")

    elif IS_MACOS:
        # Try dtruss (requires root / SIP disabled)
        print("\n  Note: dtruss requires root and SIP disabled on macOS.")
        print("  Attempting alternative: counting via subprocess + dtrace...")

        # Instead of dtruss (which needs sudo), demonstrate the concept
        # by counting known Python operations and their syscall mappings
        print("  (Skipping dtruss -- requires elevated privileges)")

    if not traced:
        # Fallback: demonstrate syscall counting conceptually
        print("\n  FALLBACK: Manual syscall audit of Python 'print(hello)'")
        print("  " + "-" * 60)
        print("""
  Syscall breakdown for `print('hello')` (~70-100 total):

    Startup  (~40): execve x1, mmap x15, openat x8, read x10,
                    close x8, mprotect x6, brk x2
    Py init  (~25): openat x5 (modules), stat x10, read x8, mmap x3
    Execute   (~3): write(1,"hello\\n",6) x1, fstat x1, ioctl x1
    Cleanup  (~10): close x5, munmap x3, exit_group x1

  => ~70-100 syscalls to print 6 bytes! HFT systems pre-initialize
     everything and keep hot paths to <10 syscalls per decision.
        """)

    # Also show how to see Python's own file operations
    print("  Python's os module file operations and their underlying syscalls:")
    print("  " + "-" * 60)
    mapping = [
        ("os.getpid()", "getpid()", "~200ns (real syscall)"),
        ("os.read(fd, n)", "read(fd, buf, n)", "~200ns + I/O"),
        ("os.write(fd, data)", "write(fd, buf, n)", "~200ns + I/O"),
        ("os.open(path, ...)", "openat(AT_FDCWD, ...)", "~300ns + disk"),
        ("os.stat(path)", "stat(path, buf)", "~300ns + disk"),
        ("os.getcwd()", "getcwd(buf, size)", "~200ns"),
        ("time.time()", "gettimeofday(tv,tz)", "~25ns (vDSO!)"),
    ]
    print(f"  {'Python Call':<25} {'Syscall':<25} {'Approx Cost':<20}")
    print(f"  {'-'*25} {'-'*25} {'-'*20}")
    for py_call, syscall, cost in mapping:
        print(f"  {py_call:<25} {syscall:<25} {cost:<20}")
    print()


# =============================================================================
# DEMO 4: Cost of Excessive Syscalls
# =============================================================================

def demo_4_excessive_syscalls():
    """
    Compare 100K single-byte writes vs 1 bulk write to /dev/null.
    Isolates pure syscall overhead by eliminating disk I/O.
    Directly illustrates why buffered I/O and batching matter for HFT.
    """
    print("=" * 70)
    print("DEMO 4: COST OF EXCESSIVE SYSCALLS")
    print("=" * 70)

    total_bytes = 100_000
    data_byte = b"X"
    data_full = b"X" * total_bytes
    data_chunk = b"X" * 100
    num_chunks = total_bytes // 100

    # We write to /dev/null to eliminate disk I/O as a variable.
    # The cost we measure is purely syscall overhead.
    devnull = os.open(os.devnull, os.O_WRONLY)

    # --- A) One byte at a time (100K syscalls) ---
    start = time.perf_counter_ns()
    for _ in range(total_bytes):
        os.write(devnull, data_byte)
    elapsed_a = time.perf_counter_ns() - start

    # --- B) All at once (1 syscall) ---
    start = time.perf_counter_ns()
    os.write(devnull, data_full)
    elapsed_b = time.perf_counter_ns() - start

    # --- C) 100-byte chunks (1K syscalls) ---
    start = time.perf_counter_ns()
    for _ in range(num_chunks):
        os.write(devnull, data_chunk)
    elapsed_c = time.perf_counter_ns() - start

    os.close(devnull)

    # --- Results ---
    print(f"\n  Writing {total_bytes:,} bytes to /dev/null:\n")
    print(f"  {'Strategy':<35} {'Time (ms)':>10} {'Syscalls':>10} "
          f"{'ns/syscall':>12}")
    print(f"  {'-'*35} {'-'*10} {'-'*10} {'-'*12}")

    strategies = [
        ("A) 1 byte at a time", elapsed_a, total_bytes),
        ("B) All at once", elapsed_b, 1),
        ("C) 100-byte chunks", elapsed_c, num_chunks),
    ]

    for name, elapsed_ns, num_syscalls in strategies:
        ms = elapsed_ns / 1_000_000
        ns_per = elapsed_ns / num_syscalls
        print(f"  {name:<35} {ms:>10.2f} {num_syscalls:>10,} {ns_per:>12.1f}")

    if elapsed_b > 0:
        ratio = elapsed_a / elapsed_b
        print(f"\n  Strategy A is {ratio:.0f}x slower than Strategy B!")

    print(f"""
  ANALYSIS:
  ---------
  Each write() syscall costs ~300-500ns in mode-switch overhead alone.
  {total_bytes:,} single-byte writes pay that cost {total_bytes:,} times.

  HFT APPLICATION:
    - Batch network messages into single sendmsg() / writev()
    - Buffer log entries, flush periodically (or use mmap'd log)
    - Use io_uring (Linux 5.1+) for zero-transition batched I/O
""")


# =============================================================================
# DEMO 5: Python Operations -> Syscall Translation
# =============================================================================

def demo_5_python_to_syscalls():
    """
    Benchmark common Python stdlib operations and map each to its
    underlying syscall(s). Reveals hidden costs in simple Python code.
    """
    print("=" * 70)
    print("DEMO 5: PYTHON OPERATIONS -> SYSCALL TRANSLATION")
    print("=" * 70)

    iterations = 50_000

    print(f"\n  Measuring {iterations:,} iterations of common operations...\n")

    # --- os.getpid() -> getpid() ---
    start = time.perf_counter_ns()
    for _ in range(iterations):
        os.getpid()
    ns_getpid = (time.perf_counter_ns() - start) / iterations

    # --- os.getuid() -> getuid() ---
    start = time.perf_counter_ns()
    for _ in range(iterations):
        os.getuid()
    ns_getuid = (time.perf_counter_ns() - start) / iterations

    # --- os.getcwd() -> getcwd() ---
    start = time.perf_counter_ns()
    for _ in range(iterations):
        os.getcwd()
    ns_getcwd = (time.perf_counter_ns() - start) / iterations

    # --- os.stat on a file -> stat() / fstatat() ---
    stat_target = os.devnull  # /dev/null always exists
    start = time.perf_counter_ns()
    for _ in range(iterations):
        os.stat(stat_target)
    ns_stat = (time.perf_counter_ns() - start) / iterations

    # --- open + close a file -> openat() + close() ---
    start = time.perf_counter_ns()
    for _ in range(iterations):
        fd = os.open(os.devnull, os.O_RDONLY)
        os.close(fd)
    ns_open_close = (time.perf_counter_ns() - start) / iterations

    # --- os.pipe() -> pipe() [creates two fds] ---
    start = time.perf_counter_ns()
    for _ in range(iterations):
        r, w = os.pipe()
        os.close(r)
        os.close(w)
    ns_pipe = (time.perf_counter_ns() - start) / iterations

    # --- time.time() -> gettimeofday() via vDSO ---
    start = time.perf_counter_ns()
    for _ in range(iterations):
        time.time()
    ns_time = (time.perf_counter_ns() - start) / iterations

    # --- os.urandom(8) -> getrandom() / /dev/urandom ---
    start = time.perf_counter_ns()
    for _ in range(iterations):
        os.urandom(8)
    ns_urandom = (time.perf_counter_ns() - start) / iterations

    # --- Results table ---
    print(f"  {'Python Operation':<30} {'Syscall(s)':<25} {'ns/call':>10} "
          f"{'vDSO?':>6}")
    print(f"  {'-'*30} {'-'*25} {'-'*10} {'-'*6}")

    operations = [
        ("time.time()", "gettimeofday()", ns_time, "YES"),
        ("os.getpid()", "getpid()", ns_getpid, "No*"),
        ("os.getuid()", "getuid()", ns_getuid, "No"),
        ("os.getcwd()", "getcwd()", ns_getcwd, "No"),
        ("os.stat('/dev/null')", "stat()", ns_stat, "No"),
        ("os.open+close(/dev/null)", "openat()+close()", ns_open_close, "No"),
        ("os.pipe()+close both", "pipe()+close()x2", ns_pipe, "No"),
        ("os.urandom(8)", "getrandom()/read()", ns_urandom, "No"),
    ]

    for op, syscall, ns, vdso in sorted(operations, key=lambda x: x[2]):
        print(f"  {op:<30} {syscall:<25} {ns:>10.1f} {vdso:>6}")

    print("""
  * os.getpid() is cached by Python after first call (glibc also caches).

  OBSERVATIONS:
  -------------
  1. time.time() is fastest because it uses vDSO (no kernel entry).
  2. os.getpid() may appear fast due to Python/glibc caching.
  3. File operations (open, stat) are slowest due to filesystem lookups.
  4. os.pipe() is expensive: creates 2 fds + 2 closes = 3 syscalls.

  HFT IMPLICATIONS:
  -----------------
  - Avoid file I/O on the hot path (pre-open all files/sockets)
  - Use memory-mapped files (mmap) instead of read()/write()
  - Pre-allocate all resources before market open
  - Cache results of stat(), getpid(), etc. -- don't re-query
  - Use shared memory (shm_open + mmap) for IPC, not pipes
  - For randomness in hot path, pre-generate random pool
""")


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("  DAY 5: SYSTEM CALLS DEEP DIVE")
    print(f"  Platform: {platform.system()} {platform.machine()}")
    print(f"  Python:   {sys.version.split()[0]}")
    print("=" * 70)

    demos = [
        ("Demo 1: Raw System Calls with ctypes", demo_1_raw_syscalls),
        ("Demo 2: Syscall Overhead (vDSO vs Real)", demo_2_vdso_overhead),
        ("Demo 3: Counting Syscalls in Programs", demo_3_count_syscalls),
        ("Demo 4: Cost of Excessive Syscalls", demo_4_excessive_syscalls),
        ("Demo 5: Python Ops -> Syscall Translation", demo_5_python_to_syscalls),
    ]

    for i, (name, func) in enumerate(demos, 1):
        try:
            func()
        except Exception as e:
            print(f"\n  ERROR in {name}: {e}")
            import traceback
            traceback.print_exc()
            print()

    # =========================================================================
    # KEY TAKEAWAYS
    # =========================================================================
    print("=" * 70)
    print("  KEY TAKEAWAYS FOR HFT INTERVIEWS")
    print("=" * 70)
    print("""
  1. SYSCALL COST: Every syscall costs ~150-300ns for the mode switch
     alone. This is pure overhead before any actual work is done.

  2. vDSO IS ESSENTIAL: clock_gettime() and gettimeofday() via vDSO
     avoid kernel entry entirely (~20-30ns vs ~200-300ns). Every HFT
     system relies on this for timestamping.

  3. BATCH YOUR SYSCALLS: 100K single-byte writes vs 1 bulk write can
     be 100-1000x slower. Always buffer and batch I/O operations.

  4. KNOW YOUR SYSCALL TABLE: Different architectures and OSes use
     different syscall numbers and conventions. ARM64 vs x86-64 vs
     macOS vs Linux all differ.

  5. ELIMINATE SYSCALLS FROM HOT PATH: HFT firms use:
     - Kernel bypass (DPDK, ef_vi) for network I/O: 0 syscalls
     - Huge pages (pre-allocated): no page fault syscalls
     - mmap'd ring buffers: no read/write syscalls
     - RDTSC for timestamps: no syscall at all (~5ns)
     - Busy-polling: no epoll_wait/poll syscalls
     - Static linking: no dlopen syscalls at startup

  6. io_uring (LINUX 5.1+): Batch hundreds of I/O operations with
     a single syscall (or zero, with SQPOLL mode). The kernel polls
     a shared submission queue -- revolutionary for reducing syscall
     overhead in I/O-heavy workloads.

  7. MEASURE EVERYTHING: Use strace -c (Linux) or dtruss -c (macOS)
     to profile syscall usage. If a function makes unexpected syscalls,
     you have a latency bug.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - syscall(2) — the user/kernel entry mechanism and calling convention.
#   https://man7.org/linux/man-pages/man2/syscall.2.html
# - LWN, "Anatomy of a system call, part 1" — how read() actually crosses
#   into the kernel on x86-64 (syscall instruction, entry path).
#   https://lwn.net/Articles/604287/
# - LWN, "Anatomy of a system call, part 2" — vsyscall and the vDSO
#   fast paths that skip the ring transition.
#   https://lwn.net/Articles/604515/
# - vdso(7) — the vDSO used for clock_gettime/gettimeofday without a real
#   syscall.
#   https://man7.org/linux/man-pages/man7/vdso.7.html
# =============================================================================
