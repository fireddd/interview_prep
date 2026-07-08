# Pop Quiz — Computer Networks, Phase 10: HFT Network Architecture

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech colocation`

<!-- FORMAT: `## Tech — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Tech` + number. -->

## Exchange Connectivity — `day_73_exchange_connectivity.py`
1. What is a cross-connect and why is it critical for HFT?
2. What are the exchange connectivity tiers (cross-connect vs managed switch vs extranet) and their rough latencies?
3. What are A/B feeds and how does feed arbitration work?
4. Why do HFT firms prefer binary protocols (OUCH/ITCH) over FIX? Give the parse-time difference.
5. Name the exchange protocols and what each is for (FIX, ITCH, OUCH, BOE, PILLAR).
6. Walk the order path from strategy signal to matching engine and the rough total round-trip.
7. What is distance equalization and why do exchanges enforce it?
8. What's the difference between a gateway and a matching engine?

## Colocation — `day_74_colocation.py`
1. What are the rack-layout principles for an HFT rack (where do critical servers, power, patch panel, airflow gaps go)?
2. Leaf-spine vs fat-tree — and what's the HFT preference for switch topology?
3. Why does fiber bend radius matter, and what's the rule for service loops?
4. How do you ensure A/B feed path independence — at which layers?
5. Why does NUMA affinity matter for NIC placement, and what's the penalty?
6. What is the power architecture for a mission-critical trading rack?
7. What is hot-aisle/cold-aisle containment and why does it matter for latency?
8. Why would an HFT firm avoid a Top-of-Rack switch, and what's the trade-off?

## Market Data Architecture — `day_75_market_data_architecture.py`
1. What are the four layers of the market-data pipeline?
2. How does a feed handler parse binary messages so fast (struct overlay), and what's the target latency?
3. Why use fixed-point instead of floating-point for prices?
4. Why is normalization needed and what does the internal representation look like?
5. How would you compute NBBO with minimum latency, and what are locked/crossed markets?
6. What's the difference between incremental and snapshot feeds, and the gap-recovery procedure?
7. How do you build an order book that handles 10M updates/sec?
8. Why use shared-memory ring buffers for internal distribution, and what's the limitation?

## Order Routing & FIX — `day_76_order_routing.py`
1. What is Smart Order Routing and what criteria does it use to pick a venue?
2. How does SOR minimize market impact?
3. Explain the FIX session layer vs application layer.
4. What is a drop copy and how does it avoid adding latency to the critical path?
5. What happens if a FIX session drops mid-order, and what is cancel-on-disconnect?
6. Compare the network message profiles of Market, IOC, FOK, and Iceberg orders.
7. What is order-acknowledgment latency (the "blind window") and why does it matter?
8. What is cancel-on-disconnect vs a kill switch?

## Redundancy & Failover — `day_77_redundancy_failover.py`
1. Compare active-passive vs active-active for trading systems, and which is used where?
2. What's the failover latency budget for HFT, and the components that consume it?
3. How is sequence-number state managed during failover to avoid duplicate/missed messages?
4. How does LACP (802.3ad) improve resilience, and which hash policy for HFT?
5. What is split-brain and why is it the most dangerous failure mode?
6. How do you prevent split-brain in a two-node cluster (quorum, witness, STONITH)?
7. What is STONITH and why is it needed?
8. How are heartbeats tuned — detection speed vs false positives?

