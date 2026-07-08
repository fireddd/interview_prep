# Pop Quiz — Computer Networks, Phase 9: Low-Latency Networking

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech kernel-bypass`

<!-- FORMAT: `## Tech — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Tech` + number. -->

## Latency Anatomy — `day_64_latency_anatomy.py`
1. Name the four latency components between two endpoints and define each in one line (propagation, serialization, switching, kernel).
2. Why does light travel ~31% slower in fiber than microwave through air, and what does that buy an HFT firm on the Chicago–NY route?
3. What's the difference between propagation delay and serialization delay, and which one depends on packet size?
4. Cut-through vs store-and-forward switching — how does each work, the latency difference, and the trade-off?
5. Walk the kernel receive path: what are the big latency contributors from wire to application, and roughly the total?
6. What is the single largest latency contributor in the kernel stack (often by default), and how do you kill it?
7. Given a 2 µs tick-to-trade budget, why is the kernel stack ruled out, and how do you allocate the budget?
8. For a 64-byte packet on 10G, roughly what are the serialization delay, a cut-through switch hop, and kernel-vs-bypass NIC-to-app latency?

## NIC Architecture — `day_65_nic_architecture.py`
1. What is a descriptor ring, and what do the head and tail pointers represent (who owns each)?
2. What happens when the RX ring fills up, and how do you detect it?
3. What is DMA in the receive path, and what does zero-copy mean relative to the traditional 2–3 copy path?
4. What is the IOMMU, and why might an HFT firm disable it?
5. What is RSS, and how does Flow Director go beyond it for market data?
6. What is interrupt coalescing, what do rx-usecs / rx-frames control, and what does HFT set them to?
7. Explain NAPI and why it prevents interrupt storms.
8. Which NIC offloads do you enable vs disable for HFT, and why (checksum, TSO/GRO/LRO, PTP timestamping)?

## DPDK & Kernel Bypass — `day_66_dpdk.py`
1. Why does the kernel network stack cost 5–30 µs per packet, and what does DPDK do about it?
2. How does a poll-mode driver (PMD) achieve lower latency than interrupt-driven I/O, and what's the cost?
3. What does EAL (`rte_eal_init`) do at startup, and what's UIO vs VFIO?
4. How does DPDK achieve zero-allocation packet processing on the hot path (mbuf pools)?
5. Why does DPDK require hugepages? Give the TLB argument.
6. Why is NUMA awareness non-negotiable for DPDK, and what's the cross-NUMA penalty?
7. Name the kernel boot parameters you'd set for a DPDK HFT box and what each does.
8. What are the trade-offs / downsides of DPDK vs the kernel stack?

## XDP & AF_XDP — `day_67_af_xdp.py`
1. What is XDP, where does it run, and why is that placement fast?
2. What is AF_XDP, and how does it differ from XDP?
3. Name the five XDP actions and one HFT use for each of DROP / REDIRECT / TX.
4. Name the four AF_XDP rings and the direction/role of each.
5. What is UMEM, and what's the difference between zero-copy and copy mode?
6. Why is XDP faster than iptables/nftables for filtering?
7. When would you choose AF_XDP over DPDK for an HFT system?
8. How does XDP handle a multi-queue NIC to deliver per-queue AF_XDP sockets pinned to CPUs?

## RDMA — `day_68_rdma.py`
1. What is the fundamental difference between RDMA and TCP/IP networking?
2. What are one-sided operations (RDMA Read/Write), and why are they the killer feature for HFT?
3. What is a Queue Pair, and how does it differ from a socket? Name its state machine.
4. Why must memory be registered for RDMA, and what are the implications for the hot path?
5. Compare InfiniBand, RoCE v2, and iWARP for HFT (latency + requirements).
6. What is a Protection Domain and why does RDMA need one?
7. What are RDMA atomics (CAS, Fetch-and-Add) used for?
8. Sketch an RDMA-based market-data or risk-check architecture and why the target CPU stays free.

