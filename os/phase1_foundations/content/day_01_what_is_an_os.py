"""
Day 1: What Is an Operating System?
====================================

Topics Covered:
    1. The OS as Hardware Abstraction & Resource Manager
    2. Kernel vs Userspace — The Great Divide
    3. Protection Rings (Ring 0-3) and CPU Privilege Levels
    4. System Calls — The Controlled Gateway
    5. Monolithic vs Microkernel Architecture
    6. HFT Angle — Why Kernel Bypass Exists

=============================================================================
SECTION 1: WHAT IS AN OPERATING SYSTEM?
=============================================================================

An operating system is the software layer between hardware and applications.
It has two fundamental jobs:

    1. ABSTRACTION  — Hide hardware complexity behind clean interfaces.
                      A program calls write() without knowing whether the
                      destination is an NVMe SSD, a spinning disk, or a
                      network-attached block device.

    2. MULTIPLEXING — Arbitrate access to shared resources (CPU, memory,
                      I/O devices) among competing processes, enforcing
                      isolation and fairness.

For HFT, this abstraction is both a blessing and a curse. The OS gives us
portability and safety, but every layer of abstraction adds latency. When
nanoseconds matter, firms like HRT and Jump Trading invest heavily in
*removing* OS layers from the critical path.

    ┌─────────────────────────────────────────────────────────┐
    │                    USER APPLICATIONS                     │
    │  (Trading engine, Market data handler, Risk system)      │
    ├─────────────────────────────────────────────────────────┤
    │              SYSTEM LIBRARIES (libc, libm)               │
    │          write() → wraps syscall instruction              │
    ├──────────────────── SYSCALL BOUNDARY ───────────────────┤
    │                                                          │
    │                   OPERATING SYSTEM KERNEL                 │
    │                                                          │
    │  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌────────┐  │
    │  │ Process  │  │  Memory  │  │   File   │  │Network │  │
    │  │ Scheduler│  │  Manager │  │  System  │  │ Stack  │  │
    │  └──────────┘  └──────────┘  └──────────┘  └────────┘  │
    │                                                          │
    ├─────────────────────────────────────────────────────────┤
    │                   HARDWARE (CPU, RAM, NIC, Disk)          │
    └─────────────────────────────────────────────────────────┘

INTERVIEW: Q: "What are the two main responsibilities of an OS?"
           A: "Abstraction and multiplexing. Abstraction hides hardware
              complexity behind uniform interfaces (e.g., the VFS layer
              lets you use the same read/write calls regardless of the
              underlying filesystem or device). Multiplexing shares finite
              hardware resources — CPU time, physical memory, I/O bandwidth
              — among competing processes while enforcing isolation so one
              process cannot corrupt another. The scheduler multiplexes the
              CPU, the VMM multiplexes physical memory via page tables, and
              the I/O subsystem multiplexes devices."

=============================================================================
SECTION 2: KERNEL VS USERSPACE — THE GREAT DIVIDE
=============================================================================

Modern CPUs enforce a hardware-level split between privileged and
unprivileged code:

    USERSPACE (Ring 3 / EL0)
    ─────────────────────────
    - Where normal applications run
    - Cannot execute privileged instructions (IN/OUT, HLT, MOV CR3)
    - Cannot access physical memory directly
    - Cannot touch I/O ports or device registers
    - Has a VIRTUAL address space (illusion of owning all memory)

    KERNEL SPACE (Ring 0 / EL1)
    ─────────────────────────────
    - Where the OS kernel runs
    - Full access to all CPU instructions
    - Direct access to physical memory and devices
    - Manages page tables, interrupts, and I/O
    - A bug here crashes the entire system (kernel panic / BSOD)

The boundary is enforced by the CPU's MMU (Memory Management Unit). When a
userspace program tries to access kernel memory, the MMU triggers a page
fault, and the kernel terminates the offending process with SIGSEGV.

    Virtual Address Space of a Process (simplified, 64-bit):
    ┌───────────────────────────────────┐  0xFFFF_FFFF_FFFF_FFFF
    │                                   │
    │         KERNEL SPACE              │  ← Mapped into every process
    │   (same physical pages in all     │    but inaccessible from Ring 3
    │    processes — shared mapping)     │
    │                                   │
    ├───────────────────────────────────┤  0xFFFF_8000_0000_0000 (typical)
    │                                   │
    │                                   │
    │         USER SPACE                │
    │                                   │
    │  ┌─────────────┐                  │
    │  │    Stack     │ ← grows down    │
    │  ├─────────────┤                  │
    │  │     ...      │                 │
    │  ├─────────────┤                  │
    │  │    Heap      │ ← grows up      │
    │  ├─────────────┤                  │
    │  │    BSS       │                 │
    │  ├─────────────┤                  │
    │  │    Data      │                 │
    │  ├─────────────┤                  │
    │  │    Text      │ ← code segment  │
    │  └─────────────┘                  │
    │                                   │
    └───────────────────────────────────┘  0x0000_0000_0000_0000

INTERVIEW: Q: "Why is the kernel mapped into every process's address space?"
           A: "Performance. When a syscall occurs, the CPU switches from
              Ring 3 to Ring 0, but it does NOT switch page tables (CR3).
              The kernel is already mapped in the upper half of the virtual
              address space, so the transition is just a privilege level
              change — no TLB flush, no CR3 reload. This makes syscalls
              fast. Note: after Meltdown (2018), KPTI/KAISER was introduced
              to UNMAP kernel pages from userspace, adding a CR3 switch on
              every syscall — roughly 5-30% overhead. For HFT, this made
              kernel bypass even more attractive."

=============================================================================
SECTION 3: PROTECTION RINGS
=============================================================================

x86 CPUs implement 4 privilege rings, though most OSes use only Ring 0 and
Ring 3:

              ┌─────────────────────────────────┐
              │          RING 3 (User)           │
              │   Applications, libraries        │
              │  ┌───────────────────────────┐  │
              │  │       RING 2 (unused)      │  │
              │  │  ┌─────────────────────┐  │  │
              │  │  │    RING 1 (unused)   │  │  │
              │  │  │  ┌───────────────┐  │  │  │
              │  │  │  │   RING 0      │  │  │  │
              │  │  │  │   (Kernel)    │  │  │  │
              │  │  │  │              │  │  │  │
              │  │  │  └───────────────┘  │  │  │
              │  │  └─────────────────────┘  │  │
              │  └───────────────────────────┘  │
              └─────────────────────────────────┘

    Ring 0 — Kernel mode. Full hardware access. OS kernel lives here.
    Ring 1 — Intended for device drivers (rarely used in practice).
    Ring 2 — Intended for device drivers (rarely used in practice).
    Ring 3 — User mode. Applications run here. Most instructions allowed,
             but privileged ops (I/O, interrupt control, page table
             manipulation) are trapped.

    ARM equivalent (AArch64):
        EL0 — User applications (= Ring 3)
        EL1 — OS Kernel (= Ring 0)
        EL2 — Hypervisor
        EL3 — Secure Monitor (TrustZone)

    Why only 2 rings in practice?
    Rings 1 and 2 were designed for a layered OS model that never gained
    traction. Using just Ring 0 and Ring 3 simplifies the OS, and hardware
    virtualization (VT-x) later provided a better mechanism for isolation
    than intermediate rings.

    HFT relevance: Ring -1 (SMM) and Ring -2 (Intel ME) exist below Ring 0.
    Hypervisors run at Ring -1 (VMX root mode). In HFT, bare-metal is
    preferred over VMs to avoid the hypervisor's additional layer.

INTERVIEW: Q: "What happens when a Ring 3 process executes a privileged
              instruction like HLT or writes to a control register?"
           A: "The CPU raises a General Protection Fault (#GP, interrupt 13).
              The kernel's interrupt handler receives control and typically
              delivers SIGILL (illegal instruction) or SIGSEGV to the
              process, terminating it. This is the hardware enforcement of
              privilege separation — the CPU itself prevents unprivileged
              code from performing dangerous operations. The Current
              Privilege Level (CPL) is stored in the low 2 bits of the CS
              register; the CPU checks CPL against the Descriptor Privilege
              Level (DPL) before executing any privileged instruction."

=============================================================================
SECTION 4: SYSTEM CALLS — THE CONTROLLED GATEWAY
=============================================================================

A system call is the ONLY legitimate way for userspace to request kernel
services. The flow on x86-64 Linux:

    User Program          libc             CPU              Kernel
    ────────────     ─────────────    ──────────────    ──────────────
    write(fd,buf,n)
         │
         └──────────► glibc write()
                          │
                          │  mov rax, 1     ; syscall number (SYS_write)
                          │  mov rdi, fd    ; arg1
                          │  mov rsi, buf   ; arg2
                          │  mov rdx, n     ; arg3
                          │  syscall        ; trigger Ring 0 transition
                          │       │
                          │       └─────────► MSR_LSTAR → entry_SYSCALL_64
                          │                        │
                          │                        │  save registers
                          │                        │  look up sys_call_table[rax]
                          │                        │  call sys_write()
                          │                        │  ┌──────────────────┐
                          │                        │  │ VFS → filesystem │
                          │                        │  │ → block layer    │
                          │                        │  │ → device driver  │
                          │                        │  └──────────────────┘
                          │                        │  restore registers
                          │                        │  sysretq
                          │                   ◄────┘
                     ◄────┘
         ◄───────────┘
    (return value in rax)

    macOS uses a different syscall convention:
    - Mach traps:  syscall numbers with 0x1000000 offset
    - BSD traps:   syscall numbers with 0x2000000 offset
    - Example: SYS_write on macOS = 0x2000004

    Cost of a syscall (approximate, modern hardware):
    ┌────────────────────────────────┬───────────────────┐
    │ Operation                      │ Cycles / Time     │
    ├────────────────────────────────┼───────────────────┤
    │ Function call (same ring)      │ ~2-5 ns           │
    │ syscall (no KPTI)              │ ~100-200 ns       │
    │ syscall (with KPTI)            │ ~300-800 ns       │
    │ Full context switch            │ ~1-10 us          │
    │ Network round trip (localhost) │ ~10-50 us         │
    │ Network round trip (exchange)  │ ~1-100 us         │
    └────────────────────────────────┴───────────────────┘

    For an HFT system processing 10 million messages/second, each
    unnecessary syscall at 200ns costs 2 SECONDS of cumulative latency
    per second — clearly impossible. This is why kernel bypass (DPDK,
    Solarflare OpenOnload, Mellanox VMA) exists: it maps NIC memory
    directly into userspace, eliminating syscalls from the hot path.

INTERVIEW: Q: "Explain the difference between a system call and a library
              call. Why is printf() not a syscall?"
           A: "A library call is a normal function call within the same
              privilege ring — no CPU mode switch occurs. printf() is a
              libc function that formats a string in userspace (Ring 3),
              then calls write() which IS a syscall wrapper. printf() may
              buffer output and batch multiple format operations into a
              single write() syscall. The distinction matters for
              performance: printf() itself costs ~100ns for formatting,
              but the underlying write() syscall costs ~200-800ns for the
              Ring 3→0→3 transition. In HFT, we avoid printf() in the hot
              path entirely, using lock-free binary logging instead."

=============================================================================
SECTION 5: MONOLITHIC VS MICROKERNEL ARCHITECTURE
=============================================================================

    MONOLITHIC KERNEL (Linux, FreeBSD, macOS/XNU hybrid):
    ┌─────────────────────────────────────────────────────┐
    │                    USER SPACE                        │
    │  ┌─────┐  ┌─────┐  ┌─────┐  ┌─────┐               │
    │  │App 1│  │App 2│  │App 3│  │App 4│               │
    │  └──┬──┘  └──┬──┘  └──┬──┘  └──┬──┘               │
    ├─────┼────────┼────────┼────────┼────────────────────┤
    │     └────────┴────────┴────────┘   KERNEL SPACE     │
    │  ┌─────────────────────────────────────────────┐    │
    │  │  Process Mgmt │ Memory Mgmt │ VFS │ Network │    │
    │  │  Device Drivers │ IPC │ Security │ Scheduler│    │
    │  │  File Systems (ext4, XFS, btrfs, ...)       │    │
    │  │  Network Protocols (TCP/IP, UDP, ...)       │    │
    │  │  ALL IN ONE ADDRESS SPACE (Ring 0)          │    │
    │  └─────────────────────────────────────────────┘    │
    │                    HARDWARE                          │
    └─────────────────────────────────────────────────────┘

    + Fast: no IPC overhead between kernel components
    + Direct function calls between subsystems
    - One buggy driver can crash the entire kernel
    - Large trusted computing base (TCB)

    MICROKERNEL (QNX, MINIX 3, seL4, L4):
    ┌─────────────────────────────────────────────────────┐
    │                    USER SPACE                        │
    │  ┌─────┐  ┌──────┐  ┌──────┐  ┌────────┐          │
    │  │App 1│  │FS Srv│  │Net   │  │Device  │          │
    │  │     │  │      │  │Srv   │  │Driver  │          │
    │  └──┬──┘  └──┬───┘  └──┬───┘  └───┬────┘          │
    │     │   IPC   │   IPC   │   IPC    │               │
    ├─────┼────────┼─────────┼──────────┼────────────────┤
    │     └────────┴─────────┴──────────┘ KERNEL SPACE   │
    │  ┌─────────────────────────────────────────────┐   │
    │  │  IPC │ Scheduling │ Basic Memory Mgmt       │   │
    │  │  MINIMAL KERNEL (~10K-50K lines of code)    │   │
    │  └─────────────────────────────────────────────┘   │
    │                    HARDWARE                         │
    └─────────────────────────────────────────────────────┘

    + Fault isolation: a crashed driver doesn't take down the kernel
    + Small TCB → formally verifiable (seL4 is proven correct)
    + Hot-swappable services (restart FS server without reboot)
    - IPC overhead: every driver/service call requires message passing
    - 2-10x slower for I/O-heavy workloads due to context switches
    - More complex programming model

    macOS/XNU is a HYBRID:
    - Mach microkernel core (IPC, virtual memory, scheduling)
    - BSD monolithic layer on top (VFS, networking, POSIX)
    - Runs both in Ring 0 — so it gets none of the microkernel's
      fault-isolation benefits but inherits Mach's IPC primitives

    HFT perspective: Monolithic kernels (Linux) dominate in HFT because
    the IPC overhead of microkernels is unacceptable. However, even Linux's
    monolithic kernel is bypassed for the hot path — kernel bypass gives
    microkernel-like isolation (NIC talks directly to userspace) with zero
    IPC overhead.

=============================================================================
SECTION 6: HFT — WHY KERNEL BYPASS EXISTS
=============================================================================

    Traditional network path (each arrow = syscall or context switch):

    NIC → IRQ → Kernel driver → sk_buff → TCP/IP stack → socket buffer
        → copy_to_user → wake process → read() returns → application

    Latency: 5-50 microseconds per packet

    Kernel bypass path (DPDK / OpenOnload / ef_vi):

    NIC → DMA directly into userspace ring buffer → application polls

    Latency: 0.5-2 microseconds per packet

    The kernel is eliminated from the data path entirely. The NIC's
    memory-mapped I/O (MMIO) registers are mapped into the process's
    virtual address space. The application polls the ring buffer in a
    busy loop (100% CPU) — no interrupts, no syscalls, no context
    switches.

    ┌──────────────────────────────────────────────────┐
    │  TRADITIONAL PATH          KERNEL BYPASS PATH    │
    │                                                  │
    │  Application               Application           │
    │      │  ↑                     │  ↑               │
    │      │  │ read()/recv()       │  │ poll ring     │
    │      ↓  │                     │  │ buffer        │
    │  ─── SYSCALL ───              │  │ (no syscall)  │
    │      │  ↑                     │  │               │
    │  TCP/IP Stack                 │  │               │
    │      │  ↑                     │  │               │
    │  Driver (Ring 0)              │  │               │
    │      │  ↑                     ↓  │               │
    │  ─── HARDWARE ───         ─── HARDWARE ───       │
    │      NIC                      NIC                │
    │                          (DMA to userspace)      │
    └──────────────────────────────────────────────────┘

INTERVIEW: Q: "Why do HFT firms use kernel bypass instead of optimizing
              the kernel network stack?"
           A: "Three reasons. First, even a perfectly optimized kernel path
              still requires at least one syscall (recv/recvmsg) per
              message, costing 200-800ns. At millions of messages per
              second, this is unacceptable. Second, the kernel's interrupt-
              driven model introduces jitter — an interrupt can arrive
              during a critical computation. Kernel bypass uses polling,
              which has deterministic latency. Third, the kernel must handle
              the general case (fairness, security, multi-tenancy), but an
              HFT system is a single-purpose appliance — we can strip away
              all generality for raw speed. Firms use Solarflare/AMD
              OpenOnload, Mellanox VMA, or raw DPDK to map NIC queues
              directly into userspace."
"""

