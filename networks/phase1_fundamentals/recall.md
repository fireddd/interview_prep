# Recall — Phase 1: Networking Fundamentals

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track networks/phase1_fundamentals`.

## Day 01 — Layered Network Models (OSI & TCP/IP)
- Q: Why does TCP/IP collapse OSI's 7 layers into 4 — what's the practical justification?
  A: OSI is a theoretical reference model built for completeness; TCP/IP is
     pragmatic. In practice layers 5-7 are inseparable (HTTP handles session,
     presentation, and application concerns at once), and 1-2 are one link
     layer. TCP/IP is what actually runs on the wire; OSI is just the mental
     framework for isolating where latency enters.

- Q: Walk through encapsulation — what does each layer do to the PDU from above, and why do the names change?
  A: Moving DOWN the stack, each layer prepends its own header (and L2 adds a
     trailer), so the upper PDU becomes the current layer's payload. Names
     reflect ownership: transport owns Segments, network owns Packets, data
     link owns Frames. Decapsulation reverses it at the receiver, stripping
     one header per layer up.

- Q: Roughly how much overhead does a minimal TCP/IP/Ethernet frame carry, and why does that matter for HFT?
  A: ~58 bytes of protocol headers (14 Eth + 20 IP + 20 TCP + 4 FCS), or ~78
     on the wire once you add the 8-byte preamble/SFD and 12-byte IFG. HFT
     messages are tiny, so overhead dominates — a 6-byte payload in a 64-byte
     min frame is <10% goodput. Every overhead byte is latency.

- Q: How does kernel bypass relate to the layered model, and what does the app take on?
  A: Kernel bypass (DPDK, OpenOnload, ef_vi) moves L2-L4 processing out of the
     kernel into userspace — the NIC delivers raw frames straight to the app
     via shared memory. This kills context switches and copies, but the app
     must now do decapsulation itself, so you must understand the whole stack.

## Day 02 — PDUs, Frames, Packets, and Segments
- Q: Why is the minimum Ethernet frame 64 bytes, and what happens to a smaller payload?
  A: 64 bytes ensures a half-duplex CSMA/CD collision is detected before the
     sender finishes transmitting (slot time = 2× propagation delay). Payloads
     under 46 bytes are zero-padded to hit the 64-byte minimum. Modern
     full-duplex has no collisions but keeps the minimum for compatibility.

- Q: Why is the fragment offset measured in 8-byte units, and what's the MSS on standard Ethernet?
  A: The offset field is only 13 bits; 8-byte units let it cover the full
     65,535-byte packet range (2^13 × 8 = 65,528) while forcing fragments to
     8-byte alignment. MSS = MTU - IP - TCP = 1500 - 20 - 20 = 1460 bytes.

- Q: Why do HFT firms actively avoid IP fragmentation?
  A: Fragmentation adds latency (receiver waits for all fragments), amplifies
     loss (one lost fragment kills the whole datagram), burns CPU on
     reassembly, and can reorder. HFT sets the DF flag, uses Path MTU
     Discovery, and sizes messages within the MSS so fragmentation never
     happens.

- Q: How is a multicast MAC derived from a multicast IP, and why does that create ambiguity?
  A: Take 01:00:5E and append the lower 23 bits of the multicast IP. Since the
     IP's multicast portion is 28 bits, 5 bits are dropped — so 32 different
     multicast IPs collapse to the same MAC. That ambiguity is why switches
     need IGMP snooping to avoid flooding market-data multicast everywhere.

## Day 03 — Physical Layer: Media, Wavelengths, Propagation
- Q: Why do HFT firms use microwave instead of fiber for Chicago-NY market data, and what's the tradeoff?
  A: Microwave travels through air at ~99.97% of c (~299,700 km/s), while light
     in silica fiber crawls at ~68% of c (~204,000 km/s) because of the 1.468
     refractive index — a ~32% speed edge, worth ~2.7 ms one-way on that route.
     The tradeoff is bandwidth (~100 Mbps vs 100+ Gbps) and rain fade, but
     market-data messages are small so latency, not bandwidth, wins.

- Q: What is the refractive index and how does it set fiber latency — what's the frontier tech?
  A: n governs how much slower light travels than in vacuum: v = c/n. Silica
     fiber's n ≈ 1.468 gives ~4.9 µs/km one-way. Lower n = faster. Hollow-core
     fiber routes light through air (n ≈ 1.003), approaching microwave speed
     (~3.34 µs/km) while keeping fiber's bandwidth — actively deployed for HFT.

- Q: Why is single-mode fiber capable of far longer runs than multi-mode?
  A: MMF has a wide 50-62.5 µm core, so light takes multiple paths (modes) that
     arrive at slightly different times — modal dispersion spreads the pulse and
     caps distance (300-550 m at 10G). SMF's 8-10 µm core supports one mode, no
     modal dispersion, so 10-80+ km is achievable.

- Q: For the shortest intra-rack links, why prefer DAC twinax over an SFP+ fiber transceiver?
  A: DAC (Direct Attach Copper) has no transceiver optics — it's passive copper,
     so it skips the electrical-to-optical conversion latency (~100-200 ns) of
     an SFP+ module. For links under ~7 m that saving matters more than fiber's
     reach or bandwidth.

## Day 04 — Bandwidth, Latency, and Throughput
- Q: Name the four delay components and state which dominates in a data center vs on a WAN.
  A: Propagation (distance/speed), transmission/serialization (packet_size/link
     rate), queuing (buffer wait), and processing (lookup/TTL/checksum). In the
     DC, distances are tiny so transmission and queuing dominate; on a WAN,
     propagation dominates by thousands of times (1000 km ≈ 5 ms vs ~1.2 µs to
     serialize a 1500-byte frame).

- Q: What is the bandwidth-delay product and why does the default 64 KB TCP window cripple a fast WAN link?
  A: BDP = bandwidth × RTT = the data that must be "in flight" to keep the pipe
     full. A 10 Gbps × 20 ms link has a 25 MB BDP; a 64 KB window caps
     throughput at window×8/RTT ≈ 26 Mbps (<1% utilization). TCP window scaling
     (RFC 7323) is mandatory once BDP exceeds 64 KB.

- Q: State Little's Law and explain why it's really the same relationship as BDP.
  A: L = λ × W: items in the system = arrival rate × time each spends inside.
     Map L→data in flight, λ→throughput, W→RTT and you get BDP = throughput ×
     RTT. Both say the "stuff" in the pipe equals flow rate times transit time.

- Q: Why does HFT keep link utilization low (<30%) instead of pushing links near 100%?
  A: Queuing is nonlinear: for M/M/1, avg queue = ρ/(1-ρ), so 50% util → 1
     packet, 90% → 9, 99% → 99. High utilization explodes queuing delay and its
     variance (tail latency). HFT cares about worst-case, so it runs links cool
     to keep p99 predictable.

## Day 05 — Network Topologies
- Q: Why did leaf-spine replace the traditional 3-tier tree in modern data centers?
  A: 3-tier gives variable hop counts (2-6) and oversubscription at
     aggregation/core, so east-west (server-to-server) traffic gets
     unpredictable latency. Leaf-spine gives a uniform 3 hops between any two
     leaves (leaf→spine→leaf), scales horizontally, and uses ECMP across spines
     — predictable latency is the whole point for HFT.

- Q: What does "full bisection bandwidth" mean in a fat-tree, and why did Clos design for it?
  A: Any permutation traffic pattern can run at line rate — no oversubscription
     anywhere, and every host-to-host path has the same hop count. Clos/fat-tree
     achieves this with cheap commodity switches instead of huge chassis, giving
     uniform low-jitter latency between any two servers.

- Q: In leaf-spine, when is the fabric non-blocking, and what does ECMP buy you on failure?
  A: Non-blocking when spine_count ≥ each leaf's uplink count, so aggregate
     spine bandwidth matches leaf demand. ECMP hashes flows across all spines,
     so a spine or link failure degrades bandwidth gracefully rather than
     dropping connectivity — no single path is critical.

## Day 06 — Addressing Fundamentals
- Q: How does a host decide whether a destination is local or needs the gateway, and why does that drive an ARP?
  A: It ANDs the destination IP with its own subnet mask; if the result equals
     its own network address, the destination is local and it ARPs directly.
     Otherwise it ARPs for the default gateway's MAC and hands the packet to the
     router. Ethernet needs a next-hop MAC, so an ARP is required either way.

- Q: Why is ARP a security risk, and why do HFT systems use static ARP entries?
  A: ARP has no authentication — any host can send unsolicited (gratuitous)
     replies claiming any IP, enabling MITM spoofing or CAM-flooding attacks.
     HFT pins static ARP entries so mappings never expire: this kills the ~1 ms
     "ARP penalty" jitter when a dynamic entry times out, and prevents spoofing.

- Q: What does the 5-tuple identify, and why do ephemeral source ports matter for ECMP?
  A: (src IP, src port, dst IP, dst port, protocol) uniquely identifies a flow.
     ECMP hashes this 5-tuple to pick a spine, so different ephemeral source
     ports spread flows across paths for load balancing. HFT sometimes pins the
     source port to force traffic onto a chosen path.

- Q: What legitimate purposes does gratuitous ARP serve, especially for HFT failover?
  A: A gratuitous ARP announces a mapping for the sender's own IP without being
     asked. Uses: duplicate-IP detection, updating neighbors after a NIC swap,
     and VRRP/failover. In HFT, when a backup server claims the trading VIP it
     blasts a gratuitous ARP so every switch/host repoints to the new MAC in
     under a millisecond.

## Day 07 — Packet Analysis
- Q: What does BPF do, and why is filtering in the kernel critical for line-rate capture?
  A: BPF is an in-kernel bytecode VM; a capture filter like "tcp port 80"
     compiles to bytecode the kernel runs on every packet, copying only matches
     to userspace. The kernel-to-userspace copy (context switch + memcpy) is
     expensive, so filtering early is the difference between capturing at line
     rate and dropping packets on a busy 10G link.

- Q: Capture filter vs display filter — what's the irreversible difference, and what's the HFT rule?
  A: Capture filters (BPF) run in-kernel DURING capture and permanently discard
     non-matching packets — gone forever. Display filters run in the tool AFTER
     capture and just hide packets. HFT forensics captures everything and
     filters in post-analysis, because any packet might explain a latency spike
     or missing fill.

- Q: How do you identify a TCP retransmission in a capture, and what does one signal in HFT?
  A: A segment with the same sequence number and payload length as an earlier
     one on the same 4-tuple. Distinguish retransmit from out-of-order by
     timing: quick duplicate = reordering; arriving after ~RTO = retransmit. In
     HFT, retransmits mean congestion, switch buffer overflow, or NIC ring-buffer
     drops — all latency killers.

- Q: On a switched network in promiscuous mode, why might you still not see other hosts' traffic?
  A: A switch only forwards unicast to the destination port, so promiscuous mode
     shows you your own traffic plus broadcast/multicast — nothing more — unless
     the switch is configured for port mirroring (a SPAN port) or you tap the
     link. Promiscuous alone doesn't defeat switching.