## PTP & Hardware Timestamps — `day_69_ptp_timestamps.py`
1. Why is NTP insufficient for HFT and what accuracy does PTP with hardware timestamping achieve?
2. Explain the four PTP timestamps T1–T4 and the offset/delay formulas.
3. What assumption do those formulas make, and what happens when it's violated?
4. Hardware vs software timestamps — where is each captured and what's the jitter difference?
5. What is `SO_TIMESTAMPING` and how would you use it in a trading system?
6. What are the four clock domains in an HFT system, and how do phc2sys / TSC fit?
7. Boundary Clock vs Transparent Clock — what does each do?
8. What is the PTP clock hierarchy and how does BMCA choose the grandmaster?

## Network Tuning for Low Latency — `day_70_network_tuning.py`
1. What do SO_RCVBUF / SO_SNDBUF do, and what's the trade-off of too-small vs too-large buffers? (Note the kernel doubling.)
2. What's the trade-off of interrupt coalescing for latency, and what does HFT set?
3. RSS vs RPS vs RFS — what's the difference and the HFT preference order?
4. How does busy polling reduce latency vs interrupt-driven I/O, and what's the cost?
5. Why disable `tcp_timestamps` and `tcp_sack` in an HFT data center?
6. What is `net.core.netdev_max_backlog` and what happens when it's too small?
7. Why disable GRO/GSO/TSO for latency-sensitive paths?
8. What's the CPU-level tuning checklist (isolation, pinning, C-states, frequency)?

## Multicast Optimization — `day_71_multicast_optimization.py`
1. How does multicast IP-to-MAC mapping cause collisions, and why does it matter for HFT? (How many IPs share a MAC?)
2. What happens when you exceed the NIC's multicast filter slots?
3. How does kernel bypass improve multicast receive latency, and by roughly how much?
4. What is head-of-line blocking in multicast and how do you avoid it?
5. How are exchange market-data feeds typically distributed (dual feed, groups, snapshot)?
6. What is PGM and why do HFT firms usually avoid it?
7. What is IGMP snooping and why must it be enabled in the data center?
8. SSM vs ASM — what's the difference and why is SSM preferred for exchange feeds?

## Network Debugging — `day_72_network_debugging.py`
1. Walk the five drop points from wire to application and the tool/counter that reveals each.
2. What's the systematic (bottom-up) methodology for diagnosing packet loss?
3. Which `ethtool -S` counters matter most for HFT, and what does `rx_pause_frames` indicate?
4. In `ss -nmpti`, what do Recv-Q, Send-Q, and sk_drops each tell you?
5. What do the columns of `/proc/net/softnet_stat` mean, and which two are critical?
6. How do you find TCP retransmissions, and what's the HFT threshold?
7. Why is a socket-buffer overflow silent for UDP but not TCP, and how do you detect it?
8. What's the caveat about running tcpdump on a production trading box, and how do you mitigate it?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Latency Anatomy
1. **Propagation** = time for the signal to travel the medium (distance ÷ speed, ~4.9 µs/km in fiber). **Serialization** = time to push all bits onto the wire (packet_bits ÷ link_rate). **Switching** = time a switch takes to forward (cut-through ~100–500 ns, store-and-forward µs). **Kernel** = software receive path (IRQ, protocol, copies, context switch), ~5–30 µs.
2. Fiber's refractive index (~1.47) slows light to ~68% of vacuum speed; microwave through air is ~99.97% of c. Over the ~1,200 km CME↔NYSE gap that's ~5 ms round-trip, so firms build microwave towers despite lower bandwidth and weather sensitivity.
3. Propagation = how long the signal takes to *arrive* (distance/speed, independent of packet size). Serialization = how long the sender takes to *transmit* all bits (`bits/link_rate`) — this one scales with packet size.
4. Store-and-forward receives the entire frame, validates the FCS, then forwards (latency grows with frame size, 3–10 µs). Cut-through reads just the 14-byte destination-MAC header and starts forwarding immediately (~100–500 ns, near-constant vs size). Trade-off: cut-through can't catch a bad FCS, so corrupted frames propagate — acceptable in a clean co-lo.
5. NIC DMA (≈free) → hardware IRQ (~1–5 µs) → NAPI softirq + skb alloc (~0.5–2 µs) → IP/netfilter (~0.2–0.5 µs) → UDP/TCP (~0.2–3 µs) → socket buffer copy (~0.1–0.5 µs) → context switch to wake app (~1–5 µs) → syscall (~0.1–0.2 µs) → copy to user (~0.1–0.5 µs). Total ~5–30 µs.
6. IRQ coalescing (on by default) — the NIC waits to batch packets, adding 50–100+ µs. Disable with `ethtool -C eth0 rx-usecs 0 rx-frames 1`; after that, IRQ delivery and context switches (~1–5 µs each) dominate, and kernel bypass eliminates them.
7. The kernel alone consumes 5–15 µs — more than the whole budget. Use kernel bypass (~300–500 ns NIC-to-app), cut-through switching (~100–200 ns), negligible co-lo wire (~100–200 ns), leaving ~800–1200 ns for signal + risk logic. FPGA can push compute to ~100–300 ns.
8. Serialization ≈ 51.2 ns (64×8 / 10e9); cut-through hop ≈ 100–500 ns (Arista 7130 sub-100 ns); NIC-to-app ≈ 5–15 µs kernel vs ~200–500 ns bypass.