import os
import sys
import time
import platform
import subprocess
import struct
import ctypes
import ctypes.util

# =============================================================================
# DEMO 1: Userspace Process Info & Syscall Overhead Measurement
# =============================================================================

def demo_1_syscall_overhead():
    """Demonstrate that we run in userspace and measure syscall cost."""
    print("=" * 60)
    print("DEMO 1: Userspace Execution & Syscall Overhead")
    print("=" * 60)

    # --- Show that we are a userspace process ---
    pid = os.getpid()
    ppid = os.getppid()
    uid = os.getuid()
    print(f"\n  Process ID (PID):  {pid}")
    print(f"  Parent PID (PPID): {ppid}")
    print(f"  User ID (UID):     {uid}")
    print(f"  Platform:          {platform.system()} {platform.machine()}")
    print(f"  Python:            {sys.executable}")

    # --- Measure syscall overhead ---
    # getpid() is the cheapest syscall — it returns a cached value in
    # glibc on Linux, but on macOS it's a real Mach trap every time.
    # We use os.getuid() as a more reliable syscall that isn't cached.
    print("\n  Measuring syscall overhead (os.getuid() x 100,000)...")
    print("  This is a real syscall: getuid(2) transitions Ring 3 -> Ring 0 -> Ring 3")

    # Warm up
    for _ in range(1000):
        os.getuid()

    iterations = 100_000
    start = time.perf_counter_ns()
    for _ in range(iterations):
        os.getuid()
    elapsed_ns = time.perf_counter_ns() - start

    per_call_ns = elapsed_ns / iterations
    print(f"\n  Total time:       {elapsed_ns / 1_000_000:.2f} ms")
    print(f"  Per syscall:      {per_call_ns:.1f} ns")
    print(f"  Syscalls/second:  {1_000_000_000 / per_call_ns:,.0f}")

    # --- Compare with a pure userspace operation (no syscall) ---
    print("\n  Comparing with pure userspace operation (dict lookup x 100,000)...")
    d = {i: i for i in range(100)}

    start = time.perf_counter_ns()
    for _ in range(iterations):
        _ = d[42]
    elapsed_userspace_ns = time.perf_counter_ns() - start

    per_lookup_ns = elapsed_userspace_ns / iterations
    print(f"  Per dict lookup:  {per_lookup_ns:.1f} ns")
    print(f"  Syscall overhead: {per_call_ns / max(per_lookup_ns, 0.1):.1f}x slower than userspace op")

    print("\n  KEY INSIGHT: Even the cheapest syscall (getuid) costs")
    print("  significantly more than a userspace operation due to the")
    print("  Ring 3 -> Ring 0 -> Ring 3 transition.")
    print("  In HFT, this is why kernel bypass eliminates syscalls")
    print("  from the critical trading path.\n")


