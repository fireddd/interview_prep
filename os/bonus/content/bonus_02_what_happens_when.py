"""
Bonus 02: "What Happens When" Deep Dives
=========================================

Topics Covered:
    - malloc(16) allocation path: thread cache -> arena -> bins -> OS
    - send() on a TCP socket: user buffer -> kernel -> NIC -> wire
    - Context switch internals: register save, TLB flush, pipeline flush
    - Network packet arrival: NIC DMA -> interrupt -> protocol stack -> app

Target Audience: HFT firm interviews (HRT, Jane Street, Jump Trading, Citadel)

=============================================================================
SCENARIO 1: WHAT HAPPENS WHEN YOU CALL malloc(16)?
=============================================================================

When userspace calls malloc(16), the allocator must find or create a
suitable chunk of memory. The exact path depends on the allocator
(ptmalloc2/glibc, jemalloc, tcmalloc), but the general flow is:

    1. Check THREAD-LOCAL CACHE (tcache in glibc, thread cache in tcmalloc)
       - Each thread has per-size bins for recently freed chunks
       - If a cached chunk exists: return it immediately (~5-10ns)
       - NO locks required -- this is the fast path

    2. Check ARENA / HEAP BINS
       - ptmalloc2: check fastbin (size <= 160B), then smallbin, then unsorted
       - jemalloc: check bin for size class in the thread's arena
       - tcmalloc: check central free list (requires lock)
       - Cost: ~20-50ns with lock contention possible

    3. Split a LARGER CHUNK
       - If no exact-fit bin, split a larger free chunk
       - Update bin metadata, free lists
       - Cost: ~30-100ns

    4. Request memory from OS via brk() or mmap()
       - Small allocations (< 128KB default): brk() extends the heap
       - Large allocations (>= 128KB): mmap() allocates new region
       - Cost: ~1-10us (syscall overhead + kernel work)

    5. PAGE FAULT on first access
       - OS gives virtual address but no physical page yet
       - First write triggers a page fault -> kernel allocates physical page
       - Cost: ~1-5us per 4KB page (minor fault)

ASCII DIAGRAM - malloc(16) Path:

    malloc(16)
        |
        v
    +-------------------+
    | Thread Cache      |  ~5-10ns (no lock, per-thread)
    | tcache bin[1]     |  Size class for 16-32B
    | (glibc >= 2.26)   |
    +--------+----------+
             |  MISS
             v
    +--------+----------+
    | Fastbin / Bin     |  ~20-50ns (arena lock in ptmalloc2)
    | Check free lists  |  fastbin -> smallbin -> unsorted bin
    | for size class    |
    +--------+----------+
             |  MISS
             v
    +--------+----------+
    | Split Larger      |  ~30-100ns
    | Chunk / Top Chunk |  Split wilderness or top chunk
    | Update metadata   |
    +--------+----------+
             |  EXHAUSTED
             v
    +--------+----------+
    | brk() / mmap()    |  ~1-10us (SYSCALL to kernel)
    | brk: extend heap  |  brk for small, mmap for >= 128KB
    | mmap: new region  |  mmap returns page-aligned region
    +--------+----------+
             |
             v
    +--------+----------+
    | Kernel: VMA       |  Create/extend vm_area_struct
    | Update page       |  Update process page tables
    | tables (virtual)  |  NO physical page yet!
    +--------+----------+
             |
             v
    +--------+----------+
    | First ACCESS      |  Page fault! (~1-5us)
    | -> Page Fault     |  Kernel allocates physical frame
    | -> Zero-fill page |  Clears page (security), maps it
    | -> Update PTE     |  Page Table Entry now valid
    +--------+----------+
             |
             v
    +--------+----------+
    | Return pointer    |  Application can now use the memory
    | to userspace      |
    +-------------------+


ALLOCATOR COMPARISON TABLE:

    +----------------+------------------+------------------+------------------+
    | Feature        | ptmalloc2(glibc) | jemalloc         | tcmalloc         |
    +----------------+------------------+------------------+------------------+
    | Thread cache   | tcache (2.26+)   | Thread-local     | Per-thread cache |
    |                | per-thread bins  | small/large bins | with size classes |
    +----------------+------------------+------------------+------------------+
    | Lock strategy  | Per-arena mutex  | Per-size-class   | Spinlocks on     |
    |                | (contention!)    | lock (fine-grain) | central list     |
    +----------------+------------------+------------------+------------------+
    | Arena count    | 8 * num_cores    | 4 * num_cores    | N/A (central +   |
    |                |                  |                  | per-thread)      |
    +----------------+------------------+------------------+------------------+
    | Fragmentation  | High (arenas     | Low (size class  | Low (size class  |
    |                | don't share)     | slabs, decay)    | pages, spans)    |
    +----------------+------------------+------------------+------------------+
    | Return to OS   | Rarely (brk      | Configurable     | Aggressive via   |
    |                | never shrinks)   | dirty decay      | PageHeap         |
    +----------------+------------------+------------------+------------------+
    | Best for HFT?  | No (lock         | YES (default in  | YES (Google,     |
    |                | contention)      | FreeBSD, Rust)   | low latency)     |
    +----------------+------------------+------------------+------------------+
    | Fast-path cost | ~10-20ns         | ~5-15ns          | ~5-10ns          |
    +----------------+------------------+------------------+------------------+

    HFT INSIGHT: Pre-allocate all memory before market open. Use huge pages
    (2MB/1GB) to eliminate TLB misses and page faults. Pin memory with
    mlock() so it is never swapped. Use jemalloc or tcmalloc, NEVER glibc
    ptmalloc2 in a multi-threaded trading system.


=============================================================================
SCENARIO 2: WHAT HAPPENS WHEN YOU CALL send() ON A TCP SOCKET?
=============================================================================

When userspace calls send(fd, buf, len, 0) on a connected TCP socket,
the data traverses the entire network stack before reaching the wire:

    1. USERSPACE -> KERNEL (syscall boundary)
       - copy_from_user(): copy buf into kernel memory (~200ns + memcpy)
       - Validate socket state, check for errors

    2. SOCKET LAYER (struct sock)
       - Append data to socket send buffer (sk->sk_write_queue)
       - Check if send buffer is full (SO_SNDBUF, default ~128KB)
       - If full: block (or EAGAIN if non-blocking)

    3. TCP LAYER (struct tcp_sock)
       - Segment data into MSS-sized chunks (typically 1460B for Ethernet)
       - Add TCP header (20B minimum): seq, ack, flags, window, checksum
       - Update TCP state machine: congestion window, RTT estimates
       - Place segments in retransmit queue (for reliability)

    4. IP LAYER
       - Add IP header (20B): src/dst IP, TTL, protocol, checksum
       - Route lookup (FIB table): determine output interface and next hop
       - Fragment if MTU exceeded (rare with path MTU discovery)

    5. NEIGHBOR/ARP LAYER
       - Resolve next-hop IP to MAC address (ARP cache lookup)
       - If not cached: send ARP request, queue packet (adds ms of delay)

    6. NETWORK DEVICE (NETDEV) LAYER
       - Add Ethernet header (14B): src/dst MAC, EtherType
       - Queue to qdisc (queuing discipline, e.g., pfifo_fast, fq_codel)
       - Call driver's ndo_start_xmit()

    7. NIC DRIVER -> DMA -> WIRE
       - Driver writes descriptor to TX ring buffer
       - NIC reads packet via DMA from host memory
       - NIC computes/offloads checksums (if TSO/GSO enabled)
       - Serializes bits onto the wire

ASCII DIAGRAM - send() Path:

    Application
    +--------------------+
    | send(fd, buf, len) |  Userspace
    +---------+----------+
              |  SYSCALL (copy_from_user)
              v
    +---------+----------+
    | Socket Layer       |  sk_buff allocation
    | sk_write_queue     |  Socket send buffer (~128KB)
    | Check SO_SNDBUF    |
    +---------+----------+
              |
              v
    +---------+----------+
    | TCP Layer          |  Segmentation (MSS ~1460B)
    | Add TCP header     |  Seq/Ack, window, checksum
    | Nagle / cork       |  Coalesce small writes
    | Congestion control |  cwnd check
    +---------+----------+
              |
              v
    +---------+----------+
    | IP Layer           |  Add IP header (20B)
    | Route lookup (FIB) |  Determine nexthop + dev
    | TTL, checksum      |
    +---------+----------+
              |
              v
    +---------+----------+
    | Neighbor (ARP)     |  IP -> MAC resolution
    | Add Ethernet hdr   |  14B: dst MAC, src MAC, type
    +---------+----------+
              |
              v
    +---------+----------+
    | Qdisc              |  Traffic shaping / queuing
    | ndo_start_xmit()   |
    +---------+----------+
              |
              v
    +---------+----------+
    | NIC Driver         |  Write TX descriptor
    | TX Ring Buffer     |  DMA: NIC reads from host RAM
    | HW offloads (TSO)  |  Checksum offload
    +---------+----------+
              |
              v
        ~~~~~~+~~~~~~
        ~  WIRE  ~      Serialized onto physical medium
        ~~~~~~~~~~~~~

    HFT OPTIMIZATION: Kernel bypass (DPDK, ef_vi, Solarflare OpenOnload)
    skips steps 1-6 entirely. Application writes directly to NIC TX ring
    via memory-mapped DMA region. Latency: ~1us (bypass) vs ~5-15us (kernel).


=============================================================================
SCENARIO 3: WHAT HAPPENS ON A CONTEXT SWITCH?
=============================================================================

A context switch occurs when the CPU stops running one process/thread and
starts running another. This is one of the most expensive operations in
a modern OS because it invalidates critical CPU state.

Steps (in order):

    1. SAVE GENERAL-PURPOSE REGISTERS (RAX-R15)
       - Push current process registers onto kernel stack
       - Cost: ~20-30 cycles

    2. SAVE FPU / SSE / AVX STATE (XSAVE)
       - FPU: 108 bytes, SSE: 512 bytes, AVX-512: 2688 bytes
       - Uses XSAVE/XRSTOR for lazy/eager save
       - Cost: ~50-200 cycles (depends on state size)

    3. SAVE SPECIAL REGISTERS
       - FS/GS base (thread-local storage pointer)
       - MSRs (performance counters, etc.)
       - Cost: ~10-20 cycles

    4. SWITCH KERNEL STACK
       - Update TSS (Task State Segment) with new RSP0
       - Cost: ~5-10 cycles

    5. SWITCH PAGE TABLES (CR3 WRITE)
       - Load new process's PGD (Page Global Directory) into CR3
       - Cost: ~50-100 cycles for the write itself
       - NOTE: If switching between threads of SAME process, skip this

    6. TLB FLUSH (or PCID optimization)
       - Without PCID: full TLB flush -- all cached translations lost
       - With PCID: tag TLB entries with process ID, no flush needed
       - Cost without PCID: ~1000-5000 cycles (TLB refill misses)
       - Cost with PCID: ~0 cycles (hardware tags, no flush)

    7. RESTORE NEW PROCESS STATE
       - Load new GP registers, FPU/SSE state, special registers
       - Cost: ~50-200 cycles

    8. PIPELINE FLUSH + BRANCH PREDICTOR POLLUTION
       - Instruction pipeline is drained (all in-flight ops discarded)
       - Branch predictor history is stale (wrong predictions for ~100 branches)
       - L1 instruction cache: new code pages must be fetched
       - Cost: ~200-2000 cycles of "warm-up" penalty

ASCII DIAGRAM - Context Switch:

    Process A (running)                    Process B (ready)
    +-------------------+                  +-------------------+
    | User code running |                  | Saved in PCB:     |
    | RAX=0x42, RBX=... |                  | RAX=0x7F, RBX=...|
    | CR3=PGD_A         |                  | CR3=PGD_B         |
    | FPU/SSE state     |                  | FPU/SSE state     |
    +--------+----------+                  +-------------------+
             |                                      ^
             | Timer interrupt / yield / block      |
             v                                      |
    +--------+----------------------------------+   |
    | 1. Save GP regs  (RAX-R15)   ~20-30 cyc  |   |
    | 2. XSAVE FPU/SSE/AVX        ~50-200 cyc  |   |
    | 3. Save FS/GS base, MSRs    ~10-20 cyc   |   |
    | 4. Switch kernel stack       ~5-10 cyc    |   |
    | 5. Write CR3 = PGD_B         ~50-100 cyc  |   |
    | 6. TLB flush (or PCID skip)  ~0-5000 cyc  |   |
    | 7. XRSTOR + load GP regs    ~50-200 cyc   |   |
    | 8. Pipeline flush penalty    ~200-2000 cyc |   |
    +-------------------------------------------+   |
             |                                      |
             +--------------------------------------+
             |
             v
    +--------+----------+
    | Process B running |
    | RAX=0x7F, RBX=... |
    | New TLB filling   |
    | Pipeline warming  |
    +-------------------+

    COST BREAKDOWN:
    +------------------------------+--------+-----------+
    | Step                         | Cycles | Time @4GHz|
    +------------------------------+--------+-----------+
    | Save/restore GP registers    |   50   |   12.5ns  |
    | XSAVE/XRSTOR (AVX-512)      |  200   |   50.0ns  |
    | CR3 write + TLB flush (PCID) |  100   |   25.0ns  |
    | CR3 write + TLB flush (none) | 3000   |  750.0ns  |
    | Pipeline + branch pred warmup| 1000   |  250.0ns  |
    | Cache pollution (L1i/L1d)    | 2000   | 500.0ns+  |
    +------------------------------+--------+-----------+
    | TOTAL (with PCID)            | ~1500  |  ~0.5us   |
    | TOTAL (without PCID)         | ~5000  |  ~1.5us   |
    | TOTAL (+ cache warmup)       |~10000  |  ~2-5us   |
    +------------------------------+--------+-----------+

    HFT INSIGHT: Pin trading threads to dedicated cores with isolcpus
    and nohz_full. Never allow the scheduler to context-switch your
    hot-path thread. Use SCHED_FIFO with highest priority. The 2-5us
    of a context switch is an eternity when your target tick-to-trade
    latency is 1-5us total.


=============================================================================
SCENARIO 4: WHAT HAPPENS WHEN A NETWORK PACKET ARRIVES?
=============================================================================

When a packet arrives at the NIC, it must traverse the entire receive
path before reaching the application:

    1. NIC RECEIVES FRAME
       - PHY decodes electrical/optical signal into bits
       - MAC layer checks FCS (Frame Check Sequence)
       - NIC writes packet data via DMA to host memory (pre-allocated ring)

    2. NIC SIGNALS CPU
       - Raise hardware interrupt (IRQ) on the assigned CPU core
       - Interrupt handler runs in hard-IRQ context (interrupts disabled)
       - In NAPI: disable further interrupts, schedule softIRQ (polling)

    3. NAPI POLLING (softIRQ context)
       - net_rx_action() polls NIC for up to budget packets (default 64)
       - Allocate sk_buff for each packet
       - Pull packet from DMA ring into sk_buff
       - When done (ring empty or budget exhausted), re-enable interrupts

    4. PROTOCOL STACK PROCESSING
       - Ethernet: strip L2 header, determine L3 protocol (EtherType)
       - IP: validate header, check destination, decrement TTL
       - TCP: match to socket (4-tuple lookup), validate seq/ack/checksum
       - TCP: add data to socket receive buffer (sk->sk_receive_queue)
       - Update TCP state: send ACK, adjust window

    5. WAKE BLOCKED PROCESS
       - If application is blocked in recv()/read()/epoll_wait():
         Signal the wait queue, schedule the process to run
       - If using busy-polling: application is already spinning on the
         socket and picks up data immediately (no wake needed)

ASCII DIAGRAM - Packet Receive Path:

        ~~~~~~~~~~~~~
        ~  WIRE  ~      Electrical/optical signal
        ~~~~~~+~~~~~~
              |
              v
    +---------+----------+
    | NIC (PHY + MAC)    |  Decode, check FCS
    | RX Ring Buffer     |  DMA write to pre-allocated host memory
    | Descriptor update  |  Mark descriptor as "packet ready"
    +---------+----------+
              |
              v  INTERRUPT (IRQ)
    +---------+----------+
    | Hard IRQ Handler   |  Minimal work: disable IRQ, schedule NAPI
    | napi_schedule()    |  Runs with interrupts disabled (~1us)
    +---------+----------+
              |
              v  SOFTIRQ
    +---------+----------+
    | NAPI Poll Loop     |  net_rx_action()
    | Budget: 64 pkts    |  Process packets in batch
    | Alloc sk_buff      |  Build kernel packet structure
    +---------+----------+
              |
              v
    +---------+----------+
    | Ethernet (L2)      |  Strip Ethernet header
    | eth_type_trans()   |  Determine protocol (IPv4/IPv6/ARP)
    +---------+----------+
              |
              v
    +---------+----------+
    | IP (L3)            |  ip_rcv() -> ip_rcv_finish()
    | Validate header    |  Check dest IP, routing decision
    | Netfilter hooks    |  iptables/nftables processing
    +---------+----------+
              |
              v
    +---------+----------+
    | TCP (L4)           |  tcp_v4_rcv()
    | 4-tuple lookup     |  Match: {src_ip,src_port,dst_ip,dst_port}
    | Seq/Ack validate   |  In-order? Retransmit? SACK?
    | Checksum verify    |  (may be HW-offloaded)
    +---------+----------+
              |
              v
    +---------+----------+
    | Socket Recv Buffer |  sk->sk_receive_queue
    | (SO_RCVBUF ~128KB) |  Data ready for application
    +---------+----------+
              |
              v
    +---------+----------+
    | Wake Process       |  wake_up_interruptible()
    | (if blocked in     |  Schedule process, context switch
    |  recv/epoll_wait)  |
    +---------+----------+
              |
              v
    +---------+----------+
    | Application recv() |  copy_to_user(): kernel -> userspace
    | Returns data       |
    +--------------------+


INTERRUPT vs POLLING COMPARISON:

    +-------------------+-------------------+-------------------+
    | Aspect            | Interrupt-Driven  | Busy Polling      |
    +-------------------+-------------------+-------------------+
    | CPU when idle     | 0% (sleeping)     | 100% (spinning)   |
    | Wake-up latency   | 5-15us            | <1us              |
    | Throughput (high)  | Good (NAPI batch) | Best (no IRQ)    |
    | Power efficiency  | Good              | Terrible          |
    | Jitter            | High (IRQ coales.)| Very low          |
    | HFT suitability   | No (too slow)     | YES (dedicated    |
    |                   |                   | core, no jitter)  |
    +-------------------+-------------------+-------------------+

    HFT INSIGHT: Use kernel bypass (DPDK, ef_vi, Solarflare OpenOnload).
    Application polls NIC RX ring directly via mmap'd DMA region.
    Steps 2-5 are eliminated entirely. Latency: ~200ns from wire to app.


=============================================================================
HFT RELEVANCE
=============================================================================

Each "what happens when" scenario maps to a specific latency bottleneck:

    malloc:    Pre-allocate everything. A single page fault costs 1-5us.
    send:      Kernel bypass eliminates 5-15us of stack traversal.
    ctx switch: Core pinning prevents the 2-5us context switch penalty.
    pkt recv:  Busy-poll or bypass cuts wire-to-app from 10-20us to <1us.

In a tick-to-trade budget of 1-5us total, ANY of these "what happens when"
paths happening on the hot path blows the budget.


=============================================================================
INTERVIEW Q&A
=============================================================================

INTERVIEW: Q: Walk me through what happens when you call malloc(16).
           A: First, the allocator checks the thread-local cache (tcache
              in glibc 2.26+) for a free chunk of the right size class.
              This is the fast path -- no locks, about 5-10ns. If tcache
              is empty, it checks the arena bins: fastbin for small sizes,
              then smallbin, unsorted bin, and finally the top chunk. These
              require the arena lock in ptmalloc2, adding contention. If no
              memory is available, the allocator calls brk() to extend the
              heap (for small allocations) or mmap() for large ones (>=128KB
              by default). The OS creates virtual address space but does NOT
              allocate physical memory yet. On first access, a page fault
              triggers the kernel to allocate and zero-fill a physical page.
              In HFT we avoid all of this on the hot path by pre-allocating
              memory pools, using huge pages, and pinning with mlock().

INTERVIEW: Q: Describe the full path of send() on a TCP socket.
           A: send() enters the kernel via syscall, and copy_from_user()
              copies data from userspace to kernel memory. The socket layer
              appends data to the send buffer (sk_write_queue). TCP segments
              the data into MSS-sized chunks (~1460B), adds headers, manages
              congestion window, and queues segments for retransmission. The
              IP layer adds its header and performs a route lookup. The
              neighbor layer resolves the next-hop to a MAC address. The
              device layer queues the packet through the qdisc and calls the
              driver, which writes a TX descriptor to the NIC ring buffer.
              The NIC reads the packet via DMA and serializes it onto the
              wire. Total latency: 5-15us. HFT systems use kernel bypass
              to write directly to the NIC, achieving ~1us latency.

INTERVIEW: Q: What makes a context switch expensive? How do you avoid them?
           A: A context switch saves and restores GP registers (~50 cycles),
              FPU/SSE/AVX state via XSAVE (~200 cycles), switches page
              tables by writing CR3 (~100 cycles), and on CPUs without PCID
              support, flushes the TLB (~3000 cycles of refill cost). The
              instruction pipeline is also flushed, and the branch predictor
              history becomes stale, adding ~1000 cycles of warmup. Total
              cost: 1-5us including cache warmup. To avoid this in HFT:
              pin threads to isolated cores (isolcpus), use SCHED_FIFO,
              disable timer ticks (nohz_full), and use busy-poll so the
              thread never blocks and never gets descheduled.

INTERVIEW: Q: Walk me through what happens when a network packet arrives.
           A: The NIC receives the frame, checks the FCS, and writes the
              packet via DMA into a pre-allocated ring buffer in host
              memory. It then raises a hardware interrupt. The hard IRQ
              handler does minimal work: disables further interrupts and
              schedules NAPI (softIRQ). The NAPI poll loop processes up
              to 64 packets per batch, creating sk_buff structures. Each
              packet goes through the Ethernet layer (strip L2 header),
              IP layer (validate, route), and TCP layer (4-tuple socket
              lookup, sequence validation, checksum). Data is appended to
              the socket receive buffer. If a process is blocked in
              recv() or epoll_wait(), it is woken up and scheduled. The
              process then calls recv(), which copies data from kernel to
              userspace. Total: 5-20us. Kernel bypass eliminates steps
              2-5, achieving ~200ns wire-to-application latency.

INTERVIEW: Q: Why do HFT firms prefer jemalloc or tcmalloc over glibc?
           A: glibc ptmalloc2 uses per-arena mutexes. Under heavy
              multi-threaded allocation, threads contend on the arena lock,
              causing latency spikes of 10-100us. jemalloc uses per-size-
              class locks (finer granularity) and tcmalloc uses per-thread
              caches with lock-free fast paths. Both have better
              fragmentation characteristics and can return memory to the OS
              more aggressively. For HFT, predictable allocation latency
              matters more than average throughput -- a single 100us lock
              contention spike during trading can cost real money.
"""

