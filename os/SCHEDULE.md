# Operating Systems — From Zero to HFT Interview Ready

**Target firms**: HRT, Jane Street, Jump Trading, Citadel, Tower Research, Two Sigma, Optiver, IMC, Virtu, DRW

**Format**: 74 content days + 9 capstones + interview prep + buffer weekends, ~15 months at weekend pace

**Language**: Python (demos + exercises) with C snippets where hardware-level visibility is needed

**Dependencies**: Linux machine or VM recommended (many demos use `/proc`, `perf`, `strace`)

---

## How to Use This Curriculum

```
Weekend rhythm (same as concurrency repo):
  Saturday  → Read content file, run all demos, take notes
  Sunday    → Do exercises, check quiz, compare solutions
  Capstone  → Build the phase project (1-2 weekends)
  Buffer    → Review weak spots, re-run demos, read man pages
```

**Each content file** (`day_NN_topic.py`):
- Theory in the top docstring with ASCII diagrams
- 4-5 runnable demos illustrating concepts
- Interview Q&A woven throughout
- Key takeaways at the bottom

**Each exercise file** (`exercise_day_NN.py`):
- 5 multiple-choice quiz questions
- 4-5 hands-on exercises (implement, debug, observe, compare)
- Full solutions at the bottom

**Each capstone** (`capstone_phase_N_project.py`):
- Production-scale project combining all phase concepts
- 200-400 lines, fully runnable, stdlib only

---

## Phase 1: Foundations & Architecture (Days 1-8)

*Goal*: Understand what an OS does, how it sits between hardware and software,
and the fundamental abstractions (processes, threads, syscalls) that every
later topic builds on.

*Why HFT cares*: Interviewers test whether you understand the cost of crossing
kernel boundaries and what "userspace" actually means.

| Weekend | Day | Topic | Key Concepts | HFT Relevance |
|---------|-----|-------|-------------|----------------|
| 1 | 1 | What Is an OS? | Kernel vs userspace, protection rings, monolithic vs micro | Foundation for understanding kernel bypass |
| 1 | 2 | CPU Architecture Primer | Registers, pipeline stages, instruction cycle, ISA | Pipeline stalls = latency; branch prediction matters |
| 2 | 3 | Processes | fork/exec, process states, PCB, PID, exit codes | Process isolation, how your trading app is a process |
| 2 | 4 | Threads | Kernel vs user threads, thread models (1:1, M:N), pthreads | Every HFT system is multi-threaded |
| 3 | 5 | System Calls Deep Dive | strace, syscall overhead, vDSO, fast path | Minimizing syscalls is a core HFT optimization |
| 3 | 6 | Interrupts & Traps | Hardware/software interrupts, IDT, ISR, top/bottom half | IRQ affinity tuning, interrupt storms |
| 4 | 7 | Boot Process & Init | BIOS/UEFI → bootloader → kernel → init/systemd | Understanding the full stack |
| 4 | 8 | OS Abstractions | Everything is a file, /proc, /sys, namespaces | /proc/cpuinfo, /sys/devices — your tuning interface |
| 5 | -- | **Capstone: System Call Tracer** | -- | |
| **6** | **--** | **Buffer: review Phase 1, redo exercises, rest** | | |

**Capstone**: *System Call Tracer* — Build a Python tool that intercepts and
logs system calls for a child process (using ptrace via ctypes), categorizes
them (file, network, memory, process), and reports overhead statistics.

**Buffer weekend**: Review, re-run demos, explore `/proc` and `/sys` on your machine.

**Interview questions for this phase:**
- "Explain the difference between kernel mode and user mode. What's the cost of transitioning between them?" — HRT (Day 1, 5)
- "What happens during a fork() call? Walk through the kernel's steps including how the page table is set up." — Jane Street (Day 3)
- "You run strace on a trading application and see 10,000 futex() calls per second. What's happening and how would you reduce them?" — Tower Research (Day 5)
- "What information can you extract from /proc/[pid]/status and /proc/[pid]/maps? How would you use these for debugging a production process?" — DRW (Day 8)
- "Explain the difference between hardware interrupts and software interrupts. How does interrupt handling affect latency in a trading system?" — HRT (Day 6)
- "What is vDSO and why does it matter for gettimeofday() performance in high-frequency trading?" — Jump Trading (Day 5)
- "How would you determine which system calls a trading application makes most frequently? What tool would you use and what would you look for?" — Citadel (Day 5)
- "Compare the 1:1 and M:N thread models. Why does Linux use 1:1 and what are the implications?" — Jane Street (Day 4)
- "A process is consuming 100% CPU but the application claims it's idle. How do you diagnose this using /proc?" — Two Sigma (Day 8)
- "What's the difference between a process and a thread from the kernel's perspective? How does clone() unify them?" — Optiver/IMC (Day 3-4)

---

## Phase 2: Process Scheduling (Days 9-16)

*Goal*: Master how the OS decides which process/thread runs on which CPU and
when. Understand the latency implications of every scheduling decision.

*Why HFT cares*: Scheduling jitter is the #1 enemy of deterministic latency.
HFT firms ask about CFS internals, CPU isolation, and SCHED_FIFO vs SCHED_RR.

| Weekend | Day | Topic | Key Concepts | HFT Relevance |
|---------|-----|-------|-------------|----------------|
| 7 | 9 | Scheduling Fundamentals | Preemptive vs cooperative, time slice, quantum | Why preemption causes latency spikes |
| 7 | 10 | Classical Algorithms | FCFS, SJF, Round Robin, Priority, MLFQ | Interview staples — know tradeoffs cold |
| 8 | 11 | Linux CFS | Red-black tree, vruntime, nice values, load weights | The scheduler your code actually runs under |
| 8 | 12 | Real-Time Scheduling | SCHED_FIFO, SCHED_RR, SCHED_DEADLINE, rt_priority | HFT hot paths use SCHED_FIFO |
| 9 | 13 | Context Switching | What happens in a switch, cost measurement, TLB flush | Every context switch = ~1-10μs of lost time |
| 9 | 14 | CPU Affinity & Isolation | taskset, cpuset, isolcpus, nohz_full | Core pinning is day-1 HFT optimization |
| 10 | 15 | Multiprocessor Scheduling | SMP, load balancing, migration cost, run queues | Why migration between cores kills cache |
| 10 | 16 | Scheduling for Low Latency | Busy polling, tickless kernel, adaptive ticks | Eliminating scheduler interference entirely |
| 11 | -- | **Capstone: Scheduler Simulator** | -- | |
| **12** | **--** | **Buffer: review Phase 2, redo exercises, rest** | | |

**Capstone**: *Scheduler Simulator* — Build a Python simulator that implements
FCFS, SJF, Round Robin, CFS, and SCHED_FIFO. Feed it process arrival/burst
traces and compare turnaround time, wait time, and tail latency across
algorithms. Visualize scheduling timelines with ASCII Gantt charts.

