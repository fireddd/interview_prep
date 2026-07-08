# Pop Quiz — Computer Networks, Phase 5: UDP & Multicast

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech udp`

<!-- FORMAT: `## Tech — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Tech` + number. -->

## UDP Fundamentals — `day_33_udp_fundamentals.py`
1. How big is the UDP header and what are its four fields?
2. List what UDP does NOT provide (the guarantees it lacks).
3. Why does the UDP checksum cover a pseudo-header containing IP addresses, even though those are Layer 3 fields?
4. Is the UDP checksum optional or mandatory — IPv4 vs IPv6? And what's the `0x0000`/`0xFFFF` quirk?
5. What's the theoretical max UDP payload vs the practical MTU-based limit?
6. Give the reasons market data runs on UDP multicast rather than TCP.
7. When you `send()` a UDP packet and nobody is listening, does it fail? What happens?
8. Quantify the header-overhead difference between UDP and TCP at exchange message rates.

## Multicast Concepts — `day_34_multicast_concepts.py`
1. Contrast unicast, broadcast, and multicast — and how does a non-subscriber avoid processing multicast traffic?
2. What is the Class D range, its prefix bits, and how do you verify an address is multicast programmatically?
3. What is the `239.0.0.0/8` range used for, and why does it matter to trading firms?
4. Explain the multicast-IP-to-MAC mapping and the 32:1 ambiguity problem. Why does it matter in HFT?
5. What does TTL scoping do (0 / 1 / <32), and why do firms set TTL=1 on internal feeds?
6. ASM vs SSM — what's the difference, and why is SSM preferred for exchange feeds?
7. Which socket option performs the IGMP join, and name a couple of the other multicast socket options.
8. What is A/B feed arbitration, and how does kernel bypass improve multicast receive latency?

## IGMP — `day_35_igmp.py`
1. What is IGMP for? Is it a routing protocol, and what does "last hop" mean here?
2. Why are all IGMP messages sent with TTL=1?
3. Walk the IGMPv1 → v2 → v3 evolution — the key addition at each step.
4. Why is IGMPv3 the preferred version in HFT environments?
5. What is IGMP snooping, and why is it critical in an HFT data center?
6. What is Fast Leave (immediate leave), and when is it safe?
7. How is the IGMP querier elected among multiple routers on a subnet?
8. What's the problem with the default querier-failover timer, and how do HFT firms fix it?
9. What is IGMP join latency, and what's a typical value on a well-tuned network?

## Multicast Routing (RPF & PIM) — `day_36_multicast_routing.py`
1. Why can't you use unicast routing tables for multicast — how does the forwarding question flip?
2. What is Reverse Path Forwarding (RPF), and why is it needed rather than just relying on TTL?
3. What is PIM Dense Mode's flood-and-prune, and why is it unsuitable for exchange feeds?
4. In PIM Sparse Mode, contrast the shared tree (RPT) and shortest-path tree (SPT). What is the RP's role and what is SPT switchover?
5. What is the Rendezvous Point, and what happens if it fails?
6. Why is PIM-SSM the gold standard for HFT feed consumption, and what address range does it use?
7. Is MSDP relevant in modern HFT networks?

## Reliable Multicast — `day_37_reliable_multicast.py`
1. Why is UDP multicast inherently unreliable — name the sources of loss.
2. Compare ACK-based, NACK-based, and FEC reliability. Why does NACK scale better with many receivers?
3. Name the core PGM packet types and what each does.
4. How do receivers detect gaps using sequence numbers?
5. What is the transmit window, and what happens when a NAK arrives for a sequence below `trail_seq`?
6. How does NAK suppression prevent NAK implosion?
7. When would you prefer FEC over NACK-based recovery, and what's the trade-off?
8. Why do most exchanges implement their own reliability layer instead of using PGM or NORM?

## Market Data Feeds — `day_38_market_data_feeds.py`
1. Why do exchanges publish market data over UDP multicast instead of TCP (O(1) vs O(N))?
2. How does A/B feed arbitration work at the sequence-number level?
3. Snapshot vs incremental feeds — what's each for, and what's the startup synchronization procedure?
4. What's the difference between a retransmit request and a snapshot request, and when do you use each?
5. What four message types build an order book, and what does each do?
6. Distinguish L1, L2, and L3 market data. Why does queue-position estimation need L3?
7. Walk the stages of a feed-handler pipeline.
8. Why are prices stored as fixed-point integers rather than floats?

