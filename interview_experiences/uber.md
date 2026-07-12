# Uber — Interview Experiences (Medium deep-dive)

_Sourced exclusively from Medium interview write-ups (2021–2026). Round-by-round, with verbatim questions where the author gave them, the follow-ups, the candidate's approach/lesson, and links. Track tags: [SD] [LLD] [Concurrency] [OS] [Networks] [DBMS] [AI] [Python] [Behavioral] [Infra] [Auth] [DevTools]._

## Coverage summary

**22 Medium articles mined** (one Staff-ML article was paywalled and excluded). Roles span New Grad / SWE-I / SDE-1 → SDE-2 / SWE-II / L4 → SSE / L5A, plus Data Scientist and (paywalled) Staff ML. Outcomes are a healthy mix of offers and rejects, so the failure modes are unusually well documented.

**What Uber's Medium write-ups reveal it probes, and how strongly:**

- **[LLD] / Machine Coding — VERY STRONG and distinctive.** This is the round Uber is famous for on Medium and the one that sinks the most candidates. It is a dedicated 60-min "Depth in Specialization" / "Machine Coding" round demanding *runnable* code with real class design (SRP, Strategy, Singleton), not pseudocode. Repeated verbatim prompts: Google Sheets/Excel, Parking Lot, Car Showroom, Splitwise, Train–Platform scheduler, directory/file-system, in-memory cache (Redis-like), employee–manager API. Time management is the #1 killer here — many solve the design discussion but run out of time before code compiles/passes.
- **[SD] System Design — STRONG for SDE-2 and up (often a Bar Raiser).** Verbatim: real-time surge pricing engine, Uber Eats homepage, e-commerce browse backend, Google Calendar, collaborative calendar, file storage/backup, message-search-by-word, Booking.com/Airbnb. Follow-up pressure on failure modes, cross-region/regulatory edge cases, and eviction strategies is where Senior candidates are separated.
- **DSA coding — STRONG, and graph-heavy.** Multi-source BFS→Dijkstra, DSU/union-find (Number of Islands II, connect-all-servers, carpool logs), sliding window / monotonic deque, binary search, heaps, DP (Optimal BST, double knapsack). Uber consistently wants the *optimized* solution, not just a working one, and grades thought-process aloud.
- **[Behavioral] — STRONG, always present.** A dedicated "Collaboration & Leadership" / Hiring-Manager round mixing STAR behavioral (conflict, ownership, production incidents) with a deep cross-examination of your past projects/design decisions. Explicitly mapped to Uber's cultural values.
- **[Concurrency] — present but THIN in dedicated form.** Concurrency shows up implicitly (thread-safety in cache/LLD, the folklore "Democrats/Republicans Uber-ride" barrier problem) but no Medium author described a standalone concurrency round for Uber. Coverage is weak — treat as secondary.
- **[AI] — STRONG but only on the DS/ML track.** Data Scientist / ML loops hit ML system design (UberEats case studies), ML fundamentals (backprop, bias-variance, precision/recall, graph ML, embeddings, loss functions), and stats/hypothesis-testing coding.
- **[Python] — incidental.** Language is candidate's choice (Java/JS/C++ all seen); no Python-specific round.
- **[DBMS] — incidental**, folded into SD rounds (SQL vs NoSQL, partitioning, replication, consistency-vs-latency). **[OS] / [Networks] / [Auth] / [Infra] / [DevTools] — essentially absent** from Uber Medium write-ups as standalone rounds.

**Loop shape (typical):** Online Assessment (CodeSignal/HackerRank, 3–4 Qs) → 1 eliminatory phone/coding screen → 3–4 onsite rounds (DSA, LLD/Machine-Coding, System Design, Behavioral/HM) → team matching. SDE-1/New-Grad often collapses SD into another coding/LLD round; SDE-2+ adds a Bar Raiser SD round.

---

## Experience 1 — "My Interview Experience at Uber [L5A Offer — Sr. Software Engineer]" (Rajat Goyal, May 2024) · L5A / Sr SWE, OFFER
Link: https://medium.com/@rajatgoyal715/my-interview-experience-at-uber-l5a-offer-sr-software-engineer-c8f9fc8451b7
Loop shape: 5 rounds — Coding BPS (elim) → DSA → Depth in Specialization (LLD) → Design & Architecture (SD) → Collaboration/Leadership (behavioral + design review)

### Round 1 — Coding BPS / elimination [DSA]
- One LeetCode-Medium coding problem (not named). Graded on DSA correctness plus code quality, modular structure, naming conventions.
  - Note: passing this eliminatory round triggered scheduling of the remaining 4 rounds regardless of later performance.

### Round 2 — Algorithms & Data Structures [DSA]
- Three problems: (1) a Dynamic Programming problem (LeetCode Medium), (2) a follow-up to it, (3) a third problem explained verbally only, no implementation. 50 min coding.
  - Candidate approach: solved the first two in ~15 min each.

### Round 3 — Depth in Specialization [LLD]
- Not algorithm-heavy; production-code-quality round. Emphasis on "creating different classes for different responsibilities following SRP," OOD, naming, readability.
  - Candidate approach: implemented multiple classes/methods around the core problem; last 10 min Q&A.

### Round 4 — Design & Architecture [SD] [DBMS]
- Greenfield system-design problem. Flow expected: requirement clarification → resource estimation → high-level design → low-level design (API + database) → bottleneck identification and scaling.
  - Lesson: "capabilities as a Sr. Software Engineer are tested" here.

