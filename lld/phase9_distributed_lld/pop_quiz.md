# Pop Quiz — Low-Level Design, Phase 9: Distributed LLD

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a lesson's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech distributed_cache`

<!-- FORMAT: `## Concept — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Concept` + number. -->

## Distributed Cache with Consistent Hashing — `day_68_distributed_cache.py`
1. What is the core design decision — how does a key map to a node, and why consistent hashing instead of `hash(key) % N`?
2. What are virtual nodes (tokens per physical node) and what problems do they solve?
3. How is a write replicated? Define the "preference list."
4. On a read, how does failover work when the primary is down?
5. When you add a node, how many keys move and which ones — why is it not a full rehash?
6. How is TTL made deterministic and testable (no wall-clock)?
7. What is the read-repair live extension, and why does it bolt on without touching the ring?
8. SRP: which class owns which concern (Node, ConsistentHashRing, ClusterCache, HashStrategy)?

## Message Queue / Kafka-Lite — `day_69_message_queue.py`
1. What guarantees per-key ordering, and is ordering global or per-partition?
2. What is a partition physically, and how are offsets assigned?
3. The committed-offset table is keyed by what — and why is that the single most important decision?
4. Inside a consumer group, how many consumers can read one partition? What happens with more consumers than partitions?
5. How do `poll()` and `commit()` combine to give at-least-once delivery?
6. Why do two different groups consuming the same topic not interfere?
7. On a rebalance (consumer joins/leaves), why do committed offsets survive the reassignment?
8. Where does a null-key record go?

## Payment API — Idempotency & Webhooks — `day_70_payment_api_idempotency.py`
1. What is THE core idea — how does the Idempotency-Key stop a retried request from double-charging?
2. Same key + a DIFFERENT request body: what happens, and how is it detected?
3. How do webhooks get fired off a state change — what two patterns wire this?
4. Why and how is a webhook payload signed?
5. When delivery fails, what is the retry behavior and what happens after the cap?
6. Webhook delivery is at-least-once — what must the receiver do, and what helps it?
7. How is money represented, and why?
8. Which collaborators are Strategy vs Observer, and what does that buy you (e.g. refunds)?

## URL Shortener / TinyURL — `day_71_url_shortener.py`
1. What is THE headline design decision, and which scheme wins: base62-of-counter vs random-and-retry?
2. Why can a base62-encoded monotonic counter NEVER collide?
3. What is the downside of sequential codes, and how do you fix it while keeping collision-freedom?
4. How is a custom alias handled, including collisions and reserved words?
5. How is per-code expiry evaluated deterministically?
6. What is idempotent shorten and how is it implemented?
7. Why is the code scheme a Strategy?
8. How compact is base62 — roughly how many codes in 7 characters?

## In-Memory File System — `day_72_in_memory_file_system.py`
1. What is the backbone data structure/pattern, and how do File and Directory relate?
2. `mkdir -p` vs plain `mkdir`: what differs, and what are the two error cases without `-p`?
3. How does `du` compute a subtree's size?
4. `mv` encodes a real shell rule — rename vs move-into-directory. What decides which?
5. How does `find` match, and against the node name or the full path?
6. What is the SRP role of PathParser, and why isolate path syntax?
7. What is the readonly live extension, and why does it need zero resolver/tree changes?
8. Why does the resolver have two flavors, `_resolve` and `_resolve_parent`?

## Autocomplete / Typeahead — `day_73_autocomplete_typeahead.py`
1. What is the core structure and why — what does it make cheap?
2. Given a prefix, what are the two steps of `suggest`?
3. How is ranking done — what is the default sort key and how does it get weight-desc with a deterministic tie-break?
4. How is top-k selected efficiently, and what is the complexity vs a full sort?
5. What is the caching-top-k-at-each-node alternative, and its read/write trade-off?
6. `insert` vs `increment` — why two separate operations?
7. How does `delete` work, including pruning?
8. What is the personalized-ranking live extension, and why is it zero-engine-change?

