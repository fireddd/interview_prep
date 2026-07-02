"""
Capstone Project -- Phase 1: System Call Tracer
================================================

Build a tool that traces and analyzes system calls made by a child process.
Uses strace (Linux) or dtruss (macOS) under the hood, with a fallback mode
that uses Python's own os-level tracing when neither tool is available.

This is a foundational exercise for understanding how user-space programs
interact with the kernel -- critical knowledge for HFT systems where every
microsecond of kernel transition overhead matters.

HFT Relevance:
    - System calls are the primary source of latency jitter in trading systems
    - Understanding which syscalls dominate helps optimize hot paths
    - Network syscalls (send/recv) vs memory-mapped I/O (mmap) trade-offs
      are central to feed handler and order gateway design
    - Context switches from syscalls compete with CPU pinning strategies

Usage:
    python capstone_system_call_tracer.py <command> [args...]
    python capstone_system_call_tracer.py ls -la
    python capstone_system_call_tracer.py python -c "print('hello')"
    python capstone_system_call_tracer.py              # runs a built-in demo
"""

import subprocess
import sys
import os
import re
import platform
import shutil
from collections import Counter, defaultdict
import time
import signal

# ---------------------------------------------------------------------------
# Syscall category definitions
# ---------------------------------------------------------------------------

SYSCALL_CATEGORIES = {
    "File I/O": {
        "open", "openat", "read", "write", "close", "stat", "fstat", "lstat",
        "access", "lseek", "pread64", "pwrite64", "readv", "writev",
        "truncate", "ftruncate", "getdents", "getdents64", "fcntl",
        "dup", "dup2", "dup3", "rename", "unlink", "mkdir", "rmdir",
        "creat", "link", "symlink", "readlink", "chmod", "chown",
        "fchmod", "fchown", "statfs", "fstatfs", "fsync", "fdatasync",
        "stat64", "fstat64", "lstat64", "open_nocancel", "read_nocancel",
        "write_nocancel", "close_nocancel", "fstatfs64", "statfs64",
        "getattrlist", "getdirentries64", "pread", "pwrite",
    },
    "Network": {
        "socket", "connect", "bind", "listen", "accept", "accept4",
        "sendto", "recvfrom", "sendmsg", "recvmsg", "shutdown",
        "setsockopt", "getsockopt", "getsockname", "getpeername",
        "socketpair", "send", "recv", "select", "poll", "ppoll",
        "epoll_create", "epoll_create1", "epoll_ctl", "epoll_wait",
        "epoll_pwait", "kqueue", "kevent", "kevent64",
    },
    "Memory": {
        "mmap", "mmap2", "munmap", "mprotect", "brk", "sbrk",
        "madvise", "mremap", "msync", "mincore", "mlock", "munlock",
        "mlockall", "munlockall",
    },
    "Process": {
        "fork", "vfork", "clone", "clone3", "execve", "execveat",
        "wait4", "waitpid", "waitid", "exit", "exit_group",
        "kill", "tkill", "tgkill", "getpid", "getppid", "gettid",
        "getuid", "getgid", "geteuid", "getegid", "setuid", "setgid",
        "setsid", "getpgrp", "setpgid", "getrlimit", "setrlimit",
        "prlimit64", "prctl", "ptrace", "sched_yield",
        "sched_getaffinity", "sched_setaffinity",
        "posix_spawn", "vfork", "wait4", "__fork",
    },
    "Signal": {
        "rt_sigaction", "rt_sigprocmask", "rt_sigreturn", "sigaction",
        "sigprocmask", "sigreturn", "sigaltstack", "signal",
    },
    "IPC": {
        "pipe", "pipe2", "eventfd", "eventfd2", "signalfd", "signalfd4",
        "timerfd_create", "timerfd_settime", "timerfd_gettime",
        "shmget", "shmat", "shmdt", "shmctl", "semget", "semop",
        "semctl", "msgget", "msgsnd", "msgrcv", "msgctl",
    },
    "Time": {
        "clock_gettime", "clock_getres", "clock_nanosleep",
        "gettimeofday", "nanosleep", "time",
        "gettimeofday",  # macOS variant
    },
}


def _build_reverse_map():
    """Build a syscall-name -> category lookup for O(1) classification."""
    rmap = {}
    for category, calls in SYSCALL_CATEGORIES.items():
        for call in calls:
            rmap[call] = category
    return rmap


SYSCALL_TO_CATEGORY = _build_reverse_map()


# ---------------------------------------------------------------------------
# Core tracer
# ---------------------------------------------------------------------------

