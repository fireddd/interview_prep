# File Storage (Dropbox)

> Build the storage core of a sync product: content-addressed chunks, deduplication, immutable
> version history, and a defensible answer to "two clients edited the same file".

**Archetype:** Cache & Storage · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/dropbox)

## Problem

A user edits a 40 MB presentation, changes one slide, and hits save. A naive design uploads 40 MB.
A good one uploads a few kilobytes. That difference is the entire problem, and it comes from one
idea: a file is not a blob, it is an ordered list of chunk references. Chunks are addressed by the
hash of their own content, so the client can ask the server "do you already have these hashes?"
and send only the ones that are new. The same mechanism gives you deduplication across versions,
across files, and across users for free — a company where four hundred people have the same
onboarding PDF stores it once.

Where you put the chunk boundaries turns out to matter enormously. Cutting every 64 KB is easy
and works fine for appends, but if the user inserts a paragraph at the top of a document every
subsequent boundary shifts by the length of that paragraph, every chunk hash changes, and you are
back to uploading the whole file. Content-defined chunking fixes this by choosing boundaries from
the bytes themselves with a rolling hash: an edit perturbs only the chunks it touches, and the
boundary stream re-synchronises within a chunk or two. The demo shows the same one-line insertion
costing 1089 bytes under fixed chunking and 76 bytes under content-defined chunking.

Versioning falls out naturally, because chunks are immutable and cheap to reference: each upload
appends a manifest, and old manifests keep working as long as their chunks are referenced. What
does not fall out naturally is sync conflict resolution. Two clients that were both offline both
edited version 2; both come back and upload. Something has to decide, and the three defensible
answers — last writer wins, keep both copies, reject the stale write and make the client retry —
are workload-dependent enough that the choice belongs behind an interface.

## Requirements

### Functional

1. `upload(path, content)` chunks the content, stores only chunks the server lacks, and appends
   a new version.
2. The receipt reports bytes uploaded versus total, and new versus reused chunks.
3. Identical content at different paths, or in different versions, is stored exactly once.
4. Chunking is pluggable: fixed-size and content-defined both ship.
5. `download(path, version=None)` reassembles any version from its chunk manifest.
6. `history(path)` lists versions with size, author, timestamp and parent version.
7. `restore(path, version)` appends a new version pointing at the old chunks, never rewinds.
8. A client may pass the `base_version` it edited; a mismatch is a conflict and is handed to the
   configured `ConflictPolicy`.
9. `delete(path)` releases chunk references; `collect()` reclaims unreferenced blobs.

### Non-functional

Chunk addressing must be deterministic and identical on every client, so the content-defined
chunker is seeded rather than random. Uploads to the same path serialise so the base-version
check and the version append are atomic. Version history is append-only: nothing already written
is ever mutated, which is what makes concurrent readers safe without copying manifests. Hashing
is the expensive part and is pure, so it can move off the lock and onto the client.

### Out of scope

Network protocol, chunk transfer, resumable uploads and encryption at rest. Sharing, permissions
and access control lists. Cross-device notification and the sync daemon's file watcher. Real
three-way text merging, which is named as a follow-up policy but not implemented. Compression,
which composes cleanly with chunking and would sit inside `ContentStore`.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `FileStorageService` | The facade: upload, download, restore, delete, history; owns the lock |
| `ContentStore` | Content-addressed, reference-counted blob store with dedup accounting |
| `Chunker` | Abstract splitter: where do chunk boundaries fall |
| `FixedSizeChunker` | Cut every N bytes; cheap and insert-hostile |
| `ContentDefinedChunker` | Gear-hash rolling boundaries; insert-tolerant |
| `FileVersion` | Immutable manifest: chunk list, size, author, timestamp, parent |
| `FileRecord` | A path and its append-only version list |
| `UploadReceipt` | What the client learns: bytes moved, chunks reused, conflict flag |
| `ConflictPolicy` | Abstract resolution for a write against a stale base version |
| `LastWriterWins` | Overwrite head and lose the other edit |
| `KeepBothCopies` | Fork to a conflicted-copy path, which is what Dropbox does |
| `RejectStaleWrite` | Optimistic concurrency control: fail and make the client retry |
| `Conflict` / `Resolution` | Value objects passed to and returned from the policy |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `upload(path, content, *, author='system', base_version=None) -> UploadReceipt`
- **`base_version` is optimistic concurrency control.** Supply the version you read; if the file has
  moved on, the write is rejected rather than clobbering.
