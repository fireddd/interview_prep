# Recall — Phase 7: Network Stack

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track os/phase7_network_stack`.

## Day 51 — Socket Internals
- Q: The socket() syscall creates three linked kernel structures. Name them and what each is for.
  A: struct file (VFS layer — gives you the fd via f_op), struct socket (the
     protocol-independent BSD interface, socket->ops), and struct sock / "sk"
     (the protocol-specific state, sk->sk_prot = tcp_prot). No network activity
     happens yet — socket() just wires up the objects and queues.
- Q: Why does sk_buff carry headroom and tailroom around the packet data?
  A: To add/remove protocol headers without copying. On TX each layer PREPENDS
     its header via skb_push() (moves the data pointer left into headroom); on
     RX each layer STRIPS via skb_pull() (moves data pointer right). Without the
     reserved room every layer would allocate a new buffer and memcpy.
- Q: Walk the receive path from NIC to recv() and say where the latency hides.
  A: NIC DMAs the frame into a ring buffer and raises an IRQ; the driver top-half
     schedules a NAPI softirq; NAPI allocates an sk_buff and calls
     netif_receive_skb -> ip_rcv -> tcp_v4_rcv, which demuxes by 4-tuple, runs
     the TCP state machine, enqueues on sk_receive_queue and wakes the process;
     recv() copies kernel->user and frees the skb. 5-50+us, spread across the
     interrupt, softirq scheduling, indirections, and the final copy.
- Q: What does NAPI solve, and why do HFT systems bypass it?
  A: NAPI switches from interrupt-per-packet to polling under high load, disabling
     IRQs and draining up to a "budget" of packets per poll — this prevents
     interrupt livelock at high packet rates. HFT bypasses it (DPDK userspace
     poll) because it wants deterministic busy-poll latency, not the softirq
     scheduling jitter NAPI still carries.

## Day 52 — TCP Deep Dive
- Q: Why is TCP_NODELAY non-negotiable for HFT, and what exactly is it disabling?
  A: It disables Nagle's algorithm, which buffers a small write while prior data
     is unacknowledged, flushing only at MSS or on ACK. HFT messages are ~100
     bytes and latency-critical; Nagle can hold them until the peer's delayed-ACK
     timer fires — up to ~40-200ms. Extra small packets are irrelevant next to
     that delay.
- Q: How do Nagle and delayed ACKs combine into a latency trap, and how do you kill it?
  A: Sender writes small data (sent), writes more but Nagle buffers it waiting for
     an ACK; the receiver delays its ACK up to 200ms hoping to piggyback; only
     then does the sender flush. Result: ~200ms stall. Fix: TCP_NODELAY on both
     sides, plus TCP_QUICKACK on the receiver to disable delayed ACKs.
- Q: What is TIME_WAIT for, and why does it hurt a trading app restart?
  A: The side that initiates close waits 2*MSL (~60s) to (1) retransmit the final
     ACK if lost and (2) block stale segments from being accepted by a new
     connection on the same 4-tuple. On restart the old connection is stuck in
     TIME_WAIT, so bind() to the same port fails for 60s. Fix: SO_REUSEADDR,
     tcp_tw_reuse, and persistent connections.
- Q: HFT traffic is bursty-small, not bulk — so why does the congestion window still bite?
  A: cwnd starts small (~10 MSS) and grows over RTTs. A fresh connection's first
     market-data burst can exceed the initial cwnd, so the kernel paces packets
     across multiple RTTs. Mitigations: pre-warm the connection, tune initcwnd,
     keep connections persistent so cwnd has grown, or use UDP multicast which has
     no congestion window.

## Day 53 — UDP & Multicast
- Q: Why do exchanges distribute market data over UDP multicast rather than TCP?
  A: One-to-many efficiency (one packet reaches all subscribers vs one per TCP
     connection), lower latency (no handshake, no head-of-line blocking, no
     retransmit delays — a slow consumer doesn't slow everyone), and fairness (all
     receivers on the same switch get the packet within nanoseconds, so connection
     ordering can't create an edge).
- Q: UDP has no ordering or delivery guarantees, so how does a feed handler cope with a gap?
  A: Every message carries a sequence number; the receiver tracks the last seen
     one. On a gap it either requests a retransmit over a separate TCP recovery
     channel, requests a full snapshot, or ignores it if a later message
     supersedes the missed one. In HFT a stale retransmit is often worthless — a
     snapshot recovers faster.
- Q: What is the practical max UDP payload before you pay a penalty, and what's the penalty?
  A: Theoretical max is 65,507 bytes, but the practical limit is one MTU:
     1500 - 20 (IP) - 8 (UDP) = 1472 bytes on Ethernet. Beyond that you trigger IP
     fragmentation, which raises loss probability (one lost fragment drops the whole
     datagram) and latency. HFT keeps messages well under MTU.
- Q: Why disable IP_MULTICAST_LOOP in a production sender?
  A: By default multicast packets you send are looped back to the sending host. A
     production sender disables loopback so it doesn't waste CPU processing its own
     outbound messages or create feedback loops.

## Day 54 — epoll Deep Dive
- Q: Why does epoll beat select/poll at scale — quantify the complexity difference.
  A: select/poll are O(n) in total monitored fds: the kernel copies the fd set in/out
     and you scan all of them every call. epoll is O(k) in ready fds — you register
     once with epoll_ctl (an rbtree insert), kernel callbacks move ready fds onto a
     ready list, and epoll_wait returns only those. With 10k idle connections and
     3 active, epoll touches 3, not 10,003.
- Q: Contrast level-triggered vs edge-triggered, and the one bug edge-triggered invites.
  A: Level-triggered re-fires as long as data remains readable (safe, but more
     wakeups). Edge-triggered (EPOLLET) fires only on a state transition — one event
     per arrival. The bug: if you don't read until EAGAIN, leftover data sits in the
     buffer with no new edge to notify you, and if the peer waits for your reply you
     deadlock. Always drain to EAGAIN under EPOLLET.
- Q: What is the thundering herd on a shared epoll, and how does EPOLLONESHOT fix it?
  A: Multiple threads block on the same epoll instance; one ready fd wakes several,
     but only one can handle it — wasted wakeups. EPOLLONESHOT disables the fd after
     delivering one event, so exactly one thread handles it; you must re-arm with
     epoll_ctl(MOD) afterward. EPOLLEXCLUSIVE (4.5+) is the lighter alternative that
     wakes just one thread with no re-arm.
- Q: What backs an epoll instance internally, and why those structures?
  A: A red-black tree of monitored fds (O(log n) add/mod/del), a doubly-linked ready
     list that kernel callbacks populate when an fd becomes ready (so epoll_wait just
     drains it, no scan), and a wait queue of blocked threads woken when the ready
     list is non-empty.

## Day 55 — Zero-Copy Networking
- Q: How does sendfile() cut the copy count versus a read()+send() loop, and its limits?
  A: read()+send() does 4 copies (DMA disk->page cache, CPU page cache->user, CPU
     user->socket buf, DMA socket buf->NIC) and 4 context switches. sendfile keeps
     data in the kernel: DMA to page cache, then DMA (scatter-gather) straight to the
     NIC — 2 copies, 2 switches, never entering userspace. Limits: file-to-socket
     only, you can't modify the data in transit.
- Q: In HFT, where do you use zero-copy and where is it a mistake?
  A: Use it for bulk one-way transfer — multicast market-data fan-out, log shipping,
     historical replay, reference-data loads. Don't use it for order entry: messages
     are <100 bytes, so the zero-copy setup overhead exceeds the copy it saves, and
     you can't touch/encrypt the data mid-flight.
- Q: Beyond the raw cycles it burns, why does an extra memcpy hurt HFT latency?
  A: Cache pollution — memcpy pulls source and destination into L1/L2, evicting the
     hot data the trading logic needs. It also saturates memory bandwidth (modern
     CPUs are often bandwidth-bound), adds TLB pressure from touching many pages, and
     stalls the pipeline waiting on memory. The eviction is frequently worse than the
     copy time itself.
- Q: How does DPDK's zero-copy differ from sendfile's, and why prefer it on the hot path?
  A: sendfile removes userspace copies but still traverses the kernel network stack
     and only optimizes TX of files. DPDK maps NIC memory into userspace over
     hugepage DMA buffers — true zero-copy for both TX and RX — and additionally
     eliminates syscalls and interrupt processing. For the trading hot path that
     whole-stack bypass matters more than saving one copy.

## Day 56 — DPDK
- Q: What is DPDK's core trick, and roughly what latency does it buy versus the kernel?
  A: It bypasses the kernel network stack entirely: the NIC DMAs packets into
     userspace hugepage-backed mbufs, and a Poll-Mode Driver spins on the RX
     descriptor ring with zero syscalls and zero interrupts. NIC-to-app drops from
     ~5-15us (kernel) to <1us — roughly a 10x improvement with near-zero jitter.
- Q: What is the cost of DPDK's poll-mode design, and why accept it in HFT?
  A: A PMD burns a full CPU core at 100% even with zero traffic, you lose the kernel
     TCP/IP stack (implement it yourself or use mTCP), lose iptables/tcpdump, and the
     code is harder to write and debug. HFT accepts it because a dedicated core costs
     ~$50/yr in electricity while one microsecond of latency can cost millions in P&L.
- Q: Why does DPDK require hugepages — give both reasons.
  A: TLB coverage: 1GB of 4KB pages needs 262K PTEs and thrashes the TLB, while 2MB
     pages need only 512 (fits in TLB, near-zero misses). And DMA contiguity:
     hugepages are physically contiguous, which the NIC needs to DMA without IOMMU
     scatter-gather.
- Q: How does an mbuf differ from an sk_buff, and why does that matter for jitter?
  A: mbufs are pre-allocated at startup from hugepages and handed out O(1) from a
     per-core cache ring with no locks; sk_buffs are kmalloc'd per packet on the
     receive path with allocation jitter. Pre-allocation removes all malloc from the
     hot path, giving deterministic latency.

## Day 57 — Kernel Bypass: AF_XDP & io_uring
- Q: Why might an HFT firm pick AF_XDP over DPDK?
  A: AF_XDP keeps partial kernel integration: you keep tcpdump/tc for debugging,
     don't need dedicated poll-mode cores, and can selectively bypass only chosen
     traffic via an XDP filter instead of taking over the whole NIC. It gives roughly
     80% of DPDK's performance for ~30% of the operational complexity.
- Q: Name the four AF_XDP rings and the direction each moves.
  A: Fill ring (user->kernel): empty UMEM frame addresses for the kernel to fill.
     RX ring (kernel->user): frames now holding received packets, with length.
     TX ring (user->kernel): frames the app wants transmitted.
     Completion ring (kernel->user): TX frames that have been sent and can be reused.
- Q: What is UMEM and why does it enable zero-copy?
  A: UMEM is a contiguous memory region registered with the kernel and divided into
     equal frames, mapped by both kernel and userspace to the same physical pages. The
     NIC DMAs directly into UMEM frames and userspace reads the same memory — the
     rings only exchange frame descriptors (addresses), never the data itself.
- Q: How does io_uring cut syscall overhead for I/O?
  A: Two shared-memory ring buffers — a submission queue the app writes SQEs into and
     a completion queue the kernel writes CQEs into — let you submit and reap I/O
     without a syscall per operation, batching many ops. With SQPOLL a kernel thread
     polls the SQ, eliminating even the io_uring_enter() call.

## Day 58 — RDMA & InfiniBand
- Q: What makes RDMA sub-microsecond — list the mechanisms.
  A: Zero kernel involvement on the data path (verbs go userspace->NIC via
     memory-mapped doorbell registers), the NIC implements the transport in hardware
     (no software TCP/IP), a DMA engine moves data with no CPU copies, and for
     one-sided ops the remote CPU isn't on the critical path at all.
- Q: Contrast one-sided vs two-sided RDMA and when you'd use each.
  A: Two-sided (SEND/RECV) has both sides participate — the receiver must pre-post
     buffers; use it for request/response where both need to see each message.
     One-sided (READ/WRITE) doesn't involve the remote CPU at all — the remote just
     registers memory and grants access; use it to publish market data to many
     consumers or read remote state without interrupting it. One-sided is faster but
     needs careful memory management.
- Q: Why is memory registration (ibv_reg_mr) the hidden cost of RDMA?
  A: It pins physical pages so they can't be swapped while the NIC DMAs them, programs
     the NIC's virtual->physical translation table, and creates protection keys
     (rkey/lkey). This is expensive (milliseconds for large regions), so it must be
     done once at startup, never per-message — the classic RDMA newcomer trap.
- Q: Why is a Queue Pair split into Send/Receive queues with a Completion Queue?
  A: It enables asynchronous, batched, hardware-offloaded I/O: you post work requests
     and continue without blocking, batch multiple WRs before ringing the doorbell,
     keep send and receive paths independent, and let the NIC process WRs directly
     from the queues, with the CQ as a single place to poll all completions.

## Day 59 — Network Timestamps
- Q: Why use CLOCK_MONOTONIC_RAW for latency benchmarking instead of REALTIME or MONOTONIC?
  A: CLOCK_REALTIME can step forward/backward on NTP adjustments (could make a 1us op
     look like 500ms or go negative). CLOCK_MONOTONIC never steps back but is still
     slewed by NTP (up to 500 ppm ≈ 0.5us error per ms). CLOCK_MONOTONIC_RAW is free of
     all NTP slewing, giving the truest interval — essential at ns granularity.
- Q: Why do hardware NIC timestamps beat software timestamps, and by how much?
  A: HW timestamps are captured at the PHY/MAC at wire time, removing all software
     jitter — interrupt latency, kernel scheduling delay, and stack processing time.
     Accuracy is ~5-10ns vs ~1-50us for software timestamps taken later in the stack.
     Requested via SO_TIMESTAMPING, delivered as cmsg ancillary data.
- Q: Why is the TSC + VDSO the preferred clock read for HFT?
  A: Invariant TSC ticks at a constant rate regardless of frequency scaling, gives
     ~1ns resolution, and the VDSO maps its parameters into userspace so
     clock_gettime() reads it without a syscall — ~15-25ns vs hundreds of ns for a
     real syscall. rdtscp adds serialization plus a core ID.
- Q: How does PTP reach sub-100ns sync where NTP gets ~1ms, and why does HFT need it?
  A: PTP exchanges four hardware timestamps (t1 master TX, t2 slave RX, t3 slave TX,
     t4 master RX) and computes offset = ((t2-t1)-(t4-t3))/2 assuming symmetric delay.
     With NIC HW timestamping those are accurate to ~5-10ns. HFT needs it because
     MiFID II requires order timestamps accurate to 1us and traceable to UTC.

## Day 60 — Network Tuning for Low Latency
- Q: What does setsockopt(SO_RCVBUF, N) actually reserve, and what happens on overflow?
  A: The kernel stores 2*N to cover sk_buff overhead (use SO_RCVBUFFORCE to bypass the
     doubling and the rmem_max cap). On overflow: UDP silently drops packets
     (RcvbufErrors), TCP advertises a zero window and throttles the sender. Size UDP
     buffers for peak burst (rate * msg size * burst window).
- Q: Explain the interrupt-coalescing tradeoff and the HFT setting.
  A: Coalescing (ethtool -C rx-usecs) batches packet arrivals into one IRQ — fewer
     interrupts but early packets wait for the timer, adding per-packet latency
     (rx-usecs=50 ≈ 25us). HFT sets rx-usecs=0, adaptive-rx off: an interrupt per
     packet, because every packet is latency-critical and dedicated cores absorb the
     IRQ cost.
- Q: Why does HFT disable TSO/GRO/LRO but keep checksum offload on?
  A: TSO/GRO/LRO all batch packets for throughput — GRO/LRO merge small segments and
     TSO splits large ones — and batching delays individual delivery (a merged
     market-data update inherits the later packet's arrival time). Checksum offload
     saves CPU with no latency cost, so it stays on.
- Q: What does busy polling (SO_BUSY_POLL) buy and cost, and when is it worth it?
  A: recv()/epoll_wait spin-poll the NAPI driver directly, skipping the
     IRQ->softirq->scheduler->context-switch path, saving ~3-8us per packet. It burns
     CPU. Worth it when latency matters more than CPU and you have isolated/dedicated
     cores (isolcpus + nohz_full) — standard in HFT, wrong for a general web server.
