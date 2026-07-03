# Computer Networks — From Zero to HFT Interview Ready

**Target firms**: HRT, Jane Street, Jump Trading, Citadel, Tower Research, Two Sigma, Optiver, IMC, Virtu, DRW, Graviton, Alphagrep, Quantbox, Quadeye, NK Securities, WorldQuant, SIG, DE Shaw, Point72, Rubrik, Akuna Capital, Five Rings Capital, Squarepoint Capital, Headlands Technologies, Flow Traders, AQR Capital Management, QRT

**Format**: 78 content days + 11 capstones + interview prep + buffer weekends, ~15 months at weekend pace

**Language**: Python (demos + exercises) — stdlib only (socket, struct, select, ssl, http, etc.)

**Complements**: The companion OS repo covers networking from the kernel/syscall perspective.
This repo covers protocols, architecture, programming, and HFT-specific networking end to end.

---

## How to Use This Curriculum

```
Weekend rhythm:
  Saturday  → Read content file, run all demos, take notes
  Sunday    → Do exercises, check quiz, compare solutions
  Capstone  → Build the phase project (1-2 weekends)
  Buffer    → Review weak spots, capture packets, read RFCs
```

**Folder layout** — everything for a phase lives in that phase's folder:

```
networks/
  phase1_fundamentals/
    content/               # day_NN_*.py teaching files
    exercises/             # exercise_day_NN.py practice files
    capstone/              # the phase project
    interview_questions.md # firm-attributed questions for this phase
  phase2_ethernet_switching/
    ...
  interview_prep/          # final review (Day 79): content/
  supplementary/           # advanced extras: content/
  tests/                   # pytest harness
  SCHEDULE.md  PROGRESS.md
```

---

## Fast-Track Order (high-yield first)

**The phases below (Phase 1 → Phase 10) are the linear *reference* path.** They
are ordered pedagogically, not by interview ROI. For a trading-systems
candidate, the phases below front-load the *least*-asked material (physical
layer, STP, VLAN trunking, LACP, OSPF/BGP, IPv6/NDP fill months 1–5) and
back-load the highest-yield material (TCP, UDP multicast, sockets/epoll, kernel
bypass live in Phases 4/5/7/9).

**If you are interviewing within ~6 months, study in this order instead.** It
pulls only the minimum prerequisites forward, then goes straight to what gets
asked. Percentages are rough "share of networking questions at HFT firms."

| Order | Block | Days / files | Why first |
|-------|-------|--------------|-----------|
| 1 | **Prereq essentials** (compressed) | Ph1 D1 layered, D2 PDUs/MTU, D4 bandwidth/latency/throughput, D6 addressing, D7 Wireshark; Ph3 D15 IPv4 header, D17 ARP | Minimum needed to reason about TCP/UDP. D4 (latency decomposition) is itself top-asked. |
| 2 | **TCP core** ⭐ | Ph4 D23–31 (segment, handshake, state machine, flow/congestion control, Nagle/delayed-ACK, keepalive, tuning) | ~30% of questions. `TCP_NODELAY`, 3-way handshake, congestion control are near-universal. |
| 3 | **UDP & multicast** ⭐ | Ph5 D33–39 (UDP, multicast, IGMP, reliable multicast, **market data feeds**, UDP perf) | Market data *is* UDP multicast. "Why multicast for market data?" is a guaranteed question. |
| 4 | **Sockets & epoll** ⭐ | Ph7 D48–56 (socket API, non-blocking I/O, select/poll, **epoll/kqueue**, socket options, conn pooling) | "How does epoll work?" + level vs edge triggered. The API layer everything runs on. |
| 5 | **Low-latency & kernel bypass** ⭐ | Ph9 D64–72 (latency anatomy, NIC arch, **DPDK, AF_XDP, RDMA**, PTP, tuning, debugging) | The differentiator for HFT roles. "What's kernel bypass and why?", RDMA, PTP timestamps. |
| 6 | **HFT wire protocols** | Ph6 D44–47 (**FIX, ITCH/OUCH, SBE/FlatBuffers**, protocol design) | Exchange connectivity questions. Do D40–43 (DNS/HTTP/QUIC/WS) later — lower HFT yield. |
| 7 | **HFT network architecture** | Ph10 D73–78 (exchange connectivity, colocation, market-data arch, order routing, redundancy, microwave) | Ties the stack together; system-design round material. |
| — | **Backfill (lower yield, skim or do last)** | Ph2 Ethernet/Switching (STP, VLAN, LACP); Ph3 rest (subnetting depth, ICMP, fragmentation, OSPF/BGP, IPv6); Ph8 Security/TLS (keep TLS handshake, D58); Ph6 D40–43 | Rarely asked of trading candidates. Know them at a definitions level, not depth. |

Prerequisite note: TCP (block 2) only needs IP addressing + the IPv4 header
(pulled into block 1). Sockets (block 4) need TCP+UDP (blocks 2–3). Kernel
bypass (block 5) needs the socket/NIC model (block 4). The order above respects
every hard dependency.

---

## Spaced-Repetition Review Loop

One pass + one buffer weekend per phase means TCP (studied ~month 4) is cold by
the low-latency phase (~month 10). Fix it with a cumulative review cadence that
reuses each phase's `interview_questions.md` as a recall deck.

**Every 4th weekend is a Review Weekend** (replaces/augments the buffer weekend):

1. **Cold recall** — answer, out loud or in writing, the `interview_questions.md`
   from your **two oldest completed high-yield phases** + the **most recent**
   phase. No notes first; grade yourself, then re-read only what you missed.
2. **Re-run one prior capstone** end-to-end from memory of its design.
3. **Log misses** in the Retention Ledger below and pull their revisit dates in.

**Retention Ledger** — revisit each high-yield topic at expanding intervals
(active recall, ~15 min each). Check the box at each interval.

| Topic | File | +2 wk | +6 wk | +14 wk |
|-------|------|:-----:|:-----:|:------:|
| TCP handshake + state machine | Ph4 D24–25 | ☐ | ☐ | ☐ |
| Congestion control (Reno/CUBIC/BBR) | Ph4 D27–28 | ☐ | ☐ | ☐ |
| Nagle / delayed-ACK / `TCP_NODELAY` | Ph4 D29 | ☐ | ☐ | ☐ |
| UDP multicast + market data feeds | Ph5 D33–38 | ☐ | ☐ | ☐ |
| epoll level vs edge triggered | Ph7 D53 | ☐ | ☐ | ☐ |
| Kernel bypass: DPDK / AF_XDP | Ph9 D66–67 | ☐ | ☐ | ☐ |
| RDMA + PTP timestamps | Ph9 D68–69 | ☐ | ☐ | ☐ |
| Latency decomposition | Ph1 D4 / Ph9 D64 | ☐ | ☐ | ☐ |
| FIX / ITCH-OUCH framing | Ph6 D44–45 | ☐ | ☐ | ☐ |

Rule of thumb: if you can't cold-recall a ledger row, it resets to +2 wk.

---

## Phase 1: Network Fundamentals (Days 1-7)

*Goal*: Build the mental model — how data moves between two machines, the
layered architecture, and the units of transmission at each layer.

*Why HFT cares*: Interviewers expect you to walk through the full stack
from application to wire and back. If you can't, nothing else matters.

| Weekend | Day | Topic | Key Concepts | HFT Relevance |
|---------|-----|-------|-------------|----------------|
| 1 | 1 | The Internet & Layered Models | OSI 7-layer, TCP/IP 4-layer, encapsulation/decapsulation | The mental model for every networking question |
| 1 | 2 | Bits, Frames, Packets, Segments | PDU at each layer, headers, MTU, fragmentation | MTU mismatches cause latency; jumbo frames in HFT |
| 2 | 3 | Physical Layer | Copper, fiber, wavelengths, latency = distance/speed of light | Microwave vs fiber for cross-exchange links |
| 2 | 4 | Bandwidth, Latency, Throughput | Propagation delay, transmission delay, queuing delay, BDP | Bandwidth-delay product determines TCP window needs |
| 3 | 5 | Network Topologies | Star, mesh, ring, tree, fat-tree (data center) | Exchange co-lo uses leaf-spine / fat-tree topologies |
| 3 | 6 | Addressing Fundamentals | MAC addresses, IP addresses, ports, ARP | "What happens when you ping an IP?" — ARP is step 1 |
| 4 | 7 | Wireshark & Packet Analysis | Capture, filters, dissectors, following streams | Every network debug starts with packet capture |
| 5 | -- | **Capstone: Protocol Analyzer** | -- | |
| **6** | **--** | **Buffer: review Phase 1, redo exercises, rest** | | |

**Capstone**: *Protocol Analyzer* — Build a Python packet sniffer using raw
sockets that captures frames, decodes Ethernet/IP/TCP/UDP headers, and
displays them in a Wireshark-like format with hex dump.

**Interview questions for this phase:**
- "What's the bandwidth-delay product and why does it matter?" — Two Sigma (Day 4)
- "Walk through what happens at each layer when Machine A sends a packet to Machine B on a different subnet." — Jane Street (Day 1-2)
- "What's the difference between propagation delay, transmission delay, and queuing delay? Which dominates in an HFT co-lo environment?" — Two Sigma (Day 4)
- "Why do HFT firms use microwave links between exchanges instead of fiber? What's the physics behind it?" — Jump Trading (Day 3)
- "What is MTU and what happens if a packet exceeds it? How do jumbo frames change the picture?" — Tower Research (Day 2)
- "You see unexpected latency between two co-located machines. How do you decompose the total latency into its components?" — HRT (Day 4)
- "Explain the difference between the OSI model and the TCP/IP model. Which is more useful in practice and why?" — Optiver/IMC (Day 1)
- "What's a fat-tree topology and why is it used in data center and exchange co-lo networks?" — Citadel (Day 5)
- "How does ARP work? What happens if the ARP cache is stale and you need to send a packet immediately?" — DRW (Day 6)
- "In a co-location environment at NSE, how do you decompose the total round-trip latency from your server to the matching engine into its components?" — Graviton (Day 4)
- "Explain the layered model from the perspective of a market data packet arriving from BSE. What processing happens at each layer and where is latency introduced?" — Alphagrep (Day 1-2)
- "What is serialization delay and how does it change between 1G and 10G links? Calculate it for a 64-byte market data packet." — Quadeye (Day 4)
- "You need to measure one-way latency between two co-located servers. Why can't you just use timestamps from both machines? What's the fundamental problem?" — NK Securities (Day 4)
- "Design a network monitoring dashboard for a distributed trading system. What latency metrics would you track at each layer?" — WorldQuant (Day 4-7)
- "Explain the OSI model and trace how an OPRA options market data message flows from the exchange to your application. What processing happens at each layer?" — SIG (Day 1-2)
- "How would you estimate the theoretical minimum latency for a packet traveling between two data centers 100km apart? What factors beyond speed-of-light propagation contribute?" — DE Shaw (Day 3-4)
- "What network metrics would you monitor to ensure reliable market data delivery in a cloud-to-colo hybrid architecture? How do you baseline 'normal' latency?" — Point72 (Day 4-7)
- "How does a distributed storage system decompose network latency to determine if slowness is in the network vs the storage layer? What tools and measurements do you use?" — Rubrik (Day 4)
- "Compare the latency components for a market data packet arriving at CME vs OPRA. Where is time spent at each layer and which components can you control?" — Akuna Capital (Day 3-4)
- "A packet takes 100μs to traverse a network path. Decompose this into propagation, serialization, queuing, and processing delays. Which components are reducible and how would you reduce each?" — Five Rings Capital (Day 4)
- "How does network topology differ between a cloud-based research environment and a co-lo execution environment? What latency components dominate in each, and how do you design for a hybrid architecture?" — Squarepoint Capital (Day 3-5)
- "For ultra-low-latency market making, what is the serialization delay difference between a 64-byte packet on 10G vs 25G vs 100G links? How does this influence NIC and switch selection in a co-lo?" — Headlands Technologies (Day 2, 4)
- "Compare the propagation delay between Amsterdam and the major European exchange data centers (Frankfurt, London, Paris). How does geography constrain a European market maker's network design?" — Flow Traders (Day 3-4)
- "What throughput metrics matter most when designing network infrastructure for large-scale quantitative research? How do you distinguish between bandwidth-bound and latency-bound workloads?" — AQR Capital Management (Day 4)
- "How do you measure and baseline network latency across geographically dispersed exchange venues in Europe and Asia? What telemetry do you collect at each layer of the stack?" — QRT (Day 4, 7)

