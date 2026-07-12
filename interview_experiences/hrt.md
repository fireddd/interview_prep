# Hudson River Trading (HRT) — Interview Experiences (Medium deep-dive)

_Sourced exclusively from Medium interview write-ups. Round-by-round, verbatim where given, follow-ups, lessons, links. Track tags: [SD] [LLD] [Concurrency] [OS] [Networks] [DBMS] [AI] [Python] [Behavioral] [Infra] [Auth] [DevTools]._

## Coverage summary

**Medium richness for HRT: THIN.** This is the honest headline. Despite ~25 search/fetch calls across every angle (SWE, algo-dev, C++, concurrency, low-latency system design, intern/new-grad, onsite rounds), Medium has **no genuine first-person "I interviewed at HRT, here were my rounds and questions" write-up** of the kind you find for FAANG. What exists instead is:

- **Two prep/guide articles** that are recruiter- or coach-authored (Marcus Palmer, T Z J Y) — generic advice with a handful of verbatim "common questions," no round-by-round candidate account, and both partly paywalled.
- **One genuinely useful, concrete artifact**: a walkthrough of the actual **HRT Online Assessment (OA)** — 4 questions, 70-minute limit, with each problem's type and pitfalls (the Program / @programhelp article). This is the single richest HRT-specific data point on Medium.
- **A credential-only mention**: James Filch names an "HRT (Algo-Dev / Quant Research)" offer but gives **zero** HRT-specific detail (all content is Jane Street / general quant).
- **Adjacent HFT accounts that DO NOT name the firm** (Quant Prep's ">$1B/day HFT firm"; Vexxter's on-campus HFT AI intern). Included below **only as clearly-labeled adjacent context**, not as HRT — their loop shapes (take-home + IQ test + trader brainteasers, or an AI-researcher ML round) look more like Optiver/IMC/DRW-style or a generic quant shop than HRT's pure-SWE live-coding loop.

**Why so thin:** HRT's real interview signal lives on Glassdoor, Blind/TeamBlind, the HRT company blog ("HRTBeat"), and paid guides (Dataford, HackTheRounds) — **not** Medium. HRT is also increasingly NDA-guarded. Treat the "loop shape" below (take-home → 1–2 phone screens → 3-round live-coding superday) as corroborated by non-Medium sources but only loosely sketched on Medium.

**Tracks probed + strength (Medium only):**
- **[LLD]/Algorithms/DS** — strongest signal (OA walkthrough is concrete; guides repeat "algorithms, data structures, optimization"). Still no HRT-hard verbatim onsite problems.
- **[Python]/[C++]** — named as required languages ("C++, Python, Java") but **no verbatim C++/concurrency/low-latency HRT questions surface on Medium**. The C++-HFT and branchless articles are generic and do not name HRT.
- **[Behavioral]** — a few verbatim motivation/pressure questions from the recruiter guide.
- **[SD]/[Concurrency]/[OS]/[Networks]** — **essentially absent from Medium for HRT specifically.** (These are HRT's real bread-and-butter per Glassdoor/Blind, but Medium doesn't cover them for HRT.) The only order-lifecycle "system design" verbatim questions come from the *unnamed* HFT firm article, tagged and caveated.

**Articles mined:** 3 genuinely HRT-focused (Marcus Palmer, T Z J Y, @programhelp) + 1 credential-only (James Filch) + 2 adjacent-unnamed-HFT (Quant Prep, Vexxter). Several others (VXRL branchless, K Matt C++-HFT, Navnoor Bawa business analysis, Pyth data-provider) were checked and are **not interview experiences** — excluded.

---

## Experience 1 — "HRT OA 4-Question Full AC Walkthrough | Hudson River Trading Online Assessment" (Program / @programhelp, Mar 12 2026) · SWE/new-grad OA stage, N/A outcome
Link: https://medium.com/@programhelp/hrt-oa-4-question-full-ac-walkthrough-hudson-river-trading-online-assessment-7b4800ed02bf

