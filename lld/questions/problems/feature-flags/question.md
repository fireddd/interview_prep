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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
