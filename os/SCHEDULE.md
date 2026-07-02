# Operating Systems — From Zero to HFT Interview Ready

**Target firms**: HRT, Jane Street, Jump Trading, Citadel, Tower Research, Two Sigma, Optiver, IMC, Virtu, DRW, Graviton, Alphagrep, Quantbox, Quadeye, NK Securities, WorldQuant, Squarepoint Capital, Headlands Technologies, Flow Traders, AQR Capital Management, QRT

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

**Folder layout** — everything for a phase lives in that phase's folder:

```
os/
  phase1_foundations/
    content/               # day_NN_*.py teaching files
    exercises/             # exercise_day_NN.py practice files
    capstone/              # the phase project
    interview_questions.md # firm-attributed questions for this phase
  phase2_scheduling/
    ...
  interview_prep/          # final review (Day 75): content/ + exercises/
  bonus/  supplementary/   # advanced extras: content/ + exercises/
  tests/                   # pytest harness
  SCHEDULE.md  PROGRESS.md
```

---

## Fast-Track Order (high-yield first)

**The phases below (Phase 1 → Phase 9) are the linear *reference* path**, ordered
so each topic builds on the last. They are not ordered by interview ROI: the
highest-yield material for a trading-systems candidate — cache/false-sharing,
memory ordering, synchronization primitives, the network stack, and low-latency
tuning — is spread from Phase 4 to Phase 8 (months ~4–10 at weekend pace), while
scheduling theory and boot/init come first.

**If you are interviewing within ~6 months, study in this order instead.** It
pulls the minimum prerequisites forward, then goes straight to what gets asked.

| Order | Block | Days / files | Why first |
|-------|-------|--------------|-----------|
| 1 | **Prereq essentials** (compressed) | Ph1 D3 processes, D4 threads, D5 syscalls, D6 interrupts; Ph1 D2 CPU arch (light) | Minimum process/thread/syscall model. Syscall cost is itself top-asked. |
| 2 | **Cache & CPU** ⭐ | Ph4 D27–34 (cache hierarchy, cache lines, **false sharing**, coherence, branch prediction, prefetch, **memory ordering**, perf profiling) | ~top of the list. "What's false sharing?", MESI, acquire/release show up everywhere. |
| 3 | **Memory essentials** ⭐ | Ph3 D17–19 (virtual memory, page tables, **TLB**), D22 huge pages, D23 mmap, D24 **NUMA** | "What's a TLB miss?", huge pages, NUMA effects. Defer D20–21/25–26 (faults/swap depth). |
| 4 | **Synchronization** ⭐ | Ph5 D35–42 (**atomics, spinlocks, futexes**, rwlocks, RCU, barriers, lock-free, priority inversion) | "What's a spin lock?", futex, CAS. Needs memory ordering (block 2). |
| 5 | **Scheduling for latency** | Ph2 D13 context switching, D14 CPU affinity, D16 low-latency scheduling | "Cost of a context switch?", core isolation. Skip classical-algo depth (D9–12/15) for now. |
| 6 | **Network stack** ⭐ | Ph7 D51–60 (socket internals, TCP, UDP/multicast, **epoll, zero-copy**, DPDK, AF_XDP, RDMA, timestamps, tuning) | epoll, zero-copy, kernel bypass at the OS level. Pairs with the networks repo. |
| 7 | **Low-latency engineering** ⭐ | Ph8 D61–68 (latency anatomy, **CPU pinning/isolation**, NUMA/huge-page practice, kernel-bypass practice, lock-free patterns, RT Linux, tuning checklist) | The HFT differentiator; consolidates blocks 2–6 into a tuning playbook. |
| 8 | **High-yield I/O + advanced** | Ph6 D45 page cache, D46 direct I/O, **D47 io_uring**, D49 signals, D50 IPC; Ph9 D70 eBPF, D71 side channels, D73 HFT arch | io_uring and eBPF are increasingly asked; HFT arch is system-design material. |
| — | **Backfill (lower yield, skim or do last)** | Ph1 D1/D7–8 (what-is-OS, boot, abstractions); Ph2 D9–12/15 (scheduling theory); Ph3 D20–21/25–26; Ph6 D43–44/48; Ph9 D69/72/74 (virtualization, modern kernel, containers) | Foundational/breadth, rarely the crux of a trading interview. |

Prerequisite note: memory ordering (block 2) is required before synchronization
(block 4). Low-latency engineering (block 7) consolidates memory, cache, sync,
and the network stack, so it comes after blocks 2–6. Order respects all hard
dependencies.

---

## Spaced-Repetition Review Loop

One pass + one buffer weekend per phase means cache/false-sharing (studied
~month 4) is cold by the low-latency phase (~month 9). Fix it with a cumulative
review cadence that reuses each phase's `interview_questions.md` as a recall deck.

**Every 4th weekend is a Review Weekend** (replaces/augments the buffer weekend):

1. **Cold recall** — answer the `interview_questions.md` from your **two oldest
   completed high-yield phases** + the **most recent** phase. No notes first;
   grade yourself, then re-read only what you missed.
2. **Re-run one prior capstone** end-to-end from memory of its design.
3. **Log misses** in the Retention Ledger below and pull their revisit dates in.

**Retention Ledger** — revisit each high-yield topic at expanding intervals
(active recall, ~15 min each).

| Topic | File | +2 wk | +6 wk | +14 wk |
|-------|------|:-----:|:-----:|:------:|
| False sharing + cache lines | Ph4 D28–29 | ☐ | ☐ | ☐ |
| Cache coherence (MESI) | Ph4 D30 | ☐ | ☐ | ☐ |
| Memory ordering (acquire/release, TSO) | Ph4 D33 | ☐ | ☐ | ☐ |
| Virtual memory + TLB | Ph3 D17–19 | ☐ | ☐ | ☐ |
| Huge pages + NUMA | Ph3 D22/D24 | ☐ | ☐ | ☐ |
| Atomics / spinlocks / futexes | Ph5 D35–37 | ☐ | ☐ | ☐ |
| Context-switch cost + CPU isolation | Ph2 D13 / Ph8 D62 | ☐ | ☐ | ☐ |
| epoll + zero-copy | Ph7 D54–55 | ☐ | ☐ | ☐ |
| Kernel bypass (DPDK/AF_XDP) | Ph7 D56–57 | ☐ | ☐ | ☐ |
| io_uring | Ph6 D47 | ☐ | ☐ | ☐ |

