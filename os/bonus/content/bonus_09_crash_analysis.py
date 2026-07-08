"""
BONUS 9: CRASH ANALYSIS & DEBUGGING -- Postmortem Investigation for HFT Systems
================================================================================

When a trading application crashes in production, every second of downtime
costs money. You cannot attach a debugger and reproduce the issue. You need
to diagnose from the corpse: core dumps, kernel logs, /proc snapshots, and
syscall traces. This module covers the full crash investigation toolkit that
every HFT systems engineer must master.

The philosophy: instrument NOTHING on the hot path. Instead, rely on the
kernel's built-in telemetry (/proc, dmesg, core dumps) and attach external
tracers (strace, ltrace) only as a last resort -- they add overhead.


=============================================================================
SECTION 1: CORE DUMPS -- THE PROCESS CORPSE
=============================================================================

    A core dump is a snapshot of a process at the moment it crashed:
    registers, stack, heap, memory mappings, signal info.

    ENABLING CORE DUMPS:
        ulimit -c unlimited          # Allow unlimited core file size
        echo "/tmp/core.%e.%p.%t" > /proc/sys/kernel/core_pattern

    CORE FILE STRUCTURE:
    +----------------------------------------------------------------+
    |                       ELF CORE HEADER                          |
    |  (identifies file as core dump, architecture, entry point)     |
    +----------------------------------------------------------------+
    |                     NOTE SEGMENTS                               |
    |  +----------------------------------------------------------+  |
    |  |  NT_PRSTATUS: CPU registers at crash (RIP, RSP, RAX...)  |  |
    |  |  NT_PRPSINFO: Process name, PID, state, args             |  |
    |  |  NT_FPREGSET: Floating-point registers (SSE/AVX state)   |  |
    |  |  NT_SIGINFO:  Signal that killed the process              |  |
    |  +----------------------------------------------------------+  |
    +----------------------------------------------------------------+
    |                     MEMORY SEGMENTS                             |
    |  +----------------------------------------------------------+  |
    |  |  STACK: Call stack frames, local variables, return addrs  |  |
    |  |  HEAP:  Dynamic allocations (malloc'd memory)            |  |
    |  |  BSS:   Uninitialized global/static variables            |  |
    |  |  DATA:  Initialized global/static variables              |  |
    |  |  TEXT:  (not always) executable code                      |  |
    |  |  MMAP:  Memory-mapped files, shared libraries            |  |
    |  +----------------------------------------------------------+  |
    +----------------------------------------------------------------+

    SIZE WARNING: Core dumps of memory-intensive HFT apps can be
    HUGE (10-100+ GB). Use /proc/PID/coredump_filter to control
    what gets dumped. Default = 0x33 (anon private + shared + ELF).

    GDB ANALYSIS:
        gdb /path/to/binary /path/to/core
        (gdb) bt              # Backtrace -- where did it crash?
        (gdb) info registers  # CPU register state at crash
        (gdb) info threads    # All threads at crash time
        (gdb) frame N         # Switch to stack frame N
        (gdb) print variable  # Inspect variable values
        (gdb) x/16xg $rsp    # Examine 16 words at stack pointer


=============================================================================
SECTION 2: DMESG -- THE KERNEL'S BLACK BOX RECORDER
=============================================================================

    dmesg reads the kernel ring buffer -- a circular log of kernel messages.
    After a crash, THIS is the first place to look.

    KEY COMMANDS:
        dmesg -T                    # Human-readable timestamps
        dmesg -T --level=err,crit   # Only errors and critical
        dmesg | tail -50            # Last 50 messages

    CRASH INDICATORS TO PARSE:

    +---------------------------+------------------------------------------+
    | Pattern                   | What It Means                            |
    +---------------------------+------------------------------------------+
    | "Out of memory: Kill      | OOM killer terminated a process.         |
    |  process PID"             | Check which process and why.             |
    +---------------------------+------------------------------------------+
    | "segfault at ADDR ip ADDR | Process accessed invalid memory. The     |
    |  sp ADDR error N"         | error code tells read/write/exec/user.   |
    +---------------------------+------------------------------------------+
    | "MCE: Machine Check       | Hardware error: ECC memory failure,      |
    |  Exception"               | CPU internal error, bus error. CRITICAL. |
    +---------------------------+------------------------------------------+
    | "NMI watchdog: hard       | CPU stuck in kernel mode too long.       |
    |  lockup on cpu N"         | Possible deadlock or infinite loop.      |
    +---------------------------+------------------------------------------+
    | "link is not ready" or    | Network interface went down. For HFT,   |
    | "link down"               | this means missed market data.           |
    +---------------------------+------------------------------------------+
    | "page allocation failure" | Kernel cannot allocate memory. System    |
    |                           | is under extreme memory pressure.        |
    +---------------------------+------------------------------------------+
    | "BUG: soft lockup"        | CPU held by kernel code for too long     |
    |                           | without rescheduling. May indicate a     |
    |                           | spinlock deadlock or long critical path. |
    +---------------------------+------------------------------------------+

    SEGFAULT ERROR CODE BITS:
        Bit 0: 0=no page found, 1=protection violation
        Bit 1: 0=read access, 1=write access
        Bit 2: 0=kernel mode, 1=user mode

    Example: "error 6" = 110 binary = user-mode write to unmapped page


=============================================================================
SECTION 3: /proc DEEP DIVE -- LIVE PROCESS TELEMETRY
=============================================================================

    /proc is a virtual filesystem that exposes kernel data structures.
    For a process with PID N, the key files are:

    /proc/[PID]/
    +-- status         VmRSS, VmSize, Threads, context switches
    +-- smaps          Detailed per-mapping RSS, PSS, shared/private
    +-- maps           Memory regions with permissions (r/w/x/p)
    +-- io             read_bytes, write_bytes, syscr, syscw
    +-- sched          nr_switches, voluntary/involuntary, wait time
    +-- fd/            Directory of open file descriptors (symlinks)
    +-- fdinfo/        Detailed info per fd (offset, flags)
    +-- stat           Raw process stats (utime, stime, vsize, rss)
    +-- cmdline        Command line arguments (null-separated)
    +-- environ        Environment variables (null-separated)
    +-- cgroup         cgroup membership
    +-- limits         Resource limits (RLIMIT_*)
    +-- oom_score      OOM killer priority (higher = more likely killed)
    +-- oom_score_adj  Manual OOM priority adjustment

    /proc/[PID]/status KEY FIELDS:
    +----------------------------+-----------------------------------------+
    | Field                      | HFT Relevance                           |
    +----------------------------+-----------------------------------------+
    | VmRSS                      | Resident memory -- actual RAM used      |
    | VmSize                     | Virtual memory -- address space size    |
    | VmPeak                     | Peak virtual memory -- max ever used    |
    | VmSwap                     | Swapped out memory -- should be 0!      |
    | Threads                    | Thread count -- watch for leaks         |
    | voluntary_ctxt_switches    | Yielded CPU voluntarily (I/O wait)      |
    | nonvoluntary_ctxt_switches | Preempted by scheduler (contention)     |
    +----------------------------+-----------------------------------------+

    /proc/[PID]/smaps FIELDS (per mapping):
        Rss:     Pages physically in RAM for this mapping
        Pss:     Proportional share (shared pages / num sharers)
        Shared_Clean:  Shared pages not modified
        Shared_Dirty:  Shared pages modified
        Private_Clean: Private pages not modified
        Private_Dirty: Private pages modified (your unique allocations)

    MEMORY LEAK DETECTION (without restart):
        Watch VmRSS in /proc/[pid]/status over time.
        If it grows monotonically, you have a leak.
        Use smaps to find WHICH mapping is growing.


=============================================================================
SECTION 4: /proc/pressure (PSI) -- RESOURCE STALL METRICS
=============================================================================

    Pressure Stall Information (PSI) tells you how much time tasks
    spend WAITING for resources. Available in Linux 4.20+.

    FILES:
        /proc/pressure/cpu       # CPU pressure
        /proc/pressure/memory    # Memory pressure
        /proc/pressure/io        # I/O pressure

    FORMAT:
        some avg10=0.50 avg60=1.20 avg300=0.80 total=123456
        full avg10=0.10 avg60=0.30 avg300=0.20 total=45678

    INTERPRETATION:
    +------+-----------------------------------------------------+
    | Line | Meaning                                             |
    +------+-----------------------------------------------------+
    | some | % of time at least ONE task was stalled on resource  |
    | full | % of time ALL tasks were stalled (no useful work)    |
    +------+-----------------------------------------------------+

    +--------------------+-------+-------+---------+---------+
    | Metric             | GREEN | WATCH | WARNING | DANGER  |
    +--------------------+-------+-------+---------+---------+
    | memory some avg10  | < 1%  | 1-5%  | 5-20%   | > 20%   |
    | memory full avg10  | < 0.1%| 0.1-1%| 1-5%    | > 5%    |
    | io some avg10      | < 5%  | 5-15% | 15-40%  | > 40%   |
    | cpu some avg10     | < 10% | 10-30%| 30-60%  | > 60%   |
    +--------------------+-------+-------+---------+---------+

    PSI vs LOAD AVERAGE:
    +------------------------------+-------------------------------+
    |         Load Average         |              PSI              |
    +------------------------------+-------------------------------+
    | Counts runnable + D-state    | Measures actual STALL time    |
    | tasks. Includes CPU-bound    | (how long tasks waited for    |
    | tasks that are NOT stalled.  | a resource they needed).      |
    +------------------------------+-------------------------------+
    | "4 tasks want to run"        | "Tasks lost 15% of their      |
    |  (but 4 cores = no problem)  |  time waiting for memory"     |
    +------------------------------+-------------------------------+
    | No resource breakdown        | Separate CPU/memory/IO        |
    +------------------------------+-------------------------------+

    PSI is STRICTLY better for diagnosing resource bottlenecks.


=============================================================================
SECTION 5: STRACE & LTRACE -- SYSCALL AND LIBRARY TRACING
=============================================================================

    STRACE -- traces system calls:

        strace -e trace=network ./app     # Only network syscalls
        strace -e trace=file ./app        # Only file syscalls
        strace -e trace=memory ./app      # Only memory syscalls (mmap, brk)
        strace -T ./app                   # Time spent IN each syscall
        strace -c ./app                   # Summary: counts and %time
        strace -p PID                     # Attach to running process
        strace -f ./app                   # Follow child processes
        strace -e trace=write -e write=1 ./app  # Dump data written to fd 1

    STRACE OUTPUT FORMAT:
        open("/etc/ld.so.cache", O_RDONLY) = 3   <0.000012>
        ^                                   ^     ^
        syscall + args                     ret   time (-T flag)

    LTRACE -- traces library calls:

        ltrace ./app                      # All library calls
        ltrace -e malloc+free ./app       # Only malloc/free
        ltrace -c ./app                   # Summary
        ltrace -p PID                     # Attach to running process

    WARNING: Both strace and ltrace use ptrace(), which STOPS the
    traced process for every intercepted call. Overhead is MASSIVE
    (10-100x slowdown). NEVER use on production HFT hot path.

    PRODUCTION ALTERNATIVES:
        perf trace    -- uses kernel tracing, much lower overhead
        bpftrace      -- eBPF-based, near-zero overhead
        SystemTap     -- kernel module based, flexible but complex


=============================================================================
SECTION 6: CRASH INVESTIGATION FLOWCHART
=============================================================================

    PROCESS CRASHED -- WHAT DO YOU DO?

    +------------------+
    | Process crashed! |
    +--------+---------+
             |
             v
    +------------------+     Yes    +------------------------+
    | Check dmesg -T   |---------->| OOM kill? segfault?    |
    | for kernel msgs  |           | MCE? hard lockup?      |
    +--------+---------+           +------------------------+
             | No kernel msgs              |
             v                             v
    +------------------+     Yes    +------------------------+
    | Core dump exists?|---------->| gdb binary core        |
    | (check ulimit)   |           | bt, info regs, threads |
    +--------+---------+           +------------------------+
             | No core dump                |
             v                             v
    +------------------+           +------------------------+
    | /proc of related |           | Identify crash point   |
    | processes still  |---------->| Check smaps, status,   |
    | running?         |           | fd, io, sched          |
    +--------+---------+           +------------------------+
             |                             |
             v                             v
    +------------------+           +------------------------+
    | System logs      |           | strace -c reproducer   |
    | /var/log/syslog  |---------->| (only in staging!)     |
    | journalctl       |           | perf/bpftrace in prod  |
    +------------------+           +------------------------+
             |                             |
             v                             v
    +------------------+           +------------------------+
    | Root cause found |           | Fix, deploy, add       |
    |                  |---------->| monitoring for this    |
    |                  |           | failure mode           |
    +------------------+           +------------------------+


=============================================================================
INTERVIEW QUESTIONS & ANSWERS
=============================================================================

Q1: Your trading application crashed in production at 2:47 AM with
    no application-level logs. How do you investigate?

A1: Systematic postmortem approach:
    1. dmesg -T | tail -100 -- check kernel ring buffer for OOM kills,
       segfaults, MCE, or NMI watchdog messages near the crash time.
    2. Check for core dump -- look in the configured core_pattern
       location. If found: gdb /path/to/binary /path/to/core, then
       "bt" for backtrace, "info threads" for all thread states.
    3. /var/log/syslog or journalctl -u trading-service -- system logs.
    4. /proc of related processes still running (gateway, market data
       handler) -- check their smaps, status, io for anomalies.
    5. Check /proc/pressure/* -- was the system under memory/IO/CPU
       pressure at the time?
    6. Review coredump_filter settings -- if core dump is missing,
       ulimit -c may have been 0.

Q2: How do you diagnose a memory leak in a running HFT process
    without restarting it?

A2: Use /proc live telemetry:
    1. Poll /proc/[pid]/status every N seconds -- watch VmRSS for
       monotonic growth. VmSwap should be 0 (if not, you also have
       a swapping problem).
    2. Snapshot /proc/[pid]/smaps periodically -- diff consecutive
       snapshots to find which memory region (heap, mmap, stack) is
       growing. Look at Private_Dirty growth specifically.
    3. pmap -x PID -- summarizes memory mappings with sizes.
    4. If the leak is in malloc: use ltrace -e malloc+free -p PID
       briefly (NOT on hot path) to see allocation/free patterns.
    5. For production: use eBPF to trace allocations with near-zero
       overhead (bpftrace -e 'uprobe:/lib/libc.so:malloc { @[ustack] =
       count(); }').

Q3: What does PSI tell you that load average does not?

A3: Load average counts runnable + uninterruptible tasks. A load of 4
    on a 4-core system means full utilization but NO stalls. PSI
    measures actual STALL TIME -- the percentage of wall-clock time
    that tasks spent waiting for CPU, memory, or IO. PSI breaks down
    by resource type (cpu/memory/io) and by severity (some = at least
    one task stalled, full = ALL tasks stalled). Example: load average
    of 2 on 4 cores looks fine, but PSI memory some=25% reveals that
    tasks are spending 25% of their time waiting for memory reclaim.
    PSI catches resource contention that load average completely misses.

Q4: How would you use strace on a production trading system?

A4: Very carefully, or not at all. strace uses ptrace() which injects
    a SIGSTOP/SIGCONT for EVERY traced syscall -- 10-100x overhead.
    If you must:
    - Use -e to filter to ONLY the syscalls you care about
      (e.g., -e trace=network for socket issues)
    - Use -c for statistical summary only (still slow but less output)
    - Attach briefly (-p PID) and detach quickly
    - NEVER trace the hot path (order submission, market data)
    - Prefer: perf trace (kernel-based, lower overhead), bpftrace
      (eBPF, near-zero overhead), or ftrace with function_graph.
    In practice, most HFT firms use eBPF-based tools exclusively
    and ban strace/ltrace from production machines.

Q5: A process is consuming 40GB of virtual memory (VmSize) but only
    8GB of physical RAM (VmRSS). Should you be concerned?

A5: Not necessarily. VmSize includes the entire address space:
    memory-mapped files (mapped but not yet faulted in), shared
    libraries (shared pages counted once per process), reserved-but-
    uncommitted regions, and the virtual address ranges for mmap.
    VmRSS is what matters -- it is the actual physical RAM consumed.
    The key fields to watch:
    - VmRSS: actual physical pages in RAM
    - VmSwap: if non-zero, pages have been swapped (BAD for HFT)
    - Private_Dirty in smaps: your unique modified pages
    However, if VmSize is growing unboundedly, it could indicate a
    virtual memory leak (e.g., mmap without munmap), which will
    eventually exhaust the address space even if RSS stays stable.


=============================================================================
KEY TAKEAWAYS FOR HFT
=============================================================================

    1. CORE DUMPS are your best friend for crash analysis. Enable them
       BEFORE you need them (ulimit -c unlimited, core_pattern).
       Without a core dump, you are flying blind.

    2. DMESG is always your FIRST stop. The kernel saw the crash
       happen and recorded what it knows. Check for OOM, segfault,
       MCE, and hard lockup messages.

    3. /proc is zero-overhead instrumentation. Reading /proc files
       does NOT slow down the traced process. Use it freely in
       production for live diagnostics.

    4. PSI (Pressure Stall Information) is strictly superior to
       load average for diagnosing resource bottlenecks. Monitor
       /proc/pressure/* continuously in HFT environments.

    5. NEVER use strace/ltrace on production hot paths. The ptrace
       overhead is catastrophic (10-100x). Use eBPF/perf instead.

    6. BUILD your diagnostic toolkit BEFORE the crash. Have scripts
       ready to gather /proc data, parse dmesg, and analyze core
       dumps. During an outage, you do not have time to write them.

    7. POSTMORTEM DISCIPLINE: After every crash, write a postmortem
       that includes root cause, timeline, fix, and what monitoring
       would have caught it earlier. HFT firms treat crashes as
       learning opportunities -- the same failure mode must never
       recur.
"""