### Round 5 — Collaboration, Leadership & Architecture Review [Behavioral] [SD]
- Manager-led, 75 min. First 45 min: "projects I have worked on previously, the design decisions I took there, what the learnings were." Final 30 min: leadership challenges, conflict resolution, team collaboration, cultural fit. No new technical problem.
- Prep cited: Blind 75 / Grind75; Grokking, codeKarle, ByteByteGo, TechDummies, system-design-primer.

---

## Experience 2 — "I Failed Uber's System Design Interview Last Month. Here's Every Question They Asked." (Emily, Feb 2026) · Senior SDE, REJECT
Link: https://medium.com/@emilyhustlenyc/i-failed-ubers-system-design-interview-last-month-here-s-every-question-they-asked-bdaf1bd6e64b
Loop shape: 4–5 round onsite over two days; article details the System Design + Behavioral rounds. Committee reject.

### Round — System Design [SD] [Infra] [DBMS]
- Q (verbatim): _"We need a system that can calculate dynamic pricing for every hexagonal zone in a city in near real-time…"_ — i.e. design a real-time **surge pricing engine**: millions of GPS pings/sec, supply-vs-demand per zone, output a multiplier every 30s.
  - Candidate approach (strong start): clarified functional + non-functional reqs (P99 < 5s, 99.99% uptime, fallback to 1.0x on failure). Architecture used Uber's **H3 hex indexing at resolution 7**; pipeline GPS pings → H3 hex mapper → supply/demand counters → surge calculator (Apache Flink) → Redis cache → pricing output.
  - Follow-up 1: _"How does the Surge Calculator compute the multiplier?"_ → proposed `surge_multiplier = max(1.0, demand_count / (supply_count * target_ratio))`, plus neighbor blending, historical baselines, external signals. Interviewer satisfied.
  - Follow-up 2: _"What happens if the Flink job crashes?"_ → TTL cache fallback, dead-letter queues, circuit breaker. OK.
  - Follow-up 3 (the killer): _"How do you handle surge pricing across city boundaries where hexagonal zones overlap different regulatory regions?"_ → **candidate froze**, gave vague "config per city." Interviewer pushed: _"But your Flink job is global. How does it know which rules per hex?"_ Candidate stumbled — the turning point.
  - Technique that helped: walked a rider's journey through the diagram to turn a static drawing into a "living system."

### Round — Behavioral [Behavioral]
- Q (verbatim): _"Tell me about a time you disagreed with a technical decision?"_ Story: advocated event-driven (Kafka) over polling notifications. Used STAR-L; strong. Lesson: "Data wins arguments, not opinions."

- Committee feedback (verbatim): _"Strong system design fundamentals, but insufficient depth in cross-region system complexity and edge case handling."_ Root cause: mastered the happy path, under-prepared multi-region/regulatory edge cases. Lessons: ask about failure modes (signals seniority), read Uber's eng blog (H3, Ringpop, Schemaless), prepare for follow-up pressure not just the initial design.

---

## Experience 3 — "Uber Interview Experience L4 (SDE2-Backend) | December 2024" (Laxman Kumar Meghwal, Jan 2025) · L4 / SDE-2 Backend, REJECT
Link: https://medium.com/@laxmankumarmegwal/uber-interview-experience-l4-sde2-backend-december-2024-da0f059c230e
Loop shape: 6 stages — OA (CodeSignal) → screening DSA → onsite DSA → Machine Coding/LLD → HM behavioral → System Design. Rejected (two negative technical rounds).

### Stage 1 — OA (CodeSignal) [DSA]
- 4 easy-to-medium problems; solved 3.5; passed.

### Stage 2 — Screening / eliminatory DSA [DSA] [Behavioral]
- 15 min on work experience + backend concepts, then coding.
- Q (verbatim): _"Find largest size of sub grid which has all 1 cell on its border"_ (LeetCode Medium-Hard).
  - Approach: O(n⁴) brute force → after a hint, O(n³) with full working code. Passed.

### Stage 3 — Onsite DSA [DSA]
- Q (verbatim): _"Given an array of integers and number K, find the length of longest subarray where absolute difference between any two pairs is ≤ K."_
  - Approach: O(n⁴) → O(n²) two-pointer → O(n) using min/max deques (dual monotonic deque). Positive feedback.

### Stage 4 — Machine Coding + LLD [LLD] — NEGATIVE
- Q (verbatim): _"Schedule n trains on m platforms with arrival times and duration halts; return platform number and scheduling time; handle waiting queue when all platforms occupied; retrieve train scheduled on specific platform at given time."_
  - Approach: jumped straight to coding without planning. Intended solution: two priority queues (available platforms + scheduled trains); relates to LeetCode "Meeting Rooms III." Result: non-working code + weak discussion → negative.

### Stage 5 — Hiring Manager [Behavioral]
- End-to-end design of last project (a SaaS platform), project leadership, timeline management, stakeholder conflict, project delays. Positive.

### Stage 6 — System Design / HLD [SD] [DBMS] — NEGATIVE
- Q (verbatim): _"Design a backend system for an e-commerce website displaying merchandise list, focusing on browsing (not purchasing). Requirements: popularity-based display (purchase count + average rating), offline batch processing pipeline, handle 50M items across 10K categories, p99 RPS of 10,000."_
  - Approach: rushed entity design; interviewer repeatedly corrected direction; entities deemed unscalable; ran out of time in entity modeling → negative.
- Lessons: on machine coding — read carefully, ask clarifying questions, treat like a DSA problem, get working code FIRST then inject design patterns. Resources: Striver A-Z, Shrayansh Jain LLD playlist, HelloInterview.

---

## Experience 4 — "Uber L4 Interview Experience" (Iqbalkhaniq, Sep 2024) · L4 (5 yrs exp), REJECT at final round
Link: https://khaniqbal.medium.com/uber-l4-interview-experience-5350c0e5918d
Loop shape: 4 rounds — OA (HackerRank) → 2 coding rounds → LLD/Machine Coding. Rejected on the LLD round.

