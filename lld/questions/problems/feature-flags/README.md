# Feature Flag System

> Targeting rules over user attributes, percentage rollouts that never flip a user back, and a
> local cache that learns about changes from a stream.

**Archetype:** Rule / Pricing Engine · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/feature-flags)

## Problem

You are building the SDK that sits inside every service and answers one question a few thousand
times a second: for this user, is this feature on, and if it is multivariate, which variation do
they get. The answers are configured by product managers in a dashboard somewhere else, and they
change while your process is running — a rollout gets ramped from 1% to 10%, a flag gets killed at
two in the morning because it is taking the site down.

The naive version is a dictionary of booleans, and it fails on the first real requirement.
Targeting means the answer depends on who is asking: enterprise customers in the EU, users whose
email ends in the company domain, everyone on app version 4.2 or later. Percentage rollouts mean
the answer has to be *stable* — if you decide by rolling a die, a user at 10% sees the new
checkout on one page load and the old one on the next, which is worse than not shipping it. And
because a flag evaluation is on the request path, it cannot make a network call, which means the
SDK holds a local replica of the configuration and the interesting question becomes how that
replica is kept fresh and what it serves while it is stale.

Two more things make this a design problem rather than a lookup. Prerequisites: "instant refunds"
should not be servable while "payments v2" is off, and expressing that as a convention in
application code guarantees someone forgets. And caching: the same flag is evaluated for the same
user dozens of times in one request, so you want memoisation — which immediately raises the
question of what invalidates it, and the answer is not just "the flag that changed" but everything
downstream of it.

## Requirements

### Functional

1. Evaluate a flag for a context and return the value plus a machine-readable reason: off, targeted,
   which rule matched, or fallthrough.
2. Support boolean and multivariate flags through one representation, so the evaluation path does
   not branch on flag type.
3. Target by user attributes with a set of operators, combining conditions conjunctively within a
   rule and disjunctively via a composite condition.
4. Roll out by percentage with a consistent hash, so a user is sticky across evaluations and
   increasing the percentage never removes anyone already included.
5. Support individual user targets that outrank every rule, for the demo account and the customer
   on the phone.
6. Support prerequisites between flags, with cycles rejected when the flag is written rather than
   discovered when it is read.
7. Keep a local replica updated by an update stream, with push and poll delivery interchangeable.
8. Memoise evaluations, and invalidate the changed flag and everything that depends on it.
9. Return the caller's default for an unknown flag, never an exception on the request path.

### Non-functional

An evaluation is a few microseconds of pure computation with no I/O — that is the entire reason
the SDK holds a replica. Reads massively outnumber writes, so readers must never block on a
writer: the flag set is an immutable snapshot swapped by reference, so a reader either sees the
old definition or the new one, never a half-applied edit. Evaluation must be deterministic: the
same flag, context and configuration produce the same answer on every host in the fleet, which
rules out `random` and rules out anything that depends on wall-clock time. Nothing in the
evaluation path may raise on bad user data — a rule comparing a version string against a number
yields "no match," not a 500. The cache must be bounded, because the key space is the cross
product of flags and users.

### Out of scope

The dashboard, its authorisation model, and the audit log of who flipped what. Persistence and
the wire protocol — `FlagStore` stands in for a server and `StreamingSource` for an SSE
connection. Experiment analysis: the system assigns variations and would emit exposure events, but
computing significance is a data pipeline, not an SDK. Sealed or encrypted client-side evaluation
for untrusted browsers, where the whole rule set cannot be shipped down. Scheduled flag changes
and approval workflows.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `EvaluationContext` | The subject: a stable key plus arbitrary attributes, and its cache fingerprint. |
| `Condition` | Predicate interface over a context; never raises on user data. |
| `AttributeCondition` | One attribute, one `Operator`, a set of values. |
| `AnyOf` / `Not` | Composite and negation, so rule conditions compose beyond conjunction. |
| `Operator` | The closed set of comparisons a rule may use. |
| `Rollout` | Weighted split over variations, bucketed by consistent hash of an attribute. |
| `bucket_of` | The hash itself: (flag, salt, subject) to a bucket in [0, 100000). |
| `TargetingRule` | Conditions plus the variation or rollout they serve. |
| `Prerequisite` | A dependency on another flag serving a specific variation. |
| `Flag` | Immutable definition: variations, kill switch, targets, rules, fallthrough, salt, version. |
| `FlagKind` | Boolean versus multivariate, derived from the variations rather than stored. |
| `Evaluator` | The pure evaluation order: off, prerequisites, targets, rules, fallthrough. |
| `Evaluation` | Value, variation index, `Reason`, flag version, human-readable detail. |
| `Reason` | Why the value was served; returned, logged, and shown in the UI. |
| `FlagStore` | Source of truth: versioned writes, cycle checking, and fan-out to listeners. |
| `FlagUpdate` | One change on the stream; a null flag means deletion. |
| `FlagSource` | The delivery seam between the store and a client. |
| `StreamingSource` | Push delivery: the client is called synchronously on every write. |
| `PollingSource` | Pull delivery: nothing arrives until `poll`, which is the staleness window. |
| `FeatureFlagClient` | Local snapshot, bounded LRU evaluation cache, and dependency-aware invalidation. |
| `CacheStats` | Hits, misses, invalidations and evictions — the only way to tune the cache. |
| `FlagError` | Base exception; unknown-flag, invalid-flag and cycle errors specialise it. |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

