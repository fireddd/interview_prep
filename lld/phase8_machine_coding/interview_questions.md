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

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / GeeksforGeeks. The follow-up "twist" — usually 'now make it run / thread-safe / handle this edge case' — is what's actually graded._

- "Design a parking lot: multiple levels/rows, motorcycle & car types; implement park/unpark/search." — Uber (Day 35)
  - ↳ Twist: they grade whether the code actually RUNS in the time remaining — get to working code; don't burn 40 minutes on class diagrams. (Machine coding is Uber's signature — clean OOP under time pressure, not a design discussion.)
- "Platform / train scheduling: N platforms, M trains with arrival + halt durations; assign a platform & time, make a train wait when all platforms are occupied, and retrieve which train is on a given platform at a given time." — Uber
  - ↳ Twist: it's Meeting Rooms III wearing an OOP costume — model it, don't just solve the interval problem.
- "Design an in-memory cache: add / remove / get plus getRandom() over key-value pairs in O(1), optimized for time and space." — Uber (Day 64)
  - ↳ Twist: then extend it to safe concurrent access from multiple threads.
- "Debt-simplification / Splitwise settlement: many people pay through the day; compute the minimal set of transactions to settle up." — Uber (Day 39)
- "Implement core Linux filesystem commands (mkdir / ls / cd-style tree) in ~45 min, then debug the edge cases." — Uber (Day 72)
- "Email-schedule engine: given users {name, plan, begin_date, duration}, send a welcome email on start, a warning 15 days before expiry, and an expiration email on expiry. Part 2: handle plan changes. Part 3: handle renewals / extensions." — Stripe
  - ↳ Twist: clean state classification and correct business rules beat cleverness; the parts unlock sequentially.
- "Design a payments API that never double-charges on a retry." — Stripe (Day 60)
  - ↳ Twist: idempotency keys; name fields so a developer guesses right without docs; return error responses a client can ACT on, not just a 400; version the API for client migration.
- "Given a stream of credit-card transactions (user_id, amount, timestamp), detect suspicious users with more than 3 transactions in any 1-minute window." — Stripe (Day 40)
  - ↳ Twist: sliding-window + hashmap to get to O(n).
- "Build a simple Identity & Access Management (IAM) component / blur-redact credit-card numbers from logs." — Stripe
- "Implement an M×N tic-tac-toe class with move(i,j) that updates the board, displays it, and checks for a win." — Databricks (Day 46)
  - ↳ Twist: live extension — add an isAI parameter for a single-player AI mode.
- "Implement an iterator that returns a snapshot of the current set — adding or removing elements must NOT affect existing iterators." — Databricks
  - ↳ Twist: optimize space with multiple concurrent snapshots (copy-on-write / versioning).
- "Design a hierarchical file system from scratch (no existing blob/object store): tree, path resolution, dir/file nodes." — Databricks (Day 72)
  - ↳ Twist: variant — recursively count encrypted vs. unencrypted files in the tree, optimized.
- "Implement an efficient logger that processes messages in a queue (optimization-focused; 'not on LeetCode')." — Databricks (Day 42)
- "Find the top-K most frequent words in a stream of text under a fixed memory budget." — Databricks
  - ↳ Twist: streaming under bounded memory — count-min sketch / min-heap, with a memory-vs-accuracy tradeoff.
- "Design a data structure supporting add / delete / search / getRandom in O(1)." — DE Shaw (Day 64)
