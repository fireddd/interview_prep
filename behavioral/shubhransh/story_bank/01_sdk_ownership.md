# Story 01 — The B2B Payment-Gateway SDK (Ownership → ~$12M TPV)

> **Hook (one line):** "I owned PhonePe's B2B payment-gateway SDK offerings —
> designed and built the Java SDK end to end and mentored the engineers on the
> other-language ones — and roughly $12M (₹100 crore) of TPV flowed through it. The two
> moments I'm proudest of are taking a stand to restructure the SDK against the
> incoming v2 contract before release, and then closing the loop with merchants
> when our first launch tripped a fraud block."

**Company**: PhonePe, online-merchants POD · **Role**: SWE, owner of the PG SDK offerings
**Public artifact**: [github.com/PhonePe/phonepe-pg-sdk-java](https://github.com/PhonePe/phonepe-pg-sdk-java)

---

## Why this is the anchor story

Largest verifiable blast radius — external merchants, public code, and ~$12M
(₹100 crore) in TPV riding on it — and it demonstrates four principles at once: end-to-end
**Ownership**, **Deliver Results** under a business deadline, **Customer
Obsession** in how I handled the launch incident and the test-key friction, and
**Have Backbone** in the v1-vs-v2 restructure call. When an interviewer says
"tell me about something you owned" or "your highest-impact project," this is the
default.

---

## STAR draft (first person — full version, ~4–5 min of material)

### Situation

PhonePe's B2B payment-gateway business onboards external merchants who integrate
our payment APIs into their own systems. Before the SDK, every merchant
integrated against raw REST APIs — reading our docs, hand-rolling request
signing, auth, retries, error handling. That meant long integration times,
integration bugs that surfaced as merchant-facing payment failures, and my team
burning support cycles walking merchants through the same mistakes. Integration
friction was a direct drag on merchant activation, which is TPV.

### Task

I was the **owner of the SDK offerings** for the B2B PG. Concretely: personally
design and ship the **Java SDK** so the golden-path integration was nearly
foolproof, make it a real product a merchant's engineering team could bet on, and
then bring the other-language SDKs up to the same bar by **mentoring** the
engineers building them rather than writing all of them myself.

### Action (what I decided vs what I executed)

**The judgment call I'm proudest of — restructuring against v2 before release
(Have Backbone, long-term over short-term):**

- We'd made a deliberate call to build the SDK against **PG v1**. At the time,
  Olympus adoption and merchant secret-sharing were still uncertain, and the
  majority of merchants were on v1 — so v1 was the right target. Business was
  pushing to release the SDK as fast as possible.
- But right at release time, the **PG v2 APIs were landing**, and the SDK as
  structured didn't account for the v2 contract changes. My read: if I shipped as-is,
  merchant integrations would break the moment v2's contracts changed underneath
  them — and a broken integration on a public SDK is a one-way door with an
  external blast radius.
- **My call was to take a stand and clean up the SDK structure first** so
  integrations would survive the v2 contract change, even though business wanted
  it out immediately. I didn't just dig in — I **got the architect aligned** on
  why the restructure was non-negotiable, and I scoped it so I **still delivered
  within a week**. So the business wasn't actually impacted; I bought durability
  without paying a timeline I couldn't afford.

**Owning the launch incident (Customer Obsession, Deliver Results):**

- At launch, the **first merchants' transactions got FRA-blocked** — FRA is our
  fraud/risk service, which whitelists prodtest MIDs and blocks cross-merchant
  calls. The trigger was a **missing `x-merchantid` header**. Support surfaced
  it; I **identified and rolled a fix within a couple of days**.
- Post-incident I **incorporated the NPCI-requested guidelines** into the SDK.
  There was also a **Salt Key mapping issue** on the API gateway when a
  merchant's production API keys were rotated, which I tracked down as part of the
  same cleanup.
- **My retro, and I'd own this in the room:** I should have run a **CUG (closed
  user group)** with a few merchants and done a **dev-assisted live onboarding of
  the very first merchant** before GA. That would have caught the FRA header
  problem in a controlled setting instead of in front of a real merchant. That's
  now how I'd launch anything customer-facing.

**Killing the test-key friction (Customer Obsession, Invent & Simplify):**

- Merchants couldn't self-generate sandbox/test keys — each one had to ask the
  integration team, which was manual and generated a stream of tickets. **My
  call** was to give merchants a **self-serve toggle on the prod dashboard to
  enable prod→UAT**, so they could mint their own test credentials.
- I secured it with a **public/private key + DPoP** scheme (Demonstration of
  Proof-of-Possession, RFC 9449 — a short-TTL token that binds the HTTP method,
  URL, and timestamp, verified at the gateway before auth), with the **merchant
  id embedded in the token** so it could only mint that merchant's test creds. I
  pulled in **design, product, integrations, infra, appsec, and UI** to land it.
- Result: **integration time dropped from weeks to about a single day, and
  integration issues fell by roughly 50%.**

