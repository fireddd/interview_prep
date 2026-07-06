"""
Day 79: Comprehensive Interview Preparation
=============================================

Topics Covered:
    1. Rapid-fire Q&A across all networking phases
    2. Deep dive questions with model answers
    3. Packet analysis scenarios
    4. System design prompts with model answers
    5. Troubleshooting scenarios with step-by-step diagnosis

This file consolidates knowledge from all phases of the networking curriculum
into interview-ready format, targeting HFT and trading infrastructure roles.

=============================================================================
SECTION 1: RAPID-FIRE Q&A (20 Questions)
=============================================================================

Q1:  Name the 7 layers of the OSI model from bottom to top.
A1:  Physical, Data Link, Network, Transport, Session, Presentation,
     Application.

Q2:  What is the difference between a hub, a switch, and a router?
A2:  A hub broadcasts frames to all ports (Layer 1). A switch forwards
     frames based on MAC addresses (Layer 2). A router forwards packets
     based on IP addresses (Layer 3).

Q3:  What is an Ethernet frame's minimum and maximum size?
A3:  Minimum 64 bytes (to ensure collision detection in CSMA/CD).
     Maximum 1518 bytes standard (1522 with VLAN tag). Jumbo frames
     extend to 9000+ bytes.

Q4:  What is the difference between ARP and RARP?
A4:  ARP resolves IP addresses to MAC addresses. RARP (Reverse ARP)
     resolves MAC addresses to IP addresses (largely replaced by DHCP).

Q5:  How does IP routing decide where to forward a packet?
A5:  The router performs a longest prefix match on the destination IP
     against its routing table. The most specific matching route (longest
     subnet mask) determines the next hop.

Q6:  What is the purpose of TTL in the IP header?
A6:  TTL (Time To Live) prevents packets from looping indefinitely.
     Each router decrements TTL by 1; when it reaches 0, the packet is
     discarded and an ICMP Time Exceeded message is sent back.

Q7:  Explain the TCP three-way handshake.
A7:  Client sends SYN (seq=x). Server replies SYN-ACK (seq=y, ack=x+1).
     Client sends ACK (ack=y+1). Connection is now ESTABLISHED.

Q8:  What is TCP window scaling and why does it matter?
A8:  The standard TCP window field is 16 bits (max 65535 bytes). Window
     scaling (RFC 7323) uses a shift count negotiated in the SYN to allow
     windows up to ~1 GB, essential for high-bandwidth-delay-product paths.

Q9:  How does TCP handle congestion?
A9:  TCP uses congestion control algorithms (slow start, congestion
     avoidance, fast retransmit, fast recovery). The congestion window
     (cwnd) limits how much data can be in flight beyond what the
     receiver window allows.

Q10: What is the difference between TCP and UDP?
A10: TCP is connection-oriented, reliable, ordered, with flow and
     congestion control. UDP is connectionless, unreliable, unordered,
     with no built-in flow control -- but lower latency and overhead.

Q11: What is IGMP and how does multicast group membership work?
A11: IGMP (Internet Group Management Protocol) lets hosts join/leave
     multicast groups. Hosts send IGMP Membership Reports to join;
     routers send periodic Queries; hosts that do not respond are pruned.

Q12: What is the difference between DNS iterative and recursive queries?
A12: In recursive, the DNS server fully resolves the query on behalf of
     the client. In iterative, the server returns the best referral it
     has and the client must follow up itself.

Q13: What happens during a TLS 1.3 handshake?
A13: Client sends ClientHello with supported cipher suites and key share.
     Server replies with ServerHello, key share, encrypted extensions,
     certificate, and Finished. Client sends Finished. Total: 1-RTT
     (0-RTT possible with PSK resumption).

Q14: What is a socket and what identifies a connection?
A14: A socket is an OS abstraction for network communication. A TCP
     connection is identified by a 5-tuple: (protocol, src_ip, src_port,
     dst_ip, dst_port).

Q15: What is the difference between select, poll, and epoll?
A15: select/poll scan all file descriptors each call -- O(n). epoll
     (Linux) uses an event-driven model with a kernel data structure
     that delivers only ready fds -- O(1) for notification.

Q16: What is the FIX protocol and why is it used in trading?
A16: FIX (Financial Information eXchange) is a session and application
     layer protocol for electronic trading. It standardizes order entry,
     execution reports, and market data across counterparties.

Q17: What is kernel bypass and name two frameworks that implement it.
A17: Kernel bypass lets applications send/receive packets without
     traversing the OS networking stack, eliminating context switches
     and copies. Examples: DPDK (Intel), Solarflare OpenOnload, ef_vi.

Q18: What is NUMA and why does it matter for low-latency networking?
A18: NUMA (Non-Uniform Memory Access) means memory access time depends
     on which CPU socket the memory is attached to. Pinning NIC IRQs
     and application threads to the same NUMA node as the NIC avoids
     costly cross-socket memory accesses.

Q19: What is the purpose of PTP (IEEE 1588) in trading networks?
A19: PTP synchronizes clocks across a network to sub-microsecond
     accuracy. Trading systems use it for accurate timestamping of
     market data and orders, essential for latency measurement and
     regulatory compliance.

Q20: What is a hot-cold split in HFT architecture?
A20: The hot path handles latency-critical operations (market data
     ingestion, signal generation, order submission) with minimal
     branching and pre-allocated memory. The cold path handles
     non-critical operations (logging, risk reports, position
     reconciliation) asynchronously.


=============================================================================
SECTION 2: DEEP DIVE QUESTIONS WITH MODEL ANSWERS
=============================================================================

DEEP DIVE 1: "Walk me through what happens when a market data packet
arrives at the NIC."

    The journey begins at the physical layer. The NIC receives an
    electrical or optical signal and converts it to a digital bitstream.
    The NIC's PHY layer recovers the clock and decodes the signal into
    an Ethernet frame.

    The NIC verifies the frame check sequence (FCS / CRC-32) to detect
    corruption. If the frame is valid, the NIC checks the destination MAC
    address against its filter table -- for multicast market data, the NIC
    must have joined the relevant multicast group so the frame is not
    discarded.

    The NIC then DMAs (Direct Memory Access) the frame into a pre-allocated
    ring buffer in host memory. The ring buffer is a circular queue of
    descriptors, each pointing to a memory region. The NIC writes the frame
    data, updates the descriptor with metadata (length, RSS hash, timestamp),
    and advances the write pointer.

    On a standard kernel path, the NIC raises a hardware interrupt. The
    interrupt handler acknowledges the interrupt and schedules a softirq
    (NAPI poll). The NAPI poll loop processes frames from the ring buffer:
    it allocates an sk_buff, parses the Ethernet header, strips the VLAN
    tag if present, and passes the frame up to the IP layer. IP validates
    the header, checks routing, and passes the payload to UDP (for typical
    multicast market data). UDP demultiplexes by port and delivers the
    datagram to the socket receive buffer. The application calls recv() or
    recvmmsg() to read the data.

    In a kernel-bypass setup (e.g., Solarflare ef_vi or DPDK), the
    application polls the ring buffer directly from userspace. There is no
    interrupt, no sk_buff allocation, no kernel involvement after initial
    setup. The application reads the DMA descriptor, parses the raw
    Ethernet/IP/UDP headers, and extracts the market data payload. This
    eliminates context switches and copies, reducing NIC-to-application
    latency from ~10us (kernel) to ~1us or less.

    For HFT, hardware timestamps from the NIC are critical. The NIC stamps
    the packet at the PHY or MAC layer, providing nanosecond-precision
    arrival times independent of software processing delays. These
    timestamps feed latency monitoring dashboards.


DEEP DIVE 2: "How would you debug a latency spike in a trading system?"

    First, I would determine whether the spike is systematic or sporadic.
    Systematic spikes (affecting all messages) suggest a different root
    cause than sporadic ones (affecting occasional messages).

    Step 1 -- Establish the baseline. Review historical latency percentiles
    (p50, p99, p99.9). Compare the spike period to the baseline. Determine
    if the spike correlates with market events (e.g., high message rate
    during market open) or infrastructure events (deployments, config
    changes).

    Step 2 -- Isolate the segment. Instrument the path with hardware
    timestamps at each hop: NIC receive timestamp, application parse
    timestamp, strategy decision timestamp, order serialization timestamp,
    NIC transmit timestamp. Identify which segment shows the increase.

    Step 3 -- Check the network layer. Look for retransmissions (TCP
    retransmit counters), packet drops (NIC ring buffer overruns via
    ethtool -S), switch queue depths, and link utilization. Microbursts
    can cause transient congestion invisible to average utilization metrics.

    Step 4 -- Check the host. Look for CPU contention: was the trading
    thread preempted? Check /proc/schedstat or perf sched for context
    switches. Check for NUMA cross-node access (numastat). Check for
    unexpected interrupts on the isolated core (cat /proc/interrupts).
    Check if transparent huge pages defragmentation triggered a stall.

    Step 5 -- Check memory and cache. L3 cache misses can add hundreds of
    nanoseconds. Use perf stat to check cache miss rates. Check if a
    garbage collection (in managed languages) or memory allocation on the
    hot path caused the spike.

    Step 6 -- Check the application. Review logs for unusual codepaths
    (risk limit checks, position rebuilds, symbol table rehashing). Check
    if lock contention between threads caused the delay.

    Step 7 -- Reproduce and fix. Once the segment is identified, create
    a test that exercises that codepath under similar conditions. Verify
    the fix reduces tail latency. Deploy with A/B comparison if possible.


DEEP DIVE 3: "Explain TCP vs UDP for market data -- when would you use
each?"

    Market data distribution overwhelmingly uses UDP multicast. The reasons
    are fundamental:

    TCP is point-to-point and connection-oriented. To distribute data to
    N consumers, the source must maintain N separate TCP connections, each
    with its own send buffer, congestion window, and retransmission state.
    If one slow consumer causes TCP backpressure, it does not affect others,
    but the source must still manage all connections. At exchange scale
    (thousands of subscribers), this is impractical.

    UDP multicast allows one-to-many delivery. The source sends each
    packet once; the network replicates it to all subscribers via IGMP
    group membership and multicast routing. This is vastly more efficient
    for the source.

    However, UDP provides no reliability. Packet loss is handled at the
    application layer. Exchanges typically run two redundant feeds (A and
    B) and provide a TCP-based retransmission/snapshot service for gap
    recovery. The client arbitrates between feeds, detects gaps via
    sequence numbers, and requests retransmissions when needed.

    When TCP is appropriate for market data:
    - Retransmission/recovery channels where reliability matters more
      than latency.
    - Private feeds between co-located systems where the number of
      consumers is small and loss is unacceptable.
    - FIX sessions for order entry and execution reports (these are
      inherently point-to-point and require guaranteed delivery).

    When UDP is preferred:
    - Primary market data distribution from exchanges.
    - Internal redistribution of normalized market data.
    - Any scenario where multicast efficiency outweighs the complexity
      of application-layer reliability.

    In HFT specifically, some firms use UDP unicast with kernel bypass
    even for small consumer counts, because UDP avoids TCP's overhead
    (connection state, Nagle algorithm, delayed ACKs, congestion control)
    and provides more deterministic latency.


DEEP DIVE 4: "Design a feed handler that can process 10 million messages
per second."

    Architecture overview:

    The feed handler must ingest raw multicast UDP packets, parse the
    exchange protocol, normalize the data into an internal format, and
    publish to downstream consumers -- all at 10M msg/s (~100ns budget
    per message).

    NIC and reception:
    - Use a NIC with kernel bypass support (Solarflare, Mellanox).
    - Configure RSS (Receive Side Scaling) to distribute multicast groups
      across multiple RX queues if needed, but ideally pin each feed to
      a dedicated core.
    - Use huge pages (2MB or 1GB) to eliminate TLB misses.

    Core architecture:
    - Single-threaded per feed line. No locks on the hot path.
    - Poll-based reception: busy-poll the NIC ring buffer, never block.
    - Pre-allocate all memory at startup. Zero allocations on the hot path.
    - Use a lock-free SPSC (single-producer, single-consumer) ring buffer
      to pass normalized messages to downstream consumers.

    Parsing:
    - The exchange wire protocol (e.g., ITCH, OUCH, PITCH) is binary with
      fixed-size messages. Parse by reading a message type byte and indexing
      into a function pointer table -- no branching, no string parsing.
    - Use struct unpacking or direct memory casting for field extraction.
    - Validate sequence numbers inline; flag gaps immediately.

    Normalization and publishing:
    - Convert exchange-specific fields to a canonical internal format.
    - Write the normalized message to a shared memory ring buffer or
      publish via IPC (e.g., Aeron, custom shared-memory transport).
    - Include the NIC hardware timestamp in the published message.

    Redundancy:
    - Run two handler instances (one per feed line A/B).
    - An arbitrator downstream merges the two feeds, selecting the first
      arrival of each sequence number and detecting gaps.

    Monitoring:
    - Emit per-message latency histograms (NIC timestamp to publish time).
    - Track gap counts, retransmission requests, and throughput.
    - All monitoring writes go to a separate core via a lock-free queue.

    Scaling to 10M msg/s:
    - At 100 bytes/msg average, this is 1 GB/s of raw data -- within
      10GbE capacity.
    - Single-core processing at 100ns/msg is feasible with kernel bypass
      and cache-friendly data structures.
    - If a single core cannot keep up, partition feeds across cores by
      multicast group.


DEEP DIVE 5: "How does kernel bypass work and why is it important for
HFT?"

    Kernel bypass eliminates the operating system from the packet
    processing path. In the standard Linux kernel networking stack, a
    received packet traverses multiple layers: hardware interrupt, NAPI
    softirq, sk_buff allocation, protocol processing (IP, TCP/UDP),
    socket buffer copy, and finally a system call (recv) to deliver data
    to userspace. Each step adds latency and jitter.

    With kernel bypass, the NIC's receive ring buffer is mapped directly
    into the application's virtual address space. The application polls
    the ring buffer in a busy loop, reading DMA descriptors as the NIC
    fills them. There is no interrupt, no context switch, no kernel
    data structure allocation, and no data copy beyond the initial DMA.

    Key mechanisms:
    - DPDK (Data Plane Development Kit): Takes full control of the NIC
      via UIO or VFIO driver, removing it from the kernel entirely. The
      application manages the NIC directly. Very fast but the NIC is
      unavailable to the OS.
    - Solarflare OpenOnload / ef_vi: Uses a split-driver model. The
      kernel retains control for configuration, but the data path is
      handled entirely in userspace. The NIC appears as a normal interface
      to the OS while providing kernel bypass to the application.
    - io_uring: A newer Linux mechanism that reduces (but does not fully
      eliminate) kernel involvement via submission and completion ring
      buffers shared between user and kernel space.

    Why it matters for HFT:
    - Latency reduction: Kernel bypass reduces NIC-to-application latency
      from ~5-15 microseconds to ~0.5-1 microsecond.
    - Jitter reduction: By eliminating interrupts and scheduler
      involvement, the variance in processing time drops dramatically.
      Tail latency (p99.9) improves even more than median latency.
    - Determinism: Busy-polling gives the application complete control
      over when it processes data, avoiding the non-determinism of
      interrupt coalescing and scheduler decisions.

    The tradeoff is complexity. The application must manage low-level
    NIC details, handle ARP/IGMP in userspace (or coordinate with the
    kernel), and dedicate CPU cores to busy-polling (those cores show
    100% utilization even when idle). For HFT, where microseconds
    translate to millions in P&L, this tradeoff is overwhelmingly
    worthwhile.


=============================================================================
SECTION 3: PACKET ANALYSIS SCENARIOS
=============================================================================

SCENARIO 1: TCP Retransmission Pattern
---------------------------------------
Capture summary (timestamps relative to connection start):

    0.000s  [Client -> Server]  SYN  seq=1000
    0.001s  [Server -> Client]  SYN-ACK  seq=5000 ack=1001
    0.002s  [Client -> Server]  ACK  ack=5001
    0.003s  [Client -> Server]  PSH,ACK  seq=1001 len=200
    0.004s  [Client -> Server]  PSH,ACK  seq=1201 len=200
    0.005s  [Client -> Server]  PSH,ACK  seq=1401 len=200
    0.205s  [Client -> Server]  PSH,ACK  seq=1001 len=200  [TCP Retransmission]
    0.206s  [Server -> Client]  ACK  ack=1601

Analysis:
    The server never acknowledged seq=1001. After ~200ms (the default RTO),
    the client retransmitted. The server then ACKed up to 1601, indicating
    it received all three segments but the ACK for the first was lost --
    OR the server was slow to process and the original was truly lost.
    The 200ms gap is the key diagnostic indicator: it matches the default
    TCP retransmission timeout, confirming a retransmission event rather
    than a delayed ACK.

    In an HFT context, 200ms of retransmission delay is catastrophic.
    This pattern on an order channel means stale orders or missed fills.


SCENARIO 2: Multicast Join Failure
------------------------------------
Observed symptoms:
    - Application subscribes to multicast group 239.1.1.1:30001
    - No data received
    - Other applications on the same host receive data on 239.1.1.2

Packet capture shows:
    0.000s  [Host -> Router]  IGMPv2 Membership Report, Group 239.1.1.1
    0.100s  [Router -> Host]  ICMP Destination Unreachable (no route)
    -- No subsequent multicast traffic for 239.1.1.1 --

Analysis:
    The IGMP join was sent, but the upstream router returned an ICMP
    unreachable, indicating the router does not have a multicast route
    for 239.1.1.1. Possible causes:
    1. The multicast routing table (e.g., PIM-SM) does not include this
       group -- check with "show ip mroute" on the router.
    2. The group address is in a range not permitted by the router's
       IGMP access list.
    3. The source is on a different VLAN/subnet and the router has no
       RP (Rendezvous Point) configured for this group range.
    4. The fact that 239.1.1.2 works rules out a general multicast
       misconfiguration -- the issue is specific to this group address.


SCENARIO 3: MTU Mismatch / Fragmentation
------------------------------------------
Packet capture on server receiving market data:

    0.000s  [Source -> Server]  IP  id=0x1a2b  frag_offset=0  MF=1
            len=1500  proto=UDP
    0.000s  [Source -> Server]  IP  id=0x1a2b  frag_offset=1480  MF=0
            len=548  proto=UDP
    -- Occasional gaps: second fragment missing --
    0.050s  [Source -> Server]  IP  id=0x1a3c  frag_offset=0  MF=1
            len=1500  proto=UDP
    -- Fragment timeout: no second fragment received within 30s --

Analysis:
    The market data messages exceed the path MTU, causing IP
    fragmentation. The MF (More Fragments) flag is set on the first
    fragment. The second fragment sometimes arrives, sometimes does not.
    When the second fragment is lost, the entire datagram is discarded
    after reassembly timeout (typically 30s on Linux, configurable via
    /proc/sys/net/ipv4/ipfrag_time).

    This is problematic because:
    1. Fragmentation doubles the loss probability (lose either fragment,
       lose the message).
    2. Reassembly consumes kernel resources and adds latency.
    3. Some switches/firewalls drop or deprioritize fragments.

    Fix: Ensure the source uses messages that fit within the path MTU
    (typically 1472 bytes for UDP payload on a 1500-byte MTU path), or
    enable jumbo frames (MTU 9000) end-to-end across all switches and
    routers in the path.


SCENARIO 4: TLS Handshake Failure
-----------------------------------
Client attempting to connect to exchange FIX gateway over TLS:

    0.000s  [Client -> Server]  TLS ClientHello
            Version: TLS 1.2
            Cipher Suites: TLS_RSA_WITH_AES_128_CBC_SHA256,
                           TLS_RSA_WITH_3DES_EDE_CBC_SHA
    0.001s  [Server -> Client]  TLS Alert: handshake_failure (40)

Analysis:
    The server rejected the handshake. The client offered only RSA key
    exchange cipher suites, and no ECDHE or DHE suites. If the server
    requires forward secrecy (PFS), it will reject all RSA key exchange
    suites. Additionally, 3DES is considered weak and many servers
    disable it entirely.

    The client also did not offer TLS 1.3, which may be required by the
    exchange.

    Fix: Update the client's TLS configuration to include modern cipher
    suites (e.g., TLS_ECDHE_RSA_WITH_AES_256_GCM_SHA384) and enable
    TLS 1.3 support. Verify the client's certificate chain is valid if
    mutual TLS (mTLS) is required.


SCENARIO 5: ARP Storm
-----------------------
Network monitoring shows:

    0.000s  [00:11:22:33:44:55 -> ff:ff:ff:ff:ff:ff]  ARP  Who has 10.0.1.1?
    0.001s  [00:11:22:33:44:55 -> ff:ff:ff:ff:ff:ff]  ARP  Who has 10.0.1.1?
    0.002s  [00:11:22:33:44:55 -> ff:ff:ff:ff:ff:ff]  ARP  Who has 10.0.1.1?
    ... (thousands of ARP requests per second for 10.0.1.1) ...
    No ARP reply observed.

Analysis:
    Host 00:11:22:33:44:55 is continuously ARPing for 10.0.1.1, which
    is not responding. Every ARP request is broadcast, consuming bandwidth
    on all ports of the L2 domain. Causes include:
    1. 10.0.1.1 is the configured default gateway but is down or
       misconfigured, so every outgoing packet triggers a new ARP request.
    2. Incomplete ARP cache entries are not being rate-limited by the host.
    3. An application is rapidly sending to 10.0.1.1, each send triggering
       a new ARP attempt before the previous one times out.

    Impact on HFT: ARP broadcasts consume switch bandwidth and CPU on
    every host in the VLAN. On a low-latency network, this can cause
    packet processing delays for all participants.

    Fix: Identify why 10.0.1.1 is unreachable (interface down? wrong
    VLAN?). Configure static ARP entries for critical infrastructure.
    Implement ARP rate limiting on the host. Reduce the broadcast domain
    size by segmenting VLANs.


=============================================================================
SECTION 4: SYSTEM DESIGN PROMPTS WITH MODEL ANSWERS
=============================================================================

DESIGN 1: "Design a market data distribution system"

    Requirements:
    - Ingest raw feeds from 5 exchanges (each sending 1-2M msg/s)
    - Normalize to internal format
    - Distribute to 50 internal consumers with <10us added latency
    - Handle feed failures and gaps transparently

    Architecture:

    Layer 1 -- Feed Handlers (one per exchange feed):
    - Kernel bypass NIC (Solarflare) on dedicated NUMA node
    - Single-threaded, pinned to isolated CPU core
    - Parse exchange-native binary protocol (ITCH, OUCH, etc.)
    - Normalize to internal Book Update / Trade message format
    - Detect sequence gaps; request retransmission from exchange
    - Publish normalized messages to shared memory ring buffer

    Layer 2 -- Feed Arbitrator:
    - Consumes from A and B feed handler instances
    - Selects first arrival of each sequence number
    - Detects and fills gaps using TCP recovery channel
    - Publishes arbitrated stream to distribution layer

    Layer 3 -- Distribution (Multicast or Shared Memory):
    - Option A: UDP multicast on a dedicated VLAN with IGMP snooping.
      Consumers join relevant groups per instrument/exchange.
    - Option B: Shared memory with SPSC ring buffers per consumer.
      Lower latency but limited to same-host consumers.
    - Hybrid: shared memory for co-located consumers, multicast for
      remote consumers.

    Layer 4 -- Consumer API:
    - Provides a callback-driven API: on_trade(), on_quote_update()
    - Handles book building, conflation (for slow consumers), and
      snapshot generation for late joiners.

    Resilience:
    - Dual-homed NICs on separate switches for each feed handler.
    - Feed handler failover: standby instance on separate host, with
      shared-memory state handoff or snapshot recovery.
    - Monitoring: per-hop latency histograms, gap counters, throughput
      dashboards.


DESIGN 2: "Design a low-latency order execution path"

    Requirements:
    - Tick-to-trade target: <5 microseconds
    - Support FIX and native binary exchange protocols
    - Pre-trade risk checks must not add more than 500ns

    Architecture:

    Market Data Ingress:
    - Kernel bypass NIC, busy-poll reception
    - Zero-copy parsing of normalized market data from the distribution
      system (Design 1 above)
    - Hardware timestamp captured at NIC for latency measurement

    Strategy Engine:
    - Single-threaded, core-isolated, same NUMA node as NIC
    - Pre-computed decision tables loaded at startup
    - Branch-free hot path: table lookups, no conditionals on critical
      path
    - Output: order instruction (side, price, quantity, venue)

    Risk Check (inline, ~200-500ns):
    - Position limits: compare against pre-loaded limit in a flat array
      indexed by instrument ID
    - Order rate: sliding window counter, no syscalls
    - Fat finger: price vs. reference price sanity check
    - All checks use pre-allocated data structures, no memory allocation

    Order Encoding:
    - Serialize to exchange-native binary format (not FIX on the critical
      path -- FIX is too verbose)
    - Use a pre-allocated send buffer
    - For FIX-only venues, pre-build the FIX message template at startup
      and fill in only the variable fields

    Transmission:
    - Kernel bypass transmit: write to NIC TX ring buffer
    - NIC hardware transmit timestamp for round-trip measurement
    - No TCP for the hot path -- use raw UDP or exchange-specific protocol

    Recovery / Cold Path:
    - Session management (logon, heartbeats) on a separate thread
    - Order acknowledgment processing on a separate thread
    - FIX session layer (if required) handled off the critical path

    Monitoring:
    - Hardware timestamp at ingress and egress gives wire-to-wire latency
    - Per-order latency logged to a lock-free queue, consumed by a
      monitoring thread on a non-isolated core


DESIGN 3: "Design network monitoring for a trading floor"

    Requirements:
    - Monitor 200 servers, 50 switches, 10 routers
    - Detect network anomalies within 1 second
    - Capture packet-level diagnostics on demand
    - Dashboard for operations team

    Architecture:

    Layer 1 -- Data Collection:
    - SNMP polling (every 10s) for interface counters: utilization,
      errors, discards, queue depths
    - sFlow/NetFlow from switches for traffic flow analysis
    - NIC statistics via ethtool -S (ring buffer overruns, CRC errors)
    - PTP clock offset monitoring via ptp4l / phc2sys logs
    - Latency probes: synthetic UDP packets with hardware timestamps
      between key endpoints, measuring one-way delay continuously

    Layer 2 -- Event Detection:
    - Stream processing engine (e.g., custom C++ on dedicated cores)
    - Rules engine for threshold alerts:
      * Link utilization > 70% for > 5s
      * Packet drop rate > 0.001%
      * PTP offset > 1 microsecond
      * Latency probe exceeds baseline by 2x
      * ARP/broadcast storm detection (>1000 broadcasts/s)
    - Anomaly detection: compare current metrics to historical baselines
      (sliding window z-score)

    Layer 3 -- Packet Capture:
    - Dedicated capture appliances (e.g., Napatech, Endace) on mirror
      ports for each critical network segment
    - Always-on circular buffer capture (last N minutes)
    - Triggered full capture on anomaly detection
    - Hardware-timestamped captures for correlating with application
      latency events

    Layer 4 -- Dashboard and Alerting:
    - Real-time topology map showing link status and utilization
    - Per-server NIC statistics and latency histograms
    - Alert routing: critical alerts to PagerDuty/SMS, warnings to
      Slack/email
    - Historical analysis: store time-series data for capacity planning
      and post-incident analysis

    Key metrics displayed:
    - Network topology health (green/yellow/red per link)
    - Top-of-rack switch utilization heat map
    - Market data feed latency by exchange (p50, p99, p99.9)
    - Tick-to-trade latency distribution
    - PTP synchronization status across all servers


=============================================================================
SECTION 5: TROUBLESHOOTING SCENARIOS
=============================================================================

TROUBLESHOOTING 1: "Sudden increase in order latency"

    Symptoms:
    - Tick-to-trade latency increased from 4us to 40us
    - Started at 09:30 (market open)
    - Affects all instruments on one exchange feed
    - Other exchanges unaffected

    Step-by-step diagnosis:

    1. Check NIC statistics (ethtool -S eth0):
       - Look for rx_ring_full / rx_missed: if the ring buffer overflowed,
         packets were dropped and retransmissions or application recovery
         added latency.
       - Result: rx_missed = 0. Ring buffer is not overflowing.

    2. Check CPU utilization on the feed handler core:
       - Use perf top or /proc/schedstat to see if the core is overloaded.
       - Result: CPU utilization jumped from 40% to 95% at 09:30.
       - The message rate from this exchange doubled at market open.

    3. Check for context switches on the isolated core:
       - cat /proc/<pid>/status | grep voluntary_ctxt_switches
       - Result: Zero involuntary switches. Core isolation is intact.

    4. Check message processing time:
       - Application-level histograms show parse time increased from
         50ns to 200ns for certain message types.
       - The exchange started sending a new order type at open that
         triggers a slower codepath with a hash table lookup.

    5. Resolution:
       - Replace the hash table lookup with a flat array indexed by
         order type (pre-allocate for all possible values).
       - Split the feed across two cores using RSS or application-level
         partitioning by instrument group.
       - Result: Latency returns to 5us at 95th percentile even at
         peak load.


TROUBLESHOOTING 2: "Missing market data updates"

    Symptoms:
    - Trading strategy reports stale quotes for 50 instruments
    - Other instruments update normally
    - All affected instruments are on the same multicast group
    - Issue started after a switch maintenance window

    Step-by-step diagnosis:

    1. Verify multicast group membership:
       - netstat -gn (or ip maddr show) on the receiving host
       - Result: Group 239.1.5.10 is listed. Host believes it is joined.

    2. Check IGMP snooping on the switch:
       - show ip igmp snooping groups (on the switch)
       - Result: The port connected to this host is NOT in the forwarding
         list for 239.1.5.10. The switch lost the IGMP state during
         maintenance.

    3. Verify with packet capture:
       - Capture on the switch uplink: multicast traffic for 239.1.5.10
         IS present on the uplink.
       - Capture on the host-facing port: NO traffic for 239.1.5.10.
       - Confirms the switch is filtering the multicast at the port level.

    4. Force IGMP rejoin:
       - Have the application leave and rejoin the group, or trigger
         an IGMP query from the router.
       - Alternatively, disable and re-enable IGMP snooping on the switch
         port.

    5. Resolution:
       - After the rejoin, traffic resumes immediately.
       - Permanent fix: configure static IGMP snooping entries for
         critical market data groups so they survive switch maintenance.
       - Add monitoring for IGMP membership state on all switches.


TROUBLESHOOTING 3: "Intermittent connection drops to exchange"

    Symptoms:
    - FIX session to exchange disconnects 2-3 times per day
    - Heartbeat timeout (30s) triggers the disconnect
    - Reconnection succeeds immediately after
    - No packet loss on other connections through the same path

    Step-by-step diagnosis:

    1. Check FIX heartbeat exchange:
       - Review FIX logs: heartbeats sent on time, but the exchange
         reports not receiving them within the 30s window.
       - Our heartbeat send timestamps show they were transmitted.

    2. Capture packets at both ends:
       - On our side: TCP segment containing FIX Heartbeat(0) is in the
         capture, timestamp matches expectations.
       - On the exchange side (request capture from exchange ops): the
         packet arrives, but 35-45 seconds late.

    3. Check for TCP retransmissions:
       - Capture shows the Heartbeat packet was transmitted, but the
         ACK was delayed. TCP shows a retransmission 200ms later,
         then 400ms, 800ms... exponential backoff.
       - The original packet was lost in transit.

    4. Identify the point of loss:
       - Run traceroute / mtr between our gateway and the exchange.
       - mtr shows 0.5% packet loss on hop 3 (a carrier router).
       - While 0.5% loss is tolerable for bulk traffic, TCP
         retransmission delay causes the FIX heartbeat timeout.

    5. Resolution:
       - Short-term: Increase FIX heartbeat interval from 30s to 60s
         to tolerate retransmission delays.
       - Short-term: Enable TCP keepalive with shorter intervals to
         detect issues faster.
       - Long-term: Work with the carrier to resolve the loss on hop 3,
         or switch to a redundant path.
       - Long-term: Add a secondary FIX session over an independent
         network path for failover.
"""