import os
import sys
import platform
import time
import re
import signal
import struct
import resource
import json
from collections import defaultdict


# ===========================================================================
# PLATFORM DETECTION
# ===========================================================================

IS_LINUX = platform.system() == "Linux"
IS_MACOS = platform.system() == "Darwin"


def _read_proc_file(path):
    """Read a /proc file, return contents or None if unavailable."""
    try:
        with open(path, "r") as f:
            return f.read().strip()
    except (FileNotFoundError, PermissionError, OSError):
        return None


# ===========================================================================
# DEMO 1: /proc-based Process Profiler
# ===========================================================================

def demo_1_proc_process_profiler():
    """Read /proc/self for comprehensive process telemetry."""
    print("DEMO 1: /proc-based Process Profiler")
    print("=" * 60)
    print()
    print("Reading live process telemetry from /proc/self...")
    print()

    pid = os.getpid()

    # --- /proc/self/status ---
    print("[/proc/self/status -- Process Status]")
    if IS_LINUX:
        status = _read_proc_file(f"/proc/{pid}/status")
        if status:
            key_fields = [
                "Name", "Pid", "PPid", "Uid", "Threads",
                "VmSize", "VmRSS", "VmPeak", "VmSwap", "VmData",
                "VmStk", "VmExe", "VmLib",
                "voluntary_ctxt_switches", "nonvoluntary_ctxt_switches",
            ]
            for line in status.split("\n"):
                field_name = line.split(":")[0].strip() if ":" in line else ""
                if field_name in key_fields:
                    print(f"  {line.strip()}")
            print()
    else:
        # macOS fallback: use resource module
        usage = resource.getrusage(resource.RUSAGE_SELF)
        print(f"  PID:                          {pid}")
        print(f"  Max RSS (KB):                 {usage.ru_maxrss // 1024 if IS_MACOS else usage.ru_maxrss}")
        print(f"  Voluntary context switches:   {usage.ru_nvcsw}")
        print(f"  Involuntary context switches: {usage.ru_nivcsw}")
        print(f"  Page faults (minor):          {usage.ru_minflt}")
        print(f"  Page faults (major):          {usage.ru_majflt}")
        print(f"  Block input operations:       {usage.ru_inblock}")
        print(f"  Block output operations:      {usage.ru_oublock}")
        print()

    # --- /proc/self/io ---
    print("[/proc/self/io -- I/O Counters]")
    if IS_LINUX:
        io_data = _read_proc_file(f"/proc/{pid}/io")
        if io_data:
            for line in io_data.split("\n"):
                print(f"  {line}")
            print()
            print("  Fields explained:")
            print("    rchar:       bytes read (includes page cache hits)")
            print("    wchar:       bytes written")
            print("    syscr:       number of read() syscalls")
            print("    syscw:       number of write() syscalls")
            print("    read_bytes:  bytes actually fetched from storage")
            print("    write_bytes: bytes actually sent to storage")
        else:
            print("  (not available -- requires appropriate permissions)")
    else:
        print("  (not available on macOS -- Linux-specific)")
    print()

    # --- /proc/self/maps (abbreviated) ---
    print("[/proc/self/maps -- Memory Mappings (first 10)]")
    if IS_LINUX:
        maps = _read_proc_file(f"/proc/{pid}/maps")
        if maps:
            lines = maps.split("\n")
            for line in lines[:10]:
                print(f"  {line}")
            if len(lines) > 10:
                print(f"  ... ({len(lines) - 10} more mappings)")
    else:
        print("  (not available on macOS -- use vmmap PID instead)")
    print()

    # --- /proc/self/fd ---
    print("[/proc/self/fd -- Open File Descriptors]")
    if IS_LINUX:
        fd_dir = f"/proc/{pid}/fd"
        try:
            fds = os.listdir(fd_dir)
            print(f"  Total open FDs: {len(fds)}")
            for fd in sorted(fds, key=int)[:15]:
                try:
                    target = os.readlink(os.path.join(fd_dir, fd))
                    print(f"  fd {fd:>4} -> {target}")
                except OSError:
                    print(f"  fd {fd:>4} -> (unreadable)")
            if len(fds) > 15:
                print(f"  ... ({len(fds) - 15} more)")
        except OSError:
            print("  (not accessible)")
    else:
        # macOS: count open fds via /dev/fd
        try:
            fds = os.listdir("/dev/fd")
            print(f"  Total open FDs (via /dev/fd): {len(fds)}")
            for fd in sorted(fds, key=int)[:10]:
                print(f"  fd {fd}")
        except OSError:
            print("  (not accessible)")
    print()

    # --- Resource limits ---
    print("[Resource Limits (ulimit equivalents)]")
    limit_names = [
        ("RLIMIT_CORE", resource.RLIMIT_CORE, "Core dump size"),
        ("RLIMIT_NOFILE", resource.RLIMIT_NOFILE, "Open files"),
        ("RLIMIT_AS", resource.RLIMIT_AS, "Address space"),
        ("RLIMIT_STACK", resource.RLIMIT_STACK, "Stack size"),
        ("RLIMIT_RSS", resource.RLIMIT_RSS, "Resident set size"),
    ]
    for name, const, desc in limit_names:
        soft, hard = resource.getrlimit(const)
        soft_str = "unlimited" if soft == resource.RLIM_INFINITY else str(soft)
        hard_str = "unlimited" if hard == resource.RLIM_INFINITY else str(hard)
        print(f"  {desc:<22} soft={soft_str:<15} hard={hard_str}")

    # Check if core dumps are enabled
    core_soft, _ = resource.getrlimit(resource.RLIMIT_CORE)
    if core_soft == 0:
        print()
        print("  WARNING: Core dumps are DISABLED (RLIMIT_CORE = 0)")
        print("  Run 'ulimit -c unlimited' to enable crash analysis")

    print()


