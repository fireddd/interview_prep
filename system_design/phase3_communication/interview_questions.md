# Interview Questions — phase3_communication (Communication & Data Flow)

_System Design (HLD) curriculum. Firm-attributed questions are representative of the firm's STYLE, not verbatim; day numbers point to the prep file that gets you ready for each one._

- "Design a paginated API for a feed with millions of rows. Why would you pick cursor pagination over OFFSET, and what breaks if the feed changes while a user pages?" — Stripe (Day 10)
- "Walk me through making a payment/charge endpoint safe to retry. What is an idempotency key, where do you store it, and what do you return on a replay vs a key reused with a different body?" — Stripe (Day 10)
- "When would you use gRPC instead of REST for a service, and when would GraphQL be the wrong choice?" — Google (Day 10)
- "Design the versioning strategy for a public API used by thousands of integrators. Which changes are backward compatible and which force a new version?" — Amazon (Day 10)
- "A client sees HTTP 401 sometimes and 403 other times. Explain the difference and when your API should return 409 or 429." — Uber (Day 10)
- "Why does gRPC-over-HTTP/2 beat REST-over-HTTP/1.1 on a chatty internal call path? Walk me through multiplexing, head-of-line blocking, and where proto's binary encoding actually earns its keep versus JSON." — Netflix (Day 10)
- "You need to add a field to a schema thousands of clients depend on. Which changes can old consumers absorb without redeploying, and which silently corrupt them? Give me the safe field-evolution rules for proto and for JSON." — Google (Day 10)
- "A single GraphQL request is firing hundreds of database queries. What's happening, and how do DataLoader-style batching and query-cost/depth limits keep one query from melting your backend?" — Meta (Day 10)
- "A create request kicks off work that takes 30 seconds. Design the API: 202 Accepted plus a status resource versus holding the connection open. How does the client learn the result, and how do you keep the whole thing retry-safe?" — Stripe (Day 10)
- "Design the order-events pipeline for a ride/delivery platform. Why Kafka over a queue, and how do you keep all events for a single trip in order?" — Uber (Day 11)
- "Explain the difference between at-most-once, at-least-once, and exactly-once delivery. How do you actually achieve exactly-once processing in practice?" — Confluent (Day 11)
- "In a Kafka consumer group, what limits your consumer parallelism, and what happens when a consumer is slower than the producer? Define consumer lag." — Confluent (Day 11)
- "Design a dead-letter-queue strategy. How do you keep one poison-pill message from blocking a partition, and how do you monitor and replay DLQ contents?" — Amazon (Day 11)
- "Compare a message queue and a distributed log. When does retention and offset-based replay matter, and when is a queue the better fit?" — LinkedIn (Day 11)
- "You commit the consumer offset before processing to be fast. What can go wrong, and what's the safer ordering?" — DoorDash (Day 11)
- "You decide to publish an event every time you commit a DB row. Why is dual-writing to the DB and to Kafka unsafe, and how does the transactional-outbox pattern get you no lost and no phantom events?" — Confluent (Day 11)
- "When do you turn a synchronous call into an async message, and what does the caller give up when you do? Once you've decoupled with a queue, how does backpressure ever surface back to the original client?" — Airbnb (Day 11)
- "Design the real-time delivery layer for a chat app. Compare long polling, SSE, and WebSockets and justify your pick." — Slack (Day 12)
- "Design a notification/feed fan-out system. When do you fan out on write vs on read, and how do you handle the celebrity problem?" — Meta (Day 12)
- "How do you guarantee message ordering within a chat room, and how does a client resume after a dropped connection without missing or duplicating messages?" — WhatsApp (Day 12)
- "Design presence (who's online) for millions of users. Why heartbeat + TTL, and what are the consistency limits of presence?" — Discord (Day 12)
- "A live-updates feature works over SSE but the product now needs the client to also send data. What changes, and what new scaling problems do WebSockets introduce?" — Google (Day 12)
- "You have 10M concurrent WebSocket connections. What breaks first, how do you shard the connections across gateway nodes, and how do you route a message to the exact node holding a given user's socket?" — Discord (Day 12)
- "Design a rate limiter for a public API. Compare token bucket, leaky bucket, and sliding window, and justify your default." — Cloudflare (Day 13)
- "Your fixed-window rate limiter lets clients exceed the limit around minute boundaries. Explain the flaw and how a sliding-window counter fixes it." — Stripe (Day 13)
- "Design a DISTRIBUTED rate limiter across 50 app servers enforcing a single global limit. What's the accuracy/cost tradeoff between a shared Redis counter and local buckets?" — Amazon (Day 13)
- "How would you rate limit per-API-key so that one abusive tenant can't starve others, and where does the counter for each key live?" — GitHub (Day 13)
- "Design the token-bucket limiter that fronts our matching-engine order gateway. It must allow short bursts but cap sustained rate — how do you size capacity vs refill rate, and how do you test it deterministically?" — Jane Street (Day 13)
- "You need effectively-once side effects across an idempotent HTTP API and an at-least-once event stream. Tie together idempotency keys and a deduped sink to explain how duplicates get absorbed end to end." — DE Shaw (Day 10, 11)
- "Design the end-to-end data flow for a live order-tracking screen: API for the initial fetch, a stream for updates, real-time push to the client, and a rate limiter in front. Where does each piece live?" — Uber (Day 10-13)
- "How do partitions in Kafka and per-topic sequence numbers in a pub/sub hub give you the same ordering guarantee — and the same limitation across partitions/topics?" — Confluent (Day 11, 12)

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / GeeksforGeeks. Closer to actually-reported prompts than the style-representative list above; the interviewer's follow-up ("the twist") is the valuable part. `↳ Src` links point to the source Medium interview write-ups._

- "Stripe needs to notify our merchants when an event happens in their account, like a successful charge or a failed subscription renewal. We do this via webhooks. Design a system that receives an internal event, finds the merchant's configured webhook URLs, and delivers the HTTP POST request to their servers." — Stripe (Day 11)
  - ↳ Src: [Every Question I was asked in Stripe's System Design Interview — Emily](https://medium.com/@emilyhustlenyc/every-question-i-was-asked-in-stripes-system-design-interview-f6f19c2e62d6)
  - ↳ Constraints given: 10,000 events/sec globally; high reliability; guarantee delivery *attempts* after internal acceptance.
  - ↳ Twist: merchant B's endpoint hangs 30s before timeout under a sale spike — how do you keep merchant C's healthy webhook from being blocked (per-merchant queue isolation / bulkheading / circuit breakers)? And prevent SSRF where a merchant points the URL at your internal network (including DNS-rebinding with a short TTL — resolve once at validation, force the HTTP client to connect to that IP, pass the domain only in the `Host` header)? And guarantee an event is never delivered more than once (at-least-once + receiver-side idempotency on a unique event ID)?
  - ↳ Lesson (verbatim): "A senior system design interview is not really about the boxes and arrows you draw in the first 10 minutes. It is entirely about the 40 minutes that follow." Rejected for weak reasoning about failure domains and abuse, not the initial architecture.