import ctypes
import ctypes.util
import multiprocessing
import os
import platform
import resource
import socket
import struct
import sys
import threading
import time

IS_LINUX = platform.system() == "Linux"
IS_MACOS = platform.system() == "Darwin"


# =============================================================================
# DEMO 1: Simulate/Trace malloc Allocation Path
# =============================================================================

def demo_1_malloc_trace():
    """
    Simulate and trace the malloc allocation path by observing memory
    stats before and after allocations of various sizes. Shows the
    brk vs mmap threshold and how the allocator manages memory.
    """
    print("=" * 70)
    print("DEMO 1: MALLOC ALLOCATION PATH TRACE")
    print("=" * 70)

    # Get current memory usage via resource module
    def get_mem_stats():
        usage = resource.getrusage(resource.RUSAGE_SELF)
        return {
            "max_rss_kb": usage.ru_maxrss // 1024 if IS_LINUX else usage.ru_maxrss,
            "minor_faults": usage.ru_minflt,
            "major_faults": usage.ru_majflt,
        }

    print("\n  Tracing allocation path for different sizes...\n")
    print(f"  {'Alloc Size':<18} {'Time (ns)':>10} {'Minor Faults':>14} "
          f"{'Likely Path':<25}")
    print(f"  {'-'*18} {'-'*10} {'-'*14} {'-'*25}")

    # Test allocations of various sizes to show different paths
    test_sizes = [
        (16,       "tcache/fastbin (tiny)"),
        (256,      "smallbin"),
        (4096,     "bin / top chunk"),
        (65536,    "top chunk / brk extend"),
        (131072,   "mmap threshold (128KB)"),
        (1048576,  "mmap (1MB, large)"),
        (16777216, "mmap (16MB, huge)"),
    ]

    for size, expected_path in test_sizes:
        before = get_mem_stats()

        start = time.perf_counter_ns()
        # Use ctypes to call malloc directly (bypasses Python memory manager)
        libc = ctypes.CDLL(ctypes.util.find_library("c"))
        libc.malloc.restype = ctypes.c_void_p
        libc.malloc.argtypes = [ctypes.c_size_t]
        libc.free.argtypes = [ctypes.c_void_p]

        ptr = libc.malloc(size)
        elapsed = time.perf_counter_ns() - start

        after = get_mem_stats()
        fault_delta = after["minor_faults"] - before["minor_faults"]

        if ptr:
            # Touch the memory to trigger page faults
            ctypes.memset(ptr, 0x42, min(size, 4096))
            libc.free(ptr)

        print(f"  {size:>12,} B   {elapsed:>10,} {fault_delta:>14} "
              f"{expected_path:<25}")

    # Show the internal brk/mmap decision
    print(f"""
  ANALYSIS:
  ---------
  - Tiny allocations (16-256B) hit thread cache or fastbins -- very fast.
  - Medium allocations (4KB-64KB) may extend the heap via brk().
  - Large allocations (>=128KB by default) use mmap() -- each gets its own
    virtual memory region that can be independently returned to the OS.
  - Page faults occur on first touch, not on malloc() itself.
  - The mmap threshold is tunable: M_MMAP_THRESHOLD in mallopt().

  HFT STRATEGY:
  - Pre-allocate all memory pools at startup (before market open)
  - Use mlockall(MCL_CURRENT | MCL_FUTURE) to prevent page faults
  - Use huge pages (2MB) to reduce TLB misses: mmap with MAP_HUGETLB
  - Never call malloc/free on the hot path -- use object pools
""")


