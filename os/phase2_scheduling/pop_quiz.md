# Pop Quiz — Operating Systems, Phase 2: Scheduling

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a concept's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech cfs`

<!-- FORMAT: `## Concept — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Concept` + number. -->

## Scheduling Fundamentals — `day_09_scheduling_fundamentals.py`
1. What's the difference between the scheduler and the dispatcher, and what is dispatch latency?
2. Preemptive vs cooperative scheduling — the trade-offs, and which do modern OSes use?
3. How does time-quantum size affect performance — small vs large?
4. CPU-bound vs I/O-bound — how should the scheduler treat each, and why?
5. Define turnaround time, waiting time, and response time (the formulas).
6. Turnaround vs response time — which matters most for HFT, and why?
7. Why does OS preemption cause latency spikes in HFT? Put numbers on it.
8. What do HFT firms do to make scheduling deterministic?

## Classical Scheduling Algorithms — `day_10_classical_algorithms.py`
1. What is FCFS, and what is the convoy effect?
2. Why is SJF provably optimal, but impractical?
3. SJF vs SRTF — what's the difference?
4. Round Robin quantum sizing — what happens as q→∞ and as q→0, and what's the rule of thumb?
5. What is the starvation problem in priority scheduling, and how does aging fix it?
6. How does MLFQ approximate SJF without knowing burst times in advance?
7. State the key MLFQ rules — where new jobs enter, when they're demoted, and the priority boost.
8. Know the metrics cold: which algorithm minimizes average waiting time, and give the three metric formulas.

## Linux CFS — `day_11_linux_cfs.py`
1. How does CFS decide which task runs next?
2. What is vruntime, and how is it calculated?
3. Why does a higher-weight (lower nice) task get more CPU under CFS?
4. Why does CFS use a red-black tree instead of a heap or a sorted list?
5. How do nice values map to CPU share (the ~1.25x rule; nice-0 weight)?
6. How does CFS compute a time slice (sched_latency, min_granularity)?
7. What vruntime does a new or waking task get, and why?
8. In HFT, why move from CFS to SCHED_FIFO?

## Real-Time Scheduling — `day_12_realtime_scheduling.py`
1. What does "real-time" actually mean, and what's the difference between hard and soft real-time?
2. Sketch the Linux scheduling-class hierarchy — which class preempts which?
3. SCHED_FIFO vs SCHED_RR — what's the difference?
4. Why do HFT hot paths use SCHED_FIFO at priority 99?
5. What are SCHED_DEADLINE's three parameters, and what is admission control?
6. What is RT throttling, why does it exist, and why do HFT firms disable it?
7. What happens if a SCHED_FIFO task never yields — with and without throttling?
8. What privilege do you need to set real-time scheduling policies?

## Context Switching — `day_13_context_switching.py`
1. What is a context switch, and when does one happen?
2. Direct vs indirect costs of a context switch — which dominates, and by how much?
3. Voluntary vs involuntary switches — the difference, and which workload produces which?
4. Why does a context switch flush the TLB, and how does PCID fix it?
5. Why are thread switches cheaper than process switches?
6. How do you minimize context switches for a latency-critical thread?
7. Which counter do you monitor to detect scheduling interference on a trading thread?
8. Why is cache pollution often more expensive than the switch itself? Put numbers on it.

## CPU Affinity & Isolation — `day_14_cpu_affinity.py`
1. Soft vs hard CPU affinity — what's the difference?
2. `taskset` vs `isolcpus` — how do they differ, and why use both?
3. What does `nohz_full` do, and why is it paired with `isolcpus`?
4. What does `rcu_nocbs` do?
5. Why does pinning a thread to a core reduce latency and jitter?
6. What happens if you pin a process to a core on a different NUMA node than its memory?
7. Why should you never co-schedule two latency-critical threads on hyperthread siblings?
8. Describe the standard HFT "dedicated core" pattern.

