"""
Day 74: Containers & Isolation
===============================

Topics Covered:
    - Linux namespaces: pid, net, mnt, uts, ipc, user, cgroup
    - seccomp: restricting system calls, BPF filters
    - Capabilities: fine-grained root privileges
    - Overlay filesystems, container runtimes (runc, containerd)
    - How trading systems are deployed and isolated in production

Target Audience: HFT firm interviews (HRT, Jane Street, Jump Trading, Citadel)

=============================================================================
SECTION 1: LINUX NAMESPACES
=============================================================================

Namespaces are the foundational kernel primitive behind containers. Each
namespace type isolates a specific category of system resources so that
processes inside the namespace see their own private copy.

There are 8 namespace types (as of Linux 5.6+):

    +------------+--------+------------------------------------------------+
    | Namespace  | Flag   | What It Isolates                               |
    +------------+--------+------------------------------------------------+
    | PID        | NEWPID | Process IDs -- init is PID 1 inside            |
    | NET        | NEWNET | Network stack (interfaces, routes, iptables)   |
    | MNT        | NEWNS  | Mount points (filesystem tree)                 |
    | UTS        | NEWUTS | Hostname and NIS domain name                   |
    | IPC        | NEWIPC | SysV IPC, POSIX message queues                 |
    | USER       | NEWUSER| UID/GID mappings -- unprivileged containers     |
    | CGROUP     | NEWCGRP| Cgroup root directory                          |
    | TIME       | NEWTIME| Boot and monotonic clocks (Linux 5.6+)         |
    +------------+--------+------------------------------------------------+

How namespaces work under the hood:

    Every process has a pointer to an nsproxy struct in its task_struct:

    task_struct
    +------------------+
    | pid              |
    | ...              |
    | nsproxy -------->+---> nsproxy
    |                  |     +---> uts_namespace
    +------------------+     +---> ipc_namespace
                             +---> mnt_namespace
                             +---> pid_namespace
                             +---> net_namespace
                             +---> cgroup_namespace
                             +---> time_namespace

    clone() / unshare() / setns() are the three syscalls that manipulate
    namespace membership:

    clone(CLONE_NEWPID | CLONE_NEWNET)
        --> Creates child process in new PID + NET namespaces

    unshare(CLONE_NEWUTS)
        --> Current process enters a new UTS namespace

    setns(fd, CLONE_NEWNET)
        --> Current process joins an existing namespace via /proc/[pid]/ns/net


ASCII DIAGRAM -- Container Isolation via Namespaces:

    HOST KERNEL
    +================================================================+
    |                                                                 |
    |   Container A (namespaces)       Container B (namespaces)       |
    |   +-------------------------+   +-------------------------+     |
    |   | PID NS: init=1          |   | PID NS: init=1          |     |
    |   |   trading_engine (2)    |   |   risk_manager (2)      |     |
    |   |   market_data (3)       |   |   position_tracker (3)  |     |
    |   +-------------------------+   +-------------------------+     |
    |   | NET NS:                 |   | NET NS:                 |     |
    |   |   eth0: 10.0.1.10       |   |   eth0: 10.0.2.10       |     |
    |   |   lo: 127.0.0.1         |   |   lo: 127.0.0.1         |     |
    |   +-------------------------+   +-------------------------+     |
    |   | MNT NS:                 |   | MNT NS:                 |     |
    |   |   / (overlay rootfs)    |   |   / (overlay rootfs)    |     |
    |   |   /data (bind mount)    |   |   /data (bind mount)    |     |
    |   +-------------------------+   +-------------------------+     |
    |   | UTS NS:                 |   | UTS NS:                 |     |
    |   |   hostname: prod-strat-1|   |   hostname: prod-risk-1 |     |
    |   +-------------------------+   +-------------------------+     |
    |                                                                 |
    |   Shared kernel: syscalls, scheduler, memory management         |
    |   Cgroups: CPU pinning, memory limits, network bandwidth        |
    +================================================================+


=============================================================================
SECTION 2: SECCOMP -- RESTRICTING SYSTEM CALLS
=============================================================================

seccomp (secure computing mode) restricts which system calls a process
can make. This is a critical defense-in-depth mechanism: even if an
attacker gains code execution inside a container, they cannot call
dangerous syscalls like reboot(), mount(), or kexec_load().

Two modes:
    1. SECCOMP_MODE_STRICT: Only read(), write(), _exit(), sigreturn()
       are allowed. Everything else = SIGKILL. Very restrictive.

    2. SECCOMP_MODE_FILTER (BPF): A BPF program inspects each syscall
       and decides: ALLOW, KILL, TRAP, ERRNO, TRACE, or LOG.

BPF Filter Architecture:

    User process calls syscall(NR, args...)
           |
           v
    +------+------+
    | seccomp BPF |   <-- Loaded via prctl(PR_SET_SECCOMP) or
    | filter      |       seccomp(SECCOMP_SET_MODE_FILTER, ...)
    +------+------+
           |
           v
    +------+------+
    | Inspect:    |
    | - syscall # |
    | - arch      |
    | - args[0-5] |
    +------+------+
           |
     +-----+-----+-----+-----+
     |     |     |     |     |
     v     v     v     v     v
   ALLOW ERRNO  KILL  TRAP  LOG
     |     |     |     |     |
     v     |     v     |     v
   Normal |  SIGKILL  |  Audit
   exec   v           v  log
        Return      Signal
        -EPERM      handler

Docker's default seccomp profile blocks ~44 of ~330+ syscalls, including:
    - mount, umount       (filesystem manipulation)
    - reboot, kexec_load  (system control)
    - create_module, init_module, delete_module  (kernel modules)
    - swapon, swapoff      (swap management)
    - pivot_root           (root filesystem change)
    - ptrace               (process debugging/tracing -- unless whitelisted)

HFT SECCOMP CONSIDERATIONS:
    Trading engines need very specific syscalls:
    - clock_gettime, gettimeofday  (timestamping -- MUST allow)
    - read, write, recvmsg, sendmsg  (network I/O)
    - epoll_wait, poll  (event multiplexing)
    - mmap, mprotect, munmap  (memory management)
    - futex  (locking primitives)
    - sched_setaffinity  (CPU pinning -- critical for latency)
    A well-crafted allowlist blocks everything else.


=============================================================================
SECTION 3: CAPABILITIES -- FINE-GRAINED ROOT PRIVILEGES
=============================================================================

Traditional Unix: root (UID 0) can do EVERYTHING. This is too coarse.

Linux capabilities split root's power into ~40 distinct capabilities:

    +----------------------+--------------------------------------------+
    | Capability           | What It Grants                             |
    +----------------------+--------------------------------------------+
    | CAP_NET_BIND_SERVICE | Bind to ports < 1024                       |
    | CAP_NET_RAW          | Use RAW/PACKET sockets (ping, tcpdump)     |
    | CAP_NET_ADMIN        | Configure interfaces, routing, iptables    |
    | CAP_SYS_NICE         | Set real-time scheduling, nice < 0         |
    | CAP_SYS_RAWIO        | Direct I/O to ports (iopl, ioperm)         |
    | CAP_SYS_ADMIN        | Catch-all: mount, sethostname, many more   |
    | CAP_IPC_LOCK         | Lock memory (mlock, mlockall)              |
    | CAP_SYS_PTRACE       | Trace arbitrary processes                  |
    | CAP_DAC_OVERRIDE     | Bypass file read/write/execute permissions  |
    | CAP_SYS_TIME         | Set system clock                           |
    +----------------------+--------------------------------------------+

For HFT containers, typical capabilities needed:
    CAP_SYS_NICE       -- Set SCHED_FIFO / real-time priority
    CAP_IPC_LOCK        -- mlockall() to prevent page faults
    CAP_NET_RAW         -- Raw socket access for kernel bypass
    CAP_NET_BIND_SERVICE-- Bind to privileged ports
    CAP_SYS_RAWIO       -- Direct hardware access (NIC registers)

Capability sets per process (stored in task_struct):
    Effective:   Currently active capabilities
    Permitted:   Upper bound -- can be moved to effective
    Inheritable: Passed across execve()
    Bounding:    Absolute ceiling -- even root cannot exceed
    Ambient:     Auto-raised across execve() for non-root


=============================================================================
SECTION 4: OVERLAY FILESYSTEMS & CONTAINER RUNTIMES
=============================================================================

Overlay Filesystem (OverlayFS):
    Containers use layered filesystems to share common base images
    efficiently. OverlayFS merges a read-only "lower" layer with a
    writable "upper" layer, presenting a unified view.

    +---------------------------+
    | Merged View (container /) |  <-- What the container sees
    +---------------------------+
              |
    +---------+---------+
    |                   |
    +--------+   +------+------+
    | Upper  |   |   Lower     |
    | (R/W)  |   |   (R/O)     |
    | writes |   | base image  |
    | go here|   | (shared)    |
    +--------+   +-------------+
                       |
              +--------+--------+
              |        |        |
           layer3   layer2   layer1
           (app)    (deps)   (ubuntu)

    Copy-on-Write (CoW): Reading a file from lower is zero-copy.
    Writing triggers a copy to the upper layer. Deletes create
    "whiteout" files in upper.

Container Runtime Stack:

    +--------------------------------------------------+
    | Docker CLI / Podman / nerdctl                    |  User interface
    +--------------------------------------------------+
    | containerd / CRI-O                               |  Container manager
    +--------------------------------------------------+
    | runc / crun / kata-containers                    |  OCI Runtime
    +--------------------------------------------------+
    | Linux Kernel: namespaces + cgroups + seccomp     |  Isolation
    +--------------------------------------------------+

    runc does the actual heavy lifting:
        1. Creates namespaces (clone/unshare)
        2. Sets up cgroups for resource limits
        3. Applies seccomp filter
        4. Drops capabilities
        5. pivot_root to overlay filesystem
        6. exec() the container entrypoint


=============================================================================
SECTION 5: HFT CONTAINER DEPLOYMENT
=============================================================================

How HFT firms deploy trading systems with containers:

    +----------------------------------------------------------+
    | BARE METAL HOST (tuned kernel, isolated NUMA nodes)      |
    |                                                          |
    |  CPU Cores: 0-3 = OS/admin    4-15 = Trading            |
    |  NUMA Node 0 (cores 0-7)     NUMA Node 1 (cores 8-15)   |
    |                                                          |
    |  +---------------------+  +---------------------------+  |
    |  | Container: Strategy |  | Container: Market Data    |  |
    |  | CPU: cores 4-7      |  | CPU: cores 8-11           |  |
    |  | Mem: 32GB locked    |  | Mem: 64GB locked          |  |
    |  | Net: DPDK/ef_vi     |  | Net: kernel bypass        |  |
    |  | seccomp: allowlist  |  | seccomp: allowlist        |  |
    |  | caps: SYS_NICE,     |  | caps: SYS_NICE,          |  |
    |  |   IPC_LOCK, NET_RAW |  |   IPC_LOCK, NET_RAW      |  |
    |  +---------------------+  +---------------------------+  |
    |                                                          |
    |  +---------------------+  +---------------------------+  |
    |  | Container: Risk     |  | Container: OMS            |  |
    |  | CPU: cores 12-13    |  | CPU: cores 14-15          |  |
    |  | Mem: 16GB locked    |  | Mem: 8GB locked           |  |
    |  +---------------------+  +---------------------------+  |
    |                                                          |
    |  Shared: /dev/hugepages, /dev/shm (for IPC)              |
    |  Network: SR-IOV VFs assigned per container              |
    +----------------------------------------------------------+

Key practices:
    1. CPU PINNING via cgroups cpuset -- no migration, no jitter
    2. MEMORY LOCKING -- mlockall() + huge pages, no page faults
    3. KERNEL BYPASS -- DPDK or ef_vi mounted into container
    4. MINIMAL IMAGE -- static binary + config, no shell/package mgr
    5. NO OVERLAY FS for hot path -- tmpfs or bind-mount for data
    6. REAL-TIME SCHEDULING -- SCHED_FIFO with CAP_SYS_NICE
    7. IRQ AFFINITY -- NIC interrupts pinned away from trading cores
    8. NUMA-AWARE -- container bound to single NUMA node


=============================================================================
INTERVIEW Q&A
=============================================================================

INTERVIEW: Q: What are Linux namespaces, and how do they provide
              container isolation?
           A: Namespaces partition kernel resources so each container
              gets its own isolated view. There are 8 types: PID (process
              IDs -- PID 1 inside container), NET (network stack, separate
              interfaces/routes/iptables), MNT (mount points, separate
              filesystem tree), UTS (hostname), IPC (System V IPC, message
              queues), USER (UID/GID remapping), CGROUP (cgroup root), and
              TIME (clock offsets). Created via clone(CLONE_NEW*), modified
              via unshare(), and joined via setns(). Crucially, all
              containers share the SAME kernel -- unlike VMs, there is no
              hypervisor overhead, so syscall latency is identical to
              bare metal. This is why HFT firms can containerize without
              performance penalty for CPU-bound workloads.

INTERVIEW: Q: Explain seccomp-bpf and why it matters for production
              container security.
           A: seccomp-bpf lets you attach a BPF program that inspects
              every syscall a process attempts. The filter sees the syscall
              number, architecture, and arguments, then returns an action:
              ALLOW, KILL (SIGKILL), ERRNO (return error), TRAP (signal),
              or LOG. Docker blocks ~44 syscalls by default (mount, reboot,
              kernel module loading, etc.). For HFT, you craft a tight
              allowlist: only the ~30-40 syscalls your trading engine
              actually needs. This limits blast radius: even if an attacker
              achieves code execution, they cannot escalate via dangerous
              syscalls. The BPF filter runs in kernel space with zero
              overhead for allowed calls (JIT-compiled to native code).

INTERVIEW: Q: Why do HFT firms use containers instead of VMs, and what
              are the tradeoffs?
           A: Containers share the host kernel, so there is zero
              virtualization overhead for syscalls, memory access, and CPU.
              A VM adds a hypervisor layer that intercepts privileged
              instructions and can add 1-5 microseconds per VM exit.
              Containers also start in milliseconds vs seconds for VMs.
              Tradeoffs: (1) weaker isolation -- a kernel exploit affects
              all containers (mitigated by seccomp + capabilities), (2)
              TIME namespace is recent, so clock drift between containers
              was historically an issue, (3) kernel bypass (DPDK/ef_vi)
              requires device passthrough which is simpler with SR-IOV
              in containers than full device emulation in VMs. Most HFT
              firms run containers on bare metal, not inside VMs, to
              eliminate all virtualization overhead.

INTERVIEW: Q: How does OverlayFS work, and why might an HFT firm
              avoid it on the hot path?
           A: OverlayFS merges a read-only lower layer (base image)
              with a writable upper layer, using copy-on-write. Reads
              from unchanged files go directly to the lower layer at
              zero cost. Writes trigger a full file copy to the upper
              layer (copy-up), which can cause latency spikes --
              especially for large files. For HFT: the container image
              uses overlayfs for the root filesystem (libraries, config),
              but any hot-path data (shared memory segments, ring buffers,
              log files) is on tmpfs or a direct bind mount to avoid
              the overlay indirection and potential copy-up latency.

INTERVIEW: Q: What capabilities would you grant to an HFT trading
              container, and why not just run as root?
           A: Running as root inside a container gives CAP_SYS_ADMIN
              and ~40 other capabilities, most of which are attack surface
              (mount filesystems, load kernel modules, trace processes).
              Instead, grant only what is needed: CAP_SYS_NICE for
              SCHED_FIFO real-time scheduling, CAP_IPC_LOCK for
              mlockall() to prevent page faults, CAP_NET_RAW for raw
              socket access (kernel bypass NICs), and optionally
              CAP_NET_BIND_SERVICE for privileged ports. This follows
              the principle of least privilege. If the container is
              compromised, the attacker cannot mount filesystems,
              load kernel modules, or ptrace other processes.

=============================================================================
KEY TAKEAWAYS
=============================================================================

1. NAMESPACES ARE THE CONTAINER PRIMITIVE: Each of the 8 namespace types
   isolates one resource category. Containers are just processes with
   separate namespaces -- there is no "container" kernel object.

2. ZERO OVERHEAD FOR CPU/MEMORY: Unlike VMs, containers share the host
   kernel. Syscall cost, memory access latency, and CPU instructions
   are identical to bare metal. This is why HFT can containerize.

3. SECCOMP IS MANDATORY: A production container must restrict its
   syscall surface. The default Docker profile blocks 44 syscalls;
   HFT firms use custom allowlists of ~30-40 needed syscalls.

4. CAPABILITIES REPLACE ROOT: Never run containers as full root. Grant
   only the specific capabilities needed (SYS_NICE, IPC_LOCK, NET_RAW).

5. OVERLAY FS HAS COPY-UP COST: Write-heavy paths should use tmpfs or
   bind mounts, not the overlay filesystem. Read-only overlays are free.

6. CONTAINER = NAMESPACES + CGROUPS + SECCOMP + CAPABILITIES: These four
   kernel features compose to create the isolation boundary. runc
   orchestrates their setup via OCI specification.

7. HFT CONTAINERS ARE SPECIAL: CPU pinning, NUMA binding, mlockall,
   kernel bypass devices, huge pages, and RT scheduling are all passed
   through to containerized trading engines.
"""