# ===========================================================================
# DEMO 2: Dmesg Log Parser (Simulated)
# ===========================================================================

def demo_2_dmesg_parser():
    """Parse simulated dmesg output for crash indicators."""
    print("DEMO 2: Dmesg Crash Indicator Parser")
    print("=" * 60)
    print()

    # Simulated dmesg lines representing various crash scenarios
    simulated_dmesg = [
        "[Sat Jun 28 14:23:01 2026] trading_engine[12345]: segfault at 7f3a2b000000 ip 00005555abcd1234 sp 00007ffe12345678 error 4 in trading_engine[555555400000+2000]",
        "[Sat Jun 28 14:23:01 2026] Code: 48 8b 07 48 85 c0 74 0a 48 89 c7 e8 ab cd ef 12",
        "[Sat Jun 28 14:25:30 2026] Out of memory: Kill process 23456 (market_data) score 850 or sacrifice child",
        "[Sat Jun 28 14:25:30 2026] Killed process 23456 (market_data) total-vm:65432100kB, anon-rss:32000000kB, file-rss:12000kB, shmem-rss:0kB",
        "[Sat Jun 28 14:30:00 2026] mce: [Hardware Error]: CPU 3: Machine Check Exception: 5 Bank 7: be00000000800400",
        "[Sat Jun 28 14:30:00 2026] mce: [Hardware Error]: RIP !INEXACT! 00:ffffffff810a1b23",
        "[Sat Jun 28 14:32:15 2026] NMI watchdog: BUG: soft lockup - CPU#5 stuck for 22s! [order_router:34567]",
        "[Sat Jun 28 14:35:00 2026] igb 0000:04:00.0 eth0: igb: eth0 NIC Link is Down",
        "[Sat Jun 28 14:35:01 2026] igb 0000:04:00.0 eth0: igb: eth0 NIC Link is Up 10000 Mbps Full Duplex",
        "[Sat Jun 28 14:40:00 2026] page allocation failure: order:4, mode:0x6040c0(GFP_KERNEL|__GFP_COMP)",
        "[Sat Jun 28 14:45:00 2026] traps: risk_engine[45678] general protection fault ip:00007f1234567890 sp:00007ffd87654321 error:0",
        "[Sat Jun 28 14:50:00 2026] TCP: request_sock_TCP: Possible SYN flooding on port 9001. Sending cookies.",
        "[Sat Jun 28 14:00:00 2026] Normal system startup completed.",
        "[Sat Jun 28 14:01:00 2026] USB device connected: vendor=1234 product=5678",
    ]

    # Crash pattern definitions
    crash_patterns = [
        {
            "name": "SEGFAULT",
            "pattern": re.compile(r"segfault at (\w+).*error (\d+)"),
            "severity": "CRITICAL",
            "description": "Process accessed invalid memory address",
        },
        {
            "name": "OOM_KILL",
            "pattern": re.compile(r"Out of memory: Kill process (\d+) \((\w+)\)"),
            "severity": "CRITICAL",
            "description": "Kernel killed process due to memory exhaustion",
        },
        {
            "name": "MCE",
            "pattern": re.compile(r"[Mm][Cc][Ee].*[Hh]ardware [Ee]rror|Machine Check Exception"),
            "severity": "CRITICAL",
            "description": "Hardware failure detected (CPU/memory/bus error)",
        },
        {
            "name": "SOFT_LOCKUP",
            "pattern": re.compile(r"soft lockup.*CPU#(\d+).*\[(\w+):(\d+)\]"),
            "severity": "HIGH",
            "description": "CPU stuck in kernel mode, possible deadlock",
        },
        {
            "name": "NMI_HARD_LOCKUP",
            "pattern": re.compile(r"NMI watchdog.*hard lockup"),
            "severity": "CRITICAL",
            "description": "CPU completely unresponsive, hard lockup",
        },
        {
            "name": "LINK_DOWN",
            "pattern": re.compile(r"[Ll]ink is [Dd]own|link down"),
            "severity": "HIGH",
            "description": "Network interface lost connectivity",
        },
        {
            "name": "PAGE_ALLOC_FAIL",
            "pattern": re.compile(r"page allocation failure"),
            "severity": "HIGH",
            "description": "Kernel cannot allocate contiguous memory",
        },
        {
            "name": "GPF",
            "pattern": re.compile(r"general protection fault"),
            "severity": "CRITICAL",
            "description": "General protection fault (bad pointer, alignment)",
        },
        {
            "name": "SYN_FLOOD",
            "pattern": re.compile(r"SYN flooding"),
            "severity": "MEDIUM",
            "description": "Possible SYN flood attack or connection backlog",
        },
    ]

    print("Parsing dmesg output for crash indicators...")
    print()

    findings = []
    for line in simulated_dmesg:
        for pattern_info in crash_patterns:
            match = pattern_info["pattern"].search(line)
            if match:
                findings.append({
                    "type": pattern_info["name"],
                    "severity": pattern_info["severity"],
                    "description": pattern_info["description"],
                    "line": line,
                    "match": match.group(0),
                })
                break  # One classification per line

    # Report findings
    severity_order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
    findings.sort(key=lambda f: severity_order.get(f["severity"], 99))

    print(f"Found {len(findings)} crash indicators in {len(simulated_dmesg)} log lines:")
    print()

    for i, finding in enumerate(findings, 1):
        sev = finding["severity"]
        marker = "!!!" if sev == "CRITICAL" else "! " if sev == "HIGH" else "  "
        print(f"  {marker} [{sev:<8}] {finding['type']}")
        print(f"       {finding['description']}")
        print(f"       Log: {finding['line'][:90]}...")
        print()

    # Segfault error code decoder
    print("-" * 50)
    print("Segfault Error Code Decoder:")
    print()
    for finding in findings:
        if finding["type"] == "SEGFAULT":
            match = re.search(r"error (\d+)", finding["line"])
            if match:
                error_code = int(match.group(1))
                page_present = "protection violation" if error_code & 1 else "page not found"
                access_type = "write" if error_code & 2 else "read"
                mode = "user mode" if error_code & 4 else "kernel mode"
                print(f"  Error code {error_code} (binary: {error_code:03b}):")
                print(f"    Bit 0: {page_present}")
                print(f"    Bit 1: {access_type} access")
                print(f"    Bit 2: {mode}")
                print(f"    Summary: {mode} {access_type} caused {page_present}")
    print()