# =============================================================================
# DEMO 2: Process Memory Map & Kernel Info (macOS compatible)
# =============================================================================

def demo_2_process_info():
    """Explore process memory layout using OS-specific tools."""
    print("=" * 60)
    print("DEMO 2: Process Memory Map & System Info")
    print("=" * 60)

    system = platform.system()

    if system == "Darwin":
        # --- macOS: use vmmap and sysctl ---
        print("\n  [macOS detected — using vmmap and sysctl]\n")

        print("  --- Kernel Information ---")
        try:
            sysctl_keys = ["kern.ostype", "kern.osrelease", "hw.machine",
                           "hw.ncpu", "hw.memsize"]
            vals = {}
            for key in sysctl_keys:
                vals[key] = subprocess.check_output(
                    ["sysctl", "-n", key], text=True).strip()
            print(f"  Kernel:  {vals['kern.ostype']} {vals['kern.osrelease']}")
            print(f"  Machine: {vals['hw.machine']} | CPUs: {vals['hw.ncpu']}"
                  f" | RAM: {int(vals['hw.memsize']) / (1024**3):.1f} GB")
        except (subprocess.CalledProcessError, FileNotFoundError) as e:
            print(f"  [Could not query sysctl: {e}]")

        print("\n  --- Memory Regions (vmmap summary) ---")
        try:
            result = subprocess.run(
                ["vmmap", "--summary", str(os.getpid())],
                capture_output=True, text=True, timeout=10)
            lines = [l.strip() for l in (result.stdout + result.stderr).split("\n")
                     if l.strip() and not l.strip().startswith("==")]
            for line in lines[:12]:
                print(f"  {line}")
            if len(lines) > 12:
                print("  ... (truncated)")
            if not lines:
                _show_basic_memory_info()
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired,
                FileNotFoundError):
            print("  [vmmap not available, showing basic info]")
            _show_basic_memory_info()

    elif system == "Linux":
        # --- Linux: use /proc filesystem ---
        print("\n  [Linux detected — using /proc filesystem]\n")

        print("  --- /proc/self/status (excerpt) ---")
        try:
            with open("/proc/self/status", "r") as f:
                for line in f:
                    key = line.split(":")[0]
                    if key in ("Name", "Pid", "PPid", "Uid", "VmSize",
                               "VmRSS", "VmPeak", "Threads", "State"):
                        print(f"  {line.strip()}")
        except FileNotFoundError:
            print("  [/proc/self/status not available]")

        print("\n  --- /proc/self/maps (first 10 regions) ---")
        try:
            with open("/proc/self/maps", "r") as f:
                for i, line in enumerate(f):
                    if i >= 10:
                        print("  ... (truncated)")
                        break
                    print(f"  {line.strip()}")
        except FileNotFoundError:
            print("  [/proc/self/maps not available]")
    else:
        print(f"\n  [Unsupported platform: {system}]")
        _show_basic_memory_info()

    print()


