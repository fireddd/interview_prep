# Recall — Phase 3: IP & Routing

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track networks/phase3_ip_routing`.

## Day 15 — IPv4 Header Fields, Addressing, Checksum
- Q: Why is the IPv4 header checksum recomputed at every hop, and where is that work offloaded?
  A: Every router decrements TTL, which changes the header, so the 16-bit one's-
     complement checksum (over the header only, not payload) must be recomputed.
     It's pure per-hop overhead — HFT NICs (Solarflare, Mellanox) offload the
     compute to hardware so the CPU never touches it.

- Q: Why does HFT always keep IHL = 5 and always set the DF flag?
  A: IHL = 5 means a 20-byte header with no IP options; options push routers off
     the hardware fast path into slow-path software processing. DF forbids
     fragmentation, whose reassembly latency and loss amplification are
     unacceptable — instead the sender sizes packets to the path MTU.

- Q: How is TTL used for multicast scoping, and what DSCP values map to which trading traffic?
  A: TTL bounds how far multicast spreads — TTL=1 link-local, ~16 site/DC, ~64
     regional — preventing feed leakage beyond its intended scope. DSCP marks
     QoS: EF (46) for market data and order entry, AF41 (34) for signaling, CS6
     (48) for exchange heartbeats, CS0 (0) best-effort for logging.

## Day 16 — Subnetting & CIDR
- Q: What problem did classful addressing create, and how did CIDR fix it?
  A: Classful sizes were fixed (A/8, B/16, C/24), so a firm needing 300 hosts
     got a whole /16 and wasted ~65,000 addresses — rapidly exhausting IPv4.
     CIDR decoupled the prefix length from the class, letting the boundary sit
     at any bit (e.g. /26), so subnets are right-sized to actual need.

- Q: Given a prefix, how do you get the network address, broadcast, and usable host count?
  A: Network = IP AND mask (all host bits 0); broadcast = all host bits 1;
     usable hosts = 2^(32 - prefix) - 2 (subtract network + broadcast). E.g.
     /26 has 6 host bits → 64 addresses, 62 usable, broadcast at network+63.

- Q: Why does HFT prefer /31 or /30 for point-to-point links, and why does route aggregation help forwarding?
  A: Small subnets shrink the broadcast domain, so fewer hosts share ARP/
     broadcast noise that injects jitter — /31 (RFC 3021) gives exactly the 2
     addresses a p2p link needs with no waste. Supernetting contiguous prefixes
     into one shorter prefix shrinks the routing table, which directly cuts
     route-lookup latency in the forwarding ASIC.

- Q: What are the three requirements to aggregate several subnets into one supernet?
  A: (1) The subnets must be contiguous, (2) their count must be a power of 2,
     and (3) the first subnet's network address must be aligned to (divisible
     by) the aggregate's total size. E.g. four contiguous /24s starting on a
     /22 boundary aggregate to one /22.

## Day 17 — ARP (Address Resolution Protocol)
- Q: What exact problem does ARP solve, and what does a host do if the destination is on another subnet?
  A: The Ethernet frame needs a destination MAC, but the app only knows the
     destination IP — ARP resolves IP → MAC on the local L2 domain. If the
     destination is off-subnet, the host instead ARPs for the default gateway's
     MAC and sends the frame there for the router to forward.

- Q: How does an ARP request differ from a reply in framing and the THA field?
  A: The request is broadcast (dst MAC ff:ff:ff:ff:ff:ff) with THA =
     00:00:00:00:00:00 — "who has TPA?" — so every host sees it but only the
     owner answers. The reply is unicast straight back to the requester's MAC,
     with SHA/SPA carrying the answer.

- Q: Why is gratuitous ARP critical for HFT VIP failover, and how fast is it versus waiting on cache TTL?
  A: A gratuitous ARP announces the sender's own IP (SPA = TPA), forcing every
     host and switch to update their mapping. When a primary trading server
     dies, the backup claims the VIP and sends one gratuitous ARP so traffic
     repoints in <1 ms — far faster than waiting minutes for dynamic ARP entries
     to time out.

- Q: Why is ARP inherently spoofable, and what does "cache warming" prevent?
  A: ARP has no authentication and most OSes accept unsolicited replies, so an
     attacker can poison caches to become a man-in-the-middle (defenses: DAI,
     static entries, VLAN isolation). Cache warming pre-populates ARP entries
     for all critical destinations at startup, eliminating the ~1 ms first-packet
     resolution penalty.

## Day 18 — ICMP (Internet Control Message Protocol)
- Q: What is ICMP's role and why does it embed the original packet's IP header plus 8 bytes?
  A: ICMP is IP's error-reporting and diagnostic layer (IP protocol = 1, not a
     transport protocol) — it reports unreachables, TTL expiry, and frag-needed.
     It echoes the offending packet's IP header + first 8 bytes so the sender can
     match the error to the exact flow (the 8 bytes cover the L4 ports).

- Q: How does traceroute exploit TTL to reveal every hop?
  A: It sends packets with increasing TTL: TTL=1 expires at the first router,
     which returns ICMP Time Exceeded (Type 11) revealing its address; TTL=2 at
     the second; and so on until the destination replies (Echo Reply, or Port
     Unreachable for UDP traceroute). HFT uses it to confirm the shortest path
     and detect hop-adding route changes.

- Q: Which ICMP type/code drives Path MTU Discovery, and what does it carry?
  A: Type 3, Code 4 — "Destination Unreachable: Fragmentation Needed and DF
     Set." A router that can't forward an oversized DF packet drops it and
     returns this message including the next-hop MTU, so the sender can shrink
     packets to fit and retry.

## Day 19 — IP Fragmentation & Reassembly
- Q: Which 4 fields group fragments and place their data, and why is the offset in 8-byte units?
  A: (Source IP, Destination IP, Protocol, Identification) group fragments of
     one original packet; the Fragment Offset positions each fragment's payload.
     The offset is 13 bits, so 8-byte units let it span the full ~65,528-byte
     range and force every fragment (except the last) to 8-byte alignment,
     simplifying reassembly.

- Q: Why do only destination hosts reassemble fragments, never intermediate routers?
  A: (1) Fragments may take different paths, so no single router is guaranteed
     to see them all. (2) Buffering partial packets for millions of flows would
     need enormous router memory. (3) Reassembling only to re-fragment for a
     smaller downstream MTU would waste work. Reassembling at the edge keeps
     routers simple and stateless.

- Q: Explain loss amplification from fragmentation with numbers, and how MF/offset mark the last fragment.
  A: Losing any one fragment forces retransmit of the whole packet: with per-
     packet loss p and N fragments, P(loss) = 1 - (1-p)^N — e.g. 3% loss × 3
     fragments ≈ 8.7%, nearly 3× the base rate. The final fragment has MF=0, and
     its offset + length gives the total original size so the receiver knows when
     it's complete.

## Day 20 — Routing Fundamentals
- Q: What is Longest Prefix Match, and why does the /24 beat the /16 and /8 for the same destination?
  A: When multiple routes match a destination IP, LPM picks the most specific —
     the longest prefix (most network bits). For 10.1.2.100, routes 10.0.0.0/8,
     10.1.0.0/16, and 10.1.2.0/24 all match, but /24 is the most specific so it
     wins; the default 0.0.0.0/0 (prefix 0) always loses to any real match.

- Q: Distinguish administrative distance from metric — which selects what?
  A: AD ranks trustworthiness BETWEEN routing sources (connected=0, static=1,
     eBGP=20, OSPF=110, RIP=120) — lowest AD's route is installed. Metric selects
     the best route WITHIN one protocol (e.g. OSPF cost). The full precedence is:
     LPM first, then AD, then metric, then ECMP.

- Q: Why does HFT use static routing inside the data center, and why is hop count a poor latency metric?
  A: Static routes never change without an admin, so the path — and thus latency
     — is deterministic; dynamic protocols inject jitter during convergence.
     Hop count (RIP) ignores link speed: a 2-hop path over 10G links is vastly
     faster than 2 hops over 1G, so OSPF's bandwidth-based cost better reflects
     real latency and is often hand-tuned.

- Q: Why can a directly connected route give effectively zero routing latency, and how does co-location exploit it?
  A: A directly connected route (AD=0, metric=0, no next hop) means the
     destination is on the same L2 segment — no router forwarding step at all.
     Co-location puts your server on the same switch/subnet as the exchange
     matching engine, so packets reach it with zero routing hops.

## Day 21 — OSPF & BGP
- Q: Contrast link-state and distance-vector routing — what does each router know?
  A: Distance-vector (RIP, EIGRP) shares routing tables with neighbors, so a
     router only knows direction + distance to destinations. Link-state (OSPF,
     IS-IS) floods every router's link info so each builds a complete topology
     map (LSDB) and runs Dijkstra independently. Link-state converges faster and
     avoids count-to-infinity, at the cost of more memory/CPU.

- Q: Why does OSPF use areas and a mandatory Area 0, and how do ABRs limit blast radius?
  A: Areas partition the domain so LSA flooding and SPF recomputation stay local
     — without them every link change re-runs Dijkstra on every router. ABRs
     summarize routes between areas (Type 3 LSAs), shrinking each area's LSDB.
     Area 0 is the backbone that all inter-area traffic must transit.

- Q: What is BGP's AS_PATH used for, and why is BGP called a path-vector (not just distance-vector) protocol?
  A: AS_PATH lists the ASes a route traversed. It's used for loop detection
     (reject any route already containing your own ASN) and path selection
     (shorter AS_PATH preferred). Carrying the whole path — not just a distance —
     is what makes BGP a path-vector protocol and lets it prevent loops between
     independently-run networks.

- Q: OSPF vs BGP — which runs where in an HFT context, and why?
  A: OSPF/IS-IS is the IGP inside a single AS (your data center), chosen for
     fast deterministic convergence (sub-second with BFD). BGP is the only EGP,
     gluing separate ASes together — used for inter-datacenter and exchange
     connectivity, tuned with policy (LOCAL_PREF, MED) to control entry/exit
     points.

## Day 22 — IPv6
- Q: Why was the header checksum removed in IPv6, and how does that help routers?
  A: IPv4's checksum had to be recomputed every hop because TTL changes — pure
     per-packet router work. IPv6 delegates error detection to L2 (Ethernet CRC)
     and L4 (TCP/UDP checksums), so routers do strictly less work per packet,
     shaving a small but consistent amount of forwarding latency.

- Q: Why is the fixed 40-byte IPv6 header faster to process, and where did the options go?
  A: A fixed size lets hardware/NIC/FPGA fast paths jump straight to the payload
     at offset 40 — no header-length field to read, no variable options to scan.
     Optional functionality moved into chained extension headers (linked by Next
     Header), and most packets carry zero of them, so the common path is very
     efficient.

- Q: Why did IPv6 abolish broadcast in favor of multicast, and how does that reduce jitter?
  A: Broadcast forces every host on the segment to interrupt and process a frame
     it may not want; multicast delivers only to hosts that joined the group, so
     uninterested NICs aren't interrupted. Fewer spurious interrupts means more
     predictable latency — the all-nodes group ff02::1 replaces the old
     broadcast.

- Q: How does IPv6 handle packets that are too big, and what does that change versus IPv4?
  A: Routers NEVER fragment in IPv6 — a router facing a too-large packet returns
     ICMPv6 "Packet Too Big," and only the source may fragment (via the Fragment
     extension header). PMTUD is mandatory (min MTU 1280). This removes router-
     side reassembly, an IPv4 source of unpredictable latency.
