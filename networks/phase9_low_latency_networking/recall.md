# Recall — Phase 9: Low-Latency Networking

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track networks/phase9_low_latency_networking`.

## Day 64 — Latency Anatomy
- Q: Why is fiber ~31% slower than microwave through air, and what drives HFT firms to build microwave towers?
  A: Signal speed = c/n. Fiber's refractive index is ~1.47, so light travels at
     only ~68% of vacuum speed; air's n≈1.0003 gives ~99.97%. Over ~1,200 km
     Chicago↔NJ that gap is ~5 ms round-trip — worth building microwave for.
- Q: Distinguish serialization delay from propagation delay, and why serialization stops mattering at 10G+.
  A: Serialization = packet_bits / link_rate — time to push bits onto the wire.
     Propagation = time the signal takes to travel. A 64B packet serializes in
     51 ns at 10G (512 ns at 1G), so at 10G+ it is negligible vs switching/kernel.
- Q: How does a cut-through switch beat store-and-forward, and what is the tradeoff?
  A: Cut-through forwards after reading only the 14-byte dst MAC (~300-500 ns,
     size-independent) instead of buffering the whole frame + FCS check (3-10 us,
     size-linear). Tradeoff: it can't validate FCS, so corrupt frames propagate.
- Q: In the kernel RX path, what is the single largest latency contributor and how do you eliminate the whole path?
  A: IRQ coalescing (if enabled) adds 50-100+ us waiting to batch interrupts;
     disable with `ethtool -C rx-usecs 0 rx-frames 1`. After that, IRQ delivery
     and context switches dominate (~1-5 us each). Kernel bypass (DPDK/ef_vi)
     removes all of it by busy-polling the ring, dropping 5-30 us to ~200-500 ns.

## Day 65 — NIC Architecture
- Q: In a NIC descriptor ring, who owns HEAD vs TAIL, and what does an rx_missed_errors count mean?
  A: HEAD is hardware (NIC) managed, TAIL is software (driver) managed. Slots
     HEAD..TAIL-1 are NIC-owned. rx_missed = the driver failed to refill
     descriptors fast enough, so the NIC had nowhere to DMA and dropped packets.
- Q: Why does DPDK/HFT sometimes disable the IOMMU, and what is the risk?
  A: The IOMMU translates DMA addresses and isolates the device but adds ~100 ns
     per DMA transaction. HFT disables it (`intel_iommu=off`) for latency; the
     risk is a buggy NIC/driver can DMA into arbitrary memory (no HW protection).
- Q: How does RSS + Flow Director give a market-data feed cache locality?
  A: RSS hashes the 4-tuple (Toeplitz) into an indirection table to spread flows
     across RX queues/cores. Flow Director adds exact-match rules to pin a
     specific feed (e.g. ITCH on port 30001) to one queue/core, so the same core
     always processes it with warm caches. Pin the queue IRQ + app thread there.
- Q: Which NIC offloads does HFT enable vs disable, and why the split?
  A: Enable checksum offload (saves ~200 ns CPU, no latency cost) and PTP
     timestamping (needed for measurement). Disable TSO/GRO/LRO on hot paths —
     they batch/coalesce packets, adding delay. Principle: keep offloads that cut
     per-packet CPU work but reject any that add batching latency.

## Day 66 — DPDK
- Q: How does a poll-mode driver achieve lower latency than interrupts, and what does it cost?
  A: The dedicated core runs `while(1){rx_burst();process();}` — no IRQ delivery
     (~3-5 us), no softirq, no context switch, no syscall; the polling thread IS
     the processing thread. Detection is ~100-200 ns. Cost: 100% CPU on that core
     even at zero traffic (acceptable — cores are cheap, microseconds aren't).
- Q: Why does DPDK require hugepages? Do the TLB math.
  A: A 1 GB mbuf pool needs 262,144 entries with 4 KB pages — far beyond the
     ~1024 TLB entries — so nearly every packet triggers a 30-50 ns page walk.
     2 MB pages need only 512 entries; 1 GB pages need 1. Hugepages keep the whole
     pool TLB-resident, removing address translation as a latency source.
- Q: How does an mbuf pool achieve ~10 ns alloc/free vs ~200 ns for sk_buff?
  A: Buffers are pre-allocated from hugepages at init into per-core cache rings.
     Alloc/free is just a pointer swap to/from the local cache — no kmalloc, no
     SLAB locks, no cross-core contention. sk_buff calls kmalloc per packet and
     contends on locks under load.
- Q: Why is NUMA-locality non-negotiable for DPDK, and what boot params enforce isolation?
  A: A cross-NUMA DRAM access costs 120-170 ns vs 50-70 ns local (~2-3x); if the
     poll core and NIC are on different nodes, every mbuf access crosses UPI —
     catastrophic on a 200 ns budget. Enforce with isolcpus, nohz_full, rcu_nocbs,
     1G hugepages, iommu=pt, and intel_idle.max_cstate=0 (no C-state wakeups).

## Day 67 — XDP and AF_XDP
- Q: Where does an XDP program run, and why is that faster than iptables?
  A: XDP runs an eBPF program inside the NIC driver BEFORE sk_buff allocation,
     on the raw xdp_buff, JIT-compiled to native code. iptables/nftables act on
     sk_buffs after full stack processing. Skipping the sk_buff alloc saves
     ~200-400 ns/packet, letting XDP_DROP filter at line rate.
- Q: Name the four AF_XDP rings and the direction each moves.
  A: FILL (user→kernel: addresses of empty UMEM frames), RX (kernel→user: filled
     descriptors), TX (user→kernel: packets to send), COMPLETION (kernel→user:
     confirms TX so frames can be recycled). All are lock-free SPSC over shared
     UMEM.
- Q: What does zero-copy AF_XDP require and what does it save vs copy mode?
  A: It needs NIC driver support (i40e, ice, mlx5, etc.) so the DMA engine writes
     directly into UMEM frames. Copy mode does an extra kernel memcpy from driver
     buffers to UMEM (~1-3 us added). Zero-copy delivers ~1-2 us to userspace.
- Q: When would you pick AF_XDP over DPDK for an HFT box?
  A: When you need kernel networking alongside the fast path (SSH/monitoring),
     want hot-reloadable filtering (atomic eBPF swap, no process restart), want
     standard tools (tcpdump/bpftool), and 1-3 us is acceptable. Choose DPDK when
     sub-microsecond is mandatory and you can dedicate cores + NIC ports.

## Day 68 — RDMA
- Q: What is the killer feature of one-sided RDMA for HFT, and why?
  A: One-sided Read/Write let the initiator's HCA access remote memory via DMA
     with ZERO involvement of the target CPU — no interrupt, no context switch.
     The target's cores stay free for compute, latency is deterministic
     (~0.7-1.5 us), and you can poll a peer's price/risk state without disturbing it.
- Q: Why must RDMA memory be registered, and what's the HFT constraint that creates?
  A: Because RDMA bypasses the kernel, the HCA needs its own VA→PA mapping and
     the pages must be pinned (mlock) so they can't be swapped. Registration is
     slow (10 us to ~1.5 ms for 1 GB), so it must happen at startup — pre-register
     all buffers, never call ibv_reg_mr on the hot path.
- Q: Compare InfiniBand, RoCE v2, and iWARP for latency and requirements.
  A: InfiniBand: ~0.5 us, dedicated fabric (IB switches/HCAs), top tier. RoCE v2:
     ~1-2 us over Ethernet with UDP/IP encap, routable, needs lossless Ethernet
     (PFC/ECN) — most practical. iWARP: RDMA over TCP, works without lossless
     Ethernet but TCP adds ~3-5 us, rarely used for latency-sensitive HFT.
- Q: What is a Protection Domain and why does RDMA specifically need one?
  A: A PD is an isolation container — a QP can only touch MRs in its own PD.
     Since RDMA bypasses the kernel's normal access controls, without PDs any
     process holding an rkey could DMA into any registered memory. PDs prevent
     cross-process access.

## Day 69 — PTP and Hardware Timestamps
- Q: Why is NTP insufficient for HFT and how does PTP with hardware timestamping close the gap?
  A: NTP gets ~1-10 ms (100 us LAN best-case) with software timestamps; HFT needs
     sub-microsecond for MiFID II compliance, one-way latency measurement, and
     cross-venue ordering. PTP captures timestamps at the NIC PHY layer (<10 ns
     jitter), reaching 10-100 ns accuracy.
- Q: Give the PTP T1-T4 exchange and the offset/delay formulas. What assumption breaks it?
  A: T1=master TX Sync, T2=slave RX Sync, T3=slave TX Delay_Req, T4=master RX.
     delay = ((T2-T1)+(T4-T3))/2, offset = ((T2-T1)-(T4-T3))/2. It assumes
     SYMMETRIC path delay; asymmetry (e.g. 300 ns vs 700 ns) injects ~200 ns of
     offset error.
- Q: Why do software timestamps have 1-50 us jitter while hardware has <10 ns?
  A: Software timestamps are taken by the kernel as the packet crosses the stack —
     subject to scheduling, interrupt coalescing, and cache effects. Hardware
     timestamps are captured by the NIC PHY at the exact moment the bits cross the
     wire, driven by a crystal oscillator, so nearly all the variable software
     delay is excluded.
- Q: What are the four clock domains in an HFT box and what ties the system clock to the NIC?
  A: Exchange clock (GPS ref), NIC PHC (PTP-synced), system clock (CLOCK_REALTIME),
     and CPU TSC (monotonic, not wall-synced). phc2sys reads the NIC PHC and
     disciplines the system clock via clock_adjtime, so clock_gettime is also
     PTP-accurate — otherwise only packets get accurate timestamps.

## Day 70 — Network Tuning for Low Latency
- Q: What's the sizing tradeoff for socket buffers, and the kernel-doubling gotcha?
  A: Too small → burst drops; too large → data sits queued, raising tail latency.
     Size ≈ wire_rate × max_processing_stall (e.g. 10G × 100 us ≈ 128 KB). The
     kernel doubles the setsockopt value for sk_buff overhead, so request half
     your target, and raise rmem_max/wmem_max to permit it.
- Q: How does busy polling (SO_BUSY_POLL) cut latency vs interrupt-driven I/O?
  A: The app thread spins calling the driver's NAPI poll directly, so an arriving
     packet is picked up immediately — no IRQ, no softirq, no context switch/wake.
     Saves ~5-10 us. Cost: 100% CPU on that core, fine with dedicated HFT cores.
- Q: Why do HFT firms disable tcp_timestamps and tcp_sack?
  A: tcp_timestamps adds 12 bytes/segment plus processing; its purpose (PAWS +
     RTT estimation) is pointless on sub-1ms lossless DC links. SACK adds header
     bytes and retransmit-engine complexity that a near-zero-loss fabric doesn't
     need — fast retransmit suffices on the rare loss. Small per-packet savings
     compound over millions of pps.
- Q: What silently drops packets when netdev_max_backlog is too small, and how do you spot it?
  A: The per-CPU backlog queue (where the driver stages sk_buffs before the stack
     processes them) overflows during bursts and drops new packets with no error —
     missed ticks with no signal. Watch /proc/net/softnet_stat column 2; raise
     the backlog to 30000-65536.

## Day 71 — Multicast Optimization
- Q: Why do 32 different multicast IPs collide on one Ethernet MAC, and why does HFT care?
  A: RFC 1112 maps only the low 23 bits of the 28-bit group ID into the MAC (OUI
     01:00:5E), losing the top 5 bits → 2^5=32 IPs per MAC. The NIC can't
     distinguish them in hardware, so it delivers unwanted groups to the host,
     wasting CPU on software filtering. Firms pick group addresses to avoid this.
- Q: What happens when you exceed the NIC's exact-match multicast filter slots?
  A: The NIC falls back to hash-based filtering (false positives) or promiscuous
     all-multi mode (every multicast frame delivered). Either way the CPU receives
     and must discard traffic for groups it doesn't want — extra load, cache
     pollution, jitter. Firms monitor group count and spread groups across NICs.
- Q: How does head-of-line blocking arise in multicast receive and how do you kill it?
  A: A single receive queue processes groups in arrival order; a slow-to-parse
     message on one group stalls all the messages queued behind it. Fixes: RSS/
     Flow Director to give each group its own queue+core, a dedicated NIC per
     feed, or a receive thread that does minimal parsing and hands off via SPSC rings.
- Q: Why do HFT firms prefer dual-feed (A/B) arbitration over PGM for recovery?
  A: PGM's NAK/retransmit path adds variable, unpredictable latency. A/B feeds
     carry identical sequenced data on independent infrastructure, so a loss on A
     is filled instantly from B's already-arrived copy — zero recovery delay.
     Snapshots/TCP handle larger gaps. PGM suits non-latency-critical distribution.

## Day 72 — Network Debugging
- Q: What is the bottom-up order for diagnosing packet loss, and the tool at each layer?
  A: NIC (ethtool -S: rx_missed/fifo/no_buffer), kernel softirq
     (/proc/net/softnet_stat cols 2/3), socket (ss -nmpti: Recv-Q, sk_drops),
     protocol (/proc/net/snmp: RetransSegs), application (internal timestamps,
     perf sched, cyclictest). Rule out infra before touching app code.
- Q: Why is ethtool -S your first stop instead of /proc/net/dev?
  A: /proc/net/dev's drop column is a single aggregate. ethtool -S breaks drops
     down by cause and by queue (rx_missed_errors, rx_fifo_errors,
     rx_queue_N_drops, rx_pause_frames) — the detail you need to find whether it's
     ring overflow, a hot queue, or flow control adding latency.
- Q: Why is socket-buffer overflow especially dangerous on UDP market data?
  A: Unlike TCP, UDP has no retransmission or flow control — a socket-buffer
     overflow is silent, with no error to the sender. The only signals are
     sk_drops in ss and application-level sequence-gap detection, so you must
     instrument the app to notice missed ticks.
- Q: Why does tcpdump on a production trading NIC hurt, and what's the safe approach?
  A: Capturing adds copies and CPU on the hot path, raising latency and possibly
     causing drops in tcpdump itself at 10G+. Capture on a mirror/tap port from a
     separate machine; if you must capture on-box, use -s (snaplen) to limit
     copies and -B to enlarge the kernel buffer.
