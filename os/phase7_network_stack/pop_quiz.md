# Pop Quiz — Operating Systems, Phase 7: Network Stack

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a concept's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech socket_internals`

<!-- FORMAT: `## Concept — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Concept` + number. -->

## Socket Internals & sk_buff — `day_51_socket_internals.py`
1. What three linked kernel structures does `socket(AF_INET, SOCK_STREAM, 0)` create, and what is each for?
2. Trace the full RX path: what happens from a packet hitting the NIC to `recv()` returning bytes to userspace?
3. What is an `sk_buff`, and why does it have headroom and tailroom?
4. What do `skb_push`, `skb_pull`, `skb_put`, and `skb_reserve` each do?
5. What is NAPI and what problem does it solve?
6. How do `SO_RCVBUF` / `SO_SNDBUF` affect behavior, and what's the doubling gotcha?
7. Roughly how much latency does the standard kernel socket path add, and what does kernel bypass eliminate?
8. What does the kernel's protocol-registration model buy you, and what does it cost per packet?

## TCP Deep Dive — `day_52_tcp_deep_dive.py`
1. Walk the 3-way handshake and the 4-way teardown. How many RTTs does connection setup cost?
2. What is Nagle's algorithm, and why must HFT always set `TCP_NODELAY`?
3. Explain the Nagle + delayed-ACK interaction. What's the worst-case latency and the fix?
4. What is the TIME_WAIT state, why does it exist, and how long does it last?
5. How does TIME_WAIT hurt a restarting trading app, and what are the fixes?
6. Contrast `TCP_NODELAY` and `TCP_CORK` — when would you use each?
7. Cubic vs BBR vs Reno — the one-line difference, and why does congestion control rarely matter for HFT?
8. Why can the initial congestion window hurt a fresh connection's first burst, and how do you mitigate it?
9. Roughly how many connections/second exhaust ephemeral ports under rapid connect/close, and why?

## UDP & Multicast — `day_53_udp_multicast.py`
1. What are UDP's key properties vs TCP, and how big is the UDP header vs TCP's?
2. Why do HFT market-data feeds use UDP multicast instead of TCP? Give the three reasons.
3. UDP is unreliable and unordered — how does a market-data feed detect and recover from a gap?
4. What is IGMP and the `IP_ADD_MEMBERSHIP` socket option for?
5. What is the practical max UDP payload before fragmentation on Ethernet, and why avoid fragmentation?
6. What is `IP_MULTICAST_LOOP` and when would you disable it?
7. What is the thundering-herd problem with multicast recovery, and how do you mitigate it?
8. Since UDP has no flow/congestion control, what failure mode must the receiver defend against?

## epoll & Event Notification — `day_54_epoll.py`
1. Compare select vs poll vs epoll on complexity and why it matters at scale.
2. Describe epoll's internal data structures and how `epoll_ctl` / `epoll_wait` use them.
3. Level-triggered vs edge-triggered — the difference and the trade-off?
4. What is the mandatory rule when using edge-triggered (`EPOLLET`), and what breaks if you ignore it?
5. What is the thundering-herd problem with epoll, and how do `EPOLLONESHOT` / `EPOLLEXCLUSIVE` solve it?
6. How does kqueue differ from epoll?
7. Why is epoll O(k) while select/poll are O(n), concretely?
8. What is the classic deadlock bug in edge-triggered code?

## Zero-Copy Networking — `day_55_zero_copy.py`
1. Count the copies and context switches in the traditional file-to-socket path, and name each copy.
2. How does `sendfile()` reduce that, and how many copies remain? What eliminates the last one?
3. What do `splice` / `vmsplice` / `tee` do?
4. What is `MSG_ZEROCOPY` and when is it worth the overhead?
5. In HFT, where would you use zero-copy and where would you NOT?
6. Beyond raw time, why does an unnecessary `memcpy` hurt HFT performance?
7. Compare DPDK's zero-copy with sendfile's — what does each eliminate?
8. `mmap`+write vs `sendfile` — the trade-off?