---

## Phase 2: Ethernet & Switching (Days 8-14)

*Goal*: Master Layer 2 — how frames move within a network segment, switching
decisions, and the Ethernet features HFT systems exploit.

*Why HFT cares*: Cut-through switching, jumbo frames, VLANs for traffic
isolation, and understanding switch latency are all interview topics.

| Weekend | Day | Topic | Key Concepts | HFT Relevance |
|---------|-----|-------|-------------|----------------|
| 7 | 8 | Ethernet Frame Format | Preamble, MAC src/dst, EtherType, payload, FCS, 802.1Q VLAN tag | Parse raw frames; VLAN tagging for traffic isolation |
| 7 | 9 | MAC Learning & Switching | CAM table, flooding, forwarding, filtering | Switch latency = lookup time; CAM overflow attacks |
| 8 | 10 | VLANs & Trunking | 802.1Q, VLAN tagging, trunk ports, native VLAN | Isolate market data from order traffic |
| 8 | 11 | Spanning Tree Protocol | STP, RSTP, loop prevention, convergence time | STP convergence = network outage; disable on HFT LANs |
| 9 | 12 | Jumbo Frames | MTU 9000, path MTU discovery, MSS calculation | Fewer frames = fewer interrupts = lower latency |
| 9 | 13 | Switch Architecture | Store-and-forward vs cut-through, buffer bloat, HOL blocking | Cut-through switches for lowest latency |
| 10 | 14 | Link Aggregation & Bonding | LACP, 802.3ad, hashing algorithms, failover | Redundancy without adding latency |
| 11 | -- | **Capstone: Virtual Switch Simulator** | -- | |
| **12** | **--** | **Buffer: review Phase 2, redo exercises, rest** | | |

**Capstone**: *Virtual Switch Simulator* — Build a Python switch that learns
MAC addresses, forwards/floods frames, supports VLANs, and measures
forwarding latency for store-and-forward vs cut-through modes.

**Interview questions for this phase:**
- "What are jumbo frames? When do you use them and what problems can they cause?" — Tower Research (Day 12)
- "Explain cut-through vs store-and-forward switching." — Tower Research (Day 13)
- "How does a switch's CAM table work? What happens when it overflows?" — Citadel (Day 9)
- "Design a VLAN layout for a trading firm that needs to isolate market data, order flow, and monitoring traffic." — Citadel (Day 10)
- "Why would you disable Spanning Tree Protocol on an HFT LAN? What risks does that introduce?" — HRT (Day 11)
- "What is 802.1Q tagging? How do you trunk VLANs between switches?" — Optiver/IMC (Day 10)
- "How would you debug a network loop on a trading floor? What symptoms would you observe?" — Jane Street (Day 11)
- "Explain LACP. How does the hashing algorithm decide which link to use for a given flow?" — Two Sigma (Day 14)
- "What's head-of-line blocking in a switch and how does it affect tail latency?" — Jump Trading (Day 13)
- "Compare the latency characteristics of different Ethernet speeds (1G, 10G, 25G, 100G). How does serialization delay change?" — HRT (Day 8)
- "You're setting up a co-lo rack at NSE. How do you design VLAN isolation between market data, order entry, and management traffic? What 802.1Q priority values do you assign?" — Graviton (Day 10)
- "Explain the difference between cut-through and store-and-forward switching. Which switches does your firm deploy closest to the exchange port and why?" — Alphagrep (Day 13)
- "Write code to parse a raw Ethernet frame from a socket, extract the VLAN tag, and determine the EtherType. How do you handle double-tagged (QinQ) frames?" — Quantbox (Day 8)
- "What is head-of-line blocking in a switch? How does it affect tail latency on a market data path and what switch architectures mitigate it?" — Quadeye (Day 13)
- "How do you measure per-frame forwarding latency through a switch? What's the difference between NIC-to-NIC and application-to-application latency?" — NK Securities (Day 8-13)
- "How would you isolate OPRA options market data traffic from equity feeds at Layer 2? What VLAN design and 802.1Q priority scheme would you use?" — SIG (Day 10)
- "If you have N switches in a fat-tree topology, what is the bisection bandwidth? How does it scale compared to a simple tree and why does this matter for high-throughput data pipelines?" — DE Shaw (Day 13)
- "How do you monitor switch health and detect micro-bursts on a trading floor? What Layer 2 counters matter most and how do you correlate them with application-level latency?" — Point72 (Day 9, 13)
- "How does VLAN segmentation help isolate replication traffic from client-facing storage traffic in a distributed system? What happens if the isolation breaks?" — Rubrik (Day 10)
- "What switch architecture gives the lowest latency for a market data path? What cut-through switch latency numbers would you expect at 10G, 25G, and 100G line rates?" — Akuna Capital (Day 13)
- "Derive the minimum forwarding latency for a 64-byte frame through a cut-through switch at 10Gbps. What physical and architectural limits prevent further reduction?" — Five Rings Capital (Day 8, 13)
- "How do you design Layer 2 isolation between multiple trading strategies sharing the same co-lo infrastructure? What VLAN architecture prevents cross-strategy interference while maintaining shared market data access?" — Squarepoint Capital (Day 10)
- "What is the lowest achievable cut-through switch latency at 25G line rate? Compare Memory Devices, Barefoot/Tofino, and traditional switch ASICs for a latency-sensitive options market making path." — Headlands Technologies (Day 13)
- "Design a link aggregation and failover strategy for a market maker connected to Euronext, Eurex, and LSE simultaneously. How do you ensure no single link failure disrupts trading on any venue?" — Flow Traders (Day 14)
- "How does jumbo frame configuration affect throughput for large data transfers in a research computing cluster? What MTU issues arise when the data path crosses network boundaries to cloud infrastructure?" — AQR Capital Management (Day 12)

---

## Phase 3: IP & Routing (Days 15-22)

*Goal*: Master Layer 3 — how packets find their way across networks, subnetting,
and routing fundamentals.

*Why HFT cares*: Understanding routing decisions, ECMP, and IP-level latency
is essential. Subnetting is a common interview warm-up question.

| Weekend | Day | Topic | Key Concepts | HFT Relevance |
|---------|-----|-------|-------------|----------------|
| 13 | 15 | IPv4 Header & Addressing | Header fields (TTL, protocol, checksum), dotted decimal, classes | Parse IP headers; TTL for multicast scoping |
| 13 | 16 | Subnetting & CIDR | Subnet masks, CIDR notation, supernetting, VLSM | Warm-up interview question — must solve instantly |
| 14 | 17 | ARP Deep Dive | ARP request/reply, ARP cache, gratuitous ARP, ARP poisoning | ARP storms in co-lo; gratuitous ARP for failover |
| 14 | 18 | ICMP & Diagnostics | ping, traceroute, ICMP types/codes, path MTU discovery | traceroute to measure hop-by-hop latency |
| 15 | 19 | IP Fragmentation | Fragment offset, MF flag, reassembly, DF bit, path MTU | DF bit always set in HFT; fragmentation = disaster |
| 15 | 20 | Routing Fundamentals | Routing tables, longest prefix match, static vs dynamic | Routing table lookup is per-packet overhead |
| 16 | 21 | OSPF & BGP Overview | Link-state vs path-vector, AS, BGP path selection, ECMP | BGP convergence affects exchange connectivity |
| 16 | 22 | IPv6 Essentials | 128-bit addressing, header simplification, NDP, flow labels | Some exchanges moving to IPv6; dual-stack awareness |
| 17 | -- | **Capstone: IP Router Simulator** | -- | |
| **18** | **--** | **Buffer: review Phase 3, redo exercises, rest** | | |

**Capstone**: *IP Router Simulator* — Build a Python router that maintains a
routing table, performs longest-prefix-match forwarding, handles ARP
resolution, decrements TTL, and supports static route configuration.

**Interview questions for this phase:**
- "Subnetting: What's the broadcast address of 10.1.2.128/25?" — Optiver/IMC (Day 16)
- "Explain ARP. What happens when you ping an IP on a different subnet?" — Optiver/IMC (Day 17)
- "What is IP fragmentation? Why is DF always set in HFT?" — DRW (Day 19)
- "Given a routing table, determine which interface a packet to 10.3.5.200 would be forwarded on. Explain longest prefix match." — Jane Street (Day 20)
- "What is ECMP and how is it used to load-balance traffic across multiple paths to an exchange?" — Citadel (Day 20-21)
- "What's a gratuitous ARP and how is it used for failover in trading systems?" — HRT (Day 17)
- "Walk through a traceroute output. How does traceroute use TTL to discover each hop?" — Tower Research (Day 18)
- "What happens if two machines on the same subnet have the same IP address? How do you detect and resolve it?" — DRW (Day 17)
- "Explain BGP path selection. How does LOCAL_PREF affect routing to exchange connections?" — Jump Trading (Day 21)
- "Why is the DF (Don't Fragment) bit critical in HFT networks? What failure mode does fragmentation cause on a fast path?" — Two Sigma (Day 19)
- "Design the IP addressing scheme for a co-location environment with 200 servers, separate management and data networks, and multicast groups." — Citadel (Day 16)
- "Design the IP addressing and multicast group scheme for a co-lo setup receiving feeds from both NSE and BSE simultaneously. How do you prevent multicast crosstalk?" — Graviton (Day 16, 20)
- "How does gratuitous ARP enable fast failover for an exchange gateway? What's the typical failover time you can achieve?" — Alphagrep (Day 17)
- "Implement IP header parsing from raw bytes. How do you validate the header checksum and handle IP options?" — Quantbox (Day 15)
- "Explain longest prefix match. If you have routes for 10.0.0.0/8, 10.1.0.0/16, and 10.1.2.0/24, which route is used for 10.1.2.5? How is this lookup optimized in hardware?" — Quadeye (Day 20)
- "Why is IP fragmentation catastrophic for a low-latency market data path? How do you ensure it never happens?" — NK Securities (Day 19)
- "Design a routing topology for a distributed trading system spanning three data centers with redundant paths. How do you minimize convergence time?" — WorldQuant (Day 20-21)
- "How does multicast routing (PIM) interact with IP addressing for distributing OPRA options feed data across multiple receiver servers? How do you scope multicast groups?" — SIG (Day 20-21)
- "Design an IP addressing scheme that supports automatic failover of trading gateways using gratuitous ARP. What are the failure modes and edge cases?" — DE Shaw (Day 17, 20)
- "How do you design IP routing between a cloud-based research environment and a co-located trading environment? What are the latency and security implications of VPN vs direct connect?" — Point72 (Day 20-21)
- "How does IP routing affect replication latency in a geo-distributed storage cluster? What routing optimizations can you apply without sacrificing fault tolerance?" — Rubrik (Day 20-21)
- "Calculate the subnets needed for a CME co-lo setup with 50 servers across separate management, market data, and order entry networks. Show the CIDR allocations." — Akuna Capital (Day 16)
- "Given a routing table with overlapping prefixes, trace the exact forwarding path for a packet. Now, what happens if two routes have identical prefix length but different metrics? How does the router break the tie?" — Five Rings Capital (Day 20)
- "Design the IP addressing and routing scheme for a multi-strategy fund with co-lo presence in NY, Chicago, and London plus cloud research infrastructure. How do you handle overlapping address spaces across environments?" — Squarepoint Capital (Day 16, 20-21)
- "Design the IP routing between co-lo racks at CME (Chicago) and NYSE/NASDAQ (NJ). What routing protocol do you use for the cross-connect links and how do you minimize convergence time on failure?" — Headlands Technologies (Day 20-21)
- "Design ECMP routing for a market maker with direct connections to 6 European exchanges. How do you ensure deterministic path selection for latency-sensitive order flow while load-balancing market data?" — Flow Traders (Day 20-21)
- "How do you design IP routing for a distributed computing cluster spanning multiple data centers? What are the tradeoffs between OSPF and BGP for internal routing in a large-scale research infrastructure?" — AQR Capital Management (Day 20-21)
- "How do you design IP addressing for exchange connectivity spanning European venues (Euronext, Eurex, LSE) and Asian venues (SGX, TSE)? What routing strategies minimize cross-region latency for systematic trading?" — QRT (Day 16, 20-21)

