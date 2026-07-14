# Interview Questions — phase8_machine_coding

_Machine-coding round prompts (90-120 min live builds), heavily weighted to Indian product firms. Each is phrased as a real submission task with a live extension. Day numbers point to the content/exercise (or cross-referenced classic) that prepares you._

- "Machine coding (90 min): design a digital wallet that lets users add money, pay merchants, and transfer peer-to-peer, all in-memory. Then the interviewer asks you to make every debit idempotent so a retried UPI request never double-charges." — PhonePe (Day 60)
- "Machine coding (90 min): build a payments service with a wallet ledger, then the interviewer asks you to add a rate limiter so a user cannot fire more than N transactions per second." — PhonePe (Day 60, 40)
- "Machine coding (120 min): implement a wallet with a double-entry ledger and balance invariants. Then add refunds and prove the ledger still nets to zero." — CRED (Day 60)
- "Machine coding (90 min): design a payment gateway abstraction over multiple methods (wallet, card, UPI), then add idempotency keys and a retry-safe capture step." — Razorpay (Day 60)
- "Machine coding (90 min): build an e-commerce order service over an in-memory inventory that reserves stock atomically. Then the interviewer asks you to handle concurrent orders on the last unit without overselling." — Flipkart (Day 61)
- "Machine coding (120 min): design order placement with cart, inventory reservation, and order lifecycle. Then add order cancellation that releases reserved stock." — Meesho (Day 61)
- "Machine coding (90 min): implement a coupon/offer engine supporting flat, percentage-with-cap, and free-delivery coupons. Then the interviewer asks you to pick the single best coupon for a cart, and later to allow stacking of two." — Flipkart (Day 62)
- "Machine coding (90 min): build an offer engine with eligibility rules (minimum order value, first-order-only, category-specific). Then add a new BOGO offer type without touching existing code." — Meesho (Day 62)
- "Machine coding (90 min): design the checkout coupon flow for a food order. Then the interviewer asks you to add a time-bound happy-hour discount." — Swiggy (Day 62)
- "Machine coding (120 min): design a ride-hailing system that matches a rider to the nearest available driver and manages the trip lifecycle. Then add surge pricing during high demand." — Ola (Day 63)
- "Machine coding (120 min): build cab booking with driver matching and fare calculation. Then the interviewer asks you to support pooled rides sharing one vehicle." — Uber India (Day 63)
- "Machine coding (90 min): implement bike-taxi matching with a driver-allocation strategy. Then add driver cancellation and re-matching to the next-nearest driver." — Rapido (Day 63)
- "Machine coding (90 min): design an in-memory key-value store supporting get/set/delete with per-key TTL expiry. Then the interviewer asks you to add an LRU eviction policy under a size cap." — Meesho (Day 64)
- "Machine coding (120 min): build a KV store, then add transactions with BEGIN/COMMIT/ROLLBACK and nested transaction support." — Flipkart (Day 64)
- "Machine coding (90 min): design a notification system that sends order updates over SMS, push, and email via pluggable channels. Then add per-user channel preferences and a fallback channel." — Swiggy (Day 65)
- "Machine coding (90 min): build a multi-channel notification service using the Observer pattern. Then the interviewer asks you to add rate limiting and de-duplication so a user isn't spammed for the same event." — Zomato (Day 65)
- "Machine coding (90 min): design notifications with templating and priority. Then add retry-with-backoff for a failing channel." — Zepto (Day 65)
- "Machine coding (120 min): implement an in-memory job scheduler that runs tasks at fixed delays and fixed rates. Then the interviewer asks you to add cron-style scheduling and job dependencies." — Flipkart (Day 66)
- "Machine coding (90 min): build a task scheduler with a priority queue and worker pool. Then add retry policies and a dead-letter queue for permanently failing jobs." — Groww (Day 66)
- "Machine coding (120 min): design an order matching engine with a limit order book (price-time priority) supporting limit and market orders. Then the interviewer asks you to add order cancellation and partial fills." — Zerodha (Day 67)
- "Machine coding (120 min): implement a matching engine for a stock exchange. Then add support for IOC (immediate-or-cancel) and FOK (fill-or-kill) order types." — Groww (Day 67)
- "Machine coding (90 min): before any problem, walk me through how you'd budget your 90 minutes and what you'd clarify first. Then design a mini checkout on the spot." — Zepto (Day 59)
- "Machine coding (90 min): design Splitwise — track shared expenses among a group and simplify who-owes-whom. Then the interviewer asks you to add unequal (percentage/share) splits." — Flipkart (Day 39)
- "Machine coding (90 min): implement Snake & Ladder for N players with dice, then add configurable board size and multiple snakes/ladders from a config." — Flipkart (Day 38)
- "Machine coding (90 min): design a rate limiter and implement token-bucket, then the interviewer asks you to swap in a sliding-window algorithm behind the same interface." — Paytm (Day 40)
- "Machine coding (90 min): build a thread-safe in-memory logger with levels and pluggable sinks (console, file), then add async buffered logging." — Paytm (Day 42)
- "Machine coding (90 min): design an ATM state machine (insert card → PIN → select → dispense) with a cash-dispenser that minimizes notes. Then add a withdrawal daily-limit check." — Paytm (Day 43)
- "Machine coding (90 min): implement a vending machine as a state machine handling coin insertion, selection, dispense, and refund. Then add an inventory-empty and exact-change-only state." — Razorpay (Day 44)
- "Machine coding (120 min): design a movie ticket booking system with seat selection and concurrent booking prevention. Then the interviewer asks you to add a seat-hold timeout that releases unpaid seats." — Zomato (Day 45)
- "Machine coding (90 min): implement Tic-Tac-Toe for a 3x3 board with win detection, then generalize to an NxN board with a K-in-a-row win condition." — Ola (Day 46)
- "Machine coding (120 min): the quick-commerce capstone — build a checkout that composes inventory reservation, a coupon engine, wallet payment, an order state machine, and multi-channel notifications. Then the interviewer adds a new payment method and a new notification channel live." — Zepto (Day 59, 60, 61, 62, 65)
- "In 90 minutes, build a running HTTP server exposing REST APIs for a small domain, then defend your design, tradeoffs, and how you'd scale it." — Rippling (Day 59)
- "Implement a rules engine that evaluates a set of rules against input events, with clean, extensible OOP (SOLID)." — Rippling (Day 62)
- "Parse a stream of payment events into structured records, aggregate by customer, and correctly handle refunds, duplicates, and invalid rows." — Stripe (Day 60)
- "Implement idempotent retry logic for a client consuming a paginated API with intermittent errors." — Stripe (Day 60)
- "Merge two divergent records (remote + local): combine non-conflicting fields, prefer remote on conflict, and ship it with unit tests." — Glean (Day 64)
- "Build a simplified spreadsheet engine: getCell/setCell, formula evaluation with cell references, and circular-dependency detection via DFS. Then optimize getCell to O(1)." — OpenAI (Day 82)
- "Implement a versioned (time-based) key-value store: set(key, value, timestamp) and get(key, timestamp) returning the latest value at or before the timestamp. Then make it thread-safe, and persist to a file without using a JSON library." — OpenAI (Day 64)
- "Design an in-memory database supporting CREATE, INSERT, WHERE-filtered SELECT, and JOINs." — OpenAI (Day 64)
- "Implement a multi-level in-memory database across escalating stages: SET/GET/DELETE → filtered scans by prefix → TTL/expiry with timestamps → backup and restore." — Anthropic (Day 64)
- "Implement Unix path resolution (`cd` with `.`, `..`, and absolute paths) including symlink cycle detection." — OpenAI (Day 72)
- "Machine coding: implement a multi-threaded stock-trading system with strict thread-synchronization and thread-safety." — Uber (Day 67)
- "Design a cache, then extend it so the caller selects the eviction policy via a strategy/inheritance (pluggable methods)." — Rubrik (Day 64)