## DPDK (Kernel Bypass) — `day_56_dpdk.py`
1. What is DPDK and why does every top-tier HFT firm deploy it? Give the latency numbers.
2. What is a Poll Mode Driver, and what is its cost?
3. Why does DPDK need hugepages? Give both reasons.
4. What is an mbuf pool and how does it differ from `sk_buff`?
5. How does `rte_ring` work, and why must its size be a power of 2?
6. What does the Environment Abstraction Layer (EAL) handle?
7. What are the trade-offs / things you lose by going DPDK?
8. Compare DPDK with Solarflare/Xilinx OpenOnload, and why firms use both.

## AF_XDP & io_uring — `day_57_af_xdp.py`
1. How does AF_XDP deliver packets to userspace, and what role does the XDP/eBPF program play?
2. Name the four AF_XDP ring buffers and each one's role.
3. What is UMEM and why does it enable zero-copy?
4. Why might an HFT firm choose AF_XDP over DPDK?
5. How does io_uring reduce syscall overhead, and what does SQPOLL add?
6. When should an HFT system use XDP for packet filtering, and why is it done at the driver level?
7. Rank DPDK vs AF_XDP vs io_uring on bypass level and latency.

## RDMA & InfiniBand — `day_58_rdma.py`
1. What is RDMA and what makes it "the ultimate" low-latency transport?
2. One-sided vs two-sided operations — the difference and when you'd use each?
3. Why is memory registration (`ibv_reg_mr`) needed, and what's the hidden cost?
4. What is a Queue Pair, and why is it designed with separate SQ/RQ + a CQ?
5. How does RDMA actually achieve sub-microsecond latency? Trace the path.
6. Compare InfiniBand vs RoCE vs iWARP on fabric, latency, and HFT use.
7. What atomic operations does RDMA offer and what do they enable?

## Network Timestamps — `day_59_timestamps.py`
1. Rank the timestamp sources by accuracy from `time.time()` to FPGA, roughly.
2. Why use `CLOCK_MONOTONIC_RAW` over `CLOCK_REALTIME` / `CLOCK_MONOTONIC` for latency measurement?
3. Software vs hardware timestamps — where is each captured and how much accuracy does HW buy?
4. What is the TSC and why is it the preferred clocksource? What does VDSO add?
5. What is the difference between `SO_TIMESTAMP` and `SO_TIMESTAMPING`?
6. Explain the PTP four-timestamp exchange and the offset/delay formulas.
7. PTP vs NTP — accuracy and why the gap exists.
8. What does MiFID II require of order timestamps, and how do firms meet it?