There are two boundaries here and they have different rules. The **client** is on the request path
and is forbidden from raising. The **store** is a control plane and is expected to raise loudly.

### `evaluate(flag_key, context, default=None) -> Evaluation`
- **Never raises.** Not for an unknown flag, not for a missing attribute, not for a rule comparing
  a version string against a number. Every one of those is *data*, and data produces "no match" or
  the caller's default. An SDK that throws turns a config typo into an outage — this is the single
  strongest guarantee at this boundary.
- **Guarantees no I/O.** An evaluation is microseconds of pure computation against a local replica.
  A caller may put it inside a tight loop or a request-path hot path.
- **Guarantees determinism across the fleet.** The same flag, context and configuration version
  produce the same answer on every host and after every restart. Nothing consults `random`, wall
  time, or a per-process hash seed.
- **Guarantees stickiness under ramping.** A user in a rollout stays in their variation across
  evaluations, and **raising a percentage never evicts anyone already included** — the 10% cohort
  is a strict subset of the 20% cohort. Lowering it, or reordering variations, does move people;
  ramp by adding weight at the end.
- **Guarantees an explained answer.** Every `Evaluation` carries a machine-readable `Reason` (off,
  prerequisite failed, individually targeted, which rule matched, fallthrough, flag not found) plus
  the **flag version** the answer came from. The version is what makes two evaluations comparable;
  analysis pooling across a config change is analysing two different experiments.
- **Guarantees consistency, not freshness.** An answer always reflects one whole configuration
  version, never a half-applied edit. It may reflect an *old* version — see delivery below.
- **Cache semantics that matter to the caller:** results are memoised on `(flag_key, context
  fingerprint)`, where the fingerprint includes the attributes, not just the user key. Change a
  user's plan and you get a fresh evaluation. Change an attribute like `request_time` on every call
  and you get a cache miss on every call plus an LRU eviction — the cache is bounded on purpose,
  and its `stats` are exposed so this is diagnosable rather than mysterious.

### `variation(flag_key, context, default=None) -> Any` / `is_enabled(flag_key, context) -> bool`
Thin accessors over `evaluate`; same guarantees. `is_enabled` defaults to `False` and coerces —
**a multivariate flag serving a non-empty string reads as enabled**, which is almost never what the
caller meant. Use `variation` for anything that is not genuinely boolean.

### `all_evaluations(context) -> dict[str, Evaluation]`
The bootstrap payload for a browser or mobile client.
- **Guarantees** every flag is evaluated against one snapshot list, so the payload is internally
  coherent.
- **Warning:** this ships *values*, not rules — which is the point, since shipping the rule set to
  a browser leaks your targeting to anyone who opens devtools.

### `FlagStore.upsert(flag) -> Flag`
The control plane, where failing loudly is correct.
- **Guarantees** the returned flag is stamped with the new global version, and that the version
  bump, the write and the fan-out to every subscriber are one atomic step — subscribers observe
  updates in version order, and no two writers interleave.
- **Raises** `PrerequisiteCycleError` naming the full path, **before** anything is written. A cycle
  is one person's mistake and it fails for that person, rather than becoming an exception on every
  request forever after.
