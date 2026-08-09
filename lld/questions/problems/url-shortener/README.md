# URL Shortener

> Build the service behind a short link: base62 codes, vanity aliases, collision handling, expiry
> and click analytics.

**Archetype:** Cache & Storage · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/url-shortener)

## Problem

Take a long URL, return a six-character code, and redirect anyone who visits it. The data model
is a map from code to URL, which is why interviewers like this problem: there is nothing to hide
behind, so the discussion goes immediately to the parts that matter.

The first is how you mint codes. The standard answer is a counter rendered in base62 — 62 symbols
because URLs are case-sensitive and alphanumerics survive copy-paste and logging — and it is
collision-free by construction, which is a genuinely strong property. It is also enumerable:
`sho.rt/AbC1` implies `sho.rt/AbC2`, so anyone can scrape every link you have ever created,
including the ones people assumed were private because they were only shared with two colleagues.
The fix is not to abandon the counter but to make the mapping from counter to code
non-sequential while keeping it invertible, which multiplying by a constant coprime to the code
space does in two lines. The alternative is hashing the URL, which gives idempotent shortening for
free — retry the same request, get the same code — and reintroduces real collisions, which you
must then handle by salting and retrying rather than by overwriting.

The second is that the read path dwarfs the write path. A link is created once and resolved
thousands of times, which shapes everything: the resolve path should be one lookup, the click
counter must not become a contention point, and the analytics recording must not be able to fail
the redirect. That last point is a design decision worth stating explicitly — if the analytics
sink is down, users still get where they are going.

## Requirements

### Functional

1. `shorten(url)` validates and canonicalises the URL and returns a short code.
2. Code generation is pluggable: sequential base62, scrambled base62, hash-based, and sharded.
3. A code collision is retried up to a budget and then reported, never silently overwritten.
4. Custom aliases are supported, validated against a character rule, and refused if reserved or
   already taken.
5. Shortening the same URL for the same owner is idempotent and returns the existing link.
6. `resolve(code)` returns the long URL, counts a click, and emits a click event.
7. Links may carry a TTL; resolving an expired link raises and reaps it.
8. Analytics is pluggable: exact in-memory, sampled with scaled estimates, or off entirely.
9. Reports break clicks down by referrer, device and day.
10. `peek(code)` inspects a link without counting a click.

### Non-functional

Resolve is O(1) — a dict lookup, a counter increment, and an event handed to the analytics sink
outside the service lock. Code generation is safe under concurrency and never issues the same code
twice. Analytics must never be able to break a redirect. Time comes from an injected clock so TTL
and day-bucketing are asserted rather than slept through. Sampling must be deterministic in tests.

### Out of scope

The HTTP layer, redirect status codes (301 versus 302 is a real decision — 301 is cached by the
browser and kills your analytics) and rate limiting. Persistence and the read-replica topology.
Geographic and unique-visitor analytics, which need visitor identity. Malware and phishing
screening of target URLs, which every real shortener needs.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `UrlShortener` | Shorten, resolve, delete; owns code allocation, links and the lock |
| `Base62` | Integer to code and back; the encoding at the centre of the problem |
| `CodeStrategy` | Abstract seam: produce a candidate code for a URL and attempt number |
| `SequentialBase62` | Counter in base62: dense, collision-free, enumerable |
| `ScrambledBase62` | Counter times a coprime multiplier: still invertible, not guessable |
| `HashBase62` | Digest of the URL: idempotent, and genuinely collides |
| `ShardedSequentialBase62` | One residue class per host, so N hosts need no coordination |
| `ShortLink` | The stored entity: code, URL, owner, expiry, exact click count |
| `ClickEvent` | Frozen record of one resolution |
| `ClickReport` | Aggregated view: totals by referrer, device and day |
| `AnalyticsSink` | Abstract seam: where click events go |
| `InMemoryAnalytics` | Exact counts with their own lock |
| `SamplingAnalytics` | Records one in N and scales the report back up |
| `NullAnalytics` | Privacy mode or load-shedding; the redirect still works |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `shorten(long_url, *, owner='anonymous', alias=None, ttl=None, ...) -> ShortLink`
- **Guarantees** the returned code is unique and immediately resolvable.
- **Raises** `InvalidUrlError`, `InvalidAliasError` (malformed or reserved), `AliasTakenError`,
  `CodeExhaustionError` when no free code was found within the retry budget.

