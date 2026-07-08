# Pop Quiz — Computer Networks, Phase 2: Ethernet & Switching

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a concept's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech mac_learning`

<!-- FORMAT: `## Concept — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Concept` + number. -->

## Ethernet Frame Format — `day_08_ethernet_frame_format.py`
1. Lay out the Ethernet II frame field by field, with sizes.
2. Why is the minimum Ethernet frame size 64 bytes? Connect it to slot time.
3. How does the EtherType field distinguish Ethernet II from IEEE 802.3, and name the key EtherType values.
4. What does the FCS cover, and what happens to a frame with a bad FCS?
5. What happens to a frame whose payload is smaller than 46 bytes?
6. How does 802.1Q VLAN tagging change the frame and the max size? Break down the TCI.
7. What are the preamble and SFD for, and are they counted in the frame size?
8. Which bits in the first octet of a MAC address signal unicast/multicast and global/local?

## MAC Learning & Switching — `day_09_mac_learning_switching.py`
1. What are the three switch forwarding actions, and when does each happen?
2. Walk the flood-and-learn process: what does the switch learn, and what does it look up?
3. What is the CAM table, its default aging time, and the purpose of aging?
4. What is unknown-unicast flooding, and why is it the main inefficiency in a switched network?
5. How does a MAC flooding attack work, and what's the primary defense?
6. When does a switch FILTER (drop) a frame?
7. Hub vs switch vs router: the layer and forwarding basis of each.
8. What switch-level optimizations matter in HFT?

## VLANs & Trunking — `day_10_vlans_trunking.py`
1. What does a VLAN do, and why does it matter in a trading environment?
2. Access port vs trunk port: what's on the wire for each, and when do you use each?
3. What is the maximum number of usable VLANs in 802.1Q, and why?
4. What is the native VLAN, and why is untagged native traffic a security risk?
5. Walk the double-tagging VLAN-hopping attack step by step, and its mitigations.
6. Why does inter-VLAN communication require Layer 3, and what's the latency cost?
7. What is PCP, and why does it matter for trading firms?
8. Break down the fields of the 802.1Q TCI.

## Spanning Tree Protocol — `day_11_spanning_tree.py`
1. Why are Layer 2 loops catastrophic, and why doesn't Ethernet self-protect the way IP does?
2. Walk the STP algorithm: what gets elected, and what roles/ports result?
3. How is the root bridge elected, and how do you control which switch wins?
4. Name the STP port states and the total convergence time — why is that a problem for trading?
5. How does RSTP improve on STP, and what convergence time does it achieve?
6. What are BPDUs, where are they sent, and how often?
7. Define the port roles: root, designated, and blocked/alternate.
8. How do trading firms avoid STP convergence delays entirely?

## Jumbo Frames & MTU — `day_12_jumbo_frames.py`
1. Standard vs jumbo MTU, and why do jumbo frames reduce CPU overhead?
2. What's the MSS formula, and the standard vs jumbo MSS values?
3. How does Path MTU Discovery (PMTUD) work?
4. What is a PMTUD black hole, its symptom, and the fix?
5. What happens if one link in a jumbo-frame path doesn't support jumbo (DF set vs not set)?
6. Roughly how much efficiency does jumbo buy over standard, and where's the real win?
7. What is MSS clamping, and when is it used?
8. Why must jumbo frames be configured end-to-end across every hop?

## Switch Architecture — `day_13_switch_architecture.py`
1. Store-and-forward vs cut-through vs fragment-free: when does each start forwarding?
2. What's the latency difference between store-and-forward and cut-through for a 1518-byte frame at 10 GbE?
3. What is head-of-line (HOL) blocking, and what throughput ceiling does it impose?
4. How do Virtual Output Queues (VOQ) eliminate HOL blocking?
5. What is buffer bloat, and why is it dangerous for trading systems?
6. When would you NOT use cut-through switching?
7. What is a crossbar switch fabric, and why does it matter?
8. Why is tail latency (p99/p99.9), not average latency, the critical metric for choosing an HFT switch?

