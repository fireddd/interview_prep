# Interview Questions — phase2_scheduling

_Operating Systems curriculum. Firm-attributed questions for this phase, extracted from `SCHEDULE.md`. Day numbers point to the content/exercise file that prepares you for each question._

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
- "Explain the difference between isolcpus, nohz_full, and rcu_nocbs. Why do you typically need all three together for a truly isolated core, and what happens if you only use isolcpus?" — Graviton (Day 14, 16)
- "You're running a SCHED_FIFO thread on an isolated core but still see occasional scheduling jitter. Walk through every possible source of interruption: timer ticks, RCU callbacks, kernel threads, workqueues. How do you eliminate each?" — Graviton (Day 12, 14, 16)
- "Compare CFS load balancing behavior with manual CPU affinity via taskset. Why does the scheduler's load balancer work against you in a latency-sensitive application, and how do you disable it selectively?" — Alphagrep (Day 11, 14-15)
- "Explain SCHED_DEADLINE and its CBS (Constant Bandwidth Server) algorithm. How does it differ from SCHED_FIFO for guaranteeing latency bounds in a trading system?" — Alphagrep (Day 12)
- "How would you use perf sched timehist to identify exactly when and why your trading thread was descheduled? Walk through interpreting the output." — Quadeye (Day 13, 16)
- "What is the cpuset cgroup controller? How does it differ from taskset for isolating a group of trading processes, and how would you set up a cpuset hierarchy for multiple strategies?" — NK Securities (Day 14)
- "How do cgroup cpu controllers (cpu.max in cgroups v2) interact with real-time scheduling policies? Can you use both SCHED_FIFO and cgroup CPU limits simultaneously?" — WorldQuant (Day 12, 14)
- "Explain the Linux process states (R, S, D, Z, T). What does it mean when a process is in uninterruptible sleep (D state) and how would you diagnose a system with many D-state processes?" — SIG (Day 9-10)
- "Derive the optimal time quantum for Round Robin scheduling. How does CFS dynamically adjust its scheduling period based on the number of runnable tasks, and what kernel data structure maintains the ordering?" — DE Shaw (Day 10-11)
- "How would you use cgroup CPU controllers to ensure your production monitoring agents don't steal CPU from critical applications? Compare cpu.weight vs cpu.max in cgroups v2." — Point72 (Day 14)
- "How does the I/O scheduler interact with process scheduling? When a process issues a blocking read, walk through the state transitions and how the scheduler picks the next task." — Rubrik (Day 9, 13)
- "Configure a system for minimum scheduling jitter on isolated cores: isolcpus, nohz_full, rcu_nocbs, disabling irqbalance, and setting SCHED_FIFO. What is the expected worst-case scheduling latency after all tuning?" — Akuna Capital (Day 12, 14, 16)
- "Explain how the CFS red-black tree works from first principles. Why is O(log n) insertion important, how is vruntime calculated, and what happens when a sleeping task wakes up with a very stale vruntime?" — Five Rings Capital (Day 11)
- "How do cgroup CPU controllers (cpu.max, cpu.weight in cgroups v2) interact with process scheduling? How would you use them to isolate resources for containerized trading strategies at scale?" — Squarepoint Capital (Day 14)
- "Explain how you would design a cpuset hierarchy for running dozens of containerized trading strategies on a multi-socket server. How do you prevent cross-container scheduling interference?" — Squarepoint Capital (Day 14-15)
- "Compare taskset, cpuset cgroups, and isolcpus for CPU isolation in a large-scale infrastructure. When would you use each, and how do they interact with the scheduler's load balancer?" — Squarepoint Capital (Day 14-15)
- "Configure a core for absolute minimum scheduling jitter: isolcpus, nohz_full, rcu_nocbs, and SCHED_FIFO. How do you verify that timer ticks, RCU callbacks, and kernel threads are fully offloaded from the isolated core?" — Headlands Technologies (Day 12, 14, 16)
- "Explain the difference between SCHED_FIFO and SCHED_DEADLINE for an ultra-low-latency trading thread. What are the worst-case scheduling latencies achievable with each policy on an isolated core?" — Headlands Technologies (Day 12, 16)
- "How does nohz_full interact with the CPU's TSC for timestamping? When you eliminate timer ticks on an isolated core, what happens to timekeeping and how does the kernel handle timer requests?" — Headlands Technologies (Day 14, 16)
- "You have a trading application running across multiple venues. How would you design the process scheduling and core assignment to ensure fair CPU allocation across venue-specific processes?" — Flow Traders (Day 14-15)
- "Explain how the Linux CFS scheduler handles multi-threaded trading applications. How do nice values and autogroup scheduling affect a multi-venue trading setup with dozens of threads?" — Flow Traders (Day 11, 14)
- "Walk through debugging a scheduling latency issue on a production trading server. What tools (chrt, perf sched, /proc/sched_debug) would you use and in what order?" — Flow Traders (Day 13, 16)
- "How would you design a batch scheduling system for research computing jobs that need to share a cluster fairly? Compare CFS nice values, cgroup cpu.weight, and external schedulers like SLURM." — AQR Capital Management (Day 10-11, 14)
- "Explain how you would allocate CPU resources across parallel research simulations on a shared server. What scheduler policies and cgroup controls prevent one runaway job from starving others?" — AQR Capital Management (Day 14)
- "How does context switch overhead scale with the number of parallel research jobs? At what point does oversubscription hurt throughput, and how do you determine the optimal number of concurrent jobs per core?" — AQR Capital Management (Day 13, 15)
- "How would you use CPU pinning (taskset, cpuset) combined with SCHED_FIFO to achieve deterministic latency for a trading thread? Walk through the complete setup including verifying isolation with /proc/sched_debug." — QRT (Day 12, 14)
- "Explain how you would use eBPF to trace scheduling events on a specific core. Write a conceptual eBPF program that attaches to sched_switch and measures wakeup-to-running latency for your trading PID." — QRT (Day 13, 16)
- "Compare the latency impact of PREEMPT_NONE, PREEMPT_VOLUNTARY, and PREEMPT_FULL kernel configs. Which would you choose for a low-latency trading application and why?" — QRT (Day 9, 16)

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium (DE Shaw campus / Foresight blogs are especially rich) / LeetCode-discuss / Glassdoor / GeeksforGeeks. DE Shaw and the HFT firms probe OS/systems fundamentals hard; the follow-up "twist" is the point. `↳ Src:` links point to the source Medium article._