### `resolve(code, *, referrer='direct', device='desktop') -> str`
The hot path.
- **Guarantees** the click is counted exactly once, atomically with the lookup.
- **Raises** `CodeNotFoundError`, `LinkExpiredError` — distinct on purpose; an expired link once
  existed and that is worth telling the caller.

### `peek(code) -> ShortLink`
Resolve **without counting a click** — previews, moderation, health checks. **Raises**
`CodeNotFoundError`. Never use `resolve` where you mean `peek`; it corrupts analytics.

### `delete(code, *, requester) -> None`
- **Raises** `CodeNotFoundError`, and `ShortenerError` when the requester is not the owner.

### `stats(code) -> ClickReport` / `short_url(link) -> str`
Reads. `stats` is a snapshot and may lag concurrent resolves.

## Design evolution

### V1 — auto-increment id, rendered in base62

`links[Base62.encode(next_id)] = url`. Dense, collision-free by construction, and the code decodes
back to a database key.

**What breaks.** The codes are `4c9`, `4cA`, `4cB`. An attacker holding one link walks the corpus by
incrementing, and people shorten links to unlisted documents. That is a privacy incident, and no
rate limit fixes an ordered key space.

### V2 — scramble the counter, and allocate under a lock

Multiply by a constant coprime to 62^6: still unique, still invertible (`unscramble` proves it),
visually unordered. Check-then-insert is one critical section, so two shorteners cannot be handed
the same code.

**What breaks.** The counter is process-local. Deploy a second host and both issue the same codes on
day one — one customer's link resolving to another customer's URL. And a client retrying `shorten`
over a flaky network gets two links, because nothing knows the two requests were the same request.

### V3 — generation as a seam, plus a reuse index

`CodeStrategy.next_code(url, attempt)` — the attempt number lets `HashBase62` salt itself after a
collision instead of returning the same digest forever. `ShardedSequentialBase62` gives each host a
residue class, and `_by_url` keyed on `(owner, url)` makes shortening idempotent per owner.

**What breaks.** Counting clicks. `resolve` outnumbers `shorten` by orders of magnitude, so
appending a `ClickEvent` inside the service lock makes every redirect queue behind link creation —
and a wedged sink holds that lock while every redirect stalls.

### V4 — analytics behind its own sink and its own lock

The lookup, the expiry check and `link.clicks += 1` stay under the service lock; the event goes to
`AnalyticsSink.record` after it is released. `SamplingAnalytics` records one in N and scales back,
flagged `estimated`; `NullAnalytics` makes "analytics off" configuration rather than a branch.

**What it costs.** Two sources of truth that disagree by design, and recording is still synchronous,
so a slow sink adds latency even without the lock. And `_by_url` is a secondary index maintained by
`delete` but not by the lazy expiry reap in `resolve`, so it can outlive the link it points at —
the standard hazard of an index summarising state it does not own.

## Design patterns

**Strategy** on the two axes. `CodeStrategy.next_code(url, attempt)` takes the attempt number,
which is what lets a hash strategy salt itself after a collision instead of returning the same
digest forever — a signature detail that shows the interface was designed for the failure case,
not just the happy one. `AnalyticsSink` is the second: swapping `InMemoryAnalytics` for
`SamplingAnalytics` changes the cost model of the hot path without touching the service, and
`NullAnalytics` is the Null Object that makes "analytics disabled" a configuration rather than a
branch in the resolve path.

**Value Object** for `ClickEvent` and `ClickReport`, both frozen. Events are immutable because
analytics must be able to buffer, replay and forward them without any risk of mutation; reports
are immutable because they are snapshots of a moving counter.

