# Recall — Phase 2: CPU Scheduling

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track os/phase2_scheduling`.

## Day 09 — Scheduling Fundamentals
- Q: What's the division of labor between the scheduler and the dispatcher, and where does the overhead sit?
  A: The SCHEDULER is policy — it DECIDES which ready task runs next. The
     DISPATCHER is mechanism — it PERFORMS the context switch (save/load state,
     switch to user mode). Dispatch latency (~1-10us) is pure overhead.
- Q: Why does preemptive scheduling win for general-purpose OSes but worry HFT engineers?
  A: A timer interrupt can forcibly evict a running task, preventing any task
     from monopolizing the CPU (fairness, responsiveness, no starvation). But
     those involuntary switches pollute caches, TLBs, and branch predictors.
- Q: The time quantum is a tradeoff — what breaks at each extreme?
  A: Too small = responsive and fair but excessive context switches thrash
     caches and waste dispatch cost. Too large = high throughput but sluggish
     interactive feel. Sweet spot ~1-10ms, large vs the ~1-10us switch cost.
- Q: Why should I/O-bound tasks get higher priority than CPU-bound ones?
  A: I/O-bound tasks release the CPU quickly (they block soon after running), so
     prioritizing them keeps devices busy and latency low; CPU-bound tasks need
     longer slices but can tolerate lower priority.

## Day 10 — Classical Scheduling Algorithms
- Q: What is the convoy effect in FCFS and why is it disqualifying for HFT?
  A: A long CPU-bound job that arrives first forces every short job behind it to
     wait, inflating average waiting time. A fat batch job could stall
     latency-critical market-data handlers — unacceptable.
- Q: SJF is provably optimal for average waiting time — so why can't we just use it?
  A: It requires knowing burst times in advance. We estimate via exponential
     averaging (tau_{n+1} = alpha*t_n + (1-alpha)*tau_n). HFT is a rare domain
     where bursts ARE predictable (fixed message sizes, deterministic parsing).
- Q: In Round Robin, what happens as the quantum goes to infinity vs to zero?
  A: q -> infinity degrades to FCFS (no preemption ever fires). q -> 0 approaches
     ideal processor-sharing fairness but with infinite context-switch overhead
     (each switch ~1-10us). Aim for ~80% of bursts finishing in one quantum.
- Q: Priority scheduling risks starvation — what's the fix, and why does HFT still use strict priorities?
  A: Aging: boost a waiting task's priority over time so it eventually runs. HFT
     deliberately keeps strict priorities (market data > risk > logging) and
     accepts starving background tasks, but must stay aware of the tradeoff.
- Q: How does MLFQ approximate SJF without predicting burst times?
  A: It uses OBSERVED behavior to classify tasks — a task that yields quickly is
     treated as short/interactive and kept high; a CPU-hog sinks to lower queues.
     Modern schedulers (CFS, Windows dispatcher) are its descendants.

## Day 11 — Linux CFS (Completely Fair Scheduler)
- Q: What single metric does CFS use to pick the next task, and why does higher priority mean slower accumulation?
  A: vruntime (virtual runtime); the smallest-vruntime task runs next.
     vruntime += delta_exec * (NICE_0_WEIGHT / weight), so higher-weight tasks
     accumulate vruntime MORE SLOWLY, stay leftmost longer, and get more CPU.
- Q: Why a red-black tree rather than a heap or priority array for the runqueue?
  A: O(log n) insert/delete, self-balancing (height <= 2*log2(n+1)), and the
     leftmost node (min vruntime = next to run) is cached in rb_leftmost for
     O(1) pick — better cache behavior than skip lists/heaps for this pattern.
- Q: CFS has no fixed time slice — how is a task's slice actually computed?
  A: slice = period * (weight_i / total_weight), where period = sched_latency
     (6ms) for <=8 tasks, else nr_running * min_granularity. The slice grows/shrinks
     with load and weight, clamped to min_granularity (0.75ms).
- Q: Why does a newly woken task get vruntime = min_vruntime instead of 0?
  A: Starting at 0 would let it monopolize the CPU (huge deficit to "catch up").
     Setting it to the current min_vruntime prevents it from starving existing
     tasks while also not disadvantaging the newcomer.
- Q: Given CFS is the default, why do production HFT systems abandon it?
  A: CFS optimizes fairness/throughput, not determinism — it will still migrate
     and preempt. HFT uses SCHED_FIFO + isolcpus + taskset/chrt to eliminate
     scheduling jitter and own the core outright.

## Day 12 — Real-Time Scheduling
- Q: Real-time means fast, right? Correct the misconception.
  A: No — it means DETERMINISM. A system that always responds within 10ms is
     "more real-time" than one that usually hits 1us but occasionally spikes to
     100ms. Bounded worst-case latency beats good average throughput.
- Q: Why is SCHED_FIFO at priority 99 the HFT hot-path standard over SCHED_RR?
  A: SCHED_FIFO has NO time slicing — the task runs until it yields, blocks, or
     a higher-priority RT task preempts it. On an isolated core nothing preempts
     it except hardware IRQs (which are steered away). SCHED_RR adds a quantum
     for equal-priority sharing, which you don't want with one task per core.
- Q: What is RT throttling, why does it exist, and why must HFT disable it?
  A: RT tasks are capped at 950ms per 1000ms (95%), reserving 5% for CFS so a
     buggy RT task can't lock you out of SSH. But on a dedicated trading box that
     cap stalls the hot path ~50ms every second — disable with
     echo -1 > /proc/sys/kernel/sched_rt_runtime_us.
- Q: Why is SCHED_DEADLINE (EDF) admission-controlled?
  A: EDF runs the nearest-deadline task and is optimal for periodic sets, but the
     kernel rejects sched_setattr() if adding a task's runtime/period would push
     total utilization past CPU capacity — overload would guarantee missed deadlines.

## Day 13 — Context Switching
- Q: List the eight steps of an x86-64 context switch and name the one that's uniquely expensive.
  A: Save GP regs -> save RIP/RSP -> update state -> call scheduler -> load new
     regs -> load CR3 -> flush TLB -> resume at new RIP. The CR3 load + TLB flush
     is the costly part — it throws away cached translations.
- Q: Why do the INDIRECT costs of a switch dwarf the direct costs by 10-100x?
  A: Direct cost (~1-3us) is register/TLB/pipeline/scheduler work. Indirect
     (~10-100us) is cache pollution: L1/L2/L3 now hold the OLD process's data, so
     the new process re-warms every cache level from slower memory.
- Q: Voluntary vs involuntary context switch — what triggers each?
  A: Voluntary: the task blocks itself (I/O, sleep, mutex, yield). Involuntary:
     the kernel evicts it (timer-tick preemption or a higher-priority task
     arriving). Monitor both counters in /proc/[pid]/status to spot interference.
- Q: Why is a thread-to-thread switch within one process cheaper than a process switch?
  A: Same address space means no CR3 reload and no TLB flush — translations stay
     valid and the shared cache footprint largely survives. PCID further reduces
     cost by tagging TLB entries so they aren't blindly flushed.

## Day 14 — CPU Affinity and Isolation
- Q: Soft vs hard affinity — what's the difference and which does HFT need?
  A: Soft (default): the scheduler PREFERS the last core for cache warmth but may
     migrate for load balancing. Hard (sched_setaffinity/taskset/cpuset): the
     task CANNOT run off its mask, ever. HFT uses hard affinity for deterministic,
     interference-free core assignment.
- Q: Beyond cache warmth, why does pinning matter, and why pin at thread creation?
  A: Pinning gives determinism (repeatable latency), isolation from co-runners,
     and NUMA locality. Pin at creation (pthread_setaffinity_np) so the thread
     never even briefly runs on the wrong core — a mid-computation migration
     causes a cold-cache spike (10-100+us) on the hot path.
- Q: How does the affinity bitmask encode allowed CPUs? Decode 0x05.
  A: Bit N set = CPU N allowed. 0x05 = binary 0101 = CPU 0 and CPU 2 allowed,
     all others forbidden.
- Q: Why should you avoid running two latency-critical threads on hyperthread siblings?
  A: SMT siblings share execution resources (ALUs, ports, L1/L2), so two hot
     threads contend and lose determinism. Always verify topology before pinning.

## Day 15 — Multiprocessor Scheduling
- Q: Why did Linux abandon a single global runqueue for per-CPU runqueues?
  A: A global queue needs one lock for every scheduling decision on every CPU —
     at 4+ CPUs it's a bottleneck, at 64 it's catastrophic. It also destroys
     cache affinity (tasks bounce cores). Per-CPU queues give independent locks,
     default cache affinity, and O(log n) on local task count.
- Q: Per-CPU queues can go imbalanced — how do pull and push migration fix it?
  A: PULL (idle balancing): an idle CPU scans for the busiest CPU and steals a
     task — the common trigger. PUSH (periodic balancing): a timer softirq
     detects imbalance and moves tasks from busiest to least-busy queue.
- Q: What does sched_migration_cost_ns protect against, and how?
  A: Needlessly migrating a "cache-hot" task. If a task ran for less than that
     threshold (default 0.5ms) it's considered hot and left in place, so load
     balancing doesn't throw away warm caches.
- Q: Why does Linux balance load hierarchically across scheduling domains?
  A: Migration cost rises with distance: SMT (~1ms interval, cheap — shared
     caches) < MC/same-socket (~4ms, preserves L3) < NUMA/cross-socket (~16ms,
     expensive — crosses interconnect). Balance cheaply within a domain first.

## Day 16 — Low Latency Scheduling
- Q: Why does HFT busy-poll instead of using blocking I/O, and what's the price?
  A: Blocking sleeps the thread, needing an IRQ + two context switches on wake
     (~3-10us). Busy-polling spins on the NIC ring buffer, detecting data in
     ~100-500ns with no kernel entry — at the cost of burning 100% of a core
     (cores are cheap, microseconds aren't).
- Q: Why does even NO_HZ_IDLE not help HFT, and what does NO_HZ_FULL do differently?
  A: NO_HZ_IDLE only stops the tick when a core is fully idle; with any runnable
     task it ticks at full rate. NO_HZ_FULL stops the tick when a core has EXACTLY
     ONE runnable task — nothing to preempt or balance, so the task runs
     uninterrupted (core 0 must keep ticking for timekeeping).
- Q: With timer ticks, why does the VARIANCE hurt more than the average cost?
  A: Most ticks cost ~500ns, but some trigger timer-expiry cascades costing 3-5us.
     A single unpredictable spike landing during a hot path is what's poisonous —
     the tail, not the mean, is what loses fills.
- Q: What is rcu_nocbs solving, and why do rare RCU callbacks still matter?
  A: RCU frees old data via deferred callbacks that run in softirq on whichever
     CPU freed it — if your trading core made a syscall triggering a free, the
     callback fires ON your core (1-10us jitter). rcu_nocbs offloads those
     callbacks to a housekeeping core. Even 0.2%-frequency callbacks blow the tail.
- Q: What's the full isolation stack that makes a core "own" a thread with zero OS interference?
  A: Boot: isolcpus + nohz_full + rcu_nocbs + irqaffinity + nmi_watchdog=0.
     Userspace: SCHED_FIFO + CPU pinning + mlockall + pre-fault. Always verify
     with /proc/interrupts, /proc/cmdline, and jitter tests.
