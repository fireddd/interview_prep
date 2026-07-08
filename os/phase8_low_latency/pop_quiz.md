# Pop Quiz — Operating Systems, Phase 8: Low Latency

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a concept's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech latency_anatomy`

<!-- FORMAT: `## Concept — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Concept` + number. -->

## Latency Anatomy — `day_61_latency_anatomy.py`
1. Why must you NEVER use `time.time()` (wall clock) for latency measurement — what can go wrong?
2. Wall clock vs monotonic clock — the difference, and which do you use?
3. What is the TSC, how is it read, and why is it the fastest time source?
4. Why is p99.9 more important than the average in a trading system?
5. Rule of thumb: how many samples do you need to measure p99.99 accurately, and why?
6. What is jitter, and name four sources of it (with rough magnitudes).
7. Why use logarithmic (HdrHistogram-style) buckets instead of linear ones?
8. What is coordinated omission, why does it make benchmarks lie, and how do you fix it?
9. Why does the clock's own read overhead matter, and what does it set?

## CPU Pinning & Isolation — `day_62_cpu_pinning_isolation.py`
1. What happens to a thread's cache/TLB/branch-predictor state on a core migration, and what does it cost?
2. What does `isolcpus` do, and what does it NOT do by itself?
3. `isolcpus` vs `cpuset` cgroups — the difference, and why use both?
4. What is `nohz_full` and why do HFT systems want it? What's its precondition?
5. What is `rcu_nocbs` for?
6. Walk the full stack of layers to fully isolate a core for one trading thread.
7. Why steer IRQs off the trading core, and how (which files / which daemon do you disable)?
8. Why can't macOS do real CPU pinning — what does it offer instead?
9. What scheduling policy/priority do you pair with pinning, and why?

## NUMA in Practice — `day_63_numa_practice.py`
1. What is NUMA, and what's the local-vs-remote access latency penalty (rough numbers)?
2. Explain the first-touch policy and the classic trap it creates.
3. How do you guarantee a thread's memory is local to its node (the coarse HFT best practice)?
4. What does the NUMA distance matrix encode — what do 10 and 21 mean?
5. Why should HFT disable `numa_balancing`?
6. What is the per-node data structure pattern, and how do you handle cross-node communication cheaply?
7. Which tools/counters verify that your memory placement matches intent?
8. Why does a cross-NUMA access hurt beyond just the latency number?

## Huge Pages — `day_64_huge_pages_practice.py`
1. What is a TLB miss, what does a page-table walk cost, and how many levels for a 4 KB page?
2. What is "TLB coverage," and how much do 1536 STLB entries cover with 4 KB vs 2 MB pages?
3. Besides coverage, how do huge pages help on an actual TLB miss?
4. THP vs explicit HugeTLB pages — the key difference?
5. Why do HFT firms DISABLE Transparent Huge Pages?
6. When are huge pages NOT worth it (the downside)?
7. What's the production recipe for huge pages in an HFT app (the steps)?
8. Why reserve huge pages at boot rather than at runtime?

## Kernel Bypass — `day_65_kernel_bypass_practice.py`
1. What's the total latency of the kernel network RX path, and name the main overhead sources?
2. What does kernel bypass fundamentally do to get to ~0.5–2 µs?
3. What is a poll-mode driver (PMD) and why does it reduce latency (and its cost)?
4. DPDK vs AF_XDP — the core architectural difference and when you pick each?
5. What is OpenOnload and its one big advantage over DPDK?
6. What is zero-copy here, and how many copies does the kernel path make?
7. What do you LOSE by bypassing the kernel network stack?
8. Why do HFT firms accept those losses?

## Lock-Free Patterns — `day_66_lockfree_patterns.py`
1. Why are locks bad for tail latency — name the failure modes (not "they're slow").
2. Describe an SPSC ring buffer: why no CAS needed, and why power-of-2 size?
3. What memory ordering does the SPSC producer/consumer need, and why?
4. Why is `malloc()` forbidden on the hot path, and what replaces it?
5. What is CAS, and what is the ABA problem?
6. Name the three main solutions to ABA.
7. What is a seqlock, how does the reader protocol work, and what's its ideal use case?
8. Lock-free vs wait-free — the difference?
9. Why does memory ordering matter more on ARM than x86?

