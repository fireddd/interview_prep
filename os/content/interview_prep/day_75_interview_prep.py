#!/usr/bin/env python3
"""
=============================================================================
Day 75: CAPSTONE INTERVIEW PREPARATION - HFT Systems & OS Deep Dive
=============================================================================
Target Firms: HRT, Jane Street, Jump Trading, Citadel, Two Sigma, Tower

This is the final capstone session. Everything from 74 days of OS study
converges here. You should be able to answer any question below in under
60 seconds, whiteboard any deep-dive in under 10 minutes, and spot every
bug in under 2 minutes.

=============================================================================
SECTION 1: RAPID-FIRE QUESTIONS (20 Questions, 30-Second Answers)
=============================================================================

Q1: What is the difference between a process and a thread?
A:  A process is an isolated execution unit with its own virtual address
    space, file descriptors, and signal handlers. A thread shares the
    process address space and resources but has its own stack, registers,
    and thread-local storage. Threads are cheaper to create/switch (~1us
    vs ~10us for processes) because they skip TLB flushes and page table
    switches.

Q2: What is a context switch and why is it expensive?
A:  A context switch saves the current task's registers, stack pointer,
    and program counter, then restores another task's state. It is expensive
    because it flushes pipeline state, pollutes CPU caches (L1/L2/L3), and
    for process switches, invalidates TLB entries forcing page table walks
    on the next memory accesses. Cost: ~1-10us.

Q3: Explain the difference between preemptive and cooperative scheduling.
A:  Preemptive scheduling uses timer interrupts to forcibly suspend a
    running task and schedule another (Linux CFS does this). Cooperative
    scheduling relies on tasks voluntarily yielding the CPU. HFT prefers
    cooperative or busy-wait patterns because preemption introduces
    unpredictable latency jitter.

Q4: What is a TLB and why does it matter for performance?
A:  The Translation Lookaside Buffer is a CPU cache for virtual-to-physical
    address mappings. A TLB miss triggers a page table walk (4 levels on
    x86-64) costing ~10-100ns. HFT uses huge pages (2MB/1GB) to reduce
    TLB pressure since fewer entries cover the entire working set.

Q5: How does virtual memory work at a high level?
A:  Each process sees a contiguous virtual address space. The MMU translates
    virtual addresses to physical frames using multi-level page tables.
    Pages can be resident in RAM, swapped to disk, or demand-faulted on
    first access. This provides isolation, overcommit, and memory-mapped
    file I/O.

Q6: What is a page fault and what are the types?
A:  A page fault occurs when the CPU accesses a virtual address with no
    valid physical mapping. Minor faults allocate a new frame (no disk I/O).
    Major faults read data from disk (swap or mmap'd file). In HFT, we
    pre-fault all pages at startup with mlock() to eliminate runtime faults.

Q7: Explain cache lines and false sharing.
A:  CPU caches operate on 64-byte cache lines. False sharing occurs when
    two threads modify different variables that reside on the same cache
    line, causing the line to bounce between cores via the MESI/MESIF
    protocol. Fix: pad structures to 64-byte boundaries using alignas(64)
    or __attribute__((aligned(64))).

Q8: What is NUMA and why does HFT care?
A:  Non-Uniform Memory Access means each CPU socket has local memory that
    is faster to access (~80ns) than remote memory on another socket
    (~140ns). HFT pins threads to specific cores and allocates memory on
    the local NUMA node using numactl or set_mempolicy() to avoid cross-
    socket latency.

Q9: How does the Linux CFS scheduler work?
A:  CFS (Completely Fair Scheduler) uses a red-black tree keyed by virtual
    runtime (vruntime). The task with the smallest vruntime runs next.
    Time slices scale with the number of runnable tasks. Nice values
    adjust the weight, changing how fast vruntime accumulates. HFT
    bypasses CFS using SCHED_FIFO or isolcpus.

Q10: What is a spinlock vs a mutex?
A:  A spinlock busy-waits in a loop checking the lock variable, consuming
    CPU but avoiding context switch overhead. A mutex puts the waiting
    thread to sleep and wakes it when the lock is released. HFT prefers
    spinlocks for short critical sections (<1us) because sleep/wake costs
    ~10us.

Q11: What is lock-free programming?
A:  Lock-free algorithms use atomic operations (CAS, fetch-add) instead of
    locks, guaranteeing system-wide progress even if individual threads
    stall. They avoid priority inversion, deadlock, and the latency spikes
    from lock contention. Common structures: SPSC ring buffers, MPSC
    queues, read-copy-update (RCU).

Q12: Explain the memory ordering models (x86 vs ARM).
A:  x86 provides Total Store Order (TSO): loads are not reordered with
    other loads, stores are not reordered with other stores, but stores
    CAN be reordered before subsequent loads. ARM has a weaker model
    allowing all reorderings. Both require explicit barriers (mfence,
    dmb) or atomic operations for cross-thread visibility guarantees.

Q13: What is kernel bypass and why does HFT use it?
A:  Kernel bypass (DPDK, Solarflare OpenOnload, Mellanox VMA) maps NIC
    memory directly into user space, avoiding syscall overhead, interrupt
    coalescing, and kernel network stack processing. This reduces
    wire-to-app latency from ~10us to ~1us. The NIC DMAs packets into
    user-space buffers polled by a busy-waiting thread.

Q14: What is DMA and how does it relate to I/O?
A:  Direct Memory Access allows hardware devices to transfer data to/from
    RAM without CPU involvement. The CPU sets up a descriptor ring, the
    device reads/writes memory autonomously, then signals completion via
    interrupt or polling. This frees the CPU for computation while I/O
    proceeds in parallel.

Q15: Explain epoll vs io_uring vs busy-poll.
A:  epoll is an event-driven I/O multiplexer using a kernel callback
    mechanism (O(1) per ready fd). io_uring uses shared submission/
    completion rings for batched async I/O with fewer syscalls. Busy-poll
    (SO_BUSY_POLL) spins in the kernel checking the NIC, reducing latency
    by avoiding interrupt-driven wakeups. HFT uses busy-poll or full
    kernel bypass.

Q16: What is the role of huge pages in HFT?
A:  Standard 4KB pages require many TLB entries. A working set of 256MB
    needs 65,536 TLB entries (overflows a typical 1,536-entry L1 dTLB).
    With 2MB huge pages, the same working set needs only 128 entries.
    This eliminates TLB misses and expensive page table walks, cutting
    memory access latency by 10-30%.

Q17: How does mmap work and when would you use it?
A:  mmap maps a file or anonymous memory into the process virtual address
    space. The kernel sets up page table entries; actual data is loaded on
    demand via page faults. Use cases: shared memory IPC, memory-mapped
    files for fast I/O, and large allocations that bypass the heap. HFT
    uses mmap + mlock + MAP_HUGETLB for pre-faulted huge page regions.

Q18: What is priority inversion and how do you solve it?
A:  Priority inversion occurs when a high-priority thread blocks on a lock
    held by a low-priority thread, which is itself preempted by a medium-
    priority thread. Solutions: priority inheritance (boost the lock
    holder), priority ceiling (set lock priority to highest possible
    contender), or avoid locks entirely with lock-free structures.

Q19: Explain CPU cache hierarchy and typical latencies.
A:  L1 cache: 32-64KB, ~1ns (4 cycles). L2 cache: 256KB-1MB, ~3-4ns.
    L3 cache: 8-64MB shared, ~10-12ns. Main memory: ~60-100ns. L1 is
    split into instruction (L1i) and data (L1d) caches. Keeping hot data
    in L1 is the single most important optimization in HFT -- a cache
    miss to memory costs 50-100x more than an L1 hit.

Q20: What are memory barriers and when do you need them?
A:  Memory barriers (fences) enforce ordering of memory operations visible
    to other cores. A store fence ensures all prior stores are visible
    before subsequent stores. A full fence (mfence on x86) prevents all
    reordering across the fence. You need them in lock-free code, when
    signaling between threads via shared flags, and when interacting with
    memory-mapped device registers.


=============================================================================
SECTION 2: DEEP-DIVE TOPICS (Whiteboard Explanations)
=============================================================================

DEEP-DIVE 1: "Walk me through what happens when a packet arrives at the NIC"
-----------------------------------------------------------------------------

                     NETWORK PACKET ARRIVAL PATH
    +-----------+     DMA      +----------+   IRQ    +--------+
    |    NIC    |  ---------> | Ring Buf  | ------> |  CPU   |
    | (PHY/MAC) |             | (RAM)     |         | (Core) |
    +-----------+             +----------+          +--------+
         |                        |                      |
    1. PHY receives             3. DMA writes          5. IRQ handler
       electrical signal           packet to              runs NAPI
    2. MAC validates               pre-allocated          poll loop
       frame CRC                   ring buffer          6. sk_buff
                                4. NIC raises             allocated
                                   hardware IRQ         7. Protocol
                                                          stack:
                                                          ETH->IP->TCP
                                                        8. Data copied
                                                          to socket
                                                          recv buffer
                                                        9. epoll/poll
                                                          wakes app

    Kernel bypass path (DPDK/OpenOnload):
    - Steps 5-9 are ELIMINATED
    - User-space thread polls the ring buffer directly via mmap'd region
    - Packet is in user-space memory in ~1us instead of ~10us

    Key latency contributors:
    - Interrupt coalescing: NIC batches IRQs (adds 10-100us!)
    - Context switch to softirq handler
    - Memory copies (NIC->kernel->user = 2 copies)
    - Protocol stack processing
    - Socket buffer management

DEEP-DIVE 2: "Explain how virtual memory works end-to-end"
-----------------------------------------------------------------------------

    VIRTUAL ADDRESS TRANSLATION (x86-64, 4-level paging)

    Virtual Address (48 bits used):
    +-------+-------+-------+-------+------------+
    | PML4  |  PDP  |  PD   |  PT   |   Offset   |
    | 9 bits| 9 bits| 9 bits| 9 bits|  12 bits   |
    +-------+-------+-------+-------+------------+

    CR3 (page table base)
     |
     v
    +------+     +------+     +------+     +------+
    | PML4 | --> | PDPT | --> |  PD  | --> |  PT  | --> Physical Frame
    | Entry|     | Entry|     | Entry|     | Entry|     + Offset
    +------+     +------+     +------+     +------+

    TLB LOOKUP (fast path):
    1. CPU extracts virtual page number
    2. TLB lookup (fully associative, ~1 cycle)
    3. HIT: physical address = TLB frame + offset (done in 1 cycle)
    4. MISS: hardware page table walker traverses 4 levels
       - Each level may itself cause a cache miss (~10ns each)
       - Worst case: 4 cache misses = ~40ns just for translation
       - Result cached in TLB for future accesses

    PAGE FAULT HANDLING:
    1. MMU cannot find valid mapping -> #PF exception
    2. Kernel checks VMA (virtual memory area) list
    3. If valid mapping exists but page not present:
       a. Anonymous page: allocate zero frame (minor fault)
       b. File-backed: read from disk (major fault, ~5ms!)
       c. Copy-on-write: duplicate the frame (minor fault)
    4. Update page table entry, set accessed/dirty bits
    5. Return to faulting instruction (re-executed transparently)

    HFT OPTIMIZATIONS:
    - Huge pages (2MB/1GB) reduce TLB misses by 512x/262144x
    - mlock() prevents pages from being swapped out
    - MAP_POPULATE pre-faults all pages at mmap time
    - NUMA-local allocation avoids cross-socket memory access

DEEP-DIVE 3: "Describe the Linux scheduling algorithm"
-----------------------------------------------------------------------------

    LINUX CFS (Completely Fair Scheduler)

    Core idea: track "virtual runtime" (vruntime) per task.
    The task with the LOWEST vruntime gets to run next.

    vruntime accumulates at rate: wall_time * (NICE_0_WEIGHT / task_weight)
    - Nice 0 (default): weight = 1024, vruntime = wall_time
    - Nice -20 (highest): weight = 88761, vruntime = wall_time / 86.7
    - Nice 19 (lowest): weight = 15, vruntime = wall_time * 68.3

                    Red-Black Tree (ordered by vruntime)
                          +--------+
                          | vr=100 |
                         /          \
                   +--------+    +--------+
                   | vr=50  |    | vr=150 |
                  /     \             \
            +--------+ +--------+ +--------+
            | vr=25  | | vr=75  | | vr=200 |
            +--------+ +--------+ +--------+
                ^
                |
            PICK THIS (leftmost = smallest vruntime)

    Scheduling classes (priority order):
    1. SCHED_DEADLINE  - Earliest deadline first (real-time)
    2. SCHED_FIFO      - First-in-first-out real-time (no preemption by same priority)
    3. SCHED_RR        - Round-robin real-time (time-sliced)
    4. SCHED_NORMAL    - CFS (default for all user processes)
    5. SCHED_BATCH     - CPU-intensive, less interactive
    6. SCHED_IDLE      - Only when system is truly idle

    HFT APPROACH:
    - Use SCHED_FIFO with highest priority for critical path threads
    - isolcpus boot parameter removes cores from CFS entirely
    - taskset/cpuset pins threads 1:1 to isolated cores
    - nohz_full disables timer ticks on isolated cores
    - Result: zero scheduler interference, zero jitter

DEEP-DIVE 4: "How does a lock-free queue work?"
-----------------------------------------------------------------------------

    SPSC (Single Producer, Single Consumer) RING BUFFER

    This is the most common lock-free structure in HFT.

    Memory layout (power-of-2 size for fast modulo via bitmask):

        write_pos                       read_pos
            |                               |
            v                               v
    +---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+
    |   | W | W | W |   |   |   |   |   |   | R |   |   |   |   |   |
    +---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+
    0   1   2   3   4   5   6   7   8   9  10  11  12  13  14  15

    Producer (single thread):
        1. Check: (write_pos + 1) & mask != read_pos  (not full?)
        2. Write data to buffer[write_pos & mask]
        3. STORE BARRIER (ensure data is visible before advancing pos)
        4. Increment write_pos (atomic store with release semantics)

    Consumer (single thread):
        1. Check: read_pos != write_pos  (not empty?)
        2. LOAD BARRIER (ensure we see data written before position update)
        3. Read data from buffer[read_pos & mask]
        4. Increment read_pos (atomic store with release semantics)

    WHY IT WORKS:
    - Only producer writes write_pos, only consumer writes read_pos
    - No CAS needed! Just atomic loads/stores with proper ordering
    - Cache line separation: write_pos and read_pos on different cache lines
    - On x86 (TSO): store-release is free, only need compiler barriers

    MPMC (Multi-Producer, Multi-Consumer):
    - Requires CAS loops to claim slots
    - Each slot has a sequence number for coordination
    - More complex, higher latency, but still lock-free
    - Example: Disruptor pattern (LMAX Exchange)

DEEP-DIVE 5: "What is kernel bypass and why does HFT use it?"
-----------------------------------------------------------------------------

    TRADITIONAL NETWORK PATH:

    App  --(syscall)--> Kernel --(copy)--> Socket Buffer
                           |
                    Protocol Stack
                    (TCP/IP/ETH)
                           |
                    Driver/NIC Ring Buffer
                           |
                         NIC/Wire

    Total overhead: ~10-50us per packet
    Sources of latency:
    - syscall entry/exit: ~100ns
    - 2 memory copies (NIC->kernel, kernel->user)
    - interrupt handling and coalescing
    - protocol stack processing
    - scheduler wakeup latency
    - lock contention in socket layer

    KERNEL BYPASS PATH (DPDK / OpenOnload / ef_vi):

    App <---mmap---> NIC Ring Buffer (user-space mapped)
                         |
                        NIC/Wire

    Total overhead: ~1-2us per packet

    HOW IT WORKS:
    1. NIC memory (ring buffers, descriptor rings) mapped into user space
    2. Application directly reads/writes DMA descriptors
    3. Busy-polling thread checks for new packets (no interrupts)
    4. Zero-copy: packet data stays in place, app reads directly
    5. User-space protocol stack (or raw Ethernet frames for lowest latency)

    KEY TECHNOLOGIES:
    - DPDK: Intel's Data Plane Development Kit (general purpose)
    - OpenOnload: Solarflare/Xilinx (socket API compatible)
    - ef_vi: Solarflare low-level API (lowest latency)
    - VMA: Mellanox/NVIDIA (socket API compatible)
    - RDMA: Remote DMA (InfiniBand / RoCE)

    TRADEOFFS:
    - Dedicates CPU cores to polling (100% utilization even when idle)
    - Loses kernel security/isolation features
    - Must implement protocol stack in user space (or go raw)
    - More complex deployment and debugging
    - Worth it: the difference between 10us and 1us is the P&L


=============================================================================
SECTION 3: SPOT-THE-BUG (5 Performance/Correctness Bugs)
=============================================================================

BUG 1: FALSE SHARING BETWEEN THREADS
--------------------------------------
    import threading

    class Counters:
        def __init__(self):
            self.counter_a = 0  # Thread A increments this
            self.counter_b = 0  # Thread B increments this
            # BUG: counter_a and counter_b are adjacent in memory
            # They share the same 64-byte cache line!
            # Every write by Thread A invalidates Thread B's cache
            # line and vice versa.

    FIX: Pad between counters to separate cache lines:
        self.counter_a = 0
        self._pad = [0] * 14   # 14 * 8 bytes = 112 bytes padding
        self.counter_b = 0
    Or in C/C++: alignas(64) on each counter.

BUG 2: LOCK ORDERING DEADLOCK
-------------------------------
    lock_a = threading.Lock()
    lock_b = threading.Lock()

    def thread1():
        with lock_a:        # Acquires A first
            with lock_b:    # Then B
                do_work()

    def thread2():
        with lock_b:        # Acquires B first  <-- DEADLOCK!
            with lock_a:    # Then A
                do_work()

    # Thread 1 holds A, waits for B
    # Thread 2 holds B, waits for A
    # Neither can proceed!

    FIX: Always acquire locks in a consistent global order.
    Both threads should acquire lock_a first, then lock_b.
    Or use a try-lock with backoff to break the cycle.

BUG 3: MEMORY-MAPPED FILE WITHOUT PROPER FENCING
--------------------------------------------------
    import mmap, struct

    # Producer writes to shared mmap region:
    def produce(mm, offset, value):
        struct.pack_into('Q', mm, offset, value)
        mm[0] = 1  # Set "data ready" flag
        # BUG: No memory fence between data write and flag write!
        # The CPU or compiler can reorder these stores.
        # Consumer may see flag=1 but stale data.

    FIX: Use an explicit memory barrier or atomic operation
    between the data write and the flag write. In C:
        __atomic_store_n(&flag, 1, __ATOMIC_RELEASE);
    In Python, this is harder -- use multiprocessing.Value
    with proper synchronization, or ctypes with explicit fencing.

BUG 4: BUSY-WAIT WITHOUT PAUSE INSTRUCTION CONSIDERATION
----------------------------------------------------------
    # Tight spin loop waiting for a condition:
    def spin_wait(shared_flag):
        while not shared_flag[0]:
            pass  # BUG: tight loop without pause/yield
            # Problems:
            # 1. Consumes full CPU bandwidth on the memory bus
            # 2. On hyperthreaded cores, starves the sibling thread
            # 3. Can cause pipeline penalties on x86 when the
            #    branch prediction flips (spin-loop exit)
            # 4. Generates excessive cache coherency traffic

    FIX: Insert a pause instruction (x86: _mm_pause()):
        while not shared_flag[0]:
            # In C: _mm_pause() or asm volatile("pause")
            # In Python: time.sleep(0) or a small yield
            pass
    The PAUSE instruction hints to the CPU to reduce power,
    relax pipeline, and back off the memory bus.

BUG 5: SIGNAL HANDLER DOING NON-ASYNC-SIGNAL-SAFE OPERATIONS
--------------------------------------------------------------
    import signal, logging

    def handler(signum, frame):
        logging.info(f"Caught signal {signum}")  # BUG!
        # logging acquires internal locks
        # If the signal interrupted code that already held
        # that lock -> instant deadlock!
        # Also: malloc/free, printf, any function that
        # acquires a mutex is NOT async-signal-safe.

    signal.signal(signal.SIGUSR1, handler)

    FIX: In signal handlers, ONLY use async-signal-safe functions:
    write(), _exit(), sig_atomic_t flag setting.
    Best practice: set a volatile flag in the handler,
    check it in the main loop:
        caught_signal = False
        def handler(signum, frame):
            global caught_signal
            caught_signal = True  # Just set a flag, nothing else


=============================================================================
SECTION 4: SYSTEM DESIGN PROMPTS (3 Designs with Solution Frameworks)
=============================================================================

DESIGN 1: "Design a market data distribution system"
------------------------------------------------------
Requirements: Receive market data from exchanges, normalize it,
and distribute to 50+ downstream consumers with <5us added latency.

    Exchange Feeds (multicast UDP)
         |
         v
    +------------------+
    | Feed Handler     |  <- Kernel bypass (ef_vi), dedicated NIC
    | (1 per exchange) |  <- Pin to isolated core, NUMA-local
    +------------------+
         |
         v (lock-free SPSC ring buffer)
    +------------------+
    | Normalizer       |  <- Convert exchange-specific formats
    | (sequenced)      |  <- Assign monotonic sequence numbers
    +------------------+
         |
         v (shared memory ring buffer, mmap + huge pages)
    +------------------+
    | Fanout /         |  <- Lock-free SPMC broadcast
    | Distribution     |  <- Consumers mmap the same ring buffer
    +------------------+  <- Each consumer tracks its own read position
         |
    +----+----+----+
    v    v    v    v
    C1   C2   C3   C4  ...  (Strategy engines, risk, logging)

    Key decisions:
    - Shared memory (not network) for intra-host distribution
    - Lock-free ring buffers eliminate contention
    - Sequence numbers enable gap detection and recovery
    - Pre-allocated message pools (no malloc on hot path)
    - Huge pages + mlock for all shared regions
    - Separate slow-path for gap fill (TCP, can be slower)

DESIGN 2: "Design a low-latency order management system"
----------------------------------------------------------
Requirements: Accept order requests from strategies, validate risk,
and send to exchange with <10us total internal latency.

    Strategy Engine
         |
         v  (lock-free SPSC queue, shared memory)
    +------------------+
    | Order Gateway    |  <- Validate order fields, assign order ID
    +------------------+
         |
         v  (inline, no queue -- function call on same core)
    +------------------+
    | Risk Check       |  <- Pre-trade risk: position limits, fat finger
    | (< 1us)          |     Net exposure, rate limits, price bands
    +------------------+
         |
         v  (kernel bypass socket)
    +------------------+
    | Exchange Gateway |  <- FIX/OUCH/ITCH protocol encoding
    | (ef_vi / DPDK)   |  <- Direct NIC access, zero-copy send
    +------------------+
         |
         v
    Exchange

    +------------------+
    | Ack/Fill Handler |  <- Process execution reports
    | (separate core)  |  <- Update position, notify strategy
    +------------------+

    Key decisions:
    - Single-threaded hot path (no locks, no contention)
    - Risk checks are inline lookups in pre-computed arrays
    - Position state in cache-friendly flat arrays (not hash maps)
    - Separate slow path for new order types, rejects, amendments
    - Crash recovery via write-ahead log (sequential writes only)
    - All allocations pre-done at startup

DESIGN 3: "Design a system monitoring dashboard for a trading floor"
---------------------------------------------------------------------
Requirements: Monitor 200 servers, display health, latency percentiles,
and alerting with 1-second refresh.

    +------------------+     +------------------+
    | Trading Servers  |     | Network Switches |
    | (push metrics)   |     | (SNMP/streaming) |
    +------------------+     +------------------+
         |                        |
         v                        v
    +--------------------------------------+
    | Metrics Collector                    |
    | - UDP listener (statsd protocol)     |
    | - Pre-allocated ring buffer          |
    | - Batch aggregation (1s windows)     |
    +--------------------------------------+
         |
         v
    +--------------------------------------+
    | Time-Series Store                    |
    | - In-memory circular buffers         |
    |   (last 24h at 1s resolution)        |
    | - Downsampled to disk (1m/1h/1d)    |
    | - Columnar layout for fast queries   |
    +--------------------------------------+
         |
         v
    +--------------------------------------+
    | Alert Engine                         |
    | - Threshold alerts (latency > Xus)   |
    | - Anomaly detection (deviation)      |
    | - Rate-of-change alerts              |
    | - PagerDuty / Slack integration      |
    +--------------------------------------+
         |
         v
    +--------------------------------------+
    | Dashboard UI (Web)                   |
    | - WebSocket push (not polling)       |
    | - Heatmaps, latency histograms      |
    | - Per-server, per-strategy views     |
    | - Sequence gap monitoring            |
    +--------------------------------------+

    Key metrics to track:
    - Wire-to-wire latency (p50, p99, p99.9, max)
    - Order-to-ack round-trip time
    - Market data sequence gaps
    - CPU utilization per core (especially isolated cores)
    - NIC ring buffer utilization
    - Memory allocation events (should be zero in prod)
    - Context switches on trading cores (should be zero)

    Note: The monitoring system itself must NOT interfere with
    trading. Use separate NICs, separate NUMA nodes, and push-based
    metrics (no polling trading servers).


=============================================================================
SECTION 5: BEHAVIORAL PROBES (5 Questions with Suggested Answers)
=============================================================================

B1: "Tell me about a time you optimized something for performance."
    Framework: Situation -> Measurement -> Action -> Result (SMAR)
    Example: "I profiled our event processing pipeline and found that
    hash map lookups for symbol-to-handler routing were causing L2
    cache misses on 40% of lookups. I replaced the hash map with a
    flat array indexed by a pre-assigned dense symbol ID. This reduced
    lookup latency from 120ns to 8ns (a single L1 hit) and cut our
    end-to-end processing time by 15%."

B2: "Describe a debugging scenario that was particularly challenging."
    Example: "We had intermittent 50us latency spikes every ~30
    seconds on an isolated core. perf showed no context switches.
    I used rdtsc timestamps at every stage and found the spike
    correlated with transparent huge page (THP) compaction on a
    neighboring core. The kernel was holding mmap_sem, which our
    mmap'd shared memory reads were contending on. Fix: disabled
    THP system-wide and used explicit huge pages instead."

B3: "How do you handle disagreements with teammates on technical decisions?"
    Example: "A colleague wanted to use a lock-based concurrent hash
    map for our order book. I believed a lock-free design was worth
    the complexity. I proposed we benchmark both approaches under
    realistic contention. The lock-free version showed 3x lower p99
    latency. We went with lock-free for the hot path but kept the
    lock-based version for the cold admin interface where simplicity
    mattered more."

B4: "What is your approach to testing in a low-latency system?"
    Example: "I layer tests in three tiers: (1) Unit tests with
    deterministic inputs verifying correctness, (2) Latency
    regression tests that run on bare-metal with isolated cores and
    fail if p99 regresses by >10%, (3) Production replay tests that
    feed recorded market data through the full pipeline and verify
    bit-exact output matches the production log. For lock-free code,
    I also use ThreadSanitizer and stress tests with millions of
    iterations."

B5: "Why do you want to work at an HFT firm?"
    Example: "I'm drawn to the intersection of systems programming
    and measurable impact. In HFT, every nanosecond of optimization
    directly translates to results. I enjoy the discipline of
    reasoning about hardware -- cache lines, memory ordering, NIC
    behavior -- and the rigor of a culture where you prove your
    ideas with data, not opinions. I also value working with
    exceptionally strong engineers who push each other to improve."
"""

