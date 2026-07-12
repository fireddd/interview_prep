# IMC Trading — Interview Experiences (Medium deep-dive)

_Sourced exclusively from Medium interview write-ups. Round-by-round, verbatim where given, follow-ups, lessons, links. Track tags: [SD] [LLD] [Concurrency] [OS] [Networks] [DBMS] [AI] [Python] [Behavioral] [Infra] [Auth] [DevTools]._

## Coverage summary

**IMC has the thinnest genuine first-person Medium footprint of any major HFT/market-making firm.** After ~18 tool calls across ~9 distinct search angles (SWE, C++ developer, SDE, intern, campus/India, hardware/FPGA, Amsterdam/Sydney/Chicago, order-book/matching-engine, OA/CodeSignal), the honest finding is:

- **There is NO first-person "I interviewed for a software engineer role at IMC and here is my onsite loop" write-up on Medium.** The genuine SWE-relevant content that exists is essentially a single OA (online-assessment) walkthrough plus a couple of recruiter/aggregator guides and one anonymized (unconfirmed-IMC) HFT experience.
- The bulk of IMC's Medium presence is about the **IMC Prosperity trading *competition*** (a gamified algo-trading contest — David Teather, Martin Oravec, Shriyan Gosavi), which is **not an interview** and is excluded here.
- Substantive IMC interview coverage lives **off Medium** — Glassdoor (1000+ entries), Wall Street Oasis (~92 entries), Blind, LeetCode discuss, DEV.to, and IMC's own careers pages. Per the task's Medium-only constraint, those are noted but not mined.

**Genuine Medium articles mined for this doc: 4** (1 IMC-specific OA with real questions; 1 ex-recruiter guide, trader-leaning; 1 anonymized top-HFT experience, unconfirmed as IMC and trader-shaped; 1 quant-guide one-liner). Only **one** (the OA) contains concrete, IMC-attributed technical interview content.

**Tracks probed + strength:**
- **[LLD] / data-structure design** — one concrete IMC OA question (custom stack with batch deletion). *Weak-but-real.*
- **[SD] matching engine / trading-system design** — appears only in the *anonymized, unconfirmed-IMC* HFT write-up (trader loop). *Thin / unattributed.*
- **DP / algorithms (LeetCode medium–hard)** — one concrete IMC OA question (Relay Towers, convex-hull-trick DP). *Weak-but-real.*
- **[Concurrency] [OS] cache/memory, [C++]** — **NOT found in any IMC-attributed Medium source.** Widely reported on Glassdoor/Blind for IMC but absent from Medium. Do not treat as Medium-sourced.
- **[Behavioral]** — generic recruiter-guide framing only.

---

## Experience 1 — "IMC 2026 OA Two Questions Hardcore Speedrun! Slope Optimization DP + Batch Deletion Stack — All Cases Passed" (Interviewshow-Etesiselay, Jun 25 2026) · SWE new-grad/intern online assessment, all test cases passed

Link: https://medium.com/@interviewshow/imc-2026-oa-two-questions-hardcore-speedrun-74eae023b8df

**This is the only Medium article with concrete, IMC-attributed technical interview questions.** It covers the *online assessment* (first gate), not an onsite loop. Note: this is a solutions/speedrun-style post from an OA-prep account, so treat it as a genuine capture of the OA question shapes rather than a reflective candidate diary.

Loop shape (as described): **CodeSignal platform · 2 coding questions · medium-to-high difficulty**. Author reports finishing in ~35 minutes with time left to check edge cases. Framing: "quant giants like IMC … have very low tolerance for errors in OA — pass rate directly determines whether you get an Onsite," and question **repetition rate across cycles is "quite high"** (practice the original bank).

