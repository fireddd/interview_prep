# Interview Questions — phase1_foundations

_Operating Systems curriculum. Firm-attributed questions for this phase, extracted from `SCHEDULE.md`. Day numbers point to the content/exercise file that prepares you for each question._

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

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium (DE Shaw campus / Foresight blogs are especially rich) / LeetCode-discuss / Glassdoor / GeeksforGeeks. DE Shaw and the HFT firms probe OS/systems fundamentals hard; the follow-up "twist" is the point. `↳ Src:` links point to the source Medium article._

- "How does a C program run end to end — from #include and the preprocessor, through the linker and loader, to memory layout (stack vs heap), I/O handling, and system calls? Where do storage classes and general-purpose registers fit in?" — DE Shaw (Day 1-2, 5)
  - ↳ Twist: they want the complete execution model, not a definition — compile→link→load→run, and where the OS enters at each step.
- "How do Chrome tabs work in terms of thread and process communication?" — DE Shaw (Day 3)
  - ↳ Twist: process-per-tab (site isolation) → IPC between renderer and browser processes; why isolate at all (a crashed/compromised tab shouldn't take down the browser)?
- "Multithreading vs multiprocessing — when is each right? How does a thread pool work, and what is thread affinity (CPU pinning)? Tie it back to user mode vs kernel mode, interrupts, and system calls." — DE Shaw (Day 3-4, 5)
  - ↳ Twist: rapid-fire breadth check — expect a follow-up chain drilling into any term you name.
  - ↳ Src: [How I got Internship 2021 at DE Shaw — Harshit Verma](https://medium.com/@hverma1/how-i-got-internship-2021-at-de-shaw-fec5d7e5ed41)
  - ↳ Src: [CDC Internship — DE Shaw — Jothi Prakash](https://medium.com/@suryan535/cdc-internship-de-shaw-9597bae7eb56)
- "Explain cycle stealing in DMA — how a DMA controller accesses RAM over the bus without interrupting the CPU, and how it differs from burst-mode transfer." — DE Shaw (Day 6)
  - ↳ Twist: contrast with programmed I/O / interrupt-driven I/O and explain why cycle stealing minimizes CPU stalls.
- "In big shopping websites like Amazon and Flipkart lot of requests are sent at every moment, if we follow a general synchronous approach(queue) then it would take a lot of time to process every order. Then what will be the solution to solve this issue?" — DE Shaw (Day 3-4)
  - ↳ Twist: they want thread pools — a bounded pool of worker threads pulling from a task queue so requests are handled concurrently instead of one-at-a-time; be ready to sketch the pool + queue and cite a real implementation.
  - ↳ Src: [How I got Internship 2021 at DE Shaw — Harshit Verma](https://medium.com/@hverma1/how-i-got-internship-2021-at-de-shaw-fec5d7e5ed41)
- "What is a thread and what is a process?" (deep dive) — then heap vs stack memory. — DE Shaw (Day 3)
  - ↳ Twist: expect the follow-up chain — address-space sharing, what each thread owns (stack, registers) vs shares (heap, code/data), and where heap vs stack sit in the process image.
  - ↳ Src: [How I got Internship 2021 at DE Shaw — Harshit Verma](https://medium.com/@hverma1/how-i-got-internship-2021-at-de-shaw-fec5d7e5ed41)
  - ↳ Src: [CDC Internship — DE Shaw — Jothi Prakash](https://medium.com/@suryan535/cdc-internship-de-shaw-9597bae7eb56)
- "What is concurrency? How is it different from parallelism? What hardware is needed for parallelism?" — DE Shaw (Day 3-4)
  - ↳ Twist: concurrency = interleaved progress on one core (context switching); parallelism needs multiple cores / execution units actually running at once — say the hardware part explicitly.
  - ↳ Src: [How I got Internship 2021 at DE Shaw — Harshit Verma](https://medium.com/@hverma1/how-i-got-internship-2021-at-de-shaw-fec5d7e5ed41)