# ===========================================================================
# DEMO 3: PSI Pressure Reader
# ===========================================================================

def demo_3_psi_pressure():
    """Read and interpret PSI (Pressure Stall Information) metrics."""
    print("DEMO 3: PSI (Pressure Stall Information) Monitor")
    print("=" * 60)
    print()

    def parse_psi_line(line):
        """Parse a PSI line into a dict of metric values."""
        parts = line.strip().split()
        if not parts:
            return None
        result = {"type": parts[0]}  # "some" or "full"
        for part in parts[1:]:
            if "=" in part:
                key, val = part.split("=", 1)
                try:
                    result[key] = float(val)
                except ValueError:
                    result[key] = val
        return result

    def classify_pressure(resource_name, ptype, avg10):
        """Classify pressure level based on thresholds."""
        thresholds = {
            "cpu":    {"some": [(60, "DANGER"), (30, "WARNING"), (10, "WATCH"), (0, "GREEN")]},
            "memory": {
                "some": [(20, "DANGER"), (5, "WARNING"), (1, "WATCH"), (0, "GREEN")],
                "full": [(5, "DANGER"), (1, "WARNING"), (0.1, "WATCH"), (0, "GREEN")],
            },
            "io": {
                "some": [(40, "DANGER"), (15, "WARNING"), (5, "WATCH"), (0, "GREEN")],
                "full": [(20, "DANGER"), (5, "WARNING"), (1, "WATCH"), (0, "GREEN")],
            },
        }
        resource_thresh = thresholds.get(resource_name, {})
        type_thresh = resource_thresh.get(ptype, [(100, "UNKNOWN")])
        for threshold, level in type_thresh:
            if avg10 >= threshold:
                return level
        return "GREEN"

    psi_resources = ["cpu", "memory", "io"]
    all_metrics = {}

    print("Reading /proc/pressure/* ...")
    print()

    any_data = False
    for res in psi_resources:
        path = f"/proc/pressure/{res}"
        content = _read_proc_file(path)
        if content:
            any_data = True
            all_metrics[res] = []
            print(f"  /proc/pressure/{res}:")
            for line in content.split("\n"):
                if line.strip():
                    print(f"    {line.strip()}")
                    parsed = parse_psi_line(line)
                    if parsed:
                        all_metrics[res].append(parsed)
            print()

    if not any_data:
        # Simulate PSI data for demonstration
        print("  PSI not available on this platform. Using simulated data.")
        print()
        simulated = {
            "cpu": [
                "some avg10=2.34 avg60=1.87 avg300=0.95 total=8923451",
            ],
            "memory": [
                "some avg10=0.45 avg60=0.82 avg300=0.33 total=1234567",
                "full avg10=0.02 avg60=0.05 avg300=0.01 total=45678",
            ],
            "io": [
                "some avg10=8.71 avg60=5.23 avg300=3.10 total=56789012",
                "full avg10=1.34 avg60=0.87 avg300=0.44 total=2345678",
            ],
        }
        for res in psi_resources:
            all_metrics[res] = []
            print(f"  /proc/pressure/{res} (simulated):")
            for line in simulated[res]:
                print(f"    {line}")
                parsed = parse_psi_line(line)
                if parsed:
                    all_metrics[res].append(parsed)
            print()

    # Interpret metrics
    print("-" * 50)
    print("PSI Analysis Dashboard:")
    print()
    print(f"  {'Resource':<10} {'Type':<6} {'avg10':>8} {'avg60':>8} {'avg300':>8}  {'Status'}")
    print(f"  {'-'*10} {'-'*6} {'-'*8} {'-'*8} {'-'*8}  {'-'*10}")

    status_icons = {
        "GREEN": "[OK]", "WATCH": "[~~]", "WARNING": "[!!]", "DANGER": "[XX]",
    }

    for res in psi_resources:
        for metric in all_metrics.get(res, []):
            ptype = metric.get("type", "?")
            avg10 = metric.get("avg10", 0)
            avg60 = metric.get("avg60", 0)
            avg300 = metric.get("avg300", 0)
            level = classify_pressure(res, ptype, avg10)
            icon = status_icons.get(level, "?")
            print(f"  {res:<10} {ptype:<6} {avg10:>8.2f} {avg60:>8.2f} {avg300:>8.2f}  {icon} {level}")

    print()
    print("  Legend: [OK] = healthy, [~~] = watch, [!!] = warning, [XX] = danger")
    print()

    # Explain PSI vs load average
    print("-" * 50)
    print("PSI vs Load Average -- Why PSI is Better:")
    print()
    print("  Load average says: 'N tasks want to run'")
    print("    -> On N cores, load=N means 100% utilization but 0 stalls")
    print("    -> No breakdown by resource type")
    print()
    print("  PSI says: 'Tasks lost X% of time waiting for <resource>'")
    print("    -> Directly measures wasted time")
    print("    -> Separate metrics for CPU, memory, IO")
    print("    -> 'some' = partial stall, 'full' = complete stall")
    print()