**Registry** is the reserved-alias set plus the alias pattern: a tiny piece of policy kept in one
place rather than scattered through validation code.

**Template Method** is the relationship between `SequentialBase62` and
`ShardedSequentialBase62` — the subclass changes the stride and inherits everything else, which
is the honest amount of difference between "one host" and "N hosts".

## Key decisions and trade-offs

I chose a scrambled counter as the default over both a plain counter and a hash. A plain counter
is enumerable, and enumeration on a link shortener is a privacy incident rather than a
performance problem — people paste links to unlisted documents. A hash reintroduces collisions
and gives up the neat property that a code decodes back to a database key. Multiplying the counter
by a constant coprime to 62^6 keeps uniqueness and invertibility while destroying the visual
sequence, and it costs one multiplication. It is not cryptographic: an attacker who collects
enough codes can recover the multiplier. If codes needed to be genuinely unguessable I would
encrypt the counter with a format-preserving cipher over the same domain, which keeps every
property and adds real secrecy.

I chose to make hashing available anyway, because idempotency is worth real money. A client that
retries a shorten request over a flaky network gets one link instead of two, with no dedup index.
The cost is collision handling, which is why the service retries with a salted digest and counts
collisions rather than trusting the hash space.

I chose per-owner idempotency for URL reuse rather than global. Two different customers shortening
the same marketing URL want separate codes because they want separate analytics; the same customer
shortening it twice wants one code. Keying the reuse index on `(owner, url)` expresses exactly
that, and the demo asserts both halves.

I chose to record the click event outside the service lock, and to give the analytics sink its own
lock. Resolves outnumber creates by orders of magnitude, so making the redirect path contend with
link creation is the wrong bottleneck. It also means a slow or wedged analytics sink cannot block
the resolve path holding a lock — though it can still block the calling thread, which is why a
production build would hand the event to a queue and return.

I chose to keep an exact per-link counter on `ShortLink` in addition to the analytics sink. It
makes `peek` cheap, and it keeps a source of truth when analytics is sampled or disabled. The
honest trade-off is that this counter is the one piece of per-link contention on the hot path, and
at very high scale it should become a sharded counter or a periodically flushed thread-local
tally, at the cost of exactness.

## Concurrency and failure modes

The invariant is that two links never share a code. Every strategy guards its own counter, and the
service checks the map and inserts inside one critical section, so a check-then-insert cannot
interleave. Moving the check outside the lock is the classic bug and produces a silent overwrite:
one customer's link starts resolving to another customer's URL, which is about as bad as a bug
gets in this domain.

The click counter is the second shared mutable value. `link.clicks += 1` is not atomic in general,
so it happens under the lock; the demo fires eight threads at one link and asserts the total is
exactly 400, which is the assertion that fails if you move the increment out.

Expiry is evaluated lazily on resolve, and the expired link is reaped there, so a second attempt
reports `CodeNotFoundError` rather than `LinkExpiredError`. That is deliberate: distinguishing the
two tells an enumerating attacker which codes were ever valid.

What still breaks: sampled analytics is an estimate and will disagree with the exact counter, which
confuses people looking at two dashboards — the report carries an `estimated` flag precisely so the
UI can say so. Recording the click synchronously means a slow sink adds latency to the redirect;
the fix is a bounded queue with a drop policy, which trades click accuracy for availability, and
that is the right trade. And nothing here handles the shared-counter problem across processes: the
sharded strategy solves it by partitioning the id space, but a naive multi-process deployment of
`SequentialBase62` would issue duplicate codes on day one.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Two concurrent `shorten` calls generating the same random code, and a custom alias racing a generated one onto the same key.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Long URLs map to short codes and resolve back.
- Codes are generated and stored uniquely.

### Senior — expected
- Code allocation is collision-safe under concurrency, with a bounded retry budget rather than an unbounded loop.
- Custom aliases are validated against a reserved list and cannot hijack an existing code.
- Expiry is lazy on resolve; an expired link is a distinct error from a missing one.
- The click counter is incremented under the lock; analytics work happens outside it.

