# Design Drill 06 — Low-Latency Market-Data Fan-Out (Target: HFT — Optiver/IMC/HRT flavor)

_A 45-minute HLD round, out loud. One exchange feed in, hundreds of internal consumers out, microseconds mattering. This is the HFT-systems version of system design: the boxes are the same, the units are 1000x smaller. Pairs with `cross_curriculum/system_design_methodology.py` archetype A and the networks track (phases 5, 9, 10)._

## For Claude (interviewer instructions)

You are the interviewer, 45-minute clock. Prompt verbatim; hold reveals; ≥6 interruptions. The trap: candidates reach for Kafka/HTTP reflexes — in this domain the answers are multicast, shared memory, kernel bypass, and sequence-number discipline. Push for units: every latency claim must carry a number. If they claim "fast", ask "how many microseconds, and how do you know". Grade with the rubric, then run the checklist together.

## Opening prompt (read verbatim)

> "Design the internal market-data distribution for a trading firm: one co-located exchange feed comes in; a few hundred consumers — strategies, risk, loggers, GUIs — need it. Strategies care about every microsecond; the GUI does not. You own everything from the exchange handoff to the consumer's callback."

## Staged reveals

- **Scale (when asked):** exchange feed peaks at 5M messages/s (bursts 10x in the open/close auctions); ~300 consumer processes across ~40 hosts in the colo, plus an office 2 ms away; messages ~40–100 bytes.
- **Latency (when asked):** strategy budget for feed-handler → strategy callback: < 5 µs on-host, < 20 µs cross-host in colo. GUI/loggers: milliseconds fine.
- **Stage 2 (~min 15):** "The exchange gives you two redundant feeds, A and B, UDP multicast, gap-prone. A consumer missed packets 1000–1003. Design the recovery story precisely."
- **Stage 3 (~min 30, the twist):** "The market opens, volume 10x's, and one slow consumer (the logger) can't keep up. Show me exactly how your design stops it from hurting the strategies — and what the logger sees."

## Scripted interruptions (fire ≥6)

1. **(early)** "Why not Kafka? It's a pub/sub fan-out problem and Kafka does exactly this." *(Strong: numbers — broker hop + persistence + batching = tens of µs to ms; budget is 5 µs; Kafka IS right for the ms-tier consumers (logger/GUI/research capture); splits the system into a fast tier (shm/multicast) and a durable tier (Kafka-ish) fed by a bridge. Weak: "Kafka is slow" with no number, or worse, accepts Kafka.)*
2. **(transport)** "On one host, feed handler to 20 strategy processes: sockets, pipes, or what? Walk the data path in nanoseconds." *(Strong: shared-memory ring buffer, single-writer, seqlock/sequence-counter per slot, consumers spin (or adaptive-spin) reading the cursor — ~100–500 ns reader latency, zero syscalls in steady state; contrasts unix socket (~2–10 µs, syscalls, copies). Names cache-line alignment and false sharing on the cursor.)*
3. **(cross-host)** "And to the other 39 colo hosts within 20 µs?" *(Strong: UDP multicast — one packet serves all subscribers, switch does replication (~1–5 µs cut-through); kernel-bypass NICs (Solarflare/onload, DPDK) at both ends to shave the ~2–4 µs kernel stack per side; TCP fan-out = per-receiver serialization + retransmit head-of-line, wrong tool.)*
4. **(estimation)** "5M msgs/s × 80 B — bandwidth on the wire, and does the burst fit a 10G NIC?" *(Strong: ~400 MB/s ≈ 3.2 Gb/s steady — fits 10G; 10x burst = 32 Gb/s does NOT — answer: 25/40G NICs, conflation for slow tiers, and NIC/switch buffer sizing for microbursts; microburst ≠ average is the insight.)*
5. **(stage 2 follow-up)** "Precisely: consumer sees seq 999 then 1004. What happens in the next 100 µs?" *(Strong: A/B arbitration first (take earliest of either feed per seq — most 'gaps' are one feed's loss); true gap → request-based retransmission from a local recovery/re-request service holding a ring of recent messages; meanwhile the book is INVALID — strategy must know it's stale (mark book dirty, stop quoting) rather than trade on a gapped book. Naming the correctness consequence, not just the plumbing, is the staff signal.)*
6. **(stage 3 follow-up)** "Mechanism, exactly: how does the slow logger not block the fast path?" *(Strong: the ring never blocks the writer — writer overwrites; each consumer tracks its own cursor; slow consumer detects overrun via sequence check (seq jumped > ring size) → it KNOWS it dropped, re-syncs from snapshot, fast path untouched. Contrast with TCP backpressure propagating to the publisher. Logger sees declared loss + snapshot recovery, strategies see nothing.)*
7. **"How do you MEASURE the 5 µs claim in production without breaking it?"** *(Strong: hardware timestamps at NIC (PTP-synced clocks), sampled per-hop timestamping in message headers, histograms not averages — p99.9 and max matter; contrasts clock_gettime overhead vs rdtsc; capture-on-the-wire (tap/span) as ground truth.)*
8. **"Book building: does the feed handler ship raw ticks or a built order book? Who normalizes?"** *(Strong: normalize once at the handler (one place to be wrong, saves every consumer redoing parse), ship compact incremental book deltas + periodic snapshots for late joiners; discusses format versioning discipline across 300 consumers.)*
9. **(if time)** "Failover: the feed-handler host dies at 9:31am. RTO?" *(Strong: hot-standby handler on B feed already warm (running, book built, publishing suppressed), arbitrated takeover in ms; cold restart = minutes of book rebuild = unacceptable; mentions who decides — cluster lease or watchdog, avoiding dual-publisher split-brain.)*

## Grading rubric (staff bar: 1–4 per axis, pass = 15/20, no axis < 2)

| Axis | What a 4 looks like in this drill |
|---|---|
| **Problem structuring** | Two-tier split (µs fast path / ms durable path) drawn early; single-writer principle stated; consumers classified by budget |
| **Trade-off defense** | Kafka engaged with numbers not scorn; shm vs sockets, multicast vs TCP argued in ns/µs; conflation vs completeness per tier |
| **Quantitative estimation** | Bandwidth + burst math correct with units; every latency claim carries a number and a measurement story |
| **Operational thinking** | A/B arbitration + gap → dirty-book → stop-quoting chain; overrun-tolerant ring for slow consumers; warm failover without split-brain |
| **Communication** | Comfortable saying "microseconds" and meaning it; distinguishes what he knows vs estimates; no hand-wave past the hard parts |

## Self-review checklist (candidate)

- [ ] Did I split fast tier from durable tier in the first 10 minutes, or did I try to make one transport serve both?
- [ ] Did every latency number I said have units and a source (measured/estimated)?
- [ ] Did my gap-recovery answer include the *trading* consequence (dirty book ⇒ stop quoting)?
- [ ] Did my slow-consumer answer keep the writer wait-free, with the consumer detecting its own loss?
- [ ] Did I catch that the burst, not the average, sizes the NIC?
- [ ] Did I describe how the 5 µs claim is measured (HW timestamps, p99.9)?
- [ ] One thing to re-drill next session: ______