## Firm × Problem coverage matrix

_Compiled from commonly reported machine-coding rounds at each firm. "Most-asked problems" are the recurring themes; day refs point to the file that prepares you._

| Firm | Most-asked problems | Day refs |
| --- | --- | --- |
| Flipkart | Splitwise, Snake & Ladder, order & inventory, coupon engine, KV store, job scheduler | D39, D38, D61, D62, D64, D66 |
| Meesho | Order & inventory, coupon/offer engine, in-memory KV store, rate limiter | D61, D62, D64, D40 |
| Swiggy | Notification system, coupon engine, order service, ride/delivery matching | D65, D62, D61, D63 |
| Zomato | Notification system, coupon engine, order service, movie/slot booking | D65, D62, D61, D45 |
| PhonePe | Digital wallet, idempotency, rate limiter, notification system | D60, D40, D65 |
| Paytm | Digital wallet, rate limiter, logger, ATM | D60, D40, D42, D43 |
| Razorpay | Wallet/ledger, idempotency, payment methods, vending-machine state machine | D60, D44 |
| CRED | Wallet/ledger, idempotency, refunds, notification system | D60, D65 |
| Groww | Order matching engine, job scheduler, wallet | D67, D66, D60 |
| Zerodha | Order matching engine, limit order book, wallet | D67, D60 |
| Ola | Ride-hailing/cab booking, surge pricing, Tic-Tac-Toe | D63, D46 |
| Uber India | Ride-hailing/cab booking, pooled rides, matching strategy | D63 |
| Rapido | Ride-hailing (bike-taxi) matching, driver re-allocation | D63 |
| Zepto | Quick-commerce checkout, notification system, coupon engine, machine-coding playbook | D59, D65, D62 |
| Rippling | Build-and-defend HTTP server + REST, rules engine (clean OOP) | D59, D62 |
| Stripe | Parse payment events, idempotent paginated-API client (no LeetCode) | D60 |
| OpenAI | Spreadsheet engine, versioned/time-based KV store, in-memory SQL DB, path resolution | D82, D64, D72 |
| Anthropic | Multi-level in-memory DB (escalating), re-implement DS from scratch + make concurrent | D64 |
| Glean | Conflict-resolution record merge with unit tests | D64 |
| Rubrik | Thread-safe multi-layer cache, pluggable-eviction cache, file system | D64, D72 |
| Uber | Multi-threaded stock-trading system, LRU/LFU cache, rate limiter | D67, D64, D40 |

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / GeeksforGeeks. The follow-up "twist" — usually 'now make it run / thread-safe / handle this edge case' — is what's actually graded. Items carrying a `↳ Src:` link trace to a first-person Medium interview write-up (2024–2026)._

