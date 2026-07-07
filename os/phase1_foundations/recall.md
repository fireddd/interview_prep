# Recall — Phase 1: Foundations

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track os/phase1_foundations`.

## Day 01 — What Is an Operating System?
- Q: The OS has two fundamental jobs — name them and say why each one costs an HFT firm latency.
  A: ABSTRACTION (hide hardware behind uniform interfaces like write()/VFS) and
     MULTIPLEXING (share CPU, RAM, I/O among processes with isolation). Every
     abstraction layer adds latency, so firms strip OS layers off the hot path.
- Q: Why is the kernel mapped into the upper half of EVERY process's address space instead of switching page tables on a syscall?
  A: Performance — a syscall is only a Ring 3->0 privilege change, no CR3 reload
     and no TLB flush, because the kernel is already mapped. Meltdown's KPTI
     later UNMAPPED it, forcing a CR3 switch (~5-30% overhead) per syscall.
- Q: What enforces the kernel/userspace boundary, and what happens when Ring 3 code touches kernel memory?
  A: The CPU's MMU plus per-instruction privilege checks. A Ring 3 access to
     kernel memory triggers a page fault; the kernel kills the process with SIGSEGV.
- Q: A syscall costs 200-800ns vs 2-5ns for a function call — what is that ~100x buying, and why does it justify kernel bypass?
  A: The mode switch (Ring 3->0, register save, stack switch, dispatch). It's
     pure overhead before any work. Kernel bypass (DPDK, OpenOnload) maps NIC
     memory into userspace so the network hot path makes zero syscalls (~10us->~1us).

## Day 02 — CPU Architecture Primer
- Q: Why does x86-64 split registers into caller-saved and callee-saved, and how does HFT sidestep the cost?
  A: To minimize total save/restore work: caller-saved can be clobbered freely,
     callee-saved survive calls. HFT minimizes function calls in hot loops to
     avoid the save/restore overhead entirely.
- Q: A branch misprediction costs ~15-20 cycles — where does that number come from and how do you eliminate it?
  A: The pipeline is 15-20+ stages deep; a mispredict flushes all in-flight
     speculative instructions, so you refill the whole pipe (~4-5ns at 4GHz).
     Fix with branchless code (CMOV), sorted data, likely/unlikely hints.
- Q: Two CPUs: A is 4.0GHz IPC 3.5, B is 3.0GHz IPC 5.0 — which is faster and what's the lesson?
  A: B wins (15.0B vs 14.0B instr/sec). Performance = IPC x frequency, so
     microarchitecture (superscalar width, OoO) matters more than raw GHz.
- Q: What is false sharing, why does it cost 40-70ns, and how do you fix it?
  A: Two cores write different variables that live on the SAME 64-byte cache
     line, so each write invalidates the other core's copy (cache-line ping-pong).
     Fix with alignas(64) to put hot fields on separate lines.

## Day 03 — Processes
- Q: Why is Copy-on-Write essential to fork(), and where can it bite you later?
  A: CoW shares parent pages read-only instead of physically copying, so
     fork()+exec() is cheap. But a later write to a shared page triggers a CoW
     fault + copy — on write-heavy workloads this causes latency spikes.
- Q: Why does Unix use fork()+exec() instead of a single CreateProcess-style call?
  A: Separation of concerns: between fork and exec the child can remap fds, set
     signal masks, and change env without touching the parent. This enables
     shell I/O redirection (dup2 before exec). Cost: fork on big processes is
     pricey even with CoW (page-table duplication).
- Q: How does a zombie process arise, and what harm does it do?
  A: A child exits but the parent never calls wait(), so the kernel keeps the
     child's exit status and PID-table entry alive. Zombies waste PID slots —
     reap with waitpid(), a SIGCHLD handler, or the double-fork trick.
- Q: Why is a context switch's "real" cost 100us+ when register save/restore is only ~1us?
  A: The indirect cost dominates: TLB flush and cache pollution. After the
     switch, caches hold the old process's data, so the new one re-fetches from
     slower memory levels. HFT pins threads to cores to avoid switches entirely.

## Day 04 — Threads
- Q: What exactly is private per-thread vs shared across threads, and why does that make communication cheap but dangerous?
  A: Private: stack, registers, PC, TLS. Shared: code, globals, heap, fds.
     Communication is just a memory read/write (free), but shared mutable state
     needs synchronization or you get data races.
- Q: Why did Linux choose the 1:1 threading model, and what's the tradeoff vs M:1?
  A: Each thread is a full kernel schedulable entity via clone(), so a blocking
     syscall in one thread doesn't stall the others (M:1's fatal flaw) and CFS
     handles fairness. Cost: heavier creation (~20-50us), but acceptable.
- Q: Go uses an M:N model — why do HFT hot paths avoid it despite its scalability?
  A: Goroutines multiplex onto OS threads via the runtime scheduler, giving
     millions of cheap goroutines. But the runtime adds non-deterministic
     jitter — goroutine scheduling, GC pauses, stack growth — unacceptable on
     a sub-microsecond hot path. HFT uses C/C++ with pinned kernel threads.
- Q: Why is a race condition described as a "silent killer"?
  A: It can produce correct results 99.999% of the time and corrupt data only
     on the interleaving that matters, so it hides in testing. Needs locks,
     atomics, or lock-free structures for any shared mutable state.

## Day 05 — System Calls Deep Dive
- Q: Trace what the CPU does from the SYSCALL instruction to returning to userspace, and where the ~150-300ns goes.
  A: Load NR into RAX, args in RDI/RSI/RDX/R10/R8/R9, SYSCALL switches to Ring 0
     at entry_SYSCALL_64 (save regs, SWAPGS, switch stack), dispatch via
     sys_call_table[RAX], run handler, set return in RAX, SYSRET back to Ring 3.
     The cost is the mode switch + register/stack save, before any real work.
- Q: What is the vDSO and why does every HFT system depend on it for timestamps?
  A: A kernel-mapped shared library giving userspace implementations of a few
     syscalls (clock_gettime, gettimeofday) that just read a kernel time page —
     no kernel entry. ~20-30ns vs ~200-300ns for a real syscall.
- Q: Why can 100K single-byte writes be 100-1000x slower than one bulk write?
  A: Each write() pays the full syscall mode-switch overhead regardless of
     payload size. Buffering/batching amortizes that fixed cost over many bytes.
- Q: How does io_uring cut syscall overhead for I/O-heavy workloads?
  A: The kernel polls a shared submission queue, so hundreds of I/O ops batch
     into one syscall — or zero with SQPOLL mode — instead of one syscall per op.

## Day 06 — Interrupts & Traps
- Q: What distinguishes an interrupt from a trap, and why does it matter for determinism?
  A: An interrupt is ASYNCHRONOUS (external hardware: NIC, disk, timer, any
     time); a trap is SYNCHRONOUS (caused by the current instruction: div-by-zero,
     page fault, syscall). Both dispatch via the IDT, but traps are deterministic.
- Q: Why is interrupt work split into top-half and bottom-half?
  A: The ISR (top-half) runs with interrupts disabled, so it must be <few us —
     just ack the hardware and copy descriptors. Heavy work (TCP stack) is
     deferred to the bottom-half (softirq/tasklet/workqueue) with IRQs re-enabled.
- Q: Why can't you sleep inside a hardware interrupt handler?
  A: No process context — the handler hijacked whatever was running, so there's
     no task_struct to put to sleep, and IRQs are disabled so the scheduler's
     timer tick can't fire. Sleeping would hang or panic the kernel.
- Q: Interrupt coalescing helps throughput but hurts HFT — why, and what do firms do instead?
  A: Coalescing batches N packets per IRQ (fewer interrupts at 14.8M pkts/sec)
     but adds latency waiting to fill the batch. HFT disables it or bypasses
     interrupts entirely with busy-polling / DPDK, and pins device IRQs to
     housekeeping cores (isolcpus + nohz_full = zero IRQs on trading cores).

## Day 07 — Boot Process & Init
- Q: Why are kernel command-line params (isolcpus, nohz_full, rcu_nocbs) the "foundation" of HFT tuning?
  A: They are set at boot and CANNOT be changed at runtime — they remove cores
     from the scheduler, suppress timer ticks, and offload RCU before any
     userspace tuning (SCHED_FIFO, pinning) can even apply.
- Q: What does initramfs solve, and why do HFT systems skip it?
  A: The kernel needs drivers (RAID, LVM, crypto) to mount the real root, but
     those drivers may live ON root — initramfs is a cpio archive bridging that
     gap. HFT compiles critical drivers into the kernel and skips it to save 0.5-2s.
- Q: idle=poll promises zero wake-up latency — why can it backfire and what's the safer modern default?
  A: It holds every core at 100%/max power even when idle, raising package
     temperature enough to trigger thermal throttling — which ADDS jitter,
     defeating the purpose. Safer: cap wake latency (processor.max_cstate=1 or
     per-core PM-QoS via /dev/cpu_dma_latency).

## Day 08 — OS Abstractions (/proc, /sys, namespaces)
- Q: Why did "everything is a file (descriptor)" make Unix win, and where does it break down?
  A: One open/read/write/close API for files, pipes, sockets, devices, kernel
     data gives composability (grep works on all), uniform permissions, and cat
     introspection. It breaks down for ops that don't fit read/write — ioctl is
     the catch-all, and /proc reads aren't atomic.
- Q: What is /proc physically, and what's the cost of reading /proc/meminfo?
  A: A pseudo-filesystem (RAM only, no disk). Reading routes read() through VFS
     to a procfs handler that reads live kernel structures and text-formats them
     on the fly — the formatting adds overhead vs a direct syscall.
- Q: Why is the default fd limit of 1024 dangerous for an HFT system?
  A: Sockets, epoll, timerfd, eventfd all consume fds; hitting the limit returns
     EMFILE, which means dropped market-data feeds. Set ulimit -n to 1M+ and
     monitor fd count.
- Q: Why do HFT trading engines run bare metal instead of in containers?
  A: A network namespace routes traffic through a veth pair (+bridge+iptables),
     adding ~1-2us latency. Trading runs bare metal; containers are only for
     support infrastructure.