def _show_basic_memory_info():
    """Fallback: show basic memory info using ctypes."""
    print("  --- Basic Memory Layout (Python-level) ---")
    import sys as _sys

    # Show addresses of key Python objects to demonstrate virtual memory layout
    code_obj = demo_2_process_info.__code__
    stack_var = 42
    heap_obj = [1, 2, 3]

    print(f"  Code segment (function code): 0x{id(code_obj):016x}")
    print(f"  Stack-ish (local int):        0x{id(stack_var):016x}")
    print(f"  Heap (list object):           0x{id(heap_obj):016x}")
    print(f"  Python interpreter:           0x{id(_sys):016x}")
    print(f"  sys.executable:               {_sys.executable}")


# =============================================================================
# DEMO 3: Monolithic vs Microkernel — Visual Comparison
# =============================================================================

def demo_3_kernel_architectures():
    """Visually compare monolithic, microkernel, and hybrid architectures."""
    print("=" * 60)
    print("DEMO 3: Kernel Architecture Comparison")
    print("=" * 60)

    # Architecture comparison: what lives in Ring 0 vs Ring 3
    archs = [
        ("MONOLITHIC (Linux)", 11, 2, 0, "30M+",
         "Linux, FreeBSD, OpenBSD",
         ["Scheduler", "VMM", "VFS", "ext4/XFS", "TCP/IP", "Netfilter",
          "Drivers", "Syscall Interface", "SELinux", "Block I/O", "Crypto"]),
        ("MICROKERNEL (QNX/seL4)", 3, 6, 4, "10K-50K",
         "QNX, MINIX 3, seL4, GNU Hurd",
         ["IPC", "Scheduling", "Address Space Mgmt"]),
        ("HYBRID (macOS XNU)", 5, 3, 1, "~8M",
         "macOS, iOS, Windows NT",
         ["Mach IPC & VM", "BSD VFS & Net", "IOKit", "Process Mgmt", "Sandbox"]),
    ]

    for name, n_kern, n_user, ipc_hops, loc, examples, kern_list in archs:
        print(f"\n  {'─' * 56}")
        print(f"  {name}")
        print(f"  {'─' * 56}")
        print(f"  Ring 0: {', '.join(kern_list)}")
        print(f"  Kernel components: {n_kern} | Userspace: {n_user}")
        print(f"  IPC hops per file read: {ipc_hops} | LoC: {loc}")
        print(f"  Examples: {examples}")

    # --- Simulate IPC overhead difference ---
    print(f"\n  {'─' * 56}")
    print("  SIMULATED IPC OVERHEAD COMPARISON")
    print(f"  {'─' * 56}")
    print("\n  Simulating a 'file read' operation path...\n")

    def simulate_monolithic_read():
        """Monolithic: single syscall, kernel handles everything internally."""
        # Simulates: app -> syscall -> VFS -> FS -> block -> return
        start = time.perf_counter_ns()
        # One syscall boundary crossing
        os.getpid()  # simulate the single syscall cost
        elapsed = time.perf_counter_ns() - start
        return elapsed

    def simulate_microkernel_read():
        """Microkernel: multiple IPC messages between servers."""
        start = time.perf_counter_ns()
        # Simulates: app -> kernel IPC -> FS server -> kernel IPC ->
        #            block server -> kernel IPC -> driver -> kernel IPC -> app
        os.getpid()  # IPC to VFS server
        os.getpid()  # IPC to block device server
        os.getpid()  # IPC to driver server
        os.getpid()  # IPC return to app
        elapsed = time.perf_counter_ns() - start
        return elapsed

    # Run multiple times and average
    n_trials = 10000
    mono_times = []
    micro_times = []
    for _ in range(n_trials):
        mono_times.append(simulate_monolithic_read())
        micro_times.append(simulate_microkernel_read())

    mono_avg = sum(mono_times) / len(mono_times)
    micro_avg = sum(micro_times) / len(micro_times)

    print(f"  Monolithic (1 boundary crossing):  {mono_avg:.0f} ns avg")
    print(f"  Microkernel (4 IPC hops):          {micro_avg:.0f} ns avg")
    print(f"  Overhead ratio:                    {micro_avg / max(mono_avg, 1):.1f}x")
    print("\n  NOTE: Real microkernel IPC is optimized (L4 achieves ~1us),")
    print("  but the fundamental cost of extra transitions remains.")
    print("  This is why Linux (monolithic) dominates in HFT.\n")


