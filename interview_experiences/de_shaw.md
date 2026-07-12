# DE Shaw — Interview Experiences (Medium deep-dive)

_Sourced exclusively from Medium interview write-ups. Round-by-round, verbatim where given, with follow-ups, lessons, and links. Track tags: [SD] [LLD] [Concurrency] [OS] [Networks] [DBMS] [AI] [Python] [Behavioral] [Infra] [Auth] [DevTools]._

## Coverage summary

- **Medium is surprisingly RICHER for DE Shaw than the usual "GfG-only" pattern** — largely because DE Shaw India runs heavy campus recruiting (IIT KGP "Foresight" series, IIT Roorkee, BIT Mesra, Thapar) and candidates blog their loops on Medium. This is the exception among firms where Medium is thin. That said, the deepest, most question-by-question write-ups still live on GeeksforGeeks / LeetCode-discuss; Medium skews toward internship/campus loops and prep-strategy posts rather than senior FTE deep-dives.
- **~13 genuine Medium articles mined** (12 full-detail + 1 partial). Of these, ~6 give strong round-by-round question detail, ~5 give medium detail (round shape + topic lists), and 1 (Schrödinger/Pranshu Tripathi) would not render its body through the fetcher — only search-snippet fragments are captured, and it is flagged as such.
- **Roles covered:** mostly summer-internship / new-grad SDE (India campus), plus one MTS-1 lateral (rejected), one QTE (Quality & Testing Engineer), and one Senior Member Technical Staff — Frontend. No genuine Medium write-up found for the US "Systems FTE" or quant-dev tracks (those are on GfG).
- **Tracks probed + strength:**
  - **[DSA]** — dominant and consistent across every single experience (greedy, DP incl. bitmask/digit/LR-DP, two-pointers, stacks, graphs/connected-components, backtracking, binary search, sliding window, Catalan/binary-tree counting, O(1) data-structure design). Strongest track.
  - **[OS] / [Concurrency]** — very strong and recurring: threads vs processes, concurrency vs parallelism, synchronization, locks, deadlocks, semaphores, scheduling, data races, cache↔critical-section interaction, heap vs stack, paging. DE Shaw is repeatedly described as asking "a lot of OS."
  - **[LLD]/OOP** — strong: runtime polymorphism, vptr/vtable, virtual destructors, inheritance, abstraction, STL/collection internals (HashMap, map/set, ArrayList vs Vector), definition vs declaration, design a data structure.
  - **[DBMS]** — recurring: SQL (INNER JOIN, GROUP BY, aggregates), transactions, ACID, ProbStat-adjacent.
  - **[SD]** — appears but lighter/scenario-style: request handling at scale / thread pools, chat-window design, high-volume (GB/min) stock-data testing strategy, frontend nested-comments/folder-structure.
  - **[Networks]** — occasional: "what happens when you type a URL," checksum/error-correction, sockets.
  - **[Behavioral]** — short HR rounds; project cross-questioning is the real behavioral surface.
  - **[Python]/[AI]/[Infra]/[Auth]/[DevTools]** — essentially absent from these Medium write-ups (candidates code in C++/Java; testing/QA appears via the QTE loop).

---

## Experience 1 — "How I got Internship 2021 at DE Shaw" (Harshit Verma, Sep 12 2020) · Summer Intern, on-campus IIT Roorkee, SELECTED
Link: https://medium.com/@hverma1/how-i-got-internship-2021-at-de-shaw-fec5d7e5ed41
Loop shape: 4 rounds — Online coding (HackerRank) → F2F technical (CodePair) → F2F technical (long, mixed) → HR

### Round 1 — Online coding, HackerRank, 1.5h, 3 questions [DSA] [Python]
- Q1: a greedy problem (unspecified).
- Q2: greedy problem "involving permutation cycles."
- Q3: "DP + bitmask problem" — constraints loose enough that brute force passed.
  - Candidate approach / lesson: finished 30–40 min early. **Lesson (verbatim): "Do not always try to think of an optimized solution. Sometimes brute force works."**