import time
import struct
import socket
import random
import textwrap


# =============================================================================
# DEMO 1: Packet Analysis Simulator
# =============================================================================

def demo_packet_analysis():
    """
    Simulate analyzing a packet capture to identify TCP retransmission.

    Presents a series of packets and walks through the diagnostic process,
    identifying the retransmission and computing the RTO.
    """
    print("=" * 70)
    print("DEMO: TCP Retransmission Packet Analysis")
    print("=" * 70)

    packets = [
        {"time": 0.000, "dir": "C->S", "flags": "SYN",     "seq": 1000, "ack": 0,    "len": 0},
        {"time": 0.001, "dir": "S->C", "flags": "SYN,ACK", "seq": 5000, "ack": 1001, "len": 0},
        {"time": 0.002, "dir": "C->S", "flags": "ACK",     "seq": 1001, "ack": 5001, "len": 0},
        {"time": 0.003, "dir": "C->S", "flags": "PSH,ACK", "seq": 1001, "ack": 5001, "len": 200},
        {"time": 0.004, "dir": "C->S", "flags": "PSH,ACK", "seq": 1201, "ack": 5001, "len": 200},
        {"time": 0.005, "dir": "C->S", "flags": "PSH,ACK", "seq": 1401, "ack": 5001, "len": 200},
        {"time": 0.205, "dir": "C->S", "flags": "PSH,ACK", "seq": 1001, "ack": 5001, "len": 200},
        {"time": 0.206, "dir": "S->C", "flags": "ACK",     "seq": 5001, "ack": 1601, "len": 0},
    ]

    print("\nPacket capture:")
    print("-" * 70)
    print(f"{'#':<4} {'Time':>8} {'Direction':<8} {'Flags':<10} {'Seq':<8} {'Ack':<8} {'Len':<6} {'Notes'}")
    print("-" * 70)

    retransmissions = []
    seen_sequences = {}

    for i, pkt in enumerate(packets):
        notes = ""
        key = (pkt["dir"], pkt["seq"], pkt["len"])

        if pkt["flags"] == "SYN":
            notes = "Connection init"
        elif pkt["flags"] == "SYN,ACK":
            notes = "Server response"
        elif key in seen_sequences and pkt["len"] > 0:
            original_time = seen_sequences[key]
            rto = pkt["time"] - original_time
            notes = f"RETRANSMISSION (RTO={rto*1000:.0f}ms)"
            retransmissions.append({
                "seq": pkt["seq"],
                "original_time": original_time,
                "retransmit_time": pkt["time"],
                "rto_ms": rto * 1000,
            })
        elif pkt["ack"] == 1601:
            notes = "Cumulative ACK (all data received)"

        if pkt["len"] > 0:
            seen_sequences[key] = pkt["time"]

        print(f"{i+1:<4} {pkt['time']:>8.3f} {pkt['dir']:<8} {pkt['flags']:<10} "
              f"{pkt['seq']:<8} {pkt['ack']:<8} {pkt['len']:<6} {notes}")

    print("-" * 70)
    print(f"\nAnalysis complete.")
    print(f"  Total packets: {len(packets)}")
    print(f"  Retransmissions detected: {len(retransmissions)}")

    for rt in retransmissions:
        print(f"  - Seq {rt['seq']}: original at {rt['original_time']:.3f}s, "
              f"retransmit at {rt['retransmit_time']:.3f}s, "
              f"RTO = {rt['rto_ms']:.0f}ms")

    if retransmissions:
        print(f"\nDiagnosis: TCP retransmission detected with ~200ms RTO.")
        print(f"  The default Linux RTO minimum is 200ms (net.ipv4.tcp_rto_min).")
        print(f"  In an HFT context, this is catastrophic -- 200ms of stale state.")
        print(f"  Recommendation: investigate packet loss root cause; consider")
        print(f"  UDP with application-layer reliability for latency-critical paths.")

    return retransmissions