import ctypes
import ctypes.util
import json
import os
import platform
import re
import struct
import subprocess
import sys
import time

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo simulates container isolation (namespaces, seccomp, capabilities)
# using Python classes and subprocess calls. In production C, you would use
# clone() with CLONE_NEW* flags, seccomp(2) with BPF filters, and prctl().
# The GIL serializes threads, masking real concurrency bugs.
# See the C/C++ pseudocode section at the end for the real implementation.
# ============================================================================

# =============================================================================
# PLATFORM DETECTION
# =============================================================================

IS_MACOS = platform.system() == "Darwin"
IS_LINUX = platform.system() == "Linux"
IS_ARM64 = platform.machine() in ("arm64", "aarch64")
IS_X86_64 = platform.machine() in ("x86_64", "AMD64")


# =============================================================================
# DEMO 1: Exploring Current Namespace Membership
# =============================================================================

def demo_1_explore_namespaces():
    """
    Inspect the namespaces of the current process.

    On Linux, each process's namespace memberships are visible as symlinks
    under /proc/[pid]/ns/. Each link target contains the namespace type
    and inode number -- processes in the same namespace share the same inode.

    On macOS, namespaces do not exist (macOS uses sandbox profiles instead),
    so we show the equivalent isolation mechanisms.
    """
    print("=" * 70)
    print("DEMO 1: Exploring Current Namespace Membership")
    print("=" * 70)

    pid = os.getpid()
    print(f"\n  Current PID: {pid}")
    print(f"  Platform:    {platform.system()} {platform.machine()}")

    if IS_LINUX:
        ns_dir = f"/proc/{pid}/ns"
        print(f"\n  Namespace directory: {ns_dir}")
        print(f"  {'Namespace':<12} {'Inode':<20} {'Link Target'}")
        print(f"  {'-'*12} {'-'*20} {'-'*40}")

        ns_types = [
            "pid", "net", "mnt", "uts", "ipc", "user", "cgroup",
            "pid_for_children", "time", "time_for_children",
        ]

        found_namespaces = {}
        for ns in ns_types:
            ns_path = os.path.join(ns_dir, ns)
            if os.path.exists(ns_path):
                try:
                    link_target = os.readlink(ns_path)
                    # Extract inode from e.g. "pid:[4026531836]"
                    inode = link_target.split("[")[1].rstrip("]") if "[" in link_target else "?"
                    found_namespaces[ns] = inode
                    print(f"  {ns:<12} {inode:<20} {link_target}")
                except OSError as e:
                    print(f"  {ns:<12} {'ERROR':<20} {e}")
            else:
                print(f"  {ns:<12} {'(not available)':<20}")

        # Show if PID 1 shares namespaces with us (i.e., are we in a container?)
        print(f"\n  Checking if we are inside a container...")
        init_ns_dir = "/proc/1/ns"
        if os.path.exists(init_ns_dir):
            in_container = False
            for ns in ["pid", "net", "mnt", "uts"]:
                our_ns = os.path.join(ns_dir, ns)
                init_ns = os.path.join(init_ns_dir, ns)
                try:
                    our_target = os.readlink(our_ns)
                    init_target = os.readlink(init_ns)
                    if our_target != init_target:
                        in_container = True
                        print(f"    {ns}: DIFFERENT from PID 1 "
                              f"(us={our_target}, init={init_target})")
                    else:
                        print(f"    {ns}: same as PID 1 ({our_target})")
                except (OSError, PermissionError):
                    print(f"    {ns}: cannot read (permission denied)")

            if in_container:
                print("\n    --> We appear to be inside a container!")
            else:
                print("\n    --> We appear to be on the host (not containerized)")

        # Check for container indicators
        print(f"\n  Additional container detection heuristics:")
        indicators = {
            "/.dockerenv": "Docker",
            "/run/.containerenv": "Podman",
        }
        for path, runtime in indicators.items():
            exists = os.path.exists(path)
            print(f"    {path}: {'EXISTS' if exists else 'not found'}"
                  f"{' (' + runtime + ' detected!)' if exists else ''}")

        # Check cgroup for container ID
        cgroup_path = f"/proc/{pid}/cgroup"
        if os.path.exists(cgroup_path):
            try:
                with open(cgroup_path, "r") as f:
                    cgroup_content = f.read().strip()
                    if "docker" in cgroup_content or "containerd" in cgroup_content:
                        print(f"    cgroup: container ID found in {cgroup_path}")
                    else:
                        print(f"    cgroup: no container runtime detected")
                    # Show first few lines
                    for line in cgroup_content.split("\n")[:5]:
                        print(f"      {line}")
            except (OSError, PermissionError):
                print(f"    cgroup: cannot read")

    elif IS_MACOS:
        print("\n  macOS does not use Linux namespaces.")
        print("  Equivalent isolation mechanisms on macOS:")
        print(f"  {'Mechanism':<25} {'Linux Equivalent':<20} {'Purpose'}")
        print(f"  {'-'*25} {'-'*20} {'-'*30}")

        mechanisms = [
            ("App Sandbox", "MNT + NET + IPC NS", "File/network/IPC isolation"),
            ("sandbox-exec profiles", "seccomp-bpf", "Syscall restriction"),
            ("Seatbelt (libsandbox)", "seccomp + caps", "Fine-grained policies"),
            ("launchd containers", "PID NS + cgroups", "Process/resource isolation"),
            ("MACF (TrustedBSD)", "LSM (AppArmor)", "Mandatory access control"),
        ]
        for mech, linux_eq, purpose in mechanisms:
            print(f"  {mech:<25} {linux_eq:<20} {purpose}")

        # Show sandbox status if available
        print(f"\n  Current process sandbox status:")
        try:
            result = subprocess.run(
                ["sandbox-exec", "-n", "no-network", "echo", "test"],
                capture_output=True, text=True, timeout=5,
            )
            print(f"    sandbox-exec available: yes")
        except (FileNotFoundError, subprocess.TimeoutExpired):
            print(f"    sandbox-exec available: no (or SIP restricted)")

        # Show current user info (equivalent of user namespace)
        print(f"\n  Process identity (no user namespace on macOS):")
        print(f"    UID:  {os.getuid()}")
        print(f"    EUID: {os.geteuid()}")
        print(f"    GID:  {os.getgid()}")
        print(f"    PID:  {os.getpid()}")
        print(f"    PPID: {os.getppid()}")

    else:
        print(f"\n  Unsupported platform: {platform.system()}")

    print()