## Network Tuning for Low Latency — `day_60_network_tuning.py`
1. What happens when a socket receive buffer overflows (UDP vs TCP), and how do you size it?
2. What is interrupt coalescing, and why does HFT set `rx-usecs=0`?
3. Which NIC offloads does HFT disable and which does it keep, and why?
4. What is RSS, and how do you configure it for a trading flow?
5. What is busy polling, what does it cost, and what does it save?
6. Beyond `TCP_NODELAY`, why set `TCP_QUICKACK`, and what's the catch?
7. Name several key HFT sysctl settings and what each does.
8. Why moderate (not huge) NIC ring buffer sizes for HFT?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Socket Internals & sk_buff
1. (a) `struct file` — VFS layer, gives you the fd; (b) `struct socket` — protocol-independent BSD socket interface; (c) `struct sock` (the "sk") — protocol-specific state (queues, buffer sizes, `tcp_prot` ops). No network activity occurs at socket() time.
2. NIC DMAs the frame into an RX ring and raises an IRQ → driver top-half acks the IRQ, disables NIC interrupts, schedules NAPI → NAPI softirq allocates an sk_buff and calls `netif_receive_skb` → network core dispatches by `skb->protocol` to `ip_rcv` (netfilter hooks fire) → IP validates/reassembles/routes, strips its header (`skb_pull`) → `tcp_v4_rcv` validates checksum, looks up the socket by 4-tuple, runs the state machine, enqueues onto `sk_receive_queue`, wakes the blocked reader → `tcp_recvmsg` copies from sk_buff to the user buffer and frees the skb.
3. sk_buff (socket buffer) is THE central kernel structure representing every packet; it holds list pointers, the owning `sk`, the device, and head/data/tail/end pointers. Headroom (before `data`) lets each layer PREPEND its header on TX without a copy; tailroom (after `tail`) lets you APPEND trailers. Without them every layer would allocate + copy.
4. `skb_push` moves `data` LEFT (prepend a header on TX); `skb_pull` moves `data` RIGHT (strip a header on RX); `skb_put` moves `tail` RIGHT (append data); `skb_reserve` moves both `data`+`tail` right to reserve headroom before filling.
5. NAPI (New API) switches between interrupt-driven and polling packet processing: low rate → one IRQ per packet; high rate → disable IRQs and poll the NIC in a softirq up to a budget per cycle. It prevents interrupt livelock at high packet rates. HFT often bypasses NAPI entirely with userspace polling (DPDK) for deterministic latency.
6. `SO_RCVBUF` caps the receive queue; `SO_SNDBUF` caps unsent queued data. A full RX queue drops packets (UDP) or applies TCP backpressure. Gotcha: the kernel DOUBLES the value you set to account for sk_buff overhead (so `SO_RCVBUF=N` → 2N). Bigger buffers absorb bursts but waste memory and can hold stale data (worse worst-case latency).
7. Roughly 5–50+ microseconds: an interrupt + context switch, NAPI softirq scheduling, multiple protocol-handler indirections, per-packet sk_buff management, and the final kernel→user copy in `recv()`. Kernel bypass (DPDK, OpenOnload, RDMA) maps NIC memory into userspace and busy-polls, eliminating most of these.
8. Registration (socket families, packet-type handlers, transport protocols, socket types) makes the stack modular/extensible so protocol modules load dynamically — but every registration adds a function-pointer indirection on the packet path. Kernel bypass eliminates all these layers.

## TCP Deep Dive
1. Handshake: client SYN → server SYN+ACK → client ACK — both ESTABLISHED after 1 RTT before data flows. Teardown (4-way): initiator FIN (FIN_WAIT_1) → responder ACK (initiator FIN_WAIT_2, responder CLOSE_WAIT) → responder FIN (LAST_ACK) → initiator ACK, then TIME_WAIT for 2·MSL. HFT rule: pre-establish connections; never handshake in the hot path.
2. Nagle (RFC 896) buffers small writes while there is unacked data in flight, sending only when the buffer ≥ MSS or all prior data is ACKed. That can add up to ~200ms of delay — fatal for small latency-critical order messages. Always set `TCP_NODELAY=1` so every write goes out as its own segment immediately.
3. Nagle holds a small write waiting for an ACK; the receiver's delayed-ACK timer (RFC 1122) holds the ACK up to ~200ms hoping to piggyback — so the sender stalls ~200ms until the ACK finally fires. Fix: set `TCP_NODELAY` on BOTH sides, and `TCP_QUICKACK` (Linux) on the receiver to disable delayed ACKs.
4. TIME_WAIT is entered by the side that initiates the close; it lasts 2·MSL (~60s). It exists to (1) retransmit the final ACK if it's lost and (2) prevent stale segments from an old connection being accepted by a new connection on the same 4-tuple.
5. On restart, the app's old connections sit in TIME_WAIT, so `bind()` to the same port fails for ~60s — unacceptable downtime. Fixes: `SO_REUSEADDR` (bind despite TIME_WAIT), `SO_REUSEPORT`, Linux `net.ipv4.tcp_tw_reuse=1`, and designing for persistent connections to minimize close/reopen cycles.
6. `TCP_NODELAY` disables Nagle — every write goes out immediately (latency-critical individual messages, e.g. HFT orders). `TCP_CORK` (Linux only) is the opposite: it buffers ALL output until uncorked, then sends in as few segments as possible (e.g. batch header+body of a FIX logon into one segment). Mutually exclusive in intent.
7. Cubic (Linux default): window grows as a cubic of time since last loss — good for long fat pipes. BBR: models bottleneck bandwidth + min RTT, doesn't treat loss as the primary signal — good for shallow buffers. Reno: classic AIMD with slow-start then linear growth. It rarely matters for HFT because traffic is small/bursty, not bulk — you care about per-packet latency, not throughput.
8. Initial cwnd is small (~10 MSS, RFC 6928); a fresh connection's first market-data burst can exceed it, so the kernel paces packets across multiple RTTs. Mitigate: pre-warm the connection with dummy data, tune initcwnd (`ip route ... initcwnd 50`), keep connections persistent (cwnd already grown), or prefer UDP multicast (no cwnd).
9. With ~28K ephemeral ports each held ~60s in TIME_WAIT, you exhaust at roughly ~467 connections/second (28000/60). High-frequency connect/close cycles hit this; fixes are SO_REUSEADDR, connection pooling, and persistent connections.