# =============================================================================
# DEMO 2: Troubleshooting Decision Tree
# =============================================================================

def demo_troubleshooting_decision_tree():
    """
    Interactive troubleshooting decision tree for diagnosing latency spikes
    in a trading system. Walks through each diagnostic step with simulated
    outputs and branching logic.
    """
    print("=" * 70)
    print("DEMO: Latency Spike Troubleshooting Decision Tree")
    print("=" * 70)

    steps = [
        {
            "step": 1,
            "question": "Is the latency spike affecting all instruments or specific ones?",
            "options": {
                "all": "Suggests a systemic issue (network, CPU, or OS-level).",
                "specific": "Suggests a per-instrument issue (feed handler, codepath).",
            },
            "simulated": "all",
        },
        {
            "step": 2,
            "question": "Check NIC ring buffer drops (ethtool -S <iface> | grep drop):",
            "options": {
                "drops_present": "Ring buffer overflow -- increase ring size or add cores.",
                "no_drops": "NIC is keeping up. Issue is downstream.",
            },
            "simulated": "no_drops",
        },
        {
            "step": 3,
            "question": "Check CPU utilization on the trading thread's core:",
            "options": {
                "above_80pct": "CPU saturation -- profile with perf to find hotspots.",
                "below_80pct": "CPU is not the bottleneck. Check memory/cache.",
            },
            "simulated": "above_80pct",
        },
        {
            "step": 4,
            "question": "Profile the hot path with 'perf top -p <pid>':",
            "options": {
                "cache_misses": "L3 cache misses dominate -- review data layout.",
                "branch_mispredictions": "Branch mispredictions -- simplify control flow.",
                "lock_contention": "Lock contention -- move shared data to lock-free structures.",
                "slow_function": "A specific function is slow -- optimize or refactor.",
            },
            "simulated": "slow_function",
        },
        {
            "step": 5,
            "question": "Identified slow function: exchange_message_parse() taking 500ns (was 80ns)",
            "options": {
                "new_message_type": "New message type added by exchange requires different parsing.",
                "data_growth": "Symbol universe expanded, causing hash table resize.",
            },
            "simulated": "new_message_type",
        },
    ]

    print("\nWalking through the decision tree with simulated scenario:\n")
    print("Symptom: Tick-to-trade latency increased from 4us to 40us at 09:30.\n")

    for step_info in steps:
        print(f"Step {step_info['step']}: {step_info['question']}")
        for key, description in step_info["options"].items():
            marker = " --> " if key == step_info["simulated"] else "     "
            print(f"  {marker}[{key}]: {description}")
        choice = step_info["simulated"]
        result = step_info["options"][choice]
        print(f"  Result: {result}")
        print()

    print("Resolution:")
    print("  1. Add parsing logic for the new message type using a flat array")
    print("     lookup instead of a hash table.")
    print("  2. Pre-allocate handlers for all possible message types at startup.")
    print("  3. Test under simulated peak load before deploying.")
    print("  4. Add per-message-type latency histograms to catch regressions early.")


