#!/usr/bin/env python3
"""
Day 8: OS Abstractions — Everything Is a File, /proc, /sys, Namespaces
======================================================================

Topics Covered:
  - The Unix "everything is a file" philosophy
  - Virtual Filesystem (VFS) layer as the universal abstraction
  - /proc filesystem: process and kernel info as files
  - /sys filesystem: hardware topology exposed as a file tree
  - File descriptors as universal handles
  - Linux namespaces: isolation primitives behind containers
  - HFT angle: /proc and /sys as your tuning and monitoring interface

Prerequisites: Days 1-7 (processes, threads, syscalls, interrupts, boot)

=============================================================================
SECTION 1: "EVERYTHING IS A FILE" — THE UNIX GRAND UNIFICATION
=============================================================================

Unix presents every I/O resource — disks, terminals, pipes, sockets, kernel
data structures — through the same interface: open, read, write, close.

  Advantages: composability (grep works on pipes AND files), one permission
  model, kernel state readable with cat. In modern Linux this extends to
  "everything is a file DESCRIPTOR" — sockets, epoll, timerfd, eventfd,
  io_uring rings are all fds pollable with epoll/select.

  ┌──────────────────────────────────────────────────────────┐
  │               User Application                          │
  │  fd=3 (file)  fd=4 (socket)  fd=5 (pipe)  fd=6 (epoll)  │
  └────┬──────────────┬──────────────┬─────────────┬────────┘
  ╔════╧══════════════╧══════════════╧═════════════╧════════╗
  ║               SYSTEM CALL BOUNDARY                      ║
  ╚════╤══════════════╤══════════════╤═════════════╤════════╝
  ┌────▼──────────────▼──────────────▼─────────────▼────────┐
  │           VFS (Virtual File System) Layer                │
  │  Routes every read/write to the correct handler via      │
  │  struct file_operations { .open, .read, .write, .poll }  │
  └──┬──────┬──────┬───────┬──────┬─────────────────────────┘
  ┌──▼──┐┌──▼──┐┌──▼──┐┌───▼──┐┌──▼───┐
  │ext4 ││proc ││sysfs││sockfs││pipefs│
  │disk ││stats││HW   ││TCP/  ││IPC   │
  │     ││     ││tree ││UDP   ││      │
  └─────┘└─────┘└─────┘└──────┘└──────┘

=============================================================================
SECTION 2: /proc — THE KERNEL'S WINDOW TO USERSPACE
=============================================================================

/proc is a pseudo-filesystem (RAM only, no disk I/O) that exposes kernel
and process data as readable/writable files.

  /proc/
  ├── <pid>/
  │   ├── cmdline, status, stat    ← Process info
  │   ├── maps                     ← Memory mappings (ASLR visible here)
  │   ├── fd/                      ← Open file descriptors (symlinks)
  │   ├── limits                   ← Resource limits (ulimit)
  │   ├── sched, numa_maps         ← Scheduling & NUMA stats
  │   └── net/tcp, net/udp         ← Network connections
  ├── cpuinfo, meminfo, stat       ← System-wide info
  ├── interrupts, softirqs         ← IRQ counts per CPU
  ├── loadavg, vmstat              ← Load & VM stats
  └── sys/                         ← Writable kernel tunables
      ├── net/core/busy_poll       ← Busy-polling timeout (HFT!)
      ├── net/core/rmem_max        ← Max receive buffer
      ├── net/ipv4/tcp_tw_reuse    ← Reuse TIME_WAIT sockets
      └── vm/nr_hugepages          ← Huge pages count

  macOS: No /proc. Uses sysctl(3), system_profiler, /dev/fd/ instead.

=============================================================================
SECTION 3: /sys — HARDWARE TOPOLOGY AS A FILE TREE
=============================================================================

/sys (sysfs) exposes the kernel's device model as a directory tree.

  /sys/devices/system/cpu/cpu0/
  ├── cpufreq/scaling_governor     ← "performance" for HFT
  ├── topology/core_id             ← Physical core mapping
  └── cache/index0..3/size         ← L1d, L1i, L2, L3 sizes

  /sys/class/net/eth0/
  ├── speed, mtu, address          ← NIC config
  └── statistics/rx_dropped        ← Drop counter (monitor this!)

  macOS: Uses ioreg and system_profiler instead of /sys.

=============================================================================
SECTION 4: FILE DESCRIPTOR TABLE
=============================================================================

  Process (userspace)              Kernel
  ┌──────────────────┐    ┌─────────────────────────────┐
  │ FD Table (array) │    │ Open File Table (system-wide)│
  │  0 ──────────────────►│ stdin  /dev/pts/0  O_RDONLY  │
  │  1 ──────────────────►│ stdout /dev/pts/0  O_WRONLY  │
  │  2 ──────────────────►│ stderr /dev/pts/0  O_WRONLY  │
  │  3 ──────────────────►│ /etc/hosts offset=42 O_RDONLY│
  │  4 ──────────────────►│ TCP 10.0.0.1:8080 ESTABLISHED│
  └──────────────────┘    └─────────────────────────────┘

  - New fds get the lowest available integer
  - fork() duplicates the fd table (child shares file offsets!)
  - Limits matter: ulimit -n (default often 1024, set to 1M+ for HFT)

=============================================================================
SECTION 5: LINUX NAMESPACES — ISOLATION WITHOUT VMs
=============================================================================

  ┌──────────────────────────────────────────────────────┐
  │                  HOST KERNEL                         │
  │  ┌─────────────────────┐ ┌────────────────────────┐  │
  │  │ Container A         │ │ Container B            │  │
  │  │ PID NS: PID 1=nginx │ │ PID NS: PID 1=redis   │  │
  │  │ NET NS: 172.17.0.2  │ │ NET NS: 172.17.0.3    │  │
  │  │ MNT NS: overlay_A   │ │ MNT NS: overlay_B     │  │
  │  └─────────────────────┘ └────────────────────────┘  │
  └──────────────────────────────────────────────────────┘

  Types: PID, NET, MNT, UTS, IPC, USER, CGROUP, TIME
  HFT: Network namespaces add ~1-2us (veth pair). Trade engines run
  bare metal. Containers only for support infrastructure.

=============================================================================
INTERVIEW Q&A
=============================================================================

Q1: "Explain 'everything is a file'. Advantages and limitations?"
A1: All I/O resources use open/read/write/close. Advantages: composability,
    uniform permissions, introspection via cat. Limitations: ioctl() is a
    catch-all for ops that don't fit read/write; /proc reads aren't atomic
    (values can change mid-read); text formatting in /proc adds overhead
    vs direct syscalls. HFT: bypass file abstraction in hot paths (mmap,
    DPDK), but use /proc+/sys for monitoring and tuning.

Q2: "What happens when you read /proc/meminfo?"
A2: VFS routes read() to procfs handler -> calls meminfo_proc_show() ->
    reads live kernel data structures (zone info, page counters) ->
    formats as text -> copies to userspace. No disk I/O. Data generated
    on-the-fly each read. Takes microseconds (acquires kernel locks).
    Don't read /proc in HFT hot loops; use a monitoring thread.

Q3: "What happens when a process runs out of file descriptors?"
A3: open/accept/socket/pipe return -1, errno=EMFILE (per-process limit)
    or ENFILE (system-wide). Existing fds still work. Default 1024 is too
    low for servers. HFT market data needs 10K-100K+ connections.
    Debug: count /proc/<pid>/fd/ entries, check /proc/<pid>/limits,
    lsof -p <pid> | wc -l. Watch for fd leaks (count growing over time).

Q4: "How do namespaces differ from VMs? Performance implications?"
A4: VMs virtualize hardware (own kernel, hypervisor). Namespaces isolate
    kernel resources (shared kernel, isolated views). NS startup: ms vs
    seconds. NS syscall cost: zero vs vmexit. But network NS adds 1-2us
    (veth pair + bridge), iptables adds 5-10us. HFT: bare metal only
    for trading. Containers for auxiliary services (risk, monitoring).

=============================================================================
"""