## Multiprocessor Scheduling — `day_15_multiprocessor_scheduling.py`
1. Why does Linux use per-CPU run queues instead of one global queue?
2. Push vs pull migration — what's the difference?
3. What is a scheduling domain (SMT/MC/NUMA), and why balance at the cheapest level first?
4. How does migration affect cache performance across the three domain levels? Give numbers.
5. What is `sched_migration_cost_ns`, and what does it protect?
6. What is work stealing, and why steal from the TOP of the victim's deque?
7. Why do HFT systems disable load balancing on critical cores?
8. How does NUMA topology affect scheduling decisions in HFT?

## Low-Latency Scheduling — `day_16_low_latency_scheduling.py`
1. Busy polling vs blocking I/O — the latency difference, and the cost?
2. What is CONFIG_NO_HZ_FULL, and why is it critical for HFT?
3. CONFIG_NO_HZ_IDLE vs CONFIG_NO_HZ_FULL — the difference?
4. Why do periodic timer ticks hurt — is it the average or the variance that matters?
5. What is `rcu_nocbs`, and why is it needed even with `nohz_full`?
6. Walk through the full kernel isolation stack for a trading core.
7. What does kernel bypass (DPDK / ef_vi) add beyond busy polling?
8. How do you verify a core is truly isolated from OS interference?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Scheduling Fundamentals
1. The scheduler is the POLICY that decides which ready process runs next; the dispatcher is the MECHANISM that performs the context switch — saving the current process's state, loading the next's, switching to user mode, and jumping to the right location. Dispatch latency is the time the dispatcher takes to stop one process and start another — pure overhead, typically 1–10us, spiking with cache/TLB pollution or large register state (AVX-512 is ~2KB).
2. Cooperative: a process keeps the CPU until it voluntarily yields, blocks, or exits — no involuntary context switches and a simpler kernel, but a misbehaving process can starve everyone (no guaranteed responsiveness). Preemptive: the OS forcibly removes a running process via a timer interrupt — guarantees fairness/responsiveness and prevents monopolization, at the cost of involuntary context switches that pollute caches/TLB/branch predictors. All modern general-purpose OSes are preemptive; cooperative survives in user-space runtimes (asyncio, Go yield points) and some RTOS.
3. Small quantum: better responsiveness and fairness (each task gets the CPU more often) but more context switches → more cache/TLB pollution and dispatch overhead, lower throughput for CPU-bound work. Large quantum: fewer switches → higher throughput and less overhead, but worse interactive responsiveness (stutter); in the limit it degrades to FCFS. The quantum should be large vs the ~1–10us context-switch cost but small enough that users don't notice — 1–10ms is the modern sweet spot.
4. I/O-bound tasks should get HIGHER priority — they release the CPU quickly and keep I/O devices busy, so penalizing them underutilizes devices. CPU-bound tasks should get LOWER priority but LONGER quanta (fewer switches). Linux CFS does this implicitly: sleeping I/O-bound tasks accumulate less vruntime, so they're prioritized when they wake.
5. Turnaround = completion − arrival (includes waiting + execution + I/O). Waiting = turnaround − burst (time spent in the ready queue). Response = first_run − arrival (time to the FIRST CPU burst). 
6. Response time (and its VARIANCE / jitter). Interactive systems and HFT care how quickly the system REACTS, not just when it finishes — a process can have great response time but poor turnaround if it has many I/O waits afterward. HFT trades some fairness to minimize response-time jitter.
7. A hot-path thread gets preempted mid-computation; the context switch itself costs 1–10us, but the real damage is the evicted cache/TLB state — the switch pollutes L1/L2/L3 and flushes TLB entries, and rebuilding a cold cache costs 10–100+us. So a single preemption can turn a 2–5us hot path into a 50–200us cold path.
8. CPU isolation (isolcpus/cpusets — dedicate cores so the scheduler never puts other work there), real-time policy (SCHED_FIFO — run until you block, no preemption by normal tasks), tickless kernel (nohz_full — zero involuntary timer interrupts on isolated cores), IRQ affinity (steer interrupts away), and busy-polling (never block on I/O). The goal is deterministic scheduling: the trading thread runs uninterrupted until it explicitly yields.