## Feature Flags / A-B Experimentation — `day_74_feature_flags.py`
1. What is THE core probe — how is a user bucketed into a rollout, stably and deterministically?
2. Why `hashlib` and NOT Python's builtin `hash()`?
3. What is rollout monotonicity, and why does "in at 10% ⇒ in at 50%" fall out of the design?
4. Why salt the hash on the flag_key?
5. How do targeting rules resolve — precedence?
6. How is a multivariate variant chosen so it is stable and matches the weights, with no RNG?
7. What does the kill-switch do?
8. What is the mutual-exclusion live extension, and how does it guarantee no overlap between experiments?

## Calendar / Meeting Scheduler — `day_75_calendar_scheduler.py`
1. What is THE correctness crux — the half-open interval convention and the overlap formula?
2. A booking needs what to be free before it's accepted?
3. How does `free_slots` find common free time across several attendees?
4. What does `merge_intervals` do, and why is merging ADJACENT busy intervals correct?
5. How is a recurring meeting expanded, and why is Recurrence a Strategy?
6. Why keep the interval math (merge/free_slots) as pure functions separate from the Scheduler?
7. What is the earliest-slot live extension, and why is it a one-liner?
8. What does `agenda` return?

## Geospatial Proximity Index / Nearby Drivers — `day_84_geospatial_index.py`
1. What is the core index structure, and what is a cell — the bucketing formula?
2. How does `query_radius` avoid an O(N) scan, and why is an exact-distance filter STILL required after the cell scan?
3. What is the cell-size trade-off?
4. Why is `move()` O(1)?
5. How does `k_nearest` work, and what is its stopping condition?
6. Why is distance a Strategy — equirectangular vs haversine?
7. What is the attribute-predicate live extension, and why does it not touch the bucketing?
8. Grid vs quadtree — when would you switch?

## Schema Registry with Compatibility Checks — `day_85_schema_registry.py`
1. Define the four compatibility modes: BACKWARD, FORWARD, FULL, NONE.
2. Under BACKWARD, which schema evolutions are allowed and which are rejected?
3. Is changing a field's type compatible? How is a type change detected?
4. Why is each compatibility mode a Strategy, and how does FULL avoid duplicating logic?
5. What always happens on the FIRST register, and how is an identical re-register handled?
6. Who owns the compatibility mode — global or per-subject?
7. What is the BACKWARD_TRANSITIVE live extension, and what does it catch that plain BACKWARD misses?
8. How is a schema modeled, and how are fields matched (by name or position)?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Distributed Cache with Consistent Hashing
1. Hash both keys and node tokens onto a ring; a key is owned by the first token clockwise from `hash(key)`. Consistent hashing is chosen because `hash(key) % N` remaps ~(1 − 1/N) of ALL keys when N changes (a cache-miss storm / mass migration); the ring moves only ~1/N of keys on a membership change.
2. Each physical node is placed at MANY points (tokens) on the ring. They (a) smooth load — few tokens give uneven arcs and hot nodes; (b) spread a departed node's keys across many survivors instead of dumping them on one clockwise neighbor; (c) support heterogeneous capacity (bigger box ⇒ more vnodes).
3. Every write lands on the primary plus the next N−1 DISTINCT physical nodes clockwise — that ordered list is the "preference list." It's recomputed from the ring per-op, so it self-heals across membership changes. Down replicas are skipped (best-effort); the write fails only if zero live nodes accept it.
4. A read walks the preference list: try the primary, and if it's down (or empty), fall through to the next live replica that has the value. Because replicas hold copies, a downed primary still serves.
5. Only ~1/N of keys move — just the arcs immediately counter-clockwise of the new node's tokens; every other key keeps its owner. The demo asserts adding the 4th node moves a clear minority (well under half, ~1/4), not everything.
6. Time comes from an injectable Clock (FakeClock you `advance()` by hand). Entries store an absolute `expires_at`; expiry is LAZY — checked on read against `clock.now()`, evicting on access. No `time.sleep`, so tests are exact.
7. `get_with_read_repair`: read down the preference list; if a live replica is missing the value that another replica has, write it back. It uses only existing primitives (preference_list + node.put/fetch) — the ring/router are untouched, which is the OCP seam the interviewer probes.
8. Node = pure storage (in-memory map + up/down flag, honors TTL); ConsistentHashRing = placement (tokens, bisect lookup, preference list); ClusterCache = routing/replication/failover facade; HashStrategy = swappable, STABLE hash so placement is reproducible.