import os
import sys
import subprocess
import socket
import resource
import stat
import platform


# ──────────────────────────────────────────────────────────────────────────
# DEMO 1: Read System Info (/proc or macOS sysctl)
# ──────────────────────────────────────────────────────────────────────────

def demo_system_info():
    """Read CPU, memory, and load info — /proc on Linux, sysctl on macOS."""
    print("=" * 70)
    print("DEMO 1: System Information (/proc or sysctl)")
    print("=" * 70)

    is_linux = sys.platform.startswith("linux")

    # --- CPU Information ---
    print("\n--- CPU Information ---")
    if is_linux:
        try:
            with open("/proc/cpuinfo", "r") as f:
                lines = f.readlines()
            model = next((l.split(":")[1].strip() for l in lines
                          if "model name" in l), "Unknown")
            cores = sum(1 for l in lines if l.startswith("processor"))
            cache = next((l.split(":")[1].strip() for l in lines
                          if "cache size" in l), None)
            print(f"  Model : {model}")
            print(f"  Cores : {cores}")
            if cache:
                print(f"  Cache : {cache}")
        except FileNotFoundError:
            print("  /proc/cpuinfo not available")
    else:
        for key, label, fmt in [
            ("machdep.cpu.brand_string", "CPU Model", None),
            ("hw.physicalcpu", "Physical Cores", None),
            ("hw.logicalcpu", "Logical Cores", None),
            ("hw.l1dcachesize", "L1 Data Cache", "kb"),
            ("hw.l2cachesize", "L2 Cache", "kb"),
        ]:
            val = _sysctl(key)
            if val is None:
                continue
            if fmt == "kb":
                try:
                    val = f"{int(val) // 1024} KB"
                except ValueError:
                    pass
            print(f"  {label:20s}: {val}")

    # --- Memory ---
    print("\n--- Memory Information ---")
    if is_linux:
        try:
            with open("/proc/meminfo", "r") as f:
                for line in f:
                    if any(line.startswith(k) for k in
                           ["MemTotal", "MemFree", "MemAvailable", "SwapTotal"]):
                        print(f"  {line.strip()}")
        except FileNotFoundError:
            print("  /proc/meminfo not available")
    else:
        val = _sysctl("hw.memsize")
        if val:
            gb = int(val) // (1024**3)
            print(f"  Total Memory: {gb} GB ({int(val) // (1024**2)} MB)")
        try:
            result = subprocess.run(["vm_stat"], capture_output=True,
                                    text=True, timeout=5)
            for line in result.stdout.strip().split("\n")[:6]:
                print(f"  {line}")
        except (subprocess.TimeoutExpired, FileNotFoundError):
            pass

    # --- Load ---
    print("\n--- System Load ---")
    load = os.getloadavg()
    cpus = os.cpu_count()
    print(f"  Load (1/5/15 min): {load[0]:.2f} / {load[1]:.2f} / {load[2]:.2f}")
    print(f"  CPUs: {cpus}  (load > {cpus} = overloaded)")

    if is_linux:
        try:
            with open("/proc/stat", "r") as f:
                parts = f.readline().split()
            labels = ["user", "nice", "system", "idle", "iowait",
                      "irq", "softirq", "steal"]
            total = sum(int(p) for p in parts[1:9])
            print("  /proc/stat CPU breakdown:")
            for i, label in enumerate(labels):
                pct = (int(parts[i + 1]) / total) * 100 if total else 0
                print(f"    {label:10s}: {pct:5.1f}%")
        except (FileNotFoundError, IndexError):
            pass

    print("\n  [KEY] On Linux this is just 'cat /proc/cpuinfo'. No special API.")


