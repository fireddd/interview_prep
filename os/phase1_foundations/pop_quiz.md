# Pop Quiz — Operating Systems, Phase 1: Foundations

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a concept's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech syscalls`

<!-- FORMAT: `## Concept — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Concept` + number. -->

## The OS: Kernel vs User Mode — `day_01_what_is_an_os.py`
1. What are the two fundamental jobs of an operating system?
2. What enforces the kernel/user boundary, and what can Ring 0 do that Ring 3 cannot?
3. What happens when a Ring 3 process executes a privileged instruction like `HLT` or writes a control register?
4. Why is the kernel mapped into every process's address space, and what did Meltdown/KPTI change?
5. Monolithic vs microkernel — the core trade-off, and where does each land on speed vs fault isolation?
6. x86 has four privilege rings; why do most OSes use only Ring 0 and Ring 3?
7. What is a system call, and roughly what does it cost vs a plain function call?
8. Why does HFT use kernel bypass, and what does it remove from the path?

## CPU Architecture — `day_02_cpu_architecture.py`
1. How many general-purpose registers does x86-64 have, and why does register pressure matter in hot loops?
2. What's the performance formula, and why do firms care about microarchitecture, not just GHz?
3. Can IPC exceed 1.0? How, and what limits it in practice?
4. Name the three types of pipeline hazards, and the cost of a branch misprediction.
5. When should you reach for branchless code (CMOV), and when is a normal branch fine?
6. Give the rough latency ladder: registers, L1, L2, L3, DRAM — and the cache line size.
7. What is false sharing, what does it cost, and how do you fix it?
8. Why is sequential memory access faster than random?

## Processes — `day_03_processes.py`
1. What is the difference between a program and a process?
2. Describe the `fork()` + `exec()` model, and why does Unix separate them instead of one `CreateProcess()` call?
3. What is Copy-on-Write, and why does it make `fork()` cheap for the fork-then-exec pattern?
4. Name the process states R/S/D/T/Z, and which one cannot be killed even with SIGKILL?
5. What is a zombie process, why is it harmful, and how do you avoid zombies?
6. Zombie vs orphan — the difference, and who reaps orphans?
7. What lives in a PCB (`task_struct`), and what are the direct vs indirect costs of a context switch?
8. When would you choose processes over threads in a latency-sensitive system?

## Threads — `day_04_threads.py`
1. What does a thread share with the rest of its process, and what is private per-thread?
2. Compare the 1:1, M:1, and M:N threading models, and why does Linux use 1:1?
3. What threading model does Go use, and why is it a concern for HFT hot paths?
4. Thread stack vs shared heap — why does the distinction matter for correctness?
5. What is thread-local storage, and when would you use it?
6. What is a race condition, and does Python's GIL make your code thread-safe?
7. Threads vs processes — roughly how much cheaper is thread creation, and why?
8. Why are HFT threads pinned to specific cores, and what problems does pinning solve?

## System Calls — `day_05_system_calls.py`
1. Walk the x86-64 syscall path: how does the kernel know which handler to run?
2. `INT 0x80` vs the `SYSCALL` instruction — why is `SYSCALL` faster?
3. What is the vDSO, which calls use it, and what's the latency win vs a real syscall?
4. 100,000 single-byte `write()`s vs one 100,000-byte `write()` — what's the difference and why?
5. Library call vs system call — why is `printf()` not itself a syscall?
6. Why do HFT systems busy-poll instead of blocking in `epoll_wait()`/`poll()`?
7. How does HFT eliminate syscalls from the hot path? Name the techniques.
8. What is io_uring, and what does it buy you?

## Interrupts & Traps — `day_06_interrupts.py`
1. What is the difference between an interrupt and a trap?
2. What is the IDT, and what's the difference between an interrupt gate and a trap gate?
3. Top-half vs bottom-half processing — why the split, and what are Linux's bottom-half mechanisms?
4. Why can't you sleep in a hardware interrupt handler?
5. What is interrupt coalescing, what's the trade-off, and when does HFT disable it?
6. What is NAPI and what problem does it solve?
7. How do you minimize interrupt interference on trading cores? Give the full stack.
8. In what sense are signals the userspace analog of hardware interrupts?

