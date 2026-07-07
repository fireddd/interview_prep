# Recall — Phase 8: Low Latency

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track os/phase8_low_latency`.

## Day 61 — Latency Anatomy
- Q: Why must latency measurement use a monotonic clock, never time.time()?
  A: Wall clock / CLOCK_REALTIME is adjusted by NTP, manual changes, and leap seconds,
     so it can jump backward (producing a negative duration) or forward (an NTP step
     could make a 1us op look like 500ms). A monotonic source only advances steadily,
     so intervals are always valid.
- Q: Why is p99.9 the metric that matters in trading, not the average?
  A: The average hides outliers — a 1us-average system can have a 1ms p99.9 from GC
     pauses, page faults, or context switches. HFT cares about every message because
     any one might carry the profitable signal; if the order that matters is 1ms late
     you lose the trade. Percentiles show how often you're slow; the average doesn't.
- Q: What is coordinated omission and why does it flatter your p99?
  A: A benchmark loop that sends the next request only after the previous response
     "coordinates" with a stall: during a 100ms pause it stops sending, so one bad
     sample gets recorded instead of the ~100 that should have. Real market data keeps
     arriving during your stall and queues up, so every queued message has higher
     latency — the loop under-counts the tail.
- Q: Why log (or HdrHistogram) buckets instead of linear ones for latency histograms?
  A: Linear buckets waste space — covering 1us to 1s needs millions, mostly empty in
     the tail. Log buckets cover a huge range with few buckets but lose precision at
     high values. HdrHistogram adds sub-buckets within each log band for configurable
     precision (e.g. 3 significant digits), covering ns-to-hours in tens of KB.

## Day 62 — CPU Pinning & Isolation
- Q: What does a single core migration cost, and why — enumerate the state that's lost.
  A: 10-100us of jitter. On migration the L1 (32-64KB) and L2 (256KB-1MB) caches are
     cold on the new core (miss storm), the TLB is flushed (page walks needed), and
     the branch predictor state is lost (mispredictions spike). Pinning keeps the
     caches warm, so latency stays deterministic.
- Q: What does isolcpus do, and what does it NOT do that you still need other tools for?
  A: isolcpus removes cores from the CFS scheduler's pool so no process lands there
     unless explicitly pinned via taskset/sched_setaffinity — it's the first step in
     isolation. It does not stop the timer tick (need nohz_full), RCU callbacks
     (rcu_nocbs), or hardware interrupts (IRQ affinity) from hitting the core.
- Q: What is nohz_full, why does HFT want it, and what's its requirement?
  A: It disables the periodic timer tick (normally 250-1000 Hz, each costing 1-5us of
     scheduler/RCU/timer jitter) on specified cores. HFT wants uninterrupted CPU for a
     sub-microsecond-deterministic thread. Requirement: only ONE runnable task on the
     core (two tasks bring the tick back) plus offloaded RCU (rcu_nocbs).
- Q: Why offload RCU callbacks (rcu_nocbs) from an isolated trading core?
  A: RCU callbacks are deferred kernel work (from networking, VFS, scheduler) that
     normally run in softirq context on the CPU that registered them. On an isolated
     core they'd inject jitter into the trading loop; rcu_nocbs runs them on dedicated
     rcuo threads pinned to housekeeping cores instead.

## Day 63 — NUMA in Practice
- Q: What is the latency penalty for a remote NUMA access and where does it come from?
  A: ~50-90ns extra (1.5-2x local): local is L3-miss -> local memory controller ->
     DRAM (~80-100ns), remote must traverse the QPI/UPI interconnect to the other
     socket's controller and back (~130-190ns). Remote access also contends for shared
     interconnect bandwidth, amplifying the penalty under load.
- Q: Explain first-touch placement and the classic bug it causes.
  A: malloc/mmap only reserve virtual address space; the physical page is placed on
     the NUMA node of the CPU that FIRST reads/writes it. Bug: one thread on Node 0
     initializes a big buffer, so all pages land on Node 0 — a worker thread on Node 1
     then pays the remote penalty on every access. Fix: each thread initializes its own
     portion, or bind explicitly with mbind/set_mempolicy.
- Q: How do you guarantee a thread's data is local to its node, in one command?
  A: numactl --cpunodebind=N --membind=N pins both the CPUs and memory allocation to
     node N, guaranteeing co-location — the single most important NUMA optimization.
     Finer control: per-thread affinity plus set_mempolicy(MPOL_BIND), or per-region
     mbind() for critical structures like order books.
- Q: Why disable kernel numa_balancing in an HFT box?
  A: Automatic NUMA balancing periodically migrates pages between nodes to chase
     locality, but the migration itself adds unpredictable latency spikes. HFT already
     places memory deliberately, so the kernel's guessing only adds jitter — echo 0 >
     /proc/sys/kernel/numa_balancing.

## Day 64 — Huge Pages in Practice
- Q: Give both reasons huge pages help latency, not just "fewer page faults."
  A: TLB coverage: with 1536 L2 STLB entries, 4KB pages cover only 6MB, so any working
     set beyond that thrashes the TLB — 2MB pages cover 3GB (512x). And walk depth: a
     4KB TLB miss walks 4 levels (~20ns), 2MB walks 3 (~15ns), 1GB walks 2 (~10ns), so
     even a miss resolves faster.
- Q: Why do HFT firms use explicit HugeTLB pages and disable Transparent Huge Pages?
  A: THP's khugepaged daemon compacts memory in the background to form 2MB regions,
     holding mmap_sem and stalling threads 10-100ms at unpredictable times, and can
     demote pages back to 4KB under pressure. Explicit HugeTLB pages are pre-allocated
     and never compacted — same TLB benefit, zero background kernel activity.
- Q: When are huge pages the wrong choice?
  A: For small or short-lived allocations — internal fragmentation. A 2MB page for a
     100KB allocation wastes 1.9MB; a 1GB page for 10MB wastes ~1014MB. Reserve them
     only for large, long-lived structures: order books, pre-allocated buffers, ring
     buffers, shared memory.
- Q: What's the full production recipe for huge pages in HFT?
  A: Disable THP entirely, reserve explicit huge pages at boot (fragmentation can make
     late reservation fail), map critical allocations with mmap+MAP_HUGETLB or
     hugetlbfs, mlock() them so they never swap, and pre-fault all pages during
     initialization so no fault hits the hot path.

## Day 65 — Kernel Bypass in Practice
- Q: Break down the ~5-15us the kernel network stack adds to a received packet.
  A: NIC DMA + sk_buff alloc (~0.5us), hardware IRQ (~0.5-1us), softIRQ/NAPI scheduling
     (~1-2us), IP-layer processing (~0.5-1us), TCP/UDP demux and state (~0.5-2us),
     socket enqueue with locking (~0.3us), then recv() syscall + copy_to_user + context
     switch (~1-3us). Bypass removes essentially all of it, landing at ~0.5-2us.
- Q: In the bypass architecture, how does a packet reach the app with zero syscalls?
  A: The NIC DMAs directly into userspace-visible, hugepage-backed memory (UMEM /
     mbufs, IOMMU-mapped), and a userspace poll-mode driver continuously polls the
     descriptor ring — no interrupt, no syscall, no context switch, no copy. Latency is
     deterministic and load-independent because there's no interrupt-coalescing variance.
- Q: What four setup steps does a DPDK deployment require?
  A: (1) Bind the NIC from its kernel driver to a DPDK-compatible driver (vfio-pci/uio),
     (2) reserve hugepages, (3) pin polling threads to isolated cores (isolcpus on the
     kernel cmdline), (4) link the app against the DPDK libraries (librte_eal,
     librte_ethdev, etc.).
- Q: How does AF_XDP bypass the stack while still cooperating with the kernel?
  A: An eBPF/XDP program runs at the NIC driver level and XDP_REDIRECTs matching packets
     into a shared UMEM region for the AF_XDP socket, XDP_PASSing the rest to the normal
     stack. It bypasses most of the kernel path via the existing driver — no dedicated
     poll core required — so you keep kernel tooling for non-bypassed traffic.

## Day 66 — Lock-Free Patterns
- Q: Locks aren't slow uncontended — so why are they banned from the HFT hot path?
  A: They introduce unbounded, unpredictable latency: priority inversion (a low-prio
     lock holder blocks the trading thread), lock convoying (waiters queue behind the
     slowest holder), unbounded blocking (a preempted holder stalls waiters for a whole
     timeslice ~1-10ms), and cache-line bouncing (each lock/unlock ping-pongs the line
     between cores, ~50-100ns).
- Q: Why does an SPSC ring buffer need no locks and no CAS — what's the key invariant?
  A: Each index is owned by exactly one thread: the producer only writes tail and reads
     head; the consumer only writes head and reads tail. No shared mutable state means
     no atomicity conflict. It uses a power-of-2 size so wrap-around is index & (size-1)
     — a single AND, not a modulo/division.
- Q: What memory ordering does the SPSC producer/consumer need, and why?
  A: The producer does a store-release when incrementing tail, guaranteeing the data
     write is visible before the tail bump. The consumer does a load-acquire on tail,
     so it sees all writes that happened before the release. Without this the consumer
     could read the new tail but stale buffer data — silent corruption. On x86 (TSO)
     release is nearly free; on ARM you need explicit barriers.
- Q: What is the ABA problem in CAS algorithms and one way to fix it?
  A: A thread reads value A, is preempted; another thread changes A->B->A (recycling A);
     the first thread's CAS(A,C) still succeeds even though the structure changed,
     corrupting lock-free stacks/queues. Fixes: tagged/versioned pointers (128-bit CAS
     via CMPXCHG16B), hazard pointers, or epoch-based reclamation.

## Day 67 — Real-Time Linux
- Q: "Real-time" doesn't mean fast — what does it mean, and which flavor is HFT?
  A: It means predictable: bounded worst-case latency, every operation completing within
     a known bound. HFT is firm real-time — a missed deadline makes the result worthless
     (a late trade signal) but the system survives, versus hard real-time (catastrophic)
     or soft (degraded quality). HFT optimizes the worst case, not the average.
- Q: What does the PREEMPT_RT patch actually change to bound worst-case latency?
  A: Spinlocks become rt_mutexes that can sleep and be preempted; interrupt handlers run
     as schedulable, prioritizable kernel threads instead of hard IRQ context; and
     priority inheritance is built into the locking primitives. Worst-case latency drops
     from 1-10ms to ~10-50us, at ~5-10% throughput cost.
- Q: Explain priority inversion and how priority inheritance bounds it.
  A: High-prio task H blocks on a lock held by low-prio L; meanwhile medium-prio M
     preempts L, so H effectively waits on M despite outranking it — unbounded, since M
     can run arbitrarily long (the Mars Pathfinder bug). Priority inheritance temporarily
     boosts L to H's priority while H waits, so M can't preempt L; L finishes fast and H
     runs. The wait is now bounded by L's critical section.
- Q: Why SCHED_FIFO for a trading thread, and how does cyclictest validate the setup?
  A: SCHED_FIFO is fixed-priority with no timeslice — a runnable high-prio thread runs
     until it blocks/yields or a higher-prio RT task arrives, so it's never preempted by
     normal tasks. cyclictest measures worst-case wakeup latency (set timer, sleep,
     measure actual vs expected) under load; the MAX matters, and a tuned PREEMPT_RT box
     should keep it under ~50us vs 1-10ms on stock.

## Day 68 — System Tuning Checklist
- Q: Why does HFT disable HyperThreading despite the throughput it offers?
  A: Two logical cores share one physical core's L1/L2 cache, execution units, reorder
     buffer, and TLB. A "noisy neighbor" on the sibling evicts your cache lines and
     competes for execution resources, causing unpredictable latency spikes. HT helps
     throughput but destroys latency determinism, and HFT cares about worst case.
- Q: What is the idle=poll tradeoff and why is it worth it for HFT?
  A: Normally an idle CPU enters a C-state to save power, but waking from a deep C-state
     costs 1-200us. idle=poll makes the CPU busy-wait when idle instead — 0ns wakeup at
     the cost of maximum power draw and heat. For HFT the power cost is trivial next to
     the latency guarantee, so it's on (with intel_idle.max_cstate=0).
- Q: Why set net.core.busy_poll and disable NIC coalescing/offloads together in the checklist?
  A: They attack the same enemy — batching and deferral in the packet path. busy_poll
     makes recv/epoll spin the driver directly (skip IRQ->softirq->scheduler);
     rx-usecs=0/rx-frames=1 removes coalescing delay; gro/gso/tso/lro off stops the
     kernel merging/splitting segments. Each keeps individual packets from waiting.
- Q: Name the key kernel boot parameters for an isolated trading core and what each does.
  A: isolcpus (remove cores from the scheduler), nohz_full (kill the timer tick),
     rcu_nocbs (offload RCU callbacks), intel_idle.max_cstate=0 / idle=poll (no deep
     sleep / 0ns wakeup), tsc=reliable (trust TSC, skip slow calibration),
     transparent_hugepage=never (avoid compaction stalls), nosoftlockup and skew_tick=1.
