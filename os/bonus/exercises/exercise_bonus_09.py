"""
Exercise -- Bonus 09: Crash Analysis & Debugging
==================================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_bonus_09.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: A production process crashes at 3 AM with no application logs.
    What is the FIRST system-level artifact you should check?
    A) /var/log/syslog -- it has all application output
    B) dmesg (kernel ring buffer) -- it records OOM kills, segfaults,
       hardware errors, and other kernel-level crash indicators
    C) top -- to see if the process is still running
    D) strace -- attach to the crashed process and replay the fault

Q2: A kernel log shows: segfault at 0 ip 00007f3a error 6
    What does "error 6" (binary 110) mean?
    A) Kernel-mode read from a present page (permission violation)
    B) User-mode write to a present page (protection fault)
    C) User-mode write to a non-present page (NULL ptr dereference)
    D) User-mode read from a non-present page

Q3: What does PSI (Pressure Stall Information) tell you that
    load average does NOT?
    A) The number of runnable processes in the scheduler queue
    B) The actual percentage of wall-clock time that tasks are stalled
       waiting for CPU, memory, or I/O -- quantifying lost work
    C) The 1/5/15-minute exponential moving average of CPU usage
    D) The number of context switches per second

Q4: Why is running strace on a production HFT system dangerous?
    A) strace modifies the binary on disk, requiring a rebuild
    B) strace uses ptrace which context-switches on EVERY syscall,
       imposing 10-100x overhead -- missed trades, stale quotes
    C) strace only works on debug builds
    D) strace requires root which is never available in production

Q5: When investigating a memory leak, which /proc metric matters MOST?
    A) VmSize -- worry when it exceeds physical RAM
    B) VmRSS (Resident Set Size) -- worry when it grows monotonically,
       approaching cgroup limit or physical RAM
    C) VmPeak -- worry when it exceeds swap space
    D) VmData -- worry when it exceeds the stack size ulimit

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  dmesg records OOM kills, segfaults, MCE, lockups, NIC link changes.
        Application logs may not capture kernel-initiated kills.

Q2 = C  Error code bitfield: bit0=present(0/1), bit1=write(0/1), bit2=user(0/1).
        Error 6 = 0b110: user(1), write(1), not-present(0). User-mode write
        to unmapped page -- classic NULL pointer write.

Q3 = B  Load average counts runnable+uninterruptible tasks (queue depth).
        PSI measures actual % of time tasks stall. "some cpu 25.00" = 25%
        of wall-clock time had tasks waiting for CPU. Actionable signal.

Q4 = B  ptrace intercepts every syscall entry/exit with 2 context switches
        each. For millions of syscalls/sec in HFT, this adds 10-100x latency.
        Use eBPF/bpftrace instead for production tracing.

Q5 = B  VmSize includes mmap regions, shared libs, reserved pages -- can be
        100GB with 500MB actual usage. VmRSS = pages in RAM now. Monotonic
        growth = leak. Compare against cgroup memory.limit.
"""

import os
import re
import time
import resource
import platform
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Dmesg Crash Indicator Parser
# =============================================================================
def exercise_1():
    """
    TODO: Parse SIMULATED_DMESG_LINES and classify each by event type.

    For each line, detect: SEGFAULT, OOM_KILL, MCE, SOFT_LOCKUP, LINK_DOWN,
    or UNKNOWN using regex. For SEGFAULTs, decode the error code bitfield
    (bit0=present, bit1=write, bit2=user).

    Severity: MCE=5, OOM_KILL=4, SOFT_LOCKUP=4, SEGFAULT=3, LINK_DOWN=2, UNKNOWN=1

    Return: list of dicts sorted by severity descending:
        [{"type": str, "severity": int, "detail": str, "raw": str}, ...]
    """
    pass