## Real-Time Linux — `day_67_realtime_linux.py`
1. What does "real-time" actually mean — is it "fast"?
2. Firm vs hard vs soft real-time — where does HFT sit?
3. What does the PREEMPT_RT patch change (the three big transformations)?
4. Explain priority inversion and how priority inheritance fixes it (bonus: the famous example).
5. SCHED_FIFO vs SCHED_DEADLINE — the difference and which HFT prefers?
6. What is `cyclictest`, and which number matters — and why?
7. What is RT throttling (`sched_rt_runtime_us`) and what do HFT systems set it to?
8. Is an RT kernel sufficient on its own? What else is required?
9. What's the cost of running PREEMPT_RT?

## System Tuning Checklist — `day_68_tuning_checklist.py`
1. Name the tuning layers bottom-to-top and the philosophy tying them together.
2. What are "the big three" boot parameters and what does each remove?
3. Why disable HyperThreading for HFT despite the throughput hit?
4. What is `idle=poll`, its tradeoff, and why is it worth it?
5. Which NIC offloads do you turn off, and why (name one that adds the most jitter)?
6. What is the correct application startup sequence (order matters — first step?)?
7. What does `mlockall()` do and what catastrophe does it prevent?
8. `TCP_NODELAY` — what does it disable and why does it matter?
9. Why is `transparent_hugepage=never` set in BOTH boot params and sysfs?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Latency Anatomy
1. `time.time()` (CLOCK_REALTIME) is adjustable by NTP, manual changes, and leap seconds — it can jump forward OR backward. A backward jump yields a NEGATIVE duration; a forward NTP step can make a 1 µs op look like 500 ms. Latency deltas must come from a monotonic source.
2. Wall clock tracks "real-world" time and is NTP-adjustable (can jump). Monotonic (`time.monotonic`/CLOCK_MONOTONIC) only moves forward at a steady rate and cannot be adjusted. Use monotonic (`perf_counter_ns`) for latency.
3. TSC = a per-core 64-bit register counting CPU/reference cycles, read via RDTSC/RDTSCP. Fastest source (~20–25 cycles ≈ 7–8 ns); on modern CPUs "invariant TSC" ticks at a constant rate regardless of frequency scaling. HFT reads it directly via inline asm.
4. The average hides outliers. A system with 1 µs average can have a 1–10 ms p99.9 from GC pauses, page faults, or context switches. Every message might carry the signal; if your order is late on the one that matters, you lose the trade. Percentiles show how OFTEN you're slow.
5. To measure p99.X you need at least ~10^(X+2) samples, so p99.99 needs ≥ 1,000,000 samples — otherwise the tail bucket has too few points to be statistically meaningful.
6. Jitter = variance in latency (consistent 5 µs beats oscillating 1–20 µs). Sources: OS scheduler / context switch (1–10 ms), IRQs (1–100 µs), page faults (1 µs–10 ms), cache/TLB misses (10–100 ns), GC (1–100 ms), power management / C-states (10–100 µs), NUMA remote access (~30–100 ns).
7. Linear buckets need millions of buckets to span 1 µs → 1 s and waste space on empty tail buckets. Logarithmic buckets (each range doubles) cover many orders of magnitude with a handful of buckets; HdrHistogram adds sub-buckets for configurable precision (~3 significant digits).
8. Coordinated omission: the benchmark waits for each response before sending the next, so during a stall it stops sending — a 100 ms stall shows up as ONE slow sample instead of the ~100 requests that WOULD have been delayed. Fix: fixed-rate sender that measures from the INTENDED send time, not actual. Real market data doesn't pause when you stall.
9. The clock read itself has overhead (~25–100 ns in Python, ~7–8 ns for RDTSC). That overhead is the measurement floor — you can't trust a measurement much shorter than ~10× the timer overhead.