- Flags are immutable: an "edit" is a whole new definition, so a reader mid-evaluation completes
  against the definition it started with.

### `FlagStore.delete(key) -> None`
- **Raises** `UnknownFlagError` — deliberately *not* idempotent, because deleting a flag that isn't
  there means the operator is looking at a different environment than they think.
- Clients then fall back to the caller's default for that key, with `Reason.FLAG_NOT_FOUND`.

### `subscribe(listener) -> unsubscribe callable`
- **Guarantees** ordered, synchronous delivery under the store lock.
- **Caller must** return quickly and must not call back into the store. A slow listener blocks
  every writer; that is a stated cost of the ordering guarantee, not an oversight.

### Delivery, and what is *not* guaranteed
Update delivery is **at-most-once with no reconnection logic**. A streaming client that loses its
connection will serve its last snapshot indefinitely and report no error. The evaluation cache has
no TTL, so a missed update is a *permanently* wrong answer rather than a briefly wrong one. A
caller that needs a repair mechanism polls underneath the stream. During a ramp, two hosts
genuinely disagree for a few hundred milliseconds — fine for a feature flag, and a reason never to
build a distributed lock or a correctness-critical invariant on top of one.

### Read-only views
`stats` (hits, misses, invalidations, evictions — the only way to tune the bound),
`FlagStore.snapshot()` and `FlagStore.version`. `snapshot` returns a copy of an immutable mapping;
holding it is safe and it is stale the moment it returns.

## Design evolution

Start naive and let each version break under real pressure.

### V1 — a boolean per flag in config

`config["new_checkout"]` is read at start-up and branched on. It decouples release from deploy,
which is most of the value.

**What breaks.** It is all or nothing. Enabling for 1% of traffic, for the beta cohort, or for the
customer currently on the phone are three different asks and each needs a deploy. And when that
customer says the page looks wrong, nothing in the system can say why they got what they got.

### V2 — targeting rules and a random percentage

Each flag carries a list of conditions on user attributes, first match wins, plus
`random() < 0.10` for the ramp.

**What breaks.** `random()` re-rolls per call, so one user gets the new cart page and the old
payment page inside a single checkout, and two hosts disagree about the same person. Raising the
ramp from 10% to 20% reshuffles everybody rather than adding to them. Meanwhile a rule comparing
`version > 4` against `"4.2.0-beta"` raises — on the request path, in production.

### V3 — consistent hashing and a named precedence order

`bucket_of` hashes `(flag, salt, subject)` into `[0, 100000)` and cumulative weight ranges pick the
variation: sticky per user, independent per flag, and monotonic, so growing a variation only ever
adds people. Conditions return "no match" on bad data instead of raising, and precedence becomes a
documented order — off, prerequisites, targets, rules, fallthrough — each tagged with a `Reason`.

**What breaks.** Prerequisites are a graph. `checkout-v2` requiring `payments-v3` requiring
`checkout-v2` is a stack overflow discovered at read time, on a request. And a memoised evaluation
of `checkout-v2` goes stale when `payments-v3` changes, even though `checkout-v2` did not.

### V4 — immutable snapshot with dependency-aware invalidation

Shipped. `FlagStore` rejects cycles when the flag is *written*, so the request path never meets
one; `Evaluator.MAX_DEPTH` stays as the backstop for the day something bypasses the store. The
client holds an immutable mapping swapped wholesale on update, so a reader sees the old definition
or the new one and never half an edit — and `evaluate` runs entirely outside the lock.
`_reverse_dependencies` builds the transitive closure, so an update to one flag drops the cached
evaluations of everything downstream of it.

**What it costs.** That closure is recomputed on every update — right for hundreds of flags, wrong
for a hundred thousand. The cache key is the whole context fingerprint, so one changed attribute
misses on every flag for that user. And the bound is an LRU because the key space is flags × users;
an unbounded memo here is a memory leak wearing a performance costume.

## Design patterns

**Strategy with a Composite** is the targeting seam. `Condition.matches(context)` has three
implementations: `AttributeCondition` does the real comparison, and `AnyOf` and `Not` compose
conditions into a small boolean algebra without the evaluator knowing anything about it. A rule
holds a tuple of conditions and requires all of them, so conjunction is free and disjunction costs
one `AnyOf`. Adding a segment condition — "is this user in the beta segment" — is a fourth
implementation and touches nothing else.