# =============================================================================
# DEMO 3: Feed Handler Throughput Calculator
# =============================================================================

def demo_throughput_calculator():
    """
    Calculate whether a feed handler design can sustain a target message rate.
    Models CPU budget, memory bandwidth, and NIC throughput constraints.
    """
    print("=" * 70)
    print("DEMO: Feed Handler Throughput Calculator")
    print("=" * 70)

    target_msg_rate = 10_000_000
    avg_msg_size_bytes = 80
    parse_time_ns = 60
    normalize_time_ns = 25
    publish_time_ns = 15
    cpu_freq_ghz = 3.5
    l3_cache_mb = 30
    nic_speed_gbps = 25

    total_processing_ns = parse_time_ns + normalize_time_ns + publish_time_ns
    max_messages_per_sec = 1_000_000_000 / total_processing_ns

    data_rate_gbps = (target_msg_rate * avg_msg_size_bytes * 8) / 1e9

    working_set_kb = (avg_msg_size_bytes * 1024) / 1024
    fits_in_cache = working_set_kb < (l3_cache_mb * 1024)

    print(f"\nDesign parameters:")
    print(f"  Target message rate:    {target_msg_rate:>15,} msg/s")
    print(f"  Average message size:   {avg_msg_size_bytes:>15} bytes")
    print(f"  Parse time per message: {parse_time_ns:>15} ns")
    print(f"  Normalize time:         {normalize_time_ns:>15} ns")
    print(f"  Publish time:           {publish_time_ns:>15} ns")
    print(f"  Total processing time:  {total_processing_ns:>15} ns/msg")
    print(f"  CPU frequency:          {cpu_freq_ghz:>15} GHz")
    print(f"  NIC speed:              {nic_speed_gbps:>15} Gbps")

    print(f"\nThroughput analysis:")
    print(f"  Max CPU throughput:     {max_messages_per_sec:>15,.0f} msg/s (single core)")
    print(f"  Target rate achievable: {'YES' if max_messages_per_sec >= target_msg_rate else 'NO'}")

    if max_messages_per_sec >= target_msg_rate:
        headroom = ((max_messages_per_sec - target_msg_rate) / target_msg_rate) * 100
        print(f"  CPU headroom:           {headroom:>14.1f}%")
    else:
        deficit = target_msg_rate - max_messages_per_sec
        cores_needed = target_msg_rate / max_messages_per_sec
        print(f"  Deficit:                {deficit:>15,.0f} msg/s")
        print(f"  Cores needed:           {cores_needed:>15.1f}")

    print(f"\n  Data rate at target:    {data_rate_gbps:>15.2f} Gbps")
    print(f"  NIC capacity:           {nic_speed_gbps:>15} Gbps")
    print(f"  NIC sufficient:         {'YES' if data_rate_gbps < nic_speed_gbps else 'NO'}")

    print(f"\n  Working set fits L3:    {'YES' if fits_in_cache else 'NO'}")

    print(f"\nRecommendations:")
    if max_messages_per_sec >= target_msg_rate:
        print(f"  - Single core is sufficient with {headroom:.0f}% headroom.")
    else:
        print(f"  - Partition feeds across {int(cores_needed) + 1} cores.")
    if data_rate_gbps > nic_speed_gbps * 0.7:
        print(f"  - Data rate is >{70}% of NIC capacity. Consider 100GbE.")
    print(f"  - Use kernel bypass (ef_vi / DPDK) to minimize per-packet overhead.")
    print(f"  - Pre-allocate all buffers. Zero allocations on hot path.")
    print(f"  - Pin thread to isolated NUMA-local core.")


