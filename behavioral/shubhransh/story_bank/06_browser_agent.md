# Story 06 — The Natural-Language Browser Agent (0→1 Under Ambiguity)

> **Hook (one line):** "I designed and led the build of a natural-language-
> controlled browser agent at Zamp — an agent that takes an instruction like
> 'go do this multi-step task on this website' and actually performs it —
> starting from a problem statement, not a spec."

**Company**: Zamp.ai · **Role**: SWE, design lead

---

## Why this story matters

This is the **ambiguity / 0→1** story. Senior loops always probe "tell me about
a time you were handed something undefined" — and most candidates answer with a
feature that had a PM and a spec. A browser agent in 2025 had neither: the
problem space (LLM-driven web automation) had no settled playbook, the failure
modes were open-ended, and the core design questions — how does the agent
perceive a page, how do you bound what it's allowed to do, how do you know it
succeeded — had to be answered from first principles and experiments. It's also
the freshest possible evidence for AI-agent engineering depth.

---

## STAR draft (first person — full version)

### Situation

Zamp's product automates enterprise workflows, and a large class of real
workflows have no API — they live behind web UIs [FILL: the motivating use
case(s) — which workflows/customers forced this; "portal X has no API and ops
does it by hand N times a week" is the concrete version]. The ask, at the level
it arrived, was roughly: *can our agents operate a browser to do multi-step
tasks from a natural-language instruction?* No spec, no established internal
pattern, and in 2025 no industry consensus on how to do this reliably.

### Task

I led the design and implementation of the browser agent: an agent that takes
a natural-language instruction and autonomously performs multi-step web tasks.
My actual first task, though, was upstream of any code: **turning an ambiguous
capability wish into a scoped, evaluable engineering problem.**

### Action (what I decided vs what I executed)

**Scoping decisions (the ambiguity-handling — this is what the story is about):**

- **Defining "works".** For a browser agent, the hard question isn't "can it
  click" — it's "how do we know it did the right thing." I decided [FILL: the
  evaluation approach — a task suite of representative workflows? success
  criteria per task? human review of runs?]. Deciding what success measurably
  means, before building, was the single highest-leverage move in the project.
- **Bounding autonomy.** An agent that can operate a browser on enterprise
  systems can also do damage. My design separated [FILL: the actual safety
  model — read vs write actions? confirmation gates on irreversible steps?
  domain allowlists? human-in-the-loop checkpoints?]. I treated "what is the
  agent allowed to do without a human" as a product decision to be made
  explicitly, not an emergent property of prompts.
- **The perception/action architecture.** [FILL: the core technical design —
  how the agent saw the page (DOM distillation? accessibility tree?
  screenshots/vision?), how actions were represented, how multi-step state was
  carried, what happened on failure/retry. This is the deep-dive material —
  reconstruct it precisely; it will carry a 15-minute technical follow-up.]
- **De-risking sequence.** Rather than aiming at the full vision, I sequenced:
  [FILL/VERIFY: the actual sequence — e.g., single known site scripted →
  single site NL-driven → generalized multi-site]. Each stage killed a
  specific unknown.
- **Observability from day one.** Because I'd already integrated Langfuse
  (story 04's setup), every agent run was traced — when a run failed, we could
  see the step-by-step decisions rather than guessing [VERIFY: that browser-
  agent runs were actually traced through Langfuse — if true, this connects
  two stories into one coherent platform narrative].

**What I executed:** [FILL: personally-built components vs team].

### Result

- [FILL: honest end state as of leaving in Mar 2026 — shipped to production
  for which workflows? pilot? demo-grade? Be exact: "designed and built X;
  it was at stage Y when I left" is a fine answer and much safer than an
  inflated one.]
- [FILL: any usage/reliability numbers that exist — tasks automated, success
  rate on the eval suite.]
- The scoping artifacts — eval suite, autonomy boundaries — outlived the
  first implementation [VERIFY].

---

## Metrics to verify

- [ ] `[FILL]` The motivating workflow(s) and who needed them.
- [ ] `[FILL]` Perception/action architecture specifics.
- [ ] `[FILL]` The evaluation design and any success-rate numbers.
- [ ] `[FILL]` The autonomy/safety model actually implemented.
- [ ] `[FILL]` Production status at departure — the exact truthful phrasing.
- [ ] `[FILL]` Team composition; my personally-built parts.

## Follow-up probes (3 levels deep)

**Thread A — ambiguity handling (the behavioral core):**
1. "Where did the requirements come from if there was no spec?"
2. "What did you explicitly decide NOT to build in v1, and who pushed back?"
3. "You made scoping calls with incomplete information. Name one that turned
   out wrong — how long did it take you to notice, and what did noticing cost?"

**Thread B — the technical deep-dive:**
1. "How does the agent decide what to click? Walk me through one step."
2. "Web pages change under you. How does the agent detect it's off-track
   mid-task, and what does recovery look like?"
3. "Your agent is about to submit a form that transfers money. What in your
   design stands between an LLM hallucination and that submit?"

**Thread C — the engineering judgment:**
1. "LLM agents are nondeterministic. How do you test one?"
2. "What was your reliability number, and how did you measure it honestly?"
3. "Would you have shipped it to run unattended on a customer's finance
   portal? Defend your answer either way."

## Question categories this story answers

- Ambiguity / undefined problem / 0→1
- "Tell me about something you built from scratch"
- Innovation / working at a technology frontier
- Risk judgment on a new capability
- AI/LLM engineering depth (current-market credibility)
- Scoping and sequencing under uncertainty

## 2-minute spoken compression (outline)

1. **The ask as it arrived (20s)**: enterprise workflows with no API; "can our
   agents operate a browser?" — no spec, no playbook, 2025.
2. **First move (20s)**: define "works" before building — the eval suite and
   per-task success criteria.
3. **Two design calls (40s)**: (a) autonomy boundaries as an explicit product
   decision — [the safety model]; (b) [the perception/action architecture in
   one sentence] with de-risking sequence: each stage killed one unknown.
4. **Result (25s)**: [honest end state + number if it exists]; traced end-to-end
   through the observability layer I'd built earlier.
5. *(Reserve: off-track detection, testing nondeterminism, the wrong scoping
   call.)*