**Buffer weekend**: Profile your own machine with `perf sched` and `chrt`.

**Interview questions for this phase:**
- "Explain the difference between SCHED_FIFO and busy-wait polling in SCHED_OTHER. Which is lower latency and why?" — HRT (Day 12, 16)
- "Walk through a context switch. What gets saved? What's the cost?" — Jump Trading (Day 13)
- "Explain CFS: vruntime, red-black tree, nice values, load balancing." — Jane Street (Day 11)
- "What is the Linux scheduler? Compare CFS with real-time scheduling." — DRW (Day 11-12)
- "How do you pin threads to cores? What's the difference between taskset and cpuset?" — DRW (Day 14)
- "What's the cost of a context switch?" — Common across all firms (Day 13)
- Implement a thread-safe task scheduler. — HRT
- "You observe occasional 50μs latency spikes on a core running your hot path. Walk through your debugging approach to identify scheduling-related causes." — Citadel (Day 16)
- "What is nohz_full and how does it differ from isolcpus? When would you use both together?" — HRT (Day 14, 16)
- "Explain what happens when a SCHED_FIFO thread on core 3 is preempted by an IRQ. How would you prevent this?" — Jump Trading (Day 12, 14)
- "Your strategy thread occasionally gets migrated to another core despite being pinned. What tools would you use to detect this, and what could cause it?" — Optiver/IMC (Day 14-15)
- "How does the scheduler load balancer work in Linux SMP? Why is load balancing bad for latency-critical threads?" — Two Sigma (Day 15)
- "Compare cooperative multitasking (busy polling) vs preemptive scheduling for a market data handler. What are the tradeoffs?" — Tower Research (Day 9, 16)
- "What's the tickless kernel (NO_HZ_FULL)? How does it help with latency and what are the caveats?" — Virtu (Day 16)
- "You have 8 threads and 8 isolated cores. Design the assignment. What tool would you use and what could go wrong if you get the NUMA topology wrong?" — DRW (Day 14-15)

---

## Phase 3: Memory Management (Days 17-26)

*Goal*: Understand how virtual memory works from page tables to TLB to physical
allocation, and why every memory decision has latency consequences.

*Why HFT cares*: TLB misses, page faults, and NUMA effects are measurable
sources of latency. Interviewers ask about huge pages, mmap, and malloc internals.

| Weekend | Day | Topic | Key Concepts | HFT Relevance |
|---------|-----|-------|-------------|----------------|
| 13 | 17 | Virtual Memory | Address spaces, address translation, MMU | Foundation for everything memory-related |
| 13 | 18 | Page Tables | Single/multi-level tables, PTE format, page walk | Why 4-level page walks are expensive |
| 14 | 19 | TLB | TLB structure, TLB misses, TLB flush, PCID | TLB misses = 10-100ns penalty per access |
| 14 | 20 | Page Faults | Major vs minor faults, demand paging, copy-on-write | Pre-faulting memory to avoid runtime faults |
| 15 | 21 | Memory Allocation | malloc internals (ptmalloc, jemalloc, tcmalloc), brk/mmap | Custom allocators for deterministic latency |
| 15 | 22 | Huge Pages | 2MB/1GB pages, THP, explicit HugeTLB, khugepaged | Reducing TLB pressure by 512x |
| 16 | 23 | Memory-Mapped Files | mmap, shared/private mappings, msync, MAP_POPULATE | Shared memory for IPC, market data replay |
| 16 | 24 | NUMA Architecture | Topology, allocation policies, numactl, mbind | Wrong NUMA node = 2-3x memory latency |
| 17 | 25 | Memory Protection | Segments, guard pages, ASLR, stack canaries, W^X | Security without sacrificing performance |
| 17 | 26 | Swapping & OOM | Swap, OOM killer, memory pressure, cgroups memory | HFT systems disable swap entirely |
| 18 | -- | **Capstone: Memory Allocator** | -- | |
| **19** | **--** | **Buffer: review Phase 3, redo exercises, rest** | | |

**Capstone**: *Memory Allocator* — Build a custom memory pool allocator in Python
(backed by mmap + ctypes) that supports fixed-size block allocation with O(1)
alloc/free, pre-faulted and huge-page-backed memory, and NUMA-aware placement.
Benchmark against system malloc.

**Buffer weekend**: Explore /proc/[pid]/maps, /proc/meminfo, numastat on your machine.

**Interview questions for this phase:**
- "On every memory access, how many dependent loads does a page walk require for 4KB pages? How does this change with huge pages?" — HRT (Day 18-22)
- "Walk through what happens when you call malloc(16)." — HRT (Day 21)
- "What is a TLB shootdown? When does it happen and why is it dangerous for latency?" — HRT (Day 19)
- "Implement malloc/free with a free list." — Jump Trading (Day 21)
- "What happens when you mmap a file? When does the data actually get read?" — Jane Street (Day 23)
- "What are cgroups? How do you use memory cgroups to prevent OOM?" — Citadel (Day 26)
- "What is NUMA? How do you ensure memory allocation is local to the CPU?" — Tower Research (Day 24)
- "Explain virtual memory end to end: access → MMU → TLB → page walk → physical." — Two Sigma (Day 17-19)
- "How do huge pages reduce TLB pressure? What are the tradeoffs?" — Two Sigma (Day 22)
- "What's the difference between a major and minor page fault?" — Two Sigma (Day 20)
- "What happens when you call malloc?" — Common across all firms (Day 21)
- "Why is a TLB miss expensive?" — Common across all firms (Day 19)
- "Why huge pages?" — Common across all firms (Day 22)
- "How does jemalloc differ from ptmalloc2? Why would an HFT system prefer one over the other?" — Jump Trading (Day 21)
- "Explain copy-on-write. What triggers it and what is the latency impact of a COW fault during a hot path?" — HRT (Day 20)
- "You call mmap with MAP_POPULATE. What does the kernel do differently and why is this important for latency-sensitive applications?" — HRT (Day 23)
- "Design a pre-allocated memory pool for a trading system. What OS features would you use to guarantee no page faults at runtime?" — Optiver/IMC (Day 20-22)
- "What are Transparent Huge Pages (THP)? Why do many HFT firms disable them despite the TLB benefit?" — Citadel (Day 22)
- "How do cgroups v1 memory limits interact with the OOM killer? How would you configure memory isolation for multiple strategies on one server?" — Two Sigma (Day 26)
- "Walk through the multi-level page table on x86-64. Why four levels? What's the cost of each level?" — Jane Street (Day 18)
- "You notice your application's RSS keeps growing but heap usage is flat. What could cause this and how would you investigate using /proc?" — Tower Research (Day 17, 20)
- "Explain the difference between brk/sbrk and mmap for memory allocation. When does glibc choose one over the other?" — DRW (Day 21)
- "How does PCID (Process Context ID) help with TLB performance during context switches?" — Virtu (Day 19)

