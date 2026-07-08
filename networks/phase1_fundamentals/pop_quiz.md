# Pop Quiz — Computer Networks, Phase 1: Fundamentals

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a concept's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech encapsulation`

<!-- FORMAT: `## Concept — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Concept` + number. -->

## OSI vs TCP/IP Models — `day_01_layered_models.py`
1. Name the 7 OSI layers top-to-bottom, and the PDU name at each.
2. How does the 4-layer TCP/IP model map onto OSI's 7 layers?
3. Why does the real-world TCP/IP model have only 4 layers instead of 7?
4. Walk encapsulation from application data down to bits: what does each layer add, and what's the resulting PDU called?
5. What is the minimum protocol overhead of a TCP/IP/Ethernet frame, and what's the total on-the-wire overhead including preamble and IFG?
6. On a 1500-byte MTU, what is the TCP payload capacity (MSS) and how do you get it?
7. What is a PDU, and why do the names change at each layer?
8. How does kernel bypass (DPDK, OpenOnload) relate to the layered model?

## PDUs, Frames & Encapsulation — `day_02_pdus_frames_packets.py`
1. Define frame vs packet vs segment vs datagram by layer.
2. What are the minimum and maximum standard Ethernet frame sizes, and what happens to a payload smaller than 46 bytes?
3. What does the Ethernet FCS cover, how is it computed, and what happens on a mismatch?
4. What is the MSS on standard Ethernet, and how does it change with TCP timestamps?
5. Walk IP fragmentation of a 4000-byte payload over a 1500-byte MTU: how many fragments, and why is the fragment offset field in units of 8 bytes?
6. Why do HFT firms avoid IP fragmentation, and what do they set to prevent it?
7. What happens when a packet with the DF flag set exceeds a link's MTU?
8. How is a multicast MAC derived from an IPv4 multicast group IP, and what problem does the derivation create?
9. Name a few IPv4 header fields that matter for HFT and their purpose.

## Physical Layer & Propagation — `day_03_physical_layer.py`
1. What is the propagation-delay formula, and what sets the signal speed in fiber vs copper vs microwave?
2. Why is microwave ~32% faster than fiber? Give the approximate speeds.
3. Single-mode vs multi-mode fiber: the difference, the distances, and what limits MMF distance?
4. What is the refractive index of standard silica fiber, and what fraction of c does light travel at in it?
5. Compute the theoretical minimum one-way latency between Chicago (Aurora) and NY (Mahwah), ~1145 km geodesic.
6. What is hollow-core fiber and why does HFT care about it?
7. Why use DAC twinax for very short links instead of SFP+ transceivers with fiber?
8. Name the three fiber wavelength windows and say which is used for long-haul and why.

## Bandwidth, Latency & Throughput — `day_04_bandwidth_latency_throughput.py`
1. Name the four delay components and what each depends on.
2. Which delay dominates inside a data center, and which dominates on a WAN?
3. Order and define bandwidth vs throughput vs goodput.
4. What is the Bandwidth-Delay Product (BDP), and why does it matter for TCP?
5. Why is the default 64 KB TCP window catastrophic on a 10 Gbps cross-country link, and what's the fix?
6. State Little's Law and explain its connection to BDP.
7. Why does queuing delay explode near 100% utilization, and what utilization do HFT firms target? Give the M/M/1 queue lengths at 50%, 90%, 99%.
8. What is transmission (serialization) delay, and why does packet size still matter even at 100 Gbps?
9. How does packet loss destroy TCP throughput (Mathis formula)?

## Network Topologies — `day_05_network_topologies.py`
1. Why did leaf-spine replace the traditional 3-tier tree in data centers?
2. In leaf-spine, how many hops between hosts on different leaves, and why does hop uniformity matter for HFT?
3. What is bisection bandwidth, and why does full bisection bandwidth matter?
4. What is oversubscription, how do you calculate it, and what ratio is acceptable for HFT?
5. How does ECMP work in a leaf-spine network, and what happens when a spine fails?
6. Full mesh: link count, hop count, and why it doesn't scale.
7. How does a fat-tree differ from leaf-spine?
8. Why does a ring topology have terrible bisection bandwidth?

