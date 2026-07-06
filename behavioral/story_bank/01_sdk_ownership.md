# Story 01 — The B2B Payment-Gateway SDK (Ownership → ~$1M Revenue)

> **Hook (one line):** "I authored PhonePe's public B2B payment-gateway Java SDK
> end-to-end — design, code, CI/CD, docs — then scaled it across languages by
> mentoring other engineers, and the SDK line is attributed with roughly $1M in
> revenue."

**Company**: PhonePe (Walmart), online-merchants POD · **Role**: SWE, SDK owner
**Public artifact**: [github.com/PhonePe/phonepe-pg-sdk-java](https://github.com/PhonePe/phonepe-pg-sdk-java)

---

## Why this is the anchor story

Largest verifiable blast radius (external merchants, public code, revenue
attribution), and it demonstrates four axes at once: end-to-end ownership,
API-design judgment, multiplying yourself through others, and business framing.
When an interviewer says "tell me about something you're proud of" or "your
highest-impact project," this is the default.

---

## STAR draft (first person — full version, ~4–5 min of material)

### Situation

PhonePe's B2B payment-gateway business onboards external merchants who
integrate our payment APIs into their own systems. Before the SDK, every
merchant integrated against raw REST APIs — reading our docs, hand-rolling
request signing, auth, retries, and error handling. That meant long integration
times, integration bugs that surfaced as merchant-facing payment failures, and
our team burning support cycles walking merchants through the same mistakes.
Integration friction was a direct drag on merchant activation — which is
revenue.

### Task

I was asked to lead SDK development for the B2B PG offering. Concretely: ship a
Java SDK that made the golden-path integration nearly foolproof, and make it a
real public product — versioned, documented, released like something an external
engineering team can bet on. Java first because [VERIFY: largest share of our
B2B merchants were on Java stacks].

### Action (what I decided vs what I executed)

**Decisions that were mine:**

- **The API surface.** I designed the SDK's public interface: what the client
  object looks like, how credentials/auth are injected, how errors surface
  (typed exceptions vs status objects), what we hide (signing, token refresh,
  retries) vs expose. My design rule: a merchant developer should be able to
  take a payment in [FILL: N lines / N minutes] without reading our internals.
  Public API surface is a one-way door — once merchants depend on a signature
  you can't break it — so I spent disproportionate time here, reviewing the
  surface against how Stripe/Razorpay shaped theirs [VERIFY: which references I
  actually benchmarked].
- **Backward-compatibility policy.** Semantic versioning, no breaking changes
  in minor releases, deprecation before removal. I set this before v1 because
  the cost of not having it compounds with every merchant who integrates.
- **Owning the release machinery.** I built the CI/CD pipeline for the SDK —
  build, test, [VERIFY: publish to Maven Central or PhonePe's distribution
  channel], so releases were a pipeline run, not a manual ritual. My reasoning:
  a public SDK with a manual release process will drift and rot; automation is
  what makes "we ship fixes fast" true.

**What I executed:** the Java implementation itself — request signing, auth
token lifecycle, error mapping to a clean exception hierarchy, test suite
(JUnit/Mockito/Wiremock against simulated gateway responses).

**How I multiplied it:** once Java was live and the patterns were proven, I
mentored the engineers building SDKs in other languages [FILL: which languages —
Python/PHP/Node/.NET?]. I deliberately did NOT write those myself — I wrote down
the design contract (API shape, signing behavior, error taxonomy, release
process) and reviewed their designs against it, so every SDK felt like one
product family rather than four dialects. That's covered in depth in
[story 10](10_mentorship_sdks.md).

### Result

- The SDK family is attributed with **~$1M in revenue** [VERIFY: attribution
  method — was this revenue from merchants who onboarded via SDK, or an internal
  figure attached to the SDK program? Know the answer before quoting it].
- Integration time for merchants dropped from [FILL: X] to [FILL: Y].
- Integration-related support tickets [FILL: direction + rough magnitude].
- The Java SDK is public on PhonePe's GitHub — I can point interviewers at code
  I shipped, which almost no payments-infra story can do.
- Longer term: the SDK became the default onboarding path for B2B PG merchants
  [VERIFY: is it the default/mandated path today?].

---

## Metrics to verify (do this EARLY — trails go cold)

- [ ] `[VERIFY]` The ~$1M revenue attribution: whose number, measured how, over
      what period. This WILL be probed. If it's soft, degrade the claim honestly
      ("the program was credited internally with roughly $1M").
- [ ] `[FILL]` Number of merchants integrated via the SDK (even approximate).
- [ ] `[FILL]` Integration time before vs after (days? weeks?).
- [ ] `[FILL]` Which other-language SDKs were built and by how many engineers.
- [ ] `[VERIFY]` Distribution channel (Maven Central?) and versioning history —
      the repo itself is public evidence, check its releases/tags.
- [ ] `[VERIFY]` Whether I was the sole author of v1 or the lead of a small
      group — get the phrasing exactly right; overclaiming here is fatal.

## Follow-up probes (3 levels deep — rehearse until these don't rattle you)

**Thread A — the design:**
1. "Walk me through the hardest API-design decision in the SDK."
2. "You chose [typed exceptions / your answer]. What did that cost you? Who
   disagreed?"
3. "A merchant reports your retry logic double-charged them. Walk me through
   how the SDK prevents that — and if it can't, why did you ship it?"
   *(Know the idempotency story cold: idempotency keys, at-least-once vs
   at-most-once on payment creation.)*

**Thread B — the number:**
1. "You said ~$1M revenue. How was that measured?"
2. "How much of that would have happened anyway with raw API integration?"
3. "So what's the counterfactual impact of the SDK specifically?"
   *(Honest answer structure: the SDK's causal lever was activation rate +
   integration speed; give the mechanism, concede attribution is
   directional, land on the verified pieces.)*

**Thread C — ownership boundaries:**
1. "Who set the requirements for the SDK?"
2. "What would have happened if you'd left mid-project?"
3. "What part of this could only YOU have done?"
   *(The staff-level answer: the API-surface judgment and the compatibility
   policy — the one-way doors — not the Java code.)*

## Question categories this story answers

- Highest-impact project / project you're most proud of
- End-to-end ownership / "tell me about something you owned"
- Building for external customers / developer experience
- Business impact of engineering work
- (Partially) mentorship — hand off to story 10 if they dig there
- "Show me something public you've built" — the repo link

## 2-minute spoken compression (outline, not script)

1. **Context (20s)**: B2B merchants integrating raw payment APIs → slow, buggy,
   support-heavy; friction was costing activations.
2. **My mandate (10s)**: lead the SDK program; Java first; make it a real public
   product.
3. **Two decisions I'd defend (45s)**: (a) the public API surface as a one-way
   door — the "take a payment in [N] lines" rule; (b) release engineering as a
   product requirement — CI/CD from day one, semver policy before v1.
4. **The multiplier (20s)**: wrote the design contract, mentored the
   other-language SDKs against it instead of writing them myself.
5. **Result (25s)**: ~$1M attributed revenue, [verified integration-time
   number], public repo I can show you today.
6. *(Held in reserve for probes: idempotency/retry design, error taxonomy,
   attribution mechanics, the compatibility incident [FILL: if one exists].)*
