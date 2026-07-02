#!/usr/bin/env python3
"""
Capstone: Lightweight Process Tracer (eBPF-Inspired System Monitor)
===================================================================
A self-contained process monitoring tool inspired by eBPF tracing concepts.
Attaches to a running process (or spawns one) and gathers OS-level metrics,
rendering them on an ASCII dashboard before producing a final summary.

OS Concepts Demonstrated:
  /proc filesystem, context switches, scheduling (utime/stime),
  file descriptors, syscall profiling (strace), network I/O, RSS/VMS.

Linux  -> reads /proc directly (zero subprocess overhead).
macOS  -> falls back to ps/lsof/netstat (gracefully degraded).
Syscall tracking is Linux-only (strace).

Usage:
  python3 capstone_ebpf_tracer.py              # spawn child + monitor
  python3 capstone_ebpf_tracer.py <pid>         # monitor existing process
  python3 capstone_ebpf_tracer.py --duration 20 # custom duration

Stdlib only -- no external dependencies.
"""
import collections, os, platform, re, signal, subprocess, sys, threading, time

SAMPLE_INTERVAL = 1.0
DEFAULT_DURATION = 10
IS_LINUX = platform.system() == "Linux"
IS_MACOS = platform.system() == "Darwin"
SPARK = " ▁▂▃▄▅▆▇█"
BOLD, DIM, CYAN, RESET = "\033[1m", "\033[2m", "\033[36m", "\033[0m"
CLEAR, HLINE = "\033[2J\033[H", "─" * 62

Snap = collections.namedtuple("Snap", [
    "ts", "rss_kb", "vms_kb", "cpu_u", "cpu_s",
    "fds", "threads", "vol_cs", "invol_cs",
])

# ── /proc readers (Linux) ────────────────────────────────────────────────────
def _proc(pid, name):
    try:
        with open(f"/proc/{pid}/{name}") as f:
            return f.read()
    except (OSError, PermissionError):
        return None

def _linux_mem(pid):
    data = _proc(pid, "status")
    if not data:
        return 0, 0
    rss = vms = 0
    for ln in data.splitlines():
        if ln.startswith("VmRSS:"):
            rss = int(re.findall(r"\d+", ln)[0])
        elif ln.startswith("VmSize:"):
            vms = int(re.findall(r"\d+", ln)[0])
    return rss, vms

def _linux_cpu(pid):
    data = _proc(pid, "stat")
    if not data:
        return 0.0, 0.0
    parts = re.sub(r"\(.*?\)", "(c)", data).split()
    try:
        hz = os.sysconf("SC_CLK_TCK")
        return int(parts[13]) / hz, int(parts[14]) / hz
    except (IndexError, ValueError):
        return 0.0, 0.0

def _linux_fds(pid):
    try:
        return len(os.listdir(f"/proc/{pid}/fd"))
    except (OSError, PermissionError):
        return -1

def _linux_threads_cs(pid):
    data, t, v, iv = _proc(pid, "status"), 0, 0, 0
    if data:
        for ln in data.splitlines():
            if ln.startswith("Threads:"):
                t = int(re.findall(r"\d+", ln)[0])
            elif ln.startswith("voluntary_ctxt_switches:"):
                v = int(re.findall(r"\d+", ln)[0])
            elif ln.startswith("nonvoluntary_ctxt_switches:"):
                iv = int(re.findall(r"\d+", ln)[0])
    return t, v, iv

def _linux_sched(pid):
    data, info = _proc(pid, "sched"), {}
    if data:
        for ln in data.splitlines():
            m = re.match(r"^(\w[\w.]*)\s*:\s*(.+)$", ln)
            if m:
                info[m.group(1)] = m.group(2).strip()
    return info

def _linux_net(pid):
    data = _proc(pid, "net/dev")
    if not data:
        try:
            with open("/proc/net/dev") as f:
                data = f.read()
        except OSError:
            return 0, 0
    rx = tx = 0
    for ln in data.splitlines()[2:]:
        p = ln.split()
        if len(p) >= 10 and not p[0].startswith("lo"):
            rx += int(p[1]); tx += int(p[9])
    return rx, tx

