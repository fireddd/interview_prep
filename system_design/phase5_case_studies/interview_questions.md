# Interview Questions — phase5_case_studies

_System Design (HLD) case studies. Firm-attributed questions are representative of the firm's STYLE, not verbatim; day numbers point to the prep file that prepares you for each question._

- "Design a URL shortener like bit.ly. How do you generate short keys uniquely at scale without a collision check on every write?" — Amazon (Day 18)
- "For a URL shortener, walk me through counter-based vs hash-based key generation and the read-path caching. Why is base62 the right encoding?" — Stripe (Day 18)
- "Your shortener must survive a single global counter becoming a write bottleneck. How do you keep keys unique while distributing id generation?" — Google (Day 18)
- "Design a rate limiter that works across a fleet of API servers. Where does the counter live and why must check-and-increment be atomic?" — Stripe (Day 19)
- "Compare fixed-window, sliding-window-log, and sliding-window-counter rate limiting. Which would you ship and why?" — Cloudflare-style infra team (Day 19)
- "A fixed-window limiter lets a user do 2x the limit at the window boundary. Show the scenario and fix it cheaply." — Amazon (Day 19)
- "Design Twitter's home timeline. Walk fan-out-on-write vs fan-out-on-read and justify your default from the read/write ratio." — Meta (Day 20)
- "How does a feed system handle a celebrity with 100M followers? Design the hybrid fan-out and prove the read cost stays small." — Uber (Day 20)
- "When a user unfollows someone or a post is deleted, what happens to precomputed feeds? Design the reconciliation." — Meta (Day 20)
- "Design WhatsApp. How do you guarantee message ordering within a conversation and deliver to offline users?" — Meta (Day 21)
- "Walk the sent/delivered/read receipt state machine and how at-least-once delivery avoids showing duplicate messages." — Amazon (Day 21)
- "Design group messaging for up to 1000 members. Where is the fan-out cost and how do you contain it?" — Meta (Day 21)
- "Design Uber's 'find nearby drivers'. Why not a SQL radius query, and how does a geohash index make it fast?" — Uber (Day 22)
- "A driver is just across a geohash cell border from the rider. How does your nearby search still find them?" — Uber (Day 22)
- "Two riders request at the same corner and both see the same nearest driver. How do you prevent a double-booking?" — Lyft (Day 22)
- "Drivers ping location every few seconds — 750k writes/sec. What data structure holds live positions and how do you shard it?" — DE Shaw (Day 22)
- "Design a notification system that dispatches over push, email, and SMS. How do you guarantee a notification is sent exactly once despite retries?" — Amazon (Day 23)
- "Your SMS provider starts returning 429s and timeouts. Design the retry-with-backoff policy and say what you must NOT retry." — Stripe (Day 23)
- "Design multi-channel notifications with per-user preferences and rate limits. How do you keep a down channel from stalling the others?" — Airbnb (Day 23)
- "Design search autocomplete for a billion queries a day. What structure serves top-k completions for a prefix in single-digit milliseconds?" — Google (Day 24)
- "How do trending/new terms show up in autocomplete? Design the freshness pipeline and the cost tradeoff." — Amazon (Day 24)
- "Your autocomplete trie is too big for one machine. How do you shard it and route a query?" — Meta (Day 24)
- "Design a distributed web crawler. How do you guarantee at-least-once fetching, avoid crawling the same URL twice, and stay polite to each domain?" — Google (Day 25)
- "Design a distributed job scheduler. A worker leases a job and crashes mid-run — how does the job still complete without being lost?" — Databricks (Day 25)
- "Your crawl frontier grows faster than workers can drain it during a link explosion. Design the backpressure." — Uber (Day 25)
- "Design a multi-tenant B2B SaaS platform. How do you guarantee one tenant can never read another tenant's data?" — Rippling (Day 25b)
- "One tenant's traffic is degrading everyone (noisy neighbor) — how do you isolate it? And how do you handle a 'whale' tenant too big for a shared shard?" — Databricks (Day 25b)
- "A new customer just signed up — walk me through onboarding a new tenant with zero downtime for existing tenants." — Rippling (Day 25b)
- "Design enterprise search over a company's internal documents (Drive, Slack, Jira) with permission-aware, ranked results." — Glean
- "Design an rsync/FTP-like chunked file-transfer system: chunk-based transfer, resumability, fault tolerance, and throughput." — Rubrik
- "Take one system — Twitter or Uber — end to end: requirements, capacity math, the scaling decision that math forces, and the one hard component in depth." — DE Shaw (Capstone)

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / GeeksforGeeks. Closer to actually-reported prompts than the style-representative list above; the interviewer's follow-up ("the twist") is the valuable part. `↳ Src` links point to the source Medium interview write-ups._

