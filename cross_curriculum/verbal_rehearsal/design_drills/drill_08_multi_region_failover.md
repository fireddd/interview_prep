# Design Drill 08 — Multi-Region Failover (Target: senior/staff loop at any large-scale shop; Uber/Databricks both ask it)

_A 45-minute HLD round, out loud. Take a working single-region product and survive a region loss. The drill where candidates discover that "active-active" is a sentence, not a design — and where RPO/RTO numbers either exist or the answer doesn't._

## For Claude (interviewer instructions)

You are the interviewer, 45-minute clock (framework: `cross_curriculum/system_design_methodology.py`). Prompt verbatim; hold reveals; ≥6 interruptions. The traps: (1) hand-waved "active-active" without confronting write conflicts, (2) failover designs that have never heard of failBACK, (3) no RPO/RTO numbers. Force a commitment early: "active-passive or active-active — commit." Grade with the rubric, then walk the checklist together.

## Opening prompt (read verbatim)

> "We run a payments-adjacent SaaS in one cloud region: API tier, Postgres, Redis, Kafka, object storage. A region-wide outage last quarter cost us 6 hours. The board mandates surviving a full region loss. Design multi-region. You choose the strategy — but you'll defend it."

## Staged reveals

- **Business targets (when asked — make them ask):** RTO 15 minutes, RPO ≤ 30 seconds for transactional data; analytics can lose an hour. Budget exists but doubling infra cost needs justification.
- **Workload (when asked):** 30K req/s reads, 4K req/s writes; Postgres 8TB; Kafka 200MB/s in; customers are 70% US / 30% EU; some EU customers have data-residency clauses.
- **Stage 2 (~min 15):** "Region A's network is degraded — 30% packet loss, not dead. Health checks flap. Who decides to fail over, on what signal, and what stops a split-brain where both regions think they're primary?"
- **Stage 3 (~min 30, the twist):** "Failover happened at 14:02. RPO was 30s, so up to 30s of acknowledged writes are gone — including some payment confirmations. Region A comes back at 15:30 *with that data on disk*. Design the failback and the reconciliation of the orphaned writes."

## Scripted interruptions (fire ≥6)