## CPU Pinning & Isolation
1. A migration leaves the new core's L1 (32–64 KB) and L2 (256 KB–1 MB) completely cold, flushes the TLB (page walks needed), and resets branch-predictor state. Cost: ~10–100 µs of elevated latency — unacceptable when the whole trade decision is 1–10 µs.
2. `isolcpus=N` is a boot parameter that removes those cores from the CFS scheduler — no process runs there unless explicitly pinned. It does NOT stop kernel threads, timer ticks, RCU callbacks, or IRQs by itself; those need nohz_full/rcu_nocbs/IRQ affinity.
3. `isolcpus` is a static, boot-time HARD exclusion from CFS (requires reboot to change). `cpuset` is a cgroup controller for DYNAMIC CPU assignment at runtime, but alone it doesn't keep kernel threads off. Use both: isolcpus for kernel-level exclusion, cpuset for organizing trading processes. (v2 `cpuset.cpus.partition=root` is the modern dynamic alternative.)
4. `nohz_full` disables the periodic timer tick (250–1000 Hz, each ~1–5 µs of jitter) on isolated cores. Precondition: only ONE runnable task on the core (a second task makes ticks resume), plus RCU offloaded.
5. RCU callbacks normally run in softirq context on the CPU that registered them. `rcu_nocbs=N` offloads those callbacks to dedicated rcuo threads on the housekeeping cores, so isolated cores never run RCU callback work (jitter).
6. (1) `isolcpus` remove from CFS, (2) `nohz_full` stop ticks, (3) `rcu_nocbs` offload RCU, (4) IRQ affinity steer interrupts to housekeeping cores + disable irqbalance, (5) `sched_setaffinity`/taskset to pin the thread, (6) SCHED_FIFO high priority, (7) performance governor / disable C-states, (8) optional cpuset for management.
7. A single interrupt on a trading core forces a context switch (save regs, run ISR, restore) costing ~5–20 µs. Steer all IRQs to housekeeping cores via `/proc/irq/<N>/smp_affinity(_list)`, put the market-data NIC IRQ on its own dedicated core, and `systemctl stop/disable irqbalance` (it fights manual pinning).
8. macOS lacks `sched_setaffinity`, isolcpus, nohz_full, and IRQ affinity control. It has `thread_policy_set` with THREAD_AFFINITY_POLICY, but that's only a HINT, not a hard pin. Production HFT runs on Linux for this reason.
9. SCHED_FIFO with high priority (typically 80–95, below the watchdog at 99). It's fixed-priority with no timeslice, so the thread runs until it blocks/yields or a higher-priority RT task arrives — never preempted by normal tasks.

## NUMA in Practice
1. NUMA (Non-Uniform Memory Access): in multi-socket servers each socket has its own attached memory. Local access ~80–100 ns; remote (across QPI/UPI) ~130–190 ns — a 1.5–2× penalty, plus contended interconnect bandwidth.
2. First-touch: `malloc`/`mmap` reserves only virtual address space; the physical page lands on the NUMA node of the CPU that FIRST touches (reads/writes) it. Trap: if one thread initializes a whole buffer, all pages land on its node, and worker threads on other nodes pay the remote penalty forever.
3. `numactl --cpunodebind=N --membind=N` pins CPU and memory to the same node — guarantees co-location. (Finer control: per-thread `pthread_setaffinity_np` + `set_mempolicy(MPOL_BIND)`, or per-allocation `mbind()`.)
4. The distance matrix (`/sys/.../nodeN/distance`) gives RELATIVE access cost: 10 = local, 21 = direct cross-socket (~2.1× cost), 31 = indirect/two-hop. The ratio predicts the latency multiplier.
5. `numa_balancing` is the kernel automatically migrating pages between nodes; that migration adds unpredictable latency spikes (jitter). HFT disables it: `echo 0 > /proc/sys/kernel/numa_balancing`.
6. Replicate critical structures (order books, symbol tables) per node so each node reads its LOCAL copy. For cross-node communication, batch updates instead of per-update notifications, ideally via a lock-free SPSC ring in one node's memory so only the read pointer crosses the boundary.
7. `numactl --hardware`, `numastat -p <pid>`, `/proc/<pid>/numa_maps`, and `perf stat -e node-load-misses,node-store-misses`. Wrong placement is a SILENT killer — everything works, just ~2× slower.
8. Beyond the raw ~50–90 ns latency, remote accesses consume shared QPI/UPI bandwidth (~20–40 GB/s) and contend with the remote node's own traffic, so under load the penalty amplifies.

