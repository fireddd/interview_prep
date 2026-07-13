# Interview Questions — phase9_low_latency_networking

_Networks curriculum. Firm-attributed questions for this phase, extracted from `SCHEDULE.md`. Day numbers point to the content/exercise file that prepares you for each question._

- "Walk through what happens when a market data packet arrives at the NIC and reaches your application." — HRT (Day 64-72)
- "Compare kernel bypass approaches. When would you choose DPDK over OpenOnload?" — HRT (Day 66)
- "What's kernel bypass and why?" — Common across firms (Day 66-67)
- "Trace how a market-data packet propagates from the network card through a kernel-bypass setup to trading code." — Jump Trading (Day 64-72)
- "Explain DPDK architecture. How does a poll-mode driver work?" — Citadel (Day 66)
- "What is RDMA? Compare one-sided vs two-sided operations." — Citadel (Day 68)
- "What's RDMA?" — Common across firms (Day 68)
- "How does PTP work? Why is clock synchronization critical for HFT?" — Citadel (Day 69)
- "Design a network monitoring system for a trading floor that doesn't add latency to the trading path." — Jane Street (Day 72)
- "How would you debug a sudden increase in tail latency on a market data feed?" — Jane Street (Day 72)
- "Build a latency histogram with p50/p99/p99.9 reporting." — Citadel (Day 72)
- "Measure and reduce tail latency in a network service." — Two Sigma (Day 72)
- "What is interrupt coalescing? Why might you disable it on a NIC receiving market data?" — HRT (Day 65)
- "Explain RSS (Receive Side Scaling). How do you configure it to pin specific market data flows to specific CPU cores?" — Jump Trading (Day 65)
- "What are huge pages and why does DPDK require them? What happens if you run out of huge page memory?" — Citadel (Day 66)
- "Compare DPDK, AF_XDP, and vendor solutions like OpenOnload/Exablaze. What are the tradeoffs in performance, complexity, and portability?" — Tower Research (Day 66-67)
- "How do you detect and debug packet drops at the NIC level? Which ethtool counters do you look at?" — DRW (Day 72)
- "What is busy polling (SO_BUSY_POLL) and how does it trade CPU utilization for latency? When is it worth the cost?" — Two Sigma (Day 70)
- "Explain the difference between RoCE v1, RoCE v2, and InfiniBand native RDMA. Which is typically used in HFT and why?" — Citadel (Day 68)
- "How does hardware timestamping differ from software timestamping? Walk through the SO_TIMESTAMPING API." — Virtu (Day 69)
- "You're building a market data receiver for NSE using DPDK. Walk through the entire setup: huge page allocation, EAL initialization, port configuration, RSS setup, and the poll loop. How do you handle multicast group joins without kernel IGMP?" — Graviton (Day 66, 71)
- "Compare DPDK, AF_XDP, and OpenOnload for receiving multicast market data. What are the tradeoffs in performance, development complexity, and maintenance for a team of 5 engineers?" — Graviton (Day 66-67)
- "How do you configure RSS (Receive Side Scaling) to ensure all packets from a specific multicast group land on the same CPU core? What happens if two feeds hash to the same queue?" — Alphagrep (Day 65, 70)
- "Explain AF_XDP architecture. How does UMEM work, what is the difference between copy mode and zero-copy mode, and when would you choose AF_XDP over DPDK?" — Quantbox (Day 67)
- "You observe that your market data receiver has consistent p99 latency of 5μs but p99.9 spikes to 50μs. Walk through every possible source of jitter and how you'd eliminate each one." — Quadeye (Day 64, 70, 72)
- "How do you detect packet drops at each point in the path: NIC ring buffer, driver, kernel, application? List the specific counters and tools for each." — NK Securities (Day 65, 72)
- "Design a network performance monitoring system that tracks per-packet latency, packet loss, and jitter across a distributed trading platform without adding measurable latency to the trading path." — WorldQuant (Day 69, 72)
- "How would you use kernel bypass to receive OPRA multicast feeds? What's different about bypass for a high-channel-count options feed (48 channels) vs a single equity feed?" — SIG (Day 66, 71)
- "Design a network architecture that can process 100 million market data messages per second with end-to-end latency under 10μs. Where are the bottlenecks and how do you address each?" — DE Shaw (Day 64-72)
- "Build a real-time network monitoring system that captures per-packet latency using hardware timestamps without adding jitter to the trading path. How do you separate monitoring from the hot path?" — Point72 (Day 69, 72)
- "Compare Solarflare OpenOnload and Mellanox VMA for receiving CME options market data. What NIC features matter most for high-channel-count multicast feeds?" — Akuna Capital (Day 66, 70)
- "A market data packet takes 5μs from NIC to application. Decompose this into NIC DMA, driver processing, kernel network stack, and application copy. How do you measure and reduce each component?" — Five Rings Capital (Day 64-66)
- "How do you design a network monitoring and telemetry system that measures per-strategy, per-exchange latency across a multi-strategy infrastructure without adding overhead to the trading hot path?" — Squarepoint Capital (Day 69, 72)
- "Compare FPGA-based networking (Xilinx Alveo, Intel PAC) with DPDK for market data ingestion and order entry. At what latency threshold does FPGA become necessary over software kernel bypass?" — Headlands Technologies (Day 66)
- "Walk through every NIC tuning parameter for a Solarflare/Xilinx NIC used for options market making: ring buffer size, interrupt coalescing, RSS configuration, and hardware timestamp settings. What is the measured impact of each?" — Headlands Technologies (Day 65, 70)
- "How do you synchronize clocks across co-lo facilities in Amsterdam, Frankfurt, and London using PTP? What accuracy can you achieve across European exchange data centers and what are the limiting factors?" — Flow Traders (Day 69)
- "Design a network performance monitoring system for a high-throughput research infrastructure that processes 100TB of market data daily. What metrics do you collect and how do you detect degradation before it impacts research pipelines?" — AQR Capital Management (Day 72)
- "Compare kernel bypass approaches for receiving multicast feeds from European exchanges. How does your telemetry pipeline capture per-packet latency metrics without interfering with the bypass data path?" — QRT (Day 66-67, 72)

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / HackerPrep. The HFT firms probe low-latency networking hardest; the follow-up "twist" is the point._

- "Profile a feed handler that occasionally spikes to 5ms. You then improved median latency but p99 regressed — what are your first three hypotheses?" — HRT (Day 64-72)
  - ↳ Twist: tail-latency reasoning, not average. Candidates: a GC / allocator pause or page fault (JVM full GC, madvise, THP compaction); NIC interrupt coalescing or moderation batching packets so median drops but occasional batches stall; buffer bloat / socket-buffer queueing and TCP retransmit on the recovery path; plus scheduler jitter / core migration / C-state wakeups. The point is that an optimization that helps the common case (e.g. bigger batches) can move work into rarer, larger stalls.
- "Kernel bypass: why do it, and how? Compare DPDK vs Solarflare Onload vs the plain kernel stack." — HRT / Optiver / IMC (Day 66)
  - ↳ Twist: the kernel adds ~20-50μs (interrupts, context switches, per-copy user↔kernel transitions). DPDK gives a user-space poll-mode driver and zero-copy but forces you off the sockets API and burns a full core spinning; Onload/ef_vi keeps the BSD-sockets API (often no recompile) so it's easy to adopt but is vendor/NIC-locked; the kernel stack is portable and safe but slow — pick per team size and the latency budget, and remember you pay the tail (jitter), not the median.