SIMULATED_DMESG_LINES = [
    "[  142.857321] myapp[12345]: segfault at 0 ip 00007f3a2b1c4d50 sp 00007ffd3e2a1b80 error 6 in myapp[400000+5000]",
    "[  142.857500] Out of memory: Killed process 6789 (data_loader) total-vm:8388608kB, anon-rss:7340032kB",
    "[  300.123456] mce: [Hardware Error]: Machine check events logged",
    "[  500.654321] watchdog: BUG: soft lockup - CPU#3 stuck for 22s! [worker:9876]",
    "[  600.111222] e1000e 0000:00:19.0: eth0: NIC Link is Down",
    "[  700.333444] myapp[12345]: segfault at 7f3a2b000010 ip 00007f3a2b1c4e00 sp 00007ffd3e2a1c00 error 4 in libfoo.so[7f3a2b000000+10000]",
    "[  800.555666] TCP: request_sock_TCP: Possible SYN flooding on port 8080.",
    "[  142.858000] oom-kill:constraint=CONSTRAINT_MEMCG,nodemask=(null),task=cache_server,pid=5555",
]


# =============================================================================
# EXERCISE 2: Process Profiler Using resource Module
# =============================================================================
def exercise_2():
    """
    TODO: Gather process diagnostics using resource.getrusage(RUSAGE_SELF).

    Collect: ru_maxrss (normalize: macOS=bytes, Linux=KB), ru_minflt,
    ru_majflt, ru_nvcsw, ru_nivcsw, ru_utime, ru_stime.
    Check core dump limits (RLIMIT_CORE) and FD limits (RLIMIT_NOFILE).
    Count open FDs via /proc/self/fd (Linux) or os.fstat fallback (macOS).

    Return: {"max_rss_kb": int, "minor_faults": int, "major_faults": int,
             "voluntary_ctx_switches": int, "involuntary_ctx_switches": int,
             "user_cpu_sec": float, "system_cpu_sec": float,
             "core_dump_enabled": bool, "core_limit_soft": str,
             "core_limit_hard": str, "fd_limit_soft": int,
             "fd_limit_hard": int, "fd_current": int, "platform": str}
    """
    pass


# =============================================================================
# EXERCISE 3: PSI Pressure Analyzer
# =============================================================================
def exercise_3():
    """
    TODO: Parse SIMULATED_PSI_DATA and classify pressure levels.

    PSI format: "some avg10=X.XX avg60=X.XX avg300=X.XX total=N"
    "some" = at least one task stalled; "full" = ALL tasks stalled.
    CPU only has "some" (never fully idle if tasks are runnable).

    Thresholds (by avg10): GREEN <10, WATCH 10-25, WARNING 25-50, DANGER >=50.

    Return: {"cpu": {"some": {"avg10": float, ..., "status": str}},
             "memory": {"some": {...}, "full": {...}},
             "io": {"some": {...}, "full": {...}},
             "worst_resource": str, "worst_pressure": float}
    """
    pass


SIMULATED_PSI_DATA = {
    "cpu": [
        "some avg10=31.50 avg60=22.10 avg300=15.80 total=5923810",
    ],
    "memory": [
        "some avg10=5.20 avg60=3.10 avg300=1.50 total=1230456",
        "full avg10=2.80 avg60=1.50 avg300=0.80 total=890123",
    ],
    "io": [
        "some avg10=55.30 avg60=42.10 avg300=28.50 total=9876543",
        "full avg10=40.20 avg60=30.50 avg300=20.10 total=7654321",
    ],
}


# =============================================================================
# EXERCISE 4: Crash Investigation Toolkit
# =============================================================================
def exercise_4():
    """
    TODO: Combine diagnostics into a single crash investigation report.

    Gather: resource usage, FD info (count + limits + usage%), core dump
    config, memory allocation test (alloc 1M ints, measure RSS delta).

    Auto-flag issues: FD usage >80%, core dumps disabled, major faults >100,
    involuntary context switches >1000.

    Return: {"resource_usage": dict, "file_descriptors": dict,
             "core_dump": dict, "memory_test": dict,
             "issues": [str, ...], "issue_count": int}
    """
    pass


# =====================================================================
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# =====================================================================


