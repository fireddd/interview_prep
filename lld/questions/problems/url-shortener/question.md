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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
