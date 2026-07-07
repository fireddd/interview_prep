# Recall — Phase 6: Staff-Level System Design

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track system_design/phase6_staff_design`.

## Day 26 — Driving the Design Conversation (Senior → Staff)
- Q: Two candidates draw the SAME architecture and get different levels — what is the delta?
  A: Who was steering. Staff signal is that YOU led the scoping, surfaced
     tradeoffs before being asked, made recommendations, and drove the deep dive
     to the part that mattered — not the diagram itself.
- Q: What is the single most-repeated staff downgrade note, and how do you avoid earning it?
  A: "Strong engineer, but I had to drive the conversation." Avoid it by making
     the driving moves: scope out loud, volunteer tradeoffs, recommend + condition,
     self-select the deep dive, timebox, and handle curveballs.
- Q: Which four moves most separate staff from senior, and what happens if you miss one?
  A: Surface tradeoffs UNPROMPTED, make a RECOMMENDATION (commit + condition, not
     A/B/C), SELF-SELECT the deep dive, and have a CURVEBALL playbook. Missing any
     one caps your level below staff.
- Q: Why does stating assumptions / flagging the edge of your knowledge read as senior, not weak?
  A: Honesty about uncertainty ("I'd verify Kafka's exact retention; the point is
     the log is replayable") shows judgment about the boundary of what you know —
     bluffing is the mid-level tell.

## Day 27 — Scaling Curveballs ("now 10x / now multi-region / now they disagree")
- Q: On "now handle 10x", what's the move instead of redesigning, and what's the trap?
  A: Find the component that SATURATES FIRST (the resource closest to its limit),
     name a fix, then find the NEW next bottleneck — scaling is a sequence of
     moving bottlenecks. Trap: it's usually a SINGLE point (one write primary,
     coordinator, hot partition), not the stateless tier everyone scales first.
- Q: Among saturated components, which one is the real design problem?
  A: The one that CAN'T just scale out — a coordination point / single writer.
     Sharding or removing it is where the deep-dive work actually goes.
- Q: On "now make it multi-region", what axis do you lead with and what must you own?
  A: Lead with: reads replicate easily, WRITES are the hard part. Pick a posture
     (active-passive / active-active / write-home) and own its cost — conflict
     resolution, replication lag, data residency, split-brain under partition.
- Q: "A senior engineer disagrees with you" — what is this really testing, and the move?
  A: INFLUENCE, not architecture. Steelman their position, reduce it to the
     deciding tradeoff + the evidence that settles it, propose a reversible
     spike, and disagree-and-commit on two-way-door decisions.

## Day 28 — Naming Tradeoffs Unprompted
- Q: What is the staff sentence shape for stating a tradeoff, and which clause is the tell?
  A: CHOICE → what you're GIVING UP → the CONDITION under which you'd choose
     differently ("I'd switch to X if Y"). The third clause is the tell — it
     proves you chose rather than defaulted.
- Q: Why volunteer the tradeoff before being asked "why?", and how do you know which to raise?
  A: The interviewer scores whether you KNOW what you gave up. Pre-flight by
     TAGGING the problem (read-heavy? strong-consistency? spiky? multi-region?)
     and let the tags surface the specific tradeoffs to raise unprompted.
- Q: Give three of the catalog axes you should be able to state on demand.
  A: Strong vs eventual consistency, push vs pull (fan-out on write vs read), SQL
     vs NoSQL, sync vs async, single-primary vs sharded, write-through vs
     write-back, active-passive vs active-active, at-least-once vs "exactly-once".
- Q: Why is a demand for "exactly-once" delivery usually a red flag, and what do you offer instead?
  A: True exactly-once needs expensive coordination and rarely pays off. Offer
     at-least-once + idempotent consumers instead, and say why — that's the
     practical, defensible answer.
