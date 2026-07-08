# Pop Quiz — System Design, Phase 6 (Staff Design)

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> driving moves, playbooks, and judgment a staff design round actually scores —
> not every edge case. If you can answer all of a topic's questions, you own the
> staff-design muscle; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech driving`

<!-- FORMAT: `## Topic — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Topic` + number. -->

## Driving the Design Conversation — `day_26_driving_the_design_conversation.py`
1. Two candidates draw the SAME architecture and get different levels. What is the delta the staff round actually scores?
2. What is the single most-repeated staff downgrade note, and what behavior earns it?
3. Name the six driving moves you say OUT LOUD in every design.
4. Which four of the eight moves are staff-critical — the ones that, if missing, CAP your level below staff?
5. Contrast the senior vs staff behavior on requirements/scoping. What does "driving" look like?
6. "Recommend, don't enumerate" — what's the difference, and what's the staff sentence shape for committing to an option?
7. What does "self-select the deep dive" mean, and why does it read as staff?
8. How do you handle uncertainty at the whiteboard so it reads as senior rather than weak?
9. How do you timebox a 45-minute round, and why is running out of clock in the deep dive a mid-level tell?

## Scaling Curveballs — `day_27_scaling_curveballs.py`
1. The interviewer says "now handle 10x the traffic." What is the move — and what is the move NOT?
2. What's the trap in the 10x question — which component do people wrongly scale first, and where's the real bottleneck?
3. Walk the scaling ladder vocabulary in rough order (stateless tier → … → coordination point).
4. "Scaling is a sequence of moving bottlenecks." What do you do after you relieve the first one?
5. "Now make it multi-region." What axis do you lead with, and why is it not an "add more boxes" question?
6. Name the three multi-region postures and the cost you must OWN for each.
7. Whatever multi-region posture you pick, which three risks must you name out loud?
8. "A senior engineer disagrees with your approach." What is this curveball actually testing, and what's the move (the sequence)?
9. What are the anti-patterns when handling the disagreement curveball, and what's the one-way vs two-way-door judgment?

## Naming Tradeoffs Unprompted — `day_28_naming_tradeoffs_unprompted.py`
1. What is the habit that most separates "drew a correct system" from "reasoned about a system"?
2. What is the three-part staff sentence shape for a tradeoff, and which clause is the actual staff tell?
3. What is the "pre-flight" method for knowing WHICH tradeoffs to volunteer for a given system?
4. Consistency: Strong vs Eventual — the axis, and when you pick each?
5. Feed materialization: fan-out on write (push) vs fan-out on read (pull) — the axis and when each wins?
6. Datastore: SQL/relational vs NoSQL/KV — the axis and the pick condition?
7. Sync call vs async-via-queue — the axis and when each?
8. Single primary vs sharded/multi-writer for the write path — the axis and the trigger to shard?
9. Why is a demand for "exactly-once" delivery a red flag, and what do you volunteer instead?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Driving the Design Conversation
1. Who was STEERING. The diagram is the same; the level is set by whether YOU led the scoping, surfaced tradeoffs before being asked, made recommendations (not enumerations), and drove the deep dive to the part that mattered — or whether the interviewer had to drive.
2. "Strong engineer, but I had to drive the conversation." It's earned by producing a correct architecture PASSIVELY — waiting to be told constraints, naming tradeoffs only when asked, listing options without committing, and going wherever the interviewer points.
3. (1) SCOPE OUT LOUD — propose scope + what's in/out, get agreement.
   (2) TRADEOFF-FIRST, UNPROMPTED — name the cost of your own choice before asked.
   (3) RECOMMEND, DON'T ENUMERATE — commit to a choice with a "why".
   (4) SELF-SELECT THE DEEP DIVE — name the hard part and drive to it.
   (5) TIMEBOX AND NARRATE THE PLAN — state a time budget and hold it.
   (6) MANAGE UNCERTAINTY HONESTLY — state assumptions, flag what you'd verify.
4. tradeoff_unprompted, made_recommendation, self_selected_deepdive, and handled_curveball (the Day 27 playbook). Missing ANY one of these four caps your level below staff even if everything else is present.
5. Senior WAITS for the interviewer to specify scale/constraints. Staff PROPOSES the scope — "I'll assume read-heavy, 100M DAU, eventual consistency OK for the feed; ranking and ads out of scope — sound right?" Proposing the box you're going to fill, then getting agreement, IS the leadership signal.
6. Enumerating = reciting A/B/C and looking up for approval. Recommending = committing plus a condition: "I recommend hybrid — push for the 99%, pull for celebrities." The shape is COMMIT + CONDITION ("I'd pick B because X; A if Y changes"), which proves you chose rather than defaulted.
7. Instead of going where the interviewer points, you name the RISKIEST/most interesting part yourself and ask to spend deep-dive time there — "the interesting part isn't the CRUD, it's fan-out under celebrity skew; can I spend our time there?" It reads as staff because it shows you know where the real difficulty is.
8. State assumptions explicitly and flag the boundary of your knowledge instead of bluffing: "I don't remember Kafka's exact default retention; the point is the log is replayable — I'd verify the number." Honesty about the edge of what you know reads as senior judgment; a confident wrong bluff is the failure.
9. Narrate the budget up front — "45 min: ~8 on requirements + estimation, 10 on high-level, 20 on the hard part, 7 buffer" — then hold it. Running out of clock in the deep dive is a preventable mid-level tell: it means you didn't manage the most valuable resource in the room, so you never reached the part that scores.

