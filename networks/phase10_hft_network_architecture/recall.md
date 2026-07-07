# Recall — Phase 10: HFT Network Architecture

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track networks/phase10_hft_network_architecture`.

## Day 73 — Exchange Connectivity
- Q: What is a cross-connect and how much latency does it save vs a shared switch path?
  A: A dedicated fiber running directly from a participant's rack to the exchange
     gateway — no shared switches. It removes queuing/contention and eliminates
     switch hops; each avoided cut-through hop is ~300-500 ns, and store-and-forward
     hops are 1-5 us. Its own cost is propagation only (~5 ns/m).
- Q: How do you implement A/B feed arbitration and what two jobs does it serve?
  A: Receive both feeds on separate NICs/cores, index messages by sequence number,
     process whichever copy of each seq arrives first, and use the slower feed to
     fill gaps detected on the faster one. It serves redundancy (survive one
     feed's failure) and latency (take the earlier arrival) simultaneously.
- Q: Why are binary protocols (OUCH/ITCH) 20-100x faster to parse than FIX?
  A: Binary messages have fixed-size fields, so parsing is a struct overlay —
     cast a pointer, read by offset, ~10-50 ns. FIX is text tag=value with SOH
     delimiters, requiring delimiter scanning, ASCII→int conversion, and
     variable-length handling (~1-5 us).
- Q: What is distance equalization and why do exchanges enforce it?
  A: Exchanges add coiled fiber spool to shorter cross-connects so every
     participant's cable is the same length, giving identical propagation delay
     regardless of rack location. It enforces fair access (Reg NMS fairness);
     verified with OTDR. The differences are tens of ns but matter at HFT scale.

## Day 74 — Colocation
- Q: Why does the rack layout place the critical server mid-rack near the top and use 1U gaps?
  A: The most latency-sensitive server goes nearest the fiber-entry patch panel
     (top) to minimize internal cable. Servers sit in the middle for airflow, with
     1U gaps between each so exhaust heat doesn't cause thermal throttling; power/
     UPS at the bottom (heavy, gravity-assisted cabling).
- Q: Why do HFT firms avoid a Top-of-Rack switch when they can, and the tradeoff?
  A: Every switch hop adds ~300-500 ns (cut-through) or 1-5 us (store-and-forward).
     If the server has enough NIC ports for the few connections needed (orders +
     A/B feeds), direct cross-connects skip the switch entirely. Tradeoff: less
     flexibility — adding links means NIC hardware changes, not port provisioning.
- Q: Why does NUMA-affinity of NIC placement matter, and what's the penalty?
  A: Each socket has its own memory controller and PCIe root complex. If the NIC
     is on socket 1's PCIe but the app runs on socket 0, every DMA and interrupt
     crosses the QPI/UPI link, adding ~100-300 ns per access — huge for a feed
     handler at millions of msgs/sec. Keep NIC, thread, and memory on one node.
- Q: How does a cooling failure translate into trading latency?
  A: Overheating triggers CPU thermal throttling — the core drops frequency to
     avoid damage. A drop from ~5 GHz turbo toward 2 GHz stretches the same
     ~500-instruction critical path significantly (e.g. a 200 MHz cut adds ~50+ ns).
     Hot-aisle/cold-aisle containment keeps temps down to prevent it.

## Day 75 — Market Data Architecture
- Q: What are the four layers of the market data pipeline?
  A: Feed handling (protocol decode + A/B arbitration + seq validation),
     normalization (exchange formats → one internal representation), distribution
     (internal pub/sub — shared-memory ring or kernel-bypass multicast), and
     consolidation (compute NBBO across venues). Each optimized independently.
- Q: Why use fixed-point (int64 × 10^-8) instead of float for prices?
  A: IEEE-754 can't exactly represent decimals (0.1 → 0.1000000149…), causing
     comparison failures (price == 150.10 may be false), accumulated P&L rounding,
     and hardware/compiler-dependent results. Fixed-point is exact, deterministic
     to compare, and consistent across platforms.
- Q: Why is a linear scan the right way to compute NBBO, and roughly how fast?
  A: US equities have only ~15-20 venues, so on each venue's BBO update you just
     rescan all venue BBOs to find the national best — touching ~20 cache lines,
     ~100-200 ns. That beats the overhead of maintaining a sorted structure at
     this small N. Detecting locked/crossed markets falls out of the same scan.
- Q: Why does a single missed incremental message corrupt the order book, and how do you recover?
  A: The book is built by applying every add/modify/delete/trade in order; a gap
     means state diverges permanently. Sequence-number gap detection flags it;
     recover by waiting briefly for reorder, checking the B feed, requesting
     retransmission, or (last resort) pulling a snapshot and replaying incrementals
     with seq > snapshot. Never trade on a stale book.

## Day 76 — Order Routing and FIX Protocol
- Q: How does Smart Order Routing minimize market impact?
  A: Three mechanisms: dark-pool routing hides intent from the lit market
     (prevents front-running), order splitting spreads quantity across venues so
     no venue shows the full size, and latency-optimized routing gets fills in
     before competitors react to the leakage from partial fills.
- Q: Distinguish the FIX session layer from the application layer and why the split matters.
  A: Session layer = Logon/Logout/Heartbeat + sequence numbers, guaranteeing
     ordered reliable delivery (infrastructure). Application layer = orders/fills/
     cancels (business). The split means you can restart a session and gap-fill
     missed application messages via sequence numbers without losing any order/fill.
- Q: How do drop copies deliver fills to risk without adding latency to the trading path?
  A: The exchange publishes each execution report to both the primary trading
     session and a separate, independent drop-copy FIX session in parallel. The
     trading gateway processes its fill immediately and never waits for the drop
     copy — its slightly higher latency is absorbed by the risk system, not trading.
- Q: What is the "blind window" in the order lifecycle and why minimize it?
  A: The interval between sending an order and receiving its ack — the firm
     doesn't know the order's state. During it the market can move against the
     position, risk can't account for the pending order, and the strategy can't
     decide the next order. Co-location, kernel bypass, binary protocols, and FPGA
     gateways all shrink it.

## Day 77 — Redundancy and Failover
- Q: Why do HFT firms use active-passive for order entry but active-active for market data?
  A: Active-passive gives a clean single-owner cutover that avoids duplicate
     orders (critical for order entry). Market data is read-only multicast, so both
     nodes can independently consume the same feeds (active-active) for resource
     use and lower latency without any duplicate-order risk.
- Q: What is split-brain, why is a two-node cluster vulnerable, and how do you prevent it?
  A: Split-brain = both nodes believe they're primary, producing duplicate/
     conflicting orders. Two nodes can't form a majority if the interconnect
     fails. Fix: add a lightweight witness for a 3-way quorum, plus STONITH
     fencing (power off the loser via IPMI/BMC) before the winner takes over.
- Q: During failover, how does the standby avoid both re-sending and skipping messages?
  A: The active continuously replicates its last-sent and last-confirmed sequence
     numbers. On takeover the standby compares its known sequence against the
     exchange's last-confirmed, then fills any gap via exchange retransmission or
     replay from a synchronously-written journal — never resend a confirmed
     message (duplicate order) nor skip an unconfirmed one (missed fill).
- Q: What is the HFT failover-latency target and what's needed to hit it?
  A: Under 1 ms for competitive strategies (software budget is ~0.85-3.8 ms).
     Hitting it needs pre-warmed/authenticated TCP sessions on the standby,
     FPGA-assisted heartbeat + VIP takeover (gratuitous ARP), and shared-memory
     state sync so reconciliation needs no network round-trip.

## Day 78 — Microwave Networks
- Q: Break down the two compounding reasons microwave beats fiber Chicago↔NJ.
  A: (1) Speed: light in fiber ≈0.67c (n≈1.49) vs microwave in air ≈0.997c — a
     ~49% per-km edge. (2) Path: fiber follows roads/rails adding 15-40% distance,
     microwave goes near-straight tower-to-tower. Net: fiber ~6.55 ms one-way vs
     microwave ~3.94 ms — ~2.6 ms one-way (~5.2 ms round-trip) advantage.
- Q: How does rain fade scale, and why do lower frequencies survive it better?
  A: Rain attenuation follows a power law γ = k·R^α with k,α rising sharply with
     frequency: at 50 mm/hr, 6 GHz loses ~0.18 dB/km but 38 GHz loses ~6.5 dB/km
     (~36x). So long-haul backbones use lower bands for rain resilience; link
     budgets carry 30-40 dB fade margin.
- Q: Why is millimeter wave (60 GHz / E-band) used only for last-mile, not long-haul?
  A: mmWave has huge bandwidth but very short range — 60 GHz suffers ~15 dB/km
     oxygen absorption (1-2 km range); E-band reaches ~3-10 km. A Chicago-NJ route
     would need impractically many hops. It fits short colo-to-backbone-tower
     links, where its low per-hop delay (1-3 us) and bandwidth shine.
- Q: What is the arbitrage business case, and how do you design for 99.999% availability?
  A: The ~5.2 ms round-trip edge lets a microwave firm see a CME price move and
     trade NYSE before a fiber competitor even receives the data — thousands of
     opportunities/day. Five-nines needs geographically diverse microwave paths
     (1-0.001² ≈ 99.9999%), frequency diversity, fiber backup with sub-100-us
     failover, adaptive modulation, and generator-backed towers.
