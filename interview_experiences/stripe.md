# Stripe — Interview Experiences (Medium deep-dive)

_Sourced exclusively from Medium interview write-ups (2022–2026). Round-by-round, with verbatim questions where given, follow-ups, the candidate's approach/lesson, and links. Track tags: [SD] [LLD] [Concurrency] [OS] [Networks] [DBMS] [AI] [Python] [Behavioral] [Infra] [Auth] [DevTools]._

## Coverage summary

Stripe's loop is genuinely distinctive and the Medium write-ups converge on the same shape: **no LeetCode**, but practical, production-flavored rounds. The recurring loop is: **HackerRank OA (data processing, multi-part) → Technical/Team Screen (progressive multi-part coding) → Virtual Onsite (practical coding + Integration round + sometimes Bug Squash) → Behavioral/Hiring-Manager**. Backend/senior loops swap in a **payments System Design** round.

Tracks Stripe's Medium write-ups reveal it probes, with strength:

- **[Python] / practical coding — VERY STRONG.** Every write-up. Multi-part progressive problems ("solve Part 1, it unlocks Part 2"), CSV/transaction-log parsing, fee calculation, business-rule implementation. Judged on readability, naming, modularity, "production-ready" code — explicitly *not* time/space complexity.
- **[SD] System design — STRONG (backend/senior).** Two canonical prompts recur verbatim: **"design a webhook delivery system"** and **"design the core of the payments API / charge a card."** Adversarial follow-ups dominate: idempotency, exactly-once vs at-least-once, retries, SSRF/DNS-rebinding, noisy-neighbor/tenant isolation, double-charge prevention.
- **[LLD] API/integration + Bug Squash — STRONG.** The Integration round (private repo + API docs + open internet) and the side-by-side Bug Squash on an open-source library are Stripe signatures.
- **[Concurrency] — MODERATE but pointed.** Idempotency keys, retries, race conditions on concurrent idempotency checks, "user clicks refund twice," dead-letter queues, exactly-once impossibility.
- **[DBMS] — MODERATE.** Ledger writes, double-entry bookkeeping, sharded Postgres, DB-as-source-of-truth vs Redis cache, idempotency tables/transactional upserts.
- **[Auth]/[Networks]/[Infra] — SITUATIONAL.** SSRF, DNS rebinding, HTTP status-code semantics (400 vs 500), rate limiting, pagination, webhook signature validation.
- **[Behavioral] — STRONG gate.** Humility, feedback-seeking, conflict, "Why Stripe?", ownership. Multiple rejections attributed partly to this round.

**15 articles mined.** Thin areas: no clear Staff+/EM technical detail (the one EM write-up truncated); frontend loop under-documented (React/TS/GraphQL named, rounds truncated behind paywall); most intern write-ups withhold the *verbatim* OA problem text. Two of the OA+VO write-ups (azn7u1, caoxinyi945) are near-identical and appear to be the same interview-support vendor reposting — treated as one data point below. Verbatim vs paraphrase is flagged per item.

---

## Experience 1 — "Every Question I was asked in Stripe's System Design Interview" (Emily, May 2026) · Backend candidate, **Rejected**
Link: https://medium.com/@emilyhustlenyc/every-question-i-was-asked-in-stripes-system-design-interview-f6f19c2e62d6

The single most detailed and verbatim system-design account found. Interviewer was a 4-year Stripe staff engineer. This is the canonical "webhook delivery" prompt with a relentless adversarial follow-up chain.

### Round — System Design: Webhook delivery [SD][Concurrency][Networks][Auth][Infra]
- Q (verbatim prompt): *"Stripe needs to notify our merchants when an event happens in their account, like a successful charge or a failed subscription renewal. We do this via webhooks. Design a system that receives an internal event, finds the merchant's configured webhook URLs, and delivers the HTTP POST request to their servers."*
  - Constraints given: 10,000 events/sec globally; high reliability; guarantee delivery *attempts* after internal acceptance.