### Round 2 — F2F technical, HackerRank CodePair, ~1h15, 2 panelists [DSA]
- Q1 (verbatim-ish): "Find next greater number [with the same] set [of] digits" (greedy).
  - Approach: built O(N log N), then optimized to O(N); explained thought process, did a dry run.
  - Follow-up: interviewers questioned his code-placement/structure choices.
- Q2 (verbatim): "Given three arrays a, b, c, find tuples (i,j,k) where a[i]+b[j]=c[k]."
  - Approach progression: brute force O(N³) → hashing O(N²) → two-pointers O(N²); coded in ~3 min without errors.
  - Lesson: candidate also asked interviewers about actual work at DE Shaw (engagement scored well).

### Round 3 — F2F technical, ~1.5h, 2 rotating interviewers [LLD] [OS] [Concurrency] [SD] [DSA]
- OOP/C++: "What is runtime polymorphism?" → asked for an Employee/Manager/Staff inheritance code example → "How exactly [is] polymorphism implemented in C++" (vptr, vtable) → virtual destructors.
- OS/Concurrency: "What is thread and process?" (deep dive) → **scenario (verbatim): "In big shopping websites like Amazon and Flipkart lot of requests are sent at every moment, if we follow a general synchronous approach(queue) then it would take a lot of time to process every order. Then what will be the solution to solve this issue?"** (answer: thread pools, cited an open-source impl) → "What is concurrency?" → "How is it different from parallelism? Hardware needed?" → process synchronization, lock types, data races, compound instructions; advanced follow-up on the **connection between cache and data races/critical sections**.
- Web (React): "What are life cycle methods in React.js and explain each?" — candidate admitted a gap, pivoted to React internals: virtual DOM, the diffing "two heuristics that cut down the time complexity of the naive diffing algorithm, from O(N*N*N) to O(N)," reconciliation (~15 min).
- DSA: "Find the number of binary trees that can be formed with n nodes" — disclosed he knew the Catalan-number answer; asked to derive via DP/recursion; coded the recurrence bug-free.
- Closing: asked interviewers about web-dev work and HFT at DE Shaw.

### Round 4 — HR, ~15 min [Behavioral]
- Focus: communication, optimism, interests, priorities. Outcome: selected.

---

## Experience 2 — "DE Shaw Intern Interview Experience 2020" (Kushal S, Sep 6 2020) · SWE Intern, on-campus BIT Mesra, SELECTED (2 of 7 final)
Link: https://kushrike.medium.com/de-shaw-intern-interview-experience-2020-9303d8187410
Loop shape: 160+ applicants → R1 online (→16) → R2 technical CodePair (→7) → R3 technical CodePair (→2) → HR call. Eligibility: CGPA ≥7.0, X & XII ≥70%.

### Round 1 — Online coding + aptitude, HackerRank, 95 min, 3 sections [DSA] [DBMS]
- Aptitude: 14 MCQ / 28 min (probability, P&C, profit/loss, distance-time, logical reasoning + 2 DI passages). +3/−1.
- Technical MCQ: 12 MCQ / 17 min (DS, algorithms, SQL, "guess the output of given pseudo code," debug pseudo-code to match expected output). +3/−1.
- Coding: 2 problems / 50 min — P1 (easy, 20 min): GCD of three numbers + math ops. P2 (easy-med, 30 min, verbatim): "Count the size of all connected components in an undirected graph and perform some simple mathematical operations."

### Round 2 — Technical interview 1, CodePair, 2 panelists [DSA]
- Q1 Stock Span (verbatim): "Given an array of integers denoting the price of a particular stock on a particular day. Calculate the span of the stock's price on all the days." → stack, O(N)/O(N).
- Q2 Largest concatenation (verbatim): "Concatenate the numbers in such a manner that the resulting number is the largest possible. For Example, [98, 9, 987] should return 998987." → custom comparator `(str_a + str_b) > (str_b + str_a)`, O(n log n).
- Q3 Trapping rainwater variant (verbatim): "Given n non-negative integers, each representing the height of a pillar of negligible thickness. Find and return the indices of the pillars that would trap the maximum rainwater." → two-pointer/greedy, O(N)/O(1).

