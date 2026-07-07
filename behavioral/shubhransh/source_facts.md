# Source Facts — Shubhransh (extracted from `Amazon LP.pdf`, verified by owner)

> **What this is.** The single source of truth for writing the story-bank files. Every fact here
> came from Shubhransh's own written LP answers + task list + Slack proof artifacts. Story writers
> MUST use these facts and must NOT invent beyond them. Where a fact is still missing, it's marked
> `[STILL NEEDED]` — leave those as `[FILL]` in the story, don't fabricate.
>
> **Register:** first person, spoken, senior altitude (decisions > chronology). All numbers below
> are the owner's own figures.

## Owner answers — RESOLVED 2026-07-06 (authoritative; overrides the [STILL NEEDED] below)
1. **Why Zamp ended (Story 11):** a **layoff** — the company was struggling financially; the **EM had
   left, the GTM lead had left**, people were looking out for themselves, so he did the same. Frame it
   neutrally and briefly (no bitterness): "Zamp hit financial trouble in early 2026 — leadership
   including my EM and the GTM lead had already left — and my role was cut in the March layoffs."
2. **Story 07 decision:** SWAP to the PhonePe **template-management / dynamic-pricing-v2** story
   (owner did not object to the recommendation). Drop the Morgan Stanley slot (archive; MS still lives
   in the tell-me-about-yourself lineage). Template-management facts still need scope numbers/outcome.