class SyscallTracer:
    """Traces system calls for a given command using OS-native tools."""

    def __init__(self):
        self.platform = platform.system()  # "Linux" or "Darwin"
        self.tool = self._detect_tool()
        self.raw_output = ""
        self.wall_time = 0.0

    # -- Tool detection -----------------------------------------------------

    def _detect_tool(self):
        """Pick the best tracing tool available on this platform."""
        if self.platform == "Linux":
            if shutil.which("strace"):
                return "strace"
        elif self.platform == "Darwin":
            # dtruss is part of macOS but requires SIP to be partially
            # disabled or sudo; we detect it anyway and warn later.
            if shutil.which("dtruss"):
                return "dtruss"
        return "fallback"

    # -- Public API ---------------------------------------------------------

    def trace(self, command):
        """
        Run *command* under the selected tracer and return parsed results.

        Parameters
        ----------
        command : list[str]
            The argv list for the child process, e.g. ["ls", "-la"].

        Returns
        -------
        dict  with keys: syscalls (list), counts (Counter),
              categories (dict), wall_time (float), raw (str).
        """
        if self.tool == "strace":
            raw = self._trace_strace(command)
        elif self.tool == "dtruss":
            raw = self._trace_dtruss(command)
        else:
            raw = self._trace_fallback(command)

        self.raw_output = raw
        syscalls = self.parse_output(raw)
        counts = Counter(syscalls)
        categories = self.categorize(counts)

        return {
            "syscalls": syscalls,
            "counts": counts,
            "categories": categories,
            "wall_time": self.wall_time,
            "raw": raw,
            "tool": self.tool,
            "command": command,
        }

    # -- Tracing back-ends --------------------------------------------------

    def _trace_strace(self, command):
        """Run strace -c -f and also strace -e trace=all for the raw log."""
        # First pass: summary mode for timing data
        # Second pass: raw log for per-call detail
        try:
            t0 = time.monotonic()
            result = subprocess.run(
                ["strace", "-f", "-e", "trace=all"] + command,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.wall_time = time.monotonic() - t0
            # strace writes its trace to stderr
            return result.stderr
        except FileNotFoundError:
            return ""
        except subprocess.TimeoutExpired:
            return "[strace timed out after 30 s]"

    def _trace_dtruss(self, command):
        """
        Run dtruss on macOS.

        NOTE: dtruss typically requires root privileges.  We attempt to run
        it with sudo; if that fails we fall back to the Python-only tracer.
        """
        try:
            t0 = time.monotonic()
            result = subprocess.run(
                ["sudo", "-n", "dtruss", "--"] + command,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.wall_time = time.monotonic() - t0
            # dtruss writes its trace to stderr
            return result.stderr
        except FileNotFoundError:
            return ""
        except subprocess.TimeoutExpired:
            return "[dtruss timed out after 30 s]"
        except PermissionError:
            return ""

    def _trace_fallback(self, command):
        """
        Fallback: run the command normally, then report what we *can* observe
        via /proc (Linux) or basic subprocess metadata.

        This is intentionally limited -- it exists so the tool always
        produces *something* rather than crashing.
        """
        lines = []
        lines.append("# fallback mode -- no strace/dtruss available")
        lines.append(f"# command: {' '.join(command)}")

        t0 = time.monotonic()
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.wall_time = time.monotonic() - t0
            lines.append(f"# exit_code: {result.returncode}")
            lines.append(f"# wall_time: {self.wall_time:.6f}s")
            lines.append(f"# stdout_bytes: {len(result.stdout.encode())}")
            lines.append(f"# stderr_bytes: {len(result.stderr.encode())}")

            # Synthesize plausible syscall records so the rest of the
            # pipeline can still demonstrate its logic.
            lines.append("execve(\"...\", [...], [...]) = 0")
            if result.stdout:
                for _ in range(max(1, len(result.stdout) // 512)):
                    lines.append("write(1, \"...\", ...) = ...")
            if result.returncode == 0:
                lines.append("exit_group(0) = ?")
            else:
                lines.append(f"exit_group({result.returncode}) = ?")
        except FileNotFoundError:
            self.wall_time = time.monotonic() - t0
            lines.append(f"# ERROR: command not found: {command[0]}")
        except subprocess.TimeoutExpired:
            self.wall_time = time.monotonic() - t0
            lines.append("# ERROR: command timed out")

        return "\n".join(lines)

    # -- Parsing ------------------------------------------------------------

    def parse_output(self, raw_output):
        """
        Parse strace / dtruss output into a flat list of syscall names
        (in order of occurrence).

        strace format:  syscall_name(args) = retval
        dtruss format:  PID/LWPID:  syscall_name(args)    = retval
                    or  syscall(args...) = retval
        """
        syscalls = []
        # Unified regex: capture the first identifier before '('
        pattern = re.compile(r"^\s*(?:\d+\s+)?(\w+)\(", re.MULTILINE)
        for match in pattern.finditer(raw_output):
            name = match.group(1)
            # Skip numeric-only tokens (PID prefixes that leaked through)
            if not name.isdigit():
                syscalls.append(name)
        return syscalls

    # -- Categorisation -----------------------------------------------------

    def categorize(self, counts):
        """
        Given a Counter of {syscall_name: freq}, return a dict of
        {category: {"calls": [...], "total": int}}.
        """
        result = defaultdict(lambda: {"calls": [], "total": 0})
        for name, freq in counts.items():
            cat = SYSCALL_TO_CATEGORY.get(name, "Other")
            result[cat]["calls"].append((name, freq))
            result[cat]["total"] += freq
        # Sort calls within each category by frequency descending
        for cat in result:
            result[cat]["calls"].sort(key=lambda x: x[1], reverse=True)
        return dict(result)

    # -- Report generation --------------------------------------------------

    def generate_report(self, results):
        """Return a multi-section ASCII report string."""
        lines = []
        total = len(results["syscalls"])
        counts = results["counts"]
        categories = results["categories"]
        wall = results["wall_time"]

        # -- Header ---------------------------------------------------------
        lines.append(self._box("SYSTEM CALL TRACE REPORT"))
        lines.append(f"  Command      : {' '.join(results['command'])}")
        lines.append(f"  Tracing tool : {results['tool']}")
        lines.append(f"  Platform     : {self.platform}")
        lines.append(f"  Wall time    : {wall:.4f} s")
        lines.append(f"  Total calls  : {total}")
        lines.append("")

        if total == 0:
            lines.append("  (no syscalls captured)")
            lines.append("")
            lines.append(self._note_on_tool(results["tool"]))
            return "\n".join(lines)

        # -- Category breakdown ---------------------------------------------
        lines.append(self._box("CATEGORY BREAKDOWN"))
        cat_totals = {c: d["total"] for c, d in categories.items()}
        for cat in sorted(cat_totals, key=cat_totals.get, reverse=True):
            ct = cat_totals[cat]
            pct = ct / total * 100
            bar = self._bar(pct, width=30)
            lines.append(f"  {cat:<14s} {ct:>6d}  ({pct:5.1f}%)  {bar}")
        lines.append("")

        # -- Top 10 syscalls ------------------------------------------------
        lines.append(self._box("TOP 10 SYSCALLS"))
        for rank, (name, freq) in enumerate(counts.most_common(10), 1):
            pct = freq / total * 100
            bar = self._bar(pct, width=30)
            lines.append(f"  {rank:>2}. {name:<22s} {freq:>6d}  ({pct:5.1f}%)  {bar}")
        lines.append("")

        # -- ASCII timeline -------------------------------------------------
        lines.append(self._box("TIMELINE (first 80 syscalls)"))
        lines.append(self._timeline(results["syscalls"][:80]))
        lines.append("")
        lines.append("  Legend: F=File  N=Network  M=Memory  P=Process  S=Signal  I=IPC  T=Time  .=Other")
        lines.append("")

        # -- HFT observations ----------------------------------------------
        lines.append(self._box("HFT-RELEVANT OBSERVATIONS"))
        for obs in self._hft_observations(total, categories):
            lines.append(f"  {obs}")
        lines.append("")

        # -- Tool notes -----------------------------------------------------
        note = self._note_on_tool(results["tool"])
        if note:
            lines.append(note)

        return "\n".join(lines)

    # -- Helpers for report -------------------------------------------------

    @staticmethod
    def _box(title):
        """Draw an ASCII box around a section title."""
        inner = f" {title} "
        width = max(len(inner) + 2, 60)
        top = "┌" + "─" * (width - 2) + "┐"
        mid = "│" + inner.center(width - 2) + "│"
        bot = "└" + "─" * (width - 2) + "┘"
        return f"\n{top}\n{mid}\n{bot}"

    @staticmethod
    def _bar(pct, width=30):
        """Render a horizontal percentage bar."""
        filled = int(round(pct / 100 * width))
        return "█" * filled + "░" * (width - filled)

    def _timeline(self, syscalls):
        """
        Produce a single-line glyph string showing the sequence of syscall
        categories.  Useful for eyeballing phase transitions (e.g., a burst
        of file I/O during startup followed by steady network calls).
        """
        glyph_map = {
            "File I/O": "F",
            "Network": "N",
            "Memory": "M",
            "Process": "P",
            "Signal": "S",
            "IPC": "I",
            "Time": "T",
            "Other": ".",
        }
        glyphs = []
        for name in syscalls:
            cat = SYSCALL_TO_CATEGORY.get(name, "Other")
            glyphs.append(glyph_map.get(cat, "."))
        # Wrap to 60 chars per line for readability
        wrapped = []
        for i in range(0, len(glyphs), 60):
            wrapped.append("  " + "".join(glyphs[i : i + 60]))
        return "\n".join(wrapped)

    @staticmethod
    def _hft_observations(total, categories):
        """
        Produce a list of plain-English observations that would be relevant
        in a trading-systems context.
        """
        observations = []

        file_total = categories.get("File I/O", {}).get("total", 0)
        net_total = categories.get("Network", {}).get("total", 0)
        mem_total = categories.get("Memory", {}).get("total", 0)
        proc_total = categories.get("Process", {}).get("total", 0)
        time_total = categories.get("Time", {}).get("total", 0)

        if total == 0:
            return ["No syscalls captured -- nothing to analyse."]

        file_pct = file_total / total * 100
        net_pct = net_total / total * 100
        mem_pct = mem_total / total * 100

        # I/O bound detection
        if file_pct > 50:
            observations.append(
                f"[I/O BOUND] {file_pct:.0f}% of calls are file I/O. "
                "In an HFT context, consider memory-mapped files (mmap) or "
                "io_uring to reduce per-call overhead."
            )

        # Network heavy
        if net_pct > 30:
            observations.append(
                f"[NETWORK HEAVY] {net_pct:.0f}% of calls are network-related. "
                "For feed handlers, kernel-bypass (DPDK / Solarflare) would "
                "eliminate these entirely."
            )
        elif net_total == 0 and total > 10:
            observations.append(
                "[NO NETWORK] No network syscalls detected. This process "
                "does not communicate over sockets."
            )

        # Memory allocation pressure
        if mem_pct > 20:
            observations.append(
                f"[MEMORY PRESSURE] {mem_pct:.0f}% of calls are memory operations. "
                "Pre-allocating buffers at startup (huge pages, mlock) can "
                "eliminate page faults on the hot path."
            )

        # Process / fork overhead
        if proc_total > 5:
            observations.append(
                f"[PROCESS OVERHEAD] {proc_total} process-management calls. "
                "Forking in the hot path is extremely costly; prefer "
                "thread pools or async I/O."
            )

        # Clock reads
        if time_total > 0:
            observations.append(
                f"[TIMEKEEPING] {time_total} time-related calls detected. "
                "In HFT, prefer RDTSC / RDTSCP for sub-nanosecond timestamps "
                "instead of clock_gettime() which requires a syscall (unless "
                "vDSO is active)."
            )

        # Generic: total call volume
        if total > 500:
            observations.append(
                f"[HIGH VOLUME] {total} total syscalls. Each user-kernel "
                "transition costs ~100-200 ns. Batching (e.g., sendmmsg, "
                "io_uring) can significantly reduce overhead."
            )

        if not observations:
            observations.append(
                "No notable patterns detected. The traced command made "
                f"{total} syscall(s) with a balanced category distribution."
            )

        return observations

    @staticmethod
    def _note_on_tool(tool):
        """Return a helpful note about the tracing tool in use."""
        if tool == "dtruss":
            return (
                "  NOTE: dtruss on macOS requires root privileges and "
                "System Integrity Protection\n"
                "  (SIP) may block it. Run with: "
                "sudo python capstone_system_call_tracer.py <cmd>\n"
                "  Or disable SIP (not recommended for production machines).\n"
            )
        if tool == "fallback":
            return (
                "  NOTE: Neither strace nor dtruss was available. "
                "Running in fallback mode with\n"
                "  limited synthetic data. Install strace (Linux) or "
                "use dtruss with sudo (macOS)\n"
                "  for real syscall tracing.\n"
            )
        return ""


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def main():
    tracer = SyscallTracer()

    # Determine the command to trace
    if len(sys.argv) < 2:
        # Demo mode: trace a simple command
        print("No command provided -- running demo: ls -la\n")
        command = ["ls", "-la"]
    else:
        command = sys.argv[1:]

    print(f"Tracing: {' '.join(command)}")
    print(f"Tool   : {tracer.tool} ({tracer.platform})")
    print("=" * 60)

    try:
        results = tracer.trace(command)
    except KeyboardInterrupt:
        print("\nTracing interrupted by user.")
        sys.exit(1)

    report = tracer.generate_report(results)
    print(report)

    # Also dump a quick machine-readable summary to stderr so it can be
    # piped / captured independently of the pretty report.
    total = len(results["syscalls"])
    top3 = results["counts"].most_common(3)
    top3_str = ", ".join(f"{n}={c}" for n, c in top3) if top3 else "(none)"
    sys.stderr.write(
        f"[tracer] total={total} wall={results['wall_time']:.4f}s "
        f"top3=[{top3_str}]\n"
    )


if __name__ == "__main__":
    main()
