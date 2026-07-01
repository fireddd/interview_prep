"""
Exercise -- Day 8: OS Abstractions
=====================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_08.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: In the "everything is a file" abstraction, what is the primary advantage
    for HFT systems managing hundreds of concurrent market data connections?
    A) Files are always faster than sockets
    B) A uniform read/write/close interface lets you manage sockets, pipes,
       and files with the same syscall set and select/poll/epoll machinery
    C) The kernel automatically encrypts all file descriptors
    D) File descriptors cannot be exhausted because the OS recycles them

Q2: A trading system hits "Too many open files" after opening 1021 market
    data feeds. What is the most likely explanation?
    A) The kernel has run out of memory
    B) The process hit its per-process FD soft limit (commonly 1024), and
       FDs 0-2 (stdin/stdout/stderr) consumed three slots
    C) Python garbage collection closed some sockets prematurely
    D) The network stack ran out of ephemeral ports

Q3: On Linux, /proc/<pid>/fd/ exposes every open FD as a symlink. Why is
    this valuable for monitoring a latency-sensitive trading application?
    A) It lets you modify FDs without restarting the process
    B) It provides a zero-copy interface for reading market data
    C) It lets external tools inspect open connections, socket states, and
       resource leaks without attaching a debugger
    D) It automatically closes leaked file descriptors

Q4: Which Linux namespace type isolates a risk-checking service's network
    stack from the order gateway's connections?
    A) PID namespace
    B) Mount namespace
    C) Network namespace
    D) User namespace

Q5: When a process calls fork(), what happens to its file descriptor table?
    A) The child gets an empty FD table and must reopen all files
    B) The child gets a copy of the parent's FD table; both share the
       underlying open file descriptions (seek offsets, flags)
    C) The child shares the exact same FD table (not a copy) with the parent
    D) Only FDs marked with FD_CLOEXEC are inherited by the child

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  Uniform interface lets select/poll/epoll multiplex heterogeneous I/O
        sources -- critical for HFT event loops handling many feeds.
Q2 = B  Default soft limit is often 1024. FDs 0-2 are pre-allocated, leaving
        1021. Use ulimit -n to raise the limit.
Q3 = C  /proc/<pid>/fd/ lets monitoring daemons inspect connections and detect
        leaks without ptrace or debugger overhead.
Q4 = C  Network namespaces give a process its own interfaces, routing tables,
        and ports, isolating risk traffic from the order gateway.
Q5 = B  fork() duplicates the FD table. Parent and child share the same
        underlying open-file descriptions (seek offsets, flags).
"""

import os
import sys
import time
import socket
import subprocess
import resource
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Easy    Time limit: 10 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Process Info Parser (macOS compatible)
# =============================================================================
def exercise_1():
    """
    Gather current process info using OS interfaces.
    TODO:
        1. Get PID, PPID, UID, GID via os module.
        2. Get max RSS via resource.getrusage (on macOS it's bytes, not KB).
        3. Run: ps -o pid,ppid,rss,vsz,comm -p <pid>
        4. Count open FDs via: lsof -p <pid>
        5. Return dict with: pid, ppid, uid, gid, max_rss_kb, ps_output,
           open_fd_count.
    """
    pass


# =============================================================================
# EXERCISE 2: File Descriptor Tracker
# =============================================================================
def exercise_2():
    """
    Open multiple resource types, detect their FD types, then clean up.
    TODO:
        1. Probe lowest available FD (open /dev/null, record FD, close it).
        2. Open: a) regular file (os.open, O_CREAT|O_RDWR), b) TCP socket,
           c) pipe (os.pipe). Collect their FD numbers.
        3. Use os.fstat + stat.S_ISREG/S_ISSOCK/S_ISFIFO to detect type.
        4. Print FD number and detected type for each.
        5. Close all, verify os.fstat raises OSError on each.
        6. Return list of (fd, type_name) tuples.
    """
    pass


# =============================================================================
# EXERCISE 3: Virtual Filesystem Explorer (macOS compatible)
# =============================================================================
def exercise_3():
    """
    Explore macOS equivalents of /proc and /sys.
    TODO:
        1. List /dev/ entries; count disk*, tty*, pty* devices.
        2. Parse "sysctl -n hw.memsize" -> memory in GB.
        3. Parse "sysctl -n hw.ncpu" -> CPU count.
        4. Parse "sysctl -n kern.ostype" and "kern.osrelease".
        5. Return dict: disk_count, tty_count, pty_count, memory_gb,
           cpu_count, os_type, os_release.
    """
    pass