- **Follow-up 1 — the unresponsive merchant (verbatim):** *"Merchant A has a bug in their code. Their webhook endpoint starts returning a 500 Internal Server Error for every request we send. What happens to your system?"*
  - Then: *"How do the retries affect the rest of the queue?"*
  - Candidate approach: exponential backoff (1 min, 5 min, 1 hour, max 3 days), failed events re-queued at the tail. Accepted.
- **Follow-up 2 — noisy neighbor / head-of-line blocking (verbatim):** *"Merchant B is having a massive marketing sale... their server accepts the connection and then just hangs. It takes thirty seconds for the request to timeout."* → *"If Merchant B is generating thousands of events, and every request to them takes thirty seconds to timeout, what happens to Merchant C, who has a perfectly healthy server and is just waiting for a single password reset webhook?"*
  - Candidate lesson: a fixed worker pool gets saturated by slow timeouts; healthy Merchant C is starved behind Merchant B's backlog. She proposed 2-second timeouts but couldn't articulate the fix.
  - **What she missed:** circuit breakers per failing merchant, tenant isolation, dedicated slow/delayed queues to prevent resource starvation (backpressure).
- **Follow-up 3 — SSRF (verbatim):** *"These merchants are giving us arbitrary URLs to send POST requests to. Some of them might be malicious. How do you prevent a merchant from using our webhook system to scan our internal network?"*
  - Candidate: identified SSRF; validate URLs, resolve domains to IPs, block private/reserved ranges, allow only public routable addresses.
  - **DNS-rebinding twist (verbatim):** *"What if they give us a domain that initially resolves to a public IP, but has a very short DNS time-to-live? Our validator checks it and sees a public IP. Then our worker goes to make the HTTP request a second later, the DNS resolves again, and this time it returns an internal IP address?"*
  - She admitted no knowledge of DNS rebinding. **Correct answer:** resolve the IP once at validation time; force the HTTP client to connect to that validated IP; pass the original domain only in the `Host` header.
- **Follow-up 4 — exactly-once (verbatim):** *"Merchant D is an accounting platform, and they require exactly-once delivery. If we send them a webhook about a hundred dollar charge twice, they will record two hundred dollars in revenue. How do you guarantee we never deliver an event more than once?"* → then *"So how do we solve the accounting problem?"*
  - Candidate (her one fully-accepted answer): exactly-once is impossible over a network — only at-least-once is achievable (a crash before receiving HTTP 200 forces a retry). Push idempotency to the receiver: include a unique event ID in the payload; the merchant records the ID and ignores duplicates.
- Outcome / lesson: rejected 3 days later; feedback was sound initial architecture but weak reasoning about failure domains and abuse. Her takeaway (verbatim): *"A senior system design interview is not really about the boxes and arrows you draw in the first 10 minutes. It is entirely about the 40 minutes that follow."*

---

## Experience 2 — "The Stripe System Design Question That Separates Senior From Staff Engineers" (Software Interview Rules / T3CH, 2025) · Senior→Staff calibration
Link: https://medium.com/h7w/the-stripe-system-design-question-that-separates-senior-from-staff-engineers-ecb9a98af1fd

The other canonical prompt: charge a card, guarantee exactly-once. Framed as what distinguishes Senior from Staff answers. (Analysis piece rather than a first-person loop, but questions are quoted.)

### Round — System Design: Payments API / charge a card [SD][Concurrency][DBMS]
- Q (verbatim): *"Design the core of our payments API. A merchant wants to charge a card. Walk me through it."*
- Follow-up (verbatim): *"Now the network flakes on the merchant's side and they retry the exact same request. What happens?"*
- The real test (verbatim): *"How do you guarantee this payment executes exactly once? Not at-least-once. Not at-most-once. Exactly once. In a world of flaky networks, partial failures, and distributed services that can die at any moment."*
  - Senior-level components candidates list: API gateway, auth, fraud checks, card-network integration, ledger write, webhook to merchant, load balancers, sharded Postgres, Redis for rate limiting.
  - **The idempotency trap:** naive "check idempotency key in Redis first, return cached result" fails on race conditions — a retry hits a different instance before the first request writes the idempotency record, or the DB write fails after card authorization.
  - **Staff-level answer:** a `PaymentIntent` state machine as the core abstraction. (1) durable lookup first — a transactional upsert to an idempotency table that *claims* the request; (2) external card-network calls only *after* claiming the record; (3) double-entry bookkeeping (debit/credit ledger) in the same transaction; (4) status transitions Pending → Processing → Authorized → Captured/Failed/Refunded; (5) outbox pattern for async webhook/event delivery decoupled from money movement; (6) database (not Redis) as source of truth; timeout windows to reap zombie "Processing" requests.
  - Distinction: seniors optimize the happy path and scaling; staff obsess over financial invariants — "no double charges," "no lost money" — *before* any architecture.
