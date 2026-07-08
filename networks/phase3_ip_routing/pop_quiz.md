# Pop Quiz — Computer Networks, Phase 3: IP & Routing

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a concept's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech subnetting`

<!-- FORMAT: `## Tech — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Tech` + number. -->

## IPv4 Header & Addressing — `day_15_ipv4_header.py`
1. What is the minimum IPv4 header size, which field encodes the length, and what is that field's range?
2. What is the maximum IPv4 packet size, what field caps it, and what limits it in practice?
3. How does the IPv4 header checksum work, what does it cover, and when must it be recomputed?
4. What does TTL do, and what happens when it reaches 0?
5. DF vs MF flags — and what happens when DF is set and the packet exceeds the next-hop MTU?
6. What replaced the old ToS byte, and what do the DSCP and ECN fields do?
7. Name the IPv4 address classes A–E and the key special/private/multicast ranges.
8. What are the Identification, Flags, and Fragment Offset fields for?
9. Why does IHL exist, and why is it almost always 5 in a low-latency shop?

## Subnetting & CIDR — `day_16_subnetting_cidr.py`
1. What's the formula for usable hosts in a /n, and the two exceptions?
2. From a /24, how many /26 subnets can you make and how many usable hosts each? What's the broadcast of 10.1.1.130/25?
3. How do you compute a network address from an IP, and the broadcast address?
4. What is VLSM, and what's the allocation algorithm?
5. What is supernetting / route aggregation, its three requirements, and why does it matter?
6. What is the magic-number method for finding subnet boundaries?
7. /30 vs /31 for a point-to-point link — the difference and which is preferred?
8. Can two hosts on different subnets communicate without a router? Why or why not?
9. What did CIDR replace, and what problem did it solve?

## ARP — `day_17_arp.py`
1. What problem does ARP solve, and how big is an IPv4-over-Ethernet ARP packet?
2. What happens when a host wants to send to an on-subnet IP not in its ARP cache?
3. ARP request vs reply — which is broadcast, which is unicast, and the opcodes?
4. What is a gratuitous ARP (SPA == TPA), and its main use cases?
5. What is proxy ARP, and why is it considered legacy?
6. How does ARP poisoning work, and what are the defenses?
7. Why are ARP broadcasts a problem in a large Layer-2 domain?
8. If the destination is on a *different* subnet, whose MAC does the host ARP for?

## ICMP — `day_18_icmp.py`
1. What is ICMP's role, what IP protocol number does it use, and does it carry application data?
2. What's the common ICMP header layout, and what typically follows an error message?
3. How does ping measure RTT (which types, and what matches request to reply)?
4. How does traceroute work using TTL and ICMP?
5. What is Path MTU Discovery, which exact ICMP message drives it, and what is the "black hole"?
6. Type 11 Code 0 vs Code 1 — what's the difference?
7. Why is Type 3 Code 4 so important?
8. What breaks if you block ALL ICMP, and what's the best-practice filtering rule?

## IP Fragmentation & Reassembly — `day_19_ip_fragmentation.py`
1. Why does fragmentation happen, and what are a router's two choices for an oversized packet?
2. Which three IPv4 header fields drive fragmentation, and what 4-tuple groups fragments for reassembly?
3. Why is the fragment offset measured in 8-byte units?
4. Who reassembles fragments, and why don't routers do it?
5. What happens if a single fragment is lost, and what is loss amplification?
6. What is the security risk of overlapping fragments (e.g. the Teardrop attack)?
7. How do the DF bit and PMTUD let you avoid fragmentation entirely, and what role do jumbo frames play?
8. How does the receiver learn the total original payload size?

## Routing Fundamentals & Longest-Prefix Match — `day_20_routing_fundamentals.py`
1. What does a routing-table entry contain?
2. How does Longest Prefix Match work, and why is the longest prefix chosen?
3. What is the default route 0.0.0.0/0, and where does it rank under LPM?
4. Administrative Distance vs metric — what's the difference?
5. What are directly-connected routes, and what AD/metric do they get?
6. Static vs dynamic routing — the trade-off, and which do trading networks prefer inside the DC?
7. RIP hop-count vs OSPF cost as a metric — why is hop count a poor choice for latency?
8. What is ECMP, how does it distribute traffic, and why per-flow hashing instead of per-packet round-robin?
9. When several routes match, what's the tiebreak order to pick the installed route?