## Huge Pages
1. Every access needs a virtual→physical translation via the TLB. A miss triggers a page-table walk — 4 levels (PML4→PDPT→PD→PT) for a 4 KB page, ~4 memory loads ≈ ~20 ns (worse if the PTEs themselves miss cache).
2. TLB coverage = (TLB entries × page size) = the address range the TLB can map without a miss. With 1536 STLB entries: 4 KB → ~6 MB coverage; 2 MB → ~3 GB coverage (512× improvement). A 1 GB working set on 4 KB pages is ~99% misses; on 2 MB pages it's near-zero.
3. Larger pages eliminate page-table levels: 2 MB skips the PT level (3-level walk ≈ 15 ns), 1 GB skips PT and PD (2-level walk ≈ 10 ns). So even ON a miss, translation is faster.
4. THP (Transparent Huge Pages) is automatic — the kernel promotes 4 KB pages to 2 MB in the background via khugepaged. Explicit HugeTLB pages are manually reserved (`nr_hugepages`) and used via `MAP_HUGETLB`. Key difference: determinism — THP compacts in the background; HugeTLB is pre-allocated and never compacted.
5. khugepaged compaction holds `mmap_sem` and can stall a thread 10–100 ms while it moves pages; page-splitting (demotion) under memory pressure adds more jitter. These events are non-deterministic and unavoidable — one 10 ms stall during trading is catastrophic. Use explicit huge pages instead.
6. They're only worth it for LARGE, LONG-LIVED allocations. A 2 MB page for a 100 KB allocation wastes 1.9 MB (internal fragmentation); a 1 GB page for 10 MB wastes ~1014 MB. Use them for order books, ring buffers, pre-allocated pools.
7. (1) Disable THP entirely, (2) reserve explicit huge pages at boot, (3) `mmap` + `MAP_HUGETLB` (or hugetlbfs) for critical allocations, (4) `mlock()` the pages to prevent swap, (5) pre-fault all pages at startup.
8. Late (runtime) reservation may FAIL because physical memory has fragmented and the kernel can't find contiguous 2 MB/1 GB regions. Boot-time reservation guarantees the contiguous memory before fragmentation occurs.

## Kernel Bypass
1. The kernel RX path is ~5–15 µs. Sources: DMA to sk_buff, hardware IRQ (~0.5–1 µs), softIRQ/NAPI (~1–2 µs), IP layer (checksum/routing/netfilter), TCP/UDP demux, socket enqueue, and `recv()` syscall + copy_to_user (~1–3 µs, plus KPTI page-table switch and cache pollution).
2. It maps the NIC hardware directly into the application's address space so the app POLLS packets from DMA-mapped (hugepage) memory with zero syscalls, zero interrupts, and zero copies — dropping latency to ~0.5–2 µs with near-zero jitter.
3. A PMD continuously spins on the NIC's RX descriptor ring instead of waiting for interrupts. It removes interrupt overhead, context switches, interrupt-coalescing variance, and cache pollution — deterministic low latency. Cost: 100% CPU on the polling core even when idle (cheap vs the latency benefit).
4. DPDK binds the NIC ENTIRELY to userspace (kernel loses all access), uses a PMD, needs hugepages/IOMMU/driver unbinding; ~0.5–1 µs. AF_XDP uses eBPF (XDP_REDIRECT) to steer specific packets to userspace UMEM while the NIC stays under kernel control; ~1–3 µs. Pick DPDK for a dedicated market-data NIC needing the absolute minimum; AF_XDP when you need kernel coexistence / simpler ops.
5. OpenOnload (Solarflare) transparently intercepts standard socket calls via `LD_PRELOAD` and routes them through a userspace TCP/IP stack + ef_vi. Big advantage: ZERO application changes / no recompile, standard socket API, full TCP support (~2–5 µs). Downside: Solarflare NICs only.
6. Zero-copy = the NIC DMAs packets directly into memory the app reads in place (no copy). The kernel path copies at least twice: NIC→kernel sk_buff, then kernel→user via `copy_to_user` in `recv()`.
7. You lose iptables/nftables firewall, tcpdump/wireshark and ss/netstat visibility, the kernel TCP/IP stack (raw Ethernet — you implement or use a userspace stack), kernel security (seccomp, namespaces), easy debugging, and (DPDK) NIC multiplexing — one app owns the NIC. Plus a core burns 100% CPU.
8. The trading network is physically isolated (no internet exposure), market data uses UDP multicast (no TCP needed), and custom telemetry replaces standard observability — so the losses are acceptable for the latency win.