---

## Phase 4: TCP In Depth (Days 23-32)

*Goal*: Master TCP — the most important protocol for HFT order flow. Understand
every state, timer, and optimization from handshake to teardown.

*Why HFT cares*: TCP carries all order traffic. TCP_NODELAY, window sizing,
congestion control behavior, and TIME_WAIT handling are top interview topics.

| Weekend | Day | Topic | Key Concepts | HFT Relevance |
|---------|-----|-------|-------------|----------------|
| 19 | 23 | TCP Segment Format | Header fields, flags, sequence/ack numbers, options | Parse TCP headers; understand every field |
| 19 | 24 | Three-Way Handshake | SYN, SYN-ACK, ACK, initial sequence numbers, SYN cookies | Connection setup adds 1 RTT; pre-connect to exchanges |
| 20 | 25 | TCP State Machine | 11 states, transitions, TIME_WAIT, simultaneous close | TIME_WAIT accumulation on reconnects |
| 20 | 26 | Flow Control | Sliding window, receiver window (rwnd), window scaling (RFC 7323) | Window too small = throttled throughput |
| 21 | 27 | Congestion Control | Slow start, congestion avoidance, fast retransmit/recovery | Slow start after reconnect = first orders are slow |
| 21 | 28 | Congestion Algorithms | Cubic, BBR, Reno, NewReno, comparison | Cubic is default Linux; BBR for long-haul |
| 22 | 29 | Nagle & Delayed ACK | Nagle's algorithm, TCP_NODELAY, delayed ACK, interaction trap | TCP_NODELAY always ON in HFT — the Nagle/delayed-ACK 200ms trap |
| 22 | 30 | TCP Keepalive & Timeouts | SO_KEEPALIVE, RTO, retransmission backoff, TCP_USER_TIMEOUT | Detect dead exchange connections fast |
| 23 | 31 | TCP Performance Tuning | Buffer sizes, SO_SNDBUF/SO_RCVBUF, TCP_CORK, TCP_QUICKACK | The TCP sysctl/setsockopt checklist for HFT |
| 23 | 32 | TCP Fast Open & Recent Extensions | TFO, TCP timestamps, SACK, DSACK, ECN | TFO saves 1 RTT on reconnect |
| 24 | -- | **Capstone: TCP Stack Simulator** | -- | |
| **25** | **--** | **Buffer: review Phase 4, redo exercises, rest** | | |

**Capstone**: *TCP Stack Simulator* — Build a simplified TCP implementation:
3-way handshake, sequence number tracking, sliding window flow control,
retransmission timer, and Nagle/NODELAY toggle. Visualize state transitions.

**Interview questions for this phase:**
- "Explain TCP congestion control end to end. Draw the cwnd graph." — Jane Street (Day 27-28)
- "What is the Nagle/delayed-ACK interaction problem? How do you fix it?" — Jane Street (Day 29)
- "Why is TIME_WAIT necessary? What problems does it cause at scale?" — Jane Street (Day 25)
- "Explain the TCP state machine. What happens during simultaneous close?" — Two Sigma (Day 25)
- "How do you tune TCP for a high-throughput, low-latency connection?" — Two Sigma (Day 31)
- "What does TCP_NODELAY do?" — Common across firms (Day 29)
- "Explain the 3-way handshake." — Common across firms (Day 24)
- "Compare TCP and UDP for order flow vs market data. Why the split?" — Tower Research (Day 23-32 + Phase 5)
- "What's the difference between SO_SNDBUF and TCP_WMEM? When would you tune each?" — HRT (Day 31)
- "A trader reports that order acknowledgements are arriving in bursts. What TCP mechanism might cause this and how do you fix it?" — Jump Trading (Day 29)
- "Explain TCP SACK and DSACK. Why are they important for retransmission performance?" — Two Sigma (Day 32)
- "What is TCP_QUICKACK and when would you use it in a trading system?" — HRT (Day 31)
- "How does TCP Fast Open save latency on reconnects? What are the security implications?" — Citadel (Day 32)
- "You notice a TCP connection to an exchange is only using half the available bandwidth. Walk through your debugging process." — Jane Street (Day 26-31)
- "What's the difference between TCP_CORK and TCP_NODELAY? Can you use both on the same socket?" — Tower Research (Day 31)
- "Explain SYN cookies. Why might an exchange gateway use them under load?" — DRW (Day 24)
- "How does the RTO (retransmission timeout) affect trading during packet loss? How is RTO calculated?" — Virtu (Day 30)
- "You're building the TCP order entry path to NSE. List every socket option you'd set and every sysctl you'd tune. Explain why each one matters for latency." — Graviton (Day 29, 31)
- "A trader complains that the first few orders after a reconnect to the exchange are slow. Explain the TCP mechanism causing this and how you'd mitigate it." — Alphagrep (Day 27)
- "Implement a non-blocking TCP client that connects to an exchange, sends an order, and handles partial sends/receives correctly." — Quantbox (Day 23-31)
- "Explain the interaction between Nagle's algorithm and delayed ACKs. You see 40ms spikes on an order path — walk through your diagnosis." — Quadeye (Day 29)
- "How do you measure TCP round-trip time for a connection to the exchange? What's the difference between smoothed RTT and RTT variance, and how do they affect RTO?" — NK Securities (Day 30)
- "Design a TCP connection management layer for a system that maintains persistent connections to 20 exchange gateways across multiple regions. How do you handle reconnection, health checking, and failover?" — WorldQuant (Day 25, 30, 31)
- "Explain the TCP/UDP tradeoff for options market data vs order entry. Under what circumstances would you choose TCP for a market data feed?" — SIG (Day 23-32)
- "Describe how TCP's congestion control interacts with high-throughput data pipelines. How would you tune TCP for a bulk transfer of historical market data between data centers?" — DE Shaw (Day 27-28, 31)
- "A monitoring system reports intermittent TCP retransmissions on an exchange connection. Walk through your complete diagnostic process from packet capture to root cause." — Point72 (Day 30)
- "How do you tune TCP for large-scale data replication across wide-area networks? What's the impact of bandwidth-delay product on throughput and how do you calculate optimal buffer sizes?" — Rubrik (Day 26, 31)
- "You're building the TCP order entry path to CME. List the exact sequence of setsockopt calls you'd make, in order, and explain why each one matters for latency." — Akuna Capital (Day 29, 31)
- "Draw the complete TCP state machine from memory. What happens if a FIN is lost during teardown? Walk through every timer involved in connection close, including TIME_WAIT." — Five Rings Capital (Day 25, 30)
- "How do you tune TCP for replicating strategy signals and position data between a co-lo in NY and a cloud research environment in another region? What's the impact of bandwidth-delay product on window sizing?" — Squarepoint Capital (Day 26, 31)
- "For an ultra-low-latency order entry path to an exchange, list every TCP socket option and sysctl parameter you'd set. How does TCP_NODELAY interact with your application's message batching strategy?" — Headlands Technologies (Day 29, 31)
- "You maintain persistent TCP/FIX connections to 6 European exchanges. Design your TCP keepalive and timeout strategy to detect stale connections within 100ms without generating false positives across venues with different response characteristics." — Flow Traders (Day 30)
- "How do you tune TCP for maximum throughput on a high-bandwidth data pipeline transferring terabytes of market data daily between data centers? Compare Cubic vs BBR for this use case." — AQR Capital Management (Day 27-28, 31)
- "How does TCP tuning differ for exchange connections with varying RTT profiles — e.g., 50μs within a London co-lo vs 2ms to a Singapore exchange? What parameters must change and why?" — QRT (Day 26, 31)

---

## Phase 5: UDP & Multicast (Days 33-39)

*Goal*: Master UDP and multicast — the protocols that carry market data at
every exchange worldwide.

*Why HFT cares*: Market data = UDP multicast. This is the most directly
HFT-relevant networking phase. Expect deep interview questions here.

| Weekend | Day | Topic | Key Concepts | HFT Relevance |
|---------|-----|-------|-------------|----------------|
| 26 | 33 | UDP Fundamentals | Header format (8 bytes!), no connection, no retransmit, checksums | UDP for market data — minimal overhead |
| 26 | 34 | Multicast Concepts | Class D addresses, multicast groups, TTL scoping, delivery models | Every exchange publishes market data via multicast |
| 27 | 35 | IGMP & Group Management | IGMPv2/v3, join/leave, querier, snooping | IGMP snooping prevents flooding; join latency matters |
| 27 | 36 | Multicast Routing | PIM-SM, PIM-DM, RPT/SPT, rendezvous point | Understanding the multicast tree to the exchange |
| 28 | 37 | Reliable Multicast | PGM (RFC 3208), NACK-based recovery, sequence gaps | Gap detection and recovery for market data |
| 28 | 38 | Market Data Feed Architecture | A/B feed arbitration, sequence numbers, snapshot vs incremental | The core architecture of every market data system |
| 29 | 39 | UDP Performance | SO_RCVBUF sizing, packet drops, kernel timestamps, busy polling | Tuning to never drop a market data packet |
| 30 | -- | **Capstone: Market Data Feed System** | -- | |
| **31** | **--** | **Buffer: review Phase 5, redo exercises, rest** | | |

**Capstone**: *Market Data Feed System* — Build a complete market data
distribution system: publisher sends multicast messages with sequence
numbers, subscribers join groups, detect gaps, request retransmissions,
and maintain an order book from incremental updates.

**Interview questions for this phase:**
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

---

## Phase 6: Application Layer Protocols (Days 40-47)

*Goal*: Understand the protocols that sit on top of TCP/UDP — both general
(DNS, HTTP) and HFT-specific (FIX, ITCH, SBE).

*Why HFT cares*: You'll implement FIX engines and binary protocol parsers.
DNS resolution latency and HTTP API performance also matter.

| Weekend | Day | Topic | Key Concepts | HFT Relevance |
|---------|-----|-------|-------------|----------------|
| 32 | 40 | DNS Deep Dive | Hierarchy, recursive/iterative resolution, caching, TTL, EDNS | DNS resolution adds latency; cache or hardcode IPs |
| 32 | 41 | HTTP/1.1 & HTTP/2 | Persistent connections, pipelining, multiplexing, HPACK, server push | REST APIs for non-latency-critical paths |
| 33 | 42 | HTTP/3 & QUIC | UDP-based, 0-RTT, built-in TLS, stream multiplexing | Future of web transport; no HoL blocking |
| 33 | 43 | WebSockets | Upgrade handshake, framing, ping/pong, backpressure | Crypto exchanges use WebSocket feeds |
| 34 | 44 | FIX Protocol | Tag-value format, session layer, message types (New/Cancel/Fill) | THE protocol for equity/futures order flow |
| 34 | 45 | Binary Protocols: ITCH & OUCH | NASDAQ ITCH (market data), OUCH (order entry), message parsing | Direct exchange connectivity; zero parsing overhead |
| 35 | 46 | SBE & FlatBuffers | Simple Binary Encoding, schema-driven, zero-copy deserialization | Modern binary protocols for lowest latency |
| 35 | 47 | Protocol Design Principles | Framing, length-prefix vs delimiter, versioning, backward compat | Designing internal protocols between trading components |
| 36 | -- | **Capstone: FIX Engine** | -- | |
| **37** | **--** | **Buffer: review Phase 6, redo exercises, rest** | | |

**Capstone**: *FIX Engine* — Build a FIX protocol engine: session-level
(Logon, Heartbeat, Logout, sequence reset) and application-level
(NewOrderSingle, ExecutionReport, OrderCancelRequest). Parse and generate
FIX messages, maintain sequence numbers, handle reconnection.

**Capstone (bonus)**: *ITCH 5.0 Feed Handler* — Parse NASDAQ ITCH 5.0 binary
messages inside SoupBinTCP framing, build an order book, and compute the BBO
(Best Bid/Offer) from raw market data. ITCH parsing is a top HFT coding question.

