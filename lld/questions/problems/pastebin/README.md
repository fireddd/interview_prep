# Pastebin

> Build a service that stores a blob of text behind a short opaque key, with expiry, visibility
> levels and syntax metadata.

**Archetype:** Cache & Storage · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/pastebin)

## Problem

A user pastes a stack trace, picks "expires in one hour", and gets back a URL they drop into a
chat window. The data model is almost insultingly simple — key, text, a few fields of metadata —
and that is exactly why the question is asked: with nowhere to hide behind entity modelling, what
is left is the three decisions that actually matter.

The first is key generation. Keys are short because humans copy them, and short means the key
space is finite and collisions are possible. You can generate random keys and retry on collision,
you can hand out a counter encoded in base62, or you can derive the key from a hash of the
content. Each is right for a different product: random keys are unguessable, which is the only
thing making an "unlisted" paste unlisted; sequential keys are dense and never collide but let
anyone walk the entire corpus by incrementing; content-hashed keys deduplicate identical pastes
and leak the existence of any text an attacker can guess.

The second is expiry, and it is more interesting than a timestamp comparison because there are
several kinds. Wall-clock TTL is the common one. Burn-after-reading expires on a view count, not
a clock, which means the check and the increment must be atomic or two simultaneous readers both
see a one-view paste. And real products offer combinations — "one day or three reads, whichever
comes first" — which is a composite of policies rather than a bigger if-statement. The third
decision is visibility, where the honest distinction is that unlisted is not a permission at all:
it is security by key entropy, and it only works if the keys are random.

## Requirements

### Functional

1. `create(content)` stores a paste and returns an opaque key.
2. Key generation is pluggable: random, sequential and content-hashed all ship.
3. A generated key that is already taken is retried up to a budget, then reported as an error.
4. Custom vanity keys are supported and are rejected if reserved or already taken.
5. Expiry is pluggable: never, TTL, burn-after-reading, and any combination of those.
6. Reading an expired paste raises, reaps it, and subsequent reads report it as simply absent.
7. Visibility is `PUBLIC`, `UNLISTED` or `PRIVATE`; only public pastes appear in listings and
   private pastes are readable only by their author.
8. Each paste carries syntax metadata: language (inferred from filename if not given), byte size,
   line count and view count.
9. `purge_expired()` sweeps eagerly; `delete` requires ownership.

### Non-functional

Reads dominate writes by orders of magnitude, so the read path is one dict lookup plus a policy
call. Key allocation and view counting are the two contended operations and both are atomic.
Expiry is evaluated lazily on read so correctness never depends on a sweeper running. Time comes
from an injected clock, so TTL behaviour is asserted rather than slept through. Content is
immutable after creation.

### Out of scope

Rendering and syntax highlighting, which is a client concern — the service stores the language
tag, not tokens. Full-text search over pastes. Accounts, authentication and password-protected
pastes, which would slot in beside visibility. Rate limiting and abuse detection, named as a
follow-up. Storage tiering for very large pastes.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `PasteService` | Create, read, list, delete, sweep; owns key allocation and the lock |
| `Paste` | The stored entity: content, metadata, and the mutable view counter |
| `PasteMetadata` | Frozen listing projection — everything except the body |
| `Visibility` | Closed set: public, unlisted, private |
| `Language` | Closed set of syntax tags, with filename-extension inference |
| `KeyGenerator` | Abstract seam: mint a candidate key for a given attempt number |
| `RandomKeyGenerator` | Base62 randomness; unguessable, retried on collision |
| `SequentialKeyGenerator` | Base62 counter; dense and collision-free, but enumerable |
| `ContentHashKeyGenerator` | Key derived from content; dedups identical pastes |
| `ExpiryPolicy` | Abstract seam: is this paste still readable |
| `NeverExpires` | Permanent pastes |
| `TimeToLive` | Wall-clock deadline |
| `BurnAfterReading` | View-count deadline |
| `AnyExpiry` | Composite: expired as soon as any child policy says so |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `create(content, *, author='anonymous', title='', language=None, ...) -> Paste`
Returns the created paste — `paste.key` is the opaque key, and the metadata rides along so a
caller does not need an immediate `describe` round-trip. **Raises** `ContentTooLargeError`.

