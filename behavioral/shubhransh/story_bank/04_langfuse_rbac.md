# Story 04 — Introducing RBAC at Langfuse (Influence Without Authority / Open Source)

> **Hook (one line):** "At Zamp I integrated Langfuse for LLM observability,
> hit a real access-control gap for our compliance needs, and instead of
> working around it I introduced RBAC — contributing to an open-source project
> our stack depended on."

**Company**: Zamp.ai · **Role**: SWE
**Public artifact**: `[VERIFY: the actual Langfuse PR(s)/issue link, and whether
merged upstream vs carried on a fork — THIS DETERMINES HOW THE WHOLE STORY IS
TOLD. Resolve before anything else in this file.]`

---

## Why this story matters

Three signals in one story: **influence without authority** (you changed a
project you didn't own, convincing maintainers who owed you nothing),
**open-source citizenship** (public evidence of code quality under external
review), and **security/compliance judgment** (you saw that "everyone can see
all LLM traces" was an access-control problem before it became an incident).
For Databricks (open-source DNA: Spark, MLflow, Delta) this story is
firm-specific gold — see `firm_specific/databricks.md`.

> **Fact gate:** the strength of every claim below depends on the `[VERIFY]`
> above. "Merged upstream after review-driven redesign" and "we ran a fork
> because upstream declined" are BOTH tellable stories — but they are different
> stories. Do not rehearse this file until you know which one is true.

---

## STAR draft (first person — full version)

### Situation

At Zamp we were building AI-driven automation for enterprise customers, and I
integrated Langfuse to get observability over our LLM systems — traces,
evaluations, cost tracking across agent runs. The integration worked, but it
exposed a gap: [FILL: the precise gap — e.g., anyone with project access could
see all traces, including ones containing customer data; no role separation
between engineers, ops, and admin functions]. For an enterprise product with
compliance requirements, "observability tool where every user sees everything"
is not a footnote — LLM traces contain prompts, and prompts contain customer
data.

### Task

Nobody assigned me "go add RBAC to an open-source project." The task I was
given was observability; the task I *defined* was: our access-control posture
has a hole, and the right fix is in Langfuse itself, not in a wrapper we'd
maintain forever. I took on introducing RBAC — role-based access control — for
our Langfuse usage [VERIFY: scope — upstream contribution, self-hosted
configuration + contribution, or internal fork].

### Action (what I decided vs what I executed)

- **Framing the problem as theirs, not just ours.** For an open-source
  maintainer, "my company needs X" is noise; "your enterprise self-hosting
  users need X, here's the design" is a contribution. I wrote up the use case
  in those terms [VERIFY: issue/discussion link and how the proposal was
  actually made].
- **Designing for their architecture, not ours.** The design had to fit
  Langfuse's existing model — [FILL: the actual design: roles at which level
  (org/project)? which permission granularity? how it interacted with their
  existing membership model?]. The discipline of contributing to someone else's
  codebase is that your taste doesn't win — their conventions do.
- **The RBAC design itself.** [FILL: roles defined, enforcement points,
  migration for existing users. Note: the auth track phase 5 (RBAC/ABAC/ReBAC)
  is the vocabulary for the deep-dive probes here — role explosion, why RBAC
  over ABAC for this case, permission checks at the API layer.]
- **Carrying it through review.** [FILL: what maintainer feedback changed the
  design — one concrete example of conceding a point, and one of successfully
  defending a point. These two anecdotes ARE the influence story.]

### Result

- [VERIFY: the honest outcome — merged? partially merged? informed their later
  official RBAC feature? used internally on our deployment?]
- Zamp's compliance posture: [FILL: what it enabled — e.g., customer-data
  traces restricted to need-to-know roles; passed a customer security review?]
- Public, reviewable evidence of my code/design under external maintainer
  review [VERIFY: link].

---

## Metrics to verify

- [ ] `[VERIFY]` **The PR/issue links and merge status.** Everything else waits
      on this.
- [ ] `[FILL]` The precise access-control gap (what could whom see that they
      shouldn't).
- [ ] `[FILL]` The role model designed (roles, granularity, enforcement points).
- [ ] `[FILL]` One design point conceded to maintainers + one defended.
- [ ] `[VERIFY]` Compliance/customer-review consequence at Zamp.
- [ ] `[VERIFY]` Langfuse's own RBAC timeline — if Langfuse shipped official
      RBAC independently, know how my work relates to it; an interviewer who
      checks the repo history must not find a surprise you didn't disclose.

## Follow-up probes (3 levels deep)

**Thread A — the technical design:**
1. "Why RBAC and not ABAC or something finer-grained?"
2. "How did you avoid role explosion as customers wanted custom roles?"
3. "Where were the enforcement points — and how did you make sure a new API
   endpoint couldn't ship without a permission check?"
   *(auth track Day 15/16 material: deny-by-default, middleware enforcement,
   RBAC→ABAC migration path.)*

**Thread B — the influence:**
1. "Why would Langfuse's maintainers accept a design from an outsider?"
2. "What pushback did you get, and what did you change because of it?"
3. "Tell me about a point where you thought the maintainers were wrong. What
   did you do — and were they?"

**Thread C — the judgment:**
1. "Why contribute upstream instead of wrapping Langfuse or forking?"
2. "What was the cost to Zamp of you spending time on an open-source project?"
3. "How did you sell that time to your team — and would they say it was worth it?"
   *(Answer structure: fork = permanent maintenance tax + divergence from
   upstream security fixes; upstream = slower now, free forever. Have the
   actual argument you made, not the retrospective rationalization.)*

## Question categories this story answers

- Influence without authority
- Open-source contribution / working in public
- Security/compliance judgment
- Seeing a problem nobody assigned you ("tell me about a time you went beyond
  your task")
- Working with an external team / people you can't escalate over
- Databricks-specific: open-source culture fit

## 2-minute spoken compression (outline)

1. **Setup (20s)**: integrated Langfuse for LLM observability at Zamp; traces
   contain customer data; everyone could see everything.
2. **The self-defined task (15s)**: the fix belonged upstream, not in a wrapper
   we'd maintain forever.
3. **How you move a project you don't own (40s)**: framed it as their
   enterprise users' need; designed inside their architecture and conventions;
   [one concession + one defended point] through maintainer review.
4. **Result (25s)**: [merge status], Zamp's compliance posture, public code
   under external review.
5. *(Reserve: role-model design detail, RBAC-vs-ABAC reasoning, fork-vs-upstream
   economics.)*
