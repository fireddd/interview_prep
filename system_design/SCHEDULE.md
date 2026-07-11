# High-Level System Design — Study Schedule

**Target loops**: Uber, DE Shaw, and general senior SWE system-design rounds
(also Amazon, Google, Meta, Stripe, Airbnb, Databricks).

**Format**: 28 content days across 6 phases, each phase with a capstone. Concepts
ship with runnable in-process models. ~14 weekends at ~2 lessons/weekend.

**Language**: Python 3 standard library only. The models simulate the *behavior*
of a component (load balancer, cache, rate limiter, hash ring, timeline fan-out)
so you can watch a tradeoff appear in the numbers.

---

## How to Use This Curriculum

```
Weekend rhythm:
  Session 1 → read content/day_NN_*.py, RUN it, read the model's output.
  Session 2 → do the exercise; for case studies, produce the 7-step frame
              before revealing the reference design.
  Phase end → answer interview_questions.md from cold memory, out loud.
```

---

## Fast-Track Order (high interview-yield first)

1. **Phase 1** — the framework + estimation. Non-negotiable; it's the skeleton
   of every answer.
2. **Phase 5** — case studies. This is what you're actually asked; start early
   and keep returning.
3. **Phase 2** — scaling (LB, caching, sharding). The vocabulary of every design.
4. **Phase 4** — reliability & consistency (CAP, idempotency, saga).
5. **Phase 3** — communication (APIs, queues, realtime, rate limiting).

Do Phase 1, then interleave one Phase-5 case study per weekend while working
through Phases 2–4 for the supporting depth.

---

## Phase 1 — Fundamentals (Days 1–4)

| Day | Topic | What it covers |
|----|-------|----------------|
| 1 | The HLD interview framework | The 7-step method; requirements → estimation → API → data → HLD → deep dive → bottlenecks |
| 2 | Back-of-envelope estimation ⭐ | QPS, storage, bandwidth; powers-of-two & latency numbers every programmer should know — runnable calculators |
| 3 | Building blocks catalog | LB, cache, CDN, queue, DB, blob store, search index, coordination service — what each is and when |
| 4 | Availability, latency & throughput | The nines, SLA/SLO/SLI, p50/p99 tail latency, Little's Law, redundancy math |

## Phase 2 — Scaling (Days 5–9)

| Day | Topic | What it covers |
|----|-------|----------------|
| 5 | Scale 0 → millions | Single box → stateless app tier → read replicas → cache → shard; where state goes |
| 6 | Load balancing | L4 vs L7, round-robin/least-conn/hash, health checks, sticky sessions — runnable LB sim |
| 7 | Caching | Cache-aside/read-through/write-through/write-back, eviction, TTL, **stampede/thundering herd**, CDN — runnable |
| 8 | Consistent hashing | Why modulo-N breaks on resize; virtual nodes; ring rebalancing — runnable ring |
| 9 | Database scaling | Replication, sharding & the partition key, federation, denormalization (bridges to `dbms/`) |
| 9b | Multi-region & cell-based architecture | Active-passive vs active-active (RTO/RPO, conflict resolution), geo-DNS/anycast, cells & shuffle sharding for blast-radius containment — runnable cell router |

## Phase 3 — Communication & Data Flow (Days 10–13)

| Day | Topic | What it covers |
|----|-------|----------------|
| 10 | API design | REST resources, pagination, idempotency, versioning; REST vs gRPC vs GraphQL |
| 11 | Message queues & streaming | Queue vs log (Kafka), pub/sub, delivery semantics, consumer groups, backpressure, DLQ — runnable |
| 12 | Realtime delivery | Long-poll vs SSE vs WebSocket, push vs pull, presence, ordering |
| 13 | Rate limiting | Token bucket, leaky bucket, fixed/sliding window, distributed rate limiting — runnable |

## Phase 4 — Reliability & Consistency (Days 14–17)