### Round 3 — Technical interview 2, CodePair, 3 panelists [DSA] [SD] [LLD] [Networks] [DevTools]
- Q1 (verbatim): "Given an array of characters containing multiple NULL characters in the end. Find the effective length of the string. Example: ['L','A','P','T','O','P','\0','\0','\0','\0'] should return 6." → binary search, O(log n).
- Q2 Parking roof (verbatim): "Given an array denoting the indices of occupied parking spaces. Find the minimum length of roof required to cover exactly k cars." → sort + sliding window.
- Q3 System design (verbatim): "Design the codepair chat window. Describe interfaces and connections between components." → split into Frontend/UI, Backend (request/response, sockets), business logic; Java design patterns; sockets for real-time.
- Q4 Puzzle (verbatim): "There are 25 horses on a racetrack, and we need to find the fastest 5 horses. What is the minimum number of races required such that only 5 horses can race simultaneously and we can only know the relative positions of horses in the races?" (classic 25-horses).
- Q5 (verbatim): "Difference between definition and declaration of variables and functions."
- Q6 (verbatim): "What happens when we enter a URL in address bar of a browser?" (DNS/HTTP/TCP-IP; candidate had CN on resume).
- Q7 Unit testing discussion, 15–20 min: test effectiveness, code coverage, mutation scores, re-running after changes (candidate had conceptual but not hands-on testing experience).

### Round 4 — HR call [Behavioral]
- Interview feedback discussion + candidate questions.

---

## Experience 3 — "D.E.Shaw Interview Experience" (Rishabh Mendiratta, Aug 16 2018) · New-grad, on-campus Thapar (ECE), SELECTED (1 of cohort)
Link: https://medium.com/@rishabhmendiratta9785/d-e-shaw-interview-experience-ad13be29c5
Loop shape: 4 rounds — Online (coding + tech MCQ + quant) → Technical → Technical → HR. ~200–250 candidates → 16 after R1 → 3 after R2/R3.

### Round 1 — Online, HackerRank, 3 sections [DSA] [DBMS] [OS] [Networks]
- Coding (50 min, 2 Q): Q1 easy (verbatim): "N is the input. A function was given and we have to find 'x' which satisfy this definition N-F(X)=X. Definition of F(x) is that it sums up the digits of the input number." (13 test cases). Q2 med-hard: minimum merges so no more than two companies share identical market share (1≤m≤5).
- Technical MCQ (10 Q, 20 min, +2/−0.5): insertion-sort worst case; stack space for postfix evaluation; pseudo-code output; "doubly ended queue" operations; 2 DB questions (joins, round function); 1 CN question; **3 OS questions**.
- Quant (10 Q, 20 min, +2/−0.5): profit/loss, pipes/cisterns, probability, averages, percentages.

### Round 2 — Technical [DSA] [DBMS]
- Node.js project optimization (his tech choice, cross-questioned).
- "Rat in a maze problem" (backtracking).
- Four unsorted arrays of unique elements; pick one from each with "x1+x2+x3+x4<m" and count solutions.
- DB query with joins and GROUP BY.

### Round 3 — Technical [LLD] [DSA]
- OOP (Java): access specifiers; Java 8 improvements; Collections internals — HashMap internals, ArrayList vs Vector.
- Trees: "Preorder traversal" without recursion/iteration (optimize).
- DP: "Maximum sum square sub-matrix" — modified m×n version instead of n×n.

### Round 4 — HR + pre-placement talk [Behavioral]

---

## Experience 4 — "CDC Internship — DE Shaw" (Jothi Prakash / @suryan535, Jan 17 2023) · SDE Intern, IIT KGP, SELECTED
Link: https://medium.com/@suryan535/cdc-internship-de-shaw-9597bae7eb56
Loop shape: 2 interview rounds with DE Shaw (after OA). Also had a Sprinklr loop (rejected R1).

### Round 1 — Technical, virtual [DSA] [LLD]
- Q: find the lexicographically minimum string ordering.
- OOP: polymorphism, inheritance, virtual functions.
- Approach/lesson (verbatim): "as soon as you get the question first write the brute force solution and then progressively optimize it" — structure answers "Brute Forces -> optimized -> most optimal."