def _sysctl(key):
    """Helper: read a sysctl value, return None on failure."""
    try:
        r = subprocess.run(["sysctl", "-n", key], capture_output=True,
                           text=True, timeout=5)
        val = r.stdout.strip()
        return val if val else None
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return None


# ──────────────────────────────────────────────────────────────────────────
# DEMO 2: Hardware Topology (/sys or macOS sysctl/ifconfig)
# ──────────────────────────────────────────────────────────────────────────

def demo_hardware_topology():
    """/sys/devices/system/cpu/ on Linux, sysctl on macOS."""
    print("\n" + "=" * 70)
    print("DEMO 2: Hardware Topology (/sys equivalents)")
    print("=" * 70)

    is_linux = sys.platform.startswith("linux")

    if is_linux:
        print("\n--- CPU Topology from /sys ---")
        cpu_base = "/sys/devices/system/cpu"
        try:
            cpus = sorted([d for d in os.listdir(cpu_base)
                           if d.startswith("cpu") and d[3:].isdigit()])
            print(f"  CPUs: {len(cpus)}")
            for cpu in cpus[:4]:
                topo = os.path.join(cpu_base, cpu, "topology")
                core = _read_file(os.path.join(topo, "core_id"), "?")
                pkg = _read_file(os.path.join(topo, "physical_package_id"), "?")
                print(f"  {cpu}: core={core}, package={pkg}")
                cache_dir = os.path.join(cpu_base, cpu, "cache")
                if os.path.isdir(cache_dir):
                    for idx in sorted(os.listdir(cache_dir)):
                        idx_dir = os.path.join(cache_dir, idx)
                        if not os.path.isdir(idx_dir):
                            continue
                        lvl = _read_file(os.path.join(idx_dir, "level"), "?")
                        ctype = _read_file(os.path.join(idx_dir, "type"), "?")
                        sz = _read_file(os.path.join(idx_dir, "size"), "?")
                        print(f"    L{lvl} {ctype:12s}: {sz}")
        except FileNotFoundError:
            print("  /sys/devices/system/cpu not available")

        print("\n--- Network from /sys/class/net ---")
        try:
            for iface in sorted(os.listdir("/sys/class/net")):
                d = f"/sys/class/net/{iface}"
                mtu = _read_file(f"{d}/mtu", "?")
                try:
                    speed = _read_file(f"{d}/speed", "N/A") + " Mbps"
                except OSError:
                    speed = "N/A"
                print(f"  {iface:12s} MTU={mtu:6s} Speed={speed}")
        except FileNotFoundError:
            pass
    else:
        print("\n--- CPU Topology via sysctl ---")
        for key, label, fmt in [
            ("hw.physicalcpu", "Physical CPUs", None),
            ("hw.logicalcpu", "Logical CPUs", None),
            ("hw.cachelinesize", "Cache Line Size", "bytes"),
            ("hw.l1dcachesize", "L1 Data Cache", "kb"),
            ("hw.l2cachesize", "L2 Cache", "kb"),
            ("hw.l3cachesize", "L3 Cache", "kb"),
            ("hw.pagesize", "Page Size", "bytes"),
        ]:
            val = _sysctl(key)
            if val is None:
                continue
            try:
                num = int(val)
                if fmt == "kb" and num > 1024:
                    val = f"{num:,} bytes ({num // 1024} KB)"
                elif fmt == "bytes":
                    val = f"{num} bytes"
            except ValueError:
                pass
            print(f"  {label:20s}: {val}")

        print("\n--- Network Interfaces ---")
        try:
            result = subprocess.run(["ifconfig", "-l"], capture_output=True,
                                    text=True, timeout=5)
            for iface in result.stdout.strip().split()[:6]:
                r2 = subprocess.run(["ifconfig", iface], capture_output=True,
                                    text=True, timeout=5)
                mtu = "?"
                for line in r2.stdout.split("\n"):
                    if "mtu" in line.lower():
                        parts = line.split("mtu")
                        if len(parts) > 1:
                            mtu = parts[1].strip().split()[0]
                        break
                print(f"  {iface:12s} MTU={mtu}")
        except (subprocess.TimeoutExpired, FileNotFoundError):
            pass

    print("\n  [HFT] Cache topology dictates data structure design. L1d=32KB,")
    print("  cache line=64B => 512 lines. Your order book must fit in L1.")