# =============================================================================
# DEMO 2: Namespace Isolation with unshare (Linux Only)
# =============================================================================

def demo_2_unshare_namespaces():
    """
    Demonstrate namespace creation using the unshare command.

    unshare(1) creates new namespaces and executes a program within them.
    This shows how a process can get its own private PID space, hostname,
    and mount table -- the building blocks of a container.

    On macOS, we simulate the concept by showing how sandbox profiles
    achieve similar isolation.
    """
    print("=" * 70)
    print("DEMO 2: Namespace Isolation with unshare")
    print("=" * 70)

    if IS_LINUX:
        # Try UTS namespace (hostname isolation) -- usually works without root
        print("\n  [2a] UTS Namespace (hostname isolation):")
        print("  " + "-" * 60)
        try:
            # unshare --uts changes hostname without affecting host
            result = subprocess.run(
                ["unshare", "--uts", "hostname"],
                capture_output=True, text=True, timeout=5,
            )
            if result.returncode == 0:
                host_hostname = platform.node()
                ns_hostname = result.stdout.strip()
                print(f"    Host hostname:      {host_hostname}")
                print(f"    Namespace hostname: {ns_hostname}")
                print(f"    (In practice, you would run: "
                      f"unshare --uts hostname my-container)")
            else:
                print(f"    unshare failed (may need root): {result.stderr.strip()}")
        except FileNotFoundError:
            print("    unshare command not found")
        except subprocess.TimeoutExpired:
            print("    unshare timed out")

        # Try PID namespace -- requires root
        print("\n  [2b] PID Namespace (process isolation):")
        print("  " + "-" * 60)
        try:
            result = subprocess.run(
                ["unshare", "--pid", "--fork", "--mount-proc",
                 "ps", "aux"],
                capture_output=True, text=True, timeout=5,
            )
            if result.returncode == 0:
                print("    Processes visible in new PID namespace:")
                for line in result.stdout.strip().split("\n")[:10]:
                    print(f"      {line}")
                print("    (Only the ps process itself should be visible)")
            else:
                print(f"    Requires root: {result.stderr.strip()[:100]}")
                print("    Run: sudo unshare --pid --fork --mount-proc ps aux")
        except (FileNotFoundError, subprocess.TimeoutExpired) as e:
            print(f"    Error: {e}")

        # Show the unshare syscall flags
        print("\n  [2c] unshare(2) syscall flags reference:")
        print("  " + "-" * 60)
        clone_flags = [
            ("CLONE_NEWPID", 0x20000000, "New PID namespace"),
            ("CLONE_NEWNET", 0x40000000, "New network namespace"),
            ("CLONE_NEWNS",  0x00020000, "New mount namespace"),
            ("CLONE_NEWUTS", 0x04000000, "New UTS namespace"),
            ("CLONE_NEWIPC", 0x08000000, "New IPC namespace"),
            ("CLONE_NEWUSER",0x10000000, "New user namespace"),
            ("CLONE_NEWCGROUP",0x02000000, "New cgroup namespace"),
        ]
        print(f"    {'Flag':<20} {'Value':<14} {'Description'}")
        print(f"    {'-'*20} {'-'*14} {'-'*30}")
        for flag, value, desc in clone_flags:
            print(f"    {flag:<20} {value:#012x} {desc}")

        # Show how to create a minimal container manually
        print("""
  [2d] Minimal Container Recipe (what runc does):
  -----------------------------------------------
  # Step 1: Create all namespaces
  unshare --pid --net --mount --uts --ipc --fork /bin/bash

  # Step 2: Inside the new namespaces:
  hostname my-container          # UTS namespace
  mount -t proc proc /proc       # PID namespace visibility
  mount -t tmpfs tmpfs /tmp       # MNT namespace

  # Step 3: Apply cgroup limits (from outside)
  echo $PID > /sys/fs/cgroup/cpuset/container1/tasks
  echo "4-7" > /sys/fs/cgroup/cpuset/container1/cpuset.cpus
  echo "0" > /sys/fs/cgroup/cpuset/container1/cpuset.mems

  # Step 4: Apply seccomp filter (programmatic, via prctl/seccomp)
  # Step 5: Drop capabilities
  # Step 6: pivot_root to overlay filesystem
  # Step 7: exec the container entrypoint
        """)

    elif IS_MACOS:
        print("\n  macOS does not support Linux namespaces.")
        print("  Demonstrating macOS sandbox-exec (Seatbelt) instead:")
        print("  " + "-" * 60)

        # Show sandbox profile syntax
        print("""
  macOS sandbox profiles use Scheme-like syntax:

    (version 1)
    (deny default)                        ; deny everything by default
    (allow file-read-data
        (subpath "/usr/lib")              ; allow reading system libs
        (subpath "/usr/share"))           ; allow reading shared data
    (allow process-exec
        (literal "/usr/bin/python3"))      ; allow executing python
    (allow network-outbound
        (remote tcp "*.exchange.com:443")) ; allow exchange connections
    (deny file-write*
        (subpath "/"))                    ; deny all writes

  Usage: sandbox-exec -f profile.sb /path/to/trading_engine

  Key difference from Linux:
    - Linux: namespaces isolate WHAT you can see
    - macOS: sandbox profiles restrict WHAT you can do
    - Both achieve isolation, but via fundamentally different mechanisms
        """)

        # Demonstrate reading hostname (UTS equivalent)
        print("  Current hostname (no UTS namespace on macOS):")
        hostname = platform.node()
        print(f"    hostname: {hostname}")
        print(f"    (Cannot be isolated per-process without namespaces)")

    print()