### `read(key, *, viewer='anonymous') -> str`
The hot path, and the one with real semantics.
- **Guarantees** for a burn-after-reading paste, the check and the decrement are atomic: under
  concurrent readers **exactly one** receives the content and the rest get `PasteExpiredError`.
- **Raises** `PasteNotFoundError`, `PasteExpiredError` (expired *or* burnt), `AccessDeniedError`.
  These are deliberately distinct — do not collapse them.

### `describe(key, *, viewer='anonymous') -> PasteMetadata`
Metadata **without** consuming a read. Safe for previews.

### `delete(key, *, requester) -> None`
- **Raises** `AccessDeniedError` unless the requester owns it; `PasteNotFoundError`.

### `list_public() -> list[PasteMetadata]`
- **Guarantees** only `PUBLIC` pastes appear. `UNLISTED` ones exist and are readable by key but are
  **never enumerable** — that is the entire difference between the two.

### `purge_expired() -> int`
Reclaims memory. **Guarantees nothing about correctness**: lazy expiry on read already ensures an
expired paste is unreadable whether or not this ever runs.

## Design evolution

### V1 — a dict and a counter

`pastes[key] = content`, keys minted from an incrementing counter rendered in base62. Dense, never
collides, and `create` is two lines.

**What breaks.** The product has an unlisted tier — readable by key, never enumerated — and
sequential keys make that a lie: an attacker with one key increments it and walks the whole corpus.
Unguessability is a property of the generator, not a feature added later.

### V2 — random base62 keys, retried on collision

`RandomKeyGenerator` mints a candidate, `_allocate` checks it under the service lock, and a taken
key is retried up to a budget before raising. Vanity keys pass the same check.

**What breaks.** Expiry. A timer per paste does not survive a restart and does not scale to
millions of live pastes; a nightly sweep is worse, because a paste read one second after its
deadline is still served.

### V3 — expiry evaluated on read

`read` checks whether the paste is still live, and reaps it on the read that discovers it is dead —
so a second attempt raises `PasteNotFoundError` rather than confirming the key was ever valid.
`purge_expired()` exists only to reclaim memory.

**What breaks.** Burn-after-reading makes the check a two-step: the predicate reads `paste.views`
and the read path increments it, so eight threads hitting a one-view paste all observe `views == 0`
and all get the content. And expiry stops being one rule — a deadline, a view budget, or both.

### V4 — policies at both seams, one lock around the read

`ExpiryPolicy` takes the `Paste` itself, so `TimeToLive` and `BurnAfterReading` share a shape and
`AnyExpiry` composes them. `KeyGenerator` takes `(content, attempt)`, letting a hash generator
perturb itself after a collision. The expiry check and the increment share one lock, so exactly one
reader wins.

**What it costs.** That lock sits on the read path of a service where reads dominate; sharding by
key prefix is the named escape. Expired pastes hold memory until touched. And `ExpiryPolicy`
receiving the whole entity couples the seam to `Paste`.

## Design patterns

**Strategy** twice, and the two seams answer the two follow-up questions this problem always
generates. `KeyGenerator` takes `(content, attempt)` — the attempt number is what lets a
content-hash generator perturb itself after a collision instead of looping forever on the same
digest. `ExpiryPolicy` takes the paste itself rather than a timestamp, which is what allows
burn-after-reading to exist at all: expiry is a function of paste state, not only of the clock.

**Composite** is `AnyExpiry`. It implements `ExpiryPolicy` and holds a list of them, so "one hour
or three views" needs no new concept, and `expires_at` correctly reports the nearest real
deadline for display. This is the pattern earning its place: without it, combining policies means
a boolean matrix inside the service.

**Value Object** is `PasteMetadata`, frozen and slotted. Listings return metadata, never the
paste, so a caller iterating the public list cannot accidentally hold a megabyte of text per row
or mutate the view counter.

