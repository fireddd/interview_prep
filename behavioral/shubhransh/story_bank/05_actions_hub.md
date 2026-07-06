# Story 05 — Actions Hub Modular Migration (Architecture Leadership)

> **Hook (one line):** "I led the migration of Zamp's Actions Hub to a modular
> architecture — decoupling action registration from agent execution — so that
> adding a new agent capability stopped requiring changes to the execution
> core."

**Company**: Zamp.ai · **Role**: SWE, migration lead

---

## Why this story matters

This is the **architecture-leadership** story: identifying that a system's
coupling was taxing the whole team, designing the decoupled target state,
and leading (not just doing) the migration. It shows judgment about *when*
architecture work is worth it — the staff-level trap question is "how did you
justify a refactor with no feature output?" — and it's your most recent
deep-technical leadership evidence (2025–26, AI-agent domain, which Uber and
Databricks are both actively hiring around).

---

## STAR draft (first person — full version)

### Situation

Zamp's Actions Hub was the catalog of actions our AI agents could perform —
the things an agent can actually *do* in the world [FILL: rough scale — how
many actions, how many agents/teams consuming them]. In the original design,
action registration was coupled to agent execution: [FILL: the concrete
coupling — e.g., adding or modifying an action meant touching the executor
code paths / redeploying the agent runtime / every action change was a change
to the core]. The cost showed up as [FILL: the honest tax — slow action
onboarding? risky deploys where a bad action definition could break the
executor? teams blocked on the core team?].

### Task

I led the migration to a modular architecture where **action registration was
decoupled from agent execution** — actions became self-contained, registerable
units, and the execution engine consumed a registry rather than compiling in
knowledge of each action.

### Action (what I decided vs what I executed)

**The architectural decisions (mine):**

- **The contract.** The heart of the design was the interface between an
  action and the executor: [FILL: what an action had to declare — schema for
  inputs/outputs? auth requirements? side-effect classification?]. Registry
  pattern: executor knows the contract, not the catalog.
- **Where to draw the module boundary.** The tempting cut and the correct cut
  are rarely the same. [FILL: one real boundary decision and its trade-off —
  e.g., did validation live with the action or the executor? who owned retries?]
- **Migration strategy over big-bang.** [FILL/VERIFY: the actual approach —
  presumably: new registry alongside old wiring, migrate actions incrementally,
  old path deleted last. Reconstruct what was true.] Reasoning: an in-place
  rewrite of the execution path with live agents on it fails the "what if
  you're wrong" test; incremental migration gives you a rollback story at
  every step.
- **The pitch.** This was refactor work competing with feature work. I sold it
  on [FILL: the actual argument made — action onboarding time? incident risk?
  the browser-agent work (story 06) needing dynamic action registration?
  If the browser agent was the forcing function, connect them explicitly —
  "the modular hub is what made the browser agent's action model possible" is
  a strong causal chain].

**Led vs did:** "Led the migration" must be precise — [FILL: team size; which
parts I designed and built personally vs delegated and reviewed].

### Result

- Action registration decoupled from execution: adding an action went from
  [FILL: before — core change + redeploy?] to [FILL: after — self-serve
  registration?].
- [FILL: measurable consequence — onboarding time for a new action, number of
  actions added post-migration vs pre, incident reduction].
- Downstream: [VERIFY: whether the browser agent or org-onboarding workflows
  built on the new architecture — the "platform enabled products" close].

---

## Metrics to verify

- [ ] `[FILL]` Scale: number of actions, agents, consuming teams.
- [ ] `[FILL]` The concrete coupling pain (with one incident/anecdote if any).
- [ ] `[FILL]` The action contract's actual shape.
- [ ] `[FILL]` Migration mechanics: parallel path? duration? rollbacks needed?
- [ ] `[FILL]` Team: who else worked on it; what "led" concretely meant.
- [ ] `[FILL]` Before/after time-to-add-an-action.

## Follow-up probes (3 levels deep)

**Thread A — the design:**
1. "Sketch the before and after architecture for me."
2. "What does the executor do when a registered action misbehaves — bad
   schema, hangs, throws? Who owns that failure?"
3. "Your registry is now a runtime dependency and a single point of failure.
   How is it versioned, and what happens to in-flight agent runs when an
   action definition changes underneath them?"

**Thread B — the justification (the staff trap):**
1. "This shipped no user-visible feature. How did you justify it?"
2. "How did you know the coupling was the real bottleneck and not just
   engineering aesthetics?"
3. "If you'd been wrong — migration done, velocity unchanged — how would you
   have known, and what would you have done?"
   *(Strong answer names the metric chosen BEFORE the migration, not after.)*

**Thread C — the leadership:**
1. "What part did you personally build vs review?"
2. "Who disagreed with the design, and what was their alternative?"
3. "What did you concede in the design that you still think was wrong?"

## Question categories this story answers

- Architecture / technical-leadership story
- Justifying tech-debt / platform work to the business
- Migration with live consumers (secondary to story 03 — don't use both in
  one loop unless asked)
- Recent (2025–26) senior-scope evidence; AI-agent systems domain credibility
- "Tell me about a system you redesigned"

## 2-minute spoken compression (outline)

1. **The tax (25s)**: Actions Hub coupled registration to execution — every
   new capability was a core change; [the concrete pain].
2. **The target (20s)**: actions as self-contained registerable units; executor
   knows the contract, not the catalog.
3. **Two decisions I'd defend (35s)**: (a) [the boundary decision]; (b)
   incremental migration with a rollback story at every step over big-bang.
4. **The pitch (15s)**: how I sold refactor work — [the argument].
5. **Result (25s)**: [before → after onboarding], and it's what [browser
   agent / downstream] was built on.
6. *(Reserve: failure-handling design, registry versioning, the disagreement.)*