**Interview questions for this phase:**
- "Parse this binary protocol from a UDP socket." — HRT (ITCH/OUCH/SBE)
- "Implement a binary message parser with length-prefix framing." — HRT (Day 47)
- "Explain the FIX protocol session layer: logon, heartbeats, sequence numbers." — DRW (Day 44)
- "Compare ITCH and SBE for market data encoding. What are the tradeoffs in parsing speed, flexibility, and schema evolution?" — HRT (Day 45-46)
- "How do you handle message framing on a TCP stream? Compare length-prefix, delimiter, and fixed-size approaches." — Jump Trading (Day 47)
- "What are the key FIX message types for order entry? Walk through a NewOrderSingle to ExecutionReport flow." — Virtu (Day 44)
- "Why do crypto exchanges use WebSocket feeds while traditional exchanges use binary protocols over UDP?" — Two Sigma (Day 43)
- "DNS resolution adds latency on first connection. What strategies do HFT firms use to eliminate DNS lookup time?" — Jane Street (Day 40)
- "Design a binary protocol for internal communication between a strategy engine and an order gateway. What fields do you need?" — Citadel (Day 47)
- "What is QUIC's 0-RTT connection establishment? How does it compare to TCP Fast Open + TLS 1.3?" — Tower Research (Day 42)
- "How does FIX handle sequence number gaps during a reconnect? What's the difference between a gap fill and a resend?" — DRW (Day 44)
- "Implement a zero-copy parser for NASDAQ ITCH 5.0 Add Order messages given the binary spec." — HRT (Day 45)
- "NSE uses a binary protocol for market data similar to ITCH. Given this message spec, implement a zero-copy parser that extracts order book updates without any heap allocations." — Graviton (Day 45-46)
- "Explain the FIX protocol session layer. How do you handle sequence number gaps on reconnect to an exchange? Walk through a resend request flow." — Alphagrep (Day 44)
- "Design a binary protocol for communication between a market data handler and a strategy engine. What fields do you include, how do you handle versioning, and why length-prefix over delimiter framing?" — Quantbox (Day 47)
- "Compare the binary feed protocols used by NSE, BSE, and SGX. What are the common patterns and how do you build a normalized parser that handles all three?" — Quadeye (Day 45-46)
- "Parse a binary market data message from BSE given the spec: 2-byte message type, 4-byte sequence number, 8-byte timestamp, variable-length payload. Implement it handling partial reads from a UDP socket." — NK Securities (Day 45, 47)
- "Design a REST API for querying historical market data with sub-second response times. How do you handle pagination, rate limiting, and caching for 10 million records?" — WorldQuant (Day 41, 47)
- "How would you design a binary protocol parser that handles both OPRA and ITCH message formats with a common interface? What abstraction layer do you use?" — SIG (Day 45-46)
- "Compare the design tradeoffs of length-prefixed vs self-describing binary protocols for a high-throughput data pipeline. When does schema evolution matter and how do you handle it?" — DE Shaw (Day 46-47)
- "How do you design a market data normalization layer that ingests FIX, ITCH, and proprietary exchange protocols into a uniform internal format with minimal per-message overhead?" — Point72 (Day 44-46)
- "Compare gRPC, Thrift, and custom binary protocols for inter-service RPC in a distributed storage system. What are the latency, throughput, and developer productivity tradeoffs?" — Rubrik (Day 46-47)
- "Parse a CME MDP3 market data message from raw bytes. How do you handle template-based SBE decoding and maintain an order book from incremental updates?" — Akuna Capital (Day 45-46)
- "Design a binary protocol from scratch for communicating between a strategy engine and an order gateway. Justify every field, byte-alignment decision, and endianness choice from first principles." — Five Rings Capital (Day 47)
- "Design an internal API protocol for distributing strategy signals from a cloud research environment to co-lo execution engines. What format, framing, and versioning strategy do you use when latency requirements differ across the path?" — Squarepoint Capital (Day 47)
- "Design a binary protocol for an FPGA-based order gateway that communicates with a software strategy engine. What constraints does FPGA parsing impose on message format, alignment, and field ordering?" — Headlands Technologies (Day 45-47)
- "Compare the FIX dialect variations across Euronext, Eurex, and LSE. What session-level and application-level differences must your FIX engine handle, and how do you design a gateway that supports all three?" — Flow Traders (Day 44)
- "Design a REST/gRPC API for a market data query service serving quantitative researchers. How do you handle large result sets, streaming updates, and API versioning for backward compatibility?" — AQR Capital Management (Day 41, 47)
- "How do you build a normalized binary protocol parser that handles feed formats from Euronext, Eurex, SGX, and TSE with a common interface? What abstraction layer minimizes per-message overhead?" — QRT (Day 45-46)

---

## Phase 7: Socket Programming (Days 48-56)

*Goal*: Master the socket API — the bridge between your application and the
network stack. Build real networked systems from scratch.

*Why HFT cares*: Every trading system is built on sockets. Knowing the API
deeply — including non-obvious options and failure modes — is required.

| Weekend | Day | Topic | Key Concepts | HFT Relevance |
|---------|-----|-------|-------------|----------------|
| 38 | 48 | Socket API Fundamentals | socket(), bind(), listen(), accept(), connect(), send(), recv() | The foundation of all network programming |
| 38 | 49 | TCP Client-Server | Connection lifecycle, error handling, partial sends, graceful shutdown | Building reliable order connections |
| 39 | 50 | UDP Client-Server | sendto/recvfrom, connected UDP sockets, ICMP errors | Market data receiver implementation |
| 39 | 51 | Non-Blocking I/O | fcntl O_NONBLOCK, EAGAIN/EWOULDBLOCK, partial operations | Never block the hot path |
| 40 | 52 | I/O Multiplexing: select & poll | select(), poll(), fd_set, event-driven architecture | Foundation for event loops |
| 40 | 53 | I/O Multiplexing: epoll & kqueue | epoll_create/ctl/wait, kqueue/kevent, edge vs level triggered | Production event loops use epoll/kqueue |
| 41 | 54 | Socket Options Deep Dive | SO_REUSEADDR, SO_REUSEPORT, TCP_NODELAY, SO_TIMESTAMP, IP_ADD_MEMBERSHIP | The setsockopt checklist for HFT sockets |
| 41 | 55 | Advanced Socket Techniques | Scatter-gather I/O (readv/writev), ancillary data (cmsg), SCM_RIGHTS | Zero-copy patterns, fd passing between processes |
| 42 | 56 | Connection Pooling & Management | Pre-connected sockets, reconnection strategies, health checks | Always-connected to exchange; fast failover |
| 43 | -- | **Capstone: Event-Driven Network Framework** | -- | |
| **44** | **--** | **Buffer: review Phase 7, redo exercises, rest** | | |

**Capstone**: *Event-Driven Network Framework* — Build a Python networking
framework with an epoll/kqueue event loop, non-blocking TCP/UDP support,
timer management, and connection pooling. Use it to build a multi-client
echo server handling 1000+ concurrent connections.

**Interview questions for this phase:**
- "Explain how epoll works internally. Edge-triggered vs level-triggered?" — Jane Street (Day 53)
- "How does epoll work?" — Common across firms (Day 53)
- "Implement an epoll-based TCP server." — Citadel (Day 53)
- "What socket options do you set on a UDP multicast receiver in a low-latency system?" — HRT (Day 54)
- "Build a zero-copy file transfer using sendfile." — Tower Research (Day 55)
- "How do you set up a UDP multicast receiver? Walk through the socket calls." — DRW (Day 50)
- "What's the difference between blocking and non-blocking connect()? How do you handle EINPROGRESS?" — Jump Trading (Day 51)
- "Explain scatter-gather I/O (readv/writev). Why is it useful for sending protocol headers + payload without copying?" — HRT (Day 55)
- "How do you implement a non-blocking TCP connect with timeout using epoll?" — Citadel (Day 51-53)
- "What is SO_TIMESTAMP and how do you retrieve kernel receive timestamps from ancillary data (cmsg)?" — HRT (Day 54-55)
- "Compare select, poll, and epoll. At what connection count does each approach break down and why?" — Two Sigma (Day 52-53)
- "How would you design a connection pool that pre-connects to 5 exchanges and handles reconnection with exponential backoff?" — Virtu (Day 56)
- "What is SO_REUSEPORT and how can it be used to load-balance incoming connections across multiple receiver processes?" — Jump Trading (Day 54)
- "You call send() and it returns fewer bytes than you passed. What happened and how do you handle it correctly?" — Jane Street (Day 49)
- "Write a raw socket program that receives UDP multicast packets, timestamps them with SO_TIMESTAMPING, and parses a binary market data protocol — all without any blocking calls." — Graviton (Day 50, 54-55)
- "How do you set up a non-blocking TCP connection to an exchange with a custom timeout? Walk through the socket calls, including handling EINPROGRESS with epoll." — Alphagrep (Day 51, 53)
- "Implement an event-driven server using epoll that handles both TCP order connections and UDP multicast market data on the same event loop. How do you prioritize market data over order acknowledgements?" — Quantbox (Day 52-53)
- "What is SO_BUSY_POLL and how does it interact with epoll? When would you use busy polling on a market data socket vs relying on interrupt-driven epoll?" — Quadeye (Day 53-54)
- "Explain the difference between SO_TIMESTAMP, SO_TIMESTAMPNS, and hardware timestamps via SO_TIMESTAMPING. Implement a receiver that extracts kernel receive timestamps from cmsg." — NK Securities (Day 54-55)
- "Design a connection pooling and health-check system for a distributed application that connects to 50 backend services. How do you handle stale connections, reconnection storms, and load balancing?" — WorldQuant (Day 56)
- "How would you implement a UDP multicast receiver for all 48 OPRA channels that processes them on a single event loop without blocking? What's your strategy for prioritizing channels?" — SIG (Day 50, 52-53)
- "Design a connection management system that maintains persistent TCP connections to 10 exchanges with automatic failover, health checking, and load-balanced reconnection." — DE Shaw (Day 56)
- "How do you implement health-check probes for exchange connections that detect issues within 100ms without adding overhead to the trading path?" — Point72 (Day 56)
- "Implement a non-blocking RPC client that handles request pipelining, timeouts, and backpressure. How do you manage send and receive buffers to avoid head-of-line blocking?" — Rubrik (Day 49, 51, 53)
- "Write a socket program that joins CME multicast groups, sets all necessary socket options for low-latency reception, and processes market data with SO_BUSY_POLL. Show every setsockopt call." — Akuna Capital (Day 50, 54)
- "What is the exact sequence of system calls from socket creation to receiving the first UDP multicast packet? What can go wrong at each step and how do you handle each failure mode?" — Five Rings Capital (Day 48-50)
- "Design a connection management system for a hybrid cloud-colo architecture where research processes in the cloud need low-overhead access to market data in co-lo. What socket options and connection strategies do you use at the boundary?" — Squarepoint Capital (Day 56)
- "What is the difference between SO_BUSY_POLL and busy-waiting in userspace on a raw socket? For an ultra-low-latency market data path, when would you choose each approach and what are the CPU tradeoffs?" — Headlands Technologies (Day 54)
- "Implement an event loop that manages TCP/FIX connections to 6 European exchanges and UDP multicast receivers for their market data feeds simultaneously. How do you prioritize events when multiple exchanges fire at once?" — Flow Traders (Day 52-53)
- "Design a socket-level monitoring framework that tracks connection health, throughput, and error rates across thousands of connections in a distributed research infrastructure without impacting application performance." — AQR Capital Management (Day 56)

---

## Phase 8: Network Security & TLS (Days 57-63)

*Goal*: Understand encryption, authentication, and the performance cost of
security — when to pay it and when to avoid it.

*Why HFT cares*: TLS handshakes add latency. Knowing when security is
required vs avoidable (private co-lo networks) is a design decision.

| Weekend | Day | Topic | Key Concepts | HFT Relevance |
|---------|-----|-------|-------------|----------------|
| 45 | 57 | Cryptography Fundamentals | Symmetric (AES), asymmetric (RSA, ECDH), hashing (SHA-256), MACs | Understanding what TLS does under the hood |
| 45 | 58 | TLS Handshake & TLS 1.3 | Full handshake, session resumption, 0-RTT, cipher suites | TLS 1.3 = 1 RTT; 0-RTT for reconnects |
| 46 | 59 | Certificate Management | PKI, CA hierarchy, certificate chains, OCSP stapling, pinning | Certificate rotation without downtime |
| 46 | 60 | TLS Performance | Handshake cost, symmetric encryption overhead, kernel TLS (kTLS) | When TLS overhead matters and when it doesn't |
| 47 | 61 | Network Attacks & Defenses | SYN flood, ARP spoofing, DNS poisoning, amplification attacks | Protecting exchange connectivity |
| 47 | 62 | Firewalls & ACLs | iptables/nftables, stateful vs stateless, connection tracking | Firewall rules on co-lo servers; conntrack overhead |
| 48 | 63 | Secure Network Design | Defense in depth, network segmentation, zero-trust, VPN/IPsec | Private networks in co-lo; MPLS circuits to exchanges |
| 49 | -- | **Capstone: TLS Proxy** | -- | |
| **50** | **--** | **Buffer: review Phase 8, redo exercises, rest** | | |