- **Raises** `StaleWriteError` on conflict — nothing is written, and you must re-read and retry.
- **Guarantees** identical content chunks are stored once, across all files.

### `download(path, version=None) -> str`
- Omit `version` for the head. **Guarantees** any historical version remains byte-identical
  regardless of later uploads.

### `restore(path, version, *, author='system') -> UploadReceipt`
- **Guarantees** restore **appends a new version** whose content matches the old one. History is
  never rewound, so the version you restored from is still readable afterwards.

### `delete(path) -> None`
Tombstones the path and drops chunk references.
- **Guarantees** other files sharing those chunks are unaffected. Blobs are reclaimed later, not
  synchronously — do not treat `delete` as a space guarantee.

### `history(path) -> list[FileVersion]` / `head_version(path) -> int` / `paths() -> list[str]`
Reads.

## Design evolution

### V1 — a list of full copies per path

`versions[path]` is a list of strings, newest last. Upload appends, download indexes, history is
`len`. Immutable and trivially correct.

**What breaks.** Storage grows with edits, not with information. A 4 KB document edited fifty times
costs 200 KB to hold four kilobytes of content, and the same photo uploaded to two paths is stored
twice. Nothing notices that consecutive versions are 99% identical.

### V2 — fixed-size chunks in a content-addressed store

Split every 64 bytes, hash each chunk, and a `FileVersion` becomes a manifest of addresses.
`ContentStore.put` returns `(key, is_new)` so the receipt reports reused versus uploaded.

**What breaks.** Insertion. Add one line at the top and every 64-byte boundary shifts by that
line's length, so every downstream chunk hashes differently and the store reuses nothing. Dedup
that only survives append-at-the-end fails on the workload people actually have.

### V3 — content-defined boundaries, references counted

`ContentDefinedChunker` cuts where a seeded gear hash hits a mask, so an insert perturbs one chunk
and the rest re-align. `release` decrements and `collect` sweeps separately, so an upload of
identical content can resurrect a blob whose count just hit zero.

**What breaks.** Two clients that were both offline both edited v2. Both upload, the server appends
v3 then v4, and one person's afternoon is gone with no error anywhere. Worse, the right answer
differs by file type — a photo library wants both copies, a JSON config wants the stale write
rejected.

### V4 — optimistic control, resolution behind a policy

`upload` compares the client's `base_version` to head under the service lock, so check-and-append
is atomic. A mismatch builds a `Conflict` for a `ConflictPolicy`: `LastWriterWins`,
`KeepBothCopies` (a conflicted-copy path, as Dropbox does) or `RejectStaleWrite`, which writes
nothing.

**What it costs.** Conflicts are detected, not prevented, so every client must handle
`StaleWriteError`. Chunk hashing runs inside the lock, so one large upload blocks every other —
real clients hash first and send only misses. And a crash between `put` and the manifest append
leaks referenced-but-unreachable blobs until a reconciliation sweep.

## Design patterns

**Strategy** appears on the two axes that genuinely vary. `Chunker` is the performance axis: the
demo swaps `FixedSizeChunker` for `ContentDefinedChunker` and the upload volume for the same edit
drops by an order of magnitude, with no change to the service. `ConflictPolicy` is the product
axis: photos want keep-both, a JSON config wants reject-stale, an append-only log can live with
last-writer-wins. Both interfaces are one method, which is the sign they are cut in the right
place.

**Repository** is `ContentStore`. It hides the addressing scheme, the refcounting and the
garbage collection behind `put`, `get`, `release` and `collect`, so the service never computes a
hash or decides when a blob is dead. Swapping it for S3 plus a refcount table is a class
replacement, not a refactor.

