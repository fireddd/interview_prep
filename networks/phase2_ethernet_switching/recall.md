# Recall — Phase 2: Ethernet & Switching

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track networks/phase2_ethernet_switching`.

## Day 08 — Ethernet Frame Format
- Q: What are the preamble and SFD for, and why don't they count toward frame size?
  A: The 7-byte preamble is alternating 1s/0s (0xAA) that lets the receiving
     NIC lock onto the sender's bit clock; the 1-byte SFD (0xAB) ends with "11"
     to mark that the real frame starts next. Both are stripped by NIC hardware
     before the OS sees the frame, so they aren't in the 64-1518 byte count.

- Q: How does a receiver tell an Ethernet II frame from an IEEE 802.3 frame using the offset-12 field?
  A: If the 2-byte value is ≥ 0x0600 (1536) it's an EtherType (protocol id,
     Ethernet II); if < 0x0600 it's a length field (802.3), and an LLC/SNAP
     header follows to name the protocol. Modern networks are almost all
     Ethernet II.

- Q: What does the FCS cover, how is it computed, and what happens on a mismatch — why is that HFT-relevant?
  A: A 4-byte CRC-32 over Dst MAC + Src MAC + EtherType + Payload (not preamble/
     SFD/FCS). The NIC computes it on send and verifies on receive; a bad FCS
     means the frame is silently dropped — Ethernet has no retransmit (that's
     TCP's job). Rising FCS error counts flag physical-layer problems (bad
     cable, EMI) that cause higher-layer retransmits.

- Q: How does an 802.1Q VLAN tag change the frame, and what's inside its TCI?
  A: A 4-byte tag inserts between Src MAC and EtherType: TPID 0x8100 marks it
     tagged, then TCI = PCP (3 bits priority/CoS) + DEI (1 bit) + VID (12 bits).
     Max frame grows 1518 → 1522. The 12-bit VID gives 4094 usable VLANs (0 and
     4095 reserved).

## Day 09 — MAC Learning and Switch Operation
- Q: Name the three switch actions and the exact condition that triggers each.
  A: FLOOD — send out all ports except ingress, for unknown unicast (dst not in
     CAM) or broadcast. FORWARD — send out one port, when dst is in CAM and
     differs from the ingress port. FILTER — drop, when dst is in CAM but maps
     to the same port the frame arrived on (sender/receiver on one segment).

- Q: Describe how a switch learns — which address does it learn from, and which does it look up?
  A: It learns from the SOURCE MAC (mapping src → ingress port in the CAM table,
     refreshing the age timer) and looks up the DESTINATION MAC to decide the
     action. So the first frame teaches the switch where the sender is, even
     while the destination is still unknown and flooded.

- Q: What happens when the CAM table fills, and how does a MAC-flooding attack exploit it?
  A: A full CAM can't learn new MACs, so unknown unicast is flooded to all ports
     — the switch degrades to a hub. An attacker floods thousands of random
     source MACs to fill the table, forcing the switch to flood legitimate
     unicast so the attacker can sniff it. Defenses: port security, DAI, 802.1X.

- Q: Why does CAM aging (default 300 s) exist, and what's the tradeoff in tuning it?
  A: Entries expire so the switch adapts when a host moves ports or unplugs —
     the stale entry ages out and the new location is relearned. Shorter aging =
     faster convergence but more flooding of "forgotten" hosts; longer aging =
     less flooding but slower adaptation to topology change.

## Day 10 — VLANs and Trunking (802.1Q)
- Q: What core problem do VLANs solve, and why does it matter specifically for trading?
  A: They split one physical switch into multiple isolated broadcast domains,
     so a broadcast in one VLAN doesn't flood the others. For trading this keeps
     market-data multicast off the order-entry network, enforces regulatory
     client/proprietary segregation, and stops ARP storms from injecting
     microsecond jitter on latency-critical paths.

- Q: Access port vs trunk port — how does each handle VLAN tags, and where is each used?
  A: An access port belongs to one VLAN: frames enter/leave untagged and the
     switch adds/strips the tag internally — end hosts connect here. A trunk
     port carries many VLANs, 802.1Q-tagged (except the native VLAN) — used
     switch-to-switch or switch-to-router.

- Q: Walk through a double-tagging VLAN-hopping attack and the native-VLAN behavior it abuses.
  A: The attacker sends a frame with two tags: outer = native VLAN, inner =
     target VLAN. The first switch strips the outer tag (native is sent
     untagged) and forwards over the trunk with only the inner tag; the next
     switch delivers it to the target VLAN. It's one-way (no replies).
     Mitigate: don't use VLAN 1 as native, explicitly tag the native VLAN.

- Q: Why do trading firms care about the PCP bits in the 802.1Q tag?
  A: PCP (Priority Code Point, 3 bits, 0-7) is Layer 2 QoS/CoS. Firms map order
     traffic to PCP 7 and market data to PCP 5; when switch egress queues are
     congested, higher-PCP frames are served first, protecting critical trading
     messages from queuing delay.

## Day 11 — Spanning Tree Protocol (STP/RSTP)
- Q: Why is a Layer 2 loop catastrophic in a way an IP loop is not?
  A: Ethernet frames have NO TTL/hop counter, so a looped frame circulates
     forever, and each switch re-floods broadcasts out every other loop link —
     exponential multiplication. Within milliseconds links hit 100% utilization,
     MAC tables flap, and all traffic drops. IP's TTL would eventually kill the
     packet; Ethernet has no such backstop.

- Q: How does STP build a loop-free topology — what gets elected and what gets blocked?
  A: Elect one root bridge (lowest Bridge ID = priority + MAC). Each non-root
     switch picks its lowest-cost Root Port toward the root; each segment gets
     one Designated Port (closest to root); every remaining port is BLOCKED for
     data but still listens to BPDUs so it can activate if the active path fails.

- Q: Why is classic STP convergence unacceptable for trading, and how does RSTP fix it?
  A: STP takes 30-50 s (2× 15 s forward delay + 20 s max age) with ports
     black-holing data during listening/learning — catastrophic in HFT. RSTP
     (802.1w) cuts this to 1-6 s via a proposal/agreement handshake for
     immediate forwarding on point-to-point links, all switches originating
     BPDUs, and pre-computed Alternate/Backup roles.

- Q: Even RSTP is too slow for HFT — what loop-free redundancy do firms use instead?
  A: They avoid L2 loops entirely: disable STP on carefully-designed leaf
     switches, use MLAG/vPC for dual-homing without a spanning-tree block, or go
     Layer 3 everywhere (routed links can't form an L2 loop). Kernel-bypass NICs
     further remove L2 convergence from the critical path.

## Day 12 — Jumbo Frames, MTU, and PMTUD
- Q: Why do HFT firms run jumbo frames internally, and what's the real win?
  A: Jumbo (MTU 9000) raises MSS from 1460 to 8960, so a given transfer uses far
     fewer frames — fewer NIC interrupts, context switches, and per-packet stack
     work. The efficiency gain (96.4% → 99.4%) is modest; the real payoff is
     freeing CPU cycles and reducing jitter for large bursts like options chains.

- Q: How does Path MTU Discovery work, and what makes a "PMTUD black hole"?
  A: The sender sets DF; if a link's MTU is too small, that router drops the
     packet and returns ICMP Type 3 Code 4 ("Fragmentation Needed") carrying the
     next-hop MTU, so the sender shrinks packets. A black hole is when a firewall
     drops that ICMP — the sender never learns, full-size DF packets vanish
     silently, and the connection stalls after the handshake.

- Q: What's the relationship MTU → MSS, and why does one non-jumbo link on the path negate jumbo frames?
  A: MSS = MTU - 40 (IP+TCP). With DF set (standard for TCP via PMTUD), the
     smallest link on the path forces everyone down: the router at the boundary
     drops the jumbo packet and PMTUD clamps the sender to that MTU. So HFT must
     ensure every internal link supports jumbo end-to-end.

- Q: What is MSS clamping and when is it needed?
  A: A router/firewall rewrites the MSS option in TCP SYN/SYN-ACK to match a
     known path MTU (e.g. through a tunnel: 1400 - 40 = 1360), so segments are
     sized correctly without relying on PMTUD/ICMP. Common with VPNs, GRE, and
     PPPoE where the effective MTU is reduced.

## Day 13 — Switch Architecture: Forwarding, Buffers, HOL
- Q: Cut-through vs store-and-forward — how do their latencies scale, and what's the tradeoff?
  A: Store-and-forward receives the entire frame, verifies FCS, then forwards —
     latency grows with frame size (~1.2 µs for 1518 B on 10GbE) but corrupt
     frames are filtered. Cut-through forwards after reading just the 6-byte dst
     MAC — fixed ~300-500 ns regardless of size, but no FCS check. HFT takes
     cut-through: internal links have negligible bit-error rates.

- Q: What is head-of-line blocking, and how do Virtual Output Queues eliminate it?
  A: With one FIFO per input, a blocked head packet (its output is busy) stalls
     packets behind it that could go elsewhere — capping throughput at ~58.6%.
     VOQ keeps a separate queue per output at each input, so a packet for a free
     output isn't stuck behind one waiting on a busy output.

- Q: What is buffer bloat and why is it dangerous for trading despite causing zero packet loss?
  A: Oversized buffers queue packets instead of dropping them — a 12 MB buffer
     on 10GbE can add up to ~9.6 ms of delay. Because there's no loss, TCP never
     sees a congestion signal and doesn't back off. For HFT, market data arrives
     late and stale, and execution latency becomes unpredictable — worse than a
     clean drop.

- Q: Why does HFT care about tail latency (p99/p99.9) from HOL blocking rather than average latency?
  A: A trade's outcome depends on WORST-CASE execution time, not the mean. A
     single HOL-blocked packet carrying a market-data update or order response
     can cause a missed fill, even if 99% of packets are fast. So the metric
     that matters is the tail, which VOQ and low utilization protect.

## Day 14 — Link Aggregation (LACP, 802.3ad)
- Q: Does a LAG reduce single-frame latency or speed up a single TCP flow? Explain.
  A: No to both. Each frame still crosses exactly one physical link at that
     link's speed, and a single flow is pinned to one link by the hash — so it
     gets zero extra bandwidth. A LAG only adds aggregate throughput across many
     flows plus redundancy; it never makes one packet or one flow faster.

- Q: Why must all packets of a single flow take the same link, and how does the hash guarantee it?
  A: Reordering within a flow triggers TCP dup-ACKs/spurious retransmits and,
     for UDP market data, sequence gaps needing expensive gap-fill. The hash
     (L2, L3, or L3+L4) is computed from fields constant for a flow, so every
     packet of that flow deterministically maps to the same member link.

- Q: Why is round-robin (mode 0) forbidden for trading, and why is LACP (mode 4) the standard?
  A: Round-robin spreads consecutive packets of the SAME flow across links with
     different delays/queues, causing reordering — devastating for TCP and
     market-data sequencing. LACP (802.3ad) hashes per-flow (order preserved),
     auto-negotiates, detects misconfig, and is standard — the safe choice.

- Q: How does LACP detect a link failure, and why do firms add BFD or rely on PHY detection?
  A: LACP uses periodic LACPDU keepalives; short-timeout mode declares a link
     down after 3 missed at 1 s intervals — up to ~3 s, too slow for HFT. A
     physical fiber cut is caught immediately by loss-of-signal at the PHY
     (<1 ms). Firms pair LACP with BFD (~50 ms detection) or lean on PHY-level
     detection for sub-millisecond failover.