import random
import time
import textwrap
import sys
import threading

# =============================================================================
# DATA: Questions, Bugs, Design Prompts
# =============================================================================

RAPID_FIRE_QUESTIONS = [
    {
        "id": 1,
        "q": "What is the difference between a process and a thread?",
        "a": "A process has its own address space, file descriptors, and signal handlers. "
             "A thread shares the process address space but has its own stack and registers. "
             "Thread switches are cheaper (~1us vs ~10us) because they skip TLB flushes."
    },
    {
        "id": 2,
        "q": "What is a context switch and why is it expensive?",
        "a": "A context switch saves/restores registers, stack pointer, and PC. "
             "It is expensive because it flushes pipelines, pollutes CPU caches, "
             "and for process switches, invalidates TLB entries. Cost: ~1-10us."
    },
    {
        "id": 3,
        "q": "Preemptive vs cooperative scheduling?",
        "a": "Preemptive scheduling uses timer interrupts to forcibly suspend tasks (Linux CFS). "
             "Cooperative scheduling relies on voluntary yields. "
             "HFT prefers cooperative/busy-wait to avoid unpredictable preemption jitter."
    },
    {
        "id": 4,
        "q": "What is a TLB and why does it matter?",
        "a": "The TLB caches virtual-to-physical mappings. A TLB miss triggers a 4-level "
             "page table walk costing ~10-100ns. HFT uses huge pages (2MB/1GB) to reduce "
             "the number of TLB entries needed."
    },
    {
        "id": 5,
        "q": "How does virtual memory work at a high level?",
        "a": "Each process sees a contiguous virtual address space. The MMU translates virtual "
             "addresses to physical frames via multi-level page tables. Pages can be resident, "
             "swapped, or demand-faulted. Provides isolation and overcommit."
    },
    {
        "id": 6,
        "q": "What is a page fault and what are the types?",
        "a": "A page fault occurs when accessing a virtual address with no valid physical mapping. "
             "Minor faults allocate a frame (no disk I/O). Major faults read from disk (~5ms). "
             "HFT pre-faults all pages at startup with mlock()."
    },
    {
        "id": 7,
        "q": "Explain cache lines and false sharing.",
        "a": "CPU caches operate on 64-byte lines. False sharing: two threads modify different "
             "variables on the same cache line, causing it to bounce between cores via MESI. "
             "Fix: pad structures to 64-byte alignment."
    },
    {
        "id": 8,
        "q": "What is NUMA and why does HFT care?",
        "a": "NUMA: each CPU socket has local memory (~80ns) faster than remote (~140ns). "
             "HFT pins threads to cores and allocates memory on the local NUMA node to avoid "
             "cross-socket latency penalties."
    },
    {
        "id": 9,
        "q": "How does the Linux CFS scheduler work?",
        "a": "CFS uses a red-black tree keyed by vruntime. The task with lowest vruntime runs next. "
             "Nice values adjust weight. HFT bypasses CFS entirely using SCHED_FIFO or isolcpus "
             "for deterministic scheduling."
    },
    {
        "id": 10,
        "q": "Spinlock vs mutex?",
        "a": "A spinlock busy-waits (no context switch, burns CPU). A mutex sleeps the waiter "
             "and wakes it on release. HFT uses spinlocks for short critical sections (<1us) "
             "since sleep/wake costs ~10us."
    },
    {
        "id": 11,
        "q": "What is lock-free programming?",
        "a": "Lock-free algorithms use atomic ops (CAS, fetch-add) instead of locks, guaranteeing "
             "system-wide progress. They avoid deadlocks, priority inversion, and lock contention "
             "latency spikes. Common: SPSC ring buffers, RCU."
    },
    {
        "id": 12,
        "q": "Explain memory ordering models (x86 vs ARM).",
        "a": "x86 provides TSO: loads not reordered with loads, stores not with stores, but stores "
             "CAN pass subsequent loads. ARM is weaker, allowing all reorderings. Both need "
             "explicit barriers for cross-thread visibility."
    },
    {
        "id": 13,
        "q": "What is kernel bypass and why does HFT use it?",
        "a": "Kernel bypass (DPDK, OpenOnload) maps NIC memory into user space, avoiding syscalls, "
             "interrupts, and kernel stack processing. Reduces wire-to-app latency from ~10us "
             "to ~1us by eliminating the kernel from the data path."
    },
    {
        "id": 14,
        "q": "What is DMA and how does it relate to I/O?",
        "a": "DMA lets hardware transfer data to/from RAM without CPU involvement. The CPU "
             "sets up descriptors, the device reads/writes memory autonomously, then signals "
             "completion. Frees CPU for computation during I/O."
    },
    {
        "id": 15,
        "q": "Explain epoll vs io_uring vs busy-poll.",
        "a": "epoll: event-driven multiplexer with kernel callbacks. io_uring: shared rings for "
             "batched async I/O with fewer syscalls. Busy-poll: kernel spins checking the NIC, "
             "reducing latency. HFT uses busy-poll or full kernel bypass."
    },
    {
        "id": 16,
        "q": "What is the role of huge pages in HFT?",
        "a": "Standard 4KB pages require many TLB entries. 2MB huge pages reduce TLB entries by "
             "512x, eliminating TLB misses and page table walks. This cuts memory access "
             "latency by 10-30% for large working sets."
    },
    {
        "id": 17,
        "q": "How does mmap work?",
        "a": "mmap maps a file or anonymous memory into the virtual address space. The kernel "
             "sets up page table entries; data loads on demand via page faults. HFT uses "
             "mmap + mlock + MAP_HUGETLB for pre-faulted huge page regions."
    },
    {
        "id": 18,
        "q": "What is priority inversion and how do you solve it?",
        "a": "Priority inversion: a high-priority thread blocks on a lock held by a low-priority "
             "thread preempted by medium-priority threads. Solutions: priority inheritance, "
             "priority ceiling, or avoid locks entirely with lock-free structures."
    },
    {
        "id": 19,
        "q": "Explain CPU cache hierarchy and typical latencies.",
        "a": "L1: 32-64KB, ~1ns. L2: 256KB-1MB, ~3-4ns. L3: 8-64MB shared, ~10-12ns. "
             "Main memory: ~60-100ns. Keeping hot data in L1 is the most important HFT "
             "optimization -- a cache miss costs 50-100x more."
    },
    {
        "id": 20,
        "q": "What are memory barriers and when do you need them?",
        "a": "Memory barriers enforce ordering of memory operations visible to other cores. "
             "Needed in lock-free code, cross-thread signaling via shared flags, and "
             "memory-mapped device I/O. x86: mfence, ARM: dmb."
    },
]

