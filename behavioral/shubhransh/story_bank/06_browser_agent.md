# Story 06 — The Natural-Language Browser Agent (0→1 Under Ambiguity)

> **Hook (one line):** "At Zamp I designed and led a natural-language browser
> agent — it takes an SOP written in plain English and actually drives a real
> browser to execute it, for enterprise workflows that live behind web UIs
> with no API. It's live today for our internal ops team, running a chargeback
> process that generates about $8k a month; the goal is to put that
> natural-language-controlled browser directly in customers' hands."

**Company**: Zamp · **Role**: SWE, design lead (team of 2 — me + 1 supporting dev)

---

## Why this story matters

This is the **ambiguity / 0→1** story, and it's also the strongest
data-driven-decision story I have. Senior loops always probe "tell me about a
time you were handed something undefined," and most candidates answer with a
feature that had a PM and a spec. This had neither: LLM-driven web automation
in 2025 had no settled playbook, the failure modes were open-ended, and the
core questions — which model, which framework, how do you record what the agent
did, how do you keep the cost sane — all had to be answered from experiments,
not opinions. It's the freshest possible evidence for AI-agent engineering
depth and for making expensive choices on data rather than hype.

---

## STAR draft (first person — full version)

### Situation

Zamp automates enterprise customer workflows, and a large class of real
workflows have **no API** — they only exist behind a web UI that a human ops
person clicks through by hand. Chargebacks were the concrete forcing case:
[FILL: which portal(s)/customers, and roughly how often ops did it manually —
source doesn't specify the exact portal]. The ask, at the level it arrived,
was: *can an agent take our standard operating procedure, written in natural
language, and just go do it in the browser?* No spec, no established internal
pattern, and in 2025 no industry consensus on how to do this reliably.

### Task

I led the design and build of a **natural-language, Langfuse-controlled browser
agent** that executes actions directly from an SOP. But the real first task was
upstream of any code: turning "can an agent drive a browser?" into a set of
answerable, measurable engineering questions — which model, which framework,
how we prove it worked, and how we keep it affordable enough to run in
production.

### Action (what I decided vs what I executed)

**The infrastructure I stood up:**

- **Selenium grid + CDP session lifecycle.** The agent mints a **CDP URL /
  session id** before a run and releases it after, so browser sessions are
  provisioned and cleaned up cleanly rather than leaking.
- **Per-session video recording → S3.** A recorder captures **every action the
  agent takes** in a session and uploads the video to S3 afterward — so a
  customer can literally watch what the agent did on their portal. For an
  agent operating a finance UI, that auditability wasn't optional.
- **Cost observability via Langfuse.** Every run's activity is **stitched into
  Langfuse**, so per-run LLM cost is visible rather than a mystery. (This
  builds directly on the Langfuse multi-tenancy work from story 04 — same
  observability layer.)
- **Human-in-the-loop.** The agent raises a **`more_input_required`** flag when
  it hits something it can't or shouldn't decide alone — a username, a password,
  a judgment call — and hands back to a human through a Modal-hosted chat plugin
  rather than guessing.

**The data-driven model & framework evaluation (this is the judgment core):**

- **Models.** I didn't pick on vibes — I measured cost, latency, and quality.
  **Computer-use models did much worse** than traditional approaches on our
  tasks. **Gemini-3-pro came out best on cost and latency.** **Claude Opus 4.6
  matched Gemini on quality but ran ~4× the cost** — so for a high-volume
  production process, Gemini was the right economic call while Opus stayed the
  quality benchmark.
- **Frameworks, each killed for a concrete reason:**
  - **browser-use** (chain-of-thought driven) — worked, but too slow.
  - **Browserbase Stagehand** (extract / act / observe / agent primitives) —
    faster, but it had **no session recording and missed the timeline**, so we
    dropped it. Losing the recording and the auditable timeline was a hard no
    for a finance workflow, regardless of speed.
  - **Google Computer Use** — failed basic tasks outright.
  - **Vercel agent browser** (Rust, hooked into Modal) — faster; a serious
    contender.
- **Cost optimization at runtime.** Paying an LLM on every single run of a
  repetitive process is wasteful. So once a workflow was stable I **extracted
  the selectors from the LLM's run and replayed them via a plain Playwright
  script** — the LLM figures the flow out once, then cheap deterministic replay
  handles the repeat volume. Plus **prompt caching** on the LLM path itself.

**Frugality — the Selenium → Modal migration:**

- I migrated the browser infra from **Selenium grid to Modal** — cheaper to run
  and it handled file downloads more cleanly. **Modal gave Zamp $250k in startup
  credits**, which made the economics of running this at volume work.

**What I executed:** I **led the effort as design lead on a two-person team** — me
plus one supporting dev — so I owned the architecture and the model/framework
evaluation and split the build with the one other engineer.

### Result

- **Live for our internal users (the ops/FDE team)** running a **chargeback
  process that generates ~$8k / month** for Zamp — a shipped, revenue-touching
  agent, not a demo. The **next step is exposing it to customers** as a
  natural-language-controlled browser they drive themselves.
- Cost driven down through the selector-replay + prompt-caching approach and the
  Selenium → Modal migration (backed by $250k in Modal credits).
- Every run is **recorded to S3 and cost-traced in Langfuse**, so it's auditable
  and its economics are visible.
- [FILL: any success-rate / volume numbers on the eval suite beyond the $8k
  figure, if they exist.]

---

## Metrics to verify

- [ ] `[FILL]` The exact motivating portal(s)/customer for the chargeback flow.
- [ ] `[FILL]` Success-rate / task-volume numbers beyond the $8k/month figure.
- [x] Production status: **live for internal users** (ops/FDE team) on the
      chargeback process; customer-facing self-serve is the goal, not yet shipped.
      ✓ RESOLVED.
- [x] Team composition: **2-person team — me as design lead + 1 supporting dev.**
      ✓ RESOLVED.

## Follow-up probes (3 levels deep — with answers)

**Thread A — ambiguity handling (the behavioral core):**

1. *"Where did the requirements come from if there was no spec?"*
   → From the SOP itself. The one artifact that existed was the human ops
   procedure written in natural language, so I made *that* the interface — the
   agent's job is to execute the SOP — and turned the open-ended "drive a
   browser" wish into concrete, testable questions: which model, which
   framework, how we record and prove each run.

2. *"What did you explicitly decide NOT to do, and who pushed back?"*
   → I decided the agent would **not** run fully unattended on ambiguous steps —
   `more_input_required` hands back to a human for credentials or judgment calls.
   [FILL: any pushback that wanting more autonomy meant more manual touchpoints;
   name who and how resolved.]

3. *"Name a scoping call that turned out wrong."*
   → Adopting Browserbase Stagehand looked right on speed, but it had no
   recording and missed the timeline — for a finance workflow that was
   disqualifying, so I dropped it and kept the recorder-per-session design.
   [FILL: how long the Stagehand evaluation cost before dropping it.]

**Thread B — the technical deep-dive:**

1. *"How does the agent actually act on a page — walk me through one step?"*
   → It drives a real browser over a CDP session minted per run; the LLM,
   working from the SOP, decides the next action, the framework executes it, and
   the recorder captures it. Once a flow is stable I extract the selectors from
   that LLM run and replay them deterministically with Playwright so we don't pay
   the model every time.

2. *"How do you keep the cost sane at volume?"*
   → Three levers: selector extraction + Playwright replay so repeat runs are
   deterministic and LLM-free; prompt caching on the LLM path; and the
   Selenium → Modal migration for cheaper infra. Every run's cost is stitched
   into Langfuse so I can actually see per-run economics and target the
   expensive ones.

3. *"Your agent is about to submit a form that moves money. What stands between
   an LLM hallucination and that submit?"*
   → The `more_input_required` human-in-the-loop gate on anything requiring
   credentials or judgment, and the fact that stabilized flows run as
   deterministic Playwright replays rather than fresh LLM decisions. Plus the
   per-session recording gives an auditable trail of exactly what happened.
   [FILL: whether irreversible submits had an explicit confirmation gate.]

**Thread C — the engineering judgment (data-driven):**

1. *"LLM agents are nondeterministic. How did you choose a model?"*
   → On measured cost, latency, and quality — not reputation. Computer-use
   models underperformed; Gemini-3-pro won on cost+latency; Claude Opus 4.6
   matched Gemini's quality but at ~4× the cost, so Opus was my quality yardstick
   and Gemini was the production choice for a high-volume process.

2. *"Why not just use the best framework everyone's talking about?"*
   → I ran them against our own tasks. browser-use worked but was slow; Google
   Computer Use failed basics; Stagehand was fast but couldn't record or hold
   the timeline; Vercel's Rust agent browser on Modal was fast and a real
   contender. The decisive criteria were our constraints — auditable recording
   and cost — not general buzz.

3. *"Would you run it unattended on a customer's finance portal? Defend it."*
   → For a stabilized flow like chargebacks, yes — but deliberately hedged:
   deterministic replay for the known path, `more_input_required` for anything
   it shouldn't decide, and full video + Langfuse traces so every run is
   auditable after the fact. I wouldn't run a fresh, un-stabilized LLM flow
   unattended on money movement.

## Question categories this story answers

- Ambiguity / undefined problem / 0→1
- "Tell me about something you built from scratch"
- Data-driven decision-making (the model/framework eval)
- Innovation / working at a technology frontier
- Cost / frugality engineering
- Risk judgment on a new AI capability
- AI/LLM engineering depth (current-market credibility)

## 2-minute spoken compression (outline)

1. **The ask as it arrived (20s)**: enterprise workflows with no API; "can an
   agent execute our SOP in a real browser?" — no spec, no playbook, 2025.
2. **The infra (20s)**: Selenium grid, CDP session per run, a recorder that
   videos every action to S3, and cost traced into Langfuse.
3. **The data-driven calls (35s)**: measured models — Gemini-3-pro best on
   cost/latency, Opus 4.6 same quality at ~4× cost; measured frameworks and
   dropped Stagehand because it couldn't record or hold the timeline.
4. **Frugality (20s)**: selector-extraction + Playwright replay + prompt caching
   to stop paying the LLM every run; migrated Selenium → Modal ($250k credits).
5. **Result (20s)**: live for our internal ops team on a chargeback process making
   ~$8k/month, with a `more_input_required` human-in-the-loop gate; next step is
   putting it in customers' hands.
6. *(Reserve: CDP lifecycle, the Stagehand wrong-call, the money-submit safety
   argument.)*

## Amazon LP mapping

- **Invent and Simplify** — built a natural-language, SOP-driven browser agent
  for workflows that had no API; collapsed "human clicks through a portal" into
  an executable agent.
- **Are Right, A Lot** — chose models and frameworks on measured cost/latency/
  quality (Gemini vs Opus, dropping Stagehand for missing recording) rather than
  on hype.
- **Frugality** — selector-replay + prompt caching to avoid paying the LLM every
  run, and the Selenium → Modal migration backed by $250k in credits.
- **Bias for Action** — shipped it to production on a real revenue-touching
  chargeback flow (~$8k/month) at a frontier with no established playbook, rather
  than waiting for the space to settle.
