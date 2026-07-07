# Recall — Phase 5: UDP & Multicast

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track networks/phase5_udp_multicast`.

## Day 33 — UDP Fundamentals
- Q: What is in the 8-byte UDP header, and what does its minimalism buy you?
  A: Four 16-bit fields: source port, destination port, length, checksum.
     No sequence numbers, flags, window, or state. That minimal per-packet
     overhead (vs TCP's 20–60 bytes) is exactly why market data runs on UDP —
     at millions of messages/second every byte and every parse cycle counts.

- Q: If UDP gives no reliability, why do exchanges prefer it for market data?
  A: Reliability has a latency cost: TCP's guarantees need handshakes, ACKs,
     reordering buffers, and retransmit timeouts. A retransmitted price that
     arrives 10ms late is worthless — the market moved. UDP lets the app pick
     its own strategy: sequence numbers for gap detection, NACK recovery for
     critical gaps, and stale-data discard for the rest. Plus multicast fan-out.

- Q: Why does the UDP checksum include IP addresses from Layer 3?
  A: The pseudo-header (src/dst IP, protocol) binds the transport checksum to
     the network-layer addresses, creating an end-to-end misdelivery check: a
     packet corrupted onto the wrong host won't pass. It violates strict
     layering deliberately, for safety. Optional in IPv4, mandatory in IPv6.

## Day 34 — Multicast Concepts
- Q: How does multicast differ from broadcast, and why does that help exchanges?
  A: Broadcast hits every host on the segment, forcing every NIC to process
     the frame. Multicast reaches only hosts that explicitly joined the group
     via IGMP; non-members filter it in NIC hardware. So an exchange sends each
     update once and the network replicates it fairly and simultaneously to
     all subscribers — O(1) for the exchange instead of O(N) TCP copies.

- Q: What's the multicast MAC mapping problem, and its consequence?
  A: An IPv4 multicast group maps to MAC 01:00:5E + the low 23 bits of the
     group IP. But the group ID is 28 bits, so 5 bits are lost — 32 different
     group IPs collapse to one MAC (32:1 ambiguity). A NIC may hardware-accept
     unwanted groups sharing the same lower 23 bits, which software must then
     filter out.

- Q: What does Source-Specific Multicast (SSM) add, and why does HFT use it?
  A: SSM (232.0.0.0/8, with IGMPv3) binds a channel to (source IP, group), so
     a receiver joins traffic only from a known, authorized source. It prevents
     spoofed senders injecting into a group and eliminates the Rendezvous Point
     / shared-tree machinery. Exchanges publish feeds as (source, group, port)
     tuples for exactly this.

## Day 35 — IGMP
- Q: What is IGMP's job, and why is it not a routing protocol?
  A: IGMP is host-to-router signaling on the last hop: hosts tell their local
     router which multicast groups they want, so the router knows whether a
     subnet has interested receivers. It doesn't decide how traffic flows
     between routers — that's PIM's job. IGMP runs at Layer 3 (IP proto 2)
     with TTL=1 so messages never leave the local subnet.

- Q: What did IGMPv2 and IGMPv3 add over v1?
  A: v1 had only Query/Report and relied on ~260s timeouts to stop forwarding
     after the last member left. v2 added an explicit Leave Group message
     (cutting leave latency to seconds), group-specific queries, and querier
     election (lowest IP wins). v3 added source filtering (INCLUDE/EXCLUDE),
     enabling SSM — the preferred mode for HFT feeds.

- Q: Why does IGMP snooping matter on a trading server's switch?
  A: Without snooping, the switch floods every multicast group out every port,
     so each server's NIC burns bandwidth and CPU discarding feeds it never
     joined. Snooping inspects IGMP joins and forwards each group only to ports
     that asked for it — the server receives only its subscribed feeds.

## Day 36 — Multicast Routing (RPF, PIM)
- Q: Why can't multicast reuse unicast routing tables?
  A: A group address like 239.1.1.1 is not a host — it has no topological
     location, so "look up the destination's next-hop" is meaningless.
     Multicast must build a distribution tree rooted at the source and
     replicate out every interface with downstream receivers. That needs
     different state: (S,G) or (*,G) entries with outgoing interface lists.

- Q: What does Reverse Path Forwarding (RPF) check, and why not just use TTL?
  A: RPF accepts a multicast packet only if it arrived on the interface the
     router would use to send unicast back toward the source; otherwise it
     drops it. TTL stops infinite loops but not duplicate delivery — without
     RPF a packet arriving from two directions gets forwarded twice, creating
     duplicates on every downstream branch (and corrupting sequence tracking).

- Q: Why is PIM-SSM the gold standard for exchange feeds over PIM-DM/SM?
  A: PIM-DM floods-and-prunes on a timer — wasteful, periodically re-flooding.
     PIM-SM is better but adds a Rendezvous Point dependency in the path.
     PIM-SSM builds a source-rooted shortest-path tree directly from the
     receiver's (source, group) join — no RP, no Register messages, and
     built-in source validation. Exchanges publish source IPs, so it fits.

## Day 37 — Reliable Multicast
- Q: Why is ACK-based reliability unworkable for one-to-many, and what replaces it?
  A: With N receivers each ACKing every packet, the sender drowns in ACK
     implosion and must track per-receiver state — it doesn't scale. NACK-based
     recovery replaces it: receivers stay silent until they detect a gap by
     sequence number, then send a NAK. Only lossy receivers generate traffic,
     and most packets arrive fine, so NAKs are the exception.

- Q: How does PGM prevent NAK implosion when many receivers miss the same packet?
  A: When the source (or a network element) receives a NAK, it multicasts an
     NCF (NAK Confirmation). Other receivers that were about to NAK the same
     sequence see the NCF and suppress their own — so a burst loss affecting
     many receivers yields one recovery, not thousands of duplicate NAKs.

- Q: What does the transmit window bound, and what happens past it?
  A: It bounds how far back the source keeps data buffered for retransmission.
     A NAK for a sequence that has aged out of the window is rejected — the
     receiver must recover via a snapshot/state service instead of retransmit.
     Larger window = more recoverable history but more memory; it's the core
     recoverability-vs-memory trade-off.

## Day 38 — Market Data Feeds
- Q: How does A/B feed arbitration work, and what two things does it give you?
  A: Exchanges publish every message on two independent feeds (A and B) over
     physically separate paths with the same sequence numbers. The arbitrator
     accepts whichever copy of a sequence arrives first and discards the
     duplicate. This gives redundancy (one path can fail) and latency
     reduction (the faster path wins each message). A true gap = both feeds miss it.

- Q: Why are sequence numbers the backbone of feed integrity?
  A: Every message carries a monotonically increasing sequence number, so a
     jump means data loss and a stale/incorrect order book. On a gap the
     handler first waits briefly for the other feed to fill it, then requests
     a targeted retransmit (small gaps) or a full snapshot rebuild (large gaps).

- Q: What are the four incremental message types that build an order book, and why fixed-point prices?
  A: ADD, MODIFY, DELETE, EXECUTE — miss any one and the book is corrupt (L3
     order-by-order data is needed for queue-position estimation). Binary feeds
     encode prices as fixed-point integers (e.g. 1502500 = $150.2500) to avoid
     floating-point rounding/comparison ambiguity and enable zero-copy parsing
     at known byte offsets.

## Day 39 — UDP Performance Tuning
- Q: Why is the default SO_RCVBUF dangerous for a market-data feed, and what caps it?
  A: The default ~208KB holds only ~150ms of feed data; a GC pause or
     scheduling stall of 200ms overflows it and the kernel silently drops
     packets — no error to sender or receiver. HFT sets it to tens/hundreds of
     MB, but you must first raise net.core.rmem_max or the kernel silently
     clamps your setsockopt request.

- Q: A receiver is missing sequence numbers — how do you localize the drops?
  A: Work bottom-up. NIC ring buffer: ethtool -S (rx_missed/rx_fifo/no_buffer).
     Kernel socket buffer: /proc/net/snmp RcvbufErrors and /proc/net/udp per-
     socket drops. Then application-level sequence gaps. ethtool drops → NIC
     ring too small or IRQs not serviced fast enough; RcvbufErrors → raise
     SO_RCVBUF; only app gaps → sender or network dropped.

- Q: Why not just set SO_RCVBUF to 1 GB to never drop?
  A: Two costs. Memory: each socket buffer is real kernel memory — 50 feeds ×
     large buffers can eat tens of GB. Latency: a huge buffer means stale data
     sits longer before you read it. The goal is to never need the buffer
     (process faster than arrival) but keep enough headroom for worst-case
     jitter — not to process seconds-old data.

- Q: What does kernel bypass (DPDK, ef_vi) eliminate, and why still learn the kernel path?
  A: It removes the interrupt-to-application path (5–50 us) and socket-buffer
     copies, delivering packets from NIC to userspace via zero-copy ring
     buffers in sub-microsecond time. Still learn the kernel path: it's your
     fallback, your monitoring/diagnostic layer, and what less-optimized
     systems (or your competitors) run on.