## Link Aggregation — `day_14_link_aggregation.py`
1. What does a LAG provide, and what is the critical caveat about a single flow's bandwidth/latency?
2. What is LACP, and what does it negotiate and detect?
3. Name the three hash modes and the property they all guarantee.
4. Why should you NEVER use round-robin (mode 0) for trading traffic?
5. What is multicast polarization, and how do you fix it?
6. During a link failure, what happens to flows on the surviving links, and what is resilient hashing?
7. What are the LACP timeout modes, and how do firms achieve sub-50 ms failover?
8. Why prefer 802.3ad (mode 4) over static balance-xor (mode 2)?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Ethernet Frame Format
1. Dst MAC (6) + Src MAC (6) + EtherType (2) = 14-byte header, then Payload
   (46-1500), then FCS (4). On the wire it's preceded by Preamble (7) + SFD
   (1), but those aren't counted in frame size. Frame = 64-1518 bytes.
2. To make collision detection work in CSMA/CD: a frame must stay on the wire
   long enough for a collision signal to travel the max network diameter and
   back (slot time = 51.2 us at 10 Mbps = 512 bits = 64 bytes). Anything
   shorter could finish transmitting before a collision propagated back,
   making it undetectable.
3. The 2-byte field at offset 12: if ≥ 0x0600 (1536) it's an EtherType
   (Ethernet II protocol identifier); if < 0x0600 it's a length field (IEEE
   802.3, with an LLC/SNAP header following). Key values: 0x0800 IPv4, 0x0806
   ARP, 0x86DD IPv6, 0x8100 802.1Q VLAN.
4. FCS is a CRC-32 over Dst MAC + Src MAC + EtherType + payload (everything
   except preamble/SFD and the FCS itself). The NIC computes it on transmit,
   verifies on receive; a frame with a bad FCS is silently dropped — Ethernet
   has no retransmission.
5. The sending NIC/driver pads the payload with zero bytes up to 46 bytes so
   the total frame reaches the 64-byte minimum. The receiver uses the upper-
   layer length field (e.g. IP total length) to know where real data ends and
   padding begins.
6. It inserts a 4-byte tag (TPID 0x8100 + 2-byte TCI) between Src MAC and
   EtherType, raising the max frame from 1518 to 1522 bytes. TCI = PCP (3 bits,
   priority) + DEI (1 bit, drop-eligible) + VID (12 bits, VLAN ID).
7. The preamble (7 bytes of 10101010) lets the receiver's clock lock onto the
   sender's bit timing; the SFD (0xAB) breaks the pattern to mark the start of
   the real frame. Both are stripped by the NIC hardware and are NOT counted in
   frame size.
8. Bit 0 (LSB of the first octet): 0 = unicast, 1 = multicast. Bit 1: 0 =
   globally unique (OUI-enforced/BIA), 1 = locally administered. All-ones
   (FF:FF:FF:FF:FF:FF) = broadcast.

## MAC Learning & Switching
1. FLOOD (send out all ports except ingress) for unknown unicast and broadcast;
   FORWARD (send out one specific port) when the dst MAC is known and on a
   different port; FILTER (drop) when the dst MAC is known and on the SAME port
   as ingress.
2. On every frame the switch LEARNS the source MAC → ingress port (adding/
   refreshing a CAM entry), then LOOKS UP the destination MAC in the CAM table
   to decide flood/forward/filter.
3. CAM (Content-Addressable Memory) maps MAC address → port, looked up by
   content not index. Default aging time ~300 seconds. Aging handles host
   mobility/topology changes: a stale entry ages out so a host that moved ports
   gets re-learned. Active hosts refresh their entry with every frame.