- Note: A near-duplicate republish exists at https://medium.com/codetodeploy/the-stripe-system-design-question-that-separates-senior-from-staff-engineers-b39f1f1a05cf (same prompt).

---

## Experience 3 — "Stripe VO Interview Experience — Coding + System Design + Behavioral" (ProgramHelp / neat_lava_bear, Sep 2025) · VO, positive signal
Link: https://medium.com/@neat_lava_bear_388/stripe-vo-interview-experience-interview-experience-coding-system-design-behavioral-a7bf34b1abcb

Single 60-minute VO split three ways. Concrete verbatim questions in every round.

### Round 1 — Coding, 30 min [Python][Concurrency]
- Q (verbatim): *"Given a list of credit card transactions (user_id, amount, timestamp), detect suspicious users who have more than 3 transactions in a 1-minute window."*
  - Candidate approach: started with O(n²) brute force over all intervals. Interviewer nudged to **sliding window + hashmap** → O(n). Tests passed.
  - Lesson: recognize the sliding-window pattern behind a fraud/velocity framing.

### Round 2 — System Design, 20 min: Payment Refund Service [SD][Concurrency][DBMS]
- Started with a simple API + database.
- Follow-up (verbatim): *"What if the network is jittery? What if the user clicks the refund button multiple times?"*
  - Enhanced solution: message queue, retry mechanism, **idempotency keys**, dead-letter queue for failures. Interviewer: *"a good catch."*

### Round 3 — Behavioral, 10 min [Behavioral]
- Q (verbatim): *"Tell me about a time you had to resolve a conflict within your team."*
  - First answer was generic; recovered with STAR (architectural disagreement under deadline → whiteboard pros/cons with data metrics → on-time delivery). Interviewer relaxed, positive.

---

## Experience 4 — "Stripe Software Engineering Intern Interview Experience (Off Campus)" (Debjyoti Ray, Nybles, Sep–Dec 2025) · SWE Intern, **Offer**
Link: https://medium.com/nybles/stripe-software-engineering-intern-interview-experience-off-campus-a83b30aabed4

The most complete end-to-end *successful* loop found. ECE grad, batch 2026. 4 rounds over ~3 months.

### Round 1 — HackerRank OA, 60 min [Python]
- Task (verbatim): *"Parse raw transaction logs, filter out specific error codes, and compute metrics like average latency or success rate."*
  - Solved in 45 min, all tests passed. Then a 2-month silent period before reactivation.

### Round 2 — Team Screen, 60 min (40 coding + 15 behavioral) [Python]
- Task (paraphrase): process financial transactions with business-logic constraints — currency conversion, balance checks. Multi-part: Part 1 unlocks Part 2, etc.
  - Completed 3 of 4 parts fully; for Part 4 wrote *"detailed plan/pseudocode explaining exactly how I would modify my class structure."*
  - Lesson: communicating an incomplete solution as structured pseudocode resonated.

### Round 3, Session 1 — VO Practical Coding (harder), 60 min [Python][Concurrency][LLD]
- Task (paraphrase): build a **Notification Scheduling System** managing the *"entire lifecycle of a user subscription"* with dynamic state mutations.
  - Twists: real-time plan changes / mid-cycle subscription extensions; dynamically recalculate or cancel future notifications; messages must reflect the correct active state at a given moment; concurrent events with strict priority precedence.
  - Completed 3 parts; interviewers satisfied with state-management logic.