**Enum** for `Visibility` and `Language` because both are genuinely closed sets with behaviour
attached — `Language.from_filename` puts extension inference next to the values it produces
rather than in a helper module.

## Key decisions and trade-offs

I chose random keys as the default over a sequential counter. Sequential keys are strictly better
on collisions (there are none) and on density, and they are what I would pick if every paste were
public. But the product has an unlisted tier, and unlisted with predictable keys is a lie: an
attacker increments and reads everything. Random keys make the service pay a uniqueness check and
a retry loop, and that is the correct price. I would switch to a hybrid — a counter encrypted
with a block cipher, giving dense unique keys that are not sequentially guessable — if key length
became a real constraint.

I chose lazy expiry on read with an optional sweep, rather than a scheduled deletion per paste. A
timer per paste does not survive a restart and does not scale; a sweep alone is not correct,
because a paste read one second after its deadline must not be served. Lazy checking makes
correctness independent of the sweeper, and the sweeper exists purely to reclaim memory from
pastes nobody reads. The cost is that an expired paste occupies memory until something touches
it, which is why `purge_expired` exists and why a production build would run it on a schedule
with a bounded batch size.

I chose to make an expired paste indistinguishable from a missing one after the first failed
read. The paste is reaped on the read that discovers it is expired, so the second attempt raises
`PasteNotFoundError`. That is not laziness — leaking "this key existed and has expired" tells an
enumerating attacker which keys were ever valid. The trade-off is a worse error message for the
legitimate user who was five seconds late.

I chose to make content immutable and offer no edit operation. A paste is a permalink that people
share; letting the body change under a key that is already in a chat log is how a paste service
becomes a phishing vector. An edit creates a new paste with a new key, which costs storage and
buys the guarantee that a given key always means the same bytes.

I chose one lock over the whole service rather than per-paste locks. The two contended operations
are key allocation, which is inherently global, and the view counter, which is per paste. Sharding
by key prefix would give both without the global point of contention, and that is the first thing
I would do if the read path showed up in a profile — but the check-then-increment on a
burn-after-reading paste must stay atomic regardless of how the locks are arranged.

## Concurrency and failure modes

The obvious race is two creators being handed the same key. `_allocate` runs inside the service
lock, so the check "is this key taken" and the subsequent insert cannot interleave. Doing the
check outside the lock — which is tempting, because generation is the expensive part — reopens
it.

The subtler and more instructive race is burn-after-reading. `is_expired` reads `paste.views` and
the read path then increments it; if those two steps are not atomic, eight threads hitting a
one-view paste all observe `views == 0` and all get the content, which is precisely the guarantee
the feature exists to provide. The demo fires eight concurrent readers at a one-view paste and
asserts exactly one wins. Everyone else sees either `PasteExpiredError` or, once the loser's read
has reaped the paste, `PasteNotFoundError` — both are correct answers to "give me something that
is already gone".

Clock behaviour is worth naming. TTL uses the injected wall clock rather than a monotonic one,
because a paste's deadline is a user-facing absolute time ("expires at 4pm") and must survive
process restarts. That means a backwards NTP correction can briefly resurrect an expired paste.
Monotonic time would fix the skew and break restart survival, which is the wrong trade here.

What still breaks: nothing bounds creation rate, so a script can fill memory with pastes — a token
bucket per author is the missing piece. `ContentHashKeyGenerator` gives an attacker an oracle: if
they can guess the content, they can compute the key and confirm it exists. And a paste being
read concurrently with its author deleting it will surface as `PasteNotFoundError` mid-flight,
which is correct but worth documenting for API clients.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Burn-after-reading under two simultaneous readers. Exactly one must get the content; the other must be told it is gone.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Pastes are created with a key and read back; expiry is stored.
- Visibility levels exist.

### Senior — expected
- Read-count check and increment happen under one lock — that atomicity is what makes burn-after-read correct.
- Expiry is lazy on read, so correctness never depends on a sweeper running.
- Absent, expired and forbidden are three distinct errors, never collapsed into one.
- UNLISTED means unenumerable but reachable; PRIVATE means access-controlled. Different things.