## Boot Process & Init — `day_07_boot_process.py`
1. Walk the boot sequence from power-on to shell.
2. BIOS vs UEFI — the key differences?
3. What does `start_kernel()` set up, and what is PID 1?
4. Name the HFT-critical kernel boot parameters and what each does.
5. What is the `idle=poll` caveat that interviewers like to hear?
6. What is initramfs, and why not just compile all drivers into the kernel? What do HFT systems do?
7. SysVinit vs systemd — the difference?
8. How would you optimize boot time for a trading server?

## OS Abstractions — `day_08_os_abstractions.py`
1. What does "everything is a file" mean, and what are its advantages and limitations?
2. What is the VFS layer, and what does it route?
3. What is `/proc`, and what actually happens when you read `/proc/meminfo`?
4. What is the file-descriptor table, how are new fds allocated, and what does `fork()` do to it?
5. What happens when a process runs out of file descriptors — EMFILE vs ENFILE?
6. What are Linux namespaces, and how do they differ from VMs?
7. What is the latency cost of a network namespace, and what does HFT do about it?
8. What is `/sys` used for, and why does it matter for HFT?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## The OS: Kernel vs User Mode
1. ABSTRACTION (hide hardware complexity behind uniform interfaces — `write()` works the same on an SSD, disk, or network block device) and MULTIPLEXING (arbitrate shared resources — CPU, memory, I/O — among competing processes while enforcing isolation). The scheduler multiplexes the CPU, the VMM multiplexes memory via page tables, the I/O subsystem multiplexes devices.
2. The CPU itself (via the MMU + privilege checks on every instruction). Ring 0 (kernel) has full access to all instructions, physical memory, and devices; Ring 3 (user) cannot execute privileged instructions (IN/OUT, HLT, MOV CR3), cannot touch physical memory or I/O ports directly, and runs in a virtual address space. The CPL is stored in the low 2 bits of the CS register.
3. The CPU raises a General Protection Fault (#GP, vector 13). The kernel's handler typically delivers SIGILL or SIGSEGV and terminates the process. This is hardware enforcement — the CPU checks CPL against the descriptor's DPL before executing any privileged op.
4. Performance: on a syscall the CPU switches Ring 3→0 but does NOT switch page tables (CR3), so no TLB flush / CR3 reload — the kernel is already mapped in the upper half. Meltdown (2018) forced KPTI/KAISER, which UNMAPS kernel pages from userspace, adding a CR3 switch per syscall (~5–30% overhead) — which made kernel bypass even more attractive for HFT.
5. Monolithic (Linux): everything in Ring 0, one address space — fast (direct calls, no IPC) but a buggy driver crashes the whole kernel and the TCB is huge. Microkernel (QNX, seL4): drivers/services run as isolated userspace servers talking via IPC — fault isolation and a small, formally-verifiable TCB, but 2–10x slower for I/O due to IPC/context switches. Monolithic = speed; microkernel = isolation.
6. Rings 1 and 2 were meant for a layered driver model that never caught on. Using just Ring 0/Ring 3 simplifies the OS, and hardware virtualization (VT-x, Ring -1) later gave a better isolation mechanism than intermediate rings.
7. A syscall is the only legal way for userspace to request kernel services; it triggers a Ring 3→0→3 transition. It costs ~100–800ns (roughly 300–800 with KPTI) vs ~2–5ns for a same-ring function call — roughly a 100x overhead.
8. Even a perfectly optimized kernel path needs at least one syscall (recv) per message (~200–800ns), the interrupt-driven model adds jitter, and the kernel must handle the general case (fairness, security). Kernel bypass (DPDK, Solarflare OpenOnload, Mellanox VMA) DMAs NIC data directly into userspace and polls a ring buffer — eliminating syscalls, interrupts, and context switches from the hot path (~10us → ~1us per packet).

## CPU Architecture
1. 16 GP registers (RAX–R15). More registers = fewer stack spills; the jump from x86's 8 to x86-64's 16 measurably helped register-heavy code. In hot loops, register pressure forces spills to the stack, adding latency.
2. Performance = IPC × clock frequency. A 3.0 GHz / IPC-5.0 CPU (15B instr/s) can beat a 4.0 GHz / IPC-3.5 CPU (14B instr/s), so the microarchitecture (pipeline width, cache, branch prediction) matters more than raw GHz.
3. Yes — superscalar CPUs have multiple execution units and dispatch/retire several instructions per cycle (modern x86 hits IPC 3–6 on integer code). It requires independent instructions, no data dependencies, good branch prediction, and no cache misses. In practice IPC is limited by data dependencies, branch mispredictions, cache misses, and limited ILP.
4. DATA (RAW solved by forwarding; WAR/WAW by register renaming), CONTROL (branches — a misprediction flushes the pipeline, ~15–20 cycles ≈ 4–5ns at 4 GHz), and STRUCTURAL (two instructions need the same resource — solved by duplication).
5. Only when the branch is unpredictable (~50/50) — then branchless (CMOV / arithmetic) avoids the misprediction penalty. A predictable branch (>95% one way) is essentially free with modern TAGE predictors (>97% accuracy), so leave it as a branch.
6. Registers <1ns (~1KB), L1 ~1ns (32–48KB), L2 ~4ns (256KB–1MB), L3 ~10ns (8–64MB), DRAM ~60–100ns (16–512GB). Cache line = 64 bytes (the unit of transfer).
7. Two threads on different cores writing different variables that share the same 64-byte cache line cause MESI coherence to bounce the line between cores (~1ns L1 hit becomes ~40–70ns). Fix: `alignas(64)` + padding so each hot variable owns its own cache line. Detect with `perf c2c`.
8. Three reasons: (1) spatial locality — sequential access uses all 64 bytes of each line vs 8 bytes for a random stride, (2) the hardware prefetcher detects sequential patterns and fetches ahead, (3) better TLB coverage (same pages). Hence arrays over linked lists, flat maps over pointer-chasing.

## Processes
1. A program is a passive entity — an executable file on disk (ELF/Mach-O). A process is an active entity — an instance of that program in execution, with its own virtual address space, CPU register state, open file descriptors, signal handlers, and PID. Multiple processes can run the same program.
2. `fork()` clones the calling process (child gets a near-exact copy); `exec()` replaces the child's address space with a new program. Separation of concerns: between fork and exec the child can manipulate its own fds, signal masks, and environment (e.g. dup2 for I/O redirection) without touching the parent — this is how shells work. Downside: fork on a large process is costly even with CoW (page-table duplication), hence vfork/posix_spawn.
3. On fork the kernel does not physically copy the parent's pages; parent and child share the same physical pages marked read-only. Only when either writes does the kernel copy that one page. So a child that immediately execs (throwing away the address space) barely copies anything.
4. R = Running/Runnable, S = Interruptible Sleep (waiting on an event, wakeable by signals), D = Uninterruptible Sleep (waiting on I/O — cannot be killed, even by SIGKILL), T = Stopped (SIGSTOP/SIGTSTP, e.g. Ctrl+Z), Z = Zombie (exited but not yet reaped). D is the unkillable one.
5. A zombie has finished (`exit()`) but still holds a process-table entry because its parent hasn't called `wait()` to read its exit status. It consumes no CPU/memory (its address space is freed) but holds a PID; leaked zombies can exhaust the PID space (~32768 default on Linux). Avoid via `wait()`/`waitpid()`, a SIGCHLD handler calling `waitpid(-1, WNOHANG)`, setting SIGCHLD to SIG_IGN (auto-reap), or the double-fork trick.
6. Zombie: child exits before the parent waits — its PID/exit status linger in the process table (state Z). Orphan: parent exits before the child — the child is re-parented to PID 1 (init/launchd), which periodically calls `wait()` to reap it. Orphans do NOT become permanent zombies because init cleans them up.
7. The PCB (`task_struct` on Linux) holds: saved CPU registers (PC, SP, GP + FP), page-table base pointer and VMAs, scheduling info (priority/nice, policy, CPU time), the fd table, signal handlers/pending mask, and credentials (UID/GID). Context-switch direct cost (save/restore registers, load CR3) is ~1us; the indirect cost dominates — TLB flush forces page-table walks, and cache pollution evicts the new process's hot lines, costing 100us+ effectively.
8. Use processes when fault isolation is critical — process boundaries are fault boundaries, so if the strategy engine segfaults, the risk manager and order gateway survive. Also for independent deployment, per-process cgroup limits, and different privilege levels. Use threads when shared-memory access dominates and you need the lowest communication latency. HFT often does a hybrid: separate processes per major component communicating via shared memory, with threads inside each.

## Threads
1. Shared: the code (text), global/static data, the heap, file descriptors, and memory-mapped regions. Private per-thread: the stack, program counter/instruction pointer, register set, thread-local storage, and (on some OSes) the signal mask. Sharing makes communication free but requires synchronization.
2. 1:1 (Linux, macOS, Windows): each user thread = one kernel schedulable entity — true parallelism and a blocking syscall doesn't stall siblings, but heavier creation (~20–50us). M:1 (green threads/fibers): many user threads on one kernel thread — cheap create/switch (no kernel crossing) but ONE blocking syscall blocks ALL of them. M:N (Go, Erlang): best of both but very complex. Linux uses 1:1 (via `clone()` + NPTL) because it's simpler, avoids the M:1 blocking problem, and thread creation is fast enough.
3. Go uses M:N — goroutines multiplexed onto OS threads by the runtime (GOMAXPROCS caps kernel threads), allowing millions of goroutines cheaply. For HFT the concern is non-deterministic latency: the runtime scheduler, GC pauses, and stack growth cause jitter. So HFT hot paths use C/C++ with pinned kernel threads and no runtime overhead.
4. Each thread has its own private stack (1–8MB), so local variables are race-free. The heap and globals are shared — any thread can read/write any heap object it has a reference to, so two threads mutating the same object without a lock can corrupt it. Locals are safe; shared mutable state needs synchronization (or lock-free atomics/CAS in HFT).
5. TLS gives each thread its own copy of a variable — writes by thread A are invisible to thread B, so no synchronization is needed. Use it for per-thread caches, database connections, RNG state, or request context. Python: `threading.local()`; C/C++: `__thread` / `thread_local`.
6. A race condition is when correctness depends on the relative timing/interleaving of threads (e.g. non-atomic `counter += 1` losing updates). Python's GIL does NOT make code thread-safe — it can be released between any two bytecodes, so lost-update races still occur; the GIL only prevents true parallel execution of pure-Python bytecode.
7. Threads are ~10–100x cheaper to create than processes because they share the address space — the kernel only allocates a new stack and thread control block, whereas a process must duplicate the entire virtual memory layout (page tables, fd table) even with CoW. Thread pools amortize even the thread-creation cost by reusing workers.
8. Pinning (CPU affinity via `sched_setaffinity`) keeps a critical thread on the same core for: (1) warm L1/L2 caches, (2) no migration overhead (migration invalidates caches), (3) predictable latency (no scheduling jitter), (4) NUMA locality (thread near its local memory). HFT firms pin market-data and order-entry threads to isolated cores (isolcpus) so nothing preempts them.

## System Calls
1. The syscall number goes in RAX and up to six args in RDI, RSI, RDX, R10, R8, R9; the `SYSCALL` instruction jumps (via MSR_LSTAR) to `entry_SYSCALL_64`, which uses RAX as an index into `sys_call_table[]`, an array of function pointers. If RAX ≥ `__NR_syscalls` it returns -ENOSYS. The return value comes back in RAX (a negative errno on error).
2. `INT 0x80` is the legacy software-interrupt path: it goes through the IDT, saves full CPU state, and is slow (~400ns). `SYSCALL` (AMD64) uses MSRs to jump directly to the kernel entry point, bypassing the IDT and saving only RIP/RFLAGS (via RCX/R11) — roughly 2x faster (~150–200ns). 64-bit Linux uses `SYSCALL`; `INT 0x80` is only for 32-bit compat and a different syscall table.
3. The vDSO (Virtual Dynamic Shared Object) is a kernel-mapped shared library present in every process that implements "safe" calls (`clock_gettime`, `gettimeofday`, `getcpu`, `time`) purely in userspace by reading a kernel-maintained time page — no Ring transition. It drops those calls from ~200–300ns to ~20–30ns (about 8x). macOS's equivalent is the commpage. HFT relies on this for timestamping millions of times/sec (and goes further with RDTSC ~5ns).
4. The 100k single-byte writes are dramatically slower: each `write()` pays the ~200–800ns mode-switch (plus buffer management) — ~20ms+ just in mode switches. The single bulk write pays that cost once. This is why buffered I/O exists, and why HFT batches network messages into one `sendmsg()`/`writev()`.
5. A library call is a normal same-ring function call — no CPU mode switch. `printf()` is a libc function that formats the string in userspace (~100ns), buffers it, and only then calls `write()`, which IS the syscall wrapper (~200–800ns for the Ring transition). One `printf` may batch many format ops into a single `write`. HFT avoids `printf` on the hot path entirely (lock-free binary logging).
6. Blocking calls (`epoll_wait`) put the thread to sleep; waking it needs an interrupt + context switch back + kernel-mode resume — adding 5–15us. Busy-polling (SO_BUSY_POLL or spinning on an mmap'd NIC ring) never sleeps and detects data within nanoseconds, with deterministic latency. The cost is 100% CPU on that core — cheap vs the microseconds saved.
7. Kernel bypass (DPDK/ef_vi/OpenOnload — 0 syscalls for network), pre-allocated huge pages (no page-fault syscalls), mmap'd ring buffers (no read/write), RDTSC for timestamps (no syscall, ~5ns), busy-polling (no epoll_wait), static linking (no dlopen at startup), and pre-opening all files/sockets before market open.
8. io_uring (Linux 5.1+) lets you submit hundreds of I/O operations with a single syscall — or zero, in SQPOLL mode where the kernel polls a shared submission queue. It slashes syscall overhead for I/O-heavy workloads by batching and avoiding the per-op Ring transition.

## Interrupts & Traps
1. An interrupt is ASYNCHRONOUS — triggered by external hardware (NIC, disk, timer) at any point. A trap is SYNCHRONOUS — caused by the current instruction (divide-by-zero, syscall, page fault, breakpoint). Both dispatch through the IDT, but traps are deterministic while interrupts are not.
2. The Interrupt Descriptor Table maps 256 vectors (0–255) to handler functions: 0–31 are exceptions, 32+ are hardware IRQs. An interrupt gate clears IF (disables further interrupts while the handler runs — so ISRs can't be interrupted); a trap gate leaves IF alone (so syscalls can be interrupted).
3. ISRs must be fast (they run with interrupts disabled) but the triggered work (e.g. full TCP processing) may be heavy. Top-half (hardirq, IRQs disabled, must be <few us) just acknowledges the hardware and copies the ring-buffer descriptor, then schedules a bottom-half (softirq/tasklet/workqueue) to do the heavy protocol/socket work with interrupts re-enabled. Linux bottom-halves: softirqs (static, can run on multiple CPUs), tasklets (dynamic, serialized per-tasklet), workqueues (kernel-thread context, CAN sleep).
4. There's no process context — the handler hijacked whatever was running, so there's no `task_struct` to put to sleep. Interrupts are disabled, so the timer tick that drives the scheduler won't fire. Sleeping would hang or panic the kernel.
5. Coalescing makes the NIC batch N packets (or wait T microseconds) before firing one IRQ, cutting CPU overhead at high packet rates (10GbE ≈ 14.8M pkts/s would be an interrupt storm otherwise). The trade-off is higher per-packet latency. HFT disables it (`ethtool -C eth0 rx-usecs 0 rx-frames 1`) or bypasses interrupts entirely — CPU is cheap, microseconds are not.
6. NAPI: after the first IRQ, the driver switches to polling for more packets. It adapts — interrupt-driven at low load (good latency), polling at high load (good throughput, avoids interrupt storms).
7. `isolcpus` (remove cores from the scheduler), `nohz_full` (kill timer ticks on those cores), pin all device IRQs to housekeeping cores via `/proc/irq/N/smp_affinity`, stop `irqbalance`, set `rcu_nocbs`, run the trading thread SCHED_FIFO, and optionally bypass interrupts entirely (DPDK/AF_XDP). Goal: zero involuntary interrupts on hot-path cores, jitter <1us.
8. Signals are async, handler-registered (like the IDT), and maskable (like CLI/STI). A signal is delivered to a process out of band, the handler runs like an ISR, blocking a signal (`pthread_sigmask`) leaves it pending like a masked interrupt, and delivery has latency jitter just like interrupt handling. HFT blocks all signals on trading threads to prevent async preemption.

## Boot Process & Init
1. Power on → CPU reset (Real Mode, IP at the reset vector) → firmware POST & hardware init (BIOS/UEFI) → bootloader (GRUB2/systemd-boot) loads kernel + initramfs → kernel decompresses and runs `start_kernel()` (scheduler, memory, IRQs, drivers, VFS) → mounts root, runs PID 1 (systemd/SysVinit/launchd) which starts services → getty → login → shell.
2. BIOS: 16-bit Real Mode, reads the 512-byte MBR (446 bootloader + 64 partition table + 2-byte 0x55AA signature), hands off. UEFI: 32/64-bit from the start, GPT partitions, an EFI System Partition (FAT32), loads EFI executables directly, and supports a Secure Boot verification chain (which HFT firms often disable to shave ~200ms of boot).
3. `start_kernel()` runs `setup_arch()` (memory map, ACPI), `mm_init()` (page allocator, slab), `sched_init()` (CFS/RT classes), `init_IRQ()`, `time_init()` (clocksource), `vfs_caches_init()`, then `rest_init()` → `kernel_init()` which mounts initramfs, switch_root, and runs `/sbin/init` as PID 1 — the first userspace process and ancestor of all others.
4. `isolcpus` (remove CPUs from the scheduler — only pinned tasks run there), `nohz_full` (suppress timer ticks, kills ~1ms jitter), `rcu_nocbs` (offload RCU callbacks to core 0), `intel_pstate=disable` (fixed frequency), `processor.max_cstate=0` (no deep sleep wake latency), `idle=poll` (busy-spin idle), `nosoftlockup`, `transparent_hugepage=never` (avoid multi-ms compaction stalls), `skew_tick=1`, `tsc=reliable`, and huge-page reservations.
5. `idle=poll` holds every core at 100%/max power even when idle, which on many boxes raises package temperature enough to trigger thermal throttling — which ADDS jitter, defeating the purpose. The safer modern approach is to bound wake latency instead (`processor.max_cstate=1` / `intel_idle.max_cstate=1`, or per-core PM-QoS via `/dev/cpu_dma_latency`), reaching for `idle=poll` only after measuring your cooling can sustain it.
6. initramfs is a compressed cpio archive the bootloader loads into RAM; it contains the minimal drivers needed to mount the REAL root filesystem (RAID, LVM, crypto). You don't compile everything in because that would bloat the kernel to 100+MB with unused drivers and tie one kernel to one hardware config. HFT systems compile the essential drivers directly into the kernel and skip initramfs entirely to save 0.5–2s of boot.
7. SysVinit: sequential `/etc/init.d/` shell scripts and numbered runlevels 0–6 — simple but slow. systemd: parallel, dependency-based startup with socket activation and cgroup integration, using unit files (.service/.socket/.timer/.mount/.target). systemd is far faster to boot. (macOS's PID 1 is launchd, which predates and inspired systemd.)
8. Firmware: UEFI fast boot, disable unused hardware/Secure Boot. Bootloader: GRUB `timeout=0`. Kernel: compile drivers in, skip initramfs, `quiet loglevel=0`. Init: disable unnecessary services, profile with `systemd-analyze blame`. Application: a systemd unit `After=network-online.target`. Hardware: NVMe. Target sub-10-second boot to app-ready for fast power-failure recovery.

## OS Abstractions
1. Every I/O resource — disks, terminals, pipes, sockets, kernel data — is accessed through the same `open`/`read`/`write`/`close` interface (in modern Linux, "everything is a file DESCRIPTOR" — sockets, epoll, timerfd, eventfd, io_uring rings are all pollable fds). Advantages: composability (grep works on pipes and files), one permission model, introspection via `cat`. Limitations: `ioctl()` is a catch-all for ops that don't fit read/write; `/proc` reads aren't atomic; text formatting adds overhead vs direct syscalls.
2. The Virtual File System is the kernel layer that makes the uniform file interface work: it routes every `read`/`write`/`open`/`poll` to the correct backend handler via `struct file_operations`, so ext4, procfs, sysfs, sockfs, and pipefs all present the same API.
3. `/proc` is a pseudo-filesystem (RAM only, no disk I/O) exposing process and kernel data as files. Reading `/proc/meminfo` routes `read()` through the VFS to the procfs handler (`meminfo_proc_show()`), which reads live kernel data structures (zone info, page counters), formats them as text on the fly, and copies to userspace — microseconds, acquiring kernel locks. Don't read `/proc` in a hot loop; use a monitoring thread.
4. The fd table is a per-process array mapping small integers to entries in the system-wide open-file table (which holds the file, offset, and mode). A new fd always gets the lowest available integer. `fork()` duplicates the fd table, and parent and child SHARE the underlying file offsets.
5. `open`/`accept`/`socket`/`pipe` return -1 with errno EMFILE (hit the per-process limit) or ENFILE (system-wide limit); existing fds keep working. The default 1024 is far too low for servers — HFT market data may need 10K–100K+ connections, so set it to 1M+. Debug by counting `/proc/<pid>/fd/`, checking `/proc/<pid>/limits`, or `lsof`, and watch for a slowly growing count (fd leak).
6. Namespaces isolate kernel resources (PID, NET, MNT, UTS, IPC, USER, CGROUP, TIME) giving each container an isolated VIEW while sharing ONE kernel. VMs virtualize hardware — each has its own kernel and a hypervisor. Namespace startup is milliseconds vs seconds; namespace syscall cost is zero vs a vmexit. But namespaces share the host kernel, so isolation is weaker than a VM's.
7. A network namespace adds ~1–2us (veth pair + bridge), and iptables rules add another ~5–10us. That's unacceptable on a trading hot path, so HFT runs trade engines on bare metal and uses containers only for auxiliary/support infrastructure (risk, monitoring, tooling).
8. `/sys` (sysfs) exposes the kernel's device model — CPU topology, cache sizes, NIC config and stats — as a file tree. HFT reads it to design data structures around real cache sizes (fit the order book in L1d), set the CPU governor to `performance`, and monitor NIC drop counters (`statistics/rx_dropped`).