## NIC Architecture
1. A descriptor ring is a circular buffer of fixed-size descriptors, each pointing to a packet buffer in host memory. HEAD is hardware-owned (NIC advances it as it fills/drains); TAIL is software-owned (driver advances it as it posts/queues). Slots between them denote ownership.
2. The NIC has no descriptors to DMA into, so it silently drops incoming packets. Detect via `ethtool -S` → `rx_missed_errors` / `rx_no_buffer_count`. Fix: larger rings, pin NAPI to a core, or kernel bypass.
3. DMA lets the NIC write packet data straight to host memory over PCIe with no CPU involvement. Zero-copy means the packet goes wire→NIC→DMA→userspace with only that one DMA copy (via mmap/AF_XDP/DPDK), versus the traditional DMA→skb→copy_to_user chain of 2–3 copies.
4. The IOMMU (Intel VT-d / AMD-Vi) translates device DMA addresses to physical addresses and isolates the device to mapped regions. HFT firms sometimes disable it (`intel_iommu=off`) because it adds ~100 ns per DMA — trading memory-safety for latency.
5. RSS (Receive Side Scaling) hashes the packet 4-tuple (Toeplitz) and spreads packets across RX queues, each pinned to a core. Flow Director adds exact-match rules to steer a *specific* feed (e.g., ITCH on port 30001) to a specific queue/core for guaranteed cache locality.
6. Coalescing batches multiple packets into one interrupt to cut CPU overhead. `rx-usecs` = max microseconds to wait, `rx-frames` = max packets to accumulate; the IRQ fires on whichever hits first. HFT sets `rx-usecs 0 rx-frames 1` (interrupt per packet) and busy-polls.
7. NAPI is Linux's hybrid interrupt+polling model: first packet raises an IRQ, the ISR then disables IRQs and polls the ring (up to a budget, default 64) so subsequent packets need no interrupt. Low latency under light load, no interrupt storm under heavy load.
8. **Enable** checksum offload (saves CPU, no latency cost) and PTP timestamping (essential for measurement). **Disable** TSO/GRO/LRO on latency paths — they batch/coalesce packets, adding delay. Principle: enable offloads that cut per-packet CPU without adding batching delay.