DEEP_DIVE_TOPICS = [
    {
        "id": 1,
        "title": "Walk me through what happens when a packet arrives at the NIC",
        "answer": textwrap.dedent("""\
            1. PHY layer receives electrical/optical signal, converts to digital
            2. MAC layer validates Ethernet frame CRC
            3. NIC DMA engine writes packet data to pre-allocated ring buffer in RAM
            4. NIC updates descriptor ring entry (length, status, checksum offload result)
            5. NIC raises hardware interrupt (or coalesces multiple packets)
            6. CPU interrupt handler acknowledges IRQ, schedules NAPI softirq
            7. NAPI poll loop processes packets in batch (up to budget)
            8. For each packet: allocate sk_buff, parse headers
            9. Protocol stack: Ethernet -> IP -> TCP/UDP processing
            10. Data copied to socket receive buffer
            11. Waiting process woken via epoll/poll/select

            Kernel bypass difference:
            - Steps 5-11 eliminated entirely
            - User-space thread polls ring buffer directly via mmap'd memory
            - Wire-to-userspace in ~1us instead of ~10-50us

            Key optimizations: RSS (Receive Side Scaling) distributes packets
            across queues/cores. GRO (Generic Receive Offload) coalesces packets.
            XDP (eXpress Data Path) processes at driver level before sk_buff alloc.
        """)
    },
    {
        "id": 2,
        "title": "Explain how virtual memory works end-to-end",
        "answer": textwrap.dedent("""\
            Virtual memory gives each process an illusion of a large, contiguous,
            private address space.

            Address translation (x86-64):
            - 48-bit virtual address split into: PML4(9) | PDP(9) | PD(9) | PT(9) | Offset(12)
            - CR3 register points to the PML4 table
            - Hardware walker traverses 4 levels: PML4 -> PDPT -> PD -> PT -> Physical frame
            - Each level is a 4KB table with 512 entries (8 bytes each)
            - Final physical address = frame from PT entry + offset from virtual address

            TLB (Translation Lookaside Buffer):
            - Caches recent translations, checked first (~1 cycle)
            - L1 dTLB: ~64 entries. L2 sTLB: ~1536 entries
            - Miss = full 4-level walk, potentially 4 cache misses (~40ns)
            - Huge pages (2MB) use only 3 levels, fewer TLB entries needed

            Page faults:
            - Minor: allocate physical frame, zero it, update PTE (no disk I/O)
            - Major: read from disk/swap (~5ms -- catastrophic for HFT)
            - Copy-on-write: fork shares pages, copies on first write

            HFT setup: mmap with MAP_HUGETLB | MAP_POPULATE | MAP_LOCKED
            Pre-fault everything, pin to NUMA node, never touch swap.
        """)
    },
    {
        "id": 3,
        "title": "Describe the Linux scheduling algorithm",
        "answer": textwrap.dedent("""\
            Linux uses a hierarchy of scheduling classes:

            1. SCHED_DEADLINE (EDF): Tasks with explicit deadlines run first
            2. SCHED_FIFO/RR: Real-time, fixed priority (1-99)
            3. SCHED_NORMAL (CFS): Default for user processes
            4. SCHED_IDLE: Only when nothing else needs CPU

            CFS (Completely Fair Scheduler):
            - Core concept: virtual runtime (vruntime)
            - Each task accumulates vruntime as it runs
            - Rate depends on weight (derived from nice value)
            - Tasks stored in a red-black tree keyed by vruntime
            - Scheduler always picks leftmost node (lowest vruntime)
            - Time slice = period * (task_weight / total_weight)

            CFS ensures fairness: high-priority tasks accumulate vruntime
            slower, so they get more CPU time while all tasks make progress.

            HFT configuration:
            - Critical threads: SCHED_FIFO priority 99
            - isolcpus=X,Y kernel boot parameter
            - taskset -c X ./trading_app (pin to isolated cores)
            - nohz_full=X,Y (disable timer ticks)
            - rcu_nocbs=X,Y (offload RCU callbacks)
            - Result: dedicated core, no interruptions, sub-microsecond jitter
        """)
    },
    {
        "id": 4,
        "title": "How does a lock-free queue work?",
        "answer": textwrap.dedent("""\
            SPSC (Single Producer, Single Consumer) Ring Buffer:

            Structure: fixed-size array + write_pos + read_pos
            Size must be power of 2 (index = pos & (size-1), avoids modulo)

            Producer:
                if (write_pos - read_pos == capacity) return FULL;
                buffer[write_pos & mask] = data;
                atomic_store_release(&write_pos, write_pos + 1);

            Consumer:
                if (read_pos == write_pos) return EMPTY;
                data = buffer[read_pos & mask];
                atomic_store_release(&read_pos, read_pos + 1);

            Why no CAS needed:
            - write_pos modified only by producer
            - read_pos modified only by consumer
            - Release semantics ensure data is written before position update
            - Acquire semantics ensure position is read before data access

            Critical optimization:
            - write_pos and read_pos on SEPARATE cache lines (64B apart)
            - This prevents false sharing between producer and consumer
            - On x86 (TSO), release stores are free (just compiler barrier)

            MPMC variant (Disruptor pattern):
            - Each slot has a sequence number
            - Producers CAS to claim a slot, write data, update sequence
            - Consumers wait for sequence to match expected value
            - More overhead but still lock-free
        """)
    },
    {
        "id": 5,
        "title": "What is kernel bypass and why does HFT use it?",
        "answer": textwrap.dedent("""\
            Kernel bypass eliminates the OS kernel from the network data path.

            Traditional path: NIC -> DMA -> kernel buffer -> IRQ -> softirq ->
            protocol stack -> socket buffer -> syscall -> user buffer
            Latency: 10-50us, high variance

            Bypass path: NIC -> DMA -> user-space mapped buffer -> app reads directly
            Latency: 1-2us, low variance

            How it works:
            1. Driver maps NIC descriptor ring into user-space virtual memory
            2. Application memory registered with NIC for zero-copy DMA
            3. Dedicated thread busy-polls the completion queue (no interrupts)
            4. Packets arrive directly in user-space buffers
            5. User-space network stack (or raw frames for min latency)

            Technologies:
            - Solarflare OpenOnload: intercepts socket API, transparent
            - Solarflare ef_vi: low-level API, lowest latency (~700ns)
            - DPDK: Intel, poll-mode drivers, full stack in user space
            - Mellanox VMA: socket API compatible, RDMA capable
            - io_uring: partial bypass (shared rings reduce syscalls)

            Why HFT uses it:
            - 10x latency reduction (10us -> 1us)
            - Lower jitter (no IRQ coalescing, no scheduler involvement)
            - At HFT speeds, 9us = $millions in adverse selection
            - Every firm in the top tier uses some form of kernel bypass
        """)
    },
]

