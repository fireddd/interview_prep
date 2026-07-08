# Pop Quiz — System Design, Phase 3 (Communication)

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech api_design`

<!-- FORMAT: `## Tech — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Tech` + number. -->

## API Design — `day_10_api_design.py`
1. REST vs gRPC vs GraphQL — the one-line trade-off of each, and when you'd pick it?
2. How do you model a REST API, and which HTTP method maps to which action on a collection vs an item?
3. Which methods are idempotent (PUT/PATCH/POST), and which one needs idempotency KEYS to be safe on retry?
4. What problem do idempotency keys solve, and how does the Stripe-style handler work (first call vs retry vs same-key-different-body)?
5. Offset vs cursor (keyset) pagination — why does cursor win at scale, and what's its cost?
6. Under a concurrent insert, what goes wrong with offset pagination that cursor avoids?
7. Name the status codes an interviewer wants right: 401 vs 403, 409, 429 — and the rule about returning 200.
8. What are the ways to version an API, and the rule for what changes are backward-compatible vs breaking?

## Message Queues & Streaming — `day_11_message_queues_streaming.py`
1. Queue vs log — the core distinction (what happens on read, consumers, ordering, replay)?
2. What is a partition, and what ordering guarantee does it give you? How do you keep related events ordered?
3. What is a consumer group, and what caps parallelism? What happens when you add a second group?
4. Define the delivery trilemma: at-most-once, at-least-once, exactly-once — mechanism for each (where the offset commit sits)?
5. How do you actually achieve exactly-once EFFECT, and why is "exactly once on the wire" a myth?
6. What is an offset, and how does the commit order determine at-most vs at-least-once?
7. How does backpressure manifest in a log vs a queue?
8. What is a dead-letter queue and what problem does it solve?
9. Which delivery semantic is the common default, and what must you make your consumers to survive it?