## OSPF & BGP — `day_21_ospf_bgp.py`
1. IGP vs EGP — the distinction and an example of each?
2. Link-state vs distance-vector routing — the core difference?
3. How does OSPF work (LSDB, Dijkstra/SPF, areas, and the role of Area 0)?
4. What is the BGP path-selection order (top few steps)?
5. What are the two functions of AS_PATH, and what is AS-path prepending for?
6. Why does BGP converge so slowly (minutes) compared to OSPF (sub-second)?
7. eBGP vs iBGP — and their administrative distances?
8. What is BGP hijacking, and how is it defended against?

## IPv6 — `day_22_ipv6.py`
1. How large is an IPv6 address, and what are the compression rules (leading zeros and `::`)?
2. How big is the IPv6 header, how many fields, and what was removed relative to IPv4?
3. Why did IPv6 drop the header checksum?
4. Name the key IPv6 prefixes (loopback, link-local, multicast, global unicast) — and what replaced broadcast?
5. What are extension headers and how do they chain?
6. How does fragmentation work in IPv6, who does it, and what's the minimum MTU?
7. How does NDP replace ARP (which messages, and solicited-node multicast)?
8. What is SLAAC, and how does EUI-64 build an interface ID from a MAC?
9. What are the three IPv4→IPv6 transition mechanisms, and their trade-offs?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## IPv4 Header & Addressing
1. Minimum 20 bytes. The IHL (Internet Header Length) field encodes length in 32-bit words; range 5 (20 bytes) to 15 (60 bytes) — so options can add up to 40 bytes.
2. Max 65,535 bytes, capped by the 16-bit Total Length field. In practice the Ethernet MTU limits it to 1500 (or 9000 with jumbo frames), so real packets are far smaller.
3. It's the 16-bit one's-complement of the one's-complement sum of all 16-bit header words. It covers the header ONLY (not payload), and must be recomputed at every hop because TTL changes each hop. Modern NICs offload it to hardware.
4. TTL is decremented by 1 at each router hop to prevent routing loops. At 0 the packet is dropped and the router sends back ICMP Time Exceeded (Type 11). It's also used to scope multicast (TTL=1 link-local, TTL=16 site).
5. DF = Don't Fragment, MF = More Fragments (set on all but the last fragment). If DF is set and the packet exceeds the next-hop MTU, the router drops it and returns ICMP Fragmentation Needed (Type 3, Code 4) with the next-hop MTU — the basis of PMTUD. If that ICMP is blocked, packets silently vanish (black hole).
6. DSCP (6 bits) + ECN (2 bits) replaced the ToS byte (RFC 2474). DSCP marks traffic class for QoS priority queues (e.g. EF=46 for market data, AF41=34 for orders, CS0=0 best-effort); ECN signals congestion (11 = Congestion Experienced) without dropping.
7. A: 1–126.x (/8), B: 128–191.x (/16), C: 192–223.x (/24), D: 224–239.x (multicast), E: 240–255 (reserved). Specials: 127.0.0.1 loopback, 0.0.0.0 unspecified, 255.255.255.255 broadcast, 169.254/16 link-local; private ranges 10/8, 172.16/12, 192.168/16.
8. Identification tags all fragments of one original packet with the same value so the destination can group them; Flags (DF/MF) control fragmentation; Fragment Offset (in 8-byte units) positions each fragment's payload within the reassembled datagram.
9. IHL is needed because the header is variable-length once options are present — the receiver must know where the payload starts. It's kept at 5 (no options) because options force routers off the fast path, adding latency.

## Subnetting & CIDR
1. Usable hosts = 2^(32−prefix) − 2 (subtract network + broadcast addresses). Exceptions: /31 gives 2 usable (RFC 3021, no net/broadcast on a p2p link) and /32 gives 1 (host route).
2. A /24 has 8 host bits; a /26 borrows 2, giving 2² = 4 subnets, each with 2⁶ − 2 = 62 usable hosts. For 10.1.1.130/25: mask 255.255.255.128, network 10.1.1.128, broadcast 10.1.1.255.
3. Network address = IP AND mask. Broadcast = network OR (inverse mask) — i.e. set all host bits to 1.
4. Variable-Length Subnet Masking: different subnets in the same space get different prefix lengths so you right-size each. Algorithm: sort requirements largest-first, then allocate sequentially, each subnet aligned to its own block boundary.
5. Supernetting (route aggregation) combines multiple contiguous smaller prefixes into one shorter prefix (e.g. four /24s → one /22). Requirements: contiguous, power-of-2 count, and the first network aligned to the aggregate boundary. It shrinks routing tables → faster TCAM/LPM lookups and less BGP churn.
6. For the "interesting" mask octet value M, the magic number = 256 − M; subnet boundaries fall at multiples of that in that octet (e.g. /26 → 256 − 192 = 64 → .0, .64, .128, .192).
7. /30 gives 4 addresses (2 usable) but wastes a network + broadcast address; /31 (RFC 3021) gives 2 addresses, both usable, with no broadcast on a two-device link. /31 is preferred for switch-to-server point-to-point links.
8. No. When a host ANDs the destination with its subnet mask and finds it's on a different subnet, it must send to its default gateway (a router) — L3 routing is required even if both hosts share the same physical wire.
9. CIDR (RFC 4632) replaced classful addressing, decoupling prefix length from address class. Classful wasted huge blocks (a company needing 300 hosts got a whole /16), rapidly exhausting IPv4; CIDR allows arbitrary prefix boundaries.