---

## Phase 4: CPU Cache & Performance (Days 27-34)

*Goal*: Understand the memory hierarchy from registers to DRAM, and learn to
write cache-friendly code that avoids the pitfalls interviewers love to ask about.

*Why HFT cares*: Cache misses dominate latency in optimized systems. False sharing,
poor locality, and branch misprediction are top interview topics at every HFT firm.

| Weekend | Day | Topic | Key Concepts | HFT Relevance |
|---------|-----|-------|-------------|----------------|
| 20 | 27 | Cache Hierarchy | L1i/L1d/L2/L3, cache organization, associativity, sets | L1 hit = 1ns, L3 miss = 100ns — 100x difference |
| 20 | 28 | Cache Lines | 64-byte lines, alignment, spatial/temporal locality | Data layout determines cache behavior |
| 21 | 29 | False Sharing | Detection, padding, \_\_cacheline\_aligned | Classic interview question at every HFT firm |
| 21 | 30 | Cache Coherence | MESI protocol, snooping, directory-based, invalidation | Why shared-write patterns kill throughput |
| 22 | 31 | Branch Prediction | BTB, PHT, speculative execution, branchless code | Unpredictable branches = pipeline flushes |
| 22 | 32 | Prefetching | Hardware prefetcher, \_\_builtin\_prefetch, stream buffers | Hiding memory latency with lookahead |
| 23 | 33 | Memory Ordering & Barriers | Store buffers, load buffers, memory fences, TSO | Why x86 is "easy" and ARM is "hard" |
| 23 | 34 | Profiling with perf | perf stat, perf record, cache-misses, LLC-load-misses | Measuring what matters, not guessing |
| 24 | -- | **Capstone: Cache-Aware Data Structures** | -- | |
| **25** | **--** | **Buffer: review Phase 4, redo exercises, rest** | | |

**Capstone**: *Cache-Aware Data Structures* — Build and benchmark three versions
of a key-value store: naive (pointer-chasing hash map), cache-friendly (open
addressing with linear probing), and cache-oblivious (van Emde Boas layout).
Measure L1/L2/L3 miss rates with perf counters via ctypes.

**Buffer weekend**: Profile a real program with `perf stat` and `perf record`.

**Interview questions for this phase:**
- "What is false sharing? How do you detect it? How do you fix it?" — Jump Trading (Day 29)
- "Explain the MESI protocol. What's the cost of a cache line in Modified state on another core?" — Jump Trading (Day 30)
- "Detect false sharing given a struct layout. Fix it." — Optiver/IMC (Day 29)
- "What's a cache line? How big on x86? Why does alignment matter?" — Optiver/IMC (Day 28)
- "Explain branch prediction. How do you write branchless code?" — Optiver/IMC (Day 31)
- "What's false sharing?" — Common across all firms (Day 29)
- "What's a cache line?" — Common across all firms (Day 28)
- "What's MESI?" — Common across all firms (Day 30)
- "What does perf stat show?" — Common across all firms (Day 34)
- "You have a struct with a read-mostly field and a write-heavy counter. How would you lay out the struct for optimal cache behavior in a multi-threaded system?" — HRT (Day 28-29)
- "Explain the difference between L1 instruction cache and L1 data cache. How can a hot path exceed L1i capacity and what's the performance impact?" — HRT (Day 27)
- "What's the difference between temporal and spatial locality? Give an example of code that has good spatial but poor temporal locality." — Jane Street (Day 28)
- "How does hardware prefetching work? When can it hurt performance rather than help?" — Jump Trading (Day 32)
- "Walk through what happens in the MESI protocol when Core 0 writes to a cache line that Core 1 has in Shared state." — Citadel (Day 30)
- "You run perf stat and see a high LLC-load-miss rate. Walk through your approach to identify which data structures are causing the misses." — Tower Research (Day 34)
- "Explain store-to-load forwarding. When does it fail and why does that matter for latency?" — Jump Trading (Day 33)
- "Compare array-of-structs (AoS) vs struct-of-arrays (SoA) for iterating over market data fields. Which is more cache-friendly and why?" — Two Sigma (Day 28)
- "How would you use perf record + perf annotate to find the exact cache-miss-causing instruction in your hot path?" — Virtu (Day 34)
- "What's a write-combining buffer? How does non-temporal store (movnti) bypass the cache hierarchy and when would you use it?" — Optiver/IMC (Day 27, 32)

---

## Phase 5: Synchronization & Kernel Primitives (Days 35-42)

*Goal*: Understand how the kernel implements locks, and learn the low-level
primitives that your high-level threading code compiles down to.

*Why HFT cares*: Knowing futex internals, spinlock tradeoffs, and RCU lets you
choose (or build) the right synchronization for nanosecond-sensitive code.

| Weekend | Day | Topic | Key Concepts | HFT Relevance |
|---------|-----|-------|-------------|----------------|
| 26 | 35 | Atomic Operations | CAS, fetch-and-add, LL/SC, atomic width | Foundation of all lock-free programming |
| 26 | 36 | Spinlocks | Test-and-set, test-and-test-and-set, ticket locks, MCS | When spinning beats sleeping (short critical sections) |
| 27 | 37 | Mutexes & Futexes | Futex syscall, fast path (no syscall), slow path (wait queue) | pthread_mutex is a futex under the hood |
| 27 | 38 | Read-Write Locks | Shared vs exclusive, reader/writer starvation, seqlocks | Market data = many readers, few writers |
| 28 | 39 | RCU | Read-Copy-Update, grace periods, quiescent states | How the Linux kernel avoids locking entirely |
| 28 | 40 | Memory Barriers in Practice | acquire/release semantics, full fences, compiler barriers | Writing correct lock-free code on real hardware |
| 29 | 41 | Lock-Free Kernel Structures | Per-CPU data, seqlocks, hazard pointers, epoch-based reclamation | Patterns used in kernel and HFT systems alike |
| 29 | 42 | Priority Inversion | Mars Pathfinder, priority inheritance, priority ceiling | Classic interview story + real embedded concern |
| 30 | -- | **Capstone: Futex from Scratch** | -- | |
| **31** | **--** | **Buffer: review Phase 5, redo exercises, rest** | | |

**Capstone**: *Futex from Scratch* — Implement a userspace futex-like primitive
in Python using ctypes to call the actual futex(2) syscall. Build a mutex and
a condition variable on top of it. Benchmark fast path (uncontended lock) vs
slow path (contended, kernel-mediated) latency.

**Buffer weekend**: Read the futex(2) man page, explore /proc/lock_stat.