# ── macOS fallbacks ──────────────────────────────────────────────────────────
def _cmd(args):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=5)
        return r.stdout if r.returncode == 0 else ""
    except Exception:
        return ""

def _mac_mem(pid):
    p = _cmd(["ps", "-o", "rss=,vsz=", "-p", str(pid)]).split()
    return (int(p[0]), int(p[1])) if len(p) >= 2 else (0, 0)

def _parse_time(s):
    parts = s.strip().split(":")
    try:
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
        return float(parts[0])
    except ValueError:
        return 0.0

def _mac_cpu(pid):
    tokens = _cmd(["ps", "-o", "utime=,stime=", "-p", str(pid)]).split()
    t = [_parse_time(tk) for tk in tokens]
    while len(t) < 2:
        t.append(0.0)
    return t[0], t[1]

def _mac_fds(pid):
    lines = [l for l in _cmd(["lsof", "-p", str(pid)]).splitlines() if l.strip()]
    return max(len(lines) - 1, 0)

def _mac_threads(pid):
    lines = [l for l in _cmd(["ps", "-M", "-p", str(pid)]).splitlines() if l.strip()]
    return max(len(lines) - 1, 1)

def _mac_net():
    rx = tx = 0
    for ln in _cmd(["netstat", "-ib"]).splitlines()[1:]:
        p = ln.split()
        if len(p) >= 10 and p[0] != "lo0":
            try:
                rx += int(p[6]); tx += int(p[9])
            except (ValueError, IndexError):
                pass
    return rx, tx

# ── Unified sampler ──────────────────────────────────────────────────────────
def sample(pid):
    ts = time.time()
    if IS_LINUX:
        rss, vms = _linux_mem(pid)
        ut, st = _linux_cpu(pid)
        fds = _linux_fds(pid)
        thr, v, iv = _linux_threads_cs(pid)
    elif IS_MACOS:
        rss, vms = _mac_mem(pid)
        ut, st = _mac_cpu(pid)
        fds = _mac_fds(pid)
        thr = _mac_threads(pid)
        v = iv = -1
    else:
        rss = vms = 0; ut = st = 0.0; fds = -1; thr = 1; v = iv = -1
    return Snap(ts, rss, vms, ut, st, fds, thr, v, iv)

