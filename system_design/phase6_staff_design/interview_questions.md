# Interview Questions — phase6_staff_design

_System Design (HLD) curriculum, Phase 6: Staff-level design — driving the conversation. Firm-attributed questions are representative of the firm's STYLE, not verbatim; day numbers point to the prep file that arms you for each. These are meta-skill probes: they test HOW you design, not which components you know._

## Driving the conversation (Day 26)

- "Design a system of your choosing and narrate how you'd budget the 45 minutes before you start drawing." — Databricks (Day 26)
- "You've drawn a working design. I haven't asked a single 'why' yet — talk me through the three choices you're least sure about and their tradeoffs." — Stripe (Day 26)
- "What's the difference between how a senior and a staff engineer would run this exact round?" — Google (Day 26)
- "Pick the hardest part of this problem yourself and tell me why it's the hard part before we go deep." — Uber (Day 26)
- "You don't remember an exact number you need for the estimate. What do you do?" — DE Shaw (Day 26)
- "Scope this problem for me out loud — what's in, what's out, and why — and get my agreement before designing." — Amazon (Day 26)
- "Product wants real-time analytics on the same data your transactional system owns. Do you serve it off the OLTP store or split out a separate OLAP path — and what's the cost of each, including the sync you now own?" — LinkedIn (Day 26)
- "This design spans four teams that don't talk to each other. How does the architecture change to fit the org, and where do you deliberately draw service boundaries along team lines?" — Slack (Day 26)

## Scaling curveballs (Day 27)

- "Your design works at today's load. Now it's 10x. Walk me through what breaks first and why — don't redesign." — Uber (Day 27)
- "What's the single component in your design that CAN'T just scale out by adding boxes, and what do you do about it?" — Databricks (Day 27)
- "Now make it multi-region. What's actually hard, and what does it cost?" — Stripe (Day 27)
- "Design so it survives a full region outage with under 1 minute RPO. Walk me through the replication choice and name exactly what you lose in the failover window." — Stripe (Day 27)
- "You went active-active. Two regions accept a write to the same key in the same second. Walk me through your conflict-resolution choice — last-writer-wins, CRDTs, or per-region partition ownership — and what each one silently loses." — Cloudflare (Day 27)
- "A single bad config took down every region at once — your regions weren't independent failure domains. How would you have isolated the blast radius, and what does that isolation cost you in consistency and ops?" — Amazon (Day 27)
- "One component scales out fine but will hit a hard ceiling in 18 months. Name it, tell me the ceiling, and walk me through buying time versus re-architecting — and how you'd decide." — Databricks (Day 27)
- "Scale it until it breaks, fix that, and tell me the NEW bottleneck. Keep going three times." — Google (Day 27)
- "A hot partition is taking 80% of your write traffic. How do you find it and fix it live?" — DE Shaw (Day 27)
- "A senior engineer on the reviewing team thinks your approach is over-engineered and wants the simpler version. Convince me — or don't." — Databricks (Day 27, influence)
- "You get overruled on a design decision you believe in. What happens next?" — Amazon (Day 27, disagree-and-commit)

## Naming tradeoffs unprompted (Day 28)

- "For every datastore in your design, tell me what you gave up by choosing it." — Stripe (Day 28)
- "Strong vs eventual consistency here — pick, defend, and tell me what would make you switch." — Uber (Day 28)
- "You said NoSQL. Sell me the SQL version, then tell me why you still wouldn't." — Google (Day 28)
- "Where in this design did you take a one-way-door decision, and how did that change your caution level?" — DE Shaw (Day 28)
- "Someone demands exactly-once delivery. Respond." — Databricks (Day 28)
- "Give me one decision in this design you'd reverse if the read/write ratio flipped." — Amazon (Day 28)
- "You need to migrate the primary datastore under live traffic with zero downtime. Walk me through the dual-write / backfill / cutover plan, name where it becomes a one-way door, and tell me how you'd roll back mid-migration." — Uber (Day 28)
- "You can build this queue/search/stream layer yourself or buy the managed version. Make the staff call out loud in choice-cost-condition form — name the hidden cost of each side and the condition that would flip your decision." — Netflix (Day 28)
- "You inherit this design two years in and it's straining. As the staff engineer, how do you decide what tech debt to pay down versus work around, and how do you sequence a rewrite without freezing feature delivery?" — Meta (Day 28)