**Capstone**: *TLS Proxy* — Build a TCP proxy that terminates TLS on the
client side and forwards plaintext to the backend. Measure handshake
latency, compare TLS 1.2 vs 1.3, and benchmark throughput with/without
encryption.

**Interview questions for this phase:**
- "What happens when your conntrack table fills up? How do you avoid it?" — Citadel (Day 62)
- "Walk through the TLS 1.3 handshake step by step. How many round trips does it take vs TLS 1.2?" — Jane Street (Day 58)
- "When would you use TLS on trading connections vs relying on physical network isolation in a co-lo?" — HRT (Day 63)
- "What is kernel TLS (kTLS) and how does it reduce encryption overhead compared to userspace TLS?" — Jump Trading (Day 60)
- "How does a SYN flood attack work and what defenses can you deploy without adding latency to legitimate connections?" — Citadel (Day 61)
- "Explain certificate pinning. Why might an exchange gateway use it and what operational challenges does it create?" — Tower Research (Day 59)
- "What's the performance difference between AES-GCM and ChaCha20-Poly1305? When would you choose each?" — Two Sigma (Day 57)
- "Design network segmentation for a trading firm's co-lo rack. What traffic should be isolated and how?" — Citadel (Day 63)
- "How does ARP spoofing work? In a shared co-lo environment, what prevents another tenant from intercepting your traffic?" — Optiver/IMC (Day 61)
- "What is IPsec and when would you use it for exchange connectivity vs private MPLS circuits?" — DRW (Day 63)
- "In an NSE co-lo environment, all servers are on the same private Layer 2 network. Do you still need TLS for order entry? What attack vectors exist even on a private co-lo network?" — Graviton (Day 60, 63)
- "How do you secure FIX connections to an exchange that requires TLS? What's the handshake latency overhead and how do you minimize it with session resumption?" — Alphagrep (Day 58, 60)
- "What is the performance cost of iptables/nftables on the fast path? How do you implement packet filtering without kernel firewall overhead?" — Quantbox (Day 62)
- "Compare TLS 1.3 handshake latency with TCP Fast Open + TLS session resumption. What's the minimum number of round trips to establish a secure connection?" — Quadeye (Day 58, 60)
- "Design network segmentation for a co-lo rack where you need strict isolation between market data ingestion, strategy computation, and order submission. What firewall rules, VLANs, and ACLs do you use?" — NK Securities (Day 62-63)
- "In a co-located environment receiving OPRA feeds, what network security threats exist even on a private network? How do you protect options market data without adding latency?" — SIG (Day 61, 63)
- "How do you design encrypted inter-datacenter links that minimize latency overhead? Compare TLS, IPsec, and MACsec for a high-throughput research data pipeline." — DE Shaw (Day 58, 63)
- "Design a zero-trust network architecture for a trading firm with both cloud and co-lo components. How do you handle authentication and authorization at each network boundary?" — Point72 (Day 63)
- "How do you implement encryption at rest and in transit for a distributed storage system without significantly impacting replication throughput? What's the CPU cost of AES-NI?" — Rubrik (Day 57, 60)
- "Calculate the exact byte overhead and latency TLS 1.3 adds to a 100-byte order message round trip. Break it down into handshake cost, record layer framing, and symmetric encryption time." — Five Rings Capital (Day 58, 60)
- "How do you secure the network boundary between cloud research infrastructure and co-lo execution? Compare VPN, direct connect with MACsec, and application-level TLS for different traffic classes." — Squarepoint Capital (Day 63)
- "In a shared co-lo facility, what Layer 2 and Layer 3 security measures protect your exchange connectivity from other tenants? What threat model do you consider beyond standard network isolation?" — Headlands Technologies (Day 61, 63)
- "How do you design certificate management and TLS rotation for FIX connections to 6 European exchanges, each with different TLS requirements and certificate authorities, without causing connection drops?" — Flow Traders (Day 59-60)
- "Design a network security architecture for a research infrastructure where hundreds of researchers need access to market data and computing resources. How do you balance security with usability at scale?" — AQR Capital Management (Day 63)
- "How do you design a unified security policy for exchange connections spanning European and Asian jurisdictions with different regulatory requirements for data encryption and network isolation?" — QRT (Day 63)

---

## Phase 9: Low-Latency Networking (Days 64-72)

*Goal*: The HFT networking masterclass — kernel bypass, hardware timestamps,
RDMA, and every technique firms use to shave microseconds.

*Why HFT cares*: This IS the job for network engineers at HFT firms.
Every topic here maps directly to production systems.

| Weekend | Day | Topic | Key Concepts | HFT Relevance |
|---------|-----|-------|-------------|----------------|
| 51 | 64 | Network Latency Anatomy | Wire latency, serialization delay, switch latency, kernel latency | Decomposing end-to-end latency into components |
| 51 | 65 | NIC Architecture | Ring buffers, DMA, RSS, interrupt coalescing, offloads | Understanding what the NIC does before your code runs |
| 52 | 66 | Kernel Bypass: DPDK | Poll-mode drivers, EAL, mbuf, huge pages, CPU pinning | The dominant bypass technology in HFT |
| 52 | 67 | Kernel Bypass: AF_XDP & XDP | XDP hooks, AF_XDP sockets, UMEM, zero-copy mode | Lighter-weight bypass gaining adoption |
| 53 | 68 | RDMA & InfiniBand | RDMA verbs, one-sided ops, connection management, RoCE | Lowest latency for co-located systems |
| 53 | 69 | Hardware Timestamps & PTP | NIC timestamps, SO_TIMESTAMPING, PTP (IEEE 1588), clock sync | Nanosecond-accurate timing across machines |
| 54 | 70 | Network Tuning Checklist | Socket buffers, interrupt coalescing, RSS, busy polling, sysctl | The complete NIC/network tuning playbook |
| 54 | 71 | Multicast Optimization | Kernel bypass for multicast, hardware filtering, group management | Fastest market data ingestion |
| 55 | 72 | Network Monitoring & Debugging | tcpdump, ss, netstat, /proc/net, ethtool counters, packet drops | Finding and fixing packet loss and latency spikes |
| 56 | -- | **Capstone: Ultra-Low-Latency Market Data Receiver** | -- | |
| **57** | **--** | **Buffer: review Phase 9, redo exercises, rest** | | |

**Capstone**: *Ultra-Low-Latency Market Data Receiver* — Build a market data
receiver that: uses raw sockets or AF_PACKET for minimal kernel overhead,
timestamps packets with hardware-granularity clocks, parses binary market
data, feeds into a lock-free ring buffer, and reports per-packet latency
histograms with p50/p99/p99.9.

**Interview questions for this phase:**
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

---

## Phase 10: HFT Network Architecture (Days 73-78)

*Goal*: Put it all together — understand the complete network architecture
of a trading firm from exchange connectivity to internal infrastructure.

*Why HFT cares*: Senior interviews ask you to design network architectures.
This phase gives you the vocabulary and patterns.

| Weekend | Day | Topic | Key Concepts | HFT Relevance |
|---------|-----|-------|-------------|----------------|
| 58 | 73 | Exchange Connectivity | Cross-connects, dedicated circuits, A/B feeds, failover | Physical layer of exchange connectivity |
| 58 | 74 | Co-location Architecture | Rack layout, switch topology, cable management, power/cooling | The physical environment of HFT servers |
| 59 | 75 | Market Data Architecture | Feed handlers, normalization, distribution, arbitrage detection | How market data flows through the firm |
| 59 | 76 | Order Routing Architecture | Smart order routing, venue selection, FIX gateways, drop copies | How orders flow from strategy to exchange |
| 60 | 77 | Network Redundancy & Failover | Active-passive, active-active, link failover, gateway failover | Never lose exchange connectivity |
| 60 | 78 | Microwave & Shortwave Networks | Line-of-sight links, weather impact, latency arbitrage | Cross-exchange latency competition |
| 61 | -- | **Capstone: Trading Network Simulator** | -- | |
| **62** | **--** | **Buffer: review Phase 10, redo exercises, rest** | | |

**Capstone**: *Trading Network Simulator* — Build a complete simulation of
an HFT firm's network: exchange feed simulators, market data handlers,
strategy engines, order gateways, with realistic network delays, failover
testing, and latency measurement at every hop.

**Interview questions for this phase:**
- "Design a network architecture for a multi-strategy firm with 5 exchange connections." — Citadel (Day 73-78)
- "Design exchange connectivity with sub-second failover and no duplicate orders." — Jump Trading (Day 77)
- "How do you design rack layout in a co-location facility to minimize cable length to the exchange matching engine?" — HRT (Day 74)
- "Explain A/B feed connectivity. Why do exchanges provide redundant feeds and how do you arbitrate between them?" — Virtu (Day 73)
- "What is smart order routing? How do you select the best venue for an order based on latency, fees, and liquidity?" — Two Sigma (Day 76)
- "Design a feed handler architecture that normalizes market data from 5 different exchanges into a common internal format." — Virtu (Day 75)
- "What are the latency characteristics of microwave vs millimeter wave vs fiber for cross-exchange links? When is each used?" — Jump Trading (Day 78)
- "How do you implement gateway failover without sending duplicate orders? Walk through sequence number management." — Jane Street (Day 77)
- "What is a drop copy and why is it important for risk management and reconciliation?" — DRW (Day 76)
- "Compare active-active vs active-passive failover for exchange connections. What are the tradeoffs in complexity and failover time?" — Tower Research (Day 77)
- "Design the monitoring and alerting system for a co-located trading infrastructure. What metrics do you track and what latency budget can the monitoring consume?" — Citadel (Day 73-78)
- "Design the complete network architecture for a co-lo setup at NSE: rack layout, switch topology, NIC selection, cable lengths, multicast feed ingestion via DPDK, and TCP order entry. How do you minimize the total tick-to-trade latency?" — Graviton (Day 73-78)
- "You're setting up exchange connectivity to both NSE and BSE from the same co-lo facility. Design the A/B feed architecture, failover mechanism, and order routing topology." — Alphagrep (Day 73, 75, 77)
- "Design a feed handler that normalizes binary market data from NSE, BSE, and SGX into a common internal format. What protocol do you use for internal distribution and why?" — Quantbox (Day 75-76)
- "How do you design rack layout to minimize cable length to the exchange cross-connect? What's the latency difference between a 1m and 5m cable at 10G?" — Quadeye (Day 74)
- "Design a market data system that receives feeds from 3 Indian exchanges (NSE, BSE, MCX), detects arbitrage opportunities across them, and routes orders back. What are the latency constraints at each hop?" — NK Securities (Day 73-78)
- "Design the network architecture for a globally distributed research platform that collects market data from 20 exchanges, processes it in a central data center, and serves results via API to researchers in 5 offices." — WorldQuant (Day 73-78)
- "Design the network architecture for receiving all 48 OPRA channels at a co-lo facility. How do you handle the aggregate bandwidth and processing requirements of the full US options market data feed?" — SIG (Day 73-75)
- "Design a globally distributed trading infrastructure where research runs in one location and execution in another. How do you architect the network to minimize the impact of geographic distance on strategy signals?" — DE Shaw (Day 73-78)
- "Design a hybrid cloud-colo architecture where quantitative research runs in the cloud but execution happens in co-lo. What are the networking challenges at the boundary and how do you solve them?" — Point72 (Day 73-78)
- "How does network partition handling differ between consensus-based (Raft/Paxos) and eventual-consistency storage systems? Design the partition detection and recovery mechanism for a geo-distributed cluster." — Rubrik (Day 77)
- "Design co-lo connectivity to CME and CBOE from a single Chicago facility. How do you handle A/B feeds, cross-exchange failover, and latency measurement for options market data?" — Akuna Capital (Day 73-75, 77)
- "Design a latency measurement framework that can pinpoint exactly where microseconds are lost in a tick-to-trade path spanning NIC, feed handler, strategy engine, and order gateway. What instrumentation do you add at each hop?" — Five Rings Capital (Day 73-78)
- "Design the network architecture for a multi-strategy fund with research in the cloud, execution in co-lo at 3 exchanges, and a central risk system. How do you architect the network boundaries between these environments?" — Squarepoint Capital (Day 73-78)
- "Design the complete co-lo network architecture for a US options market maker with presence at CME (Chicago) and NASDAQ/NYSE (NJ). How do you minimize tick-to-trade latency for options and equities simultaneously across both sites?" — Headlands Technologies (Day 73-78)
- "Design exchange connectivity for a European ETF market maker connected to Euronext, Eurex, LSE, Borsa Italiana, and SIX simultaneously. How do you architect redundancy and failover across 5 venues from an Amsterdam hub?" — Flow Traders (Day 73, 77)
- "Design the network architecture for a quantitative research platform that ingests market data from 30 global exchanges, stores it in a distributed data lake, and serves it to 500 researchers. What are the throughput bottlenecks?" — AQR Capital Management (Day 73-78)
- "Design the network architecture for a systematic trading firm with execution in London, Paris, and Singapore. How do you architect cross-region connectivity for signal distribution while maintaining independent local execution?" — QRT (Day 73-78)

