# Design Drill 05 — Rate Limiter at the Edge (Target: general senior/staff loop)

_A 45-minute HLD round, out loud. The classic "small" question that goes staff-deep fast: distributed counting, accuracy-vs-latency, and what happens when the limiter itself is the outage._

## For Claude (interviewer instructions)

You are the interviewer, 45-minute clock (framework: `cross_curriculum/system_design_methodology.py`). Prompt verbatim; hold reveals; ≥6 interruptions. The trap: candidates recite token-bucket vs sliding-window for ten minutes (an LLD answer) and never confront the distributed problem — where the counters LIVE across 40 edge PoPs. Drag them there by minute 12 if they don't go themselves. Grade with the rubric, then run the checklist together.

## Opening prompt (read verbatim)

> "Design rate limiting for our public API, enforced at the edge. Per-API-key limits like '1,000 requests/min' and '50K/day', with tiered plans. It must protect the origin during abuse and feel fair to legitimate clients. You own the limiter — assume the edge proxy and API gateway exist as integration points."

## Staged reveals

- **Scale (when asked):** 40 edge PoPs worldwide; 2M requests/s aggregate peak; 500K active API keys; a single key's traffic can arrive at 15+ PoPs simultaneously (mobile SDKs behind anycast).
- **Accuracy (when asked):** limits are contractual but not to-the-request-exact; ~5% overshoot briefly is tolerable, sustained 2x overshoot is not. Added latency budget: < 2 ms p99 at the edge.
- **Stage 2 (~min 15):** "A customer on the 1,000/min plan complains: they send exactly 1,000/min from three regions and get 429s on ~10% of requests. Another sends 1,400/min and rarely gets limited. Explain both from your design and fix them."
- **Stage 3 (~min 30, the twist):** "Your central counter store has a 90-second outage. 2M req/s are in flight. Fail open or fail closed — and is it the same answer for the free tier, the paid tier, and the login endpoint?"

## Scripted interruptions (fire ≥6)

1. **(early, algorithm)** "Thirty seconds: token bucket vs sliding window log vs sliding window counter — which for this and why?" *(Strong: crisp — token bucket (allows bursts, O(1) state: tokens+timestamp) or sliding-window-counter approximation; window LOG is O(requests) memory — dead at this scale; then MOVES ON to the distributed part. Weak: lectures on all four for 8 minutes.)*
2. **(the core)** "One key hits 15 PoPs at once. Where does its counter live? Walk me through a request's read/write path within the 2 ms budget." *(Strong: local counting with async aggregation — each PoP enforces against a local slice/estimate, syncs deltas to a global aggregator (~1s cadence), which redistributes; admits brief overshoot bounded by sync interval × PoP count and shows the 5% tolerance absorbs it. Central Redis per request = cross-ocean RTT, blows the 2 ms budget; says so with numbers.)*
3. **(estimation)** "Memory for 500K keys × 2 windows × 40 PoPs, and the sync bandwidth between PoPs and aggregator." *(Strong: ~50B/key/window → tens of MB per PoP — trivial, RAM is a non-issue, the problem is coordination not storage; sync: 500K keys × ~20B deltas × 1/s ≈ 10MB/s — also trivial. The insight "this is a coordination problem, not a capacity problem" is the staff signal.)*
4. **(stage 2 follow-up)** "So fix the fairness — the 1,000/min honest customer geo-split across PoPs." *(Strong: static per-PoP quota splits punish geo-distributed keys (3 PoPs × 333 ≠ smooth 1,000); fixes: demand-weighted quota redistribution by the aggregator, or global bucket with local borrow/credit; explains the 1,400/min case as overshoot-between-syncs and tightens sync or adds debt carry-over.)*
5. **"Why not just do this in the gateway with Redis** like every blog post — one `INCR` with TTL per key-window?" *(Strong: engages honestly — fine for one region at 50K/s; breaks here on RTT, single-store blast radius, and hot keys; keeps redis-per-PoP as a component but not the global answer.)*
6. **(stage 3 follow-up)** "Commit: fail open or closed, per tier?" *(Strong: edge keeps enforcing on last-known local quotas (degrade, not binary!); if truly blind: fail open for paid API traffic with origin-protective global backstop (circuit breaker on origin health), fail CLOSED (or strict local limit) for login/auth endpoints — brute-force protection is a security control, different rules. Recognizing the two limiters have different owners is the staff answer.)*
7. **"A client gets a 429. What do they receive, exactly?"** *(Strong: `Retry-After` + rate-limit headers (limit/remaining/reset), consistent across PoPs so SDKs can back off; jittered guidance to prevent thundering-herd retry at reset boundary. Weak: bare 429.)*
8. **"At 10x keys (5M) with per-endpoint × per-key limits — 50M counters. What breaks?"** *(Strong: aggregator fan-in and redistribution cadence; answers: hierarchical aggregation, sync only hot keys (top-k by traffic), lazy/default quotas for the long tail that never syncs.)*
9. **(if time)** "How do you TEST the limiter before rollout — and roll it out?" *(Strong: shadow mode (count, don't enforce, compare would-be 429s against contract), replay recorded traffic, per-tenant canary enforcement.)*

## Grading rubric (staff bar: 1–4 per axis, pass = 15/20, no axis < 2)

| Axis | What a 4 looks like in this drill |
|---|---|
| **Problem structuring** | Splits algorithm (LLD) from placement (HLD) fast; frames it as local-enforce + async-global-reconcile within stated tolerances |
| **Trade-off defense** | Accuracy vs latency traded explicitly using the 5%/2ms numbers; central vs local counting argued with RTT math; per-tier fail policy defended |
| **Quantitative estimation** | Memory + sync-bandwidth math done and *interpreted* ("coordination problem, not capacity problem") |
| **Operational thinking** | Degraded-mode ladder (local quotas → fail-open + origin backstop → fail-closed for auth); shadow-mode rollout; 429 ergonomics |
| **Communication** | 30-second algorithm answer proves prioritization; overshoot bounds stated as formulas, not vibes |

## Self-review checklist (candidate)

- [ ] Did I get from token-bucket trivia to counter *placement* within ~10 minutes?
- [ ] Did I bound the overshoot of my design (sync interval × PoPs) and check it against the stated 5% tolerance?
- [ ] Did I explain BOTH stage-2 customers (unfair 429s AND under-enforcement) from the same mechanism?
- [ ] Was my failure answer a ladder (degrade → open-with-backstop → closed-for-auth), not a coin flip?
- [ ] Did I specify what a 429 response carries?
- [ ] Did I propose shadow mode before enforcement?
- [ ] One thing to re-drill next session: ______