## ARP
1. ARP resolves a known Layer-3 IP address to the Layer-2 MAC address needed to actually put a frame on the wire. The packet is 28 bytes for IPv4 over Ethernet.
2. The host broadcasts an ARP request (Ethernet dst ff:ff:ff:ff:ff:ff) — "Who has <IP>? Tell <my IP>." Every host on the segment receives it; only the owner replies with a unicast ARP reply carrying its MAC, which the sender then caches. This adds ~0.5–1 ms to the first packet.
3. Request is broadcast (opcode 1) with target MAC all-zeros; reply is unicast back to the requester (opcode 2) and carries the answer in SHA/SPA.
4. A gratuitous ARP is one where the sender queries its OWN IP (SPA == TPA), broadcast to the segment. Uses: IP-conflict detection, forcing everyone to refresh their cache after a MAC change, and VIP failover — a backup server sends a gratuitous ARP to instantly claim the VIP (microseconds vs waiting for cache TTLs).
5. Proxy ARP is when a router answers ARP requests on behalf of hosts on a different subnet, replying with its own MAC so traffic routes through it. It's legacy because it breaks subnet boundaries, increases broadcast traffic, and complicates troubleshooting.
6. ARP has no authentication, so an attacker sends unsolicited replies telling the victim that the gateway's IP maps to the attacker's MAC (and vice versa) — man-in-the-middle. Defenses: Dynamic ARP Inspection (DAI validating against DHCP snooping), static ARP entries, 802.1X port security, and VLAN segmentation.
7. ARP requests are broadcast to EVERY host in the L2 domain, and every host must process each one up the stack. In a large flat network this "ARP storm" consumes bandwidth/CPU and causes jitter. Mitigate with smaller broadcast domains (VLANs, /30-/31 subnets, EVPN/VXLAN ARP suppression).
8. It ARPs for its default gateway's MAC (not the remote host's); the router then forwards the packet onward.

## ICMP
1. ICMP is IP's error-reporting and diagnostic protocol, carried directly in IP with protocol number 1. It carries no application data — only control/diagnostic info (ping, traceroute, PMTUD). Error messages usually include the original IP header + first 8 bytes so the sender can identify the flow.
2. A common 8-byte header: Type (1B), Code (1B), Checksum (2B), then a 4-byte type-specific field (e.g. Identifier+Sequence for echo, or Unused+Next-Hop MTU for Type 3 Code 4). The checksum uses the same one's-complement algorithm as IP.
3. Ping sends Echo Request (Type 8), the destination swaps to Echo Reply (Type 0) copying the Identifier and Sequence number; the sender matches reply to request by id/seq and computes RTT = t_reply − t_request.
4. Traceroute sends packets with incrementing TTL starting at 1. Each router that decrements TTL to 0 drops the packet and returns ICMP Time Exceeded (Type 11, Code 0), revealing that hop. When TTL is large enough to reach the destination, it replies with Echo Reply (or Port Unreachable for UDP traceroute). 3 probes per hop give per-hop latency.
5. PMTUD finds the largest packet that traverses the path without fragmentation: the sender sets DF=1; a router that can't forward drops it and returns ICMP Type 3 Code 4 ("Fragmentation Needed") with the next-hop MTU; the sender shrinks and retries. If that ICMP is blocked, the sender never learns and large packets silently disappear — a "PMTUD black hole."
6. Type 11 Code 0 = TTL expired in transit (a router dropped it; this is what traceroute uses). Code 1 = fragment reassembly time exceeded (the destination got some but not all fragments before the timer expired — indicates loss).
7. Type 3 Code 4 ("Fragmentation Needed and DF Set") is the foundation of Path MTU Discovery — it carries the next-hop MTU. Without it the sender can't learn the path MTU, and large DF packets are silently dropped, especially where 1500B and 9000B MTU links mix.
8. Blocking all ICMP breaks PMTUD (silent black holes), ping, traceroute, and Destination Unreachable delivery (apps hang). Best practice is selective filtering — always allow Type 3 (especially Code 4) and Type 11.