# =============================================================================
# DEMO 3: Simulating seccomp Syscall Filtering
# =============================================================================

def demo_3_seccomp_simulation():
    """
    Demonstrate seccomp concepts by simulating syscall filtering in Python.

    Real seccomp requires the seccomp(2) or prctl(2) syscall with a
    compiled BPF program. Since that requires C and Linux, we simulate
    the filtering logic to show how it works conceptually, then show
    the real C code and strace output for reference.
    """
    print("=" * 70)
    print("DEMO 3: Seccomp Syscall Filtering (Simulation)")
    print("=" * 70)

    # Define a simulated seccomp policy (like Docker's default)
    # Action values mirror the real SECCOMP_RET_* constants
    ALLOW = "SECCOMP_RET_ALLOW"
    KILL = "SECCOMP_RET_KILL_PROCESS"
    ERRNO = "SECCOMP_RET_ERRNO"
    LOG = "SECCOMP_RET_LOG"

    # Docker's default blocked syscalls (subset)
    docker_blocked = {
        "reboot", "kexec_load", "kexec_file_load",
        "mount", "umount", "umount2", "pivot_root",
        "swapon", "swapoff",
        "create_module", "init_module", "finit_module", "delete_module",
        "acct", "quotactl",
        "sethostname", "setdomainname",
        "iopl", "ioperm",
        "syslog",
        "add_key", "keyctl", "request_key",
        "lookup_dcookie",
        "open_by_handle_at", "name_to_handle_at",
        "clock_settime", "settimeofday",
        "nfsservctl", "personality",
        "userfaultfd", "move_pages",
        "bpf",
        "unshare",
        "setns",
        "clone",  # blocked with CLONE_NEWUSER flag
    }

    # HFT allowlist -- syscalls a trading engine actually needs
    hft_allowlist = {
        # Time (critical for HFT)
        "clock_gettime", "gettimeofday", "clock_getres",
        # Network I/O
        "read", "write", "recvmsg", "sendmsg", "recvmmsg", "sendmmsg",
        "recvfrom", "sendto", "socket", "connect", "bind", "listen",
        "accept", "accept4", "shutdown",
        "epoll_create1", "epoll_ctl", "epoll_wait", "epoll_pwait",
        "poll", "ppoll", "select", "pselect6",
        "setsockopt", "getsockopt",
        # Memory
        "mmap", "munmap", "mprotect", "mlock", "mlockall",
        "madvise", "brk",
        # Process / scheduling
        "getpid", "gettid", "exit", "exit_group",
        "sched_setaffinity", "sched_getaffinity",
        "sched_setscheduler", "sched_getscheduler",
        "sched_yield",
        # Synchronization
        "futex", "set_robust_list", "get_robust_list",
        # File (minimal)
        "openat", "close", "fstat", "stat", "lstat",
        "ioctl", "fcntl",
        # Signals
        "rt_sigaction", "rt_sigprocmask", "rt_sigreturn",
        "sigaltstack",
        # Misc
        "getrandom", "prctl", "arch_prctl",
        "set_tid_address", "set_tls",
    }

    # Simulate filtering some syscalls
    test_syscalls = [
        ("clock_gettime", "Timestamp for order entry"),
        ("sendmsg", "Send order to exchange"),
        ("recvmsg", "Receive market data"),
        ("epoll_wait", "Wait for network events"),
        ("mlock", "Lock trading memory"),
        ("sched_setaffinity", "Pin to core 4"),
        ("mount", "Mount filesystem (ATTACK)"),
        ("reboot", "Reboot system (ATTACK)"),
        ("init_module", "Load kernel module (ATTACK)"),
        ("ptrace", "Debug another process (ATTACK)"),
        ("kexec_load", "Replace kernel (ATTACK)"),
        ("fork", "Fork process (not in allowlist)"),
    ]

    print(f"\n  Simulated seccomp policy evaluation:")
    print(f"  Policy: HFT allowlist ({len(hft_allowlist)} syscalls allowed)")
    print(f"\n  {'Syscall':<25} {'Action':<25} {'Reason'}")
    print(f"  {'-'*25} {'-'*25} {'-'*35}")

    allowed_count = 0
    blocked_count = 0

    for syscall, reason in test_syscalls:
        if syscall in hft_allowlist:
            action = ALLOW
            allowed_count += 1
        elif syscall in docker_blocked:
            action = KILL
            blocked_count += 1
        else:
            action = ERRNO + "(EPERM)"
            blocked_count += 1

        status = "PASS" if action == ALLOW else "BLOCKED"
        print(f"  {syscall:<25} {status:<25} {reason}")

    print(f"\n  Summary: {allowed_count} allowed, {blocked_count} blocked")

    # Show real seccomp BPF filter structure
    print(f"""
  REAL SECCOMP BPF FILTER (C code snippet):
  ------------------------------------------
  struct sock_filter filter[] = {{
      /* Load syscall number into accumulator */
      BPF_STMT(BPF_LD | BPF_W | BPF_ABS,
               offsetof(struct seccomp_data, nr)),

      /* Allow clock_gettime (critical for HFT) */
      BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, __NR_clock_gettime, 0, 1),
      BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_ALLOW),

      /* Allow read/write/recvmsg/sendmsg */
      BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, __NR_read, 0, 1),
      BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_ALLOW),
      BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, __NR_write, 0, 1),
      BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_ALLOW),

      /* ... more allowed syscalls ... */

      /* Default: kill the process */
      BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_KILL_PROCESS),
  }};

  struct sock_fprog prog = {{
      .len = sizeof(filter) / sizeof(filter[0]),
      .filter = filter,
  }};

  /* Apply the filter (cannot be removed once set!) */
  prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0);  /* Required first */
  prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, &prog);

  PERFORMANCE NOTE:
    seccomp-bpf filters are JIT-compiled by the kernel on modern systems.
    For allowed syscalls, the overhead is <10ns per syscall -- negligible
    even for HFT. The filter runs BEFORE the actual syscall handler, so
    blocked calls are rejected immediately with zero kernel work.
    """)

    # Show how to inspect seccomp status on Linux
    if IS_LINUX:
        print("  Current process seccomp status:")
        status_path = f"/proc/{os.getpid()}/status"
        try:
            with open(status_path, "r") as f:
                for line in f:
                    if line.startswith("Seccomp"):
                        val = line.strip()
                        print(f"    {val}")
                        # Decode the value
                        if "0" in val.split()[-1]:
                            print("    (Mode 0 = disabled)")
                        elif "1" in val.split()[-1]:
                            print("    (Mode 1 = strict)")
                        elif "2" in val.split()[-1]:
                            print("    (Mode 2 = filter/BPF)")
        except (OSError, PermissionError):
            print("    Cannot read seccomp status")

    print()


