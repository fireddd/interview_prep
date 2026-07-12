# Optiver — Interview Experiences (Medium deep-dive)

_Sourced exclusively from Medium interview write-ups. Round-by-round, verbatim where given, follow-ups, lessons, links. Track tags: [SD] [LLD] [Concurrency] [OS] [Networks] [DBMS] [AI] [Python] [Behavioral] [Infra] [Auth] [DevTools]._

## Coverage summary

- **Scope:** This document covers Optiver's **software-engineer / SDE / low-latency-developer** track, NOT the pure trader aptitude (SHL / Zap / "80-in-8" / mental-math) funnel. Where a post blends both tracks, only the software parts are mined; trader-only posts are noted and excluded from the round detail.
- **Medium richness for Optiver: MODERATE, and heavily India-campus-CDC weighted.** 8 software-track write-ups were mined (plus 1 trader-adjacent profile noted for context). The bulk are IIT campus-drive ("CDC") intern posts from 2023–2025, which are detailed on the *online-assessment funnel* but comparatively **thin on the on-site technical rounds** — several authors give paraphrased (not verbatim) questions, and one interview round is essentially undescribed.
- **NDA / thin-area honesty:** No Optiver author in this set signed or cited an explicit NDA, but the *effect* is similar — the richest on-site question (the "implement a class to manage trade products" round and the trading-system design round) is consistently **paraphrased, never quoted verbatim**, and the "output-of-a-class → guess what it is (LRU)" question is described but the code itself is not reproduced. The 2026 SDE post (Program) is the single most detailed on-site account but is quant/markets-flavored (Greeks, Black-Scholes, Fermi) rather than low-latency-C++-flavored. **True low-latency / lock-free / cache-line / memory-model questions are essentially ABSENT from Medium** for Optiver's SWE loop — the closest is repeated emphasis on OS / computer-architecture / networks core CS and "classical LRU," not hardware micro-optimization. Treat any low-latency depth as an inference gap, not a documented fact.
- **Tracks probed + strength:**
  - **[LLD] strong** — recurring: implement a class (trade-product manager, supermarket checkout, lion exhibition), LRU cache/stack from scratch, "guess the class from its code."
  - **[SD] strong-ish** — recurring trading-system design (Frankfurt exchange from Amsterdam; automatic order-placement / market-making logic; scale + latency follow-ups), but answers paraphrased.
  - **[OS] medium** — repeatedly named as a focus (OS, computer architecture, networks core CS) but rarely with a specific quoted question.
  - **[Concurrency] medium** — multithreading is introduced *as a mid-interview constraint* ("now make it thread-safe") and one round hands templates "to implement as if executed by threads"; no lock-free/memory-model depth quoted.
  - **[Networks] medium**, **[DBMS] light** — both appear inside the Frankfurt-exchange design (latency, bandwidth, DB).
  - **[Python] light** — allowed language on OA; pandas/vectorization appears in the 2026 project deep-dive; one candidate asked to switch to pseudo-C++.
  - **[Behavioral] strong** — "Why Optiver?", conflict story, "what should a new grad prepare?" recur.
  - **[AI] none**, **[Infra] light** (hardware/config inside SD), **[Auth]/[DevTools] none.**
- **Articles mined: 8 software-track + 1 trader-adjacent (noted).**

---

## Experience 1 — "Optiver SDE Interview Experience 2026 | 3 Rounds" (Program / @yourhome1106, Feb 23 2026) · New-grad Software Engineer (author: NYU Master's, 5+ yrs Amazon), outcome not explicitly stated (positive tone)
Link: https://medium.com/@yourhome1106/optiver-sde-interview-experience-2026-3-rounds-6c3b6f85976c
Loop shape: 3 on-site/virtual technical+behavioral rounds (R1 project deep-dive + light quant, 45 min; R2 trading-system design + Fermi + math derivation, 60 min; R3 behavioral/culture, 45 min). Most detailed on-site account in this set — but markets/quant-flavored, not low-latency-C++-flavored.