## Drill notes

- Every question above is answered by a MOVE, not a fact. Rehearse the move out loud against the 8 drills in `cross_curriculum/verbal_rehearsal/design_drills/` and self-grade with `day_26`'s `grade_session()` until STAFF is consistent.
- The curveball questions (Day 27) are where rounds are won or lost — rehearse the "what breaks first → fix → new bottleneck" loop until it's automatic and you never freeze.
- The influence questions ("they disagree", "you're overruled") are behavioral as much as technical — cross-drill with `behavioral/probes/cross_team_influence.md` and `staff_scope.md`.

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / GeeksforGeeks. Closer to actually-reported prompts than the style-representative list above; the interviewer's follow-up ("the twist") is the valuable part. `↳ Src` links point to the source Medium interview write-ups._

- "Design a multi-tenant feature store serving ML features at 50K QPS with sub-50ms p99." — Databricks
  - ↳ Twist: offline/online store split, feature versioning, tenant isolation, per-tenant cost accounting under varying SLAs.
- "Design a black-box AutoML service." — Databricks
  - ↳ Src: [Databricks VO Full Interview Review — Algorithm is Easy, System Design is the Real Challenge (Program)](https://medium.com/@programhelp/databricks-vo-full-interview-review-algorithm-is-easy-system-design-is-the-real-challenge-7723bc6ee018)
  - ↳ Twist: API design, database schema, data flow, training scheduling, experiment storage, model versioning, multi-user resource management.
  - ↳ Lesson: the SD round "heavily favors candidates with ML-platform or data-infra background"; candidates fail by not progressing through the (very deep) follow-ups or losing logical structure — the questions aren't tricky, the follow-up chain is.
- "Walk me through what happens internally when I run a Spark DataFrame join on two billion-row tables." — Databricks
  - ↳ Src: [The 10 Spark Interview Problems I Kept Getting Wrong — DataExpert](https://dataexpert.medium.com/the-10-spark-interview-problems-i-kept-getting-wrong-14a1325309a5)
  - ↳ Twist: logical→physical plans, join-strategy selection (broadcast vs sort-merge vs shuffle-hash), shuffle mechanics, spill — deep-systems probing, not box-drawing. Canonical skew symptom (verbatim): "the Spark UI shows 199 tasks complete in 2 minutes and 1 task running for the remaining 5 hours and 58 minutes" → diagnose data skew and fix with salting.
- "Design a cloud-infrastructure control plane: provision/manage/monitor VMs, storage, DBs via API + UI, 99.9% uptime." — Databricks
  - ↳ Src: [Databricks System Design Interview — Designing a Cloud Infrastructure (bugfree.ai)](https://medium.com/@bugfreeai/databricks-system-design-interview-designing-a-cloud-infrastructure-d445c1f39ebd)
  - ↳ Twist: control-plane/data-plane separation, FSM-driven resource state (`provisioning → running → stopping → stopped → deleting → deleted`), idempotent async provisioning via a durable queue + task-UUID/`operations_log` dedup + exponential-backoff retries + DLQ, WAL for durability — exactly the "now make it survive a crash / now distribute it" toolkit Databricks probes.
- "You improved median latency but p99 regressed — give me your first three hypotheses." — HRT
  - ↳ Twist: tail-latency reasoning; also 'profile a feed handler that occasionally spikes to 5ms'.
- "Design a system for the Frankfurt exchange for a trading company based in Amsterdam." (also asked as: "Design a trading system for BMW stock on the Frankfurt Stock Exchange.") — Optiver
  - ↳ Src: [My CDC Intern Story, a sLow Prep Event — Roopak Priydarshi](https://medium.com/@priydarshiroopak/my-cdc-intern-story-a-slow-prep-event-3a7482da0cb5)
  - ↳ Twist: follow-ups on hardware requirements, decision rationale, system configuration, network latency, bandwidth, cost, and UI — graded heavily on server colocation, network-path separation, module design, and fault tolerance. Primary focus areas: Computer Networks + DBMS.
  - ↳ Lesson: candidate expected tough DSA and was surprised the loop centered on system design, clean implementation, and core CS — a simple "Frankfurt database + two APIs" start was accepted, so lead with a clear baseline then defend the latency/hardware/cost trade-offs.