- "Walk through the process-scheduling algorithms (FCFS, SJF, priority, round-robin, multilevel feedback) and name the data structure behind each. Then contrast that with the IPC mechanisms you'd use for process synchronization." — DE Shaw (Day 10-11)
  - ↳ Twist: which ready-queue data structure backs each scheduler (FIFO queue, priority heap, CFS red-black tree by vruntime)? They push on the DS, not just the policy.
  - ↳ Src: [Schrödinger (D.E. Shaw) Interview Experience — Pranshu Tripathi](https://medium.com/nybles/schr%C3%B6dinger-d-e-shaw-interview-experience-on-campus-c245409d9990)
- "Rapid-fire: deadlock and the Banker's algorithm, context switching, demand paging vs pre-paging, Belady's anomaly, and spooling — define each and give the tradeoff." — DE Shaw (Day 13)
  - ↳ Twist: reported as fast but deep — the advice from candidates is 'prepare every subject in depth, not the night before,' because each term gets a follow-up.
  - ↳ Lesson: multiple Foresight candidates report OS "came up significantly" in DE Shaw interviews — treat OS as a first-class subject, not a DSA afterthought.
  - ↳ Src: [FORESIGHT(2023): Summer Internship at DE Shaw — Jothi Prakash](https://medium.com/@swgiitkgp/foresight-2023-summer-internship-at-de-shaw-jothi-prakash-1b60947c962f)
- "Explain real-time scheduling: how does an RTOS guarantee deterministic deadlines? Compare priority scheduling vs round-robin and walk through the process states (ready/running/waiting/blocked)." — Uber (Day 12)
  - ↳ Twist: hard vs soft real-time — what happens on a missed deadline, and how priority-based preemption plus admission control keeps the system schedulable.