# =============================================================================
# DEMO 4: Multicast Group Diagnostics
# =============================================================================

def demo_multicast_diagnostics():
    """
    Simulate diagnosing a multicast join failure. Walks through the
    IGMP membership verification process and identifies common failure
    modes.
    """
    print("=" * 70)
    print("DEMO: Multicast Join Failure Diagnostics")
    print("=" * 70)

    groups = {
        "239.1.1.1": {"joined": True,  "switch_forwarding": False, "data_flowing": False},
        "239.1.1.2": {"joined": True,  "switch_forwarding": True,  "data_flowing": True},
        "239.1.1.3": {"joined": True,  "switch_forwarding": True,  "data_flowing": True},
        "239.1.5.10": {"joined": True, "switch_forwarding": False, "data_flowing": False},
    }

    print("\nStep 1: Check host multicast group memberships (ip maddr show)")
    print("-" * 50)
    for group, state in groups.items():
        status = "JOINED" if state["joined"] else "NOT JOINED"
        print(f"  {group:<20} {status}")

    print("\nStep 2: Check switch IGMP snooping forwarding table")
    print("-" * 50)
    for group, state in groups.items():
        if state["joined"]:
            fwd = "FORWARDING" if state["switch_forwarding"] else "NOT IN TABLE"
            print(f"  {group:<20} {fwd}")

    print("\nStep 3: Check for data flow on each group")
    print("-" * 50)
    for group, state in groups.items():
        if state["joined"]:
            data = "RECEIVING DATA" if state["data_flowing"] else "NO DATA"
            print(f"  {group:<20} {data}")

    print("\nStep 4: Diagnosis")
    print("-" * 50)
    failing_groups = [g for g, s in groups.items()
                      if s["joined"] and not s["switch_forwarding"]]

    if failing_groups:
        print(f"  PROBLEM FOUND: {len(failing_groups)} group(s) not in switch forwarding table:")
        for g in failing_groups:
            print(f"    - {g}")
        print()
        print("  Root cause: Switch lost IGMP snooping state (likely after")
        print("  maintenance/reboot). The host sent IGMP joins, but the switch")
        print("  did not process them or the state was cleared.")
        print()
        print("  Remediation steps:")
        print("    1. Force IGMP rejoin: leave and rejoin each affected group")
        print("    2. Verify with: tcpdump -i eth0 igmp")
        print("    3. Confirm switch state: show ip igmp snooping groups")
        print("    4. Long-term: configure static IGMP entries for critical groups")
    else:
        print("  All groups appear healthy.")