### Round 1 — Project deep-dive + system-scaling + basic quant [SD][Python][Behavioral]
- Q (verbatim): "How would you optimize the system if the data volume doubles?"
- Q (verbatim): "What modifications would you make if the latency requirement drops from seconds to milliseconds?"
- Q (paraphrased): explain a trading algorithm in non-technical terms.
- Q (verbatim): "If a Call option has a Delta of 0.5, how much would the option price rise if the underlying stock price increases by 1 cent?"
  - Candidate approach: walked through an internship trading-signal backtesting system (data pipeline, signal generation, P&L module, layered architecture, reproducibility). For scaling/latency proposed **vectorization, reducing unnecessary DataFrame copies, accelerating hot functions with C++ extensions, and parallel processing of historical data.** Used a milk-tea-shop dynamic-pricing analogy for the non-technical explanation; answered the Delta question with proportional logic (0.5 cent) rather than a formula.
  - Lesson: technology choice matters less than solving the real problem; avoid jargon; clarity beats mathematical complexity.

### Round 2 — Trading-system design + Fermi estimation + math derivation [SD][LLD][Python]
- Q (verbatim): "Suppose an asset is currently quoted at $40,000. As a system developer, how would you design an automatic order placement logic? How would your system respond to a sudden large sell-off?"
- Q (verbatim): "Estimate the number of milk tea shops in Shanghai."
- Q (paraphrased): implement the Black-Scholes pricing model from scratch, then re-derive it using a binomial-tree method.
  - Candidate approach: for the quoting engine covered **bid/ask spread dynamics, inventory risk, position limits**, and how spreads widen/narrow with order flow and how the system throttles on a sell-off. Structured the Fermi estimate around population × consumption frequency × service radius. Derived the closed form, then the binomial approach; got a hint about **Ito's lemma**; admitted a partial struggle but recovered.
  - Lesson: understanding price formation, risk control, and volatility response beats having a trader background; derivation ability > memorization.

### Round 3 — Behavioral / culture fit [Behavioral]
- Q (verbatim): "Why Optiver?"
- Q (paraphrased): describe a work conflict.
- Q (verbatim): "What should a new graduate focus on preparing before joining Optiver?"
  - Candidate approach: cited Optiver's Asia-Pacific market-making expansion, tech-driven culture, engineering efficiency; used a Context→Action→Outcome frame for a PM-disagreement story resolved via backtesting (~15% improvement).
  - Interviewer's parting advice (verbatim): "Don't waste time on fancy models; instead, practice mental arithmetic, logical reasoning, and game theory thinking."
  - Lesson: generic praise fails; research firm-specific strategy; trading firms prize speed, accuracy and decision stability over sophisticated modeling.

---

## Experience 2 — "My CDC intern story, a sLow prep event" (Roopak Priydarshi / @priydarshiroopak, Jan 23 2024) · Software Engineering Internship (8-week Amsterdam), outcome: OFFER
Link: https://medium.com/@priydarshiroopak/my-cdc-intern-story-a-slow-prep-event-3a7482da0cb5
Loop shape: OA funnel (cognitive games + 20-in-20 CS MCQs + personality) → HackerRank coding (3 Q / 90 min) → SHL verbal (non-evaluative) → 3 final rounds (System Design, Coding/OOP, HR).

### Round 0 — Preliminary online assessment [OS][Behavioral]
- Format: nine short cognitive games (~60 min) + personality questionnaire (non-evaluative) + CS-fundamentals section "20 questions to be answered in 20 minutes," described as "easy DSA simulation and systems-based questions." Qualified.

### Round 0.5 — HackerRank coding [LLD]
- Three questions in 90 min, "fairly easy… implementation-based… did not require much algorithmic knowledge," long evolving problem statements needing "basic data structures." Solved one fully, one partially. Followed by non-evaluative SHL verbal reasoning.

### Final Round 1 — System Design [SD][Networks][DBMS][Infra]
- Q (paraphrased): "Design a system for the Frankfurt exchange for a trading company based in Amsterdam."
  - Candidate approach: a "simple approach with a Frankfurt database and two APIs."
  - Follow-ups: hardware requirements, decision rationale, system configuration, **network latency, bandwidth, cost, UI** considerations. Focus areas were Computer Networks + DBMS.
  - Lesson/outcome: interviewer satisfied despite a brief internet disconnection.

### Final Round 2 — Coding / OOP implementation, with a mid-interview concurrency twist [LLD][Concurrency][OS]
- Q (paraphrased): "Implement a class to manage trade products with properties and parameters" — open-ended, implement functions using self-selected data structures.
  - Candidate approach: started with STL maps.
  - Follow-up / constraint introduced mid-interview: **multithreading requirements** → adapt for "thread safety and optimization."
  - Topics: data structures, implementation, OOPs, OS. ~30 min. Candidate asked to write **pseudo-C++ instead of Python**; interviewer accommodated.
  - Lesson: candidate later realized they skipped an `empty()` check, but the interviewer "acknowledged our solution."