# =============================================================================
# DEMO 4: Capabilities Inspection
# =============================================================================

def demo_4_capabilities():
    """
    Inspect Linux capabilities of the current process and demonstrate
    the capability model that replaces monolithic root access.

    On macOS, we show the equivalent entitlements/codesigning model.
    """
    print("=" * 70)
    print("DEMO 4: Capabilities & Privilege Model")
    print("=" * 70)

    if IS_LINUX:
        print(f"\n  [4a] Current process capabilities:")
        print(f"  " + "-" * 60)

        status_path = f"/proc/{os.getpid()}/status"
        cap_fields = {}
        try:
            with open(status_path, "r") as f:
                for line in f:
                    if line.startswith("Cap"):
                        key, val = line.strip().split(":\t")
                        cap_fields[key] = val.strip()
        except (OSError, PermissionError):
            print("    Cannot read process status")

        # Capability name mapping (Linux 5.x, first 22 capabilities)
        cap_names = {
            0: "CAP_CHOWN", 1: "CAP_DAC_OVERRIDE", 2: "CAP_DAC_READ_SEARCH",
            3: "CAP_FOWNER", 4: "CAP_FSETID", 5: "CAP_KILL",
            6: "CAP_SETGID", 7: "CAP_SETUID", 8: "CAP_SETPCAP",
            9: "CAP_LINUX_IMMUTABLE", 10: "CAP_NET_BIND_SERVICE",
            11: "CAP_NET_BROADCAST", 12: "CAP_NET_ADMIN", 13: "CAP_NET_RAW",
            14: "CAP_IPC_LOCK", 15: "CAP_IPC_OWNER",
            16: "CAP_SYS_MODULE", 17: "CAP_SYS_RAWIO", 18: "CAP_SYS_CHROOT",
            19: "CAP_SYS_PTRACE", 20: "CAP_SYS_PACCT", 21: "CAP_SYS_ADMIN",
            22: "CAP_SYS_BOOT", 23: "CAP_SYS_NICE", 24: "CAP_SYS_RESOURCE",
            25: "CAP_SYS_TIME", 26: "CAP_SYS_TTY_CONFIG", 27: "CAP_MKNOD",
            28: "CAP_LEASE", 29: "CAP_AUDIT_WRITE", 30: "CAP_AUDIT_CONTROL",
            31: "CAP_SETFCAP", 32: "CAP_MAC_OVERRIDE", 33: "CAP_MAC_ADMIN",
            34: "CAP_SYSLOG", 35: "CAP_WAKE_ALARM", 36: "CAP_BLOCK_SUSPEND",
            37: "CAP_AUDIT_READ", 38: "CAP_PERFMON", 39: "CAP_BPF",
            40: "CAP_CHECKPOINT_RESTORE",
        }

        def decode_cap_hex(hex_str):
            """Decode capability bitmask to list of capability names."""
            value = int(hex_str, 16)
            caps = []
            for bit in range(41):
                if value & (1 << bit):
                    caps.append(cap_names.get(bit, f"CAP_{bit}"))
            return caps

        for field in ["CapInh", "CapPrm", "CapEff", "CapBnd", "CapAmb"]:
            if field in cap_fields:
                hex_val = cap_fields[field]
                caps = decode_cap_hex(hex_val)
                label = {
                    "CapInh": "Inheritable",
                    "CapPrm": "Permitted",
                    "CapEff": "Effective",
                    "CapBnd": "Bounding",
                    "CapAmb": "Ambient",
                }.get(field, field)

                print(f"\n    {label} ({field}): 0x{hex_val}")
                if caps:
                    # Print in columns
                    for i in range(0, len(caps), 3):
                        chunk = caps[i:i+3]
                        print(f"      {', '.join(chunk)}")
                else:
                    print(f"      (none)")

        # Check if we can use capsh
        print(f"\n  [4b] Attempting capsh --print:")
        print(f"  " + "-" * 60)
        try:
            result = subprocess.run(
                ["capsh", "--print"],
                capture_output=True, text=True, timeout=5,
            )
            if result.returncode == 0:
                for line in result.stdout.strip().split("\n")[:15]:
                    print(f"    {line}")
            else:
                print(f"    capsh not available: {result.stderr.strip()[:80]}")
        except (FileNotFoundError, subprocess.TimeoutExpired):
            print("    capsh not found (install libcap2-bin)")

    elif IS_MACOS:
        print(f"\n  macOS uses entitlements instead of Linux capabilities.")
        print(f"  " + "-" * 60)

        print(f"""
  macOS Entitlement Model:
  +---------------------------------+------------------------------------+
  | Entitlement                     | Linux Capability Equivalent        |
  +---------------------------------+------------------------------------+
  | com.apple.security.network.server | CAP_NET_BIND_SERVICE            |
  | com.apple.security.network.client | (implicit in Linux)             |
  | com.apple.security.device.audio  | CAP_SYS_RAWIO (audio devices)   |
  | com.apple.security.cs.debugger   | CAP_SYS_PTRACE                  |
  | com.apple.security.cs.allow-jit  | (no equivalent, JIT mapping)    |
  | com.apple.security.hypervisor    | (no equivalent, HV framework)   |
  +---------------------------------+------------------------------------+

  Checking current process codesigning info:""")

        try:
            # Check if our Python binary has entitlements
            python_path = sys.executable
            result = subprocess.run(
                ["codesign", "-d", "--entitlements", "-", python_path],
                capture_output=True, text=True, timeout=5,
            )
            if result.returncode == 0 and result.stdout.strip():
                print(f"    Entitlements for {python_path}:")
                for line in result.stdout.strip().split("\n")[:10]:
                    print(f"      {line}")
            elif result.stderr:
                print(f"    {result.stderr.strip()[:100]}")
            else:
                print(f"    No entitlements found for {python_path}")
        except (FileNotFoundError, subprocess.TimeoutExpired):
            print("    codesign command not available")

    # Show HFT capability requirements regardless of platform
    print(f"""
  [4c] HFT Container Capability Requirements:
  {'-' * 60}
  Minimal capability set for a trading engine container:

    docker run \\
      --cap-drop=ALL \\                    # Start with nothing
      --cap-add=SYS_NICE \\               # SCHED_FIFO, nice -20
      --cap-add=IPC_LOCK \\               # mlockall(), no page faults
      --cap-add=NET_RAW \\                # Raw sockets for kernel bypass
      --cap-add=NET_BIND_SERVICE \\       # Bind to port 80/443
      --cpuset-cpus=4-7 \\               # Pin to specific cores
      --memory=32g \\                     # Hard memory limit
      --ulimit memlock=-1:-1 \\           # Unlimited locked memory
      --privileged=false \\               # Never use --privileged!
      trading-engine:latest

  Why --privileged is DANGEROUS:
    --privileged grants ALL capabilities + disables seccomp + disables
    AppArmor + gives access to ALL devices. An attacker inside a
    privileged container can:
      1. Mount the host filesystem
      2. Load kernel modules
      3. Reboot the host
      4. Access other containers' data
    NEVER use --privileged in production. Enumerate exact capabilities.
    """)

    print()