## UDP & Multicast
1. UDP is connectionless, unreliable, unordered, message-oriented (preserves boundaries), with no flow control and no congestion control. Header is only 8 bytes (src port, dst port, length, checksum) vs TCP's 20+ bytes (seq/ack numbers, flags, window, etc.).
2. (1) One-to-many efficiency — one multicast packet reaches all subscribers (1 packet for 1000 subscribers, not 1000). (2) Latency — no handshake, no head-of-line blocking, no retransmit delays; a slow consumer doesn't slow the feed. (3) Fairness — all subscribers on the same switch get the packet within nanoseconds, so no advantage from connection ordering.
3. Each message carries a sequence number; the receiver tracks the last seen seq. On a gap (e.g. 100 then 102), it can (a) request a retransmit on a separate TCP recovery channel, (b) request a snapshot of current state, or (c) log and ignore if a later message supersedes it. In HFT stale retransmitted data is often worthless — recovering from a snapshot is faster.
4. IGMP (Internet Group Management Protocol) lets hosts join/leave multicast groups and lets routers discover which groups have members. `IP_ADD_MEMBERSHIP` is the socket option a receiver uses to join a group.
5. MTU − IP header − UDP header = 1500 − 20 − 8 = 1472 bytes on Ethernet. Exceeding it causes IP fragmentation, which raises packet-loss probability (losing one fragment loses the whole datagram) and latency. HFT keeps messages well under MTU.
6. `IP_MULTICAST_LOOP` controls whether multicast packets you send are looped back to your own host (default ON). Disable it in production so you don't waste CPU processing your own outbound messages or create feedback loops.
7. When a sender restarts or a new sender joins, all receivers may simultaneously request recovery/snapshots over TCP, creating a burst. Mitigate with staggered/jittered recovery requests, dedicated recovery servers, and rate-limiting.
8. With no flow or congestion control, a fast sender can overwhelm a slow receiver — the RX socket buffer overflows and packets are silently dropped. Defend with large `SO_RCVBUF`, fast draining, and sequence-gap detection/recovery.

