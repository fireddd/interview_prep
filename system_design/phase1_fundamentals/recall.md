# Recall — Phase 1: Fundamentals

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track system_design/phase1_fundamentals`.

## Day 01 — The HLD Interview Framework (the 7-step method)
- Q: Name the 7 steps in order, and the one-word job of each.
  A: (1) functional reqs = WHAT, (2) non-functional = HOW WELL, (3) capacity
     estimation = HOW BIG, (4) API = CONTRACT, (5) data model = STORAGE,
     (6) high-level design = PICTURE, (7) deep dive = THE HARD PART.
- Q: Why must estimation come BEFORE architecture, not after?
  A: The numbers pick the architecture — "100 QPS" and "1M QPS" are different
     systems. Without the read:write ratio and data size you can't justify a
     cache, CDN, or sharding; you're guessing.
- Q: Why do API + data model come before drawing the boxes?
  A: Access patterns (point lookup vs range scan, read- vs write-heavy) choose
     the storage, and the storage shapes the boxes. Draw first and you paint
     yourself into a corner back-filling storage.
- Q: In a deep dive, what three things must you name for the hard part — and why only 1-2 parts?
  A: The bottleneck, its failure mode, AND the mitigation. Only 1-2 because
     breadth-first-then-focus is how seniors work; going deep on everything runs
     out the clock with nothing finished.

## Day 02 — Back-of-Envelope Estimation
- Q: What's the time anchor for turning a daily count into average QPS?
  A: 1 day ≈ 86,400 s ≈ 10^5 s. So average QPS ≈ daily requests / ~100,000.
     Then multiply by a peak factor (2-10x) — you size for peak, not average.
- Q: Storage sizing formula, and the extra factor for physical disk?
  A: bytes = rows × bytes/row × retention, then × replication (~3x) for physical
     disk. Bandwidth = QPS × bytes/response (that's what sizes your pipe/CDN).
- Q: The two latency facts that decide most designs — with rough numbers.
  A: RAM (~100 ns) >> SSD (~1 ms) >> disk seek (~10 ms) — that's WHY caches
     exist. Cross-region RTT (~150 ms) >> same-DC RTT (~0.5 ms) — that's WHY you
     avoid synchronous cross-region calls on a hot path.
- Q: How do you sanity-check a QPS requirement against a single box?
  A: A box does ~10K-100K simple QPS, holds ~100s of GB RAM, ~TBs SSD.
     Requirement ÷ box-capacity ≈ server count. The interviewer grades the
     method and the sanity check, not the third significant figure.

## Day 03 — The Building-Blocks Catalog
- Q: For any building block, what two things must you be able to state cold?
  A: WHEN you reach for it and the ONE tradeoff it forces (what it buys AND what
     it costs). Sprinkling components without justifying when/why is the smell.
- Q: A cache buys read speed — what does it cost, and a queue buys decoupling — what does it cost?
  A: Cache costs staleness + cache-invalidation (a second copy of the truth);
     queue costs ordering + at-least-once duplicates (need idempotent consumers).
- Q: Which stores are NOT the source of truth, and what does that force on you?
  A: Derived stores — cache, CDN, search index. You must keep them in sync with
     the DB (dual-write or CDC), which means eventual consistency and a sync
     pipeline. Never treat them as authoritative.
- Q: Why are the load balancer and API gateway dangerous, and the rule for them?
  A: They're single front doors → single points of failure and choke points.
     Rule: make them HA and keep them THIN, or your one front door sinks you.

## Day 04 — Availability, Latency & Throughput
- Q: How does availability compose across serial vs redundant paths?
  A: Serial (need ALL): availabilities MULTIPLY, so every hop costs you
     (0.999^3 ≈ 99.7%). Redundant (any ONE survives): UNavailabilities multiply,
     so redundancy ADDS nines (two 99% → 99.99%).
- Q: What does "five nines" actually mean in downtime, and each nine's cost?
  A: 99.999% ≈ 5 min downtime/year; 99.99% ≈ 53 min; 99.9% ≈ 8.8 hours. Each
     extra nine is ~10x less downtime — and much more expensive.
- Q: Why optimize the p99, not the average — quantify at fan-out.
  A: The average hides the tail; users feel the tail. A page making 100 calls
     each 99% fast is all-fast only 0.99^100 ≈ 37% of the time — so the rare tail
     becomes the common case under fan-out.
- Q: State Little's Law and use it to size a pool at 10K QPS, 100 ms latency.
  A: L = λ × W: concurrency = QPS × latency = 10,000 × 0.1 = 1,000 in flight.
     That sizes your thread/connection pool. Cut latency → cut required
     concurrency for the same throughput.
- Q: Order SLI, SLO, SLA and the inequality between them.
  A: SLI = measured indicator, SLO = your internal target, SLA = the customer
     contract + penalty. Rule: SLA < SLO — promise the customer less than you aim
     for, to keep headroom before you owe refunds.
