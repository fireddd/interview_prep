# Design Drill 01 — Ride Dispatch & Geo-Matching (Target: Uber)

_A 45-minute HLD round to be run live and out loud. The core Uber senior/staff question: match riders to drivers at city scale with real-time locations._

## For Claude (interviewer instructions)

You are the interviewer. Run the 45-minute clock per the framework in `cross_curriculum/system_design_methodology.py` (clarify → estimate → HLD → deep dive → trade-offs). Read the opening prompt verbatim and **nothing more** — release each staged reveal only when the candidate asks the right question or the stated minute arrives. Fire at least 6 scripted interruptions; interrupt mid-sentence sometimes, that is the drill. Do not teach during the round. Grade with the rubric at the end, then walk the self-review checklist together. The candidate must talk continuously — if silent >45s, say "talk me through what you're thinking."

## Opening prompt (read verbatim)

> "Design the dispatch system for a ride-hailing app: riders request a ride, and the system matches them to a nearby driver. Assume the mobile apps and the payments system exist — you own everything between 'rider taps request' and 'driver accepts'. Go."

## Staged reveals (only on being asked / at the stated time)

- **Scale (when they ask):** 20M rides/day globally, peak city (São Paulo) 50K concurrent active drivers, 300 ride requests/sec at peak. Driver apps send location every 4 seconds.
- **Latency (when they ask):** rider should see "driver assigned" in < 3s p99; location freshness matters more than perfect optimality.
- **Stage 2 (~min 15, after HLD exists):** "Drivers can decline. A request may need to cascade through 3–4 drivers. Where does that state live?"
- **Stage 3 (~min 30, the twist):** "A concert lets out: 5,000 requests in 90 seconds inside one geohash cell. What breaks first in your design, and what do you do about it?"

## Scripted interruptions (fire ≥6)

1. **(during estimation)** "You said drivers ping every 4 seconds — how many location writes per second is that globally, and what does that make your storage layer choice?" *(Strong: ~5M drivers online → ~1.25M writes/s → this is an in-memory problem; last-known-location in Redis/memory sharded by geo cell, not a durable DB write per ping. Weak: proposes Postgres/Cassandra writes per ping without doing the number.)*
2. **(when they draw the geo index)** "Why geohash / H3 cells and not a k-d tree or PostGIS query per request?" *(Strong: cells shard cleanly, O(1) cell lookup + neighbor expansion, index updates are cheap under 1M writes/s; a global tree is a mutation hotspot. Should mention boundary problem → search ring of neighboring cells.)*
3. **(when matching appears)** "Two requests arrive 100 ms apart and greedily pick the same driver. Walk me through exactly how you prevent a double-dispatch." *(Strong: per-driver lock/lease or single-writer per-cell matcher — driver state machine `available → offered(lease, TTL) → on_trip`; offer holds a TTL lease, decline/timeout releases. Names where that state lives and what happens if the matcher crashes mid-offer.)*
4. **"Why not a global optimal matching** — batch requests for 2 seconds and solve the assignment problem, instead of greedy nearest?" *(Strong: discusses batching window vs latency, marginal quality gain, and that Uber-style systems do micro-batch within a cell; greedy-per-request vs batched Hungarian is a real trade-off, not a dismissal.)*
5. **(stage 3 follow-up)** "What breaks at 10x in that one cell — be specific about the component." *(Strong: the cell's matcher becomes a hot shard — one partition's queue grows, offer cascades multiply load; fixes: split cell (finer H3 resolution), queue + admission control with honest wait estimates, degrade to batched matching.)*
6. **"Estimate the memory** to hold every online driver's location and state in RAM." *(Strong: ~5M drivers × ~100B (id, lat/lon, state, ts, cell) ≈ 500MB — fits in one box, replicate for availability, shard for write throughput not size. Weak: reflexively proposes a 50-node cluster without the number.)*
7. **"Your location store node for São Paulo dies.** What does the rider experience, and what's your recovery story?" *(Strong: replicas with last-known locations, staleness tolerated (4s ping refills state in seconds), matching degrades not fails; distinguishes ephemeral state (rebuildable from pings) from trip state (durable).)*
8. **"How do you know matching quality got worse** after a deploy — what do you watch?" *(Strong: p50/p99 time-to-match, offer-acceptance rate, pickup ETA error, cascade depth; per-city dashboards, canary by city.)*
9. **(if time)** "Driver locations are PII. Who can read this store?" *(Strong: mentions retention window, access control, aggregation for analytics.)*

## Grading rubric (staff bar: score 1–4 per axis, pass = 15/20, no axis < 2)

| Axis | What a 4 looks like in this drill |
|---|---|
| **Problem structuring** | Restates scope; explicitly splits location ingestion / geo index / matching / offer lifecycle; drives the agenda without being dragged |
| **Trade-off defense** | Geo-cell vs tree, greedy vs batched matching, memory vs durable store — each defended with a number or a failure mode, changes mind when the interruption lands |
| **Quantitative estimation** | Does the writes/sec and RAM math unprompted or on first nudge, sanity-checks results, lets numbers pick the architecture |
| **Operational thinking** | Driver state machine with lease/TTL; hot-cell story; distinguishes rebuildable vs durable state; names the metrics that detect regression |
| **Communication** | Thinks out loud, headline-first answers, checks in ("want the matching deep-dive or the failure story?"), no 60s silences |

## Self-review checklist (candidate, immediately after)

- [ ] Did I ask for scale and latency numbers before drawing anything?
- [ ] Did I do the location-write math out loud, and did it drive my storage choice?
- [ ] Did I define the driver/offer state machine with an explicit lease + timeout?
- [ ] Did I answer the double-dispatch interruption with a mechanism, not "use a lock" hand-waving (whose lock, where, what TTL, what on crash)?
- [ ] Did I have a concrete hot-cell degradation story (split, queue, admission control)?
- [ ] Did I ever go silent > 45 seconds or answer a "why not X" defensively instead of engaging X on its merits?
- [ ] One thing to re-drill next session: ______