**Interview questions for this phase:**
- "Explain memory ordering guarantees on x86 (TSO). What reorderings can happen? Give a concrete example." — Jump Trading (Day 40)
- "What's a futex? Explain the fast path and slow path." — Jane Street (Day 37)
- "Explain RCU. When would you use it instead of a read-write lock?" — Citadel (Day 39)
- Implement a lock-free stack with CAS. — Jump Trading (Day 41)
- Implement a spinlock with exponential backoff. — Jump Trading (Day 36)
- Implement a spinlock with backoff. — Jane Street (Day 36)
- "What's a futex?" — Common across all firms (Day 37)
- "What's RCU?" — Common across all firms (Day 39)
- "What's a store buffer?" — Common across all firms (Day 40)
- "Compare CAS-based spinlock vs ticket lock vs MCS lock. Which scales best under high contention and why?" — HRT (Day 36)
- "You have a shared counter updated by 32 threads. Compare atomic increment, mutex-protected increment, and per-thread counters with periodic aggregation. What's the tradeoff?" — Two Sigma (Day 35-36)
- "Explain acquire and release semantics. Write pseudocode for a flag-based producer-consumer using only acquire/release instead of a full fence." — Jump Trading (Day 40)
- "What is the ABA problem in lock-free programming? How do hazard pointers or tagged pointers solve it?" — Jump Trading (Day 41)
- "Explain priority inversion with the Mars Pathfinder story. How does priority inheritance solve it and does Linux support it?" — Jane Street (Day 42)
- "When should you use a spinlock vs a mutex in a trading system? What factors drive the decision?" — Optiver/IMC (Day 36-37)
- "What's a seqlock? Why is it ideal for read-mostly data like timestamps or market data snapshots?" — HRT (Day 38, 41)
- "Describe how the Linux kernel's futex(2) uses a hash table of wait queues. What happens during contention and how does this affect tail latency?" — Citadel (Day 37)
- "You're seeing unexpected latency spikes from pthread_mutex_lock. How would you investigate whether it's falling into the slow (kernel) path?" — Tower Research (Day 37)
- "Design a wait-free reader for a shared configuration struct that a single writer updates periodically. What primitives would you use?" — DRW (Day 38, 41)

---

## Phase 6: I/O & File Systems (Days 43-50)

*Goal*: Understand how data moves between disk/network and your process, what
the kernel does on each I/O call, and how to minimize kernel involvement.

*Why HFT cares*: I/O path optimization (io_uring, O_DIRECT, pre-allocated buffers)
is critical for logging, market data replay, and persistence.

| Weekend | Day | Topic | Key Concepts | HFT Relevance |
|---------|-----|-------|-------------|----------------|
| 32 | 43 | File Descriptors & VFS | fd table, inode, dentry, VFS abstraction layer | Everything is a file — sockets, pipes, devices |
| 32 | 44 | Block I/O Layer | Request queues, I/O schedulers (mq-deadline, BFQ, none) | Choosing the right scheduler for your workload |
| 33 | 45 | Page Cache | Readahead, writeback, dirty pages, /proc/sys/vm | Page cache is why second reads are fast |
| 33 | 46 | Direct I/O | O_DIRECT, O_SYNC, alignment requirements, when to use | Bypassing page cache for deterministic latency |
| 34 | 47 | io_uring | SQ/CQ rings, submissions, completions, fixed buffers | The future of async I/O — no syscall per operation |
| 34 | 48 | File System Internals | ext4 structure, journaling, fsync semantics, barriers | Why fsync is expensive and when you need it |
| 35 | 49 | Signals | Signal delivery, handlers, async-signal-safety, signalfd | Why signals are tricky in multi-threaded programs |
| 35 | 50 | IPC Mechanisms | Pipes, FIFOs, Unix domain sockets, shared memory, eventfd | Choosing the right IPC for your latency budget |
| 36 | -- | **Capstone: Async I/O Engine** | -- | |
| **37** | **--** | **Buffer: review Phase 6, redo exercises, rest** | | |

**Capstone**: *Async I/O Engine* — Build a Python wrapper around io_uring (via
ctypes) that supports batched file reads/writes with pre-registered buffers.
Compare throughput and latency against synchronous I/O and Python's asyncio
file operations.

**Buffer weekend**: Benchmark I/O paths on your machine with fio, explore /proc/diskstats.

**Interview questions for this phase:**
- "What does O_DIRECT do? When would you use it vs normal I/O?" — Jane Street (Day 46)
- "What is io_uring? How does it avoid syscall overhead?" — Citadel (Day 47)
- "Explain page cache writeback. When can it cause unexpected latency spikes?" — Citadel (Day 45)
- "Build a zero-copy file transfer using sendfile/splice." — Tower Research (Day 47)
- "Explain IPC mechanisms. Compare shared memory vs Unix domain sockets for latency." — DRW (Day 50)
- "What's io_uring?" — Common across all firms (Day 47)
- "What's O_DIRECT?" — Common across all firms (Day 46)
- "Your trading application logs every order. How would you design the logging I/O path to add zero latency to the hot path?" — HRT (Day 46-47)
- "Explain the difference between O_SYNC, O_DSYNC, and fsync(). When would you use each for trade logging?" — Jane Street (Day 48)
- "Walk through the io_uring submission/completion ring mechanism. How does it avoid one syscall per I/O operation?" — HRT (Day 47)
- "What is readahead and how does the kernel decide how much to read ahead? When would you disable it for a trading workload?" — Two Sigma (Day 45)
- "Compare eventfd, pipe, and Unix domain socket for waking a thread from another thread. Which is lowest latency and why?" — Jump Trading (Day 50)
- "You notice your application's write latency spikes every 30 seconds. You suspect page cache dirty writeback. How would you diagnose and fix this?" — Citadel (Day 45)
- "What is the VFS layer? How does it abstract different filesystems and why does that abstraction have a cost?" — Jane Street (Day 43)
- "Explain how sendfile() achieves zero-copy. What are its limitations compared to splice()?" — Optiver/IMC (Day 47)
- "How do signals interact with multi-threaded programs? Why is signalfd() preferred over traditional signal handlers in server applications?" — DRW (Day 49)
- "Design a shared memory IPC scheme for passing market data updates between a feed handler process and multiple strategy processes. What synchronization would you use?" — Virtu (Day 50)

---

## Phase 7: Network Stack (Days 51-60)

*Goal*: Understand the full path of a network packet from NIC to application,
and learn every technique HFT firms use to make that path shorter and faster.

*Why HFT cares*: Network latency optimization IS the HFT operating systems
interview. Expect questions on epoll internals, zero-copy, kernel bypass,
timestamping, and TCP tuning.