## Message Queue / Kafka-Lite
1. Routing a key to a fixed partition via a STABLE hash (`hashlib` % P) means the same key always lands in the same partition; a partition is an append-only log, so records for that key are ordered. Ordering is PER-PARTITION only — there is no global order across partitions (that's the whole reason key routing exists).
2. A partition is an append-only list; offsets are just list indices, so they are monotonic and dense (0,1,2,…) by construction. Appending returns the assigned offset.
3. Keyed by `(group_id, topic, partition)` → next offset to read — keyed by GROUP, never by consumer. That one decision buys BOTH independent group cursors AND rebalance-safety: reassigning a partition to another consumer resumes at exactly the right offset.
4. At most ONE consumer per partition per group. Partitions are balanced round-robin across members; if there are more consumers than partitions, the extras sit idle (own no partitions).
5. `poll()` reads from each assigned partition starting at the group's committed offset but does NOT advance it; `commit()` moves the committed offset past the last polled batch. Re-polling before commit replays the SAME records — at-least-once. Commit only ever moves forward (max), never backward.
6. Offsets are keyed by group, so each group has its own independent cursor over the same log; one group committing doesn't touch another's position (analytics sees full history while billing is caught up).
7. Committed offsets live in the Broker keyed by `(group, topic, partition)`, not by consumer. A rebalance only recomputes the assignment MAP (who reads what) — the stored positions are untouched, so a reassigned partition resumes exactly where it was.
8. A null key round-robins across partitions for balance (no ordering guarantee needed).

## Payment API — Idempotency & Webhooks
1. The Idempotency-Key maps to the Charge it produced. A replay of the same key returns the ORIGINAL cached Charge and never re-invokes the gateway — retried requests are safe. This is THE Stripe probe.
2. It raises `IdempotencyConflict` (Stripe's 409 "same key must be used with the same parameters"). Detected by storing a fingerprint (hash of amount+currency+card) alongside the cached charge and comparing it on replay.
3. Every state change appends a domain Event to an append-only EventLog (the Subject); a WebhookDispatcher subscribes as an Observer and, on each event, enqueues a Delivery per registered endpoint. Refunds reuse the exact same path (OCP).
4. The dispatcher signs the canonical JSON body with HMAC-SHA256 using the endpoint's per-endpoint secret; the receiver recomputes and compares (constant-time) to verify authenticity. Never trust an unsigned payload.
5. Retry with EXPONENTIAL BACKOFF (`base * 2^(attempt-1)`, capped), a capped max attempt count, and a DEAD-LETTER record once attempts are exhausted. Backoff is driven by an injected Clock (`due_at`), so it's asserted deterministically with no sleep.
6. Delivery is at-least-once, so the RECEIVER must be idempotent (dedupe). A stable event id (plus the HMAC signature) is sent so the receiver can dedupe and verify.
7. Money is stored in integer minor units (cents) with a Money value object — never float — so illegal/rounding-broken money states are unrepresentable.
8. Strategy: RetryPolicy (backoff) and CardGateway (charge outcome) — swap without touching the core. Observer: EventLog→WebhookDispatcher. This keeps the core closed for modification: refunds, new event types, and jittered backoff all bolt on without editing the dispatcher.

## URL Shortener / TinyURL
1. THE decision is how codes are generated. Base62-of-a-counter WINS: it's unique by construction (no collision check, no retry, predictable latency), versus random codes which must check-and-retry and degrade as the keyspace fills (birthday paradox).
2. A monotonic counter is globally unique by construction; encoding that unique integer in base62 yields a code that cannot collide — zero retries and no read-before-write uniqueness check.
3. Sequential codes are guessable/enumerable. Fix: keep the counter (still collision-free) but pass it through a reversible permutation (e.g. a Feistel network) so output is non-sequential.
4. Custom alias is used verbatim; reject with `AliasTaken` if already in use (first-come-first-served) and `ReservedAlias` if on a blocklist (admin/api/login…). Both checks run before minting the mapping.
5. Per-code expiry is stored as an absolute `expires_at` and checked against an injectable Clock on `expand`; an expired mapping is treated as NotFound (a real API returns 404/410). `None` TTL = never expires.
6. Same `(owner, long_url)` returns the SAME existing code instead of minting a new one, via a reverse `(owner, url) → code` index. A small memoization mirroring the payment idempotency-key idea.
7. `CodeGenerator` is a Strategy so base62-counter, random-with-retry, or a Feistel-permuted counter swap in without touching the ShortenerService (OCP) — it's the design axis of the problem.
8. Very compact: base62 (`[0-9a-zA-Z]`) gives 62^7 ≈ 3.5 trillion codes in just 7 characters, and the counter also yields a natural creation ordering for free.

## In-Memory File System
1. The Composite pattern. File (leaf, owns content) and Directory (composite, name→child map) share a `FileSystemNode` base with a `size()` contract, so `du`/`find`/`rm` recurse uniformly over leaves and dirs alike; a new node type (symlink) slots into the same resolver.
2. `mkdir -p` creates every missing intermediate directory; plain `mkdir` requires the parent to already exist. Without `-p` there are two errors: a missing intermediate parent, and the target already existing.
3. `du` is a recursive sum: a File's size is `len(content.encode("utf-8"))` (bytes); a Directory sums its children's sizes. Composite makes it a one-line recursion.
4. If `dst` is an existing DIRECTORY, move `src` INTO it keeping src's name; otherwise `dst` is the new path/name (rename), erroring if that name already exists. Deciding this in one method keeps callers simple.
5. `find` matches the node NAME (not the full path) against a glob via `fnmatch` (`*`, `?`, `[seq]`), like `find . -name`, and returns absolute paths sorted.
6. PathParser is the ONLY place that understands slashes — it splits `/a/b/c` into `["a","b","c"]`. Isolating path syntax (SRP) means adding cwd/relative paths later is a localized change; the resolver just walks a list of names.
7. A `readonly` flag lives on File, which owns its own write/append and guards them on the flag; `chmod()` toggles it. Because write-rules live on File (not FileSystem), the feature is a flag + one method with no edit to the tree walk, resolver, or any operation — OCP.
8. `_resolve` returns the node at a path; `_resolve_parent` returns the directory that should contain the basename. create/rm/mv mutate the parent's child map, so they need the container, not the node itself.

## Autocomplete / Typeahead
1. A trie (prefix tree). Prefix lookup is O(len(prefix)), and every completion for a prefix lives in one subtree — so `suggest` = walk to the prefix node, then collect + rank that subtree.
2. (a) Walk the trie to the prefix node (O(len(prefix))); (b) collect all `(term, weight)` pairs in that subtree and select the top-k.
3. Ranking is a Strategy; the default `WeightThenLex` key is `(-weight, term)`. `suggest` picks the SMALLEST keys, so `-weight` makes bigger weights sort first and `term` breaks ties lexicographically ascending — deterministic.
4. Bounded selection via `heapq.nsmallest(k, …)`, which keeps a heap of size k → O(m log k) for m matches, versus a full sort's O(m log m). The win when a broad prefix matches far more terms than k.
5. Cache each node's precomputed top-k list so `suggest` is O(k). Trade-off: reads become O(k) but every write (insert/increment) must refresh every ancestor's cached list, and memory grows by k per node. Searching the subtree keeps writes cheap — cache only if read-heavy.
6. `insert` sets an ABSOLUTE weight (overwrite); `increment` ADDS to it (learning-from-usage), creating the term if absent. Two deliberately distinct operations because they answer different needs.
7. `delete` unmarks the terminal node (clears weight/term) and then prunes now-empty, non-terminal branches bottom-up so dead nodes don't linger. Returns whether the term existed.
8. `PersonalizedRanking` adds a per-term bonus in its key (`-(weight + boost), term`); it's passed to `suggest()` at query time. Same trie, same collection, same top-k code — just a different Strategy, so zero engine edits (OCP).

## Feature Flags / A-B Experimentation
1. `bucket = hash(flag_key + ":" + user_id) % 100`; the user is "in" iff `bucket < rollout_percent`. Using a stable hash, the SAME user always lands in the SAME 0–99 bucket across calls, processes, and machines.
2. Python's builtin `hash()` of a str is randomized per process via `PYTHONHASHSEED`, so buckets would flap on every restart and rollouts would reshuffle who's in. `hashlib` (sha256) is stable across runs and machines.
3. "In iff bucket < percent" means raising the percentage only MOVES THE BOUNDARY OUTWARD — nobody who was in gets dropped. So a user in at 10% is still in at 50%. That monotonicity is exactly what makes a gradual rollout safe.
4. So each experiment buckets the user INDEPENDENTLY. Without a per-flag salt, every 10% flag would target the SAME 10% of users; salting on flag_key decorrelates experiments.
5. Targeting rules are an ordered list of (predicate → value); they're checked in order and the FIRST match wins. If none match, evaluation falls to the rollout/default stage. Predicates compose via And/Or (Strategy/Composite), so the Evaluator never grows an if-ladder.
6. Reuse the same stable 0–99 bucket, scaled onto cumulative weight bands: `scaled = bucket * total // 100`, then walk the variants' cumulative weights. Same bucket → same variant (sticky unless weights change), and the distribution matches the weights with no RNG.
7. A disabled flag (`enabled=False`) short-circuits to its `off_value` regardless of rules or rollout — an override on top of everything.
8. `ExclusionGroup`: bucket the user ONCE into a shared traffic layer (0–99) using the group key, then assign each experiment a DISJOINT slice. Because slices don't overlap, a user in experiment X is guaranteed absent from Y; leftover buckets are holdback.

## Calendar / Meeting Scheduler
1. Intervals are HALF-OPEN `[start, end)`, so a meeting ending at t and one starting at t do NOT conflict (touching is allowed). Overlap is `a.start < b.end and b.start < a.end`. Getting this boundary right is the single most-watched thing.
2. BOTH the room AND every attendee must be free in the interval; the booking is rejected if the room OR any attendee is already busy (half-open overlap) during `[start, end)`.
3. Merge every listed attendee's busy intervals into one union (clipped to the window), then walk a cursor from `window.start` emitting the gaps — the complement of busy — keeping only gaps ≥ the requested duration.
4. `merge_intervals` coalesces overlapping OR adjacent intervals into a minimal sorted list. Merging adjacent BUSY intervals is correct because there's no free gap between two touching meetings — even though adjacent BOOKINGS are allowed (busy-union and conflict-check answer different questions).
5. Occurrences are the base interval shifted by `k * period`, materialized only within the query window (never an infinite series). `Recurrence` is a Strategy — Weekly/Daily just supply a `period()` — so a new cadence needs zero Scheduler changes (OCP).
6. They're side-effect-free and trivially unit-testable in isolation — the crux of correctness — and are reused by both `free_slots` and the earliest-slot extension. Keeping them off the stateful Scheduler isolates the tricky interval logic.
7. `find_earliest_slot` reuses `free_slots` and takes the first gap (clamped to the duration). One-liner over the existing pure function — nothing else changes.
8. An entity's (room or attendee) bookings within the window, sorted by start time.

## Geospatial Proximity Index / Nearby Drivers
1. A uniform GRID (spatial hashing / poor-man's geohash). A cell is `(floor(lat / cell_size), floor(lng / cell_size))`; the index maps cell → set of ids plus id → Entity.
2. It scans only the cells overlapping the query circle's bounding box (a small block, ~3×3), not all N entities — roughly O(entities in covered cells). An exact-distance filter is STILL needed because cells over-approximate the circle (they cover its bounding box), so corner points inside a covered cell but outside the true radius must be dropped.
3. Cell edge ≈ typical query radius keeps the covered block ~3×3 with few points per cell. Too big drifts back toward O(N) per query (each cell holds too many); too small wastes time iterating many empty cells.
4. `move()` is a bucket swap: discard the id from its old cell and add it to the new one (only if the cell changed), then update the stored position — never rebuild the grid.
5. Expanding-ring search: scan rings of cells outward (Chebyshev distance) from the origin cell, collecting candidates, until you hold ≥ k whose k-th distance is within the guaranteed floor of the current ring (a point in ring R is at least (R−1) cell-widths away) or the max occupied ring is reached; then sort by (distance, id) and take k. Ties broken by id for determinism.
6. Distance is a Strategy so the metric swaps with zero index edits. Default is the equirectangular (planar) approximation — cheap (one cos), within ~0.5% of great-circle for sub-10-km dispatch ranges; haversine is the true great-circle metric for global scale.
7. Attach an attributes dict to each Entity and let `query_radius`/`k_nearest` take an optional predicate applied during the exact-distance filter (e.g. "available AND equipment == reefer"). The bucketing is untouched — the business filter lives at the call site (SRP + OCP).
8. A uniform grid is O(1) insert/move/remove and easy to reason about when density is roughly uniform per city; switch to a quadtree when density is SKEWED (dense downtown vs sparse suburb) — it adapts, at the cost of more code.

## Schema Registry with Compatibility Checks
1. BACKWARD = a NEW-schema reader can read data written by the OLD schema. FORWARD = an OLD-schema reader can read data written by the NEW schema. FULL = both hold. NONE = no check, anything registers.
2. Allowed: DELETE a field, or ADD an OPTIONAL field (with default). Rejected: adding a REQUIRED field (old data lacks it, so a new reader breaks) and changing a surviving field's type/flags.
3. No — a type change is not compatible. It's detected because Field is a frozen value object compared on (name, type, required, default), so a field "present in both but not equal" flags the type/flags change.
4. Each mode is a Strategy asked one question: "is candidate compatible with these existing schemas, and why not?" — so `register()` stays a fixed skeleton and new policies slot in without reopening it (OCP). FULL composes the `_backward_ok` + `_forward_ok` helper checks instead of duplicating logic.
5. The FIRST register under a subject always succeeds (nothing to break yet). An identical re-register of the current latest is deduped — it returns the existing record and creates NO new version.
6. Per-subject (settable via `set_mode`), with a global default of BACKWARD (Confluent's default), so different topics can have different evolution policies.
7. `BackwardTransitiveMode` checks the candidate against EVERY prior version, not just the latest — same pairwise rule iterated over all. It catches a change that is fine vs the latest but breaks an older version (e.g. re-adding a field with a different type than an early version had). It's a new Strategy class with zero changes to `register()`/storage.
8. A schema is a SET of Fields matched by NAME (Avro-record semantics — reader matches writer fields by name, not position), each Field a frozen value object of (name, type, required, default).