Loop shape (this article = **only the online-assessment stage**): 4 coding questions, hard **70-minute** time limit, autograded. Author reports all 4 AC on first attempt. Framing: "none of these four questions are overly tricky" individually — the killer is the 70-minute clock + pressure, which is where otherwise-prepared candidates fail.

### Round — Online Assessment / coding (algorithms + DS) [LLD][Python]
- **Q1 (verbatim type): "Dice Score Calculation" — a "Classic Simulation Problem."**
  - Detail: conditional scoring from three dice results — identical (all three same), pair (two same), or all distinct. Warm-up; author solved in under 5 minutes.
  - Candidate approach / lesson: pure branch logic; bank the easy AC fast to buy time for later problems.
- **Q2 (verbatim type): "Consonant Shift Cipher" — "String Manipulation with Details."**
  - Constraint (verbatim): "O(len(memo)²) or better" time complexity required.
  - Constraint (verbatim): "Preserve original letter case (uppercase stays uppercase, lowercase stays lowercase)."
  - Follow-ups / pitfalls: handle uppercase and lowercase separately; correct **z→b loopback** logic (shifting past the last consonant wraps around).
  - Candidate approach / lesson: the "AC-killer" is the fiddly case/wrap handling, not the algorithm — read the constraints carefully before coding.
- **Q3 (verbatim type): "Maze with Portals" — "State Traversal & Path Validation."**
  - Detail: grid traversal where portals teleport you; must detect **infinite loops** and obstacles via visited-state tracking; core focus is portal mapping + position-revisitation detection.
  - Candidate approach / lesson: model state as (position [+ any portal state]); a visited set prevents infinite portal cycles. Standard BFS/DFS-with-visited pattern.
- **Q4 (verbatim type): "Maximum Embeddable Square Area" — "Binary Search Classic."**
  - Detail: binary-search-on-the-answer to find the largest valid square that fits within building heights. Author: under 10 minutes once you recognize the pattern.
  - Candidate approach / lesson: recognize "largest X that satisfies monotone predicate" → binary search on answer.
- **Overall lesson:** HRT's OA rewards fast pattern recognition (simulation, string edge-cases, BFS/DFS state, binary-search-on-answer) under severe time pressure. Bank warm-ups instantly; budget the bulk of 70 min for the string edge-cases and the traversal.

---

## Experience 2 — "How to Ace the Hudson River Trading Interview, Written by an Ex-Hudson River Trading Recruiter" (Marcus Palmer / useinterviewstudy, Jan 17 2024) · general SWE, guide (not a candidate account)
Link: https://useinterviewstudy.medium.com/how-to-ace-the-hudson-river-trading-interview-written-by-an-ex-hudson-river-trading-recruiter-f9590560adc1

Loop shape (as described by the ex-recruiter): multi-stage — (1) **coding test** (initial screen) → (2) **multiple technical rounds** on algorithms, data structures, problem-solving → (3) **behavioral** interview for culture fit. No round counts or onsite superday detail given. This is advice content, not a round-by-round experience, so treat the "questions" as representative prompts the recruiter cites, not a transcript.

### Round — Technical (algorithms / optimization) [LLD][SD]
- **Q (verbatim): "How do you approach optimizing an algorithm for high-frequency trading?"**
  - Candidate approach / lesson (per article): discuss methodology for improving efficiency and **reducing latency**; show you think about optimization, not just correctness.
- **Q (verbatim): "Describe a challenging coding problem you've solved."**
  - Candidate approach / lesson: have a concrete, deep technical story ready; emphasize problem-solving process.

### Round — Behavioral / culture fit [Behavioral]
- **Q (verbatim): "How do you handle working under pressure in fast-paced environments?"**
- **Q (verbatim): "Explain a concept in quantitative finance that you find intriguing."**
- **Q (verbatim): "What motivates you to work in algorithmic trading?"**
  - Candidate approach / lesson (per article): show cultural alignment with HRT values, critical thinking, and communication; pair technical proficiency with genuine motivation for algo trading.

_Caveat: recruiter/coaching content. The five questions above are the only verbatim items; no follow-ups, no C++/concurrency specifics, no outcome._

---