| Weekend | Day | Topic | Key Concepts | HFT Relevance |
|---------|-----|-------|-------------|----------------|
| 38 | 51 | Socket Internals | sk_buff, socket buffers, protocol registration | Understanding what happens below socket() |
| 38 | 52 | TCP Deep Dive | State machine, congestion (Cubic, BBR), Nagle, TCP_NODELAY | TCP_NODELAY is always on in HFT |
| 39 | 53 | UDP & Multicast | Multicast groups, IGMP, PGM, socket options | Market data feeds use UDP multicast |
| 39 | 54 | epoll Deep Dive | Edge vs level triggered, epoll_ctl internals, thundering herd | epoll is the backbone of every event loop |
| 40 | 55 | Zero-Copy Networking | sendfile, splice, MSG_ZEROCOPY, vmsplice | Eliminating memcpy from the data path |
| 40 | 56 | Kernel Bypass: DPDK | Poll-mode drivers, huge pages, EAL, rte_mbuf | DPDK is used at every major HFT firm |
| 41 | 57 | Kernel Bypass: AF_XDP & io_uring | AF_XDP sockets, XDP programs, io_uring networking | Lighter-weight bypass without full DPDK |
| 41 | 58 | RDMA & InfiniBand | RDMA verbs, one-sided ops, zero-copy, libibverbs | Exchange co-location uses RDMA/InfiniBand |
| 42 | 59 | Network Timestamps | SO_TIMESTAMPING, hardware timestamps, PTP, NTP | Nanosecond-accurate timing for fair sequencing |
| 42 | 60 | TCP/Network Tuning | Buffer sizes, tcp_tw_reuse, interrupt coalescing, RSS/RPS | The sysctl checklist every HFT engineer knows |
| 43 | -- | **Capstone: Market Data Feed Handler** | -- | |
| **44** | **--** | **Buffer: review Phase 7, redo exercises, rest** | | |

**Capstone**: *Market Data Feed Handler* — Build a UDP multicast receiver that
joins a multicast group, receives simulated market data packets, parses them
with zero-copy techniques, timestamps arrivals with hardware-granularity clocks,
and feeds parsed updates into a lock-free ring buffer for consumer threads.

**Buffer weekend**: Capture packets with tcpdump, explore /proc/net, tune sysctls.

**Interview questions for this phase:**
- "Trace a market-data packet from NIC → DMA → driver → kernel → socket → userspace. Then explain how DPDK shortcuts this." — Jump Trading (Day 51, 56)
- "Compare DPDK and XDP. When would you use each?" — Jump Trading (Day 56-57)
- Build an epoll-based echo server. — Jane Street (Day 54)
- Implement epoll-based TCP server with non-blocking I/O. — Citadel (Day 54)
- Parse a binary protocol from a UDP socket. — HRT/Jump (Day 51-60)
- "What's kernel bypass?" — Common across all firms (Day 56-57)
- "What's RDMA?" — Common across all firms (Day 58)
- "Explain epoll edge vs level triggered" — Common across all firms (Day 54)
- "How do you get nanosecond timestamps?" — Common across all firms (Day 59)
- "What is SO_TIMESTAMPING? Compare software vs hardware timestamps for measuring network latency." — HRT (Day 59)
- "Explain NAPI (New API) in the Linux network stack. How does it balance interrupt-driven and polling-driven packet processing?" — HRT (Day 51)
- "What TCP socket options would you set for a trading connection and why? Cover TCP_NODELAY, TCP_QUICKACK, SO_SNDBUF, SO_RCVBUF." — Citadel (Day 52, 60)
- "Explain RSS (Receive Side Scaling) and RPS (Receive Packet Steering). How do they affect multicore packet processing and which is better for latency?" — Jump Trading (Day 60)
- "Walk through what happens in the kernel when you call send() on a TCP socket. Where are the copies and how would you eliminate them?" — Jane Street (Day 51-52)
- "Your multicast market data receiver is dropping packets. Walk through the diagnostic steps from NIC ring buffer to application socket buffer." — Optiver/IMC (Day 53)
- "Compare AF_XDP and DPDK for a market data feed handler. What are the operational and deployment tradeoffs?" — Two Sigma (Day 56-57)
- "What is the thundering herd problem with epoll? How does EPOLLEXCLUSIVE solve it?" — Tower Research (Day 54)
- "Explain how RDMA one-sided operations (read/write) bypass the remote CPU. When is this useful in a trading system?" — DRW (Day 58)
- "How does interrupt coalescing on a NIC affect latency vs throughput? How would you tune it for an HFT application?" — Virtu (Day 60)

---

## Phase 8: Low-Latency Systems Engineering (Days 61-68)

*Goal*: Combine everything into the holistic "system tuning" mindset that HFT
firms expect. Move from understanding individual concepts to engineering
complete low-latency systems.

*Why HFT cares*: This phase IS the job. Every concept here maps directly to
what systems engineers do at HRT, Jump, Optiver, etc. on day one.

| Weekend | Day | Topic | Key Concepts | HFT Relevance |
|---------|-----|-------|-------------|----------------|
| 45 | 61 | Latency Anatomy | Measuring latency, percentiles (p50/p99/p999), jitter, histograms | "What's your p99?" is the first question |
| 45 | 62 | CPU Pinning & Isolation | isolcpus, nohz_full, rcu_nocbs, IRQ affinity | Dedicating cores to critical threads |
| 46 | 63 | NUMA in Practice | Memory placement, thread-to-node binding, numactl, libnuma | Cross-NUMA access = 2-3x latency penalty |
| 46 | 64 | Huge Pages in Practice | HugeTLB reservation, monitoring, libhugetlbfs, DPDK huge pages | Reducing TLB pressure in production |
| 47 | 65 | Kernel Bypass in Practice | Building an end-to-end bypass data path | Putting DPDK/AF_XDP knowledge to work |
| 47 | 66 | Lock-Free Patterns | SPSC ring buffers, memory pools, hazard pointers | The data structures connecting pipeline stages |
| 48 | 67 | Real-Time Linux | PREEMPT_RT patch, cyclictest, latency tuning, kernel config | When you need guaranteed worst-case latency |
| 48 | 68 | System Tuning Checklist | sysctl, grub, BIOS settings, NIC offloads, monitoring | The "golden playbook" for HFT server setup |
| 49 | -- | **Capstone: Low-Latency Order Gateway** | -- | |
| **50** | **--** | **Buffer: review Phase 8, redo exercises, rest** | | |

**Capstone**: *Low-Latency Order Gateway* — Build a simulated order gateway that:
receives market data on a pinned core via UDP, processes it through a lock-free
SPSC ring buffer to a strategy thread on another pinned core, generates orders,
and sends them via pre-connected TCP with TCP_NODELAY. Measure and report
tick-to-trade latency with nanosecond timestamps. Apply every tuning technique
from this phase.

**Buffer weekend**: Profile the capstone, iterate on latency, read HFT blog posts.