# =============================================================================
# DEMO 4: Context Switch Overhead Measurement
# =============================================================================

def demo_4_context_switch_overhead():
    """Measure user/kernel transition overhead using pipe-based IPC."""
    print("=" * 60)
    print("DEMO 4: Context Switch Overhead (Pipe Round-Trip)")
    print("=" * 60)

    print("\n  Measuring round-trip time through a pipe.")
    print("  Each round-trip involves:")
    print("    - write() syscall  (Ring 3 -> 0 -> 3)")
    print("    - read() syscall   (Ring 3 -> 0 -> 3)")
    print("    - Potential context switch if reader blocks")
    print()

    # Create a pipe pair
    read_fd, write_fd = os.pipe()

    # Single-process pipe round-trip (measures pure syscall overhead)
    # We write and immediately read from the same process
    iterations = 50_000
    payload = b"X"

    # Warm up
    for _ in range(100):
        os.write(write_fd, payload)
        os.read(read_fd, 1)

    start = time.perf_counter_ns()
    for _ in range(iterations):
        os.write(write_fd, payload)
        os.read(read_fd, 1)
    single_elapsed = time.perf_counter_ns() - start

    single_per_trip = single_elapsed / iterations
    print(f"  Single-process pipe round-trip ({iterations:,} iterations):")
    print(f"    Total:          {single_elapsed / 1_000_000:.2f} ms")
    print(f"    Per round-trip: {single_per_trip:.0f} ns")
    print(f"    Per syscall:    {single_per_trip / 2:.0f} ns (2 syscalls per trip)")

    os.close(read_fd)
    os.close(write_fd)

    # Cross-process pipe round-trip (measures syscall + context switch)
    print(f"\n  Cross-process pipe round-trip (fork + pipe)...")

    parent_read, child_write = os.pipe()
    child_read, parent_write = os.pipe()

    cross_iterations = 10_000

    pid = os.fork()
    if pid == 0:
        # Child process: echo back everything
        os.close(parent_read)
        os.close(parent_write)
        for _ in range(cross_iterations):
            data = os.read(child_read, 1)
            os.write(child_write, data)
        os.close(child_read)
        os.close(child_write)
        os._exit(0)
    else:
        # Parent process: time the round trips
        os.close(child_read)
        os.close(child_write)

        # Warm up
        for _ in range(100):
            os.write(parent_write, payload)
            os.read(parent_read, 1)

        start = time.perf_counter_ns()
        for _ in range(cross_iterations - 100):
            os.write(parent_write, payload)
            os.read(parent_read, 1)
        cross_elapsed = time.perf_counter_ns() - start

        actual_iters = cross_iterations - 100
        cross_per_trip = cross_elapsed / actual_iters

        os.close(parent_read)
        os.close(parent_write)
        os.waitpid(pid, 0)

        print(f"    Total:          {cross_elapsed / 1_000_000:.2f} ms")
        print(f"    Per round-trip: {cross_per_trip:.0f} ns")
        print(f"    Context switch overhead: ~{cross_per_trip - single_per_trip:.0f} ns")
        print(f"    (cross-process - single-process delta)")

    print("\n  KEY INSIGHT: Cross-process communication adds context switch")
    print("  overhead on top of syscall cost. In HFT, this is why we use")
    print("  shared memory (not pipes/sockets) for inter-process comms,")
    print("  and why single-process architectures are preferred.\n")