## Experience 3 — "Cracking the Hudson River Trading Interview: Common Questions and Suggested Answers" (T Z J Y / @tzjy, Sep 19 2024) · general SWE, guide (member-only/paywalled)
Link: https://medium.com/@tzjy/cracking-the-hudson-river-trading-interview-common-questions-and-suggested-answers-5be9e50078e2

Loop shape: not detailed (article is paywalled; content cuts off after the first question). Stated focus areas only: **"HRT places significant emphasis on programming proficiency, especially in languages like C++, Python, and Java"**, with emphasis on **"algorithms, data structures, and optimization."**

### Round — Coding (algorithms) [LLD][Python]
- **Q (verbatim): "Given an array of integers, find the subarray with the maximum sum."**
  - Candidate approach / lesson: Kadane's Algorithm (O(n) running max). This is the only concrete question extractable before the paywall.

_Caveat: thin and paywalled — no additional questions, no behavioral, no round structure, no outcome recoverable._

---

## Experience 4 — "Preparing for Quant Trading and Research Interviews … Jane Street (Step-by-Step)" (James Filch / worthfyiwebsite, Oct 29 2023) · HRT Algo-Dev / Quant Research OFFER (credential only)
Link: https://medium.com/@worthfyiwebsite/preparing-for-quant-trading-and-research-interviews-how-to-get-a-job-at-jane-street-step-by-step-c9b1c0f39af3

Loop shape: **none given for HRT.** The author states only: _"I landed Quant Trading and Research offers at Jane Street (Quant Trader), Citadel (Quant Trader) and HRT (Algo-Dev / Quant Research)."_ Every substantive detail in the article is Jane Street / general-quant. **No HRT-specific rounds, questions, follow-ups, or outcome detail.** Listed here only to record that an HRT "Algo-Dev / Quant Research" offer exists in a Medium author's history, and that HRT recruits into that combined title. No tags — no HRT content to tag.

---

## Adjacent context (NOT confirmed HRT — labeled, do not treat as HRT)

### Adjacent A — "My experience interviewing at a top HFT firm which trades >$1billion everyday" (Quant Prep, Feb 25 2024) · unnamed HFT firm, did NOT advance
Link: https://medium.com/@quant_prep/my-experience-interviewing-at-a-top-hft-firm-which-trades-1billion-everyday-3d93a0a596c8

**Firm NOT named. The take-home + IQ/quant test + assessment-centre-with-traders + brainteasers shape looks more like Optiver/IMC/DRW than HRT's pure-SWE live-coding loop — include with skepticism.** Recorded because it's the only Medium piece with verbatim order-lifecycle "system design" prompts an HRT-style SWE might also see.

Loop: **Stage 1** take-home — coding (1 hr, 2 Qs) + IQ & quantitative test (1 hr). **Stage 2** remote assessment centre (2.5 hrs) — proctored re-test (1 hr) + four 20-min interview rounds.

- Coding [LLD][Python]:
  - "Finds the index where the maximum value of the elements before the index is less than the minimum value of the elements after the index" (~LC medium)
  - "Given a list of integers, count the number of unique pairs in the list" (~LC medium)
  - "Find the longest increasing path in a matrix" (~LC hard, assessment-centre)
- Interview 1 — Trader, order-lifecycle system design [SD][LLD]:
  - "Why/How is an order created or cancelled?"
  - "How is an order managed internally in the trading system?"
  - "What are some constraints for different types of orders?"
  - "What are the possible end states of an order, how would you manage this?"
  - "How would you check the order status on the exchange?"
- Interview 2 — Trader, casual [Behavioral]: "What is the price of Bitcoin?" · "Can you name a few cryptocurrencies?" · "Why do you want to work in a trading firm?"
- Interview 3 — Trader, brainteasers [Behavioral]:
  - "Estimate how many McDonalds there are in the United States, walk me through your logic"
  - "Make me a market on the volume of the Earth — provide me with a 95% confidence interval"
  - "What is the probability of getting a straight in Poker?"