**Interview questions for this phase:**
- "How do you isolate CPU cores for a trading application? Walk through isolcpus, nohz_full, rcu_nocbs." — HRT (Day 62)
- "Design CPU/memory layout for a 2-socket NUMA trading server." — HRT (Day 63-64)
- Implement SPSC lock-free ring buffer with cache-line padding. — HRT / Every HFT firm (Day 66)
- Measure and reduce tail latency in a processing pipeline. — Citadel (Day 61)
- "Measure and reduce tail latency." — Two Sigma (Day 61)
- "What does isolcpus do?" — Common across all firms (Day 62)
- "Walk through the BIOS/GRUB settings you'd configure on a trading server before the OS even boots. Include hyper-threading, C-states, and turbo boost." — HRT (Day 68)
- "Explain rcu_nocbs. How does offloading RCU callbacks help latency on isolated cores?" — Jump Trading (Day 62)
- "You've pinned your hot path to core 5. What other system activity might still interrupt that core and how do you prevent it?" — Optiver/IMC (Day 62)
- "Design a complete NIC-to-strategy data path for a trading server. Include core assignments, memory placement, NIC queue configuration, and interrupt affinity." — Citadel (Day 65-66)
- "What does cyclictest measure? How do you interpret its results and what p99 latency is acceptable for a PREEMPT_RT trading system?" — Tower Research (Day 67)
- "Compare pre-faulted huge pages, DPDK memory pools, and custom mmap-based allocators for a market data processing pipeline. When would you use each?" — Two Sigma (Day 64, 66)
- "Your p99 latency is 5μs but p999 is 200μs. What are the likely causes of the tail and how would you systematically eliminate them?" — Jane Street (Day 61)
- "Explain how NIC offloads (TSO, GRO, checksum offload) interact with latency. Which would you enable and which would you disable for HFT?" — Virtu (Day 68)
- "How do you monitor whether your isolated cores are truly isolated at runtime? What /proc files and tools would you check?" — DRW (Day 62, 68)
- "Design a lock-free memory pool that allocates and frees fixed-size buffers with O(1) latency. How do you handle the NUMA topology?" — HRT (Day 63, 66)

---

## Phase 9: Advanced Topics (Days 69-74)

*Goal*: Cover the remaining advanced topics that round out your knowledge and
frequently appear in senior-level interview questions.

*Why HFT cares*: eBPF for observability, virtualization overhead awareness,
security side-channels, and full-stack system architecture are senior interview topics.

| Weekend | Day | Topic | Key Concepts | HFT Relevance |
|---------|-----|-------|-------------|----------------|
| 51 | 69 | Virtualization | Type-1/Type-2 hypervisors, VMX/EPT, SR-IOV, overhead | Co-lo servers, VM escape awareness |
| 51 | 70 | eBPF | BPF programs, tracepoints, XDP, bpftool, BCC | Observability without overhead; XDP for fast packet processing |
| 52 | 71 | Security Side Channels | Meltdown, Spectre, Rowhammer, cache timing attacks | Mitigations have performance cost; interview topic |
| 52 | 72 | Modern Kernel Features | cgroups v2, PSI, memory tiering, io.latency, io.cost | Resource isolation in shared infrastructure |
| 53 | 73 | HFT System Architecture | Full stack: NIC → driver → userspace → strategy → exchange | Putting it ALL together — the big picture |
| 53 | 74 | Containers & Isolation | namespaces, seccomp, capabilities, overlay FS | How your trading system is deployed |
| 54 | -- | **Capstone: eBPF Latency Tracer** | -- | |
| **55** | **--** | **Buffer: review Phase 9, redo exercises, rest** | | |

**Capstone**: *eBPF Latency Tracer* — Build a Python tool (using BCC/bpftrace
wrappers) that attaches eBPF probes to key kernel functions (scheduler, network
stack, memory allocator) and produces a real-time latency dashboard showing
where time is being spent in the kernel for a target process.

**Interview questions for this phase:**
- "How do you debug latency in production without adding overhead?" — Citadel (Day 70)
- "What is eBPF? How would you use it to trace syscall latency?" — Tower Research (Day 70)
- "What are cgroups? How do you use memory cgroups to prevent OOM?" — Citadel (Day 72)
- "Write an eBPF program that traces every context switch on a specific core and reports the scheduling latency. How would you attach it?" — HRT (Day 70)
- "Compare tracepoints, kprobes, and uprobes. When would you use each for debugging a production trading system?" — Tower Research (Day 70)
- "What is PSI (Pressure Stall Information)? How would you use it to detect resource contention before it impacts trading performance?" — Two Sigma (Day 72)
- "Explain Linux namespaces. How do PID, network, and mount namespaces provide container isolation? What's the performance overhead?" — Citadel (Day 74)
- "How does SR-IOV work? Why is it important for running trading applications in VMs without losing network performance?" — Jump Trading (Day 69)
- "What are the performance implications of Spectre/Meltdown mitigations? How do you measure their impact and what kernel options control them?" — Optiver/IMC (Day 71)
- "Design a monitoring system using eBPF that tracks syscall latency, scheduler delays, and network packet processing time for a trading application — all without modifying the application." — Jane Street (Day 70)
- "How do cgroups v2 differ from v1? What improvements does unified hierarchy bring for resource isolation?" — DRW (Day 72)
- "You need to deploy 4 independent trading strategies on one physical server. Design the isolation scheme using cgroups, namespaces, and CPU pinning." — Virtu (Day 72, 74)
- "What is io.latency in cgroups v2? How would you use it to protect latency-critical I/O from background workloads?" — Two Sigma (Day 72)

---

## Interview Prep (Day 75)

| Section | Format | Count |
|---------|--------|-------|
| Rapid Fire | 30-second answers | 20 questions |
| Deep Dive | Whiteboard-style explanation | 5 topics |
| Spot the Bug | Find the performance/correctness bug | 5 code snippets |
| System Design | Design a low-latency subsystem | 3 prompts |
| Behavioral/War Stories | "Tell me about a time..." | 5 probes |

### Rapid Fire Questions (the kind HRT/Jane Street/Jump ask)

1. What happens when you call `malloc(16)`?
2. Why is `TLB miss` expensive? How expensive?
3. What's a cache line? How big on x86?
4. Explain false sharing in 30 seconds.
5. What's the difference between a major and minor page fault?
6. Why do HFT systems use huge pages?
7. What does `TCP_NODELAY` do and why is it always on?
8. What's a futex? Why is the fast path fast?
9. Explain MESI protocol in 30 seconds.
10. What's the difference between `SCHED_FIFO` and `SCHED_RR`?
11. Why does crossing a NUMA boundary hurt latency?
12. What's the difference between `epoll` edge-triggered and level-triggered?
13. What does `isolcpus` do?
14. Why is `mmap` useful for shared memory?
15. What's kernel bypass and why does HFT use it?
16. What's the cost of a context switch?
17. What's a store buffer and why does it exist?
18. What does `perf stat` tell you that `time` doesn't?
19. What's the difference between `O_DIRECT` and normal I/O?
20. What's RCU and when would you use it?

