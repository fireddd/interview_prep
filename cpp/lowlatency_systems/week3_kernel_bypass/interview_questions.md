# Interview Questions — week3_kernel_bypass

_Low-latency systems curriculum (C++). Firm-attributed questions on the
networking hot path. Days 06–08 + the capstone build everything referenced
here: measured syscall/copy/wakeup costs, io_uring vs epoll/kqueue, and
DPDK/AF_XDP/ef_vi with the frame-ownership ring protocol._

## The kernel's costs (Day 06)

- "Walk me through what physically happens when your thread calls read() on a socket, and put a nanosecond estimate on each stage." — Jump Trading (Day 06; trap + mode switch ~100–500ns post-mitigations, copy ~bytes/bandwidth, and if blocked: scheduler wakeup — the microsecond-scale, high-variance stage)
- "Design an experiment to measure context-switch/wakeup cost on a box you've never seen." — HRT (Day 06; 1-byte pipe ping-pong between two threads vs the same protocol over a userspace SPSC ring; the delta per hop is wakeup+syscall+copy)
- "Why did syscalls get slower after 2018, and what does that mean for a 10M msg/s feed handler?" — Citadel (Day 06; Spectre/Meltdown mitigations — KPTI page-table swaps, retpolines; at 10M/s even 200ns/syscall is 2 full cores of tax)
- "Interrupt coalescing reduces CPU load. Why does HFT turn it OFF (or bypass interrupts entirely)?" — Optiver (Day 06; coalescing batches IRQs = adds bounded-but-real delay and jitter; busy-polling pays a core to make delivery latency deterministic)
- "When would you argue AGAINST kernel bypass?" — Jane Street (Day 06; low rates, ms-scale budgets, need kernel TCP/firewalling/observability, core scarcity; bring measurements, not fashion)
- "Your microbenchmark says a syscall costs 200ns, but the hot loop AROUND it got slower even on iterations with no syscall. What is the syscall doing to you beyond its own latency?" — SIG (Day 06; KPTI page-table swap + kernel code execution evicts your L1/L2/TLB working set — the cost is the cache/TLB repollution the NEXT loads pay, which a per-call timer never sees; this is the real p99 story)
- "`SO_BUSY_POLL` still runs in the kernel and still copies to userspace. Given that, what does it actually remove versus a normal wakeup, and why is it only a half-measure next to DPDK?" — DRW (Day 06; it deletes the IRQ→softirq→scheduler wakeup — the high-variance stage — by having the calling thread poll the NAPI queue itself; but the syscall, sk_buff, protocol walk, and copy remain, so bypass still wins on the rest)

## io_uring vs epoll/kqueue (Day 07)