**Observer** connects the store to the clients. `FlagStore.subscribe` registers a listener,
`upsert` and `delete` publish a `FlagUpdate`, and `FeatureFlagClient._on_update` swaps its
snapshot and invalidates the affected cache entries. The `FlagSource` interface sits in between so
that push and pull delivery are interchangeable: `StreamingSource` subscribes directly,
`PollingSource` diffs versions when someone calls `poll`. The client is written once and does not
know which it has.

**Snapshot swap** — immutability used as a concurrency technique. `Flag` is frozen and the client
holds a `Mapping[str, Flag]` that is replaced wholesale rather than mutated. A reader copies the
reference under the lock and then evaluates outside it, so the evaluation cannot observe a
partially applied update and writers never wait on readers. `dataclasses.replace` is how every
"edit" is expressed.

**Null object, quietly**: an unknown flag produces an `Evaluation` carrying the caller's default
and `Reason.FLAG_NOT_FOUND` rather than an exception. On the request path, a flag SDK that throws
is a flag SDK that takes down the service it was meant to protect.

## Key decisions and trade-offs

I chose a consistent hash over a stored assignment table. Hashing `flag.salt` and the bucketing
attribute is stateless, identical on every host, needs no storage proportional to the user base,
and works for users the system has never seen. The cost is that you cannot retarget an individual
user without changing their bucket — which is exactly what individual targets are for — and that
changing the salt reshuffles everybody, so the salt is per flag and never edited casually. I would
add a stored assignment table only for long-running experiments where regulatory or statistical
requirements demand a frozen cohort.

I chose to select the variation by cumulative weight ranges rather than by hashing per variation.
That single decision is what makes ramping monotonic: a user with bucket 4,321 is in the first
variation whether its weight is 10,000 or 20,000, so growing a rollout only ever adds users. The
demo asserts it directly — the 10% cohort is a strict subset of the 20% cohort. The trade-off is
that reordering or resizing an interior variation does reshuffle users after it, which is why
experiments should be built by adding weight to the end rather than by rewriting the split.

I chose to reject prerequisite cycles at write time rather than tolerate them at read time. A
cycle is a configuration error made by one person, and it should fail for that person immediately
rather than turn into an exception on every request afterwards. The evaluator still carries a
depth guard, because defence in depth costs one integer and the store is not the only way flags
could arrive. The cost is a graph walk on every write, which is irrelevant at write rates measured
in flags per hour.

I chose to key the evaluation cache on the context *fingerprint* — the user key plus its sorted
attributes — rather than on the user key alone. Keying on the key alone is faster and smaller and
it is wrong: the same user with an upgraded plan is a different evaluation, and the resulting bug
is the kind that survives three sprints. Building the fingerprint costs a string join per
evaluation, which is why the cache is a real win only when the same context is evaluated many
times, which is precisely what happens within one request.

I chose to invalidate the transitive dependents of a changed flag, not just the flag itself. Get
this wrong and a dependent flag serves a value its prerequisite no longer permits, which is the
subtle failure of caching a derived result. The reverse dependency closure is recomputed on every
snapshot swap, which is O(flags) per update; at ten thousand flags and frequent updates I would
maintain it incrementally instead.

I chose to call listeners synchronously while holding the store lock. That gives every subscriber
the same update order and makes the demo deterministic, and it means a slow subscriber blocks
writers. In production the listener does nothing but enqueue, and the client applies updates on
its own thread — the guarantee to preserve when doing so is per-flag ordering, not global ordering.

## Concurrency and failure modes

There are two pieces of shared mutable state and they are guarded differently. The store's
dictionary of flags is behind an `RLock` held across the cycle check, the version bump, the write
and the fan-out, so subscribers observe updates in version order and no writer interleaves with
another. The client's snapshot reference and its cache are behind the client's own lock, but the
lock is held only to read the reference or mutate the cache — never across an evaluation. Because
the snapshot is immutable, an evaluation that started before an update completes against the old
configuration and reports the old version, which is correct rather than torn. The demo proves this
by running six reader threads against a flag being rewritten twenty times and asserting that every
observed (version, value) pair is consistent with what that version actually said; a torn read
would show a version reporting the other version's value.