**Value Object** is used heavily and deliberately: `FileVersion`, `UploadReceipt`, `Conflict` and
`Resolution` are all frozen. Immutability of `FileVersion` is not a stylistic choice — it is what
makes concurrent reads of history safe without copying, and it is why `restore` appends rather
than mutating.

**Facade** is `FileStorageService`, giving callers a small verb-shaped API over four collaborating
parts.

## Key decisions and trade-offs

I chose content addressing over path-plus-version addressing for chunk storage. Content
addressing gives dedup, integrity verification and immutability in one move: a chunk that hashes
correctly is provably the right bytes, and nothing can ever be updated in place. The costs are
real — you need reference counting to delete anything, and you inherit a (astronomically
unlikely) collision risk that a shorter hash makes less unlikely. Sixteen hex characters here for
readability; a production system uses the full SHA-256 and treats a collision as impossible
rather than handling it.

I chose to make content-defined chunking available but not the default. Fixed chunking is faster
and simpler, and for immutable media — photos, videos, build artifacts — it is strictly better
because those files are never edited in the middle. I would default to content-defined for
anything a human edits and keep fixed for uploads the system knows are write-once.

I chose optimistic concurrency control with a client-supplied `base_version` over server-side
locking. Locking a file while a user has it open is unworkable when the user is offline for three
days, which is the normal case in a sync product. Optimistic control means conflicts are
detected at upload time rather than prevented, which is why the resolution policy has to exist
at all. If the workload were a shared server-side editor rather than a sync client, I would flip
to operational transformation or CRDTs and the whole conflict question would dissolve.

I chose to make `restore` append a new version rather than truncate history. Rewinding loses the
audit trail and makes "undo the restore" impossible; appending costs one manifest, no chunk
storage at all, and makes the version list a genuine log. This is the same reasoning that makes
`delete` a tombstone rather than an erase.

I chose to separate `release` from `collect`. Decrementing a refcount to zero does not free the
blob; a later sweep does. That means a reader that is mid-download when a concurrent delete drops
the last reference still finds its chunks, and it means a failed upload cannot delete blobs it
partially referenced. The cost is that space is reclaimed lazily and a crash between release and
collect leaks blobs until the next sweep — which is exactly the trade real systems make.

## Concurrency and failure modes

The contended resource is a path's version list. Two clients uploading to the same path must
serialise across the whole read-head, check-base, append-version sequence, or both read head as
v2, both pass the conflict check, and both append v3 — producing two versions with the same
number and one silently lost. That sequence is inside the lock here.

The `ContentStore` is the other shared structure, and the race there is put-versus-collect: a
chunk whose refcount just dropped to zero can be resurrected by a concurrent upload of identical
content. Because `put` increments under the same lock and `collect` is a separate explicit sweep,
the resurrection is safe; a design that freed eagerly inside `release` would hand the new
uploader a reference to a blob that is about to be deleted. In a distributed build this becomes
the classic "mark and sweep with concurrent writers" problem, and the standard fix is a grace
period: never collect a blob whose refcount dropped within the last N minutes.

What still breaks: chunk hashing happens inside the lock here for simplicity, which makes a large
upload block every other upload. Moving hashing to the client — which is what real sync clients
do, sending a hash list first and only the missing chunks after — removes it from the critical
section entirely and is the single highest-value change. A crash between storing chunks and
appending the manifest leaves orphan chunks with a positive refcount that no manifest references,
which needs a periodic reconciliation sweep. And `KeepBothCopies` can itself collide if two
clients belonging to the same user conflict simultaneously, since both would generate the same
conflicted-copy path; a timestamp or device id in the suffix fixes it.

## Expectations by level

Target level: **Senior / Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Two clients uploading from the same base version — the second must be rejected, not silently overwrite. And a chunk still referenced by an old version must survive deletion of the newest.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Files have versions; upload appends and download retrieves.
- Content is stored and retrieved intact.

### Senior — expected
- Content-addressed chunking deduplicates identical blocks across files, not just within one.
- `base_version` implements optimistic concurrency — a stale write is rejected, not merged.
- History is append-only: restore creates a new version rather than rewinding.
- Chunks are reference-counted so deleting one version cannot corrupt another.