# ===========================================================================
# DEMO 4: Crash Investigation Toolkit
# ===========================================================================

def demo_4_crash_toolkit():
    """Build a comprehensive crash diagnostic data gatherer."""
    print("DEMO 4: Crash Investigation Toolkit")
    print("=" * 60)
    print()

    pid = os.getpid()
    report = {}

    print(f"Gathering diagnostic data for PID {pid}...")
    print()

    # 1. Process identity
    report["pid"] = pid
    report["ppid"] = os.getppid()
    report["platform"] = platform.system()
    report["python"] = sys.version.split()[0]
    report["timestamp"] = time.strftime("%Y-%m-%d %H:%M:%S")

    print(f"[1] Process Identity")
    print(f"    PID:       {report['pid']}")
    print(f"    PPID:      {report['ppid']}")
    print(f"    Platform:  {report['platform']}")
    print(f"    Python:    {report['python']}")
    print(f"    Time:      {report['timestamp']}")
    print()

    # 2. Resource usage
    usage = resource.getrusage(resource.RUSAGE_SELF)
    max_rss = usage.ru_maxrss
    if IS_MACOS:
        max_rss = max_rss // 1024  # macOS reports bytes, convert to KB
    report["max_rss_kb"] = max_rss
    report["user_time"] = usage.ru_utime
    report["sys_time"] = usage.ru_stime
    report["minor_faults"] = usage.ru_minflt
    report["major_faults"] = usage.ru_majflt
    report["voluntary_cs"] = usage.ru_nvcsw
    report["involuntary_cs"] = usage.ru_nivcsw

    print(f"[2] Resource Usage (getrusage)")
    print(f"    Max RSS:          {report['max_rss_kb']} KB")
    print(f"    User CPU time:    {report['user_time']:.4f} sec")
    print(f"    System CPU time:  {report['sys_time']:.4f} sec")
    print(f"    Minor faults:     {report['minor_faults']}")
    print(f"    Major faults:     {report['major_faults']}")
    print(f"    Voluntary CS:     {report['voluntary_cs']}")
    print(f"    Involuntary CS:   {report['involuntary_cs']}")
    print()

    # 3. Memory details from /proc
    print(f"[3] Memory Analysis")
    if IS_LINUX:
        status = _read_proc_file(f"/proc/{pid}/status")
        if status:
            vm_fields = {}
            for line in status.split("\n"):
                for field in ["VmSize", "VmRSS", "VmPeak", "VmSwap",
                              "VmData", "VmStk", "VmLib"]:
                    if line.startswith(field + ":"):
                        vm_fields[field] = line.split(":", 1)[1].strip()
            for field, value in vm_fields.items():
                print(f"    {field:<12} {value}")
                report[field] = value
            # Check for swap usage (bad in HFT)
            swap_val = vm_fields.get("VmSwap", "0 kB")
            swap_kb = int(swap_val.split()[0]) if swap_val.split()[0].isdigit() else 0
            if swap_kb > 0:
                print(f"    WARNING: Process has {swap_kb} kB swapped out!")
    else:
        print(f"    Max RSS: {report['max_rss_kb']} KB (from getrusage)")
        print(f"    (Detailed VM stats require /proc on Linux)")
    print()

    # 4. Open file descriptors
    print(f"[4] Open File Descriptors")
    fd_count = 0
    if IS_LINUX:
        fd_dir = f"/proc/{pid}/fd"
        try:
            fds = os.listdir(fd_dir)
            fd_count = len(fds)
        except OSError:
            fd_count = -1
    else:
        try:
            fds = os.listdir("/dev/fd")
            fd_count = len(fds)
        except OSError:
            fd_count = -1

    soft_limit, _ = resource.getrlimit(resource.RLIMIT_NOFILE)
    report["open_fds"] = fd_count
    report["fd_limit"] = soft_limit
    print(f"    Open FDs:  {fd_count}")
    print(f"    FD limit:  {soft_limit}")
    if fd_count > 0 and soft_limit > 0:
        pct = (fd_count / soft_limit) * 100
        print(f"    Usage:     {pct:.1f}%")
        if pct > 80:
            print(f"    WARNING: FD usage above 80% -- risk of EMFILE errors!")
    print()

    # 5. Core dump settings
    print(f"[5] Core Dump Configuration")
    core_soft, core_hard = resource.getrlimit(resource.RLIMIT_CORE)
    report["core_limit_soft"] = core_soft
    report["core_limit_hard"] = core_hard
    if core_soft == 0:
        print(f"    Core dumps: DISABLED (soft limit = 0)")
        print(f"    PROBLEM: Crashes will not produce core files!")
        print(f"    Fix: ulimit -c unlimited")
    else:
        limit_str = "unlimited" if core_soft == resource.RLIM_INFINITY else str(core_soft)
        print(f"    Core dumps: ENABLED (limit = {limit_str})")

    if IS_LINUX:
        core_pattern = _read_proc_file("/proc/sys/kernel/core_pattern")
        if core_pattern:
            print(f"    Pattern:    {core_pattern}")
            report["core_pattern"] = core_pattern
            if core_pattern.startswith("|"):
                print(f"    Note: Piped to a handler (e.g., apport, systemd-coredump)")
    print()

    # 6. System pressure (PSI)
    print(f"[6] System Pressure (PSI)")
    if IS_LINUX:
        for res in ["cpu", "memory", "io"]:
            content = _read_proc_file(f"/proc/pressure/{res}")
            if content:
                for line in content.split("\n"):
                    if line.strip():
                        print(f"    {res}: {line.strip()}")
                report[f"psi_{res}"] = content
        if not any(_read_proc_file(f"/proc/pressure/{r}") for r in ["cpu", "memory", "io"]):
            print(f"    PSI not available (requires Linux 4.20+)")
    else:
        print(f"    PSI not available on {platform.system()}")
    print()

    # Summary
    print("-" * 50)
    print("Diagnostic Summary:")
    print(f"  Data points collected: {len(report)}")
    print(f"  Platform: {report['platform']}")

    issues = []
    if report.get("major_faults", 0) > 10:
        issues.append("Major page faults detected (possible I/O stalls)")
    if fd_count > 0 and soft_limit > 0 and (fd_count / soft_limit) > 0.8:
        issues.append("FD usage above 80%")
    if core_soft == 0:
        issues.append("Core dumps disabled")

    if issues:
        print(f"  Issues found: {len(issues)}")
        for issue in issues:
            print(f"    - {issue}")
    else:
        print(f"  No immediate issues detected")
    print()