### Deep Dive Topics

1. **Walk through a packet's journey**: NIC → driver → kernel → socket → userspace.
   Include DMA, sk_buff, protocol processing, copy-to-user. Then explain how
   kernel bypass (DPDK) shortcuts this.

2. **Explain virtual memory end to end**: Process accesses address → MMU → TLB
   check → page walk → physical memory. Cover TLB miss, page fault, demand
   paging, huge pages, NUMA effects.

3. **Design a lock-free SPSC queue**: Draw the ring buffer, explain how producer
   and consumer pointers work, why you need memory barriers, what happens on
   wrap-around, cache line padding for the pointers.

4. **Explain CFS scheduling**: vruntime, red-black tree, nice values, time slice
   calculation, load balancing across cores. Compare with SCHED_FIFO for
   real-time threads.

5. **Explain io_uring**: SQ/CQ rings, how submissions and completions work without
   syscalls, fixed buffers, batching. Compare with epoll + read/write.

### System Design Prompts

1. **Design a market data distribution system**: Receive UDP multicast from
   exchange, normalize, fan out to N strategy processes on the same machine
   with <1μs added latency.

2. **Design a logging system for a trading engine**: Must not add latency to
   the hot path, must be crash-safe, must handle 10M events/sec.

3. **Design CPU/memory layout for a trading server**: 2-socket NUMA, 32 cores
   per socket. You have: market data handler, 4 strategies, risk checker,
   order sender, logger. How do you assign cores, memory, and NICs?

---

## LeetCode / Practice Problem Mapping

These aren't traditional LeetCode but OS-flavored coding problems frequently
asked at HFT firms:

| Phase | Problem | Source |
|-------|---------|--------|
| 2 | Implement a thread-safe task scheduler | Common at HRT |
| 3 | Implement malloc/free with a free list | Jump Trading classic |
| 4 | Detect false sharing given a struct layout | Optiver/IMC |
| 5 | Implement a spinlock with backoff | Jane Street systems |
| 5 | Implement a lock-free stack with CAS | Jump Trading |
| 6 | Build a zero-copy file transfer | Tower Research |
| 7 | Implement epoll-based echo server | Every firm |
| 7 | Parse a binary protocol from a UDP socket | HRT/Jump |
| 8 | Implement SPSC lock-free ring buffer | Every HFT firm |
| 8 | Measure and reduce tail latency | Two Sigma/Citadel |

---

## Past Interview Questions (by firm)

Sourced from Glassdoor, Blind, Reddit, HRT engineering blog, and interview prep repos.
Use these to practice after completing the relevant phase. Cross-references the
companion networks repo where relevant.

### HRT (Hudson River Trading)

**OS / Low-Level Systems** (HRT blog confirms: C++ candidates need "significant low-level knowledge about how computers work")
1. "On every memory access, how many dependent loads does a page walk require for 4KB pages? How does this change with huge pages?" (Phase 3 Day 18-22)
2. "Walk through what happens when you call malloc(16)." (Phase 3 Day 21 + Bonus B2)
3. "What is a TLB shootdown? When does it happen and why is it dangerous for latency?" (Phase 3 Day 19)
4. "Explain the difference between SCHED_FIFO and busy-wait polling in SCHED_OTHER. Which is lower latency and why?" (Phase 2 Day 12, 16 + Phase 8 Day 62)
5. "How do you isolate CPU cores for a trading application? Walk through isolcpus, nohz_full, rcu_nocbs." (Phase 8 Day 62)
6. "Design CPU/memory layout for a 2-socket NUMA trading server." (Phase 8 Day 63-64)

**Coding**
7. Implement a thread-safe task scheduler. (Phase 2)
8. Parse a binary protocol from a UDP socket. (Networks repo Phase 6)
9. Implement SPSC lock-free ring buffer with cache-line padding. (Phase 8 Day 66)

### Jump Trading

**Low-Latency Systems**
1. "Trace a market-data packet from NIC → DMA → driver → kernel → socket → userspace. Then explain how DPDK shortcuts this." (Phase 7 Day 51, 56)
2. "Explain memory ordering guarantees on x86 (TSO). What reorderings can happen? Give a concrete example." (Phase 5 Day 40 + Bonus B2)
3. "What is false sharing? How do you detect it? How do you fix it?" (Phase 4 Day 29)
4. "Explain the MESI protocol. What's the cost of a cache line in Modified state on another core?" (Phase 4 Day 30)
5. "Implement malloc/free with a free list." (Phase 3 Day 21 — classic Jump question)
6. "Walk through a context switch. What gets saved? What's the cost?" (Phase 2 Day 13)
7. "Compare DPDK and XDP. When would you use each?" (Phase 7 Day 56-57 + Bonus B7)

**Coding**
8. Implement a lock-free stack with CAS. (Phase 5 Day 41)
9. Implement a spinlock with exponential backoff. (Phase 5 Day 36)

### Jane Street

**Systems**
1. "What's a futex? Explain the fast path and slow path." (Phase 5 Day 37)
2. "Explain CFS: vruntime, red-black tree, nice values, load balancing." (Phase 2 Day 11)
3. "What happens when you mmap a file? When does the data actually get read?" (Phase 3 Day 23)
4. "What does O_DIRECT do? When would you use it vs normal I/O?" (Phase 6 Day 46)

**Coding**
5. Implement a spinlock with backoff. (Phase 5 Day 36)
6. Build an epoll-based echo server. (Phase 7 Day 54)

### Citadel Securities

**Infrastructure / OS**
1. "What is io_uring? How does it avoid syscall overhead?" (Phase 6 Day 47)
2. "Explain page cache writeback. When can it cause unexpected latency spikes?" (Phase 6 Day 45)
3. "What are cgroups? How do you use memory cgroups to prevent OOM?" (Phase 3 Day 26 + Phase 9 Day 72)
4. "Explain RCU. When would you use it instead of a read-write lock?" (Phase 5 Day 39)
5. "How do you debug latency in production without adding overhead?" (Phase 9 Day 70 + Bonus B5)

**Coding**
6. Measure and reduce tail latency in a processing pipeline. (Phase 8 Day 61)
7. Implement epoll-based TCP server with non-blocking I/O. (Phase 7 Day 54)

### Tower Research Capital

**Systems**
1. "Build a zero-copy file transfer using sendfile/splice." (Phase 6 Day 47 + Phase 7 Day 55)
2. "What is NUMA? How do you ensure memory allocation is local to the CPU?" (Phase 3 Day 24 + Phase 8 Day 63)
3. "What is eBPF? How would you use it to trace syscall latency?" (Phase 9 Day 70 + Bonus B5)

### Two Sigma

