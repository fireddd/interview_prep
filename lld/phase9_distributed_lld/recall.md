# Recall — Phase 9: Distributed LLD

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track lld/phase9_distributed_lld`.

## Day 68 — Distributed Cache with Consistent Hashing
- Q: Why does consistent hashing move only ~K/N keys when a node joins, instead
     of rehashing all K keys?
  A: Keys map to the first token clockwise on the ring, so a new node only steals
     the arcs immediately counter-clockwise of its own tokens. Every other key
     keeps its owner — reshuffle is O(K/N), not O(K).
- Q: What failure/imbalance do VIRTUAL NODES fix, and what's the tradeoff knob?
  A: With one token per node, removing a node dumps ALL its keys on its single
     clockwise neighbor (hot spot) and load is lumpy. Many tokens per node
     average load and split a departed node's keys across many survivors. More
     vnodes => tighter balance and smaller reshuffle variance.
- Q: How is replication modeled and why recompute the preference list per-op?
  A: The "preference list" is the primary plus the next N-1 DISTINCT physical
     nodes clockwise. Recomputing it from the ring each op means it self-heals
     across membership changes, and reads fail over down that same list.
- Q: Why must the ring hash be hashlib-based (a Strategy), not Python's `hash()`?
  A: Ownership must be reproducible across runs/processes; `hash()` of a str is
     salted per process. A stable hashlib hash makes placement deterministic, and
     the Strategy seam lets you swap it (or add read-repair) with zero ring edits.

## Day 69 — Message Queue / Kafka-Lite
- Q: Why does routing a key to a fixed partition matter — what does it buy?
  A: Ordering is PER-PARTITION, not global. A stable hash(key) % P sends the same
     key to the same partition, preserving per-key order; that is the whole reason
     partitioning-by-key exists. A null key round-robins for balance.
- Q: The committed-offset table is keyed by (group, topic, partition), never by
     consumer. What two properties does that single choice buy?
  A: Independent group cursors (one group committing can't affect another) AND
     rebalance-safety: reassigning a partition to a different consumer resumes at
     exactly the right offset because position lives with the group, not the reader.
- Q: How does at-least-once delivery fall out of the poll/commit split?
  A: poll() does NOT advance state; only commit() does. Re-polling before commit
     replays the same records. Exactly-once would need transactions (out of scope).
     Commit only moves offsets forward (max), never backward.
- Q: Why is a consumer-group rebalance just a map recompute, leaving the log and
     producer untouched?
  A: The assignment map decouples "who reads" from "what's stored". Join/leave
     round-robins partitions across current members; committed offsets stay in the
     broker keyed by group, so no data moves — Open/Closed on the log.

## Day 70 — Stripe-style Payment API — Idempotency & Webhooks
- Q: What exactly does an idempotency key store, and what must a replay guarantee?
  A: Idempotency-Key -> the Charge it produced. A replay returns the SAME charge
     object and never re-charges the card. This is THE Stripe probe.
- Q: Same idempotency key with a DIFFERENT request body — what happens and how?
  A: Reject with a 409 conflict. Store a fingerprint (hash) of the request
     parameters alongside the cached charge and compare it on replay; a mismatch
     raises IdempotencyConflict.
- Q: Webhooks are at-least-once. What two mechanisms make that safe for receivers?
  A: Sign the body (HMAC-SHA256) so the receiver can verify authenticity, and send
     a STABLE event id so the receiver can dedupe. Never trust an unsigned payload;
     the receiver must be idempotent.
- Q: How is unreliable delivery handled, and why inject a Clock to test it?
  A: Retry with EXPONENTIAL BACKOFF, a capped attempt count, and a DEAD-LETTER
     queue once exhausted. An injected Clock lets you assert the backoff schedule
     deterministically instead of sleeping on wall-clock.
- Q: Which patterns keep refunds and new event types from editing the dispatcher?
  A: Observer (EventLog is the Subject, WebhookDispatcher subscribes) + Strategy
     (RetryPolicy, CardGateway). A refund just appends a charge.refunded event and
     the same dispatch path delivers it — no delivery-code changes (OCP).

## Day 71 — URL Shortener / TinyURL
- Q: Why does base62-of-a-counter beat random-and-retry for code generation?
  A: A monotonic counter is unique by construction, so its base62 encoding CANNOT
     collide — no read-before-write, no retry, predictable latency. Random codes
     must be checked and retried, and degrade as the keyspace fills (birthday
     paradox).
- Q: Base62 codes are sequential/guessable. How do you keep collision-freedom but
     lose the enumeration risk?
  A: Pass the counter through a reversible permutation (e.g. a Feistel network)
     before encoding: still one-to-one and collision-free, but the output is
     non-sequential. Because generation is a Strategy, this is a drop-in swap.
- Q: How are expiry AND idempotent-shorten implemented, and what mirrors the
     payment-API idea?
  A: Expiry is `now >= expires_at` against an INJECTED clock (expired == NotFound).
     Idempotent shorten uses a reverse (owner, url) -> code index so the same
     intent returns the same code — a memoization mirroring the idempotency key.
- Q: What are the two first-come-first-served rejections when accepting a custom
     alias, and when are they checked?
  A: Reject AliasTaken if the alias already exists, and ReservedAlias if it's on
     the blocklist (admin/api/login). Both are checked before minting the mapping.

## Day 72 — In-Memory File System
- Q: Why is Composite the backbone here, and what does it make trivial?
  A: File (leaf) and Directory (composite) share FileSystemNode, so size()/find/rm
     recurse uniformly and du is a one-line sum over children. A new node type
     (symlink) slots into the same resolver.
- Q: Why keep all path syntax in one PathParser, and what future change does that
     localize?
  A: PathParser is the ONLY code that knows about slashes; the resolver just walks
     a list of names. That SRP seam makes adding a working directory / relative
     paths a localized change instead of a scatter of string edits.
- Q: The resolver has two flavors — `_resolve` and `_resolve_parent`. Why both?
  A: create/rm/mv mutate the PARENT's child map, not a global structure, so they
     need the containing directory (`_resolve_parent`); reads/traversal need the
     node itself (`_resolve`). Splitting them keeps each operation simple.
- Q: How does the readonly live extension prove the OCP seam holds?
  A: Writeability rules live on File (write/append guard on a flag), so readonly is
     just a flag + chmod() — zero edits to the tree walk, the resolver, or any
     FileSystem operation.

## Day 73 — Autocomplete / Typeahead
- Q: Why a trie, and what does a suggest() query reduce to?
  A: A trie makes prefix lookup O(len(prefix)) and every match for a prefix lives
     in one subtree. suggest = walk to the prefix node, then collect its subtree
     and rank. An empty prefix is the root, giving the global top-k.
- Q: Why use heapq.nsmallest(k, ...) instead of fully sorting the matches?
  A: A bounded selection keeps a size-k heap: O(m log k) instead of O(m log m).
     For a broad prefix matching far more terms than k, that's the win.
- Q: The read/write tradeoff: caching each node's top-k vs. searching the subtree
     — when do you pick which?
  A: Caching makes suggest O(k) but every write must refresh all ancestor caches
     and memory grows by k per node. Searching the subtree keeps writes cheap;
     cache only for read-heavy loads.
- Q: How does personalized ranking drop in without touching the trie, and why are
     insert and increment kept separate?
  A: Ranking is a Strategy: the sort key `(-weight, term)` is swappable, so a
     PersonalizedRanking that adds a per-term boost is passed to suggest() with no
     engine edit. insert sets an ABSOLUTE weight; increment ADDS — two distinct ops.

## Day 74 — Feature Flag / A-B Experimentation System
- Q: Why must bucketing use hashlib and not Python's builtin `hash()`?
  A: The same user must land in the same 0..99 bucket across calls, processes, and
     machines. `hash()` of a str is randomized per process via PYTHONHASHSEED, so
     rollouts would reshuffle who's in on every restart.
- Q: Why is rollout MONOTONICITY (in at 10% => in at 50%) guaranteed, and why does
     that matter?
  A: "In iff bucket < percent" means raising the percent only moves the boundary
     outward — nobody who was in gets dropped. That's exactly what makes a gradual
     rollout safe.
- Q: Why salt the bucket hash on the flag_key?
  A: So each experiment buckets the user independently; otherwise every 10% flag
     would target the SAME 10% of users.
- Q: How does the mutual-exclusion live extension guarantee a user in experiment X
     is never in experiment Y?
  A: Bucket the user ONCE into a shared traffic layer (hash on the layer key) and
     assign each experiment a DISJOINT slice of buckets. Non-overlapping slices
     make cross-contamination impossible.

## Day 75 — Calendar / Meeting Scheduler
- Q: State the half-open overlap test and why the boundary is the whole game.
  A: Intervals are [start, end); overlap is `a.start < b.end and b.start < a.end`.
     Meetings that merely touch (a.end == b.start) do NOT conflict. Getting this
     boundary right (or wrong) is exactly what the interviewer watches.
- Q: How do you compute free time common to several attendees?
  A: Merge the UNION of all their busy intervals within the window, then walk a
     cursor from window.start emitting gaps >= duration. Free time is the
     complement of the merged busy set.
- Q: Why keep merge_intervals / free_slots as pure functions separate from the
     Scheduler?
  A: They're trivially unit-testable in isolation and are reused by both free-slot
     finding and the earliest-slot extension — the crux of correctness kept away
     from stateful booking logic.
- Q: Merging ADJACENT busy intervals coalesces them, yet adjacent BOOKINGS are
     allowed. Why is that not a contradiction?
  A: Busy-union and conflict-check answer different questions. There's no free gap
     between touching meetings (so merge them for availability), but two adjacent
     bookings don't overlap (so both are accepted).

## Day 84 — Geospatial Proximity Index / "Nearby Drivers"
- Q: How does spatial hashing turn an O(N) proximity scan into ~O(k)?
  A: Bucket entities into a uniform grid by (floor(lat/c), floor(lng/c)). A radius
     query scans only the cells overlapping the query circle's bounding box, then
     exact-distance filters — not all N entities.
- Q: Why exact-filter after the cell scan, and why is move() O(1)?
  A: Cells over-approximate the circle (they cover its bounding box), so the exact
     distance check removes corner points inside a covered cell but outside the
     true radius. move() is an O(1) discard-from-old-cell / add-to-new-cell swap —
     never a rebuild.
- Q: What breaks if the cell size is too big or too small?
  A: Too big => each query scans too many entities (drifts back toward O(N)); too
     small => a radius query iterates many empty cells. Rule of thumb: cell edge ~
     the typical query radius, so a query covers ~a 3x3 block. Quadtree for skew.
- Q: How does "nearby AND available reefer" get added without touching the grid?
  A: Entities carry an attributes dict and queries take an optional predicate,
     applied during the exact-distance filter. The bucketing is untouched — the
     business filter lives at the call site (SRP + OCP). Distance is a Strategy too.

## Day 85 — Schema Registry with Compatibility Checks
- Q: Define BACKWARD vs FORWARD compatibility by direction of readability.
  A: BACKWARD = a NEW-schema reader can read OLD data (safe to delete a field or
     add an OPTIONAL one). FORWARD = an OLD-schema reader can read NEW data (safe
     to add a field or delete an optional one). FULL = both; NONE = anything goes.
- Q: Why model each compatibility mode as a Strategy asked one question?
  A: Every mode answers "is candidate compatible with these existing schemas, and
     why not?" That single seam lets FULL compose BACKWARD+FORWARD and lets
     BACKWARD_TRANSITIVE iterate all prior versions — with zero changes to
     register()/storage (Open/Closed).
- Q: How is a field TYPE CHANGE detected as incompatible?
  A: A schema is a SET of fields matched by NAME, with Field a frozen value object
     compared on (name, type, required, default). A type change is then "field
     present in both schemas but not equal" -> rejected.
- Q: What's the exact Confluent distinction between BACKWARD and
     BACKWARD_TRANSITIVE, and why does it matter?
  A: Plain modes check only the LATEST version; *_TRANSITIVE checks EVERY prior
     version. A change (e.g. re-adding a field at a different type) can be
     compatible with the latest yet break an older one — transitive catches it.