# ===========================================================================
# DEMO 5: File Descriptor & Memory Mapping Analyzer
# ===========================================================================

def demo_5_fd_and_mapping_analyzer():
    """Analyze file descriptors and memory mappings for anomalies."""
    print("DEMO 5: FD & Memory Mapping Analyzer")
    print("=" * 60)
    print()

    pid = os.getpid()

    # --- FD Analysis ---
    print("[File Descriptor Analysis]")
    print()

    # Open some files to make the demo interesting
    temp_fds = []
    try:
        for i in range(5):
            fd = os.open(os.devnull, os.O_RDONLY)
            temp_fds.append(fd)
    except OSError:
        pass

    fd_types = defaultdict(int)
    fd_details = []

    if IS_LINUX:
        fd_dir = f"/proc/{pid}/fd"
        try:
            for fd_name in sorted(os.listdir(fd_dir), key=int):
                try:
                    target = os.readlink(os.path.join(fd_dir, fd_name))
                    # Classify the fd
                    if target.startswith("/dev/"):
                        fd_types["device"] += 1
                    elif target.startswith("pipe:"):
                        fd_types["pipe"] += 1
                    elif target.startswith("socket:"):
                        fd_types["socket"] += 1
                    elif target.startswith("anon_inode:"):
                        fd_types["anon_inode"] += 1
                    elif target.startswith("/proc/"):
                        fd_types["proc"] += 1
                    else:
                        fd_types["file"] += 1
                    fd_details.append((fd_name, target))
                except OSError:
                    fd_types["unreadable"] += 1
        except OSError:
            print("  Cannot read /proc/self/fd")
    else:
        # macOS: limited info
        try:
            for fd_name in sorted(os.listdir("/dev/fd"), key=int):
                fd_types["fd"] += 1
                fd_details.append((fd_name, "(target unknown on macOS)"))
        except OSError:
            print("  Cannot enumerate file descriptors")

    print(f"  Total open FDs: {sum(fd_types.values())}")
    print(f"  Breakdown:")
    for ftype, count in sorted(fd_types.items(), key=lambda x: -x[1]):
        bar = "#" * min(count, 40)
        print(f"    {ftype:<12} {count:>4}  {bar}")
    print()

    # Show first few FDs
    print(f"  Details (first 10):")
    for fd_name, target in fd_details[:10]:
        print(f"    fd {fd_name:>4} -> {target}")
    if len(fd_details) > 10:
        print(f"    ... ({len(fd_details) - 10} more)")
    print()

    # Close temp fds
    for fd in temp_fds:
        try:
            os.close(fd)
        except OSError:
            pass

    # --- Memory Mapping Analysis ---
    print("[Memory Mapping Analysis]")
    print()

    if IS_LINUX:
        maps = _read_proc_file(f"/proc/{pid}/maps")
        if maps:
            region_types = defaultdict(lambda: {"count": 0, "size_total": 0})
            for line in maps.split("\n"):
                if not line.strip():
                    continue
                parts = line.split()
                addr_range = parts[0]
                perms = parts[1] if len(parts) > 1 else "?"
                # Parse address range for size
                try:
                    start_s, end_s = addr_range.split("-")
                    size = int(end_s, 16) - int(start_s, 16)
                except (ValueError, IndexError):
                    size = 0

                # Classify by name/path
                path = parts[-1] if len(parts) >= 6 else ""
                if "[heap]" in line:
                    rtype = "heap"
                elif "[stack]" in line:
                    rtype = "stack"
                elif "[vdso]" in line or "[vvar]" in line or "[vsyscall]" in line:
                    rtype = "vdso/kernel"
                elif ".so" in path:
                    rtype = "shared_lib"
                elif path.startswith("/"):
                    rtype = "mapped_file"
                elif path == "" or path == "0":
                    rtype = "anonymous"
                else:
                    rtype = "other"

                region_types[rtype]["count"] += 1
                region_types[rtype]["size_total"] += size

            print(f"  {'Region Type':<15} {'Count':>6} {'Total Size':>14}")
            print(f"  {'-'*15} {'-'*6} {'-'*14}")
            for rtype, info in sorted(region_types.items(),
                                      key=lambda x: -x[1]["size_total"]):
                size_mb = info["size_total"] / (1024 * 1024)
                print(f"  {rtype:<15} {info['count']:>6} {size_mb:>11.2f} MB")
            total_size = sum(v["size_total"] for v in region_types.values())
            total_count = sum(v["count"] for v in region_types.values())
            print(f"  {'TOTAL':<15} {total_count:>6} {total_size/(1024*1024):>11.2f} MB")
    else:
        print("  Memory mapping analysis requires /proc (Linux only).")
        print("  On macOS, use: vmmap PID")
        print()
        # Show what we can via resource module
        usage = resource.getrusage(resource.RUSAGE_SELF)
        max_rss = usage.ru_maxrss
        if IS_MACOS:
            max_rss = max_rss // 1024
        print(f"  Process max RSS: {max_rss} KB")
        print(f"  Minor page faults: {usage.ru_minflt}")
        print(f"  Major page faults: {usage.ru_majflt}")

    print()

    # --- HFT-specific FD concerns ---
    print("[HFT FD Concerns]")
    print("  Common FD issues in trading systems:")
    print("    1. FD leaks: connections opened but never closed")
    print("       -> Monitor FD count over time; should be stable")
    print("    2. Hitting RLIMIT_NOFILE: causes EMFILE errors")
    print("       -> Set ulimit -n high (65536+), monitor usage")
    print("    3. Stale sockets: connections to crashed counterparties")
    print("       -> Use TCP keepalive or application-level heartbeats")
    print("    4. Too many mmap regions: can hit vm.max_map_count")
    print("       -> Default 65530, increase for JVM-based systems")
    print()