SPOT_THE_BUG = [
    {
        "id": 1,
        "title": "False Sharing Between Threads",
        "code": textwrap.dedent("""\
            import threading

            class SharedCounters:
                def __init__(self):
                    self.counter_a = 0
                    self.counter_b = 0

            def worker_a(counters):
                for _ in range(10_000_000):
                    counters.counter_a += 1

            def worker_b(counters):
                for _ in range(10_000_000):
                    counters.counter_b += 1

            counters = SharedCounters()
            t1 = threading.Thread(target=worker_a, args=(counters,))
            t2 = threading.Thread(target=worker_b, args=(counters,))
            t1.start(); t2.start()
            t1.join(); t2.join()
        """),
        "bug": "False sharing: counter_a and counter_b are adjacent in memory, likely on "
               "the same 64-byte cache line. Each core's write invalidates the other core's "
               "cached copy, causing constant cache-line bouncing via the MESI protocol.",
        "fix": "Pad the counters to separate cache lines. Insert 64+ bytes of padding between "
               "them. In C/C++: alignas(64) or __attribute__((aligned(64))). In Python: insert "
               "a padding list of dummy values between the two counters."
    },
    {
        "id": 2,
        "title": "Lock Ordering Deadlock",
        "code": textwrap.dedent("""\
            import threading

            account_lock = threading.Lock()
            position_lock = threading.Lock()

            def update_and_check():
                with account_lock:
                    with position_lock:
                        # update account, check position
                        pass

            def rebalance():
                with position_lock:
                    with account_lock:
                        # check position, update account
                        pass
        """),
        "bug": "Deadlock due to inconsistent lock ordering. update_and_check() acquires "
               "account_lock then position_lock. rebalance() acquires position_lock then "
               "account_lock. If both run concurrently, each holds one lock and waits for "
               "the other indefinitely.",
        "fix": "Always acquire locks in a globally consistent order (e.g., always account_lock "
               "before position_lock). Alternatively, use a try-lock with timeout and backoff, "
               "or restructure to avoid holding multiple locks simultaneously."
    },
    {
        "id": 3,
        "title": "Memory-Mapped File Without Proper Fencing",
        "code": textwrap.dedent("""\
            import mmap, struct, os

            fd = os.open('/tmp/shared', os.O_RDWR | os.O_CREAT, 0o666)
            os.ftruncate(fd, 4096)
            mm = mmap.mmap(fd, 4096)

            # Producer
            def produce(mm, data_value):
                struct.pack_into('Q', mm, 8, data_value)  # Write data at offset 8
                struct.pack_into('Q', mm, 0, 1)           # Set ready flag at offset 0

            # Consumer
            def consume(mm):
                while struct.unpack_from('Q', mm, 0)[0] == 0:
                    pass  # Spin until ready
                return struct.unpack_from('Q', mm, 8)[0]  # Read data
        """),
        "bug": "No memory fence between the data write and the flag write in the producer. "
               "The CPU or compiler may reorder the stores, making the flag visible before "
               "the data. The consumer could see ready=1 but read stale/zero data.",
        "fix": "Insert a memory barrier between the data write and the flag write. In C: use "
               "atomic_store_release for the flag. In Python: this is fundamentally unsafe with "
               "raw mmap; use multiprocessing.Value or ctypes atomics with explicit ordering."
    },
    {
        "id": 4,
        "title": "Busy-Wait Without Pause Instruction",
        "code": textwrap.dedent("""\
            import ctypes

            # Shared flag in shared memory
            shared_flag = ctypes.c_bool(False)

            def wait_for_signal():
                while not shared_flag.value:
                    pass  # Tight spin

            def send_signal():
                shared_flag.value = True
        """),
        "bug": "The tight spin loop without a PAUSE instruction (x86) wastes CPU resources, "
               "floods the memory bus with reads, starves sibling hyperthreads, and causes "
               "a pipeline flush penalty when the branch finally resolves differently.",
        "fix": "Insert a PAUSE equivalent in the loop body. In C: _mm_pause() or "
               "asm volatile('pause'). In Python: time.sleep(0) or a tiny os.sched_yield(). "
               "The PAUSE instruction reduces power, relaxes the pipeline, and backs off "
               "the memory bus."
    },
    {
        "id": 5,
        "title": "Signal Handler Doing Non-Async-Signal-Safe Operations",
        "code": textwrap.dedent("""\
            import signal, logging, sys

            logger = logging.getLogger('trading')

            def graceful_shutdown(signum, frame):
                logger.info(f"Shutting down on signal {signum}")
                logger.info("Flushing order queue...")
                # Flush pending orders
                sys.exit(0)

            signal.signal(signal.SIGTERM, graceful_shutdown)
            signal.signal(signal.SIGINT, graceful_shutdown)
        """),
        "bug": "The signal handler calls logging.info() which acquires internal locks. If the "
               "signal interrupts code that already holds that lock, instant deadlock. logging, "
               "malloc, printf, and any lock-acquiring function are NOT async-signal-safe.",
        "fix": "In the signal handler, only set a flag (using sig_atomic_t equivalent). Check "
               "the flag in the main event loop and do the actual shutdown there. Only "
               "async-signal-safe functions (write, _exit, signal) are safe in handlers."
    },
]

