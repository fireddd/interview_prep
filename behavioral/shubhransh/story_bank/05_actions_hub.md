# Story 05 — Actions Hub Extraction (Architecture Leadership)

> **Hook (one line):** "At Zamp I owned Actions Hub — our central tool
> registry for making any method or API call from a workflow. I extracted it
> out of the product monolith into our shared workflow SDK and, in doing so,
> broke a cyclic dependency that would have made our whole integration-hub
> vision impossible. Think of it as a more powerful n8n — with retryability
> and workers that scale independently."

**Company**: Zamp · **Role**: SWE, owner / architecture lead

---

## Why this story matters

This is the **architecture-leadership** story: spotting that a dependency
structure was fundamentally wrong, making the call to restructure it, and
turning a piece of product code into shared platform infrastructure. It shows
judgment about system boundaries — the staff-level trap is "how did you
justify restructuring with no feature output?" — and it's recent (2025–26,
AI-agent + workflow-orchestration domain) deep-technical evidence. The core
move is breaking a cyclic dependency, which is a clean, defensible piece of
architectural reasoning.

---

## STAR draft (first person — full version)

### Situation

Zamp automates enterprise customer workflows with LLMs — doc extraction,
invoice matching, PO processing — and every one of those workflows eventually
has to *do* something in the outside world: call a method, hit a third-party
API, write to a system of record. **Actions Hub was our central tool registry
for exactly that** — the single place any workflow went to make any method or
API call. It was a "more powerful n8n": unlike a fire-and-forget script, it
gave you retryability and workers you could scale independently of the caller.

The problem was where it lived. Actions Hub had grown up inside the product
codebase, and we had a bigger vision forming: an **integration hub** that
would own all our integrations and universal primitives — S3 encoding,
interceptors, the shared building blocks every service needs. But the
integration hub couldn't depend on **Pantheon** (our core product platform),
because Pantheon itself needed to depend on the integration hub. That's a
**cyclic dependency** — and Actions Hub sat right in the middle of it.
[FILL: rough scale — number of actions registered, number of agents/teams
consuming Actions Hub — source marks this STILL NEEDED.]

### Task

I owned Actions Hub and I took on the extraction: pull it out of the product
codebase into the **Zamp public workflow SDK** — our shared repo of common
service code — resolve the cyclic dependencies that the integration-hub vision
had exposed, and give workflow authors a cleaner way to register and run
actions. [FILL: before/after time-to-add-an-action — STILL NEEDED.]

### Action (what I decided vs what I executed)

**The architectural decisions (mine):**

- **Diagnose the cycle, then cut it in the right place.** The tempting fix is
  to let the integration hub depend on Pantheon, because that's how the code
  happened to be wired. The correct fix was the opposite: Pantheon needs the
  integration hub, so the integration hub must be the *lower* layer and can't
  depend upward. Actions Hub was the piece straddling both, so **I moved
  Actions Hub out** of the product code entirely, into the shared workflow
  SDK, which resolved the cyclic dependencies.
- **Turn product code into a platform primitive.** In the shared repo Actions
  Hub sat alongside the other universal primitives — S3 encoding,
  interceptors — so it became infrastructure any service could consume rather
  than something bolted to one product.
- **Two execution modes.** I introduced an **inline mode** and a **Temporal
  mode**. Inline runs the action in-process for the simple, latency-sensitive
  path; Temporal mode runs it as a durable workflow activity — that's where
  the retryability and independently-scalable workers come from. Giving
  callers both meant they weren't forced to pay for durability when they
  didn't need it, and could opt into it when they did.
- **Move the repo public → private.** Because Actions Hub now lived in the
  shared SDK and carried integration internals, I **moved that repo from
  public to private** as part of the extraction.

**Owned vs did:** I was the owner of Actions Hub. [FILL: team size and which
parts I designed/built personally vs delegated and reviewed — reconstruct
precisely before a loop.]

### Result

- Actions Hub extracted from the product monolith into the shared workflow
  SDK, and the **cyclic dependency between the integration hub and Pantheon
  was broken** — which is what unblocked the integration-hub vision at all.
- Workflow authors got **inline and Temporal execution modes**, so orchestrated
  actions now had retryability and independent worker scaling out of the box.
- [FILL: measurable consequence — before/after time-to-add-an-action, number
  of actions/teams onboarded post-extraction — STILL NEEDED.]

---

## Metrics to verify

- [ ] `[FILL]` Scale: number of actions, agents, consuming teams.
- [ ] `[FILL]` Before/after time-to-add-an-action.
- [ ] `[FILL]` Team: who else worked on it; what "owned/led" concretely meant.
- [ ] `[FILL]` Any incident/velocity number attributable to the extraction.

## Follow-up probes (3 levels deep — with answers)

**Thread A — the design:**

