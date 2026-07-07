# Recall — Low-Latency Week 3: Kernel Bypass

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track cpp/lowlatency_systems/week3_kernel_bypass`.

## Day 06 — Why the Kernel Is Slow (for HFT)
- Q: What are the three stacked costs between a NIC and your strategy code?
  A: (1) The syscall itself — a user↔kernel mode switch (save/restore registers,
     switch stacks); historically ~50-100ns, now ~100-500ns+ after Spectre/
     Meltdown mitigations (KPTI, retpolines). (2) The COPY — recv() copies each
     packet from the kernel's sk_buff to your buffer. (3) The WAKEUP — a blocking
     reader isn't running when data arrives, so the scheduler must context-switch
     it in (pick, register/address-space switch, cache/TLB repollution): the
     microsecond, wildly-variable stage where p99 dies.

- Q: Trace a UDP packet from the wire to your recv() buffer in the default stack.
  A: NIC DMA into the kernel ring → IRQ fires → NAPI softirq drains the ring into
     sk_buffs → IP/UDP protocol processing → socket receive queue → epoll marks
     the fd ready → your read() syscall → copy_to_user → parse. Each arrow adds
     latency; the last two (the copy and the scheduler wakeup) are the big ones,
     and IRQ coalescing + scheduling add the jitter.

- Q: Why does busy-polling help TAIL latency specifically, and what does it cost?
  A: It removes the WAKEUP — the single most variable stage — because a dedicated
     core is already running and spinning on the source when data lands, so
     delivery is a deterministic tens-of-ns. The cost is watts: you burn 100% of
     one core to delete wakeups (SO_BUSY_POLL is the in-kernel half-step; DPDK/
     AF_XDP polling a userspace ring is the full step).

- Q: When is kernel bypass NOT worth it?
  A: Low message rates, a latency budget in the milliseconds, cores are scarce, or
     you need the kernel's TCP — bypass means owning retransmit/congestion control
     yourself. Argue bypass with YOUR measured numbers ("the kernel path is ~Nx my
     tick-to-trade budget"), not fashion.

## Day 07 — io_uring vs kqueue
- Q: What are io_uring's two rings, who produces on each, and how are ops correlated?
  A: Two lock-free SPSC rings in memory shared with the kernel. SQ (submission
     queue): YOU produce SQEs {opcode, fd, buffer, len, user_data}, advancing the
     tail with a release-store. CQ (completion queue): the KERNEL produces CQEs
     {user_data, res} when the op FINISHES, which you consume with an acquire-load
     of the head. user_data is your correlation cookie, returned untouched.

- Q: How does io_uring collapse the day-06 syscall tax, and what do SQPOLL and registered buffers add?
  A: io_uring_enter submits AND reaps a whole BATCH in one syscall — N ops amortize
     one tax. SQPOLL runs a kernel thread that busy-polls your SQ tail, so
     submission becomes a plain release-store — ZERO submit-side syscalls while the
     poller is awake. Registered buffers pin your I/O buffers once so the kernel
     skips per-op page walks; registered files skip per-op fd-table lookup.

- Q: Reactor vs proactor — where do kqueue/epoll and io_uring/IOCP fall, and who owns the buffer?
  A: kqueue/epoll are REACTORS (readiness): the kernel says "fd ready," you still
     do the read/write syscall + copy, and the buffer is yours throughout.
     io_uring/IOCP are PROACTORS (completion): you post the op, the kernel does the
     I/O into YOUR buffer — so the buffer belongs to the KERNEL between submit and
     CQE. Reusing/freeing it before the CQE is an async use-after-free (the classic bug).

- Q: Why is io_uring still not what HFT runs on the market-data path?
  A: It fixes syscall COUNT, not the network stack — packets still traverse the
     kernel's TCP/UDP, sk_buffs, and driver, so the stack's latency and jitter
     remain. Full bypass (day 08) removes the stack itself.

## Day 08 — Full Userspace Networking (DPDK, AF_XDP, ef_vi)
- Q: What is the single idea behind DPDK, AF_XDP, and ef_vi, and how does DPDK realize it?
  A: The NIC DMA-writes packets straight into memory YOU own and you POLL a
     descriptor ring to find them — no IRQ, no syscall, no copy, no wakeup. DPDK:
     unbind the NIC from the kernel driver; a userspace poll-mode driver (PMD)
     talks to the hardware via mapped BARs, packets live in hugepage-backed
     mempools of rte_mbuf, and rte_eth_rx_burst() in a pinned spin loop hands back
     mbuf POINTERS. Cost: you give the whole NIC to one process, burn cores, and
     bring your own TCP/IP.

- Q: State the frame-ownership invariant and the four AF_XDP rings that move ownership.
  A: A frame of packet memory is owned by EXACTLY ONE side at any instant — you or
     the NIC/kernel — and ownership transfers ONLY via a ring entry; touching a
     frame you don't own is the crash or silent corruption. The four SPSC rings:
     FILL (app→kernel: empty frames to DMA into), RX (kernel→app: packet arrived
     in frame X), TX (app→kernel: send frame Y), COMPLETION (kernel→app: frame Y
     sent, yours again). The rings' acquire/release pairs ARE the synchronization.

- Q: AF_XDP vs DPDK in one minute.
  A: DPDK: total ownership of the NIC, lowest overhead, but bring your own stack
     and dedicate the device. AF_XDP: an eBPF/XDP program at the driver hook
     REDIRECTs only chosen packets into an AF_XDP socket backed by UMEM (your
     memory carved into frames) while everything else goes up the normal stack —
     you SHARE the NIC with the kernel, keep eBPF filtering, and get most of DPDK's
     win. Both poll SPSC descriptor rings; XDP_ZEROCOPY makes the NIC DMA into UMEM.

- Q: Why hugepages for packet pools?
  A: 2MB/1GB pages mean a handful of TLB entries cover gigabytes of frames; 4KB
     pages would thrash the TLB at line rate. Hugepages also give physically
     contiguous chunks that suit NIC DMA.

- Q: A zero-copy app corrupts packets under load — what's the first suspect?
  A: A frame was recycled back to the fill ring while the parser still held a
     pointer into it — an ownership-protocol violation. The frame must not
     re-enter any ring until you're done reading it; flip ownership BEFORE the push.