### Round 2 — Code Pair + Systems, HackerRank IDE [DSA] [LLD] [OS] [Concurrency]
- Q1: greedy problem (~1600 CF-rated).
- Q2 (verbatim): design a data structure that "performs insert, delete, find and get random in O(1) time" with variable constraints.
- Q3: hash function internals + conflict resolution.
- Q4: STL map/set internal implementation (→ balanced BST / AVL / Red-Black).
- Q5: OS concepts — threads, processes, heap vs stack memory.
- Approach: explained each line while coding; progressive optimization. Outcome: selected.
- Author flags DSA themes to prep: DP on trees, digit DP, graph problems, greedy; OOP "IMP": virtual functions, inheritance.

---

## Experience 5 — "DE-Shaw Interview Experience (Off-Campus)" (Sushant Singh, May 11 2023) · SDE, off-campus, SELECTED (declined offer)
Link: https://medium.com/@sushantiiita123/amazon-interview-experience-off-campus-cdb43af470d8
_(Note: the URL slug says "amazon" but the article and title are the DE Shaw off-campus SDE experience.)_
Loop shape: 6 elimination stages — Resume screen → Online test → 3 technical interviews → HR. Eligibility: IT/CS only, CGPA ≥8.0, Hyderabad.

### Round 1 — Resume screening [Behavioral]
- Criteria: branch + CGPA gate; call extended on credentials.

### Round 2 — Online test [DSA] [OS] [Networks] [DBMS] [LLD]
- 2 coding (one LeetCode-Hard, one Medium-Easy) + MCQs.
- MCQ topics (verbatim): "Data structures, Aptitude, Operating system, Java Output, OOPs, Computer Networks."

### Round 3 — Technical, Zoom, 60 min [DSA]
- Q1: DFS-based problem (easy-medium); **follow-up: solve the BFS variation.**
- Q2: DP problem with a hint provided.
- Approach: explained before implementing, did dry runs.

### Round 4 — Technical, Zoom, 60 min [DSA] [LLD]
- Q (verbatim): "Design a special tree based on certain conditions" with 2–3 follow-ups.

### Round 5 — Design-focused, 60 min [LLD] [DSA]
- Q (verbatim): "Design a DATA STRUCTURE" requiring O(1) operations.

### Round 6 — HR, 30 min [Behavioral]
- Project overview, team experience, behavioral questions. Outcome: selected; declined (competing offers + location).
- Lessons (verbatim): "Do not panic...try to relate" to unfamiliar problems; clarify requirements/edge cases first; mine GeeksforGeeks archives for company patterns; ask substantive questions in the Q&A slot.

---

## Experience 6 — "On-Campus Placement Experience… Part III" (Siddharth Singha Roy, Aug 26 2021) · Quality & Testing Engineer (QTE), on-campus, SELECTED (Intern + FTE)
Link: https://sid200026.medium.com/on-campus-placement-experience-and-preparation-strategy-part-iii-a06696283247
Loop shape: 3 rounds — OA (95 min) → Technical 1 → Technical 2. 22 of 1,509 advanced past OA. _QTE role, but the technical surface is heavily SWE/CS-fundamentals + testing._

### Round 1 — OA, HackerRank, 95 min, 26 MCQ + 2 coding [DSA] [DBMS]
- Aptitude 14 MCQ/28 min; Technical 12 MCQ/17 min (DS, algorithms, SQL, pseudo-code output, pseudo-code debugging).
- Coding: Q1 (20 min) longest subsegment of 1s by changing k zeros; Q2 (30 min) critical connections in a network (bridges).

### Round 2 — Technical interview 1, 1h [DSA] [OS] [Concurrency] [DBMS] [LLD]
- Q1 (verbatim): "Given an array of numbers, find whether a Pythagorean Triplet exists" (a²+b²=c² across different indices). Approach: brute O(n³) → hashmap O(n²) → two-pointer post-sort O(n²) time / O(1) space.
- OS/DBMS discussion: synchronization, concurrency, deadlocks.
- Q3 (verbatim): "Find the size of an object instance without using sizeof operator."

