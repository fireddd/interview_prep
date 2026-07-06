# Story 09 — Failure / Mistake `[FILL: story not yet chosen]`

> **Hook (one line):** `[FILL — after choosing. Target shape: "I made <real
> decision> which caused <real cost>; here's what I missed, what I did about
> it, and the mechanism I changed so it can't recur."]`

**Status**: SCAFFOLD. No drafted story yet. Like the conflict story, this
fails at selection more often than at delivery.

---

## What interviewers score (and the traps)

The failure question is a calibration probe: do you have accurate self-
perception, and did the failure produce a *mechanism change* rather than a
resolution to "be more careful"? The disqualifying answers:

1. **The humble-brag** — "I worked too hard / cared too much / my failure was
   taking on too much scope." Instant credibility loss at senior level.
2. **The no-fault failure** — a story where circumstances failed, not you.
   ("The project was cancelled", "requirements changed.") They asked about
   YOUR mistake.
3. **The trivial failure** — a typo-grade error with no real cost. Signals
   either no self-awareness or nothing bigger you're willing to share.
4. **The unprocessed failure** — real failure, but the lesson is generic
   ("communicate more"). The lesson must be specific enough to be checkable
   in your later behavior.

Target shape: **a genuine misjudgment (not just bad luck) → real cost you
state plainly and quantify → your OWN role named without hedging → concrete
recovery actions → a durable mechanism change → evidence the mechanism worked
later.** Senior interviewers listen hardest to the middle: do you say "I
decided X and X was wrong" without passive voice ("mistakes were made") or
diffusion ("we underestimated").

## Choosing the incident — selection criteria

- [ ] **It was a decision, not an accident** — you chose something, with the
      information available, and chose wrong.
- [ ] **Real, statable cost** — an outage, a missed quarter-goal, rework
      measured in weeks, a merchant/customer impact, a person you let down.
- [ ] **You were senior enough for it to be yours** — PhonePe/Zamp era
      preferred; a 2019-internship story reads as evasion for a 2027 senior loop.
- [ ] **Recovered, not rescued** — YOU drove the fix.
- [ ] **Safe to tell** — no confidentiality problems, no throwing a named
      colleague under the bus.
- [ ] **Not fatal to your core narrative** — it should complicate the picture
      ("owns big things, sometimes misjudges, corrects with mechanisms"), not
      contradict it. A payments-money-loss story is tellable IF the recovery
      is strong; pick deliberately.

### Candidate incidents to mine (prompts, not facts)

- **Epoch migration** (story 03): a job that broke or double-ran during
  cutover; a verification step you skipped that bit you; the missing-logs era
  — did YOU discover a failure late because of it?
- **SDK** (story 01): a breaking change or design flaw that shipped to
  external merchants and had to be walked back; a versioning/compat mistake.
- **DR / Mahape migration** (story 02): a migration step that caused impact.
- **Zamp** (stories 04–06): a browser-agent scoping call that burned weeks
  (Thread A.3 of story 06 explicitly asks this — if a real one exists, it can
  serve both files); an Actions Hub migration regression.
- **Morgan Stanley** (story 07): an automated number that was wrong; a
  methodology misunderstanding that reached review.
- **A people/process failure**: over-committed and delivered late to a
  stakeholder; sat on a risk you'd spotted; mentored someone poorly
  (connects to story 10's Thread C).
- `[FILL: the honest list — write down 3 real failures before picking 1.]`

## STAR skeleton (fill after selection)

### Situation
`[FILL: context + what was at stake. Keep short — the failure story spends its
time on the middle, not the setup.]`

### Task
`[FILL: what you were responsible for, so the failure is unambiguously yours.]`

### Action (in a failure story this section is: the mistake, plainly)
1. **The decision** — "I decided `[FILL]` because `[FILL: the reasoning, which
   must be reasonable-at-the-time — a defensible decision that was still
   wrong is a better story than a careless one]`."
2. **What I missed** — `[FILL: the specific blind spot: an unvalidated
   assumption, a stakeholder not consulted, a failure mode not priced in]`.
3. **How it surfaced + immediate response** — `[FILL: detection, containment,
   communication — did you surface it yourself? Self-reporting is a major
   credibility win if true]`.

### Result
1. **The cost, quantified, no hedging** — `[FILL]`.
2. **The mechanism change** — `[FILL: not "I learned to double-check" but the
   process/checklist/test/review-gate that now exists because of this]`.
3. **Evidence it stuck** — `[FILL: a later situation where the mechanism
   caught the same class of error]`.

## Metrics to verify
- [ ] `[FILL]` The cost figure (downtime, rework-weeks, money) — must survive
      probing.
- [ ] `[FILL]` The timeline of detection → containment → fix.
- [ ] `[FILL]` The mechanism change and its later save.

## Follow-up probes (3 levels deep)

**Thread A — ownership:**
1. "What share of this was you vs the team/circumstances?"
2. "You said you missed X. What information WAS available at decision time
   that you didn't use?"
3. "Who paid for this mistake besides you?"

**Thread B — the recovery:**
1. "Walk me through the first hour/day after you realized."
2. "What did you tell your manager/stakeholders, and when?"
3. "What would have happened if you'd stayed silent a week longer?"

**Thread C — the learning:**
1. "How do you know the lesson stuck — give me the later example."
2. "What's a failure since then? (Same class or a new one?)"
3. "What's your biggest current weakness that hasn't produced its failure yet?"
   *(Yes, they ask this. Have a real answer — a genuine growth edge with a
   mitigation you're already running, not a costume-weakness.)*

## Question categories this story answers
- Biggest mistake / failure
- A time you missed a deadline / shipped a bug with impact
- A decision you'd take back
- "Tell me about receiving hard feedback" (if the incident involved some)
- (HFT variant) "tell me about a time you were wrong and how fast you flipped"
  — trading firms weight speed-of-updating over depth-of-remorse; see
  `firm_specific/hft.md` for the re-cut

## 2-minute spoken compression (outline — finalize after drafting)
1. Stakes + my responsibility (20s)
2. The decision and its reasonable-at-the-time logic (25s)
3. What I missed; how it surfaced; what it cost — plainly (35s)
4. Recovery + the mechanism change (25s)
5. The later save that proves the mechanism (15s)
