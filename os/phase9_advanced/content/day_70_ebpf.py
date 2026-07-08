"""
Day 70: eBPF (Extended Berkeley Packet Filter)
===============================================

Topics Covered:
    - BPF evolution: from packet filter to general-purpose kernel extension
    - eBPF program types: tracepoints, kprobes, XDP, socket filters, cgroup
    - BPF maps: communication between kernel and userspace
    - The eBPF verifier: safety guarantees in kernel space
    - JIT compilation: from bytecode to native machine code
    - Tooling: bpftool, BCC (BPF Compiler Collection), libbpf
    - HFT applications: zero-overhead observability and XDP packet processing

=============================================================================
SECTION 1: FROM BPF TO eBPF -- EVOLUTION OF A KERNEL TECHNOLOGY
=============================================================================

BPF (Berkeley Packet Filter) was introduced in 1992 as a simple in-kernel
virtual machine for filtering network packets. tcpdump uses it: when you
run "tcpdump -i eth0 port 80", a BPF program is compiled and loaded into
the kernel to filter packets without copying every packet to userspace.

Original BPF (cBPF -- "classic" BPF):
    - 2 registers (A and X), 32-bit
    - Simple instruction set: load, store, jump, ALU ops
    - Read-only access to packet data
    - Only use case: packet filtering

eBPF (Extended BPF, introduced in Linux 3.15, 2014):
    - 11 registers (R0-R10), 64-bit, modeled after x86_64 calling convention
    - Rich instruction set: 100+ instructions, function calls, tail calls
    - Access to kernel data structures, not just packets
    - Many program types: tracing, networking, security, cgroup control
    - In-kernel maps for state and userspace communication
    - JIT compiled to native code for near-zero overhead
    - Safety-verified before loading (no crashes, no infinite loops)

    Timeline of BPF Evolution:
    ==========================

    1992    BPF paper (McCanne & Jacobson) -- packet filtering
      |
    1997    Linux adds BPF for socket filters (SO_ATTACH_FILTER)
      |
    2011    BPF JIT compiler added to Linux (3.0)
      |
    2014    eBPF introduced (Linux 3.15) -- extended registers, maps
      |     Alexei Starovoitov (Facebook/Meta) -- primary architect
      |
    2015    kprobes, tracepoints support -- eBPF for tracing
      |     tc (traffic control) classifier -- eBPF for networking
      |
    2016    XDP (eXpress Data Path) -- packet processing at NIC driver
      |     Perf events integration
      |
    2017    cgroup-BPF -- container network policies
      |     BCC (BPF Compiler Collection) gains traction
      |
    2018    BTF (BPF Type Format) -- portable eBPF across kernel versions
      |     bpftool -- introspection and management
      |
    2019    CO-RE (Compile Once, Run Everywhere) via libbpf + BTF
      |
    2020    LSM (Linux Security Modules) hooks via eBPF
      |     eBPF in production at Facebook, Netflix, Cloudflare, Google
      |
    2021+   eBPF Foundation formed; Windows eBPF support begins
            Cilium (eBPF-based CNI) becomes standard for Kubernetes

    The key insight: eBPF turns the Linux kernel into a programmable
    platform. Instead of writing kernel modules (which can crash the
    kernel), you write safe, verified eBPF programs that run at kernel
    speed with userspace safety.

    eBPF Architecture Overview:
    ===========================

    USERSPACE                         KERNEL SPACE
    +-----------------------+         +----------------------------------+
    |                       |         |                                  |
    |  User Program         |         |   eBPF Program                   |
    |  (Python/C/Go)        |         |   (bytecode -> JIT native)       |
    |       |               |         |       |                          |
    |       | bpf()         |         |       | attached to:             |
    |       | syscall       | ------> |       |  - kprobe               |
    |       |               |         |       |  - tracepoint            |
    |       v               |         |       |  - XDP hook              |
    |  +----------+         |         |       |  - socket filter         |
    |  | BPF Maps | <------ | ------> |       |  - cgroup hook           |
    |  | (shared) |   read/ |         |       |  - perf event            |
    |  +----------+   write |         |       v                          |
    |       |               |         |  +-----------+                   |
    |       v               |         |  |  Verifier | (safety check)    |
    |  User reads           |         |  +-----------+                   |
    |  results from         |         |       |                          |
    |  maps or perf         |         |       v                          |
    |  ring buffer          |         |  +-----------+                   |
    |                       |         |  | JIT       | (bytecode->x86)   |
    +-----------------------+         |  +-----------+                   |
                                      +----------------------------------+

INTERVIEW: Q: What makes eBPF fundamentally different from kernel modules?
           A: Three critical differences:
              1) SAFETY: eBPF programs are verified before loading. The
                 verifier proves they terminate (no infinite loops), don't
                 access invalid memory, and don't crash the kernel. Kernel
                 modules have no such guarantee -- a bug can panic the kernel.
              2) SANDBOXING: eBPF programs run in a restricted environment.
                 They can only call approved helper functions, not arbitrary
                 kernel functions. Stack size is limited to 512 bytes.
              3) HOT-LOADING: eBPF programs can be loaded/unloaded at
                 runtime without rebooting or recompiling the kernel. Kernel
                 modules technically can too, but are far more dangerous to
                 hot-swap. For HFT, this means you can add observability to
                 a production trading system without any downtime.


=============================================================================
SECTION 2: eBPF PROGRAM TYPES
=============================================================================

eBPF programs attach to different hook points in the kernel. Each program
type determines what context the program receives and what helper functions
it can call.

    Program Type            Hook Point              Use Case
    ============            ==========              ========
    BPF_PROG_TYPE_          Triggered when packet   Classic packet filtering
    SOCKET_FILTER           arrives on a socket     (tcpdump, wireshark)

    BPF_PROG_TYPE_          Attached to kernel      Dynamic tracing of any
    KPROBE                  function entry/exit     kernel function. E.g.,
                                                    trace every open() call.

    BPF_PROG_TYPE_          Attached to static      Stable tracing points
    TRACEPOINT              kernel tracepoints      defined by kernel devs.
                                                    More stable than kprobes.

    BPF_PROG_TYPE_XDP       Runs at NIC driver      Ultra-fast packet
                            level, BEFORE the       processing: drop, pass,
                            kernel network stack    redirect, modify.
                                                    ***HFT CRITICAL***

    BPF_PROG_TYPE_          Traffic control (tc)    Packet shaping, rate
    SCHED_CLS               ingress/egress hook     limiting, classification.

    BPF_PROG_TYPE_          Attached to cgroup      Per-container/pod network
    CGROUP_SKB              hierarchy               policies (Kubernetes).

    BPF_PROG_TYPE_          Perf event triggers     CPU profiling, hardware
    PERF_EVENT                                      counter sampling.

    BPF_PROG_TYPE_          LSM (security module)   Custom security policies
    LSM                     hooks                   (replace AppArmor/SELinux).

    XDP Processing Levels (Critical for HFT):
    ==========================================

    Packet arrives at NIC
            |
            v
    +------------------+
    |  XDP_OFFLOAD     |  <-- Runs on NIC hardware (SmartNIC)
    |  (hardware)      |      Fastest possible: no CPU involved
    +------------------+
            |
            v
    +------------------+
    |  XDP_NATIVE      |  <-- Runs in NIC driver, before SKB allocation
    |  (driver mode)   |      Very fast: single-digit microseconds
    +------------------+
            |
            v
    +------------------+
    |  XDP_GENERIC     |  <-- Runs after SKB allocation (slower)
    |  (generic mode)  |      Fallback for drivers without XDP support
    +------------------+
            |
            v
    +------------------+
    |  Normal kernel   |  <-- Full network stack processing
    |  network stack   |      TCP/IP, routing, iptables, etc.
    +------------------+

    XDP Actions (return values from XDP program):
    ==============================================
    XDP_DROP    = 1  -- Drop packet at NIC level (DDoS mitigation)
    XDP_PASS    = 2  -- Pass to normal kernel network stack
    XDP_TX      = 3  -- Bounce packet back out same NIC (hairpin)
    XDP_REDIRECT= 4  -- Redirect to another NIC or CPU
    XDP_ABORTED = 0  -- Error, drop and log

INTERVIEW: Q: How does XDP achieve lower latency than traditional kernel
              networking for packet processing?
           A: XDP runs eBPF programs at the earliest possible point in
              the packet receive path -- in the NIC driver, BEFORE the
              kernel allocates an sk_buff (socket buffer) structure.
              sk_buff allocation is expensive: it involves memory
              allocation, metadata initialization, and reference counting.
              By processing packets before this allocation:
              1) No sk_buff overhead (~240 bytes per packet saved)
              2) No kernel network stack traversal (no routing, netfilter)
              3) Zero-copy: XDP works directly on the DMA buffer from NIC
              4) Batch processing: NAPI polling amortizes interrupt cost
              For HFT, XDP can process market data packets in 2-5
              microseconds vs 10-20+ microseconds through the full stack.
              Firms like Jump Trading and Solarflare (now Xilinx/AMD)
              use XDP and AF_XDP sockets to bypass the kernel stack
              entirely for market data feeds.

INTERVIEW: Q: Why would an HFT firm use eBPF instead of kernel bypass
              (DPDK/Solarflare OpenOnload)?
           A: It depends on the latency tier:
              - DPDK/OpenOnload: Full kernel bypass, sub-microsecond,
                but requires dedicated NICs, polling cores, and complex
                userspace networking code. Used on the absolute hot path.
              - eBPF/XDP: Runs in kernel but before the network stack.
                Single-digit microseconds. Advantages:
                1) Doesn't require dedicated cores for polling
                2) Coexists with normal kernel networking
                3) Can be deployed/updated without restart
                4) Better for monitoring and filtering alongside DPDK
              In practice, HFT firms use DPDK for the order path and
              eBPF/XDP for auxiliary paths: market data fan-out,
              risk monitoring, drop-copy analysis, and infrastructure
              observability. eBPF is also used for the monitoring plane
              of DPDK systems -- observing without perturbing.


=============================================================================
SECTION 3: BPF MAPS -- KERNEL-USERSPACE COMMUNICATION
=============================================================================

BPF maps are key-value data structures that live in kernel memory and are
accessible from both eBPF programs (kernel side) and userspace programs.
They are the primary mechanism for:
    1) Sharing data between eBPF programs and userspace
    2) Maintaining state across eBPF program invocations
    3) Communication between different eBPF programs

    Common Map Types:
    =================

    Map Type            Structure       Use Case
    ========            =========       ========
    BPF_MAP_TYPE_HASH   Hash table      General key-value lookup.
                                        E.g., flow table indexed by
                                        (src_ip, dst_ip, port).

    BPF_MAP_TYPE_ARRAY  Fixed-size      Index-based lookup. Per-CPU
                        array           counters, configuration.

    BPF_MAP_TYPE_       Per-CPU array   Each CPU has its own copy.
    PERCPU_ARRAY                        No locking needed. Ideal
                                        for counters in fast path.

    BPF_MAP_TYPE_       Ring buffer      High-perf event streaming
    RINGBUF            (lock-free)      from kernel to userspace.
                                        Replaced perf buffer.

    BPF_MAP_TYPE_       Longest prefix  IP routing tables, CIDR
    LPM_TRIE           match trie      matching for ACLs.

    BPF_MAP_TYPE_       Stack of        Collecting kernel stack
    STACK_TRACE        instruction     traces for profiling.
                       pointers

    BPF_MAP_TYPE_       Program array   Tail calls: one eBPF program
    PROG_ARRAY                          can jump to another.

    Data Flow with Maps:
    ====================

    KERNEL SIDE (eBPF program)          USERSPACE (Python/C)
    ==========================          ====================

    On each packet/event:               Periodically or on-demand:

    1. Look up key in map               1. Open map by FD or path
       val = map_lookup(key)               fd = bpf_obj_get("/sys/fs/
                                               bpf/my_map")

    2. Update value                     2. Read values
       map_update(key, new_val)            val = map_lookup_elem(fd, key)

    3. Or delete entry                  3. Iterate all entries
       map_delete(key)                     map_get_next_key(fd, ...)

    4. Send event via ringbuf           4. Poll ring buffer for events
       ringbuf_output(data, sz)            ring_buffer__poll(rb, timeout)

    Per-CPU Maps (critical for performance):
    =========================================

    CPU 0           CPU 1           CPU 2           CPU 3
    +----------+    +----------+    +----------+    +----------+
    | count: 5 |    | count: 3 |    | count: 7 |    | count: 2 |
    +----------+    +----------+    +----------+    +----------+

    Total = 5 + 3 + 7 + 2 = 17

    No locks needed! Each CPU updates only its own copy.
    Userspace aggregates when reading. This is how eBPF-based
    counters achieve zero overhead on the fast path.

INTERVIEW: Q: Why are per-CPU maps important for HFT observability?
           A: In HFT, any overhead on the hot path is unacceptable.
              Regular shared maps require atomic operations or spinlocks
              for concurrent updates -- even a single cache-line bounce
              between cores adds 30-70ns of latency. Per-CPU maps
              eliminate this entirely: each core updates its own copy
              with no synchronization. The cost is a single local memory
              write (~1ns). Userspace tools aggregate the per-CPU values
              asynchronously, completely off the critical path. This is
              how firms instrument production trading systems with packet
              counters, latency histograms, and event counts at
              effectively zero cost to the trading path.


=============================================================================
SECTION 4: THE eBPF VERIFIER -- SAFETY IN KERNEL SPACE
=============================================================================

The verifier is what makes eBPF safe. Before any eBPF program is loaded
into the kernel, the verifier performs static analysis to guarantee:

    1. TERMINATION: No infinite loops. All loops must have a provable
       upper bound (bounded loops allowed since Linux 5.3). The verifier
       simulates every possible execution path.

    2. MEMORY SAFETY: No out-of-bounds access. Every pointer dereference
       is checked. The verifier tracks the type and range of every
       register.

    3. NO NULL DEREFERENCE: Map lookups can return NULL (key not found).
       The verifier enforces that you check for NULL before using the
       returned pointer.

    4. VALID HELPER CALLS: Only approved BPF helper functions can be
       called, and arguments must have correct types.

    5. STACK LIMIT: Maximum 512 bytes of stack space. Forces efficient
       programming (use maps for large state).

    6. NO UNINITIALIZED DATA LEAKS: Prevents leaking kernel memory to
       userspace through uninitialized stack variables.

    Verifier Walkthrough:
    =====================

    eBPF bytecode
         |
         v
    +------------------+
    | DAG Construction |  Build control flow graph
    +------------------+
         |
         v
    +------------------+
    | Path Enumeration |  Walk all paths (limit: 1M instructions)
    +------------------+
         |
         v
    +------------------+
    | Type Tracking    |  Track type/range of each register at each point
    +------------------+  R1 = PTR_TO_CTX, R2 = SCALAR(0..255), etc.
         |
         v
    +------------------+
    | Bounds Checking  |  Verify all memory accesses are in-bounds
    +------------------+
         |
         v
    +------------------+
    | Helper Validation|  Check helper function calls and argument types
    +------------------+
         |
         +---> ACCEPT: program is safe, proceed to JIT
         |
         +---> REJECT: return error with detailed reason

    Example Verifier Rejection:
    ===========================

    // This will be REJECTED:
    val = bpf_map_lookup_elem(&map, &key);
    *val += 1;  // ERROR: val might be NULL!

    // This will be ACCEPTED:
    val = bpf_map_lookup_elem(&map, &key);
    if (val) {          // NULL check
        *val += 1;      // Safe: verifier knows val != NULL here
    }

    JIT Compilation Pipeline:
    =========================

    C source code
         |   (clang -target bpf)
         v
    eBPF bytecode (.o ELF)
         |   (bpf() syscall)
         v
    Verifier check
         |   (pass)
         v
    JIT compiler
         |   (arch-specific: x86_64, ARM64, etc.)
         v
    Native machine code
         |   (runs at full CPU speed)
         v
    Attached to hook point

INTERVIEW: Q: How does the eBPF verifier guarantee that programs terminate?
           A: The verifier uses two mechanisms:
              1) LOOP DETECTION: It builds a DAG of the program's control
                 flow. Before Linux 5.3, ALL back-edges (loops) were
                 rejected. Since 5.3, bounded loops are allowed -- the
                 verifier must be able to prove a fixed upper bound on
                 iterations (e.g., a loop with a counter < 100).
              2) INSTRUCTION LIMIT: The verifier simulates execution of
                 all possible paths. It has a complexity limit (currently
                 1 million verified instructions). If the program is too
                 complex, it's rejected. This ensures verification itself
                 terminates in bounded time.
              The combination guarantees that any accepted program runs in
              O(1) bounded time -- critical for kernel safety, and also
              useful for HFT: you can prove your eBPF monitoring code has
              deterministic, bounded execution time on the critical path.


=============================================================================
SECTION 5: TOOLING -- bpftool, BCC, AND libbpf
=============================================================================

    bpftool:
    --------
    Command-line tool for inspecting and managing eBPF programs and maps.

    $ bpftool prog list          # List loaded eBPF programs
    $ bpftool map list           # List active BPF maps
    $ bpftool prog dump xlated id 42   # Disassemble eBPF bytecode
    $ bpftool prog dump jited id 42    # Show JIT-compiled native code
    $ bpftool map dump id 7      # Dump map contents
    $ bpftool net list           # Show network-attached eBPF programs

    BCC (BPF Compiler Collection):
    ------------------------------
    High-level framework for writing eBPF programs using Python + C.
    The C code is compiled to eBPF bytecode at runtime using LLVM.

    Key BCC tools (all use eBPF under the hood):
    - execsnoop   : Trace new process execution
    - opensnoop   : Trace file opens
    - biolatency  : Block I/O latency histogram
    - tcplife     : Trace TCP connection lifetimes
    - funccount   : Count kernel function calls
    - profile     : CPU profiling via stack sampling
    - runqlat     : Scheduler run queue latency

    libbpf + CO-RE (Compile Once, Run Everywhere):
    -----------------------------------------------
    Modern approach: write eBPF in C, compile with clang, load with
    libbpf. BTF (BPF Type Format) enables portability across kernel
    versions without recompilation.

    Development Stack Comparison:
    =============================

    BCC Approach (older):               libbpf/CO-RE (modern):
    =====================               ======================
    Python script                       C/Go/Rust userspace
    + embedded C string                 + separate eBPF C file
         |                                    |
         v                                    v
    LLVM compiles at                    clang compiles at
    runtime on target                   build time once
         |                                    |
         v                                    v
    Requires kernel                     BTF provides type
    headers on target                   info portably
         |                                    |
         v                                    v
    Higher startup cost                 Fast loading,
    (compilation)                       no runtime deps

    For HFT: libbpf/CO-RE is preferred because:
    1) No LLVM dependency on production systems
    2) Deterministic load time (no compilation at startup)
    3) Smaller binary footprint
    4) Pre-verified and pre-compiled eBPF programs

INTERVIEW: Q: You need to add latency tracing to a production HFT system
              without any downtime. How would you do it with eBPF?
           A: Step by step:
              1) Write a kprobe eBPF program that attaches to the relevant
                 syscalls (e.g., sendto/recvfrom for network I/O, or
                 specific kernel functions in the NIC driver path).
              2) Use per-CPU BPF maps for a latency histogram (bucket
                 counts for <1us, 1-5us, 5-10us, etc.) to avoid any
                 contention on the data path.
              3) Compile with CO-RE/libbpf so there's no runtime
                 compilation overhead.
              4) Load the program via bpf() syscall -- it attaches to the
                 hook point immediately with no service interruption.
              5) Read histogram data from userspace on a timer (e.g.,
                 every 1 second).
              6) When done, detach/unload the program -- zero residual
                 effect.
              The key properties: no kernel recompilation, no process
              restart, bounded overhead (verified by the eBPF verifier),
              and zero impact when unloaded.


=============================================================================
SECTION 6: HFT APPLICATIONS OF eBPF
=============================================================================

eBPF is increasingly critical in HFT infrastructure for two reasons:
    1) OBSERVABILITY: Monitor the trading system at kernel level with
       near-zero overhead -- no sampling, no guessing.
    2) FAST NETWORKING: XDP and AF_XDP provide kernel-bypass-like
       performance with kernel-managed safety.

    HFT eBPF Use Cases:
    ====================

    1. NETWORK LATENCY MEASUREMENT
       Attach to NIC driver rx/tx functions. Timestamp packets at the
       earliest kernel entry point. Measure wire-to-userspace latency
       with nanosecond precision using bpf_ktime_get_ns().

    2. SYSCALL TRACING (without ptrace overhead)
       Trace specific syscalls on the trading process. Unlike strace
       (which uses ptrace and adds 10-100x overhead), eBPF tracepoints
       add <100ns per event.

    3. SCHEDULER ANALYSIS
       Use sched_switch tracepoints to measure:
       - How long the trading thread waited in the run queue
       - Whether it was preempted by another process
       - CPU migration events (moved to a different core)

    4. XDP PACKET FILTERING
       Drop unwanted packets at NIC level before they consume CPU:
       - Filter out irrelevant multicast groups
       - Rate-limit non-critical feeds
       - Implement hardware-timestamping correlation

    5. AF_XDP (XDP Socket) for Fast Path
       Combine XDP with AF_XDP sockets to deliver filtered packets
       directly to a userspace ring buffer, bypassing the kernel
       network stack entirely.

       Traditional Path:
       NIC -> Driver -> SKB alloc -> IP -> TCP -> Socket -> Userspace
                        ~10-20 us total

       AF_XDP Path:
       NIC -> Driver -> XDP filter -> AF_XDP ring -> Userspace
                        ~2-5 us total

    6. INFRASTRUCTURE MONITORING
       Monitor the entire trading infrastructure (servers, switches,
       OS state) without adding agents or daemons that could interfere
       with the trading process. Cilium/Hubble use eBPF for this.

    Performance Comparison for Observability:
    ==========================================

    Method              Overhead        Deployment      Granularity
    ======              ========        ==========      ===========
    printf/logging      HIGH            Code change     Coarse
    strace (ptrace)     VERY HIGH       No code change  Syscall level
                        (10-100x)
    perf (sampling)     LOW-MED         No code change  Statistical
    eBPF tracepoint     VERY LOW        No code change  Per-event,
                        (<100ns)                        exact
    eBPF kprobe         VERY LOW        No code change  Any kernel
                        (<200ns)                        function

INTERVIEW: Q: Walk me through how an HFT firm would use AF_XDP to process
              market data with minimal latency.
           A: Architecture:
              1) SETUP: Create an AF_XDP socket (XSK) with a UMEM region
                 -- a pre-allocated, page-aligned memory area shared
                 between kernel and userspace via mmap.
              2) XDP PROGRAM: Load an eBPF XDP program on the NIC that
                 filters for relevant market data (e.g., by multicast
                 group or UDP port). Matching packets are redirected to
                 the AF_XDP socket via bpf_redirect_map(). Non-matching
                 packets pass to the normal stack.
              3) RING BUFFERS: AF_XDP uses four lock-free rings:
                 - RX ring: kernel places received packets
                 - TX ring: userspace places packets to send
                 - FILL ring: userspace provides empty buffers to kernel
                 - COMPLETION ring: kernel returns sent buffers
              4) POLLING: The trading application polls the RX ring in a
                 busy-loop (no syscall needed after setup). Each packet
                 is a zero-copy reference into the UMEM region.
              5) PROCESSING: Parse the market data (e.g., ITCH/OUCH
                 protocol) directly from the UMEM buffer. No memcpy.
              This achieves 2-5 microsecond wire-to-userspace latency
              vs 15-25 microseconds through the traditional stack.
              Compared to DPDK, AF_XDP is simpler to deploy and doesn't
              require taking the NIC away from the kernel.


=============================================================================
KEY TAKEAWAYS
=============================================================================

    1. eBPF IS A PARADIGM SHIFT: It transforms the kernel from a fixed
       system into a programmable platform. Programs are verified for
       safety, JIT-compiled for speed, and hot-loadable without downtime.

    2. VERIFIER GUARANTEES SAFETY: Unlike kernel modules, eBPF programs
       provably terminate, access only valid memory, and cannot crash
       the kernel. This is what makes production deployment safe.

    3. XDP IS THE FASTEST KERNEL-BASED PACKET PATH: Processing packets
       at the NIC driver level, before sk_buff allocation, achieves
       single-digit microsecond latency -- critical for HFT market
       data and order processing.

    4. PER-CPU MAPS ENABLE ZERO-COST OBSERVABILITY: By eliminating
       cross-core synchronization, eBPF counters and histograms add
       effectively zero overhead to the trading hot path.

    5. AF_XDP BRIDGES KERNEL AND BYPASS: It provides DPDK-like
       performance (zero-copy, ring buffers) while keeping the NIC
       under kernel management -- easier to deploy and maintain.

    6. HFT APPLICATIONS ARE DUAL: eBPF serves both the monitoring plane
       (trace latency, syscalls, scheduler behavior without perturbing
       the system) and the data plane (XDP/AF_XDP for fast packet I/O).
       Understanding both is essential for systems engineering at firms
       like HRT, Jump, and Jane Street.


=============================================================================
SECTION 7: BPF CO-RE (Compile Once, Run Everywhere)
=============================================================================

THE PORTABILITY PROBLEM:
========================
eBPF programs access kernel data structures by reading struct fields at
specific byte offsets. When you compile an eBPF program against kernel
5.10 headers, the compiler bakes in the field offsets for that kernel's
struct layout. But struct layouts change between kernel versions:

    // kernel 5.10: task_struct
    struct task_struct {
        ...
        pid_t pid;          // offset 0x4E0
        int prio;           // offset 0x4E4
        ...
    };

    // kernel 5.15: task_struct (field added above pid)
    struct task_struct {
        ...
        u64 new_field;      // INSERTED -- shifts everything below
        pid_t pid;          // offset 0x4E8  <-- SHIFTED by 8 bytes!
        int prio;           // offset 0x4EC  <-- SHIFTED by 8 bytes!
        ...
    };

A program compiled for 5.10 that reads pid at offset 0x4E0 will read
GARBAGE on 5.15. This is the fundamental portability problem.

Before CO-RE, there were two bad options:
    1) Ship kernel headers with your tool and recompile on every target
       machine (BCC approach -- slow startup, needs LLVM/clang installed)
    2) Maintain per-kernel-version binaries (operational nightmare)

BTF (BPF Type Format):
=======================
BTF is a compact, DWARF-like type information format embedded directly
in the kernel image (vmlinux) and kernel modules. It describes:
    - All struct/union/enum definitions and their field offsets
    - Function prototypes
    - Variable types

BTF is much smaller than DWARF (~1-3 MB vs ~100+ MB). The kernel
generates BTF at build time (CONFIG_DEBUG_INFO_BTF=y). You can inspect
it with:
    $ bpftool btf dump file /sys/kernel/btf/vmlinux format c > vmlinux.h

This single vmlinux.h contains ALL kernel type definitions for your
running kernel -- no need for kernel-headers packages.

bpf_core_read() vs Direct Pointer Dereference:
===============================================
In non-CO-RE eBPF, you dereference struct pointers directly:

    // FRAGILE: hard-coded offset, breaks across kernel versions
    pid_t pid = task->pid;

With CO-RE, you use bpf_core_read() or the BPF_CORE_READ() macro:

    // PORTABLE: compiler emits a relocation, libbpf patches at load time
    pid_t pid;
    bpf_core_read(&pid, sizeof(pid), &task->pid);

    // Or the more convenient macro:
    pid_t pid = BPF_CORE_READ(task, pid);

The compiler sees the field access (task->pid) and emits a CO-RE
relocation record in the ELF .BTF.ext section. This record says:
"I need the offset of field 'pid' in struct 'task_struct'."
At load time, libbpf looks up the actual offset in the target kernel's
BTF and patches the instruction.

libbpf Skeleton API:
====================
libbpf provides an auto-generated "skeleton" for each eBPF program:

    $ bpftool gen skeleton my_prog.bpf.o > my_prog.skel.h

The skeleton provides type-safe C functions:
    - my_prog_bpf__open()    : Parse the ELF, prepare the program
    - my_prog_bpf__load()    : Verify, apply CO-RE relocations, JIT
    - my_prog_bpf__attach()  : Attach to hook points
    - my_prog_bpf__destroy() : Cleanup

    // Userspace loader code using skeleton:
    struct my_prog_bpf *skel = my_prog_bpf__open();
    skel->rodata->target_pid = getpid();   // Set read-only config
    my_prog_bpf__load(skel);               // CO-RE relocations happen here
    my_prog_bpf__attach(skel);             // Attach to kprobe/tracepoint
    // ... read maps, poll ring buffers ...
    my_prog_bpf__destroy(skel);

How CO-RE Works End-to-End:
===========================

    BPF C Source              Compile Time (developer machine)
    (uses BPF_CORE_READ)
         |
         | clang -target bpf -g -O2
         v
    ELF .o file
    +---------------------------+
    | .text    : BPF bytecode   |    Instructions with placeholder offsets
    | .BTF     : type info      |    Types from developer's kernel headers
    | .BTF.ext : CO-RE relocs   |    "field X of struct Y needed at insn Z"
    +---------------------------+
         |
         |    Ship this single binary to ANY machine
         v
    Target Machine (any kernel version with BTF)
    +---------------------------+
    | libbpf loads .o file      |
    | Reads .BTF.ext relocs     |
    | Reads /sys/kernel/btf/    |    Target kernel's actual struct layouts
    |   vmlinux (target BTF)    |
    | Matches struct.field      |
    |   names between source    |
    |   BTF and target BTF      |
    | Patches bytecode with     |
    |   correct offsets          |
    +---------------------------+
         |
         v
    Relocated BPF program
    (correct offsets for THIS kernel)
         |
         v
    Verifier -> JIT -> Attached to hook

    The key insight: CO-RE relocations work by FIELD NAME, not by offset.
    As long as the struct has a field called "pid" of a compatible type,
    libbpf will find it regardless of where it sits in the struct layout.

Why CO-RE Matters for HFT:
==========================
    1) FLEET CONSISTENCY: HFT firms run heterogeneous kernel versions
       across their infrastructure (different server generations, gradual
       rollouts). CO-RE eBPF monitoring tools work on ALL of them from
       a single binary.
    2) ZERO DOWNTIME DEPLOYMENT: No need to recompile eBPF programs when
       upgrading kernels. The same binary works before and after the
       kernel update.
    3) DETERMINISTIC LOAD TIME: Unlike BCC (which invokes LLVM at
       startup), CO-RE programs load in microseconds -- critical for
       services that must start quickly after a failover.
    4) REDUCED ATTACK SURFACE: No compiler toolchain (LLVM/clang) needed
       on production trading servers. Smaller surface area = fewer
       vulnerabilities.

INTERVIEW: Q: What is the portability problem with eBPF, and how does
              CO-RE solve it? [QRT]
           A: eBPF programs compiled against one kernel version embed
              hard-coded byte offsets for struct field accesses. When run
              on a different kernel version where struct layouts have
              changed (fields added, removed, or reordered), these offsets
              are wrong -- the program reads garbage data or crashes.
              CO-RE solves this with three components:
              1) BTF: The kernel embeds compact type information describing
                 all struct layouts. This is the "ground truth" for the
                 running kernel.
              2) CO-RE relocations: The clang compiler emits relocation
                 records in the ELF that say "I need the offset of field
                 X in struct Y at instruction Z" -- identified by name,
                 not by offset.
              3) libbpf: At load time, libbpf reads the target kernel's
                 BTF, resolves each relocation by matching field names,
                 and patches the bytecode with the correct offsets.
              The result: compile once on any machine, distribute a single
              binary, run on any kernel version that has BTF enabled.

INTERVIEW: Q: How does BTF differ from DWARF, and why is BTF preferred
              for eBPF? [Graviton]
           A: Both are type information formats, but they differ in scope
              and size:
              - DWARF: Full debug info (types, variables, line numbers,
                scopes). A kernel vmlinux with DWARF can be 200-500+ MB.
                Too large to embed in a running kernel image.
              - BTF: Stripped-down type info only (struct layouts, function
                signatures). Typically 1-3 MB for a full kernel. Small
                enough to embed in the running kernel at /sys/kernel/btf/
                vmlinux.
              BTF is preferred because:
              1) It can be shipped IN the kernel binary (no separate
                 debug packages needed)
              2) It's fast to parse at program load time
              3) It's sufficient for CO-RE relocations (which only need
                 struct field offsets and types)
              4) The kernel verifier uses BTF for enhanced type checking
                 of BPF programs

INTERVIEW: Q: Explain the libbpf skeleton API and how it simplifies eBPF
              development. [QRT]
           A: The skeleton is auto-generated C code (via bpftool gen
              skeleton) that provides a type-safe interface to an eBPF
              program's maps, programs, and global variables. Without it,
              you manually open the ELF, find maps by name, look up
              programs by section -- error-prone string-based operations.
              The skeleton gives you:
              - Compile-time checked map access (skel->maps.my_map)
              - Direct global variable access (skel->rodata->config_val)
              - One-liner lifecycle: open -> load -> attach -> destroy
              - Load is where CO-RE relocations are applied
              For HFT teams, the skeleton simplifies maintaining eBPF
              monitoring tools: a junior engineer can write a loader in
              10 lines of C instead of 100+ lines of manual libbpf calls.

INTERVIEW: Q: Your eBPF-based latency tracer works on your dev machine
              (kernel 5.15) but produces garbage values on production
              servers (kernel 5.10). What went wrong and how do you fix
              it? [Graviton]
           A: Classic portability bug. The program was compiled with
              direct struct access (task->field) instead of CO-RE helpers.
              The compiler baked in field offsets from the 5.15 headers,
              but on 5.10 those offsets are different.
              Fix:
              1) Replace all direct struct access with BPF_CORE_READ()
              2) Generate vmlinux.h from BTF (bpftool btf dump) instead
                 of including kernel headers
              3) Compile with -g flag to emit BTF and CO-RE relocations
              4) Use libbpf to load (it applies relocations automatically)
              5) Ensure production kernels have CONFIG_DEBUG_INFO_BTF=y
              After this, the same binary works on both 5.10 and 5.15
              because libbpf patches field offsets at load time using
              each kernel's own BTF data.
"""