### Round 3 — Technical interview 2, 1h [SD] [DBMS] [OS] [Concurrency] [DevTools]
- Project/internship benchmarking + unit-testing methodology.
- System/testing scenario: a stock-market system processing **gigabytes/minute** — design the testing strategy.
- SQL: INNER JOIN and GROUP BY queries.
- OS/DBMS: ACID properties; synchronization; deadlock detection/prevention scenarios.

---

## Experience 7 — "FORESIGHT(2025) | Internship at D.E. Shaw" (Shahil Gupta, Jun 4 2025) · Tech Development Intern, IIT KGP (Mech + FinEng), SELECTED
Link: https://medium.com/@swgiitkgp/foresight-2025-internship-at-d-e-shaw-shahil-gupta-025cf90e810d
Loop shape: 3 rounds — OA (3 timed problems) → Technical 1 → Technical 2. Eligibility: non-circuital ≥8.0, circuital ≥7.5.

### Round 1 — OA, 3 problems each own timer [DSA]
- Q1 easy, maps-based (25 min).
- Q2 medium, "LR dynamic programming (LR DP)" (30 min).
- Q3 hard, binary search (35 min).
- Outcome: solved first two fully; passed majority of test cases on the third. Note: "DE Shaw assessments are generally considered more challenging than those of other companies."

### Round 2 — Technical 1, code on PAPER [DSA] [LLD]
- Q1 (verbatim): "Advanced DP problem involving output printing" — like CSES Coin Combinations but the "k-th lexicographically smallest permutation that sums up to the target value (x)."
- Q2: "Relatively straightforward optimisation problem."
- Q3: OOP fundamentals.

### Round 3 — Technical 2, discussion + paper coding [DSA] [LLD] [Behavioral]
- Q1: "Simple DP question similar to the Frog Jump problem from AtCoder."
- CV discussion — his "Research Consultant at WorldQuant" role steered talk toward quantitative strengths.
- Advice (verbatim): "practice coding on a whiteboard or paper" since some interviews "might require you to write code without an IDE"; get CV reviewed; know your projects for "detailed discussions."

---

## Experience 8 — "FORESIGHT(2022): Summer Internship at DE Shaw" (Vinit Raj, Jul 5 2022) · Summer Intern (software), IIT KGP (3rd-yr CSE), SELECTED
Link: https://medium.com/@swgiitkgp/foresight-2022-summer-internship-at-de-shaw-vinit-raj-fc9ae42e3f42
Loop shape: 3 rounds — Online coding (HackerRank) → Interview 1 → Interview 2.

### Round 1 — Online coding, HackerRank [DSA]
- 3 DSA questions, "solving two were sufficient to move on"; increasing difficulty. Codeforces practice recommended.

### Round 2 — Interview 1 [DSA]
- DSA-focused.

### Round 3 — Interview 2 [LLD] [DBMS]
- Topics (verbatim): "OOPS, SQL, ProbStat, DSA" — SQL and probability-statistics only surfaced because candidate indicated knowledge.
- Lesson: weak SQL/OOP/ProbStat prep caused stumbling; strong OA performance offset it.

---

## Experience 9 — "FORESIGHT(2023): Summer Internship at DE Shaw" (Jothi Prakash, Jun 23 2023) · Summer Intern, IIT KGP (4th-yr, EECE dual), SELECTED
Link: https://medium.com/@swgiitkgp/foresight-2023-summer-internship-at-de-shaw-jothi-prakash-1b60947c962f
Loop shape: OA (3 timed problems, all three needed to advance) → interview(s). _Prep-strategy-heavy; lighter on verbatim questions._

### Round 1 — Online coding, 3 independent timed questions [DSA]
- Types: adhoc, greedy, DP; difficulty ~1400–1700 Codeforces. Time does not carry between questions. **Only candidates solving all three advanced.**

### Round 2 — Interview [LLD] [OS]
- Topics: OOP, Operating Systems. Note (verbatim gist): OS "came up significantly in interviews." Target: "solve ~1800 rated problems on Codeforces with minor help."

---