1. **(early, force commitment)** "Active-passive or active-active? Commit, and give me the one-sentence reason." *(Strong: commits — e.g. active-passive-warm for the transactional core (single-writer Postgres avoids conflict resolution; RTO 15 min permits promotion) with active-active for stateless/read tiers; the reason is about WRITE CONFLICTS, not fashion. Weak: "active-active is best practice".)*
2. **"Your RPO is 30 seconds. Postgres sync or async replication cross-region? Do the physics."** *(Strong: cross-region RTT 60–80 ms → synchronous commit adds that to EVERY write and couples regions' availability — violates the point of the exercise; async with monitored replication lag < 30s meets stated RPO by construction; names the honest consequence: acknowledged-write loss on failover, which foreshadows stage 3. Semi-sync/quorum-across-3-regions as the expensive alternative if RPO must → 0.)*
3. **(estimation)** "Size the standby: what's the replication bandwidth, and what does the warm region cost relative to primary?" *(Strong: WAL ~ write volume: 4K writes/s × ~1–2KB ≈ 5–10MB/s Postgres + 200MB/s Kafka mirror — Kafka dominates, ~1.7Gb/s sustained cross-region, that's the cost line item; warm standby ≈ 40–60% of primary cost (full data, reduced compute) vs 100%+ for active-active; ties cost back to the board's mandate.)*
4. **(stage 2 follow-up)** "Be exact: what breaks the tie so both regions can't both be primary?" *(Strong: an external arbiter — third-region/witness quorum for leader lease, or human-in-the-loop with an enforced mechanism: the OLD primary demotes itself when it loses the lease/quorum (fencing: revoke write credentials, kill VIP, STONITH-style), because a partitioned primary can't be trusted to see the decision. Health-check flapping → hysteresis + failover requires sustained signal + manual confirm for a 15-min RTO. Fencing is the word to listen for.)*
5. **"Redis and Kafka don't fail over like Postgres. Walk each." *(Strong: Redis = cache → REBUILD in region B, don't replicate (except if used for sessions/locks — then that state was a design smell; move it to the DB or accept re-login); Kafka = MirrorMaker/cluster-linking with OFFSETS NOT PRESERVED by default → consumers in B need offset translation or idempotent reprocessing; naming the offset problem is the senior/staff separator.)*
6. **"DNS failover: you flipped the record with a 60s TTL. When does traffic actually move?"** *(Strong: TTLs are honored unevenly (resolvers/ISPs cache longer, mobile stacks worse) — minutes-to-hours tail; that's why anycast/global load balancer with health-based routing beats DNS flips for a 15-min RTO; DNS as the fallback layer only.)*
7. **(stage 3 follow-up)** "The orphaned 30 seconds — walk the reconciliation concretely." *(Strong: old primary's WAL beyond the standby's promotion point is extracted (pg_rewind divergence point / WAL dump), NOT blindly replayed — those writes may conflict with post-failover writes; produce a diff of orphaned transactions → per-class handling exactly like a payments recon: idempotency keys make replays safe, conflicts go to an exception queue with business rules (duplicate payment confirmation → dedupe by idempotency key; genuinely lost confirmation → customer-visible repair + comms). Bonus: this is why the payment API's idempotency (drill 07) is a DR feature.)*
8. **"Failback: do you return to region A at all? When, how?"** *(Strong: failback is a SECOND failover — planned, off-peak, rehearsed, with A resynced as a replica first and data-residency traffic re-pinned; many shops stay in B and make A the new standby; the reflex "failback is optional, symmetry is the goal" is the staff signal.)*
9. **"How do you know any of this works — before the outage?"** *(Strong: game days / periodic real failover drills of the standby path (quarterly, in production, announced then unannounced), continuous replication-lag and restore-test monitoring, runbooks with named deciders; "untested DR is fiction" attitude.)*
10. **(if time)** "The EU data-residency customers — what does region loss mean for THEM?" *(Strong: residency pins their data to EU region(s) — their DR must be EU-to-EU, a second EU region or degraded read-only mode; global failover and residency are separate constraint sets that intersect, and he says so plainly.)*

## Grading rubric (staff bar: 1–4 per axis, pass = 15/20, no axis < 2)

| Axis | What a 4 looks like in this drill |
|---|---|
| **Problem structuring** | Commits to a strategy per tier (stateless vs cache vs log vs DB) instead of one slogan; asks for RTO/RPO before designing |
| **Trade-off defense** | Sync-vs-async decided by RTT physics against the stated RPO; cost of warm standby vs active-active quantified against board mandate |
| **Quantitative estimation** | Replication bandwidth (Kafka-dominated) and standby cost fraction computed; DNS TTL tail behavior known |
| **Operational thinking** | Fencing + witness for split-brain; offset translation for Kafka; orphaned-write reconciliation via idempotency; failover *rehearsals* |
| **Communication** | Commits when pushed, revises when the flapping scenario lands, keeps the board's cost frame in view throughout |

## Self-review checklist (candidate)

- [ ] Did I ask for RTO/RPO before proposing anything? (If the interviewer had to volunteer them, that's a miss.)
- [ ] Did I commit to a per-tier strategy in one sentence each — and was Postgres's the write-conflict argument?
- [ ] Did my split-brain answer contain fencing (a mechanism the dying primary can't ignore), not just "a health check decides"?
- [ ] Did I know Kafka mirroring loses offset continuity, and Redis should usually be rebuilt not replicated?
- [ ] Did my stage-3 answer connect orphaned writes to idempotency keys and an exception queue?
- [ ] Did I treat failback as its own rehearsed operation?
- [ ] One thing to re-drill next session: ______