## Microwave Networks — `day_78_microwave_networks.py`
1. Why is microwave faster than fiber over the same route? Name both compounding factors.
2. What is latency arbitrage and how do microwave networks enable it on the Chicago–NJ route?
3. What is the Fresnel zone and why does it matter for link design?
4. How does rain fade work, and why do higher frequencies suffer more?
5. Millimeter wave (60 GHz, E-band) vs traditional microwave — range, bandwidth, and HFT use?
6. How is per-hop relay delay a differentiator, and roughly what does a 20-hop Chicago–NJ chain add?
7. How do you design a microwave network for 99.999% availability?
8. What's the line-of-sight limit from Earth's curvature, and how is it computed for tower heights?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Exchange Connectivity
1. A dedicated physical fiber running directly from a participant's colo rack to the exchange infrastructure, with no shared switches. It removes switch hops and queuing/contention — avoiding even one switch hop (~300–500 ns) can be the difference between a fill and a miss.
2. Tier 1 cross-connect: direct fiber, ~150 ns, highest cost (HFT/market makers). Tier 2 managed switch port: shared exchange switches, ~1–5 µs (mid-freq). Tier 3 extranet/WAN: via carriers, ~1–10 ms, cheapest (investors, backup).
3. A/B are redundant market-data streams carrying identical sequenced data over independent infrastructure. The receiver runs both on separate NICs/cores, processes whichever copy of each sequence number arrives first, discards duplicates, and fills gaps detected on one feed from the other — reliability plus lower latency.
4. Binary protocols have fixed-size fields parsed by a struct overlay (pointer cast, no string scanning, no allocation) — ~10–50 ns vs ~1–5 µs for FIX (scanning delimiters, ASCII→int conversion, variable-length fields). A 20–100× difference that directly cuts order-to-wire latency.
5. FIX: text tag=value, universal, order entry / exec reports / drop copies, ~1–5 µs parse. ITCH: binary market-data (Nasdaq), fixed-size, ~10–50 ns. OUCH: binary order entry (Nasdaq), companion to ITCH. BOE: binary order entry for CBOE/Bats. PILLAR: NYSE's native binary gateway protocol.
6. Strategy signal → risk check (~50–200 ns) → order encode (~20–100 ns binary) → kernel-bypass network stack (~100–500 ns) → NIC TX (~50–100 ns) → fiber (~150 ns for 30 m) → gateway RX + validation (~200–1000 ns) → matching engine (~50–500 ns) → execution report back the same way. Total round-trip ~2–8 µs colocated.
7. Making all cross-connect cables the same length (adding fiber spools to shorter runs) so every participant has identical propagation delay regardless of rack location. Exchanges enforce it for fair access (Reg NMS-style fairness); verified with an OTDR.
8. The gateway is the entry point — it terminates participant TCP/UDP sessions, authenticates, enforces rate limits, validates message format, and routes valid orders inward, shielding the core. The matching engine maintains the order book, runs price-time-priority matching, generates trades, and produces market data.

## Colocation
1. Most latency-critical server closest to the fiber-entry patch panel; 1U airflow gaps between servers (thermal); hottest servers in the middle for airflow; power (PDUs/UPS) at the bottom; patch panel at the top (overhead fiber trays); dual PDUs on separate A+B feeds.
2. Leaf-spine: every leaf connects to every spine, exactly 2 predictable hops between racks, scales east-west. Fat-tree: access→aggregation→core, 3+ hops with oversubscription. HFT preference: minimize hops — ideally no switch (direct cross-connect), then single hop, then leaf-spine; avoid fat-tree.
3. Bending fiber below the minimum radius (~15–25 mm for SMF) causes macro-bending signal loss (and can degrade the link). Service loops (excess cable coiled for distance equalization) are coiled, never cut, and must keep radius ≥ the minimum — a 10-turn spool at 50 mm adds only ~0.1 dB.
4. At every layer: separate NICs (different PCIe slots/NUMA nodes), separate cross-connects (different fiber runs), separate cable trays/pathways, separate exchange source infrastructure, and separate processing threads/cores — so no single physical event can take out both feeds.
5. Each CPU socket has its own memory controller and PCIe root complex. If the NIC is on socket 1's bus but the app runs on socket 0, every DMA/interrupt crosses the QPI/UPI link, adding ~100–300 ns per access — huge for a feed handler doing millions of messages/sec. Keep NIC, thread, and memory on one NUMA node.
6. Dual-path power: two independent utility feeds through separate ATSes, each feeding independent UPS units, feeding separate PDUs; every server has dual PSUs on different PDUs. Diesel generators provide long-term backup, with the UPS bridging the 10–15 s gap until generators reach full power.
7. Racks are arranged so server fronts face a cold aisle and backs face a hot aisle, with containment panels preventing hot/cold air mixing. It matters because overheating triggers CPU thermal throttling — a frequency drop that directly adds nanoseconds to the critical path.
8. Every switch hop adds ~300–500 ns (cut-through) or 1–5 µs (store-and-forward). If the server's NIC ports can connect directly to exchange ports via cross-connects, the ToR switch is eliminated. Trade-off: less flexibility — adding connections needs NIC hardware changes rather than provisioning a switch port.