### Round — Online Assessment, Q1 "Relay Towers" [SD-adjacent] [Python] (algorithm optimization)
- Q (paraphrased from write-up; exact statement not block-quoted in source): Transmit data from headquarters at `x = 0` to a target office. Relay **towers** sit at various positions with various **heights**. As storm level `H` rises, every tower **below height `H`** becomes unusable. Transmission hops between usable towers are bounded by a `maxJump` distance, and each hop costs **energy = distance²**. Find the **maximum storm level `H`** you can still transmit under while staying within a `maxEnergy` budget.
  - Candidate approach / lesson: **Binary search on the answer `H`**, and for each candidate `H` run a **DP over reachable towers** whose transition (sum-of-squared-distance cost) is optimized with the **Convex Hull Trick / slope-optimization DP** to cut the transition from O(n) to O(1)/O(log n). Lesson stressed: you need the *math intuition* to recognize the squared-distance cost as a slope-optimizable transition — brute-force DP TLEs.

### Round — Online Assessment, Q2 "Stack Batch Removal" [LLD] (data-structure design)
- Q (paraphrased): Implement a **custom stack** supporting `push`, `pop`, **`remove_lower(value)`** (delete all elements strictly `< value`), and **`remove_upper(value)`** (delete all elements strictly `> value`). Output the stack state after each operation.
  - Candidate approach / lesson: Back the stack with a **doubly linked list** plus a **hash map keyed by value → node(s)** so batch deletions and per-element removal stay efficient (O(1) per element removed) instead of O(n) re-scans. Lesson: the grader has "strict requirements on time complexity and boundary handling" — naive `O(n)` filtering on every `remove_*` fails the large cases.

**Outcome:** all test cases passed (author is demonstrating a full-AC run).

---

## Experience 2 — "My experience interviewing at a top HFT firm which trades >$1billion everyday" (Quant Prep, Feb 25 2024) · anonymized firm — **NOT confirmed to be IMC** · trader-leaning loop, unsuccessful

Link: https://medium.com/@quant_prep/my-experience-interviewing-at-a-top-hft-firm-which-trades-1billion-everyday-3d93a0a596c8

**Attribution caveat:** the article never names the firm ("one of the top HFT firms which trades more than \$1 billion volume everyday"). It is included only because it repeatedly surfaces on IMC searches and the *format* (take-home coding + IQ, then an assessment centre with trader interviews and a system-design round) matches what IMC is reported to run. **Do not cite this as IMC.** The loop is **trader-shaped**, not a pure SWE loop.

Loop shape: **Stage 1 take-home (2h): 1h coding [2 LeetCode-medium] + 1h IQ/quant (mental math + pattern recognition). → Stage 2 assessment centre (~2.5h): 1h proctored re-test (mental math + coding), then 4 × ~20-min rounds.**

### Round — Take-home coding [Python] [algorithms]
- Q: two algorithm questions, roughly LeetCode-medium.
- Proctored re-test coding Q (verbatim as quoted): **"Find the longest increasing path in a matrix (~Leetcode hard)."**
  - Lesson: author says they underperformed on the *timed* mental-math + coding under pressure — the bar is speed + accuracy, not just correctness.

### Round — Trader Interview 1 — system/trading-system design [SD]
- Q (paraphrased): design a **trading system** — order creation/cancellation, internal order management, constraints, end states, and checking exchange status.

### Round — Trader Interview 2 — markets/interest [Behavioral]
- Bitcoin/crypto pricing chat, motivation for trading.

### Round — Trader Interview 3 — brainteasers/estimation [Behavioral-quant]
- Fermi/market-sizing (e.g. "how many McDonald's", pricing the volume of the Earth) and **poker probability** questions.

### Round — Management interview [Behavioral]
- Candidate Q&A / fit.

**Outcome:** Unsuccessful; author attributes it to the timed mental-math and coding assessments.

---

## Experience 3 — "How to Ace the IMC Trading Interview, Written by an Ex-IMC Trading Recruiter" (Marcus Palmer, Jan 17 2024) · recruiter guide (NOT first-person candidate), trader-leaning