SYSTEM_DESIGN_PROMPTS = [
    {
        "id": 1,
        "title": "Design a market data distribution system",
        "requirements": [
            "Receive market data from 10+ exchanges (multicast UDP, TCP)",
            "Normalize heterogeneous formats into a unified schema",
            "Distribute to 50+ downstream consumers with <5us added latency",
            "Handle 10M+ messages/second aggregate throughput",
            "Detect and recover from sequence gaps",
        ],
        "framework": textwrap.dedent("""\
            COMPONENTS:
            1. Feed Handlers (1 per exchange): kernel bypass NIC, isolated core,
               parse exchange-native protocol, assign unified sequence number
            2. Normalizer: convert to internal schema, enrich with derived fields
            3. Shared Memory Bus: mmap'd ring buffer with huge pages
               - Lock-free SPMC: producer writes, each consumer tracks own read pos
               - No copies: consumers read directly from shared region
            4. Gap Detector: monitors sequence numbers, triggers retransmit on gaps
            5. Recovery Path: TCP-based slow path for gap fill (can be higher latency)

            KEY DECISIONS:
            - Shared memory (not network) for co-located consumers
            - Pre-allocated flat buffers, no dynamic allocation on hot path
            - Sequence numbers for exactly-once, ordered delivery
            - Separate fast path (UDP multicast) and slow path (TCP recovery)
            - Per-consumer backpressure: slow consumer cannot block others

            LATENCY BUDGET:
            - NIC to user space: ~1us (kernel bypass)
            - Parse + normalize: ~200ns (branch-free, lookup tables)
            - Write to shared ring: ~50ns (single cache line write)
            - Consumer read: ~50ns (already in cache from prefetch)
            - Total: ~1.5us added latency
        """)
    },
    {
        "id": 2,
        "title": "Design a low-latency order management system",
        "requirements": [
            "Accept order requests from strategy engines",
            "Validate pre-trade risk checks in <1us",
            "Send orders to exchange with <10us total internal latency",
            "Handle order amendments, cancellations, and fills",
            "Maintain accurate position state across multiple strategies",
        ],
        "framework": textwrap.dedent("""\
            ARCHITECTURE:
            1. Order Gateway: receives orders via SPSC ring from strategies
               - Assigns order ID, validates fields, timestamps
            2. Risk Engine (inline on same thread):
               - Position limits: array lookup by symbol ID, O(1)
               - Rate limits: token bucket per strategy
               - Fat finger: price within N ticks of reference
               - Net exposure: pre-computed per account
            3. Exchange Gateway: FIX/OUCH/ITCH encoding, kernel bypass send
            4. Ack Handler (separate core): processes execution reports
               - Updates position arrays, notifies strategy via ring buffer

            CRITICAL DESIGN CHOICES:
            - Single-threaded hot path: order -> risk -> send (no locks)
            - All state in cache-friendly flat arrays (not maps/trees)
            - Pre-allocated everything at startup
            - Write-ahead log for crash recovery (sequential IO only)
            - Position state: array[symbol_id] = net_position (L1 resident)
            - Risk check is 3-5 comparisons + 1 array lookup = ~50ns

            FAILURE MODES:
            - Exchange disconnect: queue orders, reconnect, replay from WAL
            - Risk breach: reject order, alert, continue processing
            - Process crash: restart, replay WAL, reconcile with exchange
        """)
    },
    {
        "id": 3,
        "title": "Design a system monitoring dashboard for a trading floor",
        "requirements": [
            "Monitor 200+ servers (trading, market data, risk, networking)",
            "Display health, latency percentiles, resource utilization",
            "1-second refresh rate on dashboards",
            "Alerting with <5 second detection-to-notification",
            "Must NOT interfere with trading system performance",
        ],
        "framework": textwrap.dedent("""\
            ARCHITECTURE:
            1. Metrics Agents: lightweight processes on each server
               - Push metrics via UDP (fire-and-forget, no blocking)
               - Pre-aggregated: compute percentiles locally, send summaries
               - Separate NIC from trading traffic
            2. Collector Service: receives UDP metrics on dedicated hosts
               - Pre-allocated ring buffers, batch processing
               - Aggregation: 1-second tumbling windows
            3. Time-Series Store (in-memory):
               - Circular buffers: last 24h at 1s resolution
               - Downsampled tiers: 1m (30d), 1h (1y)
               - Columnar layout for fast range queries
            4. Alert Engine:
               - Threshold: latency_p99 > 10us -> WARNING
               - Rate of change: throughput drops >50% in 1s -> CRITICAL
               - Missing heartbeat: no metrics for 3s -> PAGE
               - Composite: correlated alerts reduce noise
            5. Dashboard (Web):
               - WebSocket push for real-time updates
               - Heatmap: latency by server/time
               - Histogram: p50/p95/p99/p99.9/max
               - Topology view: data flow health

            NON-INTERFERENCE PRINCIPLE:
            - Monitoring uses separate NICs, separate NUMA nodes
            - Push-based: never poll or query trading processes
            - Metrics pre-aggregated at source (minimal CPU on trading box)
            - UDP transport: if collector is down, metrics silently dropped
              (trading never blocks on monitoring)
        """)
    },
]

