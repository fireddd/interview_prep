# Story 04 — Reverse-engineering Langfuse multi-tenancy (Invent & Simplify / Frugality / Dive Deep)

> **Hook (one line):** "We self-hosted Langfuse for LLM observability, but with
> every customer's data in one org we had no per-process segregation and no
> per-process cost visibility — and the enterprise plan that gives you that
> costs about $100k a year. So instead of buying it, I reverse-engineered
> Langfuse's own internal APIs and built the multi-tenancy myself."

**Company**: Zamp.ai · **Role**: SWE

---

## Why this story matters

Three signals in one story: **frugality with judgment** (I saved a ~$100k/yr
line item, but not by cutting a corner — by building the capability), **invent
& simplify** (I reverse-engineered undocumented internal APIs and wrapped them
into ~4 clean scripts anyone could run), and **dive deep** (the design details
— the `system_prompt` routing flag, the multi-ton client cache, the default-org
fallback — are where I show I actually own the system, not just the outcome).
This is recent (2025–26), AI-infrastructure work, which is exactly the domain
the senior loops I'm targeting hire around.

This is NOT an open-source contribution story. Nothing here was upstreamed to
Langfuse. It's a self-hosted-platform story: I bent an open-source tool we run
ourselves to do something its free tier doesn't, by driving its own APIs.

---

## STAR draft (first person — full version)

### Situation

At Zamp we build customer automation on top of LLMs — document extraction,
invoice matching, PO processing — and we self-host **Langfuse** for
observability over all of it: it traces prompt inputs, model outputs, latency,
token usage, and cost across the whole LLM pipeline. The problem was how we'd
set it up: **all of our customer data sat in a single Langfuse org**. That gave
us two real gaps. First, no **per-process data segregation** — every process's
traces lived together, which is wrong for a platform where each customer process
should be isolated. Second, and this was the one the business felt, **no
per-process cost visibility** — Langfuse's out-of-the-box analytics only break
cost down per process if the data is actually separated per process. We couldn't
tell any given customer process what it cost to run.

The clean answer to both is multi-tenancy with RBAC — separate orgs and projects
per process, with access control. Langfuse offers exactly that, but only on the
**enterprise plan, which runs about $100k a year**.

### Task

Nobody was going to sign off on $100k for something we self-host. The task I
took on was: **give us the same per-process segregation and cost tracking the
enterprise plan would, without buying the enterprise plan** — using the fact
that we run Langfuse ourselves.

### Action (what I decided vs what I executed)

- **The core decision — reverse-engineer their internal APIs.** Because we
  self-host, the full Langfuse app is running in our environment; the
  org/project/membership machinery exists, it's just not exposed to us as a
  supported product surface. I reverse-engineered the internal APIs behind it:
  **org creation, project creation, add-members, login, and cookie-saving** (the
  auth/session flow you need before any of the admin calls will work).
- **Wrapping it into something operable, not a one-off hack.** I exposed roughly
  **4 scripts** on top of the reverse-engineered APIs: **migrate prompts,
  migrate datasets, create APIs, and add members.** The point was that
  segregating a new process shouldn't be me poking at a browser session — it
  should be a repeatable operation anyone on the team could run.
- **The prompt-routing design (`system_prompt` flag).** Once processes are in
  separate orgs, you have a real design question: some prompts are common across
  every process — chain-of-thought scaffolding, shared instructions — and some
  are process-specific. Duplicating the common ones into every org is a
  maintenance trap. So I introduced a **`system_prompt=True`** flag: when it's
  set, the prompt is fetched from the **shared/common org**; otherwise it's
  fetched from the **process-specific org**. One switch decides which tenant you
  read from.
- **The multi-ton client cache.** Naively, per-process orgs means spinning up a
  Langfuse client object per process/config, which blows up the memory
  footprint. I implemented a **multi-ton** — cache exactly one client per config
  and hand back the cached one — so we get isolation without paying for N
  clients.
- **Fallback to the default org.** Before a client initializes, it checks whether
  credentials actually exist for that org/process; if they don't, it **falls
  back to the default org** rather than failing the run. That keeps the
  migration safe: a process that hasn't been segregated yet still works.

### Result

- I **migrated about 15 customer orgs myself** onto the new segregated model.
- I ran **enablement sessions for the FDEs and ASMs** (the field/customer-facing
  teams) so they could operate it, and wrote the docs.
- Net outcome: **Langfuse + Metabase now give us per-process cost tracking** —
  the exact capability the ~$100k enterprise plan was selling — built on our own
  self-hosted deployment. And we now have **real access control: who can see
  which customer's traces is enforced per org**, instead of everything sitting
  open in one shared org.

---

## Metrics to verify

- [x] The **~$100k/yr** enterprise-plan figure is confirmed safe to state. ✓ RESOLVED.
- [x] Total customer orgs migrated: **~15**. ✓ RESOLVED.
- [x] Access-control outcome confirmed: per-org control over who can see which
      customer's traces. ✓ RESOLVED.
- [x] Reverse-engineered API set + ~4 scripts (org/project/members/login/cookie;
      migrate prompts, migrate datasets, create APIs, add members) confirmed
      correct. ✓ RESOLVED.
- [x] FDEs/ASMs enabled: **15 ASMs + 7 FDEs**. ✓ RESOLVED.
- [x] Before/after time to stand up a segregated org: **N/A — do not claim a speed
      win.** Provisioning time was never the problem; the concern was **unauthorized
      people having access to a customer's org**, and that's what this addressed.
      Frame the value as **access control / least-privilege**, not throughput. ✓ RESOLVED.