### Staff — differentiators
- Separates tombstoning from blob reclamation, and knows why collection must be a distinct step.
- Can state the dedup/chunk-size tradeoff and why variable-size chunking beats fixed for edits.
- Notices that append-only history grows without bound and proposes a retention policy.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×3 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×1 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Storing whole files and calling the dedup problem solved by hashing the file. Whole-file dedup
catches the "four hundred copies of the same PDF" case and nothing else; it does not help with
the case that actually dominates, which is one file saved fifty times with small edits.

Using fixed-size chunking and not knowing why an insert is expensive. The interviewer will ask
what happens when the user types a character at the top of the file, and "we re-upload
everything" is the wrong answer to give without immediately naming content-defined chunking.

Mutating a version in place on a new upload. It destroys history, and it makes concurrent reads
unsafe. Manifests must be immutable.

Deleting chunks on file delete without reference counting. It corrupts every other file that
shared those chunks, and the corruption is discovered much later by an unrelated user.

Ignoring conflicts, or handling them with a naive last-write-wins without saying so. Silent data
loss is the worst failure mode a storage product can have, and an interviewer who has worked on
one will react strongly.

Comparing modification timestamps to decide who wins. Client clocks are unsynchronised and often
wrong; version numbers or vector clocks are the causal answer, and wall-clock ordering across
devices is not.

## Follow-up questions

1. **How does the client avoid uploading anything it does not need to?** It chunks locally, sends
   the hash list, and the server replies with the subset it is missing. That is one round trip
   and it moves all hashing off the server.
2. **How would you detect a file that moved rather than changed?** Its chunk list is identical to
   a chunk list at another path, so a move is a rename of a manifest plus zero chunk uploads —
   the hash-list handshake catches this for free.
3. **When do you garbage-collect chunks?** Mark and sweep over live manifests, with a grace
   period so a chunk whose refcount recently hit zero is not collected out from under an
   in-flight upload. Never collect synchronously on delete.
4. **How would you implement a real merge instead of a conflicted copy?** A fourth
   `ConflictPolicy` that takes the common ancestor version (which the manifest's `parent` chain
   already gives you), diffs both branches against it, and merges non-overlapping hunks — falling
   back to a conflicted copy when hunks overlap.
5. **What if two devices are offline and both create the same path?** There is no common
   ancestor, so it is a create-create conflict; keep-both is the only safe answer, and the naming
   scheme needs a device id to stay unique.
6. **How do you support very large files?** Chunk lists become large, so nest them: a manifest of
   manifests, which is exactly a Merkle tree. That also makes verifying a subtree cheap and makes
   partial reads possible.
7. **How do you make dedup safe with client-side encryption?** You cannot, in general —
   encrypting with a per-user key destroys cross-user dedup. Convergent encryption (key derived
   from the plaintext hash) restores it and leaks the fact that two users hold the same file.
8. **How would you shard this across storage nodes?** Route chunks by hash prefix, which
   distributes uniformly and makes lookup a pure function of the address. Manifests shard by path
   or user, since they need range scans that chunks do not.

## Complexity

Upload is O(n) in file size for chunking and hashing, plus O(c) hash-table lookups for c chunks;
network cost is O(new bytes), which is the number the whole design optimises. Download is O(c)
lookups plus O(n) reassembly. `history` and `restore` are O(1) and O(c) respectively — a restore
moves no bytes at all, only references. `delete` is O(versions × chunks) to decrement, and
`collect` is O(total blobs). Space is O(distinct chunk bytes) rather than O(sum of file sizes),
which in the demo means 90 identical files occupy one file's worth of storage.

## Run it

```bash
python3 problems/dropbox/solution.py
```

The demo uploads a document, edits its tail and shows 98 percent of the bytes being reused, then
runs the same one-line insertion through both chunkers to show fixed-size chunking re-uploading
everything while content-defined chunking re-uploads 76 bytes. It then walks version history and
restore, resolves the same sync conflict under all three policies, garbage-collects after a
delete, and finishes with six clients uploading 90 identical files into one stored copy.