# ===========================================================================
# KEY TAKEAWAYS
# ===========================================================================

def print_takeaways():
    """Print key takeaways for HFT interviews."""
    print()
    print("=" * 60)
    print("KEY TAKEAWAYS FOR HFT INTERVIEWS")
    print("=" * 60)
    print("""
    1. CORE DUMPS: Enable BEFORE you need them. ulimit -c unlimited
       and a sensible core_pattern. Without the corpse, you cannot
       do a postmortem. For huge processes, tune coredump_filter.

    2. DMESG FIRST: Always check kernel ring buffer first after a
       crash. The kernel sees everything: OOM kills, segfaults,
       hardware errors (MCE), lockups (NMI watchdog), and network
       link state changes.

    3. /proc IS FREE: Reading /proc/[pid]/status, smaps, io, fd
       has ZERO overhead on the traced process. It is passive
       observation of kernel data structures. Use it freely in
       production.

    4. PSI > LOAD AVERAGE: Pressure Stall Information measures
       actual time lost waiting for resources. Load average just
       counts runnable tasks. PSI gives per-resource (cpu/mem/io)
       breakdown with severity (some vs full).

    5. NEVER STRACE PRODUCTION: strace uses ptrace() which stops
       the process on every syscall (10-100x overhead). Use
       eBPF-based tools (bpftrace, perf trace) instead. They run
       in kernel space with near-zero overhead.

    6. MEMORY LEAK DETECTION: /proc/[pid]/status VmRSS over time.
       If monotonically increasing, you have a leak. Use smaps to
       find which mapping is growing. Use Private_Dirty specifically.

    7. PREPARATION: Have diagnostic scripts ready before crashes
       happen. During an outage, time pressure prevents careful
       tool development. Build and test your toolkit in advance.
""")