**How I multiplied it (Ownership beyond my own code):** as owner of the offerings
I **mentored 3–4 engineers building the other-language SDKs** (juniors and interns
on Python, .NET, and JS), gating at the design level so every SDK stayed
behaviorally consistent with the Java one rather than becoming four dialects.
That's covered in depth in [story 10](10_mentorship_sdks.md).

**Taking it open-source (Ownership, Think Big):**

- Once the Java SDK was solid, I didn't want it living only inside our internal
  cloud repo where it just served the merchants already in the funnel. My read was
  that a public SDK is a channel in its own right — **wider developer-community
  reach and a way to promote PhonePe PG to developers** who'd never talked to our
  sales team.
- So I **drove the open-source release myself**: I got **AppSec approval**, worked
  with the **architects to secure the necessary approvals** and stand up the public
  repo, and **published it to GitHub** at
  [github.com/PhonePe/phonepe-pg-sdk-java](https://github.com/PhonePe/phonepe-pg-sdk-java).
- *(There was a real disagreement behind this call — my manager wanted it shipped
  fast via the internal repo and wasn't keen on open-sourcing. I tell that conflict
  in [story 08](08_conflict_disagreement.md); here it's simply an outcome I owned.)*

### Result

- **~$12M (₹100 crore) in TPV** flowed through the SDK.
- I **drove the SDK open-source** — got AppSec approval, worked the approvals with
  the architects, and **published it to GitHub**
  ([github.com/PhonePe/phonepe-pg-sdk-java](https://github.com/PhonePe/phonepe-pg-sdk-java)),
  turning the SDK into a developer-community channel to promote PhonePe PG rather
  than a repo only the existing funnel could reach.
- The **v2 restructure shipped within a week** with architect alignment, so
  merchant integrations were durable against the v2 contract change *and* the
  business timeline held.
- The launch FRA incident was **fixed within a couple of days**, NPCI guidelines
  were folded in, and I turned the miss into a launch playbook (CUG + dev-assisted
  first onboarding).
- The self-serve test-key flow took **integration issues down ~50%** and cut
  integration time **from weeks to about a single day**.
- The Java SDK is public on PhonePe's GitHub — I can point interviewers at code
  I shipped, which almost no payments-infra story can do.

---

## Metrics to verify (do this EARLY — trails go cold)

- [x] TPV figure: **~$12M (₹100 crore)** through the SDK — the owner's own number.
      State it in USD for US loops ("about $12 million in TPV"); it's TPV, NOT
      revenue. ✓ RESOLVED (owner confirmed ₹100 cr is the correct figure).
- [x] Other-language SDKs: **Python, .NET, JS**, built by **3–4 engineers**
      (juniors/interns) I mentored. ✓ RESOLVED.
- [x] Integration-time before vs after: **weeks → about a single day.** ✓ RESOLVED.
- [x] Open-source release: **I drove it** — AppSec approval + architect approvals +
      **published to GitHub** (phonepe-pg-sdk-java). ✓ RESOLVED.
- [x] Integration issues after the self-serve test-key flow: **down ~50%**.
- [x] ₹100 cr (~$12M) TPV confirmed safe to state in a loop. ✓ RESOLVED.

## Follow-up probes (3 levels deep — with suggested answers)

**Thread A — the v1/v2 restructure (Have Backbone):**
1. *"Why build against v1 at all if v2 was coming?"*
   → "When we scoped it, v1 was where the merchants were — Olympus adoption and
   merchant secret-sharing were still uncertain, so v1 was the correct target.
   v2 only became a release-time problem because its APIs landed right as we were
   shipping."
2. *"Business wanted it out now. How did you win the argument to slip for a
   restructure?"*
   → "I didn't frame it as slipping — I framed it as a one-way door. A public SDK
   that breaks when v2 contracts change is a merchant-facing outage we'd own
   forever. I took it to the architect, got alignment on that risk, and committed
   to a one-week box so business wasn't actually impacted. Backbone plus a scoped
   commitment, not backbone alone."
3. *"A merchant reports your retry logic double-charged them. How does the SDK
   prevent that?"*
   → Be precise about the boundary: **the SDK doesn't own idempotency — it's a
   thin wrapper library that's just the entry point into the ecosystem down to
   the service.** The state and the dedup guarantee live in **Hermes**, the
   service that maintains transaction state. Hermes keys idempotency on
   **`merchant + merchant-transaction-id`**, held in a **Caffeine in-memory
   cache**; a repeat of the same key resolves against existing state rather than
   creating a second charge. In front of that, the **API gateway enforces
   required headers** (e.g. `x-merchant-id`) and verifies them on every request.
   → Honest scope note if pushed on retry-response semantics or at-least-once vs
   at-most-once guarantees: *that's Hermes's contract, not the SDK's — I'd point
   you to the service team for the exact cache-hit behavior and delivery
   semantics.* Don't invent a mechanism the wrapper never owned.

**Thread B — the launch incident (Customer Obsession):**
1. *"Walk me through the FRA block at launch."*
   → "First merchants' txns were blocked because the `x-merchantid` header was
   missing — FRA whitelists prodtest MIDs and blocks cross-merchant calls.
   Support surfaced it, I found it and rolled a fix in a couple of days, then
   folded in NPCI's requested guidelines."
2. *"Should that have been caught before GA?"*
   → "Yes, and I own that. I should have run a closed user group and done a
   dev-assisted live onboarding of the first merchant. That's now my default for
   anything customer-facing."
3. *"What's the systemic fix, not just the patch?"*
   → "Two things: the CUG/first-onboarding playbook so launches are observed, and
   the self-serve test-key flow so merchants can validate in UAT themselves before
   they ever touch prod."

**Thread C — ownership boundaries:**
1. *"You 'owned the offerings' — what did you personally build vs mentor?"*
   → "I personally designed and built the Java SDK and drove the v2 restructure,
   the launch fix, the self-serve test-key flow, and the open-source release. The
   other-language SDKs — Python, .NET, JS — I mentored 3–4 juniors and interns to
   build, gating their design so they stayed consistent, deliberately not writing
   them myself."
2. *"What would have broken if you'd left mid-project?"*
   → "The design contract was written down and the architect was aligned, so the
   Java SDK and the standards would have survived. The judgment calls — the v2
   one-way-door read, the DPoP test-key design — are the parts that needed me."
3. *"What part of this could only you have done?"*
   → "The v1-vs-v2 restructure call under business pressure, and the security
   design for self-serve test keys. The code anyone could write; the one-way-door
   judgment is the ownership."

**Thread D — the open-source release (Ownership, Think Big):**
1. *"Why open-source it at all — what did that buy you?"*
   → "The internal repo only reaches merchants already in our funnel. Public on
   GitHub, the SDK becomes a channel in its own right — wider developer-community
   reach and a way to promote PhonePe PG to developers who'd never talk to sales.
   I thought that was worth the extra approvals."
2. *"What did 'driving it yourself' actually involve?"*
   → "I got AppSec approval, worked the necessary approvals with the architects to
   stand up the public repo, and published phonepe-pg-sdk-java to GitHub. It wasn't
   handed to me — I did the legwork to clear it."
3. *"Did everyone agree with open-sourcing?"*
   → "No — my manager wanted it out fast via the internal repo and wasn't keen on
   the public route. I pushed for the harder open path and did the approval legwork
   myself. I tell that as a conflict story in its own right; here I'd keep it to the
   outcome I owned."

## Question categories this story answers

- Highest-impact project / project you're most proud of
- End-to-end ownership / "tell me about something you owned"
- **Have Backbone** — disagreeing with business and holding the line on the v2 call
- **Customer Obsession** — the launch incident + self-serve test keys
- Building for external customers / developer experience
- Business impact of engineering work (TPV framing)
- A time you shipped a bug / handled an incident (the FRA block)
- (Partially) mentorship — hand off to story 10 if they dig there
- "Show me something public you've built" — the repo link

## Amazon Leadership Principle mapping

- **Ownership** — owned the SDK offerings end to end: design, build, the launch
  incident, the test-key friction, and the standards for the other SDKs.
- **Deliver Results** — restructured against v2 *and still shipped in a week*;
  ~$12M (₹100 crore) TPV through the SDK.
- **Customer Obsession** — owned the FRA launch block for merchants in days,
  folded in NPCI guidelines, and built self-serve test keys that cut integration
  issues ~50%.
- **Have Backbone; Disagree and Commit** — took a stand against business pressure
  to restructure for the v2 contract, got architect alignment, then committed to
  a tight timeline so the business wasn't impacted.
- *(Secondary)* **Invent and Simplify** — the DPoP-secured prod→UAT self-serve
  test-key toggle.

## 2-minute spoken compression (outline, not script)

1. **Context (20s)**: B2B merchants integrating raw payment APIs → slow, buggy,
   support-heavy; friction was costing activations, which is TPV. I owned the SDK
   offerings and built the Java one myself.
2. **The backbone call (40s)**: we built against v1 for good reasons, but at
   release v2's APIs were landing and the SDK would break merchant integrations
   when v2 contracts changed. I took a stand to restructure first — one-way door
   — got the architect aligned, and still delivered in a week so business held.
3. **Customer obsession (35s)**: at launch, first merchants got FRA-blocked on a
   missing `x-merchantid` header; I fixed it in a couple of days and folded in
   NPCI guidelines. My retro: I should've run a CUG and a dev-assisted first
   onboarding — which became my launch playbook. Then I killed the test-key
   ticket queue with a DPoP-secured self-serve prod→UAT toggle: integration
   issues down ~50%.
4. **Result (15s)**: ~$12M (₹100 crore) TPV through the SDK, public repo I can show you.
5. *(Reserve for probes: idempotency/retry design, DPoP mechanics, the Salt Key
   rotation issue, which languages the other SDKs were in.)*