### Final Round 3 — HR [Behavioral]
- Background, career goals, contributions. When asked why intern at Optiver, answered authentically (interest in "experiencing Amsterdam's biking culture"). Authenticity valued.
- Meta-lesson: expected "tough DSA questions"; surprised by focus on **System Design, clean implementation, and core CS** instead.

---

## Experience 3 — "Optiver software engineer test-2024" (Lazy Hustler / noinsights, Sep 6 2023) · New-grad Software Engineer OA, outcome: partial (Q1 95%, Q2 50%)
Link: https://noinsights.medium.com/optiver-software-engineer-test-2024-c51cb8c14d61
Loop shape: OA only — three components (Online Coding Test on HackerRank; Coding Knowledge Test = 20 MCQs on DS & CS fundamentals; Zap-N cognitive games). Coding = 2 questions, C++/Python/Java, ~2 hours. This is the best verbatim source for the OA coding problems.

### OA — Coding problem 1: "Supermarket Checkout" (event-driven simulation) [LLD]
- Task: track customers across numbered checkout lines; handle customer entry, basket modifications, item processing; implement methods `OnCustomerEnter`, `OnBasketChange`, `OnlineService`, `OnLinesService`, and notify exits via `OnCustomerExit`.
- Rules (verbatim): "A customer cannot switch lines before exit once they join a given checkout line" and "lines with smaller IDs are closer to the exit."
- Outcome: 95% of test cases passed.

### OA — Coding problem 2: "Lion Exhibition" (data structure + scheduling) [LLD]
- Task (verbatim core): "return a list of our lions in the room that are at least as big as the biggest lion from competing teams." Manage lion entry/exit timing, compare heights against unknown competitors, return results alphabetically sorted.
- Outcome: 50% of test cases passed.
- Lesson: problems demanded significant time to parse the specs; heavy on data-structure selection, state tracking, comparative sorting — not classic algorithm tricks.

---

## Experience 4 — "What I learnt after interviewing at Optiver" (Arpit Jain / @arpitjay099, Mar 7 2017) · Software Developer (on-site Amsterdam), outcome: REJECTED (panel split 2 yes / 1 strong yes / 2 no / 1 strong no)
Link: https://medium.com/@arpitjay099/what-i-learnt-after-interviewing-at-optiver-38f942d202ef
Loop shape: HackerRank OA (150 min) → telephonic HR → on-site day (code-review technical, system-design, plus behavioral/profile lunches). Oldest post; light on verbatim questions.

### Round 1 — HackerRank OA [LLD][OS]
- 3–4 MCQs + 1–2 multi-select + 3 programming problems (easy/medium/hard), 150 min. Scored 154/180 (passed 13/16 hard-problem test cases).
- Lesson (verbatim): "Finish the easy and medium level questions first, as the hard one is pretty hard."

### Round 2 — Telephonic HR [Behavioral]
- Focus: "understand what market makers do, and have a good discussion with the recruiter"; work-life balance, learning, expectations. (Author skipped the technical phone round due to strong OA.)

### Round 3 — On-site technical: code review [LLD]
- Grilled on data-structure choices, corner cases, and algorithm reasoning behind the submitted solutions.

### Round 4 — On-site system design [SD]
- Q (paraphrased): "Design the core components around Optiver's primary business (market making)."

### Rounds 5–7 — Behavioral / profile (incl. lunch) [Behavioral]
- Culture fit, background, derivatives knowledge, role-expectations alignment.
- Lesson: author didn't thoroughly review the OA performance report before the on-site — a strategic mistake (interviewers probe the exact spots you lost points).

---

## Experience 5 — "Beyond Resumes and Rejections" (Devansh Ladha / @devanshladha.dl, Apr 7 2025) · applied both Tech (SWE) and Quant, outcome: passed tech cognitive; FAILED to advance past the System Design round in the tech loop
Link: https://medium.com/@devanshladha.dl/beyond-resumes-and-rejections-c8378dbf48f3
Loop shape: cognitive assessment (both tracks) → technical (LRU) → interview day of 3 rounds (HR, System Design, [3rd not reached]).

### Round 1 — Cognitive assessment [OS]
- Passed the tech-track cognitive test; failed the quant-track cognitive assessment.