## DPDK & Kernel Bypass
1. The kernel path pays for syscalls (~200–500 ns), sk_buff allocation, protocol processing, interrupts, context switches, and copies — 5–30 µs total. DPDK moves the whole stack to userspace: maps the NIC directly (UIO/VFIO), polls instead of interrupting, and pre-allocates buffers, giving ~0.3–1 µs.
2. A PMD dedicates a core to a tight `rx_burst()` loop, so it eliminates interrupt delivery (~3–5 µs IRQ→ISR→softirq chain), the context switch (the poll thread *is* the processing thread), and kernel involvement (direct DMA-ring access). Cost: 100% CPU on the polling core even when idle.
3. `rte_eal_init()` parses args (cores, memory channels), sets up hugepage memory, scans the PCI bus, unbinds the NIC from the kernel driver and rebinds to UIO/VFIO, and creates one pinned pthread per lcore. UIO = no IOMMU, less safe, legacy; VFIO = IOMMU-protected, production-recommended.
4. It pre-allocates a fixed pool of rte_mbufs from hugepage memory at init, with a per-core cache. On the fast path, alloc/free is a ~10 ns pointer swap from/to the per-core cache ring — no kmalloc, no locks — vs ~200 ns sk_buff allocation with SLAB contention.
5. Packet buffer pools are large (1–4 GB). With 4 KB pages a 1 GB pool needs ~262K TLB entries (far exceeding the ~1024 available → guaranteed misses, each ~30–50 ns for a 4-level walk). 2 MB pages need only 512 entries, 1 GB pages just 1 — so the pool fits in the TLB.
6. A cross-NUMA DRAM access adds ~70–100 ns over local. If the poll thread is on node 0 but the NIC is on node 1, every DMA-buffer touch crosses QPI/UPI — catastrophic for a ~200 ns poll budget. Pin cores and mbufs to the NIC's NUMA node.
7. `isolcpus` (remove cores from the scheduler), `nohz_full` (stop timer ticks), `rcu_nocbs` (move RCU callbacks off), `hugepagesz=1G hugepages=N` (buffer pools), `iommu=pt` (passthrough DMA), `intel_idle.max_cstate=0`/`processor.max_cstate=0` (no C-states; wakeup ~10 µs).
8. You lose kernel protocol support (must implement TCP/UDP yourself), dedicated cores burn 100% CPU even idle, standard tools (tcpdump, netstat) don't see the NIC, debugging is harder, and you lose kernel security (iptables). For HFT these are worth it.

## XDP & AF_XDP
1. XDP runs an eBPF program inside the NIC driver, on the raw frame, *before* sk_buff allocation — the most expensive kernel step (~200–400 ns saved). It's JIT-compiled to native code, so a decision (drop/redirect/pass) happens in ~100 ns.
2. XDP is the *hook point* that decides what to do with each packet; AF_XDP is a *socket family* that delivers XDP-redirected packets to userspace via shared-memory rings (UMEM). XDP decides, AF_XDP transports (when the program returns XDP_REDIRECT to an XSK map).
3. XDP_PASS (continue to kernel stack), XDP_DROP (fastest filter — drop unwanted multicast at line rate), XDP_TX (hairpin back out same NIC — hardware-like latency probe/echo), XDP_REDIRECT (to another NIC/CPU/AF_XDP socket — steer feeds to fast path), XDP_ABORTED (error + tracepoint).
4. FILL (user→kernel: addresses of empty UMEM frames to fill), RX (kernel→user: descriptors of received packets), TX (user→kernel: packets to transmit), COMPLETION (kernel→user: confirms transmitted frames so user recycles them). All lock-free SPSC.
5. UMEM is a contiguous mmap'd memory region divided into fixed-size frames, shared between kernel and userspace; ring entries are offsets into it. Copy mode: kernel memcpys from driver buffers to UMEM (~5–10 µs, any driver). Zero-copy: NIC DMAs directly into UMEM (~1–2 µs, requires driver support).
6. iptables/nftables operate on sk_buffs *after* full stack processing. XDP runs before sk_buff allocation, on the raw xdp_buff with direct pointers, JIT-compiled — a simple drop can run at 100 Gbps line rate while iptables saturates the CPU first.
7. When you need kernel networking for management/SSH/monitoring alongside the fast path, want hot-reloadable filtering (atomic eBPF swap, no restart), want standard tools (tcpdump, bpftool), and a 1–3 µs latency budget is acceptable. Choose DPDK when sub-µs is non-negotiable and you can dedicate cores/ports.
8. Each AF_XDP socket binds to a specific queue ID; the XDP program uses `ctx->rx_queue_index` to redirect into the matching socket via an XSKMAP. This gives per-queue sockets pinned to specific CPUs, eliminating cross-core traffic.