## IP Fragmentation & Reassembly
1. Every link has an MTU (Ethernet 1500). When a router gets a packet larger than the outgoing MTU it must either (a) fragment it into MTU-sized pieces, or (b) if DF is set, drop it and send ICMP Fragmentation Needed back to the sender.
2. Identification, Flags (DF/MF), and Fragment Offset. Fragments are grouped by the 4-tuple (Source IP, Destination IP, Protocol, Identification).
3. With only 13 bits, byte-level offsets would max out at 8191 bytes — far below the 65,535-byte packet limit. 8-byte units extend the range to 65,528 bytes and force all fragment payloads (except the last) to be multiples of 8, simplifying reassembly buffers.
4. Only the destination host reassembles. Routers don't because (a) fragments may take different paths so no single router sees them all, (b) buffering partial packets for millions of flows needs huge memory, and (c) re-fragmenting downstream would waste the effort.
5. If any fragment is lost, the entire original packet is lost — the destination discards all received fragments after the reassembly timeout, and the transport layer retransmits everything. Loss amplification: with N fragments the packet-loss probability grows to 1 − (1−p)^N (e.g. 3% × 3 fragments ≈ 8.7%).
6. Attackers craft fragments with overlapping offsets; different OSes resolve overlaps differently (first-wins vs last-wins vs drop), enabling firewall/IDS evasion. The Teardrop attack (1997) used crafted overlaps to trigger an integer underflow in reassembly code and crash Windows.
7. The sender sets DF=1 and runs PMTUD to learn the smallest path MTU, then sizes every packet to fit — no fragmentation ever occurs. Jumbo frames (MTU 9000) let large packets fit unfragmented within a co-lo, but only work if every link on the path supports them.
8. The last fragment has MF=0; its Fragment Offset + payload length gives the total original payload size, so the receiver knows when it has all the bytes.

## Routing Fundamentals & Longest-Prefix Match
1. Destination network, netmask/prefix length, next-hop IP (or "Direct"), outgoing interface, metric (cost), and administrative distance (source trustworthiness).
2. LPM ANDs the destination IP with each entry's mask and checks whether the result equals that entry's network address; among all matches it picks the entry with the longest prefix (most specific mask). The longest prefix represents the most precise knowledge of where to send the packet — a /24 beats a /16 beats a /8.
3. The catch-all "gateway of last resort" (prefix length 0) that matches every destination. Because its prefix is 0, under LPM it always loses to any more specific matching route.
4. AD ranks trustworthiness BETWEEN routing sources/protocols (Connected=0, Static=1, eBGP=20, OSPF=110, RIP=120); metric ranks routes WITHIN the same protocol. AD is compared first, then metric.
5. Auto-added when an interface gets an IP and comes up (e.g. 192.168.1.0/24 via eth0). They have AD=0 (most trusted) and metric=0 (no cost), no next hop needed — the destination is on the same L2 segment.
6. Static: manually configured, zero protocol overhead, deterministic path, but no auto-failover. Dynamic: learned via protocols (OSPF/BGP), adapts to topology changes, but adds overhead and convergence jitter. Trading networks prefer static inside the DC for deterministic latency; BGP handles inter-DC.
7. RIP's hop count ignores link speed, so a 2-hop path over 1G links looks equal to a 2-hop path over 10G links — it may route over the slow path. OSPF's bandwidth-inverse cost prefers faster links, better reflecting latency.
8. ECMP load-balances across multiple equal-cost paths (same prefix, AD, and metric). It hashes a per-flow 5-tuple (src/dst IP, src/dst port, protocol) so all packets of a connection follow one path — preventing reordering — while different flows spread across paths. Per-packet round-robin is avoided because it reorders packets within a flow, triggering dup-ACKs and retransmissions.
9. Longest prefix first, then lowest AD, then lowest metric; if multiple routes tie on all three, they're installed as ECMP and load-balanced.

