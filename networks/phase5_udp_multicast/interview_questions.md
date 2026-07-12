# Interview Questions — phase5_udp_multicast

_Networks curriculum. Firm-attributed questions for this phase, extracted from `SCHEDULE.md`. Day numbers point to the content/exercise file that prepares you for each question._

- "Why UDP multicast for market data?" — Common across firms (Day 33-34)
- "What is IGMP snooping and why does it matter for multicast?" — Optiver/IMC (Day 35)
- "How do you detect and handle multicast packet loss?" — HRT (Day 37-38)
- "How do you detect packet loss?" — Common across firms (Day 37)
- "Design a market data distribution system with <1μs added latency and A/B feed failover." — HRT (Day 38)
- "Build an A/B feed arbitrator with sequence gap detection." — HRT (Day 38)
- "How do you size SO_RCVBUF for a multicast feed receiving 10 million messages per second? What happens when it overflows?" — HRT (Day 39)
- "Explain PIM Sparse Mode vs Dense Mode. Which is used in exchange environments and why?" — Citadel (Day 36)
- "Design a gap detection and recovery mechanism for a market data feed with A and B lines." — Virtu (Day 37-38)
- "What is the difference between incremental and snapshot feeds? When do you need to request a full snapshot?" — Optiver/IMC (Day 38)
- "How do kernel timestamps vs hardware timestamps differ for multicast market data? Why does nanosecond precision matter?" — Jump Trading (Day 39)
- "What happens when an IGMP leave is delayed? How does this affect multicast traffic on a switch?" — Tower Research (Day 35)
- "You're receiving duplicate multicast packets on your feed handler. What are the possible causes and how do you debug this?" — Jane Street (Day 34-37)
- "Implement a multicast receiver that joins three groups, detects sequence gaps, and reports statistics." — DRW (Day 33-39)
- "NSE publishes market data on UDP multicast with A/B feeds. Describe exactly how you'd set up a DPDK-based multicast receiver. What happens if you miss a sequence number on both A and B?" — Graviton (Day 34, 37-38)
- "How do you size SO_RCVBUF for a multicast feed from BSE during peak market hours? What kernel parameters affect buffer behavior and what happens on overflow?" — Alphagrep (Day 39)
- "Implement a UDP multicast receiver in Python that joins a group, handles sequence gaps, and maintains an order book from incremental updates." — Quantbox (Day 33-38)
- "Compare the multicast feed architecture of NSE vs CME. How does A/B feed arbitration differ between the two and what does your arbitrator need to handle?" — Quadeye (Day 38)
- "You're receiving market data from NSE on UDP multicast. How do you detect packet loss at the NIC level vs the application level? What counters do you check?" — NK Securities (Day 37, 39)
- "Design a market data pipeline that receives multicast feeds from 5 exchanges, normalizes them, and distributes to 50 downstream consumers. How do you monitor health and detect gaps at each stage?" — WorldQuant (Day 33-39)
- "OPRA distributes US options market data via UDP multicast across 48 channels. How do you handle joining all channels, load-balancing across cores, and processing them with minimal latency?" — SIG (Day 34-35, 39)
- "Design a high-throughput multicast data pipeline that can ingest 50 million messages per second from multiple exchange feeds with guaranteed ordering. What are the bottlenecks at each stage?" — DE Shaw (Day 33-39)
- "How do you monitor multicast feed health across hundreds of channels in production? What metrics trigger automated alerts and what's your recovery strategy when a feed goes silent?" — Point72 (Day 37-39)
- "Compare OPRA and CME multicast feed architectures. How does your feed handler accommodate the different message formats, sequence numbering, and recovery mechanisms?" — Akuna Capital (Day 34, 38)
- "You receive multicast data on two interfaces for redundancy. Design an algorithm that minimizes end-to-end latency while guaranteeing no sequence gaps, even if one feed runs consistently 2μs behind the other." — Five Rings Capital (Day 37-38)
- "Design a multicast distribution architecture for a multi-strategy fund where different strategies need different subsets of market data from different exchanges. How do you manage multicast group assignments efficiently?" — Squarepoint Capital (Day 34-36)
- "How do you receive and process OPRA and direct equity exchange multicast feeds simultaneously in a Chicago co-lo? Design the NIC, core affinity, and buffer strategy for handling both high-channel-count options data and equity feeds." — Headlands Technologies (Day 34, 39)
- "Compare the multicast feed architectures of Euronext and Eurex. How does A/B feed arbitration differ between these European exchanges, and how does your feed handler accommodate both?" — Flow Traders (Day 34, 38)
- "Design a high-throughput multicast data distribution system for internal research data that serves hundreds of consumers. How do you monitor subscription health and prevent slow consumers from impacting others?" — AQR Capital Management (Day 34, 37, 39)
- "How do you build a unified multicast feed handler that processes feeds from European exchanges (Euronext, Eurex) and Asian exchanges (SGX, TSE) with different multicast protocols and message formats? What telemetry do you collect per-feed?" — QRT (Day 34, 37-38)

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / HackerPrep. The HFT firms probe low-latency networking hardest; the follow-up "twist" is the point._

- "Design a market-data system that can recover from packet loss and sequence gaps." — HRT (Day 37-38)
  - ↳ Twist: gap detection via monotonic sequence numbers, then recovery — request a retransmission on the recovery channel, or fall back to a full snapshot plus incremental replay to re-sync the book; arbitrate A/B feeds first so a gap on one line is filled by the other before you ever escalate to recovery; add operational visibility (per-feed gap counters, time-to-recover) so a silent feed is caught fast.
- "Why UDP (not TCP) for market data, and if you use UDP how do you handle out-of-order and duplicate packets?" — HFT (Day 34, 37)
  - ↳ Twist: multicast fan-out is the real reason — one send reaches N subscribers, and TCP's per-connection retransmit/backoff would add head-of-line blocking and unbounded tail latency; dedupe and reorder in the application using the sequence number, dropping anything already applied and buffering a short window for late arrivals.
