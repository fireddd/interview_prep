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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