## Experience 10 — "#2 Software Developer at D E Shaw & Co" (Cdc Companion / Abhinandan De, Mar 21 2022) · Software Developer, IIT KGP, SELECTED
Link: https://cdc-companion.medium.com/software-developer-at-d-e-shaw-co-a6c8c3bc53e4
Loop shape: 3 rounds — OA (HackerRank, 3 problems) → Technical 1 → Technical 2. No HR round.

### Round 1 — OA, HackerRank [DSA]
- 3 problems (2 easy-med, 1 med-hard); partial credit still shortlisted.

### Round 2 — Technical 1 [DSA] [DBMS]
- Multiple algorithmic problems (exact wording not given) + one SQL problem (verbal). Only 1 of 3 algo problems needed full code; pseudo-code sufficed for the rest.
- Lesson (verbatim): "I ensured that I adequately communicated with the interviewer and understood the questions" before coding.

### Round 3 — Technical 2 [DSA] [LLD]
- Algorithmic questions + intermediate C++ with OOP focus. Outcome: selected. (Recommends CF/CodeChef rating ~1800–1900+.)

---

## Experience 11 — "DE-Shaw Interview Experience" [MTS-1] (Chandan Agrawal, Jul 8 2022) · MTS-1 lateral (ex-Infosys, 2020 grad, Tier 3/4), off-campus via LinkedIn referral, REJECTED
Link: https://medium.com/@chandanagrawal23/de-shaw-interview-experience-52a9ca0a8cce
Loop shape: 2 rounds reached — OA (HackerRank, 90 min) → DSA interview 1. Bangalore. No formal rejection notice.

### Round 1 — OA, HackerRank, 90 min [DSA]
- 3 problems: one Easy, one Easy-Medium, one Medium.

### Round 2 — DSA interview 1, virtual, 1h [DSA] [LLD] [DevTools]
- Intro + Java/OOP concepts + software-testing questions.
- Coding Q (verbatim): "Find smallest value [that cannot be] represented [as] sum [of a] subset [of the] given array" (candidate noted the interviewer pulled it from GeeksforGeeks).
  - Approach: tried DP (can sum X be formed?); interviewer hinted a **sorting** approach; candidate struggled to proceed after the hint. Outcome: assumed rejection (no callback).
- Lesson: a rare **rejection** data point — the sorted-array greedy insight (answer initialized to 1, extend reachable range) was the intended solution he missed.

---

## Experience 12 — "D.E shaw Senior Member Technical Staff — Frontend interview experience" (Prikshit Chawla, Aug 14 2024) · Senior MTS (Frontend), SENIOR LEVEL
Link: https://medium.com/@prikshit8/d-e-shaw-senior-member-technical-staff-frontend-interview-experience-221177f9ae06
Loop shape: 4 rounds, machine-coding + system-design heavy. _Question titles only; no follow-ups/outcome given._

### Round 1 — Machine coding [LLD] [DevTools] [Python-N/A→JS]
- "infinite scroll and useThrottle hook implementations"; "promise polyfill."

### Round 2 — Machine coding [LLD]
- "optimise api calls on search input box"; "useDebounce hook."

### Round 3 — System design (frontend) [SD] [LLD]
- "folder structure / reddit nested comments."

### Round 4 — Machine coding + optimization [LLD] [DSA] [SD]
- "promise.all polyfill"; "Maximum of minimum for every window size" (classic stack DSA); "how will you optimise any react app."

---

## Experience 13 (PARTIAL) — "Schrödinger (D.E. Shaw) Interview Experience (On-Campus)" (Pranshu Tripathi, Nybles) · Intern, on-campus
Link: https://medium.com/nybles/schr%C3%B6dinger-d-e-shaw-interview-experience-on-campus-c245409d9990
_Article body would not render through the fetcher across 3 attempts (Medium returned only navigation chrome). Only these fragments from search snippets are reliable — treat as indicative, not a full capture._
- Loop shape: **1 coding round + 2 interview rounds**, fully eliminative, **no HR round**. Coding round on HackerRank, **2 coding problems**.
- [OS]: questions on "Dead Lock, semaphores and scheduling algorithms."
- [LLD]/[DBMS]: "Abstraction, Inheritance, Runtime Polymorphism" and "Transactions." Interviews were "a combination of DSA and Subjects."
- Prep the author cited: OS, OOP, DBMS in the 2–3 months before recruitment.

