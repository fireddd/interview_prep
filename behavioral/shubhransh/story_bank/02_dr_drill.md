# Story 02 — Leading the OMX Disaster-Recovery Drill (Operational Leadership)

> **Hook (one line):** "Disaster recovery is a first-class program at PhonePe —
> RBI expects payment systems to prove failover, not just claim it. I was an
> active contributor on the PA-PG DR for our accounting service Hermes, then I
> led the DR for OMX end-to-end — and along the way I made a call that the
> planned approach would pass the drill but wouldn't survive a real disaster, so
> I got the SOP changed even though it cost us timeline."

**Company**: PhonePe (Walmart), Online Merchants POD · **Role**: SWE, DR lead for OMX

---

## Why this story matters

This is the **operational-leadership** story: regulated payments infrastructure,
real stakes (a payment gateway that can't fail over is a company-level and
compliance-level risk), cross-team coordination with people who don't report to
you (SREs, dependency service owners, my manager), and a hard judgment call
where the easy path passed the test and the right path cost time. Uber and
DE Shaw both probe "tell me about a time you led during an operational event" —
most candidates only have war stories where they were a participant. Here I
owned it, and I made the call that the drill's own success criteria were wrong.

It also carries three senior signals at once: **Learn & Be Curious** (I ramped
into infra I didn't own), **Dive Deep / Have Backbone** (the ranger-sharded vs
router-registry call), and an honest **Deliver Results** miss (I slipped a
December commitment because I trusted dependency teams to self-serve).

> **Shared fact with Story 10.** The beat where I stepped back into a struggling
> dev's OMX drill and anchored it to completion is told there as *developing
> others*. Here, keep OMX as the drill **I led**; that mentorship beat belongs to
> Story 10. Don't tell both cold in one loop — they share the DR anchor.

---

## STAR draft (first person — full version)

### Situation

PhonePe's online merchant services process external merchants' payments —
downtime isn't an internal inconvenience, it's merchants failing to collect
money, and under RBI's business-continuity expectations we have to *demonstrate*
recoverability, not assert it — a **DR drill is mandated every 6 months for
compliance**, so this is a recurring proof, not a one-off. DR is a first-class
program there. The big push was **Q1 2025**. I'd already been an active contributor on the **PA-PG DR for
Hermes**, our accounting/settlement service, and I was asked to **lead the DR
for OMX** — plan it, drive it across teams, and prove a recovery time on a live
drill.

### Task

Own the OMX DR outcome: understand the failover deeply enough to lead it, design
the drill and its verification, coordinate SREs and every upstream/downstream
service that talks to OMX, and get a real, measured RTO out of a live exercise —
not a document that says we could fail over.

### Action (what I decided vs what I executed)

**Learn & Be Curious — I ramped into infra I didn't own (executed).** To lead
this credibly I had to understand the plumbing, not just the OMX code:
**cross-DC replication**, **API-gateway routing**, **service discovery within and
across data centers**, and the DR-drill mechanics — the steps, the end goal, and
the failure modes. I read the DR documentation end-to-end and **attended other
teams' KT sessions** to see how their failovers actually behaved. That ramp is
what let me later catch the flaw in the plan — I wouldn't have seen it from the
application layer alone.

**The judgment call — ranger-sharded vs router-registry (decided, and I made
the consequence call).** The proposed plan was to leave the API gateway on
**ranger-sharded** and let the deployed **sidecar redirect traffic via the
router registry**. That path *passes* the drill. But I dug into what a real
disaster actually looks like: it takes the **entire data center** down — not a
single service — and under that condition the ranger-sharded path doesn't hold.
So passing the drill would have given us false confidence. I called it out:
moving from ranger-sharded to **router registry** was the correct approach even
though it cost timeline. I **made the consequence call** — right over
convenient — and because this gap was **missing from the DR doc / SOP**, I got
it **added to the SOP**, aligned with my manager on why it mattered, and
assigned the follow-up implementation to a dev who had bandwidth.