Link: https://useinterviewstudy.medium.com/how-to-ace-the-imc-trading-interview-written-by-an-ex-imc-trading-recruiter-872865fdd679

**Not an interview experience** — an ex-recruiter's prep guide, and it does **not separate trader vs. software-engineer** tracks. Included for the genuine IMC-attributed process framing; technical depth is minimal.

Loop shape (as stated): **technical assessment (algorithms + coding proficiency) → multiple rounds mixing technical + behavioral.** Evaluation axes: technical expertise, problem-solving, cultural fit, analytical thinking, adaptability, communication.

### Round — Behavioral / motivation [Behavioral]
- Sample questions listed (all trading-flavored, quoted where source gave full text):
  - "How do you approach a new algorithmic challenge in trading?"
  - "Describe a time when you had to adapt quickly to a change in [the] market…"
  - "How do you ensure the accuracy and efficiency of your trading algorit[hms]…"
  - "What motivates you to work in proprietary trading?"
  - Lesson: no SWE-specific coding/LLD/SD detail is provided; useful only for behavioral framing.

---

## Experience 4 — "Quant/Finance Interview Guide for Students" (Chandini Jain, auquan, Oct 14 2017) · multi-firm guide, one IMC line

Link: https://medium.com/auquan/quant-finance-interview-guide-for-students-8843a99ace6d

**A single IMC-specific data point** in an otherwise multi-firm guide.

### Round — Initial screening test [Behavioral-quant / aptitude]
- Q (verbatim): **"IMC: 18 mins, 24 questions math/reasoning/pattern matching MCQ test to test your logical thinking."**
  - Note: this is the *aptitude/logic* screen (the task explicitly scopes that out as the "trader aptitude test"), but it is the front gate that also precedes some technical/SWE pipelines, so it's recorded for completeness. No further IMC rounds detailed.

---

## What is NOT on Medium for IMC (honest gaps)

- **No first-person IMC software-engineer onsite loop** (no round-by-round "here's my IMC SWE onsite").
- **No IMC-attributed [Concurrency] / [OS cache-memory] / [C++] deep-dive** on Medium — despite these being commonly reported for IMC elsewhere (Glassdoor/Blind: `virtual` dispatch/vtables, cache lines & false sharing, `std::vector` internals, lock-free/atomics, order-book data-structure choice). Treat those as **off-Medium** and unverified here.
- **No IMC hardware/FPGA interview write-up** on Medium (only generic "why HFT uses FPGA" explainers, none interview-based).
- **No campus/India IMC SWE experience** on Medium (IMC's own careers pages describe "2 technical + 1 behavioral + 30-min trader shadowing," but that is IMC marketing copy, not a candidate's Medium account).
- The recurring **"IMC Prosperity"** Medium posts are the trading *competition*, not interviews — excluded.

---

## Cross-track index

- **[LLD]** — Custom stack with `remove_lower` / `remove_upper` batch deletion, backed by doubly-linked-list + hash map for O(1) removals (Exp 1, IMC OA Q2).
- **[SD]** — "Design a trading system" (order create/cancel, order management, constraints, end states, exchange-status checks) — Exp 2 only, and firm is **unconfirmed as IMC**; also a relay-network transmission-optimization framing in Exp 1 Q1.
- **DP / algorithms [Python]** — Relay Towers: binary-search-on-answer + convex-hull-trick slope-optimization DP (Exp 1 Q1); "longest increasing path in a matrix" LeetCode-hard (Exp 2); two LeetCode-medium take-homes (Exp 2).
- **[Behavioral]** — motivation/adaptability/"why prop trading" (Exp 3); markets/crypto + Fermi estimation + poker-probability brainteasers (Exp 2); 18-min/24-Q logic MCQ aptitude screen (Exp 4).
- **[Concurrency] [OS] [Networks] [DBMS] [AI] [Infra] [Auth] [DevTools]** — **no genuine IMC-attributed Medium coverage found.**