# ===========================================================================
# MAIN
# ===========================================================================

def main():
    print()
    print("*" * 70)
    print("*  BONUS 9: CRASH ANALYSIS & DEBUGGING                              *")
    print("*  Postmortem Investigation for HFT Systems                          *")
    print("*" * 70)
    print()

    # Demo 1: /proc profiler
    demo_1_proc_process_profiler()

    print("=" * 60)
    print()

    # Demo 2: dmesg parser
    demo_2_dmesg_parser()

    print("=" * 60)
    print()

    # Demo 3: PSI pressure
    demo_3_psi_pressure()

    print("=" * 60)
    print()

    # Demo 4: Crash investigation toolkit
    demo_4_crash_toolkit()

    print("=" * 60)
    print()

    # Demo 5: FD and mapping analyzer
    demo_5_fd_and_mapping_analyzer()

    # Key takeaways
    print_takeaways()


if __name__ == "__main__":
    main()


# =============================================================================
# FURTHER READING
# =============================================================================
# - Linux kernel docs, "Documentation for Kdump" — reserving crashkernel
#   memory, the capture kernel, and dumping vmcore on panic —
#   https://docs.kernel.org/admin-guide/kdump/kdump.html
# - D. Anderson, "White Paper: Red Hat Crash Utility" — commands to walk
#   kernel stacks, structs and slab from a vmcore or live system —
#   https://crash-utility.github.io/crash_whitepaper.html
# - Brendan Gregg, "gdb Debugging Full Example (ncurses)" — a complete
#   core-dump/gdb session with real output and dead ends —
#   https://www.brendangregg.com/blog/2016-08-09/gdb-example-ncurses.html
# =============================================================================