def solution_1():
    """Dmesg crash indicator parser with segfault error code decoding."""
    severity_map = {"MCE": 5, "OOM_KILL": 4, "SOFT_LOCKUP": 4,
                    "SEGFAULT": 3, "LINK_DOWN": 2, "UNKNOWN": 1}

    def decode_error(code):
        mode = "user-mode" if code & 0x4 else "kernel-mode"
        op = "write to" if code & 0x2 else "read from"
        page = "present page (protection fault)" if code & 0x1 \
            else "non-present page (unmapped address)"
        return f"{mode} {op} {page}"

    def classify(line):
        m = re.search(r"segfault at ([0-9a-fA-F]+)\s+ip\s+([0-9a-fA-F]+)"
                      r".*error\s+(\d+)", line)
        if m:
            ec = int(m.group(3))
            return {"type": "SEGFAULT", "severity": 3,
                    "detail": f"addr=0x{m.group(1)} ip=0x{m.group(2)} "
                              f"error={ec} ({decode_error(ec)})", "raw": line}

        m = re.search(r"Out of memory: Killed process (\d+) \((\w+)\)", line)
        if m:
            return {"type": "OOM_KILL", "severity": 4,
                    "detail": f"OOM killed {m.group(2)} (pid {m.group(1)})",
                    "raw": line}
        m = re.search(r"oom-kill:.*task=(\w+),pid=(\d+)", line)
        if m:
            return {"type": "OOM_KILL", "severity": 4,
                    "detail": f"OOM killed {m.group(1)} (pid {m.group(2)})",
                    "raw": line}

        if re.search(r"[Mm]achine [Cc]heck|Hardware Error", line):
            return {"type": "MCE", "severity": 5,
                    "detail": "Hardware fault (MCE) -- check CPU/RAM",
                    "raw": line}

        m = re.search(r"soft lockup.*CPU#(\d+) stuck for (\d+)s", line)
        if m:
            return {"type": "SOFT_LOCKUP", "severity": 4,
                    "detail": f"CPU#{m.group(1)} stuck {m.group(2)}s",
                    "raw": line}

        if re.search(r"[Ll]ink\s+is\s+[Dd]own", line):
            m2 = re.search(r"(\w+):\s+(?:NIC\s+)?[Ll]ink", line)
            iface = m2.group(1) if m2 else "unknown"
            return {"type": "LINK_DOWN", "severity": 2,
                    "detail": f"NIC {iface} link down", "raw": line}

        return {"type": "UNKNOWN", "severity": 1,
                "detail": line.strip(), "raw": line}

    findings = sorted([classify(l) for l in SIMULATED_DMESG_LINES],
                      key=lambda f: (-f["severity"], f["type"]))

    print("  Dmesg Crash Indicator Analysis:")
    print(f"  {'Sev':>3}  {'Type':<12}  Detail")
    print(f"  {'-'*3}  {'-'*12}  {'-'*50}")
    for f in findings:
        print(f"  {f['severity']:>3}  {f['type']:<12}  {f['detail']}")
    print(f"\n  Error code reference:")
    for code in [4, 6, 7]:
        print(f"    error {code} (0b{code:03b}): {decode_error(code)}")
    return findings


