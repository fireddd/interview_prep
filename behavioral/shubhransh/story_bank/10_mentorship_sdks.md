# Story 10 — Mentoring the SDK Family Across Languages (Growing Others)

> **Hook (one line):** "After shipping the Java SDK, I deliberately didn't
> write the other-language SDKs myself — I wrote the design contract, then
> mentored the engineers building them, so the family shipped in parallel and
> every SDK behaved like one product."

**Company**: PhonePe (Walmart) · **Role**: SWE, SDK program lead
**Depends on**: [story 01](01_sdk_ownership.md) — same program, different axis.
Don't tell both cold in one loop; if story 01 was used, open this one with
"building on the SDK program I mentioned…"

---

## Why this story matters

Senior→staff loops explicitly probe **multiplication**: did you make other
engineers better, or just produce output? The strongest version of mentorship
isn't "I answered questions" — it's *designing the conditions under which
less-context engineers produce your-quality output*. That's what the design
contract + review model was. This is also the honest answer to "have you led
people?" for someone without formal reports: led through standards, review,
and teaching, with shipped SDKs as evidence.

---

## STAR draft (first person — full version)

### Situation

The Java SDK (story 01) proved the model, but merchants integrate in whatever
language their stack uses. We needed SDKs in [FILL: the actual languages —
Python? PHP? Node? .NET?], and the engineers available to build them
[FILL/VERIFY: who they were — same team? other teams? relative seniority?]
hadn't gone through the design journey I had: the signing subtleties, the
error-taxonomy decisions, the compatibility policy, the "merchant developer
never sees our internals" rule.

### Task

Get the SDK family shipped in parallel **without becoming the bottleneck and
without the family fragmenting into dialects** — each language idiomatic on
the surface, identical in behavior underneath.

### Action (what I decided vs what I executed)

- **Wrote the contract before mentoring anyone.** I documented what the Java
  SDK had learned the hard way: the API shape, signing behavior, the error
  taxonomy, retry/timeout semantics, the versioning and release policy [FILL:
  what the artifact actually was — a spec doc? the Java SDK annotated as
  reference implementation?]. Principle: **mentorship scales through
  artifacts, not availability.** Every question answered in a document is a
  question I never answer twice.
- **Separated the invariant from the idiomatic.** My explicit rule for the
  other-language authors: behavior is invariant (same request on the wire,
  same error semantics, same retry policy); *expression* is idiomatic (a
  Python SDK should feel like Python, not transliterated Java). This gave
  mentees a clear lane for their own judgment — which is what keeps mentorship
  from becoming dictation.
- **Reviewed designs, not just code.** I gated at the design level — [FILL:
  the actual mechanism: design reviews before implementation? API-surface
  sign-off?] — because a wrong API surface caught at code review is weeks of
  rework, and a public wrong API surface is forever.
- **Deliberately let go.** [FILL: one concrete instance of a mentee's decision
  I accepted despite doing it differently myself — the story's credibility
  hinges on ONE real example here. Its absence turns "mentored" into
  "supervised".]
- **CI/CD as inherited infrastructure.** The release pipeline pattern from the
  Java SDK became the template, so each new SDK started with working release
  machinery instead of rebuilding it [VERIFY].

### Result

- SDKs shipped in [FILL: languages + rough timeline], behaviorally consistent
  with the Java reference.
- The family — not just my Java SDK — carries the **~$1M revenue attribution**
  (see story 01's verification note on that figure).
- The engineers I mentored [FILL/VERIFY: any growth evidence — did any become
  the long-term owner of their SDK? promotion, scope growth?].
- I stayed out of the critical path: [FILL: evidence — e.g., releases of other
  SDKs happened without me].

---

## Metrics to verify

- [ ] `[FILL]` Languages, number of engineers mentored, their teams/levels.
- [ ] `[FILL]` The contract artifact — what it was; does a copy/memory survive?
- [ ] `[FILL]` The one "let go" example (mentee's call, accepted, worked).
- [ ] `[FILL]` One case where review caught a real design problem early.
- [ ] `[VERIFY]` Mentees' subsequent ownership/growth.
- [ ] `[VERIFY]` Timeline overlap — were the SDKs truly parallel?

## Follow-up probes (3 levels deep)

**Thread A — the mentorship substance:**
1. "Give me an example of something a mentee did differently than you would
   have. What did you do?"
2. "How did you decide when to overrule vs let them learn by shipping?"
3. "Did anyone ship something under your mentorship that turned out wrong?
   Whose failure was that?"
   *(The honest staff answer: within the contract, theirs to own and fix with
   my support; if the CONTRACT was silent on it, mine — the contract was my
   artifact.)*

**Thread B — scaling yourself:**
1. "You say artifacts over availability. What did mentees still need YOU for?"
2. "How would this have broken with 10 languages instead of [N]?"
3. "What did mentoring cost your own output, and how did you account for that
   with your manager?"

**Thread C — the person:**
1. "Tell me about the mentee who struggled most."
2. "What feedback did you give that was hard to deliver?"
3. "What did a mentee teach YOU?"
   *(Need one real answer each. If a struggle story doesn't exist within the
   SDK program, widen to any PhonePe/Zamp mentoring moment — but flag the
   context switch honestly.)*

## Question categories this story answers

- Mentorship / growing engineers
- Leading without formal authority / "have you managed anyone?"
- Scaling yourself out of the critical path (staff signal)
- Setting technical standards across a group
- Delegation and letting go

## 2-minute spoken compression (outline)

1. **Setup (15s)**: Java SDK shipped; family needed in [N] languages; I could
   be the author of one or the multiplier of all.
2. **The mechanism (40s)**: contract-before-mentoring ("mentorship scales
   through artifacts"); invariant behavior vs idiomatic expression — the lane
   for their judgment; design-level review gates.
3. **The letting-go proof (20s)**: [the one concrete example].
4. **Result (25s)**: parallel shipping, one product family, ~$1M attributed to
   the family, releases happening without me.
5. *(Reserve: the struggling mentee, the review catch, the overrule-vs-let-
   learn heuristic.)*