## Addressing & ARP — `day_06_addressing_fundamentals.py`
1. Name the three layers of addressing and what each does; what is the 5-tuple used for?
2. What does ARP do and why is it needed?
3. Why is ARP a security risk, and name the mitigations.
4. What is the "ARP penalty," and why do HFT firms use static ARP entries?
5. How does a host decide whether a destination is on the local network or needs the gateway?
6. Describe MAC address structure (OUI vs NIC), and the unicast/multicast and global/local bits.
7. What is gratuitous ARP and what are its legitimate uses?
8. What is an ephemeral port, and why does it matter for ECMP?
9. Split a /24 into /26s: how many subnets, and how many usable hosts each?

## Packet Analysis & Capture — `day_07_packet_analysis.py`
1. How does BPF work, and why does in-kernel filtering matter for capture performance?
2. Capture filters vs display filters: the key difference, and the HFT rule.
3. How do you identify a retransmission in a packet capture?
4. How does TCP stream reassembly handle out-of-order segments, duplicates, and gaps?
5. What is promiscuous mode, and why is it often useless on a switched network?
6. What is the pcap magic number for, and how does it reveal byte order?
7. What are the limitations of software packet capture in HFT, and the hardware alternatives?
8. In a healthy HFT network, what commonly causes out-of-order delivery?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## OSI vs TCP/IP Models
1. 7 Application, 6 Presentation, 5 Session, 4 Transport, 3 Network, 2 Data
   Link, 1 Physical. PDUs: Data (L5-7), Segment/Datagram (L4), Packet (L3),
   Frame (L2), Bits (L1).
2. TCP/IP Application = OSI 5+6+7; TCP/IP Transport = OSI 4; TCP/IP
   Internet = OSI 3; TCP/IP Network Access/Link = OSI 1+2.
3. OSI is a theoretical reference model built for completeness; TCP/IP is the
   pragmatic model that actually runs on the wire. In practice L5-7 are often
   inseparable (HTTP handles session/presentation/application concerns) and
   L1-2 are handled together by the link technology, so they collapse.
4. App Data → Transport adds TCP header = Segment → Network adds IP header =
   Packet → Data Link adds Ethernet header + FCS trailer = Frame → Physical
   sends it as Bits on the wire. Each layer's PDU becomes the payload of the
   layer below.
5. 58 bytes minimum in protocol headers (14 Ethernet + 4 FCS + 20 IP + 20
   TCP). On the wire, add 8 (preamble+SFD) + 12 (IFG) = 78 bytes total wire
   overhead per TCP segment.
6. MSS = MTU − IP header − TCP header = 1500 − 20 − 20 = 1460 bytes (with no
   options).
7. PDU = Protocol Data Unit, the unit of data a protocol operates on at its
   layer. Names change because each layer treats the data differently and
   "owns" its own unit: transport owns segments, network owns packets, data
   link owns frames — a segment becomes the payload inside a packet.
8. Kernel bypass moves L2-L4 processing out of the kernel into userspace; the
   NIC delivers raw frames directly to the application via shared memory,
   skipping the kernel stack. The app must then do decapsulation itself,
   eliminating context switches and cutting stack latency from us to ns.

## PDUs, Frames & Encapsulation
1. Frame = L2 PDU (Ethernet header + payload + FCS). Packet = L3 PDU (IP
   header + payload). Segment = L4 TCP PDU (TCP header + payload). Datagram =
   L4 UDP PDU (UDP header + payload). Each wraps the PDU above as its payload.
2. Minimum 64 bytes, maximum 1518 bytes (standard MTU 1500). A payload under
   46 bytes is padded with zeros to reach the 46-byte minimum payload (so the
   frame hits 64 bytes); the receiver uses the upper-layer length field (e.g.
   IP total length) to find where real data ends.
3. FCS is a 4-byte CRC-32 over Dst MAC + Src MAC + EtherType + payload
   (everything except preamble/SFD and the FCS itself). Computed by the
   sending NIC, verified by the receiver. On mismatch the frame is silently
   dropped — Ethernet has no L2 retransmission; that's TCP's job.
4. MSS = 1500 − 20 (IP) − 20 (TCP) = 1460 bytes. With the TCP timestamps
   option (~12 bytes), effective MSS drops to ~1448 bytes.
