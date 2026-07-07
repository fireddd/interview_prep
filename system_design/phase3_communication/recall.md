# Recall — Phase 3: Communication

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track system_design/phase3_communication`.

## Day 10 — API Design: REST, Pagination, Idempotency, Versioning
- Q: Why does cursor/keyset pagination beat OFFSET at scale, and what's the cost?
  A: Each cursor page is an index SEEK + range scan — cost independent of depth —
     and it's STABLE under concurrent inserts. OFFSET is O(offset) and shifts the
     window (dupes/skips). Cost: cursors only go next/prev and need a unique,
     ordered key.
- Q: Which HTTP method needs idempotency keys, and why not the others?
  A: POST (create / non-idempotent action) — each call is a new effect. PUT is
     already idempotent (full replace, same end-state); GET/DELETE are safe. The
     network can drop a response after the work is done, so the client retries.
- Q: How does an idempotency key make a retried charge safe — the three cases?
  A: Store key → saved response on first call. Same key + same body → REPLAY the
     stored response (no re-execution). Same key + different body → 409. This
     turns at-least-once delivery into effectively-once EFFECT (Stripe's model).
- Q: 401 vs 403, and 409 vs 429 — what does each signal?
  A: 401 = "who are you?" (authN) vs 403 = "I know you, no" (authZ). 409 =
     conflict / idempotency clash; 429 = too many requests (carries Retry-After).
     Never return 200 with an error body — proxies/clients branch on the status.
- Q: REST vs gRPC vs GraphQL — pick each by use case.
  A: REST for cacheable public edges (HTTP verbs+status); gRPC for internal
     low-latency east-west (binary + HTTP/2, needs codegen); GraphQL to aggregate
     many resources for diverse clients (watch caching + N+1).

## Day 11 — Message Queues & Streaming
- Q: Queue vs log — what happens to a message on read, and who tracks position?
  A: Queue (SQS/RabbitMQ): delivered then DELETED, broker tracks per-message state
     — work distribution. Log (Kafka/Kinesis): append-only, RETAINED; each
     consumer tracks its own OFFSET, so many readers replay independently.
- Q: Where is order guaranteed, and how do you keep related events ordered?
  A: Order holds WITHIN a partition, never across. Co-locate things that must stay
     ordered under one PARTITION KEY (all of user 42's events hash to one
     partition). Parallelism in a group is capped by the partition count.
- Q: The delivery trilemma — name the three and the common default.
  A: At-most-once (commit-then-process, can LOSE), at-least-once
     (process-then-commit, can DUPLICATE — the common default), exactly-once
     (needs transactions). Make consumers idempotent to survive the default.
- Q: How do you actually get exactly-once, and why is "exactly-once on the wire" a myth?
  A: Exactly-once EFFECT = at-least-once DELIVERY + idempotent/deduped sink. The
     2-generals/FLP result means you can't get it free on the network — you get it
     by replaying duplicates into a sink that applies each once.
- Q: In a log, how does backpressure show up, and what does a DLQ prevent?
  A: Backpressure = consumer LAG (log_end − committed) — a slow consumer never
     blocks producers or other consumers, it just catches up within retention. A
     DLQ isolates a poison pill after N retries so it can't block the partition.

## Day 12 — Real-Time Delivery
- Q: Climb the transport ladder from simplest to most capable, with the tradeoff.
  A: Short poll (simple, laggy ~interval) → long poll (near-real-time over HTTP,
     connection churn) → SSE (one-way resumable stream) → WebSocket (full-duplex,
     low latency, but stateful and needs its own LB/heartbeat).
- Q: Push vs pull fan-out — cost profile of each, and what forces a hybrid?
  A: Push (fan-out-on-write) = cheap reads / expensive writes, best for real-time
     to online users. Pull (fan-out-on-read) = cheap writes / expensive reads. The
     celebrity problem (100M followers = 100M-write storm) forces a hybrid.
- Q: How is per-topic ordering enforced, and how does a reconnecting client resume?
  A: The server stamps a monotonic per-topic SEQUENCE; clients apply in seq order
     and detect gaps (request resend). Each subscriber keeps a CURSOR (last seq);
     on reconnect it replays from there — SSE Last-Event-ID / WebSocket resume.
- Q: How is presence tracked, and why is it "soft state"?
  A: Heartbeat + TTL: a client pings; "online" = pinged within the TTL, else
     offline. It's best-effort soft state (inject the clock so it's testable).

## Day 13 — Rate Limiting
- Q: Why is token bucket the industry default, and how does leaky bucket differ?
  A: Token bucket is O(1) state and allows BURSTS up to capacity, then settles to
     the refill rate. Leaky bucket instead SHAPES to a perfectly smooth outflow
     (buffers/drops bursts) — pick it when downstream needs a steady rate.
- Q: What is the fixed-window boundary-burst flaw, and what fixes it in O(1)?
  A: A client sends `limit` at 0:59 and `limit` at 1:00 → 2x the limit in a ~1s
     span. Sliding-window COUNTER fixes it in O(1) by weighting the previous
     window's overlap (sliding-window LOG is exact but O(requests/window) memory).
- Q: Distributed rate limiting is which tradeoff, and the two ends?
  A: Accuracy vs cost. Shared atomic counter (Redis INCR) = globally exact but a
     round-trip per request + a hot SPOF. Local per-node buckets = fast but admit
     up to N×limit (over-admission). Name the tradeoff — that's the exam answer.
- Q: What trick makes the "shared" contention largely disappear?
  A: Shard the limit by KEY (per-user / per-API-key) so each key's counter lives
     on ONE owner node (sticky routing / consistent hashing). The global-counter
     contention mostly vanishes.