What still breaks. Delivery is at-most-once with no reconnection logic: if a streaming client is
disconnected it will happily serve its last snapshot forever, which is why real SDKs poll on a
long interval underneath the stream as a repair mechanism, and why `PollingSource` is in the file.
Different hosts apply the same update at different instants, so during a ramp two servers
genuinely disagree for a few hundred milliseconds — acceptable for flags, not acceptable if you
build a distributed lock out of one. The cache is invalidated on update but has no TTL, so a
missed update is a permanently wrong answer rather than a briefly wrong one. Prerequisite
evaluation is recursive and bounded by depth rather than by a topological order, so a deep chain
costs repeated evaluation of shared ancestors — memoising within a single evaluation would fix it
and is not worth the complexity below about five levels. And an attribute whose value changes
between two evaluations in the same request produces two different cache entries and can produce
two different answers, which is correct but surprising if the attribute is something like
`request_time`.

## Expectations by level

Target level: **Senior / Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Someone kills `payments-v2` at 2 a.m. `instant-refunds` has a prerequisite on it, but its evaluation for that user is already memoised — so it keeps serving on, indefinitely, and the prerequisite exists precisely to stop that. Invalidating only the flag that changed passes every test that does not combine a prerequisite chain with a warm cache, which is every test anyone writes.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Flags evaluate for a context, targeting rules match on attributes, and a percentage rollout puts roughly the right share of users in each variation.
- A flag is a definition object with an operator enum and typed conditions, not a dict of strings parsed at each call site.

### Senior — expected
- Bucketing is a stable hash of `(flag key, salt, subject)` — never `random()`, never Python's `hash()`, which is per-process randomised for strings.
- Variations are selected by cumulative weight ranges, so ramping 10% to 20% only ever *adds* users.
- The evaluation order is one documented sequence — off, prerequisites, individual targets, rules, fallthrough — and the same path serves boolean and multivariate flags without branching on type.
- Nothing on the evaluation path raises: an unknown flag, a missing attribute, or a type-mismatched comparison yields the caller's default or "no match", with a reason attached.

### Staff — differentiators
- Invalidates the transitive dependents of a changed flag, and can explain why the cache key must include the attributes and not only the user key.
- Rejects prerequisite cycles at *write* time and says why: a bad write should fail for the one person who made it, not on every request afterwards.
- Names what the system does not promise — at-most-once delivery, no TTL on the cache, hosts disagreeing for hundreds of milliseconds during a ramp — and concludes unprompted that you must never build a distributed lock on top of a flag.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×3 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×2 | | |
| 6 | API hygiene | ×3 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Deciding a percentage rollout with `random()`. It produces the right aggregate distribution and a
user who flickers between variations on every request, which corrupts the experiment and makes the
feature look broken. The fix is a hash of a stable identity, and it should be the first thing you
say when the interviewer mentions rollouts.

Hashing the user id alone, without the flag key or a salt. Every flag then puts the same unlucky
users in the low buckets, so the same cohort receives every canary and every experiment is
correlated with every other one.

Choosing the variation by hashing each variation separately, or by `hash % n`. Both break
monotonic ramping: a user in the 10% cohort can drop out when you go to 20%, which produces
support tickets about features disappearing.

Using Python's built-in `hash()` for bucketing. It is randomised per process for strings, so the
same user gets different variations on different hosts and after every restart.

Caching evaluations on the user key without the attributes. The user upgrades, the targeting rule
should now match, and the cache says otherwise.

Invalidating only the flag that changed. Anything with a prerequisite on it is now stale, and the
symptom — a dependent feature staying on after its dependency is killed — is exactly what
prerequisites existed to prevent.

Letting evaluation throw. A missing attribute, a regex against a number, an unknown flag key: each
of these is data, and each must produce "no match" or the caller's default. An SDK that raises
turns a config typo into an outage.

Making the flag object mutable and editing it in place. Readers then see half an edit, and the
"why did the value change mid-request" bug is unreproducible.

Forgetting the kill switch. Every flag needs an off state that bypasses all targeting, because the
person reaching for it at 2 a.m. must not have to reason about rules.

## Follow-up questions

1. **How do you support user segments — "everyone in the beta programme"?** A `SegmentCondition`
   implementation that resolves a segment key against the same snapshot, with segments defined by
   the same condition objects plus explicit include and exclude lists. It is a fourth `Condition`,
   and the fact that it needs the snapshot is the argument for passing an environment into
   `matches` rather than only the context.