---

## Interview Prep (Day 79)

| Section | Format | Count |
|---------|--------|-------|
| Rapid Fire | 30-second answers | 20 questions |
| Deep Dive | Whiteboard-style explanation | 5 topics |
| Packet Analysis | "What's wrong with this capture?" | 5 scenarios |
| System Design | Design a network subsystem | 3 prompts |
| Troubleshooting | "Users report latency spikes..." | 3 scenarios |

### Rapid Fire Questions

1. What are the 4 layers of the TCP/IP model?
2. What's the difference between a switch and a router?
3. How big is a TCP header? UDP header?
4. What does TCP_NODELAY do?
5. Why do HFT systems use UDP multicast for market data?
6. What's the Nagle/delayed-ACK interaction problem?
7. What's IGMP and why does it matter?
8. Explain the TCP 3-way handshake in 15 seconds.
9. What's TIME_WAIT and why does it exist?
10. What's the difference between SO_REUSEADDR and SO_REUSEPORT?
11. What's a jumbo frame and why use it?
12. What's cut-through switching vs store-and-forward?
13. Explain ARP in 15 seconds.
14. What's the bandwidth-delay product?
15. What's kernel bypass and why does HFT use it?
16. What's RDMA?
17. What's PTP and why is it important for HFT?
18. What's the FIX protocol?
19. What's the difference between epoll edge-triggered and level-triggered?
20. How do you detect packet loss?

### Deep Dive Topics

1. **Walk through what happens when you type a URL**: DNS → TCP handshake →
   TLS handshake → HTTP request → response → rendering. Cover every network
   layer. Then explain how HFT optimizes each step.

2. **Explain TCP congestion control end to end**: Slow start → congestion
   avoidance → fast retransmit → fast recovery. Draw the cwnd graph. Explain
   why slow start hurts on reconnect.

3. **Design a multicast market data system**: Exchange → switch → NIC →
   kernel → userspace. A/B feed arbitration, sequence gap detection,
   snapshot recovery. Explain each optimization.

4. **Compare DPDK, AF_XDP, and kernel networking**: Architecture diagram
   for each. Latency, throughput, complexity tradeoffs. When to use each.

5. **Explain the FIX protocol session layer**: Logon, sequence numbers,
   heartbeats, resend requests, gap fills, logout. What happens on disconnect.

### System Design Prompts

1. **Design market data distribution for a multi-strategy firm**: Exchange
   multicast → feed handler → normalization → fan-out to 20 strategy
   processes. Requirements: <1μs added latency, no data loss, A/B failover.

2. **Design exchange connectivity with failover**: Primary and backup
   connections to 5 exchanges. Requirements: sub-second failover, no
   duplicate orders, sequence number management.

3. **Design a network monitoring system for a trading floor**: Monitor
   latency, packet loss, switch health, NIC errors, and alert on anomalies.
   Must not add latency to the trading path.

---

## Supplementary Topics

Topics identified from real HFT interview experiences that extend the main curriculum.
Files are in `supplementary/content/`.

| # | Topic | Covers Gap In | Asked At |
|---|-------|---------------|----------|
| S1 | BFD (Bidirectional Forwarding Detection) | Phase 10 Day 77 | Jump, Citadel |
| S2 | BGP Path Selection Deep Dive | Phase 3 Day 21 | Jump, Citadel, Two Sigma |
| S3 | CME MDP3 Protocol | Phase 6 Day 45 | Jump, HRT |
| S4 | Vendor Kernel Bypass (OpenOnload, Exablaze, VMA) | Phase 9 Day 66 | HRT, Jump, Tower |

---

## Past Interview Questions (by firm)

Sourced from Glassdoor, Blind, Reddit, engineering blogs, and interview prep repos.
Use these to practice after completing the relevant phase.

### HRT (Hudson River Trading)

**Networking / Systems**
1. "Walk through what happens when a market data packet arrives at the NIC and reaches your application." (Phases 9-10)
2. "Why is a TLB miss expensive? How many memory accesses does a page walk require for 4KB pages?" (OS repo — but tests networking awareness of memory costs)
3. "Compare kernel bypass approaches. When would you choose DPDK over OpenOnload?" (Phase 9 + Supp S4)
4. "Design a market data distribution system with <1μs added latency and A/B feed failover." (Phase 5 + 10)
5. "Parse this binary protocol from a UDP socket." (Phase 6 — ITCH/OUCH/SBE)
6. "How do you detect and handle multicast packet loss?" (Phase 5 Day 37-38)
7. "What socket options do you set on a UDP multicast receiver in a low-latency system?" (Phase 7 Day 54)

**Coding**
8. Implement a binary message parser with length-prefix framing. (Phase 6 Day 47)
9. Build an A/B feed arbitrator with sequence gap detection. (Phase 5 Day 38)

### Jump Trading

**Low-Latency Systems**
1. "Trace how a market-data packet propagates from the network card through a kernel-bypass setup to trading code." (Phase 9 + 10)
2. "Explain memory ordering guarantees on x86 vs ARM." (OS repo Phase 5)
3. "What is BFD and why is it better than relying on BGP hold timers for failover?" (Supp S1)
4. "Walk through BGP path selection. How does LOCAL_PREF affect exchange link preference?" (Supp S2)
5. "Explain CME MDP3 message structure. How does A/B feed arbitration work?" (Supp S3)
6. "How do you handle a CME channel reset message?" (Supp S3)
7. "Design exchange connectivity with sub-second failover and no duplicate orders." (Phase 10 Day 77)

**Coding**
8. Implement a lock-free SPSC ring buffer. (OS repo Phase 5/8)
9. Parse CME MDP3 binary messages from raw bytes. (Supp S3)

### Jane Street

**Networking**
1. "Explain TCP congestion control end to end. Draw the cwnd graph." (Phase 4 Day 27-28)
2. "What is the Nagle/delayed-ACK interaction problem? How do you fix it?" (Phase 4 Day 29)
3. "Why is TIME_WAIT necessary? What problems does it cause at scale?" (Phase 4 Day 25)
4. "Explain how epoll works internally. Edge-triggered vs level-triggered?" (Phase 7 Day 53)

**Systems Design**
5. "Design a network monitoring system for a trading floor that doesn't add latency to the trading path." (Phase 9 Day 72)
6. "How would you debug a sudden increase in tail latency on a market data feed?" (Phase 9 Day 72)

### Citadel Securities

**Infrastructure**
1. "Explain DPDK architecture. How does a poll-mode driver work?" (Phase 9 Day 66)
2. "What is RDMA? Compare one-sided vs two-sided operations." (Phase 9 Day 68)
3. "How does PTP work? Why is clock synchronization critical for HFT?" (Phase 9 Day 69)
4. "Design a network architecture for a multi-strategy firm with 5 exchange connections." (Phase 10)
5. "What happens when your conntrack table fills up? How do you avoid it?" (Phase 8 Day 62)

**Coding**
6. Implement an epoll-based TCP server. (Phase 7 Day 53)
7. Build a latency histogram with p50/p99/p99.9 reporting. (Phase 9 Day 72)

### Tower Research Capital

**Networking**
1. "What are jumbo frames? When do you use them and what problems can they cause?" (Phase 2 Day 12)
2. "Explain cut-through vs store-and-forward switching." (Phase 2 Day 13)
3. "Build a zero-copy file transfer using sendfile." (Phase 7 Day 55)
4. "Compare TCP and UDP for order flow vs market data. Why the split?" (Phase 4 + 5)

### Two Sigma

**Systems**
1. "Explain the TCP state machine. What happens during simultaneous close?" (Phase 4 Day 25)
2. "How do you tune TCP for a high-throughput, low-latency connection?" (Phase 4 Day 31)
3. "What is the bandwidth-delay product and why does it matter?" (Phase 1 Day 4)
4. "Measure and reduce tail latency in a network service." (Phase 9 Day 72)

### Optiver / IMC Trading

**Networking Fundamentals**
1. "Subnetting: What's the broadcast address of 10.1.2.128/25?" (Phase 3 Day 16)
2. "Explain ARP. What happens when you ping an IP on a different subnet?" (Phase 3 Day 17)
3. "What is IGMP snooping and why does it matter for multicast?" (Phase 5 Day 35)
4. "Detect false sharing given a struct layout." (OS repo Phase 4)

### DRW

**Infrastructure**
1. "How do you set up a UDP multicast receiver? Walk through the socket calls." (Phase 7 Day 50 + Phase 5)
2. "What is IP fragmentation? Why is DF always set in HFT?" (Phase 3 Day 19)
3. "Explain the FIX protocol session layer: logon, heartbeats, sequence numbers." (Phase 6 Day 44)

### Graviton Research Capital

**Low-Latency Networking**
1. "Walk through the entire DPDK setup for receiving NSE multicast market data: huge page allocation, EAL init, port configuration, RSS, and the poll loop." (Phase 9 Day 66, 71)
2. "Compare DPDK, AF_XDP, and OpenOnload for multicast market data reception. What are the tradeoffs in performance, complexity, and maintenance?" (Phase 9 Day 66-67)
3. "Design the complete co-lo network architecture at NSE: rack layout, switch topology, NIC selection, multicast ingestion via kernel bypass, and TCP order entry path." (Phase 10 Day 73-78)
4. "NSE publishes market data on UDP multicast with A/B feeds. How do you set up a DPDK-based receiver and handle sequence gaps on both feeds?" (Phase 5 Day 34, 37-38)

**NIC & Kernel Tuning**
5. "You're setting up a Mellanox/Solarflare NIC for market data. List every ethtool setting, ring buffer size, interrupt affinity, and RSS configuration you'd apply." (Phase 9 Day 65, 70)
6. "How do you handle multicast group joins in DPDK without kernel IGMP? What's the alternative?" (Phase 9 Day 66, 71)

**Coding**
7. Implement a zero-copy binary market data parser for NSE feed messages with no heap allocations. (Phase 6 Day 45-46)
8. Write a raw socket program that receives UDP multicast, timestamps packets with SO_TIMESTAMPING, and parses a binary protocol without blocking. (Phase 7 Day 50, 54-55)

### Alphagrep

**Network Infrastructure**
1. "How do you configure RSS to ensure all packets from a specific multicast group land on the same CPU core? What happens if two feeds hash to the same queue?" (Phase 9 Day 65, 70)
2. "Design VLAN isolation between market data, order entry, and management traffic in a co-lo rack. What 802.1Q priority values do you assign?" (Phase 2 Day 10)
3. "Design A/B feed architecture and failover for connectivity to both NSE and BSE from the same co-lo facility." (Phase 10 Day 73, 75, 77)

**TCP & FIX Protocol**
4. "A trader complains the first few orders after a reconnect to the exchange are slow. Explain the TCP mechanism causing this and how you mitigate it." (Phase 4 Day 27)
5. "Explain the FIX protocol session layer. How do you handle sequence number gaps on reconnect?" (Phase 6 Day 44)
6. "How do you size SO_RCVBUF for a multicast feed from BSE during peak market hours?" (Phase 5 Day 39)