- "We need a system that can calculate dynamic pricing for every hexagonal zone in a city in near real-time" — i.e. a real-time surge-pricing engine over H3 hex zones (millions of GPS pings/sec, supply-vs-demand per zone, a multiplier output every ~30–60s, P99 < 5s, fallback to 1.0x on failure). — Uber (Day 22)
  - ↳ Src: [I Failed Uber's System Design Interview — Emily](https://medium.com/@emilyhustlenyc/i-failed-ubers-system-design-interview-last-month-here-s-every-question-they-asked-bdaf1bd6e64b)
  - ↳ Twist: how do you handle surge across city boundaries where hex zones overlap different regulatory regions (per-city caps)? "Your Flink job is global. How does it know which rules per hex?" And what if the Flink job crashes mid-calculation?
  - ↳ Lesson: candidate froze on the cross-region regulatory follow-up. Committee feedback (verbatim): "Strong system design fundamentals, but insufficient depth in cross-region system complexity and edge case handling." Prepare failure modes and multi-region/regulatory edge cases explicitly (asking about failure modes signals seniority), read Uber's eng blog (H3, Ringpop, Schemaless), and prep for the follow-up pressure — at Uber the SD round is often the de-facto Bar Raiser. A technique that helped: walk a rider's journey through the diagram to turn a static drawing into a "living system."
- "Design the Uber Eats homepage." — Uber (Day 22)
  - ↳ Src: [Uber SDE New Grad Recap — 5 Rounds to Offer (Program)](https://medium.com/@programhelp/uber-sde-new-grad-interview-recap-5-rounds-to-offer-6c851d5a3dda)
  - ↳ Twist: geo-based search, API design, SQL vs NoSQL, caching, and metrics; expected clear architecture with iterative refinement.
- "Design Google Calendar." — Uber (Day 21)
  - ↳ Src: [Uber SDE-2 FullStack Interview Experience — Mohit](https://medium.com/@mohitkr.mnnit/uber-sde-2-fullstack-interview-experience-834c8ddd3698)
- "Design a collaborative calendar application — API design, component architecture, tech choices, performance." — Uber (Day 21)
  - ↳ Src: [Uber SDE-2 Frontend Interview Experience — Jasir K](https://medium.com/@iamjaasi/uber-sde-2-frontend-interview-experience-40c1a7437cc0)
  - ↳ Lesson: interviewer wanted the "thought process when designing a large-scale application"; candidate got stuck initially but recovered by driving into performance optimization.
- "Design a file storage and backup platform." — Uber (Day 25)
  - ↳ Src: [Embracing Growth: My Uber SDE2 Interview Experience — Tanisha Singhal](https://medium.com/@singhaltanisha26/embracing-growth-my-uber-sde2-interview-experience-5a8c21197839)
  - ↳ Twist: clarify file volume/sizes, read/write patterns, RTO; distributed object storage with incremental backups + snapshots, consistency trade-offs, CDN, horizontal scaling, cross-datacenter replication.
  - ↳ Lesson: "System design isn't just technical knowledge — it's articulating your thought process and justifying decisions."
- "Design an in-memory cache like Redis: key-value store, eviction (LRU/TTL), concurrency, read/write optimization." — Uber
  - ↳ Src: [My Uber SDE-2 Interview Experience (Not Selected) — Surabhi](https://medium.com/@surabhimanit16/my-uber-sde-2-interview-experience-not-selected-but-worth-sharing-3c938e0625cb)
  - ↳ Lesson: candidate brought up CAP theorem for a single-node cache. Scope appropriately — partition tolerance is irrelevant on a single machine; don't reach for distributed-systems theory the problem doesn't call for.
- "Design a system similar to Booking.com or Airbnb." — Uber
  - ↳ Src: [Uber SDE-1 Interview Experience & Prep Strategy — The Research Nest](https://medium.com/the-research-nest/uber-sde-1-interview-experience-prep-strategy-eb3c486ebee6)
- "Design Uber dispatch / find-nearest-available-driver at ~2.5M location writes/sec: geospatial index (S2/geohash/H3), K-nearest query, then score candidates on ETA/utilization/acceptance probability." — Uber (Day 22)
  - ↳ Twist: a driver is just across a geohash cell border from the rider — does your search still find them?
- "Design Facebook Messenger." — Uber (Day 21)
  - ↳ Twist: the interviewer injects new requirements mid-round, forcing live schema/architecture revisions — practice evolving the design under change.
- "Design a ledger / double-entry bookkeeping service (or: design the APIs to store transactions and a transaction log)." — Stripe
- "Design an airline / multi-stop flight-booking system — explain the design from scratch." — DE Shaw
- "Design a Cricinfo-like live data-aggregation system." — DE Shaw
- "Design a real-time fraud-detection system: consume Kafka via Spark Structured Streaming, real-time feature engineering, model inference, Delta Lake ACID." — Databricks
  - ↳ Twist: cold-start, model freshness, late-arriving data, exactly-once.
- "Suppose an asset is currently quoted at $40,000. As a system developer, how would you design an automatic order placement logic? How would your system respond to a sudden large sell-off?" — Optiver
  - ↳ Src: [Optiver SDE Interview Experience 2026 — 3 Rounds (Program)](https://medium.com/@yourhome1106/optiver-sde-interview-experience-2026-3-rounds-6c3b6f85976c)
  - ↳ Twist: cover bid/ask spread dynamics, inventory risk, position limits, how spreads widen/narrow with order flow, and how the system throttles on a sell-off.
- "Two real-time streams (inventory + order): design a leaderboard service that pushes the most profitable orders in real time, kept sorted by profit." — Optiver
- "Design a Ticketmaster-like system handling very high concurrency." — Optiver
- "Design a matching engine / order book that processes large volumes with minimal latency and scales without degradation (price-time priority)." — IMC