# =============================================================================
# DEMO 5: Overlay Filesystem & Container Image Layers
# =============================================================================

def demo_5_overlay_filesystem():
    """
    Demonstrate the OverlayFS concept by creating a simulated layered
    filesystem and showing how copy-on-write works.

    On Linux, we attempt to create a real overlay mount if we have root.
    Otherwise, we simulate the behavior to illustrate the concept.
    """
    print("=" * 70)
    print("DEMO 5: Overlay Filesystem & Container Layers")
    print("=" * 70)

    import tempfile
    import shutil

    # Create a temporary directory structure simulating overlay layers
    tmpdir = tempfile.mkdtemp(prefix="overlay_demo_")

    try:
        # Create layer directories
        lower1 = os.path.join(tmpdir, "lower1")  # Base OS layer
        lower2 = os.path.join(tmpdir, "lower2")  # Dependencies layer
        upper = os.path.join(tmpdir, "upper")     # Writable layer
        work = os.path.join(tmpdir, "work")       # OverlayFS workdir
        merged = os.path.join(tmpdir, "merged")   # Merged view

        for d in [lower1, lower2, upper, work, merged]:
            os.makedirs(d)

        # Populate lower1 (base OS layer)
        base_files = {
            "etc/os-release": 'NAME="Ubuntu"\nVERSION="22.04"',
            "usr/lib/libc.so": "(binary: glibc 2.35)",
            "usr/lib/libpthread.so": "(binary: pthread)",
            "bin/sh": "(binary: shell)",
        }
        for path, content in base_files.items():
            full_path = os.path.join(lower1, path)
            os.makedirs(os.path.dirname(full_path), exist_ok=True)
            with open(full_path, "w") as f:
                f.write(content)

        # Populate lower2 (application dependencies)
        dep_files = {
            "usr/lib/libboost_system.so": "(binary: boost 1.81)",
            "usr/lib/libzmq.so": "(binary: zeromq 4.3)",
            "etc/trading.conf": "exchange=CME\nprotocol=FIX\nport=9876",
        }
        for path, content in dep_files.items():
            full_path = os.path.join(lower2, path)
            os.makedirs(os.path.dirname(full_path), exist_ok=True)
            with open(full_path, "w") as f:
                f.write(content)

        print(f"\n  [5a] Simulated Container Image Layers:")
        print(f"  " + "-" * 60)

        def list_tree(base_path, label):
            print(f"\n    {label}:")
            for root, dirs, files in os.walk(base_path):
                level = root.replace(base_path, "").count(os.sep)
                indent = "    " + "  " * (level + 1)
                dirname = os.path.basename(root)
                if level > 0:
                    print(f"{indent}{dirname}/")
                for f in sorted(files):
                    full = os.path.join(root, f)
                    size = os.path.getsize(full)
                    print(f"{indent}  {f} ({size}B)")

        list_tree(lower1, "Layer 1 (base OS -- read-only)")
        list_tree(lower2, "Layer 2 (dependencies -- read-only)")

        # Simulate merged view
        print(f"\n    Merged View (what the container sees):")
        all_files = {}

        # Lower layers first (lower1 is base)
        for layer_name, layer_path in [("lower1", lower1), ("lower2", lower2)]:
            for root, dirs, files in os.walk(layer_path):
                for f in files:
                    rel_path = os.path.relpath(
                        os.path.join(root, f), layer_path)
                    all_files[rel_path] = layer_name

        print(f"    {'File Path':<35} {'Source Layer':<15}")
        print(f"    {'-'*35} {'-'*15}")
        for path, layer in sorted(all_files.items()):
            print(f"    {path:<35} {layer:<15}")

        # Simulate copy-on-write
        print(f"\n  [5b] Copy-on-Write Simulation:")
        print(f"  " + "-" * 60)

        # "Writing" to a file triggers copy-up
        config_path = "etc/trading.conf"
        original_content = dep_files.get(config_path, "")

        # Simulate modifying the config in the upper (writable) layer
        upper_config = os.path.join(upper, config_path)
        os.makedirs(os.path.dirname(upper_config), exist_ok=True)
        new_content = (
            "exchange=CME\nprotocol=FIX\nport=9876\n"
            "latency_target_us=5\nkernel_bypass=true"
        )
        with open(upper_config, "w") as f:
            f.write(new_content)

        print(f"\n    Modifying {config_path} inside container:")
        print(f"    Original (in lower2): {repr(original_content[:50])}...")
        print(f"    Modified (in upper):  {repr(new_content[:50])}...")
        print(f"\n    Lower layer is UNCHANGED (read-only).")
        print(f"    Modified version exists only in the upper (writable) layer.")
        print(f"    This is Copy-on-Write: the first write copies the file up.")

        # Simulate file deletion with whiteout
        print(f"\n  [5c] Whiteout Files (deletion in overlay):")
        print(f"  " + "-" * 60)
        print(f"""
    When you delete a file from a lower layer, OverlayFS creates a
    "whiteout" entry in the upper layer -- a character device with
    major/minor 0/0. This hides the lower file without modifying it.

    Example:
      rm /usr/lib/libpthread.so
      --> Creates whiteout: upper/usr/lib/libpthread.so (c 0 0)
      --> lower1/usr/lib/libpthread.so still exists, just hidden

    For directories, an "opaque" xattr is set:
      trusted.overlay.opaque = "y"
        """)

        # Show real overlay mount command
        print(f"  [5d] Real OverlayFS Mount Command:")
        print(f"  " + "-" * 60)
        print(f"""
    # Mount an overlay filesystem (requires root on Linux):
    mount -t overlay overlay \\
        -o lowerdir={lower2}:{lower1},\\
           upperdir={upper},\\
           workdir={work} \\
        {merged}

    # Docker equivalent (automatic via storage driver):
    # Each docker image layer becomes a lowerdir
    # The container's writable layer is upperdir
    # docker inspect <container> shows the mount options

    HFT NOTE: OverlayFS adds ~1-5us latency on copy-up operations.
    For hot-path data, use:
      - tmpfs (in-memory, zero overhead)
      - bind mounts (direct host filesystem access)
      - /dev/hugepages (huge page backed storage)
    Reserve overlay for read-only image content (binaries, libraries).
        """)

        # Try real overlay mount on Linux
        if IS_LINUX and os.geteuid() == 0:
            print(f"  [5e] Attempting real OverlayFS mount (we have root):")
            print(f"  " + "-" * 60)
            try:
                mount_cmd = (
                    f"mount -t overlay overlay "
                    f"-o lowerdir={lower2}:{lower1},"
                    f"upperdir={upper},workdir={work} {merged}"
                )
                result = subprocess.run(
                    mount_cmd.split(),
                    capture_output=True, text=True, timeout=5,
                )
                if result.returncode == 0:
                    print(f"    Overlay mounted at {merged}")
                    list_tree(merged, "Merged overlay (real mount)")
                    subprocess.run(["umount", merged], timeout=5)
                    print(f"    Overlay unmounted.")
                else:
                    print(f"    Mount failed: {result.stderr.strip()}")
            except (OSError, subprocess.TimeoutExpired) as e:
                print(f"    Error: {e}")

    finally:
        # Cleanup
        shutil.rmtree(tmpdir, ignore_errors=True)

    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("  DAY 74: CONTAINERS & ISOLATION")
    print(f"  Platform: {platform.system()} {platform.machine()}")
    print(f"  Python:   {sys.version.split()[0]}")
    print(f"  UID:      {os.getuid()}  "
          f"({'root' if os.getuid() == 0 else 'unprivileged'})")
    print("=" * 70)

    demos = [
        ("Demo 1: Explore Namespaces", demo_1_explore_namespaces),
        ("Demo 2: Namespace Isolation (unshare)", demo_2_unshare_namespaces),
        ("Demo 3: Seccomp Filtering", demo_3_seccomp_simulation),
        ("Demo 4: Capabilities", demo_4_capabilities),
        ("Demo 5: Overlay Filesystem", demo_5_overlay_filesystem),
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
  1. CONTAINERS ARE NOT VMs: A container is just a process with separate
     namespaces and cgroup limits. It shares the host kernel, so CPU and
     memory access is identical to bare metal -- zero virtualization tax.

  2. NAMESPACES = ISOLATION: PID, NET, MNT, UTS, IPC, USER, CGROUP, TIME.
     Each isolates one resource class. Created via clone()/unshare(),
     joined via setns(). The /proc/[pid]/ns/ directory shows membership.

  3. SECCOMP = SYSCALL FIREWALL: BPF filters inspect every syscall and
     decide ALLOW/KILL/ERRNO. Docker blocks ~44 dangerous syscalls by
     default. HFT firms use allowlists of ~30-40 needed syscalls.
     Overhead is <10ns per syscall (JIT-compiled BPF).

  4. CAPABILITIES REPLACE ROOT: Never use --privileged. Drop ALL caps
     and add back only what is needed: SYS_NICE (RT scheduling),
     IPC_LOCK (mlockall), NET_RAW (kernel bypass), NET_BIND_SERVICE.

  5. OVERLAYFS = LAYERED COPY-ON-WRITE FS: Reads are zero-copy from
     lower layers. Writes trigger copy-up to the upper layer. Deletes
     create whiteout files. Avoid for hot-path data -- use tmpfs or
     bind mounts instead.

  6. HFT CONTAINER RECIPE: CPU pinning (cpuset cgroup), NUMA binding,
     mlockall + huge pages, kernel bypass device passthrough (SR-IOV),
     SCHED_FIFO with CAP_SYS_NICE, minimal seccomp allowlist, no overlay
     on the hot path, static binaries, IRQ affinity tuned.

  7. CONTAINER DETECTION: Check /proc/1/ns/* vs /proc/self/ns/* for
     different inodes, /.dockerenv, /run/.containerenv, or cgroup
     paths containing "docker" or "containerd".
""")


# =============================================================================
# FURTHER READING
# =============================================================================
# - LWN: "Namespaces in operation" (article index) — Kerrisk's 7-part series
#   walking each namespace type (PID, NET, MNT, UTS, IPC, USER) with the
#   clone/unshare/setns API from Section 1 — https://lwn.net/Articles/766124/
# - LWN: "A seccomp overview" — the seccomp modes, BPF filter actions
#   (ALLOW/KILL/ERRNO/TRAP), and the /proc/PID/status Seccomp field used in
#   Section 2 — https://lwn.net/Articles/656307/
# - Linux kernel docs: Seccomp BPF — the sock_filter program structure,
#   SECCOMP_RET_* actions, and PR_SET_NO_NEW_PRIVS shown in Demo 3's C code
#   — https://docs.kernel.org/userspace-api/seccomp_filter.html
# - capabilities(7) — the full per-process capability model (Effective/
#   Permitted/Inheritable/Bounding/Ambient sets) behind Section 3 —
#   https://man7.org/linux/man-pages/man7/capabilities.7.html
# =============================================================================