## Lock-Free Patterns
1. (a) Priority inversion — a low-prio holder blocks a high-prio thread; (b) lock convoying — waiters queue behind the slowest holder; (c) unbounded blocking — the holder gets preempted, stalling all waiters for a whole timeslice (~1–10 ms); (d) cache-line bouncing — a contended lock's cache line ping-pongs between cores (~50–100 ns/op via MESI invalidation).
2. SPSC ring: power-of-2 array with separate head (consumer-owned) and tail (producer-owned) counters. No CAS because each index is written by exactly ONE thread — the producer only writes tail/reads head, the consumer only writes head/reads tail; no shared mutable state. Power-of-2 lets `index = counter & (size-1)` replace an expensive modulo.
3. The producer does store-RELEASE on tail (all prior data writes are visible before the tail increment); the consumer does load-ACQUIRE on tail (sees everything the producer did before its release). Without this, the consumer could see the new tail but stale buffer data — silent corruption.
4. `malloc` has unbounded latency: internal arena locks (contention), possible `mmap`/`sbrk` syscalls (~1–10 µs), fragmentation → TLB misses, and page faults on first touch. Replace it with a pre-allocated fixed-size memory pool / free list — O(1) push/pop, no syscalls, deterministic.
5. CAS (compare-and-swap) atomically sets `*addr = desired` only if `*addr == expected`, returning success/failure — the universal lock-free primitive. ABA: thread 1 reads value A and is preempted; thread 2 changes A→B→A (recycling A); thread 1's CAS(A→C) succeeds even though the structure changed underneath it — corruption in stacks/queues.
6. (1) Tagged/versioned pointers — pack a monotonic counter with the pointer, CAS the pair (128-bit CMPXCHG16B); (2) hazard pointers — threads publish pointers in use, reclaimer skips them; (3) epoch-based reclamation — retired nodes freed only after all threads advance past the retirement epoch. (LL/SC on ARM is inherently immune.)
7. A seqlock is optimistic locking for read-heavy state. Writer: bump seq to odd, write data, bump to even. Reader loop: read seq (retry if odd = write in progress), read data, re-read seq — if it changed, retry; else the snapshot is consistent. Readers NEVER block the writer. Ideal for a single-writer shared value (fair value, config, market-data snapshot) read by many threads.
8. Lock-free guarantees SYSTEM-WIDE progress (at least one thread always makes progress), but an individual thread can starve under contention. Wait-free guarantees EVERY thread completes in a bounded number of steps — a stronger and much harder property.
9. x86 is TSO (strongly ordered): stores aren't reordered with stores, so release/acquire are nearly free. ARM is weakly ordered, so missing explicit barriers (DMB) causes real reordering and silent data corruption — you must specify acquire/release intent.