**Coding**
7. Implement a non-blocking TCP connection to an exchange with custom timeout using epoll. (Phase 7 Day 51, 53)

### Quantbox Research

**Systems Programming**
1. "Implement an event-driven server using epoll that handles both TCP order connections and UDP multicast market data on the same event loop." (Phase 7 Day 52-53)
2. "Explain AF_XDP architecture. How does UMEM work, what's the difference between copy and zero-copy mode?" (Phase 9 Day 67)
3. "Write code to parse a raw Ethernet frame, extract the VLAN tag, and determine the EtherType. Handle double-tagged (QinQ) frames." (Phase 2 Day 8)

**Protocol Design**
4. "Design a binary protocol for communication between a market data handler and a strategy engine. How do you handle versioning and backward compatibility?" (Phase 6 Day 47)
5. "Implement IP header parsing from raw bytes. Validate the checksum and handle IP options." (Phase 3 Day 15)

**Coding**
6. Implement a UDP multicast receiver that joins a group, handles sequence gaps, and maintains an order book from incremental updates. (Phase 5 Day 33-38)
7. Implement a non-blocking TCP client that connects to an exchange, sends an order, and handles partial sends/receives. (Phase 4 Day 23-31)

### Quadeye

**Low-Latency Networking**
1. "You observe p99 latency of 5μs but p99.9 spikes to 50μs on your market data receiver. Walk through every possible source of jitter and how to eliminate each one." (Phase 9 Day 64, 70, 72)
2. "Compare the multicast feed architecture of NSE vs CME. How does A/B feed arbitration differ?" (Phase 5 Day 38)
3. "What is SO_BUSY_POLL and how does it interact with epoll? When would you use busy polling on a market data socket?" (Phase 7 Day 53-54)
4. "How do you design rack layout to minimize cable length to the exchange cross-connect? What's the latency difference between a 1m and 5m cable at 10G?" (Phase 10 Day 74)

**Exchange Feeds**
5. "Compare the binary feed protocols used by NSE, BSE, and SGX. What are the common patterns and how do you build a normalized parser?" (Phase 6 Day 45-46)
6. "Explain the interaction between Nagle's algorithm and delayed ACKs. You see 40ms spikes on an order path — walk through your diagnosis." (Phase 4 Day 29)

**Coding**
7. Implement a feed arbitrator that handles A/B feeds with sequence gap detection and recovery for an Asian exchange. (Phase 5 Day 38)

### NK Securities

**Market Data & Latency Measurement**
1. "You're receiving market data from NSE on UDP multicast. How do you detect packet loss at the NIC level vs the application level? What counters do you check?" (Phase 5 Day 37, 39)
2. "How do you detect packet drops at each point in the path: NIC ring buffer, driver, kernel, application? List specific counters and tools." (Phase 9 Day 65, 72)
3. "How do you measure one-way latency between two co-located servers? What's the fundamental problem with using timestamps from both machines?" (Phase 1 Day 4)

**Binary Protocol Parsing**
4. "Parse a binary market data message from BSE: 2-byte message type, 4-byte sequence number, 8-byte timestamp, variable-length payload. Handle partial reads from UDP." (Phase 6 Day 45, 47)
5. "Design a market data system receiving feeds from NSE, BSE, and MCX. What are the latency constraints at each hop for arbitrage detection?" (Phase 10 Day 73-78)

**Infrastructure**
6. "Explain the difference between SO_TIMESTAMP, SO_TIMESTAMPNS, and hardware timestamps via SO_TIMESTAMPING. Implement a receiver that extracts kernel timestamps from cmsg." (Phase 7 Day 54-55)
7. "Design network segmentation for a co-lo rack with strict isolation between market data ingestion, strategy computation, and order submission." (Phase 8 Day 62-63)

### WorldQuant

**Distributed Systems Networking**
1. "Design the network architecture for a globally distributed research platform that collects market data from 20 exchanges and serves results via API to researchers in 5 offices." (Phase 10 Day 73-78)
2. "Design a market data pipeline that receives multicast feeds from 5 exchanges, normalizes them, and distributes to 50 downstream consumers. How do you monitor health at each stage?" (Phase 5 Day 33-39)
3. "Design a TCP connection management layer for persistent connections to 20 exchange gateways across multiple regions. Handle reconnection, health checking, and failover." (Phase 4 Day 25, 30, 31)

**API & Monitoring**
4. "Design a REST API for querying historical market data with sub-second response times. Handle pagination, rate limiting, and caching for 10 million records." (Phase 6 Day 41, 47)
5. "Design a network performance monitoring system that tracks per-packet latency, packet loss, and jitter across a distributed trading platform without adding latency." (Phase 9 Day 69, 72)
6. "Design a network monitoring dashboard for a distributed trading system. What latency metrics would you track at each layer?" (Phase 1 Day 4-7)

**Coding**
7. Design a connection pooling and health-check system for 50 backend services. Handle stale connections, reconnection storms, and load balancing. (Phase 7 Day 56)
8. Design routing topology for a distributed trading system spanning three data centers with redundant paths. Minimize convergence time. (Phase 3 Day 20-21)

### SIG (Susquehanna International Group)

**Networking**
1. "Explain the OSI model and trace how an OPRA options market data message flows from the exchange to your application. What processing happens at each layer?" (Phase 1 Day 1-2)
2. "OPRA distributes US options market data via UDP multicast across 48 channels. How do you handle joining all channels, load-balancing across cores, and processing with minimal latency?" (Phase 5 Day 34-35, 39)
3. "Explain the TCP/UDP tradeoff for options market data vs order entry. Under what circumstances would you choose TCP for a market data feed?" (Phase 4 Day 23-32)
4. "How would you design a binary protocol parser that handles both OPRA and ITCH message formats with a common interface?" (Phase 6 Day 45-46)
5. "How would you use kernel bypass to receive OPRA multicast feeds? What's different about bypass for a high-channel-count options feed vs a single equity feed?" (Phase 9 Day 66, 71)

**Architecture**
6. "Design the network architecture for receiving all 48 OPRA channels at a co-lo facility. How do you handle the aggregate bandwidth and processing requirements?" (Phase 10 Day 73-75)
7. "How would you isolate OPRA options market data traffic from equity feeds at Layer 2? What VLAN design and 802.1Q priority scheme would you use?" (Phase 2 Day 10)
8. "In a co-located environment receiving OPRA feeds, what network security threats exist even on a private network? How do you protect options market data without adding latency?" (Phase 8 Day 61, 63)

### DE Shaw

**Networking**
1. "Design a high-throughput multicast data pipeline that can ingest 50 million messages per second from multiple exchange feeds with guaranteed ordering. What are the bottlenecks?" (Phase 5 Day 33-39)
2. "Describe how TCP's congestion control interacts with high-throughput data pipelines. How would you tune TCP for a bulk transfer of historical market data between data centers?" (Phase 4 Day 27-28, 31)
3. "Design an IP addressing scheme that supports automatic failover of trading gateways using gratuitous ARP. What are the failure modes and edge cases?" (Phase 3 Day 17, 20)
4. "Compare the design tradeoffs of length-prefixed vs self-describing binary protocols for a high-throughput data pipeline. When does schema evolution matter?" (Phase 6 Day 46-47)
5. "How do you design encrypted inter-datacenter links that minimize latency overhead? Compare TLS, IPsec, and MACsec." (Phase 8 Day 58, 63)

**Architecture**
6. "Design a network architecture that can process 100 million market data messages per second with end-to-end latency under 10μs. Where are the bottlenecks?" (Phase 9 Day 64-72)
7. "Design a globally distributed trading infrastructure where research runs in one location and execution in another. How do you minimize the impact of geographic distance?" (Phase 10 Day 73-78)
8. "Design a connection management system that maintains persistent TCP connections to 10 exchanges with automatic failover and load-balanced reconnection." (Phase 7 Day 56)

### Point72

**Networking**
1. "What network metrics would you monitor to ensure reliable market data delivery in a cloud-to-colo hybrid architecture? How do you baseline 'normal' latency?" (Phase 1 Day 4-7)
2. "A monitoring system reports intermittent TCP retransmissions on an exchange connection. Walk through your complete diagnostic process from packet capture to root cause." (Phase 4 Day 30)
3. "How do you monitor multicast feed health across hundreds of channels in production? What metrics trigger automated alerts and what's your recovery strategy?" (Phase 5 Day 37-39)
4. "How do you design a market data normalization layer that ingests FIX, ITCH, and proprietary exchange protocols into a uniform internal format?" (Phase 6 Day 44-46)
5. "Build a real-time network monitoring system that captures per-packet latency using hardware timestamps without adding jitter to the trading path." (Phase 9 Day 69, 72)

**Architecture**
6. "Design a hybrid cloud-colo architecture where quantitative research runs in the cloud but execution happens in co-lo. What are the networking challenges at the boundary?" (Phase 10 Day 73-78)
7. "How do you implement health-check probes for exchange connections that detect issues within 100ms without adding overhead to the trading path?" (Phase 7 Day 56)
8. "Design a zero-trust network architecture for a trading firm with both cloud and co-lo components. How do you handle authentication at each network boundary?" (Phase 8 Day 63)

### Rubrik

**Networking**
1. "How does a distributed storage system decompose network latency to determine if slowness is in the network vs the storage layer? What tools and measurements do you use?" (Phase 1 Day 4)
2. "How does VLAN segmentation help isolate replication traffic from client-facing storage traffic in a distributed system? What happens if the isolation breaks?" (Phase 2 Day 10)
3. "How do you tune TCP for large-scale data replication across wide-area networks? What's the impact of bandwidth-delay product on throughput?" (Phase 4 Day 26, 31)
4. "Compare gRPC, Thrift, and custom binary protocols for inter-service RPC in a distributed storage system. What are the latency and throughput tradeoffs?" (Phase 6 Day 46-47)
5. "Implement a non-blocking RPC client that handles request pipelining, timeouts, and backpressure. How do you manage send/receive buffers?" (Phase 7 Day 49, 51, 53)

**Architecture**
6. "How do you implement encryption at rest and in transit for a distributed storage system without significantly impacting replication throughput?" (Phase 8 Day 57, 60)
7. "How does network partition handling differ between consensus-based (Raft/Paxos) and eventual-consistency storage systems? Design the partition detection and recovery mechanism." (Phase 10 Day 77)
8. "How does IP routing affect replication latency in a geo-distributed storage cluster? What routing optimizations can you apply without sacrificing fault tolerance?" (Phase 3 Day 20-21)

### Akuna Capital

**Low-Latency Networking**
1. "Compare the latency components for a market data packet arriving at CME vs OPRA. Where is time spent at each layer and which components can you control?" (Phase 1 Day 3-4)
2. "Compare OPRA and CME multicast feed architectures. How does your feed handler accommodate different message formats, sequence numbering, and recovery mechanisms?" (Phase 5 Day 34, 38)
3. "Parse a CME MDP3 market data message from raw bytes. How do you handle template-based SBE decoding and maintain an order book from incremental updates?" (Phase 6 Day 45-46)
4. "You're building the TCP order entry path to CME. List the exact sequence of setsockopt calls you'd make, in order, and explain why each matters for latency." (Phase 4 Day 29, 31)
5. "Compare Solarflare OpenOnload and Mellanox VMA for receiving CME options market data. What NIC features matter most for high-channel-count multicast feeds?" (Phase 9 Day 66, 70)

**Architecture**
6. "Design co-lo connectivity to CME and CBOE from a single Chicago facility. How do you handle A/B feeds, cross-exchange failover, and latency measurement for options market data?" (Phase 10 Day 73-75, 77)
7. "Write a socket program that joins CME multicast groups, sets all necessary socket options for low-latency reception, and processes market data with SO_BUSY_POLL." (Phase 7 Day 50, 54)
8. "Calculate the subnets needed for a CME co-lo setup with 50 servers across separate management, market data, and order entry networks." (Phase 3 Day 16)

### Five Rings Capital

