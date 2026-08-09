# Extensions — File Storage (Dropbox)

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Conflict policy by file type *(SDE-1)*

**Ask.** One account holds photos, JSON config and an append-only log, and "two clients edited
this from the same base version" has a different right answer for each: fork the photo, refuse
the stale config write, let the log take the last writer. Let an operator configure conflict
handling per file type. While you are in there, fix the bug in `KeepBothCopies`: two devices
signed in as the same user, conflicting against the same head at the same moment, both compute
the identical `(conflicted copy from alice)` path, so the second one appends a version to the
first one's fork instead of forking — the silent merge the fork exists to prevent.

**Requirements.**
1. A conflict policy that routes by file extension to a child policy, with a default for
   everything else (including extensionless paths and dots that appear in directory names).
2. `.json` rejects a stale write; `.log` takes the last writer; everything else forks.
3. Two conflicts against the same path from the same author must produce two distinct fork
   paths, each holding exactly one version.
4. Nothing in `FileStorageService`, the version append, or the refcounting may change.

**Contract delta.** None. `upload` still either raises `StaleWriteError` or forks to a
conflicted copy; which one is now a function of the path, and a fork path is unique per conflict
rather than per `(path, author)`.

**Why this tier.** `ConflictPolicy` is already the product-axis seam, and a router is itself a
policy — if you reach for `if path.endswith('.json')` inside `upload`, the seam is not being
used.

Solution: [`extension_1_conflict_routing.py`](extension_1_conflict_routing.py)

## Extension 2 — Delta sync: offer, send, commit *(Senior)*

**Ask.** `upload(path, content)` ships the whole file and lets the server discover that most of
it was already there. A real sync client never sends those bytes: it chunks locally, offers the
hash list, the server replies with the subset it is missing, the client sends only those, and
then commits the manifest. Build that session on top of the existing service.

**Requirements.**
1. `offer(path, content)` returns the manifest, the missing addresses, and the bytes that will
   actually cross the wire.
2. `send(address, data)` refuses any payload that does not hash to the address it claims.
3. `commit(author=, base_version=)` appends the version, or raises `StaleWriteError` and writes
   nothing. The base-version check happens at commit, not at offer.
4. A chunk the server reported as present must still be there at commit, even if another client
   deletes the file it came from and a sweep runs in between.
5. `abort()` leaves no path behind and no references held.

**Contract delta.** `upload` is unchanged. The session adds a partial-upload lifecycle the base
API did not have, and it promises **nothing** about a file between `offer` and `commit` — no
version exists, the path does not appear in `paths()`, and an abandoned session holds refcounts
until it is aborted.

**Why this tier.** Requirements 3 and 4 are the whole extension: a session spans real time, so
the optimistic check must sit inside the same critical section as the version append, and
"the server already has this chunk" is only true while somebody holds a reference — which is
what makes a lease necessary rather than decorative.

Solution: [`extension_2_delta_sync.py`](extension_2_delta_sync.py)

## Extension 3 — Version retention and bounded reclamation *(Staff)*

**Ask.** An editor's autosave writes a version every ten seconds and history never ends. Add a
configurable retention policy — keep the last N, keep anything newer than T, or both — and make
pruning actually give the storage back.

**Requirements.**
1. A `RetentionPolicy` seam with `KeepLastN`, `KeepNewerThan` and a union composite.
2. `prune(path)` drops the versions the policy does not keep and releases their chunk
   references, under the same lock as `upload`.
3. The head is never prunable, whatever the policy returns.
4. A chunk shared with a surviving version must survive; a chunk resurrected by a later upload
   of identical content must survive its own sweep.
5. Reclamation must be bounded and stated, not "eventually".

**Contract delta.** Two promises move. `download(path, version)` no longer guarantees that
every historical version stays readable — a pruned version raises `VersionNotFoundError`, and
the promise that replaces byte-identity is **no silent substitution**. And `delete` is no longer
allowed to be vague about space: reclamation is now promised within `grace_seconds` plus one
sweep interval.

**The tension.** The contract says history is append-only and any version stays byte-identical;
retention exists to delete versions, so that promise cannot be kept and must be renegotiated
into a weaker one worth relying on. Underneath it, the note that `collect()` "guarantees nothing
about correctness" is what made the release/collect split free — and retention is sold as a
space guarantee, so the sweeper becomes the mechanism enforcing a promise and needs an SLO. The
resolution keeps the split and pays for it with an explicit grace window: eager freeing inside
`release` would reopen the put-versus-collect race and would break extension 2's leases, which
are refcounts held by an in-flight session that no manifest references.

Solution: [`extension_3_retention.py`](extension_3_retention.py)