BEHAVIORAL_QUESTIONS = [
    {
        "q": "Tell me about a time you optimized something for performance.",
        "framework": "Use SMAR: Situation, Measurement, Action, Result. "
                     "Always start with profiling data, explain the root cause "
                     "(cache misses, lock contention, syscalls), describe the fix, "
                     "and quantify the improvement with numbers."
    },
    {
        "q": "Describe a debugging scenario that was particularly challenging.",
        "framework": "Emphasize systematic methodology: reproduce, instrument, "
                     "measure, hypothesize, verify. Mention specific tools (perf, "
                     "strace, rdtsc, ThreadSanitizer). Show that you narrowed down "
                     "from broad symptoms to a specific root cause."
    },
    {
        "q": "How do you handle disagreements with teammates on technical decisions?",
        "framework": "Show that you use data to resolve disputes, not authority. "
                     "Propose benchmarks, prototypes, or A/B tests. Acknowledge "
                     "tradeoffs. Show willingness to be wrong when data contradicts "
                     "your position."
    },
    {
        "q": "What is your approach to testing in a low-latency system?",
        "framework": "Layer your answer: (1) Unit tests for correctness, "
                     "(2) Latency regression tests on bare metal with isolated cores, "
                     "(3) Production replay with bit-exact output verification. "
                     "Mention ThreadSanitizer for concurrency bugs."
    },
    {
        "q": "Why do you want to work at an HFT firm?",
        "framework": "Focus on: measurable impact, hardware-level reasoning, "
                     "proof-by-data culture, working with exceptional engineers, "
                     "and the unique challenge of optimizing at the nanosecond level. "
                     "Avoid mentioning money as the primary motivation."
    },
]


# =============================================================================
# SECTION 6: BEHAVIORAL INTERVIEW PREP FOR HFT FIRMS
# =============================================================================