## RDMA
1. TCP/IP needs the kernel on both sides for every packet (syscalls, sk_buff, protocol, interrupts). After setup, RDMA lets the NIC (HCA) read/write remote memory directly via DMA with no kernel or CPU in the data path — no syscalls, copies, context switches, or interrupts — reaching sub-µs latency.
2. RDMA Read/Write let an initiator access a remote machine's memory *without the remote CPU being involved at all* — the remote HCA does the DMA. For HFT: the target's CPU stays free (no interrupts), latency is deterministic (~0.7–1.5 µs), and you can read shared state (price, risk limit) without disturbing the remote app.
3. A QP is RDMA's communication endpoint (like a socket) with a Send Queue and Receive Queue; work requests are posted via doorbell writes (no syscall). Unlike a socket it supports one-sided ops and atomics and has an explicit state machine: RESET → INIT → RTR → RTS.
4. RDMA bypasses the kernel, so the HCA needs its own virtual→physical mapping; registration pins pages (no swap) and loads that mapping into HCA hardware, returning lkey/rkey. It's slow (10 µs–1.5 ms) so it must be done at startup, never on the hot path — pre-register buffer pools.
5. InfiniBand: ~0.5 µs, dedicated fabric (IB switches/HCAs), highest cost. RoCE v2: ~1–2 µs over Ethernet with UDP/IP encapsulation (routable, needs lossless PFC/ECN) — most practical. iWARP: ~3–5 µs over TCP, works without lossless Ethernet but too slow for latency-sensitive HFT.
6. A PD is an isolation container; all QPs and MRs belong to one, and a QP can only touch MRs in the same PD. Since RDMA bypasses kernel access control, without PDs any process holding an rkey could DMA into any registered memory.
7. Atomic Compare-and-Swap and Fetch-and-Add on remote memory, serialized at the target HCA — used for distributed locking and unique sequence numbers (Fetch-and-Add returns the old value, guaranteeing uniqueness) with no server-side software.
8. A market-data server registers a ring buffer as an MR and shares the rkey/address; it RDMA-Writes updates to each subscriber (or subscribers RDMA-Read a sequence number and new data). The server/target CPU is never interrupted — subscribers poll their local memory — so it scales to many readers with ~1 µs latency.

## PTP & Hardware Timestamps
1. NTP achieves ~1–10 ms (internet) or ~100 µs (LAN); HFT needs sub-µs for MiFID II compliance (1 µs), one-way latency measurement, and cross-exchange event ordering. PTP (IEEE 1588) with hardware timestamps achieves 10–100 ns because timestamps are captured at the NIC PHY, eliminating kernel jitter.
2. T1 = master TX Sync, T2 = slave RX Sync, T3 = slave TX Delay_Req, T4 = master RX Delay_Req. Path delay = ((T2−T1) + (T4−T3)) / 2; clock offset = ((T2−T1) − (T4−T3)) / 2. The slave corrects its clock by the offset.
3. They assume symmetric path delay (same each direction). If forward = 300 ns and reverse = 700 ns, the computed delay (500 ns) is fine but the offset carries a ~200 ns error (half the asymmetry). Mitigate with Transparent Clocks, static asymmetry correction, or profiles like G.8275.1.
4. Software timestamps are taken by the kernel as the packet traverses the stack — subject to scheduling/interrupt/cache jitter of 1–50 µs. Hardware timestamps are captured at the NIC PHY the moment the packet crosses the wire — < 10 ns jitter. HFT always uses `SOF_TIMESTAMPING_*_HARDWARE`.
5. A Linux socket option enabling per-packet timestamps at TX/RX hardware and software points; timestamps arrive as ancillary data (cmsg) on `recvmsg()`. In trading, enable RX/TX hardware + raw-hardware flags to get NIC-level TX/RX timestamps on every order and market-data packet for sub-µs latency measurement without capture appliances.
6. (1) Exchange time (GPS-traceable, in reports), (2) NIC PHC (PTP-synced, captures wire timestamps), (3) system clock (CLOCK_REALTIME, synced to PHC by phc2sys, used for `clock_gettime`), (4) CPU TSC (monotonic, not wall-clock, for low-overhead interval timing). Use HW timestamps for network hops, TSC for app processing, system clock for reporting.
7. A Boundary Clock terminates PTP on each port and runs its own sync — full slave upstream, master downstream — so each segment is independently synchronized (better jitter isolation). A Transparent Clock doesn't sync its own clock; it measures residence time in the switch and adds a correction field to PTP messages (simpler).
8. Grandmaster (GPS-disciplined) → Boundary/Transparent Clocks (switches) → Ordinary Clocks (servers). BMCA (Best Master Clock Algorithm) elects the grandmaster by Priority1, clock class, accuracy, variance, Priority2, then clock identity (MAC) as the final tiebreaker.