## Market Data Architecture
1. Feed Handling (protocol decode + A/B arbitration + seq validation + gap detection), Normalization (exchange formats → one internal representation), Distribution (internal pub/sub to consumers), Consolidation (cross-venue NBBO). Each optimized independently.
2. It casts the receive buffer to a typed struct pointer and reads fields by offset — no string parsing, no allocation, byte-order conversion inline. Target ~20–50 ns per message, throughput > 10M msg/sec, all on an isolated core with no hot-path allocation.
3. IEEE-754 float can't exactly represent many decimals (0.1 → 0.1000000015...), causing comparison failures (`price == 150.10` may be false), accumulated P&L rounding error, and non-deterministic cross-platform results. Fixed-point (int × 10⁻⁸) is exact, deterministic, and portable, with sub-penny precision.
4. Exchanges differ in symbol format, price scale, timestamp format, side encoding, and message types. Normalization maps all to one internal event (~45 bytes, cache-line-friendly): event_type, venue_id, symbol_id (pre-mapped for O(1) array index), order_id, side, fixed-point price (int64 × 10⁻⁸), quantity, local + exchange timestamps, flags — all numeric, no strings.
5. Keep a small per-venue BBO array (indexed by venue_id); on any venue update, refresh that entry and linear-scan all ~15–20 venues (~100–200 ns) for the new national best — faster than maintaining a sorted structure. Locked = best bid == best ask; crossed = best bid > best ask (arbitrage). Trading through NBBO is a Reg NMS violation.
6. Incremental = a stream of add/modify/delete/trade changes; you must process every message in order or the book is wrong (low bandwidth, continuous). Snapshot = the complete book at a point in time (high bandwidth), used for startup and gap recovery. On a gap: request the snapshot, then apply buffered incrementals with seq# > snapshot seq to catch up.
7. Use a flat price-level array indexed by tick offset from a base price (O(1) access, ~10K ticks covers a wide range); per level track total qty and order count (skip per-order tracking unless L3 needed); cache a BBO pointer updated only on top-of-book change; keep structures in L1/L2 cache; struct overlays, no allocation; pin the thread to an isolated core — ~50–100 ns/update.
8. SPSC/SPMC shared-memory ring buffers give the lowest IPC latency (~30–100 ns): producer writes memory, consumers read the same physical pages — no syscalls, context switches, or copies, lock-free via atomic sequence counters. Limitation: all processes must be on the same physical server (fine for colocated HFT).

## Order Routing & FIX
1. SOR decides *where* to send an order for best execution across fragmented venues. Criteria: best price (Reg NMS/NBBO), execution speed, liquidity depth, maker/taker fee structure, dark-pool access, and historical fill probability per venue/symbol.
2. Three mechanisms: dark-pool routing hides order intent from the lit market (prevents front-running); order splitting distributes quantity across venues so no venue shows full size; and latency-optimized routing gets fills in before competitors can react to information leaked by partial fills.
3. The session layer manages the connection lifecycle — Logon, Logout, Heartbeat, and sequence numbers guaranteeing ordered reliable delivery on top of TCP (infrastructure). The application layer carries business messages — New Order, Execution Report, Cancel. The split lets you restart a session and recover missed app messages via sequence-number gap-fill without losing orders or fills.
4. A real-time copy of execution reports sent to a secondary (risk/compliance) system over a *separate, independent* FIX session. The exchange publishes the fill to both the trading session and the drop-copy session in parallel; the trading gateway processes its fill immediately and never waits for the drop copy, so its latency is absorbed by the risk system, not the trading path.
5. The order's state is preserved on the exchange. On reconnect both sides compare sequence numbers and the lagging side requests a resend; fills during the outage replay as Execution Reports. The danger is the firm can't cancel/modify "dark" but live orders during the disconnect — hence cancel-on-disconnect, an exchange feature that auto-cancels all open orders if the session drops.
6. Market: order→ack→fill = 3 msgs. IOC: order→ack→partial_fill→cancel_ack = ~4 msgs (sweeps liquidity). FOK: order→ack→fill OR reject = 3 msgs (all-or-nothing). Iceberg: order→ack→fill→fill→... = many msgs as the visible slice refills from the hidden reserve.
7. The time between sending an order and receiving the ack — the window where the firm doesn't know the order's state: the market can move against it, risk limits can't account for the pending order, and the strategy can't decide on the next order. Minimizing it drives co-location, kernel bypass, binary protocols, and FPGA gateways.
8. Cancel-on-disconnect is exchange-side: the exchange auto-cancels all open orders for a session if it drops (fast, no round-trip, but coarse). A kill switch is firm-side: the risk system explicitly sends cancels for all open orders (slower, but granular/controlled).