## OSPF & BGP
1. IGP (Interior Gateway Protocol) runs WITHIN one Autonomous System — e.g. OSPF, IS-IS, RIP. EGP (Exterior Gateway Protocol) runs BETWEEN Autonomous Systems — BGP is the only one in use. IGP finds best paths inside your network; EGP exchanges reachability between independently-run networks.
2. Distance-vector (RIP, EIGRP) shares routing tables with neighbors — each router knows only direction + distance. Link-state (OSPF, IS-IS) floods the full topology to all routers, so each has a complete map and independently runs Dijkstra. Link-state converges faster and avoids count-to-infinity but uses more CPU/memory.
3. Every router floods Router LSAs describing its links; all routers in an area converge to an identical Link-State Database (LSDB), then each runs Dijkstra's SPF to build its own shortest-path tree. Areas partition the domain to limit flooding and SPF scope; Area 0 (the backbone) is mandatory and all inter-area traffic must transit it (via ABRs).
4. 1) Highest LOCAL_PREF, 2) Shortest AS_PATH, 3) Lowest ORIGIN (IGP<EGP<Incomplete), 4) Lowest MED, 5) eBGP over iBGP, 6) Lowest IGP metric to next hop (hot-potato), 7) Lowest Router ID. LOCAL_PREF is the most powerful knob since it's evaluated first and set locally.
5. (a) Loop detection — a router rejects any route whose AS_PATH already contains its own ASN. (b) Path preference — shorter AS_PATH is preferred. Prepending adds your own ASN multiple times to make a path look longer, deprioritizing a backup link without fully withdrawing it.
6. Three reasons: the MRAI timer (30s default) serializes advertisements; path exploration makes BGP try all alternative paths before declaring a destination unreachable; and per-AS policy processing creates cascading update waves. OSPF avoids all this by flooding raw topology and computing paths locally.
7. eBGP is between routers in DIFFERENT ASes; iBGP is between routers in the SAME AS. AD: eBGP = 20, iBGP = 200.
8. BGP hijacking is when an AS announces prefixes it doesn't own (often a more-specific prefix or shorter AS_PATH) to divert traffic. Defenses: RPKI (cryptographically signs prefix-to-ASN bindings) with Route Origin Validation (ROV) to reject invalid announcements; BGPsec validates the full AS_PATH.

## IPv6
1. 128 bits (16 bytes), written as 8 groups of 4 hex digits. Compression: omit leading zeros in each group, and replace ONE run of consecutive all-zero groups with `::` (only one `::` allowed to avoid ambiguity).
2. Always 40 bytes, exactly 8 fields. Removed vs IPv4: IHL (fixed size), Identification/Flags/Fragment Offset (no router fragmentation), Header Checksum, and Options (replaced by extension headers). Added the 20-bit Flow Label.
3. IPv4's checksum had to be recomputed at every hop (because TTL changes), wasting router CPU. IPv6 delegates integrity to the link layer (Ethernet CRC) and transport layer (TCP/UDP checksums), so routers just decrement the hop limit — lower per-hop latency.
4. ::1 loopback, :: unspecified, fe80::/10 link-local, fc00::/7 unique-local (private), 2000::/3 global unicast, ff00::/8 multicast. IPv6 has NO broadcast — multicast (e.g. all-nodes ff02::1) replaces it, so uninterested hosts aren't interrupted.
5. Extension headers hold all optional functionality, chained via each header's Next Header field (Hop-by-Hop, Routing, Fragment, Destination Options, etc.). Each is processed only by its intended consumer; most packets have zero extension headers so the fast path (Next Header → TCP/UDP) is efficient.
6. Routers NEVER fragment in IPv6 — if a packet is too big a router returns ICMPv6 "Packet Too Big." Only the source fragments (via the Fragment extension header). PMTUD is mandatory and the minimum MTU is 1280 bytes.
7. NDP (ICMPv6-based) replaces ARP using Neighbor Solicitation (Type 135) and Neighbor Advertisement (Type 136). Instead of broadcasting, it sends the NS to the target's solicited-node multicast address (ff02::1:ffXX:XXXX from the last 24 bits), so only hosts with matching low bits process it. NDP also adds Duplicate Address Detection and Neighbor Unreachability Detection.
8. SLAAC lets a host auto-configure a global address with no DHCP: it forms a link-local address, does DAD, sends a Router Solicitation, gets a Router Advertisement with the prefix, and combines prefix + self-generated interface ID. EUI-64 builds that ID from the 48-bit MAC by splitting it in half, inserting FF:FE in the middle, and flipping the U/L bit (bit 1 of byte 0).
9. Dual-stack (run both protocols — simplest, but doubles routing state); tunneling (encapsulate IPv6 in IPv4 to cross legacy networks — adds encap latency); translation NAT64/DNS64 (convert at the edge — adds state/complexity). Dual-stack is preferred for HFT to avoid encapsulation/translation latency.