2. **How do you measure whether the experiment worked?** Emit an exposure event on every
   evaluation that served a rollout variation, sampled and batched, keyed by flag, variation and
   flag version. The version matters: analysis that pools data across a configuration change is
   analysing two different experiments.
3. **What happens when the SDK cannot reach the server at start-up?** Fall back to a bundled file
   of last-known-good values, then to the caller's defaults. Never block application start-up on
   flag delivery, and expose an `initialised` signal so a caller that cares can wait.
4. **How would you evaluate flags for a browser client without shipping every rule?** Evaluate on
   the server and send a bootstrap payload of values, which is what `all_evaluations` produces,
   then keep it fresh over a socket. The trade is a round trip on context change versus leaking
   your targeting rules to anyone who opens the devtools.
5. **Two flags must be mutually exclusive — a user can be in experiment A or B but not both.**
   Bucket both from the same attribute with a shared salt and give them disjoint ranges of the
   bucket space, which is a mutual-exclusion group. Expressing it with prerequisites also works
   but only for two flags and reads worse.
6. **How do you clean up flags?** Track last-evaluated timestamps per flag and per variation and
   report flags that have served one variation exclusively for thirty days; they are dead code
   plus a config entry. The stale-flag graveyard is the real operational cost of this system.
7. **How do you test code behind a flag?** Inject a client backed by a fixed in-memory store, or
   evaluate against an explicit context in the test. The design makes this easy precisely because
   `Evaluator` is a pure function of a snapshot.
8. **Can this system do dynamic configuration, not just flags?** Yes — the variations are arbitrary
   values, so a multivariate flag whose variations are timeout numbers or JSON blobs is dynamic
   config with targeting. The caution is that config consumers usually want a schema and a
   validation step that booleans do not need.
9. **What happens if the store publishes updates faster than a client can apply them?** With
   synchronous listeners, writers slow down. With a queue, the client falls behind and must be able
   to coalesce — for flags, only the latest version of each key matters, so a keyed queue that
   drops superseded updates is both correct and bounded.

## Complexity

Let `F` be the number of flags, `R` the rules on a flag, `C` the conditions per rule, `P` the
prerequisite depth, and `U` the number of distinct contexts.

`Evaluator.evaluate` is O(R·C + P) — a linear scan of rules, short-circuiting on the first match,
plus one recursive evaluation per prerequisite. `bucket_of` is one SHA-1 over a short string, and
`Rollout.variation_for` is O(V) in the number of variations for the cumulative walk, which is a
handful. Individual target lookup is O(targets) sets, each a constant-time membership test.

`FeatureFlagClient.evaluate` is O(1) on a cache hit plus the fingerprint construction, which is
O(attributes log attributes) for the sort — the honest cost of correct cache keying, and worth
memoising on the context object if profiling says so.

`FlagStore.upsert` is O(F) for the snapshot copy and O(F + edges) for the cycle check, plus O(L)
listener notifications. `FeatureFlagClient._on_update` is O(F + edges) to rebuild the reverse
dependency closure and O(cache) to scan for invalidation, which is the one operation in the file
that would need rethinking at ten thousand flags: index cache keys by flag key and both become
proportional to what actually changed.

Space is O(F) for the snapshot per client and O(min(F·U, max_entries)) for the cache, which is why
the cache is an LRU with a bound rather than a dictionary.

## Run it

```bash
python3 problems/feature-flags/solution.py
```

The demo runs fourteen scenarios against one store. It kills and enables a boolean flag, targets
EU enterprise users by attribute, shows an individual target outranking every rule, splits ten
thousand users 50/30/20 across a multivariate rollout and checks the observed shares, evaluates one
user fifty times to show stickiness, and ramps a canary from 10% to 20% asserting that nobody is
evicted. It then blocks a flag on a failed prerequisite, proves the dependent's cache entry is
invalidated when the prerequisite flips back, refuses a prerequisite cycle at write time, shows
cache hits and LRU evictions, falls back to a default for an unknown flag, contrasts a streaming
client that updates instantly with a polling client serving a stale value until `poll`, and
finally runs six reader threads against twenty live rewrites to show that no evaluation ever sees
a half-applied update.