# =============================================================================
# DEMO 2: Trace the send() Syscall Path
# =============================================================================

def demo_2_send_trace():
    """
    Trace the send() syscall path by examining socket buffer sizes,
    TCP state, and measuring the time through the kernel stack.
    """
    print("=" * 70)
    print("DEMO 2: TCP send() PATH TRACE")
    print("=" * 70)

    # Create a TCP socket pair using socketpair or loopback
    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_sock.bind(("127.0.0.1", 0))
    port = server_sock.getsockname()[1]
    server_sock.listen(1)

    client_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    client_sock.connect(("127.0.0.1", port))

    conn_sock, _ = server_sock.accept()

    # Examine socket buffer sizes
    sndbuf = client_sock.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
    rcvbuf = conn_sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)

    print(f"\n  Socket Configuration:")
    print(f"    Send buffer (SO_SNDBUF):  {sndbuf:>10,} bytes")
    print(f"    Recv buffer (SO_RCVBUF):  {rcvbuf:>10,} bytes")

    # Disable Nagle algorithm (common in HFT)
    client_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    nodelay = client_sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY)
    print(f"    TCP_NODELAY:              {'ON' if nodelay else 'OFF'}")

    # Trace sends of different sizes
    print(f"\n  Tracing send() for different payload sizes...\n")
    print(f"  {'Payload':<15} {'send() ns':>12} {'Layers Traversed':<40}")
    print(f"  {'-'*15} {'-'*12} {'-'*40}")

    test_payloads = [
        (1,      "Socket->TCP(1 seg)->IP->ETH->NIC"),
        (100,    "Socket->TCP(1 seg)->IP->ETH->NIC"),
        (1460,   "Socket->TCP(1 MSS)->IP->ETH->NIC"),
        (2920,   "Socket->TCP(2 segs)->IP->ETH->NIC"),
        (65536,  "Socket->TCP(~45 segs)->IP->ETH->NIC"),
    ]

    for size, layers in test_payloads:
        data = b"X" * size

        start = time.perf_counter_ns()
        client_sock.sendall(data)
        elapsed = time.perf_counter_ns() - start

        # Drain on receiver side
        received = 0
        conn_sock.setblocking(False)
        while received < size:
            try:
                chunk = conn_sock.recv(65536)
                if not chunk:
                    break
                received += len(chunk)
            except BlockingIOError:
                time.sleep(0.0001)
                continue
        conn_sock.setblocking(True)

        print(f"  {size:>10,} B    {elapsed:>10,}  {layers}")

    # Show TCP stack layer costs
    print(f"""
  TCP STACK LAYER COST BREAKDOWN (approximate):
  +------------------------------+-----------+
  | Layer                        | Cost      |
  +------------------------------+-----------+
  | Syscall entry + copy_from_usr| ~200-500ns|
  | Socket buffer enqueue        | ~50-100ns |
  | TCP segmentation + headers   | ~100-300ns|
  | IP header + route lookup     | ~50-150ns |
  | Ethernet + qdisc             | ~50-100ns |
  | Driver + DMA setup           | ~100-300ns|
  +------------------------------+-----------+
  | Total (kernel TCP)           | ~1-5us    |
  | Kernel bypass (DPDK/ef_vi)   | ~0.3-1us  |
  +------------------------------+-----------+

  HFT KEY POINTS:
  - TCP_NODELAY disables Nagle (no coalescing delay on small sends)
  - Smaller SO_SNDBUF reduces bufferbloat but risks blocking
  - Kernel bypass skips ALL layers -- DMA directly from app buffer
  - Busy-poll on receive side (SO_BUSY_POLL) avoids interrupt latency
""")

    client_sock.close()
    conn_sock.close()
    server_sock.close()


