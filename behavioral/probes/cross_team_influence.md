# Probe Bank — Cross-Team Influence (Without Authority)

The staff-defining axis: moving people and decisions you don't control. The
interviewer's real question is **"where does your leverage come from when the
org chart gives you none?"** — and the credible sources are: evidence, artifacts
that make the right thing cheap, framing that aligns incentives, and earned
trust. "I explained it well and they agreed" is not a mechanism.

## The answer structure for influence questions

1. **The gap** — who owned the decision, what you wanted changed, why they had
   no default reason to care. State their incentives fairly.
2. **The mechanism** — the specific lever: reframed in their terms (RBAC → the
   maintainers' enterprise users, not Zamp's need), made compliance cheap
   (epoch-cli, migration help, the SDK design contract), brought evidence
   (parallel-run diffs, reconciliation matches), or borrowed trust (the
   sponsor/escalation agreed in advance for the DR drill).
3. **The friction** — where it didn't work at first. Influence stories without
   resistance are persuasion anecdotes; the level-2 probe always hunts for the
   resistance, so lead with it.
4. **The lasting change** — did the influenced behavior survive after you
   stopped pushing? That's the difference between influence and pressure.

## The questions

- "Tell me about a time you influenced a decision owned by another team." (04
  RBAC — external maintainers; 03 — team migration ordering/standards)
- "How do you get engineers to adopt something they didn't ask for?" (03 —
  epoch-cli + standards-at-migration-leverage; 10 — the design contract)
- "Tell me about coordinating people who don't report to you under time
  pressure." (02 DR drill — the canonical answer)
- "Describe convincing a more senior person they were wrong." (`[FILL: needs a
  real instance — mine story 07's desk/VC mediation or story 08 once chosen]`)
- "How did you handle a team that simply refused?" (03 Thread B — have the
  named-team anecdote ready)
- "Tell me about influencing without being in the room." (10 — artifacts over
  availability; 01 — the compatibility policy governing future work)
- "When did you escalate, and how?" (08 once drafted; 02 — pre-agreed
  escalation path. The strong shape: escalated *jointly*, with a neutral
  write-up, as a decision-request not a complaint.)
- "How do you build trust with an SRE/platform/control-function counterpart
  whose job is to say no?" (02 — SREs; 07 — Valuation Control: you earn a
  skeptic's yes with verification artifacts, not enthusiasm)
- "Tell me about a time your influence attempt failed." (`[FILL: needs a real
  instance — the honest miss and what you changed about your approach]`)

## Drill notes

- Two `[FILL]` questions above have no story yet — resolve them when drafting
  story 08; they are common level-1 prompts, not exotic ones.
- For every influence story, pre-compute the level-3 probe: **"what would the
  other party say about how you handled it?"** If you wince, re-work the story
  (or your memory of it) until the answer is tellable — interviewers at
  Uber/Databricks do ask exactly this.
- HFT variant: influence questions at trading firms compress to "how do you
  argue?" — they want speed, directness, and updating on evidence, not
  stakeholder choreography. Same stories, re-cut: lead with the evidence
  mechanism, drop the process narrative. See `../firm_specific/hft.md`.