# ── Syscall tracking (strace, Linux only) ────────────────────────────────────
def try_strace(pid, dur=3):
    if not IS_LINUX or not _cmd(["which", "strace"]).strip():
        return None
    try:
        p = subprocess.Popen(["strace", "-c", "-p", str(pid)],
                             stderr=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        time.sleep(dur)
        p.send_signal(signal.SIGINT)
        _, err = p.communicate(timeout=5)
        res = {}
        for ln in err.splitlines():
            parts = ln.split()
            if len(parts) >= 6 and parts[-1].isalpha():
                try:
                    res[parts[-1]] = int(parts[3])
                except ValueError:
                    pass
        return res or None
    except Exception:
        return None

# ── Display helpers ──────────────────────────────────────────────────────────
def sparkline(vals, w=30):
    if not vals:
        return ""
    lo, hi = min(vals), max(vals)
    sp = hi - lo if hi != lo else 1.0
    return "".join(SPARK[int((v - lo) / sp * (len(SPARK) - 1))] for v in vals[-w:])

def bar(val, mx, w=25):
    if mx <= 0:
        return "░" * w
    n = int(min(val / mx, 1.0) * w)
    return "█" * n + "░" * (w - n)

# ── Dashboard ────────────────────────────────────────────────────────────────
def render(pid, s, hist, elapsed, dur, sched, nrx, ntx):
    rss_h = [x.rss_kb for x in hist]
    cpu_h = [x.cpu_u + x.cpu_s for x in hist]
    cpu_pct = 0.0
    if len(hist) >= 2:
        dt = hist[-1].ts - hist[-2].ts
        dc = (hist[-1].cpu_u - hist[-2].cpu_u) + (hist[-1].cpu_s - hist[-2].cpu_s)
        if dt > 0:
            cpu_pct = dc / dt * 100
    peak = max(rss_h) if rss_h else 1
    fd_s = str(s.fds) if s.fds >= 0 else "n/a"
    L = [CLEAR,
         f"{BOLD}{CYAN}╔══════════════════════════════════════════════════════════════╗{RESET}",
         f"{BOLD}{CYAN}║   PROCESS TRACER -- PID {pid:<8} [{elapsed:.0f}s / {dur}s]              ║{RESET}",
         f"{BOLD}{CYAN}╚══════════════════════════════════════════════════════════════╝{RESET}",
         "",
         f"{BOLD}  MEMORY{RESET}",
         f"    RSS : {s.rss_kb:>8} KB   {bar(s.rss_kb, peak * 1.2)}",
         f"    VMS : {s.vms_kb:>8} KB",
         f"    RSS trend: {sparkline(rss_h)}",
         f"  {DIM}{HLINE}{RESET}",
         f"{BOLD}  CPU{RESET}",
         f"    User   : {s.cpu_u:>10.3f} s",
         f"    System : {s.cpu_s:>10.3f} s",
         f"    Usage  : {cpu_pct:>10.1f} %   {bar(cpu_pct, 100)}",
         f"    CPU trend: {sparkline(cpu_h)}",
         f"  {DIM}{HLINE}{RESET}",
         f"{BOLD}  RESOURCES{RESET}",
         f"    Open FDs : {fd_s:>6}      Threads : {s.threads:>6}",
         f"  {DIM}{HLINE}{RESET}"]
    if s.vol_cs >= 0:
        L += [f"{BOLD}  CONTEXT SWITCHES{RESET}",
              f"    Voluntary : {s.vol_cs:>10}    Involuntary : {s.invol_cs:>10}",
              f"  {DIM}{HLINE}{RESET}"]
    L += [f"{BOLD}  NETWORK I/O{RESET}",
          f"    RX : {nrx:>12} bytes    TX : {ntx:>12} bytes",
          f"  {DIM}{HLINE}{RESET}"]
    if sched:
        L.append(f"{BOLD}  SCHEDULER{RESET}")
        for k in ["nr_switches", "nr_voluntary_switches", "se.sum_exec_runtime"]:
            if k in sched:
                L.append(f"    {k:<34}: {sched[k]}")
        L.append(f"  {DIM}{HLINE}{RESET}")
    L.append(f"\n  {DIM}Sampling every {SAMPLE_INTERVAL}s | Ctrl-C to stop{RESET}")
    print("\n".join(L), flush=True)

# ── Summary report ───────────────────────────────────────────────────────────
def summary(hist, syscalls, pid, dur):
    if not hist:
        print("  No samples collected."); return
    rss = [s.rss_kb for s in hist]
    vms = [s.vms_kb for s in hist]
    fds = [s.fds for s in hist if s.fds >= 0]
    thr = [s.threads for s in hist]
    tu = hist[-1].cpu_u - hist[0].cpu_u
    ts = hist[-1].cpu_s - hist[0].cpu_s
    tc = tu + ts
    avg = lambda v: sum(v) / len(v) if v else 0
    sep = "─" * 58
    print(f"\n{BOLD}{CYAN}{'=' * 62}{RESET}")
    print(f"{BOLD}{CYAN}  SUMMARY -- PID {pid} ({dur}s window){RESET}")
    print(f"{BOLD}{CYAN}{'=' * 62}{RESET}\n")
    print(f"{BOLD}  {'Metric':<26} {'Min':>10} {'Avg':>10} {'Max':>10} {'Unit':<6}{RESET}")
    print(f"  {sep}")
    print(f"  {'RSS Memory':<26} {min(rss):>10} {avg(rss):>10.0f} {max(rss):>10} {'KB':<6}")
    print(f"  {'VMS Memory':<26} {min(vms):>10} {avg(vms):>10.0f} {max(vms):>10} {'KB':<6}")
    if fds:
        print(f"  {'File Descriptors':<26} {min(fds):>10} {avg(fds):>10.0f} {max(fds):>10} {'cnt':<6}")
    print(f"  {'Threads':<26} {min(thr):>10} {avg(thr):>10.0f} {max(thr):>10} {'cnt':<6}")
    print()
    print(f"{BOLD}  CPU Time Breakdown{RESET}")
    print(f"  {'─' * 40}")
    up = (tu / tc * 100) if tc else 0
    sp = (ts / tc * 100) if tc else 0
    print(f"    User mode   : {tu:>10.3f} s  ({up:>5.1f}%)")
    print(f"    Kernel mode : {ts:>10.3f} s  ({sp:>5.1f}%)")
    print(f"    Total       : {tc:>10.3f} s")
    print()
    if hist[-1].vol_cs >= 0 and hist[0].vol_cs >= 0:
        dv = hist[-1].vol_cs - hist[0].vol_cs
        di = hist[-1].invol_cs - hist[0].invol_cs
        print(f"{BOLD}  Context Switches (delta){RESET}")
        print(f"  {'─' * 40}")
        print(f"    Voluntary : {dv:>10}    Involuntary : {di:>10}    Total : {dv+di}")
        print()
    if syscalls:
        print(f"{BOLD}  Top Syscalls (strace -c){RESET}")
        print(f"  {'─' * 40}")
        for name, cnt in sorted(syscalls.items(), key=lambda x: x[1], reverse=True)[:5]:
            print(f"    {name:<24} {cnt:>10}")
        print()
    else:
        print(f"  {DIM}Syscall tracking: skipped (strace unavailable or non-Linux){RESET}\n")
    print(f"{BOLD}{CYAN}{'=' * 62}{RESET}")

# ── Process management ───────────────────────────────────────────────────────
def alive(pid):
    try:
        os.kill(pid, 0); return True
    except (OSError, ProcessLookupError):
        return False

def spawn_workload():
    """Spawn a Python child that does light I/O work for ~30s."""
    script = (
        "import time, os, sys\n"
        "for i in range(60):\n"
        "    try: os.listdir('/tmp')\n"
        "    except OSError: pass\n"
        "    _ = list(range(50000))\n"  # burn a little CPU
        "    time.sleep(0.5)\n"
    )
    return subprocess.Popen([sys.executable, "-c", script],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

# ── Main ─────────────────────────────────────────────────────────────────────
def main():
    dur, tpid, proc = DEFAULT_DURATION, None, None
    args, i = sys.argv[1:], 0
    while i < len(args):
        if args[i] == "--duration" and i + 1 < len(args):
            dur = int(args[i + 1]); i += 2
        elif args[i].isdigit():
            tpid = int(args[i]); i += 1
        else:
            i += 1
    if tpid is None:
        proc = spawn_workload(); tpid = proc.pid
        print(f"  Spawned workload (PID {tpid}), monitoring for {dur}s ..."); time.sleep(0.3)
    else:
        if not alive(tpid):
            print(f"  ERROR: PID {tpid} not running.", file=sys.stderr); sys.exit(1)
        print(f"  Attaching to PID {tpid}, monitoring for {dur}s ...")
    hist, stop = [], threading.Event()
    orig = signal.getsignal(signal.SIGINT)
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    sc_res = {}
    st_t = None
    if IS_LINUX:
        def _sw():
            r = try_strace(tpid, dur=min(dur, 5))
            if r: sc_res.update(r)
        st_t = threading.Thread(target=_sw, daemon=True); st_t.start()
    t0 = time.time()
    try:
        while not stop.is_set():
            el = time.time() - t0
            if el >= dur or not alive(tpid):
                break
            snap = sample(tpid); hist.append(snap)
            sched = _linux_sched(tpid) if IS_LINUX else {}
            nrx, ntx = (_linux_net(tpid) if IS_LINUX
                        else _mac_net() if IS_MACOS else (0, 0))
            render(tpid, snap, hist, el, dur, sched, nrx, ntx)
            stop.wait(SAMPLE_INTERVAL)
    except Exception as e:
        print(f"\n  Monitoring interrupted: {e}")
    finally:
        signal.signal(signal.SIGINT, orig)
    if st_t and st_t.is_alive():
        st_t.join(timeout=6)
    if proc:
        try:
            proc.terminate(); proc.wait(timeout=3)
        except Exception:
            pass
    summary(hist, sc_res, tpid, dur)

if __name__ == "__main__":
    main()