## epoll & Event Notification
1. select: O(n) per call, FD_SETSIZE (1024) limit, must rebuild fd_sets each call. poll: O(n), no fixed limit, no rebuild but still scans all. epoll: O(k) where k = ready fds, register once, returns only ready fds. With thousands of connections where only a few are active, O(n) vs O(k) is the difference between ~2µs and ~200µs per wait.
2. A red-black tree of monitored fds (modified by `epoll_ctl` ADD/MOD/DEL), a ready list (doubly-linked, populated by kernel callbacks when an fd becomes ready), and a wait queue of blocked threads. `epoll_wait` sleeps on the wait queue and, when the ready list is non-empty, drains it and copies the ready events to userspace.
3. Level-triggered (default) keeps returning an fd as long as the condition holds ("there IS data") — safe but more syscalls / repeat notifications. Edge-triggered (`EPOLLET`) returns an fd only when its state CHANGES ("new data ARRIVED") — fewer syscalls but you must drain fully.
4. On an edge-triggered event you MUST read in a loop until `EAGAIN`; otherwise leftover data sits in the buffer with no new edge to notify you, and it's "stuck." That's the #1 edge-triggered bug.
5. If multiple threads wait on the same epoll instance, one ready fd can wake many/all of them (spurious wakeups, wasted CPU). `EPOLLONESHOT` disables the fd after one delivery so exactly one thread handles it (must re-arm via `epoll_ctl(MOD)`). `EPOLLEXCLUSIVE` (Linux 4.5+) wakes only one thread with no re-arm, but less control over which/affinity.
6. kqueue (BSD/macOS) is functionally similar but can monitor more event types (files, processes, signals, timers), batch-registers changes and retrieves events in a single `kevent()` call, and uses a filter model (EVFILT_READ/WRITE) vs epoll's bitmask (EPOLLIN/OUT). Both are O(k). Linux → epoll; macOS/BSD → kqueue.
7. epoll maintains the ready list via kernel callbacks fired when an fd becomes ready, so `epoll_wait` just drains the k ready entries — no scan. select/poll must scan all n monitored fds every call to find which are ready.
8. Edge-triggered code that doesn't drain to EAGAIN: data stays in the kernel buffer, no new event fires, and if the peer waits for your response before sending more, you deadlock waiting for an event that never comes.

## Zero-Copy Networking
1. 4 copies, 4 context switches. read(): (1) DMA disk→page cache, (2) CPU copy page cache→user buffer. write()/send(): (3) CPU copy user buffer→socket buffer, (4) DMA socket buffer→NIC. Switches: user→kernel and back for read, then again for write.
2. `sendfile()` keeps data in the kernel — DMA disk→page cache, then DMA gather page cache→NIC — so 2 copies and 2 context switches, and data never enters userspace. Scatter-gather DMA lets the NIC read straight from page-cache pages, eliminating the second copy (true zero-copy).
3. `splice()` moves data between two fds via a kernel pipe buffer with no userspace copy; `vmsplice()` maps userspace memory into a kernel pipe (zero-copy into the kernel); `tee()` duplicates data between two pipe fds without consuming it. Pipeline: socket_in → pipe → socket_out, all in-kernel.
4. `send(fd, buf, len, MSG_ZEROCOPY)` (Linux 4.14+) pins the user pages and DMAs directly from them instead of copying into the socket buffer; the app gets a completion notification (via the error queue) when the buffer is safe to reuse. Worth it only for large sends (>~10KB); the notification overhead isn't worth it for small messages.
5. USE zero-copy for: market-data distribution/multicast fan-out, log shipping, historical replay, large reference-data loads. DON'T use for: order entry (tiny <100-byte messages where setup overhead exceeds the copy cost) or any path where you must modify/encrypt data before sending.
6. Beyond the copy time: (1) cache pollution — memcpy loads source and destination into L1/L2, evicting hot trading data; (2) memory-bandwidth saturation — copies consume bandwidth the compute needs; (3) TLB pressure from touching many pages; (4) pipeline stalls waiting on memory. Cache pollution is often worse than the copy itself.
7. sendfile eliminates userspace copies but still traverses the kernel network stack and only optimizes TX. DPDK eliminates the kernel entirely — direct NIC-memory access via hugepage DMA buffers, true zero-copy for both TX and RX, and no syscall/interrupt overhead — so it's preferred for the hot path.
8. mmap+write gives random access / lets you process data before sending but costs 3 copies (DMA→page cache, CPU→socket buffer, DMA→NIC). sendfile is fewer copies (2) and simpler for pure streaming file→socket, but you can't touch the data in transit.