**The miss — I slipped a business commitment (Deliver Results, owned honestly).**
OMX DR was slated for **December**. It **slipped twice, roughly two weeks each**.
The reason: OMX was the **first service to require** upstream and downstream
callers to reach it **via the router registry**, and a couple of those
dependency teams hadn't migrated in time. I *had* started chasing them from
**November** — but I treated it as "I've asked, they'll do it," and I missed the
**December** commitment. The lesson I took, and now operate by: **proactively
follow up with dependency teams and track their migration as part of my own
deliverable** — don't assume they'll self-serve just because you flagged it.

**Bias for Action — the India–Pakistan NBX cutover (executed under real
pressure).** Separately, during the India–Pakistan conflict I **led the
migration of 4 services to the NBX data center in 2 days**, and I stayed **active
in the Epoch migration during the same cutover**, helping the wider org where it
was needed (coordinated in-thread with Santanu Sinha and Ravi Desai). That's the
same DR muscle under a live, no-notice deadline rather than a planned drill.

### Result

- I led OMX to a **completed DR drill** with a measured recovery time, on the
  **correct** failover path (router registry), not the one that would merely
  have passed. **RTO came down from ~1 hour to under 7 minutes**, and driving it
  lower still is the ongoing goal.
- The **SOP/DR doc was updated** to require the router-registry path for OMX-class
  services — a durable artifact that outlives the single drill.
- I owned the **December slip** honestly: postponed twice (~2 weeks each) on
  unmigrated dependencies, with a concrete process change (chase dependencies as
  my own deliverable) that I've applied since.
- On the NBX cutover I **moved 4 services in 2 days** and supported the Epoch
  migration during the conflict.

---

## Metrics to verify

- [x] RTO before → after: **~1 hour → under 7 minutes** (headline number); goal is
      to reduce it further. ✓ RESOLVED.
- [x] Headcount / who was on the drill call: **4 devs, 1 architect, 2 SREs, 1 SRE
      manager, 2 compliance folks, plus external auditors** (~10 internal + auditors).
      It's a cross-functional, audited exercise — not just an eng call. ✓ RESOLVED.
- [x] Regulator context: yes — RBI/BCP expectations for payment systems make the
      drill compliance-driven, on a **mandated 6-month cadence**; state it.
- [x] Concrete DR substance for probes: cross-DC replication, API-gateway
      routing (ranger-sharded vs router registry), service discovery across DCs.
- [x] The real judgment moment: ranger-sharded vs router-registry consequence call.
- [x] NBX cutover scope: 4 services in 2 days + active in Epoch migration.

## Follow-up probes (3 levels deep, with suggested answers)

**Thread A — the mechanics (Dive Deep):**
1. *"What did failover actually involve for OMX — routing, service discovery,
   data?"*
   → "Three layers. Cross-DC **replication** so the standby DC has the data;
   **service discovery** so callers can find OMX in the secondary DC; and
   **API-gateway routing** — which is exactly where the judgment call was. The
   plan kept the gateway on ranger-sharded with a sidecar redirecting via router
   registry, which passes a single-service drill but not a full-DC loss."
2. *"Why doesn't the ranger-sharded + sidecar path survive a real disaster?"*
   → "Because a real disaster isn't one service dying — it's the **whole DC**
   going down. In that condition the ranger-sharded gateway path can't be relied
   on to redirect; the correct model is having callers resolve OMX through the
   **router registry** so traffic reaches the surviving DC. That's why I pushed
   the migration despite the timeline cost."
3. *"What was your RPO — how much data could you afford to lose, and how did you
   know replication lag was inside it?"*
   → "RPO was **per-datastore**, and it was bounded by our slowest one. We ran
   **active-passive — only one DC takes writes at a time** — across three infra
   components:
   • **MariaDB** (the transactional store) — active-passive with **~1.5–2 min
     replication lag**. That's the binding constraint: it *was* our RPO, and the
     minimum lag we were driving the drill down toward.
   • **Aerospike** — run in **AP (available-partition) mode with bidirectional
     replication at ~200 ms** — effectively real-time, so negligible RPO.
   • **RabbitMQ** — only async processing; **the durable state lives in the DB, so
     RMQ messages are reconstructable from persisted DB state** — not a data-loss
     surface on its own.
   So the honest RPO is **~2 minutes, set by MariaDB's async lag**; Aerospike and
   RMQ don't move it. The drill mechanics matched that: **engage the API-killer at
   the start, mark the DB state as authoritative only once replication had settled,
   then switch traffic at the API gateway to the secondary DC and bring the service
   up there.** A lot of that was still manual — we were **writing automation to cut
   the RTO** on those steps."
   *(Behavioral and system-design rounds converge here — active-passive, async
   replication lag = RPO is the exact system-design vocabulary; now backed by the
   real per-store numbers above. ✓ RESOLVED.)*