## Scaling Curveballs
1. The move: DON'T redesign. Find the component that SATURATES FIRST (the resource closest to its limit), name it, scale it with a named technique, then find the NEW next bottleneck. It is NOT raw cleverness or a from-scratch re-derivation under pressure — it's applying a playbook structurally.
2. The trap is scaling the STATELESS APP TIER first (everyone's instinct) because it's easy. The true bottleneck is usually a SINGLE point — one primary DB, one coordinator, one hot partition — that's already near its limit. The capacity model proves it: at 2x the app tier is fine and the write primary blows.
3. stateless app tier → horizontal scale-out behind an LB (easy; do first) → single-DB reads → read replicas + cache → single-DB writes → SHARD by a good partition key (the hard one) → hot key/partition → split the key / per-key cache / dedicated shard → cache → shard it, watch stampede on the 10x cold start → cross-service call → async/queue for backpressure → coordination point → the thing that CAN'T scale out; redesign to remove it.
4. Say out loud that scaling IS a sequence of moving bottlenecks, then find the NEW next bottleneck the relief exposed. E.g. after you shard the write primary (raising its capacity), the next-most-loaded component becomes the new saturation point — so you name and relieve that one too.
5. Lead with the CONSISTENCY-and-latency axis: "the hard part is WRITES; reads replicate easily." It's not "add more boxes" because the difficulty is concurrent cross-region writes and the consistency/latency posture, not raw capacity.
6. (a) Active-passive (failover): simple, but you pay RPO/RTO on failover and a wasted standby.
   (b) Active-active: low latency everywhere, but concurrent writes → CONFLICTS you must resolve (last-writer-wins? CRDTs? per-region partition ownership?).
   (c) Read-local / write-home: reads local, writes routed to a home region — the pragmatic middle; you eat cross-region write latency and must name it.
7. Data residency/compliance (e.g. keep EU data in the EU), cross-region replication lag, and split-brain risk under a network partition.
8. It tests INFLUENCE, not architecture — the most staff-specific probe. The move: (1) STEELMAN their position first ("their concern is operational simplicity, which is legitimate") — never dismiss; (2) reduce it to the DECIDING TRADEOFF and the evidence that would settle it ("if write p99 matters more than ops cost, my approach; else theirs — let's measure X"); (3) propose a reversible step / spike to decide with DATA not authority; (4) disagree-and-commit if overruled on a two-way-door, with a checkpoint to revisit.
9. Anti-patterns: winning by title/seniority, digging in on a two-way-door (reversible) decision, or folding instantly with no technical spine. The staff signal is JUDGMENT about which disagreements are worth the fight: fight hard on one-way (irreversible) doors; disagree-and-commit cheaply on two-way (reversible) ones.

## Naming Tradeoffs Unprompted
1. Surfacing the tradeoff behind each choice BEFORE the interviewer asks "why?". A design is a sequence of decisions; the staff answer narrates the decision AND its cost in the same breath, unprompted.
2. CHOICE → what you're GIVING UP → the CONDITION under which you'd choose differently ("I'd switch to X if Y changed"). The third clause — the condition — is the staff tell: it proves you CHOSE rather than DEFAULTED.
3. Pre-flight it: TAG the problem with its context (read-heavy? needs-strong-consistency? spiky? multi-region? social-graph? write-heavy?), and let those tags surface the specific tradeoffs whose triggers match — then volunteer each one. Tag honestly first; an unknown/wrong tag surfaces nothing.
4. Axis: correctness/latency vs availability/throughput. Pick STRONG for money, inventory, uniqueness — reads must reflect the last write. Pick EVENTUAL for feeds, counts, social — stale-by-seconds is fine and cheaper.
5. Axis: write amplification vs read cost. PUSH (fan-out on write) wins when read-heavy with bounded fan-out — precompute for cheap reads. PULL (fan-out on read) wins when write-heavy or huge fan-out (celebrity) — compute at read time. (Hybrid: push for the masses, pull for celebrities.)
6. Axis: query flexibility + transactions vs horizontal scale + O(1) access. Pick SQL for complex queries, joins, ACID across rows. Pick NoSQL/KV for known access patterns, massive scale, predictable latency. (If you later need ad-hoc analytics, add a separate OLAP path rather than compromise the serving store.)
7. Axis: simplicity/latency vs decoupling/burst absorption. SYNCHRONOUS when the caller needs the result now and the callee is fast. ASYNC via queue for spiky load, slow work, or when you need to decouple failures (backpressure).
8. Axis: simple ordering vs write scalability + rebalancing cost. SINGLE PRIMARY when write volume fits one node and you want simple ordering. SHARD/multi-writer when writes exceed one node — partition on a good key, accepting rebalancing cost.
9. "Exactly-once" delivery is usually a red flag: it demands coordination that's rarely worth the cost and often an illusion. Volunteer AT-LEAST-ONCE + IDEMPOTENT consumers instead — practical reliability without pretending — and say why.