# =============================================================================
# DEMO 5: Protection Ring Concepts — Privilege Enforcement
# =============================================================================

def demo_5_protection_rings():
    """Demonstrate CPU privilege enforcement and memory protection."""
    print("=" * 60)
    print("DEMO 5: Protection Ring Enforcement")
    print("=" * 60)

    print("""
  This demo shows how the OS enforces privilege boundaries.
  Userspace code CANNOT:
    1. Access kernel memory (SIGSEGV)
    2. Execute privileged instructions (SIGILL)
    3. Access I/O ports directly (SIGSEGV on macOS)
    4. Modify page tables or control registers
    """)

    # --- Demo 5a: Show that we're in Ring 3 ---
    print("  --- 5a: Confirming Userspace Execution ---")

    system = platform.system()
    machine = platform.machine()

    if system == "Darwin":
        # On macOS, we can check the process info
        try:
            # csrutil status tells us about SIP (System Integrity Protection)
            result = subprocess.run(
                ["csrutil", "status"],
                capture_output=True, text=True, timeout=5
            )
            sip_status = result.stdout.strip()
            print(f"  SIP Status: {sip_status}")
        except (subprocess.CalledProcessError, FileNotFoundError,
                subprocess.TimeoutExpired):
            print("  [Could not query SIP status]")

    print(f"  CPU Architecture: {machine}")

    if machine in ("x86_64", "AMD64"):
        print("  Privilege model: x86 Rings (Ring 0-3)")
        print("  Current ring:    Ring 3 (user mode)")
        print("  Ring stored in:  CS register, bits [1:0] (CPL)")
    elif machine == "arm64" or machine == "aarch64":
        print("  Privilege model: ARM Exception Levels (EL0-EL3)")
        print("  Current level:   EL0 (user mode)")
        print("  Level stored in: PSTATE register, bits [3:2]")
    else:
        print(f"  Privilege model: platform-specific ({machine})")

    # --- Demo 5b: Memory Protection ---
    print("\n  --- 5b: Memory Protection Enforcement ---")
    print("  Attempting to read from address 0x0 (NULL pointer)...")

    try:
        # Try to read from NULL - this will be caught by Python
        # as a segfault would crash us. We use ctypes to attempt it.
        ptr = ctypes.cast(0, ctypes.POINTER(ctypes.c_char))
        # Don't actually dereference — it would SIGSEGV and kill the process
        print("  [Created NULL pointer - dereferencing would cause SIGSEGV]")
        print("  The MMU (Memory Management Unit) prevents Ring 3 code from")
        print("  accessing unmapped or kernel-only pages.")
    except Exception as e:
        print(f"  Caught: {type(e).__name__}: {e}")

    # --- Demo 5c: Show writable vs read-only memory ---
    print("\n  --- 5c: Memory Permission Demonstration ---")

    import mmap

    # Allocate a page of memory with read+write permissions
    page_size = mmap.PAGESIZE
    print(f"  System page size: {page_size} bytes")

    # Create anonymous mmap with read-write
    rw_map = mmap.mmap(-1, page_size, prot=mmap.PROT_READ | mmap.PROT_WRITE)
    rw_map.write(b"Hello from userspace!")
    rw_map.seek(0)
    data = rw_map.read(20)
    print(f"  Read-Write mmap:  wrote and read back: {data.decode()}")

    # Demonstrate mprotect: change page permissions at runtime
    # We use ctypes to call mprotect() directly — this is the same
    # mechanism the kernel uses to enforce read/write/execute permissions.
    if system in ("Darwin", "Linux"):
        libc_name = ctypes.util.find_library("c")
        if libc_name:
            libc = ctypes.CDLL(libc_name)
            # Allocate a page via mmap(2) through ctypes for full control
            PROT_READ = 0x1
            PROT_WRITE = 0x2
            MAP_PRIVATE = 0x02
            MAP_ANON = 0x1000 if system == "Darwin" else 0x20

            libc.mmap.restype = ctypes.c_void_p
            ptr = libc.mmap(
                None, page_size,
                PROT_READ | PROT_WRITE,
                MAP_PRIVATE | MAP_ANON,
                -1, 0
            )
            if ptr and ptr != ctypes.c_void_p(-1).value:
                # Write to the page (allowed — PROT_READ|PROT_WRITE)
                ctypes.memmove(ptr, b"Hello from RW page!", 19)
                val = ctypes.string_at(ptr, 19).decode()
                print(f"  mmap'd page:      wrote and read back: {val}")

                # Now make it read-only via mprotect
                ret = libc.mprotect(ctypes.c_void_p(ptr), page_size, PROT_READ)
                if ret == 0:
                    print(f"  mprotect():       made page read-only (PROT_READ)")
                    print(f"  Writing to it now would trigger SIGBUS/SIGSEGV")
                    print(f"  This is how the MMU enforces Ring 3 memory permissions")
                else:
                    print(f"  mprotect failed")

                # Clean up: restore write and unmap
                libc.mprotect(ctypes.c_void_p(ptr), page_size, PROT_READ | PROT_WRITE)
                libc.munmap(ctypes.c_void_p(ptr), page_size)

    rw_map.close()

    # --- Demo 5d: Show syscall numbers ---
    print("\n  --- 5d: System Call Numbers ---")
    print("  Each syscall has a unique number for the kernel dispatch table.\n")

    # Key syscalls — macOS prefixes with 0x2000000 (BSD class)
    is_mac = system == "Darwin"
    prefix = "0x2000" if is_mac else ""
    syscalls = [
        ("read",   "003" if is_mac else "0",  "Read from fd"),
        ("write",  "004" if is_mac else "1",  "Write to fd"),
        ("open",   "005" if is_mac else "2",  "Open file"),
        ("close",  "006" if is_mac else "3",  "Close fd"),
        ("mmap",   "0C5" if is_mac else "9",  "Map memory"),
        ("socket", "061" if is_mac else "41", "Create socket"),
    ]
    label = "macOS BSD" if is_mac else "Linux x86-64"
    print(f"  {label} syscall numbers:")
    print(f"  {'Name':<10} {'Number':<14} {'Purpose'}")
    print(f"  {'─'*10} {'─'*14} {'─'*20}")
    for name, num, desc in syscalls:
        print(f"  {name:<10} {prefix}{num:<{14-len(prefix)}} {desc}")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 1: WHAT IS AN OPERATING SYSTEM?")
    print("  Targeting: HRT, Jane Street, Jump Trading Interviews")
    print("=" * 60 + "\n")

    demo_1_syscall_overhead()
    demo_2_process_info()
    demo_3_kernel_architectures()
    demo_4_context_switch_overhead()
    demo_5_protection_rings()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. The OS provides ABSTRACTION (hide hardware) and MULTIPLEXING
       (share resources). Every abstraction adds latency.

    2. KERNEL vs USERSPACE is enforced by hardware (CPU rings / ELs).
       Ring 0 = full access, Ring 3 = restricted. The boundary is the
       MMU + privilege checks in every instruction.

    3. SYSTEM CALLS are the only legal crossing from Ring 3 to Ring 0.
       They cost 200-800ns each — a function call costs 2-5ns.
       This 100x overhead is why kernel bypass exists in HFT.

    4. MONOLITHIC kernels (Linux) put everything in Ring 0 for speed.
       MICROKERNELS (QNX, seL4) isolate services for safety.
       HFT uses Linux (monolithic) but bypasses even that.

    5. KERNEL BYPASS (DPDK, OpenOnload) maps NIC memory into
       userspace, eliminating syscalls from the network hot path.
       This reduces packet latency from ~10us to ~1us.

    6. Context switches cost 1-10us. HFT minimizes them via:
       - CPU pinning (isolcpus)
       - Busy-polling (no sleep, no interrupt)
       - Single-threaded, run-to-completion architecture

    INTERVIEW PREP: Be ready to explain the full syscall path
    (userspace -> libc wrapper -> syscall instruction -> kernel
    entry -> dispatch table -> handler -> sysret -> userspace)
    and why each step exists.

    Tomorrow: Day 2 — Processes and Threads (fork, exec, clone,
    scheduling, and why HFT uses CPU pinning)
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - OSTEP, Ch. 2 "Introduction to Operating Systems" — the OS as a
#   virtualizer of CPU/memory and manager of hardware resources.
#   https://pages.cs.wisc.edu/~remzi/OSTEP/intro.pdf
# - Ritchie & Thompson, "The UNIX Time-Sharing System" (CACM 1974) —
#   where the kernel/userspace split and syscall gateway originate.
#   https://www.nokia.com/bell-labs/about/dennis-m-ritchie/cacm.pdf
# =============================================================================