## Network Tuning for Low Latency
1. They're the per-socket kernel send/receive buffers absorbing bursts. Too small → drops under burst; too large → data sits longer, adding tail latency. HFT uses moderate buffers with a fast-draining app. Note the kernel *doubles* the setsockopt value for bookkeeping, and rmem_max/wmem_max cap it.
2. Coalescing batches packets into one IRQ (less CPU) but the first packet in a batch eats up to the coalescing timer of extra latency (e.g., +50 µs). HFT can't tolerate that, so it sets `rx-usecs 0 rx-frames 1` (interrupt immediately) and dedicates cores to absorb the load.
3. RSS = hardware hashes the 5-tuple to spread packets across RX queues/cores. RPS = software version for NICs without RSS (softirq + IPI, less efficient). RFS = RPS that also steers to the CPU running the owning socket (cache locality). HFT preference: RSS > RFS > RPS > single-queue.
4. Interrupt-driven pays IRQ → ISR → softirq → socket buffer → wake (context switch, ~5–10 µs). Busy polling (`SO_BUSY_POLL`) has the app thread spin directly on the NIC's NAPI poll, picking up packets on DMA with no interrupt or context switch — saves 5–10 µs. Cost: 100% CPU on the polling core.
5. `tcp_timestamps` adds 12 bytes and processing per segment; its purpose (PAWS + RTT estimation) is moot in a DC with RTT < 1 ms. `tcp_sack` adds retransmission-engine complexity and header bytes; on a near-lossless fabric fast retransmit suffices. Small savings compound over millions of pps.
6. It's the per-CPU backlog queue where the driver places incoming sk_buffs after the IRQ but before the stack processes them. Too small and a burst overflows it → packets silently dropped (no error). In HFT this means missed ticks; monitor `/proc/net/softnet_stat` col 2 and raise to 30000–65536.
7. GRO coalesces received segments before delivery (adds aggregation delay); GSO/TSO batch outgoing data into large segments (adds delay to first bytes). Great for throughput, bad for HFT where each packet should move individually with minimal delay. `ethtool -K eth0 gro off gso off tso off`.
8. `isolcpus` to remove trading cores from the scheduler, pin app threads (`taskset`), pin IRQs to *separate* cores, disable frequency scaling (`cpupower ... performance`), disable C-states (`processor.max_cstate=0 intel_idle.max_cstate=0`), plus mlockall memory and NUMA-local allocation.

