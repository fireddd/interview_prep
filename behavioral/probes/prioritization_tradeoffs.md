# Probe Bank — Prioritization & Trade-offs

The judgment axis: **can you choose under constraint, name what you sacrificed,
and stand behind it?** Weak answers describe being busy; strong answers
describe *pricing* — what each option cost, what you paid, and the moment you
knew you'd chosen right or wrong. At senior+ they especially probe trade-offs
where BOTH options were owned by you (engineering quality vs delivery, platform
vs product) because those can't be blamed outward.

## The answer structure for trade-off questions

1. **The constraint, honestly** — time, people, risk budget; why you couldn't
   have both.
2. **The options priced** — 2–3 real options with their costs. Naming the
   rejected option's genuine merits is what makes the chosen one credible.
3. **The decision rule** — the principle that picked the winner: reversibility,
   blast radius, time-to-evidence, merchant/customer impact. Interviewers
   remember rules, not conclusions.
4. **What you paid** — the sacrifice, stated plainly, plus who bore it and
   whether you told them at the time.
5. **The verdict** — did the bet resolve? What would flip your decision today?

## The questions

- "Tell me about a time you had to sacrifice quality for speed — or refuse
  to." (03 — migration verification depth vs timeline; 06 — v1 scoping)
- "How did you justify platform/refactor work over features?" (05 Actions Hub
  — the canonical answer; the level-2 probe is "what metric did you commit to
  BEFORE starting?")
- "Tell me about killing or descoping something you'd invested in." (`[FILL:
  needs a real instance — a feature/approach abandoned at PhonePe or Zamp;
  sunk-cost questions require a real corpse]`)
- "Two stakeholders wanted different things from you. Walk me through it."
  (07 — desk vs Valuation Control; 01 — merchant ergonomics vs internal
  convenience)
- "How do you decide what to do yourself vs delegate?" (10 — the SDK program's
  decided/executed/delegated split; the rule: keep the one-way doors, delegate
  the reversible)
- "Tell me about a risk you consciously accepted." (02 — drill scope
  decisions; 03 — migration ordering. Strong shape: named the risk in advance,
  sized it, had a tripwire.)
- "Tell me about a deadline that forced a design you didn't like." (`[FILL:
  candidate incident]`)
- "You have one week and three P0s. What do you actually do?" (hypothetical —
  answer with the decision rule + a real past instance as evidence you've run
  it)
- "What's something important you deliberately did NOT do in your last role?"
  (06 — the not-built v1 list; the gap year itself is also a prioritization
  answer — see story 11)
- "How do you handle being asked for an estimate you don't believe?"
  (integrity-flavored: the honest range + the assumption ledger + the
  escalation if pressed. `[FILL: a real instance strengthens it]`)

## Drill notes

- Three `[FILL]` prompts need incidents; mine them during story 08/09
  selection — the same memory sweep usually surfaces all five.
- For every trade-off story, pre-answer the standard level-3: **"knowing the
  outcome, was it the right call?"** The strong answer separates decision
  quality from outcome quality — a good call that resolved badly, defended as
  a good call, is one of the highest-signal senior answers available.
- HFT re-cut: trading firms ask trade-off questions as speed drills
  ("latency vs correctness, pick now"). Same decision rules, delivered in
  seconds, with expected-value language. See `../firm_specific/hft.md`.