# =============================================================================
# DEMO 5: Latency Measurement Simulator
# =============================================================================

def demo_latency_measurement():
    """
    Simulate measuring tick-to-trade latency across the order execution path.
    Shows how hardware timestamps at each stage reveal where latency accumulates.
    """
    print("=" * 70)
    print("DEMO: Tick-to-Trade Latency Breakdown")
    print("=" * 70)

    stages = [
        ("NIC RX (hardware timestamp)",       0),
        ("DMA to host memory",                150),
        ("Kernel bypass poll pickup",         80),
        ("Market data parse",                  60),
        ("Book update",                        45),
        ("Signal evaluation",                 120),
        ("Risk check",                        200),
        ("Order encode",                       50),
        ("NIC TX (hardware timestamp)",        95),
    ]

    print(f"\nSimulating 1000 order cycles...\n")

    all_totals = []
    all_breakdowns = []

    for _ in range(1000):
        breakdown = {}
        total = 0
        for stage_name, base_ns in stages:
            jitter = random.gauss(0, base_ns * 0.15) if base_ns > 0 else 0
            actual = max(0, base_ns + jitter)
            breakdown[stage_name] = actual
            total += actual
        all_totals.append(total)
        all_breakdowns.append(breakdown)

    all_totals.sort()
    p50 = all_totals[499]
    p99 = all_totals[989]
    p999 = all_totals[998]

    print(f"Latency distribution (nanoseconds):")
    print(f"  p50:   {p50:>8.0f} ns  ({p50/1000:.2f} us)")
    print(f"  p99:   {p99:>8.0f} ns  ({p99/1000:.2f} us)")
    print(f"  p99.9: {p999:>8.0f} ns  ({p999/1000:.2f} us)")
    print(f"  min:   {all_totals[0]:>8.0f} ns")
    print(f"  max:   {all_totals[-1]:>8.0f} ns")

    print(f"\nAverage breakdown by stage:")
    print(f"  {'Stage':<40} {'Avg (ns)':>10} {'% of total':>12}")
    print(f"  {'-'*40} {'-'*10} {'-'*12}")

    avg_total = sum(all_totals) / len(all_totals)
    for stage_name, _ in stages:
        avg_stage = sum(b[stage_name] for b in all_breakdowns) / len(all_breakdowns)
        pct = (avg_stage / avg_total) * 100 if avg_total > 0 else 0
        print(f"  {stage_name:<40} {avg_stage:>10.0f} {pct:>11.1f}%")

    print(f"  {'':->40} {'':->10} {'':->12}")
    print(f"  {'TOTAL':<40} {avg_total:>10.0f}")

    print(f"\nOptimization opportunities:")
    stage_avgs = []
    for stage_name, _ in stages:
        avg_stage = sum(b[stage_name] for b in all_breakdowns) / len(all_breakdowns)
        stage_avgs.append((stage_name, avg_stage))
    stage_avgs.sort(key=lambda x: x[1], reverse=True)

    for i, (name, avg) in enumerate(stage_avgs[:3]):
        print(f"  {i+1}. {name}: {avg:.0f}ns avg -- largest contributor")