### Round 2 — Technical: LRU [LLD]
- Q (paraphrased): "recognize the structure based on some lines of code" — it was an **LRU stack/cache**. Then implement it.
  - Candidate approach: implemented with **maps in C++**, then optimized with a **linked-list** approach.
  - Lesson (verbatim intent): "memorized the code for LRU stack just a day before the Optiver round" after comparing prep with friends — LRU is a near-guaranteed Optiver item; know the *classical* implementation cold.

### Interview Day — 3 rounds (~5:30 PM start) [Behavioral][SD]
- Round 1 (30–40 min): HR — strengths, weaknesses, life goals, role models.
- Round 2 (30–40 min): **System Design** — author struggled and did NOT advance.
- Round 3: not reached.
- Lesson: System Design is the make-or-break gate in the Optiver SWE loop; DSA alone is insufficient.

---

## Experience 6 — "The Grind to Internship" (Abhijeet Singh / @Abhijeet_13, Dec 19 2023) · Software Engineering Internship, outcome: NO OFFER
Link: https://medium.com/@Abhijeet_13/the-grind-to-internship-2722f527a560
Loop shape: two-round OA (cognitive+MCQ funnel, then 90-min coding + comprehension) → 45-min technical interview. 12 shortlisted for interviews.

### Round 1 — OA funnel [OS][Behavioral]
- 20 CS-fundamentals questions; nine games testing reflexes and memory; personality questionnaire (non-selective).

### Round 2 — Coding + comprehension [LLD]
- 90-min coding test, 3 problems: a **topological-sort** problem (7/8 test cases), plus two implementation-heavy problems with lengthy statements (partial passes). Then a 30-question comprehension section in 19 minutes.

### Interview Round (45 min) — threaded template implementation [LLD][Concurrency]
- Q (paraphrased): interviewer provided "a HackerRank link containing templates of several functions" to **implement as if executed by threads**, followed by a discussion of the code's shortcomings and improvements.
  - No verbatim questions or system-design detail given (thin area).

---

## Experience 7 — "CDC Story — No Rocket Science, Just Simple Stuff" (Harshit Singh, IIT KGP, ~Jul 2024) · applied Software AND Quant, outcome: did NOT advance past round 2 in either track
Link: https://medium.com/@harshitofficial99987/cdc-story-no-rocket-science-just-simple-stuff-2325dea9f7e2
Loop shape: multi-round campus drive; software round 2 was a coding/LLD "guess the class" task. Optiver ran early ("multiple rounds before other companies").

### Software Round 2 — "guess the class from its code" [LLD]
- Q (verbatim): "Shown the output of class and asked to guess what it was. It contained the code for LRU cache."
  - Candidate approach: tried to guess without foundational knowledge; couldn't identify LRU without hints → didn't advance.
  - Lesson: Optiver expects you to *recognize the classic LRU cache pattern on sight*.

### Quant Round 2 ("GD") — guesstimates + probability [Behavioral]
- "A few guesstimates and probability problems"; poor performance on guesstimates ended the quant track. (Included for context; quant-flavored.)
- Meta-note: author says Optiver prioritized "cognitive skills and fast mental math."

---

## Experience 8 — "My low latency CDC story" (Arudeep Kumar, 3rd-yr CSE, Nov 12 2024) · Software Engineer (CDC day-0), outcome: NOT SELECTED
Link: https://medium.com/@arudeep2005/my-cdc-story-67de45b5467b
Loop shape: a single round originally scheduled as Group Discussion, converted to a technical interview. Thin on specifics but pointed on Optiver's philosophy.

### Round — technical (ex-"GD") [LLD][OS]
- Q (paraphrased, "asked indirectly"): implement an **LRU cache**.
  - Candidate approach: implemented LRU with a **deque** — "was giving correct outputs, but was not efficient." Interviewer appeared "all the time unsatisfied" and expected "a classical solution of LRU" (i.e., hashmap + doubly-linked list, O(1)).
  - Author's takeaway (verbatim): "Optiver doesn't check those CP skills, rather it focuses on your implementation skills and core knowledge of cs subjects like os, comp. Arch, networks, etc." → "Focus on core CS skills."
- Note: despite the "low latency" title, NO verbatim low-latency / lock-free / cache-line / memory-model content is present — the title refers to the campus track name, not the question depth (thin area, honesty flag).

---

## Adjacent / out-of-scope (trader track, noted not mined)