**Deep Technical Fundamentals**
1. "A packet takes 100μs to traverse a network path. Decompose this into propagation, serialization, queuing, and processing delays. Which components are reducible and how?" (Phase 1 Day 4)
2. "Derive the minimum forwarding latency for a 64-byte frame through a cut-through switch at 10Gbps. What physical and architectural limits prevent further reduction?" (Phase 2 Day 8, 13)
3. "Draw the complete TCP state machine from memory. What happens if a FIN is lost during teardown? Walk through every timer involved in connection close." (Phase 4 Day 25, 30)
4. "You receive multicast data on two interfaces for redundancy. Design an algorithm that minimizes latency while guaranteeing no gaps, even if one feed runs consistently 2μs behind." (Phase 5 Day 37-38)
5. "Design a binary protocol from scratch for communicating between a strategy engine and an order gateway. Justify every field, byte-alignment decision, and endianness choice." (Phase 6 Day 47)

**Latency Analysis**
6. "A market data packet takes 5μs from NIC to application. Decompose this into NIC DMA, driver processing, kernel network stack, and application copy. How do you reduce each?" (Phase 9 Day 64-66)
7. "Design a latency measurement framework that pinpoints where microseconds are lost in a tick-to-trade path spanning NIC, feed handler, strategy, and order gateway." (Phase 10 Day 73-78)
8. "What is the exact sequence of system calls from socket creation to receiving the first UDP multicast packet? What can go wrong at each step?" (Phase 7 Day 48-50)

### Squarepoint Capital

**Network Infrastructure**
1. "Design the network architecture for a multi-strategy fund with research in the cloud, execution in co-lo at 3 exchanges, and a central risk system. How do you architect the network boundaries between these environments?" (Phase 10 Day 73-78)
2. "How do you tune TCP for replicating strategy signals and position data between a co-lo in NY and a cloud research environment in another region? What's the impact of bandwidth-delay product on window sizing?" (Phase 4 Day 26, 31)
3. "How do you secure the network boundary between cloud research infrastructure and co-lo execution? Compare VPN, direct connect with MACsec, and application-level TLS for different traffic classes." (Phase 8 Day 63)
4. "Design Layer 2 isolation between multiple trading strategies sharing the same co-lo infrastructure. What VLAN architecture prevents cross-strategy interference while maintaining shared market data access?" (Phase 2 Day 10)
5. "Design a multicast distribution architecture where different strategies need different subsets of market data from different exchanges. How do you manage multicast group assignments efficiently?" (Phase 5 Day 34-36)

**Protocol & API Design**
6. "Design an internal API protocol for distributing strategy signals from cloud research to co-lo execution engines. What format, framing, and versioning strategy do you use when latency requirements differ across the path?" (Phase 6 Day 47)
7. "Design a connection management system for a hybrid cloud-colo architecture where research processes in the cloud need low-overhead access to market data in co-lo. What socket options and connection strategies do you use?" (Phase 7 Day 56)

**Monitoring**
8. "Design a network monitoring and telemetry system that measures per-strategy, per-exchange latency across a multi-strategy infrastructure without adding overhead to the trading hot path." (Phase 9 Day 69, 72)

### Headlands Technologies

**Ultra-Low-Latency Networking**
1. "Compare FPGA-based networking (Xilinx Alveo, Intel PAC) with DPDK for market data ingestion and order entry. At what latency threshold does FPGA become necessary over software kernel bypass?" (Phase 9 Day 66)
2. "Walk through every NIC tuning parameter for a Solarflare/Xilinx NIC used for options market making: ring buffer size, interrupt coalescing, RSS configuration, and hardware timestamp settings. What is the measured impact of each?" (Phase 9 Day 65, 70)
3. "Design the complete co-lo network architecture for a US options market maker with presence at CME (Chicago) and NASDAQ/NYSE (NJ). How do you minimize tick-to-trade latency for options and equities simultaneously?" (Phase 10 Day 73-78)

**Protocol & Hardware**
4. "Design a binary protocol for an FPGA-based order gateway that communicates with a software strategy engine. What constraints does FPGA parsing impose on message format, alignment, and field ordering?" (Phase 6 Day 45-47)
5. "For an ultra-low-latency order entry path to an exchange, list every TCP socket option and sysctl parameter you'd set. How does TCP_NODELAY interact with your application's message batching strategy?" (Phase 4 Day 29, 31)
6. "What is the lowest achievable cut-through switch latency at 25G line rate? Compare switch ASICs for a latency-sensitive options market making path." (Phase 2 Day 13)

**Coding**
7. "How do you receive and process OPRA and direct equity exchange multicast feeds simultaneously in a Chicago co-lo? Design the NIC, core affinity, and buffer strategy for handling both." (Phase 5 Day 34, 39)
8. "What is the difference between SO_BUSY_POLL and busy-waiting in userspace on a raw socket? For an ultra-low-latency market data path, when would you choose each and what are the CPU tradeoffs?" (Phase 7 Day 54)

### Flow Traders

**European Exchange Connectivity**
1. "Design exchange connectivity for a European ETF market maker connected to Euronext, Eurex, LSE, Borsa Italiana, and SIX simultaneously. How do you architect redundancy and failover across 5 venues from an Amsterdam hub?" (Phase 10 Day 73, 77)
2. "Compare the multicast feed architectures of Euronext and Eurex. How does A/B feed arbitration differ between these European exchanges, and how does your feed handler accommodate both?" (Phase 5 Day 34, 38)
3. "Compare the FIX dialect variations across Euronext, Eurex, and LSE. What session-level and application-level differences must your FIX engine handle, and how do you design a gateway that supports all three?" (Phase 6 Day 44)

**TCP & Reliability**
4. "You maintain persistent TCP/FIX connections to 6 European exchanges. Design your keepalive and timeout strategy to detect stale connections within 100ms without generating false positives across venues with different response characteristics." (Phase 4 Day 30)
5. "Design a link aggregation and failover strategy for connections to Euronext, Eurex, and LSE. How do you ensure no single link failure disrupts trading on any venue?" (Phase 2 Day 14)
6. "Design ECMP routing for a market maker with direct connections to 6 European exchanges. How do you ensure deterministic path selection for latency-sensitive order flow while load-balancing market data?" (Phase 3 Day 20-21)

**Infrastructure**
7. "How do you synchronize clocks across co-lo facilities in Amsterdam, Frankfurt, and London using PTP? What accuracy can you achieve and what are the limiting factors?" (Phase 9 Day 69)
8. "How do you design certificate management and TLS rotation for FIX connections to 6 European exchanges, each with different TLS requirements and CAs, without causing connection drops?" (Phase 8 Day 59-60)

### AQR Capital Management

**Research Infrastructure Networking**
1. "Design the network architecture for a quantitative research platform that ingests market data from 30 global exchanges, stores it in a distributed data lake, and serves it to 500 researchers. What are the throughput bottlenecks?" (Phase 10 Day 73-78)
2. "How do you tune TCP for maximum throughput on a data pipeline transferring terabytes of market data daily between data centers? Compare Cubic vs BBR for this use case." (Phase 4 Day 27-28, 31)
3. "Design a REST/gRPC API for a market data query service serving quantitative researchers. How do you handle large result sets, streaming updates, and API versioning for backward compatibility?" (Phase 6 Day 41, 47)
4. "Design a network performance monitoring system for a high-throughput research infrastructure processing 100TB of market data daily. How do you detect degradation before it impacts research pipelines?" (Phase 9 Day 72)

**Security & Scale**
5. "Design a network security architecture for research infrastructure where hundreds of researchers need access to market data and computing resources. How do you balance security with usability at scale?" (Phase 8 Day 63)
6. "Design a high-throughput multicast distribution system for internal research data serving hundreds of consumers. How do you prevent slow consumers from impacting others?" (Phase 5 Day 34, 37, 39)
7. "Design a socket-level monitoring framework that tracks connection health, throughput, and error rates across thousands of connections without impacting application performance." (Phase 7 Day 56)

### QRT (Qube Research & Technologies)

**Systematic Trading Infrastructure**
1. "Design the network architecture for a systematic trading firm with execution in London, Paris, and Singapore. How do you architect cross-region connectivity for signal distribution while maintaining independent local execution?" (Phase 10 Day 73-78)
2. "Compare kernel bypass approaches for receiving multicast feeds from European exchanges. How does your telemetry pipeline capture per-packet latency metrics without interfering with the bypass data path?" (Phase 9 Day 66-67, 72)
3. "How do you build a normalized binary protocol parser that handles feed formats from Euronext, Eurex, SGX, and TSE with a common interface? What abstraction minimizes per-message overhead?" (Phase 6 Day 45-46)

**Exchange Connectivity**
4. "How does TCP tuning differ for exchange connections with varying RTT profiles — 50μs within a London co-lo vs 2ms to a Singapore exchange? What parameters must change and why?" (Phase 4 Day 26, 31)
5. "How do you build a unified multicast feed handler for European and Asian exchanges with different multicast protocols and message formats? What telemetry do you collect per-feed?" (Phase 5 Day 34, 37-38)
6. "Design IP addressing for exchange connectivity spanning European venues (Euronext, Eurex, LSE) and Asian venues (SGX, TSE). What routing strategies minimize cross-region latency?" (Phase 3 Day 16, 20-21)

**Security & Telemetry**
7. "How do you design a unified security policy for exchange connections spanning European and Asian jurisdictions with different regulatory requirements for data encryption and network isolation?" (Phase 8 Day 63)
8. "How do you measure and baseline network latency across geographically dispersed exchange venues in Europe and Asia? What telemetry do you collect at each layer of the stack?" (Phase 1 Day 4, 7)

### Common Across All Firms

These questions appear at nearly every HFT systems interview:

| Question | Relevant Phase |
|----------|---------------|
| "What does TCP_NODELAY do?" | Phase 4 Day 29 |
| "Why UDP multicast for market data?" | Phase 5 Day 33-34 |
| "What's kernel bypass and why?" | Phase 9 Day 66-67 |
| "Explain the 3-way handshake" | Phase 4 Day 24 |
| "What's a TLB miss?" | OS repo Phase 3 |
| "What's false sharing?" | OS repo Phase 4 |
| "What's the cost of a context switch?" | OS repo Phase 2 |
| "How does epoll work?" | Phase 7 Day 53 |
| "What's RDMA?" | Phase 9 Day 68 |
| "How do you detect packet loss?" | Phase 5 Day 37 + Phase 9 Day 72 |

---

## Pacing Guide

```
Months 1-3:    Phase 1 (Fundamentals) + Phase 2 (Ethernet)
Months 3-5:    Phase 3 (IP/Routing) + Phase 4 (TCP)
Months 5-7:    Phase 5 (UDP/Multicast) + Phase 6 (Application Protocols)
Months 7-9:    Phase 7 (Socket Programming) + Phase 8 (Security)
Months 9-12:   Phase 9 (Low-Latency) + Phase 10 (HFT Architecture)
Months 12-13:  Interview Prep + Supplementary Topics
Months 14-15:  Review, mock interviews, capstone polish
```

---

## Recommended Reading

| Phase | Resource |
|-------|----------|
| 1-3 | *Computer Networking: A Top-Down Approach* — Kurose & Ross |
| 4 | *TCP/IP Illustrated, Vol 1* — W. Richard Stevens (the TCP bible) |
| 5 | RFC 3208 (PGM), RFC 4601 (PIM-SM) |
| 6 | FIX Protocol specification (fixtrading.org) |
| 7 | *Unix Network Programming* — W. Richard Stevens |
| 8 | *Bulletproof TLS and PKI* — Ivan Ristić |
| 9 | *High Performance Browser Networking* — Ilya Grigorik (free) |
| All | Wireshark docs, `man` pages: socket(7), tcp(7), udp(7), ip(7) |

---

## Tips for Maximum Learning

1. **Capture packets** — Run Wireshark/tcpdump alongside every demo.
2. **Read RFCs** — TCP (793), UDP (768), IP (791), ARP (826) are surprisingly readable.
3. **Build from scratch** — Implement protocols yourself before using libraries.
4. **Think in microseconds** — Wire: 5μs/km, switch: 1-5μs, kernel: 2-10μs, app: varies.
5. **Use netcat and curl** — `nc`, `curl -v` are quick debugging tools.
6. **Draw diagrams** — Every protocol interaction should become a sequence diagram in your notes.
7. **Connect to OS repo** — Epoll, kernel bypass, and system tuning are covered more deeply there.
8. **Practice subnetting** — Should be instant: "What's the broadcast of 10.1.2.128/25?"
9. **Know your tools** — ss, netstat, ethtool, ip, tc — use them on every demo.
10. **Explain protocols out loud** — "Explain TCP handshake in 15 seconds" is interview format.