## DPDK (Kernel Bypass)
1. DPDK is userspace libraries + NIC drivers that bypass the kernel network stack entirely: the NIC DMAs packets into userspace hugepage-backed mbufs and a Poll Mode Driver polls continuously. Kernel path ~7–12µs (or 5–15µs) per packet; DPDK <1µs (~0.8µs) — roughly a 10x improvement — which is why Jump, Citadel, HRT, Two Sigma, Tower deploy it on the critical path.
2. A PMD is a userspace driver that busy-polls the NIC's RX descriptors in a tight loop with no interrupts, no syscalls, no sleeps. Cost: it burns an entire CPU core at 100% even with zero traffic — worth it in HFT (a core costs ~$50/yr of electricity; a microsecond of latency can cost millions in P&L).
3. (1) TLB efficiency — 1GB of 4KB pages = ~262K PTEs and constant TLB misses (~30–100ns each); 2MB hugepages = 512 PTEs that fit in the TLB (~0 misses), 1GB pages = 1 PTE/GB. (2) DMA contiguity — hugepages are physically contiguous, so the NIC can DMA without IOMMU scatter-gather.
4. An mbuf pool (`rte_mempool`) is packet buffers pre-allocated at startup from hugepages; alloc/free is O(1) from a per-core cache ring with no locks. Vs `sk_buff`, which is kmalloc'd per packet on the RX path with allocation jitter. Pre-allocation removes all malloc from the hot path.
5. `rte_ring` is a fixed-size lockless FIFO queue. Power-of-2 size lets index wrapping use a single AND (`idx & mask`) instead of a modulo/division. SPSC mode needs no atomics; MPMC uses CAS. It's the backbone of all DPDK inter-core communication.
6. EAL handles hugepage management, CPU affinity (lcore mapping), PCI device binding (UIO/VFIO), NUMA-aware allocation, and inter-core communication. Startup: parse args → detect topology → map hugepages → bind NICs → launch cores.
7. PMDs burn 100% CPU even at zero traffic; you lose the kernel TCP/IP stack (implement it yourself or use mTCP); it's harder to write and debug; you lose kernel tooling (iptables, SELinux, tcpdump). For HFT the latency win outweighs these.
8. OpenOnload intercepts the socket API via `LD_PRELOAD` — no code changes, ~1.5µs. DPDK requires an API rewrite but reaches ~0.8µs. Many firms use both: DPDK for the hot path (market data/order entry), Onload for "fast enough" paths (risk/position management).

## AF_XDP & io_uring
1. An XDP (eBPF) program runs at the NIC driver level and `XDP_REDIRECT`s selected packets to an AF_XDP socket; packets land in shared memory (UMEM) and userspace reads them directly via ring buffers — near-DPDK performance while staying in the kernel ecosystem.
2. Fill Ring (user→kernel): empty UMEM frame addresses the kernel can fill with incoming packets. RX Ring (kernel→user): frames that now hold received packets (addr+len). TX Ring (user→kernel): frames holding packets to transmit. Completion Ring (kernel→user): TX frames that have been sent and can be reused.
3. UMEM is a contiguous memory region registered with the kernel and divided into equal-sized frames, mapped by both kernel and userspace. The NIC DMAs directly into UMEM frames and userspace reads the same physical pages — no memcpy; the rings only exchange frame descriptors (addresses), not data.
4. AF_XDP keeps partial kernel integration: you retain kernel tools (tcpdump, tc) for debugging, don't need dedicated poll-mode cores, and can bypass selectively for specific traffic via XDP filters (DPDK takes over the whole NIC). It gives ~80% of the performance for ~30% of the operational complexity.
5. io_uring uses two shared-memory ring buffers: the app writes submission-queue entries (SQEs) that the kernel reads directly, and completions appear in the completion queue (CQE) — no per-op syscall. With SQPOLL a kernel thread polls the SQ, eliminating even the `io_uring_enter()` syscall, amortizing syscall cost across many I/O ops.
6. When you want to drop/redirect traffic at line rate before the kernel allocates an sk_buff — e.g. filter to the specific instruments/multicast groups you trade at the earliest point, redirecting them to an AF_XDP socket while letting other traffic pass to the normal stack. Driver-level means zero kernel overhead for filtered-out packets.
7. DPDK: full kernel bypass, ~1–2µs, dedicated poll-mode core, very high complexity. AF_XDP: partial bypass (XDP hook only), ~2–5µs, optional dedicated core, medium complexity. io_uring: syscall batching over the full stack, ~5–10µs, no dedicated core, low-medium complexity.