### Round 3, Session 2 — Integration / API round, 60 min [LLD][Networks][Concurrency][Auth]
- Task (verbatim): *"Build a script acting as a bridge between multiple services to reconcile financial transactions."*
  - Requirements: authenticate and fetch with **pagination + rate-limit handling**; parse JSON from existing internal APIs; filter/transform per docs' business rules; POST results downstream; handle **idempotency** and HTTP error codes (**400 vs 500**).
  - Approach: read the README first for payload/response schemas; robust error handling + clean transformation pipeline. Completed 4 parts; interviewers "visibly happy."

### Round 4 — Hiring Manager / Behavioral, 45 min [Behavioral]
- Q (verbatim): *"Where do you see yourself in 5 years?"* · *"Why Stripe?"* (why fintech infrastructure specifically) · *"How do you handle team collaboration?"* · *"Tell me about a time you had to take a difficult decision."* · *"How do you take feedback?"*
  - Insight (verbatim): *"Stripe cares deeply about humility and collaboration. They want to know if you are someone who seeks feedback or gets defensive."*
- Outcome: positive HM → **offer** extended next day. Prep insights: study API docs (idempotency, webhooks, pagination), practice HashMap/List data processing with standard libraries, be "Google-Fu ready" for in-interview doc lookup — not LeetCode grinding.

---

## Experience 5 — "My Stripe Interview Experience (2025–2026): A Journey to the Final Round" (Diyaag, 2025–2026) · SWE Intern (Bengaluru), **Rejected at managerial**
Link: https://medium.com/@diyaag2020/my-stripe-interview-experience-2025-2026-a-journey-to-the-final-round-19990fa6876a

Four phases, mid-Sept 2025 to final round. Prior Amazon internship.

### Phase 1 — HackerRank OA, 60 min [Python]
- One implementation-heavy problem in 3 progressive parts (Part 1 unlocks Part 2...). Not DSA.
  - Lesson (verbatim): *"Speed and accuracy are key here. Since the parts are connected, you need to write modular code from the start"* to avoid rewrites.

### Phase 2 — Technical Screen, 60 min (45 coding + 15 buffer) [Python]
- Medium-level problems over Arrays/Maps/Strings; solved 2, discussed a 3rd.
- Interviewer feedback (verbatim): *"Focus on writing readable, clean and maintainable code, not just optimization."* Used Java with classes/inheritance/Collections for production-ready code.

### Phase 3A — VO Programming Exercise [Python][LLD]
- Parse raw input → preprocess → return structured output. Judged on data-structure selection and collaboration, not algorithm memorization.

### Phase 3B — VO Integration Round [LLD][Networks][DevTools]
- Private GitHub repo + API docs + full internet access. Sub-task A: file operations + data extraction with rapid doc lookup. Sub-task B: external API interaction, response processing, continuous output updates, on-the-fly debugging.
  - Evaluation (verbatim): the round assessed *"resourcefulness, how quickly I understand docs, and how I handle unfamiliar tools."*

### Phase 4 — Managerial / Behavioral [Behavioral]
- Topics: Amazon internship, deadline management, task breakdown, collaboration under changing requirements, ownership, communication, failure response.
- Outcome: **rejected** here; hit technical difficulties on the call that *"affected the flow."*
  - Top lessons (verbatim): *"Readability is King: Stripe cares deeply about code quality. Variables like x or temp are a no-go."* · *"Always have a backup hotspot and practice behavioral answers until they are second nature."* Prep: file I/O, HTTP requests, clean coding, behavioral storytelling.

---

## Experience 6 — "Stripe 2026 New Grad Round 1 VO: In-Depth Interview Guide" (ProgramHelp, Dec 2025) · New Grad VO
Link: https://medium.com/@programhelp/stripe-2026-new-grad-round-1-vo-in-depth-interview-guide-0618ba9be92c

Exposes the exact business-rule shape of the coding round (fee calculation) plus the standard "now make it scale" extension. Questions paraphrased by author, but fee formulas are quoted.