### Round 1 — OA (HackerRank) [DSA]
- 4 problems (2 easy/med, 2 med/hard); completed 3 fully + 1 partial; advanced.

### Round 2 — Coding [DSA]
- Q (paraphrase): LeetCode med/hard "similar to the Candy problem." Optimal solution, all test cases passed.

### Round 3 — Coding [DSA]
- Q (paraphrase): priority-queue problem "similar to Furthest Building You Can Reach." Min-heap solution; all test cases passed.

### Round 4 — LLD & Machine Coding [LLD] — REJECT
- Q (verbatim): _"design the parking lot."_ 40 min class-diagram + feature discussion, 20 min coding entities/services.
  - Struggle: "couldn't run the code in the given time frame" — over-spent on design discussion, poor time management → negative feedback. Takeaway: "It was a good learning experience."

---

## Experience 5 — "My Uber Interview Experience — Cracking the SSE (L5A) Role" (Anurag Goel, Jan 2025; interview Aug 2024) · SSE / L5A, OFFER
Link: https://medium.com/interview-simplified/my-uber-interview-experience-cracking-the-sse-l5a-role-f6a8fbc5c8e3
Loop shape: 5 rounds total; article details only the screening round.

### Round 1 — Screening / eliminatory coding [DSA]
- Q (verbatim task): _"Find the next closest largest palindrome of a given number."_
  - Approach/struggle: underestimated the complexity; had to break it into multiple sub-cases with interviewer guidance. Quote: _"I was not confident if my solution would pass all test cases or not."_ Delivered workable code with at least some passing cases; interviewer "chill and helpful." (Rounds 2–5 not detailed in the article — coverage thin beyond the screen.)

---

## Experience 6 — "Uber SDE 1 (2025) Interview Experience" (Quote, Sep 2025) · SDE-1, SELECTED
Link: https://medium.com/@quoteblogs/uber-sde-1-2025-interview-experience-8cf313833d1b
Loop shape: 5 rounds — OA (elim) → phone screen (elim) → DSA → LLD → HM (behavioral, done twice). Strong CP background (1900+ Codeforces).

### Round 1 — OA [DSA]
- 3 DSA problems, Codeforces-rated ~1000 / 1100 / 1600 ("the third problem was taken from a Codeforces round," ~1800-rated). Perfect 600/600.

### Round 2 — Phone screen [DSA] [SD]
- Q: **multi-source BFS** with an optimization follow-up toward **Dijkstra**. Solved + coded in ~30 min; also discussed Uber architecture (H3 mapping vs Google S2). Ended early; advanced.

### Round 3 — DSA [DSA]
- Single problem, ~1400–1600 rated; solved in ~20 min. **Strong Hire.**

### Round 4 — Low-Level Design [LLD]
- Q (verbatim): implement **"four functionalities of Google Sheets."** Used Java; emphasized "dependency graph properties"; spent most time clarifying/questioning; code functioned at completion. Prep: 2–3 days of LLD. **Hire.**

### Round 5 — Hiring Manager ×2 [Behavioral]
- Behavioral (conflicts, ownership, problem-solving). First attempt went poorly "due to exhaustion"; repeated on a different day and performed better when calm → selected.

---

## Experience 7 — "My Uber SDE-2 Interview Experience (Not Selected, but Worth Sharing)" (Surabhi, Feb 2026) · Backend SDE-2, NOT SELECTED
Link: https://medium.com/@surabhimanit16/my-uber-sde-2-interview-experience-not-selected-but-worth-sharing-3c938e0625cb
Loop shape: 4 rounds — Screening DSA → Backend problem-solving (hardest) → API + data-structure design (LLD) → HLD (SD).

### Round 1 — Screening DSA [DSA]
- Q (paraphrase): graph problem, a variation of **Number of Islands II** — dynamic node addition + connected-component tracking. Solved with **DSU** (path compression + union by rank). Lesson: "Uber expects not just a working solution, but an optimized one."

### Round 2 — Backend Problem Solving (most difficult) [DSA]
- Q (paraphrase): build a **BST from distinct words with costs** so inorder yields lexicographical order while minimizing total weighted cost, cost = (Level + 1) × cost(word).
  - Struggle: didn't recognize it as the classic **Optimal BST DP** problem. Lesson: recognize disguised patterns; reason about cost trade-offs over raw coding.

### Round 3 — API + Data-Structure Design [LLD]
- Q (verbatim reqs): design APIs for employee–manager relationships — `get(employee)`, `changeManager()`, `addEmployee()`; constraint: **at least 2 operations must be O(1).**
  - Struggle: over-engineered with LLD-style code, lost focus on the complexity constraint. Lesson: "In interviews, clarity > beauty. Solve the problem first."

### Round 4 — High-Level Design [SD] [Concurrency] [DBMS]
- Q (paraphrase): design an **in-memory cache like Redis** — key-value store, eviction (LRU/TTL), concurrency, read/write optimization.
  - Mistake: brought up **CAP theorem for a single-node system.** Lesson: scope appropriately — partition tolerance is irrelevant for a single machine.

---