import os
import sys
import time
import struct
import ctypes
import platform
import json
import textwrap

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo simulates eBPF programs, maps, and the verifier using Python
# classes. In production C/C++, you would use libbpf with BPF C programs
# compiled via clang -target bpf and loaded via the bpf() syscall.
# The GIL serializes threads, masking real concurrency bugs.
# See the C/C++ pseudocode section at the end for the real implementation.
# ============================================================================


# =============================================================================
# DEMO 1: eBPF Architecture and Instruction Set Simulator
# =============================================================================
def demo_1_ebpf_architecture():
    """
    Simulate the eBPF virtual machine to illustrate its register-based
    architecture, instruction format, and execution model.
    """
    print("=" * 70)
    print("DEMO 1: eBPF Architecture and Instruction Set Simulator")
    print("=" * 70)

    # eBPF uses 11 64-bit registers: R0-R10
    # R0  = return value / helper function return
    # R1  = first argument (also context pointer on entry)
    # R2-R5 = remaining arguments for helper calls
    # R6-R9 = callee-saved registers
    # R10 = read-only frame/stack pointer
    #
    # Instructions are 8 bytes (64 bits):
    #   [opcode:8][dst_reg:4][src_reg:4][offset:16][immediate:32]

    class EBPFInstruction:
        """Represents a single eBPF instruction (8 bytes)."""
        # Instruction classes
        ALU64 = 0x07    # 64-bit ALU operation
        ALU   = 0x04    # 32-bit ALU operation
        JMP   = 0x05    # Jump/branch
        LD    = 0x00    # Load from memory
        ST    = 0x02    # Store to memory
        EXIT  = 0x95    # Program exit

        # ALU operations
        ADD  = 0x00
        SUB  = 0x10
        MUL  = 0x20
        MOV  = 0xb0
        LSH  = 0x60     # Left shift
        RSH  = 0x70     # Right shift

        def __init__(self, opcode, dst, src, offset, imm, description=""):
            self.opcode = opcode
            self.dst = dst
            self.src = src
            self.offset = offset
            self.imm = imm
            self.description = description

        def encode(self):
            """Encode to 8-byte eBPF instruction format."""
            regs = (self.src << 4) | self.dst
            return struct.pack('<BBhI', self.opcode, regs,
                               self.offset, self.imm & 0xFFFFFFFF)

        def __repr__(self):
            return (f"  op=0x{self.opcode:02x} dst=R{self.dst} "
                    f"src=R{self.src} off={self.offset} "
                    f"imm={self.imm:<10}  # {self.description}")

    class EBPFSimulator:
        """Minimal eBPF virtual machine simulator."""
        def __init__(self):
            self.registers = [0] * 11  # R0-R10
            self.registers[10] = 0x7FFF_FF00  # R10 = stack pointer (read-only)
            self.pc = 0
            self.instruction_count = 0
            self.max_instructions = 1_000_000  # Verifier limit

        def execute(self, program):
            """Execute a list of EBPFInstruction objects."""
            self.pc = 0
            self.instruction_count = 0

            print(f"\n  Program: {len(program)} instructions")
            print(f"  Max allowed: {self.max_instructions:,} (verifier limit)")
            print(f"  R10 (stack ptr): 0x{self.registers[10]:08x} (read-only)")
            print()

            while self.pc < len(program):
                insn = program[self.pc]
                self.instruction_count += 1

                if self.instruction_count > self.max_instructions:
                    print(f"  [VERIFIER REJECT] Exceeded {self.max_instructions:,}"
                          f" instruction limit!")
                    return None

                op = insn.opcode

                if op == 0xb7:  # MOV64 immediate: dst = imm
                    self.registers[insn.dst] = insn.imm
                elif op == 0xbf:  # MOV64 register: dst = src
                    self.registers[insn.dst] = self.registers[insn.src]
                elif op == 0x07:  # ADD64 immediate: dst += imm
                    self.registers[insn.dst] = (
                        self.registers[insn.dst] + insn.imm
                    ) & 0xFFFF_FFFF_FFFF_FFFF
                elif op == 0x0f:  # ADD64 register: dst += src
                    self.registers[insn.dst] = (
                        self.registers[insn.dst] + self.registers[insn.src]
                    ) & 0xFFFF_FFFF_FFFF_FFFF
                elif op == 0x17:  # SUB64 immediate: dst -= imm
                    self.registers[insn.dst] = (
                        self.registers[insn.dst] - insn.imm
                    ) & 0xFFFF_FFFF_FFFF_FFFF
                elif op == 0x27:  # MUL64 immediate: dst *= imm
                    self.registers[insn.dst] = (
                        self.registers[insn.dst] * insn.imm
                    ) & 0xFFFF_FFFF_FFFF_FFFF
                elif op == 0x67:  # LSH64: dst <<= imm
                    self.registers[insn.dst] = (
                        self.registers[insn.dst] << insn.imm
                    ) & 0xFFFF_FFFF_FFFF_FFFF
                elif op == 0x95:  # EXIT: return R0
                    print(f"  EXIT at PC={self.pc}, R0={self.registers[0]}")
                    return self.registers[0]

                self.pc += 1

            return self.registers[0]

    # Example: compute (10 + 20) * 3 using eBPF-style instructions
    print("  Example eBPF program: compute (10 + 20) * 3")
    print("  -------------------------------------------")

    program = [
        EBPFInstruction(0xb7, 1, 0, 0, 10,  "R1 = 10"),
        EBPFInstruction(0xb7, 2, 0, 0, 20,  "R2 = 20"),
        EBPFInstruction(0x0f, 1, 2, 0, 0,   "R1 += R2  (R1 = 30)"),
        EBPFInstruction(0x27, 1, 0, 0, 3,   "R1 *= 3   (R1 = 90)"),
        EBPFInstruction(0xbf, 0, 1, 0, 0,   "R0 = R1   (return value)"),
        EBPFInstruction(0x95, 0, 0, 0, 0,   "EXIT"),
    ]

    print("\n  Instruction listing:")
    for i, insn in enumerate(program):
        print(f"    [{i}] {insn}")

    print("\n  Encoded bytes (8 bytes per instruction):")
    for i, insn in enumerate(program):
        raw = insn.encode()
        hex_str = ' '.join(f'{b:02x}' for b in raw)
        print(f"    [{i}] {hex_str}")

    sim = EBPFSimulator()
    result = sim.execute(program)
    print(f"\n  Result: {result} (expected: 90)")
    print(f"  Instructions executed: {sim.instruction_count}")
    assert result == 90, f"Expected 90, got {result}"

    # Show register state
    print(f"\n  Register dump after execution:")
    for i in range(11):
        label = {0: "(retval)", 1: "(arg1)", 10: "(stack ptr)"}.get(i, "")
        print(f"    R{i:<2} = 0x{sim.registers[i]:016x}  "
              f"{sim.registers[i]:>12}  {label}")

    print(f"\n  [KEY POINT] eBPF instructions are fixed 8 bytes, register-based,")
    print(f"  and map closely to x86_64 -- enabling efficient JIT compilation.")
    print(f"  The 11-register design mirrors the x86_64 calling convention.")
    print()