## Follow-up probes (3 levels deep)

**Thread A — the technical design:**
1. "Walk me through what 'reverse-engineering their internal APIs' actually
   meant — how did you find the org/project/member endpoints?"
   *Suggested answer:* Since we self-host, the whole app runs in our environment;
   the admin operations exist, they're just driven by Langfuse's own frontend
   rather than exposed as a public API. I traced the calls the app makes — the
   login flow, the session cookie it saves, then the org-create/project-create/
   add-member calls that ride on that authenticated session — and reproduced
   that call sequence from scripts.
2. "The `system_prompt` flag — why route at read time instead of just copying
   common prompts into every org?"
   *Suggested answer:* Copying makes every common prompt N places to update and
   drift; a common prompt is a single source of truth that many tenants read.
   The flag keeps one shared org for common prompts (chain-of-thought, shared
   scaffolding) and reads process-specific prompts from the process org — so
   updating a shared prompt is one write, not N.
3. "Why a multi-ton and not a client per call, or one global client?"
   *Suggested answer:* One global client can't hold per-org credentials, so it
   breaks isolation; a client per call re-auths and balloons memory. A multi-ton
   caches exactly one client per config — isolation per tenant, but bounded
   memory. And I gate init on whether creds exist for that org, falling back to
   the default org so an un-migrated process still runs.

**Thread B — the frugality/judgment call:**
1. "Why not just pay for the enterprise plan — isn't $100k cheap versus your
   time?"
   *Suggested answer:* If we consumed Langfuse as a SaaS, buying it would be the
   right call. But we self-host, which means the multi-tenancy machinery already
   runs in our environment — the enterprise plan is largely selling access to
   capability we already operate. Given that, the build was days-to-weeks of my
   time against a recurring six-figure annual line item, and it left us owning
   the mechanism rather than renting it.
2. "What's the risk you took on by reverse-engineering undocumented internal
   APIs — they can change under you."
   *Suggested answer:* That's the real cost, and I sized it deliberately: I
   isolated all the reverse-engineered surface into ~4 scripts, so if Langfuse
   changes an internal endpoint on an upgrade, the blast radius is one script,
   not the whole platform. It's a maintenance tax I accepted knowingly, versus a
   recurring $100k, and it's contained.
3. "How do you know your home-grown segregation is actually as safe as their
   RBAC?"
   *Suggested answer:* Access is enforced at the **org boundary** — each customer
   process lives in its own Langfuse org with its own credentials, so a process
   can only read its own org's traces. That's the same isolation boundary the
   enterprise RBAC sells; what we're driving is Langfuse's own org/membership
   machinery, not a parallel access layer bolted on top. `[If pressed on the
   fine-grained role matrix — per-user roles within an org — be honest about what
   we implemented vs. what the paid tier adds.]`

**Thread C — the ownership/rollout:**
1. "Who else touched this, and how did the rest of the org adopt it?"
   *Suggested answer:* I built it and migrated the initial orgs myself, then ran
   enablement sessions for the FDEs and ASMs (**15 ASMs + 7 FDEs**) and wrote docs so segregating a new
   process is a script anyone can run, not a thing only I can do.
2. "How did you migrate live data without breaking running processes?"
   *Suggested answer:* Two things kept it safe. **Org onboarding was incremental,
   not big-bang** — the default-org fallback means a process with no segregated
   creds yet keeps running against the default org, so nothing broke by simply
   existing. And for the **prompt/dataset migration specifically, it was a
   controlled one-time cutover, not a live migration** — since **we authored the
   prompts/datasets ourselves**, I owned the timing: do the one-time move into the
   segregated org, then callers pass the params that identify their org and their
   prompts. So I'm not claiming zero-downtime live data migration — I'm claiming I
   controlled the cutover because I owned the data being moved. *(Be precise here:
   the safety came from ownership + the default-org fallback, not from migrating
   under live traffic.)*
3. "What did this actually unlock for the business?"
   *Suggested answer:* Per-process cost tracking through Langfuse + Metabase —
   we can now attribute LLM cost to a specific customer process, which we
   couldn't do when everything shared one org, and which was the whole reason the
   enterprise plan was on the table.

## Question categories this story answers

- Frugality / doing more with less without cutting corners
- Invent & Simplify (built the capability from undocumented APIs; wrapped into
  clean, repeatable scripts)
- Dive Deep (routing flag, multi-ton, fallback — real system internals)
- "Tell me about a build-vs-buy decision"
- "A time you solved a problem in an unconventional way"
- Recent (2025–26) LLM-infrastructure ownership

## 2-minute spoken compression (outline)

1. **Setup (20s)**: self-hosted Langfuse for LLM observability; all customer
   data in one org → no per-process segregation, no per-process cost visibility.
2. **The frugality fork (15s)**: the fix is multi-tenancy/RBAC, but that's the
   ~$100k enterprise plan — and we self-host, so the machinery is already
   running in our environment.
3. **What I did (45s)**: reverse-engineered their internal APIs — login/cookie
   auth, org/project/member creation — and wrapped them into ~4 repeatable
   scripts; added a `system_prompt` flag to route common vs process-specific
   prompts; a multi-ton to cache one client per config; default-org fallback so
   un-migrated processes stay safe.
4. **Result (25s)**: migrated the orgs, enabled FDEs/ASMs, wrote docs; Langfuse
   + Metabase now give per-process cost tracking — the enterprise capability,
   self-built.
5. *(Reserve: the reverse-engineering method, multi-ton memory reasoning,
   safe-migration via fallback.)*