Rule of thumb: if you can't cold-recall a ledger row, it resets to +2 wk.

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
- "Walk through how the kernel delivers a hardware interrupt. What happens to the currently running process, and how does interrupt affinity (smp_affinity) let you control which core handles each IRQ?" — Graviton (Day 6)
- "You need to minimize system call overhead for a hot path that frequently calls gettimeofday() and clock_gettime(). Explain how vDSO works and what other syscalls can be avoided entirely." — Alphagrep (Day 5)
- "Explain the role of the GDT and IDT in x86 architecture. How does the CPU transition from user mode to kernel mode during a system call via syscall/sysenter?" — Quantbox (Day 1-2)
- "How would you use /proc/interrupts and /proc/softirqs to diagnose whether interrupt processing is causing latency on your trading application's pinned core?" — Quadeye (Day 6, 8)
- "Explain process isolation mechanisms in Linux. How do separate address spaces, file descriptor tables, and signal handlers provide isolation, and where are the gaps?" — NK Securities (Day 3)
- "How do Linux namespaces extend traditional process isolation? Compare PID namespace isolation with traditional fork() isolation for running multiple strategy instances." — WorldQuant (Day 8)
- "Explain the boot process on Linux from BIOS/UEFI through kernel initialization. What role does systemd play and how would you troubleshoot a system that hangs during boot?" — SIG (Day 1, 7)
- "Describe the x86-64 privilege ring model. What are the differences between Ring 0 and Ring 3, and how does the syscall instruction transition between them? What kernel data structures are involved?" — DE Shaw (Day 1-2)
- "How would you monitor a fleet of production Linux servers for process health? Describe the key /proc entries and signals you would use to detect and recover from hung or zombie processes." — Point72 (Day 3, 8)
- "Explain the VFS abstraction layer and how Linux treats 'everything as a file.' How does this design principle apply to /proc, /sys, and device files?" — Rubrik (Day 8)
- "How does interrupt affinity (smp_affinity) interact with CPU isolation for a latency-sensitive process? Walk through setting up a core where no interrupts are delivered." — Akuna Capital (Day 6, 8)
- "From first principles, explain why operating systems need protection rings. What would go wrong if all code ran in Ring 0? Design the minimal set of OS abstractions needed to safely multiplex hardware." — Five Rings Capital (Day 1-2)
- "How do Linux cgroups provide resource isolation for containerized trading applications? Walk through setting up CPU, memory, and I/O limits for a process group and explain the overhead." — Squarepoint Capital (Day 8)
- "Explain how Linux namespaces and cgroups work together to implement container orchestration. What is the performance cost of running processes inside a cgroup hierarchy vs bare-metal?" — Squarepoint Capital (Day 3, 8)
- "Describe the Linux process lifecycle from fork() to exit(). How would you monitor and manage thousands of processes across a large-scale infrastructure fleet using /proc?" — Squarepoint Capital (Day 3, 8)
- "Explain protection rings and the cost of ring transitions. How does this cost drive the design of ultra-low-latency systems that avoid kernel involvement entirely? Quantify the overhead of a syscall vs a vDSO call." — Headlands Technologies (Day 1, 5)
- "How do hardware interrupts affect CPU pipeline state? Explain how interrupt affinity (smp_affinity) and IRQ pinning prevent interrupts from disturbing a latency-sensitive core, and how this interacts with FPGA DMA transfers." — Headlands Technologies (Day 6)
- "What is the cost of a system call on modern x86-64 hardware? Walk through the registers saved, the mode switch, and how vDSO eliminates this cost for clock_gettime() in a nanosecond-sensitive trading system." — Headlands Technologies (Day 5)
- "As a Linux system administrator, how would you diagnose a production process that has become a zombie or is stuck in D state? Walk through the tools and /proc entries you would use." — Flow Traders (Day 3, 8)
- "Explain systemd service management for trading processes. How would you ensure critical processes are automatically restarted with proper resource limits and dependency ordering?" — Flow Traders (Day 7, 8)
- "How would you use /proc and /sys to audit the health of a fleet of Linux trading servers across multiple venues? What key files and thresholds would you monitor?" — Flow Traders (Day 8)
- "Describe how you would set up a Linux environment for batch research computing. What OS abstractions (processes, threads, cgroups) would you use to manage hundreds of parallel simulation jobs?" — AQR Capital Management (Day 3-4, 8)
- "How do you use process management tools (nice, renice, ulimit, cgroups) to prioritize research workloads on a shared computing cluster? What are the limitations of nice values vs cgroup controllers?" — AQR Capital Management (Day 3, 8)
- "Explain the boot process and how you would configure GRUB and kernel parameters for a research computing cluster node optimized for throughput and parallel batch processing." — AQR Capital Management (Day 7)
- "How would you use eBPF or strace to profile system call overhead on a latency-sensitive trading application? What specific syscalls would you target for elimination on the hot path?" — QRT (Day 5)
- "Explain how you would configure smp_affinity and disable irqbalance to prevent interrupt handling from disturbing your trading core. How do you verify the configuration using /proc/interrupts?" — QRT (Day 6, 8)
- "Walk through using perf to identify the most expensive system calls in a trading application. How do you distinguish between time spent in kernel mode vs user mode, and what does that tell you about optimization opportunities?" — QRT (Day 5, 8)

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
- "You're configuring huge pages for a trading application. Compare explicit HugeTLB pages (hugetlbfs) vs Transparent Huge Pages. What are the failure modes of THP (defragmentation stalls, khugepaged CPU usage) and why do HFT firms prefer explicit allocation?" — Graviton (Day 22)
- "Explain how you would set up 1GB huge pages at boot time via GRUB. What's the advantage of 1GB over 2MB pages for a market data processing application with a large working set?" — Graviton (Day 22, 24)
- "Walk through what happens when you call mmap() with MAP_HUGETLB | MAP_POPULATE | MAP_LOCKED. How does this combination guarantee no page faults at runtime?" — Graviton (Day 22-23)
- "Your trading application allocates memory with malloc but you notice high TLB miss rates via perf stat. Walk through the steps to move it to huge-page-backed memory without changing application code (libhugetlbfs, madvise MADV_HUGEPAGE)." — Alphagrep (Day 21-22)
- "How does the Linux buddy allocator work? What happens internally when you request a 2MB huge page and none are available — what is compaction and why can it cause latency spikes?" — Alphagrep (Day 21)
- "Explain NUMA memory allocation policies: local, bind, interleave, preferred. When would you use mbind() with MPOL_BIND vs numactl --membind for a trading application?" — Quadeye (Day 24)
- "You run numastat and see significant 'other_node' allocations for your trading process. What does this mean for latency and how would you fix the memory placement?" — Quadeye (Day 24)
- "How does mmap with MAP_SHARED enable zero-copy IPC between a market data feed handler and multiple strategy processes? What synchronization is needed to avoid torn reads?" — Quantbox (Day 23)
- "Design a shared memory segment using /dev/shm for passing order book snapshots between processes. How do you handle the producer-consumer synchronization without kernel involvement?" — NK Securities (Day 23, 26)
- "Explain how memory cgroups v2 enforce memory limits. What happens when a cgroup hits its memory.max — does the OOM killer target individual processes or the entire cgroup?" — WorldQuant (Day 26)
- "Walk through how Linux manages physical memory using the buddy allocator and slab allocator. When would you see memory fragmentation and how would you diagnose it using /proc/buddyinfo?" — SIG (Day 21)
- "Describe the x86-64 four-level page table structure in detail: PGD, PUD, PMD, PTE. How many bits does each level use, and how does the kernel's direct mapping of physical memory (PAGE_OFFSET) avoid page walks for kernel addresses?" — DE Shaw (Day 18)
- "How do you set up memory cgroups to isolate different applications and prevent one runaway process from causing OOM across the entire system? Describe the monitoring hooks you'd put in place." — Point72 (Day 26)
- "Explain copy-on-write semantics in detail. How does the kernel implement COW at the page table level, and how do filesystem snapshots (like btrfs snapshots or LVM snapshots) use COW at the block layer?" — Rubrik (Day 20)
- "Configure huge pages for a latency-sensitive application: reserve 1GB pages at boot via GRUB, verify allocation in /proc/meminfo, and use mmap with MAP_HUGETLB | MAP_POPULATE | MAP_LOCKED. What is the TLB coverage improvement?" — Akuna Capital (Day 22, 24)
- "From first principles, explain why virtual memory exists. Walk through a complete page table walk on x86-64, including CR3 register, each level of translation, and the exact number of memory accesses required. How do TLBs make this tractable?" — Five Rings Capital (Day 17-19)
- "How do memory cgroups v2 enforce limits across hundreds of containerized trading processes? Explain memory.max, memory.high, and memory.low and how they interact with the OOM killer at scale." — Squarepoint Capital (Day 26)
- "Design a memory isolation scheme using cgroups for a multi-tenant trading infrastructure. How do you prevent one container's memory pressure from causing page reclaim that affects other containers?" — Squarepoint Capital (Day 26)
- "Explain how the kernel's memory reclaim path (kswapd, direct reclaim) can cause latency spikes in containerized applications. How would you monitor and mitigate this in a large cgroup hierarchy?" — Squarepoint Capital (Day 20, 26)
- "Configure 1GB huge pages for an ultra-low-latency trading application: reservation at boot via GRUB, verification in /proc/meminfo, and mmap with MAP_HUGETLB | MAP_POPULATE | MAP_LOCKED. How does this interact with NUMA topology?" — Headlands Technologies (Day 22, 24)
- "Explain how FPGA DMA transfers interact with the Linux memory subsystem. How do you allocate contiguous physical memory (CMA) for DMA buffers and prevent the kernel from reclaiming or moving those pages?" — Headlands Technologies (Day 22-23)
- "What is the latency cost of a TLB miss with 4KB pages vs 2MB vs 1GB pages? How many page table levels are walked in each case, and what is the total memory access count?" — Headlands Technologies (Day 18-19, 22)
- "How would you manage memory across a multi-venue trading infrastructure? Explain practical techniques for monitoring RSS, swap usage, and page fault rates across dozens of trading servers." — Flow Traders (Day 17, 20, 26)
- "Walk through configuring huge pages and mlockall() for a production trading application. What operational issues can arise (e.g., huge page fragmentation, reservation failures) and how do you handle them?" — Flow Traders (Day 22)
- "Explain how you would diagnose a memory leak in a production trading process using /proc/[pid]/smaps, valgrind, and memory cgroup accounting. What patterns distinguish a leak from expected growth?" — Flow Traders (Day 17, 20, 26)
- "How would you configure memory management for a research computing cluster processing terabyte-scale datasets? Compare mmap-based file access vs explicit read() for large dataset processing." — AQR Capital Management (Day 23)
- "Explain NUMA memory allocation strategies for parallel research workloads. How does memory placement affect the throughput of data-parallel simulations across multiple NUMA nodes?" — AQR Capital Management (Day 24)
- "How do you use memory cgroups to fairly partition a 1TB RAM server among hundreds of research jobs? What happens when aggregate memory demand exceeds physical RAM and how do you prioritize critical jobs?" — AQR Capital Management (Day 26)
- "Explain how kernel bypass frameworks (DPDK, SPDK) manage memory outside the kernel's page allocator. How do you allocate huge-page-backed memory pools for packet buffers and what happens to the kernel's view of that memory?" — QRT (Day 22-23)
- "How would you use perf mem to profile memory access patterns in a trading application? Walk through identifying which data structures cause the most TLB misses and L3 cache misses." — QRT (Day 19, 22)
- "Design a pre-faulted, NUMA-local, huge-page-backed memory region for a low-latency trading application. What system calls and flags do you use, and how do you verify at runtime that no page faults will occur?" — QRT (Day 20, 22, 24)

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
- "You have a struct containing a 'last_price' field and a 'sequence_number' field updated by different threads. Explain exactly how false sharing occurs at the cache line level and how __attribute__((aligned(64))) fixes it." — Quadeye (Day 29)
- "Compare the latency of accessing data in L1 (1ns), L2 (4ns), L3 (12ns), and remote NUMA L3 (40ns). How do you use perf stat to distinguish between local and remote cache hits, and what hardware counters would you look at?" — Quadeye (Day 27, 34)
- "How does the hardware prefetcher detect streaming access patterns? Design a data layout for processing a sequence of market data updates that maximizes spatial locality and prefetcher effectiveness." — Graviton (Day 28, 32)
- "Explain cache set associativity. What is cache thrashing due to aliasing, and how can two arrays that are exact multiples of the cache size apart cause pathological conflict misses?" — Graviton (Day 27-28)
- "You're profiling a market data parser and see high L1d cache miss rates but low LLC miss rates. What does this pattern indicate about your data access pattern, and how would you fix it?" — Quantbox (Day 27, 34)
- "Explain memory fences on x86: mfence, lfence, sfence. When would you need an explicit fence on x86 given its TSO memory model?" — Quantbox (Day 33)
- "Walk through using perf record -e cache-misses to profile a trading application. How do you go from aggregate counters to identifying the exact struct field causing cache misses?" — Alphagrep (Day 34)
- "How do you use perf c2c (cache-to-cache) to detect false sharing in a multi-threaded application? What does the 'HITM' column mean?" — NK Securities (Day 29, 34)
- "Explain L1/L2/L3 cache hierarchy and how to use perf stat to measure cache hit rates. Given a program with poor cache performance, walk through your debugging process." — SIG (Day 27, 34)
- "Describe directory-based cache coherence protocols and how they differ from snooping-based protocols like MESI. When does a system switch from snooping to directory-based coherence, and what are the latency implications?" — DE Shaw (Day 30)
- "How would you set up continuous cache performance monitoring for production servers? What perf counters would you track over time, and what thresholds would trigger alerts?" — Point72 (Day 34)
- "How does the page cache interact with the storage I/O path? Explain readahead heuristics and how Linux decides what pages to keep cached vs evict, and how this affects sequential vs random I/O patterns." — Rubrik (Day 27, 32)
- "Design a struct layout for market data processing that avoids false sharing and maximizes L1 cache residency. How would you use __attribute__((aligned(64))) and hot/cold field separation for a struct accessed by both a reader and writer thread?" — Akuna Capital (Day 28-29)
- "From first principles, explain why CPU caches exist and derive the key design parameters: line size, associativity, and capacity. What tradeoffs does a cache designer face between hit rate, access latency, and area?" — Five Rings Capital (Day 27-28)
- "How would you profile cache performance across a fleet of containerized trading applications? Design a monitoring approach using perf stat counters aggregated across hundreds of cgroup-isolated processes." — Squarepoint Capital (Day 34)
- "Explain how container resource isolation (cgroups, namespaces) interacts with shared CPU caches. How can one container's cache-thrashing workload affect another container's latency on the same physical core?" — Squarepoint Capital (Day 27, 30)
- "How would you use perf c2c across a distributed infrastructure to identify cross-container false sharing on shared hardware? What architectural changes would you make to prevent it?" — Squarepoint Capital (Day 29, 34)
- "Design a data structure layout for market data processing that keeps the entire hot path within L1d cache (32KB). How do you calculate the working set size and verify L1 residency using perf stat hardware counters?" — Headlands Technologies (Day 27-28, 34)
- "Explain how hardware prefetching interacts with ultra-low-latency code. When can the prefetcher hurt latency (e.g., polluting L1 with unwanted data), and how do you disable it selectively via MSR registers?" — Headlands Technologies (Day 32)
- "How does FPGA DMA write data into host memory? Explain the cache coherence implications — does the CPU see stale cache lines after a DMA write, and how do you handle this (cache invalidation, non-cacheable mappings)?" — Headlands Technologies (Day 30, 32)
- "You're optimizing a multi-venue trading application and suspect poor cache behavior. Walk through a practical approach using perf stat and perf record to identify which market venue's data structures are causing L2 cache misses." — Flow Traders (Day 34)
- "Explain spatial and temporal locality in the context of processing market data from multiple exchanges. How would you lay out per-venue order book data for optimal cache performance?" — Flow Traders (Day 28)
- "How would you use perf stat to compare cache performance of two different order book implementations? What specific counters would you look at and what thresholds indicate a problem?" — Flow Traders (Day 27, 34)
- "How do cache effects impact the performance of large-scale data analysis workloads? Explain why array-of-structs vs struct-of-arrays matters for iterating over millions of research data records." — AQR Capital Management (Day 28)
- "Design a cache-friendly data layout for a research computing pipeline that processes large matrices. How does blocking/tiling improve cache utilization for matrix operations?" — AQR Capital Management (Day 27-28)
- "How would you use perf stat to diagnose why a parallel research simulation runs slower than expected? Walk through identifying whether the bottleneck is L3 cache contention, memory bandwidth, or false sharing." — AQR Capital Management (Day 29, 34)
- "Walk through using perf record -e cache-misses,LLC-load-misses to profile a trading application. How do you go from aggregate counters to identifying the exact instruction and data structure causing cache pressure?" — QRT (Day 34)
- "Explain the performance impact of cache line bouncing in a multi-threaded trading system. How would you use perf c2c to detect it, and what data structure changes would you make to eliminate it?" — QRT (Day 29-30, 34)
- "How does branch prediction affect the latency of parsing variable-length market data messages? Explain how you would restructure a parser to be more branch-predictor-friendly or branchless." — QRT (Day 31)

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
- "Implement a lock-free MPSC (multi-producer, single-consumer) queue using only CAS operations. How does the ABA problem manifest here and how do you prevent it with tagged pointers?" — Quantbox (Day 35, 41)
- "Explain the difference between acquire, release, and sequentially consistent memory orderings. Write a producer-consumer flag protocol using only acquire/release and prove it's correct on x86 and ARM." — Quantbox (Day 40)
- "What is a seqlock? Implement a seqlock for a market data snapshot (bid, ask, timestamp) where one writer updates atomically and many readers read without blocking. What memory barriers are required?" — Quantbox (Day 38, 40-41)
- "Compare ticket spinlock vs MCS lock in terms of cache line contention. Why does a ticket lock cause O(N) cache invalidations on unlock while MCS causes O(1)?" — Graviton (Day 36)
- "You have a lock-free ring buffer where the producer and consumer each maintain their own index. Explain why you need a store-release on the producer side and a load-acquire on the consumer side." — Graviton (Day 40-41)
- "Your pthread_mutex_lock shows bimodal latency: mostly <100ns but occasionally >10us. Explain the futex fast path vs slow path that causes this, and how you'd use /proc/lock_stat to measure contention." — Alphagrep (Day 37)
- "Explain epoch-based reclamation for lock-free data structures. How does it compare to hazard pointers in terms of implementation complexity and memory reclamation latency?" — Quadeye (Day 41)
- "How do per-CPU data structures avoid synchronization overhead entirely? Give an example of a per-CPU counter and explain why it doesn't need any atomic operations." — NK Securities (Day 41)
- "Explain how pthread_mutex_lock works under the hood on Linux. What role does the futex syscall play, and when does the lock avoid entering the kernel entirely?" — SIG (Day 37)
- "Describe the Linux kernel's RCU implementation in detail: how are grace periods detected, what is a quiescent state, and how does call_rcu() defer memory reclamation? What kernel data structures support this?" — DE Shaw (Day 39)
- "How would you monitor lock contention in a production system? Compare /proc/lock_stat, perf lock, and eBPF-based approaches for identifying the most contended locks." — Point72 (Day 37, 42)
- "Explain how copy-on-write and reference counting interact in a filesystem like btrfs. How does the kernel ensure consistency when multiple snapshots share the same data blocks?" — Rubrik (Day 35, 38)
- "For a trading hot path, compare the latency of: (a) spinlock with backoff, (b) futex-based mutex, (c) lock-free CAS loop, (d) seqlock for read-heavy data. When is each appropriate and what are the worst-case latencies?" — Akuna Capital (Day 36-38, 41)
- "Derive from first principles why you need memory barriers on modern CPUs. Starting from store buffers and invalidation queues, explain how reordering occurs and prove that a simple flag-based synchronization protocol breaks without barriers." — Five Rings Capital (Day 40)
- "How do you implement distributed locking across containerized trading processes? Compare file locks (flock/fcntl), shared memory mutexes with PTHREAD_PROCESS_SHARED, and external coordination services." — Squarepoint Capital (Day 37-38)
- "Explain how you would design a lock-free configuration update mechanism for a fleet of containerized trading processes. How does the writer publish updates and how do readers consume them without blocking?" — Squarepoint Capital (Day 38, 41)
- "How do futex-based locks behave when processes are in separate cgroups/containers? Explain how FUTEX_WAIT works across process boundaries with shared memory." — Squarepoint Capital (Day 37)
- "Design a lock-free SPSC ring buffer for passing FPGA-received market data to a CPU-based strategy thread. What memory barriers are needed given that the FPGA writes via DMA and the CPU reads from the same memory region?" — Headlands Technologies (Day 40-41)
- "Compare the latency of atomic CAS, spinlock with PAUSE instruction, and futex-based mutex for sub-microsecond critical sections. At what critical section length does each approach become optimal?" — Headlands Technologies (Day 35-37)
- "Explain how memory-mapped I/O (MMIO) for FPGA registers requires volatile access and memory barriers. How does this differ from normal shared memory synchronization between CPU threads?" — Headlands Technologies (Day 40)
- "You have a multi-venue trading system where order book state is shared between threads. Compare using a read-write lock vs a seqlock for protecting the order book. Which is better for a read-heavy workload?" — Flow Traders (Day 38)
- "Explain the practical considerations for choosing between a mutex and a spinlock in a production trading application. How do you measure contention in production using /proc/lock_stat?" — Flow Traders (Day 36-37)
- "Walk through debugging a deadlock in a multi-threaded trading application. What tools (gdb, /proc/[pid]/task/[tid]/status, strace) would you use to identify the lock ordering violation?" — Flow Traders (Day 37, 42)
- "How would you design synchronization for a parallel research computing pipeline where thousands of worker threads process independent data partitions but need to aggregate results? Compare per-thread accumulators vs atomic counters vs reduction trees." — AQR Capital Management (Day 35-36)
- "Explain RCU and how it could be used in a research computing framework where a configuration (e.g., model parameters) is updated infrequently while thousands of reader threads access it continuously." — AQR Capital Management (Day 39)
- "How does lock contention scale with the number of parallel worker threads in a research simulation? Explain why per-CPU or per-thread data structures are essential for scaling beyond 32+ cores." — AQR Capital Management (Day 36, 41)
- "Implement a seqlock for protecting a market data snapshot (bid, ask, last_trade, timestamp) where one writer updates atomically and many readers read without blocking. What memory ordering (acquire/release) is required on x86 vs ARM?" — QRT (Day 38, 40)
- "How would you use eBPF to trace lock contention in a production trading application? Design a probe that attaches to futex() and measures wait time distribution without modifying the application." — QRT (Day 37)
- "Compare lock-free vs wait-free data structures for a low-latency trading hot path. Give an example where a lock-free structure has unbounded worst-case latency and explain how a wait-free alternative fixes it." — QRT (Day 41)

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
- "Compare pipe, Unix domain socket, and POSIX shared memory for IPC between a feed handler and a strategy process on the same machine. Measure the latency of each and explain why shared memory wins." — NK Securities (Day 50)
- "Design a shared memory ring buffer backed by /dev/shm with huge pages for passing market data between processes. How do you coordinate the producer and consumer without any system calls in the hot path?" — NK Securities (Day 50)
- "How does O_DIRECT with aligned buffers bypass the page cache? Design a trade logging system that uses O_DIRECT writes to an NVMe drive with pre-allocated aligned buffers to achieve deterministic write latency." — Graviton (Day 46)
- "Explain the overhead of a write() system call: user→kernel transition, VFS lookup, page cache insertion, and potential writeback scheduling. How does io_uring's submission queue eliminate repeated transitions?" — Alphagrep (Day 43, 47)
- "What is the difference between POSIX AIO, libaio, and io_uring? Why did the Linux community need io_uring when libaio already existed?" — Alphagrep (Day 47)
- "How do you use cgroup I/O controllers (io.latency, io.cost) to prevent background logging from interfering with your strategy's latency-sensitive I/O?" — WorldQuant (Day 44, 48)
- "Walk through what happens when you call write() on a file: from the VFS layer through the filesystem to the block layer. When does data actually reach persistent storage?" — SIG (Day 43, 48)
- "Describe the Linux block I/O multiqueue architecture (blk-mq). How do hardware dispatch queues map to software queues, and how does this improve I/O scalability on NVMe devices with multiple hardware queues?" — DE Shaw (Day 44)
- "Design an I/O monitoring system that tracks per-application I/O latency distributions using /proc/diskstats and eBPF. How would you detect an I/O latency regression before it impacts production reliability?" — Point72 (Day 44, 48)
- "Compare ext4, XFS, and btrfs for a backup storage system. How does journaling work in ext4 vs btrfs's copy-on-write model? What are the implications for snapshot performance and crash recovery?" — Rubrik (Day 48)
- "How does a btrfs or ZFS snapshot work at the OS level? Explain the copy-on-write B-tree structure and how snapshots achieve O(1) creation time. What is the I/O overhead of maintaining multiple snapshots?" — Rubrik (Day 48)
- "Design an I/O path for logging trades that adds zero latency to the hot path. Compare io_uring with pre-registered buffers, O_DIRECT with aligned writes, and a dedicated logging thread with a lock-free ring buffer." — Akuna Capital (Day 46-47)
- "From first principles, explain why the VFS abstraction exists. How does the kernel route a read() call through the VFS to the specific filesystem, and what are the costs of this indirection?" — Five Rings Capital (Day 43)
- "Design an I/O architecture for a large-scale trading infrastructure where hundreds of containers need to write logs without causing I/O contention. How do you use cgroup io.latency and io.cost to prevent log I/O from affecting strategy latency?" — Squarepoint Capital (Day 44, 48)
- "How would you manage shared storage (NFS, distributed filesystems) across a containerized trading platform? What are the I/O performance implications of overlay filesystems used in containers?" — Squarepoint Capital (Day 43, 48)
- "Explain how cgroup I/O controllers throttle block I/O for containerized processes. How does blkio.throttle differ from io.latency in cgroups v2 for protecting latency-sensitive containers?" — Squarepoint Capital (Day 44)
- "Design a DMA buffer management scheme for FPGA-to-host data transfer. How do you allocate physically contiguous buffers, pin them with mlock(), and use O_DIRECT semantics to bypass the page cache?" — Headlands Technologies (Day 46)
- "Explain the I/O path for reading data from an FPGA device file. How does the kernel's character device interface work, and how can you bypass it entirely using mmap of FPGA BAR registers?" — Headlands Technologies (Day 43, 46)
- "Compare the latency of writing a trade log entry via write() with O_SYNC, io_uring with IOSQE_IO_DRAIN, and a memory-mapped file with msync(). Which approach gives the best deterministic latency for an ultra-low-latency system?" — Headlands Technologies (Day 46-47)
- "As a system administrator, how would you diagnose I/O performance issues on a production trading server? Walk through using iostat, /proc/diskstats, and iotop to identify the bottleneck." — Flow Traders (Day 44, 48)
- "Design an IPC scheme for passing market data between a feed handler and multiple venue-specific strategy processes on the same server. Compare Unix domain sockets, shared memory (/dev/shm), and eventfd." — Flow Traders (Day 50)
- "How would you set up trade logging across a multi-venue infrastructure so that logs are crash-safe but add minimal latency? Explain the tradeoffs between fsync frequency and data durability." — Flow Traders (Day 46, 48)
- "How would you design an I/O-optimized pipeline for loading and processing terabyte-scale research datasets? Compare mmap with MAP_POPULATE, O_DIRECT with readahead disabled, and buffered I/O with fadvise(POSIX_FADV_SEQUENTIAL)." — AQR Capital Management (Day 45-46)
- "Explain how the page cache helps and hurts research computing workloads. When would you use O_DIRECT for large dataset processing, and when does the page cache's readahead provide better throughput?" — AQR Capital Management (Day 45-46)
- "How would you use io_uring for parallel I/O in a research data pipeline that needs to read thousands of files concurrently? Explain the submission/completion model and how fixed file descriptors reduce overhead." — AQR Capital Management (Day 47)
- "Design an I/O path for trade logging that uses io_uring with pre-registered buffers and fixed file descriptors. How does this achieve zero-syscall logging in the steady state?" — QRT (Day 47)
- "How would you use eBPF (biolatency, biosnoop) to trace block I/O latency in a production trading system? What latency distribution would indicate a problem with your NVMe drive or I/O scheduler?" — QRT (Day 44, 47)
- "Compare the IPC latency of Unix domain sockets, shared memory with futex notification, and eventfd for waking a strategy thread when new market data arrives. What are the kernel interactions in each case?" — QRT (Day 50)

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
- "You're building a kernel bypass market data receiver. Walk through configuring huge-page-backed packet buffers, IRQ affinity for the NIC queue, and core pinning for the poll thread. How do these three interact?" — Graviton (Day 56, 60)
- "Explain how DPDK's rte_mbuf pool uses huge pages and per-core caches to achieve zero-allocation packet processing. Why is the per-core cache important for avoiding cross-core cache invalidations?" — Graviton (Day 56)
- "Compare the latency of receiving a UDP market data packet via: (a) normal recv(), (b) recvmmsg() batching, (c) AF_XDP, (d) DPDK. What are the approximate latency numbers for each?" — Alphagrep (Day 51-53, 56-57)
- "How do you tune Linux TCP for a trading connection: TCP_NODELAY, TCP_QUICKACK, SO_SNDBUF/SO_RCVBUF sizing, and tcp_tw_reuse? Walk through what each does at the kernel level." — Alphagrep (Day 52, 60)
- "You observe variable latency in your multicast receiver. How would you use hardware timestamps (SO_TIMESTAMPING) to distinguish NIC queuing delay from kernel processing delay from application delay?" — Quadeye (Day 59)
- "How do you use ethtool -S to diagnose NIC-level packet drops (rx_missed_errors, rx_fifo_errors)? What do these counters mean and how do you fix the underlying issue?" — NK Securities (Day 60)
- "In a distributed trading system with components on multiple servers, how do you ensure time synchronization using PTP (IEEE 1588) and what OS-level configuration (ptp4l, phc2sys) is required?" — WorldQuant (Day 59)
- "Explain how TCP connection establishment works from the kernel's perspective: the SYN queue, accept queue, and what happens when the backlog is full. How would you diagnose SYN floods or connection drops?" — SIG (Day 52)
- "Describe the Linux kernel's sk_buff data structure. How does it avoid copying packet data as it moves through the network stack layers, and what is the overhead of sk_buff allocation and deallocation?" — DE Shaw (Day 51)
- "How would you design network monitoring for a distributed application? Compare tcpdump, ss, /proc/net/tcp, and eBPF-based approaches for tracking connection health, latency, and retransmissions." — Point72 (Day 52, 60)
- "Explain how NFS and iSCSI implement distributed storage at the OS level. What are the kernel-level differences between local block I/O and network-attached storage, and how do they affect I/O scheduling?" — Rubrik (Day 51, 53)
- "Compare the latency of receiving a UDP packet via: standard recv() with interrupt-driven NAPI, busy-polling with SO_BUSY_POLL, AF_XDP, and DPDK. What are the kernel interactions at each level?" — Akuna Capital (Day 51, 56-57)
- "From first principles, trace the complete journey of a network packet from the NIC's PHY layer through DMA, the driver, the kernel network stack, to the application's socket buffer. At each stage, explain what data structures are involved and where copies occur." — Five Rings Capital (Day 51, 56)
- "How would you design the network infrastructure for a distributed trading platform with hundreds of containerized strategy processes receiving market data? Explain multicast group management, socket buffer sizing, and container networking overhead." — Squarepoint Capital (Day 53, 60)
- "Explain how container networking (veth pairs, bridge, macvlan) adds latency compared to bare-metal networking. When would you use SR-IOV or macvlan passthrough to eliminate container networking overhead?" — Squarepoint Capital (Day 53, 60)
- "Design a monitoring system for tracking network latency and packet drops across a fleet of containerized trading processes. How would you use /proc/net/snmp, ethtool -S, and eBPF to detect problems before they impact trading?" — Squarepoint Capital (Day 60)
- "Explain the complete path of a UDP multicast packet from NIC to userspace with nanosecond timestamps. How do you configure hardware timestamping (SO_TIMESTAMPING) and what is the precision difference between hardware and software timestamps?" — Headlands Technologies (Day 53, 59)
- "Design an FPGA-to-host packet delivery path that bypasses the kernel entirely. Compare FPGA DMA to a userspace buffer vs DPDK poll-mode driver vs custom kernel module with mmap. What are the latency numbers for each?" — Headlands Technologies (Day 56-57)
- "How does NIC interrupt coalescing (ethtool -C rx-usecs, rx-frames) affect tail latency vs throughput? For an ultra-low-latency receiver, should you disable coalescing entirely or set rx-usecs to a very small value?" — Headlands Technologies (Day 60)
- "You're setting up market data feeds from multiple exchanges. Walk through the Linux networking configuration: bonding/teaming for redundancy, VLAN configuration, multicast group joining (IGMP), and socket buffer tuning per venue." — Flow Traders (Day 53, 60)
- "How would you diagnose packet drops on a multi-venue market data receiver? Walk through checking NIC ring buffer overflows (ethtool -S), kernel socket buffer overflows (/proc/net/udp), and application-level sequence gaps." — Flow Traders (Day 53, 60)
- "Compare the operational complexity of running DPDK vs AF_XDP vs tuned kernel networking for a multi-venue trading infrastructure. When does the complexity of kernel bypass outweigh the latency benefit?" — Flow Traders (Day 56-57)
- "How would you design the network layer for a research computing cluster that needs to distribute large datasets (terabytes) to hundreds of compute nodes? Compare NFS, parallel NFS, and RDMA-based data transfer." — AQR Capital Management (Day 53, 58)
- "Explain how TCP window sizing and buffer tuning (SO_SNDBUF, SO_RCVBUF, tcp_wmem, tcp_rmem) affect bulk data transfer throughput for research data pipelines." — AQR Capital Management (Day 52, 60)
- "How would you use RSS (Receive Side Scaling) and RPS (Receive Packet Steering) to distribute network processing across cores for a research computing cluster handling many concurrent data streams?" — AQR Capital Management (Day 60)
- "Trace a UDP multicast market data packet from NIC through the kernel to userspace, then explain how kernel bypass (DPDK or AF_XDP) shortcuts this path. What is the approximate latency savings at each eliminated step?" — QRT (Day 51, 56-57)
- "How would you use eBPF XDP programs to implement a fast-path packet filter that drops unwanted multicast traffic before it reaches the kernel network stack? Compare the latency of XDP_DROP vs iptables." — QRT (Day 57)
- "Explain how you would use SO_BUSY_POLL to reduce network receive latency without full kernel bypass. How does busy polling interact with CPU isolation (isolcpus) and power management (C-states)?" — QRT (Day 51, 60)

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
- "Walk through every step of setting up an isolated core for a trading hot path: boot parameters (isolcpus, nohz_full, rcu_nocbs), IRQ affinity (irqbalance disable, /proc/irq/*/smp_affinity), and runtime verification. How do you confirm isolation is working?" — Graviton (Day 62, 68)
- "Design a huge-page-backed ring buffer for passing market data between a feed handler and strategy thread. Cover: reserving 1GB huge pages at boot, mmap with MAP_HUGETLB, cache-line-aligned head/tail pointers, and NUMA-local allocation." — Graviton (Day 63-64, 66)
- "Compare PREEMPT_RT kernel vs standard kernel with SCHED_FIFO for trading workloads. What does PREEMPT_RT change about interrupt handling, and when is the standard kernel with proper tuning sufficient?" — Graviton (Day 67)
- "Create a Linux system tuning checklist for a new trading server: BIOS settings (C-states, HT, turbo), GRUB parameters, sysctl tunables, NIC configuration. Prioritize by latency impact." — Alphagrep (Day 68)
- "You run cyclictest on your isolated core and see p99 latency of 3us but p999 of 50us. Walk through the systematic approach to identify what's causing the tail: SMIs, NMIs, kernel threads, writeback, etc." — Alphagrep (Day 61, 67)
- "Implement an SPSC lock-free ring buffer with cache-line-padded head and tail indices. Explain why the producer needs a store-release on the tail and the consumer needs a load-acquire on the head." — Quantbox (Day 66)
- "You observe that your NUMA-local memory allocations occasionally spill to a remote node. How do you use numactl --membind, mbind(), and /proc/[pid]/numa_maps to diagnose and enforce locality?" — Quadeye (Day 63)
- "How do you measure cross-NUMA memory access latency using Intel Memory Latency Checker or a custom pointer-chasing benchmark? What latency difference do you expect between local and remote NUMA nodes?" — Quadeye (Day 63)
- "Design process isolation for running multiple trading strategies on a single server: dedicated cores, memory cgroups, cpusets, and network namespace separation. How do you prevent one strategy from impacting another's latency?" — NK Securities (Day 62, 68)
- "How do you use cgroups v2 to allocate CPU, memory, and I/O bandwidth across multiple trading strategies on a shared server? Explain the unified hierarchy and how cpu.max, memory.max, and io.latency work together." — WorldQuant (Day 68)
- "You're given a new Linux server for a trading application. Walk through your system tuning checklist from BIOS settings through kernel parameters to application-level configuration." — SIG (Day 68)
- "Explain how the Linux kernel's timer subsystem works: the timer wheel, hrtimers, and how timer interrupts interact with isolated cores running nohz_full. What is the minimum achievable timer resolution?" — DE Shaw (Day 62, 67)
- "Design an observability stack for monitoring tail latency in production trading infrastructure. How do you collect and aggregate p99/p999 latency metrics across hundreds of servers without adding measurement overhead?" — Point72 (Day 61, 68)
- "How would you tune an NVMe storage system for maximum IOPS with deterministic latency? Cover I/O scheduler selection (none vs mq-deadline), queue depth tuning, and interrupt affinity for NVMe queues." — Rubrik (Day 68)
- "Design a complete low-latency system setup: BIOS (disable C-states, HT, turbo boost), GRUB (isolcpus, nohz_full, rcu_nocbs), sysctl (vm.swappiness=0, transparent_hugepage=never), NIC (interrupt coalescing, RSS), and core assignment with NUMA awareness." — Akuna Capital (Day 62-64, 68)
- "From first principles, analyze all sources of non-determinism in a Linux system that could cause latency jitter: timer interrupts, scheduling, TLB flushes, cache invalidation, NUMA effects, SMIs. For each source, explain the mechanism and the mitigation." — Five Rings Capital (Day 61-62, 67-68)
- "Design a system tuning playbook for a large-scale containerized trading infrastructure. How do you apply BIOS, GRUB, sysctl, and cgroup settings consistently across hundreds of servers using configuration management?" — Squarepoint Capital (Day 68)
- "Explain how you would measure and reduce tail latency across a distributed containerized trading platform. What metrics do you collect at the OS level (scheduling, memory, I/O, network) and how do you correlate them across containers?" — Squarepoint Capital (Day 61, 68)
- "How does running trading applications in containers affect p99 latency compared to bare-metal? Identify every source of container overhead (namespace lookups, cgroup accounting, veth, overlay FS) and how to minimize each." — Squarepoint Capital (Day 61)
- "Walk through the complete BIOS and OS tuning for an ultra-low-latency trading server: disable C-states, disable hyper-threading, set fixed CPU frequency, configure isolcpus + nohz_full + rcu_nocbs, set IRQ affinity, reserve 1GB huge pages. What is the expected p99 scheduling latency after all tuning?" — Headlands Technologies (Day 62, 64, 68)
- "How do you verify that your isolated core is truly undisturbed? Walk through checking /proc/interrupts, /proc/softirqs, /proc/sched_debug, and perf sched for any residual activity on the core." — Headlands Technologies (Day 62, 68)
- "Design the memory layout for an FPGA-based trading system: FPGA DMA buffers (physically contiguous, 1GB huge pages), ring buffers between FPGA and CPU (cache-line aligned, NUMA-local), and strategy working memory. How do you ensure zero page faults at runtime?" — Headlands Technologies (Day 63-64, 66)
- "You're setting up a new trading server for a multi-venue infrastructure. Walk through your practical system tuning checklist from BIOS settings through to application-level configuration. Prioritize by ease of implementation vs latency impact." — Flow Traders (Day 68)
- "How would you monitor and alert on latency degradation across a fleet of trading servers connected to multiple exchanges? What OS-level metrics (context switches, page faults, interrupts per core) correlate most strongly with application latency?" — Flow Traders (Day 61, 68)
- "Explain how NUMA topology affects a multi-venue trading application where different threads handle different exchanges. How would you assign threads to cores and memory to NUMA nodes for optimal performance?" — Flow Traders (Day 63)
- "Design CPU and memory layout for a research computing cluster node: 2-socket NUMA server with 64 cores and 1TB RAM. You need to run 100+ parallel research simulations with fair resource sharing. How do you partition cores, memory, and I/O bandwidth?" — AQR Capital Management (Day 63-64, 68)
- "How would you tune a Linux server for maximum batch computing throughput rather than low latency? Compare the tuning goals (maximize utilization vs minimize jitter) and which parameters differ from HFT tuning." — AQR Capital Management (Day 68)
- "Explain how you would set up monitoring for a research computing cluster to detect performance regressions. What OS metrics (CPU utilization, memory pressure, I/O wait, context switch rate) would you track and alert on?" — AQR Capital Management (Day 61, 68)
- "Create a Linux system tuning checklist for a low-latency trading server. For each setting (BIOS, GRUB, sysctl, NIC), explain the latency impact and how to verify the setting is effective using perf and /proc." — QRT (Day 68)
- "How would you use eBPF to build a real-time latency monitoring dashboard that tracks scheduling latency, network receive latency, and memory allocation latency for a trading application — all without modifying the application?" — QRT (Day 61, 68)
- "Design a complete NIC-to-strategy data path for a low-latency trading system: NIC queue configuration (RSS, IRQ affinity), kernel bypass or tuned kernel networking, core pinning, lock-free ring buffer, NUMA-local memory. Justify each design choice with latency numbers." — QRT (Day 62-66, 68)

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
- "How would you use eBPF to trace huge page allocation failures in production? Write an eBPF program concept that attaches to the hugetlb_fault tracepoint and reports allocation latency." — Graviton (Day 70)
- "Explain how eBPF XDP programs can implement a fast-path packet filter before packets reach the kernel network stack. How does this compare to DPDK for simple accept/reject filtering?" — Graviton (Day 70)
- "You're using perf + eBPF to profile a trading application in production. How do you minimize the observer effect — what overhead does each approach add and how do you bound it?" — Alphagrep (Day 70)
- "Explain how cgroups v2 PSI (Pressure Stall Information) can provide early warning of resource contention. How would you set up PSI monitoring to detect memory pressure before it causes page faults on your trading process?" — WorldQuant (Day 72)
- "Design a container deployment for multiple trading strategies on one physical server. Cover: CPU pinning via cpuset cgroup, memory limits, network namespace for strategy isolation, and how to ensure container overhead doesn't add latency." — WorldQuant (Day 72, 74)
- "How do Linux capabilities and seccomp-bpf provide fine-grained security isolation for trading containers? What capabilities does a typical trading application actually need (CAP_NET_RAW, CAP_SYS_NICE, CAP_IPC_LOCK)?" — WorldQuant (Day 74)
- "Compare namespace-based isolation (containers) vs VM-based isolation (KVM) for running trading strategies. What are the latency and performance overheads of each?" — NK Securities (Day 69, 74)
- "How do you use ftrace to trace kernel function call graphs for your trading application? Walk through setting up function_graph tracer with per-CPU filtering to avoid overhead on non-isolated cores." — Quadeye (Day 70)
- "Explain how Linux containers use namespaces and cgroups for isolation. What are the six namespace types and what does each isolate? How do you verify isolation is effective?" — SIG (Day 72, 74)
- "Describe the eBPF verifier: what checks does it perform, what programs does it reject, and how does it guarantee that eBPF programs are safe to run in kernel context? What are the implications for expressiveness?" — DE Shaw (Day 70)
- "Design a container orchestration scheme for deploying trading applications with guaranteed resource isolation. How do you prevent noisy-neighbor problems using Kubernetes resource limits, CPU pinning, and NUMA-aware scheduling?" — Point72 (Day 72, 74)
- "How would you use eBPF to trace file system operations and identify I/O bottlenecks in a distributed storage system? Compare BCC tools (biolatency, ext4slower) with custom eBPF programs." — Rubrik (Day 70)
- "How do you use eBPF to measure scheduling latency on isolated cores without adding overhead to the hot path? Design an eBPF program that attaches to sched_switch and reports wakeup-to-running latency for specific PIDs." — Akuna Capital (Day 70)
- "From first principles, explain the design tradeoffs between a monolithic kernel (Linux), a microkernel (L4/seL4), and a unikernel (MirageOS). How do these architectures differ in syscall overhead, IPC cost, and security isolation?" — Five Rings Capital (Day 69)
- "Design a container orchestration strategy for deploying hundreds of trading strategies with resource isolation guarantees. How do cgroups v2, CPU pinning, memory limits, and network namespaces work together to prevent noisy-neighbor effects?" — Squarepoint Capital (Day 72, 74)
- "How would you use eBPF to monitor resource usage across a large fleet of containerized trading processes? Design probes that track CPU steal time, memory pressure (PSI), and cgroup throttling events." — Squarepoint Capital (Day 70, 72)
- "Compare Kubernetes CPU management policies (static vs none) for latency-sensitive trading containers. How does the kubelet's CPU manager interact with cgroup cpuset controllers and isolcpus?" — Squarepoint Capital (Day 72, 74)
- "Explain how you would configure a PREEMPT_RT kernel for ultra-low-latency trading. What does PREEMPT_RT change about interrupt handling (threaded IRQs), and how does this interact with isolcpus and SCHED_FIFO?" — Headlands Technologies (Day 67)
- "How does SR-IOV allow an FPGA or NIC to present virtual functions to userspace for direct hardware access? Explain the IOMMU's role in DMA remapping and how this enables safe kernel bypass." — Headlands Technologies (Day 69)
- "Design an eBPF-based monitoring system for an ultra-low-latency trading server that tracks scheduling latency, interrupt delivery, and memory allocation on isolated cores — with provably zero overhead on the hot path." — Headlands Technologies (Day 70)
- "How would you deploy and manage trading applications using containers across multiple venues? Explain the operational tradeoffs of container orchestration (Kubernetes, systemd-nspawn) for latency-sensitive trading workloads." — Flow Traders (Day 72, 74)
- "Explain Linux namespaces (PID, network, mount, user, UTS, IPC) and their overhead. For a multi-venue trading deployment, which namespaces provide useful isolation and which add unnecessary overhead?" — Flow Traders (Day 74)
- "How would you use eBPF tools (bpftrace, BCC) to diagnose a production latency regression on a trading server without restarting the application or adding instrumentation code?" — Flow Traders (Day 70)
- "How would you use eBPF and cgroups v2 PSI (Pressure Stall Information) to monitor resource contention across a research computing cluster? Design alerts for CPU pressure, memory pressure, and I/O pressure before they impact job throughput." — AQR Capital Management (Day 70, 72)
- "Design a container-based research computing platform where researchers submit jobs that run in isolated cgroups with fair CPU, memory, and I/O sharing. How do you handle resource overcommitment and priority scheduling?" — AQR Capital Management (Day 72, 74)
- "How does the performance overhead of virtualization (KVM with EPT) compare to container isolation (namespaces + cgroups) for running research workloads? When is the security benefit of full VM isolation worth the overhead?" — AQR Capital Management (Day 69)
- "How would you use eBPF to build a low-overhead latency tracer that attaches to scheduler, network, and memory allocation tracepoints? Explain how BPF maps aggregate data in-kernel to minimize userspace overhead." — QRT (Day 70)
- "Explain eBPF XDP programs for network monitoring. How would you use XDP to count packets per multicast group, measure inter-packet gap, and detect packet reordering — all before packets reach the kernel network stack?" — QRT (Day 70)
- "How do Spectre/Meltdown mitigations (KPTI, retpoline, IBRS/STIBP) affect system call latency and context switch overhead? How do you measure the impact on your trading application and selectively disable mitigations?" — QRT (Day 71)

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