BEHAVIORAL_PREP = """
=============================================================================
BEHAVIORAL INTERVIEW PREP FOR HFT FIRMS
=============================================================================

This section covers behavioral interview preparation specifically tailored
for high-frequency trading firms. Use your OS and systems projects and
capstones as concrete examples.

-----------------------------------------------------------------------------
1. TEN COMMON BEHAVIORAL QUESTIONS AT HFT FIRMS
-----------------------------------------------------------------------------

  1. "Tell me about a technically challenging project you've worked on"
     [Jane Street] -- They want depth and intellectual curiosity. Pick a
     project where you had to learn something new and made non-obvious
     decisions. Show your thought process, not just the result.

  2. "Describe a time you debugged a difficult production issue under pressure"
     [Two Sigma] -- They value systematic debugging. Walk through your
     methodology: reproduce, instrument, hypothesize, verify. Mention
     specific tools (perf, strace, ftrace, /proc, rdtsc).

  3. "How do you approach learning a new technical domain quickly?"
     [Citadel] -- They want to see structured learning. Mention reading
     kernel source, building toy implementations, benchmarking to verify
     understanding, and writing up findings for the team.

  4. "Tell me about a time you disagreed with a teammate's technical approach"
     [HRT] -- They value data-driven resolution. Explain how you proposed
     benchmarks or prototypes instead of arguing from authority. Show
     willingness to be proven wrong.

  5. "Describe your most impactful performance optimization"
     [Jump] -- Lead with numbers: "reduced p99 latency from X to Y" or
     "eliminated N context switches per second." Explain the profiling
     that identified the bottleneck and why your fix worked at a
     fundamental level (cache behavior, TLB, scheduling).

  6. "How do you handle ambiguity in requirements?"
     [DE Shaw] -- Show that you ask clarifying questions, identify
     constraints, propose concrete alternatives with tradeoffs, and make
     a decision with incomplete information rather than waiting.

  7. "Tell me about a time you had to make a tradeoff between speed and
     correctness"
     [Tower] -- In OS/systems work, this comes up constantly (lock-free
     vs lock-based, huge pages vs flexibility, busy-poll vs sleep). Show
     you understand the stakes and can articulate the tradeoff clearly.

  8. "Describe a project where you had to balance multiple competing
     priorities"
     [Optiver] -- They value pragmatism. Show how you prioritized,
     communicated tradeoffs to stakeholders, and delivered incrementally.

  9. "How do you stay current with new technologies and techniques?"
     [Five Rings] -- Mention specific sources: kernel changelogs, LWN.net,
     CppCon talks, papers (Disruptor, Aeron), and hands-on experiments.
     They want practitioners, not passive readers.

 10. "Tell me about a time when your initial approach to a problem was wrong"
     [Virtu] -- Show intellectual honesty. Explain what you tried, why it
     failed, how you recognized it, and what you learned. Bonus: explain
     how you prevented the same mistake in the future.

-----------------------------------------------------------------------------
2. STAR FORMAT STRUCTURE
-----------------------------------------------------------------------------

Use STAR for every behavioral answer:

  S - SITUATION: Set the context in 1-2 sentences.
      "Our trading engine had intermittent 50us latency spikes on an
       isolated core that we could not explain with application profiling."

  T - TASK: What was your specific responsibility?
      "I was responsible for identifying the root cause and eliminating
       the jitter without changing the trading strategy code."

  A - ACTION: What did you do? Be specific and technical.
      "I used rdtsc timestamps at every stage and correlated spikes with
       kernel events via ftrace. I found that transparent huge page (THP)
       compaction on a neighboring core was holding mmap_sem, which our
       shared-memory reads contended on. I disabled THP system-wide and
       switched to explicit huge page allocation with MAP_HUGETLB."

  R - RESULT: Quantify the outcome.
      "The 50us spikes were completely eliminated. p99.9 latency improved
       from 52us to 3.8us. Zero THP-related incidents in 8 months since."

  TIPS:
  - Keep S and T short (20% of time). Spend most time on A (50%) and R (30%).
  - Always quantify R with numbers. "It was faster" is weak. "p99 dropped
    from 50us to 4us" is strong.
  - Connect your action to a fundamental principle (cache behavior, memory
    ordering, scheduling theory, virtual memory) to show depth.

-----------------------------------------------------------------------------
3. MAPPING CAPSTONE PROJECTS TO BEHAVIORAL QUESTIONS
-----------------------------------------------------------------------------

Your OS capstone projects are goldmines for behavioral answers.
Map each capstone to the questions it can answer:

  Memory Allocator (custom malloc, slab allocator, huge page manager):
    -> Q1 (challenging project), Q5 (performance optimization),
       Q7 (speed vs correctness -- fragmentation vs allocation speed)

  Process/Thread Scheduler (CFS clone, priority scheduler):
    -> Q4 (disagreeing on design -- CFS vs O(1) vs FIFO),
       Q5 (optimization -- reducing scheduling jitter),
       Q10 (initial approach wrong -- underestimating edge cases)

  Virtual Memory / Page Table Implementation:
    -> Q1 (technically challenging), Q3 (learning a new domain),
       Q7 (tradeoffs -- TLB coverage vs page granularity)

  Lock-Free Data Structure (SPSC queue, RCU implementation):
    -> Q2 (debugging under pressure -- subtle memory ordering bugs),
       Q5 (performance optimization -- eliminating lock contention),
       Q7 (speed vs correctness -- relaxed vs sequential consistency)

  System Profiler / Performance Monitor (perf-like tool):
    -> Q6 (ambiguous requirements -- what to measure),
       Q8 (competing priorities -- overhead vs observability),
       Q9 (staying current with techniques)

  PREPARATION DRILL:
  For each capstone, write 2-3 STAR stories. Practice telling them in
  under 2 minutes. Record yourself and listen back -- eliminate filler
  words and vague language.

-----------------------------------------------------------------------------
4. FIRM-SPECIFIC BEHAVIORAL STYLES
-----------------------------------------------------------------------------

Each firm has a distinct interview culture. Tailor your delivery:

  JANE STREET -- Collaborative Problem-Solving
    Style: Interviewers work WITH you, not against you. They want to see
    your thinking in real time. Pause and think out loud. Ask clarifying
    questions. Propose approaches and evaluate them before committing.
    Red flag: jumping to a solution without considering alternatives.
    Tip: Treat it as a pair programming session, not an exam.

  TWO SIGMA -- Debugging Under Pressure, System Design Tradeoffs
    Style: They present realistic scenarios and watch how you reason.
    Emphasize systematic methodology over intuition. Show that you
    instrument before guessing. Discuss tradeoffs explicitly: "Option A
    gives us X but costs Y. Option B gives us Z but costs W."
    Red flag: guessing without data or ignoring failure modes.

  OPTIVER -- Teamwork, Pair Programming Assessment
    Style: Strong emphasis on collaboration. Some interviews involve
    actual pair programming. Communicate your intent before typing.
    Explain your reasoning as you go. Be receptive to hints -- they
    are testing whether you can work effectively on a team.
    Red flag: going silent for long periods or ignoring interviewer input.

  CITADEL -- Learning Speed, Handling Ambiguity
    Style: They may throw you into an unfamiliar domain and watch how
    you orient. Show your learning framework: identify primitives, build
    mental models, test understanding with edge cases. Be comfortable
    saying "I do not know, but here is how I would figure it out."
    Red flag: pretending to know something you don't.

  HRT (Hudson River Trading) -- Technical Depth, Disagreement Resolution
    Style: Deeply technical culture. They probe until they find the edge
    of your knowledge. Be honest about what you know and don't. When
    discussing disagreements, show that you use benchmarks and data,
    not seniority or opinion. They value people who change their mind
    when presented with evidence.
    Red flag: hand-waving or refusing to admit uncertainty.

=============================================================================
"""


# =============================================================================
# DEMO FUNCTIONS
# =============================================================================

def demo_rapid_fire_quiz():
    """
    Interactive quiz mode: asks random rapid-fire questions and times responses.
    Tests recall speed -- the goal is under 30 seconds per answer.
    """
    print("=" * 70)
    print("RAPID-FIRE QUIZ MODE")
    print("=" * 70)
    print("You will be asked OS/systems questions. Answer in under 30 seconds.")
    print("Press ENTER when ready to see each question, then ENTER again")
    print("when you have finished answering (to see the model answer).")
    print("Type 'quit' to exit.\n")

    questions = random.sample(RAPID_FIRE_QUESTIONS, min(5, len(RAPID_FIRE_QUESTIONS)))
    total_time = 0.0
    answered = 0

    for i, q_data in enumerate(questions, 1):
        print(f"\n--- Question {i}/{len(questions)} ---")
        resp = input("Press ENTER to see the question (or type 'quit'): ").strip()
        if resp.lower() == 'quit':
            break

        print(f"\nQ{q_data['id']}: {q_data['q']}")
        start = time.time()

        resp = input("\n[Answer out loud, then press ENTER to see model answer]: ").strip()
        if resp.lower() == 'quit':
            break

        elapsed = time.time() - start
        total_time += elapsed
        answered += 1

        if elapsed > 30:
            verdict = "TOO SLOW (>30s)"
        elif elapsed > 15:
            verdict = "OK (15-30s)"
        else:
            verdict = "FAST (<15s)"

        print(f"\nTime: {elapsed:.1f}s -- {verdict}")
        print(f"\nModel Answer:\n  {q_data['a']}")
        print("-" * 50)

    if answered > 0:
        avg = total_time / answered
        print(f"\n{'=' * 50}")
        print(f"Results: {answered} questions, avg {avg:.1f}s per question")
        if avg < 15:
            print("Excellent -- you are interview-ready for rapid fire.")
        elif avg < 30:
            print("Good -- practice to get under 15s for each answer.")
        else:
            print("Needs work -- review the docstring and drill these daily.")
        print(f"{'=' * 50}")


def demo_spot_the_bug():
    """
    Shows buggy code snippets and asks the user to identify the issue.
    Reveals the bug and fix after the user responds.
    """
    print("=" * 70)
    print("SPOT-THE-BUG CHALLENGE")
    print("=" * 70)
    print("You will see code with a performance or correctness bug.")
    print("Identify the bug and explain the fix.\n")

    bugs = random.sample(SPOT_THE_BUG, min(3, len(SPOT_THE_BUG)))

    score = 0
    for i, bug_data in enumerate(bugs, 1):
        print(f"\n{'=' * 50}")
        print(f"Bug {i}/{len(bugs)}: {bug_data['title']}")
        print("=" * 50)
        print("\nCode:")
        print(bug_data['code'])

        resp = input("What is the bug? (type your answer, then ENTER): ").strip()
        if resp.lower() == 'quit':
            break

        print(f"\n--- BUG ---")
        print(f"  {bug_data['bug']}")
        print(f"\n--- FIX ---")
        print(f"  {bug_data['fix']}")

        check = input("\nDid you identify the bug correctly? (y/n): ").strip().lower()
        if check == 'y':
            score += 1
            print("  Correct!")
        else:
            print("  Review this topic before the interview.")

    print(f"\nScore: {score}/{len(bugs)}")
    if score == len(bugs):
        print("Perfect -- you can spot the critical bugs.")
    else:
        print("Review the missed bugs. These are common interview questions.")