# =============================================================================
# SECTION 6: BEHAVIORAL INTERVIEW PREP FOR HFT FIRMS
# =============================================================================

BEHAVIORAL_PREP = """
=============================================================================
BEHAVIORAL INTERVIEW PREP FOR HFT FIRMS
=============================================================================

This section covers behavioral interview preparation specifically tailored
for high-frequency trading firms. Use your networking projects and capstones
as concrete examples.

-----------------------------------------------------------------------------
1. TEN COMMON BEHAVIORAL QUESTIONS AT HFT FIRMS
-----------------------------------------------------------------------------

  1. "Tell me about a technically challenging project you've worked on"
     [Jane Street] -- They want depth and intellectual curiosity. Pick a
     project where you had to learn something new and made non-obvious
     decisions. Show your thought process, not just the result.

  2. "Describe a time you debugged a difficult production issue under pressure"
     [Two Sigma] -- They value systematic debugging. Walk through your
     methodology: reproduce, instrument, hypothesize, verify. Mention
     specific tools (tcpdump, Wireshark, perf, ethtool -S).

  3. "How do you approach learning a new technical domain quickly?"
     [Citadel] -- They want to see structured learning. Mention reading
     RFCs, building protocol parsers, capturing and analyzing packets,
     and writing up findings for the team.

  4. "Tell me about a time you disagreed with a teammate's technical approach"
     [HRT] -- They value data-driven resolution. Explain how you proposed
     benchmarks or packet captures instead of arguing from authority. Show
     willingness to be proven wrong.

  5. "Describe your most impactful performance optimization"
     [Jump] -- Lead with numbers: "reduced wire-to-app latency from X to Y"
     or "eliminated N% packet loss." Explain the profiling that identified
     the bottleneck and why your fix worked at a fundamental level.

  6. "How do you handle ambiguity in requirements?"
     [DE Shaw] -- Show that you ask clarifying questions, identify
     constraints, propose concrete alternatives with tradeoffs, and make
     a decision with incomplete information rather than waiting.

  7. "Tell me about a time you had to make a tradeoff between speed and
     correctness"
     [Tower] -- In networking, this comes up constantly (TCP vs UDP,
     reliability vs latency, kernel vs bypass). Show you understand the
     stakes and can articulate the tradeoff clearly.

  8. "Describe a project where you had to balance multiple competing
     priorities"
     [Optiver] -- They value pragmatism. Show how you prioritized,
     communicated tradeoffs to stakeholders, and delivered incrementally.

  9. "How do you stay current with new technologies and techniques?"
     [Five Rings] -- Mention specific sources: RFCs, kernel changelogs,
     DPDK releases, conference talks (SIGCOMM, NSDI), and hands-on
     lab experiments. They want practitioners, not passive readers.

 10. "Tell me about a time when your initial approach to a problem was wrong"
     [Virtu] -- Show intellectual honesty. Explain what you tried, why it
     failed, how you recognized it, and what you learned. Bonus: explain
     how you prevented the same mistake in the future.

-----------------------------------------------------------------------------
2. STAR FORMAT STRUCTURE
-----------------------------------------------------------------------------

Use STAR for every behavioral answer:

  S - SITUATION: Set the context in 1-2 sentences.
      "Our feed handler was experiencing 200ms latency spikes every few
       minutes, causing stale quotes in the trading engine."

  T - TASK: What was your specific responsibility?
      "I was responsible for diagnosing the root cause and fixing it
       without any downtime to the production feed."

  A - ACTION: What did you do? Be specific and technical.
      "I captured packets at the NIC with hardware timestamps and
       correlated them with application-level timestamps. I found that
       TCP retransmissions on the recovery channel were triggering head-
       of-line blocking. I redesigned the gap recovery to use a separate
       socket with independent buffering, so retransmission delays could
       not block the primary multicast feed processing."

  R - RESULT: Quantify the outcome.
      "Latency spikes were eliminated. p99.9 latency improved from 250us
       to 8us. Zero production incidents related to stale data in the
       following 6 months."

  TIPS:
  - Keep S and T short (20% of time). Spend most time on A (50%) and R (30%).
  - Always quantify R with numbers. "It was faster" is weak. "Wire-to-app
    latency dropped from 15us to 2us" is strong.
  - Connect your action to a fundamental principle (protocol behavior, cache
    behavior, NIC architecture) to show depth.

-----------------------------------------------------------------------------
3. MAPPING CAPSTONE PROJECTS TO BEHAVIORAL QUESTIONS
-----------------------------------------------------------------------------

Your networking capstone projects are goldmines for behavioral answers.
Map each capstone to the questions it can answer:

  Protocol Parser / Packet Analyzer (ITCH, FIX, custom binary):
    -> Q1 (challenging project), Q3 (learning a new domain),
       Q5 (performance optimization -- zero-copy parsing)

  Feed Handler (multicast receiver, gap detection, arbitration):
    -> Q2 (debugging production issues -- packet loss, stale data),
       Q7 (speed vs correctness -- UDP vs TCP recovery tradeoffs)

  Network Simulator / Latency Measurement Tool:
    -> Q5 (impactful optimization), Q9 (staying current with techniques),
       Q10 (initial approach was wrong -- incorrect latency model)

  Kernel Bypass Implementation (DPDK/ef_vi based):
    -> Q1 (technically challenging), Q4 (disagreement on approach --
       kernel vs bypass), Q8 (competing priorities -- latency vs complexity)

  Order Gateway / FIX Engine:
    -> Q6 (ambiguous requirements -- exchange protocol quirks),
       Q7 (speed vs correctness -- connection reliability vs latency),
       Q8 (multiple priorities -- throughput, latency, compliance)

  PREPARATION DRILL:
  For each capstone, write 2-3 STAR stories. Practice telling them in
  under 2 minutes. Record yourself and listen back -- eliminate filler
  words and vague language.

-----------------------------------------------------------------------------
4. FIRM-SPECIFIC BEHAVIORAL STYLES
-----------------------------------------------------------------------------

Each firm has a distinct interview culture. Tailor your delivery:

  JANE STREET -- Collaborative Problem-Solving
    Style: Interviewers work WITH you, not against you. They want to see
    your thinking in real time. Pause and think out loud. Ask clarifying
    questions. Propose approaches and evaluate them before committing.
    Red flag: jumping to a solution without considering alternatives.
    Tip: Treat it as a pair programming session, not an exam.

  TWO SIGMA -- Debugging Under Pressure, System Design Tradeoffs
    Style: They present realistic scenarios and watch how you reason.
    Emphasize systematic methodology over intuition. Show that you
    instrument before guessing. Discuss tradeoffs explicitly: "Option A
    gives us X but costs Y. Option B gives us Z but costs W."
    Red flag: guessing without data or ignoring failure modes.

  OPTIVER -- Teamwork, Pair Programming Assessment
    Style: Strong emphasis on collaboration. Some interviews involve
    actual pair programming. Communicate your intent before typing.
    Explain your reasoning as you go. Be receptive to hints -- they
    are testing whether you can work effectively on a team.
    Red flag: going silent for long periods or ignoring interviewer input.

  CITADEL -- Learning Speed, Handling Ambiguity
    Style: They may throw you into an unfamiliar domain and watch how
    you orient. Show your learning framework: identify primitives, build
    mental models, test understanding with edge cases. Be comfortable
    saying "I do not know, but here is how I would figure it out."
    Red flag: pretending to know something you don't.

  HRT (Hudson River Trading) -- Technical Depth, Disagreement Resolution
    Style: Deeply technical culture. They probe until they find the edge
    of your knowledge. Be honest about what you know and don't. When
    discussing disagreements, show that you use benchmarks and data,
    not seniority or opinion. They value people who change their mind
    when presented with evidence.
    Red flag: hand-waving or refusing to admit uncertainty.

=============================================================================
"""


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    demos = {
        "1": ("Packet Analysis (TCP Retransmission)", demo_packet_analysis),
        "2": ("Troubleshooting Decision Tree", demo_troubleshooting_decision_tree),
        "3": ("Feed Handler Throughput Calculator", demo_throughput_calculator),
        "4": ("Multicast Join Diagnostics", demo_multicast_diagnostics),
        "5": ("Tick-to-Trade Latency Breakdown", demo_latency_measurement),
    }

    print("Day 79: Comprehensive Interview Preparation - Demos")
    print("=" * 55)
    print()
    for key, (name, _) in demos.items():
        print(f"  [{key}] {name}")
    print(f"  [b] Behavioral Interview Prep")
    print(f"  [a] Run all demos")
    print()

    import sys
    if sys.stdin.isatty():
        try:
            choice = input("Select demo (1-5 or 'a' for all): ").strip().lower()
        except EOFError:
            choice = "a"
    else:
        print("Non-interactive mode: running all demos.")
        choice = "a"

    if choice == "a":
        for key, (name, func) in demos.items():
            print(f"\n{'#' * 70}")
            print(f"# Running Demo {key}: {name}")
            print(f"{'#' * 70}\n")
            func()
            print()
        print()
        print("=" * 70)
        print("SECTION 6: BEHAVIORAL INTERVIEW PREP FOR HFT FIRMS")
        print("=" * 70)
        print(BEHAVIORAL_PREP)
    elif choice == "b":
        print()
        print("=" * 70)
        print("SECTION 6: BEHAVIORAL INTERVIEW PREP FOR HFT FIRMS")
        print("=" * 70)
        print(BEHAVIORAL_PREP)
    elif choice in demos:
        demos[choice][1]()
    else:
        print(f"Invalid choice: {choice}")
        print("Usage: python day_79_interview_prep.py")