### Graviton Research Capital

**Systems / Low-Latency**
1. "Walk through every step of setting up an isolated core for a trading hot path: boot parameters (isolcpus, nohz_full, rcu_nocbs), IRQ affinity, and runtime verification." (Phase 8 Day 62, 68)
2. "Explain the difference between isolcpus, nohz_full, and rcu_nocbs. Why do you need all three together for a truly isolated core?" (Phase 2 Day 14, 16 + Phase 8 Day 62)
3. "Compare explicit HugeTLB pages (hugetlbfs) vs Transparent Huge Pages. What are the failure modes of THP and why do HFT firms prefer explicit allocation?" (Phase 3 Day 22)
4. "Design a huge-page-backed ring buffer for market data: 1GB huge page reservation at boot, mmap with MAP_HUGETLB, cache-line-aligned head/tail, NUMA-local allocation." (Phase 8 Day 63-64, 66)
5. "You're running a SCHED_FIFO thread on an isolated core but still see scheduling jitter. Walk through every source of interruption and how to eliminate each." (Phase 2 Day 12, 14, 16)
6. "Compare PREEMPT_RT kernel vs standard kernel with SCHED_FIFO for trading workloads. When is the standard kernel with proper tuning sufficient?" (Phase 8 Day 67)
7. "How does DPDK's rte_mbuf pool use huge pages and per-core caches to achieve zero-allocation packet processing?" (Phase 7 Day 56)
8. "How does the hardware prefetcher detect streaming access patterns? Design a data layout for market data updates that maximizes spatial locality." (Phase 4 Day 28, 32)