1. *"Sketch the before and after for me."*
   → Before: Actions Hub lived inside the product code, entangled such that the
   integration hub would have had to depend on Pantheon while Pantheon depended
   on the integration hub. After: Actions Hub lives in the shared workflow SDK
   as a universal primitive next to S3 encoding and interceptors; the
   integration hub is a clean lower layer with no upward dependency.

2. *"Why not just let the integration hub depend on Pantheon and be done?"*
   → Because that's the cycle. Pantheon needs the integration hub, so if the
   hub also depends on Pantheon you can never build or deploy one without the
   other, and the layering is meaningless. The integration hub has to be the
   foundation everything else sits on, so its dependencies point strictly
   downward. Moving Actions Hub out was the minimal cut that made that true.

3. *"You gave callers inline and Temporal modes. When does each win, and what's
   the failure story for a Temporal action mid-run?"*
   → Inline for simple, latency-sensitive, idempotent-or-cheap calls where
   durability isn't worth the overhead. Temporal for anything that must survive
   a worker crash or needs bounded retries — the activity is durably recorded,
   so a crash resumes from the last completed step rather than replaying side
   effects. [FILL: exact retry/timeout policy defaults if asked deeper.]

**Thread B — the justification (the staff trap):**

1. *"This shipped no user-visible feature. How did you justify it?"*
   → It wasn't optional polish — the integration-hub vision was literally
   blocked by the cyclic dependency. You cannot build a hub that everything
   depends on if it also depends back on the product. So the "feature" was
   unblocking every future integration; extraction was the precondition, not a
   nice-to-have.

2. *"How did you know the coupling was the real blocker and not aesthetics?"*
   → Because it wasn't a style opinion — it was a compile/deploy-time cycle.
   You can point at the exact edges: integration-hub → Pantheon and Pantheon →
   integration-hub. A dependency graph with a cycle in it is a fact, not a
   taste.

3. *"If you'd been wrong — extraction done, nothing improved — how would you
   have known?"*
   → The concrete pre-committed signal was: could the integration hub build and
   deploy without Pantheon in its dependency closure? If after the move that was
   still false, the cut was in the wrong place and I'd have kept going. [FILL:
   confirm this was framed as an explicit success check up front.]

**Thread C — the leadership:**

1. *"What did you personally build vs review?"*
   → [FILL: precise split — you owned Actions Hub; state what you designed and
   coded vs delegated.]

2. *"Who disagreed, and what was their alternative?"*
   → [FILL: if there was pushback on public→private or on adding Temporal mode,
   name it and how you resolved it; otherwise say alignment was straightforward
   because the cycle was demonstrable.]

3. *"What did you concede that you still think was wrong?"*
   → [FILL: one honest trade-off — e.g., keeping inline mode around added a
   second code path to maintain.]

## Question categories this story answers

- Architecture / technical-leadership story
- Justifying platform/infra work with no direct feature output
- Dependency management / breaking a cyclic dependency
- Turning product code into reusable platform infrastructure
- Recent (2025–26) senior-scope evidence; AI-agent + workflow-orchestration
  domain credibility
- "Tell me about a system you redesigned"

## 2-minute spoken compression (outline)

1. **What it is (20s)**: Actions Hub — Zamp's central tool registry for any
   method or API call from a workflow; a more powerful n8n with retryability
   and independently-scalable workers.
2. **The problem (25s)**: it lived in the product code, and our integration-hub
   vision hit a cyclic dependency — the hub couldn't depend on Pantheon because
   Pantheon needs the hub, and Actions Hub sat in the middle.
3. **The call (30s)**: I moved Actions Hub out into the shared workflow SDK
   next to the universal primitives, which broke the cycle and made the hub a
   clean lower layer.
4. **The design (20s)**: introduced inline and Temporal execution modes so
   callers pay for durability only when they need it; moved the repo
   public → private.
5. **Result (20s)**: cycle broken, integration-hub vision unblocked, orchestrated
   actions got retryability + independent scaling. [FILL: onboarding-time number.]
6. *(Reserve: inline-vs-Temporal failure semantics, the dependency-graph
   argument, what "owned" meant on the team.)*

## Amazon LP mapping

- **Invent and Simplify** — reframed a piece of tangled product code as a
  reusable workflow primitive (inline + Temporal modes) in the shared SDK; the
  "more powerful n8n" framing.
- **Dive Deep** — diagnosed the actual cyclic dependency (integration hub ↔
  Pantheon) rather than papering over it, and cut it at the correct layer.
- **Ownership** — owned Actions Hub end to end and took on platform-level
  restructuring that unblocked others' work, not just my own feature.
- **Are Right, A Lot** — chose the counter-intuitive direction (hub as the
  lower layer, Actions Hub moved out) because the dependency graph made the
  right answer provable, not a matter of taste.