def solution_2():
    """Process profiler using resource module."""
    usage = resource.getrusage(resource.RUSAGE_SELF)
    is_mac = platform.system() == "Darwin"
    max_rss_kb = usage.ru_maxrss // 1024 if is_mac else usage.ru_maxrss

    core_s, core_h = resource.getrlimit(resource.RLIMIT_CORE)
    fd_s, fd_h = resource.getrlimit(resource.RLIMIT_NOFILE)

    def limit_str(v):
        if v == resource.RLIM_INFINITY:
            return "unlimited"
        return "0 (disabled)" if v == 0 else str(v)

    fd_cur = 0
    if os.path.isdir("/proc/self/fd"):
        try:
            fd_cur = len(os.listdir("/proc/self/fd"))
        except OSError:
            fd_cur = -1
    else:
        for n in range(min(fd_s, 4096)):
            try:
                os.fstat(n)
                fd_cur += 1
            except OSError:
                if n > fd_cur + 20:
                    break

    result = {
        "max_rss_kb": max_rss_kb, "minor_faults": usage.ru_minflt,
        "major_faults": usage.ru_majflt,
        "voluntary_ctx_switches": usage.ru_nvcsw,
        "involuntary_ctx_switches": usage.ru_nivcsw,
        "user_cpu_sec": round(usage.ru_utime, 4),
        "system_cpu_sec": round(usage.ru_stime, 4),
        "core_dump_enabled": core_s != 0,
        "core_limit_soft": limit_str(core_s),
        "core_limit_hard": limit_str(core_h),
        "fd_limit_soft": fd_s, "fd_limit_hard": fd_h,
        "fd_current": fd_cur, "platform": platform.system(),
    }

    print("  Process Resource Profile:")
    print(f"    Max RSS:           {max_rss_kb:>10,} KB ({max_rss_kb/1024:.1f} MB)")
    print(f"    Page faults:       {usage.ru_minflt:>10,} minor, "
          f"{usage.ru_majflt:,} major")
    print(f"    Context switches:  {usage.ru_nvcsw:>10,} voluntary, "
          f"{usage.ru_nivcsw:,} involuntary")
    print(f"    CPU time:          {usage.ru_utime:.4f}s user, "
          f"{usage.ru_stime:.4f}s system")
    print(f"    Core dumps:        {'enabled' if core_s != 0 else 'DISABLED'} "
          f"(soft={limit_str(core_s)})")
    print(f"    FDs:               {fd_cur} open / {fd_s} soft / {fd_h} hard")
    return result


def solution_3():
    """PSI pressure analyzer."""
    def classify(avg10):
        if avg10 < 10: return "GREEN"
        if avg10 < 25: return "WATCH"
        if avg10 < 50: return "WARNING"
        return "DANGER"

    def parse_line(line):
        m = re.match(r"(some|full)\s+avg10=([0-9.]+)\s+avg60=([0-9.]+)\s+"
                     r"avg300=([0-9.]+)\s+total=(\d+)", line)
        if not m:
            return None, None
        a10, a60, a300 = float(m.group(2)), float(m.group(3)), float(m.group(4))
        return m.group(1), {"avg10": a10, "avg60": a60, "avg300": a300,
                            "status": classify(a10)}

    analysis = {}
    worst_res, worst_val = None, -1.0
    for res, lines in SIMULATED_PSI_DATA.items():
        analysis[res] = {}
        for line in lines:
            kind, data = parse_line(line)
            if kind is None:
                continue
            analysis[res][kind] = data
            if data["avg10"] > worst_val:
                worst_val = data["avg10"]
                worst_res = res

    analysis["worst_resource"] = worst_res
    analysis["worst_pressure"] = worst_val

    status_tag = {"GREEN": "[ OK ]", "WATCH": "[WATCH]",
                  "WARNING": "[WARN]", "DANGER": "[!!!!]"}
    print("  PSI Analysis:")
    print(f"  {'Resource':<10} {'Type':<6} {'avg10':>7} {'avg60':>7} "
          f"{'avg300':>7} {'Status':<8}")
    print(f"  {'-'*10} {'-'*6} {'-'*7} {'-'*7} {'-'*7} {'-'*8}")
    for res in ["cpu", "memory", "io"]:
        for kind in ["some", "full"]:
            if kind in analysis[res]:
                d = analysis[res][kind]
                print(f"  {res:<10} {kind:<6} {d['avg10']:>7.2f} "
                      f"{d['avg60']:>7.2f} {d['avg300']:>7.2f} "
                      f"{d['status']:<8} {status_tag[d['status']]}")
    print(f"\n  Worst: {worst_res} at {worst_val:.2f}% (some)")
    print("  PSI vs load avg: load 4.0 on 4 cores could be 100% utilized or")
    print("  100% I/O blocked. PSI tells you which -- actionable signal.")
    return analysis