## RDMA & InfiniBand
1. RDMA (Remote Direct Memory Access) lets one machine's NIC read/write another machine's memory without involving the remote CPU — sub-microsecond transfers with zero remote-CPU overhead, because the NIC implements the transport in hardware and bypasses the kernel stack entirely.
2. Two-sided (SEND/RECV): both sides participate, the receiver must pre-post receive buffers — use for request/response where both sides need to know about each message. One-sided (READ/WRITE): the remote CPU is not involved (it only registers memory + grants access) — use for publishing market data to many consumers, reading remote shared state without interrupting it, or distributed shared memory. One-sided is faster but needs careful memory management.
3. `ibv_reg_mr` pins physical pages so the NIC can DMA safely (pages can't be swapped while the NIC accesses them), programs the NIC's virtual→physical translation table, and creates protection keys (lkey/rkey). Hidden cost: it's expensive (milliseconds for large regions), so you register at startup, not per-message — the #1 surprise for RDMA newcomers.
4. A Queue Pair is a Send Queue + Receive Queue tied to a Completion Queue. The design enables asynchronous operation (post work requests and continue), batching (post many WRs before ringing the doorbell), separation of send/receive paths, and hardware offload (the NIC processes WRs directly). The CQ is a single place to poll all completions.
5. (1) Zero kernel involvement — verbs go from userspace straight to the NIC via a memory-mapped doorbell; (2) the NIC runs the transport protocol in hardware (no software TCP/IP); (3) the DMA engine moves data with no CPU copies; (4) one-sided ops keep the remote CPU off the critical path. Path: app → doorbell → NIC → wire → remote NIC → DMA.
6. InfiniBand: dedicated IB switches, ~0.5–1µs, 200–400Gbps, credit-based flow control, highest cost — used for exchange co-location. RoCE v2: RDMA over Ethernet (UDP/IP), ~1–2µs, IP-routable, ECN/PFC lossless — intra-datacenter. iWARP: RDMA over TCP/IP, ~3–5µs, IP-routable — rarely used.
7. Compare-and-Swap and Fetch-and-Add on remote memory, implemented in NIC hardware. They enable distributed lock-free data structures and remote atomic coordination without involving the remote CPU.

## Network Timestamps
1. `time.time()` ~1ms (logging) < `time.perf_counter()` ~100ns (benchmarking) < `clock_gettime()` ~20–50ns (precise timing) < NIC hardware timestamps ~5–10ns (regulatory/PTP) < FPGA timestamps ~1–5ns (ultra-low latency).
2. `CLOCK_REALTIME` can step forward/backward on NTP adjustments and is slewed by NTP; `CLOCK_MONOTONIC` never goes backward but is still NTP-slewed (up to 500 ppm). `CLOCK_MONOTONIC_RAW` is free of all NTP adjustments, giving the truest interval — a 500 ppm slew would add ~0.5µs error per ms measured, unacceptable at ns scale.
3. Software timestamps are captured in the stack (driver poll, `netif_receive_skb`, socket layer, or userspace after recv) and carry interrupt/scheduling/protocol jitter (~1–50µs). Hardware timestamps are stamped by the NIC PHY/MAC at wire time (accessed via `SO_TIMESTAMPING`), removing all software jitter — ~5–10ns accuracy.
4. The TSC (Time Stamp Counter) is a per-core CPU register (`rdtsc`/`rdtscp`) with ~1ns resolution; preferred because invariant TSC's frequency doesn't change with CPU scaling and `rdtscp` is serializing with core ID. VDSO maps TSC parameters into userspace so `clock_gettime()` runs without a syscall (~15–25ns vs hundreds of ns).
5. `SO_TIMESTAMP` delivers a single software timestamp (struct timeval) via cmsg on received packets. `SO_TIMESTAMPING` is more powerful: TX and RX, software and hardware sources, delivering three timestamps (SW, legacy HW, raw HW) via `struct scm_timestamping` in cmsg — HFT uses it for HW stamps.
6. Four timestamps: t1 (master TX Sync), t2 (slave RX), t3 (slave TX Delay_Req), t4 (master RX). Assuming a symmetric path: offset = ((t2−t1) − (t4−t3)) / 2 (clock difference), delay = ((t2−t1) + (t4−t3)) / 2 (one-way path delay). With HW timestamps t1–t4 are accurate to ~5–10ns, giving sub-100ns sync.
7. NTP: ~1–10ms, software timestamps, works on any network, smears leap seconds. PTP (IEEE 1588): ~10–100ns, hardware timestamps, needs PTP-aware switches, uses TAI (no leap seconds) and compensates asymmetry. PTP's HW timestamps remove the variable kernel/network delay that limits NTP.
8. MiFID II requires all order/trade timestamps accurate to 1 microsecond and traceable to UTC. Firms deploy PTP slaves (linuxptp: ptp4l + phc2sys) with HW-timestamping NICs disciplined to an exchange grandmaster clock (synced to GPS/atomic), then phc2sys syncs the system clock to the NIC's PHC — achieving ~50–100ns.

## Network Tuning for Low Latency
1. UDP: packets are silently dropped (counted as RcvbufErrors in /proc/net/snmp). TCP: a zero window is advertised and the sender is throttled. Size for peak burst (e.g. 200K msgs/s × 500 bytes × 100ms ≈ 10MB); set `SO_RCVBUF` accordingly (kernel doubles it) and raise `net.core.rmem_max`. Monitor with `ss -u`.
2. Interrupt coalescing batches packet arrivals into one IRQ, trading latency for fewer interrupts (`rx-usecs=50` → ~25µs latency but ~80% fewer IRQs). HFT sets `rx-usecs=0` (with `adaptive-rx off`) because every packet is latency-critical and dedicated cores absorb the IRQ cost.
3. Disable batching offloads that delay delivery: TSO (segmentation), GRO and LRO (receive merging) — `ethtool -K eth0 tso off gro off lro off`. Keep checksum offload ON — it saves CPU with no latency cost.
4. RSS (Receive Side Scaling) uses a hardware Toeplitz hash of the 5-tuple to spread flows across NIC RX queues, each raising IRQs on a different CPU. Configure queue count (`ethtool -L`), pin each queue's IRQ (`/proc/irq/N/smp_affinity`), set the indirection table (`ethtool -X`), and pin the trading flow's queue to the same CPU as the app (flow director via `ethtool -N`).
5. Busy polling (`SO_BUSY_POLL`, `net.core.busy_poll`/`busy_read`) makes recv()/epoll_wait spin-poll the NAPI directly instead of waiting for IRQ→softirq→scheduler→context switch. It saves ~3–8µs per packet but burns CPU — use with `isolcpus` + `nohz_full`.
6. Delayed ACKs can hold an ACK up to ~40ms to piggyback; `TCP_QUICKACK` forces an immediate ACK. Catch: it is NOT sticky — the kernel resets it, so you must re-set it after each `recv()` in hot loops.
7. E.g. `net.core.rmem_max`/`wmem_max=16MB` (big buffers), `tcp_timestamps=0` (saves 12 bytes/segment), `tcp_tw_reuse=1` (reuse TIME_WAIT), `tcp_fin_timeout=5`, `tcp_slow_start_after_idle=0`, `busy_poll/busy_read=50`, `somaxconn=65535`, `vm.swappiness=0`, `kernel.numa_balancing=0`, plus CPU isolation (`isolcpus`/`nohz_full`/`rcu_nocbs`).
8. Moderate rings (2048–4096 via `ethtool -G`) balance burst absorption against latency: too-large rings let packets wait/queue in the ring, adding latency; too-small drop under bursts.