def _read_file(path, default=""):
    """Helper: read a single-line file."""
    try:
        with open(path) as f:
            return f.read().strip()
    except (FileNotFoundError, PermissionError, OSError):
        return default


# ──────────────────────────────────────────────────────────────────────────
# DEMO 3: File Descriptor Exploration
# ──────────────────────────────────────────────────────────────────────────

def demo_file_descriptors():
    """Explore the fd table: current fds, limits, allocation behavior."""
    print("\n" + "=" * 70)
    print("DEMO 3: File Descriptor Exploration")
    print("=" * 70)

    pid = os.getpid()
    is_linux = sys.platform.startswith("linux")

    # --- Limits ---
    print("\n--- FD Limits ---")
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    print(f"  PID={pid}  Soft={soft:,}  Hard={hard:,}")
    if is_linux:
        print(f"  System max: {_read_file('/proc/sys/fs/file-max', '?')}")

    # --- Current FDs ---
    print("\n--- Open File Descriptors ---")
    if is_linux:
        fd_dir = f"/proc/{pid}/fd"
        try:
            fds = sorted(os.listdir(fd_dir), key=int)
            print(f"  Count: {len(fds)}")
            for fd_name in fds[:8]:
                try:
                    target = os.readlink(f"{fd_dir}/{fd_name}")
                    print(f"  fd {fd_name:3s} -> {target}")
                except OSError:
                    print(f"  fd {fd_name:3s} -> (unreadable)")
        except FileNotFoundError:
            pass
    else:
        try:
            fds = sorted([f for f in os.listdir("/dev/fd") if f.isdigit()],
                         key=int)
            print(f"  Count: {len(fds)} (via /dev/fd/)")
            for fd_name in fds[:8]:
                fd_num = int(fd_name)
                try:
                    s = os.fstat(fd_num)
                    kind = ("regular" if stat.S_ISREG(s.st_mode) else
                            "directory" if stat.S_ISDIR(s.st_mode) else
                            "char dev" if stat.S_ISCHR(s.st_mode) else
                            "pipe" if stat.S_ISFIFO(s.st_mode) else
                            "socket" if stat.S_ISSOCK(s.st_mode) else
                            f"mode=0x{s.st_mode:x}")
                    print(f"  fd {fd_num:3d} -> {kind}")
                except OSError:
                    print(f"  fd {fd_num:3d} -> (bad fd)")
        except FileNotFoundError:
            pass

    # --- Allocation behavior ---
    print("\n--- FD Allocation: Lowest Available Integer ---")
    opened = []
    for i in range(5):
        fd = os.open(os.devnull, os.O_RDONLY)
        opened.append(fd)
        print(f"  Open #{i+1}: fd={fd}")

    os.close(opened[1])
    print(f"  Closed fd={opened[1]}")
    reused = os.open(os.devnull, os.O_RDONLY)
    print(f"  New open: fd={reused} (reused lowest available!)")

    for fd in opened:
        if fd != opened[1]:
            os.close(fd)
    os.close(reused)

    print("\n  [HFT] Monitor fd count. Slow leak -> EMFILE -> dropped feeds.")