### Alphagrep

**Systems / Linux Tuning**
1. "Compare CFS load balancing with manual CPU affinity. Why does the scheduler's load balancer work against latency-sensitive applications?" (Phase 2 Day 11, 14-15)
2. "Explain SCHED_DEADLINE and its CBS algorithm. How does it differ from SCHED_FIFO for guaranteeing latency bounds?" (Phase 2 Day 12)
3. "Your trading application uses malloc but has high TLB miss rates. Walk through moving to huge-page-backed memory without changing application code." (Phase 3 Day 21-22)
4. "How does the Linux buddy allocator work? What is memory compaction and why can it cause latency spikes when requesting huge pages?" (Phase 3 Day 21)
5. "Compare recv(), recvmmsg(), AF_XDP, and DPDK for receiving UDP market data. What are the approximate latency numbers for each?" (Phase 7 Day 51-53, 56-57)
6. "Create a Linux system tuning checklist for a new trading server: BIOS settings, GRUB parameters, sysctl tunables, NIC configuration. Prioritize by latency impact." (Phase 8 Day 68)
7. "Walk through using perf record -e cache-misses to profile a trading application. How do you go from counters to identifying the exact cache-miss-causing struct field?" (Phase 4 Day 34)

### Quantbox Research

**Low-Level Systems / Lock-Free Programming**
1. "Implement a lock-free MPSC queue using CAS operations. How does the ABA problem manifest and how do tagged pointers prevent it?" (Phase 5 Day 35, 41)
2. "Explain acquire, release, and sequentially consistent memory orderings. Write a producer-consumer protocol using only acquire/release and prove correctness on x86 and ARM." (Phase 5 Day 40)
3. "What is a seqlock? Implement one for a market data snapshot (bid, ask, timestamp) with one writer and many non-blocking readers." (Phase 5 Day 38, 40-41)
4. "Explain memory fences on x86: mfence, lfence, sfence. When would you need an explicit fence given x86's TSO memory model?" (Phase 4 Day 33)
5. "Implement an SPSC lock-free ring buffer with cache-line-padded indices. Why does the producer need store-release and the consumer need load-acquire?" (Phase 8 Day 66)
6. "How does mmap with MAP_SHARED enable zero-copy IPC between processes? What synchronization is needed to avoid torn reads?" (Phase 3 Day 23)
7. "Explain epoch-based reclamation for lock-free data structures. How does it compare to hazard pointers?" (Phase 5 Day 41)