### Staff — differentiators
- States that returning 404 for a forbidden private paste is an information-leak decision, and picks deliberately.
- Notices key generation must be unguessable for UNLISTED to mean anything.
- Bounds storage — expired pastes occupy memory until swept.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×3 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×2 | | |
| 6 | API hygiene | ×3 | | |
| 7 | Testability | ×1 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Assuming generated keys are unique and skipping the collision check. It works for the first
hundred thousand pastes and then silently overwrites somebody's data.

Using an auto-increment id as the public key without thinking about enumeration. It is the single
most common design mistake in this problem, and the interviewer will ask what stops them from
scraping every paste.

Treating expiry as a background job. If the sweeper is the only thing enforcing the deadline, a
paste is readable for however long the sweeper is behind — which during an incident is exactly
when it matters.

Implementing burn-after-reading with a read followed by a separate decrement. Under concurrency
that is a lost update, and the feature quietly stops working.

Conflating unlisted with private. Unlisted means "not enumerable"; it is not access control, and
saying so out loud is the senior signal in this problem.

Storing highlighted HTML instead of raw text plus a language tag. It bloats storage, freezes the
highlighting library version into the data, and makes raw download a reverse-engineering exercise.

Letting a custom key shadow a route. `/api` as a paste key is a fun outage; the reserved-word
check is three lines.

## Follow-up questions

1. **How do you make short keys unguessable and dense at once?** Encrypt a counter with a
   block cipher over the key space (a Feistel network on 48 bits, say). Every counter value maps
   to a unique scrambled key, so there are no collisions and no enumeration.
2. **How would you add password-protected pastes?** Store a salted hash on the paste and add a
   check next to the visibility check; the policy shape is already there. Do not encrypt with the
   password unless you want to lose the ability to serve it after a password reset.
3. **How do you handle very large pastes?** Cap the inline body and spill beyond the cap into
   blob storage, keeping a reference on the paste. The chunking machinery in the Dropbox problem
   is the natural next step.
4. **What does the read path look like at a million reads per second?** Pastes are immutable, so
   they cache perfectly: put a CDN or an LRU in front keyed on the paste key, and accept that the
   view counter becomes approximate and is aggregated asynchronously.
5. **How do you rate-limit creation?** A token bucket per author and per IP, checked before key
   allocation. This is also where abuse scanning hooks in, since it is the only write path.
6. **Should expiry be enforced by deletion or by filtering?** Both: filter on read for
   correctness, delete on a sweep for memory and for genuine deletion guarantees. Only the second
   satisfies a "delete my data" request.
7. **How would you add analytics — views over time, referrers?** Not by incrementing a counter on
   the paste. Emit an event per read and aggregate offline; the counter on the entity is a
   convenience that stops scaling the moment reads are served from a cache.
8. **What changes if pastes must be editable?** You need versions and an ETag-style
   optimistic-concurrency token, at which point this problem turns into the Dropbox one and the
   conflict question comes with it.

## Complexity

`create` is O(1) expected: key generation plus a dict lookup, times the number of collision
retries, which is 1 in practice. `read` and `describe` are O(1) — one lookup and one policy call,
where `AnyExpiry` is O(number of child policies). `list_public` is O(n) over stored pastes, which
is the operation that should be served from a maintained index rather than a scan once the corpus
is large. `purge_expired` is O(n) and is an explicit maintenance call. Space is O(total content
bytes) plus a small constant per paste; `ContentHashKeyGenerator` reduces that to O(distinct
content bytes).

## Run it

```bash
python3 problems/pastebin/solution.py
```

The demo creates pastes at all three visibility levels, shows an unlisted paste being readable
but unlisted and a private one refusing a stranger, expires a paste on a fake clock, burns
another one after two reads, combines both limits with a composite policy, prints the keys minted
by all three generators side by side, forces a collision to show the retry budget, and finishes
with eight threads proving that exactly one reader can win a one-view paste.