## Real-Time Linux
1. No — real-time means PREDICTABLE, not fast. It means bounded worst-case latency: every operation completes within a known time bound; a missed deadline is a failure. A 5 µs-avg/10 ms-max system is NOT real-time; a 10 µs-avg/50 µs-max one IS.
2. Hard = missing a deadline is catastrophic (flight control, pacemakers). Firm = a late result is worthless but the system survives. Soft = degraded quality (video/audio). HFT is FIRM real-time — a late trade signal is worse than none, but the system keeps running.
3. (1) spinlocks become rt_mutexes that can sleep and be preempted; (2) IRQ handlers run as schedulable, prioritizable kernel threads instead of hard-IRQ context; (3) full priority inheritance is built into the locking primitives. Worst-case drops from ~1–10 ms to ~10–50 µs.
4. Priority inversion: high-prio task H blocks on a lock held by low-prio L, while medium-prio M preempts L — so H effectively waits for M (unbounded). Priority inheritance temporarily boosts L to H's priority so M can't preempt it; L finishes its critical section fast and releases. Wait is now bounded by L's critical section only. Famous example: Mars Pathfinder (1997).
5. SCHED_FIFO = fixed static priority (1–99), no timeslice, runs until it blocks/yields/is preempted by higher prio — simple and predictable, HFT default. SCHED_DEADLINE = EDF with per-task runtime/period/deadline and admission control (stronger guarantees, always preempts FIFO) but more complex. HFT prefers SCHED_FIFO for simplicity when it owns the whole machine.
6. `cyclictest` measures wakeup latency: set a timer, sleep, measure actual − expected wakeup, histogram it. The number that matters is the MAX (worst case), not the average — one outlier that blows a market window = one missed fill. On tuned PREEMPT_RT, MAX should be < 50 µs; stock kernel can hit 1–10 ms.
7. RT throttling caps RT tasks at `sched_rt_runtime_us / sched_rt_period_us` (default 950000/1000000 = 95%), reserving 5% so an RT bug can't starve the system. HFT often sets `sched_rt_runtime_us = -1` (disable throttling) because they WANT the RT thread to monopolize the core.
8. No — necessary but not sufficient. You also need CPU isolation (isolcpus, nohz_full, rcu_nocbs), IRQ affinity, `mlockall()` (prevent page faults), performance governor (no frequency scaling), disabled deep C-states, and RT throttling disabled/tuned.
9. ~5–10% throughput loss — you trade throughput for determinism. HFT gladly makes the trade because one worst-case stall costs more than the throughput.

## System Tuning Checklist
1. Bottom-up: Hardware → BIOS/Firmware → Boot Parameters → Sysctl → NIC → Application. Philosophy: eliminate ALL sources of non-determinism; each layer removes a jitter source, and missing any one layer can undo the others.
2. `isolcpus` (remove cores from the scheduler), `nohz_full` (kill the ~1000 timer ticks/sec/core), `rcu_nocbs` (move RCU callbacks off trading cores). Together they remove scheduler interference, timer ticks, and RCU work.
3. HyperThreading shares one physical core's execution units, L1/L2 cache, TLB, and branch predictor between two logical cores. A "noisy neighbor" sibling evicts your cache lines and contends for ports, causing unpredictable spikes. HFT optimizes worst-case latency, not throughput, so the ~20–30% throughput loss is irrelevant.
4. `idle=poll` makes the CPU busy-spin when idle instead of entering a C-state. Tradeoff: zero wakeup latency vs. ~1–200 µs C-state wakeup, at the cost of full power draw 24/7 (~100–200 W/socket). Worth it — power (~$500/yr) is trivial vs. the latency edge (millions).
5. Disable TSO, GSO, GRO, LRO (segmentation/coalescing offloads) and set `rx-usecs 0`/`rx-frames 1` (no interrupt coalescing). The worst jitter offender is GRO — packet coalescing adds 10–50 µs of variable batching delay. Checksum offload is usually fine to keep (fixed-time HW op).
6. (1) `mlockall(MCL_CURRENT | MCL_FUTURE)` FIRST, (2) allocate memory pools (huge pages), (3) pre-fault all memory, (4) set CPU affinity to isolated core, (5) SCHED_FIFO priority 99, (6) TCP_NODELAY on sockets, (7) warm caches with dummy data, (8) begin trading. Order matters — mlockall first so all later allocations are locked.
7. `mlockall(MCL_CURRENT | MCL_FUTURE)` locks all current and future pages in RAM, preventing them from being swapped or reclaimed. It prevents a major page fault (~1–10 ms) on the hot path — catastrophic for HFT.
8. `TCP_NODELAY` disables Nagle's algorithm, which otherwise buffers small writes waiting to coalesce them. HFT order messages are small and must go out immediately, so Nagle's coalescing delay is unacceptable.
9. Belt-and-suspenders. THP can be re-enabled by a driver reload, system update, or a stray process; setting it in both the boot cmdline AND `/sys/kernel/mm/transparent_hugepage/enabled` ensures compaction stalls are never reintroduced.