# =============================================================================
# EXERCISE 4: Namespace Simulation
# =============================================================================
def exercise_4():
    """
    Simulate Linux namespace concepts on macOS using subprocesses.
    TODO:
        1. PID demo: spawn subprocess that prints its PID, compare with ours.
        2. Mount demo: create temp dir + file, show parent sees it (in a real
           mount NS you could hide it from other processes).
        3. Env demo: spawn subprocess with TRADING_ENV=isolated in its env,
           verify child sees it but parent does not.
        4. Return dict with pid_demo, mount_demo, env_demo results.
    """
    pass


# =============================================================================
# EXERCISE 5: Abstraction Layer Benchmark
# =============================================================================
def exercise_5(iterations=50000):
    """
    Benchmark raw FD ops vs buffered I/O vs flush-each-write.
    TODO:
        1. Raw FD: os.open/os.write b"AAPL 150.25\\n" N times / os.close.
        2. Buffered: open('w'), write str N times, close.
        3. Flush-each: open('w'), write+flush N times, close.
        4. Print table: method, total_time, ops_per_sec.
        5. Clean up temp file. Return dict of method -> ops_per_sec.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """Process info parser using macOS-compatible interfaces."""
    print("--- Exercise 1: Process Info Parser ---\n")
    pid, ppid, uid, gid = os.getpid(), os.getppid(), os.getuid(), os.getgid()
    usage = resource.getrusage(resource.RUSAGE_SELF)
    max_rss_kb = usage.ru_maxrss // 1024 if sys.platform == "darwin" else usage.ru_maxrss

    try:
        ps_out = subprocess.run(["ps", "-o", "pid,ppid,rss,vsz,comm", "-p",
                                 str(pid)], capture_output=True, text=True,
                                timeout=5).stdout.strip()
    except (subprocess.TimeoutExpired, FileNotFoundError):
        ps_out = "(unavailable)"

    try:
        lsof_out = subprocess.run(["lsof", "-p", str(pid)], capture_output=True,
                                  text=True, timeout=5).stdout
        fd_count = max(0, len(lsof_out.strip().splitlines()) - 1)
    except (subprocess.TimeoutExpired, FileNotFoundError):
        fd_count = -1

    info = {"pid": pid, "ppid": ppid, "uid": uid, "gid": gid,
            "max_rss_kb": max_rss_kb, "ps_output": ps_out,
            "open_fd_count": fd_count}
    for k, v in info.items():
        if k == "ps_output":
            print(f"  {k}:\n    {v.replace(chr(10), chr(10) + '    ')}")
        else:
            print(f"  {k}: {v}")
    print()
    return info


def solution_2():
    """File descriptor tracker with type detection."""
    import stat as stat_mod
    print("--- Exercise 2: File Descriptor Tracker ---\n")

    probe_fd = os.open("/dev/null", os.O_RDONLY)
    os.close(probe_fd)
    print(f"  Lowest available FD (baseline): {probe_fd}")

    tmp = "/tmp/_ex8_fdtest.tmp"
    file_fd = os.open(tmp, os.O_CREAT | os.O_RDWR, 0o644)
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    r_fd, w_fd = os.pipe()

    results = []
    for fd, label in [(file_fd, "file"), (sock.fileno(), "socket"), (r_fd, "pipe")]:
        mode = os.fstat(fd).st_mode
        if stat_mod.S_ISREG(mode):
            detected = "regular_file"
        elif stat_mod.S_ISSOCK(mode):
            detected = "socket"
        elif stat_mod.S_ISFIFO(mode):
            detected = "pipe/fifo"
        else:
            detected = "other"
        results.append((fd, detected))
        print(f"  FD {fd}: expected={label}, detected={detected}")

    os.close(file_fd); os.close(r_fd); os.close(w_fd); sock.close()
    os.unlink(tmp)

    for fd, _ in results:
        try:
            os.fstat(fd)
            print(f"  FD {fd}: still open (unexpected)")
        except OSError:
            print(f"  FD {fd}: confirmed closed")
    print()
    return results


def solution_3():
    """Virtual filesystem explorer for macOS."""
    print("--- Exercise 3: Virtual Filesystem Explorer ---\n")
    dev = os.listdir("/dev")
    counts = {prefix: sum(1 for e in dev if e.startswith(prefix))
              for prefix in ("disk", "tty", "pty")}
    print(f"  /dev entries: {len(dev)} total")
    for prefix, n in counts.items():
        print(f"    {prefix} devices: {n}")

    def _sysctl(key):
        try:
            return subprocess.run(["sysctl", "-n", key], capture_output=True,
                                  text=True, timeout=5).stdout.strip()
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return None

    mem_gb = round(int(_sysctl("hw.memsize") or 0) / (1024**3), 2)
    cpus = int(_sysctl("hw.ncpu") or 0)
    os_type = _sysctl("kern.ostype") or "unknown"
    os_rel = _sysctl("kern.osrelease") or "unknown"
    print(f"  Memory: {mem_gb} GB  |  CPUs: {cpus}  |  OS: {os_type} {os_rel}\n")
    return {"disk_count": counts["disk"], "tty_count": counts["tty"],
            "pty_count": counts["pty"], "memory_gb": mem_gb,
            "cpu_count": cpus, "os_type": os_type, "os_release": os_rel}


def solution_4():
    """Namespace-like isolation demonstration."""
    import tempfile
    print("--- Exercise 4: Namespace Simulation ---\n")

    # PID demo
    parent_pid = os.getpid()
    child_pid = int(subprocess.run(
        [sys.executable, "-c", "import os; print(os.getpid())"],
        capture_output=True, text=True, timeout=5).stdout.strip())
    print(f"  PID demo: parent={parent_pid}, child={child_pid}")
    print(f"    Different PIDs: {parent_pid != child_pid}")
    print("    (Real PID NS: child would see itself as PID 1)\n")

    # Mount demo
    tmp_dir = tempfile.mkdtemp(prefix="ns_mount_")
    test_file = os.path.join(tmp_dir, "market_data.conf")
    with open(test_file, "w") as f:
        f.write("exchange=NYSE\n")
    print(f"  Mount demo: parent sees {test_file}: {os.path.exists(test_file)}")
    print("    (Real mount NS: could overlay/hide without affecting others)\n")
    os.unlink(test_file); os.rmdir(tmp_dir)

    # Env demo
    env_var = "TRADING_ENV"
    mod_env = {**os.environ, env_var: "isolated"}
    child_saw = subprocess.run(
        [sys.executable, "-c", f"import os; print(os.environ.get('{env_var}',''))"],
        capture_output=True, text=True, env=mod_env, timeout=5
    ).stdout.strip() == "isolated"
    parent_has = env_var in os.environ
    print(f"  Env demo: child saw {env_var}: {child_saw}, parent has it: {parent_has}\n")

    return {"pid_demo": (parent_pid, child_pid), "mount_demo": tmp_dir,
            "env_demo": {"child_saw_var": child_saw, "parent_has_var": parent_has}}


def solution_5(iterations=50000):
    """Benchmark different I/O abstraction layers."""
    print("--- Exercise 5: Abstraction Layer Benchmark ---\n")
    tmp = "/tmp/_ex8_bench.tmp"
    data_b, data_s = b"AAPL 150.25\n", "AAPL 150.25\n"
    results = {}

    # Raw FD
    t = time.perf_counter()
    fd = os.open(tmp, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o644)
    for _ in range(iterations):
        os.write(fd, data_b)
    os.close(fd)
    results["raw_fd"] = iterations / (time.perf_counter() - t)

    # Buffered
    t = time.perf_counter()
    with open(tmp, "w") as f:
        for _ in range(iterations):
            f.write(data_s)
    results["buffered"] = iterations / (time.perf_counter() - t)

    # Flush each write
    t = time.perf_counter()
    with open(tmp, "w") as f:
        for _ in range(iterations):
            f.write(data_s)
            f.flush()
    results["flush_each"] = iterations / (time.perf_counter() - t)

    print(f"  {'Method':<16} {'Total (s)':>10} {'Ops/sec':>14}")
    print(f"  {'-' * 42}")
    for method, ops in results.items():
        print(f"  {method:<16} {iterations/ops:>10.4f} {ops:>14,.0f}")
    print(f"\n  Buffered is fastest (fewer syscalls). Flush-each is safest.\n")

    os.unlink(tmp)
    return results


# =====================================================================
# MAIN
# =====================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 8: OS ABSTRACTIONS")
    print("=" * 60 + "\n")
    solution_1()
    solution_2()
    solution_3()
    solution_4()
    solution_5()
    print("=" * 60)
    print("  ALL EXERCISES COMPLETE")
    print("=" * 60)