- Interview 4 — Management: candidate-asks-questions Q&A.
- Mental math: +, −, ×, ÷ over integers, fractions, decimals. IQ: pattern recognition, memory, processing speed, attention.
- Outcome: did **not** advance; self-diagnosis — weak assessment-centre mental math + coding; advice: build relevant personal projects.

### Adjacent B — "My HFT Interview Experience for an AI Researcher Intern role (On campus)" (Vexxter, Oct 14 2024) · unnamed HFT firm, SELECTED
Link: https://medium.com/@vexxter581/my-hft-interview-experience-on-campus-b715ede0d5e0

**Firm NOT named; role is AI Researcher Intern — not a typical HRT SWE/algo-dev loop.** Included only for the [AI] track angle.

- Round 1 — Technical (45 min) [AI]: ML fundamentals (RNNs, CNNs); explain a multi-agent-LLM quant stock-analysis project; **Transformer architecture "how it works from start to finish (thankfully no derivations were expected)"**; ML system design — stock-market prediction model for HFT with constraints/edge cases; sampling-bias conceptual question; probability puzzles on the binomial distribution.
- Round 2 — Techno-HR [AI]: RAG-agents ML system design; **"how we can reduce a LLM's hallucinations"**; culture chat.
- Outcome: selected (only candidate advanced of 4 shortlisted).

---

## Cross-track index

- **[LLD] / Algorithms & Data Structures** — HRT OA: dice simulation, consonant-shift cipher (case + z→b wrap, O(n²) bound), maze-with-portals BFS/DFS state, max-square binary-search-on-answer (Exp 1); Kadane max-subarray (Exp 3); index-split / unique-pairs / longest-increasing-path-in-matrix (Adjacent A). Strongest Medium signal for HRT.
- **[Python] / [C++]** — languages named as required ("C++, Python, Java") in Exp 2 & 3, but **no verbatim HRT C++ / concurrency / low-latency / memory question surfaced anywhere on Medium.** Coding artifacts are language-agnostic algo problems.
- **[SD] System design** — for HRT itself only the generic prompt "How do you approach optimizing an algorithm for high-frequency trading?" (Exp 2). Concrete order-lifecycle SD questions exist **only in the unnamed-HFT Adjacent A** (order create/cancel, internal order management, order end-states, exchange status) — use as directional, not confirmed-HRT.
- **[Behavioral]** — "work under pressure in fast-paced environments," "concept in quant finance you find intriguing," "what motivates you to work in algorithmic trading," "describe a challenging coding problem you've solved" (Exp 2); market-making / Fermi / poker-probability brainteasers (Adjacent A).
- **[AI]** — Transformers end-to-end, RNN/CNN fundamentals, ML system design for HFT prediction, RAG agents, LLM hallucination reduction (Adjacent B — unnamed firm).
- **[Concurrency]** — **not covered for HRT on Medium.** (Real HRT loops probe this heavily per Glassdoor/Blind; Medium is silent.)
- **[OS] / [Networks] / [DBMS] / [Infra] / [Auth] / [DevTools]** — **no HRT-specific Medium coverage found.** OS/low-latency and networks/market-data topics are known HRT areas but do not appear in any genuine Medium HRT write-up.

---

### Sources
- https://medium.com/@programhelp/hrt-oa-4-question-full-ac-walkthrough-hudson-river-trading-online-assessment-7b4800ed02bf
- https://useinterviewstudy.medium.com/how-to-ace-the-hudson-river-trading-interview-written-by-an-ex-hudson-river-trading-recruiter-f9590560adc1
- https://medium.com/@tzjy/cracking-the-hudson-river-trading-interview-common-questions-and-suggested-answers-5be9e50078e2
- https://medium.com/@worthfyiwebsite/preparing-for-quant-trading-and-research-interviews-how-to-get-a-job-at-jane-street-step-by-step-c9b1c0f39af3
- https://medium.com/@quant_prep/my-experience-interviewing-at-a-top-hft-firm-which-trades-1billion-everyday-3d93a0a596c8 (unnamed firm)
- https://medium.com/@vexxter581/my-hft-interview-experience-on-campus-b715ede0d5e0 (unnamed firm)