# =============================================================================
# DEMO 2: BPF Map Simulator -- Per-CPU Counters
# =============================================================================
def demo_2_bpf_maps():
    """
    Simulate BPF map behavior with per-CPU maps for lock-free counters.
    Shows why per-CPU maps are critical for zero-overhead observability
    in HFT systems.
    """
    print("=" * 70)
    print("DEMO 2: BPF Map Simulator -- Per-CPU Counters")
    print("=" * 70)

    import threading

    num_cpus = os.cpu_count() or 4
    print(f"\n  Simulating {num_cpus} CPUs")

    # ---------- Shared Map (requires synchronization) ----------
    class SharedBPFMap:
        """Simulates a BPF_MAP_TYPE_HASH with shared access."""
        def __init__(self):
            self.data = {}
            self.lock = threading.Lock()
            self.contention_count = 0
            self._lock_held = False

        def update(self, key, value):
            acquired = self.lock.acquire(blocking=False)
            if not acquired:
                self.contention_count += 1
                self.lock.acquire()  # Block until available
            if self._lock_held:
                self.contention_count += 1
            self._lock_held = True
            self.data[key] = self.data.get(key, 0) + value
            self._lock_held = False
            self.lock.release()

        def lookup(self, key):
            with self.lock:
                return self.data.get(key, 0)

    # ---------- Per-CPU Map (no synchronization) ----------
    class PerCPUBPFMap:
        """Simulates BPF_MAP_TYPE_PERCPU_ARRAY -- each CPU has its own copy."""
        def __init__(self, num_cpus):
            self.num_cpus = num_cpus
            self.per_cpu_data = [{} for _ in range(num_cpus)]
            # No lock needed -- each CPU only touches its own slot

        def update(self, cpu_id, key, value):
            """Called from eBPF program running on cpu_id."""
            d = self.per_cpu_data[cpu_id]
            d[key] = d.get(key, 0) + value
            # No lock, no atomic, no cache-line bounce

        def lookup_all(self, key):
            """Userspace reads: aggregate across all CPUs."""
            return sum(d.get(key, 0) for d in self.per_cpu_data)

        def lookup_per_cpu(self, key):
            """Userspace reads: get per-CPU breakdown."""
            return [d.get(key, 0) for d in self.per_cpu_data]

    # Simulate packet processing events
    events_per_cpu = 100_000
    total_events = events_per_cpu * num_cpus

    print(f"  Events per CPU: {events_per_cpu:,}")
    print(f"  Total events:   {total_events:,}")

    # --- Benchmark: Shared map ---
    shared_map = SharedBPFMap()

    def shared_worker(cpu_id, count):
        for _ in range(count):
            shared_map.update("packets", 1)
            shared_map.update("bytes", 1500)

    threads = []
    start = time.perf_counter()
    for cpu in range(num_cpus):
        t = threading.Thread(target=shared_worker, args=(cpu, events_per_cpu))
        threads.append(t)
        t.start()
    for t in threads:
        t.join()
    shared_time = time.perf_counter() - start

    # --- Benchmark: Per-CPU map ---
    percpu_map = PerCPUBPFMap(num_cpus)

    def percpu_worker(cpu_id, count):
        for _ in range(count):
            percpu_map.update(cpu_id, "packets", 1)
            percpu_map.update(cpu_id, "bytes", 1500)

    threads = []
    start = time.perf_counter()
    for cpu in range(num_cpus):
        t = threading.Thread(target=percpu_worker, args=(cpu, events_per_cpu))
        threads.append(t)
        t.start()
    for t in threads:
        t.join()
    percpu_time = time.perf_counter() - start

    # Results
    print(f"\n  {'Map Type':<25} {'Time (ms)':>12} {'Packets':>15} {'Bytes':>15}")
    print(f"  {'-'*67}")
    print(f"  {'Shared (locked)':<25} {shared_time*1000:>12.1f} "
          f"{shared_map.lookup('packets'):>15,} "
          f"{shared_map.lookup('bytes'):>15,}")
    print(f"  {'Per-CPU (lock-free)':<25} {percpu_time*1000:>12.1f} "
          f"{percpu_map.lookup_all('packets'):>15,} "
          f"{percpu_map.lookup_all('bytes'):>15,}")

    speedup = shared_time / percpu_time if percpu_time > 0 else float('inf')
    print(f"\n  Speedup: {speedup:.1f}x faster with per-CPU maps")

    # Show per-CPU breakdown
    print(f"\n  Per-CPU packet distribution:")
    per_cpu_packets = percpu_map.lookup_per_cpu("packets")
    for cpu_id, count in enumerate(per_cpu_packets):
        bar = "#" * (count * 40 // max(per_cpu_packets))
        print(f"    CPU {cpu_id}: {count:>8,} {bar}")

    print(f"\n  [KEY POINT] Per-CPU maps eliminate lock contention entirely.")
    print(f"  In real eBPF, this means ZERO cache-line bouncing between cores.")
    print(f"  Each core writes to its own cache line -- ~1ns per update vs")
    print(f"  30-70ns for a cross-core atomic operation.")
    print()


# =============================================================================
# DEMO 3: eBPF Verifier Simulation
# =============================================================================
def demo_3_verifier():
    """
    Simulate the eBPF verifier's static analysis. Demonstrate how it
    catches unsafe programs: NULL pointer dereferences, infinite loops,
    out-of-bounds access, and instruction limit violations.
    """
    print("=" * 70)
    print("DEMO 3: eBPF Verifier Simulation")
    print("=" * 70)

    class VerifierState:
        """Track register states like the real eBPF verifier."""
        SCALAR = "SCALAR"
        PTR_TO_MAP_VALUE = "PTR_TO_MAP_VALUE"
        PTR_TO_MAP_VALUE_OR_NULL = "PTR_TO_MAP_VALUE_OR_NULL"
        PTR_TO_CTX = "PTR_TO_CTX"
        UNKNOWN = "UNKNOWN"
        NOT_INIT = "NOT_INIT"

        def __init__(self):
            self.reg_types = ["NOT_INIT"] * 11
            self.reg_types[1] = "PTR_TO_CTX"   # R1 = context on entry
            self.reg_types[10] = "FRAME_PTR"    # R10 = stack pointer

    class BPFVerifier:
        """Simplified eBPF verifier that checks program safety."""

        MAX_INSTRUCTIONS = 1_000_000
        MAX_STACK_SIZE = 512

        def __init__(self):
            self.errors = []
            self.warnings = []
            self.instructions_checked = 0

        def verify(self, program_ops, program_name="unnamed"):
            """
            Verify a list of pseudo-eBPF operations for safety.
            Returns (is_safe, errors, warnings).
            """
            self.errors = []
            self.warnings = []
            self.instructions_checked = 0
            state = VerifierState()

            print(f"\n  Verifying program: '{program_name}'")
            print(f"  Instructions: {len(program_ops)}")
            print(f"  {'='*50}")

            for i, op in enumerate(program_ops):
                self.instructions_checked += 1
                op_type = op.get("type", "unknown")
                detail = op.get("detail", "")

                if self.instructions_checked > self.MAX_INSTRUCTIONS:
                    self.errors.append(
                        f"Instruction {i}: Exceeded instruction limit "
                        f"({self.MAX_INSTRUCTIONS:,})")
                    break

                # Check for infinite loops (back-edges without bounds)
                if op_type == "loop":
                    if not op.get("bounded", False):
                        self.errors.append(
                            f"Instruction {i}: Unbounded loop detected. "
                            f"All loops must have a provable upper bound.")
                    else:
                        bound = op.get("bound", "?")
                        print(f"    [{i}] LOOP: bounded (max {bound} iterations)"
                              f" -- OK")

                # Check for NULL pointer dereference
                elif op_type == "map_lookup":
                    reg = op.get("dst_reg", 0)
                    state.reg_types[reg] = "PTR_TO_MAP_VALUE_OR_NULL"
                    print(f"    [{i}] MAP_LOOKUP: R{reg} = "
                          f"PTR_TO_MAP_VALUE_OR_NULL")

                elif op_type == "null_check":
                    reg = op.get("reg", 0)
                    if state.reg_types[reg] == "PTR_TO_MAP_VALUE_OR_NULL":
                        state.reg_types[reg] = "PTR_TO_MAP_VALUE"
                        print(f"    [{i}] NULL_CHECK R{reg}: "
                              f"PTR_TO_MAP_VALUE_OR_NULL -> PTR_TO_MAP_VALUE")

                elif op_type == "deref":
                    reg = op.get("reg", 0)
                    if state.reg_types[reg] == "PTR_TO_MAP_VALUE_OR_NULL":
                        self.errors.append(
                            f"Instruction {i}: Dereference of R{reg} which "
                            f"is PTR_TO_MAP_VALUE_OR_NULL. Must check for "
                            f"NULL first!")
                    elif state.reg_types[reg] == "PTR_TO_MAP_VALUE":
                        print(f"    [{i}] DEREF R{reg}: safe "
                              f"(NULL already checked)")
                    elif state.reg_types[reg] == "NOT_INIT":
                        self.errors.append(
                            f"Instruction {i}: Dereference of uninitialized "
                            f"R{reg}")

                # Check stack access
                elif op_type == "stack_alloc":
                    size = op.get("size", 0)
                    if size > self.MAX_STACK_SIZE:
                        self.errors.append(
                            f"Instruction {i}: Stack allocation {size} bytes "
                            f"exceeds limit ({self.MAX_STACK_SIZE} bytes)")
                    else:
                        print(f"    [{i}] STACK_ALLOC: {size} bytes "
                              f"(<= {self.MAX_STACK_SIZE}) -- OK")

                elif op_type == "helper_call":
                    helper = op.get("helper", "unknown")
                    valid = op.get("valid", True)
                    if not valid:
                        self.errors.append(
                            f"Instruction {i}: Invalid helper function "
                            f"'{helper}' -- not in allowed list")
                    else:
                        print(f"    [{i}] HELPER_CALL: {helper} -- OK")

                elif op_type == "exit":
                    print(f"    [{i}] EXIT -- OK")

            # Print verdict
            print(f"\n  {'='*50}")
            is_safe = len(self.errors) == 0
            if is_safe:
                print(f"  VERDICT: ACCEPT (program is safe)")
                print(f"  Instructions verified: {self.instructions_checked}")
            else:
                print(f"  VERDICT: REJECT ({len(self.errors)} error(s))")
                for err in self.errors:
                    print(f"    ERROR: {err}")

            return is_safe, self.errors

    verifier = BPFVerifier()

    # --- Program 1: Safe program (with NULL check) ---
    safe_program = [
        {"type": "map_lookup", "dst_reg": 1, "detail": "val = map_lookup(&map, &key)"},
        {"type": "null_check", "reg": 1, "detail": "if (val != NULL)"},
        {"type": "deref", "reg": 1, "detail": "*val += 1"},
        {"type": "exit", "detail": "return 0"},
    ]
    is_safe, errors = verifier.verify(safe_program, "safe_counter_increment")
    assert is_safe, "Safe program should pass verification"

    # --- Program 2: Unsafe program (missing NULL check) ---
    unsafe_program = [
        {"type": "map_lookup", "dst_reg": 2, "detail": "val = map_lookup(&map, &key)"},
        {"type": "deref", "reg": 2, "detail": "*val += 1  // NO NULL CHECK!"},
        {"type": "exit", "detail": "return 0"},
    ]
    is_safe, errors = verifier.verify(unsafe_program, "unsafe_null_deref")
    assert not is_safe, "Unsafe program should fail verification"

    # --- Program 3: Infinite loop ---
    loop_program = [
        {"type": "loop", "bounded": False, "detail": "while(1) { ... }"},
        {"type": "exit", "detail": "return 0"},
    ]
    is_safe, errors = verifier.verify(loop_program, "infinite_loop")
    assert not is_safe, "Infinite loop should fail verification"

    # --- Program 4: Bounded loop (allowed since Linux 5.3) ---
    bounded_program = [
        {"type": "loop", "bounded": True, "bound": 100,
         "detail": "for(i=0; i<100; i++) { ... }"},
        {"type": "stack_alloc", "size": 256, "detail": "char buf[256]"},
        {"type": "helper_call", "helper": "bpf_ktime_get_ns", "valid": True},
        {"type": "exit", "detail": "return 0"},
    ]
    is_safe, errors = verifier.verify(bounded_program, "bounded_loop_program")
    assert is_safe, "Bounded loop program should pass verification"

    # --- Program 5: Stack overflow ---
    stack_overflow_program = [
        {"type": "stack_alloc", "size": 1024,
         "detail": "char buf[1024]  // exceeds 512-byte limit!"},
        {"type": "exit", "detail": "return 0"},
    ]
    is_safe, errors = verifier.verify(stack_overflow_program, "stack_overflow")
    assert not is_safe, "Stack overflow should fail verification"

    print(f"\n  Summary of verification results:")
    print(f"  {'Program':<30} {'Verdict':<10} {'Reason'}")
    print(f"  {'-'*70}")
    print(f"  {'safe_counter_increment':<30} {'ACCEPT':<10} NULL check present")
    print(f"  {'unsafe_null_deref':<30} {'REJECT':<10} Missing NULL check")
    print(f"  {'infinite_loop':<30} {'REJECT':<10} Unbounded back-edge")
    print(f"  {'bounded_loop_program':<30} {'ACCEPT':<10} Loop has proven bound")
    print(f"  {'stack_overflow':<30} {'REJECT':<10} Exceeds 512-byte stack")

    print(f"\n  [KEY POINT] The verifier is the foundation of eBPF safety.")
    print(f"  It proves at load time that a program is safe, eliminating")
    print(f"  the risk of kernel crashes from buggy instrumentation code.")
    print(f"  For HFT, this means you can add monitoring to production")
    print(f"  systems with mathematical safety guarantees.")
    print()


# =============================================================================
# DEMO 4: XDP Packet Processing Simulation
# =============================================================================
def demo_4_xdp_simulation():
    """
    Simulate XDP (eXpress Data Path) packet processing at the NIC driver
    level. Demonstrates filtering, rate limiting, and the latency advantage
    over traditional kernel networking.
    """
    print("=" * 70)
    print("DEMO 4: XDP Packet Processing Simulation")
    print("=" * 70)

    # XDP return codes
    XDP_ABORTED  = 0
    XDP_DROP     = 1
    XDP_PASS     = 2
    XDP_TX       = 3
    XDP_REDIRECT = 4

    xdp_action_names = {
        XDP_ABORTED: "XDP_ABORTED",
        XDP_DROP:    "XDP_DROP",
        XDP_PASS:    "XDP_PASS",
        XDP_TX:      "XDP_TX",
        XDP_REDIRECT:"XDP_REDIRECT",
    }

    class SimulatedPacket:
        """Simulate an Ethernet/IP/UDP packet."""
        def __init__(self, src_ip, dst_ip, dst_port, payload_size, proto="UDP"):
            self.src_ip = src_ip
            self.dst_ip = dst_ip
            self.dst_port = dst_port
            self.payload_size = payload_size
            self.proto = proto
            self.total_size = 14 + 20 + 8 + payload_size  # ETH+IP+UDP+payload

        def __repr__(self):
            return (f"{self.src_ip} -> {self.dst_ip}:{self.dst_port} "
                    f"{self.proto} {self.payload_size}B")

    # Simulate an XDP program: market data filter for HFT
    # Only pass packets destined for our market data ports
    MARKET_DATA_PORTS = {12000, 12001, 12002}  # ITCH feed ports
    ORDER_ENTRY_PORT = 13000
    MANAGEMENT_SUBNET = "10.0.0."

    # Per-CPU counters (simulating BPF_MAP_TYPE_PERCPU_ARRAY)
    xdp_stats = {
        "rx_packets": 0,
        "rx_bytes": 0,
        "dropped": 0,
        "passed_market_data": 0,
        "passed_order_entry": 0,
        "redirected": 0,
        "tx_bounced": 0,
    }

    def xdp_market_data_filter(pkt):
        """
        Simulated XDP program: fast-path market data filter.
        This runs at the NIC driver level, BEFORE sk_buff allocation.
        """
        xdp_stats["rx_packets"] += 1
        xdp_stats["rx_bytes"] += pkt.total_size

        # Priority 1: Market data -- redirect to AF_XDP socket
        if pkt.dst_port in MARKET_DATA_PORTS:
            xdp_stats["passed_market_data"] += 1
            return XDP_REDIRECT  # Send directly to AF_XDP ring buffer

        # Priority 2: Order entry responses -- pass to kernel stack
        if pkt.dst_port == ORDER_ENTRY_PORT:
            xdp_stats["passed_order_entry"] += 1
            return XDP_PASS

        # Priority 3: Management traffic -- pass through
        if pkt.src_ip.startswith(MANAGEMENT_SUBNET):
            return XDP_PASS

        # Everything else: drop at NIC level (never reaches kernel stack)
        xdp_stats["dropped"] += 1
        return XDP_DROP

    # Generate simulated traffic mix
    import random
    random.seed(42)

    packets = []
    traffic_mix = [
        # (src_ip, dst_ip, dst_port, size, count, label)
        ("203.0.113.10", "10.1.1.50", 12000, 200, 500, "ITCH Feed A"),
        ("203.0.113.10", "10.1.1.50", 12001, 180, 300, "ITCH Feed B"),
        ("203.0.113.10", "10.1.1.50", 12002, 160, 200, "ITCH Feed C"),
        ("198.51.100.5", "10.1.1.50", 13000, 100, 100, "Order Responses"),
        ("10.0.0.1",     "10.1.1.50", 22,    500, 50,  "SSH Management"),
        ("192.168.1.100", "10.1.1.50", 80,   1400, 200, "HTTP (unwanted)"),
        ("172.16.0.50",  "10.1.1.50", 443,   1200, 300, "HTTPS (unwanted)"),
        ("192.168.1.200", "10.1.1.50", 53,   64,   150, "DNS (unwanted)"),
    ]

    for src, dst, port, size, count, label in traffic_mix:
        for _ in range(count):
            packets.append(SimulatedPacket(src, dst, port, size))

    random.shuffle(packets)

    print(f"\n  Traffic mix ({len(packets)} total packets):")
    print(f"  {'Source':<20} {'Port':>6} {'Count':>7} {'Label'}")
    print(f"  {'-'*60}")
    for src, dst, port, size, count, label in traffic_mix:
        print(f"  {src:<20} {port:>6} {count:>7} {label}")

    # Process all packets through XDP
    action_counts = {a: 0 for a in xdp_action_names}
    start = time.perf_counter()

    for pkt in packets:
        action = xdp_market_data_filter(pkt)
        action_counts[action] += 1

    elapsed = time.perf_counter() - start

    # Results
    print(f"\n  XDP Processing Results:")
    print(f"  {'Action':<20} {'Count':>8} {'Percent':>8}")
    print(f"  {'-'*38}")
    for action, name in sorted(xdp_action_names.items()):
        count = action_counts[action]
        pct = (count / len(packets)) * 100
        print(f"  {name:<20} {count:>8} {pct:>7.1f}%")

    print(f"\n  Detailed statistics:")
    print(f"  {'Metric':<30} {'Value':>12}")
    print(f"  {'-'*44}")
    for key, val in xdp_stats.items():
        if key == "rx_bytes":
            print(f"  {key:<30} {val:>12,} ({val/1024/1024:.1f} MB)")
        else:
            print(f"  {key:<30} {val:>12,}")

    drop_pct = (xdp_stats["dropped"] / xdp_stats["rx_packets"]) * 100
    print(f"\n  Processing time: {elapsed*1000:.2f} ms for {len(packets):,} packets")
    print(f"  Packets dropped at NIC level: {drop_pct:.1f}%")

    # Latency comparison
    print(f"\n  Latency Comparison (real-world estimates):")
    print(f"  {'Path':<40} {'Latency':>15}")
    print(f"  {'-'*57}")
    print(f"  {'Full kernel stack (socket read)':<40} {'15-25 us':>15}")
    print(f"  {'XDP_PASS (through kernel stack)':<40} {'10-15 us':>15}")
    print(f"  {'XDP_REDIRECT to AF_XDP socket':<40} {'2-5 us':>15}")
    print(f"  {'XDP_DROP (at NIC driver)':<40} {'<1 us':>15}")
    print(f"  {'DPDK kernel bypass':<40} {'0.5-2 us':>15}")

    print(f"\n  [KEY POINT] XDP dropped {xdp_stats['dropped']:,} irrelevant packets")
    print(f"  at the NIC driver level -- they never consumed kernel stack CPU time.")
    print(f"  Market data was redirected to AF_XDP for minimal-latency delivery.")
    print(f"  This is how HFT firms filter high-volume multicast feeds efficiently.")
    print()


# =============================================================================
# DEMO 5: eBPF Tracing Use Cases for HFT Observability
# =============================================================================
def demo_5_tracing_observability():
    """
    Demonstrate eBPF-based tracing concepts: kprobes, tracepoints,
    latency histograms, and scheduler analysis -- all critical for
    HFT production observability.
    """
    print("=" * 70)
    print("DEMO 5: eBPF Tracing for HFT Observability")
    print("=" * 70)

    import random
    random.seed(42)

    # --- Part 1: Simulated kprobe latency histogram ---
    # In real eBPF, you'd attach to e.g. tcp_sendmsg or a NIC driver function
    # and measure entry-to-exit time using bpf_ktime_get_ns()

    print(f"\n  Part 1: Kernel Function Latency Histogram")
    print(f"  (Simulating kprobe on tcp_sendmsg)")
    print(f"  {'-'*50}")

    # Simulate latency samples (in nanoseconds)
    # Real distribution: mostly fast, occasional spikes
    latency_samples = []
    for _ in range(10000):
        base = random.gauss(2000, 500)  # ~2us mean
        # 5% chance of a spike (context switch, cache miss, etc.)
        if random.random() < 0.05:
            base += random.gauss(15000, 5000)  # +15us spike
        # 0.1% chance of a major spike (page fault, interrupt)
        if random.random() < 0.001:
            base += random.gauss(100000, 20000)  # +100us spike
        latency_samples.append(max(100, base))  # min 100ns

    # Build histogram with log2 buckets (like eBPF's bpf_log2l)
    buckets = [
        (0, 500, "0-500ns"),
        (500, 1000, "500ns-1us"),
        (1000, 2000, "1-2us"),
        (2000, 4000, "2-4us"),
        (4000, 8000, "4-8us"),
        (8000, 16000, "8-16us"),
        (16000, 32000, "16-32us"),
        (32000, 64000, "32-64us"),
        (64000, 128000, "64-128us"),
        (128000, float('inf'), "128us+"),
    ]

    bucket_counts = [0] * len(buckets)
    for lat in latency_samples:
        for i, (lo, hi, _) in enumerate(buckets):
            if lo <= lat < hi:
                bucket_counts[i] += 1
                break

    max_count = max(bucket_counts) if bucket_counts else 1
    print(f"\n  Latency distribution ({len(latency_samples):,} samples):")
    print(f"  {'Bucket':<15} {'Count':>7} {'Distribution'}")
    print(f"  {'-'*60}")
    for i, (lo, hi, label) in enumerate(buckets):
        count = bucket_counts[i]
        bar_len = int((count / max_count) * 40) if max_count > 0 else 0
        bar = "|" + "#" * bar_len
        print(f"  {label:<15} {count:>7} {bar}")

    avg_lat = sum(latency_samples) / len(latency_samples)
    p50 = sorted(latency_samples)[len(latency_samples) // 2]
    p99 = sorted(latency_samples)[int(len(latency_samples) * 0.99)]
    p999 = sorted(latency_samples)[int(len(latency_samples) * 0.999)]
    max_lat = max(latency_samples)

    print(f"\n  Percentiles:")
    print(f"    avg  = {avg_lat/1000:>8.2f} us")
    print(f"    p50  = {p50/1000:>8.2f} us")
    print(f"    p99  = {p99/1000:>8.2f} us")
    print(f"    p99.9= {p999/1000:>8.2f} us")
    print(f"    max  = {max_lat/1000:>8.2f} us")

    # --- Part 2: Scheduler run-queue latency ---
    print(f"\n  Part 2: Scheduler Run-Queue Latency Analysis")
    print(f"  (Simulating sched_switch tracepoint)")
    print(f"  {'-'*50}")

    # Simulate scheduling events for a trading thread
    sched_events = []
    for i in range(1000):
        wakeup_time = i * 100_000  # Every 100us
        # Run queue wait time: usually <1us, occasionally longer
        rq_delay = random.expovariate(1.0 / 500)  # mean 500ns
        if random.random() < 0.02:  # 2% chance of preemption
            rq_delay += random.gauss(50000, 10000)  # +50us
        rq_delay = max(50, rq_delay)
        run_time = random.gauss(5000, 1000)  # 5us typical execution

        cpu = random.choice([2, 3])  # Pinned to cores 2 or 3
        migrated = random.random() < 0.01  # 1% migration events

        sched_events.append({
            "wakeup_ns": wakeup_time,
            "rq_delay_ns": rq_delay,
            "run_ns": run_time,
            "cpu": cpu,
            "migrated": migrated,
        })

    # Analyze scheduling quality
    rq_delays = [e["rq_delay_ns"] for e in sched_events]
    migrations = sum(1 for e in sched_events if e["migrated"])
    preemptions = sum(1 for e in sched_events if e["rq_delay_ns"] > 10000)

    rq_p50 = sorted(rq_delays)[len(rq_delays) // 2]
    rq_p99 = sorted(rq_delays)[int(len(rq_delays) * 0.99)]
    rq_max = max(rq_delays)

    print(f"  Trading thread scheduling analysis ({len(sched_events)} events):")
    print(f"    Run-queue delay p50:  {rq_p50/1000:>8.2f} us")
    print(f"    Run-queue delay p99:  {rq_p99/1000:>8.2f} us")
    print(f"    Run-queue delay max:  {rq_max/1000:>8.2f} us")
    print(f"    CPU migrations:       {migrations:>8} ({migrations/len(sched_events)*100:.1f}%)")
    print(f"    Preemption events:    {preemptions:>8} ({preemptions/len(sched_events)*100:.1f}%)")

    if migrations > 0:
        print(f"\n  [WARNING] {migrations} CPU migration(s) detected!")
        print(f"  Each migration invalidates L1/L2 cache (~5-10us penalty).")
        print(f"  Fix: pin trading thread with sched_setaffinity() + isolcpus.")

    if preemptions > 0:
        print(f"\n  [WARNING] {preemptions} preemption(s) with >10us run-queue delay!")
        print(f"  Fix: use SCHED_FIFO with high priority, or isolcpus to")
        print(f"  prevent other processes from running on the trading core.")

    # --- Part 3: Observability overhead comparison ---
    print(f"\n  Part 3: Observability Overhead Comparison")
    print(f"  {'-'*50}")

    methods = [
        ("printf/log in app",       "10-50 us",   "Code change required",
         "Blocks on I/O, contends on log buffer"),
        ("strace (ptrace syscall)", "50-500 us",  "No code change",
         "Traps every syscall, context switches to tracer"),
        ("perf stat (counters)",    "~0 ns",      "No code change",
         "Uses HW counters, but statistical only"),
        ("perf record (sampling)",  "~100 ns/sample", "No code change",
         "Periodic NMI interrupts, post-processing needed"),
        ("eBPF kprobe",            "<200 ns",     "No code change",
         "JIT-compiled, runs in kernel, per-event exact"),
        ("eBPF tracepoint",        "<100 ns",     "No code change",
         "Stable hook points, slightly faster than kprobes"),
        ("eBPF perf buffer",       "~300 ns",     "No code change",
         "Per-event data to userspace, ring buffer"),
        ("eBPF ring buffer",       "~150 ns",     "No code change",
         "Improved perf buffer, shared ring, less overhead"),
    ]

    print(f"\n  {'Method':<28} {'Overhead':>15} {'Deployment':<20} {'Notes'}")
    print(f"  {'-'*95}")
    for method, overhead, deploy, notes in methods:
        print(f"  {method:<28} {overhead:>15} {deploy:<20} {notes}")

    print(f"\n  [KEY POINT] eBPF tracing adds <200ns per event -- orders of")
    print(f"  magnitude less than strace or application-level logging.")
    print(f"  For an HFT system processing 1M events/sec, that is <0.2s of")
    print(f"  total CPU time per second -- negligible on a modern core.")
    print(f"  This enables always-on production tracing without impacting")
    print(f"  the trading path -- something previously impossible.")
    print()


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("  DAY 70: eBPF (Extended Berkeley Packet Filter)")
    print("  From packet filtering to programmable kernel infrastructure")
    print("=" * 70 + "\n")

    demo_1_ebpf_architecture()
    demo_2_bpf_maps()
    demo_3_verifier()
    demo_4_xdp_simulation()
    demo_5_tracing_observability()

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. eBPF IS A PARADIGM SHIFT: It transforms the kernel from a fixed
       system into a programmable platform. Programs are verified for
       safety, JIT-compiled for speed, and hot-loadable without downtime.

    2. VERIFIER GUARANTEES SAFETY: Unlike kernel modules, eBPF programs
       provably terminate, access only valid memory, and cannot crash
       the kernel. This is what makes production deployment safe.

    3. XDP IS THE FASTEST KERNEL-BASED PACKET PATH: Processing packets
       at the NIC driver level, before sk_buff allocation, achieves
       single-digit microsecond latency -- critical for HFT market data.

    4. PER-CPU MAPS ENABLE ZERO-COST OBSERVABILITY: By eliminating
       cross-core synchronization, eBPF counters and histograms add
       effectively zero overhead to the trading hot path.

    5. AF_XDP BRIDGES KERNEL AND BYPASS: It provides DPDK-like
       performance (zero-copy, ring buffers) while keeping the NIC
       under kernel management -- easier to deploy and maintain.

    6. HFT APPLICATIONS ARE DUAL: eBPF serves both the monitoring
       plane (trace latency, syscalls, scheduler behavior) and the
       data plane (XDP/AF_XDP for fast packet I/O). Understanding
       both is essential for systems roles at HRT, Jump, Jane Street.
""")


# =============================================================================
# FURTHER READING
# =============================================================================
# - ebpf.io, "What is eBPF?" — deep dive on program types, maps, the
#   verifier, and JIT compilation. https://ebpf.io/what-is-ebpf/
# - Brendan Gregg, "BPF Performance Tools" — the practical reference for
#   eBPF observability (bpftrace, BCC).
#   https://www.brendangregg.com/bpf-performance-tools-book.html
# - Brendan Gregg, "eBPF: One Small Step" (2015) — how classic BPF became
#   eBPF and why it transformed Linux tracing.
#   https://www.brendangregg.com/blog/2015-05-15/ebpf-one-small-step.html
# - Linux kernel docs, "eBPF verifier" — how in-kernel safety is proven:
#   bounded loops, register state, and memory-access checks.
#   https://docs.kernel.org/bpf/verifier.html
# =============================================================================