- "Design a parking lot: multiple levels/rows, motorcycle & car types; implement park/unpark/search." — Uber (Day 35)
  - ↳ Src: [Uber L4 (Iqbalkhaniq)](https://khaniqbal.medium.com/uber-l4-interview-experience-5350c0e5918d) — verbatim ask was simply "design the parking lot"; 40 min class-diagram + feature discussion, 20 min coding entities/services.
  - ↳ Lesson (most-cited Uber machine-coding lesson): "couldn't run the code in the given time frame" — get to working code; don't burn 40 minutes on class diagrams. Machine coding is Uber's signature — clean OOP under time pressure, not a design discussion.
- "Schedule n trains on m platforms with arrival times and duration halts; return platform number and scheduling time; handle a waiting queue when all platforms are occupied; retrieve the train scheduled on a specific platform at a given time." — Uber (Day 66)
  - ↳ Src: [Uber L4 SDE-2 (Laxman)](https://medium.com/@laxmankumarmegwal/uber-interview-experience-l4-sde2-backend-december-2024-da0f059c230e) (verbatim); also a "train–platform scheduling system with runnable code" in [Uber New Grad (Program)](https://medium.com/@programhelp/uber-sde-new-grad-interview-recap-5-rounds-to-offer-6c851d5a3dda).
  - ↳ Twist: two priority queues (free platforms + scheduled trains) — it's Meeting Rooms III wearing an OOP costume. Jumping to code without planning produced non-working code, the round that sank the loop.
- "Design a cache system for Uber with operations: add key-value, remove key-value, get value by key, and get a random key-value pair — optimized for time and space." — Uber (Day 64)
  - ↳ Src: [Uber (Sonam)](https://medium.com/@sonamarora_75106/uber-interview-experience-4301dc961e5) (verbatim) — ≈ LeetCode Insert-Delete-GetRandom-O(1) (array + hashmap).
  - ↳ Twist: then extend it to safe concurrent access from multiple threads. ↳ Lesson: "It's not leetcode, it's an interview" — don't assume you'll clear the round because you solved a similar problem the day before.
- "Design a simplified version of Google Sheets or Excel: cells, formulas, dependencies, and updates." — Uber (Day 82)
  - ↳ Src: [Uber SDE-1 2025 (Guptaanshika)](https://medium.com/@guptaanshika2210/uber-sde-1-2025-interview-experience-6a7b856326e8) (verbatim); a parallel loop asked for "four functionalities of Google Sheets" and to lean on "dependency graph properties" — [Uber SDE-1 2025 (Quote)](https://medium.com/@quoteblogs/uber-sde-1-2025-interview-experience-8cf313833d1b).
  - ↳ Twist: cycle detection + update propagation is where it's won or lost. ↳ Lesson: "Clarify requirements before diving into code or design" — jumping straight to implementation sank this round.
- "Design a Car Showroom System: multiple car models, test-drive and purchase actions, add cars/models, log and query interactions, and suggest popular cars once interactions cross a threshold." — Uber (Day 59)
  - ↳ Src: [Uber on-campus (Sujal)](https://medium.com/@sujal21102004/my-uber-on-campus-interview-experience-8688ccde0938) — entities Car / CarModel / Showroom / Interaction; fumbled pointer handling + edge cases under time pressure.
- "Design APIs for an employee–manager relationship — `get(employee)`, `changeManager()`, `addEmployee()` — where at least 2 of the operations must be O(1)." — Uber (Day 59)
  - ↳ Src: [Uber SDE-2 (Surabhi)](https://medium.com/@surabhimanit16/my-uber-sde-2-interview-experience-not-selected-but-worth-sharing-3c938e0625cb)
  - ↳ Lesson: over-engineered with LLD-style code and lost the O(1) constraint — "clarity > beauty; solve the problem first."
- "Debt-simplification / Splitwise settlement: many people pay through the day; compute the minimal set of transactions to settle up." — Uber (Day 39)
  - ↳ Src: Splitwise-like app with the interviewer explaining the Strategy Pattern in [Uber SWE-I (Kashyap Rishi)](https://medium.com/@kashyaprishi/my-uber-software-engineer-i-interview-journey-off-campus-experience-f854609791f3); a bank-clearing-house transaction-netting variant ("reduce Ram→Sham 500, Sham→Priya 600, Sham→Ram 200") in [Uber (Sonam)](https://medium.com/@sonamarora_75106/uber-interview-experience-4301dc961e5).
- "Implement core Linux filesystem commands (mkdir / ls / cd-style tree) in ~45 min, then debug the edge cases." — Uber (Day 72)
  - ↳ Src: a "directory-based system requiring child-existence checks and command execution" where the naive HashMap was too slow and the interviewer pushed for a Trie — [Uber SWE-I (Kashyap Rishi)](https://medium.com/@kashyaprishi/my-uber-software-engineer-i-interview-journey-off-campus-experience-f854609791f3); a separate loop simply called it "File Systems" — [Uber Graduate (Yash)](https://medium.com/@ykhorja/from-preparation-to-progress-my-uber-graduate-2025-swe-interview-experience-26a7fcdf24e1).
- "Email-schedule engine: given users {name, plan, begin_date, duration}, send a welcome email on start, a warning 15 days before expiry, and an expiration email on expiry. Part 2: handle plan changes. Part 3: handle renewals / extensions." — Stripe
  - ↳ Src: the "Notification Scheduling System managing the entire lifecycle of a user subscription" with mid-cycle plan changes and concurrent events with strict priority — [Stripe SWE intern (Debjyoti)](https://medium.com/nybles/stripe-software-engineering-intern-interview-experience-off-campus-a83b30aabed4).
  - ↳ Twist: clean state classification and correct business rules beat cleverness; the parts unlock sequentially.
- "Design a payments API / refund endpoint that never double-charges on a retry." — Stripe (Day 60)
  - ↳ Src: build a refund endpoint with error handling and idempotency in [Stripe Backend (Kumar)](https://medium.com/career-drill/stripe-backend-engineer-checkout-if-you-crack-this-role-e0da6be325c3) — missed input validation + returned 500s instead of proper responses.
  - ↳ Twist: idempotency keys; name fields so a developer guesses right without docs; return error responses a client can ACT on (correct HTTP status, 400 vs 500); version the API for client migration.
- "Given a list of credit-card transactions (user_id, amount, timestamp), detect suspicious users who have more than 3 transactions in a 1-minute window." — Stripe (Day 40)
  - ↳ Src: [Stripe VO (ProgramHelp)](https://medium.com/@neat_lava_bear_388/stripe-vo-interview-experience-interview-experience-coding-system-design-behavioral-a7bf34b1abcb) (verbatim).
  - ↳ Twist: started O(n²) brute force; interviewer nudged to sliding-window + hashmap → O(n).
- "Build a simple Identity & Access Management (IAM) component / blur-redact credit-card numbers from logs." — Stripe
- "Implement an M×N tic-tac-toe class with move(i,j) that updates the board, displays it, and checks for a win." — Databricks (Day 46)
  - ↳ Src: [Databricks VO (Program)](https://medium.com/@programhelp/databricks-vo-full-interview-review-algorithm-is-easy-system-design-is-the-real-challenge-7723bc6ee018)
  - ↳ Twist: live extension — add an isAI parameter for a single-player AI mode.
- "Implement an iterator that returns a snapshot of the current set — adding or removing elements must NOT affect existing iterators." — Databricks
  - ↳ Src: maps onto the snapshot-isolation / time-travel machine-coding pattern in [Transactional KV deep-dive (Dilip Kumar)](https://dilipkumar.medium.com/design-and-implement-transactional-style-key-value-stores-a-deep-dive-into-time-travel-and-2c12a1d18eb3).
  - ↳ Twist: optimize space with multiple concurrent snapshots (copy-on-write / versioning).
- "Design a hierarchical file system from scratch (no existing blob/object store): tree, path resolution, dir/file nodes." — Databricks (Day 72)
  - ↳ Twist: variant — recursively count encrypted vs. unencrypted files in the tree, optimized.
- "Implement an efficient logger that processes messages in a queue (optimization-focused; 'not on LeetCode')." — Databricks (Day 42)
- "Find the top-K most frequent words in a stream of text under a fixed memory budget." — Databricks
  - ↳ Twist: streaming under bounded memory — count-min sketch / min-heap, with a memory-vs-accuracy tradeoff.
- "Design a data structure supporting add / delete / search / getRandom in O(1)." — DE Shaw (Day 64)
  - ↳ Src: "insert, delete, find and get random in O(1) time" in [DE Shaw CDC (Jothi Prakash)](https://medium.com/@suryan535/cdc-internship-de-shaw-9597bae7eb56); a "Design a DATA STRUCTURE with O(1) operations" round also in [DE Shaw off-campus (Sushant)](https://medium.com/@sushantiiita123/amazon-interview-experience-off-campus-cdb43af470d8).
  - ↳ Twist: interviewers follow up on internals — hash-function conflict resolution and STL `map`/`set` implementation (balanced BST / red-black tree).

**Abstract data-structure design ("design a `<made-up-name>`") — decode the ADJECTIVE, derive the structure from the operation profile (Day 59b)**
- "Design a StickyList." — Akuna Capital (Day 59b)
  - ↳ The whole test is the adjective, not the noun: "List" is generic (every container is a list); "Sticky" is the requirement. Pin it with a scenario — "if I hold a handle to X and erase a neighbour Y, is my handle to X still valid and pointing at X?" The likely reading is STABLE HANDLES → a slot map (contiguous storage + free-list + generational handles), NOT a plain vector (erase shifts indices, growth reallocates → handles invalidated) and NOT a naive node-based hashmap (throws away the cache locality you'd want at an HFT firm).
  - ↳ Twist / trap: candidates anchor on "List" → pick a vector for locality, then discover late that keyed access wants a map and run out of time. Recovery = resolve the ambiguity in the first ~5 min, commit, and land ONE complete design: representation + API + the invalidation contract ("erase invalidates only that handle") + Big-O per op + "when I'd switch to Z".
  - ↳ Live extension: add O(1) lookup by an external key on top → the vector+index-map hybrid (`dict{key→Handle}` over the slot map). Dissolves the "vector vs hashmap" false binary.
- "Design a data structure with O(1) insert, delete, and getRandom." — DE Shaw / common (Day 64, 59b) — same genre: the constraint set (not a domain) defines the ADT; the array + value→index map + swap-and-pop is the canonical answer.

**Trading-firm OA machine-coding (Optiver / IMC / HRT)**
- "Supermarket Checkout (event-driven simulation): track customers across numbered checkout lines; implement `OnCustomerEnter`, `OnBasketChange`, `OnlineService`, `OnLinesService`, and notify exits via `OnCustomerExit`. A customer cannot switch lines before exit; lines with smaller IDs are closer to the exit." — Optiver (Day 59)
  - ↳ Src: [Optiver SWE test 2024 OA (noinsights)](https://noinsights.medium.com/optiver-software-engineer-test-2024-c51cb8c14d61) (verbatim rules).
- "Lion Exhibition: manage lion entry/exit timing and return the list of our lions in the room that are at least as big as the biggest lion from competing teams, sorted alphabetically." — Optiver (Day 59)
  - ↳ Src: same OA. ↳ Lesson: heavy on data-structure selection + state tracking, not algorithm tricks; the specs take real time to parse.
- "Shown a class's output/code, guess what it is — it was an LRU cache — then implement it." — Optiver (Day 64)
  - ↳ Src: [Optiver CDC (Harshit)](https://medium.com/@harshitofficial99987/cdc-story-no-rocket-science-just-simple-stuff-2325dea9f7e2) (verbatim); recognize-then-implement variant in [Optiver (Devansh)](https://medium.com/@devanshladha.dl/beyond-resumes-and-rejections-c8378dbf48f3).
  - ↳ Lesson: recognize the classic LRU on sight and produce the *classical* hashmap + doubly-linked-list O(1) implementation — a `deque` version was marked "not efficient" ([Optiver low-latency CDC (Arudeep)](https://medium.com/@arudeep2005/my-cdc-story-67de45b5467b)).
- "Implement a custom stack supporting `push`, `pop`, `remove_lower(value)` (delete all elements strictly < value) and `remove_upper(value)` (delete all elements strictly > value); print the stack state after each operation." — IMC (Day 64)
  - ↳ Src: [IMC 2026 OA (Interviewshow)](https://medium.com/@interviewshow/imc-2026-oa-two-questions-hardcore-speedrun-74eae023b8df)
  - ↳ Twist: back the stack with a doubly-linked list + a value→node hash map so batch deletions stay O(1) per element removed; naive O(n) filtering on every `remove_*` fails the large cases.
- "Consonant Shift Cipher: shift consonants with correct z→b loopback, preserve original letter case (upper stays upper, lower stays lower), required O(len)² or better." — HRT (Day 59)
  - ↳ Src: [HRT OA walkthrough (Program)](https://medium.com/@programhelp/hrt-oa-4-question-full-ac-walkthrough-hudson-river-trading-online-assessment-7b4800ed02bf)
  - ↳ Lesson: the AC-killer is the fiddly case + wrap handling, not the algorithm — read the constraints before coding.
- "Maze with Portals: grid traversal where portals teleport you; detect infinite loops and obstacles via visited-state tracking." — HRT (Day 59)
  - ↳ Src: same OA — model state as (position [+ portal state]); a visited set prevents infinite portal cycles (BFS/DFS).
- "Maximum Embeddable Square Area: find the largest square that fits within building heights." — HRT (Day 59)
  - ↳ Src: same OA — binary-search-on-the-answer ("largest X satisfying a monotone predicate"); the OA also opens with a "Dice Score" simulation warm-up. All four AC in a hard 70-minute clock is the real filter.