### Quadeye

**CPU Cache / NUMA / Latency Profiling**
1. "You have a struct with 'last_price' and 'sequence_number' updated by different threads. Explain exactly how false sharing occurs and how aligned(64) fixes it." (Phase 4 Day 29)
2. "Compare L1 (1ns), L2 (4ns), L3 (12ns), and remote NUMA L3 (40ns) access latency. How do you use perf stat to distinguish local from remote cache hits?" (Phase 4 Day 27, 34)
3. "Explain NUMA memory allocation policies: local, bind, interleave, preferred. When would you use mbind() with MPOL_BIND vs numactl --membind?" (Phase 3 Day 24)
4. "You run numastat and see significant 'other_node' allocations. What does this mean for latency and how do you fix the memory placement?" (Phase 3 Day 24)
5. "You observe variable latency in your multicast receiver. How would you use hardware timestamps (SO_TIMESTAMPING) to separate NIC queuing, kernel processing, and application delay?" (Phase 7 Day 59)
6. "How do you use ftrace function_graph tracer with per-CPU filtering to trace kernel call graphs without impacting isolated cores?" (Phase 9 Day 70)
7. "How do you measure cross-NUMA memory access latency using pointer-chasing benchmarks? What latency difference do you expect between local and remote NUMA nodes?" (Phase 8 Day 63)
8. "How do you use perf c2c (cache-to-cache) to detect false sharing? What does the HITM column mean?" (Phase 4 Day 29, 34)