### Staff — differentiators
- Separates `resolve` (counts) from `peek` (does not) and knows why moderation tooling needs the latter.
- Can state why base62 over a counter leaks volume, and what a random or hashed scheme costs.
- Bounds the retry budget and defines what happens when the keyspace genuinely fills.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×3 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×1 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Hashing the URL and truncating without any collision handling. A 6-character base62 space is 5.7e10
values, and the birthday bound means collisions start appearing around a quarter of a million
links. Truncating a hash and hoping is the single most common error in this problem.

Using an auto-increment id directly as the public code and not mentioning enumeration. If the
interviewer has to raise it, you have lost the point.

Storing the URL unnormalised. `https://Example.com/x/` and `https://example.com/x` are the same
page and produce two codes, breaking both dedup and analytics grouping.

Letting a custom alias shadow an application route. `/api` as a vanity alias is an outage.

Counting clicks by incrementing a row in the primary store on every redirect. It makes the hot path
a write path against the same lock that serves reads, and it is the first thing that falls over
under a viral link.

Returning a 301 permanent redirect and then wondering why click counts are far lower than reality.
Browsers cache 301s and never come back; 302 keeps analytics honest at the cost of a round trip.

Forgetting that resolve is a read path that must survive analytics being down. If the sink throws
and the redirect fails with it, the design has the dependency backwards.

## Follow-up questions

1. **How do you generate codes across many hosts without a central counter?**
   `ShardedSequentialBase62` — each host owns a residue class mod N. Alternatives are pre-allocated
   ranges from a coordination service, or a Snowflake-style id with a machine field.
2. **How do you make codes unguessable, properly?** Encrypt the counter with a
   format-preserving/Feistel cipher over the 62^6 domain. Every id maps to a unique scrambled code,
   there are still no collisions, and recovering the mapping requires the key.
3. **301 or 302?** 302 unless you are certain the mapping is permanent and you do not care about
   per-click analytics. 301 is cached aggressively and makes both analytics and later edits
   impossible.
4. **How do you scale reads?** The mapping is immutable, so it caches perfectly: an LRU in front of
   the store, or a CDN edge doing the redirect. The only non-cacheable part is the click count,
   which is exactly why analytics should be asynchronous.
5. **How do you count unique visitors rather than clicks?** You need visitor identity — a cookie or
   a hashed IP-plus-user-agent — and an approximate set structure like HyperLogLog per link per
   day, since storing every visitor id per link does not scale.
6. **How do you expire links at scale?** Lazily on read for correctness, plus a background sweep
   over an index ordered by expiry time. Never a timer per link.
7. **What happens when a link is reported as malware?** You need a moderation state on the link and
   a check in the resolve path, which is why `peek` exists separately from `resolve` — moderation
   tooling must be able to inspect without counting a click.
8. **How would you support link editing?** Only for the owner, and only if you accept that a shared
   code can start pointing somewhere else — which is a phishing vector. Most shorteners refuse, and
   that refusal is a design decision worth defending.

## Complexity

`shorten` is O(1) expected: one code generation, one dict lookup, one insert, times the number of
collision retries, which is 1 for the counter strategies and very close to 1 for the hash strategy.
`resolve` is O(1) — a lookup, an increment, and an O(1) event record. `Base62.encode` and `decode`
are O(len(code)), which is six or seven characters, so effectively constant. `report` is O(distinct
referrers plus devices plus days) for one link. Space is O(links) plus, for exact analytics,
O(links × distinct referrers × days) — which is precisely the term that grows unpleasantly and the
reason sampling exists.

## Run it

```bash
python3 problems/url-shortener/solution.py
```

The demo round-trips base62, prints sequential codes next to scrambled ones so the enumeration
problem is visible, shortens and resolves with URL canonicalisation and per-owner idempotency,
walks the alias guard rails, forces a code collision to show the retry path, expires a link on a
fake clock, breaks 1000 clicks down by referrer and day, compares exact against sampled against
disabled analytics, and finishes with eight threads minting 400 unique codes and counting 400
clicks exactly.