# =============================================================================
# DEMO 3: Measure Context Switch Overhead Between Processes
# =============================================================================

def demo_3_context_switch():
    """
    Measure context switch overhead using pipe ping-pong between two
    processes. Each round-trip forces two context switches.
    """
    print("=" * 70)
    print("DEMO 3: CONTEXT SWITCH OVERHEAD MEASUREMENT")
    print("=" * 70)

    num_switches = 10000

    # Create two pipes for ping-pong
    r1, w1 = os.pipe()  # Parent writes, child reads
    r2, w2 = os.pipe()  # Child writes, parent reads

    pid = os.fork()

    if pid == 0:
        # Child process: read from r1, write to w2
        os.close(w1)
        os.close(r2)
        for _ in range(num_switches):
            os.read(r1, 1)
            os.write(w2, b"y")
        os.close(r1)
        os.close(w2)
        os._exit(0)
    else:
        # Parent process: write to w1, read from r2
        os.close(r1)
        os.close(w2)

        # Warmup
        for _ in range(100):
            os.write(w1, b"x")
            os.read(r2, 1)

        # Measure
        start = time.perf_counter_ns()
        for _ in range(num_switches):
            os.write(w1, b"x")
            os.read(r2, 1)
        elapsed = time.perf_counter_ns() - start

        os.close(w1)
        os.close(r2)
        os.waitpid(pid, 0)

        # Each round-trip involves 2 context switches
        total_switches = num_switches * 2
        ns_per_switch = elapsed / total_switches
        us_per_switch = ns_per_switch / 1000

        print(f"\n  Measurement Method: Pipe ping-pong between processes")
        print(f"  Round-trips:        {num_switches:,}")
        print(f"  Total ctx switches: {total_switches:,}")
        print(f"  Total time:         {elapsed / 1_000_000:.2f} ms")
        print(f"  Per context switch: {ns_per_switch:.0f} ns ({us_per_switch:.2f} us)")

        # Now measure thread context switch for comparison
        barrier = threading.Barrier(2)
        thread_count = [0]
        thread_done = threading.Event()

        def thread_worker(r, w, n):
            for _ in range(n):
                os.read(r, 1)
                os.write(w, b"y")

        tr1, tw1 = os.pipe()
        tr2, tw2 = os.pipe()

        t = threading.Thread(target=thread_worker, args=(tr1, tw2, num_switches))
        t.start()

        # Warmup
        for _ in range(100):
            os.write(tw1, b"x")
            os.read(tr2, 1)

        start = time.perf_counter_ns()
        for _ in range(num_switches):
            os.write(tw1, b"x")
            os.read(tr2, 1)
        thread_elapsed = time.perf_counter_ns() - start

        t.join()
        os.close(tr1)
        os.close(tw1)
        os.close(tr2)
        os.close(tw2)

        thread_ns = thread_elapsed / (num_switches * 2)

        print(f"\n  Thread context switch: {thread_ns:.0f} ns ({thread_ns/1000:.2f} us)")
        print(f"  Process ctx switch:   {ns_per_switch:.0f} ns ({us_per_switch:.2f} us)")

        if ns_per_switch > 0:
            ratio = ns_per_switch / max(thread_ns, 1)
            print(f"  Process/Thread ratio: {ratio:.1f}x")

        print(f"""
  WHY THREADS ARE FASTER:
  - Thread switch: same address space, NO CR3 write, NO TLB flush
  - Process switch: different address space, CR3 write + TLB flush
  - With PCID, the TLB flush cost is greatly reduced

  HFT CONTEXT SWITCH BUDGET:
  - Target tick-to-trade: 1-5 us
  - Single context switch: 1-5 us (BLOWS THE ENTIRE BUDGET)
  - Solution: pin threads, isolcpus, SCHED_FIFO, nohz_full
  - Never let the scheduler touch your hot-path core
""")