### NK Securities

**Linux Performance Tuning / Process Isolation / IPC**
1. "Compare pipe, Unix domain socket, and POSIX shared memory for IPC between a feed handler and strategy process. Measure latency and explain why shared memory wins." (Phase 6 Day 50)
2. "Design a shared memory ring buffer backed by /dev/shm with huge pages for inter-process market data passing. How do you coordinate producer/consumer without syscalls in the hot path?" (Phase 6 Day 50)
3. "How do per-CPU data structures avoid synchronization overhead? Give an example of a per-CPU counter and explain why it needs no atomic operations." (Phase 5 Day 41)
4. "Explain process isolation mechanisms in Linux: separate address spaces, file descriptor tables, signal handlers. Where are the gaps?" (Phase 1 Day 3)
5. "What is the cpuset cgroup controller? How does it differ from taskset for isolating a group of trading processes?" (Phase 2 Day 14)
6. "Design process isolation for multiple strategies on one server: dedicated cores, memory cgroups, cpusets, network namespace separation." (Phase 8 Day 62, 68)
7. "How do you use ethtool -S to diagnose NIC-level packet drops (rx_missed_errors, rx_fifo_errors)?" (Phase 7 Day 60)
8. "Compare namespace-based isolation (containers) vs VM-based isolation (KVM) for running trading strategies. What are the latency overheads?" (Phase 9 Day 69, 74)