# ──────────────────────────────────────────────────────────────────────────
# DEMO 4: Everything Is a File — Pipes, Sockets, Devices
# ──────────────────────────────────────────────────────────────────────────

def demo_everything_is_a_file():
    """Same read/write/close interface for pipes, sockets, and devices."""
    print("\n" + "=" * 70)
    print("DEMO 4: Everything Is a File — Pipes, Sockets, Devices")
    print("=" * 70)

    # --- Pipes ---
    print("\n--- Pipes ---")
    r_fd, w_fd = os.pipe()
    print(f"  pipe() returned read_fd={r_fd}, write_fd={w_fd}")
    print(f"  Is FIFO? read={stat.S_ISFIFO(os.fstat(r_fd).st_mode)}, "
          f"write={stat.S_ISFIFO(os.fstat(w_fd).st_mode)}")
    msg = b"Hello from pipe!"
    os.write(w_fd, msg)
    print(f"  Wrote {len(msg)}B via os.write(), read back: "
          f"'{os.read(r_fd, 1024).decode()}'")
    os.close(r_fd)
    os.close(w_fd)

    # --- Sockets ---
    print("\n--- Sockets ---")
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    port = srv.getsockname()[1]
    srv.listen(1)
    print(f"  Server fd={srv.fileno()}, port={port}")
    print(f"  Is socket? {stat.S_ISSOCK(os.fstat(srv.fileno()).st_mode)}")

    cli = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    cli.connect(("127.0.0.1", port))
    conn, _ = srv.accept()

    # Use raw os.write/os.read on socket fds — same interface as files!
    os.write(cli.fileno(), b"Data via os.write on socket fd")
    data = os.read(conn.fileno(), 1024)
    print(f"  os.read() on socket fd: '{data.decode()}'")
    conn.close()
    cli.close()
    srv.close()

    # --- Devices ---
    print("\n--- Device Files ---")
    for path, desc in [("/dev/null", "black hole"),
                       ("/dev/zero", "infinite zeros"),
                       ("/dev/urandom", "random bytes")]:
        try:
            s = os.stat(path)
            maj, minor = os.major(s.st_rdev), os.minor(s.st_rdev)
            print(f"  {path:15s} char dev major={maj} minor={minor} ({desc})")
        except (FileNotFoundError, PermissionError):
            pass

    with open("/dev/urandom", "rb") as f:
        print(f"  16 random bytes: {f.read(16).hex()}")
    print("  Same open/read/close as regular files!")