# =============================================================================
# DEMO 4: Simulate/Visualize the Packet Receive Path
# =============================================================================

def demo_4_packet_path():
    """
    Simulate and visualize the packet receive path by sending data
    through a loopback socket and measuring latency at each observable
    stage. Shows interrupt vs polling comparison.
    """
    print("=" * 70)
    print("DEMO 4: PACKET RECEIVE PATH VISUALIZATION")
    print("=" * 70)

    # Create TCP connection on loopback
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    port = server.getsockname()[1]
    server.listen(1)

    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    client.connect(("127.0.0.1", port))

    conn, _ = server.accept()
    conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    # Simulate packet path with timestamps
    print("\n  Simulating packet receive path (loopback)...\n")
    print("  Each step shows the layer and approximate real-world cost:\n")

    path_steps = [
        ("NIC PHY/MAC",       "Decode signal, check FCS",              "~50ns"),
        ("DMA to ring buf",   "NIC writes pkt to host memory via DMA", "~100-200ns"),
        ("Hard IRQ",          "Minimal: disable IRQ, schedule NAPI",   "~500ns-1us"),
        ("NAPI softIRQ",      "Poll NIC, alloc sk_buff, batch process","~1-2us"),
        ("Ethernet (L2)",     "Strip header, determine protocol",      "~50ns"),
        ("IP (L3)",           "Validate, route, netfilter",            "~100-200ns"),
        ("TCP (L4)",          "4-tuple lookup, seq check, checksum",   "~200-500ns"),
        ("Socket recv buf",   "Enqueue to sk_receive_queue",           "~50-100ns"),
        ("Wake process",      "wake_up + context switch (if blocked)", "~1-5us"),
        ("copy_to_user",      "Kernel to userspace copy",              "~100-500ns"),
    ]

    total_min = 0
    for step_name, description, cost_str in path_steps:
        # Parse minimum cost for total
        cost_val = cost_str.replace("~", "").split("-")[0].split("us")[0].split("ns")[0]
        try:
            val = float(cost_val)
            if "us" in cost_str:
                total_min += val * 1000
            else:
                total_min += val
        except ValueError:
            pass

        print(f"    [{step_name:<18}] {description:<45} {cost_str}")

    print(f"\n    Total estimated: ~{total_min/1000:.1f}-20us (interrupt-driven)")
    print(f"    With kernel bypass: ~0.2-1us (poll NIC ring directly)")

    # Measure actual loopback round-trip
    print("\n  Measuring actual loopback latency...\n")

    iterations = 10000
    payload = b"X" * 64  # Small payload to minimize copy time

    # Warmup
    for _ in range(1000):
        client.sendall(payload)
        conn.recv(len(payload))

    latencies = []
    for _ in range(iterations):
        start = time.perf_counter_ns()
        client.sendall(payload)
        conn.recv(len(payload))
        elapsed = time.perf_counter_ns() - start
        latencies.append(elapsed)

    latencies.sort()
    p50 = latencies[len(latencies) // 2]
    p99 = latencies[int(len(latencies) * 0.99)]
    p999 = latencies[int(len(latencies) * 0.999)]
    avg = sum(latencies) // len(latencies)
    minimum = latencies[0]

    print(f"  Loopback round-trip latency ({iterations:,} iterations, 64B payload):")
    print(f"    Min:    {minimum:>10,} ns ({minimum/1000:.1f} us)")
    print(f"    p50:    {p50:>10,} ns ({p50/1000:.1f} us)")
    print(f"    p99:    {p99:>10,} ns ({p99/1000:.1f} us)")
    print(f"    p99.9:  {p999:>10,} ns ({p999/1000:.1f} us)")
    print(f"    Avg:    {avg:>10,} ns ({avg/1000:.1f} us)")

    print(f"""
  NOTE: Loopback bypasses NIC hardware, so actual latency is lower than
  real network. On real hardware with kernel stack:
    - Ethernet (1GbE):  ~50-100us wire-to-wire
    - Ethernet (10GbE): ~10-30us wire-to-wire
    - Kernel bypass:    ~1-5us wire-to-wire
    - FPGA:             ~0.1-1us wire-to-wire

  INTERRUPT vs BUSY-POLL:
    Interrupt: process sleeps, woken by IRQ -> ctx switch -> recv()
    Busy-poll: process spins on socket, picks up data immediately
    SO_BUSY_POLL socket option: kernel polls NIC in recv() context
""")

    client.close()
    conn.close()
    server.close()


# =============================================================================
# DEMO 5: Allocator Comparison - Small vs Large, brk vs mmap
# =============================================================================

def demo_5_allocator_comparison():
    """
    Compare allocation patterns for small vs large sizes, showing the
    brk vs mmap threshold behavior and allocation timing differences.
    """
    print("=" * 70)
    print("DEMO 5: ALLOCATOR COMPARISON - brk vs mmap THRESHOLD")
    print("=" * 70)

    libc = ctypes.CDLL(ctypes.util.find_library("c"))
    libc.malloc.restype = ctypes.c_void_p
    libc.malloc.argtypes = [ctypes.c_size_t]
    libc.free.argtypes = [ctypes.c_void_p]
    libc.calloc.restype = ctypes.c_void_p
    libc.calloc.argtypes = [ctypes.c_size_t, ctypes.c_size_t]
    libc.realloc.restype = ctypes.c_void_p
    libc.realloc.argtypes = [ctypes.c_void_p, ctypes.c_size_t]

    # Test 1: Allocation speed by size
    print("\n  [Test 1] Allocation speed by size (100,000 iterations):\n")
    print(f"  {'Size':<14} {'malloc ns':>10} {'free ns':>10} "
          f"{'Likely Mechanism':<25}")
    print(f"  {'-'*14} {'-'*10} {'-'*10} {'-'*25}")

    alloc_sizes = [16, 64, 256, 1024, 4096, 32768, 131072, 524288]
    n_iters = 100_000

    for size in alloc_sizes:
        # Warmup: allocate and free to prime caches
        ptrs = []
        for _ in range(100):
            p = libc.malloc(size)
            if p:
                ptrs.append(p)
        for p in ptrs:
            libc.free(p)

        # Measure malloc
        start = time.perf_counter_ns()
        ptrs = []
        for _ in range(n_iters):
            p = libc.malloc(size)
            if p:
                ptrs.append(p)
        malloc_elapsed = time.perf_counter_ns() - start

        # Measure free
        start = time.perf_counter_ns()
        for p in ptrs:
            libc.free(p)
        free_elapsed = time.perf_counter_ns() - start

        malloc_ns = malloc_elapsed / n_iters
        free_ns = free_elapsed / n_iters

        if size < 1024:
            mechanism = "tcache/fastbin (brk)"
        elif size < 131072:
            mechanism = "bins/top chunk (brk)"
        else:
            mechanism = "mmap (direct)"

        size_str = f"{size:>8,} B"
        if size >= 1024:
            size_str = f"{size//1024:>5} KB   "
        print(f"  {size_str:<14} {malloc_ns:>10.1f} {free_ns:>10.1f} "
              f"{mechanism:<25}")

    # Test 2: Fragmentation pattern
    print(f"\n  [Test 2] Allocation address patterns (brk vs mmap):\n")

    sizes_to_check = [64, 4096, 262144]
    for size in sizes_to_check:
        ptrs = []
        for _ in range(5):
            p = libc.malloc(size)
            if p:
                ptrs.append(p)

        if len(ptrs) >= 2:
            gaps = []
            for i in range(1, len(ptrs)):
                gap = abs(ptrs[i] - ptrs[i - 1])
                gaps.append(gap)

            avg_gap = sum(gaps) // len(gaps) if gaps else 0
            contiguous = all(g < size * 4 for g in gaps)

            label = "brk (contiguous)" if contiguous else "mmap (scattered)"
            print(f"    Size {size:>8,}B: addrs={[hex(p) for p in ptrs[:3]]}...")
            print(f"      Avg gap: {avg_gap:,}B  Pattern: {label}")

        for p in ptrs:
            libc.free(p)

    # Test 3: Allocation reuse
    print(f"\n  [Test 3] Free-list reuse (malloc -> free -> malloc same size):\n")

    for size in [32, 256, 4096]:
        p1 = libc.malloc(size)
        libc.free(p1)
        p2 = libc.malloc(size)
        reused = (p1 == p2)
        print(f"    Size {size:>5}B: ptr1={hex(p1 or 0)} ptr2={hex(p2 or 0)} "
              f"reused={reused}")
        if p2:
            libc.free(p2)

    print(f"""
  KEY OBSERVATIONS:
  -----------------
  1. Small allocations (<128KB) use brk() -- contiguous, cached, fast.
  2. Large allocations (>=128KB) use mmap() -- scattered, slower, but
     can be returned to OS independently.
  3. Free-list reuse: freed chunks are recycled for same-size allocs.
  4. mmap allocations are ~2-10x slower due to syscall + VMA creation.

  HFT ALLOCATOR STRATEGY:
  - Replace glibc with jemalloc or tcmalloc (less lock contention)
  - Pre-allocate fixed-size object pools (no allocator overhead at all)
  - Use huge pages (2MB) via mmap(MAP_HUGETLB) for large buffers
  - mlock() all trading memory to prevent page faults
  - Monitor RSS and page fault counts in production (perf stat)
""")


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================

def print_takeaways():
    """Print key takeaways for HFT interviews."""
    print("=" * 70)
    print("  KEY TAKEAWAYS: 'WHAT HAPPENS WHEN' FOR HFT INTERVIEWS")
    print("=" * 70)
    print("""
  1. malloc(16): Thread cache -> arena bins -> brk/mmap -> page fault.
     HFT fix: pre-allocate everything, huge pages, mlock(), object pools.
     Never call malloc on the hot path.

  2. send() on TCP: User buf -> socket buf -> TCP segment -> IP -> ETH
     -> driver -> NIC DMA -> wire. Total: 5-15us through kernel stack.
     HFT fix: kernel bypass (DPDK, ef_vi). Direct NIC DMA: ~1us.

  3. Context switch: Save regs + XSAVE + CR3 write + TLB flush +
     pipeline flush = 1-5us total. Destroys CPU cache warmth.
     HFT fix: isolcpus, core pinning, SCHED_FIFO, nohz_full.
     Never let the scheduler touch your trading core.

  4. Packet arrives: NIC DMA -> IRQ -> NAPI poll -> L2/L3/L4 -> socket
     buf -> wake process -> copy_to_user. Total: 5-20us.
     HFT fix: kernel bypass + busy-poll = ~200ns wire-to-app.

  5. COMMON THEME: Every "what happens when" answer reveals layers of
     abstraction that add latency. HFT systems systematically eliminate
     each layer: bypass the allocator, bypass the kernel network stack,
     bypass the scheduler, bypass interrupt-driven I/O.

  6. INTERVIEW TIP: When asked "what happens when X," trace the FULL
     path from userspace to hardware and back. Show you understand every
     layer. Then explain how HFT systems short-circuit each layer.

  7. NUMBERS TO KNOW:
     - malloc (cached):     ~5-10ns
     - malloc (brk):        ~1-10us
     - Page fault:          ~1-5us
     - send() (kernel):     ~5-15us
     - send() (bypass):     ~0.3-1us
     - Context switch:      ~1-5us
     - Packet recv (IRQ):   ~5-20us
     - Packet recv (bypass):~0.2-1us
""")


# =============================================================================
# MAIN
# =============================================================================

def main():
    print("=" * 70)
    print("  BONUS 02: 'WHAT HAPPENS WHEN' DEEP DIVES")
    print(f"  Platform: {platform.system()} {platform.machine()}")
    print(f"  Python:   {sys.version.split()[0]}")
    print("=" * 70)

    demos = [
        ("Demo 1: malloc Allocation Path Trace",   demo_1_malloc_trace),
        ("Demo 2: TCP send() Path Trace",          demo_2_send_trace),
        ("Demo 3: Context Switch Overhead",         demo_3_context_switch),
        ("Demo 4: Packet Receive Path",             demo_4_packet_path),
        ("Demo 5: Allocator Comparison (brk/mmap)", demo_5_allocator_comparison),
    ]

    for name, func in demos:
        try:
            func()
        except Exception as e:
            print(f"\n  ERROR in {name}: {e}")
            import traceback
            traceback.print_exc()
            print()

    print_takeaways()


if __name__ == "__main__":
    main()


# =============================================================================
# FURTHER READING
# =============================================================================
# - sploitfun, "Understanding glibc malloc" — the tcache/fastbin/arena/top-
#   chunk path a malloc(16) request actually walks inside ptmalloc2.
#   https://sploitfun.wordpress.com/2015/02/10/understanding-glibc-malloc/
# - packagecloud, "Monitoring and Tuning the Linux Networking Stack:
#   Sending Data" — send() traced from the socket layer through qdisc to
#   the NIC TX ring, function by function.
#   https://blog.packagecloud.io/monitoring-tuning-linux-networking-stack-sending-data/
# - Coding Confessions, "Linux Context Switches: The Truth About TLB
#   Flushes" — when a switch flushes the TLB, when PCID/ASID avoids it, and
#   why the measured cost varies so much.
#   https://blog.codingconfessions.com/p/linux-context-switches-the-truth
# - packagecloud, "Monitoring and Tuning the Linux Networking Stack:
#   Receiving Data" — packet arrival from NIC DMA and IRQ through NAPI,
#   softirq, and the protocol stack up to the socket.
#   https://blog.packagecloud.io/monitoring-tuning-linux-networking-stack-receiving-data/
# =============================================================================