- "Draw io_uring's two rings and tell me where the acquire/release semantics live." — Two Sigma (Day 07; SQ: app produces via tail release-store, kernel consumes; CQ: mirror image; same SPSC pattern as a userspace ring — the kernel is just the other thread)
- "What exactly does SQPOLL eliminate, and what new cost does it introduce?" — HRT (Day 07; the io_uring_enter submit syscall — submission becomes a memory write; cost: a kernel thread busy-polling [a core], needs re-arming after idle, privilege requirements)
- "Registered buffers: why do they matter at 1M IOPS?" — Jump Trading (Day 07; skip per-op get_user_pages/pin/validate; pin once at setup — same 'pin once, reuse forever' economics as DPDK mempools)
- "epoll returns; io_uring completes. Who owns the buffer in each model, and what's the canonical io_uring lifetime bug?" — Optiver (Day 07; epoll: you, throughout; io_uring: the kernel from submit to CQE — freeing/reusing the buffer mid-flight is an async use-after-free)
- "You moved a TCP gateway from epoll to io_uring and p50 improved but p99.9 didn't. Why might that be?" — Headlands Technologies (Day 07; the stack underneath is unchanged — softirq scheduling, memory pressure, TCP machinery still inject tail events; io_uring fixes syscall count, not the stack)
- "Map kqueue's kevent() onto epoll_ctl/epoll_wait." — Five Rings Capital (Day 07; one call carries a changelist [ctl] and an eventlist [wait]; richer filters — timers, signals, vnode)
- "Classify epoll and io_uring as reactor vs proactor, and tell me how that classification changes WHO allocates the read buffer and WHEN." — Akuna Capital (Day 07; epoll = reactor: kernel signals readiness, YOU own+allocate the buffer and read after; io_uring = proactor: you hand the kernel a buffer at submit, it fills it and signals completion — so the buffer must stay valid across the whole async window, the canonical lifetime bug)
- "Your SQPOLL kernel poller went idle during a quiet spell and the first packet after the lull spiked. Why, and how do you keep the submit path syscall-free through the gap?" — Maven (Day 07; after `sq_thread_idle` ms the poller sleeps and the next submit needs an `io_uring_enter` wakeup — the spike; keep it hot with a longer idle window, periodic no-op submits, or accept the re-arm cost against the core you'd otherwise burn)

## Full bypass: DPDK / AF_XDP / ef_vi (Day 08 + capstone)

- "Walk me through a packet's life with and without kernel bypass." — everyone, eventually (Day 08; the closing script: IRQ→NAPI→sk_buff→socket→wakeup→copy vs fill-ring loan→DMA into your frame→descriptor on a polled ring→parse in place→recycle)
- "Why hugepages for DPDK mempools?" — Citadel (Day 08; TLB coverage — 2MB/1GB pages let a few TLB entries span the whole packet arena; 4KB pages TLB-thrash at line rate; contiguity helps DMA)
- "Explain AF_XDP's four rings and the ownership rule." — Jump Trading (Day 08/capstone; fill: app→kernel loan, RX: kernel→app arrival, TX: app→kernel send, completion: kernel→app return; one owner per frame, transfers only via ring entries)
- "rte_eth_tx_burst accepted 12 of your 32 packets. What must you do and why is forgetting it a classic bug?" — Optiver (Day 08; the other 20 mbufs are still YOURS — free or retry them; forgetting leaks the mempool dry and RX starts dropping)
- "Your zero-copy forwarder corrupts 1 in 10^7 packets under burst load. Where do you look first?" — HRT (capstone; an ownership violation: frame recycled to the fill ring while a parser still holds a pointer into it, or a missing release/acquire pair on a homemade ring — the capstone asserts exactly these transitions)
- "AF_XDP vs DPDK vs Onload/ef_vi for a new market-data handler at a mid-size firm — pick and defend." — DRW (Day 08; AF_XDP: share the NIC, eBPF selects flows, upstream kernels; DPDK: lowest overhead, owns the NIC, BYO stack, biggest ops burden; Onload/ef_vi: buy the stack, sockets-compatible, vendor lock)
- "How many UMEM frames do you provision?" — Five Rings Capital (capstone; RX burst depth + arrival_rate × app latency + TX in flight, with headroom; too few → fill starvation → NIC drops — demonstrated in day 08's sim)
- "How do you measure tick-to-trade on a bypass path with no syscalls to trace?" — Jane Street (capstone; NIC hardware RX timestamps + rdtsc/cntvct at each stage riding in the message, histogram at egress, quote p99/p99.9)
- "You need four feed-handler cores off one 100G NIC with no locks. How does each core get its own packet stream, and what happens to a flow that hashes onto the wrong core?" — Two Sigma (Day 08; multi-queue + RSS hashes the 5-tuple to N RX queues, one queue per pinned core, each polling its own ring — no shared state; a misplaced flow needs a flow-steering rule (ntuple/flow director) or an XDP redirect override, else that core sees traffic it must hand off or drop)
- "Which NIC offloads do you deliberately turn OFF on a bypass feed handler, and which do you keep, and why?" — Jane Street (Day 08; kill LRO/GRO — receive coalescing merges packets and destroys per-message boundaries + adds latency/jitter; usually keep RX checksum offload (free validation); on a pure-bypass PMD most stack offloads are moot since you own parsing — the point is coalescing is the enemy of determinism)
- "Before AF_XDP there was AF_PACKET with PACKET_MMAP — it also maps a ring into userspace with no per-packet syscall. So why did AF_XDP replace it for HFT?" — Citadel (Day 08; PACKET_MMAP still runs packets up the kernel driver/stack and COPIES them into the mmap'd ring — no zero-copy DMA into your memory and no eBPF-level flow selection at the driver hook; AF_XDP's XDP_ZEROCOPY DMAs straight into UMEM and filters before the stack)
