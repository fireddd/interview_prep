# Story 02 — Running the OMX Disaster-Recovery Drill (Operational Leadership)

> **Hook (one line):** "I integrated the disaster-recovery changes for online
> merchant services and then ran the live DR drill for the OMX service —
> coordinating SREs and stakeholders across teams — and we came out with a
> shorter RTO than we went in with."

**Company**: PhonePe (Walmart), online-merchants POD · **Role**: SWE, drill owner

---

## Why this story matters

This is the **operational-leadership** story: payments infrastructure, real
stakes (a payment gateway that can't fail over is a company-level risk),
cross-team coordination with people who don't report to you (SREs, service
owners, stakeholders), and a measurable reliability outcome (RTO reduction).
Uber and Databricks both probe "tell me about a time you led during an
operational event" — most candidates only have war stories where they were a
participant. Here you ran it.

---

## STAR draft (first person — full version)

### Situation

PhonePe's online merchant services process external merchants' payments —
downtime is not an internal inconvenience, it's merchants failing to collect
money. The org needed demonstrated disaster-recovery capability for the OMX
service: not a document that says we can fail over, but a live drill proving we
can, with a measured recovery time. Additionally, our infrastructure was being
migrated to the Mahape data center [VERIFY: whether the Mahape migration was
the driver for the drill or a parallel workstream — get the causality right],
which made "can we actually recover?" a question with a deadline rather than a
hypothetical.

### Task

I owned two things: first, integrating the DR-readiness changes into the online
merchant services themselves — the code and config work that makes failover
possible; second, planning and running the actual DR drill for OMX,
coordinating SREs and the other stakeholders through a live failover exercise.

### Action (what I decided vs what I executed)

**The preparation (executed):** I made the service-side changes for DR
readiness — [FILL: the concrete changes: config for standby datacenter
endpoints? replication verification? traffic-switch handling? — reconstruct the
real list, this is the first thing a systems-minded interviewer asks].

**The drill itself (decided + led):**

- **I wrote the runbook and the sequencing.** Which services fail over in what
  order, what "healthy" means at each step (the verification gates), and —
  critically — the **abort criteria**: at what point do we stop the drill and
  roll back rather than push through. Deciding the abort criteria in advance is
  the difference between a drill and a gamble.
- **I ran the coordination.** SREs owned the infrastructure levers; service
  owners owned their services' health; stakeholders needed to know merchant
  impact in real time. None of these people reported to me. My job on the day
  was being the single person with the whole picture: calling each step, holding
  the gate until verification passed, and making the go/no-go calls at each
  checkpoint.
- **The judgment calls:** [FILL: at least one real moment from the drill — a
  step that didn't go clean, a verification that came back ambiguous, a call
  you made under time pressure. This anecdote is what elevates the story from
  "I followed a plan" to "I led". If the drill genuinely went perfectly clean,
  say that — and shift the judgment story to a decision made during planning,
  e.g. scoping what was in/out of the drill, or scheduling it in a low-traffic
  window vs a representative one.]

### Result

- The drill succeeded and we achieved a **shorter RTO** than the prior baseline
  — [FILL: before → after numbers, even approximate ("from the order of X to
  the order of Y"). Without at least the order of magnitude, this result
  sentence is weak.]
- The runbook I wrote became the reusable artifact for subsequent drills
  [VERIFY: was it reused?].
- Follow-ups: the drill surfaced [FILL: what gaps it exposed — a drill that
  finds nothing is suspicious; a drill that found issues you then fixed is a
  better story and more believable].
- Separately, I executed the migration of our services to the Mahape data
  center [VERIFY: scope — how many services, over what period].

---

## Metrics to verify

- [ ] `[FILL]` RTO before → after (the headline number of this story).
- [ ] `[FILL]` Concrete DR changes I integrated (technical substance for probes).
- [ ] `[FILL]` One real mid-drill judgment moment (or a planning-phase one).
- [ ] `[VERIFY]` How many people/teams were on the drill call (scope evidence).
- [ ] `[VERIFY]` Whether the drill was regulator/compliance-driven (RBI has DR
      requirements for payment systems) — if yes, that's added stakes; say so.
- [ ] `[VERIFY]` Mahape migration scope and its relationship to the drill.

## Follow-up probes (3 levels deep)

**Thread A — the mechanics:**
1. "What did failover actually involve for OMX — DNS, traffic switch, data?"
2. "How did you handle in-flight payments at the moment of failover?"
3. "What was your RPO — how much data could you afford to lose, and how did
   you know replication lag was inside that bound?"
   *(This is where behavioral and system-design rounds converge. The
   system_design track's Day 9b material — RTO/RPO, active-passive, async
   replication lag = RPO — is the exact vocabulary. Use it.)*

**Thread B — the leadership:**
1. "You didn't manage the SREs. What did 'coordinating' actually mean?"
2. "Give me a moment where two parties on the drill disagreed. What did you do?"
3. "What authority did you actually have to make a go/no-go call — and what
   would you have done if an SRE lead overruled you?"
   *(Honest structure: authority came from owning the runbook and the merchant-
   impact picture, not from the org chart; escalation path was agreed in
   advance — name it.)*

**Thread C — the aftermath:**
1. "What did the drill find that surprised you?"
2. "What did you change afterwards, and did you verify the fix with another drill?"
3. "If I asked your SRE counterpart what you could have done better, what
   would they say?"

## Question categories this story answers

- Operational leadership / incident-adjacent leadership
- Cross-team coordination without authority
- Reliability / "how do you think about production risk"
- Working with SRE/infra partners
- Planning and executing a high-stakes, time-boxed event
- (Backup) can be reshaped as a *pressure* story for HFT fit rounds — see
  `firm_specific/hft.md`

## 2-minute spoken compression (outline)

1. **Stakes (20s)**: payment gateway for external merchants; DR capability had
   to be *demonstrated*, not asserted; Mahape migration context.
2. **My double role (15s)**: built the service-side DR changes AND owned the
   drill itself.
3. **The drill design (35s)**: runbook, sequencing, verification gates, abort
   criteria decided in advance — "the difference between a drill and a gamble."
4. **Leading without authority (25s)**: SREs, service owners, stakeholders — my
   job was single-picture ownership and calling the gates.
5. **Result (25s)**: shorter RTO [with number], gaps found and fixed, runbook
   reused.
6. *(Reserve: in-flight payment handling, RPO/replication detail, the mid-drill
   judgment moment.)*