### WorldQuant

**Container Isolation / cgroups / Resource Management**
1. "How do cgroups v2 cpu.max, memory.max, and io.latency work together to allocate resources across multiple trading strategies on a shared server?" (Phase 8 Day 68 + Phase 9 Day 72)
2. "Design a container deployment for multiple trading strategies: CPU pinning via cpuset cgroup, memory limits, network namespace isolation, and minimizing container overhead." (Phase 9 Day 72, 74)
3. "How do Linux capabilities and seccomp-bpf provide fine-grained security isolation? What capabilities does a trading application actually need (CAP_NET_RAW, CAP_SYS_NICE, CAP_IPC_LOCK)?" (Phase 9 Day 74)
4. "Explain how cgroups v2 PSI (Pressure Stall Information) provides early warning of resource contention. How would you set up PSI monitoring before it causes page faults?" (Phase 9 Day 72)
5. "How do cgroups v2 differ from v1? What improvements does unified hierarchy bring for resource isolation in a multi-strategy deployment?" (Phase 9 Day 72)
6. "Explain how memory cgroups v2 enforce limits. What happens when a cgroup hits memory.max — does the OOM killer target individual processes or the entire cgroup?" (Phase 3 Day 26)
7. "How do Linux namespaces extend traditional process isolation? Compare PID namespace isolation with traditional fork() for running multiple strategy instances." (Phase 1 Day 8)
8. "In a distributed trading system with components on multiple servers, how do you ensure time synchronization using PTP (IEEE 1588)?" (Phase 7 Day 59)

### SIG (Susquehanna International Group)

**Linux Fundamentals / Practical Systems Knowledge**
1. "Explain the boot process on Linux from BIOS/UEFI through kernel initialization to systemd. How would you troubleshoot a server that hangs during early boot?" (Phase 1 Day 7)
2. "Walk through what happens when you call write() on a file descriptor, from VFS through the filesystem to the block layer." (Phase 6 Day 43, 48)
3. "Explain the Linux process states (R, S, D, Z, T). What causes a process to enter uninterruptible sleep (D state) and how do you diagnose a system with many D-state processes?" (Phase 2 Day 9)
4. "How does pthread_mutex_lock work under the hood? When does it avoid the kernel and when does it enter the futex slow path?" (Phase 5 Day 37)
5. "Walk through how the buddy allocator and slab allocator manage physical memory. How do you diagnose fragmentation using /proc/buddyinfo?" (Phase 3 Day 21)
6. "Explain TCP connection establishment from the kernel's perspective: SYN queue, accept queue, and backlog management. How do you diagnose connection drops?" (Phase 7 Day 52)
7. "How do Linux containers use namespaces and cgroups for isolation? What are the six namespace types and what does each isolate?" (Phase 9 Day 72, 74)

### DE Shaw

**Advanced OS Internals / Kernel Data Structures**
1. "Describe the x86-64 four-level page table structure in detail: PGD, PUD, PMD, PTE. How does the kernel's direct mapping (PAGE_OFFSET) avoid page walks for kernel addresses?" (Phase 3 Day 18)
2. "Describe the Linux kernel's RCU implementation: grace period detection, quiescent states, and call_rcu() deferred reclamation. What kernel data structures support this?" (Phase 5 Day 39)
3. "Derive the optimal time quantum for Round Robin scheduling. How does CFS dynamically adjust its scheduling period based on the number of runnable tasks?" (Phase 2 Day 10-11)
4. "Describe directory-based cache coherence protocols and how they differ from snooping-based MESI. At what core count does a system switch between them?" (Phase 4 Day 30)
5. "Describe the Linux block I/O multiqueue architecture (blk-mq). How do hardware dispatch queues map to software queues for NVMe devices?" (Phase 6 Day 44)
6. "Describe the sk_buff data structure in the Linux network stack. How does it avoid copying packet data across protocol layers?" (Phase 7 Day 51)
7. "Explain the eBPF verifier: what checks does it perform and how does it guarantee that eBPF programs are safe to run in kernel context?" (Phase 9 Day 70)
8. "Explain how the Linux kernel's timer subsystem works: timer wheel, hrtimers, and their interaction with nohz_full on isolated cores." (Phase 8 Day 62, 67)

### Point72

**Infrastructure Reliability / Monitoring / Observability**
1. "How would you monitor a fleet of production Linux servers for process health? Describe the key /proc entries and signals for detecting hung or zombie processes." (Phase 1 Day 3, 8)
2. "How would you use cgroup CPU controllers to ensure monitoring agents don't steal CPU from critical applications? Compare cpu.weight vs cpu.max in cgroups v2." (Phase 2 Day 14)
3. "How do you set up memory cgroups to isolate applications and prevent cascade OOM across the system? Describe the monitoring hooks you'd put in place." (Phase 3 Day 26)
4. "How would you set up continuous cache performance monitoring using perf counters? What thresholds would trigger alerts for degraded performance?" (Phase 4 Day 34)
5. "How would you monitor lock contention in production? Compare /proc/lock_stat, perf lock, and eBPF-based approaches for identifying bottlenecks." (Phase 5 Day 37, 42)
6. "Design an I/O monitoring system that tracks per-application I/O latency using /proc/diskstats and eBPF to detect regressions before they impact production." (Phase 6 Day 44, 48)
7. "Design an observability stack for monitoring tail latency across hundreds of servers without adding measurement overhead to the applications being monitored." (Phase 8 Day 61, 68)
8. "Design a container orchestration scheme with guaranteed resource isolation. How do you prevent noisy-neighbor problems using CPU pinning, memory limits, and NUMA-aware scheduling?" (Phase 9 Day 72, 74)

### Rubrik

**File Systems / Storage Stack / Snapshots / Copy-on-Write**
1. "Explain the VFS abstraction layer and how Linux treats 'everything as a file.' How does this apply to /proc, /sys, and device nodes?" (Phase 1 Day 8)
2. "Explain copy-on-write semantics in detail: kernel implementation at the page table level and filesystem-level COW in btrfs/LVM snapshots." (Phase 3 Day 20)
3. "Compare ext4, XFS, and btrfs for a backup storage system. How does ext4 journaling differ from btrfs's copy-on-write model? What are the implications for snapshots and crash recovery?" (Phase 6 Day 48)
4. "How does a btrfs or ZFS snapshot work at the OS level? Explain the COW B-tree structure and why snapshots achieve O(1) creation time. What is the I/O overhead of maintaining multiple snapshots?" (Phase 6 Day 48)
5. "How does the page cache interact with the storage I/O path? Explain readahead heuristics and eviction policies for sequential vs random workloads." (Phase 4 Day 27, 32)
6. "How does the I/O scheduler interact with process scheduling? Walk through the state transitions when a process issues a blocking read." (Phase 2 Day 9, 13)
7. "Explain how copy-on-write and reference counting interact in btrfs. How does the kernel ensure consistency when multiple snapshots share the same data blocks?" (Phase 5 Day 35, 38)
8. "How would you use eBPF to trace filesystem operations and identify I/O bottlenecks? Compare BCC tools (biolatency, ext4slower) with custom eBPF programs." (Phase 9 Day 70)

### Akuna Capital

**CPU Isolation / NUMA / Low-Latency OS Tuning**
1. "How does interrupt affinity (smp_affinity) interact with CPU isolation? Walk through setting up a core where no interrupts are delivered." (Phase 1 Day 6, 8)
2. "Configure a system for minimum scheduling jitter: isolcpus, nohz_full, rcu_nocbs, SCHED_FIFO. What is the achievable worst-case scheduling latency after all tuning?" (Phase 2 Day 12, 14, 16)
3. "Configure huge pages for a latency-sensitive application: 1GB pages at boot, mmap with MAP_HUGETLB | MAP_POPULATE | MAP_LOCKED. What is the TLB coverage improvement over 4KB pages?" (Phase 3 Day 22, 24)
4. "Design a struct layout for market data that avoids false sharing and maximizes L1 cache residency using aligned attributes and hot/cold field separation." (Phase 4 Day 28-29)
5. "Compare the latency of spinlock with backoff, futex-based mutex, lock-free CAS loop, and seqlock for read-heavy data. When is each appropriate and what are the worst-case latencies?" (Phase 5 Day 36-38, 41)
6. "Design an I/O path for trade logging that adds zero latency to the hot path using io_uring with pre-registered buffers and a dedicated logging core." (Phase 6 Day 46-47)
7. "Compare UDP receive latency via standard recv(), busy-polling (SO_BUSY_POLL), AF_XDP, and DPDK. What are the kernel interactions at each level?" (Phase 7 Day 51, 56-57)
8. "Design a complete low-latency system: BIOS (C-states, HT, turbo boost), GRUB (isolcpus, nohz_full, rcu_nocbs), sysctl, NIC tuning, core assignment with NUMA awareness. Prioritize mitigations by latency impact." (Phase 8 Day 62-64, 68)

### Five Rings Capital