## Redundancy & Failover
1. Active-passive: one node does everything, the other is a hot standby; clean cutover, simpler — used for **order entry** (avoids duplicate orders). Active-active: both process traffic (better utilization, can halve latency by partitioning symbols) but needs conflict resolution/state sync — used for **market-data processing** (both consume multicast independently).
2. Target < 1 ms for competitive strategies (FPGA-assisted < 50 µs). Components: failure detection via heartbeat (~100–600 µs), state validation on standby (~50–200 µs), VIP migration via gratuitous ARP (~100–500 µs), TCP session re-establishment (~500–2000 µs), sequence reconciliation (~100–500 µs).
3. The active node continuously replicates its last-sent and last-confirmed sequence numbers to the standby (synchronous write-ahead log). On failover the standby compares its last-known sequence to the exchange's last-confirmed, fills gaps by exchange retransmission or journal replay, and must never re-send a confirmed message (duplicate-order risk) nor skip an unconfirmed one (missed-fill risk).
4. LACP (802.3ad) bonds multiple physical links into one logical link; if a link fails, traffic redistributes across the rest within microseconds (carrier-loss detection) — redundancy plus bandwidth. Use Layer 3+4 (src/dst IP + port) hashing for the best flow distribution across links.
5. Split-brain = both nodes believe they're the active node, producing duplicate orders and conflicting state — potentially catastrophic financial loss. It's the most dangerous mode because rogue orders can hit the exchange.
6. A two-node cluster can't form a majority alone, so add a lightweight witness/tiebreaker node that votes but doesn't process traffic — whichever node reaches the witness first wins. Combine with STONITH fencing (forcibly power off the loser) so both can't act as primary; on lost quorum a node halts trading and cancels open orders.
7. STONITH = "Shoot The Other Node In The Head" — a fencing mechanism that forcibly powers off or isolates a suspect node (via IPMI/BMC) before the survivor takes over. Without it a zombie node with network issues could keep processing orders while the new primary also does, causing split-brain.
8. Heartbeat interval (100 µs–1 ms) × miss threshold (3–5) sets detection time; e.g., 200 µs × 3 = 600 µs. Aggressive intervals detect fast but risk false positives from transient jitter. Prevent them with multiple heartbeat paths (network + shared memory + PCIe), adaptive thresholds, witness confirmation, and never failing over on a single miss.

## Microwave Networks
1. (a) Propagation speed: light in fiber travels ~0.67c (glass refractive index ~1.47) vs microwave in air ~0.997c — a ~49% per-km advantage. (b) Path geometry: fiber follows roads/rights-of-way (15–40% extra distance) while microwave goes near-straight tower-to-tower. Combined on Chicago–NJ: ~6.55 ms fiber vs ~3.94 ms microwave.
2. Latency arbitrage exploits the time difference in receiving correlated market info at two venues; a firm that gets CME (Chicago) data at its NJ engine first can trade NYSE before competitors react. Microwave gives ~2.6 ms one-way (~5.2 ms round-trip) advantage over fiber on Chicago–NJ, creating thousands of profitable windows per day.
3. An ellipsoidal region around the direct line-of-sight path; radio waves spread and reflections within it can interfere. First-zone radius at midpoint r1 = 17.32·√(d/(4f)) (d km, f GHz). At least ~60% must be clear of obstacles or diffraction loss (6–20 dB) sets in — driving required tower height; higher frequencies have smaller zones (easier to clear).
4. Rain fade is signal attenuation from raindrops scattering/absorbing microwave energy, following a power law γ = k·R^α (R = rain rate). Higher frequencies suffer far more: at 50 mm/hr, 6 GHz loses ~0.18 dB/km but 38 GHz loses ~6.5 dB/km (~36× worse). Links use 30–40 dB fade margin and path diversity so one rain cell doesn't down all paths.
5. mmWave has massive bandwidth (250 MHz–9 GHz) but very short range: 60 GHz (V-band, unlicensed) ~1–2 km with severe oxygen absorption (~15 dB/km); E-band 70–80 GHz (light-licensed) ~3–10 km, highly directional. Used for last-mile links between colo facilities and backbone towers, not long-haul — where traditional 6–42 GHz microwave (30–80 km hops) is used.
6. Each relay tower digitally regenerates and retransmits, adding ~3–5 µs of processing delay (mmWave ~1–3 µs) — a key differentiator between competing networks. A ~20-hop Chicago–NJ chain adds ~80 µs of relay delay on top of ~4,043 µs propagation, so minimizing hop count matters.
7. Path diversity (2+ geographically separated routes so one weather cell can't down both), frequency diversity (lower 6–11 GHz band on one path for rain resilience), always-hot fiber backup with sub-100-µs failover, adaptive modulation (drop to QPSK during rain, trading bandwidth for margin), generator-backed tower sites, and 24/7 NOC monitoring. Two 99.9% paths combine to 99.9999%.
8. Earth's curvature limits single-hop line-of-sight; radio horizon for a tower of height h (m) is d ≈ 4.12·√h km, and for two towers max_distance = 4.12·(√h1 + √h2). E.g., two 60 m towers → 4.12·(7.75+7.75) ≈ 63.8 km. Tower height must also add Fresnel-zone clearance plus the curvature bulge at midpoint.