**Systems**
1. "Explain virtual memory end to end: access → MMU → TLB → page walk → physical." (Phase 3 Day 17-19)
2. "How do huge pages reduce TLB pressure? What are the tradeoffs?" (Phase 3 Day 22 + Phase 8 Day 64)
3. "What's the difference between a major and minor page fault?" (Phase 3 Day 20)
4. "Measure and reduce tail latency." (Phase 8 Day 61)

### Optiver / IMC Trading

**Hardware-Aware Programming**
1. "Detect false sharing given a struct layout. Fix it." (Phase 4 Day 29)
2. "What's a cache line? How big on x86? Why does alignment matter?" (Phase 4 Day 28)
3. "Explain branch prediction. How do you write branchless code?" (Phase 4 Day 31)
4. "How would you optimize this inner loop?" (Bonus B1 — SIMD/vectorization)

### DRW

**Systems**
1. "What is the Linux scheduler? Compare CFS with real-time scheduling." (Phase 2 Day 11-12)
2. "How do you pin threads to cores? What's the difference between taskset and cpuset?" (Phase 2 Day 14 + Phase 8 Day 62)
3. "Explain IPC mechanisms. Compare shared memory vs Unix domain sockets for latency." (Phase 6 Day 50)

### Common Across All Firms

These questions appear at nearly every HFT systems interview:

| Question | Relevant Phase |
|----------|---------------|
| "What happens when you call malloc?" | Phase 3 Day 21 + Bonus B2 |
| "Why is a TLB miss expensive?" | Phase 3 Day 19 |
| "What's false sharing?" | Phase 4 Day 29 |
| "What's a cache line?" | Phase 4 Day 28 |
| "What's the cost of a context switch?" | Phase 2 Day 13 |
| "What's a futex?" | Phase 5 Day 37 |
| "What's MESI?" | Phase 4 Day 30 |
| "What does isolcpus do?" | Phase 8 Day 62 |
| "What's kernel bypass?" | Phase 7 Day 56-57 |
| "What's RDMA?" | Phase 7 Day 58 |
| "Why huge pages?" | Phase 3 Day 22 + Phase 8 Day 64 |
| "What's RCU?" | Phase 5 Day 39 |
| "What's io_uring?" | Phase 6 Day 47 |
| "How do you get nanosecond timestamps?" | Phase 7 Day 59 + Bonus B3 |
| "What's a store buffer?" | Phase 5 Day 40 |
| "Explain epoll edge vs level triggered" | Phase 7 Day 54 |
| "What does perf stat show?" | Phase 4 Day 34 + Bonus B4 |
| "What's O_DIRECT?" | Phase 6 Day 46 |

---

## Recommended Reading (by phase)

| Phase | Resource |
|-------|----------|
| 1-3 | *Operating Systems: Three Easy Pieces* (free online) — Chapters on virtualization |
| 4 | *What Every Programmer Should Know About Memory* — Ulrich Drepper (free PDF) |
| 5 | *Is Parallel Programming Hard?* — Paul McKenney (free, covers RCU deeply) |
| 6-7 | *The Linux Programming Interface* — Michael Kerrisk (the reference) |
| 7 | *High Performance Browser Networking* — Ilya Grigorik (free online, TCP/UDP chapters) |
| 8 | *Systems Performance* — Brendan Gregg (the performance bible) |
| All | `man` pages: futex(2), mmap(2), epoll(7), sched(7), numa(7), io_uring(7) |

---

## Pacing Guide

```
Months 1-3:    Phase 1 (Foundations) + Phase 2 (Scheduling)
Months 3-5:    Phase 3 (Memory) + Phase 4 (Cache/CPU)
Months 5-7:    Phase 5 (Synchronization) + Phase 6 (I/O)
Months 7-10:   Phase 7 (Network Stack) + Phase 8 (Low-Latency)
Months 10-13:  Phase 9 (Advanced) + Interview Prep + Bonus
Months 13-15:  Review, mock interviews, capstone polish
```

**Each month**: ~8 content days + exercises + 1 capstone + 1 buffer weekend

**Weekday supplement**: Read one man page or blog post per day (15 min).
Recommended blogs: Brendan Gregg, Julia Evans, LWN.net, Cloudflare blog.

---

## Bonus: Advanced HFT Interview Topics

These 10 bonus modules cover topics that frequently appear in senior-level HFT
interviews but didn't fit neatly into the main 75-day curriculum. Work through
them after completing the main phases, or dip in when preparing for a specific
interview.

| # | Topic | Key Concepts | Interview Question It Answers |
|---|-------|-------------|-------------------------------|
| B1 | SIMD & Vectorization | AVX2/AVX-512, AoS vs SoA, aligned loads | "How would you optimize this inner loop?" |
| B2 | "What Happens When" | malloc, send(), context switch, packet arrival | "Walk me through what happens when..." |
| B3 | TSC & Hardware Timestamps | RDTSC, TSC calibration, clock sources | "How do you get nanosecond timestamps?" |
| B4 | Hardware Perf Counters | perf_event_open, PMU, counter groups | "Write code to count L1 cache misses" |
| B5 | Dynamic Instrumentation | kprobes, uprobes, ftrace, tracepoints | "How do you debug latency in production?" |
| B6 | TCP Offloads | TSO, GRO, GSO, checksum offload | "Why would you disable GRO?" |
| B7 | XDP Deep Dive | XDP actions, AF_XDP, native vs generic | "Compare XDP and DPDK" |
| B8 | NVMe & Storage Perf | NVMe queues, SPDK, persistent memory | "Your trade log adds latency — fix it" |
| B9 | Crash Analysis | Core dumps, dmesg, /proc deep dive, PSI | "App crashed with no logs — now what?" |
| B10 | Co-location Architecture | Exchange connectivity, FPGA, FIX/ITCH | "Walk me through a co-lo trading system" |

**Files**: `content/bonus/bonus_NN_topic.py` + `exercises/bonus/exercise_bonus_NN.py`

---

## Tips for Maximum Learning

1. **Run every demo** — don't just read. Observe the numbers on YOUR machine.
2. **Use strace liberally** — `strace -c` on any program reveals its syscall profile.
3. **Profile with perf** — `perf stat ./program` is your best friend. Use it on demos.
4. **Read man pages** — `man 2 mmap`, `man 7 epoll`, `man 2 futex` are goldmines.
5. **Explore /proc and /sys** — These virtual filesystems ARE the OS's public API.
6. **Build on Linux** — macOS lacks many features (epoll, /proc, cgroups, io_uring). Use a VM if needed.
7. **Connect to concurrency** — Your concurrency repo covers the threading/async side. This repo covers what's underneath.
8. **Think in nanoseconds** — Train yourself: L1 hit = 1ns, L3 miss = 40ns, DRAM = 100ns, SSD = 10μs, HDD = 10ms.
9. **Explain out loud** — Practice explaining each concept in 30 seconds. That's the interview format.
10. **Build the capstones** — They're where understanding becomes skill.