## Multicast Optimization
1. Per RFC 1112 only 23 of the 28-bit group ID are encoded into the Ethernet MAC (01:00:5E prefix), so the top 5 bits are lost — **32 different multicast IPs share one MAC** (e.g., 239.1.2.3 and 239.129.2.3). The NIC can't distinguish them, so the host must filter unwanted groups in software, wasting CPU.
2. NICs have finite exact-match filter slots (32–4096). Exceeding them forces hash-based filtering (false positives) or promiscuous multicast (all multicast delivered to host). Either way the CPU receives and must discard unwanted groups → extra load, cache pollution, jitter.
3. The kernel path (interrupt, NAPI, IP/UDP stack, socket buffer, recvfrom copy) is ~5–15 µs. Kernel bypass (ef_vi, DPDK, Exanic) DMAs frames straight into userspace and busy-polls the ring — no interrupts, context switches, or copies — cutting receive latency to ~0.5–2 µs.
4. HOL blocking occurs when slow processing of one multicast group delays other groups sharing the same receive queue. Avoid it with RSS/Flow Director steering each group to its own queue/core, dedicating a NIC per critical feed, or having the receive thread do minimal parsing and hand off via lock-free SPSC queues.
5. UDP multicast with dual redundant lines (A/B carrying identical sequenced data, arbitrated by the receiver), a separate multicast group per instrument class (subscribe to only what you need), and a separate snapshot/refresh channel for gap recovery. Messages carry monotonic sequence numbers. Examples: CME MDP 3.0, OPRA, Nasdaq ITCH.
6. PGM (RFC 3208) is NAK-based reliable multicast — receivers detect gaps and request retransmission. HFT avoids it because the NAK/retransmit path adds unpredictable latency; dual-feed A/B arbitration recovers instantly from the other line, and snapshots handle larger gaps deterministically. PGM suits non-latency-critical distribution.
7. IGMP snooping is an L2 switch feature that inspects join/leave messages to forward multicast only to interested ports. Without it the switch floods multicast to all ports like broadcast, wasting bandwidth; misconfiguration can flood or silently drop feeds, so it (and the querier) must be correctly configured.
8. ASM (any-source) lets any sender transmit to a group. SSM (RFC 4607, via IGMPv3) lets receivers specify the source with (S,G) joins. SSM is preferred for exchange feeds because they're single-source: it blocks unwanted sources, simplifies switch forwarding state, and avoids PIM rendezvous points.

## Network Debugging
1. (1) NIC ring full → `ethtool -S` rx_missed/rx_fifo_errors. (2) Driver/softirq backlog → `/proc/net/softnet_stat`. (3) Kernel netfilter/tc/qdisc → `iptables -L -v`, `tc -s qdisc`. (4) Socket receive buffer → `ss` Recv-Q / sk_drops. (5) App too slow → app timestamps, `perf sched`, cyclictest.
2. Bottom-up, layer by layer: NIC (ethtool drops, FCS, link) → kernel (softnet_stat softirq pressure) → socket (ss buffer/Recv-Q/sk_drops) → protocol (snmp retransmissions/errors) → application (internal timestamps, perf sched, cyclictest). Compare each against a known-good baseline; any nonzero drop counter triggers investigation.
3. `rx_missed_errors` (ring overflow), `rx_no_buffer_count` (no descriptor), `rx_fifo_errors` (HW FIFO overflow), per-queue `rx_queue_N_drops` (hot queue / affinity issue). `rx_pause_frames` means flow control is active — the switch is telling the NIC to slow down, which injects latency spikes.
4. Recv-Q = bytes waiting for the app to read (should be ~0; nonzero = app behind). Send-Q = bytes sent but unacknowledged (high = peer backpressure/congestion). sk_drops = packets dropped at the socket buffer (overflow — critical in HFT).
5. Per-CPU hex columns: col 1 = total packets processed, col 2 = packets dropped (softirq backlog full — critical), col 3 = time_squeeze (softirq ran out of budget before draining — critical). Nonzero col 2/3 means the CPU can't keep up.
6. `/proc/net/snmp` Tcp line: retransmission rate = RetransSegs / OutSegs. HFT target is effectively zero (< 0.001%) on order paths — any retransmission costs at least one RTO. Sample periodically and alert on any delta.
7. UDP has no flow control or retransmission, so socket-buffer overflow is silent (no error to sender, no RST). Detect via `sk_drops` in `ss -nmu` and application-level sequence-gap detection. TCP surfaces loss as retransmissions.
8. tcpdump on a production trading NIC adds latency and CPU (copies). Use a mirror/tap port and capture on a separate machine; if you must capture on the host, use `-s` (snaplen, e.g., 64 for headers) to minimize copies and `-B` to enlarge the kernel buffer so tcpdump itself doesn't drop.