**Thread B — the leadership without authority (Have Backbone / Earn Trust):**
1. *"You raised that the plan was wrong. How did you get it changed rather than
   just noted?"*
   → "I didn't argue it as an opinion — I framed it around the failure mode: a
   real disaster takes the entire DC down, so the drill's own success criteria
   were incomplete. I brought that to my manager, aligned on the **importance**,
   got the router-registry requirement **added to the SOP**, and assigned the
   follow-up to a dev with bandwidth. Making it a doc/SOP change is what made it
   stick beyond me."
2. *"The dependency teams didn't report to you. How did coordinating actually
   work — and where did it break?"*
   → "OMX was the first service to require callers to come in via router
   registry, so I had to get several upstream/downstream teams to migrate. I
   started asking in November. Where it broke: I treated 'asked' as 'done.' A
   couple weren't migrated by December and the drill slipped twice. Now I track
   dependency migrations as line items on my own plan and follow up proactively."
3. *"If an SRE lead had overruled your router-registry call, what would you have
   done?"*
   → "Escalated on the failure mode, not on ego. My authority came from owning
   the drill outcome and the DC-loss analysis, not the org chart. If we still
   disagreed I'd have surfaced it to my manager and the DR program owners with
   the concrete risk written down — because signing off a drill that gives false
   confidence is the worst outcome for a regulated payment system."

**Thread C — the aftermath and the miss (Deliver Results):**
1. *"You missed the December date. Whose fault was that?"*
   → "Mine to own. The proximate cause was unmigrated dependency teams, but I was
   the one who committed December and I under-managed those dependencies. I'd
   flagged them in November and assumed self-service. That's the lesson: chasing
   dependencies is part of my deliverable, not theirs to remember."
2. *"What did the drill change permanently?"*
   → "The SOP now requires the router-registry path for OMX-class services, so
   the next team doesn't rediscover the full-DC-loss gap. That's the durable win
   — bigger than the single RTO number."
3. *"If I asked your SRE counterpart what you could've done better, what would
   they say?"*
   → "Probably that I should have locked the dependency migrations earlier and
   harder — same lesson as the December slip. On the technical call they'd back
   me; on the schedule they'd say I was too trusting of other teams' timelines."

## Question categories this story answers

- Operational leadership / incident-adjacent leadership
- Cross-team coordination without authority
- Reliability / "how do you think about production risk"
- A time you disagreed and pushed back (the ranger-sharded call)
- A missed commitment / what you'd do differently (the December slip)
- Working under real pressure (NBX cutover) — see `firm_specific/hft.md`

## 2-minute spoken compression (outline)

1. **Stakes (20s)**: regulated payments; RBI expects *demonstrated* DR; I led the
   OMX drill after contributing on Hermes PA-PG DR; big push Q1 2025.
2. **Learn & Be Curious ramp (15s)**: I didn't own the infra, so I learned it —
   cross-DC replication, gateway routing, service discovery; read the docs,
   attended other teams' KT.
3. **The judgment call (35s)**: the plan kept the gateway on ranger-sharded with
   a sidecar redirect — passes the drill, but a real disaster takes the whole DC
   down, so it's false confidence. I made the consequence call for router
   registry despite the timeline cost, got it added to the SOP, and we brought
   RTO from ~1 hour to under 7 minutes.
4. **The honest miss (25s)**: December commitment slipped twice, ~2 weeks each —
   dependency teams weren't migrated to router registry in time. Lesson: chase
   dependencies as my own deliverable.
5. **Bias for Action (15s)**: during the India–Pakistan conflict I led 4 services
   to NBX in 2 days and supported the Epoch cutover.
6. *(Reserve: RPO/replication detail, the SOP follow-up assignment, the 6-month
   compliance cadence.)*
