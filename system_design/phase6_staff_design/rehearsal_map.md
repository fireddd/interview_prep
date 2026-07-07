# Staff-Design Rehearsal Map — 6–8 designs, out loud, end to end

The Phase-6 content (Days 26–28) TEACHES the staff meta-skills — driving,
curveballs, tradeoffs. This map turns them into REPS. Reading them makes you
recognize the moves; only saying them out loud, on a clock, under interruption
makes you produce them. This is the reframe: the design track is no longer "know
the components," it's **"drive the conversation about them."**

## The rehearsal surface already exists

Eight full 45-minute drills live in
[`cross_curriculum/verbal_rehearsal/design_drills/`](../../cross_curriculum/verbal_rehearsal/design_drills/),
each with staged reveals, ≥6 scripted interruptions, and a **staff-bar rubric
(pass = 15/20, no axis < 2)**. Run each with Claude as the interviewer (paste the
drill, say "run this as the interviewer"), answering **out loud**.

| # | Drill | Primary target | The curveball it forces |
|---|-------|----------------|-------------------------|
| 01 | Ride dispatch | Uber | geospatial hot region, matching under load |
| 02 | Surge pricing | Uber | real-time pricing, consistency vs latency |
| 03 | Metrics pipeline | Databricks/observability | 10x cardinality explosion |
| 04 | Lakehouse + CDC | Databricks | schema drift + silent divergence repair |
| 05 | Edge rate limiter | Stripe/infra | multi-region counter accuracy |
| 06 | Market-data fan-out | HFT | tail latency under fan-out |
| 07 | Payments ledger | Stripe/DE Shaw | exactly-once + idempotency (home turf) |
| 08 | Multi-region failover | staff/infra | split-brain, RPO/RTO, conflict resolution |

## The 6–8 design protocol (one cycle ≈ 3 weeks, weekend-paced)

For a full staff loop you want **6–8 designs rehearsed to a consistent
STAFF grade** — enough that any prompt maps to a shape you've driven before.

```
Per design (one Saturday, ~60–75 min):
  1. RUN the drill out loud, 45-min clock, Claude as interviewer. No pausing.
  2. Before the reveal on each curveball, run the Day-27 loop OUT LOUD:
        "what breaks first → the fix → the new bottleneck."
  3. DEBRIEF (~20 min):
       - Self-grade the session with day_26 grade_session() — record the moves
         you made vs missed. Target level = STAFF (no critical move missing).
       - Score the drill's own 15/20 rubric.
       - Write ONE weakness to re-drill next time.
  4. Re-run any drill that graded < STAFF or < 15/20 before moving on. Drill 07
     (payments — your home turf) must become a weapon: re-run until ≥ 18/20.
```

## Curveball injection (do this even on your own systems)

After ANY design you produce — in a drill, a mock, or describing your real work —
have Claude (or yourself) fire the three Day-27 curveballs in order:

1. **"Now 10x."** → name what saturates first, the fix, the next bottleneck.
2. **"Now multi-region."** → lead with "writes are the hard part"; pick a posture; own its cost.
3. **"A senior engineer disagrees."** → steelman, reduce to the deciding tradeoff, propose a spike, disagree-and-commit on two-way doors.

If any of the three makes you freeze, that's the rep to repeat. Freezing on a
curveball is the #1 thing that caps an otherwise-staff design at senior.

## Coverage target before interviewing

- [ ] All 8 drills run at least once, out loud, on the clock.
- [ ] ≥ 6 of 8 graded **STAFF** (day_26) AND **≥ 15/20** (drill rubric).
- [ ] Drill 07 (payments) ≥ 18/20 — home turf is a weapon, not a wash.
- [ ] The three curveballs answered without freezing on ≥ 6 of the 8.
- [ ] Tradeoffs (Day 28) volunteered UNPROMPTED in ≥ 6 of 8 sessions.

Log each session in `cross_curriculum/verbal_rehearsal/PROGRESS.md` (score + one
weakness) — rehearsal without a logged debrief is just anxiety with extra steps.