# ──────────────────────────────────────────────────────────────────────────
# DEMO 5: Namespace Concepts
# ──────────────────────────────────────────────────────────────────────────

def demo_namespaces():
    """Namespace isolation concepts. Actual namespace creation requires root."""
    print("\n" + "=" * 70)
    print("DEMO 5: Namespace Concepts — Isolation Primitives")
    print("=" * 70)

    pid = os.getpid()
    is_linux = sys.platform.startswith("linux")

    # --- PID namespace ---
    print(f"\n--- PID Namespace ---")
    print(f"  Our PID: {pid}, Parent PID: {os.getppid()}")

    if is_linux:
        try:
            ns_dir = f"/proc/{pid}/ns"
            print(f"  Namespace memberships:")
            for ns in sorted(os.listdir(ns_dir)):
                try:
                    target = os.readlink(os.path.join(ns_dir, ns))
                    print(f"    {ns:15s} -> {target}")
                except OSError:
                    pass
        except (FileNotFoundError, PermissionError):
            pass
    else:
        print("  [macOS] No Linux-style namespaces. Uses Sandbox, SIP instead.")

    # --- Conceptual diagram ---
    print(f"\n--- PID Namespace Isolation (conceptual) ---")
    print(f"  ┌──────────────────────────────────────────┐")
    print(f"  │ Host: PID 1=init, PID {pid}=this script   │")
    print(f"  │  ┌────────────────────────────────┐      │")
    print(f"  │  │ Container PID NS               │      │")
    print(f"  │  │ PID 1=container init            │      │")
    print(f"  │  │ (cannot see host PIDs)           │      │")
    print(f"  │  └────────────────────────────────┘      │")
    print(f"  │ Host sees container PID 1 as PID 54321   │")
    print(f"  └──────────────────────────────────────────┘")

    # --- Network ---
    print(f"\n--- Network Namespace Concepts ---")
    hostname = socket.gethostname()
    print(f"  Hostname: {hostname}")
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    print(f"  Bound to 127.0.0.1:{sock.getsockname()[1]} (host loopback)")
    sock.close()
    print("  Each network NS gets: own lo, veth pair, routing, iptables")

    # --- Mount namespace ---
    print(f"\n--- Mount Namespace Concepts ---")
    try:
        if is_linux:
            with open("/proc/mounts") as f:
                for line in f:
                    mp = line.split()[1]
                    if mp in ("/", "/proc", "/sys", "/dev"):
                        print(f"  {line.strip()[:70]}")
        else:
            r = subprocess.run(["mount"], capture_output=True, text=True,
                               timeout=5)
            for line in r.stdout.strip().split("\n")[:4]:
                print(f"  {line[:70]}")
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    print("  In MNT NS: container sees only its overlay, not host mounts")

    # --- Performance table ---
    print(f"\n--- Namespace Overhead for HFT ---")
    print(f"  PID/MNT namespace  : negligible (~ns)")
    print(f"  Network namespace  : +1-2 us (veth pair)")
    print(f"  + iptables rules   : +5-10 us")
    print(f"  Overlay filesystem : variable (copy-on-write)")
    print(f"  cgroup throttling  : unpredictable stalls")
    print(f"\n  Verdict: bare metal for trading, containers for everything else.")