def solution_4():
    """Crash investigation toolkit."""
    issues = []
    usage = resource.getrusage(resource.RUSAGE_SELF)
    is_mac = platform.system() == "Darwin"
    max_rss_kb = usage.ru_maxrss // 1024 if is_mac else usage.ru_maxrss

    rusage = {"max_rss_kb": max_rss_kb, "minor_faults": usage.ru_minflt,
              "major_faults": usage.ru_majflt,
              "voluntary_csw": usage.ru_nvcsw,
              "involuntary_csw": usage.ru_nivcsw,
              "user_cpu_sec": round(usage.ru_utime, 4),
              "system_cpu_sec": round(usage.ru_stime, 4)}

    fd_s, fd_h = resource.getrlimit(resource.RLIMIT_NOFILE)
    fd_cur = 0
    if os.path.isdir("/proc/self/fd"):
        try:
            fd_cur = len(os.listdir("/proc/self/fd"))
        except OSError:
            fd_cur = -1
    else:
        for n in range(min(fd_s, 4096)):
            try:
                os.fstat(n)
                fd_cur += 1
            except OSError:
                if n > fd_cur + 20:
                    break
    fd_pct = (fd_cur / fd_s * 100) if fd_s > 0 else 0.0
    fds = {"current": fd_cur, "soft_limit": fd_s,
           "hard_limit": fd_h, "usage_pct": round(fd_pct, 2)}

    core_s, core_h = resource.getrlimit(resource.RLIMIT_CORE)
    core = {"enabled": core_s != 0, "soft_limit": core_s, "hard_limit": core_h}

    # Memory allocation test
    pre_rss = (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
               if is_mac else resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    _alloc = [i for i in range(1_000_000)]
    post_rss = (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
                if is_mac else resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    del _alloc
    mem = {"pre_alloc_rss_kb": pre_rss, "post_alloc_rss_kb": post_rss,
           "delta_kb": post_rss - pre_rss}

    # Auto-detect issues
    if fd_pct > 80:
        issues.append(f"FD EXHAUSTION RISK: {fd_cur}/{fd_s} ({fd_pct:.1f}%)")
    if not core["enabled"]:
        issues.append("CORE DUMPS DISABLED: run 'ulimit -c unlimited'")
    if usage.ru_majflt > 100:
        issues.append(f"HIGH MAJOR PAGE FAULTS: {usage.ru_majflt} (swapping?)")
    if usage.ru_nivcsw > 1000:
        issues.append(f"HIGH INVOLUNTARY CSW: {usage.ru_nivcsw} (CPU contention)")

    report = {"resource_usage": rusage, "file_descriptors": fds,
              "core_dump": core, "memory_test": mem,
              "issues": issues, "issue_count": len(issues)}

    print("  Crash Investigation Report:")
    print(f"    RSS: {max_rss_kb:,} KB | Faults: {usage.ru_minflt:,} minor, "
          f"{usage.ru_majflt:,} major")
    print(f"    CSW: {usage.ru_nvcsw:,} vol, {usage.ru_nivcsw:,} invol | "
          f"CPU: {usage.ru_utime:.4f}s user, {usage.ru_stime:.4f}s sys")
    print(f"    FDs: {fd_cur}/{fd_s} ({fd_pct:.1f}%) | "
          f"Core dumps: {'ON' if core['enabled'] else 'OFF'}")
    print(f"    Mem test: {pre_rss:,} -> {post_rss:,} KB "
          f"(+{post_rss - pre_rss:,} KB for 1M ints)")
    print(f"\n  Issues ({len(issues)}):")
    for i, iss in enumerate(issues, 1):
        print(f"    {i}. {iss}")
    if not issues:
        print("    None detected.")
    print("\n  Production checklist: dmesg | grep -iE 'oom|segfault|lockup'")
    print("    /proc/<pid>/status, /proc/pressure/*, ulimit -c, bpftrace")
    return report


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- BONUS 09: CRASH ANALYSIS & DEBUGGING")
    print("=" * 60)

    print("\n--- Solution 1: Dmesg Crash Indicator Parser ---")
    solution_1()

    print("\n--- Solution 2: Process Resource Profiler ---")
    solution_2()

    print("\n--- Solution 3: PSI Pressure Analyzer ---")
    solution_3()

    print("\n--- Solution 4: Crash Investigation Toolkit ---")
    solution_4()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