**Deep Fundamentals / First-Principles Reasoning**
1. "From first principles, explain why operating systems need protection rings. What would go wrong if all code ran in Ring 0? Design the minimal set of OS abstractions needed to safely multiplex hardware." (Phase 1 Day 1-2)
2. "Explain how the CFS red-black tree works from first principles: O(log n) insertion, vruntime calculation, and behavior when a sleeping task wakes up with a stale vruntime." (Phase 2 Day 11)
3. "From first principles, explain why virtual memory exists. Walk through a complete x86-64 page table walk including CR3, each translation level, and the exact memory access count. How do TLBs make this tractable?" (Phase 3 Day 17-19)
4. "From first principles, explain why CPU caches exist and derive the key design parameters: line size, associativity, and capacity. What tradeoffs does a cache designer face between hit rate, access latency, and area?" (Phase 4 Day 27-28)
5. "Derive from first principles why memory barriers are needed on modern CPUs. Starting from store buffers and invalidation queues, prove that a simple flag-based protocol breaks without barriers." (Phase 5 Day 40)
6. "From first principles, explain why the VFS abstraction exists. How does the kernel route a read() call to the filesystem, and what are the costs of this indirection?" (Phase 6 Day 43)
7. "Trace the complete journey of a network packet from NIC PHY layer through DMA, driver, kernel stack, to application. At each stage, explain the data structures and where copies occur." (Phase 7 Day 51, 56)
8. "From first principles, analyze all sources of non-determinism in Linux: timer interrupts, scheduling, TLB flushes, cache invalidation, NUMA effects, SMIs. For each, explain the mechanism and mitigation." (Phase 8 Day 61-62, 67-68)

### Squarepoint Capital

**Linux Infrastructure / Container Orchestration / Resource Isolation**
1. "How do Linux cgroups v2 provide resource isolation for containerized trading strategies? Walk through cpu.max, memory.max, and io.latency and how they interact." (Phase 1 Day 8 + Phase 9 Day 72)
2. "Design a container orchestration strategy for deploying hundreds of trading strategies on shared infrastructure. How do you prevent noisy-neighbor effects using cgroups, cpusets, and memory limits?" (Phase 9 Day 72, 74)
3. "Explain how container networking (veth pairs, bridge, macvlan, SR-IOV passthrough) adds latency. When would you use each approach for a trading platform?" (Phase 7 Day 53, 60 + Phase 9 Day 69)
4. "How does running trading applications in containers affect p99 latency vs bare-metal? Identify every source of overhead: namespace lookups, cgroup accounting, veth, overlay FS." (Phase 8 Day 61)
5. "Design a memory isolation scheme using cgroups for a multi-tenant trading infrastructure. How do you prevent one container's memory pressure from triggering page reclaim that affects other containers?" (Phase 3 Day 26)
6. "How would you use eBPF to monitor resource usage and latency across a large fleet of containerized trading processes without adding overhead to the hot path?" (Phase 9 Day 70)
7. "Explain how you would design a cpuset hierarchy for running dozens of containerized strategies on a multi-socket NUMA server. How do you prevent cross-container scheduling interference?" (Phase 2 Day 14-15 + Phase 8 Day 62)

### Headlands Technologies

**Ultra-Low-Latency OS Tuning / CPU Isolation / FPGA Integration**
1. "Configure a core for absolute minimum scheduling jitter: isolcpus, nohz_full, rcu_nocbs, SCHED_FIFO, IRQ affinity, disable timer ticks. What is the achievable worst-case scheduling latency?" (Phase 2 Day 12, 14, 16 + Phase 8 Day 62)
2. "Walk through the complete BIOS and OS tuning for an ultra-low-latency server: disable C-states, disable HT, fixed CPU frequency, isolcpus, nohz_full, rcu_nocbs, 1GB huge pages, IRQ affinity." (Phase 8 Day 68)
3. "Explain how FPGA DMA transfers interact with the Linux memory subsystem. How do you allocate contiguous physical memory (CMA) for DMA buffers and ensure the kernel never reclaims those pages?" (Phase 3 Day 22-23 + Phase 6 Day 46)
4. "How does NIC interrupt coalescing (ethtool -C rx-usecs) affect tail latency? For ultra-low-latency, should you disable coalescing entirely or use adaptive coalescing?" (Phase 7 Day 60)
5. "Design a lock-free SPSC ring buffer for passing FPGA-received market data to a CPU strategy thread. What memory barriers are needed given DMA writes and CPU reads on the same memory?" (Phase 5 Day 40-41 + Phase 8 Day 66)
6. "Configure 1GB huge pages for a trading application: GRUB reservation, /proc/meminfo verification, mmap with MAP_HUGETLB | MAP_POPULATE | MAP_LOCKED, NUMA-local allocation. What is the TLB coverage improvement?" (Phase 3 Day 22, 24 + Phase 8 Day 64)
7. "How does SR-IOV allow an FPGA or NIC to present virtual functions for direct userspace hardware access? Explain the IOMMU's role in DMA remapping for safe kernel bypass." (Phase 9 Day 69)
8. "Explain how PREEMPT_RT changes interrupt handling (threaded IRQs) and how this interacts with isolcpus and SCHED_FIFO for deterministic worst-case latency." (Phase 8 Day 67)

### Flow Traders

**Linux System Administration / Multi-Venue Infrastructure / Practical OS Tuning**
1. "You're setting up market data feeds from multiple exchanges. Walk through the Linux networking setup: bonding/teaming, VLAN configuration, multicast joining (IGMP), and per-venue socket buffer tuning." (Phase 7 Day 53, 60)
2. "How would you diagnose a latency regression on a production trading server? Walk through your debugging approach using perf, strace, /proc, and dmesg — in what order and why." (Phase 4 Day 34 + Phase 8 Day 61, 68)
3. "Walk through debugging a scheduling latency issue: chrt, perf sched, /proc/sched_debug. How do you distinguish scheduler jitter from other latency sources (memory, I/O, network)?" (Phase 2 Day 13, 16)
4. "How would you manage and monitor a fleet of Linux trading servers across multiple venues? What OS metrics (context switches, page faults, interrupts, network drops) correlate with application latency?" (Phase 1 Day 8 + Phase 8 Day 68)
5. "Explain practical memory management for production trading: configuring huge pages, mlockall(), monitoring RSS, diagnosing memory leaks with /proc/[pid]/smaps." (Phase 3 Day 20, 22)
6. "Design an IPC scheme for a multi-venue setup: market data from N exchanges needs to reach M strategy processes with minimal latency. Compare shared memory, Unix domain sockets, and eventfd." (Phase 6 Day 50)
7. "Compare the operational complexity of DPDK vs AF_XDP vs tuned kernel networking for a multi-venue trading infrastructure. When does kernel bypass complexity outweigh the latency benefit?" (Phase 7 Day 56-57)

### AQR Capital Management

**Research Computing / Batch Scheduling / Large Dataset I/O / Parallel Computing**
1. "Design CPU and memory layout for a research computing cluster node: 2-socket NUMA, 64 cores, 1TB RAM. You need to run 100+ parallel simulations with fair resource sharing. How do you partition resources?" (Phase 8 Day 63-64, 68)
2. "How would you design an I/O-optimized pipeline for loading terabyte-scale datasets? Compare mmap with MAP_POPULATE, O_DIRECT with fadvise, and buffered I/O with readahead tuning." (Phase 6 Day 45-46)
3. "How would you design a batch scheduling system for research jobs that fairly share a cluster? Compare CFS nice values, cgroup cpu.weight, and external schedulers like SLURM." (Phase 2 Day 10-11, 14)
4. "Explain NUMA memory allocation strategies for parallel research workloads processing large datasets. How does data placement affect throughput of data-parallel simulations?" (Phase 3 Day 24 + Phase 8 Day 63)
5. "Design a container-based research computing platform where researchers submit jobs in isolated cgroups with fair CPU, memory, and I/O sharing. How do you handle overcommitment?" (Phase 9 Day 72, 74)
6. "How does lock contention scale with the number of parallel workers? Explain why per-thread data structures and reduction trees are essential for scaling research workloads beyond 32+ cores." (Phase 5 Day 36, 41)
7. "How would you use cgroups v2 PSI (Pressure Stall Information) to monitor resource contention across a research cluster? Design alerts for CPU, memory, and I/O pressure before they impact job throughput." (Phase 9 Day 72)

### QRT (Qube Research & Technologies)

**Low-Latency OS Tuning / Kernel Bypass / eBPF Monitoring / CPU Pinning**
1. "Create a Linux system tuning checklist for a low-latency trading server. For each setting (BIOS, GRUB, sysctl, NIC), explain the latency impact and how to verify effectiveness using perf and /proc." (Phase 8 Day 68)
2. "How would you use eBPF to build a low-overhead latency monitoring dashboard tracking scheduling latency, network receive latency, and memory allocation — without modifying the application?" (Phase 9 Day 70 + Phase 8 Day 61)
3. "Trace a UDP multicast packet from NIC to userspace, then explain how DPDK and AF_XDP shortcut this path. What is the approximate latency savings at each eliminated step?" (Phase 7 Day 51, 56-57)
4. "How would you use CPU pinning (taskset, cpuset) combined with SCHED_FIFO and eBPF scheduling tracepoints to achieve and verify deterministic latency for a trading thread?" (Phase 2 Day 12, 14 + Phase 9 Day 70)
5. "Explain how kernel bypass memory management works: DPDK huge-page pools, rte_mbuf caches, and how these bypass the kernel's page allocator. What happens to the kernel's view of that memory?" (Phase 3 Day 22 + Phase 7 Day 56)
6. "Design an eBPF XDP program that filters multicast traffic, counts packets per group, measures inter-packet gap, and detects reordering — all before packets reach the kernel stack." (Phase 9 Day 70)
7. "How do Spectre/Meltdown mitigations (KPTI, retpoline, IBRS) affect syscall and context switch latency? How do you measure the impact and selectively disable mitigations for a trading server?" (Phase 9 Day 71)
8. "How would you use perf mem and perf c2c to profile memory access patterns and detect false sharing in a multi-threaded trading application? Walk through the workflow from counters to root cause." (Phase 4 Day 29, 34)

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

**Files**: `bonus/content/bonus_NN_topic.py` + `bonus/exercises/exercise_bonus_NN.py`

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