## UDP Performance Tuning — `day_39_udp_performance.py`
1. What's the default `SO_RCVBUF`, why is it too small for market data, and why not just set it to 1 GB?
2. UDP drops are silent — how do you detect them at each layer (NIC, kernel, socket, app)?
3. Describe the kernel-timestamp hierarchy from best to worst for HFT.
4. Contrast busy polling (`SO_BUSY_POLL`) with interrupt coalescing — what's the trade-off?
5. What does `recvmmsg()` buy you, and when would you NOT want to use it?
6. You have 10 multicast feeds on different groups — how do you architect the receiver for minimum latency?
7. What's the difference between `PACKET_RX_RING` and DPDK?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## UDP Fundamentals
1. 8 bytes, four 16-bit fields: source port, destination port, length (header + payload, min 8), and checksum. No sequence numbers, no flags, no window — that minimalism is exactly why market data uses it.
2. No connection setup (no handshake), no delivery guarantee (loss), no ordering, no flow control, no congestion control, no duplicate detection. The application must supply any of these it needs.
3. To detect misdelivery. The pseudo-header (src IP, dst IP, protocol=17, UDP length) binds the transport checksum to the network-layer addresses, so a packet corrupted to the wrong host/protocol is rejected end-to-end. It deliberately breaks strict layering for safety.
4. IPv4: optional (a checksum of `0x0000` means "not computed"). IPv6: mandatory (there's no IP-layer checksum in IPv6). If the computed checksum comes out to zero, you transmit `0xFFFF` instead so it isn't mistaken for "not computed."
5. Theoretical max = 65535 − 8 (UDP) − 20 (IP) = 65507 bytes (bounded by the 16-bit length field). Practical limit is MTU-based: 1500 − 20 − 8 = 1472 bytes on standard Ethernet, to avoid IP fragmentation.
6. One-to-many delivery (exchange sends once, all subscribers receive) vs N TCP connections; no head-of-line blocking (a lost packet doesn't stall the next); minimal 8-byte header; no per-subscriber connection state at the exchange; the application controls its own gap recovery; and no ACK round-trips / retransmit delays on the latency path.
7. It almost never fails — `send()` succeeds even with no receiver. Sending to a closed local port generates an ICMP Port Unreachable, but the sender's `send()` still returns success; sending to an unreachable host is silently dropped. The sender never learns whether the packet arrived — by design.
8. At ~24 bytes difference (UDP 8 vs TCP ~32 with timestamp) and 10M msgs/sec, TCP wastes ~1.9 Gbps of bandwidth on headers alone — plus TCP adds ~1–3 KB of per-connection kernel state that UDP doesn't.

## Multicast Concepts
1. Unicast = one-to-one, broadcast = one-to-all (every NIC on the segment must process it), multicast = one-to-many delivered only to hosts that explicitly joined the group. Non-subscribers discard multicast frames at the NIC via hardware filtering, saving CPU.
2. Class D = 224.0.0.0 – 239.255.255.255; the top 4 bits are always `1110`. Verify by checking the first octet is in [224, 239], or equivalently `(ip >> 28) == 0xE`.
3. `239.0.0.0/8` is the administratively scoped range — the multicast analogue of RFC 1918 private addresses. Firms use it for internal market-data redistribution, risk broadcasts, and position updates without risk of global conflict.
4. Multicast IPs map to MAC `01:00:5E` + the low 23 bits of the group IP. Only 23 of the 28 group-ID bits fit, so the top 5 are lost — 32 different groups collide onto one MAC. The NIC can't distinguish them and passes all 32 up, so the kernel must filter unwanted groups, wasting CPU in a dense feed environment.
5. TTL bounds how far a multicast packet travels (0 = host-local/loopback, 1 = link-local/same subnet, <32 ≈ site). TTL=1 keeps internal feeds strictly on the local segment — network isolation, no leakage to other tenants in a shared colo, and less router work.
6. ASM (Any-Source Multicast) lets any source send to a group `(*,G)` and needs a Rendezvous Point. SSM (Source-Specific Multicast, `232.0.0.0/8`) has receivers join a specific `(S,G)` channel. SSM is preferred because it binds the channel to the exchange's known source (prevents spoofed quotes), eliminates the RP, and gives shortest-path trees.
7. `IP_ADD_MEMBERSHIP` joins (sends the IGMP report); others include `IP_DROP_MEMBERSHIP` (leave), `IP_MULTICAST_TTL`, `IP_MULTICAST_LOOP`, and `IP_MULTICAST_IF` (outgoing interface).
8. Exchanges multicast identical data on two groups (A and B feed) over separate paths; the receiver tracks sequence numbers and takes the first copy of each message, using the other feed to fill gaps — resilience without retransmit latency. Kernel bypass (DPDK, Solarflare OpenOnload) maps the NIC RX ring into userspace so the app polls it directly, cutting median receive latency from ~10 µs to ~1 µs.

## IGMP
1. IGMP is the host-to-router signaling protocol that tells the local router which multicast groups a subnet's hosts want. It is NOT a routing protocol — it only manages the last hop (router ↔ hosts on directly connected subnets); PIM handles routing between routers.
2. IGMP is strictly a local-subnet protocol. TTL=1 guarantees the router never forwards IGMP messages to another segment — group membership is a per-subnet concern and leaking it would cause incorrect forwarding elsewhere.
3. v1 (RFC 1112): Query/Report only, no explicit leave (relies on ~260 s timeout). v2 (RFC 2236): adds Leave Group, group-specific queries, max-response-time, and querier election — cutting leave latency to ~2–3 s. v3 (RFC 3376): adds source filtering (INCLUDE/EXCLUDE), enabling SSM; reports go to 224.0.0.22.
4. Because IGMPv3 source filtering enables SSM: a server subscribes to a specific `(source, group)`, rejecting rogue/misconfigured sources, eliminating the RP dependency, and always getting shortest-path trees. Exchange feeds are published as (source_ip, group) pairs — a natural SSM fit.
5. IGMP snooping is a Layer-2 switch optimization: the switch inspects IGMP joins/leaves and builds a group→port table so multicast is forwarded only to subscribed ports instead of flooded to all. Without it every server on the VLAN receives every feed — hundreds of Mbps/Gbps of unwanted traffic wasting NIC bandwidth and CPU.
6. Fast Leave removes a port from the snooping table immediately on a Leave, skipping the group-specific query. It's safe only when there's exactly one host per port (server directly on a top-of-rack switch), and it cuts leave latency from ~2–3 s to near-zero.
7. Lowest IP wins. All routers start as querier and send General Queries; a router that hears a query from a lower IP becomes a non-querier. Non-queriers run an Other-Querier-Present timer and resume if the querier disappears.
8. The default Other-Querier-Present timer is 255 seconds — far too slow for HFT. Firms reduce the timer (to 30–60 s) and use router-redundancy protocols (VRRP/HSRP) for sub-second failover.
9. Join latency is the time from sending the IGMP Membership Report to receiving the first multicast packet — it gates how fast you can start a new feed. On a warm tree with proper snooping it should be under ~5 ms.

## Multicast Routing (RPF & PIM)
1. A unicast table maps a destination prefix to a next-hop, but a group address like 239.1.1.1 has no topological location. Multicast must build a distribution TREE from the source to all receivers — the decision becomes "replicate out every interface with downstream receivers," using `(S,G)`/`(*,G)` state with outgoing interface lists, not "forward to one next-hop."
2. RPF accepts a multicast packet only if it arrived on the interface the router would use to send unicast BACK toward the source; otherwise it drops it. It's needed because TTL stops infinite loops but not DUPLICATE delivery — RPF ensures only the shortest-path copy is accepted, preventing duplicate/looped feed data.
3. PIM-DM assumes everyone wants the traffic: it floods to all routers, then routers with no receivers send Prune upstream. Prune state expires (~3 min) and it re-floods — wasteful. Exchange networks have sparse receivers relative to routers, so no production HFT feed uses PIM-DM.
4. The shared tree (RPT) is rooted at the RP; receivers join `(*,G)` toward the RP and traffic flows source→RP→receivers (possibly suboptimal). The SPT is rooted at the source using `(S,G)` — the optimal path, bypassing the RP. The RP is the meeting point for sources and receivers; SPT switchover moves traffic off the RPT onto the direct source tree (HFT sets `spt-threshold 0` to switch on the first packet).
5. The RP is the root of the shared tree — sources register with it and receivers join toward it. If it fails: existing SPTs keep working (they don't depend on it), but new `(*,G)` joins and new source registrations fail. Redundancy via Anycast RP + MSDP or BSR; HFT often sidesteps it entirely with PIM-SSM.
6. Because exchange feeds are published from known source IPs to known groups. SSM receivers join the exact `(source, group)` via IGMPv3, building a direct SPT with no RP (no single point of failure, no extra hop), no Register/RPT phase (faster first data), and built-in source validation. Range: `232.0.0.0/8`.
7. Rarely. MSDP was for inter-domain ASM where receivers don't know the source IP. In HFT the source is always known (published by the exchange), so PIM-SSM is used instead; MSDP appears only in legacy or Anycast-RP setups.

## Reliable Multicast
1. UDP gives no delivery guarantees, and multicast compounds it: loss from switch/router buffer overflow (congestion), NIC ring-buffer overflow (slow receiver), transient link errors, and IGMP join/leave race conditions. Different receivers lose different packets.
2. ACK-based: every receiver ACKs — causes ACK implosion with many receivers (sender tracks per-receiver state). NACK-based: receivers signal only on a detected gap — only lossy receivers generate traffic, so it scales. FEC: sender adds redundant parity packets — no feedback needed but wastes bandwidth when there's no loss. PGM is NACK-based with optional FEC.
3. SPM (Source Path Message — announces the source/trail), ODATA (original data with sequence number), RDATA (repair/retransmitted data, same seq), NAK (requests retransmission), NCF (NAK confirmation, suppresses duplicate NAKs), POLL (for designated local repairers).
4. Every ODATA carries a 32-bit sequence number; the receiver tracks the next expected number. When a packet arrives with `seq > expected`, it knows `[expected, seq-1]` are missing and sends a NAK immediately.
5. The transmit window is the range of sequence numbers the source retains for retransmission `[trail_seq … lead_seq]`. A NAK for `seq < trail_seq` is rejected — the source no longer has the data, so the receiver is unrecoverable via multicast and must fall back to a TCP snapshot/recovery service.
6. On a gap, each receiver starts a random back-off timer before NAK'ing. The source multicasts an NCF when it gets the first NAK; receivers that hear the NCF (or another's NAK) cancel their own. Only the fastest one (or a few) actually NAKs, so thousands of identical requests don't flood the source.
7. When recovery round-trip latency is unacceptable, loss is moderate/predictable, and bandwidth is available. FEC masks small losses with zero recovery delay; the trade-off is constant bandwidth overhead (`h/k`) even with no loss. Burst losses beyond FEC capacity still need NACK — many systems use a hybrid.
8. They need extremely tight control over recovery latency, buffering, and congestion behavior that general-purpose PGM/NORM don't allow. Custom layers integrate gap detection with application state machines, use exchange snapshot services for large gaps, prioritize specific instruments, and allow FPGA/hardware sequence checking.

## Market Data Feeds
1. TCP is point-to-point — one connection per subscriber and one copy of every update per subscriber (O(N) for thousands of firms). UDP multicast sends one copy that the network replicates (O(1) for the exchange), and it avoids TCP's variable retransmit/congestion latency.
2. Every message carries a sequence number and the arbitrator tracks the next expected value. A message equal to expected is accepted and the counter advances; a message with an already-seen number is discarded as a duplicate from the other feed; a higher-than-expected number signals a gap. (Some exchanges number each feed independently, forcing content-based merging.)
3. The incremental feed streams every change (Add/Modify/Delete/Execute) in real time with small low-latency messages — you must process every one in order. The snapshot feed periodically publishes the full book for startup and gap recovery. Startup: join incremental and buffer, wait for the snapshot, apply it as the baseline, then apply buffered incrementals with `seq > snapshot_seq`, then run live.
4. A retransmit request asks for specific missed messages by sequence range (good for small gaps — fewer messages). A snapshot request asks for the full current book state (used for large gaps or long outages, since replaying thousands of incrementals is slower than loading one snapshot).
5. ADD (insert an order at a price level), MODIFY (change an existing order's quantity), DELETE (remove an order entirely), EXECUTE (a trade — reduce quantity by the fill, remove if fully filled). Missing any single one corrupts the book.
6. L1 = best bid/offer (top-of-book price + size). L2 = price-level aggregated depth (total size at each price). L3 = full order-by-order depth (every order's ID, price, size, queue position). Queue position needs L3 because you must track every individual ADD/MODIFY/DELETE/EXECUTE to know how many orders sit ahead of yours.
7. Receive (raw packets from NIC, ideally kernel bypass) → Arbitrate (A/B first-wins merge) → Parse (binary → structured message at compile-time offsets) → Update Book (apply to pre-allocated structures) → Notify (signal the strategy engine). In production the whole pipeline runs single-threaded, lock-free, allocation-free in under ~1 µs/message.
8. IEEE 754 floating point can't exactly represent many decimals (0.1 → 0.1000…01) and needs slow float compares. Fixed-point integers (e.g., $150.2500 stored as 1502500) are exact, avoid rounding/comparison ambiguity, keep all arithmetic in the integer domain, and unpack directly from binary.

## UDP Performance Tuning
1. Default `SO_RCVBUF` is ~208 KB — only ~150 ms of a modest feed, so a brief app stall (GC, page fault, context switch) drops packets. Don't just set 1 GB: (a) each socket buffer is real kernel memory (50 feeds × 1 GB = 50 GB), and (b) a huge buffer means stale data sits longer before you read it. Size for worst-case jitter (64–128 MB), and set `net.core.rmem_max` first or the kernel silently caps your request.
2. Bottom-up: NIC ring overflow via `ethtool -S` (rx_missed/rx_fifo/rx_no_buffer); kernel `SO_RCVBUF`-full drops via `/proc/net/snmp` (RcvbufErrors); per-socket drops via `/proc/net/udp` (last column) or `SO_RXQ_OVFL` (drop count in ancillary data per `recvmsg`); and application-level sequence-number gaps. Where the drop first appears tells you which layer to fix.
3. Best: hardware NIC timestamp (`SO_TIMESTAMPING`, stamped in the NIC ASIC, ~ns, includes no kernel delay). Then kernel software timestamp (`SO_TIMESTAMPNS`, ~1 µs, stamped in softirq — excludes scheduling delay to wake the app). Worst: application timestamp (`time.monotonic()` after `recv`), which includes all kernel + scheduling + syscall delay.
4. They're opposite ends of a spectrum. Interrupt coalescing batches interrupts to save CPU at the cost of latency. `SO_BUSY_POLL` has the app spin-poll the NIC directly, burning CPU to cut latency (5–20 µs → 2–10 µs). In HFT you typically disable coalescing AND enable busy polling on dedicated cores; kernel bypass takes it further with zero kernel involvement.
5. `recvmmsg()` receives up to N messages in one syscall, amortizing ~200 ns syscall overhead across the batch (20–40% throughput gain at high packet rates). Don't use it when latency matters more than throughput (almost always in HFT) — waiting for a batch to fill adds latency. With kernel bypass it's moot; you poll a ring buffer with no syscall.
6. Steer each multicast group to a dedicated NIC RX queue with `ethtool` ntuple filters; pin each queue's IRQ to a dedicated core (`/proc/irq/.../smp_affinity`); run one receiver thread per feed pinned to the same core (`taskset`/`sched_setaffinity`); isolate those cores (`isolcpus`); disable interrupt coalescing; size `SO_RCVBUF` for worst-case stalls; and use kernel bypass (ef_vi, DPDK) for the most latency-critical feeds. Keep the RX queue, IRQ, and thread on the same NUMA node to avoid cache thrashing.
7. `PACKET_RX_RING` (AF_PACKET + mmap) reduces copies by putting packets in a shared ring, but still runs them through the kernel network stack (~5–10 µs overhead). DPDK bypasses the kernel entirely — the NIC RX queue is mapped into userspace via UIO/VFIO and the app polls the hardware ring directly, achieving sub-microsecond latency.