3. **Story 09 / Macha cost:** owner did NOT give the Macha blast radius — keep Macha as an honest
   "shipped-a-bug, caught-fast, fixed-forward" story with a **limited/soft** blast radius (don't
   invent a number). The **IRCTC ₹15 cr** item is a *Deliver Results / Dive Deep* story, NOT his
   failure (SCP's migration caused it; he found + fixed it): IRCTC refunds flow via the **SCP
   dashboard**; IRCTC is a **govt entity bringing huge business**; ~**₹15 cr mismatch**, remediated
   **month-by-month reconciliation** over multiple months as data allowed.
4. **Manager disagreement (Story 08 — the distinct manager incident):** while releasing the SDK, his
   **manager wanted it shipped ASAP via the existing internal cloud repo** and **was not keen on
   open-sourcing** it. Shubhransh **pushed to open-source it and did the legwork himself** — got
   **AppSec approval**, worked with **architecture to create the public GitHub repo**, secured all
   necessary approvals, and **published phonepe-pg-sdk-java to GitHub**. Rationale he argued: wider
   **developer-community awareness** and a channel to **promote PhonePe PG to developers**. (Have
   Backbone / Ownership / Think Big — disagreed with the manager's fast-internal preference, committed
   to the harder open path, and delivered it.)
5. **Figures — safe to state:** Langfuse enterprise plan **~$100k** ✅. SDK: owner is comfortable
   citing a **dollar TPV of ~$1M–$10M**; the documented figure is **₹50 crore TPV (~$6M)** — RECOMMEND
   stating "over ₹50 crore in TPV" (or "~$6M+"), which is defensible; avoid "$10M" unless a current
   number backs it.
6. **⛔ DO NOT USE THE MATCHING ENGINE ANYWHERE.** The C++ matching engine is private learning, not an
   interview artifact — remove it from every story and probe. **Reframe Story 11 (career gap)** around
   the **deliberate, structured systems/CS deep-skilling** alone (OS, networks, concurrency, C++, DBMS,
   system design, quant — fundamentals he'd used but never built from the ground up). The "why now" =
   intentional, rigorous ramp with skills freshly at peak; do NOT claim a flashy public artifact.
7. **Story 10 — SDK languages/mentees:** HE wrote the **Java** SDK himself; he **mentored juniors and
   interns** who wrote the **Python, .NET, JS** (and other) SDKs, gating at the design level so all
   stayed behaviorally consistent with Java.
8. **Story 07 — dynamic-pricing-v2 outcome:** template management let **partners onboard customers on
   custom MDR rates for merchants** (PhonePe allows any rate as long as PhonePe still makes money).
   Previously this was **manual**; as the business scaled they wanted to **automate as much as
   possible**, which is exactly what template management enabled — self-serve, automated custom-rate
   onboarding at scale.
9. **Story 01 (SDK) additions:**
   - **He drove the SDK's open-source release himself:** got **AppSec approval**, worked with
     **architects for the necessary approvals**, and **published it to GitHub**. (Same fact underlies
     the Story 08 manager-disagreement; in Story 01 it's an Ownership / Think Big impact beat, not the
     conflict — keep the disagreement framing in 08.)
   - **Mentorship:** mentored **3–4 engineers** on the SDK (resolves the Story 10 "# mentored" gap:
     3–4 juniors/interns who built the Python/.NET/JS SDKs).
   - (SDK reach numbers: none specific — see #10.)
10. **Story 07 (template management) scope — CORRECTED:** the ~**15 partners** and **100+ merchants
    referred by those partners** belong to the **template-management / dynamic-pricing-v2 story (07)**,
    NOT the SDK story. So Story 07 scope = ~15 partners onboarded on custom-MDR templates, referring
    100+ merchants. (The "200+ partners" in Story 08 is a separate accounting/Flox-context figure.)

## Corrections to the merged drafts (apply these)
- **Story 01:** NOT "~$1M revenue." The SDK generated **₹50 crore (500M INR) in TPV** for PhonePe.
  Use TPV, not "revenue." (~$6M TPV equivalent — but state it as "50 crore TPV," their metric.)
- **Story 04 (Langfuse):** NOT an upstream open-source RBAC PR. Reality: **reverse-engineered
  Langfuse's internal APIs to build self-hosted per-process data segregation / multi-tenancy**,
  avoiding the **~$100k/yr enterprise plan**. Reframe LP mapping: Invent & Simplify + Frugality +
  Dive Deep (drop the "OSS contribution / Databricks OSS-DNA" angle — it's not accurate).

---

## Company / timeline anchors
- **PhonePe** (joined 2022), Online Merchants POD → later Hermes / accounting / partner service.
- **Zamp** — customer-automation platform using LLMs (doc extraction, invoice matching, PO
  processing). Ended **March 2026**.
- **Morgan Stanley FID** (pre-PhonePe) — valuation systems (resume; little detail in the PDF).
- Systems: **Hermes** (PhonePe's accounting/settlement service, owned by his team), **Epoch**
  (PhonePe's job scheduler / "cron for Drove container orchestrator"), **Olympus/Apache Mesos**
  (old orchestration), **SCP** (portal that originates IRCTC refunds), **Flox** (central system
  orchestrating accounting events), **FRA** (fraud/risk service that whitelists prodtest MIDs),
  **router registry / ranger-sharded** (service-discovery/routing at API gateway), **NBX/MHX/MH1**
  (data centers), **ZK** (ZooKeeper — stores Epoch topologies/job configs per DC).

---

## Task list (owner's own résumé bullets — use for scope/attribution)
1. MHX migration for merchant health, OMX, adapter.
2. Owner of Epoch for OM; infra setup for Epoch; staging env for testing.
3. Migrated all scripts to Epoch + wrote docs (**used org-wide** for setup + debugging Epoch);
   active in Epoch migration during **India–Pakistan NBX cutover**.
4. Proposed **epoch-cli** to the chief architect + implemented it; identified the SRE logs-not-
   backed-up bug.
5. Active contributor for the **PA-PG DR** for Hermes.
6. **Lead the DR for OMX.**
7. **Lead the migration of 4 services to NBX in 2 days** (India–Pakistan conflict).
8. **Owner of the SDK offerings**; designed + implemented the **Java SDK**; mentored other devs on
   the other-language SDKs. **SDK generated ₹50 crore TPV** for PhonePe.
9. Integrated features: spyglass integration, dynamic refresh for adapter, killswitch based on
   mid / mid+path, for various services.
10. Designed + implemented **accounting integration at Partner service**.
11. Dev POC for **MEC closure** tasks at Hermes.
12. Designed + implemented **template management at Partner** — heart of **dynamic pricing v2**.
13. **MemQ migration at OMX.**
14. Identified + fixed the **₹15 crore IRCTC refund** issue (SCP migration).
15. **Universal API for publishing accounting events** at Hermes.

## Strengths (owner's manager framing) / Weaknesses
- Strengths: Econ+CS degree → business understanding; technically sound + reliable; team player,
  always available; curious; digs deep; drives multiple things in parallel; good stakeholder mgmt;
  contributes to hiring.
- Weaknesses (real growth edges — use for the weakness/feedback probes): **should share knowledge
  with the wider team via more KT sessions; can contribute more processes across the team; can
  mentor juniors more and show more leadership.** (Consistent-across-loop weakness = *visibility /
  broadcasting my work*, which he's actively fixing — see feedback story below.)

---

# STORY 01 — B2B Payment-Gateway Java SDK (Ownership, Deliver Results, Customer Obsession)
- Owner of PhonePe's PG **SDK offerings**; personally designed + built the **Java SDK**; mentored
  devs building the other-language SDKs.
- **Impact: ₹50 crore TPV** flowed through the SDK.
- **The judgment call (Have Backbone / long-term-over-short-term):** during SDK dev the team decided
  to ship against **PG v1** (Olympus adoption + merchant secret-sharing were uncertain; majority of
  merchants were on v1). Business pushed to release the SDK ASAP. But at release time **PG v2 APIs
  were landing** and the existing SDK didn't account for the v2 contract changes. He **took a stand
  to clean up the SDK structure first** so merchant integrations wouldn't break when PG v2's
  contracts changed — **got architect alignment and still delivered within a week** so business
  wasn't impacted.
- **Customer-obsession beat (FRA block):** at launch, first merchants' transactions were **FRA-
  blocked** because the `x-merchantid` header was missing (FRA whitelists prodtest MIDs and blocks
  cross-merchant calls). Support surfaced it; he **identified + rolled a fix within a couple of
  days**. Post-incident, incorporated **NPCI-requested guidelines**. Retro: should have run a
  **CUG (closed user group)** with a few merchants + **dev-assisted live onboarding of the first
  merchant** to catch it pre-GA. (Also a **Salt Key mapping issue** on the API gateway when a
  merchant's production API keys were rotated.)
- **Test-key automation (Customer Obsession / Invent & Simplify):** merchants couldn't self-generate
  sandbox/test keys — each had to ask the integration team (manual, lots of tickets). He proposed a
  **prod-dashboard toggle to enable prod→UAT**, secured by **public/private key + DPoP**
  (Demonstration of Proof-of-Possession, RFC 9449 — short-TTL token binding method+URL+timestamp,
  verified at the gateway before auth); **merchant id embedded in the token** to mint test creds.
  Pulled in design, product, integrations, infra, appsec, UI. **Integration time down, integration
  issues down ~50%.**

# STORY 02 — OMX Disaster-Recovery drill (Operational leadership, Deliver Results, Learn & Be Curious)
- DR is a **first-class program at PhonePe** (RBI/BCP context). He was **active contributor on the
  PA-PG DR for Hermes** and **led the DR for OMX**; the big push was **Q1 2025**.
- **Learn & Be Curious beat:** to lead it he had to learn infra deeply — **cross-DC replication,
  API-gateway routing, service discovery within/across DC, the DR-drill steps + end goal + failure
  modes**. He read the DR documentation and **attended other teams' KT sessions**.
- **The key judgment call (Dive Deep / Have Backbone) — ranger-sharded vs router-registry:** the
  plan was to keep the API gateway on **ranger-sharded** and let the deployed **sidecar redirect
  traffic via router registry** — which would *pass* the drill. He **called it out**: a real
  disaster takes the **entire DC** down, so that path wasn't correct. Moving from ranger-sharded to
  **router registry** would cost timeline but was the right call — he **made the consequence call**,
  and since this was **missing from the DR doc/SOP, he got it added** and assigned the follow-up to a
  dev with bandwidth (after aligning with his manager on its importance).
- **The miss (Deliver Results / commitment not met):** OMX DR was **slated for December** but
  **slipped (postponed twice, ~2 weeks each)** because upstream/downstream services had to first
  **call OMX via router registry**, and a couple weren't migrated in time (OMX was the first to
  require it). He'd started asking teams to migrate from **November**, but still **missed the
  December business commitment**. Lesson: **proactively follow up with dependency teams** — don't
  assume they'll self-serve.
- **India–Pakistan NBX cutover (pressure / Bias for Action):** during the conflict he **led the
  migration of 4 services to NBX in 2 days**, and was **active in the Epoch migration during the
  cutover** (helping the org as needed — Slack thread with Santanu Sinha, Ravi Desai).
- `[STILL NEEDED]` exact RTO before→after number; headcount on the drill call.

# STORY 03 — Epoch migration + epoch-cli (Ownership, Invent & Simplify, Insist on Highest Standards)
- **Owner of Epoch for OM.** Built the infra components, onboarded on the **Olympus** system, set up
  a **staging env** to test scripts before prod + the **prod Epoch instance**. **Migrated all
  scripts to Epoch from Apache Mesos.**
- **Invent & Simplify / raise-the-bar:** the scripts were written by PSE folks who "aren't that
  technically skilled," so he **rewrote the entire scripting framework (Hermes scripts)** with
  **dynamic refresh, parameterized arguments**, and wrote **documentation + a user guide** for
  cluster health + repo hygiene. **His docs are used org-wide** for onboarding + debugging Epoch and
  **referenced by other teams** setting up their own Epoch instances. **Operational overhead of the
  scripts dropped ~80%** (people could test end-to-end). Job failures now **auto-raise a support
  ticket**.
- **Dive Deep beat:** while migrating he **found a bug causing logs not to be backed up** →
  coordinated with **architects + SRE** to pinpoint + fix.
- **Insist on Highest Standards (the quality-gate fight):** initially **anyone could merge** scripts
  → no quality control. He made the **develop branch on the Hermes scripts protected**, granting
  **merge access only to a few owners** responsible for code quality. **Backlash** ("this slows us
  down") → he **ran multiple sessions** explaining the need; team agreed; quality now meets PhonePe
  standards.
- **epoch-cli (Invent & Simplify, Ownership beyond lane):** there was **no programmatic way** to
  interact with Epoch — a **BCP/DR risk** (manual cutover = human error, high cutover time). He
  **proposed writing a tool to the chief architect**, wrote a **one-page problem statement + sample
  approaches**, ran a **design review** on pros/cons, then built **epoch-cli**. Chose to
  **open-source it on PhonePe's GitHub** (PhonePe's OSS culture). **He is the author of epoch-cli**,
  public at **github.com/PhonePe/epoch-cli** ("Command line client for the Epoch, the cron for Drove
  Container orchestrator"). **Highly appreciated by the chief architect.**
- **Org-level adoption (proof, Slack):** Tushar Naik announced epoch-cli to `#dev`
  (bulk topology ops example, 12 reactions); Shubhransh broadcast to the wider org that
  primary→secondary DC migration needs topology migration via epoch-cli (topologies live in
  **ZK**, different per DC); teams now use it. A dev asked whether epoch-cli could support
  **primary→secondary DC backup of recons** → he had them write a 1-page req doc, discussed
  feasibility, and **now there's a way to back up recons**.
- `[STILL NEEDED]` exact job/script count + team count; migration duration; incident count during
  migration (he implies clean — confirm).

# STORY 04 — Langfuse self-hosted data segregation (Invent & Simplify, Frugality, Dive Deep)  ⚠️ REFRAMED
- Zamp self-hosts **Langfuse** (open-source LLM observability/eval platform: traces prompt inputs,
  model outputs, latency, token usage, cost across the LLM pipeline).
- **Problem:** all customer data sat in **one org** → no **per-process data segregation**, no
  **per-process cost visibility**. Langfuse's out-of-box analytics only work if data is separated
  per process. The **enterprise plan gives RBAC/multi-tenancy but costs ~$100k**.
- **Frugality + Invent:** since self-hosted, he **reverse-engineered the Langfuse internal APIs** to
  build the segregation himself. **Exposed ~4 scripts** (migrate prompts, migrate datasets, create
  APIs, add members) after reverse-engineering **org creation, project creation, add-members, login,
  cookie-saving**.
- **Design (Dive Deep):** common prompts (e.g., chain-of-thought) live in a shared org, org-specific
  prompts in the process org → introduced a **`system_prompt=True`** flag that fetches from the
  common org else the process-specific org. To avoid creating too many Langfuse client objects, he
  **implemented a multi-ton** (cached one client per config to cut the memory footprint); before
  init, checks whether creds exist for the org/process, else falls back to the default org.
- **Outcome:** migrated several orgs himself; ran enablement sessions for **FDEs + ASMs**; wrote
  docs. **Langfuse + Metabase now give per-process cost tracking.**

# STORY 05 — Actions Hub extraction (Architecture leadership, Invent & Simplify, Dive Deep)
> **RETIRED as a story (owner: "not much here").** Facts kept below as raw record; no
> `story_bank/05_*.md` exists. Reuse this material inside another story if it becomes useful.
- **Actions Hub** = Zamp's central **tool registry** for making any method/API call. He **extracted
  it into the Zamp public workflow SDK** (the shared repo of common service code — S3 encoding,
  interceptors, universal primitives) and **introduced inline mode + Temporal mode**.
- **The architecture call:** the vision was an **integration hub** holding all integrations +
  primitives; it **couldn't depend on Pantheon** (Pantheon itself would need the integration hub) →
  he **moved Actions Hub out**, **resolved the cyclic dependencies**, moved everything to the common
  repo, then **moved the repo public → private**.
- Framing note: pitch it as workflow orchestration (comparable to **n8n**, "a more powerful n8n" —
  retryability, independent worker scaling).
- `[STILL NEEDED]` scale (# actions/agents/consuming teams); before/after time-to-add-an-action.

# STORY 06 — NL browser agent (0→1 under ambiguity, Are Right A Lot, Frugality)
- **Goal:** a **natural-language, Langfuse-controlled browser agent** that performs actions from an
  **SOP** (for workflows that live behind web UIs with no API).
- **Infra:** stood up **Selenium grid**; mints a **CDP url / session id** before a session and
  releases it after; a **video recorder per session** records every action (so the customer can see
  what the agent did); video uploaded to **S3** post-session; agent activity **stitched into
  Langfuse** for cost visibility.
- **Live impact:** **live with a chargeback process generating ~$8k/month** for Zamp. Optimized cost
  by **extracting selectors from the LLM run then replaying via a Playwright script** (so it doesn't
  pay the LLM every run) + **prompt caching**.
- **Model eval (Are Right A Lot / data-driven):** **computer-use models did much worse** than
  traditional; **Gemini-3-pro was best on cost+latency**; **Claude Opus 4.6 matched it on quality
  but at ~4× the cost**. Approaches tried: **browser-use** (chain-of-thought, worked but slow);
  **Browserbase Stagehand** (extract/act/observe/agent, faster, but no recording + missed the
  timeline so dropped); **Google Computer Use** (failed basic tasks); **Vercel agent browser**
  (Rust, faster, hooked to Modal). Chat interface via plugin (Modal-hosted) with **HITL** support;
  agent raises a **`more_input_required`** flag when it needs a username/password/etc.
- **Frugality:** migrating **Selenium grid → Modal** (cheaper to run + manage downloads); **Modal
  gave Zamp $250k in startup credits**.
- **Failure sub-incident (Macha — good Story 09 candidate):** passed `run_id` into `session_name` in
  the Selenium grid request; the recording saved as `session_name_session_id`, so **videos backed up
  to the wrong S3 path → the dashboard broke**. Detected fast, **moved the code**, deployed a fix so
  new txns point to the right path; for old txns **copied the files under the new names**.

# STORY 07 — Morgan Stanley valuation-adjustment automation  ⚠️ THIN in the PDF
- Resume: automated valuation adjustments across desks (FID). The PDF has **little MS-specific
  detail** — most "template management / dynamic pricing v2" content is actually **PhonePe Partner
  service** (task 12), not MS.
- `[STILL NEEDED]` the actual MS story facts: which valuation adjustments, the before-state, the
  stack, the cycle-time saved. **Consider replacing this slot** with the PhonePe **Partner-service
  template-management / dynamic-pricing-v2** story (task 12) or the **accounting integration**
  (task 10), both of which the PDF supports well — DECISION FOR OWNER.

# STORY 08 — Conflict: accounting DB-schema / Flox disagreement (Earn Trust, Have Backbone, Deliver)
- **The disagreement:** designing the **DB schema for accounting events** at Partner, **his schema
  differed from a teammate's** — the teammate wanted to design **around Flox** (the central
  accounting-event orchestrator); Shubhransh's schema **did not incorporate Flox**.
- **How he ran it (influence + earn trust):** convened meetings with **Flox owners + tech lead +
  manager** to align. It became clear integrating Flox now would **take too long** — Flox would need
  to understand the **partner construct + Athena + EDC**, and there was **no bandwidth** in the
  quarter. **Decision: ship without Flox in the accounting schema now, revisit later** once those
  categories integrate with Flox — to **hit the committed business timeline and start payouts to
  partner-referred merchants** (**200+ partners** now transacting).
- **Have Backbone / disagree-and-commit + retro:** Flox was nascent (only one service was a client).
  Looking back, he'd have **included the Flox folks in the solutioning/discussion phase itself** for
  more confidence. (Also note: the **accounting timeline slipped** partly because the **tech lead
  disagreed** — Flox was also coming in as a separate task and the TL was adamant about incorporating
  it while the TL's manager + business pushed to ship ASAP; he resolved it by **getting all
  stakeholders in a room to align on steps + expectations**.)
- `[STILL NEEDED — optional]` a distinct **manager** disagreement (the PDF flags "Conflict with your
  manager?" as unanswered). The TL disagreement above is the closest; a peer/manager split may need
  one more incident.

# STORY 09 — Failure / mistake (pick ONE primary; the others are backups)
Three real candidates from the PDF — writer should draft the **Macha S3 bug** as primary (clean
own-it / detect / rollback arc) and keep the others as backups:
- **(A) Macha browser-agent S3 path bug (Zamp)** — his own coding mistake (`run_id` in
  `session_name`) broke the dashboard; fast detection + fix + backfill. Cleanest "I shipped a bug"
  story. **Primary.**
- **(B) Accounting timeline miss (Flox)** — a missed commitment; lesson = involve dependency owners
  (Flox) in solutioning up front. Good "missed deadline / would-do-differently."
- **(C) IRCTC ₹15 cr refund discrepancy** — this is more a **Dive Deep / Deliver Results** win than a
  personal failure (he *found + fixed* it), so use it for those categories, not as "my failure."
- **Weakness/feedback answer (consistent across loop):** feedback he received = **"your work needs
  more visibility."** Fix: crisper standup updates, proactive 1:1s with TL/manager, **extensive
  documentation + open-sourcing (epoch) + KT sessions** — his Epoch doc is now used org-wide.
  Earlier growth edge: was **shy/introverted**, didn't engage the whole team; now runs regular 1:1s.
- `[STILL NEEDED]` for (A): the cost/impact magnitude (how long the dashboard was broken, how many
  customers/txns affected).

# STORY 10 — Mentorship: SDK family + DR anchor (Hire & Develop, Earn Trust)
- **SDK mentorship:** as **owner of the SDK offerings**, he **mentored the devs building the other-
  language SDKs**, gating at the **design level** (auth model, error taxonomy, retry/timeout
  semantics, versioning + release policy) so all SDKs stayed **behaviorally consistent** with the
  Java one.
- **DR-drill mentorship (Ownership — got involved in a transitioned project):** he'd already done the
  **online-merchants DR** and was watching the **OMX DR**, newly owned by a **dev who'd just joined
  the engineering track**. That dev struggled to coordinate SREs + chase multiple teams; the drill
  **slipped twice by 2 weeks** against a committed Dec date. Shubhransh **stepped back in as
  mentor/anchor**, **built a checklist with estimated timelines**, actively unblocked the dev, and
  **the DR got done** with him anchoring.
- `[STILL NEEDED]` which languages the other SDKs were in; # engineers mentored; any growth evidence
  (did a mentee take ownership later?).

# STORY 11 — Career gap (since Zamp, March 2026)
- **Zamp ended March 2026.** `[STILL NEEDED]` the **one true sentence** on *why* it ended
  (layoff / chose to leave / role wound down) — PDF doesn't say.
- Gap spent on **deliberate systems/CS deep-skilling** (this repo's tracks — OS, networks, concurrency,
  C++, DBMS, system design, quant). ⛔ **No matching engine** in the story (see Owner answer #6). The
  "why now" leans on the *intentionality and rigor* of the ramp, not a public artifact. Layoff was
  involuntary (answer #1); the year was deliberate.

---

## Extra reusable material (map into stories / probes as needed)
- **Deliver Results — IRCTC ₹15cr:** IRCTC refunds originate from **SCP**; SCP migrated **MH1→MHX**,
  raising latency to Hermes; SCP retries on failure, so concurrent duplicate refund requests arrived;
  under latency, if a second request came while processing, Hermes **marked it failed** (payments
  didn't ack) → **~₹15 cr discrepancy**. He **collected the data, presented to TL + manager**, then
  split the fix: **(1) idempotency for 10 min on the refund API** (shipped as a **hotfix**),
  **(2) month-by-month reconciliation** of affected txns, **finance-verified**. IRCTC drives ~**10%
  of traffic** and is govt-owned → business-critical. Delivered the framework in **1 week** (scoped
  down from a ~1-month full fix) so settlements to merchants weren't blocked.
- **Deliver Results — Universal accounting-events API (Hermes):** Hermes had **separate APIs** for
  reversal / subscription / PG events, each with its own nuances + ids; support kept filing tickets
  for missed events. He built a **one-stop Universal API** with **standard contracts** — given a
  request it constructs + publishes the event. Mid-build he found **expressbuy + subscription flows
  have multiple settlements per single txn**, unsupported by the current system, so he **exposed that
  at the DAO layer**; looped in **product owners of PG/container/subscription** on correctness +
  shared a **detailed test plan with QA**. Retro: involve each product owner in **solutioning** up
  front (timelines slipped a sprint due to the unknown). This was early in his PhonePe tenure — now
  he **shares solutioning with leads as a norm**.
- **Are Right A Lot / Frugality — test-mode security evolution:** started with **CSRF token chaining**
  (each call returns a new token; can't reuse; UI must maintain a queue → latency; a separate UAT env
  = 2 queues → more UI complexity). Switched to **DPoP (RFC 9449, env-agnostic)** — signature +
  timestamp validity + bound URL; a copied token is only usable ~30s. DPoP verified at the **gateway
  before auth**. Simulator can't reach prod → prod goes to UAT; appsec wanted DPoP (already in the
  ecosystem). Dynamic switching on the web side (contracts identical prod vs UAT except auth + base
  url); uses **Primer** (TTL, UAT-only) to mint the JWT — UI passes Primer, verified at UAT.
- **Learn & Be Curious — microservice ramp:** joined PhonePe 2022 with an understanding gap on the
  microservice architecture/configs; **spoke to senior devs + architects** on the reasoning behind
  configs, read docs + blogs on best practices; now sees the **bigger picture** in decisions +
  contributes more to design reviews.
- **PhonePe evaluation pivots (their competency axes — useful for "level/scope" framing):** Coding;
  Design; Understanding of Systems; NFRs; Eng Domain Depth (Tech); Eng Domain Depth (Business);
  Delivery/Planning/Prioritization; Communication (Stakeholder Mgmt); Operational Excellence;
  Influence/Building Consensus; Hiring & Building Capability; Dealing with Change; Problem Solving;
  Strategy & Direction.
- **Team/individual performance metrics he tracks** (for a "how do you measure a team" / mgmt probe):
  planned-vs-unplanned, velocity, lead time, cycle time, deploy frequency, uptime (99.9), change
  failure rate, MTTR, code churn, PR size, review time; individual: PRs merged, review activity, bug
  rate, task-vs-estimate, on-call, code quality, business impact, initiative, mentorship, comms.

## Owner decisions — RESOLVED (see "Owner answers" at top). Remaining genuine gaps:
- Story 07 (now template-management): scope numbers (how many desks/products used the templates),
  the dynamic-pricing-v2 business outcome, snapshot-versioning + event/alert specifics.
- Story 11: none — matching engine removed; gap reframed around the deep-skilling itself.
- Story 09: exact Macha blast radius left intentionally soft (owner didn't specify) — fine.
- Story 10: other-SDK languages, # engineers mentored, one concrete "let go" example.