| Day | Topic | What it covers |
|----|-------|----------------|
| 14 | CAP & PACELC | Consistency models (strong/eventual/causal/read-your-writes), the real tradeoff under partition |
| 15 | Consensus & quorums | Replication, quorum (R+W>N), leader election, Raft at HLD altitude — runnable quorum |
| 16 | Fault tolerance | Timeouts, retries + backoff + jitter, **circuit breaker**, bulkhead, graceful degradation — runnable |
| 17 | Data integrity across services | 2PC vs **saga**, the outbox pattern, idempotency keys, exactly-once as an illusion |
| 17b | Change data capture (CDC) | The dual-write problem, log-based CDC (Debezium tailing the WAL/binlog), CDC vs polling, at-least-once + idempotent apply — runnable WAL-tailing pipeline |

## Phase 5 — Case Studies (Days 18–25)

| Day | System | The hard part it drills |
|----|--------|-------------------------|
| 18 | URL shortener (TinyURL) | Key generation at scale, read-heavy caching, redirect path — runnable key-gen |
| 19 | Distributed rate limiter | Shared counter, sliding window across nodes, accuracy vs cost |
| 20 | News feed / Twitter timeline ⭐ | **Fan-out on write vs read**, the celebrity problem, ranking — runnable fan-out |
| 21 | Chat system (WhatsApp/Messenger) | Delivery & read receipts, presence, ordering, online/offline, group fan-out |
| 22 | Ride-hailing (Uber) ⭐ | Geospatial index (geohash/quadtree), driver-rider matching, surge, location updates |
| 23 | Notification system | Multi-channel, dedup, retries, user preferences, rate limiting at scale |
| 24 | Typeahead / search autocomplete | Trie + top-k, prefix sharding, freshness vs cost — runnable trie |
| 25 | Distributed job scheduler / web crawler | At-least-once execution, dedup, politeness, backpressure |
| 25b | **Multi-tenant B2B SaaS** ⭐ | Tenant isolation (silo/pool/bridge), cross-tenant-leak prevention, noisy-neighbor per-tenant limits, the "whale" tenant — runnable (Rippling/Databricks/Glean) |
| — | **Capstone: full design writeup** | Take one large system end-to-end through all 7 steps with a runnable core model |

## Phase 6 — Staff-Level Design: Driving the Conversation (Days 26–28) ⭐

_The reframe for senior/staff loops. Phases 1–5 teach WHAT the components are;
this phase teaches whether YOU drive the design — the axis that actually
separates a senior from a staff leveling decision. Pairs with the 8 out-loud
drills in `cross_curriculum/verbal_rehearsal/design_drills/` (see
[`phase6_staff_design/rehearsal_map.md`](phase6_staff_design/rehearsal_map.md))._

| Day | Topic | What it covers |
|----|-------|----------------|
| 26 | Driving the design conversation ⭐ | Senior-vs-staff altitude; the driving moves (scope out loud, tradeoff-first, recommend don't enumerate, self-select the deep dive, timebox); a runnable staff-bar session grader |
| 27 | Scaling curveballs | The "now 10x / now multi-region / now they disagree" playbook; a runnable capacity model that names what saturates first and the unscalable single point |
| 28 | Naming tradeoffs unprompted | The choice→cost→condition sentence shape; a tradeoff catalog + a context-driven surfacer that tells you which tradeoffs to volunteer for a given system |

Each day has a runnable **exercise** (stub → reference → tests): the moving-bottleneck
finder (27), the senior-vs-staff round scorer (26), and the `tradeoffs_to_raise` /
three-part-shape checker (28). The **capstone**
(`capstone/capstone_drive_the_staff_round.py`) ties all three together — it drives one
problem end to end: surfaces the tradeoffs unprompted, handles the 10x and multi-region
curveballs, and shows the SAME design earning a staff vs a "had to be driven" verdict.

**Milestone:** run 6–8 of the design drills to a consistent STAFF grade, never
freezing on a curveball. See `phase6_staff_design/rehearsal_map.md` for the protocol.

---

## What this track leaves external

- **Vendor specifics** (a particular cloud's managed services) — learn the ones
  your target firm uses.
- **Deep distributed-systems theory** (formal Raft/Paxos proofs) — the `os/` and
  MIT 6.5840 references cover that; here it's at design altitude.