def demo_system_design():
    """
    Walks through a system design problem interactively.
    Presents the problem, gives time to think, then reveals the framework.
    """
    print("=" * 70)
    print("SYSTEM DESIGN WALKTHROUGH")
    print("=" * 70)
    print("You will get a system design prompt. Spend 2-3 minutes sketching")
    print("your architecture, then compare with the model framework.\n")

    design = random.choice(SYSTEM_DESIGN_PROMPTS)

    print(f"Design Problem: \"{design['title']}\"")
    print(f"\nRequirements:")
    for req in design['requirements']:
        print(f"  - {req}")

    print("\n" + "-" * 50)
    print("INTERVIEW TIP: Start by clarifying requirements and constraints.")
    print("Then sketch components top-down. Discuss tradeoffs at each level.")
    print("-" * 50)

    input("\n[Sketch your design, then press ENTER to see the model framework]\n")

    print("MODEL FRAMEWORK:")
    print("=" * 50)
    print(design['framework'])

    print("\nSELF-ASSESSMENT:")
    print("  Did you cover these key areas?")
    print("  [ ] Component architecture with data flow")
    print("  [ ] Latency budget breakdown")
    print("  [ ] Key technology choices (kernel bypass, shared memory, etc.)")
    print("  [ ] Failure modes and recovery")
    print("  [ ] Non-functional requirements (monitoring, debugging)")


def demo_deep_dive():
    """
    Presents a deep-dive question and reveals the model answer.
    Simulates a whiteboard-style technical discussion.
    """
    print("=" * 70)
    print("DEEP-DIVE WHITEBOARD")
    print("=" * 70)
    print("You will be asked a deep technical question.")
    print("Explain your answer as if you are at a whiteboard.\n")

    topic = random.choice(DEEP_DIVE_TOPICS)

    print(f"Interviewer asks: \"{topic['title']}\"")
    print()
    print("INTERVIEW TIP: Structure your answer top-down. Start with the")
    print("high-level flow, then drill into each step. Draw a diagram if")
    print("you can. Mention specific numbers (latencies, sizes) to show depth.")

    input("\n[Explain out loud, then press ENTER to see the model answer]\n")

    print("MODEL ANSWER:")
    print("=" * 50)
    print(topic['answer'])

    print("\nKEY POINTS TO HIT:")
    print("  - Did you mention specific latency numbers?")
    print("  - Did you explain the HFT-specific optimizations?")
    print("  - Could you draw the data flow on a whiteboard?")
    print("  - Did you discuss tradeoffs and alternatives?")


def demo_full_mock_interview():
    """
    Simulates a complete ~15-minute mock interview with multiple sections:
    rapid fire, deep dive, spot-the-bug, system design, and behavioral.
    """
    print("=" * 70)
    print("FULL MOCK INTERVIEW SIMULATION")
    print("=" * 70)
    print("This simulates a 15-minute HFT systems interview.")
    print("Sections: Rapid Fire -> Deep Dive -> Bug Spotting ->")
    print("          System Design -> Behavioral")
    print()
    print("Time yourself. Target: 15 minutes total.")
    print("=" * 70)

    interview_start = time.time()

    # --- Section 1: Rapid Fire (3 questions, ~2 min) ---
    print("\n" + "=" * 50)
    print("SECTION 1: RAPID FIRE (3 questions, target: 2 minutes)")
    print("=" * 50)

    rf_questions = random.sample(RAPID_FIRE_QUESTIONS, 3)
    for i, q_data in enumerate(rf_questions, 1):
        print(f"\nQ{i}: {q_data['q']}")
        start = time.time()
        resp = input("[Your answer, then ENTER]: ").strip()
        if resp.lower() == 'quit':
            return
        elapsed = time.time() - start
        print(f"  ({elapsed:.1f}s) Model: {q_data['a'][:100]}...")

    # --- Section 2: Deep Dive (1 question, ~5 min) ---
    print("\n" + "=" * 50)
    print("SECTION 2: DEEP DIVE (1 question, target: 5 minutes)")
    print("=" * 50)

    topic = random.choice(DEEP_DIVE_TOPICS)
    print(f"\nInterviewer: \"{topic['title']}\"")
    resp = input("\n[Walk through your answer, then ENTER]: ").strip()
    if resp.lower() == 'quit':
        return
    print(f"\nModel answer (abbreviated): {topic['answer'][:200]}...")

    # --- Section 3: Bug Spotting (1 bug, ~2 min) ---
    print("\n" + "=" * 50)
    print("SECTION 3: SPOT THE BUG (1 bug, target: 2 minutes)")
    print("=" * 50)

    bug = random.choice(SPOT_THE_BUG)
    print(f"\n{bug['title']}:")
    print(bug['code'])
    resp = input("[Identify the bug, then ENTER]: ").strip()
    if resp.lower() == 'quit':
        return
    print(f"\nBug: {bug['bug']}")
    print(f"Fix: {bug['fix']}")

    # --- Section 4: System Design (1 prompt, ~4 min) ---
    print("\n" + "=" * 50)
    print("SECTION 4: SYSTEM DESIGN (1 prompt, target: 4 minutes)")
    print("=" * 50)

    design = random.choice(SYSTEM_DESIGN_PROMPTS)
    print(f"\n\"{design['title']}\"")
    print("Requirements:")
    for req in design['requirements']:
        print(f"  - {req}")
    resp = input("\n[Sketch your design, then ENTER]: ").strip()
    if resp.lower() == 'quit':
        return
    print(f"\nModel framework (abbreviated): {design['framework'][:200]}...")

    # --- Section 5: Behavioral (1 question, ~2 min) ---
    print("\n" + "=" * 50)
    print("SECTION 5: BEHAVIORAL (1 question, target: 2 minutes)")
    print("=" * 50)

    bq = random.choice(BEHAVIORAL_QUESTIONS)
    print(f"\n\"{bq['q']}\"")
    resp = input("\n[Your answer, then ENTER]: ").strip()
    if resp.lower() == 'quit':
        return
    print(f"\nFramework: {bq['framework']}")

    # --- Results ---
    total_elapsed = time.time() - interview_start
    minutes = int(total_elapsed // 60)
    seconds = int(total_elapsed % 60)

    print("\n" + "=" * 70)
    print("MOCK INTERVIEW COMPLETE")
    print("=" * 70)
    print(f"Total time: {minutes}m {seconds}s (target: 15m)")
    print()

    if total_elapsed < 600:
        print("You finished quickly. Make sure you gave thorough answers.")
        print("In a real interview, use the full time to demonstrate depth.")
    elif total_elapsed < 1200:
        print("Good pacing. You covered all sections within a reasonable time.")
    else:
        print("You went over time. Practice being more concise in rapid-fire")
        print("and keep system design structured to avoid rambling.")

    print()
    print("SELF-ASSESSMENT CHECKLIST:")
    print("  [ ] Rapid fire: answered in <30s each with specific details?")
    print("  [ ] Deep dive: structured top-down, mentioned real numbers?")
    print("  [ ] Bug: identified root cause AND gave a concrete fix?")
    print("  [ ] System design: drew architecture, discussed tradeoffs?")
    print("  [ ] Behavioral: used SMAR framework, quantified results?")
    print()
    print("If any section felt weak, drill it specifically before interview day.")


def _print_menu():
    """Print the demo selection menu."""
    print("\n" + "=" * 70)
    print("DAY 75: CAPSTONE INTERVIEW PREP -- DEMO MENU")
    print("=" * 70)
    print("1. Rapid-Fire Quiz       -- 5 random questions, timed")
    print("2. Spot-the-Bug          -- 3 buggy code snippets")
    print("3. System Design         -- 1 design problem with framework")
    print("4. Deep-Dive Whiteboard  -- 1 whiteboard question")
    print("5. Full Mock Interview   -- Complete 15-minute simulation")
    print("6. Review All Questions  -- Print all 20 Q&A pairs")
    print("7. Behavioral Prep       -- HFT firm behavioral questions")
    print("0. Exit")
    print("=" * 70)


def _review_all_questions():
    """Print all 20 rapid-fire questions with model answers."""
    print("\n" + "=" * 70)
    print("ALL 20 RAPID-FIRE QUESTIONS WITH MODEL ANSWERS")
    print("=" * 70)
    for q_data in RAPID_FIRE_QUESTIONS:
        print(f"\nQ{q_data['id']}: {q_data['q']}")
        print(f"A:  {q_data['a']}")
        print("-" * 50)


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("DAY 75: CAPSTONE INTERVIEW PREPARATION")
    print("HFT Systems & OS -- Final Review")
    print("Target: HRT | Jane Street | Jump Trading | Citadel | Two Sigma")
    print("=" * 70)
    print()
    print("This is your final prep session. By now you should be able to:")
    print("  - Answer any OS question in under 30 seconds")
    print("  - Whiteboard any systems topic in under 10 minutes")
    print("  - Spot performance and correctness bugs in under 2 minutes")
    print("  - Design HFT systems with specific latency budgets")
    print()

    while True:
        _print_menu()
        try:
            choice = input("\nSelect a demo (0-7): ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting.")
            break

        if choice == '0':
            print("\nGood luck in your interviews. You have prepared well.")
            break
        elif choice == '1':
            demo_rapid_fire_quiz()
        elif choice == '2':
            demo_spot_the_bug()
        elif choice == '3':
            demo_system_design()
        elif choice == '4':
            demo_deep_dive()
        elif choice == '5':
            demo_full_mock_interview()
        elif choice == '6':
            _review_all_questions()
        elif choice == '7':
            print()
            print("=" * 70)
            print("BEHAVIORAL INTERVIEW PREP FOR HFT FIRMS")
            print("=" * 70)
            print(BEHAVIORAL_PREP)
        else:
            print("Invalid choice. Please enter 0-7.")