---

## Non-experience Medium sources (context only, not candidate loops)
- **"DE Shaw Interview Questions"** (T Z J Y, Jan 15 2024) — a compiled/online question list, not a personal loop. Only fully-quoted item: **"Explain the term checksum error correction?"** [Networks]. Also lists generic problem-solving prompts. Link: https://medium.com/@tzjy/de-shaw-interview-questions-ce63438f1341
- **"How to Ace the DE Shaw Interview" (ex-recruiter)** (Marcus Palmer, Jan 19 2024) — generic Fortune-100 guide; describes phone-screen → in-person (technical + case + behavioral). Behavioral samples (verbatim): "Describe a challenging project you worked on."; "Tell us about a time you failed and what you learned."; "Explain a complex concept to someone non-technical." Does NOT name DSA/OS/DBMS tracks. [Behavioral]. Link: https://useinterviewstudy.medium.com/how-to-ace-the-de-shaw-interview-written-by-an-ex-de-shaw-recruiter-d803b3a37ee4

---

## Cross-track index

- **[DSA]** — Every experience. Greedy (permutation cycles, next-greater-with-same-digits, ~1600 CF), DP (bitmask, LR-DP, digit DP, DP-on-trees, coin-combinations k-th lexicographic, frog jump, max-sum square submatrix, Catalan/binary-tree count), two-pointers (3-array tuples, Pythagorean triplet, rainwater), stacks (stock span, max-of-min per window), sliding window (parking roof, longest-1s-with-k-flips), graphs (connected components, critical connections/bridges), backtracking (rat in a maze), binary search (effective string length, hard OA problem), sorting + custom comparators (largest concatenation), O(1)-ops data-structure design (Exp 4, 5), lexicographically-minimum string. [Exp 1–12]
- **[OS]** — Threads vs processes; paging; heap vs stack; scheduling; semaphores; deadlocks. Repeatedly emphasized ("DE Shaw asks a lot of OS"). [Exp 1, 4, 6, 9, 13; MCQs in 3, 5]
- **[Concurrency]** — Concurrency vs parallelism (+ hardware), synchronization, lock types, data races, compound instructions, cache↔critical-section interaction, thread pools for request bursts. [Exp 1, 4, 6]
- **[LLD]/OOP** — Runtime polymorphism, vptr/vtable, virtual destructors, inheritance, abstraction; STL/collection internals (HashMap, map/set, ArrayList vs Vector); definition vs declaration; size-of-object without sizeof; design-a-data-structure; C++/Java OOP depth; frontend machine-coding (hooks, polyfills, debounce/throttle). [Exp 1, 3, 4, 5, 6, 7, 8, 10, 11, 12, 13]
- **[DBMS]** — SQL (INNER JOIN, GROUP BY, aggregates/ROUND), transactions, ACID; ProbStat-adjacent. [Exp 2, 3, 5, 6, 8, 10, 13]
- **[SD]** — Request handling at scale / thread pools; codepair chat-window design; GB/min stock-data testing strategy; frontend nested-comments/folder-structure & react-app optimization. [Exp 1, 2, 6, 12]
- **[Networks]** — "What happens when you type a URL"; checksum/error correction; sockets for real-time. [Exp 2, 3, 5; T Z J Y list]
- **[Behavioral]** — HR rounds (communication, optimism, priorities); project cross-questioning; recruiter-guide STAR prompts. [Exp 1, 2, 3, 5, 7; Marcus Palmer]
- **[DevTools]** — Unit testing / code coverage / mutation scores; testing methodology for high-volume systems (QTE loop + others). [Exp 2, 6, 11, 12]
- **[Python]** — Not a named track; OA problems are language-agnostic, candidates code in C++/Java. (No genuine Python-specific DE Shaw round found on Medium.)
- **[AI] / [Infra] / [Auth]** — Absent from the Medium corpus for DE Shaw SWE loops.