- **"Beyond The Semesters Ep.7: Soumitra Agarwal, Optiver"** (Coding Club IIT Guwahati) — Derivatives **Trader** hire (2018). Process: stock-price-prediction online challenge → mental-math test → Skype puzzle round (give confidence bounds at 50/90/100%) → Mumbai in-person puzzles. No coding/SWE rounds. Trader funnel — excluded from software round detail. Link: https://codingclubiitg.medium.com/beyond-the-semesters-episode-7-soumitra-agarwal-optiver-84941c93025b
- **"Optiver SHL G+/Quantitative assessment — Graduate Quantitative Trader (Sydney)"** (Little Dino, 2022) — the SHL/G+ trader aptitude test (explicitly the aptitude funnel the task excludes). Recommends basic Python (list comprehension, NumPy, pandas) and pandas-on-CSV for the data section. Not a SWE loop. Link: https://medium.com/@24littledino/optiver-shl-g-quantitative-assessment-graduate-quantitative-trader-sydney-9997da4a9b1c

---

## Cross-track index

- **[LLD]** — Implement a class to manage trade products with self-chosen data structures, then made thread-safe mid-interview (Exp 2); Supermarket-Checkout event simulation + Lion-Exhibition problem (Exp 3); "guess the class from its code" = LRU cache (Exp 7); LRU stack/cache recognize-then-implement, maps→linked-list (Exp 5); LRU with deque, interviewer wanted the *classical* hashmap+DLL O(1) (Exp 8); code-review grilling on DS choices & corner cases (Exp 4); topological-sort + 2 implementation problems, and a threaded-template implementation (Exp 6); design automatic order-placement logic (Exp 1). **Strongest, most reliable track. LRU cache and "implement a heavy class" are near-certain.**
- **[SD]** — Design a system for the Frankfurt exchange from Amsterdam, with hardware/latency/bandwidth/cost/UI follow-ups (Exp 2); design core market-making components (Exp 4); automatic order-placement + sell-off response for a $40k asset (Exp 1); a System-Design round that gated out the candidate (Exp 5). **Strong recurrence; answers usually paraphrased, and it's a common elimination gate.**
- **[Concurrency]** — "Now make it thread-safe / optimize" added mid-interview to a class-implementation (Exp 2); implement function templates "as if executed by threads" (Exp 6). No lock-free / memory-model / atomics depth surfaced (gap).
- **[OS]** — Repeatedly named as core focus: "os, comp. arch, networks" (Exp 8, Exp 2); 20-in-20 / 20-MCQ CS-fundamentals sections (Exp 2, 3, 6); OA MCQs (Exp 4). Medium strength but rarely a specific quoted question.
- **[Networks]** — Latency, bandwidth, config inside the Frankfurt-exchange design (Exp 2); named core CS (Exp 8).
- **[DBMS]** — "Frankfurt database + two APIs" design; DBMS named as a focus (Exp 2).
- **[Python]** — Allowed OA language (Exp 1, 3, 4); pandas/vectorization/DataFrame-copy reduction in the project deep-dive (Exp 1); candidate asked to switch from Python to pseudo-C++ (Exp 2). Light.
- **[Behavioral]** — "Why Optiver?" (Exp 1, 4); conflict story + "what should a new grad prepare?" (Exp 1); strengths/weaknesses/life goals/role models (Exp 5); authenticity-valued HR chat (Exp 2); market-maker discussion with recruiter (Exp 4). Strong.
- **[Infra]** — Hardware requirements / system configuration inside SD rounds (Exp 2, 4). Light.
- **[AI]** — None.
- **[Auth]** — None.
- **[DevTools]** — None.

### Honesty / gap notes
- **No verbatim low-latency-C++ questions exist in this Medium set.** Cache-friendliness, lock-free structures, `std::memory_order`, false sharing, NUMA, kernel-bypass — none are quoted for Optiver's SWE loop. The signal is instead: know classical DS/algo implementations cold (esp. **LRU with hashmap+DLL**), be strong on **core OS / computer architecture / networks**, and be able to design a **trading/exchange system** with sensible latency/hardware trade-offs.
- **Order-book / matching-engine implementation is NOT documented** as an actual Optiver SWE question in any mined post (it appears only in generic "quant dev prep" articles, which were excluded as non-experiences). The closest real asks are market-making order-placement *design* (Exp 1) and the trade-product *class* (Exp 2).
- **On-site rounds are consistently paraphrased, not quoted** — the deepest verbatim material is from the OA (Exp 3) and the 2026 markets-flavored loop (Exp 1). Campus-CDC posts (Exp 6, 7, 8) are especially thin on the interview round itself.