## Experience 8 — "Uber SDE New Grad Interview Recap | 5 Rounds to Offer" (Program, Mar 2026) · SWE New Grad, OFFER
Link: https://medium.com/@programhelp/uber-sde-new-grad-interview-recap-5-rounds-to-offer-6c851d5a3dda
Loop shape: OA → technical screen → onsite (coding, DSA, LLD, HLD, behavioral). (Article's own round numbering is inconsistent; content below reflects the described rounds.)

### Coding [DSA]
- Array + sliding-window, "similar to LeetCode 1438." Progressed brute force → two-pointer → monotonic deque → O(n). "Interviewers care a lot about your thought process."

### DSA [DSA]
- **Carpool logs modeled as a graph.** BFS/DFS considered; optimal = **DSU.** Graded on path compression, union by rank, complexity explanation.

### Low-Level Design [LLD]
- **Train–platform scheduling system with runnable code.** "Less about algorithms and more about code structure: class design, modularity, and extensibility." Must justify design decisions under questioning.

### High-Level Design [SD] [DBMS]
- Q (verbatim): **"Design the Uber Eats homepage."** Covered geo-based search, API design, SQL vs NoSQL, caching, metrics; expected clear architecture with iterative refinement.

### Behavioral / Hiring Manager [Behavioral]
- Past projects, coding practices, ownership, business impact; clear communication is the critical success factor.
- Lesson: master high-frequency patterns (sliding window / graphs / DSU), communicate while coding, build structured SD thinking.

---

## Experience 9 — "Uber SDE-2 FullStack Interview Experience" (Mohit, Nov 2024) · SDE-2 FullStack, outcome not stated
Link: https://medium.com/@mohitkr.mnnit/uber-sde-2-fullstack-interview-experience-834c8ddd3698
Loop shape: 7 stages incl. resume screen — JS round → DSA1 → Machine Coding → DSA2 → System Design → HM → (resume screen note).

### JavaScript round [DevTools] [Python-ish/async]
- Q (verbatim): "Implementing memoization of promised functions (caching the results of asynchronous functions)." Done in 25 min; positive. Interviewer prioritized async-programming comprehension.

### DSA Round 1 [DSA]
- Q (verbatim): **"Find Median from Data Stream"** (two-heaps). Solved it but struggled with heap implementation; poor code quality.

### Machine Coding [LLD] [DevTools]
- Q (verbatim): **"Create Typeahead search"** with debouncing questions. 40 min coding + 15 min experience. **Strong Positive.** Lesson: "write clean modular code in this round."

### DSA Round 2 [DSA]
- Shortest distance from every empty cell to parked cars in a 2D matrix (multi-source **BFS + DP**). Sound approach, minor bugs, test cases failed.

### System Design [SD]
- Q (verbatim): **"Design Google Calendar."** Interviewer actively engaged; occasional satisfaction concerns.

### Hiring Manager [Behavioral]
- Q (verbatim): _"What did you do when you pushed a bug to production and broke the system and how did your team react?"_ + situational questions. Takeaway: needs more DSA prep.

---

## Experience 10 — "My interview process at Uber" (Beatriz Dile, May 2025) · New-Grad SWE, success (implied)
Link: https://medium.com/@beatrizdile/my-interview-process-at-uber-069acd04e01e
Loop shape: 5 rounds — CodeSignal screen → recruiter alignment → live coding → behavioral/leadership → specialization (OOP).

### Round 1 — CodeSignal [DSA]
- 4 questions / 60 min. "I believe this round is simply a filter and you should be able to solve at least the first question."

### Round 3 — Live coding [DSA]
- Arrays, Graphs, BFS & DFS; LeetCode-style with a team member.

### Round 4 — Behavioral / Leadership [Behavioral]
- Mapped to Uber values: Leadership, Resilience, Teamwork, Influencing, Ethical behavior. Real-life scenarios "at least two examples for each" competency.

### Round 5 — Specialization / Technical [LLD]
- "Structuring and implementing code that would satisfy requirements of a new feature" (OOP). The round she was "least prepared" for.
- Regrets: wasted time on rare algos (merge/quick sort), underprepared OOP, weak Big-O, weak/shallow behavioral answers. Resource: NeetCode.io.

---

## Experience 11 — "My Uber Software Engineer I Interview Journey (Off-Campus 2024)" (Kashyap Rishi, Dec 2025) · SWE-I, outcome not stated
Link: https://medium.com/@kashyaprishi/my-uber-software-engineer-i-interview-journey-off-campus-experience-f854609791f3
Loop shape: 5 rounds (first 2 eliminatory) — OA → Coding+BPS → Coding → LLD → Collaboration/Leadership.

### Round 1 — OA (75 min) [DSA]
- 1 Medium graph, 1 Hard graph, 1 Medium-Hard DP. Fully solved medium graph + DP; partial on hard graph. Passed.

### Round 2 — Coding + BPS [DSA] [SD]
- Coding: a binary-search-type question (pattern not obvious); brute force → O(n log n); wrote a custom `lower_bound` instead of STL; resolved errors with interviewer help.
- Design: **Splitwise-like app** — entities, params, service functions; interviewer explained the **Strategy Pattern.**

### Round 3 — Coding [DSA]
- (1) a Medium HashMap question; (2) **"Minimum Size Subarray Sum"**-type sliding-window problem. First solved optimally (10 min lost to an input-format bug); second had 1/3 test cases fail, ran out of time.

### Round 4 — Low-Level Design [LLD]
- **Directory-based system** requiring child-existence checks and command execution. Initial HashMap solution was inefficient; interviewer suggested a **Trie** but candidate "struggled to implement it" from minimal experience.

### Round 5 — Collaboration & Leadership [Behavioral] [DBMS]
- Most-challenging project (collaborative sketchboard platform): database design, consistency-vs-latency trade-offs, scaling; leadership/conflict/collaboration. Felt "less prepared." Lessons: master Trie/Strategy/Singleton; validate edge cases; "be ready to answer cross-questions about your projects"; use STAR.

---

## Experience 12 — "Uber SDE 1 Interview Experience & Prep Strategy" (Shubhamaggarwal, The Research Nest, Dec 2021) · SDE-1 (NIT Trichy on-campus), SELECTED
Link: https://medium.com/the-research-nest/uber-sde-1-interview-experience-prep-strategy-eb3c486ebee6
Loop shape: 4 rounds — online test → 2 technical coding → Techno-HR (behavioral + SD). Only 3 in the batch scored 700/700 on the OA.

### Round 1 — OA (CodeSignal, 45 min) [DSA]
- (1) "Convert a long string of numbers from one type of base to another base" (Easy, 100pts); (2) double knapsack with a time dimension (Hard, 300pts); (3) "Count the number of unique subsequences with GCD = 1" (Hard, 300pts).

### Round 2 — Technical 1 [DSA]
- Problem similar to **rain-water trapping**; coded, all test cases passed.

### Round 3 — Technical 2 [DSA]
- **Left view, top view, and bottom view of a binary tree.** Explained multiple approaches; over-spent on explanation leaving only 7–8 min to code; interviewer supportive.

### Round 4 — Techno-HR (90 min) [Behavioral] [SD]
- Intro, Uber work-culture Q&A, internship/project deep-dives, then "a system design question, where I had to design a system similar to **Booking.com or Airbnb**," plus behavioral. Light-hearted close. Lessons: CGPA irrelevant with strong technicals; think aloud; dry-run with test cases.

---

## Experience 13 — "My Uber SWE-2 Interview Experience" (Tirth Jarsania, Jun 2025) · SWE-2, OFFER (May 15 2025)
Link: https://medium.com/@jarsaniatirth/my-uber-swe-2-interview-experience-bc7c7cc68763
Loop shape: 5 technical + team matching — DSA elim → Advanced DSA → Specialization/Design → **Bar Raiser (System Design)** → HM behavioral → Team matching.

### Round 1 — DSA elimination (Mar 25) [DSA]
- "Geometry-based problem involving efficient query processing over static spatial data" (Easy–Medium); needed spatial reasoning, data modeling, efficient querying.

### Round 2 — Advanced DSA (Apr 2) [DSA]
- Graph theory + core fundamentals; trade-offs time vs space. Format: 30 min discussion / 20 min coding+testing / 10 min buffer. Passed all test cases with 2 min to spare.

### Round 3 — Specialization (Apr 7) [LLD]
- Kept intro to 5 min; interviewer suggested "a simplified greedy solution"; core design-focused discussion in 30 min.

### Round 4 — Bar Raiser / System Design (Apr 17) [SD] [Infra]
- Focus: "scalability, real-time performance, and operational trade-offs," incl. "multi-layered eviction strategies." Candidate called it "one of the best experiences I've had during an interview."

### Round 5 — Hiring Manager (Apr 25) [Behavioral]
- "Ownership, leadership, and impact"; end-to-end project ownership, leadership, ambiguity, prioritization. Advice: "come in with real stories – be honest."

### Round 6 — Team Matching (May 3) [Behavioral]
- Alignment with a potential manager; strong mutual interest.

---

## Experience 14 — "Uber SDE 1 (2025) Interview Experience" (Guptaanshika, Sep 2025) · SDE-1, NO OFFER
Link: https://medium.com/@guptaanshika2210/uber-sde-1-2025-interview-experience-6a7b856326e8
Loop shape: 4 stages — OA → DSA → LLD → HM/behavioral. Sunk by the LLD round.

### OA [DSA]
- 3 problems (easy-med / med / hard); solved all; cleared.

### Round 1 — DSA [DSA] [SD]
- **Multi-source BFS** with optimization potential toward **Dijkstra.** Clear approach + edge cases + working solution; interviewer satisfied.

### Round 2 — Low-Level Design [LLD] — hurt her chances
- Q (verbatim): _"Design a simplified version of Google Sheets or Excel (cells, formulas, dependencies, and updates)."_
  - Struggle: jumped into implementation without clarifying; struggled with **cycle detection and update propagation**; unstructured. Interviewer unconvinced.

### Round 3 — Hiring Manager / Behavioral [Behavioral]
- Projects, ownership, teamwork — carried reduced weight after the LLD round.
- Lesson: "Clarify requirements before diving into code or design."

---

## Experience 15 — "Uber Data Scientist Interview Experience" (Aqeel Anwar, TDS, Jul 2021) · Data Scientist (SF), outcome not stated
Link: https://medium.com/data-science/uber-data-scientist-interview-experience-78305114540c
Loop shape: 2 phone screens (45 min each) → 6-round onsite (5–6 hrs, two breaks). Heavily ML/stats.

### Phone Screen 1 [AI] [DSA]
- UberEats-related open-ended **case study** (data collection, EDA, scaling, KPIs, ML solution, deployment, integration) + a Medium CodeSignal coding problem (solved optimally).

### Phone Screen 2 [AI]
- ML basics + a complex UberEats ML case study. Topics: backpropagation, graph ML, ensemble methods, vanishing gradients, precision vs recall, bias-variance. Progression logistic regression → SVM → decision trees → graph ML; discussed feature engineering.

### Onsite 1 — Design Problem [AI]
- Online grocery-store system: data collection, EDA, feature selection/transformation, model selection, KPIs, business metrics. High-level, not deep technical.

### Onsite 2 — Coding [AI] [DSA]
- **Statistics & hypothesis-testing implementation.** Struggled to understand requirements initially; multiple follow-up coding questions.

### Onsite 3 — Research [Behavioral]
- CV/PhD-research discussion — objectives, setbacks, results.

### Onsite 4 — Behavioral [Behavioral]
- Leadership, time/deadline management, conflict resolution, colleague interactions.

### Onsite 5 — ML/Statistical [AI]
- Open-ended Uber-product case study; basic ML → complex; graph ML models, embeddings, loss functions, ML pipeline.

### Onsite 6 — Case Study [AI]
- Different Uber product; scalable solution for larger datasets.
- Emphasis: scalable solutions (90M+ users), customer orientation, business KPIs (retention/churn/acquisition/Eats metrics). Prep: Uber Eng blog on recommendations, query understanding, graph learning.

---

## Experience 16 — "Embracing Growth: My Uber SDE2 Interview Experience" (Tanisha Singhal, Feb 2025) · SDE2 (Bangalore), NOT SELECTED
Link: https://medium.com/@singhaltanisha26/embracing-growth-my-uber-sde2-interview-experience-5a8c21197839
Loop shape: 2 rounds described — DSA → System Design.

### Round 1 — DSA [DSA]
- Q (verbatim): **"Rotten Oranges"** grid problem. Recognized as a "classic BFS problem," explained O(V+E); considered but rejected recursion.
  - Struggle: couldn't finish the optimized implementation in time. Lesson: "Knowing algorithms isn't enough — you need to apply them under pressure."

### Round 2 — System Design [SD] [DBMS] [Networks]
- Q (verbatim): **"Design a file storage and backup platform."** Clarified reqs (file volume/sizes, read/write patterns, RTO); proposed distributed object storage with incremental backups + snapshots; consistency trade-offs, CDN optimization, horizontal scaling, cross-datacenter replication. Lesson: "System design isn't just technical knowledge — it's articulating your thought process and justifying decisions."

---

## Experience 17 — "Uber SDE 2 Frontend Interview Experience" (Jasir K, Nov 2022) · SWE-II Frontend, OFFER
Link: https://medium.com/@iamjaasi/uber-sde-2-frontend-interview-experience-40c1a7437cc0
Loop shape: 5 rounds — OA (CodeSignal) → DSA coding → Tech Specialization (machine coding) → System Design → Leadership/Collaboration.

### Round 1 — OA (35 min) [DSA] [DevTools]
- 2 DSA (easy-med) + 8 MCQs on frontend. Q1 math/digit-manipulation (20/20). Q2 "Medium string question based on Hashmap and Sliding window" ~ Longest Substring Without Repeating Characters (18/20, some TLE). Strong JS/CSS helped the MCQs.

### Round 2 — DSA Coding [DSA]
- Q (verbatim): "Given positions and max velocities of different objects, find the min time they can meet" (Medium-Hard; math + binary search + overlapping intervals). Recognized pattern first try; optimal solution.

### Round 3 — Tech Specialization / Machine Coding [DevTools] [LLD]
- Q (verbatim): **"Sequential Unbind/Bind Click"** in vanilla JS — DOM manipulation + async. Follow-ups on performance and code modifications for other scenarios. Graded on modular functional code, DOM skills, ES6.

### Round 4 — System Design & Architecture [SD]
- **Design a Collaborative Calendar Application** — API design, component architecture, tech choices, performance. Got stuck initially, recovered on performance optimization. Interviewer wanted "thought process… when designing a large scale application."

### Round 5 — Leadership & Collaboration [Behavioral]
- Challenging projects, conflict resolution, leadership, alignment with Uber values → offer. Prep: BigFrontend.dev, JavaScript30, You-Dont-Know-JS, Akshay Saini, Blind 75.

---

## Experience 18 — "My Uber On-Campus Interview Experience" (Sujal Kumar, Sep 2025) · New-Grad (NIT Jalandhar), REJECT
Link: https://medium.com/@sujal21102004/my-uber-on-campus-interview-experience-8688ccde0938
Loop shape: 2 rounds, two interviewers each — DSA → LLD.

### Round 1 — DSA [DSA] [Behavioral]
- Opened with resume/project discussion + behavioral: _"Have you faced any difficulties while working on your projects? How did you handle them?"_ and _"What did you learn from those challenges?"_
- Core Q (verbatim): given `n` isolated servers and logs `{timestamp, server1, server2}` representing connections, find the **minimum timestamp when all servers are connected** (directly/indirectly), or `-1`.
  - Approach: **DSU + Kruskal's** — sort logs by timestamp, union sequentially, track components, return timestamp at full connection. O(m log m). Interviewers satisfied.

### Round 2 — Low-Level Design [LLD]
- Q (verbatim reqs): design a **Car Showroom System** — multiple car models, test-drive & purchase actions, add cars/models, interaction logging & querying, popular-car suggestions based on interaction thresholds.
  - Approach: entities (Car, CarModel, Showroom, Interaction), class relationships, operation methods.
  - Struggle: fumbled pointer handling + edge cases under time pressure; needed hints; incomplete debugging at time-out.
- Self-assessment: strong DSA + project talk; weak LLD fluency + slow coding under pressure. Plan: practice Library / Parking Lot / Food-Ordering LLD.

---

## Experience 19 — "My UBER Interview" (Manasamanjunathneu, Dec 2024) · New-Grad SWE, OFFER (Sep 2024)
Link: https://medium.com/@manasamanjunathneu/my-uber-interview-5d51fa10f28e
Loop shape: 5 stages over ~3 months — OA → screening → virtual onsite (2 technical + 1 behavioral) → team matching → HR.

### Round 1 — OA (CodeSignal) [DSA]
- 4 problems (1 easy, 2 medium, 1 hard); solved 3.5. Lesson: "Timing is very important. Apply typically within 24 hours of the job posting."

### Round 2 — Screening (1 hr) [DSA]
- Arrays problem (easy-med); optimized with two-pointer; advanced.

### Round 3 — Virtual onsite (3 back-to-back) [DSA] [Behavioral]
- Technical 1: arrays; coded three solutions O(n²) brute → O(n) two-pointer → O(log n) binary search; misread the statement initially, interviewer guided; deemed "ideal."
- Technical 2: expected SD but "converted to coding for New Grad level" — a **graph problem**; ran out of time on optimization; collaborative discussion.
- Behavioral: intro + project deep-dive + cross-examination of design choices; under-prepared on common behavioral story frameworks.

### Round 4/5 — Team Matching + HR [Behavioral]
- 1.5-month wait, coffee chat with team manager, then offer.
- Tips: solve company-specific problems, CodePath, "thinking out loud and coding out loud," accept hints without hesitation.

---

## Experience 20 — "From Preparation to Progress: My Uber Graduate 2025 SWE Interview Experience" (Yash Khorja, Aug 2025) · Graduate SWE-I (Rider Matching, backend), REJECT with feedback
Link: https://medium.com/@ykhorja/from-preparation-to-progress-my-uber-graduate-2025-swe-interview-experience-26a7fcdf24e1
Loop shape: CodeSignal (70 min, 4 Qs) → elimination round → final loop (3 rounds same day).

### Elimination round [DSA] [Behavioral]
- Medium tree problem (wording not given) + experience discussion; interviewer patient, focused on thought process; passed.

### Final Loop R1 — LLD / OOP [LLD]
- **"File Systems"** problem. Initially stuck but guided; solution passed test cases. Enjoyed the real-world applicability vs textbook DSA.

### Final Loop R2 — Deep Problem Solving [DSA]
- Two Arrays & Binary Search problems (Easy–Medium). Interviewer focus: "large data sets and performance," edge cases, alternative solutions, code justification. Felt "mentally exhausted," didn't finish in time — "the most grilling round."

### Final Loop R3 — Behavioral / Experience [Behavioral]
- Past projects, technical challenges, architectural decisions; conversational.
- Feedback: strengths — strong coding fundamentals, clean structured code, solid DSA (trees/maps/recursion); development areas — **backend systems depth** and **architectural decision-making.**

---

## Experience 21 — "Uber Interview Experience" (Sonam Arora, Aug 2022) · returning candidate (5-yr gap), REJECT
Link: https://medium.com/@sonamarora_75106/uber-interview-experience-4301dc961e5
Loop shape: OA → Depth-in-Specialization (data-structure design) → DSA → System Design. Rejected 40 min after final round.

### OA (CodeSignal, ~30 min) [DSA]
- 2 DSA + 5–6 MCQs. Passed.

### Round 1 — Depth in Specialization [LLD]
- Q (verbatim): _"Design a cache system for Uber with operations: add key-value, remove key-value, get value by key, get random key-value pair"_ — optimized time & space (≈ LeetCode Insert-Delete-GetRandom-O(1); list + map). Verdict YES, code quality "decent only."

### Round 2 — DSA (60 min) [DSA] [Behavioral]
- First 30 min project discussion (interviewer felt she was over-prepared / expecting the question).
- Problem (verbatim): _"Multiple bank transactions queued daily. Design system where clearing house settles transactions next day. Optimize final transaction list."_ Example: Ram→Sham 500, Sham→Priya 600, Sham→Ram 200 reduces to Ram→Sham 300, Sham→Priya 600.
  - Mistake: "Solved similar LeetCode problem day before, jumped to optimal solution without understanding interviewer expectations." → communication issues, overly complex approach → **Soft No.**

### Round 3 — System Design (60 min) [SD] [DBMS]
- 40 min project explanation, then: _"Millions of messages with message IDs and text. Design system enabling word-based message ID retrieval"_ (inverted-index; distributed KV or Twitter-search-like). Only 20 min left — couldn't cover partitioning/replication/scaling → reject.
- Lessons (verbatim): _"Don't assume that you will certainly clear the round if you have solved similar problem prior. It's not leetcode its a interview."_ Watch for interviewer hints; don't over-prepare into overconfidence.

---

## Experience 22 — "Uber interview experience for SDE2" (Ravi Bhatt, Coding Becomes Easy, Sep 2021) · SDE-2, NOT SELECTED
Link: https://medium.com/coding-becomes-easy/uber-interview-experience-sde-2-66725cf2f978
Loop shape: 1 round documented — an evolving coding/LLD "terrain and islands" problem (interviewer "John").

### Round — Coding / Data-Structure Design [LLD] [DSA]
- Verbatim question thread:
  - _"How do you represent a terrain containing land and water?"_
  - _"Can you optimize it in terms of time and space complexity?"_
  - _"Do you need to store the water also?"_
  - _"Can you implement these methods, run the query for simple inputs?"_
  - Follow-up on `addLand`: handling duplicate coordinates.
  - _"Can you add some more functionality like getting the total no of islands?"_ then optimization challenge on `getNoOfIslands()` + island-coloring optimization.
  - Approach: integer matrix → HashMap → HashSet for land; `isLand()/getLands()/addLand()`; hashCode/equals on a Point class for dedup; BFS/DFS for island counting; attempted union-find. Struggle: incomplete union-find/disjoint-set optimization; interviewer pushed for more. Lesson: know graph algorithms thoroughly and pursue optimized solutions beyond a first working version.

---

## Cross-track index

### [SD] System Design
- Real-time **surge pricing engine** over H3 hex zones; killer follow-up on cross-region regulatory boundaries (Emily, Senior SDE, reject).
- **Uber Eats homepage** — geo-search, SQL vs NoSQL, caching, metrics (Program, New Grad).
- **E-commerce browse backend** — popularity ranking, offline batch pipeline, 50M items/10K categories, p99 RPS 10K (Laxman, L4, reject).
- **Google Calendar** (Mohit, SDE-2 FS); **Collaborative Calendar app** — API + component architecture (Jasir K, SWE-II FE).
- **File storage & backup platform** — object storage, incremental backups, cross-DC replication (Tanisha, SDE2, reject).
- **In-memory cache like Redis** — eviction LRU/TTL, concurrency (Surabhi, SDE-2, reject; over-applied CAP).
- **Message-search-by-word** / inverted index over millions of messages (Sonam, reject).
- **Booking.com / Airbnb**-like system (Shubhamaggarwal, SDE-1).
- Bar Raiser SD with "multi-layered eviction strategies," real-time trade-offs (Tirth, SWE-2, offer).
- Generic greenfield SD (req → estimate → HLD → LLD → bottlenecks) (Rajat, L5A, offer).

### [LLD] / Machine Coding (Uber's signature round)
- **Google Sheets / Excel** — cells, formulas, dependency graph, cycle detection, update propagation (Quote SDE-1 offer; Guptaanshika SDE-1 reject).
- **Parking Lot** (Iqbalkhaniq, L4, reject on time management).
- **Train–platform scheduler** with waiting queue (Laxman, L4, reject; Program, New Grad).
- **Car Showroom system** (Sujal, new grad, reject).
- **Splitwise-like** app, Strategy Pattern (Kashyap Rishi, SWE-I).
- **Directory / File-System** — Trie suggested (Kashyap Rishi; Yash Khorja "File Systems").
- **Cache with getRandom O(1)** (Sonam, reject).
- **Employee–manager API** with O(1) constraints (Surabhi, reject).
- **Typeahead search** with debouncing (Mohit, FS); **Sequential Unbind/Bind Click** DOM (Jasir K, FE).
- **Terrain/islands** evolving data-structure design (Ravi Bhatt, SDE-2, reject).
- Generic SRP/OOD production-code round (Rajat L5A; Beatriz "specialization"; Tirth "specialization").

### [DSA] Coding / Algorithms
- **Graph / DSU-heavy**: multi-source BFS→Dijkstra (Quote, Guptaanshika, Program-carpool); Number of Islands II variant (Surabhi); connect-all-servers DSU+Kruskal (Sujal); Rotten Oranges BFS (Tanisha); shortest-dist-to-cars multi-source BFS+DP (Mohit); islands/union-find (Ravi Bhatt).
- **Sliding window / two-pointer / monotonic deque**: longest subarray |diff|≤K dual deques (Laxman); LC 1438 (Program); Min Size Subarray Sum (Kashyap); Longest Substring w/o Repeating (Jasir OA).
- **Binary search / heaps**: Furthest Building (Iqbalkhaniq); Find Median from Data Stream two-heaps (Mohit); min-time-to-meet math+BS (Jasir); custom lower_bound (Kashyap).
- **DP**: Optimal BST disguised (Surabhi); double knapsack + GCD subsequences (Shubhamaggarwal); next-largest-palindrome (Anurag); largest all-1-border subgrid (Laxman); rain-water trapping / candy (Shubhamaggarwal, Iqbalkhaniq).
- **Trees/views**: left/top/bottom view of binary tree (Shubhamaggarwal); medium tree problem (Yash).

### [Behavioral]
- Dedicated Collaboration/Leadership or Hiring-Manager round in nearly every loop; mapped to Uber values (Leadership, Resilience, Teamwork, Influencing, Ethical — Beatriz).
- Verbatim prompts: _"Tell me about a time you disagreed with a technical decision?"_ (Emily); _"What did you do when you pushed a bug to production and broke the system and how did your team react?"_ (Mohit); project-difficulty + learnings (Sujal).
- Recurring theme: deep cross-examination of your past projects' design decisions + conflict/ownership/impact. STAR / STAR-L recommended. Multiple candidates flagged behavioral as under-prepared (Beatriz, Manasa, Kashyap, Guptaanshika).

### [AI] / ML (Data Science & ML track)
- ML system design case studies on UberEats / online grocery (Aqeel).
- ML fundamentals: backprop, bias-variance, precision vs recall, vanishing gradients, ensembles, graph ML, embeddings, loss functions (Aqeel).
- Stats & hypothesis-testing coding round (Aqeel).
- (Staff-ML loop at Uber referenced by Shubham Agarwal but paywalled — coverage thin.)

### [DBMS]
- Always embedded in SD rounds: SQL vs NoSQL (Program), partitioning/replication/scaling (Sonam), consistency-vs-latency trade-offs (Kashyap, Tanisha), CAP theorem scoping trap on single-node cache (Surabhi). No standalone DB round observed.

### [Concurrency]
- Thin/implicit only: concurrency + read/write optimization inside the Redis-like cache SD (Surabhi); async/promise memoization JS round (Mohit). Folklore "Democrats/Republicans Uber-ride" barrier problem appears in generic concurrency articles, not in any first-person Uber loop mined. **No dedicated concurrency round documented — weak coverage.**

### [DevTools] (frontend/full-stack specialization rounds)
- JS async memoization of promises (Mohit); Typeahead + debounce (Mohit); vanilla-JS DOM bind/unbind (Jasir); frontend MCQs on JS/CSS (Jasir OA). Applies to Frontend/Full-stack roles only.

### [OS] · [Networks] · [Auth] · [Infra] · [Python]
- **OS, Auth:** no dedicated rounds found in Uber Medium write-ups.
- **Networks:** only incidental (CDN, cross-DC replication inside file-storage SD — Tanisha).
- **Infra:** incidental inside SD (Flink/Redis/Kafka, eviction strategies — Emily, Tirth).
- **Python:** no Python-specific round; language is candidate's choice (Java/JS/C++ all seen).