# ──────────────────────────────────────────────────────────────────────────
# MAIN
# ──────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("+" + "-" * 68 + "+")
    print("|" + " Day 8: OS Abstractions ".center(68) + "|")
    print("|" + " Everything Is a File | /proc | /sys | Namespaces ".center(68) + "|")
    print("+" + "-" * 68 + "+")
    print(f"Platform: {platform.platform()}")
    print(f"Python:   {sys.version.split()[0]}")
    print(f"PID:      {os.getpid()}")

    demos = [
        ("1", demo_system_info),
        ("2", demo_hardware_topology),
        ("3", demo_file_descriptors),
        ("4", demo_everything_is_a_file),
        ("5", demo_namespaces),
    ]

    for num, func in demos:
        try:
            func()
        except Exception as e:
            print(f"\n  [ERROR in Demo {num}]: {e}")
            import traceback
            traceback.print_exc()

    print("\n" + "=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
  1. EVERYTHING IS A FILE (DESCRIPTOR)
     open/read/write/close is the universal Unix API. Pipes, sockets,
     devices, kernel data — all the same interface. This composability
     is why Unix won.

  2. /proc IS YOUR DASHBOARD
     Process stats, kernel tunables, network state as text files.
     HFT essentials: /proc/sys/net/core/busy_poll, /proc/interrupts,
     /proc/<pid>/sched.

  3. /sys IS YOUR HARDWARE MAP
     CPU topology, cache sizes, NIC stats. Design data structures
     around cache sizes you READ from /sys. Monitor NIC drop counters.

  4. FILE DESCRIPTORS HAVE LIMITS
     Default 1024 is dangerously low. Set to 1M+ for HFT. Monitor
     fd count — EMFILE means dropped market data feeds.

  5. NAMESPACES = LIGHTWEIGHT ISOLATION
     Shared kernel, isolated views. Network NS adds 1-2us latency.
     HFT: bare metal for trading, containers for everything else.

  Interview prep: Why "everything is a file" breaks down (ioctl, shm),
  fd exhaustion (EMFILE vs ENFILE), /proc internals (generated on read),
  container latency (veth + bridge + iptables).
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Kernel docs, "Overview of the Linux Virtual File System" — the VFS
#   layer that makes "everything is a file" work uniformly.
#   https://docs.kernel.org/filesystems/vfs.html
# - proc(5) — the /proc filesystem: process and kernel state as files.
#   https://man7.org/linux/man-pages/man5/proc.5.html
# - namespaces(7) — the isolation primitives (mount, pid, net, ...)
#   behind containers.
#   https://man7.org/linux/man-pages/man7/namespaces.7.html
# - Ritchie & Thompson, "The UNIX Time-Sharing System" (CACM 1974) — the
#   origin of the "everything is a file" abstraction.
#   https://www.nokia.com/bell-labs/about/dennis-m-ritchie/cacm.pdf
# =============================================================================