## Real-Time Delivery — `day_12_realtime_delivery.py`
1. Walk the transport ladder: short poll → long poll → SSE → WebSocket — the trade-off at each rung?
2. When do you pick SSE vs WebSocket?
3. Long polling — how does it work, and its cost at scale?
4. Push (fan-out-on-write) vs pull (fan-out-on-read) — the trade-off, and what forces a hybrid?
5. What is the "celebrity problem" and how do you handle it?
6. How do you guarantee ordering within a channel, and is there a global order across channels?
7. How is presence (who's online) tracked?
8. How does a client that was offline resume without gaps or duplicates?

## Rate Limiting — `day_13_rate_limiting.py`
1. Token bucket — how does it work, what does it allow, and why is it the default?
2. Token bucket vs leaky bucket — the key behavioral difference and when you'd pick leaky?
3. Fixed window — how does it work, and what's its flaw?
4. Sliding window log vs sliding window counter — the accuracy/memory trade-off?
5. How does the sliding window counter approximate the log, and what does it fix?
6. Distributed rate limiting: why do per-node local limits fail, and what's the accuracy/cost trade-off of the fixes?
7. What's the standard trick to make the "shared counter" contention largely disappear?
8. Summarize the algorithm comparison table: bursts / smoothness / memory / accuracy for each.

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## API Design
1. REST/JSON: ubiquitous, cacheable (HTTP verbs+status), human-debuggable, but over/under-fetches and needs many round-trips for nested data — pick for public/edge + caching. gRPC/proto: binary + HTTP/2 multiplexing + streaming, low-latency/high-throughput but needs codegen and isn't browser-native — pick for internal service-to-service (east-west). GraphQL: client asks for exactly the fields it needs in one request (kills over/under-fetch) but caching is hard and naive resolvers invite N+1 — pick for aggregating many resources for diverse frontends.
2. Model NOUNS (resources); the HTTP METHOD is the verb. Collection `/users`: GET lists, POST creates. Item `/users/{id}`: GET reads, PUT/PATCH updates, DELETE removes. Sub-resource `/users/{id}/orders` lists a user's orders.
3. PUT is idempotent (full replace — same body, same end-state); PATCH (partial) usually is but isn't required to be; POST is NOT idempotent (each call is a new effect). POST is exactly the one that needs idempotency keys to be safe on retry.
4. The network can drop the RESPONSE after the server already did the work; the client retries and (e.g.) charges the card twice. Fix: client sends an Idempotency-Key (a UUID per logical op). First call: run the operation, store key→response. Retry with same key + same body: REPLAY the stored response, don't re-execute. Same key + different body: 409 conflict. Keys expire after a window (e.g. 24h). Turns at-least-once delivery into effectively-once EFFECT.
5. Offset (`LIMIT 20 OFFSET 10000`) makes the engine walk and discard the first 10000 rows — O(offset), so deep pages get linearly slower. Cursor/keyset (`WHERE id > :last_id ORDER BY id LIMIT 20`) remembers the last row's sort key and does an index SEEK + range scan — cost is independent of depth. Cost: you can only go next/prev (no "jump to page 500"), and the cursor key must be stable, unique, and ordered (use a tiebreaker like (created_at, id)).
6. With offset, an insert/delete before your window SHIFTS it: OFFSET 10 now points one row earlier, so you see a duplicate row (or skip one) across pages. Cursor keyed on the sort value asks for `id > last_id`, so rows inserted before the cursor don't shift the next page.
7. 401 = unauthenticated ("who are you?"), 403 = forbidden/authZ ("I know you, no"). 409 = conflict (dup / version clash — the idempotency code). 429 = too many requests, carries Retry-After. Rule: NEVER return 200 with an error body — clients and proxies branch caching/retry on the STATUS line.
8. Versioning: URL path (`/v1/users` — visible, easy to route, coarse), header (`Accept: ...; version=2` — clean URLs), or date-based (Stripe pins each account to the version it signed up on). Rule: ADD fields freely (backward compatible); never REMOVE/RENAME/retype a field in place — a breaking change means a new version.

## Message Queues & Streaming
1. QUEUE (SQS/RabbitMQ): a message is delivered then DELETED; one consumer gets each message; broker tracks per-message state; ordering weak; no replay — best for work distribution. LOG (Kafka/Kinesis): append-only, ordered, RETAINED sequence; not deleted on read; each consumer tracks its own OFFSET so many independent consumers replay at their own pace and you can rewind — best for streaming/replay/fan-out.
2. A topic is split into partitions, each an independent ordered log. Order is guaranteed WITHIN a partition, never across partitions. Keep related events ordered by giving them the same PARTITION KEY (e.g. all events for user 42 hash to one partition, so user 42's events stay in order).
3. A consumer group is a set of consumers sharing a group offset; Kafka assigns each partition to AT MOST ONE consumer in the group, so parallelism is capped at the partition count. A second consumer group gets its OWN full copy of the stream — pub/sub across groups, queue-like within a group.
4. At-most-once: commit/ack the offset BEFORE processing — a crash mid-work loses the message (no dupes, possible loss). At-least-once: process THEN commit — a crash after work but before commit redelivers on restart (dupes possible, no loss). Exactly-once: no loss AND no dupes — only via transactions (idempotent producer + transactional commit binding the write and the offset) or an idempotent sink + dedup.
5. Exactly-once EFFECT = at-least-once DELIVERY + idempotent/deduped processing (the sink applies each key once despite replayed duplicates). "Exactly once on the wire" is a myth — the 2-generals/FLP problem means you can't get it for free; you push the guarantee into the sink's state.
6. The offset is the consumer's committed read position per partition (everything below is acked). Commit AFTER processing → at-least-once; commit BEFORE processing → at-most-once. The commit-vs-process order is the whole lever.
7. In a log, backpressure shows up as consumer LAG (log_end − committed_offset) growing; because the log RETAINS, a slow consumer never blocks producers or other consumers — it just falls behind and catches up within the retention window. A queue instead fills up and applies backpressure by rejecting (e.g. 429).
8. A dead-letter queue holds messages that fail processing repeatedly (a "poison pill") after N attempts, moved aside so one bad message doesn't block the partition forever. You alert on DLQ depth and inspect/replay them out of band.
9. At-least-once is the common default. Make consumers IDEMPOTENT so replayed duplicates don't cause double effects.

## Real-Time Delivery
1. Short poll: client asks "anything new?" every N seconds — simple, works everywhere, but high latency (up to N) and wasteful empty responses. Long poll: server HOLDS the request open until data (or timeout), then client re-requests — near-real-time over plain HTTP, but connection churn. SSE: one long-lived HTTP response the server STREAMS events down — unidirectional, auto-reconnect with Last-Event-ID. WebSocket: one TCP connection upgraded to full-duplex — both sides push anytime, low per-message overhead, but stateful connections need their own LB/sticky routing and heartbeats. The ladder trades latency for complexity.
2. SSE when it's server→client only and the client mostly listens (feeds, notifications) — it's resumable and rides normal HTTP/proxies/CDNs. WebSocket when you need bidirectional, low-latency both ways (chat, multiplayer, live trading UIs) — at the cost of stateful connection management.
3. The client sends a request; the server holds it open until data arrives or a timeout, then responds; the client immediately re-requests. Gives near-real-time delivery over plain HTTP, but there's one in-flight request per client and a reconnect per message → connection churn at scale.
4. Pull (fan-out-on-read): store the message once, each reader materializes their view on request — cheap writes, expensive reads; good when readers are few or read rarely. Push (fan-out-on-write): on write, copy the message into every subscriber's inbox — expensive writes, cheap reads; good for real-time delivery to online users. A huge fan-out (celebrity) forces a HYBRID.
5. A user with 100M followers turns one write into a 100M-write storm under push (fan-out-on-write). Handle it with a hybrid: push for most users, but pull (fan-out-on-read) for the hot/celebrity fan-outs so the write doesn't explode.
6. Ordering within a channel/room via a monotonic per-topic SEQUENCE the server stamps on publish; clients apply in seq order and detect gaps (request a resend). There is NO global order across topics/channels (same as Kafka partitions).
7. Presence is soft state: a heartbeat + TTL. The client pings periodically; it's "online" only if its last heartbeat is within the TTL of now, else considered offline. Best-effort, not authoritative.
8. Each subscriber keeps a CURSOR (last delivered seq). While offline nothing is pushed; on reconnect the hub replays everything after the cursor in order (backfill) — the SSE Last-Event-ID / WebSocket resume-token pattern. A late joiner replays retained history from seq 0.

## Rate Limiting
1. A bucket holds up to `capacity` tokens and refills at `rate` tokens/sec; each request spends a token — allow if one's available, else deny. It allows BURSTS up to capacity (spend saved-up tokens) then settles to the steady rate. Default because it's O(1) state (tokens + last_refill) and burst-friendly (Stripe, AWS).
2. Token bucket ALLOWS bursts up to capacity; leaky bucket REMOVES them — requests enter a FIFO queue that drains at a fixed rate, giving a perfectly SMOOTH constant outflow (bursts buffered up to queue size then dropped). Pick leaky bucket when the downstream needs a steady, shaped rate (traffic shaping) rather than bursty allowance.
3. Count requests per fixed clock window (e.g. per calendar minute), reset at the boundary — trivial (one counter). Flaw: the BOUNDARY BURST — a client sends `limit` at 0:59 and `limit` again at 1:00, i.e. 2x the limit in a ~1s span straddling the boundary.
4. Sliding window LOG stores the timestamp of every request and allows iff the count within the trailing window < limit — perfectly ACCURATE but O(requests in window) memory. Sliding window COUNTER approximates it with two fixed-window counters (weighting the previous window by its overlap) — O(1) memory, slight approximation error.
5. It keeps two fixed-window counters and weights the previous window by the fraction of it still overlapping the rolling window (estimate = prev_count × weight + cur_count). This smooths/kills the fixed-window boundary burst in O(1) memory — the common production compromise.
6. With N app servers, per-node local limits sum to N×limit (too loose — over-admission). Fixes trade accuracy vs cost: a central store (Redis INCR/Lua) is globally exact but every request pays a network round-trip and the store is a hot shared dependency/SPOF (accuracy end); local buckets + async reconciliation (or sticky/consistent-hash routing) are fast with no per-request hop but approximate, allowing brief over-admission (cost/latency end).
7. Shard the limit by KEY (per-user, per-API-key) so each key's counter lives on ONE owner node — the "shared" contention largely disappears while the limit stays effectively exact per key.
8. Token bucket: bursts up to cap, O(1) memory, exact. Leaky bucket: no bursts, perfectly smooth (shaping), O(queue) memory. Fixed window: 2x burst at the edge, O(1), boundary flaw. Sliding window log: exact bursts, O(reqs/window), exact. Sliding window counter: smoothed bursts, good smoothness, O(1), ~exact.
