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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