### Round 1 — CSV Transaction Parsing [Python][DBMS]
- Task (author paraphrase): *"Given a CSV string containing transaction records, parse the data, calculate each user's fees based on different transaction statuses, and finally aggregate results by user_id."*
  - Business rules (verbatim): Status 1 `payment_completed` → *"Fee = Amount × 2.1% + 30"*; Status 2 `dispute_lost` → *"Fixed fee of 15"*; Status 3 `dispute_won` → *"15 if provider is 'card', 0 otherwise."*
  - Pitfalls: percentage conversion (2.1% → 0.021), case-sensitive provider matching, trimming whitespace, string→numeric conversion.

### Round 2 — Multi-Country Fee Extension [Python][LLD]
- Task (verbatim): *"Upgrade requirement: For the payment_completed status, replace the fixed 2.1% rate with variable rates based on the provider + country combination."* Follow-up (verbatim): *"How to scale to more business rules?"*
  - Expected: configurable rate maps (dict keyed by tuples), DB-driven config, a rule-engine architecture.
  - Success factors: *"engineering-style code"* with *"shallow hierarchies and avoid deep nesting,"* flat elif chains, fee logic extracted into independent functions.

---

## Experience 7 — "Stripe Backend Engineer — Checkout if you crack this role?" (Kumar, Career Drill, Jul 2025) · Backend Engineer
Link: https://medium.com/career-drill/stripe-backend-engineer-checkout-if-you-crack-this-role-e0da6be325c3

3 rounds; the take-home is a textbook Stripe LLD/API task. (Recruiter-authored, informal voice.)

### Round 1 — Recruiter Call [Behavioral]
- Q (verbatim): *"What programming lang u love?"* · *"Why Stripe?"*
  - Candidate mentioned Python but also Bash (interviewer flagged as a mistake); "Why Stripe" answer was vague — *"rambled about APIs lookin' nice."* Still passed.

### Round 2 — Take-Home Coding [LLD][Concurrency][Networks][Python]
- Task: **build a refund endpoint with error handling and idempotency.**
  - Issues: missed input validation (tests failed); idempotency handling returned 500s instead of proper responses.
  - Lesson: input validation + correct HTTP status codes for idempotent operations are the whole point.

### Round 3 — Live Coding & Debug [Concurrency][LLD][DevTools]
- Task 1: **write a rate limiter** — candidate forgot Redis integration and used a *"hacky global var."* Task 2: debug existing code (write-up truncated).

---

## Experience 8 — "Navigating the Debugging Interview: Insights from Stripe and Retool" (Santal Tech, Tech Pulse) · Bug Squash mechanics
Link: https://medium.com/tech-pulse/navigating-the-debugging-interview-insights-from-stripe-and-retool-697cead7c4db

Focused on the mechanics of Stripe's Bug Squash. (Member-only; strategy partly truncated.)

### Round — Bug Squash / Debugging [DevTools][LLD]
- Format: onsite; clone a GitHub repo (or download ZIP if Git fails); README with test-running instructions; work in your language of choice.
- **Stripe = a single bug** in code from *"a popular open-source library"* (name not given). Contrast with Retool (multiple bugs, custom smaller codebase, first-round).
- Strategy (verbatim): *"Read the prompt carefully. Run the test, make sure it is indeed failing."* Confirm with the interviewer you're looking at the right test before diving in.

---

## Experience 9 — "Stripe Intern OA + VO Experience" (azn7u1, Nov 2025 / near-duplicate: caoxinyi945, Sep 2025) · Intern, result pending
Links: https://medium.com/@azn7u1/stripe-intern-oa-vo-experience-960450b750d4 · https://medium.com/@caoxinyi945/finished-the-stripe-oa-vo-interview-the-problems-were-too-complicated-15ad90848320