4. When the destination MAC isn't in the CAM table, the switch floods the frame
   out all other ports (it can't yet know where the host is). It's the main
   inefficiency because until both endpoints are learned, unicast traffic is
   sprayed everywhere; once learned, it flows only on the needed ports.
5. The attacker floods the switch with frames from thousands of random source
   MACs to fill the finite CAM table. Once full, the switch can't learn
   legitimate MACs, so it floods all unicast to every port — effectively a hub
   — letting the attacker sniff everyone's traffic. Defense: port security
   (limit MACs per port); also DAI, 802.1X, DHCP snooping.
6. When the destination MAC is known and maps to the SAME port the frame
   arrived on — source and destination are on the same segment (e.g. behind a
   downstream hub), so the switch drops it and lets local delivery handle it.
7. Hub: Layer 1, floods all frames to all ports (one shared collision domain).
   Switch: Layer 2, forwards by MAC address (separate collision domain per
   port, one broadcast domain). Router: Layer 3, forwards by IP address
   (separate broadcast domain per interface).
8. Cut-through switching (~100 ns vs ~10 us store-and-forward); small
   well-configured CAM tables (few hosts); disabling STP to avoid convergence
   delays; PTP hardware timestamping; VLAN isolation so market data doesn't
   flood order-entry ports.

## VLANs & Trunking
1. A VLAN partitions one physical switch into multiple isolated broadcast
   domains. In trading it isolates market-data multicast from order-entry
   traffic, reduces broadcast noise/jitter on latency-sensitive paths, and
   enforces regulatory segregation (client vs proprietary) — cutting the
   failure blast radius.
2. Access port belongs to one VLAN and carries untagged frames (switch adds/
   strips the tag internally) — used for end hosts like trading engines. Trunk
   port carries multiple VLANs, 802.1Q-tagged (except the native VLAN) — used
   for switch-to-switch and switch-to-router links.
3. The VID is 12 bits = 4096 values (0-4095), but 0 and 4095 are reserved, so
   1-4094 = 4094 usable VLANs. For more, use Q-in-Q (802.1ad) or VXLAN.
4. The native VLAN is the one VLAN whose traffic goes UNTAGGED on a trunk
   (default VLAN 1). Untagged native traffic is a risk because a native-VLAN
   mismatch leaks frames, and it enables the double-tagging VLAN-hopping attack.
5. The attacker (on an access port in the native VLAN) sends a double-tagged
   frame: outer tag = native VLAN, inner tag = target VLAN. Switch A strips the
   outer (native) tag, thinks it's normal, and forwards over the trunk with the
   inner tag intact; Switch B sees the inner tag and delivers to the target
   VLAN. It's unidirectional (no replies). Mitigations: change native VLAN off
   default (e.g. 999), explicitly tag the native VLAN, disable DTP on access
   ports, and black-hole unused ports.
6. Different VLANs are different IP subnets/broadcast domains, so moving between
   them requires routing — a router or L3 switch with SVIs (per-VLAN gateway
   IPs). It adds ~1-3 us vs pure L2 switching, so HFT keeps the critical path
   L2-only and reserves inter-VLAN routing for non-latency-sensitive flows.
7. PCP (Priority Code Point) is the 3-bit field in the 802.1Q tag providing
   Layer 2 QoS / Class of Service (0-7). Trading firms mark order traffic at the
   highest priority (e.g. PCP 7) so that when switch queues congest, critical
   trading frames are forwarded first — minimizing latency for what matters.
8. TCI (16 bits) = PCP (3 bits, priority 0-7) + DEI (1 bit, drop-eligible
   indicator) + VID (12 bits, VLAN identifier 0-4095).

## Spanning Tree Protocol
1. Ethernet frames have no TTL/hop counter (unlike IP), so a frame entering a
   loop circulates forever. A single broadcast is re-flooded at each switch and
   sent back around, multiplying exponentially — within milliseconds every link
   is saturated and MAC tables thrash, taking the whole network down.
2. STP builds a loop-free logical tree over a possibly-looped physical topology:
   (1) elect one root bridge (lowest Bridge ID), (2) each non-root switch picks
   its lowest-cost port to root as its Root Port, (3) each segment gets one
   Designated Port (closest to root), (4) all remaining ports are BLOCKED.
3. Lowest Bridge ID wins, where Bridge ID = 2-byte priority (default 32768) +
   6-byte MAC. Control it by setting a low priority (e.g. 4096) on the switch
   you want as root; if priorities tie, the lowest MAC wins the tiebreak.
4. Blocking → Listening (15 s) → Learning (15 s) → Forwarding (plus Disabled).
   Total convergence ≈ 30-50 s (max_age 20 s + 2× forward_delay 15 s). During
   that time affected ports forward no data — order flow and market data are
   black-holed, which is catastrophic in HFT.
5. RSTP (802.1w) cuts convergence to ~1-6 s via a Proposal/Agreement handshake
   (immediate forwarding on point-to-point links), all switches originating
   BPDUs (faster failure detection), pre-computed Alternate/Backup port roles,
   and just 3 port states (Discarding/Learning/Forwarding). Still too slow for
   the HFT critical path.
6. BPDUs (Bridge Protocol Data Units) carry root bridge ID, root path cost,
   sender ID, and timers. They're sent to the STP multicast MAC
   01:80:C2:00:00:00 every 2 seconds (hello time) — originated by the root in
   STP and relayed by all switches (all switches originate in RSTP).
7. Root Port: one per non-root switch, the lowest-cost port toward the root
   (forwards toward root). Designated Port: one per segment, on the switch
   closest to root (forwards away from root); all root-bridge ports are
   designated. Blocked/Alternate Port: doesn't forward data but still listens to
   BPDUs, providing a backup path if the active one fails.
8. They avoid STP entirely: MLAG/VPC for active-active L2 with no blocked ports
   (<50 ms failover), full Layer 3 routed designs with ECMP + BFD (~50 ms
   failover), or point-to-point links with no physical loops — all targeting
   sub-millisecond failover on the trading path.

## Jumbo Frames & MTU
1. Standard MTU = 1500 bytes; jumbo = 9000 (up to ~9216). Jumbo carries ~6x
   more payload per frame, so for a given data volume there are ~6x fewer
   frames → fewer NIC interrupts, fewer context switches, and less per-packet
   kernel/driver processing, freeing CPU for trading logic.
2. MSS = MTU − IP header (20) − TCP header (20). Standard: 1500 − 40 = 1460.
   Jumbo: 9000 − 40 = 8960. (With TCP timestamps, subtract ~12 more.)
3. The sender sets the DF (Don't Fragment) bit. If a packet is too big for a
   link, that router drops it and returns ICMP Type 3 Code 4 ("Fragmentation
   Needed") including the next-hop MTU (RFC 1191). The sender lowers its packet
   size and retries until packets pass end-to-end.
4. A PMTUD black hole is when a firewall/middlebox drops the ICMP "Fragmentation
   Needed" messages, so the sender never learns the smaller MTU and its DF=1
   packets are silently dropped. Symptom: the TCP handshake completes (small
   packets pass) but the connection hangs on the first full-size data packet.
   Fix: MSS clamping at the firewall, or PLPMTUD (RFC 8899, probe-based, no ICMP
   dependency).
5. With DF=1 (normal for TCP via PMTUD), the router at the MTU boundary drops
   the oversized frame and returns ICMP "Fragmentation Needed," so the sender
   shrinks packets — the jumbo benefit is lost for that path. With DF=0 the
   router fragments the packet, adding reassembly overhead and possible
   reordering. Either way, one non-jumbo link breaks the benefit end-to-end.
6. Efficiency = payload/(payload+overhead): standard ≈ 1460/1514 ≈ 96.4%, jumbo
   ≈ 8960/9014 ≈ 99.4% — only a few percent of raw throughput. The real win is
   CPU overhead reduction (~6x fewer packets/interrupts, freeing ~10-14% of a
   core at 10 Gbps).
7. MSS clamping is when a router/firewall rewrites the MSS option in TCP
   SYN/SYN-ACK packets down to match the known path MTU (e.g. clamp to 1360 for
   a 1400-MTU tunnel). It avoids oversized segments without relying on
   PMTUD/ICMP — common with VPNs, PPPoE, and GRE/IPsec tunnels.
8. Because a single link with MTU 1500 on the path forces either a drop+ICMP
   (DF set) or fragmentation (DF clear), wiping out the jumbo benefit. Every
   switch, NIC, and interface end-to-end must be set to the jumbo MTU (e.g.
   9000) for it to work.

## Switch Architecture
1. Store-and-forward receives the ENTIRE frame and verifies the FCS before
   forwarding (drops corrupt frames; latency scales with frame size).
   Cut-through starts forwarding after reading just the destination MAC (~fixed
   latency, no FCS check — corrupt frames pass). Fragment-free waits for the
   first 64 bytes (filters runt/collision fragments) — a compromise.
2. Store-and-forward must serialize the whole frame: 1518×8/10e9 ≈ 1214 ns
   before it can start. Cut-through starts after ~14 bytes (~5 ns) + lookup.
   Difference ≈ ~1.2 us per hop, ~6 us over 5 hops — decisive in an arbitrage
   race.
3. HOL blocking: in a FIFO input queue, the packet at the head (blocked because
   its output port is busy) stalls packets behind it that could otherwise be
   forwarded. Under uniform random traffic this caps throughput at ~58.6%
   (Karol/Hluchyj/Morgan).
4. VOQ gives each input a separate queue per output port instead of one FIFO.
   A packet for a free output is no longer stuck behind one waiting for a busy
   output, so the head-of-line stall disappears — combined with a crossbar and
   a scheduler (e.g. iSLIP) it reaches near-100% throughput.
5. Buffer bloat is when switch buffers are too deep: instead of dropping packets
   (a congestion signal), the switch queues them, adding latency (a 12 MB
   buffer on 10 GbE ≈ 9.6 ms). TCP never sees loss so it doesn't back off, and
   market data arrives late/stale — unpredictable execution latency. Fix:
   shallow buffers + ECN / AQM (RED, CoDel).
6. On untrusted/high-BER links (corrupt frames get forwarded and waste
   downstream bandwidth), when you need full-frame operations like VLAN
   translation or MTU enforcement, or when input/output port speeds differ
   (speed mismatch forces buffering anyway). Many cut-through switches fall
   back to store-and-forward adaptively when error rates rise.
7. A crossbar is a non-blocking fabric of switching points connecting N inputs
   to N outputs, so any permutation of input→output connections can be active
   simultaneously. Combined with VOQ + a scheduler it eliminates HOL blocking
   and delivers deterministic, low-jitter forwarding — the predictability HFT
   needs as much as raw speed.
8. HFT cares about worst-case execution time, not the average. A switch with
   200 ns average but 50 us p99 is worse for trading than one with 400 ns
   average and 500 ns p99 — a single tail-latency spike on a market-data update
   or order response can cause a missed fill.

## Link Aggregation
1. A LAG bonds multiple physical links into one logical interface, giving
   aggregate bandwidth (N × link speed) and redundancy. Critical caveat: it
   does NOT reduce any single frame's latency, and a single flow is pinned by
   the hash to ONE link — so one flow gets zero extra bandwidth; only the
   aggregate across many flows scales.
2. LACP (802.3ad/802.1AX) dynamically negotiates and maintains a LAG at L2 via
   LACPDUs. It agrees on LAG membership (actor/partner system IDs and port
   keys), detects miscabling, and monitors link health through periodic
   keepalives — bringing links in/out of the bundle automatically.
3. L2 (hash of src⊕dst MAC), L3 (hash of src⊕dst IP), L3+L4 (hash of src/dst IP
   ⊕ src/dst ports). All guarantee that every packet of a single flow takes the
   same link, preserving in-order delivery (critical for TCP and market-data
   sequencing). L3+L4 gives the best spread thanks to port entropy.
4. Round-robin sprays consecutive packets of the SAME flow across different
   physical links, which have slightly different delays/queue depths → packet
   reordering at the receiver. For TCP that triggers duplicate ACKs and spurious
   retransmits; for UDP market data it means sequence gaps and expensive
   gap-fill requests. Never use it for trading.
5. Multicast polarization: every packet in a multicast group has identical hash
   inputs (same src/dst IP and ports), so they all hash to ONE link, leaving the
   other LAG members idle for that group. Fix: enhanced hashing that adds
   entropy (VLAN ID, inner headers) or spreading different multicast groups
   across different VLANs.
6. With plain modular hashing (hash % N), a failed link changes the modulus from
   N to N−1, so flows on SURVIVING links may also rehash and move — causing
   brief reordering beyond just the failed link's flows. Resilient hashing only
   remaps the flows that were on the failed link, leaving the rest stable —
   important to minimize HFT disruption.
7. Long timeout: LACPDUs every 30 s, link declared down after 90 s (3 missed).
   Short timeout: every 1 s, down after 3 s — standard for trading. For faster
   failure detection, firms pair LACP with BFD (~50 ms) and rely on PHY-level
   loss-of-signal (sub-millisecond) for fiber cuts.
8. LACP validates that both ends agree on LAG membership (auto-detecting
   miscabling that static XOR would silently turn into a loop or black hole),
   detects remote failures even when the local PHY is still up (e.g. upstream
   switch rebooted), and is the vendor-interoperable industry standard.