## Classical Scheduling Algorithms
1. FCFS is a plain FIFO queue — processes run in arrival order, no preemption, once started they run to completion. The convoy effect is when a long CPU-bound process arrives first and every short process queues behind it (like cars behind a slow truck), inflating average waiting time dramatically. Unusable for mixed HFT workloads where a batch job could block a latency-critical handler.
2. SJF minimizes average waiting time — provable by an exchange argument (swapping a shorter job ahead of a longer one never increases total waiting). It's impractical because future CPU-burst durations are unknown; you can only estimate them via exponential averaging (`tau_(n+1) = alpha*t_n + (1-alpha)*tau_n`) or ML, which adds error and overhead. (HFT is a rare case where burst times CAN be predictable — fixed-size message parsing.)
3. SJF (non-preemptive) picks the shortest-burst ready job and runs it to completion. SRTF (Shortest Remaining Time First, the preemptive version) re-evaluates whenever a new job arrives: if the arrival's burst is shorter than the current job's REMAINING time, it preempts. SRTF helps when short jobs arrive mid-execution.
4. q→∞: no preemption ever occurs → degrades to FCFS. q→0: "processor sharing" — perfect fairness but infinite context-switch overhead (each switch ~1–10us). Rule of thumb: pick q so that ~80% of CPU bursts complete within one quantum. (Real Linux uses CFS's dynamic nice-weighted vruntime rather than a fixed quantum.)
5. Starvation: low-priority processes may never run if higher-priority ones keep arriving. Aging gradually raises the priority of waiting processes (e.g. boost by one every T ticks) so eventually even the lowest-priority job reaches the top and runs. In MLFQ the equivalent is the periodic priority boost; CFS avoids starvation structurally via the smallest-vruntime rule.
6. MLFQ uses observed behavior as a proxy for burst length. Short interactive jobs voluntarily yield (for I/O) before their quantum expires, so they stay in high-priority queues; long CPU-bound jobs consume their full quantum and get demoted. Over time processes self-sort by burst length — short at the top, long at the bottom — mimicking SJF's ordering with no prediction.
7. Rule 1: higher priority runs first. Rule 2: same priority → round-robin. Rule 3: NEW processes enter at the HIGHEST-priority queue. Rule 4: use your full quantum → demoted a level; yield before it expires (I/O) → stay at the same level. Rule 5 (priority boost): periodically move ALL processes back to the top queue — prevents starvation and handles phase changes (a CPU-bound job that turns interactive).
8. SJF/SRTF minimizes average waiting time (SRTF is optimal among preemptive). Turnaround = finish − arrival; waiting = turnaround − burst; response = first_run − arrival. Know which metric each algorithm optimizes — FCFS is fair-in-arrival-order only, RR is best for response/fairness, SJF/SRTF best for waiting, MLFQ best all-round.

## Linux CFS
1. CFS picks the task with the SMALLEST vruntime — the one that has received the least fair share of CPU so far. That's the leftmost node of a red-black tree keyed by vruntime, and it's cached in `cfs_rq->rb_leftmost` for O(1) access.
2. vruntime is normalized CPU consumption: `vruntime += delta_exec * (NICE_0_WEIGHT / weight)`, where delta_exec is actual wall-clock time run, NICE_0_WEIGHT = 1024, and weight comes from the task's nice value. It's tracked in nanoseconds.
3. Because higher-weight tasks accumulate vruntime MORE SLOWLY (weight is in the denominator), they stay on the left of the tree longer and get picked more often. Example: a nice-−10 task (weight ~9548) accrues vruntime ~9x slower than a nice-+10 task (weight 110), so it gets ~9x more CPU. CPU share ≈ weight / total_weight.
4. An RB-tree gives O(log n) for BOTH insert and delete — a heap is O(log n) only to remove the min, O(n) for an arbitrary element, and CFS must remove a task from an arbitrary position when it blocks. The leftmost pointer gives O(1) access to the minimum, and tree walks have good cache locality.
5. Each nice level changes weight by ~1.25x (1.2599), so a ±1 nice change gives a consistent ~55:45 CPU ratio regardless of starting nice. Nice 0 = weight 1024; nice −20 = 88761 (~87x nice-0's share); nice +19 = 15 (nice −20 gets ~5900x more than nice +19). CPU share = weight / total runnable weight.
6. CFS has no fixed slice: with nr_running ≤ sched_latency/min_granularity (≈8), the period is sched_latency (6ms); above that, period = nr_running × min_granularity (0.75ms). Each task's slice = period × (weight / total_weight), clamped to a min_granularity (~0.75ms) floor to bound switch overhead.
7. A new or waking task gets vruntime = the runqueue's min_vruntime (place_entity may set it to max(vruntime, min_vruntime − sched_latency/2)). Starting at 0 would let it monopolize the CPU (unfairly small vruntime) and starve existing tasks; starting at min_vruntime means it neither starves others nor has to "catch up" from behind.
8. CFS gives fairness, not determinism. Under load its scheduling latency grows as it cycles through all runnable tasks within the period, and nice-−20 only helps WITHIN CFS. SCHED_FIFO is fixed-priority preemptive — a SCHED_FIFO task always preempts any CFS task and runs until it blocks. Combined with CPU isolation (isolcpus + taskset + chrt), that eliminates scheduling jitter.

## Real-Time Scheduling
1. Real-time is about DETERMINISM, not raw speed — a bounded worst-case latency every single time beats a low average with occasional spikes. Hard real-time: missing a deadline is a system failure (flight control, airbags). Soft real-time: missing degrades quality but is tolerable (video, VoIP, HFT). HFT is technically soft but treated like hard because every microsecond of tail latency is lost alpha.
2. From highest to lowest: SCHED_DEADLINE (EDF, admission-controlled) → SCHED_FIFO/SCHED_RR (fixed-priority RT, priorities 1–99) → SCHED_OTHER (CFS, nice −20..+19) / SCHED_BATCH → SCHED_IDLE. A task in a higher class ALWAYS preempts one in a lower class; within FIFO/RR the higher numeric priority wins.
3. Both are fixed-priority RT. SCHED_FIFO has NO time slicing — a task runs until it yields, blocks, or is preempted by a higher-priority RT task; same-priority tasks run one at a time in arrival order. SCHED_RR adds a time quantum for round-robin among tasks at the SAME priority. Tasks at different priorities behave identically under both.
4. On an isolated core at priority 99, nothing preempts the hot-path thread except hardware interrupts (which are steered away via IRQ affinity). No time slicing, no CFS interference, pure run-to-completion — near-zero scheduling jitter for deterministic sub-microsecond order execution.
5. runtime (worst-case execution time per period), deadline (relative deadline — must finish within this after activation), and period (activation interval); the constraint is runtime ≤ deadline ≤ period. The kernel runs the task with the nearest absolute deadline (EDF, optimal for uniprocessor periodic sets). Admission control REJECTS `sched_setattr()` if adding the task would push Σ(runtime/period) > 1.0 (CPU capacity).
6. RT throttling caps all RT tasks to at most 95% of each CPU per period by default (`sched_rt_runtime_us`=950000 of `sched_rt_period_us`=1000000), reserving 5% for CFS. It exists so a runaway RT task can't starve the whole system — including the SSH shell you'd use to kill it. HFT firms disable it (`echo -1 > /proc/sys/kernel/sched_rt_runtime_us`) on dedicated servers because that 5% gap causes a ~50ms latency stall every second.
7. Without throttling it monopolizes its CPU indefinitely — no CFS task (including your shell) will ever run on that core. With default throttling it's forcibly descheduled for ~50ms every second to let CFS run, which is a catastrophic 50ms latency spike for HFT. This is why isolcpus + dedicated cores are essential — CFS tasks run on OTHER cores.
8. CAP_SYS_NICE (or root). In production you grant the capability rather than running the process as root.

## Context Switching
1. A context switch saves the current process's full CPU state (registers, PC, stack pointer, CR3) into its PCB and loads the next process's saved state. It happens on: timer interrupt (time slice expired), a blocking syscall (read/recv/sleep), an explicit `sched_yield()`, preemption by a higher-priority process, or process termination.
2. Indirect costs dominate, typically by 10–100x. Direct (~1–3us): saving/restoring registers, flushing the TLB and pipeline, running the scheduler. Indirect (~10–100us): cache pollution — after the switch L1/L2/L3 hold the previous process's data, so the new process misses on every access until its working set reloads, and flushed TLB entries force page-table walks (~100ns each) on every memory access until it warms up; branch-predictor state is also lost.
3. Voluntary: the process itself gives up the CPU — a blocking syscall (read/recv/sleep/futex_wait), sched_yield, or waiting on a mutex/condvar. Involuntary: the kernel forces it — timer interrupt (slice expired), a higher-priority task became runnable, or a cgroup CPU-quota was exceeded. I/O-bound workloads produce mostly voluntary switches; CPU-bound workloads produce mostly involuntary (timer preemption).
4. Each process has its own page tables, and the TLB caches virtual→physical translations; without a flush, the new process would get the old process's stale mappings (wrong physical addresses). PCID (Process Context Identifiers) tags each TLB entry with a 12-bit process ID stored in CR3[11:0], so a switch just changes the active PCID — no flush — and entries from a previous process may still be cached when you switch back. Intel since Westmere, Linux since 4.14.
5. Threads in the same process share the address space and page tables, so a thread switch needs no CR3 reload and (without PCID) no TLB flush — only register save/restore. A process switch loads a new CR3 and flushes the TLB (absent PCID), plus loses the shared-cache benefit.
6. Pin the thread to an isolated core (isolcpus + taskset/sched_setaffinity), set SCHED_FIFO so normal tasks never preempt it, use nohz_full to remove timer-tick interrupts, and avoid ALL blocking calls — busy-poll for I/O, pre-allocate memory, minimize syscalls. The thread should never voluntarily or involuntarily yield.
7. `nonvoluntary_ctxt_switches` in `/proc/[pid]/status` (or `ru_nivcsw` from `getrusage()`). On a properly isolated trading thread it should be zero in steady state; any growth means something is preempting it — investigate immediately.
8. The register save/restore is ~1us, but afterward the caches hold the previous process's data, so the new process's working set must reload from memory: an L3 miss is ~50ns and a 1MB working set is thousands of cache lines, plus TLB refills (~100ns per page-table walk). That cold-cache penalty totals ~10–100us — dwarfing the ~1us direct cost.

## CPU Affinity & Isolation
1. Soft affinity (default): the scheduler PREFERS to keep a task on its last core (for cache warmth) but MAY migrate it for load balancing or if another core is idle. Hard affinity (explicit, via sched_setaffinity/taskset/cpuset): the task CANNOT run outside its mask — the scheduler never places it elsewhere, even if the allowed cores are overloaded. HFT uses hard affinity for deterministic placement.
2. `taskset` sets one process's affinity — "this process may only run on these cores" — but OTHER processes can still be scheduled on those same cores. `isolcpus` is a boot parameter that removes cores from the scheduler entirely — NO process runs there unless explicitly pinned. taskset is per-process; isolcpus is system-wide. Use both: isolcpus to clear the cores, then taskset/sched_setaffinity to pin your trading thread, so it's the ONLY thing on that core.
3. `nohz_full` enables adaptive-ticks: it suppresses the periodic timer interrupt on a core when only ONE task is runnable (nothing to preempt or balance). The normal tick (250–1000 Hz, every 1–4ms) would interrupt your thread, pollute caches, and add 1–5us jitter per tick. It's paired with isolcpus because the single-runnable-task condition only holds reliably once the core has been cleared of other work.
4. RCU (Read-Copy-Update) callbacks free old data after a grace period and normally run in softirq on whatever CPU freed the data — causing 1–10us spikes. `rcu_nocbs=N-M` offloads those callbacks to dedicated kernel threads (rcuog/N) on housekeeping cores, so isolated cores run zero RCU callbacks.
5. L1/L2 caches are per-core, so keeping a thread on one core keeps its working set (order book, symbol table, ring buffer) warm — no migration means no cold-cache stalls (a migration costs 10–100+us to rebuild caches). Pinning also removes scheduling/migration jitter, giving predictable, repeatable latency.
6. Every memory access must traverse the inter-socket interconnect (QPI/UPI), adding roughly a 50–100% latency penalty — e.g. local DRAM ~80ns vs remote ~130ns — which can turn a 1–2us operation into 2–3us. Fix: pin CPU AND memory to the same NUMA node (`numactl --cpunodebind=0 --membind=0`), and verify with `numastat -p <pid>`.
7. Hyperthread siblings share the same physical core's execution resources — ALUs, L1/L2 cache, branch predictors. Running two latency-critical threads on siblings makes them contend for those resources, causing unpredictable stalls. Know your topology (thread_siblings_list) and never co-schedule hot-path threads on siblings.
8. One core, one thread, one job. The thread is pinned to a dedicated isolated core (isolcpus + sched_setaffinity), runs SCHED_FIFO (priority 90+), on a tickless core (nohz_full) with RCU offloaded (rcu_nocbs), memory bound to the same NUMA node, IRQs steered away, and busy-polls for data so it never sleeps/blocks/yields. Result: deterministic sub-microsecond latency with <1us jitter at p99.99.

## Multiprocessor Scheduling
1. A single global queue needs one lock that every CPU contends on for every scheduling decision — a severe bottleneck at 4+ CPUs (CPUs spend more time spinning than working). Per-CPU queues let each CPU take its own lock independently (no contention in the common case) and give natural cache affinity (tasks stay on their CPU by default). The trade-off is that queues can become imbalanced, requiring periodic load balancing.
2. Pull migration (idle balancing): when a CPU goes idle it actively searches for the busiest CPU and steals a task — reactive and lightweight, runs only when a CPU has nothing to do. Push migration (periodic balancing): a kernel timer/softirq fires periodically, detects imbalance, and pushes tasks from overloaded to underloaded queues — ensures balance even when no CPU is fully idle. Pull is more common.
3. A scheduling domain is a hierarchical grouping of CPUs by hardware topology: SMT (hyperthreads on one core, share L1/L2 — balance ~1ms), MC (cores on one socket sharing L3 — balance ~4ms), NUMA (across sockets, no shared cache — balance ~16ms). The scheduler balances at the CHEAPEST (lowest) level first because migration cost rises at each level — an idle hyperthread first steals from its sibling (nearly free) before reaching across sockets.
4. Same-core (SMT sibling): L1/L2/L3 all warm → cost ~0. Same-socket (different core): L1/L2 go cold but L3 stays warm → ~5–20us. Cross-socket (NUMA): all cache levels cold AND subsequent memory accesses become remote (~2–3x latency) → ~20–50us+. Any migration flushes per-core L1/L2; only cross-socket also loses L3.
5. `sched_migration_cost_ns` (default 500,000 = 0.5ms): if a task has run on its current CPU for less than this, it's considered "cache-hot" and won't be migrated during load balancing. It protects recently-scheduled tasks from losing warm caches — only cold tasks get moved.
6. Each CPU has its own deque; it pushes/pops from the BOTTOM (LIFO) for its own work, and when idle it picks a random other CPU and steals from the TOP (FIFO). Steal from the top because those are the OLDEST tasks — likely cache-cold already (cheaper to migrate) and, in divide-and-conquer parallelism, they represent the largest subtrees (most work per steal). Used in Cilk/TBB, Go, Java ForkJoinPool, Tokio, and Linux idle balancing.
7. Load balancing can migrate a latency-critical thread to another core at any time, destroying its warm cache and causing 5–50us of cold misses — unacceptable for a sub-microsecond tick-to-trade path. Even with an affinity mask, the balancer may still consider the task if the mask includes multiple CPUs. HFT uses isolcpus to remove cores from the balancing domain entirely, then pins one SCHED_FIFO thread per isolated core — zero migration, zero lock contention, permanently warm caches. The trade-off is dedicated cores that can't help other work.
8. NUMA means memory-access latency depends on which socket the memory is attached to — local DRAM ~80ns vs remote ~200ns (2–3x). HFT pins critical threads to cores on the same NUMA node as the NIC that receives market data, so packet data is in local memory. Cross-socket migration is doubly bad: you lose all cache AND the task's subsequent memory accesses become remote.

## Low-Latency Scheduling
1. Blocking I/O sleeps the thread and wakes it on data arrival — two context switches (~1–3us each) plus interrupt handling, ~3–10us total. Busy polling spins in a tight loop checking the NIC ring buffer, seeing new packets within ~100–500ns (10–100x faster) and never entering the kernel. The cost is burning an entire CPU core at 100% while waiting — cheap in HFT where dedicated cores are plentiful and microseconds determine P&L. With kernel bypass it drops to ~50–200ns.
2. CONFIG_NO_HZ_FULL (adaptive-ticks) stops the periodic timer tick on a core that has EXACTLY ONE runnable task — with only one task there's nothing to preempt, balance, or time-slice, so the tick is pure waste. Normally the tick fires 250–1000 times/sec, each interrupting userspace for 0.5–2us (timekeeping, scheduler accounting, RCU). Eliminating it removes that jitter source. At least one core must keep ticking for timekeeping.
3. NO_HZ_IDLE (the default) stops the tick only when a CPU is completely IDLE (no runnable tasks) — saves power on idle cores but still ticks at full rate whenever any task runs (helps laptops, not HFT). NO_HZ_FULL stops the tick when a CPU has exactly ONE runnable task — helps latency-critical apps avoid timer jitter, but needs more careful kernel support because accounting/timers/RCU must work without a periodic tick.
4. The VARIANCE, not the average. Most ticks cost ~500ns, but some trigger timer-expiry cascades costing 3–5us, and this unpredictability is what's poisonous — a single 3us spike landing during a hot path can mean a missed fill. nohz_full makes this distribution disappear on isolated cores.
5. `rcu_nocbs` offloads RCU callback processing to dedicated kernel threads on housekeeping cores. It's still needed with nohz_full because if the trading thread makes an occasional syscall that triggers an RCU free, the callback would otherwise run in softirq ON the trading core, causing 1–10us spikes. Even rare callbacks (~0.2% of iterations) create unacceptable tail latency.
6. Five kernel mechanisms combined: (1) isolcpus removes the core from scheduler load-balancing, (2) nohz_full stops the timer tick, (3) rcu_nocbs offloads RCU callbacks, (4) irqaffinity steers all IRQs to housekeeping cores, (5) nmi_watchdog=0 + nosoftlockup remove periodic NMI/timer checks. Userspace adds SCHED_FIFO priority, CPU pinning (taskset/chrt), mlockall() + stack pre-faulting (no page faults), and CPU governor=performance. Result: the thread owns the core with zero OS interference.
7. Kernel bypass (DPDK, ef_vi, OpenOnload) has the NIC DMA packets directly into userspace memory, and the thread polls a lock-free ring buffer with ZERO kernel transitions — no syscall, no interrupt, no context switch — pushing latency to ~50–200ns (vs the syscall floor even a busy-polling kernel path pays).
8. (1) Check `/proc/cmdline` for isolcpus/nohz_full/rcu_nocbs. (2) Read `/proc/interrupts` before/after a test to confirm zero IRQs on isolated cores. (3) Trace scheduler events with ftrace or perf — there should be no context switches. (4) Run `cyclictest` — a properly isolated core shows <1us max jitter vs 10–100us without isolation. (5) Check `/sys/devices/system/cpu/nohz_full` for tickless confirmation.