Two near-identical vendor write-ups (same details) — counted once. Value: shows a **3-session VO that includes a Bug Squash**, and why candidates find it "complicated" (it's the multi-part + built-in-library constraint, not algorithmic depth).

### Round 1 — HackerRank OA, 60 min [Python]
- Data-processing problem (not LeetCode); solved in 45 min, all tests passed.

### Round 2 — Technical Phone, 60 min [Python]
- **4-part progressive** problem; each part unlocks the next and builds on the prior. Completed 3 parts (tests passing); 4th only documented as approach due to time.

### Round 3A — VO Coding, 60 min [Python]
- Same style but now must use **built-in libraries**. Got only 2 of 4 parts — struggled with unfamiliar libraries requiring lookups; interviewer appeared disappointed.
  - Lesson: library fluency in your chosen language matters as much as logic.

### Round 3B — VO Bug Finding [DevTools][LLD]
- Locate and fix bugs in provided code. Interviewer interrupted frequently, gave hints; fixed the primary bug immediately after a hint and a follow-up quickly. Candidate unsure whether the interruption dynamic hurt the eval.

### Round 3C — VO Integration [LLD][Networks]
- **Write POST-request code against existing APIs** across multiple steps. Completed 4 parts before time; felt most confident here (minimal interruption).

### Round 4 — Behavioral [Behavioral]
- HR/behavioral; result pending at time of writing.
  - Candidate's summary of why it felt hard: progressive multi-part architecture + built-in-library requirement + time pressure + live-writing demands — *not* algorithmic difficulty.

---

## Experience 10 — "Software Engineer Intern: Stripe Interview Experience" (Mitali Dixit, Aug–Oct 2025) · SWE Intern (Bangalore, Summer 2025), **Rejected**
Link: https://medium.com/@mitali.dixit04/software-engineer-intern-stripe-interview-experience-5eaf5a0e395c

Confirms the standard intern loop and the "we don't care about complexity" ethos.

### Round 1 — HackerRank OA [Python]
- University-recruiting HackerRank challenge (problems not disclosed).

### Round 2 — Team Screen, 60 min [Python]
- Two **data-structure-heavy** problems (not complex algorithms). Prioritized a *"clean, working solution"* over optimization.
  - Lesson (verbatim): Stripe values *"the ability to write a clean, working solution using core data structures. They don't care about the time or space complexity."*

### Rounds 3 & 4 — Two consecutive 1-hour VO rounds [Python][LLD][Networks][DevTools]
- Programming round (like Round 2) + **Integration round** (debug existing code, integrate APIs, read docs fast). Candidate named the Integration round as her weakest area.
- Outcome: **rejected** (Oct 16). Process described as thorough with responsive recruiter support.

---

## Experience 11 — "Backend Engineer @Stripe Interview Experience" (Kumar, Career Drill, Dec 2024) · Backend Engineer · thin
Link: https://medium.com/career-drill/backend-engineer-stripe-interview-experience-2082ba52ae50

Only the first round is detailed (article truncated).

### Round 1 — Phone Screen [Behavioral][SD]
- Q (verbatim): *"What excites you about working at Stripe?"* · *"Describe a challenging system you built and how you optimized it for performance."*
  - Candidate discussed *"designing a system to process millions of records daily,"* Kafka queues for volume spikes, and fault tolerance. Role emphasis: robust high-performance systems, financial transactions, secure data, distributed systems, API optimization. No later rounds captured.

---

## Experience 12 — Thin / supporting sources
- **"No LeetCode: The Stripe Interview Experience" (Tech Pulse, Nov 2022)** — establishes the loop (Recruiter Screen → Technical Phone Screen (pair programming, collaborative, hints given) → Onsite → Offer + Negotiation) but rounds not detailed. Link: https://medium.com/tech-pulse/no-leetcode-the-stripe-interview-experience-cf1b29e6f55d
- **"Frontend Engineer @Stripe" (Kumar, Career Drill, Dec 2024)** — 5-round, ~5-week loop; Round 1 recruiter screen verbatim: *"Why do you want to work at Stripe?"* · *"What do you know about Stripe's products?"* · React/TypeScript/GraphQL focus for dashboard UIs. Rounds 2–5 truncated (paywall). Link: https://medium.com/career-drill/frontend-engineer-stripe-interview-experience-1893548649eb
- **"Stripe: Interviewing with the biggest Unicorn!" (Tech Wisdom, Jun 2022)** — Engineering Manager, Toronto; 6 interviews (2 screening + 4 onsite) over 3 weeks; **no offer**; referral beat the careers-site application. Round detail truncated. Link: https://tech-wisdom.medium.com/stripe-interviewing-with-the-biggest-unicorn-aa31f218ab63
- **"The Stripe Interview Process and How to Ace it" (Phil, 4 Day Week, 2023)** — process spans ~1 month; phone screen + onsite; content varies by specialty (frontend/backend/fullstack/infra); reapply in 6–12 months. Link: https://4dayweek.medium.com/the-stripe-interview-process-and-how-to-ace-it-b41df4f4e6b6

---

## Cross-track index

- **[SD]** — Webhook delivery system, 10k events/sec, exactly-once, SSRF, noisy-neighbor (Exp 1). "Design the core of the payments API / charge a card, exactly-once" (Exp 2). Payment Refund Service under jittery network + double-click (Exp 3). "Describe a challenging system you optimized" (Exp 11, phone). Backend SD is Stripe's heaviest track after practical coding.
- **[LLD]** — Refund endpoint with idempotency + error handling (Exp 7). Notification scheduling system with dynamic subscription-lifecycle state (Exp 4). Integration/reconciliation "bridge" scripts (Exp 4, 5, 9, 10). Multi-country fee rule-engine extension (Exp 6). Bug Squash on open-source library (Exp 8, 9).
- **[Concurrency]** — Exactly-once vs at-least-once and why exactly-once is impossible over a network (Exp 1, 2). Race conditions on concurrent idempotency-key checks; timeout windows for zombie requests (Exp 2). "User clicks refund twice" → idempotency keys + DLQ (Exp 3). >3 transactions in a 1-minute sliding window (Exp 3). Rate limiter (Exp 7). Concurrent events with strict priority precedence (Exp 4).
- **[DBMS]** — Double-entry ledger in the same transaction; sharded Postgres; DB-as-source-of-truth vs Redis cache; idempotency table via transactional upsert (Exp 2). Fee aggregation by user_id; DB-driven rate config (Exp 6). PaymentIntent status transitions persisted durably (Exp 2).
- **[Networks]** — HTTP status semantics (400 vs 500) for idempotent ops (Exp 4, 7). POST-request integration against live APIs with pagination + rate limits (Exp 4, 9). Exponential backoff / retry queues, DLQ (Exp 1, 3). Webhook payload/event-ID handling (Exp 1).
- **[Auth]** — SSRF prevention (block private/reserved IP ranges) and DNS-rebinding defense (resolve-once, connect-to-validated-IP, Host header) (Exp 1). API authentication + token handling in integration scripts (Exp 4).
- **[Infra]** — Circuit breakers, tenant isolation, dedicated slow queues / backpressure to prevent resource starvation (Exp 1). Outbox pattern for async webhook delivery decoupled from money movement (Exp 2). Load balancers, API gateway (Exp 2).
- **[Python]** — Every practical coding/OA round: CSV/transaction-log parsing, fee calculation, business-rule implementation, progressive multi-part problems, built-in-library fluency (Exp 3, 4, 5, 6, 9, 10). Judged on readability, naming, modularity, shallow nesting — explicitly not big-O.
- **[DevTools]** — Integration round: private repo + API docs + open internet, live doc lookup, on-the-fly debugging (Exp 5, 10). Bug Squash: clone repo, run failing test, fix single bug in open-source library (Exp 8, 9).
- **[Behavioral]** — "Why Stripe?", 5-year plan, collaboration, difficult decision, taking feedback, humility (Exp 4). Team-conflict STAR (Exp 3). Managerial round as a real rejection gate (Exp 5). "What excites you about Stripe?" (Exp 11). "Why Stripe / what lang do you love?" (Exp 7).
- **[OS]** — Not probed in any write-up mined (thin/absent for Stripe).
- **[AI]** — Not probed in any interview write-up mined (Stripe interviews are payments-infra, not ML).

_Honesty notes: Verbatim quotes are marked "(verbatim)"; several intern write-ups paraphrase the OA/coding problem (marked as such). Exp 2 and Exp 8/9 second links are analysis/near-duplicate reposts, flagged inline. Staff+/EM technical depth and the full frontend loop remain thin (paywalled/truncated sources)._