5. Max fragment payload = 1500 − 20 (IP hdr) = 1480, rounded down to a
   multiple of 8 (already 1480). 4000 → 1480 + 1480 + 1040 = 3 fragments,
   each with its own 20-byte IP header. Offsets are in 8-byte units to fit the
   13-bit fragment-offset field (1480/8 = 185 for the second fragment).
6. Fragmentation adds latency (receiver waits for all fragments), amplifies
   loss (one lost fragment kills the whole datagram), burns CPU on reassembly,
   and can cause reordering. HFT sets the DF (Don't Fragment) flag, uses Path
   MTU Discovery, and sizes messages to fit within one packet.
7. The router at the MTU boundary drops it and sends back ICMP Type 3 Code 4
   ("Destination Unreachable: Fragmentation Needed and DF Set"), including the
   next-hop MTU. The sender then reduces packet size (Path MTU Discovery).
8. Take the low 23 bits of the multicast IP and prepend 01:00:5E (with the
   top bit of the 4th octet forced to 0). Because 28 bits of group address map
   into 23 bits of MAC, 32 different IP multicast groups collide onto the same
   MAC — so IGMP snooping at the switch is needed to avoid flooding.
9. DSCP (QoS marking, e.g. Expedited Forwarding for low latency), TTL (hop
   limit, prevents loops), DF flag (prevents fragmentation), Protocol
   (identifies L4: 6=TCP, 17=UDP), Total Length.

## Physical Layer & Propagation
1. propagation_delay = distance / signal_speed. Speed = c/n for fiber (n≈1.468
   → ~204,000 km/s), c × velocity-factor for copper (VF≈0.66 → ~198,000 km/s),
   and ≈c for microwave through air (~299,700 km/s).
2. Light in silica fiber travels at only ~68% of c (n≈1.468), while microwave
   through air travels at ~99.97% of c. Fiber ≈204,000 km/s vs microwave
   ≈299,700 km/s — about a 32% speed advantage for microwave.
3. MMF has a wide core (50/62.5 um) so multiple light modes travel different
   path lengths → modal dispersion limits distance (~300-550 m at 10G, OM3/OM4,
   850 nm, cheap VCSELs). SMF has an 8-10 um core carrying a single mode → no
   modal dispersion, reaching 10-80+ km (1310/1550 nm, pricier DFB/EML lasers).
   Modal dispersion is what caps MMF distance.
4. n ≈ 1.468, giving ~204,190 km/s — about 68% of the vacuum speed of light.
5. 1145 km / 299,792 km/s ≈ 3.82 ms one-way. (Microwave achieves ~3.9-4.0 ms;
   fiber routes are longer, ~6.5-8.0 ms.)
6. Hollow-core fiber guides light through an air-filled core, so n ≈ 1.003 vs
   1.468 for solid glass. Light travels ~47% faster — approaching microwave
   latency but with fiber's 100+ Gbps bandwidth. HFT firms pursue it to cut
   latency on latency-critical financial links.
7. DAC (Direct Attach Copper) twinax bypasses the optical transceiver
   entirely, saving ~100-200 ns of transceiver latency per link. Worth it for
   short (<7 m) switch-to-NIC or intra-rack connections.
8. 850 nm (MMF, short reach, high loss), 1310 nm (SMF, metro, medium loss),
   1550 nm (SMF, long-haul, lowest loss ~0.2 dB/km). 1550 nm is used for
   long-haul because it has the lowest attenuation in silica and EDFA
   amplifiers plus DWDM work in that C-band.

## Bandwidth, Latency & Throughput
1. Propagation (distance/speed), Transmission/serialization (packet_size/link
   rate), Queuing (buffer wait, load-dependent), Processing (header lookup/
   switching, ~ns-us).
2. In a data center (short distances) transmission and queuing dominate; on a
   WAN, propagation delay dominates — often >99% (e.g. 5 ms prop vs 1.2 us
   serialization over 1000 km).
3. goodput ≤ throughput ≤ bandwidth. Bandwidth = physical link capacity;
   throughput = data actually delivered (includes all protocol headers/retx);
   goodput = useful application data only (excludes headers, ACKs, retx).
4. BDP = bandwidth × RTT = the amount of data that can be "in flight" before
   the first ACK returns. TCP must keep at least BDP bytes in flight (window ≥
   BDP) to fully use the link; if the window is smaller, the link is idle.
5. On a 10 Gbps / ~20 ms RTT link, BDP ≈ 25 MB but a 64 KB window caps
   throughput at 64K×8/RTT ≈ tens of Mbps (<1% utilization) — the sender runs
   dry waiting for ACKs. Fix: enable TCP window scaling (RFC 7323).
6. L = λ × W (items in system = arrival rate × time in system). BDP is Little's
   Law applied to a network pipe: L → data in flight (BDP), λ → throughput,
   W → RTT, so BDP = throughput × RTT.
7. For M/M/1, L = ρ/(1−ρ), so queue length grows without bound as ρ→1: at 50%
   L=1, at 90% L=9, at 99% L=99. HFT firms keep utilization low (<30%) to
   minimize queuing delay and tail-latency variance.
8. Transmission delay = packet_size×8 / link_rate — the time to push all bits
   onto the wire. At 100 Gbps a 1500-byte frame still takes ~120 ns, and 10
   packets queued ahead of you is ~1.2 us of pure serialization; it also sets
   how long ahead-of-you traffic blocks yours.
9. Mathis: throughput ≈ MSS/(RTT × sqrt(loss)). Even 0.1% loss on a 20 ms RTT
   10G link caps TCP at ~1.7 Gbps — because TCP halves its window on every loss.
   This is why HFT uses UDP or custom reliable protocols that don't back off.

## Network Topologies
1. The 3-tier tree has variable hop counts (2-6) and oversubscription at the
   aggregation/core, creating unpredictable latency and poor east-west
   (server-to-server) performance. Leaf-spine gives uniform hop counts, full
   bisection bandwidth, and scales horizontally with commodity switches.
2. Exactly 3 hops (leaf → spine → leaf) for hosts on different leaves, 1 hop on
   the same leaf. Uniform hops mean uniform latency and low jitter — essential
   when matching engines, feed handlers, and order routers must all talk with
   minimal variance.
3. Bisection bandwidth = the minimum bandwidth across any cut splitting the
   network into two equal halves. Full bisection bandwidth means any half can
   talk to the other half at full line rate simultaneously — no bandwidth
   bottleneck regardless of traffic pattern (critical during market-data storms).
4. Oversubscription = total downlink (host) bandwidth / total uplink bandwidth,
   e.g. (host_ports × host_speed) / (uplink_ports × uplink_speed). 1:1
   (non-blocking) is ideal for HFT, 2:1 sometimes acceptable, >3:1 risks tail
   latency under bursts.
5. Every leaf reaches every other leaf via any spine — all equal-cost paths.
   The leaf hashes the flow's 5-tuple to pick a spine, spreading load. A spine
   failure removes one path; traffic redistributes across the remaining spines
   — graceful degradation (lost bandwidth, not connectivity).
6. Full mesh: N(N−1)/2 links, always 1 hop, maximum redundancy — but O(N²)
   cabling makes it unscalable beyond ~10-20 nodes. Used for small core-switch
   interconnects, not for hundreds of servers.
7. Fat-tree is a 3-stage folded Clos (edge/aggregation/core) organized into
   pods, scaling to k³/4 hosts. Leaf-spine is a simplified 2-stage Clos (leaf,
   spine). Both give full bisection bandwidth; leaf-spine is simpler to deploy,
   fat-tree scales to more hosts with more complex routing.
8. Any bisection of a ring cuts exactly 2 links, so total cross-sectional
   bandwidth is just 2 × link speed regardless of node count — a severe
   bottleneck.

## Addressing & ARP
1. MAC (L2, local delivery on the segment), IP (L3, routing between networks),
   Port (L4, application multiplexing). The 5-tuple (src IP, src port, dst IP,
   dst port, protocol) uniquely identifies a flow and is what ECMP hashes on.
2. ARP resolves an IPv4 address to a MAC address on the local link. It's needed
   because Ethernet frames require a destination MAC, but the application only
   knows the destination IP.
3. ARP has no authentication — any host can send unsolicited (gratuitous) ARP
   replies claiming any IP, enabling ARP spoofing/poisoning (man-in-the-middle)
   or CAM-table flooding. Mitigations: Dynamic ARP Inspection (DAI), static ARP
   entries, 802.1X port authentication, and VLAN segmentation.
4. A cold/empty ARP cache means the first packet to a new destination triggers
   an ARP request broadcast and waits ~0.5-2 ms for the reply — 100-400x an
   HFT firm's entire microsecond latency budget. Static ARP entries never
   expire, eliminating this jitter (and blocking spoofing).
5. It ANDs the destination IP with its own subnet mask; if the result equals
   its own network address the destination is local → ARP for it directly.
   Otherwise it ARPs for the default gateway's MAC and sends the frame there.
6. 48 bits = first 3 bytes OUI (vendor, IEEE-assigned) + last 3 bytes NIC-
   specific. In byte 0: bit 0 (LSB) = 0 unicast / 1 multicast; bit 1 = 0
   globally unique (BIA) / 1 locally administered. FF:FF:FF:FF:FF:FF =
   broadcast.
7. Gratuitous ARP is an ARP reply sent without a request (or a request for the
   sender's own IP). Legitimate uses: VRRP/IP failover (announce new owner of a
   VIP), duplicate-IP detection, and MAC-change notification after a NIC swap.
   HFT uses it for fast failover of trading IPs.
8. An ephemeral port is a temporary OS-assigned source port (typically
   49152-65535) for outgoing connections. Because ECMP hashes the 5-tuple,
   different ephemeral ports send flows to different spines — providing load
   balancing (and firms sometimes pin ports to control the path).
9. A /24 split into /26s = 4 subnets (2 extra prefix bits → 2²), each /26 =
   64 addresses − 2 (network + broadcast) = 62 usable hosts.

## Packet Analysis & Capture
1. BPF is a bytecode VM in the kernel. A filter like "tcp port 80" compiles to
   BPF bytecode the kernel runs on every packet; only matching packets are
   copied to the userspace capture buffer. This avoids the expensive
   kernel-to-userspace copy for irrelevant traffic — the difference between
   capturing at line rate and dropping packets on a busy link.
2. Capture filters (BPF, in-kernel, during capture) permanently discard
   non-matching packets — you can never recover them. Display filters
   (Wireshark, post-capture) just hide packets and are reversible. HFT rule:
   capture everything and filter in post-analysis, because you never know which
   packet explains a latency spike or missing fill.
3. A retransmission is a segment with the same (connection 4-tuple, sequence
   number, length) as a previously seen segment. Distinguish from out-of-order
   by timing: a quick duplicate is likely reordering; one arriving after ~RTO
   is a true retransmit.
4. The receiver keeps a reassembly buffer indexed by sequence number and tracks
   the "left edge" (next expected byte). Segments are placed at their correct
   position regardless of arrival order; duplicates (already-received ranges)
   are discarded; a gap blocks delivery of everything after it until filled.
   SACK tells the sender exactly which pieces to retransmit.
5. Promiscuous mode makes the NIC pass ALL frames to the kernel, not just those
   addressed to its MAC. On a switched network it's often useless because the
   switch only forwards your own unicast + broadcast/multicast to your port —
   you need a mirror/SPAN port or a TAP to see other hosts' traffic.
6. The pcap magic number 0xa1b2c3d4 (or byte-swapped 0xd4c3b2a1) at the file
   start identifies the file as pcap AND reveals the byte order of all
   multi-byte fields: read it natively → same endianness; read it swapped →
   byte-swap everything. (The nanosecond variant is 0xa1b23c4d.)
7. Software capture adds variable kernel latency to timestamps, groups packets
   under interrupt coalescing, drops packets on ring-buffer overflow under high
   load, and pays context-switch overhead. Alternatives: NIC hardware
   timestamping (Solarflare/Mellanox, ns-accurate), hardware TAPs (Endace),
   kernel bypass (DPDK/ef_vi) that polls the NIC, and FPGA-based capture.
8. ECMP (Equal-Cost Multi-Path) routing: different packets of a flow can take
   different equal-cost paths with slightly different latencies, so they can
   arrive out of order even with no loss or congestion.
